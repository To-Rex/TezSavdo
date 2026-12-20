"""Mijoz — qo'shimcha (ikkinchi) telefon `phone_number1`: faqat aloqa uchun,
global mobil hisobga bog'lanmaydi; 1C `CUSTOMER.phone_number1` bilan keladi va
`add_client`/`edit_client` ga qaytadi. Ixtiyoriy. Idempotent — runtime kafolati
(RUNTIME_COLUMNS) ustunni oldin qo'shib qo'ygan bo'lishi mumkin.

Revision ID: gg1d7e8f9a0b
Revises: ff0c6d7e8f9a
"""
from alembic import op

revision = "gg1d7e8f9a0b"
down_revision = "ff0c6d7e8f9a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE customers ADD COLUMN IF NOT EXISTS phone_number1 VARCHAR(50)")


def downgrade() -> None:
    op.execute("ALTER TABLE customers DROP COLUMN IF EXISTS phone_number1")
