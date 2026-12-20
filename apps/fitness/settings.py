"""Fitnes biznes-qoidalarining sozlamalari (§16).

`fitness_settings.values` (JSONB) ustidan o'qiladi; yo'q kalit — `DEFAULTS` dan. Har qiymat
`clamp` bilan chegaralanadi — noto'g'ri raqam kassalarga/panelga tushmaydi.
"""
from __future__ import annotations

from dataclasses import dataclass

# §16 jadvali — kalit, standart qiymat, tur, izoh
# Maxfiy qiymatlar — `normalize`/`validate` dan o'tmaydi, alohida saqlanadi
SECRET_KEYS: tuple[str, ...] = ("override_pin_hash", "override_pin_fails", "override_pin_locked_until")

# Mantiqiy (ha/yo'q) kalitlar — son sifatida chegaralanmaydi va `FitnessRules` ga o'tmaydi
BOOL_KEYS: tuple[str, ...] = ("face_enabled",)
#: `FitnessRules` ga tegishli bo'lmagan, faqat sozlamada turadigan sonlar
EXTRA_KEYS: tuple[str, ...] = ("face_keep_days", "face_event_days", "passage_gap_minutes",
                               "event_photo_mode", "event_photo_days")

DEFAULTS: dict[str, object] = {
    "expiring_days": 3,
    "expiring_visits": 2,
    "reception_discount_limit": 10,
    "freeze_min_days": 3,
    "freeze_max_days": 30,
    "freeze_total_days": 60,
    "debt_term_days": 14,
    "debt_allow_percent": 50,
    "repeat_visit_hours": 3,
    "auto_checkout_hours": 3,
    "first_visit_wait_days": 30,
    # Yuz terminali (docs/FITNESS_FACE_TERMINAL.md, B1) — STANDART O'CHIQ (Q1)
    "face_enabled": False,
    "face_keep_days": 30,          # yopiq turgan odam terminalda necha kun qoladi
    "face_event_days": 90,         # hodisalar jurnali necha kun saqlanadi
    # «Kirish va chiqish» terminali (`passage.py`): kirgandan / chiqqandan keyin shuncha daqiqa ichidagi
    # skaner takroriy hisoblanadi (kamera oldida turgan odam bir necha marta o'qiladi)
    "passage_gap_minutes": 1,
    # Hodisa suratlari (`event_photos.py`): 0 — yo'q, 1 — faqat notanish va rad etilgan (standart),
    # 2 — barcha o'tishlar ham; necha kun saqlanadi
    "event_photo_mode": 1,
    "event_photo_days": 30,
}

# (min, max) — validatsiya uchun
LIMITS: dict[str, tuple[float, float]] = {
    "expiring_days": (0, 90),
    "expiring_visits": (0, 100),
    "reception_discount_limit": (0, 100),
    "freeze_min_days": (1, 90),
    "freeze_max_days": (1, 365),
    "freeze_total_days": (1, 365),
    "debt_term_days": (0, 365),
    "debt_allow_percent": (0, 100),
    "repeat_visit_hours": (0, 48),
    "auto_checkout_hours": (1, 48),
    "first_visit_wait_days": (0, 365),
    "face_keep_days": (1, 365),
    "face_event_days": (7, 3650),
    "passage_gap_minutes": (0, 30),
    "event_photo_mode": (0, 2),
    "event_photo_days": (1, 365),
}

LABELS: dict[str, str] = {
    "expiring_days": "«Tugayotgan» — qolgan kun",
    "expiring_visits": "«Tugayotgan» — qolgan tashrif",
    "reception_discount_limit": "Sotuv (POS) chegirma chegarasi, %",
    "freeze_min_days": "Muzlatish — eng kam kun",
    "freeze_max_days": "Muzlatish — eng ko'p kun",
    "freeze_total_days": "Jami muzlatish chegarasi, kun",
    "debt_term_days": "Qarz muddati, kun",
    "debt_allow_percent": "Qarz bilan kirish chegarasi, %",
    "repeat_visit_hours": "Takroriy kirish, soat",
    "auto_checkout_hours": "Avtomatik chiqish, soat",
    "first_visit_wait_days": "«Birinchi tashrifdan» kutish, kun",
    "face_enabled": "Yuz terminali yoqilgan",
    "face_keep_days": "Yopiq a'zo terminalda necha kun turadi",
    "face_event_days": "Terminal hodisalari necha kun saqlanadi",
    "passage_gap_minutes": "Bitta terminal: takroriy skaner, daqiqa",
    "event_photo_mode": "Hodisa suratlari",
    "event_photo_days": "Hodisa suratlari necha kun saqlanadi",
}


@dataclass(frozen=True)
class FitnessRules:
    expiring_days: int = 3
    expiring_visits: int = 2
    reception_discount_limit: int = 10
    freeze_min_days: int = 3
    freeze_max_days: int = 30
    freeze_total_days: int = 60
    debt_term_days: int = 14
    debt_allow_percent: int = 50
    repeat_visit_hours: int = 3
    auto_checkout_hours: int = 3
    first_visit_wait_days: int = 30


def _clamp(key: str, value) -> int:
    lo, hi = LIMITS[key]
    try:
        num = int(value)
    except (TypeError, ValueError):
        return int(DEFAULTS[key])  # type: ignore[arg-type]
    return int(max(lo, min(hi, num)))


def normalize(values: dict | None) -> dict:
    """Tashqi qiymatni tozalaydi: noma'lum kalit tashlanadi, raqam chegaralanadi, o'qilmasa standart."""
    src = values or {}
    out = {}
    for key, default in DEFAULTS.items():
        if key in BOOL_KEYS:
            out[key] = bool(src.get(key, default))
        else:
            out[key] = _clamp(key, src.get(key, default))
    # bog'liq chegaralar: min ≤ max ≤ total
    if out["freeze_min_days"] > out["freeze_max_days"]:
        out["freeze_min_days"] = out["freeze_max_days"]
    if out["freeze_max_days"] > out["freeze_total_days"]:
        out["freeze_max_days"] = out["freeze_total_days"]
    return out


def keep_extra(source: dict | None, clean: dict) -> dict:
    """`normalize` natijasiga sonli qoida BO'LMAGAN kalitlarni qaytaradi (PIN xeshi, `guest_prices` …).

    `normalize` faqat `DEFAULTS` kalitlarini chiqaradi — uning natijasini to'g'ridan-to'g'ri `values` ga yozish
    boshqa sozlamalarni o'chirib yuboradi."""
    out = {k: v for k, v in (source or {}).items() if k not in DEFAULTS}
    out.update(clean)
    return out


# --------------------------------------------------------------------------- bir martalik mijoz (2026-12-04)

GUEST_KEY = "guest_prices"
GUEST_MAX_PRICES = 8
GUEST_MAX_AMOUNT = 100_000_000


def guest_prices(values: dict | None) -> list[dict]:
    """Bir martalik (kunlik) tashrif narxlari: `[{"name", "price"}]` — sozlamadan, tozalangan.

    Buzuq / manfiy / bo'sh qator tashlanadi; ko'pi bilan `GUEST_MAX_PRICES`. Bo'sh ro'yxat — narx kiritilmagan
    (sotuv yopiq, sahifa sozlamaga yuboradi)."""
    raw = (values or {}).get(GUEST_KEY)
    out: list[dict] = []
    if not isinstance(raw, list):
        return out
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()[:80]
        try:
            price = int(float(str(item.get("price") or "0").replace(" ", "").replace(",", ".")))
        except (TypeError, ValueError):
            continue
        if not name or price <= 0 or price > GUEST_MAX_AMOUNT:
            continue
        out.append({"name": name, "price": price})
        if len(out) >= GUEST_MAX_PRICES:
            break
    return out


def validate(values: dict | None) -> str | None:
    """Yozish oldidan tekshiruv. Xato kodi yoki None. Noto'g'ri tur/chegara — `invalid_setting`."""
    src = values or {}
    for key in DEFAULTS:
        if key not in src:
            continue
        raw = src[key]
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            return "invalid_setting"
        lo, hi = LIMITS[key]
        if not (lo <= raw <= hi):
            return "invalid_setting"
    if "reception_discount_limit" in src and src["reception_discount_limit"] > 100:
        return "invalid_setting"
    if "debt_allow_percent" in src and src["debt_allow_percent"] > 100:
        return "invalid_setting"
    lo_min = src.get("freeze_min_days", DEFAULTS["freeze_min_days"])
    hi_max = src.get("freeze_max_days", DEFAULTS["freeze_max_days"])
    total = src.get("freeze_total_days", DEFAULTS["freeze_total_days"])
    if lo_min > hi_max or hi_max > total:
        return "invalid_setting"
    return None


def from_dict(values: dict | None) -> FitnessRules:
    """Sozlamadan biznes-qoidalar. Mantiqiy (`face_enabled`) va terminalga oid sonlar `FitnessRules`
    ga **o'tmaydi** — ularni `bridge_sync` alohida o'qiydi."""
    clean = normalize(values)
    skip = set(BOOL_KEYS) | set(EXTRA_KEYS)
    return FitnessRules(**{k: v for k, v in clean.items() if k not in skip})
