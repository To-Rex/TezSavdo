"""Mahalliy rasm bazasi (`apps/product/off_index.py`) — Open Food Facts oilasi eksportidan tez qidiruv indeksi.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_product_image_base.py' -v

Birlik: eksport qatorlarini o'qish (faqat rasmli, shtrix-kodi to'g'ri, o'z hostidagi), tsquery bo'laklari, kod
variantlari. Real PostgreSQL (markaziy baza): yuklash → READY; shtrix-kod bo'yicha (bosh nolli/nolsiz), nom bo'yicha
(lotin yozuv → kirill nom, so'z o'zagi, defis); qayta yuklash bazani almashtiradi; asosiy manba yiqilsa yoki qator
kam kelsa eski baza joyida; qo'shimcha manba xatosi yuklashni to'xtatmaydi; bekor qilish. Qidiruv bilan birga: baza
yuklangan bo'lsa tovar dialogi va ommaviy vazifa TARMOQSIZ ishlaydi (API chaqirilmaydi), nom bo'yicha topilgani
tasdiq kutadi; baza yo'q bo'lsa — avvalgi yo'l. Sahifa: holat kartasi, yuklash faqat SUPERADMIN.
"""
import gzip
import io
import json
import unittest
from types import SimpleNamespace
from unittest import mock

from sqlalchemy import text

from tests import test_product_image_jobs as J
from tests import test_product_image_lookup as L
from tests import test_products_attention as M
from tests.test_customer_payments_page import req

HEADER = ["code", "url", "creator", "product_name", "generic_name", "quantity", "brands", "countries_en", "image_url", "image_small_url", "extra"]
OFF = "https://images.openfoodfacts.org/images/products/"
OBF = "https://images.openbeautyfacts.org/images/products/"


def export(*rows) -> bytes:
    lines = ["\t".join(HEADER)] + ["\t".join(str(r.get(h, "")) for h in HEADER) for r in rows]
    return gzip.compress(("\n".join(lines) + "\n").encode())


def row(code, name, brands="", qty="", img=None, base=OFF):
    path = f"{code[:3]}/{code[3:]}/front_en.4.400.jpg"
    return {"code": code, "product_name": name, "brands": brands, "quantity": qty,
            "image_url": (base + path) if img is None else img, "image_small_url": base + path.replace(".400.", ".200.")}


FOOD = [row("5449000011527", "Fanta Orange", "Fanta, Coca-Cola", "1 l"),
        row("4600495586766", "Конфеты Княжеские", "Konti / Конти", "1 кг"),
        row("46196613", "Orbit XXL Bubblemint", "Wrigley's", "20.4 g"),
        row("7613033134272", "KitKat Mini Barre au chocolat", "Nestlé, Kit kat mini", "350 g"),
        row("4650062773853", "Конфеты Картошка", "Сладонеж", "1 кг"),
        row("1111111111111", "No image product", "X", img=""),
        row("2222222222222", "Foreign image host", "X", img="https://evil.example.com/a.jpg"),
        row("abc", "Bad code", "X"), row("123", "Short code", "X")]
BEAUTY = [row("3600542525725", "Elseve Shampoo", "L'Oréal", "400 ml", base=OBF)]


def sources(names=("off", "obf")):
    all_ = {"off": ("off", "Open Food Facts", "mem://off", "images.openfoodfacts.org"),
            "obf": ("obf", "Open Beauty Facts", "mem://obf", "images.openbeautyfacts.org")}
    return tuple(all_[n] for n in names)


def opener(files):
    def open_(url):
        data = files[url]
        if isinstance(data, Exception):
            raise data
        return io.BytesIO(data), len(data)
    return open_


class ParseUnitTests(unittest.TestCase):
    def test_parse_rows_query_parts_and_code_variants(self):
        from apps.product import image_search as S
        from apps.product import off_index as X

        rows = list(X.parse_rows(io.BytesIO(export(*FOOD)), "off"))
        self.assertEqual([r[0] for r in rows], ["5449000011527", "4600495586766", "46196613", "7613033134272", "4650062773853"])
        self.assertEqual(rows[0], ("5449000011527", "off", "Fanta Orange", "Fanta, Coca-Cola", "1 l", "544/9000011527/front_en.4.400.jpg"))
        self.assertEqual(list(X.parse_rows(io.BytesIO(export(*FOOD)), "obf")), [])                 # boshqa manba hosti — olinmaydi
        with self.assertRaises(ValueError):
            list(X.parse_rows(io.BytesIO(gzip.compress(b"a\tb\tc\n1\t2\t3\n")), "off"))
        c = X._candidate("off", "5449000011527", "Fanta Orange", "Fanta", "1 l", "544/9000011527/front_en.4.400.jpg")
        self.assertEqual((c["image_url"], c["thumb_url"], c["source"], c["source_name"]),
                         (OFF + "544/9000011527/front_en.4.400.jpg", OFF + "544/9000011527/front_en.4.200.jpg", "openfoodfacts", "Open Food Facts"))
        self.assertIsNone(X._candidate("off", "1", "x", "", "", "https://evil.example.com/a.jpg"))
        self.assertEqual(X.code_variants("0046196613"), ["0046196613", "46196613", "000046196613", "0000046196613", "00000046196613"])
        self.assertEqual(X.code_variants("012345678905")[:3], ["012345678905", "12345678905", "0012345678905"])
        self.assertEqual((X._lexemes("княжеский"), X._lexemes("konti"), X._lexemes("xxl"), X._lexemes("kit-kat")),
                         ("княжеск:*", "kont:*", "xxl", "(kitk:* | (kit & kat))"))
        self.assertEqual(X._lexemes("!!!"), "")
        t = S.parse_name("KONFETI KNYAJESKIY KONTI kg")
        self.assertEqual(X._group([t[1].orig, t[1].ru, t[1].en]), "(knyajesk:* | княжеск:*)")


class BaseTests(J.ImageJobTests):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        from apps.product import image_lookup
        from apps.product import off_index as X
        X.invalidate()
        self.net = []
        inner = image_lookup._fetcher

        async def counting(url):
            self.net.append(url)
            return await inner(url)
        image_lookup.use_fetcher(counting)

    async def asyncTearDown(self):
        from apps.product import off_index as X
        X.invalidate()
        await super().asyncTearDown()

    async def fill(self, food=FOOD, beauty=BEAUTY, **kw):
        from apps.product import off_index as X
        return await X.load(sources=sources(), opener=opener({"mem://off": export(*food), "mem://obf": export(*beauty)}), **kw)

    async def test_load_lookup_and_reload(self):
        from apps.product import image_search as S
        from apps.product import off_index as X

        st = await X.status(force=True)
        self.assertEqual((st["ready"], st["status"], st["rows"]), (False, "NONE", 0))            # yuklanmagan — API yo'li
        self.assertEqual(await self.fill(by="root"), {"status": "READY", "rows": 6, "message": "Open Food Facts 5; Open Beauty Facts 1"})
        st = await X.status(force=True)
        self.assertEqual((st["ready"], st["status"], st["rows"], st["running"], st["started_by"]), (True, "READY", 6, False, "root"))
        self.assertIsNotNone(st["finished_at"])

        # Shtrix-kod: bosh nolsiz kiritilgan kod bazadagi nolli yozuvni topadi; tartib — berilgan kodlar tartibida
        got = await X.by_barcodes(["0046196613", "5449000011527", "9999999999999", "12"])
        self.assertEqual([c["barcode"] for c in got], ["46196613", "5449000011527"])
        self.assertEqual((got[0]["name"], got[0]["brand"], got[0]["quantity"], got[0]["source"]), ("Orbit XXL Bubblemint", "Wrigley's", "20.4 g", "openfoodfacts"))
        self.assertTrue(got[0]["thumb_url"].endswith(".200.jpg") and "CC BY-SA" in got[0]["license"])
        self.assertEqual([c["source"] for c in await X.by_barcodes(["3600542525725"])], ["openbeautyfacts"])
        self.assertEqual(await X.by_barcodes([]), [])

        # Nom: lotin yozuvdagi katalog nomi kirill nomli tovarni topadi (o'zak bo'yicha), defisli brend, internetsiz
        self.net.clear()
        for name, want in (('KONFETI "KNYAJESKIY" "KONTI" kg', "Конфеты Княжеские"), ("KANFETI KIT-KAT MINI", "KitKat Mini Barre au chocolat"),
                           ('KONFETI "KARTOSHKA" "SLADONEJ" kg', "Конфеты Картошка"), ("Fanta apelsin 1L", "Fanta Orange")):
            out = await S.search(name, use=["off"])
            self.assertEqual([c["name"] for c in out["candidates"]][:1], [want], (name, out))
            c = out["candidates"][0]
            self.assertEqual((c["match"], c["source"]), ("NAME", "openfoodfacts-name"))
            self.assertGreaterEqual(c["score"], S.GOOD_SCORE, name)
            self.assertNotIn("sig", c)
            self.assertTrue(out["queries"][0].startswith("local:"))
        self.assertEqual((await S.search("SHOKOLAD STROBAR FISTASHKA 40G", use=["off"]))["candidates"], [])
        self.assertEqual((await S.search("Shokolad 100g", use=["off"]))["candidates"], [])       # o'ziga xos so'z yo'q
        self.assertEqual(self.net, [])                                                             # birorta tarmoq so'rovi ketmadi

        # Qayta yuklash bazani to'liq almashtiradi
        self.assertEqual((await self.fill(food=FOOD[:1], beauty=[]))["rows"], 1)
        self.assertEqual(await X.by_barcodes(["46196613"]), [])
        self.assertEqual(len(await X.by_barcodes(["5449000011527"])), 1)
        async with self.tenancy.control_session() as s:
            names = {r[0] for r in (await s.execute(text("SELECT indexname FROM pg_indexes WHERE tablename = 'off_products'"))).all()}
            self.assertEqual(names, {"off_products_pkey", "ix_off_products_fts"})
            self.assertIsNone((await s.execute(text("SELECT to_regclass('off_products_load')"))).scalar())

    async def test_failed_and_cancelled_load_keeps_old_base(self):
        from apps.product import off_index as X

        await self.fill()
        # Asosiy manba yiqildi — eski baza joyida, qidiruv ishlayveradi
        res = await X.load(sources=sources(), opener=opener({"mem://off": OSError("connection reset"), "mem://obf": export(*BEAUTY)}))
        self.assertEqual(res["status"], "FAILED")
        st = await X.status(force=True)
        self.assertEqual((st["status"], st["ready"], st["rows"]), ("FAILED", True, 6))
        self.assertIn("connection reset", st["message"])
        self.assertEqual(len(await X.by_barcodes(["5449000011527"])), 1)
        # Uzilgan yuklab olish (qator juda kam) — almashtirilmaydi
        res = await self.fill(food=FOOD[:1], min_rows=3)
        self.assertEqual(res["status"], "FAILED")
        self.assertEqual(len(await X.by_barcodes(["46196613"])), 1)
        # Qo'shimcha manba yiqilsa — asosiy bilan davom etadi, xabarda aytiladi
        res = await X.load(sources=sources(), opener=opener({"mem://off": export(*FOOD), "mem://obf": OSError("boom")}))
        self.assertEqual((res["status"], res["rows"]), ("READY", 5))
        self.assertIn("Open Beauty Facts yuklanmadi", res["message"])
        # Buzuq fayl
        res = await X.load(sources=sources(("off",)), opener=opener({"mem://off": gzip.compress(b"a\tb\n1\t2\n")}))
        self.assertEqual(res["status"], "FAILED")
        self.assertTrue((await X.status(force=True))["ready"])
        # To'xtab qolgan yuklash (jarayon o'lgan) — «bekor qilish» holatni tozalaydi, baza joyida
        async with self.tenancy.control_session() as s:
            await s.execute(text("UPDATE off_index_state SET status = 'RUNNING', heartbeat_at = now() - interval '20 minutes' WHERE id = 1"))
            await s.commit()
        st = await X.status(force=True)
        self.assertEqual((st["running"], st["stale"], st["ready"]), (False, True, True))
        await X.request_cancel()
        st = await X.status(force=True)
        self.assertEqual((st["status"], st["stale"], st["ready"]), ("READY", False, True))
        # Ketayotgan yuklash paytida ikkinchisi boshlanmaydi
        async with self.tenancy.control_session() as s:
            await s.execute(text("UPDATE off_index_state SET status = 'RUNNING', heartbeat_at = now() WHERE id = 1"))
            await s.commit()
        with self.assertRaises(ValueError):
            await X.start("root")

    async def test_search_and_jobs_use_local_base_without_network(self):
        from apps.product import image_jobs
        from apps.product import image_search as S
        from apps.product.models import Product, ProductBarcode
        from apps.retail_admin.routes import product_image_lookup

        await self.seed_jobs()      # Alma 5449000000996, Banan 4780000000001, Choy (rasmli), Elak 4780000000002; Don, Fanta — kodsiz
        async with self.tenancy.tenant_session(self.tid) as s:
            (await s.get(Product, self.ids["Don"])).name = 'KONFETI "KNYAJESKIY" "KONTI" kg'
            s.add(ProductBarcode(product_id=self.ids["Banan"], barcode="46196613"))
            await s.commit()

        # Baza yo'q — avvalgi yo'l (API): tarmoq so'rovlari ketadi
        async with self.tenancy.tenant_session(self.tid) as s:
            body = json.loads((await product_image_lookup(self.ids["Alma"], session=s, user=self.adm)).body)
        self.assertEqual((body["match"], body["via"], len(body["candidates"])), ("BARCODE", "api", 1))
        self.assertTrue(any("/api/v2/product/" in u for u in self.net))

        await self.fill()
        self.net.clear()
        # Dialog: shtrix-kod mahalliy bazadan — darhol, tarmoqsiz
        async with self.tenancy.tenant_session(self.tid) as s:
            body = json.loads((await product_image_lookup(self.ids["Banan"], session=s, user=self.adm)).body)
        self.assertEqual((body["match"], body["via"], body["hint"]), ("BARCODE", "local", ""))
        self.assertEqual([c["name"] for c in body["candidates"]], ["Orbit XXL Bubblemint"])
        self.assertEqual(body["checked"], ["4780000000001", "46196613"])
        self.assertEqual(self.net, [])
        # Dialog: shtrix-kodsiz tovar — nom bo'yicha mahalliy bazadan
        async with self.tenancy.tenant_session(self.tid) as s:
            body = json.loads((await product_image_lookup(self.ids["Don"], session=s, user=self.adm)).body)
        self.assertEqual((body["match"], [c["name"] for c in body["candidates"]]), ("NAME", ["Конфеты Княжеские"]))
        self.assertEqual(self.net, [])

        # Ommaviy vazifa (AUTO + nom bo'yicha): qidiruv tarmoqsiz; tarmoqqa faqat qo'yilayotgan rasm uchun chiqiladi
        async with self.tenancy.tenant_session(self.tid) as s:
            job = await image_jobs.start(s, tenant_id=self.tid, company_id=self.tid, mode="AUTO", category_id=None,
                                         created_by="admin", name_search=True)
        await self.wait_job(job.id)
        self.assertEqual(await self.items(job.id), {"Alma": "NOT_FOUND", "Banan": "APPLIED", "Don": "FOUND",
                                                    "Elak": "NOT_FOUND", "Fanta": "FOUND"})
        self.assertEqual(tuple(await self.job_row(job.id)), ("REVIEW", 5, 5, 3, 1, 2, 0))
        self.assertTrue(await self.image_set("Banan"))
        self.assertFalse(await self.image_set("Don"))                                            # nom bo'yicha — tasdiq kutadi
        self.assertFalse(any("/api/v2/" in u or u.startswith(S.OFF_SEARCH_URL) for u in self.net), self.net)
        self.assertEqual(len(self.net), 1)                                                        # faqat Banan rasmi yuklab olindi
        await image_jobs.apply(self.tid, job.id, None, "admin")
        self.assertEqual((await self.job_row(job.id))[0], "DONE")
        self.assertTrue(await self.image_set("Don") and await self.image_set("Fanta"))

    async def test_page_card_and_superadmin_only_load(self):
        from apps.product import off_index as X
        from apps.retail_admin import di
        from apps.retail_admin.product_image_job_pages import image_base_cancel, image_base_load, image_base_status, image_jobs_page
        from apps.user.models import UserType

        await self.seed_jobs()
        di._current_section.set("products")
        root = SimpleNamespace(id=1, company_id=self.tid, user_type=UserType.SUPERADMIN, username="root", branch_id=None)

        async def page(user):
            async with self.tenancy.tenant_session(self.tid) as s:
                return (await image_jobs_page(req("/retail-admin/products/image-jobs"), session=s, user=user)).body.decode()
        html = await page(self.adm)
        for needle in ("Tez qidiruv bazasi", "Yuklanmagan", "daqiqasiga 15 ta tovar", "Bazani SUPERADMIN yuklaydi"):
            self.assertIn(needle, html)
        self.assertNotIn("/products/image-jobs/base/load", html)
        self.assertIn('action="/retail-admin/products/image-jobs/base/load"', await page(root))

        # Yuklash — faqat SUPERADMIN; jarayon ishga tushadi (testda almashtirilgan), holat RUNNING
        with mock.patch.object(X, "_spawn_process", new=mock.AsyncMock()) as spawn:
            resp = await image_base_load(user=self.adm)
            self.assertIn("err=", resp.headers["location"])
            spawn.assert_not_awaited()
            resp = await image_base_load(user=root)
            self.assertIn("msg=", resp.headers["location"])
            spawn.assert_awaited_once_with("root")
            resp = await image_base_load(user=root)                                             # ketmoqda — ikkinchisi rad
            self.assertIn("err=", resp.headers["location"])
        st = json.loads((await image_base_status(user=self.adm)).body)
        self.assertEqual((st["status"], st["running"], st["ready"], st["started_by"]), ("RUNNING", True, False, "root"))
        html = await page(root)
        for needle in ("Yuklanmoqda", 'data-running="1"', "/products/image-jobs/base/cancel", 'id="ib-bar"'):
            self.assertIn(needle, html)
        self.assertIn("err=", (await image_base_cancel(user=self.adm)).headers["location"])
        self.assertIn("msg=", (await image_base_cancel(user=root)).headers["location"])
        async with self.tenancy.control_session() as s:
            self.assertTrue((await s.execute(text("SELECT cancel FROM off_index_state WHERE id = 1"))).scalar())
        # Jarayon ishga tushmasa — FAILED va tushunarli xato
        async with self.tenancy.control_session() as s:
            await s.execute(text("UPDATE off_index_state SET status = 'NONE' WHERE id = 1"))
            await s.commit()
        with mock.patch.object(X, "_spawn_process", new=mock.AsyncMock(side_effect=OSError("no python"))):
            resp = await image_base_load(user=root)
        self.assertIn("err=", resp.headers["location"])
        self.assertEqual((await X.status(force=True))["status"], "FAILED")

        # Yuklangach: karta «Yoqilgan», forma ostida tez qidiruv eslatmasi
        await self.fill()
        html = await page(root)
        for needle in ("Yoqilgan", "6 ta rasmli tovar", "Tez qidiruv yoqilgan", "Yangilash", "mahalliy rasm bazasi"):
            self.assertIn(needle, html)


for _name in [n for n in dir(J.ImageJobTests) if n.startswith("test_")] + [n for n in dir(M.ProductsAttentionTests) if n.startswith("test_")]:
    if _name not in BaseTests.__dict__:
        setattr(BaseTests, _name, None)


if __name__ == "__main__":
    unittest.main()
