"""Tovar rasmini shtrix-kod bo'yicha internetdan qidirish (admin panel «Rasmni qidirish»).

Manba — Open Food Facts oilasi (ochiq, bepul, API kalitsiz): oziq-ovqat (`world.openfoodfacts.org`), kosmetika
(`world.openbeautyfacts.org`) va boshqa tovarlar (`world.openproductsfacts.org`). Rasmlar CC BY-SA litsenziyasida —
javobda `source`/`license` ko'rsatiladi. O'zbekiston rasmiy manbalari (Tasnif/MXIK, GS1, ASL BELGI) rasm bermaydi,
shuning uchun qidiruv faqat shtrix-kod bo'yicha; topilmasa qo'lda yuklash avvalgidek.

Xavfsizlik: tashqi rasm faqat shu manbalarning rasm hostlaridan yuklab olinadi (`ALLOWED_IMAGE_HOSTS`) — admin
ixtiyoriy URL bera olmaydi (SSRF yo'q); hajm `images.MAX_UPLOAD_BYTES`, vaqt chegarasi, faqat `image/*`.
Yuklangan rasm oddiy yuklash yo'lidan o'tadi (`images.save_product_image`: EXIF, WEBP, large/thumb/card).
Testlarda `use_fetcher()` bilan tarmoq almashtiriladi.
"""
from __future__ import annotations

import asyncio
import re
from typing import Awaitable, Callable, Optional
from urllib.parse import urlparse

import httpx

from apps.product import images

SOURCES: tuple[tuple[str, str, str], ...] = (
    ("openfoodfacts", "Open Food Facts", "https://world.openfoodfacts.org/api/v2/product/{code}.json"),
    ("openbeautyfacts", "Open Beauty Facts", "https://world.openbeautyfacts.org/api/v2/product/{code}.json"),
    ("openproductsfacts", "Open Products Facts", "https://world.openproductsfacts.org/api/v2/product/{code}.json"),
)
ALLOWED_IMAGE_HOSTS = (
    "images.openfoodfacts.org", "static.openfoodfacts.org",
    "images.openbeautyfacts.org", "static.openbeautyfacts.org",
    "images.openproductsfacts.org", "static.openproductsfacts.org",
    "images.openpetfoodfacts.org", "static.openpetfoodfacts.org",
)
LICENSE = "CC BY-SA 3.0 (Open Food Facts hamjamiyati)"
FIELDS = "code,product_name,product_name_uz,product_name_ru,product_name_en,brands,quantity,image_url,image_front_url,image_small_url,image_front_small_url,image_thumb_url"
TIMEOUT = 8.0
USER_AGENT = "TezSavdo-Retail-Admin/1.0 (product image lookup; https://market.mxsoft.uz)"
MAX_BARCODES = 5

# (method, url) → (status, headers, body) — testlar almashtiradi
Fetcher = Callable[[str], Awaitable[tuple[int, dict, bytes]]]
_fetcher: Optional[Fetcher] = None


def use_fetcher(f: Optional[Fetcher]) -> None:
    global _fetcher
    _fetcher = f


async def _get(url: str, *, max_bytes: int) -> tuple[int, dict, bytes]:
    if _fetcher is not None:
        return await _fetcher(url)
    async with httpx.AsyncClient(timeout=httpx.Timeout(TIMEOUT), follow_redirects=True,
                                 headers={"User-Agent": USER_AGENT}) as client:
        async with client.stream("GET", url) as resp:
            chunks, size = [], 0
            async for part in resp.aiter_bytes():
                size += len(part)
                if size > max_bytes:
                    raise ValueError("too large")
                chunks.append(part)
            return resp.status_code, {k.lower(): v for k, v in resp.headers.items()}, b"".join(chunks)


def normalize_barcode(value: str) -> str:
    return re.sub(r"\D", "", str(value or ""))


def _pick_name(p: dict) -> str:
    for key in ("product_name_uz", "product_name_ru", "product_name", "product_name_en"):
        if (p.get(key) or "").strip():
            return p[key].strip()
    return ""


def _candidate(source_id: str, source_name: str, code: str, p: dict) -> Optional[dict]:
    image = (p.get("image_front_url") or p.get("image_url") or "").strip()
    if not image or not allowed_image_url(image):
        return None
    thumb = (p.get("image_front_small_url") or p.get("image_small_url") or p.get("image_thumb_url") or image).strip()
    if not allowed_image_url(thumb):
        thumb = image
    return {
        "source": source_id, "source_name": source_name, "barcode": code,
        "name": _pick_name(p), "brand": (p.get("brands") or "").strip(), "quantity": (p.get("quantity") or "").strip(),
        "image_url": image, "thumb_url": thumb, "license": LICENSE,
    }


def allowed_image_url(url: str) -> bool:
    try:
        u = urlparse(url)
    except ValueError:
        return False
    return u.scheme == "https" and (u.hostname or "").lower() in ALLOWED_IMAGE_HOSTS


async def lookup(barcodes: list[str]) -> dict:
    """Shtrix-kodlar bo'yicha nomzodlar: {"candidates": [...], "checked": [...], "errors": [...]}.
    Har manba va har kod uchun bitta so'rov (parallel); topilmagani xato emas."""
    import json

    codes = []
    for b in barcodes:
        code = normalize_barcode(b)
        if len(code) >= 8 and code not in codes:
            codes.append(code)
    codes = codes[:MAX_BARCODES]
    out: dict = {"candidates": [], "checked": codes, "errors": []}
    if not codes:
        return out

    async def one(source_id: str, source_name: str, tpl: str, code: str):
        url = tpl.format(code=code) + "?fields=" + FIELDS
        try:
            status, _headers, body = await _get(url, max_bytes=2 * 1024 * 1024)
        except Exception as e:  # noqa: BLE001 — tarmoq/timeout: manba o'tkazib yuboriladi
            out["errors"].append(f"{source_name}: {str(e)[:80] or type(e).__name__}")
            return None
        if status != 200:
            return None
        try:
            data = json.loads(body.decode("utf-8", "replace"))
        except ValueError:
            return None
        if int(data.get("status", 0) or 0) != 1 or not isinstance(data.get("product"), dict):
            return None
        return _candidate(source_id, source_name, code, data["product"])

    results = await asyncio.gather(*(one(sid, sname, tpl, code) for code in codes for sid, sname, tpl in SOURCES))
    seen: set[str] = set()
    for c in results:
        if c and c["image_url"] not in seen:
            seen.add(c["image_url"])
            out["candidates"].append(c)
    return out


async def download(url: str) -> bytes:
    """Ruxsat etilgan manbadan rasm baytlari. Xato — ValueError (o'zbekcha matn)."""
    if not allowed_image_url(url):
        raise ValueError("Rasm manzili ruxsat etilgan manbadan emas")
    try:
        status, headers, body = await _get(url, max_bytes=images.MAX_UPLOAD_BYTES)
    except ValueError:
        raise ValueError("Rasm juda katta")
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"Rasm yuklab olinmadi: {str(e)[:80] or type(e).__name__}")
    if status != 200:
        raise ValueError(f"Rasm yuklab olinmadi: HTTP {status}")
    ctype = (headers.get("content-type") or "").split(";")[0].strip().lower()
    if ctype and not ctype.startswith("image/"):
        raise ValueError(f"Manzil rasm emas ({ctype})")
    if not body:
        raise ValueError("Rasm bo'sh")
    return body
