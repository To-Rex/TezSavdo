"""Valyuta kurslari va filialning «valyutada savdo» sozlamasi (`docs/MULTI_CURRENCY.md`).

* Kurslar 1C dan keladi (`POST /sync/from-1c`, `entity_type: CURRENCY_RATE` — `apps/sync/services.upsert_currency_rates`)
  yoki admin panelda qo'lda kiritiladi («Valyuta kurslari»). Har yozuv tarixda qoladi.
* Amaldagi kurs (`current_rates`): har valyuta uchun `valid_from` i hozirgacha bo'lgan eng oxirgi qator; filialning o'z
  kursi va kompaniya kursi bir vaqtda bo'lsa — yangirog'i, teng bo'lsa filialniki.
* Filial sozlamasi `branches.currency_sale_enabled` — STANDART O'CHIQ. Kassaga faqat ikkalasi bo'lsa «yoqilgan» deb
  boradi (`sale_settings`): belgi yoqilgan VA kamida bitta kurs yuklangan. Kurs yo'q — xuddi o'chirilgandek; admin
  panel kurs yuklanmaguncha belgini yoqishga ham qo'ymaydi (`can_enable`).

Service funksiyalar commit qilmaydi — chaqiruvchi qiladi.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.branch.models import Branch
from apps.currency import money
from apps.currency.models import CurrencyRate

BASE = money.BASE
NO_RATE = "Valyutada savdoni yoqish uchun avval kamida bitta valyuta kursini yuklang (1C dan yoki «Valyuta kurslari» da)"


@dataclass(frozen=True)
class RateInfo:
    currency: str
    rate: Decimal
    valid_from: datetime
    name: str
    symbol: str
    branch_id: Optional[int]          # None — kompaniya kursi
    source: str
    id: int

    def as_dict(self) -> dict:
        """Kassaga boradigan ko'rinish (`/sync/catalog` → `settings.currency_sale.rates[]`)."""
        return {"currency": self.currency, "rate": money.trim(self.rate), "name": self.name, "symbol": self.symbol,
                "valid_from": self.valid_from.isoformat(timespec="seconds")}


def _info(row: CurrencyRate) -> RateInfo:
    return RateInfo(currency=row.currency, rate=Decimal(row.rate), valid_from=row.valid_from,
                    name=money.name_of(row.currency, row.name), symbol=money.symbol_of(row.currency),
                    branch_id=row.branch_id, source=row.source or "1C", id=row.id)


async def _company_of(session: AsyncSession, branch_id: Optional[int]) -> Optional[int]:
    if not branch_id:
        return None
    return (await session.execute(select(Branch.company_id).where(Branch.id == branch_id))).scalar_one_or_none()


def _scope(branch_id: Optional[int], company_id: Optional[int]):
    """Filialga tegishli kurslar: filialning o'ziniki va kompaniyaniki (filialsiz)."""
    company_wide = CurrencyRate.branch_id.is_(None)
    if company_id is not None:
        company_wide = and_(company_wide, or_(CurrencyRate.company_id == company_id, CurrencyRate.company_id.is_(None)))
    if branch_id:
        return or_(CurrencyRate.branch_id == branch_id, company_wide)
    return company_wide


async def current_rates(session: AsyncSession, branch_id: Optional[int], *, company_id: Optional[int] = None,
                        at: Optional[datetime] = None) -> list[RateInfo]:
    """Filial uchun amaldagi kurslar (valyuta kodi tartibida). So'mning o'zi ro'yxatda yo'q."""
    if company_id is None:
        company_id = await _company_of(session, branch_id)
    rows = (await session.execute(
        select(CurrencyRate).where(CurrencyRate.deleted_at.is_(None), CurrencyRate.valid_from <= (at or datetime.now()),
                                   CurrencyRate.currency != BASE, _scope(branch_id, company_id))
        .order_by(CurrencyRate.currency, CurrencyRate.valid_from.desc(),
                  CurrencyRate.branch_id.is_(None), CurrencyRate.id.desc()))).scalars().all()
    latest: dict[str, CurrencyRate] = {}
    for row in rows:                      # har valyutaning birinchi qatori — eng yangisi (teng bo'lsa filialniki)
        latest.setdefault(row.currency, row)
    return [_info(latest[code]) for code in sorted(latest)]


async def rate_of(session: AsyncSession, branch_id: Optional[int], currency: str, *,
                  at: Optional[datetime] = None) -> Optional[Decimal]:
    """Bitta valyutaning amaldagi kursi (so'm — 1; kurs yuklanmagan — None)."""
    code = money.normalize(currency)
    if code == BASE:
        return money.ONE
    for info in await current_rates(session, branch_id, at=at):
        if info.currency == code:
            return info.rate
    return None


async def branch_flag(session: AsyncSession, branch_id: Optional[int]) -> bool:
    if not branch_id:
        return False
    return bool((await session.execute(select(Branch.currency_sale_enabled).where(Branch.id == branch_id))).scalar_one_or_none())


async def can_enable(session: AsyncSession, branch_id: int) -> bool:
    """Filialda valyutada savdoni yoqsa bo'ladimi: kamida bitta kurs yuklangan."""
    return bool(await current_rates(session, branch_id))


async def sale_settings(session: AsyncSession, branch_id: Optional[int]) -> dict:
    """Kassaga boradigan sozlama. `enabled` — filialda yoqilgan VA kurs yuklangan; aks holda kurslar ham yuborilmaydi
    (kassa xuddi hozirgidek faqat so'mda ishlaydi)."""
    off = {"enabled": False, "base": BASE, "rates": []}
    if not await branch_flag(session, branch_id):
        return off
    rates = await current_rates(session, branch_id)
    if not rates:
        return off
    return {"enabled": True, "base": BASE, "rates": [r.as_dict() for r in rates]}


async def set_rate(session: AsyncSession, *, company_id: Optional[int], branch_id: Optional[int], currency: str, rate,
                   valid_from: Optional[datetime] = None, name: Optional[str] = None, source: str = "ADMIN",
                   created_by: Optional[int] = None, external_id: Optional[str] = None,
                   multiplier=None) -> tuple[CurrencyRate, bool]:
    """Kurs yozadi. Kalit: `external_id` (bo'lsa), aks holda (kompaniya, filial, valyuta, `valid_from`) — shu kalit
    bilan qayta yuborilsa o'sha qator yangilanadi. Qaytadi: (qator, yangi yaratildimi). Xato — `money.CurrencyError`."""
    code = money.normalize(currency)
    if code == BASE:
        raise money.CurrencyError("so'm — asosiy valyuta, unga kurs berilmaydi")
    value = money.parse_rate(rate, multiplier)
    when = (valid_from or datetime.now()).replace(microsecond=0)
    row = None
    if external_id:
        row = (await session.execute(select(CurrencyRate).where(CurrencyRate.external_id == external_id))).scalar_one_or_none()
    if row is None:
        query = select(CurrencyRate).where(CurrencyRate.currency == code, CurrencyRate.valid_from == when,
                                           CurrencyRate.deleted_at.is_(None))
        query = query.where(CurrencyRate.branch_id == branch_id if branch_id else CurrencyRate.branch_id.is_(None))
        query = query.where(CurrencyRate.company_id == company_id if company_id is not None else CurrencyRate.company_id.is_(None))
        if external_id:
            query = query.where(CurrencyRate.external_id.is_(None))
        row = (await session.execute(query.order_by(CurrencyRate.id.desc()).limit(1))).scalar_one_or_none()
    created = row is None
    if row is None:
        row = CurrencyRate(company_id=company_id, branch_id=branch_id or None, currency=code, created_by=created_by)
        session.add(row)
    row.currency, row.rate, row.valid_from, row.source = code, value, when, (source or "1C")[:10]
    row.branch_id, row.deleted_at = branch_id or None, None
    if external_id:
        row.external_id = external_id
    if name is not None:
        row.name = (str(name).strip()[:100] or None)
    await session.flush()
    return row, created


async def set_branch_flag(session: AsyncSession, branch: Branch, on: bool) -> bool:
    """Filialda valyutada savdoni yoqadi / o'chiradi. Kurs yuklanmagan filialda YOQIB BO'LMAYDI — `CurrencyError`
    (o'chirish har doim mumkin). Qaytadi: qiymat o'zgardimi. Chaqiruvchi commit qiladi."""
    on = bool(on)
    if on and not await can_enable(session, branch.id):
        raise money.CurrencyError(NO_RATE)
    if bool(branch.currency_sale_enabled) == on:
        return False
    branch.currency_sale_enabled = on
    await session.flush()
    return True


async def set_company_flag(session: AsyncSession, branches, on: bool) -> tuple[int, list[str]]:
    """KOMPANIYA darajasi: valyutada savdoni berilgan (kompaniyaning hamma) filiallarida yoqadi / o'chiradi. Har
    filialga o'sha `set_branch_flag` qoidasi: kurs yuklanmagan filial YOQILMAYDI (qolganlari yoqiladi), o'chirish har
    doim mumkin. Alohida saqlanadigan kompaniya belgisi YO'Q — kompaniya holati filiallardan o'qiladi.
    Qaytadi: (o'zgargan filiallar soni, kursi yo'qligi uchun yoqilmagan filial nomlari). Chaqiruvchi commit qiladi."""
    changed, skipped = 0, []
    for branch in branches:
        try:
            changed += await set_branch_flag(session, branch, on)
        except money.CurrencyError:
            skipped.append(branch.name)
    return changed, skipped


async def set_company_choice(session: AsyncSession, company_ids, branches, on: bool) -> tuple[int, list[str], bool]:
    """KOMPANIYA TANLOVI (`companies.currency_sale_enabled`, egasining talabi 2026-12-19) + shu kompaniyaning hamma
    filiali (`set_company_flag` qoidasi o'zgarmagan: kursi yo'q filial yoqilmaydi, qolgani yoqiladi). Tanlov yangi
    filialga meros bo'ladi (`apps/branch/models.py`). Filiallari BOR, lekin hech birida kurs yo'q bo'lsa yoqish
    bajarilmaydi va tanlov ham saqlanmaydi (chaqiruvchi `NO_RATE` ni aytadi); filiali yo'q kompaniyada faqat tanlov
    saqlanadi. Alohida filial tugmasi tanlovga TEGMAYDI. Qaytadi: (o'zgargan filiallar, kursi yo'qligi uchun yoqilmagan
    filial nomlari, tanlov saqlandimi). Chaqiruvchi commit qiladi."""
    from apps.company.models import Company

    branches = list(branches)
    changed, skipped = await set_company_flag(session, branches, on)
    if on and branches and len(skipped) == len(branches):
        return 0, skipped, False
    for cid in {c for c in company_ids if c is not None}:
        company = await session.get(Company, cid)
        if company is not None:
            company.currency_sale_enabled = on
    await session.flush()
    return changed, skipped, True


async def switch_company(session: AsyncSession, company_id: int, on: bool) -> tuple[bool, str]:
    """«Kompaniyalar» sahifasi (qator menyusi va dialog): tanlov + kompaniyaning hamma tirik filiali.
    Qaytadi: (bajarildimi, foydalanuvchiga matn). Chaqiruvchi commit qiladi."""
    branches = (await session.execute(
        select(Branch).where(Branch.company_id == company_id, Branch.deleted_at.is_(None)).order_by(Branch.name)
    )).scalars().all()
    _changed, skipped, stored = await set_company_choice(session, [company_id], branches, on)
    if not stored:
        return False, NO_RATE
    if not branches:
        return True, ("Valyutada savdo yoqildi — filial qo'shilganda shu holatda ochiladi" if on
                      else "Valyutada savdo o'chirildi")
    if not on:
        return True, "Valyutada savdo hamma filialda o'chirildi — kassalar faqat so'mda ishlaydi"
    done = len(branches) - len(skipped)
    if skipped:
        return True, (f"Valyutada savdo {done} ta filialda yoqildi. Kursi yuklanmagan filial yoqilmadi: "
                      f"{', '.join(skipped)} — kurs yuklangach yana bir marta yoqing")
    return True, f"Valyutada savdo hamma filialda yoqildi ({done} ta)"


async def delete_rate(session: AsyncSession, rate_id: int, *, company_id: Optional[int] = None) -> Optional[CurrencyRate]:
    """Xato kiritilgan kursni olib tashlaydi (soft delete — tarixda qoladi, hisobga kirmaydi). Topilmasa None."""
    row = await session.get(CurrencyRate, rate_id)
    if row is None or row.deleted_at is not None:
        return None
    if company_id is not None and row.company_id not in (None, company_id):
        return None
    row.deleted_at = datetime.now()
    await session.flush()
    return row


async def enabled_branch_ids(session: AsyncSession, company_id: Optional[int] = None) -> set[int]:
    query = select(Branch.id).where(Branch.currency_sale_enabled == True, Branch.deleted_at.is_(None))  # noqa: E712
    if company_id is not None:
        query = query.where(Branch.company_id == company_id)
    return set((await session.execute(query)).scalars().all())


async def history(session: AsyncSession, *, company_id: Optional[int] = None, branch_id: Optional[int] = None,
                  currency: Optional[str] = None, limit: int = 200) -> list[CurrencyRate]:
    """Kurslar tarixi (yangisi oldin) — admin sahifasi uchun. `branch_id` berilsa shu filial + kompaniya kurslari."""
    query = select(CurrencyRate).where(CurrencyRate.deleted_at.is_(None))
    if company_id is not None:
        query = query.where(or_(CurrencyRate.company_id == company_id, CurrencyRate.company_id.is_(None)))
    if branch_id:
        query = query.where(or_(CurrencyRate.branch_id == branch_id, CurrencyRate.branch_id.is_(None)))
    if currency:
        query = query.where(CurrencyRate.currency == money.normalize(currency))
    return list((await session.execute(query.order_by(CurrencyRate.valid_from.desc(), CurrencyRate.id.desc()).limit(limit))).scalars().all())
