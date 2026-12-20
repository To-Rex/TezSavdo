"""Kitchen v2 WebSocket — `WSS /api/v1/kitchen/v2/ws?branch_id=&cursor=` (ofitsiant, oshpaz, kassir, menejer, egasi).

Spec: docs/Specification/MX-Food-WebSocket-Backend-Requirements.md (A4–A7, B3–B10). Qisqacha:
- auth: `Authorization: Bearer <access_token>` sarlavhasi (yoki moslik uchun `?token=`); tenant tokendan; `branch_id`
  server tekshiradi (xodim — faqat o'z filiali, OWNER aniq beradi); rad — accept'dan keyin close 4401/4403;
- bir ulanish = bitta hisob + bitta filial doirasi (`events.Scope`); hodisa ko'rinishi `events.visible()` —
  HTTP `/events` bilan bir xil funksiya, replay'da ham, jonli oqimda ham;
- `hello` → (cursor berilgan bo'lsa) replay → jonli; cursor tarixdan eski — `resync_required` (CURSOR_EXPIRED) va
  oqim hozirgi boshdan davom etadi; replay↔jonli orasida hodisa yo'qolmaydi: avval obuna, keyin DB catch-up,
  jonli xabarlar id bo'yicha tartiblanadi (at-least-once, `event_id` bilan dedupe clientda);
- durable tiklash: har `CATCHUP_EVERY` soniyada (va jonli oqimda bo'shliq sezilsa) `kitchen_events` dan
  `id > last_sent` so'raladi — commit bo'lgan, lekin nashr bo'lmagan (Redis uzilgan, worker yiqilgan) hodisa ham yetadi;
- sessiya qayta tekshiruvi har `REVALIDATE_EVERY` soniyada: token (muddati), hisob/kompaniya bloki, filial, COOK
  bo'limlari → scope yangilanadi yoki 4401/4403 bilan yopiladi;
- heartbeat: server 30 s jimlikda `ping`, client `{"type":"ping","id":..}` → `pong`; `HEARTBEAT_TIMEOUT` davomida
  clientdan hech narsa kelmasa 4408; sekin client (navbat to'lsa) — `resync_required` (QUEUE_OVERFLOW), navbat tozalanadi;
- tenant bo'yicha ulanish chegarasi — 1013 (vaqtinchalik bandlik).
Close kodlari: 4401 AUTH (token yo'q/eskirgan/blok), 4403 SCOPE (filial/rol), 4408 HEARTBEAT_TIMEOUT, 1013 OVERLOAD.
"""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, Query
from sqlalchemy import select
from starlette.websockets import WebSocket, WebSocketDisconnect, WebSocketState

from apps.kitchen.v2 import errors as E
from apps.kitchen.v2.events import PROTOCOL_VERSION, Scope, decode_cursor, encode_cursor, envelope, event_id_of, sql_filter, visible
from apps.kitchen.v2.models import KitchenEvent
from apps.kitchen.v2.transport import resolve_ctx
from apps.realtime import bus
from apps.user.models import User
from config import tenancy
from config.redis import get_redis

log = logging.getLogger("kitchen.ws")
router = APIRouter()

HEARTBEAT_INTERVAL = 30.0      # server ping (jimlikda) va hello'dagi tavsiya
HEARTBEAT_TIMEOUT = 90.0       # clientdan shuncha vaqt hech narsa kelmasa — 4408
CATCHUP_EVERY = 10.0           # durable catch-up (DB) davri
REVALIDATE_EVERY = 30.0        # token/blok/filial/bo'lim qayta tekshiruvi
REPLAY_BATCH = 500
QUEUE_MAX = 500                # chiquvchi navbat; to'lsa — resync_required
MAX_CONN_PER_TENANT = 500

CLOSE_AUTH, CLOSE_SCOPE, CLOSE_HEARTBEAT, CLOSE_OVERLOAD = 4401, 4403, 4408, 1013

_connections: dict[int, int] = {}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


async def authenticate(websocket: WebSocket, token: Optional[str]) -> tuple[Optional[int], Optional[User], Optional[str]]:
    """Tenant va foydalanuvchi — `Authorization: Bearer` (afzal) yoki `?token=`. Rad: (None, None, token)."""
    if not token:
        auth = websocket.headers.get("authorization") or ""
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
    if not token:
        return None, None, None
    from apps.base.tenant_middleware import tenant_from_token
    from apps.user.di import get_current_user
    try:
        tid, _sa = await tenant_from_token(token)
    except Exception:  # noqa: BLE001
        tid = None
    tid = tid or tenancy.effective_tenant_id()
    if tid is None:
        return None, None, token
    try:
        async with tenancy.tenant_session(tid) as session:
            user = await get_current_user(token, session)
    except Exception:  # noqa: BLE001
        return None, None, token
    return tid, user, token


class KitchenSocket:
    """Bitta ulanishning hayoti. `websocket` — Starlette WebSocket yoki shu interfeysdagi test dublyori
    (`accept`, `send_json`, `send_text`, `receive_text`, `close`, `headers`)."""

    def __init__(self, websocket: Any, *, tenant_id: int, user: User, branch_id: Optional[int], cursor: Optional[str],
                 token: Optional[str] = None):
        self.ws = websocket
        self.tid = tenant_id
        self.user = user
        self.token = token
        self.req_branch = branch_id
        self.cursor = cursor
        self.scope: Optional[Scope] = None
        self.last_sent: int = 0
        self.connection_id = f"ws-{uuid.uuid4().hex[:10]}"
        self.outgoing: asyncio.Queue[str] = asyncio.Queue(maxsize=QUEUE_MAX)
        self.last_inbound = asyncio.get_event_loop().time()
        self.closed = False
        self.close_code: Optional[int] = None
        self.overflowed = False

    # ---------- yordamchilar ----------
    async def _send(self, obj: dict) -> None:
        await self.ws.send_text(json.dumps(obj, ensure_ascii=False, default=str))

    async def _close(self, code: int, reason: str = "") -> None:
        if self.closed:
            return
        self.closed = True
        self.close_code = code
        try:
            await self.ws.close(code=code, reason=reason[:120])
        except Exception:  # noqa: BLE001
            pass

    def _enqueue(self, payload: str) -> None:
        try:
            self.outgoing.put_nowait(payload)
        except asyncio.QueueFull:
            # Sekin client: jim tashlamaymiz — navbat tozalanadi, resync so'raladi, oqim boshdan davom etadi
            self.overflowed = True
            while not self.outgoing.empty():
                try:
                    self.outgoing.get_nowait()
                except asyncio.QueueEmpty:
                    break

    async def _resolve_scope(self, session) -> None:
        """Rol + filial + bo'limlar (`resolve_ctx` — HTTP bilan bir xil); V2Error → 4403."""
        ctx = await resolve_ctx(session, self.user, self.req_branch)
        ctx.tenant_id = self.tid
        self.scope = Scope.of(ctx)

    # ---------- bosqichlar ----------
    async def run(self) -> None:
        count = _connections.get(self.tid, 0)
        if count >= MAX_CONN_PER_TENANT:
            await self._send({"type": "error", "code": "OVERLOADED", "retryable": True})
            await self._close(CLOSE_OVERLOAD, "too many connections")
            return
        _connections[self.tid] = count + 1
        try:
            await self._serve()
        finally:
            _connections[self.tid] = max(0, _connections.get(self.tid, 1) - 1)

    async def _serve(self) -> None:
        try:
            async with tenancy.tenant_session(self.tid) as session:
                await self._resolve_scope(session)
        except E.V2Error as exc:
            await self._send({"type": "error", "code": exc.code, "retryable": False})
            await self._close(CLOSE_SCOPE, exc.code)
            return
        except Exception as exc:  # noqa: BLE001
            log.warning("kitchen ws scope failed: %r", exc)
            await self._close(CLOSE_SCOPE, "SCOPE_UNAVAILABLE")
            return
        assert self.scope is not None

        # 1) Avval obuna (jonli xabarlar buferga), keyin DB — oraliqda hodisa yo'qolmaydi
        local = bus.subscribe_local(self.tid)
        pubsub = None
        r = await get_redis()
        if r is not None:
            try:
                pubsub = r.pubsub()
                await pubsub.subscribe(bus.stream_key(self.tid))
                await asyncio.wait_for(pubsub.get_message(timeout=0.5), timeout=2)
            except Exception as e:  # noqa: BLE001
                log.warning("kitchen ws redis subscribe failed, memory bus only: %s", e)
                pubsub = None

        try:
            # 2) hello + replay (yoki resync)
            resume, head = await self._bootstrap()
            await self._send({
                "type": "hello", "protocol_version": PROTOCOL_VERSION, "connection_id": self.connection_id,
                "branch_id": self.scope.branch_id, "role": self.scope.role, "server_time": _now(),
                "heartbeat_interval_seconds": int(HEARTBEAT_INTERVAL), "resume_supported": True,
                "resume_status": resume, "cursor": encode_cursor(head) if head else None,
            })
            if resume == "resync_required":
                await self._send({"type": "resync_required", "code": "RESYNC_REQUIRED", "reason": "CURSOR_EXPIRED",
                                  "branch_id": self.scope.branch_id, "cursor": encode_cursor(head) if head else None,
                                  "resources": self._resources()})
            await self._catch_up()
            # 3) jonli oqim
            tasks = [asyncio.create_task(self._reader()), asyncio.create_task(self._writer()),
                     asyncio.create_task(self._forwarder(local, pubsub)), asyncio.create_task(self._maintenance())]
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in pending:
                t.cancel()
            for t in done:
                exc = t.exception() if not t.cancelled() else None
                if exc is not None and not isinstance(exc, WebSocketDisconnect):
                    log.debug("kitchen ws ended: %r", exc)
        except WebSocketDisconnect:
            pass
        except Exception as exc:  # noqa: BLE001
            log.debug("kitchen ws failed: %r", exc)
        finally:
            bus.unsubscribe_local(self.tid, local)
            if pubsub is not None:
                try:
                    await pubsub.unsubscribe(bus.stream_key(self.tid))
                    await pubsub.aclose()
                except Exception:  # noqa: BLE001
                    pass
            await self._close(1000)

    def _resources(self) -> list[str]:
        role = self.scope.role if self.scope else ""
        base = ["map", "open_orders", "availability", "day"]
        if role == "COOK":
            return ["queue", "availability", "day"]
        if role in ("CASHIER", "MANAGER", "OWNER"):
            return base + ["sales", "print_jobs", "sales_station", "customers", "cashboxes"]
        return base + ["print_jobs", "reservations"]

    async def _bootstrap(self) -> tuple[str, int]:
        """Cursor'ni tekshiradi: (resume_status, head). Yaroqsiz/eski cursor → resync, oqim boshdan (head)."""
        async with tenancy.tenant_session(self.tid) as session:
            head = int(await session.scalar(select(KitchenEvent.id).order_by(KitchenEvent.id.desc()).limit(1)) or 0)
            if not self.cursor:
                self.last_sent = head
                return "fresh", head
            try:
                after = decode_cursor(self.cursor)
            except E.V2Error:
                after = None
            if after is None or after > head:
                self.last_sent = head
                return "resync_required", head
            # Tarix chegarasi — jadvaldagi eng eski qator (ko'rinadigan emas: ko'rinmaydigan qatorlar ham tarixdir)
            oldest = await session.scalar(select(KitchenEvent.id).order_by(KitchenEvent.id).limit(1))
            if oldest is not None and after < int(oldest) - 1:
                self.last_sent = head
                return "resync_required", head
            self.last_sent = after
            return "accepted", head

    async def _catch_up(self) -> int:
        """`last_sent` dan keyingi ko'rinadigan hodisalar — DB'dan, tartib bilan (replay va durable tiklash)."""
        sent = 0
        while True:
            async with tenancy.tenant_session(self.tid) as session:
                # Avval bosh (watermark), keyin shu boshgacha qatorlar — oraliqda commit bo'lgan hodisa keyingi
                # catch-up'ga qoladi, hech qachon "o'tib ketgan" hisoblanmaydi
                head = int(await session.scalar(select(KitchenEvent.id).order_by(KitchenEvent.id.desc()).limit(1)) or 0)
                if head <= self.last_sent:
                    return sent
                rows = (await session.execute(
                    select(KitchenEvent).where(sql_filter(self.scope), KitchenEvent.id > self.last_sent, KitchenEvent.id <= head)
                    .order_by(KitchenEvent.id).limit(REPLAY_BATCH))).scalars().all()
            for ev in rows:
                self._enqueue(json.dumps(envelope(ev), ensure_ascii=False, default=str))
                self.last_sent = max(self.last_sent, ev.id)
                sent += 1
            if len(rows) < REPLAY_BATCH:
                self.last_sent = head
                return sent

    async def _reader(self) -> None:
        while True:
            data = await self.ws.receive_text()
            self.last_inbound = asyncio.get_event_loop().time()
            try:
                msg = json.loads(data)
            except Exception:  # noqa: BLE001
                continue
            if isinstance(msg, dict) and msg.get("type") == "ping":
                pong: dict[str, Any] = {"type": "pong", "server_time": _now()}
                if msg.get("id") is not None:
                    pong["id"] = msg["id"]
                self._enqueue(json.dumps(pong))

    async def _writer(self) -> None:
        idle = 0.0
        while True:
            try:
                payload = await asyncio.wait_for(self.outgoing.get(), timeout=1.0)
                await self.ws.send_text(payload)
                idle = 0.0
            except asyncio.TimeoutError:
                idle += 1.0
                if idle >= HEARTBEAT_INTERVAL:
                    idle = 0.0
                    await self._send({"type": "ping", "server_time": _now()})
            if self.overflowed:
                self.overflowed = False
                async with tenancy.tenant_session(self.tid) as session:
                    head = int(await session.scalar(select(KitchenEvent.id).order_by(KitchenEvent.id.desc()).limit(1)) or 0)
                self.last_sent = max(self.last_sent, head)
                await self._send({"type": "resync_required", "code": "RESYNC_REQUIRED", "reason": "QUEUE_OVERFLOW",
                                  "branch_id": self.scope.branch_id, "cursor": encode_cursor(head) if head else None,
                                  "resources": self._resources()})

    async def _forwarder(self, local: asyncio.Queue, pubsub) -> None:
        """Jonli xabarlar (Redis pub/sub yoki xotira shinasi) → faqat ko'rinadigan kitchen hodisalari, id tartibida."""
        while True:
            payload: Optional[str] = None
            try:
                payload = local.get_nowait()
            except asyncio.QueueEmpty:
                pass
            if payload is None and pubsub is not None:
                msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                if msg is not None:
                    payload = msg["data"] if isinstance(msg["data"], str) else msg["data"].decode()
            elif payload is None:
                try:
                    payload = await asyncio.wait_for(local.get(), timeout=1.0)
                except asyncio.TimeoutError:
                    payload = None
            if payload is None:
                continue
            await self._on_live(payload)

    async def _on_live(self, payload: str) -> None:
        try:
            ev = json.loads(payload)
        except Exception:  # noqa: BLE001
            return
        if not isinstance(ev, dict):
            return
        eid = event_id_of(ev.get("event_id"))
        if eid is None:
            return                      # umumiy `changed`/`station` signallari bu kanalga kirmaydi (default-deny)
        if eid <= self.last_sent:
            return                      # replay'da yoki catch-up'da yuborilgan — dublikat emas
        if eid > self.last_sent + 1:
            # Oraliq bo'sh emas — avval DB'dan tartib bilan (boshqa worker nashr qilmagan bo'lishi mumkin)
            await self._catch_up()
            if eid <= self.last_sent:
                return
        if ev.get("type") in ("changed", "station", "stations"):
            return
        self.last_sent = eid
        if not self.scope or not visible(self.scope, ev):
            return
        ev.pop("at", None)
        self._enqueue(json.dumps(ev, ensure_ascii=False, default=str))

    async def _maintenance(self) -> None:
        """Durable catch-up, heartbeat nazorati va sessiya qayta tekshiruvi."""
        loop = asyncio.get_event_loop()
        last_catchup = last_reval = loop.time()
        while True:
            await asyncio.sleep(1.0)
            now = loop.time()
            if now - self.last_inbound > HEARTBEAT_TIMEOUT:
                await self._send({"type": "error", "code": "HEARTBEAT_TIMEOUT", "retryable": True})
                await self._close(CLOSE_HEARTBEAT, "heartbeat timeout")
                return
            if now - last_catchup >= CATCHUP_EVERY:
                last_catchup = now
                try:
                    await self._catch_up()
                except Exception as e:  # noqa: BLE001
                    log.debug("kitchen ws catch-up failed: %r", e)
            if now - last_reval >= REVALIDATE_EVERY:
                last_reval = now
                if not await self._revalidate():
                    return

    async def _revalidate(self) -> bool:
        """Token muddati / hisob yoki kompaniya bloki → 4401; filial yoki rol o'zgardi → 4403; COOK bo'limlari yangilanadi."""
        from apps.user.di import get_current_user
        try:
            async with tenancy.tenant_session(self.tid) as session:
                if self.token:
                    try:
                        self.user = await get_current_user(self.token, session)
                    except Exception:  # noqa: BLE001
                        await self._send({"type": "error", "code": "AUTH_EXPIRED", "retryable": False})
                        await self._close(CLOSE_AUTH, "AUTH_EXPIRED")
                        return False
                old = self.scope
                try:
                    await self._resolve_scope(session)
                except E.V2Error as exc:
                    await self._send({"type": "error", "code": exc.code, "retryable": False})
                    await self._close(CLOSE_SCOPE, exc.code)
                    return False
                if old and self.scope and (old.branch_id != self.scope.branch_id or old.role != self.scope.role):
                    await self._send({"type": "error", "code": "SCOPE_CHANGED", "retryable": True})
                    await self._close(CLOSE_SCOPE, "SCOPE_CHANGED")
                    return False
        except Exception as e:  # noqa: BLE001
            log.debug("kitchen ws revalidate skipped: %r", e)
        return True


@router.websocket("/ws")
async def kitchen_ws(websocket: WebSocket, branch_id: Optional[int] = Query(None), cursor: Optional[str] = Query(None),
                     token: Optional[str] = Query(None, description="Moslik uchun; afzali `Authorization: Bearer`.")):
    """Oshxona + kassir jonli oqimi (docs/REALTIME.md «Kitchen v2 WebSocket»). Faqat signal — biznes yozuvlar REST'da."""
    await websocket.accept()
    tid, user, _tok = await authenticate(websocket, token)
    if tid is None or user is None:
        try:
            await websocket.send_text(json.dumps({"type": "error", "code": "AUTH_REQUIRED", "retryable": False}))
            await websocket.close(code=CLOSE_AUTH, reason="AUTH_REQUIRED")
        except Exception:  # noqa: BLE001
            pass
        return
    sock = KitchenSocket(websocket, tenant_id=tid, user=user, branch_id=branch_id, cursor=cursor, token=_tok)
    await sock.run()
    if websocket.client_state != WebSocketState.DISCONNECTED:
        try:
            await websocket.close()
        except Exception:  # noqa: BLE001
            pass
