"""Bir martalik (kunlik) mijozlar — `/retail-admin/fitness/guests` (egasining talabi 2026-12-04).

Qoidalar `apps/fitness/guests.py` da (bu modul faqat HTTP qobig'i):

  * `GET  /guests`                 — sahifa: sotish, bugungi ro'yxat, ko'rsatkichlar, sana bo'yicha, Excel;
  * `POST /guests/sell`            — sotish (JSON): narx tanlovi, to'lov turi, ixtiyoriy ism / telefon / izoh;
  * `POST /guests/prices`          — narxlarni saqlash (fitnes bo'limiga yozish huquqi);
  * `POST /guests/{id}/checkout`   — «Chiqdi»;
  * `POST /guests/{id}/cancel`     — bekor qilish (faqat administrator, sabab majburiy — pul storno bilan qaytadi);
  * `GET  /guests/{id}/photos`     — notanish suratlardan tanlash ro'yxati; `POST /guests/{id}/photo` — bog'lash;
  * `POST /guests/{id}/door`       — eshikni masofadan ochish (to'lagan, hali ketmagan mehmon uchun; sabab o'zi
    yoziladi — kim, qaysi to'lov). Bu yo'l resepshnga ham ochiq: mehmon terminalda yo'q, uni kiritish shu yo'l.

Suratlar — terminal hodisalarining o'zi (`/fitness/terminals/events/{id}/photo`), ko'rish ruxsati o'sha
(`event_photos.VIEW_ROLES`).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.fitness import event_photos
from apps.fitness import guests as fguests
from apps.fitness import passage
from apps.fitness import service as fsvc
from apps.fitness.models import FitnessGuestVisit, FitnessTerminal
from apps.retail_admin.di import can_write, role_value
from apps.retail_admin.fitness_pages import _ctx, _parse_date, fitness_app
from apps.user.models import User
from config.database import get_async_session, get_control_session

log = logging.getLogger(__name__)

router = APIRouter(prefix="/retail-admin/fitness/guests", tags=["Fitnes zal"], include_in_schema=False)


def _err(message: str, code: str = "", status: int = 400) -> JSONResponse:
    return JSONResponse({"ok": False, "error": message, "code": code}, status_code=status)


async def _body(request: Request) -> dict:
    try:
        data = await request.json()
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _fmt(value) -> str:
    return f"{int(value or 0):,}".replace(",", " ")


def guest_row(g: FitnessGuestVisit, *, photo_ok: bool, auto_hours: int, now: datetime) -> dict:
    inside = (not g.is_cancelled and g.checked_out_at is None
              and now - g.visited_at < timedelta(hours=auto_hours))
    return {
        "id": g.id, "time": g.visited_at.strftime("%H:%M"), "date": g.visited_at.strftime("%d.%m.%Y"),
        "name": g.name or "", "phone": g.phone or "", "note": g.note or "",
        "price_name": g.price_name, "amount": float(g.amount or 0), "amount_text": _fmt(g.amount),
        "payment": fguests.PAYMENT_LABELS.get(g.payment_type, g.payment_type), "payment_type": g.payment_type,
        "sold_by": g.sold_by_name or "", "sale_id": g.sale_id,
        "out": g.checked_out_at.strftime("%H:%M") if g.checked_out_at else "",
        "inside": inside, "cancelled": bool(g.is_cancelled), "cancel_reason": g.cancel_reason or "",
        "door": g.door_opened_at.strftime("%H:%M") if g.door_opened_at else "",
        "event_id": g.terminal_event_id if photo_ok else None, "has_photo": bool(g.terminal_event_id),
        "photo_linked": g.photo_linked or "",
    }


# --------------------------------------------------------------------------- sahifa


@router.get("", response_class=HTMLResponse)
@router.get("/", response_class=HTMLResponse)
async def guests_page(request: Request, day: str = Query(default=""),
                      user: User = Depends(fitness_app),
                      session: AsyncSession = Depends(get_async_session)):
    """Sotish + kun ro'yxati. `?day=YYYY-MM-DD` — boshqa kun; `?format=xlsx` — Excel."""
    from apps.retail_admin.routes import _export_requested, _xlsx_response

    now = datetime.now()
    chosen = _parse_date(day, now.date()) or now.date()
    start, end = fguests.day_bounds(chosen)
    rows = await fguests.list_between(session, start, end)
    stats = await fguests.stats(session, start, end, now=now)
    rules = await fsvc.rules_for(session)
    if _export_requested(request.query_params):
        await session.commit()
        return await _xlsx_response(
            f"bir_martalik_{chosen.isoformat()}.xlsx",
            ["Vaqt", "Narx", "Summa", "To'lov", "Ism", "Telefon", "Izoh", "Kassir", "Chiqdi", "Holat", "Sotuv ID"],
            [[g.visited_at, g.price_name, float(g.amount or 0),
              fguests.PAYMENT_LABELS.get(g.payment_type, g.payment_type), g.name or "", g.phone or "",
              g.note or "", g.sold_by_name or "", g.checked_out_at or "",
              "Bekor qilingan: " + (g.cancel_reason or "") if g.is_cancelled else "To'langan", g.sale_id or ""]
             for g in rows])
    options = await fguests.prices(session)
    shift = await fsvc.current_shift(session, getattr(user, "branch_id", None) or None)
    terminals = (await session.execute(
        select(FitnessTerminal).where(FitnessTerminal.is_active.is_(True)).order_by(FitnessTerminal.id)
    )).scalars().all()
    await session.commit()
    photo_ok = role_value(user) in event_photos.VIEW_ROLES
    items = [guest_row(g, photo_ok=photo_ok, auto_hours=rules.auto_checkout_hours, now=now) for g in rows]
    from apps.fitness import pos as fitpos

    return _ctx(request, user, "fitness/guests.html", items=items, stats=stats, day=chosen,
                is_today=chosen == now.date(), prev_day=chosen - timedelta(days=1),
                next_day=chosen + timedelta(days=1), prices=options, shift=shift,
                payment_labels=fguests.PAYMENT_LABELS, photo_ok=photo_ok,
                door_terminals=[t for t in terminals if passage.normalize_direction(t.direction) != passage.OUT],
                can_cancel=fitpos.is_director(role_value(user)), fmt=_fmt)


# --------------------------------------------------------------------------- amallar (JSON)


@router.post("/sell")
async def guest_sell(request: Request, user: User = Depends(fitness_app),
                     session: AsyncSession = Depends(get_async_session)):
    """Bir martalik tashrifni sotish — sotuv ochiq smenada, pul smena kassasida."""
    if not can_write(user, "fitness"):
        return _err("Ruxsat yo'q", "FORBIDDEN", 403)
    data = await _body(request)
    try:
        guest = await fguests.sell(session, user=user, price_index=data.get("price_index", 0),
                                   payment=str(data.get("payment") or ""), name=str(data.get("name") or ""),
                                   phone=str(data.get("phone") or ""), note=str(data.get("note") or ""))
        await session.commit()
    except fguests.GuestError as e:
        await session.rollback()
        return _err(e.message, e.code, e.status)
    except Exception as exc:  # noqa: BLE001 — sotuv yo'lidagi biznes xatosi odam tilida ko'rinsin
        await session.rollback()
        from apps.base.errors import explain
        message = (explain(getattr(exc, "detail", None), getattr(exc, "status_code", 400))[0]
                   if hasattr(exc, "detail") else str(exc))
        log.warning("bir martalik sotuv: %s", exc)
        return _err(str(message)[:200], "SELL_FAILED", 409)
    rules = await fsvc.rules_for(session)
    row = guest_row(guest, photo_ok=role_value(user) in event_photos.VIEW_ROLES,
                    auto_hours=rules.auto_checkout_hours, now=datetime.now())
    await session.commit()
    return JSONResponse({"ok": True, "guest": row,
                         "message": f"Qabul qilindi: {row['price_name']} — {row['amount_text']} so'm ({row['payment']})"})


@router.post("/prices")
async def guest_prices(request: Request, user: User = Depends(fitness_app),
                       session: AsyncSession = Depends(get_async_session)):
    """Narxlar ro'yxati (ko'pi bilan 8 ta). Kassir summani o'zi yozmaydi — faqat shu ro'yxatdan tanlaydi."""
    if not can_write(user, "fitness"):
        return _err("Ruxsat yo'q", "FORBIDDEN", 403)
    data = await _body(request)
    items = data.get("prices") if isinstance(data.get("prices"), list) else []
    clean = await fguests.save_prices(session, items)
    await session.commit()
    return JSONResponse({"ok": True, "prices": clean,
                         "message": "Narxlar saqlandi" if clean else "Narxlar olib tashlandi — sotuv yopildi"})


async def _guest(session: AsyncSession, guest_id: int) -> FitnessGuestVisit | None:
    return (await session.execute(
        select(FitnessGuestVisit).where(FitnessGuestVisit.id == guest_id))).scalar_one_or_none()


@router.post("/{guest_id}/checkout")
async def guest_checkout(guest_id: int, user: User = Depends(fitness_app),
                         session: AsyncSession = Depends(get_async_session)):
    if not can_write(user, "fitness"):
        return _err("Ruxsat yo'q", "FORBIDDEN", 403)
    guest = await _guest(session, guest_id)
    if guest is None:
        return _err("Tashrif topilmadi", "NOT_FOUND", 404)
    try:
        fguests.checkout(guest)
    except fguests.GuestError as e:
        return _err(e.message, e.code, e.status)
    await session.commit()
    return JSONResponse({"ok": True, "message": "Mehmon chiqib ketdi"})


@router.post("/{guest_id}/cancel")
async def guest_cancel(guest_id: int, request: Request, user: User = Depends(fitness_app),
                       session: AsyncSession = Depends(get_async_session)):
    if not can_write(user, "fitness"):
        return _err("Ruxsat yo'q", "FORBIDDEN", 403)
    guest = await _guest(session, guest_id)
    if guest is None:
        return _err("Tashrif topilmadi", "NOT_FOUND", 404)
    try:
        await fguests.cancel(session, guest, user=user, reason=str((await _body(request)).get("reason") or ""))
        await session.commit()
    except fguests.GuestError as e:
        await session.rollback()
        return _err(e.message, e.code, e.status)
    except Exception as exc:  # noqa: BLE001
        await session.rollback()
        log.warning("bir martalik bekor qilish: %s", exc)
        return _err(str(getattr(exc, "detail", exc))[:200], "CANCEL_FAILED", 409)
    return JSONResponse({"ok": True, "message": "Bekor qilindi — pul qaytarildi (sotuv storno)"})


@router.get("/{guest_id}/photos")
async def guest_photo_choices(guest_id: int, user: User = Depends(fitness_app),
                              session: AsyncSession = Depends(get_async_session)):
    if role_value(user) not in event_photos.VIEW_ROLES:
        return _err("Suratni faqat administrator va menejer ko'radi", "FORBIDDEN", 403)
    guest = await _guest(session, guest_id)
    if guest is None:
        return _err("Tashrif topilmadi", "NOT_FOUND", 404)
    return JSONResponse({"ok": True, "current": guest.terminal_event_id,
                         "items": await fguests.photo_choices(session, guest)})


@router.post("/{guest_id}/photo")
async def guest_photo_link(guest_id: int, request: Request, user: User = Depends(fitness_app),
                           session: AsyncSession = Depends(get_async_session)):
    if role_value(user) not in event_photos.VIEW_ROLES or not can_write(user, "fitness"):
        return _err("Suratni faqat administrator va menejer tanlaydi", "FORBIDDEN", 403)
    guest = await _guest(session, guest_id)
    if guest is None:
        return _err("Tashrif topilmadi", "NOT_FOUND", 404)
    raw = (await _body(request)).get("event_id")
    try:
        await fguests.link_photo(session, guest, int(raw) if str(raw or "").isdigit() else None)
    except fguests.GuestError as e:
        await session.rollback()
        return _err(e.message, e.code, e.status)
    await session.commit()
    return JSONResponse({"ok": True, "event_id": guest.terminal_event_id})


@router.post("/{guest_id}/door")
async def guest_door(guest_id: int, request: Request, user: User = Depends(fitness_app),
                     session: AsyncSession = Depends(get_async_session),
                     control: AsyncSession = Depends(get_control_session)):
    """Mehmon uchun eshikni masofadan ochish (mehmon terminalda yo'q — uni kiritish shu). Sabab o'zi yoziladi."""
    from apps.retail_admin.fitness_terminal_pages import _command, _no_bridge

    if not can_write(user, "fitness"):
        return _err("Ruxsat yo'q", "FORBIDDEN", 403)
    guest = await _guest(session, guest_id)
    if guest is None:
        return _err("Tashrif topilmadi", "NOT_FOUND", 404)
    why = fguests.may_open_door(guest)
    if why:
        return _err(why, "DOOR_NOT_ALLOWED", 409)
    serial = str((await _body(request)).get("serial") or "")
    query = select(FitnessTerminal).where(FitnessTerminal.is_active.is_(True))
    query = query.where(FitnessTerminal.serial == serial) if serial else query.order_by(FitnessTerminal.id)
    terminal = (await session.execute(query.limit(1))).scalar_one_or_none()
    if terminal is None:
        return _err("Yuz terminali topilmadi", "TERMINAL_NOT_FOUND", 404)
    reason = f"Bir martalik mijoz #{guest.id} ({guest.price_name}, to'lov {guest.visited_at:%H:%M})"
    cmd = await _command(control, terminal.bridge_id, "OPEN_DOOR", {"serial": terminal.serial, "reason": reason},
                         user)
    if cmd is None:
        return _no_bridge()
    guest.door_opened_at = datetime.now()
    await control.commit()
    await session.commit()
    log.warning("eshik masofadan ochildi (mehmon): terminal %s, kim: %s, sabab: %s", terminal.serial,
                user.username, reason)
    return JSONResponse({"ok": True, "request_id": cmd.request_id, "message": "Eshik ochilmoqda…"})

