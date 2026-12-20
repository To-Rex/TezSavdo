"""Kitchen v2 buyurtma yadrosi (spec §6, §10): uch mustaqil holat, miqdor bucketlari, ticketlar,
kunlik ledger bilan bog'lanish, settle (mavjud Sale/1C yo'li), release.

Qator (kitchen_order_items) bucketlari: ordered = waiting + preparing + ready + handed + cancelled.
start: waiting→preparing; ready: preparing→ready; handover: ready→handed; cancel: tanlangan bucket→cancelled;
handed return: handed o'zgarmaydi, returned_qty += q (≤ handed).

Ledger (FINITE taom): send RESERVE; handover CONSUME; tayyorlanmagan cancel RELEASE; tayyorlangan WASTE;
returnable mahsulot RESTOCK. Settlement omborni `create_sale_idempotent` orqali bir marta yechadi —
porsiya ledgeri alohida proyeksiya, ikki marta ayirish yo'q.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from apps.customer.models import Customer
from apps.kitchen.models import KitchenHall, KitchenOrder, KitchenOrderItem, KitchenTable
from apps.kitchen.v2 import days as D
from apps.kitchen.v2 import errors as E
from apps.kitchen.v2.models import KitchenOrderItemComponent, KitchenSeating, KitchenStation, KitchenTicket
from apps.kitchen.v2.transport import Ctx, Role, bump, iso, money_str, q2, q3, qty_str
from apps.product.models import Product

ZERO = Decimal("0")
TERMINAL_KITCHEN = ("COMPLETED", "CANCELLED")


# ---------- yuklash / scope ----------
def order_q():
    return select(KitchenOrder).options(selectinload(KitchenOrder.items))


async def get_order(session: AsyncSession, ctx: Ctx, order_id: int, *, lock: bool = False) -> KitchenOrder:
    q = order_q().where(KitchenOrder.id == order_id, KitchenOrder.branch_id == ctx.require_branch(),
                        KitchenOrder.deleted_at.is_(None), KitchenOrder.workflow_version == 2)
    if lock:
        # Qulf bilan qayta o'qilganda identity map'dagi eski qiymat qolmasin (versiya tekshiruvi to'g'ri bo'lsin)
        q = q.with_for_update(of=KitchenOrder).execution_options(populate_existing=True)
    o = (await session.execute(q)).scalar_one_or_none()
    if o is None:
        raise E.not_found("Buyurtma topilmadi")
    return o


async def get_order_by_external(session: AsyncSession, ctx: Ctx, external_id: str) -> KitchenOrder:
    q = order_q().where(KitchenOrder.external_id == external_id, KitchenOrder.branch_id == ctx.require_branch(),
                        KitchenOrder.deleted_at.is_(None), KitchenOrder.workflow_version == 2)
    o = (await session.execute(q)).scalar_one_or_none()
    if o is None:
        raise E.not_found("Buyurtma topilmadi")
    return o


def assert_order_visible(ctx: Ctx, order: KitchenOrder) -> None:
    """WAITER — faqat o'ziga biriktirilgan buyurtma; COOK — faqat o'z bo'limi (yoki bo'limsiz) taomi bor buyurtma
    (boshqa bo'lim buyurtmasi umuman ko'rinmaydi — 404); boshqa rollar filial bo'yicha."""
    if ctx.role == Role.WAITER and order.waiter_id != ctx.user_id:
        raise E.forbidden("ORDER_NOT_ASSIGNED", "Bu buyurtma sizga biriktirilmagan")
    if ctx.role == Role.COOK and not any(D.station_scope_ok(ctx, i.station_id) for i in order.items if i.ticket_id is not None):
        raise E.not_found("Buyurtma topilmadi")


def cook_scope_clause(ctx: Ctx):
    """COOK ro'yxati uchun: buyurtmada o'z bo'limi (yoki bo'limsiz) ticketi bor."""
    from sqlalchemy import exists, or_
    return exists(select(KitchenTicket.id).where(
        KitchenTicket.order_id == KitchenOrder.id,
        or_(KitchenTicket.station_id.is_(None), KitchenTicket.station_id.in_(ctx.station_ids or [-1]))))


def scoped_items(ctx: Ctx, order: KitchenOrder) -> list[KitchenOrderItem]:
    """COOK — faqat o'z bo'limi (va bo'limsiz) qatorlari; boshqalar — hammasi."""
    if ctx.role != Role.COOK:
        return list(order.items)
    return [i for i in order.items if D.station_scope_ok(ctx, i.station_id)]


def ensure_open(order: KitchenOrder) -> None:
    if status_str(order.status) != "OPEN":
        raise E.conflict("ORDER_NOT_OPEN", f"Buyurtma ochiq emas ({status_str(order.status)})")


def ensure_unpaid(order: KitchenOrder) -> None:
    if order.financial_status == "PAID":
        raise E.conflict("ORDER_PAID", "To'langan buyurtmaga taom qo'shilmaydi")
    if order.financial_status == "CANCELLED":
        raise E.conflict("ORDER_CANCELLED", "Buyurtma bekor qilingan")


# ---------- hisob-kitob ----------
def billable_qty(item: KitchenOrderItem, *, paid: bool = False) -> Decimal:
    """Hisobga kiradigan miqdor: bekor qilingan chiqadi; to'lovgacha qaytarilgan ham chiqadi (PAID'da qaytarish — SaleReturn)."""
    return q3(item.quantity) - q3(item.cancelled_qty) - (ZERO if paid else q3(item.returned_qty))


def status_str(value) -> str:
    return str(getattr(value, "value", value))


def recompute_item(item: KitchenOrderItem, *, paid: bool) -> None:
    """Qator summasi: to'lovgacha bekor/qaytarilgan qism hisobdan chiqadi; PAID'da summa muzlaydi."""
    if paid:
        return
    qty = q3(item.quantity) - q3(item.cancelled_qty) - q3(item.returned_qty)
    item.amount = max(ZERO, q2(qty * q2(item.price) - q2(item.discount or 0)))


def kitchen_status_of(items: list[KitchenOrderItem]) -> str:
    active = [i for i in items if i.ticket_id is not None]
    if not active:
        return "PENDING"
    waiting = sum((q3(i.waiting_qty) for i in active), ZERO)
    preparing = sum((q3(i.preparing_qty) for i in active), ZERO)
    ready = sum((q3(i.ready_qty) for i in active), ZERO)
    handed = sum((q3(i.handed_qty) for i in active), ZERO)
    if waiting == 0 and preparing == 0 and ready == 0:
        return "COMPLETED" if handed > 0 else "CANCELLED"
    if preparing > 0 or (handed > 0 and (waiting > 0 or ready > 0)):
        return "IN_PROGRESS" if (preparing > 0 or waiting > 0) else "READY"
    if ready > 0 and waiting == 0:
        return "READY"
    return "PENDING"


SELF_SERVICE = "SELF_SERVICE"


def is_self_service(order: KitchenOrder) -> bool:
    return (getattr(order, "service_mode", None) or "STANDARD") == SELF_SERVICE


def self_service_kitchen_status(items: list[KitchenOrderItem]) -> str:
    """O'ziga xizmat (CR11): ticket yo'q — qatorlar kiritilganda «berilgan»; berilgani bor — COMPLETED, hammasi bekor —
    CANCELLED, qator yo'q — PENDING."""
    if not items:
        return "PENDING"
    return "COMPLETED" if sum((q3(i.handed_qty) for i in items), ZERO) > 0 else "CANCELLED"


def recompute_order(order: KitchenOrder) -> None:
    """To'lovgacha: qator summalari, chegirma va xizmat haqi ulushlari, jami, komissiya (`pricing`). PAID — muzlagan."""
    from apps.kitchen.v2 import pricing

    paid = order.financial_status == "PAID"
    if not paid and order.financial_status != "CANCELLED":
        pricing.recompute_unpaid(order, billable_qty)
    order.kitchen_status = self_service_kitchen_status(order.items) if is_self_service(order) else kitchen_status_of(order.items)
    if order.table_id is None:
        order.occupancy_status = "NOT_APPLICABLE"
    terminal = order.kitchen_status in TERMINAL_KITCHEN
    financial_done = order.financial_status in ("PAID", "CANCELLED")
    occupancy_done = order.occupancy_status in ("RELEASED", "NOT_APPLICABLE")
    if status_str(order.status) == "OPEN" and financial_done and terminal and occupancy_done:
        from apps.kitchen.models import KitchenOrderStatus
        order.status = KitchenOrderStatus.CLOSED
        order.closed_at = datetime.now()


def ticket_status_of(items: list[KitchenOrderItem]) -> str:
    """PENDING — tayyorlanishi kerak bo'lgan qism bor; READY — hammasi tayyor, olib chiqilmagan; COMPLETED — tugadi."""
    if any(q3(i.waiting_qty) + q3(i.preparing_qty) > 0 for i in items):
        return "PENDING"
    if any(q3(i.ready_qty) > 0 for i in items):
        return "READY"
    return "COMPLETED"


def sync_v1_status(item: KitchenOrderItem) -> None:
    """Admin panel (v1 ko'rinishi) uchun qator holati bucketlardan chiqariladi."""
    from apps.kitchen.models import KitchenItemStatus as S

    w, p, r, h = q3(item.waiting_qty), q3(item.preparing_qty), q3(item.ready_qty), q3(item.handed_qty)
    if w == 0 and p == 0 and r == 0 and h == 0:
        item.status = S.CANCELLED
    elif w == 0 and p == 0 and r == 0:
        item.status = S.SERVED
        item.served_at = item.served_at or datetime.now()
    elif w == 0 and p == 0:
        item.status = S.READY
        item.ready_at = item.ready_at or datetime.now()
    elif p > 0:
        item.status = S.COOKING
    else:
        item.status = S.NEW


# ---------- javoblar ----------
def item_out(i: KitchenOrderItem, *, financial: bool = True) -> dict:
    out = {
        "id": i.id, "product_id": i.product_id, "name": i.product_name, "quantity": qty_str(i.quantity),
        "course": i.course, "station_id": i.station_id, "ticket_id": i.ticket_id, "note": i.note,
        "waiting_quantity": qty_str(i.waiting_qty), "preparing_quantity": qty_str(i.preparing_qty),
        "ready_quantity": qty_str(i.ready_qty), "handed_quantity": qty_str(i.handed_qty),
        "cancelled_quantity": qty_str(i.cancelled_qty), "returned_quantity": qty_str(i.returned_qty),
        "unit": getattr(i, "unit", None),       # birlik snapshot'i; null — birlik ustunidan oldingi qator
    }
    if financial:
        out.update({"unit_price": money_str(i.price), "discount_amount": money_str(i.discount or 0), "amount": money_str(i.amount),
                    "service_amount": money_str(getattr(i, "service_amount", 0) or 0)})
    # CR10: tarkibli taom — konfiguratsiya reviziyasi va tarkib (bitta porsiya uchun va jami); oshpazga narxsiz
    if getattr(i, "composition_version", None) is not None:
        out["composition_version"] = i.composition_version
        comps = getattr(i, "_components", None) or []
        rows = []
        for c in comps:
            d = {"option_id": c.option_id, "group_id": c.group_id, "group_name": c.group_name, "product_id": c.product_id,
                 "name": c.name, "unit": c.unit or "", "per_unit_quantity": qty_str(c.quantity),
                 "quantity": qty_str(q3(q3(i.quantity) * q3(c.quantity)))}
            if financial:
                d.update({"unit_price": money_str(c.unit_price), "amount": money_str(c.amount)})
            rows.append(d)
        out["components"] = rows
        if financial:
            out["base_price"] = money_str(getattr(i, "base_price", None) or 0)
    return out


def order_out(o: KitchenOrder, *, financial: bool = True, items: Optional[list[KitchenOrderItem]] = None) -> dict:
    out = {
        "id": o.id, "external_id": o.external_id, "workflow_version": o.workflow_version, "branch_id": o.branch_id,
        "place_id": o.table_id, "seating_id": o.seating_id, "waiter_id": o.waiter_id, "customer_id": o.customer_id,
        "guests": o.guests, "note": o.note, "financial_status": o.financial_status, "kitchen_status": o.kitchen_status,
        "occupancy_status": o.occupancy_status, "status": status_str(o.status), "version": o.version,
        "service_mode": getattr(o, "service_mode", None) or "STANDARD",
        "opened_at": iso(o.opened_at), "closed_at": iso(o.closed_at), "waiter_name": o.waiter_name,
        "items": [item_out(i, financial=financial) for i in sorted(o.items if items is None else items, key=lambda x: x.id)],
    }
    if financial:
        from apps.kitchen.v2 import pricing

        out.update({"total_amount": money_str(o.total_amount), "discount_amount": money_str(o.discount_amount or 0),
                    "debt_amount": money_str(o.debt_amount or 0), "sale_id": o.sale_id, "paid_at": iso(o.paid_at) if o.paid_at else None,
                    "debt_due_date": o.debt_due_date.isoformat() if o.debt_due_date else None,
                    "totals": pricing.totals_out(o)})
    return out


async def ticket_out(session: AsyncSession, t: KitchenTicket, items: Optional[list[KitchenOrderItem]] = None) -> dict:
    if items is None:
        items = list((await session.execute(select(KitchenOrderItem).where(KitchenOrderItem.ticket_id == t.id).order_by(KitchenOrderItem.id))).scalars().all())
    return {"id": t.id, "order_id": t.order_id, "branch_id": t.branch_id, "station_id": t.station_id, "course": t.course,
            "claimed_by": t.claimed_by, "status": t.status, "version": t.version,
            "items": [item_out(i, financial=False) for i in items]}


# ---------- ticket yuklash ----------
async def get_ticket(session: AsyncSession, ctx: Ctx, ticket_id: int, *, lock: bool = False) -> KitchenTicket:
    q = select(KitchenTicket).where(KitchenTicket.id == ticket_id, KitchenTicket.branch_id == ctx.require_branch())
    if lock:
        q = q.with_for_update().execution_options(populate_existing=True)
    t = (await session.execute(q)).scalar_one_or_none()
    if t is None:
        raise E.not_found("Ticket topilmadi")
    return t


def assert_station_scope(ctx: Ctx, station_id: Optional[int]) -> None:
    if not D.station_scope_ok(ctx, station_id):
        raise E.forbidden("STATION_SCOPE", "Bu bo'lim sizga biriktirilmagan")


async def ticket_items(session: AsyncSession, ticket_id: int, *, lock: bool = False) -> list[KitchenOrderItem]:
    q = select(KitchenOrderItem).where(KitchenOrderItem.ticket_id == ticket_id).order_by(KitchenOrderItem.id)
    if lock:
        q = q.with_for_update()
    return list((await session.execute(q)).scalars().all())


# ---------- yordamchilar ----------
async def check_customer(session: AsyncSession, ctx: Ctx, customer_id: Optional[int]) -> Optional[Customer]:
    if customer_id is None:
        return None
    q = select(Customer).where(Customer.id == customer_id, Customer.deleted_at.is_(None))
    if not ctx.is_platform:
        q = q.where((Customer.company_id == ctx.company_id) | Customer.company_id.is_(None))
    c = (await session.execute(q)).scalar_one_or_none()
    if c is None:
        raise E.not_found("Mijoz topilmadi")
    return c


async def place_names(session: AsyncSession, table_id: Optional[int]) -> tuple[Optional[str], Optional[str]]:
    if table_id is None:
        return None, None
    row = (await session.execute(select(KitchenTable.name, KitchenHall.name).join(KitchenHall, KitchenHall.id == KitchenTable.hall_id)
                                 .where(KitchenTable.id == table_id))).first()
    return (row[0], row[1]) if row else (None, None)


async def station_name(session: AsyncSession, station_id: Optional[int]) -> Optional[str]:
    if station_id is None:
        return None
    return (await session.execute(select(KitchenStation.name).where(KitchenStation.id == station_id))).scalar_one_or_none()


async def products_for(session: AsyncSession, product_ids: set[int]) -> dict[int, Product]:
    rows = (await session.execute(select(Product).where(Product.id.in_(product_ids), Product.deleted_at.is_(None),
                                                       Product.is_active.is_(True)))).scalars().all()
    found = {p.id: p for p in rows}
    missing = sorted(product_ids - set(found))
    if missing:
        raise E.bad("PRODUCT_NOT_FOUND", "Taom topilmadi yoki nofaol", {"product_ids": missing})
    return found


async def product_units(session: AsyncSession, product_ids) -> dict[int, str]:
    """Mahsulot birligi (menyudagi `unit` bilan bir xil) — chek hujjati uchun, bitta so'rov (CR7)."""
    ids = [p for p in set(product_ids) if p is not None]
    if not ids:
        return {}
    rows = (await session.execute(select(Product.id, Product.unit).where(Product.id.in_(ids)))).all()
    return {pid: (unit or "") for pid, unit in rows}


async def attach_components(session: AsyncSession, items) -> dict[int, list[KitchenOrderItemComponent]]:
    """Tarkibli qatorlar tarkibini yuklab qatorga biriktiradi (`item._components`) — `item_out` va hujjatlar uchun.
    Qaytaradi: {item_id: [component]} (tarkibsiz qatorlar yo'q)."""
    ids = [i.id for i in items if getattr(i, "composition_version", None) is not None and i.id is not None]
    if not ids:
        return {}
    by: dict[int, list[KitchenOrderItemComponent]] = {}
    for c in (await session.execute(select(KitchenOrderItemComponent).where(KitchenOrderItemComponent.item_id.in_(ids))
                                    .order_by(KitchenOrderItemComponent.id))).scalars().all():
        by.setdefault(c.item_id, []).append(c)
    for i in items:
        if i.id in by:
            i._components = by[i.id]
    return by


async def print_extras(session: AsyncSession, items) -> tuple[dict[int, str], dict[int, list]]:
    """Chek / oshxona hujjati uchun: birliklar va tarkiblar. Birlik qatorning o'z snapshot'idan (`printing.unit_of`);
    katalogdan faqat snapshot'i yo'q (birlik ustunidan oldingi) qatorlar uchun o'qiladi — fallback."""
    items = list(items)
    legacy = [i.product_id for i in items if getattr(i, "unit", None) is None]
    return await product_units(session, legacy), await attach_components(session, items)


async def seating_of(session: AsyncSession, order: KitchenOrder) -> Optional[KitchenSeating]:
    if order.seating_id is None:
        return None
    return (await session.execute(select(KitchenSeating).where(KitchenSeating.id == order.seating_id))).scalar_one_or_none()
