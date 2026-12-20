"""desktop_app_versions: Windows ilova auto-update relizlari

Revision ID: 4b8c0d2f6a17
Revises: 9e2f5a7c1d48
Create Date: 2026-08-30
"""
import sqlalchemy as sa
from alembic import op

revision = "4b8c0d2f6a17"
down_revision = "9e2f5a7c1d48"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "desktop_app_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("version", sa.String(length=50), nullable=False),
        sa.Column("object_key", sa.String(length=500), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("mandatory", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("version", name="uq_desktop_app_versions_version"),
    )


def downgrade() -> None:
    op.drop_table("desktop_app_versions")
