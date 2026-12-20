"""Retail admin — Tovarlar: ro‘yxat, import, karta, rasm, narx, MXIK (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin import common as _common
from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/products/import/template.xlsx")
async def products_import_template(kind: str = "", user: User = Depends(get_admin_user)):
    """Import shabloni (Excel). `kind` berilmasa — BITTA fayl, uch varaq (Tovarlar / Qoldiq / Narxlar);
    `?kind=stock` — faqat shu varaq (eski havolalar va alohida ish uchun)."""
    from apps.retail_admin import product_import as imp

    chosen = kind if kind in imp.KINDS else None
    content = await run_in_threadpool(imp.template_bytes, chosen)
    name = f"import-{chosen}.xlsx" if chosen else "import-tezsavdo.xlsx"
    return Response(content=content, media_type=table_export.XLSX_MEDIA_TYPE,
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})

@router.post("/products/import")
async def products_import_apply(
    file: UploadFile = File(...),
    kind: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Excel'dan ommaviy yuklash (zaxira yo'l — JS ishlamasa).

    **Bitta fayl, uch varaq**: Tovarlar → Qoldiq → Narxlar. Muammoli qator tashlab ketiladi, qolgani YOZILADI
    (qisman muvaffaqiyat). Xato bo'lsa hisobot Excel bo'lib qaytadi. Asosiy yo'l — `/products/import/stream`
    (sahifa yangilanmaydi); bu endpoint eski formalar va JS'siz brauzer uchun."""
    from apps.retail_admin import product_import as imp

    back = "/products"
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    data = await file.read()
    if not data:
        return _redirect(back, err="Fayl tanlanmagan yoki bo'sh")
    if len(data) > 20 * 1024 * 1024:
        return _redirect(back, err="Fayl juda katta (20 MB dan oshmasin)")
    try:
        result = await imp.import_workbook(session, data, company_id=_cid(user),
                                           username=user.username or "", commit=True)
    except Exception as e:  # noqa: BLE001 — buzilgan fayl yoki baza xatosi
        await session.rollback()
        return _redirect(back, err=f"Import qilinmadi: {str(e)[:160]}")
    if result.fatal:
        return _redirect(back, err=str(result.fatal)[:200])
    if result.failed or result.warnings:
        content = await run_in_threadpool(imp.report_bytes, result)
        return Response(content=content, media_type=table_export.XLSX_MEDIA_TYPE, headers={
            "Content-Disposition": 'attachment; filename="import-xatolar.xlsx"',
            "X-Import-Failed": str(result.failed),
            "X-Import-Message": _import_summary(result, imp)[:400],
        })
    return _redirect(back, msg=_import_summary(result, imp))

@router.post("/products/import/stream")
async def products_import_stream(
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Reaktiv yuklash: `text/event-stream` — varaq boshlandi / N qator / tugadi hodisalari.

    Sahifa yangilanmaydi, foydalanuvchi jarayonni ko'radi. Muammoli qator tashlab ketiladi, qolgani yoziladi.
    Oxirgi `done` hodisasida yakuniy sanoqlar va (xato bo'lsa) Excel hisoboti base64 bo'lib keladi."""
    from apps.retail_admin import product_import as imp

    if not can_write(user):
        return Response(content=json.dumps({"type": "done", "fatal": READONLY_ERR}),
                        media_type="application/json", status_code=403)
    data = await file.read()
    if not data:
        return Response(content=json.dumps({"type": "done", "fatal": "Fayl tanlanmagan yoki bo'sh"}),
                        media_type="application/json")
    if len(data) > 20 * 1024 * 1024:
        return Response(content=json.dumps({"type": "done", "fatal": "Fayl juda katta (20 MB dan oshmasin)"}),
                        media_type="application/json")

    async def events():
        try:
            async for event in imp.iter_import(session, data, company_id=_cid(user),
                                               username=user.username or "", commit=True):
                if event.get("type") == "done":
                    event = _stream_done(event, imp)
                yield f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"
        except Exception as e:  # noqa: BLE001 — oqim uzildi: aniq xabar bilan yopamiz
            await session.rollback()
            payload = {"type": "done", "fatal": f"Import to'xtatildi: {type(e).__name__}: {str(e)[:160]}"}
            yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream", headers={
        "Cache-Control": "no-store",
        "X-Accel-Buffering": "no",        # nginx oqimni buferlamasin — progress darhol ko'rinsin
    })

@router.post("/products/import-mxik")
async def products_import_mxik(
    file: UploadFile = File(...),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Tasnif (MXIK) shablonini (xlsx, docs/shablon.xlsx tuzilmasi) MARKAZIY `mxik_codes`
    jadvaliga yuklash. Kod bo'yicha upsert; kompaniya tovarlariga tegmaydi."""
    if not can_write(user):
        return _redirect("/products", err=READONLY_ERR)
    data = await file.read()
    if not data:
        return _redirect("/products", err="Fayl tanlanmagan yoki bo'sh")
    if len(data) > mxik_service.BATCH * 200_000:
        return _redirect("/products", err="Fayl juda katta")
    try:
        r = await mxik_service.import_template(control, data)
    except Exception as e:  # noqa: BLE001 — buzilgan fayl yoki baza xatosi
        return _redirect("/products", err=f"Tasnif yuklanmadi: {str(e)[:150]}")
    if r.errors and not (r.created or r.updated):
        return _redirect("/products", err="Tasnif yuklanmadi: " + "; ".join(r.errors)[:200])
    return _redirect(
        "/products",
        msg=f"Tasnif yuklandi: {r.created} yangi, {r.updated} yangilandi, {r.skipped} o'tkazildi (kodsiz qator)"
            + (f"; ogohlantirish: {'; '.join(r.errors)[:120]}" if r.errors else ""),
    )

@router.get("/products/mxik-fill", response_class=HTMLResponse)
async def products_mxik_fill_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Reja (preview): bo'sh yoki noto'g'ri formatdagi (17 ta raqam bo'lmagan, masalan MXIK katagiga skan
    qilib qo'yilgan markirovka kodi) MXIK'li tovarlar Tasnif'dan shtrix-kod bo'yicha qanday to'ldiriladi —
    bir ma'noli mosliklar (tovar nomi ↔ Tasnif nomi), noaniqlar, topilmaganlar, noto'g'ri formatdagilar
    holati bilan. Hech narsa yozilmaydi."""
    plan = await mxik_fill.plan_fill(session, control, _cid(user))
    total_codes = await mxik_service.count_codes(control)
    return _render(request, "mxik_fill.html", user, plan=plan, total_codes=total_codes)

@router.post("/products/mxik-fill/apply")
async def products_mxik_fill_apply(
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Rejadagi bir ma'noli mosliklarni yozish (MXIK hali ham bo'sh yoki noto'g'ri formatda bo'lsa;
    to'g'ri 17 raqamli kod tegilmaydi); noaniqlar qoladi. Almashtirilgan eski qiymatlar jurnalda.
    Omborchi ham qo'llay oladi (IKPU huquqi)."""
    if not can_edit_mxik(user):
        return _redirect("/products", err=READONLY_ERR)
    plan = await mxik_fill.plan_fill(session, control, _cid(user))
    if not plan.matched:
        return _redirect("/products/mxik-fill", err="Bir ma'noli moslik yo'q — yozadigan narsa yo'q")
    applied = await mxik_fill.apply_fill(session, plan, user.username, _cid(user))
    fixed = f" (shundan noto'g'ri formatdagi MXIK tuzatildi: {plan.fixed})" if plan.fixed else ""
    left = len(plan.bad) - plan.fixed
    left_txt = f" Noto'g'ri formatdagi MXIK qo'lda tanlanishi kerak: {left}." if left > 0 else ""
    return _redirect(
        "/products",
        msg=f"Tasnif'dan MXIK yozildi: {applied} tovar{fixed}; noaniq {len(plan.ambiguous)}, topilmagan {plan.unmatched}.{left_txt} "
            "Kassalar katalogni navbatdagi sinxronda oladi.",
    )

@router.post("/mxik/learn")
async def mxik_learn_now(
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Shu kompaniyaning MXIK kodi bor tovarlaridan takliflar uchun o'rganish (nom → kod).
    Startup'da fonda o'zi ham bajariladi; tugma — 1C yangi kodlar yuborganidan keyin darhol."""
    if not can_write(user):
        return _redirect("/products", err=READONLY_ERR)
    n = await mxik_learn.backfill_session(session)
    return _redirect("/products", msg=f"Takliflar o'rgandi: {n} ta nom → MXIK juftligi")

@router.get("/mxik/suggest.json")
async def mxik_suggest_json(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Tanlagich uchun tovarga eng yaqin Tasnif kodlari (qidirishdan oldin ko'rinadigan takliflar):
    `product_id` (tovar nomi va shtrix-kodlari bazadan) yoki `name` + `barcodes` (yangi tovar oynasi).
    Faqat o'qiydi; kod odam tanlashi bilan yoziladi."""
    qp = request.query_params
    name = (qp.get("name") or "").strip()[:200]
    barcodes = [b.strip() for b in (qp.get("barcodes") or "").split(",") if b.strip()]
    pid = (qp.get("product_id") or "").strip()
    if pid.isdigit():
        product = await _scoped_product(session, user, int(pid))
        if product is None:
            return JSONResponse({"items": [], "error": "Tovar topilmadi"}, status_code=404)
        name = name or (product.name or "")
        barcodes = barcodes or [b.barcode for b in product.barcodes]
    try:
        limit = max(1, min(int(qp.get("limit", "3")), 10))
    except ValueError:
        limit = 3
    basis = {"name": name, "barcodes": barcodes[:5]}
    if not name and not barcodes:
        return JSONResponse({"basis": basis, "items": []})
    try:
        items = await mxik_suggest.suggest(control, name, barcodes, limit)
    except Exception:  # noqa: BLE001 — markaziy jadval hali yo'q bo'lsa ham forma ishlayveradi
        return JSONResponse({"basis": basis, "items": [], "error": "Tasnif ma'lumotnomasi hali yuklanmagan"})
    return JSONResponse({"basis": basis, "items": [i.as_dict() for i in items]})

@router.get("/mxik/search.json")
async def mxik_search_json(
    request: Request,
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Tovar formalaridagi MXIK tanlagich: markaziy Tasnif (`mxik_codes`) bo'yicha qidiruv (cookie auth).
    q raqam bo'lsa — kod boshi yoki shtrix-kod, matn bo'lsa — nom/brend/pozitsiya so'zlari.
    Faqat o'qiydi; kompaniya bazasiga tegmaydi."""
    q = (request.query_params.get("q") or "").strip()[:80]
    try:
        limit = max(1, min(int(request.query_params.get("limit", "30")), 50))
    except ValueError:
        limit = 30
    try:
        rows = await mxik_service.search_codes(control, q, limit) if q else []
    except Exception:  # noqa: BLE001 — markaziy jadval hali yo'q bo'lsa ham forma ishlayveradi
        return JSONResponse({"q": q, "limit": limit, "total": 0, "items": [],
                             "error": "Tasnif ma'lumotnomasi hali yuklanmagan"})
    return JSONResponse({
        "q": q, "limit": limit, "total": len(rows),
        "items": [{"code": r.code, "name": r.name, "barcode": r.barcode, "brand": r.brand_name,
                   "unit": r.strict_unit or r.recommended_unit, "position": r.position_name}
                  for r in rows],
    })

@router.get("/products/search.json")
async def products_search_json(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Tanlagichlar (aksiya tovarlari, sovg'a tovar) uchun tovar qidiruvi: nomi, 1C kodi, SKU yoki
    shtrix-kod bo'yicha; kompaniya doirasida, o'chirilmaganlar; ko'pi bilan 50 ta. `ids=1,2,3`
    berilsa aynan shu tovarlar (nomini ko'rsatish uchun). Faqat o'qiydi (cookie auth)."""
    q = (request.query_params.get("q") or "").strip()[:80]
    try:
        limit = max(1, min(int(request.query_params.get("limit", "30")), 50))
    except ValueError:
        limit = 30
    ids = [int(v) for v in (request.query_params.get("ids") or "").split(",") if v.strip().isdigit()][:200]
    if not q and not ids:
        return JSONResponse({"q": q, "total": 0, "items": []})
    query = _scope_by_company(select(Product).where(Product.deleted_at.is_(None)), Product, user)
    if ids:
        query = query.where(Product.id.in_(ids))
    else:
        like = f"%{q}%"
        by_barcode = select(ProductBarcode.product_id).where(ProductBarcode.barcode.ilike(like))
        query = query.where(or_(
            Product.name.ilike(like), Product.external_id.ilike(like), Product.sku.ilike(like),
            Product.id.in_(by_barcode),
        ))
    rows = (await session.execute(query.order_by(Product.name).limit(limit if not ids else 200))).scalars().all()
    return JSONResponse({
        "q": q, "total": len(rows),
        "items": [{"id": p.id, "name": p.name, "external_id": p.external_id or "", "sku": p.sku or ""} for p in rows],
    })

@router.get("/products", response_class=HTMLResponse)
async def products_page(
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
    category_id = qp.get("category_id", "")
    brand_id = qp.get("brand_id", "")
    status = qp.get("status", "")       # '' | active | inactive
    flag = qp.get("flag", "")           # '' | marked | weighted | no_mxik (IKPU yo'q) | mxik (IKPU bor)
    priced = qp.get("priced", "")       # '' | yes | no  — narx kiritilganmi
    stock_filter = qp.get("stock", "")  # '' | yes (>0) | tracked (yozilgan) | zero (0/manfiy) | low (kam qolgan) | none (yozilmagan)
    sales = qp.get("sales", "")         # '' | top (davrda sotilgan — ko'p sotilganidan) | none (qoldig'i bor, davrda sotilmagan)
    sales_days_raw = qp.get("sales_days", "")
    sales_days = int(sales_days_raw) if sales_days_raw.isdigit() and 1 <= int(sales_days_raw) <= 365 else 30
    image = qp.get("image", "")         # '' | yes | no — tovar rasmi bormi
    warehouse = qp.get("warehouse", "") # '' (hamma ombor) | <ombor id>
    expiry = qp.get("expiry", "")       # '' | expired | soon | set | none
    expiry_days_raw = qp.get("expiry_days", "")
    expiry_days = int(expiry_days_raw) if expiry_days_raw.isdigit() and 1 <= int(expiry_days_raw) <= 3650 else 7
    end_from = qp.get("end_from", "").strip()   # YYYY-MM-DD
    end_to = qp.get("end_to", "").strip()       # YYYY-MM-DD
    # E'tibor talab qiladiganlar yuqorida: muddati o'tgan, keyin qoldig'i tugagan (0/manfiy), keyin qolganlari.
    # Standart yoqilgan; `pin=off` — oddiy saralash. Filtrlar va ustun bo'yicha saralash shu guruhlar ichida ishlaydi.
    pin = qp.get("pin", "") != "off"
    today = date.today()

    query = _scope_by_company(
        select(Product)
        .options(selectinload(Product.barcodes), selectinload(Product.prices))
        .where(Product.deleted_at.is_(None)),
        Product, user,
    )
    base_query = query
    # Qoldiq: admin ko'radigan faol omborlar (kompaniya doirasida), ixtiyoriy bitta ombor
    wh_query = select(Warehouse.id).where(Warehouse.deleted_at.is_(None))
    if _cid(user) is not None:
        wh_query = wh_query.where((Warehouse.company_id == _cid(user)) | Warehouse.company_id.is_(None))
    if warehouse.isdigit():
        wh_query = wh_query.where(Warehouse.id == int(warehouse))
    wh_ids = wh_query.scalar_subquery()
    stock_sum = (
        select(func.coalesce(func.sum(Stock.quantity), 0))
        .where(Stock.product_id == Product.id, Stock.warehouse_id.in_(wh_ids))
        .correlate(Product).scalar_subquery()
    )
    stock_exists = select(Stock.id).where(Stock.product_id == Product.id, Stock.warehouse_id.in_(wh_ids)).exists()
    # «Kam qolgan»: qoldiq 0 dan katta, lekin chegaradan oshmagan. Chegara — «Tugayotgan tovarlar» hisobotidagi
    # qoida (`apps/low_stock`): tovarning o'z minimal qoldig'i, bo'lmasa umumiy chegara (dona / tarozi tovar uchun
    # alohida; bitta ombor tanlangan bo'lsa shu ombor filialining sozlamasi, aks holda sukut 5 va 2).
    low_th = low_stock_service.Thresholds()
    if warehouse.isdigit():
        wh_branch = (await session.execute(
            select(Warehouse.branch_id).where(Warehouse.id == int(warehouse)))).scalar_one_or_none()
        if wh_branch:
            low_th = await low_stock_service.load_thresholds(session, wh_branch)
    low_threshold = func.coalesce(Product.min_stock, case((Product.is_weighted.is_(True), low_th.weight), else_=low_th.piece))
    low_cond = and_(stock_exists, stock_sum > 0, stock_sum <= low_threshold)
    # Sotuv (so'nggi `sales_days` kun): tugallangan sotuvlar qatorlari, tovar bo'yicha. Ombor tanlangan bo'lsa — shu
    # ombordan sotilgani. `created_at` sharti — indeks uchun (sotuv vaqti yaratilganidan 2 kundan ortiq oldinda bo'lmaydi).
    sales_since = datetime.now() - timedelta(days=sales_days)
    sold_conds = [Sale.status.in_(SOLD_STATUSES), Sale.deleted_at.is_(None), ts_col >= sales_since,
                  Sale.created_at >= sales_since - timedelta(days=2)]
    if warehouse.isdigit():
        sold_conds.append(Sale.warehouse_id == int(warehouse))
    sold_sq = (
        select(SaleItem.product_id.label("pid"), func.sum(SaleItem.quantity).label("qty"),
               func.count(func.distinct(SaleItem.sale_id)).label("sales"))
        .select_from(SaleItem).join(Sale, Sale.id == SaleItem.sale_id)
        .where(*sold_conds).group_by(SaleItem.product_id).subquery()
    )
    top_cond = Product.id.in_(select(sold_sq.c.pid).where(sold_sq.c.qty > 0))
    unsold_cond = and_(stock_sum > 0, Product.id.notin_(select(sold_sq.c.pid).where(sold_sq.c.qty > 0)))
    if stock_filter == "yes":
        query = query.where(stock_sum > 0)
    elif stock_filter == "low":
        query = query.where(low_cond)
    elif stock_filter == "tracked":
        query = query.where(stock_exists)
    elif stock_filter == "zero":
        query = query.where(stock_exists, stock_sum <= 0)
    elif stock_filter == "none":
        query = query.where(~stock_exists)
    if search:
        query = query.where(
            Product.name.ilike(f"%{search}%")
            | Product.external_id.ilike(f"%{search}%")
            | Product.id.in_(select(ProductBarcode.product_id).where(
                ProductBarcode.barcode.ilike(f"%{search}%")).scalar_subquery())
        )
    if category_id:
        query = query.where(Product.category_id == int(category_id))
    if brand_id:
        query = query.where(Product.brand_id == int(brand_id))
    # Narx kiritilgan tovarlargina kassada ko'rinadi — panelda ham ajratamiz
    # Panel kompaniyani boshqaradi — bu yerda filial qatlami qo'llanmaydi
    priced_ids = (
        select(Price.product_id).scalar_subquery() if is_superadmin(user)
        else visible_product_ids(user, branch_scoped=False)
    )
    if priced in ("yes", "no"):
        query = (query.where(Product.id.in_(priced_ids)) if priced == "yes"
                 else query.where(Product.id.notin_(priced_ids)))
    if sales == "top":
        query = query.where(top_cond)
    elif sales == "none":
        query = query.where(unsold_cond)
    if image == "yes":
        query = query.where(Product.image_updated_at.isnot(None))
    elif image == "no":
        query = query.where(Product.image_updated_at.is_(None))
    if status == "active":
        query = query.where(Product.is_active == True)  # noqa: E712
    elif status == "inactive":
        query = query.where(Product.is_active == False)  # noqa: E712
    if flag == "marked":
        query = query.where(Product.is_marked == True)  # noqa: E712
    elif flag == "weighted":
        query = query.where(Product.is_weighted == True)  # noqa: E712
    elif flag == "no_mxik":   # IKPU (MXIK) kodi yo'q — kassa bunday tovarga fiskal chek bera olmaydi
        query = query.where(_no_mxik())
    elif flag == "mxik":
        query = query.where(~_no_mxik())
    # Yaroqlilik: eng yaqin tugash sanasi (filial/kompaniya qatorlaridan eng erta) —
    # filtr, saralash va ro'yxat ko'rsatkichi shu ifoda bo'yicha ishlaydi
    end_date_sq = (
        select(func.min(ProductExpiry.end_date))
        .where(ProductExpiry.product_id == Product.id)
        .correlate(Product).scalar_subquery()
    )
    # Yaroqlilik muddati: tugagan / N kun ichida tugaydigan / sanasi bor-yo'q
    if expiry == "expired":
        query = query.where(end_date_sq.isnot(None), end_date_sq < today)
    elif expiry == "soon":
        query = query.where(end_date_sq.isnot(None), end_date_sq >= today,
                            end_date_sq <= today + timedelta(days=expiry_days))
    elif expiry == "set":
        query = query.where(end_date_sq.isnot(None))
    elif expiry == "none":
        query = query.where(end_date_sq.is_(None))
    if end_from:
        try:
            query = query.where(end_date_sq >= date.fromisoformat(end_from))
        except ValueError:
            end_from = ""
    if end_to:
        try:
            query = query.where(end_date_sq <= date.fromisoformat(end_to))
        except ValueError:
            end_to = ""
    # Filtrlardan qat'i nazar: kompaniyada MXIK'siz tovarlar soni (toolbar'dagi tez filtr uchun)
    # (keyingi qism so'rovida sonlar kerak emas — sahifa ularni birinchi yuklashda olgan)
    no_mxik_total = 0 if partial else await _count_query(session, base_query.where(_no_mxik()))
    # E'tibor guruhlari: 0 — muddati o'tgan, 1 — qoldig'i tugagan (yozilgan, ≤ 0), 2 — qolganlari
    expired_cond = and_(end_date_sq.isnot(None), end_date_sq < today)
    out_cond = and_(stock_exists, stock_sum <= 0)
    attention = case((expired_cond, 0), (out_cond, 1), else_=2)
    expired_total = 0 if partial else await _count_query(session, base_query.where(expired_cond))
    out_total = 0 if partial else await _count_query(session, base_query.where(out_cond))
    # Tez filtrlar qatoridagi qolgan sonlar — bitta so'rovda (kompaniya bo'yicha, boshqa filtrlardan qat'i nazar)
    quick_counts = {"low": 0, "top": 0, "unsold": 0, "soon": 0, "no_price": 0, "no_image": 0}
    if not partial:
        soon_cond = and_(end_date_sq.isnot(None), end_date_sq >= today, end_date_sq <= today + timedelta(days=expiry_days))

        def _n(cond):
            return func.coalesce(func.sum(case((cond, 1), else_=0)), 0)
        row = (await session.execute(_scope_by_company(
            select(_n(low_cond), _n(top_cond), _n(unsold_cond), _n(soon_cond), _n(Product.id.notin_(priced_ids)),
                   _n(Product.image_updated_at.is_(None)))
            .select_from(Product).where(Product.deleted_at.is_(None)), Product, user))).one()
        quick_counts = dict(zip(quick_counts, (int(v or 0) for v in row)))

    sold_order = func.coalesce(sold_sq.c.qty, 0)
    order, sort, direction = _sorting(request, {
        "id": Product.id, "name": Product.name, "created": Product.created_at,
        "external_id": Product.external_id, "unit": Product.unit,
        "vat": Product.vat_rate, "active": Product.is_active,
        "stock": stock_sum, "expiry": end_date_sq, "sold": sold_order,
    }, "sold" if sales == "top" else "id")   # «Yaxshi sotilyapti» — o'zi ko'p sotilganidan boshlanadi
    if sort == "sold":
        query = query.outerjoin(sold_sq, sold_sq.c.pid == Product.id)   # tovar boshiga bitta qator — son o'zgarmaydi
    # Muammolilar yuqorida (pin): avval guruh, keyin tanlangan ustun — filtrlar va saralash buzilmaydi
    # Sotuv bo'yicha saralashda guruhlanmaydi: reyting uzilmasin (tugmaning holati saqlanadi).
    # Oxirida id: teng qiymatlarda (birlik, qoldiq, sana…) tartib barqaror — qismlar orasida tovar tushib qolmaydi
    pin_applies = pin and sort != "sold"
    order = (attention.asc(), order, Product.id.desc()) if pin_applies else (order, Product.id.desc())
    total = 0 if partial else await _count_query(session, query)
    rows = (await session.execute(
        query.order_by(*order).offset((page - 1) * _common.PER_PAGE).limit(limit + 1)
    )).scalars().all()

    async def stock_map(products) -> dict[int, Decimal]:
        """tovar id → qoldiq yig'indisi (tanlangan omborlar); yozilmagan tovar lug'atda yo'q."""
        ids = [p.id for p in products]
        if not ids:
            return {}
        return {pid: Decimal(qty) for pid, qty in (await session.execute(
            select(Stock.product_id, func.sum(Stock.quantity))
            .where(Stock.product_id.in_(ids), Stock.warehouse_id.in_(wh_ids))
            .group_by(Stock.product_id))).all()}

    def stock_text(value) -> str:
        if value is None:
            return ""
        return f"{Decimal(value):.3f}".rstrip("0").rstrip(".")

    async def expiry_map(products) -> dict[int, dict]:
        """tovar id → eng yaqin tugash sanasi (filial/kompaniya qatorlaridan eng erta)."""
        ids = [p.id for p in products]
        if not ids:
            return {}
        rows = (await session.execute(
            select(ProductExpiry.product_id, ProductExpiry.production_date, ProductExpiry.end_date)
            .where(ProductExpiry.product_id.in_(ids), ProductExpiry.end_date.isnot(None))
            .order_by(ProductExpiry.end_date.asc())
        )).all()
        out: dict[int, dict] = {}
        for pid, prod, end in rows:
            out.setdefault(pid, {"production_date": prod, "end_date": end})
        return out

    if _export_requested(qp):
        # Excel: HAMMA mos tovar (filtrlar hisobga olinadi; filtrsiz — butun katalog), hamma
        # ma'lumoti bilan — to'rt varaq. Faqat o'qish.
        export = (await session.execute(query.order_by(*order).limit(200000))).scalars().all()
        data = await _products_export_data(session, user, export, filters={
            "qidiruv": search, "kategoriya": category_id, "brend": brand_id, "holat": status, "belgi": flag,
            "narx": priced, "qoldiq": stock_filter, "ombor": warehouse,
            "sotuv": {"top": f"so'nggi {sales_days} kunda sotilgan", "none": f"so'nggi {sales_days} kunda sotilmagan"}.get(sales, ""),
            "rasm": {"yes": "rasmi bor", "no": "rasmi yo'q"}.get(image, ""),
            "yaroqlilik": {"expired": "muddati o'tgan", "soon": f"{expiry_days} kun ichida tugaydi",
                           "set": "sanasi kiritilgan", "none": "sanasi yo'q"}.get(expiry, ""),
            "tugash_sanasi": f"{end_from} – {end_to}".strip(" –") if (end_from or end_to) else "",
        })
        content = await run_in_threadpool(product_export.build_workbook, data)
        return Response(
            content=content, media_type=product_export.XLSX_MEDIA_TYPE,
            headers={"Content-Disposition": f'attachment; filename="{product_export.export_filename()}"'},
        )
    stats_query = _scope_by_company(
        select(Product.id).where(Product.deleted_at.is_(None)), Product, user)
    active_total = 0 if partial else await _count_query(session, stats_query.where(Product.is_active == True))  # noqa: E712
    inactive_total = 0 if partial else await _count_query(session, stats_query.where(Product.is_active == False))  # noqa: E712
    page_products = rows[:limit]
    stock_by = await stock_map(page_products)
    stock_labels = {pid: stock_text(v) for pid, v in stock_by.items()}
    expiry_by = await expiry_map(page_products)
    # Qatordagi e'tibor belgisi: 'expired' | 'out' | '' (sahifadagi tovarlar uchun, saralash bilan bir xil qoida)
    attention_by: dict[int, str] = {}
    low_ids: set[int] = set()   # kam qolgan (0 dan katta, chegaradan oshmagan) — qoldiq nishoni sariq
    for p in page_products:
        exp = expiry_by.get(p.id) or {}
        if exp.get("end_date") and exp["end_date"] < today:
            attention_by[p.id] = "expired"
        elif p.id in stock_by and stock_by[p.id] <= 0:
            attention_by[p.id] = "out"
        if p.id in stock_by and stock_by[p.id] > 0:
            limit_qty = p.min_stock if p.min_stock is not None else (low_th.weight if p.is_weighted else low_th.piece)
            if stock_by[p.id] <= Decimal(str(limit_qty)):
                low_ids.add(p.id)
    # Sahifadagi tovarlarning davrdagi sotuvi: miqdor, cheklar soni, kunlik o'rtacha, qoldiq necha kunga yetadi
    sold_by: dict[int, dict] = {}
    if page_products:
        for pid, qty, receipts in (await session.execute(
            select(SaleItem.product_id, func.sum(SaleItem.quantity), func.count(func.distinct(SaleItem.sale_id)))
            .select_from(SaleItem).join(Sale, Sale.id == SaleItem.sale_id)
            .where(SaleItem.product_id.in_([p.id for p in page_products]), *sold_conds)
            .group_by(SaleItem.product_id))).all():
            qty = Decimal(qty or 0)
            if qty <= 0:
                continue
            per_day = qty / sales_days
            have = stock_by.get(pid)
            cover = int(have / per_day) if have is not None and have > 0 and per_day > 0 else None
            note = f"So'nggi {sales_days} kunda {stock_text(qty)} sotildi · {receipts} ta chek · kuniga o'rtacha {stock_text(per_day.quantize(Decimal('0.01')))}"
            if cover is not None:
                note += f" · qoldiq taxminan {cover} kunga yetadi"
            sold_by[pid] = {"qty": stock_text(qty), "receipts": int(receipts), "cover": cover, "note": note}
    # Narx ustuni: kompaniya narxi, bo'lmasa filial narx(lar)i — filial
    # darajasida narxlangan tovarlar (1C shunday yuboradi) bo'sh chiqmasin.
    branches = await _branches_for(session, user)
    branch_names = {b.id: b.name for b in branches} | await _branch_names_for_prices(session, page_products)
    price_labels, price_titles = {}, {}
    for p in page_products:
        price_labels[p.id], price_titles[p.id], _ = _price_texts(p, branch_names)
    warehouses = await _warehouses_for_admin(session, user)

    categories = (await session.execute(
        _scope_by_company(select(Category).where(Category.deleted_at.is_(None)), Category, user)
        .order_by(Category.name)
    )).scalars().all()
    brands = (await session.execute(
        _scope_by_company(select(Brand).where(Brand.deleted_at.is_(None)), Brand, user)
        .order_by(Brand.name)
    )).scalars().all()
    mxik_total = None
    if not partial:
        try:
            mxik_total = await mxik_service.count_codes(control)
        except Exception:  # noqa: BLE001 — markaziy jadval hali yo'q bo'lsa ham sahifa ochiladi
            mxik_total = None

    # Bir nechta rasmli tovarlar: rasm ustidagi «nechta rasm» nishoni (galereya — apps/product/gallery.py)
    from apps.product import gallery as product_gallery
    gallery_counts = await product_gallery.safe_counts(session, [p.id for p in page_products])

    qs = _qs(request)
    category_names = {str(c.id): c.name for c in categories}
    brand_names = {str(b.id): b.name for b in brands}
    warehouse_names = {
        str(w.id): f"{w.name}{' · ' + w.external_id if w.external_id else ''}"
        for w in warehouses
    }
    quick_data = {}
    for p in page_products:
        mxik = (p.mxik_code or "").strip()
        exp = expiry_by.get(p.id) or {}
        price_view = _price_branch_view(p, branches, branch_names)
        price_display = price_labels.get(p.id, "")
        if price_view["price_count"] > 1:
            price_display = (
                price_view["price_min_text"]
                if price_view["price_min"] == price_view["price_max"]
                else f"{price_view['price_min_text']} – {price_view['price_max_text']}"
            )
        if price_view["priced_branch_count"]:
            price_note = f"{price_view['priced_branch_count']}/{price_view['branch_count']} filialda narx"
        elif price_view["has_prices"]:
            price_note = "kompaniya narxi"
        else:
            price_note = "Narx kiritilmagan"
        quick_data[str(p.id)] = {
            "id": p.id,
            "name": p.name,
            # Tovar rasmi (thumbnail / katta) — tez ko'rish oynasi va rasm dialogi uchun
            "thumb_url": p.thumb_url,
            "image_url": p.image_url,
            "external_id": p.external_id or "",
            "sku": p.sku or "",
            "unit": p.unit or "",
            "category": category_names.get(str(p.category_id), ""),
            "brand": brand_names.get(str(p.brand_id), ""),
            "price": price_display,
            "price_title": price_titles.get(p.id, ""),
            "price_note": price_note,
            "price_count": len(p.prices or []),
            "branch_prices": [
                {
                    "name": row["name"],
                    "external_id": row["external_id"],
                    "price": row["price_text"],
                    "is_company": row["is_company"],
                    "missing": row["missing"],
                    "low": row["is_low"],
                    "high": row["is_high"],
                    "bar": row["bar"],
                    "slot": row["slot"] or "",
                }
                for row in price_view["rows"]
            ],
            "branch_price_summary": {
                "priced": price_view["priced_branch_count"],
                "total": price_view["branch_count"],
                "min": price_view["price_min_text"],
                "max": price_view["price_max_text"],
            },
            "stock": stock_labels.get(p.id, ""),
            "barcodes": [b.barcode for b in p.barcodes],
            "mxik": mxik,
            "mxik_missing": not mxik,
            "mxik_bad": bool(mxik and mxik_fill.is_bad_mxik(mxik)),
            "mxik_reason": mxik_fill.bad_mxik_reason(mxik) if mxik else "",
            "package": p.package_code or "",
            "gtin": p.gtin or "",
            "vat": str(p.vat_rate) if p.vat_rate is not None else "",
            "active": bool(p.is_active),
            "weighted": bool(p.is_weighted),
            "marked": bool(p.is_marked),
            "created": p.created_at.strftime("%d.%m.%Y") if p.created_at else "",
            "expiry_prod": exp["production_date"].strftime("%d.%m.%Y") if exp.get("production_date") else "",
            "expiry_end": exp["end_date"].strftime("%d.%m.%Y") if exp.get("end_date") else "",
            "expiry_days_left": (exp["end_date"] - today).days if exp.get("end_date") else None,
            "url": f"/retail-admin/products/{p.id}",
        }
    status_labels = {"active": "Aktiv", "inactive": "Noaktiv"}
    flag_labels = {
        "marked": "Markirovkali", "weighted": "Tarozili",
        "no_mxik": "IKPU yo'q", "mxik": "IKPU bor",
    }
    priced_labels = {"yes": "Narxi bor", "no": "Narxi yo'q"}
    stock_labels_filter = {
        "yes": "Qoldig'i bor", "tracked": "Qoldiq yozilgan",
        "zero": "Qoldiq 0 yoki manfiy", "low": "Kam qolgan", "none": "Qoldiq yozilmagan",
    }
    sales_labels = {"top": f"Yaxshi sotilyapti ({sales_days} kun)", "none": f"Sotilmayapti ({sales_days} kun)"}
    image_labels = {"yes": "Rasmi bor", "no": "Rasmi yo'q"}
    active_filters = []
    if search:
        active_filters.append({"key": "search", "label": f"Qidiruv: {search}"})
    if category_id:
        active_filters.append({
            "key": "category_id",
            "label": f"Kategoriya: {category_names.get(str(category_id), category_id)}",
        })
    if brand_id:
        active_filters.append({
            "key": "brand_id",
            "label": f"Brend: {brand_names.get(str(brand_id), brand_id)}",
        })
    if status:
        active_filters.append({
            "key": "status", "label": f"Holat: {status_labels.get(status, status)}",
        })
    if flag:
        active_filters.append({
            "key": "flag", "label": f"Belgi: {flag_labels.get(flag, flag)}",
        })
    if priced:
        active_filters.append({
            "key": "priced", "label": f"Narx: {priced_labels.get(priced, priced)}",
        })
    if stock_filter:
        active_filters.append({
            "key": "stock", "label": f"Qoldiq: {stock_labels_filter.get(stock_filter, stock_filter)}",
        })
    if warehouse:
        active_filters.append({
            "key": "warehouse",
            "label": f"Ombor: {warehouse_names.get(str(warehouse), warehouse)}",
        })
    if sales in sales_labels:
        active_filters.append({"key": "sales", "label": f"Sotuv: {sales_labels[sales]}"})
    if image in image_labels:
        active_filters.append({"key": "image", "label": f"Rasm: {image_labels[image]}"})
    expiry_labels = {
        "expired": "Muddati o'tgan", "soon": f"{expiry_days} kun ichida tugaydi",
        "set": "Sanasi kiritilgan", "none": "Sanasi yo'q",
    }
    if expiry:
        active_filters.append({
            "key": "expiry", "label": f"Yaroqlilik: {expiry_labels.get(expiry, expiry)}",
        })
    if end_from:
        active_filters.append({"key": "end_from", "label": f"Tugash sanasi dan: {end_from}"})
    if end_to:
        active_filters.append({"key": "end_to", "label": f"Tugash sanasi gacha: {end_to}"})
    for item in active_filters:
        item["href"] = "?" + qs(**{item["key"]: None})
    advanced_filters = [item for item in active_filters if item["key"] != "search"]
    # Tez filtrlar: doim ko'rinib turadigan tugmalar — har biri bitta filtrni yoqadi / o'chiradi va qolgan
    # filtrlar bilan birga ishlaydi (masalan «Kam qolgan» + «Yaxshi sotilyapti» — birinchi navbatda nima olib kelinadi).
    quick_filters = [
        {"group": "Qoldiq", "key": "stock", "value": "zero", "label": "Tugagan", "tone": "bad", "count": out_total,
         "title": "Qoldig'i 0 yoki manfiy tovarlar"},
        {"group": "Qoldiq", "key": "stock", "value": "low", "label": "Kam qolgan", "tone": "warn", "count": quick_counts["low"],
         "title": f"Qoldig'i bor, lekin minimal qoldiqdan oshmagan (tovarning o'z chegarasi; bo'lmasa "
                  f"{stock_text(Decimal(str(low_th.piece)))} dona / {stock_text(Decimal(str(low_th.weight)))} kg)"},
        {"group": "Sotuv", "key": "sales", "value": "top", "label": "Yaxshi sotilyapti", "tone": "ok", "count": quick_counts["top"],
         "title": f"So'nggi {sales_days} kunda sotilgan tovarlar — eng ko'p sotilganidan boshlab"},
        {"group": "Sotuv", "key": "sales", "value": "none", "label": "Sotilmayapti", "tone": "mute", "count": quick_counts["unsold"],
         "title": f"Qoldig'i bor, lekin so'nggi {sales_days} kunda birorta ham sotilmagan"},
        {"group": "Muddat", "key": "expiry", "value": "expired", "label": "Muddati o'tgan", "tone": "bad", "count": expired_total,
         "title": "Yaroqlilik muddati o'tgan tovarlar"},
        {"group": "Muddat", "key": "expiry", "value": "soon", "label": "Muddati yaqin", "tone": "warn", "count": quick_counts["soon"],
         "title": f"Yaroqlilik muddati {expiry_days} kun ichida tugaydi"},
        {"group": "Kamchilik", "key": "priced", "value": "no", "label": "Narxi yo'q", "tone": "warn", "count": quick_counts["no_price"],
         "title": "Narx kiritilmagan — kassada ko'rinmaydi"},
        {"group": "Kamchilik", "key": "flag", "value": "no_mxik", "label": "IKPU yo'q", "tone": "warn", "count": no_mxik_total,
         "title": "IKPU (MXIK) kodi yo'q — kassa fiskal chek bera olmaydi"},
        {"group": "Kamchilik", "key": "image", "value": "no", "label": "Rasmi yo'q", "tone": "mute", "count": quick_counts["no_image"],
         "title": "Rasm yuklanmagan tovarlar"},
    ]
    current = {"stock": stock_filter, "sales": sales, "expiry": expiry, "priced": priced, "flag": flag, "image": image}
    for item in quick_filters:
        item["active"] = current.get(item["key"]) == item["value"]
        item["href"] = "?" + qs(**{item["key"]: None if item["active"] else item["value"], "page": None})
    # Tez tugmasi yonib turgan filtr pastda ikkinchi marta chip bo'lib chiqmaydi va «Batafsil filtrlar»ni
    # o'zi ochmaydi — ro'yxat joyida qoladi. Batafsil panel faqat u yerdagina bor filtr yoqilganda ochiladi.
    quick_on = {item["key"] for item in quick_filters if item["active"]}
    filter_chips = [item for item in active_filters if item["key"] not in quick_on]
    advanced_filters = [item for item in filter_chips if item["key"] != "search"]
    sales_periods = [{"days": d, "active": sales_days == d,
                      "href": "?" + qs(sales_days=None if d == 30 else d, page=None)} for d in (7, 30, 90)]

    def _num(n) -> str:
        return f"{int(n):,}".replace(",", " ")
    for item in quick_filters:
        item["count_text"] = _num(item["count"])
    # Guruhlar: har biri o'z qutisida — nima haqida ekani sarlavhasida yozilgan
    group_hints = {"Qoldiq": "omborda qancha bor", "Sotuv": "so'nggi", "Muddat": "yaroqlilik muddati",
                   "Kamchilik": "to'ldirilmagan ma'lumot"}
    quick_groups = []
    for item in quick_filters:
        if not quick_groups or quick_groups[-1]["name"] != item["group"]:
            quick_groups.append({"name": item["group"], "hint": group_hints.get(item["group"], ""), "items": []})
        quick_groups[-1]["items"].append(item)
    # Tozalash: hamma filtr (qidiruv ham) olib tashlanadi; ko'rinish (jadval/karta), saralash va «Muammolilar
    # yuqorida» holati saqlanadi. «Hammasi» tugmasi ham shu manzil.
    clear_href = "?" + qs(search=None, category_id=None, brand_id=None, status=None, flag=None, priced=None, stock=None,
                          warehouse=None, expiry=None, expiry_days=None, end_from=None, end_to=None, sales=None,
                          sales_days=None, image=None, page=None)
    # Tanlov oddiy so'z bilan: «Ko'rsatilmoqda: qoldig'i kam qolgan, so'nggi 30 kunda sotilgan tovarlar»
    explain_parts = {
        ("stock", "zero"): "qoldig'i tugagan", ("stock", "low"): "qoldig'i kam qolgan",
        ("sales", "top"): f"so'nggi {sales_days} kunda sotilgan (ko'p sotilganidan boshlab)",
        ("sales", "none"): f"qoldig'i bor, lekin so'nggi {sales_days} kunda sotilmagan",
        ("expiry", "expired"): "yaroqlilik muddati o'tgan", ("expiry", "soon"): f"muddati {expiry_days} kun ichida tugaydigan",
        ("priced", "no"): "narxi kiritilmagan", ("flag", "no_mxik"): "IKPU kodi yo'q", ("image", "no"): "rasmi yo'q",
    }
    quick_explain = ", ".join(explain_parts[(i["key"], i["value"])] for i in quick_filters if i["active"])
    other_filters = len(active_filters) - len(quick_on)
    pages = max(1, (total + _common.PER_PAGE - 1) // _common.PER_PAGE)
    page_from = (page - 1) * _common.PER_PAGE + 1 if page_products else 0
    page_to = (page - 1) * _common.PER_PAGE + len(page_products) if page_products else 0
    # Ro'yxat pastidagi chiziq: katalogning qancha qismi ko'rsatilgani
    page_progress = min(100.0, round(page_to / total * 100, 2)) if total else 0
    has_next = len(rows) > limit

    from apps.product import gallery as product_gallery
    from apps.product import specs as product_specs
    resp = _render(request, "products.html", user, brands=brands, mxik_total=mxik_total,
                   spec_groups=product_specs.form_fields(), spec_palette=product_specs.PALETTE,
                   palette_hex=product_specs.PALETTE_HEX, image_max=product_gallery.MAX_IMAGES,
                   no_mxik_total=no_mxik_total, partial=partial,
                   products=page_products, has_next=has_next,
                   page=page, pages=pages, page_from=page_from, page_to=page_to,
                   page_progress=page_progress, per_page=_common.PER_PAGE,
                   search=search, categories=categories, category_names=category_names,
                   brand_names=brand_names,
                   category_id=category_id, brand_id=brand_id, status=status,
                   flag=flag, priced=priced, stock_filter=stock_filter, warehouse=warehouse,
                   expiry=expiry, expiry_days=expiry_days, end_from=end_from, end_to=end_to,
                   sales=sales, sales_days=sales_days, image=image, quick_filters=quick_filters,
                   quick_groups=quick_groups, clear_href=clear_href, quick_explain=quick_explain,
                   other_filters=other_filters, catalog_total=_num(active_total + inactive_total), total_text=_num(total),
                   sales_periods=sales_periods, sold_by=sold_by, low_ids=low_ids, pin_applies=pin_applies,
                   gallery_counts=gallery_counts,
                   today=today, pin=pin, attention_by=attention_by,
                   expired_total=expired_total, out_total=out_total,
                   warehouses=warehouses, stock_by=stock_by, stock_labels=stock_labels,
                   price_labels=price_labels, price_titles=price_titles,
                   total=total, active_total=active_total, inactive_total=inactive_total,
                   active_filters=active_filters, active_filter_count=len(active_filters), filter_chips=filter_chips,
                   quick_active_count=len(quick_on),
                   advanced_active=bool(advanced_filters), advanced_filter_count=len(advanced_filters),
                   quick_data=quick_data, expiry_by=expiry_by,
                   # «Kirim» faqat 1C o'chiq kompaniyada (egasining talabi 2026-12-08): 1C bor bo'lsa qoldiq
                   # 1C dan keladi — admin qo'lda kirim qilsa ikki marta hisoblanadi. Partiya (FIFO) ham
                   # faqat 1C o'chiqda ishlaydi — tannarx/yaroqlilik shu sabab bilan birga so'raladi.
                   manual_stock=await _manual_stock_allowed(session, user),
                   # «Kirim» dialogida ta'minotchi (yetkazib beruvchi) tanlanadi — faqat 1C o'chiqda
                   # (qabul = ombor kirimi + ta'minotchiga qarz, egasining talabi 2026-12-09).
                   stock_suppliers=await _stock_suppliers(session, user)
                   if await _manual_stock_allowed(session, user) else [],
                   sort=sort, dir=direction, qs=qs)
    if partial:
        return _list_part_response(resp, count=len(page_products), shown=page_to, has_next=has_next,
                                   page=page, span=span, quick=quick_data)
    return resp

@router.post("/products/suppliers/create")
async def product_supplier_create(
    name: str = Form(...),
    phone_number: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """«Kirim» dialogidan YANGI ta'minotchi (yetkazib beruvchi) yaratish — JSON javob (dialog yopilmaydi).

    Ta'minotchi alohida jadval emas: oddiy mijoz + `is_supplier = True` (mijozlar sahifasidagi bilan
    bir xil qoida). Ism bo'sh bo'lmasin; telefon ixtiyoriy. 1C ga yuborilmaydi (mijoz CRUD'ining
    navbat yo'li — `customer_create` — bu yerda chaqirilmaydi: kirim dialogi tez bo'lsin va 1C xatosi
    uni to'xtatmasin). Egasi keyin mijoz kartasidan to'ldirsa bo'ladi.
    """
    clean = (name or "").strip()
    if not can_write(user):
        return JSONResponse({"error": READONLY_ERR}, status_code=403)
    if not clean:
        return JSONResponse({"error": "Ta'minotchi nomi kerak"}, status_code=400)
    if len(clean) > 255:
        clean = clean[:255]
    customer = Customer(name=clean, phone_number=(phone_number or "").strip()[:50] or None,
                        company_id=_cid(user), is_supplier=True)
    session.add(customer)
    try:
        await session.commit()
    except Exception as e:  # noqa: BLE001 — dialogda aniq sabab ko'rsatiladi
        await session.rollback()
        return JSONResponse({"error": f"Saqlanmadi: {str(e)[:140]}"}, status_code=400)
    await session.refresh(customer)
    return JSONResponse({"id": customer.id, "name": customer.name,
                         "phone": customer.phone_number or ""})

@router.post("/products/{product_id}/stock-in")
async def product_stock_in(
    product_id: int,
    warehouse_id: str = Form(""),
    quantity: str = Form(""),
    cost_price: str = Form(""),
    expiry_date: str = Form(""),
    note: str = Form(""),
    supplier_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Tovar sahifasidan qoldiq kiritish («Kirim») — FAQAT 1C o'chiq kompaniyada.

    Ombor berilmasa — asosiy ombor (bo'lmasa birinchi faol ombor). Oqim `warehouse_adjust` bilan bir xil:
    `apply_stock_change(INCOME)` — partya (FIFO) shu kirimdan boshlanadi (tannarx / yaroqlilik).

    `supplier_id` berilsa — ta'minotchidan QABUL: ombor kirimi + ta'minotchiga qarz BITTA tranzaksiyada
    (`supplier_ledger.receive_from_supplier`, egasining talabi 2026-12-09). Qabul summasi = miqdor × tannarx,
    shuning uchun tannarx MAJBURIY; qarz mijoz balansiga (`customers.balance`, musbat = biz qarzdormiz)
    yoziladi va mijoz kartasidagi «Ta'minotchi hisob-kitobi» blokida ko'rinadi.
    """
    back = f"/products/{product_id}"
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    if not await _manual_stock_allowed(session, user):
        return _redirect(back, err="Qoldiq 1C dan keladi — qo'lda kirim faqat 1C o'chirilgan kompaniyada")
    product = (await session.execute(
        _scope_by_company(select(Product).where(Product.id == product_id, Product.deleted_at.is_(None)),
                          Product, user)
    )).scalar_one_or_none()
    if product is None:
        return _redirect("/products", err="Tovar topilmadi")

    # ---- Ta'minotchidan qabul (ixtiyoriy): ombor kirimi + ta'minotchiga qarz, bitta tranzaksiyada
    if supplier_id.strip().isdigit():
        supplier = (await session.execute(
            _scope_by_company(select(Customer).where(Customer.id == int(supplier_id),
                                                      Customer.deleted_at.is_(None)),
                              Customer, user)
        )).scalar_one_or_none()
        if supplier is None:
            return _redirect(back, err="Ta'minotchi topilmadi")
        try:
            receipt = await supplier_ledger.receive_from_supplier(
                session, customer=supplier, product_id=product_id,
                quantity=_dec(quantity), cost_price=_dec(cost_price) if cost_price.strip() else None,
                warehouse_id=int(warehouse_id) if warehouse_id.strip().isdigit() else None,
                expiry_date=_parse_date(expiry_date), note=note.strip(),
                company_id=_cid(user), username=user.username or "",
            )
            await session.commit()
        except Exception as e:  # noqa: BLE001 — ombor kirimi va qarz birga qaytadi
            await session.rollback()
            return _redirect(back, err=f"Qabul qilinmadi: {str(e)[:150]}")
        return _redirect(back, msg=(
            f"{product.name}: {receipt.quantity:g} qabul qilindi ({receipt.movement_note}) · "
            f"{supplier.name}: {receipt.total:,.0f} so'm qarz".replace(",", " ")))
    # Ombor: berilgani tekshiriladi (kompaniya doirasi), bo'lmasa — asosiy / birinchi
    wq = select(Warehouse).where(Warehouse.deleted_at.is_(None))
    if _cid(user) is not None:
        wq = wq.where(Warehouse.company_id == _cid(user))
    if warehouse_id.strip().isdigit():
        wh = (await session.execute(wq.where(Warehouse.id == int(warehouse_id)))).scalar_one_or_none()
    else:
        wh = (await session.execute(
            wq.order_by(Warehouse.is_main.desc(), Warehouse.id)
        )).scalars().first()
    if wh is None:
        return _redirect(back, err="Ombor topilmadi — avval ombor yarating")
    try:
        delta = _dec(quantity)
        if delta <= 0:
            return _redirect(back, err="Miqdor noldan katta bo'lishi kerak")
        lot_cost, lot_expiry = _lot_details(cost_price, expiry_date)
        # Bayroq yaqinda o'zgargan bo'lishi mumkin (1C yoqilgan/o'chirilgan) — sessiya keshini tozalaymiz,
        # aks holda partiya hisobi eski holat bilan ishlab, partiya ochilmay qolardi (`lots.enabled`).
        from apps.warehouse import lots as lot_svc
        lot_svc.forget_enabled(session)
        await apply_stock_change(
            session,
            product_id=product_id,
            warehouse_id=wh.id,
            delta=delta,
            movement_type=MovementType.INCOME,
            document_type="ADMIN",
            note=note.strip() or f"Admin panel: {user.username}",
            lot_cost=lot_cost,
            lot_expiry=lot_expiry,
        )
        await session.commit()
    except Exception as e:  # noqa: BLE001 — hech narsa yarim holda qolmasin
        await session.rollback()
        return _redirect(back, err=f"Kirim qilinmadi: {str(e)[:140]}")
    return _redirect(back, msg=f"{product.name}: {delta:g} qoldiqqa qo'shildi ({wh.name})")

@router.post("/products/create")
async def product_create(
    request: Request,
    name: str = Form(...),
    external_id: str = Form(""),
    unit: str = Form("dona"),
    vat_rate: str = Form("0"),
    cost_price: str = Form(""),
    barcode: str = Form(""),
    price: str = Form(""),
    category_id: str = Form(""),
    brand_id: str = Form(""),
    sku: str = Form(""),
    mxik_code: str = Form(""),
    package_code: str = Form(""),
    gtin: str = Form(""),
    is_marked: str = Form(""),
    is_weighted: str = Form(""),
    allow_negative: str = Form(""),
    allow_negative_present: str = Form(""),
    specs: str = Form(""),
    description: str = Form(""),
    description_html: str = Form(""),
    models_json: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/products", err=READONLY_ERR)
    from apps.product import specs as product_specs
    from apps.product import models_data as product_models
    from apps.retail_admin import product_dialog
    form_data = await request.form()
    # Fayllar `request.form()` dan o'qiladi, ALOHIDA `File(...)` parametr emas: `UploadFile` parametri bo'lsa
    # MX Agent amallar katalogi bu yo'lni «fayl yuklaydigan» deb tashlab ketardi (katalog `actions.catalog`).
    image_files = [value for key, value in form_data.multi_items()
                   if key == "image_files" and hasattr(value, "read")]
    spec_raw = product_specs.read_form(form_data)
    # `specs` — JSON (MX Agent amali / tashqi chaqiruv): panel formasi 37 ta `spec_*` maydonini bilmasa ham
    # tavsiflarni yubora oladi. Ikkalasi birga kelsa — JSON ustun.
    try:
        extra_specs = product_specs.read_json(specs if isinstance(specs, str) and specs.strip() else None)
    except ValueError as exc:
        return _redirect("/products", err=f"Xususiyat: {exc}")
    if extra_specs is not None:
        spec_raw = {**(spec_raw or {}), **extra_specs}
    try:
        spec_values = product_specs.normalize(spec_raw) if spec_raw is not None else {}
    except ValueError as exc:
        return _redirect("/products", err=f"Xususiyat: {exc}")
    product = Product(
        name=name.strip(),
        external_id=external_id.strip() or None,
        unit=unit.strip() or "dona",
        vat_rate=_dec(vat_rate),
        cost_price=_dec(cost_price) if cost_price.strip() else None,
        category_id=int(category_id) if category_id else None,
        brand_id=int(brand_id) if brand_id else None,
        sku=sku.strip() or None,
        mxik_code=mxik_code.strip() or None,
        package_code=package_code.strip() or None,
        gtin=gtin.strip() or None,
        is_marked=bool(is_marked),
        is_weighted=bool(is_weighted),
        allow_negative=bool(allow_negative),
        company_id=user.company_id,
    )
    product_specs.apply(product, spec_values)
    # To'g'ridan-to'g'ri chaqiruvda (test / ichki kod) FastAPI `Form(...)` standart qiymatlari
    # hal qilinmagan bo'ladi — faqat matnni qabul qilamiz.
    description = description if isinstance(description, str) else ""
    description_html = description_html if isinstance(description_html, str) else ""
    models_json = models_json if isinstance(models_json, str) else ""
    product.description = product_models.clean_text(description) or None
    product.description_html = product_models.sanitize_html(description_html) or None
    try:
        product.models = product_models.normalize_models(models_json, allow_tokens=True) or None
    except ValueError as exc:
        return _redirect("/products", err=f"Modellar: {exc}")
    product.color_swatches = product_specs.clean_swatches(
        product_specs.read_swatches(form_data), product_models.all_colors(product)) or None
    session.add(product)
    image_note = ""
    image_save = None
    try:
        await session.flush()
        if barcode.strip():
            session.add(ProductBarcode(product_id=product.id, barcode=barcode.strip()))
        if price.strip():
            session.add(Price(product_id=product.id, price=_dec(price),
                              company_id=_cid(user)))
        if image_files or product_dialog._has_choice(form_data):
            result = await product_dialog.save(session, tenancy.current_tenant_id(), product, image_files,
                                               form_data, by=user.username or "")
            image_save = result
            if result["errors"]:
                image_note = "Rasm: " + "; ".join(result["errors"])
        # Yangi tovarda modelga biriktirilgan vaqtinchalik `new:<token>` rasmlar haqiqiy id'ga o'tadi
        if product.models:
            product.models = product_models.resolve_image_tokens(
                product.models, (image_save or {}).get("new_ids") or {}) or None
        # Modellardagi `image_ids` faqat mavjud rasmlarga ishora qilsin (yangi tovar, rasm keyin yuklangan)
        await product_models.reconcile_product(session, product)
        _log_product_action(session, user, product,
                            "tovar yaratdi: " + product.name +
                            (f", 1C kod {product.external_id}" if product.external_id else "") +
                            (f", shtrix-kod {barcode.strip()}" if barcode.strip() else "") +
                            (f", narx {price.strip()}" if price.strip() else ""))
        await session.commit()
        if product.mxik_code:  # takliflar shu tanlovdan o'rganadi
            await mxik_learn.remember([(product.name, product.mxik_code)])
    except Exception as e:
        await session.rollback()
        return _redirect("/products", err=f"Xato: {str(e)[:120]}")
    return _redirect("/products", msg=image_note or "Tovar qo'shildi")

@router.get("/products/image-search")
async def product_image_search(
    q: str = "",
    user: User = Depends(get_admin_user),
):
    """Tovar dialogi: rasmni internetdan qidirish (nom yoki shtrix-kod). Faqat nomzodlar — hech narsa saqlanmaydi.
    Tanlangan nomzod `/products/image-preview` orqali ko'rsatiladi va brauzerda faylga aylanib, oddiy
    `image_files` yo'li bilan yuklanadi (yangi tovarda ham ishlaydi — tovar hali yaratilmagan bo'lishi mumkin)."""
    from apps.product import image_search

    if not can_view(user, "products"):
        return JSONResponse({"error": "Ruxsat yo'q"}, status_code=403)
    query = re.sub(r"\s+", " ", (q or "").strip())[:120]
    if len(query) < 2:
        return JSONResponse({"items": [], "hint": "Nom yoki shtrix-kodni kiriting"})
    digits = re.sub(r"\D", "", query)
    barcodes = [digits] if len(digits) >= 8 and digits == re.sub(r"\s", "", query) else []
    try:
        data = await image_search.find("" if barcodes else query, barcodes, tenancy.current_tenant_id())
    except Exception as exc:  # noqa: BLE001 — tarmoq/qidiruv xatosi dialogga matn bo'lib qaytadi
        return JSONResponse({"items": [], "hint": f"Qidiruv ishlamadi: {str(exc)[:80]}"})
    items = [{
        "url": c.get("image_url") or "",
        "thumb": c.get("thumb_url") or c.get("image_url") or "",
        "sig": c.get("sig") or "",
        "title": (c.get("name") or "")[:120],
        "brand": (c.get("brand") or "")[:60],
        "source": (c.get("source_name") or "")[:60],
        "confidence": c.get("confidence") or "",
    } for c in data.get("candidates", []) if c.get("image_url")][:12]
    hint = data.get("hint") or ("Topildi — rasmni bosing, u tovarga qo‘shiladi." if items
                                else "Rasm topilmadi — nomni aniqlashtiring yoki rasmni qo‘lda yuklang.")
    return JSONResponse({"items": items, "hint": hint, "match": data.get("match") or ""})

@router.get("/products/image-preview")
async def product_image_preview(
    url: str = "",
    sig: str = "",
    user: User = Depends(get_admin_user),
):
    """Qidiruv natijasining ko'rinishi — brauzer begona hostga to'g'ridan-to'g'ri murojaat qilmaydi."""
    if not can_view(user, "products"):
        return JSONResponse({"error": "Ruxsat yo'q"}, status_code=403)
    try:
        data, _source = await _remote_image(url, sig)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except HTTPException as exc:
        return JSONResponse({"error": exc.detail}, status_code=exc.status_code)
    return Response(content=data, media_type=_image_mime(data),
                    headers={"Cache-Control": "private, max-age=600", "X-Content-Type-Options": "nosniff"})

@router.get("/products/{product_id}", response_class=HTMLResponse)
async def product_detail(
    product_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    product = await _scoped_product(session, user, product_id)
    if not product:
        return _redirect("/products", err="Tovar topilmadi")
    mxik_ref = None  # Tasnif'dagi yozuv — kod ostida nomini ko'rsatish uchun (bo'lmasa ham sahifa ochiladi)
    if product.mxik_code:
        try:
            mxik_ref = await mxik_service.get_code(control, product.mxik_code)
        except Exception:  # noqa: BLE001
            mxik_ref = None
    categories = (await session.execute(
        _scope_by_company(select(Category).where(Category.deleted_at.is_(None)), Category, user)
        .order_by(Category.name)
    )).scalars().all()
    branches = await _branches_for(session, user)
    brands = (await session.execute(
        _scope_by_company(select(Brand).where(Brand.deleted_at.is_(None)), Brand, user)
        .order_by(Brand.name)
    )).scalars().all()
    stocks = (await session.execute(
        select(Stock, Warehouse.name)
        .join(Warehouse, Warehouse.id == Stock.warehouse_id)
        .where(Stock.product_id == product_id)
    )).all()
    # Tarozi slotlari: faol slotlar Narxlar jadvali uchun (narx ↔ kompaniya),
    # xronologiya esa o'zi jadvaldan o'qiydi (o'chirilganlari ham).
    scale_slots = (await session.execute(
        select(ScaleSlot).where(ScaleSlot.product_id == product_id, ScaleSlot.deleted_at.is_(None))
    )).scalars().all()
    slot_by_company = {s.company_id: s.scale_plu for s in scale_slots}
    slot_by_price: dict[int, int] = {}
    for _prc in product.prices:
        _slot = slot_by_company.get(_prc.company_id) if _prc.company_id is not None else None
        if _slot is None and len(scale_slots) == 1:
            _slot = scale_slots[0].scale_plu
        if _slot:
            slot_by_price[_prc.id] = _slot
    branch_names = {b.id: b.name for b in branches} | await _branch_names_for_prices(session, [product])
    # Yaroqlilik sanalari (filial/kompaniya qatorlari) — kartada ko'rsatish uchun
    expiry_rows = (await session.execute(
        select(ProductExpiry).where(ProductExpiry.product_id == product_id)
        .order_by(ProductExpiry.branch_id.nullsfirst(), ProductExpiry.id)
    )).scalars().all()
    price_view = _price_branch_view(product, branches, branch_names, slot_by_price)
    stock_total = sum((st.quantity for st, _ in stocks), Decimal("0"))
    stock_warehouse_count = len(stocks)
    # To'plam (apps/product/bundles.py): to'plamning tarkibi yoki — oddiy tovarda — qaysi to'plamlar ichida bandligi
    try:
        bundle_view = await product_bundles.admin_view(session, product)
    except Exception:  # noqa: BLE001 — to'plam bo'limi sahifani yiqitmasin
        bundle_view = None
    price_values = [pr.price for pr in product.prices]
    price_count = len(price_values)
    price_min = min(price_values) if price_values else None
    price_max = max(price_values) if price_values else None
    category_name = next((c.name for c in categories if c.id == product.category_id), "")
    brand_name = next((b.name for b in brands if b.id == product.brand_id), "")

    # ---- harakatlar tarixi (apps/retail_admin/product_history.py): davr, ombor, bo'lim, sahifa, Excel
    qp = request.query_params
    today = datetime.now().date()
    date_from_s = qp.get("date_from", "")
    date_to_s = qp.get("date_to", "")
    date_from = _parse_date(date_from_s)
    date_to = _parse_date(date_to_s)
    periods = _sales_periods(today)
    period = next((key for key, _, f, t in periods if key != "all" and f == date_from_s and t == date_to_s), "")
    if not period and not date_from and not date_to:
        period = "all"
    tab = qp.get("tab", "sales")
    if tab not in product_history.TAB_KEYS:
        tab = "sales"
    wh_raw = qp.get("warehouse_id", "")
    wh_id = int(wh_raw) if wh_raw.isdigit() else None
    warehouses = (await session.execute(
        _scope_by_company(select(Warehouse), Warehouse, user).order_by(Warehouse.name)
    )).scalars().all()
    wh_names = {w.id: w.name for w in warehouses} | {st.warehouse_id: wname for st, wname in stocks}

    def scope(q):
        return _scope_sales(q, user)

    if _export_requested(qp):
        export_rows, _ = await product_history.rows(session, tab, product.id, 1, date_from, date_to, wh_id, scope,
                                                    wh_names, branch_names, limit=product_history.EXPORT_LIMIT)
        header, data = product_history.export_table(tab, export_rows)
        return await _xlsx_response(f"tovar_{product.id}_{tab}.xlsx", header, data)
    page = _page(request)
    stats = await product_history.summary(session, product.id, date_from, date_to, wh_id, scope)
    counts = await product_history.counts(session, product.id, date_from, date_to, wh_id, scope)
    hist_rows, has_next = await product_history.rows(session, tab, product.id, page, date_from, date_to, wh_id, scope,
                                                     wh_names, branch_names)
    try:
        tl = await product_history.timeline(session, product, scope, wh_names, branch_names)
    except Exception:  # noqa: BLE001 — xronologiya xatosi sahifani yiqitmasin
        tl = {"events": [], "total": 0, "shown": 0, "group_counts": {}}
    timeline_group_defs = [
        ("all", "Barchasi"), ("sales", "Savdo"), ("stock", "Ombor"),
        ("catalog", "Katalog"), ("admin", "Tahrir"), ("cart", "Savat"),
        ("analysis", "Analiz"), ("other", "Boshqa"),
    ]
    shown_events = tl.get("events", [])
    shown_groups = {}
    for event in shown_events:
        group = event.get("group", "other")
        shown_groups[group] = shown_groups.get(group, 0) + 1
    timeline_groups = []
    for key, label in timeline_group_defs:
        count = len(shown_events) if key == "all" else shown_groups.get(key, 0)
        if count or key == "all":
            timeline_groups.append({"key": key, "label": label, "count": count})
    timeline_events = []
    for event in shown_events:
        timeline_events.append({
            "title": event.get("title", ""),
            "detail": event.get("detail", ""),
            "badge": event.get("badge", ""),
            "badge_class": event.get("badge_class", "b-mute"),
            "group": event.get("group", "other"),
            "kind": event.get("kind", ""),
            "at": event["at"].strftime("%d.%m.%Y %H:%M") if event.get("at") else "—",
            "link": event.get("link", ""),
            "facts": [{"label": str(label), "value": str(value)}
                      for label, value in (event.get("facts") or [])],
        })
    from apps.product import specs as product_specs
    try:
        from apps.nasiya import tags as nasiya_tags
        tags_view = await nasiya_tags.tags_for_product(session, product.id, limit=100)
    except Exception:  # noqa: BLE001 — tamg'alar jadvali hali yo'q bo'lsa ham karta ochilsin
        tags_view = {"rows": [], "total": 0, "shown": 0, "limit": 100}
    return _render(request, "product_detail.html", user,
                   spec_rows=product_specs.summary(product),
                   bundle_view=bundle_view,
                   tags_view=tags_view,
                   p=product, categories=categories, branches=branches,
                   branch_names=branch_names, category_name=category_name, brand_name=brand_name,
                   stock_total=stock_total, stock_warehouse_count=stock_warehouse_count,
                   price_count=price_count, price_min=price_min, price_max=price_max,
                   price_view=price_view, expiry_rows=expiry_rows,
                   brands=brands, stocks=stocks, mxik_ref=mxik_ref,
                   tab=tab, tabs=product_history.TABS, counts=counts, stats=stats, rows=hist_rows,
                   has_next=has_next, page=page, periods=periods, period=period,
                   date_from=date_from_s, date_to=date_to_s, warehouses=warehouses, wh_id=wh_id,
                   timeline=tl, timeline_groups=timeline_groups, timeline_events=timeline_events,
                   slot_by_price=slot_by_price,
                   price_currencies=await _price_currency_codes(session, user),
                   qs=_qs(request))

@router.post("/products/{product_id}/image")
async def product_image_upload(
    product_id: int,
    file: UploadFile = File(...),
    back: str = Form(""),
    next: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Tovar rasmi (tovar kartasi yoki ro'yxatdagi rasm dialogi): server o'zi qayta ishlaydi —
    EXIF to'g'rilash, WEBP siqish, katta (≤1200 px) + thumbnail (300×300). Mijoz ilovasi va kassa uchun."""
    from apps.product import images as product_images

    target = _product_image_target(product_id, back, next)
    if not can_write(user):
        return _redirect(target, err=READONLY_ERR)
    product = await _scoped_product(session, user, product_id)
    if not product:
        return _redirect("/products", err="Tovar topilmadi")
    tid = tenancy.current_tenant_id()
    if tid is None:
        return _redirect(target, err="Kompaniya aniqlanmadi — yuqoridagi menyudan kompaniyani tanlang")
    data = await file.read(product_images.MAX_UPLOAD_BYTES + 1)
    try:
        meta = await product_images.save_product_image(tid, product, data, uploaded_by=user.username)
    except HTTPException as e:
        return _redirect(target, err=f"Rasm: {e.detail}")
    await session.commit()
    return _redirect(target, msg=f"Rasm saqlandi: {meta['width']}×{meta['height']}, {meta['large_kb']} KB + thumbnail {meta['thumb_kb']} KB (WEBP)")

@router.get("/products/{product_id}/image-lookup")
async def product_image_lookup(
    product_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Tovar rasmini internetdan qidirish — faqat nomzodlar ro'yxati, hech narsa saqlanmaydi. Avval shtrix-kodlari
    bo'yicha (Open Food/Beauty/Products Facts); topilmasa yoki shtrix-kod yo'q bo'lsa — NOMI bo'yicha
    (`image_search`, javobda `match="NAME"`, har nomzodda `score`). Admin tanlagan nomzod `POST .../image-from-url`
    bilan qo'yiladi (begona hostdagi rasm uchun nomzoddagi `sig` ham yuboriladi)."""
    from apps.product import image_lookup, image_search

    if not can_view(user, "products"):
        return JSONResponse({"error": "Ruxsat yo'q"}, status_code=403)
    product = await _scoped_product(session, user, product_id)
    if not product:
        return JSONResponse({"error": "Tovar topilmadi"}, status_code=404)
    barcodes = [b.barcode for b in (product.barcodes or []) if b.barcode]
    # Shtrix-kod (mahalliy rasm bazasi → API), topilmasa nom bo'yicha — hammasi `image_search.find` da.
    # Nom bo'yicha topilgani tasdiq talab qiladi: sarlavha mos kelsa ham rasm boshqa tovarniki bo'lishi mumkin.
    return JSONResponse(await image_search.find(product.name or "", barcodes, tenancy.current_tenant_id()))

@router.post("/products/{product_id}/image-from-pool")
async def product_image_from_pool(
    product_id: int,
    pool_id: int = Form(...),
    back: str = Form(""),
    next: str = Form(""),
    extra: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Platformadagi (boshqa kompaniya yuklagan, shu shtrix-kodli) rasmni tovarga qo'yish — fayl nusxasi. Mavjud rasm almashadi;
    `extra=1` — almashtirmaydi, tovarga QO'SHIMCHA rasm bo'lib qo'shiladi (galereya)."""
    from apps.product import gallery as product_gallery
    from apps.product import image_pool

    target = _product_image_target(product_id, back, next)
    if not can_write(user):
        return _redirect(target, err=READONLY_ERR)
    product = await _scoped_product(session, user, product_id)
    if not product:
        return _redirect("/products", err="Tovar topilmadi")
    tid = tenancy.current_tenant_id()
    if tid is None:
        return _redirect(target, err="Kompaniya aniqlanmadi — yuqoridagi menyudan kompaniyani tanlang")
    try:
        if extra:
            _row, files = await image_pool.source_files(pool_id)
            meta = await product_gallery.add_files(session, tid, product, files, by=f"{user.username} (platforma rasmi)")
        else:
            meta = await image_pool.apply(tid, product, pool_id, f"{user.username} (platforma rasmi)")
    except ValueError as e:
        return _redirect(target, err=f"Rasm: {e}")
    except HTTPException as e:
        return _redirect(target, err=f"Rasm: {e.detail}")
    await session.commit()
    if extra:
        return _redirect(target, msg=f"Platformadagi rasm qo'shimcha rasm bo'lib qo'shildi: {meta['width']}×{meta['height']}, {meta['large_kb']} KB (WEBP)")
    return _redirect(target, msg=f"Platformadagi rasm qo'yildi: {meta['width']}×{meta['height']}, {meta['large_kb']} KB (WEBP)")

@router.post("/products/{product_id}/image-from-url")
async def product_image_from_url(
    product_id: int,
    url: str = Form(...),
    back: str = Form(""),
    next: str = Form(""),
    sig: str = Form(""),
    extra: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Qidiruvda topilgan rasmni tovarga qo'yish: ruxsat etilgan manba hostlaridan (Open Food Facts) yoki — nom bo'yicha
    qidiruv nomzodi bo'lsa — server o'zi imzolagan manzildan (`sig`, ixtiyoriy URL qabul qilinmaydi; yuklab olish SSRF
    himoyasi bilan). Keyin oddiy yuklash yo'li (EXIF, WEBP, katta + thumbnail + karta). Mavjud rasm almashadi;
    `extra=1` — almashtirmaydi, tovarga QO'SHIMCHA rasm bo'lib qo'shiladi (galereya)."""
    from apps.product import gallery as product_gallery
    from apps.product import images as product_images

    target = _product_image_target(product_id, back, next)
    if not can_write(user):
        return _redirect(target, err=READONLY_ERR)
    product = await _scoped_product(session, user, product_id)
    if not product:
        return _redirect("/products", err="Tovar topilmadi")
    tid = tenancy.current_tenant_id()
    if tid is None:
        return _redirect(target, err="Kompaniya aniqlanmadi — yuqoridagi menyudan kompaniyani tanlang")
    try:
        # begona/imzosiz manzil `_remote_image` ichida rad etiladi (yagona xavfsiz yo'l)
        data, source = await _remote_image(url, sig)
        if extra:
            meta = await product_gallery.add(session, tid, product, data, by=f"{user.username} (internet)")
        else:
            meta = await product_images.save_product_image(tid, product, data, uploaded_by=f"{user.username} (internet)")
    except ValueError as e:
        return _redirect(target, err=f"Rasm: {e}")
    except HTTPException as e:
        return _redirect(target, err=f"Rasm: {e.detail}")
    await session.commit()
    if extra:
        return _redirect(target, msg=f"Rasm internetdan qo'shimcha rasm bo'lib qo'shildi: {meta['width']}×{meta['height']}, {meta['large_kb']} KB (WEBP) — manba {source}")
    return _redirect(target, msg=f"Rasm internetdan qo'yildi: {meta['width']}×{meta['height']}, {meta['large_kb']} KB (WEBP) — manba {source}")

@router.post("/products/{product_id}/image/delete")
async def product_image_delete(
    product_id: int,
    back: str = Form(""),
    next: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Tovarning asosiy rasmini olib tashlash. Tovarda qo'shimcha rasmlar bo'lsa (galereya) birinchisi asosiy bo'ladi."""
    from apps.product import gallery as product_gallery

    target = _product_image_target(product_id, back, next)
    if not can_write(user):
        return _redirect(target, err=READONLY_ERR)
    product = await _scoped_product(session, user, product_id)
    if not product:
        return _redirect("/products", err="Tovar topilmadi")
    tid = tenancy.current_tenant_id()
    if tid is None:
        return _redirect(target, err="Kompaniya aniqlanmadi")
    try:
        had = await product_gallery.remove_main(session, tid, product)
    except HTTPException as e:
        return _redirect(target, err=f"Rasm: {e.detail}")
    if not had and product.image_updated_at is None:
        return _redirect(target, err="Tovarda rasm yo'q edi")
    await session.commit()
    if product.image_updated_at is not None:
        return _redirect(target, msg="Rasm olib tashlandi — keyingi rasm asosiy bo'ldi")
    return _redirect(target, msg="Rasm olib tashlandi")

@router.get("/products/{product_id}/images.json")
async def product_images_json(
    product_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Dialog uchun tovar rasmlari: asosiy + galereya (id, thumb) va rang bog'lanishi."""
    from apps.product import gallery

    product = await _scoped_product(session, user, product_id)
    if not product:
        return JSONResponse({"error": "Tovar topilmadi"}, status_code=404)
    state = await gallery.state(session, tenancy.current_tenant_id(), product)
    return JSONResponse({"items": state["items"], "colors": product.image_colors or {},
                         "max": state["max"], "count": state["count"], "can_add": state["can_add"]})

@router.get("/products/{product_id}/specs.json")
async def product_specs_json(
    product_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Tahrirlash oynasi uchun tovar tavsiflari (o'lcham, material, kafolat …)."""
    product = await _scoped_product(session, user, product_id)
    if not product:
        return JSONResponse({"error": "Tovar topilmadi"}, status_code=404)
    from apps.product import specs as product_specs
    from apps.product import models_data as product_models
    return JSONResponse({"specs": product_specs.as_dict(product),
                         "color_swatches": product.color_swatches or {},
                         "description": product.description or "",
                         "description_html": product.description_html or "",
                         "models": product_models.normalize_models(product.models)})

@router.post("/products/{product_id}/update")
async def product_update(
    product_id: int,
    request: Request = None,          # forma maydonlari (tavsiflar) — to'g'ridan-to'g'ri chaqiruvda bo'lmasligi mumkin
    name: str = Form(...),
    unit: str = Form("dona"),
    vat_rate: str = Form("0"),
    cost_price: str = Form(""),
    min_stock: str = Form(""),
    min_stock_field: str = Form(""),
    category_id: str = Form(""),
    brand_id: str = Form(""),
    sku: str = Form(""),
    mxik_code: str = Form(""),
    package_code: str = Form(""),
    gtin: str = Form(""),
    is_marked: str = Form(""),
    is_weighted: str = Form(""),
    is_active: str = Form(""),
    allow_negative: str = Form(""),
    allow_negative_present: str = Form(""),
    labels: str = Form(""),
    labels_field: str = Form(""),
    specs: str = Form(""),
    description: str = Form(""),
    description_html: str = Form(""),
    desc_present: str = Form(""),
    models_json: str = Form(""),
    models_present: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        if not can_edit_mxik(user):
            return _redirect(f"/products/{product_id}", err=READONLY_ERR)
        # Omborchi: faqat IKPU (MXIK) va fiskal o'ram kodi — formadagi qolgan maydonlar e'tiborga olinmaydi
        product = await _scoped_product(session, user, product_id)
        if not product:
            return _redirect("/products", err="Tovar topilmadi")
        old_mxik = product.mxik_code
        product.mxik_code = mxik_code.strip() or None
        product.package_code = package_code.strip() or None
        product.updated_at = datetime.now()
        if product.mxik_code != old_mxik:
            _log_product_action(session, user, product,
                                f"IKPU (MXIK) kodi: {product.mxik_code or '—'} (o'ram: {product.package_code or '—'})")
        await session.commit()
        for bc in product.barcodes:
            await cache_delete(barcode_cache_key(bc.barcode))
        if product.mxik_code and product.mxik_code != old_mxik:
            await mxik_learn.remember([(product.name, product.mxik_code)])
        return _redirect(f"/products/{product_id}", msg="IKPU (MXIK) kodi saqlandi")
    product = await _scoped_product(session, user, product_id)
    if not product:
        return _redirect("/products", err="Tovar topilmadi")
    before = {
        "Nomi": product.name, "Birlik": product.unit, "QQS": product.vat_rate,
        "Tannarx": product.cost_price, "Min. qoldiq": product.min_stock,
        "Kategoriya": product.category_id, "Brend": product.brand_id, "SKU": product.sku,
        "IKPU (MXIK)": product.mxik_code, "O'ram kodi": product.package_code, "GTIN": product.gtin,
        "Aktiv": bool(product.is_active), "Tarozili": bool(product.is_weighted),
        "Markirovkali": bool(product.is_marked), "Qoldiqsiz sotish": bool(product.allow_negative),
        "Yorliqlar": list(product.labels or []),
    }
    product.name = name.strip()
    product.unit = unit.strip() or "dona"
    product.vat_rate = _dec(vat_rate)
    # Tannarx: bo'sh — olib tashlanadi (foyda hisobiga kirmaydi).
    product.cost_price = _dec(cost_price) if cost_price.strip() else None
    # Minimal qoldiq («tugayotgan» chegarasi): bo'sh — umumiy chegara; maydonsiz eski forma — tegilmaydi
    # (forma maydon borligini yashirin `min_stock_field=1` bilan bildiradi).
    if min_stock_field == "1":
        try:
            ms = _dec(min_stock) if min_stock.strip() else None
        except Exception:  # noto'g'ri yozilgan son — avvalgisi qoladi
            ms = product.min_stock
        product.min_stock = ms if ms is None or ms >= 0 else product.min_stock
    product.category_id = int(category_id) if category_id else None
    product.brand_id = int(brand_id) if brand_id else None
    product.sku = sku.strip() or None
    old_mxik = product.mxik_code
    product.mxik_code = mxik_code.strip() or None
    product.package_code = package_code.strip() or None
    product.gtin = gtin.strip() or None
    product.is_marked = bool(is_marked)
    product.is_weighted = bool(is_weighted)
    product.is_active = bool(is_active)
    # Qoldiqsiz sotishga ruxsat: forma maydon borligini yashirin `allow_negative_present=1` bilan bildiradi —
    # maydonsiz eski forma (masalan MX Agent) bayroqni bilmasa, uni o'chirib yubormaydi.
    if allow_negative_present == "1":
        product.allow_negative = bool(allow_negative)
    if labels_field == "1":   # mijoz ilovasi yorliqlari (vergul bilan); maydonsiz eski forma — tegilmaydi
        from apps.customer.promo_pricing import clean_labels
        product.labels = clean_labels([x for x in labels.split(",")]) or None
    # Tovar tavsiflari (o'lcham, material, kafolat…): forma maydonlarni bilmasa (eski forma) — tegilmaydi
    from apps.product import specs as product_specs
    from apps.product import models_data as product_models
    from apps.retail_admin import product_dialog
    form_data = await request.form() if request is not None else {}
    image_files = [value for key, value in form_data.multi_items()
                   if key == "image_files" and hasattr(value, "read")] if form_data else []
    image_note = ""
    image_save = None
    if request is not None and (image_files or product_dialog._has_choice(form_data)):
        try:
            result = await product_dialog.save(session, tenancy.current_tenant_id(), product, image_files,
                                               form_data, by=user.username or "")
            image_save = result
            if result["errors"]:
                image_note = "Rasm: " + "; ".join(result["errors"])
        except HTTPException as exc:
            return _redirect(f"/products/{product_id}", err=f"Rasm: {exc.detail}")
    spec_raw = product_specs.read_form(form_data) if request is not None else None
    try:
        extra_specs = product_specs.read_json(specs if isinstance(specs, str) and specs.strip() else None)
    except ValueError as exc:
        return _redirect(f"/products/{product_id}", err=f"Xususiyat: {exc}")
    if extra_specs is not None:                     # JSON (`specs`) — panel maydonlarini bilmaydigan chaqiruvchi uchun
        spec_raw = {**(spec_raw or {}), **extra_specs}
    if spec_raw is not None:
        try:
            spec_values = product_specs.normalize(spec_raw)
        except ValueError as exc:
            return _redirect(f"/products/{product_id}", err=f"Xususiyat: {exc}")
        product_specs.apply(product, spec_values)
    # Tavsiflar va modellar (2026-12-12): maydonsiz eski forma ularni O'CHIRMAYDI (yashirin `*_present`).
    description = description if isinstance(description, str) else ""
    description_html = description_html if isinstance(description_html, str) else ""
    models_json = models_json if isinstance(models_json, str) else ""
    if desc_present == "1":
        product.description = product_models.clean_text(description) or None
        product.description_html = product_models.sanitize_html(description_html) or None
    if models_present == "1":
        try:
            product.models = product_models.normalize_models(models_json, allow_tokens=True) or None
        except ValueError as exc:
            return _redirect(f"/products/{product_id}", err=f"Modellar: {exc}")
    if spec_raw is not None:
        raw_sw = product_specs.read_swatches(form_data)
        if raw_sw is not None:                    # yangi ranglarning HEX'i (tovar + model ranglari uchun)
            product.color_swatches = product_specs.clean_swatches(
                raw_sw, product_models.all_colors(product)) or None
    # Yangi yuklangan faylga bog'langan vaqtinchalik tokenlar haqiqiy galereya id'siga o'tadi
    if product.models:
        product.models = product_models.resolve_image_tokens(
            product.models, (image_save or {}).get("new_ids") or {}) or None
    # Model `image_ids` — faqat haqiqiy galereya rasmlari (o'chirilgan/o'zgargan id tashlanadi)
    await product_models.reconcile_product(session, product)
    after = {
        "Nomi": product.name, "Birlik": product.unit, "QQS": product.vat_rate,
        "Tannarx": product.cost_price, "Min. qoldiq": product.min_stock,
        "Kategoriya": product.category_id, "Brend": product.brand_id, "SKU": product.sku,
        "IKPU (MXIK)": product.mxik_code, "O'ram kodi": product.package_code, "GTIN": product.gtin,
        "Aktiv": bool(product.is_active), "Tarozili": bool(product.is_weighted),
        "Markirovkali": bool(product.is_marked), "Qoldiqsiz sotish": bool(product.allow_negative),
        "Yorliqlar": list(product.labels or []),
    }
    changed = [k for k in before if before[k] != after[k]]
    if changed:
        _log_product_action(session, user, product, "tahrirladi: " + ", ".join(changed))
    await session.commit()
    for bc in product.barcodes:
        await cache_delete(barcode_cache_key(bc.barcode))
    if product.mxik_code and product.mxik_code != old_mxik:  # takliflar shu tanlovdan o'rganadi
        await mxik_learn.remember([(product.name, product.mxik_code)])
    return _redirect(f"/products/{product_id}", msg=image_note or "Saqlandi")

@router.post("/products/{product_id}/mxik")
async def product_set_mxik(
    product_id: int,
    mxik_code: str = Form(""),
    package_code: str = Form(""),
    next: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Ro'yxatdagi «IKPU yo'q» dialogi: tovarga IKPU (MXIK) kodi (17 raqam) va ixtiyoriy fiskal o'ram kodi —
    qidirib yoki takliflardan tanlab; sahifa filtrlari bilan ro'yxatga qaytadi. Omborchi ham yozadi."""
    back = _back_to_products(next)
    if not can_edit_mxik(user):
        return _redirect(back, err=READONLY_ERR)
    product = await _scoped_product(session, user, product_id)
    if not product:
        return _redirect(back, err="Tovar topilmadi")
    code = mxik_code.strip()
    if not code:
        return _redirect(back, err=f"«{product.name}»: IKPU (MXIK) kodi kiritilmadi")
    if not re.fullmatch(r"\d{17}", code):
        return _redirect(back, err=f"«{product.name}»: IKPU (MXIK) kodi 17 ta raqam bo'lishi kerak")
    old_mxik = product.mxik_code
    product.mxik_code = code
    if package_code.strip():
        product.package_code = package_code.strip()
    product.updated_at = datetime.now()
    _log_product_action(session, user, product, f"IKPU (MXIK) kodi: {code}")
    await session.commit()
    for bc in product.barcodes:
        await cache_delete(barcode_cache_key(bc.barcode))
    if code != old_mxik:
        await mxik_learn.remember([(product.name, code)])
    return _redirect(back, msg=f"«{product.name}»: IKPU kodi saqlandi ({code})")

@router.post("/products/{product_id}/barcode")
async def product_add_barcode(
    product_id: int,
    barcode: str = Form(...),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect(f"/products/{product_id}", err=READONLY_ERR)
    product = await _scoped_product(session, user, product_id)
    if not product:
        return _redirect("/products", err="Tovar topilmadi")
    exists = (await session.execute(
        select(ProductBarcode).where(ProductBarcode.barcode == barcode.strip())
    )).scalar_one_or_none()
    if exists:
        return _redirect(f"/products/{product_id}", err="Bu shtrix-kod band")
    session.add(ProductBarcode(product_id=product_id, barcode=barcode.strip()))
    product.updated_at = datetime.now()
    _log_product_action(session, user, product, f"shtrix-kod qo'shdi: {barcode.strip()}")
    await session.commit()
    return _redirect(f"/products/{product_id}", msg="Shtrix-kod qo'shildi")

@router.post("/products/{product_id}/price")
async def product_set_price(
    request: Request,
    product_id: int,
    price: str = Form(""),
    branch_id: str = Form(""),
    scale_plu: str = Form(""),
    production_date: str = Form(""),
    end_date: str = Form(""),
    currency: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect(f"/products/{product_id}", err=READONLY_ERR)
    product = await _scoped_product(session, user, product_id)
    if not product:
        return _redirect("/products", err="Tovar topilmadi")
    form = await request.form()
    clear_expiry = bool(form.get("clear_expiry"))
    prod_raw = str(form.get("production_date", "") or "").strip()
    end_raw = str(form.get("end_date", "") or "").strip()
    expiry_set = bool(prod_raw or end_raw)
    if not price.strip() and not scale_plu.strip() and not expiry_set and not clear_expiry:
        return _redirect(f"/products/{product_id}", err="Narx, tarozi sloti yoki yaroqlilik sanasini kiriting")
    new_prod = new_end = None
    if expiry_set:
        try:
            new_prod = date.fromisoformat(prod_raw) if prod_raw else None
            new_end = date.fromisoformat(end_raw) if end_raw else None
        except ValueError:
            return _redirect(f"/products/{product_id}",
                             err="Sana noto'g'ri — YYYY-MM-DD ko'rinishida kiriting")
        if new_prod and new_end and new_end < new_prod:
            return _redirect(f"/products/{product_id}",
                             err="Tugash sanasi ishlab chiqarilgan sanadan oldin bo'lmasligi kerak")
    bid = int(branch_id) if branch_id else None
    # Narx egasi: filial narxida filial kompaniyasi, aks holda admin kompaniyasi
    price_cid = _cid(user)
    if bid is not None:
        branch_row = (await session.execute(
            select(Branch).where(Branch.id == bid))).scalar_one_or_none()
        if branch_row is not None and branch_row.company_id is not None:
            price_cid = branch_row.company_id
    query = select(Price).where(Price.product_id == product_id)
    if bid is None:
        query = query.where(
            Price.branch_id.is_(None),
            Price.company_id.is_(None) if price_cid is None
            else Price.company_id == price_cid,
        )
    else:
        query = query.where(Price.branch_id == bid)
    converted = None
    if price.strip():
        # Valyutadagi narx (docs/MULTI_CURRENCY.md 11): formada `currency` — USD, EUR …; bo'sh / UZS — so'm (avvalgidek).
        # Kurs yuklanmagan bo'lsa narx yozilmaydi.
        from apps.currency import prices as price_currency
        try:
            converted = await price_currency.convert(
                price_currency.RateBook(session), company_id=price_cid, branch_id=bid, currency=currency,
                amount=_dec(price))
        except price_currency.PriceCurrencyError as e:
            return _redirect(f"/products/{product_id}", err=f"Narx saqlanmadi: {e}")
        row = (await session.execute(query)).scalar_one_or_none()
        if row is None:
            row = Price(product_id=product_id, branch_id=bid, price=_dec(price), company_id=price_cid)
            session.add(row)
        price_currency.apply(row, converted, price=_dec(price))
    # Tarozi sloti — kompaniya bo'yicha (bo'sh satr = tegilmaydi, 0 = bo'shatish)
    if scale_plu.strip():
        if price_cid is None:
            return _redirect(f"/products/{product_id}", err="Tarozi sloti uchun kompaniya kerak")
        raw = scale_plu.strip()
        if not raw.isdigit() or int(raw) > SCALE_PLU_MAX:
            return _redirect(f"/products/{product_id}", err=f"Tarozi sloti 1–{SCALE_PLU_MAX} oralig'ida bo'lishi kerak")
        slot_result = UpsertResult()
        await apply_scale_slots(session, {(price_cid, product_id): (int(raw) or None)},
                                slot_result, datetime.now())
        if slot_result.errors:
            await session.rollback()
            return _redirect(f"/products/{product_id}", err=f"Slot band: {slot_result.errors[0]}")
    # Yaroqlilik sanalari — tanlangan filial yoki kompaniya qatoriga (narx kabi)
    if expiry_set or clear_expiry:
        exp_company = price_cid if bid is not None else _cid(user)
        exp_q = select(ProductExpiry).where(ProductExpiry.product_id == product_id)
        if bid is not None:
            exp_q = exp_q.where(ProductExpiry.branch_id == bid)
        elif exp_company is not None:
            exp_q = exp_q.where(ProductExpiry.branch_id.is_(None),
                                ProductExpiry.company_id == exp_company)
        else:
            exp_q = exp_q.where(ProductExpiry.branch_id.is_(None),
                                ProductExpiry.company_id.is_(None))
        exp_row = (await session.execute(exp_q)).scalar_one_or_none()
        if clear_expiry:
            if exp_row is not None:
                await session.delete(exp_row)
        elif exp_row is not None:
            exp_row.production_date = new_prod
            exp_row.end_date = new_end
            exp_row.updated_at = datetime.now()
        else:
            session.add(ProductExpiry(product_id=product_id, branch_id=bid, company_id=exp_company,
                                      production_date=new_prod, end_date=new_end))
    product.updated_at = datetime.now()
    act_bits = []
    if converted is not None:
        act_bits.append(f"narx {price_currency.label(converted.price_cur, converted.currency)} "
                        f"(= {_money(converted.price)} so'm, kurs {price_currency.money.trim(converted.rate)})")
    elif price.strip():
        act_bits.append(f"narx {price.strip()} so'm")
    if scale_plu.strip():
        act_bits.append(f"tarozi sloti {scale_plu.strip()}")
    if clear_expiry:
        act_bits.append("yaroqlilik sanalari o'chirildi")
    elif expiry_set:
        act_bits.append(
            f"yaroqlilik ({'filial #' + str(bid) if bid is not None else 'kompaniya'}): "
            f"{(new_prod.isoformat() if new_prod else '—')} → {(new_end.isoformat() if new_end else '—')}")
    if act_bits:
        _log_product_action(session, user, product,
                            "o'rnatdi: " + ", ".join(act_bits) +
                            (f" — filial #{bid}" if bid is not None else " — umumiy"))
    await session.commit()
    for bc in product.barcodes:
        await cache_delete(barcode_cache_key(bc.barcode))
    return _redirect(f"/products/{product_id}", msg="Saqlandi")

@router.post("/products/{product_id}/delete")
async def product_delete(
    product_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/products", err=READONLY_ERR)
    product = await _scoped_product(session, user, product_id)
    if not product:
        return _redirect("/products", err="Tovar topilmadi")
    product.deleted_at = datetime.now()
    _log_product_action(session, user, product, "tovarni o'chirdi (soft-delete)")
    await session.commit()
    for bc in product.barcodes:
        await cache_delete(barcode_cache_key(bc.barcode))
    return _redirect("/products", msg="Tovar o'chirildi (soft)")

__all__ = ['products_import_template', 'products_import_apply', 'products_import_stream', 'products_import_mxik', 'products_mxik_fill_page', 'products_mxik_fill_apply', 'mxik_learn_now', 'mxik_suggest_json', 'mxik_search_json', 'products_search_json', 'products_page', 'product_supplier_create', 'product_stock_in', 'product_create', 'product_image_search', 'product_image_preview', 'product_detail', 'product_image_upload', 'product_image_lookup', 'product_image_from_pool', 'product_image_from_url', 'product_image_delete', 'product_images_json', 'product_specs_json', 'product_update', 'product_set_mxik', 'product_add_barcode', 'product_set_price', 'product_delete']
