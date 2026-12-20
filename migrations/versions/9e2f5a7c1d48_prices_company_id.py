"""prices jadvaliga company_id: narxlar kompaniya/filial kesimida

Revision ID: 9e2f5a7c1d48
Revises: 7c4d1e9ab2f3
Create Date: 2026-08-29

- company_id ustuni qo'shiladi (nullable — ma'lumot o'chmaydi)
- filial narxlariga filial kompaniyasi backfill qilinadi
- eski "bitta umumiy narx" unique indeksi ikkiga bo'linadi:
  kompaniya darajasi (product_id, company_id) va chin umumiy (product_id)
"""
import sqlalchemy as sa
from alembic import op

revision = "9e2f5a7c1d48"
down_revision = "7c4d1e9ab2f3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("prices", sa.Column("company_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_prices_company_id", "prices", "companies", ["company_id"], ["id"]
    )
    op.create_index("ix_prices_company_id", "prices", ["company_id"])

    # Filial narxi — filial kompaniyasiga tegishli
    op.execute(
        "UPDATE prices SET company_id = b.company_id "
        "FROM branches b WHERE prices.branch_id = b.id AND prices.company_id IS NULL"
    )

    # Eski global unique endi kompaniya darajasiga xalaqit beradi — almashtiramiz
    op.execute("DROP INDEX IF EXISTS uq_price_product_global")
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_price_product_company "
        "ON prices (product_id, company_id) "
        "WHERE branch_id IS NULL AND company_id IS NOT NULL"
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_price_product_global "
        "ON prices (product_id) "
        "WHERE branch_id IS NULL AND company_id IS NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_price_product_company")
    op.execute("DROP INDEX IF EXISTS uq_price_product_global")
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_price_product_global "
        "ON prices (product_id) WHERE branch_id IS NULL"
    )
    op.drop_index("ix_prices_company_id", table_name="prices")
    op.drop_constraint("fk_prices_company_id", "prices", type_="foreignkey")
    op.drop_column("prices", "company_id")
