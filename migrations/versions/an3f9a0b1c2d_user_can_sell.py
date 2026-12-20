"""Sotish huquqi: users.can_sell.

Kassir / sotuvchi kassada sotuv qila oladimi. STANDART — HA (mavjud xodimlar avvalgidek sotaveradi); admin panel
(«Foydalanuvchilar» → tahrirlash) yoki menejer o'chiradi. O'chiq bo'lsa kassada «Sotish» yopiq, xodim mijozlarni
kompaniya / filialga biriktirishda davom etadi. Boshqa rollarga tegmaydi.

Idempotent (`IF NOT EXISTS`): runtime kafolati (RUNTIME_COLUMNS) oldin qo'shgan bo'lishi mumkin.

Revision ID: an3f9a0b1c2d
Revises: am2e8f9a0b1c
"""
from alembic import op

revision = "an3f9a0b1c2d"
down_revision = "am2e8f9a0b1c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS can_sell BOOLEAN NOT NULL DEFAULT TRUE")


def downgrade() -> None:
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS can_sell")
