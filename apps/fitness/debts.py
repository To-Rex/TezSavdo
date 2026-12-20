"""Fitnes: a'zo qarzini to'lash (egasining talabi, 2026-12-03).

Qarz abonement sotuvidan (`DEBT` to'lov qatori) mijoz balansida turadi. To'lash — MAVJUD qarz undirish yo'li
(`apps/customer/debt.py` qoidalari B01/B02 + `record_customer_transaction`): summa qolgan qarzdan oshmaydi,
kassa faol, to'lov turi kassa turidan, balans va 1C navbati avvalgidek — fitnes alohida qarz hisobi yuritmaydi.
Fitnesga xos yagona narsa: to'lov **ochiq kassa smenasiga** bog'lanadi (`customer_transactions.cash_shift_id`),
shuning uchun smenaning kutilgan naqdi to'g'ri chiqadi.

Commit qilmaydi — chaqiruvchi commit qiladi. Xato — `fsvc.FitnessError` (sabab odam tilida).
"""
from __future__ import annotations

from decimal import Decimal
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer.models import Customer, CustomerTransaction, CustomerTransactionType
from apps.fitness.models import FitnessShift
from apps.fitness.service import FitnessError

#: kassa nomidan to'lov turini taxmin qilish (kassada `type` yozilmagan eski yozuvlar uchun)
_CARD_WORDS = ("click", "payme", "uzum", "humo", "uzcard", "karta", "card", "terminal", "visa", "master")
_TRANSFER_WORDS = ("перечис", "o'tkaz", "otkaz", "transfer", "bank")


def guess_type(name: str) -> str:
    low = (name or "").lower()
    if any(w in low for w in _CARD_WORDS):
        return "CARD"
    if any(w in low for w in _TRANSFER_WORDS):
        return "TRANSFER"
    return "CASH"


async def pay_debt(session: AsyncSession, *, customer_id: int, amount, cashbox_id: Optional[int],
                   shift: Optional[FitnessShift], user, note: str = "") -> CustomerTransaction:
    """Qarzdan to'lov. Mijoz qatori `FOR UPDATE` bilan o'qiladi (parallel to'lovlar navbat bilan)."""
    from apps.base.errors import explain
    from apps.customer import debt
    from apps.customer.services import record_customer_transaction
    from apps.sale.models import Cashbox

    if shift is None or not shift.is_open:
        raise FitnessError("shift_required", "Qarz to'lovi faqat ochiq smenada — kassada smena oching", 409)
    if not cashbox_id:
        raise FitnessError("cashbox_required", "Pul tushgan kassani tanlang", 400)
    customer = (await session.execute(
        select(Customer).where(Customer.id == customer_id, Customer.deleted_at.is_(None)).with_for_update()
    )).scalar_one_or_none()
    if customer is None:
        raise FitnessError("not_found", "A'zo topilmadi", 404)
    try:
        value = debt.collection_amount(amount)
        box_id, ptype = await debt.resolve_payment_account(session, int(cashbox_id), None)
        await debt.check_debt_collection(session, customer, value, None)
    except HTTPException as e:
        raise FitnessError("debt_rejected", explain(e.detail, e.status_code)[0], e.status_code) from e
    if not ptype:
        name = (await session.execute(select(Cashbox.name).where(Cashbox.id == box_id))).scalar_one_or_none()
        ptype = guess_type(name or "")
    who = getattr(user, "username", None) or "admin"
    tx = await record_customer_transaction(
        session, customer, transaction_type=CustomerTransactionType.PAYMENT, amount=value,
        note=(note or "").strip()[:300] or f"Fitnes: qarz to'lovi ({who})",
        company_id=getattr(user, "company_id", None),
        cashbox_id=box_id, payment_type=ptype, cashier_id=getattr(user, "id", None),
    )
    tx.cash_shift_id = shift.id
    await session.flush()
    return tx


async def shift_debt_totals(session: AsyncSession, shift_id: int) -> tuple[Decimal, Decimal]:
    """Smenadagi qarz to'lovlari: (naqd, jami). Naqd — smenaning kutilgan naqdiga qo'shiladi."""
    rows = (await session.execute(
        select(CustomerTransaction.payment_type, func.coalesce(func.sum(CustomerTransaction.amount), 0))
        .where(CustomerTransaction.cash_shift_id == shift_id,
               CustomerTransaction.transaction_type == CustomerTransactionType.PAYMENT,
               CustomerTransaction.deleted_at.is_(None))
        .group_by(CustomerTransaction.payment_type))).all()
    cash = sum((Decimal(total) for ptype, total in rows if str(ptype or "CASH").upper() == "CASH"), Decimal("0"))
    every = sum((Decimal(total) for _ptype, total in rows), Decimal("0"))
    return cash, every


async def recent_payments(session: AsyncSession, customer_id: int, limit: int = 10) -> list[CustomerTransaction]:
    return list((await session.execute(
        select(CustomerTransaction)
        .where(CustomerTransaction.customer_id == customer_id,
               CustomerTransaction.transaction_type == CustomerTransactionType.PAYMENT,
               CustomerTransaction.deleted_at.is_(None))
        .order_by(CustomerTransaction.created_at.desc(), CustomerTransaction.id.desc()).limit(limit))).scalars().all())
