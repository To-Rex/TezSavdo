"""Kompaniya faoliyat turi: RETAIL (magazin/supermarket — standart) yoki
KITCHEN (oshxona). Ma'lumot modeli bitta; tur admin panel, kassa va mijoz
ilovasida ko'rinish/atamalarni almashtiradi. Mavjud kompaniyalar RETAIL bo'lib
qoladi — hech narsa o'zgarmaydi. Idempotent — runtime kafolati (RUNTIME_COLUMNS)
ustunni oldin qo'shib qo'ygan bo'lishi mumkin.

Revision ID: hh2e8f9a0b1c
Revises: gg1d7e8f9a0b
"""
from alembic import op

revision = "hh2e8f9a0b1c"
down_revision = "gg1d7e8f9a0b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE companies ADD COLUMN IF NOT EXISTS business_type VARCHAR(20) NOT NULL DEFAULT 'RETAIL'")


def downgrade() -> None:
    op.execute("ALTER TABLE companies DROP COLUMN IF EXISTS business_type")
