"""Aksiya qoidalari: N+M (1+1, 2+1), savat summasi bo'yicha, to'plam, kategoriya bo'yicha, jadval.

- promotions: kind / scope va qoida ustunlari — hammasi default bilan, mavjud aksiyalar
  PRODUCT / PRODUCTS bo'lib avvalgidek ishlaydi.
- promotion_categories: aksiya ↔ kategoriya bog'lami.
- sale_items: qator qaysi aksiyadan qancha chegirma olgani (promotion_id, promotion_name, promo_discount);
  sales.promo_discount — chekdagi aksiya chegirmalari jami. Hech narsa o'chirilmaydi.

Revision ID: v0e6f4a7b8c9
Revises: u9d5e3f6a7b8
"""
from alembic import op
import sqlalchemy as sa

revision = "v0e6f4a7b8c9"
down_revision = "u9d5e3f6a7b8"
branch_labels = None
depends_on = None

_PROMO_COLUMNS = [
    sa.Column("kind", sa.String(20), nullable=False, server_default="PRODUCT"),
    sa.Column("scope", sa.String(20), nullable=False, server_default="PRODUCTS"),
    sa.Column("buy_qty", sa.Numeric(14, 3), nullable=False, server_default="0"),
    sa.Column("get_qty", sa.Numeric(14, 3), nullable=False, server_default="0"),
    sa.Column("get_discount_percent", sa.Numeric(5, 2), nullable=False, server_default="100"),
    sa.Column("min_qty", sa.Numeric(14, 3), nullable=False, server_default="0"),
    sa.Column("min_amount", sa.Numeric(16, 2), nullable=False, server_default="0"),
    sa.Column("max_discount", sa.Numeric(16, 2), nullable=False, server_default="0"),
    sa.Column("max_uses", sa.Integer(), nullable=False, server_default="0"),
    sa.Column("gift_product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="SET NULL"), nullable=True),
    sa.Column("gift_qty", sa.Numeric(14, 3), nullable=False, server_default="0"),
    sa.Column("priority", sa.Integer(), nullable=False, server_default="0"),
    sa.Column("stackable", sa.Boolean(), nullable=False, server_default=sa.false()),
    sa.Column("mix_and_match", sa.Boolean(), nullable=False, server_default=sa.false()),
    sa.Column("customer_only", sa.Boolean(), nullable=False, server_default=sa.false()),
    sa.Column("days_of_week", sa.String(20), nullable=False, server_default=""),
    sa.Column("time_from", sa.String(5), nullable=False, server_default=""),
    sa.Column("time_to", sa.String(5), nullable=False, server_default=""),
    sa.Column("receipt_text", sa.String(200), nullable=False, server_default=""),
]


def upgrade() -> None:
    for col in _PROMO_COLUMNS:
        op.add_column("promotions", col)
    op.create_index("ix_promotions_gift_product_id", "promotions", ["gift_product_id"])
    op.create_table(
        "promotion_categories",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("promotion_id", sa.Integer(), sa.ForeignKey("promotions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("category_id", sa.Integer(), sa.ForeignKey("product_categories.id", ondelete="CASCADE"),
                  nullable=False),
        sa.UniqueConstraint("promotion_id", "category_id", name="uq_promotion_category"),
    )
    op.create_index("ix_promotion_categories_promotion_id", "promotion_categories", ["promotion_id"])
    op.create_index("ix_promotion_categories_category_id", "promotion_categories", ["category_id"])
    op.add_column("sale_items", sa.Column("promotion_id", sa.Integer(),
                                          sa.ForeignKey("promotions.id", ondelete="SET NULL"), nullable=True))
    op.add_column("sale_items", sa.Column("promotion_name", sa.String(200), nullable=True))
    op.add_column("sale_items", sa.Column("promo_discount", sa.Numeric(16, 2), nullable=False, server_default="0"))
    op.create_index("ix_sale_items_promotion_id", "sale_items", ["promotion_id"])
    op.add_column("sales", sa.Column("promo_discount", sa.Numeric(16, 2), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("sales", "promo_discount")
    op.drop_index("ix_sale_items_promotion_id", table_name="sale_items")
    for name in ("promo_discount", "promotion_name", "promotion_id"):
        op.drop_column("sale_items", name)
    op.drop_index("ix_promotion_categories_category_id", table_name="promotion_categories")
    op.drop_index("ix_promotion_categories_promotion_id", table_name="promotion_categories")
    op.drop_table("promotion_categories")
    op.drop_index("ix_promotions_gift_product_id", table_name="promotions")
    for col in reversed(_PROMO_COLUMNS):
        op.drop_column("promotions", col.name)
