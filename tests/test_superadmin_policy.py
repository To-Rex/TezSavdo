"""Superadminlar: asosiy superadmin (egasi) va boshqalarning ruxsatlari — egasining talabi 2026-12-04.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \\
        uv run python -m unittest tests.test_superadmin_policy -v

Tekshiriladi: egasi o'zi belgilanadi (`MAIN_SUPERADMIN`), cheklovlar panelga (bo'lim yopiq / faqat ko'rish), MX
Agent'ga (o'chiq / faqat o'qiydi), SQL yozuvga va provayderlarga ta'sir qiladi; egasini cheklab / bloklab bo'lmaydi;
boshqa superadmin boshqalarni boshqara olmaydi; egalik faqat parol bilan topshiriladi.
"""
import json
import os
import unittest
import uuid
from unittest.mock import patch

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.requests import Request

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


def jreq(data: dict):
    body = json.dumps(data).encode()
    sent = {"done": False}

    async def receive():
        if sent["done"]:
            return {"type": "http.disconnect"}
        sent["done"] = True
        return {"type": "http.request", "body": body, "more_body": False}

    return Request({"type": "http", "http_version": "1.1", "method": "POST", "scheme": "https", "path": "/x",
                    "raw_path": b"/x", "query_string": b"", "root_path": "", "server": ("t", 443),
                    "client": ("127.0.0.1", 0), "headers": [(b"content-type", b"application/json")]}, receive)


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class SuperadminPolicyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
                                           "PYTHON_DOTENV_DISABLED": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401
        import app  # noqa: F401

        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.db = f"test_sapol_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{self.db}"'))
        tenancy.rebind_control(self.url.set(database=self.db).render_as_string(hide_password=False))
        await tenancy.ensure_control_schema()
        from config.security import get_password_hash

        async with tenancy.control_session() as cs:
            first = tenancy.ControlUser(username="birinchi", password=get_password_hash("x123456"))
            torex = tenancy.ControlUser(username="torex", password=get_password_hash("ownerpass"))
            other = tenancy.ControlUser(username="yordamchi", password=get_password_hash("x123456"))
            cs.add_all([first, torex, other])
            await cs.commit()
            self.first_id, self.owner_id, self.other_id = first.id, torex.id, other.id

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        async with self.admin.connect() as conn:
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{self.db}" WITH (FORCE)'))
        await self.admin.dispose()

    async def user(self, cid):
        from apps.user.di import control_user_to_user

        async with self.tenancy.control_session() as cs:
            cu = (await cs.execute(select(self.tenancy.ControlUser).where(self.tenancy.ControlUser.id == cid))).scalar_one()
        return control_user_to_user(cu)

    async def set_perms(self, cid, perms):
        async with self.tenancy.control_session() as cs:
            cu = (await cs.execute(select(self.tenancy.ControlUser).where(self.tenancy.ControlUser.id == cid))).scalar_one()
            cu.permissions = perms
            await cs.commit()

    async def test_owner_is_main_superadmin_login(self):
        """Egasi — `MAIN_SUPERADMIN` (torex), birinchi yaratilgan hisob emas; bir marta belgilanadi."""
        self.assertEqual(await self.tenancy.owner_superadmin_id(), self.owner_id)
        await self.tenancy.ensure_control_schema()
        self.assertEqual(await self.tenancy.owner_superadmin_id(), self.owner_id)

    async def test_defaults_keep_everything_open(self):
        from apps.retail_admin.di import access_of
        from apps.superadmin import policy

        await self.tenancy.owner_superadmin_id()
        other = await self.user(self.other_id)
        self.assertTrue(all(policy.may(other, k) for k in policy.KEY_SET))
        self.assertEqual(access_of(other).get("ai"), "rw")
        self.assertEqual(access_of(other).get("companies"), "rw")

    async def test_restrictions_reach_panel_ai_and_sql(self):
        from apps.ai_chat.scope import Scope
        from apps.retail_admin.ai_chat_pages import can_manage
        from apps.retail_admin.di import access_of

        await self.tenancy.owner_superadmin_id()
        await self.set_perms(self.other_id, {"ai_write": False, "ai_sql_write": False, "ai_providers": False,
                                             "sections": {"companies": "off", "products": "ro", "home": "off"}})
        other = await self.user(self.other_id)
        access = access_of(other)
        self.assertNotIn("companies", access)
        self.assertEqual(access["products"], "ro")
        self.assertIn("home", access)                       # bosh sahifa hech qachon yopilmaydi
        self.assertEqual(access["ai"], "ro")                # yordamchi faqat o'qiydi
        scope = Scope.of(other)
        self.assertFalse(scope.can_act)
        self.assertFalse(scope.sql_write_allowed)
        self.assertFalse(can_manage(other, scope))
        await self.set_perms(self.other_id, {"ai": False})
        self.assertNotIn("ai", access_of(await self.user(self.other_id)))
        # egasi — hech qanday cheklovsiz (hatto yozib qo'yilgan bo'lsa ham)
        await self.set_perms(self.owner_id, {"ai": False, "sections": {"companies": "off"}})
        owner = await self.user(self.owner_id)
        self.assertEqual(access_of(owner).get("ai"), "rw")
        self.assertIn("companies", access_of(owner))

    async def test_sql_write_refused_when_disabled(self):
        from apps.ai_chat import actions
        from apps.ai_chat.scope import Scope

        await self.tenancy.owner_superadmin_id()
        await self.set_perms(self.other_id, {"ai_sql_write": False})
        scope = Scope.of(await self.user(self.other_id))
        _sql, _preview, error = await actions.sql_write_preview(None, scope, "UPDATE products SET name = name")
        self.assertIn("o'chirilgan", error)
        out = await actions.sql_write_run(None, scope, "UPDATE products SET name = name")
        self.assertFalse(out["ok"])

    async def test_only_owner_manages(self):
        from apps.retail_admin import routes as R

        await self.tenancy.owner_superadmin_id()
        other = await self.user(self.other_id)
        owner = await self.user(self.owner_id)
        # boshqa superadmin: yaratish, bloklash, ruxsat — rad
        resp = await R.superadmin_create(username="yangi", email="", first_name="", last_name="", password="x123456",
                                         user_status="ACTIVE", user=other)
        self.assertIn("faqat%20asosiy", resp.headers["location"].replace("+", "%20"))
        resp = await R.superadmin_permissions(self.first_id, jreq({"ai": False}), user=other)
        self.assertEqual(resp.status_code, 403)
        resp = await R.superadmin_update(self.first_id, username="birinchi", email="", first_name="X", last_name="",
                                         password="", user_status="BLOCKED", user=other)
        self.assertIn("err=", resp.headers["location"])
        # o'zini tahrirlay oladi, lekin holatini emas
        await R.superadmin_update(self.other_id, username="yordamchi", email="", first_name="Ali", last_name="",
                                  password="", user_status="BLOCKED", user=other)
        me = await self.user(self.other_id)
        self.assertEqual((me.first_name, me.user_status.value), ("Ali", "ACTIVE"))
        # egasi: ruxsat beradi; bog'liqlik — MX Agent o'chsa tahrir ham o'chadi
        resp = await R.superadmin_permissions(self.other_id, jreq({"ai": False, "ai_write": True,
                                                                   "sections": {"companies": "off", "bad": "x"}}),
                                              user=owner)
        body = json.loads(resp.body)
        self.assertTrue(body["ok"], body)
        self.assertEqual(body["permissions"], {"ai": False, "ai_write": False, "ai_sql_write": False,
                                               "sections": {"companies": "off"}})
        # egasini cheklab / bloklab bo'lmaydi
        resp = await R.superadmin_permissions(self.owner_id, jreq({"ai": False}), user=owner)
        self.assertEqual(resp.status_code, 400)
        resp = await R.superadmin_toggle_status(self.owner_id, user=owner)
        self.assertIn("err=", resp.headers["location"])

    async def test_ownership_transfer_needs_password(self):
        from apps.retail_admin import routes as R

        await self.tenancy.owner_superadmin_id()
        owner = await self.user(self.owner_id)
        resp = await R.superadmin_make_owner(self.other_id, password="xato", user=owner)
        self.assertIn("err=", resp.headers["location"])
        self.assertEqual(await self.tenancy.owner_superadmin_id(), self.owner_id)
        await R.superadmin_make_owner(self.other_id, password="ownerpass", user=owner)
        self.assertEqual(await self.tenancy.owner_superadmin_id(), self.other_id)
        # endi eski egasi boshqara olmaydi
        resp = await R.superadmin_permissions(self.first_id, jreq({"ai": False}), user=await self.user(self.owner_id))
        self.assertEqual(resp.status_code, 403)


if __name__ == "__main__":
    unittest.main()
