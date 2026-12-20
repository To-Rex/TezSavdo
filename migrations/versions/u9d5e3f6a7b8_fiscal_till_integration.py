"""Kassa fiskal integratsiyasi (E-POS Communicator).

- products.package_code — fiskal chekdagi o'ram/o'lchov birligi kodi (IKPU ga bog'liq).
- fiscal_receipts: fiskal modul javobi to'liq — terminal, chek raqami, fiskal belgi, vaqt.
- sale_returns: qaytarish chekining fiskal natijasi.
Hech narsa o'chirilmaydi, barcha ustunlar bo'sh bo'lishi mumkin.

Revision ID: u9d5e3f6a7b8
Revises: t8c4d2e5f6a7
"""
from alembic import op
import sqlalchemy as sa

revision = "u9d5e3f6a7b8"
down_revision = "t8c4d2e5f6a7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("products", sa.Column("package_code", sa.String(20), nullable=True))
    for name, type_ in (("terminal_id", sa.String(50)), ("receipt_seq", sa.String(50)),
                        ("fiscal_sign", sa.String(50)), ("fiscal_time", sa.String(20))):
        op.add_column("fiscal_receipts", sa.Column(name, type_, nullable=True))
    op.add_column("sale_returns", sa.Column("fiscal_status", sa.String(20), nullable=False, server_default="NOT_REQUIRED"))
    for name, type_ in (("fiscal_number", sa.String(200)), ("terminal_id", sa.String(50)),
                        ("fiscal_sign", sa.String(50)), ("fiscal_time", sa.String(20)),
                        ("qr_code", sa.Text()), ("fiscal_response", sa.Text())):
        op.add_column("sale_returns", sa.Column(name, type_, nullable=True))


def downgrade() -> None:
    for name in ("fiscal_response", "qr_code", "fiscal_time", "fiscal_sign", "terminal_id", "fiscal_number", "fiscal_status"):
        op.drop_column("sale_returns", name)
    for name in ("fiscal_time", "fiscal_sign", "receipt_seq", "terminal_id"):
        op.drop_column("fiscal_receipts", name)
    op.drop_column("products", "package_code")
