"""Sotuvga qaytim ma'lumoti: cash_received, change_amount.

Faqat chek uchun: kassa jamidan ko'p naqd olib qaytim berganda nechani
olgani va qaytargani. payments[] sof summani saqlaydi — bu ustunlar
hisob-kitobga, qarzga va 1C'ga ta'sir qilmaydi. Mavjud sotuvlarda 0.

Revision ID: h6c2d0e1f3a4
Revises: g5b1c9d0e2f3
"""
from alembic import op
import sqlalchemy as sa

revision = "h6c2d0e1f3a4"
down_revision = "g5b1c9d0e2f3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sales",
        sa.Column("cash_received", sa.Numeric(16, 2), nullable=False, server_default="0"),
    )
    op.add_column(
        "sales",
        sa.Column("change_amount", sa.Numeric(16, 2), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("sales", "change_amount")
    op.drop_column("sales", "cash_received")
