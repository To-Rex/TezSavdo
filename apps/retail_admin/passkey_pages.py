"""Retail admin — «Profil va passkey» sahifasi va passkey yo'llari (`docs/PASSKEY.md`).

* `GET  /retail-admin/profile` — men kimman (ism, login, rol, kompaniya) + passkey'larim: qo'shish, nomini
  o'zgartirish, o'chirish. HAR ROLGA ochiq (`di.SECTION_ALIASES`: `profile` → bosh sahifa bo'limi).
* `POST /retail-admin/passkey/register/options|verify` — kirgan foydalanuvchi O'ZIGA passkey qo'shadi; yaqinda
  kirmagan bo'lsa (`service.FRESH_SECONDS`) parolni qayta so'raydi.
* `POST /retail-admin/passkey/login/options|verify` — login sahifasidan, login so'ralmaydi (discoverable passkey,
  brauzerning avtoto'ldirishi ham — `mediation: "conditional"`). Muvaffaqiyatda sessiya cookie'si va yo'nalish
  FAQAT `routes.login_response` dan (parol bilan kirish bilan bitta yo'l) — bu yerda alohida cookie yozilmaydi.
* `POST /retail-admin/passkey/{id}/rename|delete` — faqat o'z passkey'i.

Hamma o'zgartiruvchi yo'l JSON va `Origin` tekshiruvi bilan (CSRF). MX Agent orqali chaqirilmaydi
(`apps/ai_chat/actions.EXCLUDED`).
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.passkey import service
from apps.passkey.control_models import LOGIN, REGISTER
from apps.passkey.service import PasskeyError
from apps.retail_admin.di import ALLOWED_ROLES, get_admin_user, is_superadmin, role_value
from apps.retail_admin.routes import ROLE_LABELS, _redirect, _render, login_response
from apps.user import avatar
from apps.user.models import User
from config import tenancy
from config.database import get_async_session, get_control_session
from config.redis import rate_limit_check

router = APIRouter(prefix="/retail-admin", tags=["Retail Admin"], include_in_schema=False)
_log = logging.getLogger("tezsavdo.passkey")

#: JSON tanasi chegarasi — passkey javobi bir necha KB
MAX_BODY = 64 * 1024


async def _body(request: Request) -> dict:
    if "application/json" not in (request.headers.get("content-type") or "").lower():
        raise PasskeyError("BAD_REQUEST", "So'rov JSON ko'rinishida bo'lsin.", 415)
    try:
        size = int(request.headers.get("content-length") or 0)
    except ValueError:
        size = 0
    if size > MAX_BODY:
        raise PasskeyError("BAD_REQUEST", "So'rov juda katta.", 413)
    try:
        data = await request.json()
    except Exception:  # noqa: BLE001
        raise PasskeyError("BAD_REQUEST", "So'rov tanasi noto'g'ri.")
    return data if isinstance(data, dict) else {}


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


async def _limit(key: str, count: int, seconds: int) -> None:
    if not await rate_limit_check(f"ratelimit:passkey:{key}", max_requests=count, window_seconds=seconds):
        raise PasskeyError("RATE_LIMITED", "Juda ko'p urinish. Bir oz kutib, qayta urinib ko'ring.", 429)


def _ts(value) -> str | None:
    return value.strftime("%d.%m.%Y %H:%M") if value else None


# ---------------------------------------------------------------- profil sahifasi

@router.get("/profile", response_class=HTMLResponse)
async def profile_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Profil: men kimman va mening passkey'larim (har rol o'zinikini boshqaradi)."""
    rp = service.available(request)
    owner, owner_error = None, None
    try:
        owner = await service.owner_of(request, user, session)
    except PasskeyError as exc:
        owner_error = exc.message
    items = await service.list_for(control, owner) if owner else []
    role = role_value(user)
    central = getattr(user, "_control_row", None) is not None
    tid = tenancy.current_tenant_id()
    tenant = tenancy.cached_tenants().get(tid) if tid else None
    branch_name = None
    if not central and getattr(user, "branch_id", None):
        from apps.branch.models import Branch
        branch_name = (await session.execute(select(Branch.name).where(Branch.id == user.branch_id))).scalar_one_or_none()
    full_name = " ".join(x for x in (getattr(user, "first_name", None), getattr(user, "last_name", None)) if x) or None
    # Surat versiyasi — bazadan yangi (sessiya keshi eski bo'lsa ham profil darhol to'g'ri ko'rsatsin)
    if central:
        avatar_ts = getattr(getattr(user, "_control_row", None), "avatar_updated_at", None)
    else:
        avatar_ts = (await session.execute(
            select(User.avatar_updated_at).where(User.id == user.id))).scalar_one_or_none()
        user.avatar_updated_at = avatar_ts
    me = {
        "name": full_name or user.username, "has_name": bool(full_name), "username": user.username,
        "email": getattr(user, "email", None) or "", "role": role,
        "role_label": ("Markaziy superadmin" if central else ROLE_LABELS.get(role, role.title())),
        "central": central, "company": None if central else (tenant.name if tenant else None),
        "branch": branch_name, "avatar_url": avatar.url_for_user(user),
    }
    passkeys = [{
        "id": c.id, "name": c.name, "device": c.device or "", "created": _ts(c.created_at),
        "last_used": _ts(c.last_used_at), "rp_id": c.rp_id, "here": bool(rp and c.rp_id == rp.rp_id),
        "synced": bool(c.backed_up), "credential_id": c.credential_id,
    } for c in items]
    return _render(request, "profile.html", user, me=me, passkeys=passkeys, rp=rp, owner_error=owner_error,
                   fresh=service.session_is_fresh(request), max_passkeys=service.MAX_PER_ACCOUNT,
                   name_max=service.NAME_MAX)


# ---------------------------------------------------------------- profil surati

def _avatar_owner(user: User) -> tuple[str, Optional[int], int]:
    """Surat egasi: markaziy superadmin — CONTROL, kompaniya xodimi — TENANT (joriy kompaniya)."""
    row = getattr(user, "_control_row", None)
    if row is not None:
        return avatar.CONTROL, None, int(row.id)
    uid = getattr(user, "id", None)
    tid = tenancy.current_tenant_id() or getattr(user, "company_id", None) or tenancy.effective_tenant_id()
    if uid is None or tid is None:
        raise HTTPException(status_code=403, detail="Profil surati uchun hisob aniqlanmadi.")
    return avatar.TENANT, int(tid), int(uid)


async def _write_avatar_meta(user: User, session: AsyncSession, control: AsyncSession,
                             when: Optional[datetime]) -> None:
    """`avatar_updated_at` ni bazaga yozadi (markaziy yoki tenant) va sessiya keshini tazalaydi."""
    row = getattr(user, "_control_row", None)
    if row is not None:
        cu = (await control.execute(
            select(tenancy.ControlUser).where(tenancy.ControlUser.id == int(row.id))
        )).scalar_one_or_none()
        if cu is None:
            raise HTTPException(status_code=401, detail="Hisob topilmadi. Qaytadan kiring.")
        cu.avatar_updated_at = when
        await control.commit()
        return
    db_user = (await session.execute(
        select(User).where(User.id == int(user.id), User.deleted_at.is_(None))
    )).scalar_one_or_none()
    if db_user is None:
        raise HTTPException(status_code=401, detail="Hisob topilmadi. Qaytadan kiring.")
    db_user.avatar_updated_at = when
    await session.commit()
    from apps.user.di import invalidate_user_session

    await invalidate_user_session(user.id)


def _avatar_image_response(request: Request, data: Optional[bytes]):
    if not data:
        raise HTTPException(status_code=404, detail="Profil surati yo'q")
    etag = avatar.etag_of(data)
    headers = {"ETag": etag, "Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"}
    if (request.headers.get("if-none-match") or "") == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=data, media_type="image/webp", headers=headers)


@router.get("/profile/avatar")
async def profile_avatar_image(
    request: Request,
    user: User = Depends(get_admin_user),
):
    """Kirgan foydalanuvchining O'Z profil surati (WEBP). Boshqa odamning surati ochilmaydi."""
    kind, tid, uid = _avatar_owner(user)
    return _avatar_image_response(request, await avatar.fetch_bytes(kind, tid, uid))


@router.get("/users/{user_id:int}/avatar")
async def user_avatar_image(
    user_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Xodimlar ro'yxatidagi profil surati — joriy kompaniya doirasida (bo'lim huquqi `users`)."""
    target = (await session.execute(
        select(User).where(User.id == user_id, User.deleted_at.is_(None))
    )).scalar_one_or_none()
    cid = None if is_superadmin(user) else getattr(user, "company_id", None)
    if target is None or (cid is not None and target.company_id != cid):
        raise HTTPException(status_code=404, detail="Foydalanuvchi topilmadi")
    if not getattr(target, "avatar_updated_at", None):
        raise HTTPException(status_code=404, detail="Profil surati yo'q")
    tid = tenancy.current_tenant_id() or tenancy.effective_tenant_id() or target.company_id
    if tid is None:
        raise HTTPException(status_code=404, detail="Profil surati yo'q")
    return _avatar_image_response(request, await avatar.fetch_bytes(avatar.TENANT, int(tid), int(target.id)))


@router.get("/superadmins/{superadmin_id:int}/avatar")
async def superadmin_avatar_image(
    superadmin_id: int,
    request: Request,
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Superadminlar ro'yxatidagi surat — faqat markaziy SUPERADMIN ko'radi (bo'lim `superadmins`)."""
    if not (is_superadmin(user) and getattr(user, "company_id", None) is None):
        raise HTTPException(status_code=403, detail="Bu bo'lim faqat markaziy SUPERADMIN uchun")
    target = (await control.execute(
        select(tenancy.ControlUser).where(tenancy.ControlUser.id == superadmin_id)
    )).scalar_one_or_none()
    if target is None or not getattr(target, "avatar_updated_at", None):
        raise HTTPException(status_code=404, detail="Profil surati yo'q")
    return _avatar_image_response(request, await avatar.fetch_bytes(avatar.CONTROL, None, int(target.id)))


@router.get("/customers/avatar/{account_id:int}")
async def admin_customer_avatar(
    account_id: int,
    request: Request,
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Admin panel «Mijozlar» ro'yxatidagi global hisob surati — bo'lim `customers` huquqi bilan.
    SUPERADMIN hamma hisobni, boshqa rollar faqat joriy kompaniyaga bog'langan hisobni ko'radi."""
    from apps.customer.control_models import CustomerAccount, CustomerCompanyLink

    acc = await control.get(CustomerAccount, account_id)
    if acc is None or not getattr(acc, "avatar_updated_at", None):
        raise HTTPException(status_code=404, detail="Profil surati yo'q")
    if not is_superadmin(user):
        tid = tenancy.current_tenant_id()
        if tid is None:
            raise HTTPException(status_code=404, detail="Profil surati yo'q")
        link = (await control.execute(
            select(CustomerCompanyLink.id).where(
                CustomerCompanyLink.account_id == account_id,
                CustomerCompanyLink.tenant_id == tid,
            ).limit(1)
        )).first()
        if link is None:
            raise HTTPException(status_code=404, detail="Profil surati yo'q")
    data = await avatar.fetch_bytes(avatar.CUSTOMER, None, int(acc.id))
    return _avatar_image_response(request, data)


@router.post("/profile/avatar")
async def profile_avatar_upload(
    photo: Optional[UploadFile] = File(None),
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Profil suratini yuklash / almashtirish (PNG, JPEG, WEBP, GIF; 5 MB gacha)."""
    if photo is None or not getattr(photo, "filename", None):
        return _redirect("/profile#profil-surati", err="Rasm faylini tanlang.")
    try:
        kind, tid, uid = _avatar_owner(user)
        data = await photo.read(avatar.MAX_BYTES + 1)
        if len(data) > avatar.MAX_BYTES:
            return _redirect("/profile#profil-surati",
                             err=f"Profil surati juda katta — chegara {avatar.MAX_BYTES // (1024 * 1024)} MB.")
        await avatar.store_bytes(kind, tid, uid, data)
        await _write_avatar_meta(user, session, control, datetime.now())
    except HTTPException as exc:
        if exc.status_code >= 500:
            _log.warning("profil surati yuklanmadi: %s", exc.detail)
        return _redirect("/profile#profil-surati", err=str(exc.detail))
    except Exception:  # noqa: BLE001 — sahifa yiqilmasin, sabab ko'rsatiladi
        _log.exception("profil surati yuklanmadi")
        return _redirect("/profile#profil-surati", err="Profil surati yuklanmadi. Qayta urinib ko'ring.")
    finally:
        try:
            await photo.close()
        except Exception:  # noqa: BLE001
            pass
    return _redirect("/profile#profil-surati", msg="Profil surati yangilandi.")


@router.post("/profile/avatar/delete")
async def profile_avatar_delete(
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Profil suratini olib tashlash — o'rniga bosh harflar qaytadi."""
    try:
        kind, tid, uid = _avatar_owner(user)
        await avatar.delete_bytes(kind, tid, uid)
        await _write_avatar_meta(user, session, control, None)
    except HTTPException as exc:
        return _redirect("/profile#profil-surati", err=str(exc.detail))
    except Exception:  # noqa: BLE001
        _log.exception("profil surati o'chirilmadi")
        return _redirect("/profile#profil-surati", err="Profil surati o'chirilmadi. Qayta urinib ko'ring.")
    return _redirect("/profile#profil-surati", msg="Profil surati o'chirildi.")


# ---------------------------------------------------------------- ro'yxatdan o'tkazish

@router.post("/passkey/register/options")
async def passkey_register_options(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Yangi passkey uchun brauzer parametrlari (challenge). Yaqinda kirilmagan bo'lsa — parol talab qilinadi."""
    rp = service.relying_party(request)
    service.ensure_same_origin(request, rp)
    data = await _body(request)
    owner = await service.owner_of(request, user, session)
    if not service.session_is_fresh(request):
        password = str(data.get("password") or "")
        if not password:
            raise PasskeyError("REAUTH_REQUIRED", "Xavfsizlik uchun parolingizni kiriting.", 403)
        await _limit(f"reauth:{owner.kind}:{owner.tenant_id or 0}:{owner.user_id}", 5, 300)
        if not await service.password_ok(owner, password):
            raise PasskeyError("REAUTH_FAILED", "Parol noto'g'ri.", 403)
    await _limit(f"reg:{owner.kind}:{owner.tenant_id or 0}:{owner.user_id}", 20, 300)
    options = await service.registration_options(control, rp, owner)
    await control.commit()
    return {"ok": True, "publicKey": options}


@router.post("/passkey/register/verify")
async def passkey_register_verify(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Brauzer yaratgan passkey'ni tekshirib saqlaydi (egasi — kirgan foydalanuvchi)."""
    rp = service.relying_party(request)
    service.ensure_same_origin(request, rp)
    data = await _body(request)
    owner = await service.owner_of(request, user, session)
    credential = data.get("credential")
    try:
        row = await service.take_challenge(control, credential, purpose=REGISTER, rp=rp)
    finally:
        await control.commit()          # challenge bir martalik — natija qanday bo'lsa ham qaytmaydi
    item = await service.finish_registration(control, rp, owner, credential, row, data.get("name"),
                                             request.headers.get("user-agent") or "")
    await control.commit()
    _log.info("passkey qo'shildi: #%s %s:%s:%s (%s)", item.id, owner.kind, owner.tenant_id, owner.user_id, rp.rp_id)
    return {"ok": True, "id": item.id, "name": item.name, "device": item.device}


# ---------------------------------------------------------------- kirish

@router.post("/passkey/login/options")
async def passkey_login_options(
    request: Request,
    control: AsyncSession = Depends(get_control_session),
):
    """Login sahifasi: login so'ramasdan passkey bilan kirish uchun challenge."""
    rp = service.relying_party(request)
    service.ensure_same_origin(request, rp)
    await _limit(f"login-opt:{_ip(request)}", 30, 60)
    options = await service.login_options(control, rp)
    await control.commit()
    return {"ok": True, "publicKey": options}


@router.post("/passkey/login/verify")
async def passkey_login_verify(
    request: Request,
    control: AsyncSession = Depends(get_control_session),
):
    """Passkey javobini tekshiradi → parol bilan kirishdagi bilan BIR XIL sessiya (`login_response`)."""
    rp = service.relying_party(request)
    service.ensure_same_origin(request, rp)
    await _limit(f"login:{_ip(request)}", 20, 60)
    data = await _body(request)
    credential = data.get("credential")
    try:
        await service.take_challenge(control, credential, purpose=LOGIN, rp=rp)
    finally:
        await control.commit()          # challenge bir martalik
    item, found = await service.finish_login(control, rp, credential)
    if found.user is None or found.user.user_type not in ALLOWED_ROLES:
        raise PasskeyError("ACCOUNT_BLOCKED", "Bu hisob bilan panelga kirib bo'lmaydi.", 403)
    await control.commit()
    redirect = login_response(request, found)
    out = JSONResponse({"ok": True, "redirect": redirect.headers.get("location", "/retail-admin/")})
    # Cookie(lar) aynan `login_response` yozganicha — sessiya qoidasi bitta joyda qoladi
    for key, value in redirect.raw_headers:
        if key.lower() == b"set-cookie":
            out.raw_headers.append((key, value))
    _log.info("passkey bilan kirish: #%s %s:%s:%s (%s)", item.id, item.owner_kind, item.tenant_id, item.user_id, rp.rp_id)
    return out


# ---------------------------------------------------------------- boshqarish

@router.post("/passkey/{credential_pk:int}/rename")
async def passkey_rename(
    credential_pk: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """O'z passkey'ining nomini o'zgartirish."""
    rp = service.relying_party(request)
    service.ensure_same_origin(request, rp)
    data = await _body(request)
    owner = await service.owner_of(request, user, session)
    item = await service.rename(control, owner, credential_pk, data.get("name"))
    await control.commit()
    return {"ok": True, "id": item.id, "name": item.name}


@router.post("/passkey/{credential_pk:int}/delete")
async def passkey_delete(
    credential_pk: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """O'z passkey'ini o'chirish — shu qurilmadan passkey bilan kirish darhol to'xtaydi."""
    rp = service.relying_party(request)
    service.ensure_same_origin(request, rp)
    await _body(request)
    owner = await service.owner_of(request, user, session)
    item = await service.remove(control, owner, credential_pk)
    await control.commit()
    _log.info("passkey o'chirildi: #%s %s:%s:%s", item.id, owner.kind, owner.tenant_id, owner.user_id)
    return {"ok": True, "id": item.id, "credential_id": item.credential_id, "rp_id": item.rp_id}
