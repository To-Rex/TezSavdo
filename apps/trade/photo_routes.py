"""Tashqi savdo paneli — «Foto hisobotlar» yo'llari (faqat o'qish).

Sahifa (`/trade/photo-reports`) + JSON API + rasm baytlari. Doira: kompaniya va
(filialli xodim uchun) o'z filiali — `apps.telegram_courier.photos` bilan bir xil.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from apps.trade import photo_reports
from apps.trade.auth import TradeCtx, trade_ctx
from apps.trade.routes import _onec_ready, _render
from config import tenancy
from config.database import get_async_session, get_control_session

router = APIRouter(prefix="/trade", tags=["Tashqi savdo"])


def _courier(value: str) -> int | None:
    try:
        return int(value) if (value or "").isdigit() else None
    except (TypeError, ValueError):
        return None


@router.get("/photo-reports", response_class=HTMLResponse)
async def photo_reports_page(request: Request, period: str = "7d", date_from: str = "",
                             date_to: str = "", status: str = "", courier: str = "", q: str = "",
                             page: int = 1, ctx: TradeCtx = Depends(trade_ctx),
                             session: AsyncSession = Depends(get_async_session),
                             control: AsyncSession = Depends(get_control_session)):
    tid_ = tenancy.current_tenant_id()
    boot = await photo_reports.list_page(
        control, session, ctx.user, tid_, status=status, period=period, date_from=date_from,
        date_to=date_to, courier=_courier(courier), q=q, page=page)
    return _render(request, "photo_reports.html", ctx, active="photo-reports", boot=boot,
                   onec_ready=await _onec_ready(ctx.company))


@router.get("/api/photo-reports")
async def api_photo_reports(period: str = "7d", date_from: str = "", date_to: str = "",
                            status: str = "", courier: str = "", q: str = "", page: int = 1,
                            per: int = photo_reports.PER, ctx: TradeCtx = Depends(trade_ctx),
                            session: AsyncSession = Depends(get_async_session),
                            control: AsyncSession = Depends(get_control_session)):
    tid_ = tenancy.current_tenant_id()
    return JSONResponse(await photo_reports.list_page(
        control, session, ctx.user, tid_, status=status, period=period, date_from=date_from,
        date_to=date_to, courier=_courier(courier), q=q, page=page, per=per))


@router.get("/photo-reports/photo/{photo_id}")
async def photo_report_photo(photo_id: int, size: str = Query("large"),
                             ctx: TradeCtx = Depends(trade_ctx),
                             control: AsyncSession = Depends(get_control_session)):
    """Rasm (WEBP). Begona kompaniya / filial / mavjud bo'lmagan rasm — 404."""
    try:
        data = await photo_reports.photo_bytes(control, photo_id, ctx.user,
                                               tenancy.current_tenant_id(), size)
    except HTTPException:
        raise
    if not data:
        raise HTTPException(status_code=404, detail="Rasm topilmadi")
    return Response(content=data, media_type="image/webp",
                    headers={"Cache-Control": "private, max-age=86400"})
