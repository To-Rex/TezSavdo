"""Kitchen v2 — hisobot boti uchun faqat o'qish kaliti (CR9). Qoidalar — `apps/kitchen/v2/delegation.py`.

Kalitni faqat kompaniya EGASI (OWNER roli, o'z JWT si bilan) yaratadi; ro'yxat va bekor qilish — egasi yoki SUPERADMIN
(shu kompaniya doirasida). Delegatsiya kaliti, API kalit va boshqa rollar bu yo'llarni ishlata olmaydi. Har yaratish —
yangi kalit (aylantirish: yangisini oling, eskisini bekor qiling); xom kalit javobda bir marta, qayta ko'rsatilmaydi
(shu sabab Idempotency-Key replay'i yo'q — maxfiy kalit javob keshida saqlanmasin).
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Body, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from apps.kitchen.v2 import delegation as DL
from apps.kitchen.v2 import errors as E
from apps.kitchen.v2.schemas import DelegationIn
from apps.kitchen.v2.transport import Role, role_of
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType
from config import tenancy
from config.database import get_async_session

router = APIRouter()


def _manager(user: User, *, issue: bool) -> int:
    """Egasi (yoki ro'yxat / bekor qilishda SUPERADMIN). Delegatsiya / API kalit bilan — 403. Qaytaradi: tenant id."""
    if getattr(user, "_delegation_perms", None) is not None or user.id is None:
        raise E.forbidden("OWNER_REQUIRED", "Kalitni faqat egasi o'z hisobi bilan boshqaradi")
    tid = tenancy.current_tenant_id()
    if user.user_type == UserType.SUPERADMIN:
        if issue:
            raise E.forbidden("OWNER_REQUIRED", "Kalitni kompaniya egasi o'zi yaratadi")
    elif role_of(user) != Role.OWNER or user.company_id is None:
        raise E.forbidden("OWNER_REQUIRED", "Kalitni faqat kompaniya egasi boshqaradi")
    if tid is None:
        raise E.bad("TENANT_REQUIRED", "Kompaniya aniqlanmadi")
    return int(tid)


@router.post("/bot-delegation", status_code=201, summary="Hisobot boti uchun faqat o'qish kaliti (CR9)")
async def issue_delegation(
    body: Optional[DelegationIn] = Body(None),
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
):
    """Javobdagi `bot_client_token` FAQAT shu yerda ko'rinadi (bazada SHA-256). Ruxsatlar: `reports.read`,
    `attendance.report`, `catalog.read`, `branches.list` — faqat GET, faqat hisobot / menyu yo'llari. Muddati
    `validity_days` (1–365, standart 365). Egasi bloklansa / roli tushirilsa / kompaniya bloklansa — kalit o'zi bekor."""
    tid = _manager(user, issue=True)
    body = body or DelegationIn()
    raw, row = await DL.issue(tenant_id=tid, company_id=int(user.company_id), owner_user_id=int(user.id),
                              owner_username=user.username, client_name=body.client_name, validity_days=body.validity_days)
    return {"company_id": row.company_id, "bot_client_token": raw, "token_id": row.token_id,
            "expires_at": row.expires_at.isoformat(), "permissions": list(row.permissions), "client_name": row.client_name,
            "allowed_paths": sorted(DL.ALLOWED_ROUTES)}


@router.get("/bot-delegation", summary="Hisobot boti kalitlari ro'yxati (CR9)")
async def list_delegations(user: User = Depends(get_current_user_by_token)):
    """Xom kalit qaytarilmaydi — `prefix` (boshi), holat, muddat, oxirgi foydalanish (vaqt, IP, soni)."""
    tid = _manager(user, issue=False)
    return {"items": [DL.out(d) for d in await DL.list_for(tid)]}


@router.delete("/bot-delegation/{token_id}", summary="Hisobot boti kalitini bekor qilish (CR9)")
async def revoke_delegation(token_id: str, user: User = Depends(get_current_user_by_token)):
    """Darhol kuchga kiradi (keyingi so'rov 401). Takror bekor qilish — o'sha javob (200)."""
    tid = _manager(user, issue=False)
    row = await DL.revoke(tid, token_id, reason="OWNER_REVOKED", by=user.username)
    if row is None:
        raise E.not_found("Kalit topilmadi", "DELEGATION_NOT_FOUND")
    return DL.out(row)
