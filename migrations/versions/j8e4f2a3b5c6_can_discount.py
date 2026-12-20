"""Chegirma huquqi: users.can_discount.

Kassir/sotuvchi kassada chegirma (satr, dona narxi, jami summa) faqat shu
belgi bilan qila oladi. Sukut bo'yicha yo'q — admin panel yoki menejer beradi.

Revision ID: j8e4f2a3b5c6
Revises: i7d3e1f2a4b5
"""
from alembic import op
import sqlalchemy as sa

revision = "j8e4f2a3b5c6"
down_revision = "i7d3e1f2a4b5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("can_discount", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("users", "can_discount")
