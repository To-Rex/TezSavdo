"""Alohida «Kompaniya tanlash» sahifasi (`/retail-admin/tenants`) olib tashlangan — real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_tenants_page_removed.py' -v

Uning hamma imkoniyati saqlangan: kompaniyaga o'tish — yuqoridagi tanlov va «Kompaniyalar» sahifasidagi «Kirish»
(`POST /tenants/{id}/switch` avvalgidek); yangi kompaniya — «Kompaniyalar» dagi dialog, endi ixtiyoriy ID va izoh
bilan (`POST /tenants/create` ham ishlaydi); faol bo'lmagan bazalar ro'yxati, tanlangan kompaniya belgisi va izoh —
«Kompaniyalar» sahifasida. Eski manzil «Kompaniyalar»ga yo'naltiradi; navigatsiyada band yo'q; bo'lim huquqi
«Kompaniyalar» bo'limiga bog'langan.
"""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import text

from tests import test_customer_payments_page as M


class TenantsPageRemovedTests(M.CustomerPaymentsPageTests):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        from apps.retail_admin import di
        from apps.user.models import User, UserType
        self.sa = User(id=900, username="root", email="r@c.uz", password="x", user_type=UserType.SUPERADMIN)
        di._current_section.set("companies")

    async def companies_html(self, query=""):
        from apps.retail_admin.routes import companies_page
        async with self.tenancy.tenant_session(self.tid) as s:
            return (await companies_page(M.req("/retail-admin/companies", query), session=s, user=self.sa)).body.decode()

    def test_section_and_navigation(self):
        from apps.retail_admin import di
        self.assertNotIn("tenants", di.SECTIONS)
        for role in di.ROLE_ACCESS.values():
            self.assertNotIn("tenants", role)
        # Kompaniyaga o'tish / yaratish / dialog ro'yxati manzillari — «Kompaniyalar» bo'limi
        for path in ("/retail-admin/tenants", "/retail-admin/tenants/5/switch", "/retail-admin/tenants/create",
                     "/retail-admin/tenants/5/options.json"):
            self.assertEqual(di.section_of(path), "companies")
        self.assertTrue(di.can_view(self.sa, "companies"))
        self.assertTrue(di.can_write(self.sa, "companies"))

    async def test_old_address_redirects_and_page_is_gone(self):
        import os
        from apps.retail_admin.routes import tenants_page
        resp = await tenants_page(M.req("/retail-admin/tenants"), user=self.sa)
        self.assertEqual((resp.status_code, resp.headers["location"]), (303, "/retail-admin/companies"))
        resp = await tenants_page(M.req("/retail-admin/tenants", "msg=Salom"), user=self.sa)
        self.assertEqual(resp.headers["location"], "/retail-admin/companies?msg=Salom")
        resp = await tenants_page(M.req("/retail-admin/tenants"), user=self.adm)      # SUPERADMIN emas — avvalgidek
        self.assertIn("err=", resp.headers["location"])
        self.assertNotIn("/companies", resp.headers["location"])
        self.assertFalse(os.path.exists("templates/retail_admin/tenants.html"))
        html = await self.companies_html()
        self.assertNotIn('href="/retail-admin/tenants"', html)
        self.assertNotIn("Kompaniya tanlash", html)
        # Yuqoridagi tanlov joyida; «barchasi» endi Kompaniyalar sahifasiga
        self.assertIn('id="tenant-switch"', html)
        self.assertIn("/retail-admin/tenants/'+this.value+'/switch'", html)
        self.assertIn('<a href="/retail-admin/companies" title="Kompaniyalar ro\'yxati, yangi kompaniya">barchasi</a>', html)

    async def test_switch_from_companies_page(self):
        from apps.retail_admin.routes import ADMIN_TENANT_COOKIE, tenant_switch
        second = await self.tenancy.create_tenant("Ikkinchi do‘kon", db_url=await self.new_db("tenant2"), note="sinov uchun")
        html = await self.companies_html()
        # Joriy kompaniya belgilangan, boshqasida «Kirish» (karta) va menyuda «Shu kompaniyaga kirish»
        self.assertIn("co-current", html)
        self.assertIn(">tanlangan</span>", html)
        self.assertIn("Hozir shu kompaniyadasiz", html)
        self.assertIn(f'action="/retail-admin/tenants/{second.id}/switch"', html)
        self.assertNotIn(f'action="/retail-admin/tenants/{self.tid}/switch" style', html)
        self.assertIn(">Kirish</button>", html)
        self.assertIn("Shu kompaniyaga kirish", html)
        self.assertIn("sinov uchun", html)                                   # izoh kartada
        self.assertIn("sinov uchun", await self.companies_html("view=table"))
        # «Kirish» (next yo'q) — bosh sahifaga, cookie o'rnatiladi
        resp = await tenant_switch(second.id, next="", user=self.sa)
        self.assertEqual((resp.status_code, resp.headers["location"]), (303, "/retail-admin/"))
        self.assertIn(f"{ADMIN_TENANT_COOKIE}={second.id}", resp.headers["set-cookie"])
        # Yuqoridagi tanlovdan — shu bo'limda qoladi
        resp = await tenant_switch(second.id, next="/retail-admin/branches", user=self.sa)
        self.assertTrue(resp.headers["location"].startswith("/retail-admin/branches?msg="))
        # Topilmagan / faol emas — Kompaniyalar sahifasiga xato bilan
        resp = await tenant_switch(999999, next="", user=self.sa)
        self.assertTrue(resp.headers["location"].startswith("/retail-admin/companies?err="))
        self.assertNotIn("set-cookie", resp.headers)
        resp = await tenant_switch(second.id, next="", user=self.adm)
        self.assertIn("err=", resp.headers["location"])

    async def test_create_with_id_and_note_and_inactive_list(self):
        from apps.retail_admin.routes import company_create, tenant_create
        html = await self.companies_html()
        for needle in ('action="/retail-admin/companies/create"', 'name="tenant_id"', 'name="note"', "ID (ixtiyoriy)"):
            self.assertIn(needle, html)
        self.assertNotIn("Faol bo‘lmagan bazalar", html)

        real = self.tenancy.create_tenant
        calls = []

        async def create(name, tenant_id=None, db_url=None, note=None, scale_indexes=None,
                         business_type="RETAIL"):
            calls.append((name, tenant_id, note))
            return await real(name, tenant_id=tenant_id, db_url=await self.new_db("made"), note=note,
                              business_type=business_type)

        form = dict(inn="", base_url="", asl_belgi_token="", onec_id="", onec_login="", onec_password="",
                    monthly_price="", next_due_date="", business_type="RETAIL")
        with patch.object(self.tenancy, "create_tenant", create):
            async with self.tenancy.tenant_session(self.tid) as s:
                wanted = self.tid + 500
                resp = await company_create(name="Yangi market", tenant_id=str(wanted), note="  filial tarmog‘i ", session=s, user=self.sa, **form)
                self.assertTrue(resp.headers["location"].startswith("/retail-admin/companies?msg="), resp.headers["location"])
                # ID bo'sh — navbatdagi raqam, izohsiz (avvalgi forma shunday ishlagan)
                resp = await company_create(name="Oddiy market", tenant_id="", note="", session=s, user=self.sa, **form)
                self.assertIn("msg=", resp.headers["location"])
                # band ID va noto'g'ri ID — xato, kompaniya yaratilmaydi
                resp = await company_create(name="Takror", tenant_id=str(wanted), note="", session=s, user=self.sa, **form)
                self.assertIn("err=", resp.headers["location"])
                resp = await company_create(name="Xato", tenant_id="12a", note="", session=s, user=self.sa, **form)
                self.assertIn("err=", resp.headers["location"])
                resp = await company_create(name="Begona", tenant_id="", note="", session=s, user=self.adm, **form)
                self.assertIn("err=", resp.headers["location"])
            # Eski manzil ham ishlaydi — natija Kompaniyalar sahifasida
            resp = await tenant_create(name="Eski forma", tenant_id="", note="eski yo‘l", user=self.sa)
            self.assertTrue(resp.headers["location"].startswith("/retail-admin/companies?msg="))
        self.assertEqual(calls[:3], [("Yangi market", wanted, "filial tarmog‘i"), ("Oddiy market", None, None), ("Takror", wanted, None)])
        self.assertEqual(calls[-1], ("Eski forma", None, "eski yo‘l"))
        self.assertEqual(len(calls), 4)                                       # «12a» va begona foydalanuvchi yaratishgacha bormadi
        made = {t.name: t for t in await self.tenancy.list_tenants(active_only=False)}
        self.assertEqual((made["Yangi market"].id, made["Yangi market"].note), (wanted, "filial tarmog‘i"))
        self.assertNotIn("Takror", made)
        html = await self.companies_html()
        for needle in ("Yangi market", "Oddiy market", "Eski forma", "filial tarmog‘i", "eski yo‘l", made["Yangi market"].db_name):
            self.assertIn(needle, html)

        # Faol bo'lmagan baza (o'chirilgan) — ro'yxat ostida ma'lumot uchun, «Kirish»siz
        async with self.tenancy.control_session() as cs:
            await cs.execute(text("UPDATE tenants SET status = 'deleted', note = 'sinov: o‘chirildi' WHERE id = :i"), {"i": made["Oddiy market"].id})
            await cs.commit()
        await self.tenancy.refresh_tenants(force=True)
        html = await self.companies_html()
        tail = html.split("Faol bo‘lmagan bazalar", 1)[1]
        for needle in ("Oddiy market", "o‘chirilgan", "sinov: o‘chirildi", made["Oddiy market"].db_name):
            self.assertIn(needle, tail)
        self.assertNotIn(f'/retail-admin/tenants/{made["Oddiy market"].id}/switch', html)

    async def test_superadmin_login_lands_on_companies(self):
        from apps.retail_admin import routes
        found = SimpleNamespace(user=self.sa, blocked=None, superadmin=True, tenant_id=None)

        async def fake_auth(email, password, fcm):
            return found

        def login_req(cookie=""):
            r = M.req("/retail-admin/login")
            if cookie:
                r.scope["headers"] = [(b"host", b"market.test"), (b"cookie", cookie.encode())]
            return r

        with patch.object(routes, "authenticate_any", fake_auth):
            resp = await routes.login_submit(login_req(), email="root", password="x")
            self.assertEqual(resp.headers["location"], "/retail-admin/companies")           # hali kompaniya tanlanmagan
            resp = await routes.login_submit(login_req(f"{routes.ADMIN_TENANT_COOKIE}={self.tid}"), email="root", password="x")
            self.assertEqual(resp.headers["location"], "/retail-admin/")                    # avvalgi tanlov bor
            found = SimpleNamespace(user=self.adm, blocked=None, superadmin=False, tenant_id=self.tid)
            resp = await routes.login_submit(login_req(), email="admin", password="x")
            self.assertEqual(resp.headers["location"], "/retail-admin/")                    # oddiy admin — o'zgarmagan


for _name in [n for n in dir(M.CustomerPaymentsPageTests) if n.startswith("test_")]:
    setattr(TenantsPageRemovedTests, _name, None)


if __name__ == "__main__":
    unittest.main()
