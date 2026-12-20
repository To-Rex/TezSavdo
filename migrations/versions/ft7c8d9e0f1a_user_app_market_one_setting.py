"""App Store / Play Market — BITTA sozlama (`users.app_market`)

Egasining aniqlashtirishi (2026-12-09): «App Store va Play Market 2 ta sozlama emas balki 1 ta
sozlama bo'lishi kerak». Avvalgi migratsiya (`fs6b7c8d9e0f`) ikkita ustun qo'shgan edi; endi
ularning o'rniga bitta `app_market`.

Eski ustunlar (`appstore`, `playmarket`) BAZADA QOLADI — hech narsa o'chirilmaydi (loyihaning
qoidasi). Qiymat ko'chiriladi: ikkalasidan biri yoqilgan bo'lsa — `app_market = TRUE`.

Revision ID: ft7c8d9e0f1a
Revises: fs6b7c8d9e0f
"""
from alembic import op
import sqlalchemy as sa

revision = "ft7c8d9e0f1a"
down_revision = "fs6b7c8d9e0f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # `IF NOT EXISTS` — `RUNTIME_COLUMNS` ham qo'shadi (runtime yaratilgan bazada ustun bor bo'lishi mumkin)
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS app_market BOOLEAN NOT NULL DEFAULT FALSE")
    # Eski ikkita belgi yoqilgan bo'lsa — yangi sozlama ham yoqiladi (ma'lumot yo'qolmasin).
    # Ustunlar mavjud bo'lmasa (yangi baza, `fs6b7c8d9e0f` hali ishlamagan) — jim o'tadi.
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM information_schema.columns
                       WHERE table_name = 'users' AND column_name = 'appstore') THEN
                EXECUTE 'UPDATE users SET app_market = TRUE WHERE app_market = FALSE
                         AND (COALESCE(appstore, FALSE) OR COALESCE(playmarket, FALSE))';
            END IF;
        END $$;
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS app_market")
