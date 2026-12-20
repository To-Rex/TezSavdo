"""Retail admin — Katalog: kategoriyalar va brendlar (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/catalog", response_class=HTMLResponse)
async def catalog_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    qp = request.query_params
    q = qp.get("q", "").strip()
    raw_tab = qp.get("tab", "").strip().lower()
    if raw_tab in ("categories", "brands"):
        active_tab = raw_tab
    elif ("bsort" in qp or "bdir" in qp) and "csort" not in qp and "cdir" not in qp:
        active_tab = "brands"
    else:
        active_tab = "categories"

    cat_order, cat_sort, cat_dir = _sorting(request, {
        "id": Category.id, "name": Category.name, "external_id": Category.external_id,
        "code": Category.code,
    }, "name", "asc", key_param="csort", dir_param="cdir")
    brand_order, brand_sort, brand_dir = _sorting(request, {
        "id": Brand.id, "name": Brand.name, "external_id": Brand.external_id,
    }, "name", "asc", key_param="bsort", dir_param="bdir")

    cat_query = _scope_by_company(
        select(Category).where(Category.deleted_at.is_(None)), Category, user)
    brand_query = _scope_by_company(
        select(Brand).where(Brand.deleted_at.is_(None)), Brand, user)
    if q:
        cat_query = cat_query.where(
            Category.name.ilike(f"%{q}%") | Category.external_id.ilike(f"%{q}%"))
        brand_query = brand_query.where(
            Brand.name.ilike(f"%{q}%") | Brand.external_id.ilike(f"%{q}%"))

    categories = (await session.execute(cat_query.order_by(cat_order))).scalars().all()
    brands = (await session.execute(brand_query.order_by(brand_order))).scalars().all()

    # Har bir kategoriya/brend bo'yicha tovarlar soni
    cat_counts = dict((await session.execute(
        _scope_by_company(
            select(Product.category_id, func.count()).where(Product.deleted_at.is_(None)),
            Product, user,
        ).group_by(Product.category_id)
    )).all())
    brand_counts = dict((await session.execute(
        _scope_by_company(
            select(Product.brand_id, func.count()).where(Product.deleted_at.is_(None)),
            Product, user,
        ).group_by(Product.brand_id)
    )).all())
    cat_names = {c.id: c.name for c in categories}

    if _export_requested(qp):
        what = qp.get("what", "categories")
        if what == "brands":
            return await _xlsx_response(
                "brendlar.xlsx", ["ID", "Nomi", "1C kodi", "Tovarlar"],
                [[b.id, b.name, b.external_id or "", brand_counts.get(b.id, 0)] for b in brands])
        return await _xlsx_response(
            "kategoriyalar.xlsx", ["ID", "Nomi", "1C kodi", "Ota kategoriya", "Tovarlar"],
            [[c.id, c.name, c.external_id or "", cat_names.get(c.parent_id, ""),
              cat_counts.get(c.id, 0)] for c in categories])

    from apps.product import brand_images as brand_img_mod
    from apps.product import category_images
    tid_now = tenancy.current_tenant_id()
    cat_images = {c.id: category_images.image_url(tid_now, c.id, c.image_updated_at) for c in categories if c.image_updated_at}
    brand_images = {b.id: brand_img_mod.image_url(tid_now, b.id, b.image_updated_at) for b in brands if b.image_updated_at}
    all_categories = categories if not q else (await session.execute(
        _scope_by_company(select(Category).where(Category.deleted_at.is_(None)), Category, user)
        .order_by(Category.name.asc())
    )).scalars().all()
    cat_visual_count = sum(1 for c in categories if c.image_updated_at or c.icon)
    brand_visual_count = sum(1 for b in brands if b.image_updated_at)
    return _render(request, "catalog.html", user, categories=categories, all_categories=all_categories,
                   brands=brands, q=q, active_tab=active_tab, cat_counts=cat_counts, brand_counts=brand_counts,
                   cat_names=cat_names, cat_images=cat_images, brand_images=brand_images,
                   cat_visual_count=cat_visual_count, brand_visual_count=brand_visual_count,
                   preset_colors=category_images.PRESET_COLORS,
                   icon_groups=category_images.icon_groups(),
                   icon_svg_map=category_images.icon_svg_map(),
                   icon_labels=category_images.icon_labels(),
                   cat_sort=cat_sort, cat_dir=cat_dir,
                   brand_sort=brand_sort, brand_dir=brand_dir, qs=_qs(request))

@router.post("/catalog/category")
async def category_create(
    request: Request,
    name: str = Form(...),
    parent_id: str = Form(""),
    external_id: str = Form(""),
    code: str = Form(""),
    color: str = Form(""),
    icon: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    from apps.product import category_images

    if not can_write(user):
        return _redirect("/catalog", err=READONLY_ERR)
    file = await _form_upload(request)
    raw_color = (color or "").strip()
    norm_color = category_images.normalize_color(raw_color)
    if raw_color and norm_color is None:
        return _redirect("/catalog", err="Rang formati noto'g'ri: 6 yoki 8 ta hex belgi, masalan F8D7E3")
    raw_icon = (icon or "").strip()
    norm_icon = category_images.normalize_icon(raw_icon)
    if raw_icon and norm_icon is None:
        return _redirect("/catalog", err="Tanlangan ikonka topilmadi")
    category = Category(
        name=name.strip(),
        company_id=user.company_id,
        parent_id=int(parent_id) if parent_id and str(parent_id).isdigit() else None,
        external_id=external_id.strip() or None,
        code=code.strip()[:50] or None,
        color=norm_color,
        icon=norm_icon,
    )
    session.add(category)
    if file is not None and getattr(file, "filename", ""):
        data = await file.read(10 * 1024 * 1024 + 1)
        if data:
            tid = tenancy.current_tenant_id()
            if tid is None:
                return _redirect("/catalog", err="Avval kompaniya tanlang")
            await session.flush()
            try:
                await category_images.save(tid, category, data)
            except HTTPException as e:
                await session.rollback()
                return _redirect("/catalog", err=str(e.detail))
    await session.commit()
    return _redirect("/catalog", msg="Kategoriya qo'shildi")

@router.post("/catalog/brand")
async def brand_create(
    request: Request,
    name: str = Form(...),
    external_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    from apps.product import brand_images

    if not can_write(user):
        return _redirect("/catalog?tab=brands", err=READONLY_ERR)
    file = await _form_upload(request)
    brand = Brand(
        name=name.strip(),
        company_id=user.company_id,
        external_id=external_id.strip() or None,
    )
    session.add(brand)
    if file is not None and getattr(file, "filename", ""):
        data = await file.read(10 * 1024 * 1024 + 1)
        if data:
            tid = tenancy.current_tenant_id()
            if tid is None:
                return _redirect("/catalog?tab=brands", err="Avval kompaniya tanlang")
            await session.flush()
            try:
                await brand_images.save(tid, brand, data)
            except HTTPException as e:
                await session.rollback()
                return _redirect("/catalog?tab=brands", err=str(e.detail))
    await session.commit()
    return _redirect("/catalog?tab=brands", msg="Brend qo'shildi")

__all__ = ['catalog_page', 'category_create', 'brand_create']
