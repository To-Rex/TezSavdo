"""MX Agent: sahifadan turib so'rash — `ai_chat_messages.context`.

Savol qaysi yozuv (sotuv, mijoz, tovar, ombor) sahifasidan berilgani: {kind, id, label} (`apps/ai_chat/page_context.py`).
Mavjud xabarlarda NULL — oddiy savol, avvalgidek. Idempotent (`IF NOT EXISTS`): runtime kafolati (RUNTIME_COLUMNS) oldin
qo'shgan bo'lishi mumkin.

Revision ID: ap5b1c2d3e4f
Revises: ao4a0b1c2d3e
"""
from alembic import op

revision = "ap5b1c2d3e4f"
down_revision = "ao4a0b1c2d3e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE ai_chat_messages ADD COLUMN IF NOT EXISTS context JSONB")


def downgrade() -> None:
    op.execute("ALTER TABLE ai_chat_messages DROP COLUMN IF EXISTS context")
