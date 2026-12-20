"""Retail admin — Qoldiq analizi (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/analysis", response_class=HTMLResponse)
async def analysis_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Qoldiq analizi: shablon (docs/qoldiqshablon.xlsx) shaklidagi faylni yuklash
    va avvalgi analizlar ro'yxati."""
    rows = (await session.execute(
        _scope_by_company(select(StockAnalysis).where(StockAnalysis.deleted_at.is_(None)), StockAnalysis, user)
        .order_by(StockAnalysis.id.desc()).limit(100)
    )).scalars().all()
    analyses = []
    for a in rows:
        try:
            summary = json.loads(a.summary or "{}")
        except ValueError:
            summary = {}
        analyses.append((a, summary))
    warehouses = await _warehouses_for_admin(session, user)
    return _render(request, "analysis.html", user, analyses=analyses, warehouses=warehouses,
                   kind_labels=stock_analysis.KIND_LABELS, headers=list(stock_analysis.HEADERS),
                   server_now=datetime.now())

@router.get("/analysis/template")
async def analysis_template(user: User = Depends(get_admin_user)):
    """Shablonning o'zi — to'ldirib qaytarish uchun."""
    path = ANALYSIS_TEMPLATE
    if not os.path.exists(path):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "docs", "qoldiqshablon.xlsx")
    if not os.path.exists(path):
        return _redirect("/analysis", err="Shablon fayli topilmadi")
    return FileResponse(path, filename="qoldiqshablon.xlsx",
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

@router.post("/analysis/upload")
async def analysis_upload(
    request: Request,
    file: UploadFile = File(...),
    warehouse_id: str = Form(""),
    note: str = Form(""),
    counted_at: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Faylni o'qib, baza bilan solishtirib, natijani saqlaydi (hech qanday
    tovar/qoldiq o'zgarmaydi — faqat analiz yoziladi)."""
    counted = None
    if counted_at.strip():
        try:
            counted = datetime.strptime(counted_at.strip()[:16], "%Y-%m-%dT%H:%M")
        except ValueError:
            return _redirect("/analysis", err="Sanoq vaqti noto'g'ri")
    data = await file.read()
    if not data:
        return _redirect("/analysis", err="Fayl tanlanmagan yoki bo'sh")
    if len(data) > ANALYSIS_MAX_BYTES:
        return _redirect("/analysis", err="Fayl juda katta (30 MB gacha)")
    wh = None
    if warehouse_id.strip().isdigit():
        wh = (await session.execute(
            select(Warehouse).where(Warehouse.id == int(warehouse_id), Warehouse.deleted_at.is_(None))
        )).scalar_one_or_none()
        if wh is None or not _company_ok(user, wh.company_id):
            return _redirect("/analysis", err="Ombor topilmadi")
    try:
        head = await stock_analysis.run_analysis(
            session, data, file_name=file.filename or "qoldiq.xlsx", company_id=_cid(user),
            warehouse_id=wh.id if wh else None, warehouse_name=wh.name if wh else None,
            user_id=user.id, user_name=_admin_display_name(user), counted_at=counted,
        )
    except ValueError as e:
        return _redirect("/analysis", err=f"Fayl tahlil qilinmadi: {str(e)[:200]}")
    except Exception as e:  # noqa: BLE001 — buzilgan fayl yoki baza xatosi
        return _redirect("/analysis", err=f"Analiz bajarilmadi: {str(e)[:150]}")
    if note.strip():
        head.note = note.strip()[:300]
        await session.commit()
    return _redirect(f"/analysis/{head.id}", msg=f"Analiz tayyor: {head.rows_total} ta qator solishtirildi")

@router.get("/analysis/{analysis_id}/rows/{row_id}", response_class=HTMLResponse)
async def analysis_trace_page(
    analysis_id: int,
    row_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Farqni izlash: tovarning ombor harakatlari jurnali, sanoq vaqtidagi
    haqiqiy farq, sabab nomzodlari va tushuntirilmagan qoldiq."""
    head = await session.get(StockAnalysis, analysis_id)
    if head is None or head.deleted_at is not None or not _company_ok(user, head.company_id):
        return _redirect("/analysis", err="Analiz topilmadi")
    row = await session.get(StockAnalysisRow, row_id)
    if row is None or row.analysis_id != head.id:
        return _redirect(f"/analysis/{head.id}", err="Qator topilmadi")
    try:
        days = int(request.query_params.get("days", "30"))
    except ValueError:
        days = 30
    t = await stock_trace.trace(session, head, row, days)
    return _render(request, "analysis_trace.html", user, a=head, row=_analysis_row_view(row), t=t,
                   kind_labels=stock_analysis.KIND_LABELS, days_choices=stock_trace.DAYS_CHOICES,
                   flag_labels=stock_trace.FLAG_LABELS)

@router.get("/analysis/{analysis_id}", response_class=HTMLResponse)
async def analysis_detail(
    analysis_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    head = await session.get(StockAnalysis, analysis_id)
    if head is None or head.deleted_at is not None or not _company_ok(user, head.company_id):
        return _redirect("/analysis", err="Analiz topilmadi")
    try:
        summary = json.loads(head.summary or "{}")
    except ValueError:
        summary = {}
    qp = request.query_params
    page = _page(request)
    kind = qp.get("kind", "")
    issue = qp.get("issue", "")
    q = qp.get("q", "").strip()
    query = select(StockAnalysisRow).where(StockAnalysisRow.analysis_id == head.id)
    if kind in stock_analysis.KIND_LABELS:
        query = query.where(StockAnalysisRow.kind == kind)
    if issue in stock_analysis.ISSUE_LABELS:
        query = query.where(StockAnalysisRow.issues.contains(f'"{issue}"'))
    if q:
        like = f"%{q}%"
        query = query.where(or_(StockAnalysisRow.name.ilike(like), StockAnalysisRow.code.ilike(like),
                                StockAnalysisRow.data.ilike(like)))
    order, sort, direction = _sorting(request, {
        "value": func.coalesce(func.abs(StockAnalysisRow.diff_value), -1),
        "diff": func.coalesce(func.abs(StockAnalysisRow.diff), -1),
        "name": StockAnalysisRow.name, "code": StockAnalysisRow.code, "row": StockAnalysisRow.row_no,
        "file_qty": StockAnalysisRow.file_qty, "db_qty": StockAnalysisRow.db_qty,
    }, "value")
    total = await _count_query(session, query)
    if _export_requested(qp):
        export = (await session.execute(query.order_by(order, StockAnalysisRow.id).limit(50000))).scalars().all()
        table_rows = []
        for r in export:
            v = _analysis_row_view(r)
            table_rows.append([r.row_no or "", r.code or "", r.name, stock_analysis.KIND_LABELS.get(r.kind, r.kind),
                             r.match_by or "", r.product_id or "",
                             stock_analysis._json(r.file_qty) if r.file_qty is not None else "",
                             stock_analysis._json(r.db_qty) if r.db_qty is not None else "",
                             stock_analysis._json(r.diff) if r.diff is not None else "",
                             r.diff_value if r.diff_value is not None else "",
                             r.file_price if r.file_price is not None else "", r.db_price if r.db_price is not None else "",
                             r.file_cost if r.file_cost is not None else "", r.db_cost if r.db_cost is not None else "",
                             "; ".join(v["issue_labels"])])
        return await _xlsx_response(f"qoldiq-analiz-{head.id}.xlsx",
                             ["Qator", "Kod", "Tovar", "Holat", "Topildi", "Tovar ID", "Fayl qoldiq", "Baza qoldiq",
                              "Farq", "Farq qiymati", "Fayl narxi", "Baza narxi", "Fayl tannarx", "Baza tannarx", "Muammolar"],
                             table_rows)
    rows = (await session.execute(
        query.order_by(order, StockAnalysisRow.id).offset((page - 1) * ANALYSIS_PER_PAGE).limit(ANALYSIS_PER_PAGE + 1)
    )).scalars().all()
    views = [_analysis_row_view(r) for r in rows[:ANALYSIS_PER_PAGE]]
    return _render(request, "analysis_detail.html", user, a=head, s=summary, rows=views,
                   has_next=len(rows) > ANALYSIS_PER_PAGE, page=page, total=total,
                   kind=kind, issue=issue, q=q, sort=sort, dir=direction, qs=_qs(request),
                   kind_labels=stock_analysis.KIND_LABELS, issue_labels=stock_analysis.ISSUE_LABELS)

__all__ = ['analysis_page', 'analysis_template', 'analysis_upload', 'analysis_trace_page', 'analysis_detail']
