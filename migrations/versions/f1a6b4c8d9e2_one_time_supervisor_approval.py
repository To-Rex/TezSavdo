"""Bir martalik rahbar tasdig'i: kassa tasdiqni aniq amal uchun so'raydi va u bir marta ishlaydi —
ishlatilgan grantlar `supervisor_grant_uses` da (kim, qachon, qaysi amal, nima uchun). Oddiy kassirning
qaytarishi tasdiq bilan: `sale_returns.approved_by` / `approved_by_name` — kim tasdiqlagani. Mavjud
qaytarishlar o'zgarmaydi (bo'sh qoladi).

Revision ID: f1a6b4c8d9e2
Revises: e9f5a3b7c8d1
"""
from alembic import op
import sqlalchemy as sa

revision = "f1a6b4c8d9e2"
down_revision = "e9f5a3b7c8d1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "supervisor_grant_uses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("jti", sa.String(64), nullable=False),
        sa.Column("action", sa.String(30), nullable=False, server_default=""),
        sa.Column("approver_id", sa.Integer(), nullable=True),
        sa.Column("approver_name", sa.String(150), nullable=True),
        sa.Column("cashier_id", sa.Integer(), nullable=True),
        sa.Column("used_for", sa.String(150), nullable=True),
        sa.UniqueConstraint("jti", name="supervisor_grant_uses_jti_key"),
    )
    op.create_index("ix_supervisor_grant_uses_cashier_id", "supervisor_grant_uses", ["cashier_id"])
    op.add_column("sale_returns", sa.Column("approved_by", sa.Integer(), nullable=True))
    op.add_column("sale_returns", sa.Column("approved_by_name", sa.String(150), nullable=True))


def downgrade() -> None:
    op.drop_column("sale_returns", "approved_by_name")
    op.drop_column("sale_returns", "approved_by")
    op.drop_index("ix_supervisor_grant_uses_cashier_id", table_name="supervisor_grant_uses")
    op.drop_table("supervisor_grant_uses")
