"""Yuz terminali ruxsati — SOF qoidalar (bazasiz, B49).

**Asosiy kafolat:** terminal holati va check-in bahosi **ajralib ketmasin**. Bu fayl
`rules.evaluate_checkin` (16 pog'ona) natijasini `access.state_for` ga berib, har pog'onada
to'g'ri terminal holati chiqishini tekshiradi.
"""
from __future__ import annotations

import unittest
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from apps.fitness import access as acc
from apps.fitness import rules as rl
from apps.fitness import settings as fs

NOW = datetime(2026, 12, 2, 10, 0)
TODAY = date(2026, 12, 2)
RULES = fs.from_dict({})


def facts(**kwargs) -> rl.CheckInFacts:
    base = rl.CheckInFacts(has_subscription=True, member_active=True,
                           start_date=date(2026, 11, 1), end_date=date(2026, 12, 31))
    for key, value in kwargs.items():
        setattr(base, key, value)
    # `build_facts` holatni hisoblab beradi — bu yerda ham xuddi shunday (aks holda test
    # haqiqiy yo'lni takrorlamaydi)
    base.status = rl.subscription_status(
        cancelled=base.sub_cancelled,
        frozen=base.sub_frozen, visits_left=base.visits_left, start_date=base.start_date,
        end_date=base.end_date, today=TODAY)
    return base


def evaluate(f: rl.CheckInFacts) -> rl.CheckInEvaluation:
    return rl.evaluate_checkin(f, now=NOW, today=TODAY, rules=RULES)


def state_for(f: rl.CheckInFacts, **kwargs) -> acc.TerminalState:
    options = {"has_photo": True, "consent": True, "enabled": True}
    options.update(kwargs)
    return acc.state_for(f, evaluate(f), now=NOW, today=TODAY, rules=RULES, **options)


class CheckinParityTests(unittest.TestCase):
    """Har 16 pog'onada: kirish mumkin → OPEN, to'siq → CLOSED/ABSENT (B12 jadvali)."""

    def test_ok_is_open(self):
        state = state_for(facts())
        self.assertEqual(state.state, acc.OPEN)
        self.assertIsNotNone(state.valid_to)

    def test_no_subscription_is_closed_but_kept(self):
        state = state_for(facts(has_subscription=False))
        self.assertEqual(state.state, acc.CLOSED)
        self.assertEqual(state.reason, "no_active_subscription")

    def test_blocked_member_is_closed(self):
        self.assertEqual(state_for(facts(member_active=False)).state, acc.CLOSED)

    def test_cancelled_is_closed(self):
        state = state_for(facts(sub_cancelled=True))
        self.assertEqual((state.state, state.reason), (acc.CLOSED, "cancelled"))

    def test_frozen_is_closed(self):
        self.assertEqual(state_for(facts(sub_frozen=True)).state, acc.CLOSED)

    def test_discount_pending_is_gone(self):
        """Chegirma tasdig'i olib tashlangan (2026-12-04) — terminalni yopadigan sabab emas."""
        self.assertNotIn("discount_pending", acc.SHORT_TERM | acc.LONG_TERM)
        self.assertEqual(state_for(facts()).state, acc.OPEN)

    def test_not_started_is_closed(self):
        state = state_for(facts(start_date=date(2027, 1, 1)))
        self.assertEqual((state.state, state.reason), (acc.CLOSED, "not_started"))

    def test_expired_is_closed(self):
        state = state_for(facts(end_date=date(2026, 11, 30)))
        self.assertEqual((state.state, state.reason), (acc.CLOSED, "expired"))

    def test_visits_exhausted_is_closed(self):
        self.assertEqual(state_for(facts(visits_left=0)).state, acc.CLOSED)

    def test_debt_is_closed(self):
        state = state_for(facts(debt=Decimal("1000000"), total_price=Decimal("100000")))
        self.assertEqual(state.state, acc.CLOSED)

    def test_debt_within_limit_is_open(self):
        state = state_for(facts(debt=Decimal("1000"), total_price=Decimal("100000")))
        self.assertEqual(state.state, acc.OPEN)

    def test_time_window_is_closed_outside(self):
        state = state_for(facts(allowed_from=time(18, 0), allowed_to=time(21, 0)))
        self.assertEqual(state.state, acc.CLOSED)

    def test_repeat_visit_is_open(self):
        """Takroriy kirish — GREEN, ya'ni terminal ochiq qoladi (K: ikki marta ayirilmaydi)."""
        f = facts(last_visit_at=NOW - timedelta(minutes=10))
        self.assertTrue(evaluate(f).is_repeat)
        self.assertEqual(state_for(f).state, acc.OPEN)


class WindowTests(unittest.TestCase):
    """B13 — muddat oldindan yoziladi: terminal ko'prik o'chiq bo'lsa ham yopadi."""

    def test_valid_to_is_the_earliest_barrier(self):
        # abonement 31-dekabr, qarz muddati 20-dekabr → eng erta — qarz muddati
        state = state_for(facts(debt_due_date=date(2026, 12, 20), debt=Decimal("1000"),
                                total_price=Decimal("100000")))
        self.assertEqual(state.valid_to, acc.day_end(date(2026, 12, 20)))

    def test_subscription_end_is_used_when_it_is_sooner(self):
        state = state_for(facts(end_date=date(2026, 12, 5)))
        self.assertEqual(state.valid_to, acc.day_end(date(2026, 12, 5)))

    def test_valid_from_is_the_subscription_start(self):
        state = state_for(facts(start_date=date(2026, 12, 1)))
        self.assertEqual(state.valid_from, acc.day_start(date(2026, 12, 1)))

    def test_no_barrier_still_gets_an_end(self):
        """Cheksiz abonement: `valid_to` baribir yoziladi (terminal muddatsiz qolmasin)."""
        f = facts(end_date=None)
        state = state_for(f)
        self.assertEqual(state.state, acc.OPEN)
        self.assertIsNotNone(state.valid_to)
        self.assertGreater(state.valid_to, NOW)

    def test_closed_gets_a_past_date(self):
        state = state_for(facts(sub_frozen=True))
        self.assertLess(state.valid_to, NOW)

    def test_past_end_is_pushed_forward_for_repeat_window(self):
        """Tashrif tugagan, lekin takroriy kirish oynasi ichida — hozir ochiq qoladi."""
        f = facts(visits_left=0, last_visit_at=NOW - timedelta(minutes=5))
        state = state_for(f)
        self.assertEqual(state.state, acc.OPEN)
        self.assertGreater(state.valid_to, NOW)


class AbsentTests(unittest.TestCase):
    """ABSENT — terminalda umuman bo'lmasligi kerak (rasm / rozilik / sozlama)."""

    def test_no_photo_is_absent(self):
        self.assertEqual(state_for(facts(), has_photo=False).state, acc.ABSENT)

    def test_no_consent_is_absent(self):
        self.assertEqual(state_for(facts(), consent=False).state, acc.ABSENT)

    def test_disabled_is_absent(self):
        state = state_for(facts(), enabled=False)
        self.assertEqual((state.state, state.reason), (acc.ABSENT, "face_disabled"))

    def test_long_closed_becomes_absent_after_keep_days(self):
        """Uzoq yopiq turgan odam `face_keep_days` dan keyin o'chiriladi (sig'im bo'shaydi)."""
        old = today_minus(60)
        state = state_for(facts(has_subscription=False), closed_since=old, keep_days=30)
        self.assertEqual(state.state, acc.ABSENT)

    def test_recently_closed_is_kept(self):
        state = state_for(facts(has_subscription=False), closed_since=today_minus(5), keep_days=30)
        self.assertEqual(state.state, acc.CLOSED)

    def test_keep_or_absent_matches_state_for(self):
        """Qator yangilashdagi qoida `state_for` bilan **bir xil** bo'lsin (B18).

        `refresh_member` `state_for` ni `closed_since` siz chaqiradi (u qatorniki), shuning uchun
        ABSENT ga o'tish `keep_or_absent` orqali — ikki joyda ikki xil javob chiqmasin.
        """
        f = facts(has_subscription=False)
        state = state_for(f)
        self.assertEqual(state.state, acc.CLOSED)
        # uzoq yopiq → ABSENT
        self.assertEqual(acc.keep_or_absent(state, today=TODAY, closed_since=today_minus(60),
                                            keep_days=30).state, acc.ABSENT)
        # yaqinda yopilgan → CLOSED qoladi
        self.assertEqual(acc.keep_or_absent(state, today=TODAY, closed_since=today_minus(5),
                                            keep_days=30).state, acc.CLOSED)
        # sana yo'q (yangi qator) → o'zgarmaydi
        self.assertEqual(acc.keep_or_absent(state, today=TODAY, closed_since=None,
                                            keep_days=30).state, acc.CLOSED)

    def test_keep_or_absent_never_touches_open(self):
        """Ochiq odam hech qachon eski `closed_since` tufayli o'chirilmaydi."""
        state = state_for(facts())
        self.assertEqual(state.state, acc.OPEN)
        self.assertEqual(acc.keep_or_absent(state, today=TODAY, closed_since=today_minus(60),
                                            keep_days=30).state, acc.OPEN)


def today_minus(days: int) -> date:
    return TODAY - timedelta(days=days)


class NextCheckTests(unittest.TestCase):
    def test_next_check_is_the_end_of_the_window(self):
        state = state_for(facts(end_date=date(2026, 12, 5)))
        self.assertEqual(acc.next_check(state, now=NOW), acc.day_end(date(2026, 12, 5)))

    def test_future_start_is_also_a_check_point(self):
        state = state_for(facts(start_date=date(2026, 12, 10), end_date=date(2027, 1, 10)))
        check = acc.next_check(state, now=NOW)
        self.assertIsNotNone(check)
        self.assertGreater(check, NOW)


if __name__ == "__main__":
    unittest.main()


class ReopenTests(unittest.TestCase):
    """2026-12-02: yopiq odam qayta ochilishi uchun qachon qayta baholanadi (`check_at`)."""

    def test_time_window_closed_reopens_when_the_window_opens(self):
        """Ertalabki tarif (07:00–12:00), soat 13:00 — ertaga 07:00 da qayta baholanadi."""
        f = facts(allowed_from=time(7, 0), allowed_to=time(12, 0))
        now = datetime(2026, 12, 2, 13, 0)
        ev = rl.evaluate_checkin(f, now=now, today=TODAY, rules=RULES)
        state = acc.state_for(f, ev, now=now, today=TODAY, rules=RULES, has_photo=True, consent=True, enabled=True)
        self.assertEqual((state.state, state.reason), (acc.CLOSED, "time"))
        self.assertEqual(acc.next_check(state, now=now), datetime(2026, 12, 3, 7, 0))

    def test_open_window_ends_at_its_end(self):
        f = facts(allowed_from=time(7, 0), allowed_to=time(12, 0))
        state = state_for(f)                                  # NOW = 10:00
        self.assertEqual(state.state, acc.OPEN)
        self.assertEqual(state.valid_to, datetime(2026, 12, 2, 12, 0))
        self.assertEqual(state.valid_from, datetime(2026, 12, 2, 7, 0))

    def test_overnight_window_ends_tomorrow_morning(self):
        """Tungi tarif (22:00–06:00), soat 23:00 — oyna ertaga 06:00 da tugaydi (bugun emas)."""
        f = facts(allowed_from=time(22, 0), allowed_to=time(6, 0))
        now = datetime(2026, 12, 2, 23, 0)
        ev = rl.evaluate_checkin(f, now=now, today=TODAY, rules=RULES)
        state = acc.state_for(f, ev, now=now, today=TODAY, rules=RULES, has_photo=True, consent=True, enabled=True)
        self.assertEqual(state.state, acc.OPEN)
        self.assertEqual(state.valid_to, datetime(2026, 12, 3, 6, 0))

    def test_long_term_closed_is_rechecked_daily(self):
        """Abonementsiz odam: yangi abonement belgisiz kelsa ham ertaga ochiladi, `face_keep_days` ishlaydi."""
        state = state_for(facts(has_subscription=False))
        self.assertEqual(state.state, acc.CLOSED)
        self.assertEqual(acc.next_check(state, now=NOW), acc.day_start(TODAY + timedelta(days=1)))

    def test_repeat_window_counts_from_the_last_visit(self):
        """Tashriflar tugagan: oyna OXIRGI tashrifdan sanaladi — har hisobda siljimaydi."""
        last = NOW - timedelta(minutes=30)
        f = facts(visits_left=0, last_visit_at=last)
        self.assertEqual(state_for(f).valid_to, last + timedelta(hours=RULES.repeat_visit_hours))

    def test_same_moment_ignores_drift_in_the_past_and_far_future(self):
        self.assertTrue(acc.same_moment(NOW - timedelta(minutes=1), NOW - timedelta(minutes=9), now=NOW))
        self.assertTrue(acc.same_moment(NOW + timedelta(days=3650), NOW + timedelta(days=3651), now=NOW))
        self.assertFalse(acc.same_moment(NOW + timedelta(days=5), NOW + timedelta(days=6), now=NOW))
        self.assertFalse(acc.same_moment(None, NOW, now=NOW))
