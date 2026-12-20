"""Qurilmalar xatoliklari REST API + real-time WebSocket.

- `POST   /api/v1/device-errors`        — mobil/kassa xatosini yuborish (202 Accepted, 0ms kutish)
- `GET    /api/v1/device-errors`        — filtrlangan xatolar ro'yxati + statistika
- `GET    /api/v1/device-errors/stats`  — jonli hisoblagichlar
- `GET    /api/v1/device-errors/{id}`   — bitta xato tafsiloti
- `DELETE /api/v1/device-errors/{id}`   — bitta xatoni o'chirish (SUPERADMIN)
- `DELETE /api/v1/device-errors`        — qo'lda tozalash (SUPERADMIN)
- `WS     /api/v1/device-errors/ws`     — admin panel uchun real-time oqim
"""

import asyncio
import math
import time
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, Field

from apps.device_errors import service as dev_err
from apps.user.di import get_current_user, get_current_user_by_token
from apps.user.models import User, UserType
from config.database import async_session_maker

router = APIRouter(prefix="/device-errors", tags=["Device Errors"])


class DeviceErrorIn(BaseModel):
    category: str = "other"
    severity: Optional[str] = None
    code: Optional[str] = None
    message: str = ""
    barcode: Optional[str] = None
    product_name: Optional[str] = None
    screen: Optional[str] = None
    device_id: Optional[str] = None
    device_name: Optional[str] = None
    platform: Optional[str] = None
    os_version: Optional[str] = None
    app_version: Optional[str] = None
    app_name: Optional[str] = "NaqdSavdoMobile"
    ts: Optional[float] = None
    details: Optional[dict[str, Any]] = None


class DeviceErrorBatchIn(BaseModel):
    events: list[DeviceErrorIn] = Field(default_factory=list, max_length=50)


def _scope_company(user: User) -> Optional[int]:
    if user.user_type == UserType.SUPERADMIN:
        return None
    if user.user_type == UserType.ADMIN and user.company_id is not None:
        return user.company_id
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Only SUPERADMIN or company ADMIN can view device errors",
    )


def _require_superadmin(user: User) -> None:
    if user.user_type != UserType.SUPERADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only SUPERADMIN can clear device errors",
        )


def _client_ip(request: Request) -> Optional[str]:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip() or None
    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip() or None
    return request.client.host if request.client else None


def _enrich_with_user(event: dict, user: User, ip: Optional[str]) -> dict:
    enriched = dict(event)
    enriched["user_id"] = user.id
    enriched["username"] = user.username
    enriched["user_type"] = user.user_type.value if user.user_type else None
    enriched["company_id"] = user.company_id
    enriched["company_name"] = user.company_rel.name if user.company_rel else None
    enriched["branch_id"] = user.branch_id
    enriched["branch_name"] = user.branch_rel.name if user.branch_rel else None
    enriched["ip"] = ip
    return enriched


async def _ingest_events(events: list[dict]) -> None:
    for ev in events:
        try:
            await dev_err.push(ev)
        except Exception:
            pass


def _filter_rows(
    rows: list[dict],
    *,
    scope_company_id: Optional[int] = None,
    company_id: Optional[int] = None,
    category: Optional[str] = None,
    severity: Optional[str] = None,
    device_id: Optional[str] = None,
    barcode: Optional[str] = None,
    search: Optional[str] = None,
    since_minutes: Optional[int] = None,
) -> list[dict]:
    out = rows
    if scope_company_id is not None:
        out = [r for r in out if r.get("company_id") == scope_company_id]
    elif company_id is not None:
        out = [r for r in out if r.get("company_id") == company_id]

    if category and category != "all":
        cat_low = category.strip().lower()
        out = [r for r in out if (r.get("category") or "").lower() == cat_low]
    if severity and severity != "all":
        sev_low = severity.strip().lower()
        out = [r for r in out if (r.get("severity") or "").lower() == sev_low]
    if device_id:
        d_low = device_id.strip().lower()
        out = [
            r for r in out
            if d_low in str(r.get("device_id") or "").lower()
            or d_low in str(r.get("device_name") or "").lower()
            or d_low in str(r.get("username") or "").lower()
        ]
    if barcode:
        b_low = barcode.strip().lower()
        out = [r for r in out if b_low in str(r.get("barcode") or "").lower()]
    if since_minutes is not None and since_minutes > 0:
        cutoff = time.time() - since_minutes * 60
        out = [r for r in out if float(r.get("ts") or 0) >= cutoff]
    if search:
        q = search.strip().lower()
        out = [
            r for r in out
            if any(
                q in str(r.get(k) or "").lower()
                for k in (
                    "message", "code", "barcode", "product_name", "device_id",
                    "device_name", "username", "company_name", "screen", "ip", "category",
                )
            )
            or (r.get("details") and q in str(r["details"]).lower())
        ]
    return out


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def report_device_errors(
    request: Request,
    payload: dict[str, Any],
    current_user: User = Depends(get_current_user_by_token),
):
    """Bitta yoki paket (events[]) qurilma xatosini qabul qiladi.
    So'rov darhol 202 qaytaradi — mobil ilova umuman kutmaydi."""
    ip = _client_ip(request)
    raw_list: list[dict] = []
    if isinstance(payload.get("events"), list):
        batch = DeviceErrorBatchIn.model_validate(payload)
        raw_list = [ev.model_dump() for ev in batch.events]
    else:
        single = DeviceErrorIn.model_validate(payload)
        raw_list = [single.model_dump()]

    enriched = [_enrich_with_user(ev, current_user, ip) for ev in raw_list]
    if enriched:
        asyncio.create_task(_ingest_events(enriched))
    return {"accepted": len(enriched)}


@router.get("")
async def list_device_errors(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    company_id: Optional[int] = None,
    category: Optional[str] = None,
    severity: Optional[str] = None,
    device_id: Optional[str] = None,
    barcode: Optional[str] = None,
    search: Optional[str] = None,
    since_minutes: Optional[int] = None,
    current_user: User = Depends(get_current_user_by_token),
):
    scope_cid = _scope_company(current_user)
    all_rows = await dev_err.fetch(limit=dev_err.max_entries())
    scoped_all = _filter_rows(all_rows, scope_company_id=scope_cid)
    filtered = _filter_rows(
        scoped_all,
        company_id=company_id,
        category=category,
        severity=severity,
        device_id=device_id,
        barcode=barcode,
        search=search,
        since_minutes=since_minutes,
    )
    total = len(filtered)
    pages = max(1, math.ceil(total / page_size)) if total else 0
    start = (page - 1) * page_size
    storage = await dev_err.storage_name()
    return {
        "items": filtered[start : start + page_size],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
        "stats": dev_err.compute_stats(
            scoped_all,
            storage=storage,
            can_clear=current_user.user_type == UserType.SUPERADMIN,
        ),
    }


@router.get("/stats")
async def device_error_stats(
    current_user: User = Depends(get_current_user_by_token),
):
    scope_cid = _scope_company(current_user)
    rows = _filter_rows(await dev_err.fetch(limit=dev_err.max_entries()), scope_company_id=scope_cid)
    return dev_err.compute_stats(
        rows,
        storage=await dev_err.storage_name(),
        can_clear=current_user.user_type == UserType.SUPERADMIN,
    )


@router.get("/{error_id}")
async def get_device_error_detail(
    error_id: str,
    current_user: User = Depends(get_current_user_by_token),
):
    scope_cid = _scope_company(current_user)
    item = await dev_err.get_by_id(error_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Device error not found")
    if scope_cid is not None and item.get("company_id") != scope_cid:
        raise HTTPException(status_code=404, detail="Device error not found")
    return item


@router.delete("/{error_id}")
async def delete_device_error(
    error_id: str,
    current_user: User = Depends(get_current_user_by_token),
):
    _require_superadmin(current_user)
    deleted = await dev_err.delete_by_id(error_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Device error not found")
    return {"deleted": deleted}


@router.delete("")
async def clear_device_errors(
    category: Optional[str] = None,
    device_id: Optional[str] = None,
    current_user: User = Depends(get_current_user_by_token),
):
    _require_superadmin(current_user)
    if not category and not device_id:
        deleted = await dev_err.clear()
        return {"deleted": deleted}

    def _pred(r: dict) -> bool:
        if category and category != "all" and (r.get("category") or "").lower() != category.strip().lower():
            return False
        if device_id and device_id.strip().lower() not in str(r.get("device_id") or "").lower():
            return False
        return True

    deleted = await dev_err.delete_matching(_pred)
    await dev_err.hub.broadcast_control({"type": "cleared", "category": category, "device_id": device_id})
    return {"deleted": deleted}


@router.websocket("/ws")
async def device_errors_ws(ws: WebSocket, token: str = Query("")):
    """Admin panel uchun real-time WebSocket: yangi qurilma xatolari darhol keladi."""
    if not token:
        await ws.close(code=4401)
        return

    try:
        async with async_session_maker() as session:
            user = await get_current_user(token=token, session=session)
        scope_cid = _scope_company(user)
    except Exception:
        await ws.close(code=4403)
        return

    await dev_err.hub.connect(ws, scope_cid)
    try:
        rows = _filter_rows(await dev_err.fetch(limit=dev_err.max_entries()), scope_company_id=scope_cid)
        await ws.send_json({
            "type": "hello",
            "stats": dev_err.compute_stats(
                rows,
                storage=await dev_err.storage_name(),
                can_clear=user.user_type == UserType.SUPERADMIN,
            ),
        })
        while True:
            try:
                msg = await asyncio.wait_for(ws.receive_text(), timeout=30.0)
                if msg == "ping":
                    await ws.send_text("pong")
            except asyncio.TimeoutError:
                await ws.send_json({"type": "heartbeat", "ts": time.time()})
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        dev_err.hub.disconnect(ws)
