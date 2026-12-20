"""Admin «Mijoz to'lovlari» sahifasi — mijoz balansi harakatlarining to'liq ro'yxati (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_customer_payments_page.py' -v

Kassa API va admin panel yozgan tranzaksiyalar bitta ro'yxatda; filtrlar (tur, usul, kassa, kassir, davr, summa,
1C holati, mijoz, qidiruv), saralash, sahifalash, yig'indilar, CSV; kompaniya doirasi; bo'lim huquqlari.
"""
import os
import unittest
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.requests import Request

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


def tbody(html: str) -> str:
    """Faqat jadval tanasi — chiplar va «qanday ishlaydi» bo'limidagi matnlar hisobga olinmasin."""
    return html.split("<tbody>", 1)[1].split("</tbody>", 1)[0] if "<tbody>" in html else ""


def req(path, query: str = ""):
    return Request({"type": "http", "http_version": "1.1", "method": "GET", "scheme": "https", "server": ("market.test", 443),
                    "client": ("127.0.0.1", 0), "root_path": "", "path": path, "raw_path": path.encode(),
                    "query_string": query.encode(), "headers": [(b"host", b"market.test")]})


class AccessUnitTests(unittest.TestCase):
    def test_section_and_roles(self):
        from apps.retail_admin.di import ROLE_ACCESS, SECTIONS, section_of

        self.assertEqual(section_of("/retail-admin/customer-payments?type=PAYMENT"), "customer-payments")
        self.assertIn("customer-payments", SECTIONS)
        for role in ("SUPERADMIN", "ADMIN"):
            self.assertEqual(ROLE_ACCESS[role]["customer-payments"], "rw")
        for role in ("MANAGER", "CASHIER", "SALESMAN", "FINANCIST"):
            self.assertEqual(ROLE_ACCESS[role]["customer-payments"], "ro")
        for role in ("HR", "WAREHOUSE", "COOK", "WAITER"):           # mijozlarni ko'rmaydiganlar — sahifa ham yo'q
            self.assertNotIn("customer-payments", ROLE_ACCESS[role])

    def test_signed_amounts(self):
        from apps.retail_admin.customer_payment_pages import _signed

        self.assertEqual(_signed("SALE", Decimal("100")), "-100")
        self.assertEqual(_signed("PAYMENT", Decimal("40000.50")), "+40000.50")
        self.assertEqual(_signed("CORRECTION", Decimal("-7")), "-7")
        self.assertEqual(_signed("CORRECTION", Decimal("7")), "7")


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class CustomerPaymentsPageTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
                                           "PYTHON_DOTENV_DISABLED": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        # Standart tenant — ishlab chiquvchining `.env` idan (masalan `DEFAULT_TENANT_ID=18`). Sinov markaziy bazasi
        # bo'sh, unda o'sha kompaniya yo'q: `effective_tenant_id()` mavjud bo'lmagan kompaniyaga olib, so'rov 404
        # bo'lardi. Sinovda standart tenant BO'LMASLIGI kerak.
        self._default_tid = patch.object(tenancy, "DEFAULT_TENANT_ID", None)
        self._default_tid.start()
        self.addCleanup(self._default_tid.stop)
        import apps  # noqa: F401
        import app  # noqa: F401

        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Demo Market", db_url=await self.new_db("tenant"))).id
        from apps.branch.models import Branch
        from apps.company.models import Company
        from apps.customer.models import Customer
        from apps.sale.models import Cashbox
        from apps.user.models import User, UserType
        async with tenancy.tenant_session(self.tid) as s:
            s.add(Company(id=self.tid + 1000, name="Boshqa kompaniya"))
            await s.flush()
            self.adm = User(username="admin", email="a@c.uz", password="x", user_type=UserType.ADMIN, company_id=self.tid)
            self.kassir = User(username="kassir1", email="k@c.uz", password="x", user_type=UserType.CASHIER,
                               company_id=self.tid, first_name="Bek", last_name="Karimov")
            s.add_all([self.adm, self.kassir])
            await s.flush()
            br = Branch(name="Chilonzor", company_id=self.tid)
            s.add(br)
            await s.flush()
            self.cashbox = Cashbox(name="Kassa 1", branch_id=br.id)
            s.add(self.cashbox)
            self.ali = Customer(name="Ali Valiyev", phone_number="+998901112233", company_id=self.tid)
            self.olim = Customer(name="Olim Karimov", card_number="CARD-77", company_id=self.tid)
            self.foreign = Customer(name="Begona Mijoz", company_id=self.tid + 1000)   # boshqa kompaniya
            s.add_all([self.ali, self.olim, self.foreign])
            await s.commit()
            self.branch_id = br.id

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_cp_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    def api_user(self):
        from apps.user.models import UserType
        return SimpleNamespace(id=self.kassir.id, company_id=self.tid, user_type=UserType.CASHIER, username="kassir1",
                               branch_id=self.branch_id, company_rel=None, user_1c_login=None, user_1c_password=None)

    async def seed(self, s):
        """Kassa API orqali qarz to'lovlari, admin panel orqali qo'lda yozuvlar, bir yozuv boshqa kompaniyada."""
        from fastapi import Response
        from apps.customer.models import Customer, CustomerTransaction, CustomerTransactionType
        from apps.customer.routes import create_customer_transaction
        from apps.customer.schemas import CustomerTransactionCreate
        from apps.customer.services import record_customer_transaction

        # B01: undirish faqat qarzga — avval mijozlarga qarz beriladi (Ali 55 000, Olim 90 000)
        await s.execute(text("UPDATE customers SET balance = -55000 WHERE id = :a"), {"a": self.ali.id})
        await s.execute(text("UPDATE customers SET balance = -90000 WHERE id = :o"), {"o": self.olim.id})
        for key, cust, amount, pay in (("k-1", self.ali, "40000", "CASH"), ("k-2", self.ali, "15000", "CARD"),
                                       ("k-3", self.olim, "90000", "CASH")):
            await create_customer_transaction(
                CustomerTransactionCreate(customer_id=cust.id, transaction_type="PAYMENT", amount=Decimal(amount),
                                          cashbox_id=self.cashbox.id, payment_type=pay, note=f"kassa {key}"),
                response=Response(), idempotency_key=key, session=s, current_user=self.api_user())
        ali = (await s.execute(select(Customer).where(Customer.id == self.ali.id).with_for_update())).scalar_one()
        await record_customer_transaction(s, ali, transaction_type=CustomerTransactionType.SALE, amount=Decimal("120000"),
                                          note="Qarzga sotuv", company_id=self.tid)
        await record_customer_transaction(s, ali, transaction_type=CustomerTransactionType.BONUS, amount=Decimal("500"),
                                          note="Admin panel: admin", company_id=self.tid)
        foreign = (await s.execute(select(Customer).where(Customer.id == self.foreign.id).with_for_update())).scalar_one()
        await record_customer_transaction(s, foreign, transaction_type=CustomerTransactionType.PAYMENT, amount=Decimal("777"),
                                          note="begona", company_id=self.tid + 1000)
        await s.commit()
        # Eski yozuv — davr filtri uchun (45 kun avval)
        old = (await s.execute(select(CustomerTransaction).where(CustomerTransaction.note == "kassa k-3"))).scalar_one()
        old.created_at = datetime.now() - timedelta(days=45)
        await s.commit()

    async def page(self, s, query="", user=None):
        from apps.retail_admin import di
        from apps.retail_admin.customer_payment_pages import customer_payments_page
        di._current_section.set("customer-payments")
        resp = await customer_payments_page(req("/retail-admin/customer-payments", query), session=s, user=user or self.adm)
        return resp.body.decode()

    async def test_listing_filters_sorting_and_excel(self):
        async with self.tenancy.tenant_session(self.tid) as s:
            await self.seed(s)

            # Filtrsiz: oxirgi 30 kun — eski k-3 yo'q, begona kompaniya yo'q
            html = await self.page(s)
            for needle in ("Mijoz to‘lovlari", "Ali Valiyev", "kassa k-1", "kassa k-2", "Qarzga sotuv", "Bonus",
                           "Kassa 1", "Chilonzor", "Bek Karimov", "Naqd", "Karta", "navbatda", "oxirgi 30 kun"):
                self.assertIn(needle, html)
            self.assertNotIn("kassa k-3", html)
            self.assertNotIn("Begona Mijoz", html)
            self.assertIn("+40 000", html)
            self.assertIn("−120 000", html)
            # Yig'indi: to'lovlar 55 000, qarz 120 000, net = 55 000 + 500 − 120 000 = −64 500
            self.assertIn("55 000", html)
            self.assertIn("-64 500", html)

            # «Hammasi» davri — eski yozuv ham chiqadi, begona hali ham yo'q
            html = await self.page(s, "all=1")
            self.assertIn("kassa k-3", html)
            self.assertNotIn("Begona Mijoz", html)

            # Tur filtri
            html = await self.page(s, "all=1&type=PAYMENT")
            self.assertIn("kassa k-3", html)
            self.assertNotIn("Qarzga sotuv", tbody(html))
            # Usul filtri
            html = await self.page(s, "all=1&pay=CARD")
            self.assertIn("kassa k-2", tbody(html))
            self.assertNotIn("kassa k-1", tbody(html))
            # Kassir / kassa / filial filtri
            for q in (f"all=1&cashier_id={self.kassir.id}", f"all=1&cashbox_id={self.cashbox.id}", f"all=1&branch_id={self.branch_id}"):
                html = await self.page(s, q)
                self.assertIn("kassa k-1", html, q)
                self.assertNotIn("Qarzga sotuv", tbody(html), q)
            # Mijoz filtri + chip
            html = await self.page(s, f"all=1&customer_id={self.olim.id}")
            self.assertIn("kassa k-3", html)
            self.assertNotIn("kassa k-1", html)
            self.assertIn("Mijoz kartasi", html)
            # Qidiruv: karta raqami, telefon, izoh
            self.assertIn("kassa k-3", await self.page(s, "all=1&q=CARD-77"))
            html = await self.page(s, "all=1&q=%2B998901112233")
            self.assertIn("Ali Valiyev", html)
            self.assertNotIn("Olim Karimov", tbody(html))
            self.assertIn("kassa k-2", await self.page(s, "all=1&q=k-2"))
            # Summa oralig'i
            html = await self.page(s, "all=1&min=20000&max=100000")
            self.assertIn("kassa k-1", html)
            self.assertIn("kassa k-3", html)
            self.assertNotIn("kassa k-2", html)
            self.assertNotIn("Qarzga sotuv", tbody(html))
            # 1C holati: hali yuborilmagan
            self.assertIn("kassa k-1", await self.page(s, "all=1&onec=0"))
            self.assertNotIn("<tbody>", await self.page(s, "all=1&onec=1"))
            # Saralash: summa o'sish — birinchi qator Bonus (500)
            html = await self.page(s, "all=1&sort=amount&dir=asc")
            body = tbody(html)
            self.assertLess(body.index("Bonus"), body.index("Qarzga sotuv"))
            html = await self.page(s, "all=1&sort=amount&dir=desc")
            body = tbody(html)
            self.assertLess(body.index("Qarzga sotuv"), body.index("Bonus"))
            # Bo'sh natija
            html = await self.page(s, "all=1&q=yoq-bunday")
            self.assertIn("Yozuv topilmadi", html)

            # Excel: joriy filtr bo'yicha hamma yozuv, ishorali summa — son bo'lib
            from apps.retail_admin.customer_payment_pages import customer_payments_page
            from tests import xlsx_util
            resp = await customer_payments_page(req("/retail-admin/customer-payments", "all=1&format=xlsx"), session=s, user=self.adm)
            rows = xlsx_util.table(resp)
            self.assertEqual(rows[0][:4], ["ID", "Vaqt", "Mijoz", "Telefon"])
            col = {name: i for i, name in enumerate(rows[0])}
            pay = next(r for r in rows[1:] if r[col["Turi"]] == "Qarz to'lovi" and r[col["Summa"]] == 40000)
            self.assertEqual([pay[col[k]] for k in ("Valyuta", "To'lov usuli", "Kassa", "Filial", "Kassir")],
                             ["UZS", "Naqd", "Kassa 1", "Chilonzor", "Bek Karimov"])
            self.assertEqual([r[col["Summa"]] for r in rows[1:] if r[col["Turi"]] == "Qarzga sotuv"], [-120000])
            self.assertNotIn("Begona", xlsx_util.text(resp))
            self.assertEqual(len(rows), 5 + 1)   # sarlavha + 5 yozuv (k-1, k-2, k-3, sotuv, bonus; begona yo‘q)
            # eski havola (`format=csv`) ham Excel beradi — CSV chiqmaydi
            legacy = await customer_payments_page(req("/retail-admin/customer-payments", "all=1&format=csv"), session=s, user=self.adm)
            self.assertEqual(xlsx_util.table(legacy), rows)

    async def test_superadmin_sees_all_and_pagination(self):
        from apps.customer.models import Customer, CustomerTransactionType
        from apps.customer.services import record_customer_transaction
        from apps.retail_admin.customer_payment_pages import PER_PAGE
        from apps.user.models import User, UserType

        sup = User(username="root", email="r@c.uz", password="x", user_type=UserType.SUPERADMIN)
        async with self.tenancy.tenant_session(self.tid) as s:
            await self.seed(s)
            html = await self.page(s, "all=1", user=sup)
            self.assertIn("Begona Mijoz", html)             # SUPERADMIN kompaniya bilan cheklanmaydi
            # Sahifalash: PER_PAGE + 3 yozuv
            olim = (await s.execute(select(Customer).where(Customer.id == self.olim.id).with_for_update())).scalar_one()
            for i in range(PER_PAGE):
                await record_customer_transaction(s, olim, transaction_type=CustomerTransactionType.PAYMENT,
                                                  amount=Decimal(1000 + i), note=f"bulk-{i}", company_id=self.tid)
            await s.commit()
            html = await self.page(s, "all=1&type=PAYMENT")
            self.assertIn("Keyingi →</a>", html)
            self.assertIn(f"1–{PER_PAGE} /", html)
            html2 = await self.page(s, "all=1&type=PAYMENT&page=2")
            self.assertIn("← Oldingi</a>", html2)
            self.assertNotIn("Keyingi →</a>", html2)
            self.assertEqual(html2.count("TX-"), 3)          # faqat 3 qator

    async def test_customer_detail_links_to_full_list(self):
        from apps.retail_admin import di
        from apps.retail_admin.routes import customer_detail
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as cs:
            di._current_section.set("customers")
            html = (await customer_detail(self.ali.id, req(f"/retail-admin/customers/{self.ali.id}"), session=s, control=cs,
                                          user=self.adm)).body.decode()
            self.assertIn(f"/retail-admin/customer-payments?customer_id={self.ali.id}&all=1", html)


if __name__ == "__main__":
    unittest.main()
