"""Rahbar tasdig'i granti: amalga bog'lash va bir martalik ishlatish.

Kassa dasturi himoyalangan amaldan oldin rahbar (yoki asosiy kassir) login-parolini
`POST /authentication/verify-supervisor` ga yuboradi va javobda qisqa grant oladi. Kassa tasdiqni
ANIQ AMAL uchun so'rasa (`action`), grant shu amalga bog'lanadi (`act`) va BIR MARTALIK bo'ladi
(`once`): amal bajarilgach grantning raqami (`jti`) `supervisor_grant_uses` ga yoziladi — o'sha
grant boshqa hech narsani ochmaydi, keyingi safar login-parol yana kiritiladi. Boshqa amal uchun
berilgan grant rad etiladi. `action` siz so'ralgan grant (eski kassa versiyalari) avvalgidek amal
qiladi — o'rnatilgan kassalar yangilanmaguncha ishlashda davom etadi.
"""
from __future__ import annotations

from typing import Iterable, Optional

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from apps.user.jwt_handler import verify_supervisor_grant
from apps.user.models import SupervisorGrantUse, UserType
from config import tenancy

ACTION_RETURN = "return"
ACTION_SHIFT_OPEN = "shift_open"
ACTION_SHIFT_CLOSE = "shift_close"
ACTION_X_REPORT = "x_report"
ACTION_Z_REPORT = "z_report"
ACTION_BRANCH_REPORT = "branch_report"

# Qaytarishni tasdiqlay oladiganlar: o'zi qaytara oladigan rollar + supervayzer; asosiy kassir — belgisi bo'yicha
RETURN_APPROVER_TYPES = (UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER, UserType.CEO, UserType.SUPERVISOR)

GRANT_MISSING = "Rahbar tasdig'i kerak (X-Supervisor-Grant)"
GRANT_INVALID = "Rahbar granti yaroqsiz yoki muddati o'tgan — qayta tasdiqlang"
GRANT_FOREIGN = "Rahbar granti boshqa kompaniyaniki"
GRANT_OTHER_ACTION = "Bu tasdiq boshqa amal uchun berilgan — qayta tasdiqlang"
GRANT_USED = "Bu tasdiq allaqachon ishlatilgan — login va parol qayta kiritilsin"
RETURN_GRANT_MISSING = ("Qaytarish faqat asosiy kassir yoki rahbar tasdig'i bilan: asosiy kassir, supervayzer, "
                        "menejer yoki admin login-parolini kiritib tasdiqlaydi")


def read_grant(token: Optional[str], *, actions: Iterable[str], legacy: bool = True) -> dict:
    """Grantni tekshiradi: imzo, muddat, turi, kompaniya va amal. `actions` — shu joy qabul qiladigan
    amallar; amalsiz (eski kassa) grant `legacy` bo'lsa o'tadi. Mos kelmasa — 403."""
    payload = verify_supervisor_grant(token) if token else None
    if not payload:
        raise HTTPException(status_code=403, detail=GRANT_INVALID if token else GRANT_MISSING)
    tid = tenancy.current_tenant_id()
    if not payload.get("sa") and tid is not None and payload.get("tid") != tid:
        raise HTTPException(status_code=403, detail=GRANT_FOREIGN)
    act = payload.get("act")
    if act is None:
        if not legacy:
            raise HTTPException(status_code=403, detail=GRANT_OTHER_ACTION)
    elif act not in set(actions):
        raise HTTPException(status_code=403, detail=GRANT_OTHER_ACTION)
    return payload


def approver_id(payload: dict) -> Optional[int]:
    """Tasdiqlagan hisobning shu kompaniya bazasidagi id si (markaziy SUPERADMIN — None)."""
    sub = payload.get("sub")
    if payload.get("sa") or not str(sub or "").isdigit():
        return None
    return int(sub)


def approver_name(payload: dict) -> str:
    return str(payload.get("name") or payload.get("username") or "")[:150]


async def use_grant(session: AsyncSession, payload: dict, *, cashier_id: Optional[int], used_for: str) -> None:
    """Bir martalik grantni ishlatilgan deb yozadi — amalning o'zi bilan bitta tranzaksiyada (amal
    bajarilmasa, yozuv ham qolmaydi va tasdiq kuyib ketmaydi). Ilgari ishlatilgan bo'lsa — 403.
    Eski (amalsiz) grant hech narsa yozmaydi."""
    if not payload.get("once"):
        return
    jti = str(payload.get("jti") or "")
    if not jti:
        raise HTTPException(status_code=403, detail=GRANT_INVALID)
    try:
        async with session.begin_nested():
            session.add(SupervisorGrantUse(
                jti=jti[:64], action=str(payload.get("act") or "")[:30], approver_id=approver_id(payload),
                approver_name=approver_name(payload) or None, cashier_id=cashier_id, used_for=used_for[:150] or None,
            ))
    except IntegrityError:
        raise HTTPException(status_code=403, detail=GRANT_USED)
