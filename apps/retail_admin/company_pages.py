"""Retail admin — Kompaniyalar (tenantlar), billing va reset (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/companies", response_class=HTMLResponse)
async def companies_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/", err="Kompaniyalar faqat SUPERADMIN uchun")
    qp = request.query_params
    q = qp.get("q", "").strip()
    order_by, sort, direction = _sorting(request, {
        "id": Company.id, "name": Company.name, "created": Company.created_at,
    }, "id", "asc")

    # Har kompaniya O'Z bazasida — markaziy ro'yxat bo'yicha yig'amiz
    from apps.company.models import SecurityKey as _SK
    companies: list[Company] = []
    user_counts: dict = {}
    keys_by_company: dict = {}
    tenant_info: dict = {}
    for t in await tenancy.list_tenants(active_only=False):
        tenant_info[t.id] = t
        if t.status != "active":
            continue
        try:
            async with tenancy.tenant_session(t.id) as ts:
                cquery = select(Company).options(selectinload(Company.branches)).where(Company.id == t.id)
                if q:
                    cquery = cquery.where(Company.name.ilike(f"%{q}%") | Company.base_url.ilike(f"%{q}%"))
                c = (await ts.execute(cquery)).scalar_one_or_none()
                if c is None:
                    continue
                companies.append(c)
                user_counts[c.id] = (await ts.execute(select(func.count(User.id)))).scalar() or 0
                for k in (await ts.execute(select(_SK).where(_SK.company_id == c.id))).scalars().all():
                    keys_by_company.setdefault(k.company_id, []).append(k)
        except Exception as e:  # noqa: BLE001 — bitta baza ochilmasa ro'yxat yiqilmasin
            print(f"[!] companies_page: tenant {t.id}: {e}")
    reverse = direction == "desc"
    key = {"name": lambda c: (c.name or "").lower(), "created": lambda c: c.created_at or 0}.get(sort, lambda c: c.id)
    companies.sort(key=key, reverse=reverse)
    if _export_requested(qp):
        return await _xlsx_response(
            "companies.xlsx", ["ID", "Nomi", "1C manzili", "Filiallar", "Xodimlar"],
            [[c.id, c.name, c.base_url or "", len(c.branches),
              user_counts.get(c.id, 0)] for c in companies],
        )

    billing_by_company = await _load_billing_map([c.id for c in companies])
    billing_states = {
        c.id: billing_state(
            (billing_by_company.get(c.id).monthly_price if billing_by_company.get(c.id) else None),
            (billing_by_company.get(c.id).next_due_date if billing_by_company.get(c.id) else None),
            (billing_by_company.get(c.id).grace_days if billing_by_company.get(c.id) else 3),
        )
        for c in companies
    }
    billing_alerts = [
        (c, billing_by_company.get(c.id), billing_states[c.id])
        for c in companies
        if billing_states[c.id].get("enabled")
        and (
            billing_states[c.id].get("phase") in ("due", "grace", "overdue", "no_date")
            or (billing_states[c.id].get("phase") == "upcoming"
                and (billing_states[c.id].get("days_left") or 0) <= 3)
        )
    ]
    billing_alerts.sort(key=lambda x: (x[2].get("phase") != "overdue",
                                       x[0].name.lower()))
    # Logotiplar: markaziy tenants.logo_updated_at dan (rasm tortilmaydi)
    logo_urls = {tid: company_logo.logo_url_for_tenant(t) for tid, t in tenant_info.items()}
    return _render(request, "companies.html", user,
                   companies=companies, user_counts=user_counts,
                   keys_by_company=keys_by_company, tenant_info=tenant_info, logo_urls=logo_urls,
                   # faol bo'lmagan bazalar (o'chirilgan va h.k.) — ro'yxat ostida ma'lumot uchun
                   inactive_tenants=sorted((t for t in tenant_info.values() if t.status != "active"), key=lambda t: t.id),
                   current_tenant=tenancy.current_tenant_id(),
                   billing_by_company=billing_by_company,
                   billing_states=billing_states, billing_alerts=billing_alerts,
                   currency_states={c.id: _currency_state(c) for c in companies},
                   q=q, sort=sort, dir=direction, qs=_qs(request))

@router.post("/companies/create")
async def company_create(
    name: str = Form(...),
    inn: str = Form(""),
    base_url: str = Form(""),
    asl_belgi_token: str = Form(""),
    onec_id: str = Form(""),
    onec_login: str = Form(""),
    onec_password: str = Form(""),
    onec_enabled: str = Form(""),
    # Formada 1C tugmasi bor-yo'qligi: belgilanmagan checkbox hech narsa yubormaydi — «yo'q» va «o'chiq»ni ajratadi
    onec_present: str = Form(""),
    onec_mode: str = Form(""),   # dialogdagi uch rejim: onec | hybrid | local (bo'sh — eski tugma bo'yicha)
    currency_sale: str = Form(""),   # «Valyutada savdo» — kompaniya tanlovi (yangi filial shu holatda tug'iladi)
    monthly_price: str = Form(""),
    next_due_date: str = Form(""),
    business_type: str = Form("RETAIL"),
    tenant_id: str = Form(""),   # ixtiyoriy: kompaniya (baza) ID sini qo'lda berish — bo'sh bo'lsa navbatdagisi
    note: str = Form(""),        # ixtiyoriy izoh (markaziy ro'yxatda)
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/", err="Faqat SUPERADMIN")
    business_type = normalize_business_type(business_type)
    wanted_id = tenant_id.strip() if isinstance(tenant_id, str) else ""
    note_text = note.strip() if isinstance(note, str) else ""
    if wanted_id and not (wanted_id.isdigit() and int(wanted_id) > 0):
        return _redirect("/companies", err="ID faqat musbat butun son bo'lishi kerak (yoki bo'sh qoldiring)")
    # Yangi kompaniya = yangi tenant bazasi; INN/1C manzili o'sha bazadagi
    # kompaniya qatoriga yoziladi
    try:
        from config.database import SCALE_INDEXES
        t = await tenancy.create_tenant(name.strip(), tenant_id=int(wanted_id) if wanted_id else None,
                                        note=note_text or None, scale_indexes=SCALE_INDEXES,
                                        business_type=business_type)
        async with tenancy.tenant_session(t.id) as ts:
            company = (await ts.execute(select(Company).where(Company.id == t.id))).scalar_one_or_none()
            if company is not None:
                company.inn = inn.strip() or None
                company.base_url = base_url.strip()
                company.asl_belgi_token = asl_belgi_token.strip()
                company.onec_id = onec_id.strip()
                company.onec_login = onec_login.strip()
                company.onec_password = onec_password.strip()
                # 1C ayirboshlash: formada tugma bo'lsa — aynan u (belgilanmagan = o'chiq); tugmasiz so'rovda —
                # FITNES uchun O'CHIQ (ular 1C ga ulanmagan), qolganlarida YOQILGAN (eski xatti-harakat)
                company.onec_enabled, company.onec_hybrid = _onec_mode(
                    onec_mode, onec_enabled, onec_present, default=business_type != "FITNESS")
                company.business_type = business_type
                # Filiallar hali yo'q — faqat tanlov saqlanadi; filial qo'shilganda shu holatda ochiladi
                company.currency_sale_enabled = _form_flag(currency_sale)
                await ts.commit()
        await _mirror_business_type(t.id, business_type)
        # `company` blokdan tashqarida bo'lmasligi mumkin — bayroqni bazadan o'qiymiz
        async with tenancy.tenant_session(t.id) as ts2:
            saved = (await ts2.execute(select(Company.onec_enabled).where(Company.id == t.id))).scalar_one_or_none()
        await _mirror_onec_enabled(t.id, True if saved is None else bool(saved))
    except Exception as e:  # noqa: BLE001
        return _redirect("/companies", err=f"Xato: {str(e)[:150]}")
    try:
        await _save_company_billing(t.id, monthly_price, next_due_date, user.username)
    except Exception as e:  # noqa: BLE001 — kompaniya yaratildi; billingni keyin tahrirlash mumkin
        print(f"[!] company billing create {t.id}: {e}")
    return _redirect("/companies", msg=f"Kompaniya qo'shildi: «{t.name}» → baza {t.db_name}")

@router.post("/companies/{company_id}/update")
async def company_update(
    company_id: int,
    name: str = Form(...),
    inn: str = Form(""),
    base_url: str = Form(""),
    asl_belgi_token: str = Form(""),
    onec_id: str = Form(""),
    onec_login: str = Form(""),
    onec_password: str = Form(""),
    onec_enabled: str = Form(""),
    onec_present: str = Form(""),
    onec_mode: str = Form(""),
    currency_sale: str = Form(""),
    # Formada «Valyutada savdo» tugmasi bor-yo'qligi: tugmasiz forma (eski sahifa, MX Agent) holatni O'ZGARTIRMAYDI
    currency_present: str = Form(""),
    monthly_price: str = Form(""),
    next_due_date: str = Form(""),
    business_type: str = Form("RETAIL"),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/", err="Faqat SUPERADMIN")
    t = await tenancy.get_tenant(company_id)
    if t is None:
        return _redirect("/companies", err="Kompaniya topilmadi")
    currency_note, currency_ok = "", True
    async with tenancy.tenant_session(company_id) as ts:
        company = (await ts.execute(select(Company).where(Company.id == company_id))).scalar_one_or_none()
        if not company:
            return _redirect("/companies", err="Kompaniya topilmadi")
        company.name = name.strip()
        company.inn = inn.strip() or None
        company.base_url = base_url.strip()
        company.asl_belgi_token = asl_belgi_token.strip()
        company.onec_id = onec_id.strip()
        company.onec_login = onec_login.strip()
        if onec_password.strip():   # bo'sh — mavjud parol saqlanadi
            company.onec_password = onec_password.strip()
        # 1C tugmasi formada bo'lmasa (eski / to'liq bo'lmagan forma, MX Agent) — holat O'ZGARMAYDI: aks holda
        # 1C jimgina o'chib, sotuvlar 1C ga ketmay qolardi
        from apps.warehouse import lots as lot_svc
        was_onec = True if company.onec_enabled is None else bool(company.onec_enabled)
        had_lots = lot_svc.wanted(was_onec, company.onec_hybrid)
        want_onec, company.onec_hybrid = _onec_mode(onec_mode, onec_enabled, onec_present,
                                                    default=was_onec, hybrid=bool(company.onec_hybrid))
        company.onec_enabled = want_onec
        company.business_type = normalize_business_type(business_type)
        reconciled = None
        lot_svc.forget_enabled(ts)
        if lot_svc.wanted(want_onec, company.onec_hybrid) and not had_lots:
            # Partiya hisobi shu paytdan boshlanadi (1C o'chirildi yoki gibrid yoqildi): partiyalar JORIY qoldiqqa
            # tenglanadi — «1C boshqaradi» paytida partiyalar yuritilmagan (eski / migratsiya qoldig'i bilan qolgan)
            lots_why = "Gibrid rejim yoqildi" if want_onec else "1C o'chirildi"
            reconciled = await lot_svc.reconcile(ts, note=f"{lots_why} — partiyalar joriy qoldiqqa tenglandi")
        # Valyutada savdo: FAQAT tugma holati o'zgarganda (dialog ochilganidagi holatdan) hamma filialga qo'llanadi —
        # boshqa maydonni tahrirlash filiallarga tegmaydi (qo'lda o'zgartirilgan filial o'z holatida qoladi)
        if _form_flag(currency_present):
            from apps.currency import service as currency_service
            want_currency = _form_flag(currency_sale)
            if want_currency != await _company_currency_on(ts, company):
                currency_ok, currency_note = await currency_service.switch_company(ts, company_id, want_currency)
        await ts.commit()
    # Markaziy ro'yxatdagi nom va faoliyat turi ham
    async with tenancy.control_session() as cs:
        row = (await cs.execute(select(tenancy.Tenant).where(tenancy.Tenant.id == company_id))).scalar_one_or_none()
        if row is not None and (row.name != name.strip()
                                or getattr(row, "business_type", None) != normalize_business_type(business_type)
                                or bool(getattr(row, "onec_enabled", True)) != want_onec):
            row.name = name.strip()
            row.business_type = normalize_business_type(business_type)
            row.onec_enabled = want_onec
            await cs.commit()
            await tenancy.refresh_tenants(force=True)
    enabled = await _save_company_billing(company_id, monthly_price, next_due_date, user.username)
    if not enabled:
        await _unblock_billing_block(company_id, user.username)
    else:
        async with tenancy.control_session() as cs:
            bill = (await cs.execute(
                select(TenantBilling).where(TenantBilling.tenant_id == company_id)
            )).scalar_one_or_none()
        if bill is not None and not billing_state(
                bill.monthly_price, bill.next_due_date, bill.grace_days)["should_block"]:
            await _unblock_billing_block(company_id, user.username)
    saved = "Saqlandi"
    if reconciled and (reconciled["added"] or reconciled["removed"]):
        saved = (f"Saqlandi. {lots_why} — partiyalar joriy qoldiqqa tenglandi "
                 f"({reconciled['added'] + reconciled['removed']} ta tovar × ombor)")
    if not currency_ok:      # qolgan maydonlar saqlandi — valyuta yoqilmagani alohida aytiladi
        return _redirect("/companies", err=f"{saved}, lekin valyutada savdo yoqilmadi. {currency_note}")
    return _redirect("/companies", msg=f"{saved}. {currency_note}" if currency_note else saved)

@router.post("/companies/{company_id}/logo")
async def company_logo_upload(
    company_id: int,
    file: UploadFile = File(...),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Kompaniya logotipi (PNG/JPEG/WEBP/GIF, 2 MB gacha) — mijoz ilovasi, veb-kabinet va admin panel uchun."""
    if not is_superadmin(user):
        return _redirect("/", err="Faqat SUPERADMIN")
    t = await tenancy.get_tenant(company_id)
    if t is None:
        return _redirect("/companies", err="Kompaniya topilmadi")
    data = await file.read(company_logo.LOGO_MAX_BYTES + 1)
    try:
        await company_logo.save_logo(control, company_id, data, file_name=file.filename or "", uploaded_by=user.username)
    except HTTPException as e:
        return _redirect("/companies", err=f"Logotip: {e.detail}")
    return _redirect("/companies", msg=f"«{t.name}» logotipi yangilandi")

@router.post("/companies/{company_id}/logo/delete")
async def company_logo_delete(
    company_id: int,
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/", err="Faqat SUPERADMIN")
    t = await tenancy.get_tenant(company_id)
    if t is None:
        return _redirect("/companies", err="Kompaniya topilmadi")
    if not await company_logo.delete_logo(control, company_id):
        return _redirect("/companies", err="Logotip yo'q edi")
    return _redirect("/companies", msg=f"«{t.name}» logotipi olib tashlandi")

@router.post("/companies/{company_id}/block")
async def company_block(
    company_id: int,
    user: User = Depends(get_admin_user),
):
    """Kompaniyani bloklash: barcha tenant foydalanuvchilari va API mijozlari
    (kassa, MXManager) uchun kirish yopiladi. Ma'lumotlar o'chmaydi."""
    if not is_superadmin(user):
        return _redirect("/companies", err="Kompaniyani bloklash faqat SUPERADMIN uchun")
    t = await tenancy.get_tenant(company_id)
    if t is None:
        return _redirect("/companies", err="Kompaniya topilmadi")
    async with tenancy.tenant_session(company_id) as ts:
        company = (await ts.execute(select(Company).where(Company.id == company_id))).scalar_one_or_none()
        if company is None:
            return _redirect("/companies", err="Kompaniya topilmadi")
        company.is_blocked = True
        company.block_source = "manual"
        company.blocked_at = datetime.now()
        company.blocked_by = user.username[:255]
        await ts.commit()
        await invalidate_tenant_sessions(ts, company_id)
    return _redirect("/companies", msg=f"Kompaniya bloklandi: {t.name}")

@router.post("/companies/{company_id}/unblock")
async def company_unblock(
    company_id: int,
    user: User = Depends(get_admin_user),
):
    """Kompaniya blokini ochish."""
    if not is_superadmin(user):
        return _redirect("/companies", err="Kompaniya blokini ochish faqat SUPERADMIN uchun")
    t = await tenancy.get_tenant(company_id)
    if t is None:
        return _redirect("/companies", err="Kompaniya topilmadi")
    async with tenancy.tenant_session(company_id) as ts:
        company = (await ts.execute(select(Company).where(Company.id == company_id))).scalar_one_or_none()
        if company is None:
            return _redirect("/companies", err="Kompaniya topilmadi")
        company.is_blocked = False
        company.block_source = None
        company.blocked_at = None
        company.blocked_by = None
        await ts.commit()
        await invalidate_tenant_sessions(ts, company_id)
    return _redirect("/companies", msg=f"Kompaniya bloki ochildi: {t.name}")

@router.get("/companies/{company_id}/billing", response_class=HTMLResponse)
async def company_billing_page(
    company_id: int,
    request: Request,
    user: User = Depends(get_admin_user),
):
    """Kompaniya billing tarixi va to‘lovlari — faqat SUPERADMIN."""
    if not is_superadmin(user):
        return _redirect("/companies", err="To‘lovlar faqat SUPERADMIN uchun")
    t = await tenancy.get_tenant(company_id)
    if t is None:
        return _redirect("/companies", err="Kompaniya topilmadi")
    async with tenancy.tenant_session(company_id) as ts:
        company = (await ts.execute(
            select(Company).where(Company.id == company_id)
        )).scalar_one_or_none()
    if company is None:
        return _redirect("/companies", err="Kompaniya topilmadi")
    async with tenancy.control_session() as cs:
        billing = (await cs.execute(
            select(TenantBilling).where(TenantBilling.tenant_id == company_id)
        )).scalar_one_or_none()
        payments = (await cs.execute(
            select(TenantPayment).where(TenantPayment.tenant_id == company_id)
            .order_by(TenantPayment.paid_at.desc(), TenantPayment.id.desc()).limit(100)
        )).scalars().all()
        audits = (await cs.execute(
            select(TenantBillingAudit).where(TenantBillingAudit.tenant_id == company_id)
            .order_by(TenantBillingAudit.id.desc()).limit(120)
        )).scalars().all()
    state = billing_state(
        billing.monthly_price if billing else None,
        billing.next_due_date if billing else None,
        billing.grace_days if billing else 3,
    )
    return _render(request, "company_billing.html", user,
                   company=company, tenant=t, billing=billing, state=state,
                   payments=payments, audits=audits, today=date.today(),
                   qs=_qs(request))

@router.post("/companies/{company_id}/billing/update")
async def company_billing_update(
    company_id: int,
    monthly_price: str = Form(""),
    next_due_date: str = Form(""),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/companies", err="To‘lovlar faqat SUPERADMIN uchun")
    enabled = await _save_company_billing(company_id, monthly_price, next_due_date, user.username)
    async with tenancy.control_session() as cs:
        billing = (await cs.execute(
            select(TenantBilling).where(TenantBilling.tenant_id == company_id)
        )).scalar_one_or_none()
    if not enabled or (billing and not billing_state(
            billing.monthly_price, billing.next_due_date, billing.grace_days
    )["should_block"]):
        await _unblock_billing_block(company_id, user.username)
    return _redirect(f"/companies/{company_id}/billing",
                     msg="To‘lov sozlamalari saqlandi" if enabled else "Billing o‘chirildi")

@router.post("/companies/{company_id}/billing/pay")
async def company_billing_pay(
    company_id: int,
    amount: str = Form(""),
    paid_at: str = Form(""),
    note: str = Form(""),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/companies", err="To‘lovlar faqat SUPERADMIN uchun")
    paid_date = _parse_date(paid_at) or date.today()
    async with tenancy.control_session() as cs:
        billing = (await cs.execute(
            select(TenantBilling).where(TenantBilling.tenant_id == company_id)
        )).scalar_one_or_none()
        if billing is None or billing.monthly_price is None or billing.monthly_price <= 0:
            return _redirect(f"/companies/{company_id}/billing",
                             err="Avval oylik to‘lov narxini kiriting")
        value = parse_money(amount) or billing.monthly_price
        due_before = billing.next_due_date
        due_after = next_due_after_payment(due_before, paid_date)
        payment = TenantPayment(
            tenant_id=company_id, amount=value,
            paid_at=datetime.combine(paid_date, time.min),
            period_from=due_before or paid_date, period_to=due_after,
            note=note.strip() or None, recorded_by=user.username[:255],
        )
        cs.add(payment)
        await cs.flush()
        billing.next_due_date = due_after
        billing.last_paid_at = datetime.combine(paid_date, time.min)
        cs.add(TenantBillingAudit(
            tenant_id=company_id, payment_id=payment.id, action="payment_created",
            actor=user.username, details={
                "amount": str(value), "paid_at": str(paid_date),
                "due_before": str(due_before) if due_before else None,
                "due_after": str(due_after), "note": note.strip() or None,
            },
        ))
        await cs.commit()
    await _unblock_billing_block(company_id, user.username)
    return _redirect(f"/companies/{company_id}/billing",
                     msg=f"To‘lov qabul qilindi. Keyingi to‘lov: {due_after:%d.%m.%Y}")

@router.post("/companies/{company_id}/billing/payments/{payment_id}/update")
async def company_billing_payment_update(
    company_id: int,
    payment_id: int,
    amount: str = Form(""),
    paid_at: str = Form(""),
    note: str = Form(""),
    user: User = Depends(get_admin_user),
):
    """To‘lov yozuvini tuzatish; barcha o‘zgarishlar auditda qoladi.
    Joriy due date billing sozlamalarida alohida boshqariladi."""
    if not is_superadmin(user):
        return _redirect("/companies", err="To‘lovlar faqat SUPERADMIN uchun")
    paid_date = _parse_date(paid_at)
    async with tenancy.control_session() as cs:
        payment = (await cs.execute(
            select(TenantPayment).where(
                TenantPayment.id == payment_id, TenantPayment.tenant_id == company_id
            )
        )).scalar_one_or_none()
        if payment is None:
            return _redirect(f"/companies/{company_id}/billing", err="To‘lov topilmadi")
        before = {
            "amount": str(payment.amount),
            "paid_at": payment.paid_at.isoformat() if payment.paid_at else None,
            "note": payment.note,
        }
        value = parse_money(amount)
        if value is not None:
            payment.amount = value
        if paid_date is not None:
            payment.paid_at = datetime.combine(paid_date, time.min)
        payment.note = note.strip() or None
        after = {
            "amount": str(payment.amount),
            "paid_at": payment.paid_at.isoformat() if payment.paid_at else None,
            "note": payment.note,
        }
        if before != after:
            cs.add(TenantBillingAudit(
                tenant_id=company_id, payment_id=payment.id,
                action="payment_updated", actor=user.username,
                details={"before": before, "after": after},
            ))
        await cs.commit()
    return _redirect(f"/companies/{company_id}/billing", msg="To‘lov yozuvi yangilandi")

@router.get("/companies/{company_id}/reset", response_class=HTMLResponse)
async def company_reset_page(
    company_id: int,
    request: Request,
    user: User = Depends(get_admin_user),
):
    """Kompaniya ma'lumotlarini tozalash — avval nima o'chishini ko'rsatadi, doira tanlatadi, tasdiq so'raydi."""
    if not is_superadmin(user):
        return _redirect("/companies", err="Kompaniyani tozalash faqat SUPERADMIN uchun")
    t = await tenancy.get_tenant(company_id)
    if t is None or t.status != "active":
        return _redirect("/companies", err="Kompaniya topilmadi yoki faol emas")
    async with tenancy.tenant_session(company_id) as ts:
        company = (await ts.execute(select(Company).where(Company.id == company_id))).scalar_one_or_none()
        if company is None:
            return _redirect("/companies", err="Kompaniya topilmadi")
        preview = await company_reset.preview_company_reset(ts)
    all_tables = company_reset.full_tables()
    return _render(request, "company_reset.html", user,
                   company=company, db_name=t.db_name, preview=preview,
                   labels={x: company_reset.label_of(x) for x in all_tables},
                   sales_tables=company_reset.SALES_TABLES, product_tables=company_reset.scope_tables({"products"}),
                   user_tables=company_reset.USER_TABLES, full_tables=company_reset.extra_full_tables(),
                   backup_ok=company_reset.backup_available())

@router.post("/companies/{company_id}/reset")
async def company_reset_apply(
    company_id: int,
    scope: list[str] = Form([]),
    confirm_name: str = Form(""),
    user: User = Depends(get_admin_user),
):
    """Tozalashning o'zi. Faqat SUPERADMIN, kompaniya nomi qo'lda yozilib tasdiqlanganda.
    pg_dump bo'lsa avval to'liq nusxa; keyin bitta tranzaksiya; natija sync_logs ga yoziladi."""
    if not is_superadmin(user):
        return _redirect("/companies", err="Kompaniyani tozalash faqat SUPERADMIN uchun")
    scopes = company_reset.normalize_scopes(scope)
    if not scopes:
        return _redirect(f"/companies/{company_id}/reset", err="Tozalash doirasi tanlanmagan")
    t = await tenancy.get_tenant(company_id)
    if t is None or t.status != "active":
        return _redirect("/companies", err="Kompaniya topilmadi yoki faol emas")
    async with tenancy.tenant_session(company_id) as ts:
        company = (await ts.execute(select(Company).where(Company.id == company_id))).scalar_one_or_none()
        if company is None:
            return _redirect("/companies", err="Kompaniya topilmadi")
        if confirm_name.strip() != (company.name or "").strip():
            return _redirect(f"/companies/{company_id}/reset",
                             err="Tasdiqlash uchun kompaniya nomi aynan yozilishi kerak")
        try:
            backup = await company_reset.dump_tenant_database(t)
        except Exception as e:  # noqa: BLE001 — nusxa olinmasa tozalash BOSHLANMAYDI
            return _redirect(f"/companies/{company_id}/reset", err=f"Zaxira nusxa olinmadi, tozalash bekor: {str(e)[:150]}")
        labels = ", ".join(company_reset.SCOPE_LABELS[x] for x in company_reset.SCOPES if x in scopes)
        try:
            before = await company_reset.reset_company(ts, scopes, actor=user.username)
            restored = before.stock_restore_rows if ("sales" in scopes and "products" not in scopes) else 0
            ts.add(SyncLog(
                entity_type="COMPANY_RESET",
                entity_id=str(company_id),
                direction=SyncDirection.FROM_1C,
                status="DONE",
                message=(
                    f"{user.username} kompaniyani tozaladi [{labels}]: "
                    f"sotuv={before.counts.get('sales', 0)}, tovar={before.counts.get('products', 0)}, "
                    f"foydalanuvchi={before.counts.get('users', 0)}, mijoz={before.counts.get('customers', 0)}, "
                    f"1C navbati={before.pending_sync}"
                    + (f"; qoldiq tiklandi: {restored} pozitsiya" if restored else "")
                    + (f"; nusxa: {os.path.basename(backup)}" if backup else "; nusxa olinmadi (pg_dump yo'q)")
                ),
                company_id=company_id,
            ))
            await ts.commit()
        except Exception as e:  # noqa: BLE001 — hech narsa yarim holda qolmasin
            await ts.rollback()
            return _redirect(f"/companies/{company_id}/reset", err=f"Tozalash bekor qilindi: {str(e)[:150]}")
    await company_reset.after_reset_cleanup(company_id, scopes)
    if "products" in scopes:
        # Bulk TRUNCATE is invisible to the ORM's catalog emitter. Tell every
        # online till explicitly that its product snapshot is invalid, so it
        # reconciles with a full sync instead of keeping stale rows forever.
        await publish_realtime(company_id, {
            "type": "catalog_reset",
            "reason": "company_reset",
            "products": before.counts.get("products", 0),
        })
    return _redirect(
        "/companies",
        msg=(f"«{company.name}» tozalandi [{labels}]: {before.counts.get('sales', 0)} sotuv, "
             f"{before.counts.get('products', 0)} tovar, {before.counts.get('users', 0)} foydalanuvchi"
             + (f"; qoldiq tiklandi: {restored} pozitsiya" if restored else "")
             + (f"; nusxa: {os.path.basename(backup)}" if backup else "")
             + ". Kassalarda «yangilash» bosilsin."),
    )

@router.get("/reset-audits", response_class=HTMLResponse)
async def reset_audits_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Tozalash tarixi — qaysi resetda qaysi sotuvlar o'chgani.

    `reset_audits` jadvali resetlardan keyin ham qoladi; qidiruv external_id
    bo'yicha (JSONB containment yoki qismiy matn) ishlaydi. Faqat SUPERADMIN."""
    if not is_superadmin(user):
        return _redirect("/companies", err="Tozalash tarixi faqat SUPERADMIN uchun")
    q = (request.query_params.get("q") or "").strip()
    query = select(ResetAudit).order_by(ResetAudit.id.desc())
    if q:
        query = query.where(or_(
            ResetAudit.actor.ilike(f"%{q}%"),
            ResetAudit.branch_name.ilike(f"%{q}%"),
            ResetAudit.sales.contains([{"external_id": q}]),
            cast(ResetAudit.sales, String).ilike(f"%{q}%"),
        ))
    audits = (await session.execute(query.limit(200))).scalars().all()
    return _render(request, "reset_audits.html", user, audits=audits, q=q)

@router.get("/reset-audits/{audit_id}.json")
async def reset_audit_json(
    audit_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Auditning to'liq nusxasi (JSON) — o'chirilgan barcha sotuvlar ro'yxati bilan."""
    if not is_superadmin(user):
        return JSONResponse({"detail": "Faqat SUPERADMIN"}, status_code=403)
    row = (await session.execute(
        select(ResetAudit).where(ResetAudit.id == audit_id))).scalar_one_or_none()
    if row is None:
        return JSONResponse({"detail": "Topilmadi"}, status_code=404)
    return JSONResponse({
        "id": row.id,
        "created_at": row.created_at.isoformat(sep=" ") if row.created_at else None,
        "kind": row.kind,
        "scope": row.scope,
        "branch_id": row.branch_id,
        "branch_name": row.branch_name,
        "actor": row.actor,
        "counts": row.counts or {},
        "sales": row.sales or [],
    })

__all__ = ['companies_page', 'company_create', 'company_update', 'company_logo_upload', 'company_logo_delete', 'company_block', 'company_unblock', 'company_billing_page', 'company_billing_update', 'company_billing_pay', 'company_billing_payment_update', 'company_reset_page', 'company_reset_apply', 'reset_audits_page', 'reset_audit_json']
