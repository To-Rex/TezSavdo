"""normalize external ids

Revision ID: 2f6b49a41d09
Revises: 63f42478655a
Create Date: 2026-08-28 23:08:36.499167

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '2f6b49a41d09'
down_revision: Union[str, Sequence[str], None] = '63f42478655a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Mavjud external_id / barcode lardagi probel-NBSP belgilarini tozalaydi.

    1C kodlarni son sifatida formatlab yuborgan holatlar uchun ("1 732" ->
    "1732"). Kollizион bo'lsa (tozalangan kod boshqa yozuvda band) yozuv
    tegilmasdan qoldiriladi. Ma'lumot o'chirilmaydi.
    """
    ws = "' ' || chr(160) || chr(8239) || chr(8201) || chr(9) || chr(13) || chr(10)"
    tables = [
        "products", "product_categories", "product_brands", "warehouses",
        "cashboxes", "customers", "promotions",
    ]
    for t in tables:
        op.execute(f"""
            UPDATE {t} p
            SET external_id = translate(p.external_id, {ws}, '')
            WHERE p.external_id IS NOT NULL
              AND translate(p.external_id, {ws}, '') <> p.external_id
              AND translate(p.external_id, {ws}, '') <> ''
              AND NOT EXISTS (
                SELECT 1 FROM {t} x
                WHERE x.external_id = translate(p.external_id, {ws}, '')
                  AND x.id <> p.id
              )
        """)
    op.execute(f"""
        UPDATE product_barcodes p
        SET barcode = translate(p.barcode, {ws}, '')
        WHERE translate(p.barcode, {ws}, '') <> p.barcode
          AND translate(p.barcode, {ws}, '') <> ''
          AND NOT EXISTS (
            SELECT 1 FROM product_barcodes x
            WHERE x.barcode = translate(p.barcode, {ws}, '')
              AND x.id <> p.id
          )
    """)


def downgrade() -> None:
    """Downgrade schema."""
    pass
