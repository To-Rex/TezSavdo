"""Pog'onali narx: `promotion_tiers` jadvali (kind = TIERED)

Egasining talabi (2026-12-09): bitta aksiyada cheksiz pog'ona — «1 kg → 12 000, 2 kg dan → 10 000,
3 kg dan → 8 000, 10 kg dan → 5 000». Har pog'ona ALOHIDA qator (`promotion_id`, `min_qty`, `price`),
chunki `promotions` ga ustun qo'shsak faqat bir nechtasi sig'ardi.

Revision ID: fr5a6b7c8d9e
Revises: fq4f5a6b7c8d
"""
from alembic import op
import sqlalchemy as sa

revision = "fr5a6b7c8d9e"
down_revision = "fq4f5a6b7c8d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "promotion_tiers",
        sa.Column("id", sa.Integer(), autoincrement=True, primary_key=True),
        sa.Column("promotion_id", sa.Integer(), sa.ForeignKey("promotions.id", ondelete="CASCADE"),
                  nullable=False),
        # Shu miqdordan boshlab (o'lchov birligida: kg tovar uchun kg, dona tovar uchun dona)
        sa.Column("min_qty", sa.Numeric(14, 3), nullable=False),
        # Bir dona (kg) narxi — so'mda
        sa.Column("price", sa.Numeric(16, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("promotion_id", "min_qty", name="uq_promotion_tier_qty"),
    )
    op.create_index("ix_promotion_tiers_promotion_id", "promotion_tiers", ["promotion_id"])


def downgrade() -> None:
    op.drop_index("ix_promotion_tiers_promotion_id", table_name="promotion_tiers")
    op.drop_table("promotion_tiers")
