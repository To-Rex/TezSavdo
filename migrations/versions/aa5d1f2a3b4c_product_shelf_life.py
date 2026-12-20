"""Tovar yaroqlilik muddati (kun): tovar kartochkasidagi ixtiyoriy xossa.
Kirim vaqtidan hisoblab «muddati tugayotganlar» ro'yxatida ishlatiladi.

Eslatma: keyingi migratsiya (bb6e2a3b4c5d) bu ustunni production_date/end_date
sanalari bilan almashtirgan. Ustun runtime kafolati (RUNTIME_COLUMNS) tomonidan
allaqachon qo'shib qo'yilgan bo'lishi mumkin — shuning uchun idempotent SQL.

Revision ID: aa5d1f2a3b4c
Revises: z4c0d8e1f2a3
"""
from alembic import op

revision = "aa5d1f2a3b4c"
down_revision = "z4c0d8e1f2a3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS shelf_life_days INTEGER")


def downgrade() -> None:
    op.execute("ALTER TABLE products DROP COLUMN IF EXISTS shelf_life_days")
