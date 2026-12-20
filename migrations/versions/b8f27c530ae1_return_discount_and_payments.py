"""Qaytarishga chegirma va to'lovlar (kassasi bilan) — sotuv bilan simmetriya

Revision ID: b8f27c530ae1
Revises: a2e6b91d4c30
Create Date: 2026-09-01

Qo'shimcha ustunlar (server_default '0') va yangi return_payments jadvali;
mavjud qaytarishlar chegirmasiz (0) bo'lib qoladi, ma'lumot o'chirilmaydi.
"""
import sqlalchemy as sa
from alembic import op

revision = "b8f27c530ae1"
down_revision = "a2e6b91d4c30"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sale_returns",
        sa.Column(
            "discount_amount",
            sa.Numeric(16, 2),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "sale_return_items",
        sa.Column("discount", sa.Numeric(16, 2), nullable=False, server_default="0"),
    )
    op.create_table(
        "return_payments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("return_id", sa.Integer(), nullable=False),
        sa.Column("payment_type", sa.String(length=50), nullable=False),
        sa.Column("amount", sa.Numeric(16, 2), nullable=False),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="COMPLETED"),
        sa.Column("cashbox_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["return_id"], ["sale_returns.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["cashbox_id"], ["cashboxes.id"]),
    )
    op.create_index("ix_return_payments_return_id", "return_payments", ["return_id"])
    op.create_index("ix_return_payments_cashbox_id", "return_payments", ["cashbox_id"])
    op.create_index("ix_return_payments_payment_type", "return_payments", ["payment_type"])


def downgrade() -> None:
    op.drop_table("return_payments")
    op.drop_column("sale_return_items", "discount")
    op.drop_column("sale_returns", "discount_amount")
