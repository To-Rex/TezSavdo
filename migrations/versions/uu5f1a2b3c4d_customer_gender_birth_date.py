"""Mijoz jinsi va tug'ilgan sanasi: `customers.gender` (MALE | FEMALE), `customers.birth_date`.

Ikkalasi ixtiyoriy (NULL); yosh saqlanmaydi — sanadan hisoblanadi. Idempotent — runtime kafolati
(RUNTIME_COLUMNS) ustunni oldin qo'shib qo'ygan bo'lishi mumkin. Kassa, 1C va mavjud ma'lumot o'zgarmaydi.

Revision ID: uu5f1a2b3c4d
Revises: tt4e0f1a2b3c
"""
from alembic import op

revision = "uu5f1a2b3c4d"
down_revision = "tt4e0f1a2b3c"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("customers", "gender", "VARCHAR(10)"),
    ("customers", "birth_date", "DATE"),
)


def upgrade() -> None:
    for table, column, ddl in _COLUMNS:
        op.execute(f'ALTER TABLE IF EXISTS "{table}" ADD COLUMN IF NOT EXISTS "{column}" {ddl}')


def downgrade() -> None:
    for table, column, _ddl in reversed(_COLUMNS):
        op.execute(f'ALTER TABLE IF EXISTS "{table}" DROP COLUMN IF EXISTS "{column}"')
