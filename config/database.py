import os
from collections.abc import AsyncGenerator

from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

load_dotenv()


def _asyncpg_url(url: str) -> str:
    # Hosting panellari postgresql:// yoki postgres:// beradi; async engine drayverni talab qiladi
    scheme, sep, rest = url.partition("://")
    return f"postgresql+asyncpg://{rest}" if sep and scheme in ("postgres", "postgresql") else url


DATABASE_URL = _asyncpg_url(os.getenv("DATABASE_URL", "")) or "postgresql+asyncpg://localhost:5432/postgres"
if os.getenv("DATABASE_URL"):
    os.environ["DATABASE_URL"] = DATABASE_URL  # migrations/env.py va /setup shu env'dan o'qiydi

# PostgreSQL mijoz asboblari (pg_dump/pg_restore) endi bu yerda o'rnatilmaydi:
# ilgari import paytida `apt install` ishlab, har konteyner starti sekin
# mirror'larni 10–20 daqiqa kutar edi. HOZIRCHA ular umuman o'rnatilmaydi
# (build ham, runtime ham) — faqat zaxira nusxa uchun kerak, ilova ularsiz
# to'liq ishlaydi. Qidiruv va ixtiyoriy o'rnatish: apps/database_backup/pg_tools.py,
# yoqish tartibi: docs/DEPLOY.md. Startup hech narsani kutmaydi.


engine = create_async_engine(DATABASE_URL, pool_size=10, max_overflow=20,
                             pool_pre_ping=True, pool_recycle=3600)
async_session_maker = async_sessionmaker(
    engine, expire_on_commit=False, class_=AsyncSession)


async def get_async_session() -> AsyncGenerator[AsyncSession, None]:
    async with async_session_maker() as session:
        yield session


# Katta hajm uchun indekslar. create_all mavjud jadvalga yangi indeks
# qo'shmaydi, shuning uchun startupda idempotent ravishda ta'minlanadi.
# Nomlar model __table_args__ dagi Index nomlari bilan bir xil — dublikat
# yaratilmaydi. Ma'lumotlarga tegilmaydi.
SCALE_INDEXES = [
    "CREATE INDEX IF NOT EXISTS ix_sales_branch_created ON sales (branch_id, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_sales_created ON sales (created_at)",
    "CREATE INDEX IF NOT EXISTS ix_sale_items_created_brin ON sale_items USING brin (created_at)",
    "CREATE INDEX IF NOT EXISTS ix_stock_movements_product_created ON stock_movements (product_id, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_stock_movements_warehouse_created ON stock_movements (warehouse_id, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_stock_movements_created_brin ON stock_movements USING brin (created_at)",
    "CREATE INDEX IF NOT EXISTS ix_customer_transactions_customer_created ON customer_transactions (customer_id, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_sync_queue_active ON sync_queue (status, id) WHERE status IN ('PENDING', 'PROCESSING')",
    "CREATE INDEX IF NOT EXISTS ix_sync_logs_direction_created ON sync_logs (direction, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_sync_logs_created_brin ON sync_logs USING brin (created_at)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_price_product_company ON prices (product_id, company_id) WHERE branch_id IS NULL AND company_id IS NOT NULL",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_price_product_global ON prices (product_id) WHERE branch_id IS NULL AND company_id IS NULL",
]


async def ensure_scale_indexes():
    for stmt in SCALE_INDEXES:
        try:
            async with engine.begin() as conn:
                await conn.execute(text(stmt))
        except Exception as e:
            print(f"[!] Index ensure skipped ({stmt.split(' ')[5]}): {e}")


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _alembic_config():
    from alembic.config import Config

    cfg = Config(os.path.join(PROJECT_ROOT, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(PROJECT_ROOT, "migrations"))
    return cfg


async def _table_exists(table_name: str) -> bool:
    async with engine.connect() as conn:
        result = await conn.execute(
            text(
                "SELECT 1 FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_name = :t"
            ),
            {"t": table_name},
        )
        return result.first() is not None


async def create_all_tables():
    """Sxemani Alembic migratsiyalari orqali boshqaradi.

    - Yangi (bo'sh) baza: `alembic upgrade head` butun sxemani yaratadi.
    - Alembic'dan OLDINGI mavjud baza (jadvallar bor, alembic_version yo'q):
      yetishmagan jadvallar bir marta create_all bilan to'ldiriladi va joriy
      holat baseline sifatida muhrlanadi (`stamp head`) — ma'lumotga tegilmaydi.
    - Keyingi barcha ishga tushishlar: faqat `upgrade head` (yangi
      migratsiyalar bo'lsa qo'llanadi, bo'lmasa no-op).
    """
    import asyncio as _asyncio

    from alembic import command

    has_core = await _table_exists("users")
    has_version = await _table_exists("alembic_version")

    if has_core and not has_version:
        from apps.base.models import Base

        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await ensure_scale_indexes()
        await _asyncio.to_thread(command.stamp, _alembic_config(), "head")
        print("[+] Alembic: legacy baza baseline sifatida muhrlandi (stamp head)")
    else:
        # command.* env.py ichida asyncio.run chaqiradi — ishlayotgan loop
        # ichida to'g'ridan-to'g'ri bo'lmaydi, shuning uchun alohida thread'da
        await _asyncio.to_thread(command.upgrade, _alembic_config(), "head")
        await ensure_scale_indexes()


async def check_db_alive() -> bool:
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


async def dispose_engine():
    await engine.dispose()
