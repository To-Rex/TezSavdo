"""«Yangi a'zo» formasida tarif — bitta tranzaksiyada a'zo + abonement (2026-12-03).

Egasining talabi: a'zo yaratishda tarifni ham tanlab ketish mumkin bo'lsin.

Qoidalar (`apps/retail_admin/fitness_pages.py::member_create`):

  * tarif **ixtiyoriy** — tanlanmasa avvalgidek oddiy a'zo (abonement keyin kartochkadan);
  * tanlansa, abonement `subscribe_member` orqali sotiladi — `create_sale_idempotent`, ya'ni
    kassa/1C/keshbek/qarz yo'li **o'zgarmagan**;
  * abonement sotilmasa (smena yo'q / tarif nofaol / chegirma sababi yo'q) — **a'zo ham
    yaratilmaydi** (rollback): yarim qolgan holat qolmasin;
  * to'lov 0 bo'lsa ham sotiladi — qolgani qarz bo'lib mijoz balansiga tushadi.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_fitness_member_create -v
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


def _form(**values: str):
    """`await request.form()` o'rnida — `starlette.FormData` kabi `.get()` beradi."""
    return type("Form", (), {"get": lambda self, key, default=None: values.get(key, default)})()


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class MemberCreateWithTariffTests(unittest.IsolatedAsyncioTestCase):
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
        self.db = f"test_fitnew_{uuid.uuid4().hex[:10]}"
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
        from apps.fitness.models import FitnessSetting, FitnessShift, FitnessTariff
        from apps.sale.models import Cashbox
        from apps.user.models import User, UserType

        async with self.Session() as s:
            s.add(Company(id=1, name="Fit"))
            s.add(FitnessSetting(values={}))
            self.admin_user = User(username="dir", email="dir@t.uz", password="x",
                                   user_type=UserType.ADMIN, company_id=1)
            s.add(self.admin_user)
            s.add(Cashbox(name="NAQD PUL"))
            await s.flush()
            self.tariff = FitnessTariff(name="Oylik", type="DAYS", duration_days=30,
                                        price=Decimal("450000"), is_active=True)
            self.off = FitnessTariff(name="Nofaol", type="DAYS", duration_days=30,
                                     price=Decimal("100000"), is_active=False)
            s.add_all([self.tariff, self.off])
            await s.commit()
        self.tariff_id, self.off_id = self.tariff.id, self.off.id

    async def _open_shift(self):
        from datetime import datetime

        from apps.fitness.models import FitnessShift

        async with self.Session() as s:
            s.add(FitnessShift(opened_by=self.admin_user.id, opened_by_name="dir",
                               opened_at=datetime.now(), opening_cash=Decimal("0"),
                               is_open=True))
            await s.commit()

    def _req(self):
        from starlette.requests import Request

        return Request({"type": "http", "method": "POST", "path": "/x", "headers": []})

    async def _create(self, form: dict, *, shift: bool = False):
        from apps.retail_admin import fitness_pages as pages

        if shift:
            await self._open_shift()
        self.tenancy.set_current_tenant(1)
        async with self.Session() as s:
            with patch.object(pages, "_body", None, create=True):
                with patch.object(type(self._req()), "form", _form(**form), create=True):
                    resp = await pages.member_create(
                        name=form.get("name", ""), phone=form.get("phone", ""),
                        gender=form.get("gender", ""), card_uid=form.get("card_uid", ""),
                        trainer_id=form.get("trainer_id", ""), notes=form.get("notes", ""),
                        tariff_id=form.get("tariff_id", ""),
                        start_mode=form.get("start_mode", "today"),
                        paid_now=form.get("paid_now", "0"),
                        discount_percent=form.get("discount_percent", "0"),
                        discount_amount=form.get("discount_amount", "0"),
                        discount_reason=form.get("discount_reason", ""),
                        user=self.admin_user, session=s,
                    )
        return resp

    def _target(self, resp) -> str:
        return resp.headers.get("location", "")

    # ------------------------------------------------------------------ tarifsiz

    async def test_member_without_tariff_is_created_alone(self):
        """Tarif tanlanmasa — avvalgidek oddiy a'zo, abonement yo'q."""
        from apps.customer.models import Customer
        from apps.fitness.models import FitnessSubscription

        resp = await self._create({"name": "Ali Valiyev", "phone": "+998901112233"})
        self.assertIn("/fitness/members/", self._target(resp))
        async with self.Session() as s:
            member = (await s.execute(select(Customer).where(Customer.name == "Ali Valiyev"))).scalar_one()
            self.assertEqual(member.phone_number, "+998901112233")
            self.assertEqual((await s.execute(select(FitnessSubscription))).scalars().all(), [])

    # ------------------------------------------------------------------ tarif bilan

    async def test_member_and_subscription_are_sold_together(self):
        """Tarif tanlansa — a'zo + abonement; to'lov mavjud sotuv yo'lida (`sales`+`payments`)."""
        from apps.customer.models import Customer
        from apps.fitness.models import FitnessMember, FitnessSubscription, SubscriptionStatus
        from apps.sale.models import Payment, Sale

        resp = await self._create({"name": "Zuhra Karimova", "phone": "+998903334455",
                                   "tariff_id": str(self.tariff_id), "paid_now": "450000"},
                                  shift=True)
        self.assertIn("/fitness/members/", self._target(resp))
        async with self.Session() as s:
            member = (await s.execute(select(Customer).where(Customer.name == "Zuhra Karimova"))).scalar_one()
            card = (await s.execute(select(FitnessMember).where(
                FitnessMember.customer_id == member.id))).scalar_one()
            self.assertIsNotNone(card)
            sub = (await s.execute(select(FitnessSubscription).where(
                FitnessSubscription.customer_id == member.id))).scalar_one()
            self.assertEqual((sub.tariff_name, sub.status), ("Oylik", SubscriptionStatus.ACTIVE))
            self.assertEqual(sub.paid_amount, Decimal("450000"))
            # to'lov — oddiy sotuv qatori (kassa/1C/keshbek yo'li o'zgarmagan)
            sale = (await s.execute(select(Sale).where(Sale.id == sub.sale_id))).scalar_one()
            self.assertEqual((sale.origin, sale.total_amount), ("FITNESS", Decimal("450000")))
            pay = (await s.execute(select(Payment).where(Payment.sale_id == sale.id))).scalar_one()
            self.assertEqual(pay.amount, Decimal("450000"))

    async def test_zero_payment_becomes_debt(self):
        """0 to'lov — abonement sotiladi, qolgani qarz (balans manfiy)."""
        from apps.customer.models import Customer
        from apps.fitness.models import FitnessSubscription
        from apps.fitness import service as fsvc

        await self._create({"name": "Bobur Toshev", "tariff_id": str(self.tariff_id),
                            "paid_now": "0"})
        async with self.Session() as s:
            member = (await s.execute(select(Customer).where(Customer.name == "Bobur Toshev"))).scalar_one()
            subs = (await s.execute(select(FitnessSubscription).where(
                FitnessSubscription.customer_id == member.id))).scalars().all()
            self.assertEqual(len(subs), 1)
            self.assertEqual(await fsvc.customer_debt(s, member.id), Decimal("450000"))

    # ------------------------------------------------------------------ rad etish

    async def test_inactive_tariff_refuses_before_creating_the_member(self):
        """Nofaol tarif — a'zo ham yaratilmaydi (xato bor, yarim holat yo'q)."""
        from apps.customer.models import Customer

        resp = await self._create({"name": "Nodira Yusupova", "tariff_id": str(self.off_id)})
        self.assertNotIn("/fitness/members/", self._target(resp))
        async with self.Session() as s:
            self.assertEqual((await s.execute(select(Customer).where(
                Customer.name == "Nodira Yusupova"))).scalars().all(), [])

    async def test_payment_without_a_shift_rolls_everything_back(self):
        """To'lov bor, smena yo'q — a'zo ham, abonement ham yozilmaydi (bitta tranzaksiya)."""
        from apps.customer.models import Customer
        from apps.fitness.models import FitnessSubscription

        resp = await self._create({"name": "Karim Aliyev", "tariff_id": str(self.tariff_id),
                                   "paid_now": "450000"})          # smena OCHILMAGAN
        target = self._target(resp)
        self.assertNotIn("/fitness/members/", target)
        async with self.Session() as s:
            self.assertEqual((await s.execute(select(Customer).where(
                Customer.name == "Karim Aliyev"))).scalars().all(), [])
            self.assertEqual((await s.execute(select(FitnessSubscription))).scalars().all(), [])

    async def test_duplicate_phone_is_still_refused(self):
        """Dublikat telefon — tarif bilan ham rad etiladi (avvalgidek)."""
        from apps.customer.models import Customer

        await self._create({"name": "Birinchi", "phone": "+998907778899"})
        resp = await self._create({"name": "Ikkinchi", "phone": "+998907778899",
                                   "tariff_id": str(self.tariff_id)})
        self.assertNotIn("/fitness/members/", self._target(resp))
        async with self.Session() as s:
            rows = (await s.execute(select(Customer).where(
                Customer.phone_number == "+998907778899"))).scalars().all()
            self.assertEqual(len(rows), 1)


if __name__ == "__main__":
    unittest.main()
