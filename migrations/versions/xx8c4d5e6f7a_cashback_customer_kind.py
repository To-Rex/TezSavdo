"""Kashbek qoidasi mijoz turi bo'yicha: `cashback_rules.customer_kind` (ALL | INDIVIDUAL | CORPORATE).

Jismoniy va korporativ mijozlar uchun kashbek har xil bo'lishi mumkin: qoida faqat jismoniy, faqat korporativ
yoki ikkalasi uchun. Mavjud qoidalar ALL — hech narsa o'zgarmaydi. Idempotent (RUNTIME_COLUMNS oldin qo'shgan
bo'lishi mumkin).

Revision ID: xx8c4d5e6f7a
Revises: ww7b3c4d5e6f
"""
from alembic import op

revision = "xx8c4d5e6f7a"
down_revision = "ww7b3c4d5e6f"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("cashback_rules", "customer_kind", "VARCHAR(20) NOT NULL DEFAULT 'ALL'"),
)


def upgrade() -> None:
    for table, column, ddl in _COLUMNS:
        op.execute(f'ALTER TABLE IF EXISTS "{table}" ADD COLUMN IF NOT EXISTS "{column}" {ddl}')


def downgrade() -> None:
    for table, column, _ddl in reversed(_COLUMNS):
        op.execute(f'ALTER TABLE IF EXISTS "{table}" DROP COLUMN IF EXISTS "{column}"')
