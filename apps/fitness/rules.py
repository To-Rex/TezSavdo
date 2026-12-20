"""Fitnes biznes-qoidalari — SOF funksiyalar (baza yo'q, sof mantiq, test oson).

Bu fayl `docs/FitnesSpecification/FUNKSIONALLIK.md` §4–§12 ni kodga aylantiradi. Har funksiya
qiymat oladi, qiymat qaytaradi — hech qanday DB/HTTP chaqiruvi yo'q, shu sabab birlik testlari
bilan 1:1 tekshiriladi.

**Muhim tamoyillar** (egasining qarori):
  * A'zo = mavjud `customers` — bu yerda faqat uning `is_active` va qarz balansiga qaraladi.
  * To'lov = mavjud `sale` — bu yerda faqat abonementdagi `paid_amount`/`total_price` ustida hukm.
  * Holat **hech qachon saqlanmaydi**, har doim hisoblanadi (tez filtr uchun ustun — kesh).
  * Pul — `Decimal`, so'mda, butun son; kasr ishlatilmaydi.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from apps.fitness.settings import FitnessRules

ZERO = Decimal("0")


# ---------------------------------------------------------------------------
# Holat hisoblash (§5 "Holatlar")
# ---------------------------------------------------------------------------

def subscription_status(
    *,
    cancelled: bool,
    frozen: bool,
    start_date: Optional[date],
    end_date: Optional[date],
    visits_left: Optional[int],
    today: date,
) -> str:
    """Abonementning hisoblangan holati — ustuvorlik tartibi bilan (FUNKSIONALLIK §5):

    cancelled → frozen → pending(boshlanmagan) → exhausted(tashrif=0) → expired(muddat o'tgan) → active

    «Chegirma tasdiqlanmagan» holati yo'q — tasdiqlash olib tashlangan (egasining qarori 2026-12-04).
    """
    if cancelled:
        return "cancelled"
    if frozen:
        return "frozen"
    if start_date is None:
        return "pending"
    if visits_left is not None and visits_left <= 0:
        return "exhausted"
    if end_date is not None and (end_date - today).days < 0:
        return "expired"
    return "active"


def member_list_status(
    *,
    sub_status: str,
    days_left: Optional[int],
    visits_left: Optional[int],
    debt: Decimal,
    rules: FitnessRules,
    has_subscription: bool,
) -> str:
    """A'zo ro'yxatidagi qo'shimcha holatlar (§5): expiring / debtor / no_sub."""
    if not has_subscription:
        return "no_sub"
    if sub_status in ("active", "expiring"):
        expiring = (
            (days_left is not None and days_left <= rules.expiring_days)
            or (visits_left is not None and visits_left <= rules.expiring_visits)
        )
        if expiring:
            sub_status = "expiring"
        if debt > ZERO:
            return "debtor"
    return sub_status


# ---------------------------------------------------------------------------
# Check-in baholash (§4) — 16 pog'ona
# ---------------------------------------------------------------------------

@dataclass
class CheckInFacts:
    """Check-in baholashga kerak bo'lgan hamma ma'lumot (bazadan yig'iladi)."""
    has_subscription: bool = False
    member_active: bool = True
    sub_cancelled: bool = False
    sub_frozen: bool = False
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    visits_left: Optional[int] = None
    status: str = "active"
    allowed_from: Optional[time] = None
    allowed_to: Optional[time] = None
    debt: Decimal = ZERO
    debt_due_date: Optional[date] = None
    # oxirgi tashrif (takroriy kirish uchun)
    last_visit_at: Optional[datetime] = None
    # "birinchi tashrifdan" — start_date hali yo'q, lekin sotilgan sanadan o'tgan kun
    pending_since: Optional[date] = None
    # qarz foizining bazasi — abonement total_price
    total_price: Decimal = ZERO


@dataclass
class CheckInEvaluation:
    result: str                     # green | yellow | red
    reason_code: Optional[str] = None
    is_repeat: bool = False
    blocks_entry: bool = False
    visit_deducted: bool = False
    activates: bool = False         # birinchi tashrif — abonement shu yerda faollashadi
    visits_left_after: Optional[int] = None


def evaluate_checkin(
    facts: CheckInFacts,
    *,
    now: datetime,
    today: date,
    rules: FitnessRules,
) -> CheckInEvaluation:
    """16 pog'onali baholash — tartib FUNKSIONALLIK §4 jadvali bilan bir xil.

    Qaytadi: natija (`green`/`yellow`/`red`), sabab kodi, takroriy kirishmi, tashrif ayiriladimi,
    abonement faollashadimi. **Baza yozilmaydi** — chaqiruvchi tashrif yaratadi.
    """
    # 1. Abonement yo'q
    if not facts.has_subscription:
        return CheckInEvaluation("red", "no_active_subscription", blocks_entry=True)

    # 2. A'zo bloklangan
    if not facts.member_active:
        return CheckInEvaluation("red", "member_inactive", blocks_entry=True)

    # 3. Abonement bekor qilingan
    if facts.sub_cancelled:
        return CheckInEvaluation("red", "cancelled", blocks_entry=True)

    # 4. Takroriy kirish — `repeatVisitHours` ichida (active/exhausted/expired bo'lsa ham)
    if facts.last_visit_at is not None and facts.status in ("active", "exhausted", "expired"):
        if now - facts.last_visit_at < timedelta(hours=rules.repeat_visit_hours):
            return CheckInEvaluation(
                "green", None, is_repeat=True, blocks_entry=False,
                visit_deducted=False, visits_left_after=facts.visits_left,
            )

    # 5. (Chegirma tasdig'i — olib tashlangan 2026-12-04: chegirmali abonement darhol amalda)

    # 6. Muzlatilgan
    if facts.sub_frozen:
        return CheckInEvaluation("red", "frozen", blocks_entry=True)

    # 7. Boshlanish sanasi kelajakda
    if facts.start_date is not None and facts.start_date > today:
        return CheckInEvaluation("red", "not_started", blocks_entry=True)

    # 8–10. "Birinchi tashrifdan" — hali boshlanmagan abonement
    if facts.start_date is None:
        if facts.pending_since is not None and (today - facts.pending_since).days > rules.first_visit_wait_days:
            return CheckInEvaluation("red", "first_visit_expired", blocks_entry=True)
        if facts.debt > ZERO and _debt_percent(facts.debt, facts) > rules.debt_allow_percent:
            return CheckInEvaluation("red", "debt", blocks_entry=True)
        # birinchi tashrif — abonement shu yerda faollashadi
        if facts.debt > ZERO:
            return CheckInEvaluation("yellow", None, activates=True,
                                     visit_deducted=True, visits_left_after=_left_after(facts))
        return CheckInEvaluation("green", None, activates=True,
                                 visit_deducted=True, visits_left_after=_left_after(facts))

    # 11. Tashriflar tugagan
    if facts.status == "exhausted" or (facts.visits_left is not None and facts.visits_left <= 0):
        return CheckInEvaluation("red", "visits", blocks_entry=True)

    # 12. Muddati o'tgan
    if facts.status == "expired":
        return CheckInEvaluation("red", "expired", blocks_entry=True)

    # 13. Tarif ruxsat vaqtidan tashqarida
    if not _time_window_ok(facts.allowed_from, facts.allowed_to, now.time()):
        return CheckInEvaluation("red", "time", blocks_entry=True)

    # 14. Qarz muddati o'tgan YOKI qarz limitdan oshgan
    if facts.debt > ZERO:
        overdue = facts.debt_due_date is not None and facts.debt_due_date < today
        if overdue or _debt_percent(facts.debt, facts) > rules.debt_allow_percent:
            return CheckInEvaluation("red", "debt", blocks_entry=True)
        # 15. Qarz bor (chegara ichida) → sariq
        return CheckInEvaluation("yellow", None, visit_deducted=True, visits_left_after=_left_after(facts))

    # 16. Aks holda — yashil
    return CheckInEvaluation("green", None, visit_deducted=True, visits_left_after=_left_after(facts))


def _left_after(facts: CheckInFacts) -> Optional[int]:
    if facts.visits_left is None:
        return None
    return max(0, facts.visits_left - 1)


def _debt_percent(debt: Decimal, facts: CheckInFacts) -> Decimal:
    """Qarz — abonement narxiga nisbatan foizda (§4 pog'ona 9, 14, 15)."""
    if debt <= ZERO:
        return ZERO
    base = facts.total_price or ZERO
    if base <= ZERO:
        return Decimal("100")
    return (debt * Decimal("100") / base).quantize(Decimal("0.01"))


def _time_window_ok(allowed_from: Optional[time], allowed_to: Optional[time], now: time) -> bool:
    if allowed_from is None and allowed_to is None:
        return True
    if allowed_from is not None and allowed_to is not None and allowed_from <= allowed_to:
        return allowed_from <= now <= allowed_to
    if allowed_from is not None and allowed_to is not None:
        # kechqurun o'tgan oyna: 22:00 → 06:00
        return now >= allowed_from or now <= allowed_to
    if allowed_from is not None:
        return now >= allowed_from
    return now <= allowed_to  # type: ignore[operator]


# ---------------------------------------------------------------------------
# Abonement sotish (§5) — hisoblar
# ---------------------------------------------------------------------------

@dataclass
class SaleQuote:
    price: Decimal
    discount_percent: Decimal
    discount_amount: Decimal
    discount_value: Decimal
    total_price: Decimal
    paid_amount: Decimal
    debt: Decimal
    start_date: Optional[date]
    end_date: Optional[date]
    visits_left: Optional[int]


def quote_subscription(
    *,
    price: Decimal,
    duration_days: Optional[int],
    visits_limit: Optional[int],
    discount_percent: Decimal = ZERO,
    discount_amount: Decimal = ZERO,
    paid_now: Decimal = ZERO,
    start_mode: str = "today",
    today: date,
    role: str = "reception",
    rules: FitnessRules,
) -> SaleQuote:
    """Abonement sotish hisobi (§5 "Sotish") — hech narsa yozmaydi.

    `discountValue = min(narx, round(narx × % / 100) + summa)`;
    `totalPrice = narx − discountValue`; `paidAmount` — `0..totalPrice`;
    `startDate = today` yoki `null` (birinchi tashrifdan).

    Chegirma TASDIQSIZ (egasining qarori 2026-12-04): chegirma qanchaligidan va kim berganidan qat'i nazar
    abonement darhol sotiladi. `role` — eski chaqiruvchilar uchun qabul qilinadi, hisobga ta'sir qilmaydi.

    Chegirma HECH QACHON narxni oshirmaydi: foiz `0..100`, summa `>= 0` ga qisiladi (2026-12-04: `-500000`
    yozilsa 1 000 000 lik abonement 1 500 000 bo'lardi). Sotuv yo'li noto'g'ri qiymatni o'zi rad etadi
    (`fitness_pages.subscribe_member` → `DISCOUNT_INVALID`) — bu qisish ikkinchi himoya.
    """
    price = max(ZERO, Decimal(price))
    discount_percent = min(Decimal("100"), max(ZERO, Decimal(discount_percent)))
    discount_amount = max(ZERO, Decimal(discount_amount))
    percent_value = (price * discount_percent / Decimal("100")).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    )
    discount_value = min(price, percent_value + discount_amount)
    total_price = max(ZERO, price - discount_value)
    paid = max(ZERO, min(Decimal(paid_now), total_price))

    start_date = today if start_mode == "today" else None
    end_date = (start_date + timedelta(days=int(duration_days))) if (start_date and duration_days) else None

    return SaleQuote(
        price=price,
        discount_percent=Decimal(discount_percent),
        discount_amount=Decimal(discount_amount),
        discount_value=discount_value,
        total_price=total_price,
        paid_amount=paid,
        debt=total_price - paid,
        start_date=start_date,
        end_date=end_date,
        visits_left=visits_limit,
    )


# ---------------------------------------------------------------------------
# Muzlatish (§5 "Muzlatish")
# ---------------------------------------------------------------------------

@dataclass
class FreezeQuote:
    applied_days: int
    new_end_date: Optional[date]
    error: Optional[str] = None


def quote_freeze(
    *,
    sub_start: Optional[date],
    sub_end: Optional[date],
    freeze_start: date,
    days: int,
    frozen_so_far: int,
    rules: FitnessRules,
) -> FreezeQuote:
    """Muzlatish: davr bilan kesishgan kunlar `applied_days`; muddat shuncha uzayadi.

    Xatolar: `freeze_days` (chegaradan tashqari), `freeze_total` (jami oshdi), `freeze_reason` (chaqiruvchi).
    """
    if days < rules.freeze_min_days or days > rules.freeze_max_days:
        return FreezeQuote(0, sub_end, "freeze_days")
    if frozen_so_far + days > rules.freeze_total_days:
        return FreezeQuote(0, sub_end, "freeze_total")

    applied = days
    if sub_start is not None and sub_end is not None:
        f_start = max(freeze_start, sub_start)
        f_end = freeze_start + timedelta(days=days - 1)
        if f_end < sub_start or f_start > sub_end:
            applied = 0
        else:
            applied = (min(f_end, sub_end) - f_start).days + 1
            applied = max(0, applied)

    new_end = (sub_end + timedelta(days=applied)) if sub_end is not None else None
    return FreezeQuote(applied_days=applied, new_end_date=new_end)


def quote_unfreeze(
    *,
    freeze_start: date,
    days: int,
    applied_days: int,
    today: date,
) -> int:
    """Erta tugatishda qaytariladigan kunlar — FAQAT kelmagan qismi (§5)."""
    used = min(applied_days, max(0, (today - freeze_start).days + 1))
    return max(0, applied_days - used)


# ---------------------------------------------------------------------------
# Smena kassa hisobi (§7)
# ---------------------------------------------------------------------------

def expected_cash(
    *,
    opening_cash: Decimal,
    cash_payments: Decimal,
    cash_sales: Decimal,
    cash_refunds_other_shift: Decimal,
) -> Decimal:
    """Kutilgan naqd (§7): boshlang'ich + shu smenadagi naqd to'lovlar + naqd sotuv − boshqa
    smenada to'langan, shu smenada qaytarilgan naqd."""
    return opening_cash + cash_payments + cash_sales - cash_refunds_other_shift


# ---------------------------------------------------------------------------
# Maosh (§10)
# ---------------------------------------------------------------------------

def salary_amount(
    *,
    pay_model: str,
    pay_rate: Decimal,
    sessions_count: int,
    member_payments: Decimal,
) -> Decimal:
    """`fixed` → stavka; `per_session` → stavka × o'tkazilgan darslar; `percent` → o'z mijozlari
    to'lovidan foiz (round)."""
    if pay_model == "FIXED":
        return Decimal(pay_rate)
    if pay_model == "PER_SESSION":
        return Decimal(pay_rate) * Decimal(max(0, sessions_count))
    if pay_model == "PERCENT":
        return (Decimal(member_payments) * Decimal(pay_rate) / Decimal("100")).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    return ZERO


# ---------------------------------------------------------------------------
# Hisobot (§12)
# ---------------------------------------------------------------------------

@dataclass
class ReportTotals:
    income: Decimal = ZERO
    refunds: Decimal = ZERO
    net_income: Decimal = ZERO
    expenses: Decimal = ZERO
    net_profit: Decimal = ZERO
    product_income: Decimal = ZERO
    product_profit: Decimal = ZERO


def report_totals(
    *,
    payments_paid: Decimal,
    payments_refunded: Decimal,
    sales_paid: Decimal,
    sales_profit: Decimal,
    expenses: Decimal,
) -> ReportTotals:
    """Hisobot (§12) — **refund FAQAT BIR MARTA** ayiriladi.

    `income = Σ(paid + refunded) + Σ sales` (refunded ham tushumga kirib, keyin ayiriladi);
    `netIncome = income − refunds`.
    """
    income = payments_paid + payments_refunded + sales_paid
    net_income = income - payments_refunded
    return ReportTotals(
        income=income,
        refunds=payments_refunded,
        net_income=net_income,
        expenses=expenses,
        net_profit=net_income - expenses,
        product_income=sales_paid,
        product_profit=sales_profit,
    )


def next_subscription_start(last_end: Optional[date], today: date) -> date:
    """Yangi abonement eskisi tugagach boshlanadi (§5) — eski tugamagan bo'lsa, undan keyin."""
    if last_end is not None and last_end >= today:
        return last_end + timedelta(days=1)
    return today
