"""stock_movements.document_date — hujjat sanasi (backdating)

1C'dan kelgan ko'chirish hujjati o'tgan sanaga tegishli bo'lishi mumkin.
Qoldiq (`stocks.quantity`) baribir joriy holatga qo'llanadi — tovar jismonan
ko'chgan; `document_date` esa hisobotlar qaysi sana kesimida ko'rsatilishini
belgilaydi. `created_at` (qachon kiritilgani) o'zgarmaydi — ikkalasining
farqi kechiktirilgan kiritishni (backdating) ko'rinadigan qiladi.

Ustun ixtiyoriy: mavjud qatorlarda NULL — ular `created_at` bilan bir xil
hisoblanadi, ya'ni eski xatti-harakat 100% saqlanadi.

Revision ID: q2b3c4d5e6f7
Revises: n6e4f2a8c1b3
"""
from alembic import op
import sqlalchemy as sa

revision = "q2b3c4d5e6f7"
down_revision = "n6e4f2a8c1b3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    # Markaziy (control) bazada `stock_movements` yo'q — faqat tenant bazalarida
    exists = conn.execute(sa.text(
        "SELECT 1 FROM information_schema.tables "
        "WHERE table_schema='public' AND table_name='stock_movements'")).first()
    if not exists:
        return
    has_column = conn.execute(sa.text(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_schema='public' AND table_name='stock_movements' "
        "AND column_name='document_date'")).first()
    if not has_column:
        op.add_column("stock_movements", sa.Column("document_date", sa.DateTime(), nullable=True))
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_stock_movements_document_date "
        "ON stock_movements (document_date)")


def downgrade() -> None:
    conn = op.get_bind()
    exists = conn.execute(sa.text(
        "SELECT 1 FROM information_schema.tables "
        "WHERE table_schema='public' AND table_name='stock_movements'")).first()
    if not exists:
        return
    op.execute("DROP INDEX IF EXISTS ix_stock_movements_document_date")
    op.drop_column("stock_movements", "document_date")
