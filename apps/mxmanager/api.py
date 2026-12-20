"""MXManager uchun ommaviy API — dastur o'zini bildiradi (egasining talabi 2026-12-10).

`POST /api/v1/mxmanager/checkin` — MXManager Omborchi hisobi bilan kirgach shu yerga o'zining
manzilini (API serveri), versiyasini va API kalitini yuboradi. Kompaniya TOKENDAN aniqlanadi,
filial esa hisobdan (`users.branch_id`) — egasi hech narsa yozmaydi.

Bu yo'l `apps/user/di.get_current_user_by_token` dagi avtomatik qayd (`presence.note`) ustiga
qo'shimcha: u yerda manzil faqat ichki tarmoq IP sidan taxmin qilinadi, bu yerda dastur o'z
manzilini ANIQ aytadi (VPN / tashqi manzil ham ishlaydi).

Javob: qurilma id si, kompaniya/filial nomi va panel manzili — dastur o'z sozlamalarida ko'rsatadi.
"""
from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.websockets import WebSocket, WebSocketDisconnect

from apps.mxmanager import presence, tunnel
from apps.user.di import get_current_user, get_current_user_by_token
from apps.user.models import User
from config import tenancy
from config.database import get_async_session

router = APIRouter(prefix="/mxmanager", tags=["MXManager"])


class CheckinIn(BaseModel):
    """Dastur o'zi haqida. Hammasi ixtiyoriy — faqat kelgani yoziladi."""

    device_uuid: str = Field("", max_length=120, description="Qurilmaning doimiy id si (o'zi yaratadi).")
    name: str = Field("", max_length=120, description="Ko'rsatiladigan nom (masalan kompyuter nomi).")
    url: str = Field("", max_length=300, description="Dasturning API manzili: http://192.168.1.50:8580")
    api_key: str = Field("", max_length=200, description="Dasturda X-Api-Key qo'yilgan bo'lsa.")
    branch_id: Optional[int] = Field(None, description="Filial (bo'sh — hisobning filiali).")
    version: str = Field("", max_length=30)
    platform: str = Field("", max_length=30)


class CheckinOut(BaseModel):
    device_id: int
    name: str
    url: str
    company_id: int
    company: str
    branch_id: Optional[int] = None
    branch: str = ""
    auto: bool = True


@router.post("/checkin", response_model=CheckinOut)
async def mxmanager_checkin(
    data: CheckinIn,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """Qurilma o'zini ro'yxatga oladi. Har chaqiruvda xavfsiz (idempotent) — qayta yuborilsa yangilanadi.

    Kompaniya token ichidan, filial esa hisobdan (yoki yuborilgan `branch_id` dan) olinadi —
    shuning uchun Omborchi hisobi bilan kirgan dastur o'zi to'g'ri filialga qo'shiladi.
    """
    from apps.mxmanager.bridge import url_problem

    if data.url and url_problem(data.url):
        raise HTTPException(status_code=400, detail=url_problem(data.url))
    try:
        dev = await presence.checkin(
            session, current_user, device_uuid=data.device_uuid, name=data.name, url=data.url,
            api_key=data.api_key, branch_id=data.branch_id, version=data.version, platform=data.platform,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    tid = int(tenancy.current_tenant_id() or dev.tenant_id)
    company = getattr(tenancy.cached_tenants().get(tid), "name", "") or ""
    branch_name = ""
    if dev.branch_id:
        from apps.branch.models import Branch

        branch = await session.get(Branch, dev.branch_id)
        branch_name = getattr(branch, "name", "") or ""
    return CheckinOut(device_id=dev.id, name=dev.name, url=dev.url, company_id=tid, company=company,
                      branch_id=dev.branch_id, branch=branch_name, auto=True)


@router.websocket("/ws")
async def mxmanager_ws(
    websocket: WebSocket,
    token: Optional[str] = Query(None),
    device: str = Query(""),
    name: str = Query(""),
    version: str = Query(""),
    platform: str = Query(""),
):
    """Qurilma bilan JONLI kanal (`apps/mxmanager/tunnel.py`): dastur o'zi chiqib ulanadi, server
    panel so'rovlarini shu yerdan yuboradi — manzil (LAN/IP) umuman kerak emas.

    Protokol: server → `{"id", "method", "path", "params", "body"}`; dastur → `{"id", "status",
    "json" | "raw_b64", "content_type"}`. `{"type": "ping"}` → `pong` (dastur yuboradi).
    """
    await websocket.accept()
    auth = websocket.headers.get("authorization") or ""
    if not token and auth.lower().startswith("bearer "):
        token = auth[7:].strip()
    tid, user = None, None
    if token:
        from apps.base.tenant_middleware import tenant_from_token

        try:
            tid, _sa = await tenant_from_token(token)
        except Exception:  # noqa: BLE001
            tid = None
        tid = tid or tenancy.effective_tenant_id()
        if tid is not None:
            try:
                async with tenancy.tenant_session(tid) as session:
                    user = await get_current_user(token, session)
            except Exception:  # noqa: BLE001
                user = None
    if tid is None or user is None:
        await websocket.close(code=4401, reason="Invalid token")
        return
    # Qurilma yozuvi: kalit dasturdan keladi (u o'zi yaratadi) yoki filial bo'yicha avtomatik
    try:
        async with tenancy.tenant_session(tid) as session:
            dev = await presence.checkin(session, user, device_uuid=device, name=name,
                                         version=version, platform=platform)
    except Exception:  # noqa: BLE001
        await websocket.close(code=4403, reason="Device could not be registered")
        return
    link = tunnel.register(dev.id, websocket)
    company = getattr(tenancy.cached_tenants().get(tid), "name", "") or ""
    try:
        await websocket.send_text(json.dumps({"type": "hello", "device_id": dev.id, "company": company,
                                             "branch_id": dev.branch_id}, ensure_ascii=False))
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if msg.get("type") == "ping":
                await websocket.send_text(json.dumps({"type": "pong"}))
                continue
            link.resolve(msg)
    except WebSocketDisconnect:
        pass
    except Exception:  # noqa: BLE001 — uzilish oddiy holat
        pass
    finally:
        tunnel.unregister(dev.id, link)
