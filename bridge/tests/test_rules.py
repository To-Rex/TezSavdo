"""Sof qoidalar: xodim raqami, versiya, ish tartibi, yiqilish oraliqi, hodisa tasnifi.

Bazasiz, tarmoqsiz — tez.
"""
from __future__ import annotations

import pytest

from mxbridge.config import EMPLOYEE_PREFIX, employee_no, is_ours
from mxbridge.events import classify, enrich
from mxbridge.service import CRASH_DELAYS, crash_delay, prune_crashes
from mxbridge.sync import customer_id_of, parse_time, sort_jobs
from mxbridge.update import is_newer


# --------------------------------------------------------------------------- xodim raqami (Q5)


def test_employee_number_round_trip():
    assert employee_no(1532) == "mx1532"
    assert customer_id_of("mx1532") == 1532
    assert employee_no(1) == EMPLOYEE_PREFIX + "1"


@pytest.mark.parametrize("value,ours", [
    ("mx1532", True), ("mx1", True), ("mx0", True),
    ("1532", False), ("MX1532", False), ("mx", False), ("mxabc", False),
    ("mx1532x", False), ("", False), ("admin", False), ("mx-1", False),
])
def test_only_prefixed_numeric_records_are_ours(value, ours):
    """Ko'prik faqat o'zi qo'shgan yozuvlarga tegadi — direktor / farrosh o'chib ketmasin (Q5)."""
    assert is_ours(value) is ours


def test_customer_id_rejects_foreign_records():
    assert customer_id_of("mx1532") == 1532
    assert customer_id_of("1532") is None
    assert customer_id_of("admin") is None


# --------------------------------------------------------------------------- ish tartibi (K22)


def test_jobs_run_delete_then_close_then_upsert():
    jobs = [
        {"type": "UPSERT", "employee_no": "mx3", "rev": 5},
        {"type": "DELETE", "employee_no": "mx1", "rev": 1},
        {"type": "CLOSE", "employee_no": "mx2", "rev": 3},
    ]
    assert [j["employee_no"] for j in sort_jobs(jobs)] == ["mx1", "mx2", "mx3"]


def test_same_type_jobs_keep_rev_order():
    jobs = [{"type": "UPSERT", "employee_no": "mx2", "rev": 9},
            {"type": "UPSERT", "employee_no": "mx1", "rev": 2}]
    assert [j["rev"] for j in sort_jobs(jobs)] == [2, 9]


def test_unknown_job_type_runs_last():
    jobs = [{"type": "WEIRD", "rev": 1}, {"type": "UPSERT", "rev": 5}]
    assert sort_jobs(jobs)[0]["type"] == "UPSERT"


def test_parse_time_accepts_iso_and_rejects_junk():
    assert parse_time("2026-12-02T10:00:00") is not None
    assert parse_time("2026-12-02T10:00:00+05:00") is not None
    assert parse_time("bor") is None
    assert parse_time(None) is None
    assert parse_time("") is None


# --------------------------------------------------------------------------- hodisa tasnifi (K28)


def test_face_verified_for_our_member():
    """Hikvision: `minor 75` (0x4b) — yuz bilan o'tdi."""
    assert classify({"major": 5, "minor": 75, "employeeNoString": "mx1532"}) == "FACE_OK"


def test_card_pass_is_card_unless_the_mode_says_face():
    assert classify({"major": 5, "minor": 1, "employeeNoString": "mx1532"}) == "CARD_OK"
    assert classify({"major": 5, "minor": 1, "employeeNoString": "mx1532",
                     "currentVerifyMode": "cardOrFace"}) == "FACE_OK"


def test_face_mismatch_is_denied():
    assert classify({"major": 5, "minor": 76, "employeeNoString": "mx7"}) == "FACE_DENIED"
    assert classify({"major": 5, "minor": 76, "employeeNoString": "director"}) is None


def test_foreign_record_is_ignored():
    """Terminalga qo'lda qo'shilgan xodim — bizning hodisa emas (Q5)."""
    assert classify({"major": 5, "minor": 75, "employeeNoString": "director"}) is None


def test_stranger_is_reported():
    assert classify({"major": 5, "minor": 1, "employeeNoString": ""}) == "STRANGER"
    assert classify({"major": 5, "minor": 6, "employeeNoString": ""}) == "STRANGER"


def test_denied_with_employee_number():
    assert classify({"major": 5, "minor": 6, "employeeNoString": "mx15"}) == "FACE_DENIED"


def test_service_events_are_dropped():
    assert classify({"major": 2, "minor": 1}) is None
    assert classify({"major": 1, "minor": 1}) is None


def test_enrich_adds_direction_and_drops_noise():
    item = enrich({"major": 5, "minor": 75, "employeeNoString": "mx9", "serialNo": "77",
                   "time": "2026-12-02T10:00:00"}, "OUT")
    assert item["kind"] == "FACE_OK"
    assert item["direction"] == "OUT"
    assert item["serial_no"] == "77"
    assert item["employee_no"] == "mx9"
    assert enrich({"major": 1, "minor": 1}) is None


# --------------------------------------------------------------------------- yiqilish oraliqi (K2)


def test_crash_delay_grows_and_never_stops():
    assert crash_delay(1) == CRASH_DELAYS[0]
    assert crash_delay(2) == CRASH_DELAYS[1]
    assert crash_delay(3) == CRASH_DELAYS[2]
    assert crash_delay(10) == CRASH_DELAYS[-1]        # to'xtamaydi — oxirgi oraliqda davom etadi
    assert all(d > 0 for d in (crash_delay(n) for n in range(1, 20)))


def test_old_crashes_are_forgotten_after_a_healthy_run():
    now = 10_000.0
    assert prune_crashes([now - 100, now - 900], now=now) == [now - 100]
    assert prune_crashes([now - 5000], now=now) == []


# --------------------------------------------------------------------------- yangilanish (K32)


@pytest.mark.parametrize("remote,local,newer", [
    ("0.2.0", "0.1.0", True),
    ("0.10.0", "0.9.9", True),        # satr bo'yicha emas!
    ("1.0.0", "0.99.99", True),
    ("0.1.0", "0.1.0", False),
    ("0.0.9", "0.1.0", False),
    ("", "0.1.0", False),
])
def test_version_comparison_is_numeric(remote, local, newer):
    assert is_newer(remote, local) is newer
