"""PostgreSQL regression tests for control-database tenant IDs.

Run with MXS_TEST_POSTGRES_URL pointing to a disposable PostgreSQL instance:
    python -m unittest discover -s tests -p 'test_tenant_ids.py' -v

Each test creates and drops its own database. Tenant database provisioning is
mocked; schema upgrades, transactions and concurrent ID allocation are real.
"""
import asyncio
import os
import unittest
import uuid
from unittest.mock import AsyncMock, patch

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine


TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class TenantIdTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        # Never load the workspace's database credentials in this test process.
        self.env = patch.dict(os.environ, {
            "CONTROL_DATABASE_URL": url.render_as_string(hide_password=False),
            "PYTHON_DOTENV_DISABLED": "1",
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy

        self.tenancy = tenancy
        self.admin = create_async_engine(url, isolation_level="AUTOCOMMIT")
        self.db_name = "test_tenant_ids_" + uuid.uuid4().hex
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{self.db_name}"'))
        tenancy.rebind_control(url.set(database=self.db_name).render_as_string(hide_password=False))
        self.provision = AsyncMock()
        self.provision_patch = patch.object(tenancy, "ensure_tenant_database", self.provision)
        self.provision_patch.start()
        self.addCleanup(self.provision_patch.stop)

    async def asyncTearDown(self):
        await self.tenancy.control_engine.dispose()
        self.tenancy._tenant_cache.clear()
        async with self.admin.connect() as conn:
            await conn.execute(text(f'DROP DATABASE "{self.db_name}"'))
        await self.admin.dispose()

    async def legacy_registry(self):
        """Existing tenants, but no sequence/default (the legacy failure)."""
        async with self.tenancy.control_engine.begin() as conn:
            await conn.run_sync(self.tenancy.Tenant.__table__.create)
            await conn.execute(text("ALTER TABLE tenants ALTER COLUMN id DROP DEFAULT"))
            await conn.execute(text("DROP SEQUENCE tenants_id_seq"))
            await conn.execute(text(
                "INSERT INTO tenants (id, name, db_name, status, note, created_at) "
                "VALUES (7, 'Existing', 'company_7_db', 'active', 'keep me', now()), "
                "(42, 'Deleted', 'company_42_db', 'deleted', 'keep history', now())"
            ))

    async def test_empty_database_starts_at_one(self):
        await self.tenancy.ensure_control_schema()
        await self.tenancy.ensure_control_schema()
        first = await self.tenancy.create_tenant("First")
        second = await self.tenancy.create_tenant("Second")
        self.assertEqual((first.id, second.id), (1, 2))

    async def test_legacy_startup_preserves_existing_tenants(self):
        await self.legacy_registry()
        await self.tenancy.ensure_control_schema()
        created = await self.tenancy.create_tenant("Next", note="new note", scale_indexes=["test"])
        self.assertEqual(created.id, 43)
        self.assertEqual(created.db_name, "company_43_db")
        self.assertEqual(created.note, "new note")
        self.provision.assert_awaited_once_with(created, ["test"])
        async with self.tenancy.control_engine.connect() as conn:
            rows = (await conn.execute(text(
                "SELECT id, name, status, note FROM tenants WHERE id IN (7, 42) ORDER BY id"
            ))).all()
        self.assertEqual(rows, [(7, "Existing", "active", "keep me"),
                                (42, "Deleted", "deleted", "keep history")])

    async def test_legacy_creation_without_sequence_is_safe(self):
        await self.legacy_registry()
        created = await self.tenancy.create_tenant("Next")
        self.assertEqual(created.id, 43)

    async def test_parallel_legacy_creates_have_distinct_ids(self):
        await self.legacy_registry()
        tenants = await asyncio.gather(*(
            self.tenancy.create_tenant(f"Parallel {i}") for i in range(12)
        ))
        self.assertEqual(sorted(t.id for t in tenants), list(range(43, 55)))

    async def test_explicit_import_id_is_preserved_and_auto_ids_advance(self):
        await self.legacy_registry()
        await self.tenancy.ensure_control_schema()
        imported = await self.tenancy.create_tenant("Imported", tenant_id=100, db_url="postgresql+asyncpg://example/imported")
        automatic = await self.tenancy.create_tenant("Automatic")
        self.assertEqual(imported.id, 100)
        self.assertEqual(imported.url, "postgresql+asyncpg://example/imported")
        self.assertGreater(automatic.id, imported.id)
        with self.assertRaisesRegex(ValueError, "allaqachon bor"):
            await self.tenancy.create_tenant("Duplicate", tenant_id=100)
        after_duplicate = await self.tenancy.create_tenant("After duplicate")
        self.assertGreater(after_duplicate.id, automatic.id)

    async def test_restart_does_not_reuse_reserved_id(self):
        await self.legacy_registry()
        await self.tenancy.ensure_control_schema()
        async with self.tenancy.control_engine.begin() as conn:
            reserved = (await conn.execute(text("SELECT nextval('tenants_id_seq')"))).scalar_one()
        await self.tenancy.ensure_control_schema()
        created = await self.tenancy.create_tenant("After restart")
        self.assertGreater(created.id, reserved)

    async def test_unused_sequence_ahead_of_rows_is_not_rewound(self):
        await self.legacy_registry()
        await self.tenancy.ensure_control_schema()
        async with self.tenancy.control_engine.begin() as conn:
            await conn.execute(text("SELECT setval('tenants_id_seq', 100, false)"))
        await self.tenancy.ensure_control_schema()
        created = await self.tenancy.create_tenant("After sequence restore")
        self.assertEqual(created.id, 100)

    async def test_existing_first_id_is_not_reused(self):
        await self.legacy_registry()
        async with self.tenancy.control_engine.begin() as conn:
            await conn.execute(text("DELETE FROM tenants"))
            await conn.execute(text(
                "INSERT INTO tenants (id, name, db_name, status, created_at) "
                "VALUES (1, 'First', 'company_1_db', 'active', now())"
            ))
        await self.tenancy.ensure_control_schema()
        created = await self.tenancy.create_tenant("Second")
        self.assertEqual(created.id, 2)

    async def test_startup_and_creates_can_run_together(self):
        await self.legacy_registry()
        await self.tenancy.ensure_control_schema()
        results = await asyncio.wait_for(asyncio.gather(
            self.tenancy.ensure_control_schema(),
            *(self.tenancy.create_tenant(f"Concurrent {i}") for i in range(12)),
            self.tenancy.ensure_control_schema(),
        ), timeout=10)
        self.assertEqual(sorted(t.id for t in results if t is not None), list(range(43, 55)))


if __name__ == "__main__":
    unittest.main()
