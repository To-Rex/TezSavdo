"""Hisobot boti uchun faqat o'qish kaliti (CR9, `docs/KITCHEN_V2.md` §8).

Egasi (OWNER roli: ADMIN / CEO) o'z JWT si bilan `POST /kitchen/v2/bot-delegation` → xom kalit `mxb_live_…` (bir marta
ko'rsatiladi, bazada faqat SHA-256). Kalit bilan:

* faqat GET / HEAD va faqat `ALLOWED_ROUTES` dagi kitchen v2 yo'llari (kontekst, filiallar, hisobot, davomat hisoboti,
  menyu, kategoriyalar) — boshqa har qanday yo'l va usul 403 `DELEGATION_SCOPE` (WebSocket, chop agenti, retail API ham);
* ruxsatlar `PERMISSIONS` bilan kesishadi (`Ctx.limit`) — yozish, to'lov, joy bo'shatish, foydalanuvchi boshqaruvi YO'Q;
* har so'rovda egasi tekshiriladi: hisobi bor va faol, roli hali OWNER, kompaniyasi shu va bloklanmagan; bittasi buzilsa
  kalit DARHOL bekor qilinadi (`revoked_reason`) — 401;
* har so'rov API logida (`actor`: `BOT_DELEGATION`, `token_id`, `company_id`; manzil, vaqt, IP — log yozuvining o'zida),
  kalitda `last_used_at` / `last_used_ip` / `use_count`.

Xom kalit oddiy `get_current_user` (WebSocket, ixtiyoriy kirish va boshqa yo'llar) orqali kirmaydi — faqat
`get_current_user_by_token` so'rov bilan birga tekshiradi.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Optional

from fastapi import HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.kitchen.v2.delegation_models import KitchenBotDelegation
from config import tenancy

PREFIX = "mxb_"                       # aniqlash: shu bilan boshlangan Bearer — delegatsiya kaliti
LIVE_PREFIX = "mxb_live_"
ACTOR_TYPE = "BOT_DELEGATION"
PERMISSIONS = ("attendance.report", "branches.list", "catalog.read", "reports.read")
_KV = "/api/v1/kitchen/v2"
ALLOWED_ROUTES = frozenset({
    f"{_KV}/context",                                   # rol, ruxsatlar (kesishgan), filial
    f"{_KV}/branches",                                  # branches.list
    f"{_KV}/reports/summary",                           # reports.read
    f"{_KV}/reports/top-products",                      # reports.read, kitchen sales only
    f"{_KV}/company-profile",                           # catalog.read, own company, public fields only
    f"{_KV}/attendance/sessions",                       # attendance.report
    f"{_KV}/menu",                                      # catalog.read
    f"{_KV}/catalog/categories",                        # catalog.read
})
_SAFE = ("GET", "HEAD")


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.strip().encode()).hexdigest()


def is_delegation_token(token: Optional[str]) -> bool:
    return bool(token) and token.startswith(PREFIX)


def out(d: KitchenBotDelegation, *, now: Optional[datetime] = None) -> dict:
    now = now or datetime.now()
    state = d.status if d.status != "ACTIVE" else ("EXPIRED" if d.expires_at <= now else "ACTIVE")
    return {"token_id": d.token_id, "prefix": d.prefix, "client_name": d.client_name, "company_id": d.company_id,
            "owner_user_id": d.owner_user_id, "permissions": list(d.permissions or []), "status": state,
            "created_at": d.created_at.isoformat() if d.created_at else None,
            "expires_at": d.expires_at.isoformat() if d.expires_at else None,
            "revoked_at": d.revoked_at.isoformat() if d.revoked_at else None, "revoked_reason": d.revoked_reason,
            "last_used_at": d.last_used_at.isoformat() if d.last_used_at else None, "last_used_ip": d.last_used_ip,
            "use_count": int(d.use_count or 0)}


async def issue(*, tenant_id: int, company_id: int, owner_user_id: int, owner_username: Optional[str],
                client_name: str, validity_days: int) -> tuple[str, KitchenBotDelegation]:
    raw = LIVE_PREFIX + secrets.token_hex(24)
    row = KitchenBotDelegation(
        token_id="del_" + secrets.token_hex(6), token_hash=hash_token(raw), prefix=raw[:len(LIVE_PREFIX) + 8],
        tenant_id=tenant_id, company_id=company_id, owner_user_id=owner_user_id, owner_username=owner_username,
        client_name=client_name.strip(), permissions=list(PERMISSIONS), status="ACTIVE",
        expires_at=datetime.now() + timedelta(days=int(validity_days)), use_count=0)
    async with tenancy.control_session() as control:
        control.add(row)
        await control.commit()
        await control.refresh(row)
    return raw, row


async def list_for(tenant_id: int) -> list[KitchenBotDelegation]:
    async with tenancy.control_session() as control:
        return list((await control.execute(select(KitchenBotDelegation).where(KitchenBotDelegation.tenant_id == tenant_id)
                                           .order_by(KitchenBotDelegation.id.desc()))).scalars().all())


async def revoke(tenant_id: int, token_id: str, *, reason: str, by: Optional[str]) -> Optional[KitchenBotDelegation]:
    async with tenancy.control_session() as control:
        row = (await control.execute(select(KitchenBotDelegation).where(
            KitchenBotDelegation.token_id == token_id, KitchenBotDelegation.tenant_id == tenant_id))).scalar_one_or_none()
        if row is None:
            return None
        if row.status == "ACTIVE":
            row.status, row.revoked_at, row.revoked_reason, row.revoked_by = "REVOKED", datetime.now(), reason[:60], by
            await control.commit()
            await control.refresh(row)
        return row


async def _revoke_row(row_id: int, reason: str) -> None:
    async with tenancy.control_session() as control:
        row = await control.get(KitchenBotDelegation, row_id)
        if row is not None and row.status == "ACTIVE":
            row.status, row.revoked_at, row.revoked_reason, row.revoked_by = "REVOKED", datetime.now(), reason, "system"
            await control.commit()


async def tenant_of(raw: str) -> Optional[int]:
    """Tenant middleware uchun: faol kalitning kompaniyasi (muddati / holati keyin to'liq tekshiriladi)."""
    async with tenancy.control_session() as control:
        row = (await control.execute(select(KitchenBotDelegation).where(
            KitchenBotDelegation.token_hash == hash_token(raw)))).scalar_one_or_none()
    return row.tenant_id if row is not None and row.status == "ACTIVE" else None


def _deny(code: str, message: str, status: int = 403) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _route_path(request: Request) -> Optional[str]:
    route = request.scope.get("route")
    return getattr(route, "path", None)


async def authenticate(raw: str, request: Request, session: AsyncSession):
    """Delegatsiya kaliti → egasining User obyekti (ruxsatlari `PERMISSIONS` bilan cheklangan). Xato — HTTPException."""
    from apps.kitchen.v2.transport import Role, role_of
    from apps.user.di import _resolve_user_by_id, account_block_reason
    from apps.user.models import UserStatus

    now = datetime.now()
    async with tenancy.control_session() as control:
        row = (await control.execute(select(KitchenBotDelegation).where(
            KitchenBotDelegation.token_hash == hash_token(raw)))).scalar_one_or_none()
        if row is None or row.status != "ACTIVE" or row.expires_at <= now:
            raise _deny("DELEGATION_INVALID", "Kalit noto'g'ri, bekor qilingan yoki muddati o'tgan", 401)
        if tenancy.current_tenant_id() != row.tenant_id:
            raise _deny("DELEGATION_INVALID", "Kalit noto'g'ri, bekor qilingan yoki muddati o'tgan", 401)
        # Faqat o'qish va faqat ruxsat etilgan hisobot / menyu yo'llari
        if request.method not in _SAFE or _route_path(request) not in ALLOWED_ROUTES:
            raise _deny("DELEGATION_SCOPE", "Hisobot boti kaliti faqat hisobot va menyuni o'qiy oladi")
        row_id, owner_id, company_id, token_id = row.id, row.owner_user_id, row.company_id, row.token_id
        perms = frozenset(row.permissions or ()) & frozenset(PERMISSIONS)
        ip = request.client.host if request.client else None
        if row.last_used_at is None or (now - row.last_used_at).total_seconds() > 60 or row.last_used_ip != ip:
            row.last_used_at, row.last_used_ip = now, ip
        row.use_count = int(row.use_count or 0) + 1
        try:
            await control.commit()
        except Exception:  # noqa: BLE001 — statistika; kirishga ta'sir qilmasin
            await control.rollback()

    # Egasiga bog'lanish: hisob faol, roli OWNER, kompaniyasi shu va bloklanmagan — aks holda kalit darhol bekor
    user = await _resolve_user_by_id(owner_id, session)
    reason = None
    if user is None or getattr(user, "deleted_at", None) is not None:
        reason = "OWNER_NOT_FOUND"
    elif getattr(user.user_status, "value", user.user_status) != UserStatus.ACTIVE.value:
        reason = "OWNER_INACTIVE"
    elif user.company_id != company_id:
        reason = "OWNER_COMPANY_CHANGED"
    else:
        try:
            if role_of(user) != Role.OWNER:
                reason = "OWNER_DEMOTED"
        except Exception:  # noqa: BLE001 — kitchen v2 ga mos bo'lmagan rol
            reason = "OWNER_DEMOTED"
        if reason is None and await account_block_reason(user, session):
            reason = "COMPANY_BLOCKED"
    if reason is not None:
        await _revoke_row(row_id, reason)
        raise _deny("DELEGATION_REVOKED", "Kalit bekor qilindi: egasi hisobi o'zgargan yoki kompaniya bloklangan", 401)

    user._delegation_perms = perms
    request.state.api_actor = {"type": ACTOR_TYPE, "token_id": token_id, "company_id": company_id}
    return user
