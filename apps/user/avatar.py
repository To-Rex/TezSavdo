"""Profil surati — xodim va markaziy superadmin uchun (`/retail-admin/profile`).

Rasm serverda qayta ishlanadi (Pillow, alohida thread'da): EXIF bo'yicha to'g'rilanadi, markazdan
kvadrat kesiladi, 320×320 WEBP'ga aylantiriladi (shaffoflik saqlanadi). Saqlash — mavjud rasm
ombori (`apps.product.images.store()`, prod'da MinIO): `avatars/tenant/<tid>/<uid>.webp` yoki
`avatars/control/<uid>.webp`. Hisob jadvalida faqat `avatar_updated_at` belgisi (bor/yo'q + versiya).

Manzil `/retail-admin/profile/avatar?v=...` — faqat kirgan foydalanuvchi O'Z suratini oladi
(panel cookie'si orqali, boshqa odamning surati ochilmaydi). Hech narsa saqlanmaydi/o'chirilmaydi
tarixda — surat almashtiriladi yoki olib tashlanadi.
"""
from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Optional

from fastapi import HTTPException

from apps.product import images

CONTROL = "CONTROL"
TENANT = "TENANT"
CUSTOMER = "CUSTOMER"
AVATAR_SIZE = 320
AVATAR_QUALITY = 85
MAX_BYTES = 5 * 1024 * 1024
AVATAR_PATH = "/retail-admin/profile/avatar"
USER_AVATAR_PATH = "/retail-admin/users/{user_id}/avatar"
SUPERADMIN_AVATAR_PATH = "/retail-admin/superadmins/{user_id}/avatar"
CUSTOMER_MOBILE_AVATAR_PATH = "/api/v1/mobile/me/avatar"
CUSTOMER_WEB_AVATAR_PATH = "/mijoz/profil/avatar"
CUSTOMER_ADMIN_AVATAR_PATH = "/retail-admin/customers/avatar/{account_id}"
TENANT_PREFIX = "avatars/tenant"
CONTROL_PREFIX = "avatars/control"
CUSTOMER_PREFIX = "avatars/customer"


def object_key(owner_kind: str, tenant_id: Optional[int], user_id: int) -> str:
    if owner_kind == CONTROL:
        return f"{CONTROL_PREFIX}/{int(user_id)}.webp"
    if owner_kind == CUSTOMER:
        return f"{CUSTOMER_PREFIX}/{int(user_id)}.webp"
    if tenant_id is None:
        raise HTTPException(status_code=400, detail="Kompaniya aniqlanmadi")
    return f"{TENANT_PREFIX}/{int(tenant_id)}/{int(user_id)}.webp"


def version_of(updated_at: Optional[datetime]) -> Optional[int]:
    # Mikrosoniya — bir sekund ichida almashtirilsa ham manzil (kesh) yangilanadi
    return int(updated_at.timestamp() * 1_000_000) if updated_at else None


def url(updated_at: Optional[datetime]) -> Optional[str]:
    if not updated_at:
        return None
    return f"{AVATAR_PATH}?v={version_of(updated_at)}"


def user_url(user_id: int, updated_at: Optional[datetime]) -> Optional[str]:
    """Xodimlar ro'yxatidagi surat manzili (joriy kompaniya doirasida)."""
    if not updated_at:
        return None
    return f"{USER_AVATAR_PATH.format(user_id=int(user_id))}?v={version_of(updated_at)}"


def superadmin_url(user_id: int, updated_at: Optional[datetime]) -> Optional[str]:
    """Superadminlar ro'yxatidagi surat manzili (markaziy baza)."""
    if not updated_at:
        return None
    return f"{SUPERADMIN_AVATAR_PATH.format(user_id=int(user_id))}?v={version_of(updated_at)}"


def customer_mobile_url(updated_at: Optional[datetime]) -> Optional[str]:
    """Mobil ilova / Telegram do'kon ilovasidagi mijoz surati (token bilan, `GET /api/v1/mobile/me/avatar`)."""
    if not updated_at:
        return None
    return f"{CUSTOMER_MOBILE_AVATAR_PATH}?v={version_of(updated_at)}"


def customer_web_url(updated_at: Optional[datetime]) -> Optional[str]:
    """Mijoz veb-kabinetidagi surat (cookie sessiyasi bilan, `GET /mijoz/profil/avatar`)."""
    if not updated_at:
        return None
    return f"{CUSTOMER_WEB_AVATAR_PATH}?v={version_of(updated_at)}"


def customer_admin_url(account_id: int, updated_at: Optional[datetime]) -> Optional[str]:
    """Admin panel «Mijozlar» sahifasidagi mijoz surati (bo'lim `customers` huquqi bilan)."""
    if not updated_at:
        return None
    return f"{CUSTOMER_ADMIN_AVATAR_PATH.format(account_id=int(account_id))}?v={version_of(updated_at)}"


def timestamp_for_user(user) -> Optional[datetime]:
    """Markaziy superadmin — `_control_row` dan, xodim — `User.avatar_updated_at` dan."""
    row = getattr(user, "_control_row", None)
    if row is not None:
        return getattr(row, "avatar_updated_at", None)
    return getattr(user, "avatar_updated_at", None)


def url_for_user(user) -> Optional[str]:
    if user is None:
        return None
    return url(timestamp_for_user(user))


def process(data: bytes) -> bytes:
    """Yuklangan baytlar → 320×320 WEBP. Xato — HTTPException 400/413 (o'zbekcha)."""
    if not data:
        raise HTTPException(status_code=400, detail="Rasm fayli bo'sh")
    if len(data) > MAX_BYTES:
        raise HTTPException(
            status_code=400,
            detail=f"Profil surati juda katta: {len(data) // (1024 * 1024)} MB — "
                   f"chegara {MAX_BYTES // (1024 * 1024)} MB",
        )
    img, _fmt = images.open_image(data)
    from PIL import Image, ImageOps

    square = ImageOps.fit(img, (AVATAR_SIZE, AVATAR_SIZE), Image.Resampling.LANCZOS, centering=(0.5, 0.5))
    return images.webp(square, AVATAR_QUALITY)


async def process_async(data: bytes) -> bytes:
    return await asyncio.to_thread(process, data)


async def store_bytes(owner_kind: str, tenant_id: Optional[int], user_id: int, data: bytes) -> bytes:
    """Rasmni qayta ishlab omborga yozadi; WEBP baytlarini qaytaradi. Chaqiruvchi commit qiladi."""
    blob = await process_async(data)
    key = object_key(owner_kind, tenant_id, user_id)
    try:
        await asyncio.to_thread(images.store().put, key, blob, "image/webp")
    except Exception as exc:  # noqa: BLE001 — MinIO yo'q / ulanmadi
        raise HTTPException(status_code=502, detail=f"Rasm omboriga yozilmadi: {str(exc)[:160]}")
    return blob


async def delete_bytes(owner_kind: str, tenant_id: Optional[int], user_id: int) -> None:
    key = object_key(owner_kind, tenant_id, user_id)
    try:
        await asyncio.to_thread(images.store().delete, key)
    except Exception:  # noqa: BLE001 — ombordagi fayl yo'q bo'lsa ham belgi olib tashlanadi
        pass


async def fetch_bytes(owner_kind: str, tenant_id: Optional[int], user_id: int) -> Optional[bytes]:
    key = object_key(owner_kind, tenant_id, user_id)
    try:
        return await asyncio.to_thread(images.store().get, key)
    except Exception:  # noqa: BLE001
        return None


def etag_of(data: bytes) -> str:
    return images.etag_of(data)


def image_response(request, data: Optional[bytes], missing: str = "Profil surati yo'q"):
    """Surat javobi — WEBP, ETag/304, private kesh (profil / ro'yxat / mijoz suratlari uchun bitta joy)."""
    from fastapi.responses import Response

    if not data:
        raise HTTPException(status_code=404, detail=missing)
    etag = etag_of(data)
    headers = {"ETag": etag, "Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"}
    if (request.headers.get("if-none-match") or "") == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=data, media_type="image/webp", headers=headers)
