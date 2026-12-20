"""Tashqi savdo paneli — «Markirovka» va «Markirovka chiqim» yo'llari.

Sahifalar (`/trade/marking`, `/trade/marking-output`) + sahifa qayta yuklanmasdan
ishlaydigan JSON API'lar. Yozish huquqi `marking.WRITE_ROLES` da (omborchi,
menejer, direktor, admin); qolganlar faqat ko'radi.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from apps.trade import marking
from apps.trade.auth import TradeCtx, trade_ctx
from apps.trade.routes import _onec_ready, _render
from config.database import get_async_session

router = APIRouter(prefix="/trade", tags=["Tashqi savdo"])


def _date(value: str) -> Optional[date]:
    try:
        return date.fromisoformat((value or "").strip())
    except ValueError:
        return None


def _pid(value) -> Optional[int]:
    try:
        return int(value) if value not in (None, "", "0") else None
    except (TypeError, ValueError):
        return None


def _period_dates(period: str) -> tuple[Optional[date], Optional[date]]:
    today = date.today()
    key = (period or "30d").lower()
    if key == "all":
        return None, None
    if key == "today":
        return today, today
    if key == "7d":
        return today - timedelta(days=6), today
    return today - timedelta(days=29), today


def _require_write(ctx: TradeCtx) -> None:
    if not marking.can_write(ctx.user):
        raise HTTPException(status_code=403, detail="Ruxsat yo‘q — markirovkani omborchi yoki menejer o‘zgartiradi")


def _codes(body: dict) -> list[str]:
    raw = body.get("codes")
    if isinstance(raw, str):
        return marking.codes_from_text(raw)
    return marking.clean_codes(raw or [])


async def _json_body(request: Request) -> dict:
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="JSON kerak")
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="JSON obyekt kerak")
    return body


@router.get("/marking", response_class=HTMLResponse)
async def marking_page(request: Request, status: str = "", q: str = "", page: int = 1,
                       warehouse_id: str = "", ctx: TradeCtx = Depends(trade_ctx),
                       session: AsyncSession = Depends(get_async_session)):
    boot = await marking.list_codes(session, status=status, q=q, page=page, warehouse_id=_pid(warehouse_id))
    return _render(request, "marking.html", ctx, active="marking", boot=boot,
                   can_write=marking.can_write(ctx.user), onec_ready=await _onec_ready(ctx.company))


@router.get("/marking-output", response_class=HTMLResponse)
async def marking_output_page(request: Request, q: str = "", page: int = 1, reason: str = "",
                              period: str = "30d", ctx: TradeCtx = Depends(trade_ctx),
                              session: AsyncSession = Depends(get_async_session)):
    start, end = _period_dates(period)
    stock = await marking.list_codes(session, status="IN_STOCK", q=q, page=page)
    history = await marking.list_codes(session, status="WRITTEN_OFF", reason=reason, page=1,
                                       date_from=start, date_to=end)
    boot = {
        "stock": stock["rows"], "stock_page": stock["page"], "stock_pages": stock["pages"],
        "stock_total": stock["total"], "counts": stock["counts"], "kpis": stock["kpis"],
        "history": history["rows"], "history_page": history["page"], "history_pages": history["pages"],
        "history_total": history["total"], "history_period": period or "30d", "reason": history["reason"],
        "warehouses": stock["warehouses"], "reasons": stock["reasons"], "q": q,
        "periods": [{"key": "today", "label": "Bugun"}, {"key": "7d", "label": "7 kun"},
                    {"key": "30d", "label": "30 kun"}, {"key": "all", "label": "Hammasi"}],
    }
    return _render(request, "marking_output.html", ctx, active="marking-output", boot=boot,
                   can_write=marking.can_write(ctx.user), onec_ready=await _onec_ready(ctx.company))


@router.get("/api/marking")
async def api_marking(status: str = "", q: str = "", page: int = 1, per: int = marking.PER,
                      warehouse_id: str = "", reason: str = "", period: str = "",
                      date_from: str = "", date_to: str = "", ctx: TradeCtx = Depends(trade_ctx),
                      session: AsyncSession = Depends(get_async_session)):
    start, end = _date(date_from), _date(date_to)
    # Davr faqat chiqim tarixida (markirovka reyestrida eski kodlar ham ko'rinadi)
    if not start and not end and period and (status or "").upper() == "WRITTEN_OFF":
        start, end = _period_dates(period)
    data = await marking.list_codes(session, status=status, q=q, page=page, per=per,
                                    warehouse_id=_pid(warehouse_id), reason=reason,
                                    date_from=start, date_to=end)
    data["can_write"] = marking.can_write(ctx.user)
    return JSONResponse(data)


@router.get("/api/marking/warehouses")
async def api_marking_warehouses(ctx: TradeCtx = Depends(trade_ctx),
                                 session: AsyncSession = Depends(get_async_session)):
    return JSONResponse({"warehouses": await marking.warehouses(session)})


@router.get("/api/marking/products")
async def api_marking_products(q: str = "", ctx: TradeCtx = Depends(trade_ctx),
                               session: AsyncSession = Depends(get_async_session)):
    return JSONResponse({"products": await marking.products(session, q=q, limit=20)})


@router.post("/api/marking/receive")
async def api_marking_receive(request: Request, ctx: TradeCtx = Depends(trade_ctx),
                              session: AsyncSession = Depends(get_async_session)):
    _require_write(ctx)
    body = await _json_body(request)
    codes = _codes(body)
    try:
        result = await marking.receive(
            session, codes=codes, user=ctx.user,
            product_id=_pid(body.get("product_id")), gtin=(body.get("gtin") or "").strip()[:50] or None,
            warehouse_id=_pid(body.get("warehouse_id")))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return JSONResponse(result)


@router.post("/api/marking/preview")
async def api_marking_preview(request: Request, ctx: TradeCtx = Depends(trade_ctx),
                              session: AsyncSession = Depends(get_async_session)):
    body = await _json_body(request)
    try:
        return JSONResponse(await marking.preview(session, _codes(body)))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/marking/write-off")
async def api_marking_write_off(request: Request, ctx: TradeCtx = Depends(trade_ctx),
                                session: AsyncSession = Depends(get_async_session)):
    _require_write(ctx)
    body = await _json_body(request)
    try:
        result = await marking.write_off(
            session, user=ctx.user, reason=body.get("reason") or "", note=body.get("note") or "",
            codes=_codes(body), ids=body.get("ids") or [])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return JSONResponse(result)


@router.post("/api/marking/restore")
async def api_marking_restore(request: Request, ctx: TradeCtx = Depends(trade_ctx),
                              session: AsyncSession = Depends(get_async_session)):
    _require_write(ctx)
    body = await _json_body(request)
    try:
        result = await marking.restore(session, user=ctx.user, codes=_codes(body), ids=body.get("ids") or [])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return JSONResponse(result)
