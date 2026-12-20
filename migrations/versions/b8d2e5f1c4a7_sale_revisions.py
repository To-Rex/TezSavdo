"""sale_revisions — sotuvni tahrirlash tarixi va sales.revision

Revision ID: b8d2e5f1c4a7
Revises: a7c1d4e8b2f5
Create Date: 2026-09-08
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "b8d2e5f1c4a7"
down_revision = "a7c1d4e8b2f5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sales", sa.Column("revision", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("sales", sa.Column("edited_at", sa.DateTime(), nullable=True))
    op.add_column("sales", sa.Column("edited_by", sa.String(100), nullable=True))
    op.create_table(
        "sale_revisions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("sale_id", sa.Integer(), sa.ForeignKey("sales.id", ondelete="CASCADE"), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("changed_at", sa.DateTime(), nullable=False),
        sa.Column("changed_by", sa.String(100), nullable=True),
        sa.Column("source", sa.String(20), nullable=False, server_default="api"),
        sa.Column("reason", sa.String(500), nullable=True),
        sa.Column("before", postgresql.JSONB(), nullable=False),
        sa.Column("after", postgresql.JSONB(), nullable=False),
        sa.Column("diff", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_sale_revisions_sale_id", "sale_revisions", ["sale_id"])


def downgrade() -> None:
    op.drop_index("ix_sale_revisions_sale_id", table_name="sale_revisions")
    op.drop_table("sale_revisions")
    op.drop_column("sales", "edited_by")
    op.drop_column("sales", "edited_at")
    op.drop_column("sales", "revision")
