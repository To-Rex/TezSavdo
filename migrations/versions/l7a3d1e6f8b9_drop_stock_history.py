"""`has_stock_history` belgisi, trigger va funksiyalarini olib tashlash.

Sotuv sharti endi faqat narxga bog'liq (`price > 0`). Kirim tarixi sotuvda
tekshirilmaydi, shuning uchun `products.has_stock_history` ustuni va
`stocks` dagi uni yurituvchi triggerlar keraksiz. Bu migration ularni
xavfsiz, `IF EXISTS` bilan tozalaydi; mavjud sotuv/qoldiq funksiyalari
o'zgarmaydi.

Revision ID: l7a3d1e6f8b9
Revises: k6f2c0d5e7a8
"""
from alembic import op


revision = "l7a3d1e6f8b9"
down_revision = "k6f2c0d5e7a8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_stock_history_update ON stocks")
        op.execute("DROP TRIGGER IF EXISTS trg_stock_history_insert ON stocks")
        op.execute("DROP FUNCTION IF EXISTS mx_mark_stock_history()")
    op.execute("ALTER TABLE products DROP COLUMN IF EXISTS has_stock_history")


def downgrade() -> None:
    op.execute(
        "ALTER TABLE products ADD COLUMN IF NOT EXISTS has_stock_history "
        "BOOLEAN NOT NULL DEFAULT false"
    )
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    op.execute(
        """
        UPDATE products p
        SET has_stock_history = true
        WHERE EXISTS (
            SELECT 1 FROM stocks s
            WHERE s.product_id = p.id AND s.quantity > 0
        ) OR EXISTS (
            SELECT 1 FROM stock_movements m
            WHERE m.product_id = p.id AND m.quantity > 0
        )
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION mx_mark_stock_history() RETURNS trigger AS $$
        BEGIN
            UPDATE products
            SET has_stock_history = true
            WHERE id = NEW.product_id AND has_stock_history = false;
            RETURN NULL;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute("DROP TRIGGER IF EXISTS trg_stock_history_insert ON stocks")
    op.execute(
        """
        CREATE TRIGGER trg_stock_history_insert
        AFTER INSERT ON stocks
        FOR EACH ROW
        WHEN (NEW.quantity > 0)
        EXECUTE FUNCTION mx_mark_stock_history()
        """
    )
    op.execute("DROP TRIGGER IF EXISTS trg_stock_history_update ON stocks")
    op.execute(
        """
        CREATE TRIGGER trg_stock_history_update
        AFTER UPDATE OF quantity ON stocks
        FOR EACH ROW
        WHEN (NEW.quantity > OLD.quantity)
        EXECUTE FUNCTION mx_mark_stock_history()
        """
    )
