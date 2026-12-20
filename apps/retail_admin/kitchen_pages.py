"""Retail admin — Oshxona: «Xonalar va stollar» (tuzish), ochiq hisoblar va buyurtma sahifasi.

Alohida router (`apps/retail_admin/routes.py` 10k qatordan oshmasin); `_render`/`_redirect` va
ruxsat (`get_admin_user`, bo'lim `kitchen`) o'sha moduldan. Navigatsiyada bo'lim faqat oshxona
(KITCHEN) kompaniyasida ko'rinadi; manzil orqali rol ruxsati bo'lsa har kompaniyada ochiladi.
"""
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.branch.models import Branch
from apps.kitchen import services as svc
from apps.kitchen.models import KitchenHall, KitchenItemStatus, KitchenOrder, KitchenOrderStatus, KitchenTable
from apps.kitchen.v2.models import KitchenEvent, KitchenFloor, KitchenOrderReturn, KitchenStation, KitchenTicket
from apps.kitchen.v2.transport import now_utc
from apps.realtime.bus import publish as publish_realtime
from apps.retail_admin.di import can_write, get_admin_user
from apps.retail_admin.kitchen_v2_pages import FIN_LABELS, KIT_LABELS, OCC_LABELS, PLACE_LABELS, _local, floors_for, reservations_today
from apps.retail_admin.routes import (
    READONLY_ERR, _branches_for, _cid, _company_branch_ids_subq, _parse_date, _qs, _redirect, _render,
)
from apps.user.models import User
from config import tenancy
from config.database import get_async_session

router = APIRouter(prefix="/retail-admin", tags=["Retail Admin"], include_in_schema=False)

STATUS_LABELS = {"OPEN": "ochiq", "CLOSED": "yopilgan", "CANCELLED": "bekor"}
ITEM_LABELS = {"NEW": "yangi", "COOKING": "tayyorlanmoqda", "READY": "tayyor", "SERVED": "berildi", "CANCELLED": "bekor"}
PLACE_TYPES = ("TABLE", "ROOM", "SUPA")


def _layout_event(session: AsyncSession, branch_id: Optional[int], **payload) -> None:
    """V2 ilovalar (ofitsiant/kassa) uchun outbox hodisasi — admin paneldan tuzilma o'zgarsa xarita yangilansin."""
    session.add(KitchenEvent(branch_id=branch_id, type="layout.changed", payload=payload, occurred_at=now_utc()))


def _bump(row) -> None:
    row.version = int(getattr(row, "version", 1) or 1) + 1


async def _floor_ok(session: AsyncSession, user: User, raw: str) -> Optional[int]:
    """Formadagi qavat — kompaniya filialiniki bo'lsin; bo'sh — qavatsiz."""
    if not raw.isdigit():
        return None
    q = select(KitchenFloor.id).where(KitchenFloor.id == int(raw), KitchenFloor.deleted_at.is_(None))
    if _cid(user) is not None:
        q = q.where(KitchenFloor.branch_id.in_(_company_branch_ids_subq(user)))
    return (await session.execute(q)).scalar_one_or_none()


async def _notify(event: dict) -> None:
    try:
        await publish_realtime(tenancy.effective_tenant_id(), event)
    except Exception:  # noqa: BLE001
        pass


def _halls_in_scope(user: User):
    q = select(KitchenHall).where(KitchenHall.deleted_at.is_(None))
    if _cid(user) is not None:
        q = q.where((KitchenHall.company_id == _cid(user)) | KitchenHall.company_id.is_(None))
    return q


def _orders_in_scope(user: User):
    q = svc._order_query().where(KitchenOrder.deleted_at.is_(None))
    if _cid(user) is not None:
        q = q.where((KitchenOrder.company_id == _cid(user)) | KitchenOrder.company_id.is_(None))
    return q


async def _hall(session: AsyncSession, user: User, hall_id: int) -> KitchenHall | None:
    return (await session.execute(_halls_in_scope(user).where(KitchenHall.id == hall_id))).scalar_one_or_none()


async def _table(session: AsyncSession, user: User, table_id: int) -> KitchenTable | None:
    halls = _halls_in_scope(user).with_only_columns(KitchenHall.id).scalar_subquery()
    return (await session.execute(
        select(KitchenTable).where(KitchenTable.id == table_id, KitchenTable.deleted_at.is_(None),
                                   KitchenTable.hall_id.in_(halls))
    )).scalar_one_or_none()


async def _branch_ok(session: AsyncSession, user: User, raw: str) -> Optional[int]:
    """Formadagi filial — kompaniyaniki bo'lsin; bo'sh — umumiy."""
    if not raw.isdigit():
        return None
    b_id = int(raw)
    if _cid(user) is None:
        return b_id
    ok = (await session.execute(select(Branch.id).where(Branch.id == b_id, Branch.id.in_(_company_branch_ids_subq(user))))).scalar_one_or_none()
    return b_id if ok is not None else None


# ---------- Xonalar va stollar ----------
@router.get("/kitchen", response_class=HTMLResponse)
async def kitchen_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    qp = request.query_params
    branch_filter = qp.get("branch", "")
    hq = _halls_in_scope(user)
    if branch_filter.isdigit():
        hq = hq.where((KitchenHall.branch_id == int(branch_filter)) | KitchenHall.branch_id.is_(None))
    elif branch_filter == "none":
        hq = hq.where(KitchenHall.branch_id.is_(None))
    halls = (await session.execute(hq.order_by(KitchenHall.branch_id, KitchenHall.sort_order, KitchenHall.name))).scalars().all()
    tables: list[KitchenTable] = []
    if halls:
        tables = (await session.execute(
            select(KitchenTable).where(KitchenTable.hall_id.in_([h.id for h in halls]), KitchenTable.deleted_at.is_(None))
            .order_by(KitchenTable.sort_order, KitchenTable.name, KitchenTable.id)
        )).scalars().all()
    open_by_table = await svc.open_orders_by_table(session, [t.id for t in tables])
    res_by_table = await reservations_today(session, [t.id for t in tables])
    takeaway = (await session.execute(
        _orders_in_scope(user).where(KitchenOrder.status == KitchenOrderStatus.OPEN, KitchenOrder.table_id.is_(None))
        .order_by(KitchenOrder.opened_at)
    )).scalars().all()
    n = await svc.names_for(session, list(open_by_table.values()) + list(takeaway), tables=tables)
    by_hall: dict[int, list] = {}
    for t in tables:
        r = res_by_table.get(t.id)
        by_hall.setdefault(t.hall_id, []).append({"t": t, "open": open_by_table.get(t.id),
                                                  "res_text": f"bron {_local(r.starts_at)[-5:]} · {r.customer_name}" if r else None})
    branches = await _branches_for(session, user)
    branch_names = dict((await session.execute(select(Branch.id, Branch.name))).all())
    floors = await floors_for(session, [b.id for b in branches])
    if branch_filter.isdigit():
        floors = [f for f in floors if f.branch_id == int(branch_filter)]
    floor_names = {f.id: f.name for f in floors}
    groups = [{"hall": h, "tables": by_hall.get(h.id, []),
               "busy": sum(1 for x in by_hall.get(h.id, []) if x["open"]),
               "branch_name": branch_names.get(h.branch_id, f"#{h.branch_id}") if h.branch_id is not None else "— umumiy —"}
              for h in halls]
    open_orders = list(open_by_table.values()) + list(takeaway)
    stats = {
        "halls": len(halls), "tables": len(tables), "busy": len(open_by_table), "free": len(tables) - len(open_by_table),
        "open_orders": len(open_orders), "open_total": sum((Decimal(o.total_amount or 0) for o in open_orders), Decimal("0")),
    }
    return _render(request, "kitchen.html", user, groups=groups, halls=halls, stats=stats, takeaway=[svc.brief(o, n) for o in takeaway],
                   branches=branches, branch_names=branch_names, branch_filter=branch_filter, qs=_qs(request),
                   status_labels=STATUS_LABELS, floors=floors, floor_names=floor_names, place_labels=PLACE_LABELS,
                   reserved=len(res_by_table))


@router.post("/kitchen/halls/create")
async def hall_create(
    name: str = Form(...),
    branch_id: str = Form(""),
    note: str = Form(""),
    floor_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/kitchen", err=READONLY_ERR)
    name = name.strip()
    if not name:
        return _redirect("/kitchen", err="Xona nomi bo'sh")
    b_id = await _branch_ok(session, user, branch_id)
    f_id = await _floor_ok(session, user, floor_id)
    dup = (await session.execute(_halls_in_scope(user).where(
        func.lower(KitchenHall.name) == name.lower(),
        KitchenHall.branch_id == b_id if b_id is not None else KitchenHall.branch_id.is_(None)))).scalar_one_or_none()
    if dup:
        return _redirect("/kitchen", err=f"«{name}» bu filialda allaqachon bor")
    session.add(KitchenHall(name=name, branch_id=b_id, company_id=_cid(user), note=(note.strip() or None), floor_id=f_id))
    _layout_event(session, b_id, kind="hall")
    await session.commit()
    await _notify({"type": "kitchen_layout", "action": "hall_created", "branch_id": b_id})
    return _redirect("/kitchen", msg=f"Xona «{name}» qo'shildi")


@router.post("/kitchen/halls/{hall_id}/update")
async def hall_update(
    hall_id: int,
    name: str = Form(...),
    branch_id: str = Form(""),
    sort_order: str = Form("0"),
    note: str = Form(""),
    floor_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/kitchen", err=READONLY_ERR)
    hall = await _hall(session, user, hall_id)
    if hall is None:
        return _redirect("/kitchen", err="Xona topilmadi")
    hall.name = name.strip() or hall.name
    hall.branch_id = await _branch_ok(session, user, branch_id)
    hall.sort_order = int(sort_order) if sort_order.isdigit() else 0
    hall.note = note.strip() or None
    hall.floor_id = await _floor_ok(session, user, floor_id)
    _bump(hall)
    _layout_event(session, hall.branch_id, kind="hall", hall_id=hall.id)
    await session.commit()
    await _notify({"type": "kitchen_layout", "action": "hall_updated", "hall_id": hall.id, "branch_id": hall.branch_id})
    return _redirect("/kitchen", msg="Saqlandi")


@router.post("/kitchen/halls/{hall_id}/toggle")
async def hall_toggle(
    hall_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/kitchen", err=READONLY_ERR)
    hall = await _hall(session, user, hall_id)
    if hall is None:
        return _redirect("/kitchen", err="Xona topilmadi")
    hall.is_active = not hall.is_active
    _bump(hall)
    _layout_event(session, hall.branch_id, kind="hall", hall_id=hall.id)
    await session.commit()
    await _notify({"type": "kitchen_layout", "action": "hall_updated", "hall_id": hall.id, "branch_id": hall.branch_id})
    return _redirect("/kitchen", msg="Holat o'zgartirildi")


@router.post("/kitchen/halls/{hall_id}/delete")
async def hall_delete(
    hall_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Xona va stollari ro'yxatdan olib tashlanadi (soft). Ochiq buyurtma bo'lsa — rad."""
    if not can_write(user):
        return _redirect("/kitchen", err=READONLY_ERR)
    hall = await _hall(session, user, hall_id)
    if hall is None:
        return _redirect("/kitchen", err="Xona topilmadi")
    tables = (await session.execute(select(KitchenTable).where(KitchenTable.hall_id == hall.id, KitchenTable.deleted_at.is_(None)))).scalars().all()
    if await svc.open_orders_by_table(session, [t.id for t in tables]):
        return _redirect("/kitchen", err=f"«{hall.name}» stollarida ochiq buyurtma bor — avval yoping")
    now = datetime.now()
    hall.deleted_at, hall.is_active = now, False
    for t in tables:
        t.deleted_at, t.is_active = now, False
    _layout_event(session, hall.branch_id, kind="hall", hall_id=hall.id, deleted=True)
    await session.commit()
    await _notify({"type": "kitchen_layout", "action": "hall_deleted", "hall_id": hall.id, "branch_id": hall.branch_id})
    return _redirect("/kitchen", msg=f"Xona «{hall.name}» ro'yxatdan olib tashlandi (buyurtmalar tarixi saqlanadi)")


@router.post("/kitchen/tables/create")
async def table_create(
    hall_id: str = Form(...),
    name: str = Form(...),
    seats: str = Form("4"),
    count: str = Form("1"),
    place_type: str = Form("TABLE"),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Bitta stol, yoki `count` > 1 bo'lsa ketma-ket raqamli stollar («5», «6», «7» …) — tez tuzish.
    `place_type` — TABLE (stol) | ROOM (xona) | SUPA (so'ri), v2 xaritasi uchun."""
    if not can_write(user):
        return _redirect("/kitchen", err=READONLY_ERR)
    hall = await _hall(session, user, int(hall_id)) if hall_id.isdigit() else None
    if hall is None:
        return _redirect("/kitchen", err="Xona topilmadi")
    name = name.strip()
    if not name:
        return _redirect("/kitchen", err="Stol nomi bo'sh")
    n_seats = int(seats) if seats.isdigit() else 4
    n_count = min(max(int(count) if count.isdigit() else 1, 1), 100)
    names = [name]
    if n_count > 1:
        if not name.isdigit():
            return _redirect("/kitchen", err="Bir nechta stol uchun nom raqam bo'lsin (masalan 1) — 1, 2, 3 … yaratiladi")
        names = [str(int(name) + i) for i in range(n_count)]
    created = 0
    for nm in names:
        if await svc.table_name_taken(session, hall.id, nm):
            continue
        session.add(KitchenTable(hall_id=hall.id, company_id=hall.company_id, name=nm, seats=n_seats,
                                 place_type=place_type if place_type in PLACE_TYPES else "TABLE"))
        created += 1
    _layout_event(session, hall.branch_id, kind="place", hall_id=hall.id)
    await session.commit()
    await _notify({"type": "kitchen_layout", "action": "table_created", "hall_id": hall.id, "branch_id": hall.branch_id})
    if created == 0:
        return _redirect("/kitchen", err=f"«{name}» bu xonada allaqachon bor")
    return _redirect("/kitchen", msg=f"{created} ta stol qo'shildi" if created > 1 else f"Stol «{names[0]}» qo'shildi")


@router.post("/kitchen/tables/{table_id}/update")
async def table_update(
    table_id: int,
    name: str = Form(...),
    hall_id: str = Form(""),
    seats: str = Form("4"),
    sort_order: str = Form("0"),
    place_type: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/kitchen", err=READONLY_ERR)
    table = await _table(session, user, table_id)
    if table is None:
        return _redirect("/kitchen", err="Stol topilmadi")
    if hall_id.isdigit() and int(hall_id) != table.hall_id:
        hall = await _hall(session, user, int(hall_id))
        if hall is None:
            return _redirect("/kitchen", err="Xona topilmadi")
        table.hall_id, table.company_id = hall.id, hall.company_id
    new_name = name.strip() or table.name
    if new_name.lower() != table.name.lower() and await svc.table_name_taken(session, table.hall_id, new_name, exclude_id=table.id):
        return _redirect("/kitchen", err=f"«{new_name}» bu xonada allaqachon bor")
    table.name = new_name
    table.seats = int(seats) if seats.isdigit() else table.seats
    table.sort_order = int(sort_order) if sort_order.isdigit() else 0
    if place_type in PLACE_TYPES:
        table.place_type = place_type
    _bump(table)
    hall_b = (await session.execute(select(KitchenHall.branch_id).where(KitchenHall.id == table.hall_id))).scalar_one_or_none()
    _layout_event(session, hall_b, kind="place", place_id=table.id)
    await session.commit()
    await _notify({"type": "kitchen_layout", "action": "table_updated", "table_id": table.id, "hall_id": table.hall_id})
    return _redirect("/kitchen", msg="Saqlandi")


@router.post("/kitchen/tables/{table_id}/toggle")
async def table_toggle(
    table_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/kitchen", err=READONLY_ERR)
    table = await _table(session, user, table_id)
    if table is None:
        return _redirect("/kitchen", err="Stol topilmadi")
    table.is_active = not table.is_active
    _bump(table)
    hall_b = (await session.execute(select(KitchenHall.branch_id).where(KitchenHall.id == table.hall_id))).scalar_one_or_none()
    _layout_event(session, hall_b, kind="place", place_id=table.id)
    await session.commit()
    await _notify({"type": "kitchen_layout", "action": "table_updated", "table_id": table.id, "hall_id": table.hall_id})
    return _redirect("/kitchen", msg="Holat o'zgartirildi")


@router.post("/kitchen/tables/{table_id}/delete")
async def table_delete(
    table_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/kitchen", err=READONLY_ERR)
    table = await _table(session, user, table_id)
    if table is None:
        return _redirect("/kitchen", err="Stol topilmadi")
    if await svc.open_order_for_table(session, table.id) is not None:
        return _redirect("/kitchen", err=f"Stol «{table.name}» da ochiq buyurtma bor — avval yoping yoki ko'chiring")
    table.deleted_at, table.is_active = datetime.now(), False
    hall_b = (await session.execute(select(KitchenHall.branch_id).where(KitchenHall.id == table.hall_id))).scalar_one_or_none()
    _layout_event(session, hall_b, kind="place", place_id=table.id, deleted=True)
    await session.commit()
    await _notify({"type": "kitchen_layout", "action": "table_deleted", "table_id": table.id, "hall_id": table.hall_id})
    return _redirect("/kitchen", msg=f"Stol «{table.name}» ro'yxatdan olib tashlandi")


# ---------- Buyurtmalar ----------
@router.get("/kitchen/orders", response_class=HTMLResponse)
async def kitchen_orders_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    qp = request.query_params
    status_f = (qp.get("status") or "OPEN").upper()
    branch_filter = qp.get("branch", "")
    q = _orders_in_scope(user)
    if status_f in STATUS_LABELS:
        q = q.where(KitchenOrder.status == KitchenOrderStatus(status_f))
    else:
        status_f = "ALL"
    if branch_filter.isdigit():
        q = q.where(KitchenOrder.branch_id == int(branch_filter))
    flow = qp.get("flow", "")
    if flow in ("1", "2"):
        q = q.where(KitchenOrder.workflow_version == int(flow))
    frm = _parse_date(qp.get("from"))
    to = _parse_date(qp.get("to"))
    if status_f != "OPEN":
        # Yopilgan/bekor qilinganlar — davr bo'yicha (sukut: oxirgi 7 kun)
        if frm is None and to is None:
            frm = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=7)
    if frm is not None:
        q = q.where(KitchenOrder.opened_at >= frm)
    if to is not None:
        q = q.where(KitchenOrder.opened_at < to + timedelta(days=1))
    rows = (await session.execute(q.order_by(KitchenOrder.id.desc()).limit(300))).scalars().all()
    n = await svc.names_for(session, rows)
    orders = [svc.order_response(o, n) for o in rows]
    branches = await _branches_for(session, user)
    branch_names = dict((await session.execute(select(Branch.id, Branch.name))).all())
    total = sum((o.total_amount for o in orders), Decimal("0"))
    return _render(request, "kitchen_orders.html", user, orders=orders, total=total, branches=branches, branch_names=branch_names,
                   branch_filter=branch_filter, status_filter=status_f, status_labels=STATUS_LABELS, item_labels=ITEM_LABELS,
                   from_=frm.strftime("%Y-%m-%d") if frm else "", to=to.strftime("%Y-%m-%d") if to else "", qs=_qs(request),
                   orm={o.id: o for o in rows}, flow=flow, fin_labels=FIN_LABELS, kit_labels=KIT_LABELS, occ_labels=OCC_LABELS)


@router.get("/kitchen/orders/{order_id}", response_class=HTMLResponse)
async def kitchen_order_page(
    order_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    order = (await session.execute(_orders_in_scope(user).where(KitchenOrder.id == order_id))).scalar_one_or_none()
    if order is None:
        return _redirect("/kitchen/orders", err="Buyurtma topilmadi")
    n = await svc.names_for(session, [order])
    branch_names = dict((await session.execute(select(Branch.id, Branch.name))).all())
    tickets, returns, station_names = [], [], {}
    if order.workflow_version == 2:
        tickets = (await session.execute(select(KitchenTicket).where(KitchenTicket.order_id == order.id).order_by(KitchenTicket.id))).scalars().all()
        returns = (await session.execute(select(KitchenOrderReturn).where(KitchenOrderReturn.order_id == order.id).order_by(KitchenOrderReturn.id))).scalars().all()
        sids = {t.station_id for t in tickets if t.station_id} | {i.station_id for i in order.items if i.station_id}
        if sids:
            station_names = dict((await session.execute(select(KitchenStation.id, KitchenStation.name).where(KitchenStation.id.in_(sids)))).all())
        cook_ids = {t.claimed_by for t in tickets if t.claimed_by}
        cooks = {}
        if cook_ids:
            cooks = {u.id: (u.first_name or u.username) for u in (await session.execute(select(User).where(User.id.in_(cook_ids)))).scalars().all()}
        tickets = [{"t": t, "station": station_names.get(t.station_id, "bo'limsiz") if t.station_id else "bo'limsiz", "cook": cooks.get(t.claimed_by, "—"),
                    "items": [i for i in order.items if i.ticket_id == t.id]} for t in tickets]
    return _render(request, "kitchen_order_detail.html", user, o=svc.order_response(order, n), order=order,
                   branch_names=branch_names, status_labels=STATUS_LABELS, item_labels=ITEM_LABELS,
                   pending=sum(1 for i in order.items if i.status in svc.PENDING_ITEM_STATUSES),
                   cancelled_items=sum(1 for i in order.items if i.status == KitchenItemStatus.CANCELLED),
                   v2=order.workflow_version == 2, tickets=tickets, returns=returns, station_names=station_names,
                   fin_labels=FIN_LABELS, kit_labels=KIT_LABELS, occ_labels=OCC_LABELS, fmt_local=_local)


@router.post("/kitchen/orders/{order_id}/cancel")
async def kitchen_order_cancel(
    order_id: int,
    reason: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Ochiq buyurtmani sotuvsiz bekor qilish (admin panel — yozish huquqi bilan)."""
    target = f"/kitchen/orders/{order_id}"
    if not can_write(user):
        return _redirect(target, err=READONLY_ERR)
    order = (await session.execute(_orders_in_scope(user).where(KitchenOrder.id == order_id))).scalar_one_or_none()
    if order is None:
        return _redirect("/kitchen/orders", err="Buyurtma topilmadi")
    if not order.is_open:
        return _redirect(target, err="Buyurtma ochiq emas")
    if order.workflow_version == 2:
        return _redirect(target, err="Bu v2 buyurtma — ofitsiant/kassir ilovasidan boshqariladi; mijoz ketgan bo'lsa «Joyni bo'shatish» ni ishlating")
    svc.cancel_order(order, user, reason.strip() or None)
    await session.commit()
    await _notify({"type": "kitchen_order", "action": "cancelled", "order_id": order.id, "external_id": order.external_id,
                   "table_id": order.table_id, "branch_id": order.branch_id, "status": "CANCELLED"})
    return _redirect(target, msg="Buyurtma bekor qilindi — stol bo'shadi")
