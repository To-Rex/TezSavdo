"""MXManager qurilmalari — panel sahifasi va uning API'si (egasining talabi 2026-12-09).

Sahifa: `/retail-admin/mxmanager` — dasturning O'Z ko'rinishida (yon panel, tablar, kartalar).
API: `/retail-admin/mxmanager/api/...` — brauzer shu yerga yuradi, server esa qurilmaga (`bridge`).

**Nega API orqali:** brauzer `127.0.0.1` ga murojaat qilsa o'z kompyuteridagi dasturga uradi. Server
qurilma manziliga ulanadi va API kalitni o'zi qo'shadi (kalit brauzerga chiqmaydi).

**Ruxsat:** sahifa `mxmanager` bo'limi (SUPERADMIN/ADMIN `rw`, MANAGER/CEO `ro`). Yozuvchi amallar
(`print`, `templates` PUT/POST, `scale/sync`) faqat `can_write`. O'qish (`health`, `templates` GET,
`products`, `inbox`, `nobarcode`, `scale/status`) — `ro` ham.

**Ikki manba:** ba'zi tablar qurilmaning o'z API'sidan (`bridge`), ba'zilari server bazasidan
o'qiydi — «Tugayotganlar» (`low_stock.service`) va «Kelganlar» (`label_requests`). Server manbasi
qurilma o'chiq bo'lsa ham ishlaydi.
"""
from __future__ import annotations

import json
import json
import re
import uuid
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
from typing import Optional

from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import HTMLResponse, JSONResponse, Response
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.analytics import service as analytics
from apps.branch.models import Branch
from apps.expiring import service as expiring_service
from apps.label_request.models import LabelRequest
from apps.product.models import Product
from apps.mxmanager import bridge, tunnel
from apps.mxmanager.models import MxManagerDevice, encrypt_key
from apps.retail_admin.di import can_write, get_admin_user, is_superadmin
from apps.retail_admin.routes import _render
from apps.user.models import User
from config import tenancy
from config.database import get_async_session, get_control_session

router = APIRouter(prefix="/retail-admin", tags=["Retail Admin"], include_in_schema=False)

READONLY_ERR = "Faqat ko'rish huquqi — bu amal uchun ruxsat yo'q"
TABS = ("templates", "print", "products", "inbox", "nobarcode", "lowstock", "expiring",
        "reports", "printer", "scale", "profile", "jobs", "settings")
BRANCH_ERR = ("Qurilmaga filial biriktirilmagan — «Sozlamalar»da filialni tanlang yoki hisobingizni "
              "filialga biriktiring")


async def _devices(control: AsyncSession, user: User) -> list[MxManagerDevice]:
    """Ko'rinadigan qurilmalar: SUPERADMIN — hamma kompaniya, qolganlar — o'ziniki."""
    q = select(MxManagerDevice).order_by(MxManagerDevice.tenant_id, MxManagerDevice.name)
    if not is_superadmin(user):
        q = q.where(MxManagerDevice.tenant_id == user.company_id)
    return list((await control.execute(q)).scalars().all())


async def _device(control: AsyncSession, user: User, device_id: int) -> Optional[MxManagerDevice]:
    for d in await _devices(control, user):
        if d.id == device_id:
            return d
    return None


async def _branch_names(rows: list[MxManagerDevice]) -> dict[tuple[int, int], str]:
    """(kompaniya, filial) → filial nomi. Qurilmalar bir necha kompaniyada bo'lishi mumkin — har
    kompaniya bazasi bir marta so'raladi (qurilmalar oz, bu og'ir emas)."""
    wanted: dict[int, set[int]] = {}
    for d in rows:
        if d.branch_id:
            wanted.setdefault(d.tenant_id, set()).add(d.branch_id)
    out: dict[tuple[int, int], str] = {}
    for tid, ids in wanted.items():
        try:
            async with tenancy.tenant_session(tid) as session:
                for bid, name in (await session.execute(
                        select(Branch.id, Branch.name).where(Branch.id.in_(ids)))).all():
                    out[(tid, bid)] = name
        except Exception:  # noqa: BLE001 — baza yopiq/ko'chirilgan: nom o'rniga id ko'rsatiladi
            continue
    return out


@router.get("/mxmanager", response_class=HTMLResponse)
async def mxmanager_page(
    request: Request,
    device: str = "",
    tab: str = "templates",
    session: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """«MX Manager»: qurilmasiz — alohida tanlash sahifasi; qurilma tanlansa — dasturning
    to'liq ekrani (admin ramkasi yashiriladi, `embed=True`) — «huddi MX Manager»."""
    rows = await _devices(session, user)
    current = None
    if device.isdigit():
        current = next((d for d in rows if d.id == int(device)), None)
        if current is None:
            from apps.retail_admin.routes import _redirect

            return _redirect("/mxmanager", err="Qurilma topilmadi")
    # Filial tanlovi (qurilma formasida) — joriy kompaniya filiallari
    branches = []
    tid = tenancy.effective_tenant_id()
    if tid is not None:
        async with tenancy.tenant_session(tid) as tenant_session:
            branches = (await tenant_session.execute(
                select(Branch.id, Branch.name).order_by(Branch.name))).all()
    names = await _branch_names(rows)
    tenants = tenancy.cached_tenants()

    def dev_json(d: MxManagerDevice) -> dict:
        return {"id": d.id, "name": d.name, "url": d.url, "branch_id": d.branch_id,
                "company_id": d.tenant_id,
                "company": getattr(tenants.get(d.tenant_id), "name", "") or f"#{d.tenant_id}",
                "branch": names.get((d.tenant_id, d.branch_id), "") if d.branch_id else "",
                "enabled": d.enabled, "has_key": bool(d.api_key_enc), "auto": bool(d.auto),
                "online": tunnel.connected(d.id),
                "app_version": d.app_version, "platform": d.platform,
                "last_seen": d.last_seen.isoformat(timespec="seconds") if d.last_seen else None,
                "last_ok_at": d.last_ok_at, "last_error": d.last_error}

    return _render(
        request, "mxmanager.html", user,
        devices=[dev_json(d) for d in rows],
        device=current,
        tab=tab if tab in TABS else "templates",
        tabs=[
            ("templates", "Shablonlar", "templates"),
            ("print", "Chop etish", "print"),
            ("products", "Mahsulotlar", "products"),
            ("inbox", "Kelganlar", "inbox"),
            ("nobarcode", "Shtrixsiz tovarlar", "nobarcode"),
            ("lowstock", "Tugayotganlar", "lowstock"),
            ("expiring", "Yaroqlilik", "expiring"),
            ("reports", "Hisobotlar", "reports"),
            ("jobs", "Navbat", "jobs"),
            ("printer", "Printer", "printer"),
            ("scale", "Tarozi", "scale"),
            ("profile", "Profil", "profile"),
            ("settings", "Sozlamalar", "settings"),
        ],
        branches=[{"id": b[0], "name": b[1]} for b in branches],
        max_bytes=bridge.MAX_BYTES,
        workspace=bool(current),
        # Admin ramkasi (sidebar/topbar) faqat qurilma ichida yashiriladi — dastur kabi to'liq ekran
        embed=bool(current),
        me={"name": getattr(user, "full_name", "") or getattr(user, "username", ""),
            "role": getattr(getattr(user, "user_type", None), "value", "") or ""},
        # JS uchun holat (shablon ichida `bool` chaqirilmaydi — Jinja'da yo'q)
        page_state={
            "device": (dev_json(current) if current else None),
            "tab": tab if tab in TABS else "templates",
            "writable": bool(can_write(user)),
            "branches": [{"id": b[0], "name": b[1]} for b in branches],
            "me": {"name": getattr(user, "full_name", "") or getattr(user, "username", ""),
                   "role": getattr(getattr(user, "user_type", None), "value", "") or ""},
        },
    )


@router.get("/mxmanager/devices.json")
async def mxmanager_devices_json(
    session: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Qurilmalar ro'yxati (jonli yangilanish uchun): sahifa ochiq turganda yangi MXManager o'zini
    qo'shsa — ro'yxat o'zi to'ladi, foydalanuvchi sahifani yangilamaydi."""
    rows = await _devices(session, user)
    names = await _branch_names(rows)
    tenants = tenancy.cached_tenants()
    return JSONResponse({"devices": [{
        "id": d.id, "name": d.name, "url": d.url, "company_id": d.tenant_id,
        "company": getattr(tenants.get(d.tenant_id), "name", "") or f"#{d.tenant_id}",
        "branch": names.get((d.tenant_id, d.branch_id), "") if d.branch_id else "",
        "enabled": d.enabled, "auto": bool(d.auto), "online": tunnel.connected(d.id),
        "app_version": d.app_version,
        "platform": d.platform,
        "last_seen": d.last_seen.isoformat(timespec="seconds") if d.last_seen else None,
        "last_ok_at": d.last_ok_at, "last_error": d.last_error,
    } for d in rows]})


@router.post("/mxmanager/devices")
async def mxmanager_device_save(
    name: str = Form(...),
    url: str = Form(""),
    api_key: str = Form(""),
    branch_id: str = Form(""),
    enabled: str = Form("1"),
    device_id: str = Form(""),
    session: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Qurilma qo'shish / tahrirlash. Kalit bo'sh yuborilsa — eskisi qoladi."""
    from apps.retail_admin.routes import _redirect

    if not can_write(user):
        return _redirect("/mxmanager", err=READONLY_ERR)
    clean_name = name.strip()[:120] or "MXManager"
    clean_url = url.strip().rstrip("/")
    # Manzil bo'sh bo'lishi mumkin: avtomatik qo'shilgan qurilmada u hali noma'lum (egasi keyin
    # yozadi) — tahrirlashda bo'sh qoldirilsa eskisi qoladi; yangi qurilmada manzil majburiy.
    if not clean_url and not device_id.isdigit():
        return _redirect("/mxmanager", err="Manzil kerak: http://192.168.1.50:8580")
    if clean_url:
        problem = bridge.url_problem(clean_url)
        if problem:
            return _redirect("/mxmanager", err=problem)
    if device_id.isdigit():
        row = await _device(session, user, int(device_id))
        if row is None:
            return _redirect("/mxmanager", err="Qurilma topilmadi")
        row.name = clean_name
        if clean_url:
            row.url = clean_url
        row.branch_id = int(branch_id) if branch_id.isdigit() else None
        row.enabled = enabled == "1"
        if api_key.strip():
            row.api_key_enc = encrypt_key(api_key)
        await session.commit()
        return _redirect(f"/mxmanager?device={row.id}&tab=settings", msg="Saqlandi")
    new = MxManagerDevice(
        tenant_id=tenancy.effective_tenant_id() or user.company_id or 0,
        name=clean_name,
        url=clean_url,
        api_key_enc=encrypt_key(api_key),
        branch_id=int(branch_id) if branch_id.isdigit() else None,
        enabled=enabled == "1",
    )
    session.add(new)
    await session.commit()
    return _redirect(f"/mxmanager?device={new.id}&tab=settings", msg="Qurilma qo'shildi")


@router.post("/mxmanager/devices/{device_id}/delete")
async def mxmanager_device_delete(
    device_id: int,
    session: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    from apps.retail_admin.routes import _redirect

    if not can_write(user):
        return _redirect("/mxmanager", err=READONLY_ERR)
    row = await _device(session, user, device_id)
    if row is None:
        return _redirect("/mxmanager", err="Qurilma topilmadi")
    await session.delete(row)
    await session.commit()
    return _redirect("/mxmanager", msg="Qurilma o'chirildi")


@router.post("/mxmanager/device/{device_id}/test")
async def mxmanager_test(
    device_id: int,
    session: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """«Ulanishni tekshirish» — dastur javob beradimi."""
    row = await _device(session, user, device_id)
    if row is None:
        return JSONResponse({"ok": False, "error": "Qurilma topilmadi"}, status_code=404)
    result = await _health(row)
    # Oxirgi holatni eslab qolamiz — ro'yxatda «tirik / javob bermayapti»
    from datetime import datetime
    if result["ok"]:
        row.last_ok_at = datetime.now().isoformat(timespec="seconds")
        row.last_error = ""
    else:
        row.last_error = (result["error"] or "")[:300]
    await session.commit()
    return JSONResponse(result)


async def _health(device: MxManagerDevice) -> dict:
    """Dastur tirikmi: avval jonli kanal, keyin HTTP manzil."""
    try:
        msg = await tunnel.call(device.id, "GET", "health")
        if int(msg.get("status") or 200) < 400 and isinstance(msg.get("json"), dict):
            return {"ok": True, "data": msg["json"], "error": ""}
    except tunnel.NoTunnel:
        pass
    return await bridge.health(device)


def _tunnel_response(msg: dict, raw: bool):
    """Jonli kanal javobi → HTTP javobi (preview — baytlar, qolgani — JSON)."""
    data = tunnel.raw_bytes(msg) if raw else None
    if data is not None:
        return Response(content=data, media_type=msg.get("content_type") or "application/octet-stream",
                        headers={"Cache-Control": "no-store"})
    status = int(msg.get("status") or 200)
    payload = msg.get("json")
    if payload is None:
        payload = {"error": msg.get("error") or "qurilma bo'sh javob qaytardi"}
    return JSONResponse(payload, status_code=status)


async def _proxy(device_id: int, method: str, path: str, *, body=None, params=None,
                 raw: bool = False, control=None, user=None):
    """Qurilma amali: avval JONLI kanal (dastur o'zi chiqib ulangan), keyin HTTP manzil.

    Jonli kanal — asosiy yo'l: server bulutda, dastur do'konda bo'lsa ham ishlaydi, manzil kerak
    emas. Kanal yo'q bo'lsa (dastur o'chgan / eski versiya) — qurilma manziliga to'g'ridan-to'g'ri
    urinamiz (`bridge.call`).
    """
    row = await _device(control, user, device_id)
    if row is None:
        return JSONResponse({"error": "Qurilma topilmadi"}, status_code=404)
    if method != "GET" and not can_write(user):
        return JSONResponse({"error": READONLY_ERR}, status_code=403)
    try:
        msg = await tunnel.call(device_id, method, path, body=body, params=params)
        return _tunnel_response(msg, raw)
    except tunnel.NoTunnel:
        pass
    try:
        data = await bridge.call(row, method, path, body=body, params=params, raw_response=raw)
    except bridge.BridgeError as e:
        return JSONResponse({"error": e.message}, status_code=e.status)
    if raw and isinstance(data, dict) and "content" in data:
        return Response(content=data["content"], media_type=data.get("media_type", "application/octet-stream"),
                        headers={"Cache-Control": "no-store"})
    return JSONResponse(data)


@router.get("/mxmanager/api/{device_id}/health")
async def mxmanager_api_health(device_id: int, control: AsyncSession = Depends(get_control_session),
                               user: User = Depends(get_admin_user)):
    row = await _device(control, user, device_id)
    if row is None:
        return JSONResponse({"ok": False, "error": "Qurilma topilmadi"}, status_code=404)
    return JSONResponse(await _health(row))


@router.get("/mxmanager/api/{device_id}/{path:path}")
async def mxmanager_api_get(
    device_id: int,
    path: str,
    request: Request,
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """O'qish — hamma `GET` yo'llar (`templates`, `products`, `inbox`, `scale/status` …).

    `preview` — PNG: `raw=True` (baytlar). Boshqasi — JSON.
    """
    params = {k: v for k, v in request.query_params.items() if k != "api_key"}
    raw = path.rstrip("/").endswith("/preview")
    return await _proxy(device_id, "GET", path, params=params, raw=raw, control=control, user=user)


@router.post("/mxmanager/api/{device_id}/{path:path}")
async def mxmanager_api_post(
    device_id: int,
    path: str,
    request: Request,
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Yozuv — `print`, `templates` (POST/PUT/DELETE), `scale/sync`, `inbox/{id}/print` …

    Usul sarlavhada (`X-Method`): brauzer `fetch` faqat POST qulay, shablonni o'chirish esa DELETE.
    """
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001 — tana yo'q / JSON emas
        body = None
    method = (request.headers.get("X-Method") or "POST").upper()
    if method not in ("POST", "PUT", "DELETE"):
        method = "POST"
    # preview — PNG, varaq shabloni uchun PDF: POST bilan ham baytlar qaytadi
    raw = path.rstrip("/").endswith(("/preview", "/pdf"))
    return await _proxy(device_id, method, path, body=body, raw=raw, control=control, user=user)


AI_ALLOWED_TYPES = ("text", "price", "barcode", "qr", "line", "rect", "image", "raw")


def _ai_template_json(tpl: dict) -> dict:
    """Shablonning AI uchun nusxasi: rasmlarning base64'i yuborilmaydi (token va hajm tejash)."""
    out = json.loads(json.dumps(tpl or {}))
    for e in out.get("elements") or []:
        if isinstance(e, dict) and isinstance(e.get("props"), dict):
            e["props"].pop("data_base64", None)
            e["props"].pop("path", None)
    return out


def _ai_float(value, default=0.0, lo=-1000.0, hi=3000.0) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    return round(max(lo, min(hi, v)), 3)


def _ai_props(raw: object) -> dict:
    """Element xossalari: faqat oddiy qiymatlar, katta qiymat kesiladi/tashlanadi (AI cheksiz narsa yubormasin)."""
    src = raw if isinstance(raw, dict) else {}
    out = {}
    for k, v in list(src.items())[:200]:
        if not isinstance(k, str) or not isinstance(v, (str, int, float, bool, list, dict, type(None))):
            continue
        if isinstance(v, str):
            out[k[:60]] = v[:20000]
            continue
        try:
            blob = json.dumps(v, ensure_ascii=False)
        except (TypeError, ValueError):
            continue
        if len(blob) <= 20000:
            out[k[:60]] = v
    return out


def _ai_clean_template(candidate: dict, current: dict) -> dict:
    """AI javobini xavfsiz modelga keltiradi: faqat ma'lum turlar, o'lchamlar chegarada, rasmlar saqlanadi."""
    if not isinstance(candidate, dict):
        raise ValueError("template obyekt emas")
    out = json.loads(json.dumps(current or {}))
    for key in ("name", "width_mm", "height_mm", "gap_mm", "dpi", "darkness", "speed", "default_mode",
                "orientation", "rotation", "description", "kind", "sheet", "variables", "price_amount",
                "price_unit", "price_round"):
        if key in candidate:
            out[key] = candidate[key]
    name = str(out.get("name") or "Yangi shablon").strip()[:180] or "Yangi shablon"
    out["name"] = name
    out["description"] = str(out.get("description") or "")[:800]
    out["kind"] = "sheet" if str(out.get("kind") or "").lower() == "sheet" else "label"
    if out["kind"] == "sheet" and str(current.get("kind") or "") != "sheet" and "width_mm" not in candidate:
        out["width_mm"], out["height_mm"] = 210.0, 297.0
    out["width_mm"] = _ai_float(out.get("width_mm"), 58.0, 5.0, 2000.0)
    out["height_mm"] = _ai_float(out.get("height_mm"), 40.0, 5.0, 2000.0)
    out["gap_mm"] = _ai_float(out.get("gap_mm"), 3.0, 0.0, 50.0)
    out["dpi"] = int(max(72, min(1200, int(_ai_float(out.get("dpi"), 203.0, 72.0, 1200.0)))))
    out["orientation"] = "landscape" if str(out.get("orientation") or "").lower() == "landscape" else "portrait"
    out["rotation"] = int(out.get("rotation") or 0) if int(out.get("rotation") or 0) in (0, 90, 180, 270) else 0
    out["default_mode"] = str(out.get("default_mode") or "") if out.get("default_mode") in ("", "ezpl", "bitmap") else ""
    out["darkness"] = int(max(-1, min(19, int(_ai_float(out.get("darkness"), -1, -1, 19)))))
    out["speed"] = int(max(-1, min(7, int(_ai_float(out.get("speed"), -1, -1, 7)))))
    sheet = out.get("sheet") if isinstance(out.get("sheet"), dict) else {}
    for k in ("margin_top_mm", "margin_right_mm", "margin_bottom_mm", "margin_left_mm", "gap_x_mm", "gap_y_mm"):
        sheet[k] = _ai_float(sheet.get(k), 0.0, 0.0, 2000.0)
    for k in ("columns", "rows"):
        sheet[k] = int(max(0, min(200, int(_ai_float(sheet.get(k), 0, 0, 200)))))
    sheet["dpi"] = int(max(0, min(1200, int(_ai_float(sheet.get("dpi"), 0, 0, 1200)))))
    sheet["paper"] = str(sheet.get("paper") or "A4")[:30]
    sheet["page_orientation"] = "landscape" if sheet.get("page_orientation") == "landscape" else "portrait"
    sheet["direction"] = "column" if sheet.get("direction") == "column" else "row"
    sheet["align"] = "start" if sheet.get("align") == "start" else "center"
    for k in ("cut_marks", "block_border"):
        sheet[k] = bool(sheet.get(k, True if k == "cut_marks" else False))
    for k in ("background", "block_fill", "mark_color"):
        sheet[k] = str(sheet.get(k) or "")[:30]
    out["sheet"] = sheet
    variables = out.get("variables") if isinstance(out.get("variables"), dict) else {}
    out["variables"] = {str(k)[:80]: str(v)[:500] for k, v in list(variables.items())[:80]}

    old = {str(e.get("id")): e for e in (current or {}).get("elements") or [] if isinstance(e, dict)}
    elements = candidate.get("elements") if isinstance(candidate.get("elements"), list) else out.get("elements") or []
    clean, seen = [], set()
    for raw in elements[:300]:
        if not isinstance(raw, dict) or str(raw.get("type")) not in AI_ALLOWED_TYPES:
            continue
        eid = str(raw.get("id") or uuid.uuid4().hex[:8])
        if eid in seen:
            eid = uuid.uuid4().hex[:8]
        seen.add(eid)
        el = {"type": str(raw.get("type")), "id": eid,
              "name": str(raw.get("name") or "")[:120],
              "x": _ai_float(raw.get("x"), 0, -1000, 3000),
              "y": _ai_float(raw.get("y"), 0, -1000, 3000),
              "w": _ai_float(raw.get("w"), 20, 0.1, 3000),
              "h": _ai_float(raw.get("h"), 8, 0.1, 3000),
              "rotation": int(raw.get("rotation") or 0) if int(raw.get("rotation") or 0) in (0, 90, 180, 270) else 0,
              "locked": bool(raw.get("locked", False)),
              "visible": bool(raw.get("visible", True)),
              "when": str(raw.get("when") or "")[:30],
              "slot": max(0, int(_ai_float(raw.get("slot"), 0, 0, 500))),
              "group": str(raw.get("group") or "")[:40],
              "props": _ai_props(raw.get("props"))}
        prior = old.get(eid)
        if el["type"] == "image":
            # rasm ma'lumoti FAQAT avvalgi shu id li elementdan qaytadi; AI o‘zi yo‘l/base64 qo‘sholmaydi
            el["props"].pop("data_base64", None)
            el["props"].pop("path", None)
            if prior and isinstance(prior.get("props"), dict):
                for k in ("data_base64", "path"):
                    if prior["props"].get(k):
                        el["props"][k] = prior["props"].get(k)
        clean.append(el)
    out["elements"] = clean
    out["id"] = current.get("id")
    out["created"] = current.get("created") or out.get("created")
    out["updated"] = datetime.now().timestamp()
    return out


def _ai_parse_template(done) -> tuple[dict | None, str]:
    """Tool call yoki matndagi JSON dan shablonni ajratadi."""
    for call in getattr(done, "tool_calls", None) or []:
        name = str(getattr(call, "name", "") or "").lower()
        args = getattr(call, "args", None)
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                args = None
        if not isinstance(args, dict):
            continue
        if "template" not in name and "template" not in args and not isinstance(args.get("elements"), list):
            continue
        tpl = args.get("template")
        if isinstance(tpl, str):
            try:
                tpl = json.loads(tpl)
            except ValueError:
                tpl = None
        if tpl is None and isinstance(args.get("elements"), list):
            tpl = args
        if isinstance(tpl, dict):
            return tpl, str(args.get("summary") or "")
    text = str(getattr(done, "text", "") or "").strip()
    if not text:
        return None, ""
    raw = text
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", raw, re.S)
    if fence:
        raw = fence.group(1)
    elif not raw.startswith("{"):
        start, end = raw.find("{"), raw.rfind("}")
        if start >= 0 and end > start:
            raw = raw[start:end + 1]
    try:
        obj = json.loads(raw)
    except ValueError:
        return None, text
    if isinstance(obj, dict) and isinstance(obj.get("template"), dict):
        return obj["template"], str(obj.get("summary") or "")
    if isinstance(obj, dict) and isinstance(obj.get("elements"), list):
        return obj, text
    return None, text


@lru_cache(maxsize=1)
def _ai_keys_text() -> str:
    """Katalogdagi barcha kalitlar — AI «ishlamaydigan kalit» demasin."""
    try:
        path = Path(__file__).resolve().parents[2] / "static/mxmanager/variables.json"
        data = json.loads(path.read_text("utf-8"))
        keys = [str(v.get("key")) for v in data.get("variables") or [] if v.get("key")]
        keys += [str(k) for k in data.get("builtins") or [] if k]
        return ", ".join(dict.fromkeys(keys))
    except Exception:  # noqa: BLE001
        return ("name, price, price_raw, price_main, price_tail, old_price, discount_text, barcode, code, plu, "
                "external_id, unit, category, brand, stock, expiry_date, datetime, date, time, counter, "
                "tiers_text, tiers_lines, tier_qty, tier_price, tier1_qty, tier1_price, tier1_line, has_tiers")


_AI_JSON_ONLY = (
    "\nVOSITA CHAQIRUVI ISHLAMADI. Endi javobni FAQAT bitta ```json kod blokida ber: "
    "{\"template\": {<to‘liq shablon modeli>}, \"summary\": \"<qisqa o‘zbekcha izoh>\"}. "
    "Boshqa matn, izoh yoki savol yozma. Shablon TO‘LIQ bo‘lsin — barcha elementlar saqlanadi."
)

_AI_SMALLTALK = {"rahmat", "raxmat", "tashakkur", "salom", "assalomu alaykum", "assalom", "hello", "hi",
                 "ajoyib", "zo‘r", "zo'r", "zor", "yaxshi", "ok", "okay", "tushundim", "hammasi yaxshi"}


def _ai_is_command(message: str) -> bool:
    """Aniq buyruqmi (savol/URL/salom emas) — shunday bo‘lsa AI shablonni albatta qaytarishga undaladi."""
    text = str(message or "").strip().lower()
    if not text or text.endswith("?"):
        return False
    plain = re.sub(r"https?://\S+", " ", text).strip(" .!,،")
    return len(plain) >= 3 and plain not in _AI_SMALLTALK


def _ai_signature(tpl: dict) -> str:
    """Shablonning KO‘RINADIGAN holati: sonlar 3 xonaga yaxlitlanadi (1 va 1.0 farq qilmasin)."""
    if not isinstance(tpl, dict):
        return ""

    def norm(value):
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return round(float(value), 3)
        if isinstance(value, dict):
            return {str(k): norm(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [norm(v) for v in value]
        return value

    keys = ("kind", "width_mm", "height_mm", "orientation", "rotation", "price_amount",
            "price_unit", "price_round", "sheet", "variables", "elements")
    try:
        return json.dumps({k: norm(tpl.get(k)) for k in keys}, sort_keys=True, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return ""


def _ai_system(template: dict, history_note: str = "") -> str:
    keys = _ai_keys_text()
    if not history_note:
        history_note = ("SUHBAT TARIXI: oldingi xabarlar beriladi. «Yuqorida», «o‘sha», «shu», «avvalgidek», "
                        "«tiers» kabi so‘zlar o‘sha xabarlarga ishora qiladi. Joriy shablon allaqachon oldingi "
                        "so‘ralgan o‘zgarishlarni o‘z ichiga olgan bo‘lishi mumkin — takroriy savol berma, "
                        "yangi so‘rovni tarix va joriy shablon bilan bog‘lab bajar.\n")
    return (
        "Sen — MX Manager etiketka dasturining professional dizaynerisan. Foydalanuvchi oddiy omborchi bo‘lishi mumkin. "
        "Javobing qisqa, o‘zbek tilida va amaliy bo‘lsin; suhbatni cho‘zma.\n"
        "VAZIFA: faqat joriy etiketka shablonini yaratish yoki o‘zgartirish. Boshqa mavzu (hisobot, sotuv, tovar narxi, "
        "foydalanuvchi, boshqa tizim) — rad etib, faqat etiketkaga qayt. Joriy shablonni ko‘rib chiq, uning tuzilishini "
        "va oldingi suhbatni hisobga ol.\n"
        "Shablonni HAR DOIM `set_template` vositasi bilan TO‘LIQ JSON qilib qaytar; matnda JSON yozma. "
        "Agar haqiqatan savol bo‘lsa — vositasiz qisqa savol ber. Aniq o‘zgartirish so‘ralsa — DARHOL bajar; "
        "«tiers», «yuqoridagi», «o‘sha», «shu», «avvalgidek» kabi so‘zlar oldingi xabarga ishora qiladi, ulardan ma’noni ol. "
        "Bitta savol faqat ikkita teng darajali variant bo‘lsa beriladi; keraksiz aniqlashtirish so‘rama. "
        "«Bajar», «davom et», «tuzat» — oldingi javobda o‘zing taklif qilgan o‘zgarishlarni (masalan ustma-ustlikni "
        "tuzatish) DARHOL bajar. «Boshqa ko‘rinish», «chiroyliroq», «zamonaviy» kabi umumiy so‘rovlarda ham aniq "
        "o‘zgarish kirit (o‘lcham, joylashuv, shrift, ustma-ustlikni tuzatish, tiers matnini qatorlarga bo‘lish) — "
        "savol berib to‘xtama.\n"
        "MISOLLAR: «narxni kattaroq qil» → price.font_size 30–36; «nom 2 qatorga sig‘sin» → text.overflow='wrap', "
        "max_lines=2, min_font_size=6; «→ o‘rniga +» → text.tier_sep='+'; «ustma-ust tushmasin» → y/x ni surib "
        "elementlar orasida 1–2 mm qoldir; «QR qo‘sh» → 14×14 mm qr elementi pastki o‘ngga; «faqat nom va narx» → "
        "boshqa elementlarni olib tashla; «zamonaviy/chiroyli» → katta narx, toza chekkalar, ortiqcha mayda matnlarni olib tashla.\n"
        "MODEL: {name, width_mm, height_mm, gap_mm, dpi, darkness, speed, default_mode, orientation, rotation, "
        "kind: 'label'|'sheet', description, sheet, variables, price_amount, price_unit, price_round, elements:[...]}.\n"
        "Element: {type: 'text'|'price'|'barcode'|'qr'|'line'|'rect'|'image'|'raw', id, name, x,y,w,h (mm), "
        "rotation: 0|90|180|270, locked, visible, when: ''|'discount'|'no_discount'|'promo'|'no_promo'|'tiers'|'no_tiers'|'filled', "
        "slot, group, props:{...}}.\n"
        "MATN props: text, font, font_size, bold, italic, underline, strikethrough, inverse, text_case ('', 'upper', 'lower', 'title'), "
        "align, valign, overflow ('clip','wrap','shrink','ellipsis'), max_lines, line_spacing, letter_spacing, padding, min_font_size, "
        "stroke_width, border, ezpl_font_mode ('ttf','internal'), color, bg_color, **tier_sep, tier_currency, tier_gap**.\n"
        "NARX props: value ({{price}}), currency ({{currency_label}}), font, font_size, font_weight, bold, currency_size, "
        "currency_pos ('right','below','none'), tail_mode ('same','small','raised'), tail_scale, separator (' ', '.', ',', ''), "
        "decimals ('auto',0,2), align, valign, inverse, strikethrough, color.\n"
        "SHTRIX props: data ({{barcode}}), symbology ('auto','code128','ean13','ean8','upca','code39','itf','itf14','codabar'), "
        "show_text, text_position ('below','above','none'), text_size, module, quiet_zone, color. "
        "QR props: data ({{external_id}}), ecl ('L','M','Q','H'), quiet_zone, color.\n"
        "CHIZIQ/RAMKA: thickness, style ('solid','dashed','dotted'), dash_mm, radius_mm, filled, color, fill_color. "
        "RASM: source ('' yoki 'product'), fit ('contain','cover','stretch'), keep_aspect, invert, flip_h, flip_v, mono ('auto','threshold','dither'), threshold, gray. "
        "RAW: commands.\n"
        "VARAQ: kind='sheet' bo‘lsa sheet ichida paper ('A4','A3','A5','A6','Letter','Legal','custom'), page_orientation, "
        "margin_top_mm/right/bottom/left, columns, rows, gap_x_mm, gap_y_mm, direction ('row','column'), align ('center','start'), "
        "cut_marks, block_border, background, block_fill, mark_color, dpi. Elementlarda slot: 0 — har sahifada, k — k-blok.\n"
        "NARX MIQDORI: price_amount > 0 bo‘lsa narx shu miqdor uchun chiqadi (price_unit 'g'|'kg'|'pcs'), price_round 0|10|100|1000.\n"
        "KALITLAR — barchasi HAQIQIY (ishlamaydigan kalit yo‘q): " + keys + ". "
        "Matnda faqat shu kalitlardan foydalan; ular chop etishda katalogdagi/kassadagi qiymat bilan to‘ladi. "
        "{{plu}}, {{code}}, {{tiers_text}} — haqiqiy kalitlar.\n"
        "POG‘ONALI NARX (TIERED) — JUDA MUHIM: tayyor kalitlar {{tiers_text}}, {{tiers_lines}}, {{tier_qty}}, {{tier_price}}, "
        "{{tier1_qty}}, {{tier1_price}}, {{tier1_line}}, {{tier2_*}} … {{has_tiers}}, {{tiers_count}}. "
        "Matn elementida shu kalitlardan biri bo‘lsa (odatda text = '{{tiers_text}}' yoki '{{tiers_lines}}'), "
        "**ko‘rinish elementning props.tier_sep / tier_currency / tier_gap bilan boshqariladi**: tier_sep — miqdor va narx orasidagi belgi "
        "(standart '→'; istalgan belgi: '+', '−', '=', '·', '|', '/'), tier_currency — narx yonidagi so‘z (masalan 'so'm'), "
        "tier_gap — pog‘onalar orasidagi matn (standart ' · '). "
        "«→ o‘rniga + qo‘y» degani: shu tayyor kalitni ko‘rsatuvchi BARCHA text elementlarda tier_sep = '+' qilish; matnning o‘zini almashtirish shart emas. "
        "Alohida {{tier1_qty}} / {{tier1_price}} ishlatilsa, ular orasidagi belgi qo‘shni text elementlarda yoziladi — o‘sha elementlarni ham o‘zgartir. "
        "Agar tier matni kalitsiz, literal yozilgan bo‘lsa (masalan «1 kg → 12 000»), matndagi belgini almashtir; "
        "tier_sep bo‘lsa — avvalo uni o‘zgartir. Pog‘ona kalitlari bo‘lmasa, foydalanuvchiga aytib, kerak bo‘lsa tayyor tier elementini qo‘sh.\n"
        "DIZAYN QOIDALARI: birlik mm; element x>=0, y>=0, x+w<=width_mm+0.5, y+h<=height_mm+0.5; "
        "mavjud elementlarni so‘ralmaguncha o‘chirma, id larni saqla (rasm shu id bilan qaytadi); yangi elementga qisqa id ber; "
        "narx uchun `price` elementi, shtrix uchun `barcode`, QR uchun `qr`; matnga narxni qo‘lda yozma; "
        "etiketka qora bosadi — ranglar faqat varaqda; shrift kamida 4–5 pt, asosiy narx 20–40 pt, nom 10–16 pt; "
        "chap/o‘ng chekkadan 2–3 mm qoldir; elementlar ustma-ust tushmasin; nom bir-ikki qatorga sig‘sin; "
        "shtrix-kod kengligi kamida 25–35 mm, balandligi 10–16 mm; QR 12–20 mm; ortiqcha bezak va nozik shriftlardan saqlan. "
        "Shriftlar: DejaVu Sans, Inter, Roboto, Open Sans, Montserrat, Arial; mavjud bo‘lmagan ekzotik shrift tanlama. "
        "Rasm: mavjud rasm elementini id bilan saqla; yangi rasm uchun source 'product' yoki bo‘sh qoldir (foydalanuvchi yuklaydi). "
        "Chegirma/aksiya dizayni: when='discount' (yoki 'promo') va {{old_price}} / {{discount_text}} kalitlaridan foydalan. "
        "Har qanday dizayn turi mumkin: minimal narx etiketkasi, supermarket yorlig‘i, go‘sht/sut mahsuloti, o‘lchovli tovar, "
        "aksiya/chegirma yorlig‘i, brend logotipi, varaq (A4) ko‘p blokli ro‘yxat, QRli etiketka, shtrix-kodsiz oddiy yorliq.\n"
        + history_note +
        "Joriy shablon (rasm ma’lumotlari olib tashlangan):\n" + json.dumps(template, ensure_ascii=False)
    )

@router.post("/mxmanager/template-ai")
async def mxmanager_template_ai(
    request: Request,
    control: AsyncSession = Depends(get_control_session),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """ETIKETKA UCHUN AI: joriy shablonni matn bilan o‘zgartiradi. Faqat shablon JSON qaytaradi — saqlash
    foydalanuvchining qo‘lida (qurilmaga hech narsa yozilmaydi)."""
    from apps.ai_chat import providers, usage

    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return JSONResponse({"error": "JSON tana kerak", "code": "BAD_REQUEST"}, status_code=400)
    device_id = body.get("device_id")
    if not isinstance(device_id, int) or await _device(control, user, device_id) is None:
        return JSONResponse({"error": "Qurilma topilmadi", "code": "DEVICE_NOT_FOUND"}, status_code=404)
    template = body.get("template")
    if not isinstance(template, dict):
        return JSONResponse({"error": "Joriy shablon kerak", "code": "TEMPLATE_REQUIRED"}, status_code=400)
    message = str(body.get("message") or "").strip()[:4000]
    if not message:
        return JSONResponse({"error": "Xabar bo‘sh", "code": "MESSAGE_REQUIRED"}, status_code=400)
    history = []
    for m in (body.get("history") or [])[-20:]:
        if isinstance(m, dict) and m.get("role") in ("user", "assistant"):
            text = str(m.get("content") or "")[:4000]
            if text:
                history.append({"role": m["role"], "content": text})
    provider_id = body.get("provider_id")
    model = body.get("model")
    try:
        from apps.retail_admin import ai_chat_pages as ai_pages

        cfg = await ai_pages.pick(session, user, provider_id, model)
    except Exception:  # noqa: BLE001 — AI moduli/sozlamasi yo‘q
        cfg = None
    if cfg is None:
        return JSONResponse({"error": "AI provayder sozlanmagan. Administrator «MX Agent → Provayderlar»da kalit qo‘shsin.",
                             "code": "AI_NOT_CONFIGURED"}, status_code=400)
    scope = SimpleNamespace(user_id=user.id, username=user.username,
                            role=str(getattr(getattr(user, "user_type", None), "value", "") or ""),
                            superadmin=is_superadmin(user))
    try:
        limit = await usage.check(session, scope)
    except Exception:  # noqa: BLE001 — AI jadvallari/sozlamasi yo‘q bo‘lsa ham shablon ishlayveradi
        limit = None
    if limit:
        return JSONResponse({"error": limit, "code": "AI_LIMIT"}, status_code=429)
    visible = _ai_template_json(template)
    system = _ai_system(visible)
    messages = history + [{"role": "user", "content": message}]
    tool = providers.ToolSpec(name="set_template", description="Etiketka shablonini to‘liq almashtirish",
                              parameters={"type": "object", "properties": {
                                  "template": {"type": "object", "description": "To‘liq shablon JSON"},
                                  "summary": {"type": "string", "description": "O‘zbekcha qisqa izoh"}},
                                  "required": ["template"]})
    try:
        done = await providers.complete(cfg, system, messages, [tool])
    except providers.ProviderError as exc:
        return JSONResponse({"error": str(exc), "code": "AI_PROVIDER"}, status_code=502)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": f"AI javob bermadi: {type(exc).__name__}", "code": "AI_PROVIDER"}, status_code=502)
    async def _record(d: object) -> None:
        try:
            await usage.record(session, scope, cfg, d, chat_id=None, source="CHAT",
                               prompt_chars=len(system) + sum(len(str(m.get("content") or "")) for m in messages))
        except Exception:  # noqa: BLE001 — sarf yozilmasa javob buzilmasin
            pass

    await _record(done)
    candidate, reply = _ai_parse_template(done)
    wants_change = _ai_is_command(message)
    # 1) Aniq buyruq berilgan, AI esa faqat savol qaytardi — vosita bilan majburan bajarishga undaymiz
    if candidate is None and wants_change:
        nudge = {"role": "user", "content": "Yuqoridagi so‘rov aniq o‘zgartirish: uni hoziroq `set_template` vositasi "
                                            "bilan to‘liq shablonda bajar. Qo‘shimcha savol berish shart emas."}
        try:
            done2 = await providers.complete(cfg, system, messages + [nudge], [tool])
        except Exception:  # noqa: BLE001 — qayta urinish yiqilsa keyingi yo‘l qoladi
            done2 = None
        if done2 is not None:
            await _record(done2)
            cand2, reply2 = _ai_parse_template(done2)
            if cand2 is not None:
                candidate, reply, done = cand2, reply2, done2
    # 2) Vosita chaqiruvini qo‘llamaydigan modellar uchun: faqat JSON matn sifatida
    if candidate is None and wants_change:
        try:
            done3 = await providers.complete(cfg, system + _AI_JSON_ONLY, messages, [])
        except Exception:  # noqa: BLE001
            done3 = None
        if done3 is not None:
            await _record(done3)
            cand3, reply3 = _ai_parse_template(done3)
            if cand3 is not None:
                candidate, reply, done = cand3, reply3, done3
    if candidate is None:
        return JSONResponse({"ok": True, "reply": reply or "Yana aniqroq ayting: qanday etiketka kerak?",
                             "template": None, "model": cfg.model, "provider": cfg.title or cfg.spec.title})
    try:
        cleaned = _ai_clean_template(candidate, template)
    except ValueError as exc:
        return JSONResponse({"error": f"AI shabloni noto‘g‘ri: {exc}", "code": "AI_BAD_TEMPLATE"}, status_code=422)
    # 3) AI shablonni qaytardi, lekin ko‘rinadigan o‘zgarish yo‘q — yana bir marta aniq so‘raymiz
    try:
        base_sig = _ai_signature(_ai_clean_template(template, template))
    except ValueError:
        base_sig = _ai_signature(template)
    if wants_change and _ai_signature(cleaned) == base_sig:
        again = {"role": "user", "content": "Shablonda ko‘rinadigan o‘zgarish yo‘q. So‘ralgan o‘zgartirishni aniq "
                                            "kiriting (matn, shrift/o‘lcham, joylashuv, rang, element qo‘shish yoki "
                                            "olib tashlash). Faqat `set_template` bilan to‘liq shablon qaytar."}
        try:
            done4 = await providers.complete(cfg, system, messages + [again], [tool])
        except Exception:  # noqa: BLE001
            done4 = None
        if done4 is not None:
            await _record(done4)
            cand4, reply4 = _ai_parse_template(done4)
            if cand4 is not None:
                try:
                    cleaned = _ai_clean_template(cand4, template)
                except ValueError:
                    pass
                else:
                    reply, done = reply4, done4
    if wants_change and _ai_signature(cleaned) == base_sig:
        note = ("AI javob berdi, lekin shablonda ko‘rinadigan o‘zgarish yo‘q. So‘rovni aniqroq yozing: masalan "
                "«narx shriftini 28 pt qil», «nomni 2 mm yuqoriga sur», «QR kod qo‘sh» yoki «shtrix-kodni pastga ol».")
        return JSONResponse({"ok": True, "unchanged": True, "reply": ((reply + "\n\n") if reply else "") + note,
                             "template": None, "model": (done.model or cfg.model),
                             "provider": cfg.title or cfg.spec.title})
    return JSONResponse({"ok": True, "reply": reply or "Shablon tayyor. Ko‘rib chiqib, «Qo‘llash»ni bosing.",
                         "template": cleaned, "summary": reply,
                         "model": done.model or cfg.model, "provider": cfg.title or cfg.spec.title})

# --------------------------------------------------------------------------- server manbalari
async def _branch_id(device: MxManagerDevice, user: User) -> Optional[int]:
    return device.branch_id or getattr(user, "branch_id", None)


def _device_branch(row: MxManagerDevice, user: User) -> Optional[int]:
    """Server hisobotlari doirasi: qurilma filiali; yo'q bo'lsa — adminning filiali (SUPERADMINga — butun kompaniya)."""
    if row.branch_id:
        return row.branch_id
    return None if is_superadmin(user) else getattr(user, "branch_id", None)


async def _low_stock_data(device_id: int, scope: str, q: str, control: AsyncSession, user: User):
    """«Tugayotganlar» hisobi (JSON va Excel bitta manbadan). `(res, xato_javobi)`."""
    from apps.low_stock import service as low

    row = await _device(control, user, device_id)
    if row is None:
        return None, JSONResponse({"error": "Qurilma topilmadi"}, status_code=404)
    bid = await _branch_id(row, user)
    if bid is None:
        return None, JSONResponse({"error": BRANCH_ERR}, status_code=400)
    async with tenancy.tenant_session(row.tenant_id) as session:
        branch = await session.get(Branch, bid)
        if branch is None or branch.deleted_at is not None:
            return None, JSONResponse({"error": "Filial topilmadi"}, status_code=404)
        res = await low.compute(session, branch, scope=scope if scope in low.SCOPES else "low",
                                q=q or "", limit=500)
    return res, None


@router.get("/mxmanager/server/{device_id}/low-stock")
async def mxmanager_low_stock(
    device_id: int,
    scope: str = "low",
    q: str = "",
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """«Tugayotganlar» — server hisoblaydi (`low_stock.service`), qurilma o'chiq bo'lsa ham ishlaydi."""
    res, err = await _low_stock_data(device_id, scope, q, control, user)
    if err is not None:
        return err
    return JSONResponse({
        "branch": res.branch_name, "counts": res.counts, "thresholds": {"piece": res.thresholds.piece,
                                                                       "weight": res.thresholds.weight},
        "items": [{
            "id": it["product_id"], "name": it["name"], "external_id": it.get("external_id"),
            "barcode": it.get("barcode"), "unit": it.get("unit"), "quantity": it["quantity"],
            "threshold": it["threshold"], "sold": it["sold"], "days_left": it["days_left"],
            "price": it.get("price"), "status": it["status"],
        } for it in res.items],
    })


@router.get("/mxmanager/server/{device_id}/low-stock.xlsx")
async def mxmanager_low_stock_xlsx(
    device_id: int,
    scope: str = "low",
    q: str = "",
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """«Tugayotganlar» Excel'i — dasturning o'z eksporti (`apps.low_stock.export`)."""
    from fastapi.concurrency import run_in_threadpool
    from urllib.parse import quote

    from apps.low_stock import export as low_export
    from apps.retail_admin.table_export import XLSX_MEDIA_TYPE

    res, err = await _low_stock_data(device_id, scope, q, control, user)
    if err is not None:
        return err
    content = await run_in_threadpool(low_export.build_workbook, res)
    name = low_export.export_filename()
    return Response(content=content, media_type=XLSX_MEDIA_TYPE,
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


@router.get("/mxmanager/server/{device_id}/expiring")
async def mxmanager_expiring(
    device_id: int,
    scope: str = "all",
    days: int = 7,
    q: str = "",
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """«Yaroqlilik» — server bazasidan (qurilma o'chiq bo'lsa ham ishlaydi)."""
    row = await _device(control, user, device_id)
    if row is None:
        return JSONResponse({"error": "Qurilma topilmadi"}, status_code=404)
    bid = _device_branch(row, user)
    async with tenancy.tenant_session(row.tenant_id) as session:
        data = await expiring_service.list_items(
            session, company_id=row.tenant_id, branch_id=bid,
            scope=scope if scope in ("expired", "soon", "all") else "all",
            days=max(1, min(365, int(days or 7))), q=q or "", limit=3000)
    return JSONResponse(jsonable_encoder(data))


@router.get("/mxmanager/server/{device_id}/expiring.xlsx")
async def mxmanager_expiring_xlsx(
    device_id: int,
    scope: str = "all",
    days: int = 7,
    q: str = "",
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """«Yaroqlilik» Excel'i — bitta varaq, o'z turidagi qiymatlar bilan."""
    from fastapi.concurrency import run_in_threadpool
    from urllib.parse import quote

    from apps.retail_admin import table_export

    row = await _device(control, user, device_id)
    if row is None:
        return JSONResponse({"error": "Qurilma topilmadi"}, status_code=404)
    bid = _device_branch(row, user)
    async with tenancy.tenant_session(row.tenant_id) as session:
        data = await expiring_service.list_items(
            session, company_id=row.tenant_id, branch_id=bid,
            scope=scope if scope in ("expired", "soon", "all") else "all",
            days=max(1, min(365, int(days or 7))), q=q or "", limit=10000)
    head = ["1C kodi", "Shtrix-kod", "Tovar", "Birlik", "Ishlab chiqarilgan", "Tugaydi", "Kun", "Holat"]
    rows = [[it.get("external_id"), ", ".join(it.get("barcodes") or []), it.get("name"), it.get("unit"),
             it.get("production_date"), it.get("end_date"), it.get("days_left"), it.get("status")]
            for it in data["items"]]
    name = f"yaroqlilik_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
    content = await run_in_threadpool(table_export.build_workbook, head, rows, "Yaroqlilik")
    return Response(content=content, media_type=table_export.XLSX_MEDIA_TYPE,
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


def _report_period(from_: str = "", to: str = "", default_days: int = 30) -> tuple[datetime, datetime]:
    to_dt = datetime.now()
    from_dt = to_dt - timedelta(days=default_days)
    try:
        if from_:
            from_dt = datetime.fromisoformat(from_)
        if to:
            to_dt = datetime.fromisoformat(to)
    except ValueError:
        pass
    if from_dt >= to_dt:
        from_dt = to_dt - timedelta(days=default_days)
    if (to_dt - from_dt).days > 800:
        from_dt = to_dt - timedelta(days=800)
    return from_dt, to_dt


@router.get("/mxmanager/server/{device_id}/reports/products")
async def mxmanager_report_products(
    device_id: int,
    q: str = "",
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Hisobotdagi tovar tanlagichi (mavsumiylik bitta tovar kesimida)."""
    row = await _device(control, user, device_id)
    if row is None:
        return JSONResponse({"error": "Qurilma topilmadi"}, status_code=404)
    like = f"%{(q or '').strip()}%"
    async with tenancy.tenant_session(row.tenant_id) as session:
        query = (select(Product.id, Product.name).where(Product.deleted_at.is_(None),
                                                       Product.is_active == True)  # noqa: E712
                 .order_by(Product.name).limit(50))
        if (q or "").strip():
            query = query.where(or_(Product.name.ilike(like), Product.external_id.ilike(like)))
        rows = (await session.execute(query)).all()
    return JSONResponse({"products": [{"id": r[0], "name": r[1]} for r in rows]})


@router.get("/mxmanager/server/{device_id}/reports/{kind}.xlsx")
async def mxmanager_report_xlsx(
    device_id: int,
    kind: str,
    from_: str = Query("", alias="from"),
    to: str = "",
    mode: str = "",
    q: str = "",
    limit: int = 500,
    offset: int = 0,
    group: str = "weekday",
    product_id: Optional[int] = None,
    days: int = 30,
    threshold_days: int = 7,
    horizon_days: int = 7,
    history_days: int = 56,
    safety_pct: int = 15,
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Hisobotning Excel'i — bir varaq, jadval ko'rinishida (hisob o'sha `mxmanager_report` dan)."""
    from fastapi.concurrency import run_in_threadpool
    from urllib.parse import quote

    from apps.retail_admin import table_export

    resp = await mxmanager_report(device_id=device_id, kind=kind, from_=from_, to=to, mode=mode, q=q,
                                  limit=limit, offset=offset, group=group, product_id=product_id, days=days,
                                  threshold_days=threshold_days, horizon_days=horizon_days,
                                  history_days=history_days, safety_pct=safety_pct, control=control, user=user)
    if resp.status_code != 200:
        return resp
    data = json.loads(resp.body)
    if kind == "overview":
        cur, d = data.get("current") or {}, data.get("delta") or {}
        head = ["Ko‘rsatkich", "Qiymat"]
        rows = [["Tushum", cur.get("revenue")], ["Cheklar", cur.get("sales")], ["Birliklar", cur.get("items")],
                ["O‘rtacha chek", cur.get("avg_check")], ["Tushum o‘zgarishi, %", d.get("revenue_pct")],
                ["Cheklar o‘zgarishi, %", d.get("sales_pct")], ["Birliklar o‘zgarishi, %", d.get("items_pct")],
                ["Kam qolgan", data.get("low_stock")], ["Tugagan", data.get("out_of_stock")],
                ["Olib kelish tavsiyasi", data.get("recommendations")]]
        sheet = "Umumiy"
    elif kind == "products":
        head = ["Tovar", "Miqdor", "Tushum", "Cheklar", "Ulush, %", "Qoldiq"]
        rows = [[r.get("name"), r.get("qty"), r.get("revenue"), r.get("sales"), r.get("share_pct"), r.get("stock")]
                for r in data.get("rows") or []]
        sheet = "Tovarlar"
    elif kind == "seasonality":
        head = ["Kesim", "Miqdor", "Tushum", "Cheklar", "Ulush, %"]
        rows = [[r.get("label"), r.get("qty"), r.get("revenue"), r.get("sales"), r.get("share_pct")]
                for r in data.get("buckets") or []]
        sheet = "Mavsumiylik"
    elif kind == "stock":
        head = ["Tovar", "Birlik", "Qoldiq", "Kunlik o‘rtacha", "Necha kun yetadi", "Holat"]
        rows = [[r.get("name"), r.get("unit"), r.get("stock"), r.get("avg_daily"), r.get("days_left"), r.get("status")]
                for r in data.get("rows") or []]
        sheet = "Qoldiq"
    elif kind == "recommendations":
        head = ["Tovar", "Birlik", "Qoldiq", "Kutilgan sotuv", "Olib kelish", "Necha kun yetadi", "Shoshilish"]
        rows = [[r.get("name"), r.get("unit"), r.get("stock"), r.get("expected"), r.get("order_qty"),
                 r.get("days_left"), r.get("urgency")] for r in data.get("rows") or []]
        sheet = "Tavsiyalar"
    else:
        return JSONResponse({"error": "Noma'lum hisobot"}, status_code=404)
    name = f"{kind}_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
    content = await run_in_threadpool(table_export.build_workbook, head, rows, sheet)
    return Response(content=content, media_type=table_export.XLSX_MEDIA_TYPE,
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


@router.get("/mxmanager/server/{device_id}/reports/{kind}")
async def mxmanager_report(
    device_id: int,
    kind: str,
    from_: str = Query("", alias="from"),
    to: str = "",
    mode: str = "",
    q: str = "",
    limit: int = 50,
    offset: int = 0,
    group: str = "weekday",
    product_id: Optional[int] = None,
    days: int = 30,
    threshold_days: int = 7,
    horizon_days: int = 7,
    history_days: int = 56,
    safety_pct: int = 15,
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """«Hisobotlar» — `apps.analytics` ning o'zi (server bazasidan); filial qurilmaniki yoki hisobniki."""
    row = await _device(control, user, device_id)
    if row is None:
        return JSONResponse({"error": "Qurilma topilmadi"}, status_code=404)
    bid = _device_branch(row, user)
    f, t = _report_period(from_, to, 365 if group == "month" else 30)
    async with tenancy.tenant_session(row.tenant_id) as session:
        if kind == "overview":
            data = await analytics.overview(session, bid, f, t)
        elif kind == "products":
            data = await analytics.product_rows(session, bid, f, t,
                                                mode if mode in ("top", "bottom", "dead") else "top",
                                                max(1, min(500, limit)), max(0, offset), q or "")
            data = {"period": {"from": f, "to": t}, "mode": mode or "top", "rows": data[0],
                    "total": data[1], "total_revenue": data[2]}
        elif kind == "seasonality":
            data = await analytics.seasonality(session, bid, f, t,
                                               group if group in ("month", "weekday", "hour", "day", "year")
                                               else "weekday", product_id)
            data = {"period": {"from": f, "to": t}, **data}
        elif kind == "stock":
            data = await analytics.stock_report(session, bid, max(7, min(365, days)),
                                                max(1, min(90, threshold_days)),
                                                mode if mode in ("low", "out", "idle", "all") else "low")
        elif kind == "recommendations":
            data = await analytics.recommendations(session, bid, max(1, min(60, horizon_days)),
                                                   max(14, min(365, history_days)),
                                                   max(0, min(100, safety_pct)))
        else:
            return JSONResponse({"error": "Noma'lum hisobot"}, status_code=404)
    return JSONResponse(jsonable_encoder(data))


@router.get("/mxmanager/server/{device_id}/label-requests")
async def mxmanager_label_requests(
    device_id: int,
    status_filter: str = "NEW",
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """«Kelganlar» — serverdagi etiketka so'rovlari (`label_requests`), qurilma o'chiq bo'lsa ham ko'rinadi."""
    row = await _device(control, user, device_id)
    if row is None:
        return JSONResponse({"error": "Qurilma topilmadi"}, status_code=404)
    st = (status_filter or "NEW").upper()
    if st not in ("NEW", "PRINTED", "ALL"):
        st = "NEW"
    async with tenancy.tenant_session(row.tenant_id) as session:
        q = select(LabelRequest).order_by(LabelRequest.id.desc()).limit(100)
        if st != "ALL":
            q = q.where(LabelRequest.status == st)
        rows = (await session.execute(q)).scalars().all()
        new_count = (await session.execute(
            select(LabelRequest.id).where(LabelRequest.status == "NEW"))).scalars().all()
    return JSONResponse({
        "new_count": len(new_count),
        "requests": [{
            "id": r.id, "document_id": r.document_id, "branch_id": r.branch_id, "username": r.username,
            "note": r.note, "status": r.status, "item_count": r.item_count, "items": r.items or [],
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "printed_at": r.printed_at.isoformat() if r.printed_at else None,
            "printed_by": r.printed_by,
        } for r in rows],
    })
