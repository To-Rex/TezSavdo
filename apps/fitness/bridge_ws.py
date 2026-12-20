"""Ko'prik WebSocket — `WSS /api/v1/fitness/bridge/ws` (B27).

Oqim: `hello` → kutayotgan ishlar → jonli. Server yuboradi: `hello`, `jobs` (holat ishlari),
bir martalik buyruqlar (`{"type": "CONFIGURE_TERMINAL", "request_id", "payload"}`), `ping`.
Ko'prik yuboradi: `ack` (buyruq natijasi), `status`, `pong`. Holat ishlarining natijasi —
`POST /jobs/ack` (HTTP).

Ishlarni topish: server har soniyada shu ko'prik terminallarida `applied_rev < rev` qatorlarini va
ochiq buyruqlarni tekshiradi (bitta kichik so'rov — ko'prik soni zallar soniga teng). Bu server ichidagi
tekshiruv: zal kompyuteri so'rab turmaydi, unga ish tayyor bo'lgan zahoti «itarib» beriladi (K1).
Redis bor-yo'qligiga bog'liq emas — ilgari uyg'otish signali Redis bor joyda (prod) umuman kelmasdi.

Yopish kodlari: 4401 — kalit bekor / noto'g'ri, 4403 — kompaniya faol emas yoki fitnes emas,
4409 — shu ko'prik yangi ulanish ochdi (eskisi yopiladi).
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect

from apps.fitness import bridge_auth as auth
from apps.fitness import bridge_service as bs
from apps.fitness import bridge_sync as bsync
from apps.fitness.bridge_routes import _bridge_terminals, apply_status
from config import tenancy

log = logging.getLogger(__name__)

router = APIRouter()

TICK = 1.0                    # ish / buyruq bor-yo'qligini tekshirish
PING_EVERY = 25.0             # jim turmasin (proksi ulanishni uzmasin)
KEY_CHECK_EVERY = 30.0        # kalit hali amaldami (uzilgan ko'prik darhol to'xtasin)
RESEND_AFTER = 600.0          # tasdiqlanmagan ish shuncha soniyadan keyin qayta yuboriladi
RETRY_AFTER = 60.0            # vaqtinchalik xato bergan ish (terminal o'chiq) — tezroq qayta

#: ko'prik → hozirgi ulanish belgisi. Yangi ulanish eskisini almashtiradi: yarim o'lik eski ulanish
#: (tarmoq uzilgan, lekin server hali bilmaydi) buyruqni olib, yo'qotib qo'ymasin
_live: dict[int, str] = {}


def _token(websocket: WebSocket) -> str:
    raw = websocket.headers.get("authorization") or ""
    return raw[7:].strip() if raw.lower().startswith("bearer ") else ""


async def _authorize(token: str):
    """Kalit → faol ko'prik → faol FITNES kompaniya. Qaytadi: (ctx, yopish kodi, sabab)."""
    if not auth.is_bridge_token(token):
        return None, 4401, "kalit kerak"
    async with tenancy.control_session() as control:
        row = await bs.by_work_key(control, token)
        if row is None or row.tenant_id is None:
            return None, 4401, "kalit bekor qilingan"
        try:
            await auth.check_tenant(int(row.tenant_id))
        except HTTPException as e:
            code = 4401 if e.status_code == 401 else 4403
            return None, code, "kompaniya faol emas yoki fitnes emas"
        bs.confirm_key(row)
        await bs.touch(control, row)
        await control.commit()
        ctx = auth.BridgeCtx(bridge_id=int(row.id), tenant_id=int(row.tenant_id), branch_id=row.branch_id, row=None)
    return ctx, 0, ""


@router.websocket("/fitness/bridge/ws")
async def bridge_ws(websocket: WebSocket) -> None:
    """Ko'prik bilan doimiy aloqa (B27)."""
    token = _token(websocket)
    try:
        ctx, code, reason = await _authorize(token)
    except Exception as e:  # noqa: BLE001 — markaziy baza yopiq
        log.warning("ko'prik WS: kalit tekshirilmadi — %s", e)
        await websocket.close(code=1011, reason="server xatosi")
        return
    if ctx is None:
        await websocket.close(code=code, reason=reason)
        return

    await websocket.accept()
    log.info("ko'prik ulandi: bridge=%s tenant=%s", ctx.bridge_id, ctx.tenant_id)
    conn = f"{id(websocket)}:{time.monotonic()}"
    _live[ctx.bridge_id] = conn
    receiver = asyncio.create_task(_receive_loop(websocket, ctx))
    try:
        await _send_hello(websocket, ctx)
        await _send_loop(websocket, ctx, token, receiver, conn)
    except WebSocketDisconnect:
        pass
    except Exception as e:  # noqa: BLE001
        log.info("ko'prik WS uzildi: %s", e)
    finally:
        receiver.cancel()
        try:
            await receiver
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
            pass
        if _live.get(ctx.bridge_id) == conn:
            _live.pop(ctx.bridge_id, None)
        log.info("ko'prik uzildi: bridge=%s", ctx.bridge_id)


async def _send_loop(websocket: WebSocket, ctx: auth.BridgeCtx, token: str, receiver: asyncio.Task,
                     conn: str) -> None:
    sent: dict[tuple[str, str], tuple[int, float]] = {}      # (terminal, employee_no) → (rev, qachon)
    last_ping = last_key = time.monotonic()
    while not receiver.done():
        if _live.get(ctx.bridge_id) != conn:
            await websocket.close(code=4409, reason="yangi ulanish ochildi")
            return
        now = time.monotonic()
        if now - last_key >= KEY_CHECK_EVERY:
            last_key = now
            again, code, reason = await _authorize(token)
            if again is None:
                await websocket.close(code=code, reason=reason)
                return
            if again.tenant_id != ctx.tenant_id or again.branch_id != ctx.branch_id:
                # ko'prik boshqa kompaniya / filialga o'tkazildi (`bridge_move`) — yangi ulanish yangisiga boradi
                await websocket.close(code=4410, reason="ko'prik boshqa kompaniyaga o'tkazildi")
                return
        await _push_commands(websocket, ctx)
        await _push_jobs(websocket, ctx, sent)
        if now - last_ping >= PING_EVERY:
            last_ping = now
            await websocket.send_text(json.dumps({"type": "ping", "now": _now()}))
        await asyncio.sleep(TICK)


async def _receive_loop(websocket: WebSocket, ctx: auth.BridgeCtx) -> None:
    """Ko'prikdan kelgan xabarlar: buyruq natijasi (`ack`), holat (`status`), `pong`."""
    while True:
        message = await websocket.receive_text()
        try:
            data = json.loads(message)
        except ValueError:
            continue
        if not isinstance(data, dict):
            continue
        try:
            await _handle(ctx, data)
        except Exception as e:  # noqa: BLE001 — bitta xabar ulanishni uzmasin
            log.warning("ko'prik xabari qayta ishlanmadi (%s): %s", data.get("type"), e)


async def _handle(ctx: auth.BridgeCtx, data: dict) -> None:
    kind = str(data.get("type") or "")
    if kind == "ack" and data.get("request_id"):
        async with tenancy.control_session() as control:
            cmd = await bs.apply_command_result(control, ctx.bridge_id, data)
            if cmd is not None:
                await control.commit()
        await bsync.after_command(ctx.tenant_id, ctx.bridge_id, cmd)
        return
    if kind == "status":
        async with tenancy.control_session() as control:
            row = await bs.by_id(control, ctx.bridge_id)
            if row is not None:
                apply_status(row, data)
                await bs.touch(control, row)
                await control.commit()
        terminals = data.get("terminals") if isinstance(data.get("terminals"), list) else []
        if terminals:
            async with tenancy.tenant_session(ctx.tenant_id) as session:
                mine = await _bridge_terminals(session, ctx.bridge_id, active_only=False)
                now = datetime.now()
                for item in terminals[:50]:
                    terminal = mine.get(str(item.get("serial") or "")) if isinstance(item, dict) else None
                    if terminal is not None:
                        terminal.online, terminal.last_seen_at = bool(item.get("online")), now
                await session.commit()


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


async def _send_hello(websocket: WebSocket, ctx: auth.BridgeCtx) -> None:
    """`hello` (B27): server vaqti, sozlamalar, shu ko'prik terminallari."""
    payload = {"type": "hello", "now": _now(), "company_id": ctx.tenant_id, "branch_id": ctx.branch_id,
               "terminals": [], "settings": {}}
    try:
        async with tenancy.tenant_session(ctx.tenant_id) as session:
            values = await bsync._setting_values(session)            # noqa: SLF001 — faqat o'qish
            terminals = await _bridge_terminals(session, ctx.bridge_id)
            payload["terminals"] = [{"serial": t.serial, "direction": t.direction, "host": t.host or ""}
                                    for t in terminals.values()]
            payload["settings"] = {"face_enabled": bool(values.get("face_enabled"))}
    except Exception as e:  # noqa: BLE001
        log.debug("hello: terminallar o'qilmadi (%s)", e)
    await websocket.send_text(json.dumps(payload, ensure_ascii=False))


async def _push_commands(websocket: WebSocket, ctx: auth.BridgeCtx) -> None:
    """Saytdan berilgan bir martalik buyruqlar (B62) — har biri bir marta, parol bilan bo'lsa ham."""
    async with tenancy.control_session() as control:
        commands = await bs.take_commands(control, ctx.bridge_id)
        await control.commit()
    for command in commands:
        await websocket.send_text(json.dumps(command, ensure_ascii=False))


async def _push_jobs(websocket: WebSocket, ctx: auth.BridgeCtx, sent: dict) -> None:
    """Kutayotgan holat ishlari (B28). Bir ish shu ulanishda bir marta; tasdiq kelmasa — `RESEND_AFTER`."""
    async with tenancy.tenant_session(ctx.tenant_id) as session:
        enabled = await bsync.effective_enabled(session)
        jobs = await bsync.state_jobs(session, ctx.bridge_id, enabled=enabled)
    now = time.monotonic()
    fresh = []
    for job in jobs:
        key = (job["terminal"], job["employee_no"])
        previous = sent.get(key)
        wait = RETRY_AFTER if job.get("tries") else RESEND_AFTER
        if previous is not None and previous[0] == job["rev"] and now - previous[1] < wait:
            continue
        sent[key] = (job["rev"], now)
        fresh.append(job)
    if fresh:
        await websocket.send_text(json.dumps({"type": "jobs", "jobs": fresh}, ensure_ascii=False))
