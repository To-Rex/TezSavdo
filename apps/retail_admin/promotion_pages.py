"""Retail admin — Aksiyalar (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/promotions", response_class=HTMLResponse)
async def promotions_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    page = _page(request)
    partial, span = _list_part(request)   # cheksiz ro'yxat: keyingi qism so'rovi (products/customers naqshi)
    limit = PER_PAGE * span
    qp = request.query_params
    q = qp.get("q", "").strip()
    branch_id = qp.get("branch_id", "")
    active_filter = qp.get("active", "")
    type_filter = qp.get("type", "")

    kind_filter = qp.get("kind", "")
    query = _scope_by_company(
        select(Promotion).options(selectinload(Promotion.products), selectinload(Promotion.categories),
                                  selectinload(Promotion.tiers))
        .where(Promotion.deleted_at.is_(None)),
        Promotion, user,
    )
    if q:
        query = query.where(Promotion.name.ilike(f"%{q}%") | Promotion.external_id.ilike(f"%{q}%"))
    if kind_filter in promo_rules.KINDS:
        query = query.where(Promotion.kind == kind_filter)
    if branch_id == "none":
        query = query.where(Promotion.branch_id.is_(None))
    elif branch_id.isdigit():
        query = query.where(Promotion.branch_id == int(branch_id))
    if active_filter in ("1", "0"):
        query = query.where(Promotion.is_active.is_(active_filter == "1"))
    if type_filter in [d.value for d in DiscountType]:
        query = query.where(Promotion.discount_type == DiscountType(type_filter))
    # Holat filtri (yuqoridagi satr — SERVERDA, sahifalashda to'g'ri ishlashi uchun). Tartib templatedagi
    # `pstate` bilan bir xil: to'xtatilgan → tugagan → rejada → ishlayapti.
    state_filter = qp.get("state", "")
    _now = datetime.now()
    if state_filter == "paused":
        query = query.where(Promotion.is_active.is_(False))
    elif state_filter == "ended":
        query = query.where(Promotion.is_active.is_(True), Promotion.end_date.is_not(None),
                            Promotion.end_date < _now)
    elif state_filter == "upcoming":
        query = query.where(Promotion.is_active.is_(True),
                            or_(Promotion.end_date.is_(None), Promotion.end_date >= _now),
                            Promotion.start_date.is_not(None), Promotion.start_date > _now)
    elif state_filter == "running":
        query = query.where(Promotion.is_active.is_(True),
                            or_(Promotion.end_date.is_(None), Promotion.end_date >= _now),
                            or_(Promotion.start_date.is_(None), Promotion.start_date <= _now))

    # ---- Qo'shimcha filtrlар (egasining talabi 2026-12-08) — hammasi mavjud ustunlardan, yangi jadval yo'q
    # Foydalanish: `usage=used|none` — sotuv qatorlarida `promotion_id` bor/yo'q (bekor qilingan sotuv va
    # o'chirilgan sotuv hisobga olinmaydi — eksport statistikasi bilan BIR XIL qoida).
    usage_filter = qp.get("usage", "")
    if usage_filter in ("used", "none"):
        used_ids = (select(SaleItem.promotion_id).join(Sale, Sale.id == SaleItem.sale_id)
                    .where(SaleItem.promotion_id.is_not(None), Sale.deleted_at.is_(None),
                           Sale.status != SaleStatus.CANCELLED))
        query = query.where(Promotion.id.in_(used_ids) if usage_filter == "used"
                            else Promotion.id.not_in(used_ids))
    # Necha kun qoldi: `expires=N` (faol va tugash sanasi bor, N kun ichida) / `expires=never` (muddatsiz)
    expires_filter = qp.get("expires", "")
    if expires_filter == "never":
        query = query.where(Promotion.is_active.is_(True), Promotion.end_date.is_(None))
    elif expires_filter.isdigit() and 1 <= int(expires_filter) <= 365:
        days = int(expires_filter)
        query = query.where(Promotion.is_active.is_(True), Promotion.end_date.is_not(None),
                            Promotion.end_date >= _now, Promotion.end_date < _now + timedelta(days=days))
    # Boshlanish: `starts=today|week` — BUGUN (butun kun) yoki shu hafta ichida boshlanadi.
    # Avval sanalar `datetime` bilan saqlanadi, lekin kunning o'zi muhim — kun boshidan hisoblanadi.
    starts_filter = qp.get("starts", "")
    if starts_filter in ("today", "week"):
        day_start = _now.replace(hour=0, minute=0, second=0, microsecond=0)
        span = 1 if starts_filter == "today" else 7
        query = query.where(Promotion.start_date.is_not(None),
                            Promotion.start_date >= day_start,
                            Promotion.start_date < day_start + timedelta(days=span))
    # Hafta kuni: `day=1..7` — `days_of_week` ro'yxatida shu kun bor (yoki bo'sh = har kuni emas, aniq kun)
    day_filter = qp.get("day", "")
    if day_filter.isdigit() and 1 <= int(day_filter) <= 7:
        query = query.where(Promotion.days_of_week.contains(str(int(day_filter))))
    # Chegirma qiymati oralig'i (foiz yoki summa — aksiya birligida)
    min_value, max_value = qp.get("min_value", "").strip(), qp.get("max_value", "").strip()
    try:
        if min_value:
            query = query.where(Promotion.value >= _dec(min_value))
        if max_value:
            query = query.where(Promotion.value <= _dec(max_value))
    except (InvalidOperation, ValueError):
        pass
    # Bayroqlar: `flags=` vergul bilan — priority (ustuvor), customer_only, stackable, gift (sovg'ali)
    flags = {f.strip() for f in qp.get("flags", "").split(",") if f.strip()}
    if "priority" in flags:
        query = query.where(Promotion.priority > 0)
    if "customer_only" in flags:
        query = query.where(Promotion.customer_only.is_(True))
    if "stackable" in flags:
        query = query.where(Promotion.stackable.is_(True))
    if "gift" in flags:
        query = query.where(Promotion.gift_product_id.is_not(None))

    order, sort, direction = _sorting(request, {
        "id": Promotion.id, "name": Promotion.name, "value": Promotion.value,
        "start": Promotion.start_date, "end": Promotion.end_date,
        "active": Promotion.is_active,
    }, "id")

    # Sahifa (25 × span) + bittasi «keyingi bormi» ni bilish uchun.
    rows = (await session.execute(
        query.order_by(order).offset((page - 1) * limit).limit(limit + 1)
    )).scalars().all()
    has_next = len(rows) > limit
    promotions = rows[:limit]
    branches = await _branches_for(session, user)
    branch_names = dict((await session.execute(select(Branch.id, Branch.name))).all())

    if _export_requested(qp):
        # Excel: filtrlarga mos HAMMA aksiya (sahifadan qat'i nazar) — sozlamasi, tovarlari, statistikasi
        all_promotions = (await session.execute(query.order_by(order))).scalars().all()
        data = await _promotions_export_data(session, user, all_promotions, branch_names, filters={
            "qidiruv": q, "turi": promo_rules.KIND_LABELS.get(kind_filter, ""),
            "filial": "umumiy" if branch_id == "none" else (branch_names.get(int(branch_id), "") if branch_id.isdigit() else ""),
            "holat": {"1": "aktiv", "0": "noaktiv"}.get(active_filter, ""), "chegirma turi": type_filter,
        })
        content = await run_in_threadpool(promotion_export.build_workbook, data)
        return Response(
            content=content, media_type=promotion_export.XLSX_MEDIA_TYPE,
            headers={"Content-Disposition": f'attachment; filename="{promotion_export.export_filename()}"'},
        )
    promo_products = (await session.execute(
        _scope_by_company(select(Product).where(Product.deleted_at.is_(None)), Product, user)
        .order_by(Product.name).limit(500)
    )).scalars().all()
    promo_categories = (await session.execute(
        _scope_by_company(select(Category).where(Category.deleted_at.is_(None)), Category, user)
        .order_by(Category.name).limit(500)
    )).scalars().all()
    product_names = {p.id: p.name for p in promo_products}
    # Ro'yxatga (birinchi 500 ta) kirmagan, lekin aksiyalarda bor tovarlar — tahrirlash oynasi
    # ularni nomi bilan ko'rsatsin va saqlashda yo'qotmasin (qidiruv orqali istalgan tovar tanlanadi)
    referenced = {x.product_id for p in promotions for x in p.products}
    referenced |= {p.gift_product_id for p in promotions if p.gift_product_id}
    missing = referenced - set(product_names)
    if missing:
        product_names.update(dict((await session.execute(
            select(Product.id, Product.name).where(Product.id.in_(missing)))).all()))
    # Ko'rinib turgan qatorlargina tahrirlash ma'lumotini oladi (`data-promo` HTML'ga solinadi) — 1050 qator
    # bo'lsa HTML shishmasin. Boshqa qatorlar tugmani bosganda `GET /promotions/{id}.json` dan oladi.
    promo_json = {} if partial else {
        p.id: json.dumps({
            "action": f"/retail-admin/promotions/{p.id}/update",
            "name": p.name, "external_id": p.external_id or "", "kind": p.kind, "scope": p.scope,
            "discount_type": p.discount_type.value, "value": str(p.value),
            "buy_qty": str(p.buy_qty), "get_qty": str(p.get_qty), "get_discount_percent": str(p.get_discount_percent),
            "min_qty": str(p.min_qty), "min_amount": str(p.min_amount), "max_discount": str(p.max_discount),
            "max_uses": p.max_uses, "gift_product_id": p.gift_product_id or "", "gift_qty": str(p.gift_qty),
            "priority": p.priority, "stackable": p.stackable, "mix_and_match": p.mix_and_match,
            "customer_only": p.customer_only, "days": [int(d) for d in p.days_of_week.split(",") if d],
            "time_from": p.time_from, "time_to": p.time_to, "receipt_text": p.receipt_text,
            "start_date": p.start_date.strftime("%Y-%m-%d") if p.start_date else "",
            "end_date": p.end_date.strftime("%Y-%m-%d") if p.end_date else "",
            "branch_id": p.branch_id or "",
            "product_ids": [x.product_id for x in p.products],
            "products": [{"id": x.product_id, "name": product_names.get(x.product_id, f"#{x.product_id}")}
                         for x in p.products],
            "gift_product_name": product_names.get(p.gift_product_id, "") if p.gift_product_id else "",
            "category_ids": [x.category_id for x in p.categories],
        }, ensure_ascii=False)
        for p in promotions
    }
    # Holat sanoqlari va jami — ALOHIDA so'rov (ro'yxatni yuklamaydi; sahifalashda ham to'g'ri bo'ladi).
    # SQL'da: to'xtatilgan → tugagan → rejada → ishlayapti (templatedagi `pstate` bilan bir xil tartib).
    now = datetime.now()
    sub = query.order_by(None).subquery()
    counts = (await session.execute(
        select(
            func.count().label("total"),
            func.count().filter(sub.c.is_active.is_(False)).label("paused"),
            func.count().filter(
                sub.c.is_active.is_(True), sub.c.end_date.is_not(None), sub.c.end_date < now,
            ).label("ended"),
            func.count().filter(
                sub.c.is_active.is_(True),
                or_(sub.c.end_date.is_(None), sub.c.end_date >= now),
                sub.c.start_date.is_not(None), sub.c.start_date > now,
            ).label("upcoming"),
        ).select_from(sub)
    )).first()
    state_counts = {
        "total": counts.total if counts else 0,
        "paused": counts.paused if counts else 0,
        "ended": counts.ended if counts else 0,
        "upcoming": counts.upcoming if counts else 0,
    }
    state_counts["running"] = max(0, state_counts["total"] - state_counts["paused"]
                                 - state_counts["ended"] - state_counts["upcoming"])
    # Qo'shimcha ko'rsatkichlar (KPI plitkalari): ishlatilgan / ishlatilmagan va yaqin 10 kunda tugaydigan.
    # Alohida so'rovlar — ro'yxatni yuklamaydi; `sub` bazasi filtrlarga ergashadi (sahifalashda ham to'g'ri).
    used_ids_sub = (select(SaleItem.promotion_id).join(Sale, Sale.id == SaleItem.sale_id)
                    .where(SaleItem.promotion_id.is_not(None), Sale.deleted_at.is_(None),
                           Sale.status != SaleStatus.CANCELLED))
    extra = (await session.execute(
        select(
            func.count().filter(sub.c.id.in_(used_ids_sub)).label("used"),
            func.count().filter(
                sub.c.is_active.is_(True), sub.c.end_date.is_not(None),
                sub.c.end_date >= now, sub.c.end_date < now + timedelta(days=10),
            ).label("expiring"),
        ).select_from(sub)
    )).first()
    state_counts["used"] = extra.used if extra else 0
    state_counts["unused"] = max(0, state_counts["total"] - state_counts["used"])
    state_counts["expiring"] = extra.expiring if extra else 0
    total = state_counts["total"]
    pages = max(1, (total + PER_PAGE - 1) // PER_PAGE)
    page_from = (page - 1) * PER_PAGE + 1 if promotions else 0
    page_to = (page - 1) * PER_PAGE + len(promotions) if promotions else 0
    resp = _render(request, "promotions.html", user,
                   partial=partial,
                   page=page, pages=pages, page_from=page_from, page_to=page_to,
                   per_page=PER_PAGE, has_next=has_next, total=total,
                   state_counts=state_counts,
                   promotions=promotions, promo_products=promo_products, promo_categories=promo_categories,
                   product_names=product_names, promo_json=promo_json,
                   # faqat ko'rinish uchun: aksiya hozir ishlayaptimi / rejadami / tugaganmi, kategoriya nomlari
                   now=datetime.now(), category_names={c.id: c.name for c in promo_categories},
                   branches=branches, branch_names=branch_names,
                   q=q, branch_id=branch_id, active_filter=active_filter,
                   type_filter=type_filter, kind_filter=kind_filter, state_filter=state_filter,
                   usage_filter=usage_filter, expires_filter=expires_filter, starts_filter=starts_filter,
                   day_filter=day_filter, flags=flags, min_value=min_value, max_value=max_value,
                   sort=sort, dir=direction, qs=_qs(request),
                   discount_types=[d.value for d in DiscountType],
                   kinds=list(promo_rules.KIND_LABELS.items()), scopes=list(promo_rules.SCOPE_LABELS.items()),
                   day_names=promo_rules.DAY_NAMES)
    if partial:
        return _list_part_response(resp, count=len(promotions), shown=page_to, has_next=has_next,
                                   page=page, span=span,
                                   kpi={f"state-{k}": v for k, v in state_counts.items()},
                                   kpi_text={f"state-{k}": str(v) for k, v in state_counts.items()})
    return resp

@router.get("/promotions/{promotion_id}.json")
async def promotion_edit_json(
    promotion_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Tahrirlash oynasi uchun bitta aksiya (ko'rinib turmagan qator — cheksiz ro'yxatda keyingi sahifada).
    Faqat o'qish; kompaniya doirasi `_scope_by_company` bilan (boshqa kompaniya — 404)."""
    promo = (await session.execute(
        _scope_by_company(
            select(Promotion).options(selectinload(Promotion.products), selectinload(Promotion.categories),
                                      selectinload(Promotion.tiers))
            .where(Promotion.id == promotion_id, Promotion.deleted_at.is_(None)),
            Promotion, user,
        )
    )).scalar_one_or_none()
    if promo is None:
        return JSONResponse({"error": "Aksiya topilmadi"}, status_code=404)
    ids = {x.product_id for x in promo.products}
    if promo.gift_product_id:
        ids.add(promo.gift_product_id)
    names = dict((await session.execute(
        select(Product.id, Product.name).where(Product.id.in_(ids))
    )).all()) if ids else {}
    return JSONResponse(_promo_edit_json(promo, names))

@router.post("/promotions/create")
async def promotion_create(
    request: Request,
    name: str = Form(...),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/promotions", err=READONLY_ERR)
    form = await request.form()
    values = _promo_form_values(form)
    if "error" in values:
        return _redirect("/promotions", err=f"Aksiya qo'shilmadi: {values['error']}")
    product_ids = values.pop("product_ids")
    category_ids = values.pop("category_ids")
    tiers = values.pop("tiers", [])
    promotion = Promotion(name=name.strip(), company_id=user.company_id, **values)
    session.add(promotion)
    await session.flush()
    for product_id in set(product_ids):
        session.add(PromotionProduct(promotion_id=promotion.id, product_id=product_id))
    for category_id in set(category_ids):
        session.add(PromotionCategory(promotion_id=promotion.id, category_id=category_id))
    for min_qty, price in (tiers if promotion.kind == "TIERED" else ()):
        session.add(PromotionTier(promotion_id=promotion.id, min_qty=min_qty, price=price))
    await session.commit()
    return _redirect("/promotions", msg="Aksiya qo'shildi")

@router.post("/promotions/{promotion_id}/toggle")
async def promotion_toggle(
    promotion_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/promotions", err=READONLY_ERR)
    promotion = (await session.execute(
        select(Promotion).where(Promotion.id == promotion_id)
    )).scalar_one_or_none()
    if promotion and _company_ok(user, promotion.company_id):
        promotion.is_active = not promotion.is_active
        await session.commit()
    return _redirect("/promotions", msg="Holat o'zgartirildi")

__all__ = ['promotions_page', 'promotion_edit_json', 'promotion_create', 'promotion_toggle']
