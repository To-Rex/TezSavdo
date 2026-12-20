"""Retail admin — Filiallar (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/branches", response_class=HTMLResponse)
async def branches_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    qp = request.query_params
    q = qp.get("q", "").strip()
    company_filter = qp.get("company", "")

    order_by, sort, direction = _sorting(request, {
        "id": Branch.id, "name": Branch.name,
        "external_id": Branch.external_id, "company": Branch.company_id,
    }, "id", "asc")

    query = select(Branch).order_by(order_by)
    if _cid(user) is not None:
        query = query.where(Branch.company_id == _cid(user))
    elif company_filter:
        if company_filter == "none":
            query = query.where(Branch.company_id.is_(None))
        elif company_filter.isdigit():
            query = query.where(Branch.company_id == int(company_filter))
    if q:
        query = query.where(Branch.name.ilike(f"%{q}%") | Branch.external_id.ilike(f"%{q}%"))

    branches = (await session.execute(query)).scalars().all()
    companies = []
    if is_superadmin(user):
        companies = (await session.execute(select(Company).order_by(Company.name))).scalars().all()
    company_names = dict((await session.execute(select(Company.id, Company.name))).all())
    tenant_companies = await _company_choices(session, user)

    if _export_requested(qp):
        return await _xlsx_response(
            "branches.xlsx", ["ID", "Nomi", "1C kodi", "Kompaniya"],
            [[b.id, b.name, b.external_id or "", company_names.get(b.company_id, "")]
             for b in branches],
        )

    # «Yangi mijozni do'konda tasdiqlash» belgisi (markaziy qoida, `apps/customer/signup_confirm.py`)
    from apps.customer import signup_confirm
    confirm_tid = tenancy.current_tenant_id()
    confirm_rules = await signup_confirm.rules_of(confirm_tid)

    # Valyutada savdo — kompaniya darajasi: holat HAMMA filialdan (qidiruv / filtr ro'yxatni qisqartirgan bo'lsa ham)
    live = [b for b in await _branches_for(session, user) if b.deleted_at is None]
    currency_ready = await _branches_currency_ready(session, {b.id: b for b in [*branches, *live]}.values())
    currency_all = {"total": len(live), "on": sum(1 for b in live if b.currency_sale_enabled),
                    "ready": sum(1 for b in live if currency_ready.get(b.id))}

    return _render(request, "branches.html", user,
                   branches=branches, companies=companies, company_names=company_names,
                   tenant_companies=tenant_companies,
                   confirm_rules=confirm_rules, confirm_ready=confirm_tid is not None,
                   currency_ready=currency_ready, currency_all=currency_all,
                   q=q, company_filter=company_filter, sort=sort, dir=direction,
                   qs=_qs(request))

@router.post("/branches/create")
async def branch_create(
    name: str = Form(...),
    external_id: str = Form(""),
    company_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/branches", err=READONLY_ERR)
    cid, target_tid, err = await _company_target(session, user, company_id)
    if err:
        return _redirect("/branches", err=err)
    ext = _norm_code(external_id) or None
    if target_tid is not None:
        # SUPERADMIN boshqa kompaniyani tanladi — filial O'SHA kompaniya bazasiga yoziladi
        async with tenancy.tenant_session(target_tid) as ts:
            if ext and (await ts.execute(
                    select(Branch).where(Branch.external_id == ext))).scalar_one_or_none():
                return _redirect("/branches", err=f"1C kodi '{ext}' «{_tenant_label(target_tid)}» da allaqachon band")
            nb = Branch(name=name.strip(), external_id=ext, company_id=cid)
            ts.add(nb)
            await ts.flush()
            ts.add(PosStation(name="Kassa 1", branch_id=nb.id))
            await ts.commit()
        return _redirect_to_tenant(
            "/branches", target_tid,
            msg=f"Filial «{name.strip()}» «{_tenant_label(target_tid)}» kompaniyasiga qo'shildi — siz shu kompaniyaga o'tdingiz")
    if ext and (await session.execute(
            select(Branch).where(Branch.external_id == ext))).scalar_one_or_none():
        return _redirect("/branches", err=f"1C kodi '{ext}' allaqachon band")
    nb = Branch(name=name.strip(), external_id=ext, company_id=cid)
    session.add(nb)
    await session.flush()
    session.add(PosStation(name="Kassa 1", branch_id=nb.id))
    await session.commit()
    return _redirect("/branches", msg="Filial qo'shildi (sotuv nuqtasi «Kassa 1» bilan)")

@router.get("/branches/{branch_id}/reset", response_class=HTMLResponse)
async def branch_reset_page(
    branch_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Filialni tozalash — avval nima o'chishini ko'rsatadi, tasdiq so'raydi."""
    if not is_superadmin(user):
        return _redirect("/branches", err="Filialni tozalash faqat SUPERADMIN uchun")
    branch = (await session.execute(select(Branch).where(Branch.id == branch_id))).scalar_one_or_none()
    if not branch:
        return _redirect("/branches", err="Filial topilmadi")
    preview = await preview_branch_reset(session, branch_id)
    company = None
    if branch.company_id:
        company = (await session.execute(
            select(Company).where(Company.id == branch.company_id))).scalar_one_or_none()
    return _render(request, "branch_reset.html", user,
                   branch=branch, company=company, preview=preview,
                   scopes=branch_reset.SCOPES, scope_labels=branch_reset.SCOPE_LABELS,
                   backup_ok=company_reset.backup_available())

@router.post("/branches/{branch_id}/reset")
async def branch_reset_apply(
    branch_id: int,
    scope: list[str] = Form([]),
    confirm_name: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Tozalashning o'zi — tanlangan doiralar bo'yicha. Faqat SUPERADMIN, filial
    nomi qo'lda yozilib tasdiqlanganda. pg_dump bo'lsa avval bazaning nusxasi;
    keyin bitta tranzaksiya; natija sync_logs ga yoziladi."""
    if not is_superadmin(user):
        return _redirect("/branches", err="Filialni tozalash faqat SUPERADMIN uchun")
    branch = (await session.execute(select(Branch).where(Branch.id == branch_id))).scalar_one_or_none()
    if not branch:
        return _redirect("/branches", err="Filial topilmadi")
    scopes = branch_reset.normalize_scopes(scope)
    if not scopes:
        return _redirect(f"/branches/{branch_id}/reset", err="Tozalash doirasi tanlanmagan")
    if confirm_name.strip() != (branch.name or "").strip():
        return _redirect(f"/branches/{branch_id}/reset",
                         err="Tasdiqlash uchun filial nomi aynan yozilishi kerak")
    backup = None
    tenant_id = tenancy.current_tenant_id()
    if tenant_id is not None:
        t = await tenancy.get_tenant(tenant_id)
        if t is not None:
            try:
                backup = await company_reset.dump_tenant_database(t)
            except Exception as e:  # noqa: BLE001 — nusxa olinmasa tozalash BOSHLANMAYDI
                return _redirect(f"/branches/{branch_id}/reset",
                                 err=f"Zaxira nusxa olinmadi, tozalash bekor: {str(e)[:150]}")
    labels = ", ".join(branch_reset.SCOPE_LABELS[x] for x in branch_reset.SCOPES if x in scopes)
    try:
        before = await reset_branch(session, branch_id, scopes,
                                    actor=user.username, branch_name=branch.name)
        session.add(SyncLog(
            entity_type="BRANCH_RESET",
            entity_id=str(branch_id),
            direction=SyncDirection.FROM_1C,
            status="DONE",
            message=(
                f"{user.username} filialni tozaladi [{labels}]: sotuv={before.sales}, "
                f"qaytarish={before.returns}, qoldiqqa qaytdi={before.restore_units:g}, "
                f"hisobdan chiqarish={before.write_offs} (qoldiqqa {before.write_off_units:g}), "
                f"qarz harakati={before.branch_debts}, "
                f"narx={before.prices}, qoldiq={before.stocks}, harakat={before.movements}, "
                f"aksiya={before.promotions}, etiketka={before.label_requests}, "
                f"oshxona buyurtmasi={before.kitchen_orders}, sotuvdan uzilgan hisob={before.kitchen_linked_orders}, "
                f"bonus harakati={before.bonus_transactions}, 1C navbati={before.pending_sync}"
                + (f"; nusxa: {os.path.basename(backup)}" if backup else "; nusxa olinmadi (pg_dump yo'q)")
            ),
            company_id=branch.company_id,
        ))
        await session.commit()
    except Exception as e:  # noqa: BLE001 — hech narsa yarim holda qolmasin
        await session.rollback()
        return _redirect(f"/branches/{branch_id}/reset", err=f"Tozalash bekor qilindi: {str(e)[:150]}")
    parts = []
    if "sales" in scopes:
        parts.append(f"{before.sales} sotuv (qoldiqqa {before.restore_units:g} qaytdi)")
    if "write_offs" in scopes:
        parts.append(f"{before.write_offs} hisobdan chiqarish (qoldiqqa {before.write_off_units:g} qaytdi)")
    if "debts" in scopes:
        parts.append(f"{before.branch_debts} qarz harakati")
    if "stocks" in scopes:
        parts.append(f"{before.stocks} qoldiq qatori")
    if "prices" in scopes:
        parts.append(f"{before.prices} narx")
    if "promotions" in scopes:
        parts.append(f"{before.promotions} aksiya")
    if "labels" in scopes:
        parts.append(f"{before.label_requests} etiketka so'rovi")
    return _redirect(
        "/branches",
        msg=(f"«{branch.name}» tozalandi [{labels}]: " + ", ".join(parts) + " o'chirildi."
             + (f" Nusxa: {os.path.basename(backup)}." if backup else "")
             + " Kassalarda «yangilash» bosilsin."),
    )

@router.get("/branches/{branch_id}/restock", response_class=HTMLResponse)
async def branch_restock_page(
    branch_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Avval tozalangan sotuvlar qoldig'ini zaxira nusxadan qaytarish — nusxa
    tanlanadi, nima tiklanishi ko'rsatiladi, tasdiq so'raladi."""
    if not is_superadmin(user):
        return _redirect("/branches", err="Qoldiqni qaytarish faqat SUPERADMIN uchun")
    branch = (await session.execute(select(Branch).where(Branch.id == branch_id))).scalar_one_or_none()
    if not branch:
        return _redirect("/branches", err="Filial topilmadi")
    tenant_id = tenancy.current_tenant_id() or branch.company_id
    dumps = await branch_restock.list_dumps(tenant_id)
    chosen = request.query_params.get("dump", "").strip()
    preview = None
    err = None
    if chosen:
        try:
            preview = await branch_restock.preview_restock(session, branch_id, chosen, tenant_id)
        except Exception as e:  # noqa: BLE001 — nusxa o'qilmadi: sahifada sabab
            err = str(e)[:200]
    return _render(request, "branch_restock.html", user,
                   branch=branch, dumps=dumps, chosen=chosen, preview=preview, preview_err=err,
                   restore_ok=branch_restock.pg_tools.find_tool("pg_restore") is not None)

@router.post("/branches/{branch_id}/restock")
async def branch_restock_apply(
    branch_id: int,
    dump: str = Form(""),
    confirm_name: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Tiklashning o'zi: nusxadagi, bazada yo'q sotuv harakatlarining teskarisi
    qoldiqqa; har tovar×ombor uchun ADJUSTMENT yozuvi; bir nusxa bir filialga bir marta."""
    if not is_superadmin(user):
        return _redirect("/branches", err="Qoldiqni qaytarish faqat SUPERADMIN uchun")
    branch = (await session.execute(select(Branch).where(Branch.id == branch_id))).scalar_one_or_none()
    if not branch:
        return _redirect("/branches", err="Filial topilmadi")
    tenant_id = tenancy.current_tenant_id() or branch.company_id
    dump = dump.strip()
    if not branch_restock.valid_name(dump, tenant_id):
        return _redirect(f"/branches/{branch_id}/restock", err="Nusxa tanlanmagan yoki nomi noto'g'ri")
    if confirm_name.strip() != (branch.name or "").strip():
        return _redirect(f"/branches/{branch_id}/restock?dump={dump}",
                         err="Tasdiqlash uchun filial nomi aynan yozilishi kerak")
    try:
        preview = await branch_restock.preview_restock(session, branch_id, dump, tenant_id)
        rows = await branch_restock.apply_restock(session, branch_id, preview)
        session.add(SyncLog(
            entity_type="BRANCH_RESTOCK",
            entity_id=str(branch_id),
            direction=SyncDirection.FROM_1C,
            status="DONE",
            message=(f"{user.username} tozalangan sotuvlar qoldig'ini qaytardi: nusxa={dump}, "
                     f"harakat={preview.missing_rows}, tovar qatori={rows}, jami={preview.total_units:g}"),
            company_id=branch.company_id,
        ))
        await session.commit()
    except Exception as e:  # noqa: BLE001 — hech narsa yarim holda qolmasin
        await session.rollback()
        return _redirect(f"/branches/{branch_id}/restock?dump={dump}", err=f"Qaytarish bekor qilindi: {str(e)[:150]}")
    return _redirect(
        "/branches",
        msg=(f"«{branch.name}»: {preview.missing_rows} ta o'chirilgan sotuv harakati bo'yicha {rows} tovar qatoriga "
             f"jami {preview.total_units:g} qoldiq qaytarildi (nusxa: {dump}). Kassalarda «yangilash» bosilsin."),
    )

@router.post("/branches/{branch_id}/update")
async def branch_update(
    branch_id: int,
    name: str = Form(...),
    external_id: str = Form(""),
    company_id: str = Form(""),
    fiscal_base_url: str = Form(""),
    fiscal_token: str = Form(""),
    fiscal_port: str = Form(""),
    fiscal_company_name: str = Form(""),
    fiscal_inn: str = Form(""),
    fiscal_address: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/branches", err=READONLY_ERR)
    branch = (await session.execute(select(Branch).where(Branch.id == branch_id))).scalar_one_or_none()
    if not branch:
        return _redirect("/branches", err="Filial topilmadi")
    if not _company_ok(user, branch.company_id):
        return _redirect("/branches", err=SCOPE_ERR)
    ext = _norm_code(external_id) or None
    if ext and (await session.execute(
            select(Branch).where(Branch.external_id == ext, Branch.id != branch_id)
    )).scalar_one_or_none():
        return _redirect("/branches", err=f"1C kodi '{ext}' allaqachon band")
    # Kompaniyani almashtirish — faqat SUPERADMIN uchun (kompaniyali admin
    # o'z doirasidan tashqariga filial ko'chira olmaydi)
    if is_superadmin(user):
        new_cid = int(company_id) if company_id.strip() else None
        if new_cid is not None:
            company = (await session.execute(
                select(Company).where(Company.id == new_cid)
            )).scalar_one_or_none()
            if company is None:
                if new_cid in tenancy.cached_tenants():
                    return _redirect("/branches", err=(
                        f"Filialni «{_tenant_label(new_cid)}» kompaniyasiga ko'chirib bo'lmaydi: "
                        "u alohida bazada. Yangi filialni o'sha kompaniyada yarating."))
                return _redirect("/branches", err="Kompaniya topilmadi")
        branch.company_id = new_cid

    branch.name = name.strip()
    branch.external_id = ext
    # Fiskal modul sozlamalari — kassa dasturi profil so'rovida oladi.
    # Bo'sh yuborilgani «yo'q» degani (null), integratsiya o'chiq qoladi.
    branch.fiscal_base_url = fiscal_base_url.strip() or None
    branch.fiscal_token = fiscal_token.strip() or None
    branch.fiscal_port = fiscal_port.strip() or None
    branch.fiscal_company_name = fiscal_company_name.strip() or None
    branch.fiscal_inn = fiscal_inn.strip() or None
    branch.fiscal_address = fiscal_address.strip() or None
    await session.commit()
    return _redirect("/branches", msg="Saqlandi")

@router.post("/branches/{branch_id}/location")
async def branch_location(
    branch_id: int,
    latitude: str = Form(""),
    longitude: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Filial joylashuvi — xarita dialogidan tanlangan nuqta (ikkalasi bo'sh — olib tashlash).
    Mijoz ilovasi `/mobile/companies/{id}/branches` da oladi; kassa profilida ham ko'rinadi."""
    if not can_write(user):
        return _redirect("/branches", err=READONLY_ERR)
    branch = (await session.execute(select(Branch).where(Branch.id == branch_id))).scalar_one_or_none()
    if not branch:
        return _redirect("/branches", err="Filial topilmadi")
    if not _company_ok(user, branch.company_id):
        return _redirect("/branches", err=SCOPE_ERR)
    lat_raw, lng_raw = latitude.strip().replace(",", "."), longitude.strip().replace(",", ".")
    if not lat_raw and not lng_raw:
        branch.latitude = branch.longitude = None
        await session.commit()
        await invalidate_branch_sessions(session, branch.id)
        return _redirect("/branches", msg=f"«{branch.name}» joylashuvi olib tashlandi")
    try:
        lat, lng = Decimal(lat_raw), Decimal(lng_raw)
    except (InvalidOperation, ValueError):
        return _redirect("/branches", err="Koordinata noto'g'ri — xaritadan nuqta tanlang")
    if not (-90 <= lat <= 90) or not (-180 <= lng <= 180):
        return _redirect("/branches", err="Koordinata diapazondan tashqarida (kenglik ±90, uzunlik ±180)")
    branch.latitude = lat.quantize(Decimal("0.0000001"))
    branch.longitude = lng.quantize(Decimal("0.0000001"))
    await session.commit()
    await invalidate_branch_sessions(session, branch.id)
    return _redirect("/branches", msg=f"«{branch.name}» joylashuvi saqlandi: {branch.latitude}, {branch.longitude}")

@router.post("/branches/{branch_id}/block")
async def branch_block(
    branch_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Filialni bloklash: shu filial foydalanuvchilari (kassa, MXManager,
    admin panel) tizimga kira olmaydi. Filial ma'lumotlari o'chmaydi."""
    if not can_write(user):
        return _redirect("/branches", err=READONLY_ERR)
    branch = (await session.execute(select(Branch).where(Branch.id == branch_id))).scalar_one_or_none()
    if branch is None or not _company_ok(user, branch.company_id):
        return _redirect("/branches", err="Filial topilmadi")
    if not is_superadmin(user) and user.branch_id == branch_id:
        return _redirect("/branches", err="O'z filialingizni bloklay olmaysiz")
    branch.is_blocked = True
    branch.blocked_at = datetime.now()
    branch.blocked_by = user.username[:255]
    await session.commit()
    await invalidate_branch_sessions(session, branch_id, tenancy.current_tenant_id() or branch.company_id or 0)
    return _redirect("/branches", msg=f"Filial bloklandi: {branch.name}")

@router.post("/branches/{branch_id}/unblock")
async def branch_unblock(
    branch_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Filial blokini ochish."""
    if not can_write(user):
        return _redirect("/branches", err=READONLY_ERR)
    branch = (await session.execute(select(Branch).where(Branch.id == branch_id))).scalar_one_or_none()
    if branch is None or not _company_ok(user, branch.company_id):
        return _redirect("/branches", err="Filial topilmadi")
    branch.is_blocked = False
    branch.blocked_at = None
    branch.blocked_by = None
    await session.commit()
    await invalidate_branch_sessions(session, branch_id, tenancy.current_tenant_id() or branch.company_id or 0)
    return _redirect("/branches", msg=f"Filial bloki ochildi: {branch.name}")

__all__ = ['branches_page', 'branch_create', 'branch_reset_page', 'branch_reset_apply', 'branch_restock_page', 'branch_restock_apply', 'branch_update', 'branch_location', 'branch_block', 'branch_unblock']
