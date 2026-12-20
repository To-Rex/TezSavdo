"""Retail admin — Ish sessiyalari va qurilmalar (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/sessions", response_class=HTMLResponse)
async def sessions_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    page = _page(request)
    qp = request.query_params
    user_filter = qp.get("user_id", "")
    app_filter = qp.get("app", "")
    q = qp.get("q", "").strip()
    date_from = _parse_date(qp.get("date_from"))
    date_to = _parse_date(qp.get("date_to"))

    query = select(WorkingSession, User.username).join(User, User.id == WorkingSession.user_id)
    if _cid(user) is not None:
        query = query.where(User.company_id == _cid(user))
    if user_filter:
        query = query.where(WorkingSession.user_id == int(user_filter))
    if app_filter:
        query = query.where(WorkingSession.app == app_filter)
    if q:
        query = query.where(WorkingSession.device_name.ilike(f"%{q}%"))
    if date_from:
        query = query.where(WorkingSession.session >= date_from)
    if date_to:
        query = query.where(WorkingSession.session < date_to + timedelta(days=1))

    order, sort, direction = _sorting(request, {
        "id": WorkingSession.id, "session": WorkingSession.session,
        "device": WorkingSession.device_name, "app": WorkingSession.app,
        "user": User.username,
    }, "id")

    total = await _count_query(session, query)
    if _export_requested(qp):
        all_rows = (await session.execute(query.order_by(order).limit(10000))).all()
        return await _xlsx_response(
            "sessiyalar.xlsx", ["ID", "Foydalanuvchi", "Qurilma", "Ilova", "Vaqt", "Test"],
            [[ws.id, uname or "", ws.device_name, ws.app or "",
              _local_time(ws.session).strftime("%Y-%m-%d %H:%M") if ws.session else "",
              "ha" if ws.is_testing else ""] for ws, uname in all_rows],
        )

    rows = (await session.execute(
        query.order_by(order)
        .offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)
    )).all()

    users_query = select(User).where(User.id.in_(select(WorkingSession.user_id).scalar_subquery()))
    if _cid(user) is not None:
        users_query = users_query.where(User.company_id == _cid(user))
    session_users = (await session.execute(users_query.order_by(User.username))).scalars().all()
    apps_list = [r[0] for r in (await session.execute(
        select(WorkingSession.app).distinct().order_by(WorkingSession.app))).all() if r[0]]
    return _render(request, "sessions.html", user, local_time=_local_time,
                   rows=rows[:PER_PAGE], has_next=len(rows) > PER_PAGE, page=page,
                   total=total, session_users=session_users, apps_list=apps_list,
                   user_filter=user_filter, app_filter=app_filter, q=q,
                   date_from=qp.get("date_from", ""), date_to=qp.get("date_to", ""),
                   sort=sort, dir=direction, qs=_qs(request))

@router.get("/devices", response_class=HTMLResponse)
async def devices_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    page = _page(request)
    qp = request.query_params
    q = qp.get("q", "").strip()
    platform_filter = qp.get("platform", "")
    active_filter = qp.get("active", "")

    query = select(Device, User.username).outerjoin(User, User.id == Device.user_id)
    if _cid(user) is not None:
        query = query.where(User.company_id == _cid(user))
    if q:
        query = query.where(
            Device.name.ilike(f"%{q}%")
            | Device.device_uuid.ilike(f"%{q}%")
            | Device.model.ilike(f"%{q}%")
            | User.username.ilike(f"%{q}%")
        )
    if platform_filter:
        query = query.where(Device.platform == platform_filter)
    if active_filter in ("1", "0"):
        query = query.where(Device.is_active.is_(active_filter == "1"))

    order, sort, direction = _sorting(request, {
        "id": Device.id, "name": Device.name, "platform": Device.platform,
        "model": Device.model, "app_version": Device.app_version,
        "last_seen": Device.last_seen, "user": User.username,
        "active": Device.is_active,
    }, "id")

    total = await _count_query(session, query)
    if _export_requested(qp):
        all_rows = (await session.execute(query.order_by(order).limit(10000))).all()
        return await _xlsx_response(
            "qurilmalar.xlsx",
            ["ID", "Nomi", "UUID", "Platforma", "Model", "OS", "Ilova versiyasi",
             "Foydalanuvchi", "Oxirgi faollik", "Holat"],
            [[d.id, d.name, d.device_uuid, d.platform or "", d.model or "",
              d.os_version or "", d.app_version or "", uname or "",
              d.last_seen.strftime("%Y-%m-%d %H:%M") if d.last_seen else "",
              "aktiv" if d.is_active else "noaktiv"] for d, uname in all_rows],
        )

    rows = (await session.execute(
        query.order_by(order).offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)
    )).all()
    platforms = [r[0] for r in (await session.execute(
        select(Device.platform).distinct().order_by(Device.platform))).all() if r[0]]
    return _render(request, "devices.html", user,
                   rows=rows[:PER_PAGE], has_next=len(rows) > PER_PAGE, page=page,
                   total=total, q=q, platforms=platforms,
                   # kassa har 5 daqiqada o'zini bildiradi (devices/checkin) — shu oraliqda ko'ringani «onlayn»
                   online_since=datetime.now() - device_service.ONLINE_WINDOW,
                   platform_filter=platform_filter, active_filter=active_filter,
                   sort=sort, dir=direction, qs=_qs(request))

__all__ = ['sessions_page', 'devices_page']
