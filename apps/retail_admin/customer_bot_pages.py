"""Retail admin — «Telegram bot (mijoz)»: kompaniyaning mijozlar uchun do'kon boti.

Har kompaniya o'z botini ulaydi (token, webhook/polling, to'xtatish) — mijozlar uchun umumiy bot yo'q (egasining
qarori, 2026-11-17). Mijozlarga havola va QR (kompaniya va har filial uchun — do'konda yopishtiriladi), sozlamalar
(yangi mijozni ro'yxatdan o'tkazish va 1C ga yuborish, xabarlar, salomlashish matni), ulangan mijozlar ro'yxati
(Excel). Mantiq `apps/customer_bot/`.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.branch.models import Branch
from apps.customer.control_models import CustomerAccount
from apps.customer_bot import poller, register, service, shop_views
from apps.customer_bot.control_models import CustomerBotLink
from apps.retail_admin import customer_confirm_pages
from apps.retail_admin.di import can_write, get_admin_user
from apps.retail_admin.routes import READONLY_ERR, _export_requested, _redirect, _render, _xlsx_response
from apps.retail_admin.telegram_pages import _public_base, _qr_svg
from apps.telegram_courier import api as tg
from apps.user.models import User
from config import tenancy
from config.database import get_async_session, get_control_session

router = APIRouter(prefix="/retail-admin", tags=["Retail Admin"], include_in_schema=False)
SECTION = "customer-bot"
PAGE = "/customer-bot"
LIST_LIMIT = 300
STATUS_TABS = {"ACTIVE": "Faol", "WAITING": "Do'konda tasdiq kutmoqda", "PENDING": "Raqam kutilmoqda",
               "BLOCKED": "Botni bloklagan", "UNLINKED": "Chiqqan"}
VIA_LABELS = {"EXISTING": "avval ulangan", "LINKED": "mijoz topildi", "CREATED": "yangi mijoz",
              "CONFIRMED": "do'konda tasdiqlandi"}


def _flag(v: str) -> bool:
    return (v or "").strip().lower() in ("on", "1", "true", "yes")


async def _links(control: AsyncSession, tid: int, *, status: str, q: str, limit: Optional[int]) -> list[CustomerBotLink]:
    stmt = select(CustomerBotLink).where(CustomerBotLink.tenant_id == tid)
    if status:
        stmt = stmt.where(CustomerBotLink.status == status)
    if q:
        like = f"%{q}%"
        digits = "".join(ch for ch in q if ch.isdigit())
        conds = [CustomerBotLink.tg_name.ilike(like), CustomerBotLink.tg_username.ilike(like.lstrip("@"))]
        if digits:
            conds.append(CustomerBotLink.phone.ilike(f"%{digits}%"))
        names = select(CustomerAccount.id).where(CustomerAccount.name.ilike(like))
        conds.append(CustomerBotLink.account_id.in_(names))
        stmt = stmt.where(or_(*conds))
    stmt = stmt.order_by(CustomerBotLink.linked_at.desc().nulls_last(), CustomerBotLink.id.desc())
    if limit:
        stmt = stmt.limit(limit)
    return list((await control.execute(stmt)).scalars().all())


@router.get("/customer-bot", response_class=HTMLResponse)
async def customer_bot_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    tid = tenancy.current_tenant_id()
    qp = request.query_params
    status = (qp.get("status") or "").upper()
    status = status if status in STATUS_TABS else ""
    q = (qp.get("q") or "").strip()
    row = await service.get_bot(control, tid) if tid else None
    connected = service.usable(row)
    live = await service.live_status(row) if connected else None
    links = await _links(control, tid, status=status, q=q, limit=None if _export_requested(qp) else LIST_LIMIT) if tid else []
    accounts = {a.id: a for a in (await control.execute(select(CustomerAccount).where(
        CustomerAccount.id.in_({l.account_id for l in links if l.account_id} or {-1})))).scalars().all()}
    if _export_requested(qp):
        return await _xlsx_response("telegram_mijozlar.xlsx",
                                    ["Mijoz", "Telefon", "Telegram", "Holat", "Qanday ulangan", "Ulangan", "Oxirgi faollik"],
                                    [[(accounts[l.account_id].name if l.account_id in accounts else None) or l.tg_name or "",
                                      l.phone or "", f"@{l.tg_username}" if l.tg_username else (l.tg_name or ""),
                                      STATUS_TABS.get(l.status, l.status), VIA_LABELS.get(l.via or "", ""), l.linked_at, l.last_seen_at]
                                     for l in links])
    branches = []
    company = None
    view_branch = 0
    view_settings = shop_views.payload()
    view_saved: set[int] = set()
    if tid:
        branches = (await session.execute(select(Branch.id, Branch.name).where(Branch.deleted_at.is_(None), Branch.is_blocked == False)  # noqa: E712
                                          .order_by(Branch.id))).all()
        company = await register._company(session, tid)
        try:
            view_branch = int(qp.get("vb") or 0)
        except (TypeError, ValueError):
            view_branch = 0
        if view_branch not in {bid for bid, _name in branches}:
            view_branch = 0
        view_settings = await shop_views.effective(session, tid, view_branch)
        view_saved = await shop_views.saved_scopes(session, tid)
    view_branch_name = next((name for bid, name in branches if bid == view_branch), "Barcha filiallar")
    running = connected and row.status == "RUNNING"
    main_link = service.bot_link(row) if connected else None
    branch_links = [{"id": bid, "name": name, "link": service.bot_link(row, bid)} for bid, name in branches] if main_link else []
    base = _public_base(request)
    return _render(request, "customer_bot.html", user, has_tenant=tid is not None, bot=row, connected=connected, live=live, running=running,
                   stats=await service.stats(control, tid) if tid else {"active": 0, "new_today": 0, "created": 0, "pending": 0,
                                                                         "blocked": 0, "waiting": 0},
                   **await customer_confirm_pages.context(control, session, tid),
                   links=links, accounts=accounts, status=status, q=q, status_tabs=STATUS_TABS, via_labels=VIA_LABELS, limit=LIST_LIMIT,
                   main_link=main_link, main_qr=_qr_svg(main_link) if main_link else None,
                   branch_links=[{**b, "qr": _qr_svg(b["link"])} for b in branch_links if b["link"]],
                   onec_ready=bool(company is not None and register.onec_ready(company)),
                   app_ready=bool(connected and (row.app_base or "").startswith("https://")),
                   polling_alive=poller.is_running(tid) if tid else False,
                   public_base=base, webhook_preview=service.webhook_url(base, row) if connected else None,
                   view_branch=view_branch, view_branch_name=view_branch_name, view_settings=view_settings,
                   view_saved=view_saved, view_branches=[{"id": bid, "name": name} for bid, name in branches],
                   view_card_fields=shop_views.CARD_FIELDS, view_pdp_fields=shop_views.PDP_FIELDS,
                   view_always_card=shop_views.ALWAYS_CARD, view_always_pdp=shop_views.ALWAYS_PDP)


def _guard(user: User):
    return None if can_write(user, SECTION) else _redirect(PAGE, err=READONLY_ERR)


@router.post("/customer-bot/token")
async def customer_bot_token(token: str = Form(...), control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    if (denied := _guard(user)) is not None:
        return denied
    tid = tenancy.current_tenant_id()
    if tid is None:
        return _redirect(PAGE, err="Avval kompaniya tanlang")
    try:
        bot = await service.save_token(control, tid, token, created_by=user.id)
        await control.commit()
    except tg.TelegramError as e:
        return _redirect(f"{PAGE}?dlg=token", err=f"Token qabul qilinmadi: {e.description[:160]}")
    return _redirect(PAGE, msg=f"Bot ulandi: @{bot.bot_username} — endi «Ishga tushirish» ni bosing")


@router.post("/customer-bot/start")
async def customer_bot_start(request: Request, mode: str = Form("WEBHOOK"), public_base: str = Form(""),
                             control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    if (denied := _guard(user)) is not None:
        return denied
    tid = tenancy.current_tenant_id()
    bot = await service.get_bot(control, tid) if tid else None
    if bot is None:
        return _redirect(PAGE, err="Avval bot tokenini kiriting")
    try:
        await service.start_bot(control, bot, mode=mode, public_base=public_base.strip() or _public_base(request))
        await control.commit()
    except tg.TelegramError as e:
        bot.status, bot.last_error = "ERROR", e.description[:500]
        await control.commit()
        return _redirect(f"{PAGE}?dlg=start", err=f"Ishga tushmadi: {e.description[:160]}")
    return _redirect(PAGE, msg=f"Bot ishlayapti ({'webhook' if bot.mode == 'WEBHOOK' else 'polling'}) — mijozlarga havola va QR ni bering")


@router.post("/customer-bot/stop")
async def customer_bot_stop(control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    if (denied := _guard(user)) is not None:
        return denied
    tid = tenancy.current_tenant_id()
    bot = await service.get_bot(control, tid) if tid else None
    if bot is None:
        return _redirect(PAGE, err="Bot yo'q")
    await service.stop_bot(control, bot)
    await control.commit()
    return _redirect(PAGE, msg="Bot to'xtatildi — mijozlarga xabar bormaydi, do'kon ilovasi ochilmaydi")


@router.post("/customer-bot/settings")
async def customer_bot_settings(signup: str = Form(""), signup_1c: str = Form(""), notify_orders: str = Form(""),
                                notify_sales: str = Form(""), welcome_text: str = Form(""),
                                control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    if (denied := _guard(user)) is not None:
        return denied
    tid = tenancy.current_tenant_id()
    bot = await service.get_bot(control, tid) if tid else None
    if bot is None:
        return _redirect(PAGE, err="Avval botni ulang")
    bot.signup, bot.signup_1c = _flag(signup), _flag(signup_1c)
    bot.notify_orders, bot.notify_sales = _flag(notify_orders), _flag(notify_sales)
    bot.welcome_text = (welcome_text or "").strip()[:500] or None
    await control.commit()
    return _redirect(PAGE + "#sozlamalar", msg="Sozlamalar saqlandi")


def _view_branch_ok(branch_id: int, branch_ids: set[int]) -> bool:
    return branch_id == 0 or branch_id in branch_ids


async def _branch_ids(session: AsyncSession) -> set[int]:
    return set((await session.execute(select(Branch.id).where(
        Branch.deleted_at.is_(None), Branch.is_blocked == False))).scalars().all())  # noqa: E712


@router.post("/customer-bot/views")
async def customer_bot_views(request: Request, branch_id: int = Form(0),
                             session: AsyncSession = Depends(get_async_session),
                             user: User = Depends(get_admin_user)):
    """Katalog kartasi / tovar sahifasi ko'rinishini saqlash (filial yoki butun kompaniya)."""
    if (denied := _guard(user)) is not None:
        return denied
    tid = tenancy.current_tenant_id()
    if tid is None:
        return _redirect(PAGE, err="Avval kompaniya tanlang")
    if not _view_branch_ok(branch_id, await _branch_ids(session)):
        return _redirect(f"{PAGE}#korinish", err="Filial topilmadi")
    form = await request.form()
    card = {f["key"]: _flag(form.get(f"card_{f['key']}")) for f in shop_views.CARD_FIELDS}
    pdp = {f["key"]: _flag(form.get(f"pdp_{f['key']}")) for f in shop_views.PDP_FIELDS}
    name = " ".join(x for x in (user.first_name, user.last_name) if x) or user.username
    await shop_views.save(session, tid, branch_id, card, pdp, user_id=user.id, user_name=name)
    await session.commit()
    return _redirect(f"{PAGE}?vb={branch_id}#korinish",
                     msg="Do'kon ko'rinishi saqlandi — mijoz ilovada shunday ko'radi")


@router.post("/customer-bot/views/reset")
async def customer_bot_views_reset(branch_id: int = Form(0),
                                   session: AsyncSession = Depends(get_async_session),
                                   user: User = Depends(get_admin_user)):
    """Filial / kompaniya sozlamasini o'chirish — yuqoridagi (umumiy / standart) qiymatlar qaytadi."""
    if (denied := _guard(user)) is not None:
        return denied
    tid = tenancy.current_tenant_id()
    if tid is None:
        return _redirect(PAGE, err="Avval kompaniya tanlang")
    if not _view_branch_ok(branch_id, await _branch_ids(session)):
        return _redirect(f"{PAGE}#korinish", err="Filial topilmadi")
    await shop_views.reset(session, tid, branch_id)
    await session.commit()
    return _redirect(f"{PAGE}?vb={branch_id}#korinish",
                     msg="Agar filial sozlamasi bo'lsa olib tashlandi — umumiy ko'rinish amal qiladi")


@router.post("/customer-bot/links/{link_id}/unlink")
async def customer_bot_unlink(link_id: int, control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    """Mijozni botdan uzish (kompaniyadagi mijoz yozuvi va mobil hisob o'zgarmaydi; mijoz /start bilan qayta ulanadi)."""
    if (denied := _guard(user)) is not None:
        return denied
    tid = tenancy.current_tenant_id()
    link = await control.get(CustomerBotLink, link_id)
    if link is None or link.tenant_id != tid:
        return _redirect(PAGE, err="Bog'lanish topilmadi")
    from datetime import datetime
    if link.status == "WAITING":           # do'konda tasdiq kutayotgan edi — so'rovi ham bekor bo'ladi
        from apps.customer import signup_confirm
        await signup_confirm.cancel(control, tid, link.account_id)
    link.status, link.unlinked_at = "UNLINKED", datetime.now()
    await control.commit()
    return _redirect(PAGE + "#mijozlar", msg="Mijoz botdan uzildi")
