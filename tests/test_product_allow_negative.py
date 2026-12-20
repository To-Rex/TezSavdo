"""Tovar darajasida qoldiqsiz sotishga ruxsat (`products.allow_negative`) (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_product_allow_negative -v

Qoida: kassada «Qoldiqsiz sotish (minusga)» sozlamasi o'chirilgan bo'lsa ham, shu bayrog'i bor tovarni sotish mumkin
(qoldiq 0 bo'lsa ham, miqdor qoldiq bilan cheklanmaydi). Bayroqsiz tovarlar va boshqa hamma narsa avvalgidek.

Qo'riqlanadi:
  * ustun standart false — mavjud tovarlar o'zgarmaydi;
  * 1C `PRODUCT` da `allow_negative` — true/false, 0/1, «ha»/«yo'q»; kalit yo'q — o'zgarmaydi; g'alati qiymat — xato;
  * katalog (`GET /sync/catalog`) qatorida maydon bor (kassa kontrakti — qo'shimcha maydon);
  * admin paneldagi forma uni bilmasa (`allow_negative_present` yo'q) bayroqni o'chirmaydi.
"""
import os
import unittest
import uuid
from unittest.mock import patch

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


class AllowNegativeFlagUnitTests(unittest.TestCase):
    """Bazasiz tekshiruvlar: standart, sxema, katalog kontrakti."""

    def test_column_defaults_to_false_so_nothing_changes(self):
        from apps.product.models import Product

        col = Product.__table__.c.allow_negative
        self.assertFalse(col.nullable)
        self.assertIsNotNone(col.default)
        self.assertEqual(col.default.arg, False)

    def test_field_reaches_the_till_through_the_catalog_row(self):
        from apps.product.schemas import ProductBase, ProductResponse, ProductUpdate

        # Katalog qatori ProductResponse'ning davomi — qo'shimcha maydon undan meros bo'lib boradi.
        self.assertIn("allow_negative", ProductResponse.model_fields)
        self.assertIn("allow_negative", ProductBase.model_fields)
        self.assertEqual(ProductBase.model_fields["allow_negative"].default, False)
        # Tahrirlashda ixtiyoriy: berilmasa o'zgarmaydi.
        self.assertIsNone(ProductUpdate.model_fields["allow_negative"].default)

    def test_runtime_guarantee_carries_the_column(self):
        from config.tenancy import RUNTIME_COLUMNS

        self.assertIn(("products", "allow_negative", "BOOLEAN NOT NULL DEFAULT FALSE"), RUNTIME_COLUMNS)

    def test_one_alembic_head(self):
        import subprocess
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        out = subprocess.run(
            [str(root / ".venv" / "bin" / "alembic"), "heads"], cwd=root, capture_output=True, text=True,
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(len([ln for ln in out.stdout.splitlines() if ln.strip()]), 1, out.stdout)


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class ProductAllowNegativeTests(unittest.IsolatedAsyncioTestCase):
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
        self.db = f"test_allow_neg_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{self.db}"'))
        self.db_url = self.url.set(database=self.db).render_as_string(hide_password=False)
        await tenancy.migrate_database(self.db_url)
        self.eng = create_async_engine(self.db_url, poolclass=None)
        self.Session = async_sessionmaker(self.eng, expire_on_commit=False)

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
        return result

    async def product(self, ext):
        from apps.product.models import Product

        async with self.Session() as s:
            return (await s.execute(select(Product).where(Product.external_id == ext))).scalar_one()

    async def test_new_product_defaults_to_false(self):
        result = await self.upsert({"external_id": "P-1", "name": "Non"})
        self.assertEqual(result.errors, [])
        self.assertFalse((await self.product("P-1")).allow_negative)

    async def test_1c_can_turn_it_on_and_off_and_other_spellings_work(self):
        for i, value in enumerate([True, 1, "1", "ha", "да", "on", "true"]):
            with self.subTest(value=value):
                result = await self.upsert({"external_id": f"T-{i}", "name": f"Tovar {i}", "allow_negative": value})
                self.assertEqual(result.errors, [])
                self.assertTrue((await self.product(f"T-{i}")).allow_negative)
        for i, value in enumerate([False, 0, "0", "yo'q", "нет", "off", "false"], start=100):
            with self.subTest(value=value):
                await self.upsert({"external_id": f"T-{i}", "name": f"Tovar {i}", "allow_negative": True})
                await self.upsert({"external_id": f"T-{i}", "name": f"Tovar {i}", "allow_negative": value})
                self.assertFalse((await self.product(f"T-{i}")).allow_negative)

    async def test_missing_key_leaves_the_existing_value_alone(self):
        """Eski 1C nusxasi bayroqni bilmasa — o'chirib yubormasin."""
        await self.upsert({"external_id": "K-1", "name": "Non", "allow_negative": True})
        await self.upsert({"external_id": "K-1", "name": "Non yangi"})
        p = await self.product("K-1")
        self.assertTrue(p.allow_negative)
        self.assertEqual(p.name, "Non yangi")

    async def test_garbage_value_is_rejected_for_that_item_only(self):
        result = await self.upsert(
            {"external_id": "B-1", "name": "Yaroqsiz", "allow_negative": "maybe"},
            {"external_id": "B-2", "name": "Yaroqli", "allow_negative": True},
        )
        self.assertEqual(len(result.errors), 1)
        self.assertIn("allow_negative", result.errors[0])
        self.assertTrue((await self.product("B-2")).allow_negative)

    async def test_catalog_row_carries_the_flag(self):
        await self.upsert(
            {"external_id": "C-1", "name": "Sotiladi", "allow_negative": True},
            {"external_id": "C-2", "name": "Sotilmaydi"},
        )
        from sqlalchemy.orm import selectinload

        from apps.product.models import Product
        from apps.sync.schemas import CatalogProduct

        async with self.Session() as s:
            rows = (await s.execute(
                select(Product).options(selectinload(Product.barcodes), selectinload(Product.prices))
                .where(Product.external_id.in_(["C-1", "C-2"]))
            )).scalars().all()
            payload = {r.external_id: CatalogProduct.model_validate(r).model_dump(mode="json") for r in rows}
        self.assertIs(payload["C-1"]["allow_negative"], True)
        self.assertIs(payload["C-2"]["allow_negative"], False)

    async def test_migration_is_repeatable(self):
        """Runtime kafolati ustunni oldin qo'shgan bo'lsa ham migratsiya o'tadi."""
        async with self.eng.begin() as conn:
            await conn.execute(text('ALTER TABLE products DROP COLUMN IF EXISTS allow_negative'))
            await conn.execute(text(
                'ALTER TABLE products ADD COLUMN allow_negative BOOLEAN NOT NULL DEFAULT FALSE'))
        await self.tenancy.migrate_database(self.db_url)
        await self.upsert({"external_id": "M-1", "name": "Non"})
        self.assertFalse((await self.product("M-1")).allow_negative)


if __name__ == "__main__":
    unittest.main()
