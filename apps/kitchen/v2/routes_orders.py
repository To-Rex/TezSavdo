"""Kitchen v2 — buyurtma va ticketlar (E17, E33–E50).

Buyurtma uch mustaqil holatda yuradi: moliya (UNPAID→PAID|CANCELLED), oshxona (PENDING→IN_PROGRESS→READY→
COMPLETED|CANCELLED, bucketlardan hisoblanadi), bandlik (OCCUPIED→RELEASED | NOT_APPLICABLE). `status` CLOSED
faqat uchchalasi tugaganda. Har mutatsiya `Idempotency-Key` + `expected_version` (buyurtma yoki ticket versiyasi).

Settle — mavjud `create_sale_idempotent` (ombor, qarz, fiskal, 1C navbati, kashbek) — retail yo'li o'zgarmaydi;
PAID buyurtmadan qaytarish — `create_return_idempotent` (qarz-birinchi). Oshxona porsiyasi — alohida ledger.

Spec v2: settle faqat ochiq smenada (`pos_station_id` yoki kassir egallagan / yagona ochiq nuqta); to'lov hisobi
filialniki; begona sotuv raqami o'zlashtirilmaydi. To'langan, lekin berilmagan taom — `POST /orders/{id}/reversals`.
WASTE/NO_RESTOCK retail omborni oshirmaydi. Qulf tartibi hamma joyda: buyurtma → ticket → kun balansi.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.cashback.service import accrue_after_sale
from apps.customer.catalog_service import effective_prices
from apps.kitchen.models import KitchenItemStatus, KitchenOrder, KitchenOrderItem, KitchenOrderStatus
from apps.kitchen.v2 import composition as C
from apps.kitchen.v2 import days as D
from apps.kitchen.v2 import errors as E
from apps.kitchen.v2 import finance as F
from apps.kitchen.v2 import orders as O
from apps.kitchen.v2 import places as P
from apps.kitchen.v2 import pricing as PRC
from apps.kitchen.v2 import printing as PR
from apps.kitchen.v2.models import KitchenOrderReturn, KitchenReservation, KitchenSeating, KitchenStationMember, KitchenTicket
from apps.kitchen.v2.schemas import (
    AssignWaiterIn, DiscountIn, ItemCancelIn, OrderItemsIn, OrderOpenIn, OrderReturnIn, Page, ReassignIn, ReceiptJobIn, ReleaseIn,
    ReversalIn, SeatIn, SeatOut, SettleIn, TicketQtyIn, VersionIn,
)
from apps.kitchen.v2.transport import (
    Ctx, Role, bump, check_version, decode_cursor, emit, idem_header_dep, idempotent, now_utc, page, q2, q3, resolve_ctx,
    today_local,
)
from apps.sale.models import Cashbox, PaymentType
from apps.sale.schemas import PaymentCreate, SaleCreate, SaleItemCreate
from apps.sale.services import create_sale_idempotent, publish_negative_sale
from apps.station.models import PosStation
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from config.database import get_async_session

router = APIRouter(dependencies=[Depends(idem_header_dep)])
ZERO = Decimal("0")


def _display_name(user: Optional[User]) -> Optional[str]:
    if user is None:
        return None
    full = " ".join(p for p in (getattr(user, "first_name", None), getattr(user, "last_name", None)) if p).strip()
    return full or getattr(user, "username", None) or None


async def _waiter(session: AsyncSession, ctx: Ctx, waiter_id: int) -> User:
    q = select(User).where(User.id == waiter_id, User.deleted_at.is_(None), User.user_type == UserType.WAITER,
                           User.branch_id == ctx.require_branch())
    if not ctx.is_platform:
        q = q.where(User.company_id == ctx.company_id)
    u = (await session.execute(q)).scalar_one_or_none()
    if u is None:
        raise E.bad("WAITER_INVALID", "Ofitsiant topilmadi yoki bu filialda ishlamaydi", {"waiter_id": waiter_id})
    return u


async def _order_brief(session: AsyncSession, order: KitchenOrder) -> dict:
    place, hall = await O.place_names(session, order.table_id)
    return {"id": order.id, "external_id": order.external_id, "place_id": order.table_id, "place_name": place, "hall_name": hall,
            "waiter_id": order.waiter_id, "waiter_name": order.waiter_name, "guests": order.guests, "note": order.note,
            "opened_at": O.iso(order.opened_at), "kitchen_status": order.kitchen_status}


async def _ticket_with_order(session: AsyncSession, t: KitchenTicket, items: Optional[list[KitchenOrderItem]] = None) -> dict:
    out = await O.ticket_out(session, t, items)
    order = (await session.execute(select(KitchenOrder).where(KitchenOrder.id == t.order_id))).scalar_one_or_none()
    out["order"] = await _order_brief(session, order) if order else None
    return out


# ---------- buyurtma ochish (E17 / E33) ----------
async def _open_order(session: AsyncSession, ctx: Ctx, body: OrderOpenIn, *, reservation: Optional[KitchenReservation] = None) -> tuple[KitchenOrder, bool]:
    """Buyurtma + (joy bo'lsa) seating. `external_id` filialda takror kelsa — mavjud buyurtma (created=False)."""
    branch_id = ctx.require_branch()
    mode = getattr(body, "service_mode", None) or "STANDARD"
    existing = (await session.execute(O.order_q().where(KitchenOrder.external_id == body.external_id, KitchenOrder.deleted_at.is_(None)))).scalar_one_or_none()
    if existing is not None:
        if existing.workflow_version != 2 or existing.branch_id != branch_id or (existing.service_mode or "STANDARD") != mode:
            raise E.conflict("EXTERNAL_ID_TAKEN", "Bu external_id boshqa buyurtmada ishlatilgan")
        O.assert_order_visible(ctx, existing)
        return existing, False
    if mode == O.SELF_SERVICE:
        # CR11: kassirning stolli o'ziga xizmat hisobi — ruxsat, filial sozlamasi, haqiqiy joy, ofitsiantsiz
        ctx.require("orders.self_service")
        bs = await PRC.get_settings(session, branch_id)
        if not (bs is not None and bs.self_service_enabled):
            raise E.conflict("SELF_SERVICE_DISABLED", "Filialda o'ziga xizmat sotuvi yoqilmagan (sozlamalar)")
        if body.place_id is None and body.seating_id is None:
            raise E.bad("PLACE_REQUIRED", "O'ziga xizmat hisobi stol (joy) bilan ochiladi")
        if body.waiter_id is not None:
            raise E.bad("WAITER_NOT_ALLOWED", "O'ziga xizmat hisobida ofitsiant bo'lmaydi")
    customer = await O.check_customer(session, ctx, body.customer_id)
    waiter: Optional[User] = None
    if mode == O.SELF_SERVICE:
        pass
    elif ctx.role == Role.WAITER:
        if body.waiter_id is not None and body.waiter_id != ctx.user_id:
            raise E.forbidden("PERMISSION_DENIED", "Ofitsiant buyurtmani faqat o'ziga ochadi")
        waiter = ctx.user
    elif body.waiter_id is not None:
        waiter = await _waiter(session, ctx, body.waiter_id)

    place_id = body.place_id
    seating: Optional[KitchenSeating] = None
    if body.seating_id is not None:
        seating = await P.get_seating(session, ctx, body.seating_id, lock=True)
        if seating.status != "OCCUPIED":
            raise E.conflict("SEATING_RELEASED", "Bu seating allaqachon bo'shatilgan")
        if seating.order_id is not None:
            raise E.conflict("SEATING_HAS_ORDER", "Bu seatingda buyurtma bor", {"order_id": seating.order_id})
        if place_id is not None and place_id != seating.place_id:
            raise E.bad("PLACE_MISMATCH", "place_id seatingdagi joyga mos emas")
        place_id = seating.place_id
    if place_id is not None:
        table, hall = await P.lock_place(session, ctx, place_id)
    order = KitchenOrder(
        external_id=body.external_id, company_id=ctx.company_id, branch_id=branch_id, table_id=place_id,
        status=KitchenOrderStatus.OPEN, guests=body.guests, customer_id=customer.id if customer else None,
        waiter_id=waiter.id if waiter else None, waiter_name=_display_name(waiter), note=body.note,
        total_amount=ZERO, discount_amount=ZERO, opened_at=datetime.now(), workflow_version=2,
        financial_status="UNPAID", kitchen_status="PENDING",
        occupancy_status="OCCUPIED" if place_id is not None else "NOT_APPLICABLE", version=1, items=[], service_mode=mode,
    )
    session.add(order)
    await session.flush()
    if mode == O.SELF_SERVICE:
        await PRC.snapshot_self_service(session, order)   # yuborish yo'q — narx siyosati shu yerda muzlaydi
    if place_id is not None:
        if seating is None:
            res = reservation
            if res is None and body.reservation_id is not None:
                res = await P.get_reservation(session, ctx, body.reservation_id, lock=True)
            if res is not None:
                if res.place_id != place_id:
                    raise E.bad("PLACE_MISMATCH", "Bron boshqa joy uchun")
                if res.status != "CONFIRMED":
                    raise E.conflict("RESERVATION_NOT_CONFIRMED", f"Bron holati {res.status} — o'tirtirib bo'lmaydi")
            elif await P.has_current_reservation(session, place_id):
                cur = (await session.execute(select(KitchenReservation.id).where(
                    KitchenReservation.place_id == place_id, KitchenReservation.status == "CONFIRMED",
                    KitchenReservation.deleted_at.is_(None), KitchenReservation.starts_at <= now_utc(),
                ).order_by(KitchenReservation.starts_at).limit(1))).scalar_one_or_none()
                raise E.conflict("RESERVATION_PRESENT", "Joyda joriy bron bor — `reservation_id` bilan o'tirting yoki bronni bekor qiling",
                                 {"reservation_id": cur})
            seating = await P.create_seating(session, ctx, place_id, order_id=order.id, reservation_id=res.id if res else None)
            if res is not None:
                res.status = "SEATED"
                res.seating_id = seating.id
                bump(res)
                emit(ctx, session, "reservation.changed", payload={"reservation_id": res.id, "status": "SEATED"})
        else:
            seating.order_id = order.id
            bump(seating)
        order.seating_id = seating.id
    O.recompute_order(order)
    emit(ctx, session, "order.changed", order_id=order.id, version=order.version,
         payload={"place_id": place_id, "financial_status": order.financial_status})
    if place_id is not None:
        emit(ctx, session, "occupancy.changed", order_id=order.id, payload={"place_id": place_id, "status": "BUSY"})
    return order, True


@router.post("/reservations/{reservation_id}/seat", status_code=201, response_model=SeatOut, summary="Bronni o'tirtirish (E17)")
async def seat_reservation(
    reservation_id: int, body: SeatIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """CONFIRMED bron → SEATED; joyda seating va `order_external_id` bilan yangi buyurtma (bir tranzaksiya).
    `expected_version` — bron versiyasi. Joy band bo'lsa 409 PLACE_OCCUPIED."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("orders.open")

    async def run(op):
        res = await P.get_reservation(session, ctx, reservation_id, lock=True)
        if res.status != "CONFIRMED":
            raise E.conflict("RESERVATION_NOT_CONFIRMED", f"Bron holati {res.status}")
        check_version(res, body.expected_version, "bron")
        order, created = await _open_order(session, ctx, OrderOpenIn(external_id=body.order_external_id, place_id=res.place_id,
                                                                     guests=res.guests), reservation=res)
        if not created:
            raise E.conflict("EXTERNAL_ID_TAKEN", "Bu external_id bilan buyurtma allaqachon bor", {"order_id": order.id})
        return 201, SeatOut(reservation_id=res.id, reservation_status=res.status, seating_id=order.seating_id, order_id=order.id,
                            place_id=res.place_id, place_status="BUSY", order_version=order.version, reservation_version=res.version)
    return await idempotent(request, session, ctx, body, run, resource=("kitchen_order", lambda p: p.order_id))


@router.post("/orders", status_code=201, summary="Buyurtma ochish (E33)")
async def open_order(
    body: OrderOpenIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
):
    """`external_id` bo'yicha idempotent (takror — 200, mavjud buyurtma). `place_id` berilsa joy band qilinadi
    (seating); joy band — 409 PLACE_OCCUPIED; joyda joriy bron bo'lsa 409 RESERVATION_PRESENT (`reservation_id`
    bilan qayta yuboring). Stolsiz buyurtma (olib ketish) — `place_id: null`."""
    ctx = await resolve_ctx(session, user, body.branch_id)
    ctx.require("orders.open")

    async def run(op):
        order, created = await _open_order(session, ctx, body)
        return (201 if created else 200), O.order_out(order)
    return await idempotent(request, session, ctx, body, run, resource=("kitchen_order", lambda p: p["id"]))


# ---------- o'qish (E34, E35, E49, E50) ----------
def _financial_visible(ctx: Ctx) -> bool:
    return ctx.role != Role.COOK


@router.get("/orders", response_model=Page, summary="Buyurtmalar ro'yxati (E49)")
async def list_orders(
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
    status: str = Query("OPEN", description="OPEN | CLOSED | CANCELLED | ALL"),
    financial_status: Optional[str] = Query(None), kitchen_status: Optional[str] = Query(None),
    place_id: Optional[int] = Query(None), waiter_id: Optional[int] = Query(None),
    since: Optional[datetime] = Query(None, description="opened_at >= since"),
    cursor: Optional[str] = Query(None), limit: int = Query(50, ge=1, le=100),
):
    """WAITER — faqat o'z buyurtmalari; COOK — moliyasiz proyeksiya. Faqat v2 (`workflow_version=2`) buyurtmalar."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("orders.read")
    q = O.order_q().where(KitchenOrder.branch_id == ctx.branch_id, KitchenOrder.deleted_at.is_(None), KitchenOrder.workflow_version == 2)
    if status.upper() != "ALL":
        q = q.where(KitchenOrder.status == status.upper())
    if financial_status:
        q = q.where(KitchenOrder.financial_status == financial_status.upper())
    if kitchen_status:
        q = q.where(KitchenOrder.kitchen_status == kitchen_status.upper())
    if place_id is not None:
        q = q.where(KitchenOrder.table_id == place_id)
    if ctx.role == Role.WAITER:
        q = q.where(KitchenOrder.waiter_id == ctx.user_id)
    elif waiter_id is not None:
        q = q.where(KitchenOrder.waiter_id == waiter_id)
    if since is not None:
        q = q.where(KitchenOrder.opened_at >= since.replace(tzinfo=None))
    if ctx.role == Role.COOK:
        q = q.where(O.cook_scope_clause(ctx))
    after = decode_cursor(cursor)
    if after is not None:
        q = q.where(KitchenOrder.id > after)
    rows, nxt = page((await session.execute(q.order_by(KitchenOrder.id).limit(limit + 1))).scalars().unique().all(), limit)
    await O.attach_components(session, [i for o in rows for i in o.items])
    fin = _financial_visible(ctx)
    return Page(items=[O.order_out(o, financial=fin, items=O.scoped_items(ctx, o)) for o in rows], next_cursor=nxt)


@router.get("/orders/by-external/{external_id}", summary="Buyurtma external_id bo'yicha (E35)")
async def get_order_by_external(
    external_id: str,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("orders.read")
    order = await O.get_order_by_external(session, ctx, external_id)
    O.assert_order_visible(ctx, order)
    await O.attach_components(session, order.items)
    return O.order_out(order, financial=_financial_visible(ctx), items=O.scoped_items(ctx, order))


@router.get("/orders/{order_id}", summary="Buyurtma (E34)")
async def get_order(
    order_id: int,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """WAITER biriktirilmagan buyurtmani ko'rmaydi (403 ORDER_NOT_ASSIGNED); COOK — moliyasiz, faqat o'z bo'limi
    (va bo'limsiz) qatorlari/ticketlari; boshqa bo'lim buyurtmasi — 404."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("orders.read")
    order = await O.get_order(session, ctx, order_id)
    O.assert_order_visible(ctx, order)
    await O.attach_components(session, order.items)
    fin = _financial_visible(ctx)
    out = O.order_out(order, financial=fin, items=O.scoped_items(ctx, order))
    q = select(KitchenTicket).where(KitchenTicket.order_id == order.id)
    if ctx.role == Role.COOK:
        q = q.where(or_(KitchenTicket.station_id.is_(None), KitchenTicket.station_id.in_(ctx.station_ids or [-1])))
    tickets = (await session.execute(q.order_by(KitchenTicket.id))).scalars().all()
    by_ticket: dict[int, list[KitchenOrderItem]] = {}
    for it in order.items:
        if it.ticket_id is not None:
            by_ticket.setdefault(it.ticket_id, []).append(it)
    out["tickets"] = [await O.ticket_out(session, t, by_ticket.get(t.id, [])) for t in tickets]
    if fin:
        returns = (await session.execute(select(KitchenOrderReturn).where(KitchenOrderReturn.order_id == order.id).order_by(KitchenOrderReturn.id))).scalars().all()
        out["returns"] = [_return_out(r) for r in returns]
        out["refund_status"] = await F.refund_status(session, order)
    else:
        out["returns"] = []
    return out


@router.get("/tickets/{ticket_id}", summary="Ticket (E50)")
async def get_ticket(
    ticket_id: int,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("tickets.read")
    t = await O.get_ticket(session, ctx, ticket_id)
    O.assert_station_scope(ctx, t.station_id)
    return await _ticket_with_order(session, t)


@router.get("/queue", response_model=Page, summary="Oshxona navbati (E38)")
async def queue(
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None), station_id: Optional[int] = Query(None),
    status: str = Query("ACTIVE", description="ACTIVE (PENDING+READY) | PENDING | READY | COMPLETED | ALL"),
    cursor: Optional[str] = Query(None), limit: int = Query(50, ge=1, le=100),
):
    """Ticketlar yaratilish tartibida (FIFO). COOK — faqat o'z bo'limlari (va bo'limsiz) ticketlari."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("queue.read")
    q = select(KitchenTicket).where(KitchenTicket.branch_id == ctx.branch_id)
    st = status.upper()
    if st == "ACTIVE":
        q = q.where(KitchenTicket.status.in_(("PENDING", "READY")))
    elif st != "ALL":
        q = q.where(KitchenTicket.status == st)
    if station_id is not None:
        if not D.station_scope_ok(ctx, station_id):
            raise E.forbidden("STATION_SCOPE", "Bu bo'lim sizga biriktirilmagan")
        q = q.where(KitchenTicket.station_id == station_id)
    elif ctx.role == Role.COOK:
        q = q.where(KitchenTicket.station_id.is_(None) | KitchenTicket.station_id.in_(ctx.station_ids or [-1]))
    after = decode_cursor(cursor)
    if after is not None:
        q = q.where(KitchenTicket.id > after)
    rows, nxt = page((await session.execute(q.order_by(KitchenTicket.id).limit(limit + 1))).scalars().all(), limit)
    items_by: dict[int, list[KitchenOrderItem]] = {t.id: [] for t in rows}
    if rows:
        for it in (await session.execute(select(KitchenOrderItem).where(KitchenOrderItem.ticket_id.in_(list(items_by)))
                                         .order_by(KitchenOrderItem.id))).scalars().all():
            items_by[it.ticket_id].append(it)
        await O.attach_components(session, [i for lst in items_by.values() for i in lst])
    return Page(items=[await _ticket_with_order(session, t, items_by[t.id]) for t in rows], next_cursor=nxt)


def _cashier_takeaway_only(ctx: Ctx, order: KitchenOrder) -> None:
    """Kassir (spec v2 U04) — stolsiz savdo: faqat joysiz (olib ketish) buyurtmaga taom yuboradi / beradi.
    Stol buyurtmasi ofitsiant/menejer ishi. Istisno — o'ziga xizmat hisobi (CR11, alohida ruxsat bilan)."""
    if O.is_self_service(order):
        ctx.require("orders.self_service")
        return
    if ctx.role == Role.CASHIER and order.table_id is not None:
        raise E.forbidden("PERMISSION_DENIED", "Kassir faqat stolsiz (olib ketish) buyurtmaga taom yuboradi va beradi")


# ---------- taom yuborish (E36) ----------
@router.post("/orders/{order_id}/items", status_code=201, summary="Taomlarni oshxonaga yuborish (E36)")
async def send_items(
    order_id: int, body: OrderItemsIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Narx serverdan (filial → kompaniya → umumiy; narxsiz taom 400 PRICE_MISSING). Qadam (`qty_step`) tekshiriladi.
    FINITE taom — ochiq kunda RESERVE (kun yo'q 409 KITCHEN_DAY_NOT_OPEN, yetmasa 409 INSUFFICIENT_AVAILABLE —
    butun partiya rad). Bitta yuborish = yangi `course`; bo'lim bo'yicha ticketlar; chop yo'nalishi bo'lsa job.
    `client_line_id` takror kelsa shu qator qayta yaratilmaydi (boshqa mazmun — 409 LINE_PAYLOAD_MISMATCH).

    CR3 (filial sozlamasi, standart o'chiq): `station_required` — bo'limsiz taom 400 STATION_REQUIRED (`product_ids`);
    `merge_open_tickets` — shu buyurtma × bo'limning ochiq (PENDING/READY) ticketiga qo'shiladi (`document_version` +1,
    qog'oz — yangilangan ticket, yangi qatorlar `added`); `new_course: true` — baribir yangi ticket.
    CR10: tarkibli taom qatori `selections` + quote'dagi `configuration_version` va `expected_unit_price` bilan (400
    QUOTE_REQUIRED; o'zgargan — 409 CONFIGURATION_CHANGED / PRICE_CHANGED, javobda yangi `quote`; tanlov xatosi — 400
    SELECTION_REQUIRED / OPTION_INVALID / QTY_STEP_INVALID / SELECTION_OUT_OF_RANGE / OPTION_PRICE_MISSING, `errors`);
    tarkib porsiyasi har tarkib mahsuloti bo'yicha RESERVE (butun yuborish atomik). Oddiy taomga `selections` — 400
    SELECTIONS_NOT_ALLOWED.
    CR10 qoldig'i: tarkibli taom yig'iladi — porsiya FAQAT tarkiblardan (asosiy taom ledgerga tushmaydi, qatorda
    `availability_mode: COMPONENTS`); asosiy taom FINITE bo'lsa 400 COMPOSITE_MAIN_FINITE. Qatorda `unit` — birlik snapshot'i.
    CR11: o'ziga xizmat hisobida ticket va oshxona chopi YO'Q — qator darhol «berilgan», porsiya bir marta sarflanadi
    (RESERVE + CONSUME, FINITE yetmasa 409 INSUFFICIENT_AVAILABLE)."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("orders.send")

    async def run(op):
        order = await O.get_order(session, ctx, order_id, lock=True)
        O.assert_order_visible(ctx, order)
        _cashier_takeaway_only(ctx, order)
        self_service = O.is_self_service(order)
        O.ensure_open(order)
        O.ensure_unpaid(order)
        check_version(order, body.expected_version, "buyurtma")
        await PRC.snapshot(session, order)          # narx siyosati birinchi yuborishda muzlaydi (xizmat haqi, komissiya)
        existing = {i.client_line_id: i for i in order.items if i.client_line_id}
        fresh = []
        for line in body.items:
            prev = existing.get(line.client_line_id)
            if prev is None:
                fresh.append(line)
                continue
            same = prev.product_id == line.product_id and q3(prev.quantity) == q3(line.quantity)
            if same and prev.composition_version is not None:
                comps = await C.components_of(session, prev)
                same = tuple(sorted((c.option_id, str(q3(c.quantity))) for c in comps)) == C.selections_signature(line.selections)
            elif same and line.selections:
                same = False
            if not same:
                raise E.conflict("LINE_PAYLOAD_MISMATCH", "Bu client_line_id boshqa mazmun bilan yuborilgan",
                                 {"client_line_id": line.client_line_id, "item_id": prev.id})
        if not fresh:
            return 200, {"order": O.order_out(order), "tickets": [], "duplicate": True}
        pids = {l.product_id for l in fresh}
        products = await O.products_for(session, pids)
        prices = await effective_prices(session, ctx.tenant_id, ctx.branch_id)
        configs = await C.load_configs(session, ctx.branch_id, pids)
        not_composite = sorted({l.product_id for l in fresh if l.selections and l.product_id not in configs})
        if not_composite:
            raise E.bad("SELECTIONS_NOT_ALLOWED", "Bu taom tarkibli emas — selections bermang", {"product_ids": not_composite})
        missing = sorted(p for p in pids if p not in configs and q2(prices.get(p, 0)) <= 0)
        if missing:
            raise E.bad("PRICE_MISSING", "Taom narxi belgilanmagan", {"product_ids": missing})
        branch_settings = await PRC.get_settings(session, ctx.branch_id)
        settings = await D.settings_for(session, ctx.branch_id, pids)
        if not self_service and branch_settings is not None and branch_settings.station_required:
            no_station = sorted(p for p in pids if not (settings.get(p) is not None and settings[p].station_id))
            if no_station:
                raise E.bad("STATION_REQUIRED", "Taomga oshxona bo'limi belgilanmagan — oshxonaga chiqmaydi",
                            {"product_ids": no_station, "names": [products[p].name for p in no_station]})
        quotes: dict[str, C.Quote] = {}
        for line in fresh:
            cfg = configs.get(line.product_id)
            if cfg is None:
                continue
            qt = await C.quote(session, ctx.branch_id, cfg, q3(line.quantity), line.selections or [], prices)
            # Reviziya birinchi: eski konfiguratsiya bilan tanlangan variantlar yangisida bo'lmasligi mumkin — klient
            # konfiguratsiyani qayta oladi (javobda yangi reviziya bo'yicha quote)
            if line.configuration_version is not None and int(line.configuration_version) != qt.configuration_version:
                raise E.conflict("CONFIGURATION_CHANGED", "Taom tarkibi o'zgargan — yangi narxni tasdiqlang",
                                 {"client_line_id": line.client_line_id, "configuration_version": qt.configuration_version,
                                  "quote": qt.out()})
            problems = [e for e in qt.errors if e["code"] not in ("INSUFFICIENT_AVAILABLE", "KITCHEN_DAY_NOT_OPEN")]
            if problems:
                raise E.bad(problems[0]["code"], "Tarkib tanlovi xato",
                            {"client_line_id": line.client_line_id, "errors": problems, "quote": qt.out()})
            if line.configuration_version is None or line.expected_unit_price is None:
                raise E.bad("QUOTE_REQUIRED", "Tarkibli taom: quote'dagi configuration_version va expected_unit_price shart",
                            {"client_line_id": line.client_line_id, "quote": qt.out()})
            if q2(line.expected_unit_price) != qt.unit_price:
                raise E.conflict("PRICE_CHANGED", "Narx o'zgargan — yangi narxni tasdiqlang",
                                 {"client_line_id": line.client_line_id, "quote": qt.out()})
            quotes[line.client_line_id] = qt
        comp_settings = await D.settings_for(session, ctx.branch_id, {c["option"].product_id for qt in quotes.values() for c in qt.lines})
        day = await D.get_open_day(session, ctx.branch_id, lock=True)
        course = max([int(i.course or 0) for i in order.items] + [0]) + 1
        merge = (not self_service and branch_settings is not None and branch_settings.merge_open_tickets and not body.new_course)
        open_tickets: dict[Optional[int], KitchenTicket] = {}
        if merge:
            for t in (await session.execute(select(KitchenTicket).where(
                    KitchenTicket.order_id == order.id, KitchenTicket.status.in_(("PENDING", "READY")))
                    .order_by(KitchenTicket.id.desc()).with_for_update().execution_options(populate_existing=True))).scalars().all():
                open_tickets.setdefault(t.station_id, t)       # bo'lim bo'yicha eng oxirgi ochiq ticket
        tickets: dict[Optional[int], KitchenTicket] = {}
        merged_ids: set[int] = set()
        new_items: list[KitchenOrderItem] = []
        for line in fresh:
            setting = settings.get(line.product_id)
            D.check_step(line.quantity, setting)
            mode = setting.availability_mode if setting else "ON_DEMAND"
            station_id = setting.station_id if setting else None
            qt = quotes.get(line.client_line_id)
            if qt is not None:                          # tarkibli taom: porsiya faqat tarkiblardan (asosiy — ledgersiz)
                mode = C.COMPONENTS_ONLY
            finite_parts = mode == "FINITE" or (qt is not None and any(
                comp_settings.get(c["option"].product_id) is not None
                and comp_settings[c["option"].product_id].availability_mode == "FINITE" for c in qt.lines))
            if finite_parts and day is None:
                raise E.conflict("KITCHEN_DAY_NOT_OPEN", "Cheklangan porsiyali taom uchun oshxona kuni ochiq bo'lishi kerak",
                                 {"product_id": line.product_id})
            t: Optional[KitchenTicket] = None
            if not self_service:
                if station_id not in tickets:
                    reuse = open_tickets.get(station_id)
                    if reuse is not None:
                        tickets[station_id] = reuse
                        merged_ids.add(reuse.id)
                    else:
                        fresh_t = KitchenTicket(order_id=order.id, branch_id=ctx.branch_id, station_id=station_id, course=course,
                                                status="PENDING", document_version=1, version=1)
                        session.add(fresh_t)
                        await session.flush()
                        tickets[station_id] = fresh_t
                t = tickets[station_id]
            price = qt.unit_price if qt is not None else q2(prices[line.product_id])
            qty = q3(line.quantity)
            item = KitchenOrderItem(
                order_id=order.id, product_id=line.product_id, product_name=products[line.product_id].name or "",
                quantity=qty, price=price, discount=ZERO, amount=q2(qty * price), status=KitchenItemStatus.NEW,
                note=line.note, course=t.course if t is not None else course, added_by=ctx.user_id,
                ticket_id=t.id if t is not None else None, client_line_id=line.client_line_id,
                station_id=station_id, day_id=day.id if day else None, availability_mode=mode,
                waiting_qty=ZERO if self_service else qty, handed_qty=qty if self_service else ZERO, version=1,
                composition_version=qt.configuration_version if qt is not None else None,
                base_price=qt.base_price if qt is not None else None,
                unit=products[line.product_id].unit or None,      # birlik snapshot'i — keyingi chek shu birlik bilan
            )
            if self_service:
                O.sync_v1_status(item)                  # o'ziga xizmat: taom allaqachon mijozda
            session.add(item)
            order.items.append(item)
            new_items.append(item)
        await session.flush()
        for item in new_items:
            qt = quotes.get(item.client_line_id)
            if qt is not None:
                item._components = await C.snapshot_components(session, ctx.branch_id, order.id, item.id, qt, comp_settings)
        for item in new_items:
            if item.day_id is not None:
                reason = f"Buyurtma #{order.id}"
                await C.move_item(session, ctx, day, item, "RESERVE", q3(item.quantity), reason=reason, order_id=order.id, op=op)
                if self_service:                        # o'ziga xizmat: tasdiqlangan iste'mol — bir marta sarf
                    await C.move_item(session, ctx, day, item, "CONSUME", q3(item.quantity), reason=reason, order_id=order.id, op=op)
        for t in tickets.values():
            if t.id in merged_ids:
                t.document_version = int(t.document_version or 1) + 1
                t.status = O.ticket_status_of([i for i in order.items if i.ticket_id == t.id])
                bump(t)
        bump(order)
        O.recompute_order(order)
        place_name, _hall = await O.place_names(session, order.table_id)
        ticket_ids = {t.id for t in tickets.values()}
        comps_map = await O.attach_components(session, [i for i in order.items if i.ticket_id in ticket_ids])
        out_tickets = []
        for t in tickets.values():
            merged = t.id in merged_ids
            t_new = [i for i in new_items if i.ticket_id == t.id]
            t_all = [i for i in order.items if i.ticket_id == t.id]
            emit(ctx, session, "ticket.changed", station_id=t.station_id, order_id=order.id, ticket_id=t.id, version=t.version,
                 payload={"status": t.status, "course": t.course, "merged": merged, "document_version": t.document_version})
            doc = PR.ticket_document(order, t, t_all if merged else t_new, station_name=await O.station_name(session, t.station_id),
                                     place_name=place_name, components=comps_map or None,
                                     added_ids={i.id for i in t_new} if merged else None)
            await PR.enqueue(session, ctx, branch_id=ctx.branch_id, document_type=PR.DOC_TICKET, source_id=t.id,
                             document_version=t.document_version, station_id=t.station_id, order_id=order.id, document=doc)
            tout = await O.ticket_out(session, t, t_all if merged else t_new)
            if merged:
                tout.update({"merged": True, "document_version": t.document_version})
            out_tickets.append(tout)
        emit(ctx, session, "order.changed", order_id=order.id, version=order.version, payload={"course": course})
        if day is not None:
            emit(ctx, session, "availability.changed", payload={"day_id": day.id, "product_ids": sorted(pids)})
        return 201, {"order": O.order_out(order), "tickets": out_tickets, "duplicate": False}
    return await idempotent(request, session, ctx, body, run)


# ---------- chegirma (spec v2 U08) ----------
@router.post("/orders/{order_id}/discount", summary="Buyurtma chegirmasi (spec v2 U08)")
async def set_discount(
    order_id: int, body: DiscountIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Faqat OWNER/MANAGER, to'lanmagan ochiq buyurtmada. `amount` (summa) yoki `percent` (0–100) — bittasi; ikkalasi
    `null`/0 — chegirma olib tashlanadi. Chegirma qatorlarga proporsional taqsimlanadi (jami bilan aynan teng);
    xizmat haqi va komissiya chegirmadan keyingi summadan. Summa hisobdan katta — 400 DISCOUNT_TOO_LARGE."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("orders.discount")

    async def run(op):
        order = await O.get_order(session, ctx, order_id, lock=True)
        O.ensure_open(order)
        O.ensure_unpaid(order)
        check_version(order, body.expected_version, "buyurtma")
        gross = sum((q2(max(ZERO, O.billable_qty(i))) * q2(i.price) for i in order.items), ZERO)
        if body.amount is not None and q2(body.amount) > q2(gross):
            raise E.bad("DISCOUNT_TOO_LARGE", "Chegirma hisobdan katta", {"items_gross": O.money_str(gross)})
        order.discount_percent = body.percent if (body.percent is not None and body.percent > 0) else None
        order.discount_amount = ZERO if order.discount_percent is not None else q2(body.amount or 0)
        bump(order)
        O.recompute_order(order)
        emit(ctx, session, "order.changed", order_id=order.id, version=order.version,
             payload={"discount_amount": O.money_str(order.discount_amount), "reason": body.reason.strip()})
        return 200, O.order_out(order)
    return await idempotent(request, session, ctx, body, run)


# ---------- ofitsiant (E37) ----------
@router.post("/orders/{order_id}/assign-waiter", summary="Ofitsiant biriktirish (E37)")
async def assign_waiter(
    order_id: int, body: AssignWaiterIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("orders.assign_waiter")

    async def run(op):
        order = await O.get_order(session, ctx, order_id, lock=True)
        O.ensure_open(order)
        check_version(order, body.expected_version, "buyurtma")
        w = await _waiter(session, ctx, body.waiter_id)
        prev = order.waiter_id
        order.waiter_id, order.waiter_name = w.id, _display_name(w)
        bump(order)
        emit(ctx, session, "order.changed", order_id=order.id, version=order.version,
             payload={"waiter_id": w.id, "previous_waiter_id": prev, "reason": body.reason.strip()})
        return 200, O.order_out(order)
    return await idempotent(request, session, ctx, body, run)


# ---------- ticket: claim / reassign / start / ready (E39–E42) ----------
async def _load_ticket_items(session: AsyncSession, ctx: Ctx, ticket_id: int) -> tuple[KitchenTicket, KitchenOrder, list[KitchenOrderItem]]:
    """Yagona qulf tartibi: avval buyurtma, keyin ticket (handover/cancel bilan bir xil — deadlock bo'lmaydi)."""
    probe = await O.get_ticket(session, ctx, ticket_id)
    O.assert_station_scope(ctx, probe.station_id)
    order = await O.get_order(session, ctx, probe.order_id, lock=True)
    t = await O.get_ticket(session, ctx, ticket_id, lock=True)
    items = [i for i in order.items if i.ticket_id == t.id]
    return t, order, items


@router.post("/tickets/{ticket_id}/claim", summary="Ticketni olish (E39)")
async def claim_ticket(
    ticket_id: int, body: VersionIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Bitta oshpaz oladi; boshqasi olgan — 409 TICKET_ALREADY_CLAIMED. O'zi qayta olsa — o'sha holat."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("tickets.claim")

    async def run(op):
        t, order, items = await _load_ticket_items(session, ctx, ticket_id)
        if t.status == "COMPLETED":
            raise E.conflict("TICKET_COMPLETED", "Ticket tugallangan")
        check_version(t, body.expected_version, "ticket")
        if t.claimed_by is not None and t.claimed_by != ctx.user_id:
            raise E.conflict("TICKET_ALREADY_CLAIMED", "Ticketni boshqa oshpaz olgan", {"claimed_by": t.claimed_by})
        if t.claimed_by is None:
            t.claimed_by = ctx.user_id
            bump(t)
            emit(ctx, session, "ticket.changed", station_id=t.station_id, order_id=order.id, ticket_id=t.id, version=t.version,
                 payload={"claimed_by": t.claimed_by})
        return 200, await O.ticket_out(session, t, items)
    return await idempotent(request, session, ctx, body, run)


@router.post("/tickets/{ticket_id}/reassign", summary="Ticketni boshqa oshpazga berish (E40)")
async def reassign_ticket(
    ticket_id: int, body: ReassignIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Menejer: `cook_id` — bo'lim a'zosi (400 MEMBER_INVALID); null — claim bo'shatiladi."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("tickets.reassign")

    async def run(op):
        t, order, items = await _load_ticket_items(session, ctx, ticket_id)
        if t.status == "COMPLETED":
            raise E.conflict("TICKET_COMPLETED", "Ticket tugallangan")
        check_version(t, body.expected_version, "ticket")
        if body.cook_id is not None:
            cook = (await session.execute(select(User).where(User.id == body.cook_id, User.deleted_at.is_(None),
                                                             User.user_type == UserType.COOK, User.branch_id == ctx.branch_id))).scalar_one_or_none()
            if cook is None:
                raise E.bad("MEMBER_INVALID", "Oshpaz topilmadi yoki bu filialda emas", {"cook_id": body.cook_id})
            if t.station_id is not None:
                member = (await session.execute(select(KitchenStationMember.id).where(
                    KitchenStationMember.station_id == t.station_id, KitchenStationMember.user_id == cook.id))).scalar_one_or_none()
                if member is None:
                    raise E.bad("MEMBER_INVALID", "Oshpaz bu bo'lim a'zosi emas", {"cook_id": cook.id, "station_id": t.station_id})
        prev = t.claimed_by
        t.claimed_by = body.cook_id
        bump(t)
        emit(ctx, session, "ticket.changed", station_id=t.station_id, order_id=order.id, ticket_id=t.id, version=t.version,
             payload={"claimed_by": t.claimed_by, "previous": prev, "reason": body.reason.strip()})
        return 200, await O.ticket_out(session, t, items)
    return await idempotent(request, session, ctx, body, run)


def _take(item: KitchenOrderItem, bucket: str, qty: Decimal) -> None:
    have = q3(getattr(item, bucket))
    if qty > have:
        raise E.conflict("QTY_EXCEEDS_BUCKET", "So'ralgan miqdor bucketdagidan ko'p",
                         {"item_id": item.id, "bucket": bucket.replace("_qty", "").upper(), "available": str(have), "requested": str(qty)})
    setattr(item, bucket, have - qty)


async def _progress(session: AsyncSession, ctx: Ctx, ticket_id: int, body: TicketQtyIn, *, src: str, dst: str) -> tuple[KitchenTicket, KitchenOrder, list[KitchenOrderItem], list[int]]:
    t, order, items = await _load_ticket_items(session, ctx, ticket_id)
    if t.status == "COMPLETED":
        raise E.conflict("TICKET_COMPLETED", "Ticket tugallangan")
    check_version(t, body.expected_version, "ticket")
    if t.claimed_by is None:
        t.claimed_by = ctx.user_id
    elif t.claimed_by != ctx.user_id and ctx.role == Role.COOK:
        raise E.conflict("TICKET_ALREADY_CLAIMED", "Ticketni boshqa oshpaz olgan", {"claimed_by": t.claimed_by})
    by_id = {i.id: i for i in items}
    settings = await D.settings_for(session, ctx.branch_id, [i.product_id for i in items])
    touched: list[int] = []
    for line in body.items:
        item = by_id.get(line.item_id)
        if item is None:
            raise E.not_found("Qator bu ticketda yo'q", "ITEM_NOT_IN_TICKET")
        D.check_step(line.quantity, settings.get(item.product_id))
        q = q3(line.quantity)
        _take(item, src, q)
        setattr(item, dst, q3(getattr(item, dst)) + q)
        bump(item)
        O.sync_v1_status(item)
        touched.append(item.id)
    t.status = O.ticket_status_of(items)
    bump(t)
    bump(order)
    O.recompute_order(order)
    emit(ctx, session, "ticket.changed", station_id=t.station_id, order_id=order.id, ticket_id=t.id, version=t.version,
         payload={"status": t.status, "item_ids": touched})
    emit(ctx, session, "order.changed", order_id=order.id, version=order.version, payload={"kitchen_status": order.kitchen_status})
    return t, order, items, touched


@router.post("/tickets/{ticket_id}/start", summary="Tayyorlashni boshlash (E41)")
async def start_ticket(
    ticket_id: int, body: TicketQtyIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """WAITING → PREPARING (qator va miqdor bo'yicha, qisman mumkin). Claim bo'lmasa avtomatik olinadi."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("tickets.start_ready")

    async def run(op):
        t, order, items, _ = await _progress(session, ctx, ticket_id, body, src="waiting_qty", dst="preparing_qty")
        return 200, await O.ticket_out(session, t, items)
    return await idempotent(request, session, ctx, body, run)


@router.post("/tickets/{ticket_id}/ready", summary="Tayyor (E42)")
async def ready_ticket(
    ticket_id: int, body: TicketQtyIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """PREPARING → READY. Ofitsiantga yo'naltirilgan `kitchen.item.ready` hodisasi (`notification_id` bilan)."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("tickets.start_ready")

    async def run(op):
        t, order, items, touched = await _progress(session, ctx, ticket_id, body, src="preparing_qty", dst="ready_qty")
        emit(ctx, session, "kitchen.item.ready", station_id=t.station_id, order_id=order.id, ticket_id=t.id, version=order.version,
             target_user_id=order.waiter_id,
             payload={"notification_id": f"rdy-{t.id}-{op}", "item_ids": touched, "place_id": order.table_id})
        return 200, await O.ticket_out(session, t, items)
    return await idempotent(request, session, ctx, body, run)


# ---------- qo'lga berish (E43) ----------
@router.post("/orders/{order_id}/handover", summary="Taomni mijozga berish (E43)")
async def handover(
    order_id: int, body: TicketQtyIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """READY → HANDED; FINITE/kunlik taom — CONSUME. `expected_version` — buyurtma versiyasi."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("kitchen.handover")

    async def run(op):
        order = await O.get_order(session, ctx, order_id, lock=True)
        O.assert_order_visible(ctx, order)
        _cashier_takeaway_only(ctx, order)
        O.ensure_open(order)
        check_version(order, body.expected_version, "buyurtma")
        by_id = {i.id: i for i in order.items}
        settings = await D.settings_for(session, ctx.branch_id, [i.product_id for i in order.items])
        days = {}
        tickets: set[int] = set()
        for line in body.items:
            item = by_id.get(line.item_id)
            if item is None:
                raise E.not_found("Qator bu buyurtmada yo'q", "ITEM_NOT_IN_ORDER")
            D.check_step(line.quantity, settings.get(item.product_id))
            q = q3(line.quantity)
            _take(item, "ready_qty", q)
            item.handed_qty = q3(item.handed_qty) + q
            bump(item)
            O.sync_v1_status(item)
            if item.ticket_id is not None:
                tickets.add(item.ticket_id)
            if item.day_id is not None:
                day = days.get(item.day_id) or (await session.execute(select(D.KitchenDay).where(D.KitchenDay.id == item.day_id))).scalar_one_or_none()
                if day is not None and day.status == "OPEN":
                    days[item.day_id] = day
                    await C.move_item(session, ctx, day, item, "CONSUME", q, reason=f"Buyurtma #{order.id}", order_id=order.id, op=op)
        for tid in tickets:
            t = await O.get_ticket(session, ctx, tid, lock=True)
            t.status = O.ticket_status_of([i for i in order.items if i.ticket_id == tid])
            bump(t)
            emit(ctx, session, "ticket.changed", station_id=t.station_id, order_id=order.id, ticket_id=t.id, version=t.version, payload={"status": t.status})
        bump(order)
        O.recompute_order(order)
        emit(ctx, session, "order.changed", order_id=order.id, version=order.version, payload={"kitchen_status": order.kitchen_status})
        return 200, O.order_out(order, financial=_financial_visible(ctx))
    return await idempotent(request, session, ctx, body, run)


# ---------- qator bekor (E44) ----------
@router.post("/orders/{order_id}/items/{item_id}/cancel", summary="Qatorni (qismini) bekor qilish (E44)")
async def cancel_item(
    order_id: int, item_id: int, body: ItemCancelIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """To'lovgacha: WAITING → RELEASE; PREPARING/READY → WASTE (yoki returnable taomda RESTOCK — porsiya qaytadi).
    To'langan buyurtma — 409 USE_RETURN_FLOW: berilgan taom E45 (returns), hali berilmagani — reversals. Hisob kamayadi."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("orders.cancel_item")

    async def run(op):
        order = await O.get_order(session, ctx, order_id, lock=True)
        O.assert_order_visible(ctx, order)
        O.ensure_open(order)
        if order.financial_status == "PAID":
            raise E.conflict("USE_RETURN_FLOW", "Buyurtma to'langan — qaytarish (E45) ishlating")
        check_version(order, body.expected_version, "buyurtma")
        item = next((i for i in order.items if i.id == item_id), None)
        if item is None:
            raise E.not_found("Qator topilmadi")
        setting = await D.get_setting(session, ctx.branch_id, item.product_id)
        D.check_step(body.quantity, setting)
        q = q3(body.quantity)
        bucket = {"WAITING": "waiting_qty", "PREPARING": "preparing_qty", "READY": "ready_qty"}[body.from_state]
        if body.from_state == "WAITING" and body.disposition != "RELEASE":
            raise E.bad("DISPOSITION_INVALID", "Hali tayyorlanmagan qator uchun faqat RELEASE")
        if body.from_state != "WAITING" and body.disposition == "RELEASE":
            raise E.bad("DISPOSITION_INVALID", "Tayyorlanayotgan/tayyor qator uchun WASTE yoki RESTOCK")
        if body.disposition == "RESTOCK" and not (setting is not None and setting.returnable_to_stock):
            raise E.bad("DISPOSITION_INVALID", "Bu taom stokka qaytarilmaydi (returnable_to_stock=false)")
        if body.disposition == "RESTOCK" and item.composition_version is not None:
            raise E.bad("DISPOSITION_INVALID", "Tarkibli taom stokka qaytarilmaydi — WASTE tanlang")
        _take(item, bucket, q)
        item.cancelled_qty = q3(item.cancelled_qty) + q
        bump(item)
        O.sync_v1_status(item)
        if item.day_id is not None:
            day = (await session.execute(select(D.KitchenDay).where(D.KitchenDay.id == item.day_id))).scalar_one_or_none()
            if day is not None and day.status == "OPEN":
                type_ = "WASTE" if body.disposition == "WASTE" else "RELEASE"
                await C.move_item(session, ctx, day, item, type_, q, reason=body.reason.strip(), order_id=order.id, op=op)
                emit(ctx, session, "availability.changed", station_id=item.station_id, payload={"day_id": day.id, "product_id": item.product_id})
        if item.ticket_id is not None:
            t = await O.get_ticket(session, ctx, item.ticket_id, lock=True)
            t.status = O.ticket_status_of([i for i in order.items if i.ticket_id == t.id])
            bump(t)
            emit(ctx, session, "ticket.changed", station_id=t.station_id, order_id=order.id, ticket_id=t.id, version=t.version,
                 payload={"status": t.status, "cancelled_item_id": item.id, "quantity": str(q)})
        bump(order)
        O.recompute_order(order)
        emit(ctx, session, "order.changed", order_id=order.id, version=order.version,
             payload={"cancelled_item_id": item.id, "quantity": str(q), "disposition": body.disposition, "reason": body.reason.strip()})
        if body.from_state in ("WAITING", "PREPARING") and not O.is_self_service(order):
            # Taom hali oshxonada (kutilmoqda/tayyorlanmoqda) — bo'lim printeriga «BEKOR QILINDI» cheki.
            reason = body.reason.strip()
            remaining = max(ZERO, q3(item.quantity) - q3(item.cancelled_qty))
            place_name, _hall = await O.place_names(session, order.table_id)
            doc = PR.cancel_document(order, item, station_name=await O.station_name(session, item.station_id),
                                     place_name=place_name, cancelled_quantity=q, remaining_quantity=remaining,
                                     reason=reason)
            await PR.enqueue(session, ctx, branch_id=ctx.branch_id, document_type=PR.DOC_CANCEL, source_id=item.id,
                             document_version=int(item.version), station_id=item.station_id, order_id=order.id,
                             document=doc)
        return 200, O.order_out(order)
    return await idempotent(request, session, ctx, body, run)


# ---------- qaytarish (E45) va reversal (spec v2 U05) ----------
def _return_out(r: KitchenOrderReturn) -> dict:
    return {"id": r.id, "order_id": r.order_id, "kind": getattr(r, "kind", None) or "RETURN",
            "total_amount": O.money_str(r.total_amount), "debt_reduced": O.money_str(r.debt_reduced),
            "refunded": O.money_str(r.refunded), "unpaid_bill_reduction": O.money_str(r.unpaid_bill_reduction), "reason": r.reason,
            "sale_return_id": r.sale_return_id, "items": r.items, "operation_id": r.operation_id, "created_at": O.iso(r.created_at)}


async def _ledger_move(session: AsyncSession, ctx: Ctx, order: KitchenOrder, item: KitchenOrderItem, type_: str, q: Decimal,
                       reason: str, op: str) -> None:
    """Kunlik porsiya ledgeri (ochiq kun bo'lsa). Kun yopilgan bo'lsa — porsiya harakati yo'q (tarix o'zgarmas)."""
    if item.day_id is None:
        return
    day = (await session.execute(select(D.KitchenDay).where(D.KitchenDay.id == item.day_id))).scalar_one_or_none()
    if day is None or day.status != "OPEN":
        return
    await C.move_item(session, ctx, day, item, type_, q, reason=reason, order_id=order.id, op=op)
    emit(ctx, session, "availability.changed", station_id=item.station_id, payload={"day_id": day.id, "product_id": item.product_id})


@router.post("/orders/{order_id}/returns", status_code=201, summary="Berilgan taomni qaytarish (E45)")
async def return_items(
    order_id: int, body: OrderReturnIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """HANDED qatordan. To'lovgacha (UNPAID) — hisob kamayadi; to'langan (PAID) — SaleReturn: qarz-birinchi (faqat
    SHU sotuvning qolgan qarzi — `debt_ledger`; boshqa buyurtma qarzi yoki umumiy balans emas), qolgan pul
    `refund_allocations` bilan kassadan (yetmasa 400 REFUND_ALLOCATION_REQUIRED; hisob bo'yicha shu sotuvga tushgan +
    shu sotuv uchun undirilgan puldan oshsa 400 REFUND_ACCOUNT_LIMIT). Javobda `debt_outstanding` — shu sotuvdan qolgan qarz. Summa — settle'da
    muzlagan qator qiymatidan (chegirma/xizmat haqi bilan). Porsiya: RESTOCK (returnable taom) — ledgerga va retail
    omborga qaytadi; WASTE/NO_RESTOCK — hech qayerga qaytmaydi."""
    ctx = await resolve_ctx(session, user, branch_id)

    async def run(op):
        order = await O.get_order(session, ctx, order_id, lock=True)
        O.assert_order_visible(ctx, order)
        paid = order.financial_status == "PAID"
        if not paid and O.is_self_service(order) and ctx.has("orders.self_service"):
            pass                                    # o'ziga xizmat: kassir to'lovgacha xato kiritilgan taomni hisobdan chiqaradi
        else:
            ctx.require("orders.return.postpaid" if paid else "orders.return.prepaid")
        if order.financial_status == "CANCELLED":
            raise E.conflict("ORDER_CANCELLED", "Buyurtma bekor qilingan")
        check_version(order, body.expected_version, "buyurtma")
        by_id = {i.id: i for i in order.items}
        settings = await D.settings_for(session, ctx.branch_id, [i.product_id for i in order.items])
        refunded = await F.paid_refunds_by_item(session, order.id) if paid else {}
        bill_before = q2(order.total_amount)
        total = ZERO
        lines_out = []
        per_product: dict[int, dict] = {}
        restock: dict[int, Decimal] = {}
        reason = body.reason.strip()
        for line in body.items:
            item = by_id.get(line.item_id)
            if item is None:
                raise E.not_found("Qator bu buyurtmada yo'q", "ITEM_NOT_IN_ORDER")
            if line.from_state != "HANDED":
                raise E.bad("FROM_STATE_INVALID", "Qaytarish faqat HANDED qatordan; tayyorlanmagan qism uchun E44 (cancel) yoki reversals")
            if line.disposition == "RELEASE":
                raise E.bad("DISPOSITION_INVALID", "Berilgan taom uchun RESTOCK, WASTE yoki NO_RESTOCK", {"item_id": item.id})
            setting = settings.get(item.product_id)
            D.check_step(line.quantity, setting)
            q = q3(line.quantity)
            left = q3(item.handed_qty) - q3(item.returned_qty)
            if q > left:
                raise E.conflict("QTY_EXCEEDS_BUCKET", "Qaytarish berilgan miqdordan ko'p",
                                 {"item_id": item.id, "bucket": "HANDED", "available": str(left), "requested": str(q)})
            if line.disposition == "RESTOCK" and not (setting is not None and setting.returnable_to_stock):
                raise E.bad("DISPOSITION_INVALID", "Bu taom stokka qaytarilmaydi (returnable_to_stock=false)", {"item_id": item.id})
            if line.disposition == "RESTOCK" and item.composition_version is not None:
                raise E.bad("DISPOSITION_INVALID", "Tarkibli taom stokka qaytarilmaydi — WASTE yoki NO_RESTOCK", {"item_id": item.id})
            if paid:
                amount = F.refund_value(item, q, refunded.get(item.id, (ZERO, ZERO)))
                done_q, done_a = refunded.get(item.id, (ZERO, ZERO))
                refunded[item.id] = (done_q + q, done_a + amount)
            else:
                amount = q2(q * q2(item.price))
            item.returned_qty = q3(item.returned_qty) + q
            bump(item)
            total += amount
            lines_out.append({"item_id": item.id, "product_id": item.product_id, "quantity": str(q), "amount": O.money_str(amount),
                              "disposition": line.disposition, "from_state": "HANDED"})
            agg = per_product.setdefault(item.product_id, {"quantity": ZERO, "amount": ZERO, "price": q2(item.price)})
            agg["quantity"] += q
            agg["amount"] += amount
            if line.disposition == "RESTOCK":
                restock[item.product_id] = restock.get(item.product_id, ZERO) + q
                await _ledger_move(session, ctx, order, item, "RESTOCK", q, reason, op)
        ret = KitchenOrderReturn(order_id=order.id, branch_id=ctx.branch_id, kind="RETURN", total_amount=total, reason=reason,
                                 actor_id=ctx.user_id, items=lines_out, operation_id=op)
        if not paid:
            if body.refund_allocations:
                raise E.bad("REFUND_NOT_APPLICABLE", "To'lanmagan buyurtmada pul qaytarilmaydi — hisob kamayadi")
            O.recompute_order(order)                # chegirma/xizmat haqi bilan haqiqiy kamayish
            reduction = max(ZERO, bill_before - q2(order.total_amount))
            ret.total_amount = reduction
            ret.unpaid_bill_reduction = reduction
        else:
            sale_return, debt_part, money_part = await F.paid_refund(
                session, ctx, order, op=op, total=total, per_product=per_product, restock=restock,
                allocations=body.refund_allocations, reason=reason)
            ret.sale_return_id = sale_return.id
            ret.debt_reduced = debt_part
            ret.refunded = money_part
            ret.service_amount, ret.commission_amount = await F.refund_shares(session, order, total)
        session.add(ret)
        await session.flush()
        bump(order)
        O.recompute_order(order)
        emit(ctx, session, "order.changed", order_id=order.id, version=order.version,
             payload={"return_id": ret.id, "total_amount": O.money_str(total), "paid": paid})
        debt_left = (await F.debt_state(session, order))[0] if paid else ZERO
        return 201, {"return": _return_out(ret), "order": O.order_out(order), "debt_outstanding": O.money_str(debt_left)}
    return await idempotent(request, session, ctx, body, run, resource=("kitchen_order_return", lambda p: p["return"]["id"]))


@router.post("/orders/{order_id}/reversals", status_code=201, summary="To'langan, lekin berilmagan taomni qaytarish (spec v2 U05)")
async def reverse_items(
    order_id: int, body: ReversalIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Faqat PAID buyurtma (UNPAID — 409 USE_CANCEL_FLOW, E44). Bitta tranzaksiyada: miqdor bucketdan chiqadi
    (WAITING→RELEASE; PREPARING/READY→WASTE yoki returnable taom uchun RESTOCK), kunlik ledger harakati, pul —
    qarz-birinchi (`debt_reduction` — faqat SHU sotuvning qolgan qarzi, `debt_ledger`), qolgani `refund_allocations`
    bilan (hisob bo'yicha shu sotuvga tushgan + shu sotuv uchun undirilgan puldan oshmaydi; `debt_outstanding` javobda),
    SaleReturn (retail omborga faqat RELEASE/RESTOCK miqdori qaytadi; WASTE — yo'q), audit va hodisa.
    Moliya holati PAID qoladi; `refund_status` — NONE | PARTIALLY_REFUNDED | REFUNDED. Bandlik o'zgarmaydi.
    Huquq: CASHIER / MANAGER / OWNER o'z filialida."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("orders.reverse")

    async def run(op):
        order = await O.get_order(session, ctx, order_id, lock=True)
        O.assert_order_visible(ctx, order)
        if order.financial_status != "PAID":
            raise E.conflict("USE_CANCEL_FLOW", "Buyurtma hali to'lanmagan — qatorni bekor qiling (E44)")
        check_version(order, body.expected_version, "buyurtma")
        by_id = {i.id: i for i in order.items}
        settings = await D.settings_for(session, ctx.branch_id, [i.product_id for i in order.items])
        refunded = await F.paid_refunds_by_item(session, order.id)
        reason = body.reason.strip()
        total = ZERO
        lines_out = []
        per_product: dict[int, dict] = {}
        restock: dict[int, Decimal] = {}
        tickets: set[int] = set()
        for line in body.items:
            item = by_id.get(line.item_id)
            if item is None:
                raise E.not_found("Qator bu buyurtmada yo'q", "ITEM_NOT_IN_ORDER")
            setting = settings.get(item.product_id)
            D.check_step(line.quantity, setting)
            if line.from_state == "WAITING" and line.disposition != "RELEASE":
                raise E.bad("DISPOSITION_INVALID", "Hali tayyorlanmagan qator uchun faqat RELEASE", {"item_id": item.id})
            if line.from_state != "WAITING" and line.disposition == "RELEASE":
                raise E.bad("DISPOSITION_INVALID", "Tayyorlanayotgan/tayyor qator uchun WASTE yoki RESTOCK", {"item_id": item.id})
            if line.disposition == "RESTOCK" and not (setting is not None and setting.returnable_to_stock):
                raise E.bad("DISPOSITION_INVALID", "Bu taom stokka qaytarilmaydi (returnable_to_stock=false)", {"item_id": item.id})
            if line.disposition == "RESTOCK" and item.composition_version is not None:
                raise E.bad("DISPOSITION_INVALID", "Tarkibli taom stokka qaytarilmaydi — WASTE tanlang", {"item_id": item.id})
            q = q3(line.quantity)
            _take(item, {"WAITING": "waiting_qty", "PREPARING": "preparing_qty", "READY": "ready_qty"}[line.from_state], q)
            amount = F.refund_value(item, q, refunded.get(item.id, (ZERO, ZERO)))
            done_q, done_a = refunded.get(item.id, (ZERO, ZERO))
            refunded[item.id] = (done_q + q, done_a + amount)
            item.cancelled_qty = q3(item.cancelled_qty) + q
            bump(item)
            O.sync_v1_status(item)
            if item.ticket_id is not None:
                tickets.add(item.ticket_id)
            await _ledger_move(session, ctx, order, item, "WASTE" if line.disposition == "WASTE" else "RELEASE", q, reason, op)
            if line.disposition in ("RELEASE", "RESTOCK"):     # tayyorlanmagan yoki qayta sotiladigan — omborga qaytadi
                restock[item.product_id] = restock.get(item.product_id, ZERO) + q
            total += amount
            lines_out.append({"item_id": item.id, "product_id": item.product_id, "quantity": str(q), "amount": O.money_str(amount),
                              "disposition": line.disposition, "from_state": line.from_state})
            agg = per_product.setdefault(item.product_id, {"quantity": ZERO, "amount": ZERO, "price": q2(item.price)})
            agg["quantity"] += q
            agg["amount"] += amount
        sale_return, debt_part, money_part = await F.paid_refund(
            session, ctx, order, op=op, total=total, per_product=per_product, restock=restock,
            allocations=body.refund_allocations, reason=reason)
        service_share, commission_share = await F.refund_shares(session, order, total)
        ret = KitchenOrderReturn(order_id=order.id, branch_id=ctx.branch_id, kind="REVERSAL", total_amount=total, reason=reason,
                                 actor_id=ctx.user_id, items=lines_out, operation_id=op, sale_return_id=sale_return.id,
                                 debt_reduced=debt_part, refunded=money_part, service_amount=service_share,
                                 commission_amount=commission_share)
        session.add(ret)
        await session.flush()
        for tid in sorted(tickets):
            t = await O.get_ticket(session, ctx, tid, lock=True)
            t.status = O.ticket_status_of([i for i in order.items if i.ticket_id == tid])
            bump(t)
            emit(ctx, session, "ticket.changed", station_id=t.station_id, order_id=order.id, ticket_id=t.id, version=t.version,
                 payload={"status": t.status})
        bump(order)
        O.recompute_order(order)
        emit(ctx, session, "order.changed", order_id=order.id, version=order.version,
             payload={"reversal_id": ret.id, "total_amount": O.money_str(total)})
        allocations = [{"payment_account_id": a.cashbox_id, "payment_type": a.payment_type, "amount": O.money_str(a.amount)}
                       for a in body.refund_allocations]
        return 201, {"operation_id": op, "order_id": order.id, "version": order.version, "reversal_id": ret.id,
                     "reversed_amount": O.money_str(total), "debt_reduction": O.money_str(debt_part),
                     "refund_total": O.money_str(money_part), "refund_allocations": allocations,
                     "debt_outstanding": O.money_str((await F.debt_state(session, order))[0]),
                     "financial_status": order.financial_status, "refund_status": await F.refund_status(session, order),
                     "kitchen_status": order.kitchen_status, "occupancy_status": order.occupancy_status,
                     "reversal": _return_out(ret), "order": O.order_out(order)}
    return await idempotent(request, session, ctx, body, run, resource=("kitchen_order_return", lambda p: p["reversal_id"]))


# ---------- hisob-kitob (E46) ----------
async def _resolve_shift(session: AsyncSession, ctx: Ctx, pos_station_id: Optional[int]) -> PosStation:
    """Faol smena (spec v2 U07): sotuv nuqtasi (`pos_station_id`) shu filialniki, faol va smenasi OCHIQ bo'lsin;
    kassir boshqa kassir egallab turgan nuqtadan sotmaydi. Berilmasa — kassirning o'zi egallagan nuqta, bo'lmasa
    filialdagi yagona ochiq nuqta. Ochiq smena yo'q — 409 SHIFT_REQUIRED; yopiq — 409 SHIFT_CLOSED;
    begona/yo'q nuqta — 404 SHIFT_NOT_FOUND. Yangi smena tizimi yo'q — mavjud POS smenasi (`pos_stations`)."""
    from apps.station.service import STALE_AFTER

    now = datetime.now()

    def busy_by_other(st: PosStation) -> bool:
        fresh = st.occupied_seen_at is not None and now - st.occupied_seen_at < STALE_AFTER
        return fresh and st.occupied_by is not None and st.occupied_by != ctx.user_id

    if pos_station_id is not None:
        st = (await session.execute(select(PosStation).where(PosStation.id == pos_station_id, PosStation.deleted_at.is_(None)))).scalar_one_or_none()
        if st is None or (st.branch_id is not None and st.branch_id != ctx.branch_id):
            raise E.not_found("Sotuv nuqtasi topilmadi", "SHIFT_NOT_FOUND")
        if not st.is_active or not st.is_open:
            raise E.conflict("SHIFT_CLOSED", "Sotuv nuqtasi smenasi yopiq — avval smenani oching", {"pos_station_id": st.id})
        if ctx.role == Role.CASHIER and busy_by_other(st):
            raise E.conflict("SHIFT_NOT_YOURS", "Bu sotuv nuqtasini boshqa kassir egallagan", {"pos_station_id": st.id})
        return st
    rows = list((await session.execute(select(PosStation).where(
        PosStation.deleted_at.is_(None), PosStation.is_active.is_(True), PosStation.is_open.is_(True),
        PosStation.branch_id == ctx.branch_id).order_by(PosStation.sort_order, PosStation.id))).scalars().all())
    mine = [st for st in rows if st.occupied_by == ctx.user_id and not busy_by_other(st)]
    if mine:
        return mine[0]
    usable = [st for st in rows if not busy_by_other(st)] if ctx.role == Role.CASHIER else rows
    if len(usable) == 1:
        return usable[0]
    if not rows:
        raise E.conflict("SHIFT_REQUIRED", "Filialda ochiq smena yo'q — menejer sotuv nuqtasi smenasini ochsin")
    raise E.conflict("SHIFT_REQUIRED", "Bir nechta ochiq sotuv nuqtasi bor — `pos_station_id` bering",
                     {"pos_station_ids": [st.id for st in rows]})


async def _check_payment_accounts(session: AsyncSession, ctx: Ctx, cashbox_ids: set[int]) -> None:
    """To'lov hisobi (kassa) mavjud, faol va shu filialniki bo'lsin."""
    if not cashbox_ids:
        return
    rows = {c.id: c for c in (await session.execute(select(Cashbox).where(Cashbox.id.in_(cashbox_ids)))).scalars().all()}
    bad = sorted(cid for cid in cashbox_ids if cid not in rows or rows[cid].deleted_at is not None or not rows[cid].is_active
                 or (rows[cid].branch_id is not None and rows[cid].branch_id != ctx.branch_id))
    if bad:
        raise E.bad("PAYMENT_ACCOUNT_INVALID", "To'lov hisobi (kassa) topilmadi, nofaol yoki boshqa filialniki", {"cashbox_ids": bad})


@router.post("/orders/{order_id}/settle", summary="Hisobni yopish — sotuv (E46)")
async def settle(
    order_id: int, body: SettleIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Σ payments = hisob (400 PAYMENTS_MISMATCH). DEBT — mijoz (telefonli) va `debt_due_date` shart (qarz limiti yo'q).
    Faqat ochiq smenada (`pos_station_id` yoki kassir egallagan / filialdagi yagona ochiq nuqta; aks holda 409
    SHIFT_REQUIRED / SHIFT_CLOSED). To'lov hisobi (kassa) shu filialniki (400 PAYMENT_ACCOUNT_INVALID). Sotuv mavjud
    `create_sale_idempotent` orqali (ombor, qarz, fiskal, 1C, kashbek — magazin bilan bir xil); `sale_external_id`
    boshqa mavjud sotuvga tegishli bo'lsa 409 SALE_EXTERNAL_ID_TAKEN (summa teng bo'lsa ham o'zlashtirilmaydi).
    Moliya PAID; oshxona va bandlik holatlari o'zgarmaydi (taom berilaveradi, joy release'gacha band).
    `print_receipt` (CR4, standart true): false — hamma narsa odatdagidek, faqat SALE_RECEIPT job yaratilmaydi
    (`print_jobs: []`; replay ham job yaratmaydi). Chek keyin kerak bo'lsa — `POST /sales/{sale_id}/receipt-jobs` (CR2)."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("orders.settle")
    created_sale = {}

    async def run(op):
        from apps.sale.routes import SALE_NOT_ALLOWED, may_sell
        if not may_sell(ctx.user):          # kassir sotish huquqi o'chirilgan (users.can_sell); replay — avvalgi javob
            raise E.forbidden("SALE_NOT_ALLOWED", SALE_NOT_ALLOWED)
        order = await O.get_order(session, ctx, order_id, lock=True)
        O.assert_order_visible(ctx, order)
        O.ensure_open(order)
        if order.financial_status == "PAID":
            raise E.conflict("ORDER_ALREADY_PAID", "Buyurtma allaqachon to'langan", {"sale_id": order.sale_id})
        if order.financial_status == "CANCELLED":
            raise E.conflict("ORDER_CANCELLED", "Buyurtma bekor qilingan")
        check_version(order, body.expected_version, "buyurtma")
        O.recompute_order(order)
        lines = [(i, O.billable_qty(i)) for i in order.items]
        lines = [(i, q) for i, q in lines if q > 0]
        if not lines:
            raise E.conflict("ORDER_EMPTY", "Hisobda taom yo'q")
        total = q2(order.total_amount)
        paid_sum = sum((q2(p.amount) for p in body.payments), ZERO)
        if paid_sum != total:
            raise E.bad("PAYMENTS_MISMATCH", "To'lovlar yig'indisi hisobga teng emas",
                        {"total_amount": O.money_str(total), "payments_total": O.money_str(paid_sum)})
        debt = sum((q2(p.amount) for p in body.payments if p.payment_type == "DEBT"), ZERO)
        customer_id = body.customer_id if body.customer_id is not None else order.customer_id
        customer = await O.check_customer(session, ctx, customer_id)
        if debt > 0:
            if customer is None:
                raise E.bad("CUSTOMER_REQUIRED", "Nasiya uchun mijoz shart")
            if not (customer.phone_number or getattr(customer, "phone_number1", None)):
                raise E.bad("CUSTOMER_PHONE_REQUIRED", "Nasiya uchun mijoz telefoni shart")
            if body.debt_due_date is None:
                raise E.bad("DEBT_DUE_DATE_REQUIRED", "Nasiya uchun `debt_due_date` shart")
            if body.debt_due_date < today_local():
                raise E.bad("DEBT_DUE_DATE_PAST", "Qarz muddati o'tgan sana bo'lmasin")
        station = await _resolve_shift(session, ctx, body.pos_station_id)
        await _check_payment_accounts(session, ctx, {p.cashbox_id for p in body.payments if p.cashbox_id is not None})
        sale_data = SaleCreate(
            external_id=(body.sale_external_id or f"KS-{order.external_id}")[:100], branch_id=order.branch_id,
            customer_id=customer.id if customer else None, total_amount=total, discount_amount=q2(order.discount_amount),
            station_id=station.id, cash_received=q2(body.cash_received), change_amount=q2(body.change_amount),
            # Qator: summa = miqdor × narx + xizmat haqi ulushi, chegirma — qator ulushi (Σ amount − discount = total)
            items=[SaleItemCreate(product_id=i.product_id, quantity=q, price=q2(i.price), discount=q2(i.discount or 0),
                                  amount=q2(q * q2(i.price)) + q2(i.service_amount or 0))
                   for i, q in lines],
            payments=[PaymentCreate(payment_type=PaymentType(p.payment_type), amount=q2(p.amount), cashbox_id=p.cashbox_id) for p in body.payments],
            # Nasiya muddati sotuvga ham yoziladi — admin «Qarz muddatlari» oshxona qarzlarini ham ko'rsatsin
            debt_due_date=body.debt_due_date if debt > 0 else None,
        )
        sale, created = await create_sale_idempotent(session, sale_data, cashier_id=ctx.user_id, company_id=ctx.company_id,
                                                     cashier_branch_id=ctx.branch_id)
        if not created:
            # Mavjud sotuv (kassa/boshqa buyurtma) faqat summasi teng bo'lgani uchun o'zlashtirilmaydi — order→sale
            # bog'lanishi yagona: bu buyurtma uchun sotuv faqat shu settle'da yaratiladi.
            raise E.conflict("SALE_EXTERNAL_ID_TAKEN", "Bu sotuv raqami boshqa sotuvda ishlatilgan", {"sale_id": sale.id})
        for i, q in lines:   # qator qiymati muzlaydi — keyingi qaytarish/reversal shundan hisoblanadi
            i.settled_qty = q
        now = datetime.now()
        order.financial_status = "PAID"
        order.paid_at = now
        order.sale_id = sale.id
        order.customer_id = customer.id if customer else order.customer_id
        order.debt_amount = debt
        order.debt_due_date = body.debt_due_date if debt > 0 else None
        order.closed_by = ctx.user_id
        order.closed_by_name = _display_name(ctx.user)
        bump(order)
        O.recompute_order(order)
        place_name, _hall = await O.place_names(session, order.table_id)
        jobs = []
        if body.print_receipt:      # CR4: false — sotuv odatdagidek, faqat chek ishi yaratilmaydi (keyin — CR2 yo'li)
            units, comps = await O.print_extras(session, [i for i, _q in lines])
            jobs = await PR.enqueue(session, ctx, branch_id=ctx.branch_id, document_type=PR.DOC_RECEIPT, source_id=sale.id,
                                    document_version=1, order_id=order.id,
                                    document=PR.bill_document(order, [i for i, _q in lines], place_name=place_name, paid=total - debt,
                                                              debt=debt, title="Chek", units=units, components=comps))
        emit(ctx, session, "order.changed", order_id=order.id, version=order.version,
             payload={"financial_status": "PAID", "sale_id": sale.id})
        if created:
            created_sale["sale"] = sale
        return 200, {"order": O.order_out(order), "pos_station_id": station.id,
                     "sale": {"id": sale.id, "external_id": sale.external_id, "created": created,
                                                           "total_amount": O.money_str(sale.total_amount),
                                                           "status": O.status_str(sale.status), "fiscal_status": O.status_str(sale.fiscal_status)},
                     "print_jobs": [PR.job_out(j) for j in jobs]}
    resp = await idempotent(request, session, ctx, body, run, resource=("sale", lambda p: p["sale"]["id"]))
    sale = created_sale.get("sale")
    if sale is not None:   # commitdan keyin — magazin yo'lidagi kabi, xatosi sotuvni buzmaydi
        try:
            await publish_negative_sale(sale)
        except Exception:  # noqa: BLE001
            pass
        await accrue_after_sale(session, sale)
    return resp


# ---------- joyni bo'shatish (E47) ----------
async def _serve_remaining(session: AsyncSession, ctx: Ctx, order: KitchenOrder, items: list[KitchenOrderItem], op: str) -> list[dict]:
    """TO'LANGAN hisobni bo'shatishda oshxonani yakunlash: hali ochiq (kutilayotgan / tayyorlanayotgan / tayyor) porsiyalar
    «berildi» ga o'tadi, kunlik porsiya `handover` dagidek CONSUME bo'ladi, ticketlar qayta hisoblanadi.

    Nega kerak: oshpaz ko'pincha chop etilgan chekka qarab ishlaydi va ilovada «boshladim / tayyor» ni bosmaydi — mijoz
    to'lab ketgan bo'lsa ham joy band qolardi (kassir va ofitsiantda oshxona bosqichlarini yopish huquqi yo'q).
    Faqat `financial_status == "PAID"` da chaqiriladi (chaqiruvchi kafolatlaydi): to'langan buyurtmaga taom qo'shib
    bo'lmaydi (`ensure_unpaid`), demak bu yerda yopilayotgan har porsiya uchun pul olingan.
    Qulf tartibi o'sha: buyurtma (chaqiruvchida) → ticketlar → kun balansi. Qaytaradi: [{item_id, quantity}]."""
    served: list[tuple[KitchenOrderItem, Decimal]] = []
    for item in sorted(items, key=lambda i: i.id):
        q = q3(item.waiting_qty) + q3(item.preparing_qty) + q3(item.ready_qty)
        if q <= ZERO:
            continue
        item.waiting_qty = ZERO
        item.preparing_qty = ZERO
        item.ready_qty = ZERO
        item.handed_qty = q3(item.handed_qty) + q
        bump(item)
        O.sync_v1_status(item)
        served.append((item, q))
    for tid in sorted({i.ticket_id for i, _ in served if i.ticket_id is not None}):
        t = await O.get_ticket(session, ctx, tid, lock=True)
        t.status = O.ticket_status_of([i for i in order.items if i.ticket_id == tid])
        bump(t)
        emit(ctx, session, "ticket.changed", station_id=t.station_id, order_id=order.id, ticket_id=t.id, version=t.version,
             payload={"status": t.status, "item_ids": [i.id for i, _ in served if i.ticket_id == tid], "auto_served": True})
    days: dict[int, Optional[D.KitchenDay]] = {}
    for item, q in served:
        if item.day_id is None:
            continue
        if item.day_id not in days:
            days[item.day_id] = (await session.execute(select(D.KitchenDay).where(D.KitchenDay.id == item.day_id))).scalar_one_or_none()
        day = days[item.day_id]
        if day is not None and day.status == "OPEN":   # yopilgan kun tarixi o'zgarmaydi (handover bilan bir xil)
            await C.move_item(session, ctx, day, item, "CONSUME", q, reason=f"Buyurtma #{order.id} (to'langan hisob bo'shatildi)",
                              order_id=order.id, op=op)
    return [{"item_id": i.id, "quantity": O.qty_str(q)} for i, q in served]


@router.post("/orders/{order_id}/release", summary="Joyni bo'shatish / buyurtmani yakunlash (E47)")
async def release(
    order_id: int, body: ReleaseIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Moliya PAID bo'lishi shart — yoki hech narsa berilmagan va hisob 0 bo'lsa buyurtma CANCELLED bo'ladi (mijoz
    buyurtma bermay ketdi); aks holda 409 ORDER_UNPAID. Tayyorlanmagan / olib chiqilmagan taom bo'lsa: hisob
    TO'LANGAN — qolgan porsiyalar shu so'rovning o'zida «berildi» deb yopiladi (`_serve_remaining`, javobda
    `auto_served`); to'lanmagan — 409 UNFINISHED_ITEMS (to'lanmagan taom yopilib ketmaydi).
    Seating RELEASED, joy FREE yoki RESERVED (joriy bron bo'lsa), buyurtma CLOSED."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("places.release")

    async def run(op):
        if not body.customer_departed:
            raise E.bad("CUSTOMER_DEPARTED_REQUIRED", "`customer_departed: true` tasdig'i shart")
        order = await O.get_order(session, ctx, order_id, lock=True)
        O.assert_order_visible(ctx, order)
        O.ensure_open(order)
        check_version(order, body.expected_version, "buyurtma")
        unfinished = [i for i in order.items if q3(i.waiting_qty) + q3(i.preparing_qty) + q3(i.ready_qty) > 0]
        auto_served: list[dict] = []
        if unfinished:
            if order.financial_status != "PAID":   # to'lanmagan hisob taomni tashlab yopilmaydi
                raise E.conflict("UNFINISHED_ITEMS", "Tayyorlanayotgan yoki olib chiqilmagan taomlar bor",
                                 {"item_ids": [i.id for i in unfinished]})
            # To'langan va mijoz ketyapti: taomni yakunlash — bo'shatishning o'zi.
            auto_served = await _serve_remaining(session, ctx, order, unfinished, op)
        O.recompute_order(order)
        if order.financial_status == "UNPAID":
            handed = any(q3(i.handed_qty) > 0 for i in order.items)
            if O.is_self_service(order):            # o'ziga xizmat: to'lovgacha hammasi xato deb qaytarilgan — hisob 0, bekor
                handed = any(q3(i.handed_qty) - q3(i.returned_qty) > 0 for i in order.items)
            if handed or q2(order.total_amount) > 0:
                raise E.conflict("ORDER_UNPAID", "Hisob to'lanmagan — avval settle (E46)", {"total_amount": O.money_str(order.total_amount)})
            order.financial_status = "CANCELLED"
            order.cancel_reason = "Mijoz buyurtma bermay ketdi"
        place_status = None
        if order.seating_id is not None:
            seat = await P.get_seating(session, ctx, order.seating_id, lock=True)
            if seat.status == "OCCUPIED":
                seat.status = "RELEASED"
                seat.released_at = now_utc()
                seat.released_by = ctx.user_id
                bump(seat)
            place_status = P.place_status_after_release(await P.has_current_reservation(session, seat.place_id))
            emit(ctx, session, "occupancy.changed", order_id=order.id, payload={"place_id": seat.place_id, "status": place_status})
        if order.table_id is not None:
            order.occupancy_status = "RELEASED"
        for t in (await session.execute(select(KitchenTicket).where(KitchenTicket.order_id == order.id, KitchenTicket.status != "COMPLETED"))).scalars().all():
            t.status = "COMPLETED"
            bump(t)
        bump(order)
        O.recompute_order(order)
        if O.status_str(order.status) == "OPEN":   # hamma taom tugagan, moliya yakunlangan, joy bo'sh — yopiladi
            order.status = KitchenOrderStatus.CLOSED
            order.closed_at = datetime.now()
        order.closed_by = order.closed_by or ctx.user_id
        order.closed_by_name = order.closed_by_name or _display_name(ctx.user)
        payload = {"status": O.status_str(order.status)}
        if auto_served:
            payload.update({"kitchen_status": order.kitchen_status, "auto_served": auto_served})
        emit(ctx, session, "order.changed", order_id=order.id, version=order.version, payload=payload)
        out = O.order_out(order)
        out["place_status"] = place_status
        out["auto_served"] = auto_served   # bo'shatishda «berildi» deb yopilgan porsiyalar (odatda bo'sh)
        return 200, out
    return await idempotent(request, session, ctx, body, run)


# ---------- oldindan hisob (E48) ----------
@router.post("/orders/{order_id}/prebill", status_code=201, summary="Oldindan hisob (prebill) chop etish (E48)")
async def prebill(
    order_id: int, body: VersionIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Filialning PREBILL yo'nalishi (E68) va faol printer shart — yo'q bo'lsa 409 PRINT_ROUTING_MISSING.
    Buyurtma o'zgarmaydi; har so'rov yangi hujjat versiyasi (qayta chop)."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("prebill.request")

    async def run(op):
        order = await O.get_order(session, ctx, order_id)
        O.assert_order_visible(ctx, order)
        O.ensure_open(order)
        check_version(order, body.expected_version, "buyurtma")
        route = await PR.route_for(session, ctx.branch_id, PR.DOC_PREBILL)
        printer = await PR.active_printer(session, ctx.branch_id, route.printer_id) if (route and route.enabled) else None
        if printer is None:
            raise E.conflict("PRINT_ROUTING_MISSING", "PREBILL uchun chop yo'nalishi/printer sozlanmagan")
        n = (await session.execute(select(func.count(PR.KitchenPrintJob.id)).where(
            PR.KitchenPrintJob.document_type == PR.DOC_PREBILL, PR.KitchenPrintJob.source_id == order.id))).scalar() or 0
        place_name, _hall = await O.place_names(session, order.table_id)
        lines = [i for i in order.items if O.billable_qty(i) > 0]
        units, comps = await O.print_extras(session, lines)
        jobs = await PR.enqueue(session, ctx, branch_id=ctx.branch_id, document_type=PR.DOC_PREBILL, source_id=order.id,
                                document_version=int(n) + 1, order_id=order.id,
                                document=PR.bill_document(order, lines, place_name=place_name, paid=ZERO, debt=ZERO, title="Oldindan hisob",
                                                          units=units, components=comps))
        return 201, {"jobs": [PR.job_out(j) for j in jobs], "order_version": order.version}
    return await idempotent(request, session, ctx, body, run)


# ---------- yopilgan sotuvga chek (CR2) ----------
@router.post("/sales/{sale_id}/receipt-jobs", status_code=201, summary="Yopilgan sotuvga chek ishi (CR2)")
async def sale_receipt_job(
    sale_id: int, body: ReceiptJobIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """To'langan oshxona hisobi (sotuv) uchun SALE_RECEIPT job — saqlangan snapshot'dan (muzlagan summa, qatorlar, qarz;
    hech narsa qayta hisoblanmaydi). Shu sotuvga asl (nusxa emas) chek ishi bor bo'lsa — o'sha qaytadi (200, `created:
    false`), dublikat yaratilmaydi; yo'q bo'lsa yaratiladi (201). Filialning SALE_RECEIPT yo'nalishi/printeri yo'q — 409
    PRINT_ROUTING_MISSING; sotuv shu filialning oshxona hisobi emas — 404 SALE_NOT_FOUND. Buyurtma, moliya, bandlik,
    oshxona va kun holatiga tegilmaydi; pul olinmaydi, sotuv yaratilmaydi. Huquq `print.manage`."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("print.manage")

    async def run(op):
        order = (await session.execute(O.order_q().where(
            KitchenOrder.sale_id == sale_id, KitchenOrder.branch_id == ctx.require_branch(), KitchenOrder.deleted_at.is_(None),
            KitchenOrder.workflow_version == 2).order_by(KitchenOrder.id))).scalars().first()
        if order is None or order.financial_status != "PAID":
            raise E.not_found("Sotuv topilmadi", "SALE_NOT_FOUND")
        job = (await session.execute(select(PR.KitchenPrintJob).where(
            PR.KitchenPrintJob.branch_id == ctx.branch_id, PR.KitchenPrintJob.document_type == PR.DOC_RECEIPT,
            PR.KitchenPrintJob.source_id == sale_id, PR.KitchenPrintJob.copy_of.is_(None))
            .order_by(PR.KitchenPrintJob.id))).scalars().first()
        if job is not None:
            return 200, {**PR.job_out(job), "created": False}
        route = await PR.route_for(session, ctx.branch_id, PR.DOC_RECEIPT)
        printer = await PR.active_printer(session, ctx.branch_id, route.printer_id) if (route and route.enabled) else None
        if printer is None:
            raise E.conflict("PRINT_ROUTING_MISSING", "SALE_RECEIPT uchun chop yo'nalishi/printer sozlanmagan")
        lines = [i for i in order.items if i.settled_qty is not None and q3(i.settled_qty) > 0]
        units, comps = await O.print_extras(session, lines)
        place_name, _hall = await O.place_names(session, order.table_id)
        debt = q2(order.debt_amount or 0)
        jobs = await PR.enqueue(session, ctx, branch_id=ctx.branch_id, document_type=PR.DOC_RECEIPT, source_id=sale_id,
                                document_version=1, order_id=order.id,
                                document=PR.bill_document(order, lines, place_name=place_name, paid=q2(order.total_amount) - debt,
                                                          debt=debt, title="Chek", units=units, components=comps))
        emit(ctx, session, "print.job.changed", order_id=order.id,
             payload={"job_id": jobs[0].id, "status": jobs[0].status, "recovered": True, "reason": body.reason.strip()})
        return 201, {**PR.job_out(jobs[0]), "created": True}
    return await idempotent(request, session, ctx, body, run, resource=("kitchen_print_job", lambda p: p["id"]))
