"""Tovar galereyasi — bitta tovarga bir nechta rasm (real PostgreSQL, ombor xotirada).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_product_gallery.py' -v

Asosiy rasm avvalgi joyida (`products.image_updated_at` + asosiy fayllar) — kassa / MXManager / katalog kontrakti
o'zgarmaydi; galereya uning ustiga: qo'shimcha rasmlar (`product_images` + `…/g/{id}/…`), birinchi rasm asosiy
bo'lishi, «asosiy qilish» va tartib (fayllar ko'chadi, versiya o'zgaradi), asosiy o'chirilsa keyingisi ko'tarilishi,
chegara va takror, xodim API, admin panel yo'llari (JSON va forma), mijoz katalogi `images`, public manzil.
"""
import io
import json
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
from starlette.requests import Request

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


def png(width: int, height: int, color=(200, 30, 30)) -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, "PNG")
    return buf.getvalue()


def size_of(data: bytes) -> tuple[int, int]:
    from PIL import Image
    return Image.open(io.BytesIO(data)).size


# Uch xil o'lcham — rasmni «katta» faylining o'lchamidan tanib olamiz
A, B, C, D = png(800, 600), png(640, 640, (10, 120, 200)), png(500, 900, (20, 160, 60)), png(300, 200, (90, 90, 90))
A_SIZE, B_SIZE, C_SIZE, D_SIZE = (800, 600), (640, 640), (500, 900), (300, 200)


class Upload:
    def __init__(self, data: bytes, filename="photo.png"):
        self._data, self.filename = data, filename

    async def read(self, n: int = -1) -> bytes:
        return self._data if n < 0 else self._data[:n]


def request(path: str, *, fetch: bool = True) -> Request:
    headers = [(b"host", b"market.test")]
    if fetch:
        headers += [(b"x-requested-with", b"fetch"), (b"accept", b"application/json")]
    return Request({"type": "http", "http_version": "1.1", "method": "POST", "scheme": "https", "server": ("market.test", 443),
                    "client": ("127.0.0.1", 0), "root_path": "", "path": path, "raw_path": path.encode(),
                    "query_string": b"", "headers": headers})


class GalleryUnitTests(unittest.TestCase):
    def test_keys_urls_and_public_items(self):
        from datetime import datetime
        from apps.product import gallery

        self.assertEqual(gallery.object_key(18, 5, 77, "thumb"), "products/18/5/g/77/thumb.webp")
        when = datetime(2026, 11, 18, 12, 0, 0)
        v = int(when.timestamp())
        self.assertEqual(gallery.extra_url(18, 5, 77, when, "card", "https://x"),
                         f"https://x/api/v1/mobile/companies/18/products/5/images/77?size=card&v={v}")
        self.assertIsNone(gallery.extra_url(None, 5, 77, when))
        row = SimpleNamespace(id=77, product_id=5, created_at=when)
        items = gallery.public_items(18, 5, when, [row], "https://x")
        self.assertEqual([sorted(i) for i in items], [["id", "image_large_url", "image_url", "thumb_url"]] * 2)
        self.assertEqual(items[0]["image_url"], f"https://x/api/v1/mobile/companies/18/products/5/image?size=card&v={v}")
        self.assertEqual(items[1]["image_large_url"], f"https://x/api/v1/mobile/companies/18/products/5/images/77?size=large&v={v}")
        self.assertEqual(gallery.public_items(18, 5, None, [], "https://x"), [])             # rasmsiz tovar
        self.assertEqual(len(gallery.public_items(18, 5, None, [row], "https://x")), 1)      # asosiysiz — faqat qo'shimcha

    def test_assistant_does_not_get_gallery_actions(self):
        from apps.ai_chat import actions

        for tail in ("/products/5/gallery", "/products/5/gallery/7/delete", "/products/5/gallery/7/main", "/products/5/gallery/order"):
            self.assertTrue(any(p.search(tail) for p in actions.EXCLUDED), tail)
        self.assertFalse(any(p.search("/products/5/update") for p in actions.EXCLUDED))

    def test_table_is_on_the_assistant_map_and_runtime_list(self):
        from apps.ai_chat.scope import TABLE_SECTIONS
        from config import tenancy

        self.assertEqual(TABLE_SECTIONS["product_images"], "products")
        self.assertIn("product_images", [name for name, _t in tenancy._runtime_tables()])


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class ProductGalleryTests(unittest.IsolatedAsyncioTestCase):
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
        import app  # noqa: F401
        from apps.product import images

        self.tenancy = tenancy
        self.store = images.MemoryImageStore()
        images.use_store(self.store)
        self.addCleanup(images.use_store, None)
        self.admin_engine = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases: list[str] = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Lola Market", db_url=await self.new_db("tenant"))).id
        from apps.branch.models import Branch
        from apps.customer.control_models import CustomerAccount, CustomerCompanyLink, CustomerFavorite
        from apps.product.models import Price, Product
        from apps.user.models import User, UserType

        async with tenancy.tenant_session(self.tid) as ts:
            branch = Branch(name="Markaz", company_id=self.tid, external_id="F-01")
            ts.add(branch)
            await ts.flush()
            p, other = Product(name="Asal", external_id="A", company_id=None), Product(name="Qand", external_id="Q", company_id=None)
            ts.add_all([p, other])
            await ts.flush()
            for row in (p, other):
                ts.add(Price(product_id=row.id, branch_id=branch.id, company_id=self.tid, price=Decimal("10000")))
            await ts.commit()
            self.pid, self.other_id, self.branch_id = p.id, other.id, branch.id
        async with tenancy.control_session() as cs:
            account = CustomerAccount(phone="+998901234567", name="Demo")
            cs.add(account)
            await cs.flush()
            cs.add(CustomerCompanyLink(account_id=account.id, tenant_id=self.tid, customer_id=1, status="ACTIVE"))
            cs.add(CustomerFavorite(account_id=account.id, tenant_id=self.tid, product_external_id="A"))
            await cs.commit()
            self.account = account
        self.adm = User(username="admin", email="a@c.uz", password="x", user_type=UserType.ADMIN, company_id=self.tid)
        self.kassir = User(username="kassir", email="k@c.uz", password="x", user_type=UserType.CASHIER, company_id=self.tid)
        # «Faqat ko'rish» roli: `products` bo'limi `ro` (kassir endi faqat kassada — 2026-12-08)
        self.viewer = User(username="supervayzer", email="sv@c.uz", password="x", user_type=UserType.SUPERVISOR, company_id=self.tid)
        self.writer = SimpleNamespace(id=1, company_id=self.tid, user_type=UserType.WAREHOUSE, username="omborchi", branch_id=None)
        from apps.retail_admin import di
        di._current_section.set("products")

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin_engine.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin_engine.dispose()

    async def new_db(self, tag: str) -> str:
        name = f"test_pgal_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin_engine.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    # ---------- yordamchilar ----------
    def main_key(self, size="large", pid=None):
        return f"products/{self.tid}/{pid or self.pid}/{size}.webp"

    def extra_key(self, image_id, size="large", pid=None):
        return f"products/{self.tid}/{pid or self.pid}/g/{image_id}/{size}.webp"

    def main_size(self):
        return size_of(self.store.objects[self.main_key()])

    def extra_sizes(self, state):
        """Galereyadagi qo'shimcha rasmlar (tartibda) — «katta» fayllarining o'lchami."""
        return [size_of(self.store.objects[self.extra_key(it["id"])]) for it in state["items"] if not it["main"]]

    async def add(self, *pictures, pid=None):
        from apps.product import gallery
        from apps.product.models import Product
        out = []
        async with self.tenancy.tenant_session(self.tid) as ts:
            product = await ts.get(Product, pid or self.pid)
            for data in pictures:
                out.append(await gallery.add(ts, self.tid, product, data, by="admin"))
            await ts.commit()
        return out

    async def state(self, pid=None):
        from apps.product import gallery
        from apps.product.models import Product
        async with self.tenancy.tenant_session(self.tid) as ts:
            return await gallery.state(ts, self.tid, await ts.get(Product, pid or self.pid))

    async def do(self, fn, *args):
        """Galereya amali o'z sessiyasida, commit bilan; qaytadi: tovar `image_updated_at`."""
        from apps.product.models import Product
        async with self.tenancy.tenant_session(self.tid) as ts:
            product = await ts.get(Product, self.pid)
            await fn(ts, self.tid, product, *args)
            await ts.commit()
            return product.image_updated_at

    def fake_account(self):
        async def fake(session, authorization=None):
            return self.account
        return patch("apps.customer.mobile_routes.account_by_token", fake)

    async def catalog(self):
        from apps.customer.mobile_routes import company_catalog
        with self.fake_account():
            async with self.tenancy.control_session() as cs:
                out = await company_catalog(self.tid, request=None, search=None, category_id=None, limit=100, branch_id=None,
                                            after_id=None, authorization="Bearer x", session=cs)
        return {p["external_id"]: p for p in out["products"]}

    # ---------- xizmat ----------
    async def test_first_picture_is_main_next_ones_are_extra(self):
        from apps.product import gallery

        first, second, third = await self.add(A, B, C)
        self.assertEqual((first["main"], first["id"]), (True, 0))
        self.assertEqual((second["main"], third["main"]), (False, False))
        self.assertEqual((first["width"], first["height"], second["width"], second["height"]), (800, 600, 640, 640))
        # Asosiy rasm avvalgi joyida va avvalgi shaklda: uch fayl, belgi
        for size in ("large", "thumb", "card"):
            self.assertIn(self.main_key(size), self.store.objects)
            self.assertIn(self.extra_key(second["id"], size), self.store.objects)
        self.assertEqual(self.main_size(), A_SIZE)
        self.assertEqual(size_of(self.store.objects[self.extra_key(second["id"], "thumb")]), (300, 300))
        self.assertEqual(size_of(self.store.objects[self.extra_key(third["id"], "card")]), (400, 400))
        st = await self.state()
        self.assertEqual((st["count"], st["max"], st["can_add"], st["has_main"]), (3, gallery.MAX_IMAGES, True, True))
        self.assertEqual([(i["id"], i["main"]) for i in st["items"]], [(0, True), (second["id"], False), (third["id"], False)])
        self.assertEqual(self.extra_sizes(st), [B_SIZE, C_SIZE])
        main, extra = st["items"][0], st["items"][1]
        self.assertIn(f"/companies/{self.tid}/products/{self.pid}/image?size=large&v=", main["image_url"])
        self.assertIn(f"/companies/{self.tid}/products/{self.pid}/images/{second['id']}?size=large&v=", extra["image_url"])
        self.assertIn("size=thumb", extra["thumb_url"])
        self.assertIn("size=card", extra["card_url"])
        self.assertEqual((extra["width"], extra["height"], extra["uploaded_by"]), (640, 640, "admin"))
        self.assertGreater(extra["size_kb"], 0)
        # Boshqa tovarga tegilmagan
        self.assertEqual((await self.state(self.other_id))["items"], [])

    async def test_duplicates_limit_and_bad_files(self):
        from apps.product import gallery

        await self.add(A, B)
        before = dict(self.store.objects)
        for data, needle in ((A, "allaqachon bor"), (B, "allaqachon bor"), (b"rasm emas", "o'qilmadi"), (b"", "bo'sh")):
            with self.assertRaises(HTTPException) as ctx:
                await self.add(data)
            self.assertEqual(ctx.exception.status_code, 400)
            self.assertIn(needle, ctx.exception.detail)
        self.assertEqual(self.store.objects, before)                       # hech narsa yozilmadi
        self.assertEqual((await self.state())["count"], 2)
        # Chegara: asosiy bilan birga MAX_IMAGES ta
        with patch.object(gallery, "MAX_IMAGES", 4):
            await self.add(C, D)
            with self.assertRaises(HTTPException) as ctx:
                await self.add(png(120, 90))
            self.assertEqual((ctx.exception.status_code, ctx.exception.detail), (400, gallery.LIMIT_ERR))
            st = await self.state()
            self.assertEqual((st["count"], st["can_add"]), (4, False))

    async def test_make_main_moves_the_files_and_keeps_the_old_main(self):
        from apps.product import gallery
        from apps.product.models import ProductImage

        _a, b, c = await self.add(A, B, C)
        before = (await self.do(lambda *a: _noop()))                        # joriy versiya
        after = await self.do(gallery.make_main, c["id"])
        self.assertGreater(after, before)                                   # manzildagi `v` albatta o'zgaradi
        self.assertEqual(self.main_size(), C_SIZE)
        for size, dims in (("thumb", (300, 300)), ("card", (400, 400))):
            self.assertEqual(size_of(self.store.objects[self.main_key(size)]), dims)
        st = await self.state()
        # C birinchi; avvalgi asosiy (A) galereyada, qolganlar tartibi saqlangan: [C*, A, B]
        self.assertEqual([i["main"] for i in st["items"]], [True, False, False])
        self.assertEqual(self.extra_sizes(st), [A_SIZE, B_SIZE])
        self.assertEqual(st["items"][2]["id"], b["id"])
        self.assertNotIn(st["items"][1]["id"], (b["id"], c["id"]))          # tushgan rasmga yangi yozuv
        # Ko'tarilgan rasmning eski yozuvi yopilgan, fayllari olib tashlangan
        self.assertNotIn(self.extra_key(c["id"]), self.store.objects)
        async with self.tenancy.tenant_session(self.tid) as ts:
            row = await ts.get(ProductImage, c["id"])
            self.assertIsNotNone(row.deleted_at)
        self.assertEqual(len(self.store.objects), 9)                        # 3 rasm × 3 o'lcham — ortiqcha fayl yo'q
        with self.assertRaises(HTTPException) as ctx:
            await self.do(gallery.make_main, c["id"])                       # endi bunday rasm yo'q
        self.assertEqual(ctx.exception.status_code, 404)

    async def test_reorder(self):
        from apps.product import gallery

        _a, b, c = await self.add(A, B, C)
        # Faqat qo'shimchalar joyi almashadi — asosiy rasmga tegilmaydi
        v0 = await self.do(lambda *a: _noop())
        v1 = await self.do(gallery.reorder, [0, c["id"], b["id"]])
        self.assertEqual(v1, v0)
        st = await self.state()
        self.assertEqual([i["id"] for i in st["items"]], [0, c["id"], b["id"]])
        self.assertEqual(self.main_size(), A_SIZE)
        # Birinchi o'ringa boshqa rasm qo'yilsa — u asosiy bo'ladi, eski asosiy aytilgan joyiga tushadi
        v2 = await self.do(gallery.reorder, [b["id"], c["id"], 0])
        self.assertGreater(v2, v1)
        st = await self.state()
        self.assertEqual(self.main_size(), B_SIZE)
        self.assertEqual(self.extra_sizes(st), [C_SIZE, A_SIZE])
        # Notanish id lar tashlanadi, aytilmaganlari oxiriga; bo'sh ro'yxat — xato
        ids = [i["id"] for i in st["items"]]
        await self.do(gallery.reorder, [999, ids[2], "x"])
        st2 = await self.state()
        self.assertEqual(self.main_size(), A_SIZE)
        self.assertEqual(sorted(self.extra_sizes(st2)), sorted([B_SIZE, C_SIZE]))
        self.assertEqual(st2["count"], 3)
        with self.assertRaises(HTTPException) as ctx:
            await self.do(gallery.reorder, [999])
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(len(self.store.objects), 9)

    async def test_remove(self):
        from apps.product import gallery

        _a, b, c = await self.add(A, B, C)
        await self.do(gallery.remove, b["id"])                              # qo'shimcha rasm
        st = await self.state()
        self.assertEqual([i["id"] for i in st["items"]], [0, c["id"]])
        self.assertNotIn(self.extra_key(b["id"]), self.store.objects)
        self.assertEqual(self.main_size(), A_SIZE)
        with self.assertRaises(HTTPException) as ctx:
            await self.do(gallery.remove, b["id"])
        self.assertEqual(ctx.exception.status_code, 404)
        # Asosiy rasm o'chirilsa keyingisi asosiy bo'ladi — tovar rasmsiz qolmaydi
        v = await self.do(gallery.remove, 0)
        self.assertIsNotNone(v)
        self.assertEqual(self.main_size(), C_SIZE)
        st = await self.state()
        self.assertEqual([(i["id"], i["main"]) for i in st["items"]], [(0, True)])
        self.assertEqual(len(self.store.objects), 3)
        # Oxirgi rasm — avvalgidek: belgi yo'q, ombor bo'sh; takror — 404
        self.assertIsNone(await self.do(gallery.remove, 0))
        self.assertEqual(self.store.objects, {})
        self.assertEqual((await self.state())["items"], [])
        with self.assertRaises(HTTPException) as ctx:
            await self.do(gallery.remove, 0)
        self.assertEqual(ctx.exception.status_code, 404)

    async def test_model_image_ids_follow_the_gallery(self):
        """Model `image_ids` JSONB ichida — rasm o'chsa/reorderda o'zi tozalanadi; asosiy almashsa
        ko'chiriladi. Aks holda modelda mavjud bo'lmagan suratga ishora qolib ketardi."""
        from apps.product import gallery
        from apps.product.models import Product

        _a, b, c = await self.add(A, B, C)
        async with self.tenancy.tenant_session(self.tid) as ts:
            product = await ts.get(Product, self.pid)
            product.models = [
                {"code": "a", "name": "A", "image_ids": [b["id"], 999]},
                {"code": "b", "name": "B", "image_ids": [0, c["id"]]},
            ]
            await ts.commit()

        # Qo'shimcha rasm o'chdi — faqat shu id tushadi, qolganlariga tegilmaydi
        await self.do(gallery.remove, b["id"])
        async with self.tenancy.tenant_session(self.tid) as ts:
            product = await ts.get(Product, self.pid)
            self.assertEqual(product.models[0]["image_ids"], [])
            self.assertEqual(product.models[1]["image_ids"], [0, c["id"]])

        # Asosiy rasm o'chdi → keyingisi asosiy bo'ladi (0), model id'i 0 ga ko'chadi
        await self.do(gallery.remove, 0)
        async with self.tenancy.tenant_session(self.tid) as ts:
            product = await ts.get(Product, self.pid)
            self.assertEqual([m["name"] for m in product.models], ["A", "B"])     # modellar saqlanadi
            self.assertEqual(product.models[0]["image_ids"], [])
            self.assertEqual(product.models[1]["image_ids"], [0])

        # Yangi rasm qo'shildi, uni asosiy qildik: ko'tarilgan id → 0, eski asosiy → yangi qator id
        (d,) = await self.add(D)
        async with self.tenancy.tenant_session(self.tid) as ts:
            product = await ts.get(Product, self.pid)
            product.models = [{"code": "m", "name": "M", "image_ids": [0]}]
            await ts.commit()
        await self.do(gallery.make_main, d["id"])
        async with self.tenancy.tenant_session(self.tid) as ts:
            product = await ts.get(Product, self.pid)
            st = await gallery.state(ts, self.tid, product)
            demoted = next(i["id"] for i in st["items"] if not i["main"])
            self.assertEqual(product.models[0]["image_ids"], [demoted])

    async def test_old_main_picture_paths_are_untouched(self):
        """Galereyasi yo'q tovarda avvalgi yo'llar aynan avvalgidek; galereyasi borida asosiy rasm almashtirish
        (PUT) qo'shimchalarga tegmaydi, DELETE esa keyingisini ko'taradi."""
        from apps.product.routes import delete_product_image, upload_product_image

        async with self.tenancy.tenant_session(self.tid) as ts:
            out = await upload_product_image(self.other_id, Upload(A), ts, self.writer)
            self.assertIsNotNone(out.image_updated_at)
        self.assertEqual(set(self.store.objects), {self.main_key(s, self.other_id) for s in ("large", "thumb", "card")})
        async with self.tenancy.tenant_session(self.tid) as ts:
            out = await delete_product_image(self.other_id, ts, self.writer)
            self.assertIsNone(out.image_updated_at)
            with self.assertRaises(HTTPException) as ctx:
                await delete_product_image(self.other_id, ts, self.writer)
            self.assertEqual(ctx.exception.status_code, 404)
        self.assertEqual(self.store.objects, {})

        _a, b = await self.add(A, B)
        async with self.tenancy.tenant_session(self.tid) as ts:
            await upload_product_image(self.pid, Upload(D), ts, self.writer)     # asosiy rasmni almashtirish
        self.assertEqual(self.main_size(), D_SIZE)
        st = await self.state()
        self.assertEqual([i["id"] for i in st["items"]], [0, b["id"]])
        async with self.tenancy.tenant_session(self.tid) as ts:
            out = await delete_product_image(self.pid, ts, self.writer)          # keyingisi asosiy bo'ladi
            self.assertIsNotNone(out.image_updated_at)
            self.assertIn("/image?size=large&v=", out.image_url)
        self.assertEqual(self.main_size(), B_SIZE)
        self.assertEqual((await self.state())["count"], 1)

    # ---------- xodim API ----------
    async def test_staff_api(self):
        from apps.product import routes as R
        from apps.user.models import UserType

        cashier = SimpleNamespace(id=2, company_id=self.tid, user_type=UserType.CASHIER, username="k", branch_id=None)
        async with self.tenancy.tenant_session(self.tid) as ts:
            out = await R.add_product_image(self.pid, Upload(A), ts, self.writer)
            self.assertEqual((out["added"], out["count"]), ({"id": 0, "main": True}, 1))
            out = await R.add_product_image(self.pid, Upload(B), ts, self.writer)
            b_id = out["added"]["id"]
            self.assertEqual((out["added"]["main"], out["count"]), (False, 2))
            out = await R.add_product_image(self.pid, Upload(C), ts, self.writer)
            c_id = out["added"]["id"]
            # Kassir ko'radi, lekin yozmaydi
            listed = await R.list_product_images(self.pid, ts, cashier)
            self.assertEqual([i["id"] for i in listed["items"]], [0, b_id, c_id])
            for call in (lambda: R.add_product_image(self.pid, Upload(D), ts, cashier),
                         lambda: R.delete_product_gallery_image(self.pid, b_id, ts, cashier),
                         lambda: R.make_product_image_main(self.pid, b_id, ts, cashier),
                         lambda: R.order_product_images(self.pid, R.ImageOrderIn(ids=[b_id, 0]), ts, cashier)):
                with self.assertRaises(HTTPException) as ctx:
                    await call()
                self.assertEqual(ctx.exception.status_code, 403)
            with self.assertRaises(HTTPException) as ctx:
                await R.add_product_image(self.pid, Upload(A), ts, self.writer)          # takror
            self.assertEqual(ctx.exception.status_code, 400)
            with self.assertRaises(HTTPException) as ctx:
                await R.list_product_images(999999, ts, self.writer)
            self.assertEqual(ctx.exception.status_code, 404)

            out = await R.order_product_images(self.pid, R.ImageOrderIn(ids=[0, c_id, b_id]), ts, self.writer)
            self.assertEqual([i["id"] for i in out["items"]], [0, c_id, b_id])
            out = await R.make_product_image_main(self.pid, b_id, ts, self.writer)
            self.assertEqual(self.main_size(), B_SIZE)
            self.assertEqual(self.extra_sizes(out), [A_SIZE, C_SIZE])
            out = await R.delete_product_gallery_image(self.pid, c_id, ts, self.writer)
            self.assertEqual(out["count"], 2)
            out = await R.delete_product_gallery_image(self.pid, 0, ts, self.writer)     # asosiy — keyingisi ko'tariladi
            self.assertEqual((out["count"], out["has_main"]), (1, True))
            self.assertEqual(self.main_size(), A_SIZE)
            with self.assertRaises(HTTPException) as ctx:
                await R.delete_product_gallery_image(self.pid, c_id, ts, self.writer)
            self.assertEqual(ctx.exception.status_code, 404)

    # ---------- mijoz ilovasi ----------
    async def test_customer_catalog_favorites_and_public_picture(self):
        from apps.customer.mobile_routes import list_favorites, product_gallery_image, product_image

        cat = await self.catalog()
        self.assertEqual((cat["A"]["images"], cat["A"]["image_url"]), ([], None))             # rasmsiz tovar
        _a, b, c = await self.add(A, B, C)
        await self.add(D, pid=self.other_id)
        cat = await self.catalog()
        item = cat["A"]
        self.assertEqual(len(item["images"]), 3)
        # Birinchi rasm — asosiy: avvalgi uch maydon o'zgarmagan (eski ilova uchun hech narsa yo'qolmagan);
        # `id` va `colors` — qo'shimcha maydonlar (rang variantlari uchun).
        self.assertEqual({k: item["images"][0][k] for k in ("image_url", "image_large_url", "thumb_url")},
                         {"image_url": item["image_url"], "image_large_url": item["image_large_url"],
                          "thumb_url": item["thumb_url"]})
        self.assertEqual((item["images"][0]["id"], item["images"][0]["colors"]), (0, []))
        self.assertIn(f"/products/{self.pid}/image?size=card&v=", item["image_url"])
        base = f"https://market.test/api/v1/mobile/companies/{self.tid}/products/{self.pid}/images"
        self.assertTrue(item["images"][1]["image_large_url"].startswith(f"{base}/{b['id']}?size=large&v="))
        self.assertTrue(item["images"][2]["thumb_url"].startswith(f"{base}/{c['id']}?size=thumb&v="))
        self.assertTrue(item["images"][1]["image_url"].startswith(f"{base}/{b['id']}?size=card&v="))
        self.assertEqual(len(cat["Q"]["images"]), 1)                                          # bitta rasmli tovar
        with self.fake_account():
            async with self.tenancy.control_session() as cs:
                fav = await list_favorites(None, limit=300, before_id=None, branch_id=None, authorization="Bearer x", session=cs)
        self.assertEqual(fav["favorites"][0]["images"], item["images"])

        # Public manzil: WEBP, ETag / 304, o'lchamlar; asosiy rasm avvalgi manzilda
        plain = SimpleNamespace(headers={})
        async with self.tenancy.control_session() as cs:
            resp = await product_gallery_image(self.tid, self.pid, b["id"], plain, size="large", session=cs)
            self.assertEqual((resp.status_code, resp.media_type, size_of(resp.body)), (200, "image/webp", B_SIZE))
            self.assertIn("max-age=86400", resp.headers["cache-control"])
            cached = await product_gallery_image(self.tid, self.pid, b["id"], SimpleNamespace(headers={"if-none-match": resp.headers["etag"]}),
                                                 size="large", session=cs)
            self.assertEqual(cached.status_code, 304)
            th = await product_gallery_image(self.tid, self.pid, c["id"], plain, size="thumb", session=cs)
            self.assertEqual(size_of(th.body), (300, 300))
            main = await product_image(self.tid, self.pid, plain, size="large", session=cs)
            self.assertEqual(size_of(main.body), A_SIZE)
            for tenant, product, image in ((self.tid, self.pid, 999999), (self.tid, self.other_id, b["id"]), (self.tid, self.pid, 0),
                                           (self.tid + 500, self.pid, b["id"])):
                with self.assertRaises(HTTPException) as ctx:
                    await product_gallery_image(tenant, product, image, plain, size="large", session=cs)
                self.assertEqual(ctx.exception.status_code, 404)
        # Olib tashlangan rasm katalogdan ham, manzildan ham ketadi
        from apps.product import gallery
        await self.do(gallery.remove, b["id"])
        self.assertEqual(len((await self.catalog())["A"]["images"]), 2)
        async with self.tenancy.control_session() as cs:
            with self.assertRaises(HTTPException):
                await product_gallery_image(self.tid, self.pid, b["id"], plain, size="large", session=cs)

    async def test_catalog_survives_a_missing_gallery_table(self):
        """Mijoz katalogi galereya so'roviga bog'lanib qolmaydi: jadval yo'q bo'lsa ham tovarlar avvalgidek chiqadi."""
        await self.add(A)
        async with self.tenancy.tenant_session(self.tid) as ts:
            await ts.execute(text('DROP TABLE "product_images"'))
            await ts.commit()
        item = (await self.catalog())["A"]
        self.assertEqual(len(item["images"]), 1)
        self.assertIn("size=card", item["image_url"])
        self.assertEqual(float(item["price"]), 10000.0)

    # ---------- kassa / MXManager: /sync/catalog ----------
    async def sync_catalog(self, updated_after=None):
        from apps.sync.routes import get_catalog
        from apps.user.models import UserType
        user = SimpleNamespace(id=1, company_id=self.tid, user_type=UserType.CASHIER, username="kassir", branch_id=self.branch_id)
        async with self.tenancy.tenant_session(self.tid) as ts:
            res = await get_catalog(session=ts, current_user=user, updated_after=updated_after, warehouse_id=None,
                                    limit=1000, offset=0, after_id=None)
            body = res.model_dump(mode="json")
        return body, {row["id"]: row for row in body["products"]}

    async def test_sync_catalog_carries_the_gallery(self):
        """Kassa va MXManager: bir nechta rasmli tovar qatorida `images` (hammasi, birinchisi asosiy), qolganida
        null; qatorning avvalgi maydonlari — `image_url` / `thumb_url` ham — aynan avvalgidek."""
        from datetime import datetime

        from apps.product import gallery

        body, rows = await self.sync_catalog()
        self.assertEqual(set(rows), {self.pid, self.other_id})
        self.assertEqual([(r["images"], r["thumb_url"], r["image_url"]) for r in rows.values()], [(None, None, None)] * 2)

        _a, b, c = await self.add(A, B, C)
        await self.add(D, pid=self.other_id)
        body, rows = await self.sync_catalog()
        row, single = rows[self.pid], rows[self.other_id]
        base = f"https://market.test/api/v1/mobile/companies/{self.tid}/products/{self.pid}"
        # Asosiy rasm maydonlari o'z o'rnida va o'z shaklida (kassa kontrakti)
        self.assertTrue(row["thumb_url"].startswith(f"{base}/image?size=thumb&v="))
        self.assertTrue(row["image_url"].startswith(f"{base}/image?size=large&v="))
        self.assertEqual(len(row["images"]), 3)
        self.assertEqual(row["images"][0], {"image_url": row["image_url"], "thumb_url": row["thumb_url"]})
        self.assertTrue(row["images"][1]["image_url"].startswith(f"{base}/images/{b['id']}?size=large&v="))
        self.assertTrue(row["images"][1]["thumb_url"].startswith(f"{base}/images/{b['id']}?size=thumb&v="))
        self.assertTrue(row["images"][2]["thumb_url"].startswith(f"{base}/images/{c['id']}?size=thumb&v="))
        # Bitta rasmli tovar: galereya yo'q — javob og'irlashmaydi
        self.assertIsNone(single["images"])
        self.assertIn("/image?size=thumb&v=", single["thumb_url"])
        for key in ("name", "external_id", "unit", "vat_rate", "package_code", "category_id", "brand_id", "is_weighted",
                    "barcodes", "prices", "labels", "updated_at", "deleted_at"):
            self.assertIn(key, row)
        for key in ("stocks", "warehouses", "customers", "promotions", "has_more", "last_id", "server_time", "settings"):
            self.assertIn(key, body)

        # Qo'shimcha rasm o'zgarishi (asosiy rasmga tegmasdan) tovarni DELTAGA tushiradi
        async def delta(since):
            return (await self.sync_catalog(updated_after=since))[1]

        since = datetime.fromisoformat(body["server_time"])
        self.assertEqual(await delta(datetime.now()), {})
        (d,) = await self.add(D)                                                  # yana bitta qo'shimcha
        got = await delta(since)
        self.assertEqual(set(got), {self.pid})
        self.assertEqual(len(got[self.pid]["images"]), 4)
        self.assertEqual(got[self.pid]["thumb_url"], row["thumb_url"])            # asosiy rasm versiyasi o'zgarmagan

        since = datetime.now()
        await self.do(gallery.reorder, [0, d["id"], c["id"], b["id"]])            # faqat qo'shimchalar tartibi
        got = await delta(since)
        self.assertEqual([f"/images/{i}?" in u["thumb_url"] for i, u in zip((d["id"], c["id"], b["id"]), got[self.pid]["images"][1:])],
                         [True, True, True])
        self.assertEqual(got[self.pid]["thumb_url"], row["thumb_url"])

        since = datetime.now()
        await self.do(gallery.make_main, c["id"])                                 # asosiy almashdi — versiya ham
        got = await delta(since)
        self.assertNotEqual(got[self.pid]["thumb_url"], row["thumb_url"])
        self.assertEqual(got[self.pid]["images"][0]["thumb_url"], got[self.pid]["thumb_url"])
        self.assertEqual(len(got[self.pid]["images"]), 4)

        since = datetime.now()
        st = await self.state()
        for it in st["items"]:
            if not it["main"]:
                await self.do(gallery.remove, it["id"])
        got = await delta(since)
        self.assertIsNone(got[self.pid]["images"])                                # yana bitta rasmli tovar
        self.assertIsNotNone(got[self.pid]["thumb_url"])

    async def test_sync_catalog_survives_a_missing_gallery_table(self):
        """Kassa katalogi galereya so'roviga bog'lanib qolmaydi: jadval yo'q — tovarlar avvalgidek, `images` siz."""
        await self.add(A, B)
        async with self.tenancy.tenant_session(self.tid) as ts:
            await ts.execute(text('DROP TABLE "product_images"'))
            await ts.commit()
        body, rows = await self.sync_catalog()
        self.assertEqual(set(rows), {self.pid, self.other_id})
        self.assertIsNone(rows[self.pid]["images"])
        self.assertIn("/image?size=thumb&v=", rows[self.pid]["thumb_url"])
        self.assertEqual(rows[self.pid]["prices"][0]["price"], "10000.00")

    async def test_migration_brings_existing_galleries_into_the_delta(self):
        """Galereya `images` maydonidan oldin qo'shilgan tovar (o'shanda `updated_at` surilmagan) deltada kelmas edi —
        bir martalik migratsiya (`aj9b5c6d7e8f`) faqat shunday tovarlarning `updated_at` ini suradi."""
        import importlib.util
        from datetime import datetime, timedelta
        from pathlib import Path

        from apps.product.models import Product

        path = Path(__file__).resolve().parent.parent / "migrations" / "versions" / "aj9b5c6d7e8f_gallery_products_resync.py"
        spec = importlib.util.spec_from_file_location("gallery_resync_migration", path)
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)

        await self.add(A, B)                       # galereyali tovar
        await self.add(D, pid=self.other_id)       # bitta rasmli tovar
        old = datetime(2026, 11, 18, 9, 0, 0)
        async with self.tenancy.tenant_session(self.tid) as ts:
            await ts.execute(text("UPDATE products SET updated_at = :old, created_at = :old"), {"old": old})
            await ts.commit()
        since = datetime.now() - timedelta(minutes=5)
        self.assertEqual((await self.sync_catalog(updated_after=since))[1], {})        # eski holat: delta bo'sh

        now = datetime.now()
        async with self.tenancy.tenant_session(self.tid) as ts:
            conn = await ts.connection()
            touched = await conn.run_sync(lambda sync_conn: migration.touch(sync_conn, now))
            await ts.commit()
        self.assertEqual(touched, 1)
        got = (await self.sync_catalog(updated_after=since))[1]
        self.assertEqual(set(got), {self.pid})                                        # faqat galereyali tovar
        self.assertEqual(len(got[self.pid]["images"]), 2)
        async with self.tenancy.tenant_session(self.tid) as ts:
            other = await ts.get(Product, self.other_id)
            self.assertEqual(other.updated_at, old)                                   # boshqa tovarga tegilmagan
            # jadval yo'q bo'lsa ham migratsiya yiqilmaydi
            await ts.execute(text('DROP TABLE "product_images"'))
            await ts.commit()
            conn = await ts.connection()
            self.assertEqual(await conn.run_sync(lambda sync_conn: migration.touch(sync_conn, now)), 0)

    def test_sync_items_only_for_products_with_extras(self):
        from datetime import datetime

        from apps.product import gallery

        at = datetime(2026, 11, 18, 10, 0, 0)
        self.assertIsNone(gallery.sync_items(7, 5, at, []))
        self.assertIsNone(gallery.sync_items(None, 5, at, [SimpleNamespace(id=3, created_at=at)]))
        got = gallery.sync_items(7, 5, at, [SimpleNamespace(id=3, created_at=at)], base="")
        self.assertEqual([sorted(x) for x in got], [["image_url", "thumb_url"]] * 2)
        self.assertEqual(got[0]["thumb_url"].split("?")[0], "/api/v1/mobile/companies/7/products/5/image")
        self.assertEqual(got[1]["thumb_url"].split("?")[0], "/api/v1/mobile/companies/7/products/5/images/3")
        # Asosiy rasmi yo'q, lekin qo'shimchasi bor (eski yo'l bilan o'chirilgan): bor rasmlar ketadi
        self.assertEqual(len(gallery.sync_items(7, 5, None, [SimpleNamespace(id=3, created_at=at)], base="")), 1)

    # ---------- admin panel ----------
    async def call(self, fn, *args, user=None, fetch=True, **kwargs):
        async with self.tenancy.tenant_session(self.tid) as ts:
            return await fn(*args, session=ts, user=user or self.adm, **kwargs)

    async def test_admin_routes_json(self):
        from apps.retail_admin import product_gallery_pages as G

        path = f"/retail-admin/products/{self.pid}/gallery"
        got = json.loads((await self.call(G.product_gallery_state, self.pid)).body)
        self.assertEqual((got["ok"], got["items"], got["writable"], got["name"], got["can_add"]), (True, [], True, "Asal", True))
        # Bir so'rovda bir nechta fayl: yaroqsizi va takrori qolganlarini to'xtatmaydi
        resp = await self.call(G.product_gallery_add, self.pid, request(path),
                               files=[Upload(A, "a.png"), Upload(b"xato", "buzuq.png"), Upload(B, "b.png"), Upload(A, "takror.png")],
                               back="", next="")
        got = json.loads(resp.body)
        self.assertEqual((resp.status_code, got["ok"], got["added"], got["count"]), (200, True, 2, 2))
        self.assertEqual(len(got["errors"]), 2)
        self.assertIn("buzuq.png", got["errors"][0])
        self.assertIn("takror.png: Bu rasm tovarda allaqachon bor", got["errors"][1])
        self.assertIn("2 ta rasm qo'shildi", got["message"])
        b_id = got["items"][1]["id"]
        got = json.loads((await self.call(G.product_gallery_add, self.pid, request(path), files=[Upload(C)], back="", next="")).body)
        c_id = got["items"][2]["id"]
        # Hech biri yaramasa — xato, hech narsa o'zgarmaydi
        resp = await self.call(G.product_gallery_add, self.pid, request(path), files=[Upload(b"x", "x.png")], back="", next="")
        self.assertEqual((resp.status_code, json.loads(resp.body)["ok"]), (400, False))
        # Asosiy qilish, tartib, o'chirish
        got = json.loads((await self.call(G.product_gallery_main, self.pid, c_id, request(path), back="", next="")).body)
        self.assertEqual((got["ok"], got["message"]), (True, "Asosiy rasm almashtirildi"))
        self.assertEqual(self.main_size(), C_SIZE)
        self.assertEqual(self.extra_sizes(got), [A_SIZE, B_SIZE])
        a_id = got["items"][1]["id"]
        got = json.loads((await self.call(G.product_gallery_order, self.pid, request(path), ids=f"0,{b_id},{a_id}", back="", next="")).body)
        self.assertEqual([i["id"] for i in got["items"]], [0, b_id, a_id])
        got = json.loads((await self.call(G.product_gallery_delete, self.pid, a_id, request(path), back="", next="")).body)
        self.assertEqual((got["count"], got["message"]), (2, "Rasm olib tashlandi"))
        got = json.loads((await self.call(G.product_gallery_delete, self.pid, 0, request(path), back="", next="")).body)
        self.assertEqual((got["count"], got["message"]), (1, "Rasm olib tashlandi — keyingi rasm asosiy bo'ldi"))
        self.assertEqual(self.main_size(), B_SIZE)
        resp = await self.call(G.product_gallery_delete, self.pid, 424242, request(path), back="", next="")
        self.assertEqual((resp.status_code, json.loads(resp.body)["ok"]), (404, False))
        resp = await self.call(G.product_gallery_order, self.pid, request(path), ids="abc", back="", next="")
        self.assertEqual(resp.status_code, 400)
        # Faqat ko'rish huquqi (supervayzer — `products` faqat `ro`): ro'yxatni ko'radi, o'zgartira olmaydi.
        # Kassir bu yerga umuman kira olmaydi — u faqat kassada (2026-12-08), shu sabab supervayzer olinadi.
        got = json.loads((await self.call(G.product_gallery_state, self.pid, user=self.viewer)).body)
        self.assertEqual((got["ok"], got["writable"], got["count"]), (True, False, 1))
        for fn, args, kw in ((G.product_gallery_add, (self.pid, request(path)), {"files": [Upload(D)]}),
                             (G.product_gallery_delete, (self.pid, 0, request(path)), {}),
                             (G.product_gallery_main, (self.pid, b_id, request(path)), {}),
                             (G.product_gallery_order, (self.pid, request(path)), {"ids": "0"})):
            resp = await self.call(fn, *args, user=self.viewer, back="", next="", **kw)
            self.assertEqual((resp.status_code, json.loads(resp.body)["ok"]), (403, False))
        self.assertEqual(self.main_size(), B_SIZE)
        # Yo'q tovar
        resp = await self.call(G.product_gallery_state, 999999)
        self.assertEqual(resp.status_code, 404)

    async def test_admin_routes_plain_forms_and_candidates(self):
        """Skriptsiz forma — avvalgi rasm yo'llari kabi xabar bilan qaytadi; internet / platforma nomzodi `extra=1`
        bilan qo'shimcha rasm bo'lib qo'shiladi (asosiy rasm o'zgarmaydi), `extra`siz — avvalgidek almashtiradi."""
        from apps.retail_admin import product_gallery_pages as G
        from apps.retail_admin import routes as R

        path = f"/retail-admin/products/{self.pid}/gallery"
        resp = await self.call(G.product_gallery_add, self.pid, request(path, fetch=False), files=[Upload(A), Upload(B)], back="", next="")
        self.assertEqual(resp.status_code, 303)
        self.assertIn(f"/retail-admin/products/{self.pid}?msg=2 ta rasm", where(resp))
        resp = await self.call(G.product_gallery_add, self.pid, request(path, fetch=False), files=[Upload(C)], back="list", next="search=asal&page=2")
        self.assertIn("/retail-admin/products?search=asal&page=2&msg=", where(resp))
        resp = await self.call(G.product_gallery_delete, self.pid, 987654, request(path, fetch=False), back="", next="")
        self.assertIn("err=Rasm: Rasm topilmadi", where(resp))
        self.assertEqual((await self.state())["count"], 3)

        async def download(url):
            return D

        with patch("apps.product.image_lookup.allowed_image_url", lambda url: True), patch("apps.product.image_lookup.download", download):
            resp = await self.call(R.product_image_from_url, self.pid, url="https://images.openfoodfacts.org/x.jpg", back="", next="",
                                   sig="", extra="1")
            self.assertIn("qo'shimcha rasm bo'lib qo'shildi", where(resp))
            self.assertEqual(self.main_size(), A_SIZE)                                    # asosiy rasm o'z joyida
            st = await self.state()
            self.assertEqual((st["count"], self.extra_sizes(st)[-1]), (4, D_SIZE))
            resp = await self.call(R.product_image_from_url, self.pid, url="https://images.openfoodfacts.org/x.jpg", back="", next="",
                                   sig="", extra="1")
            self.assertIn("err=Rasm: Bu rasm tovarda allaqachon bor", where(resp))
            resp = await self.call(R.product_image_from_url, self.pid, url="https://images.openfoodfacts.org/x.jpg", back="", next="",
                                   sig="", extra="")
            self.assertIn("Rasm internetdan qo'yildi", where(resp))           # avvalgi yo'l: almashtiradi
            self.assertEqual(self.main_size(), D_SIZE)
        # Asosiy rasmni o'chirish (eski yo'l): keyingisi asosiy bo'ladi
        resp = await self.call(R.product_image_delete, self.pid, back="", next="")
        self.assertIn("keyingi rasm asosiy bo'ldi", where(resp))
        self.assertEqual(self.main_size(), B_SIZE)
        # Galereyasiz tovarda — avvalgidek
        resp = await self.call(R.product_image_delete, self.other_id, back="", next="")
        self.assertIn("err=Tovarda rasm yo'q edi", where(resp))
        await self.add(A, pid=self.other_id)
        resp = await self.call(R.product_image_delete, self.other_id, back="", next="")
        self.assertTrue(where(resp).endswith("msg=Rasm olib tashlandi"))

    async def test_platform_picture_as_an_extra(self):
        from apps.product import image_pool
        from apps.retail_admin import routes as R

        await self.add(A)
        await self.add(B, pid=self.other_id)
        source = SimpleNamespace(tenant_id=self.tid, product_id=self.other_id, hash=None)

        async def fake_row(pool_id):
            return source if pool_id == 5 else None

        with patch.object(image_pool, "_row", fake_row):
            resp = await self.call(R.product_image_from_pool, self.pid, pool_id=5, back="", next="", extra="1")
            self.assertIn("qo'shimcha rasm bo'lib qo'shildi", where(resp))
            st = await self.state()
            self.assertEqual((st["count"], self.main_size(), self.extra_sizes(st)), (2, A_SIZE, [B_SIZE]))
            # Nusxa qayta siqilmaydi — fayl manbadagi bilan aynan bir xil
            self.assertEqual(self.store.objects[self.extra_key(st["items"][1]["id"])], self.store.objects[self.main_key(pid=self.other_id)])
            resp = await self.call(R.product_image_from_pool, self.pid, pool_id=6, back="", next="", extra="1")
            self.assertIn("err=Rasm: Bu rasm endi mavjud emas", where(resp))

    async def test_pages_show_the_gallery(self):
        from apps.retail_admin.routes import product_detail, products_page
        from tests.test_customer_payments_page import req

        _a, _b, _c = await self.add(A, B, C)
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as cs:
            html = (await products_page(req("/retail-admin/products"), session=s, control=cs, user=self.adm)).body.decode()
        # Ro'yxat: rasm dialogida galereya joyi, umumiy skript, «3 ta rasm» nishoni faqat shu tovarda
        for needle in ('id="pi-gallery"', "window.MXGallery", "MXGallery.mount(gal", 'id="pg-view"', "piGalleryChanged",
                       '<span class="prod-pics" title="Tovarda 3 ta rasm">3</span>', "openImageDlg(this)", 'id="pi-form"'):
            self.assertIn(needle, html)
        self.assertEqual(html.count('class="prod-pics"'), 1)
        self.assertEqual(html.count("window.MXGallery = {mount: mount}"), 1)
        # Keyingi qism (cheksiz ro'yxat) — faqat qatorlar, nishon bilan, skriptsiz
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as cs:
            part = json.loads((await products_page(req("/retail-admin/products", "part=rows&page=1"), session=s, control=cs, user=self.adm)).body)
        self.assertIn('class="prod-pics"', part["html"])
        self.assertNotIn("MXGallery", part["html"])
        # Karta ko'rinishi
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as cs:
            grid = (await products_page(req("/retail-admin/products", "view=grid"), session=s, control=cs, user=self.adm)).body.decode()
        self.assertIn('<span class="prod-pics" title="Tovarda 3 ta rasm">3</span>', grid)
        # Tovar kartasi
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as cs:
            resp = await product_detail(self.pid, req(f"/retail-admin/products/{self.pid}"), session=s, control=cs, user=self.adm)
        page = resp.body.decode()
        for needle in ('id="pd-gallery"', f"MXGallery.mount(box, {{id: {self.pid}", "window.MXGallery", "+ Qo‘shimcha rasm",
                       "Yangi rasm (almashtirish)", "Rasmni olib tashlash"):
            self.assertIn(needle, page)


async def _noop():
    return None


def where(resp) -> str:
    """Qaytish manzili o'qiladigan ko'rinishda (xabar foiz-kodlangan bo'ladi)."""
    from urllib.parse import unquote
    return unquote(resp.headers["location"])


if __name__ == "__main__":
    unittest.main()
