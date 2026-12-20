"""Ta'minotchi hujjatlari: `supplier_documents` (gibrid rejim — `docs/1C_RETAIL_API.md` 2.6.5).

1C kirimi (`STOCK` hujjati) endi sarlavha ham olib keladi — ta'minotchi, hujjat summasi, izoh, hujjat sanasi; ta'minotchi
qarzini 1C ham, dastur ham yuritadi. Bir hujjat = bir qator (`kind` + `document_id` unikal), `amount` — balansga
hozirgacha yozilgan ta'sir: hujjat qayta kelsa faqat farq yoziladi (qarz ikki marta hisoblanmaydi). Yangi jadval bo'sh
tug'iladi — mavjud ma'lumotga tegilmaydi. Idempotent: jadval bor bo'lsa (runtime kafolati) qayta yaratilmaydi.

Revision ID: po8f9a0b1c2d
Revises: on7e8f9a0b1c
"""
from alembic import op
import sqlalchemy as sa

revision = "po8f9a0b1c2d"
down_revision = "on7e8f9a0b1c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if sa.inspect(op.get_bind()).has_table("supplier_documents"):
        return
    op.create_table(
        "supplier_documents",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("document_id", sa.String(100), nullable=False),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("customers.id", ondelete="CASCADE"), nullable=True),
        sa.Column("currency", sa.String(10), nullable=False, server_default="UZS"),
        sa.Column("amount", sa.Numeric(16, 2), nullable=False, server_default="0"),
        sa.Column("total_amount", sa.Numeric(16, 2), nullable=True),
        sa.Column("comment", sa.String(500), nullable=True),
        sa.Column("document_date", sa.DateTime(), nullable=True),
        sa.Column("source", sa.String(10), nullable=False, server_default="1C"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("kind", "document_id", name="uq_supplier_document"),
    )
    op.create_index("ix_supplier_documents_document_id", "supplier_documents", ["document_id"])
    op.create_index("ix_supplier_documents_customer_id", "supplier_documents", ["customer_id"])


def downgrade() -> None:
    op.execute('DROP TABLE IF EXISTS "supplier_documents"')
