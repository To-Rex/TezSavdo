"""Tashqi savdo paneli — «Foto hisobotlar» (`/trade/photo-reports`).

Kuryer (Telegram bot) buyurtmani topshirgach yuborgan rasmlar — `customer_orders`
+ `delivery_photos` (markaziy baza), rasm baytlari MinIO'da (`apps.telegram_courier.photos`).
Sahifa faqat o'qiydi: kim yetkazdi, qachon, qancha rasm, qamrov foizi; rasmni
kattalashtirib ko'rish. Doira admin paneldagi bilan bir xil — kompaniya va
(filialli xodim uchun) o'z filiali (`photos.scope_orders`).
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Optional

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.branch.models import Branch
from apps.customer.control_models import CustomerAccount, CustomerOrder
from apps.telegram_courier import photos
from apps.trade.service import period_range
from apps.user.models import User

PER = 24
STATUS_LABELS = {"DONE": "Fotohisobot bor", "PENDING": "Kutilmoqda", "NONE": "So‘ralmagan"}
PERIODS = [("today", "Bugun"), ("yesterday", "Kecha"), ("7d", "7 kun"),
           ("30d", "30 kun"), ("all", "Hammasi")]


def period_bounds(period: str, date_from: str = "", date_to: str = "") -> tuple[Optional[datetime], Optional[datetime]]:
    """Tanlangan davr → [start, end). Bo'sh — oxirgi 7 kun; `all` — cheksiz."""
    if date_from or date_to:
        start, end = period_range("", date_from, date_to)
        return start, end
    key = (period or "7d").lower()
    today = date.today()
    if key == "all":
        return None, None
    if key == "today":
        start = today
    elif key == "yesterday":
        start = today - timedelta(days=1)
        return datetime.combine(start, time.min), datetime.combine(start + timedelta(days=1), time.min)
    elif key == "30d":
        start = today - timedelta(days=29)
    else:  # 7d (standart)
        start = today - timedelta(days=6)
    return datetime.combine(start, time.min), datetime.combine(today + timedelta(days=1), time.min)


def status_key(order: CustomerOrder) -> str:
    value = (order.photo_report or "").upper()
    return value if value in ("DONE", "PENDING") else "NONE"


def photo_url(photo_id: int, size: str = "thumb") -> str:
    return f"/trade/photo-reports/photo/{photo_id}?size={size if size in ('thumb', 'large') else 'thumb'}"


def _iso(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat(timespec="seconds") if value else None


async def list_page(control: AsyncSession, session: AsyncSession, user: User, tid: int, *,
                    status: str = "", period: str = "7d", date_from: str = "", date_to: str = "",
                    courier: Optional[int] = None, q: str = "", page: int = 1, per: int = PER) -> dict:
    """Yetkazilgan buyurtmalar + fotohisobot qamrovi. `control` — markaziy baza."""
    page = max(1, int(page or 1))
    per = min(60, max(1, int(per or PER)))
    start, end = period_bounds(period, date_from, date_to)

    base = photos.scope_orders(select(CustomerOrder), user, tid).where(
        CustomerOrder.status == "DELIVERED", CustomerOrder.courier_user_id.is_not(None))
    if start is not None:
        base = base.where(CustomerOrder.delivered_at >= start)
    if end is not None:
        base = base.where(CustomerOrder.delivered_at < end)
    if courier:
        base = base.where(CustomerOrder.courier_user_id == int(courier))

    q = (q or "").strip()
    if q:
        digits = q.lstrip("#")
        conds = [CustomerOrder.address.ilike(f"%{q}%"), CustomerOrder.courier_name.ilike(f"%{q}%")]
        if digits.isdigit():
            conds.append(CustomerOrder.id == int(digits))
        accs = select(CustomerAccount.id).where(or_(
            CustomerAccount.phone.ilike(f"%{q}%"), CustomerAccount.name.ilike(f"%{q}%")))
        conds.append(CustomerOrder.account_id.in_(accs))
        base = base.where(or_(*conds))

    # Sanoqlar holat filtrisiz (chiplar raqami); KPI ham shu doiradan
    agg_sub = base.subquery()
    agg = (await control.execute(select(
        func.count(),
        func.count().filter(agg_sub.c.photo_report == "DONE"),
        func.count().filter(agg_sub.c.photo_report == "PENDING"),
        func.coalesce(func.sum(agg_sub.c.photo_count), 0),
    ).select_from(agg_sub))).one()
    delivered, with_report, pending, n_photos = (int(x or 0) for x in agg)
    counts = {"DONE": with_report, "PENDING": pending, "NONE": max(0, delivered - with_report - pending)}

    query = base
    status = (status or "").upper()
    if status == "NONE":
        query = query.where(CustomerOrder.photo_report.is_(None))
    elif status in ("DONE", "PENDING"):
        query = query.where(CustomerOrder.photo_report == status)
    else:
        status = ""

    total = int((await control.execute(
        select(func.count()).select_from(query.subquery())
    )).scalar() or 0)
    orders = (await control.execute(
        query.order_by(CustomerOrder.delivered_at.desc(), CustomerOrder.id.desc())
        .offset((page - 1) * per).limit(per)
    )).scalars().all()

    shots = await photos.photos_of(control, [o.id for o in orders])
    acc_ids = {o.account_id for o in orders if o.account_id}
    accounts = {a.id: a for a in (await control.execute(
        select(CustomerAccount).where(CustomerAccount.id.in_(acc_ids)))).scalars().all()} if acc_ids else {}

    rows = []
    for o in orders:
        account = accounts.get(o.account_id)
        rows.append({
            "id": o.id,
            "client": (getattr(account, "name", "") or ""),
            "phone": (getattr(account, "phone", "") or ""),
            "address": o.address or "",
            "courier": o.courier_name or "",
            "courier_id": o.courier_user_id,
            "delivered_at": _iso(o.delivered_at),
            "status": status_key(o),
            "photo_count": int(o.photo_count or 0),
            "total": str(o.total_amount or "0"),
            "photos": [{"id": p.id, "caption": p.caption or "",
                        "thumb_url": photo_url(p.id, "thumb"), "url": photo_url(p.id, "large")}
                       for p in shots.get(o.id, [])],
        })

    # Kuryerlar — doiradagi oxirgi 90 kun yetkazganlar
    courier_rows = (await control.execute(
        select(CustomerOrder.courier_user_id, func.max(CustomerOrder.courier_name))
        .where(CustomerOrder.id.in_(
            photos.scope_orders(select(CustomerOrder.id), user, tid).where(
                CustomerOrder.status == "DELIVERED",
                CustomerOrder.delivered_at >= datetime.now() - timedelta(days=90))
        ))
        .group_by(CustomerOrder.courier_user_id))).all()
    couriers = sorted(((cid, name or f"#{cid}") for cid, name in courier_rows if cid),
                      key=lambda x: (x[1] or "").lower())

    branches = []
    if getattr(user, "branch_id", None) is None:
        try:
            branches = [{"id": bid, "name": name} for bid, name in
                        (await session.execute(select(Branch.id, Branch.name).order_by(Branch.name))).all()]
        except Exception:  # noqa: BLE001 — filial jadvali bo'lmasa ham sahifa ochilsin
            branches = []

    return {
        "rows": rows,
        "counts": counts,
        "kpis": {"delivered": delivered, "with_report": with_report, "pending": pending,
                 "photos": n_photos,
                 "coverage": round(with_report * 100 / delivered) if delivered else None},
        "page": page, "per": per, "pages": max(1, (total + per - 1) // per), "total": total,
        "status": status, "period": period or "7d", "date_from": date_from, "date_to": date_to,
        "courier": courier, "q": q,
        "couriers": [{"id": cid, "name": name} for cid, name in couriers],
        "branches": branches,
        "periods": [{"key": k, "label": label} for k, label in PERIODS],
        "max_photos": photos.MAX_PER_ORDER,
    }


async def photo_bytes(control: AsyncSession, photo_id: int, user: User, tid: int, size: str = "large") -> Optional[bytes]:
    """Rasm baytlari — doira tekshiriladi (`photos.photo_in_scope`), begona rasm 404."""
    photo = await photos.photo_in_scope(control, photo_id, user, tid)
    return await photos.photo_bytes(control, photo, size)

