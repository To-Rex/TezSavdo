"""Mijoz mobil hisoblari: telefon + OTP kirish, global account va kompaniya
bog'lanishlari. Barcha yozuvlar markaziy (control) bazada — `users`ga tegmaydi."""
from __future__ import annotations

import logging
import os
import re
import secrets
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.user.jwt_handler import (
    create_access_token,
    create_refresh_token,
    decode_token,
    verify_access_token,
)
from config.security import ACCESS_TOKEN_EXPIRE_DAYS, get_password_hash_async, verify_password_async
from config import tenancy
from config.tasks import spawn

from . import sms_providers
from .control_models import (
    CustomerAccount,
    CustomerCompanyLink,
    CustomerOtp,
)

log = logging.getLogger("customer.mobile")

OTP_TTL_SECONDS = 180
OTP_RESEND_SECONDS = 30
OTP_MAX_ATTEMPTS = 5

# Demo mijozlar: shu telefonlarga har doim FIXED kod yuboriladi (test/demo uchun).
# Qolgan telefonlarga avvalgidek tasodifiy kod.
# `DEMO_OTP_PHONE` — asosiy demo raqam (avvalgidek; env bilan almashtirish mumkin).
# `DEMO_OTP_EXTRA_PHONES` — qo'shimcha demo raqamlar (vergul bilan); sukut bo'yicha ikkinchi raqam.
DEMO_OTP_PHONE = os.getenv("DEMO_OTP_PHONE", "+998901234567").strip()
DEMO_OTP_EXTRA_PHONES = os.getenv("DEMO_OTP_EXTRA_PHONES", "+998901234568").strip()
DEMO_OTP_CODE = os.getenv("DEMO_OTP_CODE", "123456").strip().zfill(6)[:6]

_PHONE_CLEAN = re.compile(r"[^\d]")


def normalize_phone(raw: Optional[str]) -> str:
    """Telefonni yagona shaklga keltiradi: +998XXXXXXXXX.

    Qabul qilinadi: 998901234567, 901234567, +998 90 123-45-67, 8901234567.
    """
    digits = _PHONE_CLEAN.sub("", raw or "")
    if digits.startswith("998") and len(digits) == 12:
        pass
    elif digits.startswith("8") and len(digits) == 10:
        digits = "998" + digits[1:]
    elif len(digits) == 9:
        digits = "998" + digits
    if len(digits) != 12 or not digits.startswith("998"):
        raise HTTPException(status_code=400, detail="Telefon raqam noto'g'ri")
    return "+" + digits


def demo_phones(primary: Optional[str] = None, extra: Optional[str] = None) -> frozenset[str]:
    """Demo (fixed kodli) telefonlar to'plami: asosiy raqam + qo'shimchalar (vergul yoki nuqta-vergul bilan ajratilgan).
    Har biri `normalize_phone` shakliga keltiriladi; noto'g'ri yozilgani avvalgidek xom holida qoladi (hech
    bir haqiqiy raqamga mos kelmaydi). Bo'sh qiymat — demo raqam yo'q."""
    raw = [DEMO_OTP_PHONE if primary is None else primary]
    raw += re.split(r"[,;\n]+", DEMO_OTP_EXTRA_PHONES if extra is None else extra)
    out: set[str] = set()
    for item in raw:
        item = (item or "").strip()
        if not item:
            continue
        try:
            out.add(normalize_phone(item))
        except HTTPException:
            out.add(item)
    return frozenset(out)


DEMO_OTP_PHONES = demo_phones()


def is_demo_phone(phone: str) -> bool:
    return phone in DEMO_OTP_PHONES


async def _send_sms(phone: str, code: str) -> None:
    """Tasdiqlash kodi: avval umumiy SMS shlyuzi (admin panel, `apps/sms`), bo'lmasa eski `.env` provayderi;
    xato bo'lsa faqat log."""
    text = f"TezSavdo tasdiqlash kodi: {code}"

    async def _post():
        try:
            from apps.sms import service as sms_service
            if await sms_service.send_otp(phone, text):
                return
            if await sms_service.otp_configured():   # shlyuz bor, lekin yuborilmadi — sabab sms_messages da
                log.warning("SMS yuborilmadi (%s): umumiy shlyuz xatosi", phone)
                return
            ok = await sms_providers.get_provider().send(phone, text)
            if not ok:
                log.warning("SMS yuborilmadi (%s)", phone)
        except Exception as exc:  # noqa: BLE001
            log.warning("SMS yuborilmadi (%s): %s", phone, exc)

    spawn(_post())


async def sms_configured() -> bool:
    """Haqiqiy SMS ketadimi (umumiy shlyuz yoki env provayder) — yo'q bo'lsa javobda `dev_code` qaytadi."""
    if sms_providers.provider_configured():
        return True
    from apps.sms import service as sms_service
    return await sms_service.otp_configured()


async def request_code(session: AsyncSession, phone: str) -> dict:
    phone = normalize_phone(phone)
    now = datetime.now()
    row = (await session.execute(
        select(CustomerOtp).where(CustomerOtp.phone == phone)
    )).scalar_one_or_none()
    if row is not None and (now - row.created_at).total_seconds() < OTP_RESEND_SECONDS:
        wait = int(OTP_RESEND_SECONDS - (now - row.created_at).total_seconds())
        raise HTTPException(status_code=429, detail=f"Qayta kod {wait} soniyadan keyin")

    code = f"{secrets.randbelow(1_000_000):06d}"
    if is_demo_phone(phone):
        # Demo mijoz: har doim bitta kod — test uchun qulay, boshqalar o'zgarmaydi.
        code = DEMO_OTP_CODE
    code_hash = await get_password_hash_async(code)
    expires_at = now + timedelta(seconds=OTP_TTL_SECONDS)
    if row is None:
        session.add(CustomerOtp(phone=phone, code_hash=code_hash, expires_at=expires_at))
    else:
        row.code_hash = code_hash
        row.attempts = 0
        row.expires_at = expires_at
        row.created_at = now
    await session.commit()
    spawn(_send_sms(phone, code))
    result = {"ok": True, "expires_in": OTP_TTL_SECONDS}
    if not await sms_configured():
        result["dev_code"] = code
    return result


async def verify_code(session: AsyncSession, phone: str, code: str) -> CustomerAccount:
    phone = normalize_phone(phone)
    row = (await session.execute(
        select(CustomerOtp).where(CustomerOtp.phone == phone)
    )).scalar_one_or_none()
    if row is None or row.expires_at < datetime.now() or row.attempts >= OTP_MAX_ATTEMPTS:
        raise HTTPException(status_code=400, detail="Kod noto'g'ri yoki muddati o'tgan")
    row.attempts += 1
    ok = await verify_password_async(code, row.code_hash)
    await session.commit()
    if not ok:
        if row.attempts >= OTP_MAX_ATTEMPTS:
            await session.delete(row)
            await session.commit()
        raise HTTPException(status_code=400, detail="Kod noto'g'ri")
    await session.delete(row)
    account = (await session.execute(
        select(CustomerAccount).where(CustomerAccount.phone == phone)
    )).scalar_one_or_none()
    if account is None:
        account = CustomerAccount(phone=phone)
        session.add(account)
        await session.commit()
        await session.refresh(account)
    else:
        await session.commit()
    if account.status != "ACTIVE":
        raise HTTPException(status_code=403, detail="Hisob bloklangan")
    return account


# Mijoz refresh tokeni access'dan (30 kun, veb-kabinet cookie'si ham shunga
# bog'liq) uzoqroq yashaydi — access tugagach ilova OTP'siz yangilab oladi.
CUSTOMER_REFRESH_TOKEN_EXPIRE_DAYS = 90


def account_tokens(account: CustomerAccount) -> dict:
    data = {"sub": f"customer:{account.id}", "customer_account_id": account.id,
            "phone": account.phone, "role": account.role}
    return {
        "access_token": create_access_token(data),
        "refresh_token": create_refresh_token(data, expire_days=CUSTOMER_REFRESH_TOKEN_EXPIRE_DAYS),
        "token_type": "bearer",
        "expires_in": ACCESS_TOKEN_EXPIRE_DAYS * 86400,
        "refresh_expires_in": CUSTOMER_REFRESH_TOKEN_EXPIRE_DAYS * 86400,
    }


async def _active_account(session: AsyncSession, payload: Optional[dict]) -> CustomerAccount:
    account_id = (payload or {}).get("customer_account_id")
    if not account_id:
        raise HTTPException(status_code=401, detail="Kirish talab qilinadi")
    account = await session.get(CustomerAccount, int(account_id))
    if account is None or account.status != "ACTIVE":
        raise HTTPException(status_code=401, detail="Hisob topilmadi yoki bloklangan")
    return account


async def account_by_token(session: AsyncSession, authorization: Optional[str] = None) -> CustomerAccount:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Kirish talab qilinadi")
    return await _active_account(session, verify_access_token(authorization[7:].strip()))


async def account_by_refresh(
    session: AsyncSession,
    refresh_token: Optional[str] = None,
    authorization: Optional[str] = None,
) -> CustomerAccount:
    """`/auth/refresh` uchun: body'dagi `refresh_token` asosiy yo'l; bo'lmasa
    Bearer sarlavhadagi token — refresh ham, hali amal qilayotgan access ham
    (eski ilovalar shunday yuborgan) qabul qilinadi."""
    token = (refresh_token or "").strip()
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if not token:
        raise HTTPException(status_code=401, detail="refresh_token talab qilinadi")
    payload = decode_token(token)
    if not payload or payload.get("type") not in ("refresh", "access"):
        raise HTTPException(status_code=401, detail="Refresh token yaroqsiz yoki muddati o'tgan")
    return await _active_account(session, payload)


async def links_for(session: AsyncSession, account_id: int, base_url: str = "") -> list[dict]:
    """Hisobning kompaniyalari. `base_url` — `logo_url` uchun asos (bo'sh — nisbiy yo'l)."""
    from apps.company.logo import logo_url

    rows = (await session.execute(
        select(CustomerCompanyLink, tenancy.Tenant.name, tenancy.Tenant.business_type, tenancy.Tenant.logo_updated_at)
        .join(tenancy.Tenant, tenancy.Tenant.id == CustomerCompanyLink.tenant_id, isouter=True)
        .where(CustomerCompanyLink.account_id == account_id,
               CustomerCompanyLink.status == "ACTIVE")
        .order_by(CustomerCompanyLink.id)
    )).all()
    return [
        {
            "tenant_id": link.tenant_id,
            "company_name": tenant_name or f"#{link.tenant_id}",
            # RETAIL (magazin) yoki KITCHEN (oshxona) — ilova "Katalog"/"Menyu" ko'rinishini tanlaydi
            "business_type": (business_type or "RETAIL"),
            # Kompaniya logotipi (public, tokensiz); yo'q bo'lsa null
            "logo_url": logo_url(link.tenant_id, logo_updated_at, base_url),
            "customer_id": link.customer_id,
            "role": link.role,
            "customer_name": link.customer_name,
            "last_branch_id": link.last_branch_id,
        }
        for link, tenant_name, business_type, logo_updated_at in rows
    ]


async def company_balances(control: AsyncSession, account_id: int) -> list[dict]:
    """Kompaniya kesimidagi mijoz hisobi — mobil `/balance` va veb-kabinet bir xil
    ishlatadi. Har bog'lanish uchun: UZS `balance` (manfiy — qarz, musbat — kompaniya
    mijozga qarzdor), multivalyuta `balances` ({valyuta: summa}), kashbek
    `bonus_balance` (alohida), `is_supplier` (ta'minotchi — shu kompaniyada) va
    `phone_number1` (kompaniya yozib qo'ygan qo'shimcha aloqa telefoni).
    Kompaniya bazasi javob bermasa qator tushib qolmaydi: `balance` None."""
    from .models import Customer, CustomerBalance

    out: list[dict] = []
    for link in await links_for(control, account_id):
        row = None
        currencies: dict[str, Decimal] = {}
        try:
            async with tenancy.tenant_session(link["tenant_id"]) as ts:
                row = (await ts.execute(
                    select(Customer.balance, Customer.bonus_balance, Customer.is_supplier,
                           Customer.phone_number1).where(
                        Customer.id == link["customer_id"],
                        Customer.deleted_at.is_(None),
                    )
                )).first()
                if row is not None:
                    currencies = {
                        str(code): Decimal(amount or 0)
                        for code, amount in (await ts.execute(
                            select(CustomerBalance.currency, CustomerBalance.amount)
                            .where(CustomerBalance.customer_id == link["customer_id"])
                        )).all()
                    }
        except Exception as exc:  # noqa: BLE001
            log.warning("mijoz balansi o'qilmadi: tenant %s: %s", link["tenant_id"], exc)
        out.append({
            **link,
            "balance": Decimal(row[0]) if row is not None and row[0] is not None else None,
            "bonus_balance": Decimal(row[1] or 0) if row is not None else Decimal("0"),
            "is_supplier": bool(row[2]) if row is not None else False,
            "phone_number1": (row[3] or None) if row is not None else None,
            "balances": currencies,
        })
    return out


async def propagate_account_names(
    control: AsyncSession,
    changes: dict[int, str],
    skip: set[tuple[int, int]] | frozenset = frozenset(),
) -> None:
    """Mijoz ismi global: hisobda, har kompaniya bog'lanishida va har kompaniya
    bazasidagi `customers` qatorida bir xil. `changes` — {account_id: yangi ism}.

    Control yozuvlari chaqiruvchining `control` sessiyasida (u commit qiladi).
    Tenant qatorlari har baza uchun alohida sessiyada, ORM orqali — `updated_at`
    yangilanadi, realtime `changed` tarqaladi, kassalar delta-sync bilan oladi.
    `skip` — {(tenant_id, customer_id)} allaqachon yozilgan qatorlar. Bitta
    tenant bazasi xato bersa qolganlari davom etadi (log)."""
    from .models import Customer

    changes = {aid: (n or "").strip() for aid, n in changes.items()}
    changes = {aid: n for aid, n in changes.items() if n}
    if not changes:
        return
    accounts = (await control.execute(
        select(CustomerAccount).where(CustomerAccount.id.in_(list(changes)))
    )).scalars().all()
    for account in accounts:
        new_name = changes.get(account.id)
        if new_name and account.name != new_name:
            account.name = new_name
    links = (await control.execute(
        select(CustomerCompanyLink).where(CustomerCompanyLink.account_id.in_(list(changes)))
    )).scalars().all()
    per_tenant: dict[int, dict[int, str]] = {}
    for link in links:
        new_name = changes.get(link.account_id)
        if not new_name:
            continue
        if link.customer_name != new_name:
            link.customer_name = new_name
        if (link.tenant_id, link.customer_id) in skip:
            continue
        per_tenant.setdefault(link.tenant_id, {})[link.customer_id] = new_name
    for tid, names in per_tenant.items():
        try:
            async with tenancy.tenant_session(tid) as ts:
                rows = (await ts.execute(
                    select(Customer).where(Customer.id.in_(list(names)))
                )).scalars().all()
                touched = False
                for row in rows:
                    new_name = names.get(row.id)
                    if new_name and row.name != new_name:
                        row.name = new_name
                        touched = True
                if touched:
                    await ts.commit()
        except Exception as exc:  # noqa: BLE001
            log.warning("mijoz ismi tarqatilmadi: tenant %s: %s", tid, exc)


async def set_account_name(control: AsyncSession, account: CustomerAccount, name: Optional[str]) -> None:
    """Mijoz o'z ismini o'zgartirdi (mobil ilova / veb-kabinet) — hamma joyga tarqatiladi.
    Bo'sh ism faqat global hisobda tozalanadi (kompaniya qatorlarida ism majburiy)."""
    name = (name or "").strip()
    if not name:
        account.name = None
        return
    await propagate_account_names(control, {account.id: name})


async def set_account_demographics(control: AsyncSession, account: CustomerAccount, *, gender=..., birth_date=...) -> None:
    """Mijoz ilovasi profili: jinsi va tug'ilgan sana — global hisobda va bog'langan HAR kompaniyaning mijoz
    qatorida (ism kabi). `...` — maydon yuborilmagan (o'zgarmaydi); None — tozalanadi."""
    from .models import Customer

    changed = False
    if gender is not ...:
        account.gender, changed = gender, True
    if birth_date is not ...:
        account.birth_date, changed = birth_date, True
    if not changed:
        return
    links = (await control.execute(
        select(CustomerCompanyLink).where(CustomerCompanyLink.account_id == account.id)
    )).scalars().all()
    per_tenant: dict[int, set[int]] = {}
    for link in links:
        if link.customer_id:
            per_tenant.setdefault(link.tenant_id, set()).add(link.customer_id)
    for tid, ids in per_tenant.items():
        try:
            async with tenancy.tenant_session(tid) as ts:
                rows = (await ts.execute(select(Customer).where(Customer.id.in_(list(ids))))).scalars().all()
                for row in rows:
                    if gender is not ...:
                        row.gender = gender
                    if birth_date is not ...:
                        row.birth_date = birth_date
                if rows:
                    await ts.commit()
        except Exception as exc:  # noqa: BLE001
            log.warning("mijoz jinsi/yoshi tarqatilmadi: tenant %s: %s", tid, exc)


ACCOUNT_KINDS = ("INDIVIDUAL", "CORPORATE")


async def touch_account_customers(
    control: AsyncSession,
    account_ids,
    skip: set[tuple[int, int]] | frozenset = frozenset(),
) -> None:
    """Hisobning global maydoni (`kind`) o'zgardi. Tenant `customers` da bunday ustun
    yo'q — kassa uni `/sync/catalog` da bog'lanish orqali oladi, lekin delta faqat
    `updated_at` ga qaraydi. Shuning uchun bog'langan har kompaniyadagi qator
    "o'zgardi" deb belgilanadi: ORM yozuvi → `updated_at` → realtime `changed` →
    kassa delta-sync bilan `is_corporate`ni qayta oladi. `skip` — allaqachon
    yozilgan (tenant_id, customer_id) qatorlar."""
    from .models import Customer

    ids = [int(a) for a in account_ids if a is not None]
    if not ids:
        return
    links = (await control.execute(
        select(CustomerCompanyLink).where(CustomerCompanyLink.account_id.in_(ids))
    )).scalars().all()
    per_tenant: dict[int, set[int]] = {}
    for link in links:
        if (link.tenant_id, link.customer_id) in skip:
            continue
        per_tenant.setdefault(link.tenant_id, set()).add(link.customer_id)
    now = datetime.now()
    for tid, cids in per_tenant.items():
        try:
            async with tenancy.tenant_session(tid) as ts:
                rows = (await ts.execute(
                    select(Customer).where(Customer.id.in_(list(cids)))
                )).scalars().all()
                for row in rows:
                    row.updated_at = now
                if rows:
                    await ts.commit()
        except Exception as exc:  # noqa: BLE001
            log.warning("mijoz turi tarqatilmadi: tenant %s: %s", tid, exc)


async def set_account_kind(
    control: AsyncSession,
    account: CustomerAccount,
    kind: Optional[str],
    skip: set[tuple[int, int]] | frozenset = frozenset(),
) -> bool:
    """Hisob turini (INDIVIDUAL/CORPORATE) o'zgartiradi. Tur global — o'zgargan
    bo'lsa bog'langan hamma kompaniya kassalariga yetkaziladi. Chaqiruvchi
    commit qiladi. Qaytaradi: o'zgardimi."""
    kind = (kind or "").strip().upper()
    if kind not in ACCOUNT_KINDS or account.kind == kind:
        return False
    account.kind = kind
    await touch_account_customers(control, {account.id}, skip=skip)
    return True


async def has_other_links(control: AsyncSession, account_id: int, tenant_id: int) -> bool:
    """Hisob boshqa kompaniyaga ham bog'langanmi. Yo'q bo'lsa shu kompaniya
    hisobning yagona manbai — ism/tur bevosita qo'llanadi."""
    row = (await control.execute(
        select(CustomerCompanyLink.id).where(
            CustomerCompanyLink.account_id == account_id,
            CustomerCompanyLink.tenant_id != tenant_id,
        ).limit(1)
    )).first()
    return row is not None


async def ensure_account_and_link(
    phone: str,
    tenant_id: int,
    customer_id: int,
    customer_name: Optional[str] = None,
    role: Optional[str] = None,
    branch_id: Optional[int] = None,
    parent_customer_id: Optional[int] = None,
    kind: Optional[str] = None,
    gender: Optional[str] = None,
    birth_date=None,
) -> None:
    """POS mijoz yaratganda: global hisob + kompaniya bog'lanishini saqlab qo'yadi.

    Keyin mijoz o'sha telefon bilan mobil ilovaga kira oladi. Xato bo'lsa ham
    POS so'rovi buzilmaydi — fon vazifasida chaqiriladi. `branch_id` — mijoz
    biriktirilgan filial (QR skanerlagan kassa): mobil ilova sukut do'kon
    sifatida shu filialni tanlaydi. `kind` — INDIVIDUAL/CORPORATE (global hisob turi).

    Ism global: kompaniya hisobni BIRINCHI marta ko'rsa (yangi bog'lanish) ism
    o'rganiladi, bo'sh global ism to'ldiriladi — boshqa kompaniyalarniki
    o'zgarmaydi. Mavjud bog'lanishda ism boshqacha kelsa — shu kompaniya mijozni
    qayta nomladi: yangi ism hamma kompaniyaga tarqatiladi."""
    try:
        phone = normalize_phone(phone)
    except HTTPException:
        return
    async with tenancy.control_session() as session:
        account = (await session.execute(
            select(CustomerAccount).where(CustomerAccount.phone == phone)
        )).scalar_one_or_none()
        if account is None:
            account = CustomerAccount(phone=phone, name=customer_name)
            session.add(account)
            await session.flush()
        # Jinsi/tug'ilgan sana: kompaniya kiritgan qiymat global hisobda bo'sh bo'lsa o'rganiladi
        # (mijoz ilovasida mijoz o'zi yozgani ustun — ustidan yozilmaydi)
        if gender and not account.gender:
            account.gender = gender
        if birth_date and not account.birth_date:
            account.birth_date = birth_date
        existing = (await session.execute(
            select(CustomerCompanyLink)
            .where(
                CustomerCompanyLink.tenant_id == tenant_id,
                CustomerCompanyLink.customer_id == customer_id,
            )
            .order_by((CustomerCompanyLink.status == "ACTIVE").desc(),
                      CustomerCompanyLink.id.desc())
        )).scalars().first()
        if existing is None:
            if customer_name and not account.name:
                account.name = customer_name
            session.add(CustomerCompanyLink(
                account_id=account.id,
                tenant_id=tenant_id,
                customer_id=customer_id,
                role=role,
                customer_name=customer_name,
                last_branch_id=branch_id,
                parent_customer_id=parent_customer_id,
            ))
        else:
            # Telefon o'zgargan bo'lsa bog'lanish yangi global hisobga o'tadi
            # (dublikat link yaratilmaydi).
            if existing.account_id != account.id:
                existing.account_id = account.id
            existing.status = "ACTIVE"
            if customer_name and existing.customer_name != customer_name:
                existing.customer_name = customer_name
            if role is not None:
                existing.role = role
            if branch_id is not None:
                existing.last_branch_id = branch_id
            if parent_customer_id is not None:
                existing.parent_customer_id = parent_customer_id
            if customer_name and account.name != customer_name:
                # o'z qatori allaqachon yozilgan — qolgan kompaniyalar va hisob
                await propagate_account_names(
                    session, {account.id: customer_name}, skip={(tenant_id, customer_id)})
        # Tur ham global. Mavjud bog'lanish (shu kompaniya o'zgartirdi), bo'sh tur
        # yoki hisob faqat shu kompaniyaniki — qo'llanadi va kassalarga yetkaziladi;
        # kompaniya hisobni birinchi ko'rayotgan bo'lsa global tur ustun.
        if kind in ACCOUNT_KINDS and account.kind != kind and (
                existing is not None or not account.kind
                or not await has_other_links(session, account.id, tenant_id)):
            await set_account_kind(session, account, kind, skip={(tenant_id, customer_id)})
        await session.commit()


async def add_employee(
    phone: str,
    name: str,
    role: str,
    tenant_id: int,
    parent_customer_id: Optional[int] = None,
) -> dict:
    """Korporativ mijoz xodimini qo'shish: kompaniya bazasida mijoz qatori
    (yo'q bo'lsa ochiladi) + global hisob bog'lanishi. Mobil API va veb-kabinet
    bir xil ishlatadi."""
    from sqlalchemy import select as _select

    from .models import Customer

    phone = normalize_phone(phone)
    async with tenancy.tenant_session(tenant_id) as ts:
        digits = phone.lstrip("+")
        customer = (await ts.execute(
            _select(Customer).where(
                Customer.phone_number.in_([phone, digits]),
                Customer.deleted_at.is_(None),
            )
        )).scalar_one_or_none()
        if customer is None:
            customer = Customer(
                name=name.strip(),
                phone_number=phone,
                company_id=tenant_id,
            )
            ts.add(customer)
            await ts.commit()
            await ts.refresh(customer)
    await ensure_account_and_link(
        phone, tenant_id, customer.id, customer.name, role=role,
        parent_customer_id=parent_customer_id)
    return {"customer_id": customer.id, "phone": phone}


# ---------- hisobni o'chirish ----------
OPEN_ORDER_STATUSES = ("NEW", "PICKING", "PICKED", "ACCEPTED", "READY", "COURIER")


async def deletion_check(control: AsyncSession, account: CustomerAccount) -> dict:
    """Hisobni o'chirish mumkinmi: hamma kompaniyada qarz ham, haq ham, kashbek bonusi ham 0 bo'lsin,
    tugallanmagan buyurtma bo'lmasin. Kompaniya bazasi javob bermasa — tekshirib bo'lmadi, ruxsat yo'q."""
    from .control_models import CustomerOrder

    blockers: list[dict] = []
    for r in await company_balances(control, account.id):
        company = {"tenant_id": r["tenant_id"], "company_name": r["company_name"]}
        if r["balance"] is None:
            blockers.append({**company, "code": "UNAVAILABLE", "message": "Kompaniya ma'lumoti hozir olinmadi — keyinroq urinib ko'ring"})
            continue
        amounts = {"UZS": Decimal(r["balance"]), **{k: Decimal(v) for k, v in r["balances"].items()}}
        for code, amount in amounts.items():
            if amount < 0:
                blockers.append({**company, "code": "DEBT", "currency": code, "amount": float(-amount),
                                 "message": f"Qarzingiz bor: {float(-amount):,.0f} {code}".replace(",", " ")})
            elif amount > 0:
                blockers.append({**company, "code": "CREDIT", "currency": code, "amount": float(amount),
                                 "message": f"Kompaniya sizga qarzdor: {float(amount):,.0f} {code} — avval oling".replace(",", " ")})
        if Decimal(r["bonus_balance"] or 0) > 0:
            blockers.append({**company, "code": "BONUS", "amount": float(r["bonus_balance"]),
                             "message": f"Kashbek bonusingiz bor: {float(r['bonus_balance']):,.0f} so'm — avval ishlating".replace(",", " ")})
    open_orders = (await control.execute(
        select(CustomerOrder.id, CustomerOrder.tenant_id, CustomerOrder.status).where(
            CustomerOrder.account_id == account.id, CustomerOrder.status.in_(OPEN_ORDER_STATUSES))
    )).all()
    for oid, tid, st in open_orders:
        blockers.append({"tenant_id": tid, "order_id": oid, "status": st, "code": "OPEN_ORDER",
                         "message": f"Buyurtma #{oid} hali yakunlanmagan ({st})"})
    return {"can_delete": not blockers, "blockers": blockers}


async def delete_account(control: AsyncSession, account: CustomerAccount) -> None:
    """Hisobni o'chirish (soft): status DELETED, telefon bo'shatiladi (qayta ro'yxatdan o'tish mumkin), bog'lanishlar
    DELETED, sevimlilar va manzillar olib tashlanadi. Kompaniya bazalaridagi mijoz qatorlari (tarix, sotuvlar) qoladi.
    Chaqiruvchi commit qiladi."""
    from .control_models import CustomerAddress, CustomerFavorite

    now = datetime.now()
    account.deleted_phone = account.phone
    account.phone = f"deleted:{account.id}"
    account.status, account.deleted_at = "DELETED", now
    if getattr(account, "avatar_updated_at", None):
        try:
            from apps.user import avatar as user_avatar
            await user_avatar.delete_bytes(user_avatar.CUSTOMER, None, int(account.id))
        except Exception:  # noqa: BLE001 — ombor xatosi hisobni o'chirishni to'xtatmasin
            pass
        account.avatar_updated_at = None
    for link in (await control.execute(select(CustomerCompanyLink).where(CustomerCompanyLink.account_id == account.id))).scalars().all():
        link.status = "DELETED"
    for fav in (await control.execute(select(CustomerFavorite).where(CustomerFavorite.account_id == account.id))).scalars().all():
        await control.delete(fav)
    for addr in (await control.execute(select(CustomerAddress).where(CustomerAddress.account_id == account.id))).scalars().all():
        addr.status = "DELETED"
    from apps.customer import signup_confirm
    await signup_confirm.cancel(control, None, account.id)      # do'konda tasdiq kutayotgan so'rovlari bekor
    await control.flush()

