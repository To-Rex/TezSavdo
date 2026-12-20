"""Kitchen v2.1 (spec v2 U08, U13): filial sozlamalari (`kitchen_branch_settings`: xizmat haqi, ofitsiant komissiyasi,
carry-forward — hammasi standart o'chiq), buyurtmada narx siyosati snapshoti va summalar, qaytarishda xizmat haqi /
komissiya ulushi.

Faqat oshxona jadvallari; ustunlar ixtiyoriy/standartli (IF NOT EXISTS), yangi jadval modeldan (`checkfirst`).
Magazin jadvallariga tegilmaydi; mavjud buyurtmalar o'zgarmaydi (snapshot yo'q — xizmat haqi 0).

Revision ID: qq1b7c8d9e0f
Revises: pp0a6b7c8d9e
"""
from alembic import op

revision = "qq1b7c8d9e0f"
down_revision = "pp0a6b7c8d9e"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("kitchen_orders", "pricing_policy_version", "INTEGER"),
    ("kitchen_orders", "service_rate", "NUMERIC(5,2)"),
    ("kitchen_orders", "commission_rate", "NUMERIC(5,2)"),
    ("kitchen_orders", "discount_percent", "NUMERIC(5,2)"),
    ("kitchen_orders", "service_amount", "NUMERIC(16,2) NOT NULL DEFAULT 0"),
    ("kitchen_orders", "commission_amount", "NUMERIC(16,2) NOT NULL DEFAULT 0"),
    ("kitchen_order_returns", "service_amount", "NUMERIC(16,2) NOT NULL DEFAULT 0"),
    ("kitchen_order_returns", "commission_amount", "NUMERIC(16,2) NOT NULL DEFAULT 0"),
)


def upgrade() -> None:
    for table, column, ddl in _COLUMNS:
        op.execute(f'ALTER TABLE IF EXISTS "{table}" ADD COLUMN IF NOT EXISTS "{column}" {ddl}')
    import apps  # noqa: F401 — hamma modellar metadata'da
    from apps.kitchen.v2.models import KitchenBranchSettings

    KitchenBranchSettings.__table__.create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    op.execute('DROP TABLE IF EXISTS "kitchen_branch_settings"')
    for table, column, _ddl in reversed(_COLUMNS):
        op.execute(f'ALTER TABLE IF EXISTS "{table}" DROP COLUMN IF EXISTS "{column}"')
