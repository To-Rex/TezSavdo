"""Mini App: katalog kartasi va tovar sahifasida nima ko'rinishini sozlash — `customer_shop_views`.

Har kompaniya uchun bitta jadval: `branch_id = 0` — butun kompaniya (umumiy), `> 0` — shu filialning
alohida sozlamasi. Qator bo'lmasa yoki kalit yozilmagan bo'lsa hamma narsa ko'rinadi (standart —
avvalgi xatti-harakat; mavjud ilova, kassa va 1C o'zgarmaydi). Sozlamalar faqat Telegram mini ilova
javobidagi qo'shimcha `display` maydoni orqali qo'llanadi.

Revision ID: fy2b3c4d5e6f
Revises: fw0a1b2c3d4e
Create Date: 2026-12-11
"""
from alembic import op

revision = "fy2b3c4d5e6f"
down_revision = "fw0a1b2c3d4e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    import apps  # noqa: F401 — hamma modellar metadata'da
    from apps.customer_bot.models import CustomerShopView

    CustomerShopView.__table__.create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    op.execute('DROP TABLE IF EXISTS "customer_shop_views"')
