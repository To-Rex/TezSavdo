"""scale_slots — tarozi PLU sloti (kompaniya ichida noyob, tovar boshiga bitta)

Revision ID: f4b7c2d9e1a3
Revises: e9a3f27b1c05
Create Date: 2026-09-04
"""
import sqlalchemy as sa
from alembic import op

revision = "f4b7c2d9e1a3"
down_revision = "e9a3f27b1c05"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "scale_slots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id"), nullable=False),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("scale_plu", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_scale_slots_company_id", "scale_slots", ["company_id"])
    op.create_index("ix_scale_slots_product_id", "scale_slots", ["product_id"])
    # Kompaniya ichida: bitta slot → bitta tovar, bitta tovar → bitta slot (faol qatorlar)
    op.create_index("uq_scale_slot_company_plu", "scale_slots", ["company_id", "scale_plu"],
                    unique=True, postgresql_where=sa.text("deleted_at IS NULL"))
    op.create_index("uq_scale_slot_company_product", "scale_slots", ["company_id", "product_id"],
                    unique=True, postgresql_where=sa.text("deleted_at IS NULL"))


def downgrade() -> None:
    op.drop_index("uq_scale_slot_company_product", table_name="scale_slots")
    op.drop_index("uq_scale_slot_company_plu", table_name="scale_slots")
    op.drop_index("ix_scale_slots_product_id", table_name="scale_slots")
    op.drop_index("ix_scale_slots_company_id", table_name="scale_slots")
    op.drop_table("scale_slots")
