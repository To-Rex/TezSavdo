"""Fitnes tariflarini o'chirish (egasining talabi 2026-12-04) — real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \\
        uv run python -m unittest tests.test_fitness_tariff_delete -v

Qoidalar: administrator o'chirsa tarif nofaol va ro'yxatda KO'RINMAYDI (sotilgan abonementlar va tarix saqlanadi);
SUPERADMIN o'chirilganlarni ko'radi, tiklaydi yoki bazadan BUTUNLAY o'chiradi — faqat shu tarif bilan abonement
sotilmagan bo'lsa (a'zolar tarixi va ruxsat vaqti tarifga tayanadi); a'zo ilovasidan kelgan so'rovlar birga o'chadi.
"""
import os
import unittest
import uuid
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from starlette.requests import Request

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


def req(query=""):
    return Request({"type": "http", "method": "GET", "path": "/retail-admin/fitness/tariffs", "headers": [],
                    "query_string": query.encode(), "scheme": "http", "server": ("t", 80)})


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class TariffDeleteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
                                           "PYTHON_DOTENV_DISABLED": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401

        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.db = f"test_fittar_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{self.db}"'))
        db_url = self.url.set(database=self.db).render_as_string(hide_password=False)
        await tenancy.migrate_database(db_url)
        self.eng = create_async_engine(db_url, poolclass=None)
        self.Session = async_sessionmaker(self.eng, expire_on_commit=False)
        from apps.company.models import Company
        from apps.customer.models import Customer
        from apps.fitness.models import FitnessSetting, FitnessSubscription, FitnessTariff, FitnessTariffRequest
        from apps.user.models import User, UserType

        async with self.Session() as s:
            s.add(Company(id=1, name="Fit"))
            s.add(FitnessSetting(values={}))
            self.adm = User(username="dir", email="d@t.uz", password="x", user_type=UserType.ADMIN, company_id=1)
            self.reception = User(username="rec", email="r@t.uz", password="x", user_type=UserType.CASHIER, company_id=1)
            s.add_all([self.adm, self.reception])
            self.unused = FitnessTariff(name="Sinov tarifi", type="DAYS", duration_days=30, price=Decimal("1000"))
            self.sold = FitnessTariff(name="Zal Premium XL", type="DAYS", duration_days=30, price=Decimal("500000"))
            s.add_all([self.unused, self.sold])
            c = Customer(name="Ali", company_id=1)
            s.add(c)
            await s.flush()
            s.add(FitnessSubscription(customer_id=c.id, tariff_id=self.sold.id, tariff_name="Zal Premium XL",
                                      price_snapshot=Decimal("500000"), total_price=Decimal("500000"),
                                      paid_amount=Decimal("500000"), start_date=date.today(),
                                      end_date=date.today() + timedelta(days=30)))
            s.add(FitnessTariffRequest(customer_id=c.id, customer_name="Ali", tariff_id=self.unused.id,
                                       tariff_name="Sinov tarifi"))
            await s.commit()
        # markaziy SUPERADMIN (kompaniyasiz)
        self.root = User(id=900, username="root", email="r@c.uz", password="x", user_type=UserType.SUPERADMIN)
        tenancy.set_current_tenant(1)

    async def asyncTearDown(self):
        await self.eng.dispose()
        await self.tenancy.dispose_all()
        async with self.admin.connect() as conn:
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{self.db}" WITH (FORCE)'))
        await self.admin.dispose()

    async def call(self, fn, tariff_id, user):
        async with self.Session() as s:
            return await fn(tariff_id, user=user, session=s)

    async def page(self, user, query=""):
        from apps.retail_admin import fitness_pages as pages

        async with self.Session() as s:
            resp = await pages.tariffs_list(req(query), include_inactive=1 if "include_inactive" in query else 0,
                                            deleted=1 if "deleted" in query else 0, user=user, session=s)
        return resp.body.decode()

    async def tariff(self, tid):
        from apps.fitness.models import FitnessTariff

        async with self.Session() as s:
            return (await s.execute(select(FitnessTariff).where(FitnessTariff.id == tid))).scalar_one_or_none()

    async def test_admin_delete_hides_and_deactivates(self):
        from apps.retail_admin import fitness_pages as pages

        r = await self.call(pages.tariff_delete, self.sold.id, self.adm)
        self.assertIn("msg=", r.headers["location"])
        t = await self.tariff(self.sold.id)
        self.assertFalse(t.is_active)
        self.assertIsNotNone(t.deleted_at)
        # ro'yxatda ko'rinmaydi — «nofaollarni ham ko'rsatish» bilan ham
        self.assertNotIn("Zal Premium XL", await self.page(self.adm, "include_inactive=1"))
        self.assertNotIn("deleted=1", await self.page(self.adm))           # administrator o'chirilganlarni ko'rmaydi
        self.assertNotIn("Zal Premium XL", await self.page(self.adm, "deleted=1"))  # `?deleted=1` ham ochilmaydi
        # o'chirilgan tarifni «Yoqish» bilan qaytarib bo'lmaydi
        r = await self.call(pages.tariff_toggle, self.sold.id, self.adm)
        self.assertIn("err=", r.headers["location"])
        self.assertFalse((await self.tariff(self.sold.id)).is_active)
        # sotilgan abonement joyida
        from apps.fitness.models import FitnessSubscription
        async with self.Session() as s:
            self.assertEqual(len((await s.execute(select(FitnessSubscription))).scalars().all()), 1)

    async def test_reception_cannot_delete_and_admin_cannot_purge(self):
        from apps.retail_admin import fitness_pages as pages

        r = await self.call(pages.tariff_delete, self.unused.id, self.reception)
        self.assertIn("err=", r.headers["location"])
        r = await self.call(pages.tariff_purge, self.unused.id, self.adm)
        self.assertIn("err=", r.headers["location"])
        r = await self.call(pages.tariff_restore, self.unused.id, self.adm)
        self.assertIn("err=", r.headers["location"])
        self.assertIsNotNone(await self.tariff(self.unused.id))

    async def test_superadmin_sees_restores_and_purges(self):
        from apps.fitness.models import FitnessTariffRequest
        from apps.retail_admin import fitness_pages as pages

        await self.call(pages.tariff_delete, self.unused.id, self.adm)
        await self.call(pages.tariff_delete, self.sold.id, self.adm)
        listing = await self.page(self.root, "deleted=1")
        self.assertIn("Sinov tarifi", listing)
        self.assertIn("Bazadan o‘chirish", listing)
        self.assertIn("O‘chirilganlar (2)", await self.page(self.root))
        # tiklash — nofaol holda qaytadi
        await self.call(pages.tariff_restore, self.unused.id, self.root)
        t = await self.tariff(self.unused.id)
        self.assertIsNone(t.deleted_at)
        self.assertFalse(t.is_active)
        # sotilgan tarif bazadan o'chmaydi — sababi aytiladi
        r = await self.call(pages.tariff_purge, self.sold.id, self.root)
        self.assertIn("err=", r.headers["location"])
        self.assertIsNotNone(await self.tariff(self.sold.id))
        # sotilmagani — butunlay, so'rovi bilan birga
        r = await self.call(pages.tariff_purge, self.unused.id, self.root)
        self.assertIn("msg=", r.headers["location"])
        self.assertIsNone(await self.tariff(self.unused.id))
        async with self.Session() as s:
            self.assertEqual((await s.execute(select(FitnessTariffRequest))).scalars().all(), [])


if __name__ == "__main__":
    unittest.main()
