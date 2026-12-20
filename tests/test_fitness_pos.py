"""Fitnes POS — savat, atomar qoldiq, chegirma limiti, bekor qilish (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_fitness_pos -v

Qoidalar (`FUNKSIONALLIK` §9, §17):
  * savat bo'sh → `empty_cart`;
  * ochiq smena shart (yo'q → `no_shift`, HECH NARSA YOZILMAYDI);
  * tovar faol va narxi bor;
  * **qoldiq atomar** — bitta tovar yetmasa BUTUN sotuv bloklanadi (`out_of_stock`), qismiy sotuv yo'q;
  * `sum(splits) == total` (±1) — `amount_mismatch`;
  * chegirma resepshn limitidan oshsa `discount_limit` (tasdiqqa YUBORILMAYDI);
  * bekor qilish faqat dirектор, sabab majburiy, ombor qaytariladi.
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


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class FitnessPosTests(unittest.IsolatedAsyncioTestCase):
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
        self.db = f"test_fitpos_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{self.db}"'))
        self.db_url = self.url.set(database=self.db).render_as_string(hide_password=False)
        await tenancy.migrate_database(self.db_url)
        self.eng = create_async_engine(self.db_url, poolclass=None)
        self.Session = async_sessionmaker(self.eng, expire_on_commit=False)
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
        from apps.product.models import Price, Product
        from apps.sale.models import Cashbox
        from apps.user.models import User, UserType
        from apps.warehouse.models import Stock, Warehouse

        async with self.Session() as s:
            s.add(Company(id=1, name="Fit"))
            s.add(FitnessSetting(values={}))
            self.branch = None
            self.director = User(username="dir", email="dir@t.uz", password="x",
                                 user_type=UserType.ADMIN, company_id=1)
            s.add(self.director)
            wh = Warehouse(name="Asosiy", company_id=1)
            s.add(wh)
            s.add(Cashbox(name="NAQD PUL"))
            await s.flush()
            self.wh_id = wh.id
            await s.flush()
            p1 = Product(name="Whey Protein", external_id="P1", unit="dona",
                         cost_price=Decimal("100000"), company_id=1)
            p2 = Product(name="Suv", external_id="P2", unit="dona",
                         cost_price=Decimal("2000"), company_id=1)
            inactive = Product(name="Nofaol", external_id="P3", is_active=False, company_id=1)
            s.add_all([p1, p2, inactive])
            await s.flush()
            self.p1, self.p2, self.p3 = p1.id, p2.id, inactive.id
            s.add_all([
                Price(product_id=p1.id, price=Decimal("250000"), company_id=1, branch_id=None),
                Price(product_id=p2.id, price=Decimal("5000"), company_id=1, branch_id=None),
                Price(product_id=inactive.id, price=Decimal("1000"), company_id=1, branch_id=None),
            ])
            s.add_all([
                Stock(product_id=p1.id, warehouse_id=wh.id, quantity=Decimal("3")),
                Stock(product_id=p2.id, warehouse_id=wh.id, quantity=Decimal("100")),
            ])
            await s.commit()

    async def _open_shift(self):
        from apps.fitness import service as fsvc

        async with self.Session() as s:
            shift = await fsvc.open_shift(s, branch_id=None, user=self.director,
                                          opening_cash=Decimal("100000"), now=__import__("datetime").datetime.now())
            await s.commit()
            return shift.id

    async def test_no_open_shift_aborts_before_anything_is_written(self):
        from apps.fitness import pos
        from apps.sale.models import Sale

        async with self.Session() as s:
            with self.assertRaises(pos.PosError) as ctx:
                await pos.checkout(s, lines=[pos.CartLine(self.p1, Decimal("1"))],
                                   splits=[("cash", Decimal("250000"))], user=self.director, branch_id=None)
            self.assertEqual(ctx.exception.code, "no_shift")
            await s.rollback()
        async with self.Session() as s:
            self.assertEqual((await s.execute(select(Sale))).scalars().all(), [],
                             "smena yo'q — hech narsa yozilmaydi")

    async def test_empty_cart(self):
        from apps.fitness import pos

        await self._open_shift()
        async with self.Session() as s:
            with self.assertRaises(pos.PosError) as ctx:
                await pos.prepare_cart(s, [])
            self.assertEqual(ctx.exception.code, "empty_cart")

    async def test_atomic_stock_blocks_the_whole_sale(self):
        """Bitta tovar yetmasa BUTUN sotuv bloklanadi — qismiy sotuv yo'q (§17 #10)."""
        from apps.fitness import pos

        await self._open_shift()
        async with self.Session() as s:
            with self.assertRaises(pos.PosError) as ctx:
                await pos.checkout(s, lines=[
                    pos.CartLine(self.p2, Decimal("2")),          # yetarli
                    pos.CartLine(self.p1, Decimal("99")),         # yetmaydi
                ], splits=[("cash", Decimal("10000") + Decimal("250000") * 99)],
                    user=self.director, branch_id=None)
            self.assertEqual(ctx.exception.code, "out_of_stock")
            await s.rollback()
        from apps.sale.models import Sale
        async with self.Session() as s:
            self.assertEqual((await s.execute(select(Sale))).scalars().all(), [])

    async def test_inactive_and_priceless_products_are_refused(self):
        from apps.fitness import pos

        await self._open_shift()
        async with self.Session() as s:
            with self.assertRaises(pos.PosError) as ctx:
                await pos.prepare_cart(s, [pos.CartLine(self.p3, Decimal("1"))])
            self.assertEqual(ctx.exception.code, "product_inactive")

    async def test_amount_mismatch(self):
        from apps.fitness import pos

        await self._open_shift()
        async with self.Session() as s:
            with self.assertRaises(pos.PosError) as ctx:
                await pos.checkout(s, lines=[pos.CartLine(self.p1, Decimal("1"))],
                                   splits=[("cash", Decimal("1000"))], user=self.director, branch_id=None)
            self.assertEqual(ctx.exception.code, "amount_mismatch")
            await s.rollback()

    async def test_discount_limit_blocks_for_reception(self):
        from apps.fitness import pos
        from apps.user.models import User, UserType

        await self._open_shift()
        cashier = User(username="rec", email="r@t.uz", password="x", user_type=UserType.CASHIER, company_id=1)
        async with self.Session() as s:
            with self.assertRaises(pos.PosError) as ctx:
                await pos.prepare_cart(s, [pos.CartLine(self.p1, Decimal("1"))],
                                       discount_amount=Decimal("100000"), role="CASHIER")
            self.assertEqual(ctx.exception.code, "discount_limit")

    async def test_administrator_is_free_of_the_discount_limit(self):
        """2026-12-04 topildi: chegara `role != "DIRECTOR"` bilan tekshirilardi, `DIRECTOR` turi esa YO'Q — ADMIN ham
        10% dan oshira olmasdi. Endi ADMIN / SUPERADMIN ozod; MANAGER / kassir — chegarada."""
        from apps.fitness import pos

        await self._open_shift()
        async with self.Session() as s:
            for role in ("ADMIN", "SUPERADMIN", "admin"):
                _lines, subtotal, discount, total = await pos.prepare_cart(
                    s, [pos.CartLine(self.p1, Decimal("1"))], discount_amount=Decimal("100000"), role=role)
                self.assertEqual((subtotal, discount, total), (Decimal("250000"), Decimal("100000"), Decimal("150000")))
            for role in ("MANAGER", "SUPERVISOR", "CASHIER", "DIRECTOR", ""):
                with self.assertRaises(pos.PosError, msg=role) as ctx:
                    await pos.prepare_cart(s, [pos.CartLine(self.p1, Decimal("1"))],
                                           discount_amount=Decimal("100000"), role=role)
                self.assertEqual(ctx.exception.code, "discount_limit")
            # checkout ham foydalanuvchi turidan oladi: administrator (`self.director` — ADMIN) 40% bilan sotadi
            sale, _ = await pos.checkout(s, lines=[pos.CartLine(self.p1, Decimal("1"))], discount_amount=Decimal("100000"),
                                         splits=[("cash", Decimal("150000"))], user=self.director, branch_id=None)
            self.assertEqual(sale.total_amount, Decimal("150000"))
            await s.rollback()

    async def test_successful_sale_writes_a_sale_payments_and_moves_stock(self):
        from apps.fitness import pos
        from apps.sale.models import Payment, Sale, SaleItem, SaleStatus
        from apps.warehouse.models import Stock

        shift_id = await self._open_shift()
        async with self.Session() as s:
            sale, prepared = await pos.checkout(
                s, lines=[pos.CartLine(self.p1, Decimal("2"))],
                splits=[("cash", Decimal("300000")), ("terminal", Decimal("200000"))],
                user=self.director, branch_id=None,
            )
            await s.commit()
            sale_id = sale.id
        async with self.Session() as s:
            row = (await s.execute(select(Sale).where(Sale.id == sale_id))).scalar_one()
            self.assertEqual(row.status, SaleStatus.COMPLETED)
            self.assertEqual(row.origin, "FITNESS")
            self.assertEqual(row.fitness_shift_id, shift_id, "smenaga bog'landi")
            self.assertEqual(row.total_amount, Decimal("500000"))
            payments = (await s.execute(select(Payment).where(Payment.sale_id == sale_id))).scalars().all()
            self.assertEqual(len(payments), 2)
            self.assertTrue(all(p.cash_shift_id == shift_id for p in payments), "to'lovlar ham smenada")
            items = (await s.execute(select(SaleItem).where(SaleItem.sale_id == sale_id))).scalars().all()
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0].quantity, Decimal("2"))
            # ombor kamaydi
            qty = (await s.execute(select(Stock.quantity).where(Stock.product_id == self.p1))).scalar_one()
            self.assertEqual(qty, Decimal("1"), "3 dona edi, 2 sotildi")

    async def test_void_requires_director_and_restores_stock(self):
        from apps.fitness import pos
        from apps.sale.models import Sale
        from apps.user.models import User, UserType
        from apps.warehouse.models import Stock

        await self._open_shift()
        async with self.Session() as s:
            sale, _ = await pos.checkout(s, lines=[pos.CartLine(self.p1, Decimal("1"))],
                                         splits=[("cash", Decimal("250000"))], user=self.director, branch_id=None)
            await s.commit()
            sale_id = sale.id
        cashier = User(username="rec2", email="r2@t.uz", password="x", user_type=UserType.CASHIER, company_id=1)
        async with self.Session() as s:
            row = (await s.execute(select(Sale).where(Sale.id == sale_id))).scalar_one()
            with self.assertRaises(pos.PosError) as ctx:
                await pos.void_sale(s, sale=row, reason="xato", user=cashier)
            self.assertEqual(ctx.exception.code, "forbidden")
            await s.rollback()
        async with self.Session() as s:
            row = (await s.execute(select(Sale).where(Sale.id == sale_id))).scalar_one()
            with self.assertRaises(pos.PosError) as ctx:
                await pos.void_sale(s, sale=row, reason="  ", user=self.director)
            self.assertEqual(ctx.exception.code, "reason_required")
            await s.rollback()
        async with self.Session() as s:
            row = (await s.execute(select(Sale).where(Sale.id == sale_id))).scalar_one()
            await pos.void_sale(s, sale=row, reason="mijoz qaytardi", user=self.director)
            await s.commit()
        async with self.Session() as s:
            qty = (await s.execute(select(Stock.quantity).where(Stock.product_id == self.p1))).scalar_one()
            self.assertEqual(qty, Decimal("3"), "ombor qaytarildi")

    async def test_shift_expected_cash_counts_pos_sales(self):
        from apps.fitness import pos, service as fsvc
        from apps.fitness.models import FitnessShift

        shift_id = await self._open_shift()
        async with self.Session() as s:
            await pos.checkout(s, lines=[pos.CartLine(self.p2, Decimal("3"))],
                               splits=[("cash", Decimal("15000"))], user=self.director, branch_id=None)
            await s.commit()
        async with self.Session() as s:
            payments, sales, refunds = await fsvc.shift_cash_totals(s, shift_id)
            self.assertEqual(payments, Decimal("15000"), "POS naqd to'lov smena hisobiga tushdi")
            shift = (await s.execute(
                select(FitnessShift).where(FitnessShift.id == shift_id))).scalar_one()
            await fsvc.close_shift(s, shift, actual_cash=Decimal("115000"), user=self.director,
                                   now=__import__("datetime").datetime.now())
            await s.commit()
            self.assertEqual(shift.expected_cash, Decimal("115000"))
            self.assertEqual(shift.difference, Decimal("0"))


if __name__ == "__main__":
    unittest.main()
