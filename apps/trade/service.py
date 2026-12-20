"""Tashqi savdo paneli uchun so'rovlar (faqat o'qish + GPS nuqta yozish)."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.branch.models import Branch
from apps.customer.models import Customer, CustomerTransaction
from apps.device.models import Device
from apps.location.models import Location
from apps.product.models import Product
from apps.sale.models import Sale, SaleItem, SaleStatus
from apps.user.models import User, UserStatus
from apps.warehouse.models import Stock, Warehouse
from apps.working_session_tracking.models import WorkingSession
from config.tasks import spawn

ZERO = Decimal("0")


def _dec(value: Any) -> Decimal:
    return Decimal(str(value)) if value is not None else ZERO


def period_range(period: str, date_from: str = "", date_to: str = "") -> tuple[datetime, datetime]:
    today = date.today()
    if date_from:
        try:
            start = datetime.combine(date.fromisoformat(date_from), time.min)
        except ValueError:
            start = datetime.combine(today, time.min)
        if date_to:
            try:
                end = datetime.combine(date.fromisoformat(date_to) + timedelta(days=1), time.min)
            except ValueError:
                end = datetime.combine(today + timedelta(days=1), time.min)
        else:
            end = datetime.combine(today + timedelta(days=1), time.min)
        return start, end
    if period == "week":
        start = datetime.combine(today - timedelta(days=6), time.min)
    elif period == "month":
        start = datetime.combine(today.replace(day=1), time.min)
    elif period == "prev_month":
        first = today.replace(day=1)
        prev_end = first
        prev_start = (first - timedelta(days=1)).replace(day=1)
        return datetime.combine(prev_start, time.min), datetime.combine(prev_end, time.min)
    else:
        start = datetime.combine(today, time.min)
    return start, datetime.combine(today + timedelta(days=1), time.min)


def _sale_filters(start: datetime, end: datetime, branch_id: int | None) -> list:
    cond = [Sale.created_at >= start, Sale.created_at < end,
            Sale.removed_at.is_(None), Sale.status != SaleStatus.CANCELLED]
    if branch_id:
        cond.append(Sale.branch_id == branch_id)
    return cond


async def _sum_sales(session: AsyncSession, start: datetime, end: datetime, branch_id: int | None):
    q = select(func.coalesce(func.sum(Sale.total_amount), 0), func.count(Sale.id)).where(
        *_sale_filters(start, end, branch_id))
    total, count = (await session.execute(q)).one()
    return _dec(total), int(count or 0)


async def dashboard(session: AsyncSession, *, branch_id: int | None, onec_ready: bool) -> dict:
    today = date.today()
    start_today = datetime.combine(today, time.min)
    start_month = datetime.combine(today.replace(day=1), time.min)
    end = datetime.combine(today + timedelta(days=1), time.min)
    today_sum, today_count = await _sum_sales(session, start_today, end, branch_id)
    month_sum, month_count = await _sum_sales(session, start_month, end, branch_id)
    customers = (await session.execute(
        select(func.count(Customer.id)).where(Customer.deleted_at.is_(None)))).scalar() or 0
    debt = (await session.execute(
        select(func.coalesce(func.sum(Customer.balance), 0)).where(
            Customer.deleted_at.is_(None), Customer.balance > 0))).scalar() or 0
    online = (await session.execute(
        select(func.count(func.distinct(Location.user_id))).where(
            Location.created_at >= datetime.now() - timedelta(minutes=15)))).scalar() or 0
    recent = (await session.execute(
        select(Sale, Customer.name).outerjoin(Customer, Customer.id == Sale.customer_id)
        .where(*_sale_filters(datetime.combine(today - timedelta(days=7), time.min), end, branch_id))
        .order_by(desc(Sale.created_at)).limit(8))).all()
    return {"today_sum": today_sum, "today_count": today_count, "month_sum": month_sum,
            "month_count": month_count, "customers": int(customers), "debt": _dec(debt),
            "online": int(online), "recent": recent, "onec_ready": onec_ready}


async def sales_page(session: AsyncSession, *, start: datetime, end: datetime, branch_id: int | None,
                     q: str = "", page: int = 1, per: int = 50) -> dict:
    cond = _sale_filters(start, end, branch_id)
    if q:
        like = f"%{q.strip()}%"
        cond.append(or_(Sale.external_id.ilike(like), Sale.comment.ilike(like)))
    total, count = (await session.execute(
        select(func.coalesce(func.sum(Sale.total_amount), 0), func.count(Sale.id)).where(*cond))).one()
    rows = (await session.execute(
        select(Sale, Customer.name).outerjoin(Customer, Customer.id == Sale.customer_id)
        .where(*cond).order_by(desc(Sale.created_at))
        .offset(max(0, (page - 1) * per)).limit(per))).all()
    return {"rows": rows, "total": _dec(total), "count": int(count or 0), "page": page, "per": per,
            "pages": max(1, (int(count or 0) + per - 1) // per)}


async def payments_page(session: AsyncSession, *, start: datetime, end: datetime,
                        q: str = "", page: int = 1, per: int = 50) -> dict:
    from apps.customer.models import CustomerTransactionType

    cond = [CustomerTransaction.transaction_type == CustomerTransactionType.PAYMENT,
            CustomerTransaction.created_at >= start, CustomerTransaction.created_at < end]
    if q:
        like = f"%{q.strip()}%"
        cond.append(or_(Customer.name.ilike(like), Customer.phone_number.ilike(like)))
    base = (select(func.coalesce(func.sum(CustomerTransaction.amount), 0), func.count(CustomerTransaction.id))
            .join(Customer, Customer.id == CustomerTransaction.customer_id).where(*cond))
    total, count = (await session.execute(base)).one()
    rows = (await session.execute(
        select(CustomerTransaction, Customer.name)
        .join(Customer, Customer.id == CustomerTransaction.customer_id)
        .where(*cond).order_by(desc(CustomerTransaction.created_at))
        .offset(max(0, (page - 1) * per)).limit(per))).all()
    return {"rows": rows, "total": _dec(total), "count": int(count or 0), "page": page, "per": per,
            "pages": max(1, (int(count or 0) + per - 1) // per)}


async def customers_page(session: AsyncSession, *, q: str = "", page: int = 1, per: int = 50) -> dict:
    cond = [Customer.deleted_at.is_(None)]
    if q:
        like = f"%{q.strip()}%"
        cond.append(or_(Customer.name.ilike(like), Customer.phone_number.ilike(like),
                        Customer.card_number.ilike(like), Customer.address.ilike(like)))
    count = (await session.execute(select(func.count(Customer.id)).where(*cond))).scalar() or 0
    rows = (await session.execute(
        select(Customer).where(*cond).order_by(Customer.name)
        .offset(max(0, (page - 1) * per)).limit(per))).scalars().all()
    return {"rows": rows, "count": int(count), "page": page, "per": per,
            "pages": max(1, (int(count) + per - 1) // per)}


async def customer_detail(session: AsyncSession, customer_id: int) -> dict | None:
    customer = await session.get(Customer, customer_id)
    if customer is None or customer.deleted_at is not None:
        return None
    sales = (await session.execute(
        select(Sale).where(Sale.customer_id == customer_id, Sale.removed_at.is_(None))
        .order_by(desc(Sale.created_at)).limit(12))).scalars().all()
    txs = (await session.execute(
        select(CustomerTransaction).where(CustomerTransaction.customer_id == customer_id)
        .order_by(desc(CustomerTransaction.created_at)).limit(12))).scalars().all()
    return {"customer": customer, "sales": sales, "transactions": txs}


async def _subordinate_ids(session: AsyncSession, user: User, depth: int = 4) -> set[int]:
    ids = {user.id}
    frontier = {user.id}
    for _ in range(depth):
        if not frontier:
            break
        rows = (await session.execute(
            select(User.id).where(User.manager_id.in_(frontier)))).scalars().all()
        frontier = set(rows) - ids
        ids |= frontier
    return ids


async def visible_user_ids(session: AsyncSession, user: User) -> Optional[set[int]]:
    """None — hamma (ADMIN/SUPERADMIN); to'plam — faqat shu odamlar."""
    role = str(getattr(getattr(user, "user_type", None), "value", "") or "")
    if role in ("ADMIN", "SUPERADMIN"):
        return None
    if role in ("MANAGER", "CEO", "SUPERVISOR"):
        return await _subordinate_ids(session, user)
    return {user.id}


async def staff_rows(session: AsyncSession, *, visible: Optional[set[int]], branch_id: int | None) -> list[dict]:
    cond = [User.deleted_at.is_(None),
            or_(User.user_status.is_(None), User.user_status != UserStatus.BLOCKED)]
    if visible is not None:
        cond.append(User.id.in_(visible))
    if branch_id:
        cond.append(or_(User.branch_id == branch_id, User.branch_id.is_(None)))
    users = (await session.execute(select(User).where(*cond).order_by(User.first_name, User.last_name))).scalars().all()
    latest = (await session.execute(
        select(Location).distinct(Location.user_id)
        .order_by(Location.user_id, desc(Location.created_at)))).scalars().all()
    by_user = {loc.user_id: loc for loc in latest}
    out = []
    now = datetime.now()
    for u in users:
        loc = by_user.get(u.id)
        online = bool(loc and loc.created_at and (now - loc.created_at).total_seconds() <= 900)
        out.append({"user": u, "loc": loc, "online": online,
                    "role": str(getattr(getattr(u, "user_type", None), "value", "") or ""),
                    "name": " ".join(x for x in [u.first_name, u.last_name] if x) or u.username})
    return out


async def map_data(session: AsyncSession, *, user: User, branch_id: int | None,
                   selected_user: int | None, day: str = "") -> dict:
    visible = await visible_user_ids(session, user)
    staff = await staff_rows(session, visible=visible, branch_id=branch_id)
    ids = [r["user"].id for r in staff]
    starts: dict[int, datetime] = {}
    if ids:
        try:
            d0 = date.fromisoformat(day) if day else date.today()
        except ValueError:
            d0 = date.today()
        day_start = datetime.combine(d0, time.min)
        day_end = datetime.combine(d0 + timedelta(days=1), time.min)
        rows = (await session.execute(
            select(WorkingSession.user_id, func.max(WorkingSession.session))
            .where(WorkingSession.user_id.in_(ids), WorkingSession.session >= day_start,
                   WorkingSession.session < day_end)
            .group_by(WorkingSession.user_id))).all()
        starts = {int(uid): ts for uid, ts in rows if ts is not None}
    branches = (await session.execute(
        select(Branch).where(Branch.deleted_at.is_(None),
                             Branch.latitude.isnot(None), Branch.longitude.isnot(None)))).scalars().all()
    target = selected_user if (selected_user and (visible is None or selected_user in visible)) else (
        user.id if visible is not None else (staff[0]["user"].id if staff else None))
    tracks = []
    if target:
        try:
            d = date.fromisoformat(day) if day else date.today()
        except ValueError:
            d = date.today()
        start = datetime.combine(d, time.min)
        end = datetime.combine(d + timedelta(days=1), time.min)
        tracks = (await session.execute(
            select(Location).where(Location.user_id == target,
                                   Location.created_at >= start, Location.created_at < end)
            .order_by(Location.created_at.desc()).limit(5000))).scalars().all()
        tracks = list(reversed(tracks))
    return {
        "staff": [{"id": r["user"].id, "name": r["name"], "role": r["role"],
                   "online": r["online"], "phone": r["user"].phone_number or "",
                   "lat": float(r["loc"].latitude) if r["loc"] else None,
                   "lng": float(r["loc"].longitude) if r["loc"] else None,
                   "at": r["loc"].created_at.isoformat(timespec="seconds") if r["loc"] and r["loc"].created_at else None,
                   "speed": float(r["loc"].speed) if r["loc"] and r["loc"].speed is not None else None,
                   "accuracy": float(r["loc"].accuracy) if r["loc"] and r["loc"].accuracy is not None else None,
                   "work_start": starts.get(r["user"].id).isoformat(timespec="seconds")
                   if starts.get(r["user"].id) else None}
                  for r in staff],
        "branches": [{"id": b.id, "name": b.name, "lat": float(b.latitude), "lng": float(b.longitude)}
                     for b in branches],
        "tracks": [{"lat": float(p.latitude), "lng": float(p.longitude),
                    "at": p.created_at.isoformat(timespec="seconds") if p.created_at else "",
                    "speed": float(p.speed) if p.speed is not None else None,
                    "accuracy": float(p.accuracy) if p.accuracy is not None else None}
                   for p in tracks],
        "selected_user": target,
        "can_see_all": visible is None,
    }


async def warehouse_summary(session: AsyncSession, *, q: str = "") -> dict:
    rows = (await session.execute(
        select(Warehouse.id, Warehouse.name, func.coalesce(func.sum(Stock.quantity), 0),
               func.count(func.distinct(Stock.product_id)))
        .join(Stock, Stock.warehouse_id == Warehouse.id, isouter=True)
        .where(Warehouse.deleted_at.is_(None))
        .group_by(Warehouse.id, Warehouse.name).order_by(Warehouse.name))).all()
    low_cond = [Warehouse.deleted_at.is_(None), Stock.quantity <= 5]
    if q:
        like = f"%{q.strip()}%"
        low_cond.append(or_(Product.name.ilike(like), Product.external_id.ilike(like),
                            Product.barcode.ilike(like)))
    low = (await session.execute(
        select(Product.name, Product.unit, Product.external_id, Stock.quantity, Warehouse.name)
        .join(Stock, Stock.product_id == Product.id)
        .join(Warehouse, Warehouse.id == Stock.warehouse_id)
        .where(*low_cond).order_by(Stock.quantity.asc(), Product.name).limit(60))).all()
    return {"warehouses": [{"id": r[0], "name": r[1], "qty": _dec(r[2]), "products": int(r[3])}
                           for r in rows], "low": low}


async def devices_page(session: AsyncSession) -> dict:
    rows = (await session.execute(
        select(Device, User).join(User, User.id == Device.user_id, isouter=True)
        .order_by(desc(Device.last_seen)).limit(500))).all()
    return {"rows": rows,
            "online": sum(1 for d, _u in rows if d.last_seen and
                          (datetime.now() - d.last_seen).total_seconds() <= 600)}


async def reports_data(session: AsyncSession, *, branch_id: int | None, days: int = 14) -> dict:
    days = max(1, min(90, days))
    start = datetime.combine(date.today() - timedelta(days=days - 1), time.min)
    end = datetime.combine(date.today() + timedelta(days=1), time.min)
    cond = _sale_filters(start, end, branch_id)
    daily = (await session.execute(
        select(func.date(Sale.created_at).label("d"), func.sum(Sale.total_amount),
               func.count(Sale.id)).where(*cond).group_by("d").order_by("d"))).all()
    top_products = (await session.execute(
        select(Product.name, func.sum(SaleItem.quantity), func.sum(SaleItem.amount))
        .join(SaleItem, SaleItem.product_id == Product.id)
        .join(Sale, Sale.id == SaleItem.sale_id)
        .where(*cond).group_by(Product.name)
        .order_by(desc(func.sum(SaleItem.amount))).limit(10))).all()
    top_customers = (await session.execute(
        select(Customer.name, func.sum(Sale.total_amount), func.count(Sale.id))
        .join(Sale, Sale.customer_id == Customer.id)
        .where(*cond).group_by(Customer.name)
        .order_by(desc(func.sum(Sale.total_amount))).limit(10))).all()
    return {"daily": [{"day": str(r[0]), "amount": _dec(r[1]), "count": int(r[2] or 0)} for r in daily],
            "top_products": top_products, "top_customers": top_customers}


async def save_location(session: AsyncSession, user: User, *, lat: float, lng: float,
                        device: str = "", accuracy: float = 0, speed: float = 0,
                        bearing: float | None = None) -> None:
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        raise ValueError("Koordinatalar noto'g'ri")
    row = Location(user_id=user.id, latitude=lat, longitude=lng,
                   device_name=(device or "web")[:100], is_active=True,
                   speed=speed or None, bearing=bearing, accuracy=accuracy or None)
    session.add(row)
    await session.commit()
    from config import tenancy
    from apps.realtime import bus
    tid = tenancy.current_tenant_id()
    payload = {"type": "trade.location", "user_id": user.id,
               "name": " ".join(x for x in [user.first_name, user.last_name] if x) or user.username,
               "role": str(getattr(getattr(user, "user_type", None), "value", "") or ""),
               "lat": lat, "lng": lng, "accuracy": accuracy, "speed": speed,
               "bearing": bearing,
               "at": datetime.now().isoformat(timespec="seconds")}
    spawn(bus.publish(tid, payload))
