"""Mijoz — ta'minotchi bayrog'i: mijoz kompaniyaga mahsulot ham yetkazib
beradi. Kompaniyaga xos (tenant `customers`), global hisob roli emas; xaridor
sifatida hamma narsa avvalgidek, balansni 1C boshqaradi. Idempotent — runtime
kafolati (RUNTIME_COLUMNS) ustunni oldin qo'shib qo'ygan bo'lishi mumkin.

Revision ID: ff0c6d7e8f9a
Revises: ee9b5c6d7e8f
"""
from alembic import op

revision = "ff0c6d7e8f9a"
down_revision = "ee9b5c6d7e8f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE customers ADD COLUMN IF NOT EXISTS is_supplier BOOLEAN NOT NULL DEFAULT FALSE")


def downgrade() -> None:
    op.execute("ALTER TABLE customers DROP COLUMN IF EXISTS is_supplier")
