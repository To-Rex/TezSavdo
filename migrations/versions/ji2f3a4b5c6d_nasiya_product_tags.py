"""Nasiya tovar tamg'alari: `nasiya_product_tags` (1 tovar → cheksiz tamg'a).

Tamg'a kodi (`code`) global unikal; `doc_id` ixtiyoriy va faol yozuvlar orasida
unikal (partial unique index: `doc_id IS NOT NULL AND deleted_at IS NULL`).

Revision ID: ji2f3a4b5c6d
Revises: jh1e2f3a4b5c
"""
from alembic import op
import sqlalchemy as sa

revision = "ji2f3a4b5c6d"
down_revision = "jh1e2f3a4b5c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    import apps  # noqa: F401 — hamma modellar metadata'da
    from apps.nasiya.models import ProductTag

    ProductTag.__table__.create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    op.execute('DROP TABLE IF EXISTS "nasiya_product_tags"')
