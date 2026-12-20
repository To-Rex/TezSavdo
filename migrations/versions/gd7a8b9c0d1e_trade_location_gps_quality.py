"""Tashqi savdo xaritasi: `locations` ga GPS sifati ustunlari.

Mobil/brauzer yuboradigan tezlik, yo'nalish va aniqlik saqlanadi — xarita
popup/sidebar'ida ko'rsatiladi. Eski qatorlarda NULL (xarita ishlayveradi).

Revision ID: gd7a8b9c0d1e
Revises: gc6f7a8b9c0d
"""
from alembic import op

revision = "gd7a8b9c0d1e"
down_revision = "gc6f7a8b9c0d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE locations ADD COLUMN IF NOT EXISTS speed DOUBLE PRECISION")
    op.execute("ALTER TABLE locations ADD COLUMN IF NOT EXISTS bearing DOUBLE PRECISION")
    op.execute("ALTER TABLE locations ADD COLUMN IF NOT EXISTS accuracy DOUBLE PRECISION")


def downgrade() -> None:
    op.execute("ALTER TABLE locations DROP COLUMN IF EXISTS accuracy")
    op.execute("ALTER TABLE locations DROP COLUMN IF EXISTS bearing")
    op.execute("ALTER TABLE locations DROP COLUMN IF EXISTS speed")
