"""Telegram Mini App `initData` tekshiruvi (Telegram hujjati: «Validating data received via the Mini App»).

`initData` — Telegram do'kon ilovasini ochganda beradigan imzolangan satr (`user`, `auth_date`, `hash`, …).
Kalit: `secret = HMAC_SHA256(key="WebAppData", msg=bot_token)`; `hash = HMAC_SHA256(key=secret, msg=data_check_string)`,
bu yerda `data_check_string` — `hash` dan boshqa hamma juftlar, kalit bo'yicha saralangan, `\n` bilan ulangan.
Imzo to'g'ri bo'lsa ma'lumot shu botdan (token egasidan) kelgan; `auth_date` eskirgan bo'lsa rad etiladi.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Optional
from urllib.parse import parse_qsl

MAX_AGE_SECONDS = 24 * 3600


class InitDataError(Exception):
    pass


def sign(token: str, pairs: dict[str, str]) -> str:
    """Testlar va tekshiruv uchun: juftlar → hash (hex)."""
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    return hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()


def verify(init_data: str, token: str, *, max_age: int = MAX_AGE_SECONDS, now: Optional[float] = None) -> dict:
    """Imzoni tekshiradi → {"user": {...}, "auth_date": int, "start_param": …}. Xato — InitDataError."""
    if not init_data or len(init_data) > 8192:
        raise InitDataError("initData yo'q")
    pairs = dict(parse_qsl(init_data, keep_blank_values=True, strict_parsing=False))
    got = pairs.pop("hash", "")
    if not got or not hmac.compare_digest(sign(token, pairs), got):
        raise InitDataError("initData imzosi noto'g'ri")
    try:
        auth_date = int(pairs.get("auth_date") or 0)
    except ValueError:
        raise InitDataError("auth_date noto'g'ri") from None
    if not auth_date or (now if now is not None else time.time()) - auth_date > max_age:
        raise InitDataError("initData eskirgan — ilovani qayta oching")
    try:
        user = json.loads(pairs.get("user") or "{}")
    except ValueError:
        raise InitDataError("user noto'g'ri") from None
    if not isinstance(user, dict) or not user.get("id"):
        raise InitDataError("Foydalanuvchi aniqlanmadi")
    return {"user": user, "auth_date": auth_date, "start_param": pairs.get("start_param")}
