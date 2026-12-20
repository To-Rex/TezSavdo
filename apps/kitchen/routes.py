"""Oshxona API: xonalar (zallar), stollar, stol xaritasi, buyurtmalar, oshxona navbati.

Faqat oshxona (KITCHEN) rejimidagi kassa ishlatadi; magazin uchun hech narsa
o'zgarmaydi. Buyurtma yopilganda oddiy sotuv yaratiladi (POST /sales/ bilan bir
xil qoidalar: qoldiq, qarz, fiskal, 1C navbati). Buyurtma o'zi 1C'ga chiqmaydi.

Huquqlar: xona/stol — SUPERADMIN, ADMIN, MANAGER, CEO; buyurtma ochish/yopish —
shu rollar + CASHIER, SALESMAN, SUPERVISOR; taom holatini (COOKING/READY/SERVED)
oshxona ekrani istalgan hisob bilan o'zgartiradi; ko'rish — hamma.
"""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from apps.branch.models import Branch
from apps.cashback.service import accrue_after_sale
from apps.kitchen import services as svc
from apps.kitchen.models import KitchenHall, KitchenItemStatus, KitchenOrder, KitchenOrderStatus, KitchenTable
from apps.kitchen.schemas import (
    HallCreate, HallResponse, HallUpdate, MapResponse, OrderCancel, OrderClose, OrderCloseResponse,
    OrderItemUpdate, OrderItemsAdd, OrderMove, OrderOpen, OrderResponse, OrderUpdate, QueueItem,
    TableCreate, TableResponse, TableUpdate,
)
from apps.realtime.bus import publish
from apps.sale.services import publish_negative_sale
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from config import tenancy
from config.database import get_async_session
from config.limits import clamp_limit

router = APIRouter(prefix="/kitchen", tags=["Oshxona"])

_MANAGE = (UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER, UserType.CEO)
_ORDER_ROLES = _MANAGE + (UserType.CASHIER, UserType.SALESMAN, UserType.SUPERVISOR)


def _require(user: User, roles: tuple) -> None:
    if user.user_type not in roles:
        raise HTTPException(status_code=403, detail="Not enough permissions")


def _may_void(user: User) -> bool:
    """Taomli buyurtmani bekor qilish / tayyorlangan taomni olib tashlash: rahbar rollari yoki asosiy kassir."""
    return user.user_type in _MANAGE or bool(getattr(user, "is_main_cashier", False))


async def _notify(event: dict) -> None:
    """Jonli kanal (kassa stol xaritasini, oshxona ekranini yangilaydi). Kanal bo'lmasa — jim."""
    try:
        await publish(tenancy.effective_tenant_id(), event)
    except Exception:  # noqa: BLE001
        pass


def _order_event(action: str, order: KitchenOrder, **extra) -> dict:
    return {"type": "kitchen_order", "action": action, "order_id": order.id, "external_id": order.external_id,
            "table_id": order.table_id, "branch_id": order.branch_id,
            "status": getattr(order.status, "value", order.status), **extra}


async def _branch_names(session: AsyncSession, ids: set) -> dict[int, str]:
    ids = {i for i in ids if i is not None}
    if not ids:
        return {}
    return dict((await session.execute(select(Branch.id, Branch.name).where(Branch.id.in_(ids)))).all())


def _hall_out(h: KitchenHall, names: dict, counts: dict) -> HallResponse:
    total, busy = counts.get(h.id, (0, 0))
    return HallResponse(id=h.id, name=h.name, branch_id=h.branch_id, is_active=h.is_active, sort_order=h.sort_order,
                        note=h.note, branch_name=names.get(h.branch_id) if h.branch_id else None,
                        tables_count=total, busy_tables=busy, created_at=h.created_at)


# ---------- Xonalar ----------
@router.get("/halls", response_model=list[HallResponse])
async def list_halls(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None, description="Filial bo'yicha (umumiylar ham kiradi)."),
    is_active: Optional[bool] = Query(None, description="true — faqat faol."),
):
    """Ko'rinadigan xonalar (zallar): filialli xodimga o'z filiali (va umumiy) xonalari, tartib bo'yicha;
    har birida stollar soni va hozir band stollar."""
    q = svc.hall_scope(select(KitchenHall).where(KitchenHall.deleted_at.is_(None)), current_user)
    if branch_id is not None:
        q = q.where((KitchenHall.branch_id == branch_id) | KitchenHall.branch_id.is_(None))
    if is_active is not None:
        q = q.where(KitchenHall.is_active == is_active)
    halls = (await session.execute(q.order_by(KitchenHall.sort_order, KitchenHall.name, KitchenHall.id))).scalars().all()
    names = await _branch_names(session, {h.branch_id for h in halls})
    counts = await svc.hall_counts(session, [h.id for h in halls])
    return [_hall_out(h, names, counts) for h in halls]


@router.post("/halls", response_model=HallResponse, status_code=status.HTTP_201_CREATED)
async def create_hall(
    data: HallCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Yangi xona (zal). Nom filial ichida takrorlanmaydi (400)."""
    _require(current_user, _MANAGE)
    branch_id = await svc.check_branch(session, current_user, data.branch_id)
    if await svc.hall_name_taken(session, current_user, data.name, branch_id):
        raise HTTPException(status_code=400, detail=f"Xona «{data.name}» bu filialda allaqachon bor")
    hall = KitchenHall(name=data.name.strip(), company_id=current_user.company_id, branch_id=branch_id,
                       is_active=data.is_active, sort_order=data.sort_order, note=(data.note or None))
    session.add(hall)
    await session.commit()
    await _notify({"type": "kitchen_layout", "action": "hall_created", "hall_id": hall.id, "branch_id": branch_id})
    names = await _branch_names(session, {branch_id})
    return _hall_out(hall, names, {})


@router.put("/halls/{hall_id}", response_model=HallResponse)
async def update_hall(
    hall_id: int,
    data: HallUpdate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Xonani o'zgartirish — faqat yuborilgan maydonlar."""
    _require(current_user, _MANAGE)
    hall = await svc.get_hall(session, current_user, hall_id)
    branch_id = hall.branch_id
    if data.branch_id is not None:
        branch_id = await svc.check_branch(session, current_user, data.branch_id)
    name = data.name.strip() if data.name is not None else hall.name
    if (name.lower() != hall.name.lower() or branch_id != hall.branch_id) and \
            await svc.hall_name_taken(session, current_user, name, branch_id, exclude_id=hall.id):
        raise HTTPException(status_code=400, detail=f"Xona «{name}» bu filialda allaqachon bor")
    hall.name, hall.branch_id = name, branch_id
    if data.is_active is not None:
        hall.is_active = data.is_active
    if data.sort_order is not None:
        hall.sort_order = data.sort_order
    if data.note is not None:
        hall.note = data.note or None
    await session.commit()
    await _notify({"type": "kitchen_layout", "action": "hall_updated", "hall_id": hall.id, "branch_id": hall.branch_id})
    names = await _branch_names(session, {hall.branch_id})
    return _hall_out(hall, names, await svc.hall_counts(session, [hall.id]))


@router.delete("/halls/{hall_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_hall(
    hall_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Xonani ro'yxatdan olib tashlash (soft) — stollari bilan. Ochiq buyurtmasi bo'lsa 400."""
    _require(current_user, _MANAGE)
    hall = await svc.get_hall(session, current_user, hall_id)
    tables = (await session.execute(
        select(KitchenTable).where(KitchenTable.hall_id == hall.id, KitchenTable.deleted_at.is_(None))
    )).scalars().all()
    if await svc.open_orders_by_table(session, [t.id for t in tables]):
        raise HTTPException(status_code=400, detail=f"kitchen hall {hall.id} has open orders")
    now = datetime.now()
    hall.deleted_at, hall.is_active = now, False
    for t in tables:
        t.deleted_at, t.is_active = now, False
    await session.commit()
    await _notify({"type": "kitchen_layout", "action": "hall_deleted", "hall_id": hall.id, "branch_id": hall.branch_id})


# ---------- Stollar ----------
@router.get("/tables", response_model=list[TableResponse])
async def list_tables(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    hall_id: Optional[int] = Query(None, description="Xona bo'yicha."),
    branch_id: Optional[int] = Query(None, description="Filial bo'yicha (xonaning filiali)."),
    is_active: Optional[bool] = Query(None, description="true — faqat faol."),
    table_status: Optional[str] = Query(None, alias="status", pattern="^(FREE|BUSY)$", description="FREE — bo'sh, BUSY — ochiq buyurtmasi bor."),
):
    """Stollar ro'yxati, har birida holat (FREE/BUSY) va ochiq buyurtma qisqacha. Kassa xaritasi uchun
    GET /kitchen/map qulayroq (xonalar bo'yicha guruhlangan)."""
    q = svc.table_scope(select(KitchenTable).where(KitchenTable.deleted_at.is_(None)), current_user)
    if hall_id is not None:
        q = q.where(KitchenTable.hall_id == hall_id)
    if branch_id is not None:
        q = q.where(KitchenTable.hall_id.in_(select(KitchenHall.id).where(
            (KitchenHall.branch_id == branch_id) | KitchenHall.branch_id.is_(None)).scalar_subquery()))
    if is_active is not None:
        q = q.where(KitchenTable.is_active == is_active)
    tables = (await session.execute(q.order_by(KitchenTable.hall_id, KitchenTable.sort_order, KitchenTable.name, KitchenTable.id))).scalars().all()
    open_by_table = await svc.open_orders_by_table(session, [t.id for t in tables])
    n = await svc.names_for(session, open_by_table.values(), tables=tables)
    out = [svc.table_response(t, n.halls.get(t.hall_id), open_by_table.get(t.id), n) for t in tables]
    if table_status:
        out = [t for t in out if t.status == table_status]
    return out


@router.post("/tables", response_model=TableResponse, status_code=status.HTTP_201_CREATED)
async def create_table(
    data: TableCreate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Yangi stol. Nom xona ichida takrorlanmaydi (400)."""
    _require(current_user, _MANAGE)
    hall = await svc.get_hall(session, current_user, data.hall_id)
    if await svc.table_name_taken(session, hall.id, data.name):
        raise HTTPException(status_code=400, detail=f"Stol «{data.name}» bu xonada allaqachon bor")
    table = KitchenTable(hall_id=hall.id, company_id=hall.company_id, name=data.name.strip(), seats=data.seats,
                         is_active=data.is_active, sort_order=data.sort_order, pos_x=data.pos_x, pos_y=data.pos_y)
    session.add(table)
    await session.commit()
    await _notify({"type": "kitchen_layout", "action": "table_created", "table_id": table.id, "hall_id": hall.id, "branch_id": hall.branch_id})
    return svc.table_response(table, hall, None, svc.Names())


@router.put("/tables/{table_id}", response_model=TableResponse)
async def update_table(
    table_id: int,
    data: TableUpdate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Stolni o'zgartirish (nomi, o'rindiq, xona, o'rin, joylashuv, faol)."""
    _require(current_user, _MANAGE)
    table = await svc.get_table(session, current_user, table_id)
    hall = table.hall
    if data.hall_id is not None and data.hall_id != table.hall_id:
        hall = await svc.get_hall(session, current_user, data.hall_id)
    name = data.name.strip() if data.name is not None else table.name
    if (name.lower() != table.name.lower() or hall.id != table.hall_id) and \
            await svc.table_name_taken(session, hall.id, name, exclude_id=table.id):
        raise HTTPException(status_code=400, detail=f"Stol «{name}» bu xonada allaqachon bor")
    table.hall_id, table.company_id, table.name = hall.id, hall.company_id, name
    for field in ("seats", "is_active", "sort_order", "pos_x", "pos_y"):
        value = getattr(data, field)
        if value is not None:
            setattr(table, field, value)
    await session.commit()
    await _notify({"type": "kitchen_layout", "action": "table_updated", "table_id": table.id, "hall_id": hall.id, "branch_id": hall.branch_id})
    open_order = await svc.open_order_for_table(session, table.id)
    n = await svc.names_for(session, [open_order] if open_order else [], tables=[table])
    return svc.table_response(table, hall, open_order, n)


@router.delete("/tables/{table_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_table(
    table_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Stolni ro'yxatdan olib tashlash (soft). Ochiq buyurtmasi bo'lsa 400 — avval yoping yoki ko'chiring."""
    _require(current_user, _MANAGE)
    table = await svc.get_table(session, current_user, table_id)
    if await svc.open_order_for_table(session, table.id) is not None:
        raise HTTPException(status_code=400, detail=f"kitchen table {table.id} has an open order")
    table.deleted_at, table.is_active = datetime.now(), False
    await session.commit()
    await _notify({"type": "kitchen_layout", "action": "table_deleted", "table_id": table.id, "hall_id": table.hall_id,
                   "branch_id": table.hall.branch_id if table.hall else None})


# ---------- Xarita va navbat ----------
@router.get("/map", response_model=MapResponse)
async def table_map(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None, description="Filial; berilmasa tokendagi filial (filialsiz rahbar — hammasi)."),
    include_inactive: bool = Query(False, description="true — nofaol xona/stollar ham."),
):
    """Stol xaritasi — kassa dasturining oshxona bosh ekrani: xonalar → stollar (FREE/BUSY, ochiq hisob
    summasi, berilmagan taomlar soni), stolsiz ochiq buyurtmalar, umumiy ko'rsatkichlar.
    Jonli kanalda `kitchen_order` / `kitchen_layout` hodisasi kelganda qayta so'raladi."""
    bid = branch_id if branch_id is not None else current_user.branch_id
    return await svc.build_map(session, current_user, bid, include_inactive=include_inactive)


@router.get("/queue", response_model=list[QueueItem])
async def kitchen_queue(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None, description="Filial; berilmasa tokendagi filial."),
    hall_id: Optional[int] = Query(None, description="Faqat shu xonaning stollari."),
    statuses: str = Query("NEW,COOKING,READY", alias="status", description="Vergul bilan: NEW, COOKING, READY, SERVED."),
    limit: int = Query(500, ge=1),
):
    """Oshxona ekrani: ochiq buyurtmalardagi taomlar (eski birinchi) — qaysi stol, qancha kutyapti.
    Holatni `PATCH /kitchen/orders/{id}/items/{item_id}` (`status`) bilan o'zgartiradi."""
    wanted: list[KitchenItemStatus] = []
    for raw in (statuses or "").split(","):
        raw = raw.strip().upper()
        if not raw:
            continue
        try:
            wanted.append(KitchenItemStatus(raw))
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Noma'lum holat: {raw}. Mumkin: NEW, COOKING, READY, SERVED, CANCELLED")
    if not wanted:
        wanted = list(svc.PENDING_ITEM_STATUSES)
    bid = branch_id if branch_id is not None else current_user.branch_id
    return await svc.queue(session, current_user, branch_id=bid, hall_id=hall_id, statuses=wanted, limit=clamp_limit(limit))


# ---------- Buyurtmalar ----------
@router.get("/orders", response_model=list[OrderResponse])
async def list_orders(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    order_status: Optional[KitchenOrderStatus] = Query(None, alias="status", description="OPEN / CLOSED / CANCELLED; berilmasa hammasi."),
    table_id: Optional[int] = Query(None),
    branch_id: Optional[int] = Query(None),
    customer_id: Optional[int] = Query(None),
    date_from: Optional[datetime] = Query(None, description="Ochilgan vaqti ≥ (kassa vaqti)."),
    date_to: Optional[datetime] = Query(None, description="Ochilgan vaqti < ."),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1),
):
    """Buyurtmalar (yangisi birinchi) — kassa «Ochiq hisoblar» ro'yxati va tarix."""
    q = svc.order_scope(svc._order_query().where(KitchenOrder.deleted_at.is_(None)), current_user)
    if order_status is not None:
        q = q.where(KitchenOrder.status == order_status)
    if table_id is not None:
        q = q.where(KitchenOrder.table_id == table_id)
    if branch_id is not None:
        q = q.where(KitchenOrder.branch_id == branch_id)
    if customer_id is not None:
        q = q.where(KitchenOrder.customer_id == customer_id)
    if date_from is not None:
        q = q.where(KitchenOrder.opened_at >= date_from.replace(tzinfo=None))
    if date_to is not None:
        q = q.where(KitchenOrder.opened_at < date_to.replace(tzinfo=None))
    rows = (await session.execute(q.order_by(KitchenOrder.id.desc()).offset(skip).limit(clamp_limit(limit)))).scalars().all()
    n = await svc.names_for(session, rows)
    return [svc.order_response(o, n) for o in rows]


async def _respond(session: AsyncSession, order: KitchenOrder) -> OrderResponse:
    n = await svc.names_for(session, [order])
    return svc.order_response(order, n)


@router.post("/orders", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
async def open_order(
    data: OrderOpen,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Buyurtma ochish (stolga yoki stolsiz), boshlang'ich taomlar bilan. `external_id` bo'yicha idempotent:
    o'sha kod qayta kelsa mavjud buyurtma qaytadi. Band stol → 409 KITCHEN_TABLE_BUSY."""
    _require(current_user, _ORDER_ROLES)
    try:
        order, created = await svc.open_order(session, current_user, data)
        if created:
            await session.commit()
    except IntegrityError:
        await session.rollback()
        order = await svc.get_order_by_external_id(session, data.external_id or "")
        if order is None:
            raise HTTPException(status_code=409, detail="Duplicate kitchen order conflict")
        created = False
    if created:
        await _notify(_order_event("opened", order))
    return await _respond(session, order)


@router.get("/orders/by-external-id/{external_id}", response_model=OrderResponse)
async def get_order_by_external(
    external_id: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Kassa bergan kod bo'yicha buyurtma (offline qayta ulanishda holatni tekshirish)."""
    order = (await session.execute(svc.order_scope(
        svc._order_query().where(KitchenOrder.external_id == external_id, KitchenOrder.deleted_at.is_(None)), current_user
    ))).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=404, detail="Buyurtma topilmadi")
    return await _respond(session, order)


@router.get("/orders/{order_id}", response_model=OrderResponse)
async def get_order(
    order_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Bitta buyurtma: taomlar (holati bilan), stol, mijoz, yopilgan bo'lsa sotuv."""
    order = await svc.get_order(session, current_user, order_id)
    return await _respond(session, order)


@router.patch("/orders/{order_id}", response_model=OrderResponse)
async def update_order(
    order_id: int,
    data: OrderUpdate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Mehmonlar soni, mijoz, izoh, umumiy chegirma (faqat OPEN)."""
    _require(current_user, _ORDER_ROLES)
    order = await svc.get_order(session, current_user, order_id, for_update=True)
    svc._ensure_open(order)
    if data.guests is not None:
        order.guests = data.guests
    if data.clear_customer:
        order.customer_id = None
    elif data.customer_id is not None:
        await svc._check_customer(session, current_user, data.customer_id)
        order.customer_id = data.customer_id
    if data.note is not None:
        order.note = data.note or None
    if data.discount_amount is not None:
        order.discount_amount = data.discount_amount
        svc.recalc(order)
    await session.commit()
    await _notify(_order_event("updated", order))
    return await _respond(session, order)


@router.post("/orders/{order_id}/items", response_model=OrderResponse)
async def add_items(
    order_id: int,
    data: OrderItemsAdd,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Taom qo'shish (yangi «yuborish» — `course` oshadi); qatorlar NEW holatda oshxona navbatiga tushadi."""
    _require(current_user, _ORDER_ROLES)
    order = await svc.get_order(session, current_user, order_id, for_update=True)
    await svc.add_items(session, current_user, order, data.items)
    await session.commit()
    await _notify(_order_event("items_added", order, count=len(data.items)))
    return await _respond(session, order)


def _item_of(order: KitchenOrder, item_id: int):
    item = next((i for i in order.items if i.id == item_id), None)
    if item is None:
        raise HTTPException(status_code=404, detail="Buyurtma qatori topilmadi")
    return item


@router.patch("/orders/{order_id}/items/{item_id}", response_model=OrderResponse)
async def update_item(
    order_id: int,
    item_id: int,
    data: OrderItemUpdate,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Qatorni o'zgartirish. `status` (NEW → COOKING → READY → SERVED) — oshxona ekrani, istalgan hisob;
    miqdor/narx/chegirma/izoh — buyurtma rollari. `status: CANCELLED` — DELETE kabi."""
    order = await svc.get_order(session, current_user, order_id, for_update=True)
    item = _item_of(order, item_id)
    money = any(v is not None for v in (data.quantity, data.price, data.discount, data.note))
    if money:
        _require(current_user, _ORDER_ROLES)
    if data.status == KitchenItemStatus.CANCELLED:
        _require(current_user, _ORDER_ROLES)
        if item.status != KitchenItemStatus.NEW and not _may_void(current_user):
            raise HTTPException(status_code=403, detail="Tayyorlanayotgan/berilgan taomni faqat asosiy kassir yoki menejer olib tashlaydi")
    svc.update_item(order, item, quantity=data.quantity, price=data.price, discount=data.discount,
                    note=data.note, status=data.status)
    await session.commit()
    await _notify(_order_event("item_updated", order, item_id=item.id,
                               item_status=getattr(item.status, "value", item.status)))
    return await _respond(session, order)


@router.delete("/orders/{order_id}/items/{item_id}", response_model=OrderResponse)
async def remove_item(
    order_id: int,
    item_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Taomni olib tashlash (qator CANCELLED — hisobdan chiqadi, yozuv qoladi). NEW qatorni buyurtma rollari;
    tayyorlanayotgan/berilganini — asosiy kassir yoki menejer."""
    _require(current_user, _ORDER_ROLES)
    order = await svc.get_order(session, current_user, order_id, for_update=True)
    item = _item_of(order, item_id)
    if item.status != KitchenItemStatus.NEW and not _may_void(current_user):
        raise HTTPException(status_code=403, detail="Tayyorlanayotgan/berilgan taomni faqat asosiy kassir yoki menejer olib tashlaydi")
    svc.cancel_item(order, item)
    await session.commit()
    await _notify(_order_event("item_removed", order, item_id=item.id))
    return await _respond(session, order)


@router.post("/orders/{order_id}/move", response_model=OrderResponse)
async def move_order(
    order_id: int,
    data: OrderMove,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Buyurtmani boshqa bo'sh stolga ko'chirish. Band stol → 409."""
    _require(current_user, _ORDER_ROLES)
    order = await svc.get_order(session, current_user, order_id, for_update=True)
    old = order.table_id
    await svc.move_order(session, current_user, order, data.table_id)
    await session.commit()
    await _notify(_order_event("moved", order, from_table_id=old))
    return await _respond(session, order)


@router.post("/orders/{order_id}/close", response_model=OrderCloseResponse)
async def close_order(
    order_id: int,
    data: OrderClose,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Hisobni yopish: faol taomlardan ODDIY SOTUV yaratiladi (POST /sales/ bilan bir xil: qoldiq yechiladi,
    mijozning to'lanmagan qismi qarz, fiskal kutiladi, 1C navbatiga tushadi), buyurtma CLOSED, stol bo'shaydi.
    `payments[]` yig'indisi hisobga teng bo'lishi shart (400 KITCHEN_PAYMENTS_MISMATCH); bo'sh va mijoz bor —
    butun summa qarz. Takroriy so'rov — mavjud sotuv, `created: false`."""
    _require(current_user, _ORDER_ROLES)
    from apps.sale.routes import ensure_can_sell
    ensure_can_sell(current_user)          # sotish huquqi o'chirilgan kassir hisobni yopmaydi (403 SALE_NOT_ALLOWED)
    order = await svc.get_order(session, current_user, order_id, for_update=True)
    try:
        sale, created = await svc.close_order(session, current_user, order, data)
        await session.commit()
        if created:
            await publish_negative_sale(sale)        # minusga sotilgan qatorlar — MXManager / Telegram
            await accrue_after_sale(session, sale)   # kashbek — alohida tranzaksiyada
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Duplicate sale conflict")
    if created:
        await _notify(_order_event("closed", order, sale_id=sale.id, sale_external_id=sale.external_id))
    order = await svc.get_order(session, current_user, order_id)
    return OrderCloseResponse(order=await _respond(session, order), sale_id=sale.id, sale_external_id=sale.external_id,
                              created=created, total_amount=sale.total_amount)


@router.post("/orders/{order_id}/cancel", response_model=OrderResponse)
async def cancel_order(
    order_id: int,
    data: OrderCancel,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Sotuvsiz bekor qilish (stol bo'shaydi, qatorlar tarixda qoladi). Bo'sh buyurtmani buyurtma rollari;
    taomli buyurtmani — asosiy kassir, menejer, admin, CEO."""
    _require(current_user, _ORDER_ROLES)
    order = await svc.get_order(session, current_user, order_id, for_update=True)
    if svc.active_items(order) and not _may_void(current_user):
        raise HTTPException(status_code=403, detail="Taomli buyurtmani faqat asosiy kassir yoki menejer bekor qiladi")
    svc.cancel_order(order, current_user, data.reason)
    await session.commit()
    await _notify(_order_event("cancelled", order))
    return await _respond(session, order)
