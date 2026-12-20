"""X / Z smena hisobotlari (shift_reports).

Sotuv nuqtasi bo'yicha X (oraliq) va Z (yakuniy, smenani yopadigan) hisobotlar:
raqamlar sotuvlardan hisoblanib muhrlanadi, JSON kesimlar (to'lov turlari,
kassirlar, eng ko'p sotilganlar) bilan. Yozuvlar o'chirilmaydi.

Revision ID: o3d9e7f0a1b2
Revises: n2c8d6e7f9a0
"""
from alembic import op
import sqlalchemy as sa

revision = "o3d9e7f0a1b2"
down_revision = "n2c8d6e7f9a0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "shift_reports",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("station_id", sa.Integer(), sa.ForeignKey("pos_stations.id"), nullable=False),
        sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id"), nullable=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id"), nullable=True),
        sa.Column("kind", sa.String(1), nullable=False),
        sa.Column("number", sa.Integer(), nullable=True),
        sa.Column("period_from", sa.DateTime(), nullable=False),
        sa.Column("period_to", sa.DateTime(), nullable=False),
        sa.Column("generated_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("generated_by_name", sa.String(150), nullable=True),
        sa.Column("supervisor_name", sa.String(150), nullable=True),
        sa.Column("sales", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("items", sa.Numeric(14, 3), nullable=False, server_default="0"),
        sa.Column("gross", sa.Numeric(16, 2), nullable=False, server_default="0"),
        sa.Column("discount", sa.Numeric(16, 2), nullable=False, server_default="0"),
        sa.Column("received", sa.Numeric(16, 2), nullable=False, server_default="0"),
        sa.Column("debt", sa.Numeric(16, 2), nullable=False, server_default="0"),
        sa.Column("cash_received", sa.Numeric(16, 2), nullable=False, server_default="0"),
        sa.Column("change_amount", sa.Numeric(16, 2), nullable=False, server_default="0"),
        sa.Column("returns", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("returned", sa.Numeric(16, 2), nullable=False, server_default="0"),
        sa.Column("cancelled", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("by_payment", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("by_cashier", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("top_products", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("shift_closed", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_shift_reports_station_id", "shift_reports", ["station_id"])
    op.create_index("ix_shift_reports_branch_id", "shift_reports", ["branch_id"])
    op.create_index("ix_shift_reports_company_id", "shift_reports", ["company_id"])
    op.create_index("ix_shift_reports_kind", "shift_reports", ["kind"])
    op.create_index("ix_shift_reports_station_kind_number", "shift_reports", ["station_id", "kind", "number"])


def downgrade() -> None:
    op.drop_table("shift_reports")
