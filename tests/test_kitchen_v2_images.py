"""Kitchen v2 — 6-bosqich: rasm upload sessiyasi, tekshiruv/qayta ishlash, imzolangan URL, taomga biriktirish — real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_kitchen_v2_images.py' -v
"""
import hashlib
import io
import json
import os
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


class FakeRequest:
    def __init__(self, method="POST", path="/k", key=None, headers=None, data=b""):
        self.method = method
        self.headers = {"Idempotency-Key": key or str(uuid.uuid4()), **(headers or {})}
        self.url = SimpleNamespace(path=path, scheme="https", netloc="t", query="")
        self.state = SimpleNamespace()
        self._data = data

    async def body(self):
        return self._data


def body(resp):
    return json.loads(resp.body)


def jpeg(w=800, h=600, color=(200, 30, 30)) -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "JPEG", quality=90)
    return buf.getvalue()


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class KitchenV2ImagesTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False), "PYTHON_DOTENV_DISABLED": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401
        from apps.product import images as IMG

        IMG.use_store(IMG.MemoryImageStore())
        self.addCleanup(IMG.use_store, None)
        self.IMG = IMG
        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Kitchen V2 images", db_url=await self.new_db("tenant"))).id
        from apps.branch.models import Branch
        from apps.product.models import Product
        from apps.user.models import User, UserType

        async with tenancy.tenant_session(self.tid) as s:
            b = Branch(name="Chilonzor", company_id=self.tid, external_id="F-01")
            s.add(b)
            await s.flush()
            self.b1 = b.id
            self.keeper = User(username="keeper", email="s@k.uz", password="x", user_type=UserType.WAREHOUSE, company_id=self.tid, branch_id=b.id)
            self.waiter = User(username="waiter", email="w@k.uz", password="x", user_type=UserType.WAITER, company_id=self.tid, branch_id=b.id)
            shashlik = Product(name="Shashlik", external_id="SH")
            s.add_all([self.keeper, self.waiter, shashlik])
            await s.commit()
            self.shashlik = shashlik.id

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_kv2i_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def call(self, fn, user, *args, **kw):
        async with self.tenancy.tenant_session(self.tid) as s:
            return await fn(*args, session=s, user=user, **kw)

    async def test_upload_process_attach_detach_delete(self):
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.routes_images import (attach_image, complete_upload, create_upload, delete_image, detach_image, get_image,
                                                   get_product_image, image_content, put_content)
        from apps.kitchen.v2.schemas import ImageCompleteIn, ImageUploadIn, ProductImageDelete, ProductImagePut
        from apps.product.models import Product

        K, W = self.keeper, self.waiter
        data = jpeg()
        sha = hashlib.sha256(data).hexdigest()
        with self.assertRaises(V2Error) as ctx:
            await self.call(create_upload, W, ImageUploadIn(file_name="s.jpg", content_type="image/jpeg", size_bytes=len(data), sha256=sha), FakeRequest())
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")
        up = body(await self.call(create_upload, K, ImageUploadIn(file_name="shashlik.jpg", content_type="image/jpeg", size_bytes=len(data), sha256=sha), FakeRequest()))
        self.assertEqual((up["status"], up["method"], up["required_headers"]), ("PENDING", "PUT", {"Content-Type": "image/jpeg"}))
        self.assertIn(f"/api/v1/kitchen/v2/images/uploads/{up['upload_id']}/content", up["upload_url"])
        # Fayl yuborilmasdan complete → 409
        with self.assertRaises(V2Error) as ctx:
            await self.call(complete_upload, K, up["upload_id"], ImageCompleteIn(sha256=sha, size_bytes=len(data)), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "UPLOAD_CONTENT_MISSING")
        with self.assertRaises(V2Error) as ctx:   # noto'g'ri Content-Type
            await self.call(put_content, K, up["upload_id"], FakeRequest("PUT", headers={"content-type": "image/png"}, data=data), branch_id=None)
        self.assertEqual((ctx.exception.status, ctx.exception.code), (415, "IMAGE_TYPE_INVALID"))
        r = await self.call(put_content, K, up["upload_id"], FakeRequest("PUT", headers={"content-type": "image/jpeg"}, data=data), branch_id=None)
        self.assertEqual(r.status_code, 200)
        with self.assertRaises(V2Error) as ctx:   # checksum
            await self.call(complete_upload, K, up["upload_id"], ImageCompleteIn(sha256="0" * 64, size_bytes=len(data)), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "IMAGE_CHECKSUM_MISMATCH")
        k = str(uuid.uuid4())
        done = body(await self.call(complete_upload, K, up["upload_id"], ImageCompleteIn(sha256=sha, size_bytes=len(data)), FakeRequest(key=k), branch_id=None))
        self.assertEqual((done["image_id"], done["status"], done["version"], done["width"], done["height"]), (up["image_id"], "READY", 2, 800, 600))
        self.assertEqual(body(await self.call(complete_upload, K, up["upload_id"], ImageCompleteIn(sha256=sha, size_bytes=len(data)), FakeRequest(key=k), branch_id=None)), done)
        with self.assertRaises(V2Error) as ctx:   # READY ustiga qayta PUT yo'q
            await self.call(put_content, K, up["upload_id"], FakeRequest("PUT", headers={"content-type": "image/jpeg"}, data=data), branch_id=None)
        self.assertEqual(ctx.exception.code, "UPLOAD_NOT_PENDING")

        # E81: metadata + imzolangan URL → baytlar
        meta = await self.call(get_image, W, up["image_id"], branch_id=None)
        self.assertEqual((meta["status"], meta["content_type"], meta["attached_product_id"]), ("READY", "image/webp", None))
        self.assertTrue(meta["thumbnail_url"] and meta["original_url"] and meta["expires_at"])
        q = {k: v[0] for k, v in parse_qs(urlparse(meta["thumbnail_url"]).query).items()}
        self.assertEqual((q["size"], int(q["t"])), ("thumb", self.tid))
        resp = await image_content(up["image_id"], FakeRequest("GET"), size=q["size"], t=int(q["t"]), exp=int(q["exp"]), sig=q["sig"])
        self.assertEqual((resp.status_code, resp.media_type, resp.body[:4]), (200, "image/webp", b"RIFF"))
        with self.assertRaises(V2Error) as ctx:
            await image_content(up["image_id"], FakeRequest("GET"), size="large", t=int(q["t"]), exp=int(q["exp"]), sig=q["sig"])   # boshqa size — imzo mos emas
        self.assertEqual(ctx.exception.code, "IMAGE_URL_INVALID")

        # E82/E83: biriktirish → tovarning standart rasmi ham yangilanadi
        with self.assertRaises(V2Error) as ctx:
            await self.call(attach_image, K, self.shashlik, ProductImagePut(expected_version=1, image_id=up["image_id"]), FakeRequest())
        self.assertEqual((ctx.exception.code, ctx.exception.details), ("VERSION_CONFLICT", {"current_version": 0}))
        at = body(await self.call(attach_image, K, self.shashlik, ProductImagePut(expected_version=0, image_id=up["image_id"]), FakeRequest()))
        self.assertEqual((at["product_id"], at["image_id"], at["version"]), (self.shashlik, up["image_id"], 3))
        self.assertTrue(at["thumbnail_url"])
        pi = await self.call(get_product_image, W, self.shashlik, branch_id=None)
        self.assertEqual((pi["image_id"], pi["version"]), (up["image_id"], 3))
        async with self.tenancy.tenant_session(self.tid) as s:
            p = (await s.execute(select(Product).where(Product.id == self.shashlik))).scalar_one()
            self.assertIsNotNone(p.image_updated_at)
            self.assertTrue(p.thumb_url and "/api/v1/mobile/companies/" in p.thumb_url)      # mijoz ilovasi uchun standart manzil
        std = await self.IMG.fetch(self.tid, self.shashlik, "thumb")
        self.assertEqual(std, resp.body)
        with self.assertRaises(V2Error) as ctx:   # biriktirilgan rasm o'chirilmaydi
            await self.call(delete_image, K, up["image_id"], ProductImageDelete(expected_version=3), FakeRequest())
        self.assertEqual(ctx.exception.code, "IMAGE_IN_USE")

        # Ikkinchi rasm — atomar almashish
        data2 = jpeg(400, 400, (20, 160, 40))
        sha2 = hashlib.sha256(data2).hexdigest()
        up2 = body(await self.call(create_upload, K, ImageUploadIn(file_name="v2.jpg", content_type="image/jpeg", size_bytes=len(data2), sha256=sha2), FakeRequest()))
        await self.call(put_content, K, up2["upload_id"], FakeRequest("PUT", headers={"content-type": "image/jpeg"}, data=data2), branch_id=None)
        body(await self.call(complete_upload, K, up2["upload_id"], ImageCompleteIn(sha256=sha2, size_bytes=len(data2)), FakeRequest(), branch_id=None))
        at2 = body(await self.call(attach_image, K, self.shashlik, ProductImagePut(expected_version=3, image_id=up2["image_id"]), FakeRequest()))
        self.assertEqual(at2["image_id"], up2["image_id"])
        old = await self.call(get_image, K, up["image_id"], branch_id=None)
        self.assertIsNone(old["attached_product_id"])                                        # eski rasm ajraldi, binary saqlanadi
        # E84: ajratish; E85: o'chirish (takror 204)
        dt = body(await self.call(detach_image, K, self.shashlik, ProductImageDelete(expected_version=at2["version"]), FakeRequest()))
        self.assertEqual((dt["image_id"], dt["version"]), (None, at2["version"] + 1))
        pi = await self.call(get_product_image, W, self.shashlik, branch_id=None)
        self.assertEqual((pi["image_id"], pi["version"], pi["thumbnail_url"]), (None, 0, None))
        self.assertIsNone(await self.IMG.fetch(self.tid, self.shashlik, "thumb"))
        k = str(uuid.uuid4())
        r = await self.call(delete_image, K, up["image_id"], ProductImageDelete(expected_version=old["version"]), FakeRequest(key=k))
        self.assertEqual(r.status_code, 204)
        self.assertEqual((await self.call(delete_image, K, up["image_id"], ProductImageDelete(expected_version=old["version"]), FakeRequest(key=k))).status_code, 204)
        with self.assertRaises(V2Error) as ctx:
            await self.call(get_image, K, up["image_id"], branch_id=None)
        self.assertEqual(ctx.exception.status, 404)

        # Soxta MIME: PNG deb e'lon qilingan JPEG → 415, FAILED
        up3 = body(await self.call(create_upload, K, ImageUploadIn(file_name="fake.png", content_type="image/png", size_bytes=len(data), sha256=sha), FakeRequest()))
        await self.call(put_content, K, up3["upload_id"], FakeRequest("PUT", headers={"content-type": "image/png"}, data=data), branch_id=None)
        with self.assertRaises(V2Error) as ctx:
            await self.call(complete_upload, K, up3["upload_id"], ImageCompleteIn(sha256=sha, size_bytes=len(data)), FakeRequest(), branch_id=None)
        self.assertEqual((ctx.exception.status, ctx.exception.code), (415, "IMAGE_TYPE_INVALID"))
        self.assertEqual((await self.call(get_image, K, up3["image_id"], branch_id=None))["status"], "FAILED")


if __name__ == "__main__":
    unittest.main()
