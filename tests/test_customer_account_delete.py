"""Mijoz hisobini o'chirish: qarz / haq / kashbek bonusi / yakunlanmagan buyurtma — to'siq; hammasi 0 — DELETED,
token yaroqsiz, telefon bo'shaydi, kompaniyadagi mijoz qatori saqlanadi (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_customer_account_delete.py' -v
"""
import os
import unittest
import uuid
from decimal import Decimal
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class CustomerAccountDeleteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False), "PYTHON_DOTENV_DISABLED": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401

        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Delete Market", db_url=await self.new_db("tenant"))).id
        from apps.customer.control_models import CustomerAccount, CustomerAddress, CustomerCompanyLink, CustomerFavorite, CustomerOrder
        from apps.customer.models import Customer, CustomerBalance

        async with tenancy.tenant_session(self.tid) as s:
            c = Customer(name="Ali", phone_number="+998901112233", company_id=self.tid, balance=Decimal("-5000"), bonus_balance=Decimal("0"))
            s.add(c)
            await s.flush()
            s.add(CustomerBalance(customer_id=c.id, currency="USD", amount=Decimal("0")))
            await s.commit()
            self.customer_id = c.id
        async with tenancy.control_session() as cs:
            acc = CustomerAccount(phone="+998901112233", name="Ali")
            cs.add(acc)
            await cs.flush()
            cs.add(CustomerCompanyLink(account_id=acc.id, tenant_id=self.tid, customer_id=self.customer_id))
            cs.add(CustomerFavorite(account_id=acc.id, tenant_id=self.tid, product_external_id="A"))
            cs.add(CustomerAddress(account_id=acc.id, label="Uy", address="Yunusobod 4"))
            order = CustomerOrder(account_id=acc.id, tenant_id=self.tid, customer_id=self.customer_id, status="NEW", total_amount=Decimal("1000"))
            cs.add(order)
            await cs.commit()
            self.account_id, self.order_id = acc.id, order.id

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_acdel_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def call(self, fn, *args, **kw):
        from apps.customer import mobile_routes
        from apps.customer.control_models import CustomerAccount

        async def _acc(session, authorization=None):
            a = await session.get(CustomerAccount, self.account_id)
            if a is None or a.status != "ACTIVE":
                raise HTTPException(status_code=401, detail="Hisob topilmadi yoki bloklangan")
            return a
        with patch.object(mobile_routes, "account_by_token", side_effect=_acc):
            async with self.tenancy.control_session() as cs:
                return await fn(*args, authorization="Bearer x", session=cs, **kw)

    async def set_customer(self, **vals):
        from apps.customer.models import Customer
        async with self.tenancy.tenant_session(self.tid) as s:
            c = await s.get(Customer, self.customer_id)
            for k, v in vals.items():
                setattr(c, k, v)
            await s.commit()

    async def test_blockers_then_delete(self):
        from apps.customer.control_models import CustomerAccount, CustomerAddress, CustomerCompanyLink, CustomerFavorite, CustomerOrder
        from apps.customer.models import Customer, CustomerBalance
        from apps.customer.mobile_routes import DeleteMe, delete_me, deletion_check

        chk = await self.call(deletion_check)
        codes = sorted(b["code"] for b in chk["blockers"])
        self.assertEqual((chk["can_delete"], codes), (False, ["DEBT", "OPEN_ORDER"]))
        debt = next(b for b in chk["blockers"] if b["code"] == "DEBT")
        self.assertEqual((debt["currency"], debt["amount"], debt["company_name"]), ("UZS", 5000.0, "Delete Market"))
        with self.assertRaises(HTTPException) as ctx:
            await self.call(delete_me, DeleteMe(confirm=True))
        self.assertEqual((ctx.exception.status_code, ctx.exception.detail["code"]), (409, "ACCOUNT_HAS_OBLIGATIONS"))
        with self.assertRaises(HTTPException) as ctx:
            await self.call(delete_me, DeleteMe(confirm=False))
        self.assertEqual(ctx.exception.status_code, 400)

        # Qarz yopildi, lekin kompaniya haqdor (musbat), USD qarz, bonus bor, buyurtma ochiq
        await self.set_customer(balance=Decimal("3000"), bonus_balance=Decimal("1500"))
        async with self.tenancy.tenant_session(self.tid) as s:
            cb = (await s.execute(select(CustomerBalance).where(CustomerBalance.customer_id == self.customer_id))).scalar_one()
            cb.amount = Decimal("-20")
            await s.commit()
        chk = await self.call(deletion_check)
        self.assertEqual(sorted(b["code"] for b in chk["blockers"]), ["BONUS", "CREDIT", "DEBT", "OPEN_ORDER"])
        self.assertEqual(next(b for b in chk["blockers"] if b["code"] == "DEBT")["currency"], "USD")

        # Hammasi 0, buyurtma yakunlandi → o'chirish mumkin
        await self.set_customer(balance=Decimal("0"), bonus_balance=Decimal("0"))
        async with self.tenancy.tenant_session(self.tid) as s:
            cb = (await s.execute(select(CustomerBalance).where(CustomerBalance.customer_id == self.customer_id))).scalar_one()
            cb.amount = Decimal("0")
            await s.commit()
        chk = await self.call(deletion_check)
        self.assertEqual([b["code"] for b in chk["blockers"]], ["OPEN_ORDER"])
        async with self.tenancy.control_session() as cs:
            (await cs.get(CustomerOrder, self.order_id)).status = "DELIVERED"
            await cs.commit()
        chk = await self.call(deletion_check)
        self.assertEqual((chk["can_delete"], chk["blockers"]), (True, []))
        res = await self.call(delete_me, DeleteMe(confirm=True))
        self.assertEqual((res["ok"], res["status"]), (True, "DELETED"))

        async with self.tenancy.control_session() as cs:
            acc = await cs.get(CustomerAccount, self.account_id)
            self.assertEqual((acc.status, acc.phone, acc.deleted_phone), ("DELETED", f"deleted:{self.account_id}", "+998901112233"))
            self.assertIsNotNone(acc.deleted_at)
            link = (await cs.execute(select(CustomerCompanyLink).where(CustomerCompanyLink.account_id == self.account_id))).scalar_one()
            self.assertEqual(link.status, "DELETED")
            self.assertEqual(len((await cs.execute(select(CustomerFavorite).where(CustomerFavorite.account_id == self.account_id))).scalars().all()), 0)
            addr = (await cs.execute(select(CustomerAddress).where(CustomerAddress.account_id == self.account_id))).scalar_one()
            self.assertEqual(addr.status, "DELETED")
            # Telefon bo'shadi — xuddi shu raqam bilan yangi hisob ochish mumkin
            cs.add(CustomerAccount(phone="+998901112233", name="Ali 2"))
            await cs.commit()
        async with self.tenancy.tenant_session(self.tid) as s:   # kompaniyadagi mijoz qatori saqlanadi
            self.assertIsNotNone(await s.get(Customer, self.customer_id))
        # Token endi yaroqsiz
        from apps.customer.mobile_service import _active_account
        async with self.tenancy.control_session() as cs:
            with self.assertRaises(HTTPException) as ctx:
                await _active_account(cs, {"customer_account_id": self.account_id})
            self.assertEqual(ctx.exception.status_code, 401)
        with self.assertRaises(HTTPException):
            await self.call(deletion_check)


if __name__ == "__main__":
    unittest.main()
