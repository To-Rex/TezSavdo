"""Filial chek shabloni: kassa dasturidan «Hammaga yuklash» (menejer / asosiy kassir),
filialdagi kassalar tortib oladi. Har yuklash yangi versiya qatori — hech narsa o'chirilmaydi.

Revision ID: x2a8b6c9d0e1
Revises: w1f7a5b8c9d0
"""
from alembic import op
import sqlalchemy as sa

revision = "x2a8b6c9d0e1"
down_revision = "w1f7a5b8c9d0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "receipt_templates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("template", sa.Text(), nullable=False),
        sa.Column("logo", sa.Text(), nullable=False, server_default=""),
        sa.Column("logo_align", sa.String(10), nullable=False, server_default="center"),
        sa.Column("logo_scale", sa.Float(), nullable=False, server_default="0.66"),
        sa.Column("has_logo", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("uploaded_by", sa.Integer(), nullable=True),
        sa.Column("uploaded_by_name", sa.String(150), nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
    )
    op.create_index("ix_receipt_templates_branch_id", "receipt_templates", ["branch_id"])
    op.create_index("ix_receipt_templates_branch_version", "receipt_templates", ["branch_id", "version"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_receipt_templates_branch_version", table_name="receipt_templates")
    op.drop_index("ix_receipt_templates_branch_id", table_name="receipt_templates")
    op.drop_table("receipt_templates")
