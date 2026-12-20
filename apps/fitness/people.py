"""Terminaldagi odam raqami (`employeeNo`) — a'zo va XODIM uchun bitta qoida (SOF, bazasiz).

Ko'prik (MXBridge, `bridge/mxbridge/config.py`) faqat `mx` + raqam ko'rinishidagi yozuvlarni «o'ziniki»
deb biladi (Q5: qo'lda qo'shilgan odamga tegmaydi) va rasmni `GET /fitness/bridge/photos/<raqam>` bilan
oladi. Xodimlar (`users`, egasining talabi 2026-12-04) ham terminalga tushishi kerak — ko'prikni qayta
o'rnatmasdan. Shu sabab xodim ham `mx` + raqam, lekin ALOHIDA ORALIQDA:

    a'zo   — mx{customer_id}                 (mx1532)
    xodim  — mx{STAFF_BASE + user_id}        (mx3000000012)

`STAFF_BASE` (3 mlrd) `customers.id` turidan (INTEGER, eng ko'pi ~2,147 mlrd) katta — a'zo raqami hech qachon
xodim oralig'iga tushmaydi, ikkalasi to'qnashmaydi. Ko'prik raqamni o'zgartirmasdan qaytaradi (ish natijasi,
hodisa, rasm so'rovi), server shu funksiya bilan kimligini aniqlaydi.

Raqamni bu yerdan boshqa joyda yasama / o'qima — aks holda xodim raqami mijoz id si deb o'qilib, boshqa
odamning rasmi yoki tashrifi chiqadi.
"""
from __future__ import annotations

from typing import Optional

PREFIX = "mx"
#: xodim raqamlari oralig'i — `customers.id` (INTEGER) dan katta: to'qnashuv imkonsiz
STAFF_BASE = 3_000_000_000
#: `customers.id` ning eng katta qiymati (PostgreSQL INTEGER) — bundan kattasi a'zo bo'la olmaydi
MAX_MEMBER_ID = 2_147_483_647

MEMBER, STAFF = "member", "staff"


def member_no(customer_id: int) -> str:
    return f"{PREFIX}{int(customer_id)}"


def staff_no(user_id: int) -> str:
    return f"{PREFIX}{STAFF_BASE + int(user_id)}"


def number_of(value) -> Optional[int]:
    """`mx…` dagi raqam (ko'prik shu raqamni rasm so'rovida yuboradi). Bizniki emas — `None`."""
    text = str(value or "").strip()
    if not text.startswith(PREFIX):
        return None
    digits = text[len(PREFIX):]
    if not digits.isdigit() or len(digits) > 18:
        return None
    return int(digits)


def classify_number(number: Optional[int]) -> Optional[tuple[str, int]]:
    """Raqam → (`member` | `staff`, id). Hech biriga to'g'ri kelmasa — `None`."""
    if number is None or number <= 0:
        return None
    if number >= STAFF_BASE:
        user_id = number - STAFF_BASE
        return (STAFF, user_id) if 0 < user_id <= MAX_MEMBER_ID else None
    if number <= MAX_MEMBER_ID:
        return MEMBER, number
    return None


def parse(employee_no) -> Optional[tuple[str, int]]:
    """`mx1532` → (`member`, 1532); `mx3000000012` → (`staff`, 12); boshqasi — `None`."""
    return classify_number(number_of(employee_no))


def customer_of(employee_no) -> Optional[int]:
    found = parse(employee_no)
    return found[1] if found and found[0] == MEMBER else None


def user_of(employee_no) -> Optional[int]:
    found = parse(employee_no)
    return found[1] if found and found[0] == STAFF else None
