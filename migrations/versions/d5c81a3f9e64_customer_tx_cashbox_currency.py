"""customer_transactions: kassa, to'lov turi va valyuta

Revision ID: d5c81a3f9e64
Revises: b8f27c530ae1
Create Date: 2026-09-01

Qarz to'lovi qaysi kassaga tushgani va qaysi valyutada ekani yoziladi.
Qo'shimcha ustunlar — mavjud yozuvlar UZS bo'lib qoladi.
"""
import sqlalchemy as sa
from alembic import op

revision = "d5c81a3f9e64"
down_revision = "b8f27c530ae1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "customer_transactions",
        sa.Column("currency", sa.String(length=10), nullable=False, server_default="UZS"),
    )
    op.add_column(
        "customer_transactions", sa.Column("cashbox_id", sa.Integer(), nullable=True)
    )
    op.add_column(
        "customer_transactions", sa.Column("payment_type", sa.String(length=20), nullable=True)
    )
    op.create_foreign_key(
        "fk_customer_transactions_cashbox_id",
        "customer_transactions",
        "cashboxes",
        ["cashbox_id"],
        ["id"],
    )
    op.create_index(
        "ix_customer_transactions_currency", "customer_transactions", ["currency"]
    )
    op.create_index(
        "ix_customer_transactions_cashbox_id", "customer_transactions", ["cashbox_id"]
    )
    op.create_index(
        "ix_customer_transactions_payment_type", "customer_transactions", ["payment_type"]
    )


def downgrade() -> None:
    op.drop_index("ix_customer_transactions_payment_type", table_name="customer_transactions")
    op.drop_index("ix_customer_transactions_cashbox_id", table_name="customer_transactions")
    op.drop_index("ix_customer_transactions_currency", table_name="customer_transactions")
    op.drop_constraint(
        "fk_customer_transactions_cashbox_id", "customer_transactions", type_="foreignkey"
    )
    op.drop_column("customer_transactions", "payment_type")
    op.drop_column("customer_transactions", "cashbox_id")
    op.drop_column("customer_transactions", "currency")
