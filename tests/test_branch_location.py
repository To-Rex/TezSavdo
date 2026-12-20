"""Filial joylashuvi (xaritadan): sxema, API, 1C BRANCH, mobil filiallar, sessiya keshi.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_branch_location.py' -v

`branches.latitude/longitude` (mm7d3e4f5a6b, runtime kafolati bilan). `PUT /branches/{id}/location`
belgilaydi va `null` bilan olib tashlaydi; `PUT /branches/{id}` ham qabul qiladi; bittasi berilsa 422;
1C BRANCH `latitude`/`longitude` kalitlari — kelsa yoziladi, bo'lmasa o'zgarmaydi, noto'g'ri — errors[];
mobil `/companies/{id}/branches` da koordinatalar; kassa sessiya keshi Decimal'ni yo'qotmaydi.
"""
import asyncio
import os
import unittest
import uuid
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


class BranchLocationUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = patch.dict(os.environ, {
            "CONTROL_DATABASE_URL": os.environ.get("CONTROL_DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x"),
            "PYTHON_DOTENV_DISABLED": "1",
        })
        cls.env.start()

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()

    def test_schema_requires_both_coordinates(self):
        from apps.branch.schemas import BranchLocationUpdate, BranchUpdate

        ok = BranchLocationUpdate(latitude="41.311121", longitude="69.279724")
        self.assertEqual((ok.latitude, ok.longitude), (Decimal("41.311121"), Decimal("69.279724")))
        cleared = BranchLocationUpdate(latitude=None, longitude=None)
        self.assertIsNone(cleared.latitude)
        with self.assertRaises(ValidationError):
            BranchLocationUpdate(latitude=41.3)                     # bittasi
        with self.assertRaises(ValidationError):
            BranchLocationUpdate(latitude=95, longitude=69)          # diapazon
        with self.assertRaises(ValidationError):
            BranchUpdate(name="X", longitude=69.2)
        self.assertEqual(BranchUpdate(name="X").model_dump(exclude_unset=True), {"name": "X"})   # joylashuvga tegilmaydi

    def test_session_cache_keeps_coordinates(self):
        from apps.branch.models import Branch
        from apps.user.di import _branch_from_cache, _branch_to_cache

        b = Branch(id=3, name="Markaz", latitude=Decimal("41.3111210"), longitude=Decimal("69.2797240"))
        restored = _branch_from_cache(_branch_to_cache(b))
        self.assertEqual((restored.latitude, restored.longitude), (Decimal("41.3111210"), Decimal("69.2797240")))
        self.assertIsInstance(restored.latitude, Decimal)
        empty = _branch_from_cache(_branch_to_cache(Branch(id=4, name="Yo'q")))
        self.assertIsNone(empty.latitude)
        old = _branch_from_cache({"id": 5, "name": "Eski kesh", "created_at": None})   # maydon yo'q — None
        self.assertIsNone(old.longitude)

    def test_1c_coordinate_parser(self):
        from apps.sync.services import _coord_or_none

        self.assertEqual(_coord_or_none("41,311121", 90), Decimal("41.3111210"))
        self.assertEqual(_coord_or_none(69.2797240001, 180), Decimal("69.2797240"))
        self.assertIsNone(_coord_or_none("", 90))
        self.assertIsNone(_coord_or_none(None, 90))
        with self.assertRaises(ValueError):
            _coord_or_none("abc", 90)
        with self.assertRaises(ValueError):
            _coord_or_none("91", 90)


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class BranchLocationTests(unittest.IsolatedAsyncioTestCase):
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
        self.databases: list[str] = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tenant = await tenancy.create_tenant("Lola Market", db_url=await self.new_db("tenant"))
        self.tid = self.tenant.id
        from apps.branch.models import Branch
        from apps.customer.control_models import CustomerAccount, CustomerCompanyLink

        async with tenancy.tenant_session(self.tid) as ts:
            b = Branch(name="Markaz", company_id=self.tid, external_id="F-01")
            ts.add(b)
            await ts.commit()
            self.branch_id = b.id
        async with tenancy.control_session() as cs:
            account = CustomerAccount(phone="+998901234567", name="Demo")
            cs.add(account)
            await cs.flush()
            cs.add(CustomerCompanyLink(account_id=account.id, tenant_id=self.tid, customer_id=1, status="ACTIVE"))
            await cs.commit()
            self.account = account

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag: str) -> str:
        name = f"test_loc_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    def admin_user(self):
        from apps.user.models import UserType
        return SimpleNamespace(id=1, company_id=self.tid, user_type=UserType.ADMIN, username="admin", branch_id=None)

    async def branch(self):
        from apps.branch.models import Branch
        async with self.tenancy.tenant_session(self.tid) as ts:
            return (await ts.execute(select(Branch).where(Branch.id == self.branch_id))).scalar_one()

    async def test_api_set_update_and_clear(self):
        from apps.branch.routes import set_branch_location, update_branch
        from apps.branch.schemas import BranchLocationUpdate, BranchUpdate

        with patch("apps.branch.routes.invalidate_branch_sessions") as inval:
            inval.return_value = asyncio.sleep(0)
            async with self.tenancy.tenant_session(self.tid) as ts:
                out = await set_branch_location(self.branch_id, BranchLocationUpdate(latitude="41.3111210", longitude="69.2797240"),
                                                ts, self.admin_user())
            self.assertEqual((out.latitude, out.longitude), (Decimal("41.3111210"), Decimal("69.2797240")))
            b = await self.branch()
            self.assertTrue(b.has_location)

            inval.return_value = asyncio.sleep(0)
            async with self.tenancy.tenant_session(self.tid) as ts:          # PUT /branches/{id} ham
                out = await update_branch(self.branch_id, BranchUpdate(latitude=40.1, longitude=65.5), ts, self.admin_user())
            self.assertEqual((out.latitude, out.longitude), (Decimal("40.1000000"), Decimal("65.5000000")))
            self.assertEqual(out.name, "Markaz")                                # boshqa maydon o'zgarmadi

            inval.return_value = asyncio.sleep(0)
            async with self.tenancy.tenant_session(self.tid) as ts:          # null — olib tashlash
                out = await set_branch_location(self.branch_id, BranchLocationUpdate(latitude=None, longitude=None), ts, self.admin_user())
            self.assertIsNone(out.latitude)
            self.assertFalse((await self.branch()).has_location)

        from apps.user.models import UserType
        cashier = SimpleNamespace(id=2, company_id=self.tid, user_type=UserType.CASHIER, username="k", branch_id=None)
        async with self.tenancy.tenant_session(self.tid) as ts:
            with self.assertRaises(HTTPException) as ctx:
                await set_branch_location(self.branch_id, BranchLocationUpdate(latitude=1, longitude=1), ts, cashier)
            self.assertEqual(ctx.exception.status_code, 403)

    async def test_1c_branch_upsert_and_mobile_list(self):
        from apps.customer.mobile_routes import company_branches
        from apps.sync.services import upsert_branches

        async with self.tenancy.tenant_session(self.tid) as ts:
            r = await upsert_branches(ts, [{"external_id": "F-01", "name": "Markaz", "latitude": "41.311121", "longitude": 69.279724}],
                                      default_company_id=self.tid)
            await ts.commit()
        self.assertEqual(r.errors, [])
        b = await self.branch()
        self.assertEqual((b.latitude, b.longitude), (Decimal("41.3111210"), Decimal("69.2797240")))

        async with self.tenancy.tenant_session(self.tid) as ts:            # kalit yo'q — o'zgarmaydi
            r = await upsert_branches(ts, [{"external_id": "F-01", "name": "Markaz (yangi nom)"}], default_company_id=self.tid)
            await ts.commit()
        b = await self.branch()
        self.assertEqual((b.name, b.latitude), ("Markaz (yangi nom)", Decimal("41.3111210")))

        async with self.tenancy.tenant_session(self.tid) as ts:            # noto'g'ri — errors[], mavjud qoladi
            r = await upsert_branches(ts, [{"external_id": "F-01", "name": "Markaz", "latitude": "abc", "longitude": 1}], default_company_id=self.tid)
            await ts.commit()
        self.assertTrue(any("koordinata" in e for e in r.errors), r.errors)
        self.assertEqual((await self.branch()).latitude, Decimal("41.3111210"))

        async def fake(session, authorization=None):
            return self.account
        with patch("apps.customer.mobile_routes.account_by_token", fake):
            async with self.tenancy.control_session() as cs:
                out = await company_branches(self.tid, None, authorization="Bearer x", session=cs)
        self.assertEqual(out["branches"][0]["latitude"], 41.311121)
        self.assertEqual(out["branches"][0]["longitude"], 69.279724)

        async with self.tenancy.tenant_session(self.tid) as ts:            # ikkalasi bo'sh — olib tashlash
            r = await upsert_branches(ts, [{"external_id": "F-01", "name": "Markaz", "latitude": "", "longitude": None}], default_company_id=self.tid)
            await ts.commit()
        self.assertEqual(r.errors, [])
        self.assertIsNone((await self.branch()).latitude)
        with patch("apps.customer.mobile_routes.account_by_token", fake):
            async with self.tenancy.control_session() as cs:
                out = await company_branches(self.tid, None, authorization="Bearer x", session=cs)
        self.assertIsNone(out["branches"][0]["latitude"])


if __name__ == "__main__":
    unittest.main()
