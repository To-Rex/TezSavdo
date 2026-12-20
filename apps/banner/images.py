"""Banner rasmi: 3:4 nisbat (markazdan kesiladi), ~600×800 WEBP (kichigi kattalashtirilmaydi) → MinIO → public manzil
`/api/v1/mobile/companies/{tenant}/banners/{id}/image?v=<versiya>`. Ombor va tekshiruv tovar rasmi bilan bir xil."""
from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Optional

from fastapi import HTTPException

from apps.product import images as IMG

BANNER_W, BANNER_H = 600, 800
QUALITY = 85
IMAGE_PATH = "/api/v1/mobile/companies/{tenant_id}/banners/{banner_id}/image"


def object_key(tenant_id: int, banner_id: int) -> str:
    return f"banners/{tenant_id}/{banner_id}.webp"


def process(data: bytes) -> bytes:
    from PIL import Image

    img, _fmt = IMG.open_image(data)
    w, h = img.size
    target = BANNER_W / BANNER_H
    if abs(w / h - target) > 0.01:            # 3:4 ga markazdan kesish
        if w / h > target:
            new_w = int(h * target)
            img = img.crop(((w - new_w) // 2, 0, (w - new_w) // 2 + new_w, h))
        else:
            new_h = int(w / target)
            img = img.crop((0, (h - new_h) // 2, w, (h - new_h) // 2 + new_h))
    if img.width > BANNER_W:
        img = img.resize((BANNER_W, BANNER_H), Image.Resampling.LANCZOS)
    return IMG.webp(img, QUALITY)


def image_url(tenant_id: Optional[int], banner_id: int, updated_at: Optional[datetime], base: Optional[str] = None) -> Optional[str]:
    if not updated_at or tenant_id is None:
        return None
    base = IMG.public_base() if base is None else base
    return f"{base}{IMAGE_PATH.format(tenant_id=tenant_id, banner_id=banner_id)}?v={IMG.version_of(updated_at)}"


async def save(tenant_id: int, banner, data: bytes) -> int:
    out = await asyncio.to_thread(process, data)
    try:
        await asyncio.to_thread(IMG.store().put, object_key(tenant_id, banner.id), out, "image/webp")
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Rasm omboriga yozilmadi: {str(e)[:160]}")
    banner.image_updated_at = datetime.now().replace(microsecond=0)
    return len(out)


async def fetch(tenant_id: int, banner_id: int) -> Optional[bytes]:
    try:
        return await asyncio.to_thread(IMG.store().get, object_key(tenant_id, banner_id))
    except Exception:  # noqa: BLE001
        return None
