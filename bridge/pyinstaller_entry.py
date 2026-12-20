"""PyInstaller kirish nuqtasi — `mxbridge/__main__.py` ni paket ichidan chaqiradi.

PyInstaller `mxbridge/__main__.py` ni skript sifatida yig'sa, `from . import __version__`
kabi nisbiy importlar buziladi (`attempted relative import with no known parent package`).
Shuning uchun `.exe` shu fayldan yig'iladi: u paketni to'g'ri import qiladi.

`console=False` (oyna dasturi) da `sys.stdout` / `sys.stderr` `None` bo'ladi. `cmd` dan
chaqirilganda (`--version`, `--check`, `--probe`, `--events`, `--discover`) chiqish ko'rinishi
uchun ota-jarayon konsoliga ulanamiz; konsol bo'lmasa (Explorer'dan bosilganda) bo'sh oqim
qo'yamiz — aks holda `print()` yiqilardi. Jurnal baribir faylga yoziladi.
"""
from __future__ import annotations

import io
import multiprocessing
import sys

ATTACH_PARENT_PROCESS = -1


def _attach_console() -> bool:
    """Windows'da ota-jarayon konsoliga ulanadi (cmd / PowerShell dan chaqirilganda)."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        if not ctypes.windll.kernel32.AttachConsole(ATTACH_PARENT_PROCESS):
            return False
        sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
        sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
        sys.stdin = open("CONIN$", "r", encoding="utf-8", errors="replace")
        return True
    except Exception:  # noqa: BLE001
        return False


def _ensure_streams() -> None:
    """Konsolsiz yig'ilganda `print()` / `sys.stdout.isatty()` yiqilmasin."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    if _attach_console():
        return
    for name in ("stdout", "stderr"):
        if getattr(sys, name, None) is None:
            setattr(sys, name, io.TextIOWrapper(io.BytesIO(), encoding="utf-8", errors="replace"))
    if sys.stdin is None:
        sys.stdin = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", errors="replace")


if __name__ == "__main__":
    multiprocessing.freeze_support()
    _ensure_streams()
    from mxbridge.__main__ import main

    sys.exit(main())
