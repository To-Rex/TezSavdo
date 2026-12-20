"""Profil surati — xodim va markaziy superadmin (`/retail-admin/profile`) real PostgreSQL bilan.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \\
        uv run python -m unittest tests.test_profile_avatar -v

Tekshiriladi: xodim va markaziy superadmin surat yuklaydi (PNG/JPEG → 320×320 WEBP, ombor kaliti
`avatars/tenant/<tid>/<uid>.webp` / `avatars/control/<uid>.webp`), profil va yon menyuda ko'rinadi,
`GET /retail-admin/profile/avatar` faqat o'z suratini beradi (ETag/304), almashtirish versiyani
yangilaydi, buzilgan fayl rad etiladi va eskisi qoladi, o'chirish → 404 va bosh harflarga qaytish.
"""
import io
import os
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
AVATAR_RE = re.compile(r"/retail-admin/profile/avatar\?v=\d+")


def _img(fmt="PNG", size=(640, 480), color=(200, 30, 30)) -> bytes:
    img = Image.new("RGB", size, color)
    buf = io.BytesIO()
    img.save(buf, fmt)
    return buf.getvalue()


def _open(data: bytes):
    return Image.open(io.BytesIO(data))


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class ProfileAvatarTests(unittest.IsolatedAsyncioTestCase):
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

        default = patch.object(tenancy, "DEFAULT_TENANT_ID", None)
        default.start()
        self.addCleanup(default.stop)
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases: list[str] = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Lola Market", db_url=await self.new_db("shop"))).id

        from apps.user.models import User, UserType
        from config.security import get_password_hash

        self.password = "Parol-123"
        hashed = get_password_hash(self.password)
        async with tenancy.control_session() as cs:
            boss = tenancy.ControlUser(username="boss", email="boss@mx.uz", password=hashed, first_name="Bosh",
                                       last_name="Admin", user_status="ACTIVE")
            cs.add(boss)
            await cs.commit()
            self.boss_id = boss.id
        async with tenancy.tenant_session(self.tid) as ts:
            self.users = {}
            for login, role, first in (("shopadmin", UserType.ADMIN, "Ali"), ("kassir", UserType.CASHIER, "Vali")):
                u = User(username=login, email=f"{login}@lola.uz", password=hashed, user_type=role, first_name=first,
                         company_id=self.tid)
                ts.add(u)
                await ts.flush()
                self.users[login] = u.id
            await ts.commit()
        for login, uid in self.users.items():
            await tenancy.index_user(login, f"{login}@lola.uz", self.tid, uid)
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
        name = f"test_avatar_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    def http(self):
        import httpx
        import app as app_module

        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app), base_url=ORIGIN)

    async def password_login(self, client, login):
        r = await client.post("/retail-admin/login", data={"email": login, "password": self.password})
        self.assertEqual(r.status_code, 303, r.text)
        self.assertIn("retail_admin_token", client.cookies)
        return r.headers["location"]

    async def upload(self, client, data: bytes, filename="me.png", mime="image/png"):
        return await client.post("/retail-admin/profile/avatar", files={"photo": (filename, data, mime)})

    async def test_tenant_staff_upload_serve_replace_reject_delete(self):
        png, jpeg = _img("PNG", (640, 480)), _img("JPEG", (300, 700), (20, 80, 160))
        key = f"avatars/tenant/{self.tid}/{self.users['shopadmin']}.webp"
        async with self.http() as client:
            await self.password_login(client, "shopadmin")
            page = await client.get("/retail-admin/profile")
            self.assertEqual(page.status_code, 200, page.text[:400])
            self.assertIn("Surat yuklash", page.text)
            self.assertNotIn("/retail-admin/profile/avatar?v=", page.text)

            # Yuklash — 320×320 WEBP omborga, bazada versiya belgisi
            r = await self.upload(client, png)
            self.assertEqual(r.status_code, 303, r.text)
            self.assertIn("/retail-admin/profile", r.headers["location"])
            self.assertIn("msg=", r.headers["location"])
            self.assertIn(key, self.store.objects)
            first = self.store.objects[key]
            self.assertEqual(_open(first).format, "WEBP")
            self.assertEqual(_open(first).size, (320, 320))
            async with self.tenancy.tenant_session(self.tid) as ts:
                row = (await ts.execute(select(self._user_model()).where(
                    self._user_model().id == self.users["shopadmin"]))).scalar_one()
                self.assertIsNotNone(row.avatar_updated_at)

            # Profil va yon menyu darhol yangi manzilni ko'rsatadi (sessiya keshi tazalandi)
            page = await client.get("/retail-admin/profile")
            urls = set(AVATAR_RE.findall(page.text))
            self.assertEqual(len(urls), 1, urls)
            first_url = urls.pop()
            self.assertIn("Suratni almashtirish", page.text)
            self.assertIn("/retail-admin/profile/avatar/delete", page.text)
            self.assertIn(f'src="{first_url}"', page.text)
            self.assertIn('class="avatar has-photo"', page.text)       # yon menyu / yuqori panel

            # Faqat o'z surati — WEBP, ETag, 304
            img = await client.get("/retail-admin/profile/avatar")
            self.assertEqual(img.status_code, 200)
            self.assertEqual(img.headers["content-type"], "image/webp")
            self.assertEqual(img.content, first)
            self.assertEqual(img.headers.get("x-content-type-options"), "nosniff")
            cached = await client.get("/retail-admin/profile/avatar", headers={"If-None-Match": img.headers["etag"]})
            self.assertEqual(cached.status_code, 304)

            # «Xodimlar» ro'yxatida ham surat ko'rinadi (karta va jadval), rasm shu kompaniya doirasida
            users_page = await client.get("/retail-admin/users")
            self.assertEqual(users_page.status_code, 200, users_page.text[:400])
            user_avatar_url = f"/retail-admin/users/{self.users['shopadmin']}/avatar?v="
            self.assertIn(user_avatar_url, users_page.text)
            self.assertIn("us-ava", users_page.text)
            self.assertIn("has-photo", users_page.text)
            in_list = await client.get(f"/retail-admin/users/{self.users['shopadmin']}/avatar")
            self.assertEqual(in_list.status_code, 200)
            self.assertEqual(in_list.headers["content-type"], "image/webp")
            self.assertEqual(in_list.content, first)

            # Boshqa xodim (kassir) «Xodimlar» bo'limiga kira olmaydi — ro'yxatdagi suratni olmaydi
            async with self.http() as staff:
                await self.password_login(staff, "kassir")
                denied = await staff.get(f"/retail-admin/users/{self.users['shopadmin']}/avatar")
                self.assertNotEqual(denied.status_code, 200)

            # Almashtirish — yangi WEBP, manzil versiyasi o'zgaradi
            r = await self.upload(client, jpeg, filename="new.jpg", mime="image/jpeg")
            self.assertEqual(r.status_code, 303, r.text)
            second = self.store.objects[key]
            self.assertNotEqual(second, first)
            self.assertEqual(_open(second).size, (320, 320))
            page = await client.get("/retail-admin/profile")
            second_url = set(AVATAR_RE.findall(page.text)).pop()
            self.assertNotEqual(second_url, first_url)

            # Buzilgan / rasm bo'lmagan fayl — rad, eskisi joyida qoladi
            r = await self.upload(client, b"<svg xmlns='http://www.w3.org/2000/svg'/>", filename="x.svg",
                                  mime="image/svg+xml")
            self.assertEqual(r.status_code, 303)
            self.assertIn("err=", r.headers["location"])
            self.assertEqual(self.store.objects[key], second)
            img = await client.get("/retail-admin/profile/avatar")
            self.assertEqual(img.status_code, 200)
            self.assertEqual(img.content, second)
            page = await client.get("/retail-admin/profile")
            self.assertEqual(set(AVATAR_RE.findall(page.text)), {second_url})

            # O'chirish — ombordan, bazadan, sahifadan; rasm 404, bosh harflar qaytadi
            r = await client.post("/retail-admin/profile/avatar/delete")
            self.assertEqual(r.status_code, 303, r.text)
            self.assertIn("msg=", r.headers["location"])
            self.assertNotIn(key, self.store.objects)
            async with self.tenancy.tenant_session(self.tid) as ts:
                row = (await ts.execute(select(self._user_model()).where(
                    self._user_model().id == self.users["shopadmin"]))).scalar_one()
                self.assertIsNone(row.avatar_updated_at)
            page = await client.get("/retail-admin/profile")
            self.assertNotIn("/retail-admin/profile/avatar?v=", page.text)
            self.assertIn("Surat yuklash", page.text)
            self.assertNotIn('class="avatar has-photo"', page.text)
            self.assertEqual((await client.get("/retail-admin/profile/avatar")).status_code, 404)
            users_page = await client.get("/retail-admin/users")
            self.assertNotIn(f"/retail-admin/users/{self.users['shopadmin']}/avatar?v=", users_page.text)
            self.assertEqual((await client.get(
                f"/retail-admin/users/{self.users['shopadmin']}/avatar")).status_code, 404)

    async def test_central_superadmin_upload_and_delete(self):
        key = f"avatars/control/{self.boss_id}.webp"
        async with self.http() as client:
            self.assertEqual(await self.password_login(client, "boss"), "/retail-admin/companies")
            page = await client.get("/retail-admin/profile")
            self.assertEqual(page.status_code, 200, page.text[:400])
            self.assertIn("Markaziy superadmin", page.text)
            self.assertIn("Surat yuklash", page.text)

            r = await self.upload(client, _img("PNG", (400, 400), (10, 120, 60)))
            self.assertEqual(r.status_code, 303, r.text)
            self.assertIn("msg=", r.headers["location"])
            self.assertEqual(set(self.store.objects), {key})
            async with self.tenancy.control_session() as cs:
                cu = (await cs.execute(select(self.tenancy.ControlUser).where(
                    self.tenancy.ControlUser.id == self.boss_id))).scalar_one()
                self.assertIsNotNone(cu.avatar_updated_at)
            page = await client.get("/retail-admin/profile")
            urls = set(AVATAR_RE.findall(page.text))
            self.assertEqual(len(urls), 1, urls)
            self.assertIn('class="avatar has-photo"', page.text)
            img = await client.get("/retail-admin/profile/avatar")
            self.assertEqual(img.status_code, 200)
            self.assertEqual(img.content, self.store.objects[key])

            # «Superadminlar» sahifasida ham surat ko'rinadi
            sa_page = await client.get("/retail-admin/superadmins")
            self.assertEqual(sa_page.status_code, 200, sa_page.text[:400])
            sa_url = f"/retail-admin/superadmins/{self.boss_id}/avatar?v="
            self.assertIn(sa_url, sa_page.text)
            self.assertIn("sa-ava has-photo", sa_page.text)
            sa_img = await client.get(f"/retail-admin/superadmins/{self.boss_id}/avatar")
            self.assertEqual(sa_img.status_code, 200)
            self.assertEqual(sa_img.content, self.store.objects[key])

            # Boshqa foydalanuvchi (xodim) markaziy superadmin suratini olmaydi
            async with self.http() as staff:
                await self.password_login(staff, "kassir")
                own = await staff.get("/retail-admin/profile/avatar")
                self.assertEqual(own.status_code, 404)
                denied = await staff.get(f"/retail-admin/superadmins/{self.boss_id}/avatar")
                self.assertNotEqual(denied.status_code, 200)

            r = await client.post("/retail-admin/profile/avatar/delete")
            self.assertEqual(r.status_code, 303, r.text)
            self.assertNotIn(key, self.store.objects)
            async with self.tenancy.control_session() as cs:
                cu = (await cs.execute(select(self.tenancy.ControlUser).where(
                    self.tenancy.ControlUser.id == self.boss_id))).scalar_one()
                self.assertIsNone(cu.avatar_updated_at)
            self.assertEqual((await client.get("/retail-admin/profile/avatar")).status_code, 404)
            sa_page = await client.get("/retail-admin/superadmins")
            self.assertNotIn(f"/retail-admin/superadmins/{self.boss_id}/avatar?v=", sa_page.text)
            self.assertEqual((await client.get(
                f"/retail-admin/superadmins/{self.boss_id}/avatar")).status_code, 404)

    async def test_avatar_requires_login(self):
        async with self.http() as client:
            r = await client.get("/retail-admin/profile/avatar")
            self.assertEqual(r.status_code, 303)
            self.assertIn("/login", r.headers["location"])

    @staticmethod
    def _user_model():
        from apps.user.models import User
        return User


if __name__ == "__main__":
    unittest.main()
