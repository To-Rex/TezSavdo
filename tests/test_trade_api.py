"""Tashqi savdo mobil API — `/api/v1/trade/...` (JWT, DISTRIBUTION).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_trade_api -v

Qo'riqlanadigan qoidalar:
  * faqat DISTRIBUTION kompaniyalari (boshqa tur — 404), token shart (401);
  * `/bootstrap` — bitta so'rovda profil, ruxsatlar, imkoniyatlar;
  * 1C hisobotlari (mijozlar, akt sverka, buyurtma/moliya, ombor, markirovka, foto hisobot) — 1C xatosi 502;
  * markirovka yozuvi — faqat omborchi/menejer (agent 403);
  * GPS nuqtasi `locations` ga yoziladi, xarita 1C mijoz nuqtalarini qaytaradi;
  * kuryer fotohisoboti rasmlari mobil API manzili bilan qaytadi va token bilan ochiladi.
"""
import io
import os
import unittest
import uuid
from datetime import datetime
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import httpx
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


def jpeg(color=(40, 120, 200)) -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (400, 300), color).save(buf, "JPEG", quality=80)
    return buf.getvalue()


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class TradeApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
                                          "PYTHON_DOTENV_DISABLED": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        self._default_tid = patch.object(tenancy, "DEFAULT_TENANT_ID", None)
        self._default_tid.start()
        self.addCleanup(self._default_tid.stop)
        import apps  # noqa: F401
        import app as app_module  # noqa: F401
        self.app = app_module.app
        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases = []
        self._sessions = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Distr API", db_url=await self.new_db("distr"),
                                                business_type="DISTRIBUTION")).id
        self.retail = (await tenancy.create_tenant("Retail API", db_url=await self.new_db("retail"),
                                                   business_type="RETAIL")).id

        from apps.user.models import User, UserType
        from apps.company.models import Company
        from apps.branch.models import Branch
        async with tenancy.tenant_session(self.tid) as s:
            self.sklad = User(username="sklad", email="s@c.uz", password="x", user_type=UserType.WAREHOUSE,
                              first_name="Sardor", company_id=self.tid)
            self.agent = User(username="agent", email="a@c.uz", password="x", user_type=UserType.AGENT,
                              first_name="Ali", company_id=self.tid)
            s.add_all([self.sklad, self.agent])
            await s.flush()
            s.add(Branch(name="Filial A", company_id=self.tid))
            company = await s.get(Company, self.tid)
            if company is None:
                company = Company(id=self.tid, name="Distr API")
                s.add(company)
            company.base_url = "https://1c.test"
            company.onec_login = "distr"
            company.onec_password = "secret"
            await s.commit()
            self.sklad_id, self.agent_id = self.sklad.id, self.agent.id
        async with tenancy.tenant_session(self.retail) as s:
            r = User(username="r_agent", email="r@c.uz", password="x", user_type=UserType.AGENT,
                     first_name="Ret", company_id=self.retail)
            s.add(r)
            await s.commit()
            self.retail_user_id = r.id
        self.sklad_token = self._token(self.tid, self.sklad_id, "sklad", "WAREHOUSE")
        self.agent_token = self._token(self.tid, self.agent_id, "agent", "AGENT")
        self.retail_token = self._token(self.retail, self.retail_user_id, "r_agent", "AGENT")
        tenancy.set_current_tenant(self.tid)

    def _token(self, tid, uid, username, role):
        from apps.user.jwt_handler import create_access_token
        return create_access_token({"sub": str(uid), "username": username, "user_type": role, "tid": tid})

    async def asyncTearDown(self):
        for cm in self._sessions:
            try:
                await cm.__aexit__(None, None, None)
            except Exception:  # noqa: BLE001
                pass
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_trade_api_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    def client(self, token=None):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),
                                 base_url="http://market.test", headers=headers)

    # ------------------------------------------------------------ auth / bootstrap
    async def test_gate_and_bootstrap(self):
        async with self.client() as c:
            self.assertEqual((await c.get("/api/v1/trade/bootstrap")).status_code, 401)
        async with self.client(self.retail_token) as c:
            self.assertEqual((await c.get("/api/v1/trade/bootstrap")).status_code, 404)
        async with self.client(self.agent_token) as c:
            resp = await c.get("/api/v1/trade/bootstrap")
            self.assertEqual(resp.status_code, 200, resp.text[:300])
            data = resp.json()
            self.assertEqual(data["user"]["name"], "Ali")
            self.assertEqual(data["role"], "AGENT")
            self.assertTrue(data["onec_ready"])
            self.assertFalse(data["can_write_marking"])
            self.assertIn("marking", data["features"])
            self.assertEqual(data["realtime"]["events"], "/api/v1/realtime/events")
            self.assertTrue(any(r["key"] == "DAMAGED" for r in data["reports"]["marking_reasons"]))
        async with self.client(self.sklad_token) as c:
            data = (await c.get("/api/v1/trade/profile")).json()
            self.assertTrue(data["can_write_marking"])
            self.assertEqual(data["user"]["role"], "WAREHOUSE")

    # ------------------------------------------------------------ GPS / xarita / xodimlar
    async def test_map_location_and_staff(self):
        async with self.client(self.agent_token) as c:
            resp = await c.post("/api/v1/trade/location", json={"lat": 41.31, "lng": 69.24, "speed": 8,
                                                                 "accuracy": 5, "device": "mobile"})
            self.assertEqual(resp.status_code, 200, resp.text[:200])
            with patch("apps.trade.onec.customer_locations", AsyncMock(return_value=[{"id": 7, "name": "Aziz",
                                                                                       "lat": 41.3, "lng": 69.2}])):
                data = (await c.get("/api/v1/trade/map")).json()
            self.assertEqual(data["customers"][0]["name"], "Aziz")
            me = [s for s in data["staff"] if s["id"] == self.agent_id][0]
            self.assertAlmostEqual(me["lat"], 41.31, places=2)
            self.assertIsNotNone(me["speed"])
            err = None
            with patch("apps.trade.onec.customer_locations",
                       AsyncMock(side_effect=__import__("apps.trade.onec", fromlist=["OneCError"]).OneCError("yo'q"))):
                err = (await c.get("/api/v1/trade/map")).json()
            self.assertEqual(err["onec_error"], "yo'q")
            staff = (await c.get("/api/v1/trade/staff")).json()
            self.assertTrue(any(s["id"] == self.agent_id for s in staff["rows"]))
            self.assertEqual((await c.get("/api/v1/trade/devices")).status_code, 200)

    # ------------------------------------------------------------ markirovka
    async def test_marking_flow_and_permissions(self):
        async with self.client(self.agent_token) as c:
            resp = await c.post("/api/v1/trade/marking/receive", json={"codes": ["M-1"]})
            self.assertEqual(resp.status_code, 403)
        async with self.client(self.sklad_token) as c:
            resp = await c.post("/api/v1/trade/marking/receive",
                                json={"codes": ["M-1", "M-2", "M-1"], "gtin": "0478"})
            self.assertEqual(resp.status_code, 200, resp.text[:200])
            self.assertEqual(resp.json()["created"], 2)
            data = (await c.get("/api/v1/trade/marking?status=IN_STOCK&q=M-")).json()
            self.assertEqual(len(data["rows"]), 2)
            self.assertTrue(data["can_write"])
            prev = (await c.post("/api/v1/trade/marking/preview", json={"codes": "M-1 M-9"})).json()
            self.assertEqual((prev["ready"], prev["unknown"]), (1, ["M-9"]))
            wo = (await c.post("/api/v1/trade/marking/write-off",
                               json={"codes": ["M-1"], "reason": "DAMAGED", "note": "singan"})).json()
            self.assertEqual(wo["written"], 1)
            hist = (await c.get("/api/v1/trade/marking?status=WRITTEN_OFF")).json()
            self.assertEqual(hist["rows"][0]["write_off_reason_label"], "Yaroqsiz / singan")
            rest = (await c.post("/api/v1/trade/marking/restore", json={"codes": ["M-1"]})).json()
            self.assertEqual(rest["restored"], 1)
            wh = (await c.get("/api/v1/trade/marking/warehouses")).json()
            self.assertIn("warehouses", wh)
            prods = (await c.get("/api/v1/trade/marking/products?q=a")).json()
            self.assertIn("products", prods)

    # ------------------------------------------------------------ 1C hisobotlari
    async def test_1c_reports(self):
        fake_marks = {"data": [{"group_id": 1, "group_name": "P1", "products": [
            {"id": 1, "name": "Non", "mark": "M", "markFull": "F", "boshQoldiq": 1, "kirim": 2,
             "chiqim": 1, "OhirgiQoldiq": 2}]}]}
        clients = {"data": [{"group_id": 1, "group_name": "G1", "clients": [
            {"id": 7, "name": "Aziz", "debt": {"UZS": 100, "USD": 0}}]}]}
        akt = {"data": [{"id_doc": "N1", "date_doc": "10.12", "type_doc": "Sotuv", "debt": 100,
                         "credit": 0, "balance": 100, "detals": []}]}
        orders = {"data": [{"id_doc": 9, "date_doc": "15.12", "client_name": "Aziz", "summa": 500, "qty": 2}]}
        rep = {"OKB": 1, "AKB": 2, "result": 1, "qty_order": 1, "agents": []}
        wh = {"data": [{"group_id": 1, "group_name": "Ichimlik", "products": [
            {"id": 1, "name": "Cola", "qty": 5, "price": 100}]}]}
        photos = {"photo_reports": [{"info": "OK", "url": "https://1c.test/photo/1.jpg", "lat": 41.3,
                                     "long": 69.2, "date": "15.12.2026", "user": "Ali", "client": "Aziz"}]}
        async with self.client(self.agent_token) as c:
            with patch("apps.trade.onec.marks_by_group", AsyncMock(return_value=fake_marks)):
                data = (await c.get("/api/v1/trade/marking/marks")).json()
                self.assertEqual(data["meta"]["products"], 1)
            with patch("apps.trade.onec.invoice_marks_by_group", AsyncMock(return_value=fake_marks)):
                data = (await c.get("/api/v1/trade/marking/invoice")).json()
                self.assertEqual(data["groups"][0]["name"], "P1")
            with patch("apps.trade.onec.clients_by_group", AsyncMock(return_value=clients)):
                data = (await c.get("/api/v1/trade/clients")).json()
                self.assertEqual(data["meta"]["debt_uzs"], 100.0)
            with patch("apps.trade.onec.akt_sverka", AsyncMock(return_value=akt)):
                data = (await c.get("/api/v1/trade/clients/7/akt-sverka?date_from=2026-12-01&date_to=2026-12-15")).json()
                self.assertEqual(data["totals"]["balance"], 100.0)
            with patch("apps.trade.onec.orders", AsyncMock(return_value=orders)):
                data = (await c.get("/api/v1/trade/orders")).json()
                self.assertEqual(data["count"], 1)
                data = (await c.get("/api/v1/trade/finance")).json()
                self.assertEqual(data["meta"]["amount"], 500.0)
            with patch("apps.trade.onec.report_by_client", AsyncMock(return_value=rep)):
                data = (await c.get("/api/v1/trade/reports/client")).json()
                self.assertEqual(data["akb"], 2.0)
            with patch("apps.trade.onec.products_by_group", AsyncMock(return_value=wh)):
                data = (await c.get("/api/v1/trade/warehouse")).json()
                self.assertEqual(data["source"], "1c")
                self.assertEqual(data["meta"]["products"], 1)
            with patch("apps.trade.onec.photo_reports", AsyncMock(return_value=photos)):
                data = (await c.get("/api/v1/trade/photo-reports/tabs?tab=photos")).json()
                self.assertEqual(data["count"], 1)
                self.assertTrue(data["rows"][0]["url"].startswith("/api/v1/trade/photo-reports/1c-image"))
            with patch("apps.trade.onec.client_image", AsyncMock(return_value=(b"RIFFxxxx", "image/jpeg"))):
                img = await c.get("/api/v1/trade/photo-reports/1c-image?path=/photo/1.jpg")
                self.assertEqual(img.status_code, 200)
                self.assertEqual(img.headers["content-type"], "image/jpeg")
            # 1C xatosi — 502
            with patch("apps.trade.onec.orders", AsyncMock(side_effect=__import__("apps.trade.onec", fromlist=["OneCError"]).OneCError("1C yo'q"))):
                resp = await c.get("/api/v1/trade/orders")
                self.assertEqual(resp.status_code, 502)
                self.assertIn("1C", resp.json()["detail"])

    async def test_dashboard_1c_and_activation(self):
        sales = {"total_summa": 900, "qty_order": 3, "sales": [{"category_id": 1, "category_name": "C",
                                                                 "qty": 2, "summa": 900, "products": []}], "agents": []}
        rep = {"OKB": 10, "AKB": 20, "agents": []}
        act = {"data": [{"id": "r1", "branch_name": "F", "user_name": "Ali", "DeviceID": "D1",
                         "registered": False, "system": "Android"}]}
        async with self.client(self.agent_token) as c:
            with patch("apps.trade.onec.sales_summary", AsyncMock(return_value=sales)), \
                    patch("apps.trade.onec.report_by_client", AsyncMock(return_value=rep)):
                resp = await c.get("/api/v1/trade/reports/dashboard?date_from=2026-12-01&date_to=2026-12-15")
                self.assertEqual(resp.status_code, 200, resp.text[:200])
                data = resp.json()
                self.assertEqual(data["sales"]["total_sum"], 900.0)
                self.assertEqual(data["report"]["akb"], 20.0)
                self.assertIn("max-age=30", resp.headers.get("cache-control", ""))
            with patch("apps.trade.onec.activation_requests", AsyncMock(return_value=act)):
                data = (await c.get("/api/v1/trade/devices/activation")).json()
                self.assertEqual(data["meta"]["pending"], 1)
            with patch("apps.trade.onec.activate_device", AsyncMock(return_value={"ok": True})):
                resp = await c.post("/api/v1/trade/devices/activation", json={"id": "r1"})
                self.assertEqual(resp.status_code, 403)          # agent yozmaydi
        async with self.client(self.sklad_token) as c:
            with patch("apps.trade.onec.activate_device", AsyncMock(return_value={"ok": True})) as call:
                resp = await c.post("/api/v1/trade/devices/activation", json={"id": "r1"})
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(call.await_args.args[1], "r1")

    # ------------------------------------------------------------ lokal endpointlar
    async def test_local_endpoints(self):
        async with self.client(self.agent_token) as c:
            dash = (await c.get("/api/v1/trade/dashboard")).json()
            self.assertIn("today_sum", dash)
            self.assertIn("recent", dash)
            sales = (await c.get("/api/v1/trade/sales?period=today")).json()
            self.assertIn("rows", sales)
            pays = (await c.get("/api/v1/trade/payments?period=month")).json()
            self.assertIn("rows", pays)
            cust = (await c.get("/api/v1/trade/customers")).json()
            self.assertIn("rows", cust)
            summary = (await c.get("/api/v1/trade/reports/summary?days=7")).json()
            self.assertIn("daily", summary)
            # 1C xato bersa ombor lokal manbaga tushadi
            with patch("apps.trade.onec.products_by_group",
                       AsyncMock(side_effect=__import__("apps.trade.onec", fromlist=["OneCError"]).OneCError("yo'q"))):
                data = (await c.get("/api/v1/trade/warehouse")).json()
                self.assertEqual(data["source"], "local")

    # ------------------------------------------------------------ kuryer fotohisoboti rasmlari
    async def test_delivery_photos_mobile_urls(self):
        from apps.customer.control_models import CustomerAccount, CustomerOrder
        from apps.telegram_courier.control_models import DeliveryPhoto
        from apps.product import images
        from apps.telegram_courier import photos
        now = datetime.now()
        async with self.tenancy.control_session() as cs:
            acc = CustomerAccount(phone="998900000009", name="Aziz")
            cs.add(acc)
            await cs.flush()
            o = CustomerOrder(account_id=acc.id, tenant_id=self.tid, status="DELIVERED",
                              total_amount=Decimal("1000"), address="Manzil",
                              courier_user_id=self.agent_id, courier_name="Ali", delivered_at=now,
                              photo_report="DONE", photo_count=1)
            cs.add(o)
            await cs.flush()
            ph = DeliveryPhoto(tenant_id=self.tid, order_id=o.id, courier_user_id=self.agent_id,
                               courier_name="Ali", tg_file_id="f", tg_unique_id="u",
                               stored=True, caption="Yetkazildi")
            cs.add(ph)
            await cs.flush()
            photo_id = ph.id
            await cs.commit()
        store = images.MemoryImageStore()
        images.use_store(store)
        self.addCleanup(images.use_store, None)
        large, thumb, _w, _h = photos._process(jpeg())
        store.put(photos.object_key(self.tid, o.id, photo_id, "large"), large, "image/webp")
        store.put(photos.object_key(self.tid, o.id, photo_id, "thumb"), thumb, "image/webp")

        async with self.client(self.agent_token) as c:
            data = (await c.get("/api/v1/trade/photo-reports/delivery?period=7d")).json()
            self.assertEqual(data["kpis"]["delivered"], 1)
            url = data["rows"][0]["photos"][0]["thumb_url"]
            self.assertEqual(url, f"/api/v1/trade/photo-reports/photo/{photo_id}?size=thumb")
            img = await c.get(url)
            self.assertEqual(img.status_code, 200)
            self.assertEqual(img.headers["content-type"], "image/webp")
            self.assertEqual(img.content[:4], b"RIFF")
