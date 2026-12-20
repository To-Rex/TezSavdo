"""Partiya (FIFO) hisobi — `apps/warehouse/lots.py` (egasining qarori 2026-12-04).

Nega: ombor bitta raqam yuritadi, partiya yo'q — tannarx aniq emas, foyda hisoboti
aralashadi, qaysi partiyadan sotilgani bilinmaydi.

Qoidalar (yumshatma):

  * partiya FAQAT 1C o'chiq kompaniyada (`1C qoldiqni butun raqam bilan yuboradi`);
  * `stocks.quantity` — yig'indi bo'lib qoladi; partiyalar yig'indisi unga TENG;
  * sotuvda FIFO: eng eski `received_at` birinchi;
  * qaytarish `stock_lot_moves` izi bo'yicha AYNAN o'sha partiyaga qaytaradi;
  * minusga sotuv (kassa oflayn) — qolgani partiyasiz iz bilan, sotuv RAD ETILMAYDI.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_stock_lots -v
"""
import os
import unittest
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class StockLotTests(unittest.IsolatedAsyncioTestCase):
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
        self.db = f"test_lots_{uuid.uuid4().hex[:10]}"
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
        from apps.product.models import Product
        from apps.warehouse.models import Warehouse

        async with self.Session() as s:
            s.add(Company(id=1, name="Do'kon", onec_enabled=False))   # 1C o'chiq — partiya ishlaydi
            p = Product(name="Protein", cost_price=Decimal("50000"), is_active=True)
            s.add(p)
            await s.flush()
            w = Warehouse(name="Asosiy", company_id=1, is_main=True)
            s.add(w)
            await s.commit()
            self.pid, self.wid = p.id, w.id

    async def _income(self, qty, cost, when=None, doc="IN-1"):
        from apps.warehouse.services import apply_stock_change
        from apps.warehouse.models import MovementType

        async with self.Session() as s:
            await apply_stock_change(
                s, product_id=self.pid, warehouse_id=self.wid, delta=Decimal(str(qty)),
                movement_type=MovementType.INCOME, document_type="INCOME", document_id=doc,
            )
            # tannarxni partiyaga yozamiz (kirim yo'li keyin kiritiladi)
            from apps.warehouse.lot_models import StockLot
            lot = (await s.execute(select(StockLot).order_by(StockLot.id.desc()).limit(1))).scalar_one()
            lot.cost_price = Decimal(str(cost))
            if when:
                lot.received_at = when
            await s.commit()
            return lot.id

    async def _sale(self, qty, doc="S-1"):
        from apps.warehouse.models import MovementType
        from apps.warehouse.services import apply_stock_change

        async with self.Session() as s:
            await apply_stock_change(
                s, product_id=self.pid, warehouse_id=self.wid, delta=-Decimal(str(qty)),
                movement_type=MovementType.SALE, document_type="SALE", document_id=doc,
            )
            await s.commit()

    async def _qty(self):
        from apps.warehouse.models import Stock

        async with self.Session() as s:
            return (await s.execute(
                select(Stock.quantity).where(Stock.product_id == self.pid,
                                             Stock.warehouse_id == self.wid))).scalar_one()

    async def _lots_sum(self):
        from apps.warehouse import lots

        async with self.Session() as s:
            return await lots.lots_sum(s, self.pid, self.wid)

    # ------------------------------------------------------------------ kirim

    async def test_income_creates_a_lot(self):
        await self._income(10, 5000)
        self.assertEqual(await self._lots_sum(), Decimal("10"))
        self.assertEqual(await self._qty(), Decimal("10"))

    async def test_two_incomes_are_separate_lots(self):
        await self._income(10, 5000, when=datetime.now() - timedelta(days=10), doc="IN-1")
        await self._income(15, 7000, when=datetime.now(), doc="IN-2")
        self.assertEqual(await self._lots_sum(), Decimal("25"))

    # ------------------------------------------------------------------ FIFO

    async def test_sale_takes_the_oldest_lot_first(self):
        """FIFO: eng eski kirim birinchi yechiladi, tannarx o'shaniki."""
        from apps.warehouse.lot_models import StockLot

        old = await self._income(10, 5000, when=datetime.now() - timedelta(days=10), doc="IN-1")
        new = await self._income(15, 7000, when=datetime.now(), doc="IN-2")
        await self._sale(6)
        async with self.Session() as s:
            old_lot = (await s.execute(select(StockLot).where(StockLot.id == old))).scalar_one()
            new_lot = (await s.execute(select(StockLot).where(StockLot.id == new))).scalar_one()
        self.assertEqual(old_lot.quantity_left, Decimal("4"), "eskisidan 6 olindi")
        self.assertEqual(new_lot.quantity_left, Decimal("15"), "yangisiga tegilmadi")

    async def test_sale_spans_two_lots(self):
        """Bitta partiya yetmasa — keyingisidan davom etadi."""
        from apps.warehouse.lot_models import StockLot

        old = await self._income(10, 5000, when=datetime.now() - timedelta(days=10), doc="IN-1")
        new = await self._income(15, 7000, when=datetime.now(), doc="IN-2")
        await self._sale(14)
        async with self.Session() as s:
            old_lot = (await s.execute(select(StockLot).where(StockLot.id == old))).scalar_one()
            new_lot = (await s.execute(select(StockLot).where(StockLot.id == new))).scalar_one()
        self.assertEqual(old_lot.quantity_left, Decimal("0"))
        self.assertTrue(old_lot.is_closed)
        self.assertEqual(new_lot.quantity_left, Decimal("11"))

    async def test_lots_sum_always_matches_stock(self):
        """Eng muhim qoida: partiyalar yig'indisi `stocks.quantity` ga TENG."""
        await self._income(10, 5000, when=datetime.now() - timedelta(days=5), doc="IN-1")
        await self._income(20, 6000, when=datetime.now(), doc="IN-2")
        for qty in (3, 8, 12):
            await self._sale(qty, doc=f"S-{qty}")
            self.assertEqual(await self._lots_sum(), await self._qty(), f"{qty} sotuvdan keyin")

    # ------------------------------------------------------------------ qaytarish

    async def test_return_restores_the_same_lot(self):
        """Qaytarish — AYNAN o'sha partiyaga (iz bo'yicha), yangisiga emas."""
        from apps.warehouse.lot_models import StockLot
        from apps.warehouse.models import MovementType
        from apps.warehouse.services import apply_stock_change

        lot_id = await self._income(10, 5000)
        await self._sale(4, doc="S-1")
        async with self.Session() as s:
            await apply_stock_change(
                s, product_id=self.pid, warehouse_id=self.wid, delta=Decimal("4"),
                movement_type=MovementType.SALE_CANCEL, document_type="SALE_CANCEL",
                document_id="S-1",
            )
            await s.commit()
        async with self.Session() as s:
            lot = (await s.execute(select(StockLot).where(StockLot.id == lot_id))).scalar_one()
        self.assertEqual(lot.quantity_left, Decimal("10"), "eski partiyaga qaytdi")
        self.assertEqual(await self._lots_sum(), await self._qty())

    # ------------------------------------------------------------------ minus

    async def test_negative_sale_does_not_fail(self):
        """Kassa oflayn sotuvni rad etmaydi — partiya yetmasa ham sotuv o'tadi."""
        from apps.warehouse.lot_models import StockLotMove

        await self._income(2, 5000)
        await self._sale(5)          # 2 partiyada, 3 partiyasiz
        self.assertEqual(await self._qty(), Decimal("-3"))
        self.assertEqual(await self._lots_sum(), Decimal("0"), "partiya manfiyga tushmaydi")
        async with self.Session() as s:
            short = (await s.execute(select(StockLotMove).where(
                StockLotMove.lot_id.is_(None)))).scalars().all()
        self.assertTrue(short, "partiyasiz yechim izi qoladi")

    # ------------------------------------------------------------------ 1C

    async def test_no_lots_when_1c_enabled(self):
        """1C ulangan kompaniyada partiya yuritilmaydi (qoldiq 1C dan butun raqam)."""
        from apps.company.models import Company
        from apps.warehouse import lots
        from apps.warehouse.models import MovementType
        from apps.warehouse.services import apply_stock_change

        async with self.Session() as s:
            c = (await s.execute(select(Company).where(Company.id == 1))).scalar_one()
            c.onec_enabled = True
            await s.commit()
        async with self.Session() as s:
            self.assertFalse(await lots.enabled(s))
            await apply_stock_change(
                s, product_id=self.pid, warehouse_id=self.wid, delta=Decimal("10"),
                movement_type=MovementType.INCOME, document_type="INCOME", document_id="IN-1",
            )
            await s.commit()
        self.assertEqual(await self._lots_sum(), Decimal("0"))
        self.assertEqual(await self._qty(), Decimal("10"))


if __name__ == "__main__":
    unittest.main()
