"""A'zo yuz rasmi: yuklash, rozilik, o'chirish (B8–B11, B38).

Uch manba (B11): brauzerdagi veb-kamera kadri, fayl yuklash, «terminalda suratga olish» (ko'prik
orqali — `fitness_terminal_pages.capture_for_member`). Mobil ilovadan selfi **qabul qilinmaydi**
(9-bo'lim, 3-savol) — birovning rasmini yuborish xavfi.

Rozilik (B10) — rasm saqlashning **majburiy sharti**: `face_consent_at` + kim belgiladi. Olib
tashlansa: odam hamma terminaldan o'chiriladi **va** rasm fayli serverdan o'chiriladi.
"""
from __future__ import annotations

import logging
from datetime import datetime

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer.models import Customer
from apps.fitness import bridge_sync as bsync
from apps.fitness import photos
from apps.fitness.models import FitnessMember
from apps.retail_admin.di import get_admin_user, role_value
from apps.retail_admin.fitness_pages import fitness_app
from apps.user.models import User
from config import tenancy
from config.database import get_async_session

log = logging.getLogger(__name__)

#: `fitness_pages` prefiksi `/retail-admin/fitness` — shu yerga qo'shiladi
router = APIRouter(prefix="/retail-admin/fitness", tags=["retail-admin"])

MANAGE_ROLES = ("SUPERADMIN", "ADMIN", "MANAGER")


def may_edit(user: User) -> bool:
    return role_value(user) in MANAGE_ROLES


async def _card(session: AsyncSession, customer_id: int, *, create: bool) -> FitnessMember | None:
    """A'zo kartasi. Mijoz bor-u kartasi yo'q bo'lsa (masalan 1C dan kelgan) — kerak bo'lsa yaratiladi."""
    member = (await session.execute(
        select(FitnessMember).where(FitnessMember.customer_id == customer_id))).scalar_one_or_none()
    if member is not None or not create:
        return member
    customer = (await session.execute(
        select(Customer).where(Customer.id == customer_id, Customer.deleted_at.is_(None)))).scalar_one_or_none()
    if customer is None:
        return None
    member = FitnessMember(customer_id=customer_id)
    session.add(member)
    await session.flush()
    return member


async def _body(request: Request) -> dict:
    try:
        data = await request.json()
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


@router.post("/members/{customer_id}/face")
async def upload_face(customer_id: int, request: Request, user: User = Depends(fitness_app),
                      session: AsyncSession = Depends(get_async_session)):
    """A'zo yuz rasmini yuklash (B8, B10). Rozilik belgilanmagan bo'lsa — rad etiladi."""
    if not may_edit(user):
        return JSONResponse({"error": "Rasmni faqat administrator yoki resepshn yuklaydi"}, status_code=403)
    data = await _body(request)
    member = await _card(session, customer_id, create=True)
    if member is None:
        return JSONResponse({"error": "A'zo topilmadi"}, status_code=404)
    if not member.face_consent_at and not bool(data.get("consent")):
        return JSONResponse({"error": "Avval a'zoning yuz rasmidan foydalanishga roziligini belgilang",
                             "code": "FACE_CONSENT_REQUIRED"}, status_code=400)
    raw = _decode_image(data.get("image") or "")
    if not raw:
        return JSONResponse({"error": "Rasm kelmadi", "code": "PHOTO_REJECTED"}, status_code=400)
    try:
        # kalit JORIY kompaniya bo'yicha (SUPERADMIN'ning `company_id` si yo'q — 0 ga tushib qolmasin)
        key, version = photos.save(None, tenant_id=tenancy.current_tenant_id() or (user.company_id or 0),
                                   customer_id=customer_id, raw=raw)
    except photos.PhotoError as e:
        return JSONResponse({"error": e.message, "code": e.code}, status_code=400)
    old = member.photo_key
    member.photo_key, member.photo_updated_at = key, datetime.now()
    if not member.face_consent_at:
        member.face_consent_at, member.face_consent_by = datetime.now(), user.username[:150]
    if old and old != key:
        photos.delete(None, old)
    # holat qayta hisoblanadi — belgi bilan, fonda (B16)
    await bsync.mark(session, customer_id=customer_id, reason="photo")
    await session.commit()
    return JSONResponse({"ok": True, "photo_version": version,
                         "message": "Rasm saqlandi — terminalga yuboriladi"})


@router.post("/members/{customer_id}/face/consent")
async def set_consent(customer_id: int, request: Request, user: User = Depends(fitness_app),
                      session: AsyncSession = Depends(get_async_session)):
    """Rozilikni belgilash yoki **olib tashlash** (B10).

    Olib tashlansa: rasm fayli o'chadi va odam hamma terminaldan olib tashlanadi.
    """
    if not may_edit(user):
        return JSONResponse({"error": "Ruxsat yo'q"}, status_code=403)
    data = await _body(request)
    given = bool(data.get("given"))
    member = await _card(session, customer_id, create=given)
    if member is None:
        return JSONResponse({"error": "A'zo topilmadi"}, status_code=404)
    if given:
        member.face_consent_at, member.face_consent_by = datetime.now(), user.username[:150]
    else:
        member.face_consent_at = member.face_consent_by = None
        key = member.photo_key
        member.photo_key, member.photo_updated_at = None, None
        photos.delete(None, key)                       # fayl serverdan o'chadi (B10)
    await bsync.mark(session, customer_id=customer_id, reason="consent")
    await session.commit()
    return JSONResponse({"ok": True, "consent": given})


@router.post("/members/{customer_id}/face/delete")
async def delete_face(customer_id: int, user: User = Depends(fitness_app),
                      session: AsyncSession = Depends(get_async_session)):
    """Rasmni o'chirish (rozilik qoladi). Odam terminaldan olib tashlanadi."""
    if not may_edit(user):
        return JSONResponse({"error": "Ruxsat yo'q"}, status_code=403)
    member = (await session.execute(
        select(FitnessMember).where(FitnessMember.customer_id == customer_id))).scalar_one_or_none()
    if member is None:
        return JSONResponse({"error": "A'zo topilmadi"}, status_code=404)
    key = member.photo_key
    member.photo_key, member.photo_updated_at = None, None
    photos.delete(None, key)
    await bsync.mark(session, customer_id=customer_id, reason="photo_deleted")
    await session.commit()
    return JSONResponse({"ok": True})


def _decode_image(value: str) -> bytes:
    """Veb-kamera kadri `data:image/…;base64,…` ko'rinishida keladi."""
    import base64

    text = str(value or "").strip()
    if not text:
        return b""
    if text.startswith("data:"):
        _, _, payload = text.partition(",")
        text = payload
    try:
        return base64.b64decode(text[:12_000_000])
    except Exception:  # noqa: BLE001
        return b""
