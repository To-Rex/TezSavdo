"""MX Agent: javob uslubi (Oddiy / Normal / Ekspert) — `ai_chat_messages.answer_mode`.

Foydalanuvchi xabari qaysi uslubda so'ralgani (`apps/ai_chat/modes.py`). Mavjud xabarlarda NULL — ko'rsatmasiz,
avvalgidek. Idempotent (`IF NOT EXISTS`): runtime kafolati (RUNTIME_COLUMNS) oldin qo'shgan bo'lishi mumkin.

Revision ID: ao4a0b1c2d3e
Revises: an3f9a0b1c2d
"""
from alembic import op

revision = "ao4a0b1c2d3e"
down_revision = "an3f9a0b1c2d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE ai_chat_messages ADD COLUMN IF NOT EXISTS answer_mode VARCHAR(10)")


def downgrade() -> None:
    op.execute("ALTER TABLE ai_chat_messages DROP COLUMN IF EXISTS answer_mode")
