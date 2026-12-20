"""Partiya (FIFO) hisobi: `stock_lots`, `stock_lot_moves`, `sale_items.cost_price`.

Nega: ombor bitta raqam (`stocks.quantity`) yuritadi — «10 dona 5 000 dan, keyin
15 dona 7 000 dan keldi» bilinmaydi. Tannarx aniq emas, foyda hisoboti aralashadi.

**Faqat 1C O'CHIQ kompaniyada ishlaydi** (`apps/warehouse/lots.py` → `enabled()`).
1C qoldiqni butun raqam bilan yuboradi — partiya yig'indisi unga teng chiqmaydi.

Bu migratsiya:

  1. Ikki jadvalni yaratadi (`stock_lots`, `stock_lot_moves`).
  2. **Mavjud qoldiqlarni bitta «boshlang'ich» partiyaga aylantiradi** (`OPENING`).
     Aks holda hamma tovar «partiyasiz» qolib, FIFO ishlamaydi va birinchi sotuvda
     partiya qoldig'i manfiyga tushardi. Tannarx — `products.cost_price`,
     sana — qoldiqning oxirgi harakati (bo'lmasa bugun).

Idempotent: jadval/ustun mavjud bo'lsa qayta yaratilmaydi; `OPENING` partiyasi
faqat partiyasi yo'q `stocks` qatorlari uchun ochiladi.

Revision ID: fm0b1c2d3e4f
Revises: fl9a0b1c2d3e
"""
from alembic import op
import sqlalchemy as sa

revision = "fm0b1c2d3e4f"
down_revision = "fl9a0b1c2d3e"
branch_labels = None
depends_on = None


def _has_table(bind, name: str) -> bool:
    return sa.inspect(bind).has_table(name)


def upgrade() -> None:
    bind = op.get_bind()

    if not _has_table(bind, "stock_lots"):
        op.create_table(
            "stock_lots",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"),
                      nullable=False),
            sa.Column("warehouse_id", sa.Integer(), sa.ForeignKey("warehouses.id", ondelete="CASCADE"),
                      nullable=False),
            sa.Column("quantity", sa.Numeric(14, 3), nullable=False),
            sa.Column("quantity_left", sa.Numeric(14, 3), nullable=False),
            sa.Column("cost_price", sa.Numeric(16, 4), nullable=False, server_default="0"),
            sa.Column("received_at", sa.DateTime(), nullable=False),
            sa.Column("expiry_date", sa.Date(), nullable=True),
            sa.Column("source", sa.String(20), nullable=False, server_default="INCOME"),
            sa.Column("document_type", sa.String(50), nullable=True),
            sa.Column("document_id", sa.String(100), nullable=True),
            sa.Column("note", sa.String(255), nullable=True),
            sa.Column("is_closed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.Column("deleted_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_stock_lots_product_id", "stock_lots", ["product_id"])
        op.create_index("ix_stock_lots_warehouse_id", "stock_lots", ["warehouse_id"])
        op.create_index("ix_stock_lots_document_id", "stock_lots", ["document_id"])
        op.create_index(
            "ix_stock_lots_fifo", "stock_lots", ["product_id", "warehouse_id", "received_at"],
            postgresql_where=sa.text("quantity_left > 0"))
        op.create_index(
            "ix_stock_lots_expiry", "stock_lots", ["expiry_date"],
            postgresql_where=sa.text("quantity_left > 0 AND expiry_date IS NOT NULL"))

    if not _has_table(bind, "stock_lot_moves"):
        op.create_table(
            "stock_lot_moves",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("lot_id", sa.Integer(), sa.ForeignKey("stock_lots.id", ondelete="CASCADE"),
                      nullable=True),
            sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"),
                      nullable=False),
            sa.Column("warehouse_id", sa.Integer(), sa.ForeignKey("warehouses.id", ondelete="CASCADE"),
                      nullable=False),
            sa.Column("quantity", sa.Numeric(14, 3), nullable=False),
            sa.Column("cost_price", sa.Numeric(16, 4), nullable=False, server_default="0"),
            sa.Column("document_type", sa.String(50), nullable=False),
            sa.Column("document_id", sa.String(100), nullable=True),
            sa.Column("note", sa.String(255), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.Column("deleted_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_stock_lot_moves_doc", "stock_lot_moves", ["document_type", "document_id"])
        op.create_index("ix_stock_lot_moves_lot", "stock_lot_moves", ["lot_id"])
        op.create_index("ix_stock_lot_moves_product_id", "stock_lot_moves", ["product_id"])

    # Sotuv qatoridagi tannarx surati — foyda hisoboti partiya bo'yicha (fo2c3d4e5f6a)
    cols = {c["name"] for c in sa.inspect(bind).get_columns("sale_items")}
    if "cost_price" not in cols:
        op.add_column("sale_items", sa.Column("cost_price", sa.Numeric(16, 4), nullable=True))

    # Mavjud qoldiqlar -> bitta «boshlang'ich» partiya (faqat partiyasi yo'qlarga)
    if _has_table(bind, "stocks") and _has_table(bind, "stock_lots"):
        bind.execute(sa.text("""
            INSERT INTO stock_lots (product_id, warehouse_id, quantity, quantity_left,
                                    cost_price, received_at, source, note, is_closed, created_at)
            SELECT s.product_id, s.warehouse_id, s.quantity, s.quantity,
                   COALESCE(p.cost_price, 0),
                   COALESCE(
                     (SELECT max(m.created_at) FROM stock_movements m
                       WHERE m.product_id = s.product_id AND m.warehouse_id = s.warehouse_id),
                     now()),
                   'OPENING', 'Boshlang''ich qoldiq (partiya hisobi yoqilganda)', false, now()
              FROM stocks s
              LEFT JOIN products p ON p.id = s.product_id
             WHERE s.quantity > 0
               AND NOT EXISTS (SELECT 1 FROM stock_lots l
                                WHERE l.product_id = s.product_id
                                  AND l.warehouse_id = s.warehouse_id)
        """))


def downgrade() -> None:
    bind = op.get_bind()
    if _has_table(bind, "stock_lot_moves"):
        op.drop_table("stock_lot_moves")
    if _has_table(bind, "stock_lots"):
        op.drop_table("stock_lots")
    cols = {c["name"] for c in sa.inspect(bind).get_columns("sale_items")}
    if "cost_price" in cols:
        op.drop_column("sale_items", "cost_price")
