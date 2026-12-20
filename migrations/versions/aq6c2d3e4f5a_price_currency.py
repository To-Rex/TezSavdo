"""Valyutadagi narx: 1C (PRICE) va admin panel narxni dollar, yevro … da ham yozadi (`docs/MULTI_CURRENCY.md` 11).

`prices.price` avvalgidek HAR DOIM so'mda (kassa, MXManager, mijoz ilovasi, hisobotlar shuni o'qiydi). Asl narx yonida:

* `prices.price_cur` — narx o'z valyutasida (10.00);
* `prices.price_currency` — o'sha valyuta (USD); bo'sh — so'mdagi narx (mavjud hamma qator, avvalgidek);
* `prices.currency_rate` — so'mga qaysi kurs bilan o'girilgan;
* `companies.price_round` — so'mga o'girilgan narxni yaxlitlash qadami (standart 1 so'm).

Hammasi qo'shimcha va bo'sh / standart qiymatli — mavjud narxlar o'zgarmaydi. Qisman indeks fon qayta hisoblashi faqat
valyutadagi narxlarni tez topishi uchun. Idempotent (`IF NOT EXISTS`): runtime kafolati (RUNTIME_COLUMNS) ustunni oldin
qo'shgan bo'lishi mumkin.

Revision ID: aq6c2d3e4f5a
Revises: ap5b1c2d3e4f
"""
from alembic import op

revision = "aq6c2d3e4f5a"
down_revision = "ap5b1c2d3e4f"
branch_labels = None
depends_on = None

COLUMNS = (
    ("prices", "price_cur", "NUMERIC(18,6)"),
    ("prices", "price_currency", "VARCHAR(10)"),
    ("prices", "currency_rate", "NUMERIC(18,6)"),
    ("companies", "price_round", "INTEGER NOT NULL DEFAULT 1"),
)


def upgrade() -> None:
    for table, column, ddl in COLUMNS:
        op.execute(f'ALTER TABLE "{table}" ADD COLUMN IF NOT EXISTS "{column}" {ddl}')
    op.execute('CREATE INDEX IF NOT EXISTS "ix_prices_price_currency" ON "prices" ("price_currency") '
               'WHERE "price_currency" IS NOT NULL')


def downgrade() -> None:
    op.execute('DROP INDEX IF EXISTS "ix_prices_price_currency"')
    for table, column, _ in reversed(COLUMNS):
        op.execute(f'ALTER TABLE "{table}" DROP COLUMN IF EXISTS "{column}"')
