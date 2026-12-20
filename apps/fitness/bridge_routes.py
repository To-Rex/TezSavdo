"""Ko'prik API — `/api/v1/fitness/bridge/*` (B57–B65, 4.7a).

Kirish ikki xil:

  * **ochiq** (sir bilan): `POST /enroll`, `POST /enroll/status` — bog'lanmagan ko'prik shu yergacha;
  * **kalit bilan** (`mxfb_live_…`): qolgan hamma yo'l. Kalit faqat shu prefiksda — `get_current_user`
    uni qabul qilmaydi (Q7). `TenantMiddleware` kalitdan kompaniyani aniqlaydi va so'rov FAQAT o'sha
    kompaniya bazasiga boradi (`bridge_auth.get_bridge` buni yana tekshiradi).

Muhim qoidalar:

  * hodisa **hech qachon mazmuni uchun 4xx bilan rad etilmaydi** (Q9) — aks holda ko'prik uni abadiy
    qayta yuborardi (`POST /fiscal/events` qoidasi); bitta buzuq hodisa qolganlarini ham to'xtatmaydi;
  * terminal paroli bazaga yozilmaydi, jurnalga tushmaydi (B63) — `bridge_secrets` orqali bir marta;
  * ko'prik faqat O'Z terminallarining ishlarini oladi va tasdiqlaydi (bir kompaniyada bir necha zal).
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer.models import Customer
from apps.fitness import bridge_auth as auth
from apps.fitness import bridge_service as bs
from apps.fitness import bridge_sync as bsync
from apps.fitness import event_photos
from apps.fitness import passage
from apps.fitness import people
from apps.fitness import photos
from apps.fitness import settings as fs
from apps.fitness import service as fsvc
from apps.fitness.control_models import ACTIVE, FitnessBridge, FitnessCommand
from apps.fitness.models import (FitnessMember, FitnessTerminal, FitnessTerminalEvent,
                                 FitnessTerminalPerson, FitnessVisit)
from config import tenancy
from config.database import get_async_session, get_control_session

log = logging.getLogger(__name__)

router = APIRouter(prefix="/fitness/bridge", tags=["fitness-bridge"])

MAX_EVENTS = 200                    # B20: bir so'rovda ko'pi bilan
MAX_RESULTS = 500
#: hodisa turi → tashrifning kirish usuli (`FitnessVisit.method`, hisobotda «kirish usuli» — B41)
VISIT_METHOD = {"FACE_OK": "FACE", "CARD_OK": "CARD"}


# --------------------------------------------------------------------------- yordamchilar


async def _body(request: Request) -> dict:
    """So'rov tanasi. `pending_bridge` o'qigan bo'lsa — o'sha (qayta o'qib bo'lmaydi)."""
    cached = getattr(request.state, "bridge_body", None)
    if isinstance(cached, dict):
        return cached
    try:
        data = await request.json()
    except Exception:  # noqa: BLE001 — tana yo'q / buzuq
        return {}
    data = data if isinstance(data, dict) else {}
    request.state.bridge_body = data
    return data


def _err(code: str, message: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


def _seen(data: dict) -> Optional[list]:
    """Ko'prik ko'rgan terminallar: `serials` (satr yoki `{serial, host, model}`) yoki `info.terminals`."""
    items = data.get("serials")
    if items is None:
        items = (data.get("info") or {}).get("terminals") if isinstance(data.get("info"), dict) else None
    return list(items) if isinstance(items, list) else None


async def _bridge_terminals(session: AsyncSession, bridge_id: int, *, active_only: bool = True) -> dict:
    query = select(FitnessTerminal).where(FitnessTerminal.bridge_id == bridge_id)
    if active_only:
        query = query.where(FitnessTerminal.is_active.is_(True))
    return {t.serial: t for t in (await session.execute(query)).scalars().all()}


# --------------------------------------------------------------------------- ro'yxatga yozilish


@router.post("/enroll")
async def enroll(request: Request, control: AsyncSession = Depends(get_control_session)):
    """Birinchi ulanish (B57). Ko'prik o'z raqami va sirini yuboradi; server faqat xeshini saqlaydi."""
    data = await _body(request)
    uid, secret = str(data.get("uid") or ""), str(data.get("secret") or "")
    info = data.get("info") if isinstance(data.get("info"), dict) else {}
    ip = await auth.client_ip(request)
    try:
        row = await bs.enroll(control, uid=uid, secret=secret, info=info, ip=ip, serials=_seen(data))
    except bs.EnrollError as e:
        await control.rollback()
        return _err(e.code, e.message, status=e.status)
    await control.commit()
    log.info("ko'prik ro'yxatga yozildi: id=%s ip=%s", row.id, ip)
    return {"ok": True, "status": row.status, "bridge_id": row.id}


@router.post("/enroll/status")
async def enroll_status(request: Request, control: AsyncSession = Depends(get_control_session),
                        row: FitnessBridge = Depends(auth.pending_bridge)):
    """«Meni bog'lashdimi?» (B58).

    Bog'lanmagan — `linked: false` va ko'rgan terminallari yoziladi (saytda ko'rinsin). Bog'langan —
    ish kaliti shu javobda keladi (har so'rovda yangi, eskisi bekor). Kalit birinchi ishlatilganda sir
    o'chadi va bu yo'l shu ko'prik uchun yopiladi.
    """
    data = await _body(request)
    info = data.get("info") if isinstance(data.get("info"), dict) else {}
    if info.get("version"):
        row.app_version = str(info["version"])[:40]
    if info.get("hostname"):
        row.hostname = str(info["hostname"])[:120]
    await bs.touch(control, row, ip=await auth.client_ip(request))
    if row.status == ACTIVE:
        raw = await bs.issue_key(control, row)
        await control.commit()
        log.info("ko'prik kalitni oldi: id=%s kompaniya=%s", row.id, row.tenant_id)
        return {"linked": True, "bridge_id": row.id, "company_id": row.tenant_id,
                "branch_id": row.branch_id, "work_key": raw}
    seen = _seen(data)
    if seen is not None:
        row.seen_terminals = json.dumps(bs.clean_seen(seen), ensure_ascii=False)
        await bs._match_serial(control, row, datetime.now())        # noqa: SLF001 — ichki yordamchi
    await control.commit()
    return {"linked": False, "bridge_id": row.id}


# --------------------------------------------------------------------------- kalit bilan


@router.get("/hello")
async def hello(ctx: auth.BridgeCtx = Depends(auth.get_bridge),
                session: AsyncSession = Depends(get_async_session)):
    """Ulanish boshida: server vaqti, sozlamalar, shu ko'prik terminallari (B27)."""
    values = await bsync._setting_values(session)                  # noqa: SLF001 — faqat o'qish
    terminals = await _bridge_terminals(session, ctx.bridge_id)
    return {
        "ok": True, "now": datetime.now().astimezone().isoformat(timespec="seconds"),
        "company_id": ctx.tenant_id, "branch_id": ctx.branch_id,
        "settings": {"face_enabled": bool(values.get("face_enabled")),
                     "face_keep_days": int(values.get("face_keep_days", 30) or 30)},
        "terminals": [{"serial": t.serial, "direction": t.direction, "name": t.name or "", "host": t.host or ""}
                      for t in terminals.values()],
    }


@router.get("/jobs")
async def jobs(ctx: auth.BridgeCtx = Depends(auth.get_bridge),
               session: AsyncSession = Depends(get_async_session),
               control: AsyncSession = Depends(get_control_session)):
    """Zaxira yo'l (WebSocket ishlamaganda, B29): kutayotgan holat ishlari va bir martalik buyruqlar.

    Holat ishlari alohida saqlanmaydi (Q3) — `applied_rev < rev` qatorlarining HOZIRGI holati.
    Yuz terminali o'chiq bo'lsa ham bu yo'l ochiq: odamlarni terminaldan olib tashlash ishlari kelsin.
    """
    enabled = await bsync.effective_enabled(session)
    state = await bsync.state_jobs(session, ctx.bridge_id, enabled=enabled)
    commands = await bs.take_commands(control, ctx.bridge_id)
    await control.commit()
    return {"jobs": state, "commands": commands}


@router.post("/jobs/ack")
async def ack(request: Request, ctx: auth.BridgeCtx = Depends(auth.get_bridge),
              session: AsyncSession = Depends(get_async_session),
              control: AsyncSession = Depends(get_control_session)):
    """Bajarilgan ishlar natijasi (B30). `applied_rev` faqat **kattaroq yoki teng** rev da o'zgaradi."""
    data = await _body(request)
    results = data.get("results") if isinstance(data.get("results"), list) else []
    terminals = await _bridge_terminals(session, ctx.bridge_id, active_only=False)
    now = datetime.now()
    done_commands = []
    for item in results[:MAX_RESULTS]:
        if not isinstance(item, dict):
            continue
        if item.get("request_id"):                    # bir martalik buyruq natijasi
            cmd = await bs.apply_command_result(control, ctx.bridge_id, item, now=now)
            if cmd is not None:
                done_commands.append(cmd)
            continue
        terminal = terminals.get(str(item.get("terminal") or ""))
        if terminal is None:
            continue                                  # boshqa ko'prik terminali — tegilmaydi
        row = (await session.execute(
            select(FitnessTerminalPerson).where(FitnessTerminalPerson.terminal_id == terminal.id,
                                                FitnessTerminalPerson.employee_no == str(item.get("employee_no") or ""))
        )).scalar_one_or_none()
        if row is None:
            continue
        try:
            rev = int(item.get("rev") or 0)
        except (TypeError, ValueError):
            continue
        if rev < int(row.applied_rev or 0) or rev > int(row.rev or 0):
            continue                                  # eski yoki hali bo'lmagan rev
        if not item.get("ok") and item.get("retry"):
            # vaqtinchalik xato (terminal o'chiq, parol noto'g'ri, hali sozlanmagan) — ish kutishda
            # qoladi va qayta yuboriladi (K24); xato saytda ko'rinadi
            row.sync_state = "ERROR"
            row.error_code = str(item.get("code") or "UNKNOWN")[:40]
            row.error_text = str(item.get("message") or "")[:500] or None
            row.tries = int(row.tries or 0) + 1
            continue
        row.applied_rev = rev
        row.applied_at = now
        if item.get("ok"):
            row.sync_state, row.error_code, row.error_text, row.tries = "SYNCED", None, None, 0
        else:
            row.sync_state = "ERROR"
            row.error_code = str(item.get("code") or "UNKNOWN")[:40]
            row.error_text = str(item.get("message") or "")[:500] or None
            row.tries = int(row.tries or 0) + 1
    await session.commit()
    await control.commit()
    for cmd in done_commands:
        await bsync.after_command(ctx.tenant_id, ctx.bridge_id, cmd)
    # boshqa kompaniyaga o'tkazish so'ralgan bo'lsa: qurilma tozalangach o'zi tugaydi (`bridge_move`)
    from apps.fitness import bridge_move
    await bridge_move.maybe_finish(ctx.tenant_id, ctx.bridge_id)
    return {"ok": True}


@router.post("/events")
async def push_events(request: Request, ctx: auth.BridgeCtx = Depends(auth.get_bridge),
                      session: AsyncSession = Depends(get_async_session)):
    """Terminal hodisalari (B20–B24). Takror `(terminal, serialNo)` — jim o'tkaziladi.

    **Q9: mazmun uchun 4xx YO'Q** — buzuq / uzun maydon kesiladi va «qabul qilindi» aytiladi, bitta
    hodisadagi xato (hatto baza xatosi) faqat o'sha hodisani tashlaydi.
    """
    data = await _body(request)
    events = data.get("events") if isinstance(data.get("events"), list) else []
    if not await bsync.effective_enabled(session):
        # o'chiq — hodisa yozilmaydi, lekin 4xx ham emas (ko'prik qayta yubormasin)
        return {"accepted": [str(e.get("serial_no") or "") for e in events[:MAX_EVENTS] if isinstance(e, dict)],
                "skipped": 0, "disabled": True}
    terminals = await _bridge_terminals(session, ctx.bridge_id, active_only=False)
    accepted: list[str] = []
    skipped = 0
    # qaysi hodisaning surati kerak — ko'prik ularni terminaldan olib `POST /events/photo` bilan yuboradi
    photo_mode = fs.normalize(await bsync._setting_values(session))["event_photo_mode"]   # noqa: SLF001
    pictures: list[dict] = []
    for item in events[:MAX_EVENTS]:
        if not isinstance(item, dict):
            skipped += 1
            continue
        serial_no = str(item.get("serial_no") or "")[:40]
        if not serial_no:
            skipped += 1
            continue
        accepted.append(serial_no)                 # har holda «qabul qilindi» — Q9
        terminal = terminals.get(str(item.get("terminal") or "")[:80])
        if terminal is None:
            skipped += 1
            continue
        exists = (await session.execute(
            select(FitnessTerminalEvent.id).where(FitnessTerminalEvent.terminal_id == terminal.id,
                                                  FitnessTerminalEvent.serial_no == serial_no))).first()
        if exists is not None:
            skipped += 1                            # takror — B20
            continue
        try:
            async with session.begin_nested():
                await _record_event(session, terminal, item, serial_no)
        except Exception:  # noqa: BLE001 — bitta hodisa qolganlarini to'xtatmasin (Q9)
            skipped += 1
            log.exception("terminal hodisasi yozilmadi (terminal %s, %s)", terminal.serial, serial_no)
            continue
        if event_photos.wanted(photo_mode, str(item.get("kind") or "")[:20]):
            pictures.append({"terminal": terminal.serial, "serial_no": serial_no})
    await session.commit()
    out = {"accepted": accepted, "skipped": skipped}
    if pictures:
        out["pictures"] = pictures                 # qo'shimcha maydon — eski ko'prik e'tiborsiz qoldiradi
    return out


async def _read_limited(request: Request, limit: int) -> Optional[bytes]:
    """Tana `limit` baytdan oshsa — `None` (oxirigacha o'qilmaydi)."""
    try:
        if int(request.headers.get("content-length") or 0) > limit:
            return None
    except ValueError:
        pass
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("/events/photo")
async def event_photo(request: Request, ctx: auth.BridgeCtx = Depends(auth.get_bridge),
                      session: AsyncSession = Depends(get_async_session)):
    """Hodisa surati (`?terminal=<seriya>&serial_no=<raqam>`, tana — JPEG). `event_photos.py`.

    Q9 qoidasi: mazmun uchun 4xx YO'Q — kerak bo'lmagan / buzuq surat `{"ok": false, "skipped": sabab}` bilan
    qabul qilinadi (ko'prik qayta yubormasin). Faqat ombor vaqtincha ishlamasa 503 — ko'prik keyinroq qaytaradi.
    """
    terminal_serial = str(request.query_params.get("terminal") or "")[:80]
    serial_no = str(request.query_params.get("serial_no") or "")[:40]
    if not await bsync.effective_enabled(session):
        return {"ok": False, "skipped": "disabled"}
    terminal = (await _bridge_terminals(session, ctx.bridge_id, active_only=False)).get(terminal_serial)
    if terminal is None or not serial_no:
        return {"ok": False, "skipped": "unknown_terminal"}
    event = (await session.execute(
        select(FitnessTerminalEvent).where(FitnessTerminalEvent.terminal_id == terminal.id,
                                           FitnessTerminalEvent.serial_no == serial_no))).scalar_one_or_none()
    if event is None:
        return {"ok": False, "skipped": "unknown_event"}
    if event.photo_key:
        return {"ok": True, "already": True}
    mode = fs.normalize(await bsync._setting_values(session))["event_photo_mode"]   # noqa: SLF001
    if not event_photos.wanted(mode, event.kind):
        return {"ok": False, "skipped": "not_wanted"}
    raw = await _read_limited(request, event_photos.MAX_UPLOAD)
    if raw is None:
        return {"ok": False, "skipped": "too_large"}
    try:
        event.photo_key = event_photos.save(None, tenant_id=ctx.tenant_id, event_id=event.id, raw=raw)
    except photos.PhotoError as e:
        return {"ok": False, "skipped": "invalid", "message": e.message}
    except Exception:  # noqa: BLE001 — ombor (MinIO) vaqtincha javob bermadi
        log.exception("hodisa surati saqlanmadi (terminal %s, %s)", terminal.serial, serial_no)
        raise HTTPException(status_code=503, detail={"code": "PHOTO_UNAVAILABLE",
                                                     "message": "Suratni hozir saqlab bo'lmadi"})
    await session.commit()
    return {"ok": True}


async def _record_event(session: AsyncSession, terminal: FitnessTerminal, item: dict, serial_no: str) -> None:
    """Bitta hodisani jurnalga yozadi va (kerak bo'lsa) tashrif yaratadi (B21–B24)."""
    kind = str(item.get("kind") or "")[:20] or "UNKNOWN"
    employee_no = str(item.get("employee_no") or "")[:40] or None
    happened = _parse_dt(item.get("time")) or datetime.now()
    direction = _direction(item, terminal)
    customer = None
    staff_id = None
    who = people.parse(employee_no) if employee_no else None      # a'zo yoki xodim — raqam oralig'idan
    if who is not None and who[0] == people.MEMBER:
        customer = (await session.execute(
            select(Customer).where(Customer.id == who[1],
                                   Customer.deleted_at.is_(None)))).scalar_one_or_none()
    elif who is not None and who[0] == people.STAFF:
        staff_id = who[1]
    event = FitnessTerminalEvent(
        terminal_id=terminal.id, serial_no=serial_no, happened_at=happened, received_at=datetime.now(),
        kind=kind, direction=direction, employee_no=employee_no,
        customer_id=customer.id if customer is not None else None, user_id=staff_id,
        raw={"major": item.get("major"), "minor": item.get("minor"), "mode": item.get("verify_mode")},
    )
    session.add(event)
    await session.flush()
    method = VISIT_METHOD.get(kind)
    if staff_id is not None:
        # xodim — tashrif yo'q, abonement yo'q: faqat davomat jurnali (kirdi / chiqdi)
        await _staff_passage(session, event, method, happened)
        return
    if kind == "STRANGER":
        # notanish yuz — bir martalik mijoz bo'lishi mumkin: surati shu to'lovga bog'lanadi (`guests.py`)
        await _link_guest(session, event, terminal)
    if direction == passage.BOTH:
        # bitta terminal — kirish ham, chiqish ham: yo'nalishni a'zoning oxirgi tashrifi hal qiladi
        direction = await _resolve_both(session, event, customer, method, happened)
        if direction is None:
            return
    if method is None or customer is None:
        return                                     # rad etilgan / notanish — faqat jurnal (B23)
    if direction == "OUT":
        open_visit = (await session.execute(
            select(FitnessVisit).where(FitnessVisit.customer_id == customer.id,
                                       FitnessVisit.checked_out_at.is_(None),
                                       FitnessVisit.is_cancelled.is_(False))
            .order_by(FitnessVisit.checked_in_at.desc()))).scalars().first()
        if open_visit is not None:
            open_visit.checked_out_at = happened   # B24 — chiqish, yangi tashrif yo'q
            event.visit_id = open_visit.id
        return
    # IN — baholash va tashrif (hodisa vaqti bilan, Q10)
    today = happened.date()
    evaluation, sub = await fsvc.evaluate(session, customer, now=happened, today=today)
    blocked = evaluation.blocks_entry
    visit = await fsvc.record_visit(session, customer, evaluation, sub, now=happened, method=method)
    # tashrif qaysi terminal va qaysi hodisadan kelgani — ikkala shoxda ham (B21)
    visit.terminal_id, visit.terminal_event_id = terminal.id, event.id
    event.visit_id = visit.id
    if blocked:
        # 🔴 bo'lsa ham tashrif yoziladi, lekin limitdan AYIRILMAYDI (B22)
        event.result, event.reason = "red", (evaluation.reason_code or "blocked")[:60]
        return
    event.result, event.reason = evaluation.result, evaluation.reason_code
    # sig'im ko'rsatkichi (saytda) — faol yozuvlar soni
    terminal.people_count = int((await session.execute(
        select(func.count(FitnessTerminalPerson.id)).where(
            FitnessTerminalPerson.terminal_id == terminal.id,
            FitnessTerminalPerson.state == "OPEN"))).scalar() or 0)


async def _staff_passage(session: AsyncSession, event: FitnessTerminalEvent, method: Optional[str],
                         happened: datetime) -> None:
    """Xodim o'tishi (2026-12-04): tashrif yaratilmaydi, faqat jurnal — «Kirish va chiqish» terminalida yo'nalish
    xodimning shu kungi oxirgi o'tishidan aniqlanadi (zalda bo'lsa — chiqdi, aks holda kirdi; `passage` qoidasi)."""
    if method is None:
        event.result, event.reason = "red", "staff_denied"
        if event.direction == passage.BOTH:
            event.direction = passage.IN
        return
    event.result, event.reason = "green", "staff"
    if event.direction != passage.BOTH:
        return
    rules = await fsvc.rules_for(session)
    values = await bsync._setting_values(session)             # noqa: SLF001 — faqat o'qish
    gap = timedelta(minutes=fs.normalize(values)["passage_gap_minutes"])
    max_stay = timedelta(hours=rules.auto_checkout_hours)
    last = (await session.execute(
        select(FitnessTerminalEvent).where(FitnessTerminalEvent.user_id == event.user_id,
                                           FitnessTerminalEvent.id != event.id,
                                           FitnessTerminalEvent.kind.in_(tuple(VISIT_METHOD)),
                                           FitnessTerminalEvent.happened_at <= happened,
                                           FitnessTerminalEvent.direction.in_((passage.IN, passage.OUT)))
        .order_by(FitnessTerminalEvent.happened_at.desc(), FitnessTerminalEvent.id.desc()).limit(1)
    )).scalar_one_or_none()
    if last is None:
        event.direction = passage.IN
        return
    if happened - last.happened_at < gap:
        event.direction, event.reason = last.direction, "repeat_scan"
        return
    inside = last.direction == passage.IN and happened - last.happened_at < max_stay
    event.direction = passage.OUT if inside else passage.IN


async def _link_guest(session: AsyncSession, event: FitnessTerminalEvent, terminal: FitnessTerminal) -> None:
    """Notanish hodisani bir martalik mijoz to'loviga bog'lash — xatosi hodisani yo'qotmaydi (Q9)."""
    from apps.fitness import guests

    try:
        async with session.begin_nested():
            await guests.on_stranger(session, event, terminal)
    except Exception:  # noqa: BLE001
        log.exception("notanish hodisa mehmonga bog'lanmadi (hodisa %s)", event.id)


def _direction(item: dict, terminal: FitnessTerminal) -> str:
    """Hodisa yo'nalishi: `IN` | `OUT` | `BOTH`.

    «Kirish va chiqish» terminali SAYTDA belgilangan bo'lsa — har doim `BOTH` (ko'prik eski bo'lib
    yo'nalishni «IN» deb yuborsa ham: aks holda har chiqish yangi tashrif bo'lardi). Qolganida —
    avvalgidek: ko'prik yuborgani, bo'lmasa terminalniki.
    """
    site = passage.normalize_direction(terminal.direction)
    sent = str(item.get("direction") or "").strip().upper()[:6]
    if site == passage.BOTH or sent == passage.BOTH:
        return passage.BOTH
    return sent if sent in (passage.IN, passage.OUT) else site


async def _resolve_both(session: AsyncSession, event: FitnessTerminalEvent, customer: Optional[Customer],
                        method: Optional[str], happened: datetime) -> Optional[str]:
    """«Kirish va chiqish» terminalidagi o'tish (`passage.resolve`).

    Qaytadi: `IN` — oddiy kirish yo'li davom etadi; `None` — hodisa shu yerda yakunlandi (chiqish,
    takroriy skaner, rad etilgan / notanish urinish). Jurnalda yo'nalish aniqlangan qiymat bo'lib
    qoladi (kirdi / chiqdi) — hisobotlar va «zalda hozir» avvalgidek ishlaydi.
    """
    if customer is None:
        return None                               # notanish — yo'nalish noma'lum, jurnalda `BOTH`
    rules = await fsvc.rules_for(session)
    max_stay = timedelta(hours=rules.auto_checkout_hours)
    visit = await fsvc.last_visit(session, customer.id, at=happened)
    last = passage.LastVisit(visit.checked_in_at, visit.checked_out_at) if visit is not None else None
    if method is None:
        # rad etilgan urinish: zalda bo'lsa — chiqolmadi (xodim ko'rsin), aks holda kirolmadi
        event.direction = passage.denied_direction(last, now=happened, max_stay=max_stay)
        return None
    values = await bsync._setting_values(session)             # noqa: SLF001 — faqat o'qish
    gap = timedelta(minutes=fs.normalize(values)["passage_gap_minutes"])
    decision = passage.resolve(last, now=happened, gap=gap, max_stay=max_stay)
    event.direction = decision.direction
    if decision.action == passage.REPEAT:
        event.reason = decision.reason
        event.visit_id = visit.id if visit is not None else None
        return None
    if decision.action == passage.EXIT:
        visit.checked_out_at = happened           # chiqish — yangi tashrif yo'q, limit ayirilmaydi
        event.visit_id = visit.id
        return None
    if passage.is_stale(last, now=happened, max_stay=max_stay):
        # chiqishda skaner qilinmagan eski tashrif — avtomatik chiqish qoidasi bilan yopiladi
        visit.checked_out_at = visit.checked_in_at + max_stay
    return passage.IN


def _parse_dt(value) -> Optional[datetime]:
    """Terminal vaqti → server vaqti (mintaqasiz). Mintaqali vaqt server mintaqasiga o'giriladi (Q10)."""
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone().replace(tzinfo=None)
    return parsed


# --------------------------------------------------------------------------- terminallar


@router.post("/terminals/report")
async def report_terminals(request: Request, ctx: auth.BridgeCtx = Depends(auth.get_bridge),
                           session: AsyncSession = Depends(get_async_session),
                           control: AsyncSession = Depends(get_control_session)):
    """Ko'prik tarmoqda ko'rgan terminallar (B32).

    Faqat **saytga shu kompaniyaga kiritilgan** seriya raqami ishga tushadi (B7a, Q12); notanishi
    «kiritilmagan» bo'lib ko'rinadi va ishlatilmaydi. Seriya qisqa yoki to'liq yozilgan bo'lishi mumkin
    (`same_serial`); terminal qatori qurilmaning to'liq raqami bilan yoziladi.
    """
    data = await _body(request)
    expected = await bs.serials_for(control, ctx.tenant_id)
    created, unknown, fresh = [], [], 0
    reported = data.get("terminals") if isinstance(data.get("terminals"), list) else []
    seen = bs.clean_seen(reported)
    # ko'prik panelida tanlangan yo'nalish — faqat YANGI terminal qatoriga (keyin sayt egasi)
    sent_direction = {bs.normalize_serial(item.get("serial")): passage.normalize_direction(item.get("direction"))
                      for item in reported if isinstance(item, dict) and item.get("direction")}
    bridge_row = await bs.by_id(control, ctx.bridge_id)
    if bridge_row is not None and seen:
        bridge_row.seen_terminals = json.dumps(seen, ensure_ascii=False)
    existing = {t.serial: t for t in (await session.execute(select(FitnessTerminal))).scalars().all()}
    for item in seen:
        serial = item["serial"]
        match = next((s for s in expected if bs.same_serial(s.serial, serial)), None)
        if match is None:
            unknown.append({"serial": serial, "model": item["model"]})
            continue
        row = existing.get(serial) or next(
            (t for t in existing.values() if bs.same_serial(t.serial, serial)), None)
        if row is None:
            row = FitnessTerminal(bridge_id=ctx.bridge_id, serial=serial, name=match.name or None,
                                  branch_id=match.branch_id or ctx.branch_id,
                                  direction=sent_direction.get(serial, passage.IN))
            session.add(row)
            existing[serial] = row
            fresh += 1
        elif int(row.bridge_id) != ctx.bridge_id:
            # terminal boshqa ko'prikniki. Shu kompaniyaning ishlab turgan ko'prigi bo'lsa — tegilmaydi
            # (bir tarmoqda ikki zal: ikkala ko'prik ham hamma terminalni ko'radi, bir-biridan tortib
            # olmasin). Eski ko'prik uzilgan / boshqa kompaniyaga o'tgan bo'lsa — shu ko'prik oladi.
            owner = await bs.by_id(control, int(row.bridge_id))
            if owner is not None and owner.status == ACTIVE and owner.tenant_id == ctx.tenant_id:
                unknown.append({"serial": serial, "model": item["model"], "owner": int(row.bridge_id)})
                continue
            row.bridge_id = ctx.bridge_id
            fresh += 1
        if row.leaving_at is not None and not row.is_active:
            # ko'prik boshqa kompaniyaga ko'chirilgan edi va qaytdi (`bridge_move.finish` — nofaol + belgi) — terminal
            # yana ishlaydi. Ko'chirish davomida (faol + belgi) tegilmaydi; administrator o'chirgani (belgisiz) — o'chiq
            row.is_active, row.leaving_at = True, None
            fresh += 1
        row.model = item["model"] or row.model
        row.firmware = item["firmware"] or row.firmware
        row.host = item["host"] or row.host
        row.last_seen_at = datetime.now()
        row.online = True
        created.append(row.serial)
    await session.commit()
    await control.commit()
    if fresh:
        # YANGI (yoki boshqa ko'prikdan o'tgan) terminal — ochiq a'zolar unga ham yozilsin
        await bsync.mark(session, customer_id=None, reason="terminal")
        await session.commit()
    return {"ok": True, "known": created, "unknown": unknown}


@router.post("/status")
async def status(request: Request, ctx: auth.BridgeCtx = Depends(auth.get_bridge),
                 session: AsyncSession = Depends(get_async_session),
                 control: AsyncSession = Depends(get_control_session)):
    """Holat (B35, K34): versiya, terminallar, **yetkazilmagan hodisalar soni**, yiqilishlar, oxirgi xato."""
    data = await _body(request)
    now = datetime.now()
    terminals = await _bridge_terminals(session, ctx.bridge_id, active_only=False)
    for item in (data.get("terminals") if isinstance(data.get("terminals"), list) else [])[:50]:
        if not isinstance(item, dict):
            continue
        terminal = terminals.get(str(item.get("serial") or ""))
        if terminal is None:
            continue
        terminal.online = bool(item.get("online"))
        terminal.last_seen_at = now
        terminal.last_error = (str(item.get("error") or "")[:500]) or None
    row = ctx.row
    apply_status(row, data)
    await bs.touch(control, row, ip=await auth.client_ip(request), now=now)
    await session.commit()
    await control.commit()
    return {"ok": True}


def apply_status(row, data: dict) -> None:
    """Ko'prik holati (HTTP va WebSocket uchun bitta joy)."""
    try:
        row.undeclared_events = max(0, int(data.get("undeclared_events") or 0))
        row.crash_streak = max(0, int(data.get("crash_streak") or 0))
    except (TypeError, ValueError):
        pass
    row.last_error = (str(data.get("last_error") or "")[:500]) or None
    if data.get("version"):
        row.app_version = str(data["version"])[:40]


# --------------------------------------------------------------------------- rasm


@router.get("/photos/{customer_id}")
async def photo(customer_id: int, ctx: auth.BridgeCtx = Depends(auth.get_bridge),
                session: AsyncSession = Depends(get_async_session)):
    """Terminal uchun JPEG (B31, M8). Faqat SHU ko'prik terminalida turishi kerak bo'lgan odamniki.

    Ko'prik bu yerga terminal raqamidagi sonni yuboradi (`mx<son>`): xodim oralig'idagi son — xodim rasmi
    (`people.STAFF_BASE`, 2026-12-04), qolgani — a'zo."""
    await auth.require_face_enabled(session)
    who = people.classify_number(customer_id)
    if who is None:
        raise HTTPException(status_code=404, detail={"code": "PHOTO_REQUIRED", "message": "Rasm yo'q"})
    if who[0] == people.STAFF:
        return await _staff_photo(session, who[1], ctx.bridge_id)
    wanted = (await session.execute(
        select(FitnessTerminalPerson.id).join(FitnessTerminal, FitnessTerminal.id == FitnessTerminalPerson.terminal_id)
        .where(FitnessTerminalPerson.customer_id == customer_id,
               FitnessTerminalPerson.state == "OPEN",
               FitnessTerminal.bridge_id == ctx.bridge_id).limit(1))).first()
    if wanted is None:
        raise HTTPException(status_code=404, detail={"code": "PHOTO_REQUIRED", "message": "Rasm yo'q"})
    member = (await session.execute(
        select(FitnessMember).where(FitnessMember.customer_id == customer_id))).scalar_one_or_none()
    if member is None or not member.photo_key or not member.face_consent_at:
        raise HTTPException(status_code=404, detail={"code": "PHOTO_REQUIRED", "message": "Rasm yo'q"})
    data = photos.load(None, member.photo_key)
    if not data:
        # kalit bor-u fayl o'qilmadi — ombor vaqtincha javob bermadi: ko'prik keyinroq qayta urinadi
        # (404 bo'lsa odam rasmsiz «bajarildi» bo'lib qolardi)
        raise HTTPException(status_code=503, detail={"code": "PHOTO_UNAVAILABLE",
                                                     "message": "Rasmni hozir o'qib bo'lmadi"})
    return Response(content=data, media_type="image/jpeg",
                    headers={"Cache-Control": "private, no-store"})


async def _staff_photo(session: AsyncSession, user_id: int, bridge_id: int) -> Response:
    """Xodim rasmi — faqat shu ko'prik terminalida OCHIQ turishi kerak bo'lgan xodimniki."""
    from apps.fitness.models import FitnessStaffFace

    wanted = (await session.execute(
        select(FitnessTerminalPerson.id).join(FitnessTerminal, FitnessTerminal.id == FitnessTerminalPerson.terminal_id)
        .where(FitnessTerminalPerson.user_id == user_id, FitnessTerminalPerson.state == "OPEN",
               FitnessTerminal.bridge_id == bridge_id).limit(1))).first()
    card = (await session.execute(
        select(FitnessStaffFace).where(FitnessStaffFace.user_id == user_id))).scalar_one_or_none() \
        if wanted is not None else None
    if card is None or not card.photo_key or not card.face_consent_at or not card.on_terminal:
        raise HTTPException(status_code=404, detail={"code": "PHOTO_REQUIRED", "message": "Rasm yo'q"})
    data = photos.load(None, card.photo_key)
    if not data:
        raise HTTPException(status_code=503, detail={"code": "PHOTO_UNAVAILABLE",
                                                     "message": "Rasmni hozir o'qib bo'lmadi"})
    return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


@router.post("/captures/{request_id}")
async def upload_capture(request_id: str, request: Request, ctx: auth.BridgeCtx = Depends(auth.get_bridge),
                         session: AsyncSession = Depends(get_async_session),
                         control: AsyncSession = Depends(get_control_session)):
    """Terminalda olingan rasm (B34) — a'zo rasmi bo'lib saqlanadi. Faqat saytdan berilgan `CAPTURE`
    buyrug'iga va faqat roziligi belgilangan a'zoga (B10)."""
    cmd = (await control.execute(
        select(FitnessCommand).where(FitnessCommand.request_id == request_id,
                                     FitnessCommand.bridge_id == ctx.bridge_id))).scalar_one_or_none()
    if cmd is None or cmd.kind != "CAPTURE" or cmd.status not in bs.OPEN_STATES:
        return _err("TERMINAL_NOT_FOUND", "Bunday so'rov yo'q", status=404)
    form = await request.form()
    upload = form.get("file")
    raw = await upload.read() if hasattr(upload, "read") else b""
    if not raw:
        return _err("PHOTO_REJECTED", "Rasm kelmadi")
    payload = bs._payload(cmd)                               # noqa: SLF001
    if payload.get("tenant_id") is not None and int(payload["tenant_id"]) != ctx.tenant_id:
        return _err("TERMINAL_NOT_FOUND", "Bunday so'rov yo'q", status=404)
    try:
        customer_id = int(payload.get("customer_id") or 0)
        staff_user_id = int(payload.get("user_id") or 0)
    except (TypeError, ValueError):
        customer_id = staff_user_id = 0
    if not customer_id and not staff_user_id:
        return _err("PHOTO_REJECTED", "Mijoz ko'rsatilmagan")
    try:
        if staff_user_id:
            _key, version = await save_staff_photo(session, staff_user_id, raw,
                                                   tenant_id=ctx.tenant_id)
        else:
            _key, version = await save_member_photo(session, customer_id, raw)
    except photos.PhotoError as e:
        bs._fail(cmd, e.message, datetime.now())             # noqa: SLF001
        await control.commit()
        return _err(e.code, e.message)
    cmd.status, cmd.done_at = bs.CMD_DONE, datetime.now()
    cmd.result = json.dumps({"ok": True, "photo_version": version})
    await session.commit()
    await control.commit()
    return {"ok": True, "photo_version": version}


async def save_member_photo(session: AsyncSession, customer_id: int, raw: bytes) -> tuple[str, str]:
    """Rasmni saqlaydi va a'zo kartasiga yozadi (commit chaqiruvchida). Rozilik bo'lmasa — rad."""
    member = (await session.execute(
        select(FitnessMember).where(FitnessMember.customer_id == customer_id))).scalar_one_or_none()
    if member is None:
        raise photos.PhotoError("A'zo topilmadi", "PHOTO_REJECTED")
    if not member.face_consent_at:
        raise photos.PhotoError("A'zoning yuz rasmidan foydalanishga roziligi belgilanmagan",
                                "FACE_CONSENT_REQUIRED")
    key, version = photos.save(None, tenant_id=tenancy.current_tenant_id() or 0,
                               customer_id=customer_id, raw=raw)
    old = member.photo_key
    member.photo_key, member.photo_updated_at = key, datetime.now()
    if old and old != key:
        photos.delete(None, old)
    await session.flush()
    return key, version


async def save_staff_photo(session: AsyncSession, user_id: int, raw: bytes, *,
                           tenant_id: Optional[int] = None) -> tuple[str, str]:
    """Xodim rasmini saqlaydi (commit chaqiruvchida). Rozilik bo'lmasa — rad (a'zo qoidasi bilan bir xil)."""
    from apps.fitness.models import FitnessStaffFace

    card = (await session.execute(
        select(FitnessStaffFace).where(FitnessStaffFace.user_id == user_id))).scalar_one_or_none()
    if card is None or not card.face_consent_at:
        raise photos.PhotoError("Xodimning yuz rasmidan foydalanishga roziligi belgilanmagan",
                                "FACE_CONSENT_REQUIRED")
    key, version = photos.save_staff(None, tenant_id=tenant_id or tenancy.current_tenant_id() or 0,
                                     user_id=user_id, raw=raw)
    old = card.photo_key
    card.photo_key, card.photo_updated_at = key, datetime.now()
    if old and old != key:
        photos.delete(None, old)
    await session.flush()
    return key, version


# --------------------------------------------------------------------------- heartbeat


@router.post("/heartbeat")
async def heartbeat(request: Request, ctx: auth.BridgeCtx = Depends(auth.get_bridge),
                    control: AsyncSession = Depends(get_control_session)):
    """Zaxira holat (B35): WebSocket `status` yubormasa."""
    row = ctx.row
    await bs.touch(control, row, ip=await auth.client_ip(request))
    await control.commit()
    return {"ok": True}
