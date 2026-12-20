"""Retail admin — Markirovka va fiskal cheklar (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/marking", response_class=HTMLResponse)
async def marking_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    page = _page(request)
    qp = request.query_params
    status_filter = qp.get("status", "")
    q = qp.get("q", "").strip()
    date_from = _parse_date(qp.get("date_from"))
    date_to = _parse_date(qp.get("date_to"))

    query = select(MarkingCode)
    if _cid(user) is not None:
        query = query.where(
            MarkingCode.sale_id.in_(_scoped_sale_ids_subq(user))
            | MarkingCode.sale_id.is_(None)
        )
    if status_filter:
        query = query.where(MarkingCode.status == status_filter)
    if q:
        query = query.where(MarkingCode.code.ilike(f"%{q}%") | MarkingCode.gtin.ilike(f"%{q}%"))
    if date_from:
        query = query.where(MarkingCode.created_at >= date_from)
    if date_to:
        query = query.where(MarkingCode.created_at < date_to + timedelta(days=1))

    order, sort, direction = _sorting(request, {
        "id": MarkingCode.id, "code": MarkingCode.code, "gtin": MarkingCode.gtin,
        "status": MarkingCode.status, "sold": MarkingCode.sold_at,
        "created": MarkingCode.created_at,
    }, "id")

    total = await _count_query(session, query)
    if _export_requested(qp):
        all_rows = (await session.execute(query.order_by(order).limit(10000))).scalars().all()
        return await _xlsx_response(
            "markirovka.xlsx", ["ID", "Kod", "GTIN", "Holat", "Sotuv", "Sotilgan", "ASL"],
            [[m.id, m.code, m.gtin or "", m.status.value, m.sale_id or "",
              m.sold_at.strftime("%Y-%m-%d %H:%M") if m.sold_at else "",
              "ha" if m.asl_synced else "yo'q"] for m in all_rows],
        )

    rows = (await session.execute(
        query.order_by(order).offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)
    )).scalars().all()
    counts = dict((await session.execute(
        select(MarkingCode.status, func.count(MarkingCode.id)).group_by(MarkingCode.status)
    )).all())
    pids = {m.product_id for m in rows[:PER_PAGE] if m.product_id}       # faqat ko'rinish: «Tovar» ustunida nomi
    product_names = dict((await session.execute(select(Product.id, Product.name).where(Product.id.in_(pids)))).all()) if pids else {}
    return _render(request, "marking.html", user, product_names=product_names,
                   codes=rows[:PER_PAGE], has_next=len(rows) > PER_PAGE, page=page,
                   status_filter=status_filter, q=q, total=total,
                   date_from=qp.get("date_from", ""), date_to=qp.get("date_to", ""),
                   counts={k.value if hasattr(k, "value") else k: v for k, v in counts.items()},
                   statuses=[s.value for s in MarkingCodeStatus],
                   sort=sort, dir=direction, qs=_qs(request))

@router.post("/fiscal/{receipt_id}/requeue")
async def fiscal_requeue(
    receipt_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Rad etilgan (FAILED) fiskal chekni qayta yuborishga qaytarish: yozuv va
    sotuv PENDING bo'ladi, kassa navbatdagi urinishda uni modulga qayta yuboradi.
    Sabab (response) izoh sifatida saqlanadi; hech narsa o'chirilmaydi."""
    if not can_write(user):
        return _redirect("/fiscal", err=READONLY_ERR)
    receipt = (await session.execute(select(FiscalReceipt).where(FiscalReceipt.id == receipt_id))).scalar_one_or_none()
    if receipt is None or receipt.sale_id not in set((await session.execute(
            select(Sale.id).where(Sale.id == receipt.sale_id, Sale.id.in_(_scoped_sale_ids_subq(user))))).scalars().all()):
        return _redirect("/fiscal", err="Fiskal chek topilmadi")
    if receipt.status == FiscalReceiptStatus.SUCCESS:
        return _redirect("/fiscal", err="Bu chek allaqachon fiskallashtirilgan")
    receipt.status = FiscalReceiptStatus.PENDING
    receipt.response = f"requeued by {user.username}; was: {receipt.response or '-'}"[:2000]
    sale = await session.get(Sale, receipt.sale_id)
    if sale is not None:
        sale.fiscal_status = FiscalStatus.PENDING
    await session.commit()
    return _redirect("/fiscal", msg=f"Chek #{receipt.sale_id} qayta yuborishga qaytarildi — kassa navbatdagi urinishda yuboradi")

@router.post("/fiscal/returns/{return_id}/requeue")
async def fiscal_return_requeue(
    return_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Rad etilgan (FAILED) qaytarish chekini qayta yuborishga qaytarish: qaytarish PENDING
    bo'ladi, kassa navbatdagi urinishda uni (asl chek rekvizitlari bilan) modulga qayta
    yuboradi. Sabab izoh sifatida saqlanadi; hech narsa o'chirilmaydi."""
    if not can_write(user):
        return _redirect("/fiscal", err=READONLY_ERR)
    ret = (await session.execute(select(SaleReturn).where(SaleReturn.id == return_id))).scalar_one_or_none()
    if ret is None or (not is_superadmin(user) and ret.sale_id not in set((await session.execute(
            select(Sale.id).where(Sale.id == ret.sale_id, Sale.id.in_(_scoped_sale_ids_subq(user))))).scalars().all())):
        return _redirect("/fiscal", err="Qaytarish topilmadi")
    if ret.fiscal_status == "DONE":
        return _redirect("/fiscal", err="Bu qaytarish cheki allaqachon fiskallashtirilgan")
    ret.fiscal_status = "PENDING"
    ret.fiscal_response = f"requeued by {user.username}; was: {ret.fiscal_response or '-'}"[:2000]
    await session.commit()
    return _redirect("/fiscal", msg=f"Qaytarish {ret.external_id} qayta yuborishga qaytarildi — kassa navbatdagi urinishda yuboradi")

@router.get("/fiscal", response_class=HTMLResponse)
async def fiscal_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    page = _page(request)
    qp = request.query_params
    q = qp.get("q", "").strip()
    status_filter = qp.get("status", "")
    date_from = _parse_date(qp.get("date_from"))
    date_to = _parse_date(qp.get("date_to"))

    query = select(FiscalReceipt)
    if _cid(user) is not None:
        query = query.where(FiscalReceipt.sale_id.in_(_scoped_sale_ids_subq(user)))
    if status_filter:
        query = query.where(FiscalReceipt.status == status_filter)
    if q:
        sale_match = select(Sale.id).where(Sale.external_id.ilike(f"%{q}%"))
        query = query.where(
            FiscalReceipt.fiscal_number.ilike(f"%{q}%") | FiscalReceipt.sale_id.in_(sale_match)
        )
    if date_from:
        query = query.where(FiscalReceipt.created_at >= date_from)
    if date_to:
        query = query.where(FiscalReceipt.created_at < date_to + timedelta(days=1))

    order, sort, direction = _sorting(request, {
        "id": FiscalReceipt.id, "sale": FiscalReceipt.sale_id,
        "number": FiscalReceipt.fiscal_number, "status": FiscalReceipt.status,
        "attempts": FiscalReceipt.attempts, "created": FiscalReceipt.created_at,
    }, "id")

    total = await _count_query(session, query)
    if _export_requested(qp):
        all_rows = (await session.execute(query.order_by(order).limit(10000))).scalars().all()
        return await _xlsx_response(
            "fiskal.xlsx", ["ID", "Sotuv", "Fiskal raqam", "Holat", "Urinishlar", "Vaqt"],
            [[f.id, f.sale_id, f.fiscal_number or "", f.status.value, f.attempts,
              f.created_at.strftime("%Y-%m-%d %H:%M") if f.created_at else ""]
             for f in all_rows],
        )

    rows = (await session.execute(
        query.order_by(order).offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)
    )).scalars().all()
    # Qaytarish cheklari — fiskal modul bor filiallarda; sotuvlar kabi rad etilgani qayta yuboriladi.
    rq = select(SaleReturn).where(SaleReturn.fiscal_status != "NOT_REQUIRED", SaleReturn.deleted_at.is_(None))
    if not is_superadmin(user):
        rq = rq.where(SaleReturn.sale_id.in_(_scoped_sale_ids_subq(user)))
    returns = (await session.execute(rq.order_by(SaleReturn.id.desc()).limit(100))).scalars().all()
    # Faqat ko'rinish uchun: holatlar bo'yicha son (filtrsiz, kompaniya doirasida) — «hammasi joyidami» satri
    cq = select(FiscalReceipt.status, func.count(FiscalReceipt.id))
    if _cid(user) is not None:
        cq = cq.where(FiscalReceipt.sale_id.in_(_scoped_sale_ids_subq(user)))
    counts = {k.value if hasattr(k, "value") else k: v
              for k, v in (await session.execute(cq.group_by(FiscalReceipt.status))).all()}
    return _render(request, "fiscal.html", user, counts=counts,
                   receipts=rows[:PER_PAGE], has_next=len(rows) > PER_PAGE, page=page, returns=returns,
                   q=q, status_filter=status_filter, total=total,
                   date_from=qp.get("date_from", ""), date_to=qp.get("date_to", ""),
                   statuses=[st.value for st in FiscalReceiptStatus],
                   sort=sort, dir=direction, qs=_qs(request))

__all__ = ['marking_page', 'fiscal_requeue', 'fiscal_return_requeue', 'fiscal_page']
