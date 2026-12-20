"""Retail admin — Savatdan o‘chirilganlar (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/cart-removals", response_class=HTMLResponse)
async def cart_removals_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Kassa savatidan sotilmasdan chiqib ketgan tovarlar: aynan qaysi tovar, qancha, kim, qayerda, qachon,
    savat sotilgan bo'lsa qaysi chekdan. Kirishda — bugun; kassir, tovar va turlar bo'yicha yig'indilar;
    Excel. Faqat o'qish."""
    page = _page(request)
    qp = request.query_params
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
    q = qp.get("q", "").strip()
    branch_id = qp.get("branch_id", "")
    cashier_id = qp.get("cashier_id", "")
    station_id = qp.get("station_id", "")
    kind = qp.get("kind", "")
    linked = qp.get("linked", "")
    show_undone = qp.get("undone", "") == "1"

    query = _scope_removals(select(CartRemoval), user)
    if q:
        like = f"%{q}%"
        query = query.where(CartRemoval.product_name.ilike(like) | CartRemoval.barcode.ilike(like)
                            | CartRemoval.sale_external_id.ilike(like))
    if branch_id.isdigit():
        query = query.where(CartRemoval.branch_id == int(branch_id))
    if cashier_id.isdigit():
        query = query.where(CartRemoval.cashier_id == int(cashier_id))
    if station_id.isdigit():
        query = query.where(CartRemoval.station_id == int(station_id))
    if kind in cart_removal_export.KIND_LABELS:
        query = query.where(CartRemoval.kind == kind)
    if linked == "sold":
        query = query.where(CartRemoval.sale_external_id.is_not(None))
    elif linked == "unsold":
        query = query.where(CartRemoval.sale_external_id.is_(None))
    if not show_undone:
        query = query.where(CartRemoval.undone.is_(False))
    if date_from:
        query = query.where(CartRemoval.happened_at >= date_from)
    if date_to:
        query = query.where(CartRemoval.happened_at < date_to + timedelta(days=1))

    order, sort, direction = _sorting(request, {
        "time": CartRemoval.happened_at, "amount": CartRemoval.amount, "qty": CartRemoval.quantity,
    }, "time")

    sub = query.order_by(None).subquery()
    live = sub.c.undone.is_(False)
    agg = (await session.execute(select(
        func.count(), func.coalesce(func.sum(sub.c.amount), 0),
        func.count(func.distinct(sub.c.cashier_id)), func.count(func.distinct(sub.c.product_id)),
        func.count().filter(sub.c.sale_external_id.is_not(None)),
        func.count(func.distinct(sub.c.sale_external_id)),
    ).select_from(sub).where(live))).first()
    by_cashier_rows = (await session.execute(
        select(sub.c.cashier_id, func.max(sub.c.cashier_name), func.count(), func.coalesce(func.sum(sub.c.amount), 0))
        .where(live).group_by(sub.c.cashier_id).order_by(func.sum(sub.c.amount).desc()).limit(30)
    )).all()
    by_product = (await session.execute(
        select(sub.c.product_id, func.max(sub.c.product_name), func.max(sub.c.barcode), func.count(),
               func.coalesce(func.sum(sub.c.quantity), 0), func.coalesce(func.sum(sub.c.amount), 0))
        .where(live).group_by(sub.c.product_id).order_by(func.sum(sub.c.amount).desc()).limit(15)
    )).all()
    by_kind = dict((k, (int(n or 0), a or 0)) for k, n, a in (await session.execute(
        select(sub.c.kind, func.count(), func.coalesce(func.sum(sub.c.amount), 0)).where(live).group_by(sub.c.kind)
    )).all())

    async def names_of(rows):
        user_ids = {r.cashier_id for r in rows if r.cashier_id} | {c[0] for c in by_cashier_rows if c[0]}
        users = {u.id: u for u in (await session.execute(select(User).where(User.id.in_(user_ids)))).scalars().all()} if user_ids else {}
        st_ids = {r.station_id for r in rows if r.station_id}
        stations = dict((await session.execute(select(PosStation.id, PosStation.name).where(PosStation.id.in_(st_ids)))).all()) if st_ids else {}
        exts = {r.sale_external_id for r in rows if r.sale_external_id}
        sales = dict((await session.execute(select(Sale.external_id, Sale.id).where(Sale.external_id.in_(exts)))).all()) if exts else {}
        return users, stations, sales

    if qp.get("format") == "xlsx":
        export = (await session.execute(query.order_by(order).limit(200000))).scalars().all()
        users, stations, sales = await names_of(export)
        branch_names = dict((await session.execute(select(Branch.id, Branch.name))).all())
        company = ""
        if _cid(user) is not None:
            company = (await session.execute(select(Company.name).where(Company.id == _cid(user)))).scalar() or ""
        data = cart_removal_export.ExportData(
            company=company,
            filters="; ".join(f"{k}: {v}" for k, v in {
                "qidiruv": q, "filial": branch_id, "kassir": cashier_id, "sotuv nuqtasi": station_id, "turi": kind,
                "chek": linked, "sanadan": date_from_s, "sanagacha": date_to_s, "bekor qilinganlar": "ha" if show_undone else "",
            }.items() if v),
            rows=[cart_removal_export.ExportRow(
                id=r.id, happened_at=r.happened_at, kind=r.kind, product_id=r.product_id, product_name=r.product_name,
                barcode=r.barcode or "", quantity=r.quantity, price=r.price, amount=r.amount,
                cashier=_removal_cashier_name(users.get(r.cashier_id), r.cashier_name, r.cashier_id),
                station=stations.get(r.station_id, "") or "", branch=branch_names.get(r.branch_id, "") or "",
                sale_id=sales.get(r.sale_external_id), sale_external_id=r.sale_external_id or "", cart_id=r.cart_id or "",
                undone=bool(r.undone),
            ) for r in export],
        )
        content = await run_in_threadpool(cart_removal_export.build_workbook, data)
        return Response(content=content, media_type=cart_removal_export.XLSX_MEDIA_TYPE,
                        headers={"Content-Disposition": f'attachment; filename="{cart_removal_export.export_filename()}"'})

    rows = (await session.execute(query.order_by(order, CartRemoval.id.desc()).offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1))).scalars().all()
    users, stations, sales = await names_of(rows)
    total_amount = agg[1] if agg else 0
    by_cashier = [{
        "id": cid, "name": _removal_cashier_name(users.get(cid), stored, cid), "count": int(n or 0), "amount": a or 0,
        "share": (float(a or 0) / float(total_amount) * 100) if total_amount else 0,
    } for cid, stored, n, a in by_cashier_rows]
    cashier_options = (await session.execute(
        _scope_removals(select(CartRemoval.cashier_id, func.max(CartRemoval.cashier_name)), user)
        .where(CartRemoval.cashier_id.is_not(None)).group_by(CartRemoval.cashier_id)
    )).all()
    opt_users = {u.id: u for u in (await session.execute(
        select(User).where(User.id.in_([c[0] for c in cashier_options] or [0]))
    )).scalars().all()}
    cashiers = sorted(((cid, _removal_cashier_name(opt_users.get(cid), stored, cid)) for cid, stored in cashier_options), key=lambda x: x[1].lower())
    station_options = (await session.execute(
        select(PosStation.id, PosStation.name).where(PosStation.id.in_(
            _scope_removals(select(CartRemoval.station_id), user).where(CartRemoval.station_id.is_not(None)).scalar_subquery()
        )).order_by(PosStation.name)
    )).all()
    return _render(request, "cart_removals.html", user,
                   rows=rows[:PER_PAGE], has_next=len(rows) > PER_PAGE, page=page,
                   users=users, stations=stations, sales=sales, cashier_name=_removal_cashier_name,
                   kinds=cart_removal_export.KIND_LABELS, by_kind=by_kind, by_cashier=by_cashier, by_product=by_product,
                   agg_count=agg[0] if agg else 0, agg_sum=total_amount, agg_cashiers=agg[2] if agg else 0,
                   agg_products=agg[3] if agg else 0, agg_linked=agg[4] if agg else 0, agg_receipts=agg[5] if agg else 0,
                   q=q, branch_id=branch_id, cashier_id=cashier_id, station_id=station_id, kind=kind, linked=linked,
                   show_undone=show_undone, branches=await _branches_for(session, user), cashiers=cashiers,
                   station_options=station_options, periods=periods, period=period,
                   date_from=date_from_s, date_to=date_to_s, sort=sort, dir=direction,
                   qs=_qs(request, {"date_from": date_from_s, "date_to": date_to_s} if default_today else None))

__all__ = ['cart_removals_page']
