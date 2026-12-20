"""Mijoz jinsi va yoshi — bitta qoida hamma yo'l uchun (admin panel, kassa/veb API, mijoz ilovasi, 1C).

Saqlanadigani: `gender` (MALE | FEMALE, null — ko'rsatilmagan) va `birth_date` (sana). Yosh saqlanmaydi —
tug'ilgan sanadan hisoblanadi (`age_of`), har yili o'zi oshadi. Klient faqat yoshni bilsa `age` yuboradi:
tug'ilgan sana «bugundan N yil oldin» deb yoziladi (`birth_date_from_age`) — yosh to'g'ri, kun taxminiy.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Optional

GENDERS = ("MALE", "FEMALE")
GENDER_LABELS = {"MALE": "Erkak", "FEMALE": "Ayol"}
# Kiritmaning hamma ko'rinishlari (o'zbek/rus/ingliz, 1C kodlari) → MALE/FEMALE
_GENDER_ALIASES = {
    "MALE": "MALE", "M": "MALE", "MAN": "MALE", "ERKAK": "MALE", "ЭРКАК": "MALE", "МУЖ": "MALE", "МУЖСКОЙ": "MALE", "М": "MALE", "1": "MALE",
    "FEMALE": "FEMALE", "F": "FEMALE", "WOMAN": "FEMALE", "AYOL": "FEMALE", "АЁЛ": "FEMALE", "ЖЕН": "FEMALE", "ЖЕНСКИЙ": "FEMALE", "Ж": "FEMALE", "2": "FEMALE",
}
AGE_MIN, AGE_MAX = 0, 150


def normalize_gender(value) -> Optional[str]:
    """Bo'sh → None; MALE/FEMALE (yoki sinonimlari) → kod; boshqa → ValueError."""
    text = str(value or "").strip().upper()
    if not text:
        return None
    code = _GENDER_ALIASES.get(text)
    if code is None:
        raise ValueError(f"gender must be MALE or FEMALE: {value!r}")
    return code


def parse_birth_date(value) -> Optional[date]:
    """date/datetime, `YYYY-MM-DD`, `DD.MM.YYYY`, `DD/MM/YYYY`; bo'sh → None; noto'g'ri → ValueError."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y", "%Y.%m.%d"):
        try:
            parsed = datetime.strptime(text[:10], fmt).date()
            break
        except ValueError:
            continue
    else:
        raise ValueError(f"birth_date must be YYYY-MM-DD: {value!r}")
    if parsed > date.today():
        raise ValueError("birth_date is in the future")
    if parsed.year < date.today().year - AGE_MAX:
        raise ValueError("birth_date is too far in the past")
    return parsed


def age_of(birth_date: Optional[date], today: Optional[date] = None) -> Optional[int]:
    """To'liq yosh (tug'ilgan kun o'tganmi hisobga olinadi)."""
    if birth_date is None:
        return None
    today = today or date.today()
    years = today.year - birth_date.year
    if (today.month, today.day) < (birth_date.month, birth_date.day):
        years -= 1
    return max(0, years)


def birth_date_from_age(age, today: Optional[date] = None) -> Optional[date]:
    """Yoshdan taxminiy tug'ilgan sana: bugundan `age` yil oldin (29-fevral → 28-fevral)."""
    if age is None or age == "":
        return None
    try:
        years = int(age)
    except (TypeError, ValueError):
        raise ValueError(f"age must be a whole number: {age!r}")
    if not AGE_MIN <= years <= AGE_MAX:
        raise ValueError(f"age must be between {AGE_MIN} and {AGE_MAX}: {years}")
    today = today or date.today()
    try:
        return today.replace(year=today.year - years)
    except ValueError:                       # 29-fevral
        return today.replace(year=today.year - years, day=28)


def resolve_birth_date(birth_date, age) -> Optional[date]:
    """Aniq sana ustun; bo'lmasa yoshdan; ikkalasi bo'sh — None."""
    parsed = parse_birth_date(birth_date)
    if parsed is not None:
        return parsed
    return birth_date_from_age(age)


def gender_label(code: Optional[str]) -> str:
    return GENDER_LABELS.get(code or "", "")
