import base64
import hashlib
import json
import asyncio
import time

from apps.api_log import service as api_log

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from httpx import AsyncClient

from apps.user.di import get_current_user_by_token
from apps.user.models import User
from config.redis import cache_get, cache_set
from config.tasks import spawn

router = APIRouter(
    prefix="/bridge",
    tags=["1C Bridge"],
)

BRIDGE_CACHE_TTL = 600
BRIDGE_CACHE_PREFIX = "bridge:onec:"


def _basic_auth_header(login: str, password: str) -> str:
    credentials = f"{login}:{password}"
    return f"Basic {base64.b64encode(credentials.encode()).decode()}"


def _cache_key(base_url: str, path: str, query: str) -> str:
    raw = f"{base_url}/{path}?{query}"
    return f"{BRIDGE_CACHE_PREFIX}{hashlib.md5(raw.encode()).hexdigest()}"


def _to_cached_response(resp) -> dict:
    headers = {
        k: v for k, v in resp.headers.items()
        if k.lower() not in ("transfer-encoding", "content-encoding", "content-length")
    }
    return {
        "status_code": resp.status_code,
        "content": base64.b64encode(resp.content).decode(),
        "headers": json.dumps(headers),
    }


def _from_cached_response(data: dict) -> Response:
    return Response(
        content=base64.b64decode(data["content"]),
        status_code=data["status_code"],
        headers=json.loads(data.get("headers", "{}")),
    )


async def _fetch_from_1c(method: str, target_url: str, auth_header: str, body: bytes | None = None):
    """1C ga so'rov. Natija API loglariga ham tushadi (fon vazifasi —
    so'rov uni kutmaydi)."""
    headers = {"authorization": auth_header}
    started = time.perf_counter()
    try:
        async with AsyncClient(timeout=30.0) as client:
            resp = await client.request(
                method=method,
                url=target_url,
                headers=headers,
                content=body,
            )
    except Exception as e:
        spawn(api_log.log_outgoing(
            method=method, url=target_url, status_code=None,
            duration_ms=(time.perf_counter() - started) * 1000,
            request_body=body, error=str(e)[:300], note="bridge",
        ))
        raise
    spawn(api_log.log_outgoing(
        method=method, url=target_url, status_code=resp.status_code,
        duration_ms=(time.perf_counter() - started) * 1000,
        request_body=body, response_body=resp.text, note="bridge",
    ))
    return resp


async def _revalidate_bg(cache_key: str, target_url: str, auth_header: str):
    try:
        resp = await _fetch_from_1c("GET", target_url, auth_header)
        if 200 <= resp.status_code < 300:
            await cache_set(cache_key, _to_cached_response(resp), BRIDGE_CACHE_TTL)
    except Exception:
        pass


@router.api_route(
    "/onec/{rest_of_path:path}",
    methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"],
)
async def bridge_to_1c(
    request: Request,
    rest_of_path: str,
    current_user: User = Depends(get_current_user_by_token),
):
    if not current_user.company_rel or not current_user.company_rel.base_url:
        raise HTTPException(status_code=400, detail="No 1C base_url configured for this company")

    base_url = current_user.company_rel.base_url.rstrip("/")
    # Kompaniya hisobi ustun; bo'sh bo'lsa — foydalanuvchining shaxsiy 1C logini.
    company = current_user.company_rel
    user_1c_login = (getattr(company, "onec_login", "") or "").strip() or current_user.user_1c_login
    user_1c_password = (getattr(company, "onec_password", "") or "").strip() or current_user.user_1c_password

    if not user_1c_login or not user_1c_password:
        raise HTTPException(status_code=400, detail="1C credentials not configured for this company or user")

    target_url = f"{base_url}/{rest_of_path.lstrip('/')}"
    if request.url.query:
        target_url += f"?{request.url.query}"

    auth_header = _basic_auth_header(user_1c_login, user_1c_password)

    if request.method == "GET":
        cache_key = _cache_key(base_url, rest_of_path, request.url.query)
        cached = await cache_get(cache_key)

        if cached:
            spawn(_revalidate_bg(cache_key, target_url, auth_header))
            return _from_cached_response(cached)

        resp = await _fetch_from_1c("GET", target_url, auth_header)
        spawn(cache_set(cache_key, _to_cached_response(resp), BRIDGE_CACHE_TTL))
        return Response(
            content=resp.content,
            status_code=resp.status_code,
            headers={
                k: v for k, v in resp.headers.items()
                if k.lower() not in ("transfer-encoding", "content-encoding", "content-length")
            },
        )

    body = await request.body() if request.method in ("POST", "PUT", "PATCH") else None
    resp = await _fetch_from_1c(request.method, target_url, auth_header, body)
    return Response(
        content=resp.content,
        status_code=resp.status_code,
        headers={
            k: v for k, v in resp.headers.items()
            if k.lower() not in ("transfer-encoding", "content-encoding", "content-length")
        },
    )
