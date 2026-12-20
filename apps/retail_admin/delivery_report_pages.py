"""Retail admin — «Fotohisobotlar»: kuryer (Telegram bot) yetkazgan buyurtmalar va ularning fotohisobotlari.

Kim ko'radi: SUPERADMIN, ADMIN, MANAGER, CEO, SUPERVISOR, WAREHOUSE (omborchi), FINANCIST, CASHIER — bo'lim
`delivery-reports` (`ROLE_ACCESS`). Doira: joriy kompaniya; filialga biriktirilgan xodim — o'z filiali (va filialsiz)
buyurtmalari (`photos.scope_orders` — kassa «Buyurtmalar» va yig'uvchi bilan bir xil qoida). Faqat o'qish.
Rasmlar — `apps/telegram_courier/photos.py` (MinIO; yo'q bo'lsa Telegram'dan olib kelinadi).
"""
from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.branch.models import Branch
from apps.customer.control_models import CustomerAccount, CustomerOrder
from apps.retail_admin.di import get_admin_user
from apps.retail_admin.routes import _count_query, _page, _parse_date, _qs, _render
from apps.telegram_courier import photos
from apps.user.models import User
from config import tenancy
from config.database import get_async_session, get_control_session

router = APIRouter(prefix="/retail-admin", tags=["Retail Admin"], include_in_schema=False)

PER_PAGE = 24
STATUS_LABELS = {"DONE": "Fotohisobot bor", "PENDING": "Kutilmoqda", "NONE": "So‘ralmagan"}


def _periods(today) -> list[tuple[str, str, str, str]]:
    def d(x) -> str:
        return x.strftime("%Y-%m-%d")
    return [
        ("today", "Bugun", d(today), d(today)),
        ("yesterday", "Kecha", d(today - timedelta(days=1)), d(today - timedelta(days=1))),
        ("7d", "7 kun", d(today - timedelta(days=6)), d(today)),
        ("30d", "30 kun", d(today - timedelta(days=29)), d(today)),
        ("all", "Hammasi", "", ""),
    ]


@router.get("/delivery-reports", response_class=HTMLResponse)
async def delivery_reports_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    qp = request.query_params
    page = _page(request)
    tid = tenancy.current_tenant_id()
    status_f = qp.get("status", "").upper()
    if status_f not in STATUS_LABELS:
        status_f = ""
    q_text = (qp.get("q") or "").strip()
    branch_raw, courier_raw = qp.get("branch_id", ""), qp.get("courier", "")
    branch_f = int(branch_raw) if branch_raw.isdigit() else None
    courier_f = int(courier_raw) if courier_raw.isdigit() else None
    own_branch = getattr(user, "branch_id", None)

    # Filtrsiz ochilganda — oxirgi 7 kun
    today = datetime.now().date()
    periods = _periods(today)
    default_period = not any(k not in ("msg", "err") for k in qp.keys())
    p7 = next(p for p in periods if p[0] == "7d")
    date_from_s = qp.get("date_from", p7[2] if default_period else "")
    date_to_s = qp.get("date_to", p7[3] if default_period else "")
    date_from, date_to = _parse_date(date_from_s), _parse_date(date_to_s)
    period = next((key for key, _, f, t in periods if key != "all" and f == date_from_s and t == date_to_s), "")
    if not period and not date_from and not date_to:
        period = "all"

    base = photos.scope_orders(select(CustomerOrder), user, tid).where(
        CustomerOrder.status == "DELIVERED", CustomerOrder.courier_user_id.is_not(None))
    query = base
    if date_from:
        query = query.where(CustomerOrder.delivered_at >= date_from)
    if date_to:
        query = query.where(CustomerOrder.delivered_at < date_to + timedelta(days=1))
    if branch_f is not None:
        query = query.where(CustomerOrder.branch_id == branch_f)
    if courier_f is not None:
        query = query.where(CustomerOrder.courier_user_id == courier_f)
    if q_text:
        digits = q_text.lstrip("#")
        conds = [CustomerOrder.address.ilike(f"%{q_text}%"), CustomerOrder.courier_name.ilike(f"%{q_text}%")]
        if digits.isdigit():
            conds.append(CustomerOrder.id == int(digits))
        accs = select(CustomerAccount.id).where(or_(CustomerAccount.phone.ilike(f"%{q_text}%"), CustomerAccount.name.ilike(f"%{q_text}%")))
        conds.append(CustomerOrder.account_id.in_(accs))
        query = query.where(or_(*conds))

    # Joriy filtr bo'yicha yig'indilar (holat filtrisiz — chiplardagi sonlar)
    agg_sub = query.subquery()
    agg = (await control.execute(select(
        func.count(), func.count().filter(agg_sub.c.photo_report == "DONE"), func.count().filter(agg_sub.c.photo_report == "PENDING"),
        func.coalesce(func.sum(agg_sub.c.photo_count), 0)).select_from(agg_sub))).one()
    delivered, with_report, pending, n_photos = (int(x or 0) for x in agg)
    counts = {"DONE": with_report, "PENDING": pending, "NONE": delivered - with_report - pending}

    if status_f == "NONE":
        query = query.where(CustomerOrder.photo_report.is_(None))
    elif status_f:
        query = query.where(CustomerOrder.photo_report == status_f)
    total = await _count_query(control, query)
    orders = (await control.execute(query.order_by(CustomerOrder.delivered_at.desc(), CustomerOrder.id.desc())
                                    .offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1))).scalars().all()
    has_next = len(orders) > PER_PAGE
    orders = orders[:PER_PAGE]

    shots = await photos.photos_of(control, [o.id for o in orders])
    acc_ids = {o.account_id for o in orders}
    accounts = {a.id: a for a in (await control.execute(select(CustomerAccount).where(CustomerAccount.id.in_(acc_ids)))).scalars().all()} if acc_ids else {}
    branch_names: dict[int, str] = {}
    try:
        bq = select(Branch.id, Branch.name).order_by(Branch.name)
        branch_names = dict((await session.execute(bq)).all())
    except Exception:  # noqa: BLE001 — filial nomlari chiqmasa ham sahifa ochilsin
        branch_names = {}
    # Filial filtri: filialga biriktirilmagan xodim uchun — kompaniya filiallari
    branches = sorted(branch_names.items(), key=lambda kv: (kv[1] or "").lower()) if own_branch is None else []
    # Kuryerlar: doiradagi oxirgi 90 kun yetkazganlar
    courier_rows = (await control.execute(
        select(CustomerOrder.courier_user_id, func.max(CustomerOrder.courier_name))
        .where(CustomerOrder.id.in_(base.with_only_columns(CustomerOrder.id).where(
            CustomerOrder.delivered_at >= datetime.now() - timedelta(days=90))))
        .group_by(CustomerOrder.courier_user_id))).all()
    couriers = sorted(((cid, name or f"#{cid}") for cid, name in courier_rows), key=lambda x: x[1].lower())

    return _render(request, "delivery_reports.html", user,
                   orders=orders, shots=shots, accounts=accounts, branch_names=branch_names, branches=branches, couriers=couriers,
                   total=total, page=page, has_next=has_next, per_page=PER_PAGE,
                   status_f=status_f, status_labels=STATUS_LABELS, counts=counts, q=q_text,
                   branch_f=branch_f, courier_f=courier_f, own_branch=own_branch,
                   own_branch_name=branch_names.get(own_branch) if own_branch is not None else None,
                   date_from=date_from_s, date_to=date_to_s, periods=periods, period=period, default_period=default_period,
                   delivered=delivered, with_report=with_report, pending=pending, n_photos=n_photos,
                   coverage=(round(with_report * 100 / delivered) if delivered else None),
                   photo_url=photos.admin_url, max_photos=photos.MAX_PER_ORDER,
                   qs=_qs(request, {"date_from": p7[2], "date_to": p7[3]} if default_period else None))


@router.get("/delivery-reports/photos/{photo_id}")
async def delivery_report_photo(
    photo_id: int,
    size: str = Query("large"),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Fotohisobot rasmi (WEBP) — bo'lim huquqi va doira (kompaniya, filial) tekshiriladi; begona rasm — 404."""
    photo = await photos.photo_in_scope(control, photo_id, user, tenancy.current_tenant_id())
    data = await photos.photo_bytes(control, photo, size)
    if not data:
        return Response(status_code=404, content=b"")
    return Response(content=data, media_type="image/webp", headers={"Cache-Control": "private, max-age=86400"})
