"""Tashqi savdo mobil API — `/api/v1/trade/...` (DISTRIBUTION kompaniyalari).

Mobil ilovalar uchun: panel cookie'si emas, **JWT** (`Authorization: Bearer …`,
`get_current_user_by_token`) yoki API kalit. Kompaniya turi `DISTRIBUTION`
bo'lmasa — 404 (boshqa kompaniyalarga ta'sir yo'q).

Tezlik qoidalari:
  * `GET /bootstrap` — ilova ishga tushganda bitta so'rov: profil, kompaniya, ruxsatlar,
    imkoniyatlar ro'yxati (qolgan endpointlar);
  * 1C javoblari `apps.trade.onec._get` keshidan (Redis/xotira, 45–120 s) olinadi;
  * mustaqil so'rovlar `asyncio.gather` bilan parallel (masalan xarita: lokal + 1C);
  * sahifalash `limit`/`per` yuqori chegarasi bilan, og'ir hisobotlar 1C'dan bir marta;
  * javoblar ixcham JSON (Decimal → son, sana → ISO), ortiqcha ORM maydoni yo'q.

Realtime: `GET /api/v1/realtime/events?since=` va `WS /api/v1/realtime/ws?token=…`
(tokendagi kompaniya oqimi; `trade.location`, `trade.marking`, `trade.photos`, `changed`).
Rasmlar: `/photo-reports/photo/{id}?size=thumb|large` (kuryer) va
`/photo-reports/1c-image?path=` (1C hosti, proksi).
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from apps.company.business import DISTRIBUTION, NASIYASAVDA, normalize
from apps.trade import marking, onec, photo_reports, reports, service
from apps.trade.report_routes import _photo_tab
from apps.trade.routes import _onec_ready
from apps.user.di import get_current_user_by_token
from apps.user.models import User
from config import tenancy
from config.database import get_async_session, get_control_session

router = APIRouter(prefix="/trade", tags=["Tashqi savdo (mobil)"])

FEATURES = ["dashboard", "map", "staff", "devices", "clients", "orders", "finance",
            "sales", "payments", "customers", "warehouse", "marking", "photo_reports",
            "reports"]
TRADE_BUSINESS = (DISTRIBUTION, NASIYASAVDA)


# ------------------------------------------------------------------ yordamchilar
def _iso(value: Any) -> Optional[str]:
    return value.isoformat(timespec="seconds") if value else None


def _num(value: Any) -> float:
    if value is None:
        return 0.0
    if isinstance(value, Decimal):
        return float(value)
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _qty(value: Any) -> float:
    try:
        return round(float(value or 0), 3)
    except (TypeError, ValueError):
        return 0.0


def _role(user: User) -> str:
    return str(getattr(getattr(user, "user_type", None), "value", "") or "")


def _user_name(user: User) -> str:
    return " ".join(x for x in [user.first_name, user.last_name] if x) or user.username


def _date(value: str) -> Optional[date]:
    try:
        return date.fromisoformat((value or "").strip())
    except ValueError:
        return None


def _range(date_from: str, date_to: str, default_days: int = 6) -> tuple[date, date]:
    today = date.today()
    end = _date(date_to) or today
    start = _date(date_from) or (end - timedelta(days=default_days))
    if start > end:
        start = end
    return start, end


def _c1(start: date, end: date) -> tuple[str, str]:
    return start.strftime("%Y%m%d"), end.strftime("%Y%m%d")


async def trade_api_ctx(user: User = Depends(get_current_user_by_token)) -> dict:
    tid = tenancy.effective_tenant_id() or tenancy.current_tenant_id()
    if tid is None:
        raise HTTPException(status_code=404, detail="Kompaniya aniqlanmadi")
    tenant = tenancy.cached_tenants().get(tid)
    if tenant is None:
        tenant = await tenancy.get_tenant(tid)
    company = getattr(user, "company_rel", None)
    btype = normalize(getattr(tenant, "business_type", None)) if tenant else ""
    if btype not in TRADE_BUSINESS and normalize(getattr(company, "business_type", None)) not in TRADE_BUSINESS:
        raise HTTPException(status_code=404, detail="Bu kompaniyada «Tashqi savdo» API si yoqilmagan")
    return {"user": user, "tid": tid, "tenant": tenant, "company": company,
            "branch_id": getattr(user, "branch_id", None)}


CACHE_1C = {"Cache-Control": "private, max-age=30"}     # 1C hisobotlari: 30 s mobil kesh (serverda 45–120 s)


def _ok(data: Any, *, cache: bool = False) -> JSONResponse:
    return JSONResponse(data, headers=CACHE_1C if cache else None)


def _fail(exc: onec.OneCError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=502)


async def _json_body(request: Request) -> dict:
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="JSON kerak")
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="JSON obyekt kerak")
    return body


def _codes(body: dict) -> list[str]:
    raw = body.get("codes")
    if isinstance(raw, str):
        return marking.codes_from_text(raw)
    return marking.clean_codes(raw or [])


def _pid(value: Any) -> Optional[int]:
    try:
        return int(value) if value not in (None, "", "0") else None
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ serializatsiya
def _sale_out(sale, customer_name: Optional[str] = None) -> dict:
    return {
        "id": sale.id, "external_id": sale.external_id,
        "customer": customer_name or "", "customer_id": sale.customer_id,
        "status": str(getattr(getattr(sale, "status", None), "value", sale.status) or ""),
        "total_amount": _num(sale.total_amount), "discount": _num(sale.discount_amount),
        "debt_amount": _num(getattr(sale, "debt_amount", 0)),
        "comment": getattr(sale, "comment", "") or "",
        "created_at": _iso(sale.created_at),
    }


def _tx_out(tx, customer_name: Optional[str] = None) -> dict:
    return {
        "id": tx.id, "customer_id": tx.customer_id, "customer": customer_name or "",
        "type": str(getattr(getattr(tx, "transaction_type", None), "value", tx.transaction_type) or ""),
        "payment_type": tx.payment_type or "", "note": getattr(tx, "note", "") or "",
        "amount": _num(tx.amount), "currency": tx.currency or "UZS",
        "created_at": _iso(tx.created_at),
    }


def _customer_out(c) -> dict:
    return {
        "id": c.id, "name": c.name, "external_id": c.external_id or "",
        "phone": c.phone_number or "", "phone2": getattr(c, "phone_number1", "") or "",
        "card_number": c.card_number or "", "address": c.address or "",
        "balance": _num(c.balance), "bonus_balance": _num(getattr(c, "bonus_balance", 0)),
    }


def _staff_out(rows: list[dict]) -> list[dict]:
    out = []
    for r in rows:
        u, loc = r["user"], r["loc"]
        out.append({
            "id": u.id, "name": r["name"], "role": r["role"],
            "phone": u.phone_number or "", "online": bool(r["online"]),
            "lat": float(loc.latitude) if loc else None,
            "lng": float(loc.longitude) if loc else None,
            "at": _iso(loc.created_at) if loc else None,
            "speed": _num(loc.speed) if loc else None,
            "accuracy": _num(loc.accuracy) if loc else None,
        })
    return out


def _profile_out(ctx: dict, onec_ready: bool) -> dict:
    user = ctx["user"]
    tenant, company = ctx["tenant"], ctx["company"]
    return {
        "user": {"id": user.id, "username": user.username, "name": _user_name(user),
                 "role": _role(user), "phone": user.phone_number or "",
                 "branch_id": ctx["branch_id"]},
        "company": {"id": getattr(company, "id", None), "name": getattr(company, "name", None) or getattr(tenant, "name", "")},
        "role": _role(user),
        "onec_ready": onec_ready,
        "can_write_marking": marking.can_write(user),
        "server_time": _iso(datetime.now()),
    }


# ------------------------------------------------------------------ bootstrap / profil
@router.get("/bootstrap")
async def api_bootstrap(ctx: dict = Depends(trade_api_ctx)):
    """Ilova ishga tushishi uchun bitta so'rov: profil, ruxsatlar, imkoniyatlar."""
    ready = await _onec_ready(ctx["company"])
    data = _profile_out(ctx, ready)
    btype = normalize(getattr(ctx["tenant"], "business_type", None))
    if btype == "":
        btype = normalize(getattr(ctx["company"], "business_type", None))
    data["features"] = FEATURES + (["nasiya"] if btype == NASIYASAVDA else [])
    data["realtime"] = {"events": "/api/v1/realtime/events", "ws": "/api/v1/realtime/ws"}
    data["reports"] = {"marking_reasons": [{"key": k, "label": v} for k, v in marking.REASONS.items()]}
    return JSONResponse(data)


@router.get("/profile")
async def api_profile(ctx: dict = Depends(trade_api_ctx)):
    return JSONResponse(_profile_out(ctx, await _onec_ready(ctx["company"])))


@router.get("/dashboard")
async def api_dashboard(ctx: dict = Depends(trade_api_ctx),
                        session: AsyncSession = Depends(get_async_session)):
    data = await service.dashboard(session, branch_id=ctx["branch_id"],
                                   onec_ready=await _onec_ready(ctx["company"]))
    return JSONResponse({
        "today_sum": _num(data["today_sum"]), "today_count": int(data["today_count"]),
        "month_sum": _num(data["month_sum"]), "month_count": int(data["month_count"]),
        "customers": int(data["customers"]), "debt": _num(data["debt"]), "online": int(data["online"]),
        "onec_ready": bool(data["onec_ready"]),
        "recent": [_sale_out(s, cname) for s, cname in data["recent"]],
    })


# ------------------------------------------------------------------ xarita va GPS
@router.get("/map")
async def api_map(user_id: Optional[int] = None, day: str = "", ctx: dict = Depends(trade_api_ctx),
                  session: AsyncSession = Depends(get_async_session)):
    # Lokal xodimlar va 1C mijoz nuqtalari parallel (1C keshlangan bo'lsa ham tez)
    data, customers, error = await _map_bundle(session, ctx, user_id, day)
    data["customers"] = customers
    data["onec_error"] = error
    return JSONResponse(data)


async def _map_bundle(session: AsyncSession, ctx: dict, user_id: Optional[int], day: str) -> tuple[dict, list, str]:
    async def load_customers() -> tuple[list, str]:
        try:
            return await onec.customer_locations(ctx["company"]), ""
        except onec.OneCError as exc:
            return [], str(exc)

    data, (customers, error) = await asyncio.gather(
        service.map_data(session, user=ctx["user"], branch_id=ctx["branch_id"],
                         selected_user=user_id, day=day),
        load_customers())
    return data, customers, error


@router.get("/staff")
async def api_staff(ctx: dict = Depends(trade_api_ctx),
                    session: AsyncSession = Depends(get_async_session)):
    visible = await service.visible_user_ids(session, ctx["user"])
    rows = await service.staff_rows(session, visible=visible, branch_id=ctx["branch_id"])
    return JSONResponse({"rows": _staff_out(rows)})


@router.post("/location")
async def api_location(request: Request, ctx: dict = Depends(trade_api_ctx),
                       session: AsyncSession = Depends(get_async_session)):
    body = await _json_body(request)
    try:
        lat, lng = float(body.get("lat")), float(body.get("lng"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="lat/lng kerak")
    try:
        await service.save_location(
            session, ctx["user"], lat=lat, lng=lng, device=str(body.get("device") or "")[:100],
            accuracy=_num(body.get("accuracy")), speed=_num(body.get("speed")),
            bearing=_num(body["bearing"]) if body.get("bearing") is not None else None)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True}


# ------------------------------------------------------------------ qurilmalar
@router.get("/devices")
async def api_devices(ctx: dict = Depends(trade_api_ctx),
                      session: AsyncSession = Depends(get_async_session)):
    data = await service.devices_page(session)
    now = datetime.now()
    rows = []
    for d, u in data["rows"]:
        rows.append({
            "id": d.id, "name": d.name, "platform": d.platform or "", "model": d.model or "",
            "os_version": d.os_version or "", "app_version": d.app_version or "",
            "is_active": bool(d.is_active), "last_seen": _iso(d.last_seen),
            "online": bool(d.last_seen and (now - d.last_seen).total_seconds() <= 600),
            "user_id": d.user_id, "user_name": _user_name(u) if u else "",
        })
    return JSONResponse({"online": int(data["online"]), "rows": rows})


# ------------------------------------------------------------------ mijozlar (1C) va akt sverka
@router.get("/clients")
async def api_clients(ctx: dict = Depends(trade_api_ctx)):
    try:
        data = await onec.clients_by_group(ctx["company"])
    except onec.OneCError as exc:
        return _fail(exc)
    groups = reports.clients_groups(data)
    return _ok({"groups": groups, "meta": reports.clients_meta(groups)}, cache=True)


@router.get("/clients/{client_id}/akt-sverka")
async def api_akt_sverka(client_id: int, date_from: str = "", date_to: str = "",
                         valyuta_id: int = 1, ctx: dict = Depends(trade_api_ctx)):
    start, end = _range(date_from, date_to, default_days=30)
    begin, finish = _c1(start, end)
    branch = ctx["branch_id"] or 1
    try:
        data = await onec.akt_sverka(ctx["company"], int(client_id), int(branch), int(valyuta_id), begin, finish)
    except onec.OneCError as exc:
        return _fail(exc)
    docs = reports.akt_rows(data)
    return _ok({"client_id": client_id, "docs": docs, "totals": reports.akt_totals(docs),
                "date_from": start.isoformat(), "date_to": end.isoformat()}, cache=True)


# ------------------------------------------------------------------ buyurtmalar / moliya (1C)
@router.get("/orders")
async def api_orders(date_from: str = "", date_to: str = "", ctx: dict = Depends(trade_api_ctx)):
    start, end = _range(date_from, date_to, default_days=6)
    begin, finish = _c1(start, end)
    try:
        data = await onec.orders(ctx["company"], begin, finish)
    except onec.OneCError as exc:
        return _fail(exc)
    rows = reports.orders_rows(data)
    return _ok({"rows": rows, "count": len(rows), "date_from": start.isoformat(),
                "date_to": end.isoformat()}, cache=True)


@router.get("/finance")
async def api_finance(date_from: str = "", date_to: str = "", ctx: dict = Depends(trade_api_ctx)):
    start, end = _range(date_from, date_to, default_days=30)
    begin, finish = _c1(start, end)
    try:
        data = await onec.orders(ctx["company"], begin, finish)
    except onec.OneCError as exc:
        return _fail(exc)
    rows = reports.orders_rows(data)
    return _ok({"rows": rows, "meta": reports.finance_meta(rows),
                "date_from": start.isoformat(), "date_to": end.isoformat()}, cache=True)


# ------------------------------------------------------------------ lokal: sotuv, to‘lov, mijoz, hisobot, ombor
@router.get("/sales")
async def api_sales(period: str = "today", date_from: str = "", date_to: str = "", q: str = "",
                    page: int = Query(1, ge=1), per: int = Query(50, ge=1, le=200),
                    ctx: dict = Depends(trade_api_ctx),
                    session: AsyncSession = Depends(get_async_session)):
    start, end = service.period_range(period, date_from, date_to)
    data = await service.sales_page(session, start=start, end=end, branch_id=ctx["branch_id"],
                                    q=q, page=page, per=per)
    out: dict[str, Any] = {
        "rows": [_sale_out(s, cname) for s, cname in data["rows"]],
        "total": _num(data["total"]), "count": data["count"], "page": data["page"],
        "pages": data["pages"], "per": data["per"],
    }
    onec_rows: list[dict] = []
    onec_error = ""
    if period in ("today", "week", "month") and ctx["branch_id"]:
        try:
            onec_rows = await onec.sales_by_category(
                ctx["company"], ctx["branch_id"], start.strftime("%Y-%m-%d"), (end - timedelta(days=1)).strftime("%Y-%m-%d"))
        except onec.OneCError as exc:
            onec_error = str(exc)
    out["onec_rows"] = onec_rows
    out["onec_error"] = onec_error
    return JSONResponse(out)


@router.get("/payments")
async def api_payments(period: str = "month", date_from: str = "", date_to: str = "", q: str = "",
                       page: int = Query(1, ge=1), per: int = Query(50, ge=1, le=200),
                       ctx: dict = Depends(trade_api_ctx),
                       session: AsyncSession = Depends(get_async_session)):
    start, end = service.period_range(period, date_from, date_to)
    data = await service.payments_page(session, start=start, end=end, q=q, page=page, per=per)
    return JSONResponse({
        "rows": [_tx_out(t, cname) for t, cname in data["rows"]],
        "total": _num(data["total"]), "count": data["count"], "page": data["page"],
        "pages": data["pages"], "per": data["per"],
    })


@router.get("/customers")
async def api_customers(q: str = "", page: int = Query(1, ge=1), per: int = Query(50, ge=1, le=200),
                        ctx: dict = Depends(trade_api_ctx),
                        session: AsyncSession = Depends(get_async_session)):
    data = await service.customers_page(session, q=q, page=page, per=per)
    return JSONResponse({"rows": [_customer_out(c) for c in data["rows"]], "count": data["count"],
                         "page": data["page"], "pages": data["pages"], "per": data["per"]})


@router.get("/customers/{customer_id}")
async def api_customer(customer_id: int, ctx: dict = Depends(trade_api_ctx),
                       session: AsyncSession = Depends(get_async_session)):
    data = await service.customer_detail(session, customer_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Mijoz topilmadi")
    return JSONResponse({
        "customer": _customer_out(data["customer"]),
        "sales": [_sale_out(s) for s in data["sales"]],
        "transactions": [_tx_out(t) for t in data["transactions"]],
    })


@router.get("/warehouse")
async def api_warehouse(q: str = "", ctx: dict = Depends(trade_api_ctx),
                        session: AsyncSession = Depends(get_async_session)):
    # 1C sozlangan bo'lsa — 1C ombori (Distr ko'rinishi); aks holda lokal qoldiq
    if await _onec_ready(ctx["company"]):
        try:
            data = await onec.products_by_group(ctx["company"])
            groups = reports.warehouse_groups(data)
            if q:
                words = q.lower().split()
                groups = [{**g, "products": [p for p in g["products"] if all(
                    w in (p["name"] + " " + p["articul"] + " " + p["brand"] + " " + p["store"]).lower()
                    for w in words)]} for g in groups]
                groups = [g for g in groups if g["products"]]
            return JSONResponse({"source": "1c", "groups": groups, "meta": reports.warehouse_meta(groups)},
                                headers=CACHE_1C)
        except onec.OneCError:
            pass
    data = await service.warehouse_summary(session, q=q)
    return JSONResponse({
        "source": "local",
        "warehouses": [{"id": w["id"], "name": w["name"], "qty": _qty(w["qty"]), "products": w["products"]}
                       for w in data["warehouses"]],
        "low": [{"name": name, "unit": unit or "", "code": code or "", "qty": _qty(qty), "warehouse": wh}
                for name, unit, code, qty, wh in data["low"]],
    })


@router.get("/reports/client")
async def api_client_report(date_from: str = "", date_to: str = "", ctx: dict = Depends(trade_api_ctx)):
    start, end = _range(date_from, date_to, default_days=30)
    begin, finish = _c1(start, end)
    try:
        data = await onec.report_by_client(ctx["company"], ctx["branch_id"] or 0, begin, finish)
    except onec.OneCError as exc:
        return _fail(exc)
    report = reports.report_by_client(data)
    return _ok({**report, "date_from": start.isoformat(), "date_to": end.isoformat()}, cache=True)


@router.get("/reports/dashboard")
async def api_dashboard_1c(date_from: str = "", date_to: str = "", ctx: dict = Depends(trade_api_ctx)):
    """Bosh sahifa (1C): sotuv kategoriya/agentlar va mijoz hisoboti — parallel."""
    start, end = _range(date_from, date_to, default_days=30)
    iso_begin = start.isoformat()
    iso_end = end.isoformat()
    sales_res, report_res = await asyncio.gather(
        onec.sales_summary(ctx["company"], ctx["branch_id"] or 0, iso_begin, iso_end),
        onec.report_by_client(ctx["company"], ctx["branch_id"] or 0, start.strftime("%Y%m%d"), end.strftime("%Y%m%d")),
        return_exceptions=True)
    for res in (sales_res, report_res):
        if isinstance(res, onec.OneCError):
            return _fail(res)
        if isinstance(res, Exception):
            raise res
    return _ok({"sales": reports.sales_by_category(sales_res),
                "report": reports.report_by_client(report_res),
                "date_from": iso_begin, "date_to": iso_end}, cache=True)


@router.get("/devices/activation")
async def api_activation(ctx: dict = Depends(trade_api_ctx)):
    try:
        data = await onec.activation_requests(ctx["company"])
    except onec.OneCError as exc:
        return _fail(exc)
    rows = reports.activation_rows(data)
    return JSONResponse({"rows": rows, "meta": reports.activation_meta(rows)},
                        headers={"Cache-Control": "no-cache"})


@router.post("/devices/activation")
async def api_activate_device(request: Request, ctx: dict = Depends(trade_api_ctx)):
    _require_marking_write(ctx)
    body = await _json_body(request)
    request_id = str(body.get("id") or "").strip()
    if not request_id:
        raise HTTPException(status_code=400, detail="So‘rov id kerak")
    try:
        await onec.activate_device(ctx["company"], request_id)
    except onec.OneCError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    return JSONResponse({"ok": True, "id": request_id})


@router.get("/reports/summary")
async def api_report_summary(days: int = Query(14, ge=1, le=90), ctx: dict = Depends(trade_api_ctx),
                             session: AsyncSession = Depends(get_async_session)):
    data = await service.reports_data(session, branch_id=ctx["branch_id"], days=days)
    return JSONResponse({
        "daily": [{"day": d["day"], "amount": _num(d["amount"]), "count": d["count"]} for d in data["daily"]],
        "top_products": [{"name": n, "qty": _qty(qty), "amount": _num(amount)}
                         for n, qty, amount in data["top_products"]],
        "top_customers": [{"name": n, "amount": _num(amount), "count": int(cnt or 0)}
                          for n, amount, cnt in data["top_customers"]],
    })


# ------------------------------------------------------------------ markirovka
def _require_marking_write(ctx: dict) -> None:
    if not marking.can_write(ctx["user"]):
        raise HTTPException(status_code=403, detail="Ruxsat yo‘q — markirovkani omborchi yoki menejer o‘zgartiradi")


async def _optional_date(date_from: str, date_to: str, period: str) -> tuple[Optional[date], Optional[date]]:
    start, end = _date(date_from), _date(date_to)
    if not start and not end and period:
        today = date.today()
        key = (period or "").lower()
        if key == "today":
            start = end = today
        elif key == "7d":
            start, end = today - timedelta(days=6), today
        elif key == "30d":
            start, end = today - timedelta(days=29), today
    return start, end


@router.get("/marking")
async def api_marking(status: str = "", q: str = "", page: int = Query(1, ge=1),
                      per: int = Query(50, ge=1, le=200), warehouse_id: str = "", reason: str = "",
                      period: str = "", date_from: str = "", date_to: str = "",
                      ctx: dict = Depends(trade_api_ctx),
                      session: AsyncSession = Depends(get_async_session)):
    start = end = None
    if (status or "").upper() == "WRITTEN_OFF" or date_from or date_to:
        start, end = await _optional_date(date_from, date_to, period or ("30d" if (status or "").upper() == "WRITTEN_OFF" else ""))
    data = await marking.list_codes(session, status=status, q=q, page=page, per=per,
                                    warehouse_id=_pid(warehouse_id), reason=reason,
                                    date_from=start, date_to=end)
    data["can_write"] = marking.can_write(ctx["user"])
    return JSONResponse(data)


@router.get("/marking/marks")
async def api_marking_marks(ctx: dict = Depends(trade_api_ctx)):
    try:
        data = await onec.marks_by_group(ctx["company"])
    except onec.OneCError as exc:
        return _fail(exc)
    groups = reports.marks_groups(data)
    return _ok({"groups": groups, "meta": reports.marks_meta(groups)}, cache=True)


@router.get("/marking/invoice")
async def api_marking_invoice(ctx: dict = Depends(trade_api_ctx)):
    try:
        data = await onec.invoice_marks_by_group(ctx["company"])
    except onec.OneCError as exc:
        return _fail(exc)
    groups = reports.invoice_groups(data)
    return _ok({"groups": groups, "meta": reports.invoice_meta(groups)}, cache=True)


@router.get("/marking/warehouses")
async def api_marking_warehouses(ctx: dict = Depends(trade_api_ctx),
                                 session: AsyncSession = Depends(get_async_session)):
    return JSONResponse({"warehouses": await marking.warehouses(session)})


@router.get("/marking/products")
async def api_marking_products(q: str = "", ctx: dict = Depends(trade_api_ctx),
                               session: AsyncSession = Depends(get_async_session)):
    return JSONResponse({"products": await marking.products(session, q=q, limit=20)})


@router.post("/marking/preview")
async def api_marking_preview(request: Request, ctx: dict = Depends(trade_api_ctx),
                              session: AsyncSession = Depends(get_async_session)):
    body = await _json_body(request)
    try:
        return JSONResponse(await marking.preview(session, _codes(body)))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/marking/receive")
async def api_marking_receive(request: Request, ctx: dict = Depends(trade_api_ctx),
                              session: AsyncSession = Depends(get_async_session)):
    _require_marking_write(ctx)
    body = await _json_body(request)
    try:
        result = await marking.receive(
            session, codes=_codes(body), user=ctx["user"], product_id=_pid(body.get("product_id")),
            gtin=(str(body.get("gtin") or "").strip()[:50] or None), warehouse_id=_pid(body.get("warehouse_id")))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return JSONResponse(result)


@router.post("/marking/write-off")
async def api_marking_write_off(request: Request, ctx: dict = Depends(trade_api_ctx),
                                session: AsyncSession = Depends(get_async_session)):
    _require_marking_write(ctx)
    body = await _json_body(request)
    try:
        result = await marking.write_off(session, user=ctx["user"], reason=body.get("reason") or "",
                                         note=body.get("note") or "", codes=_codes(body), ids=body.get("ids") or [])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return JSONResponse(result)


@router.post("/marking/restore")
async def api_marking_restore(request: Request, ctx: dict = Depends(trade_api_ctx),
                              session: AsyncSession = Depends(get_async_session)):
    _require_marking_write(ctx)
    body = await _json_body(request)
    try:
        result = await marking.restore(session, user=ctx["user"], codes=_codes(body), ids=body.get("ids") or [])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return JSONResponse(result)


# ------------------------------------------------------------------ foto hisobotlar
@router.get("/photo-reports/tabs")
async def api_photo_tabs(tab: str = Query("photos"), date_from: str = "", date_to: str = "",
                         ctx: dict = Depends(trade_api_ctx)):
    start, end = _range(date_from, date_to, default_days=6)
    begin, finish = _c1(start, end)
    try:
        title, rows, _ = await _photo_tab(tab, begin, finish, ctx["company"])
    except onec.OneCError as exc:
        return _fail(exc)
    # Rasm proksisi mobil API manzilida (panel cookie'si emas, JWT)
    for row in rows:
        if row.get("url", "").startswith("/trade/report/1c-image"):
            row["url"] = row["url"].replace("/trade/report/1c-image", "/api/v1/trade/photo-reports/1c-image")
    return _ok({"tab": tab, "title": title, "rows": rows, "count": len(rows),
                "date_from": start.isoformat(), "date_to": end.isoformat()}, cache=True)


@router.get("/photo-reports/delivery")
async def api_photo_delivery(period: str = "7d", date_from: str = "", date_to: str = "",
                             status: str = "", courier: Optional[int] = None, q: str = "",
                             page: int = Query(1, ge=1), per: int = Query(24, ge=1, le=60),
                             ctx: dict = Depends(trade_api_ctx),
                             session: AsyncSession = Depends(get_async_session),
                             control: AsyncSession = Depends(get_control_session)):
    data = await photo_reports.list_page(
        control, session, ctx["user"], ctx["tid"], status=status, period=period, date_from=date_from,
        date_to=date_to, courier=courier, q=q, page=page, per=per)
    # Rasm manzillari mobil API orqali (panel cookie'si kerak emas)
    for row in data["rows"]:
        for photo in row["photos"]:
            photo["url"] = photo["url"].replace("/trade/photo-reports/photo/", "/api/v1/trade/photo-reports/photo/")
            photo["thumb_url"] = photo["thumb_url"].replace("/trade/photo-reports/photo/", "/api/v1/trade/photo-reports/photo/")
    return JSONResponse(data)


@router.get("/photo-reports/photo/{photo_id}")
async def api_photo_bytes(photo_id: int, size: str = Query("large"), ctx: dict = Depends(trade_api_ctx),
                          control: AsyncSession = Depends(get_control_session)):
    try:
        data = await photo_reports.photo_bytes(control, photo_id, ctx["user"], ctx["tid"], size)
    except HTTPException:
        raise
    if not data:
        raise HTTPException(status_code=404, detail="Rasm topilmadi")
    return Response(content=data, media_type="image/webp",
                    headers={"Cache-Control": "private, max-age=86400"})


@router.get("/photo-reports/1c-image")
async def api_1c_image(path: str = Query(...), ctx: dict = Depends(trade_api_ctx)):
    try:
        content, ctype = await onec.client_image(ctx["company"], path)
    except onec.OneCError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return Response(content=content, media_type=ctype,
                    headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"})
