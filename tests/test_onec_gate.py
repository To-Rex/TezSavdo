"""1C ayirboshlash bayrog'i (`companies.onec_enabled`) — egasining qarori 2026-12-04.

Muammo: `ONEC_SYNC_URL` butun server uchun BITTA, navbat esa har kompaniya bazasida.
Ya'ni manzil boshqa kompaniya uchun kiritilgan bo'lsa, 1C'siz kompaniyaning sotuvlari
ham o'sha manzilga ketardi. Manzil bo'sh bo'lsa esa navbat PENDING da to'planib borardi.

Yechim — bitta bayroq. O'chirilganda:

  * navbatga hech narsa yozilmaydi (navbat to'planmaydi);
  * worker bu kompaniya navbatini o'qimaydi (eski PENDING qatorlar ham ketmaydi);
  * 1C dan kelgan so'rovlar 403 `ONEC_DISABLED` bilan rad etiladi;
  * mijoz CRUD 1C ga bormaydi.

Standart — YOQILGAN: mavjud kompaniyalarda hech narsa o'zgarmaydi.
Fitnes kompaniyalari O'CHIQ tug'iladi (ular 1C ga ulanmagan).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_onec_gate -v
"""
import os
import unittest
import uuid
from unittest.mock import patch

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class OnecGateTests(unittest.IsolatedAsyncioTestCase):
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
        self.db = f"test_onec_{uuid.uuid4().hex[:10]}"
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

        async with self.Session() as s:
            s.add(Company(id=1, name="Do'kon"))
            await s.commit()

    async def _set(self, enabled: bool):
        from apps.company.models import Company

        async with self.Session() as s:
            c = (await s.execute(select(Company).where(Company.id == 1))).scalar_one()
            c.onec_enabled = enabled
            await s.commit()
        self.tenancy.set_current_tenant(1)

    # ------------------------------------------------------------------ standart

    async def test_default_is_enabled(self):
        """Yangi kompaniya (migratsiyadan keyin) — 1C YOQILGAN (mavjud xatti-harakat)."""
        from apps.company.models import Company

        async with self.Session() as s:
            value = (await s.execute(select(Company.onec_enabled).where(Company.id == 1))).scalar_one()
        self.assertTrue(value)

    async def test_gate_reads_the_flag(self):
        from apps.sync import gate

        self.tenancy.set_current_tenant(1)
        async with self.Session() as s:
            self.assertTrue(await gate.is_enabled(s, 1))
        await self._set(False)
        async with self.Session() as s:
            self.assertFalse(await gate.is_enabled(s, 1))

    # ------------------------------------------------------------------ navbat

    async def test_sale_is_not_queued_when_disabled(self):
        """1C o'chiq — sotuv navbatga yozilmaydi (navbat to'planmaydi)."""
        from apps.sale.models import Sale
        from apps.sale.schemas import PaymentCreate, SaleCreate, SaleItemCreate
        from apps.sale.services import create_sale_idempotent
        from apps.sync.models import SyncQueue

        await self._set(False)
        async with self.Session() as s:
            product, warehouse, cashbox = await self._shop(s)
            data = SaleCreate(
                external_id=f"T-{uuid.uuid4().hex[:8]}", items=[
                    SaleItemCreate(product_id=product, quantity=1, price="10000", amount="10000")],
                payments=[PaymentCreate(payment_type="CASH", amount="10000")],
                warehouse_id=warehouse, cashbox_id=cashbox, total_amount="10000",
            )
            await create_sale_idempotent(s, data, cashier_id=None, company_id=1)
            await s.commit()
        async with self.Session() as s:
            self.assertEqual(
                (await s.execute(select(SyncQueue).where(
                    SyncQueue.entity_type == "SALE"))).scalars().all(), [])

    async def test_sale_is_queued_when_enabled(self):
        """1C yoqilgan — sotuv navbatga yoziladi (avvalgidek)."""
        from apps.sale.schemas import PaymentCreate, SaleCreate, SaleItemCreate
        from apps.sale.services import create_sale_idempotent
        from apps.sync.models import SyncQueue

        await self._set(True)
        async with self.Session() as s:
            product, warehouse, cashbox = await self._shop(s)
            data = SaleCreate(
                external_id=f"T-{uuid.uuid4().hex[:8]}", items=[
                    SaleItemCreate(product_id=product, quantity=1, price="10000", amount="10000")],
                payments=[PaymentCreate(payment_type="CASH", amount="10000")],
                warehouse_id=warehouse, cashbox_id=cashbox, total_amount="10000",
            )
            await create_sale_idempotent(s, data, cashier_id=None, company_id=1)
            await s.commit()
        async with self.Session() as s:
            rows = (await s.execute(select(SyncQueue).where(
                SyncQueue.entity_type == "SALE"))).scalars().all()
        self.assertEqual(len(rows), 1)

    async def _shop(self, s):
        from decimal import Decimal

        from apps.product.models import Product
        from apps.sale.models import Cashbox
        from apps.warehouse.models import Stock, Warehouse

        from apps.product.models import Price

        p = Product(name="Suv", cost_price=Decimal("5000"), is_active=True)
        s.add(p)
        await s.flush()
        s.add(Price(product_id=p.id, price=Decimal("10000")))
        await s.flush()
        w = Warehouse(name="Asosiy", company_id=1, is_main=True)
        s.add(w)
        await s.flush()
        s.add(Stock(product_id=p.id, warehouse_id=w.id, quantity=Decimal("100")))
        box = Cashbox(name="NAQD", is_active=True, type="CASH")
        s.add(box)
        await s.flush()
        return p.id, w.id, box.id

    # ------------------------------------------------------------------ kiruvchi

    async def test_inbound_rejected_when_disabled(self):
        """1C dan kelgan so'rov o'chirilgan kompaniyaga qabul qilinmaydi.

        Darvoza `blocked()` dan foydalanadi — BAZADAN o'qiydi (keshga tayanmaydi)."""
        from apps.sync import gate

        await self._set(False)
        async with self.Session() as s:
            self.assertTrue(await gate.blocked(s, 1))
            self.assertFalse(await gate.blocked(s, None))   # SUPERADMIN — cheklanmaydi
        await self._set(True)
        async with self.Session() as s:
            self.assertFalse(await gate.blocked(s, 1))

    # ------------------------------------------------------------------ kesh

    async def test_cached_flag_follows_tenant_cache(self):
        """Kesh qiymati o'zgarsa darvoza darhol shuni ko'radi (so'rovsiz)."""
        from config import tenancy
        from apps.sync import gate

        tenants = tenancy.cached_tenants()
        tenant = tenants.get(1)
        if tenant is None:
            self.skipTest("tenant keshi bo'sh")
        try:
            tenant.onec_enabled = False
            self.assertFalse(gate.cached_enabled(1))
            tenant.onec_enabled = True
            self.assertTrue(gate.cached_enabled(1))
        finally:
            tenant.onec_enabled = True


if __name__ == "__main__":
    unittest.main()
