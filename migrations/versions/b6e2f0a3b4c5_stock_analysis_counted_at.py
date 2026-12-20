"""Qoldiq analizi: sanoq vaqti (fayldagi qoldiq qaysi paytga tegishli) —
farqni izlashda shundan keyingi harakatlar ajratiladi.

Revision ID: b6e2f0a3b4c5
Revises: a5d1e9f2a3b4
"""
from alembic import op
import sqlalchemy as sa

revision = "b6e2f0a3b4c5"
down_revision = "a5d1e9f2a3b4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("stock_analyses", sa.Column("counted_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("stock_analyses", "counted_at")
