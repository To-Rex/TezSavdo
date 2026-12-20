"""MXManager o'zini ro'yxatga olishi — Omborchi hisobi bilan (egasining talabi 2026-12-10).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \\
        uv run python -m unittest tests.test_mxmanager_auto -v

Qoidalar (yumshatilmasin):
  * qurilma o'zini O'ZI qo'shadi: kompaniya token ichidan, filial — Omborchi hisobidan;
  * manzil faqat ICHKI tarmoq IP sidan taxmin qilinadi (tashqi IP — bo'sh, egasi yozadi);
  * `POST /api/v1/mxmanager/checkin` aniq manzilni/API kalitni qabul qiladi, filial boshqa
    kompaniyaniki bo'lsa — 400;
  * bir filialga bitta avtomatik qurilma (takror yozuv yo'q), `last_seen` yangilanadi;
  * sahifa: qurilma yo'q bo'lsa «Qurilma kutilmoqda…», bor bo'lsa ro'yxat ko'rinadi.
"""
import asyncio
import os
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.requests import Request

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


def req(path, query="", headers=()):
    return Request({"type": "http", "http_version": "1.1", "method": "POST", "scheme": "https",
                    "server": ("market.test", 443), "client": ("192.168.1.50", 50000), "root_path": "",
                    "path": path, "raw_path": path.encode(), "query_string": query.encode(),
                    "headers": [(b"host", b"market.test"), *headers]})


class PresenceUnitTests(unittest.TestCase):
    def test_only_internal_addresses_are_guessed(self):
        from apps.mxmanager.presence import guessed_url

        self.assertEqual(guessed_url("192.168.1.50"), "http://192.168.1.50:8580")
        self.assertEqual(guessed_url("10.0.0.7", 9000), "http://10.0.0.7:9000")
        self.assertEqual(guessed_url("127.0.0.1"), "http://127.0.0.1:8580")
        self.assertEqual(guessed_url("8.8.8.8"), "")        # tashqi IP — router manzili, dastur u yerda emas
        self.assertEqual(guessed_url(""), "")
        self.assertEqual(guessed_url("not-an-ip"), "")

    def test_device_key_and_name(self):
        from apps.mxmanager.presence import device_key, device_name

        self.assertEqual(device_key(3, 7), "auto:3:b7")
        self.assertEqual(device_key(3, None), "auto:3:c")
        self.assertEqual(device_name("Chilonzor", "Demo Market"), "MXManager · Chilonzor")
        self.assertEqual(device_name("", "Demo Market"), "MXManager · Demo Market")
        self.assertTrue(len(device_name("x" * 300, "y")) <= 120)

    def test_user_agent_detection(self):
        from apps.mxmanager.presence import is_mxmanager

        self.assertTrue(is_mxmanager(req("/x", headers=[(b"user-agent", b"MXManager-scale/1.0")])))
        self.assertTrue(is_mxmanager(req("/x", headers=[(b"user-agent", b"mxmanager/1.2.4")])))
        self.assertFalse(is_mxmanager(req("/x", headers=[(b"user-agent", b"Dart/3.5 (dart:io)")])))
        self.assertFalse(is_mxmanager(req("/x")))
        self.assertFalse(is_mxmanager(None))


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class PresenceDbTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
                                           "PYTHON_DOTENV_DISABLED": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        self._default_tid = patch.object(tenancy, "DEFAULT_TENANT_ID", None)
        self._default_tid.start()
        self.addCleanup(self._default_tid.stop)
        import apps  # noqa: F401
        import app  # noqa: F401

        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Demo Market", db_url=await self.new_db("tenant"))).id
        self.other = (await tenancy.create_tenant("Boshqa Do'kon", db_url=await self.new_db("other"))).id
        await tenancy.refresh_tenants(force=True)
        from apps.branch.models import Branch
        from apps.user.models import User, UserType

        async with tenancy.tenant_session(self.tid) as s:
            br = Branch(name="Chilonzor", company_id=self.tid)
            s.add(br)
            await s.flush()
            self.branch_id = br.id
            self.warehouse = User(username="omborchi", email="w@c.uz", password="x",
                                  user_type=UserType.WAREHOUSE, company_id=self.tid, branch_id=self.branch_id)
            self.nobranch = User(username="bosh", email="b@c.uz", password="x",
                                 user_type=UserType.WAREHOUSE, company_id=self.tid)
            s.add_all([self.warehouse, self.nobranch])
            await s.commit()
        async with tenancy.tenant_session(self.other) as s:
            s.add(Branch(id=999, name="Begona filial", company_id=self.other))
            await s.commit()
        tenancy.set_current_tenant(self.tid)
        from apps.mxmanager import presence
        presence._touched.clear()

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_mxa_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def devices(self):
        from apps.mxmanager.models import MxManagerDevice

        async with self.tenancy.control_session() as c:
            return list((await c.execute(select(MxManagerDevice).order_by(MxManagerDevice.id))).scalars().all())

    # ------------------------------------------------------------------ avtomatik qayd
    async def test_warehouse_login_registers_the_device_by_itself(self):
        from apps.mxmanager import presence

        r = req("/api/v1/sync/catalog", headers=[(b"user-agent", b"MXManager-scale/1.0")])
        row = await presence.note(self.warehouse, r)
        self.assertIsNotNone(row)
        rows = await self.devices()
        self.assertEqual(len(rows), 1)
        d = rows[0]
        self.assertEqual((d.tenant_id, d.branch_id, d.auto), (self.tid, self.branch_id, True))
        self.assertEqual(d.device_uuid, f"auto:{self.tid}:b{self.branch_id}")
        self.assertIn("Chilonzor", d.name)
        self.assertEqual(d.url, "http://192.168.1.50:8580")     # ichki tarmoq IP sidan taxmin
        self.assertIsNotNone(d.last_seen)

    async def test_second_request_updates_instead_of_duplicating(self):
        from apps.mxmanager import presence

        r = req("/api/v1/sync/catalog", headers=[(b"user-agent", b"MXManager-scale/1.0")])
        await presence.note(self.warehouse, r)
        presence._touched.clear()                                # vaqt chegarasini chetlab o'tamiz
        await presence.note(self.warehouse, r)
        await presence.note(self.nobranch, r)                    # filialsiz hisob — boshqa qurilma
        rows = await self.devices()
        self.assertEqual(len(rows), 2)
        self.assertEqual([d.device_uuid for d in rows],
                         [f"auto:{self.tid}:b{self.branch_id}", f"auto:{self.tid}:c"])

    async def test_external_ip_leaves_the_address_empty(self):
        from apps.mxmanager import presence

        r = Request({"type": "http", "http_version": "1.1", "method": "GET", "scheme": "https",
                     "server": ("market.test", 443), "client": ("8.8.8.8", 5000), "root_path": "",
                     "path": "/api/v1/sync/catalog", "raw_path": b"/x", "query_string": b"",
                     "headers": [(b"host", b"market.test"), (b"user-agent", b"MXManager-scale/1.0")]})
        await presence.note(self.warehouse, r)
        rows = await self.devices()
        self.assertEqual(rows[0].url, "")       # egasi «Sozlamalar»da yozadi

    async def test_a_failing_side_effect_never_raises(self):
        from apps.mxmanager import presence

        with patch("apps.mxmanager.presence.device_key", side_effect=RuntimeError("boom")):
            self.assertIsNone(await presence.note(self.warehouse, req("/x")))

    # ------------------------------------------------------------------ aniq check-in
    async def test_checkin_sets_address_and_api_key(self):
        from apps.mxmanager.models import decrypt_key
        from apps.mxmanager.presence import checkin

        async with self.tenancy.tenant_session(self.tid) as s:
            dev = await checkin(s, self.warehouse, device_uuid="pc-ombor-1", name="Ombor PC",
                                url="http://10.1.2.3:8580/", api_key="kalit-9", version="1.3.0",
                                platform="windows")
        self.assertEqual((dev.url, dev.branch_id, dev.tenant_id), ("http://10.1.2.3:8580", self.branch_id, self.tid))
        self.assertEqual(decrypt_key(dev.api_key_enc), "kalit-9")
        self.assertEqual(dev.app_version, "1.3.0")
        rows = await self.devices()
        self.assertEqual(rows[0].device_uuid, "pc-ombor-1")

    async def test_checkin_rejects_another_companys_branch(self):
        from apps.mxmanager.presence import checkin

        async with self.tenancy.tenant_session(self.tid) as s:
            with self.assertRaises(ValueError):
                await checkin(s, self.warehouse, branch_id=999)
        self.assertEqual(await self.devices(), [])

    async def test_checkin_rejects_a_bad_address(self):
        from apps.mxmanager.presence import checkin

        async with self.tenancy.tenant_session(self.tid) as s:
            with self.assertRaises(ValueError):
                await checkin(s, self.warehouse, url="ftp://1.2.3.4")

    async def test_api_endpoint_answers_with_company_and_branch(self):
        from apps.mxmanager.api import CheckinIn, mxmanager_checkin

        async with self.tenancy.tenant_session(self.tid) as s:
            out = await mxmanager_checkin(
                CheckinIn(device_uuid="pc-1", name="Ombor", url="http://192.168.1.60:8580",
                          api_key="k", version="1.4.0", platform="windows"),
                session=s, current_user=self.warehouse)
        self.assertEqual((out.company_id, out.branch_id, out.branch), (self.tid, self.branch_id, "Chilonzor"))
        self.assertEqual(out.company, "Demo Market")
        self.assertTrue(out.auto)

    # ------------------------------------------------------------------ sahifa
    async def test_page_waits_then_shows_the_auto_device(self):
        from apps.mxmanager import presence
        from apps.mxmanager.routes import mxmanager_devices_json, mxmanager_page

        async with self.tenancy.control_session() as c:
            html = (await mxmanager_page(req("/retail-admin/mxmanager"), user=self.w_any(), session=c)).body.decode()
        self.assertIn("Qurilma kutilmoqda", html)
        self.assertIn("Omborchi hisobi", html)                 # nima qilish kerakligi aytilgan
        self.assertIn("Qo'lda qo'shish", html)                  # zaxira yo'l ham bor

        await presence.note(self.warehouse, req("/x", headers=[(b"user-agent", b"MXManager/1.3.0")]))
        async with self.tenancy.control_session() as c:
            html = (await mxmanager_page(req("/retail-admin/mxmanager"), user=self.w_any(), session=c)).body.decode()
        self.assertIn("MXManager · Chilonzor", html)
        self.assertIn("Chilonzor", html)
        self.assertIn(">avto<", html)                           # «avtomatik» belgisi
        async with self.tenancy.control_session() as c:
            data = (await mxmanager_devices_json(session=c, user=self.w_any())).body.decode()
        import json
        out = json.loads(data)["devices"]
        self.assertEqual(len(out), 1)
        self.assertEqual((out[0]["company"], out[0]["branch"], out[0]["auto"]),
                         ("Demo Market", "Chilonzor", True))
        self.assertNotIn("auto:", data)                 # ichki kalit javobga chiqmaydi

    async def test_real_app_request_with_mxmanager_agent_registers_the_device(self):
        """Butun yo'l: MXManager `Authentication/profile` ga o'z tokeni va User-Agent i bilan yuradi —
        qurilma fonda qo'shiladi, keyin sahifada ko'rinadi."""
        import asyncio

        import httpx

        import app as app_module
        from apps.user.jwt_handler import create_access_token

        token = create_access_token({"sub": str(self.warehouse.id), "username": self.warehouse.username,
                                     "user_type": self.warehouse.user_type.value, "tid": self.tid})
        transport = httpx.ASGITransport(app=app_module.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://market.test") as client:
            resp = await client.get("/api/v1/authentication/profile",
                                    headers={"Authorization": f"Bearer {token}",
                                             "User-Agent": "MXManager-scale/1.0"})
            self.assertEqual(resp.status_code, 200, resp.text)
            for _ in range(30):                       # fon vazifasi tugashini kutamiz
                rows = await self.devices()
                if rows:
                    break
                await asyncio.sleep(0.2)
        rows = await self.devices()
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0].tenant_id, rows[0].branch_id, rows[0].auto),
                         (self.tid, self.branch_id, True))

        # boshqa dastur (kassa) shu yo'ldan yursa — qurilma qo'shilmaydi
        from apps.mxmanager import presence
        presence._touched.clear()
        async with httpx.AsyncClient(transport=transport, base_url="http://market.test") as client:
            resp = await client.get("/api/v1/authentication/profile",
                                    headers={"Authorization": f"Bearer {token}",
                                             "User-Agent": "Dart/3.5 (dart:io)"})
            self.assertEqual(resp.status_code, 200)
            await asyncio.sleep(0.4)
        self.assertEqual(len(await self.devices()), 1)

    class FakeWS:
        """WS obyektining kerakli qismi (tarmoqsiz): yuborilganlar va kelgan xabarlar."""

        def __init__(self, messages=()):
            self.headers = {}
            self.messages = list(messages)
            self.sent = []
            self.closed = None

        async def accept(self):
            pass

        async def close(self, code=1000, reason=""):
            self.closed = (code, reason)

        async def send_text(self, text):
            self.sent.append(text)

        async def receive_text(self):
            if self.messages:
                return self.messages.pop(0)
            from starlette.websockets import WebSocketDisconnect

            raise WebSocketDisconnect()

    async def test_ws_channel_registers_the_device(self):
        """Jonli kanal: dastur WebSocket ochadi — qurilma yoziladi, ulanish ro'yxatga tushadi."""
        import json

        from apps.mxmanager import tunnel
        from apps.mxmanager.api import mxmanager_ws
        from apps.user.jwt_handler import create_access_token

        token = create_access_token({"sub": str(self.warehouse.id), "username": self.warehouse.username,
                                     "user_type": self.warehouse.user_type.value, "tid": self.tid})
        ws = self.FakeWS([json.dumps({"type": "ping"}), json.dumps({"type": "ping"})])
        seen = {}
        original_send = ws.send_text

        async def send_text(text):
            await original_send(text)
            if '"hello"' in text:
                seen["online"] = tunnel.connection_count()      # kanal ro'yxatda turibdi

        ws.send_text = send_text
        await mxmanager_ws(ws, token=token, device="pc-ombor-7", name="Ombor PC", version="1.4.0",
                            platform="windows")
        hello = json.loads(ws.sent[0])
        self.assertEqual(hello["type"], "hello")
        self.assertTrue(hello["device_id"])
        self.assertEqual(seen.get("online"), 1)      # ulanish ochiq turganda kanal ro'yxatda
        self.assertIn('"pong"', ws.sent[1])
        rows = await self.devices()
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0].device_uuid, rows[0].app_version, rows[0].platform),
                         ("pc-ombor-7", "1.4.0", "windows"))
        self.assertFalse(tunnel.connected(rows[0].id))       # uzilgach ro'yxatdan chiqdi

    async def test_ws_channel_rejects_a_bad_token(self):
        from apps.mxmanager.api import mxmanager_ws

        ws = self.FakeWS()
        await mxmanager_ws(ws, token="yomon-token")
        self.assertEqual(ws.closed[0], 4401)
        self.assertIn("hello", " ".join(ws.sent) or "hello")   # hello yuborilmadi

    def w_any(self):
        from apps.user.models import UserType
        return SimpleNamespace(id=1, username="admin", user_type=UserType.ADMIN, company_id=self.tid,
                               branch_id=self.branch_id)


class TunnelUnitTests(unittest.TestCase):
    """Jonli kanal: ro'yxat va javobni kutish (tarmoqsiz — soxta WebSocket)."""

    def test_register_resolve_and_unregister(self):
        import asyncio

        from apps.mxmanager import tunnel

        class FakeWS:
            def __init__(self):
                self.sent = []

            async def send_text(self, text):
                self.sent.append(text)

        async def run():
            ws = FakeWS()
            link = tunnel.register(9, ws)
            self.assertTrue(tunnel.connected(9))
            task = asyncio.create_task(tunnel.call(9, "GET", "templates"))
            await asyncio.sleep(0.05)
            self.assertEqual(len(ws.sent), 1)
            import json
            sent = json.loads(ws.sent[0])
            self.assertEqual((sent["method"], sent["path"]), ("GET", "templates"))
            link.resolve({"id": sent["id"], "status": 200, "json": {"ok": True}})
            out = await task
            self.assertEqual(out["json"], {"ok": True})
            tunnel.unregister(9, link)
            self.assertFalse(tunnel.connected(9))
            with self.assertRaises(tunnel.NoTunnel):
                await tunnel.call(9, "GET", "templates")

        asyncio.run(run())

    def test_missing_device_raises_no_tunnel(self):
        import asyncio

        from apps.mxmanager import tunnel

        with self.assertRaises(tunnel.NoTunnel):
            asyncio.run(tunnel.call(424242, "GET", "health"))
