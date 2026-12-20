"""1C PRODUCT upsert: IKPU (MXIK) va o'ram kodi `null` / `""` kelsa o'chmaydi (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_product_mxik_upsert.py' -v

2026-10-29: 1C bo'sh maydonni `""` deb yuborganda COALESCE uni qiymat deb olib, omborchi
admin panelda to'ldirgan IKPU ni o'chirib yuborardi. Endi `null`, `""`, bo'shliq va kalit yo'q —
to'rttalasi ham «yuborilmagan»; haqiqiy kod kelsa — yangilanadi; boshqa maydonlar avvalgidek.
"""
import os
import unittest
import uuid
from unittest.mock import patch

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class ProductMxikUpsertTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {
            "CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
            "PYTHON_DOTENV_DISABLED": "1",
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401

        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.db = f"test_mxik_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{self.db}"'))
        self.db_url = self.url.set(database=self.db).render_as_string(hide_password=False)
        await tenancy.migrate_database(self.db_url)
        self.eng = create_async_engine(self.db_url, poolclass=None)
        self.Session = async_sessionmaker(self.eng, expire_on_commit=False)
        from apps.product.models import Product

        async with self.Session() as s:
            s.add(Product(name="Non", external_id="T-1", mxik_code="01602001001000000", package_code="P-1",
                          sku="SKU-1", unit="dona"))
            await s.commit()

    async def asyncTearDown(self):
        await self.eng.dispose()
        await self.tenancy.dispose_all()
        async with self.admin.connect() as conn:
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{self.db}" WITH (FORCE)'))
        await self.admin.dispose()

    async def upsert(self, *items):
        from apps.sync.services import upsert_products

        async with self.Session() as s:
            result = await upsert_products(s, list(items))
            await s.commit()
        self.assertEqual(result.errors, [])
        return result

    async def product(self, ext="T-1"):
        from apps.product.models import Product

        async with self.Session() as s:
            return (await s.execute(select(Product).where(Product.external_id == ext))).scalar_one()

    async def test_null_empty_blank_or_missing_keep_existing_codes(self):
        for payload in (
            {"external_id": "T-1", "name": "Non (yangi nom)", "mxik_code": None, "package_code": None},
            {"external_id": "T-1", "name": "Non (yangi nom)", "mxik_code": "", "package_code": ""},
            {"external_id": "T-1", "name": "Non (yangi nom)", "mxik_code": "   ", "package_code": " "},
            {"external_id": "T-1", "name": "Non (yangi nom)"},
        ):
            result = await self.upsert(payload)
            self.assertEqual(result.updated, 1, payload)
            p = await self.product()
            self.assertEqual((p.mxik_code, p.package_code), ("01602001001000000", "P-1"), payload)
            self.assertEqual(p.name, "Non (yangi nom)")          # qolgan maydonlar avvalgidek yangilanadi

    async def test_real_code_updates(self):
        await self.upsert({"external_id": "T-1", "name": "Non", "mxik_code": " 02202001002000000 ", "package_code": "P-2"})
        p = await self.product()
        self.assertEqual((p.mxik_code, p.package_code), ("02202001002000000", "P-2"))
        # Keyin yana bo'sh kelsa — yangi kod saqlanib qoladi
        await self.upsert({"external_id": "T-1", "name": "Non", "mxik_code": ""})
        self.assertEqual((await self.product()).mxik_code, "02202001002000000")

    async def test_other_fields_unchanged_behaviour(self):
        """sku/unit avvalgidek: kalit yo'q — qoladi, qiymat kelsa — yoziladi (xatti-harakat o'zgarmadi)."""
        await self.upsert({"external_id": "T-1", "name": "Non"})
        p = await self.product()
        self.assertEqual((p.sku, p.unit), ("SKU-1", "dona"))
        await self.upsert({"external_id": "T-1", "name": "Non", "sku": "SKU-2", "unit": "kg"})
        p = await self.product()
        self.assertEqual((p.sku, p.unit), ("SKU-2", "kg"))

    async def test_new_product_with_empty_codes_gets_null(self):
        result = await self.upsert({"external_id": "T-2", "name": "Choy", "mxik_code": "", "package_code": None})
        self.assertEqual(result.created, 1)
        p = await self.product("T-2")
        self.assertIsNone(p.mxik_code)
        self.assertIsNone(p.package_code)


if __name__ == "__main__":
    unittest.main()
