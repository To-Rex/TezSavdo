import asyncio
import os
from logging.config import fileConfig

from dotenv import load_dotenv
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context

load_dotenv()

# exFAT diskda macOS yaratadigan ._*.py fayllar Alembic revision skanerini
# buzadi ("source code string cannot contain null bytes") — tozalab yuboramiz
_versions_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "versions")
if os.path.isdir(_versions_dir):
    for _f in os.listdir(_versions_dir):
        if _f.startswith("._"):
            try:
                os.remove(os.path.join(_versions_dir, _f))
            except OSError:
                pass

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Manzil: dasturdan berilgan bo'lsa (tenant bazalari — config/tenancy.py
# har baza uchun sqlalchemy.url ni o'rnatadi) shu; aks holda env dan
# (CONTROL_DATABASE_URL yoki DATABASE_URL — CLI `alembic upgrade` uchun).
if not (config.get_main_option("sqlalchemy.url") or "").strip():
    db_url = os.getenv("CONTROL_DATABASE_URL", "") or os.getenv("DATABASE_URL", "")
    if db_url:
        if db_url.startswith("postgresql://"):
            db_url = "postgresql+asyncpg://" + db_url[len("postgresql://"):]
        config.set_main_option("sqlalchemy.url", db_url.replace("%", "%%"))

# Interpret the config file for Python logging (do NOT disable existing loggers).
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# Import all models so Alembic can detect them
import apps  # noqa: F401, E402
from apps.base.models import Base  # noqa: E402

# Set the target metadata for autogenerate support
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Run migrations in 'online' mode with async engine."""
    # Migratsiya kassalar navbatida osilib qolmasin: jadval band bo'lsa,
    # qulfni cheksiz kutish o'rniga tez xato beradi (ishning o'z davomiyligi
    # cheklanmaydi — faqat QULF KUTISH vaqti). Ulanish darajasida beriladi,
    # chunki migratsiya ichida `SET` qilish tranzaksiyani ochib yuboradi.
    lock_timeout = os.getenv("MIGRATION_LOCK_TIMEOUT", "5s").strip()
    connect_args = {}
    if lock_timeout and lock_timeout not in ("0", "none", "off"):
        connect_args = {"server_settings": {"lock_timeout": lock_timeout}}
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        connect_args=connect_args,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
