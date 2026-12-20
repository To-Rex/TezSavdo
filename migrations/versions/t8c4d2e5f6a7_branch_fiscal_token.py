"""Filialga fiskal modul tokeni (branches.fiscal_token).

E-POS Communicator har so'rovda `token` kutadi. Qolgan fiskal sozlamalar bilan
birga filialda turadi va kassa dasturi profil so'rovida oladi.

Revision ID: t8c4d2e5f6a7
Revises: s7b3c1d4e5f6
"""
from alembic import op
import sqlalchemy as sa

revision = "t8c4d2e5f6a7"
down_revision = "s7b3c1d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("branches", sa.Column("fiscal_token", sa.String(100), nullable=True))


def downgrade() -> None:
    op.drop_column("branches", "fiscal_token")
