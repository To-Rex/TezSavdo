"""Kategoriya ikonkasi (`product_categories.icon`) va brend rasmi (`product_brands.image_updated_at`).

Katalog boshqaruvida har bir kategoriyaga surat hamda tanlangan SVG ikonka biriktirish, brendlarga esa
logotip/surat yuklash imkoniyati. Hammasi IXTIYORIY — kassa, 1C va mavjud funksionalliklarga ta'sir yo'q.

Revision ID: ga4d5e6f7a8b
Revises: fz3c4d5e6f7a
Create Date: 2026-12-12
"""
from alembic import op

revision = "ga4d5e6f7a8b"
down_revision = "fz3c4d5e6f7a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute('ALTER TABLE "product_categories" ADD COLUMN IF NOT EXISTS "icon" VARCHAR(40)')
    op.execute('ALTER TABLE "product_brands" ADD COLUMN IF NOT EXISTS "image_updated_at" TIMESTAMP')


def downgrade() -> None:
    op.execute('ALTER TABLE "product_brands" DROP COLUMN IF EXISTS "image_updated_at"')
    op.execute('ALTER TABLE "product_categories" DROP COLUMN IF EXISTS "icon"')
