"""Kassaning E-POS (fiskal modul) bilan muammolari: `fiscal_events` (`apps/fiscal/problems.py`).

Kassa o'z fiskal jurnalidagi muammoli yozuvlarni fonda yuboradi (`POST /fiscal/events`); admin panelda «Fiskal cheklar →
E-POS muammolari». Mavjud ma'lumotga tegilmaydi. Aloqa holati (`fiscal_links`) markaziy bazada — u yerda Alembic yo'q
(`ensure_control_schema`). Idempotent: runtime kafolati (`_runtime_tables`) oldin yaratgan bo'lishi mumkin.

Revision ID: as8e4f5a6b7c
Revises: ar7d3e4f5a6b
"""
from alembic import op

revision = "as8e4f5a6b7c"
down_revision = "ar7d3e4f5a6b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    import apps  # noqa: F401 — hamma modellar metadata'da
    from apps.fiscal.models import FiscalEvent
    FiscalEvent.__table__.create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    op.execute('DROP TABLE IF EXISTS "fiscal_events"')
