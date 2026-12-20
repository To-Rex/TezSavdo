"""Qarz muddati va sotuv izohi (`sales.debt_due_date`, `sales.comment`) — real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_debt_due.py' -v

Tekshiriladi: kassa yuborgan muddat va izoh sotuvga yoziladi (muddat faqat qarz qolgan sotuvda, izoh tozalanib,
uzuni qisqartiriladi — sotuv rad etilmaydi), izoh mijoz tarixidagi qarz yozuvida ham; 1C payloadida faqat bor
bo'lsa; ochiq qarzlar chek kesimida (FIFO — to'lov avval eski chekni yopadi), holatlar; admin «Qarz muddatlari»
sahifasi (holat, qidiruv, filial, saralash, Excel, kompaniya doirasi), muddat / izohni o'zgartirish va huquqlar,
«majburiy» sozlamasi va katalog `settings`; sotuv va mijoz sahifasidagi kartalar.
"""
import json
import os
from html import unescape
import unittest
import uuid
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from tests.test_customer_payments_page import req, tbody

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")
D = Decimal


class UnitTests(unittest.TestCase):
    def test_states_and_texts(self):
        from apps.customer import debt_due as dd

        on = date(2026, 11, 15)
        self.assertEqual(dd.state(date(2026, 11, 14), D("1"), on), "OVERDUE")
        self.assertEqual(dd.state(on, D("1"), on), "TODAY")
        self.assertEqual(dd.state(date(2026, 11, 22), D("1"), on), "SOON")
        self.assertEqual(dd.state(date(2026, 11, 23), D("1"), on), "LATER")
        self.assertEqual(dd.state(None, D("1"), on), "NONE")
        self.assertEqual(dd.state(date(2026, 11, 1), D("0"), on), "CLOSED")
        self.assertEqual(dd.days_text(date(2026, 11, 12), D("5"), on), "3 kun o'tdi")
        self.assertEqual(dd.days_text(on, D("5"), on), "bugun")
        self.assertEqual(dd.days_text(date(2026, 11, 17), D("5"), on), "2 kun qoldi")
        self.assertEqual(dd.days_text(None, D("5"), on), "muddatsiz")
        self.assertEqual(dd.clean_comment("  Oyligidan \n  keyin   beradi "), "Oyligidan keyin beradi")
        self.assertIsNone(dd.clean_comment("   "))
        self.assertEqual(len(dd.clean_comment("a" * 900)), 500)

    def test_section_and_roles(self):
        from apps.retail_admin.di import ROLE_ACCESS, SECTIONS, section_of

        self.assertEqual(section_of("/retail-admin/debt-due?state=OVERDUE"), "debt-due")
        self.assertEqual(SECTIONS["debt-due"], "Qarz muddatlari")
        for role in ("SUPERADMIN", "ADMIN", "SALESMAN"):          # mijozlarni boshqaradiganlar — muddatni ham
            self.assertEqual(ROLE_ACCESS[role]["debt-due"], "rw", role)
        for role in ("MANAGER", "CASHIER", "FINANCIST", "SUPERVISOR"):
            self.assertEqual(ROLE_ACCESS[role]["debt-due"], "ro", role)
        for role in ("HR", "WAREHOUSE", "COOK", "WAITER", "INTEGRATOR"):
            self.assertNotIn("debt-due", ROLE_ACCESS[role], role)

    def test_catalog_settings_default(self):
        from apps.sync.schemas import CatalogSettings

        self.assertTrue(CatalogSettings().debt_due_required, "standart — majburiy (egasining qarori)")


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class DebtDueTests(unittest.IsolatedAsyncioTestCase):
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
        self.db = f"test_due_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{self.db}"'))
        db_url = self.url.set(database=self.db).render_as_string(hide_password=False)
        await tenancy.migrate_database(db_url)
        self.eng = create_async_engine(db_url, poolclass=None)
        self.Session = async_sessionmaker(self.eng, expire_on_commit=False)
        self.today = date.today()
        await self.seed()

    async def asyncTearDown(self):
        await self.eng.dispose()
        await self.tenancy.dispose_all()
        async with self.admin.connect() as conn:
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{self.db}" WITH (FORCE)'))
        await self.admin.dispose()

    async def seed(self):
        from apps.branch.models import Branch
        from apps.company.models import Company
        from apps.customer.models import Customer
        from apps.product.models import Product
        from apps.sale.models import Cashbox
        from apps.user.models import User, UserType

        async with self.Session() as s:
            company = Company(name="Muddat Market")
            other = Company(name="Boshqa")
            s.add_all([company, other])
            await s.flush()
            b1 = Branch(name="Markaz", company_id=company.id, external_id="F-01")
            b2 = Branch(name="Chilonzor", company_id=company.id, external_id="F-02")
            s.add_all([b1, b2])
            await s.flush()
            k1 = Cashbox(name="Kassa 1", external_id="K-01", branch_id=b1.id, type="CASH")
            k2 = Cashbox(name="Kassa 2", external_id="K-02", branch_id=b2.id, type="CASH")
            ali = Customer(name="Ali Valiyev", phone_number="+998901112233", external_id="C-1", company_id=company.id)
            vali = Customer(name="Vali Karimov", phone_number="+998935556677", external_id="C-2", company_id=company.id)
            alien = Customer(name="Begona Mijoz", phone_number="+998977777777", company_id=other.id)
            product = Product(name="Non", company_id=company.id, external_id="P-1")
            self.adm = User(username="admin", email="a@c.uz", password="x", user_type=UserType.ADMIN, company_id=company.id)
            self.salesman = User(username="sotuvchi", email="s@c.uz", password="x", user_type=UserType.SALESMAN, company_id=company.id)
            self.manager = User(username="menejer", email="m@c.uz", password="x", user_type=UserType.MANAGER, company_id=company.id)
            s.add_all([k1, k2, ali, vali, alien, product, self.adm, self.salesman, self.manager])
            await s.commit()
            self.company_id, self.other_id = company.id, other.id
            self.b1, self.b2, self.k1, self.k2 = b1.id, b2.id, k1.id, k2.id
            self.ali, self.vali, self.alien, self.product_id = ali.id, vali.id, alien.id, product.id

    def sale_data(self, ext, total, paid, *, customer=None, cashbox=None, branch=None, **extra):
        from apps.sale.schemas import SaleCreate

        payments = []
        if D(paid) > 0:
            payments.append({"payment_type": "CASH", "amount": str(paid), "cashbox_id": cashbox or self.k1})
        if D(total) - D(paid) > 0:
            payments.append({"payment_type": "DEBT", "amount": str(D(total) - D(paid)), "cashbox_id": cashbox or self.k1})
        return SaleCreate(**{
            "external_id": ext, "branch_id": branch or self.b1, "cashbox_id": cashbox or self.k1,
            "customer_id": customer if customer is not None else self.ali,
            "items": [{"product_id": self.product_id, "quantity": "1", "price": str(total), "amount": str(total)}],
            "payments": payments, "total_amount": str(total), "discount_amount": "0", **extra})

    async def create(self, data, company_id=None):
        from apps.sale.services import create_sale_idempotent

        async with self.Session() as s:
            sale, _ = await create_sale_idempotent(s, data, cashier_id=None, company_id=company_id or self.company_id)
            await s.commit()
            return sale

    async def pay(self, customer_id, amount, company_id=None):
        from apps.customer.models import Customer, CustomerTransactionType
        from apps.customer.services import record_customer_transaction

        async with self.Session() as s:
            customer = (await s.execute(select(Customer).where(Customer.id == customer_id).with_for_update())).scalar_one()
            await record_customer_transaction(s, customer, transaction_type=CustomerTransactionType.PAYMENT, amount=D(amount),
                                              company_id=company_id or self.company_id, cashbox_id=self.k1, payment_type="CASH")
            await s.commit()

    async def rows(self, sql, **params):
        async with self.eng.connect() as conn:
            return (await conn.execute(text(sql), params)).all()

    async def test_existing_companies_get_the_mandatory_due_date(self):
        """Egasining qarori: sozlama standart o'chiq bilan qo'shilgan (ag6e…) bazada ham keyingi migratsiya yoqadi."""
        import asyncio

        from alembic import command

        from apps.company.models import Company

        name = f"test_due_mig_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        url = self.url.set(database=name).render_as_string(hide_password=False)
        eng = create_async_engine(url, poolclass=None)
        try:
            cfg = self.tenancy._alembic_config_for(url)
            await asyncio.to_thread(command.upgrade, cfg, "ag6e2f3a4b5c")
            # O'sha paytdagi sxema: model ustunlarining faqat bazada borlari — keyingi migratsiyalar qo'shgan ustun
            # (masalan `price_round`) eski bazaga yozilmasin
            from sqlalchemy import MetaData, Table
            async with eng.begin() as conn:
                present = set((await conn.execute(text(
                    "SELECT column_name FROM information_schema.columns WHERE table_name = 'companies'"))).scalars())
                then = Table("companies", MetaData(), *[c._copy() for c in Company.__table__.columns if c.name in present])
                await conn.execute(then.insert().values(name="Eski", debt_due_required=False))
            await asyncio.to_thread(command.upgrade, cfg, "head")
            async with eng.connect() as conn:
                self.assertEqual((await conn.execute(text("SELECT debt_due_required FROM companies"))).scalar_one(), True)
                default = (await conn.execute(text(
                    "SELECT column_default FROM information_schema.columns "
                    "WHERE table_name = 'companies' AND column_name = 'debt_due_required'"))).scalar_one()
                self.assertEqual(default, "true", "yangi kompaniya ham standart — majburiy")
        finally:
            await eng.dispose()
            async with self.admin.connect() as conn:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))

    # ------------------------------------------------------------------ sotuv

    async def test_sale_keeps_due_date_and_comment_and_sends_them_to_1c(self):
        due = self.today + timedelta(days=5)
        sale = await self.create(self.sale_data("S-1", "100000", "40000", debt_due_date=due.isoformat(),
                                                comment="  Oyligidan \n keyin   beradi "))
        got = await self.rows("SELECT debt_due_date, comment FROM sales WHERE id = :i", i=sale.id)
        self.assertEqual(tuple(got[0]), (due, "Oyligidan keyin beradi"))
        # Izoh mijoz tarixidagi qarz yozuvida ham; to'lov yozuvi («POS to'lov») o'zgarmagan
        tx = dict(await self.rows("SELECT transaction_type, note FROM customer_transactions WHERE sale_id = :i", i=sale.id))
        self.assertEqual(tx, {"SALE": "Oyligidan keyin beradi", "PAYMENT": "POS to'lov"})
        payload = json.loads((await self.rows("SELECT payload FROM sync_queue WHERE entity_type = 'SALE' AND external_id = 'S-1'"))[0][0])
        self.assertEqual((payload["debt_due_date"], payload["comment"]), (due.isoformat(), "Oyligidan keyin beradi"))

        # To'liq to'langan sotuv: muddat e'tiborsiz (qarz yo'q), izohsiz — payload'da bu kalitlar umuman yo'q
        paid = await self.create(self.sale_data("S-2", "50000", "50000", debt_due_date=due.isoformat()))
        self.assertEqual(tuple((await self.rows("SELECT debt_due_date, comment FROM sales WHERE id = :i", i=paid.id))[0]), (None, None))
        payload = json.loads((await self.rows("SELECT payload FROM sync_queue WHERE external_id = 'S-2'"))[0][0])
        self.assertNotIn("debt_due_date", payload)
        self.assertNotIn("comment", payload)
        # Mijozsiz sotuv — qarz bo'lmaydi, muddat ham; uzun izoh qisqartiriladi, sotuv rad etilmaydi
        walk_in = self.sale_data("S-3", "20000", "20000", debt_due_date=due.isoformat(), comment="x" * 800)
        walk_in.customer_id = None
        walk = await self.create(walk_in)
        row = (await self.rows("SELECT debt_due_date, length(comment) FROM sales WHERE id = :i", i=walk.id))[0]
        self.assertEqual(tuple(row), (None, 500))
        # O'tgan sana (offline sotuv kechikib keldi) — rad etilmaydi
        late = await self.create(self.sale_data("S-4", "10000", "0", debt_due_date=(self.today - timedelta(days=2)).isoformat()))
        self.assertEqual((await self.rows("SELECT debt_due_date FROM sales WHERE id = :i", i=late.id))[0][0], self.today - timedelta(days=2))
        # Idempotent: o'sha sotuv qayta kelsa o'zgarmaydi
        again = await self.create(self.sale_data("S-1", "100000", "40000", comment="boshqa"))
        self.assertEqual(again.id, sale.id)
        self.assertEqual((await self.rows("SELECT comment FROM sales WHERE id = :i", i=sale.id))[0][0], "Oyligidan keyin beradi")

    async def test_open_debts_are_per_receipt_oldest_closed_first(self):
        from apps.customer import debt_due

        old = await self.create(self.sale_data("S-OLD", "50000", "0", debt_due_date=(self.today - timedelta(days=3)).isoformat()))
        new = await self.create(self.sale_data("S-NEW", "40000", "10000", debt_due_date=(self.today + timedelta(days=2)).isoformat(),
                                               comment="keyingi hafta"))
        await self.create(self.sale_data("S-NODUE", "20000", "0"))
        await self.create(self.sale_data("S-VALI", "15000", "0", customer=self.vali, cashbox=self.k2, branch=self.b2,
                                         debt_due_date=self.today.isoformat()))
        async with self.Session() as s:
            rows = await debt_due.open_debts(s)
        got = [(r.external_id, r.outstanding, r.state) for r in rows]
        self.assertEqual(got, [("S-OLD", D("50000.00"), "OVERDUE"), ("S-VALI", D("15000.00"), "TODAY"),
                               ("S-NEW", D("30000.00"), "SOON"), ("S-NODUE", D("20000.00"), "NONE")])
        self.assertEqual(rows[2].comment, "keyingi hafta")
        self.assertEqual(rows[0].days_text, "3 kun o'tdi")

        # Ali 60 000 to'ladi: avval eng eski chek (S-OLD 50 000) yopiladi, qolgan 10 000 — S-NEW dan
        await self.pay(self.ali, "60000")
        async with self.Session() as s:
            rows = await debt_due.open_debts(s)
            ali_rows = [r for r in rows if r.customer_id == self.ali]
            self.assertEqual([(r.external_id, r.outstanding, r.issued) for r in ali_rows],
                             [("S-NEW", D("20000.00"), D("30000.00")), ("S-NODUE", D("20000.00"), D("20000.00"))])
            balance = (await self.rows("SELECT balance FROM customers WHERE id = :i", i=self.ali))[0][0]
            self.assertEqual(sum(r.outstanding for r in ali_rows), -balance)        # yig'indi = balansdagi qarz
            # Sotuv kartasi uchun: yopilgan chek — CLOSED
            from apps.sale.models import Sale
            doc = await debt_due.sale_debt(s, await s.get(Sale, old.id))
            self.assertEqual(debt_due.state(old.debt_due_date, doc.outstanding), "CLOSED")
            doc = await debt_due.sale_debt(s, await s.get(Sale, new.id))
            self.assertEqual(doc.outstanding, D("20000.00"))
            summary = debt_due.summary(rows)
            self.assertEqual((summary["OVERDUE"]["n"], summary["TODAY"]["sum"], summary["ALL"]["customers"]), (0, D("15000.00"), 2))

    # ------------------------------------------------------------------ admin

    async def page(self, s, query="", user=None):
        from apps.retail_admin import di
        from apps.retail_admin.debt_due_pages import debt_due_page

        di._current_section.set("debt-due")
        return await debt_due_page(req("/retail-admin/debt-due", query), session=s, user=user or self.adm)

    async def seed_debts(self):
        await self.create(self.sale_data("S-OLD", "50000", "0", debt_due_date=(self.today - timedelta(days=3)).isoformat(),
                                         comment="Oyligidan keyin"))
        await self.create(self.sale_data("S-SOON", "40000", "10000", debt_due_date=(self.today + timedelta(days=4)).isoformat()))
        await self.create(self.sale_data("S-VALI", "15000", "0", customer=self.vali, cashbox=self.k2, branch=self.b2))
        # Boshqa kompaniyaning qarzi — bu kompaniya sahifasida ko'rinmaydi
        await self.create(self.sale_data("S-ALIEN", "9000", "0", customer=self.alien,
                                         debt_due_date=(self.today - timedelta(days=1)).isoformat()), company_id=self.other_id)

    async def test_admin_page_filters_sorting_and_excel(self):
        await self.seed_debts()
        async with self.Session() as s:
            html = unescape((await self.page(s)).body.decode())
            for needle in ("Qarz muddatlari", "Ali Valiyev", "Vali Karimov", "S-OLD", "S-SOON", "S-VALI", "Oyligidan keyin",
                           "Muddati o'tgan", "3 kun o'tdi", "4 kun qoldi",
                           "Muddatsiz", "Kassada qarz muddati: <b>majburiy</b>", "Majburiy"):
                self.assertIn(needle, html, needle)
            self.assertNotIn("Begona Mijoz", html)
            body = tbody(html)
            # Eng shoshilinchi birinchi: muddati o'tgan → yaqin → muddatsiz
            self.assertLess(body.index("S-OLD"), body.index("S-SOON"))
            self.assertLess(body.index("S-SOON"), body.index("S-VALI"))
            self.assertIn("50 000", html)                                   # muddati o'tgan summa (KPI)
            self.assertIn("/retail-admin/debt-due/sales/", html)             # o'zgartirish formasi (ADMIN)

            body = tbody(unescape((await self.page(s, "state=OVERDUE")).body.decode()))
            self.assertIn("S-OLD", body)
            self.assertNotIn("S-SOON", body)
            body = tbody(unescape((await self.page(s, "state=NONE")).body.decode()))
            self.assertEqual(("S-VALI" in body, "S-OLD" in body), (True, False))
            body = tbody(unescape((await self.page(s, f"branch_id={self.b2}")).body.decode()))
            self.assertEqual(("S-VALI" in body, "S-OLD" in body), (True, False))
            for q in ("935556677", "Karimov", "S-VALI"):
                body = tbody(unescape((await self.page(s, f"q={q}")).body.decode()))
                self.assertEqual(("S-VALI" in body, "S-OLD" in body), (True, False), q)
            body = tbody(unescape((await self.page(s, "sort=amount&dir=asc")).body.decode()))
            self.assertLess(body.index("S-VALI"), body.index("S-OLD"))         # 15 000 < 30 000 < 50 000
            empty = unescape((await self.page(s, "q=yoq-bunday")).body.decode())
            self.assertIn("Bu holatda qarz yo‘q", empty)
            # Faqat ko'ruvchi (MANAGER) — o'zgartirish formasi va sozlama yo'q
            ro = unescape((await self.page(s, user=self.manager)).body.decode())
            self.assertIn("S-OLD", ro)
            self.assertNotIn("/retail-admin/debt-due/sales/", ro)
            self.assertNotIn("/retail-admin/debt-due/settings", ro)
            # Sotuvchi (SALESMAN) endi faqat kassada (2026-12-08) — bu sahifaga umuman kelmaydi;
            # yozuvchi (ADMIN) ikkalasini ham ko'radi, ko'ruvchi (MANAGER) — hech qaysisini.
            ad = unescape((await self.page(s)).body.decode())
            self.assertIn("/retail-admin/debt-due/sales/", ad)
            self.assertIn("/retail-admin/debt-due/settings", ad)

            from tests import xlsx_util
            resp = await self.page(s, "state=OVERDUE&format=xlsx")
            rows = xlsx_util.table(resp)
            self.assertEqual(rows[0], ["Mijoz", "Telefon", "Chek", "Sotilgan", "Filial", "Qarz (hujjat)", "Qolgan qarz",
                                       "Muddat", "Holat", "Kun", "Izoh", "Valyuta"])     # «Valyuta» — oxirida, qolganlari o'z o'rnida
            self.assertEqual(len(rows), 2)
            col = {n: i for i, n in enumerate(rows[0])}
            self.assertEqual(rows[1][col["Valyuta"]], "UZS")
            self.assertEqual([rows[1][col[k]] for k in ("Mijoz", "Chek", "Filial", "Qolgan qarz", "Holat", "Izoh")],
                             ["Ali Valiyev", "S-OLD", "Markaz", 50000, "Muddati o'tgan", "Oyligidan keyin"])

    async def test_change_due_date_comment_and_policy(self):
        from apps.retail_admin import di
        from apps.retail_admin.debt_due_pages import debt_due_settings, debt_due_update

        await self.seed_debts()
        sale_id = (await self.rows("SELECT id FROM sales WHERE external_id = 'S-OLD'"))[0][0]
        new_due = self.today + timedelta(days=7)
        di._current_section.set("debt-due")
        async with self.Session() as s:
            resp = await debt_due_update(sale_id, debt_due_date=new_due.isoformat(), comment="  Keyingi  hafta ",
                                         next="/debt-due?state=OVERDUE", session=s, user=self.adm)
            self.assertEqual(resp.status_code, 303)
            self.assertTrue(resp.headers["location"].startswith("/retail-admin/debt-due?state=OVERDUE&msg="))
        row = (await self.rows("SELECT debt_due_date, comment FROM sales WHERE id = :i", i=sale_id))[0]
        self.assertEqual(tuple(row), (new_due, "Keyingi hafta"))
        async with self.Session() as s:
            # Sotuv kunidan oldingi sana — rad; noto'g'ri sana — rad; bo'sh — muddatsiz
            resp = await debt_due_update(sale_id, debt_due_date="2001-01-01", comment=None, next="", session=s, user=self.adm)
            self.assertIn("err=", resp.headers["location"])
            resp = await debt_due_update(sale_id, debt_due_date="31.12.2026", comment=None, next="", session=s, user=self.adm)
            self.assertIn("err=", resp.headers["location"])
            # Faqat ko'ruvchi — rad
            resp = await debt_due_update(sale_id, debt_due_date="", comment=None, next="", session=s, user=self.manager)
            self.assertIn("err=", resp.headers["location"])
            # Begona redirect manzili qabul qilinmaydi
            resp = await debt_due_update(sale_id, debt_due_date="", comment=None, next="//evil.example", session=s, user=self.adm)
            self.assertTrue(resp.headers["location"].startswith(f"/retail-admin/sales/{sale_id}?msg="))
        row = (await self.rows("SELECT debt_due_date, comment FROM sales WHERE id = :i", i=sale_id))[0]
        self.assertEqual(tuple(row), (None, "Keyingi hafta"))            # izoh berilmagan — o'zgarmadi
        # Boshqa kompaniyaning sotuvi — topilmaydi
        alien_id = (await self.rows("SELECT id FROM sales WHERE external_id = 'S-ALIEN'"))[0][0]
        async with self.Session() as s:
            resp = await debt_due_update(alien_id, debt_due_date="", comment="x", next="", session=s, user=self.adm)
            self.assertIn("err=", resp.headers["location"])

        # «Majburiy» sozlamasi: standart — majburiy (egasining qarori); ADMIN o'chira oladi
        # va qayta yoqadi; katalog sozlamasi shuni beradi; boshqa kompaniyaga tegmaydi.
        from apps.customer import debt_due
        async with self.Session() as s:
            self.assertTrue(await debt_due.required(s, self.company_id))
            self.assertTrue(await debt_due.required(s, self.other_id))
            html = unescape((await self.page(s)).body.decode())
            self.assertIn("Kassada qarz muddati: <b>majburiy</b>", html)
            resp = await debt_due_settings(debt_due_required="", session=s, user=self.manager)
            self.assertIn("err=", resp.headers["location"])
            self.assertTrue(await debt_due.required(s, self.company_id))
            await debt_due_settings(debt_due_required="", session=s, user=self.adm)
        async with self.Session() as s:
            self.assertFalse(await debt_due.required(s, self.company_id))
            self.assertTrue(await debt_due.required(s, self.other_id))
            html = unescape((await self.page(s)).body.decode())
            self.assertIn("Kassada qarz muddati: <b>ixtiyoriy</b>", html)
            await debt_due_settings(debt_due_required="1", session=s, user=self.adm)
        async with self.Session() as s:
            self.assertTrue(await debt_due.required(s, self.company_id))

    async def test_sale_and_customer_pages_show_the_debt(self):
        from apps.retail_admin import di
        from apps.retail_admin.routes import customer_detail, sale_detail

        await self.seed_debts()
        await self.create(self.sale_data("S-PAID", "8000", "8000", comment="Paket bilan"))
        ids = dict(await self.rows("SELECT external_id, id FROM sales"))
        async with self.Session() as s:
            di._current_section.set("sales")
            html = unescape((await sale_detail(ids["S-OLD"], req(f"/retail-admin/sales/{ids['S-OLD']}"), session=s, user=self.adm)).body.decode())
            for needle in ("Qarz va muddat", (self.today - timedelta(days=3)).strftime("%d.%m.%Y"), "3 kun o'tdi",
                           "Oyligidan keyin", "Muddat va izohni o‘zgartirish", "/retail-admin/debt-due/sales/"):
                self.assertIn(needle, html, needle)
            ro = unescape((await sale_detail(ids["S-OLD"], req(f"/retail-admin/sales/{ids['S-OLD']}"), session=s, user=self.manager)).body.decode())
            self.assertIn("Qarz va muddat", ro)
            self.assertNotIn("/retail-admin/debt-due/sales/", ro)
            # Qarzsiz sotuvda faqat izoh
            html = unescape((await sale_detail(ids["S-PAID"], req(f"/retail-admin/sales/{ids['S-PAID']}"), session=s, user=self.adm)).body.decode())
            self.assertIn("Paket bilan", html)
            self.assertNotIn("Qarz va muddat", html)
            # Izohsiz, qarzsiz sotuvda karta yo'q
            plain = await self.create(self.sale_data("S-PLAIN", "1000", "1000"))
            html = unescape((await sale_detail(plain.id, req(f"/retail-admin/sales/{plain.id}"), session=s, user=self.adm)).body.decode())
            self.assertNotIn('id="sale-debt-due"', html)

            di._current_section.set("customers")
            html = unescape((await customer_detail(self.ali, req(f"/retail-admin/customers/{self.ali}"), session=s, control=None,
                                                   user=self.adm)).body.decode())
            for needle in ("Ochiq qarzlar", "S-OLD", "S-SOON", "1 ta muddati o‘tgan", "Qarz muddatlari →", "80 000"):
                self.assertIn(needle, html, needle)
            html = unescape((await customer_detail(self.vali, req(f"/retail-admin/customers/{self.vali}"), session=s, control=None,
                                                   user=self.adm)).body.decode())
            self.assertIn("Muddatsiz", html)


if __name__ == "__main__":
    unittest.main()
