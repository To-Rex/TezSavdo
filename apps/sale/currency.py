"""Sotuv va qaytarishda valyuta (docs/MULTI_CURRENCY.md) — kassa yuborgan maydonlarni tartibga keltirish.

Kontrakt (hammasi IXTIYORIY — yubormagan kassa / 1C uchun hech narsa o'zgarmaydi):

    sotuv:    currency, currency_rate, total_amount_cur, change[]
    qator:    price_cur, amount_cur
    to'lov:   currency, currency_rate, amount_cur
    qaytim:   change[] = [{amount, currency, currency_rate, amount_cur, cashbox_id, payment_type}]

Mavjud maydonlar (`price`, `amount`, `total_amount`, to'lov `amount`, …) HAR DOIM so'mda — valyutadagi sotuvda kassa
ularni o'z kursi bilan so'mga o'girib yuboradi; hisobotlar, keshbek, fiskal chek va 1C ning eski maydonlari shularga
qaraydi. Yonidagi `*_cur` — o'sha summaning valyutadagi asl qiymati.

Kurs kassaniki: server uni qayta hisoblamaydi va joriy kurs bilan solishtirmaydi — offline sotuv (oxirgi yuklangan kurs
bilan) rad etilmasin. Filialda valyutada savdo keyin o'chirilgan bo'lsa ham kelgan sotuv qabul qilinadi (pul olingan).

Mijoz qarzi sotuv valyutasida yuradi: valyutadagi sotuvda jurnal (`customer_transactions`) va balans
(`customer_balances`) shu valyutada, qarz — FAQAT aniq ko'rsatilgan DEBT qatori (kurs yaxlitlashidan «o'zidan-o'zi»
qarz paydo bo'lmaydi).
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Optional

from fastapi import HTTPException

from apps.currency import money
from apps.sale.models import PaymentType

BASE = money.BASE
ZERO = Decimal("0")
PRICE_STEP = Decimal("0.000001")


def _bad(message: str, code: str = "CURRENCY_INVALID") -> HTTPException:
    return HTTPException(status_code=400, detail={"code": code, "message": message})


def _code(value, what: str) -> str:
    try:
        return money.normalize(value)
    except money.CurrencyError as e:
        raise _bad(f"{what}: {e}")


def _rate(value, what: str) -> Decimal:
    try:
        return money.parse_rate(value)
    except money.CurrencyError as e:
        raise _bad(f"{what}: {e}", "CURRENCY_RATE_REQUIRED")


@dataclass(frozen=True)
class Row:
    """Bitta to'lov (yoki qaytim) qatori — saqlanadigan ko'rinishda."""
    payment_type: PaymentType
    amount: Decimal                    # so'mda (qaytimda manfiy)
    cashbox_id: Optional[int]
    currency: str = BASE
    rate: Decimal = money.ONE
    amount_cur: Optional[Decimal] = None   # o'z valyutasida (so'm qatorida bo'sh; qaytimda manfiy)
    is_change: bool = False

    @property
    def foreign(self) -> bool:
        return self.currency != BASE

    def fields(self) -> dict:
        """`Payment` / `ReturnPayment` ustunlari."""
        return {"currency": self.currency, "currency_rate": self.rate, "amount_cur": self.amount_cur}

    def for_1c(self) -> dict:
        return {"currency": self.currency, "currency_rate": money.trim(self.rate),
                "amount_cur": str(self.amount_cur if self.amount_cur is not None else self.amount)}


def _row(payment_type: PaymentType, amount, cashbox_id, currency, rate, amount_cur, *, default_currency: str,
         default_rate: Decimal, what: str, negative: bool = False) -> Row:
    """`currency` berilmagan qator — `default_currency` da (to'lov: so'm; DEBT: sotuv valyutasi)."""
    code = _code(currency, what) if currency not in (None, "") else default_currency
    amount = Decimal(amount)
    if code == BASE:
        value = -abs(amount) if negative else amount
        return Row(payment_type, value, cashbox_id, is_change=negative)
    if rate in (None, ""):
        if code != default_currency or default_rate is None:
            raise _bad(f"{what}: {code} uchun kurs (currency_rate) berilmagan", "CURRENCY_RATE_REQUIRED")
        row_rate = default_rate
    else:
        row_rate = _rate(rate, what)
    own = money.q2(amount_cur) if amount_cur not in (None, "") else money.from_base(amount, row_rate)
    if negative:
        amount, own = -abs(amount), -abs(own)
    return Row(payment_type, amount, cashbox_id, code, row_rate, own, is_change=negative)


@dataclass(frozen=True)
class SaleMoney:
    """Sotuvning valyuta ko'rinishi (`resolve_sale`)."""
    currency: str
    rate: Decimal
    total_cur: Optional[Decimal]       # jami sotuv valyutasida (so'mdagi sotuvda bo'sh)
    rows: tuple[Row, ...]              # to'lovlar (kelgan tartibda) + boshqa valyutadagi qaytim qatorlari

    @property
    def foreign(self) -> bool:
        return self.currency != BASE

    @property
    def involved(self) -> bool:
        """Sotuvda valyuta ishlatilganmi (valyutadagi sotuv, valyutadagi to'lov yoki boshqa valyutadagi qaytim) —
        shundagina 1C payload'iga valyuta maydonlari qo'shiladi; aks holda payload aynan avvalgidek."""
        return self.foreign or any(r.foreign or r.is_change for r in self.rows)

    @property
    def change_rows(self) -> tuple[Row, ...]:
        return tuple(r for r in self.rows if r.is_change)

    def in_sale_currency(self, row: Row) -> Decimal:
        """Qator summasi sotuv valyutasida (qatorning o'z valyutasi boshqa bo'lsa — so'm orqali)."""
        if row.currency == self.currency:
            return Decimal(row.amount_cur if row.amount_cur is not None else row.amount)
        return money.from_base(row.amount, self.rate) if self.foreign else Decimal(row.amount)

    @property
    def debt_ledger(self) -> Decimal:
        """Qarzga qolgan qism — sotuv valyutasida (aniq DEBT qatorlari)."""
        return sum((self.in_sale_currency(r) for r in self.rows if r.payment_type == PaymentType.DEBT), ZERO)

    def paid_base(self) -> Decimal:
        """So'mdagi sotuv uchun: DEBT bo'lmagan to'lovlar yig'indisi (qaytim ayirilgan) — avvalgi formulaning o'zi."""
        return sum((r.amount for r in self.rows if r.payment_type != PaymentType.DEBT), ZERO)

    def ledger(self, total_amount: Decimal) -> tuple[Decimal, Decimal]:
        """Mijoz jurnali uchun (jami, to'langan) — SOTUV VALYUTASIDA.

        So'mdagi sotuv — avvalgidek: to'langan = DEBT bo'lmagan to'lovlar (jamidan oshmaydi), qolgani qarz.
        Valyutadagi sotuv: qarz faqat aniq DEBT qatori; to'langan = jami − qarz."""
        if not self.foreign:
            total = Decimal(total_amount)
            return total, min(self.paid_base(), total)
        total = Decimal(self.total_cur or ZERO)
        return total, max(total - min(self.debt_ledger, total), ZERO)

    def leaves_debt(self, total_amount: Decimal, has_customer: bool) -> bool:
        if not has_customer:
            return False
        total, paid = self.ledger(total_amount)
        return paid < total

    def slack(self) -> Decimal:
        """So'mdagi yig'indilarni solishtirishda ruxsat etilgan farq: har valyutadagi qator o'z valyutasining yarim
        tiyiniga (sentiga) aniq — so'mda bu `0.005 × kurs`. So'm qatorlarida farq yo'q (0.01)."""
        return sum((money.q2(Decimal("0.005") * r.rate) for r in self.rows if r.foreign), Decimal("0.01"))


def resolve_sale(data: Any) -> SaleMoney:
    """`SaleCreate` / `SaleUpdate` → sotuv valyutasi, kursi va saqlanadigan to'lov qatorlari. Valyuta maydonlari
    yuborilmagan sotuvda natija: UZS, 1, qatorlar aynan kelgandek (avvalgi xatti-harakat). Xato — 400."""
    currency = _code(getattr(data, "currency", None), "sotuv valyutasi")
    if currency == BASE:
        rate, total_cur = money.ONE, None
    else:
        raw = getattr(data, "currency_rate", None)
        if raw in (None, ""):
            raise _bad(f"valyutadagi sotuvda kurs (currency_rate) majburiy: {currency}", "CURRENCY_RATE_REQUIRED")
        rate = _rate(raw, "sotuv kursi")
        given = getattr(data, "total_amount_cur", None)
        total_cur = money.q2(given) if given not in (None, "") else money.from_base(data.total_amount, rate)
    rows = []
    for p in getattr(data, "payments", None) or []:
        is_debt = p.payment_type == PaymentType.DEBT
        rows.append(_row(p.payment_type, p.amount, getattr(p, "cashbox_id", None), getattr(p, "currency", None),
                         getattr(p, "currency_rate", None), getattr(p, "amount_cur", None),
                         default_currency=currency if is_debt else BASE, default_rate=rate if is_debt else None,
                         what="qarz qatori" if is_debt else "to'lov qatori"))
    for c in getattr(data, "change", None) or []:
        rows.append(_row(getattr(c, "payment_type", None) or PaymentType.CASH, c.amount, getattr(c, "cashbox_id", None),
                         getattr(c, "currency", None), getattr(c, "currency_rate", None), getattr(c, "amount_cur", None),
                         default_currency=BASE, default_rate=None, what="qaytim qatori", negative=True))
    return SaleMoney(currency, rate, total_cur, tuple(rows))


def item_cur(item: Any, sale: SaleMoney) -> tuple[Optional[Decimal], Optional[Decimal]]:
    """Qatorning (narx, summa) si sotuv valyutasida; so'mdagi sotuvda (None, None)."""
    if not sale.foreign:
        return None, None
    price = getattr(item, "price_cur", None)
    amount = getattr(item, "amount_cur", None)
    price_cur = (Decimal(price) if price not in (None, "")
                 else Decimal(item.price) / sale.rate).quantize(PRICE_STEP, rounding=ROUND_HALF_UP)
    amount_cur = money.q2(amount) if amount not in (None, "") else money.from_base(item.amount, sale.rate)
    return price_cur, amount_cur


def sale_1c_extra(sale: SaleMoney) -> dict:
    """1C payload'iga qo'shimcha (faqat valyuta ishlatilgan sotuvda): sotuv darajasidagi maydonlar."""
    if not sale.involved:
        return {}
    extra: dict = {"currency": sale.currency, "currency_rate": money.trim(sale.rate)}
    if sale.foreign:
        extra["total_amount_cur"] = str(sale.total_cur)
    return extra


def item_1c_extra(item: Any, sale: SaleMoney) -> dict:
    if not sale.foreign:
        return {}
    price_cur, amount_cur = item_cur(item, sale)
    return {"price_cur": money.trim(price_cur), "amount_cur": str(amount_cur)}


# --------------------------------------------------------------------------- qaytarish

@dataclass(frozen=True)
class ReturnMoney:
    """Qaytarishning valyuta ko'rinishi: valyuta va kurs — SOTUVNIKI."""
    currency: str
    rate: Decimal
    total_cur: Optional[Decimal]
    rows: tuple[Row, ...]
    debt_cur: Optional[Decimal]        # kassa aniq ko'rsatgan `debt_amount_cur` (bo'lmasa None)

    @property
    def foreign(self) -> bool:
        return self.currency != BASE

    @property
    def involved(self) -> bool:
        return self.foreign or any(r.foreign for r in self.rows)

    def in_ledger(self, row: Row) -> Decimal:
        if row.currency == self.currency:
            return Decimal(row.amount_cur if row.amount_cur is not None else row.amount)
        return money.from_base(row.amount, self.rate) if self.foreign else Decimal(row.amount)

    def to_base(self, amount_ledger: Decimal) -> Decimal:
        """Jurnal valyutasidagi summa → so'm (sotuv kursi bilan); so'mdagi sotuvda o'zi."""
        return money.to_base(amount_ledger, self.rate) if self.foreign else Decimal(amount_ledger)

    def slack(self) -> Decimal:
        return sum((money.q2(Decimal("0.005") * r.rate) for r in self.rows if r.foreign),
                   money.q2(Decimal("0.005") * self.rate) if self.foreign else Decimal("0"))


def resolve_return(data: Any, sale: Any) -> ReturnMoney:
    """`ReturnCreate` + sotuv → qaytarish valyutasi (sotuvniki) va pul qatorlari. Kassa boshqa valyutani yuborsa — 400."""
    currency = money.normalize(getattr(sale, "currency", None)) if getattr(sale, "currency", None) else BASE
    rate = Decimal(getattr(sale, "currency_rate", None) or money.ONE) if currency != BASE else money.ONE
    sent = getattr(data, "currency", None)
    if sent not in (None, "") and _code(sent, "qaytarish valyutasi") != currency:
        raise _bad(f"qaytarish valyutasi sotuvniki bilan bir xil bo'lishi kerak: {currency}")
    total_cur = None
    if currency != BASE:
        given = getattr(data, "total_amount_cur", None)
        total_cur = money.q2(given) if given not in (None, "") else money.from_base(data.total_amount, rate)
    rows = []
    for p in getattr(data, "payments", None) or []:
        is_debt = p.payment_type == PaymentType.DEBT
        rows.append(_row(p.payment_type, p.amount, getattr(p, "cashbox_id", None), getattr(p, "currency", None),
                         getattr(p, "currency_rate", None), getattr(p, "amount_cur", None),
                         default_currency=currency if is_debt else BASE, default_rate=rate if is_debt else None,
                         what="qaytarish qarz qatori" if is_debt else "qaytarish to'lov qatori"))
    debt_cur = getattr(data, "debt_amount_cur", None)
    return ReturnMoney(currency, rate, total_cur, tuple(rows),
                       money.q2(debt_cur) if (currency != BASE and debt_cur not in (None, "")) else None)


def return_item_cur(item: Any, ret: ReturnMoney) -> tuple[Optional[Decimal], Optional[Decimal]]:
    if not ret.foreign:
        return None, None
    price = getattr(item, "price_cur", None)
    amount = getattr(item, "amount_cur", None)
    price_cur = (Decimal(price) if price not in (None, "")
                 else Decimal(item.price) / ret.rate).quantize(PRICE_STEP, rounding=ROUND_HALF_UP)
    amount_cur = money.q2(amount) if amount not in (None, "") else money.from_base(item.amount, ret.rate)
    return price_cur, amount_cur
