"""Yuz terminali: ko'prik boshqa kompaniyaga o'tkazilayotgan terminal belgisi — `fitness_terminals.leaving_at`.

Egasining talabi (2026-12-04): terminalni boshqa kompaniya yoki filialga qiyinchiliksiz o'tkazish. O'tkazishda avval
shu kompaniya odamlari qurilmadan o'chiriladi (`apps/fitness/bridge_move.py`); belgi turgan terminalga yangi odam
yozilmaydi. Bo'sh — oddiy terminal (hamma joyda avvalgidek). Idempotent.

Revision ID: fp3e4f5a6b7c
Revises: fo2d3e4f5a6b
"""
from alembic import op
import sqlalchemy as sa

revision = "fp3e4f5a6b7c"
down_revision = "fo2d3e4f5a6b"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    cols = {c["name"] for c in sa.inspect(bind).get_columns("fitness_terminals")}
    if "leaving_at" not in cols:
        op.add_column("fitness_terminals", sa.Column("leaving_at", sa.DateTime(), nullable=True))


def downgrade():
    op.drop_column("fitness_terminals", "leaving_at")
