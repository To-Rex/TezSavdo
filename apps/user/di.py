from datetime import datetime
from typing import Annotated, Optional
import asyncio

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession
from starlette import status

from apps.user.models import User, UserType, UserStatus, AccessToken
from apps.company.models import Company
from apps.branch.models import Branch
from apps.user.jwt_handler import verify_access_token, is_jwt_token
from config.database import get_async_session
from config.redis import cache_get, cache_set, cache_delete

SESSION_CACHE_TTL = 600
SESSION_CACHE_PREFIX = "user:session:"

bearer_scheme = HTTPBearer(auto_error=False)


def _user_to_cache(user: User) -> dict:
    data = {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "phone_number": user.phone_number,
        "user_type": user.user_type.value if user.user_type else "USER",
        "user_status": user.user_status.value if user.user_status else "ACTIVE",
        "company_id": user.company_id,
        "branch_id": user.branch_id,
        "manager_id": user.manager_id,
        "user_1c_id": user.user_1c_id,
        "user_1c_login": user.user_1c_login,
        "user_1c_password": user.user_1c_password,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }
    if user.company_rel:
        c = user.company_rel
        data["_company"] = {
            "id": c.id, "name": c.name, "inn": c.inn,
            "base_url": c.base_url, "asl_belgi_token": c.asl_belgi_token,
            "created_at": c.created_at.isoformat() if c.created_at else None,
        }
    if user.branch_rel:
        b = user.branch_rel
        data["_branch"] = {
            "id": b.id, "name": b.name, "company_id": b.company_id,
            "created_at": b.created_at.isoformat() if b.created_at else None,
        }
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
            mc = m.company_rel
            mgr["_company"] = {
                "id": mc.id, "name": mc.name, "inn": mc.inn,
                "base_url": mc.base_url, "asl_belgi_token": mc.asl_belgi_token,
                "created_at": mc.created_at.isoformat() if mc.created_at else None,
            }
        if m.branch_rel:
            mb = m.branch_rel
            mgr["_branch"] = {
                "id": mb.id, "name": mb.name, "company_id": mb.company_id,
                "created_at": mb.created_at.isoformat() if mb.created_at else None,
            }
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
    user.user_type = UserType(data.get("user_type", "USER"))
    user.user_status = UserStatus(data.get("user_status", "ACTIVE"))
    user.company_id = data.get("company_id")
    user.branch_id = data.get("branch_id")
    user.manager_id = data.get("manager_id")
    user.user_1c_id = data.get("user_1c_id")
    user.user_1c_login = data.get("user_1c_login")
    user.user_1c_password = data.get("user_1c_password")
    user.created_at = datetime.fromisoformat(data["created_at"]) if data.get("created_at") else None

    if "_company" in data:
        c = Company()
        c.id = data["_company"]["id"]
        c.name = data["_company"]["name"]
        c.inn = data["_company"].get("inn")
        c.base_url = data["_company"].get("base_url")
        c.asl_belgi_token = data["_company"].get("asl_belgi_token")
        c.created_at = datetime.fromisoformat(data["_company"]["created_at"]) if data["_company"].get("created_at") else None
        user.company_rel = c

    if "_branch" in data:
        b = Branch()
        b.id = data["_branch"]["id"]
        b.name = data["_branch"]["name"]
        b.company_id = data["_branch"].get("company_id")
        b.created_at = datetime.fromisoformat(data["_branch"]["created_at"]) if data["_branch"].get("created_at") else None
        user.branch_rel = b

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
            mc = Company()
            mc.id = mgr["_company"]["id"]
            mc.name = mgr["_company"]["name"]
            mc.inn = mgr["_company"].get("inn")
            mc.base_url = mgr["_company"].get("base_url")
            mc.asl_belgi_token = mgr["_company"].get("asl_belgi_token")
            mc.created_at = datetime.fromisoformat(mgr["_company"]["created_at"]) if mgr["_company"].get("created_at") else None
            m.company_rel = mc
        if "_branch" in mgr:
            mb = Branch()
            mb.id = mgr["_branch"]["id"]
            mb.name = mgr["_branch"]["name"]
            mb.company_id = mgr["_branch"].get("company_id")
            mb.created_at = datetime.fromisoformat(mgr["_branch"]["created_at"]) if mgr["_branch"].get("created_at") else None
            m.branch_rel = mb
        user.manager = m

    return user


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


async def _resolve_user_cached(user_id: int, session: AsyncSession) -> User | None:
    cache_key = f"{SESSION_CACHE_PREFIX}{user_id}"
    cached = await cache_get(cache_key)

    if cached:
        return _cache_to_user(cached)

    user = await _resolve_user_by_id(user_id, session)
    if user is not None:
        asyncio.create_task(cache_set(cache_key, _user_to_cache(user), SESSION_CACHE_TTL))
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
            user = await _resolve_user_cached(int(payload["sub"]), session)
            if user is not None:
                return user
        raise HTTPException(status_code=401)

    user = await _resolve_user_by_legacy_token(token, session)
    if user is None:
        raise HTTPException(status_code=401)
    return user


async def get_current_user_by_token(
        bearer_credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
        request: Request,
        session: Annotated[AsyncSession, Depends(get_async_session)]
):
    token = bearer_credentials.credentials if bearer_credentials else None
    if not token:
        token = request.headers.get("X-API-KEY")
    user = await get_current_user(token, session)
    return user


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
