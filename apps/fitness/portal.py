"""Fitnes mijoz kabineti (portal) — `FUNKSIONALLIK` §14.

**Mavjud mijoz API'si ustiga qurilgan:** kirish/parol `apps/customer/mobile_routes.py` orqali
(`account_by_token`, OTP), tenant sessiyasi `config.tenancy.tenant_session` bilan. Fitnes faqat
qo'shimcha o'qiydi.

**XAVFSIZLIK QOIDASI (§14):** `memberId` — faqat sessiyadan (hisob bog'langan kompaniya + telefon
bo'yicha `customers` qatori). So'rovdan HECH QACHON olinmaydi. Boshqa a'zo ko'rilmaydi.
Mijoz **abonement sotib ololmaydi** — faqat tarifga **so'rov** qoldiradi (`fitness_tariff_requests`).
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer import mobile_service
from apps.customer.control_models import CustomerCompanyLink
from apps.customer.mobile_routes import account_by_token
from apps.customer.models import Customer
from apps.fitness import service as fsvc
from apps.fitness.models import (
    AttendanceStatus, FitnessAttendance, FitnessFreeze, FitnessMember, FitnessSchedule, FitnessSession,
    FitnessSubscription, FitnessTariff, FitnessTariffRequest, FitnessTrainer, FitnessVisit, SessionStatus,
)
from config import tenancy
from config.database import get_control_session

router = APIRouter(prefix="/mobile", tags=["Customer Fitness"])

ZERO = Decimal("0")


async def _fit_member(
    company: str, authorization: Optional[str], control: AsyncSession
) -> tuple[Customer, FitnessMember, object]:
    """Sessiyadagi hisob + bog'langan kompaniyadagi mijoz + fitnes kartasi (bir xil telefon bo'yicha).

    Xato: `NOT_LINKED` (hisob bu kompaniyaga bog'lanmagan) yoki `FITNESS_UNAVAILABLE` (kompaniya fitnes emas).
    """
    account = await account_by_token(control, authorization)
    link = (await control.execute(
        select(CustomerCompanyLink)
        .where(CustomerCompanyLink.account_id == account.id,
               CustomerCompanyLink.status == "ACTIVE")
    )).scalars().all()
    if not link:
        raise _err("NOT_LINKED", "Hisob hech qaysi kompaniyaga ulanmagan", 403)
    tenant = tenancy.cached_tenants().get(link[0].tenant_id)
    if tenant is None:
        raise _err("NOT_LINKED", "Kompaniya topilmadi", 404)
    if (getattr(tenant, "business_type", None) or "RETAIL").upper() != "FITNESS":
        raise _err("FITNESS_UNAVAILABLE", "Bu kompaniya fitnes zal emas", 404)
    # Alohida ilova (`code`) berilgan bo'lsa — o'sha kompaniya
    chosen = link[0].tenant_id
    if company:
        row = (await control.execute(
            select(CustomerCompanyLink).where(
                CustomerCompanyLink.account_id == account.id,
                CustomerCompanyLink.status == "ACTIVE")
        )).scalars().all()
        ids = {r.tenant_id for r in row}
        t = next((x for x in tenancy.cached_tenants().values() if (x.slug or "") == company and x.id in ids), None)
        if t is not None:
            chosen = t.id
    async with tenancy.tenant_session(chosen) as session:
        customer = (await session.execute(
            select(Customer).where(
                Customer.deleted_at.is_(None),
                Customer.phone_number.like(f"%{account.phone[-9:]}%") if account.phone else Customer.id == -1,
            ).limit(1)
        )).scalar_one_or_none()
        if customer is None:
            raise _err("NOT_LINKED", "Bu kompaniyada mijoz yozuvi yo'q", 404)
        card = (await session.execute(
            select(FitnessMember).where(FitnessMember.customer_id == customer.id)
        )).scalar_one_or_none()
    card = card or FitnessMember(customer_id=customer.id)
    return customer, card, type("Ctx", (), {"tenant_id": chosen})()


def _err(code: str, message: str, status: int) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


class TariffRequestIn(BaseModel):
    tariff_id: int = Field(..., description="Tarif id")
    start_mode: str = Field("today", description="today | first_visit")
    phone: Optional[str] = Field(None, description="Aloqa uchun telefon")
    note: Optional[str] = Field(None, max_length=500)


class ProfileIn(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=200)
    phone_number: Optional[str] = Field(None, max_length=50)


def _sub_view(sub: FitnessSubscription, today: date) -> dict:
    status = fsvc.derived_status(sub, today)
    days_left = (sub.end_date - today).days if sub.end_date else None
    debt = max(ZERO, Decimal(sub.total_price or 0) - Decimal(sub.paid_amount or 0))
    return {
        "id": sub.id, "tariff_name": sub.tariff_name, "status": status,
        "start_date": sub.start_date.isoformat() if sub.start_date else None,
        "end_date": sub.end_date.isoformat() if sub.end_date else None,
        "days_left": days_left,
        "visits_left": sub.visits_left,
        "total_price": str(sub.total_price or 0),
        "paid_amount": str(sub.paid_amount or 0),
        "debt_amount": str(debt),
        "is_expiring": status == "active" and days_left is not None and days_left <= 3,
    }


@router.get("/fitness/home", tags=["Customer Fitness"])
async def portal_home(
    company: str = Query(default=""),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    control: AsyncSession = Depends(get_control_session),
):
    """Bosh sahifa: joriy abonement, qarz, tashriflar, keyingi dars (§14 `GET /my`)."""
    customer, card, ctx = await _fit_member(company, authorization, control)
    today = date.today()
    month_start = today.replace(day=1)
    async with tenancy.tenant_session(ctx.tenant_id) as session:
        subs = (await session.execute(
            select(FitnessSubscription).where(FitnessSubscription.customer_id == customer.id)
            .order_by(FitnessSubscription.created_at.desc()).limit(20)
        )).scalars().all()
        for s in subs:
            fsvc.refresh_status(s, today)
        active = next((s for s in subs if s.status.value in ("ACTIVE", "FROZEN")), None)
        debt = max(ZERO, -Decimal(customer.balance or 0))
        visits_month = (await session.execute(
            select(func.count(FitnessVisit.id)).where(
                FitnessVisit.customer_id == customer.id, FitnessVisit.is_cancelled.is_(False),
                FitnessVisit.checked_in_at >= datetime.combine(month_start, time.min))
        )).scalar() or 0
        last_visit = (await session.execute(
            select(func.max(FitnessVisit.checked_in_at)).where(
                FitnessVisit.customer_id == customer.id, FitnessVisit.is_cancelled.is_(False))
        )).scalar_one_or_none()
        in_gym = (await session.execute(
            select(func.count(FitnessVisit.id)).where(
                FitnessVisit.customer_id == customer.id, FitnessVisit.checked_out_at.is_(None),
                FitnessVisit.is_cancelled.is_(False))
        )).scalar() or 0
        nxt = (await session.execute(
            select(FitnessSession).where(
                FitnessSession.session_date >= today, FitnessSession.status == SessionStatus.SCHEDULED)
            .order_by(FitnessSession.session_date, FitnessSession.start_time).limit(1)
        )).scalar_one_or_none()
        trainer_name = None
        if nxt is not None:
            trainer_name = (await session.execute(
                select(FitnessTrainer.full_name).where(FitnessTrainer.id == nxt.trainer_id))).scalar_one_or_none()
    data = {
        "member": {"id": customer.id, "name": customer.name, "phone": customer.phone_number,
                   "gender": customer.gender, "card_uid": card.card_uid},
        "active": _sub_view(active, today) if active else None,
        "all_subscriptions": [_sub_view(s, today) for s in subs],
        "debt_total": str(debt),
        "visits_this_month": visits_month,
        "last_visit": last_visit.isoformat() if last_visit else None,
        "in_gym": bool(in_gym),
        "next_session": ({"id": nxt.id, "title": nxt.title,
                          "date": nxt.session_date.isoformat(),
                          "start_time": nxt.start_time.strftime("%H:%M"),
                          "trainer_name": trainer_name} if nxt else None),
    }
    return data


@router.get("/fitness/subscription", tags=["Customer Fitness"])
async def portal_subscriptions(
    company: str = Query(default=""),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    control: AsyncSession = Depends(get_control_session),
):
    """Mijozning hamma abonementlari (yangidan eskiga) — holati va qolgan kunlari bilan."""
    customer, _card, ctx = await _fit_member(company, authorization, control)
    today = date.today()
    async with tenancy.tenant_session(ctx.tenant_id) as session:
        subs = (await session.execute(
            select(FitnessSubscription).where(FitnessSubscription.customer_id == customer.id)
            .order_by(FitnessSubscription.created_at.desc())
        )).scalars().all()
        for s in subs:
            fsvc.refresh_status(s, today)
    return [_sub_view(s, today) for s in subs]


@router.get("/fitness/payments", tags=["Customer Fitness"])
async def portal_payments(
    company: str = Query(default=""),
    limit: int = Query(default=50, ge=1, le=100),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    control: AsyncSession = Depends(get_control_session),
):
    """To'lovlar tarixi — faqat o'zi (boshqaning chekini ko'rmaydi, §14)."""
    customer, _card, ctx = await _fit_member(company, authorization, control)
    from apps.sale.models import Payment, Sale, SaleStatus

    async with tenancy.tenant_session(ctx.tenant_id) as session:
        rows = (await session.execute(
            select(Sale, Payment)
            .join(Payment, Payment.sale_id == Sale.id)
            .where(Sale.customer_id == customer.id)
            .order_by(Sale.created_at.desc()).limit(limit)
        )).all()
    out = []
    for sale, payment in rows:
        out.append({
            "sale_id": sale.id, "external_id": sale.external_id,
            "amount": str(payment.amount), "method": str(getattr(payment.payment_type, "value", payment.payment_type)),
            "status": "paid" if sale.status == SaleStatus.COMPLETED else "cancelled",
            "created_at": sale.created_at.isoformat() if sale.created_at else None,
            "comment": sale.comment,
        })
    return out


@router.get("/fitness/visits", tags=["Customer Fitness"])
async def portal_visits(
    company: str = Query(default=""),
    limit: int = Query(default=100, ge=1, le=100),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    control: AsyncSession = Depends(get_control_session),
):
    """Tashriflar (maks 100, §14)."""
    customer, _card, ctx = await _fit_member(company, authorization, control)
    async with tenancy.tenant_session(ctx.tenant_id) as session:
        visits = (await session.execute(
            select(FitnessVisit).where(FitnessVisit.customer_id == customer.id,
                                       FitnessVisit.is_cancelled.is_(False))
            .order_by(FitnessVisit.checked_in_at.desc()).limit(limit)
        )).scalars().all()
    return [{"id": v.id, "checked_in_at": v.checked_in_at.isoformat(),
             "checked_out_at": v.checked_out_at.isoformat() if v.checked_out_at else None,
             "result": v.result.value, "visit_deducted": v.visit_deducted} for v in visits]


@router.get("/fitness/freezes", tags=["Customer Fitness"])
async def portal_freezes(
    company: str = Query(default=""),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    control: AsyncSession = Depends(get_control_session),
):
    customer, _card, ctx = await _fit_member(company, authorization, control)
    async with tenancy.tenant_session(ctx.tenant_id) as session:
        subs = select(FitnessSubscription.id).where(FitnessSubscription.customer_id == customer.id)
        rows = (await session.execute(
            select(FitnessFreeze).where(FitnessFreeze.subscription_id.in_(subs))
            .order_by(FitnessFreeze.start_date.desc())
        )).scalars().all()
    return [{"id": f.id, "start_date": f.start_date.isoformat(),
             "end_date": f.end_date.isoformat() if f.end_date else None,
             "days": f.days, "applied_days": f.applied_days, "reason": f.reason,
             "ended_at": f.ended_at.isoformat() if f.ended_at else None} for f in rows]


@router.get("/fitness/tariffs", tags=["Customer Fitness"])
async def portal_tariffs(
    company: str = Query(default=""),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    control: AsyncSession = Depends(get_control_session),
):
    """Faol tariflar (narxlar)."""
    _customer, _card, ctx = await _fit_member(company, authorization, control)
    async with tenancy.tenant_session(ctx.tenant_id) as session:
        rows = (await session.execute(
            select(FitnessTariff).where(FitnessTariff.is_active.is_(True)).order_by(FitnessTariff.price)
        )).scalars().all()
    return [{"id": t.id, "name": t.name, "price": str(t.price), "duration_days": t.duration_days,
             "visits_limit": t.visits_limit, "type": t.type.value,
             "allowed_from": t.allowed_from.strftime("%H:%M") if t.allowed_from else None,
             "allowed_to": t.allowed_to.strftime("%H:%M") if t.allowed_to else None} for t in rows]


@router.get("/fitness/schedule", tags=["Customer Fitness"])
async def portal_schedule(
    company: str = Query(default=""),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    control: AsyncSession = Depends(get_control_session),
):
    """Yaqin 14 kun darslar + qatnashayotganmi (§14)."""
    customer, _card, ctx = await _fit_member(company, authorization, control)
    today = date.today()
    end = today + timedelta(days=14)
    async with tenancy.tenant_session(ctx.tenant_id) as session:
        rows = (await session.execute(
            select(FitnessSession, FitnessTrainer.full_name)
            .join(FitnessTrainer, FitnessTrainer.id == FitnessSession.trainer_id)
            .where(FitnessSession.session_date >= today, FitnessSession.session_date <= end,
                   FitnessSession.status == SessionStatus.SCHEDULED)
            .order_by(FitnessSession.session_date, FitnessSession.start_time)
        )).all()
        enrolled = {
            a.session_id for a in (await session.execute(
                select(FitnessAttendance).where(FitnessAttendance.customer_id == customer.id)
            )).scalars().all()
        }
    return [{"id": s.id, "title": s.title, "date": s.session_date.isoformat(),
             "start_time": s.start_time.strftime("%H:%M"), "duration_min": s.duration_min,
             "capacity": s.capacity, "trainer_name": name, "enrolled": s.id in enrolled}
            for s, name in rows]


@router.get("/fitness/trainers", tags=["Customer Fitness"])
async def portal_trainers(
    company: str = Query(default=""),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    control: AsyncSession = Depends(get_control_session),
):
    _customer, _card, ctx = await _fit_member(company, authorization, control)
    async with tenancy.tenant_session(ctx.tenant_id) as session:
        rows = (await session.execute(
            select(FitnessTrainer).where(FitnessTrainer.is_active.is_(True)).order_by(FitnessTrainer.full_name)
        )).scalars().all()
    return [{"id": t.id, "full_name": t.full_name, "specialty": t.specialty} for t in rows]


@router.post("/fitness/tariff-request", status_code=201, tags=["Customer Fitness"])
async def portal_tariff_request(
    data: TariffRequestIn,
    company: str = Query(default=""),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    control: AsyncSession = Depends(get_control_session),
):
    """Tarifga SO'ROV qoldiradi — abonement YARATILMAYDI (§14, §2).

    Resepshn nav'ida ko'rinadi (`fitness_tariff_requests`); faollashtirish va to'lov kassada.
    """
    customer, _card, ctx = await _fit_member(company, authorization, control)
    async with tenancy.tenant_session(ctx.tenant_id) as session:
        tariff = (await session.execute(
            select(FitnessTariff).where(FitnessTariff.id == data.tariff_id,
                                        FitnessTariff.is_active.is_(True))
        )).scalar_one_or_none()
        if tariff is None:
            raise _err("not_found", "Tarif topilmadi", 404)
        if data.start_mode not in ("today", "first_visit"):
            raise _err("validation_error", "start_mode: today yoki first_visit", 400)
        # takroriy so'rov (kutilayotgan) bo'lmasin
        exists = (await session.execute(
            select(FitnessTariffRequest.id).where(
                FitnessTariffRequest.customer_id == customer.id,
                FitnessTariffRequest.tariff_id == tariff.id,
                FitnessTariffRequest.status == "NEW")
        )).scalar_one_or_none()
        if exists is not None:
            raise _err("already_requested", "Bu tarif bo'yicha so'rov allaqachon yuborilgan", 409)
        row = FitnessTariffRequest(
            customer_id=customer.id, customer_name=customer.name, tariff_id=tariff.id,
            tariff_name=tariff.name, start_mode=data.start_mode,
            phone=(data.phone or customer.phone_number), note=data.note,
        )
        session.add(row)
        await session.commit()
        return {"request_id": row.id, "status": "NEW"}


@router.patch("/fitness/profile", tags=["Customer Fitness"])
async def portal_profile(
    data: ProfileIn,
    company: str = Query(default=""),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    control: AsyncSession = Depends(get_control_session),
):
    """Faqat ism va telefon (§14) — qolgan maydonlar (jinsi, tug'ilgan sana, karta, trener) tegmaydi."""
    customer, _card, ctx = await _fit_member(company, authorization, control)
    async with tenancy.tenant_session(ctx.tenant_id) as session:
        obj = await session.get(Customer, customer.id)
        if data.name:
            obj.name = data.name.strip()
        if data.phone_number:
            obj.phone_number = data.phone_number.strip()
        await session.commit()
        return {"id": obj.id, "name": obj.name, "phone": obj.phone_number}
