"""Partiya tannarxi boshqa valyutada: 1C `STOCK` elementida `cost_price` + `currency` (`docs/MULTI_CURRENCY.md` 12).

`stock_lots.cost_price` avvalgidek HAR DOIM so'mda (sotuv tannarxi, hisobotlar shuni o'qiydi). Asl narx yonida:

* `cost_cur` — tannarx o'z valyutasida (7.50);
* `cost_currency` — o'sha valyuta (USD); bo'sh — tannarx so'mda kelgan (mavjud hamma partiya, avvalgidek);
* `currency_rate` — so'mga qaysi kurs bilan o'girilgan (kirim kunidagi kurs).

Hammasi qo'shimcha va bo'sh — mavjud partiyalar o'zgarmaydi. Idempotent (`IF NOT EXISTS`): runtime kafolati
(RUNTIME_COLUMNS) ustunni oldin qo'shgan bo'lishi mumkin.

Revision ID: nm6d7e8f9a0b
Revises: ml5c6d7e8f9a
"""
from alembic import op

revision = "nm6d7e8f9a0b"
down_revision = "ml5c6d7e8f9a"
branch_labels = None
depends_on = None

COLUMNS = (
    ("stock_lots", "cost_cur", "NUMERIC(18,6)"),
    ("stock_lots", "cost_currency", "VARCHAR(10)"),
    ("stock_lots", "currency_rate", "NUMERIC(18,6)"),
)


def upgrade() -> None:
    for table, column, ddl in COLUMNS:
        op.execute(f'ALTER TABLE "{table}" ADD COLUMN IF NOT EXISTS "{column}" {ddl}')


def downgrade() -> None:
    for table, column, _ in reversed(COLUMNS):
        op.execute(f'ALTER TABLE "{table}" DROP COLUMN IF EXISTS "{column}"')
