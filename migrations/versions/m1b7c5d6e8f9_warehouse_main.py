"""Ombor: filialning asosiy ombori (warehouses.is_main).

Kassa dasturi sukut bo'yicha shu omborni tanlaydi (foydalanuvchiga biriktirilgan
«asosiy» ombor bo'lmasa). Filialda bittagina asosiy.

Revision ID: m1b7c5d6e8f9
Revises: l0a6b4c5d7e8
"""
from alembic import op
import sqlalchemy as sa

revision = "m1b7c5d6e8f9"
down_revision = "l0a6b4c5d7e8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("warehouses", sa.Column("is_main", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("warehouses", "is_main")
