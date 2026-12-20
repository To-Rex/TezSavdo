"""customers.address — mijoz manzili (1C da mijoz ochilganda keladi)

Revision ID: e9a3f27b1c05
Revises: d5c81a3f9e64
Create Date: 2026-09-02
"""
import sqlalchemy as sa
from alembic import op

revision = "e9a3f27b1c05"
down_revision = "d5c81a3f9e64"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("customers", sa.Column("address", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("customers", "address")
