"""Filial joylashuvi: `branches.latitude`, `branches.longitude` (xaritadan belgilanadi).

Admin panel → Filiallar → «Joylashuv» xarita dialogidan tanlanadi (yoki
`PUT /api/v1/branches/{id}/location`, 1C BRANCH `latitude`/`longitude`). Mijoz ilovasi
`/mobile/companies/{id}/branches` da oladi. Ikkalasi ham ixtiyoriy — mavjud filiallar bo'sh
qoladi, hech narsa o'zgarmaydi. Idempotent (IF NOT EXISTS) — runtime kafolati
(RUNTIME_COLUMNS) ustunlarni oldin qo'shib qo'ygan bo'lishi mumkin.

Revision ID: mm7d3e4f5a6b
Revises: ll6c2d3e4f5a
"""
from alembic import op

revision = "mm7d3e4f5a6b"
down_revision = "ll6c2d3e4f5a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE branches ADD COLUMN IF NOT EXISTS latitude NUMERIC(10, 7)")
    op.execute("ALTER TABLE branches ADD COLUMN IF NOT EXISTS longitude NUMERIC(10, 7)")


def downgrade() -> None:
    op.execute("ALTER TABLE branches DROP COLUMN IF EXISTS longitude")
    op.execute("ALTER TABLE branches DROP COLUMN IF EXISTS latitude")
