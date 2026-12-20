"""Retail admin — Sotuvlar va qaytarishlar (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/sales", response_class=HTMLResponse)
async def sales_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    page = _page(request)
    qp = request.query_params
    status_filter = qp.get("status", "")
    q = qp.get("q", "").strip()
    branch_id = qp.get("branch_id", "")
    # Kirish bilanoq (filtrsiz ochilganda) — bugungi sotuvlar. Filtr, saralash, sahifa,
    # eksport yoki `all=1` («Hammasi») bilan ochilgan har qanday havola avvalgidek ishlaydi;
    # xabar parametrlari (msg/err) hisobga olinmaydi.
    today = datetime.now().date()
    today_s = today.strftime("%Y-%m-%d")
    default_today = not any(k not in ("msg", "err") for k in qp.keys())
    date_from_s = qp.get("date_from", today_s if default_today else "")
    date_to_s = qp.get("date_to", today_s if default_today else "")
    date_from = _parse_date(date_from_s)
    date_to = _parse_date(date_to_s)
    periods = _sales_periods(today)
    period = next((key for key, _, f, t in periods if key != "all" and f == date_from_s and t == date_to_s), "")
    if not period and not date_from and not date_to:
        period = "all"

    query = _scope_sales(
        select(Sale).options(selectinload(Sale.items), selectinload(Sale.payments)),
        user,
    )
    from apps.retail_admin import sale_trail
    cost_visible = can_view(user, "products")          # tannarxga oid belgilar — tannarxni ko'ra oladigan rolga
    if status_filter == "REMOVED":                     # «O'chirilgan» — holat emas, belgi (`sales.removed_at`)
        query = query.where(Sale.removed_at.is_not(None))
    elif status_filter == "BELOW_COST":                # taqiqlangan partiya tannarxidan past sotilgan — belgi
        query = query.where(sale_trail.sold_below_cost() if cost_visible else Sale.id.is_(None))
    elif status_filter:
        query = query.where(Sale.status == status_filter)
        if status_filter == SaleStatus.CANCELLED.value:
            query = query.where(Sale.removed_at.is_(None))
    if q:
        query = query.where(Sale.external_id.ilike(f"%{q}%"))
    if branch_id:
        query = query.where(Sale.branch_id == int(branch_id))
    if date_from:
        query = query.where(_SALE_TS >= date_from)
    if date_to:
        query = query.where(_SALE_TS < date_to + timedelta(days=1))

    order, sort, direction = _sorting(request, {
        "id": Sale.id, "total": Sale.total_amount,
        "sold": _SALE_TS, "created": Sale.created_at,
    }, "id")

    # Joriy filtr bo'yicha agregat: soni va jami summa.
    # Holat tanlanmagan bo'lsa bekor qilingan sotuvlar summaga kirmaydi.
    agg_query = query if status_filter else query.where(Sale.status != SaleStatus.CANCELLED)
    agg_sub = agg_query.order_by(None).subquery()
    agg = (await session.execute(
        select(func.count(), func.coalesce(func.sum(agg_sub.c.total_amount), 0))
        .select_from(agg_sub)
    )).first()

    rows = (await session.execute(
        query.order_by(order).offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)
    )).scalars().all()

    if _export_requested(qp):
        # Excel: HAMMA mos sotuv (filtrlar hisobga olinadi; filtrsiz — hammasi), hamma ma'lumoti bilan —
        # satrlar, to'lovlar, qaytarishlar, fiskal chek, markirovka. Faqat o'qish.
        export = (await session.execute(query.order_by(order).limit(200000))).scalars().all()
        data = await _sales_export_data(session, user, export, filters={
            "POS raqami": q, "holat": status_filter, "filial": branch_id,
            "sanadan": qp.get("date_from", ""), "sanagacha": qp.get("date_to", ""),
        })
        content = await run_in_threadpool(sale_export.build_workbook, data)
        return Response(
            content=content, media_type=sale_export.XLSX_MEDIA_TYPE,
            headers={"Content-Disposition": f'attachment; filename="{sale_export.export_filename()}"'},
        )
    branches = await _branches_for(session, user)
    # Kengaytirilgan statistika — joriy filtr bo'yicha (sahifalashsiz).
    stats = await _sales_stats(session, query.order_by(None).subquery(), agg_sub)
    below_cost = await sale_trail.below_cost_ids(session, [s.id for s in rows[:PER_PAGE]]) if cost_visible else set()
    return _render(request, "sales.html", user, below_cost=below_cost, cost_visible=cost_visible,
                   sales=rows[:PER_PAGE], has_next=len(rows) > PER_PAGE,
                   page=page, status_filter=status_filter, q=q,
                   branch_id=branch_id, branches=branches,
                   date_from=date_from_s, date_to=date_to_s,
                   periods=periods, period=period, default_today=default_today,
                   agg_count=agg[0] if agg else 0, agg_sum=agg[1] if agg else 0,
                   stats=stats,
                   sort=sort, dir=direction,
                   qs=_qs(request, {"date_from": today_s, "date_to": today_s} if default_today else None))

@router.get("/sales/analytics.json")
async def sales_analytics_json(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Sotuvlar sahifasidagi kengaytiriladigan tahlil: yillik/oylik/haftalik/kunlik,
    fasllar, top tovarlar va tovar × vaqt kesimi. Faqat foydalanuvchi ko'rish huquqi
    doirasida; joriy filial filtri ixtiyoriy. Og'ir so'rovlar faqat bo'lim ochilganda."""
    qp = request.query_params
    branch_raw = qp.get("branch_id", "")
    branch_id = int(branch_raw) if branch_raw.isdigit() else None
    now = datetime.now()
    top_start = now - timedelta(days=90)
    month_short = ["Yanv", "Fev", "Mar", "Apr", "May", "Iyn", "Iyl", "Avg", "Sen", "Okt", "Noy", "Dek"]

    def scoped(stmt, start: datetime, end: datetime):
        stmt = stmt.where(
            Sale.status.in_(SOLD_STATUSES),
            Sale.deleted_at.is_(None),
            _SALE_TS >= start,
            _SALE_TS < end,
        )
        if branch_id:
            stmt = stmt.where(Sale.branch_id == branch_id)
        return _scope_sales(stmt, user)

    async def bucket(expr, start: datetime, end: datetime):
        rows = (await session.execute(
            scoped(
                select(expr.label("bucket"), func.count(Sale.id),
                       func.coalesce(func.sum(Sale.total_amount), 0)),
                start, end,
            ).group_by(expr)
        )).all()
        return {
            str(row[0]): (int(row[1] or 0), float(row[2] or 0))
            for row in rows
        }

    summary_start = now - timedelta(days=365)
    prev_start = summary_start - timedelta(days=365)
    head = (await session.execute(
        scoped(
            select(func.count(Sale.id), func.coalesce(func.sum(Sale.total_amount), 0)),
            summary_start, now,
        )
    )).one()
    items = (await session.execute(
        scoped(
            select(func.coalesce(func.sum(SaleItem.quantity), 0))
            .select_from(SaleItem).join(Sale, Sale.id == SaleItem.sale_id),
            summary_start, now,
        )
    )).scalar() or 0
    prev_head = (await session.execute(
        scoped(
            select(func.count(Sale.id), func.coalesce(func.sum(Sale.total_amount), 0)),
            prev_start, summary_start,
        )
    )).one()
    revenue = Decimal(head[1] or 0)
    sales_count = int(head[0] or 0)
    prev_revenue = Decimal(prev_head[1] or 0)
    prev_sales = int(prev_head[0] or 0)

    def delta(cur, prev):
        if not prev:
            return None
        return round(float((Decimal(cur) - Decimal(prev)) / Decimal(prev) * 100), 1)

    yearly_rows = await bucket(
        func.to_char(_SALE_TS, _YEAR_FMT), datetime(now.year - 4, 1, 1), now)
    years = [str(y) for y in range(now.year - 4, now.year + 1)]
    monthly_start_year, monthly_start_month = now.year, now.month - 11
    while monthly_start_month <= 0:
        monthly_start_year -= 1
        monthly_start_month += 12
    monthly_start = datetime(monthly_start_year, monthly_start_month, 1)
    monthly_rows = await bucket(func.to_char(_SALE_TS, _MONTH_FMT), monthly_start, now)
    months = []
    y, m = monthly_start_year, monthly_start_month
    for _ in range(12):
        months.append((f"{y:04d}-{m:02d}", f"{month_short[m - 1]} {str(y)[2:]}"))
        m += 1
        if m > 12:
            y, m = y + 1, 1
    weekday_rows = await bucket(
        cast(extract("isodow", _SALE_TS), Integer), now - timedelta(days=89), now)
    hourly_rows = await bucket(
        cast(extract("hour", _SALE_TS), Integer), now - timedelta(days=29), now)
    daily_start = (now - timedelta(days=29)).replace(hour=0, minute=0, second=0, microsecond=0)
    daily_rows = await bucket(func.to_char(_SALE_TS, _DAY_FMT), daily_start, now)
    week_start = (now - timedelta(days=now.isoweekday() - 1)).replace(
        hour=0, minute=0, second=0, microsecond=0)
    week_keys = []
    for offset in range(11, -1, -1):
        ws = week_start - timedelta(weeks=offset)
        week_keys.append((ws, ws.strftime("%G-%V"), ws.strftime("%d.%m")))
    weekly_start = week_keys[0][0]
    weekly_rows = await bucket(func.to_char(_SALE_TS, _WEEK_FMT), weekly_start, now)

    def quarter_key(year: int, quarter: int) -> str:
        return f"{year}-Q{quarter}"

    current_quarter = (now.month - 1) // 3 + 1
    idx = now.year * 4 + current_quarter - 1
    first_idx = idx - 7
    first_year, first_q = first_idx // 4, first_idx % 4 + 1
    season_start = datetime(first_year, 3 * (first_q - 1) + 1, 1)
    season_rows = (await session.execute(
        scoped(
            select(func.to_char(_SALE_TS, _YEAR_FMT),
                   cast(extract("quarter", _SALE_TS), Integer),
                   func.count(Sale.id),
                   func.coalesce(func.sum(Sale.total_amount), 0)),
            season_start, now,
        ).group_by(func.to_char(_SALE_TS, _YEAR_FMT),
                   cast(extract("quarter", _SALE_TS), Integer))
    )).all()
    season_map = {
        quarter_key(int(row[0]), int(row[1])): (int(row[2] or 0), float(row[3] or 0))
        for row in season_rows
    }
    seasons = []
    for offset in range(8):
        qidx = first_idx + offset
        qy, qq = qidx // 4, qidx % 4 + 1
        key = quarter_key(qy, qq)
        count, amount = season_map.get(key, (0, 0))
        seasons.append({"key": key, "label": f"{qy} Q{qq}", "sales": count, "revenue": amount})

    top_rows = (await session.execute(
        scoped(
            select(Product.id, Product.name, Product.unit,
                   func.coalesce(func.sum(SaleItem.quantity), 0),
                   func.coalesce(func.sum(SaleItem.amount - SaleItem.discount), 0),
                   func.count(func.distinct(Sale.id)))
            .select_from(SaleItem)
            .join(Sale, Sale.id == SaleItem.sale_id)
            .join(Product, Product.id == SaleItem.product_id)
            .where(Product.deleted_at.is_(None)),
            top_start, now,
        ).group_by(Product.id, Product.name, Product.unit)
        .order_by(func.sum(SaleItem.amount - SaleItem.discount).desc(),
                  func.sum(SaleItem.quantity).desc(), Product.name)
        .limit(8)
    )).all()
    top_products = [{
        "id": row[0], "name": row[1], "unit": row[2] or "dona",
        "qty": float(row[3] or 0), "revenue": float(row[4] or 0),
        "sales": int(row[5] or 0),
    } for row in top_rows]

    top_ids = [item["id"] for item in top_products]
    weekday_map: dict[int, dict[int, float]] = {}
    hour_map: dict[int, dict[int, float]] = {}
    if top_ids:
        wd_rows = (await session.execute(
            scoped(
                select(SaleItem.product_id, cast(extract("isodow", _SALE_TS), Integer),
                       func.coalesce(func.sum(SaleItem.quantity), 0))
                .select_from(SaleItem).join(Sale, Sale.id == SaleItem.sale_id)
                .where(SaleItem.product_id.in_(top_ids)),
                top_start, now,
            ).group_by(SaleItem.product_id, cast(extract("isodow", _SALE_TS), Integer))
        )).all()
        hour_rows = (await session.execute(
            scoped(
                select(SaleItem.product_id, cast(extract("hour", _SALE_TS), Integer),
                       func.coalesce(func.sum(SaleItem.quantity), 0))
                .select_from(SaleItem).join(Sale, Sale.id == SaleItem.sale_id)
                .where(SaleItem.product_id.in_(top_ids)),
                top_start, now,
            ).group_by(SaleItem.product_id, cast(extract("hour", _SALE_TS), Integer))
        )).all()
        for pid, weekday, qty in wd_rows:
            weekday_map.setdefault(int(pid), {})[int(weekday)] = float(qty or 0)
        for pid, hour, qty in hour_rows:
            hour_map.setdefault(int(pid), {})[int(hour)] = float(qty or 0)

    for item in top_products:
        pid = int(item["id"])
        wd_values = [weekday_map.get(pid, {}).get(i, 0.0) for i in range(1, 8)]
        hour_values = [hour_map.get(pid, {}).get(i, 0.0) for i in range(24)]
        wd_best = max(range(7), key=lambda i: wd_values[i]) if any(wd_values) else None
        hour_best = max(range(24), key=lambda i: hour_values[i]) if any(hour_values) else None
        item["weekday_qty"] = wd_values
        item["hour_qty"] = hour_values
        item["peak_weekday"] = WEEKDAYS_UZ[wd_best] if wd_best is not None else None
        item["peak_hour"] = f"{hour_best:02d}:00" if hour_best is not None else None

    weekday_labels = WEEKDAYS_UZ
    weekday = [{"key": str(i), "label": WEEKDAYS_UZ[i - 1],
                "sales": weekday_rows.get(str(i), (0, 0))[0],
                "revenue": weekday_rows.get(str(i), (0, 0))[1]} for i in range(1, 8)]
    hourly = [{"key": str(i), "label": f"{i:02d}:00",
               "sales": hourly_rows.get(str(i), (0, 0))[0],
               "revenue": hourly_rows.get(str(i), (0, 0))[1]} for i in range(24)]
    daily = [{"key": (daily_start + timedelta(days=i)).strftime("%Y-%m-%d"),
              "label": (daily_start + timedelta(days=i)).strftime("%d.%m"),
              "sales": daily_rows.get((daily_start + timedelta(days=i)).strftime("%Y-%m-%d"), (0, 0))[0],
              "revenue": daily_rows.get((daily_start + timedelta(days=i)).strftime("%Y-%m-%d"), (0, 0))[1]}
             for i in range(30)]
    weekly = [{"key": key, "label": label,
               "sales": weekly_rows.get(key, (0, 0))[0],
               "revenue": weekly_rows.get(key, (0, 0))[1]}
              for _, key, label in week_keys]
    yearly = [{"key": y, "label": y, "sales": yearly_rows.get(y, (0, 0))[0],
               "revenue": yearly_rows.get(y, (0, 0))[1]} for y in years]
    monthly = [{"key": key, "label": label, "sales": monthly_rows.get(key, (0, 0))[0],
                "revenue": monthly_rows.get(key, (0, 0))[1]} for key, label in months]

    def best_from(items):
        active = [x for x in items if x["sales"] > 0]
        return max(active, key=lambda x: (x["revenue"], x["sales"])) if active else None

    return JSONResponse({
        "summary": {
            "revenue": float(revenue), "sales": sales_count, "items": float(items),
            "avg_check": float(revenue / sales_count) if sales_count else 0.0,
            "revenue_delta": delta(revenue, prev_revenue),
            "sales_delta": delta(sales_count, prev_sales),
        },
        "tabs": {
            "yearly": {"labels": [x["label"] for x in yearly],
                       "revenue": [x["revenue"] for x in yearly],
                       "sales": [x["sales"] for x in yearly],
                       "period": "So'nggi 5 yil"},
            "monthly": {"labels": [x["label"] for x in monthly],
                        "revenue": [x["revenue"] for x in monthly],
                        "sales": [x["sales"] for x in monthly],
                        "period": "So'nggi 12 oy"},
            "weekly": {"labels": [x["label"] for x in weekly],
                       "revenue": [x["revenue"] for x in weekly],
                       "sales": [x["sales"] for x in weekly],
                       "period": "So'nggi 12 hafta"},
            "daily": {"labels": [x["label"] for x in daily],
                      "revenue": [x["revenue"] for x in daily],
                      "sales": [x["sales"] for x in daily],
                      "period": "So'nggi 30 kun"},
            "weekday": {"labels": [x["label"] for x in weekday],
                        "revenue": [x["revenue"] for x in weekday],
                        "sales": [x["sales"] for x in weekday],
                        "period": "So'nggi 90 kun · hafta kunlari"},
            "hourly": {"labels": [x["label"] for x in hourly],
                       "revenue": [x["revenue"] for x in hourly],
                       "sales": [x["sales"] for x in hourly],
                       "period": "So'nggi 30 kun · soatlar"},
            "seasonal": {"labels": [x["label"] for x in seasons],
                         "revenue": [x["revenue"] for x in seasons],
                         "sales": [x["sales"] for x in seasons],
                         "period": "So'nggi 8 chorak"},
        },
        "best": {"weekday": best_from(weekday), "hour": best_from(hourly),
                 "year": best_from(yearly), "month": best_from(monthly),
                 "week": best_from(weekly), "day": best_from(daily)},
        "top_products": top_products,
        "product_time": {
            "weekday_labels": weekday_labels,
            "hour_labels": [f"{i:02d}" for i in range(24)],
            "products": top_products[:5],
        },
    })

@router.get("/sales/analytics/product.json")
async def sales_product_analytics_json(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Bitta tovar bo'yicha ixtiyoriy sotuv tahlili. Tovar qidiruvi mavjud
    `/products/search.json` orqali; bu endpoint faqat tanlangan tovar bo'yicha
    oylik/haftalik/kunlik, hafta kuni, soat va fasl kesimini qaytaradi.
    Filial va foydalanuvchi ruxsat doirasi global tahlil bilan bir xil."""
    qp = request.query_params
    raw_product = (qp.get("product_id") or "").strip()
    if not raw_product.isdigit():
        return JSONResponse({"error": "product_id majburiy"}, status_code=400)
    product_id = int(raw_product)
    branch_raw = qp.get("branch_id", "")
    branch_id = int(branch_raw) if branch_raw.isdigit() else None
    now = datetime.now()
    month_short = ["Yanv", "Fev", "Mar", "Apr", "May", "Iyn", "Iyl", "Avg", "Sen", "Okt", "Noy", "Dek"]

    product = (await session.execute(
        _scope_by_company(
            select(Product).where(Product.id == product_id, Product.deleted_at.is_(None)),
            Product, user,
        )
    )).scalar_one_or_none()
    if not product:
        return JSONResponse({"error": "Mahsulot topilmadi"}, status_code=404)

    def scoped_items(stmt, start: datetime, end: datetime):
        stmt = (
            stmt.select_from(SaleItem)
            .join(Sale, Sale.id == SaleItem.sale_id)
            .where(
                Sale.status.in_(SOLD_STATUSES),
                Sale.deleted_at.is_(None),
                SaleItem.product_id == product_id,
                _SALE_TS >= start,
                _SALE_TS < end,
            )
        )
        if branch_id:
            stmt = stmt.where(Sale.branch_id == branch_id)
        return _scope_sales(stmt, user)

    def all_items(stmt, start: datetime, end: datetime):
        stmt = stmt.where(
            Sale.status.in_(SOLD_STATUSES),
            Sale.deleted_at.is_(None),
            _SALE_TS >= start,
            _SALE_TS < end,
        )
        if branch_id:
            stmt = stmt.where(Sale.branch_id == branch_id)
        return _scope_sales(stmt, user)

    async def bucket(expr, start: datetime, end: datetime):
        rows = (await session.execute(
            scoped_items(
                select(
                    expr.label("bucket"),
                    func.count(func.distinct(Sale.id)),
                    func.coalesce(func.sum(SaleItem.quantity), 0),
                    func.coalesce(func.sum(SaleItem.amount - SaleItem.discount), 0),
                ),
                start, end,
            ).group_by(expr)
        )).all()
        return {
            str(row[0]): (int(row[1] or 0), float(row[2] or 0), float(row[3] or 0))
            for row in rows
        }

    summary_start = now - timedelta(days=365)
    head = (await session.execute(
        scoped_items(
            select(
                func.count(func.distinct(Sale.id)),
                func.coalesce(func.sum(SaleItem.quantity), 0),
                func.coalesce(func.sum(SaleItem.amount - SaleItem.discount), 0),
                func.max(_SALE_TS),
            ),
            summary_start, now,
        )
    )).one()
    total_revenue = (await session.execute(
        all_items(
            select(func.coalesce(func.sum(SaleItem.amount - SaleItem.discount), 0))
            .select_from(SaleItem).join(Sale, Sale.id == SaleItem.sale_id),
            summary_start, now,
        )
    )).scalar() or 0

    yearly_rows = await bucket(
        func.to_char(_SALE_TS, _YEAR_FMT), datetime(now.year - 4, 1, 1), now)
    years = [str(y) for y in range(now.year - 4, now.year + 1)]
    monthly_start_year, monthly_start_month = now.year, now.month - 11
    while monthly_start_month <= 0:
        monthly_start_year -= 1
        monthly_start_month += 12
    monthly_start = datetime(monthly_start_year, monthly_start_month, 1)
    monthly_rows = await bucket(func.to_char(_SALE_TS, _MONTH_FMT), monthly_start, now)
    months = []
    y, m = monthly_start_year, monthly_start_month
    for _ in range(12):
        months.append((f"{y:04d}-{m:02d}", f"{month_short[m - 1]} {str(y)[2:]}"))
        m += 1
        if m > 12:
            y, m = y + 1, 1
    weekday_rows = await bucket(
        cast(extract("isodow", _SALE_TS), Integer), now - timedelta(days=89), now)
    hourly_rows = await bucket(
        cast(extract("hour", _SALE_TS), Integer), now - timedelta(days=29), now)
    daily_start = (now - timedelta(days=29)).replace(hour=0, minute=0, second=0, microsecond=0)
    daily_rows = await bucket(func.to_char(_SALE_TS, _DAY_FMT), daily_start, now)
    week_start = (now - timedelta(days=now.isoweekday() - 1)).replace(
        hour=0, minute=0, second=0, microsecond=0)
    week_keys = []
    for offset in range(11, -1, -1):
        ws = week_start - timedelta(weeks=offset)
        week_keys.append((ws, ws.strftime("%G-%V"), ws.strftime("%d.%m")))
    weekly_rows = await bucket(func.to_char(_SALE_TS, _WEEK_FMT), week_keys[0][0], now)

    current_quarter = (now.month - 1) // 3 + 1
    idx = now.year * 4 + current_quarter - 1
    first_idx = idx - 7
    first_year, first_q = first_idx // 4, first_idx % 4 + 1
    season_start = datetime(first_year, 3 * (first_q - 1) + 1, 1)
    season_rows = (await session.execute(
        scoped_items(
            select(
                func.to_char(_SALE_TS, _YEAR_FMT),
                cast(extract("quarter", _SALE_TS), Integer),
                func.count(func.distinct(Sale.id)),
                func.coalesce(func.sum(SaleItem.quantity), 0),
                func.coalesce(func.sum(SaleItem.amount - SaleItem.discount), 0),
            ),
            season_start, now,
        ).group_by(
            func.to_char(_SALE_TS, _YEAR_FMT),
            cast(extract("quarter", _SALE_TS), Integer),
        )
    )).all()
    season_map = {
        f"{int(row[0])}-Q{int(row[1])}": (
            int(row[2] or 0), float(row[3] or 0), float(row[4] or 0))
        for row in season_rows
    }
    seasons = []
    for offset in range(8):
        qidx = first_idx + offset
        qy, qq = qidx // 4, qidx % 4 + 1
        key = f"{qy}-Q{qq}"
        count, qty, amount = season_map.get(key, (0, 0.0, 0.0))
        seasons.append({"key": key, "label": f"{qy} Q{qq}",
                        "sales": count, "qty": qty, "revenue": amount})

    yearly = [{"key": y, "label": y,
               "sales": yearly_rows.get(y, (0, 0, 0))[0],
               "qty": yearly_rows.get(y, (0, 0, 0))[1],
               "revenue": yearly_rows.get(y, (0, 0, 0))[2]} for y in years]
    monthly = [{"key": key, "label": label,
                "sales": monthly_rows.get(key, (0, 0, 0))[0],
                "qty": monthly_rows.get(key, (0, 0, 0))[1],
                "revenue": monthly_rows.get(key, (0, 0, 0))[2]} for key, label in months]
    weekly = [{"key": key, "label": label,
               "sales": weekly_rows.get(key, (0, 0, 0))[0],
               "qty": weekly_rows.get(key, (0, 0, 0))[1],
               "revenue": weekly_rows.get(key, (0, 0, 0))[2]} for _, key, label in week_keys]
    daily = [{"key": (daily_start + timedelta(days=i)).strftime("%Y-%m-%d"),
              "label": (daily_start + timedelta(days=i)).strftime("%d.%m"),
              "sales": daily_rows.get((daily_start + timedelta(days=i)).strftime("%Y-%m-%d"), (0, 0, 0))[0],
              "qty": daily_rows.get((daily_start + timedelta(days=i)).strftime("%Y-%m-%d"), (0, 0, 0))[1],
              "revenue": daily_rows.get((daily_start + timedelta(days=i)).strftime("%Y-%m-%d"), (0, 0, 0))[2]}
             for i in range(30)]
    weekday = [{"key": str(i), "label": WEEKDAYS_UZ[i - 1],
                "sales": weekday_rows.get(str(i), (0, 0, 0))[0],
                "qty": weekday_rows.get(str(i), (0, 0, 0))[1],
                "revenue": weekday_rows.get(str(i), (0, 0, 0))[2]} for i in range(1, 8)]
    hourly = [{"key": str(i), "label": f"{i:02d}:00",
               "sales": hourly_rows.get(str(i), (0, 0, 0))[0],
               "qty": hourly_rows.get(str(i), (0, 0, 0))[1],
               "revenue": hourly_rows.get(str(i), (0, 0, 0))[2]} for i in range(24)]

    def best_from(items):
        active = [x for x in items if x["sales"] > 0]
        return max(active, key=lambda x: (x["revenue"], x["qty"])) if active else None

    units = float(head[1] or 0)
    revenue = float(head[2] or 0)
    sales_count = int(head[0] or 0)
    share = (revenue / float(total_revenue) * 100) if total_revenue else 0.0
    last_sold = head[3].isoformat() if head[3] else None
    return JSONResponse({
        "product": {
            "id": product.id, "name": product.name, "unit": product.unit or "dona",
            "sku": product.sku or "", "external_id": product.external_id or "",
            "is_active": bool(product.is_active),
        },
        "summary": {
            "units": units, "revenue": revenue, "sales": sales_count,
            "avg_price": (revenue / units) if units else 0.0,
            "share": round(share, 1), "last_sold_at": last_sold,
        },
        "tabs": {
            "yearly": {"labels": [x["label"] for x in yearly],
                       "revenue": [x["revenue"] for x in yearly],
                       "sales": [x["sales"] for x in yearly],
                       "qty": [x["qty"] for x in yearly],
                       "period": "So'nggi 5 yil"},
            "monthly": {"labels": [x["label"] for x in monthly],
                        "revenue": [x["revenue"] for x in monthly],
                        "sales": [x["sales"] for x in monthly],
                        "qty": [x["qty"] for x in monthly],
                        "period": "So'nggi 12 oy"},
            "weekly": {"labels": [x["label"] for x in weekly],
                       "revenue": [x["revenue"] for x in weekly],
                       "sales": [x["sales"] for x in weekly],
                       "qty": [x["qty"] for x in weekly],
                       "period": "So'nggi 12 hafta"},
            "daily": {"labels": [x["label"] for x in daily],
                      "revenue": [x["revenue"] for x in daily],
                      "sales": [x["sales"] for x in daily],
                      "qty": [x["qty"] for x in daily],
                      "period": "So'nggi 30 kun"},
            "weekday": {"labels": [x["label"] for x in weekday],
                        "revenue": [x["revenue"] for x in weekday],
                        "sales": [x["sales"] for x in weekday],
                        "qty": [x["qty"] for x in weekday],
                        "period": "So'nggi 90 kun · hafta kunlari"},
            "hourly": {"labels": [x["label"] for x in hourly],
                       "revenue": [x["revenue"] for x in hourly],
                       "sales": [x["sales"] for x in hourly],
                       "qty": [x["qty"] for x in hourly],
                       "period": "So'nggi 30 kun · soatlar"},
            "seasonal": {"labels": [x["label"] for x in seasons],
                         "revenue": [x["revenue"] for x in seasons],
                         "sales": [x["sales"] for x in seasons],
                         "qty": [x["qty"] for x in seasons],
                         "period": "So'nggi 8 chorak"},
        },
        "best": {"weekday": best_from(weekday), "hour": best_from(hourly),
                 "year": best_from(yearly), "month": best_from(monthly),
                 "week": best_from(weekly), "day": best_from(daily)},
    })

@router.get("/sales/{sale_id}", response_class=HTMLResponse)
async def sale_detail(
    sale_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    allowed = (await session.execute(
        _scope_sales(select(Sale.id).where(Sale.id == sale_id), user)
    )).first()
    if not allowed:
        return _redirect("/sales", err="Sotuv topilmadi")
    sale = (await session.execute(
        select(Sale)
        .options(selectinload(Sale.items), selectinload(Sale.payments),
                 selectinload(Sale.returns).selectinload(SaleReturn.items),
                 selectinload(Sale.returns).selectinload(SaleReturn.payments))
        .where(Sale.id == sale_id)
    )).scalar_one_or_none()
    if not sale:
        return _redirect("/sales", err="Sotuv topilmadi")
    place = await _sale_place_data(session, sale)
    product_ids = ({i.product_id for i in sale.items}
                   | {ri.product_id for r in sale.returns for ri in r.items})
    products = (await session.execute(
        select(Product).where(Product.id.in_(product_ids or {0}))
    )).scalars().all()
    product_info = {p.id: p for p in products}
    product_names = {p.id: p.name for p in products}
    returned_by_product: dict[int, Decimal] = {}
    for ret in sale.returns:
        if ret.is_cancelled:                       # bekor qilingan qaytarish hisobga kirmaydi
            continue
        for item in ret.items:
            returned_by_product[item.product_id] = (
                returned_by_product.get(item.product_id, Decimal("0")) + item.quantity
            )
    items_gross = sum((i.amount for i in sale.items), Decimal("0"))
    items_discount = sum((i.discount for i in sale.items), Decimal("0"))
    items_net = sum((i.amount - i.discount for i in sale.items), Decimal("0"))
    items_qty = sum((i.quantity for i in sale.items), Decimal("0"))
    payments_total = sum((p.amount for p in sale.payments), Decimal("0"))
    returns_total = sum((r.total_amount for r in sale.returns if not r.is_cancelled), Decimal("0"))
    fiscal_receipts = (await session.execute(
        select(FiscalReceipt).where(FiscalReceipt.sale_id == sale_id)
    )).scalars().all()
    marking_codes = (await session.execute(
        select(MarkingCode).where(MarkingCode.sale_id == sale_id)
    )).scalars().all()
    revisions = (await session.execute(
        select(SaleRevision).where(SaleRevision.sale_id == sale_id).order_by(SaleRevision.revision.desc())
    )).scalars().all()
    # Savatdan o'chirilganlar: shu chek bo'lgan savatdan sotilmasdan chiqib ketgan tovarlar (bekor qilinganlarsiz)
    removals = (await session.execute(
        select(CartRemoval).where(CartRemoval.sale_external_id == sale.external_id, CartRemoval.undone.is_(False))
        .order_by(CartRemoval.happened_at, CartRemoval.id)
    )).scalars().all()
    removal_users = {u.id: u for u in (await session.execute(
        select(User).where(User.id.in_({r.cashier_id for r in removals if r.cashier_id} or {0}))
    )).scalars().all()}
    # Qarz muddati: shu chekning hali yopilmagan qarzi (mijoz jurnali bo'yicha, FIFO) va muddat holati
    from apps.customer import debt_due
    debt_doc = await debt_due.sale_debt(session, sale) if sale.customer_id is not None else None
    debt_left = debt_doc.outstanding if debt_doc is not None else Decimal("0")
    # Valyutadagi sotuvda qarz sotuv valyutasida yuradi: «qolgan qarz» ham shu valyutada ko'rsatiladi
    sale_currency_code = (sale.currency or "UZS").upper()
    # «Kirim izi»: tovar qaysi partiyadan chiqqani, asl narx va kurs, foyda — tannarxni ko'ra oladigan rolga
    # (tannarx «Tovarlar»da ko'rinadi); izi yo'q sotuvda None — sahifa avvalgidek
    from apps.retail_admin import sale_trail
    trail = await sale_trail.build(session, sale) if can_view(user, "products") else None
    return _render(request, "sale_detail.html", user, trail=trail,
                   sale_foreign=sale_currency_code != "UZS",
                   debt_unit="so‘m" if sale_currency_code == "UZS" else sale_currency_code,
                   debt_issued=debt_doc.issued if debt_doc is not None else Decimal("0"),
                   debt_left=debt_left, debt_state=debt_due.state(sale.debt_due_date, debt_left),
                   debt_states=debt_due.STATES, debt_days=debt_due.days_text(sale.debt_due_date, debt_left),
                   can_edit_due=can_write(user, "debt-due") and sale.customer_id is not None,
                   can_delete=_may_delete_sale(user),
                   s=sale, product_names=product_names, product_info=product_info,
                   customer=place["customer"], fiscal_receipts=fiscal_receipts,
                   latest_fiscal=fiscal_receipts[-1] if fiscal_receipts else None,
                   marking_codes=marking_codes, revisions=revisions,
                   removals=removals, removal_users=removal_users,
                   removal_kinds=cart_removal_export.KIND_LABELS,
                   cashier_name=_removal_cashier_name,
                   branch=place["branch"], warehouse=place["warehouse"],
                   cashbox=place["cashbox"], station=place["station"],
                   cashier=place["cashier"], device=place["device"],
                   payment_cashboxes=place["payment_cashboxes"],
                   returned_by_product=returned_by_product,
                   items_gross=items_gross, items_discount=items_discount,
                   items_net=items_net, items_qty=items_qty,
                   payments_total=payments_total, returns_total=returns_total,
                   paid_amount=sale.paid_amount or Decimal("0"),
                   debt_amount=sale.debt_amount or Decimal("0"))

@router.get("/sales/{sale_id}/quick.json")
async def sale_quick_json(
    sale_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Sotuvlar ro'yxatidagi qatorni bosganda ochiladigan tezkor dialog uchun
    to'liqroq ma'lumot. Faqat o'qish; ruxsat doirasi detail sahifa bilan bir xil."""
    allowed = (await session.execute(
        _scope_sales(select(Sale.id).where(Sale.id == sale_id), user)
    )).first()
    if not allowed:
        return JSONResponse({"error": "Sotuv topilmadi"}, status_code=404)
    sale = (await session.execute(
        select(Sale)
        .options(selectinload(Sale.items), selectinload(Sale.payments),
                 selectinload(Sale.returns).selectinload(SaleReturn.items))
        .where(Sale.id == sale_id)
    )).scalar_one_or_none()
    if not sale:
        return JSONResponse({"error": "Sotuv topilmadi"}, status_code=404)
    place = await _sale_place_data(session, sale)
    product_ids = ({i.product_id for i in sale.items}
                   | {ri.product_id for r in sale.returns for ri in r.items})
    products = (await session.execute(
        select(Product).where(Product.id.in_(product_ids or {0}))
    )).scalars().all()
    product_info = {p.id: p for p in products}
    returned_by_product: dict[int, Decimal] = {}
    for ret in sale.returns:
        if ret.is_cancelled:                       # bekor qilingan qaytarish hisobga kirmaydi
            continue
        for item in ret.items:
            returned_by_product[item.product_id] = (
                returned_by_product.get(item.product_id, Decimal("0")) + item.quantity
            )

    def person_name(u, fallback=""):
        if u:
            return _person_name(u) or getattr(u, "username", "") or fallback
        return fallback or ""

    branch = place["branch"]
    warehouse = place["warehouse"]
    cashbox = place["cashbox"]
    station = place["station"]
    cashier = place["cashier"]
    device = place["device"]
    customer = place["customer"]
    latest_fiscal = (await session.execute(
        select(FiscalReceipt).where(FiscalReceipt.sale_id == sale_id)
        .order_by(FiscalReceipt.id.desc()).limit(1)
    )).scalar_one_or_none()
    items = []
    for i in sale.items:
        p = product_info.get(i.product_id)
        returned_qty = returned_by_product.get(i.product_id, Decimal("0"))
        items.append({
            "product_id": i.product_id,
            "name": p.name if p else f"#{i.product_id}",
            "sku": (p.sku or "") if p else "",
            "external_id": (p.external_id or "") if p else "",
            "unit": (p.unit or "dona") if p else "dona",
            "qty": float(i.quantity or 0),
            "price": float(i.price or 0),
            "discount": float(i.discount or 0),
            "amount": float(i.amount or 0),
            "net": float((i.amount or 0) - (i.discount or 0)),
            "returned_qty": float(returned_qty or 0),
        })
    payments = [{
        "type": p.payment_type.value,
        "amount": float(p.amount or 0),
        "status": p.status.value,
        "cashbox": (place["payment_cashboxes"].get(p.cashbox_id).name
                    if p.cashbox_id and place["payment_cashboxes"].get(p.cashbox_id) else ""),
    } for p in sale.payments]
    returns = [{
        "id": r.id,
        "external_id": r.external_id,
        "amount": float(r.total_amount or 0),
        "reason": r.reason or "",
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "items": len(r.items),
        "cashier": r.cashier_name or "",
        "approved_by_name": r.approved_by_name or "",
        "synced_to_1c": bool(r.synced_to_1c),
        "fiscal_status": r.fiscal_status or "",
        "status": r.status or "COMPLETED",
        "cancelled_at": r.cancelled_at.isoformat() if r.cancelled_at else None,
        "cancelled_by": r.cancelled_by or "",
        "cancel_reason": r.cancel_reason or "",
    } for r in sale.returns]
    return JSONResponse({
        "id": sale.id,
        "external_id": sale.external_id,
        "status": sale.status.value,
        "origin": sale.origin,
        "fiscal_status": sale.fiscal_status.value,
        "synced_to_1c": bool(sale.synced_to_1c),
        "onec_document_id": sale.onec_document_id or "",
        "sold_at": sale.sold_at.isoformat() if sale.sold_at else None,
        "created_at": sale.created_at.isoformat() if sale.created_at else None,
        "edited_at": sale.edited_at.isoformat() if sale.edited_at else None,
        "edited_by": sale.edited_by or "",
        "revision": int(sale.revision or 0),
        "cancelled_at": sale.cancelled_at.isoformat() if sale.cancelled_at else None,
        "cancelled_by": sale.cancelled_by or "",
        "cancel_reason": sale.cancel_reason or "",
        "removed_at": sale.removed_at.isoformat() if sale.removed_at else None,
        "removed_by": sale.removed_by or "",
        "remove_reason": sale.remove_reason or "",
        "total_amount": float(sale.total_amount or 0),
        "discount_amount": float(sale.discount_amount or 0),
        "promo_discount": float(sale.promo_discount or 0),
        "cash_received": float(sale.cash_received or 0),
        "change_amount": float(sale.change_amount or 0),
        "paid_amount": float(sale.paid_amount or 0),
        "debt_amount": float(sale.debt_amount or 0),
        "branch": {"id": branch.id, "name": branch.name,
                   "external_id": branch.external_id or ""} if branch else None,
        "warehouse": {"id": warehouse.id, "name": warehouse.name,
                      "external_id": warehouse.external_id or ""} if warehouse else None,
        "cashbox": {"id": cashbox.id, "name": cashbox.name,
                    "external_id": cashbox.external_id or ""} if cashbox else None,
        "station": {"id": station.id, "name": station.name,
                    "is_open": bool(station.is_open)} if station else None,
        "device": {
            "id": device.id, "name": device.name, "platform": device.platform or "",
            "model": device.model or "", "os_version": device.os_version or "",
            "app_version": device.app_version or "",
            "last_seen": device.last_seen.isoformat() if device.last_seen else None,
        } if device else None,
        "cashier": {
            "id": cashier.id if cashier else sale.cashier_id,
            "name": person_name(cashier, sale.cashier_name or f"#{sale.cashier_id}"),
            "username": cashier.username if cashier else "",
            "phone": (cashier.phone_number or "") if cashier else "",
            "role": cashier.user_type.value if cashier else "",
        } if (cashier or sale.cashier_id) else None,
        "customer": {
            "id": customer.id, "name": customer.name,
            "phone": customer.phone_number or "",
            "balance": float(customer.balance or 0),
        } if customer else None,
        "items": items,
        "payments": payments,
        "returns": returns,
        "fiscal": {
            "number": latest_fiscal.fiscal_number or "",
            "status": latest_fiscal.status.value,
            "terminal": latest_fiscal.terminal_id or "",
            "fiscal_sign": latest_fiscal.fiscal_sign or "",
            "fiscal_time": latest_fiscal.fiscal_time or "",
        } if latest_fiscal else None,
        "totals": {
            "lines": len(items),
            "units": float(sum((i.quantity for i in sale.items), Decimal("0"))),
            "gross": float(sum((i.amount for i in sale.items), Decimal("0"))),
            "discount": float(sum((i.discount for i in sale.items), Decimal("0"))),
            "returns": float(sum((r.total_amount for r in sale.returns if not r.is_cancelled), Decimal("0"))),
            "payments": float(sum((p.amount for p in sale.payments), Decimal("0"))),
        },
    })

@router.post("/sales/{sale_id}/cancel")
async def sale_cancel_apply(
    sale_id: int,
    reason: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Sotuvni bekor qilish (storno): o'chirilmaydi, status CANCELLED,
    tovar omborga qaytadi, mijoz qarzi yopiladi, 1C ga CANCEL boradi."""
    if not can_write(user):
        return _redirect(f"/sales/{sale_id}", err="Bekor qilish huquqi yo'q")
    allowed = (await session.execute(
        _scope_sales(select(Sale.id).where(Sale.id == sale_id), user)
    )).first()
    if not allowed:
        return _redirect("/sales", err="Sotuv topilmadi")
    sale = (await session.execute(select(Sale).where(Sale.id == sale_id))).scalar_one_or_none()
    if not sale:
        return _redirect("/sales", err="Sotuv topilmadi")
    company_id = _cid(user)
    if company_id is None and sale.branch_id is not None:
        company_id = await session.scalar(
            select(Branch.company_id).where(Branch.id == sale.branch_id))
    try:
        snap = await cancel_sale(
            session, sale,
            cancelled_by=user.username or f"user:{user.id}",
            reason=reason, company_id=company_id,
        )
        if snap["already_cancelled"]:
            await session.rollback()
            return _redirect(f"/sales/{sale_id}", msg="Sotuv allaqachon bekor qilingan")
        session.add(SyncLog(
            entity_type="SALE_CANCEL",
            entity_id=str(sale.id),
            direction=SyncDirection.TO_1C,
            status="DONE",
            message=f"{user.username} bekor qildi {sale.external_id}"
                    + (f": {reason.strip()}" if reason.strip() else ""),
            company_id=company_id,
        ))
        await session.commit()
    except SaleCancelError as e:
        await session.rollback()
        return _redirect(f"/sales/{sale_id}", err=f"Bekor qilib bo'lmadi: {e}")
    except Exception as e:  # noqa: BLE001 — hech narsa yarim holda qolmasin
        await session.rollback()
        return _redirect(f"/sales/{sale_id}", err=f"Bekor qilib bo'lmadi: {str(e)[:150]}")
    restored = len(snap["restored_stocks"])
    debt = snap["customer_debt_reversed"]
    return _redirect(
        f"/sales/{sale_id}",
        msg=(f"Sotuv bekor qilindi: {restored} tovar omborga qaytdi"
             + (f", mijoz qarzi {debt} ga kamaydi" if debt else "")
             + ". Kassalar yangi qoldiqni keyingi sinxronizatsiyada oladi."),
    )

@router.post("/sales/{sale_id}/delete")
async def sale_delete_apply(
    sale_id: int,
    reason: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Sotuvni o'chirish (stornodan alohida amal): sotuv bazada qoladi — bekor qilinadi (hali qilinmagan bo'lsa tovar
    omborga qaytadi, qarz yopiladi) va «O'chirilgan» deb belgilanadi. Sabab majburiy — tarixda nega o'chirilgani qolsin."""
    if not _may_delete_sale(user):
        return _redirect(f"/sales/{sale_id}", err="Sotuvni faqat administrator o'chira oladi")
    reason = (reason or "").strip()
    if not reason:
        return _redirect(f"/sales/{sale_id}", err="O'chirish sababini yozing")
    allowed = (await session.execute(
        _scope_sales(select(Sale.id).where(Sale.id == sale_id), user)
    )).first()
    sale = (await session.execute(select(Sale).where(Sale.id == sale_id))).scalar_one_or_none() if allowed else None
    if not sale:
        return _redirect("/sales", err="Sotuv topilmadi")
    company_id = _cid(user)
    if company_id is None and sale.branch_id is not None:
        company_id = await session.scalar(
            select(Branch.company_id).where(Branch.id == sale.branch_id))
    try:
        snap = await delete_sale(
            session, sale, deleted_by=user.username or f"user:{user.id}", reason=reason, company_id=company_id)
        if snap["already_deleted"]:
            await session.rollback()
            return _redirect(f"/sales/{sale_id}", msg="Sotuv allaqachon o'chirilgan")
        session.add(SyncLog(
            entity_type="SALE_DELETE", entity_id=str(sale.id), direction=SyncDirection.TO_1C, status="DONE",
            message=f"{user.username} o'chirdi {sale.external_id}: {reason}", company_id=company_id))
        await session.commit()
    except SaleDeleteError as e:
        await session.rollback()
        return _redirect(f"/sales/{sale_id}", err=f"O'chirib bo'lmadi: {e}")
    except Exception as e:  # noqa: BLE001 — hech narsa yarim holda qolmasin
        await session.rollback()
        return _redirect(f"/sales/{sale_id}", err=f"O'chirib bo'lmadi: {str(e)[:150]}")
    restored = len(snap["restored_stocks"])
    return _redirect(
        f"/sales/{sale_id}",
        msg=("Sotuv o'chirildi"
             + (f": {restored} tovar omborga qaytdi" if restored else " (avval bekor qilingan edi — ombor o'zgarmadi)")
             + ". Yozuv bazada «O'chirilgan» bo'lib qoladi."),
    )

@router.get("/returns/{return_id}/quick.json")
async def return_quick_json(
    return_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Qaytarishlar ro'yxatidagi qatorni bosganda ochiladigan tezkor dialog uchun ma'lumot.

    Faqat o'qish. Ko'rinish `sale_quick_json` bilan bir xil tuzilishda (satr, to'lov, holat), farqi —
    qaytarishning surati (`bundle`, fiskal, kim tasdiqladi) va sotuvga havola. Ruxsat — sotuv detali bilan bir xil
    (`_scope_returns`).
    """
    ret = (await session.execute(
        _scope_returns(
            select(SaleReturn)
            .options(selectinload(SaleReturn.items), selectinload(SaleReturn.payments),
                     selectinload(SaleReturn.sale_rel)),
            user,
        ).where(SaleReturn.id == return_id)
    )).scalar_one_or_none()
    if ret is None:
        return JSONResponse({"error": "Qaytarish topilmadi"}, status_code=404)
    sale = ret.sale_rel
    extra = await _return_extra_data(session, ret, sale)
    product_info = extra["product_info"]

    def pay_name(t) -> str:
        return {"CASH": "Naqd", "CARD": "Karta", "TRANSFER": "O‘tkazma", "BONUS": "Bonus",
                "DEBT": "Qarz", "OTHER": "Boshqa"}.get(t, t)

    items = []
    for i in ret.items:
        p = product_info.get(i.product_id)
        bundle = i.bundle
        # Suratdagi `price` — QATOR summasi (kassa kontrakti); 1C ko'rinishi uchun `unit_price` — bir dona narxi.
        # Admin panelida ikkalasi ham ko'rsatiladi, chalkashmasin.
        items.append({
            "product_id": i.product_id,
            "name": getattr(p, "name", None) or f"#{i.product_id}",
            "sku": getattr(p, "sku", "") or "",
            "external_id": getattr(p, "external_id", "") or "",
            "unit": getattr(p, "unit", None) or "dona",
            "qty": float(i.quantity or 0),
            "price": float(i.price or 0),
            "discount": float(i.discount or 0),
            "amount": float(i.amount or 0),
            "net": float((i.amount or 0) - (i.discount or 0)),
            "bundle": bundle if isinstance(bundle, dict) else None,
            "is_bundle": bool(isinstance(bundle, dict) and bundle),
        })
    payments = [{
        "type": p.payment_type.value,
        "label": pay_name(p.payment_type.value),
        "amount": float(p.amount or 0),
        "status": p.status.value,
        "currency": p.currency or "UZS",
        "amount_cur": float(p.amount_cur) if p.amount_cur is not None else None,
        "cashbox": (extra["cashboxes"].get(p.cashbox_id).name
                    if p.cashbox_id and extra["cashboxes"].get(p.cashbox_id) else ""),
    } for p in ret.payments]
    return JSONResponse({
        "id": ret.id,
        "external_id": ret.external_id,
        "status": ret.status or "COMPLETED",
        "cancelled": bool(ret.is_cancelled),
        "cancelled_at": ret.cancelled_at.isoformat() if ret.cancelled_at else None,
        "cancelled_by": ret.cancelled_by or "",
        "cancel_reason": ret.cancel_reason or "",
        "created_at": ret.created_at.isoformat() if ret.created_at else None,
        "returned_at": (ret.returned_at or ret.created_at).isoformat() if (ret.returned_at or ret.created_at) else None,
        "reason": ret.reason or "",
        "total_amount": float(ret.total_amount or 0),
        "discount_amount": float(ret.discount_amount or 0),
        "debt_amount": float(ret.debt_amount or 0),
        "paid_amount": float(ret.paid_amount or 0),
        "currency": ret.currency or "UZS",
        "currency_rate": float(ret.currency_rate or 1),
        "total_amount_cur": float(ret.total_amount_cur) if ret.total_amount_cur is not None else None,
        "debt_amount_cur": float(ret.debt_amount_cur) if ret.debt_amount_cur is not None else None,
        "synced_to_1c": bool(ret.synced_to_1c),
        "onec_document_id": ret.onec_document_id or "",
        "fiscal_status": ret.fiscal_status or "",
        "fiscal_number": ret.fiscal_number or "",
        "terminal_id": ret.terminal_id or "",
        "fiscal_sign": ret.fiscal_sign or "",
        "fiscal_time": ret.fiscal_time or "",
        "sale": {
            "id": sale.id, "external_id": sale.external_id,
            "total_amount": float(sale.total_amount or 0),
        } if sale else None,
        "branch": {"id": extra["branch"].id, "name": extra["branch"].name,
                   "external_id": extra["branch"].external_id or ""} if extra["branch"] else None,
        "customer": {"id": extra["customer"].id, "name": extra["customer"].name,
                     "phone": extra["customer"].phone_number or ""} if extra["customer"] else None,
        "cashier": {"id": extra["cashier"].id, "name": _person_name(extra["cashier"]) or extra["cashier"].username,
                    "username": extra["cashier"].username} if extra["cashier"] else None,
        "approved_by": {"id": extra["approved_user"].id, "name": _person_name(extra["approved_user"]) or extra["approved_user"].username}
                       if extra["approved_user"] else ({"id": None, "name": ret.approved_by_name or ""} if ret.approved_by_name else None),
        "items": items,
        "payments": payments,
        # Bekor qilish tugmasi shu dialogda ham ko'rinsin — sahifadagi qoida bilan bir xil (ruxsat, holat, fiskal)
        "cancel_allowed": bool(can_write(user) and not ret.is_cancelled and ret.fiscal_status != "DONE"),
        "totals": {
            "lines": len(items),
            "units": float(extra["items_qty"]),
            "gross": float(extra["items_gross"]),
            "discount": float(extra["items_discount"]),
            "payments": float(extra["payments_total"]),
        },
    })

@router.get("/returns/{return_id}", response_class=HTMLResponse)
async def return_detail(
    return_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Bitta qaytarishning to'liq sahifasi — sotuv kartasi (`/sales/{id}`) bilan bir tuzilishda.

    Sotuv bo'lsa — unga havola; tovarlar (to'plam surati bilan), to'lovlar, fiskal, 1C, bekor qilish formasi.
    Faqat o'qish (bekor qilish — mavjud `POST /returns/{id}/cancel` orqali)."""
    ret = (await session.execute(
        _scope_returns(
            select(SaleReturn)
            .options(selectinload(SaleReturn.items), selectinload(SaleReturn.payments),
                     selectinload(SaleReturn.sale_rel)),
            user,
        ).where(SaleReturn.id == return_id)
    )).scalar_one_or_none()
    if ret is None:
        return _redirect("/returns", err="Qaytarish topilmadi")
    sale = ret.sale_rel
    extra = await _return_extra_data(session, ret, sale)
    return _render(request, "return_detail.html", user,
                   r=ret, sale=sale,
                   product_info=extra["product_info"], cashier=extra["cashier"],
                   approved_user=extra["approved_user"], cashboxes=extra["cashboxes"],
                   branch=extra["branch"], customer=extra["customer"],
                   items_gross=extra["items_gross"], items_discount=extra["items_discount"],
                   items_qty=extra["items_qty"], payments_total=extra["payments_total"])

@router.post("/returns/{return_id}/cancel")
async def return_cancel_apply(
    return_id: int,
    reason: str = Form(""),
    next: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Qaytarishni bekor qilish (storno) — adashib qaytarilgan chek uchun: yozuv o'chirilmaydi, status
    CANCELLED, tovar ombordan qayta chiqadi, mijozning qaytarishda yopilgan qarzi tiklanadi, 1C ga
    RETURN/CANCEL boradi. Pul bilan qaytarilgan qismni kassir mijozdan qaytarib oladi."""
    back = next if next.startswith("/") and not next.startswith("//") else "/returns"
    if not can_write(user):
        return _redirect(back, err="Bekor qilish huquqi yo'q")
    rq = select(SaleReturn).options(selectinload(SaleReturn.items), selectinload(SaleReturn.payments)).where(SaleReturn.id == return_id)
    if _cid(user) is not None:
        rq = rq.where(SaleReturn.sale_id.in_(_scoped_sale_ids_subq(user)))
    ret = (await session.execute(rq)).scalar_one_or_none()
    if not ret:
        return _redirect(back, err="Qaytarish topilmadi")
    sale = (await session.execute(select(Sale).where(Sale.id == ret.sale_id))).scalar_one_or_none()
    company_id = _cid(user)
    if company_id is None and sale is not None and sale.branch_id is not None:
        company_id = await session.scalar(select(Branch.company_id).where(Branch.id == sale.branch_id))
    try:
        snap = await cancel_return(
            session, ret,
            cancelled_by=user.username or f"user:{user.id}",
            reason=reason, company_id=company_id,
        )
        if snap["already_cancelled"]:
            await session.rollback()
            return _redirect(back, msg="Qaytarish allaqachon bekor qilingan")
        session.add(SyncLog(
            entity_type="RETURN_CANCEL",
            entity_id=str(ret.id),
            direction=SyncDirection.TO_1C,
            status="DONE",
            message=f"{user.username} qaytarishni bekor qildi {ret.external_id}"
                    + (f": {reason.strip()}" if reason.strip() else ""),
            company_id=company_id,
        ))
        await session.commit()
    except ReturnCancelError as e:
        await session.rollback()
        return _redirect(back, err=f"Bekor qilib bo'lmadi: {e}")
    except Exception as e:  # noqa: BLE001 — hech narsa yarim holda qolmasin
        await session.rollback()
        return _redirect(back, err=f"Bekor qilib bo'lmadi: {str(e)[:150]}")
    removed = len(snap["removed_stocks"])
    debt = snap["customer_debt_restored"]
    money_back = sum((p["amount"] for p in snap["reclaimed_payments"]), Decimal("0"))
    return _redirect(
        back,
        msg=(f"Qaytarish {ret.external_id} bekor qilindi: {removed} tovar ombordan chiqdi"
             + (f", mijoz qarzi {debt} ga oshdi" if debt else "")
             + (f", kassir mijozdan {money_back} qaytarib oladi" if money_back else "")
             + ". Kassalar yangi qoldiqni keyingi sinxronizatsiyada oladi."),
    )

@router.get("/returns", response_class=HTMLResponse)
async def returns_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    page = _page(request)
    qp = request.query_params
    today = datetime.now().date()
    today_s = today.strftime("%Y-%m-%d")
    # Kirish bilanoq (filtrsiz ochilganda) — bugungi qaytarishlar (sotuvlar sahifasidagi qoida: `all=1`,
    # filtr, saralash, sahifa yoki eksport bilan ochilgan har qanday havola avvalgidek ishlaydi).
    default_today = not any(k not in ("msg", "err") for k in qp.keys())
    date_from_s = qp.get("date_from", today_s if default_today else "")
    date_to_s = qp.get("date_to", today_s if default_today else "")
    periods = _sales_periods(today)
    period = next((key for key, _, f, t in periods if key != "all" and f == date_from_s and t == date_to_s), "")
    if not period and not date_from_s and not date_to_s:
        period = "all"
    q = qp.get("q", "").strip()
    branch_id = qp.get("branch_id", "")
    synced = qp.get("synced", "")
    status_f = qp.get("status", "")
    if status_f not in ("", "active", "cancelled"):
        status_f = ""
    date_from = _parse_date(date_from_s)
    date_to = _parse_date(date_to_s)

    query = select(SaleReturn).options(selectinload(SaleReturn.items), selectinload(SaleReturn.payments))
    if _cid(user) is not None:
        query = query.where(SaleReturn.sale_id.in_(_scoped_sale_ids_subq(user)))
    if status_f == "active":
        query = query.where(SaleReturn.status != RETURN_STATUS_CANCELLED)
    elif status_f == "cancelled":
        query = query.where(SaleReturn.status == RETURN_STATUS_CANCELLED)
    if q:
        sale_match = select(Sale.id).where(Sale.external_id.ilike(f"%{q}%"))
        query = query.where(
            SaleReturn.external_id.ilike(f"%{q}%") | SaleReturn.sale_id.in_(sale_match)
        )
    if branch_id.isdigit():
        query = query.where(SaleReturn.sale_id.in_(
            select(Sale.id).where(Sale.branch_id == int(branch_id))
        ))
    if synced in ("1", "0"):
        query = query.where(SaleReturn.synced_to_1c.is_(synced == "1"))
    if date_from:
        # Qaytarish vaqti — `returned_at` (kassa bergan), bo'lmasa serverga yozilgan `created_at`
        # (sotuvlardagi `sold_at`/`created_at` naqshi bilan bir xil).
        query = query.where(func.coalesce(SaleReturn.returned_at, SaleReturn.created_at) >= date_from)
    if date_to:
        query = query.where(func.coalesce(SaleReturn.returned_at, SaleReturn.created_at) < date_to + timedelta(days=1))

    order, sort, direction = _sorting(request, {
        "id": SaleReturn.id, "total": SaleReturn.total_amount,
        "created": SaleReturn.created_at, "sale": SaleReturn.sale_id,
    }, "id")

    # Yig'indi — faqat amaldagi (bekor qilinmagan) qaytarishlar; bekor qilinganlar soni alohida
    agg_sub = query.order_by(None).subquery()
    agg = (await session.execute(
        select(func.count().filter(agg_sub.c.status != RETURN_STATUS_CANCELLED),
               func.coalesce(func.sum(agg_sub.c.total_amount).filter(agg_sub.c.status != RETURN_STATUS_CANCELLED), 0),
               func.count().filter(agg_sub.c.status == RETURN_STATUS_CANCELLED))
        .select_from(agg_sub)
    )).first()

    if _export_requested(qp):
        all_rows = (await session.execute(query.order_by(order).limit(10000))).scalars().all()
        return await _xlsx_response(
            "qaytarishlar.xlsx",
            ["ID", "Raqam", "Sotuv ID", "Summa", "Chegirma", "Sabab", "Pozitsiya", "1C", "Vaqt", "Holat", "Bekor qildi", "Bekor sababi"],
            [[r.id, r.external_id, r.sale_id, r.total_amount, r.discount_amount,
              r.reason or "", len(r.items), "ha" if r.synced_to_1c else "yo'q",
              (r.returned_at or r.created_at).strftime("%Y-%m-%d %H:%M") if (r.returned_at or r.created_at) else "",
              "bekor qilingan" if r.is_cancelled else "amalda", r.cancelled_by or "", r.cancel_reason or ""]
             for r in all_rows],
        )

    rows = (await session.execute(
        query.order_by(order).offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)
    )).scalars().all()
    branches = await _branches_for(session, user)
    return _render(request, "returns.html", user,
                   returns=rows[:PER_PAGE], has_next=len(rows) > PER_PAGE, page=page,
                   q=q, branch_id=branch_id, branches=branches, synced=synced, status_f=status_f,
                   date_from=date_from_s, date_to=date_to_s,
                   periods=periods, period=period, default_today=default_today,
                   agg_count=agg[0] if agg else 0, agg_sum=agg[1] if agg else 0, agg_cancelled=agg[2] if agg else 0,
                   sort=sort, dir=direction, qs=_qs(request))

__all__ = ['sales_page', 'sales_analytics_json', 'sales_product_analytics_json', 'sale_detail', 'sale_quick_json', 'sale_cancel_apply', 'sale_delete_apply', 'return_quick_json', 'return_detail', 'return_cancel_apply', 'returns_page']
