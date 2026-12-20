"""AI chat: `ai_action_changes` — yordamchi bajargan amal o'zgartirgan qatorlarning oldingi va keyingi holati.

Amal xato bo'lsa orqaga qaytarish uchun (`apps/ai_chat/undo.py`). Mavjud ma'lumot o'zgarmaydi; avval bajarilgan amallar
uchun jurnal yo'q — ularni qaytarib bo'lmaydi. Runtime kafolati (`_runtime_tables`) oldin yaratgan bo'lishi mumkin.

Revision ID: af5d1e2f3a4b
Revises: ae4c0d1e2f3a
"""
from alembic import op

revision = "af5d1e2f3a4b"
down_revision = "ae4c0d1e2f3a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    import apps  # noqa: F401 — hamma modellar metadata'da
    from apps.ai_chat.models import AiActionChange
    AiActionChange.__table__.create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    op.execute('DROP TABLE IF EXISTS "ai_action_changes"')
