"""1C gibrid rejimi: `companies.onec_hybrid` (egasining talabi 2026-12-18).

Kompaniya dialogida uch rejim tanlanadi: 1C boshqaradi / gibrid / dastur boshqaradi. Uchinchi holat uchun
bitta bayroq — mavjud `onec_enabled` o'zgarmaydi. STANDART `false`: mavjud kompaniyalarda hech narsa o'zgarmaydi.

Idempotent: ustun `RUNTIME_COLUMNS` (`config/tenancy.py`) orqali avval qo'shilgan bo'lishi mumkin.

Revision ID: lk4b5c6d7e8f
Revises: kj3a4b5c6d7e
"""
from alembic import op

revision = "lk4b5c6d7e8f"
down_revision = "kj3a4b5c6d7e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE companies ADD COLUMN IF NOT EXISTS onec_hybrid BOOLEAN NOT NULL DEFAULT FALSE")


def downgrade() -> None:
    op.execute("ALTER TABLE companies DROP COLUMN IF EXISTS onec_hybrid")
