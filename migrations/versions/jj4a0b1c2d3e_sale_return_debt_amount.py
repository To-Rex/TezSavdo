"""Qaytarishda qarzdan ayirilgan qism: `sale_returns.debt_amount`.

Qaytarish summasining mijoz QARZIDAN ayirilgan (pul berilmagan) qismi — kassir
aniq ko'rsatgan yoki avtomatik (shu sotuvdan qolgan qarzgacha). Qolgani
(`paid_amount` = total − debt) mijozga pul bilan qaytarilgan. 1C shunga qaraydi,
taxmin qilmaydi.

Mavjud qaytarishlar: o'sha paytda yozilgan `customer_transactions` RETURN
qatoridan (eslatmasi «Qaytarish <external_id>») to'ldiriladi — hech narsa
o'chirilmaydi, faqat yangi ustun to'ldiriladi. Idempotent — runtime kafolati
(RUNTIME_COLUMNS) ustunni oldin qo'shib qo'ygan bo'lishi mumkin; to'ldirish
faqat 0 turgan qatorlarda.

Revision ID: jj4a0b1c2d3e
Revises: ii3f9a0b1c2d
"""
from alembic import op

revision = "jj4a0b1c2d3e"
down_revision = "ii3f9a0b1c2d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE sale_returns ADD COLUMN IF NOT EXISTS debt_amount NUMERIC(16,2) NOT NULL DEFAULT 0")
    op.execute("""
        UPDATE sale_returns r
        SET debt_amount = LEAST(t.amount, r.total_amount)
        FROM customer_transactions t
        WHERE t.sale_id = r.sale_id
          AND t.transaction_type = 'RETURN'
          AND t.note = 'Qaytarish ' || r.external_id
          AND r.debt_amount = 0
          AND t.amount > 0
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE sale_returns DROP COLUMN IF EXISTS debt_amount")
