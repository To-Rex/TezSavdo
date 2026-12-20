"""Retail admin — Xodimlar va superadminlar (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/superadmins", response_class=HTMLResponse)
async def superadmins_page(
    request: Request,
    user: User = Depends(get_admin_user),
):
    """Markaziy SUPERADMIN hisoblari. Ko'rish — har bir markaziy superadmin; boshqarish — faqat asosiy superadmin."""
    from apps.superadmin import policy

    if not _central_sa(user):
        return _redirect("/", err="Bu bo'lim faqat markaziy SUPERADMIN uchun")
    qp = request.query_params
    q = qp.get("q", "").strip()
    status_filter = qp.get("status", "").strip()
    async with tenancy.control_session() as cs:
        all_users = (await cs.execute(
            select(tenancy.ControlUser).order_by(tenancy.ControlUser.is_owner.desc(), tenancy.ControlUser.id)
        )).scalars().all()
    total = len(all_users)
    active = sum(1 for u in all_users if (u.user_status or "ACTIVE") == "ACTIVE")
    blocked = sum(1 for u in all_users if u.user_status == "BLOCKED")
    users = all_users
    if status_filter in ("ACTIVE", "BLOCKED"):
        users = [u for u in users if (u.user_status or "ACTIVE") == status_filter]
    if q:
        needle = q.casefold()
        users = [u for u in users if needle in " ".join(filter(None, [
            u.username, u.email, u.first_name, u.last_name,
        ])).casefold()]
    owner_id = await tenancy.owner_superadmin_id()
    owner = next((u for u in all_users if u.id == owner_id), None)
    for u in all_users:                       # egasi hozirgina belgilangan bo'lishi mumkin — sahifa bazaga mos
        u.is_owner = u.id == owner_id
    from apps.user import avatar as user_avatar
    sections = [(key, name) for key, name in SECTIONS.items() if key not in ("home", "ai")]
    return _render(request, "superadmins.html", user,
                   superadmins=users, total=total, active_count=active,
                   blocked_count=blocked, q=q, status_filter=status_filter,
                   am_owner=owner_id == user.id, owner=owner,
                   avatars={u.id: user_avatar.superadmin_url(u.id, getattr(u, "avatar_updated_at", None))
                            for u in all_users},
                   summaries={u.id: _sa_summary(u) for u in all_users},
                   restricted_count=sum(1 for u in all_users if not u.is_owner and _sa_summary(u)["restricted"]),
                   perm_keys=policy.KEYS, perm_sections=sections,
                   perms_json={u.id: (u.permissions if isinstance(u.permissions, dict) else {}) for u in all_users})

@router.post("/superadmins/create")
async def superadmin_create(
    username: str = Form(...),
    email: str = Form(""),
    first_name: str = Form(""),
    last_name: str = Form(""),
    password: str = Form(...),
    user_status: str = Form("ACTIVE"),
    user: User = Depends(get_admin_user),
):
    denied = await _owner_only(user)
    if denied is not None:
        return denied
    username = username.strip()
    email_v = email.strip() or None
    if not username:
        return _redirect("/superadmins", err="Username bo'sh bo'lmasligi kerak")
    if len(password) < 6:
        return _redirect("/superadmins", err="Parol kamida 6 belgi bo'lsin")
    status = user_status if user_status in ("ACTIVE", "BLOCKED") else "ACTIVE"
    async with tenancy.control_session() as cs:
        conflict = await _superadmin_conflict(cs, username, email_v)
        if conflict:
            return _redirect("/superadmins", err=conflict)
        cu = tenancy.ControlUser(
            username=username, email=email_v,
            password=get_password_hash(password),
            first_name=first_name.strip() or None,
            last_name=last_name.strip() or None,
            user_status=status,
        )
        cs.add(cu)
        try:
            await cs.commit()
        except IntegrityError:
            await cs.rollback()
            return _redirect("/superadmins", err="Username yoki email band")
    return _redirect("/superadmins", msg="Superadmin qo'shildi")

@router.post("/superadmins/{superadmin_id}/update")
async def superadmin_update(
    superadmin_id: int,
    username: str = Form(...),
    email: str = Form(""),
    first_name: str = Form(""),
    last_name: str = Form(""),
    password: str = Form(""),
    user_status: str = Form("ACTIVE"),
    user: User = Depends(get_admin_user),
):
    """Tahrirlash: egasi — har kimni (o'zini bloklay olmaydi); boshqa superadmin — faqat o'zini (holatsiz)."""
    if not _central_sa(user):
        return _redirect("/", err="Bu amal faqat markaziy SUPERADMIN uchun")
    owner_view = await tenancy.owner_superadmin_id() == user.id
    if not owner_view and superadmin_id != user.id:
        return _redirect("/superadmins", err="Boshqa superadminni faqat asosiy superadmin tahrirlaydi")
    username = username.strip()
    email_v = email.strip() or None
    if not username:
        return _redirect("/superadmins", err="Username bo'sh bo'lmasligi kerak")
    if password and len(password) < 6:
        return _redirect("/superadmins", err="Yangi parol kamida 6 belgi bo'lsin")
    async with tenancy.control_session() as cs:
        target = (await cs.execute(
            select(tenancy.ControlUser).where(tenancy.ControlUser.id == superadmin_id)
        )).scalar_one_or_none()
        if target is None:
            return _redirect("/superadmins", err="Superadmin topilmadi")
        if owner_view and target.id == user.id and user_status == "BLOCKED":
            return _redirect("/superadmins", err="O'z hisobingizni bloklab bo'lmaydi")
        conflict = await _superadmin_conflict(cs, username, email_v, exclude_id=target.id)
        if conflict:
            return _redirect("/superadmins", err=conflict)
        target.username = username
        target.email = email_v
        target.first_name = first_name.strip() or None
        target.last_name = last_name.strip() or None
        if owner_view and user_status in ("ACTIVE", "BLOCKED") and not target.is_owner:
            target.user_status = user_status
        if password:
            target.password = get_password_hash(password)
        try:
            await cs.commit()
        except IntegrityError:
            await cs.rollback()
            return _redirect("/superadmins", err="Username yoki email band")
    return _redirect("/superadmins", msg="Superadmin yangilandi")

@router.post("/superadmins/{superadmin_id}/toggle-status")
async def superadmin_toggle_status(
    superadmin_id: int,
    user: User = Depends(get_admin_user),
):
    denied = await _owner_only(user)
    if denied is not None:
        return denied
    if superadmin_id == user.id:
        return _redirect("/superadmins", err="O'z hisobingiz holatini o'zgartirib bo'lmaydi")
    async with tenancy.control_session() as cs:
        target = (await cs.execute(
            select(tenancy.ControlUser).where(tenancy.ControlUser.id == superadmin_id)
        )).scalar_one_or_none()
        if target is None:
            return _redirect("/superadmins", err="Superadmin topilmadi")
        if target.is_owner:
            return _redirect("/superadmins", err="Asosiy superadminni bloklab bo'lmaydi")
        target.user_status = "ACTIVE" if target.user_status == "BLOCKED" else "BLOCKED"
        await cs.commit()
        state = "faollashtirildi" if target.user_status == "ACTIVE" else "bloklandi"
    return _redirect("/superadmins", msg=f"Superadmin {state}")

@router.post("/superadmins/{superadmin_id}/permissions")
async def superadmin_permissions(
    superadmin_id: int,
    request: Request,
    user: User = Depends(get_admin_user),
):
    """Ruxsatlar (JSON): `{"ai": bool, "ai_write": bool, …, "sections": {bo'lim: "off"|"ro"}}` — faqat egasi, egasining
    o'ziga emas. Yozilmagan kalit — standart (ruxsat)."""
    from apps.superadmin import policy

    if not _central_sa(user) or await tenancy.owner_superadmin_id() != user.id:
        return JSONResponse({"error": "Ruxsatlarni faqat asosiy superadmin o'zgartiradi"}, status_code=403)
    try:
        data = await request.json()
    except Exception:  # noqa: BLE001
        data = {}
    if not isinstance(data, dict):
        data = {}
    clean: dict = {}
    for key in policy.KEY_SET:
        if key in data:
            clean[key] = bool(data[key])
    sections = data.get("sections") if isinstance(data.get("sections"), dict) else {}
    clean_sections = {k: v for k, v in sections.items()
                      if k in SECTIONS and k not in policy.NEVER_LOCKED and k != "ai" and v in policy.SECTION_MODES}
    if clean_sections:
        clean["sections"] = clean_sections
    # bog'liqlik: MX Agent o'chiq — tahrir ham yo'q; MCP o'chiq — MCP orqali yozish ham yo'q
    if clean.get("ai") is False:
        clean["ai_write"] = clean["ai_sql_write"] = False
    if clean.get("mcp") is False:
        clean["mcp_write"] = False
    async with tenancy.control_session() as cs:
        target = (await cs.execute(
            select(tenancy.ControlUser).where(tenancy.ControlUser.id == superadmin_id))).scalar_one_or_none()
        if target is None:
            return JSONResponse({"error": "Superadmin topilmadi"}, status_code=404)
        if target.is_owner:
            return JSONResponse({"error": "Asosiy superadminni cheklab bo'lmaydi"}, status_code=400)
        target.permissions = clean or None
        await cs.commit()
    logger.info("superadmin ruxsatlari o'zgardi: %s (kim: %s)", target.username, user.username)
    return JSONResponse({"ok": True, "permissions": clean, "summary": _sa_summary(target),
                         "message": f"{target.username}: ruxsatlar saqlandi"})

@router.post("/superadmins/{superadmin_id}/make-owner")
async def superadmin_make_owner(
    superadmin_id: int,
    password: str = Form(""),
    user: User = Depends(get_admin_user),
):
    """Egalikni boshqa superadminga topshirish — faqat egasi, o'z paroli bilan tasdiqlab (qaytarib bo'lmaydi: endi
    yangi egasi boshqaradi)."""
    from config.security import verify_password

    denied = await _owner_only(user)
    if denied is not None:
        return denied
    async with tenancy.control_session() as cs:
        me = (await cs.execute(select(tenancy.ControlUser).where(tenancy.ControlUser.id == user.id))).scalar_one()
        if not password or not verify_password(password, me.password):
            return _redirect("/superadmins", err="Parol noto'g'ri — egalik topshirilmadi")
        target = (await cs.execute(
            select(tenancy.ControlUser).where(tenancy.ControlUser.id == superadmin_id))).scalar_one_or_none()
        if target is None or target.id == me.id:
            return _redirect("/superadmins", err="Superadmin topilmadi")
        if (target.user_status or "ACTIVE") != "ACTIVE":
            return _redirect("/superadmins", err="Bloklangan hisobga egalik topshirilmaydi")
        me.is_owner, target.is_owner = False, True
        target.permissions = None                      # yangi egasi — cheklovsiz
        await cs.commit()
    logger.warning("asosiy superadmin almashdi: %s -> %s", user.username, target.username)
    return _redirect("/superadmins", msg=f"Asosiy superadmin endi: {target.username}")

@router.get("/users", response_class=HTMLResponse)
async def users_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    qp = request.query_params
    role_filter = qp.get("role", "")
    status_filter = qp.get("status", "")
    main_filter = qp.get("main", "")
    discount_filter = qp.get("discount", "")
    sell_filter = qp.get("sell", "")
    company_filter = qp.get("company", "")
    branch_filter = qp.get("branch", "")
    q = qp.get("q", "").strip()

    order_by, sort, direction = _sorting(request, {
        "id": User.id,
        "username": User.username,
        "email": User.email,
        "role": User.user_type,
        "company": User.company_id,
        "status": User.user_status,
        "created": User.created_at,
    }, "id")

    query = select(User).order_by(order_by)
    if _cid(user) is not None:
        query = query.where(User.company_id == _cid(user))
    elif company_filter:
        # SUPERADMIN uchun kompaniya filtri ("none" — kompaniyasizlar)
        if company_filter == "none":
            query = query.where(User.company_id.is_(None))
        elif company_filter.isdigit():
            query = query.where(User.company_id == int(company_filter))
    if branch_filter:
        if branch_filter == "none":
            query = query.where(User.branch_id.is_(None))
        elif branch_filter.isdigit():
            query = query.where(User.branch_id == int(branch_filter))
    if role_filter:
        query = query.where(User.user_type == role_filter)
    if main_filter == "1":
        query = query.where(User.is_main_cashier.is_(True))
    elif main_filter == "0":
        query = query.where(User.is_main_cashier.is_(False))
    if discount_filter == "1":
        query = query.where(User.can_discount.is_(True))
    elif discount_filter == "0":
        query = query.where(User.can_discount.is_(False))
    if sell_filter == "1":
        query = query.where(User.can_sell.is_(True))
    elif sell_filter == "0":
        query = query.where(User.can_sell.is_(False))
    if status_filter:
        query = query.where(User.user_status == status_filter)
    if q:
        query = query.where(
            User.username.ilike(f"%{q}%")
            | User.email.ilike(f"%{q}%")
            | User.first_name.ilike(f"%{q}%")
            | User.last_name.ilike(f"%{q}%")
            | User.phone_number.ilike(f"%{q}%")
        )

    branches = await _branches_for(session, user)
    companies = []
    if is_superadmin(user):
        companies = (await session.execute(select(Company).order_by(Company.name))).scalars().all()
    company_names = dict((await session.execute(select(Company.id, Company.name))).all())
    branch_names = dict((await session.execute(select(Branch.id, Branch.name))).all())
    tenant_companies = await _company_choices(session, user)

    if _export_requested(qp):
        rows = (await session.execute(query.limit(5000))).scalars().all()
        return await _xlsx_response(
            "users.xlsx",
            ["ID", "Username", "Email", "Ism", "Familiya", "Telefon", "Rol",
             "Holat", "Kompaniya", "Filial", "1C kodi", "Yaratilgan"],
            [[u.id, u.username, u.email or "", u.first_name or "", u.last_name or "",
              u.phone_number or "", u.user_type.value,
              u.user_status.value if u.user_status else "",
              company_names.get(u.company_id, ""), branch_names.get(u.branch_id, ""),
              u.user_1c_id or "",
              u.created_at.strftime("%d.%m.%Y %H:%M") if u.created_at else ""]
             for u in rows],
        )

    users = (await session.execute(query.limit(300))).scalars().all()
    roles = SUPERADMIN_CREATABLE_ROLES if is_superadmin(user) else ADMIN_CREATABLE_ROLES
    all_roles = role_order({u.user_type.value for u in users} | set(roles))
    managers = await _managers_for(session, user)
    warehouses = await _warehouses_for_admin(session, user)
    uw_links = await _user_warehouse_links(session, [u.id for u in users])
    uw_ids, uw_default, uw_text = _uw_view(uw_links, warehouses)
    # Ro'yxatdagi «filial» belgisi ostida ochiladigan ro'yxat: user_id → [(ombor nomi, asosiymi)] — asosiysi birinchi
    wh_names = {w.id: w.name for w in warehouses}
    uw_list = {uid: [(wh_names.get(r.warehouse_id, f"#{r.warehouse_id}"), bool(r.is_default)) for r in rows]
               for uid, rows in uw_links.items()}
    staff_faces = await _staff_faces(session, [u.id for u in users])
    from apps.user import avatar as user_avatar
    avatars = {u.id: user_avatar.user_url(u.id, getattr(u, "avatar_updated_at", None)) for u in users}
    return _render(request, "users.html", user, main_filter=main_filter, discount_filter=discount_filter, sell_filter=sell_filter,
                   staff_faces=staff_faces,
                   avatars=avatars,
                   users=users, branches=branches, companies=companies,
                   tenant_companies=tenant_companies,
                   warehouses=warehouses, uw_ids=uw_ids, uw_default=uw_default, uw_text=uw_text, uw_list=uw_list,
                   company_names=company_names, branch_names=branch_names,
                   roles=roles, managers=managers, role_labels=ROLE_LABELS,
                   all_roles=all_roles, role_filter=role_filter,
                   status_filter=status_filter, company_filter=company_filter,
                   branch_filter=branch_filter, q=q,
                   sort=sort, dir=direction, qs=_qs(request))

@router.get("/users/suggest-username")
async def users_suggest_username(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """«Yangi foydalanuvchi» dialogi uchun: ism/familiyadan bo'sh login takliflari
    va yozilgan loginning band/bo'shligi (JSON). Hech narsa yozilmaydi.
    SUPERADMIN boshqa kompaniyani tanlagan bo'lsa — o'sha kompaniya bazasi bo'yicha."""
    qp = request.query_params
    first, last = qp.get("first", ""), qp.get("last", "")
    check = qp.get("username", "").strip()
    cid, target_tid, err = await _company_target(session, user, qp.get("company_id", ""))
    if err:
        return JSONResponse({"suggestions": [], "check": None, "error": err})

    async def compute(sess: AsyncSession) -> dict:
        out: dict = {"suggestions": await _username_suggestions(sess, first, last), "check": None}
        if check:
            reason = await _username_taken(sess, check)
            out["check"] = {"username": check, "taken": reason is not None, "reason": reason}
        return out

    if target_tid is not None:
        async with tenancy.tenant_session(target_tid) as ts:
            return JSONResponse(await compute(ts))
    return JSONResponse(await compute(session))

@router.post("/users/create")
async def user_create(
    username: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    user_type: str = Form(...),
    branch_id: str = Form(""),
    company_id: str = Form(""),
    first_name: str = Form(""),
    last_name: str = Form(""),
    phone_number: str = Form(""),
    manager_id: str = Form(""),
    user_1c_id: str = Form(""),
    user_1c_login: str = Form(""),
    is_main_cashier: str = Form(""),
    can_discount: str = Form(""),
    can_sell: str = Form(""),
    sell_present: str = Form(""),
    # App Store / Play Market — BITTA sozlama (egasining talabi 2026-12-09). Yoqilsa kassada
    # «Sozlamalar → To'liq kirish» ko'rsatilmaydi. Eski `appstore`/`playmarket` maydonlari ham
    # qabul qilinadi (eski forma) — ikkalasidan biri `1` bo'lsa sozlama yoqiladi.
    app_market: str = Form(""),
    appstore: str = Form(""),
    playmarket: str = Form(""),
    apps_present: str = Form(""),
    user_1c_password: str = Form(""),
    warehouse_ids: list[str] = Form([]),
    default_warehouse_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/users", err=READONLY_ERR)
    allowed = SUPERADMIN_CREATABLE_ROLES if is_superadmin(user) else ADMIN_CREATABLE_ROLES
    if user_type not in allowed:
        return _redirect("/users", err=f"Bu rolni yaratish huquqingiz yo'q: {user_type}")
    if len(password) < 6:
        return _redirect("/users", err="Parol kamida 6 belgi bo'lsin")
    cid, target_tid, err = await _company_target(session, user, company_id)
    if err:
        return _redirect("/users", err=err)
    if target_tid is not None:
        # SUPERADMIN boshqa kompaniyani tanladi — foydalanuvchi O'SHA kompaniya
        # bazasida ochiladi; filial/manager ham o'sha bazadan bo'lishi shart
        label = _tenant_label(target_tid)
        async with tenancy.tenant_session(target_tid) as ts:
            b_id = int(branch_id) if branch_id.isdigit() else None
            if b_id is not None and (await ts.execute(
                    select(Branch.id).where(Branch.id == b_id))).scalar_one_or_none() is None:
                return _redirect("/users", err=f"Tanlangan filial «{label}» kompaniyasida yo'q — kompaniyani tanlagach filialni qayta tanlang")
            m_id = int(manager_id) if manager_id.isdigit() else None
            if m_id is not None and (await ts.execute(
                    select(User.id).where(User.id == m_id))).scalar_one_or_none() is None:
                return _redirect("/users", err=f"Tanlangan manager «{label}» kompaniyasida yo'q")
            taken = await _login_available(ts, username, email, target_tid)
            if taken:
                return _redirect("/users", err=taken)
            new_user = User(
                username=username.strip(),
                email=email.strip(),
                password=get_password_hash(password),
                user_type=UserType(user_type),
                user_status=UserStatus.ACTIVE,
                company_id=cid,
                branch_id=b_id,
                first_name=first_name.strip() or None,
                last_name=last_name.strip() or None,
                phone_number=phone_number.strip() or None,
                manager_id=m_id,
                user_1c_id=int(user_1c_id) if user_1c_id.isdigit() else None,
                user_1c_login=user_1c_login.strip() or None,
                user_1c_password=user_1c_password.strip() or None,
                app_market=app_market == "1" or appstore == "1" or playmarket == "1",
            )
            ts.add(new_user)
            try:
                await ts.flush()
                uw_err = await _save_user_warehouses(ts, new_user, warehouse_ids, default_warehouse_id)
                if uw_err:
                    await ts.rollback()
                    await tenancy.release_login(username, target_tid)
                    return _redirect("/users", err=uw_err)
                await ts.commit()
            except Exception as e:  # noqa: BLE001
                await ts.rollback()
                await tenancy.release_login(username, target_tid)
                return _redirect("/users", err=f"Xato (username/email band?): {str(e)[:100]}")
            await tenancy.index_user(username, email, target_tid, new_user.id)
        return _redirect_to_tenant(
            "/users", target_tid,
            msg=f"Foydalanuvchi «{username.strip()}» «{label}» kompaniyasida yaratildi — siz shu kompaniyaga o'tdingiz")
    own_tid = tenancy.effective_tenant_id()
    taken = await _login_available(session, username, email, own_tid)
    if taken:
        return _redirect("/users", err=taken)
    new_user = User(
        username=username.strip(),
        email=email.strip(),
        password=get_password_hash(password),
        user_type=UserType(user_type),
        user_status=UserStatus.ACTIVE,
        company_id=cid,
        branch_id=int(branch_id) if branch_id else None,
        first_name=first_name.strip() or None,
        last_name=last_name.strip() or None,
        phone_number=phone_number.strip() or None,
        manager_id=int(manager_id) if manager_id else None,
        user_1c_id=int(user_1c_id) if user_1c_id.isdigit() else None,
        user_1c_login=user_1c_login.strip() or None,
        user_1c_password=user_1c_password.strip() or None,
    )
    new_user.is_main_cashier = is_main_cashier == "1"
    new_user.can_discount = can_discount == "1"
    # App Store / Play Market — BITTA sozlama: `app_market` yoki eski ikki maydondan biri
    new_user.app_market = app_market == "1" or appstore == "1" or playmarket == "1"
    # Sotish huquqi — standart HA; faqat shu ulagichni yuborgan forma o'chira oladi (eski forma / MX Agent —
    # maydonni bilmaydi, yangi xodim baribir sota oladi)
    new_user.can_sell = (can_sell == "1") if sell_present == "1" else True
    session.add(new_user)
    try:
        await session.flush()
        uw_err = await _save_user_warehouses(session, new_user, warehouse_ids, default_warehouse_id)
        if uw_err:
            await session.rollback()
            await tenancy.release_login(username, own_tid)
            return _redirect("/users", err=uw_err)
        await session.commit()
    except Exception as e:
        await session.rollback()
        await tenancy.release_login(username, own_tid)
        return _redirect("/users", err=f"Xato (username/email band?): {str(e)[:100]}")
    if own_tid is not None:
        await tenancy.index_user(username, email, own_tid, new_user.id)
    return _redirect("/users", msg="Foydalanuvchi yaratildi")

@router.post("/users/{user_id}/toggle-status")
async def user_toggle_status(
    user_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/users", err=READONLY_ERR)
    target = await _managed_user(session, user, user_id)
    if not target:
        return _redirect("/users", err="Bu foydalanuvchini boshqarish huquqingiz yo'q")
    target.user_status = (
        UserStatus.BLOCKED if target.user_status == UserStatus.ACTIVE else UserStatus.ACTIVE
    )
    await session.commit()
    await invalidate_user_caches(target)
    return _redirect("/users", msg="Holat o'zgartirildi")

@router.post("/users/{user_id}/reset-password")
async def user_reset_password(
    user_id: int,
    password: str = Form(...),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/users", err=READONLY_ERR)
    if len(password) < 6:
        return _redirect("/users", err="Parol kamida 6 belgi bo'lsin")
    target = await _managed_user(session, user, user_id)
    if not target:
        return _redirect("/users", err="Bu foydalanuvchini boshqarish huquqingiz yo'q")
    target.password = get_password_hash(password)
    await session.commit()
    await invalidate_user_caches(target)
    return _redirect("/users", msg="Parol yangilandi")

__all__ = ['superadmins_page', 'superadmin_create', 'superadmin_update', 'superadmin_toggle_status', 'superadmin_permissions', 'superadmin_make_owner', 'users_page', 'users_suggest_username', 'user_create', 'user_toggle_status', 'user_reset_password']
