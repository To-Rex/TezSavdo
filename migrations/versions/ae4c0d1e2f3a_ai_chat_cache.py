"""AI chat keshi: `ai_usage.cached_tokens` (kirishning keshdan o'qilgan qismi), `ai_providers.price_cache`
(keshdan o'qilgan tokenlar narxi, ixtiyoriy).

Provayder keshi (prompt caching) yoqildi — sarf hisobida keshdan o'qilgan tokenlar alohida ko'rinadi va arzonroq
narxda hisoblanadi. Mavjud yozuvlar o'zgarmaydi (0 / NULL). Runtime kafolati (RUNTIME_COLUMNS) oldin qo'shgan bo'lishi mumkin.

Revision ID: ae4c0d1e2f3a
Revises: ad3b9c0d1e2f
"""
from alembic import op

revision = "ae4c0d1e2f3a"
down_revision = "ad3b9c0d1e2f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute('ALTER TABLE "ai_usage" ADD COLUMN IF NOT EXISTS "cached_tokens" INTEGER NOT NULL DEFAULT 0')
    op.execute('ALTER TABLE "ai_providers" ADD COLUMN IF NOT EXISTS "price_cache" NUMERIC(12,4)')


def downgrade() -> None:
    op.execute('ALTER TABLE "ai_providers" DROP COLUMN IF EXISTS "price_cache"')
    op.execute('ALTER TABLE "ai_usage" DROP COLUMN IF EXISTS "cached_tokens"')
