"""Retail admin — «Alohida mobil ilova»: kompaniyaning o'z nomi bilan chiqadigan mijoz ilovasi.

Umumiy mijoz ilovasining bitta kompaniyaga qotirilgan nusxasi (Play Market / App Store'da alohida ilova). Bu sahifada:
ilovani yoqish / o'chirish, dasturchiga beriladigan kalit va manzillar, ko'rinish (ilova nomi, rang), yangi mijozni
ro'yxatdan o'tkazish qoidasi (Telegram botidagi kabi: `signup`, `signup_1c`), do'kon havolalari va ilova orqali kirgan
mijozlar ro'yxati (Excel). Mantiq `apps/customer_app/`, qo'llanma `docs/CUSTOMER_APP.md`.
"""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer.control_models import CustomerAccount
from apps.customer import signup_confirm
from apps.customer_app import service
from apps.customer_bot import register
from apps.retail_admin import customer_confirm_pages
from apps.retail_admin.di import can_write, get_admin_user, is_superadmin
from apps.retail_admin.routes import READONLY_ERR, _export_requested, _redirect, _render, _xlsx_response
from apps.retail_admin.telegram_pages import _public_base
from apps.user.models import User
from config import tenancy
from config.database import get_async_session, get_control_session

router = APIRouter(prefix="/retail-admin", tags=["Retail Admin"], include_in_schema=False)
SECTION = "customer-app"
PAGE = "/customer-app"
LIST_LIMIT = 300
NO_COMPANY = "Avval kompaniya tanlang"


def _flag(v: str) -> bool:
    return (v or "").strip().lower() in ("on", "1", "true", "yes")


def _guard(user: User):
    return None if can_write(user, SECTION) else _redirect(PAGE, err=READONLY_ERR)


def can_rekey(user: User) -> bool:
    """Kalitni almashtirish — chiqarilgan ilovalarni ishdan chiqaradi: faqat ADMIN va SUPERADMIN."""
    return is_superadmin(user) or str(getattr(user.user_type, "value", user.user_type)) == "ADMIN"


@router.get("/customer-app", response_class=HTMLResponse)
async def customer_app_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    tid = tenancy.current_tenant_id()
    qp = request.query_params
    q = (qp.get("q") or "").strip()
    via = (qp.get("via") or "").upper()
    via = via if via in service.VIA_LABELS else ""
    row = await service.get(control, tid)
    tenant = await control.get(tenancy.Tenant, tid) if tid else None
    people = await service.users(control, tid, q=q, via=via, limit=None if _export_requested(qp) else LIST_LIMIT) if tid else []
    accounts = {a.id: a for a in (await control.execute(select(CustomerAccount).where(
        CustomerAccount.id.in_({p.account_id for p in people} or {-1})))).scalars().all()}
    if _export_requested(qp):
        return await _xlsx_response("ilova_mijozlari.xlsx",
                                    ["Mijoz", "Telefon", "Qanday qo'shilgan", "Platforma", "Versiya", "Qo'shilgan", "Oxirgi faollik"],
                                    [[(accounts[p.account_id].name if p.account_id in accounts else None) or "", p.phone or "",
                                      service.VIA_LABELS.get(p.via or "", ""), p.platform or "", p.app_version or "",
                                      p.joined_at, p.last_seen_at] for p in people])
    company = await register._company(session, tid) if tid else None
    base = _public_base(request)
    conf = (service.config(row, tenant, base, await signup_confirm.rules(control, tid))
            if row is not None and tenant is not None else None)
    return _render(request, "customer_app.html", user, has_tenant=tid is not None, app=row, tenant_row=tenant,
                   can_edit=can_write(user, SECTION), can_rekey=can_rekey(user),
                   stats=await service.stats(control, tid), people=people, accounts=accounts, q=q, via=via,
                   **await customer_confirm_pages.context(control, session, tid),
                   via_labels=service.VIA_LABELS, limit=LIST_LIMIT,
                   onec_ready=bool(company is not None and register.onec_ready(company)),
                   api_base=f"{base}/api/v1/mobile", config_url=f"{base}/api/v1/mobile/app/{row.code}" if row else None,
                   config_json=json.dumps(conf, ensure_ascii=False, indent=2) if conf else None)


@router.post("/customer-app/enable")
async def customer_app_enable(control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    """Alohida mobil ilovani yoqish: kalit ishlay boshlaydi, ilova orqali kompaniyaga kirish mumkin bo'ladi."""
    if (denied := _guard(user)) is not None:
        return denied
    tid = tenancy.current_tenant_id()
    if tid is None:
        return _redirect(PAGE, err=NO_COMPANY)
    row = await service.ensure(control, tid, created_by=user.id)
    row.enabled = True
    await control.commit()
    return _redirect(PAGE, msg="Ilova yoqildi — kalitni dasturchiga bering")


@router.post("/customer-app/disable")
async def customer_app_disable(control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    """Alohida mobil ilovani o'chirish: kalit ishlamaydi, ilova orqali yangi kirish yopiladi (mijozlar va buyurtmalar joyida qoladi)."""
    if (denied := _guard(user)) is not None:
        return denied
    row = await service.get(control, tenancy.current_tenant_id())
    if row is None:
        return _redirect(PAGE, err="Ilova hali yoqilmagan")
    row.enabled = False
    await control.commit()
    return _redirect(PAGE, msg="Ilova o'chirildi — kalit ishlamaydi; mijozlar, buyurtmalar va umumiy ilova avvalgidek")


@router.post("/customer-app/settings")
async def customer_app_settings(title: str = Form(""), color: str = Form(""), signup: str = Form(""), signup_1c: str = Form(""),
                                android_url: str = Form(""), ios_url: str = Form(""),
                                control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    """Alohida mobil ilova sozlamalari: ilova nomi, rang, yangi mijozni ro'yxatdan o'tkazish va do'kon havolalari."""
    if (denied := _guard(user)) is not None:
        return denied
    tid = tenancy.current_tenant_id()
    if tid is None:
        return _redirect(PAGE, err=NO_COMPANY)
    row = await service.ensure(control, tid, created_by=user.id)
    try:
        service.apply_settings(row, title=title, color=color, signup=_flag(signup), signup_1c=_flag(signup_1c),
                               android_url=android_url, ios_url=ios_url)
    except service.SettingsError as e:
        await control.rollback()
        return _redirect(PAGE + "#sozlamalar", err=str(e))
    await control.commit()
    return _redirect(PAGE + "#sozlamalar", msg="Sozlamalar saqlandi")


@router.post("/customer-app/code")
async def customer_app_code(confirm: str = Form(""), control: AsyncSession = Depends(get_control_session),
                            user: User = Depends(get_admin_user)):
    """Ilova kalitini almashtirish. Eski kalit bilan chiqarilgan ilovalar ishlamay qoladi — faqat ADMIN / SUPERADMIN."""
    if (denied := _guard(user)) is not None:
        return denied
    if not can_rekey(user):
        return _redirect(PAGE, err="Kalitni faqat administrator almashtira oladi")
    row = await service.get(control, tenancy.current_tenant_id())
    if row is None:
        return _redirect(PAGE, err="Ilova hali yoqilmagan")
    if (confirm or "").strip() != row.code:
        return _redirect(PAGE + "#dasturchi", err="Tasdiqlash uchun joriy kalitni aynan yozing")
    await service.regenerate_code(control, row)
    await control.commit()
    return _redirect(PAGE + "#dasturchi", msg="Kalit almashtirildi — eski kalitli ilovalar ishlamaydi, yangisini dasturchiga bering")
