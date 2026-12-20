"""`/trade/ws` — Tashqi savdo panelining jonli kanali.

Admin cookie'si bilan autentifikatsiya (token brauzerga chiqmaydi), so'ng
`apps.realtime.bus` oqimi: GPS nuqtalari, katalog/sotuv o'zgarishlari. Redis
bo'lmasa shu jarayonning xotira shinasi ishlaydi.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from typing import Optional

from starlette.websockets import WebSocket, WebSocketDisconnect

from apps.base.tenant_middleware import tenant_from_token
from apps.company.business import normalize
from apps.trade.auth import TRADE_BUSINESS
from apps.realtime import bus
from apps.retail_admin.di import COOKIE_NAME
from apps.user.di import get_current_user
from config import tenancy
from config.redis import get_redis

from fastapi import APIRouter  # noqa: E402

log = logging.getLogger("trade.ws")
router = APIRouter(prefix="/trade", tags=["Tashqi savdo"])


async def _auth(websocket: WebSocket) -> tuple[Optional[int], Optional[object]]:
    token = websocket.cookies.get(COOKIE_NAME)
    if not token:
        await websocket.close(code=4401, reason="Missing session")
        return None, None
    try:
        tid, _sa = await tenant_from_token(token)
    except Exception:  # noqa: BLE001
        tid = None
    if tid is None:
        await websocket.close(code=4401, reason="Invalid session")
        return None, None
    tenant = await tenancy.get_tenant(tid)
    if tenant is None or normalize(getattr(tenant, "business_type", None)) not in TRADE_BUSINESS:
        await websocket.close(code=4403, reason="Trade panel disabled")
        return None, None
    try:
        async with tenancy.tenant_session(tid) as session:
            user = await get_current_user(token, session)
    except Exception:  # noqa: BLE001
        await websocket.close(code=4401, reason="Invalid session")
        return None, None
    return tid, user


@router.websocket("/ws")
async def trade_ws(websocket: WebSocket):
    await websocket.accept()
    tid, user = await _auth(websocket)
    if tid is None or user is None:
        return
    await websocket.send_json({"type": "hello", "server_time": datetime.now().isoformat(timespec="seconds"),
                               "user_id": user.id, "branch_id": user.branch_id})
    local = bus.subscribe_local(tid)
    pubsub = None
    r = await get_redis()
    if r is not None:
        try:
            pubsub = r.pubsub()
            await pubsub.subscribe(bus.stream_key(tid))
            await asyncio.wait_for(pubsub.get_message(timeout=0.5), timeout=2)
        except Exception as exc:  # noqa: BLE001
            log.warning("trade ws subscribe failed: %s", exc)
            pubsub = None

    async def reader():
        while True:
            data = await websocket.receive_text()
            try:
                msg = json.loads(data)
            except Exception:  # noqa: BLE001
                continue
            if msg.get("type") == "ping":
                await websocket.send_json({"type": "pong"})

    async def forwarder():
        while True:
            payload = None
            if pubsub is not None:
                try:
                    msg = await asyncio.wait_for(pubsub.get_message(timeout=1.0), timeout=2)
                    if msg and msg.get("type") == "message":
                        payload = msg.get("data")
                except Exception:  # noqa: BLE001
                    payload = None
            if payload is None:
                try:
                    payload = await asyncio.wait_for(local.get(), timeout=1.0)
                except asyncio.TimeoutError:
                    payload = None
            if payload is not None:
                try:
                    await websocket.send_json(json.loads(payload))
                except Exception:  # noqa: BLE001
                    break

    rt = asyncio.create_task(reader())
    ft = asyncio.create_task(forwarder())
    try:
        await asyncio.wait([rt, ft], return_when=asyncio.FIRST_COMPLETED)
    except WebSocketDisconnect:
        pass
    finally:
        for task in (rt, ft):
            task.cancel()
        bus.unsubscribe_local(tid, local)
        if pubsub is not None:
            try:
                await pubsub.unsubscribe(bus.stream_key(tid))
                await pubsub.aclose()
            except Exception:  # noqa: BLE001
                pass
        try:
            await websocket.close()
        except Exception:  # noqa: BLE001
            pass
