"""Fitnes xavfsizlik va biznes-qoidalari — topilgan yetti jiddiy xatoning qaytmasligi.

    uv run python -m unittest tests.test_fitness_safety -v

Har bir test aynan bitta xatoni qo'riqlaydi (2026-12-01 da topilgan):
  1. Direktor PIN kodda qotib qolgan, matnda ochiq → endi sozlamada xesh + urinish chegarasi
  2. 0 so'm to'lovda qarz yo'qoladi → endi DEBT qatori har doim
  3–4. Chegirma tasdig'i (rad etish / o'z so'rovini tasdiqlash) — tasdiqlash butunlay olib tashlangan (2026-12-04),
       qoidalari `tests/test_fitness_approvals.py` da
  5. Muzlatish tugamaydi + kelajak sanada bloklaydi → endi to'g'ri holat
  6. Qaytarishda qarz qaytmaydi — tasdiq orqali qaytarish yo'li olib tashlangan (storno — `cancel_sale`)
  7. Bekor qilingan abonement FROZEN da qoladi → CANCELLED ustun
"""
import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal

from apps.fitness import safety

TODAY = date(2026, 12, 1)
NOW = datetime(2026, 12, 1, 10, 0)


class PinTests(unittest.TestCase):
    """Xato 1 — PIN kodda qotib qolgan, matnda ochiq."""

    def test_pin_is_hashed_never_stored_plain(self):
        stored = safety.hash_pin("1357")
        self.assertTrue(stored.startswith("pbkdf2_sha256$"))
        # PIN o'zi hech bir qismda yo'q (tasodifiy hex ichida «1357» uchrab qolishi — PIN emas: avval ~0,15% yiqilardi)
        self.assertNotIn("1357", stored.split("$"), "PIN matni xeshda ko'rinmaydi")
        self.assertEqual(len(stored.split("$")), 4)
        self.assertTrue(safety.verify_pin("1357", stored))
        self.assertFalse(safety.verify_pin("1234", stored))
        # ikki marta xeshlansa — har xil salt, ikkalasi ham to'g'ri
        other = safety.hash_pin("1357")
        self.assertNotEqual(stored, other)
        self.assertTrue(safety.verify_pin("1357", other))

    def test_no_pin_set_means_override_is_closed(self):
        """PIN o'rnatilmagan → hech qachon `True` (avvalgi kodda `1234` doim ishlardi)."""
        for stored in (None, "", "buzilgan-xesh", "sha256$x$y$z"):
            self.assertFalse(safety.verify_pin("1234", stored), stored)
            self.assertFalse(safety.verify_pin("", stored), stored)

    def test_pin_validation(self):
        self.assertIsNone(safety.validate_pin("1234"))
        self.assertIsNone(safety.validate_pin("123456789012"))
        self.assertEqual(safety.validate_pin("abc"), "invalid_pin")
        self.assertEqual(safety.validate_pin("12"), "invalid_pin")
        self.assertEqual(safety.validate_pin("1234567890123"), "invalid_pin")
        self.assertEqual(safety.validate_pin("0000"), "weak_pin", "hammasi nol — zaif")

    def test_five_failures_lock_for_fifteen_minutes(self):
        state = safety.PinState()
        for _ in range(4):
            state = safety.after_pin_attempt(state, False, NOW)
            self.assertFalse(safety.pin_locked(state, NOW))
        state = safety.after_pin_attempt(state, False, NOW)
        self.assertTrue(safety.pin_locked(state, NOW), "5-xatodan keyin qulf")
        self.assertFalse(safety.pin_locked(state, NOW + timedelta(minutes=16)), "15 daqiqadan keyin ochiladi")

    def test_success_resets_the_counter(self):
        state = safety.PinState(fails=4, locked_until=None)
        state = safety.after_pin_attempt(state, True, NOW)
        self.assertEqual((state.fails, state.locked_until), (0, None))

    def test_no_hardcoded_pin_in_the_code(self):
        """Kodda `1234` yoki PIN matni qotib qolmasin (izoh/testdan tashqari)."""
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        for rel in ("apps/retail_admin/fitness_pages.py", "apps/fitness/service.py"):
            text = (root / rel).read_text()
            self.assertNotIn('!= "1234"', text, rel)
            self.assertNotIn("override uchun 1234", text, rel)
        template = (root / "templates/retail_admin/fitness/checkin.html").read_text()
        self.assertNotIn('placeholder="1234"', template)


class ZeroPaymentTests(unittest.TestCase):
    """Xato 2 — 0 so'm to'lovda qarz yo'qoladi."""

    def test_zero_payment_still_becomes_debt(self):
        splits = safety.subscription_lines(total_price=Decimal("450000"), paid_now=Decimal("0"))
        self.assertEqual(splits.paid, Decimal("0"))
        self.assertEqual(splits.debt, Decimal("450000"), "to'liq qarz DEBT qatoriga tushadi")
        self.assertEqual(splits.total, Decimal("450000"))

    def test_partial_payment_splits_between_method_and_debt(self):
        splits = safety.subscription_lines(total_price=Decimal("450000"), paid_now=Decimal("200000"),
                                           method="terminal")
        self.assertEqual((splits.cash, splits.card, splits.debt), (Decimal("0"), Decimal("200000"), Decimal("250000")))

    def test_overpayment_is_clamped(self):
        splits = safety.subscription_lines(total_price=Decimal("450000"), paid_now=Decimal("999999"))
        self.assertEqual(splits.paid, Decimal("450000"))
        self.assertEqual(splits.debt, Decimal("0"))


class FreezeTests(unittest.TestCase):
    """Xato 5 — muzlatish tugamaydi; kelajak sanada bloklaydi."""

    def test_active_freeze_blocks(self):
        state = safety.freeze_state([(TODAY - timedelta(days=1), TODAY + timedelta(days=3), None)], TODAY)
        self.assertTrue(state.active)

    def test_expired_freeze_releases_the_member(self):
        """Avvalgi xato: `end_date` o'tgan bo'lsa ham `FROZEN` qolib, a'zo kira olmasdi."""
        state = safety.freeze_state([(TODAY - timedelta(days=10), TODAY - timedelta(days=2), None)], TODAY)
        self.assertFalse(state.active, "tugagan muzlatish bloklamaydi")
        self.assertTrue(state.expired)

    def test_future_freeze_does_not_block_today(self):
        """Avvalgi xato: kelajak sanaga muzlatish BUGUNDAN bloklardi."""
        state = safety.freeze_state([(TODAY + timedelta(days=5), TODAY + timedelta(days=10), None)], TODAY)
        self.assertFalse(state.active)
        self.assertTrue(state.upcoming)

    def test_ended_freeze_releases(self):
        state = safety.freeze_state([(TODAY - timedelta(days=1), TODAY + timedelta(days=3), datetime.now())], TODAY)
        self.assertFalse(state.active)

    def test_one_active_among_many(self):
        state = safety.freeze_state([
            (TODAY - timedelta(days=20), TODAY - timedelta(days=15), None),   # o'tgan
            (TODAY - timedelta(days=1), TODAY + timedelta(days=2), None),     # faol
        ], TODAY)
        self.assertTrue(state.active)

    def test_no_freezes_means_not_active(self):
        self.assertFalse(safety.freeze_state([], TODAY).active)


class StatusPriorityTests(unittest.TestCase):
    """Xato 7 — bekor qilingan abonement `frozen`/`active` bo'lib qoladi."""

    def test_cancelled_always_wins(self):
        self.assertEqual(safety.next_status(
            current="cancelled", frozen_active=True,
            start_date=TODAY, end_date=TODAY + timedelta(days=30), visits_left=5, today=TODAY,
        ), "cancelled")

    def test_full_priority_chain(self):
        base = dict(frozen_active=False, start_date=TODAY,
                    end_date=TODAY + timedelta(days=30), visits_left=None, today=TODAY)
        self.assertEqual(safety.next_status(current="active", **base), "active")
        self.assertEqual(safety.next_status(current="active", **{**base, "frozen_active": True}), "frozen")
        self.assertEqual(safety.next_status(current="active", **{**base, "visits_left": 0}), "exhausted")
        self.assertEqual(safety.next_status(
            current="active", **{**base, "end_date": TODAY - timedelta(days=1)}), "expired")


class ServiceIntegrationTests(unittest.TestCase):
    """`refresh_status` — xato 5 va 7 ni birga qo'riqlaydi (bazasiz, obyekt bilan)."""

    def _sub(self, status, start=TODAY - timedelta(days=5), end=TODAY + timedelta(days=25), visits=None):
        class S:
            pass

        s = S()
        s.status = type("E", (), {"value": status})()
        s.awaiting_discount_approval = True     # eski belgi — endi hisobga olinmaydi
        s.start_date = start
        s.end_date = end
        s.visits_left = visits
        return s

    def test_cancelled_is_never_revived(self):
        from apps.fitness.models import SubscriptionStatus
        from apps.fitness.service import refresh_status

        s = self._sub("CANCELLED")
        s.status = SubscriptionStatus.CANCELLED
        self.assertEqual(refresh_status(s, TODAY, frozen_active=False), "cancelled")
        self.assertEqual(s.status, SubscriptionStatus.CANCELLED)

    def test_expired_freeze_returns_to_active(self):
        from apps.fitness.models import SubscriptionStatus
        from apps.fitness.service import refresh_status

        s = self._sub("FROZEN")
        s.status = SubscriptionStatus.FROZEN
        self.assertEqual(refresh_status(s, TODAY, frozen_active=False), "active",
                         "muzlatish tugagan — abonement yana faol")
        self.assertEqual(s.status, SubscriptionStatus.ACTIVE)

    def test_active_freeze_stays_frozen(self):
        from apps.fitness.models import SubscriptionStatus
        from apps.fitness.service import refresh_status

        s = self._sub("FROZEN")
        s.status = SubscriptionStatus.FROZEN
        self.assertEqual(refresh_status(s, TODAY, frozen_active=True), "frozen")


if __name__ == "__main__":
    unittest.main()
