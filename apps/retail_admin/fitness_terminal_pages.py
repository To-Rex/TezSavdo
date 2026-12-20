"""Yuz terminali admin sahifalari — `docs/FITNESS_FACE_TERMINAL.md`, B37/B38/B67.

Ikki sahifa:

  * `/retail-admin/fitness/terminals` — kompaniya ko'prigi va terminallari: sozlash, sinash,
    qayta sinxronlash, qayta ishga tushirish, jurnal, uzish (B37, B62);
  * `/retail-admin/fitness/terminals/pending` — **faqat SUPERADMIN**: bog'lanmagan ko'priklar va
    kutilayotgan seriya raqamlarini kiritish (B60, B67).

Darvoza: `fitness_app` (faqat FITNES kompaniyasi) — magazin va oshxonada 404.
Yozish faqat ADMIN / SUPERADMIN; ko'rish — fitnes bo'limini ko'radigan har rol.
"""
from __future__ import annotations

import json
import logging
import secrets
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from apps.fitness import bridge_secrets
from apps.fitness import bridge_service as bs
from apps.fitness import bridge_sync as bsync
from apps.fitness import event_photos
from apps.fitness import passage
from apps.fitness import roster as fr
from apps.fitness import settings as fs
from apps.fitness import photos
from apps.fitness import service as fsvc
from apps.fitness.control_models import (ACTIVE, PENDING, REVOKED, FitnessBridge, FitnessCommand,
                                         FitnessTerminalSerial)
from apps.fitness.models import (FitnessMember, FitnessTerminal, FitnessTerminalEvent,
                                 FitnessTerminalPerson)
from apps.retail_admin.di import get_admin_user, is_superadmin, role_value
from apps.retail_admin.fitness_pages import _customer_names, _now, fitness_app
from apps.retail_admin.routes import _render
from apps.user.models import User
from config import tenancy
from config.database import get_async_session, get_control_session

log = logging.getLogger(__name__)

router = APIRouter(prefix="/retail-admin/fitness/terminals", tags=["retail-admin"])

PAGE = "/retail-admin/fitness/terminals"
MANAGE_ROLES = ("SUPERADMIN", "ADMIN")


def may_manage(user: User) -> bool:
    return role_value(user) in MANAGE_ROLES


def _forbidden() -> JSONResponse:
    return JSONResponse({"error": "Terminalni faqat administrator sozlaydi"}, status_code=403)


def _no_bridge() -> JSONResponse:
    return JSONResponse({"error": "Bu terminalning ko'prigi shu kompaniyaga bog'lanmagan yoki uzilgan"},
                        status_code=409)


def _json(request: Request) -> dict:
    return dict(getattr(request.state, "json_body", None) or {})


async def _body(request: Request) -> dict:
    try:
        data = await request.json()
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


async def _enabled(session: AsyncSession) -> bool:
    return await bsync.effective_enabled(session)


# --------------------------------------------------------------------------- sahifa


@router.get("", response_class=HTMLResponse)
@router.get("/", response_class=HTMLResponse)
async def terminals_page(request: Request, user: User = Depends(fitness_app),
                         session: AsyncSession = Depends(get_async_session),
                         control: AsyncSession = Depends(get_control_session)):
    """«Terminallar» — ko'priklar, terminallar, holat va boshqaruv (B37)."""
    tid = tenancy.current_tenant_id()
    enabled = await _enabled(session)
    bridges = await bs.linked(control, tid) if tid else []
    terminals = (await session.execute(
        select(FitnessTerminal).order_by(FitnessTerminal.id))).scalars().all()
    by_bridge: dict[int, list[FitnessTerminal]] = {}
    for terminal in terminals:
        by_bridge.setdefault(int(terminal.bridge_id), []).append(terminal)
    pending_jobs = int((await session.execute(
        select(func.count()).select_from(FitnessTerminalPerson).where(
            FitnessTerminalPerson.applied_rev < FitnessTerminalPerson.rev))).scalar() or 0)
    errors = (await session.execute(
        select(func.count()).select_from(FitnessTerminalPerson).where(
            FitnessTerminalPerson.sync_state == "ERROR"))).scalar() or 0
    serials = await bs.serials_for(control, tid) if tid else []
    people = int((await session.execute(
        select(func.count()).select_from(FitnessTerminalPerson))).scalar() or 0)
    no_photo = int((await session.execute(
        select(func.count()).select_from(FitnessMember).where(FitnessMember.photo_key.is_(None)))).scalar() or 0)
    values = fs.normalize(await bsync._setting_values(session))      # noqa: SLF001 — faqat o'qish
    from apps.fitness import bridge_move as bm

    names = {t.id: t.name for t in tenancy.cached_tenants().values()}
    branch_names = {b["id"]: b["name"] for b in await _branches_of(tid)} if tid else {}
    out_bridges = []
    for b in bridges:
        item = bs.out(b)
        item["branch_name"] = branch_names.get(b.branch_id, "") if b.branch_id else ""
        if bm.moving(b):
            item["move_left"] = await bm.remaining(session, b.id)
            item["move_company"] = names.get(b.move_tenant_id, f"#{b.move_tenant_id}")
        out_bridges.append(item)
    return _render(request, "fitness/terminals.html", user, page=PAGE,
                   enabled=enabled, bridges=out_bridges, branch_names=branch_names,
                   terminals=terminals, by_bridge=by_bridge, serials=serials,
                   gap_minutes=values["passage_gap_minutes"], auto_checkout_hours=values["auto_checkout_hours"],
                   pending_jobs=pending_jobs, errors=int(errors), people=people, no_photo=no_photo,
                   can_manage=may_manage(user), superadmin=is_superadmin(user),
                   now=_now(), pending_count=0)


# --------------------------------------------------------------------------- sozlamalar


@router.post("/settings")
async def toggle_face(request: Request, user: User = Depends(fitness_app),
                      session: AsyncSession = Depends(get_async_session)):
    """Yuz terminalini yoqish / o'chirish (B2). Faqat ADMIN / SUPERADMIN."""
    if not may_manage(user):
        return _forbidden()
    data = await _body(request)
    want = bool(data.get("enabled"))
    setting = await fsvc.get_setting(session)
    values = dict(setting.values or {})
    values["face_enabled"] = want
    setting.values = values
    # o'chirilganda hamma odam terminaldan olib tashlanadi (B2) — belgi bilan, fonda
    await bsync.mark(session, customer_id=None, reason="face_toggle")
    await session.commit()
    return JSONResponse({"ok": True, "enabled": want})


# --------------------------------------------------------------------------- terminal


@router.post("/{serial}/configure")
async def configure_terminal(serial: str, request: Request, user: User = Depends(fitness_app),
                             session: AsyncSession = Depends(get_async_session),
                             control: AsyncSession = Depends(get_control_session)):
    """Terminalni sozlash: manzil, login, parol (B62 `CONFIGURE_TERMINAL`, B63).

    Parol **bazaga yozilmaydi** va jurnalga tushmaydi — faqat ko'prikka uzatiladi.
    """
    if not may_manage(user):
        return _forbidden()
    data = await _body(request)
    terminal = (await session.execute(
        select(FitnessTerminal).where(FitnessTerminal.serial == serial))).scalar_one_or_none()
    if terminal is None:
        return JSONResponse({"error": "Terminal topilmadi"}, status_code=404)
    host = str(data.get("host") or "").strip()[:80] or (terminal.host or "")
    if not host:
        return JSONResponse({"error": "Terminal manzilini kiriting (masalan 192.168.1.64)"}, status_code=400)
    try:
        port = int(data.get("port") or 80)
    except (TypeError, ValueError):
        port = 80
    payload = {"serial": serial, "host": host, "port": port if 0 < port < 65536 else 80,
               "username": str(data.get("username") or "").strip()[:80] or "admin",
               # IN | OUT | BOTH — «Kirish va chiqish»: bitta terminal ikkala tomonga (`fitness/passage.py`)
               "direction": passage.normalize_direction(data.get("direction") or terminal.direction)}
    password = str(data.get("password") or "")
    if password.strip():
        # parol bazaga ham, buyruq yozuviga ham tushmaydi — faqat xotirada, bir marta (Q6, B63)
        payload["has_password"] = True
    if data.get("name"):
        terminal.name = str(data["name"])[:120]
    direction_changed = False
    if data.get("direction") and terminal.direction != payload["direction"]:
        terminal.direction = payload["direction"]
        direction_changed = True
    terminal.host = payload["host"] or terminal.host
    if data.get("is_active") is not None:
        terminal.is_active = bool(data["is_active"])
        if not terminal.is_active:
            await session.execute(update(FitnessTerminalPerson).where(
                FitnessTerminalPerson.terminal_id == terminal.id).values(next_check_at=None))
    cmd = await _command(control, terminal.bridge_id, "CONFIGURE_TERMINAL", payload, user)
    if cmd is None:
        return _no_bridge()
    if payload.get("has_password"):
        bridge_secrets.put(cmd.request_id, password)
    if direction_changed:
        # «Kirish va chiqish» yoqildi / o'chirildi — zalda turganlarning shu terminaldagi holati
        # o'zgaradi (`access.exit_open`), shuning uchun hamma qayta hisoblanadi (fonda)
        await bsync.mark(session, customer_id=None, reason="terminal")
    await session.commit()
    await control.commit()
    return JSONResponse({"ok": True, "request_id": cmd.request_id,
                         "message": "Sozlama ko'prikka yuborildi — natija bir zumda ko'rinadi"})


@router.post("/{serial}/test")
async def test_terminal(serial: str, user: User = Depends(fitness_app),
                        session: AsyncSession = Depends(get_async_session),
                        control: AsyncSession = Depends(get_control_session)):
    """«Sinash» — ko'prik terminalga ulanib, model va odam sonini qaytaradi (B62)."""
    if not may_manage(user):
        return _forbidden()
    terminal = (await session.execute(
        select(FitnessTerminal).where(FitnessTerminal.serial == serial))).scalar_one_or_none()
    if terminal is None:
        return JSONResponse({"error": "Terminal topilmadi"}, status_code=404)
    cmd = await _command(control, terminal.bridge_id, "TEST_TERMINAL", {"serial": serial}, user)
    if cmd is None:
        return _no_bridge()
    await control.commit()
    return JSONResponse({"ok": True, "request_id": cmd.request_id})


@router.post("/{serial}/resync")
async def resync_terminal(serial: str, user: User = Depends(fitness_app),
                          session: AsyncSession = Depends(get_async_session),
                          control: AsyncSession = Depends(get_control_session)):
    """«To'liq qayta sinxronlash» (B62) — belgi `fitness_terminals` da turadi (B28)."""
    if not may_manage(user):
        return _forbidden()
    terminal = (await session.execute(
        select(FitnessTerminal).where(FitnessTerminal.serial == serial))).scalar_one_or_none()
    if terminal is None:
        return JSONResponse({"error": "Terminal topilmadi"}, status_code=404)
    terminal.resync_requested_at = datetime.now()
    # hamma yozuv qaytadan yuboriladi: `rev` oshadi (ko'prik eski `rev` ni «bajarilgan» deb tashlamasin)
    await session.execute(
        update(FitnessTerminalPerson).where(FitnessTerminalPerson.terminal_id == terminal.id)
        .values(rev=FitnessTerminalPerson.rev + 1, sync_state="PENDING", tries=0))
    cmd = await _command(control, terminal.bridge_id, "RESYNC", {"serial": serial}, user)
    if cmd is None:
        await session.rollback()
        return _no_bridge()
    await session.commit()
    await control.commit()
    return JSONResponse({"ok": True, "request_id": cmd.request_id})


@router.post("/{serial}/capture")
async def capture_for_member(serial: str, request: Request, user: User = Depends(fitness_app),
                             session: AsyncSession = Depends(get_async_session),
                             control: AsyncSession = Depends(get_control_session)):
    """«Terminalda suratga olish» — a'zo rasmi uchun (B34, B11)."""
    if not may_manage(user):
        return _forbidden()
    data = await _body(request)
    try:
        customer_id = int(data.get("customer_id") or 0)
    except (TypeError, ValueError):
        customer_id = 0
    terminal = (await session.execute(
        select(FitnessTerminal).where(FitnessTerminal.serial == serial))).scalar_one_or_none()
    if terminal is None or not customer_id:
        return JSONResponse({"error": "Terminal yoki mijoz ko'rsatilmagan"}, status_code=400)
    member = (await session.execute(
        select(FitnessMember).where(FitnessMember.customer_id == customer_id))).scalar_one_or_none()
    if member is None or not member.face_consent_at:
        return JSONResponse({"error": "Avval a'zoning yuz rasmidan foydalanishga roziligini belgilang",
                             "code": "FACE_CONSENT_REQUIRED"}, status_code=400)
    cmd = await _command(control, terminal.bridge_id, "CAPTURE",
                         {"serial": serial, "customer_id": customer_id}, user)
    if cmd is None:
        return _no_bridge()
    await control.commit()
    return JSONResponse({"ok": True, "request_id": cmd.request_id})


@router.post("/{serial}/logs")
async def terminal_logs(serial: str, user: User = Depends(fitness_app),
                        session: AsyncSession = Depends(get_async_session),
                        control: AsyncSession = Depends(get_control_session)):
    """Oxirgi jurnal qatorlari (B62 `SEND_LOGS`) — zalga bormasdan xatoni ko'rish."""
    if not may_manage(user):
        return _forbidden()
    terminal = (await session.execute(
        select(FitnessTerminal).where(FitnessTerminal.serial == serial))).scalar_one_or_none()
    if terminal is None:
        return JSONResponse({"error": "Terminal topilmadi"}, status_code=404)
    cmd = await _command(control, terminal.bridge_id, "SEND_LOGS", {"serial": serial}, user)
    if cmd is None:
        return _no_bridge()
    await control.commit()
    return JSONResponse({"ok": True, "request_id": cmd.request_id})


# --------------------------------------------------------------------------- ko'prik


@router.post("/bridges/{bridge_id}/restart")
async def restart_bridge(bridge_id: int, user: User = Depends(fitness_app),
                         control: AsyncSession = Depends(get_control_session)):
    """Ko'prikni qayta ishga tushirish (B62). Faqat ko'prik tirik bo'lsa ishlaydi — yiqilganini
    Windows xizmati o'zi turg'izadi (K2)."""
    if not may_manage(user):
        return _forbidden()
    tid = tenancy.current_tenant_id()
    row = await bs.by_id(control, bridge_id)
    if row is None or row.tenant_id != tid:
        return JSONResponse({"error": "Ko'prik topilmadi"}, status_code=404)
    if await _command(control, bridge_id, "RESTART", {}, user) is None:
        return _no_bridge()
    await control.commit()
    return JSONResponse({"ok": True})


@router.post("/bridges/{bridge_id}/unlink")
async def unlink_bridge(bridge_id: int, user: User = Depends(fitness_app),
                        control: AsyncSession = Depends(get_control_session)):
    """Uzish (B65) — kalit bekor, ko'prik qayta ro'yxatga yoziladi."""
    if not may_manage(user):
        return _forbidden()
    tid = tenancy.current_tenant_id()
    row = await bs.by_id(control, bridge_id)
    if row is None or row.tenant_id != tid:
        return JSONResponse({"error": "Ko'prik topilmadi"}, status_code=404)
    await bs.unlink(control, row, reason="BY_USER")
    await control.commit()
    return JSONResponse({"ok": True})


async def _branches_of(tenant_id: int) -> list[dict]:
    from apps.branch.models import Branch

    async with tenancy.tenant_session(int(tenant_id)) as s:
        rows = (await s.execute(select(Branch).where(Branch.deleted_at.is_(None)).order_by(Branch.name))).scalars().all()
    return [{"id": b.id, "name": b.name} for b in rows]


@router.get("/move-targets")
async def move_targets(user: User = Depends(fitness_app)):
    """Ko'prikni qayerga o'tkazish mumkin: SUPERADMIN — hamma FITNES kompaniya va filiallari, administrator — faqat
    o'z kompaniyasining filiallari (`apps/fitness/bridge_move.py`)."""
    if not may_manage(user):
        return _forbidden()
    tid = tenancy.current_tenant_id()
    tenants = [t for t in await tenancy.list_tenants()
               if (t.business_type or "RETAIL").upper() == "FITNESS" and t.status == "active"
               and (is_superadmin(user) or t.id == tid)]
    out = []
    for t in tenants:
        try:
            branches = await _branches_of(t.id)
        except Exception:  # noqa: BLE001 — bazasi ochilmagan kompaniya ro'yxatni buzmasin
            branches = []
        out.append({"id": t.id, "name": t.name, "current": t.id == tid, "branches": branches})
    out.sort(key=lambda x: (not x["current"], x["name"].lower()))
    return JSONResponse({"ok": True, "tenants": out, "superadmin": is_superadmin(user)})


@router.post("/bridges/{bridge_id}/move")
async def move_bridge(bridge_id: int, request: Request, user: User = Depends(fitness_app),
                      session: AsyncSession = Depends(get_async_session),
                      control: AsyncSession = Depends(get_control_session)):
    """Ko'prikni (terminallari bilan) boshqa filial yoki kompaniyaga o'tkazish — `apps/fitness/bridge_move.py`.

    Filial (o'sha kompaniya) — administrator ham, darhol. Boshqa kompaniya — faqat SUPERADMIN: avval shu kompaniya
    odamlari qurilmadan o'chiriladi, keyin o'zi o'tadi; `force` — kutmasdan (qurilma aloqada bo'lmasa)."""
    from apps.fitness import bridge_move as bm

    if not may_manage(user):
        return _forbidden()
    tid = tenancy.current_tenant_id()
    row = await bs.by_id(control, bridge_id)
    if row is None or row.tenant_id != tid:
        return JSONResponse({"error": "Ko'prik topilmadi"}, status_code=404)
    data = await _body(request)
    try:
        target = int(data.get("tenant_id") or tid)
        branch_id = int(data["branch_id"]) if data.get("branch_id") not in (None, "", 0, "0") else None
    except (TypeError, ValueError):
        return JSONResponse({"error": "Kompaniya yoki filial noto'g'ri"}, status_code=400)
    if branch_id is not None and branch_id not in {b["id"] for b in await _branches_of(target)}:
        return JSONResponse({"error": "Bu filial tanlangan kompaniyada yo'q"}, status_code=400)
    try:
        if target == tid:
            if bm.moving(row):
                return JSONResponse({"error": "Ko'prik boshqa kompaniyaga o'tkazilmoqda — avval uni bekor qiling"},
                                    status_code=409)
            await bm.change_branch(control, session, row, branch_id=branch_id)
            await session.commit()
            await control.commit()
            return JSONResponse({"ok": True, "done": True, "message": "Ko'prik yangi filialga o'tkazildi"})
        if not is_superadmin(user):
            return JSONResponse({"error": "Boshqa kompaniyaga faqat SUPERADMIN o'tkazadi"}, status_code=403)
        tenant = await tenancy.get_tenant(target)
        if tenant is None or (tenant.business_type or "RETAIL").upper() != "FITNESS":
            return JSONResponse({"error": "Kompaniya topilmadi yoki fitnes emas"}, status_code=400)
        left = await bm.start(control, session, row, tenant_id=target, branch_id=branch_id, by=user.username)
        done = False
        if left == 0 or data.get("force"):
            await bm.finish(control, session, row, company_name=tenant.name)
            done = True
        await session.commit()
        await control.commit()
    except bm.MoveError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    log.info("ko'prik o'tkazish: id=%s %s → %s (kim: %s, majburan: %s)", bridge_id, tid, target, user.username,
             bool(data.get("force")))
    if done:
        msg = f"Ko'prik «{tenant.name}» ga o'tkazildi — terminallar u yerda bir necha soniyada ko'rinadi"
    else:
        msg = f"Qurilmadan {left} ta odam o'chirilmoqda — tugagach ko'prik «{tenant.name}» ga o'zi o'tadi"
    return JSONResponse({"ok": True, "done": done, "left": left, "message": msg})


@router.post("/bridges/{bridge_id}/move/cancel")
async def cancel_move(bridge_id: int, user: User = Depends(fitness_app),
                      session: AsyncSession = Depends(get_async_session),
                      control: AsyncSession = Depends(get_control_session)):
    from apps.fitness import bridge_move as bm

    if not is_superadmin(user):
        return JSONResponse({"error": "Faqat SUPERADMIN"}, status_code=403)
    row = await bs.by_id(control, bridge_id)
    if row is None or row.tenant_id != tenancy.current_tenant_id():
        return JSONResponse({"error": "Ko'prik topilmadi"}, status_code=404)
    await bm.cancel(control, session, row)
    await session.commit()
    await control.commit()
    return JSONResponse({"ok": True, "message": "O'tkazish bekor qilindi — terminal avvalgidek ishlaydi"})


@router.get("/bridges/{bridge_id}/state")
async def bridge_state(bridge_id: int, user: User = Depends(fitness_app),
                       control: AsyncSession = Depends(get_control_session)):
    """Holat — sahifani yangilamasdan ko'rsatish uchun (B38)."""
    tid = tenancy.current_tenant_id()
    row = await bs.by_id(control, bridge_id)
    if row is None or row.tenant_id != tid:
        return JSONResponse({"error": "Ko'prik topilmadi"}, status_code=404)
    return JSONResponse({"ok": True, "bridge": bs.out(row)})


@router.get("/commands/{request_id}")
async def command_result(request_id: str, user: User = Depends(fitness_app),
                         control: AsyncSession = Depends(get_control_session)):
    """Buyruq natijasi (B62) — «Sinash» tugmasi shu yerdan javob oladi."""
    tid = tenancy.current_tenant_id()
    cmd = (await control.execute(
        select(FitnessCommand).where(FitnessCommand.request_id == request_id))).scalar_one_or_none()
    if cmd is None:
        return JSONResponse({"error": "So'rov topilmadi"}, status_code=404)
    row = await bs.by_id(control, cmd.bridge_id)
    if row is None or row.tenant_id != tid:
        return JSONResponse({"error": "So'rov topilmadi"}, status_code=404)
    if await bs.expire_commands(control, bridge_id=cmd.bridge_id):
        await control.commit()
    payload = {}
    try:
        payload = json.loads(cmd.payload or "{}")
    except ValueError:
        payload = {}
    payload.pop("password", None)                     # parol hech qachon qaytmaydi (B63)
    payload.pop("has_password", None)
    result = {}
    try:
        result = json.loads(cmd.result or "{}")
    except ValueError:
        result = {}
    # katta / maxfiy qismlar bu yerdan ketmaydi: ro'yxat — `people/compare` da solishtirilgan holda,
    # yuz rasmi — `commands/{id}/face` da (bir marta, faqat terminalni boshqaradiganlarga)
    if isinstance(result.get("people"), list) and cmd.kind == "TERMINAL_ROSTER":
        result["count"] = len(result.pop("people"))
    if "face" in result:
        result.pop("face", None)
        result["has_face"] = True
    return JSONResponse({"ok": True, "status": cmd.status, "kind": cmd.kind,
                         "error": cmd.error or "", "result": result, "payload": payload})


async def _own_command(control: AsyncSession, request_id: str, kind: str) -> FitnessCommand | None:
    """Shu kompaniyaning shu turdagi buyrug'i (boshqa kompaniya buyrug'i — yo'q deb javob)."""
    cmd = (await control.execute(
        select(FitnessCommand).where(FitnessCommand.request_id == request_id))).scalar_one_or_none()
    if cmd is None or cmd.kind != kind:
        return None
    row = await bs.by_id(control, cmd.bridge_id)
    if row is None or row.tenant_id != tenancy.current_tenant_id():
        return None
    return cmd


@router.get("/commands/{request_id}/face")
async def command_face(request_id: str, user: User = Depends(fitness_app),
                       control: AsyncSession = Depends(get_control_session)):
    """`TERMINAL_FACE` natijasi — terminaldagi yuz rasmi (qo'lda qo'shilgan odam ham bo'lishi mumkin).

    Rasm saytda SAQLANMAYDI: bir marta ko'rsatiladi va buyruq natijasidan darhol o'chiriladi (qayta ko'rish —
    yana so'rash). Faqat terminalni boshqaradiganlar (`may_manage`).
    """
    import base64

    from fastapi.responses import Response

    if not may_manage(user):
        raise HTTPException(status_code=403, detail="Faqat administrator")
    cmd = await _own_command(control, request_id, "TERMINAL_FACE")
    if cmd is None or cmd.status != bs.CMD_DONE:
        raise HTTPException(status_code=404, detail="Rasm yo'q")
    try:
        result = json.loads(cmd.result or "{}")
    except ValueError:
        result = {}
    try:
        data = base64.b64decode(str(result.pop("face", "") or ""), validate=True)
    except ValueError:
        data = b""
    if not data:
        raise HTTPException(status_code=404, detail="Rasm allaqachon ko'rsatilgan — qayta so'rang")
    result["face_shown"] = True
    cmd.result = json.dumps(result, ensure_ascii=False)
    await control.commit()
    return Response(content=data, media_type="image/jpeg",
                    headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


# --------------------------------------------------------------------------- a'zo holati


@router.get("/members/{customer_id}")
async def member_state(customer_id: int, user: User = Depends(fitness_app),
                       session: AsyncSession = Depends(get_async_session)):
    """A'zo kartochkasidagi holat nishonlari (B38): har terminal bo'yicha «Terminalda ✓ 12:03»."""
    rows = (await session.execute(
        select(FitnessTerminalPerson).where(FitnessTerminalPerson.customer_id == customer_id)
    )).scalars().all()
    terminals = {int(t.id): t for t in (await session.execute(select(FitnessTerminal))).scalars().all()}
    out = []
    for row in rows:
        terminal = terminals.get(int(row.terminal_id))
        out.append({"serial": terminal.serial if terminal else "",
                    "name": (terminal.name if terminal else None) or "",
                    "state": row.state, "reason": row.reason or "",
                    "sync": row.sync_state, "error": row.error_text or "",
                    "applied": row.applied_at.isoformat(timespec="seconds") if row.applied_at else ""})
    member = (await session.execute(
        select(FitnessMember).where(FitnessMember.customer_id == customer_id))).scalar_one_or_none()
    has_photo, consent = bool(member and member.photo_key), bool(member and member.face_consent_at)
    # nega terminalda yo'q / yopiq — HOZIRGI hisob (faqat o'qish: sessiya commit qilinmaydi)
    why = await _diagnose(session, customer_id)
    return JSONResponse({"ok": True, "terminals": out, "has_photo": has_photo, "consent": consent, "why": why,
                         "can_sync": role_value(user) in SYNC_ROLES})


#: a'zoni qo'lda qayta hisoblab terminalga yuborish — rasm bilan ishlaydiganlar (`fitness_face_pages`)
SYNC_ROLES = ("SUPERADMIN", "ADMIN", "MANAGER")


async def _diagnose(session: AsyncSession, customer_id: int, *, rules=None, enabled: Optional[bool] = None,
                    customer=None, keep: Optional[int] = None, source: Optional[fsvc.FactsSource] = None) -> dict:
    """A'zo terminalga tushadimi va tushmasa — nega (egasining shikoyati 2026-12-03: «a'zolar terminalga
    yuklanmayapti», sayt sababini hech qayerda aytmasdi). Kerakli holatni HOZIR hisoblaydi; chaqiruvchi
    natijani COMMIT QILMAYDI (abonement holatining yangilanishi ham saqlanmaydi).

    Ko'p a'zo uchun (`_not_on_terminal`) chaqiruvchi `customer`, `keep` va oldindan yuklangan `source` beradi —
    hisob aynan o'sha (`bsync.compute_state`), faqat so'rovlar bir martada."""
    from apps.customer.models import Customer

    if customer is None:
        customer = (await session.execute(select(Customer).where(Customer.id == customer_id))).scalar_one_or_none()
    if customer is None:
        return {"state": fr.ABSENT, "reason": "deleted", "title": fr.reason_label("deleted"),
                "hint": fr.reason_hint("deleted"), "will_send": False}
    try:
        state, _version = await bsync.compute_state(
            session, customer, now=datetime.now(), rules=rules or await fsvc.rules_for(session),
            enabled=await bsync.effective_enabled(session) if enabled is None else enabled,
            keep=keep, source=source)
    except Exception as e:  # noqa: BLE001 — sabab ko'rinsin (aks holda «yuklanmayapti» sirli qolardi)
        log.exception("terminal holati hisoblanmadi (mijoz %s)", customer_id)
        return {"state": "", "reason": "error", "title": "Hisoblashda xato", "hint": str(e)[:200],
                "will_send": False}
    reason = state.reason if state.state != fr.OPEN else "ok"
    return {"state": state.state, "reason": reason or "", "title": fr.reason_label(reason),
            "hint": "" if state.state == fr.OPEN else fr.reason_hint(reason),
            "will_send": state.state == fr.OPEN,
            "valid_to": state.valid_to.isoformat(timespec="seconds") if state.valid_to else ""}


@router.post("/members/{customer_id}/sync")
async def member_sync(customer_id: int, user: User = Depends(fitness_app),
                      session: AsyncSession = Depends(get_async_session)):
    """«Qayta tekshirish va yuborish»: a'zo hozir hisoblanadi va (kerak bo'lsa) terminalga yuboriladi.

    Fon ishchisi biror sababdan o'tkazib yuborgan bo'lsa ham shu yerda yoziladi; ko'prik yangi `rev` ni
    bir soniyada oladi. O'zgarish bo'lmasa hech narsa yuborilmaydi (bir xil `rev`).
    """
    if role_value(user) not in SYNC_ROLES:
        return _forbidden()
    if not await _enabled(session):
        return JSONResponse({"error": "Yuz terminali o'chirilgan — «Terminallar» sahifasida yoqing"}, status_code=400)
    changed = await bsync.refresh_member(session, customer_id)
    await session.commit()
    why = await _diagnose(session, customer_id)
    await session.rollback()
    rows = (await session.execute(
        select(FitnessTerminalPerson).where(FitnessTerminalPerson.customer_id == customer_id))).scalars().all()
    pending = sum(1 for r in rows if int(r.applied_rev or 0) < int(r.rev or 0))
    if why["will_send"]:
        message = ("Terminalga yuborilmoqda — bir necha soniyada tushadi" if pending
                   else "Terminalda allaqachon bor — o'zgarish yo'q")
    else:
        message = f"Terminalga yuborilmaydi: {why['title']}" + (f" — {why['hint']}" if why.get("hint") else "")
    return JSONResponse({"ok": True, "changed": changed, "pending": pending, "why": why, "message": message})


@router.get("/photo/{customer_id}")
async def member_photo(customer_id: int, user: User = Depends(fitness_app),
                       session: AsyncSession = Depends(get_async_session)):
    """A'zo yuz rasmi — faqat admin panelga (M8, B9). Ochiq manzil YO'Q."""
    from fastapi.responses import Response

    member = (await session.execute(
        select(FitnessMember).where(FitnessMember.customer_id == customer_id))).scalar_one_or_none()
    if member is None or not member.photo_key:
        raise HTTPException(status_code=404, detail="Rasm yo'q")
    data = photos.load(None, member.photo_key)
    if not data:
        raise HTTPException(status_code=404, detail="Rasm topilmadi")
    return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


@router.get("/events/{event_id}/photo")
async def event_photo(event_id: int, size: str = Query(default=""), user: User = Depends(fitness_app),
                      session: AsyncSession = Depends(get_async_session)):
    """Terminal hodisasi surati (`event_photos.py`) — faqat administrator va menejer. Ochiq manzil YO'Q.

    `?size=thumb` — ro'yxatdagi kichik nusxa (~5 KB).
    """
    from fastapi.responses import Response

    if role_value(user) not in event_photos.VIEW_ROLES:
        raise HTTPException(status_code=403, detail="Suratni faqat administrator va menejer ko'radi")
    key = (await session.execute(
        select(FitnessTerminalEvent.photo_key).where(FitnessTerminalEvent.id == event_id))).scalar_one_or_none()
    data = event_photos.load(None, key, thumb=size == "thumb")
    if not data:
        raise HTTPException(status_code=404, detail="Surat yo'q")
    return Response(content=data, media_type="image/jpeg",
                    headers={"Cache-Control": "private, max-age=600", "X-Content-Type-Options": "nosniff"})


# --------------------------------------------------------------------------- SUPERADMIN: bog'lash


@router.get("/pending", response_class=HTMLResponse)
async def pending_page(request: Request, user: User = Depends(get_admin_user),
                       control: AsyncSession = Depends(get_control_session)):
    """«Bog'lanmagan ko'priklar» — **faqat SUPERADMIN** (B67)."""
    if not is_superadmin(user):
        raise HTTPException(status_code=404, detail="Bu sahifa faqat SUPERADMIN uchun")
    rows = await bs.pending(control)
    all_serials = (await control.execute(
        select(FitnessTerminalSerial).order_by(FitnessTerminalSerial.id))).scalars().all()
    tenants = {t.id: t.name for t in await tenancy.list_tenants()}
    bridges = []
    for row in rows:
        item = bs.out(row)
        # qaysi ko'rilgan seriya saytga kiritilgan — kartada yashil ko'rsatiladi va «Bog'lash» shunga tayanadi
        seen = list(item.get("seen_terminals") or [])
        hits = [sn for sn in seen if any(bs.same_serial(s.serial, sn) for s in all_serials)]
        item["matched"] = hits
        bridges.append(item)
    return _render(request, "fitness/terminals_pending.html", user, page=PAGE,
                   bridges=bridges, serials=all_serials, tenants=tenants,
                   now=_now(), superadmin=True)


@router.post("/serials")
async def add_serial(request: Request, user: User = Depends(get_admin_user),
                     control: AsyncSession = Depends(get_control_session)):
    """Kutilayotgan seriya raqamini kiritish (B7a) — **faqat SUPERADMIN** (Q12)."""
    if not is_superadmin(user):
        return JSONResponse({"error": "Seriya raqamini faqat SUPERADMIN kiritadi"}, status_code=403)
    data = await _body(request)
    serial = bs.normalize_serial(data.get("serial"))
    if len(serial) < bs.SERIAL_TAIL_MIN:
        return JSONResponse({"error": f"Seriya raqamini to'liq kiriting (kamida {bs.SERIAL_TAIL_MIN} belgi)"},
                            status_code=400)
    try:
        tenant_id = int(data.get("tenant_id") or 0) or None
    except (TypeError, ValueError):
        tenant_id = None
    if tenant_id is not None:
        tenant = await tenancy.get_tenant(tenant_id)
        if tenant is None:
            return JSONResponse({"error": "Kompaniya topilmadi"}, status_code=404)
        if (tenant.business_type or "RETAIL").upper() != "FITNESS":
            return JSONResponse({"error": "Bu kompaniya fitnes emas"}, status_code=400)
    existing = await bs.serial_for(control, serial)
    if existing is not None and existing.tenant_id is not None and tenant_id and tenant_id != existing.tenant_id:
        return JSONResponse({"error": "Bu seriya raqami boshqa kompaniyaga kiritilgan (Q12)"}, status_code=400)
    if existing is not None:
        serial = existing.serial
    row = await bs.add_serial(control, serial=serial, tenant_id=tenant_id,
                              branch_id=int(data["branch_id"]) if data.get("branch_id") else None,
                              name=str(data.get("name") or ""), by=user.username)
    await control.commit()
    return JSONResponse({"ok": True, "serial": {"id": row.id, "serial": row.serial,
                                                 "tenant_id": row.tenant_id, "name": row.name or ""}})


@router.post("/pending/{bridge_id}/link")
async def link_bridge(bridge_id: int, request: Request, user: User = Depends(get_admin_user),
                      control: AsyncSession = Depends(get_control_session)):
    """Ko'prikni kompaniya va filialga bog'lash (B60) — **faqat SUPERADMIN**.

    Shart: ko'prik ko'rgan seriya raqami saytga oldindan kiritilgan bo'lsin. Mos kelmasa —
    bog'lab bo'lmaydi (soxta ko'prikdan himoya, Q12).
    """
    if not is_superadmin(user):
        return JSONResponse({"error": "Ko'prikni faqat SUPERADMIN bog'laydi"}, status_code=403)
    row = await bs.by_id(control, bridge_id)
    if row is None:
        return JSONResponse({"error": "Ko'prik topilmadi"}, status_code=404)
    if row.status != PENDING:
        return JSONResponse({"error": "Bu ko'prik allaqachon bog'langan yoki uzilgan"}, status_code=400)
    data = await _body(request)
    matched = await bs.matching_serial(control, row)
    tenant_id = int(data.get("tenant_id") or 0) or (matched.tenant_id if matched else 0)
    if not tenant_id:
        return JSONResponse({"error": "Avval kompaniyani tanlang — ko'prik shu kompaniyaga bog'lanadi",
                             "code": "TENANT_REQUIRED"}, status_code=400)
    if matched is None:
        # xabar AMALIY bo'lsin: nima yetishmayotganini va nima qilish kerakligini aytadi
        seen = bs.seen_serials(row)
        if not seen:
            hint = ("Ko'prik hali hech qanday terminal ko'rmagan. Zaldagi kompyuterda MXBridge panelini "
                    "oching (mxbridge --ui → «Terminal qo'shish»): dastur terminalning seriya raqamini "
                    "o'zi topib, shu yerga yuboradi. So'ng bu sahifani yangilang.")
        else:
            shown = ", ".join(seen[:3]) + (" …" if len(seen) > 3 else "")
            hint = (f"Ko'prik ko'rgan: {shown}. Bu raqam(lar) saytga kiritilmagan — yuqoridagi "
                    f"«Kutilayotgan seriya raqamlari» formasiga aynan shu raqamni kiriting "
                    f"(kamida {bs.SERIAL_TAIL_MIN} belgi).")
        return JSONResponse({"error": f"Seriya raqami mos kelmadi. {hint}",
                             "code": "SERIAL_NOT_FOUND", "seen": seen}, status_code=400)
    if matched.tenant_id is not None and int(matched.tenant_id) != tenant_id:
        return JSONResponse({"error": "Seriya raqami boshqa kompaniyaga kiritilgan"}, status_code=400)
    tenant = await tenancy.get_tenant(tenant_id)
    if tenant is None:
        return JSONResponse({"error": "Kompaniya topilmadi"}, status_code=404)
    # seriya kompaniyaga biriktiriladi (agar hali bo'sh bo'lsa)
    matched.tenant_id, matched.branch_id = tenant_id, matched.branch_id
    if (tenant.business_type or "RETAIL").upper() != "FITNESS":
        return JSONResponse({"error": "Bu kompaniya fitnes emas — yuz terminali faqat fitnes zalida ishlaydi"},
                            status_code=400)
    await bs.link(control, row, tenant_id=tenant_id, branch_id=matched.branch_id,
                  company_name=tenant.name, by=user.username)
    await control.commit()
    log.info("ko'prik bog'landi: id=%s → kompaniya %s (kim: %s)", row.id, tenant_id, user.username)
    # kalit bu yerda YO'Q: ko'prik uni o'z siri bilan bir necha soniyada o'zi oladi (B58)
    return JSONResponse({"ok": True, "bridge": bs.out(row),
                         "message": "Ko'prik bog'landi — u kalitni bir necha soniyada o'zi oladi"})


@router.post("/pending/{bridge_id}/reject")
async def reject_bridge(bridge_id: int, user: User = Depends(get_admin_user),
                        control: AsyncSession = Depends(get_control_session)):
    """Bog'lanmagan ko'prikni rad etish (B67)."""
    if not is_superadmin(user):
        return JSONResponse({"error": "Faqat SUPERADMIN"}, status_code=403)
    row = await bs.by_id(control, bridge_id)
    if row is None:
        return JSONResponse({"error": "Ko'prik topilmadi"}, status_code=404)
    await bs.unlink(control, row, reason="REJECTED")
    await control.commit()
    return JSONResponse({"ok": True})


# --------------------------------------------------------------------------- terminal boshqaruvi (2026-12-03)
#
# Eshik, holat, tarix, notanishlar, jadval. Hammasi **buyruq** orqali: sayt terminalga to'g'ridan-to'g'ri
# kirmaydi (terminal internetga chiqmaydi) — ishni ko'prik bajaradi, natija `commands/{id}` da ko'rinadi.
# Parol saytga chiqmaydi: u ko'prikda (shifrlangan faylda) qoladi.

#: Saytdan yuborilishi mumkin bo'lgan boshqaruv buyruqlari → talab qilinadigan payload kalitlari
CONTROL_COMMANDS = {
    "OPEN_DOOR": (),                      # eshikni ochish — qabulxonadan turib
    "TERMINAL_STATUS": (),                # model, soat, odamlar soni, imkoniyatlar
    "TERMINAL_HISTORY": (),               # kirish/chiqish tarixi
    "TERMINAL_STRANGERS": (),             # notanish yuzlar
    "TERMINAL_SCHEDULE": (),              # hafta jadvali (o'qish)
    "SET_SCHEDULE": ("days",),            # hafta jadvali (yozish)
    "TERMINAL_REBOOT": (),                # terminalni qayta ishga tushirish
    "TERMINAL_CAPS": (),                  # yuz kutubxonalari + imkoniyatlar
    "TERMINAL_ROSTER": (),                # terminaldagi hamma odam — sayt ro'yxati bilan solishtirish
    "TERMINAL_FACE": ("employee_no",),    # bitta odamning terminaldagi yuz rasmi (bir martalik ko'rish)
}


async def _staff_names(session: AsyncSession, ids: list) -> dict[int, str]:
    """Xodim ismlari (hodisa / qator uchun) — `bridge_sync.staff_name` qoidasi bilan."""
    ids = sorted({int(i) for i in ids if i})
    if not ids:
        return {}
    rows = (await session.execute(select(User).where(User.id.in_(ids)))).scalars().all()
    return {int(u.id): bsync.staff_name(u) or f"Xodim #{u.id}" for u in rows}


@router.get("/access", response_class=HTMLResponse)
async def access_log_page(request: Request, serial: str = Query(default=""),
                          days: int = Query(default=7),
                          result: str = Query(default=""),
                          user: User = Depends(fitness_app),
                          session: AsyncSession = Depends(get_async_session),
                          control: AsyncSession = Depends(get_control_session)):
    """«Kirish va chiqishlar» — terminal hodisalari (egasining talabi, 2026-12-03).

    Ikkita manba birga ko'rsatiladi:

      * **saytda yozilgan** hodisalar (`fitness_terminal_events`) — ko'prik yetkazgan, mijozga
        bog'langan, tashrif yaratilgan;
      * **terminal tarixidan** olingan (`AcsEvent`, `TERMINAL_HISTORY`) — ko'prik o'chiq bo'lganda
        ham terminal o'zi yozib qo'ygan.

    Egasining talabi: **notanishlar** ham shu yerda ko'rinadi (surati bilan, iloji bo'lsa).
    """
    tid = tenancy.current_tenant_id()
    enabled = await _enabled(session)
    bridges = await bs.linked(control, tid) if tid else []
    terminals = (await session.execute(
        select(FitnessTerminal).order_by(FitnessTerminal.id))).scalars().all()

    since = datetime.now() - timedelta(days=max(1, min(int(days or 7), 90)))
    query = select(FitnessTerminalEvent).where(FitnessTerminalEvent.happened_at >= since)
    if serial:
        wanted = next((t for t in terminals if t.serial == serial), None)
        if wanted is not None:
            query = query.where(FitnessTerminalEvent.terminal_id == wanted.id)
    if result == "pass":
        query = query.where(FitnessTerminalEvent.kind.in_(("FACE_OK", "CARD_OK")))
    elif result == "denied":
        query = query.where(FitnessTerminalEvent.kind.in_(("FACE_DENIED", "STRANGER")))
    elif result == "stranger":
        query = query.where(FitnessTerminalEvent.customer_id.is_(None), FitnessTerminalEvent.user_id.is_(None))
    elif result == "staff":
        query = query.where(FitnessTerminalEvent.user_id.is_not(None))
    rows = (await session.execute(
        query.order_by(FitnessTerminalEvent.happened_at.desc()).limit(500))).scalars().all()

    names = await _customer_names(session, [r.customer_id for r in rows if r.customer_id])
    staff_names = await _staff_names(session, [r.user_id for r in rows if r.user_id])
    by_terminal = {int(t.id): t for t in terminals}
    # xodim o'tishi (2026-12-04) — ismi xodimlar ro'yxatidan, «Xodim» belgisi bilan (notanish emas)
    people = [{"event": r, "name": staff_names.get(r.user_id, "") if r.user_id else names.get(r.customer_id, ""),
               "staff": bool(r.user_id),
               "terminal": by_terminal.get(int(r.terminal_id)) if r.terminal_id else None}
              for r in rows]

    # ko'rsatkichlar
    total = len(people)
    passed = sum(1 for p in people if p["event"].kind in ("FACE_OK", "CARD_OK"))
    denied = sum(1 for p in people if p["event"].kind in ("FACE_DENIED", "STRANGER"))
    unknown = sum(1 for p in people if p["event"].customer_id is None and not p["staff"])
    staff_passes = sum(1 for p in people if p["staff"])

    values = fs.normalize(await bsync._setting_values(session))      # noqa: SLF001 — faqat o'qish
    can_see_photos = role_value(user) in event_photos.VIEW_ROLES
    # so'nggi notanish yuzlar — sahifa tepasida galereya (faqat surati borlar)
    stranger_photos = [p for p in people if p["event"].customer_id is None and not p["staff"]
                       and p["event"].photo_key][:12] \
        if can_see_photos else []
    return _render(request, "fitness/terminals_access.html", user, page=PAGE,
                   enabled=enabled, bridges=[bs.out(b) for b in bridges], terminals=terminals,
                   people=people, total=total, passed=passed, denied=denied, unknown=unknown,
                   staff_passes=staff_passes,
                   serial=serial, days=int(days or 7), result=result,
                   can_see_photos=can_see_photos, stranger_photos=stranger_photos,
                   photo_mode=values["event_photo_mode"], photo_days=values["event_photo_days"],
                   photo_titles=event_photos.MODE_TITLES,
                   can_manage=may_manage(user), now=_now())


# --------------------------------------------------------------------------- terminaldagi odamlar (2026-12-03)
#
# Egasining talabi: terminaldagi odamlarni rasmi bilan ko'rish. Sayt o'zi yozgan a'zolarni biladi (rasmi ham
# saytda) — ro'yxat bazadan; terminaldagi HAQIQIY ro'yxat faqat «Solishtirish» bosilganda ko'prikdan olinadi
# (`TERMINAL_ROSTER`), qo'lda qo'shilgan odamning rasmi esa faqat bosilganda (`TERMINAL_FACE`, saqlanmaydi).

PEOPLE_PER_PAGE = 100


@router.get("/people", response_class=HTMLResponse)
async def people_page(request: Request, serial: str = Query(default=""), state: str = Query(default=""),
                      sync: str = Query(default=""), q: str = Query(default=""), page: int = Query(default=1),
                      user: User = Depends(fitness_app),
                      session: AsyncSession = Depends(get_async_session),
                      control: AsyncSession = Depends(get_control_session)):
    """«Terminaldagi odamlar» — kim terminalda, ochiqmi / yopiqmi, qachongacha, yetkazilganmi."""
    from apps.customer.models import Customer

    enabled = await _enabled(session)
    terminals = (await session.execute(select(FitnessTerminal).order_by(FitnessTerminal.id))).scalars().all()
    by_terminal = {int(t.id): t for t in terminals}
    chosen = next((t for t in terminals if t.serial == serial), None)

    from apps.fitness.models import FitnessStaffFace

    # a'zo YOKI xodim (2026-12-04): ism va rasm belgisi ikkalasidan biridan
    base = (select(FitnessTerminalPerson, func.coalesce(Customer.name, FitnessTerminalPerson.name),
                   func.coalesce(FitnessMember.photo_key, FitnessStaffFace.photo_key))
            .join(Customer, Customer.id == FitnessTerminalPerson.customer_id, isouter=True)
            .join(FitnessMember, FitnessMember.customer_id == FitnessTerminalPerson.customer_id, isouter=True)
            .join(FitnessStaffFace, FitnessStaffFace.user_id == FitnessTerminalPerson.user_id, isouter=True))
    if chosen is not None:
        base = base.where(FitnessTerminalPerson.terminal_id == chosen.id)
    # ko'rsatkichlar — filtrsiz (shu terminal bo'yicha)
    stats_rows = (await session.execute(base)).all()
    stats = {"total": 0, "open": 0, "closed": 0, "pending": 0, "error": 0, "absent": 0}
    for row, _name, _photo in stats_rows:
        if row.state == fr.ABSENT:
            stats["absent"] += 1
            continue
        stats["total"] += 1
        stats["open" if row.state == fr.OPEN else "closed"] += 1
        if row.sync_state == "ERROR":
            stats["error"] += 1
        elif int(row.applied_rev or 0) < int(row.rev or 0):
            stats["pending"] += 1

    query = base
    if state in ("open", "closed", "absent"):
        query = query.where(FitnessTerminalPerson.state == state.upper())
    else:
        query = query.where(FitnessTerminalPerson.state != fr.ABSENT)
    if sync == "error":
        query = query.where(FitnessTerminalPerson.sync_state == "ERROR")
    elif sync == "staff":
        query = query.where(FitnessTerminalPerson.user_id.is_not(None))
    elif sync == "pending":
        query = query.where(FitnessTerminalPerson.applied_rev < FitnessTerminalPerson.rev)
    text_q = (q or "").strip()[:60]
    if text_q:
        like = f"%{text_q}%"
        query = query.where(or_(Customer.name.ilike(like), FitnessTerminalPerson.name.ilike(like),
                                FitnessTerminalPerson.employee_no.ilike(like)))
    page = max(1, int(page or 1))
    rows = (await session.execute(
        query.order_by(func.coalesce(Customer.name, FitnessTerminalPerson.name).asc().nulls_last(),
                       FitnessTerminalPerson.id)
        .offset((page - 1) * PEOPLE_PER_PAGE).limit(PEOPLE_PER_PAGE + 1))).all()
    has_next = len(rows) > PEOPLE_PER_PAGE
    people = []
    for row, name, photo_key in rows[:PEOPLE_PER_PAGE]:
        applied = int(row.applied_rev or 0) >= int(row.rev or 0)
        people.append({
            "row": row, "staff": row.user_id is not None,
            "name": name or (f"Xodim #{row.user_id}" if row.user_id is not None else f"Mijoz #{row.customer_id}"),
            "has_photo": bool(photo_key),
            "terminal": by_terminal.get(int(row.terminal_id)),
            "state_title": fr.STATE_LABELS.get(row.state, row.state),
            "reason_title": fr.reason_label(row.reason),
            "sync": "error" if row.sync_state == "ERROR" else ("ok" if applied else "pending"),
        })
    missing = await _not_on_terminal(session, enabled=enabled) if page == 1 and not text_q else []
    return _render(request, "fitness/terminal_people.html", user, page=PAGE,
                   enabled=enabled, terminals=terminals, people=people, stats=stats, missing=missing,
                   can_sync=role_value(user) in SYNC_ROLES,
                   serial=serial if chosen else "", state=state, sync=sync, q=text_q,
                   page_no=page, has_next=has_next, can_manage=may_manage(user), now=_now())


NOT_ON_TERMINAL_MAX = 60


async def _not_on_terminal(session: AsyncSession, *, enabled: bool) -> list[dict]:
    """Rasmi bor, lekin hech bir terminalda OCHIQ emas — har biri SABABI bilan (eng ko'pi `NOT_ON_TERMINAL_MAX`).

    So'rovlar soni a'zolar soniga BOG'LIQ EMAS (~10 ta): a'zolar, sozlamalar va kirish faktlari bir martada
    (`fsvc.FactsSource.prefetch`), hisob — har a'zo uchun o'sha `compute_state`. Avval a'zo boshiga ~9 so'rov
    (60 a'zoga ~550) edi — `tests/test_fitness_terminal.py` so'rovlar sonini qo'riqlaydi."""
    from apps.customer.models import Customer

    # `customer_id IS NOT NULL` SHART: xodim qatorida u bo'sh — `NOT IN (…, NULL)` hech narsani qaytarmasdi va
    # birorta xodim terminalda ochiq bo'lishi bilan bu ro'yxat butunlay bo'shab qolardi
    open_ids = select(FitnessTerminalPerson.customer_id).where(FitnessTerminalPerson.state == fr.OPEN,
                                                               FitnessTerminalPerson.customer_id.is_not(None))
    customers = (await session.execute(
        select(Customer)
        .join(FitnessMember, FitnessMember.customer_id == Customer.id)
        .where(FitnessMember.photo_key.is_not(None), Customer.deleted_at.is_(None), Customer.id.not_in(open_ids))
        .order_by(Customer.name, Customer.id).limit(NOT_ON_TERMINAL_MAX))).scalars().all()
    if not customers:
        return []
    rules = await fsvc.rules_for(session)
    keep = await bsync.keep_days(session)
    source = fsvc.FactsSource(session)
    await source.prefetch(list(customers))
    out = []
    for customer in customers:
        why = await _diagnose(session, int(customer.id), rules=rules, enabled=enabled, customer=customer,
                              keep=keep, source=source)
        out.append({"customer_id": int(customer.id), "name": customer.name or f"Mijoz #{customer.id}", **why})
    out.sort(key=lambda m: (not m["will_send"], m["name"].lower()))
    return out


@router.get("/people/compare/{request_id}")
async def people_compare(request_id: str, user: User = Depends(fitness_app),
                         session: AsyncSession = Depends(get_async_session),
                         control: AsyncSession = Depends(get_control_session)):
    """`TERMINAL_ROSTER` natijasi ↔ saytdagi qatorlar (`roster.compare`)."""
    from apps.customer.models import Customer

    if not may_manage(user):
        return _forbidden()
    cmd = await _own_command(control, request_id, "TERMINAL_ROSTER")
    if cmd is None:
        return JSONResponse({"error": "So'rov topilmadi"}, status_code=404)
    if cmd.status != bs.CMD_DONE:
        return JSONResponse({"error": cmd.error or "Ko'prik hali javob bermadi", "status": cmd.status},
                            status_code=409)
    try:
        result = json.loads(cmd.result or "{}")
        payload = json.loads(cmd.payload or "{}")
    except ValueError:
        return JSONResponse({"error": "Natija buzuq"}, status_code=409)
    if result.get("ok") is False:
        return JSONResponse({"error": result.get("error") or "Ro'yxat o'qilmadi"}, status_code=409)
    terminal = (await session.execute(
        select(FitnessTerminal).where(FitnessTerminal.serial == str(payload.get("serial") or "")))).scalar_one_or_none()
    if terminal is None:
        return JSONResponse({"error": "Terminal topilmadi"}, status_code=404)
    rows = (await session.execute(
        select(FitnessTerminalPerson, func.coalesce(Customer.name, FitnessTerminalPerson.name))
        .join(Customer, Customer.id == FitnessTerminalPerson.customer_id, isouter=True)
        .where(FitnessTerminalPerson.terminal_id == terminal.id))).all()
    site = [fr.SiteRow(employee_no=row.employee_no,
                       customer_id=int(row.customer_id) if row.customer_id is not None else None,
                       user_id=int(row.user_id) if row.user_id is not None else None,
                       name=name or (f"Xodim #{row.user_id}" if row.user_id is not None else f"Mijoz #{row.customer_id}"),
                       state=row.state, valid_to=row.valid_to,
                       applied=int(row.applied_rev or 0) >= int(row.rev or 0)) for row, name in rows]
    people = result.get("people") if isinstance(result.get("people"), list) else []
    out = fr.compare(site, people, now=datetime.now())
    return JSONResponse({"ok": True, "serial": terminal.serial, "name": terminal.name or terminal.serial,
                         "checked_at": cmd.done_at.isoformat(timespec="seconds") if cmd.done_at else "", **out})


@router.post("/people/requeue")
async def people_requeue(request: Request, user: User = Depends(fitness_app),
                         session: AsyncSession = Depends(get_async_session)):
    """Farq chiqqan odamlarni terminalga qaytadan yuborish (`rev` oshadi — ko'prik kerakli holatni yozadi)."""
    if not may_manage(user):
        return _forbidden()
    data = await _body(request)
    serial = str(data.get("serial") or "")
    numbers = [str(n)[:40] for n in (data.get("employee_nos") or []) if str(n or "").strip()][:5000]
    terminal = (await session.execute(
        select(FitnessTerminal).where(FitnessTerminal.serial == serial))).scalar_one_or_none()
    if terminal is None:
        return JSONResponse({"error": "Terminal topilmadi"}, status_code=404)
    if not numbers:
        return JSONResponse({"error": "Odam tanlanmagan"}, status_code=400)
    result = await session.execute(
        update(FitnessTerminalPerson)
        .where(FitnessTerminalPerson.terminal_id == terminal.id, FitnessTerminalPerson.employee_no.in_(numbers))
        .values(rev=FitnessTerminalPerson.rev + 1, sync_state="PENDING", tries=0))
    await session.commit()
    count = int(result.rowcount or 0)
    log.info("terminal odamlari qayta yuborildi: %s, %d ta (kim: %s)", serial, count, user.username)
    return JSONResponse({"ok": True, "count": count,
                         "message": f"{count} ta odam terminalga qaytadan yuborilmoqda" if count else
                         "Bu odamlar saytda yo'q — qayta yuboradigan narsa yo'q"})


@router.post("/{serial}/control/{kind}")
async def terminal_control(serial: str, kind: str, request: Request,
                           user: User = Depends(fitness_app),
                           session: AsyncSession = Depends(get_async_session),
                           control: AsyncSession = Depends(get_control_session)):
    """Terminalga boshqaruv buyrug'i yuboradi (eshik, jadval, tarix …).

    Natija bir necha soniyada `GET /commands/{request_id}` da ko'rinadi. Interfeys shu yo'lni
    ishlatadi, shuning uchun javob **doim 200** (xato ham `{error}` bo'lib qaytadi) — panel
    kutish holatini ko'rsatib turadi.
    """
    if not may_manage(user):
        return _forbidden()
    kind = (kind or "").upper()
    if kind not in CONTROL_COMMANDS:
        return JSONResponse({"error": f"Noma'lum amal: {kind}"}, status_code=400)
    terminal = (await session.execute(
        select(FitnessTerminal).where(FitnessTerminal.serial == serial))).scalar_one_or_none()
    if terminal is None:
        return JSONResponse({"error": "Terminal topilmadi"}, status_code=404)
    data = await _body(request)
    required = CONTROL_COMMANDS[kind]
    missing = [key for key in required if not data.get(key)]
    if missing:
        return JSONResponse({"error": f"Yetishmayapti: {', '.join(missing)}"}, status_code=400)
    payload = {"serial": serial}
    # faqat shu amalga kerakli maydonlar o'tadi (parol hech qachon bu yerga tushmaydi)
    if kind == "OPEN_DOOR":
        # masofadan eshik ochish — sabab majburiy va auditga yoziladi (rejadagi talab: «sabab va audit bilan»)
        reason = str(data.get("reason") or "").strip()
        if len(reason) < 3:
            return JSONResponse({"error": "Eshikni masofadan ochish sababini yozing", "code": "REASON_REQUIRED"},
                                status_code=400)
        payload["reason"] = reason[:200]
    elif kind == "SET_SCHEDULE":
        payload["days"] = data.get("days")
        payload["plan"] = _int_in(data.get("plan"), 1, 1, 8)
        payload["enable"] = bool(data.get("enable", True))
    elif kind == "TERMINAL_HISTORY":
        payload["limit"] = _int_in(data.get("limit"), 100, 1, 200)
    elif kind == "TERMINAL_STRANGERS":
        payload["limit"] = _int_in(data.get("limit"), 30, 1, 100)
    elif kind == "TERMINAL_FACE":
        payload["employee_no"] = str(data.get("employee_no") or "").strip()[:32]
    cmd = await _command(control, terminal.bridge_id, kind, payload, user)
    if cmd is None:
        return _no_bridge()
    await control.commit()
    if kind == "OPEN_DOOR":
        log.warning("eshik masofadan ochildi: terminal %s, kim: %s, sabab: %s", serial, user.username,
                    payload.get("reason"))
    else:
        log.info("terminal buyrug'i: %s %s (kim: %s)", kind, serial, user.username)
    return JSONResponse({"ok": True, "request_id": cmd.request_id})


def _int_in(value, default: int, low: int, high: int) -> int:
    """Formadan kelgan son — chegarada; buzuq qiymat 500 emas, standart qiymat."""
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


# --------------------------------------------------------------------------- yordamchi


async def _command(control: AsyncSession, bridge_id: int, kind: str, payload: dict,
                   user: User) -> FitnessCommand | None:
    """Bir martalik buyruq yaratadi (B62). Aloqada bo'lmasa `expires_at` tez tugaydi.

    Ko'prik shu kompaniyaga bog'langan va faol bo'lishi shart — aks holda `None` (buyruq yaratilmaydi):
    ko'prik boshqa kompaniyaga o'tgan bo'lsa, eski kompaniya unga parol / suratga olish yubora olmasin.
    """
    tid = tenancy.current_tenant_id()
    bridge = await bs.by_id(control, int(bridge_id))
    if bridge is None or bridge.status != ACTIVE or tid is None or bridge.tenant_id != tid:
        return None
    payload = {**payload, "tenant_id": tid}
    cmd = FitnessCommand(request_id=secrets.token_hex(8), bridge_id=int(bridge_id), kind=kind,
                         payload=json.dumps(payload, ensure_ascii=False)[:8000],
                         created_by=user.username[:150] or None,
                         expires_at=bs.command_expiry())
    control.add(cmd)
    await control.flush()
    return cmd
