"""Windows desktop ilova auto-update API.

ZIP build'lar MinIO'da saqlanadi (diskka yozilmaydi), versiya metama'lumoti
`desktop_app_versions` jadvalida. `GET /app/version` public — desktop ilova
har ishga tushganda tekshiradi.

URL rejimi (`UPDATES_URL_MODE` env):
- `proxy` (default) — url backendning o'zidagi `/app/download` ga ishora
  qiladi, ZIP MinIO'dan oqim qilib uzatiladi. MinIO tashqariga ochiq
  bo'lishi shart emas — har doim ishlaydi.
- `presigned` — MinIO presigned URL (muddati `UPDATES_URL_TTL`, default 1
  soat). MinIO tashqi manzili `MINIO_PUBLIC_ENDPOINT` da berilishi kerak
  (masalan `https://minio.mxsoft.uz`), aks holda ichki host imzolanadi.
- `public` — bucket public bo'lsa to'g'ridan-to'g'ri URL:
  `{MINIO_PUBLIC_ENDPOINT}/{bucket}/{object_key}`.
"""

import os

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.app_store.config import MINIO_BUCKET
from apps.app_store.services import minio_storage
from apps.desktop_update.models import DesktopAppVersion
from apps.desktop_update.schemas import (
    VersionInfoResponse,
    VersionRecordResponse,
    VersionRegister,
)
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from config.database import get_async_session

router = APIRouter(
    prefix="/app",
    tags=["Desktop Update"],
)

UPDATES_PREFIX = "updates/"
_ZIP_MAGIC = b"PK\x03\x04"


def _url_mode() -> str:
    return os.getenv("UPDATES_URL_MODE", "proxy").strip().lower()


def _url_ttl() -> int:
    try:
        return max(60, int(os.getenv("UPDATES_URL_TTL", "3600")))
    except ValueError:
        return 3600


def _public_endpoint() -> str | None:
    val = os.getenv("MINIO_PUBLIC_ENDPOINT", "").strip()
    return val or None


def _require_superadmin(current_user: User):
    if current_user.user_type != UserType.SUPERADMIN:
        raise HTTPException(status_code=403, detail="Only superadmin can manage app releases")


async def _latest(session: AsyncSession) -> DesktopAppVersion | None:
    """Joriy reliz — eng oxirgi qo'shilgani. Ro'yxatdan olib qo'yilgan
    (soft delete) relizlar tarqatilmaydi, lekin bazada saqlanib qoladi."""
    result = await session.execute(
        select(DesktopAppVersion)
        .where(DesktopAppVersion.deleted_at.is_(None))
        .order_by(DesktopAppVersion.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


def _download_url(request: Request, record: DesktopAppVersion) -> str:
    mode = _url_mode()
    if mode == "presigned":
        return minio_storage.presigned_get_url(
            record.object_key,
            expires_seconds=_url_ttl(),
            response_headers={
                "response-content-type": "application/zip",
                "response-content-disposition": (
                    f'attachment; filename="app-{record.version}.zip"'
                ),
            },
            public_endpoint=_public_endpoint(),
        )
    if mode == "public":
        base = (_public_endpoint() or "").rstrip("/")
        if base:
            return f"{base}/{MINIO_BUCKET}/{record.object_key}"
    # proxy (default yoki public uchun endpoint berilmagan bo'lsa):
    # ZIP backend orqali oqim qilinadi — MinIO tashqariga ochilmaydi.
    # Reverse-proxy ortida https to'g'ri chiqishi uchun PUBLIC_BASE_URL
    # berilsa o'sha ishlatiladi.
    base = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")
    if base:
        return f"{base}/api/v1/app/download"
    return str(request.url_for("download_desktop_app"))


# ---------- Public (auth talab qilinmaydi) ----------
@router.get("/version", response_model=VersionInfoResponse)
async def get_desktop_app_version(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
):
    """Desktop ilova uchun eng oxirgi versiya. Public — token shart emas."""
    record = await _latest(session)
    if record is None:
        raise HTTPException(status_code=404, detail="No app version published yet")
    return VersionInfoResponse(
        version=record.version,
        url=_download_url(request, record),
        notes=record.notes,
        mandatory=record.mandatory,
    )


@router.get("/download", name="download_desktop_app")
async def download_desktop_app(
    session: AsyncSession = Depends(get_async_session),
):
    """Eng oxirgi ZIP'ni MinIO'dan oqim qilib berish. Public."""
    record = await _latest(session)
    if record is None:
        raise HTTPException(status_code=404, detail="No app version published yet")
    data = minio_storage.get_object(record.object_key)
    if data is None:
        raise HTTPException(status_code=404, detail="Build file not found in storage")
    return StreamingResponse(
        data,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="app-{record.version}.zip"'
        },
    )


# ---------- Boshqaruv (SUPERADMIN) ----------
@router.post("/version/upload", response_model=VersionRecordResponse, status_code=status.HTTP_201_CREATED)
async def upload_desktop_app_version(
    version: str = Form(...),
    notes: str = Form(""),
    mandatory: bool = Form(False),
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """ZIP'ni MinIO'ga yuklash va versiyani e'lon qilish (bitta so'rovda)."""
    _require_superadmin(current_user)
    version = version.strip()
    if not version:
        raise HTTPException(status_code=400, detail="version is required")
    # Takrorlanmaslik faqat aktiv relizlar orasida — olib qo'yilgan
    # raqamni qayta ishlatish mumkin
    existing = await session.execute(
        select(DesktopAppVersion).where(
            DesktopAppVersion.version == version,
            DesktopAppVersion.deleted_at.is_(None),
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail=f"Version {version} already exists")

    content = await file.read()
    if not content.startswith(_ZIP_MAGIC):
        raise HTTPException(status_code=400, detail="File is not a valid ZIP archive")

    object_key = f"{UPDATES_PREFIX}app-{version}.zip"
    try:
        minio_storage.upload_bytes(object_key, content, content_type="application/zip")
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"MinIO upload failed: {str(e)[:200]}")

    record = DesktopAppVersion(
        version=version,
        object_key=object_key,
        notes=notes.strip() or None,
        mandatory=mandatory,
    )
    session.add(record)
    await session.commit()
    await session.refresh(record)
    return record


@router.post("/version", response_model=VersionRecordResponse, status_code=status.HTTP_201_CREATED)
async def register_desktop_app_version(
    data: VersionRegister,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """ZIP allaqachon MinIO'da bo'lsa (CI yuklagan) — versiyani ro'yxatga olish."""
    _require_superadmin(current_user)
    existing = await session.execute(
        select(DesktopAppVersion).where(
            DesktopAppVersion.version == data.version,
            DesktopAppVersion.deleted_at.is_(None),
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail=f"Version {data.version} already exists")
    try:
        found = minio_storage.file_exists(data.object_key)
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"MinIO unavailable: {str(e)[:200]}")
    if not found:
        raise HTTPException(
            status_code=400,
            detail=f"Object '{data.object_key}' not found in MinIO bucket '{MINIO_BUCKET}'",
        )

    record = DesktopAppVersion(
        version=data.version,
        object_key=data.object_key,
        notes=data.notes,
        mandatory=data.mandatory,
    )
    session.add(record)
    await session.commit()
    await session.refresh(record)
    return record


@router.get("/version/history", response_model=list[VersionRecordResponse])
async def list_desktop_app_versions(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    include_deleted: bool = False,
    skip: int = 0,
    limit: int = 100,
):
    """Relizlar tarixi. Yozuvlar hech qachon fizik o'chirilmaydi —
    ro'yxatdan olib qo'yilganlarini ko'rish uchun include_deleted=true."""
    if current_user.user_type not in (UserType.SUPERADMIN, UserType.ADMIN):
        raise HTTPException(status_code=403, detail="Not enough permissions")
    query = select(DesktopAppVersion).order_by(DesktopAppVersion.id.desc())
    if not include_deleted:
        query = query.where(DesktopAppVersion.deleted_at.is_(None))
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()
