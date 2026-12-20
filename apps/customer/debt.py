"""Qarz undirish (PAYMENT) qoidalari — MX Food B01/B02 (2026-11-06 so'rovi).

Bu yerdagi tekshiruvlar faqat **qarz undirish** semantikasiga tegishli: kassa API (`POST /customers/transactions`)
va admin panel («Tranzaksiya qo'shish») orqali yoziladigan `PAYMENT`. Sotuv paytidagi ichki `POS to'lov` yozuvi
(`create_sale_idempotent`), qaytarish (`RETURN`), bonus, tuzatish va 1C balans surati bu qoidalarga tegmaydi —
ular `apply_customer_balance` / `record_customer_transaction` ni avvalgidek chaqiradi.

**Balans ishorasi** (`customers.balance`, `customer_balances.amount`): musbat — mijoz haqdor (avans), manfiy —
mijoz qarzdor. Shu valyutadagi qolgan qarz: `outstanding = max(−balance, 0)`. Boshqa valyuta qarzi hisobga
qo'shilmaydi (UZS to'lovi faqat UZS qarzini yopadi).

Qoidalar (B01): undirish avans yaratmasin —
  qarz 100 000, to'lov 60 000 → qabul (qarz 40 000); 100 000 → qabul (0); 100 000.01 → rad (`DEBT_EXCEEDED`, 409);
  qarz 0 yoki mijoz haqdor → rad (`NO_OUTSTANDING_DEBT`, 409); nol/manfiy/2 xonadan ortiq kasr → rad
  (`AMOUNT_INVALID`, 422). Tekshiruv mijoz qatori `FOR UPDATE` qulfi ostida, yozuv bilan bitta tranzaksiyada —
  parallel ikki undirish (70 000 + 60 000, qarz 100 000) dan faqat bittasi o'tadi.

Hisob (B02): to'lov tushgan kassa (`cashbox_id`) mavjud, o'chirilmagan va **faol** bo'lsin; kassaning turi
(`cashboxes.type`: CASH/CARD/TRANSFER/OTHER) — hisobning haqiqati: `payment_type` yuborilmasa kassa turidan olinadi,
yuborilsa mos kelishi shart (`PAYMENT_TYPE_MISMATCH`, 400). Turi belgilanmagan (legacy `type: null`) kassada
`payment_type` kelgan ko'rinishida qoladi (null ham mumkin — ledgerda «noma'lum hisob», CASH deb taxmin qilinmaydi).
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer.models import Customer
from apps.customer.services import DEFAULT_CURRENCY, customer_balance_in
from apps.sale.models import CASHBOX_TYPES, Cashbox

Q2 = Decimal("0.01")
UNKNOWN_ACCOUNT = "UNKNOWN"     # ledger/hisobot: hisobi aniqlanmagan (legacy) undirish — alohida, CASH emas


def money_str(value: Decimal) -> str:
    return str(Decimal(value).quantize(Q2))


def _err(status: int, code: str, message: str, **details) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message,
                                                      "details": {k: v for k, v in details.items() if v is not None}})


def normalize_currency(currency: str | None) -> str:
    return (currency or DEFAULT_CURRENCY).strip().upper() or DEFAULT_CURRENCY


def collection_amount(amount) -> Decimal:
    """Undirish summasi: musbat, ko'pi bilan 2 xona kasr (0.25 mumkin, 0.005 — yo'q). Aks holda 422 AMOUNT_INVALID."""
    try:
        value = Decimal(str(amount))
    except (InvalidOperation, ValueError, TypeError):
        raise _err(422, "AMOUNT_INVALID", "To'lov summasi noto'g'ri.", requested_amount=str(amount))
    if not value.is_finite() or value <= 0:
        raise _err(422, "AMOUNT_INVALID", "To'lov summasi musbat bo'lishi kerak.", requested_amount=str(amount))
    if value != value.quantize(Q2):
        raise _err(422, "AMOUNT_INVALID", "To'lov summasi ko'pi bilan 2 xona kasr bilan bo'lsin.", requested_amount=str(amount))
    return value.quantize(Q2)


async def outstanding_debt(session: AsyncSession, customer: Customer, currency: str | None) -> Decimal:
    """Mijozning shu valyutadagi qolgan qarzi = max(−balans, 0)."""
    balance = await customer_balance_in(session, customer, currency)
    return max(Decimal("0"), -Decimal(balance)).quantize(Q2)


async def check_debt_collection(session: AsyncSession, customer: Customer, amount: Decimal, currency: str | None) -> Decimal:
    """Undirish qolgan qarzdan oshmasin. Chaqiruvchi mijoz qatorini `FOR UPDATE` bilan o'qigan bo'lishi kerak —
    parallel so'rovlar navbat bilan, yangilangan balans asosida tekshiriladi. Qaytaradi: tekshiruvdagi qarz."""
    code = normalize_currency(currency)
    amount = collection_amount(amount)
    debt = await outstanding_debt(session, customer, code)
    if debt <= 0:
        raise _err(409, "NO_OUTSTANDING_DEBT", "Mijozning bu valyutada qarzi yo'q — undirish qabul qilinmaydi.",
                   outstanding_debt=money_str(debt), requested_amount=money_str(amount), currency=code)
    if amount > debt:
        raise _err(409, "DEBT_EXCEEDED", f"To'lov ({money_str(amount)}) qolgan qarzdan ({money_str(debt)}) katta.",
                   outstanding_debt=money_str(debt), requested_amount=money_str(amount), currency=code)
    return debt


async def resolve_payment_account(session: AsyncSession, cashbox_id: int | None, payment_type: str | None,
                                  ) -> tuple[int | None, str | None]:
    """Hisob haqiqati (B02): (cashbox_id, canonical payment_type).

    Kassa berilgan bo'lsa — o'chirilmagan va faol; turi bo'lsa `payment_type` undan olinadi yoki mos kelishi
    tekshiriladi. Kassa yo'q (eski kassasiz so'rov) — `payment_type` kelgan ko'rinishida (katta harf) qaytadi."""
    ptype = (payment_type or "").strip().upper() or None
    if cashbox_id is None:
        return None, ptype
    cashbox = (await session.execute(
        select(Cashbox).where(Cashbox.id == cashbox_id, Cashbox.deleted_at.is_(None))
    )).scalar_one_or_none()
    if cashbox is None:
        raise HTTPException(status_code=400, detail=f"Cashboxes not found: [{cashbox_id}]")
    if not cashbox.is_active:
        raise HTTPException(status_code=400, detail=f"cashbox {cashbox.id} ({cashbox.name}) is inactive")
    box_type = (cashbox.type or "").strip().upper() or None
    if box_type in CASHBOX_TYPES:
        if ptype is not None and ptype != box_type:
            raise HTTPException(
                status_code=400,
                detail=f"payment_type {ptype} does not match cashbox {cashbox.id} ({cashbox.name}) type {box_type}",
            )
        return cashbox.id, box_type
    return cashbox.id, ptype
