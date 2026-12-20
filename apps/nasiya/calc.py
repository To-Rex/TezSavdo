"""Nasiya hisobi — sof funksiyalar (1C `Перерасчет()` algoritmi).

1C:
    Цена = ЦенаСтандарт * (1 + Процент/100)
    Сумма = Цена * Колво
    Консигнация = СуммаСоСкидками - ВсегоОплата
    СуммаЗаМесяц = Консигнация / КоличествоМесяца
    про.Дата = ДобавитьМесяц(КогдаОплатить, k - 1)
    ДатаОкончания = ДобавитьМесяц(КогдаОплатить, КоличествоМесяца - 1)

Pul har doim tiyin aniqligida (ROUND_HALF_UP); grafik qatorlari yig'indisi
Konсигнацияga AYNAN teng — oxirgi qator yaxlitlash qoldig'ini oladi.
"""
from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Iterable

MONEY = Decimal("0.01")
HUNDRED = Decimal("100")
MAX_PERCENT = Decimal("1000")
MAX_MONTHS = 360


def q2(value: Any) -> Decimal:
    """Ikki xonali tiyin aniqligi (bank yaxlitlashi)."""
    return Decimal(str(value or 0)).quantize(MONEY, rounding=ROUND_HALF_UP)


def to_decimal(value: Any, *, field: str = "qiymat") -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError(f"{field} noto'g'ri")
    if not number.is_finite():
        raise ValueError(f"{field} noto'g'ri")
    return number


def normalize_percent(value: Any) -> Decimal:
    number = to_decimal(value, field="foiz")
    if number < 0 or number > MAX_PERCENT:
        raise ValueError(f"foiz 0 dan {MAX_PERCENT} gacha bo'lsin")
    return number.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def normalize_months(value: Any) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValueError("oylar soni noto'g'ri")
    if number != value and str(value).strip() != str(number):
        # int ga aylantirib bo'lmagan kasr (masalan 1.5) — rad
        try:
            if Decimal(str(value)) != Decimal(number):
                raise ValueError("oylar soni butun bo'lsin")
        except (InvalidOperation, TypeError):
            raise ValueError("oylar soni noto'g'ri")
    if number < 1 or number > MAX_MONTHS:
        raise ValueError(f"oylar soni 1 dan {MAX_MONTHS} gacha bo'lsin")
    return number


def effective_percent(override: Any, tariff_percent: Any) -> Decimal:
    """1C qoidasi: qo'lda kiritilgan protsent 0 bo'lsa (yoki berilmasa) — tarif foizi."""
    explicit = normalize_percent(override) if override not in (None, "") else Decimal("0")
    if explicit == 0:
        return normalize_percent(tariff_percent) if tariff_percent not in (None, "") else Decimal("0")
    return explicit


def add_months(day: date, months: int) -> date:
    """1C `ДобавитьМесяц`: oy sanasini saqlab, oy qo'shadi; oy oxirida qisqaradi (31.01 + 1 oy = 28/29.02)."""
    total = (day.year * 12 + (day.month - 1)) + int(months)
    year = total // 12
    month = total % 12 + 1
    last = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last))


def price_with_percent(base_price: Any, percent: Any) -> Decimal:
    """Bir dona narxi foiz ustamasi bilan: `ЦенаСтандарт * (1 + Процент/100)`."""
    base = q2(base_price)
    pct = normalize_percent(percent)
    return q2(base * (Decimal("1") + pct / HUNDRED))


def recalc_items(lines: Iterable[dict], percent: Any) -> dict:
    """Tovar qatorlariga foiz ustamasini qo'llaydi.

    Har qator: `product_id`, `quantity`, `base_price` (ЦенаСтандарт), ixtiyoriy boshqa kalitlar.
    Qaytaradi: `lines` (price/amount qo'shilgan), `total`, `quantity`, `percent`.
    """
    pct = normalize_percent(percent)
    out: list[dict] = []
    total = Decimal("0")
    qty_total = Decimal("0")
    for raw in lines:
        quantity = to_decimal(raw.get("quantity"), field="miqdor")
        if quantity <= 0:
            raise ValueError("miqdor 0 dan katta bo'lsin")
        base_price = q2(raw.get("base_price"))
        if base_price <= 0:
            raise ValueError("tovar narxi 0 dan katta bo'lsin")
        price = price_with_percent(base_price, pct)
        amount = q2(price * quantity)
        row = dict(raw)
        row.update({"quantity": quantity, "base_price": base_price, "price": price, "amount": amount})
        out.append(row)
        total += amount
        qty_total += quantity
    if not out:
        raise ValueError("kamida bitta tovar qatori kerak")
    total = q2(total)
    return {"lines": out, "total": total, "quantity": qty_total, "percent": pct}


def build_schedule(financed: Any, months: Any, first_payment_date: date) -> dict:
    """Teng oylik to'lov grafigi; oxirgi qator yaxlitlash qoldig'ini oladi.

    Qaytaradi: `monthly_amount`, `rows` (`seq`, `due_date`, `amount`), `end_date`.
    `financed` 0 dan katta bo'lishi shart.
    """
    amount_total = q2(financed)
    count = normalize_months(months)
    if amount_total <= 0:
        raise ValueError("nasiya summasi 0 dan katta bo'lsin")
    if not isinstance(first_payment_date, date):
        raise ValueError("birinchi to'lov sanasi kerak")
    monthly = amount_total / Decimal(count)
    # Oylik to'lovni tiyinda yaxlitlaymiz; oxirgi qator qoldiqni oladi
    base = monthly.quantize(MONEY, rounding=ROUND_HALF_UP)
    if base * count > amount_total:
        # yaxlitlash oshirib yuborsa — pastga yaxlitlash (oylik jamidan oshmasin)
        base = monthly.quantize(MONEY, rounding="ROUND_DOWN")
    rows = []
    allocated = Decimal("0")
    for seq in range(1, count + 1):
        row_amount = base if seq < count else q2(amount_total - allocated)
        allocated += row_amount
        rows.append({"seq": seq, "due_date": add_months(first_payment_date, seq - 1),
                     "amount": row_amount})
    return {"monthly_amount": base, "rows": rows, "end_date": rows[-1]["due_date"]}
