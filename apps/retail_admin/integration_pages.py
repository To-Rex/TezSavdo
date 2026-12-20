"""«Integratsiya jurnali» (`/retail-admin/integration`) — shu kompaniyaga 1C dan kelgan so'nggi so'rovlar.

1C dasturchisi o'z so'rovlarini va xatolarini ko'radi: vaqt, usul, manzil, holat, xato xulosasi; «Ko'rish» — so'rov va
javob tanasi (maxfiy maydonlar yashirilgan). Faqat TANLANGAN KOMPANIYAning yozuvlari (boshqa kompaniyalarniki hech
qachon ko'rinmaydi). Bo'lim — «API hujjatlari» (`di.SECTION_ALIASES`): SUPERADMIN, ADMIN, MANAGER, CEO, INTEGRATOR.
To'liq «API loglari» sahifasi (hamma kompaniya, hamma manba) SUPERADMIN ga xos bo'lib qoladi. Manba — o'sha Redis
halqa buferi (`apps/api_log`), shuning uchun faqat so'nggi yozuvlar turadi.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse

from apps.ai_chat import integration
from apps.retail_admin.di import get_admin_user
from apps.retail_admin.routes import _render
from apps.user.models import User
from config import tenancy

router = APIRouter(prefix="/retail-admin", include_in_schema=False)


@router.get("/integration", response_class=HTMLResponse)
async def integration_page(request: Request, user: User = Depends(get_admin_user)):
    """Integratsiya jurnali — kompaniyaning 1C so'rovlari."""
    qp = request.query_params
    status = qp.get("status") if qp.get("status") in ("error", "ok") else ""
    text = (qp.get("q") or "").strip()[:100]
    data = await integration.log(tenancy.effective_tenant_id(), status=status, text=text, limit=200)
    problems = sum(1 for e in data["entries"] if e["problem"])
    return _render(request, "integration_log.html", user, data=data, status=status, q=text, problems=problems)


@router.get("/integration/{entry_id}")
async def integration_entry(entry_id: str, user: User = Depends(get_admin_user)):
    """Bitta so'rov to'liq (JSON) — faqat shu kompaniyaniki."""
    row = await integration.entry(tenancy.effective_tenant_id(), entry_id)
    if row is None:
        return JSONResponse({"error": "Yozuv topilmadi — eskirgan yoki boshqa kompaniyaga tegishli"}, status_code=404)
    return JSONResponse(row)
