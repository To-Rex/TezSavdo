"""Kitchen v2 — oshxona bo'limlari (E18–E22) va taomning kitchen sozlamalari (E23–E24).
Mavjud `/api/v1/stations` — kassa (POS) nuqtasi; bu bo'limlar alohida resurs (`kitchen_stations`)."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.kitchen.v2 import days as D
from apps.kitchen.v2 import errors as E
from apps.kitchen.v2.models import (
    KitchenDayBalance, KitchenProductSetting, KitchenStation, KitchenStationMember, KitchenTicket,
)
from apps.kitchen.v2.schemas import (
    MemberOut, MembersOut, MembersPage, MembersPut, Page, ProductSettingOut, ProductSettingPut, StationIn, StationOut, StationPatch,
)
from apps.kitchen.v2.transport import (
    Ctx, bump, check_version, decode_cursor, emit, idem_header_dep, idempotent, page, q3, resolve_ctx,
)
from apps.product.models import Product
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from config.database import get_async_session

router = APIRouter(dependencies=[Depends(idem_header_dep)])


def station_out(s: KitchenStation) -> StationOut:
    return StationOut(id=s.id, branch_id=s.branch_id, name=s.name, is_active=s.is_active, version=s.version,
                      members_version=s.members_version)


@router.get("/stations", response_model=Page, summary="Oshxona bo'limlari (E18)")
async def list_stations(
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None), cursor: Optional[str] = Query(None), limit: int = Query(50, ge=1, le=100),
):
    """COOK faqat biriktirilgan bo'limlarini ko'radi."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("stations.read")
    q = select(KitchenStation).where(KitchenStation.branch_id == ctx.branch_id, KitchenStation.deleted_at.is_(None))
    if ctx.role.value == "COOK":
        q = q.where(KitchenStation.id.in_(ctx.station_ids or [-1]))
    after = decode_cursor(cursor)
    if after is not None:
        q = q.where(KitchenStation.id > after)
    rows, nxt = page((await session.execute(q.order_by(KitchenStation.id).limit(limit + 1))).scalars().all(), limit)
    return Page(items=[station_out(s).model_dump() for s in rows], next_cursor=nxt)


@router.post("/stations", status_code=201, response_model=StationOut, summary="Bo'lim yaratish (E19)")
async def create_station(
    body: StationIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
):
    ctx = await resolve_ctx(session, user, body.branch_id)
    ctx.require("stations.manage")

    async def run(op):
        dup = (await session.execute(select(KitchenStation.id).where(
            KitchenStation.branch_id == ctx.branch_id, KitchenStation.deleted_at.is_(None),
            KitchenStation.name.ilike(body.name.strip())))).scalar_one_or_none()
        if dup is not None:
            raise E.conflict("STATION_NAME_TAKEN", f"«{body.name.strip()}» bo'limi bu filialda bor")
        s = KitchenStation(branch_id=ctx.branch_id, name=body.name.strip(), is_active=True, version=1, members_version=1)
        session.add(s)
        await session.flush()
        emit(ctx, session, "layout.changed", payload={"station_id": s.id})
        return 201, station_out(s)
    return await idempotent(request, session, ctx, body, run, resource=("station", lambda p: p.id))


@router.patch("/stations/{station_id}", response_model=StationOut, summary="Bo'lim tahriri (E20)")
async def patch_station(
    station_id: int, body: StationPatch, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("stations.manage")

    async def run(op):
        s = await D.get_station(session, ctx, station_id, lock=True)
        check_version(s, body.expected_version, "bo'lim")
        if body.is_active is False and s.is_active:
            active_tickets = (await session.execute(select(func.count(KitchenTicket.id)).where(
                KitchenTicket.station_id == s.id, KitchenTicket.status == "PENDING"))).scalar()
            routed = (await session.execute(select(func.count(KitchenProductSetting.id)).where(
                KitchenProductSetting.station_id == s.id))).scalar()
            if int(active_tickets or 0) or int(routed or 0):
                raise E.conflict("STATION_IN_USE", "Bo'limda faol ticket yoki taom yo'nalishi bor",
                                 {"active_tickets": int(active_tickets or 0), "routed_products": int(routed or 0)})
        if body.name is not None:
            s.name = body.name.strip()
        if body.is_active is not None:
            s.is_active = body.is_active
        bump(s)
        emit(ctx, session, "layout.changed", payload={"station_id": s.id})
        return 200, station_out(s)
    return await idempotent(request, session, ctx, body, run)


async def _display_name(u: User) -> str:
    full = " ".join(p for p in (u.first_name, u.last_name) if p).strip()
    return full or u.username


@router.get("/stations/{station_id}/members", response_model=MembersPage, summary="Bo'lim a'zolari (E21)")
async def list_members(
    station_id: int,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """`members_version` — `PUT …/members` uchun `expected_version` (bo'limning `version`i emas)."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("stations.members")
    s = await D.get_station(session, ctx, station_id)
    rows = (await session.execute(select(User).join(KitchenStationMember, KitchenStationMember.user_id == User.id)
                                  .where(KitchenStationMember.station_id == s.id).order_by(User.id))).scalars().all()
    return MembersPage(station_id=s.id, members_version=s.members_version,
                       items=[MemberOut(user_id=u.id, display_name=await _display_name(u), role=str(getattr(u.user_type, "value", u.user_type))).model_dump() for u in rows],
                       next_cursor=None)


@router.put("/stations/{station_id}/members", response_model=MembersOut, summary="Oshpazlarni biriktirish (E22)")
async def put_members(
    station_id: int, body: MembersPut, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """To'liq almashtirish. Faqat shu filialdagi faol COOK; foydalanuvchi yaratilmaydi, roli o'zgarmaydi.
    Faol claim egasini olib tashlash — 409 ACTIVE_CLAIM_EXISTS (avval reassign)."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("stations.members")

    async def run(op):
        s = await D.get_station(session, ctx, station_id, lock=True)
        if int(body.expected_version) != int(s.members_version):
            raise E.conflict("VERSION_CONFLICT", "A'zolar ro'yxati yangilangan. Qayta yuklang.", {"current_version": s.members_version})
        wanted = sorted(set(body.user_ids))
        if wanted:
            cooks = (await session.execute(select(User.id).where(
                User.id.in_(wanted), User.branch_id == ctx.branch_id, User.user_type == UserType.COOK,
                User.deleted_at.is_(None)))).scalars().all()
            bad_ids = sorted(set(wanted) - set(cooks))
            if bad_ids:
                raise E.bad("MEMBER_INVALID", "Faqat shu filialdagi faol oshpazlar (COOK) biriktiriladi", {"user_ids": bad_ids})
        current = set((await session.execute(select(KitchenStationMember.user_id).where(KitchenStationMember.station_id == s.id))).scalars().all())
        removed = current - set(wanted)
        if removed:
            claimed = (await session.execute(select(KitchenTicket.claimed_by).where(
                KitchenTicket.station_id == s.id, KitchenTicket.status == "PENDING",
                KitchenTicket.claimed_by.in_(removed)))).scalars().all()
            if claimed:
                raise E.conflict("ACTIVE_CLAIM_EXISTS", "Olib tashlanayotgan oshpazda faol claim bor — avval qayta biriktiring",
                                 {"user_ids": sorted(set(claimed))})
        for m in (await session.execute(select(KitchenStationMember).where(KitchenStationMember.station_id == s.id))).scalars().all():
            if m.user_id not in wanted:
                await session.delete(m)
        for uid in wanted:
            if uid not in current:
                session.add(KitchenStationMember(station_id=s.id, user_id=uid))
        s.members_version += 1
        await session.flush()
        emit(ctx, session, "layout.changed", payload={"station_id": s.id, "members": wanted})
        return 200, MembersOut(station_id=s.id, user_ids=wanted, version=s.members_version)
    return await idempotent(request, session, ctx, body, run)


def setting_out(s: KitchenProductSetting) -> ProductSettingOut:
    return ProductSettingOut(product_id=s.product_id, branch_id=s.branch_id, station_id=s.station_id, qty_step=s.qty_step,
                             availability_mode=s.availability_mode, returnable_to_stock=s.returnable_to_stock, version=s.version)


@router.get("/product-settings", response_model=Page, summary="Taomning kitchen sozlamalari (E23)")
async def list_product_settings(
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None), product_id: Optional[int] = Query(None), station_id: Optional[int] = Query(None),
    cursor: Optional[str] = Query(None), limit: int = Query(50, ge=1, le=100),
):
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("catalog.read")
    q = select(KitchenProductSetting).where(KitchenProductSetting.branch_id == ctx.branch_id)
    if product_id is not None:
        q = q.where(KitchenProductSetting.product_id == product_id)
    if station_id is not None:
        q = q.where(KitchenProductSetting.station_id == station_id)
    after = decode_cursor(cursor)
    if after is not None:
        q = q.where(KitchenProductSetting.id > after)
    rows, nxt = page((await session.execute(q.order_by(KitchenProductSetting.id).limit(limit + 1))).scalars().all(), limit)
    return Page(items=[setting_out(s).model_dump() for s in rows], next_cursor=nxt)


@router.put("/products/{product_id}/kitchen-settings", response_model=ProductSettingOut, summary="Taomni bo'limga yo'naltirish (E24)")
async def put_product_settings(
    product_id: int, body: ProductSettingPut, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
):
    """Birinchi sozlama `expected_version=0`. Mavjud ticketlarning routing snapshot'i o'zgarmaydi; `qty_step`
    o'zgarishi joriy kunda rezerv bo'lgan taom uchun 409 QTY_STEP_IN_USE. Faol tarkibli taom (CR10) FINITE qilinmaydi —
    400 COMPOSITE_MAIN_FINITE (porsiyasi tarkiblardan kamayadi)."""
    ctx = await resolve_ctx(session, user, body.branch_id)
    ctx.require("products.kitchen_settings")

    async def run(op):
        product = (await session.execute(select(Product).where(Product.id == product_id, Product.deleted_at.is_(None)))).scalar_one_or_none()
        if product is None:
            raise E.not_found("Taom topilmadi")
        if body.station_id is not None:
            st = await D.get_station(session, ctx, body.station_id)
            if not st.is_active:
                raise E.conflict("STATION_INACTIVE", "Bo'lim nofaol")
        if body.availability_mode == "FINITE":
            from apps.kitchen.v2 import composition as C
            if await C.is_composite_main(session, ctx.require_branch(), product_id):
                raise E.bad(C.MAIN_FINITE_CODE, C.MAIN_FINITE_MSG, {"product_id": product_id})
        s = await D.get_setting(session, ctx.branch_id, product_id, lock=True)
        if s is None:
            if int(body.expected_version) != 0:
                raise E.conflict("VERSION_CONFLICT", "Sozlama hali yo'q — expected_version 0 bo'lishi kerak", {"current_version": 0})
            s = KitchenProductSetting(branch_id=ctx.branch_id, product_id=product_id, version=0)
            session.add(s)
        else:
            check_version(s, body.expected_version, "sozlama")
            if q3(s.qty_step) != q3(body.qty_step):
                day = await D.get_open_day(session, ctx.branch_id)
                if day is not None:
                    reserved = (await session.execute(select(KitchenDayBalance.reserved).where(
                        KitchenDayBalance.day_id == day.id, KitchenDayBalance.product_id == product_id))).scalar_one_or_none()
                    if reserved and reserved > 0:
                        raise E.conflict("QTY_STEP_IN_USE", "Joriy kunda bu taomdan rezerv bor — qadamni kun yopilgach o'zgartiring",
                                         {"reserved": str(q3(reserved))})
        s.station_id = body.station_id
        s.qty_step = q3(body.qty_step)
        s.availability_mode = body.availability_mode
        s.returnable_to_stock = body.returnable_to_stock
        bump(s)
        await session.flush()
        emit(ctx, session, "availability.changed", station_id=s.station_id, payload={"product_id": product_id})
        return 200, setting_out(s)
    return await idempotent(request, session, ctx, body, run)
