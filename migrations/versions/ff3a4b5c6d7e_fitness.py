"""Fitnes zal (FITNESS): tariflar, abonementlar, tashriflar, smena, tasdiqlar, jadval, maosh, sozlamalar.

Magazin va oshxonaga tegilmaydi: jadvallar har tenant bazasida yaratiladi (bo'sh turadi), faqat FITNES
kompaniyasida ishlatiladi. A'zo = mavjud `customers`, to'lov = mavjud `sales`/`payments` — shu jadvallar
ustiga `sales.fitness_shift_id` va `payments.cash_shift_id` ustunlari qo'shiladi (standart NULL — mavjud
sotuvlarga ta'sir yo'q). Idempotent: runtime kafolati oldin yaratgan bo'lishi mumkin.

Revision ID: ff3a4b5c6d7e
Revises: at9f6b7c8d1e
"""
from alembic import op
import sqlalchemy as sa

revision = "ff3a4b5c6d7e"
down_revision = "at9f6b7c8d1e"
branch_labels = None
depends_on = None

# FK tartibi: ota jadval avval. `fitness_approvals.subscription_id` → `fitness_subscriptions`,
# shuning uchun abonement tasdiqdan OLDIN yaratiladi; `fitness_salaries.expense_id` → `fitness_expenses`.
TABLES = (
    "fitness_settings", "fitness_tariffs", "fitness_trainers", "fitness_members", "fitness_expenses",
    "fitness_subscriptions", "fitness_approvals", "fitness_salaries", "fitness_freezes", "fitness_visits",
    "fitness_shifts", "fitness_schedules", "fitness_sessions", "fitness_attendance", "fitness_tariff_requests",
)


def upgrade() -> None:
    import apps  # noqa: F401 — hamma modellar metadata'da
    from config.tenancy import _runtime_tables  # noqa: PLC0415

    bind = op.get_bind()
    wanted = dict(_runtime_tables())
    for name in TABLES:
        table = wanted.get(name)
        if table is not None:
            table.create(bind, checkfirst=True)
    # Sotuv va to'lov qaysi smenaga tegishli (fitnes rejimida to'ldiriladi; aks holda NULL)
    op.execute("ALTER TABLE sales ADD COLUMN IF NOT EXISTS fitness_shift_id INTEGER")
    op.execute("ALTER TABLE payments ADD COLUMN IF NOT EXISTS cash_shift_id INTEGER")


def downgrade() -> None:
    for name in reversed(TABLES):
        op.execute(f'DROP TABLE IF EXISTS "{name}" CASCADE')
    op.execute("ALTER TABLE sales DROP COLUMN IF EXISTS fitness_shift_id")
    op.execute("ALTER TABLE payments DROP COLUMN IF EXISTS cash_shift_id")
