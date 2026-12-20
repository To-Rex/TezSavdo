"""Retail admin — Xodim kartasi, tahrir va filial bog‘lash (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/users/{user_id}", response_class=HTMLResponse)
async def user_detail(
    user_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    target = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not target or (_cid(user) is not None and target.company_id != _cid(user)):
        return _redirect("/users", err="Foydalanuvchi topilmadi")
    branches = await _branches_for(session, user)
    companies = []
    if is_superadmin(user):
        companies = (await session.execute(select(Company).order_by(Company.name))).scalars().all()
    company_names = dict((await session.execute(select(Company.id, Company.name))).all())
    managers = await _managers_for(session, user, target.company_id if is_superadmin(user) else None)
    locations = (await session.execute(
        select(Location).where(Location.user_id == user_id)
        .order_by(Location.id.desc()).limit(50)
    )).scalars().all()
    manager = None
    if target.manager_id:
        manager = (await session.execute(
            select(User).where(User.id == target.manager_id))).scalar_one_or_none()
    editable = can_write(user) and (
        is_superadmin(user)
        or target.id == user.id
        or (target.company_id == user.company_id
            and target.user_type.value in ADMIN_CREATABLE_ROLES)
    )
    warehouses = await _warehouses_for_admin(session, user)
    uw_links = (await _user_warehouse_links(session, [target.id])).get(target.id, [])
    uw_selected = {uw.warehouse_id for uw in uw_links}
    uw_default_id = next((uw.warehouse_id for uw in uw_links if uw.is_default), None)
    uw_text = _uw_view({target.id: uw_links}, warehouses)[2].get(target.id, "")
    roles = role_order(set(SUPERADMIN_CREATABLE_ROLES if is_superadmin(user) else ADMIN_CREATABLE_ROLES)
                       | {target.user_type.value})
    # admin panel bo'limlari: rol bergani + shu foydalanuvchi uchun cheklashlar (faqat panel)
    base_access = role_access(target.user_type.value)
    overrides = target.admin_sections if isinstance(target.admin_sections, dict) else {}
    # `hidden` — kompaniya turi standart yopgan bo'lim (fitnes zal); foydalanuvchiga qo'lda ochish mumkin
    from apps.retail_admin.di import _business_hidden
    hidden = _business_hidden()
    role_sections = [(key, SECTIONS[key], base_access[key], overrides.get(key, ""), key in hidden) for key in SECTIONS
                     if key in base_access and key != "home"]
    access_editable = bool(editable and target.id != user.id and target.user_type != UserType.SUPERADMIN)
    return _render(request, "user_detail.html", user,
                   role_sections=role_sections, access_editable=access_editable,
                   restricted=bool(overrides),
                   warehouses=warehouses, uw_selected=uw_selected, uw_default_id=uw_default_id, uw_text=uw_text,
                   t=target, branches=branches, companies=companies,
                   company_names=company_names, managers=managers,
                   manager=manager, locations=locations, editable=editable,
                   roles=roles, statuses=ALL_STATUS_VALUES, role_labels=ROLE_LABELS)

@router.post("/users/{user_id}/admin-access")
async def user_admin_access(
    user_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Admin panel bo'limlarini shu foydalanuvchi uchun cheklash: forma `sec_<bo'lim>` = role | ro | off.
    Faqat cheklashlar saqlanadi (rol o'zgarsa qolganlari yangi rolga ergashadi). API, kassa, MXManager
    va 1C bunga bog'liq emas. O'zini va SUPERADMIN'ni cheklab bo'lmaydi."""
    if not can_write(user):
        return _redirect(f"/users/{user_id}", err=READONLY_ERR)
    target = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not target or (_cid(user) is not None and target.company_id != _cid(user)):
        return _redirect("/users", err="Foydalanuvchi topilmadi")
    if target.id == user.id:
        return _redirect(f"/users/{user_id}", err="O'z hisobingiz uchun panel ruxsatlarini o'zgartirib bo'lmaydi")
    if target.user_type == UserType.SUPERADMIN:
        return _redirect(f"/users/{user_id}", err="SUPERADMIN uchun panel ruxsatlari cheklanmaydi")
    if not is_superadmin(user) and target.user_type.value not in ADMIN_CREATABLE_ROLES:
        return _redirect(f"/users/{user_id}", err="Bu foydalanuvchini tahrirlash huquqingiz yo'q")
    form = await request.form()
    base = role_access(target.user_type.value)   # faqat rol bergan bo'limlar cheklanadi
    raw = {key[4:]: str(value or "").strip() for key, value in form.items() if key.startswith("sec_") and key[4:] in base}
    target.admin_sections = clean_overrides(raw)
    await session.commit()
    from apps.user.di import invalidate_user_session
    await invalidate_user_session(target.id)
    n = len(target.admin_sections or {})
    return _redirect(f"/users/{user_id}", msg=("Admin panel ruxsatlari saqlandi: " + (f"{n} ta bo'lim cheklandi" if n else "rol bo'yicha (cheklash yo'q)")))

@router.post("/users/{user_id}/update")
async def user_update(
    user_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect(f"/users/{user_id}", err=READONLY_ERR)
    target = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not target or (_cid(user) is not None and target.company_id != _cid(user)):
        return _redirect("/users", err="Foydalanuvchi topilmadi")
    is_self = target.id == user.id
    if not is_superadmin(user) and not is_self and target.user_type.value not in ADMIN_CREATABLE_ROLES:
        return _redirect("/users", err="Bu foydalanuvchini tahrirlash huquqingiz yo'q")

    form = await request.form()

    def val(key: str) -> str:
        return str(form.get(key, "") or "").strip()

    target.first_name = val("first_name") or None
    target.last_name = val("last_name") or None
    edit_tid = tenancy.effective_tenant_id()
    if val("email") and val("email").lower() != (target.email or "").lower():
        # email ham login: shu kompaniyada va butun tizimda bo'sh bo'lishi kerak
        other = (await session.execute(select(User.id).where(
            func.lower(User.email) == val("email").lower(), User.id != target.id))).first()
        conflict = None if other else await tenancy.login_conflict(None, val("email"), tenant_id=edit_tid, user_id=target.id)
        if other or conflict:
            return _redirect(f"/users/{user_id}", err=f"Email «{val('email')}» band — boshqa foydalanuvchiniki")
    if val("email"):
        target.email = val("email")
    target.phone_number = val("phone_number") or None
    target.user_1c_login = val("user_1c_login") or None
    target.user_1c_password = val("user_1c_password") or None
    target.user_1c_id = int(val("user_1c_id")) if val("user_1c_id").isdigit() else None
    target.branch_id = int(val("branch_id")) if val("branch_id") else None
    target.manager_id = int(val("manager_id")) if val("manager_id") else None

    if not is_self:
        new_role = val("user_type")
        allowed = ALL_ROLE_VALUES if is_superadmin(user) else ADMIN_CREATABLE_ROLES
        if new_role and new_role != target.user_type.value:
            if new_role not in allowed:
                return _redirect(f"/users/{user_id}", err=f"Bu rolni berish huquqingiz yo'q: {new_role}")
            target.user_type = UserType(new_role)
        new_status = val("user_status")
        if new_status in ALL_STATUS_VALUES:
            target.user_status = UserStatus(new_status)
    # Asosiy kassir belgisi — faqat shu maydonni yuborgan forma o'zgartiradi
    rights_before = (bool(target.is_main_cashier), bool(target.can_discount), bool(target.can_sell))
    if val("main_present") == "1":
        target.is_main_cashier = val("is_main_cashier") == "1"
        target.can_discount = val("can_discount") == "1"
    # Sotish huquqi — ALOHIDA belgi bilan: uni bilmaydigan forma (eski sahifa, MX Agent) huquqni o'chirib yubormasin
    if val("sell_present") == "1":
        target.can_sell = val("can_sell") == "1"
    # App Store / Play Market — BITTA sozlama (egasining talabi 2026-12-09): yoqilsa kassada
    # «Sozlamalar → To'liq kirish» ko'rsatilmaydi. `apps_present` — uni bilmaydigan forma
    # (eski sahifa, MX Agent) sozlamani o'chirib yubormasin.
    if val("apps_present") == "1":
        on = val("app_market") == "1" or val("appstore") == "1" or val("playmarket") == "1"
        target.app_market = on
    if is_superadmin(user) and val("company_id"):
        target.company_id = int(val("company_id"))

    new_password = str(form.get("password", "") or "")
    if new_password:
        if len(new_password) < 6:
            return _redirect(f"/users/{user_id}", err="Parol kamida 6 belgi bo'lsin")
        target.password = get_password_hash(new_password)

    # Omborlar — faqat blokni yuborgan forma o'zgartiradi (boshqa formalarga ta'sir yo'q)
    if val("warehouses_present") == "1":
        uw_err = await _save_user_warehouses(session, target, form.getlist("warehouse_ids"), val("default_warehouse_id"))
        if uw_err:
            await session.rollback()
            return _redirect(f"/users/{user_id}", err=uw_err)

    try:
        await session.commit()
        if edit_tid is not None:
            await tenancy.reindex_user(target.username, target.username, target.email, edit_tid, target.id)
    except Exception as e:
        await session.rollback()
        return _redirect(f"/users/{user_id}", err=f"Xato: {str(e)[:120]}")
    await invalidate_user_caches(target, edit_tid)
    if rights_before != (bool(target.is_main_cashier), bool(target.can_discount), bool(target.can_sell)):
        from apps.user.live import announce_rights
        await announce_rights(edit_tid, target.id)      # kassa huquqni darhol oladi (profil qayta o'qiladi)
    return _redirect(f"/users/{user_id}", msg="Saqlandi")

__all__ = ['user_detail', 'user_admin_access', 'user_update']
