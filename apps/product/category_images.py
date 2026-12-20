"""Kategoriya rasmi (mijoz ilovasi plitkasi): yuklash → server o'zi qayta ishlaydi → MinIO → public manzil.

Plitkada rasm pastki o'ng burchakda turadi: shaffoflik saqlanadi, rasm **kesilmaydi** — 300×200 ichiga sig'diriladi
(kichigi kattalashtirilmaydi), WEBP. Saqlash: `categories/{tenant}/{category}.webp`; kategoriyada faqat
`image_updated_at` belgisi. Manzil public: `/api/v1/mobile/companies/{tenant}/categories/{id}/image?v=<versiya>`.
Ombor va tekshiruv tovar rasmi bilan bir xil (`apps.product.images`).
"""
from __future__ import annotations

import asyncio
import re
from datetime import datetime
from typing import Optional

from fastapi import HTTPException

from apps.product import images as IMG

TILE_W, TILE_H = 300, 200
QUALITY = 88
IMAGE_PATH = "/api/v1/mobile/companies/{tenant_id}/categories/{category_id}/image"
COLOR_RE = re.compile(r"^#([0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})$")
# Admin panelda tayyor pastel ranglar (ustida qora matn o'qiladi)
PRESET_COLORS = (
    "#F8D7E3", "#FDE2C4", "#FFF1B8", "#D9F2D0", "#CDEFF0", "#D6E4FF", "#E6DAFB", "#F1E4D3",
    "#E5E7EB", "#DCFCE7", "#FEE2E2", "#E0F2FE",
)

# Kategoriya ikonkalari — 48 ta yagona uslubdagi chiziqli SVG (24×24, stroke=1.75), 6 ta guruh.
# Admin panel ham, Mini ilova ham shu bitta registrdan o'qiydi (tashqi CDN yo'q, oflayn va dark/light rejimda aniq).
ICON_GROUPS: tuple[tuple[str, str, str], ...] = (
    ("food", "Oziq-ovqat", "Oziq-ovqat va ichimlik"),
    ("fashion", "Kiyim", "Kiyim va aksessuar"),
    ("tech", "Texnika", "Elektronika va texnika"),
    ("home", "Uy-ro'zg'or", "Uy, mebel va qurilish"),
    ("care", "Go'zallik", "Go'zallik va bolalar"),
    ("other", "Boshqa", "Sport, avto va boshqa"),
)

CATEGORY_ICONS: tuple[tuple[str, str, str, str], ...] = (
    # ---- Oziq-ovqat va ichimlik (12) ----
    ("basket", "Savat", "food",
     '<path d="M5 10h14l-1.5 9h-11L5 10Z"/><path d="M9 10 11 5M15 10l-2-5M9.5 14v2M14.5 14v2"/>'),
    ("apple", "Meva-sabzavot", "food",
     '<path d="M12 7c-2.5-1.5-6 0-6 4.5 0 4 2.5 8.5 5 8.5 1 0 1-.5 1-.5s0 .5 1 .5c2.5 0 5-4.5 5-8.5 0-4.5-3.5-6-6-4.5Z"/>'
     '<path d="M12 7c0-2 1.5-3.5 3.5-3.5"/>'),
    ("carrot", "Sabzavot", "food",
     '<path d="M15.5 8.5c2.2 2.2-6 12-10 11.5-.5-4 9.3-12.2 11.5-10Z"/>'
     '<path d="M15 4c0 2 1 3 1 3s1-1 3-1M16 7l3 0M10.5 13.5l2 2"/>'),
    ("milk", "Sut mahsulotlari", "food",
     '<path d="M9 3h6v3l2 3v11a1 1 0 0 1-1 1H8a1 1 0 0 1-1-1V9l2-3V3Z"/><path d="M7 13h10M9 6h6"/>'),
    ("bread", "Non va pishiriq", "food",
     '<path d="M5 14c0-4.5 3.1-8 7-8s7 3.5 7 8v3a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2v-3Z"/>'
     '<path d="M9 10.5 11 13M13 10.5 15 13"/>'),
    ("meat", "Go'sht mahsulotlari", "food",
     '<path d="M16.5 6.5c3 3 2.5 8-1 11.5s-8.5 3.5-10.5 1.5-1-5.5 2-8.5 6.5-7.5 9.5-4.5Z"/>'
     '<circle cx="14.5" cy="9.5" r="2"/>'),
    ("fish", "Baliq va dengiz", "food",
     '<path d="M6.5 12c3-4 8-5 13.5 0-5.5 5-10.5 4-13.5 0Z"/>'
     '<path d="M6.5 12 3 9v6l3.5-3Z"/><circle cx="15.5" cy="11.5" r=".8" fill="currentColor"/>'),
    ("coffee", "Qahva va choy", "food",
     '<path d="M4 9h12v6a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5V9Z"/><path d="M16 10h2a2.5 2.5 0 0 1 0 5h-2M8 5.5c0-1 1-1.5 1-2.5M12 5.5c0-1 1-1.5 1-2.5"/>'),
    ("cup", "Ichimliklar", "food",
     '<path d="M7 8h10l-1.2 12a1 1 0 0 1-1 .9H9.2a1 1 0 0 1-1-.9L7 8Z"/><path d="M5.5 8h13M12 8l2-5h3"/>'),
    ("cake", "Shirinliklar", "food",
     '<path d="M4 14h16v6H4v-6Z"/><path d="M6 14v-3a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v3"/>'
     '<path d="M12 9V6"/><circle cx="12" cy="4.5" r="1"/>'),
    ("pizza", "Tayyor taom", "food",
     '<path d="M12 3 3.5 19.5c5.2 2 11.8 2 17 0L12 3Z"/><path d="M5.2 16.5c4.2 1.4 9.4 1.4 13.6 0"/>'
     '<circle cx="10.5" cy="13" r=".9" fill="currentColor"/><circle cx="14" cy="11.5" r=".9" fill="currentColor"/>'),
    ("snowflake", "Muzlatilgan", "food",
     '<path d="M12 3v18M4.2 7.5l15.6 9M19.8 7.5l-15.6 9"/>'
     '<path d="m10 5 2 2 2-2M10 19l2-2 2 2M5 10l2.5-.5L7 7M19 14l-2.5.5L17 17"/>'),
    # ---- Kiyim va aksessuar (8) ----
    ("shirt", "Kiyim-kechak", "fashion",
     '<path d="M8 4 4 7l2 3 2-1v11h8V9l2 1 2-3-4-3-2 2h-4L8 4Z"/>'),
    ("shoe", "Poyabzal", "fashion",
     '<path d="M4 15.5V9l4 2c2 1 4.5 2.5 8.5 3 2 .2 3.5 1.3 3.5 3v1H4v-2.5Z"/><path d="M4 18h16"/>'),
    ("bag", "Sumka va ryukzak", "fashion",
     '<path d="M5 8h14l-1 12H6L5 8Z"/><path d="M9 8V6.5a3 3 0 0 1 6 0V8"/>'),
    ("watch", "Soatlar", "fashion",
     '<circle cx="12" cy="12" r="5"/><path d="M9.5 7.5 10 3h4l.5 4.5M9.5 16.5 10 21h4l.5-4.5M12 9.5v2.5l1.5 1.5"/>'),
    ("glasses", "Ko'zoynak", "fashion",
     '<circle cx="7" cy="13" r="3.5"/><circle cx="17" cy="13" r="3.5"/><path d="M10.5 13h3M3.5 13 5 8h1.5M20.5 13 19 8h-1.5"/>'),
    ("gem", "Zargarlik", "fashion",
     '<path d="M6 4h12l3 5-9 11L3 9l3-5Z"/><path d="M3 9h18M9 4l-1.5 5L12 20l4.5-11L15 4"/>'),
    ("crown", "Premium", "fashion",
     '<path d="M3 18h18l-1.5-10-4.5 4-3-6-3 6-4.5-4L3 18Z"/><path d="M4 21h16"/>'),
    ("tag", "Aksiya va chegirma", "fashion",
     '<path d="M12.5 3H5a2 2 0 0 0-2 2v7.5l8.8 8.8a2 2 0 0 0 2.8 0l6.7-6.7a2 2 0 0 0 0-2.8L12.5 3Z"/>'
     '<circle cx="7.5" cy="7.5" r="1.2" fill="currentColor"/>'),
    # ---- Elektronika va texnika (8) ----
    ("smartphone", "Telefon va smartfon", "tech",
     '<rect x="7" y="2.5" width="10" height="19" rx="2.2"/><path d="M11 18h2"/>'),
    ("laptop", "Kompyuterlar", "tech",
     '<rect x="4" y="5" width="16" height="11" rx="1.8"/><path d="M2.5 19h19"/>'),
    ("headphones", "Audio va quloqchin", "tech",
     '<path d="M4 14v-2a8 8 0 0 1 16 0v2"/><rect x="3" y="13" width="3.5" height="6" rx="1.5"/>'
     '<rect x="17.5" y="13" width="3.5" height="6" rx="1.5"/>'),
    ("tv", "Televizor", "tech",
     '<rect x="3" y="5" width="18" height="12" rx="2"/><path d="M8 20h8M12 17v3"/>'),
    ("camera", "Foto va video", "tech",
     '<path d="M4 8.5A2 2 0 0 1 6 6.5h2.2l1.3-2h5l1.3 2H18a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-9Z"/>'
     '<circle cx="12" cy="13" r="3.2"/>'),
    ("gamepad", "O'yin konsollari", "tech",
     '<path d="M6 8h12a4 4 0 0 1 3.8 5.2l-1 3.3A2.5 2.5 0 0 1 16 17l-1.5-2h-5L8 17a2.5 2.5 0 0 1-4.8-.5l-1-3.3A4 4 0 0 1 6 8Z"/>'
     '<path d="M8 11v2M7 12h2"/><circle cx="15.5" cy="11.5" r=".7" fill="currentColor"/><circle cx="17" cy="13" r=".7" fill="currentColor"/>'),
    ("plug", "Maishiy texnika", "tech",
     '<path d="M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0V8ZM12 17v4"/>'),
    ("battery", "Quvvat va aksessuar", "tech",
     '<rect x="3" y="7" width="16" height="10" rx="2"/><path d="M21 10v4M11.5 9.5 9.5 12h3l-1.5 2.5"/>'),
    # ---- Uy, mebel va qurilish (8) ----
    ("home", "Uy-ro'zg'or", "home",
     '<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V20h14V9.5"/><path d="M9.5 20v-6h5v6"/>'),
    ("sofa", "Mebel", "home",
     '<path d="M5 11V8a3 3 0 0 1 3-3h8a3 3 0 0 1 3 3v3"/><path d="M3 12a2 2 0 0 1 4 0v2h10v-2a2 2 0 0 1 4 0v5H3v-5Z"/>'
     '<path d="M5 17v2M19 17v2"/>'),
    ("lamp", "Yoritish", "home",
     '<path d="M8 4h8l3 8H5l3-8ZM12 12v8M8.5 20h7"/>'),
    ("utensils", "Oshxona anjomlari", "home",
     '<path d="M6 3v7a2.5 2.5 0 0 0 5 0V3M8.5 3v18M17 3v18M17 3c2 2 2 6 0 8"/>'),
    ("sparkles", "Tozalash va kimyo", "home",
     '<path d="M12 3l1.6 4.4L18 9l-4.4 1.6L12 15l-1.6-4.4L6 9l4.4-1.6L12 3Z"/>'
     '<path d="M18.5 14.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8.8-2.2Z"/>'),
    ("wrench", "Asbob-uskunalar", "home",
     '<path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L4 17a2 2 0 1 0 2.8 2.8l5.3-5.3a4 4 0 0 0 5.4-5.4l-2.3 2.3-2.8-2.8 2.3-2.3Z"/>'),
    ("hammer", "Qurilish mollari", "home",
     '<path d="M14 4 10 8l6 6 4-4-6-6Z"/><path d="M11 9 4 16a2 2 0 0 0 2.8 2.8L14 11.8"/>'),
    ("flower", "Bog' va gullar", "home",
     '<circle cx="12" cy="9" r="2.2"/><path d="M12 6.8V4M14.2 9h2.8M9.8 9H7M13.5 7.5l2-2M10.5 7.5l-2-2M12 11.2V21M12 17c-2.5 0-4-1.5-4-3.5 2 0 4 1.2 4 3.5ZM12 18c2.5 0 4-1.5 4-3.5-2 0-4 1.2-4 3.5Z"/>'),
    # ---- Go'zallik va bolalar (6) ----
    ("heart", "Salomatlik", "care",
     '<path d="M12 20s-7.5-4.6-7.5-10.2A4.3 4.3 0 0 1 12 7a4.3 4.3 0 0 1 7.5 2.8C19.5 15.4 12 20 12 20Z"/>'),
    ("pill", "Dorixona", "care",
     '<path d="m10.5 20.5 10-10a4.95 4.95 0 1 0-7-7l-10 10a4.95 4.95 0 1 0 7 7Z"/><path d="m8.5 8.5 7 7"/>'),
    ("droplet", "Kosmetika va parfyum", "care",
     '<path d="M12 3.5S6 10.3 6 14.5a6 6 0 0 0 12 0C18 10.3 12 3.5 12 3.5Z"/>'),
    ("baby", "Bolalar mollari", "care",
     '<circle cx="12" cy="11" r="6"/><path d="M12 5c0-1.5 1-2.5 2-2.5M9.5 10.5h.01M14.5 10.5h.01M9.5 13.5a3 3 0 0 0 5 0"/>'),
    ("toy", "O'yinchoqlar", "care",
     '<rect x="4" y="12" width="7" height="7" rx="1.5"/><rect x="13" y="12" width="7" height="7" rx="1.5"/>'
     '<rect x="8.5" y="4" width="7" height="7" rx="1.5"/>'),
    ("paw", "Hayvonlar uchun", "care",
     '<circle cx="7" cy="9" r="1.6"/><circle cx="10.5" cy="6.5" r="1.6"/><circle cx="14.5" cy="6.5" r="1.6"/>'
     '<circle cx="17.5" cy="9.5" r="1.6"/><path d="M12 11.5c-3 0-5 2.4-4.5 5 .4 2 2.2 2.5 4.5 2.5s4.1-.5 4.5-2.5c.5-2.6-1.5-5-4.5-5Z"/>'),
    # ---- Sport, avto va boshqa (6) ----
    ("dumbbell", "Sport va fitnes", "other",
     '<path d="M6 9v6M18 9v6M3.5 10v4M20.5 10v4M6 12h12"/>'),
    ("car", "Avto tovarlar", "other",
     '<path d="M4 13l1.8-5A2 2 0 0 1 7.7 6.5h8.6a2 2 0 0 1 1.9 1.5L20 13v5h-2v-1.5H6V18H4v-5Z"/>'
     '<circle cx="7.5" cy="13.5" r="1"/><circle cx="16.5" cy="13.5" r="1"/>'),
    ("book", "Kitob va kanselyariya", "other",
     '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v16.5H6.5A2.5 2.5 0 0 0 4 21V5.5Z"/><path d="M4 18.5A2.5 2.5 0 0 1 6.5 16H20"/>'),
    ("gift", "Sovg'alar", "other",
     '<rect x="3" y="8" width="18" height="4" rx="1"/><path d="M5 12v8h14v-8M12 8v12"/>'
     '<path d="M12 8C10.5 4.5 6 4.5 7 8M12 8c1.5-3.5 6-3.5 5 0"/>'),
    ("box", "Qadoqlangan tovar", "other",
     '<path d="m12 3 9 4.5v9L12 21l-9-4.5v-9L12 3Z"/><path d="m3 7.5 9 4.5 9-4.5M12 12v9"/>'),
    ("leaf", "Tabiiy va eko", "other",
     '<path d="M19 5c-7 0-13 4.5-13 12 0 1.2.2 2.2.5 3 7.5 0 12.5-5.5 12.5-15Z"/><path d="M6.5 20 14 12"/>'),
)

CATEGORY_ICON_MAP: dict[str, tuple[str, str, str]] = {
    icon_id: (label, group, svg) for icon_id, label, group, svg in CATEGORY_ICONS
}

# Telegram bot matn va tugmalari uchun har bir SVG ikonkaga mos emoji
ICON_EMOJI: dict[str, str] = {
    "basket": "🧺", "apple": "🍎", "carrot": "🥕", "milk": "🥛", "bread": "🥖",
    "meat": "🥩", "fish": "🐟", "coffee": "☕", "cup": "🥤", "cake": "🎂",
    "pizza": "🍕", "snowflake": "❄️",
    "shirt": "👕", "shoe": "👟", "bag": "👜", "watch": "⌚", "glasses": "👓",
    "gem": "💎", "crown": "👑", "tag": "🏷️",
    "smartphone": "📱", "laptop": "💻", "headphones": "🎧", "tv": "📺",
    "camera": "📷", "gamepad": "🎮", "plug": "🔌", "battery": "🔋",
    "home": "🏠", "sofa": "🛋️", "lamp": "💡", "utensils": "🍽️", "sparkles": "✨",
    "wrench": "🔧", "hammer": "🔨", "flower": "🌸",
    "heart": "❤️", "pill": "💊", "droplet": "💧", "baby": "👶", "toy": "🧸", "paw": "🐾",
    "dumbbell": "🏋️", "car": "🚗", "book": "📚", "gift": "🎁", "box": "📦", "leaf": "🌿",
}


def icon_emoji(icon_id: Optional[str], default: str = "📂") -> str:
    """Telegram bot xabarlari/tugmalari uchun ikonka emojisi."""
    key = normalize_icon(icon_id)
    return ICON_EMOJI.get(key, default) if key else default


def normalize_icon(raw: Optional[str]) -> Optional[str]:
    """Tanlangan ikonka kodini tekshiradi; bo'sh yoki noma'lum bo'lsa — None."""
    key = (raw or "").strip().lower()
    if not key:
        return None
    return key if key in CATEGORY_ICON_MAP else None


def icon_svg(icon_id: Optional[str]) -> Optional[str]:
    """Ikonka kodi bo'yicha SVG ichki elementlarini qaytaradi (yoki None)."""
    key = normalize_icon(icon_id)
    return CATEGORY_ICON_MAP[key][2] if key else None


def icon_svg_map() -> dict[str, str]:
    """Barcha ikonkalarning `{id: svg}` xaritasi."""
    return {icon_id: svg for icon_id, _label, _group, svg in CATEGORY_ICONS}


def icon_labels() -> dict[str, str]:
    """Barcha ikonkalarning `{id: nomi}` xaritasi."""
    return {icon_id: label for icon_id, label, _group, _svg in CATEGORY_ICONS}


def icon_groups() -> list[dict]:
    """Admin dialogdagi ikonka tanlagich uchun guruhlangan ro'yxat."""
    grouped: dict[str, list[dict]] = {key: [] for key, _, _ in ICON_GROUPS}
    for icon_id, label, group, svg in CATEGORY_ICONS:
        grouped.setdefault(group, []).append({"id": icon_id, "label": label, "svg": svg})
    return [
        {"key": key, "short": short, "title": title, "icons": grouped.get(key, [])}
        for key, short, title in ICON_GROUPS
    ]


def object_key(tenant_id: int, category_id: int) -> str:
    return f"categories/{tenant_id}/{category_id}.webp"


def normalize_color(raw: Optional[str]) -> Optional[str]:
    """`#RRGGBB` / `#AARRGGBB` (katta harf) yoki None; noto'g'ri qiymat — None."""
    text = (raw or "").strip()
    if not text:
        return None
    if not text.startswith("#"):
        text = "#" + text
    return text.upper() if COLOR_RE.match(text) else None


def process(data: bytes) -> bytes:
    from PIL import Image

    img, _fmt = IMG.open_image(data)
    img.thumbnail((TILE_W, TILE_H), Image.Resampling.LANCZOS)
    return IMG.webp(img, QUALITY)


def image_url(tenant_id: Optional[int], category_id: int, updated_at: Optional[datetime], base: Optional[str] = None) -> Optional[str]:
    if not updated_at or tenant_id is None:
        return None
    base = IMG.public_base() if base is None else base
    return f"{base}{IMAGE_PATH.format(tenant_id=tenant_id, category_id=category_id)}?v={IMG.version_of(updated_at)}"


async def save(tenant_id: int, category, data: bytes) -> int:
    """Qayta ishlab omborga yozadi, `category.image_updated_at` yangilanadi (chaqiruvchi commit qiladi). Hajm (bayt)."""
    out = await asyncio.to_thread(process, data)
    try:
        await asyncio.to_thread(IMG.store().put, object_key(tenant_id, category.id), out, "image/webp")
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Rasm omboriga yozilmadi: {str(e)[:160]}")
    category.image_updated_at = datetime.now().replace(microsecond=0)
    return len(out)


async def delete(tenant_id: int, category) -> bool:
    had = category.image_updated_at is not None
    try:
        await asyncio.to_thread(IMG.store().delete, object_key(tenant_id, category.id))
    except Exception:  # noqa: BLE001
        pass
    category.image_updated_at = None
    return had


async def fetch(tenant_id: int, category_id: int) -> Optional[bytes]:
    try:
        return await asyncio.to_thread(IMG.store().get, object_key(tenant_id, category_id))
    except Exception:  # noqa: BLE001
        return None
