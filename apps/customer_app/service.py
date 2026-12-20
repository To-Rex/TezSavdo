"""Alohida mijoz ilovasi: sozlama, kalit va kompaniyaga qo'shilish (docs/CUSTOMER_APP.md).

Ilova ichida faqat `code` bor. Shu kalit bilan:
  1) `config`  — ochiq sozlama: qaysi kompaniya, nomi, logotipi, rangi (kirishdan oldin ham kerak);
  2) `enter`   — SMS kod bilan kirgan hisob shu kompaniyaga qo'shiladi. Qoida Telegram botidagi bilan BIR XIL va
                 o'sha funksiya orqali (`customer_bot.register.join`): bog'langan → telefon bo'yicha topildi → yangi
                 mijoz (sozlama ruxsat bersa; 1C sozlangan bo'lsa avval 1C da, 1C javob bermasa mijoz ochilmaydi).
                 Kompaniya «do'konda tasdiqlash» ni yoqqan bo'lsa (`apps/customer/signup_confirm.py`) yangi odam
                 darhol mijoz bo'lmaydi — `WAITING`: ilova QR ko'rsatadi, kassa skanerlagach mijoz ochiladi.
Qolgan hamma narsa — katalog, buyurtma, keshbek, qarz — umumiy ilovadagi mobil API'ning o'zi, `tenant_id` bilan.

Xavfsizlik: kalit yoqilmagan kompaniyaga bu yo'ldan hech kim qo'shila olmaydi (standart — o'chiq). Kalit ochiq (ilova
ichida turadi), lekin kompaniya raqamini sanab chiqish bilan topilmaydi; almashtirilsa eski ilovalar ishlamay qoladi.
Service funksiyalar commit qilmaydi — chaqiruvchi qiladi (`register.join` o'z sessiyalarida, avvalgidek).
"""
from __future__ import annotations

import re
import secrets
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer import signup_confirm
from apps.customer.control_models import CustomerAccount
from apps.customer_app.control_models import CustomerApp, CustomerAppUser
from config import tenancy

CODE_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"       # adashtiradigan belgilarsiz (0/o, 1/l/i)
CODE_LENGTH = 16
CODE_RE = re.compile(r"^[a-z0-9]{8,32}$")
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
URL_RE = re.compile(r"^https://[^\s<>\"']{4,290}$")
SIGNUP_COMMENT = "TezSavdo mobil ilova: mijoz o'zi ro'yxatdan o'tdi"
DEFAULT_NAME = "Mobil ilova mijozi"
VIA_LABELS = {"EXISTING": "avval bog'langan", "LINKED": "mijoz topildi", "CREATED": "yangi mijoz",
              "CONFIRMED": "do'konda tasdiqlandi"}


class SettingsError(ValueError):
    """Sozlamadagi yaroqsiz qiymat — matni foydalanuvchiga ko'rsatiladi."""


def new_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


async def get(control: AsyncSession, tenant_id: Optional[int]) -> Optional[CustomerApp]:
    if not tenant_id:
        return None
    return (await control.execute(select(CustomerApp).where(CustomerApp.tenant_id == tenant_id))).scalar_one_or_none()


async def ensure(control: AsyncSession, tenant_id: int, *, created_by: Optional[int] = None) -> CustomerApp:
    """Kompaniyaning ilova yozuvi (yo'q bo'lsa yangi kalit bilan ochiladi — o'chiq holda)."""
    row = await get(control, tenant_id)
    if row is None:
        row = CustomerApp(tenant_id=tenant_id, code=await _free_code(control), enabled=False, created_by=created_by)
        control.add(row)
        await control.flush()
    return row


async def _free_code(control: AsyncSession) -> str:
    for _ in range(8):
        code = new_code()
        taken = (await control.execute(select(CustomerApp.id).where(CustomerApp.code == code))).scalar_one_or_none()
        if taken is None:
            return code
    raise RuntimeError("ilova kaliti yaratilmadi")


async def regenerate_code(control: AsyncSession, row: CustomerApp) -> str:
    """Yangi kalit. Eski kalit bilan yig'ilgan ilovalar ishlamay qoladi — chaqiruvchi buni tasdiqlatgan bo'lishi kerak."""
    row.code = await _free_code(control)
    return row.code


async def by_code(control: AsyncSession, code: str) -> Optional[tuple[CustomerApp, tenancy.Tenant]]:
    """Kalit → (ilova, kompaniya). Faqat YOQILGAN ilova va faol kompaniya; aks holda None (mavjudligi ham bildirilmaydi)."""
    code = (code or "").strip().lower()
    if not CODE_RE.match(code):
        return None
    row = (await control.execute(select(CustomerApp).where(CustomerApp.code == code))).scalar_one_or_none()
    if row is None or not row.enabled:
        return None
    tenant = await control.get(tenancy.Tenant, row.tenant_id)
    if tenant is None or (tenant.status or "active") != "active":
        return None
    return row, tenant


# --------------------------------------------------------------------------- sozlama

def clean_title(value: Optional[str]) -> Optional[str]:
    title = re.sub(r"\s+", " ", value or "").strip()
    if len(title) > 80:
        raise SettingsError("Ilova nomi 80 belgidan oshmasin")
    return title or None


def clean_color(value: Optional[str]) -> Optional[str]:
    color = (value or "").strip()
    if not color:
        return None
    if not COLOR_RE.match(color):
        raise SettingsError("Rang #RRGGBB ko'rinishida bo'lsin (masalan #C2410C)")
    return color.upper()


def clean_url(value: Optional[str], label: str) -> Optional[str]:
    url = (value or "").strip()
    if not url:
        return None
    if not URL_RE.match(url):
        raise SettingsError(f"{label}: to'liq https:// manzil kiriting")
    return url


def apply_settings(row: CustomerApp, *, title: Optional[str], color: Optional[str], signup: bool, signup_1c: bool,
                   android_url: Optional[str], ios_url: Optional[str]) -> None:
    """Hamma maydon tekshirilib, keyin yoziladi (bittasi xato bo'lsa hech biri o'zgarmaydi)."""
    values = (clean_title(title), clean_color(color), clean_url(android_url, "Play Market havolasi"),
              clean_url(ios_url, "App Store havolasi"))
    row.title, row.color, row.android_url, row.ios_url = values
    row.signup, row.signup_1c = bool(signup), bool(signup_1c)
    row.updated_at = datetime.now()


def config(row: CustomerApp, tenant: tenancy.Tenant, base_url: str = "",
           confirm: Optional[signup_confirm.Rules] = None) -> dict:
    """Ilova ochilganda oladigan ochiq sozlama (`GET /mobile/app/{code}`). `confirm` — kompaniyaning «do'konda
    tasdiqlash» qoidalari (`signup_confirm.rules`); berilmasa «yo'q» deb ko'rsatiladi."""
    from apps.company.logo import logo_url

    confirm = confirm or signup_confirm.Rules()
    stamp = row.updated_at or row.created_at
    return {
        "code": row.code,
        "tenant_id": row.tenant_id,
        "company_name": tenant.name,
        "title": row.title or tenant.name,
        # RETAIL (magazin — «Katalog») yoki KITCHEN (oshxona — «Menyu»), umumiy ilovadagi kabi
        "business_type": tenant.business_type or "RETAIL",
        "logo_url": logo_url(row.tenant_id, tenant.logo_updated_at, base_url),
        "color": row.color,
        "signup": bool(row.signup),
        # Yangi mijoz do'konda (kassada QR orqali) tasdiqlanadimi: hamma uchun / faqat shu filiallar orqali kelganlar
        # uchun. Ma'lumot uchun — aniq javobni `join` beradi (403 `CONFIRM_REQUIRED`).
        "signup_confirm": bool(confirm.everyone),
        "signup_confirm_branches": sorted(confirm.branches),
        "android_url": row.android_url,
        "ios_url": row.ios_url,
        "updated_at": stamp.isoformat(timespec="seconds") if stamp else None,
    }


# --------------------------------------------------------------------------- kompaniyaga qo'shilish

def clean_name(value: Optional[str], fallback: Optional[str] = None) -> str:
    name = re.sub(r"\s+", " ", value or "").strip() or re.sub(r"\s+", " ", fallback or "").strip()
    return name[:120] or DEFAULT_NAME


def clean_tag(value: Optional[str], limit: int) -> Optional[str]:
    """Platforma / versiya belgisi: faqat xavfsiz belgilar (jurnalda ko'rsatiladi)."""
    tag = re.sub(r"[^A-Za-z0-9._+\-]", "", value or "")[:limit]
    return tag or None


async def valid_branch(tenant_id: int, branch_id: Optional[int]) -> Optional[int]:
    """Ilova yuborgan filial shu kompaniyaniki va faol bo'lsagina olinadi (aks holda e'tiborsiz)."""
    if not branch_id:
        return None
    from apps.branch.models import Branch

    async with tenancy.tenant_session(tenant_id) as ts:
        found = (await ts.execute(select(Branch.id).where(Branch.id == int(branch_id), Branch.deleted_at.is_(None),
                                                          Branch.is_blocked == False))).scalar_one_or_none()  # noqa: E712
    return int(branch_id) if found is not None else None


async def enter(control: AsyncSession, row: CustomerApp, account: CustomerAccount, *, name: Optional[str] = None,
                branch_id: Optional[int] = None, platform: Optional[str] = None, app_version: Optional[str] = None):
    """Kirgan hisobni kompaniyaga qo'shadi va ilova jurnaliga yozadi. Qaytadi: `register.Joined`.

    Ulanish (do'konda tasdiqlash uchun, `signup_confirm`): jurnalda bor hisob — o'rnatilgan ulanish (`KEPT`, har
    ochilishda qayta tasdiq so'ralmaydi); jurnalda yo'q, lekin ilovadan boshlangan tasdiq kutilmoqda yoki kassa uni
    tasdiqlagan — o'sha kutish (`PENDING`); qolgani — yangi ulanish (`NEW`)."""
    from apps.customer_bot import register

    known = (await control.execute(select(CustomerAppUser.id).where(
        CustomerAppUser.tenant_id == row.tenant_id, CustomerAppUser.account_id == account.id))).scalar_one_or_none()
    if known is not None:
        connection = register.KEPT
    else:
        request = await signup_confirm.request_of(control, row.tenant_id, account.id)
        pending = request is not None and (request.status == signup_confirm.WAITING or (
            request.status == signup_confirm.CONFIRMED and request.source == "APP"))
        connection = register.PENDING if pending else register.NEW
    joined = await register.join(row.tenant_id, account.phone, name=clean_name(name, account.name),
                                 signup=bool(row.signup), signup_1c=bool(row.signup_1c),
                                 branch_id=await valid_branch(row.tenant_id, branch_id), comment=SIGNUP_COMMENT, source="APP",
                                 connection=connection,
                                 # Ilova eski versiyalari ism so'rash oqimini bilmaydi — eski xatti-harakat
                                 # SAQLANADI (ism borligicha yoziladi); yangi versiya javobdagi `name_problem`
                                 # ni ko'rib o'z formasida ism so'raydi va `name` bilan qayta yuboradi.
                                 ask_name=False)
    if joined.ok:
        via = joined.status
        if via != "CREATED":              # ilovada ro'yxatdan o'tib, do'konda tasdiqlangan odam — jurnalda shunday
            request = await signup_confirm.request_of(control, row.tenant_id, account.id)
            if request is not None and request.status == signup_confirm.CONFIRMED and request.source == "APP":
                via = "CONFIRMED"
        await touch_user(control, row.tenant_id, account.id, customer_id=joined.customer_id, phone=joined.phone,
                         via=via, platform=platform, app_version=app_version)
    return joined


async def touch_user(control: AsyncSession, tenant_id: int, account_id: int, *, customer_id: Optional[int], phone: Optional[str],
                     via: str, platform: Optional[str], app_version: Optional[str]) -> CustomerAppUser:
    now = datetime.now()
    user = (await control.execute(select(CustomerAppUser).where(CustomerAppUser.tenant_id == tenant_id,
                                                                CustomerAppUser.account_id == account_id))).scalar_one_or_none()
    if user is None:
        user = CustomerAppUser(tenant_id=tenant_id, account_id=account_id, via=via, joined_at=now)
        control.add(user)
    user.customer_id, user.phone, user.last_seen_at = customer_id, phone, now
    user.platform = clean_tag((platform or "").lower(), 20) or user.platform
    user.app_version = clean_tag(app_version, 30) or user.app_version
    await control.flush()
    return user


# --------------------------------------------------------------------------- admin panel uchun

async def stats(control: AsyncSession, tenant_id: Optional[int]) -> dict:
    empty = {"total": 0, "new_today": 0, "created": 0, "active_week": 0}
    if not tenant_id:
        return empty
    now = datetime.now()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    base = select(func.count(CustomerAppUser.id)).where(CustomerAppUser.tenant_id == tenant_id)

    async def count(*where) -> int:
        return int((await control.execute(base.where(*where))).scalar() or 0)

    return {"total": await count(), "new_today": await count(CustomerAppUser.joined_at >= today),
            "created": await count(CustomerAppUser.via == "CREATED"),
            "active_week": await count(CustomerAppUser.last_seen_at >= now - timedelta(days=7))}


async def users(control: AsyncSession, tenant_id: int, *, q: str = "", via: str = "", limit: Optional[int] = None) -> list[CustomerAppUser]:
    stmt = select(CustomerAppUser).where(CustomerAppUser.tenant_id == tenant_id)
    if via in VIA_LABELS:
        stmt = stmt.where(CustomerAppUser.via == via)
    if q:
        conds = [CustomerAppUser.account_id.in_(select(CustomerAccount.id).where(CustomerAccount.name.ilike(f"%{q}%")))]
        digits = "".join(ch for ch in q if ch.isdigit())
        if digits:
            conds.append(CustomerAppUser.phone.ilike(f"%{digits}%"))
        stmt = stmt.where(or_(*conds))
    stmt = stmt.order_by(CustomerAppUser.last_seen_at.desc().nulls_last(), CustomerAppUser.id.desc())
    if limit:
        stmt = stmt.limit(limit)
    return list((await control.execute(stmt)).scalars().all())
