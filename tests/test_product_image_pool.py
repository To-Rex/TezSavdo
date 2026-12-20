"""Platforma rasmlari (`apps/product/image_pool.py`) — bir kompaniya yuklagan rasm shu shtrix-kodli tovari bor boshqa
kompaniyaga taklif qilinadi (real PostgreSQL, ikki kompaniya).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_product_image_pool.py' -v

Tekshiriladi: faqat haqiqiy shtrix-kod ulashiladi (ichki `2…` kodlar emas); rasm yuklash/o'chirish indeksni o'zi
yangilaydi; o'z rasmi o'ziga taklif qilinmaydi; kompaniya ulashishni o'chira oladi; tovar dialogi nomzodni birinchi
ko'rsatadi, rasm manzilida manba kompaniya ko'rinmaydi; qo'yish — fayl nusxasi (tarmoqsiz), nusxa takror ko'rsatilmaydi;
ommaviy vazifa: nomi o'xshash tovarga AUTO da darhol qo'yiladi, nomi o'xshamasa tasdiq kutadi; «faqat platforma» vazifasiga
faqat mos rasmi bor tovarlar kiradi; `sync_all` avval yuklangan rasmlarni yig'adi va o'chirilganini chiqaradi; manba fayli
yo'qolsa tushunarli xato; sahifa kartasi va huquqlar.
"""
import json
import unittest
from datetime import datetime
from types import SimpleNamespace

from sqlalchemy import select, text

from tests import test_product_image_jobs as J
from tests import test_product_image_lookup as L
from tests import test_products_attention as M
from tests.test_customer_payments_page import req


class PoolUnitTests(unittest.TestCase):
    def test_only_real_barcodes_are_shareable(self):
        from apps.product import image_pool as P
        self.assertEqual(P.canon("4780000000001"), "4780000000001")
        self.assertEqual((P.canon("0012345678905"), P.canon("012345678905"), P.canon("12345678905")), ("12345678905", "12345678905", ""))
        self.assertEqual(P.canon("46196613"), "46196613")
        for bad in ("2000000000017", "2912345001234", "20002868", "02000000000017", "123", "", None, "abc", "00000000", "47800000000012345"):
            self.assertEqual(P.canon(bad), "", bad)
        self.assertEqual(P.canons(["4780000000001", "2000000000017", "0004780000000001"[3:], "x"]), ["4780000000001"])


class PoolTests(J.ImageJobTests):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        from apps.product import image_lookup
        self.tid2 = (await self.tenancy.create_tenant("Ikkinchi do‘kon", db_url=await self.new_db("tenant2"))).id
        self.net = []
        inner = image_lookup._fetcher

        async def counting(url):
            self.net.append(url)
            return await inner(url)
        image_lookup.use_fetcher(counting)

    async def other_product(self, name, barcodes, *, image=True, color=(10, 120, 200)):
        """Ikkinchi kompaniyada tovar (+ rasm oddiy yuklash yo'li bilan)."""
        from apps.product import images
        from apps.product.models import Product, ProductBarcode
        async with self.tenancy.tenant_session(self.tid2) as s:
            p = Product(name=name, company_id=self.tid2)
            s.add(p)
            await s.flush()
            s.add_all([ProductBarcode(product_id=p.id, barcode=b) for b in barcodes])
            await s.flush()
            if image:
                await images.save_product_image(self.tid2, p, L.png_bytes(640, 480, color), uploaded_by="ikkinchi")
            await s.commit()
            return p.id

    async def pool_rows(self):
        async with self.tenancy.control_session() as s:
            return (await s.execute(text("SELECT barcode, tenant_id, product_id, name, hash FROM shared_product_images ORDER BY id"))).all()

    async def test_index_follows_uploads_and_dialog_applies_copy(self):
        from apps.product import image_pool as P
        from apps.product import images
        from apps.product.models import Product
        from apps.retail_admin.product_image_job_pages import pool_image
        from apps.retail_admin.routes import product_image_from_pool, product_image_lookup
        from apps.user.models import UserType

        await self.seed_jobs()          # Alma 5449000000996 · Banan 4780000000001 · Elak 4780000000002 · Choy (rasmli) · Don, Fanta — kodsiz
        pid2 = await self.other_product("BANAN ekvador", ["4780000000001", "2000000000017"])
        rows = await self.pool_rows()
        self.assertEqual([(r[0], r[1], r[2], r[3]) for r in rows], [("4780000000001", self.tid2, pid2, "BANAN ekvador")])   # ichki kod kirmadi
        self.assertEqual(len(rows[0][4]), 40)
        before = len(self.store.objects)

        # O'z rasmi o'ziga taklif qilinmaydi; boshqa kompaniyaga — ha
        self.assertEqual(await P.lookup(self.tid2, ["4780000000001"], "Banan"), [])
        cands = await P.lookup(self.tid, ["2000000000017", "0004780000000001"[3:], "4780000000001"], "Banan")
        self.assertEqual(len(cands), 1)
        c = cands[0]
        self.assertEqual((c["source"], c["match"], c["name"], c["score"], c["barcode"]), ("platform", "BARCODE", "BANAN ekvador", 1.0, "4780000000001"))
        self.assertEqual(c["thumb_url"], f"/retail-admin/products/pool-image/{c['pool_id']}/thumb")
        self.assertNotIn(str(self.tid2), c["image_url"].replace(str(c["pool_id"]), ""))            # manzilda manba kompaniya yo'q

        # Tovar dialogi: platforma rasmi birinchi, tarmoq so'rovisiz
        self.net.clear()
        async with self.tenancy.tenant_session(self.tid) as s:
            body = json.loads((await product_image_lookup(self.ids["Banan"], session=s, user=self.adm)).body)
        self.assertEqual((body["via"], body["match"], [x.get("pool_id") for x in body["candidates"]]), ("platform", "BARCODE", [c["pool_id"]]))
        self.assertEqual(self.net, [])
        # Rasmni ko'rish: faqat tovarlar bo'limini ko'ra oladigan foydalanuvchi; noto'g'ri o'lcham/yo'q yozuv — 404
        resp = await pool_image(c["pool_id"], "thumb", user=self.adm)
        self.assertEqual((resp.status_code, resp.media_type, resp.body[:4]), (200, "image/webp", b"RIFF"))
        self.assertEqual((await pool_image(c["pool_id"], "huge", user=self.adm)).status_code, 404)
        self.assertEqual((await pool_image(999999, "thumb", user=self.adm)).status_code, 404)

        # Qo'yish — fayl nusxasi: uchala o'lcham bayt-bayt bir xil, tarmoq yo'q
        ro = SimpleNamespace(id=99, company_id=self.tid, user_type=UserType.FINANCIST, username="fin", branch_id=None)
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await product_image_from_pool(self.ids["Banan"], pool_id=c["pool_id"], back="list", next="", session=s, user=ro)
        self.assertIn("err=", resp.headers["location"])
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await product_image_from_pool(self.ids["Banan"], pool_id=c["pool_id"], back="list", next="", session=s, user=self.adm)
        self.assertIn("msg=", resp.headers["location"])
        self.assertEqual(self.net, [])
        self.assertEqual(len(self.store.objects), before + 3)
        for size in images.SIZES:
            self.assertEqual(self.store.objects[images.object_key(self.tid, self.ids["Banan"], size)],
                             self.store.objects[images.object_key(self.tid2, pid2, size)])
        self.assertTrue(await self.image_set("Banan"))
        # Nusxa ham indeksda (xeshi bir xil) — uchinchi kompaniyaga bitta nomzod bo'lib ko'rinadi
        rows = await self.pool_rows()
        self.assertEqual(sorted((r[1], r[2]) for r in rows), sorted([(self.tid2, pid2), (self.tid, self.ids["Banan"])]))
        self.assertEqual(len({r[4] for r in rows}), 1)
        self.assertEqual(len(await P.lookup(987654, ["4780000000001"])), 1)

        # Ulashishni o'chirish: ikkinchi kompaniya rasmlari taklif qilinmaydi, lekin nusxa (birinchiniki) qoladi
        await P.set_sharing(self.tid2, False, "ikkinchi")
        self.assertFalse(await P.sharing(self.tid2))
        self.assertEqual(await P.lookup(self.tid, ["4780000000001"]), [])
        self.assertEqual([x["pool_id"] for x in await P.lookup(987654, ["4780000000001"])], [r_id for r_id in await self.ids_of(self.tid)])
        self.assertEqual((await pool_image(c["pool_id"], "thumb", user=self.adm)).status_code, 404)
        await P.set_sharing(self.tid2, True, "ikkinchi")
        # Manba rasmini o'chirdi — indeksdan chiqadi
        async with self.tenancy.tenant_session(self.tid2) as s:
            p = await s.get(Product, pid2)
            await images.delete_product_image(self.tid2, p)
            await s.commit()
        self.assertEqual([(r[1], r[2]) for r in await self.pool_rows()], [(self.tid, self.ids["Banan"])])
        # Manba fayli yo'qolgan yozuv: tushunarli xato, yozuv tozalanadi
        pid3 = await self.other_product("Elak 20sm", ["4780000000002"])
        for size in images.SIZES:
            self.store.objects.pop(images.object_key(self.tid2, pid3, size), None)
        cand = (await P.lookup(self.tid, ["4780000000002"]))[0]
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await product_image_from_pool(self.ids["Elak"], pool_id=cand["pool_id"], back="list", next="", session=s, user=self.adm)
        self.assertIn("err=", resp.headers["location"])
        self.assertFalse(await self.image_set("Elak"))
        self.assertEqual(await P.lookup(self.tid, ["4780000000002"]), [])

    async def ids_of(self, tenant_id):
        async with self.tenancy.control_session() as s:
            return [r[0] for r in (await s.execute(text("SELECT id FROM shared_product_images WHERE tenant_id = :t ORDER BY id"), {"t": tenant_id})).all()]

    async def test_bulk_jobs_sync_and_page(self):
        from apps.product import image_jobs
        from apps.product import image_pool as P
        from apps.product import images
        from apps.product.models import Product, ProductBarcode, ProductImageJob, ProductImageJobItem
        from apps.retail_admin import di
        from apps.retail_admin.product_image_job_pages import image_job_detail, image_jobs_page, image_pool_share, image_pool_start, image_pool_sync
        from apps.user.models import UserType

        await self.seed_jobs()
        di._current_section.set("products")
        root = SimpleNamespace(id=1, company_id=self.tid, user_type=UserType.SUPERADMIN, username="root", branch_id=None)

        async def page(user):
            async with self.tenancy.tenant_session(self.tid) as s:
                return (await image_jobs_page(req("/retail-admin/products/image-jobs"), session=s, user=user)).body.decode()
        html = await page(self.adm)
        for needle in ("Platforma rasmlari", "Hali rasm yo‘q", "/products/image-jobs/pool/share", "checked"):
            self.assertIn(needle, html)
        self.assertNotIn("/products/image-jobs/pool/start", html)
        self.assertNotIn("/products/image-jobs/pool/sync", html)
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await image_pool_start(mode="AUTO", session=s, user=self.adm)
        self.assertIn("err=", resp.headers["location"])                                       # mos rasm yo'q

        # Ikkinchi kompaniyada avvaldan (indeksdan oldin) yuklangan rasmlar: indeksda yo'q → sync_all yig'adi
        pid_b = await self.other_product("Banan", ["4780000000001"], image=False)
        pid_e = await self.other_product("Televizor Samsung 43", ["4780000000002"], image=False)
        pid_x = await self.other_product("Ichki tovar", ["2000000000024"], image=False)
        async with self.tenancy.tenant_session(self.tid2) as s:
            for pid, color in ((pid_b, (240, 200, 10)), (pid_e, (20, 20, 20)), (pid_x, (1, 2, 3))):
                files, _meta = images.process(L.png_bytes(500, 500, color))
                for size in images.SIZES:
                    self.store.put(images.object_key(self.tid2, pid, size), files[size], "image/webp")
                (await s.get(Product, pid)).image_updated_at = datetime(2026, 11, 1, 10, 0, 0)
            await s.commit()
        self.assertEqual(await self.pool_rows(), [])
        self.assertIn("err=", (await image_pool_sync(user=self.adm)).headers["location"])     # faqat SUPERADMIN
        resp = await image_pool_sync(user=root)
        self.assertIn("msg=", resp.headers["location"])
        self.assertEqual(sorted((r[0], r[1]) for r in await self.pool_rows()),                # ichki kod kirmadi; birinchining Choy rasmi ham yig'ildi
                         sorted([("4780000000001", self.tid2), ("4780000000002", self.tid2), ("5449000000003", self.tid)]))
        self.assertEqual((await P.sync_all())["status"], "FRESH")                               # yaqinda bo'lgan — qayta aylanmaydi
        st = await P.stats(self.tid)
        self.assertEqual((st["others"], st["mine"]), (2, 1))

        html = await page(self.adm)
        for needle in ("2 ta tovaringizga rasm bor", "Ko‘rib chiqib qo‘yish · 2", "Hammasini qo‘yish", "boshqalar ulashgan 2 ta rasm"):
            self.assertIn(needle, html)
        self.assertIn("/products/image-jobs/pool/sync", await page(root))

        # «Faqat platforma» AUTO vazifasi: faqat mos rasmi bor 2 tovar; nomi bir xil — darhol, nomi boshqacha — tasdiq kutadi
        self.net.clear()
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await image_pool_start(mode="AUTO", session=s, user=self.adm)
        job_id = int(resp.headers["location"].split("/image-jobs/")[1].split("?")[0])
        await self.wait_job(job_id)
        self.assertEqual(await self.items(job_id), {"Banan": "APPLIED", "Elak": "FOUND"})
        self.assertEqual(tuple(await self.job_row(job_id)), ("REVIEW", 2, 2, 2, 1, 0, 0))
        self.assertEqual(self.net, [])                                                          # birorta tarmoq so'rovi yo'q
        self.assertTrue(await self.image_set("Banan"))
        self.assertFalse(await self.image_set("Elak"))
        async with self.tenancy.tenant_session(self.tid) as s:
            item = (await s.execute(select(ProductImageJobItem).where(ProductImageJobItem.job_id == job_id, ProductImageJobItem.status == "FOUND"))).scalars().one()
            job = await s.get(ProductImageJob, job_id)
            self.assertTrue(image_jobs.pool_only(job))
            html = (await image_job_detail(job_id, req(f"/retail-admin/products/image-jobs/{job_id}"), session=s, user=self.adm)).body.decode()
        self.assertIn("nomi boshqacha", item.message)
        self.assertLess(item.candidate["score"], P.AUTO_SCORE)
        for needle in ("Platforma", "faqat platforma rasmlari", "Televizor Samsung 43", f"/retail-admin/products/pool-image/{item.candidate['pool_id']}/thumb", "nom mosligi"):
            self.assertIn(needle, html)
        await image_jobs.apply(self.tid, job_id, [item.id], "admin")                           # admin tasdiqladi
        self.assertEqual((await self.job_row(job_id))[0], "DONE")
        self.assertTrue(await self.image_set("Elak"))

        # Oddiy vazifada ham platforma birinchi tekshiriladi (Alma: ikkinchi kompaniya rasm yukladi → API so'ralmaydi)
        await self.other_product("ALMA qizil", ["5449000000996"])
        self.net.clear()
        async with self.tenancy.tenant_session(self.tid) as s:
            job2 = await image_jobs.start(s, tenant_id=self.tid, company_id=self.tid, mode="AUTO", category_id=None, created_by="admin")
        await self.wait_job(job2.id)
        self.assertEqual(await self.items(job2.id), {"Alma": "APPLIED"})
        self.assertEqual(self.net, [])
        async with self.tenancy.tenant_session(self.tid) as s:
            applied = (await s.execute(select(ProductImageJobItem).where(ProductImageJobItem.job_id == job2.id))).scalars().one()
        self.assertEqual(applied.candidate["source"], "platform")

        # Ulashish tugmasi: kompaniya o'zi boshqaradi (yozish huquqi bilan)
        ro = SimpleNamespace(id=99, company_id=self.tid, user_type=UserType.FINANCIST, username="fin", branch_id=None)
        async with self.tenancy.tenant_session(self.tid):
            self.assertIn("err=", (await image_pool_share(share="0", user=ro)).headers["location"])
            self.assertIn("msg=", (await image_pool_share(share="0", user=self.adm)).headers["location"])
        self.assertFalse(await P.sharing(self.tid))
        self.assertEqual(await P.lookup(self.tid2, ["4780000000001", "5449000000996"]), [])     # birinchining nusxalari endi taklif qilinmaydi
        self.assertNotIn('checked onchange="this.form.submit()"', await page(self.adm))
        async with self.tenancy.tenant_session(self.tid):
            await image_pool_share(share="1", user=self.adm)
        self.assertTrue(await P.sharing(self.tid))

        # sync: rasm o'chirilgan / tovar o'chirilgan — indeksdan chiqadi; nom o'zgargani yangilanadi
        async with self.tenancy.tenant_session(self.tid2) as s:
            (await s.get(Product, pid_e)).image_updated_at = None
            (await s.get(Product, pid_b)).name = "Banan Ekvador 1kg"
            await s.commit()
        res = await P.sync_all(force=True)
        self.assertEqual((res["status"], res["tenants"]), ("OK", 2))
        rows = {(r[1], r[2]): r[3] for r in await self.pool_rows()}
        self.assertNotIn((self.tid2, pid_e), rows)
        self.assertEqual(rows[(self.tid2, pid_b)], "Banan Ekvador 1kg")


for _name in [n for n in dir(J.ImageJobTests) if n.startswith("test_")] + [n for n in dir(M.ProductsAttentionTests) if n.startswith("test_")]:
    if _name not in PoolTests.__dict__:
        setattr(PoolTests, _name, None)


if __name__ == "__main__":
    unittest.main()
