"""Telegram kuryer boti — mantiq.

Bot (kompaniya bo'yicha): token saqlash (getMe bilan tekshirib), ishga tushirish (webhook yoki polling),
to'xtatish, holat. Yoki kompaniya **umumiy** botni yoqadi (`kind=SHARED`) — SUPERADMIN sozlagan bitta bot
(`tenant_id=0`) hamma shunday kompaniyalarga xizmat qiladi: kod qaysi kompaniyaniki bo'lsa chat o'sha kompaniyaga
bog'lanadi, buyurtma xabarida kompaniya nomi chiqadi, tugmalar buyurtma orqali kompaniyani topadi. Kuryer: admin panel bergan 6 xonali kod → `/start KOD` yoki kodni yuborish → chat
xodimga bog'lanadi. Buyurtma READY bo'lgach filial kuryerlariga taklif (inline «Olaman»); birinchi bosgan
oladi (atomar UPDATE) → COURIER, boshqalarning xabari tahrirlanadi; «Yetkazildi» → DELIVERED; mijoz
ilovada «Qabul qildim» → kuryerga xabar. Hamma yozuv markaziy bazada, sotuv/qarz yo'li o'zgarmaydi.
"""
from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from apps.apikey.service import decrypt_key, encrypt_key
from apps.branch.models import Branch
from apps.customer.control_models import CustomerAccount, CustomerOrder, CustomerOrderItem
from apps.telegram_courier import api as tg
from apps.telegram_courier import photos
from apps.telegram_courier import ui
from apps.telegram_courier.control_models import GLOBAL_TENANT_ID, TelegramBot, TelegramCourierLink, TelegramOrderMessage, TelegramPairingCode
from apps.user.models import User
from config import tenancy

TOKEN_RE = re.compile(r"^\d{6,12}:[A-Za-z0-9_-]{30,}$")
CODE_TTL = timedelta(minutes=10)
OFFER_STATUSES = ("READY",)


GLOBAL_TID = GLOBAL_TENANT_ID


def _h(code: str) -> str:
    """Kod xeshi butun tizim bo'ylab (kompaniyaga bog'lanmagan) — umumiy bot kodni qaysi kompaniyaniki ekanini shu
    orqali topadi; `code_hash` unique, shuning uchun bir vaqtda ikki kompaniyada bir xil kod bo'lmaydi."""
    return hashlib.sha256(f"tg:{code.strip()}".encode()).hexdigest()


_esc = ui.esc
_money = ui.money


# ---------- bot ----------
async def get_bot(control: AsyncSession, tid: int) -> Optional[TelegramBot]:
    return (await control.execute(select(TelegramBot).where(TelegramBot.tenant_id == tid))).scalar_one_or_none()


async def get_global_bot(control: AsyncSession) -> Optional[TelegramBot]:
    """Umumiy bot (SUPERADMIN sozlaydi) — `tenant_id = 0` qatori."""
    return await get_bot(control, GLOBAL_TID)


def is_shared(bot: Optional[TelegramBot]) -> bool:
    return bot is not None and bot.kind == "SHARED"


def token_of(bot: TelegramBot) -> str:
    return decrypt_key(bot.token_enc)


def api_of(bot: TelegramBot) -> tg.TelegramApi:
    return tg.api_for(token_of(bot))


async def runtime(control: AsyncSession, tid: int) -> Optional[tuple[TelegramBot, tg.TelegramApi]]:
    """Kompaniya uchun hozir ishlayotgan bot: o'z boti (RUNNING) yoki kompaniya yoqgan umumiy bot (umumiy bot RUNNING).
    Yo'q bo'lsa None — xabar yuborilmaydi. Qaytgan qator — kompaniyaning o'z yozuvi (xato/hodisa shunga yoziladi)."""
    bot = await get_bot(control, tid)
    if bot is None or bot.status != "RUNNING":
        return None
    if bot.kind == "SHARED":
        g = await get_global_bot(control)
        if g is None or g.status != "RUNNING" or not g.token_enc:
            return None
        return bot, api_of(g)
    if not bot.token_enc:
        return None
    return bot, api_of(bot)


async def shared_tenant_ids(control: AsyncSession) -> list[int]:
    """Umumiy botni yoqgan kompaniyalar."""
    rows = (await control.execute(select(TelegramBot.tenant_id).where(TelegramBot.kind == "SHARED", TelegramBot.status == "RUNNING"))).scalars().all()
    return [int(t) for t in rows]


async def tenant_name(control: AsyncSession, tid: int) -> str:
    row = (await control.execute(select(tenancy.Tenant.name).where(tenancy.Tenant.id == tid))).scalar_one_or_none()
    return row or f"Kompaniya #{tid}"


async def use_shared_bot(control: AsyncSession, tid: int, *, created_by: Optional[int]) -> TelegramBot:
    """Kompaniya umumiy botga o'tadi: o'z boti ishlayotgan bo'lsa to'xtatiladi (token saqlanib qoladi — qaytish oson),
    qator `kind=SHARED, status=RUNNING` bo'ladi. Kuryer bog'lanishlari tegilmaydi (chat_id bot bo'ylab bir xil)."""
    bot = await get_bot(control, tid)
    if bot is not None and bot.kind == "OWN" and bot.status == "RUNNING" and bot.token_enc:
        from apps.telegram_courier import poller
        poller.stop(tid)
        try:
            await api_of(bot).delete_webhook()
        except tg.TelegramError:
            pass
    if bot is None:
        bot = TelegramBot(tenant_id=tid, token_enc="", created_by=created_by, webhook_secret="")
        control.add(bot)
    bot.kind, bot.mode, bot.status = "SHARED", "SHARED", "RUNNING"
    bot.webhook_url, bot.last_error, bot.started_at = None, None, datetime.now()
    await control.flush()
    return bot


async def use_own_bot(control: AsyncSession, bot: TelegramBot) -> bool:
    """Umumiy botdan o'z botiga qaytish: `kind=OWN`, to'xtatilgan holatda (admin «Ishga tushirish» bosadi).
    Qaytadi: token bormi (yo'q bo'lsa admin token kiritadi)."""
    bot.kind, bot.status, bot.webhook_url, bot.last_error = "OWN", "STOPPED", None, None
    if bot.mode not in ("WEBHOOK", "POLLING"):
        bot.mode = "WEBHOOK"
    await control.flush()
    return bool(bot.token_enc)


async def save_token(control: AsyncSession, tid: int, token: str, *, created_by: Optional[int]) -> TelegramBot:
    """Tokenni tekshirib (getMe) saqlaydi. Ishlayotgan bot bo'lsa to'xtatiladi — yangi token bilan qayta ishga tushiriladi."""
    token = token.strip()
    if not TOKEN_RE.match(token):
        raise tg.TelegramError("Token ko'rinishi noto'g'ri — @BotFather bergan `123456:ABC…` shaklida bo'lsin")
    me = await tg.api_for(token).get_me()
    # Mijoz botining tokeni bu yerga kiritilmasin — bitta botda ikki webhook bo'lmaydi (mijoz boti alohida)
    from apps.customer_bot.control_models import CustomerBot
    if me.get("id") and (await control.execute(select(CustomerBot.tenant_id).where(
            CustomerBot.bot_id == int(me["id"]), CustomerBot.token_enc != "").limit(1))).scalar_one_or_none() is not None:
        raise tg.TelegramError("Bu bot mijozlar boti sifatida ulangan — kuryerlar uchun @BotFather'da alohida bot yarating")
    bot = await get_bot(control, tid)
    if bot is not None and bot.status == "RUNNING" and bot.kind != "SHARED" and bot.token_enc:
        try:
            await api_of(bot).delete_webhook()
        except tg.TelegramError:
            pass
        from apps.telegram_courier import poller
        poller.stop(tid)
    if bot is None:
        bot = TelegramBot(tenant_id=tid, token_enc=encrypt_key(token), created_by=created_by, webhook_secret=secrets.token_urlsafe(32))
        control.add(bot)
    else:
        bot.token_enc = encrypt_key(token)
        bot.webhook_secret = secrets.token_urlsafe(32)
    bot.kind = "GLOBAL" if tid == GLOBAL_TID else "OWN"     # umumiy botdan o'z botiga o'tish ham shu yerda
    if bot.mode not in ("WEBHOOK", "POLLING"):
        bot.mode = "WEBHOOK"
    bot.bot_id = int(me.get("id") or 0) or None
    bot.bot_username = me.get("username")
    bot.bot_name = me.get("first_name")
    bot.status, bot.last_error, bot.webhook_url, bot.last_update_id = "STOPPED", None, None, None
    await control.flush()
    return bot


def webhook_url(base: str, bot: TelegramBot) -> str:
    return f"{base.rstrip('/')}/api/v1/telegram/courier/{bot.tenant_id}/webhook/{bot.webhook_secret}"


async def start_bot(control: AsyncSession, bot: TelegramBot, *, mode: str, public_base: str) -> TelegramBot:
    """WEBHOOK: Telegram'ga URL beriladi (ommaviy HTTPS manzil shart); POLLING: server o'zi so'rab turadi.
    SHARED qator (kompaniya umumiy botda): shunchaki yoqiladi — umumiy botning rejimi SUPERADMIN'da."""
    if bot.kind == "SHARED":
        bot.mode, bot.status, bot.last_error, bot.started_at = "SHARED", "RUNNING", None, datetime.now()
        await control.flush()
        return bot
    if not bot.token_enc:
        raise tg.TelegramError("Avval bot tokenini kiriting")
    mode = (mode or "WEBHOOK").upper()
    api = api_of(bot)
    from apps.telegram_courier import poller
    if mode == "WEBHOOK":
        base = (public_base or "").strip()
        if not base.startswith("https://"):
            raise tg.TelegramError("Webhook uchun ommaviy HTTPS manzil kerak (masalan https://market.mxsoft.uz)")
        poller.stop(bot.tenant_id)
        url = webhook_url(base, bot)
        await api.set_webhook(url, bot.webhook_secret)
        bot.webhook_url = url
    else:
        try:
            await api.delete_webhook()
        except tg.TelegramError:
            pass
        bot.webhook_url = None
    bot.mode, bot.status, bot.last_error, bot.started_at = mode, "RUNNING", None, datetime.now()
    await control.flush()
    await ensure_profile(control, bot, api, force=True)
    if mode == "POLLING":
        poller.ensure(bot.tenant_id)
    return bot


async def stop_bot(control: AsyncSession, bot: TelegramBot) -> TelegramBot:
    if bot.kind == "SHARED":           # kompaniya umumiy botni o'zi uchun o'chirdi — umumiy bot ishlashda davom etadi
        bot.status, bot.webhook_url = "STOPPED", None
        await control.flush()
        return bot
    from apps.telegram_courier import poller
    poller.stop(bot.tenant_id)
    try:
        if bot.token_enc:
            await api_of(bot).delete_webhook()
    except tg.TelegramError as e:
        bot.last_error = e.description[:500]
    bot.status, bot.webhook_url = "STOPPED", None
    await control.flush()
    return bot


async def live_status(bot: TelegramBot) -> dict:
    """Telegram tomonidan ko'rinish: bot nomi, webhook holati, kutilayotgan yangilanishlar."""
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
                    "last_error": info.get("last_error_message"), "last_error_at": info.get("last_error_date")})
    except tg.TelegramError as e:
        out["error"] = e.description
    return out


# ---------- kuryer ulanishi ----------
async def create_pairing_code(control: AsyncSession, tid: int, user: User, *, created_by: Optional[int]) -> str:
    """6 xonali kod, 10 daqiqa, butun tizimda noyob (umumiy bot kod bo'yicha kompaniyani topadi).
    Bir kundan oshgan eski kodlar tozalanadi — jadval o'smaydi, kodlar qayta ishlatiladi."""
    await control.execute(delete(TelegramPairingCode).where(TelegramPairingCode.expires_at < datetime.now() - timedelta(days=1)))
    for _ in range(30):
        code = f"{secrets.randbelow(10**6):06d}"
        taken = (await control.execute(select(TelegramPairingCode.id).where(TelegramPairingCode.code_hash == _h(code)))).scalar_one_or_none()
        if taken is None:
            break
    else:
        raise tg.TelegramError("Kod yaratib bo'lmadi — qayta urinib ko'ring")
    name = " ".join(p for p in (user.first_name, user.last_name) if p).strip() or user.username
    control.add(TelegramPairingCode(tenant_id=tid, user_id=user.id, user_name=name, code_hash=_h(code),
                                    expires_at=datetime.now() + CODE_TTL, created_by=created_by))
    await control.flush()
    return code


async def find_code(control: AsyncSession, code: str) -> Optional[TelegramPairingCode]:
    """Amaldagi (ishlatilmagan, muddati o'tmagan) kod — qaysi kompaniyaniki ekani `tenant_id` da."""
    row = (await control.execute(select(TelegramPairingCode).where(TelegramPairingCode.code_hash == _h(code)))).scalar_one_or_none()
    if row is None or row.used_at is not None or row.expires_at <= datetime.now():
        return None
    return row


async def links_of(control: AsyncSession, tid: int, *, active_only: bool = True) -> list[TelegramCourierLink]:
    q = select(TelegramCourierLink).where(TelegramCourierLink.tenant_id == tid)
    if active_only:
        q = q.where(TelegramCourierLink.status == "ACTIVE")
    return list((await control.execute(q.order_by(TelegramCourierLink.id))).scalars().all())


async def link_by_chat(control: AsyncSession, tid: int, chat_id: int) -> Optional[TelegramCourierLink]:
    return (await control.execute(select(TelegramCourierLink).where(
        TelegramCourierLink.tenant_id == tid, TelegramCourierLink.chat_id == chat_id, TelegramCourierLink.status == "ACTIVE"))).scalar_one_or_none()


async def unlink(control: AsyncSession, link: TelegramCourierLink) -> None:
    link.status, link.unlinked_at = "UNLINKED", datetime.now()


async def pair(control: AsyncSession, tid: int, chat: dict, code: str) -> Optional[TelegramCourierLink]:
    """Kod to'g'ri bo'lsa chatni xodimga bog'laydi (eski bog'lanish o'sha chat/xodimda bo'lsa yangilanadi)."""
    row = (await control.execute(select(TelegramPairingCode).where(TelegramPairingCode.code_hash == _h(code), TelegramPairingCode.tenant_id == tid)
                                 .with_for_update())).scalar_one_or_none()
    if row is None or row.used_at is not None or row.expires_at <= datetime.now():
        return None
    chat_id = int(chat["id"])
    branch_id: Optional[int] = None
    try:
        async with tenancy.tenant_session(tid) as ts:
            u = (await ts.execute(select(User).where(User.id == row.user_id))).scalar_one_or_none()
            if u is not None:
                branch_id = u.branch_id
    except Exception:  # noqa: BLE001
        pass
    existing = (await control.execute(select(TelegramCourierLink).where(TelegramCourierLink.tenant_id == tid, TelegramCourierLink.chat_id == chat_id))).scalar_one_or_none()
    # Xodimning boshqa chatdagi eski bog'lanishi uziladi — bitta xodim bitta telefon
    for old in (await control.execute(select(TelegramCourierLink).where(TelegramCourierLink.tenant_id == tid, TelegramCourierLink.user_id == row.user_id,
                                                                       TelegramCourierLink.status == "ACTIVE", TelegramCourierLink.chat_id != chat_id))).scalars().all():
        await unlink(control, old)
    name = " ".join(p for p in (chat.get("first_name"), chat.get("last_name")) if p).strip() or None
    if existing is None:
        existing = TelegramCourierLink(tenant_id=tid, chat_id=chat_id)
        control.add(existing)
    existing.user_id, existing.user_name, existing.user_branch_id = row.user_id, row.user_name, branch_id
    existing.tg_username, existing.tg_name = chat.get("username"), name
    existing.status, existing.linked_at, existing.unlinked_at, existing.last_seen_at = "ACTIVE", datetime.now(), None, datetime.now()
    row.used_at = datetime.now()
    await control.flush()
    return existing


# ---------- buyurtma xabarlari ----------
async def _branch_name(tid: int, branch_id: Optional[int]) -> Optional[str]:
    if not branch_id:
        return None
    try:
        async with tenancy.tenant_session(tid) as ts:
            return (await ts.execute(select(Branch.name).where(Branch.id == branch_id))).scalar_one_or_none()
    except Exception:  # noqa: BLE001
        return None


def _item_lines(items) -> list[str]:
    """Tarkib qatorlari: yig'ilgan miqdor (bo'lsa), o'rniga olingan tovar nomi; yo'q (MISSING) tovar chiqmaydi."""
    shown = []
    for it in items:
        st = getattr(it, "pick_status", "PENDING") or "PENDING"
        if st == "MISSING":
            continue
        name = it.substitute_name if st == "SUBSTITUTED" and it.substitute_name else it.name
        q = it.picked_quantity if (it.picked_quantity is not None and st in ("PARTIAL", "FOUND", "SUBSTITUTED")) else it.quantity
        shown.append(f"• {_esc(name)} × {ui.qty(q)}")
    return shown


async def order_text(control: AsyncSession, order: CustomerOrder, *, title: str) -> str:
    """Buyurtma kartasi: sarlavha, filial (umumiy botda kompaniya ham), mijoz va telefoni (Telegram bosib qo'ng'iroq
    qilinadigan qiladi), manzil va xarita, tarkib, jami, izoh, vaqt — bo'limlar chiziq bilan ajratilgan."""
    acc = await control.get(CustomerAccount, order.account_id)
    items = (await control.execute(select(CustomerOrderItem).where(CustomerOrderItem.order_id == order.id).order_by(CustomerOrderItem.id))).scalars().all()
    branch = await _branch_name(order.tenant_id, order.branch_id)
    head = [f"<b>{title} #{order.id}</b>"]
    where = [f"🏬 {_esc(branch)}"] if branch else []
    if is_shared(await get_bot(control, order.tenant_id)):      # umumiy botda kuryer bir nechta kompaniyada bo'lishi mumkin
        where.append(f"🏪 {_esc(await tenant_name(control, order.tenant_id))}")
    if where:
        head.append(" · ".join(where))
    contact = []
    if acc is not None:
        if acc.name:
            contact.append(f"👤 {_esc(acc.name)}")
        if acc.phone:
            contact.append(f"📞 {_esc(acc.phone)}")
    if order.address:
        contact.append(f"📍 {_esc(order.address)}")
    if order.lat is not None and order.lng is not None:
        contact.append(f'🗺 <a href="{ui.map_link(order.lat, order.lng)}">Xaritada ko\'rish</a>')
    shown = _item_lines(items)
    goods = []
    if shown:
        goods = [f"🧾 <b>Tarkibi</b> · {len(shown)} xil", *shown[:15]]
        if len(shown) > 15:
            goods.append(f"… va yana {len(shown) - 15} qator")
    total = [f"💰 Jami: <b>{_money(order.total_amount)} so'm</b>" + (" · to'langan" if order.sale_external_id else "")]
    if order.note:
        total.append(f"💬 <i>{_esc(order.note)}</i>")
    if order.created_at:
        total.append(f"🕒 Buyurtma vaqti: {order.created_at.strftime('%d.%m %H:%M')}")
    body = f"\n{ui.LINE}\n".join("\n".join(part) for part in (contact, goods, total) if part)
    return "\n".join(head) + f"\n{ui.LINE}\n" + body


_kb = ui.kb
offer_keyboard = ui.offer_keyboard
mine_keyboard = ui.mine_keyboard


def _eligible_links(links: list[TelegramCourierLink], order: CustomerOrder) -> list[TelegramCourierLink]:
    """Filialga biriktirilgan kuryer — o'z filiali buyurtmalari; filialsiz kuryer — hammasi."""
    return [l for l in links if l.user_branch_id is None or order.branch_id is None or l.user_branch_id == order.branch_id]


async def offer_order(control: AsyncSession, order: CustomerOrder) -> int:
    """READY buyurtmani filial kuryerlariga taklif qiladi. Bot ishlamasa / kuryer yo'q — 0. Chaqiruvchi commit qiladi."""
    rt = await runtime(control, order.tenant_id)
    if rt is None or order.status not in OFFER_STATUSES or order.courier_user_id or order.courier_id:
        return 0
    bot, api = rt
    links = _eligible_links(await links_of(control, order.tenant_id), order)
    if not links:
        return 0
    text = await order_text(control, order, title="🛒 Yangi buyurtma")
    sent = 0
    for link in links:
        try:
            msg = await api.send_message(link.chat_id, text, offer_keyboard(order))
        except tg.TelegramError as e:
            bot.last_error = f"chat {link.chat_id}: {e.description[:200]}"
            continue
        control.add(TelegramOrderMessage(tenant_id=order.tenant_id, order_id=order.id, chat_id=link.chat_id, message_id=int(msg.get("message_id") or 0), kind="OFFER"))
        sent += 1
    bot.last_event_at = datetime.now()
    await control.flush()
    return sent


async def offer_order_safe(order_id: int) -> int:
    """Alohida tranzaksiyada — chaqiruvchining ishini buzmaydi."""
    try:
        async with tenancy.control_session() as control:
            order = await control.get(CustomerOrder, order_id)
            if order is None:
                return 0
            n = await offer_order(control, order)
            await control.commit()
            return n
    except Exception as e:  # noqa: BLE001
        print(f"[!] telegram offer #{order_id}: {e}")
        return 0


async def notify_courier(order_id: int, text: str) -> None:
    """Buyurtma kuryeriga xabar (mijoz qabul qildi va h.k.). Alohida tranzaksiya, xatosi yutiladi."""
    try:
        async with tenancy.control_session() as control:
            order = await control.get(CustomerOrder, order_id)
            if order is None or not order.courier_user_id:
                return
            rt = await runtime(control, order.tenant_id)
            if rt is None:
                return
            link = (await control.execute(select(TelegramCourierLink).where(
                TelegramCourierLink.tenant_id == order.tenant_id, TelegramCourierLink.user_id == order.courier_user_id,
                TelegramCourierLink.status == "ACTIVE"))).scalar_one_or_none()
            if link is None:
                return
            await rt[1].send_message(link.chat_id, text, ui.main_menu())
    except Exception as e:  # noqa: BLE001
        print(f"[!] telegram notify #{order_id}: {e}")


# ---------- kuryer amallari ----------
async def _available_orders(control: AsyncSession, tid: int, link: TelegramCourierLink) -> list[CustomerOrder]:
    q = select(CustomerOrder).where(CustomerOrder.tenant_id == tid, CustomerOrder.status.in_(OFFER_STATUSES),
                                    CustomerOrder.courier_user_id.is_(None), CustomerOrder.courier_id.is_(None))
    if link.user_branch_id is not None:
        q = q.where((CustomerOrder.branch_id == link.user_branch_id) | CustomerOrder.branch_id.is_(None))
    return list((await control.execute(q.order_by(CustomerOrder.id))).scalars().all())


async def _my_orders(control: AsyncSession, tid: int, link: TelegramCourierLink) -> list[CustomerOrder]:
    return list((await control.execute(select(CustomerOrder).where(
        CustomerOrder.tenant_id == tid, CustomerOrder.courier_user_id == link.user_id, CustomerOrder.status == "COURIER"
    ).order_by(CustomerOrder.id))).scalars().all())


async def take_order(control: AsyncSession, api: tg.TelegramApi, tid: int, link: TelegramCourierLink, order_id: int) -> tuple[bool, str]:
    # Majburiy fotohisobot: yetkazilgan buyurtmasining rasmi yuborilmaguncha yangisini ololmaydi
    if await photos.mode_of(control, tid) == "REQUIRED":
        pending = await photos.pending_orders(control, tid, link.user_id)
        if pending and not any(o.id == order_id for o in pending):
            return False, "📸 Avval fotohisobot yuboring: " + ", ".join(f"#{o.id}" for o in pending[:5])
    res = await control.execute(
        update(CustomerOrder).where(CustomerOrder.id == order_id, CustomerOrder.tenant_id == tid, CustomerOrder.status.in_(OFFER_STATUSES),
                                    CustomerOrder.courier_user_id.is_(None), CustomerOrder.courier_id.is_(None))
        .values(status="COURIER", courier_user_id=link.user_id, courier_name=link.user_name).returning(CustomerOrder.id))
    if res.scalar_one_or_none() is None:
        order = await control.get(CustomerOrder, order_id)
        if order is None:
            return False, "Buyurtma topilmadi"
        if order.courier_user_id == link.user_id:
            return True, "Bu buyurtma sizda"
        return False, f"Buyurtmani {order.courier_name or 'boshqa kuryer'} olgan" if order.courier_user_id or order.courier_id else ui.status_text(order.status)
    order = await control.get(CustomerOrder, order_id)
    # Boshqa kuryerlardagi taklif xabarlari — tugmasiz, kim olgani bilan
    msgs = (await control.execute(select(TelegramOrderMessage).where(TelegramOrderMessage.tenant_id == tid, TelegramOrderMessage.order_id == order_id,
                                                                     TelegramOrderMessage.kind == "OFFER"))).scalars().all()
    for m in msgs:
        try:
            if m.chat_id == link.chat_id:
                await api.edit_message_text(m.chat_id, m.message_id, await order_text(control, order, title="🚚 Sizning buyurtmangiz"), mine_keyboard(order))
                m.kind = "MINE"
            else:
                await api.edit_message_text(m.chat_id, m.message_id, f"⚪️ Buyurtma #{order_id} — <b>{_esc(link.user_name)}</b> oldi")
        except tg.TelegramError:
            pass
    try:
        from apps.customer.picking_service import notify
        await notify(tid, "courier", order, courier_name=link.user_name)
    except Exception:  # noqa: BLE001
        pass
    return True, f"✅ Buyurtma #{order_id} sizda"


async def deliver_order(control: AsyncSession, api: tg.TelegramApi, tid: int, link: TelegramCourierLink, order_id: int) -> tuple[bool, str]:
    order = await control.get(CustomerOrder, order_id)
    if order is None or order.tenant_id != tid:
        return False, "Buyurtma topilmadi"
    if order.courier_user_id != link.user_id:
        return False, "Bu buyurtma sizda emas"
    if order.status == "DELIVERED":
        return True, "Allaqachon yetkazilgan"
    if order.status != "COURIER":
        return False, ui.status_text(order.status)
    order.status, order.delivered_at = "DELIVERED", datetime.now()
    link.deliveries = (link.deliveries or 0) + 1
    # Tashqi savdo paneli «Foto hisobotlar» — yangi yetkazish darhol ko'rinsin (commit'dan keyin debounce bilan o'qiladi)
    try:
        from apps.realtime import bus
        from config.tasks import spawn
        spawn(bus.publish(tid, {"type": "trade.photos", "order_id": order_id}))
    except Exception:  # noqa: BLE001 — shina yiqilsa yetkazish to'xtamaydi
        pass
    done = (f"✅ <b>Buyurtma #{order_id} yetkazildi</b> · {order.delivered_at.strftime('%H:%M')}\n"
            + (f"📍 {_esc(order.address)}\n" if order.address else "")
            + f"💰 {_money(order.total_amount)} so'm\n\n⏳ Mijoz tasdig'i kutilmoqda — tasdiqlasa xabar keladi.")
    # Fotohisobot (kompaniya rejimi OFF bo'lmasa): buyurtma «kutilmoqda», chat shu buyurtma uchun rasm kutadi
    mode = await photos.mode_of(control, tid)
    markup = None
    if mode != "OFF":
        order.photo_report = "PENDING"
        link.photo_order_id, link.photo_order_at = order.id, datetime.now()
        done += "\n\n📸 <b>Fotohisobot</b> — topshirilgan buyurtma rasmini shu chatga yuboring."
        markup = ui.photo_keyboard(order.id)
    msgs = (await control.execute(select(TelegramOrderMessage).where(TelegramOrderMessage.tenant_id == tid, TelegramOrderMessage.order_id == order_id,
                                                                     TelegramOrderMessage.chat_id == link.chat_id))).scalars().all()
    for m in msgs:
        try:
            await api.edit_message_text(m.chat_id, m.message_id, done, markup)
        except tg.TelegramError:
            pass
    if mode != "OFF":
        try:
            await api.send_message(link.chat_id, ui.photo_prompt(order.id, required=mode == "REQUIRED"))
        except tg.TelegramError:
            pass
    try:
        from apps.customer.picking_service import notify
        await notify(tid, "delivered", order, courier_name=link.user_name)
    except Exception:  # noqa: BLE001
        pass
    return True, f"📦 #{order_id} yetkazildi" + (" — endi fotohisobot yuboring 📸" if mode != "OFF" else "")


async def drop_order(control: AsyncSession, api: tg.TelegramApi, tid: int, link: TelegramCourierLink, order_id: int) -> tuple[bool, str]:
    order = await control.get(CustomerOrder, order_id)
    if order is None or order.tenant_id != tid or order.courier_user_id != link.user_id:
        return False, "Bu buyurtma sizda emas"
    if order.status != "COURIER":
        return False, ui.status_text(order.status)
    order.status, order.courier_user_id, order.courier_name = "READY", None, None
    for m in (await control.execute(select(TelegramOrderMessage).where(TelegramOrderMessage.tenant_id == tid, TelegramOrderMessage.order_id == order_id))).scalars().all():
        if m.chat_id == link.chat_id:          # qaytargan kuryerning eski kartasi — tugmasiz
            try:
                await api.edit_message_text(m.chat_id, m.message_id, f"↩️ Buyurtma #{order_id} navbatga qaytarildi — kuryerlarga qayta yuborildi.")
            except tg.TelegramError:
                pass
        await control.delete(m)
    await control.flush()
    await offer_order(control, order)
    return True, f"↩️ #{order_id} navbatga qaytdi"


# ---------- yangilanishlarni qayta ishlash ----------
HELP = ui.HELP
_profiled: set[str] = set()


async def ensure_profile(control: AsyncSession, bot: TelegramBot, api: tg.TelegramApi, *, force: bool = False) -> None:
    """Bot profili: «Menu» tugmasidagi buyruqlar, bo'sh chatdagi tavsif va qisqa tavsif. Ishga tushirishda majburan,
    aks holda jarayonda bir marta (birinchi yangilanishda) — oldin yoqilgan botlar ham o'zi yangilanadi. Bezak:
    xatosi yutiladi."""
    key = f"{bot.tenant_id}:{hashlib.sha256((bot.token_enc or '').encode()).hexdigest()[:16]}"
    if not force and key in _profiled:
        return
    _profiled.add(key)
    try:
        company = None if bot.tenant_id == GLOBAL_TID else await tenant_name(control, bot.tenant_id)
        await api.set_my_commands(ui.bot_commands())
        await api.set_my_description(ui.description(company))
        await api.set_my_short_description(ui.short_description(company))
    except Exception as e:  # noqa: BLE001
        print(f"[!] telegram profile (tenant {bot.tenant_id}): {e}")


async def handle_update(tid: int, upd: dict) -> None:
    """Bitta Telegram yangilanishi (webhook yoki polling). Xato bot holatiga yoziladi, so'rov yiqilmaydi.
    `tid == GLOBAL_TID` — umumiy bot: chat qaysi kompaniya(lar)ga ulanganini o'zi topadi."""
    async with tenancy.control_session() as control:
        bot = await get_bot(control, tid)
        if bot is None or not bot.token_enc:
            return
        api = api_of(bot)
        shared = tid == GLOBAL_TID
        try:
            if "callback_query" in upd:
                await _on_callback(control, api, bot, upd["callback_query"], shared=shared)
            elif "message" in upd:
                await _on_message(control, api, bot, upd["message"], shared=shared)
            bot.last_event_at = datetime.now()
            await control.commit()
        except tg.TelegramError as e:
            bot.last_error = e.description[:500]
            await control.commit()
        except Exception as e:  # noqa: BLE001
            await control.rollback()
            print(f"[!] telegram update (tenant {tid}): {type(e).__name__}: {e}")
            return
        await ensure_profile(control, bot, api)


async def _chat_links(control: AsyncSession, bot: TelegramBot, chat_id: int, shared: bool) -> list[TelegramCourierLink]:
    """Chatning shu botdagi faol bog'lanishlari: o'z botida — bitta (yoki yo'q), umumiy botda — har kompaniya uchun bittadan."""
    if shared:
        return await _shared_links(control, chat_id)
    link = await link_by_chat(control, bot.tenant_id, chat_id)
    return [link] if link is not None else []


async def _welcome(api: tg.TelegramApi, chat_id: int, tid: int, name: str) -> None:
    """Kompaniya logotipi bo'lsa — salomlashish banneri (rasm). Bezak: alohida sessiyada o'qiladi, xatosi yutiladi —
    ulanish va matnli javob baribir ketadi."""
    try:
        from apps.company.logo import get_logo
        async with tenancy.control_session() as c:
            row = await get_logo(c, tid)
            if row is None:
                return
            company = await tenant_name(c, tid)
            content, key = row.content, row.sha256
        img = ui.welcome_banner(content, key=key)
        if img:
            await api.send_photo(chat_id, img, ui.welcome_caption(name, company))
    except Exception as e:  # noqa: BLE001
        print(f"[!] telegram banner (tenant {tid}): {e}")


async def _pair_reply(control: AsyncSession, api: tg.TelegramApi, bot: TelegramBot, chat_id: int, who: dict, code: str, *, shared: bool) -> None:
    if shared:
        link, reply = await _shared_pair(control, who, code)
    else:
        link = await pair(control, bot.tenant_id, who, code)
        reply = f"✅ Ulandi: <b>{_esc(link.user_name)}</b>\n\n{HELP}" if link is not None else ui.BAD_CODE
    if link is None:
        await api.send_message(chat_id, reply)
        return
    await _welcome(api, chat_id, link.tenant_id, link.user_name)
    await api.send_message(chat_id, reply, ui.main_menu())


async def _on_message(control: AsyncSession, api: tg.TelegramApi, bot: TelegramBot, msg: dict, *, shared: bool) -> None:
    chat = msg.get("chat") or {}
    chat_id = int(chat.get("id") or 0)
    text = (msg.get("text") or "").strip()
    if not chat_id or chat.get("type") not in (None, "private"):
        return
    links = await _chat_links(control, bot, chat_id, shared)
    cmd, _, arg = text.partition(" ")
    cmd = cmd.lower()
    who = {**(msg.get("from") or {}), "id": chat_id}
    if cmd in ("/id", "/chatid"):
        # Chat ID — MX Agent rejali hisobot / kuzatuv natijasini shu chatga yuborish uchun (admin panel → MX Agent → Rejalar)
        await api.send_message(chat_id, f"Sizning chat ID: <code>{chat_id}</code>\n\nUni admin paneldagi «MX Agent → Rejalar» "
                                        "formasiga kiriting — hisobot va ogohlantirishlar shu yerga keladi.")
        return
    if cmd.startswith("/start"):
        code = arg.strip()
        if code and re.fullmatch(r"\d{6}", code):
            await _pair_reply(control, api, bot, chat_id, who, code, shared=shared)
            return
        if links:
            if len({l.tenant_id for l in links}) == 1:
                await _welcome(api, chat_id, links[0].tenant_id, links[0].user_name)
            greet = f"👋 {_esc(links[0].user_name)}, siz ulangansiz"
            if shared:
                greet += ": " + ", ".join(f"«{_esc(await tenant_name(control, l.tenant_id))}»" for l in links)
            await api.send_message(chat_id, f"{greet}.\n\n{HELP}", ui.main_menu())
            return
        await api.send_message(chat_id, ui.ASK_CODE, ui.REMOVE_MENU)
        return
    if re.fullmatch(r"\d{6}", text):          # ulangan kuryer yangi (yoki boshqa kompaniya) kodini ham yuborishi mumkin
        await _pair_reply(control, api, bot, chat_id, who, text, shared=shared)
        return
    if not links:
        await api.send_message(chat_id, ui.NOT_LINKED, ui.REMOVE_MENU)
        return
    now = datetime.now()
    for l in links:
        l.last_seen_at = now
    file = photos.pick_file(msg)
    if file is not None:                     # yetkazish fotohisoboti (rasm yoki rasm-fayl; izoh — caption)
        await _on_photo(control, api, chat_id, links, file, (msg.get("caption") or "").strip())
        return
    action = ui.action_of(text)
    if action == "orders":
        body, markup = await _orders_view(control, links, 0, shared=shared)
        await api.send_message(chat_id, body, markup)
    elif action == "my":
        await _send_mine(control, api, chat_id, links)
    elif action == "today":
        await api.send_message(chat_id, await _today_text(control, links), ui.main_menu())
    elif action == "profile":
        await api.send_message(chat_id, await _profile_text(control, links), ui.logout_keyboard())
    elif action == "logout":
        for l in links:
            await unlink(control, l)
        await api.send_message(chat_id, ui.LOGGED_OUT, ui.REMOVE_MENU)
    else:
        await api.send_message(chat_id, HELP, ui.main_menu())


async def _send_card(control: AsyncSession, api: tg.TelegramApi, chat_id: int, tid: int, order: CustomerOrder, *, mine: bool) -> None:
    """To'liq karta (taklif yoki «sizning buyurtmangiz») — kuzatiladi: kimdir olsa / yetkazilsa tahrirlanadi."""
    if mine:
        text, markup, kind = await order_text(control, order, title="🚚 Sizning buyurtmangiz"), mine_keyboard(order), "MINE"
    else:
        text, markup, kind = await order_text(control, order, title="🛒 Tayyor buyurtma"), offer_keyboard(order), "OFFER"
    m = await api.send_message(chat_id, text, markup)
    control.add(TelegramOrderMessage(tenant_id=tid, order_id=order.id, chat_id=chat_id, message_id=int(m.get("message_id") or 0), kind=kind))


async def _photo_target(control: AsyncSession, links: list[TelegramCourierLink]) -> tuple[Optional[TelegramCourierLink], Optional[CustomerOrder]]:
    """Chat hozir qaysi buyurtma uchun rasm yuboryapti: eng oxirgi o'rnatilgan (muddati o'tmagan) nishon; buyurtma
    hali shu kuryerniki va yetkazilgan bo'lsin — aks holda nishon tozalanadi."""
    now = datetime.now()
    cands = [l for l in links if l.photo_order_id and l.photo_order_at and now - l.photo_order_at < photos.TARGET_TTL]
    for l in sorted(cands, key=lambda x: x.photo_order_at, reverse=True):
        order = await control.get(CustomerOrder, l.photo_order_id)
        if order is not None and order.tenant_id == l.tenant_id and order.courier_user_id == l.user_id and order.status == "DELIVERED":
            return l, order
        l.photo_order_id = l.photo_order_at = None
    return None, None


async def _on_photo(control: AsyncSession, api: tg.TelegramApi, chat_id: int, links: list[TelegramCourierLink], file: dict, caption: str) -> None:
    """Kuryer rasm yubordi → yetkazilgan buyurtmasining fotohisobotiga. Nishon: hozirgina yetkazilgan (yoki «📸» bilan
    tanlangan) buyurtma; yo'q bo'lsa kutilayotgan yagona buyurtma; bir nechta bo'lsa — tanlash so'raladi."""
    link, order = await _photo_target(control, links)
    if order is None:
        pend = [(l, o) for l in links for o in await photos.pending_orders(control, l.tenant_id, l.user_id)]
        if len(pend) == 1:
            link, order = pend[0]
        elif pend:
            ids = [o.id for _, o in pend]
            await api.send_message(chat_id, "📸 Bu rasm qaysi buyurtma uchun? Tanlang, so'ng rasmni qayta yuboring.\n\n"
                                   + ui.photo_pending_text(ids), ui.photo_choice_keyboard(ids))
            return
        else:
            await api.send_message(chat_id, ui.NO_PHOTO_TARGET, ui.main_menu())
            return
    photo, state = await photos.add_photo(control, api, link, order, file, caption)
    if state == "OK":
        try:
            from apps.realtime import bus
            from config.tasks import spawn
            spawn(bus.publish(order.tenant_id, {"type": "trade.photos", "order_id": order.id}))
        except Exception:  # noqa: BLE001
            pass
    link.photo_order_id, link.photo_order_at = order.id, datetime.now()      # keyingi rasmlar ham shu buyurtmaga
    if state == "LIMIT":
        await api.send_message(chat_id, ui.PHOTO_LIMIT.format(id=order.id, n=photos.MAX_PER_ORDER), ui.photo_done_keyboard(order.id))
        return
    if state == "DUPLICATE":
        await api.send_message(chat_id, ui.PHOTO_DUPLICATE)
        return
    await api.send_message(chat_id, ui.photo_accepted(order.id, int(order.photo_count or 0)), ui.photo_done_keyboard(order.id))
    try:
        from apps.customer.picking_service import notify
        await notify(order.tenant_id, "photo", order, courier_name=link.user_name, photo_count=int(order.photo_count or 0))
    except Exception:  # noqa: BLE001
        pass


async def _photo_reminder(control: AsyncSession, api: tg.TelegramApi, chat_id: int, links: list[TelegramCourierLink]) -> int:
    """Fotohisobot kutilayotgan buyurtmalar ro'yxati (tugmalar bilan). Qaytadi: nechta."""
    ids = [o.id for l in links for o in await photos.pending_orders(control, l.tenant_id, l.user_id)]
    if ids:
        await api.send_message(chat_id, ui.photo_pending_text(ids), ui.photo_choice_keyboard(ids))
    return len(ids)


async def _send_mine(control: AsyncSession, api: tg.TelegramApi, chat_id: int, links: list[TelegramCourierLink]) -> None:
    await _photo_reminder(control, api, chat_id, links)     # avval eslatma — oxirgi xabar avvalgidek kartalar / «yo'q»
    sent = 0
    for l in links:
        for o in (await _my_orders(control, l.tenant_id, l))[:10]:
            await _send_card(control, api, chat_id, l.tenant_id, o, mine=True)
            sent += 1
    if not sent:
        await api.send_message(chat_id, ui.NO_MINE, ui.main_menu())


async def _orders_view(control: AsyncSession, links: list[TelegramCourierLink], page: int, *, shared: bool) -> tuple[str, dict]:
    """Olinmagan tayyor buyurtmalar — bitta xabar, sahifalab (har sahifada 5 ta): raqam, summa, tovar soni, manzil,
    filial; har biriga «Olaman» va «Batafsil» (to'liq karta)."""
    pairs = []
    for l in links:
        pairs.extend((l, o) for o in await _available_orders(control, l.tenant_id, l))
    if not pairs:
        return ui.NO_ORDERS, ui.kb([[("🔄 Yangilash", "pg:0")]])
    pairs.sort(key=lambda p: p[1].id)
    pages = (len(pairs) + ui.PAGE_SIZE - 1) // ui.PAGE_SIZE
    page = max(0, min(page, pages - 1))
    chunk = pairs[page * ui.PAGE_SIZE:(page + 1) * ui.PAGE_SIZE]
    lines = [f"🛒 <b>Tayyor buyurtmalar</b> · {len(pairs)} ta"]
    branches: dict[tuple[int, Optional[int]], Optional[str]] = {}
    for n, (_, o) in enumerate(chunk, start=page * ui.PAGE_SIZE + 1):
        cnt = (await control.execute(select(func.count(CustomerOrderItem.id)).where(
            CustomerOrderItem.order_id == o.id, CustomerOrderItem.pick_status != "MISSING"))).scalar() or 0
        key = (o.tenant_id, o.branch_id)
        if key not in branches:
            branches[key] = await _branch_name(*key)
        where = [f"🏬 {_esc(branches[key])}"] if branches[key] else []
        if shared:
            where.append(f"🏪 {_esc(await tenant_name(control, o.tenant_id))}")
        lines += ["", f"<b>{n}.</b> #{o.id} · <b>{_money(o.total_amount)} so'm</b> · {cnt} xil",
                  f"📍 {_esc(o.address) if o.address else 'manzil ko‘rsatilmagan'}"]
        if where:
            lines.append(" · ".join(where))
    return "\n".join(lines), ui.list_keyboard([o.id for _, o in chunk], page, pages)


async def _today_text(control: AsyncSession, links: list[TelegramCourierLink]) -> str:
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    done = confirmed = road = ready = photo_wait = 0
    amount = Decimal("0")
    for l in links:
        mine = (CustomerOrder.tenant_id == l.tenant_id, CustomerOrder.courier_user_id == l.user_id)
        n, s, c = (await control.execute(select(func.count(CustomerOrder.id), func.coalesce(func.sum(CustomerOrder.total_amount), 0),
                                                func.count(CustomerOrder.customer_confirmed_at)).where(*mine, CustomerOrder.delivered_at >= today))).one()
        done, amount, confirmed = done + int(n or 0), amount + Decimal(str(s or 0)), confirmed + int(c or 0)
        road += int((await control.execute(select(func.count(CustomerOrder.id)).where(*mine, CustomerOrder.status == "COURIER"))).scalar() or 0)
        ready += len(await _available_orders(control, l.tenant_id, l))
        photo_wait += len(await photos.pending_orders(control, l.tenant_id, l.user_id))
    total = sum(int(l.deliveries or 0) for l in links)
    return "\n".join([
        f"📊 <b>Bugungi hisobim</b> · {today.strftime('%d.%m.%Y')}", "",
        f"📦 Yetkazildi: <b>{done} ta</b>" + (f" · {_money(amount)} so'm" if done else ""),
        f"✅ Mijoz tasdiqladi: {confirmed} ta",
        f"🚚 Hozir yo'lda: {road} ta",
        f"🛒 Olinmagan tayyor: {ready} ta",
        *([f"📸 Fotohisobot kutilmoqda: <b>{photo_wait} ta</b> — «{ui.BTN_MY}» dan yuboring"] if photo_wait else []), "",
        f"🏆 Jami yetkazganlarim: <b>{total} ta</b>",
    ])


async def _profile_text(control: AsyncSession, links: list[TelegramCourierLink]) -> str:
    blocks = []
    for l in links:
        branch = await _branch_name(l.tenant_id, l.user_branch_id) if l.user_branch_id else None
        blocks.append("\n".join([
            f"👤 <b>{_esc(l.user_name)}</b>",
            f"🏪 {_esc(await tenant_name(control, l.tenant_id))}",
            f"🏬 Filial: {_esc(branch) if branch else (f'#{l.user_branch_id}' if l.user_branch_id else 'barcha filiallar')}",
            f"📅 Ulangan: {l.linked_at.strftime('%d.%m.%Y')}",
            f"🏆 Yetkazgan: {int(l.deliveries or 0)} ta",
        ]))
    return f"\n{ui.LINE}\n".join(blocks)


async def _edit(api: tg.TelegramApi, chat_id: int, message_id: int, text: str, markup: Optional[dict]) -> None:
    if not message_id:
        return
    try:
        await api.edit_message_text(chat_id, message_id, text, markup)
    except tg.TelegramError:            # «message is not modified» va eski xabar — e'tiborsiz
        pass


async def _set_markup(api: tg.TelegramApi, chat_id: int, message_id: int, markup: Optional[dict]) -> None:
    if not message_id:
        return
    try:
        await api.edit_reply_markup(chat_id, message_id, markup)
    except tg.TelegramError:
        pass


async def _on_callback(control: AsyncSession, api: tg.TelegramApi, bot: TelegramBot, cq: dict, *, shared: bool) -> None:
    """Tugma. Buyurtma tugmalari: o'z botida kompaniya — bot egasi; umumiy botda — `order.tenant_id` (markaziy jadval),
    bog'lanish (kompaniya, chat) dan. Ro'yxat sahifasi va chiqish — chat bo'yicha."""
    msg = cq.get("message") or {}
    chat_id = int((msg.get("chat") or {}).get("id") or (cq.get("from") or {}).get("id") or 0)
    message_id = int(msg.get("message_id") or 0)
    cq_id = cq.get("id", "")
    parts = (cq.get("data") or "").split(":")
    action, raw_id = parts[0], (parts[1] if len(parts) > 1 else "")
    if action in ("pg", "out", "noop"):
        await _chat_callback(control, api, bot, cq_id, chat_id, message_id, action, raw_id, shared=shared)
        return
    if shared:
        if not raw_id.isdigit():
            await api.answer_callback(cq_id)
            return
        order = await control.get(CustomerOrder, int(raw_id))
        if order is None:
            await api.answer_callback(cq_id, "Buyurtma topilmadi", True)
            return
        tid = order.tenant_id
        sb = await get_bot(control, tid)
        if not is_shared(sb) or sb.status != "RUNNING":
            await api.answer_callback(cq_id, "Bu kompaniya umumiy botdan foydalanmaydi", True)
            return
        link = await link_by_chat(control, tid, chat_id)
        if link is None:
            await api.answer_callback(cq_id, "Siz bu kompaniyaga ulanmagansiz — admin paneldan kod oling", True)
            return
        link.last_seen_at = datetime.now()
    else:
        tid = bot.tenant_id
        link = await link_by_chat(control, tid, chat_id)
        if link is None:
            await api.answer_callback(cq_id, "Siz ulanmagansiz — admin paneldan kod oling", True)
            return
        link.last_seen_at = datetime.now()
        if not raw_id.isdigit():
            await api.answer_callback(cq_id)
            return
    ok, text = await _order_action(control, api, bot, tid, link, int(raw_id), action, chat_id, message_id,
                                   parts[2] if len(parts) > 2 else "", shared=shared)
    await api.answer_callback(cq_id, text, not ok)


async def _order_action(control: AsyncSession, api: tg.TelegramApi, bot: TelegramBot, tid: int, link: TelegramCourierLink, order_id: int,
                        action: str, chat_id: int, message_id: int, extra: str, *, shared: bool) -> tuple[bool, Optional[str]]:
    if action == "take":
        return await take_order(control, api, tid, link, order_id)
    if action == "done":
        return await deliver_order(control, api, tid, link, order_id)
    if action == "drop":
        return await drop_order(control, api, tid, link, order_id)
    if action == "lt":                  # ro'yxatdan olish: karta yuboriladi (taklif xabari bo'lmasa), ro'yxat yangilanadi
        ok, text = await take_order(control, api, tid, link, order_id)
        if ok:
            has_card = (await control.execute(select(TelegramOrderMessage.id).where(
                TelegramOrderMessage.tenant_id == tid, TelegramOrderMessage.order_id == order_id,
                TelegramOrderMessage.chat_id == chat_id, TelegramOrderMessage.kind == "MINE").limit(1))).scalar_one_or_none()
            if has_card is None:
                await _send_card(control, api, chat_id, tid, await control.get(CustomerOrder, order_id), mine=True)
        links = await _chat_links(control, bot, chat_id, shared)
        body, markup = await _orders_view(control, links, int(extra) if extra.isdigit() else 0, shared=shared)
        await _edit(api, chat_id, message_id, body, markup)
        return ok, text
    order = await control.get(CustomerOrder, order_id)
    if order is None or order.tenant_id != tid:
        return False, "Buyurtma topilmadi"
    if action in ("ph", "phd"):         # fotohisobot: «📸 shu buyurtma uchun rasm yuboraman» / «✅ Tugatdim»
        if order.courier_user_id != link.user_id:
            return False, "Bu buyurtma sizda emas"
        if order.status != "DELIVERED":
            return False, "Fotohisobot buyurtma yetkazilgandan keyin yuboriladi"
        if action == "ph":
            link.photo_order_id, link.photo_order_at = order.id, datetime.now()
            try:
                await api.send_message(chat_id, ui.photo_prompt(order.id, required=await photos.mode_of(control, tid) == "REQUIRED"))
            except tg.TelegramError:
                pass
            return True, f"📸 #{order.id} — rasm yuboring"
        if not int(order.photo_count or 0):
            return False, "Hali rasm yuborilmadi — rasmni shu chatga jo'nating"
        if link.photo_order_id == order.id:
            link.photo_order_id = link.photo_order_at = None
        await _set_markup(api, chat_id, message_id, None)
        return True, f"✅ #{order.id} fotohisoboti yopildi ({int(order.photo_count or 0)} ta rasm)"
    is_mine = order.courier_user_id == link.user_id and order.status == "COURIER"
    if action in ("cdone", "cdrop"):    # tasdiqlash so'rovi: shu xabar tugmalari «Ha / Yo'q» ga almashadi
        if order.courier_user_id != link.user_id:
            return False, "Bu buyurtma sizda emas"
        if order.status != "COURIER":
            return False, ui.status_text(order.status)
        await _set_markup(api, chat_id, message_id, ui.confirm_keyboard(action[1:], order_id))
        return True, "Yetkazganingizni tasdiqlang" if action == "cdone" else "Qaytarishni tasdiqlang"
    if action == "back":
        if is_mine:
            await _set_markup(api, chat_id, message_id, mine_keyboard(order))
        return True, None
    if action == "card":
        if is_mine:
            await _send_card(control, api, chat_id, tid, order, mine=True)
            return True, None
        if order.status in OFFER_STATUSES and not order.courier_user_id and not order.courier_id and _eligible_links([link], order):
            await _send_card(control, api, chat_id, tid, order, mine=False)
            return True, None
        return False, f"Buyurtmani {order.courier_name or 'boshqa kuryer'} olgan" if order.courier_user_id or order.courier_id else ui.status_text(order.status)
    return False, "Noma'lum amal"


async def _chat_callback(control: AsyncSession, api: tg.TelegramApi, bot: TelegramBot, cq_id: str, chat_id: int, message_id: int,
                         action: str, arg: str, *, shared: bool) -> None:
    links = await _chat_links(control, bot, chat_id, shared)
    if not links:
        await api.answer_callback(cq_id, "Siz ulanmagansiz — admin paneldan kod oling", True)
        return
    now = datetime.now()
    for l in links:
        l.last_seen_at = now
    if action == "pg":
        body, markup = await _orders_view(control, links, int(arg) if arg.isdigit() else 0, shared=shared)
        await _edit(api, chat_id, message_id, body, markup)
        await api.answer_callback(cq_id, "🔄 Yangilandi")
    elif action == "out" and arg == "ask":
        await _set_markup(api, chat_id, message_id, ui.logout_keyboard(confirm=True))
        await api.answer_callback(cq_id, "Botdan chiqishni tasdiqlang")
    elif action == "out" and arg == "yes":
        for l in links:
            await unlink(control, l)
        await _set_markup(api, chat_id, message_id, None)
        await api.send_message(chat_id, ui.LOGGED_OUT, ui.REMOVE_MENU)
        await api.answer_callback(cq_id, "Chiqdingiz")
    elif action == "out":
        await _set_markup(api, chat_id, message_id, ui.logout_keyboard())
        await api.answer_callback(cq_id)
    else:
        await api.answer_callback(cq_id)


async def unlinked_markup(control: AsyncSession, link: TelegramCourierLink) -> Optional[dict]:
    """Admin uzgan kuryerga xabar tugmasi: shu botda boshqa ulanishi qolmagan bo'lsa pastki menyu olib tashlanadi."""
    if is_shared(await get_bot(control, link.tenant_id)) and await _shared_links(control, link.chat_id):
        return None
    return ui.REMOVE_MENU


# ---------- umumiy bot: chat → kompaniya(lar) ----------
async def _shared_links(control: AsyncSession, chat_id: int) -> list[TelegramCourierLink]:
    """Shu chatning umumiy botni yoqgan kompaniyalardagi faol bog'lanishlari (o'z boti bor kompaniyalar kirmaydi)."""
    q = (select(TelegramCourierLink).join(TelegramBot, TelegramBot.tenant_id == TelegramCourierLink.tenant_id)
         .where(TelegramCourierLink.chat_id == chat_id, TelegramCourierLink.status == "ACTIVE",
                TelegramBot.kind == "SHARED", TelegramBot.status == "RUNNING").order_by(TelegramCourierLink.id))
    return list((await control.execute(q)).scalars().all())


async def _shared_pair(control: AsyncSession, chat: dict, code: str) -> tuple[Optional[TelegramCourierLink], str]:
    """Kod → kompaniya → bog'lanish. Kompaniya umumiy botni yoqmagan bo'lsa — rad (o'z botida kirishi kerak)."""
    row = await find_code(control, code)
    if row is None:
        return None, ui.BAD_CODE
    sb = await get_bot(control, row.tenant_id)
    if not is_shared(sb) or sb.status != "RUNNING":
        return None, f"❌ «{_esc(await tenant_name(control, row.tenant_id))}» umumiy botdan foydalanmaydi — kompaniyaning o'z botiga kiring."
    link = await pair(control, row.tenant_id, chat, code)
    if link is None:
        return None, ui.BAD_CODE
    return link, f"✅ Ulandi: <b>{_esc(link.user_name)}</b> — 🏪 {_esc(await tenant_name(control, row.tenant_id))}\n\n{HELP}"


# ---------- admin ko'rinishi ----------
async def shared_companies(control: AsyncSession) -> list[dict]:
    """SUPERADMIN sahifasi: umumiy botni tanlagan kompaniyalar (yoqilgan/o'chirilgan), kuryerlar soni, oxirgi hodisa."""
    bots = (await control.execute(select(TelegramBot).where(TelegramBot.kind == "SHARED").order_by(TelegramBot.tenant_id))).scalars().all()
    if not bots:
        return []
    tids = [b.tenant_id for b in bots]
    names = dict((await control.execute(select(tenancy.Tenant.id, tenancy.Tenant.name).where(tenancy.Tenant.id.in_(tids)))).all())
    counts = dict((await control.execute(select(TelegramCourierLink.tenant_id, func.count(TelegramCourierLink.id))
                                         .where(TelegramCourierLink.tenant_id.in_(tids), TelegramCourierLink.status == "ACTIVE")
                                         .group_by(TelegramCourierLink.tenant_id))).all())
    return [{"tenant_id": b.tenant_id, "name": names.get(b.tenant_id) or f"#{b.tenant_id}", "status": b.status,
             "links": int(counts.get(b.tenant_id, 0)), "last_event_at": b.last_event_at, "last_error": b.last_error, "started_at": b.started_at}
            for b in bots]


async def set_photo_mode(control: AsyncSession, bot: TelegramBot, mode: str) -> str:
    """Kompaniyaning fotohisobot rejimi (OFF | ON | REQUIRED). Chaqiruvchi commit qiladi."""
    mode = (mode or "").strip().upper()
    if mode not in photos.MODE_LABELS:
        raise tg.TelegramError("Fotohisobot rejimi noto'g'ri")
    bot.photo_report = mode
    return mode


async def stats(control: AsyncSession, tid: int) -> dict:
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    n_links = (await control.execute(select(func.count(TelegramCourierLink.id)).where(TelegramCourierLink.tenant_id == tid, TelegramCourierLink.status == "ACTIVE"))).scalar() or 0
    n_ready = (await control.execute(select(func.count(CustomerOrder.id)).where(CustomerOrder.tenant_id == tid, CustomerOrder.status == "READY", CustomerOrder.courier_user_id.is_(None)))).scalar() or 0
    n_road = (await control.execute(select(func.count(CustomerOrder.id)).where(CustomerOrder.tenant_id == tid, CustomerOrder.status == "COURIER", CustomerOrder.courier_user_id.is_not(None)))).scalar() or 0
    n_today = (await control.execute(select(func.count(CustomerOrder.id)).where(CustomerOrder.tenant_id == tid, CustomerOrder.delivered_at >= today))).scalar() or 0
    n_photo = (await control.execute(select(func.count(CustomerOrder.id)).where(
        CustomerOrder.tenant_id == tid, CustomerOrder.photo_report == "PENDING",
        CustomerOrder.delivered_at >= datetime.now() - photos.PENDING_WINDOW))).scalar() or 0
    return {"links": int(n_links), "ready": int(n_ready), "on_road": int(n_road), "delivered_today": int(n_today),
            "photo_pending": int(n_photo)}
