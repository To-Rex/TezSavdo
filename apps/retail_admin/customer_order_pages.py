"""Retail admin — Mobil buyurtmalar va mijoz hisoblari (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/customer-orders", response_class=HTMLResponse)
async def customer_orders_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    page = _page(request)
    qp = request.query_params
    status_f = qp.get("status", "").strip()
    tid = tenancy.current_tenant_id()
    # SUPERADMIN kompaniyani almashtirib ko'radi; oddiy admin — faqat o'z kompaniyasi
    scope_tid: Optional[int] = None
    if is_superadmin(user):
        tenant_f = qp.get("tenant", "").strip()
        scope_tid = int(tenant_f) if tenant_f.isdigit() else tid
    else:
        scope_tid = tid

    query = select(CustomerOrder).order_by(CustomerOrder.id.desc())
    if scope_tid is not None:
        query = query.where(CustomerOrder.tenant_id == scope_tid)
    if status_f in CUSTOMER_ORDER_STATUSES:
        query = query.where(CustomerOrder.status == status_f)
    total = await _count_query(control, query)
    rows = (await control.execute(
        query.offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)
    )).scalars().all()

    ids = [o.id for o in rows]
    acc_ids = {o.account_id for o in rows}
    accounts = {a.id: a for a in (await control.execute(
        select(CustomerAccount).where(CustomerAccount.id.in_(acc_ids))
    )).scalars().all()}
    item_counts: dict[int, int] = {}
    if ids:
        item_counts = dict((await control.execute(
            select(CustomerOrderItem.order_id, func.count())
            .where(CustomerOrderItem.order_id.in_(ids))
            .group_by(CustomerOrderItem.order_id)
        )).all())
    courier_ids = {o.courier_id for o in rows if o.courier_id}
    couriers = {a.id: a for a in (await control.execute(
        select(CustomerAccount).where(CustomerAccount.id.in_(courier_ids))
    )).scalars().all()} if courier_ids else {}
    all_couriers = (await control.execute(
        select(CustomerAccount)
        .where(CustomerAccount.role == "COURIER", CustomerAccount.status == "ACTIVE")
        .order_by(CustomerAccount.id)
    )).scalars().all()
    tenant_names = {t.id: t.name for t in tenancy.cached_tenants().values()}
    # Buyurtma qaysi filialdan — nomini ko'rsatish va qabul formasida tanlash
    async def _branch_rows():
        if scope_tid is None:
            return []
        if scope_tid == tid:
            return (await session.execute(
                select(Branch.id, Branch.name).order_by(Branch.id))).all()
        async with tenancy.tenant_session(scope_tid) as ts:
            return (await ts.execute(
                select(Branch.id, Branch.name).order_by(Branch.id))).all()

    all_branches = await _branch_rows()
    branch_names = {bid: name for bid, name in all_branches}
    # Filialni tanlash formasi: SUPERADMIN yoki filialga bog'lanmagan admin uchun
    branches = all_branches if (is_superadmin(user) or user.branch_id is None) else []

    return _render(request, "customer_orders.html", user,
                   orders=rows[:PER_PAGE], has_next=len(rows) > PER_PAGE,
                   page=page, total=total, status_f=status_f,
                   scope_tid=scope_tid,
                   accounts=accounts, item_counts=item_counts, couriers=couriers,
                   all_couriers=all_couriers, tenant_names=tenant_names,
                   branches=branches, branch_names=branch_names, status_labels=CUSTOMER_ORDER_STATUSES,
                   qs=_qs(request))

@router.post("/customer-orders/{order_id}/accept")
async def customer_order_accept(
    order_id: int,
    branch_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/customer-orders", err=READONLY_ERR)
    tid = tenancy.current_tenant_id()
    if tid is None:
        return _redirect("/customer-orders", err="Avval kompaniya tanlang")
    order = await control.get(CustomerOrder, order_id)
    if order is None or (not is_superadmin(user) and order.tenant_id != tid):
        return _redirect("/customer-orders", err="Buyurtma topilmadi")
    target_tid = order.tenant_id

    async def _accept(ts: AsyncSession):
        company_id = user.company_id
        if company_id is None:
            company_id = (await ts.execute(
                select(Company.id).order_by(Company.id).limit(1)
            )).scalar_one_or_none()
        # SUPERADMIN — markaziy hisob: tenant `users`da bunday id YO'Q.
        # `sales.cashier_id` FK buzilmasligi uchun tenantdagi userni izlaymiz;
        # topilmasa — NULL (kassir ko'rsatilmaydi, sotuv baribir yoziladi).
        cashier_id = (await ts.execute(
            select(User.id).where(User.id == user.id)
        )).scalar_one_or_none()
        b_id: Optional[int] = None
        if branch_id.isdigit() and int(branch_id) > 0:
            b_id = int(branch_id)
        if b_id is None and order.branch_id:
            # Mijoz buyurtmada tanlagan filial — avtomatik o'sha
            branch_row = await ts.get(Branch, order.branch_id)
            if branch_row is not None and branch_row.deleted_at is None:
                b_id = order.branch_id
        if b_id is None and user.branch_id:
            branch_row = await ts.get(Branch, user.branch_id)
            if branch_row is not None and branch_row.deleted_at is None:
                b_id = branch_row.id
        if b_id is None:
            # Faqat YAGONA filial bo'lsa — avtomatik
            found = [r[0] for r in (await ts.execute(
                select(Branch.id).order_by(Branch.id).limit(2)
            )).all()]
            if len(found) == 1:
                b_id = found[0]
        try:
            result = await accept_customer_order(
                control, ts, order_id, target_tid,
                cashier_id=cashier_id, company_id=company_id,
                cashier_branch_id=b_id, branch_id=b_id,
            )
            # Kashbek — qabuldan KEYIN, alohida tranzaksiyada: xatosi qabulga ta'sir qilmaydi
            from apps.cashback.service import accrue_after_sale
            await accrue_after_sale(ts, result["sale"])
            return _redirect("/customer-orders",
                             msg=f"Buyurtma qabul qilindi: sotuv {result['sale'].external_id}, mijoz qarzi {_money(result['sale'].total_amount)} so'm")
        except HTTPException as e:
            await ts.rollback()
            print(f"[!] customer order accept #{order_id}: HTTP {e.status_code}: {e.detail}")
            return _redirect("/customer-orders", err=f"{str(e.detail)[:120]}")
        except Exception as e:  # noqa: BLE001
            await ts.rollback()
            print(f"[!] customer order accept #{order_id}: {type(e).__name__}: {e}")
            return _redirect("/customer-orders", err=f"Xato: {str(e)[:120]}")

    if target_tid == tid:
        return await _accept(session)
    # SUPERADMIN boshqa kompaniya buyurtmasini qabul qilsa — o'sha kompaniya bazasida
    async with tenancy.tenant_session(target_tid) as ts:
        return await _accept(ts)

@router.post("/customer-orders/{order_id}/status")
async def customer_order_status(
    order_id: int,
    status: str = Form(...),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Buyurtma holatini qo'lda boshqarish: tayyor → kuryerda → yetkazildi.
    Kuryer bo'lmasa ham «yetkazildi» qo'yiladi — mijoz o'zi olib ketgan."""
    if not can_write(user):
        return _redirect("/customer-orders", err=READONLY_ERR)
    status = (status or "").upper()
    if status not in ("READY", "COURIER", "DELIVERED"):
        return _redirect("/customer-orders", err="Holat noto'g'ri")
    order = await control.get(CustomerOrder, order_id)
    tid = tenancy.current_tenant_id()
    if order is None or (not is_superadmin(user) and order.tenant_id != tid):
        return _redirect("/customer-orders", err="Buyurtma topilmadi")
    if order.status in ("CANCELLED", "NEW"):
        return _redirect("/customer-orders",
                         err="Avval buyurtmani qabul qiling" if order.status == "NEW"
                         else "Bekor qilingan buyurtma holatini o'zgartirib bo'lmaydi")
    if status == "COURIER" and not order.courier_id:
        return _redirect("/customer-orders",
                         err="Kuryerni tanlab «Kuryerda» tugmasini bosing")
    order.status = status
    if status == "DELIVERED" and order.delivered_at is None:
        order.delivered_at = datetime.now()
    await control.commit()
    # Kassa «Buyurtmalar» sahifasi va yig'uvchi ilovasi jonli yangilansin (signal; xatosi yutiladi)
    from apps.customer.picking_service import notify as order_notify
    await order_notify(order.tenant_id, {"READY": "ready", "COURIER": "courier", "DELIVERED": "delivered"}[status], order)
    if status == "READY":
        # Telegram kuryer boti yoqilgan bo'lsa — filial kuryerlariga taklif (alohida tranzaksiya, xatosi yutiladi)
        from apps.telegram_courier.service import offer_order_safe
        await offer_order_safe(order.id)
    label = CUSTOMER_ORDER_STATUSES.get(status, (status, ""))[0]
    if status == "DELIVERED" and not order.courier_id:
        return _redirect("/customer-orders",
                         msg=f"Buyurtma #{order.id}: {label} — mijoz o'zi olib ketdi")
    return _redirect("/customer-orders", msg=f"Buyurtma #{order.id}: {label}")

@router.post("/customer-orders/{order_id}/reject")
async def customer_order_reject(
    order_id: int,
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/customer-orders", err=READONLY_ERR)
    tid = tenancy.current_tenant_id()
    order = await control.get(CustomerOrder, order_id)
    if order is None or (not is_superadmin(user) and order.tenant_id != tid):
        return _redirect("/customer-orders", err="Buyurtma topilmadi")
    if order.status not in ("NEW", "PICKING", "PICKED"):
        return _redirect("/customer-orders", err="Buyurtmani endi bekor qilib bo'lmaydi")
    order.status = "CANCELLED"
    await control.commit()
    await picking_service.notify(order.tenant_id, "cancelled", order)
    return _redirect("/customer-orders", msg=f"Buyurtma #{order.id} bekor qilindi")

@router.post("/customer-orders/{order_id}/release")
async def customer_order_release(
    order_id: int,
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Yig'uvchini bo'shatish: PICKING → NEW (qator belgilari tozalanadi), buyurtma yana navbatga tushadi."""
    if not can_write(user):
        return _redirect("/customer-orders", err=READONLY_ERR)
    tid = tenancy.current_tenant_id()
    order = await control.get(CustomerOrder, order_id)
    if order is None or (not is_superadmin(user) and order.tenant_id != tid):
        return _redirect("/customer-orders", err="Buyurtma topilmadi")
    try:
        await picking_service.release(control, order, user, force=True)
    except HTTPException as e:
        return _redirect("/customer-orders", err=str(e.detail))
    await control.commit()
    await picking_service.notify(order.tenant_id, "released", order)
    return _redirect("/customer-orders", msg=f"Buyurtma #{order.id} yig'uvchidan bo'shatildi — yana navbatda")

@router.get("/customer-orders/{order_id}", response_class=HTMLResponse)
async def customer_order_detail_page(
    order_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Buyurtma tafsiloti: qatorlar va yig'ish natijasi (topildi / yo'q / o'rniga), yig'uvchi, mijoz, amallar."""
    tid = tenancy.current_tenant_id()
    order = await control.get(CustomerOrder, order_id)
    if order is None or (not is_superadmin(user) and order.tenant_id != tid):
        return _redirect("/customer-orders", err="Buyurtma topilmadi")
    items = await picking_service.items_of(control, order.id)
    account = await control.get(CustomerAccount, order.account_id)
    courier = await control.get(CustomerAccount, order.courier_id) if order.courier_id else None
    info: dict = {}
    branch_name = None
    try:
        async with tenancy.tenant_session(order.tenant_id) as ts:
            info = await picking_service.product_info(ts, order.tenant_id, order.branch_id, items)
            if order.branch_id:
                branch_name = (await ts.execute(select(Branch.name).where(Branch.id == order.branch_id))).scalar_one_or_none()
    except Exception as e:  # noqa: BLE001 — tovar ma'lumoti chiqmasa ham sahifa ochilsin
        print(f"[!] customer order #{order.id} product info: {e}")
    rows = [picking_service.item_out(it, info) for it in items]
    ordered_total = sum((Decimal(it.amount) for it in items), Decimal("0"))
    all_couriers = (await control.execute(
        select(CustomerAccount).where(CustomerAccount.role == "COURIER", CustomerAccount.status == "ACTIVE").order_by(CustomerAccount.id)
    )).scalars().all()
    # Yetkazish fotohisoboti (Telegram kuryeri yuborgan rasmlar)
    from apps.telegram_courier import photos as delivery_photos
    shots = (await delivery_photos.photos_of(control, [order.id]))[order.id]
    return _render(request, "customer_order_detail.html", user, o=order, rows=rows, account=account, courier=courier, branch_name=branch_name,
                   delivery_photos=shots, photo_url=delivery_photos.admin_url,
                   ordered_total=ordered_total, status_labels=CUSTOMER_ORDER_STATUSES, pick_labels=picking_service.PICK_LABELS,
                   all_couriers=all_couriers, tenant_name=tenancy.cached_tenants().get(order.tenant_id).name if tenancy.cached_tenants().get(order.tenant_id) else None)

@router.post("/customer-orders/{order_id}/assign")
async def customer_order_assign(
    order_id: int,
    courier_account_id: int = Form(...),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/customer-orders", err=READONLY_ERR)
    tid = tenancy.current_tenant_id()
    order = await control.get(CustomerOrder, order_id)
    if order is None or (not is_superadmin(user) and order.tenant_id != tid):
        return _redirect("/customer-orders", err="Buyurtma topilmadi")
    if order.status not in ("ACCEPTED", "READY", "COURIER"):
        return _redirect("/customer-orders", err="Bu holatda kuryer tayinlab bo'lmaydi")
    courier = await control.get(CustomerAccount, courier_account_id)
    if courier is None or courier.role != "COURIER" or courier.status != "ACTIVE":
        return _redirect("/customer-orders", err="Kuryer topilmadi yoki roli noto'g'ri")
    order.courier_id = courier.id
    order.status = "COURIER"
    await control.commit()
    return _redirect("/customer-orders", msg=f"Buyurtma #{order.id} kuryer {courier.phone}ga biriktirildi")

__all__ = ['customer_orders_page', 'customer_order_accept', 'customer_order_status', 'customer_order_reject', 'customer_order_release', 'customer_order_detail_page', 'customer_order_assign']
