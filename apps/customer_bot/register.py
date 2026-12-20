"""Mijoz botda raqamini ulashdi → kompaniya mijoziga bog'lash (OTP'siz: Telegram raqamni o'zi tasdiqlaydi).

Tartib kassadagi QR biriktirish (`customer/routes.py: attach_customer_by_qr`) bilan bir xil:
1) hisob shu kompaniyaga allaqachon bog'langan — `EXISTING`;
2) kompaniyada shu telefonli mijoz bor — bog'lanadi, `LINKED`;
3) yo'q: kompaniya sozlamasi ruxsat bersa (`customer_bots.signup`) yangi mijoz ochiladi — `CREATED`; kompaniyada 1C
   sozlangan va `signup_1c` yoqilgan bo'lsa avval 1C da (`add_client`) yaratiladi va o'sha kod bilan yoziladi. 1C javob
   bermasa mijoz ochilmaydi (`FAILED`) — ikki tizimda nomuvofiq yozuv paydo bo'lmasin; mijozga «keyinroq urinib
   ko'ring» deyiladi. Ruxsat bo'lmasa — `NOT_FOUND` («do'konga murojaat qiling»).
Kompaniya «do'konda tasdiqlash» ni yoqqan bo'lsa (`apps/customer/signup_confirm.py`: butun kompaniya, shu filial yoki
filial noma'lum) HAR BIR YANGI ULANISH (`connection=NEW`) — 1), 2) va 3) holatlarning hammasi — darhol o'tmaydi:
`WAITING`, faqat markaziy hisob va «tasdiq kutilmoqda» so'rovi (yangi odamga mijoz ham, 1C yozuvi ham ochilmaydi);
kassa QR ini skanerlagach (`attach_customer_by_qr`) ulanadi (ro'yxatdagi mijozga, yo'q bo'lsa yangi ochilib).
`PENDING` — kutayotgan ulanish tekshiruvi: so'rov kassada tasdiqlangan bo'lsagina o'tadi. `KEPT` — o'rnatilgan ulanish
(faol bot chati, ilova jurnalidagi hisob): kompaniyaga bog'lanish faol (`EXISTING`) ekan tasdiq so'ralmaydi.
Global hisob va bog'lanish `mobile_service.ensure_account_and_link` orqali (mobil ilova, kassa bilan bir xil).
"""
from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import select

from apps.customer import signup_confirm
from apps.customer.control_models import CustomerAccount, CustomerCompanyLink
from apps.customer.mobile_service import ensure_account_and_link, normalize_phone
from apps.customer.models import Customer
from config import tenancy

SIGNUP_COMMENT = "TezSavdo Telegram bot: mijoz o'zi ro'yxatdan o'tdi"
# Ulanish turi (`join(connection=…)`, `apps/customer/signup_confirm.py`)
NEW, PENDING, KEPT = "NEW", "PENDING", "KEPT"
DEFAULT_NAME = "Telegram mijoz"
_locks: dict[tuple[int, str], asyncio.Lock] = {}


@dataclass
class Joined:
    status: str                       # EXISTING | LINKED | CREATED | WAITING | NOT_FOUND | BLOCKED | FAILED | BAD_PHONE
    account_id: Optional[int] = None
    customer_id: Optional[int] = None
    customer_name: Optional[str] = None
    phone: Optional[str] = None
    error: Optional[str] = None
    was_waiting: bool = False         # muvaffaqiyatli kirishda: bu odam do'konda tasdiq kutayotgan edi

    @property
    def ok(self) -> bool:
        return self.status in ("EXISTING", "LINKED", "CREATED")

    @property
    def waiting(self) -> bool:
        """Yangi odam do'konda tasdiq kutadi (mijoz hali ochilmagan; `account_id` — QR imzolanadigan hisob)."""
        return self.status == "WAITING"

    @property
    def ask_name(self) -> bool:
        """Ism yaroqsiz — chaqiruvchi ismni so'raydi va `ask_name=False` bilan qayta chaqiradi (hech narsa yozilmagan)."""
        return self.status == "ASK_NAME"


def clean_name(first: Optional[str], last: Optional[str]) -> str:
    name = " ".join(p.strip() for p in (first or "", last or "") if p and p.strip())
    return name[:120] or DEFAULT_NAME


# --------------------------------------------------------------------------- ism tekshiruvi
#
# Telegram profili (va ilova) nomi erkin matn: `😀😀😀`, `12345`, `Ali 123` — o'sha holicha mijoz kartochkasiga,
# 1C ga va kassa ro'yxatiga yozilardi. Bu modul ularni ajratadi va foydalanuvchidan qayta so'rash imkonini beradi
# (egasining talabi 2026-12-07).
#
# QOIDA (yumshatma — qasddan keng, yolg'on rad bermasin):
#   * ismda KAMIDA BITTA HARF bo'lishi shart — `Ali Valiyev`, `Али Валиев`, `O'ktam`, `Abdulla-Zoda` o'tadi,
#     `😀😀😀`, `12345`, `!!!`, `---` o'tmaydi («-" faqat chiziqcha, harf emas);
#   * harf, bo'shliq, apostrof (`' ’ ʻ `), chiziqcha (`-`) va nuqta (qisqartma: `A. Valiyev`) ruxsat etiladi;
#     raqam va boshqa belgi (`@ # $ % + / \ | < > …`) rad etiladi;
#   * kirill ham, lotin ham — ikkalasi bir xilda (O'zbekiston ismlari ikkala alifboda yoziladi);
#   * ko'pi bilan 120 belgi; BIRTA harf (`A`) ham o'tadi — ismning qisqartmasi bo'lishi mumkin.
#
# MUHIM: bu funksiyalar HECH NARSANI RAD ETMAYDI — `join` baribir ishlaydi. Faqat «bu ism yaroqlimi?» degan
# savolga javob beradi (chaqiruvchi — bot yoki ilova — qayta so'raydimi yoki o'zida tozalab qabul qiladimi — o'zi
# hal qiladi). Sabab: eski kassa, 1C va `signup_confirm` naqshlari ismni ERKIN yozishi mumkin — ularni buzmaslik.

#: Ismda bo'lishi shart: kirill yoki lotin harf (o'zbek harflari ham)
_LETTER = re.compile(r"[A-Za-zА-Яа-яЁёЎўҚқҒғҲҳ]")
#: Faqat ruxsat etilgan belgilar (harf, bo'shliq, apostrof, chiziqcha, nuqta).
#: Apostrofning HAMMA ko'rinishi (odam qaysi klaviaturadan yozishini bilmaymiz): `'` U+0027, `‘` U+2018,
#: `’` U+2019, `ʻ` U+02BB, `ʼ` U+02BC, `` ` `` va `´`.
_NAME_CHARS = re.compile(r"^[A-Za-zА-Яа-яЁёЎўҚқҒғҲҳ'‘’ʻʼ`´\-\s.]+$")
#: Telegram/ilova yuboradigan «bo'sh» ismlar — qayta so'raladi
_HELLO = frozenset({"salom", "assalom", "hello", "hi", "привет", "здравствуйте", "ok", "ок", "okay"})
NAME_MAX = 120


def _pure(text: str) -> str:
    """Salomlashishni solishtirish uchun: harf bo'lmagan belgilar tashlanadi (`Hello!` → `hello`)."""
    return "".join(c for c in text.casefold() if c.isalpha())


def name_problem(value: Optional[str]) -> Optional[str]:
    """Ism yaroqlimi — sabab kodi (`None` — yaroqli). Matn emas (kod): chaqiruvchi o'z tilida ko'rsatadi.

    Kodlar: `empty` · `too_long` · `no_letter` (faqat raqam / emoji / tinish belgisi) ·
    `bad_chars` (raqam yoki boshqa belgi) · `hello` (salomlashish — ism emas).
    """
    text = " ".join((value or "").split())
    if not text:
        return "empty"
    if len(text) > NAME_MAX:
        return "too_long"
    if not _LETTER.search(text):
        return "no_letter"
    if _pure(text) in _HELLO:
        return "hello"
    if not _NAME_CHARS.match(text):
        return "bad_chars"
    return None


def name_ok(value: Optional[str]) -> bool:
    """Ism yaroqlimi (bot / ilova / kassa tekshiruvi uchun bitta qoida)."""
    return name_problem(value) is None


def tidy_name(value: Optional[str]) -> str:
    """Ismni ko'rinish uchun tozalaydi: bo'shliqlar birlashtiriladi, chetlari kesiladi, uzunligi chegaralanadi.

    RAD ETMAYDI va o'zgartirmaydi (raqamni olib tashlamaydi) — faqat ko'rinish (`register.clean_name` ham shu).
    """
    return " ".join((value or "").split())[:NAME_MAX]


async def _company(ts, tid: int):
    from apps.company.models import Company
    row = (await ts.execute(select(Company).where(Company.id == tid, Company.deleted_at.is_(None)))).scalar_one_or_none()
    if row is None:
        row = (await ts.execute(select(Company).where(Company.deleted_at.is_(None)).order_by(Company.id).limit(1))).scalar_one_or_none()
    return row


async def _create_in_1c(company, name: str, phone: str, comment: str = SIGNUP_COMMENT) -> str:
    """1C da yangi mijoz (`add_client`) — kompaniya 1C hisobi bilan (foydalanuvchi yo'q). Xato — HTTPException."""
    from apps.customer.routes import create_client_in_1c
    actor = SimpleNamespace(company_rel=company, user_1c_login="", user_1c_password="")
    return await create_client_in_1c(actor, client_name=name, phone=phone, comment=comment, company=company,
                                     kind="INDIVIDUAL", role="CUSTOMER", is_active=True)


def onec_ready(company) -> bool:
    from apps.customer.routes import onec_configured
    actor = SimpleNamespace(company_rel=company, user_1c_login="", user_1c_password="")
    return onec_configured(actor, company)


async def join(tid: int, raw_phone: str, *, name: str, signup: bool, signup_1c: bool,
               branch_id: Optional[int] = None, comment: str = SIGNUP_COMMENT, source: str = "BOT",
               connection: str = NEW, ask_name: bool = True) -> Joined:
    """`comment` — yangi mijoz 1C da ochilganda yoziladigan izoh (qayerdan kelgani): Telegram boti (standart) yoki
    kompaniyaning alohida mobil ilovasi (`apps/customer_app`) — qoida ikkalasida bir xil. `source` (BOT | APP) —
    «do'konda tasdiq kutilmoqda» so'rovida qayerdan kelgani. `connection` — NEW | PENDING | KEPT (modul izohi).

    `ask_name` — ism yaroqsiz bo'lsa YANGI mijoz ochilmaydi va `ASK_NAME` qaytadi (chaqiruvchi ismni so'raydi va
    keyin `ask_name=False` + qo'lda yozilgan ism bilan qayta chaqiradi). `False` — ism allaqachon so'ralgan yoki
    qo'lda kiritilgan: hech narsa so'ralmaydi (botning kutish holati, kassa, tasdiq tekshiruvi — avvalgidek)."""
    try:
        phone = normalize_phone(raw_phone)
    except HTTPException:
        return Joined("BAD_PHONE")
    # Bitta raqam ikki marta tez yuborilsa ikki mijoz ochilmasin (jarayon ichida navbat)
    key = (tid, phone)
    lock = _locks.setdefault(key, asyncio.Lock())
    try:
        async with lock:
            return await _join(tid, phone, name=name, signup=signup, signup_1c=signup_1c, branch_id=branch_id,
                               comment=comment, source=source, connection=connection, ask_name=ask_name)
    finally:
        if not lock.locked() and _locks.get(key) is lock:
            _locks.pop(key, None)


async def _must_confirm(tid: int, account_id: Optional[int], connection: str, status: str) -> bool:
    """Qoida qo'llanadigan ulanish kassada tasdiqlanishi kerakmi (qoidaning o'zi chaqiruvchida tekshirilgan)."""
    if connection == KEPT and status == "EXISTING":       # o'rnatilgan ulanish, kompaniyaga bog'lanish faol
        return False
    if connection == PENDING:                             # kutayotgan ulanish: kassa tasdiqlagan bo'lsa o'tadi
        return not await signup_confirm.confirmed(tid, account_id)
    return True                                           # yangi ulanish (KEPT, lekin bog'lanish uzilgan — ham)


async def _join(tid: int, phone: str, *, name: str, signup: bool, signup_1c: bool, branch_id: Optional[int],
                comment: str = SIGNUP_COMMENT, source: str = "BOT", connection: str = NEW,
                ask_name: bool = True) -> Joined:
    async with tenancy.control_session() as control:
        account = (await control.execute(select(CustomerAccount).where(CustomerAccount.phone == phone))).scalar_one_or_none()
        if account is not None and account.status != "ACTIVE":
            return Joined("BLOCKED", account_id=account.id, phone=phone)
        if account is not None:
            # Hisobdagi ism — MANBA: yaroqli bo'lsa o'sha ishlatiladi (Telegram'dan kelgan buzuq ism uni bosmaydi
            # va bekorga so'ralmaydi). Yaroqsiz bo'lsa — yaxshi ism bilan almashtiriladi (`open_request` keyin eski
            # buzuq ismni ustun qo'yib qo'ymasin).
            if name_ok(account.name):
                name = account.name
            elif name_ok(name):
                account.name = " ".join((name or "").split())[:120]
                await control.flush()
        linked_ids = list((await control.execute(select(CustomerCompanyLink.customer_id).where(
            CustomerCompanyLink.account_id == account.id, CustomerCompanyLink.tenant_id == tid,
            CustomerCompanyLink.status == "ACTIVE").order_by(CustomerCompanyLink.id.desc()))).scalars().all()) if account else []

    status = "EXISTING"
    async with tenancy.tenant_session(tid) as ts:
        customer = None
        if linked_ids:
            customer = (await ts.execute(select(Customer).where(Customer.id.in_(linked_ids), Customer.deleted_at.is_(None))
                                         .order_by(Customer.id))).scalars().first()
        if customer is None:
            status = "LINKED"
            customer = (await ts.execute(select(Customer).where(Customer.phone_number.in_([phone, phone.lstrip("+")]),
                                                                Customer.deleted_at.is_(None)).order_by(Customer.id))).scalars().first()
        if customer is None and not signup:
            return Joined("NOT_FOUND", phone=phone)
        # Ism yaroqsiz (faqat raqam / emoji / salomlashish) va YANGI mijoz ochilishi kerak — hech narsa yozilmaydi,
        # chaqiruvchi ismni so'raydi (`ask_name=False` — allaqachon so'ralgan / kassadan kelgan). Ro'yxatdagi
        # mijozning ismi bazada bor — so'ralmaydi (egasining talabi 2026-12-07).
        if customer is None and ask_name and name_problem(name):
            return Joined("ASK_NAME", phone=phone, error=name_problem(name))
        # Do'konda tasdiqlash: ulanish kassa QR ni skanerlaguncha o'tmaydi — yangi odamga mijoz ham, 1C yozuvi ham
        # hozir ochilmaydi; ro'yxatdagi mijozga ham, bog'langan hisobga ham (egasining qarori — har ulanishda)
        if await signup_confirm.required(tid, branch_id) and await _must_confirm(
                tid, account.id if account is not None else None, connection, status if customer is not None else "CREATED"):
            # Kutayotgan so'rov manbasi: yangi ulanish yozadi; kutish tekshiruvi — faqat ilova (u tasdiqni so'rov
            # manbasi bo'yicha taniydi; bot chatini kassa tasdig'i o'zi faollashtiradi)
            account_id = await signup_confirm.open_request(tid, phone, name=name, source=source, branch_id=branch_id,
                                                           renew=connection != PENDING or source == "APP")
            return Joined("WAITING", account_id=account_id, phone=phone)
        if customer is None:
            status = "CREATED"
            external_id = None
            company = await _company(ts, tid)
            if signup_1c and company is not None and onec_ready(company):
                try:
                    external_id = await _create_in_1c(company, name, phone, comment)
                except HTTPException as e:
                    return Joined("FAILED", phone=phone, error=f"1C: {str(e.detail)[:300]}")
                customer = (await ts.execute(select(Customer).where(Customer.external_id == external_id))).scalar_one_or_none()
                if customer is not None:          # 1C shu kodni qayta berdi (telefon 1C da bor edi) — mavjudini tiklaymiz
                    customer.deleted_at = None
                    customer.phone_number = customer.phone_number or phone
            if customer is None:
                customer = Customer(name=name, phone_number=phone, company_id=tid, external_id=external_id)
                ts.add(customer)
            await ts.commit()
            await ts.refresh(customer)
        customer_id, customer_name = customer.id, customer.name
    await ensure_account_and_link(phone, tid, customer_id, customer_name, branch_id=branch_id)
    async with tenancy.control_session() as control:
        account = (await control.execute(select(CustomerAccount).where(CustomerAccount.phone == phone))).scalar_one_or_none()
        if account is None:
            return Joined("FAILED", phone=phone, error="markaziy hisob ochilmadi")
        if account.status != "ACTIVE":
            return Joined("BLOCKED", account_id=account.id, phone=phone)
        joined = Joined(status, account_id=account.id, customer_id=customer_id, customer_name=account.name or customer_name, phone=phone)
    # Tasdiq kutayotgan edi, endi qoida tegmaydi (o'chirildi / boshqa filial) — so'rov yopiladi
    joined.was_waiting = await signup_confirm.settle(tid, joined.account_id, customer_id, via=status)
    return joined
