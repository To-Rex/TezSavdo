"""Ikki shoxni birlashtirish: ombor (q2b3c4d5e6f7) + mijoz (hh2e8f9a0b1c).

z4c0d8e1f2a3 dan keyin ikki mustaqil zanjir yozilgan edi:
  - ombor shoxi:  a5d1e9f2a3b4 → … → q2b3c4d5e6f7  (stock_analyses, cart_removals, …)
  - mijoz shoxi:  aa5d1f2a3b4c → … → hh2e8f9a0b1c  (product_expiry, kashbek, 1C hisobi, …)

Ikki head bilan `alembic upgrade head` umuman ishlamaydi — yangi tenant bazasi
bo'sh qolar edi. Bu merge ikkalasini bitta head'ga tutashtiradi; o'zi hech
narsa qilmaydi. Prod tenantlar ombor shoxida (q2b3c4d5e6f7) turadi — ularda
mijoz shoxi qo'llanadi; u to'liq idempotent (IF NOT EXISTS), runtime
kafolati (config/tenancy.py RUNTIME_COLUMNS) allaqachon qo'shgan ustun va
jadvallarga tegmaydi, ma'lumot o'chirmaydi.

Revision ID: ii3f9a0b1c2d
Revises: hh2e8f9a0b1c, q2b3c4d5e6f7
Create Date: 2026-10-28
"""

revision = "ii3f9a0b1c2d"
down_revision = ("hh2e8f9a0b1c", "q2b3c4d5e6f7")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
