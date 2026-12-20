"""`users.app_market` — NULL qiymatlarni yopish va NOT NULL'ni mustahkamlash.

Muammo (2026-12-14): ba'zi tenant bazada ustun runtime yo'li bilan (yoki eski
`ADD COLUMN IF NOT EXISTS` skriptidan oldin) nullable ochilgan va qatorda `NULL`
qolgan. `/api/v1/authentication/profile` javobi `app_market: bool` kutgani uchun
`ResponseValidationError` (500) berardi. Kodda himoya ham bor
(`UserResponse` validatori `None → False`), lekin baza ham bir xil bo'lishi shart.

Revision ID: gc6f7a8b9c0d
Revises: gb5e6f7a8b9c
"""
from alembic import op

revision = "gc6f7a8b9c0d"
down_revision = "gb5e6f7a8b9c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM information_schema.columns
                       WHERE table_name = 'users' AND column_name = 'app_market') THEN
                UPDATE users SET app_market = FALSE WHERE app_market IS NULL;
                ALTER TABLE users ALTER COLUMN app_market SET DEFAULT FALSE;
                ALTER TABLE users ALTER COLUMN app_market SET NOT NULL;
            END IF;
        END $$;
    """)


def downgrade() -> None:
    # Ma'lumot tuzatildi; orqaga qaytarishda NOT NULL'ni bo'shatish shart emas.
    pass
