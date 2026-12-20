"""users.is_main_cashier — asosiy kassir belgisi (qaytarish / bekor qilish huquqi)

Revision ID: g5b1c9d0e2f3
Revises: f4a0b8c9d1e2
Create Date: 2026-09-14
"""
import sqlalchemy as sa
from alembic import op

revision = "g5b1c9d0e2f3"
down_revision = "f4a0b8c9d1e2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("is_main_cashier", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("users", "is_main_cashier")
