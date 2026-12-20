"""Kitchen v2 — oshxona kuni va kunlik porsiya ledgeri (E25–E32)."""
from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.kitchen.v2 import days as D
from apps.kitchen.v2 import errors as E
from apps.kitchen.v2.models import KitchenDay, KitchenDayBalance, KitchenDayMovement
from apps.kitchen.v2.schemas import AdjustmentIn, DayCloseIn, DayOpenIn, DayReopenIn, Page, ReceiptIn
from apps.kitchen.v2.transport import (
    TZ_NAME, Ctx, bump, check_version, decode_cursor, emit, idem_header_dep, idempotent, iso, now_utc, page, q3,
    resolve_ctx, today_local,
)
from apps.user.di import get_current_user_by_token
from apps.user.models import User
from config.database import get_async_session

router = APIRouter(dependencies=[Depends(idem_header_dep)])


@router.get("/days", response_model=Page, summary="Oshxona kunlari tarixi")
async def list_days(
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None), status: Optional[Literal["OPEN", "CLOSED"]] = Query(None),
    cursor: Optional[str] = Query(None), limit: int = Query(30, ge=1, le=100),
):
    """Newest first, branch-scoped history. Listing does not relax the existing reopen guards."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("days.read")
    q = select(KitchenDay).where(KitchenDay.branch_id == ctx.require_branch())
    if status is not None:
        q = q.where(KitchenDay.status == status)
    after = decode_cursor(cursor)
    if after is not None:
        q = q.where(KitchenDay.id < after)
    rows, nxt = page((await session.execute(q.order_by(KitchenDay.id.desc()).limit(limit + 1))).scalars().all(), limit)
    return Page(items=[D.day_out(d) for d in rows], next_cursor=nxt)


@router.get("/days/current", summary="Joriy oshxona kuni (E25)")
async def current_day(
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Ochilmagan bo'lsa `day: null`. Yarim tunda avtomatik yopilmaydi."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("days.read")
    day = await D.get_open_day(session, ctx.branch_id)
    return {"day": D.day_out(day) if day else None}


@router.post("/days", status_code=201, summary="Oshxona kunini ochish (E26)")
async def open_day(
    body: DayOpenIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
):
    """Filialda bitta OPEN kun. Kelajak sanaga ochish rad. Carry-forward (filial sozlamasi, standart o'chiq) kun ochilganda
    muzlaydi; oldingi kun qoldig'ini keyingi kunga o'tkazgan bo'lsa — shu ochishda CARRY_IN (`carried_in` javobda), bir marta."""
    ctx = await resolve_ctx(session, user, body.branch_id)
    ctx.require("days.manage")

    async def run(op):
        from sqlalchemy.exc import IntegrityError

        if body.business_date > today_local():
            raise E.bad("BUSINESS_DATE_FUTURE", "Kelajak sanaga oshxona kuni ochilmaydi")
        if await D.get_open_day(session, ctx.branch_id) is not None:
            raise E.conflict("KITCHEN_DAY_ALREADY_OPEN", "Filialda ochiq kun bor — avval uni yoping")
        from apps.kitchen.v2 import pricing as PRC

        settings = await PRC.get_settings(session, ctx.branch_id)
        day = KitchenDay(branch_id=ctx.branch_id, business_date=body.business_date, timezone=TZ_NAME, status="OPEN",
                         carry_forward_enabled=bool(settings and settings.carry_forward_enabled), opened_by=user.id, version=1)
        try:
            async with session.begin_nested():
                session.add(day)
                await session.flush()
        except IntegrityError:
            raise E.conflict("KITCHEN_DAY_EXISTS", "Bu sana uchun kun allaqachon bor yoki ochiq kun mavjud")
        carried = await D.carry_in(session, ctx, day, operation_id=op)
        emit(ctx, session, "availability.changed", payload={"day_id": day.id, "opened": True})
        out = D.day_out(day)
        out["carried_in"] = carried
        return 201, out
    return await idempotent(request, session, ctx, body, run, resource=("kitchen_day", lambda p: p["id"]))


def _cook_scope(ctx: Ctx, station_id: Optional[int]) -> None:
    if not D.station_scope_ok(ctx, station_id):
        raise E.forbidden("STATION_SCOPE", "Bu bo'lim sizga biriktirilmagan")


@router.get("/days/{day_id}/availability", response_model=Page, summary="Kunlik miqdorlar (E27)")
async def availability(
    day_id: int,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None), station_id: Optional[int] = Query(None), product_id: Optional[int] = Query(None),
    cursor: Optional[str] = Query(None), limit: int = Query(50, ge=1, le=100),
):
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("days.read")
    day = await D.get_day(session, ctx, day_id)
    q = select(KitchenDayBalance).where(KitchenDayBalance.day_id == day.id)
    if station_id is not None:
        q = q.where(KitchenDayBalance.station_id == station_id)
    if product_id is not None:
        q = q.where(KitchenDayBalance.product_id == product_id)
    if ctx.role.value == "COOK":
        q = q.where(KitchenDayBalance.station_id.is_(None) | KitchenDayBalance.station_id.in_(ctx.station_ids or [-1]))
    after = decode_cursor(cursor)
    if after is not None:
        q = q.where(KitchenDayBalance.id > after)
    rows, nxt = page((await session.execute(q.order_by(KitchenDayBalance.id).limit(limit + 1))).scalars().all(), limit)
    settings = await D.settings_for(session, ctx.branch_id, [b.product_id for b in rows])
    return Page(items=[D.availability_out(b, settings.get(b.product_id)) for b in rows], next_cursor=nxt)


async def _ledger_write(session: AsyncSession, ctx: Ctx, day_id: int, product_id: int, station_id: Optional[int],
                        type_: str, quantity, reason: str, expected_version: int, operation_id: str) -> dict:
    day = await D.get_day(session, ctx, day_id, lock=True)
    if day.status != "OPEN":
        raise E.conflict("KITCHEN_DAY_CLOSED", "Oshxona kuni yopilgan")
    setting = await D.get_setting(session, ctx.branch_id, product_id)
    st = station_id if station_id is not None else (setting.station_id if setting else None)
    _cook_scope(ctx, st)
    if setting is not None and setting.station_id is not None and st != setting.station_id:
        raise E.bad("STATION_MISMATCH", "Taom boshqa bo'limga yo'naltirilgan", {"station_id": setting.station_id})
    D.check_step(abs(q3(quantity)), setting)
    bal = await D.balance(session, day, product_id, st)
    if int(expected_version) != int(bal.version):
        raise E.conflict("VERSION_CONFLICT", "Kun balansi yangilangan. Qayta yuklang.", {"current_version": bal.version})
    finite = (setting.availability_mode if setting else "ON_DEMAND") == "FINITE"
    m, bal = await D.move(session, ctx, day, product_id, st, type_, q3(quantity), reason=reason, operation_id=operation_id, finite=finite)
    emit(ctx, session, "availability.changed", station_id=st, payload={"day_id": day.id, "product_id": product_id})
    return {"movement": D.movement_out(m), "availability": D.availability_out(bal, setting)}


@router.post("/days/{day_id}/receipts", status_code=201, summary="Porsiya kirimi (E28)")
async def receipt(
    day_id: int, body: ReceiptIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("days.receipts")

    async def run(op):
        return 201, await _ledger_write(session, ctx, day_id, body.product_id, body.station_id, "RECEIPT", body.quantity,
                                        body.reason.strip(), body.expected_version, op)
    return await idempotent(request, session, ctx, body, run)


@router.post("/days/{day_id}/adjustments", status_code=201, summary="Porsiya tuzatish (E29)")
async def adjustment(
    day_id: int, body: AdjustmentIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("days.receipts")

    async def run(op):
        return 201, await _ledger_write(session, ctx, day_id, body.product_id, body.station_id, "ADJUSTMENT", body.delta,
                                        body.reason.strip(), body.expected_version, op)
    return await idempotent(request, session, ctx, body, run)


@router.get("/days/{day_id}/movements", response_model=Page, summary="O'zgarmas movement tarixi (E30)")
async def movements(
    day_id: int,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None), product_id: Optional[int] = Query(None), station_id: Optional[int] = Query(None),
    cursor: Optional[str] = Query(None), limit: int = Query(50, ge=1, le=100),
):
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("days.view_movements")
    day = await D.get_day(session, ctx, day_id)
    q = select(KitchenDayMovement).where(KitchenDayMovement.day_id == day.id)
    if product_id is not None:
        q = q.where(KitchenDayMovement.product_id == product_id)
    if station_id is not None:
        q = q.where(KitchenDayMovement.station_id == station_id)
    if ctx.role.value == "COOK":
        q = q.where(KitchenDayMovement.station_id.is_(None) | KitchenDayMovement.station_id.in_(ctx.station_ids or [-1]))
    after = decode_cursor(cursor)
    if after is not None:
        q = q.where(KitchenDayMovement.id > after)
    rows, nxt = page((await session.execute(q.order_by(KitchenDayMovement.id).limit(limit + 1))).scalars().all(), limit)
    return Page(items=[D.movement_out(m) for m in rows], next_cursor=nxt)


@router.get("/days/{day_id}/close-preview", summary="Kun yopishni oldindan tekshirish (E31)")
async def close_preview(
    day_id: int,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("days.manage")
    day = await D.get_day(session, ctx, day_id)
    return await D.close_preview(session, ctx, day)


@router.post("/days/{day_id}/close", summary="Oshxona kunini yakunlash (E32)")
async def close_day(
    day_id: int, body: DayCloseIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Tugallanmagan ticket yoki rezerv bo'lsa 409 DAY_CLOSE_BLOCKED (blockers bilan). Qolgan mavjud porsiya
    WRITE_OFF bilan 0 ga tushadi (`confirm_write_off` shart). Carry-forward yoqilgan kunda qoldiq hisobdan chiqmaydi —
    CARRY_OUT bilan keyingi kunga o'tadi (tasdiq shart emas), keyingi kun ochilganda CARRY_IN. Yopilgan kun o'zgarmas;
    replay yana write-off/carry qilmaydi."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("days.manage")

    async def run(op):
        day = await D.get_day(session, ctx, day_id, lock=True)
        if day.status != "OPEN":
            raise E.conflict("DAY_ALREADY_CLOSED", "Kun allaqachon yopilgan")
        check_version(day, body.expected_version, "kun")
        preview = await D.close_preview(session, ctx, day)
        if preview["blockers"]:
            raise E.conflict("DAY_CLOSE_BLOCKED", "Kun yopilmaydi — tugallanmagan taomlar yoki rezerv bor", {"blockers": preview["blockers"]})
        if preview["write_off"] and not body.confirm_write_off:
            raise E.conflict("WRITE_OFF_CONFIRMATION_REQUIRED", "Qolgan porsiya hisobdan chiqariladi — confirm_write_off=true yuboring",
                             {"write_off": preview["write_off"]})
        settings = await D.settings_for(session, ctx.branch_id, [w["product_id"] for w in preview["write_off"] + preview["carry_forward"]])
        for w in preview["write_off"]:
            st = settings[w["product_id"]].station_id if w["product_id"] in settings else None
            await D.move(session, ctx, day, w["product_id"], st, "WRITE_OFF", q3(w["quantity"]), reason=body.reason.strip(), operation_id=op)
        for w in preview["carry_forward"]:
            st = settings[w["product_id"]].station_id if w["product_id"] in settings else None
            await D.move(session, ctx, day, w["product_id"], st, "CARRY_OUT", q3(w["quantity"]),
                         reason=f"Keyingi kunga o'tkazildi: {body.reason.strip()}", operation_id=op)
        day.status = "CLOSED"
        day.closed_at = now_utc()
        day.closed_by = user.id
        day.close_reason = body.reason.strip()
        bump(day)
        emit(ctx, session, "kitchen.day.closed", payload={"day_id": day.id})
        return 200, {"id": day.id, "status": day.status, "closed_at": iso(day.closed_at),
                     "carry_forward_enabled": day.carry_forward_enabled, "write_off": preview["write_off"],
                     "carry_forward": preview["carry_forward"], "version": day.version}
    return await idempotent(request, session, ctx, body, run)


@router.post("/days/{day_id}/reopen", summary="Xato yopilgan kunni o'sha sanada qayta ochish (CR6)")
async def reopen_day(
    day_id: int, body: DayReopenIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Faqat filialning BUGUNGI sanasidagi yopilgan kun (`business_date == bugun`), filialda boshqa ochiq kun yo'q.
    Status OPEN, `closed_*` tozalanadi, versiya +1; yopilish izi (kim, qachon, sabab) va qayta ochish (kim, qachon,
    sabab) `reopen_log` ga yoziladi. Balans, movement, WRITE_OFF / CARRY_OUT, sotuv va hisobotlarga TEGILMAYDI —
    hisobdan chiqqan porsiya chiqqanicha qoladi (keyingi kunga o'tkazilgani keyingi kunga o'tadi), kun shu balanslardan
    davom etadi. Xatolar: 404 DAY_NOT_FOUND; 409 DAY_ALREADY_OPEN (kun ochiq yoki filialda boshqa ochiq kun);
    409 DAY_REOPEN_NOT_TODAY; 409 DAY_CARRIED_FORWARD (qoldig'i boshqa kunga o'tib bo'lgan); 409 VERSION_CONFLICT."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("days.manage")

    async def run(op):
        from sqlalchemy.exc import IntegrityError

        day = (await session.execute(select(KitchenDay).where(
            KitchenDay.id == day_id, KitchenDay.branch_id == ctx.require_branch(), KitchenDay.deleted_at.is_(None))
            .with_for_update())).scalar_one_or_none()
        if day is None:
            raise E.not_found("Oshxona kuni topilmadi", "DAY_NOT_FOUND")
        if day.status == "OPEN":
            raise E.conflict("DAY_ALREADY_OPEN", "Kun ochiq")
        if day.business_date != today_local():
            raise E.conflict("DAY_REOPEN_NOT_TODAY", "Faqat bugungi sanadagi kun qayta ochiladi",
                             {"business_date": day.business_date.isoformat(), "today": today_local().isoformat()})
        if day.carried_to_day_id is not None:
            raise E.conflict("DAY_CARRIED_FORWARD", "Kun qoldig'i boshqa kunga o'tkazilgan — qayta ochilmaydi",
                             {"carried_to_day_id": day.carried_to_day_id})
        other = await D.get_open_day(session, ctx.branch_id)
        if other is not None:
            raise E.conflict("DAY_ALREADY_OPEN", "Filialda ochiq kun bor — avval uni yoping", {"open_day_id": other.id})
        check_version(day, body.expected_version, "kun")
        reason = body.reason.strip()
        entry = {"reopened_at": iso(now_utc()), "reopened_by": user.id, "reason": reason, "operation_id": op,
                 "closed_at": iso(day.closed_at), "closed_by": day.closed_by, "close_reason": day.close_reason}
        day.reopen_log = [*(day.reopen_log or []), entry]
        day.status = "OPEN"
        day.closed_at = None
        day.closed_by = None
        day.close_reason = None
        bump(day)
        try:
            async with session.begin_nested():
                await session.flush()
        except IntegrityError:                       # parallel ochilgan kun (filialda bitta OPEN — unikal indeks)
            raise E.conflict("DAY_ALREADY_OPEN", "Filialda ochiq kun bor — avval uni yoping")
        emit(ctx, session, "kitchen.day.reopened", payload={"day_id": day.id, "reason": reason})
        emit(ctx, session, "availability.changed", payload={"day_id": day.id, "reopened": True})
        return 200, D.day_out(day)
    return await idempotent(request, session, ctx, body, run)
