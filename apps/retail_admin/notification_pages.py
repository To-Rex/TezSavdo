"""Retail admin — Bildirishnomalar (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/notifications", response_class=HTMLResponse)
async def notifications_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    page = _page(request)
    qp = request.query_params
    q = qp.get("q", "").strip()
    company_filter = qp.get("company", "")
    role_filter = qp.get("role", "")

    query = _scope_by_company(select(Notification), Notification, user)
    if q:
        query = query.where(
            Notification.title.ilike(f"%{q}%")
            | Notification.message.ilike(f"%{q}%")
            | Notification.author.ilike(f"%{q}%")
        )
    if is_superadmin(user) and company_filter:
        if company_filter == "none":
            query = query.where(Notification.company_id.is_(None))
        elif company_filter.isdigit():
            query = query.where(Notification.company_id == int(company_filter))
    if role_filter:
        if role_filter == "all":
            query = query.where(Notification.user_type.is_(None))
        else:
            query = query.where(Notification.user_type == role_filter)

    order, sort, direction = _sorting(request, {
        "id": Notification.id, "title": Notification.title,
        "author": Notification.author, "created": Notification.created_at,
    }, "id")

    total = await _count_query(session, query)
    if _export_requested(qp):
        cnames = dict((await session.execute(select(Company.id, Company.name))).all())
        all_rows = (await session.execute(query.order_by(order).limit(10000))).scalars().all()
        return await _xlsx_response(
            "bildirishnomalar.xlsx",
            ["ID", "Sarlavha", "Matn", "Muallif", "Rol", "Kompaniya", "Sana"],
            [[n.id, n.title, (n.message or "")[:1000], n.author or "",
              n.user_type or "barchasi", cnames.get(n.company_id, ""), n.date or ""]
             for n in all_rows],
        )

    rows = (await session.execute(
        query.order_by(order).offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)
    )).scalars().all()
    companies = []
    if is_superadmin(user):
        companies = (await session.execute(select(Company).order_by(Company.name))).scalars().all()
    company_names = dict((await session.execute(select(Company.id, Company.name))).all())
    # Sahifa tepasidagi raqamlar (filtrsiz, faqat ko'rinish uchun): jami, hammaga, oxirgisi qachon
    n_all, n_everyone, last_at = (await session.execute(_scope_by_company(
        select(func.count(Notification.id), func.count(Notification.id).filter(Notification.user_type.is_(None)),
               func.max(Notification.created_at)), Notification, user))).one()
    return _render(request, "notifications.html", user,
                   notifications=rows[:PER_PAGE], has_next=len(rows) > PER_PAGE,
                   page=page, total=total, q=q, companies=companies,
                   company_filter=company_filter, role_filter=role_filter,
                   company_names=company_names, roles=role_order(ALL_ROLE_VALUES), role_labels=ROLE_LABELS,
                   overview={"all": n_all or 0, "everyone": n_everyone or 0, "last_at": last_at},
                   sort=sort, dir=direction, qs=_qs(request))

@router.post("/notifications/create")
async def notification_create(
    title: str = Form(...),
    message: str = Form(""),
    author: str = Form(""),
    user_type: str = Form(""),
    company_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/notifications", err=READONLY_ERR)
    cid = int(company_id) if (is_superadmin(user) and company_id) else user.company_id
    session.add(Notification(
        title=title.strip(),
        message=message.strip() or None,
        author=author.strip() or user.username,
        user_type=user_type.strip() or None,
        company_id=cid,
        date=datetime.now().strftime("%d.%m.%Y"),
    ))
    await session.commit()
    return _redirect("/notifications", msg="Bildirishnoma yuborildi")

@router.post("/notifications/{notification_id}/delete")
async def notification_delete(
    notification_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/notifications", err=READONLY_ERR)
    notification = (await session.execute(
        select(Notification).where(Notification.id == notification_id))).scalar_one_or_none()
    if notification and _company_ok(user, notification.company_id):
        await session.delete(notification)
        await session.commit()
    return _redirect("/notifications", msg="O'chirildi")

__all__ = ['notifications_page', 'notification_create', 'notification_delete']
