"""Terminaldagi odamlar ↔ sayt ro'yxati — sof solishtirish qoidasi (bazasiz). `apps/fitness/roster.py`.

Har farq turi: qo'lda qo'shilgan, saytda yozuvi yo'q `mx…`, sayt olib tashlagan-u terminalda qolgan, terminalda
bo'lishi kerak-u yo'q, muddat farqi, yopiq bo'lishi kerak-u terminalda ochiq (xavfli), hali yetkazilmagan.
"""
from __future__ import annotations

import unittest
from datetime import datetime, timedelta

from apps.fitness import roster as fr

NOW = datetime(2026, 12, 3, 15, 0)
END = datetime(2026, 12, 31, 23, 59, 59)


def row(no: int, state=fr.OPEN, valid_to=END, applied=True, name=None):
    return fr.SiteRow(employee_no=f"mx{no}", customer_id=no, name=name or f"A'zo {no}", state=state,
                      valid_to=valid_to, applied=applied)


def on_terminal(number: str, end="2026-12-31T23:59:59", **extra):
    return {"employee_no": number, "name": extra.pop("name", f"T {number}"), "end": end, "faces": 1,
            "fingerprints": 0, "cards": 0, "has_face": True, **extra}


class CompareTests(unittest.TestCase):
    def test_everything_matches(self):
        out = fr.compare([row(1), row(2, state=fr.CLOSED, valid_to=NOW - timedelta(days=1))],
                         [on_terminal("mx1"), on_terminal("mx2", end="2020-01-02T00:00:00")], now=NOW)
        self.assertEqual((out["matched"], out["extra"], out["missing"], out["mismatch"]), (2, [], [], []))
        self.assertEqual(out["on_terminal"], 2)

    def test_manual_unknown_and_left_behind_people_are_extra(self):
        site = [row(5, state=fr.ABSENT, valid_to=None)]
        out = fr.compare(site, [on_terminal("1", name="Dilshodjon"), on_terminal("mx77"), on_terminal("mx5")], now=NOW)
        kinds = {p["employee_no"]: p["kind"] for p in out["extra"]}
        self.assertEqual(kinds, {"1": "manual", "mx77": "unknown_member", "mx5": "should_be_removed"})
        self.assertEqual(out["extra"][0]["kind"], "should_be_removed")         # eng muhimi tepada
        manual = next(p for p in out["extra"] if p["kind"] == "manual")
        self.assertEqual((manual["name"], manual["customer_id"], manual["has_face"]), ("Dilshodjon", None, True))

    def test_delivered_but_missing_on_terminal(self):
        out = fr.compare([row(1), row(2, applied=False)], [], now=NOW)
        self.assertEqual([p["employee_no"] for p in out["missing"]], ["mx1"])
        self.assertEqual([p["employee_no"] for p in out["pending"]], ["mx2"])   # hali yetkazilmagan — farq emas

    def test_end_differs_and_closed_person_still_open(self):
        site = [row(1), row(2, state=fr.CLOSED, valid_to=NOW - timedelta(minutes=1)), row(3)]
        terminal = [on_terminal("mx1", end="2027-01-31T23:59:59"),       # muddat boshqacha
                    on_terminal("mx2", end="2026-12-31T23:59:59"),       # yopiq bo'lishi kerak edi — ochiq!
                    on_terminal("mx3", end="2026-12-31T23:58:30")]       # 2 daqiqa ichida — farq emas
        out = fr.compare(site, terminal, now=NOW)
        self.assertEqual([(p["employee_no"], p["kind"]) for p in out["mismatch"]],
                         [("mx2", "not_closed"), ("mx1", "end_differs")])
        self.assertEqual(out["matched"], 1)

    def test_terminal_time_with_offset_is_understood(self):
        local = datetime.now().astimezone()
        end = END.replace(tzinfo=local.tzinfo)
        out = fr.compare([row(1)], [on_terminal("mx1", end=end.isoformat())], now=NOW)
        self.assertEqual(out["matched"], 1)

    def test_labels(self):
        self.assertEqual(fr.reason_label(None), "Kira oladi")
        self.assertEqual(fr.reason_label("visits"), "Tashriflar tugagan")
        self.assertEqual(fr.reason_label("inside"), "Zalda — chiqishi uchun ochiq")
        self.assertEqual(fr.reason_label("noma'lum"), "noma'lum")
        self.assertTrue(fr.is_member_number("mx15") and not fr.is_member_number("1") and not fr.is_member_number("mxA"))


if __name__ == "__main__":
    unittest.main()
