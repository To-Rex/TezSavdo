"""Tovar rasmi: yuklash → server o'zi qayta ishlaydi → ikki o'lcham → MinIO → public manzil.

Qayta ishlash (Pillow, alohida thread'da — event loop band bo'lmaydi):
- EXIF bo'yicha to'g'rilash (telefon rasmlari yotiq kelmasin), animatsiyadan birinchi kadr;
- **large** — eng uzun tomoni ≤ 1200 px (kattasi kichraytiriladi, kichigi kattalashtirilmaydi),
  WEBP sifat 85, method 6 — ko'z ilg'amas yo'qotish, hajm JPEG'dan 3–5 barobar kam;
- **thumb** — 300×300, markazdan kesilgan kvadrat (ro'yxatlar/katalog kartalari uchun), WEBP sifat 80;
- **card** — 400×400 kvadrat, rasm **kesilmaydi** (to'liq sig'adi, bo'sh joy shaffof) — mijoz ilovasi kartasi
  (`image_url`), ~100 KB; eski rasmlarda birinchi so'rovda `large` dan yasaladi;
- shaffoflik (PNG alpha) saqlanadi.

Saqlash: MinIO (`products/{tenant}/{product}/large.webp`, `thumb.webp`); tovarda faqat
`products.image_updated_at` belgisi (bor/yo'q + versiya). Manzil public (token shart emas):
`/api/v1/mobile/companies/{tenant}/products/{id}/image?size=large|thumb&v=<versiya>` — kesh 1 kun,
rasm almashsa `v` o'zgaradi. 1C hozircha rasm yubormaydi; keyinchalik `image_url` kelsa shu
konveyerdan o'tkaziladi. Testlar uchun xotira ombori (`use_store`).
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import os
from datetime import datetime
from typing import Optional, Protocol

from fastapi import HTTPException

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 50_000_000              # 50 MP dan katta rasm — rad (xotira bombasi)
LARGE_MAX = 1200
THUMB_SIZE = 300
LARGE_QUALITY = 85
THUMB_QUALITY = 80
CARD_SIZE = 400
CARD_QUALITY = 82
SIZES = ("large", "thumb", "card")
ALLOWED_FORMATS = ("PNG", "JPEG", "WEBP", "GIF", "BMP", "TIFF")
IMAGE_PATH = "/api/v1/mobile/companies/{tenant_id}/products/{product_id}/image"


# ---------- ombor ----------
class ImageStore(Protocol):
    def put(self, key: str, data: bytes, content_type: str) -> None: ...
    def get(self, key: str) -> Optional[bytes]: ...
    def delete(self, key: str) -> None: ...


class MinioImageStore:
    """Prod: MinIO (kassa relizlari bilan bir xil bucket)."""

    def put(self, key: str, data: bytes, content_type: str) -> None:
        from services import minio_storage
        minio_storage.upload_bytes(key, data, content_type)

    def get(self, key: str) -> Optional[bytes]:
        from services import minio_storage
        buf = minio_storage.get_object(key)
        return buf.getvalue() if buf is not None else None

    def delete(self, key: str) -> None:
        from services import minio_storage
        minio_storage.delete_file(key)


class MemoryImageStore:
    """Testlar / MinIO'siz muhit: jarayon xotirasida."""

    def __init__(self):
        self.objects: dict[str, bytes] = {}

    def put(self, key: str, data: bytes, content_type: str) -> None:
        self.objects[key] = data

    def get(self, key: str) -> Optional[bytes]:
        return self.objects.get(key)

    def delete(self, key: str) -> None:
        self.objects.pop(key, None)


_store: Optional[ImageStore] = None


def store() -> ImageStore:
    global _store
    if _store is None:
        _store = MinioImageStore()
    return _store


def use_store(s: Optional[ImageStore]) -> None:
    """Omborni almashtirish (testlar: `MemoryImageStore()`); None — standart MinIO."""
    global _store
    _store = s


def object_key(tenant_id: int, product_id: int, size: str) -> str:
    return f"products/{tenant_id}/{product_id}/{size}.webp"


# ---------- qayta ishlash ----------
def open_image(data: bytes):
    """Yuklangan baytlar → Pillow rasm (EXIF bo'yicha to'g'rilangan, RGB/RGBA) va format. Xato — HTTPException 400.
    Tovar, kategoriya va banner rasmlari shu tekshiruvdan o'tadi."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    if not data:
        raise HTTPException(status_code=400, detail="Rasm fayli bo'sh")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail=f"Rasm juda katta: {len(data) // (1024 * 1024)} MB — chegara {MAX_UPLOAD_BYTES // (1024 * 1024)} MB")
    try:
        img = Image.open(io.BytesIO(data))
        fmt = (img.format or "").upper()
        if fmt not in ALLOWED_FORMATS:
            shown = fmt or "noma'lum"
            raise HTTPException(status_code=400, detail=f"Rasm turi qo'llanmaydi: {shown} (PNG, JPEG, WEBP, GIF, BMP, TIFF)")
        if img.width * img.height > MAX_PIXELS:
            raise HTTPException(status_code=400, detail=f"Rasm o'lchami juda katta: {img.width}×{img.height} (chegara 50 MP)")
        if getattr(img, "is_animated", False):
            img.seek(0)                              # animatsiya — birinchi kadr
        img.load()
        img = ImageOps.exif_transpose(img) or img
    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as e:
        raise HTTPException(status_code=400, detail=f"Rasm o'qilmadi — fayl buzilgan yoki rasm emas ({str(e)[:80]})")

    has_alpha = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)
    return img.convert("RGBA" if has_alpha else "RGB"), fmt


def webp(img, quality: int) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "WEBP", quality=quality, method=6)
    return buf.getvalue()


def card_of(img):
    """400×400 kvadrat: rasm to'liq sig'adi (kesilmaydi), atrofi shaffof."""
    from PIL import Image

    im = img.copy()
    im.thumbnail((CARD_SIZE, CARD_SIZE), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (CARD_SIZE, CARD_SIZE), (255, 255, 255, 0))
    canvas.paste(im, ((CARD_SIZE - im.width) // 2, (CARD_SIZE - im.height) // 2), im if im.mode == "RGBA" else None)
    return canvas


def card_from_large(large_webp: bytes) -> bytes:
    """Eski rasm uchun karta varianti (`large` dan)."""
    img, _fmt = open_image(large_webp)
    return webp(card_of(img), CARD_QUALITY)


def process(data: bytes) -> tuple[dict[str, bytes], dict]:
    """Rasm baytlari → {"large": webp, "thumb": webp, "card": webp}, meta (width, height, source_bytes, format).
    Xato — HTTPException 400 (o'zbekcha)."""
    from PIL import Image, ImageOps

    img, fmt = open_image(data)
    large = img.copy()
    large.thumbnail((LARGE_MAX, LARGE_MAX), Image.Resampling.LANCZOS)      # faqat kichraytiradi, nisbat saqlanadi
    thumb = ImageOps.fit(img, (THUMB_SIZE, THUMB_SIZE), Image.Resampling.LANCZOS, centering=(0.5, 0.5))
    out: dict[str, bytes] = {}
    for name, im, quality in (("large", large, LARGE_QUALITY), ("thumb", thumb, THUMB_QUALITY), ("card", card_of(img), CARD_QUALITY)):
        out[name] = webp(im, quality)
    meta = {"width": large.width, "height": large.height, "source_bytes": len(data), "format": fmt,
            "large_bytes": len(out["large"]), "thumb_bytes": len(out["thumb"]), "card_bytes": len(out["card"])}
    return out, meta


async def process_async(data: bytes) -> tuple[dict[str, bytes], dict]:
    return await asyncio.to_thread(process, data)


# ---------- manzillar ----------
def public_base() -> str:
    return os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")


def version_of(updated_at: Optional[datetime]) -> Optional[int]:
    return int(updated_at.timestamp()) if updated_at else None


def image_url(tenant_id: Optional[int], product_id: int, updated_at: Optional[datetime], size: str = "large",
              base: Optional[str] = None) -> Optional[str]:
    """Rasm manzili; rasm yo'q (`updated_at` None) yoki tenant noma'lum — None."""
    if not updated_at or tenant_id is None:
        return None
    base = public_base() if base is None else base
    return f"{base}{IMAGE_PATH.format(tenant_id=tenant_id, product_id=product_id)}?size={size}&v={version_of(updated_at)}"


def image_urls(tenant_id: Optional[int], product_id: int, updated_at: Optional[datetime],
               base: Optional[str] = None) -> tuple[Optional[str], Optional[str]]:
    """(image_url — large, thumb_url)."""
    return (image_url(tenant_id, product_id, updated_at, "large", base),
            image_url(tenant_id, product_id, updated_at, "thumb", base))


def card_url(tenant_id: Optional[int], product_id: int, updated_at: Optional[datetime],
             base: Optional[str] = None) -> Optional[str]:
    """Mijoz ilovasi kartasi uchun (400×400, kesilmagan)."""
    return image_url(tenant_id, product_id, updated_at, "card", base)


def product_image_url(product, size: str) -> Optional[str]:
    """ORM `Product.image_url` / `thumb_url` xususiyatlari uchun — joriy tenant (so'rov) bo'yicha."""
    from config import tenancy
    return image_url(tenancy.current_tenant_id(), product.id, getattr(product, "image_updated_at", None), size)


# ---------- saqlash / o'chirish / o'qish ----------
async def save_product_image(tenant_id: int, product, data: bytes, *, uploaded_by: str = "") -> dict:
    """Rasmni qayta ishlab ikkala o'lchamni omborga yozadi, `product.image_updated_at` ni yangilaydi.
    Chaqiruvchi commit qiladi. Xato — HTTPException (400 rasm, 502 ombor)."""
    files, meta = await process_async(data)
    try:
        for size in SIZES:
            await asyncio.to_thread(store().put, object_key(tenant_id, product.id, size), files[size], "image/webp")
    except Exception as e:  # noqa: BLE001 — MinIO yo'q / ulanmadi
        raise HTTPException(status_code=502, detail=f"Rasm omboriga yozilmadi: {str(e)[:160]}")
    product.image_updated_at = datetime.now().replace(microsecond=0)
    try:
        # Platforma rasmlari indeksi (boshqa kompaniyalarga shtrix-kod bo'yicha taklif) — xatosi yuklashni buzmaydi
        from apps.product import image_pool
        await image_pool.on_saved(tenant_id, product, files["large"])
    except Exception:  # noqa: BLE001
        pass
    meta["uploaded_by"] = uploaded_by
    meta["large_kb"] = round(meta["large_bytes"] / 1024)
    meta["thumb_kb"] = round(meta["thumb_bytes"] / 1024)
    return meta


async def delete_product_image(tenant_id: int, product) -> bool:
    """Rasmni olib tashlash; rasm yo'q edi — False. Chaqiruvchi commit qiladi."""
    had = getattr(product, "image_updated_at", None) is not None
    for size in SIZES:
        try:
            await asyncio.to_thread(store().delete, object_key(tenant_id, product.id, size))
        except Exception:  # noqa: BLE001 — ombordagi fayl yo'q bo'lsa ham belgi olib tashlanadi
            pass
    product.image_updated_at = None
    try:
        from apps.product import image_pool
        await image_pool.on_deleted(tenant_id, product)
    except Exception:  # noqa: BLE001
        pass
    return had


async def fetch(tenant_id: int, product_id: int, size: str) -> Optional[bytes]:
    if size not in SIZES:
        return None
    try:
        data = await asyncio.to_thread(store().get, object_key(tenant_id, product_id, size))
    except Exception:  # noqa: BLE001
        return None
    if data is None and size == "card":
        # Karta varianti qo'shilishidan oldingi rasm — `large` dan bir marta yasab saqlanadi
        large = await fetch(tenant_id, product_id, "large")
        if large is None:
            return None
        try:
            data = await asyncio.to_thread(card_from_large, large)
            await asyncio.to_thread(store().put, object_key(tenant_id, product_id, "card"), data, "image/webp")
        except Exception:  # noqa: BLE001
            return None
    return data


def etag_of(data: bytes) -> str:
    return '"' + hashlib.sha256(data).hexdigest()[:32] + '"'
