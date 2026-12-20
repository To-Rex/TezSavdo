"""Kashbek: qoidalar, mijoz bonus harakatlari va `customers.bonus_balance`.

Hammasi idempotent — runtime kafolati jadval/ustunlarni oldin yaratib
qo'ygan bo'lishi mumkin.

Revision ID: dd8a4b5c6d7e
Revises: cc7f3b4c5d6e
"""
from alembic import op

revision = "dd8a4b5c6d7e"
down_revision = "cc7f3b4c5d6e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS cashback_rules (
            id SERIAL PRIMARY KEY,
            name VARCHAR(255) NOT NULL,
            company_id INTEGER NULL REFERENCES companies(id),
            branch_id INTEGER NULL REFERENCES branches(id),
            scope VARCHAR(20) NOT NULL DEFAULT 'ALL',
            category_id INTEGER NULL REFERENCES product_categories(id),
            product_id INTEGER NULL REFERENCES products(id),
            min_qty NUMERIC(14,3) NULL,
            min_amount NUMERIC(16,2) NULL,
            percent NUMERIC(5,2) NULL,
            fixed_amount NUMERIC(16,2) NULL,
            starts_at TIMESTAMP NULL,
            ends_at TIMESTAMP NULL,
            is_active BOOLEAN NOT NULL DEFAULT true,
            created_at TIMESTAMP NOT NULL DEFAULT now(),
            updated_at TIMESTAMP NULL,
            deleted_at TIMESTAMP NULL
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_cashback_rules_company_id ON cashback_rules (company_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_cashback_rules_branch_id ON cashback_rules (branch_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_cashback_rules_product_id ON cashback_rules (product_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_cashback_rules_category_id ON cashback_rules (category_id)")
    op.execute("""
        CREATE TABLE IF NOT EXISTS customer_bonus_transactions (
            id SERIAL PRIMARY KEY,
            customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
            sale_id INTEGER NULL REFERENCES sales(id) ON DELETE SET NULL,
            external_id VARCHAR(100) NULL,
            kind VARCHAR(20) NOT NULL DEFAULT 'ACCRUAL',
            amount NUMERIC(16,2) NOT NULL,
            note VARCHAR(255) NULL,
            created_at TIMESTAMP NOT NULL DEFAULT now(),
            updated_at TIMESTAMP NULL,
            deleted_at TIMESTAMP NULL
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_customer_bonus_transactions_customer_id "
               "ON customer_bonus_transactions (customer_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_customer_bonus_transactions_sale_id "
               "ON customer_bonus_transactions (sale_id)")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_bonus_tx_external "
               "ON customer_bonus_transactions (external_id) WHERE external_id IS NOT NULL")
    op.execute("CREATE INDEX IF NOT EXISTS ix_bonus_tx_customer_created "
               "ON customer_bonus_transactions (customer_id, created_at)")
    op.execute("ALTER TABLE customers ADD COLUMN IF NOT EXISTS bonus_balance NUMERIC(16,2) "
               "NOT NULL DEFAULT 0")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS customer_bonus_transactions")
    op.execute("DROP TABLE IF EXISTS cashback_rules")
    op.execute("ALTER TABLE customers DROP COLUMN IF EXISTS bonus_balance")
