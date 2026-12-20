"""Tashqi savdo paneli — `/trade` (Jinja SSR).

Alohida xodim paneli: bosh sahifa, jonli xarita, mijozlar, sotuvlar, buyurtmalar,
xodimlar, ombor, qurilmalar, hisobotlar. Admin panel va boshqa modullar
o'zgarmaydi — bu router faqat `DISTRIBUTION` kompaniyalarida ishlaydi.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession

from apps.trade import marking, onec, service
from apps.trade.auth import TradeCtx, trade_ctx
from config.database import get_async_session

router = APIRouter(prefix="/trade", tags=["Tashqi savdo"])
templates = Jinja2Templates(directory="templates")


def _money(value: Any) -> str:
    try:
        number = Decimal(str(value or 0))
    except Exception:  # noqa: BLE001
        return str(value or "0")
    text = f"{number:,.2f}".rstrip("0").rstrip(".")
    return text.replace(",", " ")


def _qty(value: Any) -> str:
    try:
        number = Decimal(str(value or 0))
    except Exception:  # noqa: BLE001
        return str(value or "0")
    text = f"{number:.3f}".rstrip("0").rstrip(".")
    return text or "0"


def _dt(value: Any, fmt: str = "%d.%m.%Y %H:%M") -> str:
    """Sana → matn. API javoblaridagi ISO matn ham qabul qilinadi (JSON/boot)."""
    try:
        if isinstance(value, str):
            from datetime import datetime as _datetime
            value = _datetime.fromisoformat(value)
        return value.strftime(fmt)
    except Exception:  # noqa: BLE001
        return ""


templates.env.filters["money"] = _money
templates.env.filters["qty"] = _qty
templates.env.filters["dt"] = _dt

ROLE_LABELS = {
    "MANAGER": "Menejer", "CEO": "Direktor", "SUPERVISOR": "Supervayzer",
    "AGENT": "Agent", "VENDOR_AGENT": "Vendor agent", "DELIVERER": "Yetkazuvchi",
    "MERCHANDISER": "Merchandayzer", "DEALER": "Diler", "SALESMAN": "Sotuvchi",
    "WAREHOUSE": "Omborchi", "FINANCIST": "Moliyachi", "HR": "HR",
    "MARKETING": "Marketolog", "EXTERNAL_SELLER": "Tashqi sotuvchi",
    "FACTORY": "Zavod", "CLIENT": "Mijoz", "USER": "Xodim", "CASHIER": "Kassir",
    "ADMIN": "Administrator", "SUPERADMIN": "Superadmin",
}
NAV = [
    ("home", "Bosh sahifa", "/trade", "grid"),
    ("map", "Jonli xarita", "/trade/map", "pin"),
    ("orders", "Buyurtmalar", "/trade/orders", "inbox"),
    ("sales", "Sotuvlar", "/trade/sales", "cart"),
    ("customers", "Mijozlar", "/trade/customers", "users"),
    ("payments", "To‘lovlar", "/trade/payments", "wallet"),
    ("finance", "Moliya", "/trade/finance", "wallet"),
    ("warehouse", "Ombor", "/trade/warehouse", "box"),
    ("marking", "Markirovka", "/trade/marking", "tag"),
    ("marking-output", "Markirovka chiqim", "/trade/marking-output", "scan"),
    ("photo-reports", "Foto hisobotlar", "/trade/photo-reports", "camera"),
    ("reports", "Hisobotlar", "/trade/reports", "chart"),
    ("staff", "Xodimlar", "/trade/staff", "team"),
    ("devices", "Qurilmalar", "/trade/devices", "device"),
    # Faqat NASIYASAVDA kompaniyalarida ko'rinadi (base.html shartli chiqaradi)
    ("nasiya", "Nasiya savdo", "/trade/nasiya", "wallet"),
]


def _render(request: Request, name: str, ctx: TradeCtx, **extra) -> HTMLResponse:
    role = str(getattr(getattr(ctx.user, "user_type", None), "value", "") or "")
    data = {
        "request": request, "user": ctx.user, "tenant": ctx.tenant, "company": ctx.company,
        "biz": ctx.biz, "branch_id": ctx.branch_id, "nav": NAV,
        "role": role, "role_label": ROLE_LABELS.get(role, role),
        "is_admin": role in ("ADMIN", "SUPERADMIN"),
        "today": date.today(),
    }
    data.update(extra)
    return templates.TemplateResponse(request, f"trade/{name}", data)


async def _onec_ready(company) -> bool:
    return bool((getattr(company, "base_url", "") or "").strip()
                and (getattr(company, "onec_login", "") or "").strip()
                and (getattr(company, "onec_password", "") or "").strip())


@router.get("", response_class=HTMLResponse)
@router.get("/", response_class=HTMLResponse)
async def dashboard(request: Request, ctx: TradeCtx = Depends(trade_ctx),
                    session: AsyncSession = Depends(get_async_session)):
    ready = await _onec_ready(ctx.company)
    data = await service.dashboard(session, branch_id=ctx.branch_id, onec_ready=ready)
    return _render(request, "dashboard.html", ctx, active="home", data=data, onec_ready=ready)


@router.get("/map", response_class=HTMLResponse)
async def map_page(request: Request, ctx: TradeCtx = Depends(trade_ctx),
                   session: AsyncSession = Depends(get_async_session)):
    visible = await service.visible_user_ids(session, ctx.user)
    staff = await service.staff_rows(session, visible=visible, branch_id=ctx.branch_id)
    return _render(request, "map.html", ctx, active="map", staff=staff,
                   selected_user=ctx.user.id, onec_ready=await _onec_ready(ctx.company))


@router.get("/payments", response_class=HTMLResponse)
async def payments(request: Request, period: str = "month", date_from: str = "", date_to: str = "",
                   q: str = "", page: int = Query(1, ge=1), ctx: TradeCtx = Depends(trade_ctx),
                   session: AsyncSession = Depends(get_async_session)):
    start, end = service.period_range(period, date_from, date_to)
    data = await service.payments_page(session, start=start, end=end, q=q, page=page)
    return _render(request, "payments.html", ctx, active="payments", data=data, q=q, period=period)


@router.get("/customers", response_class=HTMLResponse)
async def customers(request: Request, q: str = "", page: int = Query(1, ge=1),
                    ctx: TradeCtx = Depends(trade_ctx),
                    session: AsyncSession = Depends(get_async_session)):
    data = await service.customers_page(session, q=q, page=page)
    return _render(request, "customers.html", ctx, active="customers", data=data, q=q,
                   onec_ready=await _onec_ready(ctx.company))


@router.get("/customers/{customer_id}", response_class=HTMLResponse)
async def customer_page(customer_id: int, request: Request, ctx: TradeCtx = Depends(trade_ctx),
                        session: AsyncSession = Depends(get_async_session)):
    data = await service.customer_detail(session, customer_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Mijoz topilmadi")
    return _render(request, "customer.html", ctx, active="customers", data=data)


@router.get("/sales", response_class=HTMLResponse)
async def sales(request: Request, period: str = "today", date_from: str = "", date_to: str = "",
                q: str = "", page: int = Query(1, ge=1), ctx: TradeCtx = Depends(trade_ctx),
                session: AsyncSession = Depends(get_async_session)):
    start, end = service.period_range(period, date_from, date_to)
    data = await service.sales_page(session, start=start, end=end, branch_id=ctx.branch_id,
                                    q=q, page=page)
    onec_rows, onec_error = [], ""
    if period in ("today", "week", "month") and ctx.branch_id:
        try:
            onec_rows = await onec.sales_by_category(
                ctx.company, ctx.branch_id, start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d"))
        except onec.OneCError as exc:
            onec_error = str(exc)
    return _render(request, "sales.html", ctx, active="sales", data=data, q=q,
                   period=period, date_from=date_from, date_to=date_to,
                   onec_rows=onec_rows, onec_error=onec_error)


@router.get("/orders", response_class=HTMLResponse)
async def orders(request: Request, period: str = "week", date_from: str = "", date_to: str = "",
                 ctx: TradeCtx = Depends(trade_ctx),
                 session: AsyncSession = Depends(get_async_session)):
    start, end = service.period_range(period, date_from, date_to)
    rows, error = [], ""
    try:
        rows = await onec.orders(ctx.company, start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d"))
    except onec.OneCError as exc:
        error = str(exc)
    if not rows:
        fallback = await service.sales_page(session, start=start, end=end, branch_id=ctx.branch_id, per=100)
        debt = [row for row in fallback["rows"] if getattr(row[0], "debt_amount", 0)]
        return _render(request, "orders.html", ctx, active="orders", rows=[], error=error,
                       period=period, date_from=date_from, date_to=date_to,
                       fallback=debt, onec_ready=await _onec_ready(ctx.company))
    return _render(request, "orders.html", ctx, active="orders", rows=rows, error=error,
                   period=period, date_from=date_from, date_to=date_to,
                   fallback=[], onec_ready=await _onec_ready(ctx.company))


@router.get("/staff", response_class=HTMLResponse)
async def staff(request: Request, ctx: TradeCtx = Depends(trade_ctx),
                session: AsyncSession = Depends(get_async_session)):
    visible = await service.visible_user_ids(session, ctx.user)
    rows = await service.staff_rows(session, visible=visible, branch_id=ctx.branch_id)
    return _render(request, "staff.html", ctx, active="staff", rows=rows)


@router.get("/warehouse", response_class=HTMLResponse)
async def warehouse(request: Request, q: str = "", ctx: TradeCtx = Depends(trade_ctx),
                    session: AsyncSession = Depends(get_async_session)):
    data = await service.warehouse_summary(session, q=q)
    return _render(request, "warehouse.html", ctx, active="warehouse", data=data, q=q,
                   onec_ready=await _onec_ready(ctx.company))


@router.get("/devices", response_class=HTMLResponse)
async def devices(request: Request, ctx: TradeCtx = Depends(trade_ctx),
                  session: AsyncSession = Depends(get_async_session)):
    data = await service.devices_page(session)
    return _render(request, "devices.html", ctx, active="devices", data=data,
                   onec_ready=await _onec_ready(ctx.company), can_write=marking.can_write(ctx.user))


@router.get("/reports", response_class=HTMLResponse)
async def reports(request: Request, days: int = Query(14, ge=1, le=90),
                  ctx: TradeCtx = Depends(trade_ctx),
                  session: AsyncSession = Depends(get_async_session)):
    data = await service.reports_data(session, branch_id=ctx.branch_id, days=days)
    return _render(request, "reports.html", ctx, active="reports", data=data, days=days,
                   onec_ready=await _onec_ready(ctx.company))


@router.get("/profile", response_class=HTMLResponse)
async def profile(request: Request, ctx: TradeCtx = Depends(trade_ctx),
                  session: AsyncSession = Depends(get_async_session)):
    branch = None
    if ctx.branch_id:
        from apps.branch.models import Branch
        branch = await session.get(Branch, ctx.branch_id)
    return _render(request, "profile.html", ctx, active="profile", branch=branch)


# ------------------------------------------------------------------ JSON / jonli
@router.get("/api/map")
async def api_map(request: Request, user_id: int | None = None, day: str = "",
                  ctx: TradeCtx = Depends(trade_ctx),
                  session: AsyncSession = Depends(get_async_session)):
    data = await service.map_data(session, user=ctx.user, branch_id=ctx.branch_id,
                                  selected_user=user_id, day=day)
    customers, error = [], ""
    try:
        customers = await onec.customer_locations(ctx.company)
    except onec.OneCError as exc:
        error = str(exc)
    data["customers"] = customers
    data["onec_error"] = error
    return JSONResponse(data)


@router.get("/api/client/{client_id}")
async def api_client(client_id: int, ctx: TradeCtx = Depends(trade_ctx)):
    data = await onec.client_bundle(ctx.company, client_id)
    return JSONResponse(data)


@router.get("/api/client-image")
async def api_client_image(path: str = Query(...), ctx: TradeCtx = Depends(trade_ctx)):
    try:
        content, ctype = await onec.client_image(ctx.company, path)
    except onec.OneCError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return Response(content=content, media_type=ctype,
                    headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"})


@router.get("/api/history")
async def api_history(user_id: int, day: str = "", ctx: TradeCtx = Depends(trade_ctx),
                      session: AsyncSession = Depends(get_async_session)):
    visible = await service.visible_user_ids(session, ctx.user)
    if visible is not None and user_id not in visible:
        raise HTTPException(status_code=403, detail="Bu xodimning yo'li ko'rinmaydi")
    data = await service.map_data(session, user=ctx.user, branch_id=ctx.branch_id,
                                  selected_user=user_id, day=day)
    return JSONResponse({"tracks": data["tracks"], "selected_user": data["selected_user"]})


@router.post("/api/location")
async def api_location(request: Request, ctx: TradeCtx = Depends(trade_ctx),
                       session: AsyncSession = Depends(get_async_session)):
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="JSON kerak")
    try:
        lat = float(body.get("lat"))
        lng = float(body.get("lng"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="lat/lng kerak")
    try:
        await service.save_location(session, ctx.user, lat=lat, lng=lng,
                                    device=body.get("device") or "",
                                    accuracy=float(body.get("accuracy") or 0),
                                    speed=float(body.get("speed") or 0),
                                    bearing=float(body["bearing"]) if body.get("bearing") is not None else None)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True}
