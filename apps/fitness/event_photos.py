"""Terminal hodisasi surati — kim o'tdi / kim rad etildi / notanish yuz (egasining talabi, 2026-12-03).

Terminal har o'tishda surat saqlaydi (haqiqiy DS-K1T343EFWX: hodisada `pictureURL`, JPEG ~30–50 KB, bir necha
kun turadi). Ko'prik hodisani yuboradi, server javobida qaysi hodisaning suratini xohlashini aytadi
(`wanted`), ko'prik suratni terminaldan olib alohida yuklaydi (`POST /fitness/bridge/events/photo`).

Qoidalar (yumshatma):

  * **Rejim** (`fitness_settings.event_photo_mode`): 0 — surat olinmaydi; 1 — faqat notanish va rad etilgan
    urinishlar (STANDART); 2 — barcha o'tishlar ham. Notanish odamning yuzi — shaxsiy ma'lumot, u rozilik
    bermagan, shuning uchun hammasi standart emas.
  * **Yopiq ombor**: a'zo rasmi kabi (`photos.py`) — ochiq manzil yo'q, admin panel orqali, faqat `VIEW_ROLES`.
  * **Muddat** (`event_photo_days`, standart 30): eski surat o'chiriladi (`purge`); hodisaning o'zi o'chganda
    surati ham (`drop_for_events`) — omborda egasiz fayl qolmaydi.
  * Surat **qayta kodlanadi** (EXIF va boshqa metama'lumot tashlanadi, o'lcham chegaralanadi).
"""
from __future__ import annotations

import io
import logging
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.fitness.photos import PhotoError
from apps.product.images import ImageStore, store as image_store

log = logging.getLogger(__name__)

MODE_OFF, MODE_DENIED, MODE_ALL = 0, 1, 2
MODE_TITLES = {MODE_OFF: "Olinmaydi", MODE_DENIED: "Notanish va rad etilgan",       # standart
               MODE_ALL: "Barcha o'tishlar"}
DENIED_KINDS = frozenset({"STRANGER", "FACE_DENIED"})
PASS_KINDS = frozenset({"FACE_OK", "CARD_OK"})
#: suratni kim ko'radi — administrator va menejer (egasining tasdig'i bilan taklif, 2026-12-03)
VIEW_ROLES = ("SUPERADMIN", "ADMIN", "MANAGER")

MAX_UPLOAD = 1024 * 1024        # ko'prik yuboradigan xom fayl (terminal surati ~50 KB)
MAX_SIDE = 800
JPEG_QUALITY = 82
THUMB_SIDE = 160                # ro'yxatdagi kichik surat (~5 KB) — sahifa yengil ochilsin


def wanted(mode: int, kind: str) -> bool:
    """Shu turdagi hodisaning surati kerakmi."""
    if mode >= MODE_ALL:
        return kind in DENIED_KINDS or kind in PASS_KINDS
    if mode == MODE_DENIED:
        return kind in DENIED_KINDS
    return False


def key_for(tenant_id: int, event_id: int) -> str:
    """MinIO kaliti (yopiq): `fitness/{kompaniya}/events/{hodisa}.jpg`."""
    return f"fitness/{int(tenant_id)}/events/{int(event_id)}.jpg"


def thumb_key(key: str) -> str:
    return key[:-4] + "-t.jpg" if key.endswith(".jpg") else key + "-t"


def to_jpeg(raw: bytes) -> bytes:
    """Ko'prik yuborgan surat → toza JPEG (metama'lumotsiz, eng katta tomoni `MAX_SIDE`)."""
    return _encode(raw, MAX_SIDE, JPEG_QUALITY)


def _encode(raw: bytes, side: int, quality: int) -> bytes:
    if not raw:
        raise PhotoError("Surat bo'sh", "PHOTO_REJECTED")
    if len(raw) > MAX_UPLOAD:
        raise PhotoError("Surat juda katta", "PHOTO_REJECTED")
    try:
        from PIL import Image, ImageOps
    except ImportError:          # pragma: no cover — Pillow loyihada doim bor
        raise PhotoError("Suratni qayta ishlash mavjud emas", "PHOTO_REJECTED") from None
    try:
        image = Image.open(io.BytesIO(raw))
        image.load()
    except Exception:            # noqa: BLE001 — buzuq fayl yoki surat emas
        raise PhotoError("Bu surat fayli emas", "PHOTO_REJECTED") from None
    image = ImageOps.exif_transpose(image)
    if image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    if max(image.size) > side:
        image.thumbnail((side, side))
    buf = io.BytesIO()
    image.save(buf, format="JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def save(store: ImageStore | None, *, tenant_id: int, event_id: int, raw: bytes) -> str:
    """Suratni (va ro'yxat uchun kichigini) saqlaydi. Qaytadi: asosiy kalit."""
    big = to_jpeg(raw)
    small = _encode(big, THUMB_SIDE, 78)
    key = key_for(tenant_id, event_id)
    target = store or image_store()
    target.put(key, big, "image/jpeg")
    target.put(thumb_key(key), small, "image/jpeg")
    return key


def remove(store: ImageStore | None, key: Optional[str]) -> None:
    if not key:
        return
    target = store or image_store()
    for name in (key, thumb_key(key)):
        try:
            target.delete(name)
        except Exception as e:   # noqa: BLE001 — fayl allaqachon yo'q bo'lishi mumkin
            log.debug("hodisa surati o'chirilmadi (%s): %s", name, e)


def load(store: ImageStore | None, key: Optional[str], *, thumb: bool = False) -> Optional[bytes]:
    if not key:
        return None
    target = store or image_store()
    try:
        if thumb:
            data = target.get(thumb_key(key))
            if data:
                return data
        return target.get(key)
    except Exception as e:       # noqa: BLE001
        log.debug("hodisa surati o'qilmadi (%s): %s", key, e)
        return None


async def purge(session: AsyncSession, *, now: datetime, days: int, store: ImageStore | None = None,
                limit: int = 2000) -> int:
    """`event_photo_days` dan eski suratlar: fayl o'chiriladi, hodisa qoladi. Qaytadi: nechta."""
    from apps.fitness.models import FitnessTerminalEvent

    rows = (await session.execute(
        select(FitnessTerminalEvent).where(FitnessTerminalEvent.photo_key.is_not(None),
                                           FitnessTerminalEvent.happened_at < now - timedelta(days=max(1, days)))
        .limit(limit))).scalars().all()
    for row in rows:
        remove(store, row.photo_key)
        row.photo_key = None
    return len(rows)


async def drop_for_events(session: AsyncSession, condition, *, store: ImageStore | None = None) -> int:
    """O'chiriladigan hodisalarning suratlari (hodisa bilan birga — omborda egasiz fayl qolmasin)."""
    from apps.fitness.models import FitnessTerminalEvent

    keys = (await session.execute(
        select(FitnessTerminalEvent.photo_key).where(condition, FitnessTerminalEvent.photo_key.is_not(None))
    )).scalars().all()
    for key in keys:
        remove(store, key)
    return len(keys)
