"""Tovar hech bo'lmaganda bir marta kirim ko'rganini bildiruvchi flag.

Eslatma: keyinchalik sotuv sharti faqat narxga (`price > 0`) o'zgartirildi;
`has_stock_history` tarixiy belgi sifatida saqlanadi, sotuvda tekshirilmaydi.
Bayroqni har bir sotuvda hisoblash o'rniga `stocks.quantity` musbat bo'lganda
trigger bir marta `true` qiladi — sotuv yo'lida qo'shimcha so'rov yo'q.

Revision ID: j5e1b9c3d4f7
Revises: i4d0f8a2b3c6
"""
from alembic import op
import sqlalchemy as sa

revision = "j5e1b9c3d4f7"
down_revision = "i4d0f8a2b3c6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "products",
        sa.Column(
            "has_stock_history",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )

    # Mavjud tovarlar: hozir qoldiq musbat yoki tarixda biror musbat
    # harakat bo'lsa — kirim ko'rgan hisoblanadi.
    op.execute(
        """
        UPDATE products p
        SET has_stock_history = true
        WHERE EXISTS (
            SELECT 1 FROM stocks s
            WHERE s.product_id = p.id AND s.quantity > 0
        )
        """
    )
    # Qolganlar: hozir qoldiq 0, lekin tarixda musbat harakat bo'lgan.
    op.execute(
        """
        UPDATE products p
        SET has_stock_history = true
        WHERE p.has_stock_history = false
          AND EXISTS (
              SELECT 1 FROM stock_movements m
              WHERE m.product_id = p.id AND m.quantity > 0
          )
        """
    )

    if op.get_bind().dialect.name != "postgresql":
        return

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
        WHEN (NEW.quantity > 0 AND OLD.quantity <= 0)
        EXECUTE FUNCTION mx_mark_stock_history()
        """
    )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_stock_history_update ON stocks")
        op.execute("DROP TRIGGER IF EXISTS trg_stock_history_insert ON stocks")
        op.execute("DROP FUNCTION IF EXISTS mx_mark_stock_history()")
    op.drop_column("products", "has_stock_history")
