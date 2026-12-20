"""Kompaniya darajasidagi 1C hisobi: 1C ID, login, parol.

Kassa/admin foydalanuvchilari shaxsiy 1C loginisiz ham mijozni 1C'da
ochishi (va bridge ishlatishi) uchun. Idempotent — runtime kafolati
ustunlarni oldin qo'shib qo'ygan bo'lishi mumkin.

Revision ID: ee9b5c6d7e8f
Revises: dd8a4b5c6d7e
"""
from alembic import op

revision = "ee9b5c6d7e8f"
down_revision = "dd8a4b5c6d7e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE companies ADD COLUMN IF NOT EXISTS onec_id VARCHAR(100) NOT NULL DEFAULT ''")
    op.execute("ALTER TABLE companies ADD COLUMN IF NOT EXISTS onec_login VARCHAR(100) NOT NULL DEFAULT ''")
    op.execute("ALTER TABLE companies ADD COLUMN IF NOT EXISTS onec_password VARCHAR(255) NOT NULL DEFAULT ''")


def downgrade() -> None:
    op.execute("ALTER TABLE companies DROP COLUMN IF EXISTS onec_id")
    op.execute("ALTER TABLE companies DROP COLUMN IF EXISTS onec_login")
    op.execute("ALTER TABLE companies DROP COLUMN IF EXISTS onec_password")
