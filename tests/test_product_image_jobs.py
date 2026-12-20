"""Rasmsiz tovarlarga ommaviy rasm topish (fon vazifa) — admin panel, real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_product_image_jobs.py' -v

Tekshiriladi: vazifaga faqat rasmsiz + shtrix-kodli tovarlar kiradi (rasmi borga tegilmaydi); AUTO — topilgani darhol
qo'yiladi, topilmagani NOT_FOUND, hisoblagichlar; REVIEW — FOUND qatorlar, tanlab qo'yish / rad etish, hammasi
hal bo'lgach DONE; bir vaqtda bitta faol vazifa; bekor qilish; to'xtab qolgan (eski heartbeat) vazifani davom ettirish;
qo'yish paytida tovarga shu orada rasm qo'yilgan bo'lsa SKIPPED; sahifalar renderi.
"""
import asyncio
import json
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace

from sqlalchemy import select, text

from tests import test_product_image_lookup as L
from tests import test_products_attention as M
from tests.test_customer_payments_page import req


class ImageJobTests(M.ProductsAttentionTests):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        from apps.product import image_jobs, image_lookup, images
        self.store = images.MemoryImageStore()
        images.use_store(self.store)
        self._pause = image_jobs.PAUSE_SECONDS
        image_jobs.PAUSE_SECONDS = 0
        self.found_codes = {"5449000000996"}

        async def fake(url):
            if "/api/v2/product/" in url and "openfoodfacts.org" in url:
                code = url.split("/api/v2/product/")[1].split(".json")[0]
                if code in self.found_codes:
                    return 200, {}, L.off_product(code, name=f"Tovar {code}")
                return 404, {}, b'{"status":0}'
            if url.endswith("front_en.4.400.jpg"):
                return 200, {"content-type": "image/jpeg"}, L.png_bytes(500, 500)
            return 404, {}, b'{"status":0}'
        image_lookup.use_fetcher(fake)

    async def asyncTearDown(self):
        from apps.product import image_jobs, image_lookup, images
        image_lookup.use_fetcher(None)
        images.use_store(None)
        image_jobs.PAUSE_SECONDS = self._pause
        await super().asyncTearDown()

    async def seed_jobs(self):
        """Alma — kod topiladi; Banan — kod topilmaydi; Choy — rasmi bor (kirmaydi); Don — shtrix-kodsiz (kirmaydi)."""
        from apps.product.models import Product, ProductBarcode
        await self.seed_products()
        async with self.tenancy.tenant_session(self.tid) as s:
            s.add_all([ProductBarcode(product_id=self.ids["Alma"], barcode="5449000000996"),
                       ProductBarcode(product_id=self.ids["Banan"], barcode="4780000000001"),
                       ProductBarcode(product_id=self.ids["Choy"], barcode="5449000000003"),
                       ProductBarcode(product_id=self.ids["Elak"], barcode="4780000000002")])
            choy = await s.get(Product, self.ids["Choy"])
            choy.image_updated_at = datetime.now()
            await s.commit()

    async def wait_job(self, job_id):
        from apps.product import image_jobs
        task = image_jobs._running.get((self.tid, job_id))
        if task is not None:
            await asyncio.wait_for(task, 30)

    async def job_row(self, job_id):
        async with self.tenancy.tenant_session(self.tid) as s:
            return (await s.execute(text("SELECT status, total, processed, found, applied, not_found, errors FROM product_image_jobs WHERE id = :i"), {"i": job_id})).one()

    async def items(self, job_id):
        async with self.tenancy.tenant_session(self.tid) as s:
            rows = (await s.execute(text("SELECT product_id, status FROM product_image_job_items WHERE job_id = :i ORDER BY product_id"), {"i": job_id})).all()
        by_id = {v: k for k, v in self.ids.items()}
        return {by_id[r[0]]: r[1] for r in rows}

    async def image_set(self, name):
        from apps.product.models import Product
        async with self.tenancy.tenant_session(self.tid) as s:
            return (await s.get(Product, self.ids[name])).image_updated_at is not None

    async def test_auto_job_applies_found_images_and_skips_products_with_images(self):
        from apps.product import image_jobs
        await self.seed_jobs()
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual(await image_jobs.count_candidates(s, self.tid), 3)        # Alma, Banan, Elak
            job = await image_jobs.start(s, tenant_id=self.tid, company_id=self.tid, mode="AUTO", category_id=None, created_by="admin")
            with self.assertRaises(ValueError):                                          # bir vaqtda bitta vazifa
                await image_jobs.start(s, tenant_id=self.tid, company_id=self.tid, mode="AUTO", category_id=None, created_by="admin")
        await self.wait_job(job.id)
        self.assertEqual(tuple(await self.job_row(job.id)), ("DONE", 3, 3, 1, 1, 2, 0))
        self.assertEqual(await self.items(job.id), {"Alma": "APPLIED", "Banan": "NOT_FOUND", "Elak": "NOT_FOUND"})
        self.assertTrue(await self.image_set("Alma"))
        self.assertFalse(await self.image_set("Banan"))
        self.assertEqual(len(self.store.objects), 3)                                     # large/thumb/card — faqat Alma
        self.assertTrue(await self.image_set("Choy"))                                    # rasmi bor edi — tegilmadi, vazifada yo'q
        # Keyingi vazifa: Alma endi rasmli — kirmaydi
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual(await image_jobs.count_candidates(s, self.tid), 2)

    async def test_review_job_select_skip_cancel_and_resume(self):
        from apps.product import image_jobs
        from apps.product.models import Product, ProductImageJob, ProductImageJobItem
        await self.seed_jobs()
        self.found_codes = {"5449000000996", "4780000000002"}                            # Alma va Elak topiladi
        async with self.tenancy.tenant_session(self.tid) as s:
            job = await image_jobs.start(s, tenant_id=self.tid, company_id=self.tid, mode="REVIEW", category_id=None, created_by="admin")
        await self.wait_job(job.id)
        self.assertEqual(tuple(await self.job_row(job.id)), ("REVIEW", 3, 3, 2, 0, 1, 0))
        self.assertEqual(await self.items(job.id), {"Alma": "FOUND", "Banan": "NOT_FOUND", "Elak": "FOUND"})
        self.assertFalse(await self.image_set("Alma"))
        # Shu orada Elak'ga qo'lda rasm qo'yildi — ommaviy qo'yish unga tegmaydi (SKIPPED)
        async with self.tenancy.tenant_session(self.tid) as s:
            (await s.get(Product, self.ids["Elak"])).image_updated_at = datetime.now()
            await s.commit()
            item_ids = {r.product_id: r.id for r in (await s.execute(select(ProductImageJobItem).where(ProductImageJobItem.job_id == job.id))).scalars().all()}
        await image_jobs.apply(self.tid, job.id, None, "admin")
        self.assertEqual(await self.items(job.id), {"Alma": "APPLIED", "Banan": "NOT_FOUND", "Elak": "SKIPPED"})
        self.assertEqual(tuple(await self.job_row(job.id))[:1] + tuple(await self.job_row(job.id))[4:5], ("DONE", 1))
        self.assertTrue(await self.image_set("Alma"))

        # Rad etish va davom ettirish: yangi REVIEW vazifa, Banan topilmaydi; Alma/Elak rasmli — qolgani faqat Banan
        async with self.tenancy.tenant_session(self.tid) as s:
            (await s.get(Product, self.ids["Alma"])).image_updated_at = None             # qaytadan rasmsiz qilamiz
            await s.commit()
            job2 = await image_jobs.start(s, tenant_id=self.tid, company_id=self.tid, mode="REVIEW", category_id=None, created_by="admin")
        await self.wait_job(job2.id)
        async with self.tenancy.tenant_session(self.tid) as s:
            found = (await s.execute(select(ProductImageJobItem).where(ProductImageJobItem.job_id == job2.id, ProductImageJobItem.status == "FOUND"))).scalars().one()
            await image_jobs.skip(s, found, "admin")
        self.assertEqual((await self.items(job2.id))["Alma"], "SKIPPED")
        # To'xtab qolgan vazifa: RUNNING + eski heartbeat + task yo'q → stale → resume qolganini tugatadi
        async with self.tenancy.tenant_session(self.tid) as s:
            j = await s.get(ProductImageJob, job2.id)
            j.status, j.heartbeat_at = "RUNNING", datetime.now() - timedelta(minutes=10)
            await s.execute(text("UPDATE product_image_job_items SET status = 'PENDING', candidate = NULL WHERE job_id = :i AND product_id = :p"), {"i": job2.id, "p": self.ids["Banan"]})
            await s.commit()
            self.assertTrue(image_jobs.is_stale(j, self.tid))
            await image_jobs.resume(s, self.tid, j)
        await self.wait_job(job2.id)
        self.assertIn((await self.job_row(job2.id))[0], ("DONE", "REVIEW"))
        self.assertEqual((await self.items(job2.id))["Banan"], "NOT_FOUND")
        # Bekor qilish — faol bo'lmagan vazifa uchun ham xavfsiz
        async with self.tenancy.tenant_session(self.tid) as s:
            j = await s.get(ProductImageJob, job2.id)
            await image_jobs.cancel(s, j)
        self.assertEqual((await self.job_row(job2.id))[0], "CANCELLED")

    async def test_pages_and_routes(self):
        from apps.retail_admin import di
        from apps.retail_admin.product_image_job_pages import image_job_detail, image_job_progress, image_jobs_page, image_jobs_start
        from apps.product import image_jobs
        await self.seed_jobs()
        di._current_section.set("products")
        async with self.tenancy.tenant_session(self.tid) as s:
            html = (await image_jobs_page(req("/retail-admin/products/image-jobs"), session=s, user=self.adm)).body.decode()
        for needle in ("Yangi vazifa", 'value="REVIEW"', 'value="AUTO"', "3 ta tovar", "Rasmsiz tovarlar"):
            self.assertIn(needle, html)
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await image_jobs_start(mode="auto", category_id="", session=s, user=self.adm)
        self.assertIn("msg=", resp.headers["location"])
        job_id = int(resp.headers["location"].split("/image-jobs/")[1].split("?")[0])
        async with self.tenancy.tenant_session(self.tid) as s:
            resp2 = await image_jobs_start(mode="auto", category_id="", session=s, user=self.adm)
        self.assertIn("err=", resp2.headers["location"])
        await self.wait_job(job_id)
        async with self.tenancy.tenant_session(self.tid) as s:
            prog = json.loads((await image_job_progress(job_id, session=s, user=self.adm)).body)
            html = (await image_job_detail(job_id, req(f"/retail-admin/products/image-jobs/{job_id}"), session=s, user=self.adm)).body.decode()
        self.assertEqual((prog["status"], prog["total"], prog["applied"], prog["percent"], prog["running"]), ("DONE", 3, 1, 100.0, False))
        for needle in ("Avtomatik qo‘yish", "Tugadi", "Alma", "Banan", 'class="tag jd-st APPLIED"', 'class="tag jd-st NOT_FOUND"'):
            self.assertIn(needle, html)
        # Tovarlar sahifasida havola
        self.assertIn("/retail-admin/products/image-jobs", await self.page_html())
        # Boshqa kompaniya admini vazifani ko'rmaydi
        from apps.user.models import UserType
        other = SimpleNamespace(id=5, company_id=self.tid + 777, user_type=UserType.ADMIN, username="x", branch_id=None)
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await image_job_progress(job_id, session=s, user=other)
        self.assertEqual(resp.status_code, 404)
        self.assertFalse(image_jobs.is_live(self.tid, job_id))


for _name in [n for n in dir(M.ProductsAttentionTests) if n.startswith("test_")]:
    setattr(ImageJobTests, _name, None)


if __name__ == "__main__":
    unittest.main()
