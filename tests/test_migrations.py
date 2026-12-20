"""Migratsiya zanjiri va tenant bazasini tayyorlash testlari.

Statik testlar (bazasiz, har doim ishlaydi): Alembic'da BITTA head bo'lishi
shart. Ikki head `alembic upgrade head`ni to'xtatadi va yangi tenant bazasi
bo'sh qoladi — 2026-10-28 oshxona kompaniyasi shunday yiqilgan edi
(`relation "companies" does not exist`).

PostgreSQL testlari — MXS_TEST_POSTGRES_URL berilsa (yo'q bo'lsa o'tkazib yuboriladi):
    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_migrations.py' -v
Har test o'z bazalarini yaratadi va o'chiradi. Ssenariylar:
  - bo'sh baza → to'liq sxema, ikkinchi chaqiruv hech narsa qilmaydi;
  - prod holati: ombor shoxi (q2b3c4d5e6f7) + runtime kafolati + ma'lumot → head, ma'lumot joyida;
  - mijoz shoxi (hh2e8f9a0b1c) → head;
  - migratsiya yiqilsa: bo'sh bazada sxema modellardan quriladi, ma'lumotli bazaga tegilmaydi;
  - create_tenant: kompaniya qatori (oshxona turi ko'zgudan), markaziy sxema belgisi;
  - bazasi bo'sh qolgan tenant (prod'dagi buzilgan oshxona) keyingi startda o'zi tuzaladi;
  - sxema umuman yo'q bo'lsa — jim o'tilmaydi, sababi bilan xato.
"""
import asyncio
import os
import unittest
import uuid
from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock, patch

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")

STOCK_HEAD = "q2b3c4d5e6f7"      # ombor shoxi — prod tenantlar shu yerda turgan
CUSTOMER_HEAD = "hh2e8f9a0b1c"   # mijoz shoxi
MERGE = "ii3f9a0b1c2d"
HEAD = "yh2b3c4d5e6f"          # hozirgi bosh migratsiya — yangi migratsiya qo'shilsa shu yangilanadi


def _script_directory():
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    cfg = Config(os.path.join(ROOT, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(ROOT, "migrations"))
    return ScriptDirectory.from_config(cfg)


class MigrationChainTests(unittest.TestCase):
    def test_exactly_one_head(self):
        heads = _script_directory().get_heads()
        self.assertEqual(len(heads), 1,
                         f"Alembic'da {len(heads)} ta head: {heads} — merge migratsiya yozing "
                         "(down_revision = (<head1>, <head2>)), aks holda yangi tenant bazasi bo'sh qoladi")

    def test_chain_resolves_from_head_to_base(self):
        script = _script_directory()
        revisions = list(script.walk_revisions())  # down_revision yo'q raqamga ko'rsatsa — xato beradi
        self.assertGreater(len(revisions), 10)
        self.assertEqual(script.get_current_head(), HEAD)
        merge = script.get_revision(MERGE)
        self.assertEqual(set(merge.down_revision), {STOCK_HEAD, CUSTOMER_HEAD})

    def test_import_apps_registers_every_model_table(self):
        """`import apps` hamma tenant modelini metadata'ga kiritsin: Alembic autogenerate
        (migrations/env.py) va bo'sh baza uchun create_all (config/tenancy.py) shunga tayanadi.
        Yangi apps/<modul>/models.py yozilsa, apps/__init__.py ga ham import qo'shiladi."""
        import importlib
        import pkgutil

        with patch.dict(os.environ, {"CONTROL_DATABASE_URL": os.environ.get(
                "CONTROL_DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x")}):
            import apps
            from apps.base.models import Base

            registered = set(Base.metadata.tables)
            for mod in pkgutil.walk_packages(apps.__path__, "apps."):
                if mod.name.endswith(".models"):
                    importlib.import_module(mod.name)
            missing = set(Base.metadata.tables) - registered
        self.assertEqual(missing, set(), f"apps/__init__.py import qilmagan jadvallar: {sorted(missing)}")


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class PostgresMigrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {
            "CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
            "PYTHON_DOTENV_DISABLED": "1",
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401 — modellar (create_all va ORM uchun)

        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases: list[str] = []

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    # ---- yordamchilar ----
    async def new_db(self, tag: str) -> str:
        name = f"test_mig_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def upgrade_to(self, url: str, revision: str) -> None:
        from alembic import command

        await asyncio.to_thread(command.upgrade, self.tenancy._alembic_config_for(url), revision)

    async def query(self, url: str, sql: str, **params):
        eng = create_async_engine(url, poolclass=None)
        try:
            async with eng.connect() as conn:
                return (await conn.execute(text(sql), params)).all()
        finally:
            await eng.dispose()

    async def execute(self, url: str, sql: str, **params) -> None:
        eng = create_async_engine(url, poolclass=None)
        try:
            async with eng.begin() as conn:
                await conn.execute(text(sql), params)
        finally:
            await eng.dispose()

    async def versions(self, url: str) -> set:
        return {r[0] for r in await self.query(url, "SELECT version_num FROM alembic_version")}

    async def tables(self, url: str) -> set:
        return {r[0] for r in await self.query(
            url, "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")}

    async def columns(self, url: str, table: str) -> set:
        return {r[0] for r in await self.query(
            url, "SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' "
                 "AND table_name = :t", t=table)}

    async def indexes(self, url: str, table: str) -> set:
        return {r[0] for r in await self.query(
            url, "SELECT indexname FROM pg_indexes WHERE schemaname = 'public' AND tablename = :t", t=table)}

    def assert_full_schema(self, tables: set, cols_customers: set, cols_companies: set, cols_movements: set):
        # ikkala shoxdan ham jadval/ustunlar bor
        for t in ("companies", "users", "products", "customers", "sales",
                  "product_expiry", "cashback_rules", "customer_bonus_transactions",   # mijoz shoxi
                  "stock_analyses", "cart_removals", "reset_audits", "supervisor_grant_uses",  # ombor shoxi
                  "kitchen_halls", "kitchen_tables", "kitchen_orders", "kitchen_order_items"):   # oshxona (ll6c2d3e4f5a)
            self.assertIn(t, tables)
        self.assertTrue({"bonus_balance", "is_supplier", "phone_number1"} <= cols_customers)
        self.assertTrue({"business_type", "onec_id", "onec_login", "onec_password",
                         "is_blocked", "block_source"} <= cols_companies)
        self.assertIn("document_date", cols_movements)

    # ---- ssenariylar ----
    async def test_fresh_database_gets_full_schema_and_is_idempotent(self):
        url = await self.new_db("fresh")
        await self.tenancy.migrate_database(url)
        self.assertEqual(await self.versions(url), {HEAD})
        self.assert_full_schema(await self.tables(url), await self.columns(url, "customers"),
                                await self.columns(url, "companies"), await self.columns(url, "stock_movements"))
        self.assertTrue({"imei1", "imei2"} <= await self.columns(url, "nasiya_product_tags"))
        tag_indexes = await self.indexes(url, "nasiya_product_tags")
        self.assertIn("ix_nasiya_product_tags_doc_id", tag_indexes)
        self.assertNotIn("uq_nasiya_product_tags_doc_id", tag_indexes)
        self.assertTrue(self.tenancy.schema_at_head(await self.versions(url)))
        # Ikkinchi chaqiruv — tez yo'l, hech narsa o'zgarmaydi
        with patch("alembic.command.upgrade", side_effect=AssertionError("upgrade chaqirilmasligi kerak")):
            await self.tenancy.migrate_database(url)
        self.assertEqual(await self.versions(url), {HEAD})

    async def test_prod_state_stock_head_with_runtime_guard_keeps_data(self):
        """Prod: tenant q2b3c4d5e6f7 da, runtime kafolati jadval/ustunlarni allaqachon
        qo'shgan, ichida ma'lumot bor → migratsiya o'tadi, bitta qator ham o'zgarmaydi."""
        from apps.company.models import Company
        from apps.product.models import Product, ProductExpiry
        from apps.customer.models import Customer
        from apps.cashback.models import CashbackRule, CustomerBonusTransaction

        url = await self.new_db("prod")
        await self.upgrade_to(url, STOCK_HEAD)
        self.assertEqual(await self.versions(url), {STOCK_HEAD})
        eng = create_async_engine(url, poolclass=None)
        try:
            self.assertTrue(await self.tenancy.ensure_runtime_columns(eng))
            self.assertIn("product_expiry", await self.tables(url))
            Session = async_sessionmaker(eng, expire_on_commit=False)
            async with Session() as s:
                company = Company(name="Prod Market")
                s.add(company)
                await s.flush()
                product = Product(name="Non", company_id=company.id)
                customer = Customer(name="Ali", bonus_balance=Decimal("12.50"), is_supplier=True,
                                    phone_number1="+998901234567")
                s.add_all([product, customer])
                await s.flush()
                s.add(ProductExpiry(product_id=product.id, company_id=company.id,
                                    production_date=date(2026, 10, 1), end_date=date(2026, 12, 31)))
                s.add(CashbackRule(name="1%", percent=Decimal("1.00")))
                s.add(CustomerBonusTransaction(customer_id=customer.id, amount=Decimal("12.50")))
                await s.commit()
        finally:
            await eng.dispose()

        await self.tenancy.migrate_database(url)

        self.assertEqual(await self.versions(url), {HEAD})
        self.assert_full_schema(await self.tables(url), await self.columns(url, "customers"),
                                await self.columns(url, "companies"), await self.columns(url, "stock_movements"))
        rows = await self.query(url, "SELECT name, bonus_balance, is_supplier, phone_number1 FROM customers")
        self.assertEqual(rows, [("Ali", Decimal("12.50"), True, "+998901234567")])
        rows = await self.query(url, "SELECT production_date, end_date FROM product_expiry")
        self.assertEqual(rows, [(date(2026, 10, 1), date(2026, 12, 31))])
        self.assertEqual((await self.query(url, "SELECT count(*) FROM cashback_rules"))[0][0], 1)
        self.assertEqual((await self.query(url, "SELECT count(*) FROM customer_bonus_transactions"))[0][0], 1)
        self.assertEqual((await self.query(url, "SELECT name, business_type FROM companies")),
                         [("Prod Market", "RETAIL")])
        # Sanalar products'da qolmaydi (cc7f), indekslar to'liq
        self.assertFalse({"production_date", "end_date", "shelf_life_days"} & await self.columns(url, "products"))
        self.assertTrue({"uq_product_expiry_branch_part", "uq_product_expiry_product_company",
                         "uq_product_expiry_product_global"} <= await self.indexes(url, "product_expiry"))

    async def test_customer_head_gets_stock_branch(self):
        url = await self.new_db("cust")
        await self.upgrade_to(url, CUSTOMER_HEAD)
        self.assertNotIn("stock_analyses", await self.tables(url))
        await self.tenancy.migrate_database(url)
        self.assertEqual(await self.versions(url), {HEAD})
        self.assert_full_schema(await self.tables(url), await self.columns(url, "customers"),
                                await self.columns(url, "companies"), await self.columns(url, "stock_movements"))

    async def test_failed_migration_on_empty_database_builds_schema_from_models(self):
        url = await self.new_db("fallback")
        with patch("alembic.command.upgrade", side_effect=RuntimeError("sun'iy xato")):
            await self.tenancy.migrate_database(url)
        tables = await self.tables(url)
        self.assertTrue({"companies", "users", "products", "customers", "product_expiry", "stock_analyses"} <= tables)
        self.assertEqual(await self.versions(url), {HEAD})

    async def test_failed_migration_on_database_with_data_changes_nothing(self):
        url = await self.new_db("nodata")
        await self.upgrade_to(url, STOCK_HEAD)
        await self.execute(url, "INSERT INTO companies (name, base_url, asl_belgi_token, created_at) "
                                "VALUES ('Saqlansin', '', '', now())")
        with patch("alembic.command.upgrade", side_effect=RuntimeError("sun'iy xato")):
            with self.assertRaisesRegex(RuntimeError, "sun'iy xato"):
                await self.tenancy.migrate_database(url)
        self.assertEqual(await self.versions(url), {STOCK_HEAD})
        self.assertEqual(await self.query(url, "SELECT name FROM companies"), [("Saqlansin",)])
        self.assertNotIn("product_expiry", await self.tables(url))

    # ---- tenant darajasi (markaziy baza + tenant bazasi) ----
    async def control_db(self):
        url = await self.new_db("control")
        self.tenancy.rebind_control(url)
        await self.tenancy.ensure_control_schema()
        return url

    async def test_create_tenant_provisions_schema_and_company_row(self):
        await self.control_db()
        tenant_url = await self.new_db("tenant")
        t = await self.tenancy.create_tenant("Oshxona", db_url=tenant_url)
        self.assertEqual(await self.versions(tenant_url), {HEAD})
        rows = await self.query(tenant_url, "SELECT id, name, business_type FROM companies")
        self.assertEqual(rows, [(t.id, "Oshxona", "RETAIL")])
        async with self.tenancy.control_engine.connect() as conn:
            stamped = (await conn.execute(text("SELECT schema_version FROM tenants WHERE id = :id"),
                                          {"id": t.id})).scalar()
        self.assertEqual(stamped, HEAD)
        # Ko'zgu oshxona desa, qayta tayyorlashda kompaniya qatori ham oshxona bo'ladi
        t.business_type = "KITCHEN"
        await self.execute(tenant_url, "DELETE FROM companies")
        await self.tenancy.ensure_tenant_database(t)
        self.assertEqual(await self.query(tenant_url, "SELECT id, business_type FROM companies"),
                         [(t.id, "KITCHEN")])

    async def test_tenant_left_with_empty_database_heals_on_next_start(self):
        """Prod'dagi holat: tenant qatori bor, bazasi yaratilgan, lekin bo'sh."""
        await self.control_db()
        tenant_url = await self.new_db("broken")
        with patch.object(self.tenancy, "ensure_tenant_database", AsyncMock()):
            t = await self.tenancy.create_tenant("Buzilgan oshxona", db_url=tenant_url)
        self.assertEqual(await self.tables(tenant_url), set())
        created = await self.tenancy.ensure_tenant_database(t)
        self.assertFalse(created)
        self.assertEqual(await self.versions(tenant_url), {HEAD})
        self.assertEqual(await self.query(tenant_url, "SELECT id, name FROM companies"),
                         [(t.id, "Buzilgan oshxona")])

    async def test_missing_schema_is_reported_not_swallowed(self):
        await self.control_db()
        tenant_url = await self.new_db("noschema")
        with patch.object(self.tenancy, "ensure_tenant_database", AsyncMock()):
            t = await self.tenancy.create_tenant("Sxemasiz", db_url=tenant_url)
        with patch.object(self.tenancy, "migrate_database", AsyncMock(side_effect=RuntimeError("Multiple heads"))):
            with self.assertRaisesRegex(RuntimeError, "sxema yo'q.*Multiple heads"):
                await self.tenancy.ensure_tenant_database(t)
        self.assertEqual(await self.tables(tenant_url), set())


if __name__ == "__main__":
    unittest.main()
