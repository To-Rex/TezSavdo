"""Kitchen v2.1 (spec v2 U11, U13): filial narxi tarixi (`kitchen_price_history`) va kunlik qoldiqni keyingi kunga
o'tkazish (carry-forward: `kitchen_days.carried_to_day_id`, `kitchen_day_balances.carried_in/carried_out`).

Faqat oshxona jadvallari; ustunlar ixtiyoriy/standartli (IF NOT EXISTS), yangi jadval modeldan (`checkfirst`).
Magazin jadvallariga tegilmaydi; mavjud ma'lumot o'zgarmaydi (carry-forward standart o'chiq).

Revision ID: rr2c8d9e0f1a
Revises: qq1b7c8d9e0f
"""
from alembic import op

revision = "rr2c8d9e0f1a"
down_revision = "qq1b7c8d9e0f"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("kitchen_days", "carried_to_day_id", "INTEGER"),
    ("kitchen_day_balances", "carried_in", "NUMERIC(14,3) NOT NULL DEFAULT 0"),
    ("kitchen_day_balances", "carried_out", "NUMERIC(14,3) NOT NULL DEFAULT 0"),
)


def upgrade() -> None:
    for table, column, ddl in _COLUMNS:
        op.execute(f'ALTER TABLE IF EXISTS "{table}" ADD COLUMN IF NOT EXISTS "{column}" {ddl}')
    import apps  # noqa: F401 — hamma modellar metadata'da
    from apps.kitchen.v2.models import KitchenPriceHistory

    KitchenPriceHistory.__table__.create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    op.execute('DROP TABLE IF EXISTS "kitchen_price_history"')
    for table, column, _ddl in reversed(_COLUMNS):
        op.execute(f'ALTER TABLE IF EXISTS "{table}" DROP COLUMN IF EXISTS "{column}"')
