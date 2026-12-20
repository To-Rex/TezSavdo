"""Xodimlar yuz terminalida — egasining talabi (2026-12-04): «Xodimlar» (`/retail-admin/users`) sahifasidagi
odamlar ham terminaldan o'tsin.

Yo'llar `/retail-admin/fitness/staff/…` (faqat FITNES kompaniyasi — `fitness_app`):

  * `GET  /staff`                — «Xodimlar terminalda» sahifasi (hamma xodim: rasm, rozilik, biriktirish, holat);
  * `GET  /staff/{id}`           — xodim kartasidagi «Yuz terminali» bloki uchun JSON;
  * `POST /staff/{id}/face`      — rasm (veb-kamera kadri / fayl), `consent` bilan;
  * `POST /staff/{id}/consent`   — rozilik (olib tashlansa rasm fayli o'chadi, xodim terminaldan olinadi);
  * `POST /staff/{id}/face/delete`;
  * `POST /staff/{id}/terminal`  — «Terminalga biriktirish» yoqish / o'chirish;
  * `POST /staff/{id}/sync`      — darhol qayta hisoblash;
  * `POST /staff/{id}/capture`   — terminalda suratga olish (ko'prik orqali);
  * `GET  /staff/{id}/photo`     — rasm (yopiq, ochiq manzil yo'q).

Ruxsat: xodimga eshik ochib berish — kirish nazorati, shuning uchun YOZISH faqat ADMIN / SUPERADMIN (menejer
o'ziga eshik ocholmasin); rasmni ko'rish — `event_photos.VIEW_ROLES`. Xodimning terminal holati qoidasi —
`apps/fitness/access.staff_state`, raqami — `apps/fitness/people.staff_no`.
"""
from __future__ import annotations

import logging
from datetime import datetime, time
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.fitness import access as acc
from apps.fitness import bridge_sync as bsync
from apps.fitness import event_photos
from apps.fitness import people
from apps.fitness import photos
from apps.fitness import roster as fr
from apps.fitness.models import FitnessStaffFace, FitnessTerminal, FitnessTerminalEvent, FitnessTerminalPerson
from apps.retail_admin.di import role_value
from apps.retail_admin.fitness_face_pages import _decode_image
from apps.retail_admin.fitness_pages import fitness_app
from apps.retail_admin.routes import ROLE_LABELS, _cid, _render
from apps.user.models import User
from config import tenancy
from config.database import get_async_session, get_control_session

log = logging.getLogger(__name__)

router = APIRouter(prefix="/retail-admin/fitness/staff", tags=["retail-admin"], include_in_schema=False)

MANAGE_ROLES = ("SUPERADMIN", "ADMIN")


def may_manage(user: User) -> bool:
    return role_value(user) in MANAGE_ROLES


def _forbidden() -> JSONResponse:
    return JSONResponse({"error": "Xodimni terminalga faqat administrator biriktiradi"}, status_code=403)


async def _body(request: Request) -> dict:
    try:
        data = await request.json()
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


async def _target(session: AsyncSession, user: User, user_id: int) -> Optional[User]:
    """Shu kompaniyaning xodimi (boshqa kompaniya xodimi — yo'q deb javob)."""
    target = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if target is None or (_cid(user) is not None and target.company_id != _cid(user)):
        return None
    return target


async def _card(session: AsyncSession, user_id: int, *, create: bool) -> Optional[FitnessStaffFace]:
    card = (await session.execute(
        select(FitnessStaffFace).where(FitnessStaffFace.user_id == user_id))).scalar_one_or_none()
    if card is None and create:
        card = FitnessStaffFace(user_id=user_id)
        session.add(card)
        await session.flush()
    return card


def display_name(target: User) -> str:
    return bsync.staff_name(target) or f"Xodim #{target.id}"


async def state_of(session: AsyncSession, target: User) -> dict:
    """Xodimning terminal holati — sahifa va karta uchun (HOZIRGI hisob + har terminal qatori)."""
    enabled = await bsync.effective_enabled(session)
    card = await _card(session, target.id, create=False)
    keep = await bsync.keep_days(session)
    state, _version, _name = await bsync.compute_staff_state(session, target.id, now=datetime.now(),
                                                             enabled=enabled, keep=keep)
    rows = (await session.execute(
        select(FitnessTerminalPerson).where(FitnessTerminalPerson.user_id == target.id))).scalars().all()
    terminals = {int(t.id): t for t in (await session.execute(select(FitnessTerminal))).scalars().all()}
    per_terminal = []
    for row in rows:
        terminal = terminals.get(int(row.terminal_id))
        applied = int(row.applied_rev or 0) >= int(row.rev or 0)
        per_terminal.append({
            "serial": terminal.serial if terminal else "", "name": (terminal.name if terminal else None) or "",
            "state": row.state, "state_title": fr.STATE_LABELS.get(row.state, row.state),
            "sync": "error" if row.sync_state == "ERROR" else ("ok" if applied else "pending"),
            "error": row.error_text or "",
            "applied": row.applied_at.strftime("%d.%m %H:%M") if row.applied_at else ""})
    reason = state.reason if state.state != acc.OPEN else "staff"
    today = datetime.combine(datetime.now().date(), time.min)
    passes = (await session.execute(
        select(FitnessTerminalEvent).where(FitnessTerminalEvent.user_id == target.id,
                                           FitnessTerminalEvent.happened_at >= today)
        .order_by(FitnessTerminalEvent.happened_at.desc()).limit(20))).scalars().all()
    return {
        "user_id": target.id, "name": display_name(target), "username": target.username,
        "role": ROLE_LABELS.get(target.user_type.value, target.user_type.value),
        "employee_no": people.staff_no(target.id),
        "enabled": enabled, "on_terminal": bool(card and card.on_terminal),
        "has_photo": bool(card and card.photo_key), "consent": bool(card and card.face_consent_at),
        "consent_at": card.face_consent_at.strftime("%d.%m.%Y") if card and card.face_consent_at else "",
        "photo_v": card.photo_updated_at.strftime("%Y%m%d%H%M%S") if card and card.photo_updated_at else "",
        "state": state.state, "will_send": state.state == acc.OPEN,
        "title": fr.reason_label(reason), "hint": "" if state.state == acc.OPEN else fr.reason_hint(reason),
        "terminals": per_terminal,
        "today": [{"time": e.happened_at.strftime("%H:%M"), "direction": e.direction, "kind": e.kind,
                   "result": e.result or "", "repeat": e.reason == "repeat_scan"} for e in passes],
    }


# --------------------------------------------------------------------------- sahifa


@router.get("", response_class=HTMLResponse)
@router.get("/", response_class=HTMLResponse)
async def staff_page(request: Request, user: User = Depends(fitness_app),
                     session: AsyncSession = Depends(get_async_session)):
    """«Xodimlar terminalda» — hamma faol xodim: rasm, rozilik, biriktirish, terminaldagi holat, bugungi o'tishlar."""
    query = select(User).where(User.deleted_at.is_(None)).order_by(User.first_name, User.username, User.id)
    if _cid(user) is not None:
        query = query.where(User.company_id == _cid(user))
    staff = (await session.execute(query.limit(500))).scalars().all()
    ids = [u.id for u in staff]
    cards = {c.user_id: c for c in (await session.execute(
        select(FitnessStaffFace).where(FitnessStaffFace.user_id.in_(ids)))).scalars().all()} if ids else {}
    rows: dict[int, list[FitnessTerminalPerson]] = {}
    if ids:
        for row in (await session.execute(
                select(FitnessTerminalPerson).where(FitnessTerminalPerson.user_id.in_(ids)))).scalars().all():
            rows.setdefault(int(row.user_id), []).append(row)
    today = datetime.combine(datetime.now().date(), time.min)
    last_pass = dict((await session.execute(
        select(FitnessTerminalEvent.user_id, func.max(FitnessTerminalEvent.happened_at))
        .where(FitnessTerminalEvent.user_id.in_(ids), FitnessTerminalEvent.happened_at >= today,
               FitnessTerminalEvent.result == "green")
        .group_by(FitnessTerminalEvent.user_id))).all()) if ids else {}
    enabled = await bsync.effective_enabled(session)
    items = []
    for target in staff:
        card = cards.get(target.id)
        status = str(getattr(target.user_status, "value", target.user_status) or "ACTIVE").upper()
        terminal_rows = rows.get(target.id, [])
        on_open = sum(1 for r in terminal_rows if r.state == acc.OPEN)
        pending = sum(1 for r in terminal_rows if int(r.applied_rev or 0) < int(r.rev or 0))
        errors = sum(1 for r in terminal_rows if r.sync_state == "ERROR")
        state = acc.staff_state(
            enabled=enabled, exists=True, active=status == "ACTIVE", on_terminal=bool(card and card.on_terminal),
            has_photo=bool(card and card.photo_key), consent=bool(card and card.face_consent_at),
            now=datetime.now(), today=datetime.now().date())
        items.append({"user": target, "name": display_name(target),
                      "role": ROLE_LABELS.get(target.user_type.value, target.user_type.value),
                      "blocked": status != "ACTIVE", "card": card, "on_open": on_open, "pending": pending,
                      "errors": errors, "state": state.state,
                      "title": fr.reason_label(state.reason if state.state != acc.OPEN else "staff"),
                      "hint": "" if state.state == acc.OPEN else fr.reason_hint(state.reason),
                      "last_pass": last_pass.get(target.id)})
    attached = sum(1 for i in items if i["card"] is not None and i["card"].on_terminal)
    terminals = (await session.execute(
        select(FitnessTerminal).where(FitnessTerminal.is_active.is_(True)).order_by(FitnessTerminal.id))).scalars().all()
    return _render(request, "fitness/staff.html", user, items=items, enabled=enabled, attached=attached,
                   on_terminal=sum(1 for i in items if i["on_open"]),
                   in_today=sum(1 for i in items if i["last_pass"]),
                   terminals=terminals, can_manage=may_manage(user),
                   can_see_photos=role_value(user) in event_photos.VIEW_ROLES)


# --------------------------------------------------------------------------- JSON


@router.get("/{user_id}")
async def staff_state(user_id: int, user: User = Depends(fitness_app),
                      session: AsyncSession = Depends(get_async_session)):
    target = await _target(session, user, user_id)
    if target is None:
        return JSONResponse({"error": "Xodim topilmadi"}, status_code=404)
    # faqat o'qish: hisob hech narsa yozmaydi (rollback QILINMAYDI — `user` shu sessiyada, uning maydonlari
    # eskirib, keyingi murojaatda xato berardi)
    out = await state_of(session, target)
    terminals = (await session.execute(
        select(FitnessTerminal).where(FitnessTerminal.is_active.is_(True)).order_by(FitnessTerminal.id))).scalars().all()
    return JSONResponse({"ok": True, **out, "can_manage": may_manage(user),
                         "can_see_photo": role_value(user) in event_photos.VIEW_ROLES,
                         "capture_terminals": [{"serial": t.serial, "name": t.name or t.serial} for t in terminals]})


@router.post("/{user_id}/terminal")
async def staff_toggle(user_id: int, request: Request, user: User = Depends(fitness_app),
                       session: AsyncSession = Depends(get_async_session)):
    """«Terminalga biriktirish» — yoqilsa (rasm + rozilik bo'lsa) xodim terminalga tushadi, o'chirilsa olinadi."""
    if not may_manage(user):
        return _forbidden()
    target = await _target(session, user, user_id)
    if target is None:
        return JSONResponse({"error": "Xodim topilmadi"}, status_code=404)
    want = bool((await _body(request)).get("on"))
    card = await _card(session, user_id, create=True)
    card.on_terminal = want
    await bsync.mark_staff(session, user_id=user_id, reason="toggle")
    await session.commit()
    log.info("xodim terminalga %s: %s (kim: %s)", "biriktirildi" if want else "olib tashlandi",
             target.username, user.username)
    return JSONResponse({"ok": True, "on_terminal": want,
                         "message": ("Terminalga biriktirildi — rasm va rozilik bo'lsa bir necha soniyada tushadi"
                                     if want else "Terminaldan olib tashlanadi")})


@router.post("/{user_id}/face")
async def staff_face(user_id: int, request: Request, user: User = Depends(fitness_app),
                     session: AsyncSession = Depends(get_async_session)):
    """Xodim rasmi (veb-kamera / fayl). Rozilik belgilanmagan bo'lsa — rad (a'zo qoidasi)."""
    if not may_manage(user):
        return _forbidden()
    target = await _target(session, user, user_id)
    if target is None:
        return JSONResponse({"error": "Xodim topilmadi"}, status_code=404)
    data = await _body(request)
    card = await _card(session, user_id, create=True)
    if not card.face_consent_at and not bool(data.get("consent")):
        return JSONResponse({"error": "Avval xodimning yuz rasmidan foydalanishga roziligini belgilang",
                             "code": "FACE_CONSENT_REQUIRED"}, status_code=400)
    raw = _decode_image(data.get("image") or "")
    if not raw:
        return JSONResponse({"error": "Rasm kelmadi", "code": "PHOTO_REJECTED"}, status_code=400)
    try:
        key, version = photos.save_staff(None, tenant_id=tenancy.current_tenant_id() or (user.company_id or 0),
                                         user_id=user_id, raw=raw)
    except photos.PhotoError as e:
        return JSONResponse({"error": e.message, "code": e.code}, status_code=400)
    old = card.photo_key
    card.photo_key, card.photo_updated_at = key, datetime.now()
    if not card.face_consent_at:
        card.face_consent_at, card.face_consent_by = datetime.now(), (user.username or "")[:150]
    if bool(data.get("attach")):
        card.on_terminal = True
    if old and old != key:
        photos.delete(None, old)
    await bsync.mark_staff(session, user_id=user_id, reason="photo")
    await session.commit()
    return JSONResponse({"ok": True, "photo_version": version, "message": "Rasm saqlandi"})


@router.post("/{user_id}/consent")
async def staff_consent(user_id: int, request: Request, user: User = Depends(fitness_app),
                        session: AsyncSession = Depends(get_async_session)):
    """Rozilik: olib tashlansa rasm fayli o'chadi va xodim hamma terminaldan olinadi (B10 qoidasi)."""
    if not may_manage(user):
        return _forbidden()
    target = await _target(session, user, user_id)
    if target is None:
        return JSONResponse({"error": "Xodim topilmadi"}, status_code=404)
    given = bool((await _body(request)).get("given"))
    card = await _card(session, user_id, create=given)
    if card is None:
        return JSONResponse({"ok": True, "consent": False})
    if given:
        card.face_consent_at, card.face_consent_by = datetime.now(), (user.username or "")[:150]
    else:
        key = card.photo_key
        card.face_consent_at = card.face_consent_by = None
        card.photo_key, card.photo_updated_at = None, None
        photos.delete(None, key)
    await bsync.mark_staff(session, user_id=user_id, reason="consent")
    await session.commit()
    return JSONResponse({"ok": True, "consent": given})


@router.post("/{user_id}/face/delete")
async def staff_face_delete(user_id: int, user: User = Depends(fitness_app),
                            session: AsyncSession = Depends(get_async_session)):
    if not may_manage(user):
        return _forbidden()
    target = await _target(session, user, user_id)
    card = await _card(session, user_id, create=False) if target is not None else None
    if card is None:
        return JSONResponse({"error": "Xodim topilmadi"}, status_code=404)
    key = card.photo_key
    card.photo_key, card.photo_updated_at = None, None
    photos.delete(None, key)
    await bsync.mark_staff(session, user_id=user_id, reason="photo_deleted")
    await session.commit()
    return JSONResponse({"ok": True})


@router.post("/{user_id}/sync")
async def staff_sync(user_id: int, user: User = Depends(fitness_app),
                     session: AsyncSession = Depends(get_async_session)):
    """Darhol qayta hisoblash — fon ishchini kutmasdan (o'zgarish bo'lmasa hech narsa yuborilmaydi)."""
    if not may_manage(user):
        return _forbidden()
    target = await _target(session, user, user_id)
    if target is None:
        return JSONResponse({"error": "Xodim topilmadi"}, status_code=404)
    if not await bsync.effective_enabled(session):
        return JSONResponse({"error": "Yuz terminali o'chirilgan — «Terminallar» sahifasida yoqing"}, status_code=400)
    changed = await bsync.refresh_staff(session, user_id)
    await session.commit()
    out = await state_of(session, target)
    pending = sum(1 for t in out["terminals"] if t["sync"] == "pending")
    if out["will_send"]:
        message = "Terminalga yuborilmoqda — bir necha soniyada tushadi" if pending else \
            "Terminalda allaqachon bor — o'zgarish yo'q"
    else:
        message = f"Terminalga yuborilmaydi: {out['title']}" + (f" — {out['hint']}" if out.get("hint") else "")
    return JSONResponse({"ok": True, "changed": changed, "message": message, **out})


@router.post("/{user_id}/capture")
async def staff_capture(user_id: int, request: Request, user: User = Depends(fitness_app),
                        session: AsyncSession = Depends(get_async_session),
                        control: AsyncSession = Depends(get_control_session)):
    """«Terminalda suratga olish» — xodim terminal oldida turadi, ko'prik kadrni yuboradi (a'zo yo'li bilan bir xil)."""
    from apps.retail_admin.fitness_terminal_pages import _command, _no_bridge

    if not may_manage(user):
        return _forbidden()
    target = await _target(session, user, user_id)
    if target is None:
        return JSONResponse({"error": "Xodim topilmadi"}, status_code=404)
    serial = str((await _body(request)).get("serial") or "")
    terminal = (await session.execute(
        select(FitnessTerminal).where(FitnessTerminal.serial == serial))).scalar_one_or_none()
    if terminal is None:
        return JSONResponse({"error": "Terminal tanlanmagan"}, status_code=400)
    card = await _card(session, user_id, create=False)
    if card is None or not card.face_consent_at:
        return JSONResponse({"error": "Avval xodimning yuz rasmidan foydalanishga roziligini belgilang",
                             "code": "FACE_CONSENT_REQUIRED"}, status_code=400)
    cmd = await _command(control, terminal.bridge_id, "CAPTURE", {"serial": serial, "user_id": user_id}, user)
    if cmd is None:
        return _no_bridge()
    await control.commit()
    return JSONResponse({"ok": True, "request_id": cmd.request_id})


@router.get("/{user_id}/photo")
async def staff_photo(user_id: int, user: User = Depends(fitness_app),
                      session: AsyncSession = Depends(get_async_session)):
    """Xodim rasmi — faqat admin panelga, ko'rish ruxsati borlarga. Ochiq manzil YO'Q."""
    if role_value(user) not in event_photos.VIEW_ROLES:
        raise HTTPException(status_code=403, detail="Rasmni faqat administrator va menejer ko'radi")
    target = await _target(session, user, user_id)
    card = await _card(session, user_id, create=False) if target is not None else None
    data = photos.load(None, card.photo_key) if card is not None and card.photo_key else None
    if not data:
        raise HTTPException(status_code=404, detail="Rasm yo'q")
    return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


async def faces_for(session: AsyncSession, user_ids: list[int]) -> dict[int, dict]:
    """«Xodimlar» ro'yxati uchun qisqa holat: `{user_id: {"on": bool, "photo": bool, "open": bool}}`.
    Faqat FITNES kompaniyasida chaqiriladi (jadval boshqa turlarda ham bor, lekin bo'sh)."""
    if not user_ids:
        return {}
    out: dict[int, dict] = {}
    for card in (await session.execute(
            select(FitnessStaffFace).where(FitnessStaffFace.user_id.in_(user_ids)))).scalars().all():
        out[int(card.user_id)] = {"on": bool(card.on_terminal), "photo": bool(card.photo_key), "open": False}
    for uid in (await session.execute(
            select(FitnessTerminalPerson.user_id).where(FitnessTerminalPerson.user_id.in_(user_ids),
                                                        FitnessTerminalPerson.state == acc.OPEN))).scalars().all():
        out.setdefault(int(uid), {"on": False, "photo": False, "open": False})["open"] = True
    return out

