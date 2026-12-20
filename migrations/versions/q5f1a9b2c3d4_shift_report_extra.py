"""X / Z hisobotga qo'shimcha ko'rsatkichlar (shift_reports.extra).

O'rtacha chek, birinchi/oxirgi sotuv vaqti, mijozlar soni, chegirmali va qarzli
cheklar, soatlar bo'yicha oqim — JSON. Ma'lumot o'zgarmaydi.

Revision ID: q5f1a9b2c3d4
Revises: p4e0f8a1b2c3
"""
from alembic import op
import sqlalchemy as sa

revision = "q5f1a9b2c3d4"
down_revision = "p4e0f8a1b2c3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("shift_reports", sa.Column("extra", sa.JSON(), nullable=False, server_default="{}"))


def downgrade() -> None:
    op.drop_column("shift_reports", "extra")
