"""Frontend uchun 1C proxy: /proxy-1c?target=<base_url>&path=<path>

React frontend (frontend/src/lib/api.ts) 1C so'rovlarini shu manzilga
yuboradi; Authorization (1C Basic auth) va boshqa headerlar brauzerdan
o'zgarishsiz 1C serverga uzatiladi. Xatti-harakati frontend/start.mjs dagi
Node proxy bilan bir xil: istalgan method, body, redirectga ergashish,
javobdan content-encoding/transfer-encoding/www-authenticate olib tashlanadi.
Har bir so'rov API loglariga (hamda upstream iziga) yoziladi.
"""
import asyncio
import ipaddress
import os
import socket
import time
from urllib.parse import unquote, urlsplit

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import PlainTextResponse, StreamingResponse
from starlette.background import BackgroundTask

from apps.api_log import service as api_log

router = APIRouter(tags=["1C Proxy"])


def _env_float(name: str, default: float) -> float:
    try:
        value = float(os.getenv(name, "") or default)
        return value if value > 0 else default
    except ValueError:
        return default


ONEC_READ_TIMEOUT = _env_float("ONEC_TIMEOUT", 120.0)
ONEC_CONNECT_TIMEOUT = _env_float("ONEC_CONNECT_TIMEOUT", 10.0)
ONEC_TIMEOUT = httpx.Timeout(ONEC_READ_TIMEOUT, connect=ONEC_CONNECT_TIMEOUT)

_DROP_REQUEST_HEADERS = {"host", "connection", "content-length", "transfer-encoding", "accept-encoding"}
_DROP_RESPONSE_HEADERS = {
    "content-encoding", "transfer-encoding", "content-length", "connection", "keep-alive",
    "www-authenticate", "proxy-authenticate",
}

_ALLOW_LOCAL = os.getenv("PROXY_1C_ALLOW_LOCAL", "").lower() in ("1", "true", "yes")


def _is_forbidden_ip(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    return addr.is_loopback or addr.is_link_local or addr.is_unspecified or addr.is_multicast


async def _target_is_allowed(host: str) -> bool:
    if _ALLOW_LOCAL:
        return True
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except socket.gaierror:
        return True
    return not any(_is_forbidden_ip(info[4][0]) for info in infos)


def _describe_httpx_error(exc: httpx.HTTPError) -> tuple[int, str]:
    if isinstance(exc, httpx.ConnectTimeout):
        return 504, f"1C serverga {ONEC_CONNECT_TIMEOUT:g} soniyada ulanib bo'lmadi"
    if isinstance(exc, httpx.TimeoutException):
        return 504, f"1C server {ONEC_READ_TIMEOUT:g} soniya ichida javob bermadi"
    return 502, f"1C server bilan aloqa xatosi ({type(exc).__name__})"


@router.api_route(
    "/proxy-1c",
    methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    include_in_schema=False,
)
async def proxy_1c(request: Request):
    encoded = request.query_params.get("target")
    if not encoded:
        return PlainTextResponse("Missing target", status_code=400)

    target_base = unquote(encoded)
    path = request.query_params.get("path") or "/"
    target_url = (target_base[:-1] if target_base.endswith("/") else target_base) + path

    parts = urlsplit(target_url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return PlainTextResponse("Invalid target", status_code=400)
    if not await _target_is_allowed(parts.hostname):
        return PlainTextResponse("Forbidden target", status_code=403)

    headers = {k: v for k, v in request.headers.items() if k.lower() not in _DROP_REQUEST_HEADERS}
    headers["accept-encoding"] = "gzip, deflate"
    has_body = request.method not in ("GET", "HEAD")
    req_body = await request.body() if has_body else None

    started = time.perf_counter()
    client = httpx.AsyncClient(timeout=ONEC_TIMEOUT, follow_redirects=True)
    try:
        upstream = await client.send(
            client.build_request(
                request.method,
                target_url,
                headers=headers,
                content=req_body if has_body else None,
            ),
            stream=True,
        )
    except httpx.HTTPError as exc:
        await client.aclose()
        duration_ms = (time.perf_counter() - started) * 1000
        status_code, message = _describe_httpx_error(exc)
        asyncio.create_task(api_log.log_outgoing(
            method=request.method,
            url=target_url,
            status_code=status_code,
            duration_ms=duration_ms,
            request_body=req_body,
            error=f"{type(exc).__name__}: {message}",
            note="proxy-1c",
            request_headers=headers,
        ))
        return PlainTextResponse(f"Proxy error: {message}", status_code=status_code)
    except Exception as exc:
        await client.aclose()
        duration_ms = (time.perf_counter() - started) * 1000
        asyncio.create_task(api_log.log_outgoing(
            method=request.method,
            url=target_url,
            status_code=502,
            duration_ms=duration_ms,
            request_body=req_body,
            error=f"{type(exc).__name__}: {exc}",
            note="proxy-1c",
            request_headers=headers,
        ))
        return PlainTextResponse(f"Proxy error: {exc or 'unknown'}", status_code=502)

    resp_headers_raw = dict(upstream.headers)
    clean_headers = {k: v for k, v in upstream.headers.items() if k.lower() not in _DROP_RESPONSE_HEADERS}
    captured = bytearray()
    capture_limit = api_log.body_limit() + 1024
    total_bytes = 0

    async def _stream():
        nonlocal total_bytes
        async for chunk in upstream.aiter_bytes():
            total_bytes += len(chunk)
            if len(captured) < capture_limit:
                captured.extend(chunk[: capture_limit - len(captured)])
            yield chunk

    async def _finish():
        duration_ms = (time.perf_counter() - started) * 1000
        await upstream.aclose()
        await client.aclose()
        await api_log.log_outgoing(
            method=request.method,
            url=target_url,
            status_code=upstream.status_code,
            duration_ms=duration_ms,
            request_body=req_body,
            response_body=bytes(captured) if captured else None,
            note="proxy-1c",
            request_headers=headers,
            response_headers=resp_headers_raw,
            response_size=total_bytes,
        )

    return StreamingResponse(
        _stream(),
        status_code=upstream.status_code,
        headers=clean_headers,
        background=BackgroundTask(_finish),
    )
