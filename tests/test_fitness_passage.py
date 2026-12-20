"""«Kirish va chiqish» — bitta terminal ikkala tomonga. SOF qoidalar (bazasiz).

Egasining talabi (2026-12-03): zalda bitta terminal; odam kirganda ham, chiqqanda ham unga qaraydi.
Terminal yo'nalishni bilmaydi (haqiqiy DS-K1T343EFWX: hodisada faqat `cardReaderNo: 1`) — server a'zoning
oxirgi tashrifidan aniqlaydi. Bu fayl qoidaning har tarmog'ini qo'riqlaydi:

  * kirish / chiqish / kirish va chiqishdagi takroriy skaner;
  * chiqishda skaner qilinmagan eski tashrif keyingi kirishni «chiqish» qilib yubormaydi;
  * yarim tundan o'tgan mashg'ulot (24 soatlik zal) — chiqish baribir chiqish;
  * zaldagi odam abonementi tugasa ham shu terminaldan chiqa oladi (`access.exit_open`).
"""
from __future__ import annotations

import unittest
from datetime import date, datetime, timedelta
from types import SimpleNamespace

from apps.fitness import access as acc
from apps.fitness import passage as ps
from apps.fitness import settings as fs

T0 = datetime(2026, 12, 3, 18, 0)
GAP = timedelta(minutes=1)
STAY = timedelta(hours=3)


def resolve(last, now):
    return ps.resolve(last, now=now, gap=GAP, max_stay=STAY)


class ResolveTests(unittest.TestCase):
    def test_first_pass_is_an_entry(self):
        self.assertEqual(resolve(None, T0), ps.Passage(ps.ENTER, ps.IN))

    def test_pass_while_inside_is_an_exit(self):
        self.assertEqual(resolve(ps.LastVisit(T0), T0 + timedelta(minutes=45)), ps.Passage(ps.EXIT, ps.OUT))

    def test_repeat_scan_at_the_entry_changes_nothing(self):
        out = resolve(ps.LastVisit(T0), T0 + timedelta(seconds=20))
        self.assertEqual((out.action, out.direction, out.reason), (ps.REPEAT, ps.IN, ps.REPEAT_REASON))

    def test_repeat_scan_at_the_exit_is_not_a_new_entry(self):
        out = resolve(ps.LastVisit(T0, T0 + timedelta(minutes=40)), T0 + timedelta(minutes=40, seconds=30))
        self.assertEqual((out.action, out.direction), (ps.REPEAT, ps.OUT))

    def test_coming_back_after_the_gap_is_an_entry(self):
        last = ps.LastVisit(T0, T0 + timedelta(minutes=40))
        self.assertEqual(resolve(last, T0 + timedelta(minutes=42)).action, ps.ENTER)

    def test_forgotten_exit_does_not_flip_the_next_visit(self):
        """Chiqishda skaner qilinmagan — avtomatik chiqish vaqtidan keyin bu yangi kirish."""
        last = ps.LastVisit(T0)
        self.assertTrue(ps.is_stale(last, now=T0 + STAY, max_stay=STAY))
        self.assertEqual(resolve(last, T0 + STAY).action, ps.ENTER)
        self.assertEqual(resolve(last, T0 + timedelta(days=1)).action, ps.ENTER)

    def test_session_past_midnight_still_ends_with_an_exit(self):
        late = datetime(2026, 12, 3, 23, 30)
        self.assertEqual(resolve(ps.LastVisit(late), datetime(2026, 12, 4, 0, 40)).action, ps.EXIT)

    def test_gap_zero_means_every_scan_counts(self):
        out = ps.resolve(ps.LastVisit(T0), now=T0 + timedelta(seconds=5), gap=timedelta(0), max_stay=STAY)
        self.assertEqual(out.action, ps.EXIT)

    def test_denied_attempt_direction(self):
        self.assertEqual(ps.denied_direction(ps.LastVisit(T0), now=T0 + timedelta(minutes=30), max_stay=STAY), ps.OUT)
        self.assertEqual(ps.denied_direction(None, now=T0, max_stay=STAY), ps.IN)

    def test_inside_until_is_the_auto_checkout_moment(self):
        self.assertEqual(ps.inside_until(ps.LastVisit(T0), now=T0 + timedelta(hours=1), max_stay=STAY), T0 + STAY)
        self.assertIsNone(ps.inside_until(ps.LastVisit(T0, T0 + timedelta(hours=1)), now=T0 + timedelta(hours=2),
                                          max_stay=STAY))
        self.assertIsNone(ps.inside_until(None, now=T0, max_stay=STAY))

    def test_directions_are_normalized(self):
        self.assertEqual([ps.normalize_direction(v) for v in ("both", " OUT ", "in", "", None, "x")],
                         ["BOTH", "OUT", "IN", "IN", "IN", "IN"])
        self.assertEqual(ps.normalize_direction("x", "OUT"), "OUT")


class ExitOpenTests(unittest.TestCase):
    """Zalda turgan odam «Kirish va chiqish» terminalidan chiqa olsin."""

    NOW = datetime(2026, 12, 3, 21, 50)
    UNTIL = datetime(2026, 12, 4, 0, 30)

    def test_closed_member_inside_is_opened_until_auto_checkout(self):
        closed = acc.TerminalState(acc.CLOSED, valid_to=self.NOW - timedelta(minutes=1), reason="visits")
        out = acc.exit_open(closed, inside_until=self.UNTIL, now=self.NOW, today=self.NOW.date())
        self.assertEqual((out.state, out.valid_to, out.reason), (acc.OPEN, self.UNTIL, "inside"))
        self.assertLessEqual(out.valid_from, self.NOW)
        self.assertEqual(acc.next_check(out, now=self.NOW), self.UNTIL)        # shu vaqtda qayta hisoblanadi

    def test_open_member_whose_window_ends_soon_is_extended(self):
        """Tarif 22:00 gacha, odam 21:50 da zalda — 22:10 da ham chiqa olsin."""
        open_ = acc.TerminalState(acc.OPEN, valid_from=datetime(2026, 12, 3, 8, 0),
                                  valid_to=datetime(2026, 12, 3, 22, 0), reason="ok")
        out = acc.exit_open(open_, inside_until=self.UNTIL, now=self.NOW, today=self.NOW.date())
        self.assertEqual((out.state, out.valid_from, out.valid_to), (acc.OPEN, open_.valid_from, self.UNTIL))

    def test_longer_access_and_absent_are_left_alone(self):
        long_ = acc.TerminalState(acc.OPEN, valid_to=datetime(2026, 12, 31, 23, 59, 59))
        absent = acc.TerminalState(acc.ABSENT, reason="no_photo")
        for state in (long_, absent):
            self.assertIs(acc.exit_open(state, inside_until=self.UNTIL, now=self.NOW, today=self.NOW.date()), state)

    def test_not_inside_changes_nothing(self):
        closed = acc.TerminalState(acc.CLOSED, reason="expired")
        self.assertIs(acc.exit_open(closed, inside_until=None, now=self.NOW, today=self.NOW.date()), closed)
        self.assertIs(acc.exit_open(closed, inside_until=self.NOW, now=self.NOW, today=self.NOW.date()), closed)


class SettingAndDirectionTests(unittest.TestCase):
    def test_gap_setting_defaults_and_limits(self):
        self.assertEqual(fs.normalize({})["passage_gap_minutes"], 1)
        self.assertEqual(fs.normalize({"passage_gap_minutes": 999})["passage_gap_minutes"], 30)
        self.assertEqual(fs.validate({"passage_gap_minutes": 31}), "invalid_setting")
        self.assertIsNone(fs.validate({"passage_gap_minutes": 0}))
        self.assertNotIn("passage_gap_minutes", fs.from_dict({}).__dict__)  # biznes-qoida emas

    def test_site_combined_direction_wins_over_an_old_bridge(self):
        from apps.fitness.bridge_routes import _direction

        both = SimpleNamespace(direction="BOTH")
        entry = SimpleNamespace(direction="IN")
        self.assertEqual(_direction({"direction": "IN"}, both), "BOTH")      # eski ko'prik — baribir BOTH
        self.assertEqual(_direction({"direction": "BOTH"}, entry), "BOTH")
        # avvalgi xatti-harakat: ko'prik yuborgani, bo'lmasa terminalniki
        self.assertEqual(_direction({"direction": "OUT"}, entry), "OUT")
        self.assertEqual(_direction({}, SimpleNamespace(direction="OUT")), "OUT")
        self.assertEqual(_direction({"direction": "zzz"}, entry), "IN")


if __name__ == "__main__":
    unittest.main()
