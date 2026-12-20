"""Qurilmaga TESKARI kanal — server bulutda, dastur do'konda (egasining talabi 2026-12-10).

**Muammo:** MXManager o'z API'sini do'kon kompyuterida (LAN / NAT orqasida) ko'taradi. Bulutdagi
server unga `http://192.168.x.x:8580` orqali yeta olmaydi — shuning uchun panelda manzil yozish
kerak bo'lardi va u baribir ko'pincha ishlamasdi.

**Yechim:** dastur o'zi serverga **chiqib** ulanadi (WebSocket, `apps/mxmanager/api.py` dagi
`/api/v1/mxmanager/ws`). Server panel so'rovini shu kanal orqali dasturga yuboradi, dastur o'z
lokal API'sida bajarib javobni qaytaradi. Natijada manzil umuman kerak emas — panel qaysi
tarmoqdan ochilsa ham ishlaydi.

Ulanish xotirada (`_links`) — server bitta jarayonda ishlaydi (`WEB_CONCURRENCY=1`). Jarayon
qayta ko'tarilsa dastur o'zi qayta ulanadi (u har necha soniyada urinadi).
"""
from __future__ import annotations

import asyncio
import base64
import json
from typing import Any, Optional

TIMEOUT = 25.0          # soniya: dastur javob bermasa panel kutmasin


class NoTunnel(Exception):
    """Qurilma bilan jonli kanal yo'q (yoki javob bermadi) — oddiy HTTP yo'liga qaytamiz."""


class Link:
    """Bitta MXManager ulanishi: so'rov yuborish va javobni kutish."""

    def __init__(self, ws, device_id: int):
        self.ws = ws
        self.device_id = device_id
        self.pending: dict[str, asyncio.Future] = {}
        self.seq = 0

    async def call(self, method: str, path: str, *, body: Any = None,
                   params: Optional[dict] = None, timeout: float = TIMEOUT) -> dict:
        self.seq += 1
        rid = f"{id(self)}-{self.seq}"
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self.pending[rid] = fut
        try:
            await self.ws.send_text(json.dumps({"id": rid, "method": method, "path": path,
                                                "params": params or {}, "body": body},
                                               ensure_ascii=False))
            return await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError:
            raise NoTunnel("qurilma javob bermadi")
        except Exception as exc:  # noqa: BLE001 — uzilgan kanal
            raise NoTunnel(str(exc) or "kanal uzildi")
        finally:
            self.pending.pop(rid, None)

    def resolve(self, msg: dict) -> None:
        fut = self.pending.get(str(msg.get("id") or ""))
        if fut is not None and not fut.done():
            fut.set_result(msg)


_links: dict[int, Link] = {}


def register(device_id: int, ws) -> Link:
    link = Link(ws, device_id)
    _links[int(device_id)] = link
    return link


def unregister(device_id: int, link: Link) -> None:
    if _links.get(int(device_id)) is link:
        _links.pop(int(device_id), None)


def connected(device_id: int) -> bool:
    return int(device_id) in _links


def connection_count() -> int:
    return len(_links)


async def call(device_id: int, method: str, path: str, *, body: Any = None,
               params: Optional[dict] = None, timeout: float = TIMEOUT) -> dict:
    link = _links.get(int(device_id))
    if link is None:
        raise NoTunnel("qurilma bilan jonli kanal yo'q")
    return await link.call(method, path, body=body, params=params, timeout=timeout)


def raw_bytes(msg: dict) -> Optional[bytes]:
    """Javobdagi baytlar (preview PNG / PDF) — base64 dan ochiladi."""
    data = msg.get("raw_b64")
    if not data:
        return None
    try:
        return base64.b64decode(data)
    except Exception:  # noqa: BLE001
        return None
