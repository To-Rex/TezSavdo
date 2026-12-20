"""Desktop dasturlar auto-update API: kassa (`app=pos`), MXManager (`app=godex`) va MX Food (`app=food`).

ZIP build'lar MinIO'da saqlanadi (diskka yozilmaydi), versiya metama'lumoti
MARKAZIY bazadagi `desktop_app_versions` jadvalida — hamma kompaniya uchun
bitta ro'yxat: SUPERADMIN bir marta e'lon qiladi, har kompaniyaning kassasi
/ MXManager'i / MX Food'i o'sha relizni oladi (tenant tanlash shart emas).
`GET /app/version` public — dastur har ishga tushganda tekshiradi
(`?app=godex` — MXManager, `?app=food` — MX Food; berilmasa kassa, eski
kassalar o'zgarishsiz ishlaydi). Har dasturning relizlari alohida: birining
yangi versiyasi boshqasiga ko'rinmaydi.

URL rejimi (`UPDATES_URL_MODE` env):
- `proxy` (default) — url backendning o'zidagi `/app/download` ga ishora
  qiladi, ZIP MinIO'dan oqim qilib uzatiladi. MinIO tashqariga ochiq
  bo'lishi shart emas — har doim ishlaydi.
- `presigned` — MinIO presigned URL (muddati `UPDATES_URL_TTL`, default 1
  soat). MinIO tashqi manzili `MINIO_PUBLIC_ENDPOINT` da berilishi kerak
  (masalan `https://minio.mxsoft.uz`), aks holda ichki host imzolanadi.
- `public` — bucket public bo'lsa to'g'ridan-to'g'ri URL:
  `{MINIO_PUBLIC_ENDPOINT}/{bucket}/{object_key}`.

Reliz yaxlitligi (CR8, qo'shimcha): javobda `release_id`, ZIP ning `sha256` va `size_bytes`, hamda aynan shu relizga
mahkamlangan `release_url` (`/app/download?…&release_id=`). `release_id` siz `/app/download` avvalgidek — joriy relizni
beradi (bayt-bayt o'zgarmagan). SHA-256 / hajm yuklashda va ro'yxatga olishda hisoblanadi; eski yozuvlar uchun birinchi
`/app/version` so'rovidan keyin fonda (`fill_checksum`) — shu orada maydonlar null.
"""

import hashlib
import logging
import os

from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool
from sqlalchemy.ext.asyncio import AsyncSession

from config.minio import MINIO_BUCKET
from services import minio_storage
from apps.desktop_update.models import APP_GODEX, APP_KINDS, APP_POS, DesktopAppVersion
from apps.desktop_update.schemas import (
    VersionInfoResponse,
    VersionRecordResponse,
    VersionRegister,
)
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from config.database import get_control_session
from config.limits import clamp_limit

router = APIRouter(
    prefix="/app",
    tags=["Desktop Update"],
)

log = logging.getLogger(__name__)

UPDATES_PREFIX = "updates/"
_ZIP_MAGIC = b"PK\x03\x04"
_APP_QUERY = Query(APP_POS, description="Qaysi dastur: `pos` — kassa (Windows, standart), `godex` — MXManager, `food` — MX Food (Windows).")


def app_kind(value: str | None) -> str:
    """`app` parametri: bo'sh — kassa; noma'lum — 400."""
    v = (value or APP_POS).strip().lower()
    if v not in APP_KINDS:
        raise HTTPException(status_code=400, detail=f"app must be one of: {', '.join(APP_KINDS)}")
    return v


def object_key_for(app: str, version: str) -> str:
    """MinIO obyekt kaliti: kassa `updates/app-<v>.zip` (avvalgidek), boshqalar `updates/<app>-<v>.zip`
    (MXManager `updates/godex-<v>.zip`, MX Food `updates/food-<v>.zip`)."""
    return f"{UPDATES_PREFIX}{'app' if app == APP_POS else app}-{version}.zip"


def file_name_for(record: DesktopAppVersion) -> str:
    return f"{'app' if record.app == APP_POS else record.app}-{record.version}.zip"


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


async def _latest(session: AsyncSession, app: str = APP_POS) -> DesktopAppVersion | None:
    """Dasturning joriy relizi — eng oxirgi qo'shilgani. Ro'yxatdan olib
    qo'yilgan (soft delete) relizlar tarqatilmaydi, lekin bazada saqlanib qoladi."""
    result = await session.execute(
        select(DesktopAppVersion)
        .where(DesktopAppVersion.deleted_at.is_(None), DesktopAppVersion.app == app)
        .order_by(DesktopAppVersion.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


def hash_object(object_key: str) -> tuple[str, int]:
    """MinIO obyektining SHA-256 (hex) va hajmi — bo'laklab o'qiladi, xotiraga to'liq yig'ilmaydi (sinxron, thread'da)."""
    h = hashlib.sha256()
    size = 0
    for chunk in minio_storage.stream_object(object_key):
        h.update(chunk)
        size += len(chunk)
    return h.hexdigest(), size


def checksum_of(content: bytes) -> tuple[str, int]:
    return hashlib.sha256(content).hexdigest(), len(content)


_filling: set[int] = set()


async def fill_checksum(release_id: int) -> None:
    """Eski (CR8 dan oldingi) relizning SHA-256 / hajmini omborning o'zidagi fayldan to'ldiradi. Xato — jim (keyingi
    so'rovda yana urinadi); fayl orada ko'chirilgan bo'lsa (olib qo'yildi / tiklandi) yozilmaydi."""
    from config import tenancy

    if release_id in _filling:
        return
    _filling.add(release_id)
    try:
        async with tenancy.control_session() as cs:
            rec = await cs.get(DesktopAppVersion, release_id)
            if rec is None or rec.sha256:
                return
            key = rec.object_key
        digest, size = await run_in_threadpool(hash_object, key)
        async with tenancy.control_session() as cs:
            rec = await cs.get(DesktopAppVersion, release_id)
            if rec is not None and not rec.sha256 and rec.object_key == key:
                rec.sha256, rec.size_bytes = digest, size
                await cs.commit()
    except Exception as e:  # noqa: BLE001 — fon ishi, javobni buzmaydi
        log.warning("desktop release %s checksum: %s", release_id, str(e)[:200])
    finally:
        _filling.discard(release_id)


def _download_url(request: Request, record: DesktopAppVersion, *, pinned: bool = False) -> str:
    """`pinned` — aynan shu relizga mahkamlangan manzil (proxy rejimida `release_id` bilan; presigned / public rejimida
    obyektning o'z manzili — u ham faqat shu faylga ishora qiladi)."""
    mode = _url_mode()
    if mode == "presigned":
        return minio_storage.presigned_get_url(
            record.object_key,
            expires_seconds=_url_ttl(),
            response_headers={
                "response-content-type": "application/zip",
                "response-content-disposition": (
                    f'attachment; filename="{file_name_for(record)}"'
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
    # berilsa o'sha ishlatiladi. Kassa manzili avvalgidek (parametrsiz).
    suffix = "" if record.app == APP_POS else f"?app={record.app}"
    if pinned:
        suffix += f"{'&' if suffix else '?'}release_id={record.id}"
    base = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")
    if base:
        return f"{base}/api/v1/app/download{suffix}"
    return str(request.url_for("download_desktop_app")) + suffix


# ---------- Public (auth talab qilinmaydi) ----------
@router.get("/version", response_model=VersionInfoResponse)
async def get_desktop_app_version(
    request: Request,
    background: BackgroundTasks,
    session: AsyncSession = Depends(get_control_session),
    app: str = _APP_QUERY,
):
    """Dastur uchun eng oxirgi versiya. Public — token shart emas.
    `app=pos` (standart) — kassa, `app=godex` — MXManager, `app=food` — MX Food; hali reliz bo'lmasa 404.
    Qo'shimcha (CR8): `release_id`, `sha256`, `size_bytes`, `release_url` — eski maydonlar o'zgarmagan."""
    record = await _latest(session, app_kind(app))
    if record is None:
        raise HTTPException(status_code=404, detail="No app version published yet")
    if not record.sha256:
        background.add_task(fill_checksum, record.id)
    return VersionInfoResponse(
        app=record.app,
        version=record.version,
        url=_download_url(request, record),
        notes=record.notes,
        mandatory=record.mandatory,
        release_id=record.id,
        sha256=record.sha256 or None,
        size_bytes=record.size_bytes,
        release_url=_download_url(request, record, pinned=True),
    )


@router.get("/download", name="download_desktop_app")
async def download_desktop_app(
    session: AsyncSession = Depends(get_control_session),
    app: str = _APP_QUERY,
    release_id: Optional[int] = Query(None, description="CR8: aynan shu reliz (`/app/version` dagi `release_id`). Yo'q, olib "
                                                         "qo'yilgan yoki boshqa dasturniki — 404. Berilmasa joriy reliz (avvalgidek)."),
):
    """Dasturning eng oxirgi ZIP'ini MinIO'dan oqim qilib berish. Public (`app=godex` — MXManager, `app=food` — MX Food).
    `release_id` bilan — aynan o'sha relizning fayli (yuklab olish orasida yangi reliz chiqsa ham o'zgarmaydi).

    MinIO bilan ishlash sinxron (minio SDK) — hammasi thread'da: stat ham,
    bo'laklab o'qish ham. Aks holda MinIO sekin/ulanmasa event loop butun
    API bilan birga qotib qolardi (kassa /app/version ni ham ololmasdi).
    Fayl xotiraga to'liq yig'ilmaydi — 1 MB bo'laklar bilan uzatiladi.
    """
    kind = app_kind(app)
    if release_id is None:
        record = await _latest(session, kind)
        if record is None:
            raise HTTPException(status_code=404, detail="No app version published yet")
    else:
        record = (await session.execute(select(DesktopAppVersion).where(
            DesktopAppVersion.id == release_id, DesktopAppVersion.app == kind,
            DesktopAppVersion.deleted_at.is_(None)))).scalar_one_or_none()
        if record is None:
            raise HTTPException(status_code=404, detail="Release not found or withdrawn")
    stat = await run_in_threadpool(minio_storage.get_object_stat, record.object_key)
    if stat is None:
        raise HTTPException(status_code=404, detail="Build file not found in storage")
    headers = {"Content-Disposition": f'attachment; filename="{file_name_for(record)}"'}
    size = stat.get("size")
    if isinstance(size, int) and size > 0:
        headers["Content-Length"] = str(size)
    return StreamingResponse(
        minio_storage.stream_object(record.object_key),
        media_type="application/zip",
        headers=headers,
    )


# ---------- Boshqaruv (SUPERADMIN) ----------
@router.post("/version/upload", response_model=VersionRecordResponse, status_code=status.HTTP_201_CREATED)
async def upload_desktop_app_version(
    version: str = Form(..., description="Dastur versiyasi (semver).", examples=["1.8.21"]),
    notes: str = Form("", description="O'zgarishlar ro'yxati (dasturda ko'rsatiladi).", examples=["Tovar qidiruvi yaxshilandi"]),
    mandatory: bool = Form(False, description="true — dastur yangilanmasdan ishlamaydi (majburiy yangilanish)."),
    app: str = Form(APP_POS, description="Qaysi dastur: `pos` — kassa (standart), `godex` — MXManager, `food` — MX Food."),
    file: UploadFile = File(..., description="Dastur ZIP arxivi (MinIO'ga yuklanadi). Faqat SUPERADMIN."),
    session: AsyncSession = Depends(get_control_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """ZIP'ni MinIO'ga yuklash va versiyani e'lon qilish (bitta so'rovda). `app=godex` — MXManager, `app=food` — MX Food relizi."""
    _require_superadmin(current_user)
    app = app_kind(app)
    version = version.strip()
    if not version:
        raise HTTPException(status_code=400, detail="version is required")
    # Takrorlanmaslik faqat shu dasturning aktiv relizlari orasida — olib
    # qo'yilgan raqamni qayta ishlatish mumkin
    existing = await session.execute(
        select(DesktopAppVersion).where(
            DesktopAppVersion.app == app,
            DesktopAppVersion.version == version,
            DesktopAppVersion.deleted_at.is_(None),
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail=f"Version {version} already exists")

    content = await file.read()
    if not content.startswith(_ZIP_MAGIC):
        raise HTTPException(status_code=400, detail="File is not a valid ZIP archive")

    object_key = object_key_for(app, version)
    try:
        await run_in_threadpool(
            minio_storage.upload_bytes, object_key, content, content_type="application/zip")
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"MinIO upload failed: {str(e)[:200]}")

    digest, size = checksum_of(content)
    record = DesktopAppVersion(
        app=app,
        version=version,
        object_key=object_key,
        notes=notes.strip() or None,
        mandatory=mandatory,
        sha256=digest,
        size_bytes=size,
    )
    session.add(record)
    await session.commit()
    await session.refresh(record)
    return record


@router.post("/version", response_model=VersionRecordResponse, status_code=status.HTTP_201_CREATED)
async def register_desktop_app_version(
    data: VersionRegister,
    session: AsyncSession = Depends(get_control_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """ZIP allaqachon MinIO'da bo'lsa (CI yuklagan) — versiyani ro'yxatga olish (`app`: pos | godex | food)."""
    _require_superadmin(current_user)
    app = app_kind(data.app)
    existing = await session.execute(
        select(DesktopAppVersion).where(
            DesktopAppVersion.app == app,
            DesktopAppVersion.version == data.version,
            DesktopAppVersion.deleted_at.is_(None),
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail=f"Version {data.version} already exists")
    try:
        found = await run_in_threadpool(minio_storage.file_exists, data.object_key)
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"MinIO unavailable: {str(e)[:200]}")
    if not found:
        raise HTTPException(
            status_code=400,
            detail=f"Object '{data.object_key}' not found in MinIO bucket '{MINIO_BUCKET}'",
        )

    # CI qo'ygan faylning o'zidan (bo'laklab) — o'qib bo'lmasa bo'sh qoladi, keyin fonda to'ldiriladi
    try:
        digest, size = await run_in_threadpool(hash_object, data.object_key)
    except Exception:  # noqa: BLE001
        digest, size = None, None
    record = DesktopAppVersion(
        app=app,
        version=data.version,
        object_key=data.object_key,
        notes=data.notes,
        mandatory=data.mandatory,
        sha256=digest,
        size_bytes=size,
    )
    session.add(record)
    await session.commit()
    await session.refresh(record)
    return record


@router.get("/version/history", response_model=list[VersionRecordResponse])
async def list_desktop_app_versions(
    session: AsyncSession = Depends(get_control_session),
    current_user: User = Depends(get_current_user_by_token),
    include_deleted: bool = False,
    skip: int = 0,
    limit: int = 100,
    app: Optional[str] = Query(None, description="Faqat shu dastur: `pos` | `godex` | `food`; berilmasa hammasi."),
):
    """Relizlar tarixi (har yozuvda `app`). Yozuvlar hech qachon fizik o'chirilmaydi —
    ro'yxatdan olib qo'yilganlarini ko'rish uchun include_deleted=true."""
    limit = clamp_limit(limit)
    if current_user.user_type not in (UserType.SUPERADMIN, UserType.ADMIN):
        raise HTTPException(status_code=403, detail="Not enough permissions")
    query = select(DesktopAppVersion).order_by(DesktopAppVersion.id.desc())
    if app:
        query = query.where(DesktopAppVersion.app == app_kind(app))
    if not include_deleted:
        query = query.where(DesktopAppVersion.deleted_at.is_(None))
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()
