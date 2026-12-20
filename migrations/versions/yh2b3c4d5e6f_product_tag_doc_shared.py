"""Nasiya tovar tamg'alari: `doc_id` bir hujjatda bir nechta tamg'aga umumiy bo'lsin.

Avvalgi qoida `doc_id` ni faol yozuvlar orasida yagona qilib qo'ygan edi, lekin 1C bitta
hujjat (`doc_id`) ichida bir nechta tamg'a yuboradi. Partial UNIQUE indeks oddiy indeksga
almashtiriladi — qidiruv/filtr tezligi saqlanadi, to'qnashuv endi xato emas.

Revision ID: yh2b3c4d5e6f
Revises: xg1a2b3c4d5e
"""
from alembic import op

revision = "yh2b3c4d5e6f"
down_revision = "xg1a2b3c4d5e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute('DROP INDEX IF EXISTS "uq_nasiya_product_tags_doc_id"')
    op.execute('''
        DO $$
        BEGIN
            IF to_regclass('public.nasiya_product_tags') IS NOT NULL THEN
                EXECUTE 'CREATE INDEX IF NOT EXISTS "ix_nasiya_product_tags_doc_id" '
                        'ON "nasiya_product_tags" ("doc_id") '
                        'WHERE doc_id IS NOT NULL AND deleted_at IS NULL';
            END IF;
        END $$;
    ''')


def downgrade() -> None:
    op.execute('DROP INDEX IF EXISTS "ix_nasiya_product_tags_doc_id"')
    op.execute('''
        DO $$
        BEGIN
            IF to_regclass('public.nasiya_product_tags') IS NOT NULL THEN
                EXECUTE 'CREATE UNIQUE INDEX IF NOT EXISTS "uq_nasiya_product_tags_doc_id" '
                        'ON "nasiya_product_tags" ("doc_id") '
                        'WHERE doc_id IS NOT NULL AND deleted_at IS NULL';
            END IF;
        END $$;
    ''')
