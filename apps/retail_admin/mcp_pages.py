"""Retail admin — «MCP ulanishlari» (`/retail-admin/ai/mcp`, `docs/MCP.md`): saytni o'z AI ingizga ulash.

Faqat MARKAZIY superadmin va `policy.may(user, "mcp")` (egasi doim). Sahifada: mening ulanishlarim (nomi, kalit boshi,
rejim, kompaniya doirasi, oxirgi foydalanish, mijoz), yangi ulanish yaratish — kalit BIR MARTA ko'rsatiladi va tayyor
sozlamalar (Claude Code buyrug'i, Claude Desktop / claude.ai yashirin manzili, Cursor `mcp.json`), bekor qilish va
foydalanish jurnali. Asosiy superadmin (egasi) hamma superadminning ulanishlarini ko'radi va istalganini bekor qiladi.

Yordamchining panel amallari katalogiga kirmaydi (`actions.EXCLUDED`: `/ai/…`) — kalit suhbatga hech qachon tushmasin.
MX Agent ulanishlarni o'z vositalari bilan boshqaradi (`mcp_connections` / `mcp_create` / `mcp_revoke`,
`apps/ai_chat/tools.py`): yaratilgan kalit faqat foydalanuvchining amal kartasida ko'rinadi, modelga berilmaydi.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from apps.mcp_server import service
from apps.mcp_server.control_models import MODE_TITLES, MODES, READ
from apps.retail_admin.di import get_admin_user
from apps.retail_admin.routes import _redirect, _render, templates
from apps.superadmin import policy
from apps.user.models import User
from config import tenancy
from config.database import get_control_session

router = APIRouter(prefix="/retail-admin", include_in_schema=False)

PAGE = "/ai/mcp"
NO_RIGHTS = "MCP ulanishlarini faqat ruxsat berilgan markaziy superadmin boshqaradi"

# Navigatsiya (MX Agent tablari, suhbat yon paneli) — havola faqat ruxsati borlarga
templates.env.globals["mcp_allowed"] = lambda user: bool(user is not None and service.may_manage(user))


def _wants_json(request: Request) -> bool:
    return "application/json" in (request.headers.get("accept") or "") or \
        "application/json" in (request.headers.get("content-type") or "")


async def _form(request: Request) -> dict:
    if "application/json" in (request.headers.get("content-type") or ""):
        try:
            data = await request.json()
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}
    form = await request.form()
    return {k: v for k, v in form.items()}


def _companies() -> list[dict]:
    rows = [t for t in tenancy.cached_tenants().values() if (t.status or "active") == "active"]
    return [{"id": t.id, "name": t.name, "type": t.business_type or "RETAIL"}
            for t in sorted(rows, key=lambda t: ((t.name or "").lower(), t.id))]


async def _page_data(control: AsyncSession, user: User) -> dict:
    me, owner = service.control_id_of(user), policy.is_owner(user)
    mine = await service.connections(control, owner_id=me)
    others = [r for r in await service.connections(control) if r.owner_id != me] if owner else []
    names = {r.id: r.name for r in mine + others}
    calls = await service.calls(control, owner_id=None if owner else me, limit=60)
    write, sql_write, refusals = service.rights_of(user, "READ_WRITE")
    return {"mine": [service.out(r) for r in mine], "others": [service.out(r) for r in others],
            "calls": [service.call_out(c, names) for c in calls], "is_owner": owner,
            "can_write": write, "can_sql": sql_write, "refusals": refusals,
            "active_count": sum(1 for r in mine if r.revoked_at is None), "limit": service.MAX_PER_OWNER}


@router.get("/ai/mcp", response_class=HTMLResponse)
async def mcp_page(request: Request, control: AsyncSession = Depends(get_control_session),
                   user: User = Depends(get_admin_user)):
    """MCP ulanishlari: ro'yxat, yaratish (kalit bir marta), bekor qilish va foydalanish jurnali."""
    if not service.may_manage(user):
        return _redirect("/ai", err=NO_RIGHTS)
    await tenancy.refresh_tenants()
    data = await _page_data(control, user)
    qp = request.query_params
    prefill = {"name": (qp.get("name") or "")[:service.NAME_LEN], "mode": qp.get("mode") if qp.get("mode") in MODES else READ,
               "company": qp.get("company") or ""}
    response = _render(request, "ai_mcp.html", user, page=PAGE, base=service.base_of_request(request), companies=_companies(),
                       modes=[{"key": m, "title": MODE_TITLES[m]} for m in MODES], prefill=prefill,
                       open_form=bool(qp.get("new")), created=None, tab="mcp", manager=True, **data)
    response.headers["Cache-Control"] = "no-store"
    return response


@router.post("/ai/mcp/create")
async def mcp_create(request: Request, control: AsyncSession = Depends(get_control_session),
                     user: User = Depends(get_admin_user)):
    """Yangi MCP ulanishi. Xom kalit faqat shu javobda (bir marta) — bazada hash."""
    as_json = _wants_json(request)
    if not service.may_manage(user):
        return JSONResponse({"ok": False, "error": NO_RIGHTS}, status_code=403) if as_json else _redirect("/ai", err=NO_RIGHTS)
    data = await _form(request)
    try:
        row, raw = await service.create(control, service.control_id_of(user), user.username, name=data.get("name"),
                                        mode=data.get("mode"), company=data.get("company"),
                                        default_company=data.get("default_company"), by=user.username)
    except service.McpError as e:
        await control.rollback()
        return JSONResponse({"ok": False, "error": str(e)}, status_code=400) if as_json else _redirect(PAGE, err=str(e))
    await control.commit()
    await control.refresh(row)
    base = service.base_of_request(request)
    created = {"connection": service.out(row), "token": raw, **service.snippets(base, raw, row.name)}
    if as_json:
        return JSONResponse({"ok": True, **created}, headers={"Cache-Control": "no-store"})
    # JS ishlamasa — sahifa shu javobning o'zida, kalit bilan (qayta yuklansa kalit boshqa ko'rinmaydi)
    data_ = await _page_data(control, user)
    response = _render(request, "ai_mcp.html", user, page=PAGE, base=base, companies=_companies(),
                       modes=[{"key": m, "title": MODE_TITLES[m]} for m in MODES], prefill={"name": "", "mode": READ, "company": ""},
                       open_form=False, created=created, tab="mcp", manager=True, **data_)
    response.headers["Cache-Control"] = "no-store"
    return response


@router.post("/ai/mcp/{connection_id}/revoke")
async def mcp_revoke(connection_id: int, request: Request, control: AsyncSession = Depends(get_control_session),
                     user: User = Depends(get_admin_user)):
    """MCP ulanishini bekor qilish — shu kalit bilan darhol kirib bo'lmaydi (qaytarib bo'lmaydi)."""
    as_json = _wants_json(request)
    if not service.may_manage(user):
        return JSONResponse({"ok": False, "error": NO_RIGHTS}, status_code=403) if as_json else _redirect("/ai", err=NO_RIGHTS)
    row = await service.get(control, connection_id)
    if row is None or not service.may_revoke(user, row):
        msg = "Ulanish topilmadi (yoki u sizniki emas)"
        return JSONResponse({"ok": False, "error": msg}, status_code=404) if as_json else _redirect(PAGE, err=msg)
    if not await service.revoke(control, row, user.username):
        msg = "Bu ulanish allaqachon bekor qilingan"
        return JSONResponse({"ok": False, "error": msg}, status_code=400) if as_json else _redirect(PAGE, err=msg)
    await control.commit()
    msg = f"«{row.name}» ulanishi bekor qilindi — u bilan endi kirib bo'lmaydi"
    return JSONResponse({"ok": True, "message": msg}) if as_json else _redirect(PAGE, msg=msg)
