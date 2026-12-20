"""Jonli ulanish: WebSocket (`/realtime/ws`) va so'rov bilan olish (`/realtime/events`).

Kassa dasturi WebSocket'ga ulanadi va hodisalarni shu zahoti oladi; ulanolmasa
yoki o'chirilgan bo'lsa `GET /realtime/events?since=` bilan vaqti-vaqti bilan
so'raydi. Ikkalasi ham bir oqimdan o'qiydi, shuning uchun uzilishdan keyin
`cursor` bilan o'tkazib yuborilgan hodisalar tiklanadi.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.websockets import WebSocket, WebSocketDisconnect

from apps.realtime import bus
from apps.realtime.schemas import RealtimeEventsResponse
from apps.user.di import get_current_user, get_current_user_by_token
from apps.user.models import User
from config import tenancy
from config.database import get_async_session
from config.redis import get_redis

log = logging.getLogger("realtime")
router = APIRouter(prefix="/realtime", tags=["Jonli ulanish (realtime)"])

PING_EVERY = 30.0


@router.get("/events", response_model=RealtimeEventsResponse)
async def realtime_events(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    since: Optional[str] = Query(None, description="Oldingi javobdagi `cursor`. Berilmasa — hodisa qaytmaydi, faqat hozirgi cursor."),
    limit: int = Query(200, ge=1, le=1000),
):
    """WebSocket'siz rejim: `since` dan keyingi hodisalar. Birinchi chaqiruvda `since`siz
    chaqirib hozirgi `cursor` olinadi, keyin har 15–60 soniyada shu cursor bilan so'raladi.
    Hodisa turlari: `changed` (tovar, narx, shtrix-kod, qoldiq, mijoz, kassa, aksiya — id'lar; kassa
    dasturi va MXManager `GET /sync/catalog?updated_after=` bilan faqat o'zgarganini tortadi),
    `station` (sotuv nuqtasi holati: smena ochiq/yopiq, kim band qilgan), `stations`
    (nuqtalar ro'yxati o'zgardi), `label_request` (kassadan etiketka ro'yxati keldi / chop etildi /
    qayta ochildi — id, status, branch_id), `no_barcode` (1C shtrixsiz tovarlar navbatiga yozdi —
    added, updated, branch_ids)."""
    tid = tenancy.effective_tenant_id()
    if since is None:
        return {"cursor": await bus.last_id(tid), "events": []}
    events, cursor = await bus.since(tid, since, limit=limit)
    return {"cursor": cursor, "events": events}


async def _authenticate(websocket: WebSocket, token: Optional[str]) -> tuple[Optional[int], Optional[User]]:
    if not token:
        auth = websocket.headers.get("authorization") or ""
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
    if not token:
        await websocket.close(code=4401, reason="Missing token")
        return None, None
    from apps.base.tenant_middleware import tenant_from_token
    try:
        tid, _sa = await tenant_from_token(token)
    except Exception:
        tid = None
    tid = tid or tenancy.effective_tenant_id()
    if tid is None:
        await websocket.close(code=4401, reason="Invalid token")
        return None, None
    try:
        async with tenancy.tenant_session(tid) as session:
            user = await get_current_user(token, session)
    except Exception:
        await websocket.close(code=4401, reason="Invalid token")
        return None, None
    return tid, user


@router.websocket("/ws")
async def realtime_ws(websocket: WebSocket, token: Optional[str] = Query(None)):
    """WebSocket: `?token=` (yoki `Authorization: Bearer`). Ulangach `hello` (cursor, server vaqti),
    so'ng hodisalar JSON qatorlar sifatida. Mijoz `{"type":"ping"}` yuborsa `pong`; server 30 s
    jimlikdan keyin o'zi `ping` yuboradi."""
    await websocket.accept()
    tid, user = await _authenticate(websocket, token)
    if tid is None or user is None:
        return
    await websocket.send_json({"type": "hello", "cursor": await bus.last_id(tid), "server_time": datetime.now().isoformat(timespec="seconds"),
                               "user_id": user.id, "branch_id": user.branch_id})
    r = await get_redis()
    pubsub = None
    if r is not None:
        try:
            pubsub = r.pubsub()
            await pubsub.subscribe(bus.stream_key(tid))
            # Ulanish haqiqatan bormi — bo'lmasa xotira shinasi ishlaydi
            await asyncio.wait_for(pubsub.get_message(timeout=0.5), timeout=2)
        except Exception as e:
            log.warning("realtime subscribe failed, memory bus only: %s", e)
            pubsub = None
    local = bus.subscribe_local(tid)

    async def reader():
        while True:
            data = await websocket.receive_text()
            try:
                msg = json.loads(data)
            except Exception:
                continue
            if msg.get("type") == "ping":
                await websocket.send_json({"type": "pong", "server_time": datetime.now().isoformat(timespec="seconds")})

    async def forwarder():
        idle = 0.0
        while True:
            sent = False
            # Xotira shinasi (Redis bo'lmaganda hodisalar shu yerga tushadi)
            try:
                payload = local.get_nowait()
                await websocket.send_text(payload)
                sent = True
            except asyncio.QueueEmpty:
                pass
            if pubsub is not None:
                msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                if msg is not None:
                    await websocket.send_text(msg["data"] if isinstance(msg["data"], str) else msg["data"].decode())
                    sent = True
            else:
                try:
                    payload = await asyncio.wait_for(local.get(), timeout=1.0)
                    await websocket.send_text(payload)
                    sent = True
                except asyncio.TimeoutError:
                    pass
            if sent:
                idle = 0.0
                continue
            idle += 1.0
            if idle >= PING_EVERY:
                idle = 0.0
                await websocket.send_json({"type": "ping"})

    tasks = [asyncio.create_task(reader()), asyncio.create_task(forwarder())]
    try:
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for t in done:
            exc = t.exception()
            if exc is not None and not isinstance(exc, WebSocketDisconnect):
                log.debug("realtime ws ended: %r", exc)
    except WebSocketDisconnect:
        pass
    finally:
        for t in tasks:
            t.cancel()
        bus.unsubscribe_local(tid, local)
        if pubsub is not None:
            try:
                await pubsub.unsubscribe(bus.stream_key(tid))
                await pubsub.aclose()
            except Exception:
                pass
        try:
            await websocket.close()
        except Exception:
            pass
