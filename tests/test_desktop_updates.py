"""«Dastur yangilanishlari»: kassa (`pos`), MXManager (`godex`) va MX Food (`food`) relizlari (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_desktop_updates.py' -v

MX Food (oshxona / restoran uchun Windows desktop) — uchinchi dastur: kassa bilan bir xil tartib (ZIP → MinIO, versiya
markaziy `desktop_app_versions` da, `GET /api/v1/app/version?app=food` public). Har dasturning relizlari alohida:
biriga yuklangan versiya boshqasiga ko'rinmaydi, bir xil raqam uchalasida ham bo'la oladi. Kassa kontrakti
o'zgarmagan: `app` berilmasa kassa, manzil `?app=` siz, obyekt kaliti `updates/app-<v>.zip`. MinIO o'rnida xotiradagi
soxta ombor — tarmoqqa so'rov ketmaydi.
"""
import hashlib
import io
import os
import unittest
import zipfile
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException, UploadFile
from pydantic import ValidationError
from sqlalchemy import select

from tests import test_customer_payments_page as M
from tests.test_customer_payments_page import req


#: ZIP ichidagi fayl sanasi — qat'iy. `writestr(nom, …)` joriy vaqtni yozadi: bir xil mazmun soniya
#: almashganda boshqa baytlar (va boshqa SHA-256) beradi va xeshni solishtiruvchi test tasodifan yiqilardi
ZIP_DATE = (2020, 1, 1, 0, 0, 0)


def zip_bytes(name: str = "app.exe", body: bytes = b"MZ-build") -> bytes:
    """Bir xil nom + mazmun → har doim bir xil baytlar (vaqtga bog'liq emas)."""
    info = zipfile.ZipInfo(name, date_time=ZIP_DATE)
    info.compress_type = zipfile.ZIP_STORED
    info.external_attr = 0o600 << 16           # `writestr(nom, …)` qo'yadigan ruxsat bilan bir xil
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(info, body)
    return buf.getvalue()


def upload_file(content: bytes, name: str = "build.zip") -> UploadFile:
    return UploadFile(file=io.BytesIO(content), filename=name)


class FakeMinio:
    """Xotiradagi ombor — `minio_storage` ning shu bo'limda ishlatiladigan funksiyalari o'rnida."""

    def __init__(self):
        self.objects: dict[str, bytes] = {}

    def upload_bytes(self, object_key, data, content_type="application/octet-stream"):
        self.objects[object_key] = bytes(data)
        return object_key

    def get_object_stat(self, object_key):
        return {"size": len(self.objects[object_key])} if object_key in self.objects else None

    def stream_object(self, object_key, chunk_size=1024 * 1024):
        yield self.objects[object_key]

    def file_exists(self, object_key):
        return object_key in self.objects

    def move_object(self, src_key, dst_key):
        if src_key not in self.objects:
            return False
        self.objects[dst_key] = self.objects.pop(src_key)
        return True


class RegistryUnitTests(unittest.TestCase):
    def test_zip_helper_does_not_depend_on_the_clock(self):
        """Test yordamchisi: bir xil mazmun — har doim bir xil baytlar (soniya almashsa ham)."""
        import time

        first = zip_bytes("mx_food.exe", b"food-3")
        later = time.localtime(time.time() + 3600)
        with patch.object(zipfile.time, "localtime", return_value=later):
            second = zip_bytes("mx_food.exe", b"food-3")
        self.assertEqual(first, second)
        with zipfile.ZipFile(io.BytesIO(first)) as z:
            self.assertEqual(z.getinfo("mx_food.exe").date_time, ZIP_DATE)
            self.assertEqual(z.read("mx_food.exe"), b"food-3")
            self.assertIsNone(z.testzip())

    def test_four_apps_and_their_tabs(self):
        from apps.desktop_update.models import (APP_FOOD, APP_GODEX, APP_KINDS, APP_MXBRIDGE, APP_POS,
                                                APP_TITLES)
        from apps.retail_admin.routes import DESKTOP_APP_TABS

        self.assertEqual((APP_POS, APP_GODEX, APP_FOOD, APP_MXBRIDGE), ("pos", "godex", "food", "mxbridge"))
        self.assertEqual(APP_KINDS, ("pos", "godex", "food", "mxbridge"))         # avvalgilar joyida, yangisi oxirida
        self.assertEqual(APP_TITLES, {"pos": "Kassa dasturi", "godex": "MXManager", "food": "MX Food",
                                      "mxbridge": "MXBridge (yuz terminali)"})
        # Sahifada har dasturga bitta tab — kalitlar ro'yxat bilan bir xil
        self.assertEqual([t["key"] for t in DESKTOP_APP_TABS], list(APP_KINDS))
        tabs = {t["key"]: t for t in DESKTOP_APP_TABS}
        self.assertEqual((tabs["pos"]["title"], tabs["pos"]["api"]), ("Kassa dasturi (Windows)", "GET /api/v1/app/version"))
        self.assertEqual((tabs["godex"]["title"], tabs["godex"]["api"]), ("MXManager", "GET /api/v1/app/version?app=godex"))
        self.assertEqual((tabs["food"]["title"], tabs["food"]["api"]), ("MX Food (Windows)", "GET /api/v1/app/version?app=food"))
        self.assertEqual((tabs["mxbridge"]["title"], tabs["mxbridge"]["api"]),
                         ("MXBridge (yuz terminali)", "GET /api/v1/app/version?app=mxbridge"))
        self.assertIn("pyinstaller", tabs["mxbridge"]["hint"])
        self.assertIn("flutter build windows", tabs["food"]["hint"])
        for t in DESKTOP_APP_TABS:
            self.assertTrue(t["hint"])

    def test_app_parameter(self):
        from apps.desktop_update.routes import app_kind
        from apps.retail_admin.routes import _desktop_app, _desktop_back

        for empty in (None, ""):                                                # eski kassa `app` yubormaydi
            self.assertEqual(app_kind(empty), "pos")
        self.assertEqual((app_kind("food"), app_kind(" FOOD "), app_kind("GoDex"), app_kind("pos")), ("food", "food", "godex", "pos"))
        for unknown in ("kitchen", "mxfood", "food2"):
            with self.assertRaises(HTTPException) as ctx:
                app_kind(unknown)
            self.assertEqual(ctx.exception.status_code, 400)
            self.assertIn("pos, godex, food", ctx.exception.detail)
        # Admin sahifa noma'lum qiymatda kassaga qaytadi (xato emas)
        self.assertEqual((_desktop_app("food"), _desktop_app("FOOD"), _desktop_app("kitchen"), _desktop_app(None)),
                         ("food", "food", "pos", "pos"))
        self.assertEqual((_desktop_back("pos"), _desktop_back("godex"), _desktop_back("food")),
                         ("/desktop-updates", "/desktop-updates?app=godex", "/desktop-updates?app=food"))

    def test_object_keys_and_file_names(self):
        from apps.desktop_update.routes import file_name_for, object_key_for
        from apps.retail_admin.routes import _desktop_file, _desktop_key

        self.assertEqual(object_key_for("pos", "1.8.21"), "updates/app-1.8.21.zip")       # kassa — avvalgidek
        self.assertEqual(object_key_for("godex", "2.0.0"), "updates/godex-2.0.0.zip")
        self.assertEqual(object_key_for("food", "1.0.0"), "updates/food-1.0.0.zip")
        for app, version in (("pos", "1.8.21"), ("godex", "2.0.0"), ("food", "1.0.0+re1")):
            row = SimpleNamespace(app=app, version=version)
            self.assertEqual(_desktop_key(app, version), object_key_for(app, version))    # panel va API bitta kalit
            self.assertEqual(_desktop_file(row), file_name_for(row))
        self.assertEqual(file_name_for(SimpleNamespace(app="food", version="1.0.0")), "food-1.0.0.zip")
        self.assertEqual(file_name_for(SimpleNamespace(app="pos", version="1.0.0")), "app-1.0.0.zip")

    def test_register_schema(self):
        from apps.desktop_update.schemas import VersionRegister

        self.assertEqual(VersionRegister(version="1.0.0", object_key="updates/app-1.0.0.zip").app, "pos")
        for app in ("pos", "godex", "food"):
            self.assertEqual(VersionRegister(app=app, version="1.0.0", object_key=f"updates/{app}-1.0.0.zip").app, app)
        for bad in ("kitchen", "FOOD", ""):
            with self.assertRaises(ValidationError):
                VersionRegister(app=bad, version="1.0.0", object_key="updates/x.zip")


@unittest.skipUnless(M.TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class DesktopUpdatesTests(M.CustomerPaymentsPageTests):
    # Asos klassdan faqat bazani tayyorlash olinadi — uning o'z testlari bu yerda qayta yurmaydi
    for _name in [n for n in dir(M.CustomerPaymentsPageTests) if n.startswith("test_")]:
        vars()[_name] = None
    del _name

    async def asyncSetUp(self):
        await super().asyncSetUp()
        from services import minio_storage
        from apps.user.models import UserType

        self.minio = FakeMinio()
        for name in ("upload_bytes", "get_object_stat", "stream_object", "file_exists", "move_object"):
            p = patch.object(minio_storage, name, getattr(self.minio, name))
            p.start()
            self.addCleanup(p.stop)
        # Manzil rejimi serverning .env iga bog'liq bo'lmasin: backend orqali (proxy), tashqi manzil berilmagan
        env = patch.dict(os.environ, {"UPDATES_URL_MODE": "proxy", "PUBLIC_BASE_URL": ""})
        env.start()
        self.addCleanup(env.stop)
        self.sa = SimpleNamespace(id=900, username="root", user_type=UserType.SUPERADMIN, company_id=None, admin_sections=None)

    async def api_upload(self, app, version, *, content=None, user=None, notes="", mandatory=False):
        from apps.desktop_update.routes import upload_desktop_app_version
        async with self.tenancy.control_session() as cs:
            return await upload_desktop_app_version(version=version, notes=notes, mandatory=mandatory, app=app,
                                                    file=upload_file(content or zip_bytes(body=f"{app}-{version}".encode())),
                                                    session=cs, current_user=user or self.sa)

    async def panel_upload(self, app, version, *, content=None, user=None, notes="", mandatory=""):
        from apps.retail_admin.routes import desktop_update_upload
        async with self.tenancy.control_session() as cs:
            return await desktop_update_upload(version=version, notes=notes, mandatory=mandatory, app=app,
                                               file=upload_file(content or zip_bytes(body=f"{app}-{version}".encode())),
                                               session=cs, user=user or self.sa)

    async def releases(self, app=None):
        from apps.desktop_update.models import DesktopAppVersion
        async with self.tenancy.control_session() as cs:
            q = select(DesktopAppVersion).order_by(DesktopAppVersion.id)
            if app:
                q = q.where(DesktopAppVersion.app == app)
            return (await cs.execute(q)).scalars().all()

    async def updates_page(self, query="", user=None):
        from apps.retail_admin.routes import desktop_updates_page
        async with self.tenancy.control_session() as cs:
            res = await desktop_updates_page(req("/retail-admin/desktop-updates", query), session=cs, user=user or self.sa)
        return res.body.decode()

    async def test_mx_food_release_reaches_the_app_and_only_it(self):
        """Dastur ko'radigan yo'l (haqiqiy HTTP): `GET /app/version?app=food` → versiya + yuklab olish manzili → ZIP.
        Kassa va MXManager relizlari alohida; kassa javobi va manzili o'zgarmagan."""
        import httpx

        import app as app_module

        food_zip = zip_bytes("mx_food.exe", b"food-build-1")
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app), base_url="https://market.test") as client:
            # Hali hech narsa e'lon qilinmagan
            for query in ("", "?app=food", "?app=godex"):
                self.assertEqual((await client.get(f"/api/v1/app/version{query}")).status_code, 404)
            self.assertEqual((await client.get("/api/v1/app/download?app=food")).status_code, 404)

            rec = await self.api_upload("food", "1.0.0", content=food_zip, notes="Birinchi reliz", mandatory=True)
            self.assertEqual((rec.app, rec.version, rec.object_key, rec.notes, rec.mandatory),
                             ("food", "1.0.0", "updates/food-1.0.0.zip", "Birinchi reliz", True))
            self.assertEqual(self.minio.objects["updates/food-1.0.0.zip"], food_zip)

            r = await client.get("/api/v1/app/version?app=food")                # token yo'q — public
            self.assertEqual(r.status_code, 200)
            # Avvalgi maydonlar o'zgarmagan; CR8 qo'shimchalari — reliz id, ZIP yig'indisi / hajmi, mahkamlangan manzil
            self.assertEqual(r.json(), {"app": "food", "version": "1.0.0", "notes": "Birinchi reliz", "mandatory": True,
                                        "url": "https://market.test/api/v1/app/download?app=food",
                                        "release_id": rec.id, "sha256": hashlib.sha256(food_zip).hexdigest(),
                                        "size_bytes": len(food_zip),
                                        "release_url": f"https://market.test/api/v1/app/download?app=food&release_id={rec.id}"})
            # MX Food relizi kassaga ham, MXManager'ga ham ko'rinmaydi
            self.assertEqual((await client.get("/api/v1/app/version")).status_code, 404)
            self.assertEqual((await client.get("/api/v1/app/version?app=pos")).status_code, 404)
            self.assertEqual((await client.get("/api/v1/app/version?app=godex")).status_code, 404)

            # Javobdagi manzildan ZIP — aynan yuklangan fayl
            r = await client.get("/api/v1/app/download?app=food")
            self.assertEqual((r.status_code, r.content), (200, food_zip))
            self.assertEqual(r.headers["content-type"], "application/zip")
            self.assertEqual(r.headers["content-disposition"], 'attachment; filename="food-1.0.0.zip"')
            self.assertEqual(r.headers["content-length"], str(len(food_zip)))

            # Kassa va MXManager o'z relizlari bilan; bir xil raqam (1.0.0) uchalasida ham bo'la oladi
            pos_zip, godex_zip = zip_bytes("kassa.exe", b"kassa-build"), zip_bytes("MXManager.exe", b"godex-build")
            await self.api_upload("pos", "1.0.0", content=pos_zip)
            await self.api_upload("godex", "1.0.0", content=godex_zip)
            pos_rec = await self.api_upload("pos", "1.8.21", content=pos_zip, notes="Tovar qidiruvi")
            r = await client.get("/api/v1/app/version")                          # eski kassa: `app` siz
            self.assertEqual(r.json(), {"app": "pos", "version": "1.8.21", "notes": "Tovar qidiruvi", "mandatory": False,
                                        "url": "https://market.test/api/v1/app/download",          # kassa manzili avvalgidek
                                        "release_id": pos_rec.id, "sha256": hashlib.sha256(pos_zip).hexdigest(),
                                        "size_bytes": len(pos_zip),
                                        "release_url": f"https://market.test/api/v1/app/download?release_id={pos_rec.id}"})
            self.assertEqual((await client.get("/api/v1/app/version?app=pos")).json()["version"], "1.8.21")
            self.assertEqual((await client.get("/api/v1/app/version?app=godex")).json()["url"],
                             "https://market.test/api/v1/app/download?app=godex")
            self.assertEqual((await client.get("/api/v1/app/version?app=food")).json()["version"], "1.0.0")
            self.assertEqual((await client.get("/api/v1/app/download")).content, pos_zip)
            self.assertEqual((await client.get("/api/v1/app/download?app=godex")).content, godex_zip)
            self.assertEqual((await client.get("/api/v1/app/download?app=food")).content, food_zip)
            self.assertEqual(sorted(self.minio.objects), ["updates/app-1.0.0.zip", "updates/app-1.8.21.zip",
                                                         "updates/food-1.0.0.zip", "updates/godex-1.0.0.zip"])

            # Yangi MX Food relizi — joriy bo'ladi; registrda harf katta-kichikligi farq qilmaydi
            await self.api_upload("food", "1.1.0", notes="Stol xaritasi")
            r = await client.get("/api/v1/app/version?app=FOOD")
            self.assertEqual((r.json()["version"], r.json()["mandatory"], r.json()["notes"]), ("1.1.0", False, "Stol xaritasi"))
            self.assertEqual((await client.get("/api/v1/app/version")).json()["version"], "1.8.21")   # kassa joyida

            # Noma'lum dastur — 400 (umumiy xato formati), kassaga tushib ketmaydi
            r = await client.get("/api/v1/app/version?app=kitchen")
            self.assertEqual(r.status_code, 400)
            self.assertIn("pos, godex, food", r.json()["detail"])
            self.assertEqual((await client.get("/api/v1/app/download?app=kitchen")).status_code, 400)

            # Tashqi manzil berilgan server (reverse-proxy ortida) — manzil o'shandan
            with patch.dict(os.environ, {"PUBLIC_BASE_URL": "https://market.mxsoft.uz/"}):
                self.assertEqual((await client.get("/api/v1/app/version?app=food")).json()["url"],
                                 "https://market.mxsoft.uz/api/v1/app/download?app=food")
                self.assertEqual((await client.get("/api/v1/app/version")).json()["url"],
                                 "https://market.mxsoft.uz/api/v1/app/download")

    async def test_api_rules_for_mx_food(self):
        """Yuklash / ro'yxatga olish / tarix — kassa bilan bir xil qoidalar, dastur kesimida."""
        from apps.desktop_update.routes import list_desktop_app_versions, register_desktop_app_version
        from apps.desktop_update.schemas import VersionRegister
        from apps.user.models import UserType

        admin = SimpleNamespace(id=self.adm.id, username="admin", user_type=UserType.ADMIN, company_id=self.tid)
        await self.api_upload("food", "1.0.0")
        # Takror raqam faqat shu dastur ichida rad etiladi
        with self.assertRaises(HTTPException) as ctx:
            await self.api_upload("food", "1.0.0")
        self.assertEqual((ctx.exception.status_code, ctx.exception.detail), (400, "Version 1.0.0 already exists"))
        await self.api_upload("pos", "1.0.0")
        # ZIP emas / bo'sh versiya / SUPERADMIN emas / noma'lum dastur
        for kwargs, code in (({"content": b"MZ not a zip"}, 400), ({"user": admin}, 403)):
            with self.assertRaises(HTTPException) as ctx:
                await self.api_upload("food", "1.0.1", **kwargs)
            self.assertEqual(ctx.exception.status_code, code)
        with self.assertRaises(HTTPException) as ctx:
            await self.api_upload("food", "   ")
        self.assertEqual(ctx.exception.status_code, 400)
        with self.assertRaises(HTTPException) as ctx:
            await self.api_upload("kitchen", "1.0.1")
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual([(r.app, r.version) for r in await self.releases()], [("food", "1.0.0"), ("pos", "1.0.0")])

        # CI faylni o'zi MinIO ga qo'ygan — faqat ro'yxatga olish
        self.minio.objects["updates/food-1.2.0.zip"] = zip_bytes()
        async with self.tenancy.control_session() as cs:
            rec = await register_desktop_app_version(
                VersionRegister(app="food", version="1.2.0", object_key="updates/food-1.2.0.zip", notes="CI"), session=cs, current_user=self.sa)
            self.assertEqual((rec.app, rec.version, rec.object_key), ("food", "1.2.0", "updates/food-1.2.0.zip"))
            with self.assertRaises(HTTPException) as ctx:                        # omborda yo'q fayl
                await register_desktop_app_version(
                    VersionRegister(app="food", version="1.3.0", object_key="updates/food-1.3.0.zip"), session=cs, current_user=self.sa)
            self.assertEqual(ctx.exception.status_code, 400)
            with self.assertRaises(HTTPException) as ctx:
                await register_desktop_app_version(
                    VersionRegister(app="food", version="1.2.0", object_key="updates/food-1.2.0.zip"), session=cs, current_user=self.sa)
            self.assertEqual(ctx.exception.detail, "Version 1.2.0 already exists")

            # Tarix: dastur bo'yicha filtr; berilmasa hammasi; ADMIN ham ko'radi
            history = await list_desktop_app_versions(session=cs, current_user=admin, include_deleted=False, skip=0, limit=100, app="food")
            self.assertEqual([(r.app, r.version) for r in history], [("food", "1.2.0"), ("food", "1.0.0")])
            everything = await list_desktop_app_versions(session=cs, current_user=self.sa, include_deleted=False, skip=0, limit=100, app=None)
            self.assertEqual([(r.app, r.version) for r in everything], [("food", "1.2.0"), ("pos", "1.0.0"), ("food", "1.0.0")])
            kassa = await list_desktop_app_versions(session=cs, current_user=self.sa, include_deleted=False, skip=0, limit=100, app="pos")
            self.assertEqual([(r.app, r.version) for r in kassa], [("pos", "1.0.0")])
            with self.assertRaises(HTTPException) as ctx:
                await list_desktop_app_versions(session=cs, current_user=self.sa, include_deleted=False, skip=0, limit=100, app="kitchen")
            self.assertEqual(ctx.exception.status_code, 400)

    async def test_admin_page_tab_and_upload(self):
        """Sahifada «MX Food (Windows)» tabi — kassa tabi kabi: ro'yxat, joriy versiya, «Yangi versiya yuklash»."""
        from urllib.parse import unquote

        html = await self.updates_page()                                                 # standart — kassa (avvalgidek)
        for label in ("Kassa dasturi (Windows)", "MXManager", "MX Food (Windows)"):
            self.assertIn(label, html)
        for href in ('href="/retail-admin/desktop-updates?app=pos"', 'href="/retail-admin/desktop-updates?app=godex"',
                     'href="/retail-admin/desktop-updates?app=food"'):
            self.assertIn(href, html)
        self.assertIn('<input type="hidden" name="app" value="pos">', html)
        self.assertIn("Kassa dasturi uchun hali versiya yuklanmagan", html)
        self.assertIn("GET /api/v1/app/version</span>", html)

        html = await self.updates_page("app=food")
        self.assertIn('<input type="hidden" name="app" value="food">', html)
        self.assertIn('data-back="/retail-admin/desktop-updates?app=food"', html)
        self.assertIn("MX Food — yangi versiya", html)
        self.assertIn("MX Food uchun hali versiya yuklanmagan", html)
        self.assertIn("GET /api/v1/app/version?app=food", html)
        self.assertIn("flutter build windows", html)
        self.assertIn("+ Yangi versiya yuklash", html)
        self.assertIn("Hali reliz yo'q", html.replace("&#39;", "'"))

        # Yuklash — kassa formasi bilan bir xil yo'l; orqaga MX Food tabiga qaytadi
        food_zip = zip_bytes("mx_food.exe", b"panel-build")
        res = await self.panel_upload("food", "1.2.0", content=food_zip, notes="  Oshxona ekrani  ", mandatory="1")
        self.assertEqual(res.status_code, 303)
        location = unquote(res.headers["location"])
        self.assertTrue(location.startswith("/retail-admin/desktop-updates?app=food&msg=MX Food 1.2.0 yuklandi"), location)
        row = (await self.releases("food"))[0]
        self.assertEqual((row.app, row.version, row.object_key, row.notes, row.mandatory, row.deleted_at),
                         ("food", "1.2.0", "updates/food-1.2.0.zip", "Oshxona ekrani", True, None))
        self.assertEqual(self.minio.objects["updates/food-1.2.0.zip"], food_zip)

        # Rad etiladiganlar: takror, ZIP emas, bo'sh versiya, SUPERADMIN emas — hech narsa yozilmaydi
        for kwargs, text in (({}, "allaqachon mavjud"), ({"content": b"not a zip"}, "Fayl ZIP arxiv emas"),
                             ({"user": self.adm}, "Faqat SUPERADMIN reliz chiqara oladi")):
            version = "1.2.0" if not kwargs else "1.2.1"
            res = await self.panel_upload("food", version, **kwargs)
            location = unquote(res.headers["location"])
            self.assertTrue(location.startswith("/retail-admin/desktop-updates?app=food&err="), location)
            self.assertIn(text, location)
        res = await self.panel_upload("food", "  ")
        self.assertIn("Versiya kiritilmadi", unquote(res.headers["location"]))
        self.assertEqual(len(await self.releases()), 1)

        # Kassa va MXManager o'z tabida, avvalgi manzillari bilan
        res = await self.panel_upload("pos", "1.8.21")
        self.assertTrue(unquote(res.headers["location"]).startswith("/retail-admin/desktop-updates?msg=Kassa dasturi 1.8.21 yuklandi"))
        res = await self.panel_upload("godex", "2.0.0")
        self.assertTrue(unquote(res.headers["location"]).startswith("/retail-admin/desktop-updates?app=godex&msg=MXManager 2.0.0 yuklandi"))
        self.assertEqual([(r.app, r.object_key) for r in await self.releases()],
                         [("food", "updates/food-1.2.0.zip"), ("pos", "updates/app-1.8.21.zip"), ("godex", "updates/godex-2.0.0.zip")])

        # MX Food tabi: faqat o'z relizi, joriy versiya nishoni; boshqa tablar yorlig'ida o'z versiyasi
        html = await self.updates_page("app=food")
        table = html.split("<table>", 1)[1].split("</table>", 1)[0]
        self.assertIn("<b>1.2.0</b>", table)
        self.assertNotIn("1.8.21", table)
        self.assertNotIn("2.0.0", table)
        self.assertIn("updates/food-1.2.0.zip", table)
        self.assertIn("Oshxona ekrani", table)
        self.assertIn('<span class="badge b-ok">joriy</span>', table)
        self.assertIn('<span class="badge b-bad">majburiy</span>', table)
        self.assertIn("Joriy: 1.2.0", html)
        self.assertIn("MX Food: 1 ta reliz", html)
        for version in ("1.8.21", "2.0.0", "1.2.0"):                             # tab yorliqlaridagi versiyalar
            self.assertIn(f">{version}</span>", html)
        kassa = await self.updates_page()
        kassa_table = kassa.split("<table>", 1)[1].split("</table>", 1)[0]
        self.assertIn("<b>1.8.21</b>", kassa_table)
        self.assertNotIn("1.2.0", kassa_table)
        self.assertIn("Kassa dasturi: 1 ta reliz", kassa)

        # ADMIN: ko'radi (ro), yuklash tugmasi va formasi yo'q
        html = await self.updates_page("app=food", user=self.adm)
        self.assertIn("<b>1.2.0</b>", html)
        self.assertNotIn("+ Yangi versiya yuklash", html)
        self.assertNotIn('id="release-upload-form"', html)

    async def test_release_lifecycle_for_mx_food(self):
        """Tahrirlash, olib qo'yish (arxiv), tiklash, qayta joriy qilish, panel orqali yuklab olish — MX Food relizida."""
        from urllib.parse import unquote

        from apps.retail_admin import routes as R
        from apps.retail_admin.diagnostics import check_desktop

        first, second = zip_bytes(body=b"food-1.0.0"), zip_bytes(body=b"food-1.1.0")
        await self.panel_upload("food", "1.0.0", content=first)
        await self.panel_upload("food", "1.1.0", content=second)
        await self.panel_upload("pos", "1.8.21")
        old, new = await self.releases("food")

        async with self.tenancy.control_session() as cs:
            res = await R.desktop_update_edit(new.id, notes="Tuzatildi", mandatory="1", session=cs, user=self.sa)
            self.assertEqual(unquote(res.headers["location"]), "/retail-admin/desktop-updates?app=food&msg=Saqlandi")
            res = await R.desktop_update_edit(new.id, notes="x", mandatory="", session=cs, user=self.adm)
            self.assertIn("Faqat SUPERADMIN", unquote(res.headers["location"]))
        new = (await self.releases("food"))[1]
        self.assertEqual((new.notes, new.mandatory), ("Tuzatildi", True))

        async with self.tenancy.control_session() as cs:                         # paneldan yuklab olish
            res = await R.desktop_update_download(old.id, session=cs, user=self.adm)
            self.assertEqual(res.headers["content-disposition"], 'attachment; filename="food-1.0.0.zip"')
            self.assertEqual(b"".join([chunk async for chunk in res.body_iterator]), first)

        # Joriy relizni olib qo'yish: ZIP arxivga, dastur oldingi versiyani oladi
        async with self.tenancy.control_session() as cs:
            res = await R.desktop_update_delete(new.id, session=cs, user=self.sa)
            location = unquote(res.headers["location"])
            self.assertTrue(location.startswith("/retail-admin/desktop-updates?app=food&msg=1.1.0 ro'yxatdan olindi"), location)
        archive = f"updates/archive/food-1.1.0-{new.id}.zip"
        self.assertEqual(self.minio.objects[archive], second)
        self.assertNotIn("updates/food-1.1.0.zip", self.minio.objects)
        self.assertEqual((await self.releases("food"))[1].object_key, archive)
        html = await self.updates_page("app=food")
        self.assertIn("Joriy: 1.0.0", html)
        self.assertIn("Olib qo'yilganlar (1)", html.replace("&#39;", "'"))
        self.assertNotIn("Olib qo'yilganlar", (await self.updates_page()).replace("&#39;", "'"))     # kassa tabida olib qo'yilgan yo'q
        async with self.tenancy.control_session() as cs:
            from apps.desktop_update.routes import _latest
            self.assertEqual((await _latest(cs, "food")).version, "1.0.0")
            self.assertEqual((await _latest(cs)).version, "1.8.21")              # kassa joyida

        # O'sha raqam qayta yuklanishi mumkin; shunda eskisini tiklab bo'lmaydi
        await self.panel_upload("food", "1.1.0", content=zip_bytes(body=b"food-1.1.0-again"))
        async with self.tenancy.control_session() as cs:
            res = await R.desktop_update_restore(new.id, session=cs, user=self.sa)
            self.assertIn("qayta yuklangan", unquote(res.headers["location"]))
            again = (await self.releases("food"))[2]
            await R.desktop_update_delete(again.id, session=cs, user=self.sa)
        async with self.tenancy.control_session() as cs:
            res = await R.desktop_update_restore(new.id, session=cs, user=self.sa)
            self.assertEqual(unquote(res.headers["location"]), "/retail-admin/desktop-updates?app=food&msg=1.1.0 tiklandi")
        restored = (await self.releases("food"))[1]
        self.assertEqual((restored.deleted_at, restored.object_key), (None, "updates/food-1.1.0.zip"))
        self.assertEqual(self.minio.objects["updates/food-1.1.0.zip"], second)

        # Eski relizni qayta joriy qilish (rollback) — o'sha ZIP, yangi yozuv, faqat MX Food ichida
        async with self.tenancy.control_session() as cs:
            res = await R.desktop_update_republish(old.id, session=cs, user=self.sa)
            self.assertEqual(unquote(res.headers["location"]), "/retail-admin/desktop-updates?app=food&msg=1.0.0 qayta joriy qilindi")
        latest = (await self.releases("food"))[-1]
        self.assertEqual((latest.app, latest.version, latest.object_key), ("food", "1.0.0+re1", "updates/food-1.0.0.zip"))
        self.assertEqual([(r.app, r.version) for r in await self.releases("pos")], [("pos", "1.8.21")])

        # «Tizim holati» kartasida uchala dastur
        async with self.tenancy.control_session() as cs:
            check = await check_desktop(cs)
        self.assertEqual(check.title, "Dastur relizlari (kassa, MXManager, MX Food, MXBridge)")
        base = "Kassa dasturi 1.8.21 · MXManager: yo'q · MX Food 1.0.0+re1 · MXBridge (yuz terminali): yo'q"
        self.assertEqual(check.summary, base + " · majburiy" if latest.mandatory else base)

    async def test_release_integrity_cr8(self):
        """CR8: SHA-256 / hajm (yuklash, ro'yxatga olish, qayta joriy qilish, eski yozuvni fonda to'ldirish) va aynan shu
        relizga mahkamlangan yuklab olish (`release_id`); `release_id` siz yuklab olish — avvalgidek joriy reliz."""
        import httpx

        import app as app_module
        from apps.desktop_update.models import DesktopAppVersion
        from apps.desktop_update.routes import register_desktop_app_version
        from apps.desktop_update.schemas import VersionRegister
        from apps.retail_admin import routes as R

        v1, v2 = zip_bytes("mx_food.exe", b"food-1"), zip_bytes("mx_food.exe", b"food-2")
        sha = lambda b: hashlib.sha256(b).hexdigest()  # noqa: E731
        first = await self.api_upload("food", "1.0.0", content=v1)
        self.assertEqual((first.sha256, first.size_bytes), (sha(v1), len(v1)))
        await self.panel_upload("food", "1.1.0", content=v2)                                  # panel orqali ham
        second = (await self.releases("food"))[-1]
        self.assertEqual((second.sha256, second.size_bytes), (sha(v2), len(v2)))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app), base_url="https://market.test") as client:
            info = (await client.get("/api/v1/app/version?app=food")).json()
            self.assertEqual((info["release_id"], info["sha256"], info["size_bytes"]), (second.id, sha(v2), len(v2)))
            # Mahkamlangan manzil — o'sha fayl; yangi reliz chiqsa ham o'zgarmaydi
            pinned = info["release_url"].replace("https://market.test", "")
            self.assertEqual(pinned, f"/api/v1/app/download?app=food&release_id={second.id}")
            await self.api_upload("food", "1.2.0", content=zip_bytes("mx_food.exe", b"food-3"))
            r = await client.get(pinned)
            self.assertEqual((r.status_code, r.content, r.headers["content-disposition"]), (200, v2, 'attachment; filename="food-1.1.0.zip"'))
            self.assertEqual((await client.get(f"/api/v1/app/download?app=food&release_id={first.id}")).content, v1)
            self.assertEqual(sha((await client.get("/api/v1/app/download?app=food")).content), sha(zip_bytes("mx_food.exe", b"food-3")))
            # Boshqa dastur nomi bilan / yo'q / olib qo'yilgan — 404
            self.assertEqual((await client.get(f"/api/v1/app/download?release_id={second.id}")).status_code, 404)       # bu kassaniki emas
            self.assertEqual((await client.get("/api/v1/app/download?app=food&release_id=999999")).status_code, 404)
            async with self.tenancy.control_session() as cs:
                await R.desktop_update_delete(second.id, session=cs, user=self.sa)
            r = await client.get(pinned)
            self.assertEqual(r.status_code, 404)
            self.assertIn("Release not found or withdrawn", r.json()["detail"])

            # Qayta joriy qilingan nusxa — o'sha fayl, o'sha yig'indi
            async with self.tenancy.control_session() as cs:
                await R.desktop_update_republish(first.id, session=cs, user=self.sa)
            again = (await self.releases("food"))[-1]
            self.assertEqual((again.version, again.sha256, again.size_bytes), ("1.0.0+re1", sha(v1), len(v1)))

            # CI ro'yxatga olgan fayl — ombordagi faylning o'zidan
            ci = zip_bytes("mx_food.exe", b"food-ci")
            self.minio.objects["updates/food-2.0.0.zip"] = ci
            async with self.tenancy.control_session() as cs:
                rec = await register_desktop_app_version(VersionRegister(app="food", version="2.0.0", object_key="updates/food-2.0.0.zip"),
                                                         session=cs, current_user=self.sa)
            self.assertEqual((rec.sha256, rec.size_bytes), (sha(ci), len(ci)))

            # Eski (CR8 dan oldingi) yozuv: birinchi so'rovda null, fonda to'ladi, keyingisida bor
            old = zip_bytes("MXManager.exe", b"godex-old")
            self.minio.objects["updates/godex-0.9.zip"] = old
            async with self.tenancy.control_session() as cs:
                cs.add(DesktopAppVersion(app="godex", version="0.9", object_key="updates/godex-0.9.zip"))
                await cs.commit()
            r = (await client.get("/api/v1/app/version?app=godex")).json()
            self.assertEqual((r["version"], r["sha256"], r["size_bytes"]), ("0.9", None, None))
            r = (await client.get("/api/v1/app/version?app=godex")).json()
            self.assertEqual((r["sha256"], r["size_bytes"]), (sha(old), len(old)))
            self.assertEqual(r["url"], "https://market.test/api/v1/app/download?app=godex")                  # eski manzil o'zgarmagan

        # Tarixda ham
        async with self.tenancy.control_session() as cs:
            from apps.desktop_update.routes import list_desktop_app_versions
            hist = await list_desktop_app_versions(session=cs, current_user=self.sa, include_deleted=True, skip=0, limit=100, app="food")
        self.assertTrue(all(h.sha256 and h.size_bytes for h in hist))


if __name__ == "__main__":
    unittest.main()
