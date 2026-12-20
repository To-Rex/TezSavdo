"""Dvigatel va ishga tushirish rejimlari (xizmat, oyna, brauzer, tray) — bitta joyda.

Qoida (`instance.py`): ko'prikni faqat qulfni olgan BITTA jarayon yuritadi. Har rejim:

  * `--run` / Windows xizmati — qulf bo'shaguncha kutadi, keyin dvigatel bo'ladi (oynasiz, panel serveri
    bilan — oyna shunga ulanadi);
  * oyna (`.exe` ni bosish, `--desktop`) / brauzer (`--ui`) — dvigatel ishlayotgan bo'lsa unga ULANADI;
    yo'q bo'lsa o'zi dvigatel bo'ladi (xizmatsiz, sinov va kichik o'rnatish uchun) va oyna yopilganda
    to'xtaydi;
  * tray (`--tray`) — xuddi shunday: dvigatel bo'lmasa o'zi bo'ladi, bo'lsa uning holatini ko'rsatadi.
"""
from __future__ import annotations

import logging
import threading
from typing import Callable

from . import instance
from .instance import InstanceLock

log = logging.getLogger(__name__)


class Engine:
    """Qulf + ko'prik davri + lokal panel serveri."""

    def __init__(self, bridge, lock: InstanceLock, *, mode: str, port: int = 0) -> None:
        self.bridge = bridge
        self.lock = lock
        self.mode = mode
        self.port = port
        self.server = None
        self.supervisor = None
        self._thread: threading.Thread | None = None

    def start(self, *, supervise: bool = True, on_status: Callable[[int, str], None] | None = None) -> str:
        """Panel serveri (va kerak bo'lsa ko'prik davri fonda). Qaytadi: panel manzili (token bilan)."""
        from .service import Supervisor
        from .ui import DEFAULT_PORT, _free_port, make_server

        port = _free_port(self.port or DEFAULT_PORT)
        self.server = make_server(self.bridge, port=port, mode=self.mode)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.5},
                         daemon=True, name="mxbridge-panel").start()
        token = self.server.RequestHandlerClass.token
        instance.write_info(port=port, token=token, mode=self.mode, folder=self.lock.path.parent)

        def status(streak: int, message: str) -> None:
            self.bridge.crash_streak, self.bridge.last_error = streak, message
            if on_status:
                on_status(streak, message)

        self.supervisor = Supervisor(self.bridge.run_once, on_status=status,
                                     should_stop=lambda: bool(getattr(self.bridge, "shutting_down", False)))
        if supervise:
            self._thread = threading.Thread(target=self.supervisor.loop, daemon=True, name="mxbridge-run")
            self._thread.start()
        log.info("MXBridge dvigateli (%s): panel 127.0.0.1:%s", self.mode, port)
        return instance.panel_url({"port": port, "token": token})

    def stop(self) -> None:
        """Toza to'xtash: ko'prik, panel, `panel.json`, qulf."""
        try:
            if self.supervisor is not None:
                self.supervisor.request_stop()
            request = getattr(self.bridge, "request_shutdown", None)
            if request:
                request()
        except Exception:  # noqa: BLE001
            pass
        if self._thread is not None:
            self._thread.join(timeout=5.0)
        try:
            if self.server is not None:
                self.server.shutdown()
                self.server.server_close()
        except Exception:  # noqa: BLE001
            pass
        instance.clear_info(self.lock.path.parent)
        try:
            self.bridge.close()
        except Exception:  # noqa: BLE001
            pass
        self.lock.release()


def _bridge(server_url: str = ""):
    from .runtime import Bridge

    bridge = Bridge()
    if server_url:
        bridge.settings.server_url = server_url
    return bridge


def find_engine(lock: InstanceLock) -> dict | None:
    """Qulf band — ishlab turgan dvigatel paneli (kerak bo'lsa u ko'tarilguncha biroz kutib)."""
    info = instance.read_info(lock.path.parent)
    if instance.engine_alive(info):
        return info
    return instance.wait_for_engine(folder=lock.path.parent)


def launch_window(*, browser: bool = False, server_url: str = "", open_browser: bool = True) -> int:
    """Oyna (yoki brauzer). Dvigatel bo'lsa — unga ulanadi, yo'q bo'lsa — o'zi dvigatel bo'ladi."""
    from . import desktop

    lock = InstanceLock()
    if not lock.acquire():
        info = find_engine(lock)
        if info is None:
            desktop.notify("MXBridge", "MXBridge ishlayapti, lekin javob bermayapti.\n"
                                       "Kompyuterni qayta yoqing yoki xizmatni qayta ishga tushiring.")
            return 2
        url = instance.panel_url(info)
        log.info("ishlab turgan MXBridge'ga ulanildi (%s)", info.get("mode"))
        if browser or not desktop.available():
            desktop.open_browser(url)
            return 0
        desktop.open_window(url)                 # yopilganda xizmat ishlashda davom etadi
        return 0
    engine = Engine(_bridge(server_url), lock, mode="browser" if browser else "window")
    url = engine.start()
    try:
        if browser or not desktop.available():
            if not browser:
                print("Desktop oyna uchun `pywebview` kerak — brauzer paneli ochildi (imkoniyatlar bir xil).")
            print(f"MXBridge paneli: {url}\nTo'xtatish: Ctrl+C")
            if open_browser:
                desktop.open_browser(url)
            desktop.block_until_interrupt()
        else:
            desktop.open_window(url)             # oynani yopish = shu dvigatelni to'xtatish
    finally:
        engine.stop()
    return 0


def launch_tray(*, server_url: str = "") -> int:
    from . import tray

    if not tray.available():
        print("Tray uchun `pystray` va `Pillow` kerak:  uv pip install pystray pillow")
        print("Yoki oynasiz ishlatish: python -m mxbridge --run")
        return 2
    lock = InstanceLock()
    if not lock.acquire():
        info = find_engine(lock)
        if info is None:
            print("MXBridge ishlayapti, lekin javob bermayapti.")
            return 2
        tray.run_tray(tray.RemoteBridge(info))
        return 0
    engine = Engine(_bridge(server_url), lock, mode="tray")
    engine.start()
    try:
        tray.run_tray(engine.bridge)
    finally:
        engine.stop()
    return 0


_service_stop = threading.Event()
_service: dict = {}


def run_service() -> None:
    """Xizmat (`--run`, Windows xizmati): qulf bo'shaguncha kutadi, keyin dvigatel. `stop_service()` to'xtatadi."""
    from .logging_setup import setup_logging

    setup_logging()
    _service_stop.clear()
    lock = InstanceLock()
    if not lock.wait(stop=_service_stop.is_set):
        return
    engine = Engine(_bridge(), lock, mode="service")
    _service["engine"] = engine
    try:
        engine.start(supervise=False)
        if not _service_stop.is_set():
            engine.supervisor.loop()                 # asosiy ipda — xizmat to'xtaguncha
    finally:
        engine.stop()
        _service.clear()


def stop_service() -> None:
    """Windows xizmati to'xtatilganda (`SvcStop`) yoki Ctrl+C."""
    _service_stop.set()
    engine = _service.get("engine")
    if engine is not None:
        if engine.supervisor is not None:
            engine.supervisor.request_stop()
        request = getattr(engine.bridge, "request_shutdown", None)
        if request:
            request()
