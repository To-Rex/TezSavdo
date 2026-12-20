"""Retail admin — «Telegram bot (kuryer)»: kompaniya o'z botini ulaydi (token kiritish/almashtirish, ishga tushirish
webhook/polling, to'xtatish) **yoki** umumiy botni yoqadi; jonli holat, kuryerlarga bir martalik kod, bog'lanishlarni
uzish, tayyor buyurtmani qayta taklif qilish, yetkazishlar. SUPERADMIN: `/telegram/global` — umumiy botning o'zi
(token, ishga tushirish/to'xtatish, qaysi kompaniyalar foydalanmoqda). Mantiq `apps/telegram_courier/service.py` da."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer.control_models import CustomerAccount, CustomerOrder
from apps.retail_admin.di import can_write, get_admin_user
from apps.retail_admin.routes import READONLY_ERR, _cid, _redirect, _render
from apps.telegram_courier import api as tg
from apps.telegram_courier import photos as delivery_photos
from apps.telegram_courier import poller, service, ui
from apps.telegram_courier.api import TelegramError
from apps.telegram_courier.control_models import TelegramCourierLink, TelegramPairingCode
from apps.user.models import User, UserStatus, UserType
from config import tenancy
from config.database import get_async_session, get_control_session

router = APIRouter(prefix="/retail-admin", tags=["Retail Admin"], include_in_schema=False)
COURIER_TYPES = ("DELIVERER",)


def _public_base(request: Request) -> str:
    from apps.product.images import public_base
    base = public_base()
    if base:
        return base
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host}"


def _bot_username(bot, global_bot, shared: bool) -> Optional[str]:
    """Kuryer kiradigan botning @nomi: umumiy rejimda — umumiy bot, aks holda kompaniyaning o'z boti."""
    target = global_bot if shared else bot
    return (getattr(target, "bot_username", None) or None) if target is not None else None


def _qr_svg(payload: str) -> str:
    """Havola uchun QR — sahifaga to'g'ridan-to'g'ri qo'yiladigan SVG (tashqi xizmatsiz)."""
    import qrcode
    import qrcode.image.svg

    raw = qrcode.make(payload, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2).to_string()
    svg = raw.decode() if isinstance(raw, bytes) else str(raw)
    return svg[svg.index("<svg"):] if "<svg" in svg else svg


async def _fresh_code(control: AsyncSession, tid: Optional[int], code: str, uid: str, username: Optional[str]) -> Optional[dict]:
    """Hozirgina berilgan kod (`?code=…&uid=…`) — oyna uchun: kod, kimga, qachongacha, tayyor havola va QR.
    Kod bazada faqat xesh holida turadi, shuning uchun manzildagi qiymat tekshiriladi: shu kompaniyada shu xodimga
    berilgan, ishlatilmagan va muddati o'tmagan kodning xeshiga teng bo'lsagina ko'rsatiladi."""
    if tid is None or not (code.isdigit() and len(code) == 6 and uid.isdigit()):
        return None
    row = (await control.execute(
        select(TelegramPairingCode).where(
            TelegramPairingCode.tenant_id == tid, TelegramPairingCode.user_id == int(uid),
            TelegramPairingCode.code_hash == service._h(code), TelegramPairingCode.used_at.is_(None),
            TelegramPairingCode.expires_at > datetime.now()))).scalar_one_or_none()
    if row is None:
        return None
    link = f"https://t.me/{username}?start={code}" if username else None
    return {"code": code, "name": row.user_name, "expires_at": row.expires_at, "link": link,
            "qr": _qr_svg(link) if link else None, "bot": username}


async def _users(session: AsyncSession, user: User, *, all_roles: bool) -> list[User]:
    q = select(User).where(User.deleted_at.is_(None), User.user_status == UserStatus.ACTIVE)
    if _cid(user) is not None:
        q = q.where(User.company_id == _cid(user))
    if not all_roles:
        q = q.where(User.user_type.in_(COURIER_TYPES))
    return list((await session.execute(q.order_by(User.first_name, User.username))).scalars().all())


@router.get("/telegram", response_class=HTMLResponse)
async def telegram_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    tid = tenancy.current_tenant_id()
    bot = await service.get_bot(control, tid) if tid else None
    global_bot = await service.get_global_bot(control)
    shared = service.is_shared(bot)
    live_target = global_bot if shared else bot
    live = await service.live_status(live_target) if live_target is not None and live_target.token_enc else None
    links = await service.links_of(control, tid, active_only=False) if tid else []
    all_roles = request.query_params.get("all") == "1"
    users = await _users(session, user, all_roles=all_roles)
    names = {u.id: (" ".join(p for p in (u.first_name, u.last_name) if p).strip() or u.username) for u in users}
    linked_ids = {l.user_id for l in links if l.status == "ACTIVE"}
    codes = (await control.execute(select(TelegramPairingCode).where(TelegramPairingCode.tenant_id == tid, TelegramPairingCode.used_at.is_(None),
                                                                     TelegramPairingCode.expires_at > datetime.now()).order_by(TelegramPairingCode.id.desc()))).scalars().all() if tid else []
    orders = (await control.execute(select(CustomerOrder).where(CustomerOrder.tenant_id == tid, CustomerOrder.status.in_(("READY", "COURIER", "DELIVERED")),
                                                                CustomerOrder.created_at >= datetime.now() - timedelta(days=3)).order_by(CustomerOrder.id.desc()).limit(60))).scalars().all() if tid else []
    acc = {a.id: a for a in (await control.execute(select(CustomerAccount).where(CustomerAccount.id.in_({o.account_id for o in orders} or {-1})))).scalars().all()}
    st = await service.stats(control, tid) if tid else {"links": 0, "ready": 0, "on_road": 0, "delivered_today": 0}
    qp = request.query_params
    fresh_code = await _fresh_code(control, tid, qp.get("code") or "", qp.get("uid") or "", _bot_username(bot, global_bot, shared))
    return _render(request, "telegram_bot.html", user, fresh_code=fresh_code, has_tenant=tid is not None, bot=bot, live=live, links=links, users=users, user_names=names, linked_ids=linked_ids,
                   codes=codes, orders=orders, accounts=acc, stats=st, all_roles=all_roles, polling_alive=poller.is_running(tid) if tid else False,
                   public_base=_public_base(request), webhook_preview=service.webhook_url(_public_base(request), bot) if bot and bot.token_enc else None,
                   global_bot=global_bot, shared=shared, is_super=user.user_type == UserType.SUPERADMIN,
                   photo_mode=delivery_photos.norm_mode(bot.photo_report) if bot is not None else "OFF", photo_modes=delivery_photos.MODE_LABELS,
                   global_live=(await service.live_status(global_bot)) if (global_bot is not None and not shared and global_bot.token_enc) else None)


@router.post("/telegram/photo-mode")
async def telegram_photo_mode(mode: str = Form(...), control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    """Yetkazish fotohisoboti rejimi: OFF — so'ralmaydi; ON — kuryerdan so'raladi va eslatiladi; REQUIRED — majburiy."""
    if not can_write(user):
        return _redirect("/telegram", err=READONLY_ERR)
    tid = tenancy.current_tenant_id()
    bot = await service.get_bot(control, tid) if tid else None
    if bot is None:
        return _redirect("/telegram", err="Avval botni ulang (o'z boti yoki umumiy bot)")
    try:
        saved = await service.set_photo_mode(control, bot, mode)
    except TelegramError as e:
        return _redirect("/telegram", err=e.description)
    await control.commit()
    return _redirect("/telegram", msg=f"Fotohisobot: {delivery_photos.MODE_LABELS[saved].lower()}")


@router.post("/telegram/use-shared")
async def telegram_use_shared(control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    """Kompaniya umumiy botga o'tadi (o'z boti to'xtaydi, tokeni saqlanadi)."""
    if not can_write(user):
        return _redirect("/telegram", err=READONLY_ERR)
    tid = tenancy.current_tenant_id()
    if tid is None:
        return _redirect("/telegram", err="Avval kompaniya tanlang")
    g = await service.get_global_bot(control)
    if g is None or not g.token_enc:
        return _redirect("/telegram", err="Umumiy bot hali sozlanmagan — SUPERADMIN ga murojaat qiling yoki o'z botingizni ulang")
    bot = await service.use_shared_bot(control, tid, created_by=user.id)
    await control.commit()
    note = "" if g.status == "RUNNING" else " (umumiy bot hozir to'xtatilgan — SUPERADMIN ishga tushirgach xabarlar boradi)"
    return _redirect("/telegram", msg=f"Umumiy bot @{g.bot_username} yoqildi — kuryerlar shu botga kod bilan ulanadi{note}")


@router.post("/telegram/use-own")
async def telegram_use_own(control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    """Umumiy botdan o'z botiga qaytish."""
    if not can_write(user):
        return _redirect("/telegram", err=READONLY_ERR)
    tid = tenancy.current_tenant_id()
    bot = await service.get_bot(control, tid) if tid else None
    if bot is None or not service.is_shared(bot):
        return _redirect("/telegram", err="Kompaniya umumiy botda emas")
    has_token = await service.use_own_bot(control, bot)
    await control.commit()
    if has_token:
        return _redirect("/telegram", msg=f"O'z botingiz @{bot.bot_username} tanlandi — «Ishga tushirish» ni bosing")
    return _redirect("/telegram", msg="O'z botingizga o'tdingiz — @BotFather tokenini kiriting")


def _super_only(user: User):
    return None if user.user_type == UserType.SUPERADMIN else _redirect("/telegram", err="Umumiy botni faqat SUPERADMIN boshqaradi")


@router.get("/telegram/global", response_class=HTMLResponse)
async def telegram_global_page(request: Request, control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    """Umumiy bot — hamma kompaniya uchun bitta bot (SUPERADMIN)."""
    denied = _super_only(user)
    if denied is not None:
        return denied
    g = await service.get_global_bot(control)
    live = await service.live_status(g) if g is not None and g.token_enc else None
    companies = await service.shared_companies(control)
    base = _public_base(request)
    return _render(request, "telegram_global.html", user, bot=g, live=live, companies=companies, public_base=base,
                   webhook_preview=service.webhook_url(base, g) if g is not None and g.token_enc else None,
                   polling_alive=poller.is_running(service.GLOBAL_TID), is_super=True)


@router.post("/telegram/global/token")
async def telegram_global_token(token: str = Form(...), control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    denied = _super_only(user)
    if denied is not None:
        return denied
    try:
        bot = await service.save_token(control, service.GLOBAL_TID, token, created_by=user.id)
        await control.commit()
    except tg.TelegramError as e:
        return _redirect("/telegram/global", err=f"Token qabul qilinmadi: {e.description[:140]}")
    return _redirect("/telegram/global", msg=f"Umumiy bot ulandi: @{bot.bot_username} — endi «Ishga tushirish» ni bosing")


@router.post("/telegram/global/start")
async def telegram_global_start(request: Request, mode: str = Form("WEBHOOK"), public_base: str = Form(""),
                                control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    denied = _super_only(user)
    if denied is not None:
        return denied
    bot = await service.get_global_bot(control)
    if bot is None:
        return _redirect("/telegram/global", err="Avval umumiy bot tokenini kiriting")
    try:
        await service.start_bot(control, bot, mode=mode, public_base=public_base.strip() or _public_base(request))
        await control.commit()
    except tg.TelegramError as e:
        bot.status, bot.last_error = "ERROR", e.description[:500]
        await control.commit()
        return _redirect("/telegram/global", err=f"Ishga tushmadi: {e.description[:160]}")
    return _redirect("/telegram/global", msg=f"Umumiy bot ishlayapti ({'webhook' if bot.mode == 'WEBHOOK' else 'polling'}) — uni yoqgan kompaniyalar xabar oladi")


@router.post("/telegram/global/stop")
async def telegram_global_stop(control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    denied = _super_only(user)
    if denied is not None:
        return denied
    bot = await service.get_global_bot(control)
    if bot is None:
        return _redirect("/telegram/global", err="Umumiy bot yo'q")
    await service.stop_bot(control, bot)
    await control.commit()
    return _redirect("/telegram/global", msg="Umumiy bot to'xtatildi — uni yoqgan kompaniyalarga xabar bormaydi")


@router.post("/telegram/token")
async def telegram_token(token: str = Form(...), control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    if not can_write(user):
        return _redirect("/telegram", err=READONLY_ERR)
    tid = tenancy.current_tenant_id()
    if tid is None:
        return _redirect("/telegram", err="Avval kompaniya tanlang")
    try:
        bot = await service.save_token(control, tid, token, created_by=user.id)
        await control.commit()
    except tg.TelegramError as e:
        return _redirect("/telegram?dlg=token", err=f"Token qabul qilinmadi: {e.description[:140]}")
    return _redirect("/telegram", msg=f"O'z botingiz ulandi: @{bot.bot_username} — endi «Ishga tushirish» ni bosing")


@router.post("/telegram/start")
async def telegram_start(request: Request, mode: str = Form("WEBHOOK"), public_base: str = Form(""),
                         control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    if not can_write(user):
        return _redirect("/telegram", err=READONLY_ERR)
    tid = tenancy.current_tenant_id()
    bot = await service.get_bot(control, tid) if tid else None
    if bot is None:
        return _redirect("/telegram", err="Avval bot tokenini kiriting")
    try:
        await service.start_bot(control, bot, mode=mode, public_base=public_base.strip() or _public_base(request))
        await control.commit()
    except tg.TelegramError as e:
        bot.status, bot.last_error = "ERROR", e.description[:500]
        await control.commit()
        return _redirect("/telegram?dlg=start", err=f"Ishga tushmadi: {e.description[:160]}")
    if service.is_shared(bot):
        return _redirect("/telegram", msg="Umumiy bot yoqildi — kuryerlar kod bilan ulanishi mumkin")
    return _redirect("/telegram", msg=f"Bot ishlayapti ({'webhook' if bot.mode == 'WEBHOOK' else 'polling'}) — kuryerlar kod bilan ulanishi mumkin")


@router.post("/telegram/stop")
async def telegram_stop(control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    if not can_write(user):
        return _redirect("/telegram", err=READONLY_ERR)
    tid = tenancy.current_tenant_id()
    bot = await service.get_bot(control, tid) if tid else None
    if bot is None:
        return _redirect("/telegram", err="Bot yo'q")
    await service.stop_bot(control, bot)
    await control.commit()
    return _redirect("/telegram", msg="Umumiy bot bu kompaniya uchun o'chirildi — yangi takliflar yuborilmaydi" if service.is_shared(bot)
                     else "Bot to'xtatildi — yangi takliflar yuborilmaydi")


@router.post("/telegram/test")
async def telegram_test(link_id: str = Form(""), control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    """Sinov xabari: tanlangan kuryerga (yoki hammaga)."""
    if not can_write(user):
        return _redirect("/telegram", err=READONLY_ERR)
    tid = tenancy.current_tenant_id()
    rt = await service.runtime(control, tid) if tid else None
    if rt is None:
        return _redirect("/telegram", err="Bot ishlamayapti — avval ishga tushiring (yoki umumiy bot to'xtatilgan)")
    links = await service.links_of(control, tid)
    if link_id.isdigit():
        links = [l for l in links if l.id == int(link_id)]
    if not links:
        return _redirect("/telegram", err="Ulangan kuryer yo'q")
    api = rt[1]
    ok, fail = 0, None
    for l in links:
        try:
            await api.send_message(l.chat_id, f"🔔 Sinov xabari — {datetime.now().strftime('%d.%m %H:%M')}. Bot ishlayapti.", ui.main_menu())
            ok += 1
        except tg.TelegramError as e:
            fail = e.description
    return _redirect("/telegram", msg=f"Yuborildi: {ok} ta" if ok else None, err=f"Yuborilmadi: {fail[:140]}" if fail and not ok else None)


@router.post("/telegram/codes")
async def telegram_code(user_id: str = Form(...), session: AsyncSession = Depends(get_async_session),
                        control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    if not can_write(user):
        return _redirect("/telegram", err=READONLY_ERR)
    tid = tenancy.current_tenant_id()
    if tid is None or not user_id.isdigit():
        return _redirect("/telegram", err="Xodimni tanlang")
    q = select(User).where(User.id == int(user_id), User.deleted_at.is_(None))
    if _cid(user) is not None:
        q = q.where(User.company_id == _cid(user))
    target = (await session.execute(q)).scalar_one_or_none()
    if target is None:
        return _redirect("/telegram", err="Xodim topilmadi")
    code = await service.create_pairing_code(control, tid, target, created_by=user.id)
    await control.commit()
    name = " ".join(p for p in (target.first_name, target.last_name) if p).strip() or target.username
    # `code`/`uid` — sahifa shu kod uchun oynani ochadi: katta kod, tayyor havola va QR (kod bazada faqat xesh)
    return _redirect(f"/telegram?code={code}&uid={target.id}",
                     msg=f"{name} uchun kod: {code} — kuryer botga /start {code} yuboradi (10 daqiqa amal qiladi)")


@router.post("/telegram/links/{link_id}/unlink")
async def telegram_unlink(link_id: int, control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    if not can_write(user):
        return _redirect("/telegram", err=READONLY_ERR)
    tid = tenancy.current_tenant_id()
    link = await control.get(TelegramCourierLink, link_id)
    if link is None or link.tenant_id != tid:
        return _redirect("/telegram", err="Bog'lanish topilmadi")
    await service.unlink(control, link)
    await control.commit()
    rt = await service.runtime(control, tid)
    if rt is not None:
        try:
            await rt[1].send_message(link.chat_id, "Admin sizni botdan uzdi. Qayta kirish uchun yangi kod oling.", await service.unlinked_markup(control, link))
        except tg.TelegramError:
            pass
    return _redirect("/telegram", msg=f"{link.user_name} uzildi")


@router.post("/telegram/orders/{order_id}/offer")
async def telegram_offer(order_id: int, control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    """Tayyor buyurtmani kuryerlarga qayta taklif qilish (bot keyin yoqilgan bo'lsa)."""
    if not can_write(user):
        return _redirect("/telegram", err=READONLY_ERR)
    tid = tenancy.current_tenant_id()
    order = await control.get(CustomerOrder, order_id)
    if order is None or order.tenant_id != tid:
        return _redirect("/telegram", err="Buyurtma topilmadi")
    n = await service.offer_order(control, order)
    await control.commit()
    return _redirect("/telegram", msg=f"Buyurtma #{order_id}: {n} kuryerga yuborildi" if n else None,
                     err=None if n else "Yuborilmadi — bot ishlamayapti, buyurtma READY emas yoki mos kuryer yo'q")
