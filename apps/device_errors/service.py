"""Qurilmalar (mobil / kassa) xatoliklari — 3 kunlik bufer va real-time WebSocket hub.

Performance tamoyillari:
  * Mobil ilova POST /api/v1/device-errors ga yuboradi → darhol 202 Accepted qaytadi;
  * Yozish va WebSocket tarqatish fon vazifasida (asyncio.create_task) bajariladi;
  * Baza jadvaliga tegilmaydi (shishmaydi, migratsiya talab qilmaydi): Redis bor bo'lsa
    undagi `device:errors` ro'yxatida (3 kun TTL, 1500 tagacha), bo'lmasa jarayon
    xotirasidagi halqa buferda saqlanadi;
  * Har bir yangi xato ochiq turgan admin panellarga WebSocket orqali darhol (<10 ms)
    yetkaziladi (polling shart emas).
"""

import asyncio
import json
import os
import time
import uuid
from collections import Counter, deque
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import WebSocket

from config.redis import get_redis

DEVICE_ERROR_KEY = "device:errors"
DEFAULT_MAX_ENTRIES = 1500
DEFAULT_TTL_SECONDS = 3 * 86400  # 3 kun (72 soat)

_MEMORY: deque = deque(maxlen=5000)
_redis_ok: bool = True
_redis_retry_at: float = 0.0
_REDIS_RETRY_SECONDS = 60.0
_LAST_SEQ_ID: int = 0

_SECRET_KEYS = {
    "password", "user_1c_password", "access_token", "refresh_token",
    "authorization", "token", "asl_belgi_token", "secret_key", "cookie",
}
_REDACTED = "***"

ALLOWED_CATEGORIES = {
    "scan_not_found",
    "out_of_stock",
    "stock_limit",
    "asl_belgi",
    "sync",
    "order",
    "network",
    "crash",
    "other",
}
ALLOWED_SEVERITIES = {"warning", "error", "critical"}


def max_entries() -> int:
    try:
        return max(100, min(int(os.getenv("DEVICE_ERROR_MAX", str(DEFAULT_MAX_ENTRIES))), 5000))
    except ValueError:
        return DEFAULT_MAX_ENTRIES


def ttl_seconds() -> int:
    try:
        return max(3600, int(os.getenv("DEVICE_ERROR_TTL", str(DEFAULT_TTL_SECONDS))))
    except ValueError:
        return DEFAULT_TTL_SECONDS


def _next_seq_id(ts: float) -> int:
    global _LAST_SEQ_ID
    cand = int(ts * 1000) * 1000
    if cand <= _LAST_SEQ_ID:
        cand = _LAST_SEQ_ID + 1
    _LAST_SEQ_ID = cand
    return cand


def _redis_available() -> bool:
    return _redis_ok or time.time() >= _redis_retry_at


def _mark_redis(ok: bool) -> None:
    global _redis_ok, _redis_retry_at
    _redis_ok = ok
    if not ok:
        _redis_retry_at = time.time() + _REDIS_RETRY_SECONDS


def _redact(value: Any, depth: int = 0) -> Any:
    if depth > 6:
        return str(value)[:300]
    if isinstance(value, dict):
        out = {}
        for k, v in list(value.items())[:50]:
            ks = str(k)
            out[ks] = _REDACTED if ks.lower() in _SECRET_KEYS else _redact(v, depth + 1)
        return out
    if isinstance(value, list):
        return [_redact(v, depth + 1) for v in value[:50]]
    if isinstance(value, str) and len(value) > 4000:
        return value[:4000] + "…"
    return value


def _iso_from_ts(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


def _prune_memory(now: Optional[float] = None) -> None:
    cutoff = (now if now is not None else time.time()) - ttl_seconds()
    while _MEMORY and float(_MEMORY[-1].get("ts") or 0) < cutoff:
        _MEMORY.pop()
    cap = max_entries()
    while len(_MEMORY) > cap:
        _MEMORY.pop()


async def _trim_redis_expired(r) -> None:
    cutoff = time.time() - ttl_seconds()
    for _ in range(20):
        tail = await r.lindex(DEVICE_ERROR_KEY, -1)
        if not tail:
            break
        try:
            ts = float(json.loads(tail).get("ts") or 0)
        except Exception:
            await r.rpop(DEVICE_ERROR_KEY)
            continue
        if ts < cutoff:
            await r.rpop(DEVICE_ERROR_KEY)
        else:
            break


class RealtimeHub:
    """Ochiq admin panellarga WebSocket orqali xatolarni real-time uzatuvchi hub."""

    def __init__(self) -> None:
        self._clients: dict[WebSocket, Optional[int]] = {}

    async def connect(self, ws: WebSocket, scope_company_id: Optional[int]) -> None:
        await ws.accept()
        self._clients[ws] = scope_company_id

    def disconnect(self, ws: WebSocket) -> None:
        self._clients.pop(ws, None)

    @property
    def client_count(self) -> int:
        return len(self._clients)

    async def broadcast_event(self, item: dict) -> None:
        if not self._clients:
            return
        payload = json.dumps({"type": "error", "item": item}, ensure_ascii=False)
        item_cid = item.get("company_id")
        dead: list[WebSocket] = []
        for ws, scope_cid in list(self._clients.items()):
            if scope_cid is not None and item_cid != scope_cid:
                continue
            try:
                await asyncio.wait_for(ws.send_text(payload), timeout=2.0)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)

    async def broadcast_control(self, message: dict) -> None:
        if not self._clients:
            return
        payload = json.dumps(message, ensure_ascii=False)
        dead: list[WebSocket] = []
        for ws in list(self._clients.keys()):
            try:
                await asyncio.wait_for(ws.send_text(payload), timeout=2.0)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


hub = RealtimeHub()


def normalize_event(raw: dict) -> dict:
    now = time.time()
    ts = float(raw.get("ts") or now)
    cat = str(raw.get("category") or "other").strip().lower()
    if cat not in ALLOWED_CATEGORIES:
        cat = "other"
    sev = str(raw.get("severity") or ("critical" if cat == "crash" else "error")).strip().lower()
    if sev not in ALLOWED_SEVERITIES:
        sev = "error"

    def _s(key: str, limit: int = 300) -> Optional[str]:
        v = raw.get(key)
        if v is None:
            return None
        txt = str(v).strip()
        if not txt:
            return None
        return txt[:limit]

    details = raw.get("details")
    clean_details = _redact(details) if isinstance(details, dict) else None

    return {
        "id": _next_seq_id(ts),
        "uid": uuid.uuid4().hex[:12],
        "ts": ts,
        "created_at": _iso_from_ts(ts),
        "category": cat,
        "severity": sev,
        "code": _s("code", 120) or cat,
        "message": _s("message", 1000) or "",
        "barcode": _s("barcode", 256),
        "product_name": _s("product_name", 256),
        "screen": _s("screen", 120),
        "device_id": _s("device_id", 128),
        "device_name": _s("device_name", 128),
        "platform": _s("platform", 40),
        "os_version": _s("os_version", 120),
        "app_version": _s("app_version", 40),
        "app_name": _s("app_name", 80) or "NaqdSavdoMobile",
        "user_id": raw.get("user_id"),
        "username": _s("username", 120),
        "user_type": _s("user_type", 40),
        "company_id": raw.get("company_id"),
        "company_name": _s("company_name", 160),
        "branch_id": raw.get("branch_id"),
        "branch_name": _s("branch_name", 160),
        "ip": _s("ip", 80),
        "details": clean_details,
    }


async def push(raw: dict) -> dict:
    item = normalize_event(raw)
    if _redis_available():
        try:
            r = await get_redis()
            if r is not None:
                pipe = r.pipeline()
                pipe.lpush(DEVICE_ERROR_KEY, json.dumps(item, ensure_ascii=False))
                pipe.ltrim(DEVICE_ERROR_KEY, 0, max_entries() - 1)
                pipe.expire(DEVICE_ERROR_KEY, ttl_seconds())
                await pipe.execute()
                await _trim_redis_expired(r)
                _mark_redis(True)
                await hub.broadcast_event(item)
                return item
        except Exception:
            _mark_redis(False)

    _MEMORY.appendleft(item)
    _prune_memory(item["ts"])
    await hub.broadcast_event(item)
    return item


async def storage_name() -> str:
    return "Redis" if _redis_ok else "xotira"


async def fetch(limit: Optional[int] = None) -> list[dict]:
    limit = max(1, limit if limit is not None else max_entries())
    cutoff = time.time() - ttl_seconds()
    if _redis_available():
        try:
            r = await get_redis()
            if r is not None:
                rows = await r.lrange(DEVICE_ERROR_KEY, 0, limit - 1)
                _mark_redis(True)
                out = []
                for row in rows:
                    try:
                        item = json.loads(row)
                    except Exception:
                        continue
                    if float(item.get("ts") or 0) >= cutoff:
                        out.append(item)
                if out or not _MEMORY:
                    return out
        except Exception:
            _mark_redis(False)
    _prune_memory()
    return [item for item in _MEMORY if float(item.get("ts") or 0) >= cutoff][:limit]


async def get_by_id(error_id: str | int) -> Optional[dict]:
    target = str(error_id)
    for item in await fetch(limit=max_entries()):
        if str(item.get("id")) == target or str(item.get("uid")) == target:
            return item
    return None


async def delete_matching(predicate) -> int:
    removed: set[str] = set()
    kept = []
    for item in _MEMORY:
        if predicate(item):
            removed.add(str(item.get("id")))
        else:
            kept.append(item)
    _MEMORY.clear()
    _MEMORY.extend(kept)

    if _redis_available():
        try:
            r = await get_redis()
            if r is not None:
                raw_rows = await r.lrange(DEVICE_ERROR_KEY, 0, -1)
                if raw_rows:
                    kept_raw = []
                    for raw in raw_rows:
                        try:
                            item = json.loads(raw)
                        except Exception:
                            continue
                        if predicate(item):
                            removed.add(str(item.get("id")))
                        else:
                            kept_raw.append(raw)
                    if len(kept_raw) != len(raw_rows):
                        pipe = r.pipeline()
                        pipe.delete(DEVICE_ERROR_KEY)
                        if kept_raw:
                            pipe.rpush(DEVICE_ERROR_KEY, *kept_raw)
                            pipe.expire(DEVICE_ERROR_KEY, ttl_seconds())
                        await pipe.execute()
                _mark_redis(True)
        except Exception:
            _mark_redis(False)

    return len(removed)


async def delete_by_id(error_id: str | int) -> int:
    target = str(error_id)
    deleted = await delete_matching(lambda r: str(r.get("id")) == target or str(r.get("uid")) == target)
    if deleted:
        await hub.broadcast_control({"type": "deleted", "id": target})
    return deleted


async def clear() -> int:
    before = len(await fetch(limit=max_entries()))
    _MEMORY.clear()
    if _redis_available():
        try:
            r = await get_redis()
            if r is not None:
                await r.delete(DEVICE_ERROR_KEY)
                _mark_redis(True)
        except Exception:
            _mark_redis(False)
    await hub.broadcast_control({"type": "cleared"})
    return before


def compute_stats(rows: list[dict], *, storage: str, can_clear: bool = False) -> dict:
    now = time.time()
    hour_ago = now - 3600
    by_cat: Counter = Counter()
    by_sev: Counter = Counter()
    devices: Counter = Counter()
    barcodes: Counter = Counter()
    last_hour = 0
    for r in rows:
        if float(r.get("ts") or 0) >= hour_ago:
            last_hour += 1
        by_cat[r.get("category") or "other"] += 1
        by_sev[r.get("severity") or "error"] += 1
        dev = r.get("device_id") or r.get("username") or r.get("ip")
        if dev:
            devices[dev] += 1
        bc = r.get("barcode")
        if bc:
            barcodes[bc] += 1

    return {
        "total": len(rows),
        "last_hour": last_hour,
        "critical_count": by_sev.get("critical", 0),
        "error_count": by_sev.get("error", 0),
        "warning_count": by_sev.get("warning", 0),
        "unique_devices": len(devices),
        "by_category": dict(by_cat),
        "top_devices": [{"device": d, "count": c} for d, c in devices.most_common(8)],
        "top_barcodes": [{"barcode": b, "count": c} for b, c in barcodes.most_common(8)],
        "active_ws_clients": hub.client_count,
        "storage": storage,
        "retention_days": max(1, round(ttl_seconds() / 86400)),
        "max_entries": max_entries(),
        "can_clear": can_clear,
    }
