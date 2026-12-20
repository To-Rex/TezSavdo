"""Har so'rov qaysi kompaniya (tenant) bazasiga borishini aniqlaydi.

Tartib:
1. `X-Tenant-Id` sarlavhasi yoki `tenant_id` query (SUPERADMIN uchun aniq tanlov);
2. `Authorization: Bearer <token>` / `X-API-KEY`:
   - JWT → ichidagi `tid`; SUPERADMIN (`sa`) tokenida `tid` yo'q — 1-banddan;
   - xom API kalit (`mx1c_…`) → markaziy `api_keys` dagi kompaniya (1C `api-key-login`siz
     to'g'ridan-to'g'ri kalit bilan ishlaydi);
   - hisobot boti kaliti (`mxb_…`, kitchen v2 CR9) → markaziy `kitchen_bot_delegations` dagi kompaniya;
   - yuz terminali ko'prigi kaliti (`mxfb_…`) → markaziy `fitness_bridges` dagi kompaniya;
   - MCP ulanishi kaliti (`mxmcp_…`) → None: kompaniyani har MCP vositasi o'zi tanlaydi (docs/MCP.md);
   - legacy token → markaziy `token_index` (kesh) yoki tenantlarni aylanish;
3. admin panel cookie'lari: `retail_admin_token` (JWT `tid`) yoki SUPERADMIN
   uchun `retail_admin_tenant`;
4. hech biri bo'lmasa — None (ommaviy so'rovlar standart tenantga tushadi).

Natija ContextVar'ga yoziladi (config.tenancy.current_tenant_id) — FastAPI
`get_async_session` va `async_session_maker` shundan foydalanadi.
"""
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from apps.apikey.control_models import PREFIX as API_KEY_PREFIX
from apps.user.jwt_handler import decode_token, is_jwt_token
from config import tenancy

ADMIN_COOKIE = "retail_admin_token"
ADMIN_TENANT_COOKIE = "retail_admin_tenant"
TENANT_HEADER = "X-Tenant-Id"


def _as_int(value) -> int | None:
    try:
        v = int(str(value).strip())
        return v if v > 0 else None
    except (TypeError, ValueError):
        return None


async def tenant_from_token(token: str | None) -> tuple[int | None, bool]:
    """(tenant_id, is_superadmin_token). Token yo'q/yaroqsiz → (None, False)."""
    if not token:
        return None, False
    if is_jwt_token(token):
        payload = decode_token(token)
        if not payload:
            return None, False
        return _as_int(payload.get("tid")), bool(payload.get("sa"))
    if token.startswith("mxmcp_"):
        # MCP ulanishi kaliti (docs/MCP.md) — kompaniyaga bog'lanmagan: har vosita o'z `company_id` si bilan
        # `tenant_session` ochadi. Kompaniyalarni aylanib qidirish (legacy token yo'li) bu kalitga ATAYLAB yo'q.
        return None, False
    if token.startswith("mxfb_"):
        # Yuz terminali ko'prigi kaliti (docs/FITNESS_FACE_TERMINAL.md) — so'rov kalit egasi kompaniyaning
        # bazasiga. Topilmasa `None`: kompaniyalarni aylanib qidirish YO'Q, yo'lning o'zi 401 qaytaradi.
        from apps.fitness import bridge_service
        return await bridge_service.tenant_of_key(token), False
    if token.startswith("mxb_"):
        # Hisobot boti kaliti (kitchen v2 CR9) — kalit qaysi kompaniyaniki bo'lsa, so'rov o'sha bazaga
        from apps.kitchen.v2 import delegation
        return await delegation.tenant_of(token), False
    if token.startswith(API_KEY_PREFIX):
        # Xom API kalit sarlavhada — kalit qaysi kompaniyaniki bo'lsa, so'rov o'sha bazaga
        from apps.apikey import service as apikey_service
        async with tenancy.control_session() as control:
            key = await apikey_service.authenticate(control, token)
        return (key.company_id if key is not None else None), False
    tid = await tenancy.lookup_token_tenant(token)
    return tid, False


async def resolve_request_tenant(request: Request) -> int | None:
    explicit = _as_int(request.headers.get(TENANT_HEADER)) or _as_int(request.query_params.get("tenant_id"))

    token = None
    auth = request.headers.get("authorization") or ""
    if auth.lower().startswith("bearer "):
        token = auth[7:].strip()
    if not token:
        token = request.headers.get("x-api-key")
    tid, sa = await tenant_from_token(token)
    if tid is not None:
        return tid
    if token and sa:
        return explicit or _as_int(request.cookies.get(ADMIN_TENANT_COOKIE))

    cookie = request.cookies.get(ADMIN_COOKIE)
    if cookie:
        ctid, csa = await tenant_from_token(cookie)
        if ctid is not None:
            return ctid
        if not csa:
            # `tid` siz, `sa` siz token — SUPERADMIN kompaniya menyusidan tanlaydi
            pass
    # SUPERADMIN (yoki tidsiz token): tanlangan kompaniya — `retail_admin_tenant` cookie'si,
    # bo'lmasa ochiq `tenant_id`. Bu tarmoq avval `sa` token bilan chegaralangan edi va
    # panel menyusidagi tanlov e'tiborsiz qolardi.
    selected = _as_int(request.cookies.get(ADMIN_TENANT_COOKIE))
    if selected is not None:
        return selected
    return explicit


class TenantMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        try:
            tid = await resolve_request_tenant(request)
        except Exception:  # noqa: BLE001 — aniqlanmasa standart tenantga tushadi
            tid = None
        request.state.tenant_id = tid
        token = tenancy.set_current_tenant(tid)
        try:
            return await call_next(request)
        finally:
            tenancy.reset_current_tenant(token)
