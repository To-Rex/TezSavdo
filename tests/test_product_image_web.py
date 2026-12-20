"""Internet bo'yicha rasm qidiruvi (`apps/product/web_images.py`) — sozlama, provayderlar, saralash.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_product_image_web.py' -v

Birlik (bazasiz): Serper javobini o'qish, yaroqsiz manbalar (fotobank/retsept/ijtimoiy tarmoq), kichik va banner
rasmlar tashlanadi, do'kon rasmi oldinda, oxirgi urinish — shtrix-kod bo'yicha so'rov, ichki `2…` kod so'ralmaydi.
Real PostgreSQL: SUPERADMIN kalitni admin paneldan kiritadi (rad etilgan kalit saqlanmaydi, kalit shifrlangan),
yoqish/o'chirish/o'chirib tashlash, har so'rov sanaladi, kunlik limit tugasa qidiruv to'xtaydi, sinov yo'li (JSON),
sahifa kartasi; ommaviy vazifada topilmagan tovar internetdan topilib tasdiq kutadi; `.env` kaliti avvalgidek.
"""
import json
import os
import time
import unittest
from types import SimpleNamespace
from unittest import mock
from urllib.parse import unquote

from sqlalchemy import select, text

from tests import test_product_image_jobs as J
from tests import test_product_image_lookup as L
from tests import test_products_attention as M
from tests.test_customer_payments_page import req

SHOP_IMG = "https://images.uzum.uz/abc123/original.jpg"


def serper(*rows):
    return json.dumps({"images": [
        {"title": t, "imageUrl": img, "imageWidth": w, "imageHeight": h, "thumbnailUrl": "https://encrypted-tbn0.gstatic.com/images?q=" + str(i),
         "source": dom, "domain": dom, "link": f"https://{dom}/p/{i}", "position": i + 1}
        for i, (t, img, w, h, dom) in enumerate(rows)]}).encode()


def q_of(url):
    return unquote(url.split("q=")[1].split("&")[0])


def reset():
    from apps.product import image_search as S
    from apps.product import off_index, web_images
    for g in S._gates.values():
        g.reset()
    web_images.invalidate()
    off_index.invalidate()


class WebUnitTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from apps.product import off_index, web_images
        from config import tenancy
        reset()
        self.row = {"provider": "serper", "key": "k-123456789012", "hint": "k-12…9012", "enabled": True, "daily_limit": 0,
                    "used_today": 0, "used_date": None, "total_used": 0, "last_ok_at": None, "last_error": "", "last_error_at": None,
                    "updated_by": "root"}
        self._patches = [mock.patch.object(off_index, "status", new=mock.AsyncMock(return_value={"ready": False})),
                         mock.patch.object(web_images, "_load", new=mock.AsyncMock(return_value=self.row)),
                         mock.patch.object(web_images, "_note", new=mock.AsyncMock()),
                         mock.patch.dict(os.environ, {web_images.BRAVE_KEY_ENV: ""})]
        for p in self._patches:
            p.start()
        web_images._cache.update(key=str(tenancy.control_engine.url), at=time.monotonic(), row=self.row)

    async def asyncTearDown(self):
        from apps.product import image_lookup
        for p in self._patches:
            p.stop()
        image_lookup.use_fetcher(None)
        reset()

    async def test_serper_results_filters_order_and_barcode_query(self):
        from apps.product import image_lookup
        from apps.product import image_search as S
        from apps.product import web_images as W

        self.assertEqual((W.site_kind("https://i.pinimg.com/x.jpg", "https://ru.pinterest.com/pin/1"), W.site_kind("https://images.uzum.uz/a.jpg"),
                          W.site_kind("https://cdn.example.com/a.jpg", "https://gotovim.ru/r/1"), W.site_kind("https://cdn.example.com/a.jpg")),
                         ("BLOCKED", "SHOP", "BLOCKED", ""))
        self.assertEqual((S.web_barcode(["2000123456789", "20002868", "4650062773853"]), S.web_barcode(["20010021"]), S.web_barcode([])),
                         ("4650062773853", "", ""))
        calls = []

        async def fake(url):
            calls.append(url)
            assert url.startswith(W.SERPER_URL), url
            q = q_of(url)
            if q == "4650062773853":                       # shtrix-kod bo'yicha so'rov — do'kon sahifasi topiladi
                return 200, {}, serper(("Конфеты Картошка Сладонеж 1 кг", SHOP_IMG, 800, 800, "uzum.uz"))
            if "strobar" in q:
                return 200, {}, serper(
                    ("Шоколад Strobar фисташка 40 г", "https://cdn.example.com/strobar.jpg", 600, 600, "example.com"),
                    ("Шоколад Strobar фисташка 40г — Uzum", "https://images.uzum.uz/s1/original.jpg", 700, 700, "uzum.uz"),
                    ("Strobar фисташка шоколад — pin", "https://i.pinimg.com/s.jpg", 700, 700, "pinterest.com"),
                    ("Strobar шоколад фисташка 40г mini", "https://cdn.example.com/tiny.jpg", 120, 120, "example.com"),
                    ("Strobar шоколад фисташка 40г banner", "https://cdn.example.com/banner.jpg", 1600, 400, "example.com"),
                    ("Дубайский шоколад фисташка", "https://cdn.example.com/dubai.jpg", 800, 800, "example.com"),
                    ("Strobar ichki", "http://192.168.0.5/s.jpg", 800, 800, "example.com"))
            return 200, {}, serper()
        image_lookup.use_fetcher(fake)

        self.assertEqual((S.web_enabled(), S.providers(), S.providers(bulk=True)), (True, ["off", "web"], ["web"]))
        out = await S.search('SHOKOLAD "STROBAR" FISTASHKA 40G', use=["web"], barcodes=["4780029512116"])
        # Do'kon rasmi oldinda; pinterest, kichik, banner, boshqa brend va ichki manzil — yo'q
        self.assertEqual([c["image_url"] for c in out["candidates"]], ["https://images.uzum.uz/s1/original.jpg", "https://cdn.example.com/strobar.jpg"], out)
        c = out["candidates"][0]
        self.assertEqual((c["source"], c["source_name"], c["shop"], c["match"], c["width"]), ("serper", "uzum.uz", True, "NAME", 700))
        self.assertTrue(S.verify(c["image_url"], c["sig"]) and c["thumb_url"].startswith("https://encrypted-tbn0.gstatic.com/"))
        self.assertEqual(len(calls), 1)                                   # mos kelgani topildi — keyingi so'rovlar ketmadi
        self.assertIn("gl=uz", calls[0])

        # Nom bo'yicha hech narsa yo'q → oxirgi urinish shtrix-kod; natija nom bilan solishtiriladi
        calls.clear()
        out = await S.search('KONFETI "KARTOSHKA" "SLADONEJ" kg', use=["web"], barcodes=["20002594", "4650062773853"])
        self.assertEqual([q_of(u) for u in calls], ['конфеты kartoshka sladonej', 'konfeti kartoshka sladonej', '4650062773853'])
        self.assertEqual([(c["image_url"], c["confidence"]) for c in out["candidates"]], [(SHOP_IMG, "HIGH")])
        # Kunlik limit tugagan — so'rov ketmaydi, sabab xatoda
        calls.clear()
        self.row.update(daily_limit=5, used_today=5, used_date=__import__("datetime").date.today())
        out = await S.search("Fanta 1L", use=["web"])
        self.assertEqual((out["candidates"], calls), ([], []))
        self.assertIn("kunlik limit tugadi", out["errors"][0])


class WebSettingsTests(J.ImageJobTests):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        from apps.product import image_lookup
        from apps.product import web_images as W
        reset()
        self.calls = []
        self.bad_keys = False

        async def fake(url):
            self.calls.append(url)
            if url.startswith(W.SERPER_URL):
                if self.bad_keys:
                    return 403, {}, b'{"message":"Unauthorized."}'
                if q_of(url) == "elak":
                    return 200, {}, serper(("Elak oshxona uchun", SHOP_IMG, 800, 800, "uzum.uz"))
                return 200, {}, serper()
            if url.startswith(W.BRAVE_URL):
                return 200, {}, json.dumps({"results": []}).encode()
            if url == SHOP_IMG or url.endswith(".400.jpg"):
                return 200, {"content-type": "image/jpeg"}, L.png_bytes(500, 500)
            if "/api/v2/product/" in url and "openfoodfacts.org" in url and url.split("/api/v2/product/")[1].split(".json")[0] in self.found_codes:
                return 200, {}, L.off_product(url.split("/api/v2/product/")[1].split(".json")[0])
            return 404, {}, b'{"status":0}'
        image_lookup.use_fetcher(fake)
        self._env = mock.patch.dict(os.environ, {W.BRAVE_KEY_ENV: ""})
        self._env.start()

    async def asyncTearDown(self):
        self._env.stop()
        reset()
        await super().asyncTearDown()

    async def test_settings_usage_limit_and_bulk_job(self):
        from apps.apikey.service import decrypt_key
        from apps.product import image_jobs
        from apps.product import image_search as S
        from apps.product import web_images as W
        from apps.product.models import ProductImageJobItem
        from apps.retail_admin import di
        from apps.retail_admin.product_image_job_pages import (image_jobs_page, image_web_remove, image_web_save, image_web_test,
                                                               image_web_toggle)
        from apps.user.models import UserType

        await self.seed_jobs()
        di._current_section.set("products")
        root = SimpleNamespace(id=1, company_id=self.tid, user_type=UserType.SUPERADMIN, username="root", branch_id=None)

        async def page(user, query=""):
            async with self.tenancy.tenant_session(self.tid) as s:
                return (await image_jobs_page(req("/retail-admin/products/image-jobs", query), session=s, user=user)).body.decode()

        html = await page(self.adm)
        for needle in ("Internet qidiruvi", "Ulanmagan", "Mahalliy tovarlar", "SUPERADMIN ulaydi"):
            self.assertIn(needle, html)
        self.assertNotIn("/products/image-jobs/web/save", html)                               # sozlash faqat SUPERADMIN ga
        html = await page(root)
        for needle in ('action="/retail-admin/products/image-jobs/web/save"', 'value="serper"', 'value="brave"', 'name="daily_limit"', "serper.dev"):
            self.assertIn(needle, html)

        # Faqat SUPERADMIN; rad etilgan kalit saqlanmaydi (dialog xato bilan qayta ochiladi)
        self.assertIn("err=", (await image_web_save(provider="serper", api_key="k", daily_limit="10", user=self.adm)).headers["location"])
        self.bad_keys = True
        resp = await image_web_save(provider="serper", api_key="wrong-key-000000", daily_limit="10", user=root)
        self.assertIn("dlg=web", resp.headers["location"])
        self.assertIn("qabul qilinmadi", unquote(resp.headers["location"]))
        self.assertIn('id="dlg-web"', await page(root, "dlg=web&err=Kalit"))
        self.assertFalse((await W.config(force=True))["configured"])
        self.assertIn("err=", (await image_web_save(provider="google", api_key="x", daily_limit="1", user=root)).headers["location"])
        self.assertIn("err=", (await image_web_save(provider="serper", api_key="", daily_limit="1", user=root)).headers["location"])
        # To'g'ri kalit — shifrlangan holda saqlanadi, qidiruv yoqiladi
        self.bad_keys = False
        resp = await image_web_save(provider="serper", api_key="  sk-live-1234567890  ", daily_limit="3", user=root)
        self.assertIn("msg=", resp.headers["location"])
        cfg = await W.config(force=True)
        self.assertEqual((cfg["enabled"], cfg["provider"], cfg["source"], cfg["daily_limit"], cfg["left"], cfg["hint"], cfg["used_today"]),
                         (True, "serper", "db", 3, 3, "sk-l…7890", 0))                         # tekshiruv so'rovi sanalmaydi
        async with self.tenancy.control_session() as s:
            enc = (await s.execute(text("SELECT api_key_enc FROM image_web_search WHERE id = 1"))).scalar()
        self.assertNotIn("sk-live", enc)
        self.assertEqual(decrypt_key(enc), "sk-live-1234567890")
        html = await page(root)
        for needle in ("Yoqilgan · Serper", "sk-l…7890", "bugun 0 / 3", "Sinab ko‘rish", 'id="dlg-web-test"'):
            self.assertIn(needle, html)
        self.assertNotIn("sk-live-1234567890", html)
        self.assertIn("butun internet — Serper", await page(self.adm))
        # Kalitni qayta yozmasdan limitni o'zgartirish
        self.assertIn("msg=", (await image_web_save(provider="serper", api_key="", daily_limit="2", user=root)).headers["location"])
        self.assertEqual((await W.config(force=True))["daily_limit"], 2)

        # Sinov yo'li: faqat SUPERADMIN; so'rovlar sanaladi
        self.assertEqual((await image_web_test(q="Elak", barcode="", user=self.adm)).status_code, 403)
        self.assertEqual((await image_web_test(q="", barcode="", user=root)).status_code, 400)
        body = json.loads((await image_web_test(q="Elak", barcode="", user=root)).body)
        self.assertEqual(([c["image_url"] for c in body["candidates"]], body["used_today"], body["left"], body["provider"]),
                         ([SHOP_IMG], 1, 1, "Serper — Google rasmlari"))
        async with self.tenancy.control_session() as s:
            self.assertEqual(tuple((await s.execute(text("SELECT used_today, total_used FROM image_web_search"))).one()), (1, 1))

        # Ommaviy vazifa: Elak shtrix-kod bo'yicha topilmadi → internetdan topildi, tasdiq kutadi; keyin limit tugaydi
        async with self.tenancy.tenant_session(self.tid) as s:
            job = await image_jobs.start(s, tenant_id=self.tid, company_id=self.tid, mode="AUTO", category_id=None,
                                         created_by="admin", name_search=True)
        await self.wait_job(job.id)
        items = await self.items(job.id)
        self.assertEqual(items["Alma"], "APPLIED")
        self.assertFalse(await self.image_set("Elak"))                                         # o'zi qo'yilmaydi
        cfg = await W.config(force=True)
        self.assertEqual((cfg["used_today"], cfg["left"]), (2, 0))                              # limit: 2 ta so'rov
        async with self.tenancy.tenant_session(self.tid) as s:
            rows = {r.product_id: r for r in (await s.execute(select(ProductImageJobItem).where(ProductImageJobItem.job_id == job.id))).scalars().all()}
        limited = [r for r in rows.values() if r.status == "NOT_FOUND" and r.message and "limit" in r.message]
        self.assertTrue(limited, {self.ids_rev()[k]: (v.status, v.message) for k, v in rows.items()})
        self.assertIn("kunlik limit tugadi", await page(root))
        if items["Elak"] == "FOUND":
            self.assertEqual((rows[self.ids["Elak"]].candidate["source"], rows[self.ids["Elak"]].candidate["image_url"]), ("serper", SHOP_IMG))
            await image_jobs.apply(self.tid, job.id, None, "admin")
            self.assertTrue(await self.image_set("Elak"))

        # O'chirish / yoqish / kalitni o'chirib tashlash
        self.assertIn("err=", (await image_web_toggle(enabled="0", user=self.adm)).headers["location"])
        await image_web_toggle(enabled="0", user=root)
        cfg = await W.config(force=True)
        self.assertEqual((cfg["enabled"], cfg["configured"], S.web_enabled()), (False, True, False))
        self.assertIn("O‘chirilgan", await page(root))
        await image_web_toggle(enabled="1", user=root)
        self.assertTrue((await W.config(force=True))["enabled"])
        await image_web_remove(user=root)
        cfg = await W.config(force=True)
        self.assertEqual((cfg["enabled"], cfg["configured"]), (False, False))
        self.assertIn("err=", (await image_web_toggle(enabled="1", user=root)).headers["location"])
        # Avvalgi yo'l saqlangan: `.env` kaliti (Brave) — markaziy sozlama bo'lmasa ishlaydi, hisoblagichsiz
        with mock.patch.dict(os.environ, {W.BRAVE_KEY_ENV: "env-key-1234567"}):
            cfg = await W.config(force=True)
            self.assertEqual((cfg["enabled"], cfg["provider"], cfg["source"], cfg["left"]), (True, "brave", "env", None))
            self.assertIn("server sozlamasidan", await page(root))

    def ids_rev(self):
        return {v: k for k, v in self.ids.items()}


for _name in [n for n in dir(J.ImageJobTests) if n.startswith("test_")] + [n for n in dir(M.ProductsAttentionTests) if n.startswith("test_")]:
    if _name not in WebSettingsTests.__dict__:
        setattr(WebSettingsTests, _name, None)


if __name__ == "__main__":
    unittest.main()
