"""AI chat (admin panel «MX Agent»): `ai_providers`, `ai_chats`, `ai_chat_messages`, `ai_chat_actions`.

Bir nechta AI provayder (kalit shifrlangan), foydalanuvchining suhbatlari va tasdiq kutadigan amallar.
Jadvallar modeldan (`checkfirst`) — runtime kafolati oldin yaratgan bo'lishi mumkin. Mavjud ma'lumot o'zgarmaydi.

Revision ID: ac2a8b9c0d1e
Revises: ab1f7a8b9c0d
"""
from alembic import op

revision = "ac2a8b9c0d1e"
down_revision = "ab1f7a8b9c0d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    import apps  # noqa: F401 — hamma modellar metadata'da
    from apps.ai_chat.models import AiAction, AiChat, AiMessage, AiProvider
    for model in (AiProvider, AiChat, AiMessage, AiAction):
        model.__table__.create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    for name in ("ai_chat_actions", "ai_chat_messages", "ai_chats", "ai_providers"):
        op.execute(f'DROP TABLE IF EXISTS "{name}"')
