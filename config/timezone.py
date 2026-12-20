"""Ilovaning vaqt zonasi — konteyner sozlamasidan mustaqil.

Docker konteyneri host'ning vaqt zonasini olmaydi: `TZ` berilmasa Python
`datetime.now()` ham, Postgres `now()` ham UTC da ishlaydi, kassa esa
`sold_at`ni mahalliy (Toshkent) vaqt bilan yuboradi — 5 soatlik farq
hisobot oynalari, loglar va admin sahifalarida ko'rinib turadi. Bu modul
ilova ishga tushishi bilan (config paketi import qilinganda, birinchi
`datetime.now()` dan oldin) jarayon zonasini `APP_TIMEZONE` (sukut
Asia/Tashkent) ga o'rnatadi va har bir Postgres ulanishiga ham shu zonani
beradi (`SET timezone`), shunda `datetime.now()` va SQL `now()` bir soatda
yuradi. Dokploy'da `TZ` berilgan bo'lsa ham zarar qilmaydi — ustun
`APP_TIMEZONE`, u bo'lmasa `TZ`, u ham bo'lmasa Asia/Tashkent.
"""
from __future__ import annotations

import os
import time

APP_TIMEZONE: str = os.getenv("APP_TIMEZONE") or os.getenv("TZ") or "Asia/Tashkent"

# asyncpg: har ulanishda `SET timezone` — SQL `now()` / `CURRENT_TIMESTAMP` shu zonada
# Bitta SQL bayonoti uchun eng ko'p vaqt (ms). Osilib qolgan yoki juda og'ir so'rov
# tenant pool'idagi ulanishni cheksiz band qilmasin: 60 s dan keyin Postgres uni
# to'xtatadi (xato qaytadi, ilova ishlayveradi). 0 — chegarasiz. Indeks qurish,
# migratsiya va tozalash o'z ulanishida chegarani 0 qiladi (config/tenancy.py,
# apps/mxik/indexes.py, apps/*/reset.py).
try:
    DB_STATEMENT_TIMEOUT_MS = int(os.getenv("DB_STATEMENT_TIMEOUT_MS", "60000") or 0)
except ValueError:
    DB_STATEMENT_TIMEOUT_MS = 60000
_SERVER_SETTINGS = {"timezone": APP_TIMEZONE}
if DB_STATEMENT_TIMEOUT_MS > 0:
    _SERVER_SETTINGS["statement_timeout"] = str(DB_STATEMENT_TIMEOUT_MS)
TZ_CONNECT_ARGS = {"server_settings": _SERVER_SETTINGS}


def install() -> str:
    """Jarayon zonasini o'rnatadi (bir marta, import paytida). Qaytadi: zona nomi."""
    os.environ["TZ"] = APP_TIMEZONE
    if hasattr(time, "tzset"):
        time.tzset()
    return APP_TIMEZONE


install()
