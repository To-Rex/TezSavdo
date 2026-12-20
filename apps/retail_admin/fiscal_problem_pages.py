"""Admin panel — «Fiskal cheklar» bo'limining ikki sahifasi: kassaning E-POS (fiskal modul) bilan muammolari.

  * `/retail-admin/fiscal/problems` — «E-POS muammolari»: shu kompaniyaning kassalari (aloqa bor / yo'q, qachondan beri,
    nechta chek kutmoqda), muammolar sabab turi bo'yicha va to'liq ro'yxat (filtr, sahifalash, Excel). «Fiskal cheklar»
    bo'limini ko'radigan har rol ko'radi; modulga ketgan so'rov va uning javobi (xom matn) — faqat SUPERADMIN ga.
  * `/retail-admin/fiscal/tills` — «Hamma kassalar»: faqat SUPERADMIN, hamma kompaniyaning kassalari bitta ro'yxatda
    (markaziy `fiscal_links`), muammolisi oldin; «Ochish» — o'sha kompaniyaga o'tib, shu kassaning muammolarini ko'rsatadi.

Ma'lumotni kassa o'zi fonda yuboradi (`POST /api/v1/fiscal/events`, `apps/fiscal/problems.py`). Sahifalar faqat o'qiydi.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.branch.models import Branch
from apps.fiscal import problems as P
from apps.fiscal.models import FiscalEvent
from apps.retail_admin.di import get_admin_user, is_superadmin
from apps.retail_admin.routes import (PER_PAGE, _cid, _count_query, _export_requested, _page, _parse_date, _qs, _redirect,
                                      _redirect_to_tenant, _render, _xlsx_response)
from apps.user.models import User
from config import tenancy
from config.database import get_async_session

router = APIRouter(prefix="/retail-admin", include_in_schema=False)

DEFAULT_DAYS = 7             # sana tanlanmagan bo'lsa — oxirgi shuncha kun
SUPER_ONLY = "«Hamma kassalar» sahifasi faqat SUPERADMIN uchun"


def _int(value) -> int | None:
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


@router.get("/fiscal/problems", response_class=HTMLResponse)
async def fiscal_problems_page(request: Request, session: AsyncSession = Depends(get_async_session),
                               user: User = Depends(get_admin_user)):
    """E-POS muammolari: kassalar holati, sabablar va ro'yxat. Sana berilmasa — oxirgi 7 kun."""
    qp, page, cid = request.query_params, _page(request), _cid(user)
    q, reason, outcome, device = qp.get("q", "").strip(), qp.get("reason", ""), qp.get("outcome", ""), qp.get("device", "").strip()
    branch_id = _int(qp.get("branch"))
    date_from, date_to = _parse_date(qp.get("date_from")), _parse_date(qp.get("date_to"))
    defaulted = date_from is None and date_to is None
    if defaulted:
        date_from = (datetime.now() - timedelta(days=DEFAULT_DAYS - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    filters = dict(q=q, outcome=outcome, device=device, branch_id=branch_id, date_from=date_from, date_to=date_to)
    query = P.events_query(cid, reason=reason, **filters)

    if _export_requested(qp):
        rows = (await session.execute(query.order_by(FiscalEvent.occurred_at.desc(), FiscalEvent.id.desc()).limit(10000))).scalars().all()
        names = await _branch_names(session, {r.branch_id for r in rows})
        return await _xlsx_response(
            "epos-muammolari.xlsx",
            ["Vaqt", "Kassa", "Filial", "Kassir", "Amal", "Hujjat", "Natija", "Sabab", "Xato", "Izoh", "Davomiyligi (ms)", "Summa"],
            [[r.occurred_at, r.device_name or r.device_uuid, names.get(r.branch_id, ""), r.username or "", r.method,
              r.external_id or "", P.OUTCOME_TITLES.get(r.outcome, r.outcome), P.REASONS.get(r.reason, r.reason),
              r.error or "", r.note or "", r.duration_ms, float(r.amount or 0)] for r in rows])

    total = await _count_query(session, query)
    reasons = await P.reason_counts(session, P.events_query(cid, **filters))          # sabab chiplari — sabab filtrisiz
    # Kassir E-POS'ni o'zi o'chirgan sotuvlar — muammo emas: sonlarga kirmaydi, alohida ko'rsatiladi.
    set_aside = [{"key": k, "title": P.REASONS[k], "hint": P.REASON_HINTS.get(k, ""),
                  "count": await _count_query(session, P.events_query(cid, reason=k, **filters))} for k in P.NOT_PROBLEMS]
    set_aside = [r for r in set_aside if r["count"] or reason == r["key"]]
    sub = P.events_query(cid, **filters).subquery()
    by_outcome = dict((await session.execute(select(sub.c.outcome, func.count()).group_by(sub.c.outcome))).all())
    rows = (await session.execute(query.order_by(FiscalEvent.occurred_at.desc(), FiscalEvent.id.desc())
                                  .offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1))).scalars().all()
    shown = rows[:PER_PAGE]
    states = await P.receipt_states(session, [r.sale_id for r in shown])
    names = await _branch_names(session, {r.branch_id for r in shown})
    tills = [t for t in await P.tills(tenancy.effective_tenant_id()) if cid is None or t["row"].company_id in (None, cid)]
    devices = {t["row"].device_uuid: (t["row"].device_name or t["row"].device_uuid[:8]) for t in tills}
    if device and device not in devices:
        devices[device] = device[:8]
    return _render(
        request, "fiscal_problems.html", user, ftab="problems",
        tills=tills, down=sum(1 for t in tills if t["live_tone"] == "bad" and not t["stale"]),
        waiting=sum(t["row"].pending or 0 for t in tills if not t["stale"]),
        events=[{"row": r, "branch": names.get(r.branch_id, ""), "outcome": P.OUTCOME_TITLES.get(r.outcome, r.outcome),
                 "reason": P.REASONS.get(r.reason, r.reason), "now": P.NOW_TITLES.get(states.get(r.sale_id, ""))} for r in shown],
        has_next=len(rows) > PER_PAGE, page=page, total=total, reasons=reasons, set_aside=set_aside, by_outcome=by_outcome,
        q=q, reason=reason, outcome=outcome, device=device, devices=devices,
        date_from=date_from.strftime("%Y-%m-%d") if date_from else "", date_to=qp.get("date_to", ""), defaulted=defaulted,
        outcomes=P.OUTCOME_TITLES, show_raw=is_superadmin(user), qs=_qs(request), stale_minutes=P.STALE_MINUTES)


async def _branch_names(session: AsyncSession, ids: set) -> dict[int, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return dict((await session.execute(select(Branch.id, Branch.name).where(Branch.id.in_(ids)))).all())


@router.get("/fiscal/tills", response_class=HTMLResponse)
async def fiscal_tills_page(request: Request, user: User = Depends(get_admin_user)):
    """Hamma kompaniyaning kassalari (E-POS sozlanganlari) — faqat SUPERADMIN."""
    if not is_superadmin(user):
        return _redirect("/fiscal/problems", err=SUPER_ONLY)
    only = request.query_params.get("only", "")
    q = request.query_params.get("q", "").strip().lower()
    tenants = tenancy.cached_tenants()
    items = []
    for t in await P.tills(None):
        tenant = tenants.get(t["row"].tenant_id)
        t["company"] = getattr(tenant, "name", None) or f"#{t['row'].tenant_id}"
        items.append(t)
    counts = {"all": len(items), "down": sum(1 for t in items if t["live_tone"] == "bad" and not t["stale"]),
              "warn": sum(1 for t in items if t["live_tone"] == "warn" and not t["stale"]),
              "stale": sum(1 for t in items if t["stale"]),
              "pending": sum(t["row"].pending or 0 for t in items if not t["stale"])}
    if only == "bad":
        items = [t for t in items if t["live_tone"] in ("bad", "warn") and not t["stale"]]
    elif only == "stale":
        items = [t for t in items if t["stale"]]
    if q:
        items = [t for t in items if q in " ".join(str(v or "") for v in (
            t["company"], t["row"].device_name, t["row"].branch_name, t["row"].username, t["row"].message, t["row"].last_problem)).lower()]
    return _render(request, "fiscal_tills.html", user, ftab="tills", items=items, counts=counts, only=only,
                   q=request.query_params.get("q", ""), current_tenant=tenancy.effective_tenant_id(),
                   stale_minutes=P.STALE_MINUTES, qs=_qs(request))


@router.post("/fiscal/tills/open")
async def fiscal_tills_open(tenant_id: int = Form(...), device: str = Form(""), user: User = Depends(get_admin_user)):
    """SUPERADMIN: kassaning kompaniyasiga o'tib, shu kassaning muammolarini ochadi."""
    if not is_superadmin(user):
        return _redirect("/fiscal/problems", err=SUPER_ONLY)
    tenant = await tenancy.get_tenant(tenant_id)
    if tenant is None or tenant.status != "active":
        return _redirect("/fiscal/tills", err="Kompaniya topilmadi yoki faol emas")
    device = "".join(c for c in device if c.isalnum() or c in "-_.:")[:100]
    return _redirect_to_tenant("/fiscal/problems" + (f"?device={device}" if device else ""), tenant_id)
