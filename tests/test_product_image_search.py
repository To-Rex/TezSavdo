"""Tovar rasmini NOM bo'yicha qidirish (shtrix-kod bo'yicha topilmaganda ikkinchi bosqich) — admin panel.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_product_image_search.py' -v

Birlik: nomni so'zlarga ajratish va moslik bahosi (brend topilmasa jarima), so'rovlar, manbalar (Open Food Facts nom
qidiruvi; Brave — faqat kalit bo'lsa), manba xatosida to'xtatish, imzo, begona saytdan yuklab olish himoyasi (ichki
manzil, port, yo'naltirish, DNS). Route/vazifa (real PostgreSQL): tovar dialogida shtrix-kod topilmasa nom bo'yicha
nomzodlar; begona hostdagi rasm faqat server imzosi bilan qo'yiladi; ommaviy vazifada nom bo'yicha topilgani AUTO
rejimida ham o'zi qo'yilmaydi (tasdiq kutadi), shtrix-kodsiz tovarlar ham kiradi; bayroqsiz vazifa avvalgidek.
"""
import asyncio
import json
import os
import unittest
from unittest import mock
from urllib.parse import unquote

from sqlalchemy import select

from tests import test_product_image_jobs as J
from tests import test_product_image_lookup as L
from tests import test_products_attention as M
from tests.test_customer_payments_page import req

OFF_IMG = "https://images.openfoodfacts.org/images/products/544/900/001/1527/front_en.4.400.jpg"
SHOP_IMG = "https://shop.example.com/img/elak.jpg"


def off_hits(*hits):
    return json.dumps({"hits": list(hits), "count": len(hits)}).encode()


def fanta_hit():
    return {"code": "5449000011527", "product_name": "Fanta Orange", "brands": ["Fanta", "Coca-Cola"], "quantity": "1 l",
            "image_front_url": OFF_IMG, "image_front_small_url": OFF_IMG.replace(".400.", ".200.")}


def brave_results(*rows):
    return json.dumps({"type": "images", "results": [
        {"type": "image_result", "title": t, "url": page, "source": src, "thumbnail": {"src": thumb}, "properties": {"url": img}}
        for t, page, src, thumb, img in rows]}).encode()


def reset_gates():
    from apps.product import image_search as S
    for g in S._gates.values():
        g.reset()


class SearchUnitTests(unittest.IsolatedAsyncioTestCase):
    """Bazasiz testlar: markaziy bazaga murojaat qiladigan joylar (mahalliy rasm bazasi holati, internet qidiruvi
    sozlamasi) almashtiriladi — bu testlar hech qachon haqiqiy bazaga ulanmasin."""

    async def asyncSetUp(self):
        from apps.product import off_index, web_images
        reset_gates()
        web_images.invalidate()
        self._patches = [mock.patch.object(off_index, "status", new=mock.AsyncMock(return_value={"ready": False})),
                         mock.patch.object(web_images, "_load", new=mock.AsyncMock(return_value=None))]
        for p in self._patches:
            p.start()

    async def asyncTearDown(self):
        from apps.product import image_lookup, web_images
        for p in self._patches:
            p.stop()
        image_lookup.use_fetcher(None)
        web_images.invalidate()
        reset_gates()

    def test_name_parsing_and_match_score(self):
        from apps.product import image_search as S

        t = S.parse_name('SHOKOLAD "STROBAR" FISTASHKA 40G')
        self.assertEqual([(x.orig, x.generic, x.unit) for x in t],
                         [("shokolad", True, False), ("strobar", False, False), ("fistashka", True, False), ("40г", True, True)])
        self.assertEqual(S.brand_query(t), "strobar")
        self.assertEqual(S.web_queries(t), ["шоколад strobar фисташка 40г", "shokolad strobar fistashka 40г"])
        # To'g'ri tovar — yuqori; boshqa shokolad (brend yo'q) — jarima bilan chegaradan past
        self.assertGreaterEqual(S.match_score(t, "Шоколад Strobar фисташка 40 г"), 0.8)
        self.assertLess(S.match_score(t, "Дубайский шоколад фисташка 1+1 440 г"), S.MIN_SCORE)
        # O'zbekcha uslubdagi lotin yozuv: j → ж, x → х
        self.assertEqual((S.lat2cyr("knyajeskiy"), S.lat2cyr("sladonej"), S.lat2cyr("orex")), ("княжеский", "сладонеж", "орех"))
        k = S.parse_name('KONFETI "KNYAJESKIY" "KONTI" kg')
        self.assertEqual([x.orig for x in k], ["konfeti", "knyajeskiy", "konti"])            # "kg" — o'lchov so'zi, tashlanadi
        self.assertGreaterEqual(S.match_score(k, "Конфеты Konti Княжеские 1 кг"), 0.8)
        o = S.parse_name('JEVATELNAYA REZINKA "ORBIT" XXL BUBBLEMINT 20.4G')
        self.assertGreaterEqual(S.match_score(o, "Orbit XXL White Bubblemint жевательная резинка 20.4 г"), 0.8)
        self.assertLess(S.match_score(o, "Dirol жевательная резинка арбуз"), S.MIN_SCORE)
        # Nomda o'ziga xos so'z yo'q — moslik «o'rta»dan oshmaydi, Open Food Facts so'rovi yasalmaydi
        g = S.parse_name("Shokolad 100g")
        self.assertEqual(S.brand_query(g), "")
        self.assertLessEqual(S.match_score(g, "Шоколад молочный 100 г"), 0.55)
        self.assertEqual(S.match_score(t, ""), 0.0)
        self.assertEqual(S.parse_name(""), [])
        self.assertEqual((S.confidence(0.9), S.confidence(0.65), S.confidence(0.45)), ("HIGH", "MEDIUM", "LOW"))
        # Imzo — faqat aynan shu manzil uchun
        sig = S.sign(SHOP_IMG)
        self.assertTrue(S.verify(SHOP_IMG, sig))
        for bad in ("", None, sig[:-1] + ("0" if sig[-1] != "0" else "1"), object()):
            self.assertFalse(S.verify(SHOP_IMG, bad))
        self.assertFalse(S.verify(SHOP_IMG + "?x=1", sig))

    async def test_sources_ranking_and_pause(self):
        from apps.product import image_lookup
        from apps.product import image_search as S

        calls = []

        async def fake(url):
            calls.append(url)
            if url.startswith(S.OFF_SEARCH_URL):
                q = unquote(url.split("q=")[1].split("&")[0])
                if q == "fanta":
                    return 200, {}, off_hits(
                        fanta_hit(),
                        {"code": "1", "product_name": "Sprite", "brands": ["Sprite"], "image_front_url": OFF_IMG.replace("1527", "0001")},
                        {"code": "2", "product_name": "Fanta Lemon", "brands": "Fanta", "image_front_url": "https://evil.example.com/a.jpg"},
                        {"code": "3", "product_name": "Fanta no image"})
                return 200, {}, off_hits()
            if url.startswith(S.BRAVE_URL):
                return 200, {}, brave_results(
                    ("Fanta Orange 1L — do'kon", "https://shop.example.com/p/1", "shop.example.com", "https://imgs.search.brave.com/t1", "https://shop.example.com/img/fanta.jpg"),
                    ("Fanta ichki", "https://x.example.com/", "x.example.com", "https://imgs.search.brave.com/t2", "http://10.0.0.5/fanta.jpg"),
                    ("Pepsi 1L", "https://shop.example.com/p/2", "shop.example.com", "https://imgs.search.brave.com/t3", "https://shop.example.com/img/pepsi.jpg"))
            return 404, {}, b""
        image_lookup.use_fetcher(fake)

        with mock.patch.dict(os.environ, {S.BRAVE_KEY_ENV: ""}):
            self.assertFalse(S.web_enabled())
            self.assertEqual((S.providers(), S.providers(bulk=True)), (["off"], ["off"]))
            out = await S.search("Fanta 1L")
        self.assertEqual([c["name"] for c in out["candidates"]], ["Fanta Orange"], out)     # Sprite mos emas, begona host/rasmsiz yo'q
        c = out["candidates"][0]
        self.assertEqual((c["match"], c["source"], c["brand"], c["barcode"], c["confidence"]),
                         ("NAME", "openfoodfacts-name", "Fanta, Coca-Cola", "5449000011527", "HIGH"))
        self.assertNotIn("sig", c)                                                            # ruxsat etilgan host — imzo shart emas
        self.assertEqual(out["queries"], ["off: fanta"])
        self.assertFalse(any(u.startswith(S.BRAVE_URL) for u in calls))                       # kalit yo'q — Brave chaqirilmaydi

        calls.clear()
        with mock.patch.dict(os.environ, {S.BRAVE_KEY_ENV: "test-key"}):
            self.assertEqual((S.providers(), S.providers(bulk=True)), (["off", "web"], ["web"]))
            out = await S.search("Fanta 1L")
            bulk = await S.search("Fanta 1L", use=S.providers(bulk=True))
        names = [c["name"] for c in out["candidates"]]
        self.assertEqual(sorted(names), ["Fanta Orange", "Fanta Orange 1L — do'kon"])        # ichki IP va Pepsi tushib qoldi
        web = next(c for c in out["candidates"] if c["source"] == "brave")
        self.assertTrue(S.verify(web["image_url"], web["sig"]))
        self.assertEqual((web["thumb_url"], web["source_name"], web["page_url"]),
                         ("https://imgs.search.brave.com/t1", "shop.example.com", "https://shop.example.com/p/1"))
        self.assertEqual([c["source"] for c in bulk["candidates"]], ["brave"])                # ommaviy: faqat internet qidiruvi
        self.assertEqual(sum(u.startswith(S.OFF_SEARCH_URL) for u in calls), 1)

        # Manba limiti (429) — xato ro'yxatda, manba vaqtincha to'xtaydi va qayta chaqirilmaydi
        async def limited(url):
            calls.append(url)
            return 429, {}, b""
        image_lookup.use_fetcher(limited)
        calls.clear()
        with mock.patch.dict(os.environ, {S.BRAVE_KEY_ENV: ""}):
            first = await S.search("Fanta")
            second = await S.search("Fanta")
        self.assertEqual((first["candidates"], len(first["errors"]), len(calls)), ([], 1, 1))
        self.assertIn("to‘xtatilgan", second["errors"][0])
        self.assertEqual(len(calls), 1)
        # Noto'g'ri kalit — Brave darhol to'xtaydi, Open Food Facts ishlayveradi
        reset_gates()

        async def badkey(url):
            return (401, {}, b"") if url.startswith(S.BRAVE_URL) else await fake(url)
        image_lookup.use_fetcher(badkey)
        with mock.patch.dict(os.environ, {S.BRAVE_KEY_ENV: "wrong"}):
            out = await S.search("Fanta")
        self.assertEqual(([c["source"] for c in out["candidates"]], len(out["errors"])), (["openfoodfacts-name"], 1))
        self.assertIn("kaliti", out["errors"][0])
        self.assertTrue(S._gates["web"].paused())

    async def test_public_download_guards(self):
        from apps.product import image_lookup
        from apps.product import image_search as S

        hops = {"https://cdn.example.com/a.jpg": (302, {"location": "/b.jpg"}, b""),
                "https://cdn.example.com/b.jpg": (200, {"content-type": "image/png"}, L.png_bytes()),
                "https://cdn.example.com/inner.jpg": (302, {"location": "http://192.168.1.10/secret.jpg"}, b""),
                "https://cdn.example.com/loop.jpg": (302, {"location": "https://cdn.example.com/loop.jpg"}, b""),
                "https://cdn.example.com/page.jpg": (200, {"content-type": "text/html"}, b"<html>"),
                "https://cdn.example.com/empty.jpg": (200, {"content-type": "image/png"}, b"")}
        seen = []

        async def fake(url):
            seen.append(url)
            return hops.get(url, (404, {}, b""))
        image_lookup.use_fetcher(fake)

        self.assertEqual((await S.download_public("https://cdn.example.com/a.jpg"))[:4], b"\x89PNG")
        for bad in ("http://127.0.0.1/x.jpg", "https://localhost/x.jpg", "https://10.1.2.3/x.jpg", "https://[::1]/x.jpg",
                    "https://169.254.169.254/latest/meta-data", "https://[::ffff:10.0.0.1]/x.jpg", "https://2130706433/x.jpg",
                    "https://intranet/x.jpg", "https://printer.local/x.jpg", "https://db.internal/x.jpg",
                    "https://cdn.example.com:8443/x.jpg", "https://user:pw@cdn.example.com/x.jpg",
                    "ftp://cdn.example.com/x.jpg", "file:///etc/passwd", "", "not a url",
                    "https://cdn.example.com/inner.jpg", "https://cdn.example.com/loop.jpg",
                    "https://cdn.example.com/page.jpg", "https://cdn.example.com/empty.jpg", "https://cdn.example.com/missing.jpg"):
            with self.assertRaises(ValueError, msg=bad):
                await S.download_public(bad)
        self.assertNotIn("http://192.168.1.10/secret.jpg", seen)          # ichki manzilga so'rov umuman ketmadi
        self.assertFalse(any("127.0.0.1" in u or "169.254" in u for u in seen))
        self.assertTrue(S.public_url_ok("https://cdn.example.com/a.jpg") and S.public_url_ok("http://93.184.216.34/a.jpg"))

        # DNS: host ichki IP ga yechilsa (yoki javob aralash bo'lsa) — rad; ommaviy bo'lsa o'sha IP qaytadi
        loop = asyncio.get_running_loop()
        answers = {"good.example.com": ["93.184.216.34"], "mixed.example.com": ["93.184.216.34", "10.0.0.7"],
                   "rebind.example.com": ["127.0.0.1"], "v6.example.com": ["2606:2800:220:1:248:1893:25c8:1946"]}

        async def fake_dns(host, port, **_kw):
            if host not in answers:
                raise OSError("nxdomain")
            return [(2, 1, 6, "", (ip, port)) for ip in answers[host]]
        with mock.patch.object(loop, "getaddrinfo", new=fake_dns):
            self.assertEqual(await S._resolve_public("good.example.com", 443), "93.184.216.34")
            self.assertEqual(await S._resolve_public("v6.example.com", 443), "2606:2800:220:1:248:1893:25c8:1946")
            for host in ("mixed.example.com", "rebind.example.com", "nope.example.com"):
                with self.assertRaises(ValueError, msg=host):
                    await S._resolve_public(host, 443)
        # Ruxsat etilgan host — avvalgi yo'l (image_lookup.download), boshqasi — himoyalangan yo'l
        with mock.patch.object(image_lookup, "download", new=mock.AsyncMock(return_value=b"old")) as old:
            self.assertEqual(await S.download(OFF_IMG), b"old")
            self.assertEqual((await S.download("https://cdn.example.com/b.jpg"))[:4], b"\x89PNG")
            old.assert_awaited_once()


class SearchRouteTests(J.ImageJobTests):
    """Jami tovarlar: Alma (kod topiladi), Banan (kod topilmaydi), Choy (rasmi bor), Don va Fanta (shtrix-kodsiz),
    Elak (kod topilmaydi)."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        from apps.product import image_lookup
        from apps.product import image_search as S
        reset_gates()
        self.calls = []

        async def fake(url):
            self.calls.append(url)
            if "/api/v2/product/" in url:
                code = url.split("/api/v2/product/")[1].split(".json")[0]
                if "openfoodfacts.org" in url and code in self.found_codes:
                    return 200, {}, L.off_product(code, name=f"Tovar {code}")
                return 404, {}, b'{"status":0}'
            if url.startswith(S.OFF_SEARCH_URL):
                q = unquote(url.split("q=")[1].split("&")[0])
                return 200, {}, off_hits(fanta_hit()) if q == "fanta" else off_hits()
            if url.startswith(S.BRAVE_URL):
                q = unquote(url.split("q=")[1].split("&")[0])
                if q == "elak":
                    return 200, {}, brave_results(("Elak oshxona uchun", "https://shop.example.com/p/9", "shop.example.com",
                                                   "https://imgs.search.brave.com/e1", SHOP_IMG))
                return 200, {}, brave_results()
            if url.endswith(".400.jpg") or url == SHOP_IMG:
                return 200, {"content-type": "image/jpeg"}, L.png_bytes(500, 500)
            return 404, {}, b'{"status":0}'
        image_lookup.use_fetcher(fake)

    async def asyncTearDown(self):
        reset_gates()
        await super().asyncTearDown()

    async def test_dialog_falls_back_to_name_and_applies_signed_url(self):
        from apps.product import image_search as S
        from apps.product.models import Product
        from apps.retail_admin.routes import product_image_from_url, product_image_lookup

        await self.seed_jobs()
        # Shtrix-kodli va topiladigan tovar — avvalgidek shtrix-kod natijasi (nom qidiruvi parallel boshlanib, bekor qilinadi)
        async with self.tenancy.tenant_session(self.tid) as s:
            body = json.loads((await product_image_lookup(self.ids["Alma"], session=s, user=self.adm)).body)
        self.assertEqual((body["match"], body["hint"], len(body["candidates"]), body["via"]), ("BARCODE", "", 1, "api"))
        self.assertEqual(body["candidates"][0]["source"], "openfoodfacts")
        # Shtrix-kodsiz tovar — nom bo'yicha nomzod (Open Food Facts, imzosiz)
        async with self.tenancy.tenant_session(self.tid) as s:
            body = json.loads((await product_image_lookup(self.ids["Fanta"], session=s, user=self.adm)).body)
        self.assertEqual((body["match"], [c["name"] for c in body["candidates"]]), ("NAME", ["Fanta Orange"]))
        self.assertIn("shtrix-kod yo'q", body["hint"])
        self.assertEqual((body["candidates"][0]["score"], body["candidates"][0]["match"]), (1.0, "NAME"))
        # Hech narsa topilmadi — maslahat
        async with self.tenancy.tenant_session(self.tid) as s:
            body = json.loads((await product_image_lookup(self.ids["Elak"], session=s, user=self.adm)).body)
        self.assertEqual(body["candidates"], [])
        self.assertIn("nom bo'yicha", body["hint"])

        # Internet qidiruvi yoqilgan: shtrix-kod topilmagan Elak nomi bo'yicha begona saytdan topiladi — imzo bilan
        with mock.patch.dict(os.environ, {S.BRAVE_KEY_ENV: "test-key"}):
            async with self.tenancy.tenant_session(self.tid) as s:
                body = json.loads((await product_image_lookup(self.ids["Elak"], session=s, user=self.adm)).body)
        cand = body["candidates"][0]
        self.assertEqual((body["match"], cand["source"], cand["image_url"]), ("NAME", "brave", SHOP_IMG))
        self.assertIn("Shtrix-kod bo'yicha topilmadi", body["hint"])
        # Imzosiz / noto'g'ri imzo / boshqa manzilga imzo — rad, rasm yo'q
        for url, sig in ((SHOP_IMG, ""), (SHOP_IMG, "0" * 40), (SHOP_IMG + "?v=2", cand["sig"])):
            async with self.tenancy.tenant_session(self.tid) as s:
                resp = await product_image_from_url(self.ids["Elak"], url=url, sig=sig, back="list", next="", session=s, user=self.adm)
            self.assertIn("err=", resp.headers["location"], (url, sig))
        self.assertEqual(self.store.objects, {})
        # To'g'ri imzo — saqlanadi
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await product_image_from_url(self.ids["Elak"], url=SHOP_IMG, sig=cand["sig"], back="list", next="", session=s, user=self.adm)
        self.assertIn("msg=", resp.headers["location"])
        self.assertIn("shop.example.com", unquote(resp.headers["location"]))
        self.assertEqual(len(self.store.objects), 3)
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertIsNotNone((await s.get(Product, self.ids["Elak"])).image_updated_at)
        # Sahifa: qidiruv tugmasi shtrix-kodsiz tovar uchun ham ishlaydi
        html = await self.page_html()
        self.assertIn("lb.disabled = false", html)
        self.assertIn("['sig', c.sig || '']", html)

    async def test_job_name_search_waits_for_confirmation(self):
        from apps.product import image_jobs
        from apps.product import image_search as S
        from apps.product.models import ProductImageJobItem
        from apps.retail_admin import di
        from apps.retail_admin.product_image_job_pages import image_job_detail, image_jobs_page, image_jobs_start

        await self.seed_jobs()
        di._current_section.set("products")
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual(await image_jobs.count_candidates(s, self.tid), 3)                    # avvalgidek: faqat shtrix-kodli
            self.assertEqual(await image_jobs.count_candidates(s, self.tid, with_names=True), 5)   # + Don, Fanta
            html = (await image_jobs_page(req("/retail-admin/products/image-jobs"), session=s, user=self.adm)).body.decode()
        for needle in ('name="name_search"', 'data-codes="3"', 'data-names="5"', "Open Food Facts nom qidiruvi", "Internet qidiruvi", "Ulanmagan"):
            self.assertIn(needle, html)
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await image_jobs_start(mode="AUTO", category_id="", name_search="1", session=s, user=self.adm)
        self.assertIn("nom", unquote(resp.headers["location"]))
        job_id = int(resp.headers["location"].split("/image-jobs/")[1].split("?")[0])
        await self.wait_job(job_id)
        # Alma — shtrix-kod bo'yicha, darhol qo'yildi; Fanta — nom bo'yicha topildi, lekin O'ZI qo'yilmadi
        self.assertEqual(await self.items(job_id), {"Alma": "APPLIED", "Banan": "NOT_FOUND", "Don": "NOT_FOUND",
                                                    "Elak": "NOT_FOUND", "Fanta": "FOUND"})
        self.assertEqual(tuple(await self.job_row(job_id)), ("REVIEW", 5, 5, 2, 1, 3, 0))
        self.assertTrue(await self.image_set("Alma"))
        self.assertFalse(await self.image_set("Fanta"))
        self.assertFalse(any(u.startswith(S.BRAVE_URL) for u in self.calls))
        async with self.tenancy.tenant_session(self.tid) as s:
            html = (await image_job_detail(job_id, req(f"/retail-admin/products/image-jobs/{job_id}"), session=s, user=self.adm)).body.decode()
            item = (await s.execute(select(ProductImageJobItem).where(ProductImageJobItem.job_id == job_id,
                                                                      ProductImageJobItem.status == "FOUND"))).scalars().one()
        for needle in ("Nom bo‘yicha", "moslik 100%", "Fanta Orange", "topilmasa nom bo‘yicha ham", f'name="item_{item.id}"'):
            self.assertIn(needle, html)
        self.assertEqual((item.candidate["match"], item.candidate["source"]), ("NAME", "openfoodfacts-name"))
        self.assertIn("tekshirib tasdiqlang", item.message)
        # Admin tasdiqladi — qo'yiladi, vazifa tugaydi
        await image_jobs.apply(self.tid, job_id, [item.id], "admin")
        self.assertEqual((await self.items(job_id))["Fanta"], "APPLIED")
        self.assertEqual(tuple(await self.job_row(job_id)), ("DONE", 5, 5, 2, 2, 3, 0))
        self.assertTrue(await self.image_set("Fanta"))

    async def test_job_web_search_and_plain_job_unchanged(self):
        from apps.product import image_jobs
        from apps.product import image_search as S
        from apps.product.models import ProductImageJobItem

        await self.seed_jobs()
        # Bayroqsiz vazifa — avvalgidek: nom qidiruvi yo'q, shtrix-kodsizlar kirmaydi, AUTO → DONE
        async with self.tenancy.tenant_session(self.tid) as s:
            job = await image_jobs.start(s, tenant_id=self.tid, company_id=self.tid, mode="AUTO", category_id=None, created_by="admin")
        await self.wait_job(job.id)
        self.assertEqual(tuple(await self.job_row(job.id)), ("DONE", 3, 3, 1, 1, 2, 0))
        self.assertFalse(any(u.startswith((S.OFF_SEARCH_URL, S.BRAVE_URL)) for u in self.calls))

        # Internet qidiruvi yoqilgan REVIEW vazifa: ommaviyda faqat Brave; begona saytdagi rasm tasdiqdan keyin qo'yiladi
        self.calls.clear()
        with mock.patch.dict(os.environ, {S.BRAVE_KEY_ENV: "test-key"}):
            async with self.tenancy.tenant_session(self.tid) as s:
                job2 = await image_jobs.start(s, tenant_id=self.tid, company_id=self.tid, mode="REVIEW", category_id=None,
                                              created_by="admin", name_search=True)
            await self.wait_job(job2.id)
            self.assertEqual(await self.items(job2.id), {"Banan": "NOT_FOUND", "Don": "NOT_FOUND", "Elak": "FOUND", "Fanta": "NOT_FOUND"})
            self.assertEqual(tuple(await self.job_row(job2.id)), ("REVIEW", 4, 4, 1, 0, 3, 0))
            self.assertFalse(any(u.startswith(S.OFF_SEARCH_URL) for u in self.calls))
            self.assertTrue(any(u.startswith(S.BRAVE_URL) for u in self.calls))
            async with self.tenancy.tenant_session(self.tid) as s:
                item = (await s.execute(select(ProductImageJobItem).where(ProductImageJobItem.job_id == job2.id,
                                                                          ProductImageJobItem.status == "FOUND"))).scalars().one()
            self.assertEqual((item.candidate["source"], item.candidate["image_url"]), ("brave", SHOP_IMG))
            await image_jobs.apply(self.tid, job2.id, None, "admin")
        self.assertEqual((await self.items(job2.id))["Elak"], "APPLIED")
        self.assertEqual((await self.job_row(job2.id))[0], "DONE")
        self.assertTrue(await self.image_set("Elak"))


for _name in [n for n in dir(J.ImageJobTests) if n.startswith("test_")] + [n for n in dir(M.ProductsAttentionTests) if n.startswith("test_")]:
    if _name not in SearchRouteTests.__dict__:
        setattr(SearchRouteTests, _name, None)


if __name__ == "__main__":
    unittest.main()
