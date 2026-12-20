"""Retail admin — «Do'konda tasdiqlash»: yangi mijoz botda / alohida ilovada darhol ochilmaydi, kassa QR kodini
skanerlagach ochiladi (mantiq `apps/customer/signup_confirm.py`).

Qoida kompaniyaniki va ikkala kanal uchun UMUMIY (Telegram mijoz boti + alohida mobil ilova), shuning uchun bitta karta
ikki sahifada ko'rinadi (`templates/retail_admin/_customer_confirm.html`) va har sahifa o'z bo'limi huquqi bilan saqlaydi:

    POST /retail-admin/customer-bot/confirm          «Telegram bot (mijoz)» sahifasidan  (bo'lim `customer-bot`)
    POST /retail-admin/customer-app/confirm          «Alohida mobil ilova» sahifasidan   (bo'lim `customer-app`)
    POST /retail-admin/branches/{id}/customer-confirm  «Filiallar» sahifasida bitta filial (bo'lim `branches`)

Sozlama alohida formada: bot / ilova sozlamalari formasi (`…/settings`) bu qoidaga tegmaydi — o'sha formani to'liq
bo'lmagan maydonlar bilan yuborish (masalan MX Agent orqali) qoidani tasodifan o'chirib qo'ymaydi.
"""
from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, Form, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.branch.models import Branch
from apps.customer import signup_confirm
from apps.customer.control_models import CustomerAccount, CustomerCompanyLink, CustomerSignupRequest
from apps.retail_admin.di import can_write, get_admin_user
from apps.retail_admin.routes import READONLY_ERR, SCOPE_ERR, _company_ok, _redirect
from apps.user.models import User
from config import tenancy
from config.database import get_async_session, get_control_session

router = APIRouter(prefix="/retail-admin", tags=["Retail Admin"], include_in_schema=False)
ANCHOR = "#tasdiqlash"
NO_COMPANY = "Avval kompaniya tanlang"
LIST_LIMIT = 50


# «Tasdiqlash» tugmasi qaysi sahifadan bosilgani — o'sha bo'lim huquqi bilan tekshiriladi
CONFIRM_SECTIONS = ("customer-bot", "customer-app")


def _back(next_url: str) -> str:
    """Tasdiqdan keyin qaytish: faqat shu paneldagi sahifa (ochiq yo'naltirishdan himoya) + `#tasdiqlash`."""
    raw = (next_url or "").strip()
    if raw.startswith("/retail-admin"):
        raw = raw[len("/retail-admin"):]
    if not raw.startswith("/") or raw.startswith("//"):
        return "/customer-bot#tasdiqlash"
    return raw.split("?")[0] + "#tasdiqlash"


def _flag(v: str) -> bool:
    return (v or "").strip().lower() in ("on", "1", "true", "yes")


async def _branches(session: AsyncSession) -> list[tuple[int, str, bool]]:
    """Kompaniya filiallari: (id, nom, bloklanganmi) — o'chirilganlarsiz."""
    return [(int(i), n, bool(b)) for i, n, b in (await session.execute(
        select(Branch.id, Branch.name, Branch.is_blocked).where(Branch.deleted_at.is_(None)).order_by(Branch.id))).all()]


async def context(control: AsyncSession, session: AsyncSession, tenant_id: Optional[int]) -> dict:
    """Karta uchun ma'lumot: qoidalar, filiallar (belgisi bilan), tasdiq kutayotganlar."""
    if not tenant_id:
        return {"confirm": signup_confirm.Rules(), "confirm_branches": [], "confirm_requests": [],
                "confirm_counts": {"BOT": 0, "APP": 0, "total": 0}, "confirm_sources": signup_confirm.SOURCES,
                "confirm_branch_names": {}}
    rules = await signup_confirm.rules(control, tenant_id)
    branches = await _branches(session)
    return {
        "confirm": rules,
        "confirm_branches": [{"id": i, "name": n, "blocked": b, "on": i in rules.branches} for i, n, b in branches],
        "confirm_requests": await signup_confirm.waiting(control, tenant_id, limit=LIST_LIMIT),
        "confirm_counts": await signup_confirm.waiting_counts(control, tenant_id),
        "confirm_sources": signup_confirm.SOURCES,
        "confirm_branch_names": {i: n for i, n, _ in branches},
    }


async def _save(page: str, section: str, everyone: str, branches: Optional[List[int]], session: AsyncSession,
                control: AsyncSession, user: User):
    if not can_write(user, section):
        return _redirect(page, err=READONLY_ERR)
    tid = tenancy.current_tenant_id()
    if tid is None:
        return _redirect(page, err=NO_COMPANY)
    known = {i for i, _, _ in await _branches(session)}
    wanted = {int(b) for b in (branches or []) if isinstance(b, int) or str(b).isdigit()} & known
    rules = await signup_confirm.save_rules(control, tid, everyone=_flag(everyone), branch_ids=wanted, by=user.id)
    await control.commit()
    if rules.everyone:
        msg = "Saqlandi — hamma yangi mijoz do'konda (kassada QR orqali) tasdiqlanadi"
    elif rules.branches:
        msg = f"Saqlandi — {len(rules.branches)} ta filial orqali kelgan yangi mijoz do'konda tasdiqlanadi"
    else:
        msg = "Saqlandi — do'konda tasdiqlash o'chiq: yangi mijoz darhol ro'yxatdan o'tadi"
    return _redirect(page + ANCHOR, msg=msg)


@router.post("/customer-bot/confirm")
async def customer_bot_confirm(everyone: str = Form(""), branches: Optional[List[int]] = Form(None),
                               session: AsyncSession = Depends(get_async_session),
                               control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    """Yangi mijozni do'konda tasdiqlash qoidasi (Telegram bot va alohida ilova uchun umumiy): `everyone` — hamma yangi
    mijoz, `branches` — faqat shu filiallar orqali kelganlar. Qoida to'liq yoziladi: ro'yxatda yo'q filial qoidasi o'chadi."""
    return await _save("/customer-bot", "customer-bot", everyone, branches, session, control, user)


@router.post("/customer-app/confirm")
async def customer_app_confirm(everyone: str = Form(""), branches: Optional[List[int]] = Form(None),
                               session: AsyncSession = Depends(get_async_session),
                               control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    """Yangi mijozni do'konda tasdiqlash qoidasi (alohida ilova va Telegram bot uchun umumiy): `everyone` — hamma yangi
    mijoz, `branches` — faqat shu filiallar orqali kelganlar. Qoida to'liq yoziladi: ro'yxatda yo'q filial qoidasi o'chadi."""
    return await _save("/customer-app", "customer-app", everyone, branches, session, control, user)


async def _confirm_request(request_id: int, *, section: str, next: str, session: AsyncSession,
                            control: AsyncSession, user: User):
    """Kutayotgan ulanishni tasdiqlash — kassa QR oqimi bilan bir xil natija, faqat skanersiz (egasining talabi
    2026-12-10): mijoz shu yerda ochiladi (1C sozlangan bo'lsa avval 1C da), global hisob kompaniyaga bog'lanadi,
    so'rov `CONFIRMED` bo'ladi (via `ADMIN`) va botdagi kutayotgan chatga «tasdiqlandi» xabari boradi.
    Filial — so'rovdagi filial (bo'lmasa xodimning filiali)."""
    back = _back(next)
    if not can_write(user, section):
        return _redirect(back, err=READONLY_ERR)
    tid = tenancy.current_tenant_id()
    if not tid:
        return _redirect(back, err=NO_COMPANY)
    row = await control.get(CustomerSignupRequest, request_id)
    if row is None or row.tenant_id != tid or row.status != signup_confirm.WAITING:
        return _redirect(back, err="So'rov topilmadi yoki allaqachon yopilgan")
    account = await control.get(CustomerAccount, row.account_id)
    if account is None or account.status != "ACTIVE":
        return _redirect(back, err="Mijoz hisobi topilmadi yoki bloklangan")
    linked_ids = (await control.execute(
        select(CustomerCompanyLink.customer_id).where(
            CustomerCompanyLink.account_id == account.id,
            CustomerCompanyLink.tenant_id == tid,
            CustomerCompanyLink.status == "ACTIVE",
        ).order_by(CustomerCompanyLink.id.desc()))).scalars().all()
    from apps.company.models import Company
    from apps.customer.routes import attach_account

    company = await session.get(Company, tid)          # 1C sozlamasi — o'z sessiyasidan (detached user bo'lmasin)
    try:
        customer, _result = await attach_account(
            session, tid, account, user, list(linked_ids),
            branch_id=row.branch_id or getattr(user, "branch_id", None),
            company=company, comment="TezSavdo admin panel: tasdiqlandi",
        )
        await session.commit()
        await session.refresh(customer)
    except HTTPException as exc:
        await session.rollback()
        return _redirect(back, err=f"Tasdiqlanmadi: {exc.detail}")
    except Exception as exc:  # noqa: BLE001 — sabab panelga chiqadi
        await session.rollback()
        return _redirect(back, err=f"Tasdiqlanmadi: {str(exc)[:120]}")
    await signup_confirm.confirm(tid, account.id, customer.id, via="ADMIN",
                                 by=signup_confirm.actor_name(user), branch_id=row.branch_id)
    return _redirect(back, msg=f"«{customer.name}» tasdiqlandi — mijoz do'konga ulandi")


@router.post("/customers/signup-request/{request_id}/confirm")
async def customers_confirm_request(
    request_id: int,
    next: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """«Mijozlar» sahifasidagi «Tasdiqlash» tugmasi (egasining talabi 2026-12-11: bitta tugma shu yerda yetarli)."""
    return await _confirm_request(request_id, section="customers", next=next, session=session,
                                  control=control, user=user)


@router.post("/customer-bot/signup-request/{request_id}/confirm")
async def customer_bot_confirm_request(
    request_id: int,
    next: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """«Telegram bot (mijoz)» sahifasidagi «Tasdiqlash» tugmasi."""
    return await _confirm_request(request_id, section="customer-bot", next=next, session=session,
                                  control=control, user=user)


@router.post("/customer-app/signup-request/{request_id}/confirm")
async def customer_app_confirm_request(
    request_id: int,
    next: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """«Alohida mobil ilova» sahifasidagi «Tasdiqlash» tugmasi."""
    return await _confirm_request(request_id, section="customer-app", next=next, session=session,
                                  control=control, user=user)


@router.post("/branches/{branch_id}/customer-confirm")
async def branch_customer_confirm(branch_id: int, on: str = Form(""), session: AsyncSession = Depends(get_async_session),
                                  control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    """Bitta filial uchun «yangi mijozni do'konda tasdiqlash» ni yoqish (`on=1`) yoki o'chirish (`on` bo'sh): shu filial
    havolasi / tanlovi bilan kelgan yangi mijoz kassada QR orqali tasdiqlangach ochiladi."""
    if not can_write(user, "branches"):
        return _redirect("/branches", err=READONLY_ERR)
    tid = tenancy.current_tenant_id()
    if tid is None:
        return _redirect("/branches", err=NO_COMPANY)
    branch = (await session.execute(select(Branch).where(Branch.id == branch_id, Branch.deleted_at.is_(None)))).scalar_one_or_none()
    if branch is None:
        return _redirect("/branches", err="Filial topilmadi")
    if not _company_ok(user, branch.company_id):
        return _redirect("/branches", err=SCOPE_ERR)
    enable = _flag(on)
    await signup_confirm.set_branch(control, tid, branch.id, enable, by=user.id)
    await control.commit()
    return _redirect("/branches", msg=(f"«{branch.name}»: yangi mijoz do'konda tasdiqlanadi" if enable
                                       else f"«{branch.name}»: do'konda tasdiqlash o'chirildi"))
