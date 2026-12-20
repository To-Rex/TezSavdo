"""Telegram mijoz boti — yangilanishlarni qayta ishlash (webhook yoki polling).

Kirish: `/start` → (kompaniya logotipi banneri) salomlashish va «📱 Raqamni ulashish» tugmasi → mijoz kontaktini
yuboradi. Kontakt **shu yozayotgan akkauntniki** bo'lsagina qabul qilinadi (`contact.user_id == from.id`) — Telegram
bunday kontaktda akkauntning tasdiqlangan raqamini beradi, OTP shart emas. Keyin `register.join` mijozni topadi yoki
ochadi (1C ga ham), chat kompaniya mijoziga bog'lanadi (`customer_bot_links`).

Bot — bitta kompaniyaniki (har kompaniya o'z botini ulaydi; mijozlar uchun umumiy bot yo'q): kompaniya — bot egasi
(`bot.tenant_id`). Havoladagi `?start=b<FILIAL>` (do'kondagi QR) mijozning sukut do'konini tanlaydi.

Do'konda tasdiqlash (`apps/customer/signup_confirm.py`) yoqilgan bo'lsa HAR YANGI ULANISH (yangi odam ham, ro'yxatdagi
mijoz ham, botdan chiqib qayta ulanish ham — `_connection`) raqam ulashgach darhol o'tmaydi — chat `WAITING` holatiga
o'tadi: bot QR kod beradi («kassirga ko'rsating»), pastki menyu faqat «QR», «Tekshirish», «Do'konlar». Kassa QR ni
skanerlagach `notify.signup_confirmed` chatni faollashtiradi; odam o'zi «Tekshirish» ni bossa yoki biror narsa yozsa
`_on_waiting` qayta tekshiradi (so'rov kassada tasdiqlangan yoki qoida o'chirilgan bo'lsa kiradi).
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer.control_models import CustomerOrder
from apps.customer.mobile_service import normalize_phone
from apps.customer_bot import register, service, ui, views
from apps.customer_bot.control_models import CustomerBot, CustomerBotLink
from apps.telegram_courier import api as tg
from config import tenancy

esc = ui.esc

#: Chat holati: raqam ulashildi, lekin ism yaroqsiz — ism so'ralmoqda (mijoz ham, hisob ham hali yaratilmagan).
#: `register` statuslaridan (EXISTING / LINKED / CREATED / WAITING …) ALOHIDA — bu chat holati, ulanish turi emas.
ASKNAME = "ASKNAME"


@dataclass
class Ctx:
    control: AsyncSession
    api: tg.TelegramApi
    bot: CustomerBot          # kompaniyaning boti (sozlamalar ham shu qatorda)
    chat_id: int
    who: dict

    @property
    def tid(self) -> int:
        return self.bot.tenant_id

    def url(self, page: str = "") -> Optional[str]:
        return ui.app_url(self.bot.app_base, self.bot.tenant_id, self.bot.tenant_id, page)


async def handle_update(tid: int, upd: dict) -> None:
    """Bitta yangilanish. Xato bot holatiga yoziladi, so'rov yiqilmaydi."""
    async with tenancy.control_session() as control:
        row = await service.get_bot(control, tid)
        if not service.usable(row):
            return
        api = service.api_of(row)
        try:
            if "callback_query" in upd:
                cq = upd["callback_query"]
                chat_id = int(((cq.get("message") or {}).get("chat") or {}).get("id") or (cq.get("from") or {}).get("id") or 0)
                if chat_id:
                    await _on_callback(Ctx(control, api, row, chat_id, cq.get("from") or {}), cq)
            elif "message" in upd:
                msg = upd["message"]
                chat = msg.get("chat") or {}
                if chat.get("id") and chat.get("type") in (None, "private"):
                    await _on_message(Ctx(control, api, row, int(chat["id"]), msg.get("from") or {}), msg)
            row.last_event_at = datetime.now()
            await control.commit()
        except tg.TelegramError as e:      # bajarilgan ish (bog'lanish va h.k.) saqlanadi, xato bot holatiga yoziladi
            row.last_error = e.description[:500]
            await control.commit()
        except Exception as e:  # noqa: BLE001
            await control.rollback()
            print(f"[!] customer bot update (tenant {tid}): {type(e).__name__}: {e}")
            return
        await service.ensure_profile(control, row, api)


# ---------- chat ↔ mijoz ----------
async def link_of(ctx: Ctx) -> Optional[CustomerBotLink]:
    """Chatning shu kompaniyadagi bog'lanishi (har qanday holatda) — (kompaniya, chat) bo'yicha bitta qator."""
    return (await ctx.control.execute(select(CustomerBotLink).where(
        CustomerBotLink.tenant_id == ctx.tid, CustomerBotLink.chat_id == ctx.chat_id))).scalar_one_or_none()


async def current_link(ctx: Ctx) -> Optional[CustomerBotLink]:
    """Ulangan mijoz (ACTIVE; botni bloklab qayta ochgan bo'lsa — yana ACTIVE). Ulanmagan — None."""
    link = await link_of(ctx)
    if link is None or link.status not in ("ACTIVE", "BLOCKED"):
        return None
    if link.status == "BLOCKED":          # mijoz botni qayta ochdi — xabarlar yana boradi
        link.status = "ACTIVE"
    link.last_seen_at = datetime.now()
    return link


async def waiting_link(ctx: Ctx) -> Optional[CustomerBotLink]:
    """Raqamini ulashgan, lekin do'konda hali tasdiqlanmagan chat (`WAITING`). Boshqa holat — None."""
    link = await link_of(ctx)
    if link is None or link.status != "WAITING" or not link.account_id or not link.phone:
        return None
    link.last_seen_at = datetime.now()
    return link


async def name_link(ctx: Ctx) -> Optional[CustomerBotLink]:
    """Raqamini ulashgan, lekin ISMI yaroqsiz (`ASKNAME`): ism so'ralmoqda.

    Telefon `link.phone` da turadi, `account_id` hali yo'q — hech narsa yaratilmagan. Boshqa holat — None.
    """
    link = await link_of(ctx)
    if link is None or link.status != ASKNAME or not link.phone:
        return None
    link.last_seen_at = datetime.now()
    return link


def _tg_name(who: dict) -> Optional[str]:
    return " ".join(p for p in (who.get("first_name"), who.get("last_name")) if p).strip()[:150] or None


async def _pending_link(ctx: Ctx, branch_id: Optional[int]) -> CustomerBotLink:
    link = await link_of(ctx)
    if link is None:
        link = CustomerBotLink(tenant_id=ctx.tid, chat_id=ctx.chat_id)
        ctx.control.add(link)
    # `ASKNAME` (ism kutilmoqda) — `/start` yoki boshqa xabar uni PENDING ga qaytarmasin: raqam saqlangan
    if link.status not in ("ACTIVE", "WAITING", ASKNAME):
        link.status = "PENDING"
    link.tg_user_id = ctx.who.get("id") or link.tg_user_id
    link.tg_username, link.tg_name = ctx.who.get("username"), _tg_name(ctx.who)
    if branch_id:
        link.branch_id = branch_id
    link.last_seen_at = datetime.now()
    await ctx.control.flush()
    return link


def parse_start(arg: str) -> Optional[int]:
    """`/start` parametri → filial: `b3` → 3. Eski umumiy bot havolasidagi `c17-b3` ham tushuniladi (kompaniya qismi
    e'tiborsiz — kompaniya bot egasi). Boshqa narsa — None."""
    branch = None
    for part in re.split(r"[-_ ]+", (arg or "").strip().lower()):
        m = re.fullmatch(r"b(\d{1,9})", part)
        if m:
            branch = int(m.group(1))
    return branch


_prompted: dict[tuple[int, int], float] = {}
PROMPT_EVERY = 90.0      # soniya: ilova qayta-qayta ochilsa chat xabarga to'lib ketmasin


async def prompt_contact(control: AsyncSession, bot: CustomerBot, user: dict) -> bool:
    """Do'kon ilovasi ochildi, lekin bu odam hali raqamini ulashmagan (`routes.session` → NOT_LINKED): chat «raqam
    kutilmoqda» qilib qo'yiladi va chatga «📱 Raqamni ulashish» tugmasi yuboriladi — ilovadan botga qaytgan odam
    tugmani darhol ko'radi. Xatosi yutiladi."""
    import time

    chat_id = int(user.get("id") or 0)
    if not chat_id:
        return False
    ctx = Ctx(control, service.api_of(bot), bot, chat_id, user)
    await _pending_link(ctx, None)
    key, now = (bot.tenant_id, chat_id), time.monotonic()
    if now - _prompted.get(key, -PROMPT_EVERY) >= PROMPT_EVERY:
        _prompted[key] = now
        try:
            await ctx.api.send_message(chat_id, ui.ASK_CONTACT_APP, ui.contact_menu())
        except tg.TelegramError:
            pass
    return True


# ---------- xabarlar ----------
async def _on_message(ctx: Ctx, msg: dict) -> None:
    if msg.get("contact"):
        await _on_contact(ctx, msg["contact"])
        return
    text = (msg.get("text") or "").strip()
    cmd, _, arg = text.partition(" ")
    if cmd.lower().split("@", 1)[0] == "/start":
        await _on_start(ctx, arg)
        return
    link = await current_link(ctx)
    if link is None:
        asking = await name_link(ctx)
        if asking is not None:
            await _on_askname(ctx, asking, text)
            return
        waiting = await waiting_link(ctx)
        if waiting is not None:
            await _on_waiting(ctx, waiting, ui.wait_action(text))
            return
        await _pending_link(ctx, None)
        await ctx.api.send_message(ctx.chat_id, ui.ASK_CONTACT, ui.contact_menu())
        return
    action = ui.action_of(text)
    if action == "logout":
        await ctx.api.send_message(ctx.chat_id, "Botdan chiqasizmi? Buyurtma va hisob xabarlari kelmay qoladi.", ui.logout_keyboard(confirm=True))
        return
    await _show(ctx, link, action or "help")


async def _show(ctx: Ctx, link: CustomerBotLink, action: str) -> None:
    """Pastki menyu bo'limi."""
    tid = ctx.tid
    company = await service.tenant_name(ctx.control, tid)
    url = ctx.url()
    if action == "shop":
        if url:
            kb_extra = [[("📂 Kategoriyalar", "cats:0")]]
            await ctx.api.send_message(ctx.chat_id, f"🛍 <b>{esc(company)}</b> — katalog, savat va buyurtma.",
                                       ui.shop_keyboard(url, extra=kb_extra))
        else:
            await ctx.api.send_message(ctx.chat_id, ui.SHOP_ONLY_HTTPS, ui.main_menu())
    elif action == "categories":
        body, markup = await views.categories_view(tid, company, ctx.url, 0)
        await ctx.api.send_message(ctx.chat_id, body, markup)
    elif action == "orders":
        body, markup = await views.orders_view(ctx.control, tid, link, 0, ctx.url)
        await ctx.api.send_message(ctx.chat_id, body, markup)
    elif action == "balance":
        await ctx.api.send_message(ctx.chat_id, await views.balance_text(tid, link, company),
                                   ui.shop_keyboard(ctx.url("account")) or ui.main_menu())
    elif action == "cashback":
        body, markup = await views.cashback_view(tid, link, company)
        await ctx.api.send_message(ctx.chat_id, body, markup or ui.main_menu())
    elif action == "qr":
        await send_qr(ctx, link)
    elif action == "stores":
        body, markup = await views.stores_view(ctx.control, tid, link, company)
        await ctx.api.send_message(ctx.chat_id, body, markup or ui.main_menu())
    elif action == "profile":
        await ctx.api.send_message(ctx.chat_id, await views.profile_text(ctx.control, [link], {tid: company}),
                                   ui.kb([[("🚪 Botdan chiqish", "out:ask")]]))
    else:
        await ctx.api.send_message(ctx.chat_id, ui.HELP, ui.main_menu())


async def send_qr(ctx: Ctx, link: CustomerBotLink, *, waiting: bool = False) -> None:
    """Kassa skanerlaydigan QR (mobil ilova bilan bir xil imzolangan payload, 60 soniya). `waiting` — odam hali
    mijoz emas: kassa shu QR ni skanerlasa ro'yxatdan o'tishi tasdiqlanadi (QR ning o'zi bir xil)."""
    import qrcode

    from apps.customer.mobile_routes import QR_TTL_SECONDS, _qr_signer

    payload = _qr_signer.dumps({"a": link.account_id})
    buf = io.BytesIO()
    qrcode.make(payload, box_size=10, border=3).save(buf, format="PNG")
    if waiting:
        caption, markup = ui.wait_qr_caption(QR_TTL_SECONDS), ui.wait_qr_keyboard()
    else:
        caption = (f"🔲 <b>Kassirga ko'rsating</b> — xarid va keshbek hisobingizga yoziladi.\n"
                   f"⏱ {QR_TTL_SECONDS} soniya amal qiladi; eskirsa «🔄 Yangi QR» ni bosing.")
        markup = ui.kb([[("🔄 Yangi QR", "qr")]])
    await ctx.api.send_photo(ctx.chat_id, buf.getvalue(), caption, markup, filename="qr.png", mime="image/png")


async def _welcome_banner(ctx: Ctx, company: str) -> None:
    """Kompaniya logotipidan banner (bezak) — xatosi yutiladi."""
    try:
        from apps.company.logo import get_logo
        async with tenancy.control_session() as c:
            logo = await get_logo(c, ctx.tid)
            content, key = (logo.content, logo.sha256) if logo is not None else (None, "")
        img = ui.welcome_banner(content, key=f"shop:{key}") if content else None
        if img:
            await ctx.api.send_photo(ctx.chat_id, img, ui.welcome_caption(company))
    except Exception as e:  # noqa: BLE001
        print(f"[!] customer bot banner (tenant {ctx.tid}): {e}")


async def _greet_linked(ctx: Ctx, link: CustomerBotLink) -> None:
    company = await service.tenant_name(ctx.control, ctx.tid)
    from apps.customer.control_models import CustomerAccount
    acc = await ctx.control.get(CustomerAccount, link.account_id) if link.account_id else None
    await ctx.api.send_message(ctx.chat_id, ui.welcome_back((acc.name if acc else None) or ctx.who.get("first_name") or "Mijoz", company), ui.main_menu())
    url = ctx.url()
    if url:
        await ctx.api.send_message(ctx.chat_id, "Katalog, savat va buyurtmalar — do'kon ilovasida 👇", ui.shop_keyboard(url))


async def _on_start(ctx: Ctx, arg: str) -> None:
    branch = parse_start(arg)
    link = await link_of(ctx)
    if link is not None and link.status in ("ACTIVE", "BLOCKED"):
        link.status, link.last_seen_at = "ACTIVE", datetime.now()
        if branch:
            await views.set_store(ctx.control, ctx.tid, link, branch)
        await _greet_linked(ctx, link)
        return
    waiting = await waiting_link(ctx)
    if waiting is not None:              # tasdiq kutyapti: raqam qayta so'ralmaydi — holat tekshiriladi
        if branch:
            waiting.branch_id = branch
        await _on_waiting(ctx, waiting, "start")
        return
    asking = await name_link(ctx)
    if asking is not None:               # ism kutilmoqda: raqam saqlangan — qayta so'ralmaydi, ism eslatiladi
        if branch:
            asking.branch_id = branch
        await ctx.api.send_message(ctx.chat_id, ui.ASK_NAME, ui.name_menu())
        return
    await _pending_link(ctx, branch)
    company = await service.tenant_name(ctx.control, ctx.tid)
    await _welcome_banner(ctx, company)
    await ctx.api.send_message(ctx.chat_id, ui.welcome_new(company, ctx.bot.welcome_text), ui.contact_menu())


async def _on_contact(ctx: Ctx, contact: dict) -> None:
    if not contact.get("user_id") or int(contact["user_id"]) != int(ctx.who.get("id") or 0):
        await ctx.api.send_message(ctx.chat_id, ui.NOT_OWN_CONTACT, ui.contact_menu())
        return
    tid, row = ctx.tid, ctx.bot
    existing = await link_of(ctx)
    branch = existing.branch_id if existing is not None else None
    name = register.clean_name(contact.get("first_name") or ctx.who.get("first_name"), contact.get("last_name") or ctx.who.get("last_name"))
    raw = str(contact.get("phone_number") or "")
    joined = await register.join(tid, raw, name=name, signup=bool(row.signup), signup_1c=bool(row.signup_1c),
                                 branch_id=branch, connection=_connection(existing, raw))
    if joined.ask_name:
        # Ism yaroqsiz (faqat raqam / emoji / salomlashish) — raqam saqlanadi, ism so'raladi, keyin `join` davom etadi.
        # Hech narsa hali yaratilmagan: mijoz ham, hisob ham, 1C yozuvi ham.
        await _set_askname(ctx, joined.phone or raw, branch)
        return
    if joined.waiting:
        await _set_waiting(ctx, joined)
        return
    if not joined.ok:
        if joined.error:
            row.last_error = f"Ro'yxatdan o'tkazish: {joined.error}"[:500]
        reply = {"BAD_PHONE": ui.BAD_PHONE, "NOT_FOUND": ui.NOT_FOUND, "BLOCKED": ui.BLOCKED}.get(joined.status, ui.FAILED)
        await ctx.api.send_message(ctx.chat_id, reply, ui.contact_menu() if joined.status in ("NOT_FOUND", "FAILED") else ui.REMOVE_MENU)
        return
    await _activate(ctx, joined, name)


# ---------- ism so'rash ----------
async def _set_askname(ctx: Ctx, raw_phone: str, branch: Optional[int],
                       account_id: Optional[int] = None) -> CustomerBotLink:
    """Raqam qabul qilindi, lekin ism yaroqsiz: chat `ASKNAME` — raqam `link.phone` da saqlanadi, hech narsa
    yaratilmaydi. Ism yozilgach `_on_askname` `join` ni davom ettiradi.

    `account_id` — kutish (`WAITING`) holatidan kelinayotgan bo'lsa, markaziy hisob YO'QOLMASIN: uni `register.join`
    allaqachon yaratgan (`signup_confirm.open_request`), kassa QR o'sha hisobga imzolangan.
    """
    link = await link_of(ctx)
    if link is None:
        link = CustomerBotLink(tenant_id=ctx.tid, chat_id=ctx.chat_id)
        ctx.control.add(link)
    link.tg_user_id, link.tg_username, link.tg_name = ctx.who.get("id"), ctx.who.get("username"), _tg_name(ctx.who) or link.tg_name
    link.phone, link.account_id, link.customer_id = raw_phone, account_id, None
    link.status, link.last_seen_at, link.unlinked_at, link.via = ASKNAME, datetime.now(), None, None
    if branch:
        link.branch_id = branch
    await ctx.control.flush()
    await ctx.api.send_message(ctx.chat_id, ui.ASK_NAME, ui.name_menu())
    return link


async def _on_askname(ctx: Ctx, link: CustomerBotLink, text: str) -> None:
    """`ASKNAME` holatidagi chat yozgan matn — ism sifatida tekshiriladi. Yaroqli bo'lsa `join` davom etadi
    (`ask_name=False`); yaroqsiz bo'lsa sabab bilan qayta so'raladi."""
    problem = register.name_problem(text)
    if problem:
        await ctx.api.send_message(ctx.chat_id, ui.ASK_NAME_AGAIN, ui.name_menu())
        return
    tid, row = ctx.tid, ctx.bot
    name = register.tidy_name(text)
    # Hisob allaqachon bor (kutish holatidan kelinayotgan bo'lsa — kassa QR unga imzolangan) — tasdiq QAYTA
    # so'ralmaydi; aks holda odatiy ulanish turi (`NEW` / `KEPT`)
    connection = register.PENDING if link.account_id else _connection(link, link.phone or "")
    joined = await register.join(tid, link.phone or "", name=name, signup=bool(row.signup),
                                 signup_1c=bool(row.signup_1c), branch_id=link.branch_id,
                                 connection=connection, ask_name=False)
    if joined.waiting:
        await _set_waiting(ctx, joined)
        return
    if not joined.ok:
        if joined.error:
            row.last_error = f"Ro'yxatdan o'tkazish: {joined.error}"[:500]
        reply = {"BAD_PHONE": ui.BAD_PHONE, "NOT_FOUND": ui.NOT_FOUND, "BLOCKED": ui.BLOCKED}.get(joined.status, ui.FAILED)
        await ctx.api.send_message(ctx.chat_id, reply, ui.contact_menu() if joined.status in ("NOT_FOUND", "FAILED") else ui.REMOVE_MENU)
        return
    await _activate(ctx, joined, name)


def _connection(link: Optional[CustomerBotLink], raw_phone: str) -> str:
    """Raqam ulashildi — bu chat uchun qanday ulanish: shu raqam bilan faol chat — o'rnatilgan (`KEPT`), shu raqam
    bilan tasdiq kutayotgan chat — o'sha kutish (`PENDING`), qolgani — yangi ulanish (`NEW`: birinchi marta, botdan
    chiqqandan / admin uzgandan keyin, boshqa raqam) — do'konda tasdiqlash yoqilgan bo'lsa qayta tasdiqlanadi."""
    if link is None or not link.phone:
        return register.NEW
    try:
        same = normalize_phone(raw_phone) == link.phone
    except Exception:  # noqa: BLE001
        same = False
    if same and link.status == "ACTIVE":
        return register.KEPT
    if same and link.status == "WAITING":
        return register.PENDING
    return register.NEW


async def _activate(ctx: Ctx, joined: register.Joined, name: str) -> CustomerBotLink:
    """Chatni kompaniya mijoziga bog'laydi va xush kelibsiz xabarlarini yuboradi. Chat do'konda tasdiq kutayotgan
    bo'lsa (`WAITING`) — «tasdiqlandi» matni, `via = CONFIRMED`."""
    tid = ctx.tid
    link = await link_of(ctx)
    if link is None:
        link = CustomerBotLink(tenant_id=tid, chat_id=ctx.chat_id)
        ctx.control.add(link)
    now = datetime.now()
    confirmed = (link.status == "WAITING" or joined.was_waiting) and joined.status != "CREATED"
    first_time = link.status != "ACTIVE" or link.account_id != joined.account_id
    link.tg_user_id, link.tg_username, link.tg_name = ctx.who.get("id"), ctx.who.get("username"), _tg_name(ctx.who)
    link.account_id, link.customer_id, link.phone = joined.account_id, joined.customer_id, joined.phone
    link.status, link.last_seen_at, link.unlinked_at = "ACTIVE", now, None
    if first_time:
        link.linked_at, link.via = now, ("CONFIRMED" if confirmed else joined.status)
    await ctx.control.flush()
    # Bitta hisob — bitta chat (raqam yangi Telegram akkauntiga o'tgan bo'lsa eski chatga xabar bormasin)
    for old in (await ctx.control.execute(select(CustomerBotLink).where(
            CustomerBotLink.tenant_id == tid, CustomerBotLink.account_id == joined.account_id,
            CustomerBotLink.chat_id != ctx.chat_id, CustomerBotLink.status.in_(("ACTIVE", "BLOCKED", "WAITING"))))).scalars().all():
        old.status, old.unlinked_at = "UNLINKED", now
    company = await service.tenant_name(ctx.control, tid)
    text = (ui.confirmed(joined.customer_name or name, company) if confirmed
            else ui.joined(joined.customer_name or name, company, joined.status == "CREATED"))
    await ctx.api.send_message(ctx.chat_id, text, ui.main_menu())
    url = ctx.url()
    if url:
        await ctx.api.send_message(ctx.chat_id, "🛍 Do'kon ilovasi — katalog, savat, buyurtmalar va hisobingiz:", ui.shop_keyboard(url))
    return link


# ---------- do'konda tasdiq kutish ----------
async def _set_waiting(ctx: Ctx, joined: register.Joined) -> CustomerBotLink:
    """Yangi odam raqamini ulashdi, kompaniya do'konda tasdiqlashni talab qiladi: chat `WAITING` — mijoz hali yo'q
    (`customer_id` bo'sh), `account_id` — QR imzolanadigan markaziy hisob. Yo'riqnoma va QR yuboriladi."""
    link = await link_of(ctx)
    if link is None:
        link = CustomerBotLink(tenant_id=ctx.tid, chat_id=ctx.chat_id)
        ctx.control.add(link)
    link.tg_user_id, link.tg_username, link.tg_name = ctx.who.get("id"), ctx.who.get("username"), _tg_name(ctx.who) or link.tg_name
    link.account_id, link.customer_id, link.phone = joined.account_id, None, joined.phone
    link.status, link.last_seen_at, link.unlinked_at, link.via = "WAITING", datetime.now(), None, None
    await ctx.control.flush()
    await _show_waiting(ctx, link, with_qr=True)
    return link


async def _show_waiting(ctx: Ctx, link: CustomerBotLink, *, with_qr: bool = False) -> None:
    company = await service.tenant_name(ctx.control, ctx.tid)
    await ctx.api.send_message(ctx.chat_id, ui.confirm_wait(company, await views.branch_name(ctx.tid, link.branch_id)), ui.wait_menu())
    if with_qr:
        await send_qr(ctx, link, waiting=True)


async def recheck_waiting(ctx: Ctx, link: CustomerBotLink) -> register.Joined:
    """Tasdiq kutayotgan chat uchun holatni qayta tekshiradi (raqam ulashilganda tasdiqlangan — `link.phone`): mijoz
    endi bor bo'lsa (kassa skanerladi, kassir telefon bilan qo'shdi, 1C dan keldi) yoki qoida o'chirilgan bo'lsa chat
    faollashadi va xush kelibsiz xabari ketadi. Qaytadi: `register.Joined` (chaqiruvchi `ok` / `waiting` / `ask_name`
    ga qaraydi)."""
    from apps.customer.control_models import CustomerAccount
    account = await ctx.control.get(CustomerAccount, link.account_id) if link.account_id else None
    # Ism — raqam ulashilganda yozilgani (hisobda); kassa ham mijozni shu ism bilan ochadi
    name = (account.name if account is not None else None) or register.clean_name(ctx.who.get("first_name") or link.tg_name,
                                                                                   ctx.who.get("last_name"))
    joined = await register.join(ctx.tid, link.phone or "", name=name, signup=bool(ctx.bot.signup),
                                 signup_1c=bool(ctx.bot.signup_1c), branch_id=link.branch_id, connection=register.PENDING)
    if joined.ok:
        await _activate(ctx, joined, name)
    elif joined.ask_name:
        # Hisobdagi ism yaroqsiz (faqat raqam / emoji): odam hali mijoz bo'lmagan — ism so'raladi, raqam saqlanadi.
        # `WAITING` (tasdiq) holati yo'qolmaydi: yaroqli ismdan keyin `join` uni yana `WAITING` ga qo'yadi.
        await _set_askname(ctx, link.phone or "", link.branch_id)
    elif joined.waiting and joined.account_id and joined.account_id != link.account_id:
        link.account_id = joined.account_id      # hisob almashgan (eski hisob o'chirilgan) — QR yangi hisobga imzolanadi
    return joined


async def _on_waiting(ctx: Ctx, link: CustomerBotLink, action: Optional[str]) -> None:
    """Tasdiq kutayotgan odam yozdi / tugma bosdi: avval holat qayta tekshiriladi, hali kutayotgan bo'lsa — so'ralgan
    narsa (QR, do'konlar) yoki yo'riqnoma."""
    joined = await recheck_waiting(ctx, link)
    if joined.ok:
        return
    if joined.waiting:
        if action == "qr":
            await send_qr(ctx, link, waiting=True)
        elif action == "stores":
            company = await service.tenant_name(ctx.control, ctx.tid)
            await ctx.api.send_message(ctx.chat_id, await views.stores_plain(ctx.tid, company), ui.wait_menu())
        else:
            await _show_waiting(ctx, link, with_qr=action == "start")
        return
    if joined.error:
        ctx.bot.last_error = f"Ro'yxatdan o'tkazish: {joined.error}"[:500]
    if joined.status == "FAILED":          # 1C javob bermadi — odam kutishda qoladi, keyinroq «Tekshirish»
        await ctx.api.send_message(ctx.chat_id, ui.FAILED, ui.wait_menu())
        return
    link.status = "PENDING"                # ro'yxatdan o'tish yopilgan / hisob bloklangan — kutish tugadi
    reply = {"BAD_PHONE": ui.BAD_PHONE, "NOT_FOUND": ui.NOT_FOUND, "BLOCKED": ui.BLOCKED}.get(joined.status, ui.FAILED)
    await ctx.api.send_message(ctx.chat_id, reply, ui.contact_menu() if joined.status == "NOT_FOUND" else ui.REMOVE_MENU)


# ---------- tugmalar ----------
async def _order_of(ctx: Ctx, link: CustomerBotLink, order_id: int) -> Optional[CustomerOrder]:
    order = await ctx.control.get(CustomerOrder, order_id)
    if order is None or order.account_id != link.account_id or order.tenant_id != ctx.tid:
        return None
    return order


async def _edit(ctx: Ctx, message_id: int, text: str, markup: Optional[dict]) -> None:
    if not message_id:
        await ctx.api.send_message(ctx.chat_id, text, markup)
        return
    try:
        await ctx.api.edit_message_text(ctx.chat_id, message_id, text, markup)
    except tg.TelegramError:           # «message is not modified», rasm xabari va h.k.
        pass


async def _on_callback(ctx: Ctx, cq: dict) -> None:
    cq_id = cq.get("id", "")
    message_id = int((cq.get("message") or {}).get("message_id") or 0)
    action, _, arg = (cq.get("data") or "").partition(":")
    if action == "x":
        await ctx.api.answer_callback(cq_id)
        return
    link = await current_link(ctx)
    if link is None:
        waiting = await waiting_link(ctx)
        if waiting is None:
            await ctx.api.answer_callback(cq_id, "Avval raqamingizni ulashing — /start", True)
            return
        # Tasdiq kutyapti: faqat «Yangi QR» va «Tekshirish» ishlaydi
        await ctx.api.answer_callback(cq_id, "🔲 Yangi QR" if action == "qr" else "🔄 Tekshirilmoqda…")
        if action == "qr" and message_id:
            try:
                await ctx.api.delete_message(ctx.chat_id, message_id)
            except tg.TelegramError:
                pass
        await _on_waiting(ctx, waiting, "qr" if action == "qr" else "check")
        return
    if action == "out":
        await _logout(ctx, cq_id, message_id, arg)
        return
    if action == "qr":
        await ctx.api.answer_callback(cq_id, "🔲 Yangi QR")
        if message_id:
            try:
                await ctx.api.delete_message(ctx.chat_id, message_id)
            except tg.TelegramError:
                pass
        await send_qr(ctx, link)
        return
    if action == "os":
        body, markup = await views.orders_view(ctx.control, ctx.tid, link, int(arg) if arg.isdigit() else 0, ctx.url)
        await _edit(ctx, message_id, body, markup)
        await ctx.api.answer_callback(cq_id)
        return
    if action == "cb":
        company = await service.tenant_name(ctx.control, ctx.tid)
        body, markup = await views.cashback_view(ctx.tid, link, company, int(arg) if arg.isdigit() else 0)
        await _edit(ctx, message_id, body, markup)
        await ctx.api.answer_callback(cq_id)
        return
    if action == "cats":
        company = await service.tenant_name(ctx.control, ctx.tid)
        body, markup = await views.categories_view(ctx.tid, company, ctx.url, int(arg) if arg.isdigit() else 0)
        if (cq.get("message") or {}).get("photo"):
            await ctx.api.send_message(ctx.chat_id, body, markup)
        else:
            await _edit(ctx, message_id, body, markup)
        await ctx.api.answer_callback(cq_id)
        return
    if action == "cat" and arg.isdigit():
        company = await service.tenant_name(ctx.control, ctx.tid)
        card = await views.category_card(ctx.tid, int(arg), company, ctx.url)
        if card is None:
            await ctx.api.answer_callback(cq_id, "Kategoriya topilmadi", True)
            return
        caption, markup, photo_png = card
        if photo_png:
            await ctx.api.send_photo(ctx.chat_id, photo_png, caption, markup,
                                     filename=f"cat-{arg}.png", mime="image/png")
        else:
            await _edit(ctx, message_id, caption, markup)
        await ctx.api.answer_callback(cq_id)
        return
    if action == "br" and arg.isdigit():
        name = await views.set_store(ctx.control, ctx.tid, link, int(arg))
        if name is None:
            await ctx.api.answer_callback(cq_id, "Do'kon topilmadi", True)
            return
        company = await service.tenant_name(ctx.control, ctx.tid)
        await ctx.control.flush()
        body, markup = await views.stores_view(ctx.control, ctx.tid, link, company)
        await _edit(ctx, message_id, body, markup)
        await ctx.api.answer_callback(cq_id, f"✅ {name}")
        return
    if action in ("o", "oc", "ocy", "ok") and arg.isdigit():
        order = await _order_of(ctx, link, int(arg))
        if order is None:
            await ctx.api.answer_callback(cq_id, "Buyurtma topilmadi", True)
            return
        ok, note = await _order_action(ctx, order, action, message_id)
        await ctx.api.answer_callback(cq_id, note, not ok)
        return
    await ctx.api.answer_callback(cq_id)


async def _order_action(ctx: Ctx, order: CustomerOrder, action: str, message_id: int) -> tuple[bool, Optional[str]]:
    from apps.customer import picking_service

    url = ctx.url(f"order-{order.id}")
    if action == "oc":
        if order.status not in ("NEW", "PICKING"):
            await _edit(ctx, message_id, await views.order_card(ctx.control, order), ui.order_keyboard(order, url))
            return False, "Buyurtmani endi bekor qilib bo'lmaydi"
        try:
            await ctx.api.edit_reply_markup(ctx.chat_id, message_id, ui.cancel_keyboard(order.id))
        except tg.TelegramError:
            pass
        return True, "Bekor qilishni tasdiqlang"
    if action == "ocy":                                     # mobil ilovadagi «bekor qilish» qoidasi bilan bir xil
        if order.status not in ("NEW", "PICKING"):
            await _edit(ctx, message_id, await views.order_card(ctx.control, order), ui.order_keyboard(order, url))
            return False, "Buyurtmani endi bekor qilib bo'lmaydi"
        order.status = "CANCELLED"
        await ctx.control.commit()
        await picking_service.notify(order.tenant_id, "cancelled", order)
        await _edit(ctx, message_id, await views.order_card(ctx.control, order), ui.order_keyboard(order, url))
        return True, f"✖️ #{order.id} bekor qilindi"
    if action == "ok":                                      # mobil `confirm_order` bilan bir xil
        if order.status != "DELIVERED":
            return False, "Buyurtma hali yetkazilmagan"
        if order.customer_confirmed_at is None:
            order.customer_confirmed_at = datetime.now()
            await ctx.control.commit()
            await picking_service.notify(order.tenant_id, "confirmed", order)
            from apps.telegram_courier.service import notify_courier
            await notify_courier(order.id, f"✅ Mijoz buyurtma #{order.id} ni qabul qildi. Rahmat!")
        await _edit(ctx, message_id, await views.order_card(ctx.control, order), ui.order_keyboard(order, url))
        return True, "✅ Rahmat! Qabul qilganingiz belgilandi"
    await _edit(ctx, message_id, await views.order_card(ctx.control, order), ui.order_keyboard(order, url))
    return True, None


async def _logout(ctx: Ctx, cq_id: str, message_id: int, arg: str) -> None:
    if arg == "ask":
        try:
            await ctx.api.edit_reply_markup(ctx.chat_id, message_id, ui.logout_keyboard(confirm=True))
        except tg.TelegramError:
            pass
        await ctx.api.answer_callback(cq_id, "Botdan chiqishni tasdiqlang")
        return
    if arg == "yes":
        link = await link_of(ctx)
        if link is not None:
            link.status, link.unlinked_at = "UNLINKED", datetime.now()
        try:
            await ctx.api.edit_reply_markup(ctx.chat_id, message_id, None)
        except tg.TelegramError:
            pass
        await ctx.api.send_message(ctx.chat_id, ui.LOGGED_OUT, ui.REMOVE_MENU)
        await ctx.api.answer_callback(cq_id, "Chiqdingiz")
        return
    try:
        await ctx.api.edit_reply_markup(ctx.chat_id, message_id, ui.logout_keyboard())
    except tg.TelegramError:
        pass
    await ctx.api.answer_callback(cq_id)
