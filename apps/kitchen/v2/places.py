"""Joylar: qavat → hudud (zal) → xizmat joyi (stol / xona / so'ri), bron, seating, xarita.

Mavjud v1 jadvallari qayta ishlatiladi: `kitchen_halls` (hudud), `kitchen_tables` (joy, `place_type`).
V2'da hudud filialsiz bo'lmaydi — legacy `branch_id IS NULL` hududlar v2'da ko'rinmaydi.
Bandlik: `kitchen_seatings` (bitta joyda bitta OCCUPIED — DB unikal indeks). V1 orqali ochilgan
OPEN buyurtma ham joyni band deb hisoblanadi (ikki yo'l bir-birini ko'radi).
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Iterable, Optional

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.kitchen.models import KitchenHall, KitchenOrder, KitchenTable
from apps.kitchen.v2 import errors as E
from apps.kitchen.v2.models import KitchenFloor, KitchenReservation, KitchenSeating
from apps.kitchen.v2.schemas import (
    MapNextReservation, MapOrderBrief, MapPlaceOut, MapReservationBrief, PlaceOut, ReservationOut,
)
from apps.kitchen.v2.transport import Ctx, bump, check_version, emit, now_utc

PLACE_TYPES = ("TABLE", "ROOM", "SUPA")
RESERVED_LOOKAHEAD = timedelta(hours=12)


# ---------- qavatlar ----------
def floors_q(branch_id: int):
    return select(KitchenFloor).where(KitchenFloor.branch_id == branch_id, KitchenFloor.deleted_at.is_(None))


async def get_floor(session: AsyncSession, ctx: Ctx, floor_id: int, *, lock: bool = False) -> KitchenFloor:
    q = floors_q(ctx.require_branch()).where(KitchenFloor.id == floor_id)
    if lock:
        q = q.with_for_update()
    row = (await session.execute(q)).scalar_one_or_none()
    if row is None:
        raise E.not_found("Qavat topilmadi")
    return row


async def floor_in_use(session: AsyncSession, floor_id: int) -> bool:
    halls = select(KitchenHall.id).where(KitchenHall.floor_id == floor_id, KitchenHall.deleted_at.is_(None),
                                         KitchenHall.is_active.is_(True))
    return (await session.execute(select(func.count()).select_from(halls.subquery()))).scalar() > 0


# ---------- hududlar ----------
def halls_q(branch_id: int):
    return select(KitchenHall).where(KitchenHall.branch_id == branch_id, KitchenHall.deleted_at.is_(None))


async def get_hall(session: AsyncSession, ctx: Ctx, hall_id: int, *, lock: bool = False) -> KitchenHall:
    q = halls_q(ctx.require_branch()).where(KitchenHall.id == hall_id)
    if lock:
        q = q.with_for_update()
    row = (await session.execute(q)).scalar_one_or_none()
    if row is None:
        raise E.not_found("Hudud topilmadi")
    return row


def hall_out(h: KitchenHall) -> dict:
    return {"id": h.id, "branch_id": h.branch_id, "floor_id": h.floor_id, "name": h.name, "is_active": h.is_active,
            "sort_order": h.sort_order, "version": h.version}


# ---------- joylar ----------
def places_q(branch_id: int):
    return (select(KitchenTable).join(KitchenHall, KitchenHall.id == KitchenTable.hall_id)
            .where(KitchenHall.branch_id == branch_id, KitchenHall.deleted_at.is_(None), KitchenTable.deleted_at.is_(None)))


async def get_place(session: AsyncSession, ctx: Ctx, place_id: int, *, lock: bool = False) -> tuple[KitchenTable, KitchenHall]:
    q = places_q(ctx.require_branch()).where(KitchenTable.id == place_id).add_columns(KitchenHall)
    if lock:
        q = q.with_for_update(of=KitchenTable)
    row = (await session.execute(q)).first()
    if row is None:
        raise E.not_found("Joy topilmadi")
    return row[0], row[1]


def place_out(t: KitchenTable, hall: KitchenHall) -> PlaceOut:
    return PlaceOut(id=t.id, branch_id=hall.branch_id, hall_id=t.hall_id, floor_id=hall.floor_id, name=t.name,
                    place_type=t.place_type or "TABLE", seats=t.seats, is_active=t.is_active, sort_order=t.sort_order,
                    version=t.version)


async def active_seatings(session: AsyncSession, place_ids: Iterable[int]) -> dict[int, KitchenSeating]:
    ids = [p for p in set(place_ids) if p is not None]
    if not ids:
        return {}
    rows = (await session.execute(select(KitchenSeating).where(KitchenSeating.place_id.in_(ids),
                                                              KitchenSeating.status == "OCCUPIED"))).scalars().all()
    return {s.place_id: s for s in rows}


async def legacy_open_orders(session: AsyncSession, place_ids: Iterable[int]) -> dict[int, KitchenOrder]:
    """V1 orqali ochilgan (seating'siz) OPEN buyurtmalar — joy band."""
    ids = [p for p in set(place_ids) if p is not None]
    if not ids:
        return {}
    rows = (await session.execute(select(KitchenOrder).where(
        KitchenOrder.table_id.in_(ids), KitchenOrder.status == "OPEN", KitchenOrder.deleted_at.is_(None),
        KitchenOrder.workflow_version == 1,
    ).order_by(KitchenOrder.id))).scalars().all()
    out: dict[int, KitchenOrder] = {}
    for o in rows:
        out.setdefault(o.table_id, o)
    return out


async def place_is_occupied(session: AsyncSession, place_id: int) -> bool:
    seat = await active_seatings(session, [place_id])
    if seat:
        return True
    return bool(await legacy_open_orders(session, [place_id]))


async def place_in_use(session: AsyncSession, place_id: int) -> bool:
    """Band yoki kelajak/joriy CONFIRMED broni bor joy — strukturaviy o'zgartirilmaydi."""
    if await place_is_occupied(session, place_id):
        return True
    n = (await session.execute(select(func.count(KitchenReservation.id)).where(
        KitchenReservation.place_id == place_id, KitchenReservation.status == "CONFIRMED",
        KitchenReservation.estimated_ends_at > now_utc(),
    ))).scalar()
    return int(n or 0) > 0


async def hall_in_use(session: AsyncSession, hall_id: int) -> bool:
    ids = list((await session.execute(select(KitchenTable.id).where(KitchenTable.hall_id == hall_id,
                                                                     KitchenTable.deleted_at.is_(None)))).scalars().all())
    for pid in ids:
        if await place_in_use(session, pid):
            return True
    return False


# ---------- bron ----------
def reservations_q(branch_id: int):
    return select(KitchenReservation).where(KitchenReservation.branch_id == branch_id, KitchenReservation.deleted_at.is_(None))


async def get_reservation(session: AsyncSession, ctx: Ctx, reservation_id: int, *, lock: bool = False) -> KitchenReservation:
    q = reservations_q(ctx.require_branch()).where(KitchenReservation.id == reservation_id)
    if lock:
        q = q.with_for_update()
    row = (await session.execute(q)).scalar_one_or_none()
    if row is None:
        raise E.not_found("Bron topilmadi")
    return row


def reservation_out(r: KitchenReservation) -> ReservationOut:
    return ReservationOut(id=r.id, branch_id=r.branch_id, place_id=r.place_id, customer_name=r.customer_name, phone=r.phone,
                          guests=r.guests, starts_at=r.starts_at, estimated_ends_at=r.estimated_ends_at, status=r.status,
                          note=r.note, version=r.version, cancel_reason=r.cancel_reason, seating_id=r.seating_id)


async def assert_no_overlap(session: AsyncSession, place_id: int, starts_at: datetime, ends_at: datetime,
                            exclude_id: Optional[int] = None) -> None:
    """[start, end) kesishuvi — CONFIRMED/SEATED bronlar bilan. Chaqiruvchi joy qatorini FOR UPDATE qulflagan."""
    if ends_at <= starts_at:
        raise E.bad("RESERVATION_INTERVAL_INVALID", "estimated_ends_at starts_at dan keyin bo'lishi kerak")
    q = select(KitchenReservation.id).where(
        KitchenReservation.place_id == place_id, KitchenReservation.deleted_at.is_(None),
        KitchenReservation.status.in_(("CONFIRMED", "SEATED")),
        KitchenReservation.starts_at < ends_at, KitchenReservation.estimated_ends_at > starts_at,
    )
    if exclude_id is not None:
        q = q.where(KitchenReservation.id != exclude_id)
    other = (await session.execute(q.limit(1))).scalar_one_or_none()
    if other is not None:
        raise E.conflict("RESERVATION_CONFLICT", "Bu vaqtda joyda boshqa bron bor", {"reservation_id": other})


async def lock_place(session: AsyncSession, ctx: Ctx, place_id: int) -> tuple[KitchenTable, KitchenHall]:
    table, hall = await get_place(session, ctx, place_id, lock=True)
    if not table.is_active or not hall.is_active:
        raise E.conflict("PLACE_INACTIVE", "Joy yoki hudud nofaol")
    return table, hall


# ---------- seating ----------
async def create_seating(session: AsyncSession, ctx: Ctx, place_id: int, *, order_id: Optional[int],
                         reservation_id: Optional[int] = None) -> KitchenSeating:
    """Joyni band qiladi. Parallel urinishda DB unikal indeks — yutqazgan 409 PLACE_OCCUPIED."""
    from sqlalchemy.exc import IntegrityError

    if await legacy_open_orders(session, [place_id]):
        raise E.conflict("PLACE_OCCUPIED", "Joy band — unda ochiq buyurtma bor")
    seat = KitchenSeating(branch_id=ctx.require_branch(), place_id=place_id, order_id=order_id,
                          reservation_id=reservation_id, status="OCCUPIED", seated_at=now_utc())
    try:
        async with session.begin_nested():
            session.add(seat)
            await session.flush()
    except IntegrityError:
        raise E.conflict("PLACE_OCCUPIED", "Joy band — boshqa buyurtma allaqachon o'tirgan")
    return seat


async def get_seating(session: AsyncSession, ctx: Ctx, seating_id: int, *, lock: bool = False) -> KitchenSeating:
    q = select(KitchenSeating).where(KitchenSeating.id == seating_id, KitchenSeating.branch_id == ctx.require_branch())
    if lock:
        q = q.with_for_update()
    row = (await session.execute(q)).scalar_one_or_none()
    if row is None:
        raise E.not_found("Seating topilmadi")
    return row


# ---------- xarita ----------
async def build_map(session: AsyncSession, ctx: Ctx, *, floor_id: Optional[int], hall_id: Optional[int],
                    place_type: Optional[str], status: str, search: Optional[str], include_inactive: bool = False) -> tuple[list[MapPlaceOut], dict[str, int]]:
    branch_id = ctx.require_branch()
    q = (places_q(branch_id).add_columns(KitchenHall, KitchenFloor.sort_order)
         .outerjoin(KitchenFloor, KitchenFloor.id == KitchenHall.floor_id))
    if not include_inactive:
        q = q.where(KitchenTable.is_active.is_(True), KitchenHall.is_active.is_(True))
    if floor_id is not None:
        q = q.where(KitchenHall.floor_id == floor_id)
    if hall_id is not None:
        q = q.where(KitchenTable.hall_id == hall_id)
    if place_type:
        q = q.where(KitchenTable.place_type == place_type)
    if search:
        like = f"%{search.strip()}%"
        q = q.where(or_(KitchenTable.name.ilike(like), KitchenHall.name.ilike(like)))
    rows = (await session.execute(q)).all()
    # Yagona tartib (U03): (qavat tartibi, qavat id, hudud tartibi, hudud id, joy tartibi, joy id) — cursor ham shu kalit
    rows = sorted(rows, key=lambda r: map_key(r[0], r[1], r[2]))
    tables = [(r[0], r[1]) for r in rows]
    keys = {r[0].id: map_key(r[0], r[1], r[2]) for r in rows}
    ids = [t.id for t, _ in tables]
    seats = await active_seatings(session, ids)
    legacy = await legacy_open_orders(session, ids)
    order_ids = [s.order_id for s in seats.values() if s.order_id] + [o.id for o in legacy.values()]
    orders: dict[int, KitchenOrder] = {}
    if order_ids:
        orders = {o.id: o for o in (await session.execute(select(KitchenOrder).where(KitchenOrder.id.in_(order_ids)))).scalars().all()}
    now = now_utc()
    res_rows = []
    if ids:
        res_rows = (await session.execute(select(KitchenReservation).where(
            KitchenReservation.place_id.in_(ids), KitchenReservation.deleted_at.is_(None),
            KitchenReservation.status == "CONFIRMED", KitchenReservation.estimated_ends_at > now - timedelta(hours=24),
        ).order_by(KitchenReservation.starts_at))).scalars().all()
    current_res: dict[int, KitchenReservation] = {}
    next_res: dict[int, KitchenReservation] = {}
    for r in res_rows:
        if r.starts_at <= now:
            current_res.setdefault(r.place_id, r)      # joriy yoki muddati o'tgan (overdue) — birinchisi
        elif r.place_id not in next_res:
            next_res[r.place_id] = r
    items: list[MapPlaceOut] = []
    counts = {"all": 0, "free": 0, "busy": 0, "reserved": 0}
    for t, hall in tables:
        seat = seats.get(t.id)
        order = orders.get(seat.order_id) if seat and seat.order_id else legacy.get(t.id)
        if seat or order:
            st = "BUSY"
        elif t.id in current_res:
            st = "RESERVED"
        else:
            st = "FREE"
        counts["all"] += 1
        counts[st.lower()] += 1
        if status != "ALL" and st != status:
            continue
        cur = current_res.get(t.id)
        nxt = next_res.get(t.id)
        items.append(MapPlaceOut(
            **place_out(t, hall).model_dump(), status=st, seating_id=seat.id if seat else None, sort_key=list(keys[t.id]),
            order=MapOrderBrief(id=order.id, total_amount=order.total_amount, financial_status=order.financial_status or "UNPAID",
                                waiter_name=order.waiter_name) if order else None,
            reservation=MapReservationBrief(id=cur.id, starts_at=cur.starts_at, estimated_ends_at=cur.estimated_ends_at,
                                            customer_name=cur.customer_name, guests=cur.guests,
                                            overdue=cur.estimated_ends_at <= now) if (cur and not (seat or order)) else None,
            next_reservation=MapNextReservation(id=nxt.id, starts_at=nxt.starts_at) if nxt else None,
        ))
    return items, counts


def map_key(t: KitchenTable, hall: KitchenHall, floor_sort: Optional[int]) -> tuple[int, int, int, int, int, int]:
    return (int(floor_sort or 0), int(hall.floor_id or 0), int(hall.sort_order or 0), int(hall.id),
            int(t.sort_order or 0), int(t.id))


def place_status_after_release(has_current_reservation: bool) -> str:
    return "RESERVED" if has_current_reservation else "FREE"


async def has_current_reservation(session: AsyncSession, place_id: int) -> bool:
    now = now_utc()
    n = (await session.execute(select(func.count(KitchenReservation.id)).where(
        KitchenReservation.place_id == place_id, KitchenReservation.status == "CONFIRMED",
        KitchenReservation.deleted_at.is_(None), KitchenReservation.starts_at <= now,
    ))).scalar()
    return int(n or 0) > 0


__all__ = [
    "PLACE_TYPES", "floors_q", "get_floor", "floor_in_use", "halls_q", "get_hall", "hall_out", "places_q", "get_place",
    "place_out", "active_seatings", "legacy_open_orders", "place_is_occupied", "place_in_use", "hall_in_use",
    "reservations_q", "get_reservation", "reservation_out", "assert_no_overlap", "lock_place", "create_seating",
    "get_seating", "build_map", "place_status_after_release", "has_current_reservation", "bump", "check_version", "emit",
]
