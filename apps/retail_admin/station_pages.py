"""Retail admin — Sotuv nuqtalari (kassa stansiyalari) (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/stations", response_class=HTMLResponse)
async def stations_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    qp = request.query_params
    branch_filter = qp.get("branch", "")
    query = _stations_in_scope(user)
    if branch_filter.isdigit():
        query = query.where(PosStation.branch_id == int(branch_filter))
    elif branch_filter == "none":
        query = query.where(PosStation.branch_id.is_(None))
    stations = (await session.execute(query.order_by(PosStation.branch_id, PosStation.sort_order, PosStation.name))).scalars().all()
    branches = await _branches_for(session, user)
    branch_names = dict((await session.execute(select(Branch.id, Branch.name))).all())
    # Har nuqtaning umumiy ko'rsatkichlari (barcha vaqt): cheklar, tushum, oxirgi sotuv
    stats: dict[int, dict] = {}
    if stations:
        rows = (await session.execute(
            select(Sale.station_id, func.count(Sale.id), func.coalesce(func.sum(Sale.total_amount), 0), func.max(ts_col))
            .where(Sale.station_id.in_([st.id for st in stations]), Sale.deleted_at.is_(None), Sale.status.in_(SOLD_STATUSES))
            .group_by(Sale.station_id)
        )).all()
        stats = {r[0]: {"sales": int(r[1] or 0), "revenue": r[2] or 0, "last": r[3]} for r in rows}
    # Hozir: smena ochiq/yopiq va kassada kim
    now = datetime.now()
    occ_users = await station_service._users_by_id(session, {st.occupied_by for st in stations if station_service.is_occupied(st, now)})
    live = {st.id: {"is_open": st.is_open,
                    "occupant": station_service._cashier_name(occ_users.get(st.occupied_by), st.occupied_by) if station_service.is_occupied(st, now) else None,
                    "since": st.occupied_at if station_service.is_occupied(st, now) else None}
            for st in stations}
    # Filiallar kesimida guruhlash: filial nomi bo'yicha, umumiylar oxirida
    grouped: dict[Optional[int], list] = {}
    for st in stations:
        grouped.setdefault(st.branch_id, []).append(st)
    groups = sorted(
        ({"branch_id": b_id, "branch_name": branch_names.get(b_id, f"#{b_id}") if b_id is not None else "— umumiy —",
          "stations": items} for b_id, items in grouped.items()),
        key=lambda g: (g["branch_id"] is None, g["branch_name"].lower()),
    )
    return _render(request, "stations.html", user, stations=stations, groups=groups, stats=stats, live=live, branches=branches,
                   branch_names=branch_names, branch_filter=branch_filter, qs=_qs(request))

@router.post("/stations/create")
async def station_create(
    name: str = Form(...),
    branch_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/stations", err=READONLY_ERR)
    name = name.strip()
    b_id = int(branch_id) if branch_id.isdigit() else None
    dup = (await session.execute(
        _stations_in_scope(user).where(func.lower(PosStation.name) == name.lower(),
                                       PosStation.branch_id == b_id if b_id is not None else PosStation.branch_id.is_(None))
    )).scalar_one_or_none()
    if dup:
        return _redirect("/stations", err=f"«{name}» bu filialda allaqachon bor")
    session.add(PosStation(name=name, branch_id=b_id))
    await session.commit()
    await station_service.broadcast_list_changed()
    return _redirect("/stations", msg=f"Sotuv nuqtasi «{name}» qo'shildi")

@router.post("/stations/{station_id}/update")
async def station_update(
    station_id: int,
    name: str = Form(...),
    branch_id: str = Form(""),
    sort_order: str = Form("0"),
    back: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    target = f"/stations/{station_id}" if back == "detail" else "/stations"
    if not can_write(user):
        return _redirect(target, err=READONLY_ERR)
    st = (await session.execute(_stations_in_scope(user).where(PosStation.id == station_id))).scalar_one_or_none()
    if st is None:
        return _redirect("/stations", err="Sotuv nuqtasi topilmadi")
    st.name = name.strip()
    st.branch_id = int(branch_id) if branch_id.isdigit() else None
    st.sort_order = int(sort_order) if sort_order.isdigit() else 0
    await session.commit()
    await station_service.broadcast_list_changed()
    return _redirect(target, msg="Saqlandi")

@router.post("/stations/{station_id}/toggle")
async def station_toggle(
    station_id: int,
    back: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    target = f"/stations/{station_id}" if back == "detail" else "/stations"
    if not can_write(user):
        return _redirect(target, err=READONLY_ERR)
    st = (await session.execute(_stations_in_scope(user).where(PosStation.id == station_id))).scalar_one_or_none()
    if st is None:
        return _redirect("/stations", err="Sotuv nuqtasi topilmadi")
    st.is_active = not st.is_active
    await session.commit()
    await station_service.broadcast_list_changed()
    return _redirect(target, msg="Holat o'zgartirildi")

@router.post("/stations/{station_id}/delete")
async def station_delete(
    station_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Ro'yxatdan olib tashlash (soft delete): sotuvlar o'z nuqtasini eslab qoladi."""
    if not can_write(user):
        return _redirect("/stations", err=READONLY_ERR)
    st = (await session.execute(_stations_in_scope(user).where(PosStation.id == station_id))).scalar_one_or_none()
    if st is None:
        return _redirect("/stations", err="Sotuv nuqtasi topilmadi")
    st.deleted_at = datetime.now()
    st.is_active = False
    await session.commit()
    await station_service.broadcast_list_changed()
    return _redirect("/stations", msg=f"«{st.name}» ro'yxatdan olib tashlandi (sotuvlar saqlanadi)")

@router.get("/stations/report", response_class=HTMLResponse)
async def stations_report_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Sotuv nuqtalari kesimida hisobot: cheklar, miqdor, tushum, qaytarishlar, to'lov turlari, kassirlar."""
    qp = request.query_params
    to = _parse_date(qp.get("to")) or datetime.now()
    to_end = (to.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=2)) if qp.get("to") else to + timedelta(days=1)
    from_ = _parse_date(qp.get("from")) or (to - timedelta(days=30))
    branch_filter = qp.get("branch", "")
    scope = int(branch_filter) if branch_filter.isdigit() else None
    cb = None if is_superadmin(user) else list((await session.execute(
        select(Branch.id).where(Branch.id.in_(_company_branch_ids_subq(user)))
    )).scalars().all())
    data = await station_service.station_report(session, scope, from_, to_end, company_branch_ids=cb)
    branches = await _branches_for(session, user)
    branch_names = dict((await session.execute(select(Branch.id, Branch.name))).all())
    if _export_requested(qp):
        return await _xlsx_response(
            "stations_report.xlsx",
            ["Sotuv nuqtasi", "Filial", "Cheklar", "Miqdor", "Tushum", "O'rtacha chek", "Qaytarishlar", "Qaytarilgan"],
            [[r["name"], branch_names.get(r["branch_id"], ""), r["sales"], r["items"], r["revenue"], r["avg_check"], r["returns"], r["returned"]]
             for r in data["rows"]],
        )
    return _render(request, "stations_report.html", user, rows=data["rows"], total_revenue=data["total_revenue"],
                   total_sales=data["total_sales"], branches=branches, branch_names=branch_names,
                   branch_filter=branch_filter, from_=from_.strftime("%Y-%m-%d"), to=to.strftime("%Y-%m-%d"), qs=_qs(request))

@router.get("/shift-reports/{report_id}", response_class=HTMLResponse)
async def shift_report_page(
    report_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Bitta X/Z hisobot — nuqta sahifasidagi ro'yxatdan."""
    from apps.station.models import ShiftReport as _SR
    row = await session.get(_SR, report_id)
    if row is None:
        return _redirect("/stations", err="Hisobot topilmadi")
    st = (await session.execute(select(PosStation).where(PosStation.id == row.station_id))).scalar_one_or_none()
    if st is None or not (is_superadmin(user) or st.branch_id is None or st.branch_id in
                          set((await session.execute(select(Branch.id).where(Branch.id.in_(company_branch_ids(user))))).scalars().all())):
        return _redirect("/stations", err="Hisobot topilmadi")
    return _render(request, "shift_report.html", user, r=row, st=st)

@router.get("/stations/{station_id}", response_class=HTMLResponse)
async def station_detail(
    station_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Bitta sotuv nuqtasi: ma'lumotlari, barcha vaqt va davr ko'rsatkichlari, to'lov turlari,
    kassirlar, kunlik dinamika va oxirgi cheklar (har biri sotuv sahifasiga olib boradi)."""
    st = (await session.execute(_stations_in_scope(user).where(PosStation.id == station_id))).scalar_one_or_none()
    if st is None:
        return _redirect("/stations", err="Sotuv nuqtasi topilmadi")
    qp = request.query_params
    to = _parse_date(qp.get("to")) or datetime.now()
    to_end = (to.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=2)) if qp.get("to") else to + timedelta(days=1)
    from_ = _parse_date(qp.get("from")) or (to - timedelta(days=30))
    branch_names = dict((await session.execute(select(Branch.id, Branch.name))).all())
    branches = await _branches_for(session, user)

    # Davr ko'rsatkichlari — hisobot xizmatidan shu nuqtaning qatori
    cb = None if is_superadmin(user) else list((await session.execute(
        select(Branch.id).where(Branch.id.in_(_company_branch_ids_subq(user)))
    )).scalars().all())
    data = await station_service.station_report(session, None, from_, to_end, company_branch_ids=cb)
    row = next((r for r in data["rows"] if r["station_id"] == st.id), None) or {
        "sales": 0, "items": 0, "revenue": 0, "avg_check": 0, "returns": 0, "returned": 0, "by_payment": [], "by_cashier": [],
    }

    # Barcha vaqt: cheklar, tushum, birinchi va oxirgi sotuv
    life = (await session.execute(
        select(func.count(Sale.id), func.coalesce(func.sum(Sale.total_amount), 0), func.min(ts_col), func.max(ts_col))
        .where(Sale.station_id == st.id, Sale.deleted_at.is_(None), Sale.status.in_(SOLD_STATUSES))
    )).one()
    lifetime = {"sales": int(life[0] or 0), "revenue": life[1] or 0, "first": life[2], "last": life[3]}

    # Kunlik dinamika (davr ichida)
    day_col = func.date(ts_col)
    daily = (await session.execute(
        select(day_col, func.count(Sale.id), func.coalesce(func.sum(Sale.total_amount), 0))
        .where(_sales_filter(None, from_, to_end), Sale.station_id == st.id)
        .group_by(day_col).order_by(day_col.desc())
    )).all()
    days = [{"day": d, "sales": int(n or 0), "revenue": rev or 0} for d, n, rev in daily]

    # Oxirgi cheklar (davr ichida, holatidan qat'i nazar — bekor qilinganlari ham ko'rinadi)
    sales = (await session.execute(
        select(Sale).options(selectinload(Sale.payments))
        .where(Sale.station_id == st.id, Sale.deleted_at.is_(None), ts_col >= from_, ts_col < to_end)
        .order_by(ts_col.desc()).limit(100)
    )).scalars().all()
    cashier_ids = {s.cashier_id for s in sales if s.cashier_id is not None}
    users = {u.id: u for u in (await session.execute(select(User).where(User.id.in_(cashier_ids)))).scalars().all()} if cashier_ids else {}
    recent = [{
        "id": s.id, "external_id": s.external_id, "at": s.sold_at or s.created_at,
        "cashier": station_service._cashier_name(users.get(s.cashier_id), s.cashier_id),
        "total": s.total_amount, "discount": s.discount_amount, "status": getattr(s.status, "value", str(s.status)),
        "payments": ", ".join(f"{getattr(p.payment_type, 'value', p.payment_type)} {_money(p.amount)}" for p in s.payments) or "—",
    } for s in sales]
    now = datetime.now()
    live_rows = await station_service.station_live(session, None, now, company_branch_ids=cb, station_id=st.id)
    live = live_rows[0] if live_rows else None
    return _render(request, "station_detail.html", user, shift_reports=await _shift_reports_for(session, st.id), st=st, row=row, lifetime=lifetime, days=days, recent=recent, live=live,
                   now=now, branches=branches, branch_names=branch_names, from_=from_.strftime("%Y-%m-%d"), to=to.strftime("%Y-%m-%d"),
                   qs=_qs(request))

@router.post("/stations/{station_id}/open")
async def station_open(
    station_id: int,
    back: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Smenani ochish: shu vaqtdan sotish mumkin, jonli ko'rsatkichlar shu vaqtdan."""
    target = f"/stations/{station_id}" if back == "detail" else "/stations"
    if not can_write(user):
        return _redirect(target, err=READONLY_ERR)
    st = (await session.execute(_stations_in_scope(user).where(PosStation.id == station_id))).scalar_one_or_none()
    if st is None:
        return _redirect("/stations", err="Sotuv nuqtasi topilmadi")
    if not st.is_open:
        st.is_open = True
        st.opened_at = datetime.now()
        st.opened_by = await _tenant_user_id(session, user)
        await session.commit()
        await station_service.broadcast_status(session, st, datetime.now())
    return _redirect(target, msg=f"«{st.name}» smenasi ochildi")

@router.post("/stations/{station_id}/close")
async def station_close(
    station_id: int,
    back: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Smenani yopish: kassa dasturi sotishni to'xtatadi (kassir kirib turishi mumkin)."""
    target = f"/stations/{station_id}" if back == "detail" else "/stations"
    if not can_write(user):
        return _redirect(target, err=READONLY_ERR)
    st = (await session.execute(_stations_in_scope(user).where(PosStation.id == station_id))).scalar_one_or_none()
    if st is None:
        return _redirect("/stations", err="Sotuv nuqtasi topilmadi")
    if st.is_open:
        st.is_open = False
        st.closed_at = datetime.now()
        st.closed_by = await _tenant_user_id(session, user)
        await session.commit()
        await station_service.broadcast_status(session, st, datetime.now())
    return _redirect(target, msg=f"«{st.name}» smenasi yopildi")

@router.post("/stations/{station_id}/release")
async def station_release(
    station_id: int,
    back: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Bandlikni majburan olib tashlash: kassir kompyuteri o'chib/buzilib qolganda boshqa qurilma kira olsin."""
    target = f"/stations/{station_id}" if back == "detail" else "/stations"
    if not can_write(user):
        return _redirect(target, err=READONLY_ERR)
    st = (await session.execute(_stations_in_scope(user).where(PosStation.id == station_id))).scalar_one_or_none()
    if st is None:
        return _redirect("/stations", err="Sotuv nuqtasi topilmadi")
    st.occupied_by = None
    st.occupied_device = None
    st.occupied_at = None
    st.occupied_seen_at = None
    await session.commit()
    await station_service.broadcast_status(session, st, datetime.now())
    return _redirect(target, msg=f"«{st.name}» bo'shatildi")

__all__ = ['stations_page', 'station_create', 'station_update', 'station_toggle', 'station_delete', 'stations_report_page', 'shift_report_page', 'station_detail', 'station_open', 'station_close', 'station_release']
