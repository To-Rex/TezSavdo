"""Nasiya savdo: kredit tariflari, nasiya shartnomalari, to'lov grafigi, to'lovlar.

Yangi jadvallar: `credit_tariffs`, `installment_contracts`, `installment_schedules`,
`installment_payments`. `sync_queue.entity_type` kengaytiriladi (INSTALLMENT,
INSTALLMENT_PAYMENT) — ustun VARCHAR(64) qilinadi (avval Enum uzunligi 14 edi).

Revision ID: hf9c0d1e2f3a
Revises: ge8b9c0d1e2f
"""
from alembic import op
import sqlalchemy as sa

revision = "hf9c0d1e2f3a"
down_revision = "ge8b9c0d1e2f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "credit_tariffs",
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("external_id", sa.String(length=100), nullable=True),
        sa.Column("percent", sa.Numeric(9, 4), server_default="0", nullable=False),
        sa.Column("months", sa.Integer(), server_default="1", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_credit_tariffs_external_id"), "credit_tariffs", ["external_id"], unique=True)

    op.create_table(
        "installment_contracts",
        sa.Column("external_id", sa.String(length=100), nullable=True),
        sa.Column("sale_id", sa.Integer(), nullable=True),
        sa.Column("customer_id", sa.Integer(), nullable=False),
        sa.Column("branch_id", sa.Integer(), nullable=True),
        sa.Column("tariff_id", sa.Integer(), nullable=True),
        sa.Column("tariff_name", sa.String(length=120), nullable=True),
        sa.Column("percent", sa.Numeric(9, 4), server_default="0", nullable=False),
        sa.Column("months", sa.Integer(), server_default="1", nullable=False),
        sa.Column("total_amount", sa.Numeric(16, 2), server_default="0", nullable=False),
        sa.Column("paid_amount", sa.Numeric(16, 2), server_default="0", nullable=False),
        sa.Column("financed_amount", sa.Numeric(16, 2), server_default="0", nullable=False),
        sa.Column("monthly_amount", sa.Numeric(16, 2), server_default="0", nullable=False),
        sa.Column("first_payment_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="ACTIVE", nullable=False),
        sa.Column("source", sa.String(length=10), server_default="LOCAL", nullable=False),
        sa.Column("comment", sa.String(length=500), nullable=True),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("closed_at", sa.DateTime(), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(), nullable=True),
        sa.Column("cancel_reason", sa.String(length=500), nullable=True),
        sa.Column("synced_to_1c", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("onec_document_id", sa.String(length=100), nullable=True),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["sale_id"], ["sales.id"]),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"]),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"]),
        sa.ForeignKeyConstraint(["tariff_id"], ["credit_tariffs.id"]),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_installment_contracts_external_id"), "installment_contracts", ["external_id"], unique=True)
    op.create_index(op.f("ix_installment_contracts_sale_id"), "installment_contracts", ["sale_id"], unique=True)
    op.create_index(op.f("ix_installment_contracts_customer_id"), "installment_contracts", ["customer_id"], unique=False)
    op.create_index(op.f("ix_installment_contracts_branch_id"), "installment_contracts", ["branch_id"], unique=False)
    op.create_index(op.f("ix_installment_contracts_tariff_id"), "installment_contracts", ["tariff_id"], unique=False)
    op.create_index(op.f("ix_installment_contracts_status"), "installment_contracts", ["status"], unique=False)

    op.create_table(
        "installment_schedules",
        sa.Column("contract_id", sa.Integer(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("amount", sa.Numeric(16, 2), nullable=False),
        sa.Column("paid_amount", sa.Numeric(16, 2), server_default="0", nullable=False),
        sa.Column("status", sa.String(length=20), server_default="PENDING", nullable=False),
        sa.Column("paid_at", sa.DateTime(), nullable=True),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["contract_id"], ["installment_contracts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("contract_id", "seq", name="uq_installment_schedule_seq"),
    )
    op.create_index(op.f("ix_installment_schedules_contract_id"), "installment_schedules", ["contract_id"], unique=False)
    op.create_index(op.f("ix_installment_schedules_due_date"), "installment_schedules", ["due_date"], unique=False)

    op.create_table(
        "installment_payments",
        sa.Column("contract_id", sa.Integer(), nullable=False),
        sa.Column("customer_transaction_id", sa.Integer(), nullable=True),
        sa.Column("amount", sa.Numeric(16, 2), nullable=False),
        sa.Column("payment_type", sa.String(length=20), nullable=True),
        sa.Column("cashbox_id", sa.Integer(), nullable=True),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("synced_to_1c", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("onec_document_id", sa.String(length=100), nullable=True),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["contract_id"], ["installment_contracts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["customer_transaction_id"], ["customer_transactions.id"]),
        sa.ForeignKeyConstraint(["cashbox_id"], ["cashboxes.id"]),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_installment_payments_contract_id"), "installment_payments", ["contract_id"], unique=False)
    op.create_index(op.f("ix_installment_payments_customer_transaction_id"), "installment_payments",
                    ["customer_transaction_id"], unique=False)

    op.execute("ALTER TABLE sync_queue ALTER COLUMN entity_type TYPE VARCHAR(64)")


def downgrade() -> None:
    op.execute("ALTER TABLE sync_queue ALTER COLUMN entity_type TYPE VARCHAR(14) USING LEFT(entity_type, 14)")
    op.drop_index(op.f("ix_installment_payments_customer_transaction_id"), table_name="installment_payments")
    op.drop_index(op.f("ix_installment_payments_contract_id"), table_name="installment_payments")
    op.drop_table("installment_payments")
    op.drop_index(op.f("ix_installment_schedules_due_date"), table_name="installment_schedules")
    op.drop_index(op.f("ix_installment_schedules_contract_id"), table_name="installment_schedules")
    op.drop_table("installment_schedules")
    op.drop_index(op.f("ix_installment_contracts_status"), table_name="installment_contracts")
    op.drop_index(op.f("ix_installment_contracts_tariff_id"), table_name="installment_contracts")
    op.drop_index(op.f("ix_installment_contracts_branch_id"), table_name="installment_contracts")
    op.drop_index(op.f("ix_installment_contracts_customer_id"), table_name="installment_contracts")
    op.drop_index(op.f("ix_installment_contracts_sale_id"), table_name="installment_contracts")
    op.drop_index(op.f("ix_installment_contracts_external_id"), table_name="installment_contracts")
    op.drop_table("installment_contracts")
    op.drop_index(op.f("ix_credit_tariffs_external_id"), table_name="credit_tariffs")
    op.drop_table("credit_tariffs")
