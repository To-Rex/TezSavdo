"""Retail admin — Kassalar (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/cashboxes", response_class=HTMLResponse)
async def cashboxes_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    qp = request.query_params
    q = qp.get("q", "").strip()
    branch_filter = qp.get("branch", "")
    active_filter = qp.get("active", "")

    order_by, sort, direction = _sorting(request, {
        "id": Cashbox.id, "name": Cashbox.name,
        "external_id": Cashbox.external_id, "branch": Cashbox.branch_id,
        "active": Cashbox.is_active, "order": Cashbox.sort_order,
    }, "order", "asc")

    query = _cashboxes_in_scope(user)
    if branch_filter:
        if branch_filter == "none":
            query = query.where(Cashbox.branch_id.is_(None))
        elif branch_filter.isdigit():
            query = query.where(Cashbox.branch_id == int(branch_filter))
    if active_filter in ("1", "0"):
        query = query.where(Cashbox.is_active == (active_filter == "1"))
    if q:
        query = query.where(
            Cashbox.name.ilike(f"%{q}%") | Cashbox.external_id.ilike(f"%{q}%")
        )

    # Teng o'rinlar id bo'yicha — avvalgi tartib saqlanadi
    cashboxes = (await session.execute(query.order_by(order_by, Cashbox.id))).scalars().all()
    branches = await _branches_for(session, user)
    branch_names = dict((await session.execute(select(Branch.id, Branch.name))).all())

    if _export_requested(qp):
        return await _xlsx_response(
            "cashboxes.xlsx", ["ID", "Nomi", "Turi", "1C kodi", "Filial", "Holat", "O'rin"],
            [[c.id, c.name, c.type or "", c.external_id or "", branch_names.get(c.branch_id, ""),
              "aktiv" if c.is_active else "noaktiv", c.sort_order + 1] for c in cashboxes],
        )

    # Ko'chirish tugmalari faqat tartib bo'yicha ko'rinishda ma'noli
    return _render(request, "cashboxes.html", user, cashboxes=cashboxes,
                   branches=branches, branch_names=branch_names, cashbox_types=CASHBOX_TYPES,
                   q=q, branch_filter=branch_filter, active_filter=active_filter,
                   sort=sort, dir=direction, qs=_qs(request),
                   reorderable=(sort == "order" and direction == "asc"
                                and not (q or branch_filter or active_filter)))

@router.post("/cashboxes/{cashbox_id}/move")
async def cashbox_move(
    cashbox_id: int,
    to: str = Form(...),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Kassani ro'yxatda ko'chirish: to = up | down | top | bottom | <o'rin, 1 dan>.
    Butun ro'yxat qayta raqamlanadi (0..n-1), shuning uchun tartib har doim aniq."""
    if not can_write(user):
        return _redirect("/cashboxes", err=READONLY_ERR)
    ordered = list((await session.execute(
        _cashboxes_in_scope(user).order_by(Cashbox.sort_order, Cashbox.id)
    )).scalars().all())
    index = next((i for i, c in enumerate(ordered) if c.id == cashbox_id), None)
    if index is None:
        return _redirect("/cashboxes", err="Kassa topilmadi")
    to = to.strip().lower()
    if to == "up":
        target = index - 1
    elif to == "down":
        target = index + 1
    elif to == "top":
        target = 0
    elif to == "bottom":
        target = len(ordered) - 1
    elif to.isdigit() and int(to) >= 1:
        target = int(to) - 1
    else:
        return _redirect("/cashboxes", err="O'rin noto'g'ri")
    target = max(0, min(len(ordered) - 1, target))
    moved = ordered.pop(index)
    ordered.insert(target, moved)
    for position, cashbox in enumerate(ordered):
        cashbox.sort_order = position
    await session.commit()
    return _redirect("/cashboxes", msg=f"«{moved.name}» — {target + 1}-o'rin")

@router.post("/cashboxes/create")
async def cashbox_create(
    name: str = Form(...),
    branch_id: str = Form(""),
    external_id: str = Form(""),
    type: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/cashboxes", err=READONLY_ERR)
    try:
        cashbox_type = normalize_cashbox_type(type)
    except ValueError:
        return _redirect("/cashboxes", err="Kassa turi noto'g'ri")
    session.add(Cashbox(
        name=name.strip(),
        branch_id=int(branch_id) if branch_id else user.branch_id,
        external_id=external_id.strip() or None,
        type=cashbox_type,
    ))
    await session.commit()
    return _redirect("/cashboxes", msg="Kassa qo'shildi")

@router.post("/cashboxes/{cashbox_id}/toggle")
async def cashbox_toggle(
    cashbox_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/cashboxes", err=READONLY_ERR)
    cashbox = (await session.execute(select(Cashbox).where(Cashbox.id == cashbox_id))).scalar_one_or_none()
    if cashbox:
        cashbox.is_active = not cashbox.is_active
        await session.commit()
    return _redirect("/cashboxes", msg="Holat o'zgartirildi")

__all__ = ['cashboxes_page', 'cashbox_move', 'cashbox_create', 'cashbox_toggle']
