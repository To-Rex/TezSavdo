"""Magazin veb-kassasi — `/retail-admin/kassa` (egasining talabi 2026-12-04: «magazin kassirlari uchun ham veb-kassa;
kassa dasturi singari to'liq funksionallik va sozlamalar; kassir o'z login-paroli bilan kirganda to'g'ri veb-kassaga»).

Sahifa — fitnes zal kassasi bilan BITTA ekran (`templates/webpos/till.html` + `static/webpos/webpos.js`), ma'lumot manbai
`static/webpos/retail.js` moslagichi. Moslagich server bilan KASSA DASTURINING O'Z API si orqali gaplashadi (`/api/v1/...`):
katalog, sotuv (`POST /sync/pos`), qaytarish, storno, sotuv nuqtasi, mijoz — shuning uchun hamma server qoidalari kassa
dasturi bilan bir xil va bu yerda yangi yozuvchi yo'l YO'Q. Sahifa faqat qisqa muddatli (1 kun) kirish tokenini
chiqaradi: admin cookie'sidagi o'sha da'volar (`sub`, `username`, `user_type`, `tid` / `sa`) bilan — huquq aynan
foydalanuvchiniki, kengaymaydi. Token sahifa ichida, shuning uchun javob keshlanmaydi (`no-store`).

Kim kiradi: magazin (RETAIL) kompaniyasi. Kassir (CASHIER / SALESMAN) login'dan keyin shu yerga tushadi
(`routes.landing_for`); rahbarlar menyudagi «Veb-kassa» bilan ochadi. Fitnes zal — o'z kassasiga
(`/retail-admin/fitness/pos`), oshxona — panelga (MX Food o'z dasturi bor).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from apps.retail_admin.di import COOKIE_NAME, get_admin_user
from apps.user.jwt_handler import create_access_token, decode_token
from apps.user.models import User
from config import tenancy

router = APIRouter(prefix="/retail-admin", tags=["Veb-kassa"], include_in_schema=False)

#: kassa API siga (`POST /sync/pos`) kira oladigan rollar — `apps/sync/routes._POS_ROLES` bilan bir xil
POS_ROLES = frozenset({"SUPERADMIN", "ADMIN", "MANAGER", "CASHIER", "SALESMAN"})
#: admin cookie'sidan tokenga ko'chiriladigan da'volar (boshqasi — masalan `exp` — yangidan yoziladi)
_CLAIMS = ("sub", "username", "user_type", "tid", "sa")


def business_of(tenant_id: int | None) -> str:
    tenant = tenancy.cached_tenants().get(tenant_id) if tenant_id else None
    return str(getattr(tenant, "business_type", "") or "RETAIL").upper()


def till_token(request: Request) -> str | None:
    """Veb-kassa uchun kirish tokeni: admin sessiyasidagi da'volar bilan, 1 kunlik. Sessiya yaroqsiz — `None`."""
    payload = decode_token(request.cookies.get(COOKIE_NAME) or "")
    if not payload or payload.get("type") not in (None, "access") or not payload.get("sub"):
        return None
    claims = {k: payload[k] for k in _CLAIMS if payload.get(k) not in (None, "")}
    return create_access_token(claims, expire_days=1)


@router.get("/kassa", response_class=HTMLResponse)
async def shop_till(request: Request, user: User = Depends(get_admin_user)):
    from apps.retail_admin.fitness_pages import webpos_context
    from apps.retail_admin.routes import templates

    tid = tenancy.current_tenant_id()
    if tid is None:
        return RedirectResponse("/retail-admin/companies", status_code=303)
    kind = business_of(tid)
    if kind == "FITNESS":
        return RedirectResponse("/retail-admin/fitness/pos", status_code=303)
    role = str(getattr(user.user_type, "value", user.user_type) or "").upper()
    if kind != "RETAIL" or role not in POS_ROLES:
        return RedirectResponse("/retail-admin/?panel=1", status_code=303)
    token = till_token(request)
    if not token:
        return RedirectResponse("/retail-admin/login", status_code=303)
    tenant = tenancy.cached_tenants().get(tid)
    # Kassir/sotuvchi uchun «Panelga qaytish» yo'q — panel unga yopiq (egasining talabi 2026-12-08: faqat kassa)
    from apps.retail_admin.di import TILL_ONLY_ROLES, role_value
    back_url = "" if role_value(user) in TILL_ONLY_ROLES else "/retail-admin/?panel=1"
    till = webpos_context(
        title="Kassa", company=(getattr(tenant, "name", "") or "TezSavdo"), api="", back_url=back_url,
        shift_url="", storage=f"webpos.shop.{tid}.{user.id}", adapter="retail",
        extra={"retail": {"token": token, "api": "/api/v1", "tenant": tid, "user_id": user.id,
                          "branch_id": getattr(user, "branch_id", None)}},
        pwa=True,
    )
    response = templates.TemplateResponse(request, "webpos/till.html", {"till": till})
    response.headers["Cache-Control"] = "no-store"
    return response
