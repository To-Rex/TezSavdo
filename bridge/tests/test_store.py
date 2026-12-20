"""Hodisalar navbati: takror, tasdiq, kursor, qayta ishga tushish (K29–K31).

Diskka yozilgani tekshiriladi — ko'prik o'chib yonganda yo'qolmasligi kerak.
"""
from __future__ import annotations

from mxbridge.store import EventStore


def test_event_survives_restart(tmp_path):
    path = tmp_path / "events.db"
    store = EventStore(path)
    assert store.push("DS-1", "10", "2026-12-02T10:00:00", {"kind": "FACE_OK"})
    store.close()

    reopened = EventStore(path)                        # ko'prik o'chib yondi
    batch = reopened.batch()
    assert [(e.serial_no, e.happened_at) for e in batch] == [("10", "2026-12-02T10:00:00")]
    reopened.close()


def test_duplicate_event_is_not_stored_twice(tmp_path):
    store = EventStore(tmp_path / "e.db")
    assert store.push("DS-1", "10", "t", {"k": 1}) is True
    assert store.push("DS-1", "10", "t", {"k": 1}) is False       # K31 — takror
    assert store.count() == 1
    store.close()


def test_same_serial_on_another_terminal_is_a_different_event(tmp_path):
    store = EventStore(tmp_path / "e.db")
    store.push("DS-1", "10", "t", {})
    store.push("DS-2", "10", "t", {})
    assert store.count() == 2
    store.close()


def test_ack_removes_only_confirmed_and_advances_cursor(tmp_path):
    store = EventStore(tmp_path / "e.db")
    for serial in ("10", "11", "12"):
        store.push("DS-1", serial, "t", {})
    store.ack("DS-1", ["10", "11"])
    assert [e.serial_no for e in store.batch()] == ["12"]
    assert store.cursor("DS-1") == "11"
    store.close()


def test_cursor_never_goes_backwards(tmp_path):
    store = EventStore(tmp_path / "e.db")
    store.ack("DS-1", ["20"])
    store.ack("DS-1", ["15"])                        # eski hodisa kechikib tasdiqlandi
    assert store.cursor("DS-1") == "20"
    store.close()


def test_batch_is_capped_at_200(tmp_path):
    """B20 — bir so'rovda ko'pi bilan 200 ta."""
    store = EventStore(tmp_path / "e.db")
    for serial in range(250):
        store.push("DS-1", str(serial), "t", {})
    assert len(store.batch()) == 200
    assert len(store.batch(limit=10)) == 10
    store.close()


def test_tries_counter_grows(tmp_path):
    store = EventStore(tmp_path / "e.db")
    store.push("DS-1", "1", "t", {})
    batch = store.batch()
    store.bump([e.id for e in batch])
    store.bump([e.id for e in store.batch()])
    assert store.batch()[0].tries == 2
    store.close()
