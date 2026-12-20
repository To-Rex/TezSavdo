"""To'plam (sovg'a to'plami): `products.is_bundle`, tarkib jadvali `product_bundle_items`, sotuv / qaytarish qatoridagi
`bundle` tamg'asi.

Egasining talabi (2026-12-04): bitta tovar ichida do'kondagi boshqa tovarlar (bayram sovg'asi). 1C PRODUCT ning `bundle`
kaliti bilan yuklaydi; kassa bitta kodni skanerlaydi — to'plam bitta qator bo'lib sotiladi, fiskal chekda ichidagi tovarlar
alohida. Hammasi standart bo'sh / false — oddiy tovarlar va mavjud sotuvlar uchun hech narsa o'zgarmaydi.

Idempotent: runtime kafolati (`config/tenancy.py` RUNTIME_COLUMNS / `_runtime_tables`) oldin yaratgan bo'lishi mumkin.

Revision ID: fk8f9a0b1c2d
Revises: fj7e8f9a0b1c
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "fk8f9a0b1c2d"
down_revision = "fj7e8f9a0b1c"
branch_labels = None
depends_on = None


def _columns(bind, table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(bind).get_columns(table)}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "is_bundle" not in _columns(bind, "products"):
        op.add_column("products", sa.Column("is_bundle", sa.Boolean(), nullable=False, server_default=sa.false()))
    for table in ("sale_items", "sale_return_items"):
        if "bundle" not in _columns(bind, table):
            op.add_column(table, sa.Column("bundle", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    if not inspector.has_table("product_bundle_items"):
        op.create_table(
            "product_bundle_items",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True, nullable=False),
            sa.Column("bundle_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
            sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
            sa.Column("quantity", sa.Numeric(14, 3), nullable=False),
            sa.Column("mode", sa.String(10), nullable=False, server_default="SUBTRACT"),
            sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.Column("deleted_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint("bundle_id", "product_id", name="uq_product_bundle_item"),
        )
        op.create_index("ix_product_bundle_items_bundle_id", "product_bundle_items", ["bundle_id"])
        op.create_index("ix_product_bundle_items_product_id", "product_bundle_items", ["product_id"])


def downgrade() -> None:
    bind = op.get_bind()
    if sa.inspect(bind).has_table("product_bundle_items"):
        op.drop_table("product_bundle_items")
    for table in ("sale_return_items", "sale_items"):
        if "bundle" in _columns(bind, table):
            op.drop_column(table, "bundle")
    if "is_bundle" in _columns(bind, "products"):
        op.drop_column("products", "is_bundle")
