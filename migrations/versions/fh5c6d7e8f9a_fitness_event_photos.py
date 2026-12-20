"""Yuz terminali hodisasi surati: `fitness_terminal_events.photo_key` (yopiq MinIO kaliti).

Egasining talabi (2026-12-03): saytda notanishlar va (sozlamaga qarab) barcha o'tishlarning surati ko'rinsin —
`apps/fitness/event_photos.py`. Ustun standart NULL; magazin va oshxonada jadval bo'sh turadi.

Idempotent: runtime kafolati (`config/tenancy.py` RUNTIME_COLUMNS) oldin qo'shgan bo'lishi mumkin.

Revision ID: fh5c6d7e8f9a
Revises: fg4b5c6d7e8f
"""
from alembic import op
import sqlalchemy as sa

revision = "fh5c6d7e8f9a"
down_revision = "fg4b5c6d7e8f"
branch_labels = None
depends_on = None


def _has_column(bind, table: str, column: str) -> bool:
    inspector = sa.inspect(bind)
    if not inspector.has_table(table):
        return True                       # jadval yo'q — qo'shadigan joy ham yo'q (runtime yaratadi)
    return column in {c["name"] for c in inspector.get_columns(table)}


def upgrade() -> None:
    bind = op.get_bind()
    if not _has_column(bind, "fitness_terminal_events", "photo_key"):
        op.add_column("fitness_terminal_events", sa.Column("photo_key", sa.String(300), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("fitness_terminal_events") and \
            "photo_key" in {c["name"] for c in inspector.get_columns("fitness_terminal_events")}:
        op.drop_column("fitness_terminal_events", "photo_key")
