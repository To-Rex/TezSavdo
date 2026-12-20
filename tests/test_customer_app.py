"""Alohida mijoz ilovasi (bitta kompaniyaning o'z nomi bilan chiqadigan mobil ilova): sozlama (`GET /mobile/app/{kalit}`),
kompaniyaga qo'shilish (`POST …/join` — mavjud mijoz / yangi mijoz / 1C ga yuborish / ruxsat yo'q / 1C xatosi), kalit
va uning yopiqligi, admin sahifasi. Real PostgreSQL, SMS va 1C ga so'rov ketmaydi.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_customer_app.py' -v

Umumiy ilova uchun hech narsa o'zgarmagan: kirish (SMS kod), kompaniyalar, katalog, buyurtma — o'sha mobil API.
Alohida ilova faqat ikki yo'l qo'shadi va kompaniya uni yoqmaguncha ular yopiq.
"""
import asyncio
import os
import unittest
import uuid
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.requests import Request

from tests import xlsx_util

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")
KNOWN = "+998901112233"          # kompaniya mijozlari ro'yxatida bor raqam
PAGE = "/retail-admin/customer-app"


def req(path, query: str = ""):
    return Request({"type": "http", "http_version": "1.1", "method": "GET", "scheme": "https", "server": ("market.test", 443), "client": ("127.0.0.1", 0),
                    "root_path": "", "path": path, "raw_path": path.encode(), "query_string": query.encode(), "headers": [(b"host", b"market.test")]})


class UnitTests(unittest.TestCase):
    def test_code(self):
        from apps.customer_app import service

        codes = {service.new_code() for _ in range(200)}
        self.assertEqual(len(codes), 200)
        for code in codes:
            self.assertRegex(code, r"^[a-hj-km-np-z2-9]{16}$")          # adashtiradigan belgilarsiz: 0 o 1 l i
            self.assertRegex(code, service.CODE_RE)

    def test_settings_validation(self):
        from apps.customer_app import service
        from apps.customer_app.control_models import CustomerApp

        row = CustomerApp(tenant_id=1, code="abcdefgh23456789", signup=True, signup_1c=True)
        service.apply_settings(row, title="  Shop   Market ", color="#c2410c", signup=False, signup_1c=True,
                               android_url=" https://play.google.com/store/apps/details?id=uz.shop ", ios_url="")
        self.assertEqual((row.title, row.color, row.signup, row.signup_1c, row.android_url, row.ios_url),
                         ("Shop Market", "#C2410C", False, True, "https://play.google.com/store/apps/details?id=uz.shop", None))
        self.assertIsNotNone(row.updated_at)
        service.apply_settings(row, title="", color="", signup=True, signup_1c=False, android_url="", ios_url="")
        self.assertEqual((row.title, row.color, row.android_url), (None, None, None))
        before = (row.title, row.color, row.signup, row.signup_1c, row.android_url, row.ios_url)
        for bad in (dict(color="red"), dict(color="#12345"), dict(color="#GGGGGG"), dict(title="x" * 81),
                    dict(android_url="http://play.google.com/x"), dict(android_url="javascript:alert(1)"),
                    dict(ios_url='https://apps.apple.com/"><script>'), dict(ios_url="apps.apple.com/app")):
            values = dict(title="Yangi", color="#000000", signup=False, signup_1c=False, android_url="", ios_url="")
            values.update(bad)
            with self.assertRaises(service.SettingsError, msg=bad):
                service.apply_settings(row, **values)
            # Bitta maydon xato bo'lsa hech biri o'zgarmaydi
            self.assertEqual((row.title, row.color, row.signup, row.signup_1c, row.android_url, row.ios_url), before, bad)

    def test_names_and_tags(self):
        from apps.customer_app import service

        self.assertEqual(service.clean_name("  Ali   Valiyev "), "Ali Valiyev")
        self.assertEqual(service.clean_name("", "Hisobdagi ism"), "Hisobdagi ism")
        self.assertEqual(service.clean_name(None, None), service.DEFAULT_NAME)
        self.assertEqual(len(service.clean_name("x" * 300)), 120)
        self.assertEqual(service.clean_tag("Android<script>", 20), "Androidscript")
        self.assertEqual(service.clean_tag("1.0.3+12", 30), "1.0.3+12")
        self.assertIsNone(service.clean_tag("  ", 20))

    def test_section_and_roles(self):
        from apps.ai_chat import actions
        from apps.retail_admin import di

        self.assertEqual(di.SECTIONS["customer-app"], "Alohida mobil ilova")
        self.assertEqual(di.ROLE_ACCESS["SUPERADMIN"]["customer-app"], "rw")
        self.assertEqual(di.ROLE_ACCESS["ADMIN"]["customer-app"], "rw")
        self.assertEqual(di.ROLE_ACCESS["MANAGER"]["customer-app"], "rw")
        self.assertEqual(di.ROLE_ACCESS["CEO"]["customer-app"], "ro")
        for role in ("CASHIER", "WAREHOUSE", "SALESMAN", "SUPERVISOR"):
            self.assertNotIn("customer-app", di.ROLE_ACCESS[role], role)
        self.assertEqual(di.section_of("/retail-admin/customer-app/settings"), "customer-app")
        # Yordamchi (MX Agent) kalitni almashtira olmaydi; qolgan amallar tasdiq bilan uning katalogida
        self.assertTrue(any(p.search("/customer-app/code") for p in actions.EXCLUDED))
        self.assertFalse(any(p.search("/customer-app/settings") for p in actions.EXCLUDED))

    def test_routes(self):
        import app as app_module
        from apps.customer import mobile_routes
        from apps.customer_app import routes
        from apps.retail_admin import customer_app_pages

        self.assertEqual({(r.path, tuple(sorted(r.methods))) for r in routes.router.routes},
                         {("/mobile/app/{code}", ("GET",)), ("/mobile/app/{code}/join", ("POST",))})
        every = {r.path for r in app_module.app.routes}
        for path in ("/api/v1/mobile/app/{code}", "/api/v1/mobile/app/{code}/join", "/retail-admin/customer-app",
                     "/retail-admin/customer-app/enable", "/retail-admin/customer-app/disable",
                     "/retail-admin/customer-app/settings", "/retail-admin/customer-app/code"):
            self.assertIn(path, every, path)
        self.assertEqual(len(customer_app_pages.router.routes), 5)
        # Umumiy ilova yo'llari joyida
        self.assertTrue({"/mobile/auth/request-code", "/mobile/auth/verify", "/mobile/auth/refresh", "/mobile/me", "/mobile/companies",
                         "/mobile/companies/{tenant_id}/catalog", "/mobile/orders"} <= {r.path for r in mobile_routes.router.routes})

    def test_telegram_bot_signup_is_unchanged(self):
        """Qo'shilish qoidasi bitta funksiya — botga `comment` parametri qo'shildi, standart qiymati avvalgi matn."""
        import inspect

        from apps.customer_app import service
        from apps.customer_bot import register

        self.assertEqual(inspect.signature(register.join).parameters["comment"].default, register.SIGNUP_COMMENT)
        self.assertIn("Telegram bot", register.SIGNUP_COMMENT)
        self.assertIn("mobil ilova", service.SIGNUP_COMMENT)
        self.assertNotEqual(service.SIGNUP_COMMENT, register.SIGNUP_COMMENT)


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class CustomerAppTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
                                           "PYTHON_DOTENV_DISABLED": "1", "PUBLIC_BASE_URL": ""})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401
        import app  # noqa: F401

        self.tenancy = tenancy
        self.admin_engine = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Shop Market", db_url=await self.new_db("t1"))).id
        self.tid2 = (await tenancy.create_tenant("Other Shop", db_url=await self.new_db("t2"))).id
        self.seed1 = await self.seed(self.tid, "Ali", KNOWN)
        self.seed2 = await self.seed(self.tid2, "Ali boshqa do'konda", KNOWN)
        # SMS yuborilmaydi: shlyuz sozlanmagan → kod javobda (`dev_code`)
        self.sms = patch("apps.customer.mobile_service.sms_configured", AsyncMock(return_value=False))
        self.sms.start()
        self.addCleanup(self.sms.stop)
        self.sent = patch("apps.customer.mobile_service._send_sms", AsyncMock())
        self.sent.start()
        self.addCleanup(self.sent.stop)

    async def seed(self, tid, name, phone):
        from apps.branch.models import Branch
        from apps.customer.models import Customer
        from apps.product.models import Price, Product
        from apps.user.models import User, UserType

        async with self.tenancy.tenant_session(tid) as s:
            b1, b2 = Branch(name="Yunusobod", company_id=tid, external_id="F-01"), Branch(name="Chilonzor", company_id=tid, external_id="F-02")
            s.add_all([b1, b2])
            await s.flush()
            customer = Customer(name=name, phone_number=phone, company_id=tid, external_id=f"C-{tid}")
            product = Product(name="Non", company_id=tid, external_id="P-1")
            adm = User(username=f"admin{tid}", email=f"a{tid}@c.uz", password="x", user_type=UserType.ADMIN, company_id=tid)
            s.add_all([customer, product, adm])
            await s.flush()
            s.add(Price(product_id=product.id, branch_id=None, company_id=tid, price=Decimal("10000")))
            await s.commit()
            return SimpleNamespace(b1=b1.id, b2=b2.id, customer=customer.id, product=product.id, adm=adm)

    async def asyncTearDown(self):
        await self.drain()
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin_engine.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin_engine.dispose()

    async def new_db(self, tag):
        name = f"test_capp_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin_engine.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def drain(self):
        from config import tasks
        for _ in range(6):
            pending = [t for t in list(tasks._tasks) if not t.done()]
            if not pending:
                return
            await asyncio.gather(*pending, return_exceptions=True)

    # ------------------------------------------------------------------ yordamchilar

    def client(self):
        import httpx

        import app as app_module
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app), base_url="https://market.test")

    async def enable(self, tid=None, **settings):
        """Kompaniya ilovasini yoqadi (sozlamalar bilan) → kalit."""
        from apps.customer_app import service
        async with self.tenancy.control_session() as cs:
            row = await service.ensure(cs, tid or self.tid, created_by=1)
            row.enabled = True
            for key, value in settings.items():
                setattr(row, key, value)
            await cs.commit()
            return row.code

    async def token(self, phone, name=None) -> dict:
        """Kirgan hisob (SMS kod tasdiqlangan deb) → `Authorization` sarlavhasi."""
        from apps.customer import mobile_service
        from apps.customer.control_models import CustomerAccount
        async with self.tenancy.control_session() as cs:
            account = (await cs.execute(select(CustomerAccount).where(CustomerAccount.phone == phone))).scalar_one_or_none()
            if account is None:
                account = CustomerAccount(phone=phone, name=name)
                cs.add(account)
                await cs.commit()
                await cs.refresh(account)
            return {"Authorization": "Bearer " + mobile_service.account_tokens(account)["access_token"]}

    async def account(self, phone):
        from apps.customer.control_models import CustomerAccount
        async with self.tenancy.control_session() as cs:
            return (await cs.execute(select(CustomerAccount).where(CustomerAccount.phone == phone))).scalar_one_or_none()

    async def links(self, phone, tid=None):
        from apps.customer.control_models import CustomerCompanyLink
        account = await self.account(phone)
        if account is None:
            return []
        async with self.tenancy.control_session() as cs:
            q = select(CustomerCompanyLink).where(CustomerCompanyLink.account_id == account.id, CustomerCompanyLink.status == "ACTIVE")
            if tid:
                q = q.where(CustomerCompanyLink.tenant_id == tid)
            return list((await cs.execute(q.order_by(CustomerCompanyLink.id))).scalars().all())

    async def app_users(self, tid=None):
        from apps.customer_app.control_models import CustomerAppUser
        async with self.tenancy.control_session() as cs:
            return list((await cs.execute(select(CustomerAppUser).where(CustomerAppUser.tenant_id == (tid or self.tid))
                                          .order_by(CustomerAppUser.id))).scalars().all())

    async def customers(self, tid=None):
        from apps.customer.models import Customer
        async with self.tenancy.tenant_session(tid or self.tid) as s:
            return list((await s.execute(select(Customer).order_by(Customer.id))).scalars().all())

    def assert_error(self, r, status, code):
        self.assertEqual(r.status_code, status, r.text)
        body = r.json()
        self.assertEqual(body["error"]["code"], code, body)
        self.assertIsInstance(body["detail"], str)                      # umumiy xato formati: matn + barqaror kod
        return body

    # ------------------------------------------------------------------ sozlama

    async def test_config_is_closed_until_the_company_turns_the_app_on(self):
        from apps.customer_app import service
        from apps.customer_app.control_models import CustomerApp

        async with self.client() as client:
            # Hech narsa sozlanmagan: har qanday kalit — 404
            for code in ("abcdefgh23456789", "x", "ABC", "a" * 40, "ab cd", "1"):
                self.assert_error(await client.get(f"/api/v1/mobile/app/{code}"), 404, "APP_NOT_FOUND")
            self.assertEqual((await client.get("/api/v1/mobile/app/..%2f..")).status_code, 404)        # yo'l emas — manzil yo'q
            # Yozuv bor, lekin yoqilmagan (standart) — kalit ishlamaydi
            async with self.tenancy.control_session() as cs:
                row = await service.ensure(cs, self.tid, created_by=7)
                await cs.commit()
                code = row.code
                self.assertEqual((row.enabled, row.signup, row.signup_1c, row.created_by), (False, True, True, 7))
                again = await service.ensure(cs, self.tid)
                self.assertEqual(again.code, code)                       # ikkinchi marta yangi kalit ochilmaydi
            self.assert_error(await client.get(f"/api/v1/mobile/app/{code}"), 404, "APP_NOT_FOUND")
            # Yoqildi
            await self.enable()
            r = await client.get(f"/api/v1/mobile/app/{code}")                 # token yo'q — ochiq
            self.assertEqual(r.status_code, 200, r.text)
            body = r.json()
            self.assertEqual({k: body[k] for k in ("code", "tenant_id", "company_name", "title", "business_type", "logo_url",
                                                   "color", "signup", "android_url", "ios_url")},
                             {"code": code, "tenant_id": self.tid, "company_name": "Shop Market", "title": "Shop Market",
                              "business_type": "RETAIL", "logo_url": None, "color": None, "signup": True,
                              "android_url": None, "ios_url": None})
            self.assertTrue(body["updated_at"])
            self.assertEqual(r.headers["cache-control"], "public, max-age=60")
            self.assertEqual((await client.get(f"/api/v1/mobile/app/{code.upper()}")).status_code, 200)   # harf kattaligi muhim emas
            # Ko'rinish serverdan: nom, rang, do'kon havolalari, oshxona
            async with self.tenancy.control_session() as cs:
                row = await service.get(cs, self.tid)
                service.apply_settings(row, title="Shop Go", color="#c2410c", signup=False, signup_1c=False,
                                       android_url="https://play.google.com/store/apps/details?id=uz.shop", ios_url="")
                tenant = await cs.get(self.tenancy.Tenant, self.tid)
                tenant.business_type = "KITCHEN"
                await cs.commit()
            body = (await client.get(f"/api/v1/mobile/app/{code}")).json()
            self.assertEqual((body["title"], body["company_name"], body["color"], body["signup"], body["business_type"], body["android_url"]),
                             ("Shop Go", "Shop Market", "#C2410C", False, "KITCHEN", "https://play.google.com/store/apps/details?id=uz.shop"))
            # O'chirildi / kompaniya faol emas — yana 404; boshqa kompaniyaning kaliti yo'q
            async with self.tenancy.control_session() as cs:
                tenant = await cs.get(self.tenancy.Tenant, self.tid)
                tenant.status = "blocked"
                await cs.commit()
            self.assert_error(await client.get(f"/api/v1/mobile/app/{code}"), 404, "APP_NOT_FOUND")
            async with self.tenancy.control_session() as cs:
                (await cs.get(self.tenancy.Tenant, self.tid)).status = "active"
                (await service.get(cs, self.tid)).enabled = False
                await cs.commit()
            self.assert_error(await client.get(f"/api/v1/mobile/app/{code}"), 404, "APP_NOT_FOUND")
            async with self.tenancy.control_session() as cs:
                self.assertEqual(len((await cs.execute(select(CustomerApp))).scalars().all()), 1)

    # ------------------------------------------------------------------ qo'shilish

    async def test_known_customer_is_linked_by_phone(self):
        code = await self.enable()
        headers = await self.token(KNOWN)
        before = len(await self.customers())
        async with self.client() as client:
            r = await client.post(f"/api/v1/mobile/app/{code}/join", headers=headers,
                                  json={"platform": "Android", "app_version": "1.0.3+12", "branch_id": self.seed1.b2})
            self.assertEqual(r.status_code, 200, r.text)
            body = r.json()
            self.assertEqual((body["status"], body["created"]), ("LINKED", False))
            self.assertEqual({k: body["company"][k] for k in ("tenant_id", "company_name", "business_type", "customer_id", "customer_name", "last_branch_id")},
                             {"tenant_id": self.tid, "company_name": "Shop Market", "business_type": "RETAIL",
                              "customer_id": self.seed1.customer, "customer_name": "Ali", "last_branch_id": self.seed1.b2})
            self.assertEqual((body["account"]["phone"], body["account"]["name"]), (KNOWN, "Ali"))     # ism kompaniyadan o'rganildi
            self.assertEqual((body["app"]["code"], body["app"]["tenant_id"]), (code, self.tid))
            self.assertEqual(len(await self.customers()), before)                                     # yangi mijoz ochilmadi
            links = await self.links(KNOWN)
            self.assertEqual([(l.tenant_id, l.customer_id) for l in links], [(self.tid, self.seed1.customer)])   # faqat shu kompaniya
            users = await self.app_users()
            self.assertEqual([(u.account_id, u.customer_id, u.phone, u.via, u.platform, u.app_version) for u in users],
                             [(links[0].account_id, self.seed1.customer, KNOWN, "LINKED", "android", "1.0.3+12")])
            first_seen = users[0].last_seen_at

            # Ilova har ochilganda chaqiradi: takror — o'sha mijoz, dublikat yo'q
            await asyncio.sleep(0.01)
            r = await client.post(f"/api/v1/mobile/app/{code}/join", headers=headers)                # tanasiz ham bo'ladi
            self.assertEqual((r.status_code, r.json()["status"], r.json()["created"]), (200, "EXISTING", False))
            self.assertEqual(r.json()["company"]["customer_id"], self.seed1.customer)
            users = await self.app_users()
            self.assertEqual((len(users), users[0].via, users[0].platform, users[0].app_version), (1, "LINKED", "android", "1.0.3+12"))
            self.assertGreater(users[0].last_seen_at, first_seen)
            self.assertEqual(len(await self.customers()), before)
            self.assertEqual(len(await self.links(KNOWN)), 1)

            # Umumiy ilova yo'llari shu hisobda ishlaydi: kompaniyalar va katalog
            r = await client.get("/api/v1/mobile/companies", headers=headers)
            self.assertEqual([c["tenant_id"] for c in r.json()["companies"]], [self.tid])
            r = await client.get(f"/api/v1/mobile/companies/{self.tid}/catalog", headers=headers)
            self.assertEqual(r.status_code, 200, r.text)
            self.assertIn("Non", r.text)
            # Boshqa kompaniya (ilovasi yo'q) — bog'lanmagan: katalogi ochilmaydi
            self.assertIn((await client.get(f"/api/v1/mobile/companies/{self.tid2}/catalog", headers=headers)).status_code, (403, 404))

    async def test_new_person_signs_up(self):
        code = await self.enable()
        phone = "+998935550001"
        headers = await self.token(phone)
        async with self.client() as client:
            r = await client.post(f"/api/v1/mobile/app/{code}/join", headers=headers, json={"name": "  Vali   Karimov ", "branch_id": self.seed1.b1})
            self.assertEqual(r.status_code, 200, r.text)
            body = r.json()
            self.assertEqual((body["status"], body["created"]), ("CREATED", True))
            made = [c for c in await self.customers() if c.phone_number == phone]
            self.assertEqual((len(made), made[0].name, made[0].external_id), (1, "Vali Karimov", None))
            self.assertEqual((body["company"]["customer_id"], body["company"]["customer_name"], body["company"]["last_branch_id"]),
                             (made[0].id, "Vali Karimov", self.seed1.b1))
            self.assertEqual(body["account"]["name"], "Vali Karimov")
            self.assertEqual([(u.via, u.customer_id) for u in await self.app_users()], [("CREATED", made[0].id)])
            # Qayta kirsa — o'sha mijoz
            r = await client.post(f"/api/v1/mobile/app/{code}/join", headers=headers, json={"name": "Boshqa ism"})
            self.assertEqual((r.json()["status"], r.json()["company"]["customer_id"]), ("EXISTING", made[0].id))
            self.assertEqual(len([c for c in await self.customers() if c.phone_number == phone]), 1)
            # Yangi mijoz darhol buyurtma bera oladigan holatda: katalog ochiladi
            r = await client.get(f"/api/v1/mobile/companies/{self.tid}/catalog", headers=headers)
            self.assertEqual(r.status_code, 200, r.text)
            # Ism berilmasa — standart nom
            other = await self.token("+998935550009")
            r = await client.post(f"/api/v1/mobile/app/{code}/join", headers=other)
            self.assertEqual((r.json()["status"], r.json()["company"]["customer_name"]), ("CREATED", "Mobil ilova mijozi"))
            # Boshqa kompaniyaga hech narsa yozilmadi
            self.assertEqual([c.phone_number for c in await self.customers(self.tid2)], [KNOWN])

    async def test_signup_can_be_closed(self):
        code = await self.enable(signup=False)
        phone = "+998935550002"
        headers = await self.token(phone)
        before = len(await self.customers())
        async with self.client() as client:
            body = self.assert_error(await client.post(f"/api/v1/mobile/app/{code}/join", headers=headers, json={"name": "Begona"}),
                                     403, "SIGNUP_CLOSED")
            self.assertEqual(body["error"]["details"], {"company_name": "Shop Market"})
            self.assertIn("Do'konga murojaat qiling", body["detail"])
            self.assertEqual((len(await self.customers()), await self.links(phone), await self.app_users()), (before, [], []))
            # Ro'yxatdagi mijoz esa kiradi
            r = await client.post(f"/api/v1/mobile/app/{code}/join", headers=await self.token(KNOWN))
            self.assertEqual((r.status_code, r.json()["status"]), (200, "LINKED"))
            self.assertEqual(len(await self.customers()), before)

    async def test_new_customer_goes_to_1c_first(self):
        from fastapi import HTTPException

        from apps.company.models import Company

        code = await self.enable()
        async with self.tenancy.tenant_session(self.tid) as s:
            comp = await s.get(Company, self.tid)
            comp.base_url, comp.onec_login, comp.onec_password = "http://1c.test", "u", "p"
            await s.commit()
        async with self.client() as client:
            with patch("apps.customer.routes.create_client_in_1c", AsyncMock(return_value="K-77")) as onec:
                r = await client.post(f"/api/v1/mobile/app/{code}/join", headers=await self.token("+998935550003"), json={"name": "Olim"})
            self.assertEqual((r.status_code, r.json()["status"]), (200, "CREATED"))
            self.assertEqual(onec.await_count, 1)
            self.assertEqual((onec.await_args.kwargs["phone"], onec.await_args.kwargs["client_name"]), ("+998935550003", "Olim"))
            self.assertIn("mobil ilova", onec.await_args.kwargs["comment"])                     # 1C da qayerdan kelgani ko'rinadi
            made = [c for c in await self.customers() if c.phone_number == "+998935550003"]
            self.assertEqual((len(made), made[0].external_id), (1, "K-77"))

            # 1C javob bermadi — mijoz OCHILMAYDI, ilova keyinroq qayta urinadi
            failing = await self.token("+998935550004")
            with patch("apps.customer.routes.create_client_in_1c", AsyncMock(side_effect=HTTPException(502, "1C javob bermadi"))):
                body = self.assert_error(await client.post(f"/api/v1/mobile/app/{code}/join", headers=failing, json={"name": "Hasan"}),
                                         503, "SIGNUP_UNAVAILABLE")
            self.assertNotIn("1C", body["detail"])                                              # ichki sabab mijozga chiqmaydi
            self.assertEqual([c for c in await self.customers() if c.phone_number == "+998935550004"], [])
            self.assertEqual(await self.links("+998935550004"), [])
            with patch("apps.customer.routes.create_client_in_1c", AsyncMock(return_value="K-78")):
                r = await client.post(f"/api/v1/mobile/app/{code}/join", headers=failing, json={"name": "Hasan"})
            self.assertEqual((r.status_code, r.json()["status"]), (200, "CREATED"))

            # Mavjud mijoz uchun 1C chaqirilmaydi; «1C ga yuborish» o'chirilsa yangi mijoz faqat shu tizimda
            with patch("apps.customer.routes.create_client_in_1c", AsyncMock(return_value="X")) as onec:
                await client.post(f"/api/v1/mobile/app/{code}/join", headers=await self.token(KNOWN))
                await self.enable(signup_1c=False)
                r = await client.post(f"/api/v1/mobile/app/{code}/join", headers=await self.token("+998935550005"), json={"name": "Sardor"})
            self.assertEqual((onec.await_count, r.json()["status"]), (0, "CREATED"))
            self.assertIsNone([c for c in await self.customers() if c.phone_number == "+998935550005"][0].external_id)

    async def test_join_needs_a_signed_in_account_and_an_enabled_app(self):
        from apps.customer.control_models import CustomerAccount
        from apps.customer_app import service

        code = await self.enable()
        headers = await self.token("+998935550006")
        before = len(await self.customers())
        async with self.client() as client:
            # Tokensiz / yaroqsiz token — 401; xodim (kassa) tokeni ham o'tmaydi
            self.assertEqual((await client.post(f"/api/v1/mobile/app/{code}/join")).status_code, 401)
            self.assertEqual((await client.post(f"/api/v1/mobile/app/{code}/join", headers={"Authorization": "Bearer nope"})).status_code, 401)
            # Noto'g'ri kalit — 404, hech narsa yaratilmaydi
            self.assert_error(await client.post("/api/v1/mobile/app/zzzzzzzzzzzzzzzz/join", headers=headers), 404, "APP_NOT_FOUND")
            # Kompaniya raqami kalit emas
            self.assert_error(await client.post(f"/api/v1/mobile/app/{self.tid}/join", headers=headers), 404, "APP_NOT_FOUND")
            # Ilovasi yo'q kompaniyaga bu yo'ldan qo'shilib bo'lmaydi
            async with self.tenancy.control_session() as cs:
                other = await service.ensure(cs, self.tid2)
                await cs.commit()
                other_code = other.code
            self.assert_error(await client.post(f"/api/v1/mobile/app/{other_code}/join", headers=headers), 404, "APP_NOT_FOUND")
            # Ilova o'chirildi — yo'l yopildi
            async with self.tenancy.control_session() as cs:
                (await service.get(cs, self.tid)).enabled = False
                await cs.commit()
            self.assert_error(await client.post(f"/api/v1/mobile/app/{code}/join", headers=headers), 404, "APP_NOT_FOUND")
            self.assertEqual((len(await self.customers()), len(await self.customers(self.tid2)), await self.links("+998935550006"),
                              await self.app_users(), await self.app_users(self.tid2)), (before, 1, [], [], []))
            # Bloklangan hisob
            await self.enable()
            async with self.tenancy.control_session() as cs:
                account = (await cs.execute(select(CustomerAccount).where(CustomerAccount.phone == "+998935550006"))).scalar_one()
                account.status = "BLOCKED"
                await cs.commit()
            self.assertEqual((await client.post(f"/api/v1/mobile/app/{code}/join", headers=headers)).status_code, 401)
            self.assertEqual(len(await self.customers()), before)

    async def test_branch_from_the_app_counts_only_if_it_is_the_companys(self):
        code = await self.enable()
        async with self.client() as client:
            for phone, branch, want in (("+998935550011", 99999, None), ("+998935550012", self.seed1.b2, self.seed1.b2)):
                r = await client.post(f"/api/v1/mobile/app/{code}/join", headers=await self.token(phone), json={"branch_id": branch})
                self.assertEqual((r.status_code, r.json()["company"]["last_branch_id"]), (200, want), phone)
            # Noto'g'ri tana — 400/422, hech narsa yaratilmaydi
            r = await client.post(f"/api/v1/mobile/app/{code}/join", headers=await self.token("+998935550013"), json={"branch_id": -1})
            self.assertIn(r.status_code, (400, 422))
            self.assertEqual(await self.links("+998935550013"), [])

    async def test_whole_flow_as_the_app_does_it(self):
        """Ilova ko'zi bilan: sozlama → SMS kod → kirish → qo'shilish → profil. Umumiy kirish javobi o'zgarmagan."""
        code = await self.enable(title="Shop Go", color="#C2410C")
        phone = "+998935550020"
        async with self.client() as client:
            conf = (await client.get(f"/api/v1/mobile/app/{code}")).json()
            self.assertEqual((conf["title"], conf["color"], conf["tenant_id"]), ("Shop Go", "#C2410C", self.tid))
            r = await client.post("/api/v1/mobile/auth/request-code", json={"phone": phone})
            self.assertEqual(r.status_code, 200, r.text)
            r = await client.post("/api/v1/mobile/auth/verify", json={"phone": phone, "code": r.json()["dev_code"]})
            self.assertEqual(r.status_code, 200, r.text)
            login = r.json()
            self.assertEqual((login["account"]["phone"], login["companies"]), (phone, []))        # yangi odam: hali kompaniyasi yo'q
            headers = {"Authorization": "Bearer " + login["access_token"]}
            joined = (await client.post(f"/api/v1/mobile/app/{code}/join", headers=headers,
                                        json={"name": "Dilnoza", "platform": "ios", "app_version": "2.1.0"})).json()
            self.assertEqual((joined["status"], joined["company"]["tenant_id"], joined["account"]["name"]), ("CREATED", conf["tenant_id"], "Dilnoza"))
            me = (await client.get("/api/v1/mobile/me", headers=headers)).json()
            self.assertEqual((me["account"]["name"], [c["tenant_id"] for c in me["companies"]]), ("Dilnoza", [self.tid]))
            self.assertEqual(me["companies"][0], joined["company"])
            # Yangilangan token ham ishlaydi
            fresh = (await client.post("/api/v1/mobile/auth/refresh", json={"refresh_token": login["refresh_token"]})).json()
            r = await client.post(f"/api/v1/mobile/app/{code}/join", headers={"Authorization": "Bearer " + fresh["access_token"]})
            self.assertEqual(r.json()["status"], "EXISTING")
        users = await self.app_users()
        self.assertEqual([(u.via, u.platform, u.app_version) for u in users], [("CREATED", "ios", "2.1.0")])

    # ------------------------------------------------------------------ admin panel

    async def test_admin_page(self):
        from apps.customer_app import service
        from apps.retail_admin import di
        from apps.retail_admin.customer_app_pages import (customer_app_code, customer_app_disable, customer_app_enable,
                                                           customer_app_page, customer_app_settings)
        from apps.user.models import User, UserType

        di._current_section.set("customer-app")
        adm = self.seed1.adm

        async def page(query="", user=None):
            async with self.tenancy.tenant_session(self.tid) as ts, self.tenancy.control_session() as cs:
                return await customer_app_page(req(PAGE, query), session=ts, control=cs, user=user or adm)

        async def call(fn, user=None, **kwargs):
            async with self.tenancy.tenant_session(self.tid), self.tenancy.control_session() as cs:
                return (await fn(control=cs, user=user or adm, **kwargs)).headers["location"]

        async def row():
            async with self.tenancy.control_session() as cs:
                return await service.get(cs, self.tid)

        # Boshida: yoqilmagan, kalit yo'q
        html = (await page()).body.decode()
        for needle in ("Yoqilmagan", "Ilovani yoqish", "Kalit hali yo‘q", "Hali hech kim yo‘q", "Do‘koningizning o‘z ilovasi"):
            self.assertIn(needle, html, needle)
        self.assertIsNone(await row())

        # Yoqish → kalit va dasturchi uchun manzillar
        self.assertIn("msg=", await call(customer_app_enable))
        app = await row()
        self.assertEqual((app.enabled, app.created_by, app.signup, app.signup_1c), (True, adm.id, True, True))
        html = (await page()).body.decode()
        for needle in ("Ilova yoqilgan", app.code, "https://market.test/api/v1/mobile", f"https://market.test/api/v1/mobile/app/{app.code}",
                       f"--dart-define=APP_CODE={app.code}", "Kalitni almashtirish", "&#34;tenant_id&#34;: %d" % self.tid, "Kompaniyada 1C sozlanmagan"):
            self.assertIn(needle, html, needle)

        # Sozlamalar
        loc = await call(customer_app_settings, title=" Shop Go ", color="#c2410c", signup="on", signup_1c="",
                         android_url="https://play.google.com/store/apps/details?id=uz.shop", ios_url="")
        self.assertIn("msg=", loc)
        app = await row()
        self.assertEqual((app.title, app.color, app.signup, app.signup_1c, app.android_url, app.ios_url, app.enabled),
                         ("Shop Go", "#C2410C", True, False, "https://play.google.com/store/apps/details?id=uz.shop", None, True))
        html = (await page()).body.decode()
        self.assertIn('value="Shop Go"', html)
        self.assertIn("--ca:#C2410C", html)
        # Xato qiymat — hech narsa o'zgarmaydi
        loc = await call(customer_app_settings, title="Yangi", color="qizil", signup="", signup_1c="", android_url="", ios_url="")
        self.assertIn("err=", loc)
        app = await row()
        self.assertEqual((app.title, app.color, app.signup), ("Shop Go", "#C2410C", True))

        # Ilovadagi mijozlar: ro'yxat, filtr, qidiruv, Excel
        async with self.client() as client:
            await client.post(f"/api/v1/mobile/app/{app.code}/join", headers=await self.token(KNOWN), json={"platform": "android", "app_version": "1.0.0"})
            await client.post(f"/api/v1/mobile/app/{app.code}/join", headers=await self.token("+998935550030"), json={"name": "Yangi Mijoz", "platform": "ios"})
        html = (await page()).body.decode()
        for needle in ("Ali", "Yangi Mijoz", KNOWN, "+998935550030", "mijoz topildi", "yangi mijoz", "android · 1.0.0", "2 ta"):
            self.assertIn(needle, html, needle)
        html = (await page("via=CREATED")).body.decode()
        self.assertIn("Yangi Mijoz", html)
        self.assertNotIn(KNOWN, html)
        html = (await page("q=5550030")).body.decode()
        self.assertIn("Yangi Mijoz", html)
        self.assertNotIn(KNOWN, html)
        self.assertIn("Topilmadi", (await page("q=yo%27q-odam")).body.decode())
        sheet = xlsx_util.table(await page("format=xlsx"))
        self.assertEqual(sheet[0], ["Mijoz", "Telefon", "Qanday qo'shilgan", "Platforma", "Versiya", "Qo'shilgan", "Oxirgi faollik"])
        self.assertEqual({(r[0], r[1], r[2], r[3], r[4]) for r in sheet[1:]},
                         {("Ali", KNOWN, "mijoz topildi", "android", "1.0.0"), ("Yangi Mijoz", "+998935550030", "yangi mijoz", "ios", "")})
        async with self.tenancy.control_session() as cs:
            self.assertEqual(await service.stats(cs, self.tid), {"total": 2, "new_today": 2, "created": 1, "active_week": 2})
            self.assertEqual(await service.stats(cs, self.tid2), {"total": 0, "new_today": 0, "created": 0, "active_week": 0})

        # Menejer boshqaradi, lekin kalitni almashtira olmaydi; kassir va boshqalar hech narsa qila olmaydi
        async with self.tenancy.tenant_session(self.tid) as s:
            people = {t: User(username=f"u-{t.value}", email=f"{t.value}@c.uz", password="x", user_type=t, company_id=self.tid)
                      for t in (UserType.MANAGER, UserType.CEO, UserType.CASHIER)}
            s.add_all(people.values())
            await s.commit()
            for u in people.values():
                await s.refresh(u)
        old = app.code
        self.assertIn("msg=", await call(customer_app_settings, user=people[UserType.MANAGER], title="Menejer nomi", color="",
                                         signup="on", signup_1c="on", android_url="", ios_url=""))
        self.assertEqual((await row()).title, "Menejer nomi")
        self.assertIn("err=", await call(customer_app_code, user=people[UserType.MANAGER], confirm=old))
        for role in (UserType.CEO, UserType.CASHIER):
            for fn, kwargs in ((customer_app_disable, {}), (customer_app_enable, {}), (customer_app_code, {"confirm": old}),
                               (customer_app_settings, dict(title="X", color="", signup="", signup_1c="", android_url="", ios_url=""))):
                self.assertIn("err=", await call(fn, user=people[role], **kwargs), (role, fn.__name__))
        app = await row()
        self.assertEqual((app.code, app.enabled, app.title), (old, True, "Menejer nomi"))
        html = (await page(user=people[UserType.CEO])).body.decode()                              # faqat ko'radi
        self.assertNotIn('action="/retail-admin/customer-app/disable"', html)
        self.assertNotIn("dlg-code", html)

        # Kalitni almashtirish: joriy kalit yozilmasa — rad; yozilsa eski kalit ishlamaydi
        self.assertIn("err=", await call(customer_app_code, confirm="boshqa"))
        self.assertEqual((await row()).code, old)
        self.assertIn("msg=", await call(customer_app_code, confirm=old))
        new = (await row()).code
        self.assertNotEqual(new, old)
        async with self.client() as client:
            self.assert_error(await client.get(f"/api/v1/mobile/app/{old}"), 404, "APP_NOT_FOUND")
            self.assertEqual((await client.get(f"/api/v1/mobile/app/{new}")).status_code, 200)
            # Mijozlar joyida: yangi kalit bilan o'sha mijoz
            r = await client.post(f"/api/v1/mobile/app/{new}/join", headers=await self.token(KNOWN))
            self.assertEqual((r.json()["status"], r.json()["company"]["customer_id"]), ("EXISTING", self.seed1.customer))

        # O'chirish: kalit ishlamaydi, yozuv va mijozlar qoladi; qayta yoqilsa kalit o'sha
        self.assertIn("msg=", await call(customer_app_disable))
        async with self.client() as client:
            self.assert_error(await client.get(f"/api/v1/mobile/app/{new}"), 404, "APP_NOT_FOUND")
        html = (await page()).body.decode()
        for needle in ("Ilova o‘chirilgan", "Qayta yoqish", "o‘chirilgan — kalit ishlamaydi", new):
            self.assertIn(needle, html, needle)
        self.assertEqual(len(await self.app_users()), 2)
        self.assertIn("msg=", await call(customer_app_enable))
        self.assertEqual(((await row()).code, (await row()).enabled), (new, True))

        # Boshqa kompaniya sahifasida bu kompaniyaning kaliti va mijozlari ko'rinmaydi
        async with self.tenancy.tenant_session(self.tid2) as ts, self.tenancy.control_session() as cs:
            html = (await customer_app_page(req(PAGE), session=ts, control=cs, user=self.seed2.adm)).body.decode()
        self.assertNotIn(new, html)
        self.assertNotIn("Yangi Mijoz", html)
        self.assertIn("Yoqilmagan", html)


if __name__ == "__main__":
    unittest.main()
