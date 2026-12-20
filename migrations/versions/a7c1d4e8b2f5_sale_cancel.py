"""sale_cancel — sotuvni bekor qilish (storno) maydonlari

Revision ID: a7c1d4e8b2f5
Revises: f4b7c2d9e1a3
Create Date: 2026-09-08
"""
import sqlalchemy as sa
from alembic import op

revision = "a7c1d4e8b2f5"
down_revision = "f4b7c2d9e1a3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sales", sa.Column("cancelled_at", sa.DateTime(), nullable=True))
    op.add_column("sales", sa.Column("cancelled_by", sa.String(100), nullable=True))
    op.add_column("sales", sa.Column("cancel_reason", sa.String(500), nullable=True))


def downgrade() -> None:
    op.drop_column("sales", "cancel_reason")
    op.drop_column("sales", "cancelled_by")
    op.drop_column("sales", "cancelled_at")
