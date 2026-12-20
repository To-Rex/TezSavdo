"""Lokal boshqaruv paneli (`--ui`) — egasining talabi (2026-12-03).

Panelning vazifasi bitta: **terminal seriya raqamini saytga yetkazish**. SADP har doim ham javob
bermaydi, saytdan sozlash esa bog'lashdan keyin — shu sabab bu yerda terminal qo'lda qo'shiladi va
dastur qurilmani o'zi so'rab seriyani oladi.

Testlar tarmoqqa chiqmaydi: `probe_terminal` soxta drayver bilan almashtiriladi.
"""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from types import SimpleNamespace

import pytest

from mxbridge import ui


class FakeBridge:
    """Ko'prikning panelga ko'rinadigan qismi (haqiqiy `Bridge` og'ir — tarmoq, iplar)."""

    def __init__(self, terminals=None) -> None:
        self.settings = SimpleNamespace(server_url="https://market.mxsoft.uz", bridge_uid="uid-1",
                                        bridge_id=None, company_id=None, branch_id=None,
                                        work_key="", enroll_secret="", terminals=list(terminals or []))
        # haqiqiy `Settings.terminal(serial)` bilan bir xil qidiruv
        self.settings.terminal = lambda serial: next(
            (t for t in self.settings.terminals if t.serial == serial), None)
        self.events = SimpleNamespace(count=lambda: 3)
        self.crash_streak = 0
        self.last_error = ""
        self.app_version = "1.2.3"
        self._discovered = []
        self._discovered_at = 0.0
        self.saved = 0
        self.restarted = 0
        self.discover_fn = lambda timeout=3.0: []

    def save(self) -> None:
        self.saved += 1

    def request_restart(self) -> None:
        self.restarted += 1

    def close(self) -> None:
        pass


def _terminal(serial="DS-1", host="192.168.1.64"):
    return SimpleNamespace(serial=serial, host=host, port=80, username="admin", direction="IN",
                           model="DS-K1T343EFWX", firmware="V4.48.0", password="secret")


@pytest.fixture
def server():
    """Panelni bo'sh portda ko'taradi va ish tugagach yopadi."""
    bridge = FakeBridge()
    srv = ui.make_server(bridge, port=0, token="test-token")
    thread = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    host, port = srv.server_address[:2]
    base = f"http://{host}:{port}"
    try:
        yield base, bridge
    finally:
        srv.shutdown()
        srv.server_close()


def _get(base, path, token="test-token"):
    req = urllib.request.Request(base + path, headers={"X-Token": token})
    with urllib.request.urlopen(req, timeout=5) as resp:
        return resp.status, resp.read()


def _post(base, path, data=None, token="test-token"):
    body = json.dumps(data or {}).encode()
    req = urllib.request.Request(base + path, data=body, method="POST",
                                 headers={"Content-Type": "application/json", "X-Token": token})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


# --------------------------------------------------------------------------- holat


def test_snapshot_never_carries_the_password():
    """Panelga parol chiqmaydi — faqat «bor / yo'q» belgisi."""
    bridge = FakeBridge(terminals=[_terminal()])
    state = ui.snapshot(bridge)
    assert state["terminals"][0]["has_password"] is True
    dumped = json.dumps(state, ensure_ascii=False)
    # parolning o'zi chiqmasin: `has_password` bayrog'i qoladi, qiymati emas
    assert '"secret"' not in dumped, dumped
    assert '"password"' not in dumped, dumped


def test_snapshot_reports_linking_state():
    bridge = FakeBridge()
    unlinked = ui.snapshot(bridge)
    assert unlinked["linked"] is False and unlinked["pending_events"] == 3
    bridge.settings.work_key = "mxfb_live_x"
    bridge.settings.company_id = 12
    linked = ui.snapshot(bridge)
    assert linked["linked"] is True and linked["company_id"] == 12


# --------------------------------------------------------------------------- sahifa


def test_page_needs_the_token(server):
    """Sahifa faqat token bilan ochiladi. Ilgari tokensiz so'rovga sahifa tokenni o'zi berardi — shu
    kompyuterdagi istalgan dastur (yoki DNS rebinding bilan sayt) uni olib, eshikni ocha olardi."""
    base, _ = server
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(base + "/", timeout=5)
    assert e.value.code == 403
    assert "test-token" not in e.value.read().decode()
    with urllib.request.urlopen(base + "/?t=test-token", timeout=5) as resp:
        assert resp.status == 200
        page = resp.read().decode()
    assert "MXBridge" in page and "test-token" in page


def test_foreign_host_is_refused(server):
    """DNS rebinding: begona domen 127.0.0.1 ga yo'naltirilsa ham — `Host` mos emas, rad."""
    base, _ = server
    req = urllib.request.Request(base + "/api/state", headers={"X-Token": "test-token", "Host": "evil.example:80"})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req, timeout=5)
    assert e.value.code == 403


def test_ping_and_logs(server, monkeypatch):
    """`/api/ping` — boshqa oyna dvigatelni shu bilan topadi; jurnal oynaning o'zida ko'rsatiladi."""
    from mxbridge import runtime

    base, _ = server
    assert json.loads(_get(base, "/api/ping")[1])["ok"] is True
    monkeypatch.setattr(runtime, "tail_log", lambda lines=200: ["birinchi", "ikkinchi"])
    status, out = _post(base, "/api/logs", {})
    assert (status, out["lines"]) == (200, ["birinchi", "ikkinchi"])


def test_only_known_actions_reach_the_terminal(server):
    base, bridge = server
    bridge.settings.terminals = [_terminal()]
    status, out = _post(base, "/api/control", {"action": "UNLINK", "serial": "DS-1"})
    assert status == 400 and "Noma'lum" in out["error"]


def test_page_has_no_external_resources(server):
    """Oflayn ochiladi: tashqi skript / shrift / rasm yo'q (zaldagi kompyuterda internet bo'lmasligi mumkin)."""
    base, _ = server
    with urllib.request.urlopen(base + "/?t=test-token", timeout=5) as resp:
        page = resp.read().decode()
    for needle in ("<script src=", "cdn.", "@import", "fonts.googleapis"):
        assert needle not in page, needle


def test_page_has_a_two_column_layout_with_tabs(server):
    """Yangi joylashuv (2026-12-03): chapda holat/terminallar, o'ngda tablar bilan ish maydoni.

    Egasining shikoyati: hamma narsa bitta uzun ustunda vertikal tiqilgan edi.
    """
    base, _ = server
    with urllib.request.urlopen(base + "/?t=test-token", timeout=5) as resp:
        page = resp.read().decode()
    # yon panel va ish maydoni
    assert 'class="app"' in page and 'class="side"' in page and 'class="main"' in page
    # beshta tab va ularning panellari
    for tab in ("home", "history", "strangers", "schedule", "setup"):
        assert f'data-tab="{tab}"' in page, tab
        assert f'data-panel="{tab}"' in page, tab
    # eng kerakli amal — eshik — birinchi ekranda
    assert 'id="btn-open-door"' in page
    # tor ekranda ustma-ust tushmasin (yon panel tepaga o'tadi)
    assert "@media (max-width:820px)" in page


def test_page_escapes_state_values(server, monkeypatch):
    """Panelga chiqadigan qiymatlar ekranlanadi (terminal nomi HTML bo'lishi mumkin)."""
    base, bridge = server
    bridge.settings.terminals = [_terminal(serial='<img src=x onerror=alert(1)>')]
    with urllib.request.urlopen(base + "/?t=test-token", timeout=5) as resp:
        page = resp.read().decode()
    # JSON ichida bo'lsa ham xom teg bo'lib chiqmasin
    assert '<img src=x' not in page


def test_state_requires_the_token(server):
    """Begona sahifa (tokenni bilmaydigan) holatni o'qiy olmaydi."""
    base, _ = server
    with pytest.raises(urllib.error.HTTPError) as e:
        _get(base, "/api/state", token="wrong")
    assert e.value.code == 403


def test_foreign_origin_is_refused(server):
    """Boshqa saytdan yuborilgan so'rov rad etiladi (brauzerdagi CSRF)."""
    base, _ = server
    req = urllib.request.Request(base + "/api/state", headers={
        "X-Token": "test-token", "Origin": "https://evil.example"})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req, timeout=5)
    assert e.value.code == 403


# --------------------------------------------------------------------------- terminal qo'shish


def test_adding_a_terminal_stores_the_serial_and_restarts(server, monkeypatch):
    """Eng muhim yo'l: qurilma so'raladi, seriya saqlanadi va ko'prik darhol qayta ulanadi."""
    base, bridge = server
    monkeypatch.setattr(ui, "probe_terminal", lambda *a, **k: {
        "ok": True, "serial": "DS-K1T343EFWX2026", "model": "DS-K1T343EFWX",
        "firmware": "V4.48.0", "host": "192.168.1.64", "port": 80})
    status, out = _post(base, "/api/terminals", {"host": "192.168.1.64", "password": "mx",
                                                 "username": "admin", "direction": "IN"})
    assert (status, out["serial"]) == (200, "DS-K1T343EFWX2026")
    stored = bridge.settings.terminals[0]
    assert (stored.serial, stored.host, stored.model) == ("DS-K1T343EFWX2026", "192.168.1.64", "DS-K1T343EFWX")
    assert stored.password == "mx"                  # faqat shu kompyuterda, shifrlab saqlanadi
    assert bridge.saved == 1 and bridge.restarted == 1


def test_combined_entry_exit_terminal_is_stored_as_both(server, monkeypatch):
    """«Kirish va chiqish» (bitta terminal) — ilgari har noma'lum qiymat «IN» ga aylanardi."""
    base, bridge = server
    monkeypatch.setattr(ui, "probe_terminal", lambda *a, **k: {
        "ok": True, "serial": "DS-ONE", "model": "DS-K1T343EFWX", "firmware": "V4.48.0",
        "host": "192.168.1.65", "port": 80})
    _post(base, "/api/terminals", {"host": "192.168.1.65", "password": "mx", "direction": "BOTH"})
    assert bridge.settings.terminals[0].direction == "BOTH"


def test_bad_terminal_is_reported_not_stored(server, monkeypatch):
    base, bridge = server
    monkeypatch.setattr(ui, "probe_terminal", lambda *a, **k: {
        "ok": False, "error": "Parol noto'g'ri", "code": "AUTH_FAILED"})
    status, out = _post(base, "/api/terminals", {"host": "192.168.1.64", "password": "x"})
    assert status == 200 and out["error"] == "Parol noto'g'ri"
    assert bridge.settings.terminals == [] and bridge.saved == 0


def test_adding_the_same_device_twice_keeps_one_row(server, monkeypatch):
    """Bir xil qurilma ikki marta qo'shilsa — yangi qator ochilmaydi, mavjudi yangilanadi."""
    base, bridge = server
    bridge.settings.terminals = [_terminal(serial="DS-1", host="192.168.1.64")]
    monkeypatch.setattr(ui, "probe_terminal", lambda *a, **k: {
        "ok": True, "serial": "DS-1", "model": "DS-K1T343EFWX", "firmware": "V4.48.1",
        "host": "192.168.1.64", "port": 80})
    _post(base, "/api/terminals", {"host": "192.168.1.64", "password": "new"})
    assert len(bridge.settings.terminals) == 1
    assert bridge.settings.terminals[0].firmware == "V4.48.1"
    assert bridge.settings.terminals[0].password == "new"


def test_remove_drops_only_that_terminal(server):
    base, bridge = server
    bridge.settings.terminals = [_terminal(serial="DS-1"), _terminal(serial="DS-2", host="192.168.1.65")]
    status, out = _post(base, "/api/terminals/remove", {"serial": "DS-1"})
    assert (status, out["removed"]) == (200, 1)
    assert [t.serial for t in bridge.settings.terminals] == ["DS-2"]
    assert bridge.restarted == 1


# --------------------------------------------------------------------------- qidiruv


def test_scan_survives_a_dead_network(server):
    """SADP javob bermasa ham panel ishlaydi — faqat «0 ta topildi» deydi."""
    base, bridge = server

    def boom(timeout=3.0):
        raise OSError("tarmoq yo'q")

    bridge.discover_fn = boom
    status, out = _post(base, "/api/scan", {})
    assert (status, out["found"]) == (200, 0)


def test_scan_lists_what_it_found(server):
    from mxbridge.discover import FoundTerminal

    base, bridge = server
    bridge.discover_fn = lambda timeout=3.0: [FoundTerminal(serial="DS-9", host="192.168.1.70",
                                                            model="DS-K1T343", firmware="V4")]
    _post(base, "/api/scan", {})
    state = json.loads(_get(base, "/api/state")[1])
    assert state["discovered"][0]["serial"] == "DS-9"


def test_restart_endpoint_asks_the_bridge(server):
    base, bridge = server
    status, out = _post(base, "/api/restart", {})
    assert (status, out["ok"]) == (200, True)
    assert bridge.restarted == 1


# --------------------------------------------------------------------------- hodisa surati (2026-12-03)


def test_event_picture_is_served_from_the_terminal_with_the_token(server):
    """`<img>` sarlavha yubora olmaydi — token so'rov qatorida (`t=`); surat terminaldan to'g'ridan-to'g'ri."""
    base, bridge = server
    bridge.settings.terminals = [_terminal(serial="DS-1")]
    asked = []

    class Driver:
        def picture(self, path):
            asked.append(path)
            return b"\xff\xd8jpeg\xff\xd9"

    bridge.terminal = lambda cfg: Driver()
    path = "/api/picture?serial=DS-1&p=%2FLOCALS%2Fpic%2F9.jpeg%40WEB0&t=test-token"
    with urllib.request.urlopen(urllib.request.Request(base + path), timeout=5) as resp:
        assert resp.status == 200 and resp.headers["Content-Type"] == "image/jpeg"
        assert "private" in resp.headers["Cache-Control"] and resp.read() == b"\xff\xd8jpeg\xff\xd9"
    assert asked == ["/LOCALS/pic/9.jpeg@WEB0"]
    for bad in ("/api/picture?serial=DS-1&p=%2F..%2Fetc&t=test-token",          # yo'l tekshiruvi
                "/api/picture?serial=DS-404&p=%2FLOCALS%2Fa.jpg&t=test-token",    # notanish terminal
                "/api/picture?serial=DS-1&p=%2FLOCALS%2Fa.jpg&t=boshqa"):         # token yo'q
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(urllib.request.Request(base + bad), timeout=5)
        assert e.value.code in (403, 404)
    assert len(asked) == 1


def test_missing_picture_is_a_quiet_404(server):
    base, bridge = server
    bridge.settings.terminals = [_terminal(serial="DS-1")]

    class Driver:
        def picture(self, path):
            raise RuntimeError("terminal o'chirib yuborgan")

    bridge.terminal = lambda cfg: Driver()
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(urllib.request.Request(
            base + "/api/picture?serial=DS-1&p=%2FLOCALS%2Fa.jpg&t=test-token"), timeout=5)
    assert e.value.code == 404


def test_panel_shows_pictures_in_history_and_strangers():
    page = (ui.Path(ui.__file__).parent / "ui_page.html").read_text(encoding="utf-8")
    for needle in ("/api/picture?serial=", 'class="faces"', "openViewer", "data-view", "ArrowRight"):
        assert needle in page, needle
