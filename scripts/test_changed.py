#!/usr/bin/env python3
"""Faqat o'zgargan fayllarga tegishli testlarni ishga tushirish.

Kundalik ish uchun: to'liq to'plam (148 fayl, ~10–16 daqiqa) o'rniga shu skript. Fayl → test fayli
xaritasi oddiy va oshkora:

  * `tests/test_x.py` o'zgarsa — shu test;
  * `apps/<modul>/…` o'zgarsa — nomi `<modul>` bilan boshlanadigan testlar va ichida `apps.<modul>` /
    `apps/<modul>` uchraydigan testlar;
  * `templates/`, `static/`, `docs/` — fayl nomi yoki yo'li test ichida uchrasa;
  * `migrations/` — `test_migrations` (har doim); `config/` — `tenancy`/`config` ni eslatadigan testlar;
  * `scripts/` — skript nomini eslatadigan testlar.

Xavfsizlik: topilmasa JIM o'tmaydi — `--fallback full` bilan to'liq to'plamga o'tadi (standart: yo'q,
chiqish kodi 3 va aniq ko'rsatma). Reliz oldidan baribir to'liq to'plam ishlatiladi:

    PYTHON_DOTENV_DISABLED=1 MXS_TEST_POSTGRES_URL=... .venv/bin/python scripts/test_parallel.py
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
HIGH_RISK = ("apps/sale/", "apps/sync/", "apps/user/", "apps/superadmin/", "apps/passkey/", "config/",
             "migrations/", "apps/ai_chat/")

_TEST_TEXT: dict[Path, str] | None = None


def _texts() -> dict[Path, str]:
    global _TEST_TEXT
    if _TEST_TEXT is None:
        _TEST_TEXT = {}
        for path in sorted(TESTS.glob("test_*.py")):
            try:
                _TEST_TEXT[path] = path.read_text("utf-8", errors="ignore")
            except OSError:
                _TEST_TEXT[path] = ""
    return _TEST_TEXT


def _all_tests() -> list[Path]:
    return sorted(TESTS.glob("test_*.py"))


def map_tests(changed: list[str]) -> list[str]:
    """O'zgargan fayllar → test modul nomlari (tartib saqlanadi, takror yo'q)."""
    chosen: set[str] = set()
    tests = _all_tests()
    texts = _texts()
    for raw in changed:
        p = Path(raw)
        parts = p.parts
        if not parts:
            continue
        if parts[0] == "tests" and p.suffix == ".py" and p.name.startswith("test_"):
            chosen.add(p.stem)
            continue
        if parts[0] == "migrations":
            chosen.add("test_migrations")
            continue
        if parts[0] == "apps" and p.suffix == ".py" and len(parts) > 1:
            top = parts[1]
            needle_a, needle_b = f"apps.{top}", f"apps/{top}"
            for t in tests:
                if top in t.stem or needle_a in texts[t] or needle_b in texts[t]:
                    chosen.add(t.stem)
            continue
        if parts[0] in ("templates", "static", "docs") or parts[0] == "scripts":
            name = p.name
            rel = str(p)
            for t in tests:
                if name in texts[t] or rel in texts[t]:
                    chosen.add(t.stem)
            continue
        if parts[0] == "config":
            for t in tests:
                if "tenancy" in texts[t] or "config/" in texts[t] or p.name in texts[t]:
                    chosen.add(t.stem)
            continue
    # Test fayllari `test_` prefiksi bilan solishtiriladi; mavjud bo'lmaganini tashlab yuboramiz.
    known = {t.stem for t in tests}
    return sorted(name for name in chosen if name in known)


def changed_files(base: str | None) -> list[str]:
    if base:
        cmd = ["git", "diff", "--name-only", base, "--", "."]
    else:
        cmd = ["git", "diff", "--name-only", "HEAD", "--", "."]
    out = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    files = [line.strip() for line in out.stdout.splitlines() if line.strip()]
    if not base:
        untracked = subprocess.run(["git", "ls-files", "--others", "--exclude-standard"], cwd=ROOT,
                                   capture_output=True, text=True)
        files += [line.strip() for line in untracked.stdout.splitlines() if line.strip()]
    # graphify kabi generatsiya qilinadigan papkalar — test tanlashga ta'sir qilmaydi
    skip = ("graphify-out/", ".claude/", ".venv/", "__pycache__/")
    return sorted({f for f in files if not f.startswith(skip)})


def high_risk(changed: list[str]) -> list[str]:
    return [f for f in changed if any(f.startswith(prefix) for prefix in HIGH_RISK)]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Faqat o'zgarishga tegishli testlar")
    ap.add_argument("--base", default=None, help="git diff shu commit/branch bilan (masalan origin/new)")
    ap.add_argument("--list", action="store_true", help="faqat tanlangan testlarni ko'rsat")
    ap.add_argument("--fallback", choices=("none", "full"), default="none",
                    help="tegishli test topilmasa nima qilinsin (standart: none)")
    ap.add_argument("-j", "--jobs", type=int, default=0, help="parallel jarayonlar (test_parallel.py -j)")
    ap.add_argument("files", nargs="*", help="aniq fayllar (berilmasa — git o'zgarishlari)")
    args = ap.parse_args(argv)

    changed = args.files or changed_files(args.base)
    if not changed:
        print("O'zgargan fayl yo'q — test talab qilinmaydi.")
        return 0
    selected = map_tests(changed)
    risky = high_risk(changed)
    if risky:
        print("Yuqori xavfli fayllar:", ", ".join(risky))
    if not selected:
        print("O'zgargan fayllar:", ", ".join(changed[:20]))
        print("Tegishli test topilmadi.")
        if args.fallback == "full":
            selected = []
        else:
            print("Reliz oldidan to'liq to'plamni ishlating: scripts/test_parallel.py")
            return 3
    if selected:
        print(f"Tanlangan {len(selected)} test fayli:")
        for name in selected:
            print("  -", name)
    if args.list:
        return 0
    cmd = [sys.executable, "scripts/test_parallel.py"]
    if args.jobs:
        cmd += ["-j", str(args.jobs)]
    cmd += selected
    return subprocess.run(cmd, cwd=ROOT).returncode


if __name__ == "__main__":
    raise SystemExit(main())
