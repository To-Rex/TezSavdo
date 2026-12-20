from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Optional
import asyncio

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession
from starlette import status

from apps.user.models import User, UserType, UserStatus, AccessToken
from apps.company.business import normalize as normalize_business_type
from apps.company.models import Company
from apps.branch.models import Branch
from apps.user.jwt_handler import verify_access_token, is_jwt_token
from apps.apikey.control_models import PREFIX as API_KEY_PREFIX
from config.database import get_async_session
from config.redis import cache_get, cache_set, cache_delete
from config import tenancy
from config.tasks import spawn

SESSION_CACHE_TTL = 600
SESSION_CACHE_PREFIX = "user:session:"

bearer_scheme = HTTPBearer(auto_error=False)


# Filialning kesh uchun TO'LIQ ro'yxati. Yarim saqlangan filial keshdan
# qaytganda yo'q maydonlar null bo'lib ko'rinadi — 1C kodi ham, fiskal
# sozlamalar ham shunday yo'qolgan edi. Yangi ustun qo'shilsa shu yerga
# ham qo'shiladi.
_BRANCH_CACHE_FIELDS = (
    "id", "name", "external_id", "company_id",
    "fiscal_base_url", "fiscal_token", "fiscal_port",
    "fiscal_company_name", "fiscal_inn", "fiscal_address", "is_blocked",
)
# Mantiqiy belgilar: eski kesh yozuvida yo'q bo'lsa False (None emas) — valyutada savdo (ak0c6d7e8f9a)
_BRANCH_FLAG_FIELDS = ("currency_sale_enabled",)
# Joylashuv (Decimal) — keshda matn sifatida, tiklashda Decimal (mm7d3e4f5a6b)
_BRANCH_DECIMAL_FIELDS = ("latitude", "longitude")


def _branch_to_cache(branch: Branch) -> dict:
    data = {field: getattr(branch, field, None) for field in _BRANCH_CACHE_FIELDS}
    for field in _BRANCH_FLAG_FIELDS:
        data[field] = bool(getattr(branch, field, False))
    for field in _BRANCH_DECIMAL_FIELDS:
        value = getattr(branch, field, None)
        data[field] = str(value) if value is not None else None
    data["created_at"] = branch.created_at.isoformat() if branch.created_at else None
    return data


def _branch_from_cache(data: dict) -> Branch:
    branch = Branch()
    for field in _BRANCH_CACHE_FIELDS:
        setattr(branch, field, data.get(field))
    for field in _BRANCH_FLAG_FIELDS:
        setattr(branch, field, bool(data.get(field)))
    for field in _BRANCH_DECIMAL_FIELDS:
        raw = data.get(field)
        try:
            setattr(branch, field, Decimal(str(raw)) if raw not in (None, "") else None)
        except (InvalidOperation, ValueError):
            setattr(branch, field, None)
    branch.created_at = datetime.fromisoformat(data["created_at"]) if data.get("created_at") else None
    return branch


# Kompaniyaning kesh uchun TO'LIQ ro'yxati (filial kabi). 2026-10-29: `business_type`
# keshga yozilmagani uchun keshdan tiklangan kompaniyada None bo'lib, `/profile`
# javobi (`CompanyResponse.business_type: str`) 500 berardi. Yangi ustun qo'shilsa
# shu yerga ham qo'shiladi; eski kesh yozuvida yo'q maydon — modeldagi standart.
_COMPANY_CACHE_FIELDS = (
    "id", "name", "inn", "base_url", "asl_belgi_token", "business_type",
    "onec_id", "onec_login", "onec_password", "onec_enabled", "ai_api_key", "ai_model",
    "is_blocked", "blocked_by", "block_source",
    "bonus_pay_enabled", "bonus_pay_max_percent",
    "bonus_expiry_mode", "bonus_expiry_value", "bonus_expiry_unit",
    "debt_due_required",
)
_COMPANY_CACHE_DEFAULTS = {
    "base_url": "", "asl_belgi_token": "", "onec_id": "", "onec_login": "", "onec_password": "",
    "onec_enabled": True,
    "ai_api_key": "", "ai_model": "", "is_blocked": False,
    "bonus_pay_enabled": True, "bonus_pay_max_percent": 0,
    "bonus_expiry_mode": "NONE", "bonus_expiry_value": 0, "bonus_expiry_unit": "DAY",
    "debt_due_required": True,
}


def _company_to_cache(company: Company) -> dict:
    data = {field: getattr(company, field, None) for field in _COMPANY_CACHE_FIELDS}
    data["business_type"] = normalize_business_type(data.get("business_type"))
    data["is_blocked"] = bool(data.get("is_blocked", False))
    for key in ("created_at", "blocked_at"):
        value = getattr(company, key, None)
        data[key] = value.isoformat() if value else None
    return data


def _company_from_cache(data: dict) -> Company:
    company = Company()
    for field in _COMPANY_CACHE_FIELDS:
        value = data.get(field)
        if value is None and field in _COMPANY_CACHE_DEFAULTS:
            value = _COMPANY_CACHE_DEFAULTS[field]
        setattr(company, field, value)
    company.business_type = normalize_business_type(data.get("business_type"))
    company.is_blocked = bool(data.get("is_blocked", False))
    for key in ("created_at", "blocked_at"):
        setattr(company, key, datetime.fromisoformat(data[key]) if data.get(key) else None)
    return company


def _user_to_cache(user: User) -> dict:
    data = {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "phone_number": user.phone_number,
        "avatar_updated_at": (user.avatar_updated_at.isoformat() if getattr(user, "avatar_updated_at", None) else None),
        "user_type": user.user_type.value if user.user_type else "USER",
        "user_status": user.user_status.value if user.user_status else "ACTIVE",
        "is_main_cashier": bool(getattr(user, "is_main_cashier", False)),
        "can_discount": bool(getattr(user, "can_discount", False)),
        "can_sell": bool(getattr(user, "can_sell", True)),
        # App Store / Play Market — bitta sozlama (2026-12-09). Eski kesh yozuvida kalit yo'q — `False`
        # (tugma avvalgidek ko'rinadi).
        "app_market": bool(getattr(user, "app_market", False)),
        "company_id": user.company_id,
        "branch_id": user.branch_id,
        "manager_id": user.manager_id,
        "user_1c_id": user.user_1c_id,
        "user_1c_login": user.user_1c_login,
        "user_1c_password": user.user_1c_password,
        "created_at": user.created_at.isoformat() if user.created_at else None,
        "admin_sections": getattr(user, "admin_sections", None),
    }
    if user.company_rel:
        data["_company"] = _company_to_cache(user.company_rel)
    if user.branch_rel:
        data["_branch"] = _branch_to_cache(user.branch_rel)
    if user.manager:
        m = user.manager
        mgr = {
            "id": m.id, "username": m.username, "email": m.email,
            "first_name": m.first_name, "last_name": m.last_name,
            "phone_number": m.phone_number,
            "user_type": m.user_type.value if m.user_type else "USER",
            "created_at": m.created_at.isoformat() if m.created_at else None,
        }
        if m.company_rel:
            mgr["_company"] = _company_to_cache(m.company_rel)
        if m.branch_rel:
            mgr["_branch"] = _branch_to_cache(m.branch_rel)
        data["_manager"] = mgr
    return data


def _cache_to_user(data: dict) -> User:
    user = User()
    user.id = data["id"]
    user.username = data["username"]
    user.email = data.get("email")
    user.first_name = data.get("first_name")
    user.last_name = data.get("last_name")
    user.phone_number = data.get("phone_number")
    raw_avatar = data.get("avatar_updated_at")
    user.avatar_updated_at = datetime.fromisoformat(raw_avatar) if raw_avatar else None
    user.user_type = UserType(data.get("user_type", "USER"))
    user.user_status = UserStatus(data.get("user_status", "ACTIVE"))
    user.is_main_cashier = bool(data.get("is_main_cashier", False))
    user.can_discount = bool(data.get("can_discount", False))
    user.can_sell = bool(data.get("can_sell", True))      # eski kesh yozuvida kalit yo'q — standart HA
    user.app_market = bool(data.get("app_market", False))  # eski keshda yo'q — o'chiq (tugma avvalgidek)
    user.company_id = data.get("company_id")
    user.branch_id = data.get("branch_id")
    user.manager_id = data.get("manager_id")
    user.user_1c_id = data.get("user_1c_id")
    user.user_1c_login = data.get("user_1c_login")
    user.user_1c_password = data.get("user_1c_password")
    user.admin_sections = data.get("admin_sections")
    user.created_at = datetime.fromisoformat(data["created_at"]) if data.get("created_at") else None

    if "_company" in data:
        user.company_rel = _company_from_cache(data["_company"])

    if "_branch" in data:
        user.branch_rel = _branch_from_cache(data["_branch"])

    if "_manager" in data:
        m = User()
        mgr = data["_manager"]
        m.id = mgr["id"]
        m.username = mgr["username"]
        m.email = mgr.get("email")
        m.first_name = mgr.get("first_name")
        m.last_name = mgr.get("last_name")
        m.phone_number = mgr.get("phone_number")
        m.user_type = UserType(mgr.get("user_type", "USER"))
        m.created_at = datetime.fromisoformat(mgr["created_at"]) if mgr.get("created_at") else None
        if "_company" in mgr:
            m.company_rel = _company_from_cache(mgr["_company"])
        if "_branch" in mgr:
            m.branch_rel = _branch_from_cache(mgr["_branch"])
        user.manager = m

    return user


async def invalidate_user_session(user_id: int) -> None:
    """Foydalanuvchining keshlangan sessiyasini tashlaydi (admin panel ruxsati o'zgarganda darhol amal qilsin)."""
    tid = tenancy.current_tenant_id() or 0
    await cache_delete(f"{SESSION_CACHE_PREFIX}{tid}:{user_id}")


async def invalidate_branch_sessions(session: AsyncSession, branch_id: int,
                                     tenant_id: int | None = None) -> None:
    """Filial o'zgardi yoki bloklandi — o'sha filial xodimlarining keshlangan
    sessiyasini tashlaydi, toki o'zgarish TTL kutmasdan amal qilsin."""
    tid = tenant_id if tenant_id is not None else (tenancy.current_tenant_id() or 0)
    user_ids = (await session.execute(
        select(User.id).where(User.branch_id == branch_id)
    )).scalars().all()
    if user_ids:
        await cache_delete(*[f"{SESSION_CACHE_PREFIX}{tid}:{uid}" for uid in user_ids])


async def invalidate_tenant_sessions(session: AsyncSession, tenant_id: int) -> None:
    """Kompaniya bloklandi/blokdan chiqarildi — tenantdagi barcha
    foydalanuvchilarning keshlangan sessiyasini tashlaydi."""
    user_ids = (await session.execute(select(User.id))).scalars().all()
    for start in range(0, len(user_ids), 500):
        chunk = user_ids[start:start + 500]
        await cache_delete(*[f"{SESSION_CACHE_PREFIX}{tenant_id}:{uid}" for uid in chunk])


async def account_block_reason(user: User, session: AsyncSession,
                               tenant_id: int | None = None) -> str | None:
    """Foydalanuvchi tegishli kompaniya yoki filial bloklanganini qaytaradi.

    Sessiya keshidagi `company_rel` / `branch_rel` blok belgisini olib yuradi;
    ular yo'q bo'lsa (masalan login paytida) bazadan tekshiriladi.
    """
    if user is None:
        return None
    # Munosabatlar yuklanmagan bo'lsa `getattr` async lazy-load qilib
    # MissingGreenlet beradi; faqat allaqachon yuklanganini tekshiramiz.
    company = user.__dict__.get("company_rel")
    if company is None:
        cid = tenant_id or tenancy.current_tenant_id() or user.company_id
        if cid is not None:
            company = await session.get(Company, cid)
    if company is not None and getattr(company, "is_blocked", False):
        return "Kompaniya bloklangan. Administrator bilan bog‘laning."
    branch = user.__dict__.get("branch_rel")
    if branch is None and user.branch_id:
        branch = await session.get(Branch, user.branch_id)
    if branch is not None and getattr(branch, "is_blocked", False):
        return "Filial bloklangan. Administrator bilan bog‘laning."
    return None


async def _resolve_user_by_id(user_id: int, session: AsyncSession) -> User | None:
    query = (
        select(User)
        .options(
            selectinload(User.manager).selectinload(User.branch_rel),
            selectinload(User.manager).selectinload(User.company_rel),
            selectinload(User.company_rel),
            selectinload(User.branch_rel),
        )
        .where(User.id == user_id)
    )
    result = await session.execute(query)
    return result.scalar_one_or_none()


def control_user_to_user(cu) -> User:
    """Markaziy SUPERADMIN → tranzit User obyekti (hech qaysi sessiyaga bog'lanmagan).
    Kompaniyasi yo'q — hamma tenantga sarlavha/cookie orqali kiradi."""
    user = User()
    user.id = cu.id
    user.username = cu.username
    user.email = cu.email
    user.first_name = cu.first_name
    user.last_name = cu.last_name
    user.password = cu.password
    user.user_type = UserType.SUPERADMIN
    user.user_status = UserStatus(cu.user_status or "ACTIVE")
    user.is_main_cashier = False
    user.can_discount = False
    user.can_sell = True
    # Transient ORM obyektda ustun standarti QO'LLANMAYDI (u faqat INSERT'da ishlaydi) —
    # `app_market` ni aniq yozmasak, `/authentication/profile` javobida `None` bo'lib
    # `ResponseValidationError` beradi. Markaziy SUPERADMIN uchun bu bayroq yo'q.
    user.app_market = False
    user.appstore = False
    user.playmarket = False
    user.company_id = None
    user.branch_id = None
    user.manager_id = None
    user.created_at = cu.created_at
    user.avatar_updated_at = getattr(cu, "avatar_updated_at", None)
    # egasi belgisi va ruxsatlar (`apps/superadmin/policy.py`) — markaziy hisobning o'zidan
    user._control_row = cu
    return user


async def _resolve_user_cached(user_id: int, session: AsyncSession) -> User | None:
    cache_key = f"{SESSION_CACHE_PREFIX}{tenancy.current_tenant_id() or 0}:{user_id}"
    cached = await cache_get(cache_key)

    if cached:
        return _cache_to_user(cached)

    user = await _resolve_user_by_id(user_id, session)
    if user is not None:
        spawn(cache_set(cache_key, _user_to_cache(user), SESSION_CACHE_TTL))
    return user


async def _resolve_user_by_legacy_token(token: str, session: AsyncSession) -> User | None:
    query = (
        select(AccessToken)
        .options(
            selectinload(AccessToken.user).selectinload(User.manager).selectinload(User.branch_rel),
            selectinload(AccessToken.user).selectinload(User.manager).selectinload(User.company_rel),
            selectinload(AccessToken.user).selectinload(User.company_rel),
            selectinload(AccessToken.user).selectinload(User.branch_rel),
        )
        .where(
            AccessToken.access_token == token,
            AccessToken.expires_in >= datetime.now(tz=None)
        )
    )
    result = await session.execute(query)
    access_token = result.scalar_one_or_none()
    if access_token is None:
        return None
    return access_token.user


async def get_current_user(
        token: str,
        session: AsyncSession = Depends(get_async_session)
) -> User:
    # Authorization sarlavhasi umuman kelmasa — 500 emas, 401
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    if is_jwt_token(token):
        payload = verify_access_token(token)
        if payload is not None:
            if payload.get("sa"):
                # Markaziy SUPERADMIN — tenant bazasida yo'q. Tenant bazasidagi SUPERADMIN ham
                # shu belgi bilan kelishi mumkin (admin panel logini); u markaziy bazada bo'lmasa —
                # joriy tenant bazasidan o'qiladi (xatti-harakat o'zgarmaydi: rol SUPERADMIN qoladi).
                cu = await tenancy.get_control_user_by_id(int(payload["sub"]))
                if cu is not None and (cu.user_status or "ACTIVE") != "BLOCKED":
                    return control_user_to_user(cu)
                user = await _resolve_user_cached(int(payload["sub"]), session)
                if user is not None and user.user_type == UserType.SUPERADMIN:
                    block = await account_block_reason(user, session)
                    if block:
                        raise HTTPException(status_code=403, detail=block)
                    return user
                raise HTTPException(status_code=401)
            if payload.get("api_key_id"):
                # API kalit tokeni — usersiz; kalit hali faol ekani har safar tekshiriladi
                user = await _resolve_api_key_user(payload)
                if user is not None:
                    return user
                raise HTTPException(status_code=401)
            user = await _resolve_user_cached(int(payload["sub"]), session)
            if user is not None:
                block = await account_block_reason(user, session)
                if block:
                    raise HTTPException(status_code=403, detail=block)
                return user
        raise HTTPException(status_code=401)

    if token.startswith("mxb_"):
        # Hisobot boti kaliti (kitchen v2 CR9) faqat `get_current_user_by_token` da, so'rov bilan birga tekshiriladi
        # (yo'l / usul cheklovi) — so'rovsiz yo'llarda (WebSocket, ixtiyoriy kirish) kirmaydi
        raise HTTPException(status_code=401)

    if token.startswith(API_KEY_PREFIX):
        # Xom API kalit (`mx1c_…`) to'g'ridan-to'g'ri Bearer / X-API-KEY da —
        # `api-key-login`siz. Huquqlari o'sha: kompaniyaning ADMIN tranzit hisobi.
        user = await _resolve_raw_api_key_user(token)
        if user is not None:
            return user
        raise HTTPException(status_code=401, detail="API kalit noto'g'ri, bloklangan yoki muddati o'tgan")

    user = await _resolve_user_by_legacy_token(token, session)
    if user is None:
        raise HTTPException(status_code=401)
    block = await account_block_reason(user, session)
    if block:
        raise HTTPException(status_code=403, detail=block)
    return user


def _api_key_user(company_id: int, username: str, sandbox: bool = False) -> User:
    """API kalit → tranzit User (baza `users`iga yozilmaydi): kompaniyaning ADMIN'i. Sinov kaliti (`mx1c_test_…`) —
    INTEGRATOR: hech narsa yoza olmaydi (`ensure_integrator_may`), 1C so'rovlari faqat sinov rejimida."""
    user = User()
    user.id = None  # users jadvalida yo'q — kalit tranzit hisob
    user.username = username
    user.email = None
    user.user_type = UserType.INTEGRATOR if sandbox else UserType.ADMIN
    user.user_status = UserStatus.ACTIVE
    user.is_main_cashier = False
    user.can_discount = False
    user.can_sell = True
    user.company_id = company_id
    user.branch_id = None
    user.manager_id = None
    user.user_1c_id = None
    user.created_at = datetime.now()
    return user


async def _resolve_api_key_user(payload: dict) -> User | None:
    """API kalit tokeni (`api-key-login` bergan JWT) → tranzit User.

    Kalit hali ACTIVE, muddati o'tmagan va aynan token'dagi kompaniyaga
    tegishli ekani tekshiriladi — bloklangan kalit so'rovda darhol 401.
    """
    from apps.apikey import service as apikey_service
    from apps.apikey.control_models import ApiKey

    tid = payload.get("tid")
    kid = payload.get("api_key_id")
    if not tid or kid is None:
        return None
    try:
        kid = int(kid)
    except (TypeError, ValueError):
        return None
    async with tenancy.control_session() as control:
        key = await control.get(ApiKey, kid)
        if key is None or key.status != "ACTIVE" or key.company_id != tid:
            return None
        if key.expires_at is not None and key.expires_at < datetime.now():
            return None
        sandbox = apikey_service.is_sandbox(key)
    return _api_key_user(tid, payload.get("username") or f"apikey:{kid}", sandbox)


async def _resolve_raw_api_key_user(raw: str) -> User | None:
    """Xom API kalit (`mx1c_…`) → tranzit User. Kalit hash bo'yicha topiladi
    (`apikey_service.authenticate`: faol, muddati o'tmagan); so'rov tenant'i
    (middleware kalitdan aniqlagan) kalit kompaniyasi bilan bir xil bo'lishi
    shart — aks holda 401. `last_used_at` daqiqada bir marta yangilanadi."""
    from apps.apikey import service as apikey_service

    async with tenancy.control_session() as control:
        key = await apikey_service.authenticate(control, raw)
        if key is None:
            return None
        if tenancy.current_tenant_id() != key.company_id:
            return None
        now = datetime.now()
        if key.last_used_at is None or (now - key.last_used_at).total_seconds() > 60:
            key.last_used_at = now
            try:
                await control.commit()
            except Exception:  # noqa: BLE001 — statistika; kirishga ta'sir qilmasin
                await control.rollback()
        return _api_key_user(key.company_id, f"apikey:{key.name}", apikey_service.is_sandbox(key))


async def get_current_user_by_token(
        bearer_credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
        request: Request,
        session: Annotated[AsyncSession, Depends(get_async_session)]
):
    token = bearer_credentials.credentials if bearer_credentials else None
    if not token:
        token = request.headers.get("X-API-KEY")
    if token and token.startswith("mxb_"):
        # Hisobot boti kaliti (CR9): faqat o'qish, faqat ruxsat etilgan kitchen v2 yo'llari, egasiga bog'langan
        from apps.kitchen.v2 import delegation
        return await delegation.authenticate(token, request, session)
    user = await get_current_user(token, session)
    ensure_integrator_may(user, request)
    # MXManager dasturi o'zini O'ZI ro'yxatga oladi (apps/mxmanager/presence.py): har so'rovida
    # `User-Agent: MXManager…` bilan keladi, kompaniya token ichida, filial — Omborchi hisobida.
    # Fon vazifasi, `TOUCH_EVERY` bilan cheklangan — API javobiga ta'sir qilmaydi.
    if (request.headers.get("user-agent") or "").strip().lower().startswith("mxmanager"):
        from apps.mxmanager import presence
        from config.tasks import spawn
        spawn(presence.note(user, request), name="mxmanager-presence")
    return user


_SAFE_METHODS = ("GET", "HEAD", "OPTIONS")
_INTEGRATOR_WRITE_PATHS = ("/api/v1/sync/from-1c",)      # u yerda ham faqat sinov rejimi (apps/sync/dry_run.py)


def ensure_integrator_may(user: User, request: Request) -> None:
    """INTEGRATOR (1C dasturchisi yoki sinov API kaliti) API orqali hech narsa yozmaydi: o'qish so'rovlari va
    `…/sync/from-1c` (sinov rejimi) dan boshqa har qanday yozuvchi so'rov — 403. Boshqa rollarga ta'siri yo'q."""
    if getattr(user, "user_type", None) != UserType.INTEGRATOR or request.method in _SAFE_METHODS:
        return
    if request.url.path.rstrip("/") in _INTEGRATOR_WRITE_PATHS:
        return
    raise HTTPException(status_code=403, detail="Integrator hisobi (sinov kaliti) bilan ma'lumot o'zgartirib bo'lmaydi. "
                                                "1C so'rovlarini sinash uchun: POST /api/v1/sync/from-1c — sinov rejimida ishlaydi.")


async def get_optional_current_user(
        bearer_credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
        request: Request,
        session: Annotated[AsyncSession, Depends(get_async_session)]
) -> User | None:
    token = bearer_credentials.credentials if bearer_credentials else None
    if not token:
        token = request.headers.get("X-API-KEY")
    if not token:
        return None
    try:
        user = await get_current_user(token, session)
        return user
    except HTTPException:
        return None
