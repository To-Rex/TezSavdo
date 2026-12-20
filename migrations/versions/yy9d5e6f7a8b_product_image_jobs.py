"""Tovar rasmlarini ommaviy topish vazifalari: `product_image_jobs`, `product_image_job_items` (admin panel).

Rasmsiz, shtrix-kodli tovarlarga Open Food Facts oilasidan rasm qidirish — fon vazifa, AUTO yoki REVIEW rejimi.
Jadvallar modeldan (`checkfirst`) — runtime kafolati oldin yaratgan bo'lishi mumkin. Mavjud ma'lumot o'zgarmaydi.

Revision ID: yy9d5e6f7a8b
Revises: xx8c4d5e6f7a
"""
from alembic import op

revision = "yy9d5e6f7a8b"
down_revision = "xx8c4d5e6f7a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    import apps  # noqa: F401 — hamma modellar metadata'da
    from apps.product.models import ProductImageJob, ProductImageJobItem
    ProductImageJob.__table__.create(op.get_bind(), checkfirst=True)
    ProductImageJobItem.__table__.create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    op.execute('DROP TABLE IF EXISTS "product_image_job_items"')
    op.execute('DROP TABLE IF EXISTS "product_image_jobs"')
