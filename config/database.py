"""Ma'lumotlar bazasi qatlami — multi-tenant (har kompaniyaga alohida baza).

Tafsilot: config/tenancy.py. Bu modul eski nomlarni saqlaydi, shunda
ilovaning qolgan qismi o'zgarishsiz ishlaydi:

- `get_async_session()` — FastAPI dependency: JORIY TENANT bazasining
  sessiyasi (tenant so'rov tokenidan TenantMiddleware orqali aniqlanadi;
  tokensiz so'rovlar standart tenantga tushadi);
- `async_session_maker()` — xuddi shu, dependency'siz joylar uchun
  (worker, websocket, fon vazifalar): joriy tenant sessiyasini qaytaradi;
- `engine` — eski /admin (sqladmin) uchun standart tenant engine'i;
- `create_all_tables()` — startup: markaziy sxema + har tenant bazasi
  (yaratish, Alembic `upgrade head`, indekslar, kompaniya qatori).
"""
import os
from collections.abc import AsyncGenerator

from dotenv import load_dotenv
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from config.timezone import TZ_CONNECT_ARGS

from config import tenancy
from config.first_run import ensure_first_run

load_dotenv()

# Markaziy (control) baza manzili — eski nom saqlangan
DATABASE_URL = tenancy.CONTROL_DATABASE_URL

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Katta hajm uchun indekslar. create_all mavjud jadvalga yangi indeks
# qo'shmaydi, shuning uchun har tenant bazasida idempotent ta'minlanadi.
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
    # GPS tarixi, ish sessiyalari, bildirishnomalar — faqat o'sadigan jadvallar:
    # foydalanuvchi/kompaniya + vaqt bo'yicha o'qish indekssiz to'liq skan edi
    "CREATE INDEX IF NOT EXISTS ix_locations_user_created ON locations (user_id, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_working_sessions_user_session ON working_sessions (user_id, session)",
    "CREATE INDEX IF NOT EXISTS ix_notifications_company_created ON notifications (company_id, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_notifications_user1c_created ON notifications (user_1c_id, created_at)",
]


def _no_tenant_error() -> HTTPException:
    return HTTPException(
        status_code=503,
        detail="Kompaniya (tenant) aniqlanmadi: token yo'q va standart tenant sozlanmagan. "
               "Avval markaziy bazada kompaniya yarating (admin panel → Kompaniyalar).",
    )


async def get_async_session() -> AsyncGenerator[AsyncSession, None]:
    """Joriy tenant bazasining sessiyasi (TenantMiddleware belgilagan)."""
    tid = tenancy.effective_tenant_id()
    if tid is None:
        raise _no_tenant_error()
    if tid not in tenancy.cached_tenants():
        t = await tenancy.get_tenant(tid)
        if t is None:
            raise HTTPException(status_code=404, detail=f"Kompaniya (tenant) {tid} topilmadi")
    try:
        maker = tenancy.tenant_session_maker_sync(tid)
        await tenancy.ensure_tenant_runtime(tid)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    async with maker() as session:
        yield session


async def get_control_session() -> AsyncGenerator[AsyncSession, None]:
    """MARKAZIY bazaning sessiyasi — hamma kompaniya uchun umumiy
    ma'lumotlar (desktop relizlari). Tenantga bog'liq emas."""
    async with tenancy.control_session() as session:
        yield session


class _TenantSessionMaker:
    """`async_session_maker()` — dependency'siz kodlar uchun joriy tenant sessiyasi.
    `async with async_session_maker() as session:` avvalgidek ishlaydi."""

    def __call__(self, **kwargs) -> AsyncSession:
        tid = tenancy.effective_tenant_id()
        if tid is None:
            raise RuntimeError("Kompaniya (tenant) aniqlanmadi — tenant_session(tid) ishlating")
        return tenancy.tenant_session_maker_sync(tid)(**kwargs)


async_session_maker = _TenantSessionMaker()


def _default_engine_url() -> str:
    tid = tenancy.DEFAULT_TENANT_ID or 1
    return tenancy.url_with_database(tenancy.CONTROL_DATABASE_URL, tenancy.tenant_db_name(tid))


# Eski /admin (sqladmin) uchun: standart tenant engine'i. Import paytida
# tenantlar hali o'qilmagan, shuning uchun taxminiy URL bilan yaratiladi;
# startup'da `bind_default_engine()` haqiqiy standart tenantga almashtiradi.
engine: AsyncEngine = create_async_engine(_default_engine_url(), pool_size=2, max_overflow=4, pool_pre_ping=True,
                                          connect_args=TZ_CONNECT_ARGS)


def bind_default_engine(admin_obj=None) -> None:
    """sqladmin va `engine` ni haqiqiy standart tenant bazasiga bog'laydi."""
    global engine
    tid = tenancy.effective_tenant_id()
    if tid is None:
        return
    try:
        new_engine = tenancy.tenant_engine_sync(tid)
    except LookupError:
        return
    engine = new_engine
    if admin_obj is not None:
        admin_obj.engine = new_engine
        for view in getattr(admin_obj, "_views", []):
            if hasattr(view, "engine"):
                view.engine = new_engine
        # sqladmin sessionmaker ham engine'ga bog'langan
        if hasattr(admin_obj, "session_maker"):
            try:
                admin_obj.session_maker = async_sessionmaker(new_engine, expire_on_commit=False, class_=AsyncSession)
            except Exception:
                pass


async def ensure_scale_indexes(target: AsyncEngine | None = None):
    eng = target or engine
    for stmt in SCALE_INDEXES:
        try:
            async with eng.begin() as conn:
                await conn.execute(text("SET LOCAL statement_timeout = 0"))
                await conn.execute(text(stmt))
        except Exception as e:
            print(f"[!] Index ensure skipped ({stmt.split(' ')[5]}): {e}")


def _alembic_config():
    from alembic.config import Config

    cfg = Config(os.path.join(PROJECT_ROOT, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(PROJECT_ROOT, "migrations"))
    return cfg


async def create_all_tables():
    """Startup: markaziy sxema + HAR tenant bazasi (yaratish, migratsiya, indekslar)."""
    # Markaziy jadvallar create_all ga kirishi uchun modellar import bo'lgan bo'lsin
    from apps.desktop_update.models import DesktopAppVersion  # noqa: F401
    from apps.desktop_update.migrate import copy_tenant_versions_to_control

    tenants = await tenancy.prepare_all_tenants(SCALE_INDEXES)
    tenants = await ensure_first_run(tenants, SCALE_INDEXES)
    active = [t for t in tenants if t.status == "active"]
    try:
        await copy_tenant_versions_to_control(active)
    except Exception as e:  # noqa: BLE001 — ko'chirish startup'ni to'xtatmasin
        print(f"[!] desktop relizlarini markaziyga ko'chirish o'tkazib yuborildi: {e}")
    if not active:
        print("[!] Hech qanday tenant yo'q — admin panelda kompaniya yarating "
              "(yoki scripts/migrate_to_tenants.py bilan eski bazadan ko'chiring)")
    bind_default_engine()
    # Standart tenant (sqladmin / `engine` yo'li) uchun runtime kafolati —
    # startning o'zida, birorta so'rov kelishini kutmasdan.
    try:
        if tenancy.DEFAULT_TENANT_ID:
            await tenancy.ensure_tenant_runtime(tenancy.DEFAULT_TENANT_ID)
    except Exception as e:  # noqa: BLE001 — startup'ni to'xtatmasin
        print(f"[!] standart tenant runtime tekshiruvi: {e}")
    return tenants


async def check_db_alive() -> bool:
    try:
        async with tenancy.control_engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


async def dispose_engine():
    await tenancy.dispose_all()
