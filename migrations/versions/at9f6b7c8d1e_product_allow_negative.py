"""Tovar darajasida qoldiqsiz sotishga ruxsat (`products.allow_negative`).

Kassada «Qoldiqsiz sotish (minusga)» sozlamasi O'CHIRILGAN bo'lsa ham shu tovar sotiladi (qoldiq 0 bo'lsa ham).
Standart false — mavjud tovarlar va kassalarning xatti-harakati o'zgarmaydi. 1C `PRODUCT` bilan beradi
(`allow_negative`), admin panelda tovar kartasida belgilanadi; kassaga `/sync/catalog` orqali boradi.
Idempotent: runtime kafolati (`RUNTIME_COLUMNS`) ustunni oldin qo'shgan bo'lishi mumkin.

Revision ID: at9f6b7c8d1e
Revises: as8e4f5a6b7c
"""
from alembic import op
import sqlalchemy as sa

revision = "at9f6b7c8d1e"
down_revision = "as8e4f5a6b7c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE products ADD COLUMN IF NOT EXISTS allow_negative BOOLEAN NOT NULL DEFAULT FALSE"
    )


def downgrade() -> None:
    op.drop_column("products", "allow_negative")
