"""Retail admin — Tahrirlash (update) endpointlari (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.post("/customers/{customer_id}/update")
async def customer_update(
    customer_id: int,
    name: str = Form(...),
    phone_number: str = Form(""),
    card_number: str = Form(""),
    address: str = Form(""),
    is_supplier: str = Form(""),
    phone_number1: str = Form(""),
    gender: str = Form(""),
    birth_date: str = Form(""),
    age: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/customers", err=READONLY_ERR)
    customer = (await session.execute(
        select(Customer).where(Customer.id == customer_id))).scalar_one_or_none()
    if not customer or not _company_ok(user, customer.company_id):
        return _redirect("/customers", err="Mijoz topilmadi")
    try:
        customer.gender = normalize_gender(gender)
        # Sana kiritilgan — aniq; faqat yosh — taxminiy sana; ikkalasi bo'sh — tozalanadi.
        # Yosh o'zgarmagan bo'lsa (forma avvalgi yoshni qaytargan) saqlangan sana saqlanadi.
        if birth_date.strip():
            customer.birth_date = resolve_birth_date(birth_date, None)
        elif age.strip():
            if customer.birth_date is None or age_of(customer.birth_date) != int(age):
                customer.birth_date = resolve_birth_date(None, age)
        else:
            customer.birth_date = None
    except ValueError:
        return _redirect("/customers", err="Jinsi yoki yosh/tug'ilgan sana noto'g'ri")
    customer.name = name.strip()
    customer.phone_number = phone_number.strip() or None
    customer.card_number = card_number.strip() or None
    customer.address = address.strip() or None
    customer.phone_number1 = phone_number1.strip() or None
    customer.is_supplier = _form_flag(is_supplier)
    # `external_id` 1C tomonidan avtomatik boshqariladi — tahrirlashda tegilmaydi.
    try:
        await session.commit()
    except Exception as e:
        await session.rollback()
        return _redirect("/customers", err=f"Xato: {str(e)[:120]}")

    tid = tenancy.current_tenant_id()
    kind, role, parent_id, parent_ext = await _customer_onec_context(
        control, session, tid, customer)
    # Telefon/nom o'zgargan bo'lsa global hisob bog'lanishi ham yangilanadi.
    if customer.phone_number and tid:
        try:
            await mobile_service.ensure_account_and_link(
                customer.phone_number, tid, customer.id, customer.name,
                role=role if role in ("HEAD", "MANAGER", "STAFF") else None,
                kind=kind, parent_customer_id=parent_id,
                gender=customer.gender, birth_date=customer.birth_date)
        except Exception:  # noqa: BLE001
            pass

    # 1C da mavjud mijoz bo'lsa — o'zgarishlar `edit_client` orqali yuboriladi.
    onec_warn = ""
    company = await session.get(Company, tid) if tid else None
    if customer.external_id and company is not None:
        try:
            from apps.customer.routes import create_client_in_1c, onec_configured
            if onec_configured(user, company):
                returned = await create_client_in_1c(
                    user,
                    client_name=customer.name,
                    phone=customer.phone_number,
                    address=customer.address,
                    comment="TezSavdo admin panel: mijoz tahrirlandi",
                    company=company,
                    kind=kind,
                    role=role,
                    is_active=True,
                    card_number=customer.card_number,
                    parent_external_id=parent_ext,
                    external_id=customer.external_id,
                    is_supplier=customer.is_supplier,
                    phone_number1=customer.phone_number1,
                    gender=customer.gender,
                    birth_date=customer.birth_date,
                )
                if returned and str(returned) != str(customer.external_id):
                    onec_warn = f"1C boshqa kod qaytardi: {returned}"
        except HTTPException as e:
            onec_warn = f"1C: {e.detail}"
        except Exception as e:  # noqa: BLE001
            onec_warn = f"1C: {str(e)[:120]}"
    return _redirect("/customers", msg="Saqlandi", err=onec_warn or None)

@router.post("/customers/{customer_id}/delete")
async def customer_delete(
    customer_id: int,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Mijozni o'chirish: 1C kodi bo'lsa avval `delete_client` (DELETE),
    keyin lokal soft-delete va kompaniya bog'lanishini nofaol qilish."""
    if not can_write(user):
        return _redirect("/customers", err=READONLY_ERR)
    if user.user_type not in (UserType.SUPERADMIN, UserType.ADMIN):
        return _redirect("/customers", err="Mijozni o'chirish faqat administrator uchun")
    customer = (await session.execute(
        select(Customer).where(
            Customer.id == customer_id,
            Customer.deleted_at.is_(None),
        )
    )).scalar_one_or_none()
    if not customer or not _company_ok(user, customer.company_id):
        return _redirect("/customers", err="Mijoz topilmadi")

    tid = tenancy.current_tenant_id()
    company = await session.get(Company, tid) if tid else None
    if customer.external_id and company is not None:
        try:
            from apps.customer.routes import delete_client_in_1c, onec_configured
            if onec_configured(user, company):
                await delete_client_in_1c(
                    user, external_id=customer.external_id, company=company)
        except HTTPException as e:
            return _redirect("/customers", err=f"1C: {e.detail}")
        except Exception as e:  # noqa: BLE001
            return _redirect("/customers", err=f"1C: {str(e)[:120]}")

    name = customer.name
    customer.deleted_at = datetime.now()
    try:
        await session.commit()
    except Exception as e:  # noqa: BLE001
        await session.rollback()
        return _redirect(
            "/customers",
            err=f"1C da o'chirildi, lokal saqlashda xato: {str(e)[:120]}")

    # Mobil ilova uchun kompaniya bog'lanishini ham yopamiz.
    warn = ""
    if tid is not None:
        try:
            links = (await control.execute(
                select(CustomerCompanyLink).where(
                    CustomerCompanyLink.tenant_id == tid,
                    CustomerCompanyLink.customer_id == customer_id,
                )
            )).scalars().all()
            changed = False
            for link in links:
                if link.status != "INACTIVE":
                    link.status = "INACTIVE"
                    changed = True
            if changed:
                await control.commit()
        except Exception:  # noqa: BLE001
            warn = "Global hisob bog'lanishi yangilanmadi"
    return _redirect("/customers", msg=f"Mijoz o'chirildi: {name}", err=warn or None)

@router.post("/warehouses/{warehouse_id}/main")
async def warehouse_make_main(
    warehouse_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Filialning asosiy ombori: kassa dasturi sukut bo'yicha shuni tanlaydi. Filialda bittagina."""
    if not can_write(user):
        return _redirect("/warehouses", err=READONLY_ERR)
    warehouse = (await session.execute(
        select(Warehouse).where(Warehouse.id == warehouse_id, Warehouse.deleted_at.is_(None)))).scalar_one_or_none()
    if not warehouse or not _company_ok(user, warehouse.company_id):
        return _redirect("/warehouses", err="Ombor topilmadi")
    from apps.warehouse.routes import make_main
    await make_main(session, warehouse)
    await session.commit()
    return _redirect("/warehouses", msg=f"«{warehouse.name}» filialning asosiy ombori qilindi")

@router.post("/warehouses/{warehouse_id}/unmain")
async def warehouse_unmain(
    warehouse_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Asosiylikni olib tashlash: filialda asosiy ombor qolmaydi (kassa dasturi biriktirilgan
    yoki ro'yxatdagi birinchi omborni tanlaydi)."""
    if not can_write(user):
        return _redirect("/warehouses", err=READONLY_ERR)
    warehouse = (await session.execute(
        select(Warehouse).where(Warehouse.id == warehouse_id, Warehouse.deleted_at.is_(None)))).scalar_one_or_none()
    if not warehouse or not _company_ok(user, warehouse.company_id):
        return _redirect("/warehouses", err="Ombor topilmadi")
    warehouse.is_main = False
    await session.commit()
    return _redirect("/warehouses", msg=f"«{warehouse.name}» asosiydan chiqarildi")

@router.post("/warehouses/{warehouse_id}/update")
async def warehouse_update(
    warehouse_id: int,
    name: str = Form(...),
    branch_id: str = Form(""),
    external_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/warehouses", err=READONLY_ERR)
    warehouse = (await session.execute(
        select(Warehouse).where(Warehouse.id == warehouse_id))).scalar_one_or_none()
    if not warehouse or not _company_ok(user, warehouse.company_id):
        return _redirect("/warehouses", err="Ombor topilmadi")
    warehouse.name = name.strip()
    warehouse.branch_id = int(branch_id) if branch_id else None
    warehouse.external_id = external_id.strip() or None
    await session.commit()
    return _redirect("/warehouses", msg="Saqlandi")

@router.post("/promotions/{promotion_id}/update")
async def promotion_update(
    promotion_id: int,
    request: Request,
    name: str = Form(...),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/promotions", err=READONLY_ERR)
    promotion = (await session.execute(
        select(Promotion).options(selectinload(Promotion.products), selectinload(Promotion.categories),
                                  selectinload(Promotion.tiers))
        .where(Promotion.id == promotion_id))).scalar_one_or_none()
    if not promotion or not _company_ok(user, promotion.company_id):
        return _redirect("/promotions", err="Aksiya topilmadi")
    form = await request.form()
    values = _promo_form_values(form)
    if "error" in values:
        return _redirect("/promotions", err=f"Saqlanmadi: {values['error']}")
    product_ids = values.pop("product_ids")
    category_ids = values.pop("category_ids")
    tiers = values.pop("tiers", [])
    promotion.name = name.strip()
    for key, val in values.items():
        setattr(promotion, key, val)
    # TIERED pog'onalari: formada yuborilgan bo'lsa (kind TIERED) — TO'LIQ almashtiriladi
    if promotion.kind == "TIERED":
        for link in list(promotion.tiers):
            await session.delete(link)
        await session.flush()
        for min_qty, price in tiers:
            session.add(PromotionTier(promotion_id=promotion.id, min_qty=min_qty, price=price))
        promotion.updated_at = datetime.now()
    # Ro'yxatlar formada bor (products_present=1) — to'liq almashtiriladi
    if form.get("lists_present") == "1":
        for link in list(promotion.products):
            await session.delete(link)
        for link in list(promotion.categories):
            await session.delete(link)
        await session.flush()
        for product_id in set(product_ids):
            session.add(PromotionProduct(promotion_id=promotion.id, product_id=product_id))
        for category_id in set(category_ids):
            session.add(PromotionCategory(promotion_id=promotion.id, category_id=category_id))
        promotion.updated_at = datetime.now()
    await session.commit()
    return _redirect("/promotions", msg="Saqlandi")

@router.post("/cashboxes/{cashbox_id}/update")
async def cashbox_update(
    cashbox_id: int,
    name: str = Form(...),
    branch_id: str = Form(""),
    external_id: str = Form(""),
    type: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/cashboxes", err=READONLY_ERR)
    cashbox = (await session.execute(
        select(Cashbox).where(Cashbox.id == cashbox_id))).scalar_one_or_none()
    if not cashbox:
        return _redirect("/cashboxes", err="Kassa topilmadi")
    try:
        cashbox.type = normalize_cashbox_type(type)
    except ValueError:
        return _redirect("/cashboxes", err="Kassa turi noto'g'ri")
    cashbox.name = name.strip()
    cashbox.branch_id = int(branch_id) if branch_id else None
    cashbox.external_id = external_id.strip() or None
    await session.commit()
    return _redirect("/cashboxes", msg="Saqlandi")

@router.post("/catalog/category/{category_id}/update")
async def category_update_panel(
    category_id: int,
    request: Request,
    name: str = Form(...),
    external_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    from apps.product import category_images

    if not can_write(user):
        return _redirect("/catalog", err=READONLY_ERR)
    category = (await session.execute(
        select(Category).where(Category.id == category_id))).scalar_one_or_none()
    if not category or not _company_ok(user, category.company_id):
        return _redirect("/catalog", err="Kategoriya topilmadi")
    category.name = name.strip()
    category.external_id = external_id.strip() or None
    form = await request.form()
    if "code" in form:  # forma maydonni yubormasa — tegilmaydi; bo'sh yuborsa — tozalanadi
        category.code = str(form.get("code") or "").strip()[:50] or None
    if "parent_id" in form:
        raw_parent = str(form.get("parent_id") or "").strip()
        if not raw_parent:
            category.parent_id = None
        elif raw_parent.isdigit() and int(raw_parent) != category.id:
            category.parent_id = int(raw_parent)
    if "color" in form:  # mijoz ilovasi plitkasi foni: #RRGGBB / #AARRGGBB; bo'sh — olib tashlanadi
        raw = str(form.get("color") or "").strip()
        color = category_images.normalize_color(raw)
        if raw and color is None:
            return _redirect("/catalog", err="Rang formati noto'g'ri: 6 yoki 8 ta hex belgi, masalan F8D7E3")
        category.color = color
    if "icon" in form:
        raw_icon = str(form.get("icon") or "").strip()
        norm_icon = category_images.normalize_icon(raw_icon)
        if raw_icon and norm_icon is None:
            return _redirect("/catalog", err="Tanlangan ikonka topilmadi")
        category.icon = norm_icon
    upload = form.get("file")
    if upload is not None and hasattr(upload, "read") and getattr(upload, "filename", ""):
        data = await upload.read(10 * 1024 * 1024 + 1)
        if data:
            tid = tenancy.current_tenant_id()
            if tid is None:
                return _redirect("/catalog", err="Avval kompaniya tanlang")
            try:
                await category_images.save(tid, category, data)
            except HTTPException as e:
                return _redirect("/catalog", err=str(e.detail))
    elif str(form.get("remove_image") or "") == "1":
        tid = tenancy.current_tenant_id()
        if tid is not None:
            await category_images.delete(tid, category)
    await session.commit()
    return _redirect("/catalog", msg="Saqlandi")

@router.post("/catalog/category/{category_id}/image")
async def category_image_upload(
    category_id: int,
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Mijoz ilovasi plitkasi rasmi: shaffof PNG/WebP tavsiya; server ~300×200 WEBP qiladi (kesilmaydi)."""
    from apps.product import category_images

    if not can_write(user):
        return _redirect("/catalog", err=READONLY_ERR)
    category = (await session.execute(select(Category).where(Category.id == category_id))).scalar_one_or_none()
    if not category or not _company_ok(user, category.company_id):
        return _redirect("/catalog", err="Kategoriya topilmadi")
    tid = tenancy.current_tenant_id()
    if tid is None:
        return _redirect("/catalog", err="Avval kompaniya tanlang")
    data = await file.read(10 * 1024 * 1024 + 1)
    try:
        size = await category_images.save(tid, category, data)
    except HTTPException as e:
        return _redirect("/catalog", err=str(e.detail))
    await session.commit()
    return _redirect("/catalog", msg=f"«{category.name}» rasmi saqlandi ({round(size / 1024)} KB)")

@router.post("/catalog/category/{category_id}/image/delete")
async def category_image_delete(
    category_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    from apps.product import category_images

    if not can_write(user):
        return _redirect("/catalog", err=READONLY_ERR)
    category = (await session.execute(select(Category).where(Category.id == category_id))).scalar_one_or_none()
    if not category or not _company_ok(user, category.company_id):
        return _redirect("/catalog", err="Kategoriya topilmadi")
    tid = tenancy.current_tenant_id()
    if tid is None or not await category_images.delete(tid, category):
        return _redirect("/catalog", err="Rasm yo'q edi")
    await session.commit()
    return _redirect("/catalog", msg="Kategoriya rasmi olib tashlandi")

@router.post("/catalog/brand/{brand_id}/update")
async def brand_update_panel(
    brand_id: int,
    request: Request = None,
    name: str = Form(...),
    external_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    from apps.product import brand_images

    if not can_write(user):
        return _redirect("/catalog?tab=brands", err=READONLY_ERR)
    brand = (await session.execute(
        select(Brand).where(Brand.id == brand_id))).scalar_one_or_none()
    if not brand or not _company_ok(user, brand.company_id):
        return _redirect("/catalog?tab=brands", err="Brend topilmadi")
    brand.name = name.strip()
    brand.external_id = external_id.strip() or None
    if request is not None:
        form = await request.form()
        upload = form.get("file")
        if upload is not None and hasattr(upload, "read") and getattr(upload, "filename", ""):
            data = await upload.read(10 * 1024 * 1024 + 1)
            if data:
                tid = tenancy.current_tenant_id()
                if tid is None:
                    return _redirect("/catalog?tab=brands", err="Avval kompaniya tanlang")
                try:
                    await brand_images.save(tid, brand, data)
                except HTTPException as e:
                    return _redirect("/catalog?tab=brands", err=str(e.detail))
        elif str(form.get("remove_image") or "") == "1":
            tid = tenancy.current_tenant_id()
            if tid is not None:
                await brand_images.delete(tid, brand)
    await session.commit()
    return _redirect("/catalog?tab=brands", msg="Saqlandi")

@router.post("/catalog/brand/{brand_id}/image")
async def brand_image_upload(
    brand_id: int,
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Brend logotipi/rasmi: shaffof PNG/WebP tavsiya; server ~300×300 WEBP qiladi (kesilmaydi)."""
    from apps.product import brand_images

    if not can_write(user):
        return _redirect("/catalog?tab=brands", err=READONLY_ERR)
    brand = (await session.execute(select(Brand).where(Brand.id == brand_id))).scalar_one_or_none()
    if not brand or not _company_ok(user, brand.company_id):
        return _redirect("/catalog?tab=brands", err="Brend topilmadi")
    tid = tenancy.current_tenant_id()
    if tid is None:
        return _redirect("/catalog?tab=brands", err="Avval kompaniya tanlang")
    data = await file.read(10 * 1024 * 1024 + 1)
    try:
        size = await brand_images.save(tid, brand, data)
    except HTTPException as e:
        return _redirect("/catalog?tab=brands", err=str(e.detail))
    await session.commit()
    return _redirect("/catalog?tab=brands", msg=f"«{brand.name}» rasmi saqlandi ({round(size / 1024)} KB)")

@router.post("/catalog/brand/{brand_id}/image/delete")
async def brand_image_delete(
    brand_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    from apps.product import brand_images

    if not can_write(user):
        return _redirect("/catalog?tab=brands", err=READONLY_ERR)
    brand = (await session.execute(select(Brand).where(Brand.id == brand_id))).scalar_one_or_none()
    if not brand or not _company_ok(user, brand.company_id):
        return _redirect("/catalog?tab=brands", err="Brend topilmadi")
    tid = tenancy.current_tenant_id()
    if tid is None or not await brand_images.delete(tid, brand):
        return _redirect("/catalog?tab=brands", err="Rasm yo'q edi")
    await session.commit()
    return _redirect("/catalog?tab=brands", msg="Brend rasmi olib tashlandi")

__all__ = ['customer_update', 'customer_delete', 'warehouse_make_main', 'warehouse_unmain', 'warehouse_update', 'promotion_update', 'cashbox_update', 'category_update_panel', 'category_image_upload', 'category_image_delete', 'brand_update_panel', 'brand_image_upload', 'brand_image_delete']
