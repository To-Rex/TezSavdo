"""Qoldiq analizi API orqali: 1C fayl o'rniga qatorlarni JSON bilan yuboradi (`POST /stock-analysis/`).
`source` — qayerdan (None — admin panel Excel, "1C_API"), `external_id` — 1C hujjat / so'rov raqami:
kompaniyada bitta analizga tegishli, qayta yuborish yangisini yaratmaydi. Mavjud analizlar o'zgarmaydi.

Revision ID: e9f5a3b7c8d1
Revises: d8e4f2a6b7c9
"""
from alembic import op
import sqlalchemy as sa

revision = "e9f5a3b7c8d1"
down_revision = "d8e4f2a6b7c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("stock_analyses", sa.Column("source", sa.String(20), nullable=True))
    op.add_column("stock_analyses", sa.Column("external_id", sa.String(100), nullable=True))
    op.create_index(
        "ux_stock_analyses_external", "stock_analyses", ["company_id", "external_id"], unique=True,
        postgresql_where=sa.text("external_id IS NOT NULL AND deleted_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ux_stock_analyses_external", table_name="stock_analyses")
    op.drop_column("stock_analyses", "external_id")
    op.drop_column("stock_analyses", "source")
