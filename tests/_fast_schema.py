"""Testlarni tezlatish: yangi bo'sh bazaga migratsiya o'rniga tayyor shablondan nusxa (faqat testlarda).

Har test o'z bazalarini yaratadi va `tenancy.migrate_database` 100 dan ortiq Alembic migratsiyasini
boshidan o'tkazadi — to'liq to'plam vaqtining asosiy qismi shu. `scripts/test_parallel.py` bitta
shablon bazani HAQIQIY migratsiya bilan bir marta tayyorlaydi (`MXS_TEST_DB_TEMPLATE`), keyin bu modul
`migrate_database` ni almashtiradi: baza BUTUNLAY BO'SH bo'lsa — `CREATE DATABASE … TEMPLATE shablon`
(Postgres faylni nusxalaydi, bir necha yuz millisekund). Bo'sh bo'lmagan baza (eski versiyaga
qo'lda ko'tarilgan va h.k.) — avvalgidek haqiqiy migratsiya.

Ishlab chiqarish kodiga tegilmaydi: almashtirish faqat shu modul yuklanganda va o'zgaruvchi berilganda.
Migratsiyaning o'zini tekshiradigan testlar (`test_migrations`) ataylab shablonsiz ishlaydi.

    python -m tests._fast_schema tests.test_kitchen      # shablon bilan bitta test moduli
"""
from __future__ import annotations

import asyncio
import os
import sys
import unittest

TEMPLATE_ENV = "MXS_TEST_DB_TEMPLATE"


def install() -> bool:
    """`tenancy.migrate_database` ni shablon nusxasi bilan almashtiradi. Qaytadi: o'rnatildimi."""
    template = os.environ.get(TEMPLATE_ENV, "").strip()
    if not template:
        return False
    from sqlalchemy import text
    from sqlalchemy.engine import make_url
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    from config import tenancy

    real = tenancy.migrate_database
    if getattr(real, "_from_template", False):
        return True

    async def migrate_database(url: str) -> None:
        parsed = make_url(url)
        name = parsed.database or ""
        if not name or name == template or parsed.host not in ("127.0.0.1", "localhost", "::1"):
            return await real(url)
        probe = create_async_engine(url, poolclass=NullPool)
        try:
            empty = await tenancy._schema_is_empty(probe)            # noqa: SLF001
        finally:
            await probe.dispose()
        if not empty:
            return await real(url)
        admin = create_async_engine(parsed.set(database="postgres"), isolation_level="AUTOCOMMIT",
                                    poolclass=NullPool)
        try:
            for attempt in range(5):
                try:
                    async with admin.connect() as conn:
                        await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
                        await conn.execute(text(f'CREATE DATABASE "{name}" TEMPLATE "{template}" STRATEGY FILE_COPY'))
                    break
                except Exception:  # noqa: BLE001 — shablon bir lahza band bo'lishi mumkin
                    if attempt == 4:
                        raise
                    await asyncio.sleep(0.2 * (attempt + 1))
        finally:
            await admin.dispose()
        return await real(url)                                       # head'da — bitta so'rov bilan qaytadi

    migrate_database._from_template = True                          # type: ignore[attr-defined]
    tenancy.migrate_database = migrate_database
    return True


def main(argv: list[str]) -> None:
    install()
    unittest.main(module=None, argv=["unittest", *argv])


if __name__ == "__main__":
    main(sys.argv[1:])
