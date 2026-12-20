"""Tovar rasmini shtrix-kod bo'yicha internetdan qidirish (Open Food Facts oilasi) — admin panel.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_product_image_lookup.py' -v

Birlik: nomzodlar javobdan to'g'ri yig'iladi (nom tili, kichik rasm, takror rasm bitta), manba hosti tekshiruvi
(SSRF yo'q), yuklab olish chegaralari. Route: nomzodlar JSON (shtrix-kodsiz tovar — maslahat), tanlangan rasm
oddiy yuklash yo'li bilan saqlanadi (`image_updated_at`, MinIO o'rnida MemoryImageStore), begona URL rad,
rasm bo'lmagan javob rad; mavjud qo'lda yuklash/o'chirish o'zgarmagan.
"""
import io
import json
import unittest

from tests import test_products_attention as M


def png_bytes(w=40, h=30, color=(200, 30, 30)):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "PNG")
    return buf.getvalue()


def off_product(code, name="Coca-Cola", image="https://images.openfoodfacts.org/images/products/544/900/000/0996/front_en.4.400.jpg",
                small=None, brands="Coca-Cola", quantity="1.5 l"):
    return json.dumps({"status": 1, "code": code, "product": {
        "product_name": name, "product_name_ru": "", "brands": brands, "quantity": quantity,
        "image_front_url": image, "image_front_small_url": small or image.replace(".400.", ".200.")}}).encode()


class LookupUnitTests(unittest.IsolatedAsyncioTestCase):
    async def asyncTearDown(self):
        from apps.product import image_lookup as L
        L.use_fetcher(None)

    async def test_candidates_hosts_and_download(self):
        from apps.product import image_lookup as L

        calls = []

        async def fake(url):
            calls.append(url)
            if "openfoodfacts.org/api" in url and "5449000000996" in url:
                return 200, {"content-type": "application/json"}, off_product("5449000000996")
            if "openbeautyfacts.org/api" in url and "5449000000996" in url:
                return 200, {}, off_product("5449000000996", name="Dup", image="https://images.openfoodfacts.org/images/products/544/900/000/0996/front_en.4.400.jpg")
            if "openproductsfacts.org/api" in url and "4780000000001" in url:
                # ruxsat etilmagan hostdagi rasm — nomzod bo'lmaydi
                return 200, {}, off_product("4780000000001", name="Bad host", image="https://evil.example.com/x.jpg")
            if url.endswith("front_en.4.400.jpg"):
                return 200, {"content-type": "image/jpeg"}, png_bytes()
            if url.endswith("notimage.jpg"):
                return 200, {"content-type": "text/html"}, b"<html>"
            return 404, {}, b'{"status":0}'
        L.use_fetcher(fake)

        out = await L.lookup(["5449000000996", "4780000000001", "123", "5449000000996"])
        self.assertEqual(out["checked"], ["5449000000996", "4780000000001"])
        self.assertEqual(len(out["candidates"]), 1, out)                    # takror rasm bitta, begona host yo'q
        c = out["candidates"][0]
        self.assertEqual((c["source"], c["name"], c["brand"], c["quantity"], c["barcode"]),
                         ("openfoodfacts", "Coca-Cola", "Coca-Cola", "1.5 l", "5449000000996"))
        self.assertTrue(c["thumb_url"].endswith(".200.jpg") and "CC BY-SA" in c["license"])
        self.assertEqual(len([u for u in calls if "/api/v2/product/" in u]), 6)   # 2 kod × 3 manba, parallel

        self.assertTrue(L.allowed_image_url("https://images.openfoodfacts.org/a.jpg"))
        for bad in ("http://images.openfoodfacts.org/a.jpg", "https://evil.example.com/a.jpg", "https://images.openfoodfacts.org.evil.com/a.jpg", "file:///etc/passwd", ""):
            self.assertFalse(L.allowed_image_url(bad), bad)
        data = await L.download("https://images.openfoodfacts.org/images/products/544/900/000/0996/front_en.4.400.jpg")
        self.assertEqual(data[:4], b"\x89PNG")
        with self.assertRaises(ValueError):
            await L.download("https://evil.example.com/front_en.4.400.jpg")
        with self.assertRaises(ValueError):
            await L.download("https://images.openfoodfacts.org/notimage.jpg")
        with self.assertRaises(ValueError):
            await L.download("https://images.openfoodfacts.org/missing.jpg")

        # Manba yiqilsa — xato ro'yxatda, qolganlari ishlaydi
        async def flaky(url):
            if "openbeautyfacts" in url:
                raise TimeoutError("timeout")
            return await fake(url)
        L.use_fetcher(flaky)
        out = await L.lookup(["5449000000996"])
        self.assertEqual((len(out["candidates"]), len(out["errors"])), (1, 1))


class LookupRouteTests(M.ProductsAttentionTests):
    async def asyncTearDown(self):
        from apps.product import image_lookup as L
        from apps.product import images
        L.use_fetcher(None)
        images.use_store(None)
        await super().asyncTearDown()

    async def test_lookup_and_apply_from_url(self):
        from apps.product import image_lookup as L
        from apps.product import images
        from apps.product.models import ProductBarcode
        from apps.retail_admin.routes import product_image_from_url, product_image_lookup
        from sqlalchemy import select
        from apps.product.models import Product

        await self.seed_products()
        store = images.MemoryImageStore()
        images.use_store(store)
        async with self.tenancy.tenant_session(self.tid) as s:
            s.add(ProductBarcode(product_id=self.ids["Alma"], barcode="5449000000996"))
            await s.commit()

        async def fake(url):
            if "/api/v2/product/5449000000996" in url and "openfoodfacts.org" in url:
                return 200, {}, off_product("5449000000996")
            if url.endswith("front_en.4.400.jpg"):
                return 200, {"content-type": "image/jpeg"}, png_bytes(600, 400)
            return 404, {}, b'{"status":0}'
        L.use_fetcher(fake)

        # Shtrix-kodsiz tovar — maslahat, nomzod yo'q
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await product_image_lookup(self.ids["Banan"], session=s, user=self.adm)
        body = json.loads(resp.body)
        self.assertEqual(body["candidates"], [])
        self.assertIn("shtrix-kod yo'q", body["hint"])
        # Shtrix-kodli — nomzod
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await product_image_lookup(self.ids["Alma"], session=s, user=self.adm)
        body = json.loads(resp.body)
        self.assertEqual([c["name"] for c in body["candidates"]], ["Coca-Cola"])
        url = body["candidates"][0]["image_url"]

        # Begona URL — rad, rasm yo'q
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await product_image_from_url(self.ids["Alma"], url="https://evil.example.com/x.jpg", back="list", next="", session=s, user=self.adm)
        self.assertIn("err=", resp.headers["location"])
        self.assertEqual(store.objects, {})
        # Tanlangan nomzod — saqlanadi: 3 o'lcham, image_updated_at
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await product_image_from_url(self.ids["Alma"], url=url, back="list", next="", session=s, user=self.adm)
        self.assertIn("msg=", resp.headers["location"])
        self.assertEqual(sorted(k.rsplit("/", 1)[-1] for k in store.objects), ["card.webp", "large.webp", "thumb.webp"])
        async with self.tenancy.tenant_session(self.tid) as s:
            p = (await s.execute(select(Product).where(Product.id == self.ids["Alma"]))).scalar_one()
            self.assertIsNotNone(p.image_updated_at)
        # Yozish huquqi yo'q rol — rad
        from types import SimpleNamespace
        from apps.user.models import UserType
        ro = SimpleNamespace(id=99, company_id=self.tid, user_type=UserType.FINANCIST, username="fin", branch_id=None)
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await product_image_from_url(self.ids["Choy"], url=url, back="list", next="", session=s, user=ro)
        self.assertIn("err=", resp.headers["location"])
        # Sahifa: dialogda qidiruv tugmasi va shtrix-kodlar data-attributida
        html = await self.page_html()
        self.assertIn('id="pi-lookup-btn"', html)
        self.assertIn('data-barcodes="5449000000996"', html)


for _name in [n for n in dir(M.ProductsAttentionTests) if n.startswith("test_")]:
    setattr(LookupRouteTests, _name, None)


if __name__ == "__main__":
    unittest.main()
