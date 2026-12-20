"""Bo'sh o'rnatish: birinchi SUPERADMIN va birinchi kompaniya o'zi yaratiladi (config/first_run.py).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_first_run -v

Har test o'z bazasini yaratib o'chiradi; tenant bazasini tayyorlash mock (tests/test_tenant_ids.py kabi).
"""
import os
import unittest
import uuid
from unittest.mock import AsyncMock, patch

from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine


TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class FirstRunTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        # Never load the workspace's database credentials in this test process.
        self.env = patch.dict(os.environ, {
            "CONTROL_DATABASE_URL": url.render_as_string(hide_password=False),
            "PYTHON_DOTENV_DISABLED": "1",
            "DEFAULT_ADMIN_USERNAME": "boshliq",
            "DEFAULT_ADMIN_PASSWORD": "s3cret-pass",
            "DEFAULT_COMPANY_NAME": "Sinov do'koni",
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        os.environ.pop("DEFAULT_ADMIN_EMAIL", None)
        from config import first_run, tenancy

        self.first_run, self.tenancy = first_run, tenancy
        self.admin = create_async_engine(url, isolation_level="AUTOCOMMIT")
        self.db_name = "test_first_run_" + uuid.uuid4().hex
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{self.db_name}"'))
        tenancy.rebind_control(url.set(database=self.db_name).render_as_string(hide_password=False))
        self.provision = AsyncMock()
        for target, value in (("ensure_tenant_database", self.provision), ("DEFAULT_TENANT_ID", 18)):
            patcher = patch.object(tenancy, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        await tenancy.ensure_control_schema()

    async def asyncTearDown(self):
        await self.tenancy.control_engine.dispose()
        self.tenancy._tenant_cache.clear()
        async with self.admin.connect() as conn:
            await conn.execute(text(f'DROP DATABASE "{self.db_name}"'))
        await self.admin.dispose()

    async def counts(self) -> tuple[int, int]:
        async with self.tenancy.control_session() as s:
            return (await s.scalar(select(func.count()).select_from(self.tenancy.ControlUser)),
                    await s.scalar(select(func.count()).select_from(self.tenancy.Tenant)))

    async def test_empty_install_gets_one_owner_and_one_company(self):
        from config.security import verify_password

        tenants = await self.first_run.ensure_first_run([], ["idx"])
        again = await self.first_run.ensure_first_run(tenants, ["idx"])   # takror chaqiruv hech narsa qo'shmaydi
        self.assertIs(again, tenants)
        self.assertEqual([(t.id, t.name, t.db_name) for t in tenants], [(18, "Sinov do'koni", "company_18_db")])
        self.provision.assert_awaited_once_with(tenants[0], ["idx"])
        self.assertEqual(await self.counts(), (1, 1))
        async with self.tenancy.control_session() as s:
            user = (await s.execute(select(self.tenancy.ControlUser))).scalar_one()
        self.assertEqual((user.username, user.email, user.user_status, user.is_owner),
                         ("boshliq", None, "ACTIVE", True))
        self.assertTrue(verify_password("s3cret-pass", user.password))

    async def test_existing_install_is_left_alone(self):
        existing = await self.tenancy.create_tenant("Bor kompaniya")
        async with self.tenancy.control_session() as s:
            s.add(self.tenancy.ControlUser(username="eski", password="x"))
            await s.commit()
        self.provision.reset_mock()
        self.assertEqual(await self.first_run.ensure_first_run([existing], ["idx"]), [existing])
        self.provision.assert_not_awaited()
        self.assertEqual(await self.counts(), (1, 1))

    async def test_failure_does_not_stop_startup(self):
        self.provision.side_effect = RuntimeError("CREATE DATABASE ruxsati yo'q")
        self.assertEqual(await self.first_run.ensure_first_run([], None), [])
        self.assertEqual((await self.counts())[0], 1)   # superadmin baribir yaratilgan — kirish mumkin


if __name__ == "__main__":
    unittest.main()
