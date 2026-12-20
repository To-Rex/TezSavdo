"""Mijoz turi (INDIVIDUAL / CORPORATE) — SUPERADMIN, ADMIN, MANAGER va SUPERVISOR o'zgartiradi.

Egasining qarori (2026-12-01): «mijozni korporativ mijozga aylantirish» huquqi to'rt rolda bo'lsin.
Global hisobning **roli** (CUSTOMER/COURIER/SUPPLIER), **holati** (ACTIVE/BLOCKED), jinsi va tug'ilgan
sanasi baribir faqat SUPERADMIN da qoladi — bu modul faqat **turni** ochadi.

Nega alohida fayl: `apps/retail_admin/routes.py` ~10k qator; yangi qoida shu yerda, sahifalar o'sha
modulning `_render`/`_redirect`/`_company_ok` yordamchilaridan foydalanadi.
"""
from __future__ import annotations

from typing import Optional

from fastapi import Depends, Form
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer import mobile_service
from apps.customer.control_models import CustomerAccount, CustomerCompanyLink
from apps.customer.models import Customer
from apps.retail_admin.di import can_write, get_admin_user, is_superadmin, role_value
from apps.retail_admin.routes import _cid, _company_ok, _redirect, _render
from apps.user.models import User, UserType
from config import tenancy
from config.database import get_async_session, get_control_session

KIND_LABELS = {"INDIVIDUAL": "Jismoniy shaxs", "CORPORATE": "Korporativ mijoz"}

# Kim o'zgartira oladi — egasining qarori
KIND_EDIT_ROLES: tuple[str, ...] = ("SUPERADMIN", "ADMIN", "MANAGER", "SUPERVISOR")


def may_edit_kind(user: User) -> bool:
    """Mijoz **turini** o'zgartirish huquqi: SUPERADMIN, ADMIN, MANAGER, SUPERVISOR.

    Ruxsat rol nomiga qarab (hujjatlashtirilgan qoida), panelning bo'lim huquqidan qat'i nazar —
    SUPERADMIN har doim oladi; qolganlari o'z kompaniyasidagi mijozlarnigina (quyidagi tekshiruv).
    """
    if is_superadmin(user):
        return True
    return role_value(user) in KIND_EDIT_ROLES


async def _account_for(
    session: AsyncSession, control: AsyncSession, customer: Customer
) -> tuple[Optional[CustomerAccount], Optional[CustomerCompanyLink]]:
    """Mijozning global hisobi: avval shu kompaniyadagi bog'lanish, keyin telefon bo'yicha zaxira.

    `customers.html` ro'yxati aynan shu tartibda ishlaydi — shakl bir xil bo'lishi uchun takrorlanadi.
    """
    account: Optional[CustomerAccount] = None
    link: Optional[CustomerCompanyLink] = None
    tid = tenancy.current_tenant_id()
    if tid is not None:
        link = (await control.execute(
            select(CustomerCompanyLink)
            .where(CustomerCompanyLink.tenant_id == tid,
                   CustomerCompanyLink.customer_id == customer.id)
            .order_by((CustomerCompanyLink.status == "ACTIVE").desc(), CustomerCompanyLink.id.desc())
        )).scalars().first()
        if link is not None:
            account = await control.get(CustomerAccount, link.account_id)
    if account is None and customer.phone_number:
        try:
            phone = mobile_service.normalize_phone(customer.phone_number)
            account = (await control.execute(
                select(CustomerAccount).where(CustomerAccount.phone == phone)
            )).scalar_one_or_none()
            if account is not None:
                link = (await control.execute(
                    select(CustomerCompanyLink)
                    .where(CustomerCompanyLink.tenant_id == (tid or 0),
                           CustomerCompanyLink.customer_id == customer.id)
                    .order_by((CustomerCompanyLink.status == "ACTIVE").desc(), CustomerCompanyLink.id.desc())
                )).scalars().first()
        except Exception:  # noqa: BLE001 — telefon formati noto'g'ri bo'lsa hisob yo'q
            account = None
    return account, link


async def ensure_account(
    session: AsyncSession, control: AsyncSession, customer: Customer
) -> Optional[CustomerAccount]:
    """Mijozning global hisobini topadi, yo'q bo'lsa ochadi (telefon bo'lsa).

    Korporativ qilish uchun hisob kerak — telefonsiz mijozga tur berib bo'lmaydi (panel xabar beradi).
    """
    account, _link = await _account_for(session, control, customer)
    if account is not None:
        return account
    if not customer.phone_number:
        return None
    tenant_id = tenancy.current_tenant_id()
    await mobile_service.ensure_account_and_link(
        customer.phone_number, tenant_id or 0, customer.id,
        customer_name=customer.name, kind="INDIVIDUAL",
    )
    await control.commit()
    account, _ = await _account_for(session, control, customer)
    return account


async def kind_editable(
    session: AsyncSession, control: AsyncSession, user: User, customer: Customer
) -> tuple[bool, str]:
    """Shu mijoz turini shu foydalanuvchi o'zgartira oladimi? (sabab bilan)"""
    if not may_edit_kind(user):
        return False, "Mijoz turini faqat SUPERADMIN, ADMIN, MANAGER yoki SUPERVISOR o'zgartiradi"
    if not _company_ok(user, customer.company_id):
        return False, "Mijoz boshqa kompaniyaniki"
    if customer.deleted_at is not None:
        return False, "Mijoz o'chirilgan"
    if not (customer.phone_number or "").strip():
        return False, "Korporativ qilish uchun mijozning telefon raqami kerak"
    return True, ""
