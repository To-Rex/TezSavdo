"""Yuz terminali rasm qabul qilish (B8–B11).

Rasm **yopiq** kalitda saqlanadi (M8) — tovar rasmidan farqli, ochiq manzil yo'q, `sig` siz havola
yo'q. Faqat admin panel (fitnes bo'limi) va shu kompaniyaning ko'prigi, kalit bilan oladi.

Terminal chegarasi `docs/FITNESS_FACE_TERMINAL.md` 3-bo'limidan: 0-bosqichda aniqlangan
(`FDRecordDataMaxNum: 1500`, rasm JPEG). Hajm chegarasi konservativ — terminal 200 KB gacha qabul qiladi.
"""
from __future__ import annotations

import hashlib
import io
import logging
from typing import Optional

from apps.product.images import ImageStore, store as image_store

log = logging.getLogger(__name__)

MAX_UPLOAD = 8 * 1024 * 1024          # foydalanuvchi yuboradigan xom fayl
MAX_SIDE = 1280                       # eng katta tomon
JPEG_QUALITY = 88
MAX_BYTES = 400 * 1024                # terminalga ketadigan JPEG


class PhotoError(Exception):
    """Rasm qabul qilinmadi — `code` saytdagi xabar uchun barqaror kod."""

    def __init__(self, message: str, code: str = "PHOTO_REJECTED") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


def key_for(tenant_id: int, customer_id: int, version: str) -> str:
    """MinIO kaliti: `fitness/{kompaniya}/members/{mijoz}/face-{versiya}.jpg` (yopiq)."""
    return f"fitness/{int(tenant_id)}/members/{int(customer_id)}/face-{version}.jpg"


def to_jpeg(raw: bytes) -> bytes:
    """Har qanday rasmni terminal uchun JPEG ga keltiradi (o'lcham + hajm chegarasi bilan)."""
    if not raw:
        raise PhotoError("Rasm bo'sh", "PHOTO_REJECTED")
    if len(raw) > MAX_UPLOAD:
        raise PhotoError("Rasm juda katta (8 MB dan oshmasin)", "PHOTO_REJECTED")
    try:
        from PIL import Image, ImageOps
    except ImportError:          # pragma: no cover — Pillow loyihada doim bor
        raise PhotoError("Rasmni qayta ishlash mavjud emas", "PHOTO_REJECTED") from None
    try:
        image = Image.open(io.BytesIO(raw))
        image.load()
    except Exception:            # noqa: BLE001 — buzuq fayl yoki rasm emas
        raise PhotoError("Bu rasm fayli emas", "PHOTO_REJECTED") from None
    image = ImageOps.exif_transpose(image)
    if image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    if max(image.size) > MAX_SIDE:
        image.thumbnail((MAX_SIDE, MAX_SIDE))
    # hajm chegarasiga sig'guncha sifatni tushiramiz (terminal 400 KB dan kattasini rad etadi)
    quality = JPEG_QUALITY
    while True:
        buf = io.BytesIO()
        image.save(buf, format="JPEG", quality=quality, optimize=True)
        data = buf.getvalue()
        if len(data) <= MAX_BYTES or quality <= 45:
            break
        quality -= 8
    if len(data) > MAX_BYTES:
        raise PhotoError("Rasmni terminal hajmiga keltirib bo'lmadi", "PHOTO_REJECTED")
    return data


def digest(data: bytes) -> str:
    """Rasm versiyasi — mazmun bo'yicha (bir xil rasm ikki marta yozilmaydi)."""
    return hashlib.sha1(data).hexdigest()[:16]


def save(store: ImageStore | None, *, tenant_id: int, customer_id: int, raw: bytes) -> tuple[str, str]:
    """Rasmni saqlaydi. Qaytadi: (kalit, versiya). Ombor sinxron (MinIO / xotira)."""
    jpeg = to_jpeg(raw)
    version = digest(jpeg)
    key = key_for(tenant_id, customer_id, version)
    (store or image_store()).put(key, jpeg, "image/jpeg")
    return key, version


def staff_key_for(tenant_id: int, user_id: int, version: str) -> str:
    """Xodim rasmi: `fitness/{kompaniya}/staff/{xodim}/face-{versiya}.jpg` (yopiq; versiya o'qish qoidasi bir xil)."""
    return f"fitness/{int(tenant_id)}/staff/{int(user_id)}/face-{version}.jpg"


def save_staff(store: ImageStore | None, *, tenant_id: int, user_id: int, raw: bytes) -> tuple[str, str]:
    """Xodim rasmini saqlaydi (a'zo rasmi bilan bir xil o'lcham / hajm qoidasi). Qaytadi: (kalit, versiya)."""
    jpeg = to_jpeg(raw)
    version = digest(jpeg)
    key = staff_key_for(tenant_id, user_id, version)
    (store or image_store()).put(key, jpeg, "image/jpeg")
    return key, version


def delete(store: ImageStore | None, key: Optional[str]) -> None:
    """Rasm faylini o'chiradi (rozilik olib tashlanganda / a'zo o'chirilganda — B10)."""
    if not key:
        return
    try:
        (store or image_store()).delete(key)
    except Exception as e:                # noqa: BLE001 — fayl allaqachon yo'q bo'lishi mumkin
        log.debug("rasm o'chirilmadi (%s): %s", key, e)


def load(store: ImageStore | None, key: Optional[str]) -> Optional[bytes]:
    if not key:
        return None
    try:
        return (store or image_store()).get(key)
    except Exception as e:                # noqa: BLE001
        log.debug("rasm o'qilmadi (%s): %s", key, e)
        return None
