"""Deploy: DeepSeek V4.1 Flash 1017 -> 1214 (2026-12-17).

Eski `deepseek-ai/deepseek-v4.1-flash-1017` modeli barcha tenant bazalarida (provayder sozlamalari, modellar
ro'yxati, mavjud suhbatlar/xabarlar, sarf va rejali topshiriqlar) yangi `deepseek-ai/deepseek-v4.1-flash-1214`
ga almashtiriladi — eski suhbatlar ham yangi model bilan davom etadi, jami funksiyalar saqlanadi.
Markaziy `ai_shared_providers` `ensure_control_schema` da yangilanadi (control DBda Alembic yo'q).

Revision ID: jh1e2f3a4b5c
Revises: ig0d1e2f3a4b
"""
from alembic import op

revision = "jh1e2f3a4b5c"
down_revision = "ig0d1e2f3a4b"
branch_labels = None
depends_on = None

OLD = "deepseek-ai/deepseek-v4.1-flash-1017"
NEW = "deepseek-ai/deepseek-v4.1-flash-1214"


def upgrade() -> None:
    op.execute(
        f"UPDATE ai_providers SET model = '{NEW}' WHERE model = '{OLD}'"
    )
    op.execute(
        f"UPDATE ai_providers SET models = replace(models::text, '{OLD}', '{NEW}')::jsonb "
        f"WHERE models IS NOT NULL AND models::text LIKE '%{OLD}%'"
    )
    for table in ("ai_chats", "ai_chat_messages", "ai_usage", "ai_schedules"):
        op.execute(f"UPDATE {table} SET model = '{NEW}' WHERE model = '{OLD}'")


def downgrade() -> None:
    for table in ("ai_chats", "ai_chat_messages", "ai_usage", "ai_schedules"):
        op.execute(f"UPDATE {table} SET model = '{OLD}' WHERE model = '{NEW}'")
    op.execute(
        f"UPDATE ai_providers SET models = replace(models::text, '{NEW}', '{OLD}')::jsonb "
        f"WHERE models IS NOT NULL AND models::text LIKE '%{NEW}%'"
    )
    op.execute(f"UPDATE ai_providers SET model = '{OLD}' WHERE model = '{NEW}'")
