"""Foydalanuvchi uchun admin panel bo'limlarini cheklash: `users.admin_sections` — faqat cheklashlar
({"products": "off", "sales": "ro"}), null = rol bo'yicha. API va dasturlarga ta'sir qilmaydi.

Revision ID: c7f3a1b2d4e5
Revises: b6e2f0a3b4c5
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "c7f3a1b2d4e5"
down_revision = "b6e2f0a3b4c5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("admin_sections", postgresql.JSONB(astext_type=sa.Text()), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "admin_sections")
