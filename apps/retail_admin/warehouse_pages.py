"""Retail admin — Omborlar va qoldiqlar (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/warehouses", response_class=HTMLResponse)
async def warehouses_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    qp = request.query_params
    q = qp.get("q", "").strip()
    branch_filter = qp.get("branch", "")

    order_by, sort, direction = _sorting(request, {
        "id": Warehouse.id, "name": Warehouse.name,
        "external_id": Warehouse.external_id, "branch": Warehouse.branch_id,
    }, "id", "asc")

    query = _scope_by_company(
        select(Warehouse).where(Warehouse.deleted_at.is_(None)), Warehouse, user
    ).order_by(order_by)
    if branch_filter:
        if branch_filter == "none":
            query = query.where(Warehouse.branch_id.is_(None))
        elif branch_filter.isdigit():
            query = query.where(Warehouse.branch_id == int(branch_filter))
    if q:
        query = query.where(
            Warehouse.name.ilike(f"%{q}%") | Warehouse.external_id.ilike(f"%{q}%")
        )

    warehouses = (await session.execute(query)).scalars().all()
    branches = await _branches_for(session, user)
    branch_names = dict((await session.execute(select(Branch.id, Branch.name))).all())
    branch_count = len({w.branch_id for w in warehouses if w.branch_id is not None})
    main_count = sum(1 for w in warehouses if w.is_main)
    orphan_count = sum(1 for w in warehouses if w.branch_id is None)

    if _export_requested(qp):
        return await _xlsx_response(
            "warehouses.xlsx", ["ID", "Nomi", "1C kodi", "Filial"],
            [[w.id, w.name, w.external_id or "", branch_names.get(w.branch_id, "")]
             for w in warehouses],
        )

    return _render(request, "warehouses.html", user, warehouses=warehouses,
                   branches=branches, branch_names=branch_names,
                   branch_count=branch_count, main_count=main_count,
                   orphan_count=orphan_count,
                   q=q, branch_filter=branch_filter, sort=sort, dir=direction,
                   qs=_qs(request))

@router.get("/warehouses/stock-summary.json")
async def warehouses_stock_summary_json(
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Ro'yxat yuklangandan KEYIN chaqiriladigan yengil agregat: har ombor
    bo'yicha umumiy hajm (kg + dona, hammasi), tarozi/dona kesimi va tovarlar
    soni. Bir dona GROUP BY so'rov — omborlar sahifasining birinchi yuklanishiga
    ta'sir qilmaydi."""
    qty_all = func.coalesce(func.sum(Stock.quantity), 0)
    qty_weighted = func.coalesce(func.sum(
        case((Product.is_weighted, Stock.quantity), else_=0)), 0)
    qty_piece = func.coalesce(func.sum(
        case((~Product.is_weighted, Stock.quantity), else_=0)), 0)
    stmt = (
        select(
            Stock.warehouse_id,
            func.count(Stock.id),
            func.count(case((Stock.quantity > 0, 1))),
            qty_all,
            qty_weighted,
            qty_piece,
        )
        .select_from(Stock)
        .join(Product, Product.id == Stock.product_id)
        .join(Warehouse, Warehouse.id == Stock.warehouse_id)
        .where(Warehouse.deleted_at.is_(None))
        .group_by(Stock.warehouse_id)
        .order_by(Stock.warehouse_id)
    )
    stmt = _scope_by_company(stmt, Warehouse, user)
    items = {}
    total_products = total_qty = total_weighted = total_piece = 0.0
    total_warehouses = 0
    for wid, products, in_stock, qty, weighted, piece in (await session.execute(stmt)).all():
        item = {
            "products": int(products or 0),
            "in_stock": int(in_stock or 0),
            "qty_all": float(qty or 0),
            "qty_weighted": float(weighted or 0),
            "qty_piece": float(piece or 0),
        }
        items[str(wid)] = item
        total_warehouses += 1
        total_products += item["products"]
        total_qty += item["qty_all"]
        total_weighted += item["qty_weighted"]
        total_piece += item["qty_piece"]
    return JSONResponse({
        "items": items,
        "totals": {
            "warehouses": total_warehouses,
            "products": total_products,
            "qty_all": total_qty,
            "qty_weighted": total_weighted,
            "qty_piece": total_piece,
        },
    })

@router.post("/warehouses/create")
async def warehouse_create(
    name: str = Form(...),
    branch_id: str = Form(""),
    external_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/warehouses", err=READONLY_ERR)
    session.add(Warehouse(
        name=name.strip(),
        branch_id=int(branch_id) if branch_id else user.branch_id,
        external_id=external_id.strip() or None,
        company_id=user.company_id,
    ))
    await session.commit()
    return _redirect("/warehouses", msg="Ombor qo'shildi")

@router.get("/warehouses/{warehouse_id}/quick.json")
async def warehouse_quick_json(
    warehouse_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Ro'yxatdagi karta bosilganda ochiladigan batafsil oyna uchun ma'lumot.

    Ro'yxat yuklanishida bu so'rov chaqirilmaydi: faqat foydalanuvchi aniq
    omborni ochganda bir marta hisoblanadi. Qoldiq statistikasi mavjud
    `_warehouse_summary` bilan bir xil, qo'shimcha ravishda top tovarlar va
    so'nggi harakatlar qaytariladi.
    """
    warehouse = (await session.execute(
        select(Warehouse).where(Warehouse.id == warehouse_id)
    )).scalar_one_or_none()
    if not warehouse or warehouse.deleted_at is not None or not _company_ok(user, warehouse.company_id):
        return JSONResponse({"error": "Ombor topilmadi"}, status_code=404)

    summary = await _warehouse_summary(session, warehouse)
    branch_name = None
    if warehouse.branch_id:
        branch_name = (await session.execute(
            select(Branch.name).where(Branch.id == warehouse.branch_id)
        )).scalar_one_or_none()

    top_rows = (await session.execute(
        select(Product.id, Product.name, Product.sku, Product.external_id,
               Product.unit, Product.is_weighted, Stock.quantity)
        .select_from(Stock)
        .join(Product, Product.id == Stock.product_id)
        .where(Stock.warehouse_id == warehouse_id, Stock.quantity > 0)
        .order_by(Stock.quantity.desc(), Product.name)
        .limit(6)
    )).all()

    move_rows = (await session.execute(
        select(StockMovement, Product.name, Product.unit)
        .join(Product, Product.id == StockMovement.product_id)
        .where(
            StockMovement.warehouse_id == warehouse_id,
            StockMovement.deleted_at.is_(None),
        )
        .order_by(StockMovement.id.desc())
        .limit(6)
    )).all()

    def _dt(value):
        return value.strftime("%d.%m.%Y %H:%M") if value else None

    return JSONResponse({
        "warehouse": {
            "id": warehouse.id,
            "name": warehouse.name,
            "external_id": warehouse.external_id,
            "branch_id": warehouse.branch_id,
            "branch": branch_name,
            "is_main": bool(warehouse.is_main),
            "created_at": _dt(warehouse.created_at),
        },
        "summary": {
            "products": int(summary["products"] or 0),
            "in_stock": int(summary["in_stock"] or 0),
            "out_of_stock": int(summary["out_of_stock"] or 0),
            "negative": int(summary["negative"] or 0),
            "qty_all": float(summary["qty_all"] or 0),
            "qty_pos": float(summary["qty_pos"] or 0),
            "qty_neg": float(summary["qty_neg"] or 0),
            "qty_weighted": float(summary["qty_weighted"] or 0),
            "qty_piece": float(summary["qty_piece"] or 0),
            "stock_value": float(summary["stock_value"] or 0),
            "unpriced": int(summary["unpriced"] or 0),
            "units": [
                {"unit": unit or "—", "count": int(count or 0), "qty": float(qty or 0)}
                for unit, count, qty in summary["units"]
            ],
            "categories": [
                {"name": name, "count": int(count or 0), "qty": float(qty or 0),
                 "in_stock": int(in_stock or 0)}
                for name, count, qty, in_stock in summary["categories"]
            ],
            "categories_total": int(summary["categories_total"] or 0),
            "mv_count": int(summary["mv_count"] or 0),
            "mv_last": _dt(summary["mv_last"]),
            "mv_today_count": int(summary["mv_today_count"] or 0),
            "mv_today_in": float(summary["mv_today_in"] or 0),
            "mv_today_out": float(summary["mv_today_out"] or 0),
            "sales_today": int(summary["sales_today"] or 0),
            "sold_today_qty": float(summary["sold_today_qty"] or 0),
        },
        "top_products": [
            {"id": pid, "name": name, "sku": sku, "external_id": external_id,
             "unit": unit or "dona", "is_weighted": bool(is_weighted),
             "qty": float(qty or 0)}
            for pid, name, sku, external_id, unit, is_weighted, qty in top_rows
        ],
        "movements": [
            {"id": move.id, "product": product_name, "unit": unit or "dona",
             "qty": float(move.quantity or 0),
             "type": move.movement_type.value,
             "type_label": _WAREHOUSE_MOVEMENT_LABELS.get(move.movement_type, move.movement_type.value),
             "document_type": move.document_type, "document_id": move.document_id,
             "note": move.note, "created_at": _dt(move.created_at)}
            for move, product_name, unit in move_rows
        ],
        "generated_at": datetime.now().strftime("%d.%m.%Y %H:%M"),
    })

@router.get("/warehouses/{warehouse_id}", response_class=HTMLResponse)
async def warehouse_detail(
    warehouse_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    warehouse = (await session.execute(
        select(Warehouse).where(Warehouse.id == warehouse_id)
    )).scalar_one_or_none()
    if not warehouse or not _company_ok(user, warehouse.company_id):
        return _redirect("/warehouses", err="Ombor topilmadi")
    qp = request.query_params
    page = _page(request)
    q = qp.get("q", "").strip()
    stock_filter = qp.get("stock", "")      # '' | in | out (qoldiq bor / nol)
    mtype = qp.get("mtype", "")
    # Sanalar oralig'i («Davr hisoboti»): harakatlar ro'yxati va Excel ham shu davr
    # bo'yicha filtrlanadi. Tanlanmasa — sahifa avvalgidek (butun tarix / oxirgi 50).
    date_from_s = qp.get("date_from", "").strip()
    date_to_s = qp.get("date_to", "").strip()
    date_from = _parse_date(date_from_s)
    date_to = _parse_date(date_to_s)
    periods = _sales_periods(datetime.now().date())
    period = next((key for key, _, f, t in periods
                   if key != "all" and f == date_from_s and t == date_to_s), "")
    period_active = bool(date_from or date_to)

    stock_query = (
        select(Stock, Product.name)
        .join(Product, Product.id == Stock.product_id)
        .where(Stock.warehouse_id == warehouse_id)
    )
    if q:
        stock_query = stock_query.where(
            Product.name.ilike(f"%{q}%") | Product.external_id.ilike(f"%{q}%"))
    if stock_filter == "in":
        stock_query = stock_query.where(Stock.quantity > 0)
    elif stock_filter == "out":
        stock_query = stock_query.where(Stock.quantity <= 0)

    stock_order, sort, direction = _sorting(request, {
        "name": Product.name, "qty": Stock.quantity, "product": Stock.product_id,
    }, "name", "asc")

    move_query = (
        select(StockMovement, Product.name)
        .join(Product, Product.id == StockMovement.product_id)
        .where(StockMovement.warehouse_id == warehouse_id, StockMovement.deleted_at.is_(None))
    )
    if mtype:
        move_query = move_query.where(StockMovement.movement_type == mtype)
    if date_from:
        move_query = move_query.where(StockMovement.created_at >= date_from)
    if date_to:
        move_query = move_query.where(StockMovement.created_at < date_to + timedelta(days=1))

    if _export_requested(qp):
        if qp.get("what") == "movements":
            rows = (await session.execute(
                move_query.order_by(StockMovement.id.desc()).limit(10000))).all()
            d_suffix = ""
            if period_active:
                # Tekshirilgan (parse qilingan) sanalar — fayl nomiga xom qiymat tushmasin
                d_suffix = "_" + "_".join(
                    d.strftime("%Y-%m-%d") for d in (date_from, date_to) if d)
            return await _xlsx_response(
                f"harakatlar_{warehouse.name}{d_suffix}.xlsx",
                ["ID", "Tovar", "Miqdor", "Turi", "Hujjat turi", "Hujjat", "Izoh", "Vaqt"],
                [[m.id, pname, m.quantity, m.movement_type.value,
                  m.document_type or "", m.document_id or "", m.note or "",
                  m.created_at.strftime("%Y-%m-%d %H:%M") if m.created_at else ""]
                 for m, pname in rows])
        rows = (await session.execute(stock_query.order_by(stock_order).limit(50000))).all()
        return await _xlsx_response(
            f"qoldiqlar_{warehouse.name}.xlsx", ["Tovar ID", "Tovar", "Qoldiq"],
            [[st.product_id, pname, st.quantity] for st, pname in rows])

    stock_total = await _count_query(session, stock_query)
    stocks = (await session.execute(
        stock_query.order_by(stock_order)
        .offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)
    )).all()
    movements = (await session.execute(
        move_query.order_by(StockMovement.id.desc()).limit(50)
    )).all()
    summary = await _warehouse_summary(session, warehouse)
    branch_name = None
    if warehouse.branch_id:
        branch_name = (await session.execute(
            select(Branch.name).where(Branch.id == warehouse.branch_id))).scalar()
    products = (await session.execute(
        _scope_by_company(select(Product).where(Product.deleted_at.is_(None)), Product, user)
        .order_by(Product.name).limit(500)
    )).scalars().all()
    # Ko'chirish uchun: shu kompaniyaning boshqa omborlari
    others_q = select(Warehouse).where(Warehouse.id != warehouse_id, Warehouse.deleted_at.is_(None))
    if _cid(user) is not None:
        others_q = others_q.where(
            (Warehouse.company_id == _cid(user)) | Warehouse.company_id.is_(None))
    other_warehouses = (await session.execute(others_q.order_by(Warehouse.name))).scalars().all()
    # Davr hisoboti: turi bo'yicha harakatlar soni va imzoli miqdor yig'indisi
    period_rows: list[tuple[str, int, Decimal]] = []
    period_total = 0
    period_net = Decimal("0")
    period_summary = None
    if period_active:
        p_where = [StockMovement.warehouse_id == warehouse_id, StockMovement.deleted_at.is_(None)]
        if date_from:
            p_where.append(StockMovement.created_at >= date_from)
        if date_to:
            p_where.append(StockMovement.created_at < date_to + timedelta(days=1))
        for m_val, n, q_sum in (await session.execute(
            select(StockMovement.movement_type, func.count(StockMovement.id),
                   func.coalesce(func.sum(StockMovement.quantity), 0))
            .where(*p_where)
            .group_by(StockMovement.movement_type)
            .order_by(func.count(StockMovement.id).desc())
        )).all():
            period_rows.append((getattr(m_val, "value", str(m_val)), int(n), Decimal(str(q_sum))))
        period_total = sum(n for _, n, _ in period_rows)
        period_net = sum((q for _, _, q in period_rows), Decimal("0"))
        # «Umumiy hisobot» plitkalari uchun davr ko'rsatkichlari — _warehouse_summary
        # bilan bir xil mantiq (kirim/chiqim — ishora bo'yicha; sotuv — SALE harakatlari)
        row = (await session.execute(
            select(
                func.count(StockMovement.id),
                func.max(StockMovement.created_at),
                func.coalesce(func.sum(case((StockMovement.quantity > 0, StockMovement.quantity), else_=0)), 0),
                func.coalesce(func.sum(case((StockMovement.quantity < 0, -StockMovement.quantity), else_=0)), 0),
                func.count(case((StockMovement.movement_type == MovementType.SALE, 1))),
                func.coalesce(func.sum(case((StockMovement.movement_type == MovementType.SALE,
                                             -StockMovement.quantity), else_=0)), 0),
            ).where(*p_where)
        )).one()
        period_summary = {
            "mv_count": int(row[0]), "mv_last": row[1],
            "mv_in": Decimal(str(row[2])), "mv_out": Decimal(str(row[3])),
            "sales_count": int(row[4]), "sold_qty": Decimal(str(row[5])),
        }
    # Partiya (FIFO) — faqat 1C o'chiq kompaniyada ko'rsatiladi
    from apps.sync import gate as _gate
    lots_on = not await _gate.is_enabled(session, _cid(user))
    lot_counts: dict[int, int] = {}
    if lots_on:
        from apps.warehouse.lot_models import StockLot

        lot_counts = {int(pid): int(n) for pid, n in (await session.execute(
            select(StockLot.product_id, func.count(StockLot.id))
            .where(StockLot.warehouse_id == warehouse_id, StockLot.quantity_left > 0)
            .group_by(StockLot.product_id))).all()}
    return _render(request, "warehouse_detail.html", user,
                   w=warehouse, summary=summary, branch_name=branch_name,
                   lots_on=lots_on, lot_counts=lot_counts,
                   stocks=stocks[:PER_PAGE],
                   has_next=len(stocks) > PER_PAGE, page=page,
                   stock_total=stock_total, q=q, stock_filter=stock_filter,
                   mtype=mtype, movements=movements,
                   products=products, movement_types=[m.value for m in MovementType],
                   other_warehouses=other_warehouses,
                   sort=sort, dir=direction, qs=_qs(request),
                   date_from_s=date_from_s, date_to_s=date_to_s,
                   periods=periods, period=period, period_active=period_active,
                   period_rows=period_rows, period_total=period_total, period_net=period_net,
                   period_summary=period_summary)

@router.post("/warehouses/{warehouse_id}/transfer")
async def warehouse_transfer(
    warehouse_id: int,
    product_id: int = Form(...),
    quantity: str = Form(...),
    to_warehouse_id: int = Form(...),
    note: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Paneldan ko'chirish — API bilan bir xil hujjat mantig'i, hujjat
    raqami avtomatik (ADMIN-...), tarixda ikkala omborda ko'rinadi."""
    if not can_write(user):
        return _redirect(f"/warehouses/{warehouse_id}", err=READONLY_ERR)
    warehouse = (await session.execute(
        select(Warehouse).where(Warehouse.id == warehouse_id)
    )).scalar_one_or_none()
    if not warehouse or not _company_ok(user, warehouse.company_id):
        return _redirect("/warehouses", err="Ombor topilmadi")
    # Panel har safar yangi hujjat ochadi — 0 bu yerda bekor qilish emas, shunchaki xato kiritish
    try:
        qty = Decimal(quantity.strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        qty = None
    if qty is None or qty <= 0:
        return _redirect(f"/warehouses/{warehouse_id}", err="Ko'chirilmadi: miqdor 0 dan katta bo'lishi kerak")
    doc = {
        "document_id": f"ADMIN-{datetime.now():%Y%m%d%H%M%S}-{user.id}",
        "from_warehouse_id": warehouse_id,
        "to_warehouse_id": to_warehouse_id,
        "note": note.strip() or f"Admin panel: {user.username}",
        "items": [{"product_id": product_id, "quantity": quantity.strip()}],
    }
    try:
        result = await apply_stock_transfer(session, doc, default_company_id=_cid(user))
        if result.errors:
            await session.rollback()
            return _redirect(f"/warehouses/{warehouse_id}", err=f"Ko'chirilmadi: {result.errors[0][:150]}")
        session.add(SyncLog(
            entity_type="STOCK_TRANSFER", entity_id=result.document_id,
            direction=SyncDirection.FROM_1C, status="DONE",
            message=f"{result.from_warehouse_external_id} -> {result.to_warehouse_external_id}: "
                    f"{result.moved} products, by {user.username} (panel)",
            company_id=_cid(user),
        ))
        await session.commit()
    except Exception as e:  # noqa: BLE001
        await session.rollback()
        return _redirect(f"/warehouses/{warehouse_id}", err=f"Xato: {str(e)[:120]}")
    return _redirect(f"/warehouses/{warehouse_id}",
                     msg=f"Ko'chirildi: {result.stocks[0]['quantity']} → {result.to_warehouse_external_id or to_warehouse_id}")

@router.post("/warehouses/{warehouse_id}/adjust")
async def warehouse_adjust(
    warehouse_id: int,
    product_id: int = Form(...),
    quantity: str = Form(...),
    movement_type: str = Form("ADJUSTMENT"),
    note: str = Form(""),
    # Partiya (FIFO) — kirimda tannarx va yaroqlilik sanasi (ixtiyoriy; 1C o'chiq kompaniyada)
    cost_price: str = Form(""),
    expiry_date: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect(f"/warehouses/{warehouse_id}", err=READONLY_ERR)
    warehouse = (await session.execute(
        select(Warehouse).where(Warehouse.id == warehouse_id)
    )).scalar_one_or_none()
    if not warehouse or not _company_ok(user, warehouse.company_id):
        return _redirect("/warehouses", err="Ombor topilmadi")
    try:
        mtype = MovementType(movement_type)
        # Kirimda kiritilgan tannarx / yaroqlilik — aynan shu kirim ochadigan partiyaga
        lot_cost, lot_expiry = _lot_details(cost_price, expiry_date) if mtype == MovementType.INCOME else (None, None)
        await apply_stock_change(
            session,
            product_id=product_id,
            warehouse_id=warehouse_id,
            delta=_dec(quantity),
            movement_type=mtype,
            document_type="ADMIN",
            note=note.strip() or f"Admin panel: {user.username}",
            lot_cost=lot_cost,
            lot_expiry=lot_expiry,
        )
        await session.commit()
    except Exception as e:
        await session.rollback()
        return _redirect(f"/warehouses/{warehouse_id}", err=f"Xato: {str(e)[:120]}")
    return _redirect(f"/warehouses/{warehouse_id}", msg="Qoldiq o'zgartirildi")

__all__ = ['warehouses_page', 'warehouses_stock_summary_json', 'warehouse_create', 'warehouse_quick_json', 'warehouse_detail', 'warehouse_transfer', 'warehouse_adjust']
