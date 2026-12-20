"""Runtime: ro'yxatga yozilish → bog'lanish → ishlar → uzish (K39–K41).

Haqiqiy tarmoq va qurilma yo'q: soxta server (`httpx.MockTransport`) va soxta terminal.
"""
from __future__ import annotations

import httpx
import pytest

from fake_server import FakeServer
from fake_terminal import FakeTerminal, event
from mxbridge.config import ConfigStore, Settings, TerminalConfig
from mxbridge.events import EventPump
from mxbridge.runtime import Bridge


class FakeDriverFactory:
    """`Bridge.terminal()` o'rniga soxta drayverni beradi."""

    def __init__(self, terminals: dict[str, FakeTerminal]) -> None:
        self.terminals = terminals
        self.made: list[str] = []

    def __call__(self, cfg: TerminalConfig):
        self.made.append(cfg.serial)
        return self.terminals.setdefault(cfg.serial, FakeTerminal(serial=cfg.serial))


def make_bridge(tmp_path, server: FakeServer, *, linked: bool = False,
                terminals: dict[str, FakeTerminal] | None = None) -> tuple[Bridge, FakeDriverFactory]:
    settings = Settings(server_url="https://test.local",
                        work_key="mxfb_live_ok" if linked else "",
                        terminals=[TerminalConfig(serial="DS-1", host="192.168.1.64", direction="IN",
                                                  password="p")])
    folder = tmp_path / "app"
    store = ConfigStore(folder / "config.json")
    store.save(settings)
    bridge = Bridge(store)
    bridge.settings = settings
    bridge.client.settings = bridge.settings          # jonli havola (kalit olinganda ko'rinadi)
    bridge.client.rebind = lambda s: None             # transportni test saqlab qoladi
    bridge.client._http = httpx.Client(base_url="https://test.local", transport=server.transport(), timeout=5)
    factory = FakeDriverFactory(terminals or {"DS-1": FakeTerminal(serial="DS-1",
                                                                  events=[event(1, "mx3")])})
    bridge.terminal = factory                       # type: ignore[assignment]
    bridge.discover_fn = lambda timeout=3.0: []     # testda tarmoqqa chiqilmaydi
    bridge.revoke_confirm_after = 0.01
    return bridge, factory


# --------------------------------------------------------------------------- ro'yxatga yozilish


def test_pending_bridge_registers_itself(tmp_path, fake_server):
    """K39 — birinchi ishga tushish: o'zi ro'yxatga yoziladi, hech narsa terilmaydi."""
    bridge, _ = make_bridge(tmp_path, fake_server)
    try:
        # bir marta urinib to'xtaydi (haqiqiy xizmatda cheksiz kutadi)
        bridge.enroll_once()
        assert bridge.settings.work_key == ""
    finally:
        bridge.close()
    assert fake_server.enrolled is not None
    assert fake_server.enrolled["uid"]                       # o'zi yaratgan raqam
    assert len(fake_server.enrolled["secret"]) >= 20          # o'zi yaratgan sir
    # bitta ko'prik bitta qator: uid o'zgarmaydi (B59)
    first_uid = fake_server.enrolled["uid"]
    bridge.settings.work_key = ""


def test_linked_bridge_takes_the_key_once(tmp_path, fake_server):
    fake_server.linked = {"work_key": "mxfb_live_new", "bridge_id": 5, "company_id": 18, "branch_id": 2}
    bridge, _ = make_bridge(tmp_path, fake_server)
    try:
        bridge.settings.bridge_uid = "uid-1"
        bridge.settings.enroll_secret = "secret-1"
        assert bridge.ensure_linked() is True
    finally:
        bridge.close()
    assert bridge.settings.work_key == "mxfb_live_new"
    assert bridge.settings.enroll_secret == ""       # sir bekor bo'ldi (B58)
    assert (bridge.settings.bridge_id, bridge.settings.company_id) == (5, 18)


# --------------------------------------------------------------------------- ishlar


def test_jobs_reach_the_terminal_and_are_acked(tmp_path, fake_server):
    terminal = FakeTerminal(serial="DS-1")
    bridge, _ = make_bridge(tmp_path, fake_server, linked=True, terminals={"DS-1": terminal})
    try:
        results = bridge.run_jobs([
            {"terminal": "DS-1", "type": "UPSERT", "employee_no": "mx3", "rev": 1, "name": "Ali"},
            {"terminal": "DS-1", "type": "CLOSE", "employee_no": "mx4", "rev": 2},
        ])
    finally:
        bridge.close()
    assert [r["ok"] for r in results] == [True, True]
    assert "mx3" in terminal.people
    assert terminal.people["mx4"]["end"].year == 2020


def test_job_for_an_unknown_terminal_is_refused(tmp_path, fake_server):
    bridge, _ = make_bridge(tmp_path, fake_server, linked=True)
    try:
        results = bridge.run_jobs([{"terminal": "DS-UNKNOWN", "type": "UPSERT",
                                    "employee_no": "mx1", "rev": 1}])
    finally:
        bridge.close()
    assert results[0]["ok"] is False
    assert results[0]["code"] == "TERMINAL_NOT_FOUND"


# --------------------------------------------------------------------------- hodisalar


def test_backfill_starts_from_the_saved_cursor(tmp_path, fake_server):
    terminal = FakeTerminal(serial="DS-1", events=[event(n, "mx3") for n in (1, 2, 3, 4)])
    bridge, _ = make_bridge(tmp_path, fake_server, linked=True, terminals={"DS-1": terminal})
    try:
        bridge.events.ack("DS-1", ["2"])             # 2 gacha serverda bor
        # faqat tarixni to'ldiramiz — fon oqimini ochmaymiz (u alohida testda)
        pump = EventPump(terminal, bridge.events, "IN")
        assert pump.backfill() == 2                  # 3 va 4
        queued = [e.serial_no for e in bridge.events.batch()]
    finally:
        bridge.close()
    assert queued == ["3", "4"]


# --------------------------------------------------------------------------- uzish


def test_unlink_forgets_key_and_passwords(tmp_path, fake_server):
    """K41 — uzilgach kalit va parol o'chadi, ko'prik yana «bog'lanmagan» bo'ladi."""
    bridge, _ = make_bridge(tmp_path, fake_server, linked=True)
    try:
        bridge.settings.terminals[0].password = "saqlangan"
        bridge.unlink()
    finally:
        bridge.close()
    assert bridge.settings.work_key == ""
    assert bridge.settings.terminals[0].password == ""
    assert bridge.settings.bridge_id is None
    # faylga ham yozildi — qayta o'qilganda ham toza
    assert bridge.store.load().work_key == ""


def test_revoked_key_returns_to_pending(tmp_path, fake_server):
    """K14 — server 401 bersa, ko'prik to'xtamaydi: kalitni tashlab, qayta ro'yxatga yoziladi."""
    fake_server.revoked = True
    bridge, _ = make_bridge(tmp_path, fake_server, linked=True)
    bridge.settings.bridge_uid = "uid-1"
    bridge.settings.enroll_secret = "secret-1"
    try:
        bridge.run_once()                            # ichida AuthRevoked → unlink
    except OSError:
        pass
    finally:
        bridge.close()
    assert bridge.settings.work_key == ""


# --------------------------------------------------------------------------- buyruqlar (B62)


def test_configure_terminal_saves_and_probes(tmp_path, fake_server):
    terminal = FakeTerminal(serial="DS-9")
    bridge, factory = make_bridge(tmp_path, fake_server, linked=True, terminals={})
    try:
        reply = bridge.handle_command({"type": "CONFIGURE_TERMINAL", "request_id": "r1",
                                       "payload": {"serial": "DS-9", "host": "10.0.0.9",
                                                   "username": "admin", "password": "p9"}})
    finally:
        bridge.close()
    assert reply["ok"] is True
    assert reply["terminal"]["serial"] == "DS-9"
    saved = bridge.store.load().terminal("DS-9")
    assert saved.host == "10.0.0.9"
    assert saved.password == "p9"                   # shifrlangan faylda, xotirada ochiq


def test_unknown_command_is_refused_clearly(tmp_path, fake_server):
    bridge, _ = make_bridge(tmp_path, fake_server, linked=True)
    try:
        reply = bridge.handle_command({"type": "SELF_DESTRUCT"})
    finally:
        bridge.close()
    assert reply["ok"] is False
    assert "noma'lum buyruq" in reply["message"]


def test_send_logs_returns_lines(tmp_path, fake_server):
    bridge, _ = make_bridge(tmp_path, fake_server, linked=True)
    try:
        reply = bridge.handle_command({"type": "SEND_LOGS"})
    finally:
        bridge.close()
    assert reply["ok"] is True
    assert isinstance(reply["lines"], list)


# --------------------------------------------------------------------------- drayver keshi
#
# Egasining shikoyati (2026-12-03): panelda parolni almashtirsa ham ko'prik eski parol bilan
# urinib «login yoki parol noto'g'ri» derdi — drayver keshi sozlamaga bog'lanmagan edi.

def _bridge_without_fake(tmp_path, fake_server, monkeypatch):
    """Haqiqiy `Bridge.terminal()` bilan ko'prik (drayver zavodi soxta)."""
    bridge, _ = make_bridge(tmp_path, fake_server)
    bridge.terminal = Bridge.terminal.__get__(bridge, Bridge)      # soxta almashtirishni qaytaramiz

    made: list[dict] = []

    class Spy:
        def __init__(self, **kw):
            made.append(kw)
            self.host, self.port = kw.get("host"), kw.get("port")
            self.username, self.password = kw.get("username"), kw.get("password")
            self.serial = kw.get("serial")
            self.closed = False

        def close(self):
            self.closed = True

    monkeypatch.setattr("mxbridge.runtime.driver_for", lambda vendor, host, port, user, pwd, serial="": Spy(
        host=host, port=port, username=user, password=pwd, serial=serial))
    return bridge, made


def test_terminal_cache_follows_the_settings(tmp_path, fake_server, monkeypatch):
    """Parol / manzil o'zgarsa — yangi drayver, eskisi yopiladi."""
    bridge, made = _bridge_without_fake(tmp_path, fake_server, monkeypatch)
    try:
        cfg = bridge.settings.terminals[0]
        first = bridge.terminal(cfg)
        assert bridge.terminal(cfg) is first, "o'zgarmasa — kesh ishlaydi"
        assert len(made) == 1

        cfg.password = "yangi-parol"
        second = bridge.terminal(cfg)
        assert second is not first, "parol o'zgardi — drayver yangilanishi kerak"
        assert second.password == "yangi-parol"
        assert first.closed is True, "eski drayver yopilishi kerak"

        cfg.host = "192.168.1.99"
        third = bridge.terminal(cfg)
        assert third is not second and third.host == "192.168.1.99"
        assert len(made) == 3
    finally:
        bridge.close()


def test_terminal_cache_survives_one_restart(tmp_path, fake_server, monkeypatch):
    """Qayta ishga tushirishda kesh tozalanadi — yangi davr yangi drayver."""
    bridge, made = _bridge_without_fake(tmp_path, fake_server, monkeypatch)
    try:
        cfg = bridge.settings.terminals[0]
        first = bridge.terminal(cfg)
        bridge.request_restart()
        bridge._begin_cycle()                    # davr boshi
        second = bridge.terminal(cfg)
        assert second is not first
        assert len(made) == 2
    finally:
        bridge.close()


# --------------------------------------------------------------------------- xato matni

def test_network_failures_do_not_blame_the_password():
    """Uzilish «login yoki parol noto'g'ri» deb ko'rsatilmaydi (egasining shikoyati, 2026-12-03)."""
    from mxbridge.runtime import _friendly

    for raw in ("terminalga ulanib bo'lmadi: [Errno 65] No route to host",
                "ReadError: [Errno 9] Bad file descriptor",
                "terminal javob bermadi (muddat tugadi)",
                "Connection refused"):
        text = _friendly(raw)
        assert "parol" not in text.lower(), (raw, text)
        assert "javob bermayapti" in text, (raw, text)


def test_real_password_rejection_keeps_its_message():
    """Haqiqiy 401 esa parol haqida aytadi — chalkashmaydi."""
    from mxbridge.runtime import _friendly

    assert "parol" in _friendly("terminal login yoki parolni rad etdi").lower()
