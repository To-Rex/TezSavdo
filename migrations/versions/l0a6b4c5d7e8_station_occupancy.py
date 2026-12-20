"""Sotuv nuqtasi: smena (ochiq/yopiq, kim, qachon) va bandlik (qaysi kassir, qaysi qurilma).

Revision ID: l0a6b4c5d7e8
Revises: k9f5a3b4c6d7
"""
from alembic import op
import sqlalchemy as sa

revision = "l0a6b4c5d7e8"
down_revision = "k9f5a3b4c6d7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pos_stations", sa.Column("is_open", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("pos_stations", sa.Column("opened_at", sa.DateTime(), nullable=True))
    op.add_column("pos_stations", sa.Column("opened_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True))
    op.add_column("pos_stations", sa.Column("closed_at", sa.DateTime(), nullable=True))
    op.add_column("pos_stations", sa.Column("closed_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True))
    op.add_column("pos_stations", sa.Column("occupied_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True))
    op.add_column("pos_stations", sa.Column("occupied_device", sa.String(100), nullable=True))
    op.add_column("pos_stations", sa.Column("occupied_at", sa.DateTime(), nullable=True))
    op.add_column("pos_stations", sa.Column("occupied_seen_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    for col in ("occupied_seen_at", "occupied_at", "occupied_device", "occupied_by",
                "closed_by", "closed_at", "opened_by", "opened_at", "is_open"):
        op.drop_column("pos_stations", col)
