"""Ro'yxat sahifalarining yuqori chegarasi.

`limit` parametri bor endpointlar mijoz so'ragan sonni beradi, lekin
`API_MAX_PAGE` (standart 5000) dan oshirmaydi: `?limit=10000000` butun
jadvalni xotiraga tortib, bazaning ulanishini band qilib qo'ymasin.
Katta son rad etilmaydi (422 emas) — jimgina chegaraga tushiriladi,
shuning uchun mavjud mijozlar avvalgidek ishlayveradi.
"""
from __future__ import annotations

import os


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, "") or default)
    except ValueError:
        return default


MAX_PAGE = max(100, _env_int("API_MAX_PAGE", 5000))


def clamp_limit(limit: int | None, ceiling: int | None = None) -> int:
    """1 ≤ limit ≤ ceiling (standart `MAX_PAGE`). None/0/manfiy — 1 ga tortiladi
    (avval ham 0 hech narsa qaytarmasdi; endi eng kamida 1 qator so'raladi)."""
    top = ceiling if ceiling is not None else MAX_PAGE
    try:
        value = int(limit) if limit is not None else top
    except (TypeError, ValueError):
        value = top
    if value < 1:
        value = 1
    return min(value, top)
