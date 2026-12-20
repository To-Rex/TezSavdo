"""Valyutada savdo — kompaniya tanlovi (`companies.currency_sale_enabled`) va Markaziy bank kursini avtomatik yuklash
(`companies.cbu_auto_currencies`) — egasining talabi 2026-12-19.

«Kompaniyalar» sahifasida (qator menyusi, qo'shish / tahrirlash dialogi) valyutada savdo butun kompaniyaga yoqiladi /
o'chiriladi; tanlov shu ustunda turadi va yangi filial shu holatda tug'iladi. Kassaga boradigan holat avvalgidek
filialniki (`branches.currency_sale_enabled` + yuklangan kurs).

Mavjud kompaniyalar: hamma (tirik) filiali ALLAQACHON yoqilgan kompaniyaning tanlovi «yoqilgan» deb olinadi; qolganida
`false` — hech narsa o'zgarmaydi. `cbu_auto_currencies` — avtomatik yuklanadigan valyutalar («USD,EUR»); bo'sh
(standart) — o'chiq, kurs avvalgidek faqat qo'lda / 1C dan (`apps/currency/cbu.py`). Idempotent: ustun `RUNTIME_COLUMNS` (`config/tenancy.py`) orqali avval qo'shilgan
bo'lishi mumkin.

Revision ID: rq0b1c2d3e4f
Revises: qp9a0b1c2d3e
"""
from alembic import op

revision = "rq0b1c2d3e4f"
down_revision = "qp9a0b1c2d3e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE companies ADD COLUMN IF NOT EXISTS currency_sale_enabled BOOLEAN NOT NULL DEFAULT FALSE")
    op.execute("ALTER TABLE companies ADD COLUMN IF NOT EXISTS cbu_auto_currencies VARCHAR(200) NOT NULL DEFAULT ''")
    op.execute("""
        UPDATE companies c SET currency_sale_enabled = TRUE
        WHERE EXISTS (SELECT 1 FROM branches b WHERE b.company_id = c.id AND b.deleted_at IS NULL)
          AND NOT EXISTS (SELECT 1 FROM branches b WHERE b.company_id = c.id AND b.deleted_at IS NULL
                          AND NOT b.currency_sale_enabled)
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE companies DROP COLUMN IF EXISTS currency_sale_enabled")
    op.execute("ALTER TABLE companies DROP COLUMN IF EXISTS cbu_auto_currencies")
