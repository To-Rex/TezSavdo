"""Qarz muddati va sotuv izohi: `sales.debt_due_date`, `sales.comment`, `companies.debt_due_required`.

Qarzga sotuvda kassir mijoz qarzni qachon qaytarishini va izohini kiritadi (`apps/customer/debt_due.py`). Mavjud
sotuvlar o'zgarmaydi (ustunlar bo'sh); muddat standart holatda ixtiyoriy. Runtime kafolati (RUNTIME_COLUMNS) ustunni
oldin qo'shgan bo'lishi mumkin — `IF NOT EXISTS`.

Revision ID: ag6e2f3a4b5c
Revises: af5d1e2f3a4b
"""
from alembic import op

revision = "ag6e2f3a4b5c"
down_revision = "af5d1e2f3a4b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute('ALTER TABLE "sales" ADD COLUMN IF NOT EXISTS "debt_due_date" DATE')
    op.execute('ALTER TABLE "sales" ADD COLUMN IF NOT EXISTS "comment" VARCHAR(500)')
    op.execute('ALTER TABLE "companies" ADD COLUMN IF NOT EXISTS "debt_due_required" BOOLEAN NOT NULL DEFAULT FALSE')


def downgrade() -> None:
    op.execute('ALTER TABLE "companies" DROP COLUMN IF EXISTS "debt_due_required"')
    op.execute('ALTER TABLE "sales" DROP COLUMN IF EXISTS "comment"')
    op.execute('ALTER TABLE "sales" DROP COLUMN IF EXISTS "debt_due_date"')
