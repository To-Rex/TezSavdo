"""Mijoz balansini yangilashning yagona joyi.

Balans ikki joyda turadi: eski `customers.balance` (faqat UZS, moslik
uchun saqlanadi) va `customer_balances` jadvali (dinamik multivalyuta).
Ikkalasi bir-biridan ajralib qolmasligi uchun har qanday o'zgarish shu
funksiya orqali qilinadi — sotuv, qaytarish va qarz to'lovi bir xil yo'ldan.
"""

import json
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer.models import (
    Customer, CustomerBalance, CustomerTransaction, CustomerTransactionType,
)
from apps.sale.models import Cashbox
from apps.sync import gate
from apps.sync.models import SyncEntityType, SyncOperation, SyncQueue, SyncStatus

DEFAULT_CURRENCY = "UZS"


async def apply_customer_balance(
    session: AsyncSession,
    customer: Customer,
    delta: Decimal,
    currency: str | None = None,
) -> None:
    """Mijoz balansini `delta` ga o'zgartiradi (musbat — qarz kamayadi).

    UZS uchun eski `balance` maydoni ham yangilanadi, shu bilan birga
    valyuta bo'yicha `customer_balances` qatori ham (yo'q bo'lsa yaratiladi).
    """
    code = (currency or DEFAULT_CURRENCY).strip().upper() or DEFAULT_CURRENCY
    delta = Decimal(delta)

    if code == DEFAULT_CURRENCY:
        customer.balance = Decimal(customer.balance) + delta
    else:
        # Boshqa valyutadagi balans faqat `customer_balances` da — mijoz qatorining o'zi o'zgarmaydi. Kassa mijozlarni
        # `updated_at` bo'yicha (delta) yangilaydi: belgi qo'yilmasa dollar qarzi kassaga yetib bormasdi.
        customer.updated_at = datetime.now()

    row = (await session.execute(
        select(CustomerBalance).where(
            CustomerBalance.customer_id == customer.id,
            CustomerBalance.currency == code,
        ).with_for_update()
    )).scalar_one_or_none()

    if row is None:
        session.add(
            CustomerBalance(customer_id=customer.id, currency=code, amount=delta)
        )
    else:
        row.amount = Decimal(row.amount) + delta


def tx_balance_delta(tx_type: CustomerTransactionType, amount: Decimal) -> Decimal:
    # SALE — qarz oshadi (balans kamayadi), PAYMENT/RETURN/BONUS — balans oshadi
    if tx_type == CustomerTransactionType.SALE:
        return -amount
    if tx_type in (
        CustomerTransactionType.PAYMENT,
        CustomerTransactionType.RETURN,
        CustomerTransactionType.BONUS,
    ):
        return amount
    return amount  # CORRECTION: ishorasi bilan beriladi


async def cashbox_external_id(
    session: AsyncSession, cashbox_id: int | None
) -> str | None:
    if cashbox_id is None:
        return None
    row = (await session.execute(
        select(Cashbox.external_id).where(Cashbox.id == cashbox_id)
    )).first()
    return row[0] if row else None


async def record_customer_transaction(
    session: AsyncSession,
    customer: Customer,
    *,
    transaction_type: CustomerTransactionType,
    amount: Decimal,
    currency: str | None = None,
    company_id: int | None = None,
    **fields,
) -> CustomerTransaction:
    """Mijoz tranzaksiyasini yozishning yagona yo'li (kassa API va admin panel).

    Tranzaksiya qatori + balans (eski UZS `balance` va multivalyuta jadvali)
    + qarz to'lovi (PAYMENT) bo'lsa 1C navbati — hamma yo'l bir xil.
    `fields` — `cashbox_id`, `payment_type`, `note`, `sale_id` kabi ixtiyoriy
    ustunlar. Chaqiruvchi `session.commit()` qiladi.
    """
    code = (currency or DEFAULT_CURRENCY).strip().upper() or DEFAULT_CURRENCY
    transaction = CustomerTransaction(
        customer_id=customer.id, transaction_type=transaction_type,
        amount=amount, currency=code, **fields,
    )
    session.add(transaction)
    await apply_customer_balance(
        session, customer, tx_balance_delta(transaction_type, amount), code
    )
    await session.flush()

    # Qarz to'lovi 1C ga ham yetkaziladi (sotuv/qaytarish kabi) — 1C yoqilgan bo'lsa
    if (transaction_type == CustomerTransactionType.PAYMENT
            and await gate.may_enqueue(session, customer.company_id)):
        cashbox_code = await cashbox_external_id(session, transaction.cashbox_id)
        session.add(
            SyncQueue(
                entity_type=SyncEntityType.PAYMENT,
                entity_id=transaction.id,
                external_id=f"TX-{transaction.id}",
                operation=SyncOperation.CREATE,
                payload=json.dumps(
                    {
                        "external_id": f"TX-{transaction.id}",
                        "customer_id": customer.id,
                        "customer_external_id": customer.external_id,
                        "amount": str(transaction.amount),
                        "currency": transaction.currency,
                        "payment_type": transaction.payment_type,
                        "cashbox_id": transaction.cashbox_id,
                        "cashbox_external_id": cashbox_code,
                        "note": transaction.note,
                        "paid_at": transaction.created_at.isoformat()
                        if transaction.created_at
                        else None,
                        # Qarz boshqa valyutada to'langanda (faqat shunda): kassaga amalda tushgan pul
                        **({"received_currency": transaction.received_currency,
                            "received_amount": str(Decimal(transaction.received_amount).quantize(Decimal("0.01"))),
                            "received_rate": (format(transaction.received_rate.normalize(), "f")
                                              if transaction.received_rate is not None else None)}
                           if getattr(transaction, "received_currency", None) else {}),
                    },
                    ensure_ascii=False,
                ),
                status=SyncStatus.PENDING,
                company_id=customer.company_id or company_id,
            )
        )
    return transaction


# ---------- Idempotentlik (POST /customers/transactions) ----------
# Kalit — klient yuboradi (`Idempotency-Key` sarlavhasi yoki tanadagi `idempotency_key`),
# tenant ichida unikal. Bir kalit + bir xil tana → avvalgi natija (ikkinchi pul yozuvi yo'q);
# bir kalit + boshqa tana → 409. Kalit tranzaksiya qatori bilan birga saqlanadi — yozuvlar
# o'chirilmaydi, demak muddati yo'q: istalgan vaqtda qayta so'rab natijani olish mumkin.
IDEMPOTENCY_KEY_MAX = 100


def normalize_idempotency_key(value) -> str | None:
    """Kalit matni: bo'sh → None; 1–100 belgi, chetidagi bo'shliqlar olib tashlanadi."""
    key = str(value or "").strip()
    if not key:
        return None
    if len(key) > IDEMPOTENCY_KEY_MAX:
        raise ValueError("Idempotency-Key invalid: too long")
    return key


def transaction_fingerprint(**fields) -> str:
    """So'rov tanasining izi (sha256). Summa 2 xona kasrga tenglashtiriladi, valyuta katta harfda —
    `40000` va `40000.00` bir xil so'rov hisoblanadi; `note`/`cashbox_id` kabi maydonlar ham kiradi."""
    import hashlib

    canon: dict = {}
    for name, value in sorted(fields.items()):
        if isinstance(value, Decimal):
            value = str(value.quantize(Decimal("0.01")))
        elif hasattr(value, "value"):  # Enum
            value = value.value
        elif name == "currency":
            value = (str(value or DEFAULT_CURRENCY).strip().upper() or DEFAULT_CURRENCY)
        canon[name] = value
    return hashlib.sha256(json.dumps(canon, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


async def find_transaction_by_key(session: AsyncSession, key: str) -> CustomerTransaction | None:
    return (await session.execute(
        select(CustomerTransaction).where(CustomerTransaction.idempotency_key == key)
    )).scalar_one_or_none()


async def customer_balance_in(session: AsyncSession, customer: Customer, currency: str | None) -> Decimal:
    """Mijozning shu valyutadagi joriy balansi (UZS — `customers.balance`; boshqasi — `customer_balances`).
    Ishora: musbat — mijoz haqdor (avans), manfiy — mijoz qarzdor."""
    code = (currency or DEFAULT_CURRENCY).strip().upper() or DEFAULT_CURRENCY
    if code == DEFAULT_CURRENCY:
        return Decimal(customer.balance or 0)
    amount = await session.scalar(
        select(CustomerBalance.amount).where(
            CustomerBalance.customer_id == customer.id, CustomerBalance.currency == code,
        )
    )
    return Decimal(amount or 0)
