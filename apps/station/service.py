"""Sotuv nuqtalari hisoboti: har nuqta bo'yicha cheklar, miqdor, tushum, qaytarishlar,
to'lov turlari va kassirlar kesimi. Nuqtasiz (eski) sotuvlar alohida «Belgilanmagan» qatorda."""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.analytics.service import _d, _q2, _q3, _sales_filter, ts_col
from apps.product.models import Product
from apps.sale.models import RETURN_STATUS_CANCELLED, Cashbox, Payment, PaymentType, ReturnPayment, Sale, SaleItem, SaleReturn
from apps.station.models import PosStation
from apps.user.models import User

UNASSIGNED = "Belgilanmagan"
STALE_AFTER = timedelta(minutes=5)


def _cashier_name(u: User | None, cashier_id: Optional[int]) -> str:
    if u is None:
        return "—" if cashier_id is None else f"#{cashier_id}"
    full = " ".join(p for p in ((u.first_name or "").strip(), (u.last_name or "").strip()) if p)
    return full or u.username


async def station_report(session: AsyncSession, branch_id: Optional[int], from_: datetime, to: datetime,
                         company_branch_ids: Optional[list[int]] = None) -> dict[str, Any]:
    flt = _sales_filter(branch_id, from_, to)
    st_q = select(PosStation).where(PosStation.deleted_at.is_(None))
    if branch_id:
        st_q = st_q.where((PosStation.branch_id == branch_id) | PosStation.branch_id.is_(None))
    elif company_branch_ids is not None:
        st_q = st_q.where(PosStation.branch_id.in_(company_branch_ids) | PosStation.branch_id.is_(None))
    stations = (await session.execute(st_q.order_by(PosStation.sort_order, PosStation.name))).scalars().all()

    head = (await session.execute(
        select(Sale.station_id, func.count(Sale.id), func.coalesce(func.sum(Sale.total_amount), 0))
        .where(flt).group_by(Sale.station_id)
    )).all()
    items = (await session.execute(
        select(Sale.station_id, func.coalesce(func.sum(SaleItem.quantity), 0))
        .select_from(SaleItem).join(Sale, Sale.id == SaleItem.sale_id).where(flt).group_by(Sale.station_id)
    )).all()
    pays = (await session.execute(
        select(Sale.station_id, Payment.payment_type, func.coalesce(func.sum(Payment.amount), 0))
        .select_from(Payment).join(Sale, Sale.id == Payment.sale_id).where(flt)
        .group_by(Sale.station_id, Payment.payment_type)
    )).all()
    cashiers = (await session.execute(
        select(Sale.station_id, Sale.cashier_id, func.count(Sale.id), func.coalesce(func.sum(Sale.total_amount), 0))
        .where(flt).group_by(Sale.station_id, Sale.cashier_id)
    )).all()
    cashier_items = (await session.execute(
        select(Sale.station_id, Sale.cashier_id, func.coalesce(func.sum(SaleItem.quantity), 0))
        .select_from(SaleItem).join(Sale, Sale.id == SaleItem.sale_id).where(flt).group_by(Sale.station_id, Sale.cashier_id)
    )).all()
    ret_ts = func.coalesce(SaleReturn.returned_at, SaleReturn.created_at)
    ret_where = (SaleReturn.deleted_at.is_(None), SaleReturn.status != RETURN_STATUS_CANCELLED, ret_ts >= from_, ret_ts < to,
                 *([Sale.branch_id == branch_id] if branch_id else []))
    rets = (await session.execute(
        select(Sale.station_id, func.count(SaleReturn.id), func.coalesce(func.sum(SaleReturn.total_amount), 0))
        .select_from(SaleReturn).join(Sale, Sale.id == SaleReturn.sale_id)
        .where(*ret_where)
        .group_by(Sale.station_id)
    )).all()
    # ---- xodimlar kesimi (hamma nuqtalar bo'yicha): cheklar, chegirma, birinchi/oxirgi chek,
    # to'lov turlari va o'zi bajargan qaytarishlar
    staff_head = (await session.execute(
        select(Sale.cashier_id, func.count(Sale.id), func.coalesce(func.sum(Sale.total_amount), 0),
               func.coalesce(func.sum(Sale.discount_amount), 0), func.min(ts_col), func.max(ts_col))
        .where(flt).group_by(Sale.cashier_id)
    )).all()
    staff_pays = (await session.execute(
        select(Sale.cashier_id, Payment.payment_type, func.coalesce(func.sum(Payment.amount), 0))
        .select_from(Payment).join(Sale, Sale.id == Payment.sale_id).where(flt)
        .group_by(Sale.cashier_id, Payment.payment_type)
    )).all()
    staff_rets = (await session.execute(
        select(SaleReturn.cashier_id, func.count(SaleReturn.id), func.coalesce(func.sum(SaleReturn.total_amount), 0))
        .select_from(SaleReturn).join(Sale, Sale.id == SaleReturn.sale_id)
        .where(*ret_where)
        .group_by(SaleReturn.cashier_id)
    )).all()

    # ---- kassalar kesimi: pul qaysi kassaga tushdi (nuqta, xodim va butun davr bo'yicha) va qaysi
    # kassadan qaytarildi. Nasiya (DEBT) va bonus (BONUS) kassaga tushmaydi — bu yerda yo'q, to'lov turlarida ko'rinadi.
    def _box_select(key):
        return (select(key, Payment.cashbox_id, Cashbox.name, Cashbox.sort_order, Payment.payment_type,
                       func.count(Payment.id), func.coalesce(func.sum(Payment.amount), 0))
                .select_from(Payment).join(Sale, Sale.id == Payment.sale_id)
                .outerjoin(Cashbox, Cashbox.id == Payment.cashbox_id)
                .where(flt, Payment.payment_type.not_in((PaymentType.DEBT, PaymentType.BONUS)))
                .group_by(key, Payment.cashbox_id, Cashbox.name, Cashbox.sort_order, Payment.payment_type))

    def _box_ret_select(key):
        return (select(key, ReturnPayment.cashbox_id, Cashbox.name, Cashbox.sort_order, ReturnPayment.payment_type,
                       func.count(ReturnPayment.id), func.coalesce(func.sum(ReturnPayment.amount), 0))
                .select_from(ReturnPayment).join(SaleReturn, SaleReturn.id == ReturnPayment.return_id)
                .join(Sale, Sale.id == SaleReturn.sale_id)
                .outerjoin(Cashbox, Cashbox.id == ReturnPayment.cashbox_id)
                .where(*ret_where, ReturnPayment.payment_type.not_in((PaymentType.DEBT, PaymentType.BONUS)))
                .group_by(key, ReturnPayment.cashbox_id, Cashbox.name, Cashbox.sort_order, ReturnPayment.payment_type))

    st_box = _cashbox_rows((await session.execute(_box_select(Sale.station_id))).all(),
                           (await session.execute(_box_ret_select(Sale.station_id))).all())
    staff_box = _cashbox_rows((await session.execute(_box_select(Sale.cashier_id))).all(),
                              (await session.execute(_box_ret_select(SaleReturn.cashier_id))).all())

    user_ids = ({c[1] for c in cashiers if c[1] is not None} | {r[0] for r in staff_rets if r[0] is not None})
    users = {u.id: u for u in (await session.execute(select(User).where(User.id.in_(user_ids)))).scalars().all()} if user_ids else {}
    head_m = {r[0]: (int(r[1] or 0), _d(r[2])) for r in head}
    items_m = {r[0]: _d(r[1]) for r in items}
    ret_m = {r[0]: (int(r[1] or 0), _d(r[2])) for r in rets}
    pay_m: dict[Optional[int], list] = {}
    for sid, ptype, amount in pays:
        pay_m.setdefault(sid, []).append({"type": getattr(ptype, "value", str(ptype)), "amount": _q2(_d(amount))})
    ci_m = {(r[0], r[1]): _d(r[2]) for r in cashier_items}
    cash_m: dict[Optional[int], list] = {}
    for sid, cid, n, rev in cashiers:
        cash_m.setdefault(sid, []).append({
            "cashier_id": cid, "name": _cashier_name(users.get(cid), cid), "sales": int(n or 0),
            "items": _q3(ci_m.get((sid, cid), Decimal(0))), "revenue": _q2(_d(rev)),
        })

    def row(sid: Optional[int], name: str, b_id: Optional[int], active: bool) -> dict[str, Any]:
        sales, revenue = head_m.get(sid, (0, Decimal(0)))
        r_n, r_sum = ret_m.get(sid, (0, Decimal(0)))
        return {
            "station_id": sid, "name": name, "branch_id": b_id, "is_active": active,
            "sales": sales, "items": _q3(items_m.get(sid, Decimal(0))), "revenue": _q2(revenue),
            "avg_check": _q2(revenue / sales) if sales else Decimal(0),
            "returns": r_n, "returned": _q2(r_sum),
            "by_payment": sorted(pay_m.get(sid, []), key=lambda p: -p["amount"]),
            "by_cashier": sorted(cash_m.get(sid, []), key=lambda c: -c["revenue"]),
            "by_cashbox": st_box.get(sid, []),
        }

    rows = [row(s.id, s.name, s.branch_id, s.is_active) for s in stations]
    known = {s.id for s in stations}
    station_names: dict[Optional[int], str] = {s.id: s.name for s in stations}
    station_names[None] = UNASSIGNED
    # Sales on a station outside the scope (or deleted) and sales with none: one honest row each
    for sid in head_m:
        if sid is None or sid in known:
            continue
        st = await session.get(PosStation, sid)
        station_names[sid] = st.name if st else f"#{sid}"
        rows.append(row(sid, station_names[sid], st.branch_id if st else None, bool(st and st.is_active)))
    if None in head_m or None in ret_m:
        rows.append(row(None, UNASSIGNED, None, True))
    total_revenue = sum((r["revenue"] for r in rows), Decimal(0))
    total_sales = sum(r["sales"] for r in rows)
    all_boxes = _merge_cashboxes([b for r in rows for b in r["by_cashbox"]])
    for r in rows:
        r["by_cashbox"] = _public_cashboxes(r["by_cashbox"])
    return {"rows": rows, "total_revenue": _q2(total_revenue), "total_sales": total_sales,
            "by_cashbox": _public_cashboxes(all_boxes),
            "staff": _staff_rows(staff_head, staff_pays, staff_rets, cashiers, cashier_items, users, station_names,
                                 staff_box)}


def _box_key(cashbox_id: Optional[int], sort_order: Optional[int]) -> tuple:
    # Kassa dasturidagi tartibda (sort_order, id); kassasiz to'lovlar oxirida
    return (cashbox_id is None, sort_order or 0, cashbox_id or 0)


def _cashbox_rows(pays, rets) -> dict[Optional[int], list[dict[str, Any]]]:
    """(kalit, kassa, nomi, tartibi, to'lov turi, soni, summa) qatorlaridan kalit → kassalar ro'yxati:
    har kassa — tushgan to'lovlar soni va summasi, shu davrda undan qaytarilgan pul va qolgani (sof).
    `type` — kassaga tushgan asosiy to'lov turi (CASH, CARD, …)."""
    acc: dict[Optional[int], dict[Optional[int], dict[str, Any]]] = {}

    def slot(key, cid, name, order):
        box = acc.setdefault(key, {}).get(cid)
        if box is None:
            box = {"cashbox_id": cid, "name": name or ("—" if cid is None else f"#{cid}"), "type": "",
                   "count": 0, "amount": Decimal(0), "returns": 0, "returned": Decimal(0),
                   "_order": order, "_types": {}}
            acc[key][cid] = box
        return box

    for key, cid, name, order, ptype, n, amount in pays:
        box = slot(key, cid, name, order)
        box["count"] += int(n or 0)
        box["amount"] += _d(amount)
        t = getattr(ptype, "value", str(ptype))
        box["_types"][t] = box["_types"].get(t, Decimal(0)) + _d(amount)
    for key, cid, name, order, ptype, n, amount in rets:
        box = slot(key, cid, name, order)
        box["returns"] += int(n or 0)
        box["returned"] += _d(amount)
        t = getattr(ptype, "value", str(ptype))
        box["_types"].setdefault(t, Decimal(0))
    return {key: _finish_cashboxes(list(boxes.values())) for key, boxes in acc.items()}


def _finish_cashboxes(boxes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for b in sorted(boxes, key=lambda b: _box_key(b["cashbox_id"], b["_order"])):
        types = b["_types"]
        out.append({
            "cashbox_id": b["cashbox_id"], "name": b["name"],
            "type": max(types, key=lambda t: types[t]) if types else "",
            "count": b["count"], "amount": _q2(b["amount"]),
            "returns": b["returns"], "returned": _q2(b["returned"]), "net": _q2(b["amount"] - b["returned"]),
            "_order": b["_order"], "_types": types,
        })
    return out


def _merge_cashboxes(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Bir nechta ro'yxatdagi kassalarni bitta qilib qo'shadi (butun davr jami)."""
    merged: dict[Optional[int], dict[str, Any]] = {}
    for r in rows:
        m = merged.get(r["cashbox_id"])
        if m is None:
            m = merged[r["cashbox_id"]] = {"cashbox_id": r["cashbox_id"], "name": r["name"], "count": 0, "amount": Decimal(0),
                                          "returns": 0, "returned": Decimal(0), "_order": r["_order"], "_types": {}}
        m["count"] += r["count"]
        m["amount"] += r["amount"]
        m["returns"] += r["returns"]
        m["returned"] += r["returned"]
        for t, a in r["_types"].items():
            m["_types"][t] = m["_types"].get(t, Decimal(0)) + a
    return _finish_cashboxes(list(merged.values()))


def _public_cashboxes(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: v for k, v in r.items() if not k.startswith("_")} for r in rows]


def _staff_rows(head, pays, rets, by_station, by_station_items, users, station_names,
                by_cashbox: Optional[dict] = None) -> list[dict[str, Any]]:
    """Xodim kesimi: har xodim — cheklari (hamma nuqtalar), miqdori, tushumi, o'rtacha cheki, chegirmasi,
    to'lov turlari, nuqtalar bo'yicha ulushi, birinchi/oxirgi cheki va o'zi bajargan qaytarishlar.
    Faqat qaytarish qilgan (sotmagan) xodim ham ro'yxatda bo'ladi."""
    head_m = {r[0]: (int(r[1] or 0), _d(r[2]), _d(r[3]), r[4], r[5]) for r in head}
    ret_m = {r[0]: (int(r[1] or 0), _d(r[2])) for r in rets}
    items_m: dict[Optional[int], Decimal] = {}
    for sid, cid, qty in by_station_items:
        items_m[cid] = items_m.get(cid, Decimal(0)) + _d(qty)
    pay_m: dict[Optional[int], list] = {}
    for cid, ptype, amount in pays:
        pay_m.setdefault(cid, []).append({"type": getattr(ptype, "value", str(ptype)), "amount": _q2(_d(amount))})
    st_m: dict[Optional[int], list] = {}
    for sid, cid, n, rev in by_station:
        st_m.setdefault(cid, []).append({"station_id": sid, "name": station_names.get(sid, f"#{sid}"),
                                         "sales": int(n or 0), "revenue": _q2(_d(rev))})
    out = []
    by_cashbox = by_cashbox or {}
    for cid in set(head_m) | set(ret_m):
        sales, revenue, discount, first, last = head_m.get(cid, (0, Decimal(0), Decimal(0), None, None))
        r_n, r_sum = ret_m.get(cid, (0, Decimal(0)))
        out.append({
            "cashier_id": cid, "name": _cashier_name(users.get(cid), cid),
            "sales": sales, "items": _q3(items_m.get(cid, Decimal(0))), "revenue": _q2(revenue),
            "avg_check": _q2(revenue / sales) if sales else Decimal(0), "discount": _q2(discount),
            "returns": r_n, "returned": _q2(r_sum),
            "by_payment": sorted(pay_m.get(cid, []), key=lambda p: -p["amount"]),
            "by_station": sorted(st_m.get(cid, []), key=lambda s: -s["revenue"]),
            "by_cashbox": _public_cashboxes(by_cashbox.get(cid, [])),
            "first_sale_at": first, "last_sale_at": last,
        })
    out.sort(key=lambda r: (-r["revenue"], r["name"]))
    return out


# ---------------------------------------------------------------- jonli hodisalar
async def broadcast_status(session: AsyncSession, st: PosStation, now: datetime) -> None:
    """Nuqta holati o'zgardi (band qilindi / bo'shadi / smena ochildi / yopildi) —
    shu kompaniyaning kassa dasturlariga `station` hodisasi."""
    from apps.realtime.bus import publish
    from config import tenancy
    try:
        status = await station_status(session, st, now)
        await publish(tenancy.effective_tenant_id(), {"type": "station", "station": status})
    except Exception:
        pass


async def broadcast_list_changed() -> None:
    """Nuqtalar ro'yxati o'zgardi (qo'shildi, nomi, faolligi, olib tashlandi)."""
    from apps.realtime.bus import publish
    from config import tenancy
    try:
        await publish(tenancy.effective_tenant_id(), {"type": "stations"})
    except Exception:
        pass


# ---------------------------------------------------------------- smena va bandlik
def is_occupied(st: PosStation, now: datetime) -> bool:
    """Band: egasi bor va oxirgi signal 5 daqiqadan yangi."""
    if st.occupied_device is None:
        return False
    seen = st.occupied_seen_at or st.occupied_at
    return seen is not None and now - seen < STALE_AFTER


async def _users_by_id(session: AsyncSession, ids: set[Optional[int]]) -> dict[int, User]:
    ids = {i for i in ids if i is not None}
    if not ids:
        return {}
    return {u.id: u for u in (await session.execute(select(User).where(User.id.in_(ids)))).scalars().all()}


def status_dict(st: PosStation, users: dict[int, User], now: datetime, device_id: Optional[str] = None) -> dict[str, Any]:
    occ = None
    if st.occupied_device is not None:
        seen = st.occupied_seen_at or st.occupied_at
        occ = {
            "cashier_id": st.occupied_by, "name": _cashier_name(users.get(st.occupied_by), st.occupied_by),
            "device_id": st.occupied_device, "since": st.occupied_at, "seen_at": seen,
            "stale": not is_occupied(st, now),
        }
    return {
        "id": st.id, "name": st.name, "branch_id": st.branch_id, "is_active": st.is_active, "is_open": st.is_open,
        "opened_at": st.opened_at, "opened_by_name": _cashier_name(users.get(st.opened_by), st.opened_by) if st.opened_by else None,
        "closed_at": st.closed_at, "closed_by_name": _cashier_name(users.get(st.closed_by), st.closed_by) if st.closed_by else None,
        "occupant": occ, "mine": device_id is not None and st.occupied_device == device_id,
    }


async def station_status(session: AsyncSession, st: PosStation, now: datetime, device_id: Optional[str] = None) -> dict[str, Any]:
    users = await _users_by_id(session, {st.occupied_by, st.opened_by, st.closed_by})
    return status_dict(st, users, now, device_id)


def shift_window(st: PosStation, now: datetime) -> tuple[datetime, datetime]:
    """Smena oynasi: ochilgandan (bo'lmasa bugun 00:00 dan) hozirgacha; yopiq bo'lsa yopilgungacha."""
    since = st.opened_at or now.replace(hour=0, minute=0, second=0, microsecond=0)
    until = now
    if not st.is_open and st.closed_at and st.closed_at > since:
        until = st.closed_at
    return since, until


async def station_live(session: AsyncSession, branch_id: Optional[int], now: datetime,
                       company_branch_ids: Optional[list[int]] = None, station_id: Optional[int] = None,
                       device_id: Optional[str] = None, items_limit: int = 200) -> list[dict[str, Any]]:
    """Har nuqta: holat (smena, bandlik) + smena ko'rsatkichlari: cheklar, tushum, miqdor,
    to'lov turlari (naqd alohida), kassirlar, nimalar sotilgan."""
    st_q = select(PosStation).where(PosStation.deleted_at.is_(None))
    if station_id is not None:
        st_q = st_q.where(PosStation.id == station_id)
    if branch_id:
        st_q = st_q.where((PosStation.branch_id == branch_id) | PosStation.branch_id.is_(None))
    elif company_branch_ids is not None:
        st_q = st_q.where(PosStation.branch_id.in_(company_branch_ids) | PosStation.branch_id.is_(None))
    stations = (await session.execute(st_q.order_by(PosStation.sort_order, PosStation.name))).scalars().all()
    if not stations:
        return []
    users = await _users_by_id(session, {x for st in stations for x in (st.occupied_by, st.opened_by, st.closed_by)})
    rows = []
    for st in stations:
        since, until = shift_window(st, now)
        flt = _sales_filter(None, since, until) & (Sale.station_id == st.id)
        n, rev, last_sale_at = (await session.execute(
            select(func.count(Sale.id), func.coalesce(func.sum(Sale.total_amount), 0), func.max(Sale.sold_at)).where(flt))).one()
        qty = (await session.execute(
            select(func.coalesce(func.sum(SaleItem.quantity), 0)).select_from(SaleItem).join(Sale, Sale.id == SaleItem.sale_id).where(flt)
        )).scalar_one()
        pays = (await session.execute(
            select(Payment.payment_type, func.coalesce(func.sum(Payment.amount), 0))
            .select_from(Payment).join(Sale, Sale.id == Payment.sale_id).where(flt).group_by(Payment.payment_type)
        )).all()
        cashiers = (await session.execute(
            select(Sale.cashier_id, func.count(Sale.id), func.coalesce(func.sum(Sale.total_amount), 0)).where(flt).group_by(Sale.cashier_id)
        )).all()
        c_items = (await session.execute(
            select(Sale.cashier_id, func.coalesce(func.sum(SaleItem.quantity), 0))
            .select_from(SaleItem).join(Sale, Sale.id == SaleItem.sale_id).where(flt).group_by(Sale.cashier_id)
        )).all()
        items = (await session.execute(
            select(SaleItem.product_id, func.max(Product.name), func.coalesce(func.sum(SaleItem.quantity), 0),
                   func.coalesce(func.sum(SaleItem.amount), 0))
            .select_from(SaleItem).join(Sale, Sale.id == SaleItem.sale_id)
            .outerjoin(Product, Product.id == SaleItem.product_id)
            .where(flt).group_by(SaleItem.product_id)
            .order_by(func.coalesce(func.sum(SaleItem.amount), 0).desc()).limit(items_limit)
        )).all()
        c_users = await _users_by_id(session, {c[0] for c in cashiers})
        ci = {r[0]: _d(r[1]) for r in c_items}
        by_payment = sorted(({"type": getattr(t, "value", str(t)), "amount": _q2(_d(a))} for t, a in pays), key=lambda p: -p["amount"])
        cash_total = sum((_d(a) for t, a in pays if getattr(t, "value", str(t)) == PaymentType.CASH.value), Decimal(0))
        rows.append({
            **status_dict(st, users, now, device_id),
            "since": since, "until": until, "sales": int(n or 0), "revenue": _q2(_d(rev)), "items_count": _q3(_d(qty)),
            "last_sale_at": last_sale_at,
            "cash_total": _q2(cash_total), "by_payment": by_payment,
            "by_cashier": sorted(({
                "cashier_id": cid, "name": _cashier_name(c_users.get(cid), cid), "sales": int(cn or 0),
                "items": _q3(ci.get(cid, Decimal(0))), "revenue": _q2(_d(crev)),
            } for cid, cn, crev in cashiers), key=lambda c: -c["revenue"]),
            "items": [{"product_id": pid, "name": name or f"#{pid}", "quantity": _q3(_d(q)), "amount": _q2(_d(a))}
                      for pid, name, q, a in items],
        })
    return rows
