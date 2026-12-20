#!/usr/bin/env python3
"""Refactor xavfsizligi golden baseline'ini yangilash yoki tekshirish (1-bosqich).

    PYTHON_DOTENV_DISABLED=1 uv run python scripts/refresh_refactor_baseline.py
    PYTHON_DOTENV_DISABLED=1 uv run python scripts/refresh_refactor_baseline.py --check

Kundalik refactor paytida bu faylni YANGILAMA: testlar xatti-harakat o'zgarmaganini qo'riqlaydi.
Ataylab API/route o'zgarishi kiritilgandagina yangilanadi.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="faylni o'zgartirmasdan tekshirish")
    args = parser.parse_args()

    import app as app_module
    from tests import refactor_baseline_tool as tool

    current = tool.build(app_module.app)
    old = tool.load_snapshot()
    if args.check:
        if old is None:
            print(f"Baseline yo'q: {tool.GOLDEN_PATH}")
            return 1
        diffs = tool.snapshot_differences(old, current)
        if diffs:
            print("Refactor baseline o'zgargan:")
            print("\n".join(diffs))
            print("Agar o'zgarish ataylab bo'lsa: uv run python scripts/refresh_refactor_baseline.py")
            return 1
        print(f"OK: refactor baseline joriy kod bilan bir xil — {current['route_count']} route, "
              f"{len(current['openapi_ops'])} OpenAPI, {len(current['catalog_ops'])} API hujjati")
        return 0
    tool.write_snapshot(app_module.app)
    print(f"Refactor baseline yangilandi — {tool.GOLDEN_PATH} ({current['route_count']} route, "
          f"{len(current['openapi_ops'])} OpenAPI, {len(current['catalog_ops'])} API hujjati)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
