"""Oshxona xizmatlari: ko'rinish doirasi, stol bandligi, buyurtma hayoti.

Funksiyalar commit qilmaydi — chaqiruvchi (route) commit qiladi. Hisobni yopish
`create_sale_idempotent` ga tayanadi: qoldiq, mijoz qarzi, fiskal va 1C navbati
sotuvning yagona yo'li bilan ketadi — oshxona o'z hisob-kitobini yuritmaydi.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Iterable, Optional

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from apps.base.scoping import company_branch_ids, is_superadmin
from apps.branch.models import Branch
from apps.customer.models import Customer
from apps.kitchen.models import (
    KitchenHall, KitchenItemStatus, KitchenOrder, KitchenOrderItem, KitchenOrderStatus, KitchenTable,
)
from apps.kitchen.schemas import (
    MapHall, MapResponse, OrderBrief, OrderClose, OrderItemCreate, OrderItemResponse, OrderOpen,
    OrderResponse, QueueItem, TableResponse,
)
from apps.product.models import Product
from apps.sale.models import PaymentType, Sale
from apps.sale.schemas import PaymentCreate, SaleCreate, SaleItemCreate
from apps.sale.services import create_sale_idempotent, get_sale_by_external_id
from apps.user.models import User, UserType

OPEN = KitchenOrderStatus.OPEN
PENDING_ITEM_STATUSES = (KitchenItemStatus.NEW, KitchenItemStatus.COOKING, KitchenItemStatus.READY)
_CENT = Decimal("0.01")


def display_name(user: User | None) -> str | None:
    if user is None:
        return None
    full = " ".join(p for p in (getattr(user, "first_name", None), getattr(user, "last_name", None)) if p).strip()
    return full or getattr(user, "username", None) or None


def _q2(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(_CENT)


# ---------- ko'rinish doirasi ----------
def _company_cond(model, user: User):
    return (model.company_id == user.company_id) | model.company_id.is_(None)


def hall_scope(query, user: User):
    """Xonalar: o'z kompaniyasi; filialga biriktirilgan xodimga o'z filiali (va umumiy) xonalari."""
    if is_superadmin(user):
        return query
    query = query.where(_company_cond(KitchenHall, user))
    if user.branch_id is not None:
        query = query.where((KitchenHall.branch_id == user.branch_id) | KitchenHall.branch_id.is_(None))
    return query


def table_scope(query, user: User):
    """Stollar — xonasi orqali (xona ko'rinsa, stoli ham)."""
    if is_superadmin(user):
        return query
    halls = hall_scope(select(KitchenHall.id).where(KitchenHall.deleted_at.is_(None)), user).scalar_subquery()
    return query.where(KitchenTable.hall_id.in_(halls))


def order_scope(query, user: User):
    """Buyurtmalar: o'z kompaniyasi; filialli xodimga o'z filiali (va filialsiz) buyurtmalari."""
    if is_superadmin(user):
        return query
    query = query.where(_company_cond(KitchenOrder, user))
    if user.branch_id is not None:
        query = query.where((KitchenOrder.branch_id == user.branch_id) | KitchenOrder.branch_id.is_(None))
    return query


async def check_branch(session: AsyncSession, user: User, branch_id: Optional[int]) -> Optional[int]:
    """Menejer o'z filialidan tashqariga qo'ya olmaydi; filial kompaniyaniki bo'lsin."""
    if user.user_type == UserType.MANAGER and user.branch_id is not None:
        return user.branch_id
    if branch_id is None or is_superadmin(user):
        return branch_id
    ok = (await session.execute(
        select(Branch.id).where(Branch.id == branch_id, Branch.id.in_(company_branch_ids(user)))
    )).scalar_one_or_none()
    if ok is None:
        raise HTTPException(status_code=404, detail="Filial topilmadi")
    return branch_id


# ---------- yuklash ----------
async def get_hall(session: AsyncSession, user: User, hall_id: int) -> KitchenHall:
    hall = (await session.execute(
        hall_scope(select(KitchenHall).where(KitchenHall.id == hall_id, KitchenHall.deleted_at.is_(None)), user)
    )).scalar_one_or_none()
    if hall is None:
        raise HTTPException(status_code=404, detail="Xona topilmadi")
    return hall


async def get_table(session: AsyncSession, user: User, table_id: int) -> KitchenTable:
    table = (await session.execute(
        table_scope(select(KitchenTable).options(selectinload(KitchenTable.hall))
                    .where(KitchenTable.id == table_id, KitchenTable.deleted_at.is_(None)), user)
    )).scalar_one_or_none()
    if table is None:
        raise HTTPException(status_code=404, detail="Stol topilmadi")
    return table


def _order_query():
    return select(KitchenOrder).options(selectinload(KitchenOrder.items))


async def get_order(session: AsyncSession, user: User, order_id: int, *, for_update: bool = False) -> KitchenOrder:
    q = order_scope(_order_query().where(KitchenOrder.id == order_id, KitchenOrder.deleted_at.is_(None)), user)
    if for_update:
        q = q.with_for_update(of=KitchenOrder)
    order = (await session.execute(q)).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=404, detail="Buyurtma topilmadi")
    return order


async def get_order_by_external_id(session: AsyncSession, external_id: str) -> KitchenOrder | None:
    return (await session.execute(
        _order_query().where(KitchenOrder.external_id == external_id)
    )).scalar_one_or_none()


async def hall_name_taken(session: AsyncSession, user: User, name: str, branch_id: Optional[int],
                          exclude_id: Optional[int] = None) -> bool:
    q = hall_scope(select(KitchenHall.id).where(KitchenHall.deleted_at.is_(None),
                                                 func.lower(KitchenHall.name) == name.lower()), user)
    q = q.where(KitchenHall.branch_id == branch_id) if branch_id is not None else q.where(KitchenHall.branch_id.is_(None))
    if exclude_id is not None:
        q = q.where(KitchenHall.id != exclude_id)
    return (await session.execute(q)).first() is not None


async def table_name_taken(session: AsyncSession, hall_id: int, name: str, exclude_id: Optional[int] = None) -> bool:
    q = select(KitchenTable.id).where(KitchenTable.deleted_at.is_(None), KitchenTable.hall_id == hall_id,
                                      func.lower(KitchenTable.name) == name.lower())
    if exclude_id is not None:
        q = q.where(KitchenTable.id != exclude_id)
    return (await session.execute(q)).first() is not None


async def open_orders_by_table(session: AsyncSession, table_ids: Iterable[int]) -> dict[int, KitchenOrder]:
    ids = [t for t in set(table_ids) if t is not None]
    if not ids:
        return {}
    rows = (await session.execute(
        _order_query().where(KitchenOrder.table_id.in_(ids), KitchenOrder.status == OPEN,
                             KitchenOrder.deleted_at.is_(None)).order_by(KitchenOrder.id)
    )).scalars().all()
    out: dict[int, KitchenOrder] = {}
    for o in rows:
        out.setdefault(o.table_id, o)   # bir stolda bitta ochiq buyurtma; bo'lsa — eng eskisi
    return out


async def open_order_for_table(session: AsyncSession, table_id: int) -> KitchenOrder | None:
    return (await open_orders_by_table(session, [table_id])).get(table_id)


async def hall_counts(session: AsyncSession, hall_ids: Iterable[int]) -> dict[int, tuple[int, int]]:
    """Xona → (stollar soni, band stollar)."""
    ids = list(set(hall_ids))
    if not ids:
        return {}
    busy = select(KitchenOrder.table_id).where(KitchenOrder.status == OPEN, KitchenOrder.deleted_at.is_(None),
                                                KitchenOrder.table_id.is_not(None)).scalar_subquery()
    rows = (await session.execute(
        select(KitchenTable.hall_id, func.count(KitchenTable.id),
               func.count(KitchenTable.id).filter(KitchenTable.id.in_(busy)))
        .where(KitchenTable.hall_id.in_(ids), KitchenTable.deleted_at.is_(None))
        .group_by(KitchenTable.hall_id)
    )).all()
    return {r[0]: (int(r[1] or 0), int(r[2] or 0)) for r in rows}


# ---------- nomlar ----------
class Names:
    """Javoblarga qo'yiladigan nomlar: stol, xona, mijoz, taomning 1C kodi."""

    def __init__(self):
        self.tables: dict[int, KitchenTable] = {}
        self.halls: dict[int, KitchenHall] = {}
        self.customers: dict[int, str] = {}
        self.product_ext: dict[int, str | None] = {}
        self.sales: dict[int, str] = {}


async def names_for(session: AsyncSession, orders: Iterable[KitchenOrder], *, tables: Iterable[KitchenTable] = ()) -> Names:
    orders = list(orders)
    n = Names()
    table_ids = {o.table_id for o in orders if o.table_id is not None} | {t.id for t in tables}
    if table_ids:
        rows = (await session.execute(select(KitchenTable).where(KitchenTable.id.in_(table_ids)))).scalars().all()
        n.tables = {t.id: t for t in rows}
    hall_ids = {t.hall_id for t in n.tables.values()} | {t.hall_id for t in tables}
    if hall_ids:
        rows = (await session.execute(select(KitchenHall).where(KitchenHall.id.in_(hall_ids)))).scalars().all()
        n.halls = {h.id: h for h in rows}
    customer_ids = {o.customer_id for o in orders if o.customer_id is not None}
    if customer_ids:
        n.customers = dict((await session.execute(
            select(Customer.id, Customer.name).where(Customer.id.in_(customer_ids)))).all())
    product_ids = {i.product_id for o in orders for i in o.items}
    if product_ids:
        n.product_ext = dict((await session.execute(
            select(Product.id, Product.external_id).where(Product.id.in_(product_ids)))).all())
    sale_ids = {o.sale_id for o in orders if o.sale_id is not None}
    if sale_ids:
        n.sales = dict((await session.execute(select(Sale.id, Sale.external_id).where(Sale.id.in_(sale_ids)))).all())
    return n


def _table_hall(order: KitchenOrder, n: Names) -> tuple[KitchenTable | None, KitchenHall | None]:
    table = n.tables.get(order.table_id) if order.table_id is not None else None
    hall = n.halls.get(table.hall_id) if table is not None else None
    return table, hall


def active_items(order: KitchenOrder) -> list[KitchenOrderItem]:
    return [i for i in order.items if i.is_active]


def items_total(order: KitchenOrder) -> Decimal:
    return sum((_q2(i.amount) for i in active_items(order)), Decimal("0"))


def recalc(order: KitchenOrder) -> None:
    """total_amount = Σ faol qatorlar − umumiy chegirma (0 dan past bo'lmaydi)."""
    order.total_amount = max(Decimal("0"), items_total(order) - _q2(order.discount_amount))


def brief(order: KitchenOrder, n: Names) -> OrderBrief:
    table, hall = _table_hall(order, n)
    act = active_items(order)
    return OrderBrief(
        id=order.id, external_id=order.external_id, opened_at=order.opened_at, guests=order.guests,
        total_amount=_q2(order.total_amount), items_count=len(act),
        pending_items=sum(1 for i in act if i.status in PENDING_ITEM_STATUSES),
        waiter_name=order.waiter_name, customer_id=order.customer_id,
        customer_name=n.customers.get(order.customer_id) if order.customer_id else None,
        table_id=order.table_id, table_name=table.name if table else None, hall_name=hall.name if hall else None,
        note=order.note,
    )


def order_response(order: KitchenOrder, n: Names) -> OrderResponse:
    table, hall = _table_hall(order, n)
    return OrderResponse(
        id=order.id, external_id=order.external_id, status=order.status, branch_id=order.branch_id,
        table_id=order.table_id, table_name=table.name if table else None,
        hall_id=hall.id if hall else None, hall_name=hall.name if hall else None,
        guests=order.guests, customer_id=order.customer_id,
        customer_name=n.customers.get(order.customer_id) if order.customer_id else None,
        waiter_id=order.waiter_id, waiter_name=order.waiter_name, note=order.note,
        items_total=items_total(order), discount_amount=_q2(order.discount_amount), total_amount=_q2(order.total_amount),
        opened_at=order.opened_at, closed_at=order.closed_at, closed_by_name=order.closed_by_name,
        cancel_reason=order.cancel_reason, sale_id=order.sale_id,
        sale_external_id=n.sales.get(order.sale_id) if order.sale_id else None,
        items=[OrderItemResponse(
            id=i.id, product_id=i.product_id, product_external_id=n.product_ext.get(i.product_id),
            product_name=i.product_name, quantity=i.quantity, price=i.price, discount=i.discount, amount=i.amount,
            status=i.status, note=i.note, course=i.course, created_at=i.created_at, ready_at=i.ready_at,
            served_at=i.served_at,
        ) for i in order.items],
    )


def table_response(table: KitchenTable, hall: KitchenHall | None, open_order: KitchenOrder | None, n: Names) -> TableResponse:
    return TableResponse(
        id=table.id, hall_id=table.hall_id, hall_name=hall.name if hall else "", branch_id=hall.branch_id if hall else None,
        name=table.name, seats=table.seats, is_active=table.is_active, sort_order=table.sort_order,
        pos_x=table.pos_x, pos_y=table.pos_y, status="BUSY" if open_order else "FREE",
        open_order=brief(open_order, n) if open_order else None, created_at=table.created_at,
    )


# ---------- buyurtma hayoti ----------
def _ensure_open(order: KitchenOrder) -> None:
    # v2 (workflow_version=2) buyurtmasi v1 yo'llari bilan o'zgartirilmaydi — qoidalar chetlab o'tilmasin
    if int(getattr(order, "workflow_version", 1) or 1) >= 2:
        raise HTTPException(status_code=409, detail=f"kitchen order {order.id} uses workflow version 2")
    if not order.is_open:
        raise HTTPException(status_code=400, detail=f"kitchen order {order.id} is not open ({getattr(order.status, 'value', order.status)})")


async def _products(session: AsyncSession, user: User, product_ids: set[int]) -> dict[int, Product]:
    if not product_ids:
        return {}
    q = select(Product).where(Product.id.in_(product_ids), Product.deleted_at.is_(None))
    if not is_superadmin(user):
        q = q.where(_company_cond(Product, user))
    rows = (await session.execute(q)).scalars().all()
    found = {p.id: p for p in rows}
    missing = sorted(product_ids - set(found))
    if missing:
        raise HTTPException(status_code=400, detail=f"Products not found: {missing}")
    return found


async def add_items(session: AsyncSession, user: User, order: KitchenOrder, items: list[OrderItemCreate],
                    *, course: int | None = None) -> list[KitchenOrderItem]:
    """Taomlar qo'shiladi (yangi «yuborish»: course = oxirgi + 1); hisob qayta hisoblanadi."""
    _ensure_open(order)
    if not items:
        return []
    products = await _products(session, user, {i.product_id for i in items})
    if course is None:
        course = max((i.course for i in order.items), default=0) + 1
    rows: list[KitchenOrderItem] = []
    for it in items:
        row = KitchenOrderItem(
            order_id=order.id, product_id=it.product_id, product_name=(products[it.product_id].name or "")[:200],
            quantity=it.quantity, price=it.price, discount=it.discount, amount=it.amount,
            status=KitchenItemStatus.NEW, note=(it.note or None), course=course, added_by=getattr(user, "id", None),
        )
        session.add(row)
        order.items.append(row)
        rows.append(row)
    recalc(order)
    return rows


async def open_order(session: AsyncSession, user: User, data: OrderOpen) -> tuple[KitchenOrder, bool]:
    """Buyurtma ochish — `external_id` bo'yicha idempotent. Stol bo'sh va faol bo'lishi shart."""
    if data.external_id:
        existing = await get_order_by_external_id(session, data.external_id)
        if existing is not None:
            return existing, False
    branch_id = data.branch_id if data.branch_id is not None else user.branch_id
    table: KitchenTable | None = None
    if data.table_id is not None:
        table = await get_table(session, user, data.table_id)
        # Stol qatori qulflanadi — v2 (kitchen_seatings) bilan parallel ochishda bitta faol bandlik (v2 ham shu qatorni qulflaydi)
        await session.execute(select(KitchenTable.id).where(KitchenTable.id == table.id).with_for_update())
        hall = table.hall
        if not table.is_active or hall is None or hall.deleted_at is not None or not hall.is_active:
            raise HTTPException(status_code=400, detail=f"Stol «{table.name}» nofaol — buyurtma ochilmaydi")
        busy = await open_order_for_table(session, table.id)
        if busy is not None:
            raise HTTPException(status_code=409, detail=f"kitchen table {table.id} is busy: open order {busy.id}")
        if hall.branch_id is not None:
            branch_id = hall.branch_id
    if data.customer_id is not None:
        await _check_customer(session, user, data.customer_id)
    order = KitchenOrder(
        external_id=data.external_id or f"KO-{uuid.uuid4().hex[:20]}",
        company_id=user.company_id, branch_id=branch_id, table_id=table.id if table else None,
        status=OPEN, guests=data.guests, customer_id=data.customer_id,
        waiter_id=getattr(user, "id", None), waiter_name=display_name(user), note=(data.note or None),
        total_amount=Decimal("0"), discount_amount=Decimal("0"), opened_at=datetime.now(),
        items=[],   # kolleksiya yuklangan hisoblanadi — flush'dan keyin lazy-load (async'da xato) bo'lmaydi
    )
    session.add(order)
    await session.flush()
    if data.items:
        await add_items(session, user, order, data.items, course=1)
    return order, True


async def _check_customer(session: AsyncSession, user: User, customer_id: int) -> Customer:
    q = select(Customer).where(Customer.id == customer_id, Customer.deleted_at.is_(None))
    if not is_superadmin(user):
        q = q.where(_company_cond(Customer, user))
    customer = (await session.execute(q)).scalar_one_or_none()
    if customer is None:
        raise HTTPException(status_code=400, detail="Customer not found")
    return customer


def update_item(order: KitchenOrder, item: KitchenOrderItem, *, quantity=None, price=None, discount=None,
                note=None, status: KitchenItemStatus | None = None) -> None:
    """Miqdor/narx/chegirma/izoh — faqat OPEN buyurtmada; holat — oshxona ekrani (OPEN bo'lsa)."""
    _ensure_open(order)
    if status is not None:
        set_item_status(item, status)
    if item.status == KitchenItemStatus.CANCELLED and any(v is not None for v in (quantity, price, discount)):
        raise HTTPException(status_code=400, detail="Bekor qilingan qatorni o'zgartirib bo'lmaydi")
    if quantity is not None:
        item.quantity = quantity
    if price is not None:
        item.price = price
    if discount is not None:
        item.discount = discount
    if note is not None:
        item.note = note or None
    if any(v is not None for v in (quantity, price, discount)):
        item.amount = max(Decimal("0"), (Decimal(item.quantity) * Decimal(item.price) - Decimal(item.discount)).quantize(_CENT))
    recalc(order)


def set_item_status(item: KitchenOrderItem, status: KitchenItemStatus) -> None:
    now = datetime.now()
    item.status = status
    if status == KitchenItemStatus.READY and item.ready_at is None:
        item.ready_at = now
    if status == KitchenItemStatus.SERVED:
        item.ready_at = item.ready_at or now
        item.served_at = now


def cancel_item(order: KitchenOrder, item: KitchenOrderItem) -> None:
    _ensure_open(order)
    item.status = KitchenItemStatus.CANCELLED
    recalc(order)


async def move_order(session: AsyncSession, user: User, order: KitchenOrder, table_id: int) -> KitchenTable:
    _ensure_open(order)
    table = await get_table(session, user, table_id)
    if not table.is_active:
        raise HTTPException(status_code=400, detail=f"Stol «{table.name}» nofaol")
    if table.id == order.table_id:
        return table
    await session.execute(select(KitchenTable.id).where(KitchenTable.id == table.id).with_for_update())
    busy = await open_order_for_table(session, table.id)
    if busy is not None:
        raise HTTPException(status_code=409, detail=f"kitchen table {table.id} is busy: open order {busy.id}")
    order.table_id = table.id
    if table.hall is not None and table.hall.branch_id is not None:
        order.branch_id = table.hall.branch_id
    return table


def _payments_for_close(order: KitchenOrder, data: OrderClose, customer_id: int | None, total: Decimal) -> list[PaymentCreate]:
    rows = list(data.payments)
    if not rows:
        if total <= 0:
            return []
        if customer_id is None:
            raise HTTPException(status_code=400, detail="kitchen order payments required")
        return [PaymentCreate(payment_type=PaymentType.DEBT, amount=total, cashbox_id=data.cashbox_id)]
    paid = sum((Decimal(p.amount) for p in rows), Decimal("0"))
    if abs(paid - total) > _CENT:
        raise HTTPException(status_code=400, detail=f"kitchen payments {paid} do not match total_amount {total}")
    return rows


async def close_order(session: AsyncSession, user: User, order: KitchenOrder, data: OrderClose) -> tuple[Sale, bool]:
    """Hisobni yopish: faol qatorlardan ODDIY SOTUV (`create_sale_idempotent`) yaratiladi, buyurtma CLOSED.
    Takroriy so'rov (buyurtma allaqachon CLOSED) — mavjud sotuv, created=False."""
    if order.status == KitchenOrderStatus.CLOSED and order.sale_id is not None:
        sale = await session.get(Sale, order.sale_id)
        if sale is not None:
            return sale, False
    _ensure_open(order)
    items = active_items(order)
    if not items:
        raise HTTPException(status_code=400, detail="kitchen order has no items")
    if data.discount_amount is not None:
        order.discount_amount = data.discount_amount
    recalc(order)
    customer_id = data.customer_id if data.customer_id is not None else order.customer_id
    if customer_id is not None:
        await _check_customer(session, user, customer_id)
    total = _q2(order.total_amount)
    payments = _payments_for_close(order, data, customer_id, total)
    sale_external_id = data.sale_external_id or f"KS-{order.external_id}"[:100]
    sale_data = SaleCreate(
        external_id=sale_external_id, branch_id=order.branch_id, warehouse_id=data.warehouse_id,
        cashbox_id=data.cashbox_id, customer_id=customer_id, total_amount=total,
        discount_amount=_q2(order.discount_amount), sold_at=data.sold_at, station_id=data.station_id,
        cash_received=data.cash_received, change_amount=data.change_amount,
        items=[SaleItemCreate(product_id=i.product_id, quantity=i.quantity, price=i.price, discount=i.discount,
                              amount=_q2(i.amount)) for i in items],
        payments=payments, marking_codes=list(data.marking_codes or []),
    )
    sale, created = await create_sale_idempotent(
        session, sale_data, cashier_id=getattr(user, "id", None), company_id=user.company_id,
        cashier_branch_id=user.branch_id,
    )
    now = datetime.now()
    for i in items:
        if i.status != KitchenItemStatus.SERVED:
            set_item_status(i, KitchenItemStatus.SERVED)
    order.status = KitchenOrderStatus.CLOSED
    order.customer_id = customer_id
    order.sale_id = sale.id
    order.closed_at = now
    order.closed_by = getattr(user, "id", None)
    order.closed_by_name = display_name(user)
    return sale, created


def cancel_order(order: KitchenOrder, user: User, reason: str | None) -> None:
    _ensure_open(order)
    order.status = KitchenOrderStatus.CANCELLED
    order.cancel_reason = (reason or None)
    order.closed_at = datetime.now()
    order.closed_by = getattr(user, "id", None)
    order.closed_by_name = display_name(user)


async def sale_for(session: AsyncSession, external_id: str) -> Sale | None:
    return await get_sale_by_external_id(session, external_id)


# ---------- xarita va navbat ----------
async def build_map(session: AsyncSession, user: User, branch_id: Optional[int], *, include_inactive: bool = False) -> MapResponse:
    hq = hall_scope(select(KitchenHall).where(KitchenHall.deleted_at.is_(None)), user)
    if branch_id is not None:
        hq = hq.where((KitchenHall.branch_id == branch_id) | KitchenHall.branch_id.is_(None))
    if not include_inactive:
        hq = hq.where(KitchenHall.is_active.is_(True))
    halls = (await session.execute(hq.order_by(KitchenHall.sort_order, KitchenHall.name, KitchenHall.id))).scalars().all()
    tables: list[KitchenTable] = []
    if halls:
        tq = select(KitchenTable).where(KitchenTable.hall_id.in_([h.id for h in halls]), KitchenTable.deleted_at.is_(None))
        if not include_inactive:
            tq = tq.where(KitchenTable.is_active.is_(True))
        tables = (await session.execute(tq.order_by(KitchenTable.sort_order, KitchenTable.name, KitchenTable.id))).scalars().all()
    open_by_table = await open_orders_by_table(session, [t.id for t in tables])
    # Stolsiz ochiq buyurtmalar (olib ketish)
    tq_open = order_scope(_order_query().where(KitchenOrder.status == OPEN, KitchenOrder.deleted_at.is_(None),
                                               KitchenOrder.table_id.is_(None)), user)
    if branch_id is not None:
        tq_open = tq_open.where((KitchenOrder.branch_id == branch_id) | KitchenOrder.branch_id.is_(None))
    takeaway = (await session.execute(tq_open.order_by(KitchenOrder.opened_at))).scalars().all()
    n = await names_for(session, list(open_by_table.values()) + list(takeaway), tables=tables)
    hall_by_id = {h.id: h for h in halls}
    out_halls = {h.id: MapHall(id=h.id, name=h.name, branch_id=h.branch_id, sort_order=h.sort_order,
                               is_active=h.is_active, tables=[]) for h in halls}
    for t in tables:
        out_halls[t.hall_id].tables.append(table_response(t, hall_by_id.get(t.hall_id), open_by_table.get(t.id), n))
    busy = len(open_by_table)
    open_orders = list(open_by_table.values()) + list(takeaway)
    return MapResponse(
        branch_id=branch_id, halls=list(out_halls.values()), tables_total=len(tables), busy_tables=busy,
        free_tables=len(tables) - busy, open_orders=len(open_orders),
        open_total=sum((_q2(o.total_amount) for o in open_orders), Decimal("0")),
        takeaway=[brief(o, n) for o in takeaway],
    )


async def queue(session: AsyncSession, user: User, *, branch_id: Optional[int], hall_id: Optional[int],
                statuses: list[KitchenItemStatus], limit: int) -> list[QueueItem]:
    """Oshxona ekrani: ochiq buyurtmalardagi hali berilmagan taomlar (eski birinchi)."""
    q = (select(KitchenOrderItem, KitchenOrder)
         .join(KitchenOrder, KitchenOrder.id == KitchenOrderItem.order_id)
         .where(KitchenOrder.status == OPEN, KitchenOrder.deleted_at.is_(None), KitchenOrderItem.status.in_(statuses)))
    q = order_scope(q, user)
    if branch_id is not None:
        q = q.where((KitchenOrder.branch_id == branch_id) | KitchenOrder.branch_id.is_(None))
    if hall_id is not None:
        q = q.where(KitchenOrder.table_id.in_(select(KitchenTable.id).where(KitchenTable.hall_id == hall_id).scalar_subquery()))
    rows = (await session.execute(q.order_by(KitchenOrderItem.created_at, KitchenOrderItem.id).limit(limit))).all()
    orders = {o.id: o for _, o in rows}
    n = await names_for(session, [])
    table_ids = {o.table_id for o in orders.values() if o.table_id is not None}
    if table_ids:
        n.tables = {t.id: t for t in (await session.execute(select(KitchenTable).where(KitchenTable.id.in_(table_ids)))).scalars().all()}
        hall_ids = {t.hall_id for t in n.tables.values()}
        n.halls = {h.id: h for h in (await session.execute(select(KitchenHall).where(KitchenHall.id.in_(hall_ids)))).scalars().all()}
    now = datetime.now()
    out: list[QueueItem] = []
    for item, order in rows:
        table, hall = _table_hall(order, n)
        out.append(QueueItem(
            id=item.id, order_id=order.id, order_external_id=order.external_id, branch_id=order.branch_id,
            table_id=order.table_id, table_name=table.name if table else None, hall_name=hall.name if hall else None,
            waiter_name=order.waiter_name, product_id=item.product_id, product_name=item.product_name,
            quantity=item.quantity, status=item.status, note=item.note, course=item.course,
            created_at=item.created_at, ready_at=item.ready_at, opened_at=order.opened_at,
            waiting_seconds=max(0, int((now - item.created_at).total_seconds())) if item.created_at else 0,
        ))
    return out
