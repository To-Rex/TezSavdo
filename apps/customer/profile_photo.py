"""Mijoz profil surati — global `CustomerAccount` (mobil ilova, Telegram do'kon ilovasi va veb-kabinet).

Rasm boshqa profil suratlari kabi qayta ishlanadi (320×320 WEBP, EXIF to'g'rilanadi, markazdan kesiladi)
va MinIO'ga `avatars/customer/<account_id>.webp` kaliti bilan yoziladi (`apps/user/avatar.py`).
Hisobda faqat `avatar_updated_at` belgisi (bor/yo'q + versiya). Chaqiruvchi `control.commit()` qiladi.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import HTTPException

from apps.user import avatar


def mobile_url(account) -> Optional[str]:
    return avatar.customer_mobile_url(getattr(account, "avatar_updated_at", None))


def web_url(account) -> Optional[str]:
    return avatar.customer_web_url(getattr(account, "avatar_updated_at", None))


async def store(account, data: bytes) -> datetime:
    """Rasmni tekshirib, qayta ishlab omborga yozadi va hisob vaqt belgisini yangilaydi (commit — chaqiruvchida)."""
    if not data:
        raise HTTPException(status_code=400, detail="Rasm fayli bo'sh")
    if len(data) > avatar.MAX_BYTES:
        raise HTTPException(
            status_code=400,
            detail=f"Profil surati juda katta: {len(data) // (1024 * 1024)} MB — "
                   f"chegara {avatar.MAX_BYTES // (1024 * 1024)} MB",
        )
    await avatar.store_bytes(avatar.CUSTOMER, None, int(account.id), data)
    when = datetime.now()
    account.avatar_updated_at = when
    return when


async def remove(account) -> None:
    """Suratni ombordan olib tashlaydi va belgini tozalaydi (commit — chaqiruvchida)."""
    await avatar.delete_bytes(avatar.CUSTOMER, None, int(account.id))
    account.avatar_updated_at = None


async def fetch(account) -> Optional[bytes]:
    return await avatar.fetch_bytes(avatar.CUSTOMER, None, int(account.id))


async def image(request, account):
    """Profil surati javobi (WEBP, ETag/304). Surat yo'q — 404."""
    if not getattr(account, "avatar_updated_at", None):
        raise HTTPException(status_code=404, detail="Profil surati yo'q")
    return avatar.image_response(request, await fetch(account))
