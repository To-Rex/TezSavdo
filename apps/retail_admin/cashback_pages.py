"""Retail admin — Keshbek qoidalari (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/cashback", response_class=HTMLResponse)
async def cashback_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_view(user, "cashback"):
        return _redirect("/", err="Kashbek bo'limiga ruxsat yo'q")
    qp = request.query_params
    f_status = qp.get("status", "")          # '' | active | paused
    f_kind = (qp.get("kind", "") or "").upper()  # '' | ALL | INDIVIDUAL | CORPORATE
    if f_kind not in CUSTOMER_KINDS:
        f_kind = ""
    q = (qp.get("q") or "").strip()
    rules_all = (await session.execute(
        select(CashbackRule).where(CashbackRule.deleted_at.is_(None)).order_by(CashbackRule.id.desc())
    )).scalars().all()
    categories = (await session.execute(
        _scope_by_company(select(Category).where(Category.deleted_at.is_(None)), Category, user)
        .order_by(Category.name)
    )).scalars().all()
    branches = await _branches_for(session, user)
    cat_names = {c.id: c.name for c in categories}
    product_ids = {r.product_id for r in rules_all if r.product_id is not None}
    products = {pid: (name, ext) for pid, name, ext in (await session.execute(
        select(Product.id, Product.name, Product.external_id).where(Product.id.in_(product_ids)))).all()} if product_ids else {}
    now = datetime.now()

    def period_state(r) -> str:
        if r.starts_at is not None and now < r.starts_at:
            return "upcoming"
        if r.ends_at is not None and now > r.ends_at:
            return "ended"
        return "running"

    rules = []
    for r in rules_all:
        if f_status == "active" and not r.is_active:
            continue
        if f_status == "paused" and r.is_active:
            continue
        if f_kind and (r.customer_kind or "ALL").upper() != f_kind:
            continue
        if q:
            hay = " ".join([r.name or "", cat_names.get(r.category_id, "") if r.category_id else "",
                            " ".join(products.get(r.product_id, ("", "")) or ()) if r.product_id else ""]).lower()
            if q.lower() not in hay:
                continue
        rules.append(r)
    counts = {
        "all": len(rules_all),
        "active": sum(1 for r in rules_all if r.is_active),
        "paused": sum(1 for r in rules_all if not r.is_active),
        "kinds": {k: sum(1 for r in rules_all if (r.customer_kind or "ALL").upper() == k) for k in CUSTOMER_KINDS},
    }
    txs = (await session.execute(
        select(CustomerBonusTransaction, Customer.name, Sale.external_id)
        .join(Customer, Customer.id == CustomerBonusTransaction.customer_id)
        .outerjoin(Sale, Sale.id == CustomerBonusTransaction.sale_id)
        .order_by(CustomerBonusTransaction.id.desc()).limit(100)
    )).all()
    issued = (await session.execute(
        select(func.coalesce(func.sum(CustomerBonusTransaction.amount), 0))
        .where(CustomerBonusTransaction.kind == "ACCRUAL")
    )).scalar() or 0
    # SPEND manfiy yoziladi — KPI da musbat ko'rsatamiz
    spent = abs((await session.execute(
        select(func.coalesce(func.sum(CustomerBonusTransaction.amount), 0))
        .where(CustomerBonusTransaction.kind == "SPEND")
    )).scalar() or 0)
    spent_month_q = (await session.execute(
        select(func.coalesce(func.sum(CustomerBonusTransaction.amount), 0), func.count(CustomerBonusTransaction.id))
        .where(CustomerBonusTransaction.kind == "SPEND",
               CustomerBonusTransaction.created_at >= now.replace(day=1, hour=0, minute=0, second=0, microsecond=0))
    )).one()
    spent_month, spent_month_n = abs(spent_month_q[0] or 0), int(spent_month_q[1] or 0)
    from apps.cashback import payment as bonus_pay
    pay_conf = await bonus_pay.settings(session, _cid(user))
    total_balance = (await session.execute(
        select(func.coalesce(func.sum(Customer.bonus_balance), 0))
    )).scalar() or 0
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    issued_month = (await session.execute(
        select(func.coalesce(func.sum(CustomerBonusTransaction.amount), 0))
        .where(CustomerBonusTransaction.kind == "ACCRUAL", CustomerBonusTransaction.created_at >= month_start)
    )).scalar() or 0
    # Keshbek muddati: sozlama, joriy davr (PERIOD), kuygan / yaqinda kuyadigan summalar, harakatlar muddati
    from apps.cashback import expiry as bonus_expiry
    expiry_pol = await bonus_expiry.policy(session, _cid(user))
    now = bonus_expiry.current_time()
    expiry_stats = await bonus_expiry.stats(session, expiry_pol, now)
    tx_lots = await bonus_expiry.lots_by_tx(session, [tx.id for tx, _n, _s in txs if tx.amount is not None and tx.amount > 0])
    # Hozir haqiqatan ishlayotgan qoidalar (faol + muddat ichida) — sahifa boshidagi «1-qadam» uchun
    running_rules = [r for r in rules_all if r.is_active and period_state(r) == "running"]
    tx_counts: dict[str, int] = {}
    for tx, _n, _s in txs:
        tx_counts[tx.kind] = tx_counts.get(tx.kind, 0) + 1
    return _render(request, "cashback.html", user,
                   running_rules=running_rules, tx_counts=tx_counts,
                   expiry_pol=expiry_pol, expiry_stats=expiry_stats, expiry_label=bonus_expiry.describe(expiry_pol),
                   expiry_period=bonus_expiry.period_bounds(expiry_pol, now), tx_lots=tx_lots, now=now,
                   expiry_valid_until=bonus_expiry.valid_until, expiry_grace_days=bonus_expiry.GRACE_DAYS,
                   rules=rules, categories=categories, branches=branches, txs=txs,
                   issued=issued, spent=spent, total_balance=total_balance, issued_month=issued_month,
                   spent_month=spent_month, spent_month_n=spent_month_n, pay_conf=pay_conf,
                   counts=counts, f_status=f_status, f_kind=f_kind, q=q, qs=_qs(request),
                   branch_names={b.id: b.name for b in branches},
                   cat_names=cat_names, product_info=products, period_state=period_state,
                   kind_labels=CUSTOMER_KIND_LABELS, customer_kinds=CUSTOMER_KINDS,
                   scope_labels={"ALL": "Butun savat", "CATEGORY": "Kategoriya", "PRODUCT": "Tovar"})

@router.post("/cashback/settings")
async def cashback_settings(
    request: Request,
    bonus_pay_enabled: str = Form(""),
    bonus_pay_max_percent: str = Form("0"),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Bonus bilan to'lash sozlamalari (kompaniya): yoqilgan/o'chirilgan va chekning maks. foizi (0 — chegarasiz).
    Kassaga `/sync/catalog` → `settings` bilan boradi; server har sotuvda ham tekshiradi."""
    if not can_write(user, "cashback"):
        return _redirect("/cashback", err=READONLY_ERR)
    raw = (bonus_pay_max_percent or "0").strip().replace(",", ".")
    try:
        pct = int(Decimal(raw)) if raw else 0
    except (InvalidOperation, ValueError):
        return _redirect("/cashback?dlg=pay", err="Maksimal foiz butun son bo'lsin (0–100)")
    if pct < 0 or pct > 100:
        return _redirect("/cashback?dlg=pay", err="Maksimal foiz 0 dan 100 gacha bo'lsin (0 — chegara yo'q)")
    q = select(Company).where(Company.deleted_at.is_(None))
    if _cid(user) is not None:
        q = q.where(Company.id == _cid(user))
    company = (await session.execute(q.order_by(Company.id).limit(1))).scalars().first()
    if company is None:
        return _redirect("/cashback", err="Kompaniya topilmadi")
    enabled = bonus_pay_enabled in ("on", "1", "true", "yes")
    company.bonus_pay_enabled = enabled
    company.bonus_pay_max_percent = pct
    await session.commit()
    state = "yoqildi" if enabled else "o'chirildi"
    limit = f", chek summasining ko'pi bilan {pct}%" if (enabled and pct) else (", chegarasiz" if enabled else "")
    return _redirect("/cashback", msg=f"Bonus bilan to'lash {state}{limit}")

@router.post("/cashback/expiry")
async def cashback_expiry_settings(
    request: Request,
    bonus_expiry_mode: str = Form("NONE"),
    bonus_expiry_value: str = Form(""),
    bonus_expiry_unit: str = Form("DAY"),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Keshbek muddati (kompaniya): NONE — muddatsiz; ROLLING — har bir keshbek olingan kunidan N kun/oy; PERIOD —
    davr oxirida kuyadi. O'zgarganda shu paytgacha yig'ilgan keshbek muddati bugundan yangi qoida bo'yicha sanaladi
    (`apps/cashback/expiry.apply_policy`) — hech kimning keshbeki birdan kuyib ketmaydi."""
    if not can_write(user, "cashback"):
        return _redirect("/cashback", err=READONLY_ERR)
    from apps.cashback import expiry as bonus_expiry

    q = select(Company).where(Company.deleted_at.is_(None))
    if _cid(user) is not None:
        q = q.where(Company.id == _cid(user))
    company = (await session.execute(q.order_by(Company.id).limit(1))).scalars().first()
    if company is None:
        return _redirect("/cashback", err="Kompaniya topilmadi")
    try:
        changed = await bonus_expiry.apply_policy(session, company, bonus_expiry_mode, bonus_expiry_value, bonus_expiry_unit)
    except ValueError as e:
        await session.rollback()
        return _redirect("/cashback?dlg=expiry", err=str(e))
    await session.commit()
    pol = await bonus_expiry.policy(session, company.id)
    if not changed:
        return _redirect("/cashback", msg="Kashbek muddati o'zgarmadi")
    tail = "" if not pol.active else " Shu paytgacha yig'ilgan kashbek muddati bugundan sanaladi."
    return _redirect("/cashback", msg=f"Kashbek muddati saqlandi: {bonus_expiry.describe(pol).lower()}.{tail}")

@router.post("/cashback/create")
async def cashback_create(
    name: str = Form(...),
    scope: str = Form("ALL"),
    branch_id: str = Form(""),
    category_id: str = Form(""),
    product_external_id: str = Form(""),
    min_qty: str = Form(""),
    min_amount: str = Form(""),
    percent: str = Form(""),
    fixed_amount: str = Form(""),
    starts_at: str = Form(""),
    ends_at: str = Form(""),
    is_active: str = Form(""),
    customer_kind: str = Form("ALL"),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/cashback", err=READONLY_ERR)
    fields = await _cashback_rule_input(
        session, name=name, scope=scope, branch_id=branch_id, category_id=category_id,
        product_external_id=product_external_id, min_qty=min_qty, min_amount=min_amount, percent=percent,
        fixed_amount=fixed_amount, starts_at=starts_at, ends_at=ends_at, is_active=is_active, customer_kind=customer_kind)
    if isinstance(fields, str):
        return _redirect("/cashback?dlg=new", err=fields)
    session.add(CashbackRule(company_id=_cid(user), **fields))
    await session.commit()
    return _redirect("/cashback", msg=f"Kashbek qoidasi qo'shildi: {fields['name']} ({CUSTOMER_KIND_LABELS[fields['customer_kind']].lower()})")

@router.post("/cashback/{rule_id}/update")
async def cashback_update(
    rule_id: int,
    name: str = Form(...),
    scope: str = Form("ALL"),
    branch_id: str = Form(""),
    category_id: str = Form(""),
    product_external_id: str = Form(""),
    min_qty: str = Form(""),
    min_amount: str = Form(""),
    percent: str = Form(""),
    fixed_amount: str = Form(""),
    starts_at: str = Form(""),
    ends_at: str = Form(""),
    is_active: str = Form(""),
    customer_kind: str = Form("ALL"),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Qoidani tahrirlash — yaratish bilan bir xil maydonlar va tekshiruvlar; keyingi sotuvlardan kuchga kiradi,
    avval hisoblangan bonuslarga tegmaydi."""
    if not can_write(user):
        return _redirect("/cashback", err=READONLY_ERR)
    rule = await session.get(CashbackRule, rule_id)
    if rule is None or rule.deleted_at is not None:
        return _redirect("/cashback", err="Qoida topilmadi")
    fields = await _cashback_rule_input(
        session, name=name, scope=scope, branch_id=branch_id, category_id=category_id,
        product_external_id=product_external_id, min_qty=min_qty, min_amount=min_amount, percent=percent,
        fixed_amount=fixed_amount, starts_at=starts_at, ends_at=ends_at, is_active=is_active, customer_kind=customer_kind)
    if isinstance(fields, str):
        return _redirect(f"/cashback?dlg=edit&rule={rule_id}", err=fields)
    for key, value in fields.items():
        setattr(rule, key, value)
    await session.commit()
    return _redirect("/cashback", msg=f"«{rule.name}» yangilandi")

@router.post("/cashback/{rule_id}/toggle")
async def cashback_toggle(
    rule_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/cashback", err=READONLY_ERR)
    rule = await session.get(CashbackRule, rule_id)
    if rule is None or rule.deleted_at is not None:
        return _redirect("/cashback", err="Qoida topilmadi")
    rule.is_active = not bool(rule.is_active)
    await session.commit()
    return _redirect("/cashback", msg=f"«{rule.name}»: {'yoqildi' if rule.is_active else 'to‘xtatildi'}")

@router.post("/cashback/{rule_id}/delete")
async def cashback_delete(
    rule_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/cashback", err=READONLY_ERR)
    rule = await session.get(CashbackRule, rule_id)
    if rule is None or rule.deleted_at is not None:
        return _redirect("/cashback", err="Qoida topilmadi")
    rule.deleted_at = datetime.now()
    rule.is_active = False
    await session.commit()
    return _redirect("/cashback", msg=f"«{rule.name}» o'chirildi")

@router.get("/customer-accounts", response_class=HTMLResponse)
async def customer_accounts_page(
    request: Request,
    user: User = Depends(get_admin_user),
):
    """Eski manzil: endi yagona «Mijozlar» sahifasiga yo'naltiradi.

    Eski filtrlar yangi nomlarga ko'chiriladi (`q`→`search`, `role`→`acc_role`,
    `kind`→`acc_kind`, `status`→`acc_status`), shuning uchun xatcho'plar ishlaydi.
    """
    if not is_superadmin(user):
        return _redirect("/", err="Bu bo'lim faqat SUPERADMIN uchun")
    mapping = {"q": "search", "role": "acc_role",
               "kind": "acc_kind", "status": "acc_status"}
    params: dict[str, str] = {}
    for key, value in request.query_params.items():
        if key == "tab":
            continue
        params[mapping.get(key, key)] = value
    query = f"?{urlencode(params)}" if params else ""
    return RedirectResponse(url=f"/retail-admin/customers{query}", status_code=303)

@router.post("/customer-accounts/{account_id}/update")
async def customer_account_update(
    account_id: int,
    role: str = Form(""),
    kind: str = Form(""),
    status: str = Form(""),
    gender: str = Form(None),
    birth_date: str = Form(None),
    age: str = Form(None),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/customers", err="Bu bo'lim faqat SUPERADMIN uchun")
    account = await control.get(CustomerAccount, account_id)
    if account is None:
        return _redirect("/customers", err="Hisob topilmadi")
    # Jinsi / tug'ilgan sana — global: hisobda va bog'langan har kompaniya mijoz qatorida (forma maydon yubormasa tegilmaydi)
    if gender is not None or birth_date is not None or age is not None:
        try:
            new_gender = normalize_gender(gender) if gender is not None else ...
            if birth_date is None and age is None:
                new_birth = ...
            elif (birth_date or "").strip():
                new_birth = resolve_birth_date(birth_date, None)
            elif (age or "").strip():
                # forma avvalgi yoshni qaytargan bo'lsa saqlangan sana saqlanadi
                new_birth = (... if account.birth_date is not None and age_of(account.birth_date) == int(age)
                             else resolve_birth_date(None, age))
            else:
                new_birth = None
        except ValueError:
            return _redirect("/customers", err="Jinsi yoki yosh/tug'ilgan sana noto'g'ri")
        await mobile_service.set_account_demographics(control, account, gender=new_gender, birth_date=new_birth)
    if role in CUSTOMER_ACCOUNT_ROLES:
        account.role = role
    if kind in CUSTOMER_ACCOUNT_KINDS:
        # Tur global — bog'langan hamma kompaniya kassalariga ham yetkaziladi
        await mobile_service.set_account_kind(control, account, kind)
    if status in ("ACTIVE", "BLOCKED"):
        account.status = status
    await control.commit()
    return _redirect("/customers", msg=f"Hisob {account.phone} yangilandi")

@router.post("/customers/{customer_id}/kind")
async def customer_set_kind(
    customer_id: int,
    kind: str = Form(...),
    next: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Mijozni jismoniy ↔ korporativ qilish — SUPERADMIN, ADMIN, MANAGER, SUPERVISOR.

    `apps/retail_admin/customer_kind.py`: huquq tekshiruvi, global hisobni topish/ochish, turni yozish.
    Tur GLOBAL (`customer_accounts.kind`) — bog'langan hamma kompaniya kassalariga yetkaziladi
    (`mobile_service.set_account_kind` + `touch_account_customers`). Mijoz telefonsiz bo'lsa — 400
    (korporativ hisob telefon bilan bog'lanadi).
    """
    from apps.retail_admin import customer_kind as ck

    target = (next or "").strip()
    # Faqat panel ichidagi manzil (ochiq yo'naltirishdan himoya)
    if not target.startswith("/customers"):
        target = f"/customers/{customer_id}"

    customer = (await session.execute(
        select(Customer).where(Customer.id == customer_id)
    )).scalar_one_or_none()
    if customer is None:
        return _redirect(target, err="Mijoz topilmadi")

    allowed, reason = await ck.kind_editable(session, control, user, customer)
    if not allowed:
        return _redirect(target, err=reason)

    new_kind = (kind or "").strip().upper()
    if new_kind not in ("INDIVIDUAL", "CORPORATE"):
        return _redirect(target, err="Tur noto'g'ri (INDIVIDUAL yoki CORPORATE)")

    account = await ck.ensure_account(session, control, customer)
    if account is None:
        return _redirect(target, err="Korporativ qilish uchun mijozning telefon raqami kerak")

    changed = await mobile_service.set_account_kind(control, account, new_kind)
    await control.commit()
    if not changed:
        return _redirect(target, msg=f"Mijoz allaqachon {ck.KIND_LABELS[new_kind].lower()}")
    # Jurnal — «kim, qachon, nima qildi» (mavjud `sync_logs` naqshi, PRODUCT_ADMIN kabi).
    # Xatosi amalni buzmaydi: tur allaqachon yozilgan.
    who = user.username or getattr(user, "email", None) or f"#{user.id}"
    session.add(SyncLog(
        entity_type="CUSTOMER_KIND",
        entity_id=str(customer.id),
        direction=SyncDirection.FROM_1C,
        status="DONE",
        message=f"{who} — mijoz turi: {ck.KIND_LABELS.get(new_kind, new_kind)}"[:500],
        company_id=user.company_id,
    ))
    await session.commit()
    return _redirect(target, msg=f"Mijoz turi: {ck.KIND_LABELS[new_kind]}")

@router.get("/customer-accounts/{account_id}", response_class=HTMLResponse)
async def customer_account_detail(
    account_id: int,
    request: Request,
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/customers", err="Bu bo'lim faqat SUPERADMIN uchun")
    account = await control.get(CustomerAccount, account_id)
    if account is None:
        return _redirect("/customers", err="Hisob topilmadi")
    links = (await control.execute(
        select(CustomerCompanyLink)
        .where(CustomerCompanyLink.account_id == account_id)
        .order_by(CustomerCompanyLink.tenant_id)
    )).scalars().all()
    suppliers = (await control.execute(
        select(CustomerSupplier)
        .where(CustomerSupplier.account_id == account_id, CustomerSupplier.status == "ACTIVE")
        .order_by(CustomerSupplier.id.desc())
    )).scalars().all()
    from apps.user import avatar as user_avatar
    tenant_names = {t.id: t.name for t in tenancy.cached_tenants().values()}
    linked_tids = {l.tenant_id for l in links if l.status == "ACTIVE"}
    available = sorted(
        ((t.id, t.name) for t in tenancy.cached_tenants().values()
         if t.status == "active" and t.id not in linked_tids),
        key=lambda x: (x[1] or "").lower(),
    )
    return _render(request, "customer_account_detail.html", user, gender_labels=GENDER_LABELS,
                   a=account, links=links, suppliers=suppliers,
                   account_avatar_url=user_avatar.customer_admin_url(account.id, getattr(account, "avatar_updated_at", None)),
                   tenant_names=tenant_names, available=available,
                   roles=CUSTOMER_ACCOUNT_ROLES, kinds=CUSTOMER_ACCOUNT_KINDS,
                   status_labels=CUSTOMER_ORDER_STATUSES)

@router.post("/customer-accounts/{account_id}/attach")
async def customer_account_attach(
    account_id: int,
    tenant_id: int = Form(...),
    name: str = Form(""),
    next: str = Form(""),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Global hisobni kompaniyaga biriktirish: kompaniyada mijoz qatori
    (yo'q bo'lsa ochiladi) + customer_company_links. Idempotent.
    `next=customers` — biriktirgach «Mijozlar» ro'yxatiga qaytadi."""
    if not is_superadmin(user):
        return _redirect("/customers", err="Bu bo'lim faqat SUPERADMIN uchun")
    account = await control.get(CustomerAccount, account_id)
    if account is None:
        return _redirect("/customers", err="Hisob topilmadi")
    tenant = await control.get(tenancy.Tenant, tenant_id)
    if tenant is None or tenant.status != "active":
        return _redirect(f"/customer-accounts/{account_id}", err="Kompaniya topilmadi yoki faol emas")
    phone = account.phone
    async with tenancy.tenant_session(tenant_id) as ts:
        digits = phone.lstrip("+")
        customer = (await ts.execute(
            select(Customer).where(
                Customer.phone_number.in_([phone, digits]),
                Customer.deleted_at.is_(None),
            )
        )).scalar_one_or_none()
        if customer is None:
            customer = Customer(
                name=name.strip() or account.name or "Mijoz",
                phone_number=phone,
                company_id=tenant_id,
            )
            ts.add(customer)
            await ts.commit()
            await ts.refresh(customer)
    await mobile_service.ensure_account_and_link(phone, tenant_id, customer.id, customer.name)
    if next == "customers":
        return _redirect("/customers",
                         msg=f"Hisob «{tenant.name}» kompaniyasiga biriktirildi (mijoz #{customer.id})")
    return _redirect(f"/customer-accounts/{account_id}",
                     msg=f"Hisob «{tenant.name}» kompaniyasiga biriktirildi (mijoz #{customer.id})")

@router.post("/customer-accounts/{account_id}/links/{link_id}/detach")
async def customer_account_detach(
    account_id: int,
    link_id: int,
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Global hisobni kompaniyadan uzish: `customer_company_links.status = INACTIVE` (yozuv o'chirilmaydi).

    Mijoz ilovasida shu kompaniya ko'rinmay qoladi; kompaniyadagi mijoz qatori (balans, sotuvlar tarixi)
    o'zgarmaydi — kassa va admin panelda avvalgidek qoladi. Idempotent. Qayta biriktirish — shu sahifadagi
    «Kompaniyaga biriktirish» (o'sha bog'lanish qayta faollashadi) yoki kassada QR/telefon orqali."""
    if not is_superadmin(user):
        return _redirect("/customers", err="Bu bo'lim faqat SUPERADMIN uchun")
    link = await control.get(CustomerCompanyLink, link_id)
    if link is None or link.account_id != account_id:
        return _redirect(f"/customer-accounts/{account_id}", err="Bog'lanish topilmadi")
    tenant = tenancy.cached_tenants().get(link.tenant_id)
    label = (tenant.name if tenant is not None else None) or f"#{link.tenant_id}"
    if link.status == "INACTIVE":
        return _redirect(f"/customer-accounts/{account_id}", msg=f"«{label}» kompaniyasidan allaqachon uzilgan")
    link.status = "INACTIVE"
    await control.commit()
    return _redirect(f"/customer-accounts/{account_id}",
                     msg=f"Hisob «{label}» kompaniyasidan uzildi (mijoz #{link.customer_id} kompaniyada saqlanadi)")

@router.post("/customer-accounts/{account_id}/suppliers/add")
async def customer_account_supplier_add(
    account_id: int,
    tenant_id: int = Form(...),
    name: str = Form(...),
    phone: str = Form(""),
    inn: str = Form(""),
    note: str = Form(""),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/customers", err="Bu bo'lim faqat SUPERADMIN uchun")
    account = await control.get(CustomerAccount, account_id)
    if account is None:
        return _redirect("/customers", err="Hisob topilmadi")
    if account.kind != "CORPORATE":
        return _redirect(f"/customer-accounts/{account_id}",
                         err="Yetkazib beruvchi faqat korporativ hisobga qo'shiladi")
    allowed_tids = set((await control.execute(
        select(CustomerCompanyLink.tenant_id).where(
            CustomerCompanyLink.account_id == account_id, CustomerCompanyLink.status == "ACTIVE"
        )
    )).scalars().all())
    if tenant_id not in allowed_tids:
        return _redirect(f"/customer-accounts/{account_id}",
                         err="Kompaniya bu hisobga bog'lanmagan")
    control.add(CustomerSupplier(
        account_id=account_id, tenant_id=tenant_id,
        name=name.strip(), phone=phone.strip() or None,
        inn=inn.strip() or None, note=note.strip() or None,
    ))
    await control.commit()
    return _redirect(f"/customer-accounts/{account_id}", msg="Yetkazib beruvchi qo'shildi")

@router.post("/customer-accounts/{account_id}/suppliers/{supplier_id}/remove")
async def customer_account_supplier_remove(
    account_id: int,
    supplier_id: int,
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/customers", err="Bu bo'lim faqat SUPERADMIN uchun")
    supplier = await control.get(CustomerSupplier, supplier_id)
    if supplier is None or supplier.account_id != account_id:
        return _redirect(f"/customer-accounts/{account_id}", err="Yetkazib beruvchi topilmadi")
    supplier.status = "REMOVED"
    await control.commit()
    return _redirect(f"/customer-accounts/{account_id}", msg="Yetkazib beruvchi o'chirildi")

__all__ = ['cashback_page', 'cashback_settings', 'cashback_expiry_settings', 'cashback_create', 'cashback_update', 'cashback_toggle', 'cashback_delete', 'customer_accounts_page', 'customer_account_update', 'customer_set_kind', 'customer_account_detail', 'customer_account_attach', 'customer_account_detach', 'customer_account_supplier_add', 'customer_account_supplier_remove']
