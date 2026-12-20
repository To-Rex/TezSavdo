"""Kitchen v2 — 4-bosqich: GPS davomat (policy, challenge, start/end, hisobot, tuzatish) — real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_kitchen_v2_attendance.py' -v
"""
import json
import os
import unittest
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import func, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")
LAT, LNG = Decimal("41.2850000"), Decimal("69.2040000")


class FakeRequest:
    def __init__(self, method="POST", path="/k", key=None):
        self.method, self.headers = method, ({"Idempotency-Key": key or str(uuid.uuid4())})
        self.url = SimpleNamespace(path=path, scheme="https", netloc="t", query="")
        self.state = SimpleNamespace()


def body(resp):
    return json.loads(resp.body)


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class KitchenV2AttendanceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False), "PYTHON_DOTENV_DISABLED": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401

        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Kitchen V2 attendance", db_url=await self.new_db("tenant"))).id
        from apps.branch.models import Branch
        from apps.user.models import User, UserType

        async with tenancy.tenant_session(self.tid) as s:
            b = Branch(name="Chilonzor", company_id=self.tid, external_id="F-01")
            s.add(b)
            await s.flush()
            self.b1 = b.id
            self.platform = User(username="platform", email="p@mx.uz", password="x", user_type=UserType.SUPERADMIN, company_id=None)
            self.manager = User(username="manager", email="m@k.uz", password="x", user_type=UserType.MANAGER, company_id=self.tid, branch_id=b.id)
            self.cook = User(username="cook", email="c@k.uz", password="x", user_type=UserType.COOK, company_id=self.tid, branch_id=b.id)
            self.waiter = User(username="waiter", email="w@k.uz", password="x", user_type=UserType.WAITER, company_id=self.tid, branch_id=b.id)
            s.add_all([self.platform, self.manager, self.cook, self.waiter])
            await s.commit()

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_kv2a_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def call(self, fn, user, *args, **kw):
        async with self.tenancy.tenant_session(self.tid) as s:
            return await fn(*args, session=s, user=user, **kw)

    async def challenge(self, user, action, device="dev-1"):
        from apps.kitchen.v2.routes_attendance import create_challenge
        from apps.kitchen.v2.schemas import ChallengeIn
        return body(await self.call(create_challenge, user, ChallengeIn(action=action, device_id=device), FakeRequest()))["challenge_id"]

    @staticmethod
    def loc(lat=LAT, lng=LNG, acc="12", age=0, mocked=False):
        from apps.kitchen.v2.schemas import LocationIn
        return LocationIn(latitude=lat, longitude=lng, accuracy_m=acc, captured_at=datetime.now(timezone.utc) - timedelta(seconds=age), is_mocked=mocked)

    async def test_policy_challenge_sessions_and_corrections(self):
        from apps.branch.models import Branch
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.routes_attendance import (correct_session, end_session, get_policy, my_attendance, put_policy,
                                                       sessions_report, start_session)
        from apps.kitchen.v2.schemas import (AttendanceCorrectionIn, AttendanceEndIn, AttendancePolicyPut, AttendanceStartIn,
                                             GeofenceIn)

        C, M = self.cook, self.manager
        # Policy ham, filial joylashuvi ham yo'q → 409
        with self.assertRaises(V2Error) as ctx:
            await self.call(get_policy, C, branch_id=None)
        self.assertEqual(ctx.exception.code, "ATTENDANCE_POLICY_MISSING")
        async with self.tenancy.tenant_session(self.tid) as s:   # filial nuqtasi xaritadan belgilangan → standart qoida (version 0)
            await s.execute(update(Branch).where(Branch.id == self.b1).values(latitude=LAT, longitude=LNG))
            await s.commit()
        p = await self.call(get_policy, C, branch_id=None)
        self.assertEqual((p["geofence"]["radius_m"], p["max_accuracy_m"], p["version"]), (150, 50, 0))
        # Platform policy: kompaniya egasi/menejeri yoza olmaydi
        put = AttendancePolicyPut(expected_version=0, geofence=GeofenceIn(latitude=LAT, longitude=LNG, radius_m=100), max_accuracy_m=30)
        with self.assertRaises(V2Error) as ctx:
            await self.call(put_policy, M, self.b1, put, FakeRequest())
        self.assertEqual(ctx.exception.code, "PLATFORM_ONLY")
        r = body(await self.call(put_policy, self.platform, self.b1, put, FakeRequest()))
        self.assertEqual(r, {"branch_id": self.b1, "version": 1})
        with self.assertRaises(V2Error) as ctx:
            await self.call(put_policy, self.platform, self.b1, put, FakeRequest())
        self.assertEqual(ctx.exception.code, "VERSION_CONFLICT")
        p = await self.call(get_policy, self.waiter, branch_id=None)
        self.assertEqual((p["geofence"]["radius_m"], p["max_accuracy_m"], p["version"]), (100, 30, 1))

        # Start: GPS tekshiruvlari
        for kw, code in (({"mocked": True}, "GPS_MOCKED"), ({"acc": "45"}, "GPS_LOW_ACCURACY"), ({"age": 120}, "GPS_STALE"),
                         ({"age": -30}, "GPS_CLOCK_SKEW"), ({"lat": Decimal("41.2950000")}, "GPS_OUTSIDE")):
            with self.assertRaises(V2Error) as ctx:
                await self.call(start_session, C, AttendanceStartIn(challenge_id=await self.challenge(C, "START"), device_id="dev-1", location=self.loc(**kw)), FakeRequest(), branch_id=None)
            self.assertEqual(ctx.exception.code, code, kw)
        self.assertGreater(ctx.exception.details["distance_m"], 100)
        ch = await self.challenge(C, "START")
        with self.assertRaises(V2Error) as ctx:   # boshqa qurilma
            await self.call(start_session, C, AttendanceStartIn(challenge_id=ch, device_id="dev-2", location=self.loc()), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "CHALLENGE_INVALID")
        with self.assertRaises(V2Error) as ctx:   # boshqa xodimning challenge'i
            await self.call(start_session, self.waiter, AttendanceStartIn(challenge_id=ch, device_id="dev-1", location=self.loc()), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "CHALLENGE_INVALID")
        k, start_in = str(uuid.uuid4()), AttendanceStartIn(challenge_id=ch, device_id="dev-1", location=self.loc())
        st = body(await self.call(start_session, C, start_in, FakeRequest(key=k), branch_id=None))
        self.assertEqual((st["status"], st["gps_verified"], st["version"], st["user_id"]), ("OPEN", True, 1, C.id))
        replay = body(await self.call(start_session, C, start_in, FakeRequest(key=k), branch_id=None))
        self.assertEqual(replay, st)                                                    # replay — consumed challenge xato bermaydi
        with self.assertRaises(V2Error) as ctx:   # ishlatilgan challenge, yangi kalit
            await self.call(start_session, C, AttendanceStartIn(challenge_id=ch, device_id="dev-1", location=self.loc()), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "CHALLENGE_CONSUMED")
        with self.assertRaises(V2Error) as ctx:   # ikkinchi ochiq sessiya yo'q
            await self.call(start_session, C, AttendanceStartIn(challenge_id=await self.challenge(C, "START"), device_id="dev-1", location=self.loc()), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "ATTENDANCE_ALREADY_OPEN")
        from apps.kitchen.v2.models import KitchenAttendanceChallenge
        exp = await self.challenge(C, "END")
        async with self.tenancy.tenant_session(self.tid) as s:   # muddati o'tgan challenge
            await s.execute(update(KitchenAttendanceChallenge).where(KitchenAttendanceChallenge.challenge_id == exp)
                            .values(expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)))
            await s.commit()
        me = await self.call(my_attendance, C, branch_id=None, date_from=None, date_to=None, cursor=None, limit=50)
        self.assertEqual((me["current_session"]["id"], len(me["items"])), (st["session_id"], 1))
        self.assertIsNone(me["items"][0]["worked_seconds"])

        # End
        with self.assertRaises(V2Error) as ctx:
            await self.call(end_session, C, AttendanceEndIn(session_id=st["session_id"], expected_version=1, challenge_id=exp, device_id="dev-1", location=self.loc()), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "CHALLENGE_EXPIRED")
        with self.assertRaises(V2Error) as ctx:   # START challenge bilan END bo'lmaydi
            await self.call(end_session, C, AttendanceEndIn(session_id=st["session_id"], expected_version=1, challenge_id=await self.challenge(C, "START"), device_id="dev-1", location=self.loc()), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "CHALLENGE_INVALID")
        with self.assertRaises(V2Error) as ctx:   # egasi emas
            await self.call(end_session, self.waiter, AttendanceEndIn(session_id=st["session_id"], expected_version=1, challenge_id=await self.challenge(self.waiter, "END"), device_id="dev-1", location=self.loc()), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")
        with self.assertRaises(V2Error) as ctx:   # require_gps_at_end → joylashuvsiz yopilmaydi
            await self.call(end_session, C, AttendanceEndIn(session_id=st["session_id"], expected_version=1, challenge_id=await self.challenge(C, "END"), device_id="dev-1", location=None), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "GPS_UNKNOWN")
        en = body(await self.call(end_session, C, AttendanceEndIn(session_id=st["session_id"], expected_version=1, challenge_id=await self.challenge(C, "END"), device_id="dev-1", location=self.loc()), FakeRequest(), branch_id=None))
        self.assertEqual((en["status"], en["version"], en["gps_verified"], en["requires_review"]), ("CLOSED", 2, True, False))
        self.assertGreaterEqual(en["worked_seconds"], 0)
        with self.assertRaises(V2Error) as ctx:
            await self.call(end_session, C, AttendanceEndIn(session_id=st["session_id"], expected_version=2, challenge_id=await self.challenge(C, "END"), device_id="dev-1", location=self.loc()), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "ATTENDANCE_NOT_OPEN")
        self.assertIsNone((await self.call(my_attendance, C, branch_id=None, date_from=None, date_to=None, cursor=None, limit=50))["current_session"])

        # Hisobot va tuzatish — faqat menejer/egasi
        with self.assertRaises(V2Error) as ctx:
            await self.call(sessions_report, self.waiter, branch_id=None, date_from=None, date_to=None, user_id=None, status=None, cursor=None, limit=50)
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")
        rep = await self.call(sessions_report, M, branch_id=None, date_from=date.today(), date_to=date.today(), user_id=C.id, status=None, cursor=None, limit=50)
        self.assertEqual([x["id"] for x in rep.items], [st["session_id"]])
        self.assertEqual(len((await self.call(sessions_report, M, branch_id=None, date_from=date.today() - timedelta(days=3), date_to=date.today() - timedelta(days=2),
                                              user_id=None, status=None, cursor=None, limit=50)).items), 0)
        now = datetime.now(timezone.utc).replace(microsecond=0)
        start, end = now - timedelta(hours=2), now - timedelta(hours=1)
        with self.assertRaises(V2Error) as ctx:
            await self.call(correct_session, M, st["session_id"], AttendanceCorrectionIn(expected_version=2, started_at=start, ended_at=start - timedelta(hours=1), reason="x"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "INTERVAL_INVALID")
        with self.assertRaises(V2Error) as ctx:   # kelajak
            await self.call(correct_session, M, st["session_id"], AttendanceCorrectionIn(expected_version=2, started_at=start, ended_at=now + timedelta(hours=2), reason="x"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "INTERVAL_INVALID")
        cr = body(await self.call(correct_session, M, st["session_id"], AttendanceCorrectionIn(expected_version=2, started_at=start, ended_at=end, reason="Chiqishni unutgan"), FakeRequest(), branch_id=None))
        self.assertEqual((cr["status"], cr["version"], cr["worked_seconds"]), ("CORRECTED", 3, 3600))
        rep = await self.call(sessions_report, M, branch_id=None, date_from=None, date_to=None, user_id=C.id, status="CORRECTED", cursor=None, limit=50)
        self.assertEqual((rep.items[0]["gps_verified"], rep.items[0]["requires_review"], rep.items[0]["effective_started_at"]),
                         (False, False, start.astimezone(timezone(timedelta(hours=5))).isoformat()))
        self.assertTrue(rep.items[0]["started_at"] != rep.items[0]["effective_started_at"])   # asl vaqt saqlanadi


    async def test_concurrent_start_keeps_one_open_session(self):
        """Spec v2 U15 regressiyasi: bir xodim ikki qurilmadan bir vaqtda ish boshlasa — bitta OPEN sessiya (DB unikal indeks),
        ikkinchisi 409; server vaqti yakuniy."""
        import asyncio

        from apps.branch.models import Branch
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.models import KitchenAttendanceSession
        from apps.kitchen.v2.routes_attendance import start_session
        from apps.kitchen.v2.schemas import AttendanceStartIn

        async with self.tenancy.tenant_session(self.tid) as s:
            await s.execute(update(Branch).where(Branch.id == self.b1).values(latitude=LAT, longitude=LNG))
            await s.commit()
        C = self.cook
        ch1, ch2 = await self.challenge(C, "START", "dev-1"), await self.challenge(C, "START", "dev-2")

        async def start(ch, dev):
            return body(await self.call(start_session, C, AttendanceStartIn(challenge_id=ch, device_id=dev, location=self.loc()), FakeRequest(), branch_id=None))

        results = await asyncio.gather(start(ch1, "dev-1"), start(ch2, "dev-2"), return_exceptions=True)
        ok = [r for r in results if isinstance(r, dict)]
        errs = [r for r in results if isinstance(r, Exception)]
        self.assertEqual(len(ok), 1, results)
        self.assertTrue(isinstance(errs[0], V2Error) and errs[0].status == 409, errs)
        async with self.tenancy.tenant_session(self.tid) as s:
            n = (await s.execute(select(func.count(KitchenAttendanceSession.id)).where(
                KitchenAttendanceSession.user_id == C.id, KitchenAttendanceSession.status == "OPEN"))).scalar()
        self.assertEqual(n, 1)


if __name__ == "__main__":
    unittest.main()
