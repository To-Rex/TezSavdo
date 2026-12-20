"""Manager analytics: read-only aggregations over sales, sale items, products and stocks.

Everything is computed on request from the tenant database — nothing is written. A sale counts when
its status is COMPLETED or PARTIAL_RETURN; the moment of sale is `sold_at` (or `created_at`).
Scope is the company's database plus an optional branch (sales.branch_id / warehouses.branch_id).
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
from typing import Any, Optional

from sqlalchemy import Integer, and_, case, cast, extract, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.product.models import Product
from apps.sale.models import Sale, SaleItem, SaleStatus
from apps.warehouse.models import Stock, Warehouse

SOLD_STATUSES = (SaleStatus.COMPLETED, SaleStatus.PARTIAL_RETURN)
WEEKDAYS_UZ = ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba", "Yakshanba"]
MONTHS_UZ = ["Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun", "Iyul", "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr"]

ts_col = func.coalesce(Sale.sold_at, Sale.created_at)


def _d(v: Any) -> Decimal:
    if v in (None, ""):
        return Decimal(0)
    return v if isinstance(v, Decimal) else Decimal(str(v))


def _q3(v: Decimal) -> Decimal:
    return v.quantize(Decimal("0.001"))


def _q2(v: Decimal) -> Decimal:
    return v.quantize(Decimal("0.01"))


def _pct(cur: Decimal, prev: Decimal) -> Optional[float]:
    if prev in (None, 0):
        return None
    return round(float((cur - prev) / prev * 100), 1)


def _sales_filter(branch_id: Optional[int], from_: datetime, to: datetime):
    conds = [Sale.status.in_(SOLD_STATUSES), Sale.deleted_at.is_(None), ts_col >= from_, ts_col < to]
    if branch_id:
        conds.append(Sale.branch_id == branch_id)
    return and_(*conds)


async def _branch_warehouses(session: AsyncSession, branch_id: Optional[int]) -> Optional[list[int]]:
    """Warehouse ids of a branch; None = every warehouse (no branch scope)."""
    if not branch_id:
        return None
    rows = await session.execute(select(Warehouse.id).where(Warehouse.branch_id == branch_id, Warehouse.deleted_at.is_(None)))
    return [r[0] for r in rows.all()]


async def _stock_map(session: AsyncSession, branch_id: Optional[int], product_ids: Optional[set[int]] = None) -> dict[int, Decimal]:
    wids = await _branch_warehouses(session, branch_id)
    q = select(Stock.product_id, func.coalesce(func.sum(Stock.quantity), 0)).group_by(Stock.product_id)
    if wids is not None:
        if not wids:
            return {}
        q = q.where(Stock.warehouse_id.in_(wids))
    if product_ids:
        q = q.where(Stock.product_id.in_(list(product_ids)))
    return {r[0]: _d(r[1]) for r in (await session.execute(q)).all()}


# --------------------------------------------------------------------------- totals
async def money(session: AsyncSession, branch_id: Optional[int], from_: datetime, to: datetime) -> dict[str, Any]:
    flt = _sales_filter(branch_id, from_, to)
    head = (await session.execute(
        select(func.count(Sale.id), func.coalesce(func.sum(Sale.total_amount), 0)).where(flt)
    )).one()
    items = (await session.execute(
        select(func.coalesce(func.sum(SaleItem.quantity), 0)).select_from(SaleItem).join(Sale, Sale.id == SaleItem.sale_id).where(flt)
    )).scalar() or 0
    sales, revenue = int(head[0] or 0), _d(head[1])
    return {"revenue": _q2(revenue), "sales": sales, "items": _q3(_d(items)),
            "avg_check": _q2(revenue / sales) if sales else Decimal(0)}


async def product_rows(session: AsyncSession, branch_id: Optional[int], from_: datetime, to: datetime,
                       mode: str = "top", limit: int = 50, offset: int = 0, q: str = "",
                       with_stock: bool = True) -> tuple[list[dict[str, Any]], int, Decimal]:
    """Per-product sales in the period. mode: top (by revenue), bottom (least sold among sold),
    dead (in stock, not sold at all)."""
    flt = _sales_filter(branch_id, from_, to)
    agg = (select(SaleItem.product_id.label("pid"),
                  func.coalesce(func.sum(SaleItem.quantity), 0).label("qty"),
                  func.coalesce(func.sum(SaleItem.amount), 0).label("revenue"),
                  func.count(func.distinct(SaleItem.sale_id)).label("sales"),
                  func.max(ts_col).label("last"))
           .select_from(SaleItem).join(Sale, Sale.id == SaleItem.sale_id).where(flt)
           .group_by(SaleItem.product_id)).subquery()
    total_revenue = _d((await session.execute(select(func.coalesce(func.sum(agg.c.revenue), 0)))).scalar())
    if mode == "dead":
        wids = await _branch_warehouses(session, branch_id)
        stock_q = select(Stock.product_id.label("pid"), func.sum(Stock.quantity).label("stock")).group_by(Stock.product_id)
        if wids is not None:
            stock_q = stock_q.where(Stock.warehouse_id.in_(wids or [-1]))
        stock_sub = stock_q.subquery()
        base = (select(Product.id, Product.name, Product.external_id, Product.unit, Product.is_weighted, stock_sub.c.stock)
                .join(stock_sub, stock_sub.c.pid == Product.id)
                .outerjoin(agg, agg.c.pid == Product.id)
                .where(Product.deleted_at.is_(None), Product.is_active.is_(True), stock_sub.c.stock > 0, agg.c.pid.is_(None)))
        if q:
            base = base.where(Product.name.ilike(f"%{q}%"))
        total = (await session.execute(select(func.count()).select_from(base.subquery()))).scalar() or 0
        rows = (await session.execute(base.order_by(stock_sub.c.stock.desc(), Product.name).offset(offset).limit(limit))).all()
        out = [{"product_id": r[0], "name": r[1], "code": r[2], "unit": r[3] or "dona", "is_weighted": bool(r[4]),
                "qty": Decimal(0), "revenue": Decimal(0), "sales": 0, "share_pct": 0.0, "last_sold_at": None,
                "stock": _q3(_d(r[5]))} for r in rows]
        return out, int(total), _q2(total_revenue)

    base = (select(Product.id, Product.name, Product.external_id, Product.unit, Product.is_weighted,
                   agg.c.qty, agg.c.revenue, agg.c.sales, agg.c.last)
            .join(agg, agg.c.pid == Product.id))
    if q:
        base = base.where(Product.name.ilike(f"%{q}%"))
    total = (await session.execute(select(func.count()).select_from(base.subquery()))).scalar() or 0
    order = (agg.c.qty.asc(), agg.c.revenue.asc()) if mode == "bottom" else (agg.c.revenue.desc(), agg.c.qty.desc())
    rows = (await session.execute(base.order_by(*order, Product.name).offset(offset).limit(limit))).all()
    stocks = await _stock_map(session, branch_id, {r[0] for r in rows}) if with_stock and rows else {}
    out = []
    for r in rows:
        revenue = _d(r[6])
        out.append({"product_id": r[0], "name": r[1], "code": r[2], "unit": r[3] or "dona", "is_weighted": bool(r[4]),
                    "qty": _q3(_d(r[5])), "revenue": _q2(revenue), "sales": int(r[7] or 0),
                    "share_pct": round(float(revenue / total_revenue * 100), 1) if total_revenue else 0.0,
                    "last_sold_at": r[8], "stock": _q3(stocks[r[0]]) if r[0] in stocks else None})
    return out, int(total), _q2(total_revenue)


async def top_products(session: AsyncSession, branch_id: Optional[int], from_: datetime, to: datetime,
                       limit: int = 10) -> list[dict[str, Any]]:
    """The products sold most often in the period — ranked by the number of receipts they
    appear on, then by quantity — for the till's quick-pick. Light on purpose: no money."""
    flt = _sales_filter(branch_id, from_, to)
    agg = (select(SaleItem.product_id.label("pid"),
                  func.coalesce(func.sum(SaleItem.quantity), 0).label("qty"),
                  func.count(func.distinct(SaleItem.sale_id)).label("sales"))
           .select_from(SaleItem).join(Sale, Sale.id == SaleItem.sale_id).where(flt)
           .group_by(SaleItem.product_id)).subquery()
    base = (select(Product.id, Product.name, Product.external_id, Product.unit, Product.is_weighted, agg.c.qty, agg.c.sales)
            .join(agg, agg.c.pid == Product.id)
            .where(Product.deleted_at.is_(None), Product.is_active.is_(True)))
    rows = (await session.execute(base.order_by(agg.c.sales.desc(), agg.c.qty.desc(), Product.name).limit(limit))).all()
    return [{"product_id": r[0], "name": r[1], "code": r[2], "unit": r[3] or "dona", "is_weighted": bool(r[4]),
             "qty": _q3(_d(r[5])), "sales": int(r[6] or 0)} for r in rows]


# --------------------------------------------------------------------------- seasonality
def _bucket_expr(group: str):
    if group == "month":
        return func.to_char(ts_col, "YYYY-MM")
    if group == "year":
        return func.to_char(ts_col, "YYYY")
    if group == "day":
        return func.to_char(ts_col, "YYYY-MM-DD")
    if group == "hour":
        return cast(extract("hour", ts_col), Integer)
    # weekday: ISO 1 = Monday … 7 = Sunday
    return cast(extract("isodow", ts_col), Integer)


def _label(group: str, key: str) -> str:
    if group == "weekday":
        return WEEKDAYS_UZ[int(key) - 1] if key.isdigit() and 1 <= int(key) <= 7 else key
    if group == "hour":
        return f"{int(key):02d}:00" if key.isdigit() else key
    if group == "month":
        try:
            y, m = key.split("-")
            return f"{MONTHS_UZ[int(m) - 1]} {y}"
        except (ValueError, IndexError):
            return key
    return key


def _all_keys(group: str, from_: datetime, to: datetime) -> list[str]:
    if group == "weekday":
        return [str(i) for i in range(1, 8)]
    if group == "year":
        return [f"{y:04d}" for y in range(from_.year, to.year + 1)]
    if group == "hour":
        return [str(h) for h in range(24)]
    keys: list[str] = []
    if group == "month":
        y, m = from_.year, from_.month
        while (y, m) <= (to.year, to.month):
            keys.append(f"{y:04d}-{m:02d}")
            m += 1
            if m > 12:
                y, m = y + 1, 1
        return keys
    d = from_.date()
    while d <= to.date():
        keys.append(d.isoformat())
        d += timedelta(days=1)
    return keys[:400]


async def seasonality(session: AsyncSession, branch_id: Optional[int], from_: datetime, to: datetime,
                      group: str = "weekday", product_id: Optional[int] = None) -> dict[str, Any]:
    flt = _sales_filter(branch_id, from_, to)
    bucket = _bucket_expr(group).label("b")
    if product_id:
        q = (select(bucket, func.coalesce(func.sum(SaleItem.quantity), 0), func.coalesce(func.sum(SaleItem.amount), 0),
                    func.count(func.distinct(Sale.id)))
             .select_from(SaleItem).join(Sale, Sale.id == SaleItem.sale_id)
             .where(flt, SaleItem.product_id == product_id).group_by(bucket))
    else:
        q = (select(bucket, literal(0), func.coalesce(func.sum(Sale.total_amount), 0), func.count(Sale.id))
             .where(flt).group_by(bucket))
    rows = {str(r[0]): r for r in (await session.execute(q)).all()}
    if not product_id:
        # units sold per bucket for the whole shop (a second, item-level pass)
        iq = (select(bucket, func.coalesce(func.sum(SaleItem.quantity), 0))
              .select_from(SaleItem).join(Sale, Sale.id == SaleItem.sale_id).where(flt).group_by(bucket))
        qty_map = {str(r[0]): _d(r[1]) for r in (await session.execute(iq)).all()}
    total_rev = sum((_d(r[2]) for r in rows.values()), Decimal(0))
    buckets = []
    for key in _all_keys(group, from_, to):
        r = rows.get(key)
        qty = _d(r[1]) if (r and product_id) else (qty_map.get(key, Decimal(0)) if not product_id else Decimal(0))
        rev = _d(r[2]) if r else Decimal(0)
        buckets.append({"key": key, "label": _label(group, key), "qty": _q3(qty), "revenue": _q2(rev),
                        "sales": int(r[3]) if r else 0,
                        "share_pct": round(float(rev / total_rev * 100), 1) if total_rev else 0.0})
    active = [b for b in buckets if b["sales"] > 0]
    best = max(active, key=lambda b: (b["revenue"], b["qty"])) if active else None
    worst = min(active, key=lambda b: (b["revenue"], b["qty"])) if active else None
    name = None
    if product_id:
        name = (await session.execute(select(Product.name).where(Product.id == product_id))).scalar()
    return {"group": group, "product_id": product_id, "product_name": name, "buckets": buckets, "best": best, "worst": worst}


# --------------------------------------------------------------------------- stock & forecast
async def _sold_by_product(session: AsyncSession, branch_id: Optional[int], from_: datetime, to: datetime) -> dict[int, Decimal]:
    flt = _sales_filter(branch_id, from_, to)
    q = (select(SaleItem.product_id, func.coalesce(func.sum(SaleItem.quantity), 0))
         .select_from(SaleItem).join(Sale, Sale.id == SaleItem.sale_id).where(flt).group_by(SaleItem.product_id))
    return {r[0]: _d(r[1]) for r in (await session.execute(q)).all()}


async def _products_info(session: AsyncSession, ids: set[int]) -> dict[int, tuple]:
    if not ids:
        return {}
    rows = (await session.execute(
        select(Product.id, Product.name, Product.external_id, Product.unit, Product.is_weighted)
        .where(Product.id.in_(list(ids)), Product.deleted_at.is_(None)))).all()
    return {r[0]: r for r in rows}


async def stock_report(session: AsyncSession, branch_id: Optional[int], days: int = 30, threshold_days: int = 7,
                       mode: str = "low", now: Optional[datetime] = None) -> dict[str, Any]:
    now = now or datetime.now()
    sold = await _sold_by_product(session, branch_id, now - timedelta(days=days), now)
    stocks = await _stock_map(session, branch_id)
    ids = set(sold) | set(stocks)
    info = await _products_info(session, ids)
    rows = []
    counts = {"out": 0, "low": 0, "ok": 0, "idle": 0}
    for pid in ids:
        p = info.get(pid)
        if p is None:
            continue
        stock = stocks.get(pid, Decimal(0))
        sold_qty = sold.get(pid, Decimal(0))
        avg = sold_qty / days if days else Decimal(0)
        if avg > 0:
            days_left = float(stock / avg) if stock > 0 else 0.0
            status = "out" if stock <= 0 else ("low" if days_left <= threshold_days else "ok")
        else:
            days_left = None
            status = "out" if stock <= 0 else "idle"
        counts[status] += 1
        rows.append({"product_id": pid, "name": p[1], "code": p[2], "unit": p[3] or "dona", "is_weighted": bool(p[4]),
                     "stock": _q3(stock), "avg_daily": _q3(avg), "sold_period": _q3(sold_qty),
                     "days_left": round(days_left, 1) if days_left is not None else None, "status": status})
    if mode == "low":
        rows = [r for r in rows if r["status"] in ("out", "low")]
    elif mode == "out":
        rows = [r for r in rows if r["status"] == "out"]
    elif mode == "idle":
        rows = [r for r in rows if r["status"] == "idle"]
    rows.sort(key=lambda r: (r["days_left"] if r["days_left"] is not None else 1e9, -float(r["avg_daily"]), r["name"]))
    return {"days": days, "threshold_days": threshold_days, "branch_id": branch_id, "counts": counts, "rows": rows}


async def recommendations(session: AsyncSession, branch_id: Optional[int], horizon_days: int = 7,
                          history_days: int = 56, safety_pct: int = 15, now: Optional[datetime] = None,
                          limit: int = 100) -> dict[str, Any]:
    """What to bring: expected sales for the next `horizon_days`, day by day from the weekday profile of the
    last `history_days`, against the stock on hand."""
    now = now or datetime.now()
    start = now - timedelta(days=history_days)
    flt = _sales_filter(branch_id, start, now)
    wd = cast(extract("isodow", ts_col), Integer)
    q = (select(SaleItem.product_id, wd, func.coalesce(func.sum(SaleItem.quantity), 0))
         .select_from(SaleItem).join(Sale, Sale.id == SaleItem.sale_id).where(flt).group_by(SaleItem.product_id, wd))
    per: dict[int, dict[int, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    for pid, d, qty in (await session.execute(q)).all():
        per[pid][int(d)] += _d(qty)
    if not per:
        return {"horizon_days": horizon_days, "history_days": history_days, "branch_id": branch_id, "rows": []}
    # how many Mondays … Sundays the history window contains
    occurrences = defaultdict(int)
    d = start.date() + timedelta(days=1)
    while d <= now.date():
        occurrences[d.isoweekday()] += 1
        d += timedelta(days=1)
    stocks = await _stock_map(session, branch_id, set(per))
    info = await _products_info(session, set(per))
    rows = []
    for pid, by_day in per.items():
        p = info.get(pid)
        if p is None:
            continue
        avg = [(by_day.get(i, Decimal(0)) / occurrences[i]) if occurrences.get(i) else Decimal(0) for i in range(1, 8)]
        expected = Decimal(0)
        for k in range(1, horizon_days + 1):
            expected += avg[(now.date() + timedelta(days=k)).isoweekday() - 1]
        stock = stocks.get(pid, Decimal(0))
        need = expected * (Decimal(100 + safety_pct) / 100) - stock
        if need <= 0 or expected <= 0:
            continue
        weighted = bool(p[4])
        order_qty = need.quantize(Decimal("0.1"), rounding=ROUND_CEILING) if weighted else need.quantize(Decimal(1), rounding=ROUND_CEILING)
        daily = expected / horizon_days
        days_left = float(stock / daily) if daily > 0 and stock > 0 else 0.0
        peak = max(range(7), key=lambda i: avg[i])
        urgency = "today" if days_left < 1 else ("soon" if days_left <= 3 else "plan")
        rows.append({"product_id": pid, "name": p[1], "code": p[2], "unit": p[3] or "dona", "is_weighted": weighted,
                     "stock": _q3(stock), "expected": _q3(expected), "order_qty": order_qty,
                     "days_left": round(days_left, 1), "peak_weekday": peak + 1 if avg[peak] > 0 else None,
                     "peak_avg": _q3(avg[peak]), "weekday_avg": [_q3(a) for a in avg], "urgency": urgency})
    rows.sort(key=lambda r: (r["days_left"], -float(r["expected"]), r["name"]))
    return {"horizon_days": horizon_days, "history_days": history_days, "branch_id": branch_id, "rows": rows[:limit]}


async def overview(session: AsyncSession, branch_id: Optional[int], from_: datetime, to: datetime,
                   now: Optional[datetime] = None) -> dict[str, Any]:
    length = to - from_
    cur = await money(session, branch_id, from_, to)
    prev = await money(session, branch_id, from_ - length, from_)
    top, _total, _rev = await product_rows(session, branch_id, from_, to, "top", 5, 0)
    stock = await stock_report(session, branch_id, 30, 7, "low", now)
    rec = await recommendations(session, branch_id, 7, 56, 15, now, 500)
    return {
        "period": {"from": from_, "to": to, "days": max(1, math.ceil(length.total_seconds() / 86400))},
        "branch_id": branch_id, "current": cur, "previous": prev,
        "delta": {"revenue_pct": _pct(cur["revenue"], prev["revenue"]), "sales_pct": _pct(Decimal(cur["sales"]), Decimal(prev["sales"])),
                  "items_pct": _pct(cur["items"], prev["items"])},
        "top": top, "low_stock": stock["counts"]["low"], "out_of_stock": stock["counts"]["out"],
        "recommendations": len(rec["rows"]),
    }
