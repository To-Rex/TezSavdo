"""MX Food (Flutter) kontrakt bo'shliqlari — backend tomoni.

1) Qarz undirish idempotent: `customer_transactions.idempotency_key` (klient kaliti,
   tenant ichida unikal), `idempotency_hash` (so'rov tanasining izi — bir kalit boshqa
   tana bilan kelsa 409) va `cashier_id` (operator — server belgilaydi).
2) Chek qatorida tovar nomi snapshoti: `sale_items.product_name`, `sale_items.unit` —
   tovar keyin o'zgarsa/o'chirilsa eski chek buzilmaydi. Mavjud qatorlar tovar
   jadvalidan bir marta to'ldiriladi.
3) Kassa turi: `cashboxes.type` (CASH / CARD / TRANSFER / OTHER; eski kassalarda NULL).

Hammasi ixtiyoriy ustunlar (NULL). Idempotent — runtime kafolati (RUNTIME_COLUMNS) ustunlarni
oldin qo'shib qo'ygan bo'lishi mumkin: IF NOT EXISTS. Kassa, 1C va mavjud ma'lumot o'zgarmaydi.

Revision ID: tt4e0f1a2b3c
Revises: ss3d9e0f1a2b
"""
from alembic import op

revision = "tt4e0f1a2b3c"
down_revision = "ss3d9e0f1a2b"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("customer_transactions", "idempotency_key", "VARCHAR(100)"),
    ("customer_transactions", "idempotency_hash", "VARCHAR(64)"),
    ("customer_transactions", "cashier_id", "INTEGER"),
    ("sale_items", "product_name", "VARCHAR(255)"),
    ("sale_items", "unit", "VARCHAR(50)"),
    ("cashboxes", "type", "VARCHAR(20)"),
)


def upgrade() -> None:
    for table, column, ddl in _COLUMNS:
        op.execute(f'ALTER TABLE IF EXISTS "{table}" ADD COLUMN IF NOT EXISTS "{column}" {ddl}')
    # Operator — users ga FK (constraint nomi bo'yicha bir marta)
    op.execute(
        "DO $$ BEGIN "
        "IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_customer_transactions_cashier') THEN "
        'ALTER TABLE "customer_transactions" ADD CONSTRAINT fk_customer_transactions_cashier '
        'FOREIGN KEY ("cashier_id") REFERENCES "users" ("id"); '
        "END IF; END $$"
    )
    # Bir kalit — bir yozuv (parallel bir xil so'rovda ikkinchisi shu indeksga uriladi)
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_customer_transactions_idempotency_key "
        'ON "customer_transactions" ("idempotency_key") WHERE "idempotency_key" IS NOT NULL'
    )
    # Eski cheklar: hozirgi tovar nomi bilan bir marta to'ldiriladi (bundan keyin sotuv paytida yoziladi)
    op.execute(
        "UPDATE sale_items si SET product_name = LEFT(p.name, 255), unit = LEFT(p.unit, 50) "
        "FROM products p WHERE p.id = si.product_id AND si.product_name IS NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_customer_transactions_idempotency_key")
    op.execute('ALTER TABLE IF EXISTS "customer_transactions" DROP CONSTRAINT IF EXISTS fk_customer_transactions_cashier')
    for table, column, _ddl in reversed(_COLUMNS):
        op.execute(f'ALTER TABLE IF EXISTS "{table}" DROP COLUMN IF EXISTS "{column}"')
