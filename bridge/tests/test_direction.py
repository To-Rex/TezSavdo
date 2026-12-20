"""«Kirish va chiqish» — bitta terminal ikkala tomonga (egasining talabi, 2026-12-03).

Terminal yo'nalishni bilmaydi; ko'prik ham aniqlamaydi — hodisa `BOTH` bilan ketadi va kirdimi-chiqdimi
server a'zoning tashrifidan hal qiladi. Ko'prikdagi vazifa: `BOTH` ni yo'qotmaslik (ilgari har noma'lum
qiymat «IN» ga aylanardi) va yo'nalishni saytdan olish (`hello`) — sayt terminal sozlamasining egasi.
"""
from __future__ import annotations

from types import SimpleNamespace

from fake_terminal import FakeTerminal, event
from mxbridge import ui
from mxbridge.config import ConfigStore, Settings, TerminalConfig, normalize_direction
from mxbridge.events import EventPump
from mxbridge.runtime import Bridge
from mxbridge.store import EventStore


def _bridge(tmp_path, direction="IN") -> Bridge:
    store = ConfigStore(tmp_path / "config.json")
    settings = Settings(server_url="https://test.local")
    settings.terminals = [TerminalConfig(serial="DS-1", host="10.0.0.5", username="admin", password="p",
                                         direction=direction)]
    store.save(settings)
    return Bridge(store)


def test_direction_values_are_kept_not_squashed():
    assert [normalize_direction(v) for v in ("BOTH", "both", "OUT", "IN", "", None, "x")] == \
        ["BOTH", "BOTH", "OUT", "IN", "IN", "IN", "IN"]


def test_events_of_a_combined_terminal_go_out_as_both(tmp_path):
    store = EventStore(tmp_path / "e.db")
    try:
        pump = EventPump(FakeTerminal(serial="DS-1"), store, "BOTH")
        assert pump.enqueue(event(7, "mx3"))
        assert store.batch(10)[0].payload["direction"] == "BOTH"
    finally:
        store.close()


def test_site_direction_is_adopted_from_hello(tmp_path):
    bridge = _bridge(tmp_path)
    try:
        pump = EventPump(FakeTerminal(serial="DS-1"), bridge.events, "IN")
        bridge._pumps["DS-1"] = pump
        sent = []
        bridge._on_message(SimpleNamespace(send_text=sent.append),
                           {"type": "hello", "terminals": [{"serial": "DS-1", "direction": "BOTH"},
                                                           {"serial": "DS-404", "direction": "OUT"},
                                                           {"serial": "DS-1"}]})
        assert bridge.settings.terminals[0].direction == "BOTH"
        assert pump.direction == "BOTH"                          # ochiq oqim uzilmaydi, yo'nalishi yangilanadi
        assert ConfigStore(tmp_path / "config.json").load().terminals[0].direction == "BOTH"   # saqlandi
        assert len(bridge.settings.terminals) == 1               # notanish seriya qo'shilmaydi
        assert bridge.adopt_terminals([{"serial": "DS-1", "direction": "BOTH"}]) == 0         # o'zgarish yo'q
        assert bridge.adopt_terminals("buzuq") == 0
    finally:
        bridge.close()


def test_configure_command_keeps_both(tmp_path, monkeypatch):
    bridge = _bridge(tmp_path)
    monkeypatch.setattr("mxbridge.runtime.driver_for",
                        lambda vendor, host, port, user, pwd, serial="": FakeTerminal(serial="DS-1"))
    try:
        reply = bridge.handle_command({"type": "CONFIGURE_TERMINAL", "request_id": "r1",
                                       "payload": {"serial": "DS-1", "host": "10.0.0.5", "direction": "BOTH"}})
        assert reply["ok"], reply
        assert bridge.settings.terminals[0].direction == "BOTH"
        bridge.handle_command({"type": "CONFIGURE_TERMINAL", "request_id": "r2",
                               "payload": {"serial": "DS-1", "host": "10.0.0.5"}})
        assert bridge.settings.terminals[0].direction == "BOTH"   # yo'nalish berilmasa — o'zgarmaydi
    finally:
        bridge.close()


def test_report_carries_the_direction_for_a_new_site_row(tmp_path):
    bridge = _bridge(tmp_path, direction="BOTH")
    try:
        assert bridge.seen_terminals()[0]["direction"] == "BOTH"
    finally:
        bridge.close()


def test_panel_add_form_offers_the_combined_terminal():
    page = (ui.Path(ui.__file__).parent / "ui_page.html").read_text(encoding="utf-8")
    assert '<option value="BOTH">' in page and "Kirish va chiqish" in page
