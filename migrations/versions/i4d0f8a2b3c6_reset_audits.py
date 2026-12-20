"""Tozalash auditi (`reset_audits`): har resetda o'chirilayotgan sotuvlarning
external_id'lari va preview hisob-kitoblari JSONB da saqlanadi. Jadval hech
qanday resetda o'chirilmaydi — «bu sotuv qayerda yo'qoldi?» degan savolga
javob beradi. Oddiy so'rovlarga ta'sir yo'q: yozuv faqat reset paytida.

Revision ID: i4d0f8a2b3c6
Revises: h3c9e7f1a2b5
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "i4d0f8a2b3c6"
down_revision = "h3c9e7f1a2b5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "reset_audits",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("kind", sa.String(length=30), nullable=False),
        sa.Column("scope", sa.String(length=300), nullable=False, server_default=""),
        sa.Column("branch_id", sa.Integer(), nullable=True),
        sa.Column("branch_name", sa.String(length=200), nullable=True),
        sa.Column("actor", sa.String(length=100), nullable=True),
        sa.Column("counts", postgresql.JSONB(astext_type=sa.Text()), nullable=False,
                  server_default=sa.text("'{}'::jsonb")),
        sa.Column("sales", postgresql.JSONB(astext_type=sa.Text()), nullable=False,
                  server_default=sa.text("'[]'::jsonb")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_reset_audits_kind", "reset_audits", ["kind"])
    op.create_index("ix_reset_audits_branch_id", "reset_audits", ["branch_id"])
    op.create_index("ix_reset_audits_actor", "reset_audits", ["actor"])


def downgrade() -> None:
    op.drop_index("ix_reset_audits_actor", table_name="reset_audits")
    op.drop_index("ix_reset_audits_branch_id", table_name="reset_audits")
    op.drop_index("ix_reset_audits_kind", table_name="reset_audits")
    op.drop_table("reset_audits")
