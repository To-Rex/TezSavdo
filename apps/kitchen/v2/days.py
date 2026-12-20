"""Kunlik porsiya ledgeri (spec §5, §10.3) va taom oshxona sozlamalari.

FINITE taom uchun: available = received + adjustment + restocked − reserved − consumed − wasted − written_off.
send → RESERVE; handover → CONSUME; tayyorlanmagan bekor → RELEASE; tayyorlangan yo'q qilish → WASTE;
qaytarilgan mos mahsulot → RESTOCK; kun yopish → WRITE_OFF (available 0). Har harakat o'zgarmas yozuv.
ON_DEMAND — limit yo'q (available null), lekin harakat tarixi yuritiladi.

Bu ledger retail ombor/1C ledgeridan AJRALGAN: sotuv (`create_sale_idempotent`) omborni avvalgidek
bir marta yechadi; oshxona porsiyasi uchun ombor qayta yechilmaydi.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Iterable, Optional

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from apps.kitchen.models import KitchenOrderItem
from apps.kitchen.v2 import errors as E
from apps.kitchen.v2.models import KitchenDay, KitchenDayBalance, KitchenDayMovement, KitchenProductSetting, KitchenStation
from apps.kitchen.v2.transport import Ctx, bump, now_utc, q3

MOVEMENT_TYPES = ("RECEIPT", "ADJUSTMENT", "RESERVE", "RELEASE", "CONSUME", "RESTOCK", "WASTE", "WRITE_OFF",
                  "CARRY_OUT", "CARRY_IN")
ZERO = Decimal("0")


# ---------- sozlamalar ----------
async def settings_for(session: AsyncSession, branch_id: int, product_ids: Iterable[int]) -> dict[int, KitchenProductSetting]:
    ids = [p for p in set(product_ids) if p is not None]
    if not ids:
        return {}
    rows = (await session.execute(select(KitchenProductSetting).where(
        KitchenProductSetting.branch_id == branch_id, KitchenProductSetting.product_id.in_(ids)))).scalars().all()
    return {s.product_id: s for s in rows}


async def get_setting(session: AsyncSession, branch_id: int, product_id: int, *, lock: bool = False) -> Optional[KitchenProductSetting]:
    q = select(KitchenProductSetting).where(KitchenProductSetting.branch_id == branch_id, KitchenProductSetting.product_id == product_id)
    if lock:
        q = q.with_for_update()
    return (await session.execute(q)).scalar_one_or_none()


def check_step(quantity: Decimal, setting: Optional[KitchenProductSetting]) -> None:
    step = q3(setting.qty_step) if setting is not None and setting.qty_step else Decimal("0.001")
    if step <= 0:
        return
    if (q3(quantity) % step) != 0:
        raise E.bad("QTY_STEP_INVALID", f"Miqdor {q3(quantity)} taom qadamiga ({step}) karrali emas")


# ---------- bo'limlar ----------
async def get_station(session: AsyncSession, ctx: Ctx, station_id: int, *, lock: bool = False) -> KitchenStation:
    q = select(KitchenStation).where(KitchenStation.id == station_id, KitchenStation.branch_id == ctx.require_branch(),
                                     KitchenStation.deleted_at.is_(None))
    if lock:
        q = q.with_for_update()
    row = (await session.execute(q)).scalar_one_or_none()
    if row is None:
        raise E.not_found("Bo'lim topilmadi")
    return row


def station_scope_ok(ctx: Ctx, station_id: Optional[int]) -> bool:
    """COOK faqat biriktirilgan bo'limlar (va bo'limsiz ticketlar); boshqa rollar — filial bo'yicha."""
    if ctx.role.value != "COOK":
        return True
    return station_id is None or station_id in ctx.station_ids


# ---------- kun ----------
async def get_open_day(session: AsyncSession, branch_id: int, *, lock: bool = False) -> Optional[KitchenDay]:
    q = select(KitchenDay).where(KitchenDay.branch_id == branch_id, KitchenDay.status == "OPEN", KitchenDay.deleted_at.is_(None))
    if lock:
        q = q.with_for_update()
    return (await session.execute(q)).scalar_one_or_none()


async def get_day(session: AsyncSession, ctx: Ctx, day_id: int, *, lock: bool = False) -> KitchenDay:
    q = select(KitchenDay).where(KitchenDay.id == day_id, KitchenDay.branch_id == ctx.require_branch(), KitchenDay.deleted_at.is_(None))
    if lock:
        q = q.with_for_update()
    row = (await session.execute(q)).scalar_one_or_none()
    if row is None:
        raise E.not_found("Oshxona kuni topilmadi")
    return row


def day_out(d: KitchenDay) -> dict:
    return {"id": d.id, "branch_id": d.branch_id, "business_date": d.business_date.isoformat(), "timezone": d.timezone,
            "status": d.status, "carry_forward_enabled": d.carry_forward_enabled, "version": d.version,
            "reopen_count": len(d.reopen_log or [])}


# ---------- balans ----------
async def balance(session: AsyncSession, day: KitchenDay, product_id: int, station_id: Optional[int], *,
                  create: bool = True) -> Optional[KitchenDayBalance]:
    """Kun × taom balansi — FOR UPDATE qulf bilan (yo'q bo'lsa yaratiladi: ON CONFLICT DO NOTHING)."""
    if create:
        await session.execute(pg_insert(KitchenDayBalance).values(
            day_id=day.id, product_id=product_id, station_id=station_id, version=0,
        ).on_conflict_do_nothing(index_elements=["day_id", "product_id"]))
    q = select(KitchenDayBalance).where(KitchenDayBalance.day_id == day.id, KitchenDayBalance.product_id == product_id).with_for_update()
    bal = (await session.execute(q)).scalar_one_or_none()
    if bal is not None and station_id is not None and bal.station_id is None:
        bal.station_id = station_id
    return bal


def availability_out(bal: KitchenDayBalance, setting: Optional[KitchenProductSetting]) -> dict:
    mode = setting.availability_mode if setting is not None else "ON_DEMAND"
    return {
        "product_id": bal.product_id, "station_id": bal.station_id, "day_id": bal.day_id,
        "qty_step": str(q3(setting.qty_step if setting is not None else Decimal("1"))),
        "availability_mode": mode,
        "received": str(q3(bal.received)), "adjustment": str(q3(bal.adjustment)), "restocked": str(q3(bal.restocked)),
        "reserved": str(q3(bal.reserved)), "consumed": str(q3(bal.consumed)), "wasted": str(q3(bal.wasted)),
        "written_off": str(q3(bal.written_off)),
        "carried_in": str(q3(bal.carried_in or 0)), "carried_out": str(q3(bal.carried_out or 0)),
        "available": str(q3(bal.available)) if mode == "FINITE" else None,
        "version": bal.version,
    }


def movement_out(m: KitchenDayMovement) -> dict:
    from apps.kitchen.v2.transport import iso
    return {"id": m.id, "day_id": m.day_id, "product_id": m.product_id, "station_id": m.station_id, "type": m.type,
            "quantity": str(q3(m.quantity)), "reason": m.reason, "actor_id": m.actor_id, "order_id": m.order_id,
            "item_id": m.item_id, "at": iso(m.at), "operation_id": m.operation_id}


async def move(session: AsyncSession, ctx: Ctx, day: KitchenDay, product_id: int, station_id: Optional[int], type_: str,
               quantity: Decimal, *, reason: Optional[str] = None, order_id: Optional[int] = None, item_id: Optional[int] = None,
               operation_id: Optional[str] = None, finite: bool = True) -> tuple[KitchenDayMovement, KitchenDayBalance]:
    """Ledger harakati: balans bucketini yangilaydi (versiya +1) va o'zgarmas yozuv qo'shadi.
    FINITE da RESERVE/ADJUSTMENT available'ni manfiyga tushirsa 409 INSUFFICIENT_AVAILABLE."""
    if day.status != "OPEN":
        raise E.conflict("KITCHEN_DAY_CLOSED", "Oshxona kuni yopilgan — yangi kun oching")
    if type_ not in MOVEMENT_TYPES:
        raise E.bad("MOVEMENT_TYPE_INVALID", f"Noma'lum harakat turi: {type_}")
    q = q3(quantity)
    bal = await balance(session, day, product_id, station_id)
    if type_ == "RECEIPT":
        bal.received += q
    elif type_ == "ADJUSTMENT":
        if finite and bal.available + q < ZERO:
            raise E.conflict("INSUFFICIENT_AVAILABLE", "Tuzatish mavjud miqdorni manfiyga tushiradi",
                             {"available": str(q3(bal.available)), "delta": str(q)})
        bal.adjustment += q
    elif type_ == "RESERVE":
        if finite and bal.available < q:
            raise E.conflict("INSUFFICIENT_AVAILABLE", "Porsiya yetarli emas",
                             {"product_id": product_id, "available": str(q3(bal.available)), "requested": str(q)})
        bal.reserved += q
    elif type_ == "RELEASE":
        bal.reserved = max(ZERO, bal.reserved - q)
    elif type_ == "CONSUME":
        bal.reserved = max(ZERO, bal.reserved - q)
        bal.consumed += q
    elif type_ == "WASTE":
        bal.reserved = max(ZERO, bal.reserved - q)
        bal.wasted += q
    elif type_ == "RESTOCK":
        bal.restocked += q
    elif type_ == "WRITE_OFF":
        bal.written_off += q
    elif type_ == "CARRY_OUT":
        bal.carried_out = (bal.carried_out or ZERO) + q
    elif type_ == "CARRY_IN":
        bal.carried_in = (bal.carried_in or ZERO) + q
    bump(bal)
    m = KitchenDayMovement(day_id=day.id, product_id=product_id, station_id=station_id, type=type_, quantity=q,
                           reason=reason, actor_id=ctx.user_id, order_id=order_id, item_id=item_id,
                           operation_id=operation_id, at=now_utc())
    session.add(m)
    await session.flush()
    return m, bal


async def unfinished_items(session: AsyncSession, day_id: int) -> list[KitchenOrderItem]:
    rows = (await session.execute(select(KitchenOrderItem).where(
        KitchenOrderItem.day_id == day_id,
        (KitchenOrderItem.waiting_qty + KitchenOrderItem.preparing_qty + KitchenOrderItem.ready_qty) > 0,
    ).order_by(KitchenOrderItem.id))).scalars().all()
    return list(rows)


async def close_preview(session: AsyncSession, ctx: Ctx, day: KitchenDay) -> dict:
    blockers = []
    for it in await unfinished_items(session, day.id):
        blockers.append({"code": "UNFINISHED_KITCHEN_ITEMS", "order_id": it.order_id, "item_id": it.id,
                         "quantity": str(q3(it.waiting_qty + it.preparing_qty + it.ready_qty))})
    bals = (await session.execute(select(KitchenDayBalance).where(KitchenDayBalance.day_id == day.id).order_by(KitchenDayBalance.product_id))).scalars().all()
    settings = await settings_for(session, day.branch_id, [b.product_id for b in bals])
    leftover = []
    for b in bals:
        mode = settings[b.product_id].availability_mode if b.product_id in settings else "ON_DEMAND"
        if b.reserved > 0:
            blockers.append({"code": "RESERVED_REMAINING", "product_id": b.product_id, "quantity": str(q3(b.reserved))})
        if mode == "FINITE" and b.available > 0:
            leftover.append({"product_id": b.product_id, "quantity": str(q3(b.available))})
    # Carry-forward yoqilgan kun: qoldiq hisobdan chiqmaydi — keyingi kunga o'tadi (CARRY_OUT → CARRY_IN)
    carry = bool(day.carry_forward_enabled)
    return {"day_id": day.id, "version": day.version, "can_close": not blockers, "blockers": blockers,
            "write_off": [] if carry else leftover, "carry_forward": leftover if carry else [],
            "carry_forward_enabled": carry}


async def carry_in(session: AsyncSession, ctx: Ctx, new_day: KitchenDay, *, operation_id: Optional[str] = None) -> list[dict]:
    """Yangi kun ochilganda: oldingi yopilgan kunning keyingi kunga o'tkazilgan (CARRY_OUT) qoldig'i CARRY_IN bo'ladi.
    Oldingi kun `carried_to_day_id` bilan belgilanadi — takroriy ochishda dublikat bo'lmaydi (bitta tranzaksiya)."""
    prev = (await session.execute(select(KitchenDay).where(
        KitchenDay.branch_id == new_day.branch_id, KitchenDay.status == "CLOSED", KitchenDay.deleted_at.is_(None),
        KitchenDay.id != new_day.id, KitchenDay.carried_to_day_id.is_(None),
    ).order_by(KitchenDay.business_date.desc(), KitchenDay.id.desc()).limit(1).with_for_update())).scalar_one_or_none()
    if prev is None:
        return []
    bals = (await session.execute(select(KitchenDayBalance).where(
        KitchenDayBalance.day_id == prev.id, KitchenDayBalance.carried_out > 0).order_by(KitchenDayBalance.product_id))).scalars().all()
    if not bals:
        return []
    out = []
    for b in bals:
        await move(session, ctx, new_day, b.product_id, b.station_id, "CARRY_IN", q3(b.carried_out),
                   reason=f"Oldingi kun qoldig'i ({prev.business_date.isoformat()})", operation_id=operation_id)
        out.append({"product_id": b.product_id, "quantity": str(q3(b.carried_out)), "from_day_id": prev.id})
    prev.carried_to_day_id = new_day.id
    return out
