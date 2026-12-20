"""Ovoz egasi izi: `user_voiceprints` (speaker verification).

Revision ID: kj3a4b5c6d7e
Revises: ji2f3a4b5c6d
"""
from alembic import op

revision = "kj3a4b5c6d7e"
down_revision = "ji2f3a4b5c6d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    import apps  # noqa: F401 — hamma modellar metadata'da
    from apps.voice_control.models import UserVoiceprint

    UserVoiceprint.__table__.create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    op.execute('DROP TABLE IF EXISTS "user_voiceprints"')
