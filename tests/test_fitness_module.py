"""Fitnes zal moduli — izolyatsiya va biznes oqimlari (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_fitness_module -v

Qo'riqlanadigan qoidalar (egasining talabi — magazin va oshxona 100% saqlansin):
  * `FITNESS` — uchinchi faoliyat turi; `business_context` uni taniydi;
  * fitnes sahifalari faqat FITNES kompaniyasida ochiladi (MARKET/KITCHEN — 404);
  * fitnes jadvallari har tenant bazasida yaratiladi (bo'sh turadi) — migratsiya o'tadi;
  * a'zo = mavjud `customers` (bitta mijoz bazasi), to'lov = mavjud `sales`/`payments`;
  * abonement sotuvi oddiy sotuv yaratadi (ombor/qarz/1C mavjud yo'li bilan).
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


class FitnessBusinessTypeTests(unittest.TestCase):
    """Bazasiz: faoliyat turi va darvoza."""

    def test_fitness_is_a_business_type(self):
        from apps.company.business import BUSINESS_TYPES, FITNESS, business_context, normalize

        self.assertEqual(FITNESS, "FITNESS")
        self.assertIn(FITNESS, BUSINESS_TYPES)
        self.assertEqual(normalize("fitness"), FITNESS)
        self.assertEqual(normalize("FITNESS"), FITNESS)

        class T:
            business_type = "FITNESS"

        biz = business_context(T())
        self.assertTrue(biz["is_fitness"])
        self.assertFalse(biz["is_kitchen"])
        self.assertEqual(biz["type"], "FITNESS")
        self.assertEqual(biz["sections"]["customers"], "A'zolar")

    def test_market_and_kitchen_unchanged(self):
        from apps.company.business import business_context

        class M:
            business_type = "RETAIL"

        class K:
            business_type = "KITCHEN"

        market, kitchen = business_context(M()), business_context(K())
        self.assertFalse(market["is_fitness"])
        self.assertFalse(kitchen["is_fitness"])
        self.assertTrue(kitchen["is_kitchen"], "oshxona o'zgarishsiz")
        self.assertEqual(market["sections"], {}, "magazin yorliqlari o'zgarmagan")
        self.assertEqual(market["t"]["customers"], "Mijozlar")
        self.assertEqual(kitchen["t"]["products"], "Taomlar (menyu)")

    def test_fitness_section_is_registered(self):
        from apps.retail_admin.di import ROLE_ACCESS, SECTIONS, SECTION_ALIASES

        self.assertIn("fitness", SECTIONS)
        self.assertEqual(SECTION_ALIASES.get("fitness", "fitness"), "fitness")
        self.assertEqual(ROLE_ACCESS["ADMIN"].get("fitness"), "rw")
        self.assertEqual(ROLE_ACCESS["MANAGER"].get("fitness"), "rw")
        self.assertEqual(ROLE_ACCESS["CASHIER"].get("fitness"), "ro")
        # magazin bo'limlari o'zgarmagan
        for s in ("products", "sales", "customers", "kitchen"):
            self.assertIn(s, SECTIONS)

    def test_runtime_tables_carry_fitness(self):
        from config.tenancy import RUNTIME_COLUMNS, _runtime_tables

        names = {n for n, _ in _runtime_tables()}
        for t in ("fitness_tariffs", "fitness_subscriptions", "fitness_visits", "fitness_shifts",
                  "fitness_approvals", "fitness_members", "fitness_settings"):
            self.assertIn(t, names, t)
        # yarim jadvalga qo'shilgan ustunlar
        cols = {(t, c) for t, c, _ in RUNTIME_COLUMNS}
        self.assertIn(("sales", "fitness_shift_id"), cols)
        self.assertIn(("payments", "cash_shift_id"), cols)

    def test_one_alembic_head(self):
        import subprocess
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        out = subprocess.run([str(root / ".venv" / "bin" / "alembic"), "heads"], cwd=root,
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(len([ln for ln in out.stdout.splitlines() if ln.strip()]), 1, out.stdout)


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class FitnessSchemaTests(unittest.IsolatedAsyncioTestCase):
    """Baza: jadvallar yaratiladi, a'zo = customers, sotuv = sales."""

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
        self.db = f"test_fitness_{uuid.uuid4().hex[:10]}"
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

    async def test_tables_exist_and_market_tables_untouched(self):
        async with self.eng.connect() as conn:
            names = {r[0] for r in (await conn.execute(text(
                "SELECT tablename FROM pg_tables WHERE schemaname='public'"))).all()}
        for t in ("fitness_tariffs", "fitness_subscriptions", "fitness_visits", "fitness_shifts",
                  "fitness_approvals", "fitness_members", "fitness_settings", "fitness_trainers",
                  "fitness_schedules", "fitness_sessions", "fitness_attendance", "fitness_salaries",
                  "fitness_expenses", "fitness_freezes", "fitness_tariff_requests"):
            self.assertIn(t, names, t)
        # mavjud jadvallar joyida
        for t in ("customers", "sales", "payments", "sale_items", "products", "warehouses",
                  "kitchen_orders", "customer_transactions"):
            self.assertIn(t, names, t)

    async def test_member_is_a_plain_customer_and_payment_is_a_sale(self):
        """A'zo = `customers` qatori; abonement to'lovi = `sales` + `payments` qatori."""
        from apps.customer.models import Customer
        from apps.fitness.models import (FitnessMember, FitnessSubscription, FitnessTariff,
                                          SubscriptionStatus)
        from apps.fitness import service as fsvc
        from apps.sale.models import Payment, Sale, SaleStatus

        async with self.Session() as s:
            c = Customer(name="Karimov Aziz", phone_number="+998901234567", gender="MALE")
            s.add(c)
            await s.flush()
            s.add(FitnessMember(customer_id=c.id, card_uid="RF100042"))
            tariff = FitnessTariff(name="Oylik", type="DAYS", duration_days=30, price=Decimal("450000"))
            s.add(tariff)
            await s.flush()
            sale = Sale(external_id="FIT-1", customer_id=c.id, total_amount=Decimal("450000"),
                        cash_received=Decimal("450000"), status=SaleStatus.COMPLETED, origin="FITNESS")
            s.add(sale)
            await s.flush()
            s.add(Payment(sale_id=sale.id, payment_type="CASH", amount=Decimal("450000")))
            s.add(FitnessSubscription(customer_id=c.id, tariff_id=tariff.id, tariff_name=tariff.name,
                                      sale_id=sale.id, price_snapshot=Decimal("450000"),
                                      total_price=Decimal("450000"), paid_amount=Decimal("450000"),
                                      start_date=c.created_at.date(), status=SubscriptionStatus.ACTIVE))
            await s.commit()

            # bitta mijoz bazasi: a'zo `customers` orqali ko'rinadi
            sub = (await s.execute(select(FitnessSubscription))).scalar_one()
            member = (await s.execute(select(Customer).where(Customer.id == sub.customer_id))).scalar_one()
            self.assertEqual(member.name, "Karimov Aziz")
            # to'lov mavjud sotuv yo'lida
            pay = (await s.execute(select(Payment))).scalar_one()
            self.assertEqual(pay.amount, Decimal("450000"))
            self.assertEqual(await fsvc.customer_debt(s, c.id), Decimal("0"))

    async def test_status_is_derived_not_stored_blindly(self):
        from apps.customer.models import Customer
        from apps.fitness.models import FitnessSubscription, FitnessTariff, SubscriptionStatus
        from apps.fitness import service as fsvc
        from datetime import date, timedelta

        today = date.today()
        async with self.Session() as s:
            c = Customer(name="Test")
            s.add(c)
            await s.flush()
            t = FitnessTariff(name="T", type="DAYS", duration_days=30, price=Decimal("100000"))
            s.add(t)
            await s.flush()
            sub = FitnessSubscription(customer_id=c.id, tariff_id=t.id, tariff_name="T",
                                      price_snapshot=Decimal("100000"), total_price=Decimal("100000"),
                                      paid_amount=Decimal("100000"), start_date=today - timedelta(days=40),
                                      end_date=today - timedelta(days=10),  # muddati o'tgan
                                      status=SubscriptionStatus.ACTIVE)   # ustun hali eski
            s.add(sub)
            await s.flush()
            self.assertEqual(fsvc.refresh_status(sub, today), "expired")
            self.assertEqual(sub.status, SubscriptionStatus.EXPIRED)

    async def test_fitness_settings_row_and_rules(self):
        from apps.fitness import service as fsvc

        async with self.Session() as s:
            rules = await fsvc.rules_for(s)
            self.assertEqual(rules.reception_discount_limit, 10)
            row = await fsvc.get_setting(s)
            row.values = {"expiring_days": 7}
            await s.commit()
            rules = await fsvc.rules_for(s)
            self.assertEqual(rules.expiring_days, 7)
            self.assertEqual(rules.debt_allow_percent, 50, "yo'q kalit — standart")


if __name__ == "__main__":
    unittest.main()
