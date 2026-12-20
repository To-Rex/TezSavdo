"""Qarz muddati majburiy: `companies.debt_due_required` standarti TRUE, mavjud kompaniyalarda ham yoqiladi.

Egasining qarori (2026-11-15): qarzga sotishda qaytarish sanasi majburiy tanlansin. Sozlama bir necha soat oldin
standart o'chiq bilan qo'shilgan edi (ag6e2f3a4b5c) — endi hamma kompaniyada yoqiladi va yangilari ham yoqilgan
holda yaratiladi. Administrator «Qarz muddatlari» sahifasida o'chira oladi. Sotuvlar, qarzlar o'zgarmaydi.

Revision ID: ah7f3a4b5c6d
Revises: ag6e2f3a4b5c
"""
from alembic import op

revision = "ah7f3a4b5c6d"
down_revision = "ag6e2f3a4b5c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute('ALTER TABLE "companies" ADD COLUMN IF NOT EXISTS "debt_due_required" BOOLEAN NOT NULL DEFAULT TRUE')
    op.execute('ALTER TABLE "companies" ALTER COLUMN "debt_due_required" SET DEFAULT TRUE')
    op.execute('UPDATE "companies" SET "debt_due_required" = TRUE WHERE "debt_due_required" IS DISTINCT FROM TRUE')


def downgrade() -> None:
    op.execute('ALTER TABLE "companies" ALTER COLUMN "debt_due_required" SET DEFAULT FALSE')
