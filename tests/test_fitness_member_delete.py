"""A'zoni o'chirish va trenerni ishdan bo'shatish (2026-12-03).

Egasining shikoyati: adashib yaratilgan a'zoni o'chirib bo'lmaydi; trenerni tahrirlab /
ishdan bo'shatib bo'lmaydi (UI'da tugma yo'q edi).

Qoidalar (yumshatma):

  * o'chirish — faqat **ADMIN / SUPERADMIN**; soft-delete (`deleted_at`) — tarix saqlanadi;
  * **ochiq abonement** bo'lsa rad etiladi;
  * **qarz yoki balans** bo'lsa rad etiladi (hisob-kitob tugagan bo'lsin);
  * o'chirilgan a'zo ro'yxatda ko'rinmaydi va terminaldan olib tashlanadi;
  * trener — tahrirlanadi (ism, telefon, model, stavka) va nofaol qilinadi
    (`is_active = False`), ro'yxatdan yo'qolmaydi (filtr bilan ko'riladi).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_fitness_member_delete -v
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
class MemberDeleteTests(unittest.IsolatedAsyncioTestCase):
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
        self.db = f"test_fitdel_{uuid.uuid4().hex[:10]}"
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
        from apps.fitness.models import FitnessSetting, FitnessTariff, FitnessTrainer
        from apps.user.models import User, UserType

        async with self.Session() as s:
            s.add(Company(id=1, name="Fit"))
            s.add(FitnessSetting(values={}))
            self.admin_user = User(username="dir", email="d@t.uz", password="x",
                                   user_type=UserType.ADMIN, company_id=1)
            self.manager = User(username="mgr", email="m@t.uz", password="x",
                                user_type=UserType.MANAGER, company_id=1)
            s.add_all([self.admin_user, self.manager])
            s.add(FitnessTariff(name="Oylik", type="DAYS", duration_days=30,
                                price=Decimal("500000"), is_active=True))
            s.add(FitnessTrainer(full_name="Ali Murabbiy", phone="+998901112233",
                                 specialty="CrossFit", pay_model="FIXED", pay_rate=Decimal("3000000"),
                                 is_active=True))
            await s.commit()

    async def _member(self, name="Adashgan Odam", *, balance=Decimal("0")):
        from apps.customer.models import Customer
        from apps.fitness.models import FitnessMember

        async with self.Session() as s:
            c = Customer(name=name, company_id=1, balance=balance)
            s.add(c)
            await s.flush()
            s.add(FitnessMember(customer_id=c.id))
            await s.commit()
            return c.id

    async def _delete(self, member_id: int, user=None, reason=""):
        from apps.retail_admin import fitness_pages as pages

        self.tenancy.set_current_tenant(1)
        async with self.Session() as s, self.tenancy.control_session() as control:
            return await pages.member_delete(member_id, reason=reason, user=user or self.admin_user,
                                             session=s, control=control)

    def _target(self, resp) -> tuple[str, str]:
        loc = resp.headers.get("location", "")
        # `/fitness/members?err=...` — xabar query'da
        return loc

    # ------------------------------------------------------------------ o'chirish

    async def test_admin_deletes_a_mistaken_member(self):
        """Adashib yaratilgan a'zo o'chiriladi — `deleted_at` qo'yiladi (tarix qoladi)."""
        from apps.customer.models import Customer

        member_id = await self._member()
        resp = await self._delete(member_id, reason="adashib yaratilgan")
        self.assertIn("msg=", self._target(resp))
        async with self.Session() as s:
            c = (await s.execute(select(Customer).where(Customer.id == member_id))).scalar_one()
            self.assertIsNotNone(c.deleted_at, "soft-delete bo'lishi kerak")
            # karta izohida sabab qoladi
            from apps.fitness.models import FitnessMember
            card = (await s.execute(select(FitnessMember).where(
                FitnessMember.customer_id == member_id))).scalar_one()
            self.assertIn("adashib yaratilgan", card.notes or "")

    async def test_deleted_member_disappears_from_the_list(self):
        """O'chirilgan a'zo `members` ro'yxatida ko'rinmaydi."""
        from apps.retail_admin import fitness_pages as pages
        from starlette.requests import Request

        member_id = await self._member(name="Yo'qolsin")
        await self._delete(member_id)
        self.tenancy.set_current_tenant(1)
        req = Request({"type": "http", "method": "GET", "path": "/x", "headers": [],
                       "query_string": b"", "scheme": "http", "server": ("t", 80)})
        async with self.Session() as s:
            resp = await pages.members_list(req, q="", status="", face="",
                                            user=self.admin_user, session=s)
        self.assertNotIn("Yo'qolsin", resp.body.decode())

    async def test_reception_cannot_delete(self):
        """Resepshn (MANAGER) o'chira olmaydi — faqat administrator."""
        from apps.customer.models import Customer

        member_id = await self._member()
        resp = await self._delete(member_id, user=self.manager)
        self.assertIn("err=", self._target(resp))
        async with self.Session() as s:
            c = (await s.execute(select(Customer).where(Customer.id == member_id))).scalar_one()
            self.assertIsNone(c.deleted_at)

    async def test_member_with_debt_cannot_be_deleted(self):
        """Qarzi bor a'zo o'chirilmaydi — avval hisob-kitob qilinadi."""
        from apps.customer.models import Customer

        member_id = await self._member(balance=Decimal("-150000"))
        resp = await self._delete(member_id)
        self.assertIn("err=", self._target(resp))
        async with self.Session() as s:
            c = (await s.execute(select(Customer).where(Customer.id == member_id))).scalar_one()
            self.assertIsNone(c.deleted_at, "qarzdor a'zo o'chirilmasin")

    async def test_member_with_open_subscription_cannot_be_deleted(self):
        """Ochiq abonementi bor a'zo o'chirilmaydi."""
        from apps.customer.models import Customer
        from apps.fitness.models import FitnessSubscription, SubscriptionStatus

        member_id = await self._member()
        async with self.Session() as s:
            from apps.fitness.models import FitnessTariff
            tariff = (await s.execute(select(FitnessTariff))).scalars().first()
            s.add(FitnessSubscription(customer_id=member_id, tariff_id=tariff.id,
                                      tariff_name="Oylik",
                                      price_snapshot=Decimal("500000"), total_price=Decimal("500000"),
                                      paid_amount=Decimal("500000"),
                                      start_date=__import__("datetime").date.today(),
                                      status=SubscriptionStatus.ACTIVE))
            await s.commit()
        resp = await self._delete(member_id)
        self.assertIn("err=", self._target(resp))
        async with self.Session() as s:
            c = (await s.execute(select(Customer).where(Customer.id == member_id))).scalar_one()
            self.assertIsNone(c.deleted_at)

    async def _subscription(self, member_id, *, start, end, status, freeze=None):
        from apps.fitness.models import FitnessFreeze, FitnessSubscription, FitnessTariff

        async with self.Session() as s:
            tariff = (await s.execute(select(FitnessTariff))).scalars().first()
            sub = FitnessSubscription(customer_id=member_id, tariff_id=tariff.id, tariff_name="Oylik",
                                      price_snapshot=Decimal("500000"), total_price=Decimal("500000"),
                                      paid_amount=Decimal("500000"), start_date=start, end_date=end, status=status)
            s.add(sub)
            await s.flush()
            if freeze:
                s.add(FitnessFreeze(subscription_id=sub.id, start_date=freeze[0], end_date=freeze[1],
                                    days=(freeze[1] - freeze[0]).days, reason="safar"))
            await s.commit()

    async def test_expired_subscription_with_a_stale_status_does_not_block(self):
        """Holat ustuni — kesh: muddati o'tgan abonement keshda ACTIVE turgan bo'lsa ham o'chirish rad etilmaydi
        (2026-12-04 topildi — avval kesh bo'yicha bekorga rad etilardi)."""
        from datetime import date, timedelta

        from apps.customer.models import Customer
        from apps.fitness.models import SubscriptionStatus

        member_id = await self._member(name="Eski a'zo")
        await self._subscription(member_id, start=date.today() - timedelta(days=60),
                                 end=date.today() - timedelta(days=30), status=SubscriptionStatus.ACTIVE)
        resp = await self._delete(member_id)
        self.assertIn("msg=", self._target(resp))
        async with self.Session() as s:
            c = (await s.execute(select(Customer).where(Customer.id == member_id))).scalar_one()
            self.assertIsNotNone(c.deleted_at)

    async def test_frozen_subscription_blocks_deletion(self):
        """Muzlatilgan (to'langan, keyin davom etadigan) abonement — ochiq: o'chirish rad etiladi."""
        from datetime import date, timedelta
        from urllib.parse import parse_qs, urlsplit

        from apps.customer.models import Customer
        from apps.fitness.models import SubscriptionStatus

        today = date.today()
        member_id = await self._member(name="Muzlatgan")
        await self._subscription(member_id, start=today - timedelta(days=5), end=today + timedelta(days=25),
                                 status=SubscriptionStatus.FROZEN,
                                 freeze=(today - timedelta(days=1), today + timedelta(days=9)))
        resp = await self._delete(member_id)
        err = parse_qs(urlsplit(self._target(resp)).query)["err"][0]
        self.assertIn("Ochiq abonementi bor (muzlatilgan)", err)
        async with self.Session() as s:
            c = (await s.execute(select(Customer).where(Customer.id == member_id))).scalar_one()
            self.assertIsNone(c.deleted_at, "muzlatilgan abonementli a'zo o'chirilmasin")


class RedirectMessageTests(unittest.TestCase):
    """`routes._redirect` xabarni HAR DOIM o'zi kodlaydi (2026-12-04: `%` bor xabarlar buzilib chiqardi)."""

    def test_any_message_survives_the_round_trip(self):
        from urllib.parse import parse_qs, urlsplit

        from apps.retail_admin.routes import _redirect

        for text in ("Chegirma 10% dan oshmasin", "10%dan", "100%", "A'zo o'chirildi", "#5 topilmadi & yana",
                     "Xotira/eslatma", "50%25 bu matn", "OK"):
            loc = _redirect("/fitness/members#top", msg=text, err=text).headers["location"]
            parts = urlsplit(loc)
            self.assertEqual((parts.path, parts.fragment), ("/retail-admin/fitness/members", "top"), text)
            query = parse_qs(parts.query)
            self.assertEqual((query["msg"], query["err"]), ([text], [text]), text)

    def test_banner_and_memory_pages_pass_plain_text(self):
        """Avval o'zi kodlab yuborgan ikki modul — endi xom matn (ikki marta kodlanmasin)."""
        from urllib.parse import parse_qs, urlsplit

        from apps.retail_admin import banner_pages

        loc = banner_pages._redirect("/banners", msg="«Yoz #1» & 20% chegirma").headers["location"]
        self.assertEqual(parse_qs(urlsplit(loc).query)["msg"], ["«Yoz #1» & 20% chegirma"])
        source = open(__import__("apps.retail_admin.ai_memory_pages", fromlist=["x"]).__file__, encoding="utf-8").read()
        self.assertNotIn("quote(", source)


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class TrainerManageTests(unittest.IsolatedAsyncioTestCase):
    """Trener tahrirlash va ishdan bo'shatish (UI tugmalari bilan bir xil yo'llar)."""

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
        self.db = f"test_fittr_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{self.db}"'))
        self.db_url = self.url.set(database=self.db).render_as_string(hide_password=False)
        await tenancy.migrate_database(self.db_url)
        self.eng = create_async_engine(self.db_url, poolclass=None)
        self.Session = async_sessionmaker(self.eng, expire_on_commit=False)
        from apps.company.models import Company
        from apps.fitness.models import FitnessSetting, FitnessTrainer
        from apps.user.models import User, UserType

        async with self.Session() as s:
            s.add(Company(id=1, name="Fit"))
            s.add(FitnessSetting(values={}))
            self.admin_user = User(username="dir", email="d@t.uz", password="x",
                                   user_type=UserType.ADMIN, company_id=1)
            s.add(self.admin_user)
            t = FitnessTrainer(full_name="Ali Murabbiy", phone="+998901112233",
                               specialty="CrossFit", pay_model="FIXED",
                               pay_rate=Decimal("3000000"), is_active=True)
            s.add(t)
            await s.commit()
            self.trainer_id = t.id

    async def asyncTearDown(self):
        await self.eng.dispose()
        await self.tenancy.dispose_all()
        async with self.admin.connect() as conn:
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{self.db}" WITH (FORCE)'))
        await self.admin.dispose()

    async def test_trainer_is_edited(self):
        """Ism, telefon, mutaxassislik, model va stavka o'zgaradi."""
        from apps.fitness.models import FitnessTrainer
        from apps.retail_admin import fitness_pages as pages

        self.tenancy.set_current_tenant(1)
        async with self.Session() as s:
            await pages.trainer_update(self.trainer_id, full_name="Bobur Ustoz",
                                      phone="+998907778899", specialty="Yoga",
                                      pay_model="PER_SESSION", pay_rate="150000",
                                      user=self.admin_user, session=s)
        async with self.Session() as s:
            t = (await s.execute(select(FitnessTrainer).where(
                FitnessTrainer.id == self.trainer_id))).scalar_one()
            self.assertEqual((t.full_name, t.phone, t.specialty),
                             ("Bobur Ustoz", "+998907778899", "Yoga"))
            self.assertEqual(t.pay_model.value, "PER_SESSION")
            self.assertEqual(t.pay_rate, Decimal("150000"))

    async def test_trainer_is_dismissed_and_returned(self):
        """Ishdan bo'shatish `is_active = False` (o'chirilmaydi), qaytarish — `True`."""
        from apps.fitness.models import FitnessTrainer
        from apps.retail_admin import fitness_pages as pages

        self.tenancy.set_current_tenant(1)
        async with self.Session() as s:
            await pages.trainer_toggle(self.trainer_id, user=self.admin_user, session=s)
        async with self.Session() as s:
            t = (await s.execute(select(FitnessTrainer).where(
                FitnessTrainer.id == self.trainer_id))).scalar_one()
            self.assertFalse(t.is_active)
        async with self.Session() as s:
            await pages.trainer_toggle(self.trainer_id, user=self.admin_user, session=s)
        async with self.Session() as s:
            t = (await s.execute(select(FitnessTrainer).where(
                FitnessTrainer.id == self.trainer_id))).scalar_one()
            self.assertTrue(t.is_active)

    async def test_dismissed_trainer_is_hidden_unless_asked(self):
        """Ro'yxat standart faqat faollarni ko'rsatadi; `include_inactive=1` — hammasini."""
        from apps.retail_admin import fitness_pages as pages
        from starlette.requests import Request

        self.tenancy.set_current_tenant(1)
        async with self.Session() as s:
            await pages.trainer_toggle(self.trainer_id, user=self.admin_user, session=s)
        req = Request({"type": "http", "method": "GET", "path": "/x", "headers": [],
                       "query_string": b"", "scheme": "http", "server": ("t", 80)})
        async with self.Session() as s:
            only_active = await pages.trainers_page(req, include_inactive=0,
                                                    user=self.admin_user, session=s)
        self.assertNotIn("Ali Murabbiy", only_active.body.decode())
        async with self.Session() as s:
            everything = await pages.trainers_page(req, include_inactive=1,
                                                   user=self.admin_user, session=s)
        self.assertIn("Ali Murabbiy", everything.body.decode())


if __name__ == "__main__":
    unittest.main()
