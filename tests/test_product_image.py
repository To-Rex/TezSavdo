"""Tovar rasmi: qayta ishlash (bazasiz) va yuklash → katalog/sevimlilar/public rasm (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_product_image.py' -v

Pillow: katta rasm ≤1200 px (nisbat saqlanadi, kichigi kattalashtirilmaydi), thumbnail 300×300 kvadrat,
WEBP, shaffoflik saqlanadi, EXIF orientatsiya to'g'rilanadi; buzilgan/katta/SVG — 400. Ombor xotirada
(`MemoryImageStore`). API: PUT /products/{id}/image → image_updated_at, javobda image_url/thumb_url;
mobil katalog va sevimlilar manzillari; public rasm (WEBP, ETag, 304); DELETE → null, 404.
"""
import io
import os
import unittest
import uuid
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


def _png(width: int, height: int, mode: str = "RGB", color=(200, 30, 30, 255)) -> bytes:
    from PIL import Image
    img = Image.new(mode, (width, height), color if mode == "RGBA" else color[:3])
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def _jpeg_rotated(width: int, height: int) -> bytes:
    """EXIF Orientation = 6 (90° burilgan): to'g'rilangach bo'yi bilan eni almashadi."""
    from PIL import Image
    img = Image.new("RGB", (width, height), (10, 120, 200))
    exif = Image.Exif()
    exif[0x0112] = 6
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif.tobytes(), quality=90)
    return buf.getvalue()


def _open(data: bytes):
    from PIL import Image
    return Image.open(io.BytesIO(data))


class ImageProcessingTests(unittest.TestCase):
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

    def test_large_is_downscaled_and_thumb_is_square_webp(self):
        from apps.product.images import process

        files, meta = process(_png(2400, 1200))
        large, thumb = _open(files["large"]), _open(files["thumb"])
        self.assertEqual((large.format, large.size), ("WEBP", (1200, 600)))       # nisbat saqlandi
        self.assertEqual((thumb.format, thumb.size), ("WEBP", (300, 300)))
        self.assertEqual((meta["width"], meta["height"], meta["format"]), (1200, 600, "PNG"))
        self.assertLess(len(files["large"]), meta["source_bytes"])                # siqildi
        self.assertLess(len(files["thumb"]), len(files["large"]))

    def test_small_image_is_not_upscaled_and_alpha_is_kept(self):
        from apps.product.images import process

        files, _ = process(_png(400, 300, mode="RGBA", color=(0, 0, 0, 0)))
        large = _open(files["large"])
        self.assertEqual(large.size, (400, 300))
        self.assertIn(large.mode, ("RGBA", "RGB"))
        self.assertEqual(_open(files["thumb"]).size, (300, 300))

    def test_exif_orientation_is_applied(self):
        from apps.product.images import process

        files, meta = process(_jpeg_rotated(1600, 800))
        self.assertEqual((meta["width"], meta["height"]), (600, 1200))            # 90° — bo'yi uzun
        self.assertEqual(_open(files["large"]).size, (600, 1200))

    def test_rejects_bad_input(self):
        from apps.product.images import MAX_UPLOAD_BYTES, process

        for bad, needle in (
            (b"", "bo'sh"),
            (b"<svg xmlns='http://www.w3.org/2000/svg'/>", "o'qilmadi"),
            (b"\x89PNG\r\n\x1a\n" + b"\x00" * 50, "o'qilmadi"),
            (b"x" * (MAX_UPLOAD_BYTES + 1), "juda katta"),
        ):
            with self.assertRaises(HTTPException) as ctx:
                process(bad)
            self.assertEqual(ctx.exception.status_code, 400)
            self.assertIn(needle, ctx.exception.detail)

    def test_urls(self):
        from datetime import datetime
        from apps.product.images import image_url, image_urls

        when = datetime(2026, 10, 29, 12, 0, 0)
        self.assertIsNone(image_url(18, 5, None, "large", "https://x"))
        self.assertIsNone(image_url(None, 5, when, "large", "https://x"))         # tenant noma'lum
        v = int(when.timestamp())
        self.assertEqual(image_urls(18, 5, when, "https://x"),
                         (f"https://x/api/v1/mobile/companies/18/products/5/image?size=large&v={v}",
                          f"https://x/api/v1/mobile/companies/18/products/5/image?size=thumb&v={v}"))
        with patch.dict(os.environ, {"PUBLIC_BASE_URL": "https://market.test/"}):
            self.assertTrue(image_url(18, 5, when).startswith("https://market.test/api/"))


class _Upload:
    def __init__(self, data: bytes, filename="photo.png"):
        self._data, self.filename = data, filename

    async def read(self, n: int = -1) -> bytes:
        return self._data if n < 0 else self._data[:n]


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class ProductImageTests(unittest.IsolatedAsyncioTestCase):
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
        from apps.product import images

        self.tenancy = tenancy
        self.store = images.MemoryImageStore()
        images.use_store(self.store)
        self.addCleanup(images.use_store, None)
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases: list[str] = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tenant = await tenancy.create_tenant("Lola Market", db_url=await self.new_db("tenant"))
        self.tid = self.tenant.id
        from apps.branch.models import Branch
        from apps.customer.control_models import CustomerAccount, CustomerCompanyLink, CustomerFavorite
        from apps.product.models import Price, Product

        async with tenancy.tenant_session(self.tid) as ts:
            branch = Branch(name="Markaz", company_id=self.tid, external_id="F-01")
            ts.add(branch)
            await ts.flush()
            p = Product(name="Asal", external_id="A", company_id=None)
            ts.add(p)
            await ts.flush()
            ts.add(Price(product_id=p.id, branch_id=branch.id, company_id=self.tid, price=Decimal("10000")))
            await ts.commit()
            self.product_id = p.id
        async with tenancy.control_session() as cs:
            account = CustomerAccount(phone="+998901234567", name="Demo")
            cs.add(account)
            await cs.flush()
            cs.add(CustomerCompanyLink(account_id=account.id, tenant_id=self.tid, customer_id=1, status="ACTIVE"))
            cs.add(CustomerFavorite(account_id=account.id, tenant_id=self.tid, product_external_id="A"))
            await cs.commit()
            self.account = account

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag: str) -> str:
        name = f"test_pimg_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    def writer(self):
        from apps.user.models import UserType
        return SimpleNamespace(id=1, company_id=self.tid, user_type=UserType.WAREHOUSE, username="omborchi", branch_id=None)

    def _fake_account(self):
        async def fake(session, authorization=None):
            return self.account
        return patch("apps.customer.mobile_routes.account_by_token", fake)

    async def test_upload_serve_catalog_and_delete(self):
        from apps.customer.mobile_routes import company_catalog, list_favorites, product_image
        from apps.product.routes import delete_product_image, upload_product_image
        from apps.user.models import UserType

        # Yuklash (omborchi ham) — javobda manzillar, omborda ikki fayl
        async with self.tenancy.tenant_session(self.tid) as ts:
            out = await upload_product_image(self.product_id, _Upload(_png(1600, 1200)), ts, self.writer())
            # ORM xususiyatlari joriy tenant (so'rov konteksti) bo'yicha — javob shu kontekstda seriyalanadi
            image_url_val, thumb_url_val = out.image_url, out.thumb_url
        self.assertIsNotNone(out.image_updated_at)
        v = int(out.image_updated_at.timestamp())
        self.assertEqual(image_url_val, f"https://market.test/api/v1/mobile/companies/{self.tid}/products/{self.product_id}/image?size=large&v={v}")
        self.assertTrue(thumb_url_val.endswith(f"?size=thumb&v={v}"))
        self.assertEqual(set(self.store.objects), {f"products/{self.tid}/{self.product_id}/large.webp",
                                                   f"products/{self.tid}/{self.product_id}/thumb.webp",
                                                   f"products/{self.tid}/{self.product_id}/card.webp"})
        self.assertEqual(_open(self.store.objects[f"products/{self.tid}/{self.product_id}/large.webp"]).size, (1200, 900))
        self.assertEqual(_open(self.store.objects[f"products/{self.tid}/{self.product_id}/card.webp"]).size, (400, 400))

        # Public rasm: WEBP, ETag, 304; thumb; yo'q o'lcham
        async with self.tenancy.control_session() as cs:
            resp = await product_image(self.tid, self.product_id, SimpleNamespace(headers={}), size="large", session=cs)
            self.assertEqual((resp.status_code, resp.media_type), (200, "image/webp"))
            self.assertEqual(_open(resp.body).size, (1200, 900))
            etag = resp.headers["etag"]
            cached = await product_image(self.tid, self.product_id, SimpleNamespace(headers={"if-none-match": etag}), size="large", session=cs)
            self.assertEqual(cached.status_code, 304)
            th = await product_image(self.tid, self.product_id, SimpleNamespace(headers={}), size="thumb", session=cs)
            self.assertEqual(_open(th.body).size, (300, 300))
            with self.assertRaises(HTTPException) as ctx:
                await product_image(self.tid, 999, SimpleNamespace(headers={}), size="large", session=cs)
            self.assertEqual(ctx.exception.status_code, 404)

        # Mobil katalog va sevimlilar
        with self._fake_account():
            async with self.tenancy.control_session() as cs:
                cat = await company_catalog(self.tid, request=None, search=None, category_id=None, limit=100,
                                            branch_id=None, after_id=None, authorization="Bearer x", session=cs)
                fav = await list_favorites(None, limit=300, before_id=None, branch_id=None, authorization="Bearer x", session=cs)
        self.assertEqual(cat["products"][0]["thumb_url"], thumb_url_val)
        # `image_url` — mijoz ilovasi kartasi (400×400, kesilmagan); katta rasm — `image_large_url`
        self.assertEqual(cat["products"][0]["image_url"], image_url_val.replace("size=large", "size=card"))
        self.assertEqual(cat["products"][0]["image_large_url"], image_url_val)
        self.assertEqual(fav["favorites"][0]["thumb_url"], thumb_url_val)
        self.assertEqual(fav["favorites"][0]["image_url"], image_url_val.replace("size=large", "size=card"))

        # Kassir yuklay olmaydi; rasm emas — 400, eski rasm qoladi
        cashier = SimpleNamespace(id=2, company_id=self.tid, user_type=UserType.CASHIER, username="k", branch_id=None)
        async with self.tenancy.tenant_session(self.tid) as ts:
            with self.assertRaises(HTTPException) as ctx:
                await upload_product_image(self.product_id, _Upload(_png(10, 10)), ts, cashier)
            self.assertEqual(ctx.exception.status_code, 403)
            with self.assertRaises(HTTPException) as ctx:
                await upload_product_image(self.product_id, _Upload(b"not an image"), ts, self.writer())
            self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(len(self.store.objects), 3)

        # O'chirish → belgi yo'q, ombor bo'sh, manzil null, rasm 404; takror — 404
        async with self.tenancy.tenant_session(self.tid) as ts:
            out = await delete_product_image(self.product_id, ts, self.writer())
            self.assertIsNone(out.image_updated_at)
            self.assertIsNone(out.image_url)     # kontekst ichida ham None — rasm yo'q
            with self.assertRaises(HTTPException) as ctx:
                await delete_product_image(self.product_id, ts, self.writer())
            self.assertEqual(ctx.exception.status_code, 404)
        self.assertEqual(self.store.objects, {})
        with self._fake_account():
            async with self.tenancy.control_session() as cs:
                cat = await company_catalog(self.tid, request=None, search=None, category_id=None, limit=100,
                                            branch_id=None, after_id=None, authorization="Bearer x", session=cs)
                with self.assertRaises(HTTPException):
                    await product_image(self.tid, self.product_id, SimpleNamespace(headers={}), size="large", session=cs)
        self.assertIsNone(cat["products"][0]["image_url"])


if __name__ == "__main__":
    unittest.main()
