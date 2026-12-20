"""Javoblarni yo'l-yo'lakay gzip bilan siqish (sof ASGI middleware).

Starlette'ning GZipMiddleware'i har qanday javobni siqadi — APK/rasm kabi
binary fayllarni va Range (206) javoblarini ham: yuklab olish sekinlashadi,
Content-Length yo'qoladi. Bu yerda faqat matnli javoblar siqiladi: JSON, HTML,
CSS, JS, XML, SVG, CSV. JSON odatda 5–10 barobar kichrayadi.

Siqilmaydi:
- allaqachon siqilgan javoblar (Content-Encoding bor) — masalan oldindan
  siqilgan frontend fayllari (apps/frontend/spa.py);
- 204/205/206/304, Content-Range'li javoblar va HEAD so'rovlari;
- text/event-stream va `Cache-Control: no-transform`;
- MIN_SIZE dan kichik javoblar.

HTTP_COMPRESSION muhit o'zgaruvchisi:
- browser (standart) — faqat brauzer so'rovlari (User-Agent'da "Mozilla");
- all — `Accept-Encoding: gzip` yuborgan har qanday mijoz;
- off — o'chirilgan.

ApiLogMiddleware'dan KEYIN qo'shiladi (eng tashqi qatlam): log'ga siqilmagan
body va haqiqiy hajm yoziladi.
"""
import os
import zlib

import anyio
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MODE = os.getenv("HTTP_COMPRESSION", "browser").strip().lower()
if MODE not in ("browser", "all", "off"):
    print(f"[!] HTTP_COMPRESSION noto'g'ri qiymat ({MODE!r}) — standart 'browser' ishlatiladi")
    MODE = "browser"

MIN_SIZE = 1024
LEVEL = 6
_THREAD_THRESHOLD = 64 * 1024
_GZIP_WBITS = 31

_SKIP_STATUS = {204, 205, 206, 304}
_COMPRESSIBLE_SUFFIXES = (
    "/json", "+json", "/x-ndjson",
    "/javascript", "/x-javascript",
    "/xml", "+xml",
    "/csv", "/yaml", "/x-yaml",
)


def accepted_encodings(header: str) -> set[str]:
    """Accept-Encoding → qabul qilinadigan kodlashlar (q=0 bo'lganlari chiqariladi)."""
    accepted: set[str] = set()
    for part in header.lower().split(","):
        name, _, params = part.partition(";")
        name = name.strip()
        if not name:
            continue
        quality = params.strip()
        if quality.startswith("q="):
            try:
                if float(quality[2:]) <= 0:
                    continue
            except ValueError:
                continue
        accepted.add(name)
    return accepted


def is_compressible(content_type: str) -> bool:
    media_type = content_type.split(";", 1)[0].strip().lower()
    if not media_type or media_type == "text/event-stream":
        return False
    return media_type.startswith("text/") or media_type.endswith(_COMPRESSIBLE_SUFFIXES)


def _wants_gzip(scope: Scope) -> bool:
    headers = Headers(scope=scope)
    if "gzip" not in accepted_encodings(headers.get("accept-encoding", "")):
        return False
    return MODE == "all" or "mozilla" in headers.get("user-agent", "").lower()


def _should_compress(start: Message) -> bool:
    if start["status"] < 200 or start["status"] in _SKIP_STATUS:
        return False
    headers = Headers(raw=start.get("headers", []))
    if "content-encoding" in headers or "content-range" in headers:
        return False
    if "no-transform" in headers.get("cache-control", "").lower():
        return False
    length = _content_length(headers)
    if length is not None and length < MIN_SIZE:
        return False
    return is_compressible(headers.get("content-type", ""))


def _content_length(headers: Headers) -> int | None:
    try:
        return int(headers["content-length"])
    except (KeyError, ValueError):
        return None


def _gzip(body: bytes) -> bytes:
    compressor = zlib.compressobj(LEVEL, zlib.DEFLATED, _GZIP_WBITS)
    return compressor.compress(body) + compressor.flush()


def _gzip_chunk(body: bytes, compressor, final: bool) -> bytes:
    if not body and not final:
        return b""
    data = compressor.compress(body) if body else b""
    return data + compressor.flush(zlib.Z_FINISH if final else zlib.Z_SYNC_FLUSH)


async def _run(func, body: bytes, *args) -> bytes:
    if len(body) >= _THREAD_THRESHOLD:
        return await anyio.to_thread.run_sync(func, body, *args)
    return func(body, *args)


class _GzipResponder:
    def __init__(self, send: Send) -> None:
        self.send = send
        self.start: Message | None = None
        self.passthrough = False
        self.started = False
        self.compressor = None

    def _mark_compressed(self, content_length: int | None) -> None:
        assert self.start is not None
        headers = MutableHeaders(raw=list(self.start.get("headers", [])))
        headers["Content-Encoding"] = "gzip"
        headers.add_vary_header("Accept-Encoding")
        if content_length is None:
            del headers["Content-Length"]
        else:
            headers["Content-Length"] = str(content_length)
        etag = headers.get("etag")
        if etag and not etag.startswith("W/"):
            headers["ETag"] = f"W/{etag}"
        self.start["headers"] = headers.raw

    async def __call__(self, message: Message) -> None:
        message_type = message["type"]

        if message_type == "http.response.start":
            self.passthrough = not _should_compress(message)
            if self.passthrough:
                await self.send(message)
            else:
                self.start = message
            return

        if self.passthrough:
            await self.send(message)
            return

        assert self.start is not None
        if message_type != "http.response.body":
            self.passthrough = True
            if not self.started:
                self.started = True
                await self.send(self.start)
            await self.send(message)
            return

        body: bytes = message.get("body", b"")
        more_body: bool = message.get("more_body", False)

        if not self.started:
            self.started = True
            declared = _content_length(Headers(raw=self.start.get("headers", [])))
            if not more_body or declared == len(body):
                if len(body) >= MIN_SIZE:
                    compressed = await _run(_gzip, body)
                    if len(compressed) < len(body):
                        self._mark_compressed(len(compressed))
                        message = {**message, "body": compressed}
                self.passthrough = True
                await self.send(self.start)
                await self.send(message)
                return
            self.compressor = zlib.compressobj(LEVEL, zlib.DEFLATED, _GZIP_WBITS)
            self._mark_compressed(None)
            await self.send(self.start)

        data = await _run(_gzip_chunk, body, self.compressor, not more_body)
        await self.send({"type": "http.response.body", "body": data, "more_body": more_body})


class CompressionMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or MODE == "off"
            or scope["method"] == "HEAD"
            or not _wants_gzip(scope)
        ):
            await self.app(scope, receive, send)
            return
        await self.app(scope, receive, _GzipResponder(send))
