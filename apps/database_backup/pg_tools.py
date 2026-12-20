"""PostgreSQL mijoz asboblari (pg_dump, pg_restore, psql): qayerda va qanday.

Ilova ularni tartib bilan uch joydan qidiradi:
  1. PG_TOOLS_DIR (standart /app/pgtools) — build paytida scripts/pg_tools.sh
     yig'ib qo'ygan to'plam, o'z kutubxonalari bilan (LD_LIBRARY_PATH);
  2. PATH dagi odatiy o'rnatma;
  3. /usr/lib/postgresql/<eng yangi versiya>/bin.

HOZIRCHA (2026-09-08 qarori): pg_dump / postgresql-client HECH QAYERDA
O'RNATILMAYDI — na build paytida, na runtime'da. Sabab: provayder tarmog'i
apt/pgdg mirror'lariga sekin, o'rnatish deploy va startupni 10–20 daqiqa
ushlab turar edi. Ilova asboblarsiz to'liq ishlaydi; faqat admin paneldagi
zaxira nusxa (export/import) asbob topilmasa tushunarli xato qaytaradi.

Keyinroq yoqish uchun: build'da — docs/DEPLOY.md dagi railpack.json namunasi;
runtime'da fonda — PG_TOOLS_AUTO_INSTALL=1 (ilova baribir kutmaydi). Holat
`install_status()` da; o'rnatish ketayotganda endpoint'lar 503 qaytaradi.
"""
import glob
import logging
import os
import platform
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PG_TOOLS_DIR = os.getenv("PG_TOOLS_DIR", "/app/pgtools")
INSTALL_SCRIPT = PROJECT_ROOT / "scripts" / "pg_tools.sh"
# Standart: o'chiq. Faqat aniq PG_TOOLS_AUTO_INSTALL=1 berilganda fonda o'rnatadi.
AUTO_INSTALL = os.getenv("PG_TOOLS_AUTO_INSTALL", "0").strip().lower() in ("1", "true", "yes", "on")
TOOLS = ("pg_dump", "pg_restore", "psql")
REQUIRED = ("pg_dump", "pg_restore")

_lock = threading.Lock()
_state: dict = {"status": "idle", "started_at": None, "finished_at": None, "log": None, "message": ""}


def _version_key(path: str) -> int:
    try:
        return int(Path(path).parts[-3])
    except (ValueError, IndexError):
        return 0


def find_tool(name: str) -> str | None:
    """Asbobning to'liq yo'li yoki None."""
    bundled = Path(PG_TOOLS_DIR) / "bin" / name
    if bundled.is_file() and os.access(bundled, os.X_OK):
        return str(bundled)
    found = shutil.which(name)
    if found:
        return found
    for candidate in sorted(glob.glob(f"/usr/lib/postgresql/*/bin/{name}"), key=_version_key, reverse=True):
        if os.access(candidate, os.X_OK):
            return candidate
    return None


def tool_env(tool_path: str, base: dict | None = None) -> dict:
    """Asbobni ishga tushirish muhiti: to'plamdan bo'lsa LD_LIBRARY_PATH qo'shiladi."""
    env = dict(os.environ if base is None else base)
    bundled_bin = str(Path(PG_TOOLS_DIR) / "bin")
    if tool_path.startswith(bundled_bin + os.sep):
        lib = str(Path(PG_TOOLS_DIR) / "lib")
        current = env.get("LD_LIBRARY_PATH", "")
        env["LD_LIBRARY_PATH"] = f"{lib}:{current}" if current else lib
    return env


def tools_present() -> bool:
    return all(find_tool(t) for t in REQUIRED)


def install_status() -> dict:
    with _lock:
        snapshot = dict(_state)
    snapshot["present"] = tools_present()
    snapshot["dir"] = PG_TOOLS_DIR
    snapshot["found"] = {t: find_tool(t) for t in TOOLS}
    snapshot["auto_install"] = AUTO_INSTALL
    return snapshot


def start_background_install(reason: str = "startup") -> bool:
    """Asboblar yo'q bo'lsa fonda o'rnatishni boshlaydi va DARHOL qaytadi.

    True — boshlandi; False — kerak emas (bor), mumkin emas (Linux emas,
    skript yo'q, o'chirilgan) yoki allaqachon ketmoqda.
    """
    if tools_present():
        return False
    if platform.system() != "Linux" or not AUTO_INSTALL or not INSTALL_SCRIPT.is_file():
        return False
    with _lock:
        if _state["status"] == "running":
            return False
        _state.update(status="running", started_at=time.time(), finished_at=None,
                      message=f"started ({reason})")
    threading.Thread(target=_run, name="pg-tools-install", daemon=True).start()
    return True


def _run() -> None:
    log_path = Path(tempfile.gettempdir()) / "pg_tools_install.log"
    cmd = ["bash", str(INSTALL_SCRIPT), PG_TOOLS_DIR]
    if shutil.which("nice"):
        cmd = ["nice", "-n", "19"] + cmd
    try:
        with open(log_path, "ab") as log:
            proc = subprocess.Popen(
                cmd, stdout=log, stderr=subprocess.STDOUT, cwd=str(PROJECT_ROOT),
                env={**os.environ, "PG_TOOLS_DIR": PG_TOOLS_DIR}, stdin=subprocess.DEVNULL,
            )
            proc.wait()
        ok = tools_present()
        with _lock:
            _state.update(
                status="done" if ok else "failed", finished_at=time.time(), log=str(log_path),
                message=(f"pg_dump ready: {find_tool('pg_dump')}" if ok
                         else f"install script finished without pg_dump (see {log_path})"),
            )
        print(f"[{'+' if ok else '!'}] pg tools: {_state['message']}")
    except Exception as e:  # noqa: BLE001 — fon ishi ilovaga ta'sir qilmasin
        with _lock:
            _state.update(status="failed", finished_at=time.time(), log=str(log_path),
                          message=f"install error: {e}")
        print(f"[!] pg tools: install error: {e}")
