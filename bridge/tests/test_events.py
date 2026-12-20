"""Hodisalar oqimi: navbatga yozish, tarixni to'ldirish, serverga yetkazish (K27–K31)."""
from __future__ import annotations

import httpx
import pytest

from fake_terminal import FakeTerminal, event
from mxbridge.config import Settings
from mxbridge.events import EventPump, EventSender, normalize_time
from mxbridge.server import BridgeClient
from mxbridge.store import EventStore


def make_sender(tmp_path, server) -> tuple[EventSender, EventStore]:
    settings = Settings(server_url="https://test.local", work_key="mxfb_live_ok")
    client = BridgeClient(settings)
    client._http = httpx.Client(base_url=settings.server_url, transport=server.transport(), timeout=5)
    store = EventStore(tmp_path / "e.db")
    return EventSender(store, client), store


# --------------------------------------------------------------------------- oqim → navbat


def test_pump_stores_only_relevant_events(tmp_path):
    store = EventStore(tmp_path / "e.db")
    terminal = FakeTerminal(events=[
        event(1, "mx10"),                      # yuz bilan o'tdi — kerak
        event(2, "", minor=76),                # notanish yuz — kerak (STRANGER)
        event(3, "director"),                  # begona yozuv — kerak emas
        event(4, "mx10", major=1, minor=1),    # xizmat hodisasi — kerak emas
        event(5, "mx10", minor=6),             # rad etilgan — kerak
    ])
    pump = EventPump(terminal, store, "IN")
    for item in terminal.events:
        pump.enqueue(item)
    assert [e.serial_no for e in store.batch()] == ["1", "2", "5"]
    store.close()


def test_pump_marks_direction(tmp_path):
    store = EventStore(tmp_path / "e.db")
    pump = EventPump(FakeTerminal(), store, "OUT")
    pump.enqueue(event(9, "mx5"))
    assert store.batch()[0].payload["direction"] == "OUT"
    store.close()


def test_backfill_uses_the_saved_cursor(tmp_path):
    """K30 — ko'prik o'chiq bo'lgan vaqt: oxirgi TASDIQLANGAN serialNo dan keyingilar olinadi."""
    store = EventStore(tmp_path / "e.db")
    store.ack("DS-K1T343EFWX0001", ["10"])                 # 10 gacha hammasi serverda
    terminal = FakeTerminal(events=[event(n, "mx1") for n in range(1, 16)])
    pump = EventPump(terminal, store, "IN")
    assert pump.backfill() == 5                            # 11..15
    assert [e.serial_no for e in store.batch()] == ["11", "12", "13", "14", "15"]
    store.close()


def test_backfill_without_cursor_reads_everything(tmp_path):
    store = EventStore(tmp_path / "e.db")
    terminal = FakeTerminal(events=[event(n, "mx1") for n in range(1, 4)])
    assert EventPump(terminal, store).backfill() == 3
    store.close()


def test_backfill_does_not_duplicate(tmp_path):
    store = EventStore(tmp_path / "e.db")
    terminal = FakeTerminal(events=[event(1, "mx1")])
    pump = EventPump(terminal, store)
    pump.backfill()
    pump.backfill()
    assert store.count() == 1
    store.close()


def test_normalize_time_keeps_good_and_fills_bad():
    assert normalize_time("2026-12-02T10:00:00+05:00").startswith("2026-12-02T10:00:00")
    assert normalize_time("")                              # bo'sh — hozirgi vaqt (hodisa yo'qolmasin)
    assert normalize_time("buzuq") == "buzuq"              # notanish shakl o'zgartirilmaydi


# --------------------------------------------------------------------------- serverga yetkazish


def test_sender_pushes_and_clears_the_queue(tmp_path, fake_server):
    sender, store = make_sender(tmp_path, fake_server)
    store.push("DS-1", "1", "2026-12-02T10:00:00", {"kind": "FACE_OK", "employee_no": "mx1"})
    store.push("DS-1", "2", "2026-12-02T10:01:00", {"kind": "FACE_OK", "employee_no": "mx2"})
    assert sender.send_once() == 2
    assert store.count() == 0
    assert store.cursor("DS-1") == "2"
    assert [e["serial_no"] for e in fake_server.events] == ["1", "2"]
    store.close()


def test_sender_keeps_events_when_the_server_is_unreachable(tmp_path, fake_server):
    """K29 — server «qabul qildi» demaguncha navbatdan o'chirilmaydi."""
    sender, store = make_sender(tmp_path, fake_server)
    store.push("DS-1", "1", "t", {"kind": "FACE_OK"})

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("tarmoq yo'q", request=request)

    sender.client._http = httpx.Client(base_url="https://test.local",
                                       transport=httpx.MockTransport(boom), timeout=5)
    assert sender.send_once() == 0
    assert store.count() == 1                              # hodisa yo'qolmadi
    assert store.batch()[0].tries == 1
    store.close()


def test_sender_respects_retry_window(tmp_path, fake_server):
    sender, store = make_sender(tmp_path, fake_server)
    store.push("DS-1", "1", "t", {})

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("yo'q", request=request)

    sender.client._http = httpx.Client(base_url="https://test.local",
                                       transport=httpx.MockTransport(boom), timeout=5)
    sender.send_once()
    # oraliq ichida qayta urinmaydi (server yuklanmasin)
    assert sender.send_once() == 0
    store.close()


def test_sender_partial_accept_keeps_the_rest(tmp_path, fake_server):
    """Server hammasini qabul qilmasa — qolgani navbatda qoladi."""
    sender, store = make_sender(tmp_path, fake_server)
    store.push("DS-1", "1", "t", {"kind": "FACE_OK"})
    store.push("DS-1", "2", "t", {"kind": "FACE_OK"})

    def partial(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"accepted": ["1"]})

    sender.client._http = httpx.Client(base_url="https://test.local",
                                       transport=httpx.MockTransport(partial), timeout=5)
    assert sender.send_once() == 1
    assert [e.serial_no for e in store.batch()] == ["2"]
    assert store.cursor("DS-1") == "1"
    store.close()


def test_empty_queue_does_nothing(tmp_path, fake_server):
    sender, store = make_sender(tmp_path, fake_server)
    assert sender.send_once() == 0
    assert fake_server.events == []
    store.close()
