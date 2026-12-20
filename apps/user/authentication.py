import asyncio
import time

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from apps.user.models import User, UserType, UserStatus, AccessToken
from apps.user.jwt_handler import create_access_token as create_jwt_access, create_refresh_token
from config.security import verify_password, needs_rehash, rehash_password
from config.redis import cache_get, cache_set_multi, cache_delete
from config.database import async_session_maker

USER_CACHE_TTL = 600
USER_CACHE_PREFIX = "user:login:"


def _user_cache_key(value: str) -> str:
    return f"{USER_CACHE_PREFIX}{value.lower().strip()}"


def _build_cache_data(user: User) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "password": user.password,
        "user_type": user.user_type.value,
        "user_status": user.user_status.value if user.user_status else "ACTIVE",
        "fcm_token": user.fcm_token,
    }


def _user_from_cache(cached: dict) -> User:
    user = User()
    user.id = cached["id"]
    user.username = cached["username"]
    user.email = cached.get("email")
    user.password = cached["password"]
    user.user_type = UserType(cached["user_type"])
    user.user_status = UserStatus(cached["user_status"])
    user.fcm_token = cached.get("fcm_token")
    return user


async def _upgrade_hash_bg(user_id: int, plain_password: str):
    try:
        async with async_session_maker() as session:
            result = await session.execute(select(User).where(User.id == user_id))
            user = result.scalar_one_or_none()
            if user and needs_rehash(user.password):
                user.password = rehash_password(plain_password)
                session.add(user)
                await session.commit()
    except Exception:
        pass


async def authenticate(username: str, password: str, fcm_token: str | None, session: AsyncSession) -> User | None:
    t0 = time.perf_counter()
    cache_key = _user_cache_key(username)
    cached = await cache_get(cache_key)
    t1 = time.perf_counter()

    if cached and verify_password(password, cached["password"]):
        t2 = time.perf_counter()
        print(f"[AUTH] CACHE HIT | cache_get={((t1-t0)*1000):.0f}ms verify={((t2-t1)*1000):.0f}ms total={((t2-t0)*1000):.0f}ms")
        if cached.get("user_status") == "BLOCKED":
            return None
        if fcm_token is not None and fcm_token != cached.get("fcm_token"):
            asyncio.create_task(_update_fcm_bg(cached["id"], fcm_token))
        return _user_from_cache(cached)

    query = select(User).where(
        (User.username == username) | (User.email == username))
    result = await session.execute(query)
    t2 = time.perf_counter()
    user: User = result.scalar_one_or_none()
    if not user:
        print(f"[AUTH] NOT FOUND | cache_get={((t1-t0)*1000):.0f}ms db_query={((t2-t1)*1000):.0f}ms")
        return None
    if not verify_password(password, user.password):
        print(f"[AUTH] WRONG PWD | cache_get={((t1-t0)*1000):.0f}ms db_query={((t2-t1)*1000):.0f}ms")
        return None
    t3 = time.perf_counter()

    if fcm_token is not None:
        user.fcm_token = fcm_token
        session.add(user)
        await session.commit()

    if needs_rehash(user.password):
        asyncio.create_task(_upgrade_hash_bg(user.id, password))

    t4 = time.perf_counter()
    cache_data = _build_cache_data(user)
    keys = {_user_cache_key(user.username): cache_data}
    if user.email:
        keys[_user_cache_key(user.email)] = cache_data
    asyncio.create_task(cache_set_multi(keys, USER_CACHE_TTL))

    print(f"[AUTH] CACHE MISS | cache={((t1-t0)*1000):.0f}ms db={((t2-t1)*1000):.0f}ms pwd={((t3-t2)*1000):.0f}ms save={((t4-t3)*1000):.0f}ms total={((t4-t0)*1000):.0f}ms")
    return user


async def _update_fcm_bg(user_id: int, fcm_token: str):
    try:
        async with async_session_maker() as session:
            result = await session.execute(select(User).where(User.id == user_id))
            user = result.scalar_one_or_none()
            if user:
                user.fcm_token = fcm_token
                session.add(user)
                await session.commit()
    except Exception:
        pass



async def create_access_token(user: User, session: AsyncSession) -> AccessToken | None:
    access_token = AccessToken(user=user)
    session.add(access_token)
    await session.commit()
    await session.refresh(access_token)
    return access_token


async def create_jwt_tokens(user: User) -> dict:
    token_data = {
        "sub": str(user.id),
        "username": user.username,
        "user_type": user.user_type.value,
    }
    jwt_access = create_jwt_access(token_data)
    refresh = create_refresh_token(token_data)

    return {
        "access_token": jwt_access,
        "refresh_token": refresh,
    }
