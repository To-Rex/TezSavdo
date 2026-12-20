"""Fitnes: xodimlar yuz terminalida + bir martalik (kunlik) mijozlar — egasining talabi 2026-12-04.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \\
        uv run python -m unittest tests.test_fitness_staff_guests -v

Sof qoidalar (raqam oralig'i, xodim holati) bazasiz; qolgani haqiqiy PostgreSQL bilan: xodim qatori, ORM
ilgaklari (blok → yopiladi), ko'prik rasm yo'li, xodim o'tishi (tashrif yaratmaydi, kirdi/chiqdi), `NOT IN` +
NULL regressiyasi, sozlama saqlanganda PIN / narxlar yo'qolmasligi, bir martalik sotuv (smena, sotuv, storno,
notanish surat bog'lanishi).
"""
import json
import os
import unittest
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.requests import Request

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


def jreq(path: str, data: dict, method: str = "POST", query: bytes = b""):
    body = json.dumps(data).encode()
    sent = {"done": False}

    async def receive():
        if sent["done"]:
            return {"type": "http.disconnect"}
        sent["done"] = True
        return {"type": "http.request", "body": body, "more_body": False}

    return Request({"type": "http", "http_version": "1.1", "method": method, "scheme": "https",
                    "server": ("market.test", 443), "client": ("127.0.0.1", 0), "root_path": "",
                    "path": path, "raw_path": path.encode(), "query_string": query,
                    "headers": [(b"host", b"market.test"), (b"content-type", b"application/json")],
                    "app": None}, receive)


def _as_dict(resp) -> dict:
    if isinstance(resp, dict):
        return resp
    try:
        return json.loads(getattr(resp, "body", b"{}"))
    except Exception:  # noqa: BLE001
        return {}


def _jpeg() -> bytes:
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (320, 240), (120, 140, 160)).save(buf, format="JPEG")
    return buf.getvalue()


# --------------------------------------------------------------------------- sof qoidalar


class StaffNumberTests(unittest.TestCase):
    def test_member_and_staff_numbers_never_collide(self):
        from apps.fitness import people

        self.assertEqual(people.member_no(1532), "mx1532")
        self.assertEqual(people.staff_no(12), "mx3000000012")
        self.assertEqual(people.parse("mx1532"), (people.MEMBER, 1532))
        self.assertEqual(people.parse("mx3000000012"), (people.STAFF, 12))
        # eng katta a'zo id si ham a'zo bo'lib qoladi, xodim oralig'i undan katta
        self.assertEqual(people.parse(people.member_no(people.MAX_MEMBER_ID))[0], people.MEMBER)
        self.assertGreater(people.STAFF_BASE, people.MAX_MEMBER_ID)
        # oraliqlar orasidagi son — hech kim emas (boshqa odamning rasmi chiqmasin)
        self.assertIsNone(people.parse("mx2500000000"))
        for bad in ("", "mx", "mx12a", "MX12", "12", None, "mx-5", "mx0"):
            self.assertIsNone(people.parse(bad), bad)

    def test_bridge_still_treats_staff_numbers_as_ours(self):
        """Ko'prik qayta o'rnatilmaydi: uning qoidasi (`mx` + raqam) xodim raqamini ham «o'ziniki» deb biladi
        va rasm so'rovida aynan shu sonni yuboradi."""
        import importlib.util
        import pathlib

        root = pathlib.Path(__file__).resolve().parents[1] / "bridge"
        spec = importlib.util.spec_from_file_location("mxb_config_probe", root / "mxbridge" / "config.py")
        if spec is None or spec.loader is None:
            self.skipTest("bridge/ yo'q")
        try:
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        except Exception as e:  # noqa: BLE001 — ko'prik bog'liqliklari bu venv da bo'lmasligi mumkin
            self.skipTest(f"ko'prik moduli yuklanmadi: {e}")
        from apps.fitness import people

        number = people.staff_no(7)
        self.assertTrue(module.is_ours(number))
        self.assertEqual(people.classify_number(int(number[len(module.EMPLOYEE_PREFIX):])), (people.STAFF, 7))


class StaffStateTests(unittest.TestCase):
    def state(self, **kw):
        from apps.fitness import access as acc

        base = dict(enabled=True, exists=True, active=True, on_terminal=True, has_photo=True, consent=True,
                    now=datetime(2026, 12, 4, 10, 0), today=date(2026, 12, 4))
        base.update(kw)
        return acc.staff_state(**base)

    def test_open_when_attached_with_photo_and_consent(self):
        st = self.state()
        self.assertEqual(st.state, "OPEN")
        self.assertGreater(st.valid_to, datetime(2036, 1, 1))

    def test_blocked_staff_is_closed_not_deleted(self):
        st = self.state(active=False)
        self.assertEqual((st.state, st.reason), ("CLOSED", "staff_blocked"))
        # uzoq bloklangan — terminaldan olinadi (sig'im bo'shaydi)
        old = self.state(active=False, closed_since=date(2026, 10, 1), keep_days=30)
        self.assertEqual(old.state, "ABSENT")

    def test_absent_cases(self):
        for kw, reason in ((dict(enabled=False), "face_disabled"), (dict(exists=False), "staff_deleted"),
                           (dict(on_terminal=False), "staff_off"), (dict(has_photo=False), "no_photo"),
                           (dict(consent=False), "no_consent")):
            st = self.state(**kw)
            self.assertEqual((st.state, st.reason), ("ABSENT", reason), kw)


class GuestPriceSettingTests(unittest.TestCase):
    def test_guest_prices_are_cleaned(self):
        from apps.fitness import settings as fs

        raw = {fs.GUEST_KEY: [{"name": "Bir kunlik", "price": "50 000"}, {"name": "", "price": 1000},
                              {"name": "Manfiy", "price": -5}, "buzuq", {"name": "Trener bilan", "price": 90000}]}
        self.assertEqual(fs.guest_prices(raw), [{"name": "Bir kunlik", "price": 50000},
                                                {"name": "Trener bilan", "price": 90000}])
        self.assertEqual(fs.guest_prices({}), [])

    def test_keep_extra_preserves_non_rule_keys(self):
        from apps.fitness import settings as fs

        merged = {"override_pin_hash": "pbkdf2$x", fs.GUEST_KEY: [{"name": "A", "price": 1}], "expiring_days": 5}
        out = fs.keep_extra(merged, fs.normalize(merged))
        self.assertEqual(out["override_pin_hash"], "pbkdf2$x")
        self.assertEqual(out[fs.GUEST_KEY], [{"name": "A", "price": 1}])
        self.assertEqual(out["expiring_days"], 5)


# --------------------------------------------------------------------------- haqiqiy baza


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class StaffAndGuestDbTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from unittest.mock import patch

        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
                                           "PYTHON_DOTENV_DISABLED": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401
        import app  # noqa: F401

        self.tenancy = tenancy
        from apps.product import images as product_images
        product_images.use_store(product_images.MemoryImageStore())
        self.addCleanup(product_images.use_store, None)
        default = patch.object(tenancy, "DEFAULT_TENANT_ID", None)
        default.start()
        self.addCleanup(default.stop)
        from apps.fitness import terminal_worker
        self.kicked: list[int] = []
        kick = patch.object(terminal_worker, "kick", lambda tid: self.kicked.append(tid))
        kick.start()
        self.addCleanup(kick.stop)
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Fitnes", db_url=await self.new_db("fit"))).id
        tenancy.set_current_tenant(self.tid)
        from apps.company.models import Company
        from apps.customer.models import Customer
        from apps.fitness.models import FitnessMember, FitnessTerminal
        from apps.user.models import User, UserType

        async with tenancy.tenant_session(self.tid) as s:
            company = (await s.execute(select(Company).where(Company.id == self.tid))).scalar_one()
            company.business_type = "FITNESS"
            self.adm = User(username="boss", email="b@c.uz", password="x", user_type=UserType.ADMIN,
                            company_id=self.tid, first_name="Bobur", last_name="Admin")
            # resepshn — MENEJER (fitnes bo'limiga yozish huquqi bor; kassir faqat ko'radi — `di.ROLE_ACCESS`)
            self.cashier = User(username="kassir", email="k@c.uz", password="x", user_type=UserType.MANAGER,
                                company_id=self.tid, first_name="Malika", last_name="Yusupova")
            self.coach = User(username="trener", email="t@c.uz", password="x", user_type=UserType.CASHIER,
                              company_id=self.tid, first_name="Bekzod", last_name="Karimov")
            s.add_all([self.adm, self.cashier, self.coach])
            member = Customer(name="Ali Valiyev", company_id=self.tid)
            s.add(member)
            await s.flush()
            self.member_id = member.id
            s.add(FitnessMember(customer_id=member.id))
            s.add(FitnessTerminal(bridge_id=1, serial="DS-T1", name="Eshik", direction="BOTH", is_active=True))
            await s.commit()
            self.coach_id, self.cashier_id, self.adm_id = self.coach.id, self.cashier.id, self.adm.id
        async with tenancy.control_session() as control:
            await control.execute(text("UPDATE tenants SET business_type = 'FITNESS' WHERE id = :t"), {"t": self.tid})
            await control.commit()
        await tenancy.refresh_tenants(force=True)

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_fitstaff_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def enable(self, values=None):
        from apps.fitness import service as fsvc

        async with self.tenancy.tenant_session(self.tid) as s:
            setting = await fsvc.get_setting(s)
            setting.values = {**(setting.values or {}), "face_enabled": True, **(values or {})}
            await s.commit()

    async def user(self, s, uid):
        from apps.user.models import User

        return (await s.execute(select(User).where(User.id == uid))).scalar_one()

    async def attach_coach(self, s, *, on=True):
        from apps.fitness import photos
        from apps.fitness.models import FitnessStaffFace

        key, _v = photos.save_staff(None, tenant_id=self.tid, user_id=self.coach_id, raw=_jpeg())
        s.add(FitnessStaffFace(user_id=self.coach_id, on_terminal=on, photo_key=key,
                               face_consent_at=datetime.now(), face_consent_by="boss"))
        await s.flush()

    async def staff_rows(self, s):
        from apps.fitness.models import FitnessTerminalPerson

        return (await s.execute(select(FitnessTerminalPerson).where(
            FitnessTerminalPerson.user_id == self.coach_id))).scalars().all()

    # ------------------------------------------------------------------ xodim terminalda

    async def test_staff_row_and_job(self):
        from apps.fitness import bridge_sync as bsync
        from apps.fitness import people

        await self.enable()
        async with self.tenancy.tenant_session(self.tid) as s:
            await self.attach_coach(s)
            changed = await bsync.refresh_all(s)
            await s.commit()
            self.assertEqual(changed, 1)
            [row] = await self.staff_rows(s)
            self.assertEqual((row.state, row.employee_no, row.customer_id), ("OPEN", people.staff_no(self.coach_id), None))
            self.assertEqual(row.name, "Bekzod Karimov")
            jobs = await bsync.state_jobs(s, 1, enabled=True)
            self.assertEqual([(j["employee_no"], j["type"]) for j in jobs], [(people.staff_no(self.coach_id), "UPSERT")])
            self.assertTrue(jobs[0]["photo_version"])
            # o'zgarish bo'lmasa — `rev` oshmaydi (ko'prikka bekor ish yo'q)
            rev = row.rev
            self.assertEqual(await bsync.refresh_staff(s, self.coach_id), 0)
            self.assertEqual(row.rev, rev)

    async def test_blocking_staff_closes_through_hooks(self):
        """Xodim «Xodimlar» sahifasida bloklansa — ORM ilgagi belgi qo'yadi, fon ishchi terminalda yopadi."""
        from apps.fitness import bridge_sync as bsync
        from apps.fitness import terminal_worker
        from apps.fitness.models import FitnessAccessMark
        from apps.user.models import UserStatus

        await self.enable()
        # ilgaklar ilova ko'tarilganda o'rnatiladi (`app.py` lifespan) — testda qo'lda; kompaniya turi joriy
        # kompaniyadan olinadi (prod'da baza nomidan — `company_<id>_db`)
        from apps.fitness import access_hooks

        access_hooks.install()
        self.tenancy.set_current_tenant(self.tid)
        async with self.tenancy.tenant_session(self.tid) as s:
            await self.attach_coach(s)
            await bsync.refresh_all(s)
            await s.commit()
            await terminal_worker.run_marks(s)              # yaratish belgilari tozalansin
        async with self.tenancy.tenant_session(self.tid) as s:
            coach = await self.user(s, self.coach_id)
            coach.user_status = UserStatus.BLOCKED
            await s.commit()
            marks = (await s.execute(select(FitnessAccessMark.reason))).scalars().all()
            self.assertIn(f"staff:{self.coach_id}", marks)
            self.assertIn(self.tid, self.kicked)
            await terminal_worker.run_marks(s)
            [row] = await self.staff_rows(s)
            self.assertEqual((row.state, row.reason), ("CLOSED", "staff_blocked"))
            # qayta faollashtirilsa — ochiladi
            coach = await self.user(s, self.coach_id)
            coach.user_status = UserStatus.ACTIVE
            await s.commit()
            await terminal_worker.run_marks(s)
            await s.refresh(row)
            self.assertEqual(row.state, "OPEN")

    async def test_detaching_staff_removes_from_terminal(self):
        from apps.fitness import bridge_sync as bsync
        from apps.fitness.models import FitnessStaffFace

        await self.enable()
        async with self.tenancy.tenant_session(self.tid) as s:
            await self.attach_coach(s)
            await bsync.refresh_all(s)
            card = (await s.execute(select(FitnessStaffFace))).scalar_one()
            card.on_terminal = False
            await bsync.refresh_staff(s, self.coach_id)
            [row] = await self.staff_rows(s)
            self.assertEqual((row.state, row.reason), ("ABSENT", "staff_off"))

    async def test_deleted_user_row_survives_and_goes_absent(self):
        """Xodim bazadan o'chirilsa ham terminal qatori qoladi (FK yo'q) va ABSENT bo'ladi — terminaldan olinadi."""
        from apps.fitness import bridge_sync as bsync

        await self.enable()
        async with self.tenancy.tenant_session(self.tid) as s:
            await self.attach_coach(s)
            await bsync.refresh_all(s)
            await s.commit()
            await s.execute(text("DELETE FROM users WHERE id = :u"), {"u": self.coach_id})
            await s.commit()
            await bsync.refresh_all(s)
            await s.commit()
            [row] = await self.staff_rows(s)
            self.assertEqual((row.state, row.reason), ("ABSENT", "staff_deleted"))

    async def test_run_due_handles_staff_rows(self):
        """`next_check_at` o'tgan xodim qatori fon ishchini yiqitmaydi (avval `int(None)` bo'lardi)."""
        from apps.fitness import bridge_sync as bsync
        from apps.fitness import terminal_worker

        await self.enable()
        async with self.tenancy.tenant_session(self.tid) as s:
            await self.attach_coach(s)
            await bsync.refresh_all(s)
            [row] = await self.staff_rows(s)
            row.next_check_at = datetime.now() - timedelta(minutes=1)
            await s.commit()
            await terminal_worker.run_due(s)
            await s.refresh(row)
            self.assertGreater(row.next_check_at, datetime.now())

    async def test_bridge_photo_route_serves_staff_and_not_members_by_mistake(self):
        from fastapi import HTTPException

        from apps.fitness import bridge_routes as routes
        from apps.fitness import bridge_sync as bsync
        from apps.fitness import people
        from apps.fitness.bridge_auth import BridgeCtx

        await self.enable()
        ctx = BridgeCtx(bridge_id=1, tenant_id=self.tid, branch_id=None, row=object())
        async with self.tenancy.tenant_session(self.tid) as s:
            await self.attach_coach(s)
            await bsync.refresh_all(s)
            await s.commit()
            number = int(people.staff_no(self.coach_id)[2:])
            resp = await routes.photo(number, ctx=ctx, session=s)
            self.assertEqual(resp.media_type, "image/jpeg")
            self.assertTrue(resp.body.startswith(b"\xff\xd8"))
            for wrong in (self.coach_id, 2_500_000_000):         # oddiy id — a'zo; oraliqdagi son — hech kim
                with self.assertRaises(HTTPException):
                    await routes.photo(wrong, ctx=ctx, session=s)

    async def push(self, events):
        from apps.fitness import bridge_routes as routes
        from apps.fitness.bridge_auth import BridgeCtx

        ctx = BridgeCtx(bridge_id=1, tenant_id=self.tid, branch_id=None, row=object())
        async with self.tenancy.tenant_session(self.tid) as s:
            return _as_dict(await routes.push_events(jreq("/x", {"events": events}), ctx=ctx, session=s))

    async def test_staff_passage_is_logged_without_visit_and_alternates(self):
        from apps.fitness import people
        from apps.fitness.models import FitnessTerminalEvent, FitnessVisit

        await self.enable()
        no = people.staff_no(self.coach_id)
        t0 = datetime.now().replace(microsecond=0) - timedelta(hours=2)
        events = [{"terminal": "DS-T1", "serial_no": str(i), "kind": "FACE_OK", "employee_no": no,
                   "time": (t0 + delta).isoformat()}
                  for i, delta in enumerate((timedelta(0), timedelta(seconds=20), timedelta(minutes=50)), start=1)]
        out = await self.push(events)
        self.assertEqual(out["accepted"], ["1", "2", "3"])
        async with self.tenancy.tenant_session(self.tid) as s:
            rows = (await s.execute(select(FitnessTerminalEvent).order_by(FitnessTerminalEvent.happened_at))
                    ).scalars().all()
            self.assertEqual([(r.user_id, r.customer_id) for r in rows], [(self.coach_id, None)] * 3)
            self.assertEqual([(r.direction, r.reason) for r in rows],
                             [("IN", "staff"), ("IN", "repeat_scan"), ("OUT", "staff")])
            self.assertEqual((await s.execute(select(FitnessVisit))).scalars().all(), [])   # tashrif yo'q

    async def test_not_on_terminal_list_survives_staff_rows(self):
        """Regressiya: xodim qatori OCHIQ bo'lsa ham «Rasmi bor, lekin terminalda yo'q» ro'yxati bo'shab qolmasin
        (`NOT IN (…, NULL)`)."""
        from apps.fitness import bridge_sync as bsync
        from apps.fitness import photos
        from apps.fitness.models import FitnessMember
        from apps.retail_admin import fitness_terminal_pages as pages

        await self.enable()
        async with self.tenancy.tenant_session(self.tid) as s:
            await self.attach_coach(s)
            member = (await s.execute(select(FitnessMember))).scalar_one()
            member.photo_key, _v = photos.save(None, tenant_id=self.tid, customer_id=self.member_id, raw=_jpeg())
            member.face_consent_at = datetime.now()
            await bsync.refresh_all(s)
            await s.commit()
            self.assertEqual(len(await self.staff_rows(s)), 1)
            missing = await pages._not_on_terminal(s, enabled=True)
            self.assertEqual([m["customer_id"] for m in missing], [self.member_id])

    async def test_staff_routes_need_admin(self):
        from apps.retail_admin import fitness_staff_pages as pages

        await self.enable()
        async with self.tenancy.tenant_session(self.tid) as s:
            cashier = await self.user(s, self.cashier_id)
            resp = await pages.staff_toggle(self.coach_id, jreq("/x", {"on": True}), user=cashier, session=s)
            self.assertEqual(resp.status_code, 403)                # menejer o'ziga / boshqaga eshik ocholmaydi
            adm = await self.user(s, self.adm_id)
            resp = await pages.staff_toggle(self.coach_id, jreq("/x", {"on": True}), user=adm, session=s)
            self.assertEqual(resp.status_code, 200)
            state = _as_dict(await pages.staff_state(self.coach_id, user=adm, session=s))
            self.assertTrue(state["on_terminal"])
            self.assertFalse(state["will_send"])                   # rasm va rozilik hali yo'q
            self.assertEqual(state["title"], "Rasm yo'q")

    async def test_users_page_marks_only_in_fitness(self):
        from apps.retail_admin import routes as R

        await self.enable()
        async with self.tenancy.tenant_session(self.tid) as s:
            await self.attach_coach(s)
            from apps.fitness import bridge_sync as bsync
            await bsync.refresh_all(s)
            await s.commit()
            faces = await R._staff_faces(s, [self.coach_id, self.cashier_id])
            self.assertEqual(faces, {self.coach_id: {"on": True, "photo": True, "open": True}})

    # ------------------------------------------------------------------ sozlama saqlash

    async def test_settings_save_keeps_pin_and_guest_prices(self):
        from apps.fitness import service as fsvc
        from apps.retail_admin import fitness_pages as pages

        async with self.tenancy.tenant_session(self.tid) as s:
            await fsvc.set_override_pin(s, "1357")
            setting = await fsvc.get_setting(s)
            setting.values = {**setting.values, "guest_prices": [{"name": "Kunlik", "price": 40000}]}
            await s.commit()

        async def receive():
            return {"type": "http.request", "body": b"expiring_days=5&club_name=Olimp", "more_body": False}

        req = Request({"type": "http", "http_version": "1.1", "method": "POST", "scheme": "https", "path": "/x",
                       "raw_path": b"/x", "query_string": b"", "root_path": "", "server": ("t", 443),
                       "client": ("127.0.0.1", 0),
                       "headers": [(b"content-type", b"application/x-www-form-urlencoded")]}, receive)
        async with self.tenancy.tenant_session(self.tid) as s:
            adm = await self.user(s, self.adm_id)
            await pages.fitness_settings_save(req, user=adm, session=s)
        async with self.tenancy.tenant_session(self.tid) as s:
            values = (await fsvc.get_setting(s)).values
            self.assertEqual(values["expiring_days"], 5)
            self.assertTrue(values.get("override_pin_hash"))       # avval jimgina o'chib ketardi
            self.assertEqual(values["guest_prices"], [{"name": "Kunlik", "price": 40000}])

    # ------------------------------------------------------------------ bir martalik mijoz

    async def open_shift(self):
        from apps.fitness import service as fsvc

        async with self.tenancy.tenant_session(self.tid) as s:
            adm = await self.user(s, self.adm_id)
            await fsvc.open_shift(s, branch_id=None, user=adm, opening_cash=Decimal("0"), now=datetime.now())
            await s.commit()

    async def test_guest_sale_needs_prices_and_shift(self):
        from apps.fitness import guests

        async with self.tenancy.tenant_session(self.tid) as s:
            cashier = await self.user(s, self.cashier_id)
            with self.assertRaises(guests.GuestError) as no_price:
                await guests.sell(s, user=cashier, price_index=0, payment="cash")
            self.assertEqual(no_price.exception.code, "no_prices")
            await guests.save_prices(s, [{"name": "Bir kunlik", "price": 50000}])
            await s.commit()
            with self.assertRaises(guests.GuestError) as no_shift:
                await guests.sell(s, user=cashier, price_index=0, payment="cash")
            self.assertEqual(no_shift.exception.code, "no_shift")
            with self.assertRaises(guests.GuestError) as bad_pay:
                await guests.sell(s, user=cashier, price_index=0, payment="bitcoin")
            self.assertEqual(bad_pay.exception.code, "payment_invalid")

    async def test_guest_sale_flows_through_shift_and_can_be_cancelled(self):
        from apps.fitness import guests
        from apps.fitness import service as fsvc
        from apps.fitness.models import FitnessGuestVisit
        from apps.sale.models import Payment, Sale, SaleStatus

        await self.open_shift()
        async with self.tenancy.tenant_session(self.tid) as s:
            await guests.save_prices(s, [{"name": "Bir kunlik", "price": 50000}, {"name": "Trener", "price": 90000}])
            cashier = await self.user(s, self.cashier_id)
            guest = await guests.sell(s, user=cashier, price_index=1, payment="card", name="  Sardor  ",
                                      phone="+998901112233")
            await s.commit()
            sale = (await s.execute(select(Sale).where(Sale.id == guest.sale_id))).scalar_one()
            shift = await fsvc.current_shift(s, None)
            self.assertEqual((sale.origin, sale.total_amount, sale.customer_id), ("FITNESS", Decimal("90000"), None))
            self.assertEqual(sale.fitness_shift_id, shift.id)
            pays = (await s.execute(select(Payment).where(Payment.sale_id == sale.id))).scalars().all()
            self.assertEqual([(p.payment_type.value, p.cash_shift_id) for p in pays], [("CARD", shift.id)])
            self.assertEqual((guest.name, guest.price_name, guest.payment_type), ("Sardor", "Trener", "CARD"))
            # mijoz bazasiga YOZILMAYDI
            self.assertEqual((await s.execute(text("SELECT count(*) FROM customers"))).scalar(), 1)
            start, end = guests.day_bounds(date.today())
            st = await guests.stats(s, start, end)
            self.assertEqual((st.count, st.total, st.inside), (1, Decimal("90000"), 1))
            # kassir bekor qila olmaydi, administrator — ha (pul storno bilan qaytadi)
            with self.assertRaises(guests.GuestError):
                await guests.cancel(s, guest, user=cashier, reason="xato")
            adm = await self.user(s, self.adm_id)
            with self.assertRaises(guests.GuestError):
                await guests.cancel(s, guest, user=adm, reason="")
            await guests.cancel(s, guest, user=adm, reason="Xato to'lov turi")
            await s.commit()
            await s.refresh(sale)
            self.assertEqual(sale.status, SaleStatus.CANCELLED)
            st = await guests.stats(s, start, end)
            self.assertEqual((st.count, st.total), (0, Decimal("0")))
            self.assertTrue((await s.execute(select(FitnessGuestVisit))).scalar_one().is_cancelled)

    async def test_stranger_photo_links_to_guest(self):
        from apps.fitness import guests
        from apps.fitness.models import FitnessGuestVisit

        await self.enable()
        await self.open_shift()
        async with self.tenancy.tenant_session(self.tid) as s:
            await guests.save_prices(s, [{"name": "Bir kunlik", "price": 50000}])
            cashier = await self.user(s, self.cashier_id)
            first = await guests.sell(s, user=cashier, price_index=0, payment="cash",
                                      now=datetime.now() - timedelta(minutes=3))
            second = await guests.sell(s, user=cashier, price_index=0, payment="cash")
            await s.commit()
            first_id, second_id = first.id, second.id
        now = datetime.now().replace(microsecond=0)
        out = await self.push([{"terminal": "DS-T1", "serial_no": "77", "kind": "STRANGER", "employee_no": "",
                                "time": now.isoformat()},
                               {"terminal": "DS-T1", "serial_no": "78", "kind": "STRANGER", "employee_no": "",
                                "time": (now + timedelta(seconds=30)).isoformat()}])
        self.assertEqual(out["accepted"], ["77", "78"])
        async with self.tenancy.tenant_session(self.tid) as s:
            rows = {g.id: g for g in (await s.execute(select(FitnessGuestVisit))).scalars().all()}
            # avval to'lagan — birinchi notanish, keyingisi — ikkinchi
            self.assertIsNotNone(rows[first_id].terminal_event_id)
            self.assertIsNotNone(rows[second_id].terminal_event_id)
            self.assertLess(rows[first_id].terminal_event_id, rows[second_id].terminal_event_id)
            self.assertEqual(rows[first_id].photo_linked, "AUTO")
            # qo'lda almashtirish: bitta surat bitta mehmonga
            await guests.link_photo(s, rows[second_id], rows[first_id].terminal_event_id)
            await s.commit()
            await s.refresh(rows[first_id])
            self.assertIsNone(rows[first_id].terminal_event_id)
            self.assertEqual(rows[second_id].photo_linked, "MANUAL")

    async def test_guest_routes(self):
        from apps.retail_admin import fitness_guest_pages as pages

        await self.open_shift()
        async with self.tenancy.tenant_session(self.tid) as s:
            cashier = await self.user(s, self.cashier_id)
            resp = await pages.guest_prices(jreq("/x", {"prices": [{"name": "Kunlik", "price": "45 000"}]}),
                                            user=cashier, session=s)
            self.assertEqual(_as_dict(resp)["prices"], [{"name": "Kunlik", "price": 45000}])
            resp = await pages.guest_sell(jreq("/x", {"price_index": 0, "payment": "cash"}), user=cashier, session=s)
            body = _as_dict(resp)
            self.assertTrue(body["ok"], body)
            self.assertEqual((body["guest"]["amount"], body["guest"]["inside"]), (45000.0, True))
            gid = body["guest"]["id"]
            resp = await pages.guest_checkout(gid, user=cashier, session=s)
            self.assertTrue(_as_dict(resp)["ok"])
            again = await pages.guest_checkout(gid, user=cashier, session=s)
            self.assertEqual(again.status_code, 409)


if __name__ == "__main__":
    unittest.main()
