"""Markirovka: hisobdan chiqarish izi (`marking_codes`).

Tashqi savdo panelida «Markirovka chiqim» sahifasi kodni hisobdan chiqaradi —
kim, qachon va nima sababdan. Eski qatorlarda NULL (kodlar avvalgidek ishlaydi).

Revision ID: ge8b9c0d1e2f
Revises: gd7a8b9c0d1e
"""
from alembic import op

revision = "ge8b9c0d1e2f"
down_revision = "gd7a8b9c0d1e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE marking_codes ADD COLUMN IF NOT EXISTS written_off_at TIMESTAMP")
    op.execute("ALTER TABLE marking_codes ADD COLUMN IF NOT EXISTS written_off_by INTEGER")
    op.execute("ALTER TABLE marking_codes ADD COLUMN IF NOT EXISTS write_off_reason VARCHAR(32)")
    op.execute("ALTER TABLE marking_codes ADD COLUMN IF NOT EXISTS write_off_note VARCHAR(255)")


def downgrade() -> None:
    op.execute("ALTER TABLE marking_codes DROP COLUMN IF EXISTS write_off_note")
    op.execute("ALTER TABLE marking_codes DROP COLUMN IF EXISTS write_off_reason")
    op.execute("ALTER TABLE marking_codes DROP COLUMN IF EXISTS written_off_by")
    op.execute("ALTER TABLE marking_codes DROP COLUMN IF EXISTS written_off_at")
