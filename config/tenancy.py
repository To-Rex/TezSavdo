"""Multi-tenant: har kompaniyaga alohida PostgreSQL bazasi.

    PostgreSQL (CONTROL_DATABASE_URL serveri)
    ├── MXMarket          ← markaziy (control) baza: tenants, superadminlar,
    │                        login → tenant indeksi, legacy token indeksi
    ├── company_16_db     ← har kompaniyaning O'Z bazasi: to'liq sxema
    ├── company_17_db        (tovarlar, narxlar, omborlar, sotuvlar, mijozlar,
    └── ...                  foydalanuvchilar, 1C navbati ...)

Qoidalar:
- tenant id == kompaniya id. Har tenant bazasida `companies` jadvalida
  faqat o'zining bitta qatori bor (id = tenant id);
- so'rov qaysi bazaga borishi TOKEN dan aniqlanadi: JWT ichida `tid`,
  legacy tokenlar markaziy `token_index` orqali; SUPERADMIN markaziy
  bazada yashaydi va kompaniyani sarlavha/cookie bilan tanlaydi;
- joriy tenant ContextVar da turadi (`current_tenant_id`), FastAPI
  `get_async_session` shu tenantning sessiyasini beradi;
- yangi kompaniya = `create_tenant()`: markaziy yozuv + `CREATE DATABASE`
  + Alembic `upgrade head` + companies qatori. Startup'da hamma tenant
  bazalari migratsiya qilinadi.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from contextlib import asynccontextmanager
from contextvars import ContextVar
from datetime import datetime
from typing import AsyncIterator, NamedTuple, Optional
from urllib.parse import quote, unquote, urlparse, urlunparse

from dotenv import load_dotenv
from sqlalchemy import JSON, Boolean, DateTime, Integer, String, delete, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from config.timezone import TZ_CONNECT_ARGS
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

load_dotenv()

# ---------- sozlamalar ----------
def _control_url() -> str:
    url = os.getenv("CONTROL_DATABASE_URL", "").strip() or os.getenv("DATABASE_URL", "").strip()
    if not url:
        url = "postgresql+asyncpg://localhost:5432/postgres"
    if url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://"):]
    return url


CONTROL_DATABASE_URL = _control_url()
# Tenant bazasining nomi: {id} — kompaniya id si
TENANT_DB_NAME_TEMPLATE = os.getenv("TENANT_DB_NAME_TEMPLATE", "company_{id}_db")
# Tokensiz (ommaviy) so'rovlar va eski /admin uchun standart tenant
DEFAULT_TENANT_ID = int(os.getenv("DEFAULT_TENANT_ID", "0") or 0) or None
# Worker jarayonlari soni (app.py `WEB_CONCURRENCY` ni bolalarga uzatadi). Bir nechta
# jarayonda har tenant pool'i kichikroq — Postgres `max_connections` (odatda 100)
# ga sig'sin: jarayon × tenant × pool.
try:
    WEB_WORKERS = max(1, int(os.getenv("WEB_CONCURRENCY", "1") or 1))
except ValueError:
    WEB_WORKERS = 1
POOL_SIZE = int(os.getenv("TENANT_POOL_SIZE", "5" if WEB_WORKERS <= 1 else "3"))
POOL_OVERFLOW = int(os.getenv("TENANT_POOL_OVERFLOW", "10" if WEB_WORKERS <= 1 else "5"))

_DBNAME_RE = re.compile(r"^[A-Za-z0-9_]{1,63}$")


def url_with_database(url: str, database: str) -> str:
    """Bir xil server/credential, boshqa baza nomi."""
    parsed = urlparse(url)
    return urlunparse(parsed._replace(path="/" + database))


def url_parts(url: str) -> dict:
    parsed = urlparse(url.replace("postgresql+asyncpg://", "postgresql://"))
    return {
        "host": parsed.hostname or "localhost",
        "port": int(parsed.port or 5432),
        "user": unquote(parsed.username or "postgres"),
        "password": unquote(parsed.password or ""),
        "database": (parsed.path or "/postgres").lstrip("/"),
    }


def build_url(host: str, port: int, user: str, password: str, database: str) -> str:
    return f"postgresql+asyncpg://{quote(user, safe='')}:{quote(password, safe='')}@{host}:{port}/{database}"


# ---------- markaziy baza modellari ----------
class ControlBase(DeclarativeBase):
    pass


class Tenant(ControlBase):
    """Kompaniya = tenant. id kompaniya id si bilan bir xil."""
    __tablename__ = "tenants"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    db_name: Mapped[str] = mapped_column(String(63), nullable=False, unique=True)
    # Bo'sh bo'lsa: markaziy server + db_name
    db_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    note: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, onupdate=datetime.now)
    # Bazasi qaysi migratsiyaga keltirilgani — startda shu belgi bosh
    # migratsiyaga teng bo'lsa, tenant bazasiga umuman ulanilmaydi.
    schema_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    # Faoliyat turi ko'zgusi (tenant bazasidagi companies.business_type bilan bir xil):
    # RETAIL — magazin (standart), KITCHEN — oshxona. Admin panel/mobil tenant bazasiga
    # so'rov yubormasdan biladi.
    business_type: Mapped[str] = mapped_column(String(20), nullable=False, default="RETAIL", server_default="RETAIL")
    # 1C ayirboshlash ko'zgusi (`companies.onec_enabled` bilan bir xil). Worker va kesh
    # tekshiruvi tenant bazasiga ulanmasdan bilishi uchun. Standart YOQILGAN.
    onec_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False,
                                               default=True, server_default="true")
    # Logotip belgisi: rasm `tenant_logos` da (apps/company/control_models.py), bu yerda faqat
    # bor/yo'q + versiya (kesh yangilanishi uchun). None — logotip yo'q.
    logo_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    @property
    def url(self) -> str:
        return self.db_url or url_with_database(CONTROL_DATABASE_URL, self.db_name)


class ControlUser(ControlBase):
    """SUPERADMIN hisoblari — hamma kompaniyaga kiradi, markaziy bazada."""
    __tablename__ = "control_users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, unique=True)
    password: Mapped[str] = mapped_column(String(255), nullable=False)
    first_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    last_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    user_status: Mapped[str] = mapped_column(String(20), nullable=False, default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    # Asosiy superadmin (egasi) — boshqa superadmin'larni u boshqaradi; ruxsatlar (`apps/superadmin/policy.py`,
    # kalit yozilmagan — ruxsat). Ikkalasi ham `ensure_control_schema` dagi ALTER bilan (Alembic markaziyda yo'q).
    is_owner: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    permissions: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    # Profil surati belgisi (rasm MinIO'da, `apps/user/avatar.py`); mavjudlarda bo'sh.
    avatar_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class UserIndex(ControlBase):
    """login/email → qaysi tenant. Login paytida to'ldiriladi/yangilanadi."""
    __tablename__ = "user_index"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)


class TokenIndex(ControlBase):
    """Legacy (JWT bo'lmagan) access_token → tenant. /login-legacy yozadi."""
    __tablename__ = "token_index"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token: Mapped[str] = mapped_column(String(1024), nullable=False, unique=True)
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)


# ---------- markaziy engine ----------
control_engine: AsyncEngine = create_async_engine(
    CONTROL_DATABASE_URL, pool_size=5, max_overflow=10, pool_pre_ping=True, pool_recycle=3600,
    connect_args=TZ_CONNECT_ARGS,
)
control_session_maker = async_sessionmaker(control_engine, expire_on_commit=False, class_=AsyncSession)


@asynccontextmanager
async def control_session() -> AsyncIterator[AsyncSession]:
    async with control_session_maker() as session:
        yield session


def rebind_control(url: str) -> None:
    """Runtime'da markaziy baza manzili o'zgarganda (setup sahifasi)."""
    global CONTROL_DATABASE_URL, control_engine, control_session_maker
    CONTROL_DATABASE_URL = url
    control_engine = create_async_engine(url, pool_size=5, max_overflow=10, pool_pre_ping=True, pool_recycle=3600,
                                         connect_args=TZ_CONNECT_ARGS)
    control_session_maker = async_sessionmaker(control_engine, expire_on_commit=False, class_=AsyncSession)
    _engines.clear()
    _tenant_cache.clear()
    _tenant_cache_at[0] = 0.0


# Startup va kompaniya yaratish bir xil transaction-level qulfdan foydalanadi.
# Faqat markaziy reestr yozilguncha ushlanadi; tenant bazasini tayyorlash undan tashqarida.
_TENANT_ID_LOCK = text("SELECT pg_advisory_xact_lock(85014404766541)")


async def _ensure_tenant_id_sequence(conn: AsyncConnection | AsyncSession, minimum_id: int = 0) -> None:
    """Eski reestrni sequence'ga o'tkazadi, band ID'larni qayta bermaydi.

    `conn` — faol tranzaksiyadagi AsyncConnection yoki AsyncSession. Qulf commit/
    rollback'da bo'shaydi: parallel yaratishlar sequence'ni orqaga surmaydi.
    nextval/setval rollback qilinmaydi — bekor bo'lgan urinish ID'da bo'shliq qoldirishi mumkin.
    Importdagi aniq ID ham sequence'ni oldinga suradi, mavjud ID'lar o'zgarmaydi.
    """
    await conn.execute(_TENANT_ID_LOCK)
    await conn.execute(text("CREATE SEQUENCE IF NOT EXISTS tenants_id_seq AS INTEGER"))
    await conn.execute(text("ALTER SEQUENCE tenants_id_seq OWNED BY tenants.id"))
    await conn.execute(text("ALTER TABLE tenants ALTER COLUMN id SET DEFAULT nextval('tenants_id_seq')"))
    last_value, is_called, max_id = (await conn.execute(text(
        "SELECT last_value, is_called, (SELECT COALESCE(MAX(id), 0) FROM tenants) "
        "FROM tenants_id_seq"
    ))).one()
    occupied_id = max(max_id, minimum_id)
    # Bo'sh reestrda (1, false) saqlanadi — birinchi nextval() 1 beradi.
    # Band/reservlangan sequence qiymatini hech qachon orqaga qaytarmaymiz.
    if occupied_id > last_value or (occupied_id == last_value and not is_called):
        await conn.execute(text("SELECT setval('tenants_id_seq', :id, true)"), {"id": occupied_id})


#: asosiy superadmin (egasi) login'i — birinchi marta shu hisob egasi bo'ladi (`MAIN_SUPERADMIN` bilan almashtiriladi)
MAIN_SUPERADMIN = os.environ.get("MAIN_SUPERADMIN", "torex").strip()


async def _ensure_owner(conn) -> None:
    """Egasi hali belgilanmagan bo'lsa — `MAIN_SUPERADMIN` login'li hisob, u bo'lmasa eng birinchi superadmin. Bir
    marta: keyin egasi o'zgarmaydi (faqat egasi o'zi boshqasiga topshiradi)."""
    has = (await conn.execute(text("SELECT 1 FROM control_users WHERE is_owner LIMIT 1"))).first()
    if has is not None:
        return
    row = (await conn.execute(text(
        "SELECT id FROM control_users WHERE lower(username) = lower(:u) LIMIT 1"), {"u": MAIN_SUPERADMIN})).first()
    if row is None:
        row = (await conn.execute(text("SELECT id FROM control_users ORDER BY id LIMIT 1"))).first()
    if row is not None:
        await conn.execute(text("UPDATE control_users SET is_owner = TRUE WHERE id = :i"), {"i": row[0]})


async def owner_superadmin_id() -> Optional[int]:
    """Asosiy superadmin id si (bazadan, keshsiz). Hali belgilanmagan bo'lsa — shu yerda belgilanadi (`_ensure_owner`
    qoidasi): yangi o'rnatishda server qayta ishga tushmaguncha boshqaruv egasiz qolib ketmasin."""
    async with control_engine.begin() as conn:
        await _ensure_owner(conn)
        row = (await conn.execute(text("SELECT id FROM control_users WHERE is_owner LIMIT 1"))).first()
    return int(row[0]) if row is not None else None


async def ensure_control_schema() -> None:
    """Markaziy sxema. Ikki nusxa bir vaqtda ko'tarilsa, `create_all` bir
    xil jadvalni yaratmoqchi bo'lib to'qnashishi mumkin — shuning uchun
    qulf ostida va xatoga chidamli: ikkinchi nusxa keyin qayta o'qiydi."""
    async def _apply() -> None:
        # Markaziy jadvallar metadata'da ro'yxatdan o'tgan bo'lsin (app.py hammasini import qiladi;
        # alohida skriptlar/testlar faqat tenancy'ni import qilishi mumkin).
        try:
            import apps.desktop_update.models  # noqa: F401
            import apps.billing.models  # noqa: F401
            import apps.customer.control_models  # noqa: F401
            import apps.apikey.control_models  # noqa: F401
            import apps.company.control_models  # noqa: F401  — tenant_logos
            import apps.telegram_courier.control_models  # noqa: F401  — kuryer boti
            import apps.customer_bot.control_models  # noqa: F401  — mijoz boti (customer_bots, customer_bot_links)
            import apps.customer_app.control_models  # noqa: F401  — alohida mijoz ilovasi (customer_apps, customer_app_users)
            import apps.sms.control_models  # noqa: F401  — SMS shlyuzi (Xabarchi)
            import apps.kitchen.v2.delegation_models  # noqa: F401  — hisobot boti kaliti (kitchen_bot_delegations)
            import apps.mxik.models  # noqa: F401  — Tasnif (mxik_codes, mxik_choices)
            import apps.product.off_index  # noqa: F401  — mahalliy rasm bazasi (off_products, off_index_state)
            import apps.product.web_images  # noqa: F401  — internet rasm qidiruvi sozlamasi (image_web_search)
            import apps.product.image_pool  # noqa: F401  — platforma rasmlari indeksi (shared_product_images)
            import apps.fiscal.control_models  # noqa: F401  — kassalarning E-POS bilan aloqa holati (fiscal_links)
            import apps.ai_chat.control_models  # noqa: F401  — umumiy AI provayderlari (ai_shared_providers, ai_shared_uses)
            import apps.fitness.control_models  # noqa: F401  — yuz terminali ko'prigi (fitness_bridges, …_terminal_serials, …_commands)
            import apps.passkey.control_models  # noqa: F401  — admin panelga passkey bilan kirish (passkey_credentials, passkey_challenges)
            import apps.mcp_server.control_models  # noqa: F401  — MCP ulanishlari (mcp_connections, mcp_calls)
            import apps.device.control_models  # noqa: F401  — kassa xatolari jurnali (till_logs)
            import apps.mxmanager.models  # noqa: F401  — MXManager qurilmalari (mxmanager_devices)
        except Exception:  # pragma: no cover
            pass
        async with control_engine.begin() as conn:
            # create_all jadval qulflarini olishidan OLDIN: parallel create_tenant
            # bilan qulf olish tartibi bir xil bo'lib, deadlock yuz bermasin.
            await conn.execute(_TENANT_ID_LOCK)
            await conn.run_sync(ControlBase.metadata.create_all)
            # create_all mavjud jadvalga ustun qo'shmaydi — keyin qo'shilganlari
            # shu yerda, zararsiz (bor bo'lsa hech narsa qilmaydi).
            await conn.execute(text("ALTER TABLE tenants ADD COLUMN IF NOT EXISTS schema_version VARCHAR(64)"))
            # Faoliyat turi (magazin/oshxona) — tenant bazasidagi companies.business_type ko'zgusi
            await conn.execute(text(
                "ALTER TABLE tenants ADD COLUMN IF NOT EXISTS business_type VARCHAR(20) NOT NULL DEFAULT 'RETAIL'"))
            # 1C ayirboshlash ko'zgusi (fl9a0b1c2d3e) — standart YOQILGAN
            await conn.execute(text(
                "ALTER TABLE tenants ADD COLUMN IF NOT EXISTS onec_enabled BOOLEAN NOT NULL DEFAULT TRUE"))
            # Kompaniya logotipi belgisi (rasm `tenant_logos` da) — 2026-10-29
            await conn.execute(text("ALTER TABLE tenants ADD COLUMN IF NOT EXISTS logo_updated_at TIMESTAMP NULL"))
            # superadmin egasi va ruxsatlari (`apps/superadmin/policy.py`, 2026-12-04)
            await conn.execute(text(
                "ALTER TABLE control_users ADD COLUMN IF NOT EXISTS is_owner BOOLEAN NOT NULL DEFAULT FALSE"))
            await conn.execute(text("ALTER TABLE control_users ADD COLUMN IF NOT EXISTS permissions JSON NULL"))
            # Profil surati belgisi (rasm MinIO'da) — markaziy superadmin ham o'z suratini yuklaydi
            await conn.execute(text(
                "ALTER TABLE control_users ADD COLUMN IF NOT EXISTS avatar_updated_at TIMESTAMP NULL"))
            # Mijoz profil surati belgisi (global `customer_accounts`) — rasm MinIO'da
            await conn.execute(text(
                "ALTER TABLE customer_accounts ADD COLUMN IF NOT EXISTS avatar_updated_at TIMESTAMP NULL"))
            await _ensure_owner(conn)
            # MXManager qurilmalari (apps/mxmanager/models.py, 2026-12-09/10): avtomatik ro'yxatga olish ustunlari —
            # jadval avval mavjud bo'lgani uchun `create_all` ularni qo'shmaydi
            if (await conn.execute(text("SELECT to_regclass('public.mxmanager_devices')"))).scalar():
                for col in ("auto BOOLEAN NOT NULL DEFAULT FALSE", "device_uuid VARCHAR(120)",
                            "app_version VARCHAR(30)", "platform VARCHAR(30)", "last_seen TIMESTAMP NULL"):
                    await conn.execute(text(f"ALTER TABLE mxmanager_devices ADD COLUMN IF NOT EXISTS {col}"))
                await conn.execute(text(
                    "CREATE INDEX IF NOT EXISTS ix_mxmanager_devices_device_uuid ON mxmanager_devices (device_uuid)"))
            # Yuz terminali ko'prigini boshqa kompaniyaga o'tkazish (`apps/fitness/bridge_move.py`, 2026-12-04)
            if (await conn.execute(text("SELECT to_regclass('public.fitness_bridges')"))).scalar():
                for col in ("move_tenant_id INTEGER", "move_branch_id INTEGER", "move_requested_at TIMESTAMP",
                            "move_by VARCHAR(150)"):
                    await conn.execute(text(f"ALTER TABLE fitness_bridges ADD COLUMN IF NOT EXISTS {col}"))
            # Umumiy AI provayderining manbasi: kompaniya taklifi (source_tenant_id / source_provider_id) va tasdiq
            # holati (`review_state`: PLATFORM / PENDING / APPROVED / REJECTED / WITHDRAWN) — 2026-12-01
            if (await conn.execute(text("SELECT to_regclass('public.ai_shared_providers')"))).scalar():
                await conn.execute(text(
                    "ALTER TABLE ai_shared_providers ADD COLUMN IF NOT EXISTS source_tenant_id INTEGER"))
                await conn.execute(text(
                    "ALTER TABLE ai_shared_providers ADD COLUMN IF NOT EXISTS source_provider_id INTEGER"))
                await conn.execute(text(
                    "ALTER TABLE ai_shared_providers ADD COLUMN IF NOT EXISTS review_state VARCHAR(12) "
                    "NOT NULL DEFAULT 'PLATFORM'"))
                # SUPERADMIN aniq kompaniyalarga biriktirishi (targeted sharing) — 2026-12-17
                await conn.execute(text(
                    "ALTER TABLE ai_shared_providers ADD COLUMN IF NOT EXISTS restricted "
                    "BOOLEAN NOT NULL DEFAULT FALSE"))
                await conn.execute(text(
                    "ALTER TABLE ai_shared_providers ADD COLUMN IF NOT EXISTS shared_all "
                    "BOOLEAN NOT NULL DEFAULT FALSE"))
                await conn.execute(text(
                    "CREATE INDEX IF NOT EXISTS ix_ai_shared_providers_source_tenant_id "
                    "ON ai_shared_providers (source_tenant_id)"))
                # Deploy: DeepSeek V4.1 Flash 1017 -> 1214 (2026-12-17) — markaziy umumiy provayderlarda ham
                await conn.execute(text(
                    "UPDATE ai_shared_providers "
                    "SET model = replace(model, 'deepseek-ai/deepseek-v4.1-flash-1017', 'deepseek-ai/deepseek-v4.1-flash-1214'), "
                    "    models = CASE WHEN models IS NOT NULL AND models::text LIKE '%deepseek-ai/deepseek-v4.1-flash-1017%' "
                    "                  THEN replace(models::text, 'deepseek-ai/deepseek-v4.1-flash-1017', 'deepseek-ai/deepseek-v4.1-flash-1214')::jsonb "
                    "                  ELSE models END "
                    "WHERE model = 'deepseek-ai/deepseek-v4.1-flash-1017' "
                    "   OR (models IS NOT NULL AND models::text LIKE '%deepseek-ai/deepseek-v4.1-flash-1017%')"))
            # Telegram kuryer boti: kompaniya o'z boti (OWN) yoki umumiy bot (SHARED); umumiy botning o'zi GLOBAL — 2026-10-30
            await conn.execute(text(
                "ALTER TABLE telegram_bots ADD COLUMN IF NOT EXISTS kind VARCHAR(10) NOT NULL DEFAULT 'OWN'"))
            # Yetkazish fotohisoboti (2026-11-06): kompaniya rejimi, chat qaysi buyurtma uchun rasm yuboryapti
            await conn.execute(text(
                "ALTER TABLE telegram_bots ADD COLUMN IF NOT EXISTS photo_report VARCHAR(10) NOT NULL DEFAULT 'ON'"))
            await conn.execute(text("ALTER TABLE telegram_courier_links ADD COLUMN IF NOT EXISTS photo_order_id INTEGER"))
            await conn.execute(text("ALTER TABLE telegram_courier_links ADD COLUMN IF NOT EXISTS photo_order_at TIMESTAMP"))
            await _ensure_tenant_id_sequence(conn)
            # Desktop relizlari: qaysi dastur (kassa `pos` / MXManager `godex`) — eski yozuvlar `pos`;
            # versiya unikal ligi endi dastur ichida (eski indeks dasturlararo to'sardi).
            has_desktop = (await conn.execute(text("SELECT to_regclass('public.desktop_app_versions')"))).scalar()
            if has_desktop:
                await conn.execute(text(
                    "ALTER TABLE desktop_app_versions ADD COLUMN IF NOT EXISTS app VARCHAR(20) NOT NULL DEFAULT 'pos'"))
                await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_desktop_app_versions_app ON desktop_app_versions (app)"))
                await conn.execute(text("DROP INDEX IF EXISTS uq_desktop_app_versions_version_active"))
                await conn.execute(text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS uq_desktop_app_versions_app_version_active "
                    "ON desktop_app_versions (app, version) WHERE deleted_at IS NULL"))
                # CR8: tarqatilayotgan ZIP ning SHA-256 va hajmi (eski yozuvlarda NULL — fonda to'ldiriladi)
                await conn.execute(text("ALTER TABLE desktop_app_versions ADD COLUMN IF NOT EXISTS sha256 VARCHAR(64)"))
                await conn.execute(text("ALTER TABLE desktop_app_versions ADD COLUMN IF NOT EXISTS size_bytes BIGINT"))
        # Email ham butun tizimda noyob (login sifatida ishlatiladi). Eski indeksda takror bo'lsa
        # indeks qurilmaydi — ilova darajasidagi tekshiruv baribir ishlaydi.
        try:
            async with control_engine.begin() as conn:
                await conn.execute(text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS uq_user_index_email ON user_index (email) WHERE email IS NOT NULL"))
        except Exception as e:  # noqa: BLE001
            print(f"[!] user_index.email unique indeksi qurilmadi: {str(e).splitlines()[0][:160]}")
        # API kalitlar: shifrlangan nusxa ustuni (ro'yxatdan nusxalash uchun) —
        # create_all mavjud jadvalga ustun qo'shmaydi.
        try:
            async with control_engine.begin() as conn:
                has_apikeys = (await conn.execute(text("SELECT to_regclass('public.api_keys')"))).scalar()
                if has_apikeys:
                    await conn.execute(text("ALTER TABLE api_keys ADD COLUMN IF NOT EXISTS key_enc TEXT"))
        except Exception as e:  # noqa: BLE001
            print(f"[!] api_keys.key_enc ustuni qo'shilmadi: {str(e).splitlines()[0][:160]}")
        # Mijoz buyurtmasi: qaysi filial (do'kon)dan buyurtma qilingan — create_all
        # mavjud jadvalga ustun qo'shmaydi, shuning uchun zararsiz ALTER.
        try:
            async with control_engine.begin() as conn:
                has_orders = (await conn.execute(text("SELECT to_regclass('public.customer_orders')"))).scalar()
                if has_orders:
                    await conn.execute(text(
                        "ALTER TABLE customer_orders ADD COLUMN IF NOT EXISTS branch_id INTEGER"))
                    await conn.execute(text(
                        "CREATE INDEX IF NOT EXISTS ix_customer_orders_branch_id ON customer_orders (branch_id)"))
        except Exception as e:  # noqa: BLE001
            print(f"[!] customer_orders.branch_id ustuni qo'shilmadi: {str(e).splitlines()[0][:160]}")
        # Mijoz hisobini o'chirish (mobil ilova): `deleted_at`, `deleted_phone`. Idempotent ALTER.
        try:
            async with control_engine.begin() as conn:
                if (await conn.execute(text("SELECT to_regclass('public.customer_accounts')"))).scalar():
                    await conn.execute(text("ALTER TABLE customer_accounts ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP"))
                    await conn.execute(text("ALTER TABLE customer_accounts ADD COLUMN IF NOT EXISTS deleted_phone VARCHAR(30)"))
                    # Jinsi va tug'ilgan sana — mijoz ilovasi profili (2026-11-02)
                    await conn.execute(text("ALTER TABLE customer_accounts ADD COLUMN IF NOT EXISTS gender VARCHAR(10)"))
                    await conn.execute(text("ALTER TABLE customer_accounts ADD COLUMN IF NOT EXISTS birth_date DATE"))
        except Exception as e:  # noqa: BLE001
            print(f"[!] customer_accounts.deleted_* ustunlari qo'shilmadi: {str(e).splitlines()[0][:160]}")
        # Yig'uvchi (PICKER): buyurtmani olish → qatorlarni yig'ish → tayyor. Idempotent ALTERlar.
        try:
            async with control_engine.begin() as conn:
                if (await conn.execute(text("SELECT to_regclass('public.customer_orders')"))).scalar():
                    for col in ("picker_id INTEGER", "picker_name VARCHAR(150)", "picking_started_at TIMESTAMP",
                                "picked_at TIMESTAMP", "picked_total NUMERIC(16,2)", "pick_note VARCHAR(500)",
                                "courier_user_id INTEGER", "courier_name VARCHAR(150)", "delivered_at TIMESTAMP",
                                "customer_confirmed_at TIMESTAMP",
                                # Yetkazish fotohisoboti (2026-11-06)
                                "photo_report VARCHAR(10)", "photo_count INTEGER NOT NULL DEFAULT 0",
                                "photo_reported_at TIMESTAMP"):
                        await conn.execute(text(f"ALTER TABLE customer_orders ADD COLUMN IF NOT EXISTS {col}"))
                    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_customer_orders_picker_id ON customer_orders (picker_id)"))
                if (await conn.execute(text("SELECT to_regclass('public.customer_order_items')"))).scalar():
                    for col in ("pick_status VARCHAR(20) NOT NULL DEFAULT 'PENDING'", "picked_quantity NUMERIC(14,3)",
                                "substitute_external_id VARCHAR(100)", "substitute_name VARCHAR(255)",
                                "substitute_price NUMERIC(16,2)", "pick_note VARCHAR(300)",
                                # Aksiya (mijoz ilovasi katalogi): chegirmagacha narx va aksiya — qabulda sotuvga o'tadi
                                "old_price NUMERIC(16,2)", "promotion_id INTEGER", "promotion_name VARCHAR(200)",
                                "substitute_old_price NUMERIC(16,2)", "substitute_promotion_id INTEGER",
                                "substitute_promotion_name VARCHAR(200)"):
                        await conn.execute(text(f"ALTER TABLE customer_order_items ADD COLUMN IF NOT EXISTS {col}"))
        except Exception as e:  # noqa: BLE001
            print(f"[!] customer_orders yig'ish ustunlari qo'shilmadi: {str(e).splitlines()[0][:160]}")
        # Mijoz kompaniyaga biriktirilganda oxirgi filial (QR skanerlagan kassa filiali) —
        # mobil ilova sukut do'kon sifatida tanlaydi. Idempotent ALTER.
        try:
            async with control_engine.begin() as conn:
                has_links = (await conn.execute(
                    text("SELECT to_regclass('public.customer_company_links')"))).scalar()
                if has_links:
                    await conn.execute(text(
                        "ALTER TABLE customer_company_links ADD COLUMN IF NOT EXISTS last_branch_id INTEGER"))
                    await conn.execute(text(
                        "ALTER TABLE customer_company_links ADD COLUMN IF NOT EXISTS parent_customer_id INTEGER"))
                    await conn.execute(text(
                        "CREATE INDEX IF NOT EXISTS ix_customer_company_links_parent_customer_id "
                        "ON customer_company_links (parent_customer_id)"))
                    # Shu kompaniya 1C'si oxirgi yuborgan ism (ism global; faqat haqiqiy
                    # o'zgarish tarqatiladi, eskirgan qayta yuborish emas)
                    await conn.execute(text(
                        "ALTER TABLE customer_company_links ADD COLUMN IF NOT EXISTS onec_name VARCHAR(255)"))
                    await conn.execute(text(
                        "ALTER TABLE customer_company_links ADD COLUMN IF NOT EXISTS onec_kind VARCHAR(20)"))
        except Exception as e:  # noqa: BLE001
            print(f"[!] customer_company_links.last_branch_id ustuni qo'shilmadi: {str(e).splitlines()[0][:160]}")

    try:
        async with migration_lock(CONTROL_DATABASE_URL, wait_seconds=60) as got:
            if got:
                await _apply()
                return
    except Exception as e:  # noqa: BLE001 — qulf olinmasa ham sxemani qo'llaymiz
        print(f"[!] markaziy sxema qulfi olinmadi ({e}) — qulfsiz davom etamiz")
    try:
        await _apply()
    except Exception as e:  # noqa: BLE001 — poygada boshqasi ulgurgan bo'lishi mumkin
        if "already exists" not in str(e).lower():
            raise


# ---------- joriy tenant (ContextVar) ----------
_current_tenant: ContextVar[Optional[int]] = ContextVar("current_tenant", default=None)


def current_tenant_id() -> Optional[int]:
    return _current_tenant.get()


def set_current_tenant(tenant_id: Optional[int]):
    """Qaytgan token bilan `reset_current_tenant` chaqiriladi."""
    return _current_tenant.set(tenant_id)


def reset_current_tenant(token) -> None:
    _current_tenant.reset(token)


def effective_tenant_id() -> Optional[int]:
    """Joriy tenant, bo'lmasa standart (ommaviy so'rovlar uchun)."""
    tid = _current_tenant.get()
    if tid is not None:
        return tid
    if DEFAULT_TENANT_ID:
        return DEFAULT_TENANT_ID
    tenants = _tenant_cache
    if tenants:
        return min(tenants)
    return None


# ---------- tenant reestri (kesh) ----------
_tenant_cache: dict[int, Tenant] = {}
_tenant_cache_at = [0.0]
TENANT_CACHE_TTL = 30.0


async def refresh_tenants(force: bool = False) -> dict[int, Tenant]:
    if not force and _tenant_cache and time.monotonic() - _tenant_cache_at[0] < TENANT_CACHE_TTL:
        return _tenant_cache
    async with control_session() as s:
        rows = (await s.execute(select(Tenant).order_by(Tenant.id))).scalars().all()
    _tenant_cache.clear()
    for t in rows:
        _tenant_cache[t.id] = t
    _tenant_cache_at[0] = time.monotonic()
    return _tenant_cache


def cached_tenants() -> dict[int, Tenant]:
    return _tenant_cache


async def get_tenant(tenant_id: int) -> Optional[Tenant]:
    tenants = await refresh_tenants()
    t = tenants.get(tenant_id)
    if t is None:
        tenants = await refresh_tenants(force=True)
        t = tenants.get(tenant_id)
    return t


async def list_tenants(active_only: bool = True) -> list[Tenant]:
    tenants = await refresh_tenants(force=True)
    return [t for t in tenants.values() if (t.status == "active" or not active_only)]


# ---------- tenant engine'lari ----------
_engines: dict[int, AsyncEngine] = {}
_makers: dict[int, async_sessionmaker] = {}


def _engine_for(tenant: Tenant) -> AsyncEngine:
    eng = _engines.get(tenant.id)
    if eng is None:
        eng = create_async_engine(tenant.url, pool_size=POOL_SIZE, max_overflow=POOL_OVERFLOW,
                                  pool_pre_ping=True, pool_recycle=3600, connect_args=TZ_CONNECT_ARGS)
        _engines[tenant.id] = eng
        _makers[tenant.id] = async_sessionmaker(eng, expire_on_commit=False, class_=AsyncSession)
    return eng


def tenant_engine_sync(tenant_id: int) -> AsyncEngine:
    """Faqat kesh orqali (startup'dan keyin). Nofaol / o'chirilgan tenant — xuddi `tenant_engine` kabi rad
    etiladi (eski token o'chirilgan bazaga ulanishga urinmasin)."""
    t = _tenant_cache.get(tenant_id)
    if t is None:
        raise LookupError(f"tenant {tenant_id} topilmadi")
    if t.status != "active":
        raise LookupError(f"tenant {tenant_id} faol emas ({t.status})")
    return _engine_for(t)


async def tenant_engine(tenant_id: int) -> AsyncEngine:
    t = await get_tenant(tenant_id)
    if t is None:
        raise LookupError(f"tenant {tenant_id} topilmadi")
    if t.status != "active":
        raise LookupError(f"tenant {tenant_id} faol emas ({t.status})")
    return _engine_for(t)


def tenant_session_maker_sync(tenant_id: int) -> async_sessionmaker:
    tenant_engine_sync(tenant_id)
    return _makers[tenant_id]


@asynccontextmanager
async def tenant_session(tenant_id: int) -> AsyncIterator[AsyncSession]:
    """Aniq tenant sessiyasi; davomida joriy tenant ham shu bo'ladi."""
    await tenant_engine(tenant_id)
    await ensure_tenant_runtime(tenant_id)
    token = set_current_tenant(tenant_id)
    try:
        async with _makers[tenant_id]() as session:
            yield session
    finally:
        reset_current_tenant(token)


async def dispose_all() -> None:
    # Fon tekshiruvi ketayotgan bo'lsa, avval to'xtatiladi: yarim yo'lda
    # uzilgan vazifa pool'da ochiq ulanish qoldiradi.
    global verify_task
    task, verify_task = verify_task, None
    if task is not None and not task.done():
        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
            pass
    for eng in list(_engines.values()):
        try:
            await eng.dispose()
        except Exception:
            pass
    _engines.clear()
    _makers.clear()
    try:
        await control_engine.dispose()
    except Exception:
        pass


# ---------- baza yaratish / migratsiya ----------
def tenant_db_name(tenant_id: int) -> str:
    name = TENANT_DB_NAME_TEMPLATE.format(id=tenant_id)
    if not _DBNAME_RE.match(name):
        raise ValueError(f"baza nomi noto'g'ri: {name}")
    return name


async def database_exists(url: str) -> bool:
    parts = url_parts(url)
    maint = url_with_database(url, "postgres")
    eng = create_async_engine(maint, poolclass=None, connect_args=TZ_CONNECT_ARGS)
    try:
        async with eng.connect() as conn:
            row = (await conn.execute(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": parts["database"]})).first()
            return row is not None
    finally:
        await eng.dispose()


async def create_database_if_missing(url: str) -> bool:
    """CREATE DATABASE (tranzaksiyasiz). True — yangi yaratildi."""
    parts = url_parts(url)
    if not _DBNAME_RE.match(parts["database"]):
        raise ValueError(f"baza nomi noto'g'ri: {parts['database']}")
    maint = url_with_database(url, "postgres")
    eng = create_async_engine(maint, isolation_level="AUTOCOMMIT")
    try:
        async with eng.connect() as conn:
            row = (await conn.execute(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": parts["database"]})).first()
            if row is not None:
                return False
            try:
                await conn.execute(text(f'CREATE DATABASE "{parts["database"]}"'))
            except Exception as e:  # noqa: BLE001
                # Ikki nusxa bir vaqtda ko'tarilsa, ikkalasi ham «yo'q» deb
                # ko'radi — biri yaratadi, ikkinchisi shu yerga tushadi.
                if "already exists" not in str(e).lower():
                    raise
                return False
            return True
    finally:
        await eng.dispose()


def _alembic_config_for(url: str):
    from alembic.config import Config

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cfg = Config(os.path.join(root, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(root, "migrations"))
    # env.py: sqlalchemy.url berilgan bo'lsa DATABASE_URL o'rniga shuni oladi
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return cfg


_alembic_heads_cache: Optional[tuple[str, ...]] = None


def alembic_heads() -> tuple[str, ...]:
    """Migratsiya fayllaridagi bosh (head) raqamlar — bir marta o'qiladi, tartiblangan.

    Odatda bitta. Ikkita bo'lsa (ikki shox parallel yozilib, merge qilinmagan)
    bu kod xatosi: `alembic upgrade head` umuman ishlamaydi va yangi tenant
    bazasi bo'sh qolar edi (2026-10-28, oshxona kompaniyasi). Shuning uchun
    bu yerda to'xtab qolinmaydi: migratsiya `heads` maqsadi bilan ikkala
    shoxni ham qo'llaydi, xato logga aniq yoziladi, tests/test_migrations.py
    esa bunday holatni commit'dan oldin ushlaydi.
    """
    global _alembic_heads_cache
    if _alembic_heads_cache is None:
        try:
            from alembic.script import ScriptDirectory

            heads = ScriptDirectory.from_config(_alembic_config_for("postgresql+asyncpg://x/x")).get_heads()
            _alembic_heads_cache = tuple(sorted(heads))
        except Exception as e:  # noqa: BLE001 — bilolmasak, har tenant to'liq tekshiriladi
            _log.error("Alembic migratsiya fayllari o'qilmadi: %s", str(e).splitlines()[0][:200])
            _alembic_heads_cache = ()
        if len(_alembic_heads_cache) > 1:
            _log.error("Alembic: %d ta head (%s) — merge migratsiya kerak; hozircha 'heads' bilan davom etiladi",
                       len(_alembic_heads_cache), ", ".join(_alembic_heads_cache))
    return _alembic_heads_cache


def alembic_head() -> Optional[str]:
    """Sxema belgisi (tenants.schema_version bilan solishtiriladi): bitta head
    bo'lsa — o'sha raqam; bir nechta bo'lsa — '+' bilan birlashtirilgan.

    Baza shu belgida tursa, migratsiya hech narsa qilmaydi: uni butunlay
    o'tkazib yuborish mumkin, bu esa startda har tenant uchun alohida
    thread, engine va Alembic muhitini ko'tarishdan qutqaradi.
    """
    heads = alembic_heads()
    return "+".join(heads) if heads else None


def schema_at_head(versions) -> bool:
    """Bazaning alembic_version qatorlari koddagi head'lar bilan bir xilmi
    (hammasi bor, ortiqchasi yo'q). Head'lar o'qilmagan bo'lsa — False:
    tenant to'liq tekshiruvdan o'tadi."""
    heads = alembic_heads()
    return bool(heads) and set(versions or ()) == set(heads)


# Bitta bazani bir vaqtda faqat bitta nusxa migratsiya qilsin. Maslahat
# qulfi baza doirasida ishlaydi, shuning uchun kalit doimiy — ikki replika
# bir tenantga kelsa, biri kutadi.
MIGRATION_LOCK_KEY = int(os.getenv("TENANT_MIGRATION_LOCK_KEY", "85014404766540") or 85014404766540)
MIGRATION_LOCK_WAIT = float(os.getenv("TENANT_MIGRATION_LOCK_WAIT", "180") or 180)


@asynccontextmanager
async def migration_lock(url: str, wait_seconds: Optional[float] = None) -> AsyncIterator[bool]:
    """Migratsiya qulfi: `True` — qulf bizda, `False` — kutib ololmadik.

    Qulfni ololmagan nusxa migratsiya qilmaydi: uni boshqasi bajarayotgan
    bo'ladi. Qulfni ushlab turgan ulanish yopilishi bilan (nusxa yiqilsa
    ham) Postgres uni o'zi bo'shatadi — osilib qolmaydi.
    """
    wait = MIGRATION_LOCK_WAIT if wait_seconds is None else wait_seconds
    eng = create_async_engine(url, poolclass=None, isolation_level="AUTOCOMMIT")
    conn = None
    got = False
    try:
        conn = await eng.connect()
        deadline = time.monotonic() + max(0.0, wait)
        while True:
            got = bool((await conn.execute(
                text("SELECT pg_try_advisory_lock(:k)"), {"k": MIGRATION_LOCK_KEY})).scalar())
            if got or time.monotonic() >= deadline:
                break
            await asyncio.sleep(0.5)
        yield got
    finally:
        try:
            if conn is not None:
                if got:
                    try:
                        await conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": MIGRATION_LOCK_KEY})
                    except Exception:  # noqa: BLE001 — ulanish yopilsa qulf o'zi bo'shaydi
                        pass
                await conn.close()
        finally:
            await eng.dispose()


async def _schema_position(eng) -> tuple[bool, bool, set]:
    """(users bormi, alembic_version bormi, qaysi versiyalarda) — bitta ulanish."""
    async with eng.connect() as conn:
        row = (await conn.execute(text(
            "SELECT (SELECT 1 FROM information_schema.tables WHERE table_schema='public' AND table_name='users'),"
            "       (SELECT 1 FROM information_schema.tables WHERE table_schema='public' AND table_name='alembic_version')"
        ))).first()
        has_users, has_ver = bool(row[0]), bool(row[1])
        versions = set()
        if has_ver:
            versions = {r[0] for r in (await conn.execute(text("SELECT version_num FROM alembic_version"))).all()}
    return has_users, has_ver, versions


# Alembic'ning o'zi bir vaqtda BITTA oqimda ishlashi shart: `alembic.context`
# va env.py holati jarayon bo'yicha global — ikki tenant migratsiyasi yonma-yon
# ketsa, biri ikkinchisining ulanishini olib qo'yadi va tranzaksiya ochiq
# holda osilib qoladi (2026-09-21 prod: 502, `idle in transaction`). Holat
# tekshiruvi parallel qolaveradi; faqat haqiqiy upgrade/stamp navbat bilan.
_alembic_gate = asyncio.Lock()


async def migrate_database(url: str) -> None:
    """Tenant bazasiga Alembic `upgrade head` (thread'da — env.py asyncio.run qiladi).
    Alembic'gacha bo'lgan eski baza (jadvallar bor, alembic_version yo'q) —
    create_all + stamp head (config.database bilan bir xil qoida).

    Baza allaqachon oxirgi migratsiyada bo'lsa — bitta so'rovdan keyin
    qaytadi: qiladigan ishi yo'q.

    Haqiqatan migratsiya kerak bo'lsa, u MASLAHAT QULFI ostida bajariladi:
    ikki nusxa (replika) bir vaqtda ko'tarilsa, biri bajaradi, ikkinchisi
    kutadi va qulf bo'shagach «hammasi joyida» deb o'tadi — bitta migratsiya
    ikki marta bajarilmaydi. Kutib ham ololmasa, xato beriladi: tenant
    tayyorlanmagan deb belgilanadi va fon tekshiruvida qayta uriniladi.
    """
    from alembic import command

    eng = create_async_engine(url, poolclass=None)
    try:
        has_users, has_ver, versions = await _schema_position(eng)
        if has_ver and schema_at_head(versions):
            return
        async with migration_lock(url) as got:
            # Kutib turganimizda boshqa nusxa bajarib qo'ygan bo'lishi mumkin
            has_users, has_ver, versions = await _schema_position(eng)
            if has_ver and schema_at_head(versions):
                return
            if not got:
                raise RuntimeError("migratsiya qulfi olinmadi — boshqa nusxa bajarayotgan bo'lishi mumkin")
            async with _alembic_gate:
                if has_users and not has_ver:
                    await _create_all_and_stamp(eng, url)
                    return
                # `heads` — `head` emas: fayllarda (xato bilan) ikki shox qolib ketgan
                # bo'lsa ham ikkalasi qo'llanadi; bitta head bo'lsa farqi yo'q.
                try:
                    await asyncio.to_thread(command.upgrade, _alembic_config_for(url), "heads")
                except Exception as e:  # noqa: BLE001
                    # Ma'lumotli bazada hech qachon «o'zimizcha» yo'l tutilmaydi — xato
                    # yuqoriga ketadi (runtime kafolati ish davom etishini ta'minlaydi).
                    if not await _schema_is_empty(eng):
                        raise
                    # Butunlay BO'SH baza — yo'qotadigan hech narsa yo'q, lekin sxemasiz
                    # qolsa kompaniya yaratilmaydi: sxema modellardan quriladi va head'ga
                    # belgilanadi (Alembic'dan oldingi bazalar bilan bir xil yo'l).
                    _log.error("baza %s: migratsiya bo'sh bazada o'tmadi — sxema modellardan qurilmoqda: %s",
                               url_parts(url).get("database"), str(e).splitlines()[0][:200])
                    await _create_all_and_stamp(eng, url)
    finally:
        await eng.dispose()


async def _create_all_and_stamp(eng, url: str) -> None:
    """Sxemani modellardan qurib, Alembic'da head deb belgilaydi (faqat yangi/bo'sh
    yoki Alembic'dan oldingi baza uchun; create_all mavjud jadvalga tegmaydi)."""
    from alembic import command
    import apps  # noqa: F401 — hamma modellar metadata'ga kirgan bo'lsin
    from apps.base.models import Base

    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await asyncio.to_thread(command.stamp, _alembic_config_for(url), "heads")


async def _schema_is_empty(eng) -> bool:
    """Bazada bitta ham jadval yo'q (bo'sh alembic_version hisobga olinmaydi)."""
    async with eng.connect() as conn:
        n = (await conn.execute(text(
            "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public' "
            "AND table_type = 'BASE TABLE' AND table_name <> 'alembic_version'"))).scalar()
        if int(n or 0):
            return False
        has_ver = (await conn.execute(text("SELECT to_regclass('public.alembic_version') IS NOT NULL"))).scalar()
        if not has_ver:
            return True
        return int((await conn.execute(text("SELECT count(*) FROM alembic_version"))).scalar() or 0) == 0


# ---------- runtime ustunlari (migratsiyadan mustaqil kafolat) ----------
# Migratsiya biron sababdan o'tmasa ham (import'da yiqilgan eski deploy,
# o'tkazib yuborilgan fayl, qulf olinmagani) ishlayotgan ilova xato
# bermasligi uchun: yangi ODDIY ustunlar RUNTIME_COLUMNS ga, olib
# tashlanganlari RUNTIME_DROPS ga qo'shiladi va uch yo'l bilan
# kafolatlanadi — startda, fon tekshiruvida va so'rov yo'lida.
from apps.product.specs import COLUMNS as PRODUCT_SPEC_COLUMNS  # noqa: E402 — tovar tavsiflari

RUNTIME_COLUMNS: tuple[tuple[str, str, str], ...] = (
    # Kashbek: mijoz bonusi — qarzdan alohida (dd8a4b5c6d7e)
    ("customers", "bonus_balance", "NUMERIC(16,2) NOT NULL DEFAULT 0"),
    # Ta'minotchi bayrog'i — kompaniyaga xos (ff0c6d7e8f9a)
    ("customers", "is_supplier", "BOOLEAN NOT NULL DEFAULT FALSE"),
    # Qo'shimcha telefon — faqat aloqa uchun (gg1d7e8f9a0b)
    ("customers", "phone_number1", "VARCHAR(50)"),
    # Faoliyat turi: RETAIL / KITCHEN (hh2e8f9a0b1c)
    ("companies", "business_type", "VARCHAR(20) NOT NULL DEFAULT 'RETAIL'"),
    # Kompaniya darajasidagi 1C hisobi (ee9b5c6d7e8f)
    ("companies", "onec_id", "VARCHAR(100) NOT NULL DEFAULT ''"),
    ("companies", "onec_login", "VARCHAR(100) NOT NULL DEFAULT ''"),
    ("companies", "onec_password", "VARCHAR(255) NOT NULL DEFAULT ''"),
    # 1C bilan ayirboshlash bayrog'i (fl9a0b1c2d3e) — standart YOQILGAN (mavjud xatti-harakat)
    ("companies", "onec_enabled", "BOOLEAN NOT NULL DEFAULT TRUE"),
    # 1C gibrid rejimi (lk4b5c6d7e8f) — standart O'CHIQ
    ("companies", "onec_hybrid", "BOOLEAN NOT NULL DEFAULT FALSE"),
    # Valyutada savdo — kompaniya tanlovi (rq0b1c2d3e4f); yangi filial shu holatda tug'iladi
    ("companies", "currency_sale_enabled", "BOOLEAN NOT NULL DEFAULT FALSE"),
    # Markaziy bank kursini avtomatik yuklash: valyutalar ro'yxati; bo'sh — o'chiq (rq0b1c2d3e4f)
    ("companies", "cbu_auto_currencies", "VARCHAR(200) NOT NULL DEFAULT ''"),
    # Bonus bilan to'lash sozlamalari (zz0e6f7a8b9c)
    ("companies", "bonus_pay_enabled", "BOOLEAN NOT NULL DEFAULT TRUE"),
    ("companies", "bonus_pay_max_percent", "INTEGER NOT NULL DEFAULT 0"),
    # Keshbek muddati sozlamalari (ab1f7a8b9c0d)
    ("companies", "bonus_expiry_mode", "VARCHAR(10) NOT NULL DEFAULT 'NONE'"),
    ("companies", "bonus_expiry_value", "INTEGER NOT NULL DEFAULT 0"),
    ("companies", "bonus_expiry_unit", "VARCHAR(10) NOT NULL DEFAULT 'DAY'"),
    ("companies", "bonus_expiry_since", "TIMESTAMP"),
    # Qarz muddati va sotuv izohi (ag6e2f3a4b5c)
    ("sales", "debt_due_date", "DATE"),
    ("sales", "comment", "VARCHAR(500)"),
    ("companies", "debt_due_required", "BOOLEAN NOT NULL DEFAULT TRUE"),
    # Qaytarishning qarzdan ayirilgan qismi (jj4a0b1c2d3e)
    ("sale_returns", "debt_amount", "NUMERIC(16,2) NOT NULL DEFAULT 0"),
    # Qarz to'lovining 1C holati — pull/push (kk5b1c2d3e4f)
    ("customer_transactions", "synced_to_1c", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("customer_transactions", "onec_document_id", "VARCHAR(100)"),
    # Filial joylashuvi — xaritadan (mm7d3e4f5a6b)
    ("branches", "latitude", "NUMERIC(10,7)"),
    ("branches", "longitude", "NUMERIC(10,7)"),
    # Tovar rasmi belgisi — rasm MinIO'da (nn8e4f5a6b7c)
    ("products", "image_updated_at", "TIMESTAMP"),
    # Qoldiqsiz sotishga ruxsat — tovar darajasida (aa1b2c3d4e5f): kassa «minusga sotish» sozlamasi o'chiq bo'lsa ham shu
    # tovar sotiladi. Standart false — mavjud xatti-harakat o'zgarmaydi.
    ("products", "allow_negative", "BOOLEAN NOT NULL DEFAULT FALSE"),
    # Rasm ↔ rang bog'lanishi (egasining talabi 2026-12-10)
    ("products", "image_colors", "JSONB"),
    # O'zi yaratilgan ranglarning HEX'i (egasining talabi 2026-12-10)
    ("products", "color_swatches", "JSONB"),
    # Modellar va tavsiflar (egasining talabi 2026-12-12)
    ("products", "description", "TEXT"),
    ("products", "description_html", "TEXT"),
    ("products", "models", "JSONB"),
    # Sotuv qatoridagi tannarx surati — partiya (FIFO) bo'yicha (fm0b1c2d3e4f)
    ("sale_items", "cost_price", "NUMERIC(16,4)"),
    # Partiya qaytarish izi — qaysi sotuv / qaytarish yechimi qaytarilmoqda (fn1c2d3e4f5a)
    ("stock_lot_moves", "source_document_id", "VARCHAR(100)"),
    # To'plam (sovg'a to'plami, fk8f9a0b1c2d): tovar belgisi va sotuv / qaytarish qatoridagi «to'plam» tamg'asi
    ("products", "is_bundle", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("sale_items", "bundle", "JSONB"),
    ("sale_return_items", "bundle", "JSONB"),
    # Fitnes: sotuv/to'lov qaysi kassa smenasiga tegishli (ff3a4b5c6d7e) — fitnes rejimida to'ldiriladi
    ("sales", "fitness_shift_id", "INTEGER"),
    ("payments", "cash_shift_id", "INTEGER"),
    # Yuz terminali (fg4b5c6d7e8f): rasm kaliti va rozilik; tashrif qaysi terminaldan
    ("fitness_members", "photo_key", "VARCHAR(300)"),
    ("fitness_members", "face_consent_at", "TIMESTAMP"),
    ("fitness_members", "face_consent_by", "VARCHAR(150)"),
    ("fitness_visits", "terminal_id", "INTEGER"),
    ("fitness_visits", "terminal_event_id", "INTEGER"),
    # Fitnes: qarz to'lovi qaysi smenada (fi6d7e8f9a0b) — `customer_transactions` asosiy jadval, doim bor
    ("customer_transactions", "cash_shift_id", "INTEGER"),
    # `fitness_terminal_events.photo_key` (fh5c6d7e8f9a) bu yerda YO'Q: jadvalning o'zi faqat migratsiyadan
    # (RUNTIME_TABLES da emas) — eski bazada jadval yo'q bo'lsa butun kafolat yiqilib, boshqa ustunlar ham qo'shilmasdi
    # Kitchen v2 (oo9f5a6b7c8d): v1 oshxona jadvallariga qo'shimcha, ixtiyoriy ustunlar
    ("kitchen_halls", "floor_id", "INTEGER"),
    ("kitchen_halls", "version", "INTEGER NOT NULL DEFAULT 1"),
    ("kitchen_tables", "place_type", "VARCHAR(10) NOT NULL DEFAULT 'TABLE'"),
    ("kitchen_tables", "version", "INTEGER NOT NULL DEFAULT 1"),
    ("kitchen_orders", "workflow_version", "INTEGER NOT NULL DEFAULT 1"),
    ("kitchen_orders", "seating_id", "INTEGER"),
    ("kitchen_orders", "financial_status", "VARCHAR(20) NOT NULL DEFAULT 'UNPAID'"),
    ("kitchen_orders", "kitchen_status", "VARCHAR(20) NOT NULL DEFAULT 'PENDING'"),
    ("kitchen_orders", "occupancy_status", "VARCHAR(20) NOT NULL DEFAULT 'NOT_APPLICABLE'"),
    ("kitchen_orders", "version", "INTEGER NOT NULL DEFAULT 1"),
    ("kitchen_orders", "debt_amount", "NUMERIC(16,2) NOT NULL DEFAULT 0"),
    ("kitchen_orders", "debt_due_date", "DATE"),
    ("kitchen_orders", "paid_at", "TIMESTAMP"),
    ("kitchen_order_items", "ticket_id", "INTEGER"),
    ("kitchen_order_items", "client_line_id", "VARCHAR(100)"),
    ("kitchen_order_items", "station_id", "INTEGER"),
    ("kitchen_order_items", "day_id", "INTEGER"),
    ("kitchen_order_items", "availability_mode", "VARCHAR(20)"),
    ("kitchen_order_items", "waiting_qty", "NUMERIC(14,3) NOT NULL DEFAULT 0"),
    ("kitchen_order_items", "preparing_qty", "NUMERIC(14,3) NOT NULL DEFAULT 0"),
    ("kitchen_order_items", "ready_qty", "NUMERIC(14,3) NOT NULL DEFAULT 0"),
    ("kitchen_order_items", "handed_qty", "NUMERIC(14,3) NOT NULL DEFAULT 0"),
    ("kitchen_order_items", "cancelled_qty", "NUMERIC(14,3) NOT NULL DEFAULT 0"),
    ("kitchen_order_items", "returned_qty", "NUMERIC(14,3) NOT NULL DEFAULT 0"),
    ("kitchen_order_items", "version", "INTEGER NOT NULL DEFAULT 1"),
    # Kitchen v2.1 (pp0a6b7c8d9e): settle'da muzlagan qator qiymati, qaytarish turi
    ("kitchen_order_items", "settled_qty", "NUMERIC(14,3)"),
    ("kitchen_order_items", "service_amount", "NUMERIC(16,2) NOT NULL DEFAULT 0"),
    ("kitchen_order_returns", "kind", "VARCHAR(20) NOT NULL DEFAULT 'RETURN'"),
    # Kitchen v2.1 (qq1b7c8d9e0f): narx siyosati snapshoti, xizmat haqi va komissiya
    ("kitchen_orders", "pricing_policy_version", "INTEGER"),
    ("kitchen_orders", "service_rate", "NUMERIC(5,2)"),
    ("kitchen_orders", "commission_rate", "NUMERIC(5,2)"),
    ("kitchen_orders", "discount_percent", "NUMERIC(5,2)"),
    ("kitchen_orders", "service_amount", "NUMERIC(16,2) NOT NULL DEFAULT 0"),
    ("kitchen_orders", "commission_amount", "NUMERIC(16,2) NOT NULL DEFAULT 0"),
    ("kitchen_order_returns", "service_amount", "NUMERIC(16,2) NOT NULL DEFAULT 0"),
    ("kitchen_order_returns", "commission_amount", "NUMERIC(16,2) NOT NULL DEFAULT 0"),
    # Oshxona print agenti oldingi tokeni — renew javobi yo'qolsa qisqa muddat ishlaydi (ig0d1e2f3a4b)
    ("kitchen_print_agents", "prev_token_hash", "VARCHAR(64)"),
    ("kitchen_print_agents", "prev_token_expires_at", "TIMESTAMPTZ"),
    # Kitchen v2.1 (rr2c8d9e0f1a): carry-forward
    ("kitchen_days", "carried_to_day_id", "INTEGER"),
    ("kitchen_day_balances", "carried_in", "NUMERIC(14,3) NOT NULL DEFAULT 0"),
    ("kitchen_day_balances", "carried_out", "NUMERIC(14,3) NOT NULL DEFAULT 0"),
    # Mijoz ilovasi (ss3d9e0f1a2b): tovar yorliqlari, kategoriya rasmi va rangi;
    # katalog vizual kengaytmasi (ga4d5e6f7a8b): kategoriya ikonkasi va brend rasmi
    ("products", "labels", "JSONB"),
    ("product_categories", "image_updated_at", "TIMESTAMP"),
    ("product_categories", "color", "VARCHAR(9)"),
    ("product_categories", "icon", "VARCHAR(40)"),
    ("product_brands", "image_updated_at", "TIMESTAMP"),
    # MX Food kontraktlari (tt4e0f1a2b3c): qarz to'lovi idempotentligi, chek qatorida tovar nomi, kassa turi
    ("customer_transactions", "idempotency_key", "VARCHAR(100)"),
    ("customer_transactions", "idempotency_hash", "VARCHAR(64)"),
    ("customer_transactions", "cashier_id", "INTEGER"),
    ("sale_items", "product_name", "VARCHAR(255)"),
    ("sale_items", "unit", "VARCHAR(50)"),
    ("cashboxes", "type", "VARCHAR(20)"),
    # Mijoz jinsi va tug'ilgan sanasi (uu5f1a2b3c4d)
    ("customers", "gender", "VARCHAR(10)"),
    ("customers", "birth_date", "DATE"),
    # Qaytarishni bekor qilish — storno (vv6a2b3c4d5e)
    ("sale_returns", "status", "VARCHAR(20) NOT NULL DEFAULT 'COMPLETED'"),
    ("sale_returns", "cancelled_at", "TIMESTAMP"),
    ("sale_returns", "cancelled_by", "VARCHAR(100)"),
    ("sale_returns", "cancel_reason", "VARCHAR(500)"),
    # Kashbek bonus harakatining 1C holati (ww7b3c4d5e6f)
    ("customer_bonus_transactions", "synced_to_1c", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("customer_bonus_transactions", "onec_document_id", "VARCHAR(100)"),
    # Kashbek qoidasi mijoz turi bo'yicha (xx8c4d5e6f7a)
    ("cashback_rules", "customer_kind", "VARCHAR(20) NOT NULL DEFAULT 'ALL'"),
    # AI chat kengaytmalari (ad3b9c0d1e2f): model narxi, rejali suhbat belgisi, biriktirilgan fayllar
    ("ai_providers", "price_in", "NUMERIC(12,4)"),
    ("ai_providers", "price_out", "NUMERIC(12,4)"),
    ("ai_chats", "source", "VARCHAR(12) NOT NULL DEFAULT 'CHAT'"),
    ("ai_chats", "schedule_id", "INTEGER"),
    ("ai_chat_messages", "files", "JSONB"),
    ("ai_chat_messages", "answer_mode", "VARCHAR(10)"),
    # MX Agent: savol qaysi yozuv sahifasidan berilgani (ap5b1c2d3e4f)
    ("ai_chat_messages", "context", "JSONB"),
    # MX Agent foydalanuvchini o'rganadi (ar7d3e4f5a6b): xabar bilan borgan profil va javob bahosi
    ("ai_chat_messages", "profile_note", "TEXT"),
    ("ai_chat_messages", "feedback", "JSONB"),
    # AI chat keshi (ae4c0d1e2f3a): keshdan o'qilgan tokenlar va ularning narxi
    ("ai_usage", "cached_tokens", "INTEGER NOT NULL DEFAULT 0"),
    ("ai_providers", "price_cache", "NUMERIC(12,4)"),
    # Valyutada savdo (ak0c6d7e8f9a): filial belgisi, kassa valyutasi, sotuv / to'lov / qaytarish valyutasi
    ("branches", "currency_sale_enabled", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("cashboxes", "currency", "VARCHAR(10)"),
    ("sales", "currency", "VARCHAR(10) NOT NULL DEFAULT 'UZS'"),
    ("sales", "currency_rate", "NUMERIC(18,6) NOT NULL DEFAULT 1"),
    ("sales", "total_amount_cur", "NUMERIC(16,2)"),
    # Sotuvni o'chirish (storno + «O'chirilgan» belgisi) — `apps/sale/services.delete_sale`
    ("sales", "removed_at", "TIMESTAMP"),
    ("sales", "removed_by", "VARCHAR(100)"),
    ("sales", "remove_reason", "VARCHAR(500)"),
    ("sale_items", "price_cur", "NUMERIC(18,6)"),
    ("sale_items", "amount_cur", "NUMERIC(16,2)"),
    ("payments", "currency", "VARCHAR(10) NOT NULL DEFAULT 'UZS'"),
    ("payments", "currency_rate", "NUMERIC(18,6) NOT NULL DEFAULT 1"),
    ("payments", "amount_cur", "NUMERIC(16,2)"),
    ("payments", "is_change", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("sale_returns", "currency", "VARCHAR(10) NOT NULL DEFAULT 'UZS'"),
    ("sale_returns", "currency_rate", "NUMERIC(18,6) NOT NULL DEFAULT 1"),
    ("sale_returns", "total_amount_cur", "NUMERIC(16,2)"),
    ("sale_returns", "debt_amount_cur", "NUMERIC(16,2)"),
    ("sale_return_items", "price_cur", "NUMERIC(18,6)"),
    ("sale_return_items", "amount_cur", "NUMERIC(16,2)"),
    ("return_payments", "currency", "VARCHAR(10) NOT NULL DEFAULT 'UZS'"),
    ("return_payments", "currency_rate", "NUMERIC(18,6) NOT NULL DEFAULT 1"),
    ("return_payments", "amount_cur", "NUMERIC(16,2)"),
    ("customer_transactions", "received_currency", "VARCHAR(10)"),
    ("customer_transactions", "received_amount", "NUMERIC(16,2)"),
    ("customer_transactions", "received_rate", "NUMERIC(18,6)"),
    # MX Food so'rovlari 2026-11-21 (al1d7e8f9a0b): kunni qayta ochish izi, ticket / self-service sozlamalari,
    # buyurtma rejimi, tarkibli taom qatori
    ("kitchen_days", "reopen_log", "JSONB NOT NULL DEFAULT '[]'::jsonb"),
    ("kitchen_branch_settings", "station_required", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("kitchen_branch_settings", "merge_open_tickets", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("kitchen_branch_settings", "self_service_enabled", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("kitchen_branch_settings", "self_service_service_charge", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("kitchen_orders", "service_mode", "VARCHAR(20) NOT NULL DEFAULT 'STANDARD'"),
    ("kitchen_order_items", "composition_version", "INTEGER"),
    ("kitchen_order_items", "base_price", "NUMERIC(16,2)"),
    ("kitchen_order_items", "unit", "VARCHAR(50)"),
    ("users", "can_sell", "BOOLEAN NOT NULL DEFAULT TRUE"),
    # Profil surati belgisi (`qp9a0b1c2d3e`)
    ("users", "avatar_updated_at", "TIMESTAMP"),
    # App Store / Play Market — BITTA sozlama (ft7c8d9e0f1a): yoqilsa kassada «To'liq kirish»
    # ko'rsatilmaydi. Eski ikki ustun ham qoladi (orqaga moslik, ft7c8d9e0f1a dan oldingi bazalar).
    # Tashqi savdo xaritasi (gc6f7a8b9c0d): GPS tezligi / yo'nalishi / aniqligi (eski qatorlarda NULL)
    ("locations", "speed", "DOUBLE PRECISION"),
    ("locations", "bearing", "DOUBLE PRECISION"),
    ("locations", "accuracy", "DOUBLE PRECISION"),
    ("users", "app_market", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("users", "appstore", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("users", "playmarket", "BOOLEAN NOT NULL DEFAULT FALSE"),
    # Valyutadagi narx (aq6c2d3e4f5a): asl narx, uning valyutasi va kursi; so'mga o'girishda yaxlitlash
    ("prices", "price_cur", "NUMERIC(18,6)"),
    ("prices", "price_currency", "VARCHAR(10)"),
    ("prices", "currency_rate", "NUMERIC(18,6)"),
    # Partiya tannarxi boshqa valyutada kelgan bo'lsa — asl narx, valyuta, kurs (nm6d7e8f9a0b)
    ("stock_lots", "cost_cur", "NUMERIC(18,6)"),
    ("stock_lots", "cost_currency", "VARCHAR(10)"),
    ("stock_lots", "currency_rate", "NUMERIC(18,6)"),
    # Partiyani tannarxidan past sotish taqiqi (on7e8f9a0b1c); bo'sh — cheklov yo'q
    ("stock_lots", "allow_below_cost", "BOOLEAN"),
    ("companies", "price_round", "INTEGER NOT NULL DEFAULT 1"),
    # Tovar tavsiflari (egasining talabi 2026-12-10, apps/product/specs.py): o'lcham, material, kafolat,
    # model, sertifikat, qo'shimcha maydonlar — hammasi ixtiyoriy. Ro'yxat BITTA joyda (specs.COLUMNS).
    *(("products", _name, _ddl) for _name, _ddl in PRODUCT_SPEC_COLUMNS.items()),
    # Markirovka hisobdan chiqarish izi (ge8b9c0d1e2f): kim, qachon, sabab — tashqi savdo paneli
    ("marking_codes", "written_off_at", "TIMESTAMP"),
    ("marking_codes", "written_off_by", "INTEGER"),
    ("marking_codes", "write_off_reason", "VARCHAR(32)"),
    ("marking_codes", "write_off_note", "VARCHAR(255)"),
    # Nasiya tovar tamg'alari: 1C dan ixtiyoriy IMEI 1 / IMEI 2 (2026-12-19)
    ("nasiya_product_tags", "imei1", "VARCHAR(32)"),
    ("nasiya_product_tags", "imei2", "VARCHAR(32)"),
)

RUNTIME_DROPS: tuple[tuple[str, str], ...] = (
    # shelf_life_days o'rnini production_date/end_date egalladi (bb6e2a3b4c5d),
    # keyin sanalar product_expiry jadvaliga ko'chdi (cc7f3b4c5d6e)
    ("products", "shelf_life_days"),
)


def _runtime_tables():
    """(jadval nomi, model jadvali) — migratsiya o'tmasa ham yaratiladi."""
    from apps.product.models import (ProductBundleItem, ProductExpiry, ProductImage, ProductImageJob,
                                     ProductImageJobItem)
    from apps.cashback.models import CashbackRule, CustomerBonusLot, CustomerBonusLotUse, CustomerBonusTransaction
    from apps.kitchen.models import KitchenHall, KitchenOrder, KitchenOrderItem, KitchenTable
    from apps.kitchen.v2 import models as v2
    from apps.banner.models import Banner
    from apps.currency.models import CurrencyRate
    from apps.ai_chat.models import (AiAction, AiActionChange, AiChat, AiFile, AiMemory, AiMessage, AiPrompt, AiProvider,
                                     AiSchedule, AiSetting, AiUsage, AiUserNode)
    from apps.fiscal.models import FiscalEvent
    from apps.customer_bot.models import CustomerShopView
    from apps.fitness import models as fitness_models
    from apps.warehouse.lot_models import StockLot, StockLotMove
    from apps.customer.models import SupplierDocument
    from apps.nasiya.models import ProductTag
    from apps.voice_control.models import UserVoiceprint
    return (
        ("product_expiry", ProductExpiry.__table__),
        ("cashback_rules", CashbackRule.__table__),
        ("customer_bonus_transactions", CustomerBonusTransaction.__table__),
        # Oshxona (ll6c2d3e4f5a) — tartib muhim: xona → stol → buyurtma → qator (FK)
        ("kitchen_halls", KitchenHall.__table__),
        ("kitchen_tables", KitchenTable.__table__),
        ("kitchen_orders", KitchenOrder.__table__),
        ("kitchen_order_items", KitchenOrderItem.__table__),
        # Kitchen v2 (oo9f5a6b7c8d) — FK tartibida
        *((t.__tablename__, t.__table__) for t in v2.RUNTIME_TABLE_ORDER),
        # Mijoz ilovasi bannerlari (ss3d9e0f1a2b)
        ("banners", Banner.__table__),
        # Mini App ko'rinish sozlamalari (fy2b3c4d5e6f)
        ("customer_shop_views", CustomerShopView.__table__),
        # Rasmlarni ommaviy topish vazifalari (yy9d5e6f7a8b) — vazifa → qatorlar (FK)
        ("product_image_jobs", ProductImageJob.__table__),
        ("product_image_job_items", ProductImageJobItem.__table__),
        # Tovar galereyasi — qo'shimcha rasmlar (ai8a4b5c6d7e)
        ("product_images", ProductImage.__table__),
        # To'plam tarkibi (fk8f9a0b1c2d)
        ("product_bundle_items", ProductBundleItem.__table__),
        # Partiya (FIFO) hisobi (fm0b1c2d3e4f) — lot → yechim izlari (FK)
        ("stock_lots", StockLot.__table__),
        ("stock_lot_moves", StockLotMove.__table__),
        # Ta'minotchi hujjatlari — kirim sarlavhasi, qaytarish, to'lov (po8f9a0b1c2d)
        ("supplier_documents", SupplierDocument.__table__),
        # Keshbek partiyalari va sarf izi (ab1f7a8b9c0d) — partiya → sarf (FK)
        ("customer_bonus_lots", CustomerBonusLot.__table__),
        ("customer_bonus_lot_uses", CustomerBonusLotUse.__table__),
        # AI chat (ac2a8b9c0d1e) — suhbat → xabarlar / amallar (FK)
        ("ai_providers", AiProvider.__table__),
        ("ai_chats", AiChat.__table__),
        ("ai_chat_messages", AiMessage.__table__),
        ("ai_chat_actions", AiAction.__table__),
        # AI chat kengaytmalari (ad3b9c0d1e2f): sarf, sozlamalar, saqlangan so'rovlar, rejalar, fayllar
        ("ai_usage", AiUsage.__table__),
        ("ai_settings", AiSetting.__table__),
        ("ai_prompts", AiPrompt.__table__),
        ("ai_schedules", AiSchedule.__table__),
        ("ai_chat_files", AiFile.__table__),
        # Amal o'zgarishlari jurnali — orqaga qaytarish (af5d1e2f3a4b); ai_chat_actions dan keyin (FK)
        ("ai_action_changes", AiActionChange.__table__),
        # MX Agent: foydalanuvchi xotirasi va grafi (ar7d3e4f5a6b)
        ("ai_memories", AiMemory.__table__),
        ("ai_user_graph", AiUserNode.__table__),
        # Kassaning E-POS bilan muammolari (as8e4f5a6b7c)
        ("fiscal_events", FiscalEvent.__table__),
        # Valyuta kurslari (ak0c6d7e8f9a)
        ("currency_rates", CurrencyRate.__table__),
        # Fitnes zal (ff3a4b5c6d7e): tariflar → abonementlar → muzlatish/tashrif/tasdiq
        ("fitness_settings", fitness_models.FitnessSetting.__table__),
        ("fitness_tariffs", fitness_models.FitnessTariff.__table__),
        ("fitness_trainers", fitness_models.FitnessTrainer.__table__),
        ("fitness_members", fitness_models.FitnessMember.__table__),
        ("fitness_expenses", fitness_models.FitnessExpense.__table__),
        # `fitness_approvals.subscription_id` → abonement: abonement oldin
        ("fitness_subscriptions", fitness_models.FitnessSubscription.__table__),
        ("fitness_approvals", fitness_models.FitnessApproval.__table__),
        # `fitness_salaries.expense_id` → xarajat: xarajat oldin (yuqorida)
        ("fitness_salaries", fitness_models.FitnessSalary.__table__),
        ("fitness_freezes", fitness_models.FitnessFreeze.__table__),
        ("fitness_visits", fitness_models.FitnessVisit.__table__),
        ("fitness_shifts", fitness_models.FitnessShift.__table__),
        ("fitness_schedules", fitness_models.FitnessSchedule.__table__),
        ("fitness_sessions", fitness_models.FitnessSession.__table__),
        ("fitness_attendance", fitness_models.FitnessAttendance.__table__),
        ("fitness_tariff_requests", fitness_models.FitnessTariffRequest.__table__),
        # bir martalik mijoz (fo2d3e4f5a6b) — `sales`, `fitness_shifts`, `users` dan keyin
        ("fitness_guest_visits", fitness_models.FitnessGuestVisit.__table__),
        # Nasiya tovar tamg'alari (ji2f3a4b5c6d) — 1 tovar → cheksiz tamg'a
        ("nasiya_product_tags", ProductTag.__table__),
        # Ovoz egasi izi (kj3a4b5c6d7e) — speaker verification
        ("user_voiceprints", UserVoiceprint.__table__),
    )


async def ensure_runtime_tables(eng: AsyncEngine) -> bool:
    """Migratsiya o'tmasa ham kerakli jadvallar mavjud bo'lsin (create_all kabi,
    lekin tanlab). Yangi jadval `_runtime_tables()`ga qo'shiladi. `product_expiry`
    hozir yaratilgan bo'lsa — eski products ustunlaridagi sanalar nusxalanadi."""
    try:
        async with eng.begin() as conn:
            for name, table in _runtime_tables():
                exists = (await conn.execute(text("SELECT to_regclass(:n)"),
                                             {"n": f"public.{name}"})).scalar()
                if exists:
                    continue
                await conn.run_sync(lambda sc, t=table: t.create(sc, checkfirst=True))
                if name != "product_expiry":
                    continue
                # Eski tovar darajasidagi sanalar (migratsiya hali o'tmagan bo'lsa) — yo'qolmasin
                have = (await conn.execute(text(
                    "SELECT count(*) FROM information_schema.columns WHERE table_schema = 'public' "
                    "AND table_name = 'products' AND column_name IN ('production_date','end_date')"))).scalar()
                if int(have or 0) == 2:
                    await conn.execute(text(
                        "INSERT INTO product_expiry (product_id, branch_id, company_id, production_date, end_date) "
                        "SELECT p.id, NULL, p.company_id, p.production_date, p.end_date FROM products p "
                        "WHERE (p.production_date IS NOT NULL OR p.end_date IS NOT NULL) "
                        "AND NOT EXISTS (SELECT 1 FROM product_expiry pe "
                        "WHERE pe.product_id = p.id AND pe.branch_id IS NULL)"))
        return True
    except Exception as e:  # noqa: BLE001
        _log.warning("runtime jadvali kafolatlanmadi: %s", str(e).splitlines()[0][:160])
        return False

_RUNTIME_SQL = text(
    "SELECT c.table_name, c.column_name FROM information_schema.columns c "
    "JOIN information_schema.tables t ON t.table_schema = c.table_schema AND t.table_name = c.table_name "
    "WHERE c.table_schema = 'public' AND t.table_type = 'BASE TABLE' AND c.table_name = ANY(:tables)"
)


async def missing_runtime_columns(conn) -> list[tuple[str, str]]:
    """Mavjud jadvallarda yo'q bo'lgan ustunlar — [(jadval, ustun), ...].
    Jadvallari hali yo'q (yangi baza) — ro'yxat bo'sh: ularni create_all yaratadi."""
    if not RUNTIME_COLUMNS:
        return []
    tables = sorted({t for t, _, _ in RUNTIME_COLUMNS})
    rows = (await conn.execute(_RUNTIME_SQL, {"tables": tables})).all()
    present = {(r[0], r[1]) for r in rows}
    return [(t, c) for t, c, _ in RUNTIME_COLUMNS if (t, c) not in present]


async def ensure_runtime_columns(eng: AsyncEngine) -> bool:
    """Runtime sxema kafolati: kerakli jadvallar (RUNTIME_TABLES) va ustunlar
    (RUNTIME_COLUMNS) mavjud bo'lsin, eskirganlari (RUNTIME_DROPS) o'chirilsin.
    Jadval yaratish muvaffaqiyatsiz bo'lsa ham ustunlar tekshiriladi.
    True — hammasi joyida; False — bir qismi bajarilmadi (xato log'da)."""
    tables_ok = await ensure_runtime_tables(eng)
    try:
        async with eng.begin() as conn:
            missing = await missing_runtime_columns(conn)
            for table, column in missing:
                col_type = next(d for t, c, d in RUNTIME_COLUMNS if (t, c) == (table, column))
                await conn.execute(text(f'ALTER TABLE "{table}" ADD COLUMN IF NOT EXISTS "{column}" {col_type}'))
            for table, column in RUNTIME_DROPS:
                await conn.execute(text(f'ALTER TABLE "{table}" DROP COLUMN IF EXISTS "{column}"'))
        return tables_ok
    except Exception as e:  # noqa: BLE001
        _log.warning("runtime ustunlari kafolatlanmadi: %s", str(e).splitlines()[0][:160])
        return False


_runtime_ensured: set[int] = set()
_runtime_ensure_lock = asyncio.Lock()


async def ensure_tenant_runtime(tenant_id: int) -> None:
    """So'rov yo'li: tenantning runtime ustunlari har JARAYONDA bir marta
    tekshiriladi. Startdagi migratsiya o'tkazib yuborilgan bo'lsa ham birinchi
    so'rovning o'zida tuzaladi; keyingi so'rovlarda faqat set tekshiruvi."""
    if tenant_id in _runtime_ensured:
        return
    async with _runtime_ensure_lock:
        if tenant_id in _runtime_ensured:
            return
        try:
            eng = await tenant_engine(tenant_id)
            ok = await ensure_runtime_columns(eng)
        except LookupError:
            raise
        except Exception:  # noqa: BLE001 — baza yo'q bo'lsa sessiya o'zi xato beradi
            _log.warning("tenant %s: runtime tekshiruvi o'tmadi — keyingi so'rov qayta urinadi", tenant_id)
            return
        if ok:
            _runtime_ensured.add(tenant_id)


async def ensure_company_row(tenant: Tenant) -> None:
    """Tenant bazasida o'z kompaniya qatori (id = tenant id) bo'lsin."""
    eng = _engine_for(tenant)
    async with eng.begin() as conn:
        row = (await conn.execute(text("SELECT id FROM companies WHERE id = :id"), {"id": tenant.id})).first()
        if row is None:
            # Faoliyat turi markaziy ko'zgudan (tenants.business_type) olinadi — baza
            # qayta tayyorlansa ham oshxona oshxona bo'lib qoladi. Ustun hali yo'q
            # bo'lsa (runtime kafolati o'tmagan eski baza) — ustunsiz yoziladi.
            cols = {r[0] for r in (await conn.execute(text(
                "SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' "
                "AND table_name = 'companies'"))).all()}
            has_bt = "business_type" in cols
            has_1c = "onec_enabled" in cols
            # 1C bayrog'i markaziy ko'zgudan (`tenants.onec_enabled`): FITNES uchun o'chiq
            onec = bool(getattr(tenant, "onec_enabled", True))
            if has_bt and has_1c:
                await conn.execute(text(
                    "INSERT INTO companies (id, name, base_url, asl_belgi_token, business_type, onec_enabled, created_at) "
                    "VALUES (:id, :name, '', '', :bt, :onec, now()) ON CONFLICT (id) DO NOTHING"),
                    {"id": tenant.id, "name": tenant.name,
                     "bt": getattr(tenant, "business_type", None) or "RETAIL", "onec": onec})
            elif has_bt:
                await conn.execute(text(
                    "INSERT INTO companies (id, name, base_url, asl_belgi_token, business_type, created_at) "
                    "VALUES (:id, :name, '', '', :bt, now()) ON CONFLICT (id) DO NOTHING"),
                    {"id": tenant.id, "name": tenant.name, "bt": getattr(tenant, "business_type", None) or "RETAIL"})
            else:
                await conn.execute(text(
                    "INSERT INTO companies (id, name, base_url, asl_belgi_token, created_at) "
                    "VALUES (:id, :name, '', '', now()) ON CONFLICT (id) DO NOTHING"),
                    {"id": tenant.id, "name": tenant.name})
        await conn.execute(text(
            "SELECT setval(pg_get_serial_sequence('companies','id'), GREATEST((SELECT max(id) FROM companies), 1))"))


# Indeks yaratish kassalarni bloklab qo'ymasin:
#  - mavjud (to'la) bazada CONCURRENTLY — jadval yozuvga ochiq qoladi;
#  - qisqa `lock_timeout` — navbatda osilib turmaydi, keyingi startda qayta uriniladi.
CONCURRENT_INDEXES = os.getenv("TENANT_CONCURRENT_INDEXES", "1").strip() not in ("0", "false", "False", "")
INDEX_LOCK_TIMEOUT = os.getenv("TENANT_INDEX_LOCK_TIMEOUT", "3s").strip() or "3s"

_INDEX_CREATE_RE = re.compile(r"^(CREATE\s+(?:UNIQUE\s+)?INDEX\s+)(?!CONCURRENTLY)", re.I)


def concurrent_index_statement(stmt: str) -> str:
    """`CREATE INDEX …` → `CREATE INDEX CONCURRENTLY …` (bor bo'lsa tegmaydi)."""
    return _INDEX_CREATE_RE.sub(lambda m: m.group(1) + "CONCURRENTLY ", stmt.strip(), count=1)


_INDEX_NAME_RE = re.compile(r"CREATE\s+(?:UNIQUE\s+)?INDEX\s+(?:CONCURRENTLY\s+)?(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z0-9_]+)", re.I)


def index_name_of(stmt: str) -> Optional[str]:
    m = _INDEX_NAME_RE.match(stmt.strip())
    return m.group(1) if m else None


def missing_index_statements(statements, present: set[str]) -> list[str]:
    """Faqat hali yo'q indekslar. Nomi o'qilmagani ehtiyot uchun qoladi —
    `IF NOT EXISTS` baribir uni zararsiz qiladi."""
    return [s for s in statements if (index_name_of(s) or "") not in present]


class TenantState(NamedTuple):
    """Tenant bazasining holati — BITTA ulanishda o'qiladi."""
    has_users: bool
    has_version: bool
    has_companies: bool
    indexes: set[str]
    versions: set[str]
    company_row: bool
    max_company_id: int
    seq_last: Optional[int]


_STATE_SQL = text(
    "SELECT to_regclass('public.users') IS NOT NULL,"
    "       to_regclass('public.alembic_version') IS NOT NULL,"
    "       to_regclass('public.companies') IS NOT NULL,"
    "       coalesce((SELECT array_agg(indexname::text) FROM pg_indexes WHERE schemaname='public'), ARRAY[]::text[])"
)
_STATE_SQL_2 = text(
    "SELECT coalesce((SELECT array_agg(version_num::text) FROM alembic_version), ARRAY[]::text[]),"
    "       (SELECT count(*) FROM companies WHERE id = :tid),"
    "       (SELECT coalesce(max(id), 0) FROM companies),"
    "       (SELECT s.last_value FROM pg_sequences s"
    "         WHERE s.schemaname = split_part(pg_get_serial_sequence('public.companies','id'), '.', 1)"
    "           AND s.sequencename = split_part(pg_get_serial_sequence('public.companies','id'), '.', 2))"
)


async def read_tenant_state(conn, tenant_id: int) -> TenantState:
    """Migratsiya, kompaniya qatori va indekslar — bir (ko'pi bilan ikki) so'rovda."""
    row = (await conn.execute(_STATE_SQL)).first()
    has_users, has_ver, has_companies = bool(row[0]), bool(row[1]), bool(row[2])
    indexes = set(row[3] or [])
    versions: set[str] = set()
    company_row, max_id, seq_last = False, 0, None
    if has_ver and has_companies:
        r2 = (await conn.execute(_STATE_SQL_2, {"tid": tenant_id})).first()
        versions = set(r2[0] or [])
        company_row = bool(r2[1])
        max_id = int(r2[2] or 0)
        seq_last = int(r2[3]) if r2[3] is not None else None
    return TenantState(has_users, has_ver, has_companies, indexes, versions, company_row, max_id, seq_last)


async def drop_invalid_indexes(eng, names: set) -> set:
    """Yarmi qurilib uzilib qolgan indekslarni tashlaydi.

    `CREATE INDEX CONCURRENTLY` uzilsa, Postgres'da YAROQSIZ indeks qoladi:
    u pg_indexes da ko'rinadi (ya'ni «bor» deb hisoblanadi), lekin ishlatilmaydi.
    Shuning uchun oldin tashlanadi — keyin quyida qaytadan quriladi."""
    if not names:
        return set()
    try:
        async with eng.connect() as conn:
            conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
            bad = {r[0] for r in (await conn.execute(text(
                "SELECT c.relname FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'public' AND NOT i.indisvalid AND c.relname = ANY(:names)"),
                {"names": list(names)})).all()}
            for name in bad:
                await conn.execute(text(f'DROP INDEX CONCURRENTLY IF EXISTS "{name}"'))
            return bad
    except Exception as e:  # noqa: BLE001 — tozalay olmasak, indeks shunchaki qolaveradi
        print(f"[!] yaroqsiz indekslarni tozalab bo'lmadi: {e}")
        return set()


async def apply_indexes(tenant: Tenant, eng, statements, present: set, fresh: bool = False) -> None:
    """Yetishmagan indekslarni yaratadi — kassalarni bloklamasdan.

    Yangi (bo'sh) bazada oddiy yo'l bilan: tez va hech kimga xalaqit bermaydi.
    Ishlayotgan bazada esa CONCURRENTLY, qisqa `lock_timeout` bilan: jadval
    yozuvga ochiq qoladi, navbatda osilib turilmaydi. Yaratilmay qolgani
    xato emas — keyingi startda (yoki fon tekshiruvida) qayta uriniladi."""
    invalid = await drop_invalid_indexes(eng, {index_name_of(s) or "" for s in statements})
    pending = missing_index_statements(statements, present - invalid)
    if not pending:
        return
    concurrent = CONCURRENT_INDEXES and not fresh
    try:
        async with eng.connect() as conn:
            conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
            # Katta jadvalda indeks qurish daqiqalar olishi mumkin — umumiy
            # statement_timeout (config/timezone.py) shu ulanishda o'chiriladi
            await conn.execute(text("SET statement_timeout = 0"))
            if concurrent:
                await conn.execute(text(f"SET lock_timeout = '{INDEX_LOCK_TIMEOUT}'"))
            for stmt in pending:
                sql = concurrent_index_statement(stmt) if concurrent else stmt
                try:
                    await conn.execute(text(sql))
                except Exception as e:  # noqa: BLE001
                    print(f"[!] tenant {tenant.id}: index skipped ({index_name_of(stmt)}): {e}")
    except Exception as e:  # noqa: BLE001
        print(f"[!] tenant {tenant.id}: indekslar qo'llanmadi: {e}")


async def stamp_tenant_schema(tenant: Tenant, version: Optional[str]) -> None:
    """Tenant bazasi qaysi migratsiyada turganini markaziy bazaga yozadi —
    faqat o'zgargan bo'lsa. Keyingi startda shu belgi tufayli bazaga
    umuman ulanilmaydi."""
    if not version or getattr(tenant, "schema_version", None) == version:
        return
    try:
        async with control_engine.begin() as conn:
            await conn.execute(
                text("UPDATE tenants SET schema_version = :v WHERE id = :id AND schema_version IS DISTINCT FROM :v"),
                {"v": version, "id": tenant.id})
        tenant.schema_version = version
        cached = _tenant_cache.get(tenant.id)
        if cached is not None and cached is not tenant:
            cached.schema_version = version
    except Exception as e:  # noqa: BLE001 — belgi yozilmasa, keyingi start tekshiradi
        print(f"[!] tenant {tenant.id}: sxema belgisi yozilmadi: {e}")


async def ensure_tenant_database(tenant: Tenant, scale_indexes=None, existing_dbs: Optional[set[str]] = None) -> bool:
    """Baza yo'q bo'lsa yaratadi, migratsiya qiladi, kompaniya qatorini ta'minlaydi.
    True — baza yangi yaratildi.

    Tayyor bazada butun tekshiruv BITTA ulanish va ikkita so'rovga tushadi:
    migratsiya raqami, kompaniya qatori va indekslar birga o'qiladi, hech
    narsa yozilmaydi. Migratsiya, kompaniya qatori yoki indeks haqiqatan
    yetishmasagina qo'shimcha ish bajariladi.

    [existing_dbs] berilsa (startup bitta so'rov bilan oladi), bazaning borligi
    shu ro'yxatdan bilinadi — har tenant uchun alohida `postgres` bazasiga
    ulanish shart bo'lmaydi.
    """
    if existing_dbs is not None and url_parts(tenant.url)["database"] in existing_dbs:
        created = False
    else:
        created = await create_database_if_missing(tenant.url)
    eng = _engine_for(tenant)

    state: Optional[TenantState] = None
    if not created:
        async with eng.connect() as conn:
            state = await read_tenant_state(conn, tenant.id)

    migration_error: Optional[Exception] = None
    if state is None or not state.has_version or not schema_at_head(state.versions):
        try:
            await migrate_database(tenant.url)
        except Exception as e:  # noqa: BLE001
            # Ma'lumotli bazada migratsiya o'tmasa ham ish davom etadi: pastdagi
            # runtime kafolati ustunlarni qo'shadi, Alembic keyingi startda qayta urinadi.
            migration_error = e
            _log.warning("tenant %s: migratsiya o'tmadi (runtime kafolati davom etadi): %s",
                         tenant.id, str(e).splitlines()[0][:200])
        async with eng.connect() as conn:
            state = await read_tenant_state(conn, tenant.id)

    if not state.has_companies:
        # Sxema umuman yo'q — jim davom etib bo'lmaydi: kompaniya qatori yozilmaydi,
        # har so'rov «relation does not exist» bilan yiqiladi. Sababi aniq aytiladi;
        # kompaniya yaratish shu xatoni ko'rsatadi, startup keyingi safar qayta urinadi.
        raise RuntimeError(
            f"tenant {tenant.id} ({tenant.db_name}) bazasida sxema yo'q — migratsiya o'tmadi: "
            f"{str(migration_error or 'noma’lum sabab').splitlines()[0][:300]}")

    # Himoya qatlami: migratsiya yarim qolgan bo'lsa ham (uzilgan deploy,
    # o'tkazib yuborilgan fayl) RUNTIME_COLUMNS idempotent ALTER bilan
    # kafolatlanadi. Yangi oddiy ustunlar shu ro'yxatga qo'shilib boradi.
    columns_ok = await ensure_runtime_columns(eng)

    # Kompaniya qatori: yo'q bo'lsa yoziladi; ketma-ketlik orqada qolgan
    # bo'lsa to'g'rilanadi. Tayyor bazada bu yerda YOZUV bo'lmaydi.
    if not state.company_row or (state.seq_last is not None and state.seq_last < state.max_company_id):
        await ensure_company_row(tenant)

    if scale_indexes:
        await apply_indexes(tenant, eng, scale_indexes, state.indexes, fresh=created)

    # Belgini faqat sxema haqiqatan joyida bo'lganda yangilaymiz — aks holda
    # keyingi startda bu tenant yana to'liq tekshiruvdan o'tadi.
    if state.has_version and schema_at_head(state.versions) and columns_ok:
        await stamp_tenant_schema(tenant, alembic_head())
    return created


_log = logging.getLogger("tenancy")
DB_NAME_RE = re.compile(r"^[a-z0-9_]{1,63}$")


def forget_tenant_engine(tenant_id: int) -> AsyncEngine | None:
    """Tenantning ulanish havzasini keshdan olib tashlaydi (o'chirish oldidan); dispose chaqiruvchida."""
    _makers.pop(tenant_id, None)
    return _engines.pop(tenant_id, None)


async def tenant_database_size(tenant: Tenant) -> int | None:
    """Bazaning diskdagi hajmi (bayt); baza yo'q yoki server javob bermasa None."""
    eng = create_async_engine(url_with_database(CONTROL_DATABASE_URL, "postgres"), isolation_level="AUTOCOMMIT")
    try:
        async with eng.connect() as conn:
            row = (await conn.execute(text("SELECT pg_database_size(datname) FROM pg_database WHERE datname = :n"),
                                      {"n": tenant.db_name})).first()
            return int(row[0]) if row else None
    except Exception:  # noqa: BLE001
        return None
    finally:
        await eng.dispose()


async def drop_tenant_database(db_name: str) -> bool:
    """Tenant bazasini serverdan butunlay o'chiradi: avval unga ulangan hamma sessiya uziladi, keyin
    `DROP DATABASE … WITH (FORCE)` (PostgreSQL 13+); eski serverda oddiy DROP. Baza yo'q bo'lsa False."""
    if not DB_NAME_RE.match(db_name or ""):
        raise ValueError(f"baza nomi noto'g'ri: {db_name!r}")
    if db_name in ("postgres", "template0", "template1") or db_name == url_parts(CONTROL_DATABASE_URL).get("database"):
        raise ValueError(f"bu bazani o'chirib bo'lmaydi: {db_name}")
    eng = create_async_engine(url_with_database(CONTROL_DATABASE_URL, "postgres"), isolation_level="AUTOCOMMIT")
    try:
        async with eng.connect() as conn:
            exists = (await conn.execute(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": db_name})).first()
            if not exists:
                return False
            await conn.execute(text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = :n AND pid <> pg_backend_pid()"),
                {"n": db_name})
            try:
                await conn.execute(text(f'DROP DATABASE "{db_name}" WITH (FORCE)'))
            except Exception as e:  # noqa: BLE001 — PostgreSQL < 13: FORCE yo'q
                if "syntax error" not in str(e).lower() and "force" not in str(e).lower():
                    raise
                await conn.execute(text(f'DROP DATABASE "{db_name}"'))
            return True
    finally:
        await eng.dispose()


async def delete_tenant(tenant_id: int, *, deleted_by: str = "", note: str = "", drop_database: bool = True) -> dict:
    """Kompaniyani butunlay o'chirish — faqat shu tenantga tegadi:
    1) markaziy yozuv `deleting` holatiga o'tadi (yangi so'rovlar shu zahoti rad etiladi),
    2) uning ulanish havzasi yopiladi,
    3) markaziy indekslar (user_index, token_index) dan uning qatorlari o'chadi,
    4) bazasi serverdan o'chiriladi (`drop_database`),
    5) markaziy yozuv `deleted` holatida qoladi — id qayta ishlatilmaydi, kim/qachon o'chirgani yozilgan.
    Boshqa tenantlarning bazalari, markaziy MXIK / dastur versiyalari / SUPERADMIN hisoblari tegilmaydi."""
    async with control_session() as s:
        t = (await s.execute(select(Tenant).where(Tenant.id == tenant_id))).scalar_one_or_none()
        if t is None:
            raise LookupError(f"tenant {tenant_id} topilmadi")
        if t.status == "deleted":
            raise LookupError(f"tenant {tenant_id} allaqachon o'chirilgan")
        t.status = "deleting"
        await s.commit()
        db_name = t.db_name
    _tenant_cache.pop(tenant_id, None)
    eng = forget_tenant_engine(tenant_id)
    if eng is not None:
        try:
            await eng.dispose()
        except Exception:  # noqa: BLE001
            pass
    result = {"tenant_id": tenant_id, "db_name": db_name, "dropped": False, "index_rows": 0}
    async with control_session() as s:
        r1 = await s.execute(delete(UserIndex).where(UserIndex.tenant_id == tenant_id))
        r2 = await s.execute(delete(TokenIndex).where(TokenIndex.tenant_id == tenant_id))
        # xodimlarining passkey'lari (docs/PASSKEY.md) — kirish baribir rad etilardi (kompaniya nofaol), lekin qolmasin
        if (await s.execute(text("SELECT to_regclass('public.passkey_credentials')"))).scalar():
            await s.execute(text("DELETE FROM passkey_credentials WHERE owner_kind = 'TENANT' AND tenant_id = :t"),
                            {"t": tenant_id})
        await s.commit()
        result["index_rows"] = int((r1.rowcount or 0) + (r2.rowcount or 0))
    if drop_database:
        result["dropped"] = await drop_tenant_database(db_name)
    async with control_session() as s:
        t = (await s.execute(select(Tenant).where(Tenant.id == tenant_id))).scalar_one_or_none()
        if t is not None:
            t.status = "deleted"
            stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
            who = f" {deleted_by}" if deleted_by else ""
            t.note = (f"o'chirildi {stamp}{who}" + (f": {note}" if note else "") + (f" | {t.note}" if t.note else ""))[:500]
            await s.commit()
    await refresh_tenants(force=True)
    _log.warning("tenant %s (%s) deleted by %s: dropped=%s index_rows=%s", tenant_id, db_name, deleted_by or "?",
                 result["dropped"], result["index_rows"])
    return result


async def create_tenant(name: str, tenant_id: Optional[int] = None, db_url: Optional[str] = None,
                        note: Optional[str] = None, scale_indexes=None,
                        business_type: str = "RETAIL") -> Tenant:
    """Yangi kompaniya: markaziy yozuv + baza + migratsiya + companies qatori."""
    name = (name or "").strip()
    if not name:
        raise ValueError("kompaniya nomi bo'sh")
    async with control_session() as s:
        await _ensure_tenant_id_sequence(s, minimum_id=tenant_id or 0)
        if tenant_id is None:
            tenant_id = (await s.execute(text("SELECT nextval('tenants_id_seq')"))).scalar_one()
        exists = (await s.execute(select(Tenant).where(Tenant.id == tenant_id))).scalar_one_or_none()
        if exists is not None:
            raise ValueError(f"tenant {tenant_id} allaqachon bor ({exists.name})")
        t = Tenant(id=tenant_id, name=name, db_name=tenant_db_name(tenant_id), db_url=db_url, note=note,
                   business_type=business_type,
                   # FITNES 1C ga ulanmagan — bayroq o'chiq tug'iladi (egasining qarori 2026-12-04).
                   # Qolganlarida avvalgidek YOQILGAN.
                   onec_enabled=str(business_type or "RETAIL").upper() != "FITNESS")
        s.add(t)
        await s.commit()
        await s.refresh(t)
    _tenant_cache[t.id] = t
    await ensure_tenant_database(t, scale_indexes)
    return t


# Startda bir vaqtda nechta tenant tayyorlanadi. Ketma-ket qilinsa 50 ta
# kompaniyada start cho'ziladi; cheksiz qilinsa Postgres ulanishlari to'lib
# ketadi — shuning uchun oyna bilan.
PREPARE_CONCURRENCY = int(os.getenv("TENANT_PREPARE_CONCURRENCY", "8") or 8)
# Markaziy bazadagi sxema belgisi bosh migratsiyaga teng bo'lsa, tenant
# bazasiga startda ULANILMAYDI (0 — har doim tekshirilsin).
SKIP_VERIFIED = os.getenv("TENANT_SKIP_VERIFIED", "1").strip() not in ("0", "false", "False", "")
# O'tkazib yuborilganlari start tugagach, fon rejimida baribir tekshiriladi:
# baza qo'ldan tiklangan/orqaga surilgan bo'lsa, o'zi tuzatiladi.
VERIFY_AFTER_START = os.getenv("TENANT_VERIFY_AFTER_START", "1").strip() not in ("0", "false", "False", "")
# Fon tekshiruvi vazifasi — testlar va o'chirish uchun ko'rinadi.
verify_task: Optional["asyncio.Task"] = None


async def _existing_databases() -> Optional[set[str]]:
    """Serverdagi bazalar ro'yxati — bitta so'rov, har tenant uchun emas."""
    eng = create_async_engine(url_with_database(CONTROL_DATABASE_URL, "postgres"), isolation_level="AUTOCOMMIT")
    try:
        async with eng.connect() as conn:
            return {r[0] for r in (await conn.execute(text("SELECT datname FROM pg_database"))).all()}
    except Exception:  # noqa: BLE001 — bilolmasak, har tenant o'zi tekshiradi
        return None
    finally:
        await eng.dispose()


async def _prepare_tenants(tenants: list[Tenant], scale_indexes, existing_dbs) -> list[str]:
    """Ro'yxatni yonma-yon tayyorlaydi; har birining xatosi o'zida qoladi."""
    gate = asyncio.Semaphore(max(1, PREPARE_CONCURRENCY))

    async def prepare(t: Tenant) -> str:
        async with gate:
            try:
                created = await ensure_tenant_database(t, scale_indexes, existing_dbs=existing_dbs)
                return f"[+] tenant {t.id} «{t.name}» → {t.db_name}{' (yangi yaratildi)' if created else ''}"
            except Exception as e:  # noqa: BLE001
                return f"[!] tenant {t.id} «{t.name}» tayyorlanmadi: {e}"

    return list(await asyncio.gather(*(prepare(t) for t in tenants)))


async def verify_tenants(tenants: list[Tenant], scale_indexes=None) -> list[str]:
    """Startdan keyin, fon rejimida: belgisiga ko'ra o'tkazib yuborilgan
    bazalar haqiqatan joyidami. Hammasi joyida bo'lsa jim o'tadi; baza
    qo'ldan tiklangan yoki orqaga surilgan bo'lsa, shu yerda tuzaladi."""
    if not tenants:
        return []
    gate = asyncio.Semaphore(max(1, PREPARE_CONCURRENCY))
    problems: list[str] = []

    async def verify(t: Tenant) -> None:
        async with gate:
            try:
                async with _engine_for(t).connect() as conn:
                    state = await read_tenant_state(conn, t.id)
                if state.has_version and schema_at_head(state.versions) and state.company_row:
                    # Sxema joyida. Lekin SCALE_INDEXES ro'yxatiga yangi indeks qo'shilgan bo'lsa
                    # (ilgari bu holda hech qachon qurilmasdi), u shu yerda — fon rejimida,
                    # CONCURRENTLY — quriladi; hammasi bor bo'lsa jim o'tadi.
                    if scale_indexes and missing_index_statements(scale_indexes, state.indexes):
                        await apply_indexes(t, _engine_for(t), scale_indexes, state.indexes, fresh=False)
                    # Runtime ustunlari: migratsiya belgisi bosh bo'lsa ham ustun
                    # qo'shilmay qolgan bo'lishi mumkin (uzilgan deploy) — tekshirib tuzatamiz.
                    async with _engine_for(t).connect() as conn:
                        if await missing_runtime_columns(conn):
                            problems.append(f"[!] tenant {t.id} «{t.name}»: ustunlar yetishmayapti — tuzatilmoqda")
                            await ensure_tenant_database(t, scale_indexes)
                    return
                problems.append(f"[!] tenant {t.id} «{t.name}»: bazasi belgisiga mos emas — tayyorlanmoqda")
                await ensure_tenant_database(t, scale_indexes)
            except Exception as e:  # noqa: BLE001
                problems.append(f"[!] tenant {t.id} «{t.name}» tekshiruvi: {e}")

    await asyncio.gather(*(verify(t) for t in tenants))
    for line in problems:
        print(line)
    return problems


async def prepare_all_tenants(scale_indexes=None) -> list[Tenant]:
    """Startup: markaziy sxema + har tenant bazasi (yaratish/migratsiya).

    Ishning katta qismi startda umuman qilinmaydi: markaziy bazada har
    tenantning sxema belgisi turadi va u bosh migratsiyaga teng bo'lsa,
    tenant bazasiga ULANILMAYDI ham — tayyor kompaniya startga hech narsa
    qo'shmaydi. Qolganlari YONMA-YON tayyorlanadi (bir vaqtda
    [PREPARE_CONCURRENCY] tasi), har birining xatosi o'zida qoladi va
    ilovani to'xtatmaydi.

    Xavfsizlik uchun o'tkazib yuborilganlari start tugagach fon rejimida
    tekshiriladi ([VERIFY_AFTER_START]): baza qo'ldan tiklangan yoki
    orqaga surilgan bo'lsa, o'sha yerda tuzatiladi. Ikkalasini ham
    `TENANT_SKIP_VERIFIED=0` bilan o'chirish mumkin — u holda avvalgidek
    hamma tenant startda to'liq tekshiriladi.
    """
    global verify_task
    await ensure_control_schema()
    tenants = await list_tenants(active_only=False)
    active = [t for t in tenants if t.status == "active"]
    if not active:
        return tenants
    head = alembic_head()
    if SKIP_VERIFIED and head:
        settled = [t for t in active if getattr(t, "schema_version", None) == head]
    else:
        settled = []
    todo = [t for t in active if t not in settled]
    started = time.monotonic()
    existing = await _existing_databases() if todo else None
    for line in await _prepare_tenants(todo, scale_indexes, existing):
        print(line)
    took = time.monotonic() - started
    if settled:
        print(f"[+] {len(settled)} tenant sxema belgisi bo'yicha tayyor (bazaga ulanilmadi), "
              f"{len(todo)} tekshirildi ({took:.2f}s)")
    else:
        print(f"[+] {len(active)} tenant tayyor ({took:.2f}s, "
              f"bir vaqtda {min(len(active), max(1, PREPARE_CONCURRENCY))} tasi)")
    if settled and VERIFY_AFTER_START:
        verify_task = asyncio.create_task(verify_tenants(settled, scale_indexes))
    return tenants


# ---------- login → tenant ----------
class LoginTaken(Exception):
    """Login yoki email boshqa kompaniyada (yoki shu kompaniyada) allaqachon band."""

    def __init__(self, field: str, value: str, tenant_id: int):
        self.field, self.value, self.tenant_id = field, value, tenant_id
        super().__init__(self.message)

    @property
    def message(self) -> str:
        t = _tenant_cache.get(self.tenant_id)
        where = (t.name if t else None) or f"#{self.tenant_id}"
        what = "Login" if self.field == "username" else "Email"
        return f"{what} «{self.value}» «{where}» kompaniyasida band — yaratib bo'lmaydi, boshqasini tanlang"


def _norm_login(value: Optional[str]) -> str:
    return (value or "").strip().lower()


async def login_conflict(username: Optional[str], email: Optional[str], *,
                         tenant_id: Optional[int] = None, user_id: Optional[int] = None) -> Optional[tuple[str, int]]:
    """Markaziy indeks bo'yicha: login yoki email boshqa foydalanuvchiniki bo'lsa (`maydon`, tenant_id),
    bo'sh bo'lsa None. (tenant_id, user_id) — o'zining yozuvi, u to'qnashuv emas (tahrirlashda)."""
    uname, mail = _norm_login(username), _norm_login(email)
    if not uname and not mail:
        return None

    def mine(row: UserIndex) -> bool:
        return tenant_id is not None and row.tenant_id == tenant_id and row.user_id in (user_id, 0)

    async with control_session() as s:
        if uname:
            row = (await s.execute(select(UserIndex).where(UserIndex.username == uname))).scalar_one_or_none()
            if row is not None and not mine(row):
                return "username", row.tenant_id
        if mail:
            row = (await s.execute(select(UserIndex).where(UserIndex.email == mail).limit(1))).scalar_one_or_none()
            if row is not None and not mine(row):
                return "email", row.tenant_id
    return None


async def claim_login(username: str, email: Optional[str], tenant_id: int) -> None:
    """Yangi foydalanuvchi uchun login va emailni butun tizim bo'yicha band qiladi (yozuv `user_id = 0`
    bilan vaqtincha; foydalanuvchi yaratilgach `index_user` to'ldiradi, yaratilmasa `release_login`
    bo'shatadi). Band bo'lsa `LoginTaken`; ikki so'rov bir vaqtda kelsa unique cheklov ikkinchisini to'xtatadi."""
    uname, mail = _norm_login(username), _norm_login(email)
    if not uname:
        return
    conflict = await login_conflict(uname, mail)
    if conflict:
        raise LoginTaken(conflict[0], username if conflict[0] == "username" else (email or ""), conflict[1])
    async with control_session() as s:
        s.add(UserIndex(username=uname, email=mail or None, tenant_id=tenant_id, user_id=0))
        try:
            await s.commit()
        except IntegrityError:
            await s.rollback()
            again = await login_conflict(uname, mail)
            field, tid = again if again else ("username", tenant_id)
            raise LoginTaken(field, username if field == "username" else (email or ""), tid)


async def release_login(username: str, tenant_id: Optional[int] = None) -> None:
    """Yaratish yarim yo'lda to'xtasa — vaqtincha band qilingan login bo'shatiladi."""
    uname = _norm_login(username)
    if not uname:
        return
    async with control_session() as s:
        q = delete(UserIndex).where(UserIndex.username == uname, UserIndex.user_id == 0)
        if tenant_id is not None:
            q = q.where(UserIndex.tenant_id == tenant_id)
        await s.execute(q)
        await s.commit()


async def index_user(username: str, email: Optional[str], tenant_id: int, user_id: int, *, force: bool = False) -> bool:
    """login → tenant yozuvi. Yozuv yo'q — yaratiladi; shu foydalanuvchiniki (yoki `claim_login`
    qoldirgan vaqtinchalik) — yangilanadi; BOSHQA foydalanuvchiniki — tegilmaydi (False), `force`
    bo'lsa qayta ko'rsatiladi (login paytida eskirgan yozuvni tuzatish uchun)."""
    uname = _norm_login(username)
    if not uname:
        return False
    mail = _norm_login(email) or None
    async with control_session() as s:
        row = (await s.execute(select(UserIndex).where(UserIndex.username == uname))).scalar_one_or_none()
        if row is None:
            s.add(UserIndex(username=uname, email=mail, tenant_id=tenant_id, user_id=user_id))
        elif force or (row.tenant_id == tenant_id and row.user_id in (user_id, 0)):
            row.email = mail
            row.tenant_id = tenant_id
            row.user_id = user_id
        else:
            return False
        try:
            await s.commit()
        except IntegrityError:  # email boshqa yozuvda band — loginni saqlab, emailsiz yozamiz
            await s.rollback()
            row = (await s.execute(select(UserIndex).where(UserIndex.username == uname))).scalar_one_or_none()
            if row is None:
                s.add(UserIndex(username=uname, email=None, tenant_id=tenant_id, user_id=user_id))
            else:
                row.tenant_id, row.user_id = tenant_id, user_id
            await s.commit()
    return True


async def reindex_user(old_username: Optional[str], username: str, email: Optional[str], tenant_id: int, user_id: int) -> None:
    """Login/email o'zgarganda: eski login yozuvi (shu foydalanuvchiniki bo'lsa) o'chadi, yangisi yoziladi."""
    old = _norm_login(old_username)
    new = _norm_login(username)
    if old and old != new:
        async with control_session() as s:
            await s.execute(delete(UserIndex).where(
                UserIndex.username == old, UserIndex.tenant_id == tenant_id, UserIndex.user_id == user_id))
            await s.commit()
    await index_user(username, email, tenant_id, user_id)


LOGIN_INDEX_LOCK_KEY = 85014404766543
login_duplicates: dict[str, list[int]] = {}   # "login" / "email" → tenantlar (oxirgi tekshiruv)
login_index_checked_at: Optional[datetime] = None


async def rebuild_user_index() -> dict:
    """Hamma kompaniya bazasini aylanib indeksni to'ldiradi (yo'q yozuvlar qo'shiladi, borlari
    tegilmaydi) va takror login/emaillarni topadi: {"dup": {...}, "users": n, "indexed": m}."""
    global login_duplicates, login_index_checked_at
    seen_user: dict[str, list[int]] = {}
    seen_mail: dict[str, list[int]] = {}
    rows: list[tuple[str, Optional[str], int, int]] = []
    for t in await list_tenants():
        try:
            eng = _engine_for(t)
            async with eng.connect() as conn:
                found = (await conn.execute(text("SELECT id, username, email FROM users"))).all()
        except Exception as e:  # noqa: BLE001 — bitta baza ochilmasa qolganlari tekshiriladi
            print(f"[!] login indeksi: tenant {t.id} o'qilmadi: {e}")
            continue
        for uid, uname, mail in found:
            u, m = _norm_login(uname), _norm_login(mail)
            if u:
                seen_user.setdefault(u, []).append(t.id)
                rows.append((u, m or None, t.id, int(uid)))
            if m:
                seen_mail.setdefault(m, []).append(t.id)
    added = 0
    async with control_session() as s:
        have = {r.username for r in (await s.execute(select(UserIndex))).scalars().all()}
        for u, m, tid, uid in rows:
            if u in have:
                continue
            have.add(u)
            s.add(UserIndex(username=u, email=m if m not in seen_mail or len(seen_mail[m]) == 1 else None, tenant_id=tid, user_id=uid))
            added += 1
        try:
            await s.commit()
        except IntegrityError:
            await s.rollback()
    dup = {f"login {u}": tids for u, tids in seen_user.items() if len(set(tids)) > 1}
    dup.update({f"email {m}": tids for m, tids in seen_mail.items() if len(set(tids)) > 1})
    login_duplicates = dup
    login_index_checked_at = datetime.now()
    return {"dup": dup, "users": len(rows), "indexed": added}


async def rebuild_user_index_logged() -> None:
    """Startda fonda: bir jarayon (advisory lock) indeksni to'ldiradi va takrorlarni logga yozadi."""
    try:
        async with control_engine.connect() as lock_conn:
            lock_conn = await lock_conn.execution_options(isolation_level="AUTOCOMMIT")
            got = bool((await lock_conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOGIN_INDEX_LOCK_KEY})).scalar())
            if not got:
                return
            try:
                res = await rebuild_user_index()
            finally:
                try:
                    await lock_conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOGIN_INDEX_LOCK_KEY})
                except Exception:  # noqa: BLE001
                    pass
        if res["dup"]:
            print(f"[!] Takror loginlar (bir nom bir nechta kompaniyada): " + "; ".join(f"{k} → {v}" for k, v in res["dup"].items()))
        print(f"[+] Login indeksi: {res['users']} foydalanuvchi, {res['indexed']} yangi yozuv")
    except Exception as e:  # noqa: BLE001
        print(f"[!] Login indeksini qurib bo'lmadi: {e}")


async def lookup_user_tenant(login: str) -> Optional[int]:
    """Indeks bo'yicha: login yoki email → tenant id."""
    key = (login or "").strip().lower()
    if not key:
        return None
    async with control_session() as s:
        row = (await s.execute(
            select(UserIndex).where((UserIndex.username == key) | (UserIndex.email == key)).limit(1)
        )).scalar_one_or_none()
    return row.tenant_id if row else None


async def scan_user_tenant(login: str) -> Optional[tuple[int, int, Optional[str]]]:
    """Indeksda yo'q bo'lsa: hamma tenant bazasini aylanib qidiradi.
    (tenant_id, user_id, email) yoki None."""
    key = (login or "").strip()
    if not key:
        return None
    for t in await list_tenants():
        try:
            eng = _engine_for(t)
            async with eng.connect() as conn:
                row = (await conn.execute(text(
                    "SELECT id, email FROM users WHERE username = :u OR email = :u LIMIT 1"), {"u": key})).first()
            if row is not None:
                await index_user(key, row[1], t.id, row[0], force=True)
                return t.id, row[0], row[1]
        except Exception:  # noqa: BLE001
            continue
    return None


async def resolve_login_tenant(login: str) -> Optional[int]:
    tid = await lookup_user_tenant(login)
    if tid is not None:
        return tid
    found = await scan_user_tenant(login)
    return found[0] if found else None


async def get_control_user(login: str) -> Optional[ControlUser]:
    key = (login or "").strip()
    if not key:
        return None
    async with control_session() as s:
        return (await s.execute(
            select(ControlUser).where((ControlUser.username == key) | (ControlUser.email == key)).limit(1)
        )).scalar_one_or_none()


async def get_control_user_by_id(user_id: int) -> Optional[ControlUser]:
    async with control_session() as s:
        return (await s.execute(select(ControlUser).where(ControlUser.id == user_id))).scalar_one_or_none()


async def index_token(token: str, tenant_id: int, user_id: int, expires_at: Optional[datetime]) -> None:
    async with control_session() as s:
        row = (await s.execute(select(TokenIndex).where(TokenIndex.token == token))).scalar_one_or_none()
        if row is None:
            s.add(TokenIndex(token=token, tenant_id=tenant_id, user_id=user_id, expires_at=expires_at))
        else:
            row.tenant_id, row.user_id, row.expires_at = tenant_id, user_id, expires_at
        await s.commit()


_token_tenant_cache: dict[str, int] = {}


async def lookup_token_tenant(token: str) -> Optional[int]:
    """Legacy token → tenant: kesh → markaziy indeks → tenantlarni aylanish."""
    if not token:
        return None
    tid = _token_tenant_cache.get(token)
    if tid is not None:
        return tid
    async with control_session() as s:
        row = (await s.execute(select(TokenIndex).where(TokenIndex.token == token))).scalar_one_or_none()
    if row is not None:
        _token_tenant_cache[token] = row.tenant_id
        return row.tenant_id
    for t in await list_tenants():
        try:
            eng = _engine_for(t)
            async with eng.connect() as conn:
                found = (await conn.execute(text(
                    "SELECT user_id, expires_in FROM access_tokens WHERE access_token = :t LIMIT 1"), {"t": token})).first()
            if found is not None:
                _token_tenant_cache[token] = t.id
                await index_token(token, t.id, found[0], found[1])
                return t.id
        except Exception:  # noqa: BLE001
            continue
    return None
