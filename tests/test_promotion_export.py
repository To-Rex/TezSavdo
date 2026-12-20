"""Aksiyalarni Excel'ga to'liq eksport: «Aksiyalar» (hamma sozlama, muddat holati, hozir ishlaydimi, foydalanish
statistikasi), «Tovarlar» (narx va aksiya narxi), «Kategoriyalar», «Foydalanish» (filiallar), «Ma'lumot» — real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_promotion_export.py' -v
"""
import io
import os
import unittest
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

from sqlalchemy import text, update
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.requests import Request

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


def req(query: str) -> Request:
    return Request({"type": "http", "http_version": "1.1", "method": "GET", "scheme": "https", "server": ("t", 443),
                    "client": ("127.0.0.1", 0), "root_path": "", "path": "/retail-admin/promotions",
                    "raw_path": b"/retail-admin/promotions", "query_string": query.encode(), "headers": [(b"host", b"t")]})


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class PromotionExportTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False), "PYTHON_DOTENV_DISABLED": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401

        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Promo Market", db_url=await self.new_db("tenant"))).id
        from apps.branch.models import Branch
        from apps.product.models import Category, Price, Product, ProductBarcode
        from apps.promotion.models import DiscountType, Promotion, PromotionCategory, PromotionProduct
        from apps.user.models import User, UserType

        now = datetime.now()
        async with tenancy.tenant_session(self.tid) as s:
            b1, b2 = Branch(name="Chilonzor", company_id=self.tid, external_id="F-01"), Branch(name="Yunusobod", company_id=self.tid, external_id="F-02")
            ichimlik = Category(name="Ichimliklar", external_id="CAT-ICH", code="12", company_id=self.tid)
            s.add_all([b1, b2, ichimlik])
            await s.flush()
            self.b1, self.b2 = b1.id, b2.id
            self.adm = User(username="adm", email="a@p.uz", password="x", user_type=UserType.ADMIN, company_id=self.tid)
            cola = Product(name="Cola 1L", external_id="P-COLA", category_id=ichimlik.id, company_id=self.tid)
            fanta = Product(name="Fanta 1L", external_id="P-FANTA", category_id=ichimlik.id, company_id=self.tid)
            non = Product(name="Non", external_id="P-NON", company_id=self.tid)
            s.add_all([self.adm, cola, fanta, non])
            await s.flush()
            s.add_all([ProductBarcode(product_id=cola.id, barcode="4780000000011"), ProductBarcode(product_id=cola.id, barcode="4780000000012"),
                       Price(product_id=cola.id, price=Decimal("12000"), company_id=self.tid),
                       Price(product_id=cola.id, price=Decimal("11000"), branch_id=b1.id, company_id=self.tid),
                       Price(product_id=fanta.id, price=Decimal("10000"), company_id=self.tid),
                       Price(product_id=non.id, price=Decimal("4000"), company_id=self.tid)])
            pct = Promotion(name="Cola −10%", external_id="PR-1", company_id=self.tid, branch_id=b1.id, discount_type=DiscountType.PERCENT,
                            value=Decimal("10"), kind="PRODUCT", scope="PRODUCTS", min_qty=Decimal("2"), priority=5, stackable=True,
                            days_of_week="1,3,5", receipt_text="Cola aksiyasi", start_date=now - timedelta(days=3), end_date=now + timedelta(days=4))
            bogo = Promotion(name="Ichimlik 2+1", company_id=self.tid, discount_type=DiscountType.PERCENT, value=Decimal("0"),
                             kind="BUY_X_GET_Y", scope="CATEGORIES", buy_qty=Decimal("2"), get_qty=Decimal("1"), get_discount_percent=Decimal("100"),
                             max_uses=3, mix_and_match=True)
            cart = Promotion(name="Savat 100k", company_id=self.tid, discount_type=DiscountType.AMOUNT, value=Decimal("5000"), kind="CART",
                             scope="ALL", min_amount=Decimal("100000"), gift_product_id=non.id, gift_qty=Decimal("1"), customer_only=True,
                             is_active=False)
            old = Promotion(name="Eski aksiya", company_id=self.tid, discount_type=DiscountType.FIXED_PRICE, value=Decimal("9000"),
                            kind="PRODUCT", scope="PRODUCTS", start_date=now - timedelta(days=30), end_date=now - timedelta(days=10))
            future = Promotion(name="Kelgusi", company_id=self.tid, discount_type=DiscountType.AMOUNT, value=Decimal("1500"),
                               kind="PRODUCT", scope="PRODUCTS", start_date=now + timedelta(days=5))
            s.add_all([pct, bogo, cart, old, future])
            await s.flush()
            s.add_all([PromotionProduct(promotion_id=pct.id, product_id=cola.id), PromotionCategory(promotion_id=bogo.id, category_id=ichimlik.id),
                       PromotionProduct(promotion_id=old.id, product_id=fanta.id), PromotionProduct(promotion_id=future.id, product_id=non.id)])
            await s.commit()
            self.cola, self.fanta, self.non = cola.id, fanta.id, non.id
            self.pct, self.bogo, self.cart, self.old, self.future = pct.id, bogo.id, cart.id, old.id, future.id

        # Aksiyali sotuvlar: b1 da 2 chek, b2 da 1 chek, b1 da bekor qilingan chek (hisobga olinmaydi)
        from apps.sale.models import PaymentType, Sale, SaleStatus
        from apps.sale.schemas import PaymentCreate, SaleCreate, SaleItemCreate
        from apps.sale.services import create_sale_idempotent

        async def sale(ext, branch, qty, promo, disc, cancel=False):
            async with tenancy.tenant_session(self.tid) as s:
                gross = Decimal("12000") * qty
                sl, _ = await create_sale_idempotent(s, SaleCreate(
                    external_id=ext, branch_id=branch, total_amount=gross - disc, discount_amount=disc, promo_discount=disc,
                    items=[SaleItemCreate(product_id=self.cola, quantity=qty, price=Decimal("12000"), discount=disc, amount=gross,
                                          promotion_id=promo, promotion_name="x", promo_discount=disc)],
                    payments=[PaymentCreate(payment_type=PaymentType.CASH, amount=gross - disc)]),
                    cashier_id=self.adm.id, company_id=self.tid, cashier_branch_id=branch)
                if cancel:
                    await s.execute(update(Sale).where(Sale.id == sl.id).values(status=SaleStatus.CANCELLED))
                await s.commit()

        await sale("S-1", self.b1, Decimal("2"), self.pct, Decimal("2400"))
        await sale("S-2", self.b1, Decimal("3"), self.pct, Decimal("3600"))
        await sale("S-3", self.b2, Decimal("3"), self.bogo, Decimal("12000"))
        await sale("S-4", self.b1, Decimal("5"), self.pct, Decimal("6000"), cancel=True)

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_prx_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def export(self, query: str):
        import openpyxl

        from apps.retail_admin import di
        from apps.retail_admin.routes import promotions_page
        di._current_section.set("promotions")
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await promotions_page(req(query), session=s, user=self.adm)
        self.assertEqual(resp.status_code, 200)
        self.assertIn("aksiyalar_", resp.headers["content-disposition"])
        return openpyxl.load_workbook(io.BytesIO(resp.body))

    @staticmethod
    def rows(ws):
        values = list(ws.iter_rows(values_only=True))
        head = list(values[0])
        return head, [dict(zip(head, r)) for r in values[1:]]

    async def test_full_export(self):
        from apps.retail_admin.promotion_export import PROMO_HEADERS, PROMO_WIDTHS

        self.assertEqual(len(PROMO_HEADERS), len(PROMO_WIDTHS))
        wb = await self.export("format=xlsx&sort=id&dir=asc")
        self.assertEqual(wb.sheetnames, ["Aksiyalar", "Tovarlar", "Kategoriyalar", "Foydalanish", "Ma'lumot"])
        head, promos = self.rows(wb["Aksiyalar"])
        self.assertEqual(head, PROMO_HEADERS)
        by = {r["ID"]: r for r in promos}
        self.assertEqual(set(by), {self.pct, self.bogo, self.cart, self.old, self.future})

        p = by[self.pct]
        self.assertEqual((p["Nomi"], p["1C kodi"], p["Aksiya turi"], p["Qoida"], p["Chegirma turi"], p["Qiymat"], p["Kamida miqdor"]),
                         ("Cola −10%", "PR-1", "Tovarga chegirma", "−10% (kamida 2 ta)", "Foiz (%)", 10, 2))
        self.assertEqual((p["Filial"], p["Ustuvorlik"], p["Boshqa aksiya bilan birga"], p["Chek matni"], p["Holat"]),
                         ("Chilonzor", 5, "ha", "Cola aksiyasi", "aktiv"))
        self.assertEqual((p["Muddat holati"], p["Tugashiga (kun)"], p["Hafta kunlari"]), ("amalda", 4, "Du, Cho, Ju"))
        self.assertEqual((p["Tovarlar"], p["Tovarlar soni"]), ("Cola 1L", 1))
        self.assertEqual((p["Cheklar soni"], p["Sotilgan miqdor"], p["Sotuv summasi"], p["Aksiya chegirmasi"]), (2, 5, 54000, 6000))   # bekor chek yo'q
        self.assertIsNotNone(p["Birinchi qo'llanish"])

        g = by[self.bogo]
        self.assertEqual((g["Qoida"], g["Qamrov"], g["N (sotib olish)"], g["M (bepul/chegirmali)"], g["M chegirmasi %"], g["Chekda maks marta"]),
                         ("2+1 (chekda 3 marta)", "Kategoriyalar", 2, 1, 100, 3))
        self.assertEqual((g["Aralash (mix & match)"], g["Kategoriyalar"], g["Filial"], g["Muddat holati"], g["Hozir ishlaydi"]),
                         ("ha", "Ichimliklar", "Hamma filial", "muddatsiz", "ha"))
        self.assertEqual((g["Cheklar soni"], g["Aksiya chegirmasi"]), (1, 12000))

        c = by[self.cart]
        self.assertEqual((c["Sovg'a tovar"], c["Sovg'a 1C kodi"], c["Sovg'a miqdori"], c["Kamida summa"], c["Faqat mijozga"]),
                         ("Non", "P-NON", 1, 100000, "ha"))
        self.assertIn("sovg'a: Non × 1", c["Qoida"])
        self.assertEqual((c["Holat"], c["Hozir ishlaydi"], c["Ishlamasligi sababi"], c["Cheklar soni"]), ("noaktiv", "yo'q", "o'chirilgan", 0))
        self.assertEqual((by[self.old]["Muddat holati"], by[self.old]["Ishlamasligi sababi"]), ("tugagan", "muddati tugagan"))
        self.assertEqual((by[self.future]["Muddat holati"], by[self.future]["Ishlamasligi sababi"]), ("hali boshlanmagan", "hali boshlanmagan"))

        _, items = self.rows(wb["Tovarlar"])
        cola = next(r for r in items if r["Aksiya ID"] == self.pct)
        self.assertEqual((cola["Tovar"], cola["1C kodi"], cola["Shtrix-kod"], cola["Kategoriya"], cola["Narx"], cola["Aksiya narxi"],
                          cola["Chegirma (so'm)"], cola["Chegirma %"]),
                         ("Cola 1L", "P-COLA", "4780000000011", "Ichimliklar", 11000, 9900, 1100, 10))   # filial narxi (aksiya filiali)
        fanta = next(r for r in items if r["Aksiya ID"] == self.old)
        self.assertEqual((fanta["Narx"], fanta["Aksiya narxi"]), (10000, 9000))                           # belgilangan narx
        non = next(r for r in items if r["Aksiya ID"] == self.future)
        self.assertEqual((non["Narx"], non["Aksiya narxi"]), (4000, 2500))                                  # summa chegirmasi

        _, cats = self.rows(wb["Kategoriyalar"])
        self.assertEqual([(r["Aksiya ID"], r["Kategoriya"], r["1C kodi"], r["Kod"], r["Tovarlar soni"]) for r in cats],
                         [(self.bogo, "Ichimliklar", "CAT-ICH", "12", 2)])
        _, use = self.rows(wb["Foydalanish"])
        self.assertEqual(sorted((r["Aksiya ID"], r["Filial"], r["Cheklar soni"], r["Aksiya chegirmasi"]) for r in use),
                         sorted([(self.pct, "Chilonzor", 2, 6000), (self.bogo, "Yunusobod", 1, 12000)]))
        info = {r[0]: r[1] for r in wb["Ma'lumot"].iter_rows(values_only=True)}
        self.assertEqual((info["Kompaniya"], info["Aksiyalar"], info["Aktiv / noaktiv"], info["Jami aksiya chegirmasi"], info["Filtrlar"]),
                         ("Promo Market", 5, "4 / 1", 18000, "yo'q (hammasi)"))

    async def test_page_still_renders_with_excel_button(self):
        from apps.retail_admin import di
        from apps.retail_admin.routes import promotions_page
        di._current_section.set("promotions")
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await promotions_page(req("active=1"), session=s, user=self.adm)
        html = resp.body.decode()
        self.assertEqual(resp.status_code, 200)
        self.assertIn("format=xlsx", html)
        self.assertIn("Cola −10%", html)

    async def test_export_follows_filters(self):
        wb = await self.export("format=xlsx&active=1&kind=PRODUCT")
        _, promos = self.rows(wb["Aksiyalar"])
        self.assertEqual({r["ID"] for r in promos}, {self.pct, self.old, self.future})
        info = {r[0]: r[1] for r in wb["Ma'lumot"].iter_rows(values_only=True)}
        self.assertEqual(info["Filtrlar"], "turi: Tovarga chegirma; holat: aktiv")
        wb = await self.export(f"format=xlsx&branch_id={self.b1}")
        self.assertEqual({r["ID"] for r in self.rows(wb["Aksiyalar"])[1]}, {self.pct})


if __name__ == "__main__":
    unittest.main()
