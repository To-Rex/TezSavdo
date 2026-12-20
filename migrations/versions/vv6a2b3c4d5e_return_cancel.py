"""Qaytarishni bekor qilish (storno): `sale_returns.status` (COMPLETED | CANCELLED), `cancelled_at`,
`cancelled_by`, `cancel_reason`.

Qaytarish yozuvi o'chirilmaydi — status CANCELLED bo'ladi, tovar ombordan qayta chiqadi, mijoz qarzi
va kassa harakati teskari yoziladi, 1C ga RETURN/CANCEL boradi. Mavjud qaytarishlar COMPLETED.
Idempotent — runtime kafolati (RUNTIME_COLUMNS) ustunni oldin qo'shib qo'ygan bo'lishi mumkin.

Revision ID: vv6a2b3c4d5e
Revises: uu5f1a2b3c4d
"""
from alembic import op

revision = "vv6a2b3c4d5e"
down_revision = "uu5f1a2b3c4d"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("sale_returns", "status", "VARCHAR(20) NOT NULL DEFAULT 'COMPLETED'"),
    ("sale_returns", "cancelled_at", "TIMESTAMP"),
    ("sale_returns", "cancelled_by", "VARCHAR(100)"),
    ("sale_returns", "cancel_reason", "VARCHAR(500)"),
)


def upgrade() -> None:
    for table, column, ddl in _COLUMNS:
        op.execute(f'ALTER TABLE IF EXISTS "{table}" ADD COLUMN IF NOT EXISTS "{column}" {ddl}')


def downgrade() -> None:
    for table, column, _ddl in reversed(_COLUMNS):
        op.execute(f'ALTER TABLE IF EXISTS "{table}" DROP COLUMN IF EXISTS "{column}"')
