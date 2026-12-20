"""Jonli hodisalar shinasi: har kompaniya (tenant) uchun bitta oqim.

`publish` hodisani Redis Stream'ga yozadi (so'rov bilan o'qish uchun — `GET
/realtime/events?since=`) va pub/sub orqali ochiq WebSocket'larga tarqatadi.
Redis bo'lmasa (yoki ulanmasa) — shu jarayonning xotirasidagi zaxira shina
ishlaydi: oxirgi 2000 hodisa va shu jarayondagi WebSocket obunachilari. Bitta
jarayonli deploy'da bu to'liq yetarli; bir nechta worker'da Redis kerak.

Hodisa shakli (JSON):
  {"type": "changed", "products": [..], "prices": [..], "barcodes": [..], "stocks": [..],
   "customers": [..], "cashboxes": [..], "more": false, "at": "..."}
  {"type": "catalog_reset", "reason": "company_reset", "products": 5409, "at": "..."}
  {"type": "station", "station": {...StationStatusResponse...}, "at": "..."}
  {"type": "stations", "at": "..."}            — ro'yxat o'zgardi (qo'shildi/nomi/holati)
  {"type": "user", "user_id": 5, "at": "..."}   — xodimning kassa huquqi o'zgardi (`apps/user/live.py`)
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import deque
from datetime import datetime
from typing import Any, Optional

from config.redis import get_redis

log = logging.getLogger("realtime")

STREAM_MAX = 2000

# ---- zaxira (xotira) shina: tenant → (id, payload) navbati; obunachi navbatlari
_memory: dict[int, deque[tuple[str, str]]] = {}
_subscribers: dict[int, set[asyncio.Queue]] = {}
_seq = [0]


def _memory_id() -> str:
    ms = int(time.time() * 1000)
    _seq[0] += 1
    return f"{ms}-{_seq[0]}"


def _memory_put(tenant_id: int, payload: str) -> str:
    rid = _memory_id()
    _memory.setdefault(tenant_id, deque(maxlen=STREAM_MAX)).append((rid, payload))
    for q in list(_subscribers.get(tenant_id, ())):
        try:
            q.put_nowait(payload)
        except asyncio.QueueFull:
            pass
    return rid


def subscribe_local(tenant_id: int) -> asyncio.Queue:
    """Shu jarayondagi WebSocket uchun navbat (Redis bo'lmaganda hodisalar shu yerdan keladi)."""
    q: asyncio.Queue = asyncio.Queue(maxsize=1000)
    _subscribers.setdefault(tenant_id, set()).add(q)
    return q


def unsubscribe_local(tenant_id: int, q: asyncio.Queue) -> None:
    _subscribers.get(tenant_id, set()).discard(q)


def _id_key(rid: str) -> tuple[int, int]:
    try:
        a, b = rid.split("-", 1)
        return int(a), int(b)
    except Exception:
        return 0, 0


def stream_key(tenant_id: int) -> str:
    return f"rt:{tenant_id}"


async def publish(tenant_id: Optional[int], event: dict[str, Any]) -> None:
    """Hodisani oqimga yozish va tarqatish. Xato bo'lsa — log, so'rov to'xtamaydi."""
    if tenant_id is None:
        return
    r = await get_redis()
    payload = json.dumps({**event, "at": datetime.now().isoformat(timespec="seconds")}, default=str, ensure_ascii=False)
    if r is not None:
        try:
            await r.xadd(stream_key(tenant_id), {"e": payload}, maxlen=STREAM_MAX, approximate=True)
            await r.publish(stream_key(tenant_id), payload)
            return
        except Exception as e:
            log.warning("realtime publish via redis failed, using memory: %s", e)
    _memory_put(tenant_id, payload)


async def last_id(tenant_id: int) -> str:
    """Oqimning oxirgi id si ('0-0' — bo'sh)."""
    r = await get_redis()
    if r is not None:
        try:
            rows = await r.xrevrange(stream_key(tenant_id), count=1)
            return rows[0][0] if rows else "0-0"
        except Exception:
            pass
    mem = _memory.get(tenant_id)
    return mem[-1][0] if mem else "0-0"


async def since(tenant_id: int, cursor: str, limit: int = 200) -> tuple[list[dict[str, Any]], str]:
    """`cursor` dan KEYINGI hodisalar (eng ko'pi `limit`) va yangi cursor."""
    r = await get_redis()
    rows = None
    if r is not None:
        try:
            rows = await r.xrange(stream_key(tenant_id), min=f"({cursor}" if cursor and cursor != "0-0" else "-", max="+", count=limit)
        except Exception as e:
            log.warning("realtime read via redis failed, using memory: %s", e)
    if rows is None:
        key = _id_key(cursor) if cursor and cursor != "0-0" else (0, 0)
        rows = [(rid, {"e": payload}) for rid, payload in list(_memory.get(tenant_id, ())) if _id_key(rid) > key][:limit]
    events: list[dict[str, Any]] = []
    new_cursor = cursor
    for rid, fields in rows:
        new_cursor = rid
        try:
            ev = json.loads(fields.get("e", "{}"))
        except Exception:
            continue
        ev["id"] = rid
        events.append(ev)
    return events, new_cursor
