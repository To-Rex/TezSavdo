"""Tray ikonkasi va holat oynasi (egasining talabi, 2026-12-02).

Rejada dastur «oynasiz xizmat» edi (Q11), lekin egasi vizual ko'rinish so'radi: holat, terminal,
navbat va jurnal ko'rinib tursin. Shu sabab **ixtiyoriy** tray qatlami qo'shildi:

  * **xizmat rejimi** (Windows xizmati) — tray YO'Q, faqat fon (K1: CPU < 1 %, xotira < 60 MB);
  * **interaktiv rejim** (`--tray`) — tray ikonkasi, holat oynasi, «Jurnal», «Qayta ulanish».

Tray `pystray` + `Pillow` talab qiladi — ular **ixtiyoriy** (`pip install mxbridge[tray]`),
xizmat ularsiz ham ishlaydi. Bog'liqlik bo'lmasa — funksiya jimgina o'chadi (dastur buzilmaydi).
"""
from __future__ import annotations

import logging

log = logging.getLogger(__name__)


def available() -> bool:
    """Tray uchun kerakli paketlar bormi."""
    try:
        import pystray  # noqa: F401
        from PIL import Image  # noqa: F401

        return True
    except Exception:  # noqa: BLE001
        return False


def icon_image():
    """Tray ikonkasi: yashil fon + oq «MX» (o'lcham 64)."""
    from PIL import Image, ImageDraw

    size = 64
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle([0, 0, size - 1, size - 1], radius=14, fill=(31, 61, 43, 255))
    draw.line([(18, 26), (18, 44)], fill=(163, 230, 53), width=4)
    draw.line([(27, 20), (27, 50)], fill=(163, 230, 53), width=5)
    draw.line([(37, 20), (37, 50)], fill=(163, 230, 53), width=5)
    draw.line([(46, 26), (46, 44)], fill=(163, 230, 53), width=4)
    draw.line([(18, 35), (46, 35)], fill=(163, 230, 53), width=3)
    return image


def status_text(bridge) -> str:
    """Tray menyusidagi qisqa holat satri."""
    settings = bridge.settings
    if not settings.work_key:
        return "Saytda bog‘lash kutilmoqda"
    queues = bridge.events.count()
    online = sum(1 for t in settings.terminals if t.serial)
    return f"{online} terminal · navbatda {queues}"


class RemoteBridge:
    """Boshqa jarayondagi dvigatel (xizmat yoki oyna) — tray uning holatini panel API orqali ko'rsatadi.

    `status_text` uchun kerakli qism: `settings.work_key`, `settings.terminals`, `events.count()`.
    Holat 3 soniyada bir yangilanadi (menyu har chizilganda so'rov ketmasin).
    """

    def __init__(self, info: dict) -> None:
        self.info = info
        self._state: dict = {}
        self._at = 0.0

    def _fresh(self) -> dict:
        import time

        from .instance import remote_call

        if time.monotonic() - self._at > 3.0:
            state = remote_call(self.info, "/api/state", timeout=3.0)
            self._state = state if "error" not in state else {}
            self._at = time.monotonic()
        return self._state

    @property
    def settings(self):
        from types import SimpleNamespace

        state = self._fresh()
        terminals = [SimpleNamespace(serial=t.get("serial", "")) for t in state.get("terminals") or []]
        return SimpleNamespace(work_key="x" if state.get("linked") else "", terminals=terminals)

    @property
    def events(self):
        from types import SimpleNamespace

        pending = int(self._fresh().get("pending_events") or 0)
        return SimpleNamespace(count=lambda: pending)

    def request_restart(self) -> None:
        from .instance import remote_call

        remote_call(self.info, "/api/restart", {})

    def request_shutdown(self) -> None:
        """Mijoz tray yopilsa dvigatel (xizmat) ishlashda davom etadi."""

    shutting_down = False

    def close(self) -> None:
        pass


def open_panel_window() -> None:
    """Boshqaruv oynasini ALOHIDA jarayonda ochadi: `pywebview` asosiy ipni talab qiladi, tray esa
    asosiy ipni band qilgan. Yangi jarayon ishlab turgan dvigatelni topib, unga ulanadi."""
    import subprocess

    from .instance import window_command

    try:
        subprocess.Popen(window_command())     # noqa: S603 — o'z dasturimiz
    except Exception as e:  # noqa: BLE001
        log.warning("oyna ochilmadi: %s", e)


def run_tray(bridge) -> None:
    """Tray ikonkasini ishga tushiradi (bloklaydi — asosiy oqimda chaqiriladi).

    Ko'prik davrini tray YURITMAYDI — uni dvigatel (`engine.Engine`) yuritadi; tray faqat holat va
    buyruqlar. Menyu: holat, «Boshqaruv oynasi», «Jurnal», «Qayta ulanish», «Chiqish».
    """
    if not available():
        log.warning("tray uchun `pystray` va `Pillow` kerak (pip install mxbridge[tray]); "
                    "xizmat rejimida odatda kerak emas")
        return
    import pystray

    def on_status(icon, item) -> None:            # noqa: ARG001
        try:
            icon.title = f"MXBridge — {status_text(bridge)}"
            icon.update_menu()
        except Exception:  # noqa: BLE001
            pass

    def on_panel(icon, item) -> None:             # noqa: ARG001
        open_panel_window()

    def on_logs(icon, item) -> None:              # noqa: ARG001
        """Jurnalni ochish — OS'ning standart ko'ruvchisida."""
        from .config import app_dir

        path = app_dir() / "mxbridge.log"
        try:
            if path.is_file():
                import subprocess
                import sys

                if sys.platform == "win32":
                    import os

                    os.startfile(str(path))            # noqa: S606 — jurnal fayli
                else:
                    subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])  # noqa: S603,S607
        except Exception as e:  # noqa: BLE001
            log.warning("jurnalni ochib bo'lmadi: %s", e)

    def on_restart(icon, item) -> None:           # noqa: ARG001
        bridge.request_restart()

    def on_quit(icon, item) -> None:              # noqa: ARG001
        if hasattr(bridge, "request_shutdown"):
            bridge.request_shutdown()
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem(lambda item: status_text(bridge), on_status, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Boshqaruv oynasi", on_panel, default=True),
        pystray.MenuItem("Jurnalni ochish", on_logs),
        pystray.MenuItem("Qayta ulanish", on_restart),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Chiqish", on_quit),
    )
    icon = pystray.Icon("mxbridge", icon_image(), "MXBridge", menu)
    icon.run()
