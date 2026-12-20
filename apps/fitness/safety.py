"""Fitnes xavfsizlik va biznes-qoidalari — bitta joyda (xato manbalari yopilgan).

Bu modul 2026-12-01 topilgan yetti jiddiy xatoni tuzatadi (egasining talabi). Har bir funksiya
**faqat sof mantiq** — baza yo'q (test oson), chaqiruvchida baza ishlari.

| # | Xato | Tuzatish |
|---|---|---|
| 1 | Direktor PIN `1234` kodda qotib qolgan, xato matnida ochiq | `override.py` — sozlamada saqlanadi, xesh, urinish chegarasi, audit; **PIN berilmagan bo'lsa override BUTUNLAY yopiq** |
| 2 | 0 so'm to'langan abonementda qarz yozilmaydi | `subscription_lines` — qarz HAR DOIM `sales` orqali (DEBT qatori bilan), 0 to'lovda ham |
| 3 | Chegirma rad etilganda qarz ikkinchi marta ayiriladi | chegirma tasdig'i butunlay olib tashlangan (2026-12-04) — rad etish yo'q |
| 4 | Menejer o'z chegirma so'rovini o'zi tasdiqlaydi | chegirma tasdig'i butunlay olib tashlangan (2026-12-04) |
| 5 | Muzlatish tugamaydi; kelajak sanaga muzlatish darhol bloklaydi | `freeze_state` — tugagan muzlatish o'zi ochiladi, kelajakdagisi kutadi |
| 6 | Qaytarishda qarz qaytarilmaydi (`paid_amount = 0` keyin qo'shiladi) | tasdiq orqali qaytarish yo'li olib tashlangan; storno — `cancel_sale` |
| 7 | Muzlatilgan bekor qilingan abonement `FROZEN` da qoladi | `refresh_status` CANCELLED ni ustun qiladi |
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Optional

ZERO = Decimal("0")

# ---------------------------------------------------------------------------
# 1. Direktor PIN — sozlamada, xesh, cheklangan urinish
# ---------------------------------------------------------------------------

PIN_MIN_LENGTH = 4
PIN_MAX_LENGTH = 12
PIN_MAX_FAILS = 5
PIN_LOCK_MINUTES = 15


def hash_pin(pin: str, salt: Optional[str] = None) -> str:
    """PIN xeshi: `pbkdf2_sha256$<iteratsiya>$<salt>$<hex>`. Salt berilmasa tasodifiy."""
    salt = salt or secrets.token_hex(16)
    iterations = 200_000
    digest = hashlib.pbkdf2_hmac("sha256", str(pin).encode("utf-8"), salt.encode("utf-8"), iterations)
    return f"pbkdf2_sha256${iterations}${salt}${digest.hex()}"


def verify_pin(pin: str, stored: Optional[str]) -> bool:
    """PIN xeshini tekshiradi. Xesh yo'q/bo'sh — hech qachon `True` emas (override yopiq)."""
    if not stored:
        return False
    try:
        algo, iterations, salt, expected = str(stored).split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", str(pin or "").encode("utf-8"), salt.encode("utf-8"), int(iterations)
        ).hex()
        return hmac.compare_digest(digest, expected)
    except (ValueError, TypeError):
        return False


def validate_pin(pin: str) -> Optional[str]:
    """Yangi PIN validatsiyasi: faqat raqamlar, uzunlik chegarasida. Xato kodi yoki None."""
    text = str(pin or "").strip()
    if not text.isdigit():
        return "invalid_pin"
    if not (PIN_MIN_LENGTH <= len(text) <= PIN_MAX_LENGTH):
        return "invalid_pin"
    if text == "0" * len(text):
        return "weak_pin"
    return None


@dataclass
class PinState:
    """PIN urinishlari holati (sozlamada saqlanadi)."""
    fails: int = 0
    locked_until: Optional[datetime] = None


def pin_locked(state: PinState, now: datetime) -> bool:
    return state.locked_until is not None and state.locked_until > now


def after_pin_attempt(state: PinState, ok: bool, now: datetime) -> PinState:
    """Muvaffaqiyatli urinish — hisob nolga; xato — qo'shiladi; {PIN_MAX_FAILS} dan keyin
    {PIN_LOCK_MINUTES} daqiqaga qulflanadi."""
    if ok:
        return PinState(0, None)
    fails = state.fails + 1
    if fails >= PIN_MAX_FAILS:
        return PinState(0, now + timedelta(minutes=PIN_LOCK_MINUTES))
    return PinState(fails, None)


# ---------------------------------------------------------------------------
# 2. Abonement to'lovi — qarz HAR DOIM yoziladi (0 to'lovda ham)
# ---------------------------------------------------------------------------

@dataclass
class SubscriptionSplits:
    """Abonement sotuvining to'lov qatorlari: naqd/karta/o'tkazma + DEBT (qarz)."""
    cash: Decimal = ZERO
    card: Decimal = ZERO
    transfer: Decimal = ZERO
    debt: Decimal = ZERO

    @property
    def paid(self) -> Decimal:
        return self.cash + self.card + self.transfer

    @property
    def total(self) -> Decimal:
        return self.paid + self.debt


def subscription_lines(
    *, total_price: Decimal, paid_now: Decimal, method: str = "cash"
) -> SubscriptionSplits:
    """To'lovni qatorlarga bo'ladi — **qarz ALOHIDA DEBT qatori** (0 to'lovda ham).

    Eski xato: `paid_amount > 0` bo'lsagina sotuv yaratilardi → 0 to'lovda qarz yo'qolardi.
    Endi sotuv HAR DOIM yaratiladi; qolgan qism `DEBT` qatori bo'lib mijoz balansiga (mavjud
    `create_sale_idempotent` orqali) tushadi.
    """
    total = max(ZERO, Decimal(total_price or 0))
    paid = max(ZERO, min(Decimal(paid_now or 0), total))
    debt = total - paid
    m = (method or "cash").strip().lower()
    out = SubscriptionSplits(debt=debt)
    if m in ("card", "terminal", "karta"):
        out.card = paid
    elif m in ("transfer", "p2p", "o'tkazma"):
        out.transfer = paid
    else:
        out.cash = paid
    return out


# ---------------------------------------------------------------------------
# 5. Muzlatish holati — tugagani o'zi ochiladi, kelajakdagisi kutadi
# ---------------------------------------------------------------------------

@dataclass
class FreezeState:
    """Muzlatish holati: aktiv / tugagan / kelajakda."""
    active: bool = False
    upcoming: bool = False
    expired: bool = False


def freeze_state(
    freezes: list[tuple[date, Optional[date], Optional[datetime]]], today: date
) -> FreezeState:
    """Muzlatishlar ro'yxatidan (start, end, ended_at) hozirgi holat.

    * bugun `start ≤ today ≤ end` va `ended_at` yo'q → **aktiv** (kirish yopiq);
    * `start > today` → **kelajakda** (bugun BLOKLAMAYDI — avvalgi xato bloklardi);
    * `end < today` yoki `ended_at` bor → **tugagan** (avtomatik ochiladi — avvalgi xato
      `FROZEN` da qolib ketardi).
    """
    active = soon = expired = False
    for start, end, ended_at in freezes:
        if ended_at is not None:
            expired = True
            continue
        if start > today:
            soon = True
            continue
        if end is None or end >= today:
            active = True
        else:
            expired = True
    return FreezeState(active=active, upcoming=soon, expired=expired)


# ---------------------------------------------------------------------------
# 7. Holat ustuvorligi — CANCELLED hamma narsadan ustun
# ---------------------------------------------------------------------------

def status_after_cancel(current: str) -> str:
    """Bekor qilingan abonement `cancelled` da qoladi (frozen/active bo'lib turmaydi)."""
    return "cancelled"


def next_status(*, current: str, frozen_active: bool,
                start_date: Optional[date], end_date: Optional[date],
                visits_left: Optional[int], today: date) -> str:
    """Holatni qayta hisoblash — CANCELLED hech qachon o'zgarmaydi (§5 tartibi)."""
    if current == "cancelled":
        return "cancelled"
    if frozen_active:
        return "frozen"
    if start_date is None:
        return "pending"
    if visits_left is not None and visits_left <= 0:
        return "exhausted"
    if end_date is not None and (end_date - today).days < 0:
        return "expired"
    return "active"
