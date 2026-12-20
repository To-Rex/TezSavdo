"""Retail admin — Mobil ilovalar va versiyalar (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/apps", response_class=HTMLResponse)
async def apps_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    qp = request.query_params
    q = qp.get("q", "").strip()

    order, sort, direction = _sorting(request, {
        "id": App.id, "name": App.name, "tag": App.tag, "created": App.created_at,
    }, "id", "asc")

    query = select(App).options(selectinload(App.versions))
    if q:
        query = query.where(App.name.ilike(f"%{q}%") | App.tag.ilike(f"%{q}%"))
    apps = (await session.execute(query.order_by(order))).scalars().all()

    if _export_requested(qp):
        return await _xlsx_response(
            "ilova_versiyalari.xlsx",
            ["Ilova", "Tag", "Versiya", "Build", "Majburiy", "Sarlavha", "URL", "Sana"],
            [[a.name, a.tag or "", v.version, v.build_number,
              "ha" if v.force_update else "yo'q", v.title or "", v.update_url or "",
              v.created_at.strftime("%Y-%m-%d") if v.created_at else ""]
             for a in apps
             for v in sorted(a.versions, key=lambda x: x.build_number, reverse=True)],
        )

    return _render(request, "apps.html", user, apps=apps, q=q,
                   sort=sort, dir=direction, qs=_qs(request))

@router.post("/apps/create")
async def app_create(
    name: str = Form(...),
    tag: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/apps", err=READONLY_ERR)
    session.add(App(name=name.strip(), tag=tag.strip() or None))
    await session.commit()
    return _redirect("/apps", msg="Ilova qo'shildi")

@router.post("/apps/{app_id}/versions/create")
async def app_version_create(
    app_id: int,
    version: str = Form(...),
    build_number: str = Form("1"),
    title: str = Form(""),
    update_url: str = Form(""),
    message: str = Form(""),
    force_update: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/apps", err=READONLY_ERR)
    app_row = (await session.execute(select(App).where(App.id == app_id))).scalar_one_or_none()
    if not app_row:
        return _redirect("/apps", err="Ilova topilmadi")
    session.add(Version(
        app_id=app_id,
        version=version.strip(),
        build_number=int(build_number) if build_number.isdigit() else 1,
        title=title.strip() or None,
        update_url=update_url.strip() or None,
        message=message.strip() or None,
        force_update=bool(force_update),
    ))
    await session.commit()
    return _redirect("/apps", msg="Versiya qo'shildi")

@router.post("/apps/versions/{version_id}/delete")
async def app_version_delete(
    version_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/apps", err=READONLY_ERR)
    row = (await session.execute(select(Version).where(Version.id == version_id))).scalar_one_or_none()
    if row:
        await session.delete(row)
        await session.commit()
    return _redirect("/apps", msg="Versiya o'chirildi")

@router.post("/apps/{app_id}/delete")
async def app_delete(
    app_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/apps", err="Faqat SUPERADMIN o'chira oladi")
    row = (await session.execute(
        select(App).options(selectinload(App.versions)).where(App.id == app_id)
    )).scalar_one_or_none()
    if row:
        for v in row.versions:
            await session.delete(v)
        await session.delete(row)
        await session.commit()
    return _redirect("/apps", msg="Ilova o'chirildi")

__all__ = ['apps_page', 'app_create', 'app_version_create', 'app_version_delete', 'app_delete']
