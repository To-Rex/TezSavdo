"""Savatdan o'chirilganlar: kassa dasturi savatdan sotilmasdan chiqib ketgan har tovarni yozadi
(`cart_removals`) — qaysi tovar, qancha, kim, qayerda, qachon, savat sotilgan bo'lsa qaysi chek.
Hech narsa o'chirilmaydi.

Revision ID: d8e4f2a6b7c9
Revises: c7f3a1b2d4e5
"""
from alembic import op
import sqlalchemy as sa

revision = "d8e4f2a6b7c9"
down_revision = "c7f3a1b2d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "cart_removals",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("external_id", sa.String(100), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False, server_default="REMOVE"),
        sa.Column("product_id", sa.Integer(), nullable=True),
        sa.Column("product_name", sa.String(300), nullable=False, server_default=""),
        sa.Column("barcode", sa.String(100), nullable=True),
        sa.Column("quantity", sa.Numeric(14, 3), nullable=False, server_default="0"),
        sa.Column("price", sa.Numeric(16, 2), nullable=False, server_default="0"),
        sa.Column("amount", sa.Numeric(16, 2), nullable=False, server_default="0"),
        sa.Column("cashier_id", sa.Integer(), nullable=True),
        sa.Column("cashier_name", sa.String(150), nullable=True),
        sa.Column("station_id", sa.Integer(), nullable=True),
        sa.Column("branch_id", sa.Integer(), nullable=True),
        sa.Column("device_uuid", sa.String(100), nullable=True),
        sa.Column("cart_id", sa.String(100), nullable=False, server_default=""),
        sa.Column("sale_external_id", sa.String(100), nullable=True),
        sa.Column("happened_at", sa.DateTime(), nullable=False),
        sa.Column("undone", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_cart_removals_external_id", "cart_removals", ["external_id"], unique=True)
    op.create_index("ix_cart_removals_product_id", "cart_removals", ["product_id"])
    op.create_index("ix_cart_removals_cashier_id", "cart_removals", ["cashier_id"])
    op.create_index("ix_cart_removals_station_id", "cart_removals", ["station_id"])
    op.create_index("ix_cart_removals_branch_id", "cart_removals", ["branch_id"])
    op.create_index("ix_cart_removals_cart_id", "cart_removals", ["cart_id"])
    op.create_index("ix_cart_removals_sale_external_id", "cart_removals", ["sale_external_id"])
    op.create_index("ix_cart_removals_happened", "cart_removals", ["happened_at"])
    op.create_index("ix_cart_removals_cashier_happened", "cart_removals", ["cashier_id", "happened_at"])


def downgrade() -> None:
    for name in ("ix_cart_removals_cashier_happened", "ix_cart_removals_happened", "ix_cart_removals_sale_external_id",
                 "ix_cart_removals_cart_id", "ix_cart_removals_branch_id", "ix_cart_removals_station_id",
                 "ix_cart_removals_cashier_id", "ix_cart_removals_product_id", "ix_cart_removals_external_id"):
        op.drop_index(name, table_name="cart_removals")
    op.drop_table("cart_removals")
