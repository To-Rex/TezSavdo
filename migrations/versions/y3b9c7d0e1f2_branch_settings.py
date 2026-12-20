"""Filial bo'ylab umumiy kassa sozlamalari (kalit bo'yicha, masalan paket turlari):
kassa dasturidan «Hammaga yuklash», filialdagi kassalar tortib oladi. Har yuklash
yangi versiya qatori — hech narsa o'chirilmaydi.

Revision ID: y3b9c7d0e1f2
Revises: x2a8b6c9d0e1
"""
from alembic import op
import sqlalchemy as sa

revision = "y3b9c7d0e1f2"
down_revision = "x2a8b6c9d0e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "branch_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id"), nullable=False),
        sa.Column("key", sa.String(40), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("uploaded_by", sa.Integer(), nullable=True),
        sa.Column("uploaded_by_name", sa.String(150), nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
    )
    op.create_index("ix_branch_settings_branch_id", "branch_settings", ["branch_id"])
    op.create_index("ix_branch_settings_key", "branch_settings", ["key"])
    op.create_index("ix_branch_settings_branch_key_version", "branch_settings", ["branch_id", "key", "version"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_branch_settings_branch_key_version", table_name="branch_settings")
    op.drop_index("ix_branch_settings_key", table_name="branch_settings")
    op.drop_index("ix_branch_settings_branch_id", table_name="branch_settings")
    op.drop_table("branch_settings")
