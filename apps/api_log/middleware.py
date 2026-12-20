"""Kiruvchi so'rovlarni to'liq logga yozuvchi middleware.

Tezlik shartlari (ataylab qat'iy):
  * log yozish **fon vazifasi** — so'rov uni kutmaydi;
  * katta oqimlar (ZIP yuklash, baza eksporti, >1 MB javoblar, SSE) ushlanmaydi —
    ular avvalgidek oqib o'tadi;
  * matnli / JSON so'rov va javoblar to'liq (body_limit gacha, standart 32 KB)
    ushlanadi, maxfiy sarlavha va maydonlar yashiriladi;
  * xatolar (4xx/5xx va kutilmagan istisnolar) umumiy buferga ham, alohida
    3 kunlik xatolar omboriga ham yoziladi;
  * o'chirilgan bo'lsa (`API_LOG_ENABLED=false`) middleware darhol chiqadi.
"""

import asyncio
import time
import traceback

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from apps.api_log import service

# Log yozilmaydigan yo'llar: shovqin va katta oqimlar
SKIP_PREFIXES = (
    "/static", "/docs", "/redoc", "/openapi.json", "/favicon",
    "/retail-admin/api-logs",          # sahifaning o'zi loglarni to'ldirmasin
    "/api/v1/api-logs",                # API log endpointi o'zini loglamasin
    "/api/v1/device-errors",           # qurilma telemetriyasi API logni to'ldirmasin
    "/api/v1/app/download",            # katta ZIP oqimi
    "/api/v1/database/export",         # baza dump'i
    "/health", "/metrics",
)
TEXTUAL = (
    "application/json", "+json", "text/", "application/xml", "+xml",
    "application/x-www-form-urlencoded",
)
# Xotirani himoya qilish uchun maksimal ushlanadigan hajm (1 MB)
MAX_CAPTURE_BYTES = 1_048_576


def _is_textual(headers) -> bool:
    ctype = (headers.get("content-type") or "").lower()
    if "text/event-stream" in ctype:
        return False
    return any(t in ctype for t in TEXTUAL)


def _content_length(headers) -> int | None:
    raw_len = headers.get("content-length")
    if raw_len is None:
        return None
    try:
        return int(raw_len)
    except ValueError:
        return None


def _capturable_request(request) -> bool:
    clen = _content_length(request.headers)
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        if clen is not None and clen > MAX_CAPTURE_BYTES:
            return False
        if clen == 0:
            return False
        return _is_textual(request.headers) or clen is not None
    # GET/HEAD bo'lsa ham ba'zi 1C/mobil mijozlar kichik JSON body yuborishi mumkin
    if clen is not None and 0 < clen <= MAX_CAPTURE_BYTES and _is_textual(request.headers):
        return True
    return False


def _capturable_response(headers) -> tuple[bool, str | None]:
    """(ushlash_mumkinmi, o'tkazib_yuborish_izohi)."""
    if not _is_textual(headers):
        return False, None
    clen = _content_length(headers)
    if clen is not None:
        if clen > MAX_CAPTURE_BYTES:
            return False, f"<katta javob: {clen} bayt, o'tkazib yuborildi>"
        return True, None
    # Content-Length bo'lmasa faqat JSON javoblarni xavfsiz o'qiymiz
    ctype = (headers.get("content-type") or "").lower()
    if "json" in ctype:
        return True, None
    return False, None


def _client_ip(request) -> str | None:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        first = fwd.split(",")[0].strip()
        if first:
            return first
    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip()
    return request.client.host if request.client else None


class ApiLogMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        path = request.url.path
        if not service.enabled() or path.startswith(SKIP_PREFIXES):
            return await call_next(request)

        req_body = None
        req_size = _content_length(request.headers)
        if _capturable_request(request):
            try:
                raw = await request.body()
                if raw:
                    req_size = len(raw)
                    req_body = raw if len(raw) <= MAX_CAPTURE_BYTES else f"<katta so'rov: {len(raw)} bayt>"
            except Exception:
                req_body = None

        full_url = str(request.url)
        client = _client_ip(request)
        user_agent = request.headers.get("user-agent")
        req_headers = service.redact_headers(dict(request.headers))
        source = service.classify_source(path, request.headers)

        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception as e:
            tb_text = traceback.format_exc()
            asyncio.create_task(service.push({
                "direction": "in",
                "source": source,
                "method": request.method,
                "path": path,
                "full_url": full_url,
                "query": request.url.query or None,
                "status_code": 500,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                "client": client,
                "user_agent": user_agent,
                "request_body": service.clip_body(req_body),
                "response_body": None,
                "headers": req_headers,
                "response_headers": None,
                "error": f"{type(e).__name__}: {str(e)}"[:500],
                "traceback": tb_text[-4000:] if tb_text else None,
            }))
            raise

        duration_ms = (time.perf_counter() - started) * 1000

        # Javob tanasi: matnli va 1 MB gacha bo'lsa to'liq ushlanadi
        resp_body = None
        resp_size = response.headers.get("content-length")
        should_capture, skip_note = _capturable_response(response.headers)
        if should_capture:
            chunks = [chunk async for chunk in response.body_iterator]
            payload = b"".join(chunks)
            resp_size = str(len(payload))
            if len(payload) <= MAX_CAPTURE_BYTES:
                resp_body = payload
            else:
                resp_body = f"<katta javob: {len(payload)} bayt, o'tkazib yuborildi>"
            response = Response(
                content=payload,
                status_code=response.status_code,
                headers=dict(response.headers),
                media_type=response.media_type,
            )
        elif skip_note:
            resp_body = skip_note

        route_obj = request.scope.get("route")
        route_tmpl = getattr(route_obj, "path", None)
        resp_headers = service.redact_headers(dict(response.headers))
        asyncio.create_task(service.push({
            "direction": "in",
            "source": source,
            "method": request.method,
            "path": path,
            "route": route_tmpl,
            "full_url": full_url,
            "query": request.url.query or None,
            "status_code": response.status_code,
            "duration_ms": round(duration_ms, 1),
            "client": client,
            "user_agent": user_agent,
            "request_size": req_size,
            "request_body": service.clip_body(req_body),
            "response_body": service.clip_body(resp_body),
            "response_size": resp_size,
            "response_content_type": response.headers.get("content-type"),
            "headers": req_headers,
            "response_headers": resp_headers,
        }))
        return response
