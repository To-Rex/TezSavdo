"""Brend rasmi / logotipi: yuklash → server o'zi qayta ishlaydi → MinIO → public manzil.

Shaffoflik saqlanadi, rasm **kesilmaydi** — 300×300 ichiga sig'diriladi (kichigi kattalashtirilmaydi),
WEBP. Saqlash: `brands/{tenant}/{brand}.webp`; brendda faqat `image_updated_at` belgisi.
Manzil public: `/api/v1/mobile/companies/{tenant}/brands/{id}/image?v=<versiya>`.
Ombor va tekshiruv tovar rasmi bilan bir xil (`apps.product.images`).
"""
from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Optional

from fastapi import HTTPException

from apps.product import images as IMG

LOGO_MAX = 300
QUALITY = 90
IMAGE_PATH = "/api/v1/mobile/companies/{tenant_id}/brands/{brand_id}/image"


def object_key(tenant_id: int, brand_id: int) -> str:
    return f"brands/{tenant_id}/{brand_id}.webp"


def process(data: bytes) -> bytes:
    from PIL import Image

    img, _fmt = IMG.open_image(data)
    img.thumbnail((LOGO_MAX, LOGO_MAX), Image.Resampling.LANCZOS)
    return IMG.webp(img, QUALITY)


def image_url(
    tenant_id: Optional[int],
    brand_id: int,
    updated_at: Optional[datetime],
    base: Optional[str] = None,
) -> Optional[str]:
    if not updated_at or tenant_id is None:
        return None
    base = IMG.public_base() if base is None else base
    return f"{base}{IMAGE_PATH.format(tenant_id=tenant_id, brand_id=brand_id)}?v={IMG.version_of(updated_at)}"


async def save(tenant_id: int, brand, data: bytes) -> int:
    """Qayta ishlab omborga yozadi, `brand.image_updated_at` yangilanadi (chaqiruvchi commit qiladi). Hajm (bayt)."""
    out = await asyncio.to_thread(process, data)
    try:
        await asyncio.to_thread(IMG.store().put, object_key(tenant_id, brand.id), out, "image/webp")
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Rasm omboriga yozilmadi: {str(e)[:160]}")
    brand.image_updated_at = datetime.now().replace(microsecond=0)
    return len(out)


async def delete(tenant_id: int, brand) -> bool:
    had = brand.image_updated_at is not None
    try:
        await asyncio.to_thread(IMG.store().delete, object_key(tenant_id, brand.id))
    except Exception:  # noqa: BLE001
        pass
    brand.image_updated_at = None
    return had


async def fetch(tenant_id: int, brand_id: int) -> Optional[bytes]:
    try:
        return await asyncio.to_thread(IMG.store().get, object_key(tenant_id, brand_id))
    except Exception:  # noqa: BLE001
        return None
