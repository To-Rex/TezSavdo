"""Tovar rasmlarini rangga bog'lash: `products.image_colors` (2026-12-10).

Rang tanlanganda o'sha rangdagi rasm ko'rsatiladi (keyingi bosqichlarda ishlatiladi).
Shakl: `{"0": ["qizil"], "<image_id>": ["ko'k"]}` — 0 = asosiy rasm. Ixtiyoriy: bo'sh bo'lsa
rasm avvalgidek ko'rinadi (kassa, MXManager, katalog javoblari o'zgarmaydi).

Revision ID: fv9e0f1a2b3c
Revises: fu8d9e0f1a2b
Create Date: 2026-12-10
"""
from alembic import op

revision = "fv9e0f1a2b3c"
down_revision = "fu8d9e0f1a2b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS image_colors JSONB")


def downgrade() -> None:
    op.execute("ALTER TABLE products DROP COLUMN IF EXISTS image_colors")
