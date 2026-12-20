"""sync_logs jadvaliga company_id (kompaniya izolyatsiyasi uchun)

Revision ID: 7c4d1e9ab2f3
Revises: 2f6b49a41d09
Create Date: 2026-08-29

Qo'shimcha nullable ustun — mavjud ma'lumotga tegilmaydi, eski yozuvlar
company_id=NULL (umumiy) bo'lib qoladi.
"""
import sqlalchemy as sa
from alembic import op

revision = "7c4d1e9ab2f3"
down_revision = "2f6b49a41d09"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sync_logs",
        sa.Column("company_id", sa.Integer(), nullable=True),
    )
    op.create_foreign_key(
        "fk_sync_logs_company_id",
        "sync_logs",
        "companies",
        ["company_id"],
        ["id"],
    )
    op.create_index("ix_sync_logs_company_id", "sync_logs", ["company_id"])


def downgrade() -> None:
    op.drop_index("ix_sync_logs_company_id", table_name="sync_logs")
    op.drop_constraint("fk_sync_logs_company_id", "sync_logs", type_="foreignkey")
    op.drop_column("sync_logs", "company_id")
