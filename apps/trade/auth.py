"""Tashqi savdo (`/trade`) paneli — kirish va kompaniya turi.

Admin panel bilan BITTA sessiya cookie'si (`retail_admin_token`) ishlatiladi:
foydalanuvchi `/retail-admin/login` dan kiradi, keyin rol/kompaniya turiga qarab
`/trade` ga yo'naltiriladi. Bu modul faqat `DISTRIBUTION` kompaniyalarida ochiladi —
boshqa turlarda 404, shuning uchun mavjud modullarga ta'sir qilmaydi.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.company.business import DISTRIBUTION, NASIYASAVDA, business_context, normalize
from apps.company.models import Company
from apps.retail_admin.di import COOKIE_NAME
from apps.user.di import get_current_user
from apps.user.models import User
from config import tenancy
from config.database import get_async_session

LOGIN = "/retail-admin/login"


@dataclass
class TradeCtx:
    user: User
    tenant: object
    company: Optional[Company]
    biz: dict
    branch_id: Optional[int]


def _deny_login() -> HTTPException:
    return HTTPException(status_code=303, headers={"Location": LOGIN})


def _deny_business() -> HTTPException:
    return HTTPException(status_code=404, detail="Bu kompaniyada «Tashqi savdo» paneli yoqilmagan")


#: `/trade` paneli ochiladigan faoliyat turlari: tashqi savdo va nasiya savdo
TRADE_BUSINESS = (DISTRIBUTION, NASIYASAVDA)


def is_trade_business(value: str | None) -> bool:
    return normalize(value) in TRADE_BUSINESS


async def _company_row(session: AsyncSession, tid: int | None) -> Optional[Company]:
    if tid is not None:
        row = await session.get(Company, tid)
        if row is not None:
            return row
    return (await session.execute(select(Company).order_by(Company.id).limit(1))).scalar_one_or_none()


async def trade_ctx(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
) -> TradeCtx:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise _deny_login()
    try:
        user = await get_current_user(token, session)
    except Exception:  # noqa: BLE001 — yaroqsiz/eskirgan sessiya
        raise _deny_login()
    tid = tenancy.current_tenant_id()
    tenant = tenancy.cached_tenants().get(tid) if tid else None
    if tenant is None:
        raise _deny_business()
    btype = normalize(getattr(tenant, "business_type", None))
    company = await _company_row(session, tid)
    if not is_trade_business(btype) and not is_trade_business(getattr(company, "business_type", None)):
        raise _deny_business()
    return TradeCtx(user=user, tenant=tenant, company=company,
                    biz=business_context(tenant), branch_id=getattr(user, "branch_id", None))


async def trade_user(ctx: TradeCtx = Depends(trade_ctx)) -> User:
    return ctx.user


async def trade_ws_user(websocket, session: AsyncSession) -> Optional[User]:
    """WebSocket uchun cookie orqali foydalanuvchi; biznes turi tekshiriladi."""
    token = websocket.cookies.get(COOKIE_NAME)
    if not token:
        return None
    try:
        user = await get_current_user(token, session)
    except Exception:  # noqa: BLE001
        return None
    tid = tenancy.current_tenant_id()
    tenant = tenancy.cached_tenants().get(tid) if tid else None
    if tenant is None or normalize(getattr(tenant, "business_type", None)) not in TRADE_BUSINESS:
        return None
    return user
