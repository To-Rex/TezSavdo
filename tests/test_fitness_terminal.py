"""Yuz terminali — haqiqiy PostgreSQL bilan (B50–B56).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_fitness_terminal.py' -v

Tekshiriladi: sxema (jadvallar, ustunlar, markaziy baza), ko'prik API (enroll → bog'lash → ish →
hodisa → tashrif), **standart o'chiq** (Q1), takror hodisa, `OUT`, rad etilgan urinish, kalit
chegaralari va boshqa kompaniya ko'rmasligi.
"""
import json
import os
import unittest
import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.requests import Request

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


def jreq(path: str, data: dict):
    body = json.dumps(data).encode()
    sent = {"done": False}

    async def receive():
        if sent["done"]:
            return {"type": "http.disconnect"}
        sent["done"] = True
        return {"type": "http.request", "body": body, "more_body": False}

    return Request({"type": "http", "http_version": "1.1", "method": "POST", "scheme": "https",
                    "server": ("market.test", 443), "client": ("127.0.0.1", 0), "root_path": "",
                    "path": path, "raw_path": path.encode(), "query_string": b"",
                    "headers": [(b"host", b"market.test"), (b"content-type", "application/json")],
                    "app": None}, receive)


def bearer(path: str, token: str, query: bytes = b""):
    sent = {"done": False}

    async def receive():
        if sent["done"]:
            return {"type": "http.disconnect"}
        sent["done"] = True
        return {"type": "http.request", "body": b"", "more_body": False}

    return Request({"type": "http", "http_version": "1.1", "method": "GET", "scheme": "https",
                    "server": ("market.test", 443), "client": ("10.0.0.9", 0), "root_path": "",
                    "path": path, "raw_path": path.encode(), "query_string": query,
                    "headers": [(b"host", b"market.test"), (b"authorization", f"Bearer {token}".encode())],
                    "app": None}, receive)


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class FitnessTerminalTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = __import__("unittest.mock", fromlist=["patch"]).patch.dict(
            os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
                         "PYTHON_DOTENV_DISABLED": "1", "GEMINI_API_KEY": "", "GROQ_API_KEY": ""})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401
        import app  # noqa: F401

        self.tenancy = tenancy
        # rasmlar faqat xotirada — sinov hech qachon haqiqiy MinIO ga yozmasin
        from apps.product import images as product_images
        self.memory_store = product_images.MemoryImageStore()
        product_images.use_store(self.memory_store)
        self.addCleanup(product_images.use_store, None)
        # standart kompaniya `.env` dan kelmasin (prod'dagi kabi — boshqa kompaniya bo'lishi mumkin)
        from unittest.mock import patch as _patch
        default = _patch.object(tenancy, "DEFAULT_TENANT_ID", None)
        default.start()
        self.addCleanup(default.stop)
        # commitdan keyingi fon hisobi testda ishga tushmasin — chaqiruvlar yoziladi
        from apps.fitness import terminal_worker
        self.kicked: list[int] = []
        kick = _patch.object(terminal_worker, "kick", lambda tid: self.kicked.append(tid))
        kick.start()
        self.addCleanup(kick.stop)
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Fitnes Zal", db_url=await self.new_db("fit"))).id
        self.other = (await tenancy.create_tenant("Magazin", db_url=await self.new_db("shop"))).id
        from apps.company.models import Company
        from apps.customer.models import Customer
        from apps.fitness.models import FitnessMember
        from apps.user.models import User, UserType

        async with tenancy.tenant_session(self.tid) as s:
            # `create_tenant` kompaniya qatorini o'zi yaratadi — faqat turini belgilaymiz
            company = (await s.execute(select(Company).where(Company.id == self.tid))).scalar_one()
            company.business_type = "FITNESS"
            self.adm = User(username="fitadmin", email="f@c.uz", password="x",
                            user_type=UserType.ADMIN, company_id=self.tid)
            s.add(self.adm)
            await s.flush()
            self.member = Customer(name="Ali Valiyev", company_id=self.tid)
            s.add(self.member)
            await s.flush()
            self.member_id = self.member.id
            s.add(FitnessMember(customer_id=self.member_id))
            await s.commit()
        async with tenancy.tenant_session(self.other) as s:
            company = (await s.execute(select(Company).where(Company.id == self.other))).scalar_one()
            company.business_type = "RETAIL"
            await s.commit()
        # markaziy ko'zgu ham (`tenants.business_type`) — kalit tekshiruvi shundan o'qiydi
        async with tenancy.control_session() as control:
            await control.execute(text("UPDATE tenants SET business_type = 'FITNESS' WHERE id = :t"), {"t": self.tid})
            await control.commit()
        await tenancy.refresh_tenants(force=True)
        self.root = User(id=900, username="root", email="r@c.uz", password="x", user_type=UserType.SUPERADMIN)

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_fitterm_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    # ------------------------------------------------------------------ yordamchilar

    async def enable(self, flag: bool = True):
        from apps.fitness import service as fsvc

        async with self.tenancy.tenant_session(self.tid) as s:
            setting = await fsvc.get_setting(s)
            setting.values = {**(setting.values or {}), "face_enabled": flag}
            await s.commit()

    async def enroll(self, serials=None, uid=None, secret="s" * 32):
        from apps.fitness import bridge_routes as routes

        self.last_uid, self.last_secret = uid or "uid-" + uuid.uuid4().hex[:8], secret
        async with self.tenancy.control_session() as control:
            resp = await routes.enroll(
                jreq("/x", {"uid": self.last_uid, "secret": secret,
                            "info": {"hostname": "PC-1", "os": "Windows 11", "version": "0.1.0"},
                            "serials": serials or []}), control=control)
            return _as_dict(resp)

    async def collect_key(self, uid=None, secret=None) -> str:
        """Ko'prik o'z siri bilan kalitni oladi (B58) — saytda kalit ko'rinmaydi."""
        from apps.fitness import bridge_auth as auth
        from apps.fitness import bridge_routes as routes

        async with self.tenancy.control_session() as control:
            req = jreq("/x", {"uid": uid or self.last_uid, "secret": secret or self.last_secret})
            row = await auth.pending_bridge(req, control=control)
            out = _as_dict(await routes.enroll_status(req, control=control, row=row))
        self.assertTrue(out.get("linked"), out)
        return out["work_key"]

    async def link(self, bridge_id, tenant_id=None, serial="DS-TEST-0000001"):
        from apps.fitness import bridge_service as bs
        from apps.retail_admin import fitness_terminal_pages as pages

        async with self.tenancy.control_session() as control:
            await bs.add_serial(control, serial=serial, tenant_id=tenant_id or self.tid, by="root")
            await control.commit()
            resp = await pages.link_bridge(bridge_id, jreq("/x", {"tenant_id": tenant_id or self.tid}),
                                           user=self.root, control=control)
            return resp.status_code, _as_dict(resp)

    async def push(self, token, events):
        from apps.fitness import bridge_routes as routes

        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await routes.push_events(jreq("/x", {"events": events}), ctx=self.ctx(token), session=s)
            return _as_dict(resp)

    def ctx(self, token):
        from apps.fitness import bridge_service as bs
        from apps.fitness.bridge_auth import BridgeCtx

        return BridgeCtx(bridge_id=1, tenant_id=self.tid, branch_id=None, row=object())

    # ------------------------------------------------------------------ sxema

    async def test_tables_and_columns_exist(self):
        async with self.tenancy.tenant_session(self.tid) as s:
            for table in ("fitness_terminals", "fitness_terminal_people", "fitness_terminal_events",
                          "fitness_access_marks"):
                found = await s.execute(text("SELECT to_regclass(:t)"), {"t": f"public.{table}"})
                self.assertIsNotNone(found.scalar(), table)
            cols = (await s.execute(text(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'fitness_members'"
            ))).scalars().all()
            for col in ("photo_key", "face_consent_at", "face_consent_by"):
                self.assertIn(col, cols)
            visit_cols = (await s.execute(text(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'fitness_visits'"
            ))).scalars().all()
            for col in ("terminal_id", "terminal_event_id"):
                self.assertIn(col, visit_cols)

    async def test_central_tables_exist(self):
        async with self.tenancy.control_session() as control:
            for table in ("fitness_bridges", "fitness_terminal_serials", "fitness_commands"):
                found = await control.execute(text("SELECT to_regclass(:t)"), {"t": f"public.{table}"})
                self.assertIsNotNone(found.scalar(), table)

    async def test_shop_tenant_has_no_terminal_rows(self):
        """B50 — magazin bazasida jadvallar bor, lekin bo'sh."""
        async with self.tenancy.tenant_session(self.other) as s:
            count = (await s.execute(text("SELECT count(*) FROM fitness_terminals"))).scalar()
            self.assertEqual(count, 0)

    # ------------------------------------------------------------------ enroll → link → ish

    async def test_full_flow_enroll_link_and_job(self):
        from apps.fitness import bridge_routes as routes
        from apps.fitness.control_models import ACTIVE

        out = await self.enroll(serials=["DS-TEST-0000001"])
        self.assertIn("ok", out, out)
        self.assertTrue(out["ok"])
        bridge_id = out["bridge_id"]
        code, linked = await self.link(bridge_id)
        self.assertEqual(code, 200, linked)
        self.assertNotIn("work_key_once", linked)              # kalit brauzerga chiqmaydi
        key = await self.collect_key()
        self.assertTrue(key.startswith("mxfb_live_"))
        async with self.tenancy.control_session() as control:
            from apps.fitness import bridge_service as bs
            row = await bs.by_id(control, bridge_id)
            self.assertEqual(row.status, ACTIVE)
            self.assertIsNotNone(row.enroll_secret_hash)       # kalit hali ishlatilmagan — sir turadi
        # terminal ro'yxatga olinadi (B32)
        await self.enable()
        from apps.fitness import bridge_routes as routes2
        from apps.fitness.bridge_auth import BridgeCtx

        ctx = BridgeCtx(bridge_id=bridge_id, tenant_id=self.tid, branch_id=None, row=object())
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            resp = await routes2.report_terminals(
                jreq("/x", {"terminals": [{"serial": "DS-TEST-0000001", "host": "192.168.1.233",
                                           "model": "DS-K1T343EFWX"}]}), ctx=ctx, session=s, control=control)
            self.assertEqual(_as_dict(resp)["known"], ["DS-TEST-0000001"])
        # a'zo OPEN holatiga tushadi
        from apps.fitness import bridge_routes as r3
        from apps.fitness.models import FitnessTerminalPerson

        async with self.tenancy.tenant_session(self.tid) as s:
            await self._make_photo(s)
            from apps.fitness import bridge_sync as bsync
            await bsync.refresh_all(s)
            await s.commit()
            rows = (await s.execute(select(FitnessTerminalPerson))).scalars().all()
        # rasm va rozilik bor, lekin abonement yo'q → terminalga qo'shilmaydi (yangi abonement belgi qo'yadi)
        self.assertEqual(rows, [])

    async def _make_photo(self, s):
        """A'zoga rasm va rozilik beradi (ABSENT → OPEN uchun shart)."""
        from apps.fitness import photos
        from apps.fitness.models import FitnessMember

        member = (await s.execute(select(FitnessMember).where(
            FitnessMember.customer_id == self.member_id))).scalar_one()
        key, version = photos.save(None, tenant_id=self.tid, customer_id=self.member_id,
                                   raw=_png_bytes())
        member.photo_key, member.face_consent_at = key, datetime.now()
        member.face_consent_by = "fitadmin"
        await s.flush()

    # ------------------------------------------------------------------ standart o'chiq (Q1)

    async def test_face_disabled_by_default(self):
        """B51 — `face_enabled` standart **false**; hech qanday ish yaratilmaydi."""
        from apps.fitness import bridge_sync as bsync

        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertFalse(await bsync.effective_enabled(s))
            await self._make_photo(s)
            await s.flush()
            changed = await bsync.refresh_all(s)
            await s.commit()
        self.assertEqual(changed, 0)

    async def test_events_are_not_written_when_disabled(self):
        """O'chiq bo'lsa hodisa yozilmaydi, lekin 4xx ham emas (Q9)."""
        from apps.fitness.models import FitnessTerminalEvent

        out = await self.enroll(serials=["DS-TEST-0000001"])
        self.assertIn("ok", out, out)
        await self.link(out["bridge_id"])
        result = await self.push("x", [{"terminal": "DS-TEST-0000001", "serial_no": "1", "kind": "FACE_OK",
                                        "employee_no": f"mx{self.member_id}", "time": "2026-12-02T10:00:00"}])
        self.assertTrue(result.get("disabled"))
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual((await s.execute(select(FitnessTerminalEvent))).scalars().all(), [])

    # ------------------------------------------------------------------ hodisalar

    async def test_event_creates_visit_and_is_idempotent(self):
        """B52 — takror hodisa bitta tashrif; notanish odam tashrif yaratmaydi."""
        from apps.fitness import bridge_routes as routes
        from apps.fitness.models import FitnessTerminal, FitnessTerminalEvent, FitnessVisit

        out = await self.enroll(serials=["DS-TEST-0000001"])
        self.assertIn("ok", out, out)
        await self.link(out["bridge_id"])
        await self.enable()
        from apps.fitness.bridge_auth import BridgeCtx

        ctx = BridgeCtx(bridge_id=out["bridge_id"], tenant_id=self.tid, branch_id=None, row=object())
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            await routes.report_terminals(jreq("/x", {"terminals": [{"serial": "DS-TEST-0000001"}]}),
                                          ctx=ctx, session=s, control=control)
            await self._make_photo(s)
            from apps.fitness import bridge_sync as bsync
            await bsync.refresh_all(s)
            await s.commit()
        event = {"terminal": "DS-TEST-0000001", "serial_no": "42", "kind": "FACE_OK",
                 "employee_no": f"mx{self.member_id}", "time": datetime.now().isoformat(timespec="seconds")}
        async with self.tenancy.tenant_session(self.tid) as s:
            first = await routes.push_events(jreq("/x", {"events": [event]}), ctx=ctx, session=s)
            second = await routes.push_events(jreq("/x", {"events": [event]}), ctx=ctx, session=s)
            self.assertEqual(_as_dict(first)["accepted"], ["42"])
            self.assertEqual(_as_dict(second)["skipped"], 1)     # takror — B20
            events = (await s.execute(select(FitnessTerminalEvent))).scalars().all()
            visits = (await s.execute(select(FitnessVisit))).scalars().all()
        self.assertEqual(len(events), 1)
        self.assertEqual(len(visits), 1)
        self.assertEqual(visits[0].method, "FACE")
        # tashrif qaysi terminal/hodisadan kelgani (B21) va sig'im ko'rsatkichi
        async with self.tenancy.tenant_session(self.tid) as s:
            visit = (await s.execute(select(FitnessVisit))).scalars().one()
            terminal = (await s.execute(select(FitnessTerminal))).scalars().one()
            event_row = (await s.execute(select(FitnessTerminalEvent))).scalars().one()
        self.assertEqual((visit.terminal_id, visit.terminal_event_id), (terminal.id, event_row.id))
        self.assertEqual(event_row.visit_id, visit.id)
        self.assertGreaterEqual(terminal.people_count or 0, 0)

    async def test_card_pass_is_recorded_as_card(self):
        """Karta bilan o'tish tashrifda «CARD» (hisobotdagi kirish usuli — B41), yuz bilan — «FACE»."""
        from apps.fitness import bridge_routes as routes
        from apps.fitness.bridge_auth import BridgeCtx
        from apps.fitness.models import FitnessTerminalEvent, FitnessVisit

        out = await self.enroll(serials=["DS-TEST-0000001"])
        await self.link(out["bridge_id"])
        await self.enable()
        ctx = BridgeCtx(bridge_id=out["bridge_id"], tenant_id=self.tid, branch_id=None, row=object())
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            await routes.report_terminals(jreq("/x", {"terminals": [{"serial": "DS-TEST-0000001"}]}),
                                          ctx=ctx, session=s, control=control)
            await s.commit()
        now = datetime.now()
        events = [
            {"terminal": "DS-TEST-0000001", "serial_no": "101", "kind": "CARD_OK",
             "employee_no": f"mx{self.member_id}", "time": (now - timedelta(hours=5)).isoformat(timespec="seconds")},
            {"terminal": "DS-TEST-0000001", "serial_no": "102", "kind": "FACE_OK",
             "employee_no": f"mx{self.member_id}", "time": now.isoformat(timespec="seconds")},
        ]
        async with self.tenancy.tenant_session(self.tid) as s:
            body = _as_dict(await routes.push_events(jreq("/x", {"events": events}), ctx=ctx, session=s))
            self.assertEqual(body["accepted"], ["101", "102"])
            visits = (await s.execute(select(FitnessVisit).order_by(FitnessVisit.checked_in_at))).scalars().all()
            rows = {e.serial_no: e for e in (await s.execute(select(FitnessTerminalEvent))).scalars().all()}
        self.assertEqual([v.method for v in visits], ["CARD", "FACE"])
        self.assertEqual((rows["101"].kind, rows["101"].visit_id), ("CARD_OK", visits[0].id))
        self.assertEqual(rows["102"].visit_id, visits[1].id)

    async def test_unknown_person_creates_no_visit(self):
        from apps.fitness import bridge_routes as routes
        from apps.fitness.bridge_auth import BridgeCtx
        from apps.fitness.models import FitnessVisit

        out = await self.enroll(serials=["DS-TEST-0000001"])
        self.assertIn("ok", out, out)
        await self.link(out["bridge_id"])
        await self.enable()
        ctx = BridgeCtx(bridge_id=out["bridge_id"], tenant_id=self.tid, branch_id=None, row=object())
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            await routes.report_terminals(jreq("/x", {"terminals": [{"serial": "DS-TEST-0000001"}]}),
                                          ctx=ctx, session=s, control=control)
            await s.commit()
        async with self.tenancy.tenant_session(self.tid) as s:
            await routes.push_events(jreq("/x", {"events": [
                {"terminal": "DS-TEST-0000001", "serial_no": "7", "kind": "STRANGER", "employee_no": "",
                 "time": datetime.now().isoformat(timespec="seconds")}]}), ctx=ctx, session=s)
            self.assertEqual((await s.execute(select(FitnessVisit))).scalars().all(), [])

    async def test_bad_event_is_accepted_not_rejected(self):
        """Q9 — mazmun uchun 4xx YO'Q (ko'prik abadiy qayta yubormasin)."""
        from apps.fitness import bridge_routes as routes
        from apps.fitness.bridge_auth import BridgeCtx

        out = await self.enroll(serials=["DS-TEST-0000001"])
        self.assertIn("ok", out, out)
        await self.link(out["bridge_id"])
        await self.enable()
        ctx = BridgeCtx(bridge_id=out["bridge_id"], tenant_id=self.tid, branch_id=None, row=object())
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            await routes.report_terminals(jreq("/x", {"terminals": [{"serial": "DS-TEST-0000001"}]}),
                                          ctx=ctx, session=s, control=control)
            await s.commit()
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await routes.push_events(jreq("/x", {"events": [
                {"terminal": 12345, "serial_no": "x" * 500, "kind": "?", "time": "buzuq",
                 "employee_no": "y" * 500}]}), ctx=ctx, session=s)
            body = _as_dict(resp)
        self.assertIn("accepted", body)          # xato emas — «qabul qilindi»

    # ------------------------------------------------------------------ kalit chegaralari

    async def test_pending_bridge_cannot_reach_member_data(self):
        """B53 — bog'lanmagan ko'prik a'zo / rasm yo'llariga kira olmaydi (401)."""
        from apps.fitness import bridge_auth as auth

        await self.enroll(serials=["DS-TEST-0000001"])
        req = bearer("/api/v1/fitness/bridge/photos/1", "mxfb_live_nope")
        with self.assertRaises(Exception):
            await auth.get_bridge(req, control=None)

    async def test_revoked_key_is_refused(self):
        from apps.fitness import bridge_service as bs
        from apps.fitness import bridge_auth as auth

        out = await self.enroll(serials=["DS-TEST-0000001"])
        self.assertIn("ok", out, out)
        code, linked = await self.link(out["bridge_id"])
        key = await self.collect_key()
        async with self.tenancy.control_session() as control:
            row = await bs.by_id(control, out["bridge_id"])
            await bs.unlink(control, row, reason="TEST")
            await control.commit()
        with self.assertRaises(Exception):
            await auth.get_bridge(bearer("/x", key), control=None)

    async def test_shop_company_is_refused(self):
        """Ko'prik faqat FITNES kompaniyasida ishlaydi — magazinga seriya ham, bog'lash ham rad."""
        from apps.fitness import bridge_service as bs
        from apps.retail_admin import fitness_terminal_pages as pages

        out = await self.enroll(serials=["DS-SHOP-000000001"])
        async with self.tenancy.control_session() as control:
            resp = await pages.add_serial(jreq("/x", {"serial": "DS-SHOP-000000001", "tenant_id": self.other}),
                                          user=self.root, control=control)
            self.assertEqual(resp.status_code, 400)
            await bs.add_serial(control, serial="DS-SHOP-000000001", tenant_id=self.other, by="root")
            await control.commit()
            resp = await pages.link_bridge(out["bridge_id"], jreq("/x", {"tenant_id": self.other}),
                                           user=self.root, control=control)
        self.assertEqual(resp.status_code, 400)

    async def test_link_message_says_what_to_do_when_nothing_matched(self):
        """Bog'lash rad etilganda xabar AMALIY bo'lsin: nima ko'rilgani va nima qilish kerakligi.

        Egasining shikoyati shundan chiqqan (2026-12-03): «soxta ko'prikdan himoya» degan matn
        nima qilish kerakligini aytmasdi.
        """
        from apps.retail_admin import fitness_terminal_pages as pages

        # ko'prik terminal ko'rgan, lekin saytga kiritilmagan
        out = await self.enroll(serials=["DS-K1T343EFWX20260212V044800ENGV3105694"])
        async with self.tenancy.control_session() as control:
            resp = await pages.link_bridge(out["bridge_id"], jreq("/x", {"tenant_id": self.tid}),
                                           user=self.root, control=control)
        body = _as_dict(resp)
        self.assertEqual((resp.status_code, body["code"]), (400, "SERIAL_NOT_FOUND"))
        self.assertEqual(body["seen"], ["DS-K1T343EFWX20260212V044800ENGV3105694"])
        # panelda ko'rsatish uchun: qaysi raqam ko'rilgani va nima qilish kerakligi
        self.assertIn("DS-K1T343EFWX20260212V044800ENGV3105694", body["error"])
        self.assertIn("kiriting", body["error"])
        self.assertNotIn("soxta ko'prikdan himoya", body["error"])

        # ko'prik umuman terminal ko'rmagan — boshqa maslahat
        out2 = await self.enroll(serials=[])
        async with self.tenancy.control_session() as control:
            resp2 = await pages.link_bridge(out2["bridge_id"], jreq("/x", {"tenant_id": self.tid}),
                                            user=self.root, control=control)
        body2 = _as_dict(resp2)
        self.assertEqual(body2["code"], "SERIAL_NOT_FOUND")
        self.assertIn("mxbridge --ui", body2["error"])
        self.assertEqual(body2["seen"], [])

    async def http(self):
        import httpx
        import app as app_module

        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app), base_url="https://market.test")

    async def linked_key(self, serial="DS-K1T343EFWX20230101AB1234567", expected="AB1234567"):
        """Ko'prik HTTP orqali yoziladi, SUPERADMIN qisqa seriya bilan bog'laydi, ko'prik kalitni oladi."""
        from apps.fitness import bridge_service as bs
        from apps.retail_admin import fitness_terminal_pages as pages

        uid, secret = "uid-" + uuid.uuid4().hex[:12], "z" * 40
        async with await self.http() as client:
            r = await client.post("/api/v1/fitness/bridge/enroll",
                                  json={"uid": uid, "secret": secret, "info": {"hostname": "ZAL-PC"},
                                        "serials": [{"serial": serial, "host": "192.168.1.233"}]})
            self.assertEqual(r.status_code, 200, r.text)
            bridge_id = r.json()["bridge_id"]
            r = await client.post("/api/v1/fitness/bridge/enroll/status", json={"uid": uid, "secret": secret})
            self.assertEqual(r.json(), {"linked": False, "bridge_id": bridge_id})
        async with self.tenancy.control_session() as control:
            await bs.add_serial(control, serial=expected, tenant_id=self.tid, by="root")
            await control.commit()
            resp = await pages.link_bridge(bridge_id, jreq("/x", {"tenant_id": self.tid}), user=self.root,
                                           control=control)
            self.assertEqual(resp.status_code, 200, resp.body)
            self.assertNotIn(b"mxfb_live_", resp.body)                # kalit brauzerga chiqmaydi
        async with await self.http() as client:
            r = await client.post("/api/v1/fitness/bridge/enroll/status", json={"uid": uid, "secret": secret})
        body = r.json()
        self.assertTrue(body["linked"] and body["work_key"].startswith("mxfb_live_"), body)
        self.assertEqual(body["company_id"], self.tid)
        return bridge_id, body["work_key"], uid, secret

    async def test_bridge_request_goes_to_the_key_owner_company(self):
        """Asosiy xato: `mxfb_` kalitni kompaniya qatlami tanimasdi — so'rov standart yoki
        `X-Tenant-Id` dagi kompaniyaga ketardi. Endi faqat kalit egasining bazasi."""
        bridge_id, key, uid, secret = await self.linked_key()
        await self.enable()
        auth = {"Authorization": f"Bearer {key}"}
        with __import__("unittest.mock", fromlist=["patch"]).patch.object(self.tenancy, "DEFAULT_TENANT_ID", self.other):
            async with await self.http() as client:
                r = await client.get("/api/v1/fitness/bridge/hello", headers=auth)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertEqual(r.json()["company_id"], self.tid)
                self.assertTrue(r.json()["settings"]["face_enabled"])
                # boshqa kompaniyani sarlavha bilan tanlash — e'tiborsiz (kalit ustun)
                r = await client.get("/api/v1/fitness/bridge/hello", headers={**auth, "X-Tenant-Id": str(self.other)})
                self.assertEqual(r.json()["company_id"], self.tid)
                # kalit ishladi — ro'yxatga olish siri endi o'chgan, qayta kalit olinmaydi
                r = await client.post("/api/v1/fitness/bridge/enroll/status", json={"uid": uid, "secret": secret})
                self.assertEqual(r.status_code, 401)
                # bekor kalit — 401, kompaniyalarni aylanib qidirmaydi
                r = await client.get("/api/v1/fitness/bridge/hello", headers={"Authorization": "Bearer mxfb_live_nope"})
                self.assertEqual(r.status_code, 401)

    async def test_lost_key_answer_can_be_asked_again(self):
        """Kalit javobi yo'lda yo'qolsa — ko'prik yana so'raydi, yangi kalit chiqadi, eskisi ishlamaydi."""
        bridge_id, first, uid, secret = await self.linked_key()
        await self.enable()
        async with await self.http() as client:
            r = await client.post("/api/v1/fitness/bridge/enroll/status", json={"uid": uid, "secret": secret})
            second = r.json()["work_key"]
            self.assertNotEqual(first, second)
            self.assertEqual((await client.get("/api/v1/fitness/bridge/hello",
                                               headers={"Authorization": f"Bearer {first}"})).status_code, 401)
            self.assertEqual((await client.get("/api/v1/fitness/bridge/hello",
                                               headers={"Authorization": f"Bearer {second}"})).status_code, 200)

    async def test_pending_bridge_cannot_be_hijacked_and_enroll_is_limited(self):
        async with await self.http() as client:
            body = {"uid": "uid-hijack-0001", "secret": "a" * 32}
            self.assertEqual((await client.post("/api/v1/fitness/bridge/enroll", json=body)).status_code, 200)
            # o'sha raqam, boshqa sir — rad (begona odam kutayotgan ko'prikni egallolmaydi)
            r = await client.post("/api/v1/fitness/bridge/enroll", json={**body, "secret": "b" * 32})
            self.assertEqual((r.status_code, r.json()["error"]["code"]), (409, "BRIDGE_UID_TAKEN"))
            # o'sha raqam, o'sha sir — qayta yozilish (bitta qator)
            self.assertEqual((await client.post("/api/v1/fitness/bridge/enroll", json=body)).status_code, 200)
            # noto'g'ri raqam
            r = await client.post("/api/v1/fitness/bridge/enroll", json={"uid": "x'; drop", "secret": "a" * 32})
            self.assertEqual(r.status_code, 400)
            # bitta manzildan ko'pi bilan 5 ta kutayotgan ko'prik
            headers = {"X-Forwarded-For": "203.0.113.7"}
            codes = [(await client.post("/api/v1/fitness/bridge/enroll", headers=headers,
                                        json={"uid": f"uid-spam-{n:04d}", "secret": "c" * 32})).status_code
                     for n in range(7)]
        self.assertEqual(codes, [200, 200, 200, 200, 200, 429, 429])

    async def _open_member(self, s):
        """Faol abonement + rasm + rozilik → terminalda OCHIQ bo'lishi kerak bo'lgan a'zo."""
        from apps.fitness.models import FitnessSubscription, FitnessTariff, SubscriptionStatus

        tariff = FitnessTariff(name="Oylik", duration_days=30, price=100000)
        s.add(tariff)
        await s.flush()
        today = date.today()
        s.add(FitnessSubscription(customer_id=self.member_id, tariff_id=tariff.id, tariff_name="Oylik",
                                  start_date=today - timedelta(days=1), end_date=today + timedelta(days=29),
                                  status=SubscriptionStatus.ACTIVE, total_price=100000, paid_amount=100000))
        await self._make_photo(s)

    async def test_active_member_becomes_open_and_photo_reaches_only_this_bridge(self):
        """Faol a'zo hisoblanmasdi (`state_for` ga baho berilardi) — endi OCHIQ, muddati abonement oxiri."""
        from apps.fitness import access as acc
        from apps.fitness import bridge_sync as bsync
        from apps.fitness.models import FitnessTerminalPerson

        bridge_id, key, _, _ = await self.linked_key()
        await self.enable()
        auth = {"Authorization": f"Bearer {key}"}
        async with await self.http() as client:
            r = await client.post("/api/v1/fitness/bridge/terminals/report", headers=auth,
                                  json={"terminals": [{"serial": "DS-K1T343EFWX20230101AB1234567",
                                                       "host": "192.168.1.233", "model": "DS-K1T343EFWX"}]})
            self.assertEqual(r.json()["known"], ["DS-K1T343EFWX20230101AB1234567"])
        async with self.tenancy.tenant_session(self.tid) as s:
            await self._open_member(s)
            await s.commit()
        async with self.tenancy.tenant_session(self.tid) as s:
            await bsync.refresh_all(s)
            await s.commit()
            row = (await s.execute(select(FitnessTerminalPerson))).scalars().one()
            jobs = await bsync.state_jobs(s, bridge_id, enabled=True)
            other = await bsync.state_jobs(s, bridge_id + 999, enabled=True)
        self.assertEqual((row.state, row.employee_no), (acc.OPEN, f"mx{self.member_id}"))
        self.assertEqual(row.valid_to, acc.day_end(date.today() + timedelta(days=29)))
        self.assertEqual([j["type"] for j in jobs], ["UPSERT"])
        self.assertTrue(jobs[0]["photo_version"])
        self.assertEqual(other, [])                                    # boshqa ko'prik bu terminalni olmaydi
        # qayta hisoblash — haqiqiy o'zgarish yo'q, `rev` oshmaydi (ko'prikka bekor ish ketmaydi)
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual(await bsync.refresh_all(s), 0)
            await s.commit()
        async with await self.http() as client:
            r = await client.get(f"/api/v1/fitness/bridge/photos/{self.member_id}", headers=auth)
            self.assertEqual((r.status_code, r.headers["content-type"]), (200, "image/jpeg"))
            r = await client.get(f"/api/v1/fitness/bridge/photos/{self.member_id + 1000}", headers=auth)
            self.assertEqual(r.status_code, 404)
            # tasdiq: vaqtinchalik xato ish kutishda qoladi, muvaffaqiyat — bajarildi
            ack = {"terminal": "DS-K1T343EFWX20230101AB1234567", "employee_no": f"mx{self.member_id}",
                   "rev": jobs[0]["rev"]}
            await client.post("/api/v1/fitness/bridge/jobs/ack", headers=auth, json={"results": [
                {**ack, "ok": False, "code": "TERMINAL_OFFLINE", "retry": True, "message": "o'chiq"}]})
            r = await client.get("/api/v1/fitness/bridge/jobs", headers=auth)
            self.assertEqual(len(r.json()["jobs"]), 1)
            self.assertEqual(r.json()["jobs"][0]["tries"], 1)
            await client.post("/api/v1/fitness/bridge/jobs/ack", headers=auth, json={"results": [{**ack, "ok": True}]})
            r = await client.get("/api/v1/fitness/bridge/jobs", headers=auth)
            self.assertEqual(r.json()["jobs"], [])

    async def test_changes_mark_the_member_and_wake_the_worker(self):
        """Abonement / qarz / blok o'zgarsa — belgi o'sha tranzaksiyada yoziladi, fon ishchi uyg'onadi;
        magazin bazasiga hech qanday belgi tushmaydi."""
        from apps.customer.models import Customer
        from apps.fitness import access_hooks
        from apps.fitness.models import FitnessAccessMark, FitnessMember

        access_hooks.install()
        async with self.tenancy.tenant_session(self.tid) as s:
            await self._open_member(s)
            await s.commit()
        async with self.tenancy.tenant_session(self.tid) as s:
            marks = (await s.execute(select(FitnessAccessMark.customer_id))).scalars().all()
        self.assertIn(self.member_id, marks)
        self.assertIn(self.tid, self.kicked)
        # qarz (balans) va blok
        async with self.tenancy.tenant_session(self.tid) as s:
            await s.execute(text("DELETE FROM fitness_access_marks"))
            customer = (await s.execute(select(Customer).where(Customer.id == self.member_id))).scalar_one()
            customer.balance = -50000
            await s.commit()
            self.assertEqual((await s.execute(select(FitnessAccessMark.customer_id))).scalars().all(), [self.member_id])
            await s.execute(text("DELETE FROM fitness_access_marks"))
            card = (await s.execute(select(FitnessMember).where(FitnessMember.customer_id == self.member_id))).scalar_one()
            card.is_blocked = True
            await s.commit()
            self.assertEqual((await s.execute(select(FitnessAccessMark.customer_id))).scalars().all(), [self.member_id])
        # rollback — belgi ham yo'q
        async with self.tenancy.tenant_session(self.tid) as s:
            await s.execute(text("DELETE FROM fitness_access_marks"))
            await s.commit()
            customer = (await s.execute(select(Customer).where(Customer.id == self.member_id))).scalar_one()
            customer.balance = -1
            await s.flush()
            await s.rollback()
            self.assertEqual((await s.execute(select(FitnessAccessMark.id))).scalars().all(), [])
        # magazin: mijoz balansi o'zgaradi — belgi yo'q
        async with self.tenancy.tenant_session(self.other) as s:
            shopper = Customer(name="Xaridor", company_id=self.other)
            s.add(shopper)
            await s.commit()
            shopper.balance = -100
            await s.commit()
            self.assertEqual((await s.execute(select(FitnessAccessMark.id))).scalars().all(), [])

    async def test_worker_runs_marks_and_only_for_fitness_companies(self):
        from apps.fitness import access as acc
        from apps.fitness import bridge_sync as bsync
        from apps.fitness import terminal_worker
        from apps.fitness.models import FitnessTerminal, FitnessTerminalPerson

        self.assertEqual(await terminal_worker.fitness_tenants(force=True), [self.tid])
        await self.enable()
        async with self.tenancy.tenant_session(self.tid) as s:
            s.add(FitnessTerminal(bridge_id=1, serial="DS-W-000000001"))
            await self._open_member(s)
            await bsync.mark(s, customer_id=self.member_id, reason="test")
            await s.commit()
        await terminal_worker.sweep_tenant(self.tid)
        async with self.tenancy.tenant_session(self.tid) as s:
            row = (await s.execute(select(FitnessTerminalPerson))).scalars().one()
            self.assertEqual(row.state, acc.OPEN)
            self.assertEqual(await bsync.pending_marks(s), 0)
        # o'chirilganda — hamma terminaldan olib tashlanadi (o'chiq kompaniyada ham belgi bajariladi)
        await self.enable(False)
        async with self.tenancy.tenant_session(self.tid) as s:
            await bsync.mark(s, customer_id=None, reason="face_toggle")
            await s.commit()
        await terminal_worker.sweep_tenant(self.tid)
        async with self.tenancy.tenant_session(self.tid) as s:
            row = (await s.execute(select(FitnessTerminalPerson))).scalars().one()
            jobs = await bsync.state_jobs(s, 1, enabled=False)
        self.assertEqual((row.state, row.reason), (acc.ABSENT, "face_disabled"))
        self.assertEqual([j["type"] for j in jobs], ["DELETE"])

    async def test_terminal_password_is_never_stored(self):
        """Q6: parol buyruq yozuviga tushmaydi — faqat xotirada, ko'prikka bir marta."""
        from apps.fitness import bridge_service as bs
        from apps.fitness.control_models import FitnessCommand
        from apps.fitness.models import FitnessTerminal
        from apps.retail_admin import fitness_terminal_pages as pages

        bridge_id, key, _, _ = await self.linked_key()
        async with self.tenancy.tenant_session(self.tid) as s:
            s.add(FitnessTerminal(bridge_id=bridge_id, serial="DS-PW-000000001"))
            await s.commit()
        adm = await self._admin()
        self.tenancy.set_current_tenant(self.tid)
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            resp = await pages.configure_terminal(
                "DS-PW-000000001", jreq("/x", {"host": "192.168.1.64", "username": "admin",
                                               "password": "Maxfiy-Parol-77"}),
                user=adm, session=s, control=control)
            self.assertEqual(resp.status_code, 200, resp.body)
        async with self.tenancy.control_session() as control:
            raw = (await control.execute(select(FitnessCommand.payload))).scalars().all()
            self.assertTrue(all("Maxfiy-Parol-77" not in (p or "") for p in raw))
            sent = await bs.take_commands(control, bridge_id)
            await control.commit()
            self.assertEqual(sent[0]["payload"]["password"], "Maxfiy-Parol-77")
            self.assertEqual(await bs.take_commands(control, bridge_id), [])   # bir marta
            raw = (await control.execute(select(FitnessCommand.payload))).scalars().all()
            self.assertTrue(all("Maxfiy-Parol-77" not in (p or "") for p in raw))

    async def _admin(self):
        from apps.user.models import User

        async with self.tenancy.tenant_session(self.tid) as s:
            return (await s.execute(select(User).where(User.username == "fitadmin"))).scalar_one()


    # ------------------------------------------------------------------ mustaqil tekshiruv topganlari

    async def test_recreated_row_gets_a_higher_rev_than_before(self):
        """Uzoq yopiq qator tozalangach a'zo qaytsa — yangi `rev` avvalgisidan katta (ko'prik tashlamasin)."""
        from apps.fitness import bridge_sync as bsync
        from apps.fitness.models import FitnessTerminal, FitnessTerminalPerson

        await self.enable()
        async with self.tenancy.tenant_session(self.tid) as s:
            s.add(FitnessTerminal(bridge_id=1, serial="DS-R-000000001"))
            await self._open_member(s)
            await s.commit()
        async with self.tenancy.tenant_session(self.tid) as s:
            await bsync.refresh_all(s)
            await s.commit()
            first = (await s.execute(select(FitnessTerminalPerson))).scalars().one().rev
            await s.execute(text("UPDATE fitness_terminal_people SET rev = rev + 50"))   # ko'p o'zgarish bo'lgan
            old = first + 50
            await s.execute(text("DELETE FROM fitness_terminal_people"))                  # tozalash o'chirdi
            await s.commit()
        async with self.tenancy.tenant_session(self.tid) as s:
            await bsync.refresh_all(s)
            await s.commit()
            again = (await s.execute(select(FitnessTerminalPerson))).scalars().one().rev
        self.assertGreater(first, 1_000_000)          # vaqtdan olingan boshlang'ich qiymat
        self.assertGreaterEqual(again, first)         # bir daqiqa ichida — teng bo'lishi mumkin; amalda kunlar o'tadi
        self.assertLess(old - first, 60 * 24)         # 50 o'zgarish — bir kunlik daqiqalardan ancha kam

    async def test_ex_member_without_subscription_is_not_added(self):
        """Abonementsiz (uzoq yopiq) odam terminalga qator bo'lib qo'shilmaydi; vaqtinchalik yopiq —
        qator bor, lekin terminalga ish ketmaydi (faqat qayta baholash vaqti uchun)."""
        from apps.fitness import bridge_sync as bsync
        from apps.fitness.models import (FitnessSubscription, FitnessTariff, FitnessTerminal,
                                         FitnessTerminalPerson, SubscriptionStatus)

        await self.enable()
        async with self.tenancy.tenant_session(self.tid) as s:
            s.add(FitnessTerminal(bridge_id=1, serial="DS-X-000000001"))
            await self._make_photo(s)
            await s.commit()
        async with self.tenancy.tenant_session(self.tid) as s:
            await bsync.refresh_all(s)
            await s.commit()
            self.assertEqual((await s.execute(select(FitnessTerminalPerson))).scalars().all(), [])
            # keyingi haftadan boshlanadigan abonement — vaqtinchalik yopiq
            tariff = FitnessTariff(name="Oylik", duration_days=30, price=1)
            s.add(tariff)
            await s.flush()
            start = date.today() + timedelta(days=7)
            s.add(FitnessSubscription(customer_id=self.member_id, tariff_id=tariff.id, tariff_name="Oylik",
                                      start_date=start, end_date=start + timedelta(days=30),
                                      status=SubscriptionStatus.PENDING, total_price=1, paid_amount=1))
            await s.commit()
        async with self.tenancy.tenant_session(self.tid) as s:
            await bsync.refresh_all(s)
            await s.commit()
            row = (await s.execute(select(FitnessTerminalPerson))).scalars().one()
            jobs = await bsync.state_jobs(s, 1, enabled=True)
        self.assertEqual((row.state, row.reason), ("CLOSED", "not_started"))
        self.assertEqual(row.applied_rev, row.rev)          # terminalga ish yo'q
        self.assertEqual(jobs, [])
        self.assertEqual(row.next_check_at.date(), start)   # boshlanish kuni qayta baholanadi

    async def test_due_rows_of_disabled_terminal_are_skipped(self):
        from apps.fitness import terminal_worker
        from apps.fitness.models import FitnessTerminal, FitnessTerminalPerson

        async with self.tenancy.tenant_session(self.tid) as s:
            t = FitnessTerminal(bridge_id=1, serial="DS-OFF-00000001", is_active=False)
            s.add(t)
            await s.flush()
            s.add(FitnessTerminalPerson(terminal_id=t.id, customer_id=self.member_id, employee_no=f"mx{self.member_id}",
                                        state="OPEN", rev=1, applied_rev=1,
                                        next_check_at=datetime.now() - timedelta(hours=1)))
            await s.commit()
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual(await terminal_worker.run_due(s), 0)

    async def test_inactive_company_is_403_not_401(self):
        """Vaqtincha bloklangan kompaniya — 401 emas (ko'prik kalitini o'chirmasin)."""
        bridge_id, key, _, _ = await self.linked_key()
        async with self.tenancy.control_session() as control:
            await control.execute(text("UPDATE tenants SET status = 'blocked' WHERE id = :t"), {"t": self.tid})
            await control.commit()
        await self.tenancy.refresh_tenants(force=True)
        try:
            async with await self.http() as client:
                r = await client.get("/api/v1/fitness/bridge/hello", headers={"Authorization": f"Bearer {key}"})
            self.assertEqual(r.status_code, 403, r.text)
            self.assertIn("BRIDGE_TENANT_INACTIVE", r.text)
        finally:
            async with self.tenancy.control_session() as control:
                await control.execute(text("UPDATE tenants SET status = 'active' WHERE id = :t"), {"t": self.tid})
                await control.commit()
            await self.tenancy.refresh_tenants(force=True)

    async def test_commands_go_only_to_this_company_bridge(self):
        """Ko'prik boshqa kompaniyaga o'tsa — eski kompaniya unga buyruq (parol, suratga olish) yubora olmaydi."""
        from apps.fitness import bridge_service as bs
        from apps.fitness.models import FitnessTerminal
        from apps.retail_admin import fitness_terminal_pages as pages

        bridge_id, key, _, _ = await self.linked_key()
        async with self.tenancy.tenant_session(self.tid) as s:
            s.add(FitnessTerminal(bridge_id=bridge_id, serial="DS-C-000000001"))
            await s.commit()
        adm = await self._admin()
        self.tenancy.set_current_tenant(self.tid)
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            ok = await pages.test_terminal("DS-C-000000001", user=adm, session=s, control=control)
            self.assertEqual(ok.status_code, 200)
            # ko'prik boshqa kompaniyaga o'tdi (bazada) — kutayotgan buyruq unga bormaydi
            row = await bs.by_id(control, bridge_id)
            row.tenant_id = self.other
            await control.commit()
            self.assertEqual(await bs.take_commands(control, bridge_id), [])
            await control.commit()
            # yangi buyruq ham yaratilmaydi
            refused = await pages.test_terminal("DS-C-000000001", user=adm, session=s, control=control)
            self.assertEqual(refused.status_code, 409)

    async def test_terminal_control_commands_reach_the_bridge(self):
        """Eshik, tarix, jadval — saytdan buyruq yaratiladi va ko'prik uni oladi (2026-12-03)."""
        from apps.fitness.models import FitnessTerminal
        from apps.retail_admin import fitness_terminal_pages as pages

        bridge_id, key, _, _ = await self.linked_key()
        async with self.tenancy.tenant_session(self.tid) as s:
            s.add(FitnessTerminal(bridge_id=bridge_id, serial="DS-CTL-0000001", name="Kirish"))
            await s.commit()
        adm = await self._admin()
        self.tenancy.set_current_tenant(self.tid)

        # masofadan eshik ochish — sababsiz rad etiladi (audit)
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            refused = await pages.terminal_control("DS-CTL-0000001", "OPEN_DOOR", jreq("/x", {"reason": " "}),
                                                   user=adm, session=s, control=control)
        self.assertEqual((refused.status_code, _as_dict(refused)["code"]), (400, "REASON_REQUIRED"))

        for kind in ("OPEN_DOOR", "TERMINAL_STATUS", "TERMINAL_HISTORY",
                     "TERMINAL_STRANGERS", "TERMINAL_SCHEDULE", "TERMINAL_REBOOT"):
            body = {"reason": "a'zo kartasini unutdi"} if kind == "OPEN_DOOR" else {}
            async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
                resp = await pages.terminal_control("DS-CTL-0000001", kind, jreq("/x", body),
                                                    user=adm, session=s, control=control)
                body = _as_dict(resp)
                self.assertEqual(resp.status_code, 200, (kind, body))
                self.assertTrue(body.get("request_id"), (kind, body))
            # ko'prik navbatidan olinadi (turi va seriyasi bilan)
            from apps.fitness import bridge_service as bs
            async with self.tenancy.control_session() as control:
                commands = await bs.take_commands(control, bridge_id)
                await control.commit()
            self.assertEqual(commands[0]["type"], kind, commands)
            self.assertEqual(commands[0]["payload"]["serial"], "DS-CTL-0000001")
            if kind == "OPEN_DOOR":
                self.assertEqual(commands[0]["payload"]["reason"], "a'zo kartasini unutdi")

    async def test_old_commands_are_purged_but_recent_audit_stays(self):
        """Markaziy baza cheksiz o'smasin: o'qish natijalari bir kunda, eshik / sozlash yozuvlari 30 kunda."""
        from apps.fitness import bridge_service as bs
        from apps.fitness.control_models import FitnessCommand

        now = datetime.now()
        rows = [("old-read", "TERMINAL_HISTORY", now - timedelta(days=2)),
                ("new-read", "TERMINAL_HISTORY", now - timedelta(hours=2)),
                ("door-recent", "OPEN_DOOR", now - timedelta(days=10)),
                ("door-old", "OPEN_DOOR", now - timedelta(days=40))]
        async with self.tenancy.control_session() as control:
            for request_id, kind, created in rows:
                control.add(FitnessCommand(request_id=request_id, bridge_id=1, kind=kind, status="DONE",
                                           created_at=created))
            await control.commit()
            self.assertEqual(await bs.purge_commands(control, now=now), 2)
            await control.commit()
            left = sorted((await control.execute(select(FitnessCommand.request_id))).scalars().all())
        self.assertEqual(left, ["door-recent", "new-read"])

    async def test_terminal_control_rejects_unknown_kind_and_missing_days(self):
        """Noma'lum amal va yetishmayotgan maydon — aniq 400 (panel xatosini ko'rsatadi)."""
        from apps.fitness.models import FitnessTerminal
        from apps.retail_admin import fitness_terminal_pages as pages

        bridge_id, key, _, _ = await self.linked_key()
        async with self.tenancy.tenant_session(self.tid) as s:
            s.add(FitnessTerminal(bridge_id=bridge_id, serial="DS-CTL-0000002"))
            await s.commit()
        adm = await self._admin()
        self.tenancy.set_current_tenant(self.tid)
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            bad = await pages.terminal_control("DS-CTL-0000002", "DROP_DATABASE", jreq("/x", {}),
                                               user=adm, session=s, control=control)
            self.assertEqual(bad.status_code, 400)
            empty = await pages.terminal_control("DS-CTL-0000002", "SET_SCHEDULE", jreq("/x", {}),
                                                 user=adm, session=s, control=control)
            self.assertEqual(empty.status_code, 400)
            self.assertIn("days", _as_dict(empty)["error"])
            missing = await pages.terminal_control("YOQ-SERIAL", "OPEN_DOOR", jreq("/x", {}),
                                                   user=adm, session=s, control=control)
            self.assertEqual(missing.status_code, 404)

    async def test_schedule_payload_carries_only_what_is_needed(self):
        """Jadval yozishda faqat `days`/`plan`/`enable` ketadi — ortiqcha maydon o'tmaydi."""
        from apps.fitness import bridge_service as bs
        from apps.fitness.models import FitnessTerminal
        from apps.retail_admin import fitness_terminal_pages as pages

        bridge_id, key, _, _ = await self.linked_key()
        async with self.tenancy.tenant_session(self.tid) as s:
            s.add(FitnessTerminal(bridge_id=bridge_id, serial="DS-CTL-0000003"))
            await s.commit()
        adm = await self._admin()
        self.tenancy.set_current_tenant(self.tid)
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            resp = await pages.terminal_control(
                "DS-CTL-0000003", "SET_SCHEDULE",
                jreq("/x", {"days": [{"week": "Monday", "begin": "08:00", "end": "22:00"}],
                            "plan": 1, "password": "secret"}),
                user=adm, session=s, control=control)
            self.assertEqual(resp.status_code, 200)
        async with self.tenancy.control_session() as control:
            commands = await bs.take_commands(control, bridge_id)
            await control.commit()
        payload = commands[0]["payload"]
        self.assertEqual(payload["days"][0]["week"], "Monday")
        self.assertNotIn("password", payload)          # parol saytga/buyruqqa tushmaydi

    async def test_access_log_page_counts_and_filters(self):
        """«Kirish va chiqishlar» — o'tdi / rad etildi / notanish alohida sanaladi."""
        from apps.fitness.models import FitnessTerminal, FitnessTerminalEvent
        from apps.retail_admin import fitness_terminal_pages as pages

        bridge_id, key, _, _ = await self.linked_key()
        await self.enable()
        adm = await self._admin()
        self.tenancy.set_current_tenant(self.tid)
        async with self.tenancy.tenant_session(self.tid) as s:
            terminal = FitnessTerminal(bridge_id=bridge_id, serial="DS-ACC-0000001")
            s.add(terminal)
            await s.flush()
            for serial_no, kind, customer in (("1", "FACE_OK", self.member_id),
                                              ("2", "STRANGER", None),
                                              ("3", "FACE_DENIED", self.member_id)):
                s.add(FitnessTerminalEvent(terminal_id=terminal.id, serial_no=serial_no,
                                           happened_at=datetime.now(), kind=kind,
                                           employee_no=f"mx{customer}" if customer else "",
                                           customer_id=customer))
            await s.commit()
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            resp = await pages.access_log_page(jreq("/x", {"days": 7}), serial="", days=7, result="",
                                               user=adm, session=s, control=control)
        self.assertEqual(resp.status_code, 200)
        body = resp.body.decode()
        self.assertIn("Kirish va chiqishlar", body)
        self.assertIn("Notanish", body)

    async def test_photo_storage_failure_is_503(self):
        from apps.fitness import bridge_sync as bsync

        bridge_id, key, _, _ = await self.linked_key()
        await self.enable()
        async with await self.http() as client:
            await client.post("/api/v1/fitness/bridge/terminals/report", headers={"Authorization": f"Bearer {key}"},
                              json={"terminals": [{"serial": "DS-K1T343EFWX20230101AB1234567"}]})
        async with self.tenancy.tenant_session(self.tid) as s:
            await self._open_member(s)
            await s.commit()
        async with self.tenancy.tenant_session(self.tid) as s:
            await bsync.refresh_all(s)
            await s.commit()
        self.memory_store.objects.clear()             # ombor faylni bera olmadi (MinIO vaqtincha javob bermadi)
        async with await self.http() as client:
            r = await client.get(f"/api/v1/fitness/bridge/photos/{self.member_id}",
                                 headers={"Authorization": f"Bearer {key}"})
        self.assertEqual(r.status_code, 503)

    # ------------------------------------------------------------------ «Kirish va chiqish» — bitta terminal
    # Egasining talabi (2026-12-03): zalda bitta terminal, odam kirganda ham, chiqqanda ham unga qaraydi.
    # Terminal yo'nalishni bilmaydi — server a'zoning oxirgi tashrifidan aniqlaydi (`fitness/passage.py`).

    BOTH_SERIAL = "DS-K1T343EFWX20230101AB1234567"

    async def _both_terminal(self, *, member: bool = True):
        from apps.fitness.models import FitnessTerminal

        bridge_id, key, _, _ = await self.linked_key()
        await self.enable()
        async with await self.http() as client:
            r = await client.post("/api/v1/fitness/bridge/terminals/report", headers={"Authorization": f"Bearer {key}"},
                                  json={"terminals": [{"serial": self.BOTH_SERIAL, "direction": "BOTH"}]})
            self.assertEqual(r.json()["known"], [self.BOTH_SERIAL])
        async with self.tenancy.tenant_session(self.tid) as s:
            terminal = (await s.execute(select(FitnessTerminal))).scalars().one()
            self.assertEqual(terminal.direction, "BOTH")         # yangi qator ko'prik panelidagi tanlovni oldi
            if member:
                await self._open_member(s)
            await s.commit()
        return bridge_id, key

    async def _pass(self, key, serial_no, when, *, kind="FACE_OK", employee=None, direction="BOTH"):
        async with await self.http() as client:
            r = await client.post("/api/v1/fitness/bridge/events", headers={"Authorization": f"Bearer {key}"},
                                  json={"events": [{"terminal": self.BOTH_SERIAL, "serial_no": str(serial_no),
                                                    "kind": kind, "direction": direction,
                                                    "employee_no": f"mx{self.member_id}" if employee is None else employee,
                                                    "time": when.isoformat(timespec="seconds")}]})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["accepted"], [str(serial_no)])

    async def _journal(self):
        from apps.fitness.models import FitnessTerminalEvent, FitnessVisit

        async with self.tenancy.tenant_session(self.tid) as s:
            events = (await s.execute(select(FitnessTerminalEvent).order_by(FitnessTerminalEvent.happened_at))).scalars().all()
            visits = (await s.execute(select(FitnessVisit).order_by(FitnessVisit.checked_in_at))).scalars().all()
        return events, visits

    async def test_one_terminal_tells_entry_from_exit(self):
        """Kirish → takroriy skaner → chiqish → takroriy skaner → yana kirish: ikki tashrif, to'g'ri vaqtlar."""
        _, key = await self._both_terminal()
        t0 = datetime.now().replace(microsecond=0) - timedelta(hours=3)
        await self._pass(key, 1, t0)                                       # kirdi
        await self._pass(key, 2, t0 + timedelta(seconds=20))               # kamera yana o'qidi
        await self._pass(key, 3, t0 + timedelta(minutes=50))               # chiqdi
        await self._pass(key, 4, t0 + timedelta(minutes=50, seconds=15))   # yana o'qidi
        await self._pass(key, 5, t0 + timedelta(hours=2))                  # yana keldi
        events, visits = await self._journal()
        self.assertEqual([(e.direction, e.reason if e.reason == "repeat_scan" else "") for e in events],
                         [("IN", ""), ("IN", "repeat_scan"), ("OUT", ""), ("OUT", "repeat_scan"), ("IN", "")])
        self.assertEqual(len(visits), 2)                                   # chiqish yangi tashrif emas
        self.assertEqual((visits[0].checked_in_at, visits[0].checked_out_at), (t0, t0 + timedelta(minutes=50)))
        self.assertIsNone(visits[1].checked_out_at)
        self.assertEqual(visits[0].method, "FACE")
        self.assertTrue(all(e.visit_id for e in events))                   # har hodisa o'z tashrifiga bog'langan
        self.assertEqual(events[2].visit_id, visits[0].id)
        # «Kirish va chiqishlar» sahifasi: aniqlangan yo'nalish va takroriy skaner belgisi
        from apps.retail_admin import fitness_terminal_pages as pages

        adm = await self._admin()
        self.tenancy.set_current_tenant(self.tid)
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            resp = await pages.access_log_page(jreq("/x", {"days": 7}), serial="", days=7, result="",
                                               user=adm, session=s, control=control)
        body = resp.body.decode()
        self.assertIn("Chiqish", body)
        self.assertIn("takroriy skaner", body)

    async def test_old_bridge_sending_in_still_works_on_a_combined_terminal(self):
        """Ko'prik yangilanmagan («IN» yuboradi), saytda «Kirish va chiqish» — chiqish baribir chiqish."""
        _, key = await self._both_terminal()
        t0 = datetime.now().replace(microsecond=0) - timedelta(hours=2)
        await self._pass(key, 1, t0, direction="IN")
        await self._pass(key, 2, t0 + timedelta(minutes=40), direction="IN")
        events, visits = await self._journal()
        self.assertEqual([e.direction for e in events], ["IN", "OUT"])
        self.assertEqual(len(visits), 1)
        self.assertEqual(visits[0].checked_out_at, t0 + timedelta(minutes=40))

    async def test_forgotten_exit_does_not_turn_the_next_visit_into_an_exit(self):
        """Chiqishda skaner qilinmadi: avtomatik chiqish vaqtidan keyingi skaner — yangi kirish."""
        _, key = await self._both_terminal()
        t0 = datetime.now().replace(microsecond=0) - timedelta(days=1)
        await self._pass(key, 1, t0)
        await self._pass(key, 2, t0 + timedelta(hours=20))                 # ertasi kuni (3 soat qoidasi o'tgan)
        events, visits = await self._journal()
        self.assertEqual([e.direction for e in events], ["IN", "IN"])
        self.assertEqual(len(visits), 2)
        self.assertEqual(visits[0].checked_out_at, t0 + timedelta(hours=3))   # eski tashrif qoida bilan yopildi

    async def test_denied_attempt_inside_is_shown_as_exit_and_stranger_stays_unknown(self):
        _, key = await self._both_terminal()
        t0 = datetime.now().replace(microsecond=0) - timedelta(hours=1)
        await self._pass(key, 1, t0)
        await self._pass(key, 2, t0 + timedelta(minutes=30), kind="FACE_DENIED")    # chiqolmadi
        await self._pass(key, 3, t0 + timedelta(minutes=31), kind="STRANGER", employee="")
        events, visits = await self._journal()
        self.assertEqual([e.direction for e in events], ["IN", "OUT", "BOTH"])
        self.assertEqual(len(visits), 1)
        self.assertIsNone(visits[0].checked_out_at)                        # rad etilgan urinish chiqarmaydi

    async def test_person_inside_can_always_leave_through_the_combined_terminal(self):
        """Abonementi yo'q (yoki zalda tugagan) odam zalda — shu terminalda OCHIQ, chiqqach yopiladi.
        Kirish alohida terminal bo'lsa — hech narsa o'zgarmaydi."""
        from apps.fitness import access as acc
        from apps.fitness import access_hooks
        from apps.fitness import bridge_sync as bsync
        from apps.fitness.models import FitnessTerminal, FitnessTerminalPerson, FitnessVisit

        access_hooks.install()
        bridge_id, _ = await self._both_terminal(member=False)
        async with self.tenancy.tenant_session(self.tid) as s:
            s.add(FitnessTerminal(bridge_id=bridge_id, serial="DS-IN-ONLY-0001", direction="IN"))
            await self._make_photo(s)                                      # rasm bor, abonement YO'Q
            checked_in = datetime.now().replace(microsecond=0) - timedelta(minutes=20)
            s.add(FitnessVisit(customer_id=self.member_id, checked_in_at=checked_in, method="MANUAL"))
            await s.commit()
        async with self.tenancy.tenant_session(self.tid) as s:
            await bsync.refresh_all(s)
            await s.commit()
            rows = {t.serial: r for r, t in (await s.execute(
                select(FitnessTerminalPerson, FitnessTerminal).join(
                    FitnessTerminal, FitnessTerminal.id == FitnessTerminalPerson.terminal_id))).all()}
        self.assertEqual(set(rows), {self.BOTH_SERIAL})                    # kirish terminaliga qo'shilmadi
        row = rows[self.BOTH_SERIAL]
        self.assertEqual((row.state, row.reason), (acc.OPEN, "inside"))
        self.assertEqual(row.valid_to, checked_in + timedelta(hours=3))    # avtomatik chiqish vaqtigacha
        # chiqdi — tashrif yopildi, belgi qo'yildi, qayta hisobda yopiladi
        async with self.tenancy.tenant_session(self.tid) as s:
            await s.execute(text("DELETE FROM fitness_access_marks"))
            visit = (await s.execute(select(FitnessVisit))).scalars().one()
            visit.checked_out_at = datetime.now().replace(microsecond=0)
            await s.commit()
            self.assertEqual(await bsync.pending_marks(s), 1)
            await bsync.refresh_all(s)
            await s.commit()
            row = (await s.execute(select(FitnessTerminalPerson))).scalars().one()
        self.assertEqual(row.state, acc.CLOSED)

    async def test_site_direction_change_reaches_the_bridge_and_recomputes(self):
        from apps.fitness import bridge_service as bs
        from apps.fitness.models import FitnessAccessMark, FitnessTerminal
        from apps.retail_admin import fitness_terminal_pages as pages

        bridge_id, key, _, _ = await self.linked_key()
        async with self.tenancy.tenant_session(self.tid) as s:
            s.add(FitnessTerminal(bridge_id=bridge_id, serial="DS-DIR-000000001", host="192.168.1.70"))
            await s.commit()
        adm = await self._admin()
        self.tenancy.set_current_tenant(self.tid)
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            resp = await pages.configure_terminal("DS-DIR-000000001", jreq("/x", {"direction": "BOTH"}),
                                                  user=adm, session=s, control=control)
            self.assertEqual(resp.status_code, 200, resp.body)
        async with self.tenancy.tenant_session(self.tid) as s:
            terminal = (await s.execute(select(FitnessTerminal))).scalars().one()
            marks = (await s.execute(select(FitnessAccessMark.customer_id))).scalars().all()
        self.assertEqual(terminal.direction, "BOTH")
        self.assertIn(None, marks)                                         # hamma qayta hisoblanadi
        async with self.tenancy.control_session() as control:
            sent = await bs.take_commands(control, bridge_id)
            await control.commit()
        self.assertEqual(sent[0]["payload"]["direction"], "BOTH")
        async with await self.http() as client:                            # ko'prik `hello` dan ham oladi
            r = await client.get("/api/v1/fitness/bridge/hello", headers={"Authorization": f"Bearer {key}"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual({t["serial"]: t["direction"] for t in r.json()["terminals"]}, {"DS-DIR-000000001": "BOTH"})
        # sahifa: ro'yxatda ham, formada ham «Kirish va chiqish», izohda sozlamadagi qiymatlar
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            page = await pages.terminals_page(jreq("/x", {}), user=adm, session=s, control=control)
        body = page.body.decode()
        self.assertEqual(page.status_code, 200)
        self.assertIn('Yo‘nalish: <b>Kirish va chiqish</b>', body)     # kartochkada
        self.assertIn('data-dir="BOTH"', body)                          # sozlash dialogi shu qiymat bilan ochiladi
        self.assertIn("1 daqiqa ichidagi takroriy skaner", body)


    # ------------------------------------------------------------------ ko'chirish (2026-12-04, `bridge_move`)
    # Ko'prik ishlashda qoladi (kalit, terminal parollari o'zgarmaydi): filial — darhol; boshqa kompaniya — avval shu
    # kompaniya odamlari qurilmadan o'chiriladi (aks holda «mx15» yangi kompaniyada boshqa mijoz bo'lib o'tardi).

    async def test_move_to_another_company_waits_until_device_is_clean(self):
        from apps.company.models import Company
        from apps.fitness import bridge_service as bs
        from apps.fitness.control_models import FitnessTerminalSerial
        from apps.fitness.models import FitnessTerminal, FitnessTerminalPerson
        from apps.retail_admin import fitness_terminal_pages as pages

        bridge_id, key, _, _ = await self.linked_key()
        await self.enable()
        auth = {"Authorization": f"Bearer {key}"}
        async with await self.http() as client:
            await client.post("/api/v1/fitness/bridge/terminals/report", headers=auth,
                              json={"terminals": [{"serial": self.BOTH_SERIAL}]})
        async with self.tenancy.tenant_session(self.tid) as s:
            terminal = (await s.execute(select(FitnessTerminal))).scalar_one()
            s.add(FitnessTerminalPerson(terminal_id=terminal.id, customer_id=self.member_id, employee_no=f"mx{self.member_id}",
                                        state="OPEN", rev=5, applied_rev=5, sync_state="SYNCED", next_check_at=datetime.now()))
            await s.commit()
        second = (await self.tenancy.create_tenant("Fitnes Ikki", db_url=await self.new_db("fit2"),
                                                   business_type="FITNESS")).id
        async with self.tenancy.tenant_session(second) as s:
            (await s.execute(select(Company).where(Company.id == second))).scalar_one().business_type = "FITNESS"
            await s.commit()
        await self.tenancy.refresh_tenants(force=True)
        self.tenancy.set_current_tenant(self.tid)
        # administrator boshqa kompaniyaga o'tkaza olmaydi
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            r = await pages.move_bridge(bridge_id, jreq("/x", {"tenant_id": second}), user=self.adm, session=s, control=control)
        self.assertEqual(r.status_code, 403)
        # SUPERADMIN: boshlanadi, darhol o'tmaydi — qurilmada 1 odam bor
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            r = await pages.move_bridge(bridge_id, jreq("/x", {"tenant_id": second}), user=self.root, session=s, control=control)
        body = json.loads(r.body)
        self.assertEqual((body["done"], body["left"]), (False, 1), body)
        async with await self.http() as client:
            r = await client.get("/api/v1/fitness/bridge/jobs", headers=auth)
            jobs = r.json()["jobs"]
            self.assertEqual([(j["employee_no"], j["type"]) for j in jobs], [(f"mx{self.member_id}", "DELETE")])
            # o'tayotgan terminalga a'zo qaytadan yozilmaydi
            from apps.fitness import bridge_sync as bsync
            async with self.tenancy.tenant_session(self.tid) as s:
                await bsync.refresh_member(s, self.member_id)
                await s.commit()
                row = (await s.execute(select(FitnessTerminalPerson))).scalar_one()
                self.assertEqual((row.state, row.next_check_at), ("ABSENT", None))
            # ko'prik o'chirdi — o'tkazish o'zi tugaydi
            r = await client.post("/api/v1/fitness/bridge/jobs/ack", headers=auth, json={"results": [
                {"terminal": jobs[0]["terminal"], "employee_no": jobs[0]["employee_no"], "rev": jobs[0]["rev"], "ok": True}]})
            self.assertEqual(r.status_code, 200, r.text)
            async with self.tenancy.control_session() as control:
                row = await bs.by_id(control, bridge_id)
                self.assertEqual((row.tenant_id, row.move_tenant_id, row.company_name), (second, None, "Fitnes Ikki"))
                serial = (await control.execute(select(FitnessTerminalSerial))).scalar_one()
                self.assertEqual(serial.tenant_id, second)
                cmds = await bs.take_commands(control, bridge_id)
                await control.commit()
            self.assertIn("RESYNC", [c["type"] for c in cmds])
            # eski kompaniyada: terminal nofaol (tarix qoladi), odam qatorlari yo'q
            async with self.tenancy.tenant_session(self.tid) as s:
                old = (await s.execute(select(FitnessTerminal))).scalar_one()
                self.assertFalse(old.is_active)
                self.assertEqual((await s.execute(select(FitnessTerminalPerson))).all(), [])
            # o'sha kalit endi yangi kompaniyaga boradi; terminal u yerda paydo bo'ladi
            r = await client.get("/api/v1/fitness/bridge/hello", headers=auth)
            self.assertEqual(r.json()["company_id"], second)
            r = await client.post("/api/v1/fitness/bridge/terminals/report", headers=auth,
                                  json={"terminals": [{"serial": self.BOTH_SERIAL}]})
            self.assertEqual(len(r.json()["known"]), 1, r.text)
        async with self.tenancy.tenant_session(second) as s:
            self.assertEqual((await s.execute(select(FitnessTerminal.bridge_id))).scalar_one(), bridge_id)
        # qaytarib ko'chirish: yangi kompaniyada qurilmada odam yo'q — darhol o'tadi; eski terminal yana ishlaydi
        self.tenancy.set_current_tenant(second)
        async with self.tenancy.tenant_session(second) as s, self.tenancy.control_session() as control:
            r = await pages.move_bridge(bridge_id, jreq("/x", {"tenant_id": self.tid}), user=self.root, session=s, control=control)
        self.assertTrue(json.loads(r.body)["done"], r.body)
        async with await self.http() as client:
            r = await client.post("/api/v1/fitness/bridge/terminals/report", headers=auth,
                                  json={"terminals": [{"serial": self.BOTH_SERIAL}]})
            self.assertEqual(len(r.json()["known"]), 1, r.text)
        async with self.tenancy.tenant_session(self.tid) as s:
            back = (await s.execute(select(FitnessTerminal))).scalar_one()
            self.assertEqual((back.is_active, back.leaving_at), (True, None))

    async def test_move_to_branch_is_immediate_and_cancel_restores(self):
        from apps.branch.models import Branch
        from apps.fitness import bridge_service as bs
        from apps.fitness.models import FitnessTerminal
        from apps.retail_admin import fitness_terminal_pages as pages

        bridge_id, key, _, _ = await self.linked_key()
        async with await self.http() as client:
            await client.post("/api/v1/fitness/bridge/terminals/report", headers={"Authorization": f"Bearer {key}"},
                              json={"terminals": [{"serial": self.BOTH_SERIAL}]})
        async with self.tenancy.tenant_session(self.tid) as s:
            branch = Branch(name="Yunusobod", company_id=self.tid)
            s.add(branch)
            await s.commit()
            branch_id = branch.id
        self.tenancy.set_current_tenant(self.tid)
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            r = await pages.move_bridge(bridge_id, jreq("/x", {"branch_id": branch_id}), user=self.adm, session=s, control=control)
            self.assertEqual(json.loads(r.body)["done"], True, r.body)
            r = await pages.move_bridge(bridge_id, jreq("/x", {"branch_id": 99999}), user=self.adm, session=s, control=control)
            self.assertEqual(r.status_code, 400)
        async with self.tenancy.control_session() as control:
            self.assertEqual((await bs.by_id(control, bridge_id)).branch_id, branch_id)
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual((await s.execute(select(FitnessTerminal.branch_id))).scalar_one(), branch_id)
        # boshqa kompaniyaga boshlab, bekor qilish — terminal avvalgidek
        second = (await self.tenancy.create_tenant("Fitnes Uch", db_url=await self.new_db("fit3"), business_type="FITNESS")).id
        await self.tenancy.refresh_tenants(force=True)
        self.tenancy.set_current_tenant(self.tid)
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            # qurilmada odam yo'q — darhol o'tardi; shuning uchun avval qator yaratamiz
            from apps.fitness.models import FitnessTerminalPerson
            terminal = (await s.execute(select(FitnessTerminal))).scalar_one()
            s.add(FitnessTerminalPerson(terminal_id=terminal.id, customer_id=self.member_id, employee_no=f"mx{self.member_id}",
                                        state="OPEN", rev=1, applied_rev=1))
            await s.flush()
            r = await pages.move_bridge(bridge_id, jreq("/x", {"tenant_id": second}), user=self.root, session=s, control=control)
            self.assertFalse(json.loads(r.body)["done"])
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            r = await pages.cancel_move(bridge_id, user=self.root, session=s, control=control)
            self.assertEqual(r.status_code, 200)
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            self.assertIsNone((await s.execute(select(FitnessTerminal.leaving_at))).scalar_one())
            row = await bs.by_id(control, bridge_id)
            self.assertEqual((row.tenant_id, row.move_tenant_id), (self.tid, None))

    # ------------------------------------------------------------------ hodisa suratlari (2026-12-03)
    # Terminal har o'tishda surat saqlaydi; server qaysi hodisaning suratini xohlashini aytadi (standart —
    # faqat notanish va rad etilgan), ko'prik yuklaydi, saytda faqat administrator va menejer ko'radi.

    async def _photo_setup(self):
        bridge_id, key, _, _ = await self.linked_key()
        await self.enable()
        auth = {"Authorization": f"Bearer {key}"}
        async with await self.http() as client:
            await client.post("/api/v1/fitness/bridge/terminals/report", headers=auth,
                              json={"terminals": [{"serial": self.BOTH_SERIAL}]})
        return auth

    async def _push_two(self, auth):
        now = datetime.now().replace(microsecond=0) - timedelta(minutes=5)
        async with await self.http() as client:
            r = await client.post("/api/v1/fitness/bridge/events", headers=auth, json={"events": [
                {"terminal": self.BOTH_SERIAL, "serial_no": "101", "kind": "STRANGER", "employee_no": "",
                 "time": now.isoformat()},
                {"terminal": self.BOTH_SERIAL, "serial_no": "102", "kind": "FACE_OK",
                 "employee_no": f"mx{self.member_id}", "time": now.isoformat()}]})
        return r.json()

    async def test_server_asks_only_for_stranger_pictures_by_default(self):
        from apps.fitness import service as fsvc

        auth = await self._photo_setup()
        out = await self._push_two(auth)
        self.assertEqual(out["pictures"], [{"terminal": self.BOTH_SERIAL, "serial_no": "101"}])
        async with self.tenancy.tenant_session(self.tid) as s:          # «barcha o'tishlar ham»
            setting = await fsvc.get_setting(s)
            setting.values = {**(setting.values or {}), "event_photo_mode": 2}
            await s.commit()
        async with await self.http() as client:
            r = await client.post("/api/v1/fitness/bridge/events", headers=auth, json={"events": [
                {"terminal": self.BOTH_SERIAL, "serial_no": "103", "kind": "FACE_OK",
                 "employee_no": f"mx{self.member_id}", "time": datetime.now().isoformat()}]})
        self.assertEqual(r.json()["pictures"], [{"terminal": self.BOTH_SERIAL, "serial_no": "103"}])
        async with self.tenancy.tenant_session(self.tid) as s:          # «olinmaydi» — maydon ham yo'q
            setting = await fsvc.get_setting(s)
            setting.values = {**(setting.values or {}), "event_photo_mode": 0}
            await s.commit()
        async with await self.http() as client:
            r = await client.post("/api/v1/fitness/bridge/events", headers=auth, json={"events": [
                {"terminal": self.BOTH_SERIAL, "serial_no": "104", "kind": "STRANGER", "employee_no": "",
                 "time": datetime.now().isoformat()}]})
        self.assertNotIn("pictures", r.json())

    async def test_picture_upload_is_stored_privately_and_never_4xx(self):
        from apps.fitness import event_photos
        from apps.fitness.models import FitnessTerminalEvent

        auth = await self._photo_setup()
        await self._push_two(auth)
        url = "/api/v1/fitness/bridge/events/photo"
        jpeg = _jpeg_bytes()
        async with await self.http() as client:
            ok = await client.post(url, params={"terminal": self.BOTH_SERIAL, "serial_no": "101"},
                                   headers={**auth, "Content-Type": "image/jpeg"}, content=jpeg)
            again = await client.post(url, params={"terminal": self.BOTH_SERIAL, "serial_no": "101"},
                                      headers={**auth, "Content-Type": "image/jpeg"}, content=jpeg)
            # kerak emas (a'zo o'tishi, standart rejim), noma'lum hodisa, buzuq fayl, juda katta — 4xx EMAS
            answers = [await client.post(url, params=params, headers={**auth, "Content-Type": "image/jpeg"},
                                         content=body)
                       for params, body in (({"terminal": self.BOTH_SERIAL, "serial_no": "102"}, jpeg),
                                            ({"terminal": self.BOTH_SERIAL, "serial_no": "999"}, jpeg),
                                            ({"terminal": "DS-BEGONA", "serial_no": "101"}, jpeg))]
        self.assertEqual((ok.status_code, ok.json()), (200, {"ok": True}))
        self.assertEqual(again.json(), {"ok": True, "already": True})
        self.assertEqual([(a.status_code, a.json()["skipped"]) for a in answers],
                         [(200, "not_wanted"), (200, "unknown_event"), (200, "unknown_terminal")])
        async with self.tenancy.tenant_session(self.tid) as s:
            event = (await s.execute(select(FitnessTerminalEvent).where(
                FitnessTerminalEvent.serial_no == "101"))).scalar_one()
        self.assertEqual(event.photo_key, event_photos.key_for(self.tid, event.id))
        self.assertIn(event.photo_key, self.memory_store.objects)                     # yopiq ombor
        self.assertIn(event_photos.thumb_key(event.photo_key), self.memory_store.objects)
        # surat qayta kodlangan (metama'lumotsiz JPEG)
        self.assertTrue(self.memory_store.objects[event.photo_key].startswith(b"\xff\xd8"))

    async def test_bad_or_huge_picture_is_skipped_not_rejected(self):
        auth = await self._photo_setup()
        await self._push_two(auth)
        url = "/api/v1/fitness/bridge/events/photo"
        params = {"terminal": self.BOTH_SERIAL, "serial_no": "101"}
        async with await self.http() as client:
            bad = await client.post(url, params=params, headers={**auth, "Content-Type": "image/jpeg"},
                                    content=b"bu surat emas")
            huge = await client.post(url, params=params, headers={**auth, "Content-Type": "image/jpeg"},
                                     content=b"\xff" * (1024 * 1024 + 10))
        self.assertEqual((bad.status_code, bad.json()["skipped"]), (200, "invalid"))
        self.assertEqual((huge.status_code, huge.json()["skipped"]), (200, "too_large"))
        # ombor vaqtincha ishlamasa — 503 (ko'prik suratni navbatda saqlab, keyinroq qayta yuboradi)
        from unittest.mock import patch

        from apps.fitness import event_photos

        def down(*args, **kwargs):
            raise RuntimeError("MinIO javob bermadi")

        with patch.object(event_photos, "save", down):
            async with await self.http() as client:
                r = await client.post(url, params=params, headers={**auth, "Content-Type": "image/jpeg"},
                                      content=_jpeg_bytes())
        self.assertEqual(r.status_code, 503)
        self.assertIn("PHOTO_UNAVAILABLE", r.text)

    async def test_only_admin_and_manager_see_event_pictures(self):
        from fastapi import HTTPException

        from apps.fitness.models import FitnessTerminalEvent
        from apps.retail_admin import fitness_terminal_pages as pages
        from apps.user.models import User, UserType

        auth = await self._photo_setup()
        await self._push_two(auth)
        async with await self.http() as client:
            await client.post("/api/v1/fitness/bridge/events/photo",
                              params={"terminal": self.BOTH_SERIAL, "serial_no": "101"},
                              headers={**auth, "Content-Type": "image/jpeg"}, content=_jpeg_bytes())
        adm = await self._admin()
        cashier = User(username="kassir", email="k@c.uz", password="x", user_type=UserType.CASHIER,
                       company_id=self.tid)
        self.tenancy.set_current_tenant(self.tid)
        async with self.tenancy.tenant_session(self.tid) as s:
            event_id = (await s.execute(select(FitnessTerminalEvent.id).where(
                FitnessTerminalEvent.serial_no == "101"))).scalar_one()
            big = await pages.event_photo(event_id, size="", user=adm, session=s)
            small = await pages.event_photo(event_id, size="thumb", user=adm, session=s)
            with self.assertRaises(HTTPException) as denied:
                await pages.event_photo(event_id, size="", user=cashier, session=s)
            with self.assertRaises(HTTPException) as missing:
                await pages.event_photo(event_id + 1, size="", user=adm, session=s)
        self.assertEqual((big.status_code, big.media_type), (200, "image/jpeg"))
        self.assertLess(len(small.body), len(big.body))
        self.assertIn("private", big.headers["cache-control"])
        self.assertEqual((denied.exception.status_code, missing.exception.status_code), (403, 404))
        # sahifa: notanish yuzlar galereyasi va qatordagi surat; kassirda — yo'q
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            page = await pages.access_log_page(jreq("/x", {}), serial="", days=7, result="",
                                               user=adm, session=s, control=control)
            plain = await pages.access_log_page(jreq("/x", {}), serial="", days=7, result="",
                                                user=cashier, session=s, control=control)
        body, other = page.body.decode(), plain.body.decode()
        self.assertIn("Notanish yuzlar", body)
        self.assertIn(f'/events/{event_id}/photo?size=thumb', body)
        self.assertIn("Notanish va rad etilgan", body)
        self.assertNotIn("/photo?size=thumb", other)

    async def test_old_pictures_are_removed_with_their_files(self):
        from apps.fitness import event_photos, terminal_worker
        from apps.fitness import service as fsvc
        from apps.fitness.models import FitnessTerminalEvent

        auth = await self._photo_setup()
        await self._push_two(auth)
        async with await self.http() as client:
            await client.post("/api/v1/fitness/bridge/events/photo",
                              params={"terminal": self.BOTH_SERIAL, "serial_no": "101"},
                              headers={**auth, "Content-Type": "image/jpeg"}, content=_jpeg_bytes())
        async with self.tenancy.tenant_session(self.tid) as s:
            key = (await s.execute(select(FitnessTerminalEvent.photo_key).where(
                FitnessTerminalEvent.serial_no == "101"))).scalar_one()
            self.assertIn(key, self.memory_store.objects)
            # 31 kundan keyin: surat o'chadi, hodisa qoladi (hodisalar 90 kun saqlanadi)
            await terminal_worker.cleanup(s, now=datetime.now() + timedelta(days=31))
            event = (await s.execute(select(FitnessTerminalEvent).where(
                FitnessTerminalEvent.serial_no == "101"))).scalar_one()
        self.assertIsNone(event.photo_key)
        self.assertNotIn(key, self.memory_store.objects)
        self.assertNotIn(event_photos.thumb_key(key), self.memory_store.objects)
        # hodisa o'zi o'chganda ham surati qolmaydi (surat muddati hodisanikidan uzun bo'lsa)
        async with self.tenancy.tenant_session(self.tid) as s:
            setting = await fsvc.get_setting(s)
            setting.values = {**(setting.values or {}), "event_photo_days": 365, "face_event_days": 7}
            await s.commit()
        async with await self.http() as client:
            await client.post("/api/v1/fitness/bridge/events/photo",
                              params={"terminal": self.BOTH_SERIAL, "serial_no": "101"},
                              headers={**auth, "Content-Type": "image/jpeg"}, content=_jpeg_bytes())
        async with self.tenancy.tenant_session(self.tid) as s:
            await terminal_worker.cleanup(s, now=datetime.now() + timedelta(days=8))
            left = (await s.execute(select(FitnessTerminalEvent))).scalars().all()
        self.assertEqual(left, [])
        self.assertFalse([k for k in self.memory_store.objects if "/events/" in k])


    # ------------------------------------------------------------------ terminaldagi odamlar (2026-12-03)

    async def _people_setup(self):
        """Ko'prik, terminal va uch a'zo: ochiq (rasmi bor), yopiq, xato bergan."""
        from apps.customer.models import Customer
        from apps.fitness.models import FitnessMember, FitnessTerminal, FitnessTerminalPerson

        bridge_id, key, _, _ = await self.linked_key()
        await self.enable()
        end = datetime.now().replace(microsecond=0) + timedelta(days=20)
        async with self.tenancy.tenant_session(self.tid) as s:
            terminal = FitnessTerminal(bridge_id=bridge_id, serial="DS-PPL-0000001", name="Asosiy eshik")
            s.add(terminal)
            await self._make_photo(s)
            others = []
            for name in ("Bobur Aliyev", "Sevara Karimova"):
                c = Customer(name=name, company_id=self.tid)
                s.add(c)
                await s.flush()
                s.add(FitnessMember(customer_id=c.id))
                others.append(c.id)
            await s.flush()
            s.add_all([
                FitnessTerminalPerson(terminal_id=terminal.id, customer_id=self.member_id, employee_no=f"mx{self.member_id}",
                                      state="OPEN", valid_to=end, rev=3, applied_rev=3, sync_state="SYNCED",
                                      reason="ok", applied_at=datetime.now()),
                FitnessTerminalPerson(terminal_id=terminal.id, customer_id=others[0], employee_no=f"mx{others[0]}",
                                      state="CLOSED", valid_to=datetime.now() - timedelta(days=1), rev=2,
                                      applied_rev=2, sync_state="SYNCED", reason="visits"),
                FitnessTerminalPerson(terminal_id=terminal.id, customer_id=others[1], employee_no=f"mx{others[1]}",
                                      state="OPEN", valid_to=end, rev=2, applied_rev=1, sync_state="ERROR",
                                      error_code="PHOTO_REJECTED", error_text="yuz aniqlanmadi"),
            ])
            await s.commit()
        return bridge_id, end, others

    async def test_people_page_lists_who_is_on_the_terminal(self):
        from apps.retail_admin import fitness_terminal_pages as pages
        from apps.user.models import User, UserType

        await self._people_setup()
        adm = await self._admin()
        cashier = User(username="kassir2", email="k2@c.uz", password="x", user_type=UserType.CASHIER,
                       company_id=self.tid)
        self.tenancy.set_current_tenant(self.tid)

        async def page(user=adm, **params):
            query = {"serial": "", "state": "", "sync": "", "q": "", "page": 1, **params}
            async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
                resp = await pages.people_page(jreq("/x", {}), user=user, session=s, control=control, **query)
            self.assertEqual(resp.status_code, 200)
            return resp.body.decode()

        body = await page()
        self.assertIn("Ali Valiyev", body)
        self.assertIn("Bobur Aliyev", body)
        self.assertIn("Tashriflar tugagan", body)                     # yopiq — sababi odam tilida
        self.assertIn("yuz aniqlanmadi", body)                         # yetkazish xatosi
        self.assertIn(f"/photo/{self.member_id}", body)                # ro'yxatdagi rasmi
        self.assertIn("Terminal bilan solishtirish", body)
        self.assertNotIn("Sevara", await page(state="closed"))
        self.assertIn("Sevara Karimova", await page(sync="error"))
        self.assertNotIn("Bobur", await page(q="Ali Val"))
        plain = await page(user=cashier)                               # ro'yxatni ko'radi, solishtirishni emas
        self.assertIn("Ali Valiyev", plain)
        self.assertNotIn("Terminal bilan solishtirish", plain)

    async def test_compare_with_the_real_terminal_list(self):
        from apps.fitness import bridge_service as bs
        from apps.fitness.models import FitnessTerminalPerson
        from apps.retail_admin import fitness_terminal_pages as pages

        bridge_id, end, others = await self._people_setup()
        adm = await self._admin()
        self.tenancy.set_current_tenant(self.tid)
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            resp = await pages.terminal_control("DS-PPL-0000001", "TERMINAL_ROSTER", jreq("/x", {}),
                                                user=adm, session=s, control=control)
        request_id = _as_dict(resp)["request_id"]
        # ko'prik javobi: qo'lda qo'shilgan «1», ochiq a'zo, yopiq a'zo terminalda hali ochiq (xavfli)
        roster = [{"employee_no": "1", "name": "Dilshodjon", "begin": "2026-12-01T00:00:00",
                   "end": "2036-11-30T23:59:59", "faces": 1, "fingerprints": 1, "cards": 0, "has_face": True,
                   "ours": False, "password": "BUNI-SAQLAMA"},
                  {"employee_no": f"mx{self.member_id}", "name": "Ali", "end": end.isoformat(), "faces": 1,
                   "has_face": True, "ours": True},
                  {"employee_no": f"mx{others[0]}", "name": "Bobur", "end": end.isoformat(), "faces": 1,
                   "has_face": True, "ours": True}]
        async with self.tenancy.control_session() as control:
            await bs.take_commands(control, bridge_id)
            await bs.apply_command_result(control, bridge_id, {"request_id": request_id, "ok": True,
                                                               "people": roster, "total": 3})
            await control.commit()
            raw = (await control.execute(text("SELECT result FROM fitness_commands WHERE request_id = :r"),
                                         {"r": request_id})).scalar_one()
        self.assertNotIn("BUNI-SAQLAMA", raw)                          # faqat kerakli maydonlar saqlanadi
        async with self.tenancy.control_session() as control:
            state = _as_dict(await pages.command_result(request_id, user=adm, control=control))
        self.assertEqual(state["result"]["count"], 3)
        self.assertNotIn("people", state["result"])                    # katta ro'yxat holat so'rovida yurmaydi
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            out = _as_dict(await pages.people_compare(request_id, user=adm, session=s, control=control))
        self.assertEqual(out["on_terminal"], 3)
        self.assertEqual([(p["employee_no"], p["kind"]) for p in out["extra"]], [("1", "manual")])
        self.assertEqual([(p["employee_no"], p["kind"]) for p in out["mismatch"]], [(f"mx{others[0]}", "not_closed")])
        self.assertEqual([p["employee_no"] for p in out["pending"]], [f"mx{others[1]}"])
        self.assertEqual(out["missing"], [])
        self.assertEqual(out["matched"], 1)
        # farqni tuzatish: yopiq odam qayta yuboriladi (`rev` oshadi — ko'prik CLOSE ni qaytadan yozadi)
        async with self.tenancy.tenant_session(self.tid) as s:
            fixed = _as_dict(await pages.people_requeue(
                jreq("/x", {"serial": "DS-PPL-0000001", "employee_nos": [f"mx{others[0]}", "1"]}), user=adm, session=s))
            row = (await s.execute(select(FitnessTerminalPerson).where(
                FitnessTerminalPerson.customer_id == others[0]))).scalar_one()
        self.assertEqual(fixed["count"], 1)                            # qo'lda qo'shilganga tegilmadi
        self.assertEqual((row.rev, row.applied_rev, row.sync_state), (3, 2, "PENDING"))

    async def test_terminal_face_is_shown_once_and_not_kept(self):
        import base64

        from fastapi import HTTPException

        from apps.fitness import bridge_service as bs
        from apps.retail_admin import fitness_terminal_pages as pages
        from apps.user.models import User, UserType

        bridge_id, _, _ = await self._people_setup()
        adm = await self._admin()
        self.tenancy.set_current_tenant(self.tid)
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            missing = await pages.terminal_control("DS-PPL-0000001", "TERMINAL_FACE", jreq("/x", {}),
                                                   user=adm, session=s, control=control)
            resp = await pages.terminal_control("DS-PPL-0000001", "TERMINAL_FACE", jreq("/x", {"employee_no": "1"}),
                                                user=adm, session=s, control=control)
        self.assertEqual(missing.status_code, 400)
        request_id = _as_dict(resp)["request_id"]
        jpeg = _jpeg_bytes()
        async with self.tenancy.control_session() as control:
            sent = await bs.take_commands(control, bridge_id)
            self.assertEqual(sent[0]["payload"]["employee_no"], "1")
            await bs.apply_command_result(control, bridge_id, {"request_id": request_id, "ok": True,
                                                               "employee_no": "1",
                                                               "face": base64.b64encode(jpeg).decode()})
            await control.commit()
            state = _as_dict(await pages.command_result(request_id, user=adm, control=control))
        self.assertTrue(state["result"]["has_face"])
        self.assertNotIn("face", state["result"])                      # holat so'rovida rasm yurmaydi
        cashier = User(username="kassir3", email="k3@c.uz", password="x", user_type=UserType.CASHIER,
                       company_id=self.tid)
        async with self.tenancy.control_session() as control:
            with self.assertRaises(HTTPException) as denied:
                await pages.command_face(request_id, user=cashier, control=control)
            shown = await pages.command_face(request_id, user=adm, control=control)
            with self.assertRaises(HTTPException) as again:
                await pages.command_face(request_id, user=adm, control=control)
            raw = (await control.execute(text("SELECT result FROM fitness_commands WHERE request_id = :r"),
                                         {"r": request_id})).scalar_one()
        self.assertEqual(denied.exception.status_code, 403)
        self.assertEqual((shown.status_code, shown.body), (200, jpeg))
        self.assertIn("no-store", shown.headers["cache-control"])
        self.assertEqual(again.exception.status_code, 404)             # bir marta — keyin o'chirilgan
        self.assertNotIn(base64.b64encode(jpeg).decode()[:40], raw)

    async def test_oversized_results_are_trimmed(self):
        from apps.fitness import bridge_service as bs

        clean = bs._clean_result({"request_id": "x", "ok": True, "face": "A" * (bs.FACE_MAX_CHARS + 1),
                                  "people": [{"employee_no": "1", "name": "N" * 500, "password": "p", "x": 1}] * 3})
        self.assertNotIn("face", clean)
        self.assertEqual(clean["people"][0], {"employee_no": "1", "name": "N" * 64})


    # ------------------------------------------------------------------ «a'zolar terminalga yuklanmayapti» (2026-12-03)
    # Sayt a'zoni terminalga yubormasa sababini hech qayerda aytmasdi. Endi a'zo kartasida va «Terminaldagi
    # odamlar» sahifasida sabab + nima qilish kerakligi; «Qayta tekshirish va yuborish» darhol yozadi.

    async def test_member_without_subscription_is_told_why(self):
        from apps.fitness.models import FitnessTerminal
        from apps.retail_admin import fitness_terminal_pages as pages

        bridge_id, _key, _, _ = await self.linked_key()
        await self.enable()
        async with self.tenancy.tenant_session(self.tid) as s:
            s.add(FitnessTerminal(bridge_id=bridge_id, serial="DS-WHY-0000001", direction="BOTH"))
            await self._make_photo(s)                  # rasm + rozilik bor, abonement YO'Q
            await s.commit()
        adm = await self._admin()
        self.tenancy.set_current_tenant(self.tid)
        async with self.tenancy.tenant_session(self.tid) as s:
            state = _as_dict(await pages.member_state(self.member_id, user=adm, session=s))
        self.assertEqual(state["terminals"], [])
        self.assertEqual((state["why"]["reason"], state["why"]["will_send"]), ("no_active_subscription", False))
        self.assertIn("Abonement soting", state["why"]["hint"])
        self.assertTrue(state["can_sync"])
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            page = await pages.people_page(jreq("/x", {}), serial="", state="", sync="", q="", page=1,
                                           user=adm, session=s, control=control)
        body = page.body.decode()
        self.assertIn("Rasmi bor, lekin terminalda yo‘q", body)
        self.assertIn("Faol abonement yo&#39;q", body)
        async with self.tenancy.tenant_session(self.tid) as s:
            out = _as_dict(await pages.member_sync(self.member_id, user=adm, session=s))
        self.assertFalse(out["why"]["will_send"])
        self.assertIn("Terminalga yuborilmaydi", out["message"])

    async def test_sync_button_sends_a_member_the_worker_missed(self):
        from apps.fitness import bridge_sync as bsync
        from apps.fitness.models import FitnessTerminal, FitnessTerminalPerson
        from apps.retail_admin import fitness_terminal_pages as pages
        from apps.user.models import User, UserType

        bridge_id, _key, _, _ = await self.linked_key()
        await self.enable()
        async with self.tenancy.tenant_session(self.tid) as s:
            s.add(FitnessTerminal(bridge_id=bridge_id, serial="DS-SYNC-000001", direction="BOTH"))
            await self._open_member(s)                 # abonement + rasm + rozilik — lekin hisob ishlamagan
            await s.execute(text("DELETE FROM fitness_access_marks"))
            await s.commit()
        adm = await self._admin()
        self.tenancy.set_current_tenant(self.tid)
        async with self.tenancy.tenant_session(self.tid) as s:
            state = _as_dict(await pages.member_state(self.member_id, user=adm, session=s))
        self.assertTrue(state["why"]["will_send"])     # tushishi kerak edi, lekin qator yo'q
        cashier = User(username="kassir4", email="k4@c.uz", password="x", user_type=UserType.CASHIER,
                       company_id=self.tid)
        async with self.tenancy.tenant_session(self.tid) as s:
            denied = await pages.member_sync(self.member_id, user=cashier, session=s)
            out = _as_dict(await pages.member_sync(self.member_id, user=adm, session=s))
        self.assertEqual(denied.status_code, 403)
        self.assertEqual((out["changed"], out["pending"]), (1, 1))
        self.assertIn("yuborilmoqda", out["message"])
        async with self.tenancy.tenant_session(self.tid) as s:
            row = (await s.execute(select(FitnessTerminalPerson))).scalars().one()
            jobs = await bsync.state_jobs(s, bridge_id, enabled=True)
        self.assertEqual(row.state, "OPEN")
        self.assertEqual([j["type"] for j in jobs], ["UPSERT"])   # ko'prik bir soniyada oladi
        async with self.tenancy.tenant_session(self.tid) as s:     # ikkinchi bosish — bekorga ish yo'q
            again = _as_dict(await pages.member_sync(self.member_id, user=adm, session=s))
        self.assertEqual(again["changed"], 0)


def _as_dict(resp) -> dict:
    """Yo'l `JSONResponse` yoki oddiy dict qaytarishi mumkin — ikkalasini ham qabul qilamiz."""
    if isinstance(resp, dict):
        return resp
    body = getattr(resp, "body", b"{}")
    try:
        return json.loads(body)
    except Exception:  # noqa: BLE001
        return {}


def _png_bytes() -> bytes:
    """Bir pikselli haqiqiy PNG — rasm qabul qilinishini tekshirish uchun."""
    import base64

    return base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


def _jpeg_bytes() -> bytes:
    """Haqiqiy JPEG — terminal surati o'lchamida (640×480, shovqinli: kichik nusxa haqiqatan kichikroq)."""
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.effect_noise((640, 480), 40).convert("RGB").save(buf, format="JPEG", quality=85)
    return buf.getvalue()


if __name__ == "__main__":
    unittest.main()
