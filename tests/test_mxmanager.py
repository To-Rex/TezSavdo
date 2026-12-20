"""MX Manager sahifasi — do'kondagi etiketka/tarozi dasturini masofadan boshqarish (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_mxmanager -v

Qo'riqlanadigan qoidalar (yumshatilmasin):
  * ko'prik faqat `http`/`https` manzilga, faqat RUXSAT ETILGAN yo'llarga murojaat qiladi
    (`scale/preview` kabi ikki bo'lakli yo'l ham to'g'ri solishtiriladi);
  * API kalit shifrlangan saqlanadi, panelda ko'rinmaydi, javobga chiqmaydi;
  * o'qish — `ro` ham, yozuv (`print`, `scale/sync`) — faqat `rw`;
  * qurilmalar kompaniya bo'yicha ajratiladi (SUPERADMIN hammanisini ko'radi);
  * «Tugayotganlar» va «Kelganlar» SERVER bazasidan o'qiladi — qurilma o'chiq bo'lsa ham ishlaydi.
"""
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


def req(path, query: str = "", method: str = "GET", headers=()):
    return Request({"type": "http", "http_version": "1.1", "method": method, "scheme": "https",
                    "server": ("market.test", 443), "client": ("127.0.0.1", 0), "root_path": "",
                    "path": path, "raw_path": path.encode(), "query_string": query.encode(),
                    "headers": [(b"host", b"market.test"), *headers]})


class BridgeUnitTests(unittest.TestCase):
    """Tarmoqqa chiqmaydi — faqat qoidalar."""

    def test_url_must_be_http_or_https(self):
        from apps.mxmanager.bridge import url_problem

        self.assertIsNone(url_problem("http://192.168.1.50:8580"))
        self.assertIsNone(url_problem("https://labels.example.uz"))
        self.assertIsNone(url_problem("http://127.0.0.1:8580"))        # dastur server bilan bitta mashinada
        self.assertTrue(url_problem(""))
        self.assertTrue(url_problem("ftp://1.2.3.4"))
        self.assertTrue(url_problem("file:///etc/passwd"))
        self.assertTrue(url_problem("javascript:alert(1)"))
        self.assertTrue(url_problem("http://user:pass@1.2.3.4:8580"))  # manzildagi login/parol — rad
        self.assertTrue(url_problem("http://"))

    def test_only_listed_paths_are_reached(self):
        from apps.mxmanager import bridge

        for path in ("templates", "templates/5", "templates/5/preview", "products", "products/123",
                     "inbox", "nobarcode", "scale/status", "scale/preview", "jobs", "health", "printer"):
            self.assertTrue(bridge.path_allowed(path, "GET"), path)
        # `scale/preview` avval rad etilardi (faqat birinchi bo'lak olinardi) — bu qoidani yumshatma
        self.assertTrue(bridge.path_allowed("scale/preview", "GET"))
        for path in ("whoami", "scale/reset", "../etc/passwd", "templates/5/../../x", "settings/save"):
            self.assertFalse(bridge.path_allowed(path, "GET"), path)
        self.assertTrue(bridge.path_allowed("print", "POST"))
        self.assertTrue(bridge.path_allowed("inbox/5/print", "POST"))
        self.assertTrue(bridge.path_allowed("scale/sync", "POST"))
        self.assertTrue(bridge.path_allowed("scale/export", "POST"))
        self.assertTrue(bridge.path_allowed("jobs", "GET"))
        self.assertFalse(bridge.path_allowed("settings/save", "POST"))
        self.assertTrue(bridge.path_allowed("settings", "GET"))
        self.assertTrue(bridge.path_allowed("settings", "PUT"))
        self.assertFalse(bridge.path_allowed("settings", "POST"))
        # `/api/` prefiksi ham tushuniladi
        self.assertTrue(bridge.path_allowed("/api/templates", "GET"))
        self.assertFalse(bridge.path_allowed("/api/settings", "POST"))
        # masofaviy shablon muharriri: shriftlar (o'qish) va shablon yozuvi
        self.assertTrue(bridge.path_allowed("fonts", "GET"))
        self.assertTrue(bridge.path_allowed("profile", "GET"))
        self.assertTrue(bridge.path_allowed("variables", "GET"))
        self.assertTrue(bridge.path_allowed("settings", "GET"))
        self.assertTrue(bridge.path_allowed("settings", "PUT"))
        for method in ("POST", "PUT", "DELETE"):
            self.assertTrue(bridge.path_allowed("templates/3", method), method)

    def test_api_key_is_encrypted_and_round_trips(self):
        from apps.mxmanager.models import decrypt_key, encrypt_key

        enc = encrypt_key("sirli-kalit-123")
        self.assertTrue(enc.startswith("fernet:"))
        self.assertNotIn("sirli-kalit-123", enc)
        self.assertEqual(decrypt_key(enc), "sirli-kalit-123")
        self.assertEqual((encrypt_key(""), decrypt_key("")), ("", ""))
        self.assertEqual(decrypt_key("buzuq-matn"), "")               # eski/buzuq yozuv — kalitsiz urinish


class SectionUnitTests(unittest.TestCase):
    def test_section_and_roles(self):
        from apps.retail_admin.di import ROLE_ACCESS, SECTIONS, section_of

        self.assertEqual(section_of("/retail-admin/mxmanager"), "mxmanager")
        self.assertEqual(section_of("/retail-admin/mxmanager/api/3/templates"), "mxmanager")
        self.assertEqual(section_of("/retail-admin/mxmanager/server/3/low-stock"), "mxmanager")
        self.assertIn("mxmanager", SECTIONS)
        for role in ("SUPERADMIN", "ADMIN"):
            self.assertEqual(ROLE_ACCESS[role]["mxmanager"], "rw")
        for role in ("MANAGER", "CEO"):
            self.assertEqual(ROLE_ACCESS[role]["mxmanager"], "ro")
        self.assertEqual(ROLE_ACCESS["WAREHOUSE"]["mxmanager"], "rw")   # omborchi etiketka va AI bilan ishlaydi
        for role in ("CASHIER", "SALESMAN", "HR", "COOK"):
            self.assertNotIn("mxmanager", ROLE_ACCESS[role])


class _FakeBridge:
    """`bridge.call` o'rniga — javob navbati (tarmoqqa chiqmaydi)."""

    def __init__(self):
        self.calls = []
        self.reply = None

    async def __call__(self, device, method, path, *, body=None, params=None, raw_response=False,
                       content_type=None):
        self.calls.append((device.id, method, path, body, params))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply if self.reply is not None else {"ok": True}


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class MxManagerTests(unittest.IsolatedAsyncioTestCase):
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
        from apps.branch.models import Branch
        from apps.user.models import User, UserType

        async with tenancy.tenant_session(self.tid) as s:
            self.adm = User(username="admin", email="a@c.uz", password="x", user_type=UserType.ADMIN,
                            company_id=self.tid)
            self.man = User(username="mgr", email="m@c.uz", password="x", user_type=UserType.MANAGER,
                            company_id=self.tid)
            s.add_all([self.adm, self.man])
            await s.flush()
            br = Branch(name="Chilonzor", company_id=self.tid)
            s.add(br)
            await s.commit()
            self.branch_id = br.id
        self.root = User(id=9, username="root", email="r@c.uz", password="x", user_type=UserType.SUPERADMIN)
        tenancy.set_current_tenant(self.tid)

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_mx_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def control(self):
        return self.tenancy.control_session()

    async def make_device(self, name="Ombor", url="http://192.168.1.50:8580", tid=None, **kw):
        from apps.mxmanager.models import MxManagerDevice, encrypt_key

        async with self.tenancy.control_session() as c:
            d = MxManagerDevice(tenant_id=tid or self.tid, name=name, url=url,
                                api_key_enc=encrypt_key(kw.pop("api_key", "k-123")),
                                branch_id=kw.pop("branch_id", self.branch_id), **kw)
            c.add(d)
            await c.commit()
            return d.id

    # ------------------------------------------------------------------ sahifa va qurilmalar
    async def test_page_needs_device_and_creates_one(self):
        from apps.mxmanager.routes import mxmanager_device_save, mxmanager_page

        async with self.tenancy.control_session() as c:
            html = (await mxmanager_page(req("/retail-admin/mxmanager"), user=self.adm, session=c)).body.decode()
        self.assertIn("Qurilma kutilmoqda", html)          # avtomatik ro'yxatga olish kutilmoqda
        self.assertIn("Omborchi hisobi", html)             # nima qilish kerakligi aytilgan
        self.assertIn("Qo'lda qo'shish", html)             # zaxira yo'l — qo'lda manzil
        self.assertIn("127.0.0.1:8580", html)              # manzil qanday yozilishi aytilgan

        async with self.tenancy.control_session() as c:
            resp = await mxmanager_device_save(name="  Chilonzor ombori ", url="http://10.0.0.7:8580/",
                                               api_key="kalit-1", branch_id=str(self.branch_id), enabled="1",
                                               device_id="", session=c, user=self.adm)
        self.assertEqual(resp.status_code, 303)
        self.assertIn("/mxmanager?device=", resp.headers["location"])
        from apps.mxmanager.models import MxManagerDevice, decrypt_key

        async with self.tenancy.control_session() as c:
            row = (await c.execute(select(MxManagerDevice))).scalars().one()
        self.assertEqual((row.name, row.url, row.tenant_id, row.branch_id, row.enabled),
                         ("Chilonzor ombori", "http://10.0.0.7:8580", self.tid, self.branch_id, True))
        self.assertEqual(decrypt_key(row.api_key_enc), "kalit-1")

        # yaroqsiz manzil — yozilmaydi, xabar bilan qaytadi
        async with self.tenancy.control_session() as c:
            bad = await mxmanager_device_save(name="X", url="ftp://1.2.3.4", api_key="", branch_id="",
                                              enabled="1", device_id="", session=c, user=self.adm)
        self.assertEqual(bad.status_code, 303)
        self.assertIn("err=", bad.headers["location"])
        async with self.tenancy.control_session() as c:
            self.assertEqual(len((await c.execute(select(MxManagerDevice))).scalars().all()), 1)

    async def test_edit_keeps_key_delete_removes_row(self):
        from apps.mxmanager.models import MxManagerDevice, decrypt_key
        from apps.mxmanager.routes import mxmanager_device_delete, mxmanager_device_save

        did = await self.make_device(api_key="eski-kalit")
        async with self.tenancy.control_session() as c:
            await mxmanager_device_save(name="Yangi nom", url="http://10.0.0.9:8580", api_key="",
                                        branch_id="", enabled="0", device_id=str(did), session=c, user=self.adm)
        async with self.tenancy.control_session() as c:
            row = await c.get(MxManagerDevice, did)
            self.assertEqual((row.name, row.url, row.enabled, row.branch_id), ("Yangi nom", "http://10.0.0.9:8580", False, None))
            self.assertEqual(decrypt_key(row.api_key_enc), "eski-kalit")     # bo'sh kalit — eskisi qoladi
        async with self.tenancy.control_session() as c:
            await mxmanager_device_save(name="Yangi nom", url="http://10.0.0.9:8580", api_key="yangi",
                                        branch_id="", enabled="1", device_id=str(did), session=c, user=self.adm)
        async with self.tenancy.control_session() as c:
            self.assertEqual(decrypt_key((await c.get(MxManagerDevice, did)).api_key_enc), "yangi")
            await mxmanager_device_delete(device_id=did, session=c, user=self.adm)
            self.assertIsNone(await c.get(MxManagerDevice, did))

    async def test_address_is_required_to_add_but_not_to_rename(self):
        from apps.mxmanager.models import MxManagerDevice
        from apps.mxmanager.routes import mxmanager_device_save

        did = await self.make_device()          # manzilli qurilma
        async with self.tenancy.control_session() as c:
            added = await mxmanager_device_save(name="Manzilsiz", url="", api_key="", branch_id="",
                                                enabled="1", device_id="", session=c, user=self.adm)
        self.assertIn("err=", added.headers["location"])            # yangi qurilmaga manzil majburiy
        async with self.tenancy.control_session() as c:
            self.assertEqual(len((await c.execute(select(MxManagerDevice))).scalars().all()), 1)

        # tahrirlashda bo'sh manzil — eskisi qoladi (avtomatik qurilmada manzil hali noma'lum bo'ladi)
        async with self.tenancy.control_session() as c:
            row = await c.get(MxManagerDevice, did)
            row.url = ""
            await c.commit()
        async with self.tenancy.control_session() as c:
            await mxmanager_device_save(name="Yangi nom", url="", api_key="", branch_id="",
                                        enabled="1", device_id=str(did), session=c, user=self.adm)
        async with self.tenancy.control_session() as c:
            row = await c.get(MxManagerDevice, did)
            self.assertEqual((row.name, row.url), ("Yangi nom", ""))

    async def test_devices_are_scoped_by_company(self):
        from apps.mxmanager.routes import mxmanager_page

        mine = await self.make_device("Mening", tid=self.tid)
        theirs = await self.make_device("Begona", tid=self.other)
        async with self.tenancy.control_session() as c:
            html = (await mxmanager_page(req("/retail-admin/mxmanager"), user=self.adm, session=c)).body.decode()
        self.assertIn("Mening", html)
        self.assertNotIn("Begona", html)
        # SUPERADMIN — hamma kompaniya (tanlangan qurilma bo'lmasa birinchisi)
        async with self.tenancy.control_session() as c:
            root_html = (await mxmanager_page(req("/retail-admin/mxmanager"), device=str(theirs),
                                              user=self.root, session=c)).body.decode()
        self.assertIn("Begona", root_html)
        self.assertIn("Mening", root_html)
        import json, re
        state = json.loads(re.search(r'id="mx-state">(.*?)</script>', root_html, re.S).group(1))
        self.assertEqual(state["device"]["id"], theirs)          # tanlangan qurilma
        self.assertTrue(state["writable"])
        self.assertNotIn("k-123", root_html)                     # API kalit sahifaga chiqmaydi

    async def test_readonly_role_cannot_write_through_the_bridge(self):
        from fastapi.responses import JSONResponse
        from apps.mxmanager.routes import mxmanager_api_get, mxmanager_api_post, mxmanager_device_save

        did = await self.make_device()
        fake = _FakeBridge()
        fake.reply = {"ok": True, "templates": []}
        with patch("apps.mxmanager.bridge.call", fake):
            async with self.tenancy.control_session() as c:
                ok = await mxmanager_api_get(device_id=did, path="templates", request=req("/x"), control=c,
                                             user=self.man)
            self.assertEqual(ok.status_code, 200)                        # MANAGER o'qiydi
            async with self.tenancy.control_session() as c:
                denied = await mxmanager_api_post(device_id=did, path="print", request=req("/x"), control=c,
                                                  user=self.man)
            self.assertEqual(denied.status_code, 403)
        self.assertEqual(fake.calls[-1][1:3], ("GET", "templates"))      # yozuv ko'prikka umuman bormadi
        # qurilma qo'shish ham faqat yozuvchiga
        async with self.tenancy.control_session() as c:
            resp = await mxmanager_device_save(name="Y", url="http://10.1.1.1:8580", api_key="", branch_id="",
                                               enabled="1", device_id="", session=c, user=self.man)
        self.assertIn("err=", resp.headers["location"])

    async def test_proxy_prefers_the_live_channel(self):
        """Dastur serverga chiqib ulangan bo'lsa — panel shu kanaldan yuradi (manzil kerak emas)."""
        import base64

        from apps.mxmanager.routes import mxmanager_api_get

        did = await self.make_device(url="")                 # manzilsiz: HTTP yo'li ishlamaydi
        seen = {}

        async def fake_call(device_id, method, path, **kw):
            seen["called"] = (device_id, method, path)
            return {"status": 200, "json": {"ok": True, "path": path}}

        with patch("apps.mxmanager.tunnel.call", fake_call):
            async with self.tenancy.control_session() as c:
                resp = await mxmanager_api_get(device_id=did, path="templates", request=req("/x"),
                                               control=c, user=self.adm)
        self.assertEqual(resp.status_code, 200)
        self.assertIn('"ok":true', resp.body.decode().replace(" ", ""))
        self.assertEqual(seen["called"][1:], ("GET", "templates"))

        # preview — baytlar kanaldan base64 bo'lib keladi
        async def fake_raw(device_id, method, path, **kw):
            return {"status": 200, "raw_b64": base64.b64encode(b"PNGDATA").decode(),
                    "content_type": "image/png"}

        with patch("apps.mxmanager.tunnel.call", fake_raw):
            async with self.tenancy.control_session() as c:
                img = await mxmanager_api_get(device_id=did, path="templates/1/preview", request=req("/x"),
                                              control=c, user=self.adm)
        self.assertEqual((img.status_code, img.body, img.media_type), (200, b"PNGDATA", "image/png"))

    async def test_post_preview_returns_the_png_through_the_live_channel(self):
        """POST `templates/{id}/preview` — sample ma'lumot bilan: javob PNG bo'lib qaytadi."""
        import base64

        from apps.mxmanager.routes import mxmanager_api_post

        did = await self.make_device(url="")
        seen = {}

        async def fake_call(device_id, method, path, **kw):
            seen["call"] = (method, path, kw.get("body"))
            return {"status": 200, "raw_b64": base64.b64encode(b"PNG-POST").decode(),
                    "content_type": "image/png"}

        r = req("/x", method="POST")

        async def fake_json():
            return {"data": {"price": "12 000"}, "scale": 2.5}

        r.json = fake_json
        with patch("apps.mxmanager.tunnel.call", fake_call):
            async with self.tenancy.control_session() as c:
                resp = await mxmanager_api_post(device_id=did, path="templates/3/preview", request=r,
                                                control=c, user=self.adm)
        self.assertEqual((resp.status_code, resp.body, resp.media_type), (200, b"PNG-POST", "image/png"))
        self.assertEqual(seen["call"], ("POST", "templates/3/preview", {"data": {"price": "12 000"}, "scale": 2.5}))

    async def test_template_write_keeps_the_body_on_the_live_channel(self):
        """Muharrirdan saqlash: tana o'zgarishsiz dasturga boradi (POST yangi, PUT mavjud)."""
        from apps.mxmanager.routes import mxmanager_api_post

        did = await self.make_device(url="")
        seen = []

        async def fake_call(device_id, method, path, **kw):
            seen.append((method, path, kw.get("body")))
            return {"status": 200, "json": {"ok": True, "template": {"id": "abc", "name": "Yangi"}}}

        tpl = {"name": "Yangi", "width_mm": 58, "height_mm": 40, "elements": [
            {"type": "text", "x": 1, "y": 2, "w": 30, "h": 5, "props": {"text": "{{name}}"}}]}
        for method, path in (("POST", "templates"), ("PUT", "templates/abc")):
            r = req("/x", method="POST", headers=[(b"x-method", method.encode())])

            async def fake_json(payload=tpl):
                return payload

            r.json = fake_json
            with patch("apps.mxmanager.tunnel.call", fake_call):
                async with self.tenancy.control_session() as c:
                    resp = await mxmanager_api_post(device_id=did, path=path, request=r,
                                                    control=c, user=self.adm)
            self.assertEqual(resp.status_code, 200)
        self.assertEqual([(m, p) for m, p, _ in seen], [("POST", "templates"), ("PUT", "templates/abc")])
        self.assertEqual(seen[0][2], tpl)

    async def test_bridge_errors_are_human_and_filtered(self):
        from apps.mxmanager import bridge
        from apps.mxmanager.routes import mxmanager_api_get, mxmanager_api_post

        did = await self.make_device()
        # ruxsat ro'yxatidan tashqari yo'l — `bridge.call` o'zi rad etadi (tarmoqqa chiqmaydi)
        with patch("apps.mxmanager.bridge.call", _FakeBridge()):
            async with self.tenancy.control_session() as c:
                raw = await mxmanager_api_get(device_id=did, path="templates/5/preview", request=req("/x"),
                                              control=c, user=self.adm)
        self.assertEqual(raw.status_code, 200)      # preview — ruxsat etilgan (baytlar)

        # dastur javob bermadi — odam tilidagi xato, HTTP 502
        fake = _FakeBridge()
        fake.reply = bridge.BridgeError("«Ombor» bilan bog'lanib bo'lmadi", 502)
        with patch("apps.mxmanager.bridge.call", fake):
            async with self.tenancy.control_session() as c:
                dead = await mxmanager_api_get(device_id=did, path="templates", request=req("/x"), control=c,
                                               user=self.adm)
        self.assertEqual(dead.status_code, 502)
        self.assertIn("bog'lanib bo'lmadi", dead.body.decode())

        # notanish qurilma — 404
        async with self.tenancy.control_session() as c:
            self.assertEqual((await mxmanager_api_get(device_id=9999, path="templates", request=req("/x"),
                                                      control=c, user=self.adm)).status_code, 404)

        # yozuv usuli sarlavhadan (`X-Method`) — DELETE ham o'tadi
        fake2 = _FakeBridge()
        with patch("apps.mxmanager.bridge.call", fake2):
            r = req("/x", method="POST", headers=[(b"x-method", b"DELETE")])
            async with self.tenancy.control_session() as c:
                await mxmanager_api_post(device_id=did, path="templates/7", request=r, control=c, user=self.adm)
        self.assertEqual(fake2.calls[-1][1:3], ("DELETE", "templates/7"))

    async def test_bridge_call_refuses_unlisted_path_without_network(self):
        """`bridge.call` o'zi tekshiradi — panel route'idan chetlab ham begona yo'lga chiqib bo'lmaydi."""
        from apps.mxmanager import bridge
        from apps.mxmanager.models import MxManagerDevice

        did = await self.make_device()
        async with self.tenancy.control_session() as c:
            row = await c.get(MxManagerDevice, did)
            with self.assertRaises(bridge.BridgeError) as caught:
                await bridge.call(row, "GET", "settings/save")
            self.assertEqual(caught.exception.status, 400)
            with self.assertRaises(bridge.BridgeError):
                await bridge.call(row, "POST", "templates/7/../../settings")
            # o'chirilgan qurilma — umuman murojaat qilmaydi
            row.enabled = False
            with self.assertRaises(bridge.BridgeError) as off:
                await bridge.call(row, "GET", "templates")
            self.assertEqual(off.exception.status, 409)

    async def test_health_remembers_last_state(self):
        from apps.mxmanager.models import MxManagerDevice
        from apps.mxmanager.routes import mxmanager_test

        did = await self.make_device()
        fake = _FakeBridge()
        fake.reply = {"ok": True, "version": "1.2.3"}
        with patch("apps.mxmanager.bridge.call", fake):
            async with self.tenancy.control_session() as c:
                out = await mxmanager_test(device_id=did, session=c, user=self.adm)
        self.assertEqual(out.status_code, 200)
        async with self.tenancy.control_session() as c:
            row = await c.get(MxManagerDevice, did)
            self.assertIsNotNone(row.last_ok_at)
            self.assertEqual(row.last_error, "")
        fake.reply = __import__("apps.mxmanager.bridge", fromlist=["x"]).BridgeError("javob bermadi", 502)
        with patch("apps.mxmanager.bridge.call", fake):
            async with self.tenancy.control_session() as c:
                await mxmanager_test(device_id=did, session=c, user=self.adm)
        async with self.tenancy.control_session() as c:
            self.assertEqual((await c.get(MxManagerDevice, did)).last_error, "javob bermadi")

    # ------------------------------------------------------------------ server manbalari
    async def test_low_stock_comes_from_the_server_not_the_device(self):
        from apps.mxmanager.routes import mxmanager_low_stock
        from apps.product.models import Product
        from apps.warehouse.models import Stock, Warehouse
        from decimal import Decimal

        did = await self.make_device()
        async with self.tenancy.tenant_session(self.tid) as s:
            wh = Warehouse(name="Asosiy", branch_id=self.branch_id, company_id=self.tid, is_main=True)
            s.add(wh)
            await s.flush()
            low = Product(name="Kam qolgan", unit="dona", company_id=self.tid, min_stock=Decimal("5"))
            full = Product(name="Yetarli", unit="dona", company_id=self.tid, min_stock=Decimal("5"))
            s.add_all([low, full])
            await s.flush()
            s.add_all([Stock(product_id=low.id, warehouse_id=wh.id, quantity=Decimal("2")),
                       Stock(product_id=full.id, warehouse_id=wh.id, quantity=Decimal("90"))])
            await s.commit()
        with patch("apps.mxmanager.bridge.call", _FakeBridge()):        # qurilma umuman chaqirilmaydi
            async with self.tenancy.control_session() as c:
                resp = await mxmanager_low_stock(device_id=did, scope="low", q="", control=c, user=self.adm)
        data = __import__("json").loads(resp.body)
        self.assertEqual(data["branch"], "Chilonzor")
        self.assertEqual(data["counts"]["low"], 1)
        self.assertEqual([i["name"] for i in data["items"]], ["Kam qolgan"])
        self.assertEqual(data["items"][0]["quantity"], 2.0)

    async def test_low_stock_says_which_branch_is_missing(self):
        from apps.mxmanager.routes import mxmanager_low_stock

        did = await self.make_device(branch_id=None)
        boss = SimpleNamespace(id=1, username="boss", user_type=self.adm.user_type, company_id=self.tid,
                               branch_id=None)
        async with self.tenancy.control_session() as c:
            resp = await mxmanager_low_stock(device_id=did, scope="low", q="", control=c, user=boss)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("filial", __import__("json").loads(resp.body)["error"].lower())

    async def test_template_ai_only_returns_a_clean_template(self):
        """AI faqat shablon JSON qaytaradi: turlar/to‘laroq tekshiriladi, rasm saqlanadi, saqlash qo‘lda."""
        import json

        from apps.ai_chat import providers
        from apps.mxmanager.routes import mxmanager_template_ai

        did = await self.make_device()
        current = {"id": "tpl1", "name": "Eski", "width_mm": 58, "height_mm": 40, "kind": "label",
                   "elements": [{"type": "image", "id": "img1", "x": 1, "y": 1, "w": 10, "h": 10,
                                 "props": {"data_base64": "AAAA", "path": "/x.png"}}]}
        proposal = {"name": "Yangi", "elements": [
            {"type": "text", "id": "t1", "x": 2, "y": 2, "w": 40, "h": 6,
             "props": {"text": "{{tiers_text}}", "tier_sep": "+", "tier_currency": "so‘m"}},
            {"type": "image", "id": "img1", "x": 1, "y": 1, "w": 10, "h": 10, "props": {}},
            {"type": "image", "id": "img2", "x": 20, "y": 1, "w": 10, "h": 10,
             "props": {"path": "/etc/passwd", "data_base64": "ZZZ"}},
            {"type": "bogus", "id": "bad"}]}
        r = req("/x", method="POST")

        async def fake_json():
            return {"device_id": did, "message": "etiketka yarat", "template": current,
                    "history": [{"role": "user", "content": "tiers belgisini + qil"},
                                {"role": "assistant", "content": "Tushundim"}]}

        r.json = fake_json
        seen = {}
        cfg = providers.ProviderConfig(kind="deploy", api_key="x", model="m")
        done = providers.Completion(text="", model="m", tool_calls=[
            providers.ToolCall(id="1", name="set_template", args={"template": proposal, "summary": "Tayyor"})])

        async def fake_pick(*a, **k):
            return cfg

        async def fake_complete(*a, **k):
            seen["system"] = k.get("system") if "system" in k else (a[1] if len(a) > 1 else "")
            seen["messages"] = k.get("messages") if "messages" in k else (a[2] if len(a) > 2 else [])
            return done

        async def no_limit(*a, **k):
            return None

        async def no_record(*a, **k):
            return None

        with patch("apps.retail_admin.ai_chat_pages.pick", fake_pick), \
                patch("apps.ai_chat.providers.complete", fake_complete), \
                patch("apps.ai_chat.usage.check", no_limit), \
                patch("apps.ai_chat.usage.record", no_record):
            async with self.tenancy.control_session() as c, self.tenancy.tenant_session(self.tid) as s:
                resp = await mxmanager_template_ai(request=r, control=c, session=s, user=self.adm)
        data = json.loads(resp.body)
        self.assertTrue(data["ok"])
        tpl = data["template"]
        self.assertEqual(tpl["id"], "tpl1")
        self.assertEqual([e["type"] for e in tpl["elements"]], ["text", "image", "image"])
        self.assertEqual(tpl["elements"][0]["props"]["tier_sep"], "+")      # tiers belgisi saqlanadi
        self.assertEqual(tpl["elements"][0]["props"]["tier_currency"], "so‘m")
        self.assertEqual(tpl["elements"][1]["props"]["data_base64"], "AAAA")
        self.assertEqual(tpl["elements"][1]["props"]["path"], "/x.png")
        # AI o‘zi rasm yo‘li yoki base64 qo‘sha olmaydi — faqat eski id li rasm saqlanadi
        self.assertNotIn("path", tpl["elements"][2]["props"])
        self.assertNotIn("data_base64", tpl["elements"][2]["props"])
        # AI bilim xaritasi: tiers kalitlari va qoidasi, tarix ham provayderga boradi
        self.assertIn("tiers_text", seen["system"])
        self.assertIn("tier_sep", seen["system"])
        self.assertIn("Bitta savol", seen["system"])
        self.assertEqual(seen["messages"][0]["content"], "tiers belgisini + qil")
        self.assertEqual(seen["messages"][-1]["content"], "etiketka yarat")
        # provayder yo‘q — aniq kod
        async def no_pick(*a, **k):
            return None

        with patch("apps.retail_admin.ai_chat_pages.pick", no_pick):
            async with self.tenancy.control_session() as c, self.tenancy.tenant_session(self.tid) as s:
                bad = await mxmanager_template_ai(request=r, control=c, session=s, user=self.adm)
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(json.loads(bad.body)["code"], "AI_NOT_CONFIGURED")

    async def test_template_ai_retries_when_a_clear_order_gets_only_a_question(self):
        """Aniq buyruqqa AI faqat savol qaytarsa — bir marta majburan bajarishga uriniladi (tarix bilan)."""
        import json

        from apps.ai_chat import providers
        from apps.mxmanager.routes import mxmanager_template_ai

        did = await self.make_device()
        current = {"id": "tpl2", "name": "Narx", "width_mm": 58, "height_mm": 40, "kind": "label", "elements": []}
        proposal = {"id": "tpl2", "name": "Narx", "width_mm": 58, "height_mm": 40, "kind": "label", "elements": [
            {"type": "text", "id": "n1", "x": 2, "y": 2, "w": 54, "h": 8,
             "props": {"text": "{{name}}", "font_size": 14}}]}
        r = req("/x", method="POST")

        async def fake_json():
            return {"device_id": did, "message": "Narxni kattaroq qil", "template": current,
                    "history": [{"role": "user", "content": "tiers belgisini + qil"},
                                {"role": "assistant", "content": "Bajarildi"}]}

        r.json = fake_json
        cfg = providers.ProviderConfig(kind="deploy", api_key="x", model="m")
        calls = {"n": 0, "last_messages": []}

        async def fake_pick(*a, **k):
            return cfg

        async def fake_complete(*a, **k):
            calls["n"] += 1
            calls["last_messages"] = a[2] if len(a) > 2 else k.get("messages") or []
            if calls["n"] == 1:
                return providers.Completion(text="Nimani o‘zgartiraymi? Narxni kattalashtiraymi?", model="m", tool_calls=[])
            return providers.Completion(text="", model="m", tool_calls=[
                providers.ToolCall(id="2", name="set_template", args={"template": proposal, "summary": "Kattalashtirildi"})])

        async def no_limit(*a, **k):
            return None

        async def no_record(*a, **k):
            return None

        with patch("apps.retail_admin.ai_chat_pages.pick", fake_pick), \
                patch("apps.ai_chat.providers.complete", fake_complete), \
                patch("apps.ai_chat.usage.check", no_limit), \
                patch("apps.ai_chat.usage.record", no_record):
            async with self.tenancy.control_session() as c, self.tenancy.tenant_session(self.tid) as s:
                resp = await mxmanager_template_ai(request=r, control=c, session=s, user=self.adm)
        data = json.loads(resp.body)
        self.assertTrue(data["ok"])
        self.assertEqual(data["template"]["elements"][0]["id"], "n1")
        self.assertEqual(calls["n"], 2)                         # birinchi javob savol edi — qayta urinildi
        self.assertIn("set_template", calls["last_messages"][-1]["content"])

    async def test_template_ai_falls_back_to_json_text_when_tools_are_ignored(self):
        """Vosita chaqiruvini qo‘llamaydigan model ham ishlaydi: uchinchi urinishda faqat JSON so‘raladi."""
        import copy
        import json

        from apps.ai_chat import providers
        from apps.mxmanager.routes import mxmanager_template_ai

        did = await self.make_device()
        current = {"id": "tpl3", "name": "Eski", "width_mm": 58, "height_mm": 40, "kind": "label", "elements": []}
        proposal = copy.deepcopy(current)
        proposal["elements"] = [{"type": "text", "id": "j1", "x": 2, "y": 2, "w": 40, "h": 8,
                                 "props": {"text": "Yangi nom", "font_size": 12}}]
        r = req("/x", method="POST")

        async def fake_json():
            return {"device_id": did, "message": "Narxni kattaroq qil", "template": current}

        r.json = fake_json
        cfg = providers.ProviderConfig(kind="deploy", api_key="x", model="m")
        calls = []

        async def fake_pick(*a, **k):
            return cfg

        async def fake_complete(*a, **k):
            calls.append(1)
            if len(calls) < 3:
                return providers.Completion(text="Nimani o‘zgartiraymi?", model="m", tool_calls=[])
            body = json.dumps({"template": proposal, "summary": "Tayyor"}, ensure_ascii=False)
            return providers.Completion(text="```json\n" + body + "\n```", model="m", tool_calls=[])

        async def no_limit(*a, **k):
            return None

        async def no_record(*a, **k):
            return None

        with patch("apps.retail_admin.ai_chat_pages.pick", fake_pick), \
                patch("apps.ai_chat.providers.complete", fake_complete), \
                patch("apps.ai_chat.usage.check", no_limit), \
                patch("apps.ai_chat.usage.record", no_record):
            async with self.tenancy.control_session() as c, self.tenancy.tenant_session(self.tid) as s:
                resp = await mxmanager_template_ai(request=r, control=c, session=s, user=self.adm)
        data = json.loads(resp.body)
        self.assertTrue(data["ok"])
        self.assertEqual(data["template"]["elements"][0]["props"]["text"], "Yangi nom")
        self.assertEqual(len(calls), 3)          # vosita → undash → faqat JSON

    async def test_template_ai_reports_when_nothing_visibly_changed(self):
        """AI shablonni o‘zgartirmay qaytarsa — bo‘sh taklif emas, aniq ogohlantirish (template: null)."""
        import copy
        import json

        from apps.ai_chat import providers
        from apps.mxmanager.routes import mxmanager_template_ai

        did = await self.make_device()
        current = {"id": "tpl4", "name": "Narx", "width_mm": 58, "height_mm": 40, "kind": "label",
                   "elements": [{"type": "text", "id": "a1", "x": 2, "y": 2, "w": 40, "h": 8,
                                 "props": {"text": "Nom"}}]}
        r = req("/x", method="POST")

        async def fake_json():
            return {"device_id": did, "message": "Narxni kattaroq qil", "template": current}

        r.json = fake_json
        cfg = providers.ProviderConfig(kind="deploy", api_key="x", model="m")
        calls = {"n": 0}

        async def fake_pick(*a, **k):
            return cfg

        async def fake_complete(*a, **k):
            calls["n"] += 1
            return providers.Completion(text="", model="m", tool_calls=[
                providers.ToolCall(id="z", name="set_template",
                                   args={"template": copy.deepcopy(current), "summary": "O‘zgarmadi"})])

        async def no_limit(*a, **k):
            return None

        async def no_record(*a, **k):
            return None

        with patch("apps.retail_admin.ai_chat_pages.pick", fake_pick), \
                patch("apps.ai_chat.providers.complete", fake_complete), \
                patch("apps.ai_chat.usage.check", no_limit), \
                patch("apps.ai_chat.usage.record", no_record):
            async with self.tenancy.control_session() as c, self.tenancy.tenant_session(self.tid) as s:
                resp = await mxmanager_template_ai(request=r, control=c, session=s, user=self.adm)
        data = json.loads(resp.body)
        self.assertTrue(data["ok"])
        self.assertTrue(data["unchanged"])
        self.assertIsNone(data["template"])
        self.assertIn("ko‘rinadigan o‘zgarish yo‘q", data["reply"])
        self.assertEqual(calls["n"], 2)          # bitta qayta urinish

    async def test_expiring_and_reports_come_from_the_server(self):
        """«Yaroqlilik» va «Hisobotlar» — server bazasidan (qurilma o'chiq bo'lsa ham)."""
        import json
        from datetime import date, timedelta

        from apps.mxmanager.routes import mxmanager_expiring, mxmanager_report
        from apps.product.models import Product, ProductExpiry

        did = await self.make_device()
        async with self.tenancy.tenant_session(self.tid) as s:
            p = Product(name="Qatiq", external_id="EXP-1", company_id=self.tid, unit="dona")
            s.add(p)
            await s.flush()
            s.add(ProductExpiry(product_id=p.id, branch_id=self.branch_id,
                                end_date=date.today() - timedelta(days=2)))
            await s.commit()
        async with self.tenancy.control_session() as c:
            data = json.loads((await mxmanager_expiring(device_id=did, scope="expired", days=7, q="",
                                                        control=c, user=self.adm)).body)
            report = json.loads((await mxmanager_report(device_id=did, kind="overview", from_="", to="",
                                                        mode="", q="", limit=50, offset=0, group="weekday",
                                                        product_id=None, days=30, threshold_days=7,
                                                        horizon_days=7, history_days=56, safety_pct=15,
                                                        control=c, user=self.adm)).body)
        self.assertEqual(data["counts"]["expired"], 1)
        self.assertEqual([it["name"] for it in data["items"]], ["Qatiq"])
        self.assertIn("current", report)
        self.assertEqual(report["current"]["sales"], 0)
        # Excel: yaroqlilik va hisobot — bitta varaq, xlsx turi
        from apps.mxmanager.routes import mxmanager_expiring_xlsx, mxmanager_report_xlsx
        async with self.tenancy.control_session() as c:
            x1 = await mxmanager_expiring_xlsx(device_id=did, scope="expired", days=7, q="", control=c, user=self.adm)
            x2 = await mxmanager_report_xlsx(device_id=did, kind="overview", from_="", to="", mode="", q="",
                                             limit=50, offset=0, group="weekday", product_id=None, days=30,
                                             threshold_days=7, horizon_days=7, history_days=56, safety_pct=15,
                                             control=c, user=self.adm)
        self.assertEqual(x1.status_code, 200)
        self.assertIn("spreadsheet", x1.headers["content-type"])
        self.assertEqual(x2.status_code, 200)
        self.assertIn("spreadsheet", x2.headers["content-type"])

    async def test_label_requests_come_from_the_server(self):
        import json
        from apps.label_request.models import LabelRequest
        from apps.mxmanager.routes import mxmanager_label_requests

        did = await self.make_device()
        async with self.tenancy.tenant_session(self.tid) as s:
            s.add_all([
                LabelRequest(document_id="LBL-1", branch_id=self.branch_id, item_count=2,
                             items=[{"name": "Kolbasa", "quantity": 2, "unit": "dona"}], status="NEW"),
                LabelRequest(document_id="LBL-2", branch_id=self.branch_id, item_count=1, items=[], status="PRINTED"),
            ])
            await s.commit()
        async with self.tenancy.control_session() as c:
            data = json.loads((await mxmanager_label_requests(device_id=did, status_filter="NEW", control=c,
                                                              user=self.adm)).body)
        self.assertEqual(data["new_count"], 1)
        self.assertEqual([r["document_id"] for r in data["requests"]], ["LBL-1"])
        self.assertEqual(data["requests"][0]["items"][0]["name"], "Kolbasa")
        async with self.tenancy.control_session() as c:
            all_rows = json.loads((await mxmanager_label_requests(device_id=did, status_filter="ALL", control=c,
                                                                  user=self.adm)).body)
        self.assertEqual([r["document_id"] for r in all_rows["requests"]], ["LBL-2", "LBL-1"])

    async def test_landing_page_lists_devices_and_enters_one(self):
        """Sidebar → alohida tanlash sahifasi; qurilma kartasi ish maydoniga kiradi."""
        from apps.mxmanager.routes import mxmanager_page

        did = await self.make_device(name="Chilonzor ombori")
        async with self.tenancy.control_session() as c:
            html = (await mxmanager_page(req("/retail-admin/mxmanager"), device="", tab="templates",
                                         user=self.adm, session=c)).body.decode()
        for needle in ("MX Manager qurilmalari", "mx-landing", "Chilonzor ombori",
                       "Retail-admin/mxmanager?device=".lower(), "Kirish", "+ Qurilma qo‘shish"):
            self.assertIn(needle, html)
        self.assertNotIn('class="is-embed"', html)          # admin ramkasi ko'rinadi
        self.assertNotIn('id="mx-body"', html)              # dastur maydoni hali ochilmagan

    async def test_page_renders_tabs_and_device_card(self):
        from apps.mxmanager.routes import mxmanager_page

        did = await self.make_device(name="Kassa yonidagi")
        async with self.tenancy.control_session() as c:
            html = (await mxmanager_page(req("/retail-admin/mxmanager"), device=str(did), tab="lowstock",
                                         user=self.adm, session=c)).body.decode()
        for needle in ("MX Manager", "Shablonlar", "Chop etish", "Mahsulotlar", "Kelganlar",
                       "Shtrixsiz tovarlar", "Tugayotganlar", "Yaroqlilik", "Hisobotlar", "Printer",
                       "Tarozi", "Profil", "Navbat", "Sozlamalar",
                       "Kassa yonidagi", "http://192.168.1.50:8580", "mx-wrap", "mx-body",
                       "mxs-top", "mxScaleSync", "mxScaleExport", "loadJobs", "mxReportRun"):
            self.assertIn(needle, html)
        self.assertIn('class="is-embed"', html)             # admin sidebar/topbar yashirilgan
        # tanlangan tab server tomonda belgilanadi (JS ishlamasa ham bo'lim to'g'ri)
        self.assertIn('data-mx-tab="lowstock" class="on"', html)
        # API kalit sahifaga chiqmaydi
        self.assertNotIn("k-123", html)


class RemoteTemplateEditorMarkupTests(unittest.TestCase):
    """Masofaviy shablon muharriri panelga ulangan: ro'yxat + tahrirlash + JSON + preview."""

    def test_page_wires_the_remote_editor(self):
        from pathlib import Path

        root = Path(__file__).resolve().parent.parent
        html = (root / "templates/retail_admin/mxmanager.html").read_text("utf-8")
        for needle in ("/static/mxmanager/editor.css", "/static/mxmanager/editor.js",
                       "mxNewTemplate()", "mxEditTemplate(", "mxDuplicateTpl(", "mxDeleteTpl(",
                       "Tahrirlash", "window.MX_EDITOR", "mxEditorDirty", "mxEditorStatus"):
            self.assertIn(needle, html, needle)
        # bo'sh ro'yxatda ham «Yangi shablon» tugmasi bo'lsin (paneldan yaratish yo'li yopilmasin)
        self.assertGreaterEqual(html.count("+ Yangi shablon"), 2)
        # inline `onclick` ichidagi JS satr HTML atributini buzmasin (`&quot;` bilan)
        self.assertIn("function jsq(v)", html)
        self.assertIn("mxEditTemplate(' + jsq(t.id) + ')", html)
        self.assertIn("mxPrintTpl(' + jsq(t.id) + ')", html)
        self.assertIn("mxPreview(' + jsq(t.id) + ',' + jsq(t.name || t.id) + ')",
                      html)
        self.assertNotIn("onclick=\"mxPrintTpl(' + JSON.stringify", html)
        self.assertNotIn("onclick=\"mxEditTemplate(' + JSON.stringify", html)

    def test_editor_uses_the_template_api_and_live_preview(self):
        from pathlib import Path

        root = Path(__file__).resolve().parent.parent
        js = (root / "static/mxmanager/editor.js").read_text("utf-8")
        for needle in ("window.mxEditTemplate", "mxNewTemplate", "mxDeleteTpl", "mxDuplicateTpl",
                       "templates/", "method: 'POST'", "isNew ? 'POST' : 'PUT'", "tier_sep", "tier_currency",
                       "preview", "defaultProps", "newElement", "JSON", "data-paper", "PAPERS", "slot",
                       "Kalitlar (ma’lumotlar)", "renderKeys", "data-key", "insertKey",
                       "templateVariableNames", "data-sheet", "sheetAction", "price_amount",
                       "data-sheet-act", "mxe-color", "AI yordamchi", "template-ai", "sendAI",
                       "applyAI", "mxe-ai-pane", "aiFxThinking", "aiFxPreview", "mxe-ai-fx",
                       "mxe-ai-cur", "mxe-ai-mark", "unchanged", "mxe-ai-beam", "mxe-ai-grid",
                       "aiCompare", "cmpSet", "undoAI", "Avval / Keyin"):
            self.assertIn(needle, js, needle)
        css = (root / "static/mxmanager/editor.css").read_text("utf-8")
        for needle in (".mxe-grid", ".mxe-stage", ".mxe-el", ".mxe-prev", ".mxe-sec", ".mxe-row",
                       ".mxe-ai-fx", ".mxe-ai-cur", ".mxe-ai-mark", "prefers-reduced-motion",
                       ".mxe-ai-beam", ".mxe-ai-grid", ".mxe-ai-frame", ".mxe-cmp", ".mxe-cmp-range"):
            self.assertIn(needle, css, needle)
        # kanvas `sticky` — asboblar panelini surganda etiketka joyida qoladi; preview tools ichida
        self.assertIn("position:sticky;top:70px", css)
        self.assertIn('<div class="mxe-prev-wrap">', js)
        page = (root / "templates/retail_admin/mxmanager.html").read_text("utf-8")
        self.assertNotIn('mxe-host', page)
        for needle in ("Dastur sozlamalari", "mx-dsettings", "mxDSSave", "mxLoadDSSettings"):
            self.assertIn(needle, page, needle)
