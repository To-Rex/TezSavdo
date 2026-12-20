"""Mijoz (mobil/veb) ro'yxatlari uchun keyset sahifalash — infinite scroll.

`offset` emas: katalog narxi/qoldig'i o'zgarganda yoki yangi buyurtma
qo'shilganda offset sahifalar "siljib" bir elementni ikki marta beradi yoki
o'tkazib yuboradi. Kursor (`after_id` / `before_id`) bilan har sahifa oldingi
sahifaning oxirgi id'sidan davom etadi — kassa katalogi (`/sync/catalog`,
`after_id`) bilan bir xil uslub.

Qoida: `limit + 1` qator so'raladi; ortiqcha qator kelsa `has_more=True`,
javobda `limit` ta qator va `last_id` (keyingi so'rov uchun kursor).
Kursor berilmasa — birinchi sahifa, javob avvalgidek (faqat ikki kalit
qo'shiladi), shuning uchun eski ilovalar buzilmaydi.
"""
from __future__ import annotations

from typing import Optional, Sequence, TypeVar

T = TypeVar("T")


def page_limit(value: Optional[int], default: int, maximum: int) -> int:
    """So'ralgan `limit`ni [1, maximum] oralig'iga keltiradi; berilmasa `default`."""
    if value is None:
        return default
    try:
        value = int(value)
    except (TypeError, ValueError):
        return default
    return max(1, min(value, maximum))


def cut_page(rows: Sequence[T], limit: int) -> tuple[list[T], bool]:
    """`limit + 1` ta olingan qatorlardan sahifani ajratadi: (qatorlar, has_more)."""
    rows = list(rows)
    if len(rows) > limit:
        return rows[:limit], True
    return rows, False
