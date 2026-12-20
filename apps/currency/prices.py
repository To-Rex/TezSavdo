"""Valyutadagi narx — narxni so'mdan boshqa valyutada ham yozish (`docs/MULTI_CURRENCY.md` 11-bo'lim).

Narx yozadigan yo'llar — 1C (`PRICE`, `apps/sync/services.upsert_prices`), xodim API (`POST /products/prices`), admin
panel (tovar kartasidagi narx formasi) — `currency` ni shu modul orqali o'qiydi:

* `prices.price` HAR DOIM so'mda va `prices.currency` — uning valyutasi (UZS). Kassa, MXManager (etiketka), mijoz
  ilovasi, oshxona, hisobotlar avvalgidek shuni o'qiydi — ularning kontrakti o'zgarmaydi;
* asl narx yonida: `price_cur` (10), `price_currency` (USD), `currency_rate` (so'mga qaysi kurs bilan o'girilgani);
* kurs — narx qatorining o'z doirasidan: FILIAL narxi — shu filialning amaldagi kursi (filialniki yoki kompaniyaniki,
  yangirog'i — kassa ham aynan shu kursni oladi), KOMPANIYA narxi (`branch_id: 0`) — kompaniya kursi (filialsiz).
  Umumiy (kompaniyasiz) narx faqat so'mda;
* kurs yuklanmagan valyuta — XATO, narx yozilmaydi: 10 dollarlik tovar 10 so'mga sotilib ketmasin;
* so'mga o'girilgan narx kompaniya qadamigacha yaxlitlanadi (`companies.price_round`, standart 1 — butun so'm);
* kurs o'zgarsa (yangi kurs, kelajak sanali kurs kuchga kirdi, kurs olib tashlandi, yaxlitlash o'zgardi) `reprice`
  so'mdagi narxni qayta hisoblaydi va tovarni «touch» qiladi — kassa / MXManager deltasi va jonli hodisa shu bilan
  yetadi. Kurs yozadigan yo'llar uni darhol chaqiradi, kelajak sanali kurs uchun — fon vazifa (`price_worker.py`).
  Valyutaning amaldagi kursi qolmasa narx oxirgi so'mdagi qiymatida qoladi (sotuv to'xtamaydi);
* so'mda yozilgan narx valyuta belgilarini tozalaydi — keyingi kurs o'zgarishi unga tegmaydi.

Service funksiyalar commit qilmaydi — chaqiruvchi qiladi.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable, Optional

from sqlalchemy import Integer, Numeric, String, cast, column, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from apps.company.models import Company
from apps.currency import money, service
from apps.currency.models import CurrencyRate
from apps.product.models import Price, Product

BASE = money.BASE
ROUND_STEPS = (1, 10, 50, 100, 500, 1000)       # admin formadagi tanlov; boshqa qiymat — 1
DEFAULT_STEP = 1
CUR_PLACES = Decimal("0.000001")                 # asl narx aniqligi (sotuv qatoridagi `price_cur` kabi)
# So'mdagi narx qatorida valyuta ustunlari shu qiymatlarni oladi (avvalgi holat)
SOM_COLUMNS = {"price_cur": None, "price_currency": None, "currency_rate": None}


class PriceCurrencyError(ValueError):
    """Narx valyutasi qabul qilinmadi — narx yozilmaydi.

    `code` — barqaror kod (API: 400 `CURRENCY_INVALID` / `CURRENCY_RATE_MISSING` / `CURRENCY_NEEDS_COMPANY`),
    `str(e)` — o'zbekcha matn (API va admin panel), `raw` — 1C `errors[]` uchun inglizcha qator (o'zbekchasi va kodi
    `apps/base/errors.SYNC_REASON_RULES` da)."""

    def __init__(self, code: str, message: str, raw: str):
        super().__init__(message)
        self.code = code
        self.raw = raw


@dataclass(frozen=True)
class Converted:
    """Valyutadagi narxning yoziladigan ko'rinishi."""
    price: Decimal          # so'mda, yaxlitlangan — `prices.price`
    price_cur: Decimal      # asl narx (10.00)
    currency: str           # USD
    rate: Decimal           # 1 USD necha so'm

    def columns(self) -> dict:
        return {"price": self.price, "currency": BASE, "price_cur": self.price_cur,
                "price_currency": self.currency, "currency_rate": self.rate}


def parse_code(raw) -> str:
    """Narx valyutasi: bo'sh / so'm taxalluslari (`сум`, `so'm`, `860` …) → UZS; oxiridagi nuqta tashlanadi
    («USD.»). Yaroqsiz kod — `PriceCurrencyError` (`CURRENCY_INVALID`)."""
    text = str(raw if raw is not None else "").strip().rstrip(".").strip()
    try:
        return money.normalize(text)
    except money.CurrencyError:
        raise PriceCurrencyError("CURRENCY_INVALID", f"valyuta kodi noto'g'ri: {raw!r} (masalan UZS, USD, EUR)",
                                 f"invalid currency code '{raw}'")


def round_step(value) -> int:
    """Yaxlitlash qadami: ruxsat etilganlardan biri, aks holda 1 (butun so'm)."""
    try:
        step = int(value or DEFAULT_STEP)
    except (TypeError, ValueError):
        return DEFAULT_STEP
    return step if step in ROUND_STEPS else DEFAULT_STEP


def to_som(price_cur, rate, step=DEFAULT_STEP) -> Decimal:
    """Valyutadagi narx → so'm: narx × kurs, `step` so'mgacha yaxlitlanadi (yarmi yuqoriga). Musbat narx yaxlitlashdan
    0 bo'lib qolmaydi (juda arzon narx katta qadamda) — u holda butun so'mgacha."""
    value = Decimal(str(price_cur)) * Decimal(str(rate))
    unit = Decimal(round_step(step))
    out = (value / unit).quantize(Decimal("1"), rounding=ROUND_HALF_UP) * unit
    if out <= 0 < value:
        out = value.quantize(Decimal("1"), rounding=ROUND_HALF_UP) or Decimal("1")
    return out.quantize(money.CENT)


def amount_text(value) -> str:
    """Asl narxni ko'rsatish: kamida 2 kasr, ortiqcha nollarsiz (10.00, 10.50, 0.125)."""
    number = Decimal(str(value))
    places = 2 if number == 0 else min(6, max(2, -number.normalize().as_tuple().exponent))
    return f"{number:,.{places}f}".replace(",", " ")


def label(price_cur, currency: str) -> str:
    """«10.00 USD» — admin panel va xabarlar uchun."""
    return f"{amount_text(price_cur)} {currency}"


class RateBook:
    """Bir chaqiruv ichidagi kesh: (kompaniya, filial) → {valyuta: amaldagi kurs} va kompaniya yaxlitlash qadami."""

    def __init__(self, session: AsyncSession, at: Optional[datetime] = None):
        self.session = session
        self.at = at
        self._rates: dict[tuple, dict[str, service.RateInfo]] = {}
        self._steps: dict[int, int] = {}

    async def rates(self, company_id: Optional[int], branch_id: Optional[int]) -> dict[str, service.RateInfo]:
        """Narx qatori doirasidagi amaldagi kurslar: filial narxi — filialniki + kompaniyaniki (yangirog'i), kompaniya
        narxi — faqat kompaniya kursi (filialsiz). Kompaniyasiz — bo'sh (umumiy narx faqat so'mda)."""
        if company_id is None:
            return {}
        key = (company_id, branch_id or None)
        if key not in self._rates:
            found = await service.current_rates(self.session, branch_id or None, company_id=company_id, at=self.at)
            self._rates[key] = {r.currency: r for r in found}
        return self._rates[key]

    async def step(self, company_id: Optional[int]) -> int:
        if company_id is None:
            return DEFAULT_STEP
        if company_id not in self._steps:
            value = (await self.session.execute(
                select(Company.price_round).where(Company.id == company_id))).scalar_one_or_none()
            self._steps[company_id] = round_step(value)
        return self._steps[company_id]


async def convert(book: RateBook, *, company_id: Optional[int], branch_id: Optional[int], currency,
                  amount) -> Optional[Converted]:
    """Yoziladigan narx qatori uchun valyutani o'qiydi. So'mda (kalit yo'q, bo'sh, UZS, `сум` …) — None: narx
    avvalgidek yoziladi (valyuta ustunlari tozalanadi). Boshqa valyutada — `Converted`. Qabul qilinmasa —
    `PriceCurrencyError` (yaroqsiz kod, kurs yuklanmagan, kompaniyasiz narx)."""
    code = parse_code(currency)
    if code == BASE:
        return None
    if company_id is None:
        raise PriceCurrencyError(
            "CURRENCY_NEEDS_COMPANY",
            "umumiy (kompaniyasiz) narx faqat so'mda yoziladi — valyutadagi narxni kompaniya yoki filial narxi qilib "
            "yuboring", f"currency {code} price needs a company")
    info = (await book.rates(company_id, branch_id)).get(code)
    if info is None:
        if branch_id:
            raise PriceCurrencyError(
                "CURRENCY_RATE_MISSING",
                f"{code} kursi yuklanmagan — avval kursni yuklang (1C dan CURRENCY_RATE yoki admin panel → «Valyuta "
                f"kurslari»), keyin narxni qayta yuboring", f"currency {code} has no rate loaded")
        raise PriceCurrencyError(
            "CURRENCY_RATE_MISSING",
            f"{code} uchun kompaniya kursi (filialsiz) yuklanmagan — kompaniya narxi kompaniya kursi bilan o'giriladi: "
            f"kursni filialsiz yuklang yoki narxni filial bo'yicha yuboring", f"currency {code} has no company-wide rate loaded")
    value = Decimal(str(amount)).quantize(CUR_PLACES, rounding=ROUND_HALF_UP)
    step = await book.step(company_id)
    return Converted(price=to_som(value, info.rate, step), price_cur=value, currency=code, rate=info.rate)


def apply(row: Price, converted: Optional[Converted], *, price=None, currency=None) -> None:
    """ORM narx qatoriga yozish (admin panel, xodim API). `converted` bo'lsa — valyutadagi narx; aks holda so'mdagi
    `price` (va berilgan bo'lsa `currency` — avvalgidek), valyuta ustunlari tozalanadi."""
    values = converted.columns() if converted is not None else {
        "price": price, **SOM_COLUMNS, **({"currency": currency} if currency is not None else {})}
    if converted is None and currency is None and row.price_currency is not None:
        values["currency"] = BASE                     # valyutadagi narx so'mdagiga almashdi
    for key, value in values.items():
        setattr(row, key, value)


def _unnest(rows: list[tuple], *cols):
    from apps.sync.services import _unnest as unnest
    return unnest(rows, *cols)


async def reprice(session: AsyncSession, *, company_id: Optional[int] = None, currencies: Optional[Iterable[str]] = None,
                  at: Optional[datetime] = None) -> int:
    """Valyutadagi narxlarni amaldagi kurs (va yaxlitlash) bilan qayta hisoblaydi. So'mdagi narxi o'zgargan qatorning
    tovari «touch» qilinadi (kassa deltasi, MXManager, barcode keshi, jonli hodisa); faqat kurs belgisi o'zgargan
    qatorga tovar tegilmaydi. Amaldagi kursi qolmagan qator — o'zgarmaydi (oxirgi so'mdagi narx).

    Yangilash qatorning hozirgi asl narxiga bog'langan: shu orada narx qayta yozilgan bo'lsa (1C) yangisiga tegmaydi.
    Qaytadi: so'mdagi narxi o'zgargan qatorlar soni."""
    query = select(Price.id, Price.product_id, Price.branch_id, Price.company_id, Price.price, Price.price_cur,
                   Price.price_currency, Price.currency_rate).where(
        Price.price_currency.isnot(None), Price.price_cur.isnot(None), Price.company_id.isnot(None),
        Price.deleted_at.is_(None))
    if company_id is not None:
        query = query.where(Price.company_id == company_id)
    wanted = sorted({money.normalize(c) for c in currencies or ()})
    if wanted:
        query = query.where(Price.price_currency.in_(wanted))
    rows = (await session.execute(query.order_by(Price.id))).all()
    if not rows:
        return 0
    book = RateBook(session, at=at)
    moved: list[tuple] = []       # so'mdagi narx o'zgardi
    marked: list[tuple] = []      # faqat kurs belgisi
    pids: set[int] = set()
    for r in rows:
        info = (await book.rates(r.company_id, r.branch_id)).get(r.price_currency)
        if info is None:
            continue
        new = to_som(r.price_cur, info.rate, await book.step(r.company_id))
        guard = (r.id, Decimal(r.price_cur), r.price_currency)
        if new != Decimal(r.price):
            moved.append(guard + (new, info.rate))
            pids.add(r.product_id)
        elif r.currency_rate is None or Decimal(r.currency_rate) != info.rate:
            marked.append(guard + (new, info.rate))
    now = datetime.now()
    for batch, touch in ((moved, True), (marked, False)):
        if not batch:
            continue
        v = _unnest(batch, column("id", Integer), column("price_cur", Numeric), column("price_currency", String),
                    column("price", Numeric), column("rate", Numeric))
        # Faqat kurs belgisi: `updated_at` o'zgarmasin (ustunning `onupdate` i Core UPDATE da ham ishlaydi) — narx
        # versiyasi (oshxona v2) va delta shu qatorni o'zgargan deb olmasin
        values = {"price": cast(v.c.price, Numeric), "currency_rate": cast(v.c.rate, Numeric),
                  "updated_at": now if touch else Price.updated_at}
        await session.execute(
            update(Price).where(Price.id == v.c.id, Price.price_cur == cast(v.c.price_cur, Numeric),
                                Price.price_currency == cast(v.c.price_currency, String))
            .values(**values).execution_options(synchronize_session=False))
    if pids:
        from apps.sync.services import _in, _invalidate_barcode_cache
        await session.execute(update(Product).where(_in(Product.id, pids)).values(updated_at=now)
                              .execution_options(synchronize_session=False))
        await _invalidate_barcode_cache(session, pids)
    return len(moved)


async def set_round_step(session: AsyncSession, company: Company, step) -> bool:
    """Kompaniyaning yaxlitlash qadamini o'rnatadi va narxlarni qayta hisoblaydi. Ruxsat etilmagan qiymat —
    `money.CurrencyError`. Qaytadi: qiymat o'zgardimi."""
    try:
        value = int(str(step).strip())
    except (TypeError, ValueError):
        value = -1
    if value not in ROUND_STEPS:
        raise money.CurrencyError("yaxlitlash qadami noto'g'ri — " + ", ".join(str(s) for s in ROUND_STEPS) + " so'mdan birini tanlang")
    if int(company.price_round or DEFAULT_STEP) == value:
        return False
    company.price_round = value
    await session.flush()
    await reprice(session, company_id=company.id)
    return True


async def summary(session: AsyncSession, company_id: Optional[int]) -> list[dict]:
    """Admin «Valyuta kurslari» → «Valyutadagi narxlar»: har valyuta bo'yicha narx qatorlari, tovarlar soni, amaldagi
    kompaniya kursi va kursi qolmagan (oxirgi qiymatida turgan) qatorlar."""
    query = select(Price.branch_id, Price.company_id, Price.product_id, Price.price_currency, Price.currency_rate).where(
        Price.price_currency.isnot(None), Price.price_cur.isnot(None), Price.deleted_at.is_(None))
    if company_id is not None:
        query = query.where(Price.company_id == company_id)
    rows = (await session.execute(query)).all()
    book = RateBook(session)
    out: dict[str, dict] = {}
    for r in rows:
        slot = out.setdefault(r.price_currency, {"currency": r.price_currency, "rows": 0, "products": set(), "stale": 0,
                                                 "branch_rows": 0, "rate": None})
        slot["rows"] += 1
        slot["products"].add(r.product_id)
        if r.branch_id:
            slot["branch_rows"] += 1
        if (await book.rates(r.company_id, r.branch_id)).get(r.price_currency) is None:
            slot["stale"] += 1
    for code, slot in out.items():
        slot["products"] = len(slot["products"])
        info = (await book.rates(company_id, None)).get(code) if company_id is not None else None
        slot["rate"] = info.rate if info is not None else None
        slot["symbol"] = money.symbol_of(code)
        slot["name"] = money.name_of(code)
    return [out[code] for code in sorted(out)]


async def known_codes(session: AsyncSession, company_id: Optional[int]) -> list[str]:
    """Kursi yuklangan valyutalar (kompaniya va filiallari; kelajak sanalisi ham) — admin narx formasidagi tanlov."""
    query = select(CurrencyRate.currency).where(CurrencyRate.deleted_at.is_(None), CurrencyRate.currency != BASE)
    if company_id is not None:
        query = query.where(or_(CurrencyRate.company_id == company_id, CurrencyRate.company_id.is_(None)))
    return sorted(set((await session.execute(query.distinct())).scalars().all()))


def response_fields(row: Price) -> dict:
    """API javobidagi qo'shimcha maydonlar (so'mdagi narxda — hammasi null)."""
    if row.price_currency is None or row.price_cur is None:
        return {"price_cur": None, "price_currency": None, "currency_rate": None}
    return {"price_cur": row.price_cur, "price_currency": row.price_currency, "currency_rate": row.currency_rate}
