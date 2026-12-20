"""Kassa darajasidagi POS API — `apps/retail_admin/fitness_pos_api.py` (2026-12-04).

Sahifa endi bitta zich ekran: chapda katalog, o'ngda savat. Ma'lumot JSON API dan
keladi (sahifa qayta yuklanmaydi). Qoidalar O'ZGARMAGAN — hamma tekshiruv
`apps/fitness/pos.py` da (smena, atomar qoldiq, chegirma chegarasi, `sum(splits)==total`).

Bu fayl faqat HTTP qobig'ini qo'riqlaydi:

  * katalog — faol, narxi bor tovarlar; qidiruv nom / 1C kod / shtrix-kod bo'yicha;
  * shtrix-kod (`/lookup`) — bitta tovar;
  * mijoz qidiruvi (nasiya uchun), qarz ko'rsatiladi;
  * sotuv (`/checkout`) — forma maydonlari eski shaklni saqlaydi;
  * bekor qilish faqat direktor;
  * `fitness_app` — boshqa turdagi kompaniyada 404.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_fitness_pos_api -v
"""
import os
import unittest
import uuid
from decimal import Decimal
from unittest.mock import patch

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


class FakeRequest:
    """`pos.api` `request.form()` ni o'qiydi — Starlette'siz sodda taqlid."""

    def __init__(self, data: dict):
        self._data = data

    async def form(self):
        return self._data


class JsonRequest:
    """Veb-kassa JSON yuboradi (`static/webpos/webpos.js`)."""

    headers = {"content-type": "application/json"}

    def __init__(self, data: dict):
        self._data = data

    async def json(self):
        return self._data


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class PosApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {
            "CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
            "PYTHON_DOTENV_DISABLED": "1",
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401

        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.db = f"test_posapi_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{self.db}"'))
        self.db_url = self.url.set(database=self.db).render_as_string(hide_password=False)
        await tenancy.migrate_database(self.db_url)
        self.eng = create_async_engine(self.db_url, poolclass=None)
        self.Session = async_sessionmaker(self.eng, expire_on_commit=False)
        self.tenancy.set_current_tenant(1)
        await self._seed()

    async def asyncTearDown(self):
        await self.eng.dispose()
        await self.tenancy.dispose_all()
        async with self.admin.connect() as conn:
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{self.db}" WITH (FORCE)'))
        await self.admin.dispose()

    async def _seed(self):
        from apps.company.models import Company
        from apps.fitness.models import FitnessSetting
        from apps.fitness.service import open_shift
        from apps.product.models import Category, Price, Product, ProductBarcode
        from apps.sale.models import Cashbox
        from apps.user.models import User, UserType
        from apps.warehouse.models import Stock, Warehouse

        async with self.Session() as s:
            s.add(Company(id=1, name="Fit", onec_enabled=False))
            s.add(FitnessSetting(values={}))
            self.admin_user = User(username="dir", email="d@t.uz", password="x",
                                   user_type=UserType.ADMIN, company_id=1)
            self.cashier = User(username="kassir", email="k@t.uz", password="x",
                                user_type=UserType.CASHIER, company_id=1)
            s.add_all([self.admin_user, self.cashier])
            cat = Category(name="Ichimliklar")
            s.add(cat)
            await s.flush()
            water = Product(name="Suv 0.5L", category_id=cat.id, is_active=True,
                            cost_price=Decimal("2000"))
            juice = Product(name="Sharbat 1L", is_active=True, cost_price=Decimal("5000"))
            s.add_all([water, juice])
            await s.flush()
            s.add(Price(product_id=water.id, price=Decimal("3000")))
            s.add(Price(product_id=juice.id, price=Decimal("12000")))
            s.add(ProductBarcode(product_id=water.id, barcode="4780000000017"))
            w = Warehouse(name="Asosiy", company_id=1, is_main=True)
            s.add(w)
            await s.flush()
            s.add(Stock(product_id=water.id, warehouse_id=w.id, quantity=Decimal("50")))
            s.add(Stock(product_id=juice.id, warehouse_id=w.id, quantity=Decimal("10")))
            s.add(Cashbox(name="NAQD", is_active=True, type="CASH"))
            await s.commit()
            self.water_id, self.juice_id, self.cat_id = water.id, juice.id, cat.id
            await self._open_shift(s, self.admin_user)

    async def _open_shift(self, s, user):
        from datetime import datetime

        from apps.fitness.service import open_shift

        await open_shift(s, branch_id=None, user=user, opening_cash=Decimal("0"),
                         now=datetime.now())
        await s.commit()

    # ------------------------------------------------------------------ katalog

    async def test_catalog_lists_priced_active_products(self):
        from apps.retail_admin import fitness_pos_api as api

        async with self.Session() as s:
            resp = await api.pos_catalog(q="", category="", user=self.admin_user, session=s)
        data = resp.body.decode()
        self.assertIn("Suv 0.5L", data)
        self.assertIn("Sharbat 1L", data)
        self.assertIn("3000", data)

    async def test_catalog_search_by_name(self):
        from apps.retail_admin import fitness_pos_api as api

        async with self.Session() as s:
            resp = await api.pos_catalog(q="Suv", category="", user=self.admin_user, session=s)
        body = resp.body.decode()
        self.assertIn("Suv 0.5L", body)
        self.assertNotIn("Sharbat", body)

    async def test_catalog_filter_by_category(self):
        from apps.retail_admin import fitness_pos_api as api

        async with self.Session() as s:
            hit = await api.pos_catalog(q="", category=str(self.cat_id), user=self.admin_user, session=s)
            miss = await api.pos_catalog(q="", category="999999", user=self.admin_user, session=s)
        self.assertIn("Suv 0.5L", hit.body.decode())
        self.assertNotIn("Sharbat", miss.body.decode())

    # ------------------------------------------------------------------ skaner

    async def test_lookup_by_barcode(self):
        """Shtrix-kod → bitta tovar (kassa skaneri)."""
        from apps.retail_admin import fitness_pos_api as api

        async with self.Session() as s:
            resp = await api.pos_lookup(barcode="4780000000017", user=self.admin_user, session=s)
        body = resp.body.decode()
        self.assertIn("Suv 0.5L", body)
        self.assertIn('"ok":true', body.replace(" ", ""))

    async def test_lookup_unknown_barcode(self):
        from apps.retail_admin import fitness_pos_api as api

        async with self.Session() as s:
            resp = await api.pos_lookup(barcode="0000000000000", user=self.admin_user, session=s)
        self.assertEqual(resp.status_code, 404)
        self.assertIn("NOT_FOUND", resp.body.decode())

    async def test_lookup_by_external_code(self):
        """1C kodi bo'yicha ham topiladi (shtrix-kodsiz tovar)."""
        from apps.product.models import Product
        from apps.retail_admin import fitness_pos_api as api

        async with self.Session() as s:
            p = (await s.execute(select(Product).where(Product.id == self.juice_id))).scalar_one()
            p.external_id = "JUICE-1"
            await s.commit()
        async with self.Session() as s:
            resp = await api.pos_lookup(barcode="JUICE-1", user=self.admin_user, session=s)
        self.assertIn("Sharbat", resp.body.decode())

    # ------------------------------------------------------------------ mijoz

    async def test_customer_search_shows_debt(self):
        from apps.customer.models import Customer
        from apps.retail_admin import fitness_pos_api as api

        async with self.Session() as s:
            s.add(Customer(name="Ali Valiyev", company_id=1, phone_number="+998901112233",
                           balance=Decimal("-45000")))
            await s.commit()
        async with self.Session() as s:
            resp = await api.pos_customers(q="Ali", user=self.admin_user, session=s)
        body = resp.body.decode()
        self.assertIn("Ali Valiyev", body)
        self.assertIn("45000", body, "qarz ko'rsatiladi")

    async def test_customer_search_needs_two_chars(self):
        """Bir harf — qidirmaydi (har bosishda so'rov ketmasin)."""
        from apps.retail_admin import fitness_pos_api as api

        async with self.Session() as s:
            resp = await api.pos_customers(q="A", user=self.admin_user, session=s)
        self.assertIn('"items":[]', resp.body.decode().replace(" ", ""))

    # ------------------------------------------------------------------ sotuv

    async def test_checkout_creates_a_sale(self):
        from apps.retail_admin import fitness_pos_api as api
        from apps.sale.models import Sale

        form = {"line_0_product": str(self.water_id), "line_0_qty": "2",
                "pay_cash": "6000"}
        async with self.Session() as s:
            resp = await api.pos_checkout(request=FakeRequest(form), user=self.admin_user, session=s)
        body = resp.body.decode()
        self.assertIn('"ok":true', body.replace(" ", ""))
        self.assertIn("Suv 0.5L", body)
        async with self.Session() as s:
            sale = (await s.execute(select(Sale))).scalars().first()
        self.assertIsNotNone(sale)
        self.assertEqual(Decimal(sale.total_amount), Decimal("6000"))

    async def test_checkout_rejects_wrong_amount(self):
        """To'lov summasi jami bilan mos bo'lmasa — rad (`amount_mismatch`)."""
        from apps.retail_admin import fitness_pos_api as api

        form = {"line_0_product": str(self.water_id), "line_0_qty": "1", "pay_cash": "10000"}
        async with self.Session() as s:
            resp = await api.pos_checkout(request=FakeRequest(form), user=self.admin_user, session=s)
        self.assertEqual(resp.status_code, 409)
        self.assertIn("amount_mismatch", resp.body.decode())

    async def test_checkout_rejects_out_of_stock(self):
        """Atomar qoldiq: yetmasa butun sotuv bloklanadi."""
        from apps.retail_admin import fitness_pos_api as api

        form = {"line_0_product": str(self.juice_id), "line_0_qty": "999",
                "pay_cash": "0"}
        async with self.Session() as s:
            resp = await api.pos_checkout(request=FakeRequest(form), user=self.admin_user, session=s)
        self.assertEqual(resp.status_code, 409)
        self.assertIn("out_of_stock", resp.body.decode())

    async def test_checkout_with_discount(self):
        from apps.retail_admin import fitness_pos_api as api
        from apps.sale.models import Sale

        form = {"line_0_product": str(self.water_id), "line_0_qty": "2",
                "discount": "1000", "pay_cash": "5000"}
        async with self.Session() as s:
            resp = await api.pos_checkout(request=FakeRequest(form), user=self.admin_user, session=s)
        self.assertIn('"ok":true', resp.body.decode().replace(" ", ""))
        async with self.Session() as s:
            sale = (await s.execute(select(Sale))).scalars().first()
        self.assertEqual(Decimal(sale.discount_amount), Decimal("1000"))

    async def test_checkout_attaches_customer(self):
        """Mijoz biriktirilsa — nasiya/kashbek ishlaydi."""
        from apps.customer.models import Customer
        from apps.retail_admin import fitness_pos_api as api

        async with self.Session() as s:
            c = Customer(name="Nasiyachi", company_id=1, phone_number="+998907778899")
            s.add(c)
            await s.commit()
            cid = c.id
        form = {"line_0_product": str(self.water_id), "line_0_qty": "1",
                "pay_cash": "3000", "customer_id": str(cid)}
        async with self.Session() as s:
            resp = await api.pos_checkout(request=FakeRequest(form), user=self.admin_user, session=s)
        self.assertIn('"ok":true', resp.body.decode().replace(" ", ""))

    # ------------------------------------------------------------------ ruxsat

    async def test_void_requires_director(self):
        """Sotuvni faqat direktor bekor qiladi.

        Kassir POS bo'limida yozuv huquqiga ega bo'lsa ham, `void_sale` da
        `is_director` tekshiruvi ishlaydi (`apps/fitness/pos.py`). Agar kassirga
        umuman yozuv huquqi berilmagan bo'lsa — 403 (`FORBIDDEN`)."""
        from apps.retail_admin import fitness_pos_api as api
        from apps.sale.models import Sale

        form = {"line_0_product": str(self.water_id), "line_0_qty": "1", "pay_cash": "3000"}
        async with self.Session() as s:
            await api.pos_checkout(request=FakeRequest(form), user=self.admin_user, session=s)
        async with self.Session() as s:
            sale = (await s.execute(select(Sale))).scalars().first()
            sale_id = sale.id
            sold_before = sale.status
        async with self.Session() as s:
            resp = await api.pos_void(sale_id=sale_id, request=FakeRequest({"reason": "x"}),
                                      user=self.cashier, session=s)
        self.assertIn(resp.status_code, (403, 409), "kassir bekor qila olmaydi")
        body = resp.body.decode()
        self.assertTrue("FORBIDDEN" in body or "faqat administrator" in body, body)
        async with self.Session() as s:
            sale = (await s.execute(select(Sale).where(Sale.id == sale_id))).scalar_one()
        self.assertEqual(sale.status, sold_before, "sotuv bekor qilinmagan")

    # ------------------------------------------------------------------ bugun

    async def test_today_lists_sales_and_shift(self):
        from apps.retail_admin import fitness_pos_api as api

        form = {"line_0_product": str(self.water_id), "line_0_qty": "1", "pay_cash": "3000"}
        async with self.Session() as s:
            await api.pos_checkout(request=FakeRequest(form), user=self.admin_user, session=s)
        async with self.Session() as s:
            resp = await api.pos_today(user=self.admin_user, session=s)
        body = resp.body.decode()
        self.assertIn('"count":1', body.replace(" ", ""))
        self.assertIn('"shift"', body)


    # ------------------------------------------------------------------ veb-kassa (2026-12-04)

    def _body(self, resp) -> dict:
        import json

        return json.loads(resp.body)

    async def _customer(self, **kw):
        from apps.customer.models import Customer

        async with self.Session() as s:
            c = Customer(name=kw.pop("name", "Nasiyachi"), company_id=1, phone_number="+998907778899", **kw)
            s.add(c)
            await s.commit()
            return c.id

    async def test_json_checkout_with_change_and_receipt(self):
        """Mijoz 10 000 berdi, jami 6 000: to'lov qatori sof 6 000, chekda olindi / qaytim."""
        from apps.retail_admin import fitness_pos_api as api
        from apps.sale.models import Payment, Sale

        body = {"client_ref": "abc123", "lines": [{"product_id": self.water_id, "qty": 2}],
                "pay": {"cash": 6000, "terminal": 0, "p2p": 0, "bonus": 0, "debt": 0}, "cash_given": 10000}
        async with self.Session() as s:
            resp = await api.pos_checkout(request=JsonRequest(body), user=self.admin_user, session=s)
        out = self._body(resp)
        self.assertTrue(out["ok"], out)
        self.assertEqual((out["receipt"]["received"], out["receipt"]["change"], out["receipt"]["total"]),
                         (10000.0, 4000.0, 6000.0))
        self.assertEqual([(p["type"], p["amount"]) for p in out["receipt"]["payments"]], [("CASH", 6000.0)])
        async with self.Session() as s:
            sale = (await s.execute(select(Sale))).scalar_one()
            self.assertEqual(sale.external_id.split("-")[-1], "abc123")
            pays = (await s.execute(select(Payment))).scalars().all()
            self.assertEqual(sum(Decimal(p.amount) for p in pays), Decimal("6000"))

    async def test_double_submit_returns_same_sale(self):
        """Tugma ikki marta bosilsa / javob kelmay qayta yuborilsa — ikkinchi sotuv YO'Q, hatto qoldiq tugagan bo'lsa
        ham (birinchi sotuv uni olgan) «omborda yo'q» xatosi chiqmaydi."""
        from apps.retail_admin import fitness_pos_api as api
        from apps.sale.models import Sale

        body = {"client_ref": "same-ref-1", "lines": [{"product_id": self.juice_id, "qty": 10}],
                "pay": {"cash": 120000}}
        async with self.Session() as s:
            first = self._body(await api.pos_checkout(request=JsonRequest(body), user=self.admin_user, session=s))
        async with self.Session() as s:
            again = self._body(await api.pos_checkout(request=JsonRequest(body), user=self.admin_user, session=s))
        self.assertTrue(first["ok"] and again["ok"], (first, again))
        self.assertEqual(first["sale"]["id"], again["sale"]["id"])
        async with self.Session() as s:
            self.assertEqual(len((await s.execute(select(Sale))).scalars().all()), 1)

    async def test_debt_needs_customer_and_due_date(self):
        from datetime import date, timedelta

        from apps.customer.models import Customer
        from apps.retail_admin import fitness_pos_api as api
        from apps.sale.models import Sale

        base = {"lines": [{"product_id": self.juice_id, "qty": 1}], "pay": {"cash": 2000, "debt": 10000}}
        async with self.Session() as s:
            out = self._body(await api.pos_checkout(request=JsonRequest(dict(base, client_ref="d1")),
                                                    user=self.admin_user, session=s))
        self.assertEqual(out["code"], "customer_required")
        cid = await self._customer()
        async with self.Session() as s:
            out = self._body(await api.pos_checkout(request=JsonRequest(dict(base, client_ref="d2", customer_id=cid)),
                                                    user=self.admin_user, session=s))
        self.assertEqual(out["code"], "due_date_required")           # kompaniya standarti: sana majburiy
        due = (date.today() + timedelta(days=7)).isoformat()
        async with self.Session() as s:
            out = self._body(await api.pos_checkout(
                request=JsonRequest(dict(base, client_ref="d3", customer_id=cid, debt_due_date=due)),
                user=self.admin_user, session=s))
        self.assertTrue(out["ok"], out)
        self.assertEqual((out["receipt"]["debt"], out["receipt"]["customer"]), (10000.0, "Nasiyachi"))
        async with self.Session() as s:
            balance = (await s.execute(select(Customer.balance).where(Customer.id == cid))).scalar_one()
            sale = (await s.execute(select(Sale))).scalar_one()
        self.assertEqual(Decimal(balance), Decimal("-10000"))         # qarz mijoz balansiga yozildi
        self.assertEqual(sale.debt_due_date.isoformat(), due)

    async def test_boot_sales_and_receipt(self):
        from apps.retail_admin import fitness_pos_api as api

        async with self.Session() as s:
            boot = self._body(await api.pos_boot(user=self.admin_user, session=s))
        self.assertTrue(boot["can_sell"] and boot["can_void"])
        self.assertIsNone(boot["discount_limit"])                    # administrator chegarasiz
        self.assertEqual([m["key"] for m in boot["pay_methods"]], ["cash", "terminal", "p2p"])
        self.assertIsNotNone(boot["shift"])
        async with self.Session() as s:
            cashier_boot = self._body(await api.pos_boot(user=self.cashier, session=s))
        self.assertFalse(cashier_boot["can_sell"])                    # kassir fitnesda faqat ko'radi
        self.assertEqual(cashier_boot["discount_limit"], 10)
        body = {"client_ref": "r1", "lines": [{"product_id": self.water_id, "qty": 1}], "pay": {"terminal": 3000}}
        async with self.Session() as s:
            sale_id = self._body(await api.pos_checkout(request=JsonRequest(body), user=self.admin_user,
                                                        session=s))["sale"]["id"]
        async with self.Session() as s:
            sales = self._body(await api.pos_sales(days=1, q="", user=self.admin_user, session=s))
            found = self._body(await api.pos_sales(days=7, q="Suv", user=self.admin_user, session=s))
            none = self._body(await api.pos_sales(days=7, q="Yo'q narsa", user=self.admin_user, session=s))
            receipt = self._body(await api.pos_sale_receipt(sale_id, user=self.admin_user, session=s))
        self.assertEqual([x["id"] for x in sales["items"]], [sale_id])
        self.assertEqual(sales["items"][0]["payments"], "Karta")
        self.assertEqual(len(found["items"]), 1)
        self.assertEqual(none["items"], [])
        self.assertEqual(receipt["receipt"]["items"][0]["name"], "Suv 0.5L")

    async def test_shift_open_from_till(self):
        from apps.fitness.models import FitnessShift
        from apps.retail_admin import fitness_pos_api as api

        async with self.Session() as s:
            resp = await api.pos_shift_open(request=JsonRequest({"opening_cash": 100000}), user=self.admin_user,
                                            session=s)
        self.assertEqual(resp.status_code, 409)                      # smena allaqachon ochiq
        async with self.Session() as s:
            shift = (await s.execute(select(FitnessShift))).scalar_one()
            shift.is_open = False
            await s.commit()
        async with self.Session() as s:
            out = self._body(await api.pos_shift_open(request=JsonRequest({"opening_cash": 100000}),
                                                      user=self.admin_user, session=s))
        self.assertTrue(out["ok"], out)
        async with self.Session() as s:
            resp = await api.pos_shift_open(request=JsonRequest({}), user=self.cashier, session=s)
        self.assertEqual(resp.status_code, 403)


if __name__ == "__main__":
    unittest.main()
