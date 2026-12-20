"""Mijoz ULANISHINI DO'KONDA TASDIQLASH (Telegram mijoz boti va alohida mobil ilova uchun umumiy qoida).

Standart holatda raqami mijozlar ro'yxatida yo'q odam botda / ilovada o'zi ro'yxatdan o'tadi va DARHOL mijoz bo'ladi
(`customer_bot.register.join` → `CREATED`, 1C sozlangan bo'lsa avval 1C da), ro'yxatda bori darhol ulanadi. Kompaniya
«do'konda tasdiqlash» ni yoqsa odam darhol ulanMAYDI:

    1) raqamini ulashadi / SMS kod bilan kiradi  →  holat `WAITING`: mijoz ham, 1C yozuvi ham ochilmaydi;
       faqat markaziy hisob (QR shu hisobga imzolanadi) va `customer_signup_requests` qatori paydo bo'ladi;
    2) do'konga kelib kassirga QR kodini ko'rsatadi (bot «🔲 QR kodni ko'rsatish», ilova `GET /mobile/qr`);
    3) kassa skanerlaydi (`POST /customers/attach-by-qr` — kassadagi mavjud yo'l, o'zgarmagan): mijoz ochiladi,
       1C sozlangan bo'lsa avval 1C da; shundan keyin `confirmed_at_till` so'rovni yopadi va botga «tasdiqlandi»
       xabarini yuboradi. Ilova `join` ni qayta chaqirib natijani ko'radi.

Qoida ikki darajali (`customer_signup_rules`): butun kompaniya (`branch_id = 0`) YOKI ayrim filiallar — filial qoidasi
shu filial havolasi (`t.me/<bot>?start=b<ID>`) yoki ilovadagi tanlov (`branch_id`) bilan kelganlarga tegadi; filialsiz
kelgan (oddiy `/start`, ilovada tanlov yo'q) odamga ham — qaysi filialga borishi noma'lum, qat'iyrog'i olinadi.

Egasining qarori (2026-11-21): HAR BIR YANGI ULANISH tasdiqlanadi — yangi odam ham, raqami mijozlar ro'yxatida bor
(`LINKED`) va hisobi allaqachon bog'langan (`EXISTING`) odam ham; botdan chiqib / admin uzgandan keyin qayta ulanish ham
yangi ulanish (avvalgi tasdiq bekor bo'ladi). Ulanish turi — `register.join(connection=…)`: `NEW` — yangi ulanish
boshlandi; `PENDING` — tasdiq kutayotgan ulanish holatini tekshiradi (so'rov `CONFIRMED` bo'lsagina o'tadi); `KEPT` —
o'rnatilgan ulanish (faol bot chati / ilova jurnalidagi hisob) — kompaniyaga bog'lanish faol ekan tasdiq so'ralmaydi.
Tasdiq — faqat kassa QR ni skanerlashi (`confirmed_at_till`): mijoz ro'yxatda paydo bo'lishi (kassir / 1C / admin)
endi tasdiq EMAS, chunki ro'yxatdagi odam ham tasdiqlanishi kerak. Qoida o'chirilsa kutayotganlar avvalgi tartibda
ulanadi.

Funksiyalar o'z sessiyasida ishlaydi va o'zi commit qiladi, `control` sessiyasi berilganlari bundan mustasno
(chaqiruvchi commit qiladi).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable, Optional

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer.control_models import CustomerAccount, CustomerSignupRequest, CustomerSignupRule
from config import tenancy

_log = logging.getLogger(__name__)

WAITING, CONFIRMED, CANCELLED = "WAITING", "CONFIRMED", "CANCELLED"
SOURCES = {"BOT": "Telegram bot", "APP": "Mobil ilova"}
COMPANY = 0                       # `branch_id` qiymati: qoida butun kompaniya uchun
ERROR_CODE = "CONFIRM_REQUIRED"   # API javobidagi barqaror kod (docs/API_ERRORS.md)
MESSAGE = "Ulanishni yakunlash uchun do'konda kassirga QR kodingizni ko'rsating."


@dataclass(frozen=True)
class Rules:
    """Kompaniyaning tasdiqlash qoidalari: `everyone` — hamma yangi mijoz, `branches` — faqat shu filiallar."""
    everyone: bool = False
    branches: frozenset = field(default_factory=frozenset)

    def required(self, branch_id: Optional[int]) -> bool:
        """Filial noma'lum (`None` / 0) va qaysidir filialda qoida bor — tasdiq kerak (qat'iyrog'i)."""
        if self.everyone:
            return True
        if not self.branches:
            return False
        return not branch_id or int(branch_id) in self.branches

    @property
    def any(self) -> bool:
        return self.everyone or bool(self.branches)


# --------------------------------------------------------------------------- qoidalar

async def rules(control: AsyncSession, tenant_id: Optional[int]) -> Rules:
    if not tenant_id:
        return Rules()
    rows = (await control.execute(select(CustomerSignupRule.branch_id).where(
        CustomerSignupRule.tenant_id == tenant_id, CustomerSignupRule.confirm == True))).scalars().all()  # noqa: E712
    return Rules(everyone=COMPANY in rows, branches=frozenset(int(b) for b in rows if b and b > 0))


async def rules_of(tenant_id: Optional[int]) -> Rules:
    """`rules` — o'z sessiyasida (sahifa / so'rovda markaziy sessiya qo'lda bo'lmaganda)."""
    if not tenant_id:
        return Rules()
    async with tenancy.control_session() as control:
        return await rules(control, tenant_id)


async def required(tenant_id: int, branch_id: Optional[int]) -> bool:
    """Shu kompaniyaga (shu filial orqali; filial noma'lum bo'lsa ham) ULANAYOTGAN odam do'konda tasdiqlanishi shartmi."""
    return (await rules_of(tenant_id)).required(branch_id)


async def confirmed(tenant_id: int, account_id: Optional[int]) -> bool:
    """Hisobning shu kompaniyadagi so'rovi kassada tasdiqlanganmi (`CONFIRMED`)."""
    if not account_id:
        return False
    async with tenancy.control_session() as control:
        status = (await control.execute(select(CustomerSignupRequest.status).where(
            CustomerSignupRequest.tenant_id == tenant_id, CustomerSignupRequest.account_id == account_id))).scalar_one_or_none()
    return status == CONFIRMED


async def _rule(control: AsyncSession, tenant_id: int, branch_id: int) -> Optional[CustomerSignupRule]:
    return (await control.execute(select(CustomerSignupRule).where(
        CustomerSignupRule.tenant_id == tenant_id, CustomerSignupRule.branch_id == branch_id))).scalar_one_or_none()


async def _set(control: AsyncSession, tenant_id: int, branch_id: int, on: bool, by: Optional[int]) -> bool:
    """Bitta qoida. Qaytadi: qiymat o'zgardimi. O'chirilgan qoida uchun bo'sh qator ochilmaydi."""
    row = await _rule(control, tenant_id, branch_id)
    if row is None:
        if not on:
            return False
        control.add(CustomerSignupRule(tenant_id=tenant_id, branch_id=branch_id, confirm=True, updated_by=by))
        return True
    if bool(row.confirm) == bool(on):
        return False
    row.confirm, row.updated_by, row.updated_at = bool(on), by, datetime.now()
    return True


async def save_rules(control: AsyncSession, tenant_id: int, *, everyone: bool, branch_ids: Iterable[int],
                     by: Optional[int] = None) -> Rules:
    """Qoidalarni to'liq yozadi: kompaniya belgisi + belgilangan filiallar (ro'yxatda yo'q filial qoidasi o'chadi).
    `branch_ids` — chaqiruvchi tekshirgan (shu kompaniyaniki) filiallar. Chaqiruvchi commit qiladi."""
    wanted = {int(b) for b in branch_ids if b and int(b) > 0}
    await _set(control, tenant_id, COMPANY, bool(everyone), by)
    known = (await control.execute(select(CustomerSignupRule.branch_id).where(
        CustomerSignupRule.tenant_id == tenant_id, CustomerSignupRule.branch_id > 0))).scalars().all()
    for branch_id in sorted(wanted | {int(b) for b in known}):
        await _set(control, tenant_id, branch_id, branch_id in wanted, by)
    await control.flush()
    return await rules(control, tenant_id)


async def set_branch(control: AsyncSession, tenant_id: int, branch_id: int, on: bool, *, by: Optional[int] = None) -> bool:
    """Bitta filial qoidasi («Filiallar» sahifasidagi tugma). Chaqiruvchi commit qiladi."""
    if not branch_id or int(branch_id) <= 0:
        return False
    changed = await _set(control, tenant_id, int(branch_id), bool(on), by)
    await control.flush()
    return changed


# --------------------------------------------------------------------------- tasdiq kutayotganlar

async def open_request(tenant_id: int, phone: str, *, name: Optional[str], source: str,
                       branch_id: Optional[int], renew: bool = True) -> int:
    """Odam tasdiq kutadi: markaziy hisob (yo'q bo'lsa ochiladi — kassa QR shu hisobga imzolanadi) va `WAITING`
    so'rovi. Kompaniya mijozi ham, 1C yozuvi ham OCHILMAYDI. Qaytadi: hisob id. Takror chaqirish xavfsiz.
    `renew=False` — kutayotgan ulanish holatini tekshirish (`PENDING`): allaqachon kutayotgan so'rovning manbasi
    (`source`) o'zgarmaydi."""
    source = source if source in SOURCES else "BOT"
    for attempt in (1, 2):
        try:
            async with tenancy.control_session() as control:
                account = (await control.execute(select(CustomerAccount).where(CustomerAccount.phone == phone))).scalar_one_or_none()
                if account is None:
                    account = CustomerAccount(phone=phone, name=name)
                    control.add(account)
                    await control.flush()
                elif name and not account.name:
                    account.name = name
                now = datetime.now()
                row = (await control.execute(select(CustomerSignupRequest).where(
                    CustomerSignupRequest.tenant_id == tenant_id, CustomerSignupRequest.account_id == account.id))).scalar_one_or_none()
                if row is None:
                    row = CustomerSignupRequest(tenant_id=tenant_id, account_id=account.id, phone=phone, created_at=now)
                    control.add(row)
                elif row.status != WAITING:          # avval yopilgan / bekor qilingan — yangidan kutadi
                    row.created_at = now
                    row.confirmed_at = row.customer_id = row.confirmed_by = row.confirmed_branch_id = row.via = None
                if renew or row.status != WAITING or not row.source:
                    row.source = source
                row.status, row.phone, row.seen_at = WAITING, phone, now
                # Ro'yxatda ko'rinadigan ism — kassa mijozni aynan shu ism bilan ochadi (hisobdagi ism)
                row.name = account.name or name or row.name
                if branch_id:
                    row.branch_id = int(branch_id)
                await control.commit()
                return account.id
        except IntegrityError:                       # ikki so'rov bir vaqtda — ikkinchisi mavjud qatorni topadi
            if attempt == 2:
                raise
    raise RuntimeError("signup request")             # yetib kelinmaydi


async def settle(tenant_id: int, account_id: Optional[int], customer_id: Optional[int], *, via: str,
                 by: Optional[str] = None, branch_id: Optional[int] = None) -> bool:
    """Hisob kompaniya mijoziga bog'landi — kutayotgan so'rov bo'lsa yopiladi. Qaytadi: so'rov kutayotgan edimi."""
    if not account_id:
        return False
    async with tenancy.control_session() as control:
        row = (await control.execute(select(CustomerSignupRequest).where(
            CustomerSignupRequest.tenant_id == tenant_id, CustomerSignupRequest.account_id == account_id,
            CustomerSignupRequest.status == WAITING))).scalar_one_or_none()
        if row is None:
            return False
        row.status, row.confirmed_at, row.customer_id = CONFIRMED, datetime.now(), customer_id
        row.via, row.confirmed_by, row.confirmed_branch_id = (via or "")[:10] or None, (by or "")[:150] or None, branch_id
        await control.commit()
        return True


async def cancel(control: AsyncSession, tenant_id: Optional[int], account_id: Optional[int]) -> int:
    """Kutayotgan so'rov(lar)ni bekor qilish: `tenant_id` berilsa shu kompaniyada, berilmasa hisobning hammasi
    (hisob o'chirilganda). Chaqiruvchi commit qiladi."""
    if not account_id:
        return 0
    query = select(CustomerSignupRequest).where(CustomerSignupRequest.account_id == account_id,
                                                CustomerSignupRequest.status == WAITING)
    if tenant_id:
        query = query.where(CustomerSignupRequest.tenant_id == tenant_id)
    rows = (await control.execute(query)).scalars().all()
    for row in rows:
        row.status = CANCELLED
    return len(rows)


async def request_of(control: AsyncSession, tenant_id: int, account_id: int) -> Optional[CustomerSignupRequest]:
    return (await control.execute(select(CustomerSignupRequest).where(
        CustomerSignupRequest.tenant_id == tenant_id, CustomerSignupRequest.account_id == account_id))).scalar_one_or_none()


async def waiting(control: AsyncSession, tenant_id: Optional[int], *, source: Optional[str] = None,
                  limit: Optional[int] = 200) -> list[CustomerSignupRequest]:
    """Tasdiq kutayotganlar (yangisi oldin) — admin sahifalari uchun."""
    if not tenant_id:
        return []
    query = select(CustomerSignupRequest).where(CustomerSignupRequest.tenant_id == tenant_id,
                                                CustomerSignupRequest.status == WAITING)
    if source:
        query = query.where(CustomerSignupRequest.source == source)
    query = query.order_by(CustomerSignupRequest.created_at.desc(), CustomerSignupRequest.id.desc())
    if limit:
        query = query.limit(limit)
    return list((await control.execute(query)).scalars().all())


async def waiting_counts(control: AsyncSession, tenant_id: Optional[int]) -> dict[str, int]:
    """Kutayotganlar soni manba bo'yicha: `{"BOT": n, "APP": n, "total": n}`."""
    out = {key: 0 for key in SOURCES}
    if tenant_id:
        for source, count in (await control.execute(
                select(CustomerSignupRequest.source, func.count(CustomerSignupRequest.id)).where(
                    CustomerSignupRequest.tenant_id == tenant_id, CustomerSignupRequest.status == WAITING)
                .group_by(CustomerSignupRequest.source))).all():
            out[source] = out.get(source, 0) + int(count or 0)
    out["total"] = sum(out.values())
    return out


# --------------------------------------------------------------------------- kassa tasdiqladi

def actor_name(user) -> Optional[str]:
    """Tasdiqlagan xodim — jurnal uchun (ism-familiya, bo'lmasa login)."""
    full = " ".join(p for p in (getattr(user, "first_name", None), getattr(user, "last_name", None)) if p).strip()
    return (full or getattr(user, "username", None) or "")[:150] or None


async def confirm(tenant_id: int, account_id: int, customer_id: int, *, via: str = "ADMIN",
                   by: Optional[str] = None, branch_id: Optional[int] = None) -> None:
    """Mijoz kompaniyaga bog'landi — kutayotgan so'rov yopiladi, botdagi chat faollashadi va mijozga «tasdiqlandi»
    xabari boradi. `via` — kim yopdi: `QR` (kassa skanerladi) yoki `ADMIN` (admin panelidagi «Tasdiqlash» tugmasi).
    Xatosi chaqiruvchini buzmaydi (kassa javobi / panel amali baribir bajarilgan)."""
    try:
        await settle(tenant_id, account_id, customer_id, via=via, by=by, branch_id=branch_id)
    except Exception as e:  # noqa: BLE001
        _log.warning("signup confirm settle (tenant %s, account %s): %s", tenant_id, account_id, e)
    try:
        from apps.customer_bot import notify as bot_notify
        await bot_notify.signup_confirmed(tenant_id, account_id, customer_id)
    except Exception as e:  # noqa: BLE001
        _log.warning("signup confirm notify (tenant %s, account %s): %s", tenant_id, account_id, e)


async def confirmed_at_till(tenant_id: int, account_id: int, customer_id: int, *, by: Optional[str] = None,
                            branch_id: Optional[int] = None) -> None:
    """Kassa mijoz QR ini skanerladi (`attach_customer_by_qr`, commit'dan KEYIN, fon vazifasi) — `confirm(via="QR")`."""
    await confirm(tenant_id, account_id, customer_id, via="QR", by=by, branch_id=branch_id)
