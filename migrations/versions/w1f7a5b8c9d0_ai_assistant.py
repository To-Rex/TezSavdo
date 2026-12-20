"""Admin API hujjat sahifasidagi AI yordamchi (Gemini, faqat o'qiydi).

- companies.ai_api_key / ai_model — kompaniyaning Gemini kaliti va modeli (bo'sh = server muhiti).
- ai_audit — har savol: kim, nima so'radi, qaysi SQL'lar o'qildi, natija (tekshiruv izi).
Hech narsa o'chirilmaydi.

Revision ID: w1f7a5b8c9d0
Revises: v0e6f4a7b8c9
"""
from alembic import op
import sqlalchemy as sa

revision = "w1f7a5b8c9d0"
down_revision = "v0e6f4a7b8c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("companies", sa.Column("ai_api_key", sa.String(), nullable=False, server_default=""))
    op.add_column("companies", sa.Column("ai_model", sa.String(80), nullable=False, server_default=""))
    op.create_table(
        "ai_audit",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("username", sa.String(150), nullable=True),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("sql_queries", sa.Text(), nullable=True),
        sa.Column("steps", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("ok", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("error", sa.String(500), nullable=True),
        sa.Column("model", sa.String(80), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_ai_audit_created_at", "ai_audit", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_ai_audit_created_at", table_name="ai_audit")
    op.drop_table("ai_audit")
    op.drop_column("companies", "ai_model")
    op.drop_column("companies", "ai_api_key")
