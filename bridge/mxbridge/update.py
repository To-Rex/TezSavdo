"""«Dastur yangilanishlari» orqali yangilanish (K32).

Backend'dagi mavjud yo'l (`apps/desktop_update/`): `GET /api/v1/app/version?app=fitbridge` →
`{version, url, sha256, size_bytes}`. Ko'prik:

  * ishga tushganda va bir necha soatda bir marta tekshiradi;
  * `sha256` ni tekshiradi (mos kelmasa — yangilamaydi);
  * navbat bo'sh paytda almashadi, xizmat qayta turadi;
  * yangi versiya ishga tushmasa — eskisiga qaytadi.
"""
from __future__ import annotations

import hashlib
import logging
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import httpx

from . import __version__

log = logging.getLogger(__name__)

APP_KEY = "mxbridge"
CHECK_EVERY = 6 * 3600          # bir necha soatda bir marta
BACKUP_NAME = "MxBridge.old.exe"


@dataclass
class Release:
    version: str
    url: str
    sha256: str = ""
    size_bytes: int = 0


def _parts(value: str) -> list[int]:
    return [int(p) for p in str(value or "").replace("-", ".").split(".") if p.isdigit()]


def is_newer(remote: str, local: str = __version__) -> bool:
    """Versiya taqqoslash: `0.10.0` > `0.9.9` (satr bo'yicha emas)."""
    r, l = _parts(remote), _parts(local)
    for i in range(max(len(r), len(l))):
        a = r[i] if i < len(r) else 0
        b = l[i] if i < len(l) else 0
        if a != b:
            return a > b
    return False


def fetch_latest(server_url: str, *, timeout: float = 20.0) -> Release | None:
    """Serverdan oxirgi relizni so'raydi. Xato / reliz yo'q — `None`."""
    base = server_url.rstrip("/")
    try:
        resp = httpx.get(f"{base}/api/v1/app/version", params={"app": APP_KEY}, timeout=timeout)
        if resp.status_code != 200:
            return None
        data = resp.json()
    except (httpx.HTTPError, ValueError) as e:
        log.debug("yangilanish tekshiruvi: %s", e)
        return None
    version = str(data.get("version") or "")
    if not version:
        return None
    url = str(data.get("url") or data.get("download_url") or "")
    if url.startswith("/"):
        url = base + url
    if not url:
        return None
    return Release(version=version, url=url, sha256=str(data.get("sha256") or ""),
                   size_bytes=int(data.get("size_bytes") or 0))


def download(release: Release, target: Path, *, timeout: float = 120.0) -> bool:
    """Faylni yuklab oladi va `sha256` ni tekshiradi. Mos kelmasa — fayl o'chiriladi."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".part")
    digest = hashlib.sha256()
    try:
        with httpx.stream("GET", release.url, timeout=timeout, follow_redirects=True) as resp:
            if resp.status_code != 200:
                log.warning("yangilanish yuklanmadi: %s", resp.status_code)
                return False
            with tmp.open("wb") as fh:
                for chunk in resp.iter_bytes(65536):
                    fh.write(chunk)
                    digest.update(chunk)
    except httpx.HTTPError as e:
        log.warning("yangilanish yuklanmadi: %s", e)
        tmp.unlink(missing_ok=True)
        return False
    if release.sha256 and digest.hexdigest().lower() != release.sha256.lower():
        log.warning("yangilanish sha256 mos kelmadi — o'chirildi")
        tmp.unlink(missing_ok=True)
        return False
    if release.size_bytes and tmp.stat().st_size != release.size_bytes:
        log.warning("yangilanish hajmi mos kelmadi — o'chirildi")
        tmp.unlink(missing_ok=True)
        return False
    os.replace(tmp, target)
    return True


def install_target() -> Path:
    """Yangi `.exe` qayerga qo'yiladi — ishlab turgan faylning yoniga."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve()
    return Path.cwd() / "dist" / "MxBridge.exe"


def apply_update(new_file: Path, target: Path) -> bool:
    """Eski faylni zaxiralab, yangisini qo'yadi. Qayta ishga tushirish chaqiruvchida (K32)."""
    if not new_file.is_file():
        return False
    backup = target.with_name(BACKUP_NAME)
    try:
        if target.is_file():
            shutil.copy2(target, backup)
        shutil.copy2(new_file, target)
    except OSError as e:
        log.error("yangilanishni qo'llab bo'lmadi: %s", e)
        return False
    return True


def rollback(target: Path) -> bool:
    """Yangi versiya ishga tushmasa — eskisini qaytaradi."""
    backup = target.with_name(BACKUP_NAME)
    if not backup.is_file():
        return False
    try:
        shutil.copy2(backup, target)
        return True
    except OSError as e:
        log.error("orqaga qaytarish muvaffaqiyatsiz: %s", e)
        return False


def relaunch(target: Path) -> None:
    """Xizmatni qayta ishga tushirish (Windows'da xizmat menejeri orqali)."""
    if sys.platform == "win32":
        subprocess.Popen(["sc", "stop", "MXBridge"], shell=False)      # noqa: S603,S607
        subprocess.Popen(["sc", "start", "MXBridge"], shell=False)     # noqa: S603,S607
    else:
        log.info("qayta ishga tushirish faqat Windows xizmatida")
