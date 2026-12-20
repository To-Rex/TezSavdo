"""O'zi yaratilgan ranglarning HEX'i: `products.color_swatches` (2026-12-10).

«Ranglar» bo'limida yangi rang yaratish mumkin (nom + rang tanlagich). Palitradagi 20 rang
HEX'siz ham ma'lum (`apps/product/specs.PALETTE_HEX`); bu ustun faqat YANGI ranglarni saqlaydi:
`{"Yashil neon": "#39FF14"}`. `products.colors` (nomlar ro'yxati) o'zgarmagan — 1C/Excel/API
kontrakti shu. Bo'sh bo'lsa rasm avvalgidek ko'rinadi.

Revision ID: fw0a1b2c3d4e
Revises: fv9e0f1a2b3c
Create Date: 2026-12-10
"""
from alembic import op

revision = "fw0a1b2c3d4e"
down_revision = "fv9e0f1a2b3c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS color_swatches JSONB")


def downgrade() -> None:
    op.execute("ALTER TABLE products DROP COLUMN IF EXISTS color_swatches")
