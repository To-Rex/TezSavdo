"""Kassa QR bilan mijoz biriktiradi: `POST /api/v1/customers/attach-by-qr` — real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_customer_qr_attach.py' -v

Tekshiriladi: yangi mijoz (CREATED, bog'lanish + kassir filiali), qayta skan (EXISTING, dublikat yo'q), kompaniyada
telefon bo'yicha bor edi (LINKED), telefon dublikati 500 bermaydi, eskirgan / soxta QR 400, bloklangan hisob 404,
yozish huquqi yo'q 403, 1C sozlangan kompaniyada yangi mijoz avval 1C da ochiladi (external_id).
"""
import os
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException, Response
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class CustomerQrAttachTests(unittest.IsolatedAsyncioTestCase):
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
        self.tid = (await tenancy.create_tenant("QR Market", db_url=await self.new_db("tenant"))).id
        from apps.branch.models import Branch
        from apps.customer.control_models import CustomerAccount

        async with tenancy.tenant_session(self.tid) as s:
            b = Branch(name="Markaz", company_id=self.tid, external_id="F-01")
            s.add(b)
            await s.commit()
            self.branch_id = b.id
        async with tenancy.control_session() as cs:
            new = CustomerAccount(phone="+998901110001", name="Yangi Mijoz")
            known = CustomerAccount(phone="+998901110002", name="Ilovadagi ism")
            blocked = CustomerAccount(phone="+998901110003", name="Blok", status="BLOCKED")
            cs.add_all([new, known, blocked])
            await cs.commit()
            self.new_id, self.known_id, self.blocked_id = new.id, known.id, blocked.id

    async def asyncTearDown(self):
        # Skandan keyingi fon vazifasi (`signup_confirm.confirmed_at_till`) tugasin — bazalar shundan keyin o'chiriladi
        import asyncio

        from config import tasks
        for _ in range(6):
            pending = [t for t in list(tasks._tasks) if not t.done()]
            if not pending:
                break
            await asyncio.gather(*pending, return_exceptions=True)
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_qra_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    def cashier(self, user_type=None):
        from apps.user.models import UserType
        return SimpleNamespace(user_type=user_type or UserType.CASHIER, branch_id=self.branch_id, company_id=self.tid, company_rel=None, id=7, user_1c_login="", user_1c_password="")

    @staticmethod
    def qr(account_id):
        from apps.customer.routes import _qr_signer
        return _qr_signer.dumps({"a": account_id})

    async def attach(self, payload, user=None):
        from apps.customer.routes import AttachByQr, attach_customer_by_qr
        resp = Response()
        async with self.tenancy.tenant_session(self.tid) as s:
            customer = await attach_customer_by_qr(AttachByQr(qr_payload=payload), resp, session=s, current_user=user or self.cashier())
        return customer, resp.headers.get("X-Attach-Result")

    async def links(self, account_id):
        from apps.customer.control_models import CustomerCompanyLink
        async with self.tenancy.control_session() as cs:
            return (await cs.execute(select(CustomerCompanyLink).where(CustomerCompanyLink.account_id == account_id))).scalars().all()

    async def count_customers(self, phone):
        from apps.customer.models import Customer
        async with self.tenancy.tenant_session(self.tid) as s:
            return len((await s.execute(select(Customer).where(Customer.phone_number == phone))).scalars().all())

    async def test_created_then_existing(self):
        c, result = await self.attach(f"  {self.qr(self.new_id)}\n")       # skaner bo'shliq/LF qo'shsa ham
        self.assertEqual((result, c.name, c.phone_number, c.external_id), ("CREATED", "Yangi Mijoz", "+998901110001", None))
        links = await self.links(self.new_id)
        self.assertEqual([(l.customer_id, l.status, l.last_branch_id) for l in links], [(c.id, "ACTIVE", self.branch_id)])
        again, result = await self.attach(self.qr(self.new_id))
        self.assertEqual((result, again.id), ("EXISTING", c.id))
        self.assertEqual(await self.count_customers("+998901110001"), 1)
        self.assertEqual(len(await self.links(self.new_id)), 1)

    async def test_linked_by_phone_and_duplicates(self):
        from apps.customer.models import Customer
        async with self.tenancy.tenant_session(self.tid) as s:
            first = Customer(name="Kassadagi ism", phone_number="998901110002", company_id=self.tid, external_id="C-9")
            dup = Customer(name="Dublikat", phone_number="+998901110002", company_id=self.tid)
            s.add_all([first, dup])
            await s.commit()
            first_id = first.id
        c, result = await self.attach(self.qr(self.known_id))
        self.assertEqual((result, c.id, c.external_id), ("LINKED", first_id, "C-9"))   # eng eskisi, 500 emas
        self.assertEqual([l.customer_id for l in await self.links(self.known_id)], [first_id])
        _, result = await self.attach(self.qr(self.known_id))
        self.assertEqual(result, "EXISTING")

    async def test_refusals(self):
        from apps.customer.routes import _qr_signer
        from apps.user.models import UserType
        for bad in ("eyJhIjoxfQ.soxta.imzo-imzo-imzo", "x" * 12):
            with self.assertRaises(HTTPException) as ctx:
                await self.attach(bad)
            self.assertEqual(ctx.exception.status_code, 400)
        with patch("itsdangerous.timed.TimestampSigner.get_timestamp", return_value=0):
            old = _qr_signer.dumps({"a": self.new_id})
        with self.assertRaises(HTTPException) as ctx:
            await self.attach(old)
        self.assertEqual(ctx.exception.status_code, 400)
        with self.assertRaises(HTTPException) as ctx:
            await self.attach(self.qr(self.blocked_id))
        self.assertEqual(ctx.exception.status_code, 404)
        with self.assertRaises(HTTPException) as ctx:
            await self.attach(self.qr(self.new_id), user=self.cashier(UserType.WAREHOUSE))
        self.assertEqual(ctx.exception.status_code, 403)
        self.assertEqual(await self.count_customers("+998901110001"), 0)

    async def test_new_customer_opens_in_1c_first(self):
        from apps.customer import routes
        onec = AsyncMock(return_value="1C-777")
        with patch.object(routes, "onec_configured", return_value=True), patch.object(routes, "create_client_in_1c", onec):
            c, result = await self.attach(self.qr(self.new_id))
        self.assertEqual((result, c.external_id, c.name), ("CREATED", "1C-777", "Yangi Mijoz"))
        kw = onec.await_args.kwargs
        self.assertEqual((kw["client_name"], kw["phone"], kw["kind"], kw["role"]), ("Yangi Mijoz", "+998901110001", "INDIVIDUAL", "CUSTOMER"))
        # 1C rad etsa — mijoz yaratilmaydi (oddiy yaratish kabi)
        with patch.object(routes, "onec_configured", return_value=True), \
                patch.object(routes, "create_client_in_1c", AsyncMock(side_effect=HTTPException(status_code=502, detail="1C xatosi"))):
            with self.assertRaises(HTTPException) as ctx:
                await self.attach(self.qr(self.known_id))
        self.assertEqual(ctx.exception.status_code, 502)
        self.assertEqual(await self.count_customers("+998901110002"), 0)


if __name__ == "__main__":
    unittest.main()
