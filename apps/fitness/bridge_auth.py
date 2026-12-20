"""Ko'prik kaliti bilan kirish (B26, Q7).

**Tor ruxsatli kalit** — `apps/kitchen/v2/delegation.py` naqshi:

  * faqat `mxfb_live_…` prefiksli Bearer; `get_current_user` uni **qabul qilmaydi** (boshqa hech
    bir yo'lda ishlamaydi);
  * har so'rovda kalit xeshi → ko'prik → kompaniya; holat `ACTIVE`, kompaniya faol va FITNES,
    `face_enabled` yoqilgan bo'lishi shart;
  * bekor qilingan kalit — 401 `BRIDGE_REVOKED`, ochiq WebSocket darhol yopiladi;
  * `PENDING` ko'prik faqat ikki yo'lga kira oladi: «meni bog'lashdimi?» va terminal ro'yxatini
    bildirish (B58). A'zo, rasm, hodisa, ish — hech biri ochiq emas.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from apps.fitness import bridge_service as bs
from apps.fitness.control_models import ACTIVE, LIVE_PREFIX, PENDING
from config import tenancy
from config.database import get_control_session

log = logging.getLogger(__name__)

BRIDGE_PREFIX = LIVE_PREFIX


@dataclass
class BridgeCtx:
    """Tekshirilgan ko'prik — yo'l funksiyalariga shu beriladi."""

    bridge_id: int
    tenant_id: int
    branch_id: Optional[int]
    row: object                      # `FitnessBridge` (markaziy baza)

    def __repr__(self) -> str:       # maxfiy ma'lumot jurnalga tushmasin
        return f"BridgeCtx(id={self.bridge_id}, tenant={self.tenant_id})"


def is_bridge_token(token: Optional[str]) -> bool:
    return bool(token) and token.startswith(BRIDGE_PREFIX)


def _deny(code: str, message: str, status: int = 401) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def bearer(request: Request) -> str:
    header = request.headers.get("authorization") or ""
    return header[7:].strip() if header.lower().startswith("bearer ") else ""


async def client_ip(request: Request) -> str:
    """Manzilni **server** ko'radi — ko'prik o'zi yubormaydi (B61). Faqat ishonchli proksidan."""
    forwarded = request.headers.get("x-forwarded-for") or ""
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    real = request.headers.get("x-real-ip") or ""
    if real:
        return real.strip()[:64]
    return (request.client.host if request.client else "")[:64]


async def get_bridge(request: Request, control: AsyncSession = Depends(get_control_session)) -> BridgeCtx:
    """Ko'prik yo'llari uchun dependency: kalit → ko'prik → kompaniya (B26)."""
    raw = bearer(request)
    if not is_bridge_token(raw):
        raise _deny("BRIDGE_KEY_INVALID", "Ko'prik kaliti kerak")
    row = await bs.by_work_key(control, raw)
    if row is None:
        raise _deny("BRIDGE_REVOKED", "Kalit bekor qilingan yoki uzilgan")
    if row.tenant_id is None:
        raise _deny("BRIDGE_PENDING", "Ko'prik hali kompaniyaga bog'lanmagan")
    tid = int(row.tenant_id)
    await check_tenant(tid)
    # So'rov aynan kalit egasining bazasiga borishi shart: `TenantMiddleware` kalitdan kompaniyani
    # aniqlaydi. Boshqa kompaniya (yoki standart kompaniya) tanlangan bo'lsa — rad etiladi, aks holda
    # bitta kalit bilan begona zal a'zolari o'qilardi yoki hodisalar boshqa bazaga tushib yo'qolardi.
    if tenancy.current_tenant_id() != tid:
        raise _deny("BRIDGE_TENANT_MISMATCH", "So'rov kalit egasi bo'lmagan kompaniyaga yo'naltirilgan",
                    status=403)
    bs.confirm_key(row)                   # kalit ishladi — ro'yxatga olish siri endi kerak emas (B58)
    await bs.touch(control, row, ip=await client_ip(request), place=_place(request))
    await control.commit()
    return BridgeCtx(bridge_id=int(row.id), tenant_id=tid, branch_id=row.branch_id, row=row)


async def check_tenant(tid: int) -> None:
    """Kompaniya faol va FITNES bo'lishi shart (HTTP va WebSocket uchun bitta qoida)."""
    tenant = await tenancy.get_tenant(tid)
    if tenant is None:
        raise _deny("BRIDGE_REVOKED", "Kompaniya topilmadi")
    if tenant.status != "active":
        # vaqtinchalik holat (masalan to'lov uchun bloklangan): 401 EMAS — ko'prik kalitini o'chirmasin,
        # kutib turib qayta ulanadi; kompaniya yoqilganda o'zi davom etadi
        raise _deny("BRIDGE_TENANT_INACTIVE", "Kompaniya hozir faol emas", status=403)
    if (tenant.business_type or "RETAIL").upper() != "FITNESS":
        raise _deny("FACE_DISABLED", "Bu kompaniya fitnes emas", status=403)


async def require_face_enabled(session: AsyncSession) -> None:
    """Yo'l faqat `face_enabled` yoqilganda ishlaydi (Q1 — standart o'chiq)."""
    from apps.fitness import bridge_sync

    if not await bridge_sync.effective_enabled(session):
        raise _deny("FACE_DISABLED", "Yuz terminali bu kompaniyada o'chirilgan", status=403)


def _place(request: Request) -> str:
    """Taxminiy joy — qo'shimcha signal, himoya emas (B61).

    Tashqi xizmatga yuborilmaydi: hozircha manzilning o'zi. Shahar aniqlash mahalliy
    ma'lumotnoma qo'shilganda shu joyda to'ldiriladi.
    """
    return ""


async def pending_bridge(request: Request, control: AsyncSession = Depends(get_control_session)) -> object:
    """`PENDING` ko'prik uchun dependency (B58): faqat sir bilan, faqat ikki yo'l.

    Kalit hali berilmagan — ko'prik o'z `uid` va `secret` juftligi bilan keladi.
    """
    body = {}
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001 — tana yo'q / buzuq
        body = {}
    uid, secret = str(body.get("uid") or ""), str(body.get("secret") or "")
    if not uid or not secret:
        raise _deny("BRIDGE_KEY_INVALID", "Ko'prik raqami va siri kerak")
    row = await bs.by_uid(control, uid)
    if row is None or row.status not in (PENDING, ACTIVE):
        raise _deny("BRIDGE_REVOKED", "Bunday ko'prik yo'q yoki uzilgan")
    if row.enroll_secret_hash != bs.hash_secret(secret):
        raise _deny("BRIDGE_KEY_INVALID", "Sir mos kelmadi")
    request.state.bridge_body = body
    return row
