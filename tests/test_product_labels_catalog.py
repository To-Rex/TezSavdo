"""Tovar yorliqlari (`products.labels`: «Muzlatilgan», «Yangi» …) tovar javobida — `GET /sync/catalog` qatorida ham
(real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_product_labels_catalog.py' -v

MXManager etiketka shablonida `{{tags}}` / `{{tag}}` shu maydondan to'ldiriladi. Maydon ixtiyoriy va faqat
qo'shimcha: kassa va 1C uni o'qimaydi, qolgan hamma maydon avvalgidek. Katalog — kassaning asosiy yo'li, shuning
uchun bazadagi qiymat qanday bo'lsa ham javob buzilmaydi (faqat matnli ro'yxat o'tadi). Yorliq o'zgarsa tovar
`updated_at` i yangilanadi — delta sinxronizatsiya bilan keladi.
"""
import unittest
from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy import select, text

from tests import test_customer_payments_page as M


def row(**kw):
    base = dict(id=1, name="Non", external_id=None, sku=None, category_id=None, brand_id=None, company_id=None,
                unit="dona", package_code=None, mxik_code=None, gtin=None, vat_rate=12, cost_price=None, min_stock=None,
                is_marked=False, is_weighted=False, is_active=True, category_external_id=None, brand_external_id=None,
                created_at=datetime(2026, 11, 17, 9, 0), updated_at=None, deleted_at=None, barcodes=[], prices=[],
                image_url=None, thumb_url=None)
    base.update(kw)
    return SimpleNamespace(**base)


class LabelsFieldUnitTests(unittest.TestCase):
    def test_only_a_list_of_text_gets_through(self):
        from apps.product.schemas import ProductResponse

        def labels(value):
            return ProductResponse.model_validate(row(labels=value)).labels

        self.assertEqual(labels(["Muzlatilgan", "Yangi"]), ["Muzlatilgan", "Yangi"])
        self.assertEqual(labels([" Muzlatilgan ", "", "  ", 5, None, "Yangi"]), ["Muzlatilgan", "Yangi"])
        self.assertEqual(labels(("Halol",)), ["Halol"])
        for junk in (None, [], "Yangi", {"a": 1}, 7, [1, 2], [None]):       # buzuq qiymat katalogni yiqitmaydi
            self.assertIsNone(labels(junk), junk)
        self.assertIsNone(ProductResponse.model_validate(row()).labels)      # ustun umuman yo'q obyekt
        # Maydon ixtiyoriy va qolganlari joyida: eski mijoz uchun javob shakli o'zgarmagan
        field = ProductResponse.model_fields["labels"]
        self.assertFalse(field.is_required())
        self.assertIsNone(field.default)
        dumped = ProductResponse.model_validate(row(labels=["Yangi"])).model_dump(mode="json")
        self.assertEqual(dumped["labels"], ["Yangi"])
        for key in ("id", "name", "unit", "vat_rate", "package_code", "category_id", "brand_id", "barcodes", "prices",
                    "image_url", "thumb_url", "updated_at", "deleted_at", "is_weighted", "is_active"):
            self.assertIn(key, dumped)


@unittest.skipUnless(M.TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class LabelsInCatalogTests(M.CustomerPaymentsPageTests):
    # Asos klassdan faqat bazani tayyorlash olinadi — uning o'z testlari bu yerda qayta yurmaydi
    for _name in [n for n in dir(M.CustomerPaymentsPageTests) if n.startswith("test_")]:
        vars()[_name] = None
    del _name

    async def asyncSetUp(self):
        await super().asyncSetUp()
        from apps.product.models import Price, Product
        async with self.tenancy.tenant_session(self.tid) as s:
            self.tagged = Product(name="Pelmen 1 kg", external_id="P-1", unit="dona", company_id=self.tid,
                                  labels=["Muzlatilgan", "Yangi"])
            self.plain = Product(name="Non", external_id="P-2", unit="dona", company_id=self.tid)
            s.add_all([self.tagged, self.plain])
            await s.flush()
            s.add_all([Price(product_id=self.tagged.id, branch_id=None, company_id=self.tid, price=Decimal("42000")),
                       Price(product_id=self.plain.id, branch_id=None, company_id=self.tid, price=Decimal("3000"))])
            await s.commit()
            self.tagged_id, self.plain_id = self.tagged.id, self.plain.id

    def storekeeper(self):
        """MXManager hisobi — omborchi."""
        from apps.user.models import UserType
        return SimpleNamespace(id=self.kassir.id, company_id=self.tid, user_type=UserType.WAREHOUSE, username="omborchi",
                               branch_id=self.branch_id)

    async def catalog(self, updated_after=None, user=None):
        from apps.sync.routes import get_catalog
        async with self.tenancy.tenant_session(self.tid) as s:
            res = await get_catalog(session=s, current_user=user or self.storekeeper(), updated_after=updated_after,
                                    warehouse_id=None, limit=1000, offset=0, after_id=None)
            return res.model_dump(mode="json")

    async def test_catalog_row_carries_the_tags(self):
        from apps.product.models import Product

        body = await self.catalog()
        rows = {p["id"]: p for p in body["products"]}
        self.assertEqual(set(rows), {self.tagged_id, self.plain_id})
        self.assertEqual(rows[self.tagged_id]["labels"], ["Muzlatilgan", "Yangi"])
        self.assertIsNone(rows[self.plain_id]["labels"])
        # Qator avvalgi maydonlari bilan (kassa kontrakti): hech narsa tushib qolmagan
        for key in ("name", "external_id", "unit", "vat_rate", "package_code", "category_id", "brand_id", "is_weighted",
                    "barcodes", "prices", "thumb_url", "image_url", "updated_at", "deleted_at"):
            self.assertIn(key, rows[self.tagged_id])
        self.assertEqual(rows[self.tagged_id]["prices"][0]["price"], "42000.00")
        for key in ("stocks", "warehouses", "customers", "promotions", "has_more", "last_id", "server_time", "settings"):
            self.assertIn(key, body)
        # Kassir ham o'sha qatorni oladi (maydon unga ortiqcha, xalaqit bermaydi)
        cashier = await self.catalog(user=self.api_user())
        self.assertEqual({p["id"]: p["labels"] for p in cashier["products"]},
                         {self.tagged_id: ["Muzlatilgan", "Yangi"], self.plain_id: None})

        # Yorliq o'zgardi (admin panel tovar kartasi) — tovar deltada keladi
        before = datetime.now() - timedelta(seconds=1)
        async with self.tenancy.tenant_session(self.tid) as s:
            await s.execute(text("UPDATE products SET created_at = :old, updated_at = :old"),
                            {"old": before - timedelta(days=1)})
            await s.commit()
        self.assertEqual((await self.catalog(updated_after=before))["products"], [])
        async with self.tenancy.tenant_session(self.tid) as s:
            p = (await s.execute(select(Product).where(Product.id == self.plain_id))).scalar_one()
            p.labels = ["Halol"]
            await s.commit()
        delta = (await self.catalog(updated_after=before))["products"]
        self.assertEqual([(p["id"], p["labels"]) for p in delta], [(self.plain_id, ["Halol"])])

        # Bazada kutilmagan qiymat turib qolgan bo'lsa ham katalog javob beradi
        async with self.tenancy.tenant_session(self.tid) as s:
            await s.execute(text("UPDATE products SET labels = CAST(:v AS JSONB) WHERE id = :id"),
                            {"v": '{"a": 1}', "id": self.tagged_id})
            await s.execute(text("UPDATE products SET labels = CAST(:v AS JSONB) WHERE id = :id"),
                            {"v": '["Bio", 5, ""]', "id": self.plain_id})
            await s.commit()
        rows = {p["id"]: p["labels"] for p in (await self.catalog())["products"]}
        self.assertEqual(rows, {self.tagged_id: None, self.plain_id: ["Bio"]})


if __name__ == "__main__":
    unittest.main()
