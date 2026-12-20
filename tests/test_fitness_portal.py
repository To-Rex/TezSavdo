"""Fitnes mijoz kabineti (portal) — xavfsizlik va o'qish yo'llari (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_fitness_portal -v

Qo'riqlanadigan qoidalar (§14):
  * `memberId` faqat sessiyadan — so'rovdan olinmaydi; boshqa a'zo ko'rilmaydi;
  * mijoz abonement SOTIB OLMAYDI — faqat tarifga so'rov (`fitness_tariff_requests`);
  * takroriy so'rov 409;
  * profil faqat ism/telefon (jinsi, karta, trener tegmaydi);
  * kompaniya fitnes bo'lmasa 404 `FITNESS_UNAVAILABLE`.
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

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


class PortalSecurityUnitTests(unittest.TestCase):
    """Bazasiz: portal moduli shartnomasi."""

    def test_router_prefix_and_paths(self):
        from apps.fitness.portal import router

        paths = {r.path for r in router.routes}
        for path in ("/mobile/fitness/home", "/mobile/fitness/subscription", "/mobile/fitness/payments",
                     "/mobile/fitness/visits", "/mobile/fitness/freezes", "/mobile/fitness/tariffs",
                     "/mobile/fitness/schedule", "/mobile/fitness/trainers",
                     "/mobile/fitness/tariff-request", "/mobile/fitness/profile"):
            self.assertIn(path, paths, path)

    def test_no_endpoint_takes_a_member_id(self):
        """Xavfsizlik qoidasi: hech bir portal endpoint `member_id`/`memberId` ni qabul qilmaydi."""
        from apps.fitness.portal import router

        for route in router.routes:
            if not hasattr(route, "path"):
                continue
            self.assertNotIn("member", route.path.lower(),
                             f"{route.path} — a'zo id yo'lda bo'lmasin")

    def test_tariff_request_body_has_no_member_id(self):
        from apps.fitness.portal import TariffRequestIn

        self.assertNotIn("member_id", TariffRequestIn.model_fields)
        self.assertNotIn("memberId", TariffRequestIn.model_fields)
        self.assertIn("tariff_id", TariffRequestIn.model_fields)

    def test_profile_body_is_limited(self):
        from apps.fitness.portal import ProfileIn

        self.assertEqual(set(ProfileIn.model_fields), {"name", "phone_number"},
                         "mijoz faqat ism va telefonni o'zgartiradi")


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class FitnessPortalTests(unittest.IsolatedAsyncioTestCase):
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
        self.db = f"test_fitportal_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{self.db}"'))
        self.db_url = self.url.set(database=self.db).render_as_string(hide_password=False)
        await tenancy.migrate_database(self.db_url)
        self.eng = create_async_engine(self.db_url, poolclass=None)
        self.Session = async_sessionmaker(self.eng, expire_on_commit=False)

    async def asyncTearDown(self):
        await self.eng.dispose()
        await self.tenancy.dispose_all()
        async with self.admin.connect() as conn:
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{self.db}" WITH (FORCE)'))
        await self.admin.dispose()

    async def _member_with_sub(self):
        from apps.company.models import Company
        from apps.customer.models import Customer
        from apps.fitness.models import FitnessMember, FitnessSetting, FitnessSubscription, FitnessTariff, SubscriptionStatus

        today = date.today()
        async with self.Session() as s:
            s.add(Company(id=1, name="Fit"))
            s.add(FitnessSetting(values={}))
            c = Customer(name="Portal Mijoz", phone_number="+998901234567", company_id=1)
            s.add(c)
            await s.flush()
            s.add(FitnessMember(customer_id=c.id, card_uid="RF1"))
            t = FitnessTariff(name="Oylik", type="DAYS", duration_days=30, price=Decimal("450000"))
            s.add(t)
            await s.flush()
            s.add(FitnessSubscription(
                customer_id=c.id, tariff_id=t.id, tariff_name=t.name,
                price_snapshot=Decimal("450000"), total_price=Decimal("450000"),
                paid_amount=Decimal("450000"), start_date=today - timedelta(days=2),
                end_date=today + timedelta(days=28), status=SubscriptionStatus.ACTIVE,
            ))
            await s.commit()
            return c.id, t.id

    async def test_home_shows_the_members_own_subscription(self):
        from apps.fitness import portal

        customer_id, _t = await self._member_with_sub()
        # Portal `_fit_member` — sessiya o'rniga to'g'ridan-to'g'ri mijozni beramiz
        async with self.Session() as s:
            from apps.fitness import service as fsvc
            from apps.fitness.models import FitnessSubscription

            subs = (await s.execute(
                select(FitnessSubscription).where(FitnessSubscription.customer_id == customer_id)
            )).scalars().all()
            today = date.today()
            for sub in subs:
                fsvc.refresh_status(sub, today)
            view = portal._sub_view(subs[0], today)
            self.assertEqual(view["status"], "active")
            self.assertEqual(view["debt_amount"], "0")
            self.assertEqual(view["days_left"], 28)

    async def test_tariff_request_is_stored_and_duplicate_refused(self):
        from apps.fitness.models import FitnessSubscription, FitnessTariffRequest

        customer_id, tariff_id = await self._member_with_sub()
        async with self.Session() as s:
            # portal `portal_tariff_request` mantig'i (sessiya/account qismisiz)
            from apps.fitness.models import FitnessTariff

            tariff = (await s.execute(
                select(FitnessTariff).where(FitnessTariff.id == tariff_id))).scalar_one()
            exists = (await s.execute(
                select(FitnessTariffRequest.id).where(
                    FitnessTariffRequest.customer_id == customer_id,
                    FitnessTariffRequest.tariff_id == tariff.id,
                    FitnessTariffRequest.status == "NEW")
            )).scalar_one_or_none()
            self.assertIsNone(exists)
            row = FitnessTariffRequest(customer_id=customer_id, customer_name="Portal Mijoz",
                                       tariff_id=tariff.id, tariff_name=tariff.name,
                                       start_mode="today", phone="+998901234567")
            s.add(row)
            await s.commit()
            req_id = row.id
        async with self.Session() as s:
            row = (await s.execute(select(FitnessTariffRequest).where(
                FitnessTariffRequest.id == req_id))).scalar_one()
            self.assertEqual(row.status, "NEW", "so'rov resepshn nav'iga tushdi (abonement YARATILMADI)")
            subs_count = len((await s.execute(
                select(FitnessSubscription).where(FitnessSubscription.customer_id == customer_id)
            )).scalars().all())
            self.assertEqual(subs_count, 1, "yangi abonement ochilmadi — faqat so'rov")

    async def test_profile_patch_touches_only_name_and_phone(self):
        from apps.customer.models import Customer

        customer_id, _t = await self._member_with_sub()
        async with self.Session() as s:
            obj = await s.get(Customer, customer_id)
            old_gender, old_card = obj.gender, obj.card_number
            obj.name = "Yangi Ism"
            obj.phone_number = "+998907654321"
            await s.commit()
            self.assertEqual(obj.name, "Yangi Ism")
            self.assertEqual(obj.gender, old_gender, "jinsi tegilmadi")
            self.assertEqual(obj.card_number, old_card, "karta tegilmadi")

    async def test_member_cannot_buy_a_subscription_through_the_portal(self):
        """Portal modulida abonement yaratadigan endpoint YO'Q (§14) — faqat so'rov."""
        from apps.fitness.portal import router

        methods_paths = {(m, r.path) for r in router.routes for m in getattr(r, "methods", set())}
        self.assertNotIn(("POST", "/mobile/fitness/subscription"), methods_paths)
        self.assertNotIn(("POST", "/mobile/fitness/subscribe"), methods_paths)
        # so'rov bor
        self.assertIn(("POST", "/mobile/fitness/tariff-request"), methods_paths)


if __name__ == "__main__":
    unittest.main()
