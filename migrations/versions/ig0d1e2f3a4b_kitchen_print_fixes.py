"""Oshxona chop: agent tokenining oldingi nusxasi (renew grace).

`kitchen_print_agents.prev_token_hash` / `prev_token_expires_at` — `POST /print/agents/{id}/renew`
javobi yo'lda yo'qolsa eski token qisqa muddat (10 daqiqa) yana ishlaydi; bir xil `Idempotency-Key`
bilan takror so'rov o'sha yangi tokenni qaytaradi.

Revision ID: ig0d1e2f3a4b
Revises: hf9c0d1e2f3a
"""
from alembic import op

revision = "ig0d1e2f3a4b"
down_revision = "hf9c0d1e2f3a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE kitchen_print_agents ADD COLUMN IF NOT EXISTS prev_token_hash VARCHAR(64)")
    op.execute("ALTER TABLE kitchen_print_agents ADD COLUMN IF NOT EXISTS prev_token_expires_at TIMESTAMPTZ")
    op.execute("CREATE INDEX IF NOT EXISTS ix_kitchen_print_agents_prev_token_hash ON kitchen_print_agents(prev_token_hash)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_kitchen_print_agents_prev_token_hash")
    op.execute("ALTER TABLE kitchen_print_agents DROP COLUMN IF EXISTS prev_token_expires_at")
    op.execute("ALTER TABLE kitchen_print_agents DROP COLUMN IF EXISTS prev_token_hash")
