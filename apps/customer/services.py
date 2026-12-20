"""Mijoz balansini yangilashning yagona joyi.

Balans ikki joyda turadi: eski `customers.balance` (faqat UZS, moslik
uchun saqlanadi) va `customer_balances` jadvali (dinamik multivalyuta).
Ikkalasi bir-biridan ajralib qolmasligi uchun har qanday o'zgarish shu
funksiya orqali qilinadi — sotuv, qaytarish va qarz to'lovi bir xil yo'ldan.
"""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer.models import Customer, CustomerBalance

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
