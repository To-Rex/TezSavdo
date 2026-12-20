"""desktop_app_versions endi faqat markaziy (control) bazada — tenant bazasidan olib tashlash

Revision ID: e3f9a7b8c0d1
Revises: d2e8f4a6b7c9
Create Date: 2026-09-14

Faqat BO'SH jadval tushiriladi. Yozuvlari bor jadvalni startup'dagi ko'chirish
(apps/desktop_update/migrate.py) avval markaziyga nusxalaydi, har yozuv
markaziyda borligini tekshiradi va shundan keyingina o'zi tushiradi — shu
tartib hech qanday reliz yozuvi yo'qolmasligini kafolatlaydi.
"""
from alembic import op
from sqlalchemy import text

revision = "e3f9a7b8c0d1"
down_revision = "d2e8f4a6b7c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    exists = conn.execute(text(
        "SELECT 1 FROM information_schema.tables "
        "WHERE table_schema='public' AND table_name='desktop_app_versions'")).first()
    if not exists:
        return
    rows = conn.execute(text("SELECT count(*) FROM desktop_app_versions")).scalar()
    if rows == 0:
        op.execute("DROP TABLE desktop_app_versions")


def downgrade() -> None:
    # Ro'yxat markaziy bazada yashaydi; tenant jadvalini qayta yaratish shart emas.
    pass
