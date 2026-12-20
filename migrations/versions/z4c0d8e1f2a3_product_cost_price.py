"""Tovar tannarxi (kirim narxi): admin paneldagi sotuv statistikasida foyda
shundan hisoblanadi. Ixtiyoriy ustun — mavjud tovarlarda bo'sh qoladi.

Revision ID: z4c0d8e1f2a3
Revises: y3b9c7d0e1f2
"""
from alembic import op
import sqlalchemy as sa

revision = "z4c0d8e1f2a3"
down_revision = "y3b9c7d0e1f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("products", sa.Column("cost_price", sa.Numeric(16, 2), nullable=True))


def downgrade() -> None:
    op.drop_column("products", "cost_price")
