"""Bitta nusxa, oyna ↔ xizmat, Windows xizmati, drayver qayta urinishi, shifrlash (2026-12-03 tekshiruvi).

Har test bitta topilgan muammoni qo'riqlaydi:

  * oyna o'zining IKKINCHI ko'prigini ishga tushirardi — xizmat bilan birga ikki nusxa bir-birini uzardi;
  * tray'dagi «Boshqaruv paneli» fon ipida, ko'priksiz chaqirilardi — hech narsa ochilmasdi;
  * `--install-service` xizmatni o'rnatmasdi, xizmat menejeri `.exe` ni oyna rejimida ishga tushirardi;
  * drayver yuborilgan POST'ni qayta yuborardi (odam ikki marta yaratilishi mumkin edi);
  * sir foydalanuvchi darajasida shifrlanardi — xizmat (SYSTEM) uni o'qiy olmasdi.
"""
from __future__ import annotations

import sys
import threading
import types
from types import SimpleNamespace

import httpx
import pytest

from mxbridge import engine, instance, service
from mxbridge.instance import InstanceLock


class FakeBridge:
    """Dvigatel uchun yetarli qism (tarmoqsiz)."""

    def __init__(self) -> None:
        self.settings = SimpleNamespace(server_url="https://x", bridge_uid="u", bridge_id=None, company_id=None,
                                        branch_id=None, work_key="", enroll_secret="", terminals=[],
                                        terminal=lambda serial: None)
        self.events = SimpleNamespace(count=lambda: 0)
        self.crash_streak, self.last_error, self.shutting_down = 0, "", False
        self.closed = 0
        self.runs = 0

    def run_once(self) -> None:
        self.runs += 1
        while not self.shutting_down:
            threading.Event().wait(0.02)

    def request_shutdown(self) -> None:
        self.shutting_down = True

    def request_restart(self) -> None:
        pass

    def close(self) -> None:
        self.closed += 1


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(engine, "InstanceLock", lambda: InstanceLock(tmp_path))
    return tmp_path


# --------------------------------------------------------------------------- qulf


def test_only_one_process_holds_the_lock(tmp_path):
    first, second = InstanceLock(tmp_path), InstanceLock(tmp_path)
    try:
        assert first.acquire() is True
        assert second.acquire() is False            # ikkinchi nusxa dvigatel bo'lolmaydi
    finally:
        first.release()
    assert second.acquire() is True                  # birinchisi chiqqach — bo'shadi
    second.release()


def test_service_waits_while_another_copy_runs(tmp_path):
    holder = InstanceLock(tmp_path)
    holder.acquire()
    waiter = InstanceLock(tmp_path)
    stop = {"now": False}
    result = {}

    def wait():
        result["got"] = waiter.wait(stop=lambda: stop["now"], every=0.05)

    thread = threading.Thread(target=wait)
    thread.start()
    threading.Event().wait(0.2)
    assert "got" not in result                      # hali kutyapti
    holder.release()
    thread.join(2)
    assert result["got"] is True
    waiter.release()


# --------------------------------------------------------------------------- oyna ↔ dvigatel


def test_window_connects_to_the_running_engine_instead_of_starting_a_second_bridge(folder, monkeypatch):
    """Xizmat ishlayapti → oyna faqat uning paneliga ulanadi; ikkinchi ko'prik YO'Q."""
    from mxbridge import desktop

    running = engine.Engine(FakeBridge(), InstanceLock(folder), mode="service")
    assert running.lock.acquire()
    running.start(supervise=False)
    opened = []
    monkeypatch.setattr(engine, "_bridge", lambda server_url="": pytest.fail("ikkinchi ko'prik yaratildi"))
    monkeypatch.setattr(desktop, "open_browser", opened.append)
    try:
        assert engine.launch_window(browser=True) == 0
    finally:
        running.stop()
    assert len(opened) == 1
    url = opened[0]
    assert f":{running.server.server_address[1]}/" in url and "?t=" in url


def test_window_without_a_running_engine_becomes_the_engine_and_cleans_up(folder, monkeypatch):
    from mxbridge import desktop

    bridge = FakeBridge()
    seen = {}
    monkeypatch.setattr(engine, "_bridge", lambda server_url="": bridge)
    monkeypatch.setattr(desktop, "available", lambda: True)

    def window(url):
        seen["url"] = url
        seen["info"] = instance.read_info(folder)            # oyna ochiq paytda panel manzili yozilgan
        seen["alive"] = instance.engine_alive(seen["info"])

    monkeypatch.setattr(desktop, "open_window", window)
    assert engine.launch_window() == 0
    assert seen["alive"] is True and "?t=" in seen["url"]
    assert instance.read_info(folder) is None                # yopilgach tozalandi
    assert bridge.closed == 1 and bridge.shutting_down
    lock = InstanceLock(folder)
    assert lock.acquire() is True                            # qulf bo'shadi
    lock.release()


def test_stale_panel_file_is_not_trusted(folder):
    instance.write_info(port=9, token="eski", mode="service", folder=folder)
    assert instance.engine_alive(instance.read_info(folder), timeout=0.3) is False


def test_service_mode_runs_until_stopped(folder, monkeypatch):
    bridge = FakeBridge()
    monkeypatch.setattr(engine, "_bridge", lambda server_url="": bridge)
    monkeypatch.setattr("mxbridge.logging_setup.setup_logging", lambda: None)
    thread = threading.Thread(target=engine.run_service)
    thread.start()
    for _ in range(100):
        if instance.read_info(folder):
            break
        threading.Event().wait(0.02)
    assert instance.engine_alive(instance.read_info(folder))  # xizmat paneli bor — oyna ulana oladi
    engine.stop_service()
    thread.join(5)
    assert not thread.is_alive() and bridge.runs >= 1 and bridge.closed == 1


# --------------------------------------------------------------------------- tray


def test_tray_opens_the_window_in_its_own_process(monkeypatch):
    """`pywebview` asosiy ipni talab qiladi — tray oynani alohida jarayonda ochadi."""
    from mxbridge import tray

    started = []
    monkeypatch.setattr("subprocess.Popen", lambda cmd, *a, **k: started.append(cmd))
    tray.open_panel_window()
    assert started and started[0][-1] == "--desktop"


def test_tray_client_shows_the_engine_state(monkeypatch):
    from mxbridge import tray

    monkeypatch.setattr(instance, "remote_call", lambda info, path, data=None, timeout=30.0: {
        "linked": True, "pending_events": 4, "terminals": [{"serial": "DS-1"}, {"serial": "DS-2"}]})
    assert tray.status_text(tray.RemoteBridge({"port": 1, "token": "t"})) == "2 terminal · navbatda 4"


# --------------------------------------------------------------------------- Windows xizmati


def test_service_manager_starts_the_exe_in_service_mode(monkeypatch):
    """Xizmat `.exe` ni `--service-host` bilan chaqiradi (argumentsiz `.exe` — oyna)."""
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\Program Files\MXBridge\MXBridge.exe")
    assert service.service_command() == (r"C:\Program Files\MXBridge\MXBridge.exe", "--service-host")


def test_install_uses_explicit_arguments_not_the_command_line(monkeypatch):
    """Ilgari `HandleCommandLine` `--install-service` ni tanimay, xizmat o'rnatilmasdi."""
    calls = {}
    fake_service = types.SimpleNamespace(SERVICE_AUTO_START=2)
    fake_util = types.SimpleNamespace(
        StopService=lambda name: (_ for _ in ()).throw(RuntimeError("yo'q")),
        RemoveService=lambda name: None,
        InstallService=lambda *a, **k: calls.update(args=a, kwargs=k),
        StartService=lambda name: calls.update(started=name),
    )
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "win32service", fake_service)
    monkeypatch.setitem(sys.modules, "win32serviceutil", fake_util)
    monkeypatch.setattr(service, "_set_recovery", lambda: None)
    ok, message = service.install_service()
    assert ok, message
    assert calls["args"][1] == service.SERVICE_NAME
    assert calls["kwargs"]["exeArgs"].endswith("--service-host")
    assert calls["kwargs"]["startType"] == 2 and calls["started"] == service.SERVICE_NAME


def test_install_is_refused_clearly_elsewhere(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    ok, message = service.install_service()
    assert ok is False and "Windows" in message


# --------------------------------------------------------------------------- drayver


def _driver(handler):
    from mxbridge.hikvision import HikvisionTerminal

    terminal = HikvisionTerminal("10.0.0.5", 80, "admin", "p")
    terminal._build_client = lambda: httpx.Client(base_url="http://10.0.0.5", transport=httpx.MockTransport(handler))
    terminal._client = terminal._build_client()
    return terminal


def test_sent_post_is_not_repeated_after_a_broken_connection():
    from mxbridge.hikvision import TerminalError

    calls = []

    def handler(request):
        calls.append(request.method)
        raise httpx.ReadError("uzildi", request=request)

    terminal = _driver(handler)
    with pytest.raises(TerminalError):
        terminal._request("POST", "/ISAPI/AccessControl/UserInfo/Record", json={})
    assert calls == ["POST"]                         # odam ikki marta yaratilmasin


def test_get_is_retried_once_on_a_stale_connection():
    calls = []

    def handler(request):
        calls.append(request.method)
        if len(calls) == 1:
            raise httpx.ReadError("Bad file descriptor", request=request)
        return httpx.Response(200, json={})

    assert _driver(handler)._request("GET", "/ISAPI/System/deviceInfo").status_code == 200
    assert calls == ["GET", "GET"]


def test_timeout_is_not_retried():
    from mxbridge.hikvision import TerminalError

    calls = []

    def handler(request):
        calls.append(1)
        raise httpx.ReadTimeout("kutish tugadi", request=request)

    with pytest.raises(TerminalError) as e:
        _driver(handler)._request("GET", "/ISAPI/System/deviceInfo")
    assert calls == [1] and e.value.code == "TERMINAL_OFFLINE"   # o'chiq terminalda kutish ikki baravar emas


# --------------------------------------------------------------------------- shifrlash va holat


def test_secrets_are_encrypted_at_machine_scope(monkeypatch):
    """Xizmat (SYSTEM) va oyna (foydalanuvchi) bitta sirni o'qiy olsin — DPAPI mashina darajasida."""
    from mxbridge import config

    seen = {}

    class FakeDpapi:
        @staticmethod
        def CryptProtectData(data, name, a, b, c, flags):          # noqa: N802
            seen["flags"] = flags
            return b"blob"

    monkeypatch.setattr(config, "_dpapi", lambda: FakeDpapi)
    assert config.protect("mxfb_live_x").startswith("dpapi:")
    assert seen["flags"] == config.CRYPTPROTECT_LOCAL_MACHINE


def test_terminal_health_is_real_not_just_an_ip(tmp_path):
    """Panel «onlayn»ni faqat terminal haqiqatan javob berganda ko'rsatadi."""
    from mxbridge.config import ConfigStore, Settings
    from mxbridge.hikvision import TerminalError
    from mxbridge.runtime import Bridge

    store = ConfigStore(tmp_path / "config.json")
    store.save(Settings(server_url="https://test.local"))
    bridge = Bridge(store)
    try:
        bridge.note_health("DS-1", users=12)
        assert bridge.health["DS-1"]["state"] == "online" and bridge.health["DS-1"]["users"] == 12
        bridge.note_health("DS-1", error=TerminalError("rad etdi", "AUTH_FAILED"))
        assert bridge.health["DS-1"]["state"] == "auth"
        bridge.note_health("DS-1", error=TerminalError("javob yo'q", "TERMINAL_OFFLINE"))
        assert bridge.health["DS-1"]["state"] == "offline"
    finally:
        bridge.close()
