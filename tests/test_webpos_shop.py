"""Magazin veb-kassasi (`/retail-admin/kassa`, egasining talabi 2026-12-04) — real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \\
        uv run python -m unittest tests.test_webpos_shop -v

Tekshiriladi: kassir (CASHIER / SALESMAN) login'dan keyin veb-kassaga tushadi, boshqalar — avvalgidek panelga;
sahifa magazin moslagichini (`static/webpos/retail.js`) ulaydi va kirish tokeni aynan admin sessiyasidagi da'volar
bilan (huquq kengaymaydi) chiqadi, javob keshlanmaydi; fitnes kompaniyasi o'z kassasiga, kassa API siga kira
olmaydigan rol panelga yo'naltiriladi. Sotuv qoidalari kassa API sida (bu yerda yangi yozuvchi yo'l yo'q) —
brauzer oqimi (sotuv, aksiya, tarozi, qaytarish, oflayn navbat) lokal demo serverda Playwright bilan sinalgan.
"""
import json
import os
import re
import unittest
import uuid
from unittest.mock import patch
from urllib.parse import quote

import httpx
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.requests import Request

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


def req(path, cookie=""):
    headers = [(b"host", b"market.test")] + ([(b"cookie", cookie.encode())] if cookie else [])
    return Request({"type": "http", "http_version": "1.1", "method": "GET", "scheme": "https", "server": ("market.test", 443),
                    "client": ("127.0.0.1", 0), "root_path": "", "path": path, "raw_path": path.encode(),
                    "query_string": b"", "headers": headers})


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class ShopTillTests(unittest.IsolatedAsyncioTestCase):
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
        self.tid = (await tenancy.create_tenant("Lola Market", db_url=await self.new_db("shop"))).id
        self.fit = (await tenancy.create_tenant("Fit Zal", db_url=await self.new_db("fit"), business_type="FITNESS")).id
        await tenancy.refresh_tenants(force=True)
        from apps.user.models import User, UserType

        async with tenancy.tenant_session(self.tid) as s:
            self.kassir = User(username="kassir", email="k@x.uz", password="x", user_type=UserType.CASHIER, company_id=self.tid)
            self.admin_user = User(username="boss", email="b@x.uz", password="x", user_type=UserType.ADMIN, company_id=self.tid)
            self.marketing = User(username="mkt", email="m@x.uz", password="x", user_type=UserType.MARKETING, company_id=self.tid)
            s.add_all([self.kassir, self.admin_user, self.marketing])
            await s.commit()
        tenancy.set_current_tenant(self.tid)

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_wpos_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    def cookie_for(self, user, tid):
        from apps.retail_admin.di import COOKIE_NAME
        from apps.user.jwt_handler import create_access_token
        token = create_access_token({"sub": str(user.id), "username": user.username, "user_type": user.user_type.value, "tid": tid})
        return f"{COOKIE_NAME}={token}"

    def jar_for(self, user, tid):
        """`httpx.AsyncClient.cookies.update` uchun — cookie nomi → qiymat."""
        name, value = self.cookie_for(user, tid).split("=", 1)
        return {name: value}

    def test_landing_and_section(self):
        from apps.retail_admin import di
        from apps.retail_admin.routes import TILL_PATH, landing_for
        self.assertEqual(landing_for(self.kassir, self.tid), TILL_PATH)
        self.assertIsNone(landing_for(self.admin_user, self.tid))          # rahbar — avvalgidek panelga
        # fitnes kassiri — o'z kassasiga (egasining talabi 2026-12-08: kassir faqat o'z kassasi bilan ishlaydi)
        self.assertEqual(landing_for(self.kassir, self.fit), "/retail-admin/fitness")
        self.assertIsNone(landing_for(self.kassir, None))
        self.assertEqual(di.section_of(TILL_PATH), "home")
        self.assertTrue(di.can_view(self.kassir, "home"))

    async def test_page_mints_same_claims_and_uses_retail_adapter(self):
        from apps.retail_admin.webpos_pages import shop_till
        from apps.user.jwt_handler import decode_token
        resp = await shop_till(req("/retail-admin/kassa", self.cookie_for(self.kassir, self.tid)), user=self.kassir)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers["cache-control"], "no-store")
        html = resp.body.decode()
        self.assertIn('/static/webpos/retail.js?v=', html)
        self.assertLess(html.index("retail.js"), html.index("webpos.js?v="))     # moslagich yadrodan OLDIN yuklanadi
        cfg = json.loads(re.search(r"window\.WEBPOS = (\{.*?\});</script>", html).group(1))
        retail = cfg["retail"]
        self.assertEqual((retail["api"], retail["tenant"], retail["user_id"]), ("/api/v1", self.tid, self.kassir.id))
        claims = decode_token(retail["token"])
        self.assertEqual((claims["sub"], claims["user_type"], claims["tid"], claims["type"]),
                         (str(self.kassir.id), "CASHIER", self.tid, "access"))
        self.assertNotIn("sa", claims)                                            # huquq kengaymaydi

    async def test_redirects(self):
        from apps.retail_admin import webpos_pages
        from apps.retail_admin.webpos_pages import shop_till
        # kassa API siga kira olmaydigan rol — panelga
        resp = await shop_till(req("/retail-admin/kassa", self.cookie_for(self.marketing, self.tid)), user=self.marketing)
        self.assertEqual((resp.status_code, resp.headers["location"]), (303, "/retail-admin/?panel=1"))
        # sessiya yaroqsiz — login
        resp = await shop_till(req("/retail-admin/kassa"), user=self.admin_user)
        self.assertEqual(resp.headers["location"], "/retail-admin/login")
        # fitnes zal — o'z veb-kassasiga
        self.tenancy.set_current_tenant(self.fit)
        self.assertEqual(webpos_pages.business_of(self.fit), "FITNESS")
        resp = await shop_till(req("/retail-admin/kassa", self.cookie_for(self.kassir, self.fit)), user=self.kassir)
        self.assertEqual(resp.headers["location"], "/retail-admin/fitness/pos")

    async def test_the_cashier_cannot_open_other_admin_pages_through_the_real_app(self):
        """Butun yo'l ilovaning o'zi orqali (cookie, middleware, ruxsat): kassir boshqa sahifaga o'ta olmaydi.

        Egasining talabi 2026-12-08: kassir ro'li bilan POS dan boshqa sahifaga kirib bo'lmasin. Har urinish —
        303 va o'z kassasiga, panel esa umuman ochilmaydi. Funksionallik (kassa, profil) saqlanadi."""
        import app as app_module

        self.tenancy.set_current_tenant(self.tid)
        transport = httpx.ASGITransport(app=app_module.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://market.test",
                                     follow_redirects=False) as client:
            client.cookies.update(self.jar_for(self.kassir, self.tid))
            # kassa sahifasi ochiladi
            resp = await client.get("/retail-admin/kassa")
            self.assertEqual(resp.status_code, 200)
            self.assertIn("window.WEBPOS", resp.text)
            self.assertNotIn("Panelga qaytish", resp.text)          # kassirga panel havolasi yo'q
            # profil / passkey — ochiq (parol / passkey boshqaruvi)
            self.assertEqual((await client.get("/retail-admin/profile")).status_code, 200)
            # bosh sahifa — o'z kassasiga qaytariladi (panel ochilmaydi)
            for path in ("/retail-admin/", "/retail-admin/?panel=1"):
                resp = await client.get(path)
                self.assertEqual(resp.status_code, 303, path)
                self.assertEqual(resp.headers["location"], "/retail-admin/kassa", path)
            # yopiq sahifalar — o'z kassasiga, sabab bilan (`?err=`), bosh sahifaga EMAS (aylanmasin)
            for path in ("/retail-admin/sales", "/retail-admin/returns", "/retail-admin/products",
                         "/retail-admin/customers", "/retail-admin/warehouses", "/retail-admin/users",
                         "/retail-admin/branches", "/retail-admin/ai", "/retail-admin/sync",
                         "/retail-admin/cashboxes", "/retail-admin/api-docs", "/retail-admin/companies"):
                resp = await client.get(path)
                self.assertEqual(resp.status_code, 303, path)
                self.assertTrue(resp.headers["location"].startswith("/retail-admin/kassa?err="),
                                f"{path} → {resp.headers['location']}")
            # yopiq sahifaning o'z POST yo'li ham ochilmaydi (GET bilan bir xil darvoza — yozuv ham o'tmaydi)
            resp = await client.post("/retail-admin/branches/create", data={"name": "Yangi filial"})
            self.assertEqual(resp.status_code, 303, "POST ham kassaga qaytariladi")
            self.assertTrue(resp.headers["location"].startswith("/retail-admin/kassa"), resp.headers["location"])

    async def test_the_cashier_keeps_every_right_inside_the_till(self):
        """Kassa sahifasining ichki API si (sotuv, katalog, mijoz) — kassir uchun avvalgidek ishlaydi."""
        import app as app_module

        self.tenancy.set_current_tenant(self.tid)
        transport = httpx.ASGITransport(app=app_module.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://market.test",
                                     follow_redirects=False) as client:
            client.cookies.update(self.jar_for(self.kassir, self.tid))
            html = (await client.get("/retail-admin/kassa")).text
            token = json.loads(re.search(r"window\.WEBPOS = (\{.*?\});</script>", html).group(1))["retail"]["token"]
            # kassa API si (katalog) — token bilan ishlaydi, ruxsat o'zgarmagan
            resp = await client.get("/api/v1/sync/catalog", headers={"Authorization": f"Bearer {token}"})
            self.assertNotIn(resp.status_code, (401, 403), resp.text[:200])

    async def test_pwa_manifest_icons_and_worker_are_public(self):
        """PWA: manifest, ikonkalar va service worker SESSIYASIZ ochiladi (brauzer o'rnatishda shunday so'raydi)."""
        import app as app_module

        self.tenancy.set_current_tenant(self.tid)
        transport = httpx.ASGITransport(app=app_module.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://market.test",
                                     follow_redirects=False) as client:
            # cookie YO'Q — ommaviy manzillar baribir ishlaydi
            m = await client.get("/retail-admin/kassa.webmanifest")
            self.assertEqual(m.status_code, 200)
            self.assertIn("manifest+json", m.headers["content-type"])
            data = m.json()
            self.assertEqual((data["scope"], data["start_url"]), ("/retail-admin/kassa", "/retail-admin/kassa"))
            self.assertEqual(data["display"], "standalone")
            for size in ("192", "512"):
                ic = await client.get(f"/retail-admin/kassa-icon-{size}.png")
                self.assertEqual((ic.status_code, ic.headers["content-type"]), (200, "image/png"))
                self.assertGreater(len(ic.content), 500)
            sw = await client.get("/retail-admin/kassa-sw.js")
            self.assertEqual(sw.status_code, 200)
            self.assertEqual(sw.headers["service-worker-allowed"], "/retail-admin/kassa")

    async def test_the_till_page_carries_the_manifest(self):
        """Kassa sahifasida manifest havolasi va to'liq ekran tugmasi bor (kassir uchun)."""
        import app as app_module

        self.tenancy.set_current_tenant(self.tid)
        transport = httpx.ASGITransport(app=app_module.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://market.test",
                                     follow_redirects=False) as client:
            client.cookies.update(self.jar_for(self.kassir, self.tid))
            html = (await client.get("/retail-admin/kassa")).text
            self.assertIn('rel="manifest"', html)
            self.assertIn("/retail-admin/kassa.webmanifest", html)
            self.assertIn('id="wp-full"', html)
            self.assertIn("WEBPOS_PWA", html)

    async def test_the_manager_still_reaches_the_whole_panel(self):
        """Boshqa rollar 100% avvalgidek: menejer panelga kiradi, kassaga majburan tushmaydi."""
        import app as app_module
        from apps.user.models import User, UserType

        self.tenancy.set_current_tenant(self.tid)
        async with self.tenancy.tenant_session(self.tid) as s:
            boss = User(username="mgr1", email="mg@x.uz", password="x", user_type=UserType.MANAGER, company_id=self.tid)
            s.add(boss)
            await s.commit()
            boss_id = boss.id
        transport = httpx.ASGITransport(app=app_module.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://market.test",
                                     follow_redirects=False) as client:
            from apps.user.models import User as U
            async with self.tenancy.tenant_session(self.tid) as s:
                boss = await s.get(U, boss_id)
                cookie = self.cookie_for(boss, self.tid)
            client.cookies.update(self.jar_for(boss, self.tid))
            resp = await client.get("/retail-admin/")
            self.assertEqual(resp.status_code, 200, "menejer — avvalgidek panelda")
            self.assertEqual((await client.get("/retail-admin/sales")).status_code, 200)
            self.assertEqual((await client.get("/retail-admin/products")).status_code, 200)


if __name__ == "__main__":
    unittest.main()
