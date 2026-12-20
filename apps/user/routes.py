from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import exc, select
from starlette import status
import asyncio

from apps.user import schemas
from apps.user.authentication import authenticate, create_access_token, create_jwt_tokens
from apps.user.di import get_current_user, get_current_user_by_token, account_block_reason
from apps.user import supervisor
from apps.user.jwt_handler import SUPERVISOR_GRANT_MINUTES, create_supervisor_grant, verify_refresh_token
from apps.user.models import User, UserStatus, UserType
from apps.user.schemas import (
    LoginRequest, TokenResponse, UserCreate, JwtTokenResponse, RefreshTokenRequest,
    SupervisorVerifyRequest, SupervisorVerifyResponse,
)
from apps.activity.services.activity_service import ActivityService
from config.database import get_async_session
from config.redis import rate_limit_check
from config.security import get_password_hash, get_password_hash_async, verify_password, verify_password_async
from config import tenancy
from apps.user.di import control_user_to_user
from config.tasks import spawn

router = APIRouter(
    prefix="/authentication",
    tags=["Authentication"],
)


# ---------- multi-tenant login: login → qaysi kompaniya bazasi ----------
class _LoginResult:
    def __init__(self, user: User, tenant_id: int | None, superadmin: bool,
                 blocked: str | None = None):
        self.user, self.tenant_id, self.superadmin = user, tenant_id, superadmin
        self.blocked = blocked


async def authenticate_any(login: str, password: str, fcm_token: str | None) -> _LoginResult | None:
    """Foydalanuvchini QAYSI bazada ekanini topib tekshiradi:
    1) markaziy SUPERADMIN (control_users); 2) markaziy indeks/tenantlarni
    aylanish → o'sha tenant bazasida `authenticate`. Topilmasa None."""
    cu = await tenancy.get_control_user(login)
    if cu is not None:
        if not await verify_password_async(password, cu.password):
            return None
        return _LoginResult(control_user_to_user(cu), None, True)
    tid = await tenancy.resolve_login_tenant(login)
    if tid is None:
        return None
    key = login.strip()
    async with tenancy.tenant_session(tid) as session:
        present = (await session.execute(select(User.id).where(
            (User.username == key) | (User.email == key)).limit(1))).first()
    if present is None:
        # Indeks eskirgan (foydalanuvchi boshqa bazaga ko'chgan / o'chirilgan): tenantlarni
        # aylanib qidiriladi, topilsa indeks tuzatiladi
        found = await tenancy.scan_user_tenant(login)
        if found is None:
            return None
        tid = found[0]
    async with tenancy.tenant_session(tid) as session:
        user = await authenticate(login, password, fcm_token, session)
        if user is None:
            return None
        blocked = await account_block_reason(user, session, tid)
        return _LoginResult(user, tid, False, blocked)


@router.post(
    "/register", status_code=status.HTTP_201_CREATED,
    response_model=schemas.UserRead
)
async def register(
        user_create: UserCreate,
        session: AsyncSession = Depends(get_async_session)
):
    tid = tenancy.effective_tenant_id()
    if tid is not None:
        try:
            await tenancy.claim_login(user_create.username, user_create.email, tid)
        except tenancy.LoginTaken as ex:
            raise HTTPException(status_code=409, detail=ex.message)
    try:
        username = user_create.username
        password = user_create.password
        user = User(
            username=username,
            email=user_create.email,
            password=await get_password_hash_async(password),
            user_type=UserType.ADMIN,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
        if tid is not None:
            await tenancy.index_user(user.username, user.email, tid, user.id)
        spawn(
            asyncio.to_thread(ActivityService.log, "user_registered", {
                "uz": f"Foydalanuvchi ro'yxatdan o'tdi {user.username}",
                "ru": f"Пользователь зарегистрирован {user.username}",
                "en": f"User registered {user.username}",
            })
        )
        return user
    except exc.IntegrityError as e:
        print(e)
        await session.rollback()
        if tid is not None:
            await tenancy.release_login(user_create.username, tid)
        raise HTTPException(status_code=400, detail="Username already exists")
    except Exception as e:
        await session.rollback()
        if tid is not None:
            await tenancy.release_login(user_create.username, tid)
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/login-legacy", response_model=TokenResponse)
async def login_legacy(
        login_request: LoginRequest,
        request: Request,
):
    client_ip = request.client.host if request.client else "unknown"
    if not await rate_limit_check(f"ratelimit:login:{client_ip}", max_requests=30, window_seconds=60):
        raise HTTPException(status_code=429, detail="Too many login attempts. Please try again later.")

    try:
        username = login_request.email
        password = login_request.password
        fcm_token = login_request.firebase_token
        found = await authenticate_any(username, password, fcm_token)
        if found is None:
            raise HTTPException(
                status_code=401, detail="Incorrect username or password"
            )
        user = found.user
        if found.blocked:
            raise HTTPException(status_code=403, detail=found.blocked)
        if user.user_status == UserStatus.BLOCKED:
            raise HTTPException(
                status_code=400, detail="Account is not active"
            )

        if found.superadmin:
            raise HTTPException(
                status_code=400,
                detail="SUPERADMIN uchun legacy token yo'q — /authentication/login (JWT) ishlating")
        async with tenancy.tenant_session(found.tenant_id) as session:
            token = await create_access_token(user, session)
        spawn(
            asyncio.to_thread(ActivityService.log, "user_login", {
                "uz": f"Foydalanuvchi tizimga kirdi (legacy) {user.username}",
                "ru": f"Пользователь вошел в систему (legacy) {user.username}",
                "en": f"User logged in (legacy) {user.username}",
            })
        )
        return token

    except HTTPException as e:
        print("Authentication failed for user:", e)
        raise
    except Exception as e:
        print("Unexpected error occurred:",     e)
        raise HTTPException(status_code=500, detail="Internal Server Error")



@router.post("/login", response_model=JwtTokenResponse)
async def login(
        login_request: LoginRequest,
        request: Request,
):
    client_ip = request.client.host if request.client else "unknown"
    if not await rate_limit_check(f"ratelimit:login:{client_ip}", max_requests=30, window_seconds=60):
        raise HTTPException(status_code=429, detail="Too many login attempts. Please try again later.")

    try:
        username = login_request.email
        password = login_request.password
        fcm_token = login_request.firebase_token
        found = await authenticate_any(username, password, fcm_token)
        if found is None:
            raise HTTPException(
                status_code=401, detail="Incorrect username or password"
            )
        user = found.user
        if found.blocked:
            raise HTTPException(status_code=403, detail=found.blocked)
        if user.user_status == UserStatus.BLOCKED:
            raise HTTPException(
                status_code=400, detail="Account is not active"
            )

        tokens = await create_jwt_tokens(user, tenant_id=found.tenant_id, superadmin=found.superadmin)
        spawn(
            asyncio.to_thread(ActivityService.log, "user_login", {
                "uz": f"Foydalanuvchi tizimga kirdi {user.username}",
                "ru": f"Пользователь вошел в систему {user.username}",
                "en": f"User logged in {user.username}",
            })
        )
        return tokens

    except HTTPException:
        raise
    except Exception as e:
        print(f"LOGIN ERROR: {type(e).__name__}: {e}")
        raise HTTPException(status_code=500, detail="Internal Server Error")


SUPERVISOR_TYPES = (UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER)


@router.post("/verify-supervisor", response_model=SupervisorVerifyResponse)
async def verify_supervisor(
        body: SupervisorVerifyRequest,
        request: Request,
        current_user: User = Depends(get_current_user_by_token),
        session: AsyncSession = Depends(get_async_session),
):
    """Rahbar tasdig'i: kassa dasturi himoyalangan amaldan oldin MANAGER/ADMIN/SUPERADMIN
    login-parolini tekshiradi. Kassirning tokeni bilan chaqiriladi; javobda TOKEN YO'Q,
    sessiya almashmaydi. Rahbar shu kompaniyaniki bo'lishi shart (SUPERADMIN — hammasiga).
    ASOSIY KASSIR (`is_main_cashier`) ham qabul qilinadi — javobda `scope: "shift"`: smena
    ochish/yopish va X/Z hisobot; sozlamalar, sotuv nuqtasi uchun rahbar (`scope: "full"`) kerak. Kiosk
    rejimi (yoqish/o'chirish, dasturdan chiqish) — filial asosiy kassirga «Kiosk» bo'limini bergan bo'lsa
    (`settings_access`) asosiy kassir ham tasdiqlaydi; buni kassa dasturi `scope` bo'yicha hal qiladi.
    `action` berilsa grant shu amalga bog'lanadi va BIR MARTALIK bo'ladi (ishlatilgach qayta ochmaydi).
    `action: "return"` — oddiy kassirning qaytarishi: asosiy kassir, SUPERVISOR, MANAGER, ADMIN, CEO
    yoki SUPERADMIN tasdiqlaydi.
    401 — login/parol noto'g'ri; 403 — hisob faol emas, rahbar emas yoki boshqa kompaniya;
    429 — bir IP dan daqiqasiga 20 urinishdan ko'p."""
    client_ip = request.client.host if request.client else "unknown"
    if not await rate_limit_check(f"ratelimit:supervisor:{client_ip}", max_requests=20, window_seconds=60):
        raise HTTPException(status_code=429, detail="Juda ko'p urinish. Bir daqiqadan keyin qayta urinib ko'ring.")
    found = await authenticate_any(body.login.strip(), body.password, None)
    if found is None:
        raise HTTPException(status_code=401, detail="Login yoki parol noto'g'ri")
    user = found.user
    if found.blocked:
        raise HTTPException(status_code=403, detail=found.blocked)
    if not found.superadmin:
        tid = tenancy.current_tenant_id()
        if tid is not None and found.tenant_id != tid:
            raise HTTPException(status_code=403, detail="Bu rahbar boshqa kompaniyaga tegishli")
        # Huquq qarori shu kompaniya bazasidagi HOZIRGI holat bo'yicha: login keshi (10 daqiqa)
        # asosiy kassir belgisi, rol yoki holat endigina o'zgargan bo'lsa eskirgan bo'lishi mumkin.
        fresh = (await session.execute(select(
            User.user_type, User.user_status, User.is_main_cashier, User.company_id, User.branch_id,
        ).where(User.id == user.id))).first()
        if fresh is not None:
            user.user_type, user.user_status, user.is_main_cashier, user.company_id, user.branch_id = fresh
    if user.user_status == UserStatus.BLOCKED:
        raise HTTPException(status_code=403, detail="Bu hisob faol emas")
    main_cashier = bool(getattr(user, "is_main_cashier", False))
    action = (body.action or "").strip().lower() or None
    if action == supervisor.ACTION_RETURN:
        if user.user_type not in supervisor.RETURN_APPROVER_TYPES and not main_cashier:
            raise HTTPException(status_code=403, detail="Bu hisob qaytarishni tasdiqlay olmaydi (asosiy kassir, supervayzer, menejer, admin yoki superadmin kerak)")
    elif user.user_type not in SUPERVISOR_TYPES and not main_cashier:
        raise HTTPException(status_code=403, detail="Bu hisobda rahbar huquqi yo'q (MANAGER, ADMIN, SUPERADMIN yoki asosiy kassir kerak)")
    scope = "full" if user.user_type in SUPERVISOR_TYPES else ("shift" if main_cashier else "return")
    if not found.superadmin:
        if (current_user.company_id is not None and user.company_id is not None
                and current_user.company_id != user.company_id):
            raise HTTPException(status_code=403, detail="Bu rahbar boshqa kompaniyaga tegishli")
    what = f" — {action}" if action else ""
    spawn(
        asyncio.to_thread(ActivityService.log, "supervisor_verify", {
            "uz": f"{user.username} kassada tasdiqladi (kassir: {current_user.username}){what}",
            "ru": f"{user.username} подтвердил на кассе (кассир: {current_user.username}){what}",
            "en": f"{user.username} confirmed at the till (cashier: {current_user.username}){what}",
        })
    )
    full_name = " ".join(x for x in [getattr(user, "first_name", None), getattr(user, "last_name", None)] if x) or None
    claims = {
        "sub": str(user.id), "username": user.username, "user_type": user.user_type.value,
        "tid": found.tenant_id, "sa": found.superadmin,
        "cashier": current_user.id, "scope": scope, "main_cashier": main_cashier,
    }
    if action:
        # Yangi kassa: grant shu amalga bog'langan va bir martalik
        claims.update({"act": action, "once": True, "name": full_name or user.username})
    grant = create_supervisor_grant(claims)
    return SupervisorVerifyResponse(user_id=user.id, username=user.username, full_name=full_name,
                                    user_type=user.user_type.value, scope=scope, grant_token=grant,
                                    grant_expires_in=SUPERVISOR_GRANT_MINUTES * 60,
                                    action=action, once=bool(action))


@router.post("/refresh-token", response_model=JwtTokenResponse)
async def refresh_token_endpoint(
        refresh_request: RefreshTokenRequest,
):
    try:
        payload = verify_refresh_token(refresh_request.refresh_token)
        if payload is None:
            raise HTTPException(status_code=401, detail="Invalid or expired refresh token")

        user_id = int(payload["sub"])
        if payload.get("sa"):
            # Markaziy SUPERADMIN
            cu = await tenancy.get_control_user_by_id(user_id)
            if cu is None:
                raise HTTPException(status_code=401, detail="User not found")
            if (cu.user_status or "ACTIVE") == "BLOCKED":
                raise HTTPException(status_code=400, detail="Account is not active")
            return await create_jwt_tokens(control_user_to_user(cu), superadmin=True)

        # Refresh token qaysi kompaniya bazasiniki — `tid`
        tid = payload.get("tid") or tenancy.effective_tenant_id()
        if tid is None:
            raise HTTPException(status_code=401, detail="Invalid or expired refresh token")
        async with tenancy.tenant_session(int(tid)) as session:
            query = select(User).where(User.id == user_id)
            result = await session.execute(query)
            user = result.scalar_one_or_none()

            if user is None:
                raise HTTPException(status_code=401, detail="User not found")
            if user.user_status == UserStatus.BLOCKED:
                raise HTTPException(status_code=400, detail="Account is not active")
            block = await account_block_reason(user, session, int(tid))
            if block:
                raise HTTPException(status_code=403, detail=block)

            tokens = await create_jwt_tokens(user, tenant_id=int(tid))
        spawn(
            asyncio.to_thread(ActivityService.log, "user_login", {
                "uz": f"Foydalanuvchi token yangiladi (JWT) {user.username}",
                "ru": f"Пользователь обновил токен (JWT) {user.username}",
                "en": f"User refreshed token (JWT) {user.username}",
            })
        )
        return tokens
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail="Internal Server Error")


@router.get("/profile", response_model=schemas.UserResponse)
async def get_user_profile(
        current_user: User = Depends(get_current_user_by_token)
):
    """
    Get the profile of the currently authenticated user.
    """
    return current_user


@router.get("/logout")
async def logout():
    pass
