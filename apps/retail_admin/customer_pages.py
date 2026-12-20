"""Retail admin — Mijozlar (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin import common as _common
from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/customers", response_class=HTMLResponse)
async def customers_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    page = _page(request)
    qp = request.query_params
    partial, span = _list_part(request)   # cheksiz ro'yxat: keyingi qism so'rovi
    limit = _common.PER_PAGE * span

    search = qp.get("search", "").strip()
    debt = qp.get("debt", "")
    acc_role = qp.get("acc_role", "").strip()
    acc_kind = qp.get("acc_kind", "").strip()
    acc_status = qp.get("acc_status", "").strip()
    onec = qp.get("onec", "").strip()
    supplier = qp.get("supplier", "").strip()
    query = _scope_by_company(
        select(Customer).where(Customer.deleted_at.is_(None)), Customer, user
    )
    if search:
        query = query.where(
            Customer.name.ilike(f"%{search}%")
            | Customer.phone_number.ilike(f"%{search}%")
            | Customer.phone_number1.ilike(f"%{search}%")
            | Customer.card_number.ilike(f"%{search}%")
        )
    if debt == "1":
        query = query.where(Customer.balance < 0)
    if supplier == "1":
        query = query.where(Customer.is_supplier.is_(True))
    elif supplier == "0":
        query = query.where(Customer.is_supplier.is_(False))

    # Global hisob (mobil akkaunt) bo'yicha filtr: rol/tur/holat. Hisoblar
    # markaziy bazada, mijozlar tenant bazasida — shuning uchun avval mos
    # `customer_id`lar olinadi, keyin mijozlar so'rovi cheklanadi.
    if acc_role or acc_kind or acc_status:
        linked_ids = await _customer_ids_by_account_filters(
            control, tenancy.current_tenant_id(), acc_role, acc_kind, acc_status)
        query = query.where(Customer.id.in_(list(linked_ids)))

    # 1C sinxronizatsiyasi: yuborilgan (external_id bor) / yuborilmagan.
    base_query = query
    unsynced_cond = or_(Customer.external_id.is_(None), Customer.external_id == "")
    if onec == "1":
        query = query.where(~unsynced_cond)
    elif onec == "0":
        query = query.where(unsynced_cond)

    order, sort, direction = _sorting(request, {
        "id": Customer.id, "name": Customer.name, "balance": Customer.balance,
    }, "id")
    # Oxirida id: teng qiymatlarda (nom, balans) tartib barqaror — qismlar orasida mijoz tushib qolmaydi
    order = (order, Customer.id.desc())
    total = 0 if partial else await _count_query(session, query)
    rows = (await session.execute(
        query.order_by(*order).offset((page - 1) * _common.PER_PAGE).limit(limit + 1)
    )).scalars().all()
    page_customers = rows[:limit]
    has_next = len(rows) > limit
    page_from = (page - 1) * _common.PER_PAGE + 1 if page_customers else 0
    page_to = (page - 1) * _common.PER_PAGE + len(page_customers) if page_customers else 0

    if _export_requested(qp):
        table_rows = [[c.id, c.name, c.phone_number or "", c.phone_number1 or "", c.card_number or "", c.balance,
                     c.external_id or "", "ha" if c.is_supplier else ""]
                    for c in (await session.execute(query.order_by(*order).limit(10000))).scalars().all()]
        return await _xlsx_response("mijozlar.xlsx",
                             ["ID", "Nomi", "Telefon", "Qo'shimcha telefon", "Karta", "Balans", "1C kodi", "Ta'minotchi"], table_rows)

    accounts_by_customer: dict[int, dict] = {}
    try:
        accounts_by_customer = await _accounts_by_customer(
            control, page_customers, tenancy.current_tenant_id())
    except Exception:
        # Global hisob ma'lumoti faqat qo'shimcha belgi — xato mijozlar sahifasini buzmasin.
        accounts_by_customer = {}

    if partial:
        # Keyingi qism: faqat qatorlar + yuqoridagi ko'rsatkichlar (ko'rsatilgan mijozlar bo'yicha: soni, qarzdorlar,
        # balans yig'indisi) — sahifa ochilgan qismdan (`first`) shu qism oxirigacha, bazaning o'zida hisoblanadi
        first_raw = qp.get("first", "")
        first = min(int(first_raw), page) if first_raw.isdigit() and int(first_raw) > 0 else page
        shown_sq = (query.order_by(*order).offset((first - 1) * _common.PER_PAGE)
                    .limit((page - first) * _common.PER_PAGE + len(page_customers)).subquery())
        shown_n, debtors, balance_sum = (await session.execute(select(
            func.count(), func.count().filter(shown_sq.c.balance < 0), func.coalesce(func.sum(shown_sq.c.balance), 0),
        ).select_from(shown_sq))).one()
        resp = _render(request, "customers.html", user, partial=True, gender_labels=GENDER_LABELS,
                       customers=page_customers, accounts_by_customer=accounts_by_customer, qs=_qs(request),
                       # cheksiz ro'yxatning keyingi qismlari ham «Korporativga aylantirish» amalini chizsin
                       kind_can_edit=_kind_can_edit(user))
        return _list_part_response(resp, count=len(page_customers), shown=page_to, has_next=has_next, page=page, span=span,
                                   kpi={"shown": str(shown_n), "debtors": str(debtors),
                                        "balance": f"{_money(balance_sum)} so‘m"})

    unsynced_count = await _count_query(
        session, base_query.where(unsynced_cond))
    from apps.user import avatar as user_avatar

    # SUPERADMIN qidiruvi: global hisoblar bo'yicha ham qidiradi. Kompaniyaga
    # biriktirilmagan hisobni shu kartadan biriktirish mumkin (eski sahifa vazifasi).
    account_hits: list[CustomerAccount] = []
    account_hit_customers: dict[int, int] = {}
    # «Global hisoblar» tugmasi (faqat SUPERADMIN): ?accounts=1 — hamma hisoblar ro'yxati (qidiruv va
    # hisob filtrlari bilan, 50 tadan sahifalab); tugmasiz — avvalgidek faqat qidiruvga mos 10 tasi.
    show_accounts = is_superadmin(user) and qp.get("accounts") == "1"
    ACC_PER_PAGE = 50
    apage = max(1, int(qp.get("apage") or 1)) if str(qp.get("apage") or "1").isdigit() else 1
    accounts_total, accounts_has_next = 0, False
    if is_superadmin(user) and (search or show_accounts) and tenancy.current_tenant_id() is not None:
        try:
            acc_query = select(CustomerAccount)
            if search:
                acc_query = acc_query.where(CustomerAccount.phone.ilike(f"%{search}%")
                                            | CustomerAccount.name.ilike(f"%{search}%"))
            if show_accounts:
                if acc_role in CUSTOMER_ACCOUNT_ROLES:
                    acc_query = acc_query.where(CustomerAccount.role == acc_role)
                if acc_kind in CUSTOMER_ACCOUNT_KINDS:
                    acc_query = acc_query.where(CustomerAccount.kind == acc_kind)
                if acc_status in ("ACTIVE", "BLOCKED"):
                    acc_query = acc_query.where(CustomerAccount.status == acc_status)
                accounts_total = int((await control.execute(
                    select(func.count()).select_from(acc_query.subquery()))).scalar() or 0)
                acc_rows = (await control.execute(
                    acc_query.order_by(CustomerAccount.id.desc())
                    .offset((apage - 1) * ACC_PER_PAGE).limit(ACC_PER_PAGE + 1)
                )).scalars().all()
                accounts_has_next = len(acc_rows) > ACC_PER_PAGE
                account_hits = list(acc_rows[:ACC_PER_PAGE])
            else:
                account_hits = (await control.execute(
                    acc_query.order_by(CustomerAccount.id.desc()).limit(10)
                )).scalars().all()
            if account_hits:
                hit_links = (await control.execute(
                    select(CustomerCompanyLink).where(
                        CustomerCompanyLink.tenant_id == tenancy.current_tenant_id(),
                        CustomerCompanyLink.account_id.in_([a.id for a in account_hits]),
                        CustomerCompanyLink.status == "ACTIVE",
                    )
                )).scalars().all()
                account_hit_customers = {l.account_id: l.customer_id for l in hit_links}
        except Exception:
            account_hits = []
            account_hit_customers = {}

    # Yangi oddiy mijozni biriktirish uchun korporativ mijozlar (joriy kompaniya).
    corporate_customers: list[Customer] = []
    corp_tid = tenancy.current_tenant_id()
    if can_write(user) and corp_tid is not None:
        try:
            corp_ids = set((await control.execute(
                select(CustomerCompanyLink.customer_id)
                .join(CustomerAccount,
                      CustomerAccount.id == CustomerCompanyLink.account_id)
                .where(CustomerCompanyLink.tenant_id == corp_tid,
                       CustomerCompanyLink.status == "ACTIVE",
                       CustomerAccount.kind == "CORPORATE")
            )).scalars().all())
            if corp_ids:
                corp_query = _scope_by_company(
                    select(Customer).where(
                        Customer.id.in_(list(corp_ids)),
                        Customer.deleted_at.is_(None),
                    ), Customer, user)
                corporate_customers = (await session.execute(
                    corp_query.order_by(Customer.name))).scalars().all()
        except Exception:
            corporate_customers = []

    # Tasdiq kutayotganlar (bot / ilova orqali ulanish) — «Mijozlar» sahifasining o'zida ko'rinadi va shu yerdan
    # tasdiqlanadi (egasining talabi 2026-12-11). Xatosi ro'yxatni buzmang.
    signup_waiting: list = []
    signup_total, signup_branch_names = 0, {}
    try:
        from apps.customer import signup_confirm
        tid_now = tenancy.current_tenant_id()
        if tid_now is not None:
            signup_waiting = await signup_confirm.waiting(control, tid_now, limit=20)
            signup_total = (await signup_confirm.waiting_counts(control, tid_now))["total"]
            # Qidiruvda — faqat mos keladiganlari; boshqa filtrlar (qarz / ta'minotchi / 1C / hisob) mijozga
            # tegishli, tasdiq kutayotgan odamga emas — ular filtrlanganda ko'rsatilmaydi.
            if search:
                low = search.lower()
                signup_waiting = [r for r in signup_waiting
                                  if low in (r.name or "").lower() or low in (r.phone or "")]
            elif debt or supplier or acc_role or acc_kind or acc_status or onec:
                signup_waiting = []
            branch_ids = {int(r.branch_id) for r in signup_waiting if r.branch_id}
            if branch_ids:
                signup_branch_names = dict((await session.execute(
                    select(Branch.id, Branch.name).where(Branch.id.in_(branch_ids)))).all())
    except Exception:  # noqa: BLE001
        signup_waiting, signup_total, signup_branch_names = [], 0, {}

    return _render(request, "customers.html", user, gender_labels=GENDER_LABELS, today=date.today().isoformat(),
                   signup_waiting=signup_waiting, signup_total=signup_total,
                   signup_branch_names=signup_branch_names,
                   signup_can_confirm=can_write(user, "customers"),
                   customers=page_customers, has_next=has_next, partial=False,
                   page=page, page_from=page_from, page_to=page_to, per_page=_common.PER_PAGE,
                   search=search, debt=debt, total=total,
                   sort=sort, dir=direction, qs=_qs(request),
                   acc_role=acc_role, acc_kind=acc_kind, acc_status=acc_status,
                   onec=onec, supplier=supplier, unsynced_count=unsynced_count,
                   accounts_by_customer=accounts_by_customer,
                   account_hits=account_hits,
                   account_avatars={a.id: user_avatar.customer_admin_url(a.id, getattr(a, "avatar_updated_at", None))
                                    for a in account_hits},
                   account_hit_customers=account_hit_customers,
                   show_accounts=show_accounts, accounts_total=accounts_total,
                   apage=apage, accounts_has_next=accounts_has_next,
                   corporate_customers=corporate_customers,
                   # Mijoz turi huquqi — SUPERADMIN, ADMIN, MANAGER, SUPERVISOR (customer_kind.py)
                   kind_can_edit=_kind_can_edit(user))

@router.post("/customers/create")
async def customer_create(
    name: str = Form(...),
    phone_number: str = Form(""),
    card_number: str = Form(""),
    address: str = Form(""),
    external_id: str = Form(""),
    kind: str = Form("INDIVIDUAL"),
    parent_customer_id: int = Form(0),
    parent_role: str = Form("STAFF"),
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

    supplier_flag = _form_flag(is_supplier)
    try:  # jinsi va yoshi: tug'ilgan sana ustun, bo'lmasa yoshdan taxminiy sana
        gender_code = normalize_gender(gender)
        birth = resolve_birth_date(birth_date, age)
    except ValueError:
        return _redirect("/customers", err="Jinsi yoki yosh/tug'ilgan sana noto'g'ri")
    kind = (kind or "INDIVIDUAL").strip().upper()
    if kind not in ("INDIVIDUAL", "CORPORATE"):
        kind = "INDIVIDUAL"
    if kind == "CORPORATE":
        if not phone_number.strip():
            return _redirect("/customers", err="Korporativ mijoz uchun telefon raqami majburiy")
        try:
            mobile_service.normalize_phone(phone_number)
        except HTTPException:
            return _redirect("/customers", err="Korporativ mijoz uchun telefon raqami noto'g'ri")
    link_role = "HEAD" if kind == "CORPORATE" else None
    tenant_id = tenancy.current_tenant_id()

    # Oddiy mijozni mavjud korporativ mijozga biriktirish (ixtiyoriy).
    parent: Customer | None = None
    parent_id = 0
    if kind == "INDIVIDUAL" and parent_customer_id:
        parent = await session.get(Customer, parent_customer_id)
        if (parent is None or parent.deleted_at is not None
                or not _company_ok(user, parent.company_id)):
            return _redirect("/customers", err="Korporativ mijoz topilmadi")
        is_corporate = None
        if tenant_id is not None:
            try:
                is_corporate = (await control.execute(
                    select(CustomerCompanyLink.id)
                    .join(CustomerAccount,
                          CustomerAccount.id == CustomerCompanyLink.account_id)
                    .where(CustomerCompanyLink.tenant_id == tenant_id,
                           CustomerCompanyLink.customer_id == parent_customer_id,
                           CustomerCompanyLink.status == "ACTIVE",
                           CustomerAccount.kind == "CORPORATE")
                )).first()
            except Exception:
                is_corporate = None
        if is_corporate is None:
            return _redirect("/customers", err="Tanlangan mijoz korporativ emas")
        parent_id = parent.id
        parent_role = (parent_role or "STAFF").strip().upper()
        link_role = parent_role if parent_role in ("HEAD", "MANAGER", "STAFF") else "STAFF"

    company = await session.get(Company, tenant_id) if tenant_id else None
    onec_ext = external_id.strip()
    onec_warn = ""
    # 1C sozlangan bo'lsa — mijoz add_client bilan 1C da ham ochiladi
    # (kind/role/is_active/card_number/parent_external_id kalitlari bilan).
    # 1C javob bermasa lokal mijoz baribir yaratiladi (ogohlantirish bilan).
    if not onec_ext and company is not None:
        try:
            from apps.customer.routes import create_client_in_1c, onec_configured
            if onec_configured(user, company):
                if parent is not None and not parent.external_id:
                    onec_warn = ("Ota-korporativ mijozning 1C kodi yo'q — mijoz 1C ga "
                                 "yuborilmadi; avval ota-mijozni 1C ga yuboring")
                else:
                    onec_ext = await create_client_in_1c(
                        user,
                        client_name=name.strip(),
                        phone=phone_number.strip() or None,
                        address=address.strip() or None,
                        comment="TezSavdo admin panel orqali yaratildi",
                        company=company,
                        kind=kind,
                        role=link_role or "CUSTOMER",
                        is_active=True,
                        card_number=card_number.strip() or None,
                        parent_external_id=parent.external_id if parent else None,
                        is_supplier=supplier_flag,
                        phone_number1=phone_number1.strip() or None,
                        gender=gender_code,
                        birth_date=birth,
                    )
        except HTTPException as e:
            onec_warn = f"1C ga yuborilmadi: {e.detail}"
        except Exception as e:  # noqa: BLE001
            onec_warn = f"1C ga yuborilmadi: {str(e)[:120]}"

    if onec_ext:
        existing = (await session.execute(
            select(Customer).where(Customer.external_id == onec_ext)
        )).scalar_one_or_none()
        if existing is not None:
            existing.name = name.strip()
            if phone_number.strip():
                existing.phone_number = phone_number.strip()
            if phone_number1.strip():
                existing.phone_number1 = phone_number1.strip()
            if card_number.strip():
                existing.card_number = card_number.strip()
            if address.strip():
                existing.address = address.strip()
            existing.is_supplier = supplier_flag
            if gender_code:
                existing.gender = gender_code
            if birth:
                existing.birth_date = birth
            existing.deleted_at = None
            try:
                await session.commit()
            except Exception as e:  # noqa: BLE001
                await session.rollback()
                return _redirect("/customers", err=f"Xato: {str(e)[:120]}")
            if existing.phone_number and tenant_id:
                try:
                    await mobile_service.ensure_account_and_link(
                        existing.phone_number, tenant_id, existing.id, existing.name,
                        role=link_role, kind=kind, parent_customer_id=parent_id or None,
                        gender=existing.gender, birth_date=existing.birth_date)
                except Exception:  # noqa: BLE001
                    pass
            return _redirect("/customers",
                             msg=f"Mijoz 1C da mavjud edi — yangilandi ({onec_ext})",
                             err=onec_warn or None)

    customer = Customer(
        name=name.strip(),
        phone_number=phone_number.strip() or None,
        card_number=card_number.strip() or None,
        address=address.strip() or None,
        external_id=onec_ext or None,
        company_id=user.company_id or tenant_id,
        is_supplier=supplier_flag,
        phone_number1=phone_number1.strip() or None,
        gender=gender_code,
        birth_date=birth,
    )
    session.add(customer)
    try:
        await session.commit()
    except Exception as e:
        await session.rollback()
        return _redirect("/customers", err=f"Xato: {str(e)[:120]}")
    await session.refresh(customer)
    # Global mobil hisob — mijoz shu telefon bilan ilovaga kira olishi uchun.
    if customer.phone_number and tenant_id:
        try:
            await mobile_service.ensure_account_and_link(
                customer.phone_number, tenant_id, customer.id, customer.name,
                role=link_role, kind=kind, parent_customer_id=parent_id or None,
                gender=customer.gender, birth_date=customer.birth_date)
        except Exception:  # noqa: BLE001
            pass
    return _redirect("/customers", msg="Mijoz qo'shildi", err=onec_warn or None)

@router.get("/customers/{customer_id}", response_class=HTMLResponse)
async def customer_detail(
    customer_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    customer = (await session.execute(
        select(Customer).where(Customer.id == customer_id)
    )).scalar_one_or_none()
    if not customer or not _company_ok(user, customer.company_id):
        return _redirect("/customers", err="Mijoz topilmadi")
    transactions = (await session.execute(
        select(CustomerTransaction)
        .where(CustomerTransaction.customer_id == customer_id)
        .order_by(CustomerTransaction.id.desc())
        .limit(50)
    )).scalars().all()
    # Global mobil hisob — avval joriy kompaniyadagi bog'lanish, keyin telefon.
    account = None
    account_link = None
    tid = tenancy.current_tenant_id()
    if tid is not None:
        try:
            account_link = (await control.execute(
                select(CustomerCompanyLink)
                .where(
                    CustomerCompanyLink.tenant_id == tid,
                    CustomerCompanyLink.customer_id == customer_id,
                )
                .order_by((CustomerCompanyLink.status == "ACTIVE").desc(),
                          CustomerCompanyLink.id.desc())
            )).scalars().first()
            if account_link is not None:
                account = await control.get(CustomerAccount, account_link.account_id)
        except Exception:
            account_link = None
    corporate_parent = None
    if account_link is not None and account_link.parent_customer_id:
        corporate_parent = await session.get(Customer, account_link.parent_customer_id)
    if account is None and customer.phone_number:
        try:
            phone = mobile_service.normalize_phone(customer.phone_number)
            account = (await control.execute(
                select(CustomerAccount).where(CustomerAccount.phone == phone)
            )).scalar_one_or_none()
        except Exception:
            account = None
    # Ochiq qarzlar chek kesimida — qaytarish sanasi va izohi bilan (apps/customer/debt_due.py)
    from apps.customer import debt_due
    open_debts = await debt_due.customer_debts(session, customer)
    # Mijoz turi (INDIVIDUAL/CORPORATE) — SUPERADMIN, ADMIN, MANAGER, SUPERVISOR (apps/retail_admin/customer_kind.py)
    from apps.retail_admin import customer_kind as ck_ctx
    kind_can, kind_reason = await ck_ctx.kind_editable(session, control, user, customer)
    return _render(request, "customer_detail.html", user, gender_labels=GENDER_LABELS,
                   kind_labels=ck_ctx.KIND_LABELS, kind_can=kind_can, kind_reason=kind_reason,
                   current_kind=(account.kind if account is not None else None),
                   open_debts=open_debts,
                   # Jami — so'mdagi qarzlar; boshqa valyutadagilari alohida (aralashtirilmaydi)
                   debt_open_total=sum((d.outstanding for d in open_debts if d.currency == "UZS"), Decimal("0")),
                   debt_open_by_currency=debt_due.summary(open_debts)["ALL"]["by_currency"],
                   c=customer, transactions=transactions, account=account,
                   account_link=account_link,
                   corporate_parent=corporate_parent,
                   tx_types=[t.value for t in CustomerTransactionType],
                   cashboxes=await _company_cashboxes(session, user),
                   # Ta'minotchi: hisob-kitob (qarz/olingan/to'langan) + qabul formasi uchun (faqat belgi bo'lsa)
                   supplier=(await supplier_ledger.supplier_summary(session, customer)
                             if customer.is_supplier else None),
                   products_for_receipt=(await _receipt_products(session, user)) if customer.is_supplier else [],
                   warehouses_for_receipt=(await _receipt_warehouses(session, user)) if customer.is_supplier else [])

@router.post("/customers/{customer_id}/supplier-receipt")
async def customer_supplier_receipt(
    customer_id: int,
    product_id: str = Form(""),
    quantity: str = Form(""),
    cost_price: str = Form(""),
    warehouse_id: str = Form(""),
    expiry_date: str = Form(""),
    note: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Ta'minotchidan qabul: omborga kirim + ta'minotchiga qarz — bitta tranzaksiyada (egasining talabi 2026-12-08)."""
    back = f"/customers/{customer_id}"
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    customer = (await session.execute(select(Customer).where(Customer.id == customer_id))).scalar_one_or_none()
    if not customer or not _company_ok(user, customer.company_id):
        return _redirect("/customers", err="Mijoz topilmadi")
    if not customer.is_supplier:
        return _redirect(back, err="Bu mijoz ta'minotchi emas — avval «Ta'minotchi» belgisini qo'ying")
    if not product_id.strip().isdigit():
        return _redirect(back, err="Tovar tanlanmagan")
    try:
        receipt = await supplier_ledger.receive_from_supplier(
            session, customer=customer, product_id=int(product_id),
            quantity=_dec(quantity), cost_price=_dec(cost_price) if cost_price.strip() else None,
            warehouse_id=int(warehouse_id) if warehouse_id.strip().isdigit() else None,
            expiry_date=_parse_date(expiry_date), note=note.strip(),
            company_id=_cid(user), username=user.username or "",
        )
        await session.commit()
    except Exception as e:  # noqa: BLE001 — ombor kirimi va qarz birga qaytadi
        await session.rollback()
        return _redirect(back, err=f"Qabul qilinmadi: {str(e)[:150]}")
    return _redirect(back, msg=f"Qabul: {receipt.quantity:g} dona, {receipt.total:,.0f} so'm — ta'minotchi hisobiga yozildi".replace(",", " "))

@router.post("/customers/{customer_id}/supplier-pay")
async def customer_supplier_pay(
    customer_id: int,
    amount: str = Form(""),
    cashbox_id: str = Form(""),
    payment_type: str = Form("CASH"),
    note: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Ta'minotchiga to'lov — qarz kamayadi (mavjud `PAYMENT` tranzaksiyasi)."""
    back = f"/customers/{customer_id}"
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    customer = (await session.execute(select(Customer).where(Customer.id == customer_id))).scalar_one_or_none()
    if not customer or not _company_ok(user, customer.company_id):
        return _redirect("/customers", err="Mijoz topilmadi")
    try:
        await supplier_ledger.pay_supplier(
            session, customer=customer, amount=_dec(amount),
            cashbox_id=int(cashbox_id) if cashbox_id.strip().isdigit() else None,
            payment_type=payment_type or "CASH", note=note.strip(), company_id=_cid(user),
        )
        await session.commit()
    except Exception as e:  # noqa: BLE001
        await session.rollback()
        return _redirect(back, err=f"To'lov qilinmadi: {str(e)[:150]}")
    return _redirect(back, msg="To'lov yozildi — ta'minotchi qarzi kamaydi")

@router.post("/customers/{customer_id}/tx")
async def customer_add_tx(
    customer_id: int,
    transaction_type: str = Form(...),
    amount: str = Form(...),
    note: str = Form(""),
    cashbox_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Mijoz balansi harakati admin paneldan. PAYMENT (qarz undirish) — kassa API bilan bir xil qoidalar (B01/B02):
    kassa majburiy va faol, to'lov turi kassa turidan, summa qolgan qarzdan oshmaydi — panel orqali chetlab o'tilmaydi."""
    from apps.base.errors import explain
    from apps.customer import debt

    if not can_write(user):
        return _redirect(f"/customers/{customer_id}", err=READONLY_ERR)
    customer = (await session.execute(
        select(Customer).where(Customer.id == customer_id).with_for_update()
    )).scalar_one_or_none()
    if not customer or not _company_ok(user, customer.company_id):
        return _redirect("/customers", err="Mijoz topilmadi")
    tx_type = CustomerTransactionType(transaction_type)
    amount_d = _dec(amount)
    fields: dict = {}
    if tx_type == CustomerTransactionType.PAYMENT:
        if not cashbox_id.strip().isdigit():
            return _redirect(f"/customers/{customer_id}", err="Qarz to'lovi uchun pul tushgan kassani tanlang")
        allowed_ids = {c.id for c in await _company_cashboxes(session, user)}
        if int(cashbox_id) not in allowed_ids:
            return _redirect(f"/customers/{customer_id}", err="Kassa topilmadi yoki faol emas")
        try:
            box_id, ptype = await debt.resolve_payment_account(session, int(cashbox_id), None)
            await debt.check_debt_collection(session, customer, amount_d, None)
            amount_d = debt.collection_amount(amount_d)
        except HTTPException as e:
            await session.rollback()
            return _redirect(f"/customers/{customer_id}", err=explain(e.detail, e.status_code)[0])
        fields = {"cashbox_id": box_id, "payment_type": ptype, "cashier_id": user.id}
    # Kassa API (`POST /customers/transactions`) bilan bir xil yo'l: balans UZS +
    # multivalyuta jadvalida yangilanadi, qarz to'lovi 1C navbatiga tushadi
    await record_customer_transaction(
        session, customer, transaction_type=tx_type, amount=amount_d,
        note=note.strip() or f"Admin panel: {user.username}",
        company_id=user.company_id, **fields,
    )
    await session.commit()
    return _redirect(f"/customers/{customer_id}", msg="Tranzaksiya qo'shildi")

@router.post("/customers/{customer_id}/push-1c")
async def customer_push_1c(
    customer_id: int,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Mavjud mijozni 1C da `add_client` bilan ochib, kodini saqlaydi.

    Basic auth: `create_client_in_1c` kompaniyaning `onec_login` /
    `onec_password` hisobini ustun qo'llaydi (kassa bilan bir xil), bo'sh
    bo'lsa — foydalanuvchining shaxsiy 1C logini.
    """
    if not can_write(user):
        return _redirect(f"/customers/{customer_id}", err=READONLY_ERR)
    customer = (await session.execute(
        select(Customer).where(Customer.id == customer_id)
    )).scalar_one_or_none()
    if not customer or not _company_ok(user, customer.company_id):
        return _redirect("/customers", err="Mijoz topilmadi")
    if customer.external_id:
        return _redirect(f"/customers/{customer_id}",
                         msg=f"1C kodi allaqachon mavjud: {customer.external_id}")
    tenant_id = tenancy.current_tenant_id()
    company = await session.get(Company, tenant_id) if tenant_id else None
    kind, role, parent_id, parent_ext = await _customer_onec_context(
        control, session, tenant_id, customer)
    if parent_id and not parent_ext:
        return _redirect(
            f"/customers/{customer_id}",
            err="Ota-korporativ mijozning 1C kodi yo'q — avval ota-mijozni 1C ga yuboring")
    try:
        from apps.customer.routes import create_client_in_1c, onec_configured
        if company is None or not onec_configured(user, company):
            return _redirect(f"/customers/{customer_id}",
                             err="Kompaniya uchun 1C sozlanmagan")
        ext = await create_client_in_1c(
            user,
            client_name=customer.name,
            phone=customer.phone_number,
            address=customer.address,
            comment="TezSavdo admin panel: mavjud mijozni 1C ga yuborish",
            company=company,
            kind=kind,
            role=role,
            is_active=True,
            card_number=customer.card_number,
            parent_external_id=parent_ext,
            is_supplier=customer.is_supplier,
            phone_number1=customer.phone_number1,
        )
        duplicate = (await session.execute(
            select(Customer).where(Customer.external_id == ext,
                                   Customer.id != customer.id)
        )).scalar_one_or_none()
        if duplicate is not None:
            return _redirect(f"/customers/{customer_id}",
                             err=f"1C kodi boshqa mijozga bog'langan: {ext}")
        customer.external_id = ext
        await session.commit()
    except HTTPException as e:
        await session.rollback()
        return _redirect(f"/customers/{customer_id}", err=f"1C: {e.detail}")
    except Exception as e:  # noqa: BLE001
        await session.rollback()
        return _redirect(f"/customers/{customer_id}", err=f"1C: {str(e)[:120]}")
    if customer.phone_number and tenant_id:
        try:
            await mobile_service.ensure_account_and_link(
                customer.phone_number, tenant_id, customer.id, customer.name,
                role=role if role in ("HEAD", "MANAGER", "STAFF") else None,
                kind=kind, parent_customer_id=parent_id)
        except Exception:  # noqa: BLE001
            pass
    return _redirect(f"/customers/{customer_id}", msg=f"1C ga yuborildi: {ext}")

__all__ = ['customers_page', 'customer_create', 'customer_detail', 'customer_supplier_receipt', 'customer_supplier_pay', 'customer_add_tx', 'customer_push_1c']
