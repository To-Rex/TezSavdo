"""Tovar yaroqlilik sanalari — filial/kompaniya darajasida (narx kabi).

products.production_date/end_date olib tashlanadi: mavjud qiymatlar
product_expiry'ga kompaniya qatori sifatida ko'chiriladi (ma'lumot yo'qolmaydi).

Hammasi idempotent: runtime kafolati jadvalni (va eski ustunlardan nusxani)
oldin tayyorlab qo'ygan bo'lishi mumkin.

Revision ID: cc7f3b4c5d6e
Revises: bb6e2a3b4c5d
"""
from alembic import op

revision = "cc7f3b4c5d6e"
down_revision = "bb6e2a3b4c5d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS product_expiry (
            id SERIAL PRIMARY KEY,
            product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
            branch_id INTEGER NULL REFERENCES branches(id),
            company_id INTEGER NULL REFERENCES companies(id),
            production_date DATE NULL,
            end_date DATE NULL,
            created_at TIMESTAMP NOT NULL DEFAULT now(),
            updated_at TIMESTAMP NULL,
            deleted_at TIMESTAMP NULL
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_product_expiry_product_id ON product_expiry (product_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_product_expiry_branch_id ON product_expiry (branch_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_product_expiry_company_id ON product_expiry (company_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_product_expiry_end_date ON product_expiry (end_date)")
    op.execute("""CREATE UNIQUE INDEX IF NOT EXISTS uq_product_expiry_branch_part
                  ON product_expiry (product_id, branch_id) WHERE branch_id IS NOT NULL""")
    op.execute("""CREATE UNIQUE INDEX IF NOT EXISTS uq_product_expiry_product_company
                  ON product_expiry (product_id, company_id)
                  WHERE branch_id IS NULL AND company_id IS NOT NULL""")
    op.execute("""CREATE UNIQUE INDEX IF NOT EXISTS uq_product_expiry_product_global
                  ON product_expiry (product_id) WHERE branch_id IS NULL AND company_id IS NULL""")
    # Eski tovar darajasidagi sanalar — kompaniya qatori sifatida ko'chiriladi
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'public'
                       AND table_name = 'products' AND column_name = 'production_date')
               AND EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'public'
                       AND table_name = 'products' AND column_name = 'end_date') THEN
                INSERT INTO product_expiry (product_id, branch_id, company_id, production_date, end_date)
                SELECT p.id, NULL, p.company_id, p.production_date, p.end_date
                FROM products p
                WHERE (p.production_date IS NOT NULL OR p.end_date IS NOT NULL)
                  AND NOT EXISTS (SELECT 1 FROM product_expiry pe
                                  WHERE pe.product_id = p.id AND pe.branch_id IS NULL);
            END IF;
        END $$;
    """)
    op.execute("ALTER TABLE products DROP COLUMN IF EXISTS production_date")
    op.execute("ALTER TABLE products DROP COLUMN IF EXISTS end_date")


def downgrade() -> None:
    op.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS production_date DATE")
    op.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS end_date DATE")
    op.execute("""
        UPDATE products p SET production_date = pe.production_date, end_date = pe.end_date
        FROM product_expiry pe
        WHERE pe.product_id = p.id AND pe.branch_id IS NULL
          AND (pe.company_id = p.company_id OR pe.company_id IS NULL)
    """)
    op.execute("DROP TABLE IF EXISTS product_expiry")
