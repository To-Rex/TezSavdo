"""Kiruvchi so'rovlarni logga yozuvchi middleware.

Tezlik shartlari (ataylab qat'iy):
  * log yozish **fon vazifasi** — so'rov uni kutmaydi;
  * tana chegaradan (`API_LOG_BODY_LIMIT`, standart 16 KB) kichik bo'lsa to'liq saqlanadi;
  * tana yozilmasa ham uning TURI va HAJMI yoziladi (`request_type/_size`, `response_type/_size`) — sahifa «-» o'rniga
    sababini ko'rsatadi (`service.body_note`: GET, fayl yuklash, Excel, HTML sahifa, bo'sh javob …);
  * tana katta (yoki hajmi oldindan noma'lum) bo'lsa ham tashlab yuborilmaydi: u **to'liq o'qilmaydi va xotirada
    yig'ilmaydi** — o'z yo'lida oqib o'tayotganda faqat boshidagi chegaragacha qismi nusxalanadi va logda
    «jami N bayt, qisqartirildi» belgisi bilan ko'rinadi. So'rov ham, javob ham (xato javoblari ham) shunday;
  * faqat matnli tanalar (JSON, text, XML, forma) — fayl yuklash (multipart), ZIP, rasm umuman ushlanmaydi;
  * uzoq oqimlar (SSE — `text/event-stream`) kuzatilmaydi: yozuv darhol, tanasiz yoziladi; katta HTML sahifalar
    (admin panel) ham avvalgidek tanasiz — ularning boshi tashxisga kerak emas;
  * texnik yo'llar (statik, docs, health, loglar sahifasining o'zi) chetlab o'tiladi;
  * o'chirilgan bo'lsa (`API_LOG_ENABLED=false`) middleware darhol chiqadi.
"""

import time

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from apps.api_log import service
from config.tasks import spawn

# Log yozilmaydigan yo'llar: shovqin va katta oqimlar
SKIP_PREFIXES = (
    "/static", "/docs", "/redoc", "/openapi.json", "/favicon", "/robots.txt",
    "/retail-admin/api-logs",          # sahifaning o'zi loglarni to'ldirmasin
    "/retail-admin/till-logs",         # «Jonli» rejimda har 10 soniyada yangilanadi
    "/api/v1/app/download",            # katta ZIP oqimi
    "/api/v1/database/export",         # baza dump'i
    "/health", "/metrics",
)
TEXTUAL = ("application/json", "text/", "application/xml", "application/x-www-form-urlencoded")
ENDLESS = ("text/event-stream",)       # tugamaydigan oqim — kuzatilmaydi
# Katta bo'lsa boshi ham olinmaydigan javoblar: sahifalar va ularning fayllari — API tashxisiga kerak emas,
# har sahifa ochilishida logni to'ldirardi (kichik bo'lsa avvalgidek to'liq yoziladi)
NO_HEAD = ("text/html", "text/css", "javascript")


def _textual(headers) -> bool:
    ctype = (headers.get("content-type") or "").lower()
    return any(t in ctype for t in TEXTUAL) and not any(t in ctype for t in ENDLESS)


def _length(headers) -> int | None:
    """`Content-Length` (bor va to'g'ri bo'lsa)."""
    try:
        value = int(headers.get("content-length"))
    except (TypeError, ValueError):
        return None
    return value if value >= 0 else None


def _capturable(headers) -> bool:
    """Tana kichik va matnli — to'liq saqlanadi."""
    size = _length(headers)
    return _textual(headers) and size is not None and size <= service.body_limit()


class _Head:
    """Oqib o'tayotgan tananing boshi: chegaragacha baytlar va jami hajm. Qolgani nusxalanmaydi."""

    __slots__ = ("limit", "data", "total")

    def __init__(self, limit: int):
        self.limit, self.data, self.total = limit, bytearray(), 0

    def feed(self, chunk) -> None:
        if not chunk:
            return
        if isinstance(chunk, str):
            chunk = chunk.encode("utf-8", errors="ignore")
        self.total += len(chunk)
        room = self.limit - len(self.data)
        if room > 0:
            self.data += chunk[:room]

    def text(self, declared: int | None = None) -> str | None:
        """Logga yoziladigan matn; hech narsa o'tmagan bo'lsa — None."""
        if not self.total:
            return None
        return service.clip_body(bytes(self.data), total=max(self.total, declared or 0))


class ApiLogMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        path = request.url.path
        if not service.enabled() or path.startswith(SKIP_PREFIXES):
            return await call_next(request)

        req_body = None
        req_head: _Head | None = None
        req_len = _length(request.headers)
        if request.method in ("POST", "PUT", "PATCH") and _textual(request.headers):
            if req_len is not None and req_len <= service.body_limit():
                try:
                    req_body = await request.body()
                except Exception:
                    req_body = None
            else:
                # Katta (yoki hajmi noma'lum) tana: o'zimiz o'qimaymiz — ilova o'qiyotganda boshini olib qolamiz
                req_head = _Head(service.body_limit())
                inner_receive = getattr(request, "_receive", None)
                if inner_receive is not None:
                    async def receive():
                        message = await inner_receive()
                        if message.get("type") == "http.request":
                            req_head.feed(message.get("body"))
                        return message
                    request._receive = receive

        def request_text():
            if req_head is not None:
                return req_head.text(req_len)
            return service.clip_body(req_body)

        def entry(**extra) -> dict:
            return {
                "direction": "in",
                "tenant": getattr(request.state, "tenant_id", None),
                "source": service.classify_source(path, request.headers),
                "method": request.method,
                "path": service.redact_path(path),      # yashirin MCP manzili `/mcp/k/<kalit>` — kalit yashiriladi
                "query": service.redact_tokens(request.url.query) or None,
                "client": request.client.host if request.client else None,
                "request_body": request_text(),
                # tana logda yo'q bo'lsa sababini ko'rsatish uchun (`service.body_note`): turi va hajmi
                "request_type": (request.headers.get("content-type") or "")[:100] or None,
                "request_size": req_head.total if req_head is not None and req_head.total else req_len,
                "headers": service.redact_headers(dict(request.headers)),
                # Kim (masalan hisobot boti kaliti: BOT_DELEGATION, token_id, company_id) — autentifikatsiya yozadi
                "actor": getattr(request.state, "api_actor", None),
                **extra,
            }

        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception as e:
            spawn(service.push(entry(
                status_code=500, duration_ms=round((time.perf_counter() - started) * 1000, 1),
                response_body=None, error=str(e)[:500],
            )))
            raise

        duration_ms = round((time.perf_counter() - started) * 1000, 1)
        resp_len = _length(response.headers)

        resp_type = (response.headers.get("content-type") or "").lower()
        if (_textual(response.headers) and not any(t in resp_type for t in NO_HEAD)
                and not (resp_len is not None and resp_len <= service.body_limit())):
            # Katta (yoki hajmi noma'lum) matnli javob: mijozga o'zgarmasdan oqadi, biz boshini olamiz.
            # Yozuv oqim tugaganda (yoki uzilganda) yoziladi — shunda javob hajmi ham ma'lum bo'ladi.
            resp_head = _Head(service.body_limit())
            inner_iter = response.body_iterator
            status_code, logged = response.status_code, []

            def log_once():
                if logged:
                    return
                logged.append(True)
                spawn(service.push(entry(
                    status_code=status_code, duration_ms=duration_ms,
                    response_body=resp_head.text(resp_len),
                    response_size=str(resp_len if resp_len is not None else resp_head.total),
                    response_type=resp_type[:100] or None,
                )))

            async def tee():
                try:
                    async for chunk in inner_iter:
                        resp_head.feed(chunk)
                        yield chunk
                finally:
                    log_once()

            response.body_iterator = tee()
            return response

        # Javob tanasi kichik — to'liq nusxalanadi; matnli bo'lmasa (yoki SSE) tegilmaydi
        resp_body = None
        if _capturable(response.headers):
            chunks = [chunk async for chunk in response.body_iterator]
            payload = b"".join(chunks)
            resp_body = payload
            response = Response(
                content=payload,
                status_code=response.status_code,
                headers=dict(response.headers),
                media_type=response.media_type,
            )

        spawn(service.push(entry(
            status_code=response.status_code, duration_ms=duration_ms,
            response_body=service.clip_body(resp_body),
            response_size=response.headers.get("content-length"),
            response_type=resp_type[:100] or None,
        )))
        return response
