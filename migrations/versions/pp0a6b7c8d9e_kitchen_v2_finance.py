"""Kitchen v2.1 (spec v2 U05–U07): settle paytida muzlaydigan qator qiymati (`settled_qty`, `service_amount`) va
qaytarish turi (`kitchen_order_returns.kind`: RETURN | REVERSAL).

Faqat oshxona jadvallariga ixtiyoriy/standartli ustunlar (IF NOT EXISTS) — runtime kafolati oldin qo'shgan
bo'lishi mumkin. Magazin (RETAIL) jadvallariga tegilmaydi; mavjud ma'lumot o'zgarmaydi.

Revision ID: pp0a6b7c8d9e
Revises: oo9f5a6b7c8d
"""
from alembic import op

revision = "pp0a6b7c8d9e"
down_revision = "oo9f5a6b7c8d"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("kitchen_order_items", "settled_qty", "NUMERIC(14,3)"),
    ("kitchen_order_items", "service_amount", "NUMERIC(16,2) NOT NULL DEFAULT 0"),
    ("kitchen_order_returns", "kind", "VARCHAR(20) NOT NULL DEFAULT 'RETURN'"),
)


def upgrade() -> None:
    for table, column, ddl in _COLUMNS:
        op.execute(f'ALTER TABLE IF EXISTS "{table}" ADD COLUMN IF NOT EXISTS "{column}" {ddl}')


def downgrade() -> None:
    for table, column, _ddl in reversed(_COLUMNS):
        op.execute(f'ALTER TABLE IF EXISTS "{table}" DROP COLUMN IF EXISTS "{column}"')
