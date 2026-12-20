"""Kompaniya va filialni bloklash ustunlari.

Revision ID: m9c3e7b1d5a2
Revises: l7a3d1e6f8b9
Create Date: 2026-10-18

Blok — ma'lumotlarni o'chirmaydi: faqat kompaniya/filial foydalanuvchilari
admin panel, kassa va MXManager API'laridan foydalana olmaydi.
"""

from alembic import op
import sqlalchemy as sa

revision = "m9c3e7b1d5a2"
down_revision = "l7a3d1e6f8b9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "companies",
        sa.Column("is_blocked", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column("companies", sa.Column("blocked_at", sa.DateTime(), nullable=True))
    op.add_column("companies", sa.Column("blocked_by", sa.String(length=255), nullable=True))

    op.add_column(
        "branches",
        sa.Column("is_blocked", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column("branches", sa.Column("blocked_at", sa.DateTime(), nullable=True))
    op.add_column("branches", sa.Column("blocked_by", sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column("branches", "blocked_by")
    op.drop_column("branches", "blocked_at")
    op.drop_column("branches", "is_blocked")

    op.drop_column("companies", "blocked_by")
    op.drop_column("companies", "blocked_at")
    op.drop_column("companies", "is_blocked")
