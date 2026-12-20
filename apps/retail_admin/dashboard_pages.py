"""Retail admin — Bosh sahifa va diagnostika (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/tenants", response_class=HTMLResponse)
async def tenants_page(
    request: Request,
    user: User = Depends(get_admin_user),
):
    """Alohida «Kompaniya tanlash» sahifasi olib tashlangan: kompaniya yuqoridagi (topbar) tanlovdan yoki
    «Kompaniyalar» sahifasidagi «Kirish» bilan almashtiriladi, yangi kompaniya ham o'sha sahifada yaratiladi.
    Eski havola/xatcho'p buzilmasin — «Kompaniyalar»ga yo'naltiriladi (xabar bilan birga)."""
    if not is_superadmin(user):
        return _redirect("/", err="Kompaniya tanlash faqat SUPERADMIN uchun")
    return _redirect("/companies", msg=request.query_params.get("msg"), err=request.query_params.get("err"))

@router.post("/tenants/{tenant_id}/switch")
async def tenant_switch(
    tenant_id: int,
    next: str = Form(""),
    user: User = Depends(get_admin_user),
):
    """Kompaniyaga o'tish (cookie). `next` — yuqoridagi tanlovdan: shu bo'limda
    qolish; bo'lmasa («Kompaniyalar» sahifasidagi «Kirish») bosh sahifa — avvalgidek."""
    if not is_superadmin(user):
        return _redirect("/", err="Faqat SUPERADMIN")
    t = await tenancy.get_tenant(tenant_id)
    if t is None or t.status != "active":
        return _redirect("/companies", err="Kompaniya topilmadi yoki faol emas")
    target = _safe_next(next) if next else "/"
    response = _redirect(target, msg=f"Kompaniya: {t.name}") if next else RedirectResponse(url="/retail-admin/", status_code=303)
    response.set_cookie(ADMIN_TENANT_COOKIE, str(tenant_id), httponly=True, samesite="lax", max_age=60 * 60 * 24 * 30)
    return response

@router.get("/tenants/{tenant_id}/options.json")
async def tenant_options_json(
    tenant_id: int,
    user: User = Depends(get_admin_user),
):
    """Dialogda boshqa kompaniya tanlanganda uning filial/manager ro'yxati (SUPERADMIN)."""
    if not is_superadmin(user):
        return JSONResponse({"detail": "Faqat SUPERADMIN"}, status_code=403)
    t = await tenancy.get_tenant(tenant_id)
    if t is None or t.status != "active":
        return JSONResponse({"detail": "Kompaniya topilmadi yoki faol emas"}, status_code=404)
    async with tenancy.tenant_session(tenant_id) as ts:
        branches = (await ts.execute(select(Branch.id, Branch.name).order_by(Branch.name))).all()
        managers = (await ts.execute(
            select(User.id, User.username, User.first_name, User.last_name, User.user_type)
            .where(User.user_type.in_([UserType.MANAGER, UserType.SUPERVISOR]))
            .order_by(User.first_name, User.username))).all()
        warehouses = (await ts.execute(
            select(Warehouse.id, Warehouse.name, Warehouse.branch_id, Warehouse.external_id)
            .where(Warehouse.deleted_at.is_(None)).order_by(Warehouse.branch_id, Warehouse.name))).all()
    return JSONResponse({
        "tenant": {"id": t.id, "name": t.name},
        "branches": [{"id": b.id, "name": b.name} for b in branches],
        "warehouses": [{"id": w.id, "name": w.name, "branch_id": w.branch_id, "external_id": w.external_id} for w in warehouses],
        "managers": [{"id": m.id, "label": f"{m.first_name or m.username} {m.last_name or ''} [{m.user_type.value}]".strip()}
                     for m in managers],
    })

@router.post("/tenants/create")
async def tenant_create(
    name: str = Form(...),
    tenant_id: str = Form(""),
    note: str = Form(""),
    user: User = Depends(get_admin_user),
):
    """Yangi kompaniya = yangi baza: markaziy yozuv + CREATE DATABASE +
    migratsiyalar + kompaniya qatori. Forma endi «Kompaniyalar» sahifasida («Yangi kompaniya» — ID va izoh
    bilan, `company_create`); bu manzil avvalgi chaqiruvlar uchun qolgan."""
    if not is_superadmin(user):
        return _redirect("/", err="Faqat SUPERADMIN")
    try:
        from config.database import SCALE_INDEXES
        t = await tenancy.create_tenant(
            name.strip(),
            tenant_id=int(tenant_id) if tenant_id.strip().isdigit() else None,
            note=note.strip() or None,
            scale_indexes=SCALE_INDEXES,
        )
    except Exception as e:  # noqa: BLE001
        return _redirect("/companies", err=f"Yaratib bo'lmadi: {str(e)[:150]}")
    return _redirect("/companies", msg=f"«{t.name}» yaratildi: baza {t.db_name} (id {t.id})")

@router.get("/diagnostics.json")
async def diagnostics_json(
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Bosh sahifadagi diagnostika kartasi: baza, Redis, MinIO, 1C worker, Firebase, pg_dump, MXIK,
    kassa relizi, API jurnali, fon vazifalari, server va resurslar. Har tekshiruv vaqt chegarasi
    bilan yonma-yon; faqat o'qiydi, sir qaytarmaydi."""
    return JSONResponse(await diag.run_all(session, control, tenancy.effective_tenant_id()))

@router.get("/", response_class=HTMLResponse)
async def dashboard(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    # kassir/sotuvchi bosh sahifaga kelsa ham — o'z kassasiga (egasining talabi 2026-12-08: `?panel=1` ham
    # uni panelga qaytarmaydi — kassir faqat o'z kassasi bilan ishlaydi)
    till = till_home_for(user, tenancy.current_tenant_id())
    if till and request.url.path.rstrip("/") in ("/retail-admin", ""):
        return RedirectResponse(url=till, status_code=303)
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    today_end = today + timedelta(days=1)
    week_start = today - timedelta(days=6)
    period_start = today - timedelta(days=13)
    sections = access_of(user)

    async def _count(query):
        return (await session.execute(select(func.count()).select_from(query.subquery()))).scalar() or 0

    def _delta(current, previous):
        """Foizdagi o'zgarish; kechagi/oldingi davr nol bo'lsa — None."""
        try:
            current = Decimal(str(current or 0))
            previous = Decimal(str(previous or 0))
            if previous == 0:
                return None
            return round(float((current - previous) / previous * 100), 1)
        except (InvalidOperation, ValueError, TypeError):
            return None

    products_count = (
        await _count(_scope_by_company(
            select(Product.id).where(Product.deleted_at.is_(None)), Product, user))
        if "products" in sections else 0
    )
    customers_count = (
        await _count(_scope_by_company(
            select(Customer.id).where(Customer.deleted_at.is_(None)), Customer, user))
        if "customers" in sections else 0
    )
    warehouses_count = (
        await _count(_scope_by_company(
            select(Warehouse.id).where(Warehouse.deleted_at.is_(None)), Warehouse, user))
        if "warehouses" in sections else 0
    )

    # ---- Savdo ko'rsatkichlari (14 kunlik trend) ----
    sales_series = []
    today_count = 0
    today_sum = Decimal("0")
    yesterday_count = 0
    yesterday_sum = Decimal("0")
    avg_check = Decimal("0")
    avg_check_prev = Decimal("0")
    rev_delta = count_delta = avg_delta = None
    chart_total = Decimal("0")
    chart_trend = None

    if "sales" in sections:
        day_rows = dict()
        for day, count, value in (await session.execute(
            _scope_sales(
                select(func.date(_SALE_TS), func.count(Sale.id),
                       func.coalesce(func.sum(Sale.total_amount), 0))
                .where(_SALE_TS >= period_start, _SALE_TS < today_end,
                       Sale.status != SaleStatus.CANCELLED),
                user,
            ).group_by(func.date(_SALE_TS))
        )).all():
            day_rows[day] = (int(count or 0), Decimal(value or 0))

        for i in range(14):
            day = (period_start + timedelta(days=i)).date()
            count, value = day_rows.get(day, (0, Decimal("0")))
            sales_series.append({
                "day": day,
                "label": day.strftime("%d.%m"),
                "count": count,
                "value": value,
            })

        today_count, today_sum = sales_series[-1]["count"], sales_series[-1]["value"]
        yesterday_count, yesterday_sum = sales_series[-2]["count"], sales_series[-2]["value"]
        avg_check = ((today_sum / today_count).quantize(Decimal("0.01"))
                     if today_count else Decimal("0"))
        avg_check_prev = ((yesterday_sum / yesterday_count).quantize(Decimal("0.01"))
                          if yesterday_count else Decimal("0"))
        rev_delta = _delta(today_sum, yesterday_sum)
        count_delta = _delta(today_count, yesterday_count)
        avg_delta = _delta(avg_check, avg_check_prev)

        chart_total = sum((c["value"] for c in sales_series), Decimal("0"))
        current_week = sum((c["value"] for c in sales_series[-7:]), Decimal("0"))
        previous_week = sum((c["value"] for c in sales_series[:7]), Decimal("0"))
        chart_trend = _delta(current_week, previous_week)

    # ---- To'lov turlari (7 kun) ----
    payment_mix = []
    payment_total = Decimal("0")
    if "sales" in sections:
        pay_labels = {
            "CASH": "Naqd", "CARD": "Karta", "TRANSFER": "O'tkazma",
            "BONUS": "Bonus", "DEBT": "Nasiya", "OTHER": "Boshqa",
        }
        pay_colors = {
            "CASH": "accent", "CARD": "info", "TRANSFER": "violet",
            "BONUS": "ok", "DEBT": "warn", "OTHER": "muted",
        }
        pay_rows = (await session.execute(
            _scope_sales(
                select(Payment.payment_type, func.coalesce(func.sum(Payment.amount), 0))
                .join(Sale, Sale.id == Payment.sale_id)
                .where(_SALE_TS >= week_start, _SALE_TS < today_end,
                       Sale.status != SaleStatus.CANCELLED),
                user,
            ).group_by(Payment.payment_type)
        )).all()
        payment_total = sum((Decimal(value or 0) for _, value in pay_rows), Decimal("0"))
        for ptype, value in pay_rows:
            value = Decimal(value or 0)
            if value <= 0:
                continue
            key = str(getattr(ptype, "value", ptype))
            payment_mix.append({
                "label": pay_labels.get(key, key),
                "value": value,
                "color": pay_colors.get(key, "muted"),
            })
        if payment_total > 0:
            payment_mix.sort(key=lambda p: p["value"], reverse=True)
            for item in payment_mix:
                item["pct"] = round(float(item["value"] / payment_total * 100), 1)

    # ---- Eng ko'p sotilgan tovarlar (7 kun) ----
    top_products = []
    if "sales" in sections:
        top_rows = (await session.execute(
            _scope_sales(
                select(Product.id, Product.name, Product.unit,
                       func.coalesce(func.sum(SaleItem.amount - SaleItem.discount), 0),
                       func.coalesce(func.sum(SaleItem.quantity), 0))
                .select_from(SaleItem)
                .join(Sale, Sale.id == SaleItem.sale_id)
                .join(Product, Product.id == SaleItem.product_id)
                .where(_SALE_TS >= week_start, _SALE_TS < today_end,
                       Sale.status != SaleStatus.CANCELLED,
                       Product.deleted_at.is_(None)),
                user,
            ).group_by(Product.id, Product.name, Product.unit)
            .order_by(func.sum(SaleItem.amount - SaleItem.discount).desc(),
                      func.sum(SaleItem.quantity).desc(), Product.name)
            .limit(5)
        )).all()
        top_max = max((float(row[3] or 0) for row in top_rows), default=0) or 1
        for product_id, name, unit, revenue, quantity in top_rows:
            revenue = Decimal(revenue or 0)
            top_products.append({
                "id": product_id,
                "name": name,
                "unit": unit or "dona",
                "revenue": revenue,
                "qty": Decimal(quantity or 0),
                "bar": round(float(revenue) / top_max * 100, 1),
            })

    # ---- Bugungi soatlik savdo ----
    hourly = []
    if "sales" in sections:
        hour_expr = cast(extract("hour", _SALE_TS), Integer)
        hour_rows = (await session.execute(
            _scope_sales(
                select(hour_expr, func.count(Sale.id),
                       func.coalesce(func.sum(Sale.total_amount), 0))
                .where(_SALE_TS >= today, _SALE_TS < today_end,
                       Sale.status != SaleStatus.CANCELLED),
                user,
            ).group_by(hour_expr)
        )).all()
        hour_map = {
            int(hour): (int(count or 0), Decimal(value or 0))
            for hour, count, value in hour_rows
        }
        hourly_max = max((float(v[1]) for v in hour_map.values()), default=0) or 1
        for hour in range(24):
            count, value = hour_map.get(hour, (0, Decimal("0")))
            hourly.append({
                "label": f"{hour:02d}",
                "count": count,
                "value": value,
                "pct": round(float(value) / hourly_max * 100, 1),
            })

    # ---- Navbat / jurnallar / oxirgi sotuvlar ----
    queue_counts = {}
    last_logs = []
    last_sales = []
    if "sync" in sections:
        queue_query = select(SyncQueue.status, func.count(SyncQueue.id))
        if _cid(user) is not None:
            queue_query = queue_query.where(
                (SyncQueue.company_id == _cid(user)) | (SyncQueue.company_id.is_(None)))
        queue_counts = dict((await session.execute(queue_query.group_by(SyncQueue.status))).all())
        last_logs = (await session.execute(
            select(SyncLog).order_by(SyncLog.id.desc()).limit(8)
        )).scalars().all()
    if "sales" in sections:
        last_sales = (await session.execute(
            _scope_sales(select(Sale), user).order_by(Sale.id.desc()).limit(8)
        )).scalars().all()

    # ---- Kam qoldiq (10 dan kam) ----
    low_stock = []
    low_stock_count = 0
    if "warehouses" in sections:
        low_query = (
            select(Stock, Product.name, Warehouse.name)
            .join(Product, Product.id == Stock.product_id)
            .join(Warehouse, Warehouse.id == Stock.warehouse_id)
            .where(Stock.quantity < 10, Product.deleted_at.is_(None))
        )
        if _cid(user) is not None:
            low_query = low_query.where(
                (Product.company_id == _cid(user)) | (Product.company_id.is_(None)))
        low_stock_count = await _count(low_query)
        low_stock = (await session.execute(
            low_query.order_by(Stock.quantity).limit(8)
        )).all()

    # ---- Yaroqlilik: muddati o'tgan / 7 kun ichida tugaydiganlar ----
    expired_count = 0
    expiring_count = 0
    expired_products = []
    expiring_products = []
    today_date = date.today()
    if "products" in sections:
        end_sq = (
            select(func.min(ProductExpiry.end_date))
            .where(ProductExpiry.product_id == Product.id)
            .correlate(Product).scalar_subquery()
        )
        exp_base = _scope_by_company(
            select(Product, end_sq.label("end_date")).where(
                Product.deleted_at.is_(None), Product.is_active == True,  # noqa: E712
                end_sq.isnot(None)),
            Product, user,
        )
        expired_q = exp_base.where(end_sq < today_date)
        expiring_q = exp_base.where(end_sq >= today_date,
                                    end_sq <= today_date + timedelta(days=7))
        expired_count = await _count(expired_q)
        expiring_count = await _count(expiring_q)

        def _expiry_list(rows):
            return [{"id": p.id, "name": p.name, "end_date": end} for p, end in rows]

        expired_products = _expiry_list((await session.execute(
            expired_q.order_by(end_sq.desc()).limit(6))).all())
        expiring_products = _expiry_list((await session.execute(
            expiring_q.order_by(end_sq).limit(6))).all())

    dashboard_chart_data = {}
    if "sales" in sections and sales_series:
        dashboard_chart_data = {
            "sales": {
                "labels": [point["label"] for point in sales_series],
                "values": [float(point["value"]) for point in sales_series],
                "counts": [int(point["count"]) for point in sales_series],
            },
            "payments": {
                "labels": [item["label"] for item in payment_mix],
                "values": [float(item["value"]) for item in payment_mix],
                "colors": [item["color"] for item in payment_mix],
                "pcts": [item["pct"] for item in payment_mix],
            },
            "hourly": {
                "labels": [item["label"] for item in hourly],
                "values": [float(item["value"]) for item in hourly],
                "counts": [int(item["count"]) for item in hourly],
            },
        }

    billing_alerts = []
    if is_superadmin(user):
        try:
            async with tenancy.control_session() as cs:
                rows = (await cs.execute(
                    select(TenantBilling).where(
                        TenantBilling.monthly_price.isnot(None),
                        TenantBilling.monthly_price > 0,
                    )
                )).scalars().all()
            tenants = tenancy.cached_tenants()
            for bill in rows:
                st = billing_state(bill.monthly_price, bill.next_due_date, bill.grace_days)
                if (st.get("phase") in ("due", "grace", "overdue", "no_date")
                        or (st.get("phase") == "upcoming" and (st.get("days_left") or 0) <= 3)):
                    t = tenants.get(bill.tenant_id)
                    billing_alerts.append({
                        "tenant_id": bill.tenant_id,
                        "name": t.name if t else f"#{bill.tenant_id}",
                        "state": st,
                        "due_date": bill.next_due_date,
                    })
            billing_alerts.sort(key=lambda x: (x["state"].get("phase") != "overdue", x["name"].lower()))
        except Exception as e:  # noqa: BLE001 — dashboard billing bloki sahifani yiqitmasin
            print(f"[!] dashboard billing alerts: {e}")

    return _render(request, "dashboard.html", user,
                   billing_alerts=billing_alerts,
                   low_stock=low_stock, low_stock_count=low_stock_count,
                   expired_count=expired_count, expiring_count=expiring_count,
                   expired_products=expired_products, expiring_products=expiring_products,
                   today=today_date,
                   products_count=products_count,
                   customers_count=customers_count,
                   warehouses_count=warehouses_count,
                   sales_today_count=today_count,
                   sales_today_sum=today_sum,
                   avg_check=avg_check,
                   rev_delta=rev_delta,
                   count_delta=count_delta,
                   avg_delta=avg_delta,
                   chart_total=chart_total,
                   chart_trend=chart_trend,
                   dashboard_chart_data=dashboard_chart_data,
                   payment_mix=payment_mix,
                   payment_total=payment_total,
                   top_products=top_products,
                   hourly=hourly,
                   queue_counts={k.value if hasattr(k, "value") else k: v for k, v in queue_counts.items()},
                   last_sales=last_sales,
                   last_logs=last_logs)

__all__ = ['tenants_page', 'tenant_switch', 'tenant_options_json', 'tenant_create', 'diagnostics_json', 'dashboard']
