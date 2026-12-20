"""Telegram mijoz boti — ko'rinish: matnlar, pastki menyu, inline tugmalar (do'kon ilovasi — `web_app`). Bazaga
tegmaydi — mantiq `bot.py` / `views.py` da.

Callback ma'lumotlari (64 baytgacha): `o:ID` buyurtma kartasi, `oc:ID` bekor qilish so'rovi → `ocy:ID` tasdiq,
`ok:ID` «Qabul qildim», `os:SAHIFA` buyurtmalar sahifasi, `qr` yangi QR, `br:ID` sukut do'kon, `cb:SAHIFA` keshbek
harakatlari, `out:ask|yes|no` botdan chiqish, `chk` — do'konda tasdiq kutayotgan odam «Tekshirish» ni bosdi,
`x` — hech narsa.
"""
from __future__ import annotations

import re
from decimal import Decimal
from typing import Optional
from urllib.parse import quote

from apps.telegram_courier.ui import LINE, esc, money, qty, welcome_banner  # noqa: F401 — umumiy yordamchilar

# ---------- pastki menyu ----------
BTN_SHOP = "🛍 Do'kon"
BTN_ORDERS = "📦 Buyurtmalarim"
BTN_BALANCE = "💳 Hisobim"
BTN_CASHBACK = "🎁 Keshbek"
BTN_QR = "🔲 Kassa uchun QR"
BTN_STORES = "📍 Do'konlar"
BTN_PROFILE = "👤 Profil"
BTN_CONTACT = "📱 Raqamni ulashish"
# Do'konda tasdiq kutayotgan odamning menyusi (hali mijoz emas — do'kon bo'limlari yopiq)
BTN_WAIT_QR = "🔲 QR kodni ko'rsatish"
BTN_WAIT_CHECK = "🔄 Tekshirish"

COMMANDS = {
    "/shop": "shop", "/dokon": "shop", "/katalog": "shop",
    "/categories": "categories", "/kategoriyalar": "categories",
    "/orders": "orders", "/buyurtmalar": "orders",
    "/balance": "balance", "/hisob": "balance", "/cashback": "cashback", "/keshbek": "cashback", "/qr": "qr",
    "/stores": "stores", "/dokonlar": "stores", "/profile": "profile", "/profil": "profile", "/help": "help",
    "/yordam": "help", "/menu": "help", "/logout": "logout",
}
BOT_COMMANDS = [("start", "Bosh menyu"), ("shop", "Do'kon — katalog va buyurtma"),
                ("categories", "Kategoriyalar"), ("orders", "Buyurtmalarim"),
                ("balance", "Hisobim: qarz va bonus"), ("cashback", "Keshbek"), ("qr", "Kassa uchun QR-kod"),
                ("stores", "Do'konlar"), ("profile", "Profil"), ("help", "Yordam")]


def _norm(s: str) -> str:
    return re.sub(r"^[^\w]+", "", s or "").strip().lower()


_MENU = {_norm(t): a for t, a in ((BTN_SHOP, "shop"), (BTN_ORDERS, "orders"), (BTN_BALANCE, "balance"), (BTN_CASHBACK, "cashback"),
                                   (BTN_QR, "qr"), (BTN_STORES, "stores"), (BTN_PROFILE, "profile"))}


def action_of(text: str) -> Optional[str]:
    cmd = (text or "").split(" ", 1)[0].lower().split("@", 1)[0]
    return COMMANDS.get(cmd) or _MENU.get(_norm(text))


def main_menu() -> dict:
    return {"keyboard": [[{"text": BTN_SHOP}, {"text": BTN_ORDERS}],
                         [{"text": BTN_BALANCE}, {"text": BTN_CASHBACK}],
                         [{"text": BTN_QR}, {"text": BTN_STORES}, {"text": BTN_PROFILE}]],
            "resize_keyboard": True, "is_persistent": True, "input_field_placeholder": "Bo'limni tanlang"}


def contact_menu() -> dict:
    """Raqamni ulashish — Telegram shu akkauntning o'z raqamini yuboradi (OTP shart emas)."""
    return {"keyboard": [[{"text": BTN_CONTACT, "request_contact": True}]], "resize_keyboard": True,
            "is_persistent": True, "input_field_placeholder": "Pastdagi tugmani bosing"}


def name_menu() -> dict:
    """Ism so'ralganda: tugmalar olib tashlanadi — odam oddiy matn yozadi (`Ali Valiyev`)."""
    return {"keyboard": [[{"text": BTN_CONTACT, "request_contact": True}]], "resize_keyboard": True,
            "is_persistent": True, "input_field_placeholder": "Ism va familiya (Ali Valiyev)"}


REMOVE_MENU = {"remove_keyboard": True}


def wait_menu() -> dict:
    """Do'konda tasdiq kutayotgan odam: QR, holatni tekshirish va do'konlar manzili — boshqa bo'lim yo'q."""
    return {"keyboard": [[{"text": BTN_WAIT_QR}], [{"text": BTN_WAIT_CHECK}, {"text": BTN_STORES}]],
            "resize_keyboard": True, "is_persistent": True, "input_field_placeholder": "QR kodni kassirga ko'rsating"}


_WAIT = {_norm(t): a for t, a in ((BTN_WAIT_QR, "qr"), (BTN_QR, "qr"), (BTN_WAIT_CHECK, "check"), (BTN_STORES, "stores"))}
_WAIT_COMMANDS = {"/qr": "qr", "/stores": "stores", "/dokonlar": "stores"}


def wait_action(text: str) -> Optional[str]:
    """Tasdiq kutayotgan odam yozgan matn → `qr` | `check` | `stores` | None (yo'riqnoma qayta ko'rsatiladi)."""
    cmd = (text or "").split(" ", 1)[0].lower().split("@", 1)[0]
    return _WAIT_COMMANDS.get(cmd) or _WAIT.get(_norm(text))


def wait_qr_keyboard() -> dict:
    return kb([[("🔄 Yangi QR", "qr"), ("✅ Tekshirish", "chk")]])


def wait_qr_caption(ttl: int) -> str:
    return (f"🔲 <b>Kassirga ko'rsating</b> — kassir skanerlagach ulanishingiz tasdiqlanadi.\n"
            f"⏱ {ttl} soniya amal qiladi; eskirsa «🔄 Yangi QR» ni bosing.")


# ---------- inline tugmalar ----------
def kb(rows: list[list[tuple]]) -> dict:
    """Qatorlar: (matn, callback) yoki (matn, "https://…") — havola, (matn, {"web_app": url}) — do'kon ilovasi."""
    out = []
    for row in rows:
        line = []
        for text, data in row:
            if isinstance(data, dict) and data.get("web_app"):
                line.append({"text": text, "web_app": {"url": data["web_app"]}})
            elif isinstance(data, str) and data.startswith("http"):
                line.append({"text": text, "url": data})
            else:
                line.append({"text": text, "callback_data": data})
        out.append(line)
    return {"inline_keyboard": out}


def app_url(base: Optional[str], bot_tid: int, tid: int, page: str = "") -> Optional[str]:
    """Do'kon ilovasi (Mini App) manzili: `https://…/tgapp/{bot}?c={kompaniya}&p={sahifa}`. Telegram faqat HTTPS
    manzilni ochadi — asos HTTPS bo'lmasa None (bot matnli menyu bilan ishlayveradi)."""
    base = (base or "").strip().rstrip("/")
    if not base.startswith("https://"):
        return None
    url = f"{base}/tgapp/{bot_tid}?c={tid}"
    return url + (f"&p={quote(page, safe='-')}" if page else "")


def shop_button(url: Optional[str], text: str = "🛍 Do'konni ochish") -> list[tuple]:
    return [(text, {"web_app": url})] if url else []


def shop_keyboard(url: Optional[str], extra: Optional[list[list[tuple]]] = None) -> Optional[dict]:
    rows = [r for r in ([shop_button(url)] + list(extra or [])) if r]
    return kb(rows) if rows else None


# ---------- matnlar ----------
STATUS = {"NEW": "🆕 Yangi", "PICKING": "🧺 Yig'ilmoqda", "PICKED": "✅ Yig'ildi", "ACCEPTED": "👍 Qabul qilindi",
          "READY": "📦 Tayyor", "COURIER": "🚚 Yo'lda", "DELIVERED": "🏁 Yetkazildi", "CANCELLED": "✖️ Bekor qilindi"}


def status_label(status: Optional[str]) -> str:
    return STATUS.get(status or "", status or "—")


def welcome_new(company: str, custom: Optional[str]) -> str:
    head = f"👋 <b>Assalomu alaykum!</b>\n🏪 <b>{esc(company)}</b> do'koni botiga xush kelibsiz."
    body = esc(custom.strip()) if custom and custom.strip() else (
        "Bu yerda katalogdan buyurtma berasiz, qarz va keshbek bonusingizni ko'rasiz, buyurtma holati haqida xabar olasiz.")
    return (f"{head}\n\n{body}\n\n"
            f"Davom etish uchun pastdagi <b>«{BTN_CONTACT}»</b> tugmasini bosing — kod kerak emas, raqamingiz "
            "Telegram orqali tasdiqlanadi.")


def welcome_back(name: str, company: str) -> str:
    return f"👋 <b>{esc(name)}</b>, xush kelibsiz!\n🏪 {esc(company)}"


def joined(name: str, company: str, created: bool) -> str:
    if created:
        return (f"🎉 <b>Ro'yxatdan o'tdingiz!</b>\n🏪 {esc(company)} · {esc(name)}\n\n"
                "Endi do'kondan buyurtma berishingiz mumkin. Kassada xarid qilganingizda <b>«🔲 Kassa uchun QR»</b> ni "
                "ko'rsating — xaridlar va keshbek hisobingizga yoziladi.")
    return (f"✅ <b>Ulandingiz!</b>\n🏪 {esc(company)} · {esc(name)}\n\n"
            "Buyurtma bering, hisobingizni ko'ring — pastki menyu va «🛍 Do'konni ochish» tugmasi orqali.")


def confirm_wait(company: str, branch: Optional[str] = None) -> str:
    """Odam raqamini ulashdi, kompaniya har ulanishni do'konda tasdiqlaydi (yangi odam ham, ro'yxatdagi mijoz ham)."""
    where = f"<b>{esc(branch)}</b> do'konida" if branch else "do'konda"
    return (f"📝 <b>Deyarli tayyor!</b>\n🏪 {esc(company)}\n\n"
            f"Ulanishni yakunlash uchun {where} kassirga <b>QR kodingizni</b> ko'rsating — kassir "
            "skanerlagach hisobingiz ulanadi va shu yerga xabar keladi.\n\n"
            f"<b>«{BTN_WAIT_QR}»</b> — kassa oldida bosing (kod 1 daqiqa amal qiladi).\n"
            f"<b>«{BTN_WAIT_CHECK}»</b> — tasdiqlangan bo'lsa do'kon ochiladi.")


def confirmed(name: str, company: str) -> str:
    return (f"✅ <b>Tasdiqlandi — ulandingiz!</b>\n🏪 {esc(company)} · {esc(name)}\n\n"
            "Endi do'kondan buyurtma berishingiz mumkin. Kassada xarid qilganingizda <b>«🔲 Kassa uchun QR»</b> ni "
            "ko'rsating — xaridlar va keshbek hisobingizga yoziladi.")


HELP = ("ℹ️ <b>Bot nima qiladi</b>\n\n"
        f"{BTN_SHOP} — katalog, savat va buyurtma (Telegram ichida ochiladi)\n"
        f"{BTN_ORDERS} — buyurtmalar holati, bekor qilish, qabul qilganingizni tasdiqlash\n"
        f"{BTN_BALANCE} — qarz (to'lash muddati bilan) va bonus\n"
        f"{BTN_CASHBACK} — keshbek bonusi va harakatlari\n"
        f"{BTN_QR} — kassada ko'rsatiladi: xarid va keshbek hisobingizga yoziladi\n"
        f"{BTN_STORES} — do'konlar manzili, sukut do'konni tanlash\n"
        f"{BTN_PROFILE} — ma'lumotlaringiz, botdan chiqish\n\n"
        "Buyurtma holati o'zgarsa va do'konda xarid qilsangiz shu yerga xabar keladi 🔔")
ASK_CONTACT = f"📱 Davom etish uchun pastdagi <b>«{BTN_CONTACT}»</b> tugmasini bosing."
# Do'kon ilovasi raqam ulashilmagani uchun ochilmadi — chatga tugma bilan yuboriladi (ilova sahifasi shu tugmaga yo'llaydi)
ASK_CONTACT_APP = (f"📱 <b>Do'konga kirish uchun telefon raqamingizni ulashing</b>\n\n"
                   f"Pastdagi <b>«{BTN_CONTACT}»</b> tugmasini bosing — SMS kod kerak emas. Keyin do'kon ochiladi.")
NOT_OWN_CONTACT = ("⚠️ Faqat <b>o'z raqamingizni</b> ulashing — pastdagi «📱 Raqamni ulashish» tugmasi orqali. "
                   "Boshqa kontaktni yuborib bo'lmaydi.")
# Ism yaroqsiz (faqat raqam / emoji / salomlashish) — Telegram profilidagi ism o'rniga qo'lda yozdiriladi
ASK_NAME = ("👤 Ismingizni yozib yuboring — <b>ism va familiya</b> (masalan: <i>Ali Valiyev</i>).\n\n"
            "Telegram profilingizdagi ism ism sifatida ishlatib bo'lmadi (faqat raqam, emoji yoki salomlashish).")
ASK_NAME_AGAIN = ("⚠️ Iltimos, <b>ism va familiyani</b> oddiy harflar bilan yozing — masalan: <i>Ali Valiyev</i> "
                  "yoki <i>Али Валиев</i>.\n\nRaqam, emoji va boshqa belgilar bo'lmasin.")
BAD_PHONE = "⚠️ Hozircha faqat O'zbekiston raqamlari (+998) qabul qilinadi. Do'konga murojaat qiling."
NOT_FOUND = ("🔎 Bu raqam do'kon mijozlari ro'yxatida topilmadi.\n\nDo'konga murojaat qiling — kassir sizni mijoz "
             "sifatida qo'shadi, so'ng shu tugmani qayta bosing.")
BLOCKED = "⛔️ Hisobingiz bloklangan. Do'konga murojaat qiling."
FAILED = "⏳ Hozir ro'yxatdan o'tkazib bo'lmadi — birozdan keyin qayta urinib ko'ring."
LOGGED_OUT = "🚪 Botdan chiqdingiz. Qayta kirish uchun /start ni bosing."
SHOP_ONLY_HTTPS = "🛍 Do'kon ilovasi hozircha ishga tushirilmagan. Buyurtmalar va hisobingiz pastki menyuda."


def bot_commands() -> list[dict]:
    return [{"command": c, "description": d} for c, d in BOT_COMMANDS]


def description(company: Optional[str]) -> str:
    who = f"«{company[:60]}» do'koni" if company else "Do'kon"
    return (f"🛍 {who} boti\n\nKatalogdan buyurtma bering, buyurtma holatini kuzating, qarz va keshbek bonusingizni "
            "ko'ring — hammasi Telegramda.\n\nBoshlash uchun «Start» ni bosing va telefon raqamingizni ulashing.")[:512]


def short_description(company: Optional[str]) -> str:
    return (f"🛍 {company[:60]} — buyurtma, keshbek va hisob" if company else "🛍 Do'konlar boti — buyurtma, keshbek va hisob")[:120]


def welcome_caption(company: str) -> str:
    return f"🛍 <b>{esc(company)}</b>"


def order_keyboard(order, url: Optional[str]) -> dict:
    rows: list[list[tuple]] = []
    if url:
        rows.append([("📋 Batafsil", {"web_app": url})])
    if order.status in ("NEW", "PICKING"):
        rows.append([("✖️ Bekor qilish", f"oc:{order.id}")])
    if order.status == "DELIVERED" and not order.customer_confirmed_at:
        rows.append([("✅ Qabul qildim", f"ok:{order.id}")])
    return kb(rows) if rows else kb([[("🔄 Yangilash", f"o:{order.id}")]])


def cancel_keyboard(order_id: int) -> dict:
    return kb([[("✅ Ha, bekor qilaman", f"ocy:{order_id}"), ("✖️ Yo'q", f"o:{order_id}")]])


def logout_keyboard(confirm: bool = False) -> dict:
    if confirm:
        return kb([[("✅ Ha, chiqaman", "out:yes"), ("✖️ Yo'q", "out:no")]])
    return kb([[("🚪 Botdan chiqish", "out:ask")]])


def pager(prefix: str, page: int, pages: int) -> list[tuple]:
    if pages <= 1:
        return []
    return [("◀️", f"{prefix}:{page - 1}") if page > 0 else ("·", "x"), (f"{page + 1}/{pages}", "x"),
            ("▶️", f"{prefix}:{page + 1}") if page + 1 < pages else ("·", "x")]


def map_link(lat, lng) -> str:
    return f"https://maps.google.com/?q={lat},{lng}"


def signed(amount) -> str:
    """Balans: manfiy — qarz, musbat — haq."""
    d = Decimal(str(amount or 0))
    if d < 0:
        return f"qarz <b>{money(-d)} so'm</b>"
    if d > 0:
        return f"haqingiz <b>{money(d)} so'm</b>"
    return "<b>0 so'm</b> — qarz yo'q"
