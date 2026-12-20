"""MX Food so'rovlari (2026-11-21, `docs/Specification/BACKEND_CHANGE_REQUESTS_new.md`): hammasi QO'SHIMCHA.

* `kitchen_days.reopen_log` — xato yopilgan kunni o'sha sanada qayta ochish izi (CR6);
* `kitchen_branch_settings`: `station_required`, `merge_open_tickets` (CR3), `self_service_enabled`,
  `self_service_service_charge` (CR11) — hammasi standart o'chiq (avvalgi xatti-harakat);
* `kitchen_orders.service_mode` — STANDARD (mavjud buyurtmalar) | SELF_SERVICE (CR11);
* `kitchen_order_items.composition_version`, `base_price` — tarkibli taom qatori (CR10);
* yangi jadvallar: `kitchen_compositions`, `kitchen_composition_groups`, `kitchen_composition_options`,
  `kitchen_order_item_components` (CR10).

Idempotent (`IF NOT EXISTS` / `checkfirst`): runtime kafolati (RUNTIME_COLUMNS, kitchen RUNTIME_TABLE_ORDER) oldin
qo'shgan bo'lishi mumkin.

Revision ID: al1d7e8f9a0b
Revises: ak0c6d7e8f9a
"""
from alembic import op

revision = "al1d7e8f9a0b"
down_revision = "ak0c6d7e8f9a"
branch_labels = None
depends_on = None

COLUMNS = (
    ("kitchen_days", "reopen_log", "JSONB NOT NULL DEFAULT '[]'::jsonb"),
    ("kitchen_branch_settings", "station_required", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("kitchen_branch_settings", "merge_open_tickets", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("kitchen_branch_settings", "self_service_enabled", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("kitchen_branch_settings", "self_service_service_charge", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("kitchen_orders", "service_mode", "VARCHAR(20) NOT NULL DEFAULT 'STANDARD'"),
    ("kitchen_order_items", "composition_version", "INTEGER"),
    ("kitchen_order_items", "base_price", "NUMERIC(16,2)"),
)
TABLES = ("kitchen_compositions", "kitchen_composition_groups", "kitchen_composition_options", "kitchen_order_item_components")


def upgrade() -> None:
    import apps  # noqa: F401 — hamma modellar metadata'da
    from apps.kitchen.v2.models import (KitchenComposition, KitchenCompositionGroup, KitchenCompositionOption,
                                        KitchenOrderItemComponent)
    for table, column, ddl in COLUMNS:
        op.execute(f'ALTER TABLE "{table}" ADD COLUMN IF NOT EXISTS "{column}" {ddl}')
    bind = op.get_bind()
    for model in (KitchenComposition, KitchenCompositionGroup, KitchenCompositionOption, KitchenOrderItemComponent):
        model.__table__.create(bind, checkfirst=True)


def downgrade() -> None:
    for table in reversed(TABLES):
        op.execute(f'DROP TABLE IF EXISTS "{table}"')
    for table, column, _ in reversed(COLUMNS):
        op.execute(f'ALTER TABLE "{table}" DROP COLUMN IF EXISTS "{column}"')
