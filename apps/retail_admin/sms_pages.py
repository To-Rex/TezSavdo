"""Retail admin — «SMS shlyuzi» (Xabarchi): kompaniya o'z API kalitini ulaydi **yoki** umumiy shlyuzni yoqadi
(Telegram kuryer boti modeli); yoqish/o'chirish, sinov SMS, mijozga buyurtma holati SMS'lari (bayroqlar),
yuborilganlar ro'yxati (holat, sabab), Xabarchi bilan jonli tekshiruv. Ro'yxatda kompaniya mijozlariga ketgan
tasdiqlash kodi SMS'lari ham bor (matni kod bilan) — faqat SUPERADMIN / ADMIN / MANAGER / SUPERVISOR ga. SUPERADMIN: `/sms/global` — umumiy
shlyuzning o'zi (kalit, holat, qaysi kompaniyalar foydalanmoqda, OTP statistikasi). Mantiq `apps/sms/service.py`."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.retail_admin.di import can_write, get_admin_user
from apps.retail_admin.routes import READONLY_ERR, _redirect, _render
from apps.sms import service, xabarchi
from apps.sms.control_models import MESSAGE_KINDS
from apps.sms.xabarchi import XabarchiError
from apps.user.models import User, UserType
from config import tenancy
from config.database import get_control_session

router = APIRouter(prefix="/retail-admin", tags=["Retail Admin"], include_in_schema=False)

KIND_LABELS = {
    "OTP": "Tasdiqlash kodi", "ORDER_ACCEPTED": "Buyurtma qabul qilindi", "ORDER_READY": "Buyurtma tayyor",
    "ORDER_COURIER": "Kuryerda", "ORDER_DELIVERED": "Yetkazildi", "ORDER_CANCELLED": "Bekor qilindi",
    "TEST": "Sinov", "MANUAL": "Qo'lda",
}
NOTIFY_FLAGS = (
    ("notify_accepted", "Buyurtma qabul qilindi", "Kassir buyurtmani qabul qilganda (ACCEPTED)."),
    ("notify_ready", "Buyurtma tayyor", "«Tayyor» bosilganda — mijoz olib ketishi yoki kuryer kutishi haqida."),
    ("notify_courier", "Kuryer oldi", "Kuryer «Olaman» bosganda — kuryer ismi bilan."),
    ("notify_delivered", "Yetkazildi", "Kuryer yoki kassir «Yetkazildi / olib ketdi» qilganda."),
    ("notify_cancelled", "Bekor qilindi", "Buyurtma bekor qilinganda."),
)


# Mijozlarga ketgan tasdiqlash kodi SMS'larini (OTP) kompaniya sahifasida ko'radigan rollar
OTP_VIEW_ROLES = frozenset({"SUPERADMIN", "ADMIN", "MANAGER", "SUPERVISOR"})


def _is_super(user: User) -> bool:
    return user.user_type == UserType.SUPERADMIN


def can_see_otp(user: User) -> bool:
    role = getattr(user, "user_type", None)
    return str(getattr(role, "value", role) or "").upper() in OTP_VIEW_ROLES


def _flag(form, name: str) -> bool:
    return str(form.get(name) or "").strip().lower() in ("1", "on", "true", "yes")


# ---------- kompaniya sahifasi ----------
@router.get("/sms", response_class=HTMLResponse)
async def sms_page(request: Request, control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    tid = tenancy.current_tenant_id()
    gw = await service.get_gateway(control, tid) if tid else None
    global_gw = await service.get_global(control)
    shared = service.is_shared(gw)
    pair = await service.runtime(control, tid) if tid else None
    qp = request.query_params
    live = None
    if qp.get("check") == "1" and pair is not None:
        live = await service.live_check(pair[1])
    kind = qp.get("kind") or None
    status = qp.get("status") or None
    # Tasdiqlash kodlari (OTP): faqat rahbar rollarga, faqat shu kompaniya mijozlariga ketganlari (matn kod bilan)
    show_otp = can_see_otp(user)
    otp_people = await service.company_otp_phones(control, tid) if (tid and show_otp) else {}
    if kind == "OTP" and not show_otp:
        kind = None
    messages = await service.recent(control, tid, kind=kind if kind in MESSAGE_KINDS else None,
                                    status=status if status in ("SENT", "FAILED") else None,
                                    otp_phones=otp_people.keys()) if tid else []
    st = await service.stats(control, tid) if tid else {"sent_today": 0, "failed_today": 0, "sent_month": 0, "total": 0, "last": None}
    company_name = (await control.execute(select(tenancy.Tenant.name).where(tenancy.Tenant.id == tid))).scalar_one_or_none() if tid else None
    return _render(request, "sms.html", user, gw=gw, global_gw=global_gw, shared=shared, active=pair is not None, live=live,
                   company_name=company_name or "Kompaniya",
                   messages=messages, stats=st, kind_filter=kind or "", status_filter=status or "", kind_labels=KIND_LABELS,
                   show_otp=show_otp, otp_people=otp_people,
                   notify_flags=NOTIFY_FLAGS, is_super=_is_super(user), default_base=xabarchi.DEFAULT_BASE_URL,
                   has_tenant=tid is not None)


@router.post("/sms/key")
async def sms_key(api_key: str = Form(...), base_url: str = Form(""), device_id: str = Form(""),
                  control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    """Kompaniya o'z Xabarchi kalitini kiritadi (tekshiriladi, shifrlab saqlanadi, shlyuz yoqiladi)."""
    if not can_write(user):
        return _redirect("/sms", err=READONLY_ERR)
    tid = tenancy.current_tenant_id()
    if tid is None:
        return _redirect("/sms", err="Avval kompaniya tanlang")
    try:
        gw = await service.save_key(control, tid, api_key, base_url=base_url, device_id=device_id, created_by=user.id)
    except XabarchiError as e:
        return _redirect("/sms", err=f"Kalit qabul qilinmadi: {xabarchi.explain(e)}")
    await control.commit()
    return _redirect("/sms", msg=f"Kalit saqlandi ({gw.key_hint}) — shlyuz yoqildi, «Sinov SMS» bilan tekshiring")


@router.post("/sms/use-shared")
async def sms_use_shared(control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    if not can_write(user):
        return _redirect("/sms", err=READONLY_ERR)
    tid = tenancy.current_tenant_id()
    if tid is None:
        return _redirect("/sms", err="Avval kompaniya tanlang")
    g = await service.get_global(control)
    if g is None or not g.api_key_enc:
        return _redirect("/sms", err="Umumiy shlyuz hali sozlanmagan — SUPERADMIN ga murojaat qiling yoki o'z kalitingizni kiriting")
    await service.use_shared(control, tid, created_by=user.id)
    await control.commit()
    note = "" if g.status == "ENABLED" else " (umumiy shlyuz hozir o'chirilgan — SUPERADMIN yoqgach SMS'lar ketadi)"
    return _redirect("/sms", msg=f"Umumiy SMS shlyuzi yoqildi{note}")


@router.post("/sms/use-own")
async def sms_use_own(control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    if not can_write(user):
        return _redirect("/sms", err=READONLY_ERR)
    tid = tenancy.current_tenant_id()
    gw = await service.get_gateway(control, tid) if tid else None
    if gw is None or not service.is_shared(gw):
        return _redirect("/sms", err="Kompaniya umumiy shlyuzda emas")
    has_key = await service.use_own(control, gw)
    await control.commit()
    if has_key:
        return _redirect("/sms", msg=f"O'z kalitingiz ({gw.key_hint}) bilan ishlash yoqildi")
    return _redirect("/sms", msg="O'z kalitingizga o'tdingiz — Xabarchi API kalitini kiriting")


@router.post("/sms/enable")
async def sms_enable(control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    return await _toggle(control, user, True)


@router.post("/sms/disable")
async def sms_disable(control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    return await _toggle(control, user, False)


async def _toggle(control: AsyncSession, user: User, enabled: bool, *, tid: Optional[int] = None, back: str = "/sms"):
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    tid = tid if tid is not None else tenancy.current_tenant_id()
    gw = await service.get_gateway(control, tid) if tid is not None else None
    if gw is None:
        return _redirect(back, err="Shlyuz hali sozlanmagan")
    try:
        await service.set_enabled(control, gw, enabled)
    except XabarchiError as e:
        return _redirect(back, err=e.message)
    await control.commit()
    return _redirect(back, msg="SMS shlyuzi yoqildi" if enabled else "SMS shlyuzi o'chirildi — SMS'lar ketmaydi")


@router.post("/sms/settings")
async def sms_settings(request: Request, control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    """Bildirishnoma bayroqlari, yuboruvchi nomi, qurilma."""
    if not can_write(user):
        return _redirect("/sms", err=READONLY_ERR)
    tid = tenancy.current_tenant_id()
    gw = await service.get_gateway(control, tid) if tid else None
    if gw is None:
        return _redirect("/sms", err="Avval shlyuzni ulang (kalit kiriting yoki umumiyni yoqing)")
    form = await request.form()
    flags = {name: _flag(form, name) for name, _l, _h in NOTIFY_FLAGS}
    await service.update_settings(control, gw, sender_name=str(form.get("sender_name") or ""),
                                  device_id=str(form.get("device_id") or "") if not service.is_shared(gw) else None, **flags)
    await control.commit()
    return _redirect("/sms", msg="Sozlamalar saqlandi")


@router.post("/sms/forget-key")
async def sms_forget_key(control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    if not can_write(user):
        return _redirect("/sms", err=READONLY_ERR)
    tid = tenancy.current_tenant_id()
    gw = await service.get_gateway(control, tid) if tid else None
    if gw is None or not gw.api_key_enc:
        return _redirect("/sms", err="Saqlangan kalit yo'q")
    await service.forget_key(control, gw)
    await control.commit()
    return _redirect("/sms", msg="Kalit o'chirildi — shlyuz o'chiq")


@router.post("/sms/test")
async def sms_test(phone: str = Form(...), text: str = Form(""), control: AsyncSession = Depends(get_control_session),
                   user: User = Depends(get_admin_user)):
    """Haqiqiy sinov SMS (Xabarchi limitidan hisoblanadi)."""
    return await _test(control, user, tenancy.current_tenant_id(), phone, text, back="/sms")


async def _test(control: AsyncSession, user: User, tid: Optional[int], phone: str, text: str, *, back: str):
    if not can_write(user):
        return _redirect(back, err=READONLY_ERR)
    if tid is None:
        return _redirect(back, err="Avval kompaniya tanlang")
    if service.norm_phone(phone) is None:
        return _redirect(back, err="Telefon raqam noto'g'ri — +998901234567 ko'rinishida kiriting")
    body = (text or "").strip() or "TezSavdo: SMS shlyuzi sinovi — xabar yetib keldi."
    pair = await service.runtime(control, tid) if tid != service.GLOBAL_TID else None
    if tid == service.GLOBAL_TID:
        g = await service.global_runtime(control)
        pair = (g, g) if g is not None else None
    if pair is None:
        return _redirect(back, err="Shlyuz yoqilmagan yoki kalit yo'q")
    msg = await service.send(control, tid, phone, body, kind="TEST", priority="urgent", created_by=user.id, pair=pair)
    await control.commit()
    if msg is None or msg.status != "SENT":
        return _redirect(back, err=f"SMS yuborilmadi: {msg.fail_reason if msg else 'shlyuz yo‘q'}")
    return _redirect(back, msg=f"Sinov SMS yuborildi → {msg.phone} (Xabarchi #{msg.provider_message_id or '—'}, {msg.provider_status or 'qabul qilindi'})")


# ---------- umumiy shlyuz (SUPERADMIN) ----------
def _super_only(user: User):
    return None if _is_super(user) else _redirect("/sms", err="Umumiy shlyuzni faqat SUPERADMIN boshqaradi")


@router.get("/sms/global", response_class=HTMLResponse)
async def sms_global_page(request: Request, control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    denied = _super_only(user)
    if denied is not None:
        return denied
    gw = await service.get_global(control)
    live = await service.live_check(gw) if request.query_params.get("check") == "1" else None
    companies = await service.shared_companies(control)
    st = await service.stats(control, service.GLOBAL_TID)
    messages = await service.recent(control, service.GLOBAL_TID, limit=40)
    return _render(request, "sms_global.html", user, gw=gw, live=live, companies=companies, stats=st, messages=messages,
                   kind_labels=KIND_LABELS, default_base=xabarchi.DEFAULT_BASE_URL)


@router.post("/sms/global/key")
async def sms_global_key(api_key: str = Form(...), base_url: str = Form(""), device_id: str = Form(""),
                         control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    denied = _super_only(user)
    if denied is not None:
        return denied
    try:
        gw = await service.save_key(control, service.GLOBAL_TID, api_key, base_url=base_url, device_id=device_id, created_by=user.id)
    except XabarchiError as e:
        return _redirect("/sms/global", err=f"Kalit qabul qilinmadi: {xabarchi.explain(e)}")
    await control.commit()
    return _redirect("/sms/global", msg=f"Umumiy kalit saqlandi ({gw.key_hint}) — shlyuz yoqildi")


@router.post("/sms/global/enable")
async def sms_global_enable(control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    denied = _super_only(user)
    return denied if denied is not None else await _toggle(control, user, True, tid=service.GLOBAL_TID, back="/sms/global")


@router.post("/sms/global/disable")
async def sms_global_disable(control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    denied = _super_only(user)
    return denied if denied is not None else await _toggle(control, user, False, tid=service.GLOBAL_TID, back="/sms/global")


@router.post("/sms/global/test")
async def sms_global_test(phone: str = Form(...), text: str = Form(""), control: AsyncSession = Depends(get_control_session),
                          user: User = Depends(get_admin_user)):
    denied = _super_only(user)
    return denied if denied is not None else await _test(control, user, service.GLOBAL_TID, phone, text, back="/sms/global")


@router.post("/sms/global/settings")
async def sms_global_settings(request: Request, control: AsyncSession = Depends(get_control_session), user: User = Depends(get_admin_user)):
    denied = _super_only(user)
    if denied is not None:
        return denied
    gw = await service.get_global(control)
    if gw is None:
        return _redirect("/sms/global", err="Avval kalit kiriting")
    form = await request.form()
    await service.update_settings(control, gw, sender_name=str(form.get("sender_name") or ""),
                                  device_id=str(form.get("device_id") or ""), base_url=str(form.get("base_url") or ""))
    await control.commit()
    return _redirect("/sms/global", msg="Sozlamalar saqlandi")
