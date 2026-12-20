"""Retail admin — Oshxona v2 sahifalari: qavatlar va bronlar, oshxona bo'limlari va taom sozlamalari, oshxona kuni
(porsiya ledgeri), davomat (GPS), chop (print agent, printerlar, yo'nalish, joblar), v2 buyurtmani yakunlash.

O'qish — bevosita bazadan (tanlangan filial bo'yicha, bo'lim ruxsati `kitchen`); yozish — **v2 API funksiyalari
orqali** (`apps/kitchen/v2/routes_*`): idempotency, `expected_version`, ruxsat va hodisalar (outbox) API bilan bir xil,
mantiq takrorlanmaydi. Admin foydalanuvchi v2 roli bilan ishlaydi (ADMIN/CEO/SUPERADMIN → OWNER, MANAGER → MANAGER),
shuning uchun API ruxsati yetmasa (masalan, bo'lim yaratish — faqat egasi) xato xabari ko'rsatiladi.
Navigatsiyada bo'lim faqat oshxona kompaniyasida; sahifalar ichida tablar (`_kitchen_tabs.html`).
"""
from __future__ import annotations

import inspect
import json
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Optional

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request as StarletteRequest

from apps.branch.models import Branch
from apps.kitchen.models import KitchenHall, KitchenOrder, KitchenTable
from apps.kitchen.v2 import days as D
from apps.kitchen.v2 import errors as E
from apps.kitchen.v2 import places as P
from apps.kitchen.v2.models import (
    KitchenAttendanceSession, KitchenDay, KitchenDayBalance, KitchenDayMovement, KitchenFloor, KitchenPrintAgent,
    KitchenPrintJob, KitchenPrintPairingCode, KitchenPrintRoute, KitchenPrinter, KitchenProductSetting, KitchenReservation,
    KitchenStation, KitchenStationMember,
)
from apps.kitchen.v2.transport import iso, now_utc, q3, tz
from apps.product.models import Product
from apps.retail_admin.di import can_write, get_admin_user, is_superadmin
from apps.retail_admin.routes import READONLY_ERR, _branches_for, _redirect, _render
from apps.user.models import User, UserType
from config import tenancy
from config.database import get_async_session

router = APIRouter(prefix="/retail-admin", tags=["Retail Admin"], include_in_schema=False)

MOVEMENT_LABELS = {"RECEIPT": "kirim", "ADJUSTMENT": "tuzatish", "RESERVE": "rezerv", "RELEASE": "bo'shatish", "CONSUME": "berildi",
                   "RESTOCK": "qaytdi", "WASTE": "chiqindi", "WRITE_OFF": "hisobdan chiqdi", "CARRY_OUT": "keyingi kunga",
                   "CARRY_IN": "oldingi kundan"}
JOB_LABELS = {"PENDING": "navbatda", "LEASED": "olingan", "SENDING": "yuborilmoqda", "SENT": "chop etildi", "FAILED": "xato",
              "UNKNOWN": "noaniq", "BLOCKED": "to'xtatilgan"}
ATT_LABELS = {"OPEN": "ishda", "CLOSED": "yakunlangan", "CORRECTED": "tuzatilgan"}
RES_LABELS = {"CONFIRMED": "tasdiqlangan", "SEATED": "o'tirgan", "CANCELLED": "bekor"}
FIN_LABELS = {"UNPAID": "to'lanmagan", "PAID": "to'langan", "CANCELLED": "bekor"}
KIT_LABELS = {"PENDING": "kutilmoqda", "IN_PROGRESS": "tayyorlanmoqda", "READY": "tayyor", "COMPLETED": "tugadi", "CANCELLED": "bekor"}
OCC_LABELS = {"OCCUPIED": "band", "RELEASED": "bo'shatilgan", "NOT_APPLICABLE": "stolsiz"}
PLACE_LABELS = {"TABLE": "stol", "ROOM": "xona", "SUPA": "so'ri"}


# ---------- v2 API ko'prigi ----------
def _api_request(path: str) -> StarletteRequest:
    """v2 route funksiyasi uchun sun'iy so'rov: Idempotency-Key har admin yuborishida yangi."""
    scope = {"type": "http", "http_version": "1.1", "method": "POST", "scheme": "http", "server": ("admin", 80),
             "client": ("127.0.0.1", 0), "root_path": "", "path": path, "raw_path": path.encode(), "query_string": b"",
             "headers": [(b"host", b"admin"), (b"idempotency-key", f"adm-{uuid.uuid4()}".encode())]}
    return StarletteRequest(scope)


_UNSET = object()


def _fmt_error(e: E.V2Error) -> str:
    extra = ""
    if e.code == "VERSION_CONFLICT":
        extra = " — sahifani yangilab qayta urinib ko'ring"
    elif e.details:
        extra = " (" + ", ".join(f"{k}: {v}" for k, v in list(e.details.items())[:3]) + ")"
    return f"{e.message}{extra} [{e.code}]"


def _fmt_validation(e: ValidationError) -> str:
    parts = []
    for err in e.errors()[:3]:
        loc = ".".join(str(x) for x in err.get("loc", ()) if x != "body")
        parts.append(f"{loc}: {err.get('msg')}" if loc else str(err.get("msg")))
    return "Maydonlar noto'g'ri — " + "; ".join(parts)


async def _v2(fn, session: AsyncSession, user: User, *path_args, body: Any = None, branch_id: Any = _UNSET) -> tuple[Any, Optional[str]]:
    """v2 route funksiyasini admin nomidan chaqiradi. Natija (payload, xato matni)."""
    params = inspect.signature(fn).parameters
    args = list(path_args)
    if "body" in params:
        args.append(body)
    if "request" in params:
        args.append(_api_request(f"/retail-admin/kitchen/{fn.__name__}"))
    kw: dict[str, Any] = {"session": session, "user": user}
    if branch_id is not _UNSET and "branch_id" in params:
        kw["branch_id"] = branch_id
    try:
        resp = await fn(*args, **kw)
    except E.V2Error as e:
        return None, _fmt_error(e)
    except HTTPException as e:
        return None, str(e.detail)
    except ValidationError as e:
        return None, _fmt_validation(e)
    if isinstance(resp, Response):
        if resp.status_code == 204 or not resp.body:
            return {}, None
        return json.loads(resp.body), None
    return resp, None


def _model(cls, **fields) -> tuple[Any, Optional[str]]:
    """Pydantic sxemani formadan yig'adi; xato — o'zbekcha matn."""
    try:
        return cls(**fields), None
    except ValidationError as e:
        return None, _fmt_validation(e)


def _int(raw: Optional[str]) -> Optional[int]:
    raw = (raw or "").strip()
    return int(raw) if raw.lstrip("-").isdigit() else None


def _dec(raw: Optional[str]) -> Optional[str]:
    raw = (raw or "").strip().replace(",", ".").replace(" ", "")
    try:
        Decimal(raw)
        return raw
    except (InvalidOperation, ValueError):
        return None


def _dt_local(raw: Optional[str]) -> Optional[datetime]:
    """`datetime-local` (YYYY-MM-DDTHH:MM) → filial vaqti (aware)."""
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return dt.replace(tzinfo=tz()) if dt.tzinfo is None else dt


def _local(dt: Optional[datetime]) -> str:
    if dt is None:
        return "—"
    if dt.tzinfo is None:
        return dt.strftime("%d.%m %H:%M")
    return dt.astimezone(tz()).strftime("%d.%m %H:%M")


def _hms(seconds: Optional[int]) -> str:
    if seconds is None:
        return "—"
    h, m = divmod(int(seconds) // 60, 60)
    return f"{h} s {m:02d} d"


# ---------- filial konteksti ----------
async def _branch_ctx(session: AsyncSession, user: User, request: Request, form_branch: Optional[str] = None) -> tuple[Optional[int], list[Branch]]:
    """Tanlangan filial: `?branch=` → xodimning o'z filiali → birinchi filial."""
    branches = list(await _branches_for(session, user))
    raw = form_branch if form_branch is not None else request.query_params.get("branch", "")
    ids = {b.id for b in branches}
    own = getattr(user, "branch_id", None)
    if raw and raw.isdigit() and int(raw) in ids:
        return int(raw), branches
    if own is not None and own in ids:
        return own, branches
    return (branches[0].id if branches else None), branches


def _q(bid: Optional[int], **extra) -> str:
    parts = [f"branch={bid}"] if bid is not None else []
    parts += [f"{k}={v}" for k, v in extra.items() if v not in (None, "")]
    return ("?" + "&".join(parts)) if parts else ""


async def _user_names(session: AsyncSession, ids) -> dict[int, str]:
    ids = {i for i in ids if i is not None}
    if not ids:
        return {}
    rows = (await session.execute(select(User.id, User.username, User.first_name, User.last_name).where(User.id.in_(ids)))).all()
    return {r.id: (" ".join(p for p in (r.first_name, r.last_name) if p).strip() or r.username) for r in rows}


def _names(users) -> dict[int, str]:
    return {u.id: (" ".join(p for p in (u.first_name, u.last_name) if p).strip() or u.username) for u in users}


# ================= Bo'limlar va taom sozlamalari =================
@router.get("/kitchen/stations", response_class=HTMLResponse)
async def stations_page(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    bid, branches = await _branch_ctx(session, user, request)
    q = (request.query_params.get("q") or "").strip()
    stations, members_by, cooks, rows = [], {}, [], []
    if bid is not None:
        stations = (await session.execute(select(KitchenStation).where(KitchenStation.branch_id == bid, KitchenStation.deleted_at.is_(None))
                                          .order_by(KitchenStation.name))).scalars().all()
        if stations:
            mrows = (await session.execute(select(KitchenStationMember).where(KitchenStationMember.station_id.in_([s.id for s in stations])))).scalars().all()
            names = await _user_names(session, [m.user_id for m in mrows])
            for m in mrows:
                members_by.setdefault(m.station_id, []).append({"id": m.user_id, "name": names.get(m.user_id, f"#{m.user_id}")})
        cq = select(User).where(User.user_type == UserType.COOK, User.branch_id == bid, User.deleted_at.is_(None))
        cooks = (await session.execute(cq.order_by(User.first_name, User.username))).scalars().all()
        settings = {s.product_id: s for s in (await session.execute(select(KitchenProductSetting).where(KitchenProductSetting.branch_id == bid))).scalars().all()}
        pq = select(Product).where(Product.deleted_at.is_(None), Product.is_active.is_(True))
        if q:
            pq = pq.where(Product.name.ilike(f"%{q}%"))
        else:
            pq = pq.where(Product.id.in_(list(settings)) if settings else Product.id.in_([-1]))
        products = (await session.execute(pq.order_by(Product.name).limit(300))).scalars().all()
        rows = [{"p": p, "s": settings.get(p.id)} for p in products]
    station_names = {s.id: s.name for s in stations}
    return _render(request, "kitchen_stations.html", user, bid=bid, branches=branches, stations=stations, members_by=members_by,
                   cooks=cooks, cook_names=_names(cooks), rows=rows, q=q, station_names=station_names, qs=_q(bid))


@router.post("/kitchen/stations/create")
async def station_create(name: str = Form(...), branch: str = Form(""), session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    from apps.kitchen.v2.routes_stations import create_station
    from apps.kitchen.v2.schemas import StationIn

    bid = _int(branch)
    back = "/kitchen/stations" + _q(bid)
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    body, err = _model(StationIn, branch_id=bid, name=name.strip())
    if err:
        return _redirect(back, err=err)
    _, err = await _v2(create_station, session, user, body=body)
    return _redirect(back, msg=f"Bo'lim «{name.strip()}» yaratildi" if not err else None, err=err)


@router.post("/kitchen/stations/{station_id}/update")
async def station_update(station_id: int, name: str = Form(""), is_active: str = Form(""), expected_version: str = Form("0"), branch: str = Form(""),
                         session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    from apps.kitchen.v2.routes_stations import patch_station
    from apps.kitchen.v2.schemas import StationPatch

    bid = _int(branch)
    back = "/kitchen/stations" + _q(bid)
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    fields = {"expected_version": _int(expected_version) or 0}
    if name.strip():
        fields["name"] = name.strip()
    if is_active in ("0", "1"):
        fields["is_active"] = is_active == "1"
    body, err = _model(StationPatch, **fields)
    if err:
        return _redirect(back, err=err)
    _, err = await _v2(patch_station, session, user, station_id, body=body, branch_id=bid)
    return _redirect(back, msg="Saqlandi" if not err else None, err=err)


@router.post("/kitchen/stations/{station_id}/members")
async def station_members(station_id: int, request: Request, expected_version: str = Form("1"), branch: str = Form(""),
                          session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    from apps.kitchen.v2.routes_stations import put_members
    from apps.kitchen.v2.schemas import MembersPut

    bid = _int(branch)
    back = "/kitchen/stations" + _q(bid)
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    form = await request.form()
    ids = [int(v) for v in form.getlist("user_ids") if str(v).isdigit()]
    body, err = _model(MembersPut, expected_version=_int(expected_version) or 0, user_ids=ids)
    if err:
        return _redirect(back, err=err)
    _, err = await _v2(put_members, session, user, station_id, body=body, branch_id=bid)
    return _redirect(back, msg=f"A'zolar saqlandi ({len(ids)} oshpaz)" if not err else None, err=err)


@router.post("/kitchen/stations/products/{product_id}/settings")
async def product_setting_save(product_id: int, station_id: str = Form(""), qty_step: str = Form("1"), availability_mode: str = Form("ON_DEMAND"),
                               returnable_to_stock: str = Form(""), expected_version: str = Form("0"), branch: str = Form(""), q: str = Form(""),
                               session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    from apps.kitchen.v2.routes_stations import put_product_settings
    from apps.kitchen.v2.schemas import ProductSettingPut

    bid = _int(branch)
    back = "/kitchen/stations" + _q(bid, q=q)
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    step = _dec(qty_step)
    if step is None:
        return _redirect(back, err="Qadam son bo'lsin (masalan 1 yoki 0.5)")
    body, err = _model(ProductSettingPut, branch_id=bid, expected_version=_int(expected_version) or 0, station_id=_int(station_id),
                       qty_step=step, availability_mode=availability_mode, returnable_to_stock=bool(returnable_to_stock))
    if err:
        return _redirect(back, err=err)
    _, err = await _v2(put_product_settings, session, user, product_id, body=body)
    return _redirect(back, msg="Taom sozlamasi saqlandi" if not err else None, err=err)


# ================= Oshxona kuni =================
@router.get("/kitchen/days", response_class=HTMLResponse)
async def days_page(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    bid, branches = await _branch_ctx(session, user, request)
    day = None
    days: list[KitchenDay] = []
    balances, movements, preview, stations, products = [], [], None, [], []
    if bid is not None:
        days = (await session.execute(select(KitchenDay).where(KitchenDay.branch_id == bid, KitchenDay.deleted_at.is_(None))
                                      .order_by(KitchenDay.business_date.desc()).limit(30))).scalars().all()
        wanted = _int(request.query_params.get("day_id"))
        if wanted is not None:
            day = next((d for d in days if d.id == wanted), None)
        if day is None:
            day = next((d for d in days if d.status == "OPEN"), None)
        if day is None and wanted is None:          # ochiq kun yo'q — bugungi (yopilgan) kun: «qayta ochish» ko'rinsin
            day = next((d for d in days if d.business_date == date.today()), None)
        stations = (await session.execute(select(KitchenStation).where(KitchenStation.branch_id == bid, KitchenStation.deleted_at.is_(None),
                                                                        KitchenStation.is_active.is_(True)).order_by(KitchenStation.name))).scalars().all()
        settings = {s.product_id: s for s in (await session.execute(select(KitchenProductSetting).where(KitchenProductSetting.branch_id == bid))).scalars().all()}
        pids = set(settings)
        if day is not None:
            bals = (await session.execute(select(KitchenDayBalance).where(KitchenDayBalance.day_id == day.id).order_by(KitchenDayBalance.product_id))).scalars().all()
            pids |= {b.product_id for b in bals}
            mv = (await session.execute(select(KitchenDayMovement).where(KitchenDayMovement.day_id == day.id).order_by(KitchenDayMovement.id.desc()).limit(150))).scalars().all()
            pids |= {m.product_id for m in mv}
        pnames = {}
        if pids:
            pnames = dict((await session.execute(select(Product.id, Product.name).where(Product.id.in_(pids)))).all())
        snames = {s.id: s.name for s in stations}
        if day is not None:
            for b in bals:
                st = settings.get(b.product_id)
                balances.append({"b": b, "name": pnames.get(b.product_id, f"#{b.product_id}"), "mode": st.availability_mode if st else "ON_DEMAND",
                                 "station": snames.get(b.station_id, "—") if b.station_id else "—", "available": q3(b.available),
                                 "step": q3(st.qty_step) if st else Decimal("1")})
            unames = await _user_names(session, [m.actor_id for m in mv])
            movements = [{"m": m, "name": pnames.get(m.product_id, f"#{m.product_id}"), "actor": unames.get(m.actor_id, "—"),
                          "label": MOVEMENT_LABELS.get(m.type, m.type), "at": _local(m.at)} for m in mv]
            if day.status == "OPEN":
                pv = await D.close_preview(session, None, day)
                for w in pv["write_off"]:
                    w["name"] = pnames.get(w["product_id"], f"#{w['product_id']}")
                for b in pv["blockers"]:
                    if "product_id" in b:
                        b["name"] = pnames.get(b["product_id"], f"#{b['product_id']}")
                preview = pv
        # Kirim uchun taomlar: sozlamasi bor (FINITE birinchi) taomlar
        prow = (await session.execute(select(Product.id, Product.name).where(Product.id.in_(list(settings)) if settings else Product.id.in_([-1])).order_by(Product.name))).all()
        products = [{"id": p.id, "name": p.name, "mode": settings[p.id].availability_mode, "station_id": settings[p.id].station_id} for p in prow]
    return _render(request, "kitchen_days.html", user, bid=bid, branches=branches, day=day, days=days, balances=balances, movements=movements,
                   preview=preview, stations=stations, products=products, today=date.today().isoformat(), qs=_q(bid),
                   fmt_local=_local, iso=iso)


@router.post("/kitchen/days/open")
async def day_open(business_date: str = Form(""), branch: str = Form(""), session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    from apps.kitchen.v2.routes_days import open_day
    from apps.kitchen.v2.schemas import DayOpenIn

    bid = _int(branch)
    back = "/kitchen/days" + _q(bid)
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    try:
        bd = date.fromisoformat(business_date) if business_date else date.today()
    except ValueError:
        return _redirect(back, err="Sana noto'g'ri")
    body, err = _model(DayOpenIn, branch_id=bid, business_date=bd)
    if err:
        return _redirect(back, err=err)
    _, err = await _v2(open_day, session, user, body=body)
    return _redirect(back, msg=f"Oshxona kuni {bd.isoformat()} ochildi" if not err else None, err=err)


async def _ledger_post(kind: str, day_id: int, product_id: str, station_id: str, amount: str, reason: str, expected_version: str, branch: str,
                       session: AsyncSession, user: User):
    from apps.kitchen.v2.routes_days import adjustment, receipt
    from apps.kitchen.v2.schemas import AdjustmentIn, ReceiptIn

    bid = _int(branch)
    back = "/kitchen/days" + _q(bid, day_id=day_id)
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    val = _dec(amount)
    if val is None or _int(product_id) is None:
        return _redirect(back, err="Taom va miqdor to'g'ri bo'lsin")
    common = {"product_id": _int(product_id), "station_id": _int(station_id), "reason": (reason.strip() or ("Kirim" if kind == "receipt" else "Tuzatish")),
              "expected_version": _int(expected_version) or 0}
    if kind == "receipt":
        body, err = _model(ReceiptIn, quantity=val, **common)
        fn = receipt
    else:
        body, err = _model(AdjustmentIn, delta=val, **common)
        fn = adjustment
    if err:
        return _redirect(back, err=err)
    res, err = await _v2(fn, session, user, day_id, body=body, branch_id=bid)
    if err:
        return _redirect(back, err=err)
    av = res["availability"]
    return _redirect(back, msg=f"{MOVEMENT_LABELS[res['movement']['type']].capitalize()} yozildi — mavjud: {av['available'] if av['available'] is not None else 'cheklanmagan'}")


@router.post("/kitchen/days/{day_id}/receipt")
async def day_receipt(day_id: int, product_id: str = Form(""), station_id: str = Form(""), quantity: str = Form(""), reason: str = Form(""),
                      expected_version: str = Form("0"), branch: str = Form(""), session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    return await _ledger_post("receipt", day_id, product_id, station_id, quantity, reason, expected_version, branch, session, user)


@router.post("/kitchen/days/{day_id}/adjust")
async def day_adjust(day_id: int, product_id: str = Form(""), station_id: str = Form(""), delta: str = Form(""), reason: str = Form(""),
                     expected_version: str = Form("0"), branch: str = Form(""), session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    return await _ledger_post("adjust", day_id, product_id, station_id, delta, reason, expected_version, branch, session, user)


@router.post("/kitchen/days/{day_id}/close")
async def day_close(day_id: int, reason: str = Form(""), confirm_write_off: str = Form(""), expected_version: str = Form("1"), branch: str = Form(""),
                    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    from apps.kitchen.v2.routes_days import close_day
    from apps.kitchen.v2.schemas import DayCloseIn

    bid = _int(branch)
    back = "/kitchen/days" + _q(bid, day_id=day_id)
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    body, err = _model(DayCloseIn, expected_version=_int(expected_version) or 0, reason=reason.strip() or "Kun yakuni", confirm_write_off=bool(confirm_write_off))
    if err:
        return _redirect(back, err=err)
    res, err = await _v2(close_day, session, user, day_id, body=body, branch_id=bid)
    if err:
        return _redirect(back, err=err)
    n = len(res.get("write_off") or [])
    return _redirect("/kitchen/days" + _q(bid), msg=f"Kun yopildi" + (f" — {n} taom qoldig'i hisobdan chiqarildi" if n else ""))


@router.post("/kitchen/days/{day_id}/reopen")
async def day_reopen(day_id: int, reason: str = Form(""), expected_version: str = Form("0"), branch: str = Form(""),
                     session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Xato yopilgan kunni o'sha sanada qayta ochish (CR6) — v2 `reopen_day` orqali (faqat bugungi sana, ledgerga tegmaydi)."""
    from apps.kitchen.v2.routes_days import reopen_day
    from apps.kitchen.v2.schemas import DayReopenIn

    bid = _int(branch)
    back = "/kitchen/days" + _q(bid, day_id=day_id)
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    body, err = _model(DayReopenIn, expected_version=_int(expected_version) or 0, reason=reason.strip())
    if err:
        return _redirect(back, err="Sababini yozing" if not reason.strip() else err)
    _, err = await _v2(reopen_day, session, user, day_id, body=body, branch_id=bid)
    return _redirect(back, msg="Kun qayta ochildi — miqdorlar va tarix o'zgarmagan" if not err else None, err=err)


# ================= Qavatlar va bronlar =================
@router.get("/kitchen/floors", response_class=HTMLResponse)
async def floors_page(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Qavatlar — xonalarni (zallarni) guruhlash; filial bo'yicha, `branch` bo'sh — hammasi."""
    from sqlalchemy import func

    branches = list(await _branches_for(session, user))
    branch_filter = request.query_params.get("branch", "")
    floors = await floors_for(session, [b.id for b in branches])
    if branch_filter.isdigit():
        floors = [f for f in floors if f.branch_id == int(branch_filter)]
    halls_by: dict[int, int] = {}
    tables_by: dict[int, int] = {}
    if floors:
        ids = [f.id for f in floors]
        for fid, n in (await session.execute(select(KitchenHall.floor_id, func.count(KitchenHall.id)).where(KitchenHall.floor_id.in_(ids), KitchenHall.deleted_at.is_(None))
                                             .group_by(KitchenHall.floor_id))).all():
            halls_by[fid] = int(n)
        for fid, n in (await session.execute(select(KitchenHall.floor_id, func.count(KitchenTable.id)).join(KitchenTable, KitchenTable.hall_id == KitchenHall.id)
                                             .where(KitchenHall.floor_id.in_(ids), KitchenHall.deleted_at.is_(None), KitchenTable.deleted_at.is_(None))
                                             .group_by(KitchenHall.floor_id))).all():
            tables_by[fid] = int(n)
    branch_names = {b.id: b.name for b in branches}
    own = getattr(user, "branch_id", None)
    default_branch = int(branch_filter) if branch_filter.isdigit() else (own if own in branch_names else (branches[0].id if branches else None))
    return _render(request, "kitchen_floors.html", user, floors=floors, branches=branches, branch_names=branch_names, branch_filter=branch_filter,
                   halls_by=halls_by, tables_by=tables_by, default_branch=default_branch)


@router.post("/kitchen/floors/create")
async def floor_create(name: str = Form(...), sort_order: str = Form("0"), branch: str = Form(""), session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    from apps.kitchen.v2.routes_places import create_floor
    from apps.kitchen.v2.schemas import FloorIn

    bid = _int(branch)
    back = "/kitchen/floors" + _q(bid)
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    body, err = _model(FloorIn, branch_id=bid, name=name.strip(), sort_order=_int(sort_order) or 0)
    if err:
        return _redirect(back, err=err)
    _, err = await _v2(create_floor, session, user, body=body)
    return _redirect(back, msg=f"Qavat «{name.strip()}» qo'shildi" if not err else None, err=err)


@router.post("/kitchen/floors/{floor_id}/update")
async def floor_update(floor_id: int, name: str = Form(""), sort_order: str = Form(""), is_active: str = Form(""), expected_version: str = Form("1"), branch: str = Form(""),
                       session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    from apps.kitchen.v2.routes_places import patch_floor
    from apps.kitchen.v2.schemas import FloorPatch

    bid = _int(branch)
    back = "/kitchen/floors" + _q(bid)
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    fields: dict[str, Any] = {"expected_version": _int(expected_version) or 0}
    if name.strip():
        fields["name"] = name.strip()
    if sort_order.strip().isdigit():
        fields["sort_order"] = int(sort_order)
    if is_active in ("0", "1"):
        fields["is_active"] = is_active == "1"
    body, err = _model(FloorPatch, **fields)
    if err:
        return _redirect(back, err=err)
    _, err = await _v2(patch_floor, session, user, floor_id, body=body, branch_id=bid)
    return _redirect(back, msg="Saqlandi" if not err else None, err=err)


@router.get("/kitchen/reservations", response_class=HTMLResponse)
async def reservations_page(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    bid, branches = await _branch_ctx(session, user, request)
    qp = request.query_params
    try:
        day = date.fromisoformat(qp.get("date")) if qp.get("date") else date.today()
    except ValueError:
        day = date.today()
    status = (qp.get("status") or "ACTIVE").upper()
    rows, places = [], []
    if bid is not None:
        z = tz()
        lo = datetime.combine(day, datetime.min.time(), tzinfo=z)
        hi = lo + timedelta(days=1)
        rq = P.reservations_q(bid).where(KitchenReservation.starts_at >= lo, KitchenReservation.starts_at < hi)
        if status == "ACTIVE":
            rq = rq.where(KitchenReservation.status.in_(("CONFIRMED", "SEATED")))
        elif status in RES_LABELS:
            rq = rq.where(KitchenReservation.status == status)
        res = (await session.execute(rq.order_by(KitchenReservation.starts_at))).scalars().all()
        prow = (await session.execute(P.places_q(bid).add_columns(KitchenHall).order_by(KitchenHall.sort_order, KitchenHall.name, KitchenTable.sort_order, KitchenTable.name))).all()
        places = [{"t": r[0], "hall": r[1]} for r in prow]
        pname = {p["t"].id: f"{p['t'].name} · {p['hall'].name}" for p in places}
        unames = await _user_names(session, [r.created_by for r in res])
        rows = [{"r": r, "place": pname.get(r.place_id, f"#{r.place_id}"), "by": unames.get(r.created_by, "—"), "starts": _local(r.starts_at),
                 "ends": _local(r.estimated_ends_at), "overdue": r.status == "CONFIRMED" and r.estimated_ends_at <= now_utc()} for r in res]
    return _render(request, "kitchen_reservations.html", user, bid=bid, branches=branches, rows=rows, places=places, day=day.isoformat(),
                   status=status, res_labels=RES_LABELS, place_labels=PLACE_LABELS, qs=_q(bid, date=day.isoformat(), status=status))


@router.post("/kitchen/reservations/create")
async def reservation_create(place_id: str = Form(""), customer_name: str = Form(""), phone: str = Form(""), guests: str = Form("2"), starts_at: str = Form(""),
                             duration_min: str = Form("120"), note: str = Form(""), branch: str = Form(""),
                             session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    from apps.kitchen.v2.routes_places import create_reservation
    from apps.kitchen.v2.schemas import ReservationIn

    bid = _int(branch)
    start = _dt_local(starts_at)
    back = "/kitchen/reservations" + _q(bid, date=start.date().isoformat() if start else None)
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    if start is None:
        return _redirect(back, err="Boshlanish vaqtini kiriting")
    mins = _int(duration_min) or 120
    body, err = _model(ReservationIn, place_id=_int(place_id), customer_name=customer_name.strip(), phone=phone.strip() or None, guests=_int(guests) or 1,
                       starts_at=start, estimated_ends_at=start + timedelta(minutes=max(15, mins)), note=note.strip() or None)
    if err:
        return _redirect(back, err=err)
    _, err = await _v2(create_reservation, session, user, body=body, branch_id=bid)
    return _redirect(back, msg=f"Bron «{customer_name.strip()}» qo'shildi" if not err else None, err=err)


@router.post("/kitchen/reservations/{reservation_id}/cancel")
async def reservation_cancel(reservation_id: int, reason: str = Form(""), expected_version: str = Form("1"), branch: str = Form(""), date_: str = Form("", alias="date"),
                             session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    from apps.kitchen.v2.routes_places import cancel_reservation
    from apps.kitchen.v2.schemas import ReasonVersionIn

    bid = _int(branch)
    back = "/kitchen/reservations" + _q(bid, date=date_)
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    body, err = _model(ReasonVersionIn, expected_version=_int(expected_version) or 0, reason=reason.strip() or "Admin panel")
    if err:
        return _redirect(back, err=err)
    _, err = await _v2(cancel_reservation, session, user, reservation_id, body=body, branch_id=bid)
    return _redirect(back, msg="Bron bekor qilindi" if not err else None, err=err)


# ================= Davomat =================
@router.get("/kitchen/attendance", response_class=HTMLResponse)
async def attendance_page(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    from apps.kitchen.v2.routes_attendance import effective_policy

    bid, branches = await _branch_ctx(session, user, request)
    qp = request.query_params
    try:
        d_from = date.fromisoformat(qp.get("from")) if qp.get("from") else date.today() - timedelta(days=6)
        d_to = date.fromisoformat(qp.get("to")) if qp.get("to") else date.today()
    except ValueError:
        d_from, d_to = date.today() - timedelta(days=6), date.today()
    uid = _int(qp.get("user_id"))
    status = (qp.get("status") or "").upper()
    rows, staff, policy, policy_err = [], [], None, None
    if bid is not None:
        z = tz()
        lo = datetime.combine(d_from, datetime.min.time(), tzinfo=z)
        hi = datetime.combine(d_to + timedelta(days=1), datetime.min.time(), tzinfo=z)
        sq = select(KitchenAttendanceSession).where(KitchenAttendanceSession.branch_id == bid, KitchenAttendanceSession.started_at >= lo,
                                                    KitchenAttendanceSession.started_at < hi)
        if uid is not None:
            sq = sq.where(KitchenAttendanceSession.user_id == uid)
        if status in ATT_LABELS:
            sq = sq.where(KitchenAttendanceSession.status == status)
        sess = (await session.execute(sq.order_by(KitchenAttendanceSession.started_at.desc()).limit(500))).scalars().all()
        staff = (await session.execute(select(User).where(User.branch_id == bid, User.deleted_at.is_(None)).order_by(User.first_name, User.username))).scalars().all()
        names = _names(staff)
        names.update(await _user_names(session, [s.user_id for s in sess if s.user_id not in names]))
        for s in sess:
            st = s.effective_started_at or s.started_at
            en = s.effective_ended_at or s.ended_at
            rows.append({"s": s, "name": names.get(s.user_id, f"#{s.user_id}"), "started": _local(st), "ended": _local(en), "worked": _hms(s.worked_seconds),
                         "label": ATT_LABELS.get(s.status, s.status), "corrected": s.status == "CORRECTED",
                         "start_local": (st.astimezone(tz()).strftime("%Y-%m-%dT%H:%M") if st else ""),
                         "end_local": (en.astimezone(tz()).strftime("%Y-%m-%dT%H:%M") if en else datetime.now(tz()).strftime("%Y-%m-%dT%H:%M"))})
        try:
            policy = (await effective_policy(session, bid)).out()
        except E.V2Error as e:
            policy_err = e.message
    total_sec = sum((r["s"].worked_seconds or 0) for r in rows)
    return _render(request, "kitchen_attendance.html", user, bid=bid, branches=branches, rows=rows, staff=staff, staff_names=_names(staff), uid=uid,
                   status=status, d_from=d_from.isoformat(), d_to=d_to.isoformat(), policy=policy, policy_err=policy_err, att_labels=ATT_LABELS,
                   total_worked=_hms(total_sec), open_count=sum(1 for r in rows if r["s"].status == "OPEN"),
                   review_count=sum(1 for r in rows if r["s"].requires_review), can_set_policy=is_superadmin(user),
                   qs=_q(bid, **{"from": d_from.isoformat(), "to": d_to.isoformat()}))


@router.post("/kitchen/attendance/{session_id}/correct")
async def attendance_correct(session_id: int, started_at: str = Form(""), ended_at: str = Form(""), reason: str = Form(""), expected_version: str = Form("1"),
                             branch: str = Form(""), back_qs: str = Form(""), session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    from apps.kitchen.v2.routes_attendance import correct_session
    from apps.kitchen.v2.schemas import AttendanceCorrectionIn

    bid = _int(branch)
    back = "/kitchen/attendance" + (back_qs if back_qs.startswith("?") else _q(bid))
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    st, en = _dt_local(started_at), _dt_local(ended_at)
    if st is None or en is None:
        return _redirect(back, err="Boshlanish va tugash vaqtini kiriting")
    body, err = _model(AttendanceCorrectionIn, expected_version=_int(expected_version) or 0, started_at=st, ended_at=en, reason=reason.strip())
    if err:
        return _redirect(back, err=err)
    res, err = await _v2(correct_session, session, user, session_id, body=body, branch_id=bid)
    return _redirect(back, msg=f"Davomat tuzatildi — ishlangan {_hms(res.get('worked_seconds'))}" if not err else None, err=err)


@router.post("/kitchen/attendance/policy")
async def attendance_policy(latitude: str = Form(""), longitude: str = Form(""), radius_m: str = Form("150"), max_accuracy_m: str = Form("50"),
                            max_fix_age_seconds: str = Form("60"), max_future_skew_seconds: str = Form("5"), require_gps_at_end: str = Form(""),
                            expected_version: str = Form("0"), branch: str = Form(""), session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    from apps.kitchen.v2.routes_attendance import put_policy
    from apps.kitchen.v2.schemas import AttendancePolicyPut, GeofenceIn

    bid = _int(branch)
    back = "/kitchen/attendance" + _q(bid)
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    if bid is None or _dec(latitude) is None or _dec(longitude) is None:
        return _redirect(back, err="Filial, kenglik va uzunlik to'g'ri bo'lsin")
    try:
        body = AttendancePolicyPut(expected_version=_int(expected_version) or 0, geofence=GeofenceIn(latitude=_dec(latitude), longitude=_dec(longitude), radius_m=_int(radius_m) or 150),
                                   max_accuracy_m=_int(max_accuracy_m) or 50, max_fix_age_seconds=_int(max_fix_age_seconds) or 60,
                                   max_future_skew_seconds=_int(max_future_skew_seconds) if _int(max_future_skew_seconds) is not None else 5,
                                   require_gps_at_end=bool(require_gps_at_end))
    except ValidationError as e:
        return _redirect(back, err=_fmt_validation(e))
    _, err = await _v2(put_policy, session, user, bid, body=body)
    return _redirect(back, msg="GPS qoidasi saqlandi" if not err else None, err=err)


# ================= Restoran sozlamalari va hisoboti (spec v2 U08, U13) =================
@router.get("/kitchen/settings", response_class=HTMLResponse)
async def settings_page(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    from apps.kitchen.v2 import pricing as PRC

    bid, branches = await _branch_ctx(session, user, request)
    st = PRC.settings_out(bid, await PRC.get_settings(session, bid)) if bid is not None else None
    return _render(request, "kitchen_settings.html", user, bid=bid, branches=branches, st=st, qs=_q(bid))


@router.post("/kitchen/settings")
async def settings_save(service_enabled: str = Form(""), service_rate: str = Form("0"), commission_enabled: str = Form(""),
                        commission_rate: str = Form("0"), carry_forward: str = Form(""), expected_version: str = Form("0"),
                        branch: str = Form(""), session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    from apps.kitchen.v2.routes_settings import patch_settings
    from apps.kitchen.v2.schemas import CarryForwardIn, RateIn, SettingsPatch

    bid = _int(branch)
    back = "/kitchen/settings" + _q(bid)
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    if bid is None or _dec(service_rate) is None or _dec(commission_rate) is None:
        return _redirect(back, err="Filial va stavkalar (0–100) to'g'ri bo'lsin")
    try:
        body = SettingsPatch(branch_id=bid, expected_version=_int(expected_version) or 0,
                             service_charge=RateIn(enabled=bool(service_enabled), rate_percent=_dec(service_rate)),
                             waiter_commission=RateIn(enabled=bool(commission_enabled), rate_percent=_dec(commission_rate)),
                             carry_forward=CarryForwardIn(enabled=bool(carry_forward)))
    except ValidationError as e:
        return _redirect(back, err=_fmt_validation(e))
    _, err = await _v2(patch_settings, session, user, body=body)
    return _redirect(back, msg="Sozlamalar saqlandi — yangi buyurtmalar shu stavkalar bilan hisoblanadi" if not err else None, err=err)


@router.post("/kitchen/settings/flow")
async def settings_flow_save(station_required: str = Form(""), merge_open_tickets: str = Form(""), self_service_enabled: str = Form(""),
                             self_service_charge: str = Form(""), expected_version: str = Form("0"), branch: str = Form(""),
                             session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Ticket va o'ziga xizmat sozlamalari (MX Food CR3, CR11) — ATAYLAB alohida forma: stavkalar formasi bularni
    yubormaydi va o'zgartirmaydi (va aksincha)."""
    from apps.kitchen.v2.routes_settings import patch_settings
    from apps.kitchen.v2.schemas import SelfServiceIn, SettingsPatch, TicketsIn

    bid = _int(branch)
    back = "/kitchen/settings" + _q(bid)
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    if bid is None:
        return _redirect(back, err="Filialni tanlang")
    body = SettingsPatch(branch_id=bid, expected_version=_int(expected_version) or 0,
                         tickets=TicketsIn(station_required=bool(station_required), merge_open_tickets=bool(merge_open_tickets)),
                         self_service=SelfServiceIn(enabled=bool(self_service_enabled), service_charge=bool(self_service_charge)))
    _, err = await _v2(patch_settings, session, user, body=body)
    return _redirect(back, msg="Saqlandi" if not err else None, err=err)


@router.get("/kitchen/report", response_class=HTMLResponse)
async def report_page(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    from apps.kitchen.v2.routes_settings import summary
    from apps.kitchen.v2.transport import TZ_NAME

    bid, branches = await _branch_ctx(session, user, request)
    qp = request.query_params
    try:
        d_from = date.fromisoformat(qp.get("from")) if qp.get("from") else date.today()
        d_to = date.fromisoformat(qp.get("to")) if qp.get("to") else date.today()
    except ValueError:
        d_from = d_to = date.today()
    rep, err = None, None
    if bid is not None:
        try:
            rep = await summary(date_from=d_from, date_to=d_to, timezone=TZ_NAME, session=session, user=user, branch_id=bid)
        except E.V2Error as e:
            err = _fmt_error(e)
    return _render(request, "kitchen_report.html", user, bid=bid, branches=branches, rep=rep, err=err,
                   d_from=d_from.isoformat(), d_to=d_to.isoformat())


# ================= Chop =================
@router.get("/kitchen/print", response_class=HTMLResponse)
async def print_page(request: Request, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    bid, branches = await _branch_ctx(session, user, request)
    status = (request.query_params.get("status") or "").upper()
    agents, printers, stations, routes, jobs, branch_routes, pending_codes = [], [], [], {}, [], {}, []
    if bid is not None:
        agents = (await session.execute(select(KitchenPrintAgent).where(KitchenPrintAgent.branch_id == bid).order_by(KitchenPrintAgent.status, KitchenPrintAgent.id.desc()))).scalars().all()
        codes = (await session.execute(select(KitchenPrintPairingCode).where(KitchenPrintPairingCode.branch_id == bid, KitchenPrintPairingCode.used_at.is_(None),
                                                                            KitchenPrintPairingCode.expires_at > now_utc()).order_by(KitchenPrintPairingCode.id.desc()))).scalars().all()
        pending_codes = [{"device_name": c.device_name, "expires": _local(c.expires_at)[-5:]} for c in codes]
        printers = (await session.execute(select(KitchenPrinter).where(KitchenPrinter.branch_id == bid, KitchenPrinter.deleted_at.is_(None)).order_by(KitchenPrinter.name))).scalars().all()
        stations = (await session.execute(select(KitchenStation).where(KitchenStation.branch_id == bid, KitchenStation.deleted_at.is_(None)).order_by(KitchenStation.name))).scalars().all()
        for r in (await session.execute(select(KitchenPrintRoute).where(KitchenPrintRoute.branch_id == bid))).scalars().all():
            if r.station_id is not None:
                routes[r.station_id] = r
            else:
                branch_routes[r.document_type] = r
        jq = select(KitchenPrintJob).where(KitchenPrintJob.branch_id == bid)
        if status and status in JOB_LABELS:
            jq = jq.where(KitchenPrintJob.status == status)
        elif status == "ATTENTION":
            jq = jq.where(KitchenPrintJob.status.in_(("FAILED", "UNKNOWN", "BLOCKED")))
        jobs = (await session.execute(jq.order_by(KitchenPrintJob.id.desc()).limit(150))).scalars().all()
    pnames = {p.id: p.name for p in printers}
    anames = {a.id: (a.device_name or a.device_id) for a in agents}
    unames = await _user_names(session, [j.requested_by for j in jobs])
    agent_rows = [{"a": a, "seen": _local(a.last_seen_at), "expires": _local(a.token_expires_at), "printers": a.printer_status or {}} for a in agents]
    job_rows = [{"j": j, "printer": pnames.get(j.printer_id, f"#{j.printer_id}"), "by": unames.get(j.requested_by, "—"), "created": _local(j.created_at),
                 "label": JOB_LABELS.get(j.status, j.status)} for j in jobs]
    attention = sum(1 for j in jobs if j.status in ("FAILED", "UNKNOWN", "BLOCKED"))
    return _render(request, "kitchen_print.html", user, bid=bid, branches=branches, agent_rows=agent_rows, printers=printers, printer_names=pnames,
                   agent_names=anames, stations=stations, routes=routes, branch_routes=branch_routes, job_rows=job_rows, status=status, pending_codes=pending_codes,
                   job_labels=JOB_LABELS, attention=attention, active_agents=sum(1 for a in agents if a.status == "ACTIVE"), qs=_q(bid))


@router.post("/kitchen/print/pairing")
async def print_pairing(device_name: str = Form(""), branch: str = Form(""), session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    from apps.kitchen.v2.routes_print import create_pairing_code
    from apps.kitchen.v2.schemas import PairingCodeIn

    bid = _int(branch)
    back = "/kitchen/print" + _q(bid)
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    body, err = _model(PairingCodeIn, branch_id=bid, device_name=device_name.strip() or "Windows kassa")
    if err:
        return _redirect(back, err=err)
    res, err = await _v2(create_pairing_code, session, user, body=body)
    if err:
        return _redirect(back, err=err)
    exp = res["expires_at"][11:16] if res.get("expires_at") else ""
    return _redirect(back, msg=f"Ulash kodi: {res['pairing_code']} — Windows print agentga kiriting ({exp} gacha, bir martalik). Kompaniya ID: {tenancy.current_tenant_id()}")


@router.post("/kitchen/print/agents/{agent_id}/revoke")
async def print_agent_revoke(agent_id: int, reason: str = Form(""), branch: str = Form(""), session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    from apps.kitchen.v2.routes_print import revoke_agent
    from apps.kitchen.v2.schemas import AgentRevokeIn

    bid = _int(branch)
    back = "/kitchen/print" + _q(bid)
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    body, err = _model(AgentRevokeIn, reason=reason.strip() or "Admin panel")
    if err:
        return _redirect(back, err=err)
    _, err = await _v2(revoke_agent, session, user, agent_id, body=body, branch_id=bid)
    return _redirect(back, msg="Agent uzildi" if not err else None, err=err)


@router.post("/kitchen/print/printers/create")
async def printer_create(agent_id: str = Form(""), name: str = Form(""), connection_kind: str = Form("NETWORK"), address: str = Form(""), port: str = Form(""),
                         queue_name: str = Form(""), paper_width_mm: str = Form("80"), branch: str = Form(""),
                         session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    from apps.kitchen.v2.routes_print import create_printer
    from apps.kitchen.v2.schemas import PrinterIn

    bid = _int(branch)
    back = "/kitchen/print" + _q(bid)
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    body, err = _model(PrinterIn, agent_id=_int(agent_id), name=name.strip(), connection_kind=connection_kind, address=address.strip() or None, port=_int(port),
                       queue_name=queue_name.strip() or None, paper_width_mm=_int(paper_width_mm) or 80)
    if err:
        return _redirect(back, err=err)
    _, err = await _v2(create_printer, session, user, body=body, branch_id=bid)
    return _redirect(back, msg=f"Printer «{name.strip()}» qo'shildi" if not err else None, err=err)


@router.post("/kitchen/print/printers/{printer_id}/update")
async def printer_update(printer_id: int, name: str = Form(""), connection_kind: str = Form(""), address: str = Form(""), port: str = Form(""), queue_name: str = Form(""),
                         paper_width_mm: str = Form(""), is_active: str = Form(""), expected_version: str = Form("1"), branch: str = Form(""),
                         session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    from apps.kitchen.v2.routes_print import patch_printer
    from apps.kitchen.v2.schemas import PrinterPatch

    bid = _int(branch)
    back = "/kitchen/print" + _q(bid)
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    fields: dict[str, Any] = {"expected_version": _int(expected_version) or 0}
    if name.strip():
        fields["name"] = name.strip()
    if connection_kind in ("NETWORK", "WINDOWS_QUEUE"):
        fields["connection_kind"] = connection_kind
    if address.strip():
        fields["address"] = address.strip()
    if _int(port) is not None:
        fields["port"] = _int(port)
    if queue_name.strip():
        fields["queue_name"] = queue_name.strip()
    if _int(paper_width_mm) in (58, 76, 80):
        fields["paper_width_mm"] = _int(paper_width_mm)
    if is_active in ("0", "1"):
        fields["is_active"] = is_active == "1"
    body, err = _model(PrinterPatch, **fields)
    if err:
        return _redirect(back, err=err)
    _, err = await _v2(patch_printer, session, user, printer_id, body=body, branch_id=bid)
    return _redirect(back, msg="Printer saqlandi" if not err else None, err=err)


@router.post("/kitchen/print/routing")
async def print_routing(target: str = Form(...), enabled: str = Form(""), printer_id: str = Form(""), copies: str = Form("1"), expected_version: str = Form("0"), branch: str = Form(""),
                        session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """`target` — `station:<id>` (KITCHEN_TICKET) yoki `doc:PREBILL` / `doc:SALE_RECEIPT`."""
    from apps.kitchen.v2.routes_print import put_branch_routing, put_station_routing
    from apps.kitchen.v2.schemas import RoutingPut

    bid = _int(branch)
    back = "/kitchen/print" + _q(bid)
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    body, err = _model(RoutingPut, expected_version=_int(expected_version) or 0, enabled=bool(enabled), printer_id=_int(printer_id) if enabled else None,
                       copies=min(max(_int(copies) or 1, 1), 3))
    if err:
        return _redirect(back, err=err)
    kind, _, ident = target.partition(":")
    if kind == "station" and ident.isdigit():
        _, err = await _v2(put_station_routing, session, user, int(ident), body=body, branch_id=bid)
    elif kind == "doc":
        _, err = await _v2(put_branch_routing, session, user, ident.upper(), body=body, branch_id=bid)
    else:
        err = "Yo'nalish maqsadi noto'g'ri"
    return _redirect(back, msg="Chop yo'nalishi saqlandi" if not err else None, err=err)


@router.post("/kitchen/print/jobs/{job_id}/resolve")
async def print_job_resolve(job_id: int, resolution: str = Form(...), reason: str = Form(""), expected_version: str = Form("1"), branch: str = Form(""),
                            session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    from apps.kitchen.v2.routes_print import resolve_job
    from apps.kitchen.v2.schemas import ResolveIn

    bid = _int(branch)
    back = "/kitchen/print" + _q(bid, status="ATTENTION")
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    body, err = _model(ResolveIn, expected_version=_int(expected_version) or 0, resolution=resolution, reason=reason.strip() or "Admin panel")
    if err:
        return _redirect(back, err=err)
    res, err = await _v2(resolve_job, session, user, job_id, body=body, branch_id=bid)
    return _redirect(back, msg=f"Job #{job_id}: {JOB_LABELS.get(res['status'], res['status'])}" if not err else None, err=err)


@router.post("/kitchen/print/jobs/{job_id}/copy")
async def print_job_copy(job_id: int, reason: str = Form(""), branch: str = Form(""), session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    from apps.kitchen.v2.routes_print import copy_job
    from apps.kitchen.v2.schemas import CopyIn

    bid = _int(branch)
    back = "/kitchen/print" + _q(bid)
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    body, err = _model(CopyIn, reason=reason.strip() or "Admin panel")
    if err:
        return _redirect(back, err=err)
    res, err = await _v2(copy_job, session, user, job_id, body=body, branch_id=bid)
    return _redirect(back, msg=f"Nusxa navbatga qo'yildi (job #{res['id']})" if not err else None, err=err)


# ================= v2 buyurtma: joyni bo'shatish =================
@router.post("/kitchen/orders/{order_id}/release")
async def order_release(order_id: int, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """V2 buyurtmani yakunlash (mijoz ketdi): v2 qoidalari — hisob to'langan (yoki bo'sh); to'langan hisobda hali
    tayyorlanayotgan taomlar «berildi» deb yopiladi, to'lanmagan hisobda ular bo'lsa rad etiladi."""
    from apps.kitchen.v2.routes_orders import release
    from apps.kitchen.v2.schemas import ReleaseIn

    back = f"/kitchen/orders/{order_id}"
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    order = (await session.execute(select(KitchenOrder).where(KitchenOrder.id == order_id))).scalar_one_or_none()
    if order is None or order.workflow_version != 2:
        return _redirect(back, err="Bu v2 buyurtma emas")
    body = ReleaseIn(expected_version=order.version, customer_departed=True)
    res, err = await _v2(release, session, user, order_id, body=body, branch_id=order.branch_id)
    place = (res or {}).get("place_status") or "bo'shadi"
    served = len((res or {}).get("auto_served") or [])
    msg = f"Buyurtma yakunlandi — joy {place}"
    if served:   # to'langan hisob: oshxonada ochiq qolgan qatorlar shu bilan yopildi
        msg += f". Tayyorlanayotgan {served} ta taom «berildi» deb yopildi"
    return _redirect(back, msg=msg if not err else None, err=err)


# ================= v1 sahifalari uchun yordamchilar =================
async def floors_for(session: AsyncSession, branch_ids) -> list[KitchenFloor]:
    ids = [b for b in branch_ids if b is not None]
    if not ids:
        return []
    return list((await session.execute(select(KitchenFloor).where(KitchenFloor.branch_id.in_(ids), KitchenFloor.deleted_at.is_(None))
                                       .order_by(KitchenFloor.branch_id, KitchenFloor.sort_order, KitchenFloor.name))).scalars().all())


async def reservations_today(session: AsyncSession, table_ids) -> dict[int, KitchenReservation]:
    """Stol → eng yaqin CONFIRMED bron (24 soat ichida) — xarita kartochkasida ko'rsatish uchun."""
    ids = [t for t in table_ids if t is not None]
    if not ids:
        return {}
    now = now_utc()
    rows = (await session.execute(select(KitchenReservation).where(
        KitchenReservation.place_id.in_(ids), KitchenReservation.status == "CONFIRMED", KitchenReservation.deleted_at.is_(None),
        KitchenReservation.estimated_ends_at > now, KitchenReservation.starts_at < now + timedelta(hours=24),
    ).order_by(KitchenReservation.starts_at))).scalars().all()
    out: dict[int, KitchenReservation] = {}
    for r in rows:
        out.setdefault(r.place_id, r)
    return out


__all__ = ["router", "floors_for", "reservations_today", "PLACE_LABELS", "FIN_LABELS", "KIT_LABELS", "OCC_LABELS", "_local"]
