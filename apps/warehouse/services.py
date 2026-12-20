from datetime import date, datetime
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
    document_date: datetime | None = None,
    *,
    source_document_id: str | None = None,
    lot_cost: Decimal | None = None,
    lot_expiry: date | None = None,
) -> Stock:
    """Stock qoldig'ini o'zgartiradi va stock_movements tarixiga yozadi.

    Chaqiruvchi tomonda session.commit() qilinadi — bu funksiya
    sotuv/qaytarish bilan bitta tranzaksiyada ishlashi uchun commit qilmaydi.

    `document_date` — hujjat sanasi (1C backdating). Berilmasa (None) xatti-
    harakat avvalgidek: harakat `created_at` (hozir) bilan yoziladi.
    Qoldiq baribir joriy holatga qo'llanadi.

    Partiya (FIFO, faqat 1C o'chiq kompaniyada — `apps/warehouse/lots.py`): `source_document_id` — qaytarishda
    SOTUV raqami (partiya aynan o'sha sotuvdan qaytadi); `lot_cost` / `lot_expiry` — kirimda yangi partiyaning
    tannarxi va yaroqlilik sanasi (berilmasa tovar tannarxi). Shu chaqiruvning partiyadan olingan tannarxi
    `session.info["stock_lot_last_cost"]` da (partiya hisobi o'chiq — None).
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
            document_date=document_date,
        )
    )

    # PARTIYA (FIFO) — faqat 1C o'chiq kompaniyada. Chaqiruvchilar o'zgarmaydi.
    session.info["stock_lot_last_cost"] = await _apply_lots(
        session, product_id=product_id, warehouse_id=warehouse_id, delta=delta,
        movement_type=movement_type, document_type=document_type,
        document_id=document_id, note=note, document_date=document_date,
        stock_after=Decimal(stock.quantity), source_document_id=source_document_id,
        lot_cost=lot_cost, lot_expiry=lot_expiry,
    )
    return stock


#: Qaytarish / storno / chek tahririning musbat qismi — SOTUVDA olingan partiyalarga qaytadi
_RESTORE_TYPES = frozenset({MovementType.RETURN, MovementType.SALE_CANCEL, MovementType.SALE_EDIT})
#: Ko'chirishning chiqimi izlari shu yerda turadi — kirim tomoni manba partiyalarining tannarxini oladi
_TRANSFER_KEY = "stock_lot_transfer"


async def _apply_lots(
    session: AsyncSession, *, product_id: int, warehouse_id: int, delta: Decimal,
    movement_type: MovementType, document_type: str | None, document_id: str | None,
    note: str | None, document_date: datetime | None, stock_after: Decimal,
    source_document_id: str | None = None, lot_cost: Decimal | None = None,
    lot_expiry: date | None = None, lot_currency: tuple | None = None, lot_below: bool | None = None,
) -> Decimal | None:
    """Partiyalarni qoldiq o'zgarishiga moslashtiradi. Qaytadi: chiqimning tannarxi (kirimda 0, o'chiq — None).
    `lot_currency` — yangi partiya tannarxi boshqa valyutada kelgan bo'lsa (asl narx, kod, kurs; `lot_cost` so'mda).

    Tenglik: partiyalar yig'indisi = `max(qoldiq, 0)`. Chiqim — FIFO (qaytarishni bekor qilish — qaytarish qo'ygan
    partiyalardan); kirim — faqat minusni yopgandan ORTGAN qismi partiyaga tushadi: qaytarish / storno — sotuvda
    olingan partiyalarga, ko'chirish — manba partiyalari tannarxi bilan, qolgani — yangi partiya.
    """
    from apps.warehouse import lots as lot_svc

    delta = Decimal(delta or 0)
    if delta == 0:
        return None
    if not await lot_svc.enabled(session):
        return None

    doc = document_type or movement_type.value
    if delta < 0:
        if movement_type == MovementType.RETURN_CANCEL and document_id:
            total, moves = await lot_svc.take_back(
                session, product_id=product_id, warehouse_id=warehouse_id, quantity=-delta,
                return_document_id=document_id, document_type=doc, document_id=document_id, note=note)
        else:
            total, moves = await lot_svc.consume(
                session, product_id=product_id, warehouse_id=warehouse_id, quantity=-delta,
                document_type=doc, document_id=document_id, note=note,
                source_document_id=source_document_id)
        if movement_type == MovementType.TRANSFER_OUT and document_id:
            session.info.setdefault(_TRANSFER_KEY, {})[(document_id, product_id)] = moves
        return total

    # Kirim: faqat minusni yopgandan ORTGAN qismi partiyaga tushadi
    before = await lot_svc.lots_sum(session, product_id, warehouse_id)
    room = max(Decimal(stock_after), Decimal("0")) - before
    quantity = min(delta, room)
    if quantity <= 0:
        return Decimal("0")
    if movement_type in _RESTORE_TYPES:
        await lot_svc.restore(
            session, product_id=product_id, warehouse_id=warehouse_id, quantity=quantity,
            document_type=doc, document_id=document_id, note=note,
            source_document_id=source_document_id or document_id)
        return Decimal("0")
    template = (session.info.get(_TRANSFER_KEY, {}).pop((document_id, product_id), None)
                if movement_type == MovementType.TRANSFER_IN and document_id else None)
    cost = Decimal(lot_cost) if lot_cost is not None else await _fallback_cost(session, product_id)
    if template:
        await lot_svc.receive_like(
            session, product_id=product_id, warehouse_id=warehouse_id, quantity=quantity, template=template,
            fallback_cost=cost, document_type=doc, document_id=document_id, note=note)
        return Decimal("0")
    await lot_svc.receive(
        session, product_id=product_id, warehouse_id=warehouse_id, quantity=quantity,
        cost_price=cost, expiry_date=lot_expiry, received_at=document_date or datetime.now(),
        source=lot_svc.SOURCE_INCOME if movement_type == MovementType.INCOME else lot_svc.SOURCE_ADJUSTMENT,
        document_type=doc, document_id=document_id, note=note,
        currency=lot_currency if lot_cost is not None else None,
        allow_below_cost=lot_below,
    )
    return Decimal("0")


async def _fallback_cost(session: AsyncSession, product_id: int) -> Decimal:
    """Kirimda tannarx berilmasa — tovarning `cost_price` i."""
    from apps.product.models import Product

    value = (await session.execute(
        select(Product.cost_price).where(Product.id == product_id))).scalar_one_or_none()
    return Decimal(value or 0)
