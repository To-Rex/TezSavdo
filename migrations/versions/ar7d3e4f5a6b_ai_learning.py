"""MX Agent foydalanuvchini o'rganadi: shaxsiy xotira (`ai_memories`), foydalanuvchi grafi (`ai_user_graph`), xabarda
borgan profil (`ai_chat_messages.profile_note`) va javob bahosi (`ai_chat_messages.feedback`) — `apps/ai_chat/learning.py`.

Mavjud ma'lumot o'zgarmaydi: eski xabarlarda yangi ustunlar NULL (profilsiz, bahosiz — avvalgidek). Idempotent: runtime
kafolati (`_runtime_tables`, RUNTIME_COLUMNS) oldin yaratgan bo'lishi mumkin.

Revision ID: ar7d3e4f5a6b
Revises: aq6c2d3e4f5a
"""
from alembic import op

revision = "ar7d3e4f5a6b"
down_revision = "aq6c2d3e4f5a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    import apps  # noqa: F401 — hamma modellar metadata'da
    from apps.ai_chat.models import AiMemory, AiUserNode
    bind = op.get_bind()
    AiMemory.__table__.create(bind, checkfirst=True)
    AiUserNode.__table__.create(bind, checkfirst=True)
    op.execute("ALTER TABLE ai_chat_messages ADD COLUMN IF NOT EXISTS profile_note TEXT")
    op.execute("ALTER TABLE ai_chat_messages ADD COLUMN IF NOT EXISTS feedback JSONB")


def downgrade() -> None:
    op.execute("ALTER TABLE ai_chat_messages DROP COLUMN IF EXISTS feedback")
    op.execute("ALTER TABLE ai_chat_messages DROP COLUMN IF EXISTS profile_note")
    op.execute('DROP TABLE IF EXISTS "ai_user_graph"')
    op.execute('DROP TABLE IF EXISTS "ai_memories"')
