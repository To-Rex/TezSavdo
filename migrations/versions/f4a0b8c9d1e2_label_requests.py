"""label_requests — kassadan MXManager'ga etiketka chop etish uchun yuborilgan ro'yxatlar

Revision ID: f4a0b8c9d1e2
Revises: e3f9a7b8c0d1
Create Date: 2026-09-14
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "f4a0b8c9d1e2"
down_revision = "e3f9a7b8c0d1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "label_requests",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("document_id", sa.String(64), nullable=False),
        sa.Column("branch_id", sa.Integer(), nullable=True),
        sa.Column("warehouse_id", sa.Integer(), nullable=True),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("username", sa.String(255), nullable=True),
        sa.Column("device_id", sa.String(128), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="NEW"),
        sa.Column("item_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("items", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("printed_at", sa.DateTime(), nullable=True),
        sa.Column("printed_by", sa.String(255), nullable=True),
    )
    op.create_index("ix_label_requests_document_id", "label_requests", ["document_id"], unique=True)
    op.create_index("ix_label_requests_branch_id", "label_requests", ["branch_id"])
    op.create_index("ix_label_requests_status", "label_requests", ["status"])
    op.create_index("ix_label_requests_branch_status", "label_requests", ["branch_id", "status"])
    op.create_index("ix_label_requests_updated", "label_requests", ["updated_at"])


def downgrade() -> None:
    op.drop_table("label_requests")
