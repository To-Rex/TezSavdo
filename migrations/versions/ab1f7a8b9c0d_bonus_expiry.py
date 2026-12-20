"""Keshbek muddati: `companies.bonus_expiry_*`, `customer_bonus_lots`, `customer_bonus_lot_uses`.

Kompaniya keshbek qancha saqlanishini tanlaydi: NONE (muddatsiz — standart, mavjud kompaniyalar uchun hech narsa
o'zgarmaydi), ROLLING (har bir keshbek olingan kunidan N kun/oy), PERIOD (davr oxirida hammasi kuyadi). Har bir
kirim alohida partiya (`customer_bonus_lots`), sarf eng eski partiyadan (`customer_bonus_lot_uses`). Mavjud
balanslar uchun partiya keyin, birinchi murojaatda yoki sozlama yoqilganda ochiladi (OPENING) — bu migratsiya
ma'lumotga tegmaydi. Runtime kafolati (RUNTIME_COLUMNS / `_runtime_tables`) oldin yaratgan bo'lishi mumkin.

Revision ID: ab1f7a8b9c0d
Revises: zz0e6f7a8b9c
"""
from alembic import op

revision = "ab1f7a8b9c0d"
down_revision = "zz0e6f7a8b9c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE \"companies\" ADD COLUMN IF NOT EXISTS \"bonus_expiry_mode\" VARCHAR(10) NOT NULL DEFAULT 'NONE'")
    op.execute('ALTER TABLE "companies" ADD COLUMN IF NOT EXISTS "bonus_expiry_value" INTEGER NOT NULL DEFAULT 0')
    op.execute("ALTER TABLE \"companies\" ADD COLUMN IF NOT EXISTS \"bonus_expiry_unit\" VARCHAR(10) NOT NULL DEFAULT 'DAY'")
    op.execute('ALTER TABLE "companies" ADD COLUMN IF NOT EXISTS "bonus_expiry_since" TIMESTAMP')
    import apps  # noqa: F401 — hamma modellar metadata'da
    from apps.cashback.models import CustomerBonusLot, CustomerBonusLotUse
    CustomerBonusLot.__table__.create(op.get_bind(), checkfirst=True)
    CustomerBonusLotUse.__table__.create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    op.execute('DROP TABLE IF EXISTS "customer_bonus_lot_uses"')
    op.execute('DROP TABLE IF EXISTS "customer_bonus_lots"')
    for col in ("bonus_expiry_since", "bonus_expiry_unit", "bonus_expiry_value", "bonus_expiry_mode"):
        op.execute(f'ALTER TABLE "companies" DROP COLUMN IF EXISTS "{col}"')
