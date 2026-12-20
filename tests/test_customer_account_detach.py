"""Admin «Mijoz hisobi» kartasi: global hisobni kompaniyadan uzish (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_customer_account_detach.py' -v

Uzish — `customer_company_links.status = INACTIVE` (yozuv o'chirilmaydi): kompaniyadagi mijoz qatori saqlanadi,
mijoz ilovasida kompaniya ko'rinmaydi; qayta biriktirish o'sha bog'lanishni faollashtiradi (dublikat yo'q).
Faqat SUPERADMIN; begona hisobning bog'lanishi uzilmaydi; idempotent.
"""
import os
import unittest
import uuid
from decimal import Decimal
from unittest.mock import patch

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.requests import Request

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


def req(path):
    return Request({"type": "http", "http_version": "1.1", "method": "GET", "scheme": "https", "server": ("market.test", 443),
                    "client": ("127.0.0.1", 0), "root_path": "", "path": path, "raw_path": path.encode(), "query_string": b"",
                    "headers": [(b"host", b"market.test")]})


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class CustomerAccountDetachTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False), "PYTHON_DOTENV_DISABLED": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401
        import app  # noqa: F401

        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Lola's Market", db_url=await self.new_db("tenant"))).id
        self.tid2 = (await tenancy.create_tenant("Ikkinchi do'kon", db_url=await self.new_db("tenant2"))).id
        from apps.customer.control_models import CustomerAccount, CustomerCompanyLink
        from apps.customer.models import Customer
        from apps.user.models import User, UserType

        self.sup = User(username="root", email="r@c.uz", password="x", user_type=UserType.SUPERADMIN)
        self.adm = User(username="admin", email="a@c.uz", password="x", user_type=UserType.ADMIN, company_id=self.tid)
        async with tenancy.tenant_session(self.tid) as s:
            c = Customer(name="Ali", phone_number="+998901112233", company_id=self.tid, balance=Decimal("-5000"))
            s.add(c)
            await s.commit()
            self.customer_id = c.id
        async with tenancy.control_session() as cs:
            acc, other = CustomerAccount(phone="+998901112233", name="Ali"), CustomerAccount(phone="+998907778899", name="Vali")
            cs.add_all([acc, other])
            await cs.flush()
            link = CustomerCompanyLink(account_id=acc.id, tenant_id=self.tid, customer_id=self.customer_id, customer_name="Ali")
            foreign = CustomerCompanyLink(account_id=other.id, tenant_id=self.tid, customer_id=999, customer_name="Vali")
            cs.add_all([link, foreign])
            await cs.commit()
            self.account_id, self.link_id, self.foreign_link_id = acc.id, link.id, foreign.id

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_acdet_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def link_status(self, link_id):
        from apps.customer.control_models import CustomerCompanyLink
        async with self.tenancy.control_session() as cs:
            return (await cs.execute(select(CustomerCompanyLink.status).where(CustomerCompanyLink.id == link_id))).scalar()

    async def page(self):
        from apps.retail_admin import di
        from apps.retail_admin.routes import customer_account_detail
        di._current_section.set("customer-accounts")
        async with self.tenancy.control_session() as cs:
            return (await customer_account_detail(self.account_id, req(f"/retail-admin/customer-accounts/{self.account_id}"),
                                                  control=cs, user=self.sup)).body.decode()

    async def test_detach_keeps_customer_and_can_be_reattached(self):
        from apps.customer.control_models import CustomerCompanyLink
        from apps.customer.models import Customer
        from apps.retail_admin.routes import customer_account_attach, customer_account_detach

        html = await self.page()
        action = f"/retail-admin/customer-accounts/{self.account_id}/links/{self.link_id}/detach"
        for needle in (action, "Kompaniyadan uzish", "Lola&#39;s Market", "this.dataset.confirm", "Ikkinchi do&#39;kon"):
            self.assertIn(needle, html)

        # ADMIN (SUPERADMIN emas) — rad, hech narsa o'zgarmaydi
        async with self.tenancy.control_session() as cs:
            resp = await customer_account_detach(self.account_id, self.link_id, control=cs, user=self.adm)
        self.assertIn("SUPERADMIN", resp.headers["location"])
        self.assertEqual(await self.link_status(self.link_id), "ACTIVE")
        # Boshqa hisobning bog'lanishi yoki yo'q id — rad
        for bad in (self.foreign_link_id, 987654):
            async with self.tenancy.control_session() as cs:
                resp = await customer_account_detach(self.account_id, bad, control=cs, user=self.sup)
            self.assertIn("err=", resp.headers["location"])
        self.assertEqual(await self.link_status(self.foreign_link_id), "ACTIVE")

        # Uzish
        async with self.tenancy.control_session() as cs:
            resp = await customer_account_detach(self.account_id, self.link_id, control=cs, user=self.sup)
        self.assertEqual(resp.status_code, 303)
        self.assertIn("msg=", resp.headers["location"])
        self.assertNotIn("err=", resp.headers["location"])
        self.assertEqual(await self.link_status(self.link_id), "INACTIVE")
        async with self.tenancy.tenant_session(self.tid) as s:                    # kompaniyadagi mijoz saqlangan
            c = (await s.execute(select(Customer).where(Customer.id == self.customer_id))).scalar_one()
            self.assertEqual((c.deleted_at, c.balance), (None, Decimal("-5000")))
        # Mijoz ilovasi: kompaniya endi ko'rinmaydi (faol bog'lanish yo'q)
        async with self.tenancy.control_session() as cs:
            active = (await cs.execute(select(CustomerCompanyLink.id).where(
                CustomerCompanyLink.account_id == self.account_id, CustomerCompanyLink.status == "ACTIVE"))).scalars().all()
        self.assertEqual(active, [])
        # Takror — idempotent
        async with self.tenancy.control_session() as cs:
            resp = await customer_account_detach(self.account_id, self.link_id, control=cs, user=self.sup)
        self.assertIn("allaqachon", resp.headers["location"].replace("%20", " ").replace("+", " "))

        html = await self.page()
        self.assertIn("Uzilgan", html)
        self.assertNotIn(action, html)                                             # uzilgan qatorda tugma yo'q
        self.assertIn(f'<option value="{self.tid}">', html)                         # qayta biriktirish ro'yxatida

        # Qayta biriktirish — o'sha bog'lanish faollashadi, dublikat yo'q, mijoz o'sha
        async with self.tenancy.control_session() as cs:
            resp = await customer_account_attach(self.account_id, tenant_id=self.tid, name="", next="", control=cs, user=self.sup)
        # xabar URL'da kodlangan (`#` → `%23`) — `parse_qs` bilan dekodlab tekshiramiz
        from urllib.parse import parse_qs, urlparse

        msg = parse_qs(urlparse(resp.headers["location"]).query).get("msg", [""])[0]
        self.assertIn(f"(mijoz #{self.customer_id})", msg)
        async with self.tenancy.control_session() as cs:
            rows = (await cs.execute(select(CustomerCompanyLink.id, CustomerCompanyLink.status, CustomerCompanyLink.customer_id).where(
                CustomerCompanyLink.account_id == self.account_id))).all()
        self.assertEqual(rows, [(self.link_id, "ACTIVE", self.customer_id)])
        self.assertIn(action, await self.page())


if __name__ == "__main__":
    unittest.main()
