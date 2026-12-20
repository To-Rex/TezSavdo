"""Kitchen v2 — restoran kontrakti: bron, seating, qavat, oshxona bo'limlari, kunlik porsiya
ledgeri, ticketlar (miqdor bucketlari), davomat (GPS), chop (print agent), rasm sessiyalari,
Idempotency-Key va hodisalar (outbox).

Yangi jadvallar modellardan yaratiladi (`checkfirst=True` — runtime kafolati oldin yaratgan
bo'lishi mumkin); v1 oshxona jadvallariga faqat IXTIYORIY/standartli ustunlar qo'shiladi
(IF NOT EXISTS). Magazin (RETAIL) jadvallariga tegilmaydi; mavjud ma'lumot o'zgarmaydi.

Revision ID: oo9f5a6b7c8d
Revises: nn8e4f5a6b7c
"""
from alembic import op

revision = "oo9f5a6b7c8d"
down_revision = "nn8e4f5a6b7c"
branch_labels = None
depends_on = None

_V1_COLUMNS = (
    ("kitchen_halls", "floor_id", "INTEGER"),
    ("kitchen_halls", "version", "INTEGER NOT NULL DEFAULT 1"),
    ("kitchen_tables", "place_type", "VARCHAR(10) NOT NULL DEFAULT 'TABLE'"),
    ("kitchen_tables", "version", "INTEGER NOT NULL DEFAULT 1"),
    ("kitchen_orders", "workflow_version", "INTEGER NOT NULL DEFAULT 1"),
    ("kitchen_orders", "seating_id", "INTEGER"),
    ("kitchen_orders", "financial_status", "VARCHAR(20) NOT NULL DEFAULT 'UNPAID'"),
    ("kitchen_orders", "kitchen_status", "VARCHAR(20) NOT NULL DEFAULT 'PENDING'"),
    ("kitchen_orders", "occupancy_status", "VARCHAR(20) NOT NULL DEFAULT 'NOT_APPLICABLE'"),
    ("kitchen_orders", "version", "INTEGER NOT NULL DEFAULT 1"),
    ("kitchen_orders", "debt_amount", "NUMERIC(16,2) NOT NULL DEFAULT 0"),
    ("kitchen_orders", "debt_due_date", "DATE"),
    ("kitchen_orders", "paid_at", "TIMESTAMP"),
    ("kitchen_order_items", "ticket_id", "INTEGER"),
    ("kitchen_order_items", "client_line_id", "VARCHAR(100)"),
    ("kitchen_order_items", "station_id", "INTEGER"),
    ("kitchen_order_items", "day_id", "INTEGER"),
    ("kitchen_order_items", "availability_mode", "VARCHAR(20)"),
    ("kitchen_order_items", "waiting_qty", "NUMERIC(14,3) NOT NULL DEFAULT 0"),
    ("kitchen_order_items", "preparing_qty", "NUMERIC(14,3) NOT NULL DEFAULT 0"),
    ("kitchen_order_items", "ready_qty", "NUMERIC(14,3) NOT NULL DEFAULT 0"),
    ("kitchen_order_items", "handed_qty", "NUMERIC(14,3) NOT NULL DEFAULT 0"),
    ("kitchen_order_items", "cancelled_qty", "NUMERIC(14,3) NOT NULL DEFAULT 0"),
    ("kitchen_order_items", "returned_qty", "NUMERIC(14,3) NOT NULL DEFAULT 0"),
    ("kitchen_order_items", "version", "INTEGER NOT NULL DEFAULT 1"),
)


def upgrade() -> None:
    for table, column, ddl in _V1_COLUMNS:
        op.execute(f'ALTER TABLE "{table}" ADD COLUMN IF NOT EXISTS "{column}" {ddl}')
    op.execute("CREATE INDEX IF NOT EXISTS ix_kitchen_halls_floor_id ON kitchen_halls (floor_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_kitchen_order_items_ticket_id ON kitchen_order_items (ticket_id)")
    op.execute("""CREATE UNIQUE INDEX IF NOT EXISTS uq_kitchen_order_items_client_line
                  ON kitchen_order_items (order_id, client_line_id) WHERE client_line_id IS NOT NULL""")

    import apps  # noqa: F401 — hamma modellar metadata'da
    from apps.kitchen.v2 import models as v2

    bind = op.get_bind()
    for model in v2.RUNTIME_TABLE_ORDER:
        model.__table__.create(bind, checkfirst=True)


def downgrade() -> None:
    from apps.kitchen.v2 import models as v2

    bind = op.get_bind()
    for model in reversed(v2.RUNTIME_TABLE_ORDER):
        model.__table__.drop(bind, checkfirst=True)
    op.execute("DROP INDEX IF EXISTS uq_kitchen_order_items_client_line")
    for table, column, _ in reversed(_V1_COLUMNS):
        op.execute(f'ALTER TABLE "{table}" DROP COLUMN IF EXISTS "{column}"')
