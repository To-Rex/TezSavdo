"""MCP ulanishlari: kalit yaratish / bekor qilish, kirishni tekshirish, foydalanish jurnali (`docs/MCP.md`).

Qoidalar (yumshatma):
  * ulanishni faqat MARKAZIY superadmin yaratadi va ishlatadi (`control_users`), `policy.may(user, "mcp")` bilan;
    egasi (`is_owner`) hamma superadminning ulanishlarini ko'radi va bekor qila oladi;
  * xom kalit faqat yaratilganda bir marta qaytadi — bazada SHA-256 hash; solishtirish `hmac.compare_digest`;
  * HAR so'rovda ulanish va egasining HOZIRGI holati qayta o'qiladi: kalit bekor qilingan, egasi bloklangan yoki
    `mcp` ruxsati olingan bo'lsa — darhol rad (kesh yo'q);
  * yozish: ulanish rejimi `READ_WRITE` VA `may(user, "mcp_write")`; SQL yozuv — yana `may(user, "ai_sql_write")`;
  * kalit hech qayerga yozilmaydi: loglarda `mask()` bilan yashiriladi (API log yo'li, uvicorn access log).
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import random
import re
import secrets
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any, Optional

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.mcp_server.control_models import MODE_TITLES, MODES, READ, READ_WRITE, McpCall, McpConnection
from apps.superadmin import policy
from config import tenancy

TOKEN_PREFIX = "mxmcp_live_"
TOKEN_RE = re.compile(r"mxmcp_live_[A-Za-z0-9_\-]+")
MASKED = TOKEN_PREFIX + "***"
MAX_PER_OWNER = 20                 # bitta superadminning faol ulanishlari
NAME_LEN = 120
CALL_DAYS = 90                     # foydalanish jurnali shuncha kun saqlanadi
USE_TOUCH_SECONDS = 60             # last_used_at shundan tez-tez yozilmaydi (har so'rovda markaziy bazaga yozmaslik)

# Noto'g'ri kalit bilan urinishlar (IP bo'yicha, jarayon xotirasida — engil himoya; server bitta jarayonda ishlaydi)
FAIL_WINDOW = 600
FAIL_LIMIT = 20
_fails: dict[str, deque] = {}

log = logging.getLogger("mcp")


# --------------------------------------------------------------------------- kalit

def generate_token() -> str:
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def hash_token(raw: str) -> str:
    return hashlib.sha256((raw or "").strip().encode()).hexdigest()


def looks_like_token(raw: Optional[str]) -> bool:
    raw = (raw or "").strip()
    return raw.startswith(TOKEN_PREFIX) and 30 <= len(raw) <= 120 and bool(TOKEN_RE.fullmatch(raw))


def prefix_of(raw: str) -> str:
    return raw[:len(TOKEN_PREFIX) + 6]


def mask(text: Optional[str]) -> Optional[str]:
    """Matndagi MCP kalitlarini yashiradi (log yozuvlari uchun)."""
    if not text or TOKEN_PREFIX not in text:
        return text
    return TOKEN_RE.sub(MASKED, text)


class _AccessLogMask(logging.Filter):
    """uvicorn access log: `POST /mcp/k/mxmcp_live_… HTTP/1.1` — kalit logga tushmasin."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            if isinstance(record.args, tuple) and any(isinstance(a, str) and TOKEN_PREFIX in a for a in record.args):
                record.args = tuple(mask(a) if isinstance(a, str) else a for a in record.args)
            elif isinstance(record.msg, str) and TOKEN_PREFIX in record.msg:
                record.msg = mask(record.msg)
        except Exception:  # noqa: BLE001 — log filtri hech qachon so'rovni buzmasin
            pass
        return True


_filter_installed = False


def install_log_mask() -> None:
    global _filter_installed
    if _filter_installed:
        return
    for name in ("uvicorn.access", "uvicorn.error"):
        logging.getLogger(name).addFilter(_AccessLogMask())
    _filter_installed = True


# --------------------------------------------------------------------------- noto'g'ri urinishlar

def too_many_failures(ip: str) -> bool:
    q = _fails.get(ip or "?")
    if not q:
        return False
    cutoff = time.monotonic() - FAIL_WINDOW
    while q and q[0] < cutoff:
        q.popleft()
    return len(q) >= FAIL_LIMIT


def note_failure(ip: str) -> None:
    if len(_fails) > 10_000:                          # xotira o'smasin — eskilar tashlanadi
        cutoff = time.monotonic() - FAIL_WINDOW
        for key in [k for k, q in _fails.items() if not q or q[-1] < cutoff]:
            _fails.pop(key, None)
    _fails.setdefault(ip or "?", deque()).append(time.monotonic())


def client_ip(request) -> str:
    forwarded = request.headers.get("x-forwarded-for") or ""
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    real = request.headers.get("x-real-ip") or ""
    if real:
        return real.strip()[:64]
    return (request.client.host if request.client else "")[:64]


# --------------------------------------------------------------------------- kirish

@dataclass
class Grant:
    """Tekshirilgan so'rov: ulanish, egasi (markaziy superadmin) va hozirgi ruxsatlari."""
    connection_id: int
    name: str
    mode: str
    company_id: Optional[int]
    default_company_id: Optional[int]
    owner_id: int
    username: str
    user: Any                                     # control_user_to_user(...) — `policy.may` uchun `_control_row` bilan
    write: bool = False                           # yozish: READ_WRITE va may(mcp_write)
    sql_write: bool = False                       # SQL yozuv: write va may(ai_sql_write)
    refusals: dict = field(default_factory=dict)  # nega yozib bo'lmasligi (vosita xatosi matni uchun)


class Denied(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _snapshot(cu) -> SimpleNamespace:
    """Markaziy hisobning sessiyadan mustaqil nusxasi (parolsiz) — `control_user_to_user` va `policy` uchun."""
    return SimpleNamespace(id=cu.id, username=cu.username, email=cu.email, first_name=cu.first_name, last_name=cu.last_name,
                           password="", user_status=cu.user_status or "ACTIVE", created_at=cu.created_at,
                           is_owner=bool(getattr(cu, "is_owner", False)), permissions=getattr(cu, "permissions", None))


def rights_of(user, mode: str) -> tuple[bool, bool, dict]:
    """(yozish, SQL yozuv, rad sabablari) — ulanish rejimi va egasining hozirgi ruxsatlaridan."""
    refusals: dict[str, str] = {}
    if mode != READ_WRITE:
        refusals["write"] = "Bu MCP ulanishi faqat o'qish uchun (READ) — yozish uchun «O'qish va yozish» rejimidagi ulanish yarating"
    elif not policy.may(user, "mcp_write"):
        refusals["write"] = "Asosiy superadmin sizga MCP orqali tahrirlash ruxsatini bermagan («MCP orqali tahrirlash»)"
    write = "write" not in refusals
    if not write:
        refusals["sql"] = refusals["write"]
    elif not policy.may(user, "ai_sql_write"):
        refusals["sql"] = "Bazaga to'g'ridan-to'g'ri yozish ruxsati yo'q («AI orqali bazaga to'g'ridan-to'g'ri yozish»)"
    return write, "sql" not in refusals, refusals


async def authenticate(control: AsyncSession, raw: Optional[str], ip: str = "") -> Grant:
    """Kalit → `Grant` yoki `Denied`. Egasining holati har safar bazadan (kesh yo'q). Muvaffaqiyatda `last_used_at`
    (daqiqada bir marta) va `last_ip` yangilanadi — chaqiruvchi commit qilmaydi, shu yerda commit."""
    from apps.user.di import control_user_to_user

    raw = (raw or "").strip()
    if not looks_like_token(raw):
        raise Denied(401, "MCP_TOKEN_INVALID", "MCP kaliti noto'g'ri yoki berilmagan (Authorization: Bearer mxmcp_live_…)")
    digest = hash_token(raw)
    row = (await control.execute(select(McpConnection).where(McpConnection.token_hash == digest))).scalar_one_or_none()
    if row is None or not hmac.compare_digest(row.token_hash, digest):
        raise Denied(401, "MCP_TOKEN_INVALID", "MCP kaliti noto'g'ri yoki o'chirilgan")
    if row.revoked_at is not None:
        raise Denied(401, "MCP_TOKEN_REVOKED", "Bu MCP ulanishi bekor qilingan — admin panelda yangisini yarating")
    cu = await control.get(tenancy.ControlUser, row.owner_id)
    if cu is None:
        raise Denied(401, "MCP_OWNER_GONE", "Ulanish egasi (superadmin) topilmadi")
    if (cu.user_status or "ACTIVE") == "BLOCKED":
        raise Denied(403, "MCP_OWNER_BLOCKED", "Ulanish egasi (superadmin) bloklangan")
    user = control_user_to_user(_snapshot(cu))
    if not policy.may(user, "mcp"):
        raise Denied(403, "MCP_NOT_ALLOWED", "Asosiy superadmin sizga MCP ulanishidan foydalanish ruxsatini bermagan")
    write, sql_write, refusals = rights_of(user, row.mode)
    now = datetime.now()
    if row.last_used_at is None or (now - row.last_used_at).total_seconds() > USE_TOUCH_SECONDS or (ip and row.last_ip != ip):
        row.last_used_at, row.last_ip = now, (ip or row.last_ip or None)
        try:
            await control.commit()
        except Exception:  # noqa: BLE001 — statistika; kirishga ta'sir qilmasin
            await control.rollback()
    return Grant(connection_id=row.id, name=row.name, mode=row.mode, company_id=row.company_id,
                 default_company_id=row.default_company_id, owner_id=cu.id, username=cu.username, user=user,
                 write=write, sql_write=sql_write, refusals=refusals)


# --------------------------------------------------------------------------- kompaniyalar

def _active() -> dict[int, Any]:
    return {tid: t for tid, t in tenancy.cached_tenants().items() if (t.status or "active") == "active"}


async def companies_for(grant: Grant) -> list[Any]:
    """Ulanish ishlay oladigan faol kompaniyalar (nomi bo'yicha)."""
    await tenancy.refresh_tenants()
    rows = _active()
    if grant.company_id is not None:
        rows = {k: v for k, v in rows.items() if k == grant.company_id}
    return sorted(rows.values(), key=lambda t: ((t.name or "").lower(), t.id))


async def resolve_company(grant: Grant, value: Any) -> tuple[Optional[int], str]:
    """(kompaniya id, xato). `value` berilmasa — ulanishning standart kompaniyasi; u ham bo'lmasa va bitta kompaniya
    bo'lsa — o'sha."""
    allowed = await companies_for(grant)
    ids = [t.id for t in allowed]
    if value in (None, ""):
        tid = grant.default_company_id or grant.company_id
        if tid is None and len(ids) == 1:
            tid = ids[0]
        if tid is None:
            return None, "company_id kerak — list_companies bilan kompaniyani tanlang"
    else:
        try:
            tid = int(value)
        except (TypeError, ValueError):
            return None, "company_id — butun son bo'lishi kerak (list_companies dagi id)"
    if tid not in ids:
        if grant.company_id is not None:
            return None, f"Bu ulanish faqat #{grant.company_id} kompaniyasi uchun"
        return None, f"#{tid} kompaniyasi topilmadi yoki faol emas — list_companies"
    return tid, ""


# --------------------------------------------------------------------------- boshqarish

def may_manage(user) -> bool:
    """MCP ulanishini yarata / ishlata oladimi: markaziy superadmin va `may(user, "mcp")`."""
    return policy.is_central_superadmin(user) and getattr(user, "_control_row", None) is not None and policy.may(user, "mcp")


def control_id_of(user) -> Optional[int]:
    row = getattr(user, "_control_row", None)
    return getattr(row, "id", None) if row is not None else None


class McpError(ValueError):
    pass


def _clean_company(value: Any) -> Optional[int]:
    if value in (None, "", "all", "0", 0):
        return None
    try:
        tid = int(value)
    except (TypeError, ValueError):
        raise McpError("Kompaniya noto'g'ri tanlangan")
    t = tenancy.cached_tenants().get(tid)
    if t is None or (t.status or "active") != "active":
        raise McpError(f"#{tid} kompaniyasi topilmadi yoki faol emas")
    return tid


async def create(control: AsyncSession, owner_id: int, owner_username: str, *, name: Any, mode: Any = READ,
                 company: Any = None, default_company: Any = None, by: str = "") -> tuple[McpConnection, str]:
    """Yangi ulanish. Qaytaradi: (qator, XOM kalit — faqat shu yerda). Commit — chaqiruvchida."""
    await tenancy.refresh_tenants()
    name = " ".join(str(name or "").split())[:NAME_LEN]
    if not name:
        raise McpError("Ulanish nomini yozing (masalan: «Claude Code — noutbuk»)")
    mode = str(mode or READ).upper()
    if mode not in MODES:
        raise McpError("Rejim READ yoki READ_WRITE bo'lishi kerak")
    company_id = _clean_company(company)
    default_id = _clean_company(default_company) if default_company not in (None, "") else company_id
    if company_id is not None and default_id not in (None, company_id):
        raise McpError("Standart kompaniya ulanish ruxsat etilgan kompaniyaning o'zi bo'lishi kerak")
    active = (await control.execute(select(func.count()).select_from(McpConnection).where(
        McpConnection.owner_id == owner_id, McpConnection.revoked_at.is_(None)))).scalar() or 0
    if active >= MAX_PER_OWNER:
        raise McpError(f"Ko'pi bilan {MAX_PER_OWNER} ta faol ulanish — keraksizini bekor qiling")
    raw = generate_token()
    row = McpConnection(owner_id=owner_id, owner_username=owner_username, name=name, prefix=prefix_of(raw),
                        token_hash=hash_token(raw), mode=mode, company_id=company_id, default_company_id=default_id,
                        created_by=by or owner_username, created_at=datetime.now(), uses=0)
    control.add(row)
    await control.flush()
    return row, raw


async def get(control: AsyncSession, connection_id: Any) -> Optional[McpConnection]:
    try:
        return await control.get(McpConnection, int(connection_id))
    except (TypeError, ValueError):
        return None


def may_revoke(user, row: McpConnection) -> bool:
    """Egasi o'z ulanishini, asosiy superadmin — har qanday ulanishni."""
    return may_manage(user) and (row.owner_id == control_id_of(user) or policy.is_owner(user))


async def revoke(control: AsyncSession, row: McpConnection, by: str) -> bool:
    """Bekor qiladi (qaytarib bo'lmaydi). Allaqachon bekor qilingan bo'lsa — False. Commit — chaqiruvchida."""
    if row.revoked_at is not None:
        return False
    row.revoked_at, row.revoked_by = datetime.now(), by
    return True


async def connections(control: AsyncSession, owner_id: Optional[int] = None, include_revoked: bool = True) -> list[McpConnection]:
    q = select(McpConnection)
    if owner_id is not None:
        q = q.where(McpConnection.owner_id == owner_id)
    if not include_revoked:
        q = q.where(McpConnection.revoked_at.is_(None))
    return list((await control.execute(q.order_by(McpConnection.revoked_at.isnot(None), McpConnection.id.desc()))).scalars().all())


async def calls(control: AsyncSession, *, owner_id: Optional[int] = None, connection_ids: Optional[list[int]] = None,
                limit: int = 60) -> list[McpCall]:
    q = select(McpCall)
    if owner_id is not None:
        q = q.where(McpCall.owner_id == owner_id)
    if connection_ids is not None:
        q = q.where(McpCall.connection_id.in_(connection_ids or [-1]))
    return list((await control.execute(q.order_by(McpCall.created_at.desc(), McpCall.id.desc()).limit(limit))).scalars().all())


async def record_call(grant: Grant, tool: str, *, company_id: Optional[int], ok: bool, error: str = "", summary: str = "",
                      duration_ms: int = 0, ip: str = "", client: str = "") -> None:
    """Foydalanish jurnaliga bitta yozuv (alohida markaziy sessiyada). Xatosi chaqiruvni buzmaydi."""
    try:
        async with tenancy.control_session() as control:
            control.add(McpCall(connection_id=grant.connection_id, owner_id=grant.owner_id, tool=str(tool)[:60],
                                company_id=company_id, ok=bool(ok), error=(mask(error) or "")[:300] or None,
                                summary=(mask(summary) or "")[:300] or None, duration_ms=int(duration_ms or 0),
                                ip=(ip or "")[:64] or None, created_at=datetime.now()))
            row = await control.get(McpConnection, grant.connection_id)
            if row is not None:
                if tool != "initialize":
                    row.uses = int(row.uses or 0) + 1
                if client:
                    row.last_client = client[:120]
            if random.random() < 0.02:                # jurnal cheksiz o'smasin
                await control.execute(delete(McpCall).where(McpCall.created_at < datetime.now() - timedelta(days=CALL_DAYS)))
            await control.commit()
    except Exception as e:  # noqa: BLE001
        log.warning("MCP jurnaliga yozilmadi: %s", type(e).__name__)


# --------------------------------------------------------------------------- ko'rinish

def _ts(dt: Optional[datetime]) -> str:
    return dt.strftime("%d.%m.%Y %H:%M") if dt else ""


def company_label(tid: Optional[int]) -> str:
    if tid is None:
        return "Hamma kompaniyalar"
    t = tenancy.cached_tenants().get(tid)
    return f"{t.name} (#{tid})" if t is not None else f"#{tid}"


def out(row: McpConnection) -> dict:
    """Sahifa / MX Agent uchun ulanish (kalitning faqat boshi)."""
    return {"id": row.id, "name": row.name, "prefix": row.prefix + "…", "mode": row.mode,
            "mode_title": MODE_TITLES.get(row.mode, row.mode), "company_id": row.company_id,
            "company": company_label(row.company_id), "default_company_id": row.default_company_id,
            "default_company": company_label(row.default_company_id) if row.default_company_id else "",
            "owner_id": row.owner_id, "owner": row.owner_username or f"#{row.owner_id}",
            "created_at": _ts(row.created_at), "last_used_at": _ts(row.last_used_at), "last_ip": row.last_ip or "",
            "last_client": row.last_client or "", "uses": int(row.uses or 0), "active": row.revoked_at is None,
            "revoked_at": _ts(row.revoked_at), "revoked_by": row.revoked_by or ""}


def call_out(row: McpCall, names: dict[int, str] | None = None) -> dict:
    return {"id": row.id, "connection_id": row.connection_id, "connection": (names or {}).get(row.connection_id, f"#{row.connection_id}"),
            "tool": row.tool, "company_id": row.company_id, "company": company_label(row.company_id) if row.company_id else "—",
            "ok": bool(row.ok), "error": row.error or "", "summary": row.summary or "", "duration_ms": int(row.duration_ms or 0),
            "ip": row.ip or "", "at": _ts(row.created_at)}


def public_base(scheme: str, host: str) -> str:
    """MCP manzilining asosi: `MCP_PUBLIC_URL` (masalan https://market.mxsoft.uz) yoki so'rov manzili."""
    env = (os.environ.get("MCP_PUBLIC_URL") or "").strip().rstrip("/")
    if env:
        return env
    host = (host or "localhost").strip()
    local = host.startswith(("localhost", "127.", "0.0.0.0", "[::1]"))
    scheme = (scheme or "https").lower()
    if not local and scheme == "http":
        scheme = "https"                              # prod proksi ortida — tashqi manzil HTTPS
    return f"{scheme}://{host}"


def base_of_request(request) -> str:
    scheme = (request.headers.get("x-forwarded-proto") or request.url.scheme or "https").split(",")[0].strip()
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc or "").split(",")[0].strip()
    return public_base(scheme, host)


def snippets(base: str, raw: str, name: str = "tezsavdo") -> dict:
    """Mijozlar uchun tayyor sozlamalar. `raw` — xom kalit (faqat yaratilganda)."""
    import json

    url, secret_url = f"{base}/mcp", f"{base}/mcp/k/{raw}"
    server = re.sub(r"[^a-z0-9_-]+", "-", (name or "tezsavdo").lower()).strip("-")[:40] or "tezsavdo"
    cursor = json.dumps({"mcpServers": {server: {"url": url, "headers": {"Authorization": f"Bearer {raw}"}}}},
                        ensure_ascii=False, indent=2)
    return {
        "url": url, "secret_url": secret_url, "server": server,
        "claude_code": f'claude mcp add --transport http {server} {url} --header "Authorization: Bearer {raw}"',
        "claude_desktop": secret_url,
        "cursor": cursor,
    }


# --------------------------------------------------------------------------- MX Agent orqali boshqarish

async def agent_list(cid: int) -> dict:
    """MX Agent vositasi `mcp_connections`: shu superadminning ulanishlari (kalitsiz)."""
    async with tenancy.control_session() as control:
        cu = await control.get(tenancy.ControlUser, cid)
        if cu is None:
            return {"error": "Markaziy superadmin hisobi topilmadi", "refused": True}
        rows = await connections(control, owner_id=cid)
    items = [out(r) for r in rows]
    for item in items:
        item.pop("owner_id", None)
    return {"connections": items, "active": sum(1 for i in items if i["active"]), "page": "/retail-admin/ai/mcp",
            "note": "Kalit (token) faqat yaratilganda bir marta ko'rsatiladi va hech qachon AI ga berilmaydi. Yangi ulanish — "
                    "mcp_create (foydalanuvchi tasdiqlagach kalit kartada ko'rinadi), bekor qilish — mcp_revoke."}


async def agent_run(kind: str, payload: dict, cid: Optional[int], base: str) -> dict:
    """MX Agent tasdiqlangan amali (`mcp_create` / `mcp_revoke`). Ruxsat shu paytdagi holat bo'yicha qayta tekshiriladi.
    Yaratilganda xom kalit `_once` da qaytadi — `agent._settle` uni FAQAT foydalanuvchining kartasiga beradi (modelga ham,
    bazaga ham emas)."""
    from apps.user.di import control_user_to_user

    if cid is None:
        return {"ok": False, "error": "MCP ulanishlarini faqat markaziy superadmin boshqaradi"}
    form = payload.get("form") if isinstance(payload.get("form"), dict) else {}
    no_undo = {"available": False, "rows": 0, "reason": "MCP ulanishi markaziy bazada — orqaga qaytarish o'rniga uni bekor qiling"}
    async with tenancy.control_session() as control:
        cu = await control.get(tenancy.ControlUser, cid)
        if cu is None or (cu.user_status or "ACTIVE") == "BLOCKED":
            return {"ok": False, "error": "Superadmin hisobi topilmadi yoki bloklangan"}
        user = control_user_to_user(_snapshot(cu))
        if not may_manage(user):
            return {"ok": False, "error": "Asosiy superadmin sizga MCP ulanishidan foydalanish ruxsatini bermagan"}
        if kind == "mcp_create":
            try:
                row, raw = await create(control, cu.id, cu.username, name=form.get("name"), mode=form.get("mode"),
                                        company=form.get("company_id"), by=f"{cu.username} (MX Agent)")
            except McpError as e:
                await control.rollback()
                return {"ok": False, "error": str(e)}
            await control.commit()
            info = out(row)
            parts = snippets(base, raw, row.name)
            return {"ok": True, "message": f"MCP ulanishi yaratildi: «{row.name}» ({info['mode_title']}, {info['company']})",
                    "connection": {k: info[k] for k in ("id", "name", "prefix", "mode", "company")}, "undo": no_undo,
                    "_once": {"token": raw, "url": parts["url"], "secret_url": parts["secret_url"],
                              "claude_code": parts["claude_code"], "page": "/retail-admin/ai/mcp"}}
        if kind == "mcp_revoke":
            row = await get(control, form.get("id"))
            if row is None or not may_revoke(user, row):
                return {"ok": False, "error": "Ulanish topilmadi (yoki u sizniki emas)"}
            if not await revoke(control, row, f"{cu.username} (MX Agent)"):
                return {"ok": False, "error": "Bu ulanish allaqachon bekor qilingan"}
            await control.commit()
            return {"ok": True, "message": f"MCP ulanishi bekor qilindi: «{row.name}» — u bilan endi kirib bo'lmaydi", "undo": no_undo}
    return {"ok": False, "error": f"Noma'lum amal: {kind}"}
