"""Mijoz jinsi va yoshi — hamma yo'l bitta qoida bilan (real PostgreSQL + bazasiz birlik testlari).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_customer_demographics.py' -v

Kassa/veb API (`POST/PUT /customers/`: gender, birth_date yoki age; javobda age), admin panel (yaratish/tahrirlash
formasi), mijoz ilovasi (`GET/PATCH /mobile/me` — global, kompaniya qatorlariga tarqaladi), 1C `CUSTOMER` upsert,
mijoz kartasi (`/summary`), migratsiya (yangi ustunlar).
"""
import os
import unittest
import uuid
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


class DemographicsUnitTests(unittest.TestCase):
    def test_rules(self):
        from apps.customer import demographics as d

        self.assertEqual([d.normalize_gender(v) for v in ("male", " Erkak ", "M", "female", "ayol", "Ж", "", None)],
                         ["MALE", "MALE", "MALE", "FEMALE", "FEMALE", "FEMALE", None, None])
        with self.assertRaises(ValueError):
            d.normalize_gender("boshqa")
        self.assertEqual(d.parse_birth_date("1990-05-14"), date(1990, 5, 14))
        self.assertEqual(d.parse_birth_date("14.05.1990"), date(1990, 5, 14))
        self.assertIsNone(d.parse_birth_date(""))
        for bad in ("2099-01-01", "abc", "1700-01-01"):
            with self.assertRaises(ValueError):
                d.parse_birth_date(bad)
        today = date(2026, 11, 2)
        self.assertEqual(d.age_of(date(1990, 5, 14), today), 36)
        self.assertEqual(d.age_of(date(1990, 11, 3), today), 35)          # tug'ilgan kun hali kelmagan
        self.assertEqual(d.birth_date_from_age(36, today), date(1990, 11, 2))
        self.assertEqual(d.birth_date_from_age(4, date(2028, 2, 29)), date(2024, 2, 29))
        self.assertEqual(d.birth_date_from_age(3, date(2028, 2, 29)), date(2025, 2, 28))
        with self.assertRaises(ValueError):
            d.birth_date_from_age(200)
        self.assertEqual(d.resolve_birth_date("1990-05-14", 20), date(1990, 5, 14))   # sana ustun
        self.assertEqual(d.age_of(d.resolve_birth_date(None, 30)), 30)
        self.assertIsNone(d.resolve_birth_date(None, None))


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class CustomerDemographicsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
                                           "PYTHON_DOTENV_DISABLED": "1"})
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
        self.tid = (await tenancy.create_tenant("Demo Market", db_url=await self.new_db("tenant"))).id
        from apps.user.models import User, UserType
        async with tenancy.tenant_session(self.tid) as s:
            self.adm = User(username="admin", email="a@c.uz", password="x", user_type=UserType.ADMIN, company_id=self.tid)
            s.add(self.adm)
            await s.commit()

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_demo_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    def api_user(self):
        from apps.user.models import UserType
        return SimpleNamespace(id=self.adm.id, company_id=self.tid, user_type=UserType.ADMIN, username="admin", branch_id=None,
                               company_rel=None, user_1c_login=None, user_1c_password=None)

    async def settle(self):
        """Fon vazifalari (ensure_account_and_link) tugasin."""
        import asyncio
        from config import tasks
        for _ in range(50):
            if not tasks.pending():
                break
            await asyncio.sleep(0.02)

    # ---- kassa / veb API ----
    async def test_api_create_update_and_summary(self):
        from apps.customer.routes import create_customer, get_customer_summary, update_customer
        from apps.customer.schemas import CustomerCreate, CustomerUpdate
        from apps.customer.control_models import CustomerAccount
        from pydantic import ValidationError

        with self.assertRaises(ValidationError):
            CustomerCreate(name="X", gender="boshqa")
        with self.assertRaises(ValidationError):
            CustomerCreate(name="X", age=200)
        async with self.tenancy.tenant_session(self.tid) as s:
            created = await create_customer(CustomerCreate(name="Ali Valiyev", phone_number="+998901112233", gender="erkak", age=36),
                                            session=s, current_user=self.api_user())
            self.assertEqual((created.gender, created.age), ("MALE", 36))
            self.assertEqual(created.birth_date, date.today().replace(year=date.today().year - 36))
            cid = created.id
            # aniq sana ustun; yosh javobda hisoblanadi
            upd = await update_customer(cid, CustomerUpdate(birth_date="1990-05-14", age=20, gender="female"),
                                        session=s, current_user=self.api_user())
            self.assertEqual((upd.gender, upd.birth_date), ("FEMALE", date(1990, 5, 14)))
            self.assertEqual(upd.age, (date.today() - date(1990, 5, 14)).days // 365)
            summary = await get_customer_summary(cid, session=s, current_user=self.api_user())
            self.assertEqual((summary.gender, summary.birth_date, summary.age), ("FEMALE", date(1990, 5, 14), upd.age))
            # yuborilmagan maydon tegilmaydi; bo'sh — tozalanadi
            kept = await update_customer(cid, CustomerUpdate(name="Ali V."), session=s, current_user=self.api_user())
            self.assertEqual((kept.gender, kept.birth_date), ("FEMALE", date(1990, 5, 14)))
            cleared = await update_customer(cid, CustomerUpdate(gender="", birth_date=None), session=s, current_user=self.api_user())
            self.assertEqual((cleared.gender, cleared.birth_date, cleared.age), (None, None, None))
            with self.assertRaises(ValidationError):            # kelajak sana — sxema darajasida 422
                CustomerUpdate(birth_date="2099-01-01")
        await self.settle()
        # Global hisob yaratilishda jinsi/yoshi o'rgandi (bo'sh edi)
        async with self.tenancy.control_session() as cs:
            acc = (await cs.execute(select(CustomerAccount).where(CustomerAccount.phone == "+998901112233"))).scalar_one()
        self.assertEqual((acc.gender, acc.age), ("MALE", 36))

    # ---- mijoz ilovasi ----
    async def test_mobile_profile_propagates_to_company_rows(self):
        from apps.customer.control_models import CustomerAccount, CustomerCompanyLink
        from apps.customer.models import Customer
        from apps.customer.mobile_routes import ProfileUpdate, me, update_me
        from apps.customer import mobile_service

        async with self.tenancy.tenant_session(self.tid) as s:
            cust = Customer(name="Ali", phone_number="+998901112233", company_id=self.tid)
            s.add(cust)
            await s.commit()
            cid = cust.id
        async with self.tenancy.control_session() as cs:
            acc = CustomerAccount(phone="+998901112233", name="Ali")
            cs.add(acc)
            await cs.flush()
            cs.add(CustomerCompanyLink(account_id=acc.id, tenant_id=self.tid, customer_id=cid))
            await cs.commit()
            token = "Bearer " + mobile_service.account_tokens(acc)["access_token"]
        async with self.tenancy.control_session() as cs:
            res = await update_me(ProfileUpdate(gender="female", age=28), authorization=token, session=cs)
            self.assertEqual((res["ok"], res["account"]["gender"], res["account"]["age"]), (True, "FEMALE", 28))
            shown = await me(SimpleNamespace(headers={}, url=SimpleNamespace(scheme="https", netloc="x")), authorization=token, session=cs)
            self.assertEqual((shown["account"]["gender"], shown["account"]["age"]), ("FEMALE", 28))
            self.assertIsNotNone(shown["account"]["birth_date"])
        async with self.tenancy.tenant_session(self.tid) as s:
            row = await s.get(Customer, cid)
            self.assertEqual((row.gender, row.age), ("FEMALE", 28))      # kompaniya qatoriga tarqaldi
        async with self.tenancy.control_session() as cs:
            with self.assertRaises(HTTPException) as ctx:
                await update_me(ProfileUpdate(gender="x"), authorization=token, session=cs)
            self.assertEqual(ctx.exception.status_code, 400)
            res = await update_me(ProfileUpdate(gender="", birth_date="1995-03-01"), authorization=token, session=cs)
            self.assertEqual((res["account"]["gender"], res["account"]["birth_date"]), (None, "1995-03-01"))
            res = await update_me(ProfileUpdate(name="Ali Valiyev"), authorization=token, session=cs)   # jinsi/sana tegilmadi
            self.assertEqual(res["account"]["birth_date"], "1995-03-01")
        async with self.tenancy.tenant_session(self.tid) as s:
            row = await s.get(Customer, cid)
            self.assertEqual((row.name, row.gender, row.birth_date), ("Ali Valiyev", None, date(1995, 3, 1)))

    # ---- 1C ----
    async def test_1c_upsert_accepts_gender_and_birth_date(self):
        from apps.customer.models import Customer
        from apps.sync.services import upsert_customers

        async with self.tenancy.tenant_session(self.tid) as s:
            res = await upsert_customers(s, [
                {"external_id": "C-1", "name": "Ali", "gender": "муж", "birth_date": "1990-05-14"},
                {"external_id": "C-2", "name": "Vali", "age": 40},
                {"external_id": "C-3", "name": "Soli", "gender": "???"},
            ], default_company_id=self.tid)
            await s.commit()
            self.assertEqual((res.created, res.errors), (3, []))
            rows = {c.external_id: c for c in (await s.execute(select(Customer))).scalars().all()}
            self.assertEqual((rows["C-1"].gender, rows["C-1"].birth_date), ("MALE", date(1990, 5, 14)))
            self.assertEqual((rows["C-2"].gender, rows["C-2"].age), (None, 40))
            self.assertEqual((rows["C-3"].gender, rows["C-3"].birth_date), (None, None))      # tushunarsiz — e'tiborsiz
            # qayta yuborishda kalit yo'q → o'zgarmaydi; berilsa yangilanadi
            await upsert_customers(s, [{"external_id": "C-1", "name": "Ali A."}, {"external_id": "C-2", "name": "Vali", "gender": "FEMALE"}],
                                   default_company_id=self.tid)
            await s.commit()
            rows = {c.external_id: c for c in (await s.execute(select(Customer))).scalars().all()}
            self.assertEqual((rows["C-1"].name, rows["C-1"].gender, rows["C-1"].birth_date), ("Ali A.", "MALE", date(1990, 5, 14)))
            self.assertEqual((rows["C-2"].gender, rows["C-2"].age), ("FEMALE", 40))

    # ---- admin panel ----
    async def test_admin_forms_and_pages(self):
        from starlette.requests import Request
        from apps.customer.models import Customer
        from apps.retail_admin import di
        from apps.retail_admin.routes import customer_create, customer_detail, customer_update, customers_page

        def req(path):
            return Request({"type": "http", "http_version": "1.1", "method": "GET", "scheme": "https", "server": ("market.test", 443),
                            "client": ("127.0.0.1", 0), "root_path": "", "path": path, "raw_path": path.encode(), "query_string": b"",
                            "headers": [(b"host", b"market.test")]})

        di._current_section.set("customers")
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as cs:
            resp = await customer_create(name="Olim", phone_number="", card_number="", address="", external_id="", kind="INDIVIDUAL",
                                         parent_customer_id=0, parent_role="STAFF", is_supplier="", phone_number1="",
                                         gender="MALE", birth_date="", age="45", session=s, control=cs, user=self.adm)
            self.assertEqual(resp.status_code, 303)
            self.assertIn("qo%27shildi", resp.headers["location"].replace("'", "%27"))
            row = (await s.execute(select(Customer).where(Customer.name == "Olim"))).scalar_one()
            self.assertEqual((row.gender, row.age), ("MALE", 45))
            saved_birth = row.birth_date
            # Tahrir: forma avvalgi yoshni qaytardi → saqlangan sana o'zgarmaydi
            await customer_update(row.id, name="Olim", phone_number="", card_number="", address="", is_supplier="", phone_number1="",
                                  gender="FEMALE", birth_date="", age="45", session=s, control=cs, user=self.adm)
            await s.refresh(row)
            self.assertEqual((row.gender, row.birth_date), ("FEMALE", saved_birth))
            # Aniq sana kiritildi
            await customer_update(row.id, name="Olim", phone_number="", card_number="", address="", is_supplier="", phone_number1="",
                                  gender="FEMALE", birth_date="1981-07-20", age="45", session=s, control=cs, user=self.adm)
            await s.refresh(row)
            self.assertEqual(row.birth_date, date(1981, 7, 20))
            # Noto'g'ri qiymat — xato, yozilmaydi
            resp = await customer_update(row.id, name="Olim", phone_number="", card_number="", address="", is_supplier="", phone_number1="",
                                         gender="X", birth_date="", age="", session=s, control=cs, user=self.adm)
            self.assertIn("noto", resp.headers["location"].lower())
            html = (await customers_page(req("/retail-admin/customers"), session=s, control=cs, user=self.adm)).body.decode()
            for needle in ("Jinsi · yoshi", "Ayol", "20.07.1981", 'name="gender"', 'name="birth_date"', 'name="age"', 'data-age="'):
                self.assertIn(needle, html)
            # SUPERADMIN: global hisoblar jadvali va hisob kartasi — jinsi/tug'ilgan sana bilan
            from apps.customer.control_models import CustomerAccount
            from apps.retail_admin.routes import customer_account_detail, customer_account_update
            from apps.user.models import User, UserType
            sup = User(username="root", email="r@c.uz", password="x", user_type=UserType.SUPERADMIN)
            acc = CustomerAccount(phone="+998905550011", name="Global Ali")
            cs.add(acc)
            await cs.commit()
            resp = await customer_account_update(acc.id, role="", kind="", status="", gender="male", birth_date="", age="30",
                                                 control=cs, user=sup)
            self.assertEqual(resp.status_code, 303)
            await cs.refresh(acc)
            self.assertEqual((acc.gender, acc.age), ("MALE", 30))
            search = req("/retail-admin/customers")
            search.scope["query_string"] = b"search=%2B998905550011"
            html = (await customers_page(search, session=s, control=cs, user=sup)).body.decode()
            self.assertIn("Jinsi · tug'ilgan sana", html)
            self.assertIn("(30 yosh)", html)
            # «Global hisoblar» tugmasi: qidiruvsiz hamma hisoblar (faqat SUPERADMIN)
            listing = req("/retail-admin/customers")
            listing.scope["query_string"] = b"accounts=1"
            html = (await customers_page(listing, session=s, control=cs, user=sup)).body.decode()
            self.assertIn("Global hisoblarni yashirish", html)
            self.assertIn("+998905550011", html)
            html = (await customers_page(listing, session=s, control=cs, user=self.adm)).body.decode()
            self.assertNotIn("Global hisoblarni yashirish", html)            # ADMIN ko'rmaydi
            self.assertNotIn("+998905550011", html)
            html = (await customer_account_detail(acc.id, req(f"/retail-admin/customer-accounts/{acc.id}"), control=cs, user=sup)).body.decode()
            self.assertIn("30 yosh", html)
            self.assertIn("Erkak", html)
            html = (await customer_detail(row.id, req(f"/retail-admin/customers/{row.id}"), session=s, control=cs, user=self.adm)).body.decode()
            self.assertIn("20.07.1981", html)
            self.assertIn("Ayol", html)

    async def test_migration_adds_columns(self):
        async with self.tenancy.tenant_session(self.tid) as s:
            cols = {r[0] for r in (await s.execute(text(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'customers'"))).all()}
        self.assertTrue({"gender", "birth_date"} <= cols)
        async with self.tenancy.control_session() as cs:
            cols = {r[0] for r in (await cs.execute(text(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'customer_accounts'"))).all()}
        self.assertTrue({"gender", "birth_date"} <= cols)


if __name__ == "__main__":
    unittest.main()
