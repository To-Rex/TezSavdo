#!/usr/bin/env python3
"""API bilimi bazasini (`docs/API_REGISTRY.json`) joriy kod bilan sinxronlash yoki tekshirish.

MX Agent API registri (`apps/ai_chat/api_watch.py`) hozirgi OpenAPI + yashirin API routelar + 1C turlari + qo'llanmalar
suratini oladi. `docs/API_REGISTRY.json` — oxirgi ma'lum baza; undan keyin API o'zgargan bo'lsa MX Agent o'zi
`api_changes()` orqali xabar beradi va system promptda "API O'ZGARISHLARI" bo'limi chiqadi.

API ataylab o'zgartirilgach (yangi endpoint, 1C kaliti, qo'llanma) bazani yangilash uchun:

    uv run python scripts/sync_api_registry.py

CI/tekshiruv uchun (o'zgarsa 1-kod bilan chiqadi):

    uv run python scripts/sync_api_registry.py --check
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
    parser.add_argument("--check", action="store_true", help="faqat tekshirish — faylni o'zgartirmaslik")
    args = parser.parse_args()

    import app as app_module
    from apps.ai_chat import api_watch

    cur = api_watch.manifest(app_module.app)
    base = api_watch._load_baseline()
    d = api_watch.diff(base, cur) if base else None
    if args.check:
        if d and d.get("equal"):
            print(f"OK: API_REGISTRY.json joriy kod bilan bir xil — {cur['counts']}")
            return 0
        print("API_REGISTRY.json joriy koddan farq qiladi:")
        print(api_watch.format_diff(d) if d else "(baza fayli yo'q)")
        print("Yangilash: uv run python scripts/sync_api_registry.py")
        return 1
    if d and not d.get("equal"):
        print("O'zgarishlar:")
        print(api_watch.format_diff(d))
    api_watch.save_baseline(app_module.app)
    print(f"API_REGISTRY.json yangilandi — {cur['counts']} ({api_watch.BASELINE_PATH})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
