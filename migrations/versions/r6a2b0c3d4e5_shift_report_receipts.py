"""X / Z hisobotga cheklar ro'yxati (shift_reports.receipts).

Oynadagi har bir chek: raqami, vaqti, kassir, mijoz, summasi, to'lovlari va
tovarlari — JSON. Hisobotga muhrlanadi, keyin sotuv tahrirlansa ham
o'zgarmaydi. Ma'lumot o'chirilmaydi.

Revision ID: r6a2b0c3d4e5
Revises: q5f1a9b2c3d4
"""
from alembic import op
import sqlalchemy as sa

revision = "r6a2b0c3d4e5"
down_revision = "q5f1a9b2c3d4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("shift_reports", sa.Column("receipts", sa.JSON(), nullable=False, server_default="[]"))


def downgrade() -> None:
    op.drop_column("shift_reports", "receipts")
