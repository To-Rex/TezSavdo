"""Tovar yaroqlilik muddati sanalar bilan: production_date va end_date.

shelf_life_days (kun) o'rnini egallaydi — ustun olib tashlanadi. «Muddati
tugayotganlar» ro'yxati end_date'dan hisoblanadi.

Hammasi idempotent IF (NOT) EXISTS: runtime kafolati (RUNTIME_COLUMNS)
ustunlarni migratsiyadan oldin qo'shib qo'ygan bo'lishi mumkin — bunday
holda Alembic hech qachon takrorlanuvchi ustun xatosi bermaydi.

Revision ID: bb6e2a3b4c5d
Revises: aa5d1f2a3b4c
"""
from alembic import op

revision = "bb6e2a3b4c5d"
down_revision = "aa5d1f2a3b4c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS production_date DATE")
    op.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS end_date DATE")
    op.execute("ALTER TABLE products DROP COLUMN IF EXISTS shelf_life_days")


def downgrade() -> None:
    op.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS shelf_life_days INTEGER")
    op.execute("ALTER TABLE products DROP COLUMN IF EXISTS production_date")
    op.execute("ALTER TABLE products DROP COLUMN IF EXISTS end_date")
