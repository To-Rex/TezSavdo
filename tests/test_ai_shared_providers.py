"""Umumiy (platforma) AI provayderi — SUPERADMIN bitta kalit kiritadi, kompaniya bir tugma bilan yoqadi.

Telegram umumiy botining naqshi (`ai_shared_providers` markaziy bazada + `ai_shared_uses` kompaniya tanlovi):
kompaniya o'z kalitini kiritmasdan MX Agent'dan foydalanadi; o'z provayderi bo'lsa — o'shanisi ustun turadi.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_ai_shared_providers.py' -v

Haqiqiy AI provayderga so'rov yuborilmaydi.
"""
import json
import os
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import text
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

    return Request({"type": "http", "http_version": "1.1", "method": "POST", "scheme": "https", "server": ("market.test", 443),
                    "client": ("127.0.0.1", 0), "root_path": "", "path": path, "raw_path": path.encode(), "query_string": b"",
                    "headers": [(b"host", b"market.test"), (b"content-type", b"application/json")], "app": None}, receive)


def req(path: str, query: str = ""):
    return Request({"type": "http", "http_version": "1.1", "method": "GET", "scheme": "https", "server": ("market.test", 443),
                    "client": ("127.0.0.1", 0), "root_path": "", "path": path, "raw_path": path.encode(),
                    "query_string": query.encode(), "headers": [(b"host", b"market.test")]})


class SharedProviderUnitTests(unittest.TestCase):
    def test_shared_ids_are_negative_and_do_not_collide(self):
        from apps.retail_admin import ai_chat_pages as pages

        self.assertEqual(pages._shared_id(1), -101)
        self.assertEqual(pages._shared_id(7), -107)
        self.assertLess(pages._shared_id(1), -1)                       # muhit kalitlari (-1, -2) bilan to'qnashmaydi
        self.assertNotIn(pages._shared_id(1), (pages.ENV_GEMINI, pages.ENV_GROQ))
        self.assertNotEqual(pages._shared_id(1), pages._shared_id(2))

    def test_superadmin_catalog_and_share_routes_are_registered(self):
        from apps.retail_admin import ai_chat_pages as pages

        routes = {(getattr(r, "path", ""), tuple(sorted(getattr(r, "methods", set()) or set()))) for r in pages.router.routes}
        self.assertIn(("/retail-admin/ai/providers/catalog", ("GET",)), routes)
        self.assertIn(("/retail-admin/ai/providers/share", ("POST",)), routes)

    def test_title_is_cleaned(self):
        from apps.ai_chat import shared

        self.assertEqual(shared.clean_title("  Deploy   —  umumiy \n"), "Deploy — umumiy")
        self.assertEqual(len(shared.clean_title("x" * 500)), 120)


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class SharedProviderTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
                                           "PYTHON_DOTENV_DISABLED": "1", "GEMINI_API_KEY": "", "GROQ_API_KEY": ""})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401
        import app  # noqa: F401

        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Demo Market", db_url=await self.new_db("a"))).id
        self.other = (await tenancy.create_tenant("Boshqa Do'kon", db_url=await self.new_db("b"))).id
        from apps.user.models import User, UserType
        async with tenancy.tenant_session(self.tid) as s:
            self.adm = User(username="admin", email="a@c.uz", password="x", user_type=UserType.ADMIN, company_id=self.tid)
            self.kassir = User(username="kassir1", email="k@c.uz", password="x", user_type=UserType.CASHIER, company_id=self.tid)
            s.add_all([self.adm, self.kassir])
            await s.commit()
        async with tenancy.tenant_session(self.other) as s:
            self.other_adm = User(username="admin2", email="b@c.uz", password="x", user_type=UserType.ADMIN, company_id=self.other)
            s.add(self.other_adm)
            await s.commit()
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
        name = f"test_aisp_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    # ------------------------------------------------------------------ yordamchilar

    async def save_shared(self, data: dict, user=None):
        """SUPERADMIN sahifasi orqali umumiy provayder saqlash (markaziy baza)."""
        from apps.retail_admin import ai_shared_pages as pages

        async with self.tenancy.control_session() as control:
            resp = await pages.ai_shared_save(jreq("/retail-admin/ai/shared/save", data), control=control, user=user or self.root)
            return resp.status_code, json.loads(resp.body)

    async def toggle(self, enabled: bool, user, tid: int | None = None):
        from apps.retail_admin import ai_chat_pages as pages

        async with self.tenancy.control_session() as control:
            token = self.tenancy.set_current_tenant(tid or self.tid)     # real ilovada middleware qo'yadi
            try:
                resp = await pages.ai_provider_shared(jreq("/retail-admin/ai/providers/shared", {"enabled": enabled}),
                                                      control=control, user=user)
            finally:
                self.tenancy.reset_current_tenant(token)
            return resp.status_code, json.loads(resp.body)

    async def offer(self, provider_id: int, enabled: bool, user, tid: int | None = None):
        """Kompaniya o'z provayderini boshqa kompaniyalarga taklif qiladi / qaytarib oladi."""
        from apps.retail_admin import ai_chat_pages as pages

        async with self.tenancy.tenant_session(tid or self.tid) as s, self.tenancy.control_session() as control:
            token = self.tenancy.set_current_tenant(tid or self.tid)
            try:
                resp = await pages.ai_provider_offer(provider_id, jreq(f"/x/{provider_id}/offer", {"enabled": enabled}),
                                                     session=s, control=control, user=user)
            finally:
                self.tenancy.reset_current_tenant(token)
            return resp.status_code, json.loads(resp.body)

    async def review(self, shared_id: int, approve: bool, user=None):
        from apps.retail_admin import ai_shared_pages as sp

        async with self.tenancy.control_session() as control:
            resp = await sp.ai_shared_review(shared_id, jreq("/x/review", {"approve": approve}), control=control,
                                             user=user or self.root)
            return resp.status_code, json.loads(resp.body)

    async def shared_state(self):
        from apps.ai_chat import shared

        async with self.tenancy.control_session() as control:
            return await shared.rows(control)

    # ------------------------------------------------------------------ testlar

    async def test_toggle_is_per_company_and_own_provider_wins(self):
        from apps.ai_chat import providers
        from apps.retail_admin import ai_chat_pages as pages

        # 1) hali umumiy provayder yo'q — yoqish tushunarli xato bilan rad etiladi
        code, out = await self.toggle(True, self.adm)
        self.assertEqual(code, 400)
        self.assertIn("sozlanmagan", out["error"])

        # 2) SUPERADMIN kalitni kiritadi — shifrlangan, javobda niqobda
        code, out = await self.save_shared({"kind": "deepseek", "api_key": "sk-shared-secret-9876", "model": "deepseek-flash"})
        self.assertEqual(code, 200)
        self.assertEqual((out["provider"]["title"], out["provider"]["key"]), ("DeepSeek", "sk-s…9876"))
        row = (await self.shared_state())[0]
        self.assertNotIn("sk-shared", row.api_key_enc)
        self.assertTrue(row.is_active)
        # SUPERADMIN sahifasi shablon bilan ochiladi: provayder va «yoqqan kompaniyalar» ko'rinadi
        from apps.retail_admin import ai_shared_pages as sp
        async with self.tenancy.control_session() as control:
            page = await sp.ai_shared_page(req("/retail-admin/ai/shared"), control=control, user=self.root)
        html = page.body.decode()
        self.assertEqual(page.status_code, 200)
        for needle in ("Umumiy AI provayderi", "DeepSeek", "Umumiy provayderni yoqqan kompaniyalar", "ash-form"):
            self.assertIn(needle, html)

        # 3) kompaniya yoqadi; boshqa kompaniya — yo'q
        code, out = await self.toggle(True, self.adm)
        self.assertEqual((code, out["shared"]["enabled"], out["shared"]["count"]), (200, True, 1))
        async with self.tenancy.control_session() as control:
            from apps.ai_chat import shared
            self.assertTrue(await shared.enabled(control, self.tid))
            self.assertFalse(await shared.enabled(control, self.other))

        # 4) A kompaniyasi suhbatida umumiy provayder bor (manfiy id, kaliti ochiladi), B da yo'q
        async with self.tenancy.tenant_session(self.tid) as s:
            cfgs = await pages.available(s, self.adm)
            self.assertEqual([(c.id, c.kind, c.shared) for c in cfgs], [(pages._shared_id(row.id), "deepseek", True)])
            self.assertEqual(cfgs[0].api_key, "sk-shared-secret-9876")
            picked = await pages.pick(s, self.adm, None, None)
            self.assertTrue(picked.shared)                                    # o'z provayderi yo'q — umumiy tanlanadi
            state = json.loads((await pages.ai_state(session=s, user=self.adm)).body)
            self.assertTrue(state["shared"]["enabled"])
            self.assertEqual([(p["title"], p["shared"]) for p in state["providers"]], [("DeepSeek", True)])
            self.assertEqual(state["providers"][0]["key"], "")                # platforma kaliti kompaniyaga ko'rinmaydi
        async with self.tenancy.tenant_session(self.other) as s:
            self.assertEqual(await pages.available(s, self.other_adm), [])
            state = json.loads((await pages.ai_state(session=s, user=self.other_adm)).body)
            self.assertEqual((state["shared"]["enabled"], state["shared"]["available"], state["providers"]), (False, True, []))

        # 5) o'z provayderi qo'shilsa — o'shanisi birinchi va tanlanadi, umumiy esa ro'yxatda qoladi
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            save = await pages.ai_provider_save(jreq("/x", {"kind": "openai", "api_key": "sk-own-1111", "model": "gpt-test"}),
                                                session=s, control=control, user=self.adm)
            self.assertEqual(save.status_code, 200)
            cfgs = await pages.available(s, self.adm)
            self.assertEqual([c.shared for c in cfgs], [False, True])
            self.assertEqual(cfgs[0].api_key, "sk-own-1111")
            own_id = cfgs[0].id
            self.assertEqual((await pages.pick(s, self.adm, None, None)).id, own_id)
            # aniq tanlov ham ishlaydi: umumiy provayder id si bilan
            self.assertTrue((await pages.pick(s, self.adm, pages._shared_id(row.id), None)).shared)

        # 6) o'chirish — umumiy yo'qoladi, o'z provayderi qoladi
        code, out = await self.toggle(False, self.adm)
        self.assertEqual((code, out["shared"]["enabled"]), (200, False))
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual([c.shared for c in await pages.available(s, self.adm)], [False])

        # 7) kim yoqqanini SUPERADMIN ko'radi (o'chirilgani ham qoladi)
        from apps.ai_chat import shared
        async with self.tenancy.control_session() as control:
            rows = await shared.used_companies(control)
        self.assertEqual([(r["tenant_id"], r["name"], r["enabled"]) for r in rows], [(self.tid, "Demo Market", False)])
        self.assertIsNotNone(rows[0]["disabled_at"])

    async def test_inactive_or_deleted_shared_provider_is_not_used(self):
        from apps.retail_admin import ai_chat_pages as pages
        from apps.retail_admin import ai_shared_pages as sp

        code, out = await self.save_shared({"kind": "openai", "api_key": "sk-shared-2222", "model": "gpt-test"})
        self.assertEqual(code, 200)
        pid = out["provider"]["id"]
        self.assertEqual((await self.toggle(True, self.adm))[0], 200)

        # o'chirilgan provayder: yoqilgan bo'lsa ham suhbatda ishlatilmaydi
        code, _ = await self.save_shared({"id": pid, "is_active": False})
        self.assertEqual(code, 200)
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual(await pages.available(s, self.adm), [])
        code, out = await self.toggle(True, self.adm)
        self.assertEqual((code, out["error"].startswith("Umumiy provayder hali sozlanmagan")), (400, True))

        # qayta yoqilsa — yana ishlaydi
        self.assertEqual((await self.save_shared({"id": pid, "is_active": True}))[0], 200)
        self.assertEqual((await self.toggle(True, self.adm))[0], 200)
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual([c.shared for c in await pages.available(s, self.adm)], [True])

        # o'chirilgan (soft delete) provayder ham tanlanmaydi
        async with self.tenancy.control_session() as control:
            resp = await sp.ai_shared_delete(pid, control=control, user=self.root)
            self.assertEqual(resp.status_code, 200)
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual(await pages.available(s, self.adm), [])

    async def test_company_offer_needs_review_and_works_for_everyone(self):
        """Kompaniya o'z provayderini taklif qiladi → tasdiq kutadi → SUPERADMIN tasdiqlaydi → hamma kompaniya yoqadi."""
        from apps.ai_chat import shared as ai_shared
        from apps.retail_admin import ai_chat_pages as pages

        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            save = await pages.ai_provider_save(
                jreq("/x", {"kind": "deepseek", "api_key": "sk-owner-9999", "model": "deepseek-flash", "title": "Demo DeepSeek"}),
                session=s, control=control, user=self.adm)
        self.assertEqual(save.status_code, 200)
        own_id = json.loads(save.body)["provider"]["id"]

        # 1) taklif qilinmagan provayder markazga chiqmaydi
        self.assertEqual(await self.shared_state(), [])

        # 2) taklif — PENDING: boshqa kompaniya hali ishlatmaydi
        code, out = await self.offer(own_id, True, self.adm)
        self.assertEqual((code, out["offer"]["state"]), (200, "PENDING"))
        rows = await self.shared_state()
        self.assertEqual([(r.review_state, r.source_tenant_id, r.source_provider_id, r.is_active) for r in rows],
                         [("PENDING", self.tid, own_id, True)])
        self.assertNotIn("sk-owner", rows[0].api_key_enc)                 # kalit markazda shifrlangan
        # kompaniya o'z oynasida holatni ko'radi, SUPERADMIN sahifasida esa tasdiq navbati
        async with self.tenancy.tenant_session(self.tid) as s:
            state = json.loads((await pages.ai_state(session=s, user=self.adm)).body)
        self.assertEqual([(p["id"], p["offer"]) for p in state["providers"]], [(own_id, "PENDING")])
        self.assertEqual(state["shared"]["pending"], 1)
        from apps.retail_admin import ai_shared_pages as sp
        async with self.tenancy.control_session() as control:
            page = (await sp.ai_shared_page(req("/retail-admin/ai/shared"), control=control, user=self.root)).body.decode()
        for needle in ("tasdiq kutilmoqda", "Demo Market", "Tasdiqlash"):
            self.assertIn(needle, page)
        async with self.tenancy.tenant_session(self.other) as s:
            self.assertEqual(await pages.available(s, self.other_adm), [])
        self.assertEqual((await self.toggle(True, self.other_adm, self.other))[0], 400)   # hali tasdiqlanmagan

        # 3) SUPERADMIN tasdiqlaydi — endi hamma kompaniya bir tugma bilan yoqadi
        code, out = await self.review(rows[0].id, True)
        self.assertEqual((code, out["provider"]["state"], out["provider"]["live"]), (200, "APPROVED", True))
        self.assertEqual((await self.toggle(True, self.other_adm, self.other))[0], 200)
        async with self.tenancy.tenant_session(self.other) as s:
            cfgs = await pages.available(s, self.other_adm)
            self.assertEqual([(c.api_key, c.shared) for c in cfgs], [("sk-owner-9999", True)])
            self.assertEqual(cfgs[0].title, "Demo DeepSeek")
        # egasida takror yo'q: o'z provayderi — bitta, taklif nusxasi ro'yxatga qo'shilmaydi
        self.assertEqual((await self.toggle(True, self.adm))[0], 200)
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual([(c.shared, c.api_key) for c in await pages.available(s, self.adm)],
                             [(False, "sk-owner-9999")])

        # 4) egasi kalitni almashtirsa — qayta tasdiq kerak: yangi kalit boshqa kompaniyalarga jimgina bormaydi
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            upd = await pages.ai_provider_save(
                jreq("/x", {"id": own_id, "kind": "deepseek", "api_key": "sk-owner-NEW", "model": "deepseek-flash"}),
                session=s, control=control, user=self.adm)
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(json.loads(upd.body)["offer"]["state"], "PENDING")
        async with self.tenancy.tenant_session(self.other) as s:
            self.assertEqual(await pages.available(s, self.other_adm), [])
        async with self.tenancy.control_session() as control:
            row = (await ai_shared.rows(control))[0]
            self.assertEqual(ai_shared.key_of(row), "sk-owner-NEW")        # markazda yangilangan, lekin hali yopiq

        # 5) egasi taklifni qaytarib oladi — hamma uchun to'xtaydi
        code, out = await self.offer(own_id, False, self.adm)
        self.assertEqual((code, out["offer"]["state"]), (200, "WITHDRAWN"))
        async with self.tenancy.tenant_session(self.other) as s:
            self.assertEqual(await pages.available(s, self.other_adm), [])
        # qayta tasdiqlash (eski yozuvni) o'chirilgancha ishlamaydi — qaytarilgan taklif o'z-o'zidan tirilmaydi
        self.assertEqual((await self.review(rows[0].id, True))[0], 200)
        async with self.tenancy.tenant_session(self.other) as s:
            self.assertEqual([c.shared for c in await pages.available(s, self.other_adm)], [True])
        self.assertEqual((await self.offer(own_id, True, self.adm))[0], 200)     # qayta taklif — yana PENDING
        async with self.tenancy.control_session() as control:
            self.assertEqual([(r.review_state, r.source_provider_id) for r in await ai_shared.rows(control)],
                             [("PENDING", own_id)])
        # tasdiqlanadi; egasi o'z provayderini o'chirsa ham kalitdan foydalanishda davom etadi (umumiy nusxa ko'rinadi)
        self.assertEqual((await self.review((await self.shared_state())[0].id, True))[0], 200)
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual([(c.shared, c.api_key) for c in await pages.available(s, self.adm)],
                             [(False, "sk-owner-NEW")])                        # hali o'z provayderi
            self.assertEqual((await pages.ai_provider_delete(own_id, session=s, user=self.adm)).status_code, 200)
            self.assertEqual([(c.shared, c.api_key) for c in await pages.available(s, self.adm)],
                             [(True, "sk-owner-NEW")])                         # endi umumiy nusxa

    async def test_company_offer_is_rejected_and_detached(self):
        """Rad etilgan taklif ishlamaydi; SUPERADMIN uni «mustaqil» qilsa kompaniya bilan aloqa uziladi."""
        from apps.retail_admin import ai_chat_pages as pages
        from apps.retail_admin import ai_shared_pages as sp

        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            save = await pages.ai_provider_save(jreq("/x", {"kind": "openai", "api_key": "sk-rej-5555", "model": "gpt-test"}),
                                                session=s, control=control, user=self.adm)
        own_id = json.loads(save.body)["provider"]["id"]
        self.assertEqual((await self.offer(own_id, True, self.adm))[0], 200)
        shared_id = (await self.shared_state())[0].id

        # rad etilgan — yoqib bo'lmaydi, suhbatda ham tanlanmaydi (o'z provayderi o'z joyida qoladi)
        code, out = await self.review(shared_id, False)
        self.assertEqual((code, out["provider"]["state"], out["provider"]["live"]), (200, "REJECTED", False))
        self.assertEqual((await self.toggle(True, self.adm))[0], 400)
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual([c.shared for c in await pages.available(s, self.adm)], [False])

        # tasdiqlanadi, keyin manbadan uziladi: manba kompaniya o'z provayderini o'chirsa ham ishlaydi
        self.assertEqual((await self.review(shared_id, True))[0], 200)
        async with self.tenancy.control_session() as control:
            resp = await sp.ai_shared_detach(shared_id, control=control, user=self.root)
            self.assertEqual(resp.status_code, 200)
            out = json.loads(resp.body)
        self.assertEqual((out["provider"]["source_tenant_id"], out["provider"]["state"]), (None, "PLATFORM"))
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            resp = await pages.ai_provider_delete(own_id, session=s, user=self.adm)
            self.assertEqual(resp.status_code, 200)                       # egasi o'z provayderini o'chiradi
        code, out = await self.toggle(True, self.other_adm, self.other)
        self.assertEqual(code, 200)
        async with self.tenancy.tenant_session(self.other) as s:
            self.assertEqual([c.api_key for c in await pages.available(s, self.other_adm)], ["sk-rej-5555"])

    async def test_only_superadmin_manages_shared_providers(self):
        from apps.retail_admin import ai_chat_pages as pages
        from apps.retail_admin import ai_shared_pages as sp

        # kompaniya tomonida ham faqat SUPERADMIN / ADMIN yoqadi (kassir — 403)
        self.assertEqual((await self.toggle(True, self.kassir))[0], 403)

        # taklif qilish ham faqat ADMIN va yuqorisiga
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            save = await pages.ai_provider_save(jreq("/x", {"kind": "openai", "api_key": "sk-k-1234", "model": "gpt-test"}),
                                                session=s, control=control, user=self.adm)
        own_id = json.loads(save.body)["provider"]["id"]
        self.assertEqual((await self.offer(own_id, True, self.kassir))[0], 403)

        async with self.tenancy.control_session() as control:
            resp = await sp.ai_shared_save(jreq("/x", {"kind": "openai", "api_key": "k", "model": "m"}), control=control, user=self.adm)
            self.assertEqual(resp.status_code, 303)                        # /ai ga qaytariladi (xabar bilan)
            self.assertIn("/retail-admin/ai", resp.headers["location"])
            page = await sp.ai_shared_page(req("/retail-admin/ai/shared"), control=control, user=self.adm)
            self.assertEqual(page.status_code, 303)
            # taklifni tasdiqlash ham faqat SUPERADMIN
            self.assertEqual((await self.offer(own_id, True, self.adm))[0], 200)
            shared_id = (await self.shared_state())[0].id
            review = await sp.ai_shared_review(shared_id, jreq("/x", {"approve": True}), control=control, user=self.adm)
            self.assertEqual(review.status_code, 303)
            detach = await sp.ai_shared_detach(shared_id, control=control, user=self.adm)
            self.assertEqual(detach.status_code, 303)
        self.assertEqual([(r.review_state, r.source_tenant_id) for r in await self.shared_state()],
                         [("PENDING", self.tid)])                           # ADMIN hech narsani tasdiqlamadi

    async def test_superadmin_binds_other_company_provider_and_shares_to_selected(self):
        """SUPERADMIN boshqa kompaniya tokenini joriy kompaniyaga biriktiradi va 1 tokenni tanlangan
        kompaniyalarga (yoki hammaga) ulashadi; alohida provayder/token qo'shish ham ishlayveradi."""
        from sqlalchemy import select

        from apps.ai_chat import shared as ai_shared
        from apps.user.models import User, UserType
        from apps.retail_admin import ai_chat_pages as pages

        # A kompaniyasida provayder
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as control:
            save = await pages.ai_provider_save(
                jreq("/x", {"kind": "openai", "api_key": "sk-company-a-1234", "model": "gpt-a", "title": "A ChatGPT"}),
                session=s, control=control, user=self.adm)
            self.assertEqual(save.status_code, 200)
            a_pid = json.loads(save.body)["provider"]["id"]
        # B kompaniyasida o'z provayderi
        async with self.tenancy.tenant_session(self.other) as s, self.tenancy.control_session() as control:
            save = await pages.ai_provider_save(
                jreq("/x", {"kind": "deepseek", "api_key": "sk-company-b-5678", "model": "deepseek-b", "title": "B DeepSeek"}),
                session=s, control=control, user=self.other_adm)
            self.assertEqual(save.status_code, 200)
            b_pid = json.loads(save.body)["provider"]["id"]
        # Uchinchi kompaniya — tanlanmaganlarga oshkor bo'lmasligi uchun
        third = (await self.tenancy.create_tenant("Uchinchi Do'kon", db_url=await self.new_db("c"))).id
        async with self.tenancy.tenant_session(third) as s:
            third_adm = User(username="admin3", email="c3@c.uz", password="x", user_type=UserType.ADMIN, company_id=third)
            s.add(third_adm)
            await s.commit()

        async def catalog(tid):
            async with self.tenancy.control_session() as control:
                token = self.tenancy.set_current_tenant(tid)
                try:
                    resp = await pages.ai_providers_catalog(control=control, user=self.root)
                finally:
                    self.tenancy.reset_current_tenant(token)
                return resp.status_code, json.loads(resp.body)

        async def share(data, user=None):
            async with self.tenancy.control_session() as control:
                resp = await pages.ai_provider_share(jreq("/x/share", data), control=control, user=user or self.root)
                return resp.status_code, json.loads(resp.body)

        # 1) katalog: barcha kompaniyalar provayderlari niqobdagi kalit bilan; boshqa admin ko'rmaydi
        code, cat = await catalog(self.other)
        self.assertEqual(code, 200)
        self.assertEqual(cat["current_tenant_id"], self.other)
        self.assertEqual({c["id"] for c in cat["companies"]}, {self.tid, self.other, third})
        keys = {(p["tenant_id"], p["provider_id"]): p for p in cat["providers"]}
        self.assertEqual(keys[(self.tid, a_pid)]["title"], "A ChatGPT")
        self.assertEqual(keys[(self.other, b_pid)]["company_name"], "Boshqa Do'kon")
        self.assertNotIn("sk-company-a-1234", json.dumps(cat))
        self.assertTrue(keys[(self.tid, a_pid)]["key"].startswith("sk-c"))
        self.assertIsNone(keys[(self.tid, a_pid)]["shared"])
        async with self.tenancy.control_session() as control:
            self.assertEqual((await pages.ai_providers_catalog(control=control, user=self.adm)).status_code, 403)
        self.assertEqual((await share({"source_tenant_id": self.tid, "source_provider_id": a_pid,
                                       "tenant_ids": [self.other], "all": False}, user=self.adm))[0], 403)

        # 2) SUPERADMIN A tokenini JORIY tanlangan B kompaniyasiga biriktiradi
        code, out = await share({"source_tenant_id": self.tid, "source_provider_id": a_pid,
                                 "tenant_ids": [self.other], "all": False, "mode": "add"})
        self.assertEqual(code, 200, out)
        self.assertEqual((out["shared"]["restricted"], out["shared"]["shared_all"], out["shared"]["live"],
                          out["shared"]["tenant_ids"]), (True, False, True, [self.other]))
        rows = await self.shared_state()
        row_a = next(r for r in rows if r.source_tenant_id == self.tid and r.source_provider_id == a_pid)
        self.assertEqual((row_a.review_state, row_a.is_active, row_a.deleted_at), ("PLATFORM", True, None))
        self.assertNotIn("sk-company-a", row_a.api_key_enc)
        self.assertEqual(ai_shared.key_of(row_a), "sk-company-a-1234")

        # B endi A tokenini ishlatadi (o'z provayderi ham joyida, alohida token)
        async with self.tenancy.tenant_session(self.other) as s:
            cfgs = await pages.available(s, self.other_adm)
            self.assertEqual([(c.title, c.shared, c.api_key) for c in cfgs],
                             [("B DeepSeek", False, "sk-company-b-5678"), ("A ChatGPT", True, "sk-company-a-1234")])
            picked = await pages.pick(s, self.other_adm, pages._shared_id(row_a.id), None)
            self.assertEqual((picked.title, picked.api_key), ("A ChatGPT", "sk-company-a-1234"))
            state = json.loads((await pages.ai_state(session=s, user=self.other_adm)).body)
            self.assertEqual((state["shared"]["enabled"], state["shared"]["granted"], state["shared"]["can_toggle"]),
                             (True, 1, False))
            shared_item = next(p for p in state["providers"] if p["shared"])
            self.assertEqual((shared_item["title"], shared_item["key"], shared_item["granted"]), ("A ChatGPT", "", True))
        # manba A o'z provayderini ikki nusxa qilib ko'rmaydi
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual([(c.title, c.shared) for c in await pages.available(s, self.adm)], [("A ChatGPT", False)])

        # 3) tanlanmagan uchinchi kompaniya ko'rmaydi va oddiy «umumiy» tugmasi bilan ham ololmaydi
        async with self.tenancy.tenant_session(third) as s:
            self.assertEqual(await pages.available(s, third_adm), [])
        self.assertEqual((await self.toggle(True, third_adm, third))[0], 400)

        # 4) bitta token bir nechta kompaniyaga: B + C ni tanlash (A manba o'z provayderi bilan qoladi)
        code, out = await share({"source_tenant_id": self.tid, "source_provider_id": a_pid,
                                 "tenant_ids": [self.other, third], "all": False, "mode": "set"})
        self.assertEqual((code, out["shared"]["tenant_ids"]), (200, sorted([self.other, third])))
        async with self.tenancy.tenant_session(third) as s:
            cfgs = await pages.available(s, third_adm)
            self.assertEqual([(c.title, c.shared, c.api_key) for c in cfgs], [("A ChatGPT", True, "sk-company-a-1234")])

        # katalogda ulashish holati ko'rinadi
        code, cat = await catalog(self.other)
        item = next(p for p in cat["providers"] if p["tenant_id"] == self.tid and p["provider_id"] == a_pid)
        self.assertEqual((item["shared"]["restricted"], item["shared"]["tenant_ids"]), (True, sorted([self.other, third])))

        # 5) «hamma kompaniyalar» — shared_all=True, keyingi grantlar tozalanadi, hamma (C ham) ishlatadi
        code, out = await share({"source_tenant_id": self.tid, "source_provider_id": a_pid,
                                 "all": True, "tenant_ids": []})
        self.assertEqual((code, out["shared"]["shared_all"], out["shared"]["tenant_ids"]), (200, True, []))
        async with self.tenancy.control_session() as control:
            row_a = next(r for r in await ai_shared.rows(control) if r.id == row_a.id)
            self.assertTrue(row_a.shared_all)
            self.assertEqual(await ai_shared.granted_provider_ids(control, third), set())
        async with self.tenancy.tenant_session(third) as s:
            self.assertEqual([c.title for c in await pages.available(s, third_adm)], ["A ChatGPT"])

        # 6) ulashishni to'xtatish: B/C yana ko'rmaydi, manba A provayderi joyida qoladi
        code, out = await share({"source_tenant_id": self.tid, "source_provider_id": a_pid,
                                 "all": False, "tenant_ids": [], "mode": "set"})
        self.assertEqual((code, out["shared"]["shared_all"], out["shared"]["tenant_ids"], out["shared"]["deleted"]),
                         (200, False, [], True))
        async with self.tenancy.tenant_session(third) as s:
            self.assertEqual(await pages.available(s, third_adm), [])
        async with self.tenancy.tenant_session(self.other) as s:
            self.assertEqual([(c.title, c.shared) for c in await pages.available(s, self.other_adm)], [("B DeepSeek", False)])
        # alohida provayder va token B kompaniyasiga qo'shilaveradi
        async with self.tenancy.tenant_session(self.other) as s, self.tenancy.control_session() as control:
            add = await pages.ai_provider_save(
                jreq("/x", {"kind": "gemini", "api_key": "sk-b-extra-9999", "model": "gemini-2.5-flash", "title": "B Gemini"}),
                session=s, control=control, user=self.other_adm)
            self.assertEqual(add.status_code, 200)
            self.assertEqual(sorted(c.title for c in await pages.available(s, self.other_adm)), ["B DeepSeek", "B Gemini"])

    async def test_usage_marks_shared_provider_title(self):
        from apps.ai_chat import usage
        from apps.ai_chat.scope import Scope
        from apps.retail_admin import ai_chat_pages as pages

        self.assertEqual((await self.save_shared({"kind": "openai", "api_key": "sk-shared-3333", "model": "gpt-test"}))[0], 200)
        self.assertEqual((await self.toggle(True, self.adm))[0], 200)
        async with self.tenancy.tenant_session(self.tid) as s:
            cfg = (await pages.available(s, self.adm))[0]
            done = SimpleNamespace(text="Salom", model="gpt-test", usage={"input": 10, "output": 5})
            row = await usage.record(s, Scope.of(self.adm), cfg, done, chat_id=None)
            self.assertIsNotNone(row)
            self.assertEqual(row.provider_title, "Umumiy · " + cfg.title)
            self.assertEqual((row.input_tokens, row.output_tokens), (10, 5))
