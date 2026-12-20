"""product_categories.code — kategoriya kodi (1C kodidan alohida)

Revision ID: d2e8f4a6b7c9
Revises: c1d7e9f3a5b2
Create Date: 2026-09-10
"""
import sqlalchemy as sa
from alembic import op

revision = "d2e8f4a6b7c9"
down_revision = "c1d7e9f3a5b2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("product_categories", sa.Column("code", sa.String(50), nullable=True))
    op.create_index("ix_product_categories_code", "product_categories", ["code"])


def downgrade() -> None:
    op.drop_index("ix_product_categories_code", table_name="product_categories")
    op.drop_column("product_categories", "code")
