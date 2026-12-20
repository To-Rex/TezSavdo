"""Kompaniya logotipi: tekshirish (bazasiz) va saqlash → mijoz API (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_company_logo.py' -v

Rasm turi mazmun (magic bytes) bo'yicha: PNG/JPEG/WEBP/GIF; SVG, bo'sh va 2 MB dan katta — 400.
Saqlash markaziy `tenant_logos` + `tenants.logo_updated_at`; `links_for` → `logo_url` (versiya bilan);
public `GET /mobile/companies/{id}/logo` rasm, ETag, 304; o'chirish → 404 va `logo_url` null.
"""
import os
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"\x00" * 64
GIF = b"GIF89a" + b"\x00" * 64
SVG = b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"


class LogoValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = patch.dict(os.environ, {
            "CONTROL_DATABASE_URL": os.environ.get("CONTROL_DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x"),
            "PYTHON_DOTENV_DISABLED": "1",
        })
        cls.env.start()

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()

    def test_detect_mime(self):
        from apps.company.logo import detect_mime

        self.assertEqual(detect_mime(PNG), "image/png")
        self.assertEqual(detect_mime(JPEG), "image/jpeg")
        self.assertEqual(detect_mime(WEBP), "image/webp")
        self.assertEqual(detect_mime(GIF), "image/gif")
        self.assertIsNone(detect_mime(SVG))
        self.assertIsNone(detect_mime(b""))
        self.assertIsNone(detect_mime(b"RIFF\x00\x00\x00\x00WAVE"))   # RIFF, lekin WEBP emas

    def test_validate_rejects_bad_input(self):
        from apps.company.logo import LOGO_MAX_BYTES, validate_logo

        self.assertEqual(validate_logo(PNG), "image/png")
        for bad, needle in ((b"", "bo'sh"), (SVG, "PNG, JPEG"), (PNG + b"\x00" * LOGO_MAX_BYTES, "juda katta")):
            with self.assertRaises(HTTPException) as ctx:
                validate_logo(bad)
            self.assertEqual(ctx.exception.status_code, 400)
            self.assertIn(needle, ctx.exception.detail)

    def test_logo_url_and_public_base(self):
        from datetime import datetime
        from apps.company.logo import logo_url, public_base

        self.assertIsNone(logo_url(5, None, "https://x"))
        when = datetime(2026, 10, 29, 12, 0, 0)
        self.assertEqual(logo_url(5, when, "https://x"), f"https://x/api/v1/mobile/companies/5/logo?v={int(when.timestamp())}")
        self.assertTrue(logo_url(5, when).startswith("/api/v1/mobile/companies/5/logo?v="))   # nisbiy
        with patch.dict(os.environ, {"PUBLIC_BASE_URL": "https://market.mxsoft.uz/"}):
            self.assertEqual(public_base(None), "https://market.mxsoft.uz")
        with patch.dict(os.environ, {"PUBLIC_BASE_URL": ""}):
            req = SimpleNamespace(headers={"x-forwarded-proto": "https", "host": "market.mxsoft.uz"},
                                  url=SimpleNamespace(scheme="http", netloc="127.0.0.1:8002"))
            self.assertEqual(public_base(req), "https://market.mxsoft.uz")
            self.assertEqual(public_base(None), "")


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class CompanyLogoTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {
            "CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
            "PYTHON_DOTENV_DISABLED": "1",
            "PUBLIC_BASE_URL": "https://market.test",
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401

        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases: list[str] = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tenant = await tenancy.create_tenant("Lola Market", db_url=await self.new_db("tenant"))
        self.tid = self.tenant.id
        from apps.customer.control_models import CustomerAccount, CustomerCompanyLink

        async with tenancy.control_session() as cs:
            account = CustomerAccount(phone="+998901234567", name="Demo")
            cs.add(account)
            await cs.flush()
            cs.add(CustomerCompanyLink(account_id=account.id, tenant_id=self.tid, customer_id=1, status="ACTIVE"))
            await cs.commit()
            self.account_id = account.id

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag: str) -> str:
        name = f"test_logo_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def control_tables(self) -> set:
        async with self.tenancy.control_engine.connect() as conn:
            return {r[0] for r in (await conn.execute(text(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"))).all()}

    async def test_schema_save_links_serve_and_delete(self):
        from apps.company import logo as svc
        from apps.customer.mobile_routes import company_logo_image
        from apps.customer.mobile_service import links_for

        self.assertIn("tenant_logos", await self.control_tables())
        async with self.tenancy.control_engine.connect() as conn:
            cols = {r[0] for r in (await conn.execute(text(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'tenants'"))).all()}
        self.assertIn("logo_updated_at", cols)

        # Logotip yo'q: links_for null, rasm 404
        async with self.tenancy.control_session() as cs:
            links = await links_for(cs, self.account_id, "https://market.test")
            self.assertIsNone(links[0]["logo_url"])
            with self.assertRaises(HTTPException) as ctx:
                await company_logo_image(self.tid, SimpleNamespace(headers={}), cs)
            self.assertEqual(ctx.exception.status_code, 404)

        # Yuklash
        async with self.tenancy.control_session() as cs:
            row = await svc.save_logo(cs, self.tid, PNG, file_name="logo.png", uploaded_by="sa")
            self.assertEqual((row.mime, row.size), ("image/png", len(PNG)))
        self.assertIsNotNone(self.tenancy.cached_tenants()[self.tid].logo_updated_at)   # kesh yangilandi

        async with self.tenancy.control_session() as cs:
            links = await links_for(cs, self.account_id, "https://market.test")
            url = links[0]["logo_url"]
            self.assertTrue(url.startswith(f"https://market.test/api/v1/mobile/companies/{self.tid}/logo?v="))
            urls = await svc.logo_urls(cs, [self.tid, 999], "")
            self.assertEqual(set(urls), {self.tid})
            self.assertTrue(urls[self.tid].startswith(f"/api/v1/mobile/companies/{self.tid}/logo?v="))

            resp = await company_logo_image(self.tid, SimpleNamespace(headers={}), cs)
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.body, PNG)
            self.assertEqual(resp.media_type, "image/png")
            etag = resp.headers["etag"]
            self.assertEqual(resp.headers["cache-control"], "public, max-age=86400")
            cached = await company_logo_image(self.tid, SimpleNamespace(headers={"if-none-match": etag}), cs)
            self.assertEqual(cached.status_code, 304)

        # Almashtirish — versiya o'zgaradi
        async with self.tenancy.control_session() as cs:
            await svc.save_logo(cs, self.tid, JPEG, file_name="logo.jpg", uploaded_by="sa")
            resp = await company_logo_image(self.tid, SimpleNamespace(headers={}), cs)
            self.assertEqual(resp.media_type, "image/jpeg")
            self.assertNotEqual(resp.headers["etag"], etag)
            n = (await cs.execute(text("SELECT count(*) FROM tenant_logos"))).scalar()
            self.assertEqual(int(n), 1)
            with self.assertRaises(HTTPException):
                await svc.save_logo(cs, self.tid, SVG)               # SVG rad etiladi, mavjud logotip qoladi
            with self.assertRaises(HTTPException) as ctx:
                await svc.save_logo(cs, 999, PNG)                    # yo'q kompaniya
            self.assertEqual(ctx.exception.status_code, 404)

        # O'chirish
        async with self.tenancy.control_session() as cs:
            self.assertTrue(await svc.delete_logo(cs, self.tid))
            self.assertFalse(await svc.delete_logo(cs, self.tid))
            links = await links_for(cs, self.account_id)
            self.assertIsNone(links[0]["logo_url"])
            with self.assertRaises(HTTPException):
                await company_logo_image(self.tid, SimpleNamespace(headers={}), cs)
        self.assertIsNone(self.tenancy.cached_tenants()[self.tid].logo_updated_at)


if __name__ == "__main__":
    unittest.main()
