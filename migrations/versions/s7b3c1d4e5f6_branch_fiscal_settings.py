"""Filialga fiskal modul sozlamalari (branches.fiscal_*).

E-POS Communicator kassa kompyuterida turadi; unga yuboriladigan doimiy
ma'lumot — manzil (base_url), port, kompaniya nomi, INN va manzil — filialga
biriktiriladi va kassa dasturi profil so'rovi bilan oladi. Hech narsa
o'chirilmaydi, barcha ustunlar bo'sh bo'lishi mumkin.

Revision ID: s7b3c1d4e5f6
Revises: r6a2b0c3d4e5
"""
from alembic import op
import sqlalchemy as sa

revision = "s7b3c1d4e5f6"
down_revision = "r6a2b0c3d4e5"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("fiscal_base_url", sa.String(255)),
    ("fiscal_port", sa.String(10)),
    ("fiscal_company_name", sa.String(255)),
    ("fiscal_inn", sa.String(20)),
    ("fiscal_address", sa.String(500)),
)


def upgrade() -> None:
    for name, type_ in _COLUMNS:
        op.add_column("branches", sa.Column(name, type_, nullable=True))


def downgrade() -> None:
    for name, _type in reversed(_COLUMNS):
        op.drop_column("branches", name)
