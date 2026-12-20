"""user_warehouses — foydalanuvchiga biriktirilgan omborlar (o'z filialidan, istalgancha)

Revision ID: c1d7e9f3a5b2
Revises: b8d2e5f1c4a7
Create Date: 2026-09-10
"""
import sqlalchemy as sa
from alembic import op

revision = "c1d7e9f3a5b2"
down_revision = "b8d2e5f1c4a7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_warehouses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("warehouse_id", sa.Integer(), sa.ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("user_id", "warehouse_id", name="uq_user_warehouse"),
    )
    op.create_index("ix_user_warehouses_user_id", "user_warehouses", ["user_id"])
    op.create_index("ix_user_warehouses_warehouse_id", "user_warehouses", ["warehouse_id"])


def downgrade() -> None:
    op.drop_index("ix_user_warehouses_warehouse_id", table_name="user_warehouses")
    op.drop_index("ix_user_warehouses_user_id", table_name="user_warehouses")
    op.drop_table("user_warehouses")
