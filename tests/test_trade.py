"""Tashqi savdo (`/trade`) — alohida modul testlari.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_trade -v

Qo'riqlanadigan qoidalar:
  * panel faqat DISTRIBUTION kompaniyasida; boshqa turda 404 (mavjud modullar tegilmaydi);
  * login: adminlar admin panelda qoladi, qolgan xodimlar `/trade` ga;
  * 1C — faqat ro'yxatdagi yo'llar, Basic auth, kompaniya manzili;
  * xodim faqat o'z (yoki o'ziga bo'ysunuvchilar) yo'lini ko'radi;
  * GPS nuqtasi `locations` jadvaliga yoziladi va realtime shinaga chiqadi.
"""
import os
import unittest
import uuid
from datetime import datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.requests import Request

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


def req(path, query: str = "", method: str = "GET", cookies: str = ""):
    headers = [(b"host", b"market.test")]
    if cookies:
        headers.append((b"cookie", cookies.encode()))
    return Request({"type": "http", "http_version": "1.1", "method": method, "scheme": "https",
                    "server": ("market.test", 443), "client": ("127.0.0.1", 0), "root_path": "",
                    "path": path, "raw_path": path.encode(), "query_string": query.encode(),
                    "headers": headers})


class TradeUnitTests(unittest.TestCase):
    def test_business_type_is_distribution(self):
        from apps.company.business import DISTRIBUTION, business_context, normalize

        self.assertEqual(normalize("distribution"), DISTRIBUTION)
        from apps.company.business import BUSINESS_TYPES
        self.assertEqual(BUSINESS_TYPES[DISTRIBUTION], "Distribution 1C")
        biz = business_context(type("T", (), {"business_type": DISTRIBUTION})())
        self.assertTrue(biz["is_distribution"])
        self.assertEqual(biz["brand"], "Distribution 1C")

    def test_period_ranges(self):
        from apps.trade.service import period_range

        start, end = period_range("today")
        self.assertEqual(start.date(), end.date() - timedelta(days=1))
        start, end = period_range("", "2026-01-02", "2026-01-03")
        self.assertEqual((start.date().isoformat(), end.date().isoformat()),
                         ("2026-01-02", "2026-01-04"))

    def test_onec_paths_and_urls_are_restricted(self):
        from apps.trade import onec

        self.assertEqual(onec._check_path("/hs/manager/api/GetlistordersAll"),
                         "/hs/manager/api/GetlistordersAll")
        for bad in ("/hs/manager/api/../../admin", "/other/api/x", "//evil.example/x"):
            with self.assertRaises(onec.OneCError):
                onec._check_path(bad)
        company = type("C", (), {"base_url": "https://1c.example.uz", "onec_login": "u", "onec_password": "p"})()
        self.assertEqual(onec._base(company), "https://1c.example.uz")
        for bad in ("ftp://1c.example.uz", "", "https://user:pass@1c.example.uz"):
            company.base_url = bad
            with self.assertRaises(onec.OneCError):
                onec._base(company)
        company.base_url = "https://1c.example.uz"
        self.assertEqual(onec._creds(company), ("u", "p"))
        company.onec_login = ""
        with self.assertRaises(onec.OneCError):
            onec._creds(company)

    def test_money_and_qty_filters(self):
        from apps.trade.routes import _money, _qty

        self.assertEqual(_money("1234567.5"), "1 234 567.5")
        self.assertEqual(_qty("2.500"), "2.5")
        self.assertEqual(_qty("0"), "0")


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class TradeDbTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        from unittest.mock import patch
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
                                           "PYTHON_DOTENV_DISABLED": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        self._default_tid = patch.object(tenancy, "DEFAULT_TENANT_ID", None)
        self._default_tid.start()
        self.addCleanup(self._default_tid.stop)
        import apps  # noqa: F401
        import app  # noqa: F401
        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases = []
        self._sessions = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Distr Demo", db_url=await self.new_db("distr"),
                                                business_type="DISTRIBUTION")).id
        self.retail = (await tenancy.create_tenant("Retail Demo", db_url=await self.new_db("retail"),
                                                   business_type="RETAIL")).id
        from apps.user.models import User, UserType
        async with tenancy.tenant_session(self.tid) as s:
            self.man = User(username="mgr", email="m@c.uz", password="x", user_type=UserType.MANAGER,
                            first_name="Murod", company_id=self.tid)
            self.agent = User(username="ag", email="a@c.uz", password="x", user_type=UserType.AGENT,
                              first_name="Ali", company_id=self.tid)
            self.adm = User(username="adm", email="ad@c.uz", password="x", user_type=UserType.ADMIN,
                            company_id=self.tid)
            s.add_all([self.man, self.agent, self.adm])
            await s.flush()
            self.agent.manager_id = self.man.id
            await s.commit()
            self.man_id, self.agent_id, self.adm_id = self.man.id, self.agent.id, self.adm.id
        tenancy.set_current_tenant(self.tid)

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
        name = f"test_trade_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def session_for(self, tid, user):
        from apps.trade.auth import TradeCtx
        from apps.company.business import business_context
        from apps.company.models import Company
        from apps.user.jwt_handler import create_access_token
        token = create_access_token({"sub": str(user.id), "username": user.username,
                                     "user_type": user.user_type.value, "tid": tid})
        request = req("/trade", cookies=f"retail_admin_token={token}")
        sess = self.tenancy.tenant_session(tid)
        session = await sess.__aenter__()
        self._sessions.append(sess)
        tenant = await self.tenancy.get_tenant(tid)
        company = await session.get(Company, tid)
        ctx = TradeCtx(user=user, tenant=tenant, company=company, biz=business_context(tenant),
                       branch_id=user.branch_id)
        return request, session, ctx

    async def _plain_session(self):
        cm = self.tenancy.tenant_session(self.tid)
        self._sessions.append(cm)
        return await cm.__aenter__()

    async def reload_user(self, tid, user_id):
        async with self.tenancy.tenant_session(tid) as s:
            from apps.user.models import User
            return await s.get(User, user_id)

    async def test_login_redirect_and_business_gate(self):
        from apps.retail_admin.routes import landing_for
        from apps.trade.auth import trade_ctx
        from apps.trade.service import period_range

        man = await self.reload_user(self.tid, self.man_id)
        adm = await self.reload_user(self.tid, self.adm_id)
        ag = await self.reload_user(self.tid, self.agent_id)
        self.assertEqual(landing_for(man, self.tid), "/trade")
        self.assertEqual(landing_for(ag, self.tid), "/trade")
        self.assertIsNone(landing_for(adm, self.tid))
        # cookie yo'q — login sahifasiga 303
        from fastapi import HTTPException
        from apps.trade.auth import trade_ctx as ctx_dep
        with self.assertRaises(HTTPException) as anon:
            await ctx_dep(req("/trade"), session=await self._plain_session())
        self.assertEqual(anon.exception.status_code, 303)
        self.assertEqual(anon.exception.headers["Location"], "/retail-admin/login")
        # cookie bilan — ctx to'g'ri quriladi
        request, session, _ = await self.session_for(self.tid, man)
        got = await ctx_dep(request, session=session)
        self.assertEqual(got.user.id, self.man_id)
        self.assertEqual(got.biz["type"], "DISTRIBUTION")
        # boshqa tur — panel yo'q
        from apps.user.models import User, UserType
        async with self.tenancy.tenant_session(self.retail) as s:
            u = User(username="rm", email="rm@c.uz", password="x", user_type=UserType.MANAGER,
                     company_id=self.retail)
            s.add(u); await s.commit(); rid = u.id
        self.tenancy.set_current_tenant(self.retail)
        try:
            req_retail, sess, _ = await self.session_for(self.retail, u)
            from fastapi import HTTPException
            with self.assertRaises(HTTPException) as cm:
                await trade_ctx(req_retail, session=sess)
            self.assertEqual(cm.exception.status_code, 404)
        finally:
            self.tenancy.set_current_tenant(self.tid)

    async def test_dashboard_and_pages_render(self):
        from apps.trade.routes import (dashboard, map_page, customers, customer_page, staff, warehouse,
                                      devices, reports, orders, sales, payments)

        man = await self.reload_user(self.tid, self.man_id)
        request, session, ctx = await self.session_for(self.tid, man)
        html = (await dashboard(request, ctx=ctx, session=session)).body.decode()
        self.assertIn("Bosh sahifa", html)
        self.assertIn("Distribution 1C", html)
        self.assertIn("Jonli xarita", html)
        html = (await map_page(request, ctx=ctx, session=session)).body.decode()
        self.assertIn("leaflet", html.lower())
        self.assertIn("/trade/ws", (await self._static_js()))
        await customers(request, q="", page=1, ctx=ctx, session=session)
        await staff(request, ctx=ctx, session=session)
        await warehouse(request, q="", ctx=ctx, session=session)
        await devices(request, ctx=ctx, session=session)
        await reports(request, days=14, ctx=ctx, session=session)
        await payments(request, period="month", date_from="", date_to="", q="", page=1, ctx=ctx, session=session)
        await orders(request, period="week", date_from="", date_to="", ctx=ctx, session=session)
        await sales(request, period="today", date_from="", date_to="", q="", page=1, ctx=ctx, session=session)
        from apps.customer.models import Customer
        async with self.tenancy.tenant_session(self.tid) as s2:
            c = Customer(name="Mijoz Test", phone_number="99890", balance=1000, company_id=self.tid)
            s2.add(c); await s2.commit(); cid = c.id
        html = (await customer_page(cid, request, ctx=ctx, session=session)).body.decode()
        self.assertIn("Mijoz Test", html)

    async def _static_js(self):
        from pathlib import Path
        return (Path(__file__).resolve().parent.parent / "static/trade/trade.js").read_text("utf-8")

    async def test_location_save_history_and_visibility(self):
        from apps.trade import service
        from apps.trade.routes import api_history

        agent = await self.reload_user(self.tid, self.agent_id)
        _req, session, ctx = await self.session_for(self.tid, agent)
        now = datetime.now()
        await service.save_location(session, agent, lat=41.31, lng=69.24, device="test")
        data = await service.map_data(session, user=agent, branch_id=None, selected_user=agent.id)
        self.assertEqual(data["selected_user"], agent.id)
        self.assertGreaterEqual(len(data["tracks"]), 1)
        self.assertEqual([r["id"] for r in data["staff"]], [agent.id])
        # agent boshqa xodim yo'lini ko'rmaydi
        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as cm:
            await api_history(user_id=self.man_id, day="", ctx=ctx, session=session)
        self.assertEqual(cm.exception.status_code, 403)

    async def test_map_gps_quality_and_client_endpoints(self):
        from apps.trade import service
        from apps.trade.routes import api_client, api_client_image
        from fastapi import HTTPException

        agent = await self.reload_user(self.tid, self.agent_id)
        _req, session, ctx = await self.session_for(self.tid, agent)
        await service.save_location(session, agent, lat=41.3, lng=69.2, speed=8.5, accuracy=4, bearing=90)
        data = await service.map_data(session, user=agent, branch_id=None, selected_user=agent.id)
        row = [r for r in data["staff"] if r["id"] == agent.id][0]
        self.assertEqual(row["speed"], 8.5)
        self.assertEqual(row["accuracy"], 4.0)
        self.assertEqual(data["tracks"][-1]["speed"], 8.5)
        # 1C yo'q — mijoz ma'lumoti 500 emas, sabab bilan qaytadi
        resp = await api_client(123, ctx=ctx)
        payload = __import__("json").loads(resp.body)
        self.assertIsNone(payload["info"])
        self.assertIn("1C", payload["error"])
        # rasm yo'li faqat 1C hostidagi path
        with self.assertRaises(HTTPException) as cm:
            await api_client_image(path="https://evil.example/x.jpg", ctx=ctx)
        self.assertEqual(cm.exception.status_code, 404)

    async def test_api_map_works_without_onec(self):
        from apps.trade.routes import api_map
        import json
        man = await self.reload_user(self.tid, self.man_id)
        request, session, ctx = await self.session_for(self.tid, man)
        resp = await api_map(request=request, user_id=None, day="", ctx=ctx, session=session)
        data = json.loads(resp.body)
        self.assertIn("staff", data)
        self.assertIn("branches", data)
        self.assertTrue(data["onec_error"])          # kompaniyada 1C manzili yo'q — jim yiqilmaydi

    async def test_admin_sees_all_staff(self):
        from apps.trade import service
        adm = await self.reload_user(self.tid, self.adm_id)
        _req, session, _ctx = await self.session_for(self.tid, adm)
        self.assertIsNone(await service.visible_user_ids(session, adm))
