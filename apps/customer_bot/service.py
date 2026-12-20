"""Telegram mijoz boti — botni boshqarish: token (getMe bilan tekshirib, shifrlab), ishga tushirish (webhook / polling),
to'xtatish, jonli holat, bot profili (buyruqlar, tavsif, «Menu» → do'kon ilovasi).

Har kompaniya FAQAT o'z botini ulaydi (egasining qarori, 2026-11-17: mijozlar uchun umumiy bot yo'q; kuryer botida
umumiy bot avvalgidek — bu modulga aloqasi yo'q). Jadval `customer_bots`, webhook
`/api/v1/telegram/shop/{tid}/webhook/{secret}`. Telegram mijozi — kuryer botidagi `api_for` (testlar almashtiradi).
"""
from __future__ import annotations

import hashlib
import os
import re
import secrets
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.apikey.service import decrypt_key, encrypt_key
from apps.customer_bot import ui
from apps.customer_bot.control_models import CustomerBot, CustomerBotLink
from apps.telegram_courier import api as tg
from config import tenancy

TOKEN_RE = re.compile(r"^\d{6,12}:[A-Za-z0-9_-]{30,}$")


@dataclass
class Runtime:
    """Kompaniyaning hozir ishlayotgan boti: `row` — bot qatori (sozlamalar, xato shunga yoziladi), `api` — mijozi."""
    row: CustomerBot
    api: tg.TelegramApi

    def app_url(self, tid: int, page: str = "") -> Optional[str]:
        return ui.app_url(self.row.app_base, self.row.tenant_id, tid, page)


async def get_bot(control: AsyncSession, tid: int) -> Optional[CustomerBot]:
    return (await control.execute(select(CustomerBot).where(CustomerBot.tenant_id == tid))).scalar_one_or_none()


def usable(bot: Optional[CustomerBot]) -> bool:
    """Kompaniyaning o'z boti va tokeni bor (eski «umumiy bot» qatorlari bot hisoblanmaydi — `retire_shared`)."""
    return bot is not None and bot.kind == "OWN" and bool(bot.token_enc)


def token_of(bot: CustomerBot) -> str:
    return decrypt_key(bot.token_enc)


def api_of(bot: CustomerBot) -> tg.TelegramApi:
    return tg.api_for(token_of(bot))


async def runtime(control: AsyncSession, tid: int) -> Optional[Runtime]:
    """Kompaniya boti ishlayaptimi (RUNNING). Yo'q — None (xabar yuborilmaydi)."""
    row = await get_bot(control, tid)
    if not usable(row) or row.status != "RUNNING":
        return None
    return Runtime(row, api_of(row))


async def tenant_name(control: AsyncSession, tid: int) -> str:
    row = (await control.execute(select(tenancy.Tenant.name).where(tenancy.Tenant.id == tid))).scalar_one_or_none()
    return row or f"Kompaniya #{tid}"


def _env_base() -> str:
    return os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")


# ---------- token va rejim ----------
async def save_token(control: AsyncSession, tid: int, token: str, *, created_by: Optional[int]) -> CustomerBot:
    """Tokenni tekshirib (getMe) saqlaydi. Ishlayotgan bot to'xtatiladi — yangi token bilan qayta ishga tushiriladi.
    Kuryer botining tokeni va boshqa kompaniyaning mijoz boti qabul qilinmaydi: bitta botda ikki webhook bo'lmaydi."""
    token = (token or "").strip()
    if not TOKEN_RE.match(token):
        raise tg.TelegramError("Token ko'rinishi noto'g'ri — @BotFather bergan `123456:ABC…` shaklida bo'lsin")
    me = await tg.api_for(token).get_me()
    from apps.telegram_courier.control_models import TelegramBot
    bot_id = int(me.get("id") or 0) or None
    if bot_id is not None:
        courier = (await control.execute(select(TelegramBot.tenant_id).where(TelegramBot.bot_id == bot_id, TelegramBot.token_enc != "")
                                         .limit(1))).scalar_one_or_none()
        if courier is not None:
            raise tg.TelegramError("Bu bot kuryer boti sifatida ulangan — mijozlar uchun @BotFather'da alohida bot yarating")
        other = (await control.execute(select(CustomerBot.tenant_id).where(CustomerBot.bot_id == bot_id, CustomerBot.token_enc != "",
                                                                           CustomerBot.tenant_id != tid).limit(1))).scalar_one_or_none()
        if other is not None:
            raise tg.TelegramError("Bu bot boshqa kompaniyaga ulangan — har kompaniya uchun @BotFather'da alohida bot yarating")
    bot = await get_bot(control, tid)
    if usable(bot) and bot.status == "RUNNING":
        await _detach(bot)
    if bot is None:
        bot = CustomerBot(tenant_id=tid, token_enc=encrypt_key(token), created_by=created_by, webhook_secret=secrets.token_urlsafe(32))
        control.add(bot)
    else:
        bot.token_enc = encrypt_key(token)
        bot.webhook_secret = secrets.token_urlsafe(32)
    bot.kind = "OWN"
    if bot.mode not in ("WEBHOOK", "POLLING"):
        bot.mode = "WEBHOOK"
    bot.bot_id = bot_id
    bot.bot_username = me.get("username")
    bot.bot_name = me.get("first_name")
    bot.status, bot.last_error, bot.webhook_url, bot.last_update_id = "STOPPED", None, None, None
    await control.flush()
    return bot


async def _detach(bot: CustomerBot) -> None:
    """Botni to'xtatish: polling vazifasi va webhook olib tashlanadi (xatosi yutiladi)."""
    from apps.customer_bot import poller
    poller.stop(bot.tenant_id)
    try:
        await api_of(bot).delete_webhook()
    except tg.TelegramError:
        pass


def webhook_url(base: str, bot: CustomerBot) -> str:
    return f"{base.rstrip('/')}/api/v1/telegram/shop/{bot.tenant_id}/webhook/{bot.webhook_secret}"


async def start_bot(control: AsyncSession, bot: CustomerBot, *, mode: str, public_base: str) -> CustomerBot:
    """WEBHOOK: Telegram'ga URL beriladi (HTTPS shart); POLLING: server o'zi so'rab turadi. `public_base` — do'kon
    ilovasi manzili uchun ham asos (`app_base`); polling'da HTTPS bo'lmasa bot ilovasiz (matnli menyu) ishlaydi."""
    if not usable(bot):
        raise tg.TelegramError("Avval bot tokenini kiriting")
    mode = (mode or "WEBHOOK").upper()
    base = (public_base or "").strip().rstrip("/") or _env_base()
    api = api_of(bot)
    from apps.customer_bot import poller
    if mode == "WEBHOOK":
        if not base.startswith("https://"):
            raise tg.TelegramError("Webhook uchun ommaviy HTTPS manzil kerak (masalan https://market.mxsoft.uz)")
        poller.stop(bot.tenant_id)
        url = webhook_url(base, bot)
        await api.set_webhook(url, bot.webhook_secret)
        bot.webhook_url = url
    else:
        mode = "POLLING"
        try:
            await api.delete_webhook()
        except tg.TelegramError:
            pass
        bot.webhook_url = None
    bot.app_base = base or None
    bot.mode, bot.status, bot.last_error, bot.started_at = mode, "RUNNING", None, datetime.now()
    await control.flush()
    await ensure_profile(control, bot, api, force=True)
    if mode == "POLLING":
        poller.ensure(bot.tenant_id)
    return bot


async def stop_bot(control: AsyncSession, bot: CustomerBot) -> CustomerBot:
    from apps.customer_bot import poller
    poller.stop(bot.tenant_id)
    try:
        if usable(bot):
            await api_of(bot).delete_webhook()
    except tg.TelegramError as e:
        bot.last_error = e.description[:500]
    bot.status, bot.webhook_url = "STOPPED", None
    await control.flush()
    return bot


async def live_status(bot: CustomerBot) -> dict:
    out: dict = {"ok": False}
    if not bot.token_enc:
        out["error"] = "token yo'q"
        return out
    api = api_of(bot)
    try:
        me = await api.get_me()
        info = await api.get_webhook_info()
        out.update({"ok": True, "username": me.get("username"), "name": me.get("first_name"),
                    "webhook_url": info.get("url") or None, "pending": info.get("pending_update_count", 0),
                    "last_error": info.get("last_error_message")})
    except tg.TelegramError as e:
        out["error"] = e.description
    return out


_profiled: set[str] = set()


async def ensure_profile(control: AsyncSession, bot: CustomerBot, api: tg.TelegramApi, *, force: bool = False) -> None:
    """Bot profili: buyruqlar, tavsiflar va «Menu» tugmasi — do'kon ilovasi (HTTPS manzil bo'lsa, hamma chat uchun).
    Bezak: xatosi yutiladi."""
    key = f"{bot.tenant_id}:{hashlib.sha256((bot.token_enc or '').encode()).hexdigest()[:16]}:{bot.app_base or ''}"
    if not force and key in _profiled:
        return
    _profiled.add(key)
    try:
        company = await tenant_name(control, bot.tenant_id)
        await api.set_my_commands(ui.bot_commands())
        await api.set_my_description(ui.description(company))
        await api.set_my_short_description(ui.short_description(company))
        url = ui.app_url(bot.app_base, bot.tenant_id, bot.tenant_id)
        await api.set_chat_menu_button({"type": "web_app", "text": "🛍 Do'kon", "web_app": {"url": url}} if url else {"type": "commands"})
    except Exception as e:  # noqa: BLE001
        print(f"[!] customer bot profile (tenant {bot.tenant_id}): {e}")


async def retire_shared(control: AsyncSession) -> int:
    """Mijozlar uchun umumiy bot bekor qilingan (egasining qarori, 2026-11-17). Undan qolgan yozuvlar bir marta yopiladi:
    umumiy botning o'zi (`tenant_id = 0`) — webhook'i olib tashlanadi va qatori o'chiriladi; uni tanlagan kompaniyalar
    qatori — «o'z boti» rejimiga, to'xtatilgan holatda (sozlamalar va avval kiritilgan o'z tokeni saqlanadi; admin
    o'z botini ulab ishga tushiradi). Botga ulangan mijozlar (`customer_bot_links`) tegilmaydi. Qaytadi: nechta qator.
    Takror chaqirish zararsiz; chaqiruvchi commit qiladi."""
    rows = (await control.execute(select(CustomerBot).where((CustomerBot.tenant_id <= 0) | (CustomerBot.kind != "OWN")))).scalars().all()
    for row in rows:
        if row.tenant_id <= 0:
            if row.token_enc:
                await _detach(row)
            await control.delete(row)
            continue
        row.kind, row.status, row.webhook_url = "OWN", "STOPPED", None
        if row.mode not in ("WEBHOOK", "POLLING"):
            row.mode = "WEBHOOK"
    if rows:
        await control.flush()
    return len(rows)


# ---------- admin ko'rinishi ----------
async def stats(control: AsyncSession, tid: int) -> dict:
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    base = (CustomerBotLink.tenant_id == tid, CustomerBotLink.status == "ACTIVE")
    active = (await control.execute(select(func.count(CustomerBotLink.id)).where(*base))).scalar() or 0
    new_today = (await control.execute(select(func.count(CustomerBotLink.id)).where(*base, CustomerBotLink.linked_at >= today))).scalar() or 0
    created = (await control.execute(select(func.count(CustomerBotLink.id)).where(
        *base, CustomerBotLink.via.in_(("CREATED", "CONFIRMED"))))).scalar() or 0       # botda o'zi ro'yxatdan o'tgan (do'konda tasdiqlangani ham)
    pending = (await control.execute(select(func.count(CustomerBotLink.id)).where(
        CustomerBotLink.tenant_id == tid, CustomerBotLink.status == "PENDING"))).scalar() or 0
    blocked = (await control.execute(select(func.count(CustomerBotLink.id)).where(
        CustomerBotLink.tenant_id == tid, CustomerBotLink.status == "BLOCKED"))).scalar() or 0
    waiting = (await control.execute(select(func.count(CustomerBotLink.id)).where(
        CustomerBotLink.tenant_id == tid, CustomerBotLink.status == "WAITING"))).scalar() or 0
    return {"active": int(active), "new_today": int(new_today), "created": int(created), "pending": int(pending),
            "blocked": int(blocked), "waiting": int(waiting)}


def bot_link(bot: Optional[CustomerBot], branch_id: Optional[int] = None) -> Optional[str]:
    """Mijozlarga beriladigan havola: `t.me/<bot>`; filial bo'lsa `?start=b<ID>` — mijozning sukut do'koni shu bo'ladi."""
    if bot is None or not bot.bot_username:
        return None
    return f"https://t.me/{bot.bot_username}" + (f"?start=b{branch_id}" if branch_id else "")
