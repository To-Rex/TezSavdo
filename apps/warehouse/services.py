from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.warehouse.models import MovementType, Stock, StockMovement


async def apply_stock_change(
    session: AsyncSession,
    product_id: int,
    warehouse_id: int,
    delta: Decimal,
    movement_type: MovementType,
    document_type: str | None = None,
    document_id: str | None = None,
    note: str | None = None,
) -> Stock:
    """Stock qoldig'ini o'zgartiradi va stock_movements tarixiga yozadi.

    Chaqiruvchi tomonda session.commit() qilinadi — bu funksiya
    sotuv/qaytarish bilan bitta tranzaksiyada ishlashi uchun commit qilmaydi.
    """
    result = await session.execute(
        select(Stock)
        .where(Stock.product_id == product_id, Stock.warehouse_id == warehouse_id)
        .with_for_update()
    )
    stock = result.scalar_one_or_none()
    if stock is None:
        stock = Stock(
            product_id=product_id,
            warehouse_id=warehouse_id,
            quantity=Decimal("0"),
        )
        session.add(stock)
        await session.flush()

    stock.quantity = Decimal(stock.quantity) + delta

    session.add(
        StockMovement(
            product_id=product_id,
            warehouse_id=warehouse_id,
            quantity=delta,
            movement_type=movement_type,
            document_type=document_type,
            document_id=document_id,
            note=note,
        )
    )
    return stock
