"""Admin panel: «Kassa xatolari» (`/retail-admin/till-logs`) — faqat SUPERADMIN.

Hamma kompaniyaning kassalari o'z xatolar jurnalidan yuborgan yozuvlar bitta ro'yxatda (markaziy `till_logs`): dastur
xatolari, to'satdan yopilish, tashlab yuborilgan skan sababi va h.k. Ma'lumotni kassa o'zi fonda yuboradi
(`POST /api/v1/devices/logs`, `apps/device/logs.py`). Sahifa faqat o'qiydi. Sana berilmasa — oxirgi 7 kun.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import func, select

from apps.device import logs as L
from apps.device.control_models import TillLog
from apps.retail_admin.di import get_admin_user, is_superadmin
from apps.retail_admin.routes import PER_PAGE, _page, _parse_date, _qs, _redirect, _render
from apps.user.models import User
from config import tenancy

router = APIRouter(prefix="/retail-admin", include_in_schema=False)

DEFAULT_DAYS = 7
SUPER_ONLY = "«Kassa xatolari» sahifasi faqat SUPERADMIN uchun"


def _int(value) -> int | None:
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


@router.get("/till-logs", response_class=HTMLResponse)
async def till_logs_page(request: Request, user: User = Depends(get_admin_user)):
    if not is_superadmin(user):
        return _redirect("/", err=SUPER_ONLY)
    qp, page = request.query_params, _page(request)
    q, kind = qp.get("q", "").strip(), qp.get("kind", "").strip()
    device = "".join(c for c in qp.get("device", "") if c.isalnum() or c in "-_.:")[:100]
    tenant_id = _int(qp.get("tenant"))
    date_from, date_to = _parse_date(qp.get("date_from")), _parse_date(qp.get("date_to"))
    defaulted = date_from is None and date_to is None
    if defaulted:
        date_from = (datetime.now() - timedelta(days=DEFAULT_DAYS - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    filters = dict(tenant_id=tenant_id, device=device, q=q, date_from=date_from,
                   date_to=date_to + timedelta(days=1) if date_to else None)
    stmt = L.query(kind=kind, **filters)
    async with tenancy.control_session() as control:
        total = (await control.execute(select(func.count()).select_from(stmt.subquery()))).scalar() or 0
        kinds = await L.kind_counts(control, L.query(**filters))                     # tur tugmalari — tur filtrisiz
        rows = (await control.execute(stmt.order_by(TillLog.created_at.desc(), TillLog.id.desc())
                                      .offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1))).scalars().all()
        period = L.query(date_from=date_from, date_to=filters["date_to"]).subquery()
        companies = (await control.execute(select(period.c.tenant_id, func.count()).group_by(period.c.tenant_id))).all()
        tills = (await control.execute(select(func.count(func.distinct(period.c.device_uuid))))).scalar() or 0
    tenants = tenancy.cached_tenants()

    def company(tid: int) -> str:
        return getattr(tenants.get(tid), "name", None) or f"#{tid}"

    shown = rows[:PER_PAGE]
    return _render(
        request, "till_logs.html", user,
        items=[{"row": r, "company": company(r.tenant_id), "kind": L.kind_title(r.kind),
                "late": abs((r.created_at - r.at).total_seconds()) > 120} for r in shown],
        has_next=len(rows) > PER_PAGE, page=page, total=total, kinds=kinds,
        problems=sum(k["count"] for k in kinds if k["kind"] not in L.INFO_KINDS), tills=tills,
        by_kind={k["kind"]: k["count"] for k in kinds},
        companies=sorted(((tid, company(tid), int(n)) for tid, n in companies), key=lambda c: (-c[2], c[1])),
        q=q, kind=kind, device=device, tenant=tenant_id, defaulted=defaulted,
        date_from=date_from.strftime("%Y-%m-%d") if date_from else "", date_to=qp.get("date_to", ""),
        keep_days=L.KEEP_DAYS, qs=_qs(request))
