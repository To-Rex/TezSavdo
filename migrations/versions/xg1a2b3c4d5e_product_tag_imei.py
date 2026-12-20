"""Nasiya tovar tamg'asi: IMEI 1 / IMEI 2 (1C dan ixtiyoriy).

Revision ID: xg1a2b3c4d5e
Revises: rq0b1c2d3e4f
"""
from alembic import op

revision = "xg1a2b3c4d5e"
down_revision = "rq0b1c2d3e4f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute('ALTER TABLE IF EXISTS "nasiya_product_tags" ADD COLUMN IF NOT EXISTS imei1 VARCHAR(32)')
    op.execute('ALTER TABLE IF EXISTS "nasiya_product_tags" ADD COLUMN IF NOT EXISTS imei2 VARCHAR(32)')


def downgrade() -> None:
    op.execute('ALTER TABLE IF EXISTS "nasiya_product_tags" DROP COLUMN IF EXISTS imei1')
    op.execute('ALTER TABLE IF EXISTS "nasiya_product_tags" DROP COLUMN IF EXISTS imei2')
