"""Galereyali tovarlarni kassa / MXManager deltasiga tushirish (bir martalik, faqat `updated_at`).

`/sync/catalog` tovar qatoriga `images` qo'shildi (galereya kassa va MXManager'da ko'rinadi), lekin u dasturga
faqat tovar deltada qayta kelganda yetib boradi. Galereya shu migratsiyadan OLDIN paydo bo'lgan (`ai8a4b5c6d7e`) va
o'sha paytda qo'shimcha rasm qo'shish tovarning `updated_at` iga tegmagan — bunday tovar deltada hech qachon qayta
kelmas edi. Shuning uchun bir marta: qo'shimcha rasmi bor tovarlarning `updated_at` i hozirgi vaqtga suriladi (endi
buni `gallery._touch` har o'zgarishda o'zi qiladi). Boshqa hech bir ustun o'zgarmaydi; galereyasi yo'q kompaniyada
bitta ham qator o'zgarmaydi.

Vaqt ilovaning soatidan olinadi (`datetime.now()` — `updated_at` shu soatda yoziladi, delta shu bilan solishtiradi);
bazaning `now()` i boshqa vaqt mintaqasida bo'lishi mumkin.

Revision ID: aj9b5c6d7e8f
Revises: ai8a4b5c6d7e
"""
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "aj9b5c6d7e8f"
down_revision = "ai8a4b5c6d7e"
branch_labels = None
depends_on = None


def touch(bind, now: datetime) -> int:
    """Qo'shimcha rasmi bor tovarlarning `updated_at` ini `now` ga suradi; nechta qator o'zgargani qaytadi."""
    inspector = sa.inspect(bind)
    if not (inspector.has_table("product_images") and inspector.has_table("products")):
        return 0
    result = bind.execute(
        sa.text('UPDATE "products" SET updated_at = :now WHERE id IN '
                '(SELECT product_id FROM "product_images" WHERE deleted_at IS NULL)'),
        {"now": now})
    return int(result.rowcount or 0)


def upgrade() -> None:
    touch(op.get_bind(), datetime.now())


def downgrade() -> None:
    pass   # faqat `updated_at` surilgan — qaytaradigan narsa yo'q
