"""Fitnes biznes-qoidalari — SOF funksiyalar (baza kerak emas).

    uv run python -m unittest tests.test_fitness_rules -v

`docs/FitnesSpecification/FUNKSIONALLIK.md` §4–§12 va §17 (invariantlar) ni tekshiradi.
Bazaga ulanmaydi — tez va har muhitda ishlaydi.
"""
import unittest
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from apps.fitness.rules import (
    CheckInFacts, evaluate_checkin, member_list_status, next_subscription_start, quote_freeze,
    quote_subscription, quote_unfreeze, report_totals, salary_amount, subscription_status,
)
from apps.fitness import settings as fs

TODAY = date(2026, 11, 30)
NOW = datetime(2026, 11, 30, 10, 0)
RULES = fs.from_dict({})


def _facts(**kw):
    base = dict(has_subscription=True, member_active=True, start_date=TODAY - timedelta(days=5),
                end_date=TODAY + timedelta(days=25), total_price=Decimal("450000"))
    base.update(kw)
    return CheckInFacts(**base)


class SubscriptionStatusTests(unittest.TestCase):
    """§5 — holat hisoblash tartibi."""

    def test_priority_order(self):
        common = dict(cancelled=False, frozen=False, start_date=TODAY,
                      end_date=TODAY + timedelta(days=30), visits_left=None, today=TODAY)
        self.assertEqual(subscription_status(**common), "active")
        # 1. bekor qilingan eng ustun
        self.assertEqual(subscription_status(**{**common, "cancelled": True, "frozen": True}), "cancelled")
        # 2. (chegirma tasdig'i — olib tashlangan 2026-12-04)
        # 3. muzlatilgan
        self.assertEqual(subscription_status(**{**common, "frozen": True}), "frozen")
        # 4. boshlanmagan
        self.assertEqual(subscription_status(**{**common, "start_date": None}), "pending")
        # 5. tashrif tugagan
        self.assertEqual(subscription_status(**{**common, "visits_left": 0}), "exhausted")
        # 6. muddat o'tgan
        self.assertEqual(subscription_status(**{**common, "end_date": TODAY - timedelta(days=1)}), "expired")

    def test_member_list_status(self):
        self.assertEqual(member_list_status(sub_status="active", days_left=30, visits_left=None,
                                            debt=Decimal("0"), rules=RULES, has_subscription=True), "active")
        self.assertEqual(member_list_status(sub_status="active", days_left=3, visits_left=None,
                                            debt=Decimal("0"), rules=RULES, has_subscription=True), "expiring")
        self.assertEqual(member_list_status(sub_status="active", days_left=30, visits_left=None,
                                            debt=Decimal("5"), rules=RULES, has_subscription=True), "debtor")
        self.assertEqual(member_list_status(sub_status="none", days_left=None, visits_left=None,
                                            debt=Decimal("0"), rules=RULES, has_subscription=False), "no_sub")


class CheckInTests(unittest.TestCase):
    """§4 — 16 pog'ona; §17 invariantlar."""

    def ev(self, facts):
        return evaluate_checkin(facts, now=NOW, today=TODAY, rules=RULES)

    def test_no_subscription_blocks(self):
        r = self.ev(CheckInFacts(has_subscription=False))
        self.assertEqual((r.result, r.reason_code, r.blocks_entry), ("red", "no_active_subscription", True))

    def test_blocked_member(self):
        r = self.ev(_facts(member_active=False))
        self.assertEqual((r.result, r.reason_code), ("red", "member_inactive"))

    def test_cancelled_blocks(self):
        r = self.ev(_facts(sub_cancelled=True))
        self.assertEqual((r.result, r.reason_code), ("red", "cancelled"))

    def test_repeat_visit_does_not_deduct(self):
        r = self.ev(_facts(last_visit_at=NOW - timedelta(hours=1)))
        self.assertEqual((r.result, r.is_repeat, r.visit_deducted), ("green", True, False))

    def test_repeat_window_expires(self):
        r = self.ev(_facts(last_visit_at=NOW - timedelta(hours=RULES.repeat_visit_hours + 1)))
        self.assertEqual((r.is_repeat, r.visit_deducted), (False, True))

    def test_discount_never_blocks_entry(self):
        """Chegirma tasdig'i olib tashlangan (2026-12-04) — chegirmali abonement bilan darhol kiriladi."""
        self.assertFalse(hasattr(_facts(), "sub_awaiting_approval"))
        r = self.ev(_facts())
        self.assertEqual((r.result, r.reason_code), ("green", None))

    def test_frozen_blocks(self):
        r = self.ev(_facts(sub_frozen=True))
        self.assertEqual((r.result, r.reason_code), ("red", "frozen"))

    def test_not_started_blocks(self):
        r = self.ev(_facts(start_date=TODAY + timedelta(days=3)))
        self.assertEqual((r.result, r.reason_code), ("red", "not_started"))

    def test_first_visit_activates(self):
        r = self.ev(_facts(start_date=None, end_date=None, pending_since=TODAY - timedelta(days=2)))
        self.assertEqual((r.result, r.activates, r.visit_deducted), ("green", True, True))

    def test_first_visit_expired(self):
        r = self.ev(_facts(start_date=None, end_date=None,
                           pending_since=TODAY - timedelta(days=RULES.first_visit_wait_days + 1)))
        self.assertEqual((r.result, r.reason_code), ("red", "first_visit_expired"))

    def test_exhausted_blocks(self):
        r = self.ev(_facts(status="exhausted", visits_left=0))
        self.assertEqual((r.result, r.reason_code), ("red", "visits"))

    def test_expired_blocks(self):
        r = self.ev(_facts(status="expired", end_date=TODAY - timedelta(days=1)))
        self.assertEqual((r.result, r.reason_code), ("red", "expired"))

    def test_time_window(self):
        r = self.ev(_facts(allowed_from=time(7, 0), allowed_to=time(9, 0)))   # NOW = 10:00
        self.assertEqual((r.result, r.reason_code), ("red", "time"))
        r = self.ev(_facts(allowed_from=time(7, 0), allowed_to=time(23, 0)))
        self.assertEqual(r.result, "green")

    def test_time_window_over_midnight(self):
        late = datetime(2026, 11, 30, 23, 30)
        facts = _facts(allowed_from=time(22, 0), allowed_to=time(6, 0))
        self.assertEqual(evaluate_checkin(facts, now=late, today=TODAY, rules=RULES).result, "green")

    def test_debt_within_limit_is_yellow(self):
        r = self.ev(_facts(debt=Decimal("100000")))   # 100k / 450k = 22% < 50%
        self.assertEqual((r.result, r.visit_deducted), ("yellow", True))

    def test_debt_over_limit_blocks(self):
        r = self.ev(_facts(debt=Decimal("300000")))   # 66% > 50%
        self.assertEqual((r.result, r.reason_code), ("red", "debt"))

    def test_overdue_debt_blocks(self):
        r = self.ev(_facts(debt=Decimal("10000"), debt_due_date=TODAY - timedelta(days=1)))
        self.assertEqual((r.result, r.reason_code), ("red", "debt"))

    def test_visits_left_decrements_once(self):
        r = self.ev(_facts(visits_left=3))
        self.assertEqual(r.visits_left_after, 2)
        r2 = self.ev(_facts(visits_left=3, last_visit_at=NOW - timedelta(minutes=10)))
        self.assertEqual(r2.visits_left_after, 3, "takroriy kirishda limit ayirilmaydi")


class QuoteTests(unittest.TestCase):
    """§5 sotish, muzlatish; §17 invariantlar."""

    def test_discount_math(self):
        q = quote_subscription(price=Decimal("450000"), duration_days=30, visits_limit=None,
                               discount_percent=Decimal("10"), paid_now=Decimal("405000"),
                               today=TODAY, role="director", rules=RULES)
        self.assertEqual((q.discount_value, q.total_price, q.paid_amount, q.debt),
                         (Decimal("45000"), Decimal("405000"), Decimal("405000"), Decimal("0")))

    def test_discount_needs_no_approval_for_any_role(self):
        """Tasdiqlash olib tashlangan (2026-12-04): limitdan katta chegirma ham, istalgan rol ham — bir xil hisob."""
        for role in ("reception", "director"):
            q = quote_subscription(price=Decimal("100000"), duration_days=30, visits_limit=None,
                                   discount_percent=Decimal("20"), paid_now=Decimal("0"),
                                   today=TODAY, role=role, rules=RULES)
            self.assertFalse(hasattr(q, "needs_approval"))
            self.assertEqual((q.total_price, q.debt), (Decimal("80000"), Decimal("80000")))

    def test_discount_never_raises_the_price(self):
        """2026-12-04 topildi: `-500000` chegirma 1 000 000 lik abonementni 1 500 000 qilardi."""
        def q(**kw):
            return quote_subscription(price=Decimal("1000000"), duration_days=30, visits_limit=None,
                                      paid_now=Decimal("0"), today=TODAY, rules=RULES, **kw)

        self.assertEqual(q(discount_amount=Decimal("-500000")).total_price, Decimal("1000000"))
        self.assertEqual(q(discount_percent=Decimal("-20")).total_price, Decimal("1000000"))
        self.assertEqual(q(discount_percent=Decimal("150")).total_price, Decimal("0"))
        both = q(discount_percent=Decimal("-50"), discount_amount=Decimal("-1"))
        self.assertEqual((both.discount_value, both.discount_percent, both.discount_amount),
                         (Decimal("0"), Decimal("0"), Decimal("0")))

    def test_paid_amount_clamped(self):
        q = quote_subscription(price=Decimal("100000"), duration_days=30, visits_limit=None,
                               paid_now=Decimal("999999"), today=TODAY, rules=RULES)
        self.assertEqual(q.paid_amount, Decimal("100000"))
        self.assertEqual(q.debt, Decimal("0"))

    def test_debt_never_negative(self):
        q = quote_subscription(price=Decimal("100000"), duration_days=30, visits_limit=None,
                               discount_percent=Decimal("200"), paid_now=Decimal("0"),
                               today=TODAY, rules=RULES)
        self.assertEqual(q.total_price, Decimal("0"))
        self.assertEqual(q.debt, Decimal("0"))

    def test_first_visit_mode_has_no_dates(self):
        q = quote_subscription(price=Decimal("100000"), duration_days=30, visits_limit=None,
                               start_mode="first_visit", today=TODAY, rules=RULES)
        self.assertIsNone(q.start_date)
        self.assertIsNone(q.end_date)

    def test_freeze_extends_and_checks_limits(self):
        f = quote_freeze(sub_start=TODAY - timedelta(days=10), sub_end=TODAY + timedelta(days=20),
                         freeze_start=TODAY, days=10, frozen_so_far=0, rules=RULES)
        self.assertEqual(f.applied_days, 10)
        self.assertEqual(f.new_end_date, TODAY + timedelta(days=30))
        bad = quote_freeze(sub_start=TODAY, sub_end=TODAY + timedelta(days=10), freeze_start=TODAY,
                           days=2, frozen_so_far=0, rules=RULES)
        self.assertEqual(bad.error, "freeze_days")
        total = quote_freeze(sub_start=TODAY, sub_end=TODAY + timedelta(days=10), freeze_start=TODAY,
                             days=30, frozen_so_far=50, rules=RULES)
        self.assertEqual(total.error, "freeze_total")

    def test_freeze_applies_only_overlapping_days(self):
        f = quote_freeze(sub_start=TODAY - timedelta(days=30), sub_end=TODAY - timedelta(days=25),
                         freeze_start=TODAY, days=10, frozen_so_far=0, rules=RULES)
        self.assertEqual(f.applied_days, 0, "abonement davriga tushmagan kun qo'shilmaydi")

    def test_unfreeze_refunds_only_unused(self):
        self.assertEqual(quote_unfreeze(freeze_start=TODAY - timedelta(days=3), days=10,
                                        applied_days=10, today=TODAY), 6)
        self.assertEqual(quote_unfreeze(freeze_start=TODAY - timedelta(days=20), days=10,
                                        applied_days=10, today=TODAY), 0)


class ReportTests(unittest.TestCase):
    """§12 — refund FAQAT BIR MARTA; §7 smena."""

    def test_refund_counted_once(self):
        t = report_totals(payments_paid=Decimal("1000"), payments_refunded=Decimal("200"),
                          sales_paid=Decimal("500"), sales_profit=Decimal("100"),
                          expenses=Decimal("300"))
        self.assertEqual(t.income, Decimal("1700"))
        self.assertEqual(t.net_income, Decimal("1500"), "refund faqat bir marta ayiriladi")
        self.assertEqual(t.net_profit, Decimal("1200"))

    def test_qarz_incomega_kirmaydi(self):
        t = report_totals(payments_paid=Decimal("0"), payments_refunded=Decimal("0"),
                          sales_paid=Decimal("0"), sales_profit=Decimal("0"), expenses=Decimal("0"))
        self.assertEqual(t.income, Decimal("0"), "qarz faqat sotuvga yoziladi, tushumga kirmaydi")


class SalaryTests(unittest.TestCase):
    """§10 — uchta model."""

    def test_models(self):
        self.assertEqual(salary_amount(pay_model="FIXED", pay_rate=Decimal("3000000"),
                                       sessions_count=10, member_payments=Decimal("0")), Decimal("3000000"))
        self.assertEqual(salary_amount(pay_model="PER_SESSION", pay_rate=Decimal("45000"),
                                       sessions_count=12, member_payments=Decimal("0")), Decimal("540000"))
        self.assertEqual(salary_amount(pay_model="PERCENT", pay_rate=Decimal("10"),
                                       sessions_count=0, member_payments=Decimal("1000000")), Decimal("100000"))


class SettingsTests(unittest.TestCase):
    """§16 — standartlar va validatsiya."""

    def test_defaults_match_the_spec(self):
        v = fs.normalize({})
        self.assertEqual(v["expiring_days"], 3)
        self.assertEqual(v["expiring_visits"], 2)
        self.assertEqual(v["reception_discount_limit"], 10)
        self.assertEqual((v["freeze_min_days"], v["freeze_max_days"], v["freeze_total_days"]), (3, 30, 60))
        self.assertEqual(v["debt_term_days"], 14)
        self.assertEqual(v["debt_allow_percent"], 50)
        self.assertEqual(v["repeat_visit_hours"], 3)
        self.assertEqual(v["auto_checkout_hours"], 3)
        self.assertEqual(v["first_visit_wait_days"], 30)

    def test_validation(self):
        self.assertIsNone(fs.validate({"expiring_days": 5}))
        self.assertEqual(fs.validate({"reception_discount_limit": 150}), "invalid_setting")
        self.assertEqual(fs.validate({"debt_allow_percent": 120}), "invalid_setting")
        self.assertEqual(fs.validate({"expiring_days": "ha"}), "invalid_setting")
        self.assertEqual(fs.validate({"freeze_min_days": 40, "freeze_max_days": 30}), "invalid_setting")
        self.assertEqual(fs.validate({"freeze_max_days": 80, "freeze_total_days": 60}), "invalid_setting")

    def test_normalize_clamps(self):
        self.assertEqual(fs.normalize({"expiring_days": 9999})["expiring_days"], 90)
        self.assertEqual(fs.normalize({"expiring_days": -5})["expiring_days"], 0)


class NextSubscriptionTests(unittest.TestCase):
    """§5 — yangi abonement eskisi tugagach boshlanadi."""

    def test_starts_after_the_previous(self):
        self.assertEqual(next_subscription_start(TODAY + timedelta(days=10), TODAY), TODAY + timedelta(days=11))
        self.assertEqual(next_subscription_start(TODAY - timedelta(days=1), TODAY), TODAY)
        self.assertEqual(next_subscription_start(None, TODAY), TODAY)


if __name__ == "__main__":
    unittest.main()
