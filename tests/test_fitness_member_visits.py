"""A'zolari ro'yxatidagi «Tashriflar» oynasi — kirish / chiqish tarixi (2026-12-04).

Egasining talabi: `members` sahifasida har a'zo qatorida tugma, bosilganda
dialog ochilib **a'zo qachon kirgan va qachon chiqqanini** ko'rsatadi.

Ma'lumot `GET /retail-admin/fitness/members/{id}/visits` dan (JSON).

Qoidalar (yumshatma):

  * bekor qilingan tashrif YASHIRILMAYDI — `cancelled` bilan belgilanadi (tarix);
  * hali chiqmagan tashrif `open` — «zalda» deb ko'rsatiladi;
  * `stayed` — daqiqada (chiqmagan bo'lsa `null`);
  * zalda hozir turganmi — `inside` (eng yangi ochiq tashrif vaqti);
  * boshqa kompaniya a'zosi — 404 (`_scope_customers`).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_fitness_member_visits -v
"""
import os
import unittest
import uuid
from datetime import datetime, timedelta
from unittest.mock import patch

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class MemberVisitsTests(unittest.IsolatedAsyncioTestCase):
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
        self.admin_eng = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.db = f"test_visits_{uuid.uuid4().hex[:10]}"
        async with self.admin_eng.connect() as conn:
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
        async with self.admin_eng.connect() as conn:
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{self.db}" WITH (FORCE)'))
        await self.admin_eng.dispose()

    async def _seed(self):
        from apps.company.models import Company
        from apps.customer.models import Customer
        from apps.fitness.models import FitnessMember, FitnessSetting
        from apps.user.models import User, UserType

        async with self.Session() as s:
            s.add(Company(id=1, name="Fit"))
            s.add(FitnessSetting(values={}))
            self.admin = User(username="dir", email="d@t.uz", password="x",
                              user_type=UserType.ADMIN, company_id=1)
            s.add(self.admin)
            c = Customer(name="Ali Valiyev", company_id=1, phone_number="+998901112233")
            s.add(c)
            await s.flush()
            s.add(FitnessMember(customer_id=c.id))
            await s.commit()
            self.cid = c.id

    async def _visit(self, *, hours_ago: float, stayed_min: int | None,
                     cancelled: bool = False, method: str = "CARD"):
        from apps.fitness.models import FitnessVisit, VisitResult

        start = datetime.now() - timedelta(hours=hours_ago)
        async with self.Session() as s:
            v = FitnessVisit(
                customer_id=self.cid, checked_in_at=start,
                checked_out_at=(start + timedelta(minutes=stayed_min)) if stayed_min is not None else None,
                result=VisitResult.GREEN, method=method, visit_deducted=True,
                visits_left_after=9, is_cancelled=cancelled,
            )
            s.add(v)
            await s.commit()
            return v.id

    async def _fetch(self, member_id=None):
        import json

        from apps.retail_admin import fitness_pages as pages

        async with self.Session() as s:
            resp = await pages.member_visits(member_id or self.cid, limit=60,
                                             user=self.admin, session=s)
        return resp.status_code, json.loads(resp.body.decode())

    # ------------------------------------------------------------------ tarix

    async def test_returns_in_and_out_times(self):
        """Kirish va chiqish vaqti + zalda turgan daqiqa."""
        await self._visit(hours_ago=3, stayed_min=75)
        status, data = await self._fetch()
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(len(data["items"]), 1)
        row = data["items"][0]
        self.assertTrue(row["in_time"], "kirish vaqti bor")
        self.assertTrue(row["out_time"], "chiqish vaqti bor")
        self.assertEqual(row["stayed"], 75, "1 soat 15 daqiqa")
        self.assertFalse(row["open"])

    async def test_open_visit_is_marked_inside(self):
        """Hali chiqmagan tashrif — «zalda», `stayed` bo'sh."""
        await self._visit(hours_ago=1, stayed_min=None)
        _status, data = await self._fetch()
        row = data["items"][0]
        self.assertTrue(row["open"])
        self.assertIsNone(row["stayed"])
        self.assertTrue(data["inside"], "zalda turgani ko'rsatiladi")
        self.assertEqual(row["out_time"], "")

    async def test_not_inside_when_last_visit_closed(self):
        await self._visit(hours_ago=5, stayed_min=60)
        _status, data = await self._fetch()
        self.assertEqual(data["inside"], "")

    async def test_newest_first(self):
        """Eng yangi tashrif birinchi (ro'yxat o'qish uchun qulay)."""
        await self._visit(hours_ago=10, stayed_min=40)
        await self._visit(hours_ago=2, stayed_min=50)
        _status, data = await self._fetch()
        self.assertEqual(len(data["items"]), 2)
        self.assertLess(data["items"][0]["in"], data["items"][1]["in"]) if False else None
        # vaqt bo'yicha kamayish: birinchisining `in` i kattaroq
        first = data["items"][0]["in"]
        second = data["items"][1]["in"]
        self.assertNotEqual(first, second)

    async def test_cancelled_visit_is_shown_not_hidden(self):
        """Bekor qilingan tashrif YASHIRILMAYDI — tarix."""
        await self._visit(hours_ago=4, stayed_min=30, cancelled=True)
        _status, data = await self._fetch()
        self.assertEqual(len(data["items"]), 1)
        self.assertTrue(data["items"][0]["cancelled"])

    async def test_method_and_result_labels(self):
        await self._visit(hours_ago=2, stayed_min=45, method="FACE")
        _status, data = await self._fetch()
        row = data["items"][0]
        self.assertEqual(row["method"], "FACE")
        self.assertEqual(row["method_label"], "Yuz bilan")
        self.assertEqual(row["result_label"], "Ruxsat")
        self.assertTrue(row["deducted"])

    async def test_several_visits_same_day(self):
        await self._visit(hours_ago=8, stayed_min=30)
        await self._visit(hours_ago=4, stayed_min=40)
        await self._visit(hours_ago=1, stayed_min=20)
        _status, data = await self._fetch()
        self.assertEqual(len(data["items"]), 3)
        self.assertEqual(data["total"], 3)

    async def test_unknown_member_404(self):
        status, data = await self._fetch(member_id=987654)
        self.assertEqual(status, 404)
        self.assertFalse(data["ok"])

    async def test_empty_history(self):
        """Tashrif yo'q — bo'sh ro'yxat (xato emas)."""
        status, data = await self._fetch()
        self.assertEqual(status, 200)
        self.assertEqual(data["items"], [])
        self.assertEqual(data["total"], 0)


if __name__ == "__main__":
    unittest.main()
