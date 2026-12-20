"""X / Z hisobotda sotilgan tovarlarning to'liq ro'yxati (shift_reports.lines).

Har tovar × narx bo'yicha: nomi, narxi, miqdori, summasi — hisobot pastida
«nima, qancha, necha puldan» to'liq ko'rinadi va chekka chiqadi.

Revision ID: p4e0f8a1b2c3
Revises: o3d9e7f0a1b2
"""
from alembic import op
import sqlalchemy as sa

revision = "p4e0f8a1b2c3"
down_revision = "o3d9e7f0a1b2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("shift_reports", sa.Column("lines", sa.JSON(), nullable=False, server_default="[]"))


def downgrade() -> None:
    op.drop_column("shift_reports", "lines")
