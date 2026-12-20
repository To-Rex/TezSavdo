"""Sotuvni o'chirish: `sales.removed_at` / `removed_by` / `remove_reason`.

Egasining talabi (2026-12-08): sotuvni o'chirish imkoni — stornodan alohida amal. O'chirilgan sotuv bazada qoladi
(holati `CANCELLED`, tovar omborga qaytgan), ro'yxatda «O'chirilgan» bo'lib ko'rinadi: qachon, kim, nega. Bo'sh —
o'chirilmagan sotuv (hamma joyda avvalgidek). Idempotent.

Revision ID: fq4f5a6b7c8d
Revises: fp3e4f5a6b7c
"""
from alembic import op
import sqlalchemy as sa

revision = "fq4f5a6b7c8d"
down_revision = "fp3e4f5a6b7c"
branch_labels = None
depends_on = None

COLUMNS = (("removed_at", sa.DateTime()), ("removed_by", sa.String(100)), ("remove_reason", sa.String(500)))


def upgrade():
    have = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("sales")}
    for name, kind in COLUMNS:
        if name not in have:
            op.add_column("sales", sa.Column(name, kind, nullable=True))


def downgrade():
    for name, _kind in COLUMNS:
        op.drop_column("sales", name)
