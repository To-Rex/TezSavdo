"""Fitnes: qarz to'lovi qaysi kassa smenasida — `customer_transactions.cash_shift_id`.

Egasining talabi (2026-12-03): fitnes a'zo kartasidan qarzni to'lash. To'lov mavjud qarz undirish yo'li bilan
yoziladi (`customer.debt`, `record_customer_transaction` — balans, 1C navbati) va ochiq fitnes smenasiga
bog'lanadi: smenaning kutilgan naqdi shundan. Ustun standart NULL — magazin va oshxonada hech narsa o'zgarmaydi.

Idempotent: runtime kafolati (`config/tenancy.py` RUNTIME_COLUMNS) oldin qo'shgan bo'lishi mumkin.

Revision ID: fi6d7e8f9a0b
Revises: fh5c6d7e8f9a
"""
from alembic import op
import sqlalchemy as sa

revision = "fi6d7e8f9a0b"
down_revision = "fh5c6d7e8f9a"
branch_labels = None
depends_on = None


def _columns(bind) -> set[str]:
    return {c["name"] for c in sa.inspect(bind).get_columns("customer_transactions")}


def upgrade() -> None:
    bind = op.get_bind()
    if "cash_shift_id" not in _columns(bind):
        op.add_column("customer_transactions", sa.Column("cash_shift_id", sa.Integer(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    if "cash_shift_id" in _columns(bind):
        op.drop_column("customer_transactions", "cash_shift_id")
