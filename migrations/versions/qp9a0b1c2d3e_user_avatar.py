"""Profil surati: `users.avatar_updated_at` (rasm MinIO'da, `apps/user/avatar.py`).

Xodim o'z profilida surat yuklaydi / almashtiradi / o'chiradi; ustun faqat bor/yo'q va versiya
belgisi (manzildagi `?v=`). Markaziy superadmin uchun shu ustun `control_users` da
(`ensure_control_schema` ALTER bilan). Mavjud foydalanuvchilarda bo'sh — hech narsa o'zgarmaydi.
Idempotent (`IF NOT EXISTS`): runtime kafolati (RUNTIME_COLUMNS) ustunni oldin qo'shgan bo'lishi mumkin.

Revision ID: qp9a0b1c2d3e
Revises: po8f9a0b1c2d
"""
from alembic import op

revision = "qp9a0b1c2d3e"
down_revision = "po8f9a0b1c2d"
branch_labels = None
depends_on = None

COLUMNS = (
    ("users", "avatar_updated_at", "TIMESTAMP"),
)


def upgrade() -> None:
    for table, column, ddl in COLUMNS:
        op.execute(f'ALTER TABLE "{table}" ADD COLUMN IF NOT EXISTS "{column}" {ddl}')


def downgrade() -> None:
    for table, column, _ in reversed(COLUMNS):
        op.execute(f'ALTER TABLE "{table}" DROP COLUMN IF EXISTS "{column}"')
