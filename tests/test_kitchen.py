"""Oshxona: xona → stol → buyurtma → sotuv (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_kitchen.py' -v

Ssenariylar: stol xaritasi (FREE/BUSY), band stolga ikkinchi buyurtma 409, idempotent ochish, taom qo'shish
(course), oshxona navbati va holatlar, qatorni olib tashlash (hisob qayta hisoblanadi), ko'chirish, yopish →
oddiy sotuv (items, payments, mijoz qarzi), takroriy yopish (mavjud sotuv), to'lov nomuvofiqligi, bo'sh buyurtma,
bekor qilish, band stolni o'chirish; runtime kafolati jadvallarni oldin yaratsa ham migratsiya o'tadi.
"""
import os
import unittest
import uuid
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class KitchenTests(unittest.IsolatedAsyncioTestCase):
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
        self.db = f"test_kitchen_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{self.db}"'))
        self.db_url = self.url.set(database=self.db).render_as_string(hide_password=False)
        await tenancy.migrate_database(self.db_url)
        self.eng = create_async_engine(self.db_url, poolclass=None)
        self.Session = async_sessionmaker(self.eng, expire_on_commit=False)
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
            company = Company(name="Oshxona Test", business_type="KITCHEN")
            s.add(company)
            await s.flush()
            branch = Branch(name="Markaz", company_id=company.id, external_id="F-01")
            s.add(branch)
            await s.flush()
            cashbox = Cashbox(name="Naqd", external_id="K-01", branch_id=branch.id)
            lagmon = Product(name="Lag'mon", company_id=company.id, external_id="T-1")
            choy = Product(name="Choy", company_id=company.id, external_id="T-2")
            customer = Customer(name="Vali", external_id="C-1", company_id=company.id, balance=Decimal("0"))
            user = User(username="ofitsiant", email="o@test.uz", password="x", first_name="Ali", last_name="Valiyev",
                        user_type=UserType.CASHIER, company_id=company.id, branch_id=branch.id)
            s.add_all([cashbox, lagmon, choy, customer, user])
            await s.commit()
            self.company_id, self.branch_id, self.cashbox_id = company.id, branch.id, cashbox.id
            self.lagmon_id, self.choy_id, self.customer_id, self.user_id = lagmon.id, choy.id, customer.id, user.id

    # ---- yordamchilar ----
    def admin_user(self):
        from apps.user.models import UserType
        return SimpleNamespace(id=self.user_id, company_id=self.company_id, user_type=UserType.ADMIN, username="admin",
                               first_name="Admin", last_name=None, branch_id=None, is_main_cashier=False)

    def waiter(self, main_cashier=False):
        from apps.user.models import UserType
        return SimpleNamespace(id=self.user_id, company_id=self.company_id, user_type=UserType.CASHIER, username="ofitsiant",
                               first_name="Ali", last_name="Valiyev", branch_id=self.branch_id, is_main_cashier=main_cashier)

    async def layout(self, s):
        """Xona «Asosiy zal» (filial) + stollar 1, 2 → (hall, t1, t2)."""
        from apps.kitchen.routes import create_hall, create_table
        from apps.kitchen.schemas import HallCreate, TableCreate

        hall = await create_hall(HallCreate(name="Asosiy zal", branch_id=self.branch_id), s, self.admin_user())
        t1 = await create_table(TableCreate(hall_id=hall.id, name="1", seats=4), s, self.admin_user())
        t2 = await create_table(TableCreate(hall_id=hall.id, name="2", seats=2), s, self.admin_user())
        return hall, t1, t2

    async def map_(self, s, user=None, branch_id=None):
        from apps.kitchen.routes import table_map
        return await table_map(s, user or self.waiter(), branch_id=branch_id, include_inactive=False)

    def item(self, product_id, qty, price, **kw):
        from apps.kitchen.schemas import OrderItemCreate
        return OrderItemCreate(product_id=product_id, quantity=qty, price=price, **kw)

    async def open_(self, s, ext, table_id, items, user=None, **kw):
        from apps.kitchen.routes import open_order
        from apps.kitchen.schemas import OrderOpen
        return await open_order(OrderOpen(external_id=ext, table_id=table_id, items=items, **kw), s, user or self.waiter())

    @staticmethod
    def code(exc: HTTPException) -> str:
        from apps.base.errors import explain
        return explain(exc.detail, exc.status_code)[1]   # (o'zbekcha xabar, kod)

    # ---- ssenariylar ----
    async def test_map_open_busy_and_idempotent(self):
        async with self.Session() as s:
            hall, t1, t2 = await self.layout(s)
            m = await self.map_(s)
            self.assertEqual((m.tables_total, m.free_tables, m.busy_tables, m.open_orders), (2, 2, 0, 0))
            self.assertEqual([t.name for t in m.halls[0].tables], ["1", "2"])
            self.assertEqual(m.halls[0].branch_id, self.branch_id)

            o = await self.open_(s, "KO-1", t1.id, [self.item(self.lagmon_id, 2, 45000, note="achchiqsiz")], guests=2)
            self.assertEqual(o.status.value, "OPEN")
            self.assertEqual(o.total_amount, Decimal("90000"))
            self.assertEqual(o.branch_id, self.branch_id)          # stol xonasining filiali
            self.assertEqual(o.waiter_name, "Ali Valiyev")
            self.assertEqual(o.items[0].course, 1)
            self.assertEqual(o.items[0].product_name, "Lag'mon")

            m = await self.map_(s)
            busy = next(t for t in m.halls[0].tables if t.id == t1.id)
            self.assertEqual(busy.status, "BUSY")
            self.assertEqual(busy.open_order.total_amount, Decimal("90000"))
            self.assertEqual(busy.open_order.pending_items, 1)
            self.assertEqual((m.busy_tables, m.free_tables, m.open_total), (1, 1, Decimal("90000")))

            with self.assertRaises(HTTPException) as ctx:
                await self.open_(s, "KO-2", t1.id, [])
            self.assertEqual(ctx.exception.status_code, 409)
            self.assertEqual(self.code(ctx.exception), "KITCHEN_TABLE_BUSY")

            again = await self.open_(s, "KO-1", t2.id, [self.item(self.choy_id, 1, 5000)])
            self.assertEqual(again.id, o.id)                       # idempotent — ikkinchi stolga ochilmadi
            self.assertEqual(len(again.items), 1)
            self.assertEqual((await self.map_(s)).free_tables, 1)

    async def test_items_queue_status_remove_and_move(self):
        from apps.kitchen.routes import add_items, kitchen_queue, remove_item, update_item, move_order
        from apps.kitchen.schemas import OrderItemsAdd, OrderItemUpdate, OrderMove

        async with self.Session() as s:
            hall, t1, t2 = await self.layout(s)
            o = await self.open_(s, "KO-1", t1.id, [self.item(self.lagmon_id, 1, 45000)])
            o = await add_items(o.id, OrderItemsAdd(items=[self.item(self.choy_id, 2, 5000), self.item(self.lagmon_id, 1, 45000, discount=5000)]),
                                s, self.waiter())
            self.assertEqual([i.course for i in o.items], [1, 2, 2])
            self.assertEqual(o.items_total, Decimal("95000"))      # 45000 + 10000 + 40000
            self.assertEqual(o.total_amount, Decimal("95000"))

            q = await kitchen_queue(s, self.waiter(), branch_id=None, hall_id=None, statuses="NEW,COOKING,READY", limit=100)
            self.assertEqual(len(q), 3)
            self.assertEqual(q[0].table_name, "1")
            self.assertEqual(q[0].hall_name, "Asosiy zal")

            # Oshxona (oddiy hisob) taomni tayyorladi
            cook = SimpleNamespace(id=None, company_id=self.company_id, user_type=__import__("apps.user.models", fromlist=["UserType"]).UserType.USER,
                                   username="oshpaz", first_name=None, last_name=None, branch_id=None, is_main_cashier=False)
            o = await update_item(o.id, o.items[0].id, OrderItemUpdate(status="COOKING"), s, cook)
            o = await update_item(o.id, o.items[0].id, OrderItemUpdate(status="READY"), s, cook)
            self.assertEqual(o.items[0].status.value, "READY")
            self.assertIsNotNone(o.items[0].ready_at)
            with self.assertRaises(HTTPException) as ctx:          # oshpaz narx o'zgartira olmaydi
                await update_item(o.id, o.items[0].id, OrderItemUpdate(price=1), s, cook)
            self.assertEqual(ctx.exception.status_code, 403)
            q = await kitchen_queue(s, self.waiter(), branch_id=None, hall_id=None, statuses="NEW", limit=100)
            self.assertEqual(len(q), 2)

            # Tayyor taomni oddiy kassir olib tashlay olmaydi; NEW qatorni oladi
            with self.assertRaises(HTTPException) as ctx:
                await remove_item(o.id, o.items[0].id, s, self.waiter())
            self.assertEqual(ctx.exception.status_code, 403)
            o = await remove_item(o.id, o.items[1].id, s, self.waiter())   # choy 10 000 olib tashlandi
            self.assertEqual(o.items[1].status.value, "CANCELLED")
            self.assertEqual(o.total_amount, Decimal("85000"))
            o = await remove_item(o.id, o.items[0].id, s, self.waiter(main_cashier=True))  # asosiy kassir — tayyorini ham
            self.assertEqual(o.total_amount, Decimal("40000"))

            # Ko'chirish: 1 → 2; band stolga emas
            o = await move_order(o.id, OrderMove(table_id=t2.id), s, self.waiter())
            self.assertEqual(o.table_name, "2")
            m = await self.map_(s)
            self.assertEqual({t.name: t.status for t in m.halls[0].tables}, {"1": "FREE", "2": "BUSY"})
            o2 = await self.open_(s, "KO-9", t1.id, [])
            with self.assertRaises(HTTPException) as ctx:
                await move_order(o2.id, OrderMove(table_id=t2.id), s, self.waiter())
            self.assertEqual(ctx.exception.status_code, 409)

    async def test_close_creates_sale_and_is_idempotent(self):
        from apps.kitchen.routes import close_order
        from apps.kitchen.schemas import OrderClose
        from apps.sale.models import Payment, Sale, SaleItem

        async with self.Session() as s:
            hall, t1, t2 = await self.layout(s)
            o = await self.open_(s, "KO-1", t1.id, [self.item(self.lagmon_id, 2, 45000), self.item(self.choy_id, 2, 5000)])
            with self.assertRaises(HTTPException) as ctx:          # to'lov yetmaydi
                await close_order(o.id, OrderClose(payments=[{"payment_type": "CASH", "amount": 50000}]), s, self.waiter())
            self.assertEqual(self.code(ctx.exception), "KITCHEN_PAYMENTS_MISMATCH")
            with self.assertRaises(HTTPException) as ctx:          # mijozsiz, to'lovsiz
                await close_order(o.id, OrderClose(), s, self.waiter())
            self.assertEqual(self.code(ctx.exception), "KITCHEN_PAYMENTS_REQUIRED")

            r = await close_order(o.id, OrderClose(
                sale_external_id="S-100", cashbox_id=self.cashbox_id,
                payments=[{"payment_type": "CASH", "amount": 70000, "cashbox_id": self.cashbox_id},
                          {"payment_type": "CARD", "amount": 30000, "cashbox_id": self.cashbox_id}],
            ), s, self.waiter())
            self.assertTrue(r.created)
            self.assertEqual(r.sale_external_id, "S-100")
            self.assertEqual(r.total_amount, Decimal("100000"))
            self.assertEqual(r.order.status.value, "CLOSED")
            self.assertEqual(r.order.sale_id, r.sale_id)
            self.assertTrue(all(i.status.value == "SERVED" for i in r.order.items))

            sale = (await s.execute(select(Sale).where(Sale.id == r.sale_id))).scalar_one()
            self.assertEqual((sale.external_id, sale.total_amount, sale.branch_id, sale.cashier_id, sale.cashbox_id),
                             ("S-100", Decimal("100000"), self.branch_id, self.user_id, self.cashbox_id))
            items = (await s.execute(select(SaleItem).where(SaleItem.sale_id == sale.id).order_by(SaleItem.id))).scalars().all()
            self.assertEqual([(i.product_id, i.quantity, i.amount) for i in items],
                             [(self.lagmon_id, Decimal("2.000"), Decimal("90000")), (self.choy_id, Decimal("2.000"), Decimal("10000"))])
            pays = (await s.execute(select(Payment).where(Payment.sale_id == sale.id))).scalars().all()
            self.assertEqual(sorted((p.payment_type.value, p.amount) for p in pays), [("CARD", Decimal("30000")), ("CASH", Decimal("70000"))])
            queue = (await s.execute(text("SELECT count(*) FROM sync_queue WHERE entity_type = 'SALE' AND entity_id = :i"), {"i": sale.id})).scalar()
            self.assertEqual(int(queue), 1)                        # 1C navbatiga sotuv tushdi

            self.assertEqual((await self.map_(s)).busy_tables, 0)  # stol bo'shadi

            r2 = await close_order(o.id, OrderClose(payments=[{"payment_type": "CASH", "amount": 100000}]), s, self.waiter())
            self.assertFalse(r2.created)                           # takroriy — mavjud sotuv
            self.assertEqual(r2.sale_id, r.sale_id)
            n_sales = (await s.execute(text("SELECT count(*) FROM sales"))).scalar()
            self.assertEqual(int(n_sales), 1)

    async def test_close_on_debt_and_cancel_rules(self):
        from apps.customer.models import Customer
        from apps.kitchen.routes import cancel_order, close_order, delete_table
        from apps.kitchen.schemas import OrderCancel, OrderClose

        async with self.Session() as s:
            hall, t1, t2 = await self.layout(s)
            # Mijozli buyurtma, to'lovsiz yopish → butun summa qarz
            o = await self.open_(s, "KO-1", t1.id, [self.item(self.lagmon_id, 1, 45000)], customer_id=self.customer_id)
            r = await close_order(o.id, OrderClose(sale_external_id="S-D1", cashbox_id=self.cashbox_id), s, self.waiter())
            self.assertTrue(r.created)
            customer = (await s.execute(select(Customer).where(Customer.id == self.customer_id))).scalar_one()
            await s.refresh(customer)
            self.assertEqual(customer.balance, Decimal("-45000"))
            debt = (await s.execute(text("SELECT payment_type, amount FROM payments WHERE sale_id = :i"), {"i": r.sale_id})).all()
            self.assertEqual([(d[0], d[1]) for d in debt], [("DEBT", Decimal("45000"))])

            # Bo'sh buyurtmani yopib bo'lmaydi; bekor qilinadi
            o = await self.open_(s, "KO-2", t1.id, [])
            with self.assertRaises(HTTPException) as ctx:
                await close_order(o.id, OrderClose(payments=[]), s, self.waiter())
            self.assertEqual(self.code(ctx.exception), "KITCHEN_ORDER_EMPTY")
            o = await cancel_order(o.id, OrderCancel(reason="xato ochildi"), s, self.waiter())
            self.assertEqual(o.status.value, "CANCELLED")
            self.assertEqual((await self.map_(s)).busy_tables, 0)

            # Taomli buyurtmani oddiy kassir bekor qila olmaydi; asosiy kassir qiladi
            o = await self.open_(s, "KO-3", t2.id, [self.item(self.choy_id, 1, 5000)])
            with self.assertRaises(HTTPException) as ctx:
                await cancel_order(o.id, OrderCancel(reason="ketdi"), s, self.waiter())
            self.assertEqual(ctx.exception.status_code, 403)
            with self.assertRaises(HTTPException) as ctx:          # band stol o'chirilmaydi
                await delete_table(t2.id, s, self.admin_user())
            self.assertEqual(self.code(ctx.exception), "KITCHEN_TABLE_BUSY")
            o = await cancel_order(o.id, OrderCancel(reason="ketdi"), s, self.waiter(main_cashier=True))
            self.assertEqual(o.cancel_reason, "ketdi")
            with self.assertRaises(HTTPException) as ctx:          # yopilgan/bekorga taom qo'shilmaydi
                from apps.kitchen.routes import add_items
                from apps.kitchen.schemas import OrderItemsAdd
                await add_items(o.id, OrderItemsAdd(items=[self.item(self.choy_id, 1, 5000)]), s, self.waiter())
            self.assertEqual(self.code(ctx.exception), "KITCHEN_ORDER_NOT_OPEN")
            await delete_table(t2.id, s, self.admin_user())        # endi bo'sh — o'chadi
            self.assertEqual((await self.map_(s)).tables_total, 1)


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class KitchenRuntimeGuardTests(unittest.IsolatedAsyncioTestCase):
    """Runtime kafolati (`_runtime_tables`) oshxona jadvallarini migratsiyadan OLDIN yaratgan bo'lsa ham
    `ll6c2d3e4f5a` o'tadi (IF NOT EXISTS) va sxema head'da."""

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
        self.db = f"test_kitchen_rt_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{self.db}"'))
        self.db_url = self.url.set(database=self.db).render_as_string(hide_password=False)

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        async with self.admin.connect() as conn:
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{self.db}" WITH (FORCE)'))
        await self.admin.dispose()

    async def test_guard_then_migration(self):
        import asyncio
        from alembic import command

        await asyncio.to_thread(command.upgrade, self.tenancy._alembic_config_for(self.db_url), "kk5b1c2d3e4f")
        eng = create_async_engine(self.db_url, poolclass=None)
        try:
            self.assertTrue(await self.tenancy.ensure_runtime_columns(eng))
            async with eng.connect() as conn:
                tables = {r[0] for r in (await conn.execute(text(
                    "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"))).all()}
            self.assertTrue({"kitchen_halls", "kitchen_tables", "kitchen_orders", "kitchen_order_items"} <= tables)
        finally:
            await eng.dispose()
        await self.tenancy.migrate_database(self.db_url)
        eng = create_async_engine(self.db_url, poolclass=None)
        try:
            async with eng.connect() as conn:
                versions = {r[0] for r in (await conn.execute(text("SELECT version_num FROM alembic_version"))).all()}
                cols = {r[0] for r in (await conn.execute(text(
                    "SELECT column_name FROM information_schema.columns WHERE table_name = 'kitchen_orders'"))).all()}
        finally:
            await eng.dispose()
        self.assertEqual(versions, {self.tenancy.alembic_head()})   # hozirgi bosh migratsiya (keyingilar qo'shilsa ham)
        self.assertTrue({"external_id", "table_id", "status", "total_amount", "sale_id"} <= cols)


if __name__ == "__main__":
    unittest.main()
