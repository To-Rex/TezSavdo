"""Tovar galereyasi: `product_images` — bitta tovarga bir nechta rasm (admin panel «Tovarlar»).

Asosiy rasm avvalgidek `products.image_updated_at` da qoladi (kassa, MXManager, katalog kontraktlari o'zgarmaydi);
bu jadvalda faqat qo'shimcha rasmlar, fayllari MinIO'da (`apps/product/gallery.py`). Jadval modeldan (`checkfirst`) —
runtime kafolati oldin yaratgan bo'lishi mumkin. Mavjud ma'lumot o'zgarmaydi.

Revision ID: ai8a4b5c6d7e
Revises: ah7f3a4b5c6d
"""
from alembic import op

revision = "ai8a4b5c6d7e"
down_revision = "ah7f3a4b5c6d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    import apps  # noqa: F401 — hamma modellar metadata'da
    from apps.product.models import ProductImage
    ProductImage.__table__.create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    op.execute('DROP TABLE IF EXISTS "product_images"')
