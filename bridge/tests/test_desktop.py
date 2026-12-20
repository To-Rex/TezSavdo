"""Desktop oyna (`--desktop`) — egasining talabi (2026-12-03).

Dastur **brauzer emas**, o'z oynasida ochilishi kerak: boshqa desktop dasturlar kabi sarlavha,
ikonka, o'lcham. Oyna `pywebview` orqali OS'ning o'z veb-hovuzasida chiziladi (Windows'da WebView2,
macOS'da WKWebView), ichida esa mavjud `127.0.0.1` paneli — shuning uchun imkoniyatlar bir xil.

Testlar haqiqiy oyna ochmaydi (CI'da displey yo'q): ular **qaror mantiqini** qo'riqlaydi —
paket yo'q bo'lsa nima bo'ladi, server qanday ko'tariladi, oyna yopilganda nima tozalanadi.
"""
from __future__ import annotations

import sys
import types
from types import SimpleNamespace

import pytest

from mxbridge import desktop


# --------------------------------------------------------------------------- mavjudlik


def test_available_is_false_without_the_package(monkeypatch):
    """`pywebview` o'rnatilmagan — oyna yo'q, lekin dastur buzilmaydi."""
    monkeypatch.setitem(sys.modules, "webview", None)
    assert desktop.available() is False


def test_available_is_true_on_windows_and_macos(monkeypatch):
    """Windows'da WebView2, macOS'da WKWebView — tizimda tayyor, qo'shimcha paket kerak emas."""
    fake = types.ModuleType("webview")
    monkeypatch.setitem(sys.modules, "webview", fake)
    monkeypatch.setattr(desktop.sys, "platform", "win32")
    assert desktop.available() is True
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    assert desktop.available() is True


def test_available_needs_a_backend_on_linux(monkeypatch):
    """Linux'da GTK/Qt bo'lmasa oyna ochilmaydi — yolg'on «ha» demaymiz."""
    fake = types.ModuleType("webview")
    monkeypatch.setitem(sys.modules, "webview", fake)
    monkeypatch.setattr(desktop.sys, "platform", "linux")
    monkeypatch.setitem(sys.modules, "gi", None)
    monkeypatch.setitem(sys.modules, "qtpy", None)
    assert desktop.available() is False


def test_describe_says_which_window_is_used(monkeypatch):
    monkeypatch.setitem(sys.modules, "webview", None)
    assert "brauzer" in desktop.describe()
    monkeypatch.setitem(sys.modules, "webview", types.ModuleType("webview"))
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    assert "desktop" in desktop.describe()


# --------------------------------------------------------------------------- oyna


def test_run_desktop_refuses_cleanly_without_the_package(monkeypatch):
    """Paket yo'q — tushunarli xato (chaqiruvchi brauzerga qaytadi)."""
    monkeypatch.setitem(sys.modules, "webview", None)
    with pytest.raises(RuntimeError, match="pywebview"):
        desktop.run_desktop(SimpleNamespace(close=lambda: None))


def test_run_desktop_opens_the_panel_and_cleans_up(monkeypatch):
    """Oyna ochiladi, ichida panel serveri ishlaydi; yopilganda server va ko'prik tozalanadi."""
    started = {}
    closed = {"bridge": 0, "server": 0}

    class FakeWindow:
        def __init__(self, *a, **kw):
            started["args"], started["kwargs"] = a, kw

    fake = types.ModuleType("webview")
    fake.create_window = FakeWindow
    fake.start = lambda **kw: started.update(started=True)
    monkeypatch.setitem(sys.modules, "webview", fake)
    monkeypatch.setattr(desktop.sys, "platform", "darwin")

    from mxbridge import ui

    real_make = ui.make_server

    def make(bridge, *, port=0, token=""):
        srv = real_make(bridge, port=0, token=token)
        real_close = srv.server_close

        def close():
            closed["server"] += 1
            real_close()

        srv.server_close = close
        started["server"] = srv
        return srv

    monkeypatch.setattr(ui, "make_server", make)
    bridge = SimpleNamespace(close=lambda: closed.__setitem__("bridge", closed["bridge"] + 1),
                             settings=SimpleNamespace(server_url="https://x", bridge_uid="u",
                                                      bridge_id=None, company_id=None, branch_id=None,
                                                      work_key="", enroll_secret="", terminals=[]),
                             events=SimpleNamespace(count=lambda: 0), crash_streak=0,
                             last_error="", app_version="", _discovered=[])
    desktop.run_desktop(bridge, port=0)

    assert started.get("started") is True
    title, url = started["args"][:2]
    assert title == desktop.WINDOW_TITLE
    assert url.startswith("http://127.0.0.1:"), url
    assert "?t=" in url, "token manzilda bo'lsin (panel o'zini himoya qiladi)"
    assert started["kwargs"]["width"] == desktop.WINDOW_WIDTH
    assert closed["bridge"] == 1 and closed["server"] == 1


def test_window_constants_are_sane():
    """Oyna o'lchami panelga mos bo'lsin (juda tor bo'lsa ustunlar buziladi)."""
    assert desktop.WINDOW_WIDTH >= 900
    assert desktop.WINDOW_HEIGHT >= 700
    assert desktop.MIN_WIDTH < desktop.WINDOW_WIDTH
    assert desktop.MIN_HEIGHT < desktop.WINDOW_HEIGHT
