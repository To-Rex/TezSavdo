"""Bitta nusxa: ishni faqat BITTA jarayon («dvigatel») qiladi, qolgan oynalar unga ulanadi.

Muammo (2026-12-03 tekshiruvi): oyna (`.exe` ni bosish) o'zining to'liq ko'prigini ishga tushirardi.
Xizmat ham o'rnatilgan bo'lsa — bitta kalit bilan IKKI ko'prik: server bitta ko'prikka bitta
ulanishga ruxsat beradi, ular har soniyada bir-birini uzardi; ishlar ikki marta bajarilardi, sozlama
faylini ikkalasi yozardi. Xizmat yo'q bo'lsa — oynani yopish ko'prikni ham to'xtatardi.

Yechim:

  * **qulf fayli** (`mxbridge.lock`, OS darajasidagi qulf — jarayon o'lsa o'zi bo'shaydi). Qulfni olgan
    jarayon — dvigatel: ko'prik davri + lokal panel serveri. Panel manzili va tokeni `panel.json` ga
    yoziladi;
  * qulf band bo'lsa — dvigatel allaqachon ishlayapti (xizmat, tray yoki boshqa oyna): yangi oyna faqat
    shu panelni ochadi, ikkinchi ko'prik TUG'ILMAYDI. Oynani yopish xizmatni to'xtatmaydi;
  * xizmat (`--run`) qulf bo'shaguncha kutadi (masalan, oyna o'z dvigateli bilan ochiq bo'lsa) va
    keyin o'zi davom etadi.

`panel.json` dagi token — shu kompyuterdagi panel uchun. Uni o'qiy oladigan odam baribir shu kompyuterda
o'tiradi (eshik ham, terminal ham uning qo'li ostida) — bu tashqi saytdan himoya, mahalliy foydalanuvchidan
emas.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from .config import app_dir

log = logging.getLogger(__name__)

LOCK_NAME = "mxbridge.lock"
INFO_NAME = "panel.json"


class InstanceLock:
    """OS qulfi (Windows: `msvcrt.locking`, boshqalari: `fcntl.flock`). Jarayon o'lsa — o'zi bo'shaydi."""

    def __init__(self, folder: Path | None = None) -> None:
        self.path = (folder or app_dir()) / LOCK_NAME
        self._fh = None

    @property
    def held(self) -> bool:
        return self._fh is not None

    def acquire(self) -> bool:
        """Qulfni olishga urinadi (kutmaydi). `True` — shu jarayon dvigatel."""
        if self._fh is not None:
            return True
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(self.path, "a+")  # noqa: SIM115 — qulf jarayon tugaguncha ochiq turadi
        try:
            if sys.platform == "win32":
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            return False
        try:
            fh.seek(0)
            fh.truncate()
            fh.write(str(os.getpid()))
            fh.flush()
        except OSError:
            pass
        self._fh = fh
        return True

    def wait(self, stop=lambda: False, *, every: float = 5.0) -> bool:
        """Qulf bo'shaguncha kutadi (xizmat uchun). `False` — kutish to'xtatildi."""
        announced = False
        while not stop():
            if self.acquire():
                return True
            if not announced:
                log.info("boshqa MXBridge nusxasi ishlayapti — u yopilguncha kutilmoqda")
                announced = True
            time.sleep(every)
        return False

    def release(self) -> None:
        fh, self._fh = self._fh, None
        if fh is None:
            return
        try:
            if sys.platform == "win32":
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            fh.close()


# --------------------------------------------------------------------------- panel manzili


def info_path(folder: Path | None = None) -> Path:
    return (folder or app_dir()) / INFO_NAME


def write_info(*, port: int, token: str, mode: str, folder: Path | None = None) -> None:
    """Dvigatel panelining manzili — boshqa oynalar shu orqali ulanadi."""
    path = info_path(folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"port": int(port), "token": token, "pid": os.getpid(), "mode": mode,
                               "started": time.time()}), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


def read_info(folder: Path | None = None) -> dict | None:
    try:
        data = json.loads(info_path(folder).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not data.get("port") or not data.get("token"):
        return None
    return data


def clear_info(folder: Path | None = None) -> None:
    try:
        info_path(folder).unlink()
    except OSError:
        pass


def panel_url(info: dict) -> str:
    from .ui import HOST

    return f"http://{HOST}:{int(info['port'])}/?t={info['token']}"


def engine_alive(info: dict | None, *, timeout: float = 1.5) -> bool:
    """Dvigatel paneli javob beradimi (`/api/ping`)."""
    if not info:
        return False
    from .ui import HOST

    req = urllib.request.Request(f"http://{HOST}:{int(info['port'])}/api/ping",
                                 headers={"X-Token": str(info["token"])})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:      # noqa: S310 — faqat 127.0.0.1
            return resp.status == 200
    except (urllib.error.URLError, OSError, ValueError):
        return False


def wait_for_engine(*, seconds: float = 12.0, folder: Path | None = None) -> dict | None:
    """Qulf band, lekin panel hali yozilmagan (dvigatel endi ko'tarilmoqda) — biroz kutadi."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        info = read_info(folder)
        if engine_alive(info):
            return info
        time.sleep(0.4)
    return None


def remote_call(info: dict, path: str, data: dict | None = None, *, timeout: float = 30.0) -> dict:
    """Dvigatel paneliga so'rov (tray mijoz rejimida). Xato — `{"error": …}`."""
    from .ui import HOST

    url = f"http://{HOST}:{int(info['port'])}{path}"
    body = None if data is None else json.dumps(data).encode()
    req = urllib.request.Request(url, data=body, method="GET" if data is None else "POST",
                                 headers={"X-Token": str(info["token"]), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:      # noqa: S310 — faqat 127.0.0.1
            return json.loads(resp.read() or b"{}")
    except (urllib.error.URLError, OSError, ValueError) as e:
        return {"error": str(e)[:200]}


def window_command(*extra: str) -> list[str]:
    """Oynani ALOHIDA jarayonda ochish buyrug'i (tray'dan): `pywebview` asosiy ipni talab qiladi."""
    if getattr(sys, "frozen", False):
        return [sys.executable, "--desktop", *extra]
    return [sys.executable, "-m", "mxbridge", "--desktop", *extra]
