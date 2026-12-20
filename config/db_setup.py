"""Setup sahifasi (/setup): MARKAZIY (control) baza manzilini sozlash.

Multi-tenant rejimda ilova bitta manzil bilan ishga tushadi —
CONTROL_DATABASE_URL (MXMarket). Tenant bazalari shu serverda
`company_<id>_db` nomi bilan turadi. Bu modul o'sha manzilni .env ga
yozadi, ulanishni tekshiradi va ilovani qayta bog'laydi.
"""
import os

import asyncpg

import config.database as _db
from config import tenancy


def _parse_db_url(url: str) -> dict:
    if not url:
        return {}
    try:
        parts = tenancy.url_parts(url)
        parts["port"] = str(parts["port"])
        return parts
    except Exception:
        return {}


async def test_connection(
    host: str, port: int, user: str, password: str, database: str
) -> tuple[bool, str | None]:
    try:
        conn = await asyncpg.connect(
            host=host, port=port, user=user, password=password, database=database, timeout=10,
        )
        await conn.close()
        return True, None
    except Exception as e:
        return False, str(e)


def build_db_url(host: str, port: int, user: str, password: str, database: str) -> str:
    return tenancy.build_url(host, int(port), user, password, database)


def save_db_url(host: str, port: int, user: str, password: str, database: str) -> str:
    """CONTROL_DATABASE_URL (va moslik uchun DATABASE_URL) ni .env ga yozadi."""
    db_url = build_db_url(host, port, user, password, database)
    env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")

    lines: list[str] = []
    if os.path.exists(env_path):
        with open(env_path, "r") as f:
            lines = f.readlines()

    for key in ("CONTROL_DATABASE_URL", "DATABASE_URL"):
        found = False
        for i, line in enumerate(lines):
            if line.strip().startswith(key + "="):
                lines[i] = f"{key}={db_url}\n"
                found = True
                break
        if not found:
            lines.append(f"{key}={db_url}\n")

    with open(env_path, "w") as f:
        f.writelines(lines)
    return db_url


def get_current_db_params() -> dict:
    url = os.getenv("CONTROL_DATABASE_URL", "") or os.getenv("DATABASE_URL", "") or tenancy.CONTROL_DATABASE_URL
    return _parse_db_url(url)


async def _rebind(db_url: str, admin_obj=None) -> None:
    os.environ["CONTROL_DATABASE_URL"] = db_url
    os.environ["DATABASE_URL"] = db_url
    try:
        await tenancy.dispose_all()
    except Exception:
        pass
    tenancy.rebind_control(db_url)
    _db.DATABASE_URL = db_url


async def apply_and_reconnect(
    host: str, port: int, user: str, password: str, database: str, admin_obj=None
) -> tuple[bool, bool, str, str | None]:
    db_url = save_db_url(host, port, user, password, database)

    ok, err = await test_connection(host, port, user, password, database)
    if not ok:
        return True, False, db_url, err

    await _rebind(db_url, admin_obj)
    await _db.create_all_tables()
    _db.bind_default_engine(admin_obj)
    return True, True, db_url, None


def _rebuild_engine(db_url: str, admin_obj=None) -> None:
    """Eski nom — endi markaziy bazani qayta bog'laydi."""
    tenancy.rebind_control(db_url)
    _db.DATABASE_URL = db_url
    _db.bind_default_engine(admin_obj)


async def recover_current_engine(admin_obj=None) -> bool:
    params = get_current_db_params()
    if not params:
        return False

    ok, _ = await test_connection(
        host=params["host"], port=int(params["port"]), user=params["user"],
        password=params["password"], database=params["database"],
    )
    if not ok:
        return False

    db_url = build_db_url(
        host=params["host"], port=int(params["port"]), user=params["user"],
        password=params["password"], database=params["database"],
    )
    await _rebind(db_url, admin_obj)
    try:
        await _db.create_all_tables()
        _db.bind_default_engine(admin_obj)
    except Exception:
        pass
    return True
