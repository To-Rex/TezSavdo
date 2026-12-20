"""Fitnes xizmat qatlami — baza bilan ishlaydigan funksiyalar (commit qilmaydi, chaqiruvchi qiladi).

Mavjud tizim bilan bog'lanish:
  * a'zo — `customers` (bitta mijoz bazasi, 1C sync, keshbek, qarz shu yerga);
  * to'lov — `create_sale_idempotent` (`apps/sale/services.py`) orqali oddiy sotuv;
    abonement shu sotuvga `sale_id` bilan bog'lanadi, `paid_amount` — o'sha sotuvdan tushgan summa.
Shu sabab fitnes sotuvi ombor, qarz, fiskal, 1C navbati, keshbekdan avtomatik foydalanadi.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer.models import Customer
from apps.fitness import rules as rl
from apps.fitness import settings as fs
from apps.fitness.models import (
    AttendanceStatus, FitnessAttendance, FitnessExpense,
    FitnessFreeze, FitnessMember, FitnessSalary, FitnessSchedule, FitnessSession, FitnessSetting, FitnessShift,
    FitnessSubscription, FitnessTariff, FitnessTariffRequest, FitnessTrainer, FitnessVisit, SalaryStatus,
    SessionStatus, SubscriptionStatus, TariffType, VisitResult,
)

ZERO = Decimal("0")


class FitnessError(Exception):
    """Biznes-xato: `code` (o'zgarmas) va HTTP status."""

    def __init__(self, code: str, message: str, status: int = 422):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


# ---------------------------------------------------------------------------
# Sozlamalar
# ---------------------------------------------------------------------------

async def get_setting(session: AsyncSession) -> FitnessSetting:
    row = (await session.execute(select(FitnessSetting).order_by(FitnessSetting.id).limit(1))).scalar_one_or_none()
    if row is None:
        row = FitnessSetting(values={})
        session.add(row)
        await session.flush()
    return row


async def rules_for(session: AsyncSession) -> fs.FitnessRules:
    row = await get_setting(session)
    return fs.from_dict(row.values)


# ---------------------------------------------------------------------------
# Holat hisoblash (har o'qishda — kesh ustun yangilanadi)
# ---------------------------------------------------------------------------

def derived_status(sub: FitnessSubscription, today: date) -> str:
    return rl.subscription_status(
        cancelled=sub.status == SubscriptionStatus.CANCELLED,
        frozen=sub.status == SubscriptionStatus.FROZEN,
        start_date=sub.start_date,
        end_date=sub.end_date,
        visits_left=sub.visits_left,
        today=today,
    )


_STATUS_BY_LOWER = {s.value.lower(): s for s in SubscriptionStatus}


def refresh_status(sub: FitnessSubscription, today: date, *, frozen_active: Optional[bool] = None) -> str:
    """Hisoblangan holatni ustunga yozadi (filtr/tezlik uchun).

    **Ikki xato tuzatildi (2026-12-01):**
      * CANCELLED hech qachon o'zgarmaydi (avval frozen/active bo'lib qolardi);
      * muzlatish TUGAGAN bo'lsa abonement o'zi `active` ga qaytadi (avval `FROZEN` da qolib,
        a'zo kira olmasdi). `frozen_active=False` — chaqiruvchi muzlatishlarni tekshirib beradi;
        `None` — hozirgi holat saqlanadi (eski xatti-harakat).

    Qaytadi: kichik harfli holat (`active`, `expiring` kabi ro'yxat holatlari bilan bir xil).
    """
    from apps.fitness.safety import next_status

    if sub.status == SubscriptionStatus.CANCELLED:
        return "cancelled"
    current = "frozen" if sub.status == SubscriptionStatus.FROZEN else sub.status.value.lower()
    if sub.status == SubscriptionStatus.FROZEN and frozen_active is False:
        current = "active" if sub.start_date is not None else "pending"
    computed = next_status(
        current=current,
        frozen_active=(sub.status == SubscriptionStatus.FROZEN and frozen_active is not False),
        start_date=sub.start_date, end_date=sub.end_date,
        visits_left=sub.visits_left, today=today,
    )
    sub.status = _STATUS_BY_LOWER.get(computed, SubscriptionStatus.PENDING)
    return computed


class FactsSource:
    """Kirish faktlari QAYERDAN o'qiladi. Qoida bitta (`active_subscription` → `build_facts` → `evaluate_checkin`,
    Q2) — bu sinf faqat MANBANI almashtiradi, qarorga tegmaydi.

    Standart: har savolga bitta so'rov (avvalgidek, aynan o'sha so'rovlar). `prefetch(customers)` dan keyin — ko'p
    a'zo uchun hammasi bir necha so'rovda oldindan yuklanadi (2026-12-04: «Rasmi bor, lekin terminalda yo'q»
    ro'yxati a'zo boshiga ~9 ta, 60 a'zoga ~550 so'rov yuborardi). Oldindan yuklanmagan a'zo / abonement so'ralsa
    oddiy so'rovga qaytadi.

    Faqat O'QISH uchun (ro'yxat, tashxis): yozadigan yo'lda (check-in, sotuv, terminal ishchisi) ishlatma —
    oldindan yuklangan ma'lumot amal davomida eskiradi.
    """

    SUB_WINDOW = 10            # `active_subscription` ko'radigan eng yangi abonementlar soni

    def __init__(self, session: AsyncSession):
        self.session = session
        self._ids: Optional[set[int]] = None
        self._subs: dict[int, list[FitnessSubscription]] = {}
        self._cards: dict[int, FitnessMember] = {}
        self._balances: dict[int, Optional[Decimal]] = {}
        self._last_visits: dict[int, datetime] = {}
        self._freeze_subs: set[int] = set()
        self._freezes: dict[int, list[tuple]] = {}
        self._tariff_ids: set[int] = set()
        self._tariffs: dict[int, FitnessTariff] = {}

    def _known(self, customer_id: int) -> bool:
        return self._ids is not None and customer_id in self._ids

    async def prefetch(self, customers: list[Customer]) -> None:
        """Berilgan a'zolarning hamma kirish faktlari — 5 ta so'rovda (a'zolar soniga bog'liq emas)."""
        ids = [int(c.id) for c in customers]
        self._ids = set(ids)
        self._balances = {int(c.id): c.balance for c in customers}
        if not ids:
            return
        self._cards = {m.customer_id: m for m in (await self.session.execute(
            select(FitnessMember).where(FitnessMember.customer_id.in_(ids)))).scalars().all()}
        order = (FitnessSubscription.created_at.desc(), FitnessSubscription.id.desc())
        ranked = select(FitnessSubscription.id.label("sid"),
                        func.row_number().over(partition_by=FitnessSubscription.customer_id, order_by=order)
                        .label("rn")).where(FitnessSubscription.customer_id.in_(ids)).subquery()
        subs = (await self.session.execute(
            select(FitnessSubscription).join(ranked, ranked.c.sid == FitnessSubscription.id)
            .where(ranked.c.rn <= self.SUB_WINDOW).order_by(*order))).scalars().all()
        self._subs = {}
        for sub in subs:
            self._subs.setdefault(sub.customer_id, []).append(sub)
        sub_ids = [s.id for s in subs]
        self._freeze_subs = set(sub_ids)
        self._freezes = {}
        if sub_ids:
            for sub_id, start, end, ended in (await self.session.execute(
                    select(FitnessFreeze.subscription_id, FitnessFreeze.start_date, FitnessFreeze.end_date,
                           FitnessFreeze.ended_at).where(FitnessFreeze.subscription_id.in_(sub_ids)))).all():
                self._freezes.setdefault(sub_id, []).append((start, end, ended))
        self._tariff_ids = {s.tariff_id for s in subs if s.tariff_id is not None}
        self._tariffs = {t.id: t for t in (await self.session.execute(
            select(FitnessTariff).where(FitnessTariff.id.in_(self._tariff_ids)))).scalars().all()} \
            if self._tariff_ids else {}
        self._last_visits = dict((await self.session.execute(
            select(FitnessVisit.customer_id, func.max(FitnessVisit.checked_in_at))
            .where(FitnessVisit.customer_id.in_(ids), FitnessVisit.is_cancelled.is_(False),
                   FitnessVisit.result != VisitResult.RED)
            .group_by(FitnessVisit.customer_id))).all())

    async def subscriptions(self, customer_id: int) -> list[FitnessSubscription]:
        """Eng yangi abonementlar (yangisi birinchi), ko'pi bilan `SUB_WINDOW`."""
        if self._known(customer_id):
            return list(self._subs.get(customer_id, []))
        return list((await self.session.execute(
            select(FitnessSubscription)
            .where(FitnessSubscription.customer_id == customer_id)
            .order_by(FitnessSubscription.created_at.desc(), FitnessSubscription.id.desc())
            .limit(self.SUB_WINDOW)
        )).scalars().all())

    async def freezes(self, sub_id: int) -> list[tuple]:
        """Abonement muzlatishlari: `(start_date, end_date, ended_at)`."""
        if sub_id in self._freeze_subs:
            return list(self._freezes.get(sub_id, []))
        return [(r[0], r[1], r[2]) for r in (await self.session.execute(
            select(FitnessFreeze.start_date, FitnessFreeze.end_date, FitnessFreeze.ended_at)
            .where(FitnessFreeze.subscription_id == sub_id)
        )).all()]

    async def card(self, customer_id: int) -> Optional[FitnessMember]:
        if self._known(customer_id):
            return self._cards.get(customer_id)
        return (await self.session.execute(
            select(FitnessMember).where(FitnessMember.customer_id == customer_id)
        )).scalar_one_or_none()

    async def balance(self, customer_id: int) -> Optional[Decimal]:
        if self._known(customer_id):
            return self._balances.get(customer_id)
        return (await self.session.execute(
            select(Customer.balance).where(Customer.id == customer_id)
        )).scalar_one_or_none()

    async def tariff(self, tariff_id: Optional[int]) -> Optional[FitnessTariff]:
        if tariff_id in self._tariff_ids:
            return self._tariffs.get(tariff_id)
        return (await self.session.execute(
            select(FitnessTariff).where(FitnessTariff.id == tariff_id)
        )).scalar_one_or_none()

    async def last_visit_at(self, customer_id: int) -> Optional[datetime]:
        """Oxirgi haqiqiy kirish (bekor qilinmagan, qizil emas) — takroriy kirish uchun."""
        if self._known(customer_id):
            return self._last_visits.get(customer_id)
        return (await self.session.execute(
            select(FitnessVisit.checked_in_at)
            .where(
                FitnessVisit.customer_id == customer_id,
                FitnessVisit.is_cancelled.is_(False),
                FitnessVisit.result != VisitResult.RED,
            )
            .order_by(FitnessVisit.checked_in_at.desc()).limit(1)
        )).scalar_one_or_none()


async def freeze_is_active(session: AsyncSession, sub_id: int, today: date, *,
                           source: Optional[FactsSource] = None) -> Optional[bool]:
    """Abonementda HOZIR faol muzlatish bormi. `None` — muzlatish yozuvi yo'q (tegilmaydi)."""
    from apps.fitness.safety import freeze_state

    rows = await (source or FactsSource(session)).freezes(sub_id)
    if not rows:
        return None
    state = freeze_state(rows, today)
    return state.active


async def refresh_status_for(session: AsyncSession, sub: FitnessSubscription, today: date, *,
                             source: Optional[FactsSource] = None) -> str:
    """Muzlatishlarni o'qib, holatni to'g'ri hisoblaydi (tugagan muzlatish o'zi ochiladi)."""
    frozen = await freeze_is_active(session, sub.id, today, source=source)
    return refresh_status(sub, today, frozen_active=frozen)


async def active_subscription(
    session: AsyncSession, customer_id: int, today: date, *, source: Optional[FactsSource] = None
) -> Optional[FitnessSubscription]:
    """A'zoning amaldagi abonementi — eng yangi faol; yo'q bo'lsa eng yangi (baholash uchun)."""
    source = source or FactsSource(session)
    rows = await source.subscriptions(customer_id)
    for sub in rows:
        await refresh_status_for(session, sub, today, source=source)
    # HOZIR amaldagi abonement ustun (boshlanish sanasi o'tgan yoki yo'q). Kelajakda boshlanadigan
    # abonement (masalan keyingi oy uchun sotilgan) hozirgi kirishga hukm qilmasin — `not_started`
    # xatosi shundan chiqardi.
    live = [s for s in rows
            if s.status in (SubscriptionStatus.ACTIVE, SubscriptionStatus.FROZEN)
            and (s.start_date is None or s.start_date <= today)]
    if live:
        return live[0]
    # hozir amaldagi yo'q — eng yaqin boshlanadigan (yoki eng yangi) baholash uchun
    upcoming = [s for s in rows if s.status == SubscriptionStatus.PENDING and s.start_date and s.start_date > today]
    if upcoming:
        return min(upcoming, key=lambda s: s.start_date)
    return rows[0] if rows else None


async def customer_debt(session: AsyncSession, customer_id: int, *,
                        source: Optional[FactsSource] = None) -> Decimal:
    """A'zoning jami qarzi — mavjud `customers.balance` (manfiy — qarz)."""
    balance = await (source or FactsSource(session)).balance(customer_id)
    if balance is None:
        return ZERO
    return max(ZERO, -Decimal(balance))


# ---------------------------------------------------------------------------
# Check-in
# ---------------------------------------------------------------------------

async def build_facts(
    session: AsyncSession, member: Customer, sub: Optional[FitnessSubscription], today: date, *,
    source: Optional[FactsSource] = None,
) -> rl.CheckInFacts:
    source = source or FactsSource(session)
    card = await source.card(member.id)
    facts = rl.CheckInFacts(
        has_subscription=sub is not None,
        member_active=not bool(card.is_blocked) if card is not None else True,
    )
    if sub is None:
        return facts
    facts.sub_cancelled = sub.status == SubscriptionStatus.CANCELLED
    # Muzlatish — HAQIQIY holat (tugagan muzlatish endi bloklamaydi, kelajakdagisi ham)
    frozen = await freeze_is_active(session, sub.id, today, source=source)
    facts.sub_frozen = bool(frozen) if frozen is not None else (sub.status == SubscriptionStatus.FROZEN)
    facts.start_date = sub.start_date
    facts.end_date = sub.end_date
    facts.visits_left = sub.visits_left
    facts.status = derived_status(sub, today)
    facts.debt = await customer_debt(session, member.id, source=source)
    facts.debt_due_date = sub.debt_due_date
    facts.total_price = Decimal(sub.total_price or 0)
    facts.pending_since = (sub.created_at.date() if sub.created_at else None)
    tariff = await source.tariff(sub.tariff_id)
    if tariff is not None:
        facts.allowed_from = tariff.allowed_from
        facts.allowed_to = tariff.allowed_to
    facts.last_visit_at = await source.last_visit_at(member.id)
    return facts


async def evaluate(
    session: AsyncSession, member: Customer, *, now: datetime, today: date
) -> tuple[rl.CheckInEvaluation, Optional[FitnessSubscription]]:
    sub = await active_subscription(session, member.id, today)
    facts = await build_facts(session, member, sub, today)
    rules = await rules_for(session)
    return rl.evaluate_checkin(facts, now=now, today=today, rules=rules), sub


async def record_visit(
    session: AsyncSession,
    member: Customer,
    evaluation: rl.CheckInEvaluation,
    sub: Optional[FitnessSubscription],
    *,
    now: datetime,
    method: str = "CARD",
    override_by: Optional[str] = None,
    override_reason: Optional[str] = None,
) -> FitnessVisit:
    """Baholangan natijani tashrifga yozadi va tashrif limitini bir marta ayiradi."""
    if evaluation.is_repeat:
        deducted = False
    else:
        deducted = bool(evaluation.visit_deducted)
    # birinchi tashrif — abonement faollashadi
    if evaluation.activates and sub is not None:
        sub.start_date = now.date()
        tariff = (await session.execute(
            select(FitnessTariff).where(FitnessTariff.id == sub.tariff_id)
        )).scalar_one_or_none()
        if tariff is not None and tariff.duration_days:
            sub.end_date = sub.start_date + timedelta(days=int(tariff.duration_days))
        sub.status = SubscriptionStatus.ACTIVE
    if deducted and sub is not None and sub.visits_left is not None:
        sub.visits_left = max(0, int(sub.visits_left) - 1)
    visit = FitnessVisit(
        customer_id=member.id,
        subscription_id=sub.id if sub else None,
        checked_in_at=now,
        result=VisitResult(evaluation.result.upper()),
        reason_code=evaluation.reason_code,
        visit_deducted=deducted,
        visits_left_after=(sub.visits_left if sub else None),
        method=method,
        override_by=override_by,
        override_reason=override_reason,
    )
    session.add(visit)
    await session.flush()
    return visit


async def last_visit(session: AsyncSession, customer_id: int, *, at: datetime) -> Optional[FitnessVisit]:
    """A'zoning `at` gacha boshlangan oxirgi (bekor qilinmagan) tashrifi — «Kirish va chiqish»
    terminali shundan yo'nalishni aniqlaydi (`passage.py`)."""
    return (await session.execute(
        select(FitnessVisit).where(FitnessVisit.customer_id == customer_id,
                                   FitnessVisit.is_cancelled.is_(False),
                                   FitnessVisit.checked_in_at <= at)
        .order_by(FitnessVisit.checked_in_at.desc(), FitnessVisit.id.desc()).limit(1))).scalar_one_or_none()


async def auto_checkout(session: AsyncSession, *, now: datetime) -> int:
    """`auto_checkout_hours` dan oshgan ochiq tashriflarni yopadi. Qaytadi: yopilganlar soni."""
    rules = await rules_for(session)
    limit = now - timedelta(hours=rules.auto_checkout_hours)
    rows = (await session.execute(
        select(FitnessVisit).where(
            FitnessVisit.checked_out_at.is_(None),
            FitnessVisit.is_cancelled.is_(False),
            FitnessVisit.checked_in_at <= limit,
        )
    )).scalars().all()
    for v in rows:
        v.checked_out_at = v.checked_in_at + timedelta(hours=rules.auto_checkout_hours)
    return len(rows)


# ---------------------------------------------------------------------------
# Smena (kassa)
# ---------------------------------------------------------------------------

async def current_shift(session: AsyncSession, branch_id: Optional[int]) -> Optional[FitnessShift]:
    q = select(FitnessShift).where(FitnessShift.is_open.is_(True))
    if branch_id is not None:
        q = q.where(FitnessShift.branch_id == branch_id)
    return (await session.execute(q.order_by(FitnessShift.opened_at.desc()).limit(1))).scalar_one_or_none()


async def open_shift(
    session: AsyncSession, *, branch_id: Optional[int], user, opening_cash: Decimal, now: datetime
) -> FitnessShift:
    if await current_shift(session, branch_id) is not None:
        raise FitnessError("shift_open", "Ochiq smena bor — avval uni yoping", 409)
    if opening_cash < ZERO:
        raise FitnessError("invalid_amount", "Boshlang'ich naqd manfiy bo'lmaydi", 400)
    shift = FitnessShift(
        branch_id=branch_id,
        opened_by=getattr(user, "id", None),
        opened_by_name=getattr(user, "username", None),
        opened_at=now,
        opening_cash=opening_cash,
        is_open=True,
    )
    session.add(shift)
    await session.flush()
    return shift


async def shift_cash_totals(
    session: AsyncSession, shift_id: int
) -> tuple[Decimal, Decimal, Decimal]:
    """Shu smenadagi naqd: (to'lovlar, tovar sotuvlari, boshqa smenada to'langan qaytarishlar)."""
    from apps.sale.models import Payment, PaymentType, Sale, SaleStatus

    cash_payments = (await session.execute(
        select(func.coalesce(func.sum(Payment.amount), 0)).join(Sale, Sale.id == Payment.sale_id)
        .where(Payment.cash_shift_id == shift_id, Payment.payment_type == PaymentType.CASH,
               Sale.status == SaleStatus.COMPLETED)
    )).scalar() or 0
    # POS sotuvlar ham shu qatorlarda (har sotuv `shift` ga `fitness_shift_id` bilan bog'lanadi);
    # qo'shimcha ayirma hisob yo'q — `cash_sales` mavjud to'lov qatorlaridan olinadi.
    cash_sales = Decimal("0")
    # a'zo kartasidan olingan qarz to'lovlari (naqd) ham shu smenaning kassasida (`fitness/debts.py`)
    from apps.fitness.debts import shift_debt_totals

    debt_cash, _debt_all = await shift_debt_totals(session, shift_id)
    return Decimal(cash_payments) + debt_cash, Decimal(cash_sales), ZERO


async def close_shift(
    session: AsyncSession, shift: FitnessShift, *, actual_cash: Decimal, user, now: datetime,
    comment: Optional[str] = None,
) -> FitnessShift:
    if not shift.is_open:
        raise FitnessError("shift_closed", "Smena allaqachon yopilgan", 409)
    payments, sales, refunds = await shift_cash_totals(session, shift.id)
    shift.expected_cash = rl.expected_cash(
        opening_cash=Decimal(shift.opening_cash or 0),
        cash_payments=payments,
        cash_sales=sales,
        cash_refunds_other_shift=refunds,
    )
    shift.actual_cash = Decimal(actual_cash)
    shift.difference = shift.actual_cash - shift.expected_cash
    shift.closed_at = now
    shift.closed_by = getattr(user, "id", None)
    shift.closed_by_name = getattr(user, "username", None)
    shift.comment = comment
    shift.is_open = False
    return shift


# ---------------------------------------------------------------------------
# Direktor PIN (override) — sozlamada xesh, urinish chegarasi, audit
# ---------------------------------------------------------------------------

async def override_pin_hash(session: AsyncSession) -> Optional[str]:
    """Saqlangan PIN xeshi (`None` — PIN o'rnatilmagan → override BUTUNLAY yopiq)."""
    row = await get_setting(session)
    return (row.values or {}).get("override_pin_hash") or None


async def set_override_pin(session: AsyncSession, pin: Optional[str]) -> None:
    """PIN o'rnatish (`None` — o'chirish). Sozlama `values` ichida xesh bilan saqlanadi."""
    from apps.fitness import safety

    row = await get_setting(session)
    values = dict(row.values or {})
    if pin is None:
        for key in ("override_pin_hash", "override_pin_fails", "override_pin_locked_until"):
            values.pop(key, None)
    else:
        values["override_pin_hash"] = safety.hash_pin(pin)
        values["override_pin_fails"] = 0
        values.pop("override_pin_locked_until", None)
    row.values = values
    await session.flush()


async def check_override_pin(session: AsyncSession, pin: str, *, now: datetime) -> tuple[bool, str]:
    """PIN tekshiruvi: qulflanganmi, to'g'rimi, urinishlar hisobi. Qaytadi: (ok, sabab).

    Sabab kodlari: `pin_not_set` (override umuman yopiq), `pin_locked`, `invalid_pin`.
    Muvaffaqiyatli urinishda hisob nolga tushadi.
    """
    from apps.fitness import safety

    row = await get_setting(session)
    values = dict(row.values or {})
    stored = values.get("override_pin_hash")
    if not stored:
        return False, "pin_not_set"
    locked_until_raw = values.get("override_pin_locked_until")
    locked_until = None
    if locked_until_raw:
        try:
            locked_until = datetime.fromisoformat(str(locked_until_raw))
        except ValueError:
            locked_until = None
    state = safety.PinState(fails=int(values.get("override_pin_fails") or 0), locked_until=locked_until)
    if safety.pin_locked(state, now):
        return False, "pin_locked"
    ok = safety.verify_pin(pin, stored)
    new_state = safety.after_pin_attempt(state, ok, now)
    values["override_pin_fails"] = new_state.fails
    if new_state.locked_until is not None:
        values["override_pin_locked_until"] = new_state.locked_until.isoformat()
    else:
        values.pop("override_pin_locked_until", None)
    row.values = values
    await session.flush()
    return ok, ("" if ok else ("pin_locked" if new_state.locked_until else "invalid_pin"))
