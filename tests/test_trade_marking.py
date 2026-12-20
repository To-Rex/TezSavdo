"""Tashqi savdo: «Markirovka», «Markirovka chiqim» va «Foto hisobotlar».

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_trade_marking -v

Qo'riqlanadigan qoidalar:
  * qabul (receive) — IN_STOCK, mavjud kod yangilanadi, chiqim izi tozalanadi;
  * chiqim — faqat IN_STOCK; SOLD/chiqarilgan kod sabab bilan o'tkazib yuboriladi;
    kim/qachon/sabab yoziladi; tiklash (restore) izni tozalaydi;
  * yozish huquqi — omborchi/menejer/direktor/admin; agent faqat ko'radi (403);
  * foto hisobotlar — kompaniya va filial doirasi, rasm baytlari (404 begona);
  * har yozuvdan keyin `trade.marking` hodisasi tarqaladi (sahifa o'zi yangilanadi).
"""
import io
import os
import unittest
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


class TradeReportUnitTests(unittest.TestCase):
    """1C hisobotlarini normallashtirish (Eski Distr shakllari) — bazasiz."""

    def test_marks_and_invoice_groups(self):
        from apps.trade import reports

        groups = reports.marks_groups({"data": [{
            "group_id": "7", "group_name": "Partiya 1",
            "products": [{"id": "11", "name": "Non", "markFull": "FULL", "mark": "GTIN",
                          "boshQoldiq": "10", "kirim": "5", "chiqim": 2, "OhirgiQoldiq": "13"}]}]})
        self.assertEqual(groups[0]["id"], 7)
        self.assertEqual(groups[0]["products"][0]["closing"], 13.0)
        meta = reports.marks_meta(groups)
        self.assertEqual((meta["groups"], meta["products"], meta["in"], meta["out"], meta["closing"]),
                         (1, 1, 5.0, 2.0, 13.0))
        header, rows = reports.marks_export(groups)
        self.assertEqual(rows[0][0], "Partiya 1")
        self.assertEqual(len(header), 9)

        inv = reports.invoice_groups({"data": [{
            "group_id": 5, "group_name": "Nakladnoy",
            "products": [{"id": 1, "name": "Non", "mark": "M", "markFull": "F",
                          "client_id": 3, "client_name": "Aziz", "client_yur_name": "MChJ"}]}]})
        self.assertEqual(inv[0]["products"][0]["client"], "Aziz")
        self.assertEqual(reports.invoice_meta(inv)["clients"], 1)

    def test_photo_rows_and_exports(self):
        from apps.trade import reports

        company = type("C", (), {"base_url": "https://1c.example.uz", "onec_login": "u", "onec_password": "p"})()
        photos = reports.photos_rows(company, {"photo_reports": [
            {"info": "OK", "url": "https://1c.example.uz/photo/1.jpg", "lat": "41.3", "long": "69.2",
             "date": "15.12.2026 10:00", "user": "Ali", "client": "Aziz"},
            {"info": "OK", "url": "https://evil.example/x.jpg", "lat": 0, "long": 0,
             "date": "", "user": "", "client": "Bek"},
            {"info": "OK", "url": "/photo/3.jpg", "client": "Sut"},
        ]})
        self.assertTrue(photos[0]["url"].startswith("/trade/report/1c-image?path="))
        self.assertTrue(photos[0]["has_location"])
        self.assertEqual(photos[1]["url"], "")
        self.assertTrue(photos[2]["url"].startswith("/trade/report/1c-image"))

        orders = reports.orders_rows({"data": [{
            "id_doc": 9, "date_doc": "15.12", "client_name": "Aziz",
            "agent": {"agent_name": "Ali"}, "summa": "1000", "qty": 2, "status": "Yetkazilgan",
            "products": [{"product_name": "Non", "qty": 2, "price": 500, "sum": 1000}]}]})
        self.assertEqual(orders[0]["agent"], "Ali")
        self.assertEqual(orders[0]["products"][0]["sum"], 1000.0)
        self.assertEqual(len(reports.orders_export(orders)[1][0]), 10)

        pays = reports.payments_rows({"data": [{
            "id_doc": 1, "date": "15.12", "cash": 500, "card": 0, "click": 0,
            "client": {"client_name": "Aziz"}, "user": {"user_name": "Ali"}, "comment": ""}]})
        self.assertEqual((pays[0]["client"], pays[0]["user"], pays[0]["cash"]), ("Aziz", "Ali", 500.0))

        rej = reports.rejects_rows({"rejects": [{"client": "Bek", "info": "Yo‘q", "comment": "",
                                                 "user": "Ali", "date": "15.12", "lat": 41, "long": 69}]})
        self.assertEqual(len(reports.rejects_export(rej)[1]), 1)

    def test_clients_akt_warehouse_report_finance(self):
        from apps.trade import reports

        groups = reports.clients_groups({"data": [{
            "group_id": 1, "group_name": "G1", "clients": [
                {"id": 7, "name": "Aziz", "INN": "301", "Phone": "99", "debt": {"UZS": 1200, "USD": 5},
                 "agent": {"agent_name": "Ali"}},
                {"id": 8, "name": "Bek", "debt": 0}]}]})
        self.assertEqual(groups[0]["clients"][0]["debt_uzs"], 1200.0)
        self.assertEqual(groups[0]["clients"][0]["debt_usd"], 5.0)
        self.assertEqual(groups[0]["clients"][0]["agent"], "Ali")
        meta = reports.clients_meta(groups)
        self.assertEqual((meta["clients"], meta["with_debt"], meta["debt_uzs"]), (2, 1, 1200.0))
        self.assertEqual(len(reports.clients_export(groups)[1]), 2)

        docs = reports.akt_rows({"data": [
            {"id_doc": "N1", "date_doc": "10.12", "type_doc": "Sotuv", "debt": 100, "credit": 0,
             "balance": 100, "detals": [{"osnova": "Non", "ed_izm": "dona", "sena": "5", "qty": "20",
                                         "debt": 100, "credit": 0}]}]})
        self.assertEqual(docs[0]["details"][0]["qty"], 20.0)
        self.assertEqual(reports.akt_totals(docs)["balance"], 100.0)
        self.assertEqual(len(reports.akt_export(docs)[1]), 1)

        wh = reports.warehouse_groups({"data": [{"group_id": 1, "group_name": "Ichimlik", "products": [
            {"id": 1, "name": "Cola", "unit": "dona", "qty": "10", "bron": 2, "markirovka": 1,
             "store_name": "Ombor", "price": "12000", "cry": "UZS"}]}]})
        self.assertEqual(wh[0]["products"][0]["qty"], 10.0)
        wmeta = reports.warehouse_meta(wh)
        self.assertEqual((wmeta["products"], wmeta["stores"], wmeta["amount"]), (1, 1, 120000.0))
        self.assertEqual(len(reports.warehouse_export(wh)[1]), 1)

        rep = reports.report_by_client({"OKB": 1, "AKB": 2, "result": 1, "qty_order": 3,
                                        "qty_photo": 4, "qty_rejected": 1, "qty_returned": 0,
                                        "agents": [{"agent_id": 1, "agent_name": "Ali", "qty": 10,
                                                    "summa": 500, "groups": [{
                                                        "group_id": 1, "group_name": "G1",
                                                        "clients": [{"client_id": 7, "client_name": "Aziz",
                                                                     "qty": 10, "summa": 500,
                                                                     "qty_persent": 100, "summa_persent": 100,
                                                                     "qty_visit": 2, "qty_payment": 1,
                                                                     "qty_order": 1, "qty_photo": 1,
                                                                     "qty_returned": 0}]}]}]})
        self.assertEqual(rep["agents"][0]["groups"][0]["clients"][0]["sum"], 500.0)
        self.assertEqual(rep["orders"], 3)
        self.assertEqual(len(reports.report_export(rep)[1]), 1)

        rows = reports.orders_rows({"data": [{"id_doc": 1, "summa": 100, "qty": 2,
                                               "client_name": "Aziz", "status": "Yangi"}]})
        self.assertEqual(reports.finance_meta(rows)["amount"], 100.0)
        self.assertEqual(len(reports.finance_export(rows)[1]), 1)

    def test_dashboard_and_activation_normalizers(self):
        from apps.trade import reports

        sales = reports.sales_by_category({
            "total_qty": "10", "total_summa": "5000", "qty_order": 2, "qty_clients": 3,
            "average": "2500", "plan": 100, "fact": 80, "rusult": 80,
            "agents": [{"agent_id": "a1", "agent_name": "Ali", "total_qty": 10, "total_summa": 5000,
                        "qty_order": 2, "qty_clients": 3, "average": 2500}],
            "sales": [{"category_id": 1, "category_name": "Ichimlik", "qty": 10, "summa": 5000,
                       "summa_persent": 100, "products": [
                           {"product_id": 1, "product_name": "Cola", "unit": "dona", "qty": 10,
                            "summa": 5000, "summa_persent": 100}]}]})
        self.assertEqual(sales["total_sum"], 5000.0)
        self.assertEqual(sales["result"], 80.0)
        self.assertEqual(sales["agents"][0]["name"], "Ali")
        self.assertEqual(sales["sales"][0]["products"][0]["name"], "Cola")

        rows = reports.activation_rows({"data": [
            {"id": "r1", "date": "15.12.2026", "branch_name": "Chilonzor", "user_name": "Ali",
             "DeviceID": "ABC12345", "registered": False, "system": "Android 14"},
            {"id": "r2", "date": "14.12.2026", "branch_name": "Yunusobod", "user_name": "Murod",
             "DeviceID": "XYZ98765", "registered": True, "system": "iOS 18"}]})
        self.assertEqual(rows[0]["device_id"], "ABC12345")
        self.assertEqual(reports.activation_meta(rows), {"total": 2, "pending": 1, "approved": 1})

    def test_date_param_and_1c_paths(self):
        from apps.trade import onec, reports

        self.assertEqual(reports.date_param("2026-12-15"), "20261215")
        self.assertEqual(reports.date_param("20261215"), "20261215")
        self.assertEqual(reports.date_param(""), "")
        for path in ("/hs/manager/api/Getmarksbygroup", "/hs/manager/api/GetInvoicemarksbygroup",
                     "/hs/manager/api/akt_sverka", "/hs/manager/api/GetClientsbyGroup",
                     "/hs/manager/api/Getproductsbygroup", "/hs/manager/api/get_report_by_client",
                     "/hs/manager/api/GetListQueryActivation", "/hs/manager/api/ActivationDevice"):
            self.assertEqual(onec._check_path(path), path)


def req(path, query: str = "", method: str = "GET", cookies: str = ""):
    from starlette.requests import Request
    headers = [(b"host", b"market.test")]
    if cookies:
        headers.append((b"cookie", cookies.encode()))
    return Request({"type": "http", "http_version": "1.1", "method": method, "scheme": "https",
                    "server": ("market.test", 443), "client": ("127.0.0.1", 0), "root_path": "",
                    "path": path, "raw_path": path.encode(), "query_string": query.encode(),
                    "headers": headers})


class JsonRequest:
    """`await request.json()` ishlatadigan route'lar uchun minimal so'rov."""

    def __init__(self, body):
        self._body = body

    async def json(self):
        return self._body


def jpeg(color=(40, 120, 200)) -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (600, 450), color).save(buf, "JPEG", quality=80)
    return buf.getvalue()


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class TradeMarkingTests(unittest.IsolatedAsyncioTestCase):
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
        import app  # noqa: F401
        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases = []
        self._sessions = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Distr Marking", db_url=await self.new_db("distr"),
                                                business_type="DISTRIBUTION")).id
        self.other = (await tenancy.create_tenant("Distr Other", db_url=await self.new_db("other"),
                                                  business_type="DISTRIBUTION")).id

        from apps.user.models import User, UserType
        from apps.product.models import Product
        from apps.warehouse.models import Warehouse
        from apps.marking.models import MarkingCode, MarkingCodeStatus
        from apps.branch.models import Branch
        async with tenancy.tenant_session(self.tid) as s:
            self.man = User(username="mgr", email="m@c.uz", password="x", user_type=UserType.MANAGER,
                            first_name="Murod", company_id=self.tid)
            self.sklad = User(username="sklad", email="s@c.uz", password="x", user_type=UserType.WAREHOUSE,
                              first_name="Sardor", company_id=self.tid)
            self.agent = User(username="ag", email="a@c.uz", password="x", user_type=UserType.AGENT,
                              first_name="Ali", company_id=self.tid)
            s.add_all([self.man, self.sklad, self.agent])
            await s.flush()
            self.man_id, self.sklad_id, self.agent_id = self.man.id, self.sklad.id, self.agent.id
            br = Branch(name="Filial A", company_id=self.tid)
            s.add(br)
            await s.flush()
            self.branch_id = br.id
            wh = Warehouse(name="Asosiy", company_id=self.tid, branch_id=br.id, is_main=True)
            s.add(wh)
            await s.flush()
            self.wh_id = wh.id
            p1 = Product(name="Coca-Cola", external_id="1001", company_id=self.tid, is_active=True)
            p2 = Product(name="Non", external_id="1002", company_id=self.tid, is_active=True)
            s.add_all([p1, p2])
            await s.flush()
            self.p1, self.p2 = p1.id, p2.id
            now = datetime.now()
            self.codes = [
                MarkingCode(code="CODE-IN-1", gtin="04780001", product_id=p1.id, warehouse_id=wh.id,
                            status=MarkingCodeStatus.IN_STOCK, received_at=now),
                MarkingCode(code="CODE-IN-2", gtin="04780002", product_id=p2.id, warehouse_id=wh.id,
                            status=MarkingCodeStatus.IN_STOCK, received_at=now),
                MarkingCode(code="CODE-SOLD", gtin="04780003", product_id=p1.id, warehouse_id=wh.id,
                            status=MarkingCodeStatus.SOLD, received_at=now, sold_at=now),
                MarkingCode(code="CODE-WO", gtin="04780004", product_id=p2.id, warehouse_id=wh.id,
                            status=MarkingCodeStatus.WRITTEN_OFF, received_at=now,
                            written_off_at=now - timedelta(days=1), written_off_by=None,
                            write_off_reason="LOST", write_off_note="yo'qoldi"),
            ]
            s.add_all(self.codes)
            await s.commit()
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
        name = f"test_trade_mk_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def session_for(self, tid, user):
        from apps.trade.auth import TradeCtx
        from apps.company.business import business_context
        from apps.company.models import Company
        cm = self.tenancy.tenant_session(tid)
        session = await cm.__aenter__()
        self._sessions.append(cm)
        tenant = await self.tenancy.get_tenant(tid)
        company = await session.get(Company, tid)
        ctx = TradeCtx(user=user, tenant=tenant, company=company, biz=business_context(tenant),
                       branch_id=user.branch_id)
        return session, ctx

    async def control(self):
        cm = self.tenancy.control_session()
        session = await cm.__aenter__()
        self._sessions.append(cm)
        return session

    async def reload_user(self, user_id):
        async with self.tenancy.tenant_session(self.tid) as s:
            from apps.user.models import User
            return await s.get(User, user_id)

    # ------------------------------------------------------------ markirovka
    async def test_marking_page_and_filters(self):
        from apps.trade import marking
        from apps.trade.marking_routes import marking_page, api_marking

        sklad = await self.reload_user(self.sklad_id)
        session, ctx = await self.session_for(self.tid, sklad)
        page = await marking_page(req("/trade/marking"), status="", q="", page=1, warehouse_id="",
                                  ctx=ctx, session=session)
        html = page.body.decode()
        self.assertIn("Markirovka", html)
        self.assertIn("CODE-IN-1", html)
        self.assertIn("Kirim", html)

        data = await marking.list_codes(session, status="IN_STOCK", q="")
        self.assertEqual(data["counts"]["IN_STOCK"], 2)
        self.assertEqual(data["counts"]["SOLD"], 1)
        self.assertEqual(data["counts"]["WRITTEN_OFF"], 1)
        self.assertEqual([r["code"] for r in data["rows"]], ["CODE-IN-2", "CODE-IN-1"])
        # qidiruv tovar nomi bo'yicha ham
        data = await marking.list_codes(session, q="Coca")
        self.assertTrue(all("Coca" in (r["product"] or "") for r in data["rows"]))

        resp = await api_marking(status="SOLD", q="", page=1, per=50, warehouse_id="", reason="",
                                 period="30d", date_from="", date_to="", ctx=ctx, session=session)
        import json
        payload = json.loads(resp.body)
        self.assertEqual(payload["can_write"], True)
        self.assertEqual([r["code"] for r in payload["rows"]], ["CODE-SOLD"])

    async def test_1c_report_endpoints_with_fake(self):
        from unittest.mock import AsyncMock, patch
        import json
        from apps.trade import onec
        from apps.trade.report_routes import api_marks, api_invoice_marks, api_photo_tab, export_marks

        man = await self.reload_user(self.man_id)
        _session, ctx = await self.session_for(self.tid, man)
        fake = {"data": [{"group_id": 1, "group_name": "P1", "products": [
            {"id": 1, "name": "Non", "mark": "M", "markFull": "F",
             "boshQoldiq": 1, "kirim": 2, "chiqim": 3, "OhirgiQoldiq": 0}]}]}
        with patch.object(onec, "marks_by_group", AsyncMock(return_value=fake)):
            resp = await api_marks(ctx=ctx)
            payload = json.loads(resp.body)
            self.assertEqual(payload["meta"]["groups"], 1)
            self.assertEqual(payload["groups"][0]["products"][0]["closing"], 0.0)
            xlsx = await export_marks(ctx=ctx)
            self.assertEqual(xlsx.body[:2], b"PK")
        with patch.object(onec, "invoice_marks_by_group", AsyncMock(return_value=fake)):
            resp = await api_invoice_marks(ctx=ctx)
            self.assertEqual(json.loads(resp.body)["groups"][0]["name"], "P1")
        with patch.object(onec, "photo_reports", AsyncMock(return_value={"photo_reports": []})):
            resp = await api_photo_tab(tab="photos", date_from="2026-12-01", date_to="2026-12-15", ctx=ctx)
            self.assertEqual(json.loads(resp.body)["count"], 0)
            # 1C xatosi — 502 va sabab
            with patch.object(onec, "photo_reports", AsyncMock(side_effect=onec.OneCError("yo'q"))):
                resp = await api_photo_tab(tab="photos", date_from="", date_to="", ctx=ctx)
                self.assertEqual(resp.status_code, 502)

    async def test_1c_clients_warehouse_report_finance(self):
        from unittest.mock import AsyncMock, patch
        import json
        from apps.trade import onec
        from apps.trade.report_routes import (api_clients, api_akt_sverka, api_warehouse,
                                              api_client_report, api_finance)

        man = await self.reload_user(self.man_id)
        _session, ctx = await self.session_for(self.tid, man)
        clients = {"data": [{"group_id": 1, "group_name": "G1",
                             "clients": [{"id": 7, "name": "Aziz", "debt": {"UZS": 100, "USD": 0}}]}]}
        with patch.object(onec, "clients_by_group", AsyncMock(return_value=clients)):
            resp = await api_clients(ctx=ctx)
            payload = json.loads(resp.body)
            self.assertEqual(payload["meta"]["clients"], 1)
            self.assertEqual(payload["meta"]["debt_uzs"], 100.0)

        akt = {"data": [{"id_doc": "N1", "date_doc": "10.12", "type_doc": "Sotuv",
                         "debt": 100, "credit": 0, "balance": 100,
                         "detals": [{"osnova": "Non", "qty": "2", "debt": 100, "credit": 0}]}]}
        with patch.object(onec, "akt_sverka", AsyncMock(return_value=akt)) as call:
            resp = await api_akt_sverka(client_id=7, date_from="2026-12-01", date_to="2026-12-15",
                                        branch_id=None, valyuta_id=1, ctx=ctx)
            payload = json.loads(resp.body)
            self.assertEqual(payload["totals"]["balance"], 100.0)
            self.assertEqual(payload["docs"][0]["details"][0]["qty"], 2.0)
            self.assertEqual(call.await_args.args[1], 7)

        wh = {"data": [{"group_id": 1, "group_name": "G", "products": [
            {"id": 1, "name": "Cola", "qty": 5, "price": 100}]}]}
        with patch.object(onec, "products_by_group", AsyncMock(return_value=wh)):
            resp = await api_warehouse(ctx=ctx)
            self.assertEqual(json.loads(resp.body)["meta"]["products"], 1)

        rep = {"OKB": 1, "AKB": 2, "result": 1, "qty_order": 1, "agents": []}
        with patch.object(onec, "report_by_client", AsyncMock(return_value=rep)):
            resp = await api_client_report(date_from="2026-12-01", date_to="2026-12-15",
                                           branch_id=None, ctx=ctx)
            payload = json.loads(resp.body)
            self.assertEqual(payload["akb"], 2.0)
            self.assertEqual(payload["orders"], 1)

        orders = {"data": [{"id_doc": 1, "summa": 50, "qty": 2, "client_name": "Aziz"}]}
        with patch.object(onec, "orders", AsyncMock(return_value=orders)):
            resp = await api_finance(date_from="2026-12-01", date_to="2026-12-15", ctx=ctx)
            payload = json.loads(resp.body)
            self.assertEqual(payload["meta"]["amount"], 50.0)
            self.assertEqual(payload["rows"][0]["client"], "Aziz")
            with patch.object(onec, "clients_by_group", AsyncMock(side_effect=onec.OneCError("yo'q"))):
                resp = await api_clients(ctx=ctx)
                self.assertEqual(resp.status_code, 502)

    async def test_dashboard_and_activation_endpoints(self):
        from unittest.mock import AsyncMock, patch
        import json
        from apps.trade import onec
        from apps.trade.report_routes import api_dashboard_1c, api_activation, api_activate_device

        class Body:
            def __init__(self, b):
                self._b = b
            async def json(self):
                return self._b

        man = await self.reload_user(self.man_id)
        _session, ctx = await self.session_for(self.tid, man)
        sales = {"total_summa": 100, "sales": [], "agents": []}
        rep = {"OKB": 1, "AKB": 2, "agents": []}
        with patch.object(onec, "sales_summary", AsyncMock(return_value=sales)), \
                patch.object(onec, "report_by_client", AsyncMock(return_value=rep)):
            resp = await api_dashboard_1c(date_from="2026-12-01", date_to="2026-12-15", ctx=ctx)
            payload = json.loads(resp.body)
            self.assertEqual(payload["sales"]["total_sum"], 100.0)
            self.assertEqual(payload["report"]["akb"], 2.0)

        act = {"data": [{"id": "r1", "branch_name": "F", "user_name": "Ali", "DeviceID": "D1",
                          "registered": False, "system": "Android"}]}
        with patch.object(onec, "activation_requests", AsyncMock(return_value=act)):
            resp = await api_activation(ctx=ctx)
            payload = json.loads(resp.body)
            self.assertEqual(payload["meta"]["pending"], 1)
        with patch.object(onec, "activate_device", AsyncMock(return_value={"ok": True})) as call:
            resp = await api_activate_device(Body({"id": "r1"}), ctx=ctx)
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(call.await_args.args[1], "r1")
            # agent tasdiqlay olmaydi
            agent = await self.reload_user(self.agent_id)
            _s2, actx = await self.session_for(self.tid, agent)
            from fastapi import HTTPException
            with self.assertRaises(HTTPException) as cm:
                await api_activate_device(Body({"id": "r1"}), ctx=actx)
            self.assertEqual(cm.exception.status_code, 403)

    async def test_receive_updates_and_clears_writeoff(self):
        from apps.trade import marking

        sklad = await self.reload_user(self.sklad_id)
        session, _ctx = await self.session_for(self.tid, sklad)
        res = await marking.receive(session, codes=["NEW-1", "NEW-2", "CODE-WO", "NEW-1"], user=sklad,
                                    product_id=self.p1, gtin="0478", warehouse_id=self.wh_id)
        self.assertEqual((res["created"], res["updated"], res["duplicates"]), (2, 1, 1))
        rows = {m.code: m for m in (await session.execute(
            select(marking.MarkingCode).where(marking.MarkingCode.code.in_(["NEW-1", "CODE-WO"])))).scalars()}
        self.assertEqual(rows["NEW-1"].status.value, "IN_STOCK")
        self.assertEqual(rows["NEW-1"].product_id, self.p1)
        self.assertIsNone(rows["CODE-WO"].written_off_at)
        self.assertIsNone(rows["CODE-WO"].write_off_reason)

        with self.assertRaises(ValueError):
            await marking.receive(session, codes=["X"], user=sklad, product_id=999999)
        with self.assertRaises(ValueError):
            await marking.receive(session, codes=[], user=sklad)

    async def test_write_off_only_in_stock_and_restore(self):
        from apps.trade import marking

        sklad = await self.reload_user(self.sklad_id)
        session, _ctx = await self.session_for(self.tid, sklad)
        res = await marking.write_off(session, user=sklad, reason="DAMAGED", note="singan",
                                      codes=["CODE-IN-1", "CODE-SOLD", "CODE-IN-2"])
        self.assertEqual((res["written"], res["skipped"]), (2, 1))
        rows = {m.code: m for m in (await session.execute(
            select(marking.MarkingCode).where(marking.MarkingCode.code.in_(
                ["CODE-IN-1", "CODE-IN-2", "CODE-SOLD"])))).scalars()}
        self.assertEqual(rows["CODE-IN-1"].status.value, "WRITTEN_OFF")
        self.assertEqual(rows["CODE-IN-1"].written_off_by, self.sklad_id)
        self.assertEqual(rows["CODE-IN-1"].write_off_reason, "DAMAGED")
        self.assertEqual(rows["CODE-IN-1"].write_off_note, "singan")
        self.assertIsNotNone(rows["CODE-IN-1"].written_off_at)
        self.assertEqual(rows["CODE-SOLD"].status.value, "SOLD")

        # noto'g'ri sabab
        with self.assertRaises(ValueError):
            await marking.write_off(session, user=sklad, reason="NOPE", codes=["CODE-IN-1"])

        restored = await marking.restore(session, user=sklad, codes=["CODE-IN-1", "CODE-SOLD"])
        self.assertEqual((restored["restored"], restored["skipped"]), (1, 1))
        m = (await session.execute(select(marking.MarkingCode).where(
            marking.MarkingCode.code == "CODE-IN-1"))).scalar_one()
        self.assertEqual(m.status.value, "IN_STOCK")
        self.assertIsNone(m.written_off_at)
        self.assertIsNone(m.write_off_reason)

    async def test_preview_and_history(self):
        from apps.trade import marking

        sklad = await self.reload_user(self.sklad_id)
        session, ctx = await self.session_for(self.tid, sklad)
        prev = await marking.preview(session, ["CODE-IN-1", "UNKNOWN", "CODE-SOLD"])
        self.assertEqual(prev["ready"], 1)
        self.assertEqual(prev["unknown"], ["UNKNOWN"])
        self.assertEqual(prev["rows"][2]["status_label"], "Sotilgan")

        await marking.write_off(session, user=sklad, reason="EXPIRED", codes=["CODE-IN-2"])
        hist = await marking.list_codes(session, status="WRITTEN_OFF")
        codes = {r["code"]: r for r in hist["rows"]}
        self.assertIn("CODE-IN-2", codes)
        self.assertEqual(codes["CODE-IN-2"]["write_off_reason_label"], "Muddati o‘tgan")
        self.assertEqual(codes["CODE-IN-2"]["write_off_author"], "Sardor")
        self.assertEqual(hist["kpis"]["written_today"], 1)
        # sabab filtri
        hist = await marking.list_codes(session, status="WRITTEN_OFF", reason="EXPIRED")
        self.assertEqual([r["code"] for r in hist["rows"]], ["CODE-IN-2"])
        hist = await marking.list_codes(session, status="WRITTEN_OFF", reason="LOST")
        self.assertEqual([r["code"] for r in hist["rows"]], ["CODE-WO"])

        from apps.trade.marking_routes import marking_output_page
        page = await marking_output_page(req("/trade/marking-output"), q="", page=1, reason="",
                                         period="30d", ctx=ctx, session=session)
        html = page.body.decode()
        self.assertIn("Markirovka chiqim", html)
        self.assertIn("CODE-WO", html)

    async def test_only_warehouse_roles_can_write(self):
        from fastapi import HTTPException
        from apps.trade.marking_routes import api_marking_write_off

        agent = await self.reload_user(self.agent_id)
        session, ctx = await self.session_for(self.tid, agent)
        with self.assertRaises(HTTPException) as cm:
            await api_marking_write_off(JsonRequest({"codes": ["CODE-IN-1"], "reason": "DAMAGED"}),
                                        ctx=ctx, session=session)
        self.assertEqual(cm.exception.status_code, 403)

    # ------------------------------------------------------------ foto hisobotlar
    async def _orders(self):
        from apps.customer.control_models import CustomerAccount, CustomerOrder
        from apps.telegram_courier.control_models import DeliveryPhoto
        now = datetime.now()
        async with self.tenancy.control_session() as cs:
            acc = CustomerAccount(phone="998900000001", name="Aziz Mijoz")
            cs.add(acc)
            await cs.flush()
            done = CustomerOrder(account_id=acc.id, tenant_id=self.tid, status="DELIVERED",
                                 branch_id=self.branch_id, total_amount=Decimal("50000"),
                                 address="Chilonzor 1", courier_user_id=self.agent_id,
                                 courier_name="Ali", delivered_at=now - timedelta(hours=2),
                                 photo_report="DONE", photo_count=1)
            pending = CustomerOrder(account_id=acc.id, tenant_id=self.tid, status="DELIVERED",
                                    branch_id=self.branch_id, total_amount=Decimal("60000"),
                                    address="Chilonzor 2", courier_user_id=self.agent_id,
                                    courier_name="Ali", delivered_at=now - timedelta(hours=3),
                                    photo_report="PENDING", photo_count=0)
            cs.add_all([done, pending])
            await cs.flush()
            photo = DeliveryPhoto(tenant_id=self.tid, order_id=done.id, branch_id=self.branch_id,
                                  courier_user_id=self.agent_id, courier_name="Ali",
                                  tg_file_id="f1", tg_unique_id="u1", stored=True, caption="Yetkazildi")
            cs.add(photo)
            await cs.flush()
            photo_id = photo.id
            await cs.commit()
        from apps.product import images
        from apps.telegram_courier import photos
        store = images.MemoryImageStore()
        images.use_store(store)
        self.addCleanup(images.use_store, None)
        large, thumb, w, h = photos._process(jpeg())
        store.put(photos.object_key(self.tid, done.id, photo_id, "large"), large, "image/webp")
        store.put(photos.object_key(self.tid, done.id, photo_id, "thumb"), thumb, "image/webp")
        return done.id, pending.id, photo_id

    async def test_photo_reports_list_and_photo_bytes(self):
        from apps.trade import photo_reports
        from apps.trade.photo_routes import photo_reports_page, api_photo_reports, photo_report_photo

        done_id, pending_id, photo_id = await self._orders()
        man = await self.reload_user(self.man_id)
        session, ctx = await self.session_for(self.tid, man)
        control = await self.control()
        data = await photo_reports.list_page(control, session, man, self.tid, period="7d")
        self.assertEqual(data["kpis"]["delivered"], 2)
        self.assertEqual(data["kpis"]["with_report"], 1)
        self.assertEqual(data["kpis"]["pending"], 1)
        self.assertEqual(data["counts"]["NONE"], 0)
        self.assertEqual(data["kpis"]["coverage"], 50)
        row = [r for r in data["rows"] if r["id"] == done_id][0]
        self.assertEqual(row["photos"][0]["thumb_url"], f"/trade/photo-reports/photo/{photo_id}?size=thumb")

        page = await photo_reports_page(req("/trade/photo-reports"), period="7d", date_from="", date_to="",
                                        status="", courier="", q="", page=1, ctx=ctx, session=session,
                                        control=control)
        html = page.body.decode()
        self.assertIn("Foto hisobotlar", html)
        self.assertIn("Aziz Mijoz", html)

        resp = await photo_report_photo(photo_id, size="large", ctx=ctx, control=control)
        self.assertEqual(resp.media_type, "image/webp")
        self.assertTrue(resp.body[:4] == b"RIFF")

        # begona kompaniya rasmi — 404
        from fastapi import HTTPException
        async with self.tenancy.control_session() as cs:
            from apps.telegram_courier.control_models import DeliveryPhoto
            other = DeliveryPhoto(tenant_id=self.other, order_id=1, tg_file_id="x", tg_unique_id="x")
            cs.add(other)
            await cs.commit()
            other_id = other.id
        with self.assertRaises(HTTPException) as cm:
            await photo_report_photo(other_id, size="large", ctx=ctx, control=control)
        self.assertEqual(cm.exception.status_code, 404)

    async def test_photo_filter_by_status(self):
        from apps.trade import photo_reports

        await self._orders()
        man = await self.reload_user(self.man_id)
        session, _ctx = await self.session_for(self.tid, man)
        control = await self.control()
        data = await photo_reports.list_page(control, session, man, self.tid, status="PENDING")
        self.assertEqual(len(data["rows"]), 1)
        self.assertEqual(data["rows"][0]["status"], "PENDING")
        data = await photo_reports.list_page(control, session, man, self.tid, status="DONE")
        self.assertEqual(len(data["rows"]), 1)
        data = await photo_reports.list_page(control, session, man, self.tid, q="Chilonzor 2")
        self.assertEqual(len(data["rows"]), 1)
