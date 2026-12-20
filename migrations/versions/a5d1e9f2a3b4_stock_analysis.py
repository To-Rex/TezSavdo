"""Qoldiq analizi: admin panelga yuklangan qoldiq shabloni (xlsx) bazadagi
tovar, narx va qoldiqlar bilan solishtirilgan natija — sarlavha va qatorlar.
Har yuklash yangi yozuv, hech narsa o'chirilmaydi.

Revision ID: a5d1e9f2a3b4
Revises: z4c0d8e1f2a3
"""
from alembic import op
import sqlalchemy as sa

revision = "a5d1e9f2a3b4"
down_revision = "z4c0d8e1f2a3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "stock_analyses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("company_id", sa.Integer(), nullable=True),
        sa.Column("warehouse_id", sa.Integer(), nullable=True),
        sa.Column("warehouse_name", sa.String(150), nullable=True),
        sa.Column("file_name", sa.String(255), nullable=False, server_default=""),
        sa.Column("uploaded_by", sa.Integer(), nullable=True),
        sa.Column("uploaded_by_name", sa.String(150), nullable=True),
        sa.Column("rows_total", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("summary", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("note", sa.String(300), nullable=True),
    )
    op.create_index("ix_stock_analyses_company_id", "stock_analyses", ["company_id"])
    op.create_table(
        "stock_analysis_rows",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("analysis_id", sa.Integer(), sa.ForeignKey("stock_analyses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("row_no", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("match_by", sa.String(20), nullable=True),
        sa.Column("product_id", sa.Integer(), nullable=True),
        sa.Column("code", sa.String(100), nullable=True),
        sa.Column("name", sa.String(300), nullable=False, server_default=""),
        sa.Column("file_qty", sa.Numeric(14, 3), nullable=True),
        sa.Column("db_qty", sa.Numeric(14, 3), nullable=True),
        sa.Column("diff", sa.Numeric(14, 3), nullable=True),
        sa.Column("file_price", sa.Numeric(16, 2), nullable=True),
        sa.Column("db_price", sa.Numeric(16, 2), nullable=True),
        sa.Column("file_cost", sa.Numeric(16, 2), nullable=True),
        sa.Column("db_cost", sa.Numeric(16, 2), nullable=True),
        sa.Column("diff_value", sa.Numeric(16, 2), nullable=True),
        sa.Column("issues", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("data", sa.Text(), nullable=False, server_default="{}"),
    )
    op.create_index("ix_stock_analysis_rows_analysis_id", "stock_analysis_rows", ["analysis_id"])
    op.create_index("ix_stock_analysis_rows_kind", "stock_analysis_rows", ["kind"])
    op.create_index("ix_stock_analysis_rows_product_id", "stock_analysis_rows", ["product_id"])


def downgrade() -> None:
    op.drop_index("ix_stock_analysis_rows_product_id", table_name="stock_analysis_rows")
    op.drop_index("ix_stock_analysis_rows_kind", table_name="stock_analysis_rows")
    op.drop_index("ix_stock_analysis_rows_analysis_id", table_name="stock_analysis_rows")
    op.drop_table("stock_analysis_rows")
    op.drop_index("ix_stock_analyses_company_id", table_name="stock_analyses")
    op.drop_table("stock_analyses")
