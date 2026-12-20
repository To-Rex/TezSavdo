"""Tovarning minimal qoldig'i (`products.min_stock`): qoldiq shu songa teng yoki kam bo'lsa tovar «tugayotgan»
— MXManager sahifasi, xabari va Excel. Bo'sh — filialning umumiy chegarasi. Mavjud tovarlar o'zgarmaydi.

Revision ID: g2b7c5d9e0f3
Revises: f1a6b4c8d9e2
"""
from alembic import op
import sqlalchemy as sa

revision = "g2b7c5d9e0f3"
down_revision = "f1a6b4c8d9e2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("products", sa.Column("min_stock", sa.Numeric(14, 3), nullable=True))


def downgrade() -> None:
    op.drop_column("products", "min_stock")
