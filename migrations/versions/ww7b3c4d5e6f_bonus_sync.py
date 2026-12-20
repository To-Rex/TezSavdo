"""Kashbek bonus harakatlarining 1C holati: `customer_bonus_transactions.synced_to_1c`, `onec_document_id`.

Bonus (ACCRUAL/SPEND/EXPIRE/CORRECTION) endi 1C ga ham boradi (navbat `BONUS` + pull `GET /cashback/transactions`,
`GET /branch-data/{kod}/cashback`) — sotuv/qaytarish/qarz to'lovi bilan bir xil belgi. Mavjud yozuvlar
`synced_to_1c=false` — 1C ularni birinchi pull'da oladi. Idempotent (RUNTIME_COLUMNS oldin qo'shgan bo'lishi mumkin).

Revision ID: ww7b3c4d5e6f
Revises: vv6a2b3c4d5e
"""
from alembic import op

revision = "ww7b3c4d5e6f"
down_revision = "vv6a2b3c4d5e"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("customer_bonus_transactions", "synced_to_1c", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("customer_bonus_transactions", "onec_document_id", "VARCHAR(100)"),
)


def upgrade() -> None:
    for table, column, ddl in _COLUMNS:
        op.execute(f'ALTER TABLE IF EXISTS "{table}" ADD COLUMN IF NOT EXISTS "{column}" {ddl}')


def downgrade() -> None:
    for table, column, _ddl in reversed(_COLUMNS):
        op.execute(f'ALTER TABLE IF EXISTS "{table}" DROP COLUMN IF EXISTS "{column}"')
