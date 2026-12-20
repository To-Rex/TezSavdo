"""Kassalar tartibi: cashboxes.sort_order.

Admin panel yoki menejer kassalarni istalgan o'ringa qo'yadi; kassa
dasturi to'lov maydonlarini shu tartibda ko'rsatadi. Mavjud kassalarda 0 —
avvalgidek id bo'yicha.

Revision ID: i7d3e1f2a4b5
Revises: h6c2d0e1f3a4
"""
from alembic import op
import sqlalchemy as sa

revision = "i7d3e1f2a4b5"
down_revision = "h6c2d0e1f3a4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "cashboxes",
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("cashboxes", "sort_order")
