"""Testlarni parallel ishga tushirish — har test fayli alohida jarayonda.

Ketma-ket `unittest discover` ~11 daqiqa oladi: vaqtning ko'pi testning o'ziga emas, har test o'zi uchun
yangi Postgres bazalarini yaratib 100+ migratsiyani boshidan o'tkazishiga ketadi. Ikki tezlatgich:

  * fayllar bir vaqtda (`-j`, standart — protsessorlar soni, ko'pi bilan 8). Testlar bir-biriga xalaqit
    bermaydi: har biri o'z bazasini tasodifiy nom bilan yaratadi;
  * shablon baza: avval BITTA bazaga haqiqiy migratsiya o'tkaziladi, keyin har yangi bo'sh baza undan
    nusxalanadi (`tests/_fast_schema.py`). `test_migrations` (migratsiyaning o'zi) shablonsiz ishlaydi.
    `--no-template` — hammasi haqiqiy migratsiya bilan.

    PYTHON_DOTENV_DISABLED=1 JWT_SECRET_KEY=test-only \\
    DATABASE_URL=postgresql+asyncpg://postgres@127.0.0.1:54329/postgres \\
    CONTROL_DATABASE_URL=postgresql+asyncpg://postgres@127.0.0.1:54329/postgres \\
    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \\
        uv run python scripts/test_parallel.py [-j 8] [test_fitness test_kitchen ...]

Argument berilsa — faqat nomi shu so'z bilan boshlangan fayllar. Natija: har fayl bo'yicha qisqa qator,
yiqilganlarning to'liq chiqishi va jami. Chiqish kodi 0 — hammasi o'tdi.

Xavfsizlik: `MXS_TEST_POSTGRES_URL` faqat shu kompyuterdagi bazaga (127.0.0.1 / localhost) bo'lsa ishlaydi va
`.env` o'qilmasligi shart (`PYTHON_DOTENV_DISABLED=1`) — `.env` da ishlab chiqarish manzillari turadi.
Lokal Postgres'da `max_connections` kamida 300 bo'lsin (8 jarayon bir vaqtda bazalar ochadi).
"""
from __future__ import annotations

import argparse
import asyncio
import os
import uuid
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
RAN_RE = re.compile(r"^Ran (\d+) tests? in", re.M)
SUMMARY_RE = re.compile(r"^(OK|FAILED)\b.*$", re.M)
#: migratsiyaning o'zini tekshiradi — shablon ishlatilmaydi
NO_TEMPLATE = ("test_migrations",)
def _guard() -> None:
    """Ishlab chiqarish bazasiga tegib ketmaslik uchun."""
    if os.environ.get("PYTHON_DOTENV_DISABLED", "").strip() not in ("1", "true", "yes"):
        sys.exit("PYTHON_DOTENV_DISABLED=1 kerak — aks holda testlar `.env` (prod manzillari) ni o'qiydi")
    for name in ("MXS_TEST_POSTGRES_URL", "DATABASE_URL", "CONTROL_DATABASE_URL"):
        value = os.environ.get(name, "")
        if value and (urlparse(value.replace("+asyncpg", "")).hostname or "") not in LOCAL_HOSTS:
            sys.exit(f"{name} faqat lokal bazaga bo'lishi kerak (hozir: {urlparse(value).hostname})")


def _modules(prefixes: list[str]) -> list[Path]:
    files = sorted(TESTS.glob("test_*.py"))
    if prefixes:
        files = [f for f in files if any(f.stem.startswith(p) for p in prefixes)]
    # og'ir (katta) fayllar birinchi — oxirida bitta uzun fayl yolg'iz qolmasin
    return sorted(files, key=lambda f: f.stat().st_size, reverse=True)


def _run(path: Path, unit: str, template: str | None) -> tuple[Path, int, float, str]:
    started = time.monotonic()
    env = os.environ.copy()
    if template and not path.stem.startswith(NO_TEMPLATE):
        env["MXS_TEST_DB_TEMPLATE"] = template
        cmd = [sys.executable, "-m", "tests._fast_schema", *unit.split()]
    else:
        env.pop("MXS_TEST_DB_TEMPLATE", None)
        cmd = [sys.executable, "-m", "unittest", *unit.split()]
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, env=env)
    return path, proc.returncode, time.monotonic() - started, (proc.stdout or "") + (proc.stderr or "")


def _admin_url() -> str | None:
    url = os.environ.get("MXS_TEST_POSTGRES_URL", "")
    if not url:
        return None
    from sqlalchemy.engine import make_url
    return make_url(url).set(drivername="postgresql+asyncpg").render_as_string(hide_password=False)


async def _make_template() -> str | None:
    """Shablon baza: bo'sh baza + HAQIQIY `migrate_database` (Alembic head) — bir marta."""
    admin_url = _admin_url()
    if admin_url is None:
        return None
    sys.path.insert(0, str(ROOT))
    from sqlalchemy import text
    from sqlalchemy.engine import make_url
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    from config import tenancy

    name = f"mxs_tpl_{uuid.uuid4().hex[:10]}"
    admin = create_async_engine(admin_url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    try:
        async with admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
    finally:
        await admin.dispose()
    await tenancy.migrate_database(make_url(admin_url).set(database=name).render_as_string(hide_password=False))
    await tenancy.dispose_all()
    return name


async def _drop_template(name: str) -> None:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    admin = create_async_engine(_admin_url(), isolation_level="AUTOCOMMIT", poolclass=NullPool)
    try:
        async with admin.connect() as conn:
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    finally:
        await admin.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Testlarni parallel ishga tushirish")
    parser.add_argument("-j", "--jobs", type=int, default=min(8, os.cpu_count() or 4))
    parser.add_argument("--no-template", action="store_true", help="shablonsiz — har bazaga haqiqiy migratsiya")
    parser.add_argument("prefixes", nargs="*", help="faqat shu nom bilan boshlangan test fayllari")
    args = parser.parse_args(argv)
    _guard()
    files = _modules(args.prefixes)
    if not files:
        print("Test fayli topilmadi")
        return 1
    started = time.monotonic()
    template = None if args.no_template else asyncio.run(_make_template())
    print(f"{len(files)} fayl, {args.jobs} jarayon" + (f", shablon tayyor ({time.monotonic() - started:.0f} s)"
                                                       if template else ", shablonsiz"), flush=True)
    total, failed = 0, []
    try:
        results = _run_all(files, args.jobs, template)
    finally:
        if template:
            asyncio.run(_drop_template(template))
    for path, code, seconds, output in results:
        ran = RAN_RE.search(output)
        total += int(ran.group(1)) if ran else 0
        if code != 0:
            failed.append((path, output))
    names = sorted({p.stem for p, _ in failed})
    for path, output in failed:
        print("\n" + "=" * 100 + f"\n{path.stem}\n" + "=" * 100)
        print(output[-12000:])
    print(f"\nJami: {total} test, {len(files)} fayl, {time.monotonic() - started:.0f} soniya — "
          + ("HAMMASI O'TDI" if not failed else f"{len(names)} faylda xato: " + ", ".join(names)))
    return 0 if not failed else 1


def _run_all(files: list[Path], jobs: int, template: str | None) -> list:
    results = []
    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        # fayl bo'linmaydi: meros olingan testlar faqat butun modul bilan ishlaydi
        futures = [pool.submit(_run, f, f"tests.{f.stem}", template) for f in files]
        for future in as_completed(futures):
            path, code, seconds, output = future.result()
            ran = RAN_RE.search(output)
            count = int(ran.group(1)) if ran else 0
            summary = SUMMARY_RE.findall(output)
            status = "OK" if code == 0 else "XATO"
            print(f"{status:4} {seconds:6.1f}s {count:4} ta  {path.stem}"
                  + ("" if code == 0 else f"  ({summary[-1] if summary else 'yiqildi'})"), flush=True)
            results.append((path, code, seconds, output))
    return results


if __name__ == "__main__":
    sys.exit(main())
