"""Billing holati va sana hisoblari — sof funksiyalar, DB'siz test qilinadi."""
from __future__ import annotations

from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal
from typing import Optional


def add_months(value: date, months: int = 1) -> date:
    """Oy qo‘shish: 31-yanvar + 1 oy → 28/29-fevral (oy oxiriga moslash)."""
    year = value.year + (value.month - 1 + months) // 12
    month = (value.month - 1 + months) % 12 + 1
    day = min(value.day, monthrange(year, month)[1])
    return date(year, month, day)


def parse_money(value) -> Optional[Decimal]:
    raw = str(value or "").strip().replace(" ", "").replace(",", ".")
    if not raw:
        return None
    try:
        amount = Decimal(raw)
    except Exception:
        return None
    return amount if amount > 0 else None


def billing_state(monthly_price, next_due_date: Optional[date],
                  grace_days: int = 3, today: Optional[date] = None) -> dict:
    """Kompaniya billing holati.

    phase:
      disabled  — narx kiritilmagan, to‘lov undirilmaydi
      no_date   — narx bor, due date yo‘q
      upcoming  — due date kelmagan
      due       — bugun to‘lov kuni
      grace     — 3 kunlik grace ichida
      overdue   — grace tugagan; bloklanishi kerak
    """
    today = today or date.today()
    grace_days = max(0, int(grace_days or 0))
    price = monthly_price
    try:
        enabled = price is not None and Decimal(price) > 0
    except Exception:
        enabled = False
    if not enabled:
        return {
            "enabled": False, "phase": "disabled", "label": "To‘lov yo‘q",
            "days_left": None, "grace_left": None, "should_block": False,
            "due_date": next_due_date, "grace_days": grace_days,
        }
    if next_due_date is None:
        return {
            "enabled": True, "phase": "no_date", "label": "To‘lov sanasi kiritilmagan",
            "days_left": None, "grace_left": None, "should_block": False,
            "due_date": None, "grace_days": grace_days,
        }
    days_left = (next_due_date - today).days
    grace_end = next_due_date + timedelta(days=grace_days)
    if days_left > 0:
        phase, label = "upcoming", f"{days_left} kun qoldi"
    elif days_left == 0:
        phase, label = "due", "Bugun to‘lov kuni"
    elif today <= grace_end:
        phase = "grace"
        label = f"Grace: {(grace_end - today).days + 1} kun"
    else:
        phase, label = "overdue", f"{abs(days_left)} kun o‘tgan"
    return {
        "enabled": True,
        "phase": phase,
        "label": label,
        "days_left": days_left,
        "grace_left": (grace_end - today).days if phase == "grace" else None,
        "should_block": today > grace_end,
        "due_date": next_due_date,
        "grace_days": grace_days,
        "grace_end": grace_end,
    }


def next_due_after_payment(current_due: Optional[date], paid_on: date,
                           months: int = 1) -> date:
    """To‘lov due date’ni kamida to‘lov kunidan boshlab bir oyga suradi."""
    base = current_due if current_due and current_due > paid_on else paid_on
    return add_months(base, max(1, int(months or 1)))
