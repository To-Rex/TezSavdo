"""SMS shlyuzi xizmati: kompaniya o'z kaliti (OWN) yoki umumiy (SHARED → GLOBAL) — Telegram kuryer boti modeli.

Yuborishning yagona yo'li — `send()`: shlyuzni aniqlaydi, Xabarchi'ga yuboradi, `sms_messages` ga yozadi,
hisoblagichlarni yangilaydi. Xato SMS'ni chaqirgan asosiy ishni (buyurtma, OTP) hech qachon buzmaydi —
`send_in_background` alohida control sessiyada, istisnolar faqat logga.
"""
from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timedelta
from typing import Collection, Optional

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.apikey.service import decrypt_key, encrypt_key
from apps.sms import xabarchi
from apps.sms.control_models import (
    GLOBAL_TENANT_ID, MESSAGE_KINDS, PRIORITIES, SmsGateway, SmsMessage,
)
from apps.sms.xabarchi import XabarchiError, mask_key
from config import tenancy

log = logging.getLogger("sms")
GLOBAL_TID = GLOBAL_TENANT_ID
TEXT_MAX = 1000

# Buyurtma hodisasi (picking_service.notify `action`) → SMS turi va shlyuzdagi bayroq
ORDER_EVENTS: dict[str, tuple[str, str]] = {
    "accepted": ("ORDER_ACCEPTED", "notify_accepted"),
    "ready": ("ORDER_READY", "notify_ready"),
    "courier": ("ORDER_COURIER", "notify_courier"),
    "delivered": ("ORDER_DELIVERED", "notify_delivered"),
    "cancelled": ("ORDER_CANCELLED", "notify_cancelled"),
}


# ---------- shlyuz qatorlari ----------
async def get_gateway(control: AsyncSession, tid: int) -> Optional[SmsGateway]:
    return (await control.execute(select(SmsGateway).where(SmsGateway.tenant_id == tid))).scalar_one_or_none()


async def get_global(control: AsyncSession) -> Optional[SmsGateway]:
    return await get_gateway(control, GLOBAL_TID)


def is_shared(gw: Optional[SmsGateway]) -> bool:
    return gw is not None and gw.kind == "SHARED"


def has_key(gw: Optional[SmsGateway]) -> bool:
    return gw is not None and bool(gw.api_key_enc)


def key_of(gw: SmsGateway) -> str:
    return decrypt_key(gw.api_key_enc) if gw.api_key_enc else ""


def client_of(gw: SmsGateway) -> xabarchi.XabarchiClient:
    return xabarchi.api_for(key_of(gw), gw.base_url or None)


async def runtime(control: AsyncSession, tid: int) -> Optional[tuple[SmsGateway, SmsGateway]]:
    """Kompaniya uchun hozir ishlayotgan shlyuz: (kompaniya qatori, kalit egasi qatori).
    OWN — ikkalasi bir xil; SHARED — kalit umumiy qatorda (u ham ENABLED bo'lsin). Yo'q bo'lsa None — SMS ketmaydi."""
    gw = await get_gateway(control, tid)
    if gw is None or gw.status != "ENABLED":
        return None
    if gw.kind == "SHARED":
        g = await get_global(control)
        if g is None or g.status != "ENABLED" or not g.api_key_enc:
            return None
        return gw, g
    if not gw.api_key_enc:
        return None
    return gw, gw


async def global_runtime(control: AsyncSession) -> Optional[SmsGateway]:
    g = await get_global(control)
    return g if (g is not None and g.status == "ENABLED" and g.api_key_enc) else None


async def save_key(control: AsyncSession, tid: int, api_key: str, *, base_url: str = "", device_id: str = "",
                   created_by: Optional[int]) -> SmsGateway:
    """Kalitni Xabarchi'da tekshirib (ro'yxat so'rovi) saqlaydi va shlyuzni yoqadi. Umumiydan o'z kalitiga o'tish ham shu."""
    api_key = (api_key or "").strip()
    if len(api_key) < 12 or " " in api_key:
        raise XabarchiError("invalid_key", "API kalit ko'rinishi noto'g'ri — Xabarchi panelidagi «API» bo'limidan `xab_live_…` kalitni nusxalang")
    check = await xabarchi.api_for(api_key, base_url or None).check()
    if not check["ok"]:
        raise XabarchiError(check.get("code") or "auth_error", check["error"] or "Kalit qabul qilinmadi")
    gw = await get_gateway(control, tid)
    if gw is None:
        gw = SmsGateway(tenant_id=tid, created_by=created_by)
        control.add(gw)
    gw.api_key_enc = encrypt_key(api_key)
    gw.key_hint = mask_key(api_key)
    gw.base_url = xabarchi.normalize_base(base_url) if (base_url or "").strip() else ""
    gw.device_id = (device_id or "").strip() or None
    gw.kind = "GLOBAL" if tid == GLOBAL_TID else "OWN"
    gw.status, gw.last_error, gw.last_error_at, gw.enabled_at = "ENABLED", None, None, datetime.now()
    await control.flush()
    return gw


async def use_shared(control: AsyncSession, tid: int, *, created_by: Optional[int]) -> SmsGateway:
    """Kompaniya umumiy shlyuzga o'tadi (o'z kaliti saqlanib qoladi — qaytish oson)."""
    gw = await get_gateway(control, tid)
    if gw is None:
        gw = SmsGateway(tenant_id=tid, created_by=created_by)
        control.add(gw)
    gw.kind, gw.status, gw.last_error, gw.enabled_at = "SHARED", "ENABLED", None, datetime.now()
    await control.flush()
    return gw


async def use_own(control: AsyncSession, gw: SmsGateway) -> bool:
    """Umumiydan o'z kalitiga qaytish. Qaytadi: kalit bormi (yo'q bo'lsa admin kalit kiritadi — shlyuz o'chiq turadi)."""
    gw.kind, gw.last_error = "OWN", None
    gw.status = "ENABLED" if gw.api_key_enc else "DISABLED"
    if gw.status == "ENABLED":
        gw.enabled_at = datetime.now()
    await control.flush()
    return bool(gw.api_key_enc)


async def set_enabled(control: AsyncSession, gw: SmsGateway, enabled: bool) -> SmsGateway:
    if enabled and gw.kind != "SHARED" and not gw.api_key_enc:
        raise XabarchiError("no_key", "Avval API kalitini kiriting")
    gw.status = "ENABLED" if enabled else "DISABLED"
    if enabled:
        gw.enabled_at, gw.last_error = datetime.now(), None
    await control.flush()
    return gw


async def update_settings(control: AsyncSession, gw: SmsGateway, *, sender_name: Optional[str] = None,
                          device_id: Optional[str] = None, base_url: Optional[str] = None, **flags) -> SmsGateway:
    """Bildirishnoma bayroqlari (`notify_*`), yuboruvchi nomi, qurilma, manzil."""
    if sender_name is not None:
        gw.sender_name = sender_name.strip()[:60]
    if device_id is not None:
        gw.device_id = device_id.strip()[:64] or None
    if base_url is not None:
        gw.base_url = xabarchi.normalize_base(base_url) if base_url.strip() else ""
    for name, value in flags.items():
        if name.startswith("notify_") and hasattr(gw, name):
            setattr(gw, name, bool(value))
    await control.flush()
    return gw


async def forget_key(control: AsyncSession, gw: SmsGateway) -> None:
    """Kalitni o'chirish — shlyuz o'chadi (umumiy shlyuzni yoqgan kompaniyalar OWN bo'lsa ta'sir yo'q)."""
    gw.api_key_enc, gw.key_hint, gw.status = "", "", "DISABLED"
    await control.flush()


# ---------- yuborish ----------
_PHONE_RE = re.compile(r"\D+")


def norm_phone(raw: str) -> Optional[str]:
    """`+998 90 123-45-67` → `+998901234567`; 9 xonali → 998 qo'shiladi; 7–15 raqam bo'lmasa None."""
    digits = _PHONE_RE.sub("", raw or "")
    if len(digits) == 9:
        digits = "998" + digits
    elif len(digits) == 10 and digits.startswith("8"):
        digits = "998" + digits[1:]
    if not 7 <= len(digits) <= 15:
        return None
    return "+" + digits


def _bump(gw: SmsGateway, ok: bool, reason: Optional[str]) -> None:
    now = datetime.now()
    if ok:
        gw.sent_count = int(gw.sent_count or 0) + 1
        gw.last_sent_at = now
    else:
        gw.failed_count = int(gw.failed_count or 0) + 1
        gw.last_error, gw.last_error_at = (reason or "xato")[:500], now


async def send(control: AsyncSession, tid: int, phone: str, text: str, *, kind: str = "MANUAL",
               priority: str = "transactional", ref_kind: Optional[str] = None, ref_id: Optional[int] = None,
               created_by: Optional[int] = None, pair: Optional[tuple[SmsGateway, SmsGateway]] = None) -> Optional[SmsMessage]:
    """Bitta SMS. Shlyuz yo'q/o'chiq — None (hech narsa yozilmaydi). Aks holda `sms_messages` qatori: SENT yoki FAILED.
    Chaqiruvchi `control.commit()` qiladi."""
    pair = pair or await runtime(control, tid)
    if pair is None:
        return None
    gw, owner = pair
    to = norm_phone(phone)
    kind = kind if kind in MESSAGE_KINDS else "MANUAL"
    priority = priority if priority in PRIORITIES else "transactional"
    text = (text or "").strip()[:TEXT_MAX]
    msg = SmsMessage(tenant_id=tid, gateway_tenant_id=owner.tenant_id, phone=to or (phone or "")[:32], text=text,
                     kind=kind, priority=priority, ref_kind=ref_kind, ref_id=ref_id, created_by=created_by)
    control.add(msg)
    if not to or not text:
        msg.status, msg.fail_reason = "FAILED", "invalid_phone: raqam yoki matn bo'sh/noto'g'ri"
        _bump(gw, False, msg.fail_reason)
        await control.flush()
        return msg
    try:
        created = await client_of(owner).send([to], text, priority=priority, device_id=owner.device_id)
        first = created[0] if created else {}
        msg.status = "SENT"
        msg.provider_message_id = str(first.get("id")) if first.get("id") is not None else None
        msg.provider_status = (first.get("status") or None)
        msg.segments = int(first.get("segments") or 1)
        if first.get("status") == "failed":
            msg.status, msg.fail_reason = "FAILED", str(first.get("failReason") or "failed")
    except XabarchiError as e:
        msg.status, msg.fail_reason = "FAILED", f"{e.code}: {xabarchi.explain(e)}"[:300]
    ok = msg.status == "SENT"
    _bump(gw, ok, msg.fail_reason)
    if owner is not gw:
        _bump(owner, ok, msg.fail_reason)
    await control.flush()
    return msg


async def send_in_background(tid: int, phone: str, text: str, **kw) -> Optional[SmsMessage]:
    """Alohida control sessiyada yuborib commit qiladi; har qanday xato faqat logga (asosiy ishni buzmaydi)."""
    try:
        async with tenancy.control_session() as control:
            msg = await send(control, tid, phone, text, **kw)
            await control.commit()
            if msg is not None and msg.status != "SENT":
                log.warning("SMS yuborilmadi (tenant %s, %s): %s", tid, msg.phone, msg.fail_reason)
            return msg
    except Exception as exc:  # noqa: BLE001
        log.warning("SMS yuborishda xato (tenant %s, %s): %s", tid, phone, exc)
        return None


# ---------- OTP (mijoz ilovasi; kompaniyaga bog'lanmagan — umumiy shlyuz) ----------
async def otp_configured() -> bool:
    try:
        async with tenancy.control_session() as control:
            return await global_runtime(control) is not None
    except Exception:  # noqa: BLE001
        return False


async def send_otp(phone: str, text: str) -> bool:
    """Umumiy shlyuz orqali tasdiqlash kodi. False — umumiy shlyuz yo'q (chaqiruvchi eski yo'lga qaytadi)."""
    async with tenancy.control_session() as control:
        g = await global_runtime(control)
        if g is None:
            return False
        msg = await send(control, GLOBAL_TID, phone, text, kind="OTP", priority="urgent", ref_kind="OTP", pair=(g, g))
        await control.commit()
        return msg is not None and msg.status == "SENT"


# ---------- buyurtma hodisalari ----------
def _money(v) -> str:
    try:
        n = int(round(float(v or 0)))
    except (TypeError, ValueError):
        return str(v)
    return f"{n:,}".replace(",", " ")


def order_text(kind: str, name: str, order, **extra) -> str:
    oid = order.id
    if kind == "ORDER_ACCEPTED":
        return f"{name}: #{oid} buyurtmangiz qabul qilindi. Summa: {_money(order.total_amount)} so'm."
    if kind == "ORDER_READY":
        tail = "tez orada kuryer yetkazadi." if getattr(order, "address", None) else "olib ketishingiz mumkin."
        return f"{name}: #{oid} buyurtmangiz tayyor — {tail}"
    if kind == "ORDER_COURIER":
        who = extra.get("courier_name") or getattr(order, "courier_name", None)
        return f"{name}: #{oid} buyurtmangiz kuryerda{(' (' + who + ')') if who else ''} — yo'lda."
    if kind == "ORDER_DELIVERED":
        return f"{name}: #{oid} buyurtmangiz yetkazildi. Xaridingiz uchun rahmat!"
    if kind == "ORDER_CANCELLED":
        return f"{name}: #{oid} buyurtmangiz bekor qilindi."
    return f"{name}: #{oid} buyurtma — {kind}"


async def sender_name(control: AsyncSession, gw: SmsGateway, tid: int) -> str:
    if gw.sender_name:
        return gw.sender_name
    row = (await control.execute(select(tenancy.Tenant.name).where(tenancy.Tenant.id == tid))).scalar_one_or_none()
    return (row or "TezSavdo").strip()[:60]


async def notify_order(control: AsyncSession, tid: Optional[int], action: str, order, **extra) -> Optional[SmsMessage]:
    """Buyurtma hodisasi bo'yicha mijozga SMS — kompaniya shlyuzi yoqilgan va shu hodisa bayrog'i yoqilgan bo'lsa."""
    if tid is None or action not in ORDER_EVENTS:
        return None
    pair = await runtime(control, tid)
    if pair is None:
        return None
    gw = pair[0]
    kind, flag = ORDER_EVENTS[action]
    if not getattr(gw, flag, False):
        return None
    from apps.customer.control_models import CustomerAccount
    phone = (await control.execute(select(CustomerAccount.phone).where(CustomerAccount.id == order.account_id))).scalar_one_or_none()
    if not phone:
        return None
    text = order_text(kind, await sender_name(control, gw, tid), order, **extra)
    return await send(control, tid, phone, text, kind=kind, priority="transactional", ref_kind="ORDER", ref_id=order.id, pair=pair)


async def notify_order_safe(tid: Optional[int], action: str, order, **extra) -> None:
    """Fon vazifasi (picking_service.notify dan): xato buyurtma oqimini buzmaydi."""
    try:
        async with tenancy.control_session() as control:
            msg = await notify_order(control, tid, action, order, **extra)
            await control.commit()
            if msg is not None and msg.status != "SENT":
                log.warning("Buyurtma SMS yuborilmadi (#%s, %s): %s", order.id, action, msg.fail_reason)
    except Exception as exc:  # noqa: BLE001
        log.warning("Buyurtma SMS xatosi (#%s, %s): %s", getattr(order, "id", "?"), action, exc)


# ---------- startup ----------
async def bootstrap_from_env(control: AsyncSession) -> bool:
    """`.env` dagi XABARCHI_API_KEY (eski usul) umumiy shlyuzga ko'chadi — bir marta, umumiy qator yo'q bo'lsa.
    Keyin SUPERADMIN admin paneldan boshqaradi; env kalit zaxira sifatida (sms_providers) qoladi."""
    key = os.getenv("XABARCHI_API_KEY", "").strip()
    if not key or await get_global(control) is not None:
        return False
    control.add(SmsGateway(tenant_id=GLOBAL_TID, kind="GLOBAL", status="ENABLED", api_key_enc=encrypt_key(key),
                           key_hint=mask_key(key), base_url="", enabled_at=datetime.now()))
    await control.flush()
    return True


# ---------- admin panel uchun ----------
async def stats(control: AsyncSession, tid: int) -> dict:
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    base = select(func.count(SmsMessage.id)).where(SmsMessage.tenant_id == tid)
    sent_today = (await control.execute(base.where(SmsMessage.status == "SENT", SmsMessage.created_at >= today))).scalar() or 0
    failed_today = (await control.execute(base.where(SmsMessage.status == "FAILED", SmsMessage.created_at >= today))).scalar() or 0
    month = today.replace(day=1)
    sent_month = (await control.execute(base.where(SmsMessage.status == "SENT", SmsMessage.created_at >= month))).scalar() or 0
    total = (await control.execute(base)).scalar() or 0
    last = (await control.execute(select(SmsMessage).where(SmsMessage.tenant_id == tid).order_by(SmsMessage.id.desc()).limit(1))).scalar_one_or_none()
    return {"sent_today": int(sent_today), "failed_today": int(failed_today), "sent_month": int(sent_month), "total": int(total), "last": last}


# ---------- kompaniya mijozlariga ketgan tasdiqlash kodlari (OTP) ----------
# OTP kompaniyaga bog'lanmagan (tenant_id = 0, umumiy shlyuz). Kompaniya sahifasida faqat O'Z mijozlariga
# (telefoni kompaniya mijozlar ro'yxatida bor yoki hisobi kompaniyaga bog'langan) ketganlari ko'rsatiladi —
# boshqa kompaniya mijozlarining raqamlari chiqmaydi. Matn (kod bilan) to'liq ko'rsatiladi — egasining qarori
# (2026-11-11); shuning uchun sahifa faqat rahbar rollarga (`sms_pages.can_see_otp`) ochiq.
OTP_PHONE_CAP = 3000


def _tail(phone: Optional[str]) -> str:
    return _PHONE_RE.sub("", phone or "")[-9:]


async def company_otp_phones(control: AsyncSession, tid: int, *, days: int = 30) -> dict[str, dict]:
    """Oxirgi `days` kunda tasdiqlash kodi ketgan raqamlardan shu kompaniya mijozlariga tegishlilari:
    `{telefon: {"customer_id": int | None, "name": str | None}}`. Tegishlilik — ikki yo'l bilan: mijoz hisobi
    kompaniyaga bog'langan (`customer_company_links`) yoki telefon (oxirgi 9 raqam) kompaniya `customers`
    jadvalidagi asosiy/qo'shimcha raqamga teng. Kompaniya bazasiga yetib bo'lmasa — faqat bog'langan hisoblar."""
    from apps.customer.control_models import CustomerAccount, CustomerCompanyLink
    from apps.customer.models import Customer

    since = datetime.now() - timedelta(days=days)
    phones = [p for p in (await control.execute(
        select(SmsMessage.phone)
        .where(SmsMessage.tenant_id == GLOBAL_TID, SmsMessage.kind == "OTP", SmsMessage.created_at >= since)
        .group_by(SmsMessage.phone).order_by(func.max(SmsMessage.id).desc()).limit(OTP_PHONE_CAP))).scalars().all() if p]
    if not phones:
        return {}
    linked = dict((await control.execute(
        select(CustomerAccount.phone, CustomerCompanyLink.customer_id)
        .join(CustomerCompanyLink, CustomerCompanyLink.account_id == CustomerAccount.id)
        .where(CustomerCompanyLink.tenant_id == tid, CustomerAccount.phone.in_(phones)))).all())
    by_tail: dict[str, tuple[int, str]] = {}
    by_id: dict[int, str] = {}
    tails = sorted({t for t in map(_tail, phones) if len(t) == 9})
    try:
        async with tenancy.tenant_session(tid) as ts:
            digits = lambda col: func.right(func.regexp_replace(func.coalesce(col, ""), "[^0-9]", "", "g"), 9)  # noqa: E731
            match = or_(digits(Customer.phone_number).in_(tails), digits(Customer.phone_number1).in_(tails)) if tails else None
            ids = [i for i in set(linked.values()) if i is not None]
            cond = [c for c in (match, Customer.id.in_(ids) if ids else None) if c is not None]
            if cond:
                for cid, name, p1, p2, deleted in (await ts.execute(
                        select(Customer.id, Customer.name, Customer.phone_number, Customer.phone_number1, Customer.deleted_at)
                        .where(or_(*cond)).order_by(Customer.id))).all():
                    by_id[cid] = name
                    if deleted is None:
                        for t in (_tail(p1), _tail(p2)):
                            if len(t) == 9:
                                by_tail.setdefault(t, (cid, name))
    except Exception as exc:  # noqa: BLE001 — kompaniya bazasi yetib bo'lmasa sahifa baribir ochiladi
        log.warning("OTP jurnali: kompaniya %s mijozlari o'qilmadi: %s", tid, str(exc).splitlines()[0][:160])
    out: dict[str, dict] = {}
    for phone in phones:
        hit = by_tail.get(_tail(phone))
        if hit is not None:
            out[phone] = {"customer_id": hit[0], "name": hit[1]}
        elif phone in linked:
            cid = linked[phone]
            out[phone] = {"customer_id": cid if cid in by_id else None, "name": by_id.get(cid)}
    return out


async def recent(control: AsyncSession, tid: Optional[int], *, limit: int = 60, kind: Optional[str] = None,
                 status: Optional[str] = None, days: int = 30, otp_phones: Optional[Collection[str]] = None) -> list[SmsMessage]:
    """Oxirgi SMS'lar (yangisi birinchi). `otp_phones` berilsa — kompaniyaning o'z SMS'lariga shu raqamlarga
    ketgan tasdiqlash kodlari (umumiy shlyuz, tenant 0) ham qo'shiladi."""
    q = select(SmsMessage).where(SmsMessage.created_at >= datetime.now() - timedelta(days=days))
    if tid is not None and otp_phones:
        q = q.where(or_(SmsMessage.tenant_id == tid,
                        and_(SmsMessage.tenant_id == GLOBAL_TID, SmsMessage.kind == "OTP",
                             SmsMessage.phone.in_(list(otp_phones)))))
    elif tid is not None:
        q = q.where(SmsMessage.tenant_id == tid)
    if kind:
        q = q.where(SmsMessage.kind == kind)
    if status:
        q = q.where(SmsMessage.status == status)
    return list((await control.execute(q.order_by(SmsMessage.id.desc()).limit(limit))).scalars().all())


async def shared_companies(control: AsyncSession) -> list[dict]:
    """Umumiy shlyuzni tanlagan kompaniyalar (SUPERADMIN sahifasi)."""
    rows = (await control.execute(select(SmsGateway).where(SmsGateway.kind == "SHARED").order_by(SmsGateway.tenant_id))).scalars().all()
    if not rows:
        return []
    names = dict((await control.execute(select(tenancy.Tenant.id, tenancy.Tenant.name).where(tenancy.Tenant.id.in_([r.tenant_id for r in rows])))).all())
    return [{"tenant_id": r.tenant_id, "name": names.get(r.tenant_id) or f"Kompaniya #{r.tenant_id}", "status": r.status,
             "sent_count": r.sent_count, "failed_count": r.failed_count, "last_sent_at": r.last_sent_at, "last_error": r.last_error,
             "enabled_at": r.enabled_at} for r in rows]


async def live_check(gw: Optional[SmsGateway]) -> Optional[dict]:
    if gw is None or not gw.api_key_enc:
        return None
    try:
        return await client_of(gw).check()
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "read_scope": False, "counts": {}, "total": None, "error": str(e)[:200]}
