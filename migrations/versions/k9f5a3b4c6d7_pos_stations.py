"""Sotuv nuqtalari (kassa stansiyalari): pos_stations + sales.station_id.

Kassa dasturi tanlaydigan «Kassa 1, Kassa 2 …» — hisobot uchun; 1C'ga chiqmaydi.
Mavjud filiallarning har biriga «Kassa 1» ochiladi.

Revision ID: k9f5a3b4c6d7
Revises: j8e4f2a3b5c6
"""
from alembic import op
import sqlalchemy as sa

revision = "k9f5a3b4c6d7"
down_revision = "j8e4f2a3b5c6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pos_stations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id"), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_pos_stations_name", "pos_stations", ["name"])
    op.create_index("ix_pos_stations_branch_id", "pos_stations", ["branch_id"])
    op.add_column("sales", sa.Column("station_id", sa.Integer(), sa.ForeignKey("pos_stations.id"), nullable=True))
    op.create_index("ix_sales_station_id", "sales", ["station_id"])
    # Har mavjud filialga bitta nuqta
    op.execute(
        "INSERT INTO pos_stations (name, branch_id, is_active, sort_order, created_at) "
        "SELECT 'Kassa 1', id, true, 0, now() FROM branches WHERE deleted_at IS NULL"
    )


def downgrade() -> None:
    op.drop_index("ix_sales_station_id", table_name="sales")
    op.drop_column("sales", "station_id")
    op.drop_index("ix_pos_stations_branch_id", table_name="pos_stations")
    op.drop_index("ix_pos_stations_name", table_name="pos_stations")
    op.drop_table("pos_stations")
