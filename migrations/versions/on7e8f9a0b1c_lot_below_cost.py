"""Partiyani tannarxidan past sotish taqiqi: 1C `STOCK` elementida `allow_below_cost` (`docs/1C_RETAIL_API.md` 2.6.0).

`stock_lots.allow_below_cost`: `false` — shu kirim (partiya) tannarxidan past sotilmasin; bo'sh / `true` — cheklov
yo'q. Mavjud hamma partiya bo'sh qoladi — hech narsa o'zgarmaydi. Idempotent (`IF NOT EXISTS`): runtime kafolati
(RUNTIME_COLUMNS) ustunni oldin qo'shgan bo'lishi mumkin.

Revision ID: on7e8f9a0b1c
Revises: nm6d7e8f9a0b
"""
from alembic import op

revision = "on7e8f9a0b1c"
down_revision = "nm6d7e8f9a0b"
branch_labels = None
depends_on = None

COLUMNS = (
    ("stock_lots", "allow_below_cost", "BOOLEAN"),
)


def upgrade() -> None:
    for table, column, ddl in COLUMNS:
        op.execute(f'ALTER TABLE "{table}" ADD COLUMN IF NOT EXISTS "{column}" {ddl}')


def downgrade() -> None:
    for table, column, _ in reversed(COLUMNS):
        op.execute(f'ALTER TABLE "{table}" DROP COLUMN IF EXISTS "{column}"')
