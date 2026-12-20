"""Nasiya savdo moduli testlari — hisob, tariflar, shartnoma, to'lov, 1C va API.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_nasiya -v
"""
import os
import unittest
import uuid
from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


class NasiyaUnitTests(unittest.TestCase):
    def test_business_type_nasiyasavda(self):
        from apps.company.business import (
            BUSINESS_TYPES,
            NASIYASAVDA,
            RETAIL,
            business_context,
            normalize,
        )

        self.assertEqual(NASIYASAVDA, "NASIYASAVDA")
        self.assertEqual(BUSINESS_TYPES[NASIYASAVDA], "Nasiya savdo")
        self.assertEqual(normalize("nasiyasaVDA"), NASIYASAVDA)
        self.assertEqual(normalize(" NASIYASAVDA "), NASIYASAVDA)
        biz = business_context(SimpleNamespace(business_type=NASIYASAVDA))
        retail = business_context(SimpleNamespace(business_type=RETAIL))
        self.assertTrue(biz["is_nasiya"])
        self.assertFalse(biz["is_distribution"])
        self.assertEqual(biz["label"], "Nasiya savdo")
        self.assertEqual(biz["brand"], "Nasiya savdo")
        # Do'kon funksiyalari 100% saqlanadi — atamalar, bo'limlar, yashirilganlar RETAIL bilan bir xil
        self.assertEqual(biz["t"], retail["t"])
        self.assertEqual(biz["sections"], {})
        self.assertEqual(biz["hidden"], frozenset())

    def test_company_menu_and_css_badge(self):
        from pathlib import Path

        from apps.retail_admin.di import TILL_HOME, TILL_SECTIONS
        from apps.retail_admin.routes import COMPANY_KIND_SHORT, _company_kind_label

        self.assertEqual(COMPANY_KIND_SHORT["NASIYASAVDA"], "Nasiya savdo")
        self.assertEqual(_company_kind_label("NASIYASAVDA"), "Nasiya savdo")
        self.assertEqual(TILL_HOME["NASIYASAVDA"], TILL_HOME["RETAIL"])
        self.assertEqual(TILL_SECTIONS["NASIYASAVDA"], TILL_SECTIONS["RETAIL"])
        root = Path(__file__).resolve().parent.parent
        base = (root / "templates/retail_admin/base.html").read_text("utf-8")
        self.assertIn('html[data-biz="nasiyasavda"]{--accent:', base)
        self.assertIn('html[data-biz="nasiyasavda"][data-theme="dark"]', base)
        self.assertIn("biz.is_nasiya", base)
        self.assertIn('data-kind="NASIYASAVDA"', base)
        companies = (root / "templates/retail_admin/companies.html").read_text("utf-8")
        self.assertIn("Nasiya savdo</span>", companies)

    def test_calc_markup_and_percent_rule(self):
        from apps.nasiya import calc

        self.assertEqual(calc.effective_percent(None, 12), Decimal("12"))
        self.assertEqual(calc.effective_percent(0, 15), Decimal("15"))
        self.assertEqual(calc.effective_percent(20, 15), Decimal("20"))
        self.assertEqual(calc.price_with_percent(100000, 12), Decimal("112000.00"))
        # 1C: Цена = ЦенаСтандарт * (1 + Процент/100); Сумма = Цена * Колво
        data = calc.recalc_items([
            {"product_id": 1, "quantity": Decimal("2"), "base_price": Decimal("100000")},
            {"product_id": 2, "quantity": Decimal("1.5"), "base_price": Decimal("33333.33")},
        ], 12)
        self.assertEqual(data["lines"][0]["price"], Decimal("112000.00"))
        self.assertEqual(data["lines"][0]["amount"], Decimal("224000.00"))
        self.assertEqual(data["total"], Decimal("224000.00") + data["lines"][1]["amount"])

    def test_calc_schedule_exact_and_dates(self):
        from apps.nasiya import calc

        self.assertEqual(calc.add_months(date(2026, 1, 31), 1), date(2026, 2, 28))
        self.assertEqual(calc.add_months(date(2028, 1, 31), 1), date(2028, 2, 29))
        self.assertEqual(calc.add_months(date(2026, 12, 15), 2), date(2027, 2, 15))
        # 100 000 / 3 — teng bo'linmaydi; grafik yig'indisi AYNAN 100 000 bo'lishi shart
        sched = calc.build_schedule(Decimal("100000"), 3, date(2026, 1, 31))
        self.assertEqual([r["due_date"] for r in sched["rows"]],
                         [date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31)])
        self.assertEqual([r["amount"] for r in sched["rows"]],
                         [Decimal("33333.33"), Decimal("33333.33"), Decimal("33333.34")])
        self.assertEqual(sum(r["amount"] for r in sched["rows"]), Decimal("100000.00"))
        self.assertEqual(sched["end_date"], date(2026, 3, 31))
        one = calc.build_schedule(Decimal("50000"), 1, date(2026, 5, 10))
        self.assertEqual(one["rows"][0]["amount"], Decimal("50000.00"))
        self.assertEqual(one["end_date"], date(2026, 5, 10))
        with self.assertRaises(ValueError):
            calc.build_schedule(Decimal("0"), 3, date(2026, 1, 1))
        with self.assertRaises(ValueError):
            calc.normalize_months(0)


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class NasiyaDbTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {
            "CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
            "PYTHON_DOTENV_DISABLED": "1",
        })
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
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant(
            "Nasiya Demo", db_url=await self.new_db("nasiya"), business_type="NASIYASAVDA")).id
        self.retail = (await tenancy.create_tenant(
            "Retail Demo", db_url=await self.new_db("retail"), business_type="RETAIL")).id

        from apps.company.models import Company
        from apps.user.models import User, UserType
        from apps.branch.models import Branch
        from apps.warehouse.models import Warehouse, Stock
        from apps.customer.models import Customer
        from apps.product.models import Product, Price
        from apps.sale.models import Cashbox

        async with tenancy.tenant_session(self.tid) as s:
            company = await s.get(Company, self.tid)
            if company is None:
                company = Company(id=self.tid, name="Nasiya Demo")
                s.add(company)
            company.business_type = "NASIYASAVDA"
            company.base_url = "https://1c.test"
            company.onec_login = "nas"
            company.onec_password = "secret"
            self.manager = User(username="nman", email="nm@c.uz", password="x",
                                user_type=UserType.MANAGER, first_name="Nodir", company_id=self.tid)
            self.admin_user = User(username="nadmin", email="na@c.uz", password="x",
                                   user_type=UserType.ADMIN, first_name="Admin", company_id=self.tid)
            self.agent = User(username="nagent", email="nag@c.uz", password="x",
                              user_type=UserType.AGENT, first_name="Agent", company_id=self.tid)
            s.add_all([self.manager, self.admin_user, self.agent])
            await s.flush()
            branch = Branch(name="Markaziy", company_id=self.tid, external_id="BR-1")
            s.add(branch)
            await s.flush()
            warehouse = Warehouse(name="Asosiy ombor", branch_id=branch.id,
                                  company_id=self.tid, is_main=True)
            cashbox = Cashbox(name="Naqd kassa", type="CASH", branch_id=branch.id)
            customer = Customer(name="Ali Valiyev", phone_number="998901112233",
                                company_id=self.tid, external_id="C-001")
            product = Product(name="Telefon", company_id=self.tid,
                              external_id="P-001", unit="dona")
            s.add_all([warehouse, cashbox, customer, product])
            await s.flush()
            s.add(Price(product_id=product.id, price=Decimal("100000"),
                        branch_id=branch.id, company_id=self.tid))
            s.add(Stock(product_id=product.id, warehouse_id=warehouse.id, quantity=Decimal("50")))
            await s.commit()
            self.manager_id, self.admin_id, self.agent_id = self.manager.id, self.admin_user.id, self.agent.id
            self.branch_id, self.wh_id, self.cashbox_id = branch.id, warehouse.id, cashbox.id
            self.customer_id, self.product_id = customer.id, product.id

        async with tenancy.tenant_session(self.retail) as s:
            company = await s.get(Company, self.retail)
            if company is None:
                company = Company(id=self.retail, name="Retail Demo")
                s.add(company)
            ru = User(username="rman", email="rm@c.uz", password="x",
                      user_type=UserType.MANAGER, first_name="Ret", company_id=self.retail)
            s.add(ru)
            await s.commit()
            self.retail_user_id = ru.id
        tenancy.set_current_tenant(self.tid)
        self.manager_token = self._token(self.tid, self.manager_id, "nman", "MANAGER")
        self.agent_token = self._token(self.tid, self.agent_id, "nagent", "AGENT")
        self.retail_token = self._token(self.retail, self.retail_user_id, "rman", "MANAGER")

    def _token(self, tid, uid, username, role):
        from apps.user.jwt_handler import create_access_token
        return create_access_token({"sub": str(uid), "username": username, "user_type": role, "tid": tid})

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_nasiya_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    def client(self, *, token: str | None = None, cookie: str | None = None, tid: int | None = None):
        headers = {}
        cookies = {}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if tid is not None:
            headers["X-Tenant-Id"] = str(tid)
        if cookie:
            cookies["retail_admin_token"] = cookie
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),
                                 base_url="http://market.test", headers=headers, cookies=cookies)

    async def _create_tariff(self, **overrides):
        body = {"name": "12 oy", "percent": 12, "months": 3, "external_id": "T-12"}
        body.update(overrides)
        async with self.client(cookie=self.manager_token) as c:
            r = await c.post("/trade/api/nasiya/tariffs", json=body)
            self.assertEqual(r.status_code, 200, r.text)
            return r.json()["tariff"]

    async def test_panel_page_and_trade_gate(self):
        # Panel faqat NASIYASAVDA da ochiladi; boshqa turda 404
        async with self.client(cookie=self.manager_token) as c:
            r = await c.get("/trade/nasiya")
            self.assertEqual(r.status_code, 200, r.text[:300])
            html = r.text
            self.assertIn("Nasiya savdo", html)
            self.assertIn("Kredit tariflari", html)
            self.assertIn("/static/trade/nasiya.js", html)
            opts = await c.get("/trade/api/nasiya/options")
            self.assertEqual(opts.status_code, 200)
            data = opts.json()
            self.assertTrue(any(p["id"] == self.product_id and p["price"] == 100000.0
                                for p in data["products"]))
            self.assertTrue(any(x["id"] == self.customer_id for x in data["customers"]))
        async with self.client(cookie=self.retail_token) as c:
            r = await c.get("/trade/nasiya")
            self.assertEqual(r.status_code, 404)
            r = await c.get("/trade/api/nasiya/tariffs")
            self.assertEqual(r.status_code, 404)
        # Login'dan keyingi yo'nalish: nasiyada menejer /trade ga, kassir kassaga
        from apps.retail_admin.di import till_home_for
        from apps.retail_admin.routes import landing_for
        from apps.user.models import User, UserType
        async with self.tenancy.tenant_session(self.tid) as s:
            man = await s.get(User, self.manager_id)
            adm = await s.get(User, self.admin_id)
            cashier = User(username="ncash", email="nc@c.uz", password="x",
                           user_type=UserType.CASHIER, company_id=self.tid)
            s.add(cashier)
            await s.commit()
            cashier_id = cashier.id
        self.assertEqual(landing_for(man, self.tid), "/trade")
        self.assertIsNone(landing_for(adm, self.tid))
        async with self.tenancy.tenant_session(self.tid) as s:
            cashier = await s.get(User, cashier_id)
            self.assertEqual(landing_for(cashier, self.tid), "/retail-admin/kassa")
            self.assertEqual(till_home_for(cashier, self.tid), "/retail-admin/kassa")

    async def test_tariff_crud(self):
        t = await self._create_tariff()
        self.assertEqual(t["name"], "12 oy")
        self.assertEqual(t["percent"], 12.0)
        self.assertEqual(t["months"], 3)
        async with self.client(cookie=self.manager_token) as c:
            data = (await c.get("/trade/api/nasiya/tariffs")).json()
            self.assertEqual(len(data["tariffs"]), 1)
            r = await c.put(f"/trade/api/nasiya/tariffs/{t['id']}",
                            json={"name": "15 oy", "percent": 15, "months": 15, "external_id": "T-12"})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["tariff"]["percent"], 15.0)
            self.assertEqual(r.json()["tariff"]["months"], 15)
            # Agent yoza olmaydi
        async with self.client(cookie=self.agent_token) as c:
            r = await c.post("/trade/api/nasiya/tariffs",
                             json={"name": "X", "percent": 1, "months": 1})
            self.assertEqual(r.status_code, 403)
        async with self.client(cookie=self.manager_token) as c:
            r = await c.delete(f"/trade/api/nasiya/tariffs/{t['id']}")
            self.assertEqual(r.status_code, 200)
            data = (await c.get("/trade/api/nasiya/tariffs")).json()
            self.assertEqual(data["tariffs"], [])

    async def test_contract_payment_flow_and_1c_queue(self):
        tariff = await self._create_tariff()
        payload = {
            "external_id": "NS-1",
            "customer_id": self.customer_id,
            "tariff_id": tariff["id"],
            "first_payment_date": "2026-02-01",
            "branch_id": self.branch_id,
            "warehouse_id": self.wh_id,
            "cashbox_id": self.cashbox_id,
            "items": [{"product_id": self.product_id, "quantity": 2}],
            "payments": [{"payment_type": "CASH", "amount": 24000}],
            "comment": "Test nasiya",
        }
        async with self.client(cookie=self.manager_token) as c:
            # Preview — saqlamaydi, hisobni ko'rsatadi
            prev = await c.post("/trade/api/nasiya/preview", json={
                "tariff_id": tariff["id"], "first_payment_date": "2026-02-01",
                "items": [{"product_id": self.product_id, "quantity": 2}],
                "payments": [{"payment_type": "CASH", "amount": 24000}],
            })
            self.assertEqual(prev.status_code, 200, prev.text)
            pj = prev.json()
            self.assertEqual(pj["total_amount"], 224000.0)   # 2 × 100 000 × 1.12
            self.assertEqual(pj["paid_amount"], 24000.0)
            self.assertEqual(pj["financed_amount"], 200000.0)
            self.assertEqual(len(pj["schedule"]), 3)
            self.assertEqual(round(sum(x["amount"] for x in pj["schedule"]), 2), 200000.0)
            self.assertEqual(pj["end_date"], "2026-04-01")
            # Agent yozolmaydi
        async with self.client(cookie=self.agent_token) as c:
            r = await c.post("/trade/api/nasiya/contracts", json=payload)
            self.assertEqual(r.status_code, 403)
        async with self.client(cookie=self.manager_token) as c:
            r = await c.post("/trade/api/nasiya/contracts", json=payload)
            self.assertEqual(r.status_code, 200, r.text)
            data = r.json()
            self.assertTrue(data["created"])
            contract = data["contract"]
            cid = contract["id"]
            self.assertEqual(contract["external_id"], "NS-1")
            self.assertEqual(contract["total_amount"], 224000.0)
            self.assertEqual(contract["paid_amount"], 24000.0)
            self.assertEqual(contract["financed_amount"], 200000.0)
            self.assertEqual(contract["monthly_amount"], 66666.66)
            self.assertEqual([x["amount"] for x in data["schedule"]],
                             [66666.66, 66666.66, 66666.68])
            # Takroriy yuborish — idempotent, ikkinchi sotuv yo'q
            r2 = await c.post("/trade/api/nasiya/contracts", json=payload)
            self.assertEqual(r2.status_code, 200, r2.text)
            self.assertFalse(r2.json()["created"])
            self.assertEqual(r2.json()["contract"]["id"], cid)
            detail = (await c.get(f"/trade/api/nasiya/contracts/{cid}")).json()
            self.assertEqual(len(detail["schedule"]), 3)
            self.assertEqual(detail["sale"]["total_amount"], 224000.0)
            # 100 000 to'lov — FIFO: 1-qator to'liq, 2-qator qismiy
            pay = await c.post(f"/trade/api/nasiya/contracts/{cid}/pay",
                               json={"amount": 100000, "payment_type": "CASH",
                                     "cashbox_id": self.cashbox_id})
            self.assertEqual(pay.status_code, 200, pay.text)
            pd = pay.json()
            self.assertEqual(pd["contract"]["remaining_amount"], 100000.0)
            self.assertEqual(pd["contract"]["status"], "ACTIVE")
            self.assertEqual([x["status"] for x in pd["schedule"]], ["PAID", "PARTIAL", "PENDING"])
            self.assertAlmostEqual(pd["schedule"][0]["paid_amount"], 66666.66, places=2)
            self.assertAlmostEqual(pd["schedule"][1]["paid_amount"], 33333.34, places=2)
            # Qolganini to'lash — shartnoma yopiladi
            pay2 = await c.post(f"/trade/api/nasiya/contracts/{cid}/pay",
                                json={"amount": 100000, "payment_type": "CASH",
                                      "cashbox_id": self.cashbox_id})
            self.assertEqual(pay2.status_code, 200, pay2.text)
            p2 = pay2.json()
            self.assertEqual(p2["contract"]["status"], "CLOSED")
            self.assertEqual(p2["contract"]["remaining_amount"], 0.0)
            self.assertEqual([x["status"] for x in p2["schedule"]], ["PAID", "PAID", "PAID"])
            # Yopilgan shartnomaga to'lov — rad
            pay3 = await c.post(f"/trade/api/nasiya/contracts/{cid}/pay",
                                json={"amount": 1, "payment_type": "CASH",
                                      "cashbox_id": self.cashbox_id})
            self.assertEqual(pay3.status_code, 400)
            # Haddan oshiq to'lov — yangi shartnomada rad
            r3 = await c.post("/trade/api/nasiya/contracts", json={
                **payload, "external_id": "NS-2", "sale_external_id": "N-SALE-2",
                "payments": [], "first_payment_date": "2026-03-01",
            })
            self.assertEqual(r3.status_code, 200, r3.text)
            cid2 = r3.json()["contract"]["id"]
            over = await c.post(f"/trade/api/nasiya/contracts/{cid2}/pay",
                                json={"amount": 300000, "payment_type": "CASH",
                                      "cashbox_id": self.cashbox_id})
            self.assertEqual(over.status_code, 400)
            stats = (await c.get("/trade/api/nasiya/summary")).json()
            self.assertEqual(stats["active_count"], 1)
            self.assertAlmostEqual(stats["outstanding"], 224000.0, places=2)

        # DB tekshiruvlari: sotuv, qarz, qoldiq, 1C navbat
        from apps.customer.models import Customer
        from apps.nasiya.models import InstallmentContract, InstallmentPayment
        from apps.sale.models import Payment, PaymentType, Sale, SaleStatus
        from apps.sync.models import SyncEntityType, SyncQueue
        from apps.warehouse.models import Stock
        async with self.tenancy.tenant_session(self.tid) as s:
            contract = await s.get(InstallmentContract, cid)
            sale = await s.get(Sale, contract.sale_id)
            self.assertEqual(sale.total_amount, Decimal("224000.00"))
            self.assertEqual(sale.status, SaleStatus.COMPLETED)
            self.assertEqual(sale.origin, "NASIYA")
            payments = list((await s.execute(select(Payment).where(Payment.sale_id == sale.id))).scalars().all())
            by_type = {p.payment_type: Decimal(p.amount) for p in payments}
            self.assertEqual(by_type[PaymentType.CASH], Decimal("24000.00"))
            self.assertEqual(by_type[PaymentType.DEBT], Decimal("200000.00"))
            stock = (await s.execute(select(Stock).where(Stock.product_id == self.product_id))).scalar_one()
            # NS-1 (2 dona) + NS-2 (2 dona) = 50 − 4 = 46
            self.assertEqual(stock.quantity, Decimal("46.000"))
            customer = await s.get(Customer, self.customer_id)
            # NS-1 to'liq to'landi (0), NS-2 esa to'lovsiz — 224 000 qarz
            self.assertEqual(Decimal(customer.balance), Decimal("-224000.00"))
            q = list((await s.execute(select(SyncQueue).where(
                SyncQueue.entity_type == SyncEntityType.INSTALLMENT))).scalars().all())
            self.assertEqual(len(q), 2)
            import json
            p1 = json.loads(q[0].payload)
            self.assertEqual(p1["financed_amount"], "200000.00")
            self.assertEqual(p1["paid_amount"], "24000.00")
            self.assertEqual(len(p1["schedule"]), 3)
            self.assertEqual(p1["percent"], "12.00")
            pay_q = list((await s.execute(select(SyncQueue).where(
                SyncQueue.entity_type == SyncEntityType.INSTALLMENT_PAYMENT))).scalars().all())
            self.assertEqual(len(pay_q), 2)
            ip = list((await s.execute(select(InstallmentPayment).where(
                InstallmentPayment.contract_id == cid))).scalars().all())
            self.assertEqual(len(ip), 2)
            self.assertEqual(sum(Decimal(x.amount) for x in ip), Decimal("200000.00"))

    async def test_sync_from_1c_tariff_and_installment(self):
        from apps.nasiya.models import InstallmentContract, InstallmentSchedule
        from apps.sync.services import apply_from_1c
        async with self.tenancy.tenant_session(self.tid) as s:
            res = await apply_from_1c(s, "CREDIT_TARIFF", [{
                "external_id": "1C-T1", "name": "1C 12 oy", "percent": 12, "months": 12,
            }], default_company_id=self.tid)
            self.assertEqual((res.created, res.updated, res.errors), (1, 0, []))
            res = await apply_from_1c(s, "CREDIT_TARIFF", [{
                "external_id": "1C-T1", "name": "1C 12 oy (yangi)", "percent": 14, "months": 12,
            }], default_company_id=self.tid)
            self.assertEqual((res.created, res.updated, res.errors), (0, 1, []))
            res = await apply_from_1c(s, "INSTALLMENT", [{
                "external_id": "1C-NS-1", "customer_external_id": "C-001",
                "tariff_external_id": "1C-T1", "total_amount": 120000, "paid_amount": 20000,
                "financed_amount": 100000, "months": 4, "first_payment_date": "2026-03-15",
                "percent": 12, "comment": "1C dan",
            }], default_company_id=self.tid)
            self.assertEqual((res.created, res.updated, res.errors), (1, 0, []))
            await s.commit()
        async with self.tenancy.tenant_session(self.tid) as s:
            contract = (await s.execute(select(InstallmentContract).where(
                InstallmentContract.external_id == "1C-NS-1"))).scalar_one()
            self.assertEqual(contract.source, "1C")
            self.assertTrue(contract.synced_to_1c)
            self.assertEqual(contract.customer_id, self.customer_id)
            self.assertEqual(contract.percent, Decimal("12.0000"))
            self.assertEqual(contract.financed_amount, Decimal("100000.00"))
            rows = list((await s.execute(select(InstallmentSchedule).where(
                InstallmentSchedule.contract_id == contract.id).order_by(InstallmentSchedule.seq))).scalars().all())
            self.assertEqual(len(rows), 4)
            self.assertEqual(sum(r.amount for r in rows), Decimal("100000.00"))
            self.assertEqual(rows[0].due_date, date(2026, 3, 15))
            self.assertEqual(contract.end_date, date(2026, 6, 15))
            # Qayta yuborish — yangilanadi, dublikat yo'q
            res = await apply_from_1c(s, "INSTALLMENT", [{
                "external_id": "1C-NS-1", "customer_external_id": "C-001",
                "tariff_external_id": "1C-T1", "total_amount": 130000, "paid_amount": 30000,
                "financed_amount": 100000, "months": 4, "first_payment_date": "2026-03-15",
                "status": "ACTIVE",
            }], default_company_id=self.tid)
            self.assertEqual((res.created, res.updated, res.errors), (0, 1, []))
            bad = await apply_from_1c(s, "INSTALLMENT", [{
                "external_id": "1C-NS-2", "customer_external_id": "YO-Q",
                "total_amount": 1000, "financed_amount": 1000, "months": 1,
            }], default_company_id=self.tid)
            self.assertTrue(bad.errors)
            await s.commit()
            n = (await s.execute(select(InstallmentContract).where(
                InstallmentContract.external_id == "1C-NS-1"))).scalars().all()
            self.assertEqual(len(n), 1)

    async def test_mobile_api(self):
        async with self.client(token=self.manager_token) as c:
            boot = await c.get("/api/v1/trade/bootstrap")
            self.assertEqual(boot.status_code, 200, boot.text[:200])
            self.assertIn("nasiya", boot.json()["features"])
            self.assertEqual((await c.get("/api/v1/trade/nasiya/summary")).status_code, 200)
            tariffs = await c.get("/api/v1/trade/nasiya/tariffs")
            self.assertEqual(tariffs.status_code, 200)
            prev = await c.post("/api/v1/trade/nasiya/preview", json={
                "percent": 12, "months": 3, "first_payment_date": "2026-02-01",
                "items": [{"product_id": self.product_id, "quantity": 1}],
            })
            self.assertEqual(prev.status_code, 200, prev.text)
            self.assertEqual(prev.json()["total_amount"], 112000.0)
            contracts = await c.get("/api/v1/trade/nasiya/contracts")
            self.assertEqual(contracts.status_code, 200)
        async with self.client(token=self.retail_token) as c:
            self.assertEqual((await c.get("/api/v1/trade/nasiya/tariffs")).status_code, 404)
            self.assertEqual((await c.get("/api/v1/trade/bootstrap")).status_code, 404)
        async with self.client() as c:
            self.assertEqual((await c.get("/api/v1/trade/nasiya/tariffs")).status_code, 401)


if __name__ == "__main__":
    unittest.main()
