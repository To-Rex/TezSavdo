"""MCP Streamable HTTP transporti — `POST /mcp` (JSON-RPC 2.0), `docs/MCP.md`.

Spetsifikatsiya: protokol 2025-06-18 (2025-03-26 va 2024-11-05 ham kelishiladi). Server HOLATSIZ (stateless): sessiya
raqami (`Mcp-Session-Id`) berilmaydi, har so'rov o'z kaliti bilan to'liq tekshiriladi. Javob — `application/json`
(SSE oqimi yo'q), shuning uchun `GET /mcp` — 405. Faqat bildirishnoma (notification) yoki javoblardan iborat so'rov —
202, tanasiz. To'plam (batch, 2025-03-26) ham qabul qilinadi.

Kirish ikki xil (ikkalasi bir xil kalit):
  * `Authorization: Bearer mxmcp_live_…` — `POST /mcp` (Claude Code, Cursor, boshqalar);
  * yashirin manzil `POST /mcp/k/<kalit>` — sarlavha yubora olmaydigan mijozlar uchun (Claude Desktop / claude.ai
    «custom connector»). Manzilning o'zi sir: u loglarda yashiriladi (`service.mask`).

Kalit yoki ulanish yaroqsiz — 401; egasi bloklangan / `mcp` ruxsati olingan — 403; ko'p noto'g'ri urinish — 429.
Vosita xatosi (ruxsat yo'q, SQL xato…) — JSON-RPC xatosi EMAS, `isError: true` natija (AI o'qib, boshqa yo'l tanlaydi).
"""
from __future__ import annotations

import json
import os
import time
from urllib.parse import urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from apps.mcp_server import service, tools
from config import tenancy

router = APIRouter(include_in_schema=False)

LATEST = "2025-06-18"
PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
SERVER_INFO = {"name": "tezsavdo", "title": "TezSavdo", "version": "1.0.0"}
MAX_BODY = 1_000_000
MAX_BATCH = 20

PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS, INTERNAL_ERROR = -32700, -32600, -32601, -32602, -32603
AUTH_ERROR = -32001
_NO_STORE = {"Cache-Control": "no-store"}
_DEFAULT_ORIGINS = ("https://claude.ai", "https://www.claude.ai", "https://claude.com")

service.install_log_mask()


def _error(mid, code: int, message: str, data: dict | None = None) -> dict:
    err = {"code": code, "message": message}
    if data:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": mid, "error": err}


def _result(mid, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def _reply(body, status: int = 200, headers: dict | None = None) -> JSONResponse:
    return JSONResponse(body, status_code=status, headers={**_NO_STORE, **(headers or {})})


def _bearer(request: Request) -> str:
    header = request.headers.get("authorization") or ""
    return header[7:].strip() if header.lower().startswith("bearer ") else ""


def _host_of(request: Request) -> str:
    return (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip().lower()


def _loopback(host: str) -> bool:
    host = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
    return host in ("localhost", "127.0.0.1", "[::1]", "::1")


def _origin_ok(request: Request) -> bool:
    """DNS rebinding himoyasi (spetsifikatsiya talabi): brauzerdan kelgan so'rov — faqat o'z domenidan, ruxsat etilgan
    ro'yxatdan (`MCP_ALLOWED_ORIGINS`) yoki dev rejimida loopback'dan. `Origin` siz (Claude Code, Cursor, server) — ruxsat."""
    origin = (request.headers.get("origin") or "").strip()
    if not origin:
        return True
    if origin == "null":
        return False
    extra = tuple(o.strip().rstrip("/") for o in (os.environ.get("MCP_ALLOWED_ORIGINS") or "").split(",") if o.strip())
    if origin.rstrip("/") in _DEFAULT_ORIGINS + extra:
        return True
    netloc, host = (urlsplit(origin).netloc or "").lower(), _host_of(request)
    if netloc and netloc == host:
        return True
    return _loopback(netloc) and _loopback(host)


async def _not_allowed() -> Response:
    return Response(status_code=405, headers={"Allow": "POST", **_NO_STORE})


@router.get("/mcp")
async def mcp_get():
    """SSE oqimi yo'q (holatsiz server) — spetsifikatsiya bo'yicha 405."""
    return await _not_allowed()


@router.delete("/mcp")
async def mcp_delete():
    """Sessiya yo'q — tugatadigan narsa ham yo'q."""
    return await _not_allowed()


@router.get("/mcp/k/{token}")
async def mcp_secret_get(token: str):
    return await _not_allowed()


@router.delete("/mcp/k/{token}")
async def mcp_secret_delete(token: str):
    return await _not_allowed()


@router.post("/mcp")
async def mcp_post(request: Request):
    """MCP: `Authorization: Bearer mxmcp_live_…`."""
    return await _serve(request, _bearer(request))


@router.post("/mcp/k/{token}")
async def mcp_secret_post(token: str, request: Request):
    """MCP yashirin manzil orqali (sarlavha yubora olmaydigan mijozlar)."""
    return await _serve(request, token)


async def _serve(request: Request, raw: str) -> Response:
    ip = service.client_ip(request)
    if not _origin_ok(request):
        return _reply(_error(None, INVALID_REQUEST, "Bu manbadan (Origin) MCP so'roviga ruxsat yo'q"), 403)
    version = (request.headers.get("mcp-protocol-version") or "").strip()
    if version and version not in PROTOCOL_VERSIONS:
        return _reply(_error(None, INVALID_REQUEST, f"MCP-Protocol-Version qo'llanmaydi: {version[:40]}",
                             {"supported": list(PROTOCOL_VERSIONS)}), 400)
    if service.too_many_failures(ip):
        return _reply(_error(None, AUTH_ERROR, "Juda ko'p noto'g'ri urinish — birozdan keyin qayta urinib ko'ring"), 429,
                      {"Retry-After": str(service.FAIL_WINDOW)})
    try:
        async with tenancy.control_session() as control:
            grant = await service.authenticate(control, raw, ip)
    except service.Denied as e:
        if e.status == 401:
            service.note_failure(ip)
        return _reply(_error(None, AUTH_ERROR, e.message, {"code": e.code}), e.status,
                      {"WWW-Authenticate": 'Bearer realm="TezSavdo MCP"'} if e.status == 401 else None)
    body = await request.body()
    if len(body) > MAX_BODY:
        return _reply(_error(None, INVALID_REQUEST, "So'rov juda katta"), 413)
    try:
        message = json.loads(body or b"null")
    except (ValueError, UnicodeDecodeError):
        return _reply(_error(None, PARSE_ERROR, "JSON o'qilmadi"), 400)
    batch = isinstance(message, list)
    items = message if batch else [message]
    if batch and (not items or len(items) > MAX_BATCH):
        return _reply(_error(None, INVALID_REQUEST, f"To'plam bo'sh yoki juda katta (ko'pi bilan {MAX_BATCH})"), 400)
    replies = []
    for item in items:
        reply = await _handle(request, grant, item, ip)
        if reply is not None:
            replies.append(reply)
    if not replies:
        return Response(status_code=202, headers=_NO_STORE)
    return _reply(replies if batch else replies[0])


async def _handle(request: Request, grant: service.Grant, msg, ip: str) -> dict | None:
    """Bitta JSON-RPC xabari → javob (bildirishnoma / mijoz javobi — None)."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
        return _error(None, INVALID_REQUEST, "JSON-RPC 2.0 xabari kutilgan")
    method = msg.get("method")
    if method is None:
        return None if ("result" in msg or "error" in msg) else _error(msg.get("id"), INVALID_REQUEST, "method yo'q")
    if not isinstance(method, str):
        return _error(msg.get("id"), INVALID_REQUEST, "method — matn bo'lishi kerak")
    if "id" not in msg:
        return None                                   # bildirishnoma: notifications/initialized, …/cancelled
    mid = msg.get("id")
    if mid is None or isinstance(mid, bool) or not isinstance(mid, (str, int)):
        return _error(None, INVALID_REQUEST, "id — matn yoki butun son bo'lishi kerak")
    params = msg.get("params") if msg.get("params") is not None else {}
    if not isinstance(params, dict):
        return _error(mid, INVALID_PARAMS, "params — obyekt bo'lishi kerak")
    if method == "initialize":
        asked = params.get("protocolVersion")
        info = params.get("clientInfo") if isinstance(params.get("clientInfo"), dict) else {}
        client = " ".join(str(info.get(k) or "") for k in ("name", "version")).strip()[:120]
        await service.record_call(grant, "initialize", company_id=None, ok=True, summary=client or "—", ip=ip, client=client)
        return _result(mid, {"protocolVersion": asked if asked in PROTOCOL_VERSIONS else LATEST,
                             "capabilities": {"tools": {"listChanged": False}}, "serverInfo": SERVER_INFO,
                             "instructions": tools.INSTRUCTIONS})
    if method == "ping":
        return _result(mid, {})
    if method == "tools/list":
        return _result(mid, {"tools": tools.listing(grant)})
    if method == "tools/call":
        name, args = params.get("name"), params.get("arguments")
        if not isinstance(name, str) or name not in tools.BY_NAME:
            return _error(mid, INVALID_PARAMS, f"Noma'lum vosita: {str(name)[:60]}")
        if args is not None and not isinstance(args, dict):
            return _error(mid, INVALID_PARAMS, "arguments — obyekt bo'lishi kerak")
        started = time.perf_counter()
        try:
            res = await tools.call(grant, name, args or {}, app=request.app, host=_host_of(request))
        except Exception as e:  # noqa: BLE001 — kutilmagan xato ham AI ga natija bo'lib qaytadi
            res = tools.Result({"error": f"Vosita bajarilmadi: {str(e)[:300] or type(e).__name__}"}, error=True)
        error = ""
        if res.error and isinstance(res.content, dict):
            error = str(res.content.get("error") or "")
        await service.record_call(grant, name, company_id=res.company_id, ok=not res.error, error=error, summary=res.summary,
                                  duration_ms=int((time.perf_counter() - started) * 1000), ip=ip)
        return _result(mid, res.payload())
    return _error(mid, METHOD_NOT_FOUND, f"Usul qo'llanmaydi: {method[:60]}")
