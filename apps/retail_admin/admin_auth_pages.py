"""Retail admin — Kirish/chiqish va kompaniya menyusi (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin import common as _common
from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/companies/menu.json")
async def companies_menu_json(
    q: str = "",
    user: User = Depends(get_admin_user),
):
    """Yuqori menyudagi kompaniya qidiruvi (SUPERADMIN): `{items, total, current}`.

    Ko'p kompaniya bo'lsa brauzerda filtr sekinlashmasin — qidiruv shu yerda bajariladi.
    Faqat `_nav_tenants` dagi faol kompaniyalar (o'zgargan xatti-harakat yo'q).
    """
    if not is_superadmin(user):
        return JSONResponse({"detail": "Faqat SUPERADMIN"}, status_code=403)
    tenants = _nav_tenants(user)
    items = _company_menu_rows(tenants, query=q)
    return JSONResponse({
        "items": items,
        "total": len(tenants),
        "current": tenancy.current_tenant_id(),
    })

@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse(
        request, "retail_admin/login.html",
        {"request": request, "err": request.query_params.get("err")},
    )

@router.post("/login")
async def login_submit(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
):
    found = await _common.authenticate_any(email, password, None)
    user = found.user if found else None
    if found is not None and found.blocked:
        return _redirect("/login", err=found.blocked)
    if user is None or user.user_type not in ALLOWED_ROLES:
        return _redirect("/login", err="Login yoki parol noto'g'ri")
    return login_response(request, found)

@router.get("/logout")
async def logout():
    response = RedirectResponse(url="/retail-admin/login", status_code=303)
    response.delete_cookie(COOKIE_NAME)
    response.delete_cookie(ADMIN_TENANT_COOKIE)
    return response

__all__ = ['companies_menu_json', 'login_page', 'login_submit', 'logout']
