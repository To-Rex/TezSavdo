"""Tovar rasmi belgisi: `products.image_updated_at`.

Rasmning o'zi MinIO'da (`products/{tenant}/{product}/large.webp`, `thumb.webp` —
apps/product/images.py), bazada faqat bor/yo'q + versiya. Admin panel (tovar kartasi)
yoki `PUT /api/v1/products/{id}/image` yuklaydi; mijoz ilovasi, kassa katalogi
`image_url`/`thumb_url` oladi. Mavjud tovarlar bo'sh qoladi. Idempotent — runtime
kafolati (RUNTIME_COLUMNS) ustunni oldin qo'shib qo'ygan bo'lishi mumkin.

Revision ID: nn8e4f5a6b7c
Revises: mm7d3e4f5a6b
"""
from alembic import op

revision = "nn8e4f5a6b7c"
down_revision = "mm7d3e4f5a6b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS image_updated_at TIMESTAMP NULL")


def downgrade() -> None:
    op.execute("ALTER TABLE products DROP COLUMN IF EXISTS image_updated_at")
