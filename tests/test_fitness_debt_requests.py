"""Fitnes: qarzni to'lash va a'zo ilovasidan kelgan tarif so'rovlari (egasining talabi, 2026-12-03).

  * **Qarzni to'lash** — a'zo kartasidan (`member_pay_debt` → `fitness/debts.py`): mavjud qarz undirish
    qoidalari (summa qolgan qarzdan oshmaydi, kassa faol), FAQAT ochiq smenada, to'lov smenaga bog'lanadi va
    smenaning kutilgan naqdiga qo'shiladi; balans kamayadi.
  * **Tarif so'rovlari** — a'zo ilovadan yuborgan so'rovlar admin panelda hech qayerda ko'rinmasdi. Endi
    alohida sahifada; rad etish mumkin; shu tarif sotilganda so'rov o'zi «Sotildi» bo'ladi; a'zo kartasida
    eslatma va tarif oldindan tanlanadi. Sahifa — «Ilovadan so'rovlar» (`/fitness/requests`; chegirma tasdiqlash
    2026-12-04 da olib tashlangan, eski «Tasdiqlar» manzili shu yerga o'tkaziladi).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \\
        uv run python -m unittest tests.test_fitness_debt_requests -v
"""
import os
import unittest
import uuid
from datetime import datetime
from decimal import Decimal
from unittest.mock import patch

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class DebtAndRequestTests(unittest.IsolatedAsyncioTestCase):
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
        self.db = f"test_fitdebt_{uuid.uuid4().hex[:10]}"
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
        from apps.customer.models import Customer
        from apps.fitness.models import FitnessMember, FitnessSetting, FitnessTariff
        from apps.sale.models import Cashbox
        from apps.user.models import User, UserType

        async with self.Session() as s:
            s.add(Company(id=1, name="Fit"))
            s.add(FitnessSetting(values={}))
            self.user = User(username="dir", email="dir@t.uz", password="x", user_type=UserType.ADMIN, company_id=1)
            s.add(self.user)
            self.cash = Cashbox(name="NAQD PUL", type="CASH")
            self.card = Cashbox(name="Uzcard terminal", type="CARD")
            s.add_all([self.cash, self.card])
            self.tariff = FitnessTariff(name="Oylik", type="DAYS", duration_days=30, price=Decimal("450000"),
                                        is_active=True)
            self.other = FitnessTariff(name="Yillik", type="DAYS", duration_days=365, price=Decimal("3000000"),
                                       is_active=True)
            s.add_all([self.tariff, self.other])
            await s.flush()
            self.member = Customer(name="Ali Valiyev", company_id=1, phone_number="+998901112233")
            s.add(self.member)
            await s.flush()
            s.add(FitnessMember(customer_id=self.member.id))
            await s.commit()

    def _req(self, query: str = ""):
        from starlette.requests import Request

        return Request({"type": "http", "method": "GET", "path": "/x", "headers": [],
                        "query_string": query.encode()})

    async def _sell(self, tariff_id: int, paid: str = "0"):
        from apps.retail_admin import fitness_pages as pages

        async with self.Session() as s:
            return await pages.subscription_sell(
                member_id=self.member.id, tariff_id=tariff_id, start_mode="today", discount_percent="0",
                discount_amount="0", discount_reason="", paid_now=paid, note="", user=self.user, session=s)

    async def _shift(self):
        from apps.fitness.models import FitnessShift

        async with self.Session() as s:
            shift = FitnessShift(opened_by=self.user.id, opened_by_name="dir", opened_at=datetime.now(),
                                 opening_cash=Decimal("0"), is_open=True)
            s.add(shift)
            await s.commit()
            return shift.id

    async def _pay(self, amount: str, cashbox_id):
        from apps.retail_admin import fitness_pages as pages

        async with self.Session() as s:
            resp = await pages.member_pay_debt(self.member.id, amount=amount, cashbox_id=str(cashbox_id or ""),
                                               note="", user=self.user, session=s)
        return resp.headers.get("location", "")

    async def _balance(self) -> Decimal:
        from apps.customer.models import Customer

        async with self.Session() as s:
            return Decimal((await s.execute(select(Customer.balance).where(Customer.id == self.member.id))).scalar())

    # ------------------------------------------------------------------ qarzni to'lash

    async def test_debt_is_paid_from_the_member_card_into_the_open_shift(self):
        from apps.customer.models import CustomerTransaction, CustomerTransactionType
        from apps.fitness import service as fsvc

        await self._sell(self.tariff.id, paid="0")                   # 450 000 qarz
        self.assertEqual(await self._balance(), Decimal("-450000"))
        refused = await self._pay("100000", self.cash.id)            # smena yo'q
        self.assertIn("err=", refused)
        self.assertEqual(await self._balance(), Decimal("-450000"))
        shift_id = await self._shift()
        ok = await self._pay("100 000", self.cash.id)                # bo'shliq bilan yozilgan summa ham
        self.assertIn("msg=", ok)
        await self._pay("50000", self.card.id)                       # karta — smena naqdiga kirmaydi
        self.assertEqual(await self._balance(), Decimal("-300000"))
        too_much = await self._pay("999999", self.cash.id)           # qolgan qarzdan katta
        self.assertIn("err=", too_much)
        self.assertEqual(await self._balance(), Decimal("-300000"))
        async with self.Session() as s:
            rows = (await s.execute(select(CustomerTransaction).where(
                CustomerTransaction.transaction_type == CustomerTransactionType.PAYMENT)
                .order_by(CustomerTransaction.id))).scalars().all()
            cash, _sales, _ref = await fsvc.shift_cash_totals(s, shift_id)
        self.assertEqual([(r.amount, r.payment_type, r.cash_shift_id) for r in rows],
                         [(Decimal("100000.00"), "CASH", shift_id), (Decimal("50000.00"), "CARD", shift_id)])
        self.assertEqual(cash, Decimal("100000"))                    # kutilgan naqdda faqat naqd qarz to'lovi

    async def test_member_card_shows_the_debt_form_and_history(self):
        from apps.retail_admin import fitness_pages as pages

        await self._sell(self.tariff.id, paid="0")
        async with self.Session() as s:
            page = await pages.member_detail(self.member.id, self._req(), user=self.user, session=s)
        body = page.body.decode()
        self.assertIn("Qarzni to&#39;lash", body)
        self.assertIn("smena oching", body)                         # smena yo'q — ogohlantirish
        await self._shift()
        await self._pay("70000", self.cash.id)
        async with self.Session() as s:
            page = await pages.member_detail(self.member.id, self._req(), user=self.user, session=s)
        body = page.body.decode()
        self.assertIn('action="/retail-admin/fitness/members/%d/pay-debt"' % self.member.id, body)
        self.assertIn("Uzcard terminal", body)
        self.assertIn("70,000", body)                                # to'lovlar tarixi

    # ------------------------------------------------------------------ ilovadan so'rovlar

    async def _request(self, tariff, status="NEW"):
        from apps.fitness.models import FitnessTariffRequest

        async with self.Session() as s:
            row = FitnessTariffRequest(customer_id=self.member.id, customer_name="Ali Valiyev", tariff_id=tariff.id,
                                       tariff_name=tariff.name, start_mode="first_visit", phone="+998901112233",
                                       note="Kechqurun kelaman", status=status)
            s.add(row)
            await s.commit()
            return row.id

    async def test_member_app_requests_are_listed_and_can_be_declined(self):
        from apps.fitness.models import FitnessTariffRequest
        from apps.retail_admin import fitness_pages as pages

        first = await self._request(self.tariff)
        second = await self._request(self.other)
        async with self.Session() as s:
            page = await pages.requests_page(self._req(), req="NEW", user=self.user, session=s)
        body = page.body.decode()
        self.assertIn("A&#39;zo ilovasidan tarif so&#39;rovlari", body)
        self.assertIn("Kechqurun kelaman", body)
        self.assertIn("?tariff=%d&start=first_visit#sotish" % self.tariff.id, body)
        async with self.Session() as s:
            await pages.tariff_request_decline(second, note="Yillik tarif tugagan", user=self.user, session=s)
            again = await pages.tariff_request_decline(second, note="", user=self.user, session=s)
            row = (await s.execute(select(FitnessTariffRequest).where(FitnessTariffRequest.id == second))).scalar_one()
        self.assertEqual(row.status, "DECLINED")
        self.assertIn("Rad etish sababi: Yillik tarif tugagan", row.note)
        self.assertIn("err=", again.headers["location"])             # ikki marta ko'rib chiqilmaydi
        async with self.Session() as s:
            page = await pages.requests_page(self._req(), req="ALL", user=self.user, session=s)
        self.assertIn("Rad etildi", page.body.decode())
        self.assertTrue(first)

    async def test_selling_the_requested_tariff_closes_the_request(self):
        from apps.fitness.models import FitnessTariffRequest
        from apps.retail_admin import fitness_pages as pages

        request_id = await self._request(self.tariff)
        other_id = await self._request(self.other)
        async with self.Session() as s:
            card = await pages.member_detail(self.member.id, self._req("tariff=%d&start=first_visit" % self.tariff.id),
                                             user=self.user, session=s)
        body = card.body.decode()
        self.assertIn("A'zo ilovadan so'radi:", body)
        self.assertIn('<option value="%d" selected' % self.tariff.id, body)   # tarif oldindan tanlangan
        self.assertIn('<option value="first_visit" selected>', body)
        await self._sell(self.tariff.id)
        async with self.Session() as s:
            rows = {r.id: r for r in (await s.execute(select(FitnessTariffRequest))).scalars().all()}
        self.assertEqual(rows[request_id].status, "ACCEPTED")
        self.assertIsNotNone(rows[request_id].handled_at)
        self.assertEqual(rows[other_id].status, "NEW")               # boshqa tarif so'rovi o'z holicha


if __name__ == "__main__":
    unittest.main()
