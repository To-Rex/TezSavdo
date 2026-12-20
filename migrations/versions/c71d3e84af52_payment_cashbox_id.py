"""payments jadvaliga cashbox_id (aralash to'lovda har qator o'z kassasiga)

Revision ID: c71d3e84af52
Revises: f3a9b1c5e720
Create Date: 2026-08-31

Qo'shimcha nullable ustun; mavjud to'lovlar sotuv kassasi bilan
to'ldiriladi — ma'lumot o'chirilmaydi.
"""
import sqlalchemy as sa
from alembic import op

revision = "c71d3e84af52"
down_revision = "f3a9b1c5e720"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("payments", sa.Column("cashbox_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_payments_cashbox_id", "payments", "cashboxes", ["cashbox_id"], ["id"]
    )
    op.create_index("ix_payments_cashbox_id", "payments", ["cashbox_id"])
    # Mavjud to'lovlar — sotuv kassasidan
    op.execute(
        "UPDATE payments SET cashbox_id = s.cashbox_id "
        "FROM sales s WHERE payments.sale_id = s.id "
        "AND payments.cashbox_id IS NULL AND s.cashbox_id IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_index("ix_payments_cashbox_id", table_name="payments")
    op.drop_constraint("fk_payments_cashbox_id", "payments", type_="foreignkey")
    op.drop_column("payments", "cashbox_id")
