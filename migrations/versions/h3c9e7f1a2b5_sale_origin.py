"""Sotuv manbasi: 'POS' (kassa dasturi) yoki '1C' (tarixiy import).

Mavjud yozuvlar: 1C import kassirni biriktirmaydi (`cashier_id` NULL), kassa
sotuvi esa doim kassir bilan yoziladi — shunga qarab belgilanadi.

Revision ID: h3c9e7f1a2b5
Revises: g2b7c5d9e0f3
"""
from alembic import op
import sqlalchemy as sa

revision = "h3c9e7f1a2b5"
down_revision = "g2b7c5d9e0f3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sales",
        sa.Column("origin", sa.String(10), nullable=False, server_default="POS"),
    )
    # Backfill: kassir yo'q — 1C tarixiy import (POS sotuvda kassir doim bo'ladi)
    op.execute("UPDATE sales SET origin = '1C' WHERE cashier_id IS NULL")


def downgrade() -> None:
    op.drop_column("sales", "origin")
