"""Kirish faktlarini oldindan yuklash (`fsvc.FactsSource`) — «Rasmi bor, lekin terminalda yo'q» ro'yxati (2026-12-04).

Ro'yxat avval a'zo boshiga ~9 so'rov yuborardi (60 a'zoga ~550). Endi faktlar bir martada yuklanadi. Qoida BITTA
(Q2) — shu sabab asosiy tekshiruv: har xil holatdagi a'zolar uchun oldindan yuklangan manba bilan chiqqan natija
oddiy (a'zo boshiga so'rov) yo'l bilan AYNAN bir xil; so'rovlar soni a'zolar soniga bog'liq emas.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \\
        uv run python -m unittest tests.test_fitness_facts_source -v
"""
import os
import unittest
import uuid
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from unittest.mock import patch

from sqlalchemy import event, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")
TODAY = date.today()
NOW = datetime.now()


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class FactsSourceTests(unittest.IsolatedAsyncioTestCase):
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
        self.db = f"test_fitfacts_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{self.db}"'))
        self.db_url = self.url.set(database=self.db).render_as_string(hide_password=False)
        await tenancy.migrate_database(self.db_url)
        self.eng = create_async_engine(self.db_url, poolclass=None)
        self.Session = async_sessionmaker(self.eng, expire_on_commit=False)
        self.queries = 0
        event.listen(self.eng.sync_engine, "before_cursor_execute", self._count)
        await self._seed()

    def _count(self, *_args):
        self.queries += 1

    async def asyncTearDown(self):
        await self.eng.dispose()
        await self.tenancy.dispose_all()
        async with self.admin.connect() as conn:
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{self.db}" WITH (FORCE)'))
        await self.admin.dispose()

    async def _seed(self):
        """Har xil holatdagi a'zolar — kirish qoidasining deyarli hamma tarmog'i."""
        from apps.company.models import Company
        from apps.customer.models import Customer
        from apps.fitness.models import (FitnessFreeze, FitnessMember, FitnessSetting, FitnessSubscription,
                                         FitnessTariff, FitnessVisit, SubscriptionStatus, VisitResult)

        self.ids = {}
        async with self.Session() as s:
            s.add(Company(id=1, name="Fit"))
            s.add(FitnessSetting(values={"face_enabled": True}))
            day = FitnessTariff(name="Oylik", type="DAYS", duration_days=30, price=Decimal("500000"), is_active=True)
            visits = FitnessTariff(name="8 tashrif", type="VISITS", visits_limit=8, price=Decimal("300000"),
                                   is_active=True)
            late = FitnessTariff(name="Kechki", type="DAYS", duration_days=30, price=Decimal("300000"), is_active=True,
                                 allowed_from=time(0, 0), allowed_to=time(0, 1))
            s.add_all([day, visits, late])
            await s.flush()

            async def member(key, *, balance="0", blocked=False, photo=True):
                c = Customer(name=f"A'zo {key}", company_id=1, balance=Decimal(balance))
                s.add(c)
                await s.flush()
                s.add(FitnessMember(customer_id=c.id, is_blocked=blocked,
                                    photo_key=f"fitness/1/{c.id}/face-v{c.id}.jpg" if photo else None,
                                    face_consent_at=NOW if photo else None))
                self.ids[key] = c.id
                return c.id

            def sub(cid, tariff, *, start=TODAY - timedelta(days=5), end=TODAY + timedelta(days=25),
                    status=SubscriptionStatus.ACTIVE, visits_left=None, total="500000", paid="500000", **kw):
                row = FitnessSubscription(customer_id=cid, tariff_id=tariff.id, tariff_name=tariff.name,
                                          price_snapshot=Decimal(total), total_price=Decimal(total),
                                          paid_amount=Decimal(paid), start_date=start, end_date=end,
                                          visits_total=visits_left, visits_left=visits_left, status=status, **kw)
                s.add(row)
                return row

            await member("no_sub")
            sub(await member("ok"), day)
            sub(await member("expired_stale"), day, start=TODAY - timedelta(days=60), end=TODAY - timedelta(days=30))
            frozen = sub(await member("frozen"), day, status=SubscriptionStatus.FROZEN)
            thawed = sub(await member("freeze_over"), day, status=SubscriptionStatus.FROZEN)
            sub(await member("first_visit"), day, start=None, end=None, status=SubscriptionStatus.PENDING)
            sub(await member("future"), day, start=TODAY + timedelta(days=3), end=TODAY + timedelta(days=33))
            sub(await member("debt", balance="-500000"), day, paid="0")
            sub(await member("blocked", blocked=True), day)
            sub(await member("time_window"), late)
            sub(await member("used_up"), visits, end=None, visits_left=0)
            sub(await member("cancelled"), day, status=SubscriptionStatus.CANCELLED)
            await member("no_photo", photo=False)
            many = await member("many_subs")
            for n in range(12):                       # oyna 10 ta — eng yangisi tanlanadi
                sub(many, day, start=TODAY - timedelta(days=400 - n * 30), end=TODAY - timedelta(days=370 - n * 30),
                    created_at=NOW - timedelta(days=400 - n * 30))
            repeat = await member("repeat")
            sub(repeat, day)
            await s.flush()
            s.add_all([
                FitnessFreeze(subscription_id=frozen.id, start_date=TODAY - timedelta(days=1),
                              end_date=TODAY + timedelta(days=9), days=10, reason="safar"),
                FitnessFreeze(subscription_id=thawed.id, start_date=TODAY - timedelta(days=20),
                              end_date=TODAY - timedelta(days=10), days=10, reason="kasal"),
                FitnessVisit(customer_id=repeat, checked_in_at=NOW - timedelta(minutes=30), result=VisitResult.GREEN),
                FitnessVisit(customer_id=repeat, checked_in_at=NOW - timedelta(minutes=10), result=VisitResult.RED),
            ])
            await s.commit()

    async def _states(self, *, prefetch: bool):
        from apps.customer.models import Customer
        from apps.fitness import bridge_sync as bsync
        from apps.fitness import service as fsvc

        async with self.Session() as s:
            customers = (await s.execute(select(Customer).order_by(Customer.id))).scalars().all()
            rules = await fsvc.rules_for(s)
            source = None
            if prefetch:
                source = fsvc.FactsSource(s)
                await source.prefetch(list(customers))
            out = {}
            for c in customers:
                state, version = await bsync.compute_state(s, c, now=NOW, rules=rules, enabled=True, keep=30,
                                                           source=source)
                out[c.id] = (state.state, state.reason, state.valid_to, version)
            await s.rollback()
            return out

    async def test_prefetched_facts_give_exactly_the_same_decision(self):
        plain = await self._states(prefetch=False)
        batched = await self._states(prefetch=True)
        self.assertEqual(batched, plain)
        reasons = {key: plain[cid][1] for key, cid in self.ids.items()}
        # tarmoqlar haqiqatan har xil (test bir xil narsani solishtirmasin)
        self.assertGreaterEqual(len({r for r in reasons.values()}), 8, reasons)
        self.assertEqual(reasons["frozen"], "frozen")
        self.assertEqual(plain[self.ids["ok"]][0], "OPEN")
        self.assertEqual(plain[self.ids["freeze_over"]][0], "OPEN")      # tugagan muzlatish ochiladi

    async def test_not_on_terminal_list_costs_the_same_for_any_number_of_members(self):
        from apps.retail_admin import fitness_terminal_pages as pages

        async def run():
            async with self.Session() as s:
                self.queries = 0
                rows = await pages._not_on_terminal(s, enabled=True)
                used = self.queries
                await s.rollback()
            return rows, used

        rows, used = await run()
        self.assertGreater(len(rows), 10)
        self.assertLessEqual(used, 12, f"{used} ta so'rov ({len(rows)} a'zo)")
        # a'zolar ikki baravar ko'paysa ham so'rovlar soni o'zgarmaydi
        await self._seed_more(len(rows))
        rows2, used2 = await run()
        self.assertGreater(len(rows2), len(rows))
        self.assertEqual(used2, used)
        # har qatordagi sabab — bitta a'zo uchun alohida hisob bilan bir xil
        async with self.Session() as s:
            for row in rows2:
                single = await pages._diagnose(s, row["customer_id"], enabled=True)
                if single.get("state") != "OPEN":     # yopiqda `valid_to` = «hozir» — chaqiruvlar orasida siljiydi
                    single.pop("valid_to", None)
                self.assertEqual({k: row[k] for k in single}, single, row["name"])
            await s.rollback()

    async def _seed_more(self, count):
        from apps.customer.models import Customer
        from apps.fitness.models import FitnessMember

        async with self.Session() as s:
            for n in range(count):
                c = Customer(name=f"Yangi {n}", company_id=1)
                s.add(c)
                await s.flush()
                s.add(FitnessMember(customer_id=c.id, photo_key=f"fitness/1/{c.id}/face-n{n}.jpg",
                                    face_consent_at=NOW))
            await s.commit()


if __name__ == "__main__":
    unittest.main()
