"""desktop_app_versions: versiya faqat aktiv relizlar orasida unikal

Revision ID: a2e6b91d4c30
Revises: c71d3e84af52
Create Date: 2026-09-01

O'chirilgan (deleted_at to'ldirilgan) reliz raqamini qayta ishlatish
mumkin bo'lsin — eski yozuv esa tarixda qoladi.
"""
from alembic import op

revision = "a2e6b91d4c30"
down_revision = "c71d3e84af52"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Unique constraint yoki unique index — ikkalasi ham bo'lishi mumkin
    op.execute(
        "ALTER TABLE desktop_app_versions "
        "DROP CONSTRAINT IF EXISTS uq_desktop_app_versions_version"
    )
    op.execute("DROP INDEX IF EXISTS uq_desktop_app_versions_version")
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_desktop_app_versions_version_active "
        "ON desktop_app_versions (version) WHERE deleted_at IS NULL"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_desktop_app_versions_version "
        "ON desktop_app_versions (version)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_desktop_app_versions_version_active")
    op.execute("DROP INDEX IF EXISTS ix_desktop_app_versions_version")
    op.execute(
        "ALTER TABLE desktop_app_versions "
        "ADD CONSTRAINT uq_desktop_app_versions_version UNIQUE (version)"
    )
