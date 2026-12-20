"""Kompaniya blok manbasi: manual yoki billing.

Revision ID: n6e4f2a8c1b3
Revises: m9c3e7b1d5a2
Create Date: 2026-10-18
"""

from alembic import op
import sqlalchemy as sa

revision = "n6e4f2a8c1b3"
down_revision = "m9c3e7b1d5a2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("companies", sa.Column("block_source", sa.String(length=20), nullable=True))
    op.execute("UPDATE companies SET block_source = 'manual' WHERE is_blocked = true")


def downgrade() -> None:
    op.drop_column("companies", "block_source")
