"""AI chat kengaytmalari: sarf (`ai_usage`), sozlamalar (`ai_settings`), saqlangan so'rovlar (`ai_prompts`), rejali
hisobotlar va kuzatuvlar (`ai_schedules`), biriktirilgan fayllar (`ai_chat_files`) + mavjud jadvallarga ustunlar.

Yangi ustunlar: `ai_providers.price_in/price_out` (1 mln token narxi, ixtiyoriy), `ai_chats.source/schedule_id`
(suhbat rejali hisobotdan tushganmi), `ai_chat_messages.files` (biriktirilgan fayllar). Mavjud ma'lumot o'zgarmaydi;
cheklovlar standart holatda YO'Q. Runtime kafolati (RUNTIME_COLUMNS / `_runtime_tables`) oldin yaratgan bo'lishi mumkin.

Revision ID: ad3b9c0d1e2f
Revises: ac2a8b9c0d1e
"""
from alembic import op

revision = "ad3b9c0d1e2f"
down_revision = "ac2a8b9c0d1e"
branch_labels = None
depends_on = None

COLUMNS = (
    ("ai_providers", "price_in", "NUMERIC(12,4)"),
    ("ai_providers", "price_out", "NUMERIC(12,4)"),
    ("ai_chats", "source", "VARCHAR(12) NOT NULL DEFAULT 'CHAT'"),
    ("ai_chats", "schedule_id", "INTEGER"),
    ("ai_chat_messages", "files", "JSONB"),
)
TABLES = ("ai_usage", "ai_settings", "ai_prompts", "ai_schedules", "ai_chat_files")


def upgrade() -> None:
    for table, column, ddl in COLUMNS:
        op.execute(f'ALTER TABLE "{table}" ADD COLUMN IF NOT EXISTS "{column}" {ddl}')
    import apps  # noqa: F401 — hamma modellar metadata'da
    from apps.ai_chat.models import AiFile, AiPrompt, AiSchedule, AiSetting, AiUsage
    for model in (AiUsage, AiSetting, AiPrompt, AiSchedule, AiFile):
        model.__table__.create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    for name in TABLES:
        op.execute(f'DROP TABLE IF EXISTS "{name}"')
    for table, column, _ in reversed(COLUMNS):
        op.execute(f'ALTER TABLE "{table}" DROP COLUMN IF EXISTS "{column}"')
