"""Oshxona buyurtma qatoridagi mahsulot birligi snapshot'i (MX Food CR7 aniqlashtirishi, 2026-11-21).

`kitchen_order_items.unit` — taom buyurtmaga qo'shilgan paytdagi `products.unit` (masalan «porsiya»): keyin katalogda
birlik o'zgarsa ham shu sotuvning qayta yaratiladigan cheki (CR2) va prebill eski birlikni chiqaradi. Mavjud qatorlarda
NULL qoladi (hech narsa to'ldirilmaydi) — ular uchun hujjat avvalgidek katalogdagi joriy birlikdan oladi.

Idempotent (`IF NOT EXISTS`): runtime kafolati (RUNTIME_COLUMNS) oldin qo'shgan bo'lishi mumkin.

Revision ID: am2e8f9a0b1c
Revises: al1d7e8f9a0b
"""
from alembic import op

revision = "am2e8f9a0b1c"
down_revision = "al1d7e8f9a0b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE kitchen_order_items ADD COLUMN IF NOT EXISTS unit VARCHAR(50)")


def downgrade() -> None:
    op.execute("ALTER TABLE kitchen_order_items DROP COLUMN IF EXISTS unit")
