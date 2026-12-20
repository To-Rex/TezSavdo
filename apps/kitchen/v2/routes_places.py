"""Kitchen v2 — qavatlar (E04–06), hududlar (E07–09), joylar (E10–11), xarita (E12), bronlar (E13–16).
E17 (bron bo'yicha joylashtirish) buyurtma modulida (routes_orders)."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.kitchen.models import KitchenHall, KitchenTable
from apps.kitchen.v2 import errors as E
from apps.kitchen.v2 import places as P
from apps.kitchen.v2.models import KitchenFloor, KitchenReservation
from apps.kitchen.v2.schemas import (
    FloorIn, FloorOut, FloorPatch, HallIn, HallOut, HallPatch, MapOut, Page, PlaceIn, PlaceOut, PlacePatch,
    ReasonVersionIn, ReservationIn, ReservationOut, ReservationPatch,
)
from apps.kitchen.v2.transport import (
    Ctx, bump, check_version, decode_cursor, decode_key_cursor, emit, encode_key_cursor, idem_header_dep, idempotent, now_utc,
    page, parse_dt, resolve_ctx, scope_sig,
)
from apps.user.di import get_current_user_by_token
from apps.user.models import User
from config.database import get_async_session

router = APIRouter(dependencies=[Depends(idem_header_dep)])


async def _ctx(session: AsyncSession, user: User, branch_id: Optional[int]) -> Ctx:
    return await resolve_ctx(session, user, branch_id)


# ---------- qavatlar ----------
@router.get("/floors", response_model=Page, summary="Qavatlar (E04)")
async def list_floors(
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None), cursor: Optional[str] = Query(None), limit: int = Query(50, ge=1, le=100),
):
    ctx = await _ctx(session, user, branch_id)
    q = P.floors_q(ctx.branch_id)
    after = decode_cursor(cursor)
    if after is not None:
        q = q.where(KitchenFloor.id > after)
    rows, nxt = page((await session.execute(q.order_by(KitchenFloor.id).limit(limit + 1))).scalars().all(), limit)
    return Page(items=[FloorOut.model_validate(f).model_dump() for f in rows], next_cursor=nxt)


@router.post("/floors", status_code=201, response_model=FloorOut, summary="Qavat yaratish (E05)")
async def create_floor(
    body: FloorIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
):
    ctx = await _ctx(session, user, body.branch_id)
    ctx.require("layout.manage")

    async def run(op):
        f = KitchenFloor(branch_id=ctx.branch_id, name=body.name.strip(), sort_order=body.sort_order)
        session.add(f)
        await session.flush()
        emit(ctx, session, "layout.changed", payload={"floor_id": f.id})
        return 201, FloorOut.model_validate(f)
    return await idempotent(request, session, ctx, body, run, resource=("floor", lambda p: p.id))


@router.patch("/floors/{floor_id}", response_model=FloorOut, summary="Qavat tahriri/deaktivatsiyasi (E06)")
async def patch_floor(
    floor_id: int, body: FloorPatch, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    ctx = await _ctx(session, user, branch_id)
    ctx.require("layout.manage")

    async def run(op):
        f = await P.get_floor(session, ctx, floor_id, lock=True)
        check_version(f, body.expected_version, "qavat")
        if body.is_active is False and f.is_active and await P.floor_in_use(session, f.id):
            raise E.conflict("FLOOR_IN_USE", "Qavatda faol hududlar bor — avval ularni deaktivatsiya qiling")
        if body.name is not None:
            f.name = body.name.strip()
        if body.sort_order is not None:
            f.sort_order = body.sort_order
        if body.is_active is not None:
            f.is_active = body.is_active
        bump(f)
        emit(ctx, session, "layout.changed", payload={"floor_id": f.id})
        return 200, FloorOut.model_validate(f)
    return await idempotent(request, session, ctx, body, run)


# ---------- hududlar ----------
@router.get("/halls", response_model=Page, summary="Zal/hududlar (E07)")
async def list_halls(
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None), floor_id: Optional[int] = Query(None),
    cursor: Optional[str] = Query(None), limit: int = Query(50, ge=1, le=100),
):
    ctx = await _ctx(session, user, branch_id)
    q = P.halls_q(ctx.branch_id)
    if floor_id is not None:
        q = q.where(KitchenHall.floor_id == floor_id)
    after = decode_cursor(cursor)
    if after is not None:
        q = q.where(KitchenHall.id > after)
    rows, nxt = page((await session.execute(q.order_by(KitchenHall.id).limit(limit + 1))).scalars().all(), limit)
    return Page(items=[P.hall_out(h) for h in rows], next_cursor=nxt)


async def _check_floor(session: AsyncSession, ctx: Ctx, floor_id: Optional[int]) -> Optional[int]:
    if floor_id is None:
        return None
    f = await P.get_floor(session, ctx, floor_id)
    if not f.is_active:
        raise E.conflict("FLOOR_INACTIVE", "Qavat nofaol")
    return f.id


@router.post("/halls", status_code=201, response_model=HallOut, summary="Zal yaratish (E08)")
async def create_hall(
    body: HallIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
):
    ctx = await _ctx(session, user, body.branch_id)
    ctx.require("layout.manage")

    async def run(op):
        floor_id = await _check_floor(session, ctx, body.floor_id)
        dup = (await session.execute(P.halls_q(ctx.branch_id).where(KitchenHall.name.ilike(body.name.strip())))).scalar_one_or_none()
        if dup is not None:
            raise E.conflict("HALL_NAME_TAKEN", f"«{body.name.strip()}» hududi bu filialda bor")
        h = KitchenHall(name=body.name.strip(), company_id=ctx.company_id, branch_id=ctx.branch_id, floor_id=floor_id,
                        sort_order=body.sort_order, is_active=True, version=1)
        session.add(h)
        await session.flush()
        emit(ctx, session, "layout.changed", payload={"hall_id": h.id})
        return 201, P.hall_out(h)
    return await idempotent(request, session, ctx, body, run, resource=("hall", lambda p: p["id"]))


@router.patch("/halls/{hall_id}", response_model=HallOut, summary="Zal tahriri (E09)")
async def patch_hall(
    hall_id: int, body: HallPatch, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    ctx = await _ctx(session, user, branch_id)
    ctx.require("layout.manage")

    async def run(op):
        h = await P.get_hall(session, ctx, hall_id, lock=True)
        check_version(h, body.expected_version, "hudud")
        if body.is_active is False and h.is_active and await P.hall_in_use(session, h.id):
            raise E.conflict("HALL_IN_USE", "Hududda band yoki bronli joylar bor")
        if body.clear_floor:
            h.floor_id = None
        elif body.floor_id is not None:
            h.floor_id = await _check_floor(session, ctx, body.floor_id)
        if body.name is not None:
            h.name = body.name.strip()
        if body.sort_order is not None:
            h.sort_order = body.sort_order
        if body.is_active is not None:
            h.is_active = body.is_active
        bump(h)
        emit(ctx, session, "layout.changed", payload={"hall_id": h.id})
        return 200, P.hall_out(h)
    return await idempotent(request, session, ctx, body, run)


# ---------- joylar ----------
@router.post("/places", status_code=201, response_model=PlaceOut, summary="Xizmat joyi yaratish (E10)")
async def create_place(
    body: PlaceIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    ctx = await _ctx(session, user, branch_id)
    ctx.require("layout.manage")

    async def run(op):
        hall = await P.get_hall(session, ctx, body.hall_id)
        dup = (await session.execute(select(KitchenTable.id).where(KitchenTable.hall_id == hall.id, KitchenTable.deleted_at.is_(None),
                                                                   KitchenTable.name.ilike(body.name.strip())))).scalar_one_or_none()
        if dup is not None:
            raise E.conflict("PLACE_NAME_TAKEN", f"«{body.name.strip()}» joyi bu hududda bor")
        t = KitchenTable(hall_id=hall.id, company_id=hall.company_id, name=body.name.strip(), seats=body.seats,
                         place_type=body.place_type, sort_order=body.sort_order, is_active=True, version=1)
        session.add(t)
        await session.flush()
        emit(ctx, session, "layout.changed", payload={"place_id": t.id})
        return 201, P.place_out(t, hall)
    return await idempotent(request, session, ctx, body, run, resource=("place", lambda p: p.id))


@router.patch("/places/{place_id}", response_model=PlaceOut, summary="Xizmat joyi tahriri (E11)")
async def patch_place(
    place_id: int, body: PlacePatch, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    ctx = await _ctx(session, user, branch_id)
    ctx.require("layout.manage")

    async def run(op):
        t, hall = await P.get_place(session, ctx, place_id, lock=True)
        check_version(t, body.expected_version, "joy")
        structural = (body.is_active is False and t.is_active) or (body.hall_id is not None and body.hall_id != t.hall_id)
        if structural and await P.place_in_use(session, t.id):
            raise E.conflict("PLACE_IN_USE", "Joy band yoki bronli — ko'chirish/deaktivatsiya mumkin emas")
        if body.hall_id is not None and body.hall_id != t.hall_id:
            hall = await P.get_hall(session, ctx, body.hall_id)
            t.hall_id = hall.id
        if body.name is not None:
            t.name = body.name.strip()
        if body.place_type is not None:
            t.place_type = body.place_type
        if body.seats is not None:
            t.seats = body.seats
        if body.sort_order is not None:
            t.sort_order = body.sort_order
        if body.is_active is not None:
            t.is_active = body.is_active
        bump(t)
        emit(ctx, session, "layout.changed", payload={"place_id": t.id})
        return 200, P.place_out(t, hall)
    return await idempotent(request, session, ctx, body, run)


@router.get("/places", response_model=Page, summary="Xizmat joylari ro'yxati (spec v2 U02)")
async def list_places(
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None), floor_id: Optional[int] = Query(None), hall_id: Optional[int] = Query(None),
    include_inactive: bool = Query(False, description="true — nofaol joylar/hududlar ham (qayta faollashtirish uchun); boshqaruv huquqi kerak."),
    cursor: Optional[str] = Query(None), limit: int = Query(50, ge=1, le=100),
):
    """Joylar `id` tartibida (cursor `id`). `include_inactive=true` — `layout.manage` huquqi bilan (aks holda 403)."""
    ctx = await _ctx(session, user, branch_id)
    ctx.require("map.read")
    if include_inactive:
        ctx.require("layout.manage")
    q = P.places_q(ctx.branch_id).add_columns(KitchenHall)
    if not include_inactive:
        q = q.where(KitchenTable.is_active.is_(True), KitchenHall.is_active.is_(True))
    if floor_id is not None:
        q = q.where(KitchenHall.floor_id == floor_id)
    if hall_id is not None:
        q = q.where(KitchenTable.hall_id == hall_id)
    after = decode_cursor(cursor)
    if after is not None:
        q = q.where(KitchenTable.id > after)
    rows = (await session.execute(q.order_by(KitchenTable.id).limit(limit + 1))).all()
    rows, nxt = page(rows, limit, id_of=lambda r: r[0].id)
    return Page(items=[P.place_out(t, h).model_dump() for t, h in rows], next_cursor=nxt)


@router.get("/places/{place_id}", response_model=PlaceOut, summary="Xizmat joyi (spec v2 U02)")
async def get_place(
    place_id: int,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Versiyali o'qish (nofaol joy ham) — E11 tahriri/qayta faollashtirish uchun `version`. Boshqa filial — 404."""
    ctx = await _ctx(session, user, branch_id)
    ctx.require("map.read")
    t, hall = await P.get_place(session, ctx, place_id)
    return P.place_out(t, hall)


# ---------- xarita ----------
@router.get("/map", response_model=MapOut, summary="Filtrlangan joylar xaritasi (E12)")
async def get_map(
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None), floor_id: Optional[int] = Query(None), hall_id: Optional[int] = Query(None),
    place_type: Optional[str] = Query(None, pattern="^(TABLE|ROOM|SUPA)$"),
    status: str = Query("ALL", pattern="^(ALL|FREE|BUSY|RESERVED)$"),
    search: Optional[str] = Query(None, max_length=100),
    cursor: Optional[str] = Query(None), limit: int = Query(50, ge=1, le=100),
):
    """BUSY (seating release bo'lmaguncha) > RESERVED (joriy CONFIRMED bron, `overdue` flag bilan) > FREE.
    `counts` status filtridan OLDIN, qolgan filtrlar bo'yicha. Kelajak bron faqat `next_reservation` belgisi.
    Tartib va cursor bitta kalit (U03): (qavat tartibi, qavat id, hudud tartibi, hudud id, joy tartibi, joy id) — sahifalarda
    dublikat ham, tashlab ketish ham yo'q; cursor filial va filtrlarga bog'langan (boshqasida 400 CURSOR_INVALID),
    oxirgi sahifada `next_cursor: null`. `as_of` — javob vaqti (snapshot kafolati emas): sahifalash davomida joy qo'shilsa/
    tartibi o'zgarsa `layout.changed` hodisasidan keyin ro'yxatni boshidan yuklang."""
    ctx = await _ctx(session, user, branch_id)
    ctx.require("map.read")
    items, counts = await P.build_map(session, ctx, floor_id=floor_id, hall_id=hall_id, place_type=place_type,
                                      status=status, search=search)
    sig = scope_sig("map", ctx.branch_id, floor_id, hall_id, place_type, status, (search or "").strip().lower())
    after = decode_key_cursor(cursor, "map", sig)
    if after is not None:
        items = [i for i in items if tuple(i.sort_key) > after]
    nxt = None
    if len(items) > limit:
        items = items[:limit]
        nxt = encode_key_cursor("map", sig, tuple(items[-1].sort_key))
    return MapOut(as_of=now_utc(), branch_id=ctx.branch_id, counts=counts, items=items, next_cursor=nxt)


# ---------- bronlar ----------
@router.get("/reservations", response_model=Page, summary="Bronlar ro'yxati (E13)")
async def list_reservations(
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None), place_id: Optional[int] = Query(None),
    date: Optional[str] = Query(None, description="YYYY-MM-DD, filial vaqti"),
    status: Optional[str] = Query(None, pattern="^(CONFIRMED|SEATED|CANCELLED)$"),
    cursor: Optional[str] = Query(None), limit: int = Query(50, ge=1, le=100),
):
    ctx = await _ctx(session, user, branch_id)
    ctx.require("reservations.read")
    q = P.reservations_q(ctx.branch_id)
    if place_id is not None:
        q = q.where(KitchenReservation.place_id == place_id)
    if status:
        q = q.where(KitchenReservation.status == status)
    if date:
        from datetime import datetime as _dt, timedelta as _td
        try:
            day = _dt.strptime(date, "%Y-%m-%d")
        except ValueError:
            raise E.bad("INVALID_DATE", "date: YYYY-MM-DD")
        start = parse_dt(day.isoformat())
        q = q.where(KitchenReservation.starts_at >= start, KitchenReservation.starts_at < start + _td(days=1))
    after = decode_cursor(cursor)
    if after is not None:
        q = q.where(KitchenReservation.id > after)
    rows, nxt = page((await session.execute(q.order_by(KitchenReservation.id).limit(limit + 1))).scalars().all(), limit)
    return Page(items=[P.reservation_out(r).model_dump() for r in rows], next_cursor=nxt)


@router.post("/reservations", status_code=201, response_model=ReservationOut, summary="Bron yaratish (E14)")
async def create_reservation(
    body: ReservationIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    ctx = await _ctx(session, user, branch_id)
    ctx.require("reservations.manage")

    async def run(op):
        starts, ends = parse_dt(body.starts_at, "starts_at"), parse_dt(body.estimated_ends_at, "estimated_ends_at")
        table, _hall = await P.lock_place(session, ctx, body.place_id)
        await P.assert_no_overlap(session, table.id, starts, ends)
        r = KitchenReservation(branch_id=ctx.branch_id, place_id=table.id, customer_name=body.customer_name.strip(),
                               phone=(body.phone or None), guests=body.guests, starts_at=starts, estimated_ends_at=ends,
                               status="CONFIRMED", note=(body.note or None), created_by=user.id, version=1)
        session.add(r)
        await session.flush()
        emit(ctx, session, "reservation.changed", payload={"reservation_id": r.id, "place_id": r.place_id})
        return 201, P.reservation_out(r)
    return await idempotent(request, session, ctx, body, run, resource=("reservation", lambda p: p.id))


@router.patch("/reservations/{reservation_id}", response_model=ReservationOut, summary="Bron tahriri (E15)")
async def patch_reservation(
    reservation_id: int, body: ReservationPatch, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    ctx = await _ctx(session, user, branch_id)
    ctx.require("reservations.manage")

    async def run(op):
        r = await P.get_reservation(session, ctx, reservation_id, lock=True)
        check_version(r, body.expected_version, "bron")
        if r.status != "CONFIRMED":
            raise E.conflict("RESERVATION_NOT_CONFIRMED", f"Faqat CONFIRMED bron tahrirlanadi (hozir {r.status})")
        place_id = body.place_id if body.place_id is not None else r.place_id
        starts = parse_dt(body.starts_at, "starts_at") if body.starts_at is not None else r.starts_at
        ends = parse_dt(body.estimated_ends_at, "estimated_ends_at") if body.estimated_ends_at is not None else r.estimated_ends_at
        await P.lock_place(session, ctx, place_id)
        await P.assert_no_overlap(session, place_id, starts, ends, exclude_id=r.id)
        r.place_id, r.starts_at, r.estimated_ends_at = place_id, starts, ends
        if body.customer_name is not None:
            r.customer_name = body.customer_name.strip()
        if body.phone is not None:
            r.phone = body.phone or None
        if body.guests is not None:
            r.guests = body.guests
        if body.note is not None:
            r.note = body.note or None
        bump(r)
        emit(ctx, session, "reservation.changed", payload={"reservation_id": r.id, "place_id": r.place_id})
        return 200, P.reservation_out(r)
    return await idempotent(request, session, ctx, body, run)


@router.post("/reservations/{reservation_id}/cancel", response_model=ReservationOut, summary="Bron bekor qilish (E16)")
async def cancel_reservation(
    reservation_id: int, body: ReasonVersionIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    ctx = await _ctx(session, user, branch_id)
    ctx.require("reservations.manage")

    async def run(op):
        r = await P.get_reservation(session, ctx, reservation_id, lock=True)
        check_version(r, body.expected_version, "bron")
        if r.status != "CONFIRMED":
            raise E.conflict("RESERVATION_NOT_CONFIRMED", f"Faqat CONFIRMED bron bekor qilinadi (hozir {r.status})")
        r.status = "CANCELLED"
        r.cancel_reason = body.reason.strip()
        bump(r)
        emit(ctx, session, "reservation.changed", payload={"reservation_id": r.id, "place_id": r.place_id})
        return 200, P.reservation_out(r)
    return await idempotent(request, session, ctx, body, run)
