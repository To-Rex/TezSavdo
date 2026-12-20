"""Mijoz qarz to'lovining 1C holati: `customer_transactions.synced_to_1c`, `onec_document_id`.

Qarz to'lovi (PAYMENT) 1C ga sotuv/qaytarish kabi ikki yo'l bilan yetadi: worker
yuboradi yoki 1C `GET /branch-data/{kod}/payments?synced_to_1c=false` bilan o'zi
tortib oladi. Ikkalasi ham shu belgini qo'yadi — to'lov ikki marta ketmaydi.

Mavjud to'lovlar: navbatda DONE bo'lgan (worker yuborgan) PAYMENT yozuvlari
bo'yicha `true` qilinadi; qolganlari `false` — 1C hali olmagan deb hisoblanadi.
Idempotent (IF NOT EXISTS; to'ldirish faqat false turganlarda) — runtime kafolati
(RUNTIME_COLUMNS) ustunlarni oldin qo'shib qo'ygan bo'lishi mumkin.

Revision ID: kk5b1c2d3e4f
Revises: jj4a0b1c2d3e
"""
from alembic import op

revision = "kk5b1c2d3e4f"
down_revision = "jj4a0b1c2d3e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE customer_transactions ADD COLUMN IF NOT EXISTS synced_to_1c BOOLEAN NOT NULL DEFAULT false")
    op.execute("ALTER TABLE customer_transactions ADD COLUMN IF NOT EXISTS onec_document_id VARCHAR(100)")
    op.execute("""
        UPDATE customer_transactions t
        SET synced_to_1c = true
        FROM sync_queue q
        WHERE q.entity_type = 'PAYMENT'
          AND q.entity_id = t.id
          AND q.status = 'DONE'
          AND t.synced_to_1c = false
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE customer_transactions DROP COLUMN IF EXISTS onec_document_id")
    op.execute("ALTER TABLE customer_transactions DROP COLUMN IF EXISTS synced_to_1c")
