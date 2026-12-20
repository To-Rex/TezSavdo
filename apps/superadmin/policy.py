"""SUPERADMIN ruxsatlari — egasining talabi (2026-12-04): asosiy superadmin (egasi) boshqa superadmin'larning AI dan
foydalanishini, AI orqali tahrirlashini, MCP ni va panel imkoniyatlarini boshqaradi.

Qoida (BITTA joy — boshqa modullar faqat `may()` ni chaqiradi):

  * markaziy `control_users` hisobi — egasi (`is_owner`) hamma narsaga ruxsatli, uni hech kim cheklay olmaydi;
  * boshqa markaziy superadmin — `control_users.permissions` (JSON) bo'yicha; kalit yozilmagan bo'lsa STANDART
    RUXSAT (mavjud xatti-harakat 100% saqlanadi — egasi o'zi o'chirmaguncha hech narsa o'zgarmaydi);
  * superadmin bo'lmagan foydalanuvchi — bu modul ularga tegmaydi (`True`): ularning cheklovlari rol va
    `users.admin_sections` orqali (mavjud yo'l).

Kalitlar `KEYS` da. Yangi imkoniyat qo'shilsa — shu ro'yxatga yoziladi va kerakli joyda `may(user, kalit)`.
"""
from __future__ import annotations

from typing import Any, Optional

#: (kalit, nom, izoh) — superadminlar sahifasida shu tartibda chiziladi
KEYS: tuple[tuple[str, str, str], ...] = (
    ("ai", "MX Agent (AI chat)", "AI yordamchi bilan suhbat — o'chirilsa menyuda ham ko'rinmaydi"),
    ("ai_write", "AI orqali tahrirlash", "Yordamchi panel amallarini (yaratish, o'zgartirish) bajara oladi"),
    ("ai_sql_write", "AI orqali bazaga to'g'ridan-to'g'ri yozish", "SQL yozuv — eng xavfli imkoniyat"),
    ("ai_providers", "AI provayderlari va cheklovlar", "Kalitlar, umumiy provayderlar, sarf cheklovlari"),
    ("mcp", "MCP ulanishi", "Saytni o'z AI (Claude, Cursor …) ga MCP orqali ulash"),
    ("mcp_write", "MCP orqali tahrirlash", "Ulangan AI saytda yozish amallarini bajara oladi"),
)
KEY_SET = frozenset(k for k, _n, _d in KEYS)


def _row_of(user) -> Optional[Any]:
    """Markaziy superadmin hisobining (control_users) holati — `get_current_user` uni foydalanuvchiga ilib qo'yadi
    (`_control_row`); bo'lmasa `None` (tenant foydalanuvchisi)."""
    return getattr(user, "_control_row", None)


def is_central_superadmin(user) -> bool:
    role = str(getattr(getattr(user, "user_type", None), "value", getattr(user, "user_type", "")) or "").upper()
    return role == "SUPERADMIN" and getattr(user, "company_id", None) is None


def is_owner(user) -> bool:
    row = _row_of(user)
    return bool(row is not None and getattr(row, "is_owner", False))


def permissions_of(user) -> dict:
    row = _row_of(user)
    value = getattr(row, "permissions", None) if row is not None else None
    return value if isinstance(value, dict) else {}


#: egasi boshqa superadmin uchun panel bo'limlarini shunday cheklaydi (foydalanuvchi `admin_sections` qiymatlari bilan bir xil)
SECTION_MODES = ("off", "ro")
#: hech qachon cheklanmaydigan bo'limlar (bosh sahifa; o'z profilini boshqarish)
NEVER_LOCKED = frozenset({"home", "profile"})


def section_overrides(user) -> dict:
    """`{bo'lim: off|ro}` — egasi bergan panel cheklovlari (faqat ma'lum qiymatlar)."""
    raw = permissions_of(user).get("sections")
    if not isinstance(raw, dict):
        return {}
    return {str(k): v for k, v in raw.items() if v in SECTION_MODES and str(k) not in NEVER_LOCKED}


def may(user, key: str) -> bool:
    """Shu superadmin `key` imkoniyatidan foydalana oladimi. Superadmin bo'lmagan — `True` (bu modul tegmaydi)."""
    if not is_central_superadmin(user) or is_owner(user):
        return True
    value = permissions_of(user).get(key)
    return True if value is None else bool(value)
