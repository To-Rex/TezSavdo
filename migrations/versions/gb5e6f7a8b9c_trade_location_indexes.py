"""Tashqi savdo xaritasi: `locations` uchun indekslar.

`/trade` xaritasi xodimning oxirgi nuqtasini (DISTINCT ON user_id, created_at DESC)
va kunlik yo'lini (user_id + created_at oralig'i) tez o'qiydi. Jadval GPS bilan
tez o'sadi — indekssiz katta hajmda sekinlashadi. Boshqa modullar o'zgarmaydi.

Revision ID: gb5e6f7a8b9c
Revises: ga4d5e6f7a8b
"""
from alembic import op

revision = "gb5e6f7a8b9c"
down_revision = "ga4d5e6f7a8b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_locations_user_created", "locations", ["user_id", "created_at"], unique=False)
    op.create_index("ix_locations_created", "locations", ["created_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_locations_created", table_name="locations")
    op.drop_index("ix_locations_user_created", table_name="locations")
