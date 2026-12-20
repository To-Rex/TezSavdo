"""Tashqi savdo paneli — Distr hisobotlari (1C) uchun JSON API va Excel.

Sahifalar (`/trade/marking`, `/trade/marking-output`, `/trade/photo-reports`) 1C
ma'lumotini shu yerdan oladi; server 1C'ga faqat `apps.trade.onec` ruxsat etgan
yo'llar bilan, kompaniya login/paroli bilan murojaat qiladi (brauzerga chiqmaydi).
Eksport — xlsx (`table_export`), rasm — `/trade/report/1c-image` proksisi.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response

from fastapi.responses import HTMLResponse

from apps.retail_admin import table_export
from apps.trade import marking, onec, reports
from apps.trade.auth import TradeCtx, trade_ctx
from apps.trade.routes import _onec_ready, _render

router = APIRouter(prefix="/trade", tags=["Tashqi savdo"])


@router.get("/finance", response_class=HTMLResponse)
async def finance_page(request: Request, ctx: TradeCtx = Depends(trade_ctx)):
    return _render(request, "finance.html", ctx, active="finance",
                   onec_ready=await _onec_ready(ctx.company))


def _fail(exc: onec.OneCError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=502)


def _range(date_from: str, date_to: str, days_back: int = 6) -> tuple[str, str]:
    today = datetime.now()
    end = reports.date_param(date_to) or today.strftime("%Y%m%d")
    start = reports.date_param(date_from) or (today - timedelta(days=days_back)).strftime("%Y%m%d")
    return start, end


async def _xlsx(filename: str, header: list, rows: list, sheet: str = "") -> Response:
    name = table_export.xlsx_name(filename)
    content = await run_in_threadpool(table_export.build_workbook, header, rows, sheet or name[:-5])
    return Response(content=content, media_type=table_export.XLSX_MEDIA_TYPE,
                    headers={"Content-Disposition": table_export.content_disposition(name)})


# ------------------------------------------------------------------ markirovka
@router.get("/api/report/marks")
async def api_marks(ctx: TradeCtx = Depends(trade_ctx)):
    try:
        data = await onec.marks_by_group(ctx.company)
    except onec.OneCError as exc:
        return _fail(exc)
    groups = reports.marks_groups(data)
    return JSONResponse({"groups": groups, "meta": reports.marks_meta(groups)})


@router.get("/report/marks.xlsx")
async def export_marks(ctx: TradeCtx = Depends(trade_ctx)):
    try:
        data = await onec.marks_by_group(ctx.company)
    except onec.OneCError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    header, rows = reports.marks_export(reports.marks_groups(data))
    return await _xlsx("markirovka", header, rows, "Markirovka")


# ------------------------------------------------------------------ chiqim (faktura)
@router.get("/api/report/invoice-marks")
async def api_invoice_marks(ctx: TradeCtx = Depends(trade_ctx)):
    try:
        data = await onec.invoice_marks_by_group(ctx.company)
    except onec.OneCError as exc:
        return _fail(exc)
    groups = reports.invoice_groups(data)
    return JSONResponse({"groups": groups, "meta": reports.invoice_meta(groups)})


@router.get("/report/invoice-marks.xlsx")
async def export_invoice_marks(ctx: TradeCtx = Depends(trade_ctx)):
    try:
        data = await onec.invoice_marks_by_group(ctx.company)
    except onec.OneCError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    header, rows = reports.invoice_export(reports.invoice_groups(data))
    return await _xlsx("markirovka_chiqim", header, rows, "Chiqim")


# ------------------------------------------------------------------ foto hisobot
async def _photo_tab(tab: str, begin: str, end: str, company) -> tuple[str, list, list]:
    """tab → (sarlavha, normallashtirilgan qatorlar, eksport qatorlari)."""
    tab = (tab or "photos").lower()
    if tab == "orders":
        rows = reports.orders_rows(await onec.orders(company, begin, end))
        return "Buyurtmalar", rows, reports.orders_export(rows)
    if tab == "rejected":
        rows = reports.rejects_rows(await onec.rejects_all(company, begin, end))
        return "Rad etilganlar", rows, reports.rejects_export(rows)
    if tab == "payments":
        rows = reports.payments_rows(await onec.payments_all(company, begin, end))
        return "To‘lovlar", rows, reports.payments_export(rows)
    rows = reports.photos_rows(company, await onec.photo_reports(company, begin, end))
    return "Rasmlar", rows, reports.photos_export(rows)


@router.get("/api/report/photos")
async def api_photo_tab(tab: str = Query("photos"), date_from: str = "", date_to: str = "",
                        ctx: TradeCtx = Depends(trade_ctx)):
    begin, end = _range(date_from, date_to)
    try:
        title, rows, _ = await _photo_tab(tab, begin, end, ctx.company)
    except onec.OneCError as exc:
        return _fail(exc)
    return JSONResponse({"tab": tab, "title": title, "rows": rows, "count": len(rows),
                         "date_begin": begin, "date_end": end})


@router.get("/report/photos.xlsx")
async def export_photo_tab(tab: str = Query("photos"), date_from: str = "", date_to: str = "",
                           ctx: TradeCtx = Depends(trade_ctx)):
    begin, end = _range(date_from, date_to)
    try:
        title, _, (header, rows) = await _photo_tab(tab, begin, end, ctx.company)
    except onec.OneCError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    return await _xlsx(f"foto_{tab}", header, rows, title[:31])


@router.get("/report/1c-image")
async def image(path: str = Query(...), ctx: TradeCtx = Depends(trade_ctx)):
    """1C fotohisobot rasmi — faqat kompaniyaning 1C hostidagi yo'l (Basic auth serverda)."""
    try:
        content, ctype = await onec.client_image(ctx.company, path)
    except onec.OneCError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return Response(content=content, media_type=ctype,
                    headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"})


# ------------------------------------------------------------------ mijozlar va akt sverka
@router.get("/api/report/clients")
async def api_clients(ctx: TradeCtx = Depends(trade_ctx)):
    try:
        data = await onec.clients_by_group(ctx.company)
    except onec.OneCError as exc:
        return _fail(exc)
    groups = reports.clients_groups(data)
    return JSONResponse({"groups": groups, "meta": reports.clients_meta(groups)})


@router.get("/report/clients.xlsx")
async def export_clients(ctx: TradeCtx = Depends(trade_ctx)):
    try:
        data = await onec.clients_by_group(ctx.company)
    except onec.OneCError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    header, rows = reports.clients_export(reports.clients_groups(data))
    return await _xlsx("mijozlar", header, rows, "Mijozlar")


@router.get("/api/report/akt-sverka")
async def api_akt_sverka(client_id: int = Query(...), date_from: str = "", date_to: str = "",
                         branch_id: int | None = None, valyuta_id: int = 1,
                         ctx: TradeCtx = Depends(trade_ctx)):
    begin, end = _range(date_from, date_to)
    branch = branch_id if branch_id is not None else (ctx.branch_id or 1)
    try:
        data = await onec.akt_sverka(ctx.company, int(client_id), int(branch), int(valyuta_id), begin, end)
    except onec.OneCError as exc:
        return _fail(exc)
    docs = reports.akt_rows(data)
    return JSONResponse({"docs": docs, "totals": reports.akt_totals(docs),
                         "date_begin": begin, "date_end": end, "branch_id": branch})


@router.get("/report/akt-sverka.xlsx")
async def export_akt_sverka(client_id: int = Query(...), date_from: str = "", date_to: str = "",
                            branch_id: int | None = None, valyuta_id: int = 1,
                            ctx: TradeCtx = Depends(trade_ctx)):
    begin, end = _range(date_from, date_to)
    branch = branch_id if branch_id is not None else (ctx.branch_id or 1)
    try:
        data = await onec.akt_sverka(ctx.company, int(client_id), int(branch), int(valyuta_id), begin, end)
    except onec.OneCError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    header, rows = reports.akt_export(reports.akt_rows(data))
    return await _xlsx(f"akt_sverka_{client_id}", header, rows, "Akt sverka")


# ------------------------------------------------------------------ ombor (1C)
@router.get("/api/report/warehouse")
async def api_warehouse(ctx: TradeCtx = Depends(trade_ctx)):
    try:
        data = await onec.products_by_group(ctx.company)
    except onec.OneCError as exc:
        return _fail(exc)
    groups = reports.warehouse_groups(data)
    return JSONResponse({"groups": groups, "meta": reports.warehouse_meta(groups)})


@router.get("/report/warehouse.xlsx")
async def export_warehouse(ctx: TradeCtx = Depends(trade_ctx)):
    try:
        data = await onec.products_by_group(ctx.company)
    except onec.OneCError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    header, rows = reports.warehouse_export(reports.warehouse_groups(data))
    return await _xlsx("ombor", header, rows, "Ombor")


# ------------------------------------------------------------------ hisobot (agent → guruh → mijoz)
@router.get("/api/report/client-report")
async def api_client_report(date_from: str = "", date_to: str = "", branch_id: int | None = None,
                            ctx: TradeCtx = Depends(trade_ctx)):
    begin, end = _range(date_from, date_to)
    branch = branch_id if branch_id is not None else (ctx.branch_id or 0)
    try:
        data = await onec.report_by_client(ctx.company, int(branch), begin, end)
    except onec.OneCError as exc:
        return _fail(exc)
    report = reports.report_by_client(data)
    return JSONResponse({**report, "date_begin": begin, "date_end": end, "branch_id": branch})


@router.get("/report/client-report.xlsx")
async def export_client_report(date_from: str = "", date_to: str = "", branch_id: int | None = None,
                               ctx: TradeCtx = Depends(trade_ctx)):
    begin, end = _range(date_from, date_to)
    branch = branch_id if branch_id is not None else (ctx.branch_id or 0)
    try:
        data = await onec.report_by_client(ctx.company, int(branch), begin, end)
    except onec.OneCError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    header, rows = reports.report_export(reports.report_by_client(data))
    return await _xlsx("hisobot_mijoz", header, rows, "Hisobot")


# ------------------------------------------------------------------ moliya (1C buyurtmalar)
@router.get("/api/report/finance")
async def api_finance(date_from: str = "", date_to: str = "", ctx: TradeCtx = Depends(trade_ctx)):
    begin, end = _range(date_from, date_to)
    try:
        data = await onec.orders(ctx.company, begin, end)
    except onec.OneCError as exc:
        return _fail(exc)
    rows = reports.orders_rows(data)
    return JSONResponse({"rows": rows, "meta": reports.finance_meta(rows),
                         "date_begin": begin, "date_end": end})


@router.get("/report/finance.xlsx")
async def export_finance(date_from: str = "", date_to: str = "", ctx: TradeCtx = Depends(trade_ctx)):
    begin, end = _range(date_from, date_to)
    try:
        data = await onec.orders(ctx.company, begin, end)
    except onec.OneCError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    header, rows = reports.finance_export(reports.orders_rows(data))
    return await _xlsx("moliya", header, rows, "Moliya")


# ------------------------------------------------------------------ bosh sahifa (1C)
@router.get("/api/report/dashboard")
async def api_dashboard_1c(date_from: str = "", date_to: str = "", ctx: TradeCtx = Depends(trade_ctx)):
    """Bosh sahifa: sotuv (kategoriya + agentlar) va mijoz hisoboti — parallel, 1C keshidan."""
    begin, end = _range(date_from, date_to, days_back=29)
    iso_begin = f"{begin[:4]}-{begin[4:6]}-{begin[6:]}"
    iso_end = f"{end[:4]}-{end[4:6]}-{end[6:]}"
    branch = ctx.branch_id or 0
    sales_res, report_res = await asyncio.gather(
        onec.sales_summary(ctx.company, branch, iso_begin, iso_end),
        onec.report_by_client(ctx.company, branch, begin, end),
        return_exceptions=True)
    for res in (sales_res, report_res):
        if isinstance(res, onec.OneCError):
            return _fail(res)
        if isinstance(res, Exception):
            raise res
    return JSONResponse({
        "sales": reports.sales_by_category(sales_res),
        "report": reports.report_by_client(report_res),
        "date_from": iso_begin, "date_to": iso_end,
    }, headers={"Cache-Control": "private, max-age=30"})


# ------------------------------------------------------------------ qurilma faollashtirish (1C)
@router.get("/api/report/activation")
async def api_activation(ctx: TradeCtx = Depends(trade_ctx)):
    try:
        data = await onec.activation_requests(ctx.company)
    except onec.OneCError as exc:
        return _fail(exc)
    rows = reports.activation_rows(data)
    return JSONResponse({"rows": rows, "meta": reports.activation_meta(rows)},
                        headers={"Cache-Control": "no-store"})


@router.post("/report/activation")
async def api_activate_device(request: Request, ctx: TradeCtx = Depends(trade_ctx)):
    if not marking.can_write(ctx.user):
        raise HTTPException(status_code=403, detail="Ruxsat yo‘q — qurilmani omborchi yoki menejer tasdiqlaydi")
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="JSON kerak")
    request_id = str((body or {}).get("id") or "").strip()
    if not request_id:
        raise HTTPException(status_code=400, detail="So‘rov id kerak")
    try:
        await onec.activate_device(ctx.company, request_id)
    except onec.OneCError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    return JSONResponse({"ok": True, "id": request_id})
