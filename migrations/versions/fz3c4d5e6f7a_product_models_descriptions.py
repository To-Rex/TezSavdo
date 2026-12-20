"""Tovar modellari va tavsiflari: `products.models`, `description`, `description_html`.

Bitta tovarning bir nechta modeli bo'lishi mumkin (128 GB / 256 GB, S/M/L …), har biriga
ranglar, suratlar (ranglar orqali), qisqa/HTML tavsif va tovar tavsiflarining ustidan
yozadigan `specs` qiymatlari. Tovar darajasida qisqa (`description`) va to'liq HTML
(`description_html`) tavsif. Hammasi IXTIYORIY — mavjud tovar, kassa, 1C va MXManager
xatti-harakati o'zgarmaydi.

Revision ID: fz3c4d5e6f7a
Revises: fy2b3c4d5e6f
Create Date: 2026-12-12
"""
from alembic import op

revision = "fz3c4d5e6f7a"
down_revision = "fy2b3c4d5e6f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute('ALTER TABLE "products" ADD COLUMN IF NOT EXISTS "description" TEXT')
    op.execute('ALTER TABLE "products" ADD COLUMN IF NOT EXISTS "description_html" TEXT')
    op.execute('ALTER TABLE "products" ADD COLUMN IF NOT EXISTS "models" JSONB')


def downgrade() -> None:
    op.execute('ALTER TABLE "products" DROP COLUMN IF EXISTS "models"')
    op.execute('ALTER TABLE "products" DROP COLUMN IF EXISTS "description_html"')
    op.execute('ALTER TABLE "products" DROP COLUMN IF EXISTS "description"')
