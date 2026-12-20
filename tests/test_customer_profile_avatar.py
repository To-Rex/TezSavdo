"""Mijoz profil surati — mobil API, veb-kabinet va Telegram do'kon ilovasi (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \\
        uv run python -m unittest discover -s tests -p 'test_customer_profile_avatar.py' -v

Tekshiriladi: mijoz o'z suratini yuklaydi/almashtiradi/o'chiradi (320×320 WEBP, `avatars/customer/<id>.webp`),
`account.avatar_url` mobil API javoblarida; `GET /api/v1/mobile/me/avatar` token bilan; veb-kabinet
`/mijoz/profil` (cookie sessiyasi), sarlavha va bosh sahifada ko'rinadi; noto'g'ri fayl rad etiladi;
Telegram Mini App interfeysida yuklash/o'chirish elementlari saqlangan.
"""
import io
import os
import pathlib
import re
import unittest
import uuid
from unittest.mock import patch

from PIL import Image
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")
ORIGIN = "https://market.test"
MOBILE_AVATAR_RE = re.compile(r"/api/v1/mobile/me/avatar\?v=\d+")
WEB_AVATAR_RE = re.compile(r"/mijoz/profil/avatar\?v=\d+")
ROOT = pathlib.Path(__file__).resolve().parents[1]


def _img(fmt="PNG", size=(640, 480), color=(200, 30, 30)) -> bytes:
    img = Image.new("RGB", size, color)
    buf = io.BytesIO()
    img.save(buf, fmt)
    return buf.getvalue()


def _open(data: bytes):
    return Image.open(io.BytesIO(data))


class CustomerAvatarMiniAppTests(unittest.TestCase):
    """Mini App (Telegram do'kon ilovasi) — profil surati interfeysi va JS mantiqi joyida."""

    def setUp(self):
        self.js = (ROOT / "static/tgapp/shop.js").read_text("utf-8")
        self.css = (ROOT / "static/tgapp/shop.css").read_text("utf-8")

    def test_shop_app_has_avatar_upload_and_delete(self):
        for needle in ("function loadAvatar", "function paintAvatars", "function avatarMarkup",
                       "data-avatar", "p-photo", "p-photo-del", "/mobile/me/avatar",
                       "avatarMarkup(acc, 'av')", "opts.form", ".ava-big", ".ava-card"):
            self.assertIn(needle, self.js if needle != ".ava-big" and needle != ".ava-card" else self.css, needle)
        for needle in (".av.has-photo", ".ava-big.has-photo", ".ava-acts", ".vis-file"):
            self.assertIn(needle, self.css, needle)
        self.assertNotIn("radial-gradient", self.css)


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class CustomerProfileAvatarTests(unittest.IsolatedAsyncioTestCase):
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
        import app  # noqa: F401
        from apps.product import images

        self.tenancy = tenancy
        self.store = images.MemoryImageStore()
        images.use_store(self.store)
        self.addCleanup(images.use_store, None)
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases: list[str] = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Avatar Market", db_url=await self.new_db("shop"))).id
        from apps.customer.control_models import CustomerAccount, CustomerCompanyLink
        from apps.customer.models import Customer
        from apps.user.models import User, UserType
        from config.security import get_password_hash

        self.admin_password = "Parol-123"
        async with tenancy.tenant_session(self.tid) as ts:
            cust = Customer(name="Ali Valiyev", phone_number="+998901112233", company_id=self.tid)
            adm = User(username="avataradmin", email="avataradmin@test.uz", password=get_password_hash(self.admin_password),
                       user_type=UserType.ADMIN, company_id=self.tid)
            ts.add_all([cust, adm])
            await ts.flush()
            self.customer_id = cust.id
            await ts.commit()
        await tenancy.index_user(adm.username, adm.email, self.tid, adm.id)
        async with tenancy.control_session() as cs:
            acc = CustomerAccount(phone="+998901112233", name="Ali Valiyev")
            cs.add(acc)
            await cs.flush()
            cs.add(CustomerCompanyLink(account_id=acc.id, tenant_id=self.tid, customer_id=self.customer_id, status="ACTIVE"))
            await cs.commit()
            self.account_id = acc.id
            self.token = __import__("apps.customer.mobile_service", fromlist=["account_tokens"]).account_tokens(acc)["access_token"]
        await tenancy.refresh_tenants(force=True)

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag: str) -> str:
        name = f"test_cava_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    def http(self, cookies=None):
        import httpx
        import app as app_module

        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app), base_url=ORIGIN, cookies=cookies)

    def auth(self):
        return {"Authorization": "Bearer " + self.token}

    async def account_row(self):
        from apps.customer.control_models import CustomerAccount

        async with self.tenancy.control_session() as cs:
            return await cs.get(CustomerAccount, self.account_id)

    async def test_mobile_api_upload_serve_replace_reject_delete(self):
        key = f"avatars/customer/{self.account_id}.webp"
        png, jpeg = _img("PNG", (640, 480)), _img("JPEG", (300, 700), (20, 80, 160))
        async with self.http() as client:
            me = await client.get("/api/v1/mobile/me", headers=self.auth())
            self.assertEqual(me.status_code, 200, me.text)
            self.assertIsNone(me.json()["account"]["avatar_url"])
            self.assertEqual((await client.get("/api/v1/mobile/me/avatar", headers=self.auth())).status_code, 404)
            self.assertEqual((await client.get("/api/v1/mobile/me/avatar")).status_code, 401)

            r = await client.post("/api/v1/mobile/me/avatar", headers=self.auth(),
                                  files={"photo": ("me.png", png, "image/png")})
            self.assertEqual(r.status_code, 200, r.text)
            first_url = r.json()["account"]["avatar_url"]
            self.assertRegex(first_url, r"^/api/v1/mobile/me/avatar\?v=\d+$")
            self.assertIn(key, self.store.objects)
            first = self.store.objects[key]
            self.assertEqual(_open(first).format, "WEBP")
            self.assertEqual(_open(first).size, (320, 320))
            self.assertIsNotNone((await self.account_row()).avatar_updated_at)

            me = await client.get("/api/v1/mobile/me", headers=self.auth())
            self.assertEqual(me.json()["account"]["avatar_url"], first_url)
            img = await client.get("/api/v1/mobile/me/avatar", headers=self.auth())
            self.assertEqual(img.status_code, 200)
            self.assertEqual(img.headers["content-type"], "image/webp")
            self.assertEqual(img.content, first)
            cached = await client.get("/api/v1/mobile/me/avatar", headers={**self.auth(), "If-None-Match": img.headers["etag"]})
            self.assertEqual(cached.status_code, 304)

            # Almashtirish (`file` nomi ham qabul qilinadi) — yangi versiya va WEBP
            r = await client.post("/api/v1/mobile/me/avatar", headers=self.auth(),
                                  files={"file": ("new.jpg", jpeg, "image/jpeg")})
            self.assertEqual(r.status_code, 200, r.text)
            second_url = r.json()["account"]["avatar_url"]
            self.assertNotEqual(second_url, first_url)
            self.assertEqual(_open(self.store.objects[key]).size, (320, 320))
            self.assertNotEqual(self.store.objects[key], first)

            # Buzilgan/rasm bo'lmagan fayl — 400, eskisi joyida
            bad = await client.post("/api/v1/mobile/me/avatar", headers=self.auth(),
                                    files={"photo": ("x.svg", b"<svg xmlns='http://www.w3.org/2000/svg'/>", "image/svg+xml")})
            self.assertEqual(bad.status_code, 400)
            self.assertEqual((await client.get("/api/v1/mobile/me/avatar", headers=self.auth())).content, self.store.objects[key])

            # O'chirish
            r = await client.delete("/api/v1/mobile/me/avatar", headers=self.auth())
            self.assertEqual(r.status_code, 200, r.text)
            self.assertIsNone(r.json()["account"]["avatar_url"])
            self.assertNotIn(key, self.store.objects)
            self.assertIsNone((await self.account_row()).avatar_updated_at)
            self.assertEqual((await client.get("/api/v1/mobile/me/avatar", headers=self.auth())).status_code, 404)

    async def test_web_cabinet_profile_avatar_and_preserved_profile(self):
        key = f"avatars/customer/{self.account_id}.webp"
        png = _img("PNG", (500, 500), (10, 120, 60))
        cookies = {"mijoz_token": self.token}
        async with self.http(cookies=cookies) as client:
            page = await client.get("/mijoz/profil")
            self.assertEqual(page.status_code, 200, (page.headers.get("location"), dict(client.cookies), page.text[:200]))
            self.assertIn("Surat yuklash", page.text)
            self.assertIn("Profil surati", page.text)
            self.assertIn('id="pf-photo-file"', page.text)
            self.assertIn('name="name"', page.text)             # mavjud ism formasi saqlangan
            self.assertIn('id="qr-dlg"', page.text)             # QR dialogi saqlangan
            self.assertNotIn("/mijoz/profil/avatar?v=", page.text)
            self.assertEqual((await client.get("/mijoz/profil/avatar")).status_code, 404)

            r = await client.post("/mijoz/profil/avatar", files={"photo": ("me.png", png, "image/png")})
            self.assertEqual(r.status_code, 303, r.text)
            self.assertIn("msg=", r.headers["location"])
            self.assertIn("#hisob", r.headers["location"])
            self.assertIn(key, self.store.objects)
            first = self.store.objects[key]
            self.assertEqual(_open(first).size, (320, 320))

            page = await client.get("/mijoz/profil")
            urls = set(WEB_AVATAR_RE.findall(page.text))
            self.assertEqual(len(urls), 1, urls)
            first_url = urls.pop()
            self.assertIn("Suratni almashtirish", page.text)
            self.assertIn("/mijoz/profil/avatar/delete", page.text)
            self.assertIn('class="avatar has-photo"', page.text)          # sarlavhadagi avatar
            home = await client.get("/mijoz")
            self.assertEqual(home.status_code, 200)
            self.assertIn(first_url, home.text)
            self.assertIn("big-avatar has-photo", home.text)
            img = await client.get("/mijoz/profil/avatar")
            self.assertEqual(img.status_code, 200)
            self.assertEqual(img.headers["content-type"], "image/webp")
            self.assertEqual(img.content, first)

            # Ismni o'zgartirish avvalgidek ishlaydi
            r = await client.post("/mijoz/profil", data={"name": "Ali Yangi"})
            self.assertEqual(r.status_code, 303)
            self.assertIn("msg=", r.headers["location"])
            self.assertEqual((await self.account_row()).name, "Ali Yangi")

            # Noto'g'ri fayl — qaytadi xato bilan, surat qoladi
            r = await client.post("/mijoz/profil/avatar",
                                  files={"photo": ("bad.txt", b"not image", "text/plain")})
            self.assertEqual(r.status_code, 303)
            self.assertIn("err=", r.headers["location"])
            self.assertEqual(self.store.objects[key], first)

            r = await client.post("/mijoz/profil/avatar/delete")
            self.assertEqual(r.status_code, 303)
            self.assertIn("msg=", r.headers["location"])
            self.assertNotIn(key, self.store.objects)
            page = await client.get("/mijoz/profil")
            self.assertNotIn("/mijoz/profil/avatar?v=", page.text)
            self.assertIn("Surat yuklash", page.text)
            self.assertEqual((await client.get("/mijoz/profil/avatar")).status_code, 404)

    async def test_admin_customers_page_shows_avatar_inside_company_scope(self):
        png = _img("PNG", (400, 400), (150, 40, 120))
        async with self.http() as client:
            r = await client.post("/api/v1/mobile/me/avatar", headers=self.auth(),
                                  files={"photo": ("me.png", png, "image/png")})
            self.assertEqual(r.status_code, 200, r.text)
            first = self.store.objects[f"avatars/customer/{self.account_id}.webp"]

            login = await client.post("/retail-admin/login", data={"email": "avataradmin", "password": self.admin_password})
            self.assertEqual(login.status_code, 303, login.text)
            page = await client.get("/retail-admin/customers")
            self.assertEqual(page.status_code, 200, page.text[:500])
            avatar_url = f"/retail-admin/customers/avatar/{self.account_id}?v="
            self.assertIn(avatar_url, page.text)
            self.assertIn("has-photo", page.text)
            img = await client.get(f"/retail-admin/customers/avatar/{self.account_id}")
            self.assertEqual(img.status_code, 200)
            self.assertEqual(img.headers["content-type"], "image/webp")
            self.assertEqual(img.content, first)

    async def test_avatar_requires_customer_session(self):
        async with self.http() as client:
            self.assertEqual((await client.get("/mijoz/profil/avatar")).status_code, 401)
            self.assertEqual((await client.get("/api/v1/mobile/me/avatar")).status_code, 401)


if __name__ == "__main__":
    unittest.main()
