"""Markaziy bank kursi (cbu.uz) — IXTIYORIY manba (egasining talabi 2026-12-19: «asosan qo'lda yuklanadi, agar kerak
bo'lsa avtomatik yuklanadigan imkoniyati ham bo'lishi kerak»).

Ikki yo'l; ikkalasi ham KOMPANIYA kursi (hamma filialga, `branch_id` bo'sh) bo'lib yoziladi, tarixda manbasi `CBU`:

  * tugma — «Valyuta kurslari» → «Markaziy bankdan hozir yuklash» (`load(force=True)`): tanlangan valyutalar kursi
    HOZIRDAN amal qiladi (qo'lda kiritilgan kursning ustiga);
  * avtomatik — STANDART O'CHIQ. Kompaniya valyutalarni tanlasa (`companies.cbu_auto_currencies`) fon vazifa Markaziy
    bankning har SANASI kursini BIR MARTA yozadi (`load(force=False)`): shu sana uchun allaqachon yozilgan (yoki
    administrator olib tashlagan) kursga qayta tegmaydi — keyin qo'lda kiritilgan kurs keyingi sanagacha o'z kuchida
    qoladi (avtomatik yuklash qo'lda kiritilgan kurs bilan «urishmaydi» — bu qoidani yumshatma).

Kurs yozadigan yagona yo'l — `service.set_rate` (+ `prices.reprice`). Sayt javob bermasa hech narsa o'zgarmaydi (oxirgi
kurs qoladi). Hech bir kompaniya avtomatik yuklashni yoqmagan bo'lsa saytga so'rov KETMAYDI; bitta javob
`CACHE_SECONDS` davomida hamma kompaniyaga yetadi. Saytga kompaniya haqida hech narsa yuborilmaydi (oddiy GET).

.env:
    CBU_RATES_URL       — manba (standart — Markaziy bankning rasmiy JSON manzili)
    CBU_RATES_INTERVAL  — avtomatik yuklash oralig'i, sekund (standart 3600; 0 — vazifa o'chiq)
"""
from __future__ import annotations

import asyncio
import os
import re
import time
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.currency import money, prices, service
from apps.currency.models import CurrencyRate

DEFAULT_URL = "https://cbu.uz/uz/arkhiv-kursov-valyut/json/"
SOURCE = "CBU"
TIMEOUT = 15
CACHE_SECONDS = 600
MAX_CODES = 40                      # `companies.cbu_auto_currencies` — VARCHAR(200)
# Sahifada tugma bo'lib turadigan valyutalar (qolgani — «Boshqa» maydoniga kod yoziladi)
COMMON = tuple(code for code in money.KNOWN if code != money.BASE)

_cache: Optional[tuple[float, dict[str, "Quote"]]] = None
_task: asyncio.Task | None = None


class CbuError(money.CurrencyError):
    """Markaziy bank saytidan kurs olinmadi — matni foydalanuvchiga ko'rsatiladi."""


@dataclass(frozen=True)
class Quote:
    currency: str
    rate: Decimal                   # 1 birlik valyuta necha so'm (sayt «Nominal» i 1 ga keltirilgan)
    day: date                       # kurs qaysi sanadan
    name: Optional[str]             # faqat bizning ro'yxatda yo'q valyuta uchun (saytdagi nomi)


def parse(payload) -> dict[str, Quote]:
    """Sayt javobi (`[{Ccy, Rate, Nominal, Date, CcyNm_UZ}, …]`) → {kod: Quote}. Buzuq qator tashlab ketiladi."""
    found: dict[str, Quote] = {}
    for item in payload if isinstance(payload, list) else []:
        try:
            code = money.normalize(item.get("Ccy"))
            rate = money.parse_rate(item.get("Rate"), item.get("Nominal"))
            day = datetime.strptime(str(item.get("Date")).strip(), "%d.%m.%Y").date()
        except (money.CurrencyError, ValueError, AttributeError, TypeError, ArithmeticError):
            continue
        if code == money.BASE:
            continue
        known = code in money.KNOWN or code in money.WORLD
        found[code] = Quote(code, rate, day, None if known else (str(item.get("CcyNm_UZ") or "").strip()[:100] or None))
    return found


def codes_of(value) -> list[str]:
    """«USD, eur; rub» → ['USD', 'EUR', 'RUB'] (tartibli, takrorsiz, so'msiz). Yaroqsiz kod — `CurrencyError`."""
    codes: list[str] = []
    for part in re.split(r"[\s,;]+", str(value or "")):
        if not part:
            continue
        code = money.normalize(part)
        if code != money.BASE and code not in codes:
            codes.append(code)
    return codes[:MAX_CODES]


def listed(code: str) -> bool:
    """Markaziy bank shu valyutaga kurs e'lon qiladimi (bizdagi ro'yxat bo'yicha — saytga so'rovsiz)."""
    return code in money.KNOWN or code in money.WORLD


async def _download() -> list:
    """Yagona tarmoq so'rovi (sinovlarda almashtiriladi)."""
    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True) as client:
        response = await client.get(os.getenv("CBU_RATES_URL") or DEFAULT_URL)
        response.raise_for_status()
        return response.json()


async def quotes(fresh: bool = False) -> dict[str, Quote]:
    """Markaziy bankning joriy kurslari (bitta javob `CACHE_SECONDS` saqlanadi). Olinmasa — `CbuError`."""
    global _cache
    if not fresh and _cache is not None and time.monotonic() - _cache[0] < CACHE_SECONDS:
        return _cache[1]
    try:
        found = parse(await _download())
    except Exception as e:  # noqa: BLE001 — tarmoq, vaqt tugashi, buzuq JSON: hammasi bitta tushunarli xato
        raise CbuError("Markaziy bank sayti javob bermadi — birozdan keyin urinib ko'ring yoki kursni qo'lda kiriting") from e
    if not found:
        raise CbuError("Markaziy bank javobida kurs topilmadi — kursni qo'lda kiriting")
    _cache = (time.monotonic(), found)
    return found


def _key(company_id: int, quote: Quote) -> str:
    return f"CBU-{company_id}-{quote.currency}-{quote.day.isoformat()}"


async def load(session: AsyncSession, company_id: int, codes, *, force: bool, created_by: Optional[int] = None) -> dict:
    """Tanlangan valyutalar kursini kompaniya kursi qilib yozadi. `force` — tugma: hozirdan amal qiladi (shu sananing
    avvalgi yozuvi yangilanadi); `force=False` — avtomatik: shu sana uchun yozuv BOR bo'lsa (o'chirilgani ham) tegmaydi.
    Qaytadi: {"loaded": [(kod, kurs, sana)], "same": [kod], "missing": [kod]}. Commit — chaqiruvchida."""
    table = await quotes()
    now = datetime.now().replace(microsecond=0)
    loaded, same, missing = [], [], []
    for code in codes:
        quote = table.get(code)
        if quote is None:
            missing.append(code)
            continue
        key = _key(company_id, quote)
        if not force and await session.scalar(select(CurrencyRate.id).where(CurrencyRate.external_id == key)) is not None:
            same.append(code)
            continue
        # Sana kelajakda bo'lsa (ertangi kurs e'lon qilingan) — o'sha kundan; aks holda hozirdan
        await service.set_rate(session, company_id=company_id, branch_id=None, currency=code, rate=quote.rate,
                               valid_from=max(now, datetime.combine(quote.day, datetime.min.time())), name=quote.name,
                               source=SOURCE, created_by=created_by, external_id=key)
        loaded.append((code, quote.rate, quote.day))
    if loaded:
        await prices.reprice(session, company_id=company_id)        # valyutadagi narxlar — yangi kurs bilan
    return {"loaded": loaded, "same": same, "missing": missing}


def loaded_text(result: dict) -> str:
    """Yuklash natijasi — odam tilida («1 USD = 12 118,67 so'm, … (19.12.2026 kursi)»)."""
    parts = [f"1 {code} = {money.trim(rate)} so'm" for code, rate, _day in result["loaded"]]
    text = ", ".join(parts)
    days = sorted({day for _code, _rate, day in result["loaded"]})
    if days:
        text += f" ({days[-1]:%d.%m.%Y} kursi)"
    if result["missing"]:
        text += ("; " if text else "") + f"Markaziy bank ro'yxatida yo'q: {', '.join(result['missing'])}"
    return text


# ---------------------------------------------------------------------------------------------- avtomatik yuklash


def _interval() -> int:
    try:
        return int(os.getenv("CBU_RATES_INTERVAL", "3600") or 0)
    except ValueError:
        return 3600


async def sweep_once() -> dict:
    """Avtomatik yuklashni yoqqan kompaniyalarga joriy kursni yozadi. Qaytadi: {companies, rates}. Sayt javob bermasa
    aylanish shu yerda to'xtaydi (qolgan kompaniyalar uchun qayta so'ralmaydi) — keyingi aylanishda yana urinadi."""
    from apps.company.models import Company
    from config import tenancy

    companies = rates = 0
    for tenant in await tenancy.list_tenants():
        try:
            async with tenancy.tenant_session(tenant.id) as session:
                rows = (await session.execute(select(Company.id, Company.cbu_auto_currencies).where(
                    Company.cbu_auto_currencies != "", Company.deleted_at.is_(None)))).all()
                done = 0
                for company_id, text in rows:
                    done += len((await load(session, company_id, codes_of(text), force=False))["loaded"])
                if done:
                    await session.commit()
                    companies, rates = companies + 1, rates + done
        except CbuError as e:
            print(f"[!] Markaziy bank kursi: {e}")
            break
        except Exception as e:  # noqa: BLE001 — bitta kompaniya xatosi boshqalarini to'xtatmasin
            print(f"[!] Markaziy bank kursi: tenant {tenant.id}: {str(e).splitlines()[0][:200]}")
    return {"companies": companies, "rates": rates}


async def _loop():
    interval = _interval()
    print(f"[+] central bank rates worker started (interval={interval}s)")
    await asyncio.sleep(min(90, interval))      # startup'ni band qilmaslik uchun
    while True:
        try:
            result = await sweep_once()
            if result["rates"]:
                print(f"[currency] Markaziy bank kursi yuklandi: {result['rates']} ta ({result['companies']} kompaniya)")
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            print(f"[!] central bank rates worker: {e}")
        await asyncio.sleep(interval)


def start_worker() -> asyncio.Task | None:
    global _task
    if _interval() <= 0:
        print("[!] central bank rates worker disabled (CBU_RATES_INTERVAL=0)")
        return None
    if _task is None or _task.done():
        _task = asyncio.create_task(_loop())
    return _task


def stop_worker():
    global _task
    if _task is not None and not _task.done():
        _task.cancel()
    _task = None
