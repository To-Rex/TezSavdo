"""Telegram kuryer boti — ko'rinish: matnlar, pastki menyu (reply keyboard), inline tugmalar, xarita havolalari,
salomlashish banneri (kompaniya logotipidan). Bazaga tegmaydi — mantiq `service.py` da.

Callback ma'lumotlari (64 baytgacha): `take:ID` olish, `done:ID` yetkazildi, `drop:ID` qaytarish — eski xabarlardagi
tugmalar ham shu bilan ishlaydi; `cdone:ID` / `cdrop:ID` — tasdiqlash so'rovi, `back:ID` — tugmalarni qaytarish,
`card:ID` — to'liq karta, `lt:ID:SAHIFA` — ro'yxatdan olish, `pg:SAHIFA` — ro'yxat sahifasi, `out:ask|yes|no` — chiqish.
"""
from __future__ import annotations

import io
import re
from decimal import Decimal
from typing import Optional

PAGE_SIZE = 5
LINE = "━━━━━━━━━━━━━━"

# ---------- pastki menyu ----------
BTN_ORDERS = "🛒 Tayyor buyurtmalar"
BTN_MY = "🚚 Mening buyurtmalarim"
BTN_TODAY = "📊 Hisobim"
BTN_PROFILE = "👤 Profil"
BTN_HELP = "ℹ️ Yordam"

COMMANDS = {
    "/orders": "orders", "/buyurtmalar": "orders", "/my": "my", "/mening": "my", "/today": "today", "/hisob": "today",
    "/profile": "profile", "/profil": "profile", "/help": "help", "/yordam": "help", "/menu": "help", "/logout": "logout",
}
BOT_COMMANDS = [("start", "Bosh menyu"), ("orders", "Tayyor buyurtmalar"), ("my", "Mening buyurtmalarim"),
                ("today", "Bugungi hisobim"), ("profile", "Profil"), ("help", "Yordam"), ("logout", "Botdan chiqish")]


def _norm(s: str) -> str:
    """Tugma matni: boshidagi emoji/belgilarsiz, kichik harf — qo'lda yozilgani ham tushuniladi."""
    return re.sub(r"^[^\w]+", "", s or "").strip().lower()


_MENU = {_norm(t): a for t, a in ((BTN_ORDERS, "orders"), (BTN_MY, "my"), (BTN_TODAY, "today"), (BTN_PROFILE, "profile"), (BTN_HELP, "help"))}


def action_of(text: str) -> Optional[str]:
    """Xabar → amal: buyruq (`/orders`, `/orders@bot`) yoki pastki menyu tugmasi; tanilmasa None."""
    cmd = (text or "").split(" ", 1)[0].lower().split("@", 1)[0]
    return COMMANDS.get(cmd) or _MENU.get(_norm(text))


def main_menu() -> dict:
    return {"keyboard": [[{"text": BTN_ORDERS}, {"text": BTN_MY}], [{"text": BTN_TODAY}, {"text": BTN_PROFILE}, {"text": BTN_HELP}]],
            "resize_keyboard": True, "is_persistent": True, "input_field_placeholder": "Bo'limni tanlang"}


REMOVE_MENU = {"remove_keyboard": True}


# ---------- matnlar ----------
HELP = ("ℹ️ <b>Qanday ishlaydi</b>\n\n"
        "1️⃣ Buyurtma tayyor bo'lsa xabar keladi — <b>«🚚 Olaman»</b> ni bosing (birinchi bosgan oladi).\n"
        "2️⃣ <b>«🗺 Google»</b> yoki <b>«🧭 Yandex»</b> — manzilgacha yo'l. Mijoz telefoni xabarda — bosib qo'ng'iroq qiling.\n"
        "3️⃣ Topshirgach <b>«📦 Yetkazildi»</b> → tasdiqlang. Mijoz ilovada qabul qilsa sizga xabar keladi.\n"
        "📸 Yetkazgach <b>fotohisobot</b> yuboring: topshirilgan buyurtma rasmini shu chatga jo'nating (bir nechta ham bo'ladi).\n"
        "↩️ Olib bora olmasangiz — «Qaytarish»: buyurtma boshqa kuryerlarga qaytadi.\n\n"
        "<b>Pastki menyu</b>\n"
        f"{BTN_ORDERS} — hali hech kim olmaganlar\n"
        f"{BTN_MY} — yetkazayotganlaringiz\n"
        f"{BTN_TODAY} — bugungi natija\n"
        f"{BTN_PROFILE} — ma'lumotlaringiz, botdan chiqish\n\n"
        "Buyruqlar: /orders /my /today /profile /help /logout")
ASK_CODE = ("👋 <b>Assalomu alaykum!</b> Bu — kuryer boti 🚚\n\n"
            "Kirish uchun admin panel bergan <b>6 xonali kodni</b> yuboring.\nMasalan: <code>123456</code>")
NOT_LINKED = "🔐 Siz hali ulanmagansiz. Admin panel bergan 6 xonali kodni yuboring."
BAD_CODE = "❌ Kod noto'g'ri yoki muddati o'tgan. Admin paneldan yangi kod oling."
LOGGED_OUT = "🚪 Botdan chiqdingiz. Qayta kirish uchun admin paneldan yangi kod oling."
NO_ORDERS = "🛒 Hozircha olinmagan tayyor buyurtma yo'q.\n\nYangisi tayyor bo'lishi bilan o'zim xabar beraman 🔔"
NO_MINE = f"🚚 Sizda yetkazilayotgan buyurtma yo'q.\n\n«{BTN_ORDERS}» bo'limidan oling."

NO_PHOTO_TARGET = ("📸 Fotohisobot kutilayotgan buyurtma yo'q.\n\n"
                   "Rasm buyurtmani <b>«📦 Yetkazildi»</b> qilgandan keyin yuboriladi.")
PHOTO_LIMIT = "📸 Buyurtma #{id} uchun rasmlar soni chegaraga yetdi ({n} ta)."
PHOTO_DUPLICATE = "📸 Bu rasm allaqachon qabul qilingan."

STATUS_LABELS = {"NEW": "yangi", "ACCEPTED": "qabul qilingan", "READY": "tayyor", "COURIER": "yo'lda",
                 "DELIVERED": "yetkazilgan", "CANCELLED": "bekor qilingan"}


def status_text(status: Optional[str]) -> str:
    return f"Buyurtma holati: {STATUS_LABELS.get(status or '', status or '—')}"


def esc(s: Optional[str]) -> str:
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def money(v) -> str:
    d = Decimal(str(v or 0)).quantize(Decimal("1"))
    return f"{d:,}".replace(",", " ")


def qty(v) -> str:
    return f"{Decimal(str(v)).normalize():f}"


def bot_commands() -> list[dict]:
    return [{"command": c, "description": d} for c, d in BOT_COMMANDS]


def description(company: Optional[str]) -> str:
    """Bo'sh chatda «/start» dan oldin ko'rinadigan matn (512 belgigacha)."""
    who = f"«{company[:60]}» kuryer boti" if company else "Kuryer boti"
    return (f"🚚 {who}\n\nTayyor buyurtmalarni oling, manzilga yetkazing va bir tugma bilan belgilang — "
            "hammasi shu yerda.\n\nKirish uchun admin panel bergan 6 xonali kodni yuboring.")


def short_description(company: Optional[str]) -> str:
    """Bot profilidagi qisqa tavsif (120 belgigacha)."""
    return (f"🚚 {company[:60]} — yetkazib beruvchilar boti" if company else "🚚 Yetkazib beruvchilar uchun buyurtmalar boti")[:120]


def welcome_caption(name: str, company: str) -> str:
    return f"👋 <b>Xush kelibsiz, {esc(name)}!</b>\n🏪 {esc(company)} — kuryer boti"


# ---------- inline tugmalar ----------
def kb(rows: list[list[tuple[str, str]]]) -> dict:
    return {"inline_keyboard": [[{"text": t, "callback_data": d} if not d.startswith("http") else {"text": t, "url": d} for t, d in row] for row in rows]}


def map_link(lat, lng) -> str:
    return f"https://maps.google.com/?q={lat},{lng}"


def google_route(lat, lng) -> str:
    return f"https://www.google.com/maps/dir/?api=1&destination={lat},{lng}"


def yandex_route(lat, lng) -> str:
    return f"https://yandex.uz/maps/?rtext=~{lat},{lng}&rtt=auto"


def _has_point(order) -> bool:
    return order.lat is not None and order.lng is not None


def offer_keyboard(order) -> dict:
    row = [("🚚 Olaman", f"take:{order.id}")]
    if _has_point(order):
        row.append(("🗺 Xarita", map_link(order.lat, order.lng)))
    return kb([row])


def mine_keyboard(order) -> dict:
    rows = [[("📦 Yetkazildi", f"cdone:{order.id}")]]
    if _has_point(order):
        rows.append([("🗺 Google", google_route(order.lat, order.lng)), ("🧭 Yandex", yandex_route(order.lat, order.lng))])
    rows.append([("↩️ Qaytarish", f"cdrop:{order.id}")])
    return kb(rows)


# ---------- fotohisobot ----------
def photo_keyboard(order_id: int) -> dict:
    return kb([[(f"📸 Fotohisobot yuborish · #{order_id}", f"ph:{order_id}")]])


def photo_done_keyboard(order_id: int) -> dict:
    return kb([[("✅ Tugatdim", f"phd:{order_id}")]])


def photo_choice_keyboard(order_ids: list[int]) -> dict:
    return kb([[(f"📸 Buyurtma #{oid}", f"ph:{oid}")] for oid in order_ids[:8]])


def photo_prompt(order_id: int, *, required: bool = False) -> str:
    return (f"📸 <b>Buyurtma #{order_id} — fotohisobot</b>\n\n"
            "Topshirilgan buyurtma rasmini (eshik oldi yoki mijoz qo'lida) <b>shu chatga yuboring</b>. "
            "Bir nechta rasm ham bo'ladi; izoh yozsangiz u ham saqlanadi."
            + ("\n\n❗️ Fotohisobot majburiy — yubormaguningizcha yangi buyurtma ololmaysiz." if required else ""))


def photo_accepted(order_id: int, count: int) -> str:
    return (f"✅ <b>Fotohisobot qabul qilindi</b> · buyurtma #{order_id} ({count} ta rasm)\n"
            "Yana rasm yuborishingiz mumkin yoki «Tugatdim» ni bosing.")


def photo_pending_text(order_ids: list[int]) -> str:
    return ("📸 <b>Fotohisobot kutilmoqda</b>: " + ", ".join(f"#{i}" for i in order_ids)
            + "\nBuyurtmani tanlang va rasmini yuboring.")


def confirm_keyboard(action: str, order_id: int) -> dict:
    yes = {"done": "✅ Ha, yetkazdim", "drop": "↩️ Ha, qaytaraman"}[action]
    return kb([[(yes, f"{action}:{order_id}"), ("✖️ Yo'q", f"back:{order_id}")]])


def logout_keyboard(confirm: bool = False) -> dict:
    if confirm:
        return kb([[("✅ Ha, chiqaman", "out:yes"), ("✖️ Yo'q", "out:no")]])
    return kb([[("🚪 Botdan chiqish", "out:ask")]])


def list_keyboard(order_ids: list[int], page: int, pages: int) -> dict:
    rows = [[(f"🚚 Olaman · #{oid}", f"lt:{oid}:{page}"), ("📋 Batafsil", f"card:{oid}")] for oid in order_ids]
    if pages > 1:
        rows.append([("◀️", f"pg:{page - 1}") if page > 0 else ("·", "noop"), (f"{page + 1}/{pages}", "noop"),
                     ("▶️", f"pg:{page + 1}") if page + 1 < pages else ("·", "noop")])
    rows.append([("🔄 Yangilash", f"pg:{page}")])
    return kb(rows)


# ---------- salomlashish banneri ----------
_banner_cache: dict[str, bytes] = {}


def _accent(im) -> tuple[int, int, int]:
    """Logotipning brend rangi: shaffof va deyarli oq piksellarsiz, to'yingan ranglar og'irroq (kulrang/qora matn
    rangni xiralashtirmaydi); topilmasa ko'k."""
    small = im.copy()
    small.thumbnail((48, 48))
    r = g = b = w = 0
    for pr, pg, pb, pa in small.getdata():
        if pa < 128 or pr + pg + pb > 690:
            continue
        k = max(pr, pg, pb) - min(pr, pg, pb) + 8
        r, g, b, w = r + pr * k, g + pg * k, b + pb * k, w + k
    return (r // w, g // w, b // w) if w else (37, 99, 235)


def welcome_banner(logo: bytes, key: str = "") -> Optional[bytes]:
    """2:1 banner (1280×640, JPEG): logotip rangidagi och fon, o'rtada soyali oq karta ichida logotip, pastda rang
    chizig'i. Matn rasmga yozilmaydi (shrift/kirill muammosi yo'q) — sarlavha xabar izohida. O'qib bo'lmasa None."""
    if key and key in _banner_cache:
        return _banner_cache[key]
    try:
        from PIL import Image, ImageDraw, ImageFilter

        src = Image.open(io.BytesIO(logo))
        src.seek(0)
        src = src.convert("RGBA")
        W, H, C = 1280, 640, 470
        accent = _accent(src)
        bg = tuple(int(c * 0.10 + 255 * 0.90) for c in accent)
        canvas = Image.new("RGB", (W, H), bg)
        x0, y0 = (W - C) // 2, (H - C) // 2 - 8
        shadow = Image.new("L", (W, H), 0)
        ImageDraw.Draw(shadow).rounded_rectangle((x0 + 4, y0 + 14, x0 + C + 4, y0 + C + 14), radius=56, fill=90)
        shadow = shadow.filter(ImageFilter.GaussianBlur(22))
        canvas.paste(tuple(int(c * 0.55) for c in accent), (0, 0), shadow)
        draw = ImageDraw.Draw(canvas)
        draw.rounded_rectangle((x0, y0, x0 + C, y0 + C), radius=56, fill=(255, 255, 255))
        draw.rectangle((0, H - 14, W, H), fill=accent)
        src.thumbnail((C - 110, C - 110))
        canvas.paste(src, (x0 + (C - src.width) // 2, y0 + (C - src.height) // 2), src)
        out = io.BytesIO()
        canvas.save(out, "JPEG", quality=90, optimize=True)
        data = out.getvalue()
    except Exception:  # noqa: BLE001
        return None
    if key:
        if len(_banner_cache) >= 32:
            _banner_cache.clear()
        _banner_cache[key] = data
    return data
