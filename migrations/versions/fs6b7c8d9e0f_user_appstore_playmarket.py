"""Xodimga Appstore / Playmarket belgilari (faqat dizayn — hozircha ta'sir qilmaydi)

Egasining talabi (2026-12-09): `/retail-admin/users` da xodim yaratish va tahrirlashda
«Appstore» / «Playmarket» belgisi qo'yilsin; hozircha hech narsaga ta'sir qilmasin, lekin
SAQLANSIN.

Revision ID: fs6b7c8d9e0f
Revises: fr5a6b7c8d9e
"""
from alembic import op
import sqlalchemy as sa

revision = "fs6b7c8d9e0f"
down_revision = "fr5a6b7c8d9e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # `RUNTIME_COLUMNS` (config/tenancy.py) bu ustunlarni Alembic'siz ham qo'shadi — runtime yaratilgan
    # bazada ular ALLAQACHON bor bo'lishi mumkin. Shuning uchun `IF NOT EXISTS` (ikki yo'l bir-birini
    # buzmasin: `test_prod_state_stock_head…` aynan shu holatni sinaydi).
    op.execute('ALTER TABLE users ADD COLUMN IF NOT EXISTS appstore BOOLEAN NOT NULL DEFAULT FALSE')
    op.execute('ALTER TABLE users ADD COLUMN IF NOT EXISTS playmarket BOOLEAN NOT NULL DEFAULT FALSE')


def downgrade() -> None:
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS playmarket")
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS appstore")
