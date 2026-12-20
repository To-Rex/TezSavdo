"""Chegirma tasdiqlash BUTUNLAY olib tashlandi (egasining qarori 2026-12-04).

Avval resepshn `reception_discount_limit` dan katta chegirma bersa abonement «tasdiq kutadi» holatida qolib,
a'zo kira olmasdi va direktor «Tasdiqlar» sahifasida hal qilishi kerak edi. Endi:

  * istalgan rol, istalgan chegirma — abonement DARHOL sotiladi va amalda (so'rov yozilmaydi, sabab ixtiyoriy);
  * eski «Tasdiqlar» manzili «Ilovadan so'rovlar» ga o'tkaziladi (saqlangan havolalar ishlayversin);
  * kirish / terminal eski «tasdiq kutadi» belgisini O'QIMAYDI — migratsiya yetib kelmagan bazada ham a'zo kiradi;
  * migratsiya `fj7e8f9a0b1c` kutib qolgan eski yozuvlarni yopadi va abonementlarni ochadi.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \\
        uv run python -m unittest tests.test_fitness_approvals -v
"""
import importlib.util
import os
import pathlib
import unittest
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")
MIGRATION = pathlib.Path(__file__).resolve().parents[1] / "migrations/versions/fj7e8f9a0b1c_fitness_approvals_removed.py"


def _migration():
    spec = importlib.util.spec_from_file_location("fitness_approvals_removed", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class ApprovalsRemovedTests(unittest.IsolatedAsyncioTestCase):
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
        self.db = f"test_fitappr_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{self.db}"'))
        self.db_url = self.url.set(database=self.db).render_as_string(hide_password=False)
        await tenancy.migrate_database(self.db_url)
        self.eng = create_async_engine(self.db_url, poolclass=None)
        self.Session = async_sessionmaker(self.eng, expire_on_commit=False)
        await self._seed()
        tenancy.set_current_tenant(1)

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
            s.add(FitnessSetting(values={}))         # resepshn limiti standart 10%
            self.director = User(username="dir", email="d@t.uz", password="x",
                                 user_type=UserType.ADMIN, company_id=1)
            self.manager = User(username="mgr", email="m@t.uz", password="x",
                                user_type=UserType.MANAGER, company_id=1)
            s.add_all([self.director, self.manager])
            s.add(Cashbox(name="NAQD"))
            await s.flush()
            tariff = FitnessTariff(name="Oylik", type="DAYS", duration_days=30,
                                   price=Decimal("1000000"), is_active=True)
            s.add(tariff)
            s.add(FitnessShift(opened_by=self.director.id, opened_by_name="dir", opened_at=datetime.now(),
                               opening_cash=Decimal("0"), is_open=True))
            await s.commit()
            self.tariff_id = tariff.id

    async def _member(self, name):
        from apps.customer.models import Customer
        from apps.fitness.models import FitnessMember

        async with self.Session() as s:
            customer = Customer(name=name, company_id=1)
            s.add(customer)
            await s.flush()
            s.add(FitnessMember(customer_id=customer.id))
            await s.commit()
            return customer.id

    async def _sell(self, user, *, pct: str, reason: str = ""):
        from apps.customer.models import Customer
        from apps.retail_admin import fitness_pages as pages

        member_id = await self._member(f"A'zo {pct}")
        async with self.Session() as s:
            member = (await s.execute(select(Customer).where(Customer.id == member_id))).scalar_one()
            paid = str(1000000 * (100 - int(pct)) // 100)          # to'liq to'langan — qarz kirishni yopmasin
            sub, quote = await pages.subscribe_member(s, member=member, tariff_id=self.tariff_id, user=user,
                                                      discount_percent=pct, discount_reason=reason, paid_now=paid)
            await s.commit()
            return member_id, sub.id, quote

    async def _subscription(self, sub_id):
        from apps.fitness.models import FitnessSubscription

        async with self.Session() as s:
            return (await s.execute(select(FitnessSubscription).where(FitnessSubscription.id == sub_id))).scalar_one()

    async def _evaluate(self, member_id):
        from apps.customer.models import Customer
        from apps.fitness import service as fsvc

        async with self.Session() as s:
            member = (await s.execute(select(Customer).where(Customer.id == member_id))).scalar_one()
            evaluation, _sub = await fsvc.evaluate(s, member, now=datetime.now(), today=date.today())
            await s.rollback()
            return evaluation

    # ------------------------------------------------------------------ sotuv

    async def test_any_role_any_discount_sells_at_once(self):
        """Resepshn limitdan (10%) katta, sababsiz chegirma berdi — so'rov YO'Q, abonement darhol amalda."""
        from apps.fitness.models import FitnessApproval, SubscriptionStatus
        from apps.sale.models import Sale

        for user, pct in ((self.manager, "25"), (self.manager, "5"), (self.director, "40")):
            member_id, sub_id, quote = await self._sell(user, pct=pct)
            sub = await self._subscription(sub_id)
            self.assertEqual((sub.status, sub.awaiting_discount_approval), (SubscriptionStatus.ACTIVE, False), pct)
            self.assertIsNone(sub.approval_id)
            self.assertEqual(sub.total_price, Decimal(1000000) * (100 - int(pct)) / 100)
            self.assertFalse(hasattr(quote, "needs_approval"))
            evaluation = await self._evaluate(member_id)
            self.assertFalse(evaluation.blocks_entry, f"{pct}%: {evaluation.reason_code}")
        async with self.Session() as s:
            self.assertEqual((await s.execute(select(FitnessApproval))).scalars().all(), [])
            totals = sorted(Decimal(t) for t in (await s.execute(select(Sale.total_amount))).scalars().all())
        self.assertEqual(totals, [Decimal("600000"), Decimal("750000"), Decimal("950000")])

    async def test_negative_or_oversized_discount_is_refused(self):
        """Chegirma narxni oshirmasin (2026-12-04 topildi): manfiy summa / foiz, 100% dan katta foiz, manfiy to'lov —
        rad etiladi, hech narsa yozilmaydi; «Yangi a'zo» formasida a'zo ham yaratilmaydi."""
        from apps.customer.models import Customer
        from apps.fitness.models import FitnessSubscription
        from apps.retail_admin import fitness_pages as pages
        from apps.sale.models import Sale

        member_id = await self._member("Manfiy")
        cases = ((dict(discount_amount="-500000"), "DISCOUNT_INVALID"),
                 (dict(discount_percent="-10"), "DISCOUNT_INVALID"),
                 (dict(discount_percent="150"), "DISCOUNT_INVALID"),
                 (dict(paid_now="-1"), "PAYMENT_INVALID"))
        for kwargs, code in cases:
            async with self.Session() as s:
                member = (await s.execute(select(Customer).where(Customer.id == member_id))).scalar_one()
                with self.assertRaises(pages.SubscribeError, msg=str(kwargs)) as ctx:
                    await pages.subscribe_member(s, member=member, tariff_id=self.tariff_id, user=self.manager,
                                                 **kwargs)
                self.assertEqual(ctx.exception.code, code)
                await s.rollback()
        async with self.Session() as s:
            resp = await pages.subscription_sell(member_id=member_id, tariff_id=self.tariff_id, start_mode="today",
                                                 discount_percent="0", discount_amount="-500000", discount_reason="",
                                                 paid_now="0", note="", user=self.manager, session=s)
            self.assertIn("err=", resp.headers["location"])
            created = await pages.member_create(name="Yangi Manfiy", phone="", card_uid="", gender="",
                                                trainer_id="", notes="", tariff_id=str(self.tariff_id),
                                                start_mode="today", paid_now="0", discount_percent="0",
                                                discount_amount="-1", discount_reason="", user=self.manager, session=s)
            self.assertIn("err=", created.headers["location"])
        async with self.Session() as s:
            self.assertEqual((await s.execute(select(FitnessSubscription))).scalars().all(), [])
            self.assertEqual((await s.execute(select(Sale))).scalars().all(), [])
            self.assertIsNone((await s.execute(select(Customer).where(Customer.name == "Yangi Manfiy")))
                              .scalar_one_or_none(), "abonement sotilmasa a'zo ham yaratilmaydi")

    async def test_reason_is_optional_and_kept_when_given(self):
        _m, sub_id, _q = await self._sell(self.manager, pct="30", reason="Talaba")
        self.assertEqual((await self._subscription(sub_id)).discount_reason, "Talaba")
        _m, sub_id, _q = await self._sell(self.manager, pct="35", reason="  ")
        self.assertIsNone((await self._subscription(sub_id)).discount_reason)

    async def test_member_card_form_sends_the_discount_once(self):
        """Kartadagi «Abonement sotish»: avtomatik summa maydoni YUBORILMAYDI — aks holda server foiz + summani
        qo'shib chegirmani ikki marta olardi (40% → 80%; 2026-12-04 da topildi)."""
        import re

        from starlette.requests import Request

        from apps.retail_admin import fitness_pages as pages

        member_id = await self._member("Karta formasi")
        req = Request({"type": "http", "method": "GET", "path": "/x", "headers": [], "query_string": b"",
                       "scheme": "http", "server": ("t", 80)})
        async with self.Session() as s:
            page = await pages.member_detail(member_id, req, user=self.director, session=s)
        body = page.body.decode()
        form = body[body.index('id="ft-sub-form"'):]
        form = form[:form.index("</form>")]
        names = set(re.findall(r'name="([^"]+)"', form))
        self.assertIn("discount_percent", names)
        self.assertNotIn("discount_amount", names, "avtomatik summa faqat ko'rsatish uchun")
        tag = re.search(r'<input[^>]*id="sb-da"[^>]*>', form).group(0)
        self.assertNotIn("name=", tag)
        # forma yuboradigan maydonlar bilan sotuv: 40% → 600 000 (avval 200 000 bo'lardi)
        async with self.Session() as s:
            await pages.subscription_sell(member_id=member_id, tariff_id=self.tariff_id, start_mode="today",
                                          discount_percent="40", discount_reason="", paid_now="600000", note="",
                                          user=self.director, session=s)
        from apps.fitness.models import FitnessSubscription

        async with self.Session() as s:
            sub = (await s.execute(select(FitnessSubscription)
                                   .where(FitnessSubscription.customer_id == member_id))).scalar_one()
        self.assertEqual((sub.discount_amount, sub.total_price), (Decimal("400000"), Decimal("600000")))

    # ------------------------------------------------------------------ sahifalar

    async def test_old_approvals_address_moves_to_app_requests(self):
        from starlette.requests import Request

        from apps.retail_admin import fitness_pages as pages

        req = Request({"type": "http", "method": "GET", "path": "/retail-admin/fitness/approvals", "headers": [],
                       "query_string": b"req=NEW", "scheme": "http", "server": ("t", 80)})
        resp = await pages.approvals_moved(req, user=self.director)
        self.assertEqual((resp.status_code, resp.headers["location"]),
                         (307, "/retail-admin/fitness/requests?req=NEW"))
        self.assertFalse(hasattr(pages, "approval_decide"), "qaror yo'li olib tashlangan")
        paths = [getattr(r, "path", "") for r in pages.router.routes]
        self.assertFalse([p for p in paths if "approvals/" in p], "tasdiq qarori yo'llari qolmasin")

    async def test_requests_page_and_nav_have_no_approvals(self):
        import html

        from starlette.requests import Request

        from apps.retail_admin import fitness_pages as pages

        req = Request({"type": "http", "method": "GET", "path": "/retail-admin/fitness/requests", "headers": [],
                       "query_string": b"", "scheme": "http", "server": ("t", 80)})
        async with self.Session() as s:
            resp = await pages.requests_page(req, req="NEW", user=self.director, session=s)
        body = html.unescape(resp.body.decode())
        self.assertIn("Ilovadan so'rovlar", body)
        self.assertNotIn("/retail-admin/fitness/approvals", body)
        self.assertNotIn("Chegirma tasdig", body)

    # ------------------------------------------------------------------ eski ma'lumot

    async def _legacy(self):
        """Eski kod qoldirgan holat: tasdiq kutayotgan abonementlar va so'rovlar."""
        from apps.fitness.models import (ApprovalStatus, ApprovalType, FitnessApproval, FitnessSubscription,
                                         SubscriptionStatus)

        today = date.today()
        rows = {}
        async with self.Session() as s:
            for key, start, status, visits in (("today", today, SubscriptionStatus.PENDING, None),
                                               ("first_visit", None, SubscriptionStatus.PENDING, None),
                                               ("cancelled", today, SubscriptionStatus.CANCELLED, None),
                                               ("used_up", today, SubscriptionStatus.PENDING, 0)):
                member_id = await self._member(f"Eski {key}")
                sub = FitnessSubscription(
                    customer_id=member_id, tariff_id=self.tariff_id, tariff_name="Oylik",
                    price_snapshot=Decimal("1000000"), discount_amount=Decimal("200000"),
                    discount_percent=Decimal("20"), total_price=Decimal("800000"), paid_amount=Decimal("0"),
                    start_date=start, end_date=(start + timedelta(days=30)) if start else None,
                    visits_total=visits, visits_left=visits, status=status, awaiting_discount_approval=True)
                s.add(sub)
                await s.flush()
                rows[key] = (member_id, sub.id)
            approvals = {
                "discount": FitnessApproval(type=ApprovalType.DISCOUNT, status=ApprovalStatus.PENDING,
                                            subscription_id=rows["today"][1], requested_at=datetime.now()),
                "void": FitnessApproval(type=ApprovalType.VOID, status=ApprovalStatus.PENDING,
                                        requested_at=datetime.now()),
                "decided": FitnessApproval(type=ApprovalType.DISCOUNT, status=ApprovalStatus.REJECTED,
                                           decided_by_name="dir", decision_note="eski qaror",
                                           requested_at=datetime.now()),
            }
            s.add_all(approvals.values())
            await s.commit()
            return rows, {k: a.id for k, a in approvals.items()}

    async def test_entry_ignores_the_old_waiting_flag_even_before_migration(self):
        """Migratsiya yetib kelmagan bazada ham eski «tasdiq kutadi» belgisi kirishni yopmaydi."""
        rows, _ = await self._legacy()
        evaluation = await self._evaluate(rows["today"][0])
        self.assertFalse(evaluation.blocks_entry, evaluation.reason_code)
        self.assertNotEqual(evaluation.reason_code, "discount_pending")

    async def test_migration_closes_old_requests_and_frees_subscriptions(self):
        from apps.fitness.models import (ApprovalStatus, FitnessAccessMark, FitnessApproval, FitnessSubscription,
                                         SubscriptionStatus)

        rows, approvals = await self._legacy()
        migration = _migration()
        for _round in range(2):                       # takror ishga tushsa ham zarari yo'q
            async with self.Session() as s:
                for statement in migration.STATEMENTS:
                    await s.execute(statement)
                await s.commit()
        async with self.Session() as s:
            got = {a.id: a for a in (await s.execute(select(FitnessApproval))).scalars().all()}
            subs = {sub.id: sub for sub in (await s.execute(select(FitnessSubscription))).scalars().all()}
            marks = (await s.execute(select(FitnessAccessMark.customer_id, FitnessAccessMark.reason))).all()
        self.assertEqual((got[approvals["discount"]].status, got[approvals["discount"]].decision_note),
                         (ApprovalStatus.APPROVED, migration.NOTE_APPROVED))
        self.assertEqual((got[approvals["void"]].status, got[approvals["void"]].decided_by_name),
                         (ApprovalStatus.REJECTED, "tizim"))
        self.assertEqual((got[approvals["decided"]].status, got[approvals["decided"]].decision_note),
                         (ApprovalStatus.REJECTED, "eski qaror"))          # hal qilinganiga tegilmaydi
        self.assertTrue(all(not sub.awaiting_discount_approval for sub in subs.values()))
        self.assertEqual({key: subs[sub_id].status for key, (_m, sub_id) in rows.items()},
                         {"today": SubscriptionStatus.ACTIVE, "first_visit": SubscriptionStatus.PENDING,
                          "cancelled": SubscriptionStatus.CANCELLED, "used_up": SubscriptionStatus.EXHAUSTED})
        self.assertEqual(sorted(marks), sorted((member_id, "approvals_removed") for member_id, _s in rows.values()),
                         "terminal qayta hisoblashi uchun belgi — faqat birinchi yurishda, a'zo boshiga bitta")
        self.assertFalse((await self._evaluate(rows["today"][0])).blocks_entry)


if __name__ == "__main__":
    unittest.main()
