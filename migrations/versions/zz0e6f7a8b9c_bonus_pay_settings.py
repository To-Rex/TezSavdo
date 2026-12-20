"""Kashbek bonusi bilan to'lash sozlamalari: `companies.bonus_pay_enabled`, `companies.bonus_pay_max_percent`.

Kassada to'lov turi BONUS (mijoz bonus balansidan) — yoqilganmi va chekning ko'pi bilan necha foizi bonus
bilan yopilishi mumkin (0 — chegara yo'q). Standart: yoqilgan, chegarasiz — mavjud kompaniyalar uchun hech narsa
o'zgarmaydi (BONUS to'lovi shu paytgacha ishlatilmagan). Runtime kafolati (RUNTIME_COLUMNS) ustunni oldin
qo'shgan bo'lishi mumkin — `IF NOT EXISTS`.

Revision ID: zz0e6f7a8b9c
Revises: yy9d5e6f7a8b
"""
from alembic import op

revision = "zz0e6f7a8b9c"
down_revision = "yy9d5e6f7a8b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute('ALTER TABLE "companies" ADD COLUMN IF NOT EXISTS "bonus_pay_enabled" BOOLEAN NOT NULL DEFAULT TRUE')
    op.execute('ALTER TABLE "companies" ADD COLUMN IF NOT EXISTS "bonus_pay_max_percent" INTEGER NOT NULL DEFAULT 0')


def downgrade() -> None:
    op.execute('ALTER TABLE "companies" DROP COLUMN IF EXISTS "bonus_pay_max_percent"')
    op.execute('ALTER TABLE "companies" DROP COLUMN IF EXISTS "bonus_pay_enabled"')
