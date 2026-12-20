"""branches jadvaliga external_id (1C filial kodi)

Revision ID: f3a9b1c5e720
Revises: 4b8c0d2f6a17
Create Date: 2026-08-30

Qo'shimcha nullable ustun — mavjud ma'lumotga tegilmaydi.
"""
import sqlalchemy as sa
from alembic import op

revision = "f3a9b1c5e720"
down_revision = "4b8c0d2f6a17"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("branches", sa.Column("external_id", sa.String(length=100), nullable=True))
    op.create_index("ix_branches_external_id", "branches", ["external_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_branches_external_id", table_name="branches")
    op.drop_column("branches", "external_id")
