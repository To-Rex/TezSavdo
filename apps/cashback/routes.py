"""Kashbek — 1C va hisobot uchun o'qish API (`/api/v1/cashback`).

Bonus harakatlari (`customer_bonus_transactions`) sotuv/qaytarish/qarz to'lovi kabi ikki rejimda 1C ga yetadi:
- **push** — navbat `BONUS` (`apps/cashback/service.queue_for_1c`), worker yuboradi, `synced_to_1c=true`;
- **pull** — `GET /cashback/transactions?synced_to_1c=false`: 1C hali olmaganlari; javobdan keyin avtomatik
  `synced_to_1c=true` va navbatdagi PENDING yozuvi DONE (`mark_synced=false` — faqat ko'rish). Filial kesimida —
  `GET /branch-data/{kod}/cashback`.
Qoidalar — `GET /cashback/rules`. Hammasi faqat o'qish; kompaniya chegarasi mijoz orqali.
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from apps.base.scoping import is_superadmin
from apps.branch.models import Branch
from apps.cashback.models import KINDS, CashbackRule, CustomerBonusTransaction
from apps.cashback.schemas import BonusExpirySettings, BonusTransactionResponse, CashbackRuleResponse, CashbackSettingsResponse
from apps.cashback.service import bonus_payload, rule_applies_to
from apps.customer.models import Customer
from apps.product.models import Product
from apps.sale.models import Sale
from apps.sync.models import SyncDirection, SyncEntityType, SyncLog, SyncQueue, SyncStatus
from apps.user.di import get_current_user_by_token
from apps.user.models import User
from config.database import get_async_session
from config.limits import clamp_limit

router = APIRouter(prefix="/cashback", tags=["Cashback"])


def _company_customer_ids(user: User):
    return select(Customer.id).where(Customer.company_id == user.company_id).scalar_subquery()


def scope_bonus(query, user: User):
    """Kompaniya chegarasi — mijoz orqali (SUPERADMIN hammasini ko'radi)."""
    if is_superadmin(user):
        return query
    return query.where(CustomerBonusTransaction.customer_id.in_(_company_customer_ids(user)))


async def bonus_responses(session: AsyncSession, rows: list) -> list[BonusTransactionResponse]:
    """Javob 1C kodlari bilan: mijoz, sotuv, filial — xaritalar bilan, qatorlar bo'yicha so'rov yo'q."""
    if not rows:
        return []
    customers = {c.id: c for c in (await session.execute(
        select(Customer).where(Customer.id.in_({r.customer_id for r in rows})))).scalars().all()}
    sale_ids = {r.sale_id for r in rows if r.sale_id is not None}
    sales = {s.id: s for s in (await session.execute(select(Sale).where(Sale.id.in_(sale_ids)))).scalars().all()} if sale_ids else {}
    branch_ids = {s.branch_id for s in sales.values() if s.branch_id is not None}
    branches = dict((await session.execute(
        select(Branch.id, Branch.external_id).where(Branch.id.in_(branch_ids)))).all()) if branch_ids else {}
    from apps.cashback import expiry
    lots = await expiry.lots_by_tx(session, [r.id for r in rows if r.amount is not None and r.amount > 0])
    out = []
    for r in rows:
        sale = sales.get(r.sale_id) if r.sale_id is not None else None
        lot = lots.get(r.id)
        out.append(BonusTransactionResponse(**bonus_payload(
            r, customers.get(r.customer_id), sale, branches.get(sale.branch_id) if sale is not None else None,
            lot.expires_at if lot is not None else None)))
    return out


async def mark_bonus_pulled(session: AsyncSession, rows: list, current_user: User, *, label: str) -> None:
    """Pull rejimi: tortib olinganlar `synced_to_1c=true`, navbatdagi PENDING `BONUS` yozuvlari DONE, jurnalga
    bitta BONUS_PULL qatori. Javob avval tuzilgan bo'ladi — unda tortib olingan holat (false) qoladi."""
    ids = [r.id for r in rows]
    if not ids:
        return
    await session.execute(update(CustomerBonusTransaction).where(CustomerBonusTransaction.id.in_(ids)).values(synced_to_1c=True))
    queued = await session.execute(
        update(SyncQueue)
        .where(SyncQueue.entity_type == SyncEntityType.BONUS, SyncQueue.entity_id.in_(ids), SyncQueue.status == SyncStatus.PENDING)
        .values(status=SyncStatus.DONE, error=f"1C tortib oldi ({label})", processed_at=datetime.now())
    )
    session.add(SyncLog(
        entity_type="BONUS_PULL",
        entity_id=str(current_user.branch_id) if getattr(current_user, "branch_id", None) is not None else "all",
        direction=SyncDirection.TO_1C, status="DONE",
        message=f"1C tortib oldi ({current_user.username}): {len(ids)} kashbek harakati → synced_to_1c=true; "
                f"navbat: {queued.rowcount} yozuv DONE",
        company_id=current_user.company_id,
    ))
    await session.commit()


@router.get("/transactions", response_model=list[BonusTransactionResponse])
async def list_bonus_transactions(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    synced_to_1c: bool | None = Query(None, description="`false` — 1C hali olmagan harakatlar; `true` — olinganlar; berilmasa hammasi."),
    mark_synced: bool = Query(True, description="`synced_to_1c=false` bilan tortib olinganlar shu zahoti sinxronlangan deb belgilansin "
                                                "(keyingi so'rovda chiqmaydi, navbatdagi yozuvi DONE). `false` — faqat ko'rish."),
    customer_id: int | None = Query(None, description="Bitta mijozning harakatlari."),
    sale_id: int | None = Query(None, description="Bitta sotuvning harakatlari."),
    kind: str | None = Query(None, description="ACCRUAL | SPEND | EXPIRE | CORRECTION."),
    date_from: datetime | None = Query(None, description="created_at ≥ (ISO 8601)."),
    date_to: datetime | None = Query(None, description="created_at ≤ (ISO 8601)."),
    skip: int = 0,
    limit: int = Query(100, ge=1, le=1000),
):
    """Kashbek harakatlari (yangisi birinchi) — 1C pull rejimi: `synced_to_1c=false` bilan so'ralsa 1C hali
    olmaganlari qaytadi va avtomatik `synced_to_1c=true` bo'ladi (`mark_synced=false` bo'lmasa), navbatdagi
    `BONUS` yozuvi DONE — worker qayta yubormaydi. Sotuv (`GET /sales/`), qaytarish va qarz to'lovi bilan bir xil
    qoida. Faqat o'z kompaniyasi mijozlari."""
    limit = clamp_limit(limit)
    query = scope_bonus(select(CustomerBonusTransaction), current_user).order_by(CustomerBonusTransaction.id.desc())
    if synced_to_1c is not None:
        query = query.where(CustomerBonusTransaction.synced_to_1c == synced_to_1c)
    if customer_id is not None:
        query = query.where(CustomerBonusTransaction.customer_id == customer_id)
    if sale_id is not None:
        query = query.where(CustomerBonusTransaction.sale_id == sale_id)
    if kind:
        k = kind.strip().upper()
        if k not in KINDS:
            raise HTTPException(status_code=400, detail=f"kind must be one of {', '.join(KINDS)}")
        query = query.where(CustomerBonusTransaction.kind == k)
    if date_from is not None:
        query = query.where(CustomerBonusTransaction.created_at >= date_from)
    if date_to is not None:
        query = query.where(CustomerBonusTransaction.created_at <= date_to)
    rows = (await session.execute(query.offset(skip).limit(limit))).scalars().all()
    payload = await bonus_responses(session, rows)
    if synced_to_1c is False and mark_synced and rows:
        await mark_bonus_pulled(session, list(rows), current_user, label="cashback")
    return payload


@router.get("/transactions/{transaction_id}", response_model=BonusTransactionResponse)
async def get_bonus_transaction(
    transaction_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Bitta kashbek harakati (id yoki `external_id` emas — id). Faqat o'z kompaniyasi."""
    row = (await session.execute(scope_bonus(
        select(CustomerBonusTransaction).where(CustomerBonusTransaction.id == transaction_id), current_user))).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Bonus transaction not found")
    return (await bonus_responses(session, [row]))[0]


@router.get("/settings", response_model=CashbackSettingsResponse)
async def cashback_settings(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Kompaniyaning kashbek sozlamalari (faqat o'qish; admin panel «Kashbek» da o'zgartiriladi): bonus bilan to'lash
    (yoqilgan, chek ulushi) va **keshbek muddati** — muddatsiz / har bir keshbek olingan kunidan N kun-oy / davr
    oxirida kuyadi. Har kirimning aniq kuyish payti — `GET /cashback/transactions` → `expires_at`; kuyganda
    `EXPIRE` harakati keladi."""
    from datetime import timedelta

    from apps.cashback import expiry, payment as bonus_pay

    pay = await bonus_pay.settings(session, current_user.company_id)
    pol = await expiry.policy(session, current_user.company_id)
    bounds = expiry.period_bounds(pol, expiry.current_time())
    return CashbackSettingsResponse(
        bonus_pay_enabled=pay["enabled"], bonus_pay_max_percent=pay["max_percent"],
        expiry=BonusExpirySettings(
            **pol.as_dict(), since=pol.since if pol.active else None,
            period_start=datetime.combine(bounds[0], datetime.min.time()) if bounds else None,
            period_end=datetime.combine(bounds[1] + timedelta(days=1), datetime.min.time()) if bounds else None))


@router.get("/rules", response_model=list[CashbackRuleResponse])
async def list_cashback_rules(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    is_active: bool | None = Query(None, description="Faqat faol / nofaol qoidalar; berilmasa hammasi."),
    branch_id: int | None = Query(None, description="Shu filialga tegishli (yoki hamma filial uchun) qoidalar."),
    customer_kind: str | None = Query(None, description="INDIVIDUAL | CORPORATE — shu turga tegishli (ALL qoidalar ham) qoidalar; berilmasa hammasi."),
):
    """Kashbek qoidalari (admin panel «Kashbek» da yaratiladi) — 1C va hisobot uchun o'qish. Faqat o'z kompaniyasi
    (kompaniyasiz umumiy qoidalar ham)."""
    query = select(CashbackRule).where(CashbackRule.deleted_at.is_(None)).order_by(CashbackRule.id)
    if not is_superadmin(current_user):
        query = query.where((CashbackRule.company_id == current_user.company_id) | (CashbackRule.company_id.is_(None)))
    if is_active is not None:
        query = query.where(CashbackRule.is_active.is_(is_active))
    if branch_id is not None:
        query = query.where((CashbackRule.branch_id == branch_id) | (CashbackRule.branch_id.is_(None)))
    rules = (await session.execute(query)).scalars().all()
    if isinstance(customer_kind, str) and customer_kind.strip():
        ck = customer_kind.strip().upper()
        if ck not in ("INDIVIDUAL", "CORPORATE"):
            raise HTTPException(status_code=400, detail="customer_kind must be INDIVIDUAL or CORPORATE")
        rules = [r for r in rules if rule_applies_to(r, ck)]
    branch_ids = {r.branch_id for r in rules if r.branch_id is not None}
    product_ids = {r.product_id for r in rules if r.product_id is not None}
    branches = dict((await session.execute(select(Branch.id, Branch.external_id).where(Branch.id.in_(branch_ids)))).all()) if branch_ids else {}
    products = dict((await session.execute(select(Product.id, Product.external_id).where(Product.id.in_(product_ids)))).all()) if product_ids else {}
    return [CashbackRuleResponse(
        id=r.id, name=r.name, branch_id=r.branch_id, branch_external_id=branches.get(r.branch_id),
        scope=r.scope, customer_kind=(r.customer_kind or "ALL").upper(),
        category_id=r.category_id, product_id=r.product_id, product_external_id=products.get(r.product_id),
        min_qty=r.min_qty, min_amount=r.min_amount, percent=r.percent, fixed_amount=r.fixed_amount,
        starts_at=r.starts_at, ends_at=r.ends_at, is_active=r.is_active, created_at=r.created_at,
    ) for r in rules]
