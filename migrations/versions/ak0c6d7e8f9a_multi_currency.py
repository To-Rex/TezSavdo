"""Valyutada savdo: kurslar (`currency_rates`), filial belgisi, sotuv / to'lov / qaytarish valyutasi.

Hammasi QO'SHIMCHA va standart qiymatli — mavjud qatorlar so'mda qoladi (`currency = 'UZS'`, `currency_rate = 1`,
`*_cur` bo'sh), hech bir mavjud ustun o'zgarmaydi:

* `currency_rates` — 1C dan (yoki admin paneldan) yuklangan kurslar tarixi;
* `branches.currency_sale_enabled` — filialda valyutada savdo (standart o'chiq);
* `cashboxes.currency` — kassa valyutasi (ixtiyoriy);
* `sales`: `currency`, `currency_rate`, `total_amount_cur`; `sale_items`: `price_cur`, `amount_cur`;
* `payments`: `currency`, `currency_rate`, `amount_cur`, `is_change` (boshqa valyutada berilgan qaytim);
* `sale_returns`: `currency`, `currency_rate`, `total_amount_cur`, `debt_amount_cur`; `sale_return_items`: `price_cur`,
  `amount_cur`; `return_payments`: `currency`, `currency_rate`, `amount_cur`;
* `customer_transactions`: `received_currency`, `received_amount`, `received_rate` — qarz boshqa valyutada to'langanda
  kassaga amalda tushgan pul.

Konstanta standartli `ADD COLUMN` PostgreSQL 11+ da jadvalni qayta yozmaydi (faqat katalog) — katta `sales` / `payments`
jadvallarida ham darhol o'tadi. Idempotent (`IF NOT EXISTS`): runtime kafolati (RUNTIME_COLUMNS) ustunni oldin qo'shgan
bo'lishi mumkin.

Revision ID: ak0c6d7e8f9a
Revises: aj9b5c6d7e8f
"""
from alembic import op

revision = "ak0c6d7e8f9a"
down_revision = "aj9b5c6d7e8f"
branch_labels = None
depends_on = None

COLUMNS = (
    ("branches", "currency_sale_enabled", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("cashboxes", "currency", "VARCHAR(10)"),
    ("sales", "currency", "VARCHAR(10) NOT NULL DEFAULT 'UZS'"),
    ("sales", "currency_rate", "NUMERIC(18,6) NOT NULL DEFAULT 1"),
    ("sales", "total_amount_cur", "NUMERIC(16,2)"),
    ("sale_items", "price_cur", "NUMERIC(18,6)"),
    ("sale_items", "amount_cur", "NUMERIC(16,2)"),
    ("payments", "currency", "VARCHAR(10) NOT NULL DEFAULT 'UZS'"),
    ("payments", "currency_rate", "NUMERIC(18,6) NOT NULL DEFAULT 1"),
    ("payments", "amount_cur", "NUMERIC(16,2)"),
    ("payments", "is_change", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("sale_returns", "currency", "VARCHAR(10) NOT NULL DEFAULT 'UZS'"),
    ("sale_returns", "currency_rate", "NUMERIC(18,6) NOT NULL DEFAULT 1"),
    ("sale_returns", "total_amount_cur", "NUMERIC(16,2)"),
    ("sale_returns", "debt_amount_cur", "NUMERIC(16,2)"),
    ("sale_return_items", "price_cur", "NUMERIC(18,6)"),
    ("sale_return_items", "amount_cur", "NUMERIC(16,2)"),
    ("return_payments", "currency", "VARCHAR(10) NOT NULL DEFAULT 'UZS'"),
    ("return_payments", "currency_rate", "NUMERIC(18,6) NOT NULL DEFAULT 1"),
    ("return_payments", "amount_cur", "NUMERIC(16,2)"),
    ("customer_transactions", "received_currency", "VARCHAR(10)"),
    ("customer_transactions", "received_amount", "NUMERIC(16,2)"),
    ("customer_transactions", "received_rate", "NUMERIC(18,6)"),
)


def upgrade() -> None:
    import apps  # noqa: F401 — hamma modellar metadata'da
    from apps.currency.models import CurrencyRate
    CurrencyRate.__table__.create(op.get_bind(), checkfirst=True)
    for table, column, ddl in COLUMNS:
        op.execute(f'ALTER TABLE "{table}" ADD COLUMN IF NOT EXISTS "{column}" {ddl}')


def downgrade() -> None:
    for table, column, _ in reversed(COLUMNS):
        op.execute(f'ALTER TABLE "{table}" DROP COLUMN IF EXISTS "{column}"')
    op.execute('DROP TABLE IF EXISTS "currency_rates"')
