"""Mijoz ilovasi (Korzinka uslubi): tovar yorliqlari (`products.labels`), kategoriya rasmi va fon rangi
(`product_categories.image_updated_at`, `color`), bannerlar (`banners`).

Hammasi ixtiyoriy: ustunlar NULL (IF NOT EXISTS — runtime kafolati oldin qo'shgan bo'lishi mumkin), yangi jadval
modeldan (`checkfirst`). Kassa, 1C va mavjud ma'lumot o'zgarmaydi.

Revision ID: ss3d9e0f1a2b
Revises: rr2c8d9e0f1a
"""
from alembic import op

revision = "ss3d9e0f1a2b"
down_revision = "rr2c8d9e0f1a"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("products", "labels", "JSONB"),
    ("product_categories", "image_updated_at", "TIMESTAMP"),
    ("product_categories", "color", "VARCHAR(9)"),
)


def upgrade() -> None:
    for table, column, ddl in _COLUMNS:
        op.execute(f'ALTER TABLE IF EXISTS "{table}" ADD COLUMN IF NOT EXISTS "{column}" {ddl}')
    import apps  # noqa: F401 — hamma modellar metadata'da
    from apps.banner.models import Banner

    Banner.__table__.create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    op.execute('DROP TABLE IF EXISTS "banners"')
    for table, column, _ddl in reversed(_COLUMNS):
        op.execute(f'ALTER TABLE IF EXISTS "{table}" DROP COLUMN IF EXISTS "{column}"')
