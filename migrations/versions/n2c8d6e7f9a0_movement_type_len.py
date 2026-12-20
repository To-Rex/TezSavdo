"""Qoldiq harakati turi ustuni kengaytirildi (stock_movements.movement_type).

Ustun VARCHAR(12) edi — eng uzun tur nomi bo'yicha (TRANSFER_OUT). Yangi tur
INVENTORY_AUDIT (reviziya, 15 belgi) sig'maydi; 32 ga kengaytiriladi, kelajakdagi
turlar uchun ham joy qoladi. Ma'lumot o'zgarmaydi.

Revision ID: n2c8d6e7f9a0
Revises: m1b7c5d6e8f9
"""
from alembic import op
import sqlalchemy as sa

revision = "n2c8d6e7f9a0"
down_revision = "m1b7c5d6e8f9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("stock_movements", "movement_type",
                    type_=sa.String(32), existing_type=sa.String(12), existing_nullable=False)


def downgrade() -> None:
    # 12 ga qaytarish INVENTORY_AUDIT qatorlarini kesib yuboradi — faqat ular bo'lmasa
    op.alter_column("stock_movements", "movement_type",
                    type_=sa.String(12), existing_type=sa.String(32), existing_nullable=False)
