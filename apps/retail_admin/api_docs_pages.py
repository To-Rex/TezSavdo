"""Retail admin — API hujjatlari sahifasi (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/api-docs", response_class=HTMLResponse)
async def api_docs_page(request: Request, user: User = Depends(get_admin_user)):
    """Kategoriyalar ro'yxati, qidiruv, umumiy qoidalar, qo'llanmalar."""
    cat = apidocs.catalog_for(request.app)
    return _render(request, "api_docs.html", user, cat=cat, guides=apidocs.guides_info())

@router.get("/api-docs/postman")
async def api_docs_postman(request: Request, user: User = Depends(get_admin_user)):
    """Postman Collection v2.1 (JSON) — bo'limlar papkalarga ajratilgan holda yuklab olinadi."""
    cat = apidocs.catalog_for(request.app)
    collection = apidocs.postman_collection(cat)
    body = json.dumps(collection, ensure_ascii=False, indent=2)
    return Response(
        content=body,
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="tezsavdo-api.postman_collection.json"'},
    )

@router.get("/api-docs/token")
async def api_docs_token(request: Request, user: User = Depends(get_admin_user)):
    """«Sinab ko'rish» uchun joriy admin sessiyasining tokeni (cookie'dagi JWT — API `Authorization: Bearer`
    sifatida qabul qiladi) va SUPERADMIN tanlagan kompaniya id si. Faqat o'z sessiyasiga qaytariladi."""
    tid = request.cookies.get(ADMIN_TENANT_COOKIE, "")
    return JSONResponse({
        "token": request.cookies.get(COOKIE_NAME, ""),
        "tenant_id": int(tid) if tid.isdigit() else None,
        "username": user.username,
        "user_type": user.user_type.value,
        "superadmin": is_superadmin(user),
    })

@router.get("/api-docs/guide/{slug}", response_class=HTMLResponse)
async def api_docs_guide(slug: str, request: Request, user: User = Depends(get_admin_user)):
    """docs/*.md qo'llanmasi — Markdown'dan sahifa, mundarija bilan."""
    guide = apidocs.render_guide(slug)
    if guide is None:
        return _redirect("/api-docs", err="Qo'llanma topilmadi")
    return _render(request, "api_docs_guide.html", user, guide=guide, guides=apidocs.guides_info())

@router.get("/api-docs/{slug}", response_class=HTMLResponse)
async def api_docs_category(slug: str, request: Request, user: User = Depends(get_admin_user)):
    """Bitta kategoriya: har endpointning vazifasi, parametrlar, body va javob kalitlari, misollar, sinash."""
    cat = apidocs.catalog_for(request.app)
    category = cat.by_slug.get(slug)
    if category is None:
        # «ai» — olib tashlangan «AI yordamchi» tabining eski manzili: xatosiz ro'yxatga
        return _redirect("/api-docs", err=None if slug == "ai" else "Bunday API kategoriyasi yo'q")
    return _render(request, "api_docs_category.html", user, cat=cat, category=category)

__all__ = ['api_docs_page', 'api_docs_postman', 'api_docs_token', 'api_docs_guide', 'api_docs_category']
