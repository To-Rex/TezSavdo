"""Mijoz ilovasi (Korzinka uslubi, docs/Specification/backend-talablar.md) — real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_customer_app_catalog.py' -v

Tekshiriladi: aksiyadan `old_price` (filial, sana/kun oynasi, eng arzon narx, miqdor shartli — yorliq), qo'lda va
avtomatik yorliqlar, `discounted=1` (foiz bo'yicha tartib, sahifalash), kategoriya rasmi/rangi, sevimlilar, buyurtma
aksiya narxida → qabul qilingan sotuvda aksiya maydonlari, yig'uvchi o'rniga tovar aksiya bilan, tavsiyalar,
bannerlar (oyna, filial, tartib, rasm), karta rasmining kechiktirilgan tayyorlanishi, admin panel (yorliq, rang/rasm, bannerlar).
"""
import io
import os
import unittest
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlparse

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.requests import Request

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


def req(path: str, query: str = "") -> Request:
    scope = {"type": "http", "http_version": "1.1", "method": "GET", "scheme": "http", "server": ("test", 80), "client": ("127.0.0.1", 0),
             "root_path": "", "path": path, "raw_path": path.encode(), "query_string": query.encode(), "headers": [(b"host", b"test")]}
    return Request(scope)


def form_req(path: str, data: dict) -> Request:
    body = urlencode(data).encode()

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    scope = {"type": "http", "http_version": "1.1", "method": "POST", "scheme": "http", "server": ("test", 80), "client": ("127.0.0.1", 0),
             "root_path": "", "path": path, "raw_path": path.encode(), "query_string": b"",
             "headers": [(b"host", b"test"), (b"content-type", b"application/x-www-form-urlencoded"), (b"content-length", str(len(body)).encode())]}
    return Request(scope, receive)


def redirected(resp) -> tuple[str, dict]:
    url = urlparse(resp.headers["location"])
    return url.path, {k: v[0] for k, v in parse_qs(url.query).items()}


def png(width: int, height: int, mode: str = "RGB") -> bytes:
    from PIL import Image
    img = Image.new(mode, (width, height), (30, 140, 200, 255) if mode == "RGBA" else (30, 140, 200))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def transparent_png(width: int, height: int) -> bytes:
    """Chap uchdan biri shaffof, qolgani rangli — shaffoflik saqlanishini tekshirish uchun."""
    from PIL import Image
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    img.paste((200, 30, 30, 255), (width // 3, 0, width, height))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def opened(data: bytes):
    from PIL import Image
    return Image.open(io.BytesIO(data))


class Upload:
    def __init__(self, data: bytes, filename: str = "rasm.png"):
        self._data, self.filename = data, filename

    async def read(self, n: int = -1) -> bytes:
        return self._data if n < 0 else self._data[:n]


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class CustomerAppCatalogTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
                                           "PYTHON_DOTENV_DISABLED": "1", "PUBLIC_BASE_URL": "https://market.test"})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401
        import app  # noqa: F401 — admin shablonlari
        from apps.customer import recommendations as reco
        from apps.product import images

        self.tenancy = tenancy
        reco.clear_cache()
        self.addCleanup(reco.clear_cache)
        self.store = images.MemoryImageStore()
        images.use_store(self.store)
        self.addCleanup(images.use_store, None)
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases: list[str] = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Korzinka Demo", db_url=await self.new_db("tenant"))).id
        await self.seed()

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag: str) -> str:
        name = f"test_capp_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def seed(self):
        """Filiallar 1, 2. Kategoriyalar: Shirinliklar (A, B, E), Ichimliklar (C, D, F).
        Narxlar (kompaniya): A 10 000, B 5 000, C 8 000 (2-filialda 9 000), D 4 000, E 3 000 (nofaol), F 6 000.
        Aksiyalar: A −20% (hamma filial) va A 9 000 narxda (yomonroq); B 2+1 va −10% (kamida 3 ta) — yorliq;
        Ichimliklar −1 000 so'm faqat 2-filialda; muddati o'tgan, boshlanmagan, nofaol, boshqa kun — e'tiborsiz."""
        from apps.branch.models import Branch
        from apps.customer.control_models import CustomerAccount, CustomerCompanyLink, CustomerFavorite
        from apps.customer.models import Customer
        from apps.product.models import Category, Price, Product
        from apps.promotion.models import Promotion, PromotionCategory, PromotionProduct
        from apps.user.models import User, UserType

        now = datetime.now()
        other_day = str(now.isoweekday() % 7 + 1)
        async with self.tenancy.tenant_session(self.tid) as s:
            b1 = Branch(name="Markaz", company_id=self.tid, external_id="F-01")
            b2 = Branch(name="Chilonzor", company_id=self.tid, external_id="F-02")
            sweets, drinks = Category(name="Shirinliklar", company_id=self.tid), Category(name="Ichimliklar", company_id=self.tid)
            s.add_all([b1, b2, sweets, drinks])
            await s.flush()
            spec = (("A", "Asal", sweets, True), ("B", "Bulochka", sweets, True), ("C", "Choy", drinks, True),
                    ("D", "Dori", drinks, True), ("E", "Eski", sweets, False), ("F", "Fanta", drinks, True))
            prods = {k: Product(name=n, external_id=k, category_id=c.id, is_active=act) for k, n, c, act in spec}
            prods["A"].labels = ["Yangi", "", 5, "x" * 25, "Yangi", "Muzlatilgan"]   # tozalanadi: Yangi, Muzlatilgan
            self.adm = User(username="admin", email="a@m.uz", password="x", user_type=UserType.ADMIN, company_id=self.tid)
            self.cashier = User(username="kassir", email="k@m.uz", password="x", user_type=UserType.CASHIER, company_id=self.tid, branch_id=b2.id)
            self.picker = User(username="picker", email="p@m.uz", password="x", first_name="Sardor", user_type=UserType.PICKER,
                               company_id=self.tid, branch_id=b2.id)
            customer = Customer(name="Ali", phone_number="+998901112233", company_id=self.tid)
            s.add_all(list(prods.values()) + [self.adm, self.cashier, self.picker, customer])
            await s.flush()
            for k, price in (("A", 10000), ("B", 5000), ("C", 8000), ("D", 4000), ("E", 3000), ("F", 6000)):
                s.add(Price(product_id=prods[k].id, branch_id=None, company_id=self.tid, price=Decimal(price)))
            s.add(Price(product_id=prods["C"].id, branch_id=b2.id, company_id=self.tid, price=Decimal("9000")))

            def promo(name, products=(), categories=(), **kw):
                p = Promotion(name=name, company_id=self.tid, **{"discount_type": "PERCENT", "value": Decimal("0"), **kw})
                p.products = [PromotionProduct(product_id=prods[x].id) for x in products]
                p.categories = [PromotionCategory(category_id=c.id) for c in categories]
                s.add(p)
                return p

            self.p_a20 = promo("Asal −20%", ["A"], value=Decimal("20"), receipt_text="Asal aksiya")
            promo("Asal 9000", ["A"], discount_type="FIXED_PRICE", value=Decimal("9000"), priority=5)
            promo("Bulochka 2+1", ["B"], kind="BUY_X_GET_Y", buy_qty=Decimal("2"), get_qty=Decimal("1"), get_discount_percent=Decimal("100"))
            promo("Bulochka ulgurji", ["B"], value=Decimal("10"), min_qty=Decimal("3"))
            self.p_drinks = promo("Ichimliklar −1000", categories=[drinks], scope="CATEGORIES", discount_type="AMOUNT",
                                  value=Decimal("1000"), branch_id=b2.id)
            promo("Eskirgan", ["D"], value=Decimal("50"), end_date=now - timedelta(days=2))
            promo("Kelajakda", ["D"], value=Decimal("45"), start_date=now + timedelta(days=2))
            promo("Nofaol", ["D"], value=Decimal("40"), is_active=False)
            promo("Boshqa kun", scope="ALL", value=Decimal("30"), days_of_week=other_day)
            promo("Savat", scope="ALL", kind="CART", value=Decimal("5"), min_amount=Decimal("1000"))
            await s.commit()
            self.p_a20, self.p_drinks = SimpleNamespace(id=self.p_a20.id), SimpleNamespace(id=self.p_drinks.id)
            self.b1, self.b2 = b1.id, b2.id
            self.sweets, self.drinks = sweets.id, drinks.id
            self.pid = {k: p.id for k, p in prods.items()}
            self.customer_id = customer.id
        async with self.tenancy.control_session() as cs:
            acc = CustomerAccount(phone="+998901112233", name="Ali")
            cs.add(acc)
            await cs.flush()
            cs.add(CustomerCompanyLink(account_id=acc.id, tenant_id=self.tid, customer_id=self.customer_id, last_branch_id=self.b1, status="ACTIVE"))
            for ext in ("A", "C"):
                cs.add(CustomerFavorite(account_id=acc.id, tenant_id=self.tid, product_external_id=ext))
            await cs.commit()
            self.account = acc

    # ---- yordamchilar ----
    def account_patch(self):
        from apps.customer import mobile_routes

        async def fake(session, authorization=None):
            return self.account
        return patch.object(mobile_routes, "account_by_token", fake)

    async def catalog(self, branch_id=None, **kw):
        from apps.customer.mobile_routes import company_catalog
        with self.account_patch():
            async with self.tenancy.control_session() as cs:
                return await company_catalog(self.tid, request=None, search=kw.get("search"), category_id=kw.get("category_id"),
                                             limit=kw.get("limit", 100), branch_id=branch_id, after_id=kw.get("after_id"),
                                             discounted=kw.get("discounted", False), authorization="Bearer x", session=cs)

    async def recommendations(self, branch_id=None, cart=None, limit=12):
        from apps.customer.mobile_routes import company_recommendations
        with self.account_patch():
            async with self.tenancy.control_session() as cs:
                return await company_recommendations(self.tid, request=None, branch_id=branch_id, cart=cart, limit=limit,
                                                     authorization="Bearer x", session=cs)

    async def banners(self, branch_id=None):
        from apps.customer.mobile_routes import company_banners
        with self.account_patch():
            async with self.tenancy.control_session() as cs:
                return await company_banners(self.tid, request=None, branch_id=branch_id, authorization="Bearer x", session=cs)

    async def admin_post(self, fn, section, *args, **form):
        from apps.retail_admin import di
        di._current_section.set(section)
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await fn(*args, session=s, user=self.adm, **form)
        self.assertEqual(resp.status_code, 303)
        return redirected(resp)

    async def admin_page(self, fn, section, path, *args, **kw):
        from apps.retail_admin import di
        di._current_section.set(section)
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await fn(*args, req(path), session=s, user=self.adm, **kw)
        self.assertEqual(resp.status_code, 200, path)
        return resp.body.decode()

    # ---- aksiya narxi va yorliqlar ----
    async def test_offers_engine_rules(self):
        from apps.customer import catalog_service
        from apps.customer import promo_pricing as pp

        async with self.tenancy.tenant_session(self.tid) as ts:
            base1 = await catalog_service.effective_prices_detailed(ts, self.tid, self.b1)
            offers, labels = await pp.offers_for(ts, self.tid, self.b1, base1)
            a = offers[self.pid["A"]]
            self.assertEqual((a.price, a.old_price, a.promotion_id, a.promotion_name, a.percent), (Decimal("8000.00"), Decimal("10000"), self.p_a20.id, "Asal aksiya", 20))
            self.assertFalse(offers[self.pid["B"]].discounted)                        # miqdor shartli — narx o'zgarmaydi
            self.assertEqual(labels[self.pid["B"]], ["2+1", "−10% (kamida 3 ta)"])
            for k in ("C", "D", "F"):                                                  # 2-filial aksiyasi, eskirgan/nofaol/boshqa kun
                self.assertFalse(offers[self.pid[k]].discounted, k)
            base2 = await catalog_service.effective_prices_detailed(ts, self.tid, self.b2)
            offers2, _ = await pp.offers_for(ts, self.tid, self.b2, base2)
            self.assertEqual((offers2[self.pid["C"]].price, offers2[self.pid["C"]].old_price), (Decimal("8000.00"), Decimal("9000")))
            self.assertEqual((offers2[self.pid["D"]].price, offers2[self.pid["D"]].percent), (Decimal("3000.00"), 25))
            self.assertEqual(offers2[self.pid["C"]].promotion_id, self.p_drinks.id)
            # boshqa kun aksiyasi bugun emas — o'sha kun kelsa ishlaydi
            tomorrow = datetime.now() + timedelta(days=1)
            offers3, _ = await pp.offers_for(ts, self.tid, self.b1, base1, now=tomorrow.replace(hour=12))
            self.assertEqual(offers3[self.pid["F"]].price, Decimal("4200.00"))         # −30% (hamma tovar)
            self.assertEqual(offers3[self.pid["A"]].price, Decimal("7000.00"))         # eng arzoni: −30% < −20%
        # chegirma narxi oddiydan katta/teng bo'lsa — chegirma emas; 0 dan katta bo'lishi shart
        promo = pp.ActivePromo(id=1, name="x", kind="PRODUCT", scope="ALL", discount_type="FIXED_PRICE", value=Decimal("12000"),
                               min_qty=Decimal("0"), priority=0)
        self.assertIsNone(promo.unit_price(Decimal("10000")))
        promo.discount_type, promo.value = "AMOUNT", Decimal("10000")
        self.assertIsNone(promo.unit_price(Decimal("10000")))
        self.assertEqual(pp.clean_labels(["  Yangi ", "Yangi", "", None, 7, "a" * 21, "Hit"]), ["Yangi", "Hit"])
        self.assertEqual(pp.clean_labels("Yangi"), [])

    async def test_catalog_fields_discounted_filter_and_favorites(self):
        from apps.customer.mobile_routes import list_favorites

        r = await self.catalog()                                       # sukut — oxirgi tanlangan 1-filial
        self.assertEqual(r["branch_id"], self.b1)
        by = {p["external_id"]: p for p in r["products"]}
        self.assertEqual(set(by), {"A", "B", "C", "D", "F"})           # nofaol E yo'q
        self.assertEqual((by["A"]["price"], by["A"]["old_price"]), (8000.0, 10000.0))
        self.assertEqual(by["A"]["labels"], ["Yangi", "Muzlatilgan"])
        self.assertEqual((by["B"]["price"], by["B"]["old_price"], by["B"]["labels"]), (5000.0, None, ["2+1", "−10% (kamida 3 ta)"]))
        self.assertEqual((by["C"]["price"], by["C"]["old_price"], by["C"]["labels"]), (8000.0, None, []))
        self.assertIsNone(by["A"]["image_url"])                        # rasm yo'q — null
        for p in r["products"]:                                        # eski maydonlar joyida
            self.assertTrue({"external_id", "name", "unit", "is_weighted", "category_id", "category_name", "price", "thumb_url"} <= set(p))
            self.assertTrue(p["old_price"] is None or p["old_price"] > p["price"])

        r2 = await self.catalog(self.b2)
        by2 = {p["external_id"]: (p["price"], p["old_price"]) for p in r2["products"]}
        self.assertEqual(by2, {"A": (8000.0, 10000.0), "B": (5000.0, None), "C": (8000.0, 9000.0), "D": (3000.0, 4000.0), "F": (5000.0, 6000.0)})

        # discounted=1: faqat chegirmalilar, foiz bo'yicha kamayish (D 25, A 20, F 17, C 11), sahifalash
        d = await self.catalog(self.b2, discounted=True)
        self.assertEqual([p["external_id"] for p in d["products"]], ["D", "A", "F", "C"])
        p1 = await self.catalog(self.b2, discounted=True, limit=2)
        self.assertEqual(([p["external_id"] for p in p1["products"]], p1["has_more"], p1["last_id"]), (["D", "A"], True, self.pid["A"]))
        p2 = await self.catalog(self.b2, discounted=True, limit=2, after_id=p1["last_id"])
        self.assertEqual(([p["external_id"] for p in p2["products"]], p2["has_more"]), (["F", "C"], False))
        self.assertEqual([p["external_id"] for p in (await self.catalog(self.b2, discounted=True, category_id=self.drinks))["products"]], ["D", "F", "C"])
        self.assertEqual([p["external_id"] for p in (await self.catalog(self.b2, discounted=True, search="cho"))["products"]], ["C"])
        self.assertEqual([p["external_id"] for p in (await self.catalog(self.b1, discounted=True))["products"]], ["A"])
        self.assertTrue(len(d["categories"]) == 2)

        # Sevimlilar: aksiya narxi + old_price + image_url
        with self.account_patch():
            async with self.tenancy.control_session() as cs:
                fav = await list_favorites(None, limit=300, before_id=None, branch_id=self.b2, authorization="Bearer x", session=cs)
        fb = {f["product_external_id"]: f for f in fav["favorites"]}
        self.assertEqual((fb["A"]["price"], fb["A"]["old_price"]), (8000.0, 10000.0))
        self.assertEqual((fb["C"]["price"], fb["C"]["old_price"]), (8000.0, 9000.0))
        self.assertIn("image_url", fb["A"])

    # ---- kategoriya rasmi va rangi (admin → katalog → public rasm) ----
    async def test_category_tile_admin_and_catalog(self):
        from apps.customer.mobile_routes import category_image
        from apps.product.category_images import normalize_color
        from apps.retail_admin.routes import catalog_page, category_image_delete, category_image_upload, category_update_panel

        self.assertEqual(normalize_color("#f8d7e3"), "#F8D7E3")
        self.assertEqual(normalize_color("#80F8D7E3"), "#80F8D7E3")
        self.assertEqual(normalize_color(" f8d7e3 "), "#F8D7E3")                     # panjarasiz ham qabul qilinadi
        for bad in ("#FFF", "red", "#GG0000", "##F8D7E3", "", None):
            self.assertIsNone(normalize_color(bad))

        path, q = await self.admin_post(category_update_panel, "catalog", self.sweets,
                                        form_req("/x", {"name": "Shirinliklar", "color": "#f8d7e3"}), name="Shirinliklar", external_id="")
        self.assertEqual(q.get("msg"), "Saqlandi")
        path, q = await self.admin_post(category_update_panel, "catalog", self.drinks,
                                        form_req("/x", {"name": "Ichimliklar", "color": "qizil"}), name="Ichimliklar", external_id="")
        self.assertIn("err", q)
        path, q = await self.admin_post(category_image_upload, "catalog", self.sweets, file=Upload(transparent_png(900, 300)))
        self.assertIn("rasmi saqlandi", q["msg"])
        key = f"categories/{self.tid}/{self.sweets}.webp"
        tile = opened(self.store.objects[key])
        self.assertEqual((tile.size, tile.mode), ((300, 100), "RGBA"))                # 300×200 ichiga sig'adi, kesilmaydi
        self.assertEqual(tile.getpixel((10, 50))[3], 0)                                 # shaffoflik saqlanadi
        path, q = await self.admin_post(category_image_upload, "catalog", self.drinks, file=Upload(b"rasm emas"))
        self.assertIn("err", q)
        # forma rang maydonisiz (eski) — rang tegilmaydi
        await self.admin_post(category_update_panel, "catalog", self.sweets, form_req("/x", {"name": "Shirinliklar"}), name="Shirinliklar", external_id="")

        r = await self.catalog()
        cats = {c["id"]: c for c in r["categories"]}
        self.assertEqual(cats[self.sweets]["color"], "#F8D7E3")
        self.assertTrue(cats[self.sweets]["image_url"].startswith(f"https://market.test/api/v1/mobile/companies/{self.tid}/categories/{self.sweets}/image?v="))
        self.assertEqual((cats[self.drinks]["color"], cats[self.drinks]["image_url"]), (None, None))
        async with self.tenancy.control_session() as cs:
            resp = await category_image(self.tid, self.sweets, SimpleNamespace(headers={}), session=cs)
            self.assertEqual((resp.status_code, resp.media_type), (200, "image/webp"))
            with self.assertRaises(HTTPException):
                await category_image(self.tid, self.drinks, SimpleNamespace(headers={}), session=cs)
        html = await self.admin_page(catalog_page, "catalog", "/retail-admin/catalog")
        self.assertIn(f"/categories/{self.sweets}/image?v=", html)
        self.assertIn("#F8D7E3", html)

        path, q = await self.admin_post(category_image_delete, "catalog", self.sweets)
        self.assertIn("msg", q)
        self.assertNotIn(key, self.store.objects)
        r = await self.catalog()
        self.assertIsNone({c["id"]: c for c in r["categories"]}[self.sweets]["image_url"])

    # ---- buyurtma: aksiya narxi saqlanadi, sotuvda aksiya maydonlari ----
    async def test_order_promo_price_and_accepted_sale(self):
        from sqlalchemy.orm import selectinload

        from apps.customer import catalog_service
        from apps.customer import picking_service as svc
        from apps.customer.control_models import CustomerOrder, CustomerOrderItem
        from apps.customer.order_routes import accept_order_endpoint
        from apps.customer.picking_routes import PickItemIn, claim_order, complete_order, picking_detail, set_item
        from apps.sale.models import Sale

        async def make_order(lines):
            async with self.tenancy.tenant_session(self.tid) as ts:
                rows = await catalog_service.build_order_items(ts, self.tid, [{"product_external_id": e, "quantity": q} for e, q in lines], branch_id=self.b2)
            async with self.tenancy.control_session() as cs:
                order = CustomerOrder(account_id=self.account.id, tenant_id=self.tid, customer_id=self.customer_id, branch_id=self.b2,
                                      total_amount=sum((r["amount"] for r in rows), Decimal("0")), address="Chilonzor 1")
                cs.add(order)
                await cs.flush()
                for r in rows:
                    cs.add(CustomerOrderItem(order_id=order.id, **r))
                await cs.commit()
                return order.id, rows

        async def call(fn, user, *args, **kw):
            async with self.tenancy.tenant_session(self.tid) as ts, self.tenancy.control_session() as cs:
                return await fn(*args, session=ts, control=cs, user=user, **kw)

        async def call_c(fn, user, *args, **kw):
            async with self.tenancy.tenant_session(self.tid) as ts, self.tenancy.control_session() as cs:  # noqa: F841
                return await fn(*args, control=cs, user=user, **kw)

        async def sale_of(oid):
            async with self.tenancy.tenant_session(self.tid) as ts:
                return (await ts.execute(select(Sale).options(selectinload(Sale.items)).where(Sale.external_id == f"MO-{oid}"))).scalar_one()

        oid, rows = await make_order([("C", "2"), ("B", "3")])
        by = {r["product_external_id"]: r for r in rows}
        self.assertEqual((by["C"]["price"], by["C"]["old_price"], by["C"]["promotion_id"], by["C"]["amount"]),
                         (Decimal("8000.00"), Decimal("9000"), self.p_drinks.id, Decimal("16000.00")))
        self.assertNotIn("old_price", by["B"])                                     # miqdor shartli aksiya — narx oddiy
        self.assertEqual(by["B"]["price"], Decimal("5000"))
        res = await call(accept_order_endpoint, self.cashier, oid)
        self.assertEqual(res["status"], "ACCEPTED")
        sale = await sale_of(oid)
        self.assertEqual((Decimal(sale.total_amount), Decimal(sale.discount_amount), Decimal(sale.promo_discount)),
                         (Decimal("31000"), Decimal("2000"), Decimal("2000")))
        items = {i.product_id: i for i in sale.items}
        c = items[self.pid["C"]]
        self.assertEqual((Decimal(c.price), Decimal(c.amount), Decimal(c.discount), Decimal(c.promo_discount), c.promotion_id, c.promotion_name),
                         (Decimal("9000"), Decimal("18000"), Decimal("2000"), Decimal("2000"), self.p_drinks.id, "Ichimliklar −1000"))
        b = items[self.pid["B"]]
        self.assertEqual((Decimal(b.price), Decimal(b.amount), Decimal(b.discount), b.promotion_id), (Decimal("5000"), Decimal("15000"), Decimal("0"), None))

        # Yig'uvchi: B o'rniga D (2-filialda aksiyada 3 000, eski 4 000) → sotuvda D aksiya bilan
        oid2, _ = await make_order([("B", "2")])
        await call_c(claim_order, self.picker, oid2)
        d = await call(picking_detail, self.picker, oid2)
        r = await call(set_item, self.picker, oid2, d["items"][0]["id"], PickItemIn(status="SUBSTITUTED", substitute_external_id="D"))
        self.assertEqual((r["item"]["substitute"]["price"], r["item"]["effective_amount"]), (3000.0, 6000.0))
        async with self.tenancy.control_session() as cs:
            it = (await svc.items_of(cs, oid2))[0]
            self.assertEqual((Decimal(it.substitute_old_price), it.substitute_promotion_id), (Decimal("4000"), self.p_drinks.id))
        await call(complete_order, self.picker, oid2, None)
        await call(accept_order_endpoint, self.cashier, oid2)
        sale2 = await sale_of(oid2)
        (line,) = sale2.items
        self.assertEqual((line.product_id, Decimal(line.price), Decimal(line.amount), Decimal(line.discount), line.promotion_id),
                         (self.pid["D"], Decimal("4000"), Decimal("8000"), Decimal("2000"), self.p_drinks.id))
        self.assertEqual((Decimal(sale2.total_amount), Decimal(sale2.discount_amount)), (Decimal("6000"), Decimal("2000")))

    # ---- tavsiyalar ----
    async def test_recommendations(self):
        from apps.sale.models import Sale, SaleItem, SaleStatus

        now = datetime.now()
        n = 0
        async with self.tenancy.tenant_session(self.tid) as s:
            async def sale(codes, branch, **kw):
                nonlocal n
                n += 1
                sl = Sale(external_id=f"T-{n}", total_amount=Decimal("1"), branch_id=branch, **kw)
                s.add(sl)
                await s.flush()
                for c in codes:
                    s.add(SaleItem(sale_id=sl.id, product_id=self.pid[c], quantity=Decimal("1"), price=Decimal("1"), amount=Decimal("1")))
            for codes in (("A", "F"), ("A", "F"), ("A", "F", "D"), ("B",), ("B",), ("B", "C"), ("B", "C")):
                await sale(codes, self.b1)
            await sale(("A", "C"), self.b1, status=SaleStatus.CANCELLED)                    # bekor — hisobga kirmaydi
            await sale(("A", "B"), self.b1, deleted_at=now)                                  # o'chirilgan
            await sale(("A", "B"), self.b1, created_at=now - timedelta(days=120))            # 90 kundan eski
            await sale(("A", "B"), self.b2)                                                  # boshqa filial
            await s.commit()

        r = await self.recommendations(self.b1, cart="A")
        self.assertEqual([p["external_id"] for p in r["products"]], ["F", "D", "B", "C"])    # birga → kategoriya → ommabop
        self.assertEqual(r["branch_id"], self.b1)
        r = await self.recommendations(self.b1)                                                 # bo'sh savat: chegirmali, ommabop
        self.assertEqual([p["external_id"] for p in r["products"]], ["A", "B", "F", "C", "D"])
        self.assertEqual((r["products"][0]["price"], r["products"][0]["old_price"]), (8000.0, 10000.0))
        self.assertEqual(len((await self.recommendations(self.b1, limit=2))["products"]), 2)
        r = await self.recommendations(self.b2)                                                 # 2-filial chegirmalari foiz bo'yicha
        self.assertEqual([p["external_id"] for p in r["products"]], ["D", "A", "F", "C", "B"])
        r = await self.recommendations(None, cart="A,B,C,D,F")                                  # hammasi savatda — bo'sh
        self.assertEqual(r["products"], [])
        r = await self.recommendations(self.b1, cart="NOMALUM")                                 # noma'lum kod — bo'sh savat kabi
        self.assertEqual([p["external_id"] for p in r["products"]], ["A", "B", "F", "C", "D"])
        # nofaol tovar tavsiyaga chiqmaydi
        async with self.tenancy.tenant_session(self.tid) as s:
            await s.execute(text("UPDATE products SET is_active = false WHERE external_id = 'F'"))
            await s.commit()
        r = await self.recommendations(self.b1, cart="A")
        self.assertNotIn("F", [p["external_id"] for p in r["products"]])

    # ---- karta rasmi: eski (karta yo'q) rasmlar uchun birinchi so'rovda tayyorlanadi ----
    async def test_card_image_lazy_backfill(self):
        from apps.customer.mobile_routes import product_image
        from apps.product import images

        async with self.tenancy.tenant_session(self.tid) as s:
            from apps.product.models import Product
            p = await s.get(Product, self.pid["A"])
            out, _meta = images.process(png(1600, 800))
            self.store.put(images.object_key(self.tid, p.id, "large"), out["large"], "image/webp")
            p.image_updated_at = datetime.now().replace(microsecond=0)
            await s.commit()
        self.assertNotIn(images.object_key(self.tid, self.pid["A"], "card"), self.store.objects)
        async with self.tenancy.control_session() as cs:
            resp = await product_image(self.tid, self.pid["A"], SimpleNamespace(headers={}), size="card", session=cs)
        self.assertEqual(opened(resp.body).size, (400, 400))
        self.assertIn(images.object_key(self.tid, self.pid["A"], "card"), self.store.objects)
        card = opened(self.store.objects[images.object_key(self.tid, self.pid["A"], "card")]).convert("RGBA")
        self.assertEqual(card.getpixel((200, 10))[3], 0)                                       # kesilmagan: tepasi shaffof
        r = await self.catalog()
        a = next(p for p in r["products"] if p["external_id"] == "A")
        self.assertIn("size=card", a["image_url"])
        self.assertIn("size=large", a["image_large_url"])

    # ---- bannerlar: admin → mobil ----
    async def test_banners_admin_and_mobile(self):
        from apps.banner.models import Banner
        from apps.customer.mobile_routes import banner_image
        from apps.retail_admin.banner_pages import banner_create, banner_delete, banner_toggle, banner_update, banners_page

        now = datetime.now()
        fmt = "%Y-%m-%dT%H:%M"

        async def create(title, file=True, **kw):
            form = dict(title=title, link_type="", link_value="", starts_at="", ends_at="", sort_order="0", branch_id="", is_active="1")
            form.update(kw)
            return await self.admin_post(banner_create, "banners", file=Upload(png(1200, 1200)) if file else None, **form)

        _, q = await create("Hamma uchun", link_type="category", link_value=str(self.sweets), sort_order="2")
        self.assertIn("qo'shildi", q["msg"])
        _, q = await create("Chilonzor", link_type="url", link_value="https://lola.uz/aksiya", sort_order="1", branch_id=str(self.b2))
        self.assertIn("msg", q)
        await create("Kelajak", starts_at=(now + timedelta(days=1)).strftime(fmt))
        await create("Tugagan", ends_at=(now - timedelta(days=1)).strftime(fmt))
        await create("To'xtatilgan", is_active="")
        _, q = await create("Tovar", link_type="product", link_value=str(self.pid["C"]), sort_order="3")   # id → 1C kodi
        # xatolar
        for kw, needle in ((dict(link_type="url", link_value="http://x.uz"), "https"), (dict(link_type="category", link_value="999"), "topilmadi"),
                           (dict(link_type="product", link_value="YOQ"), "topilmadi"), (dict(link_type="promotion", link_value="abc"), "son"),
                           (dict(starts_at="2026-11-10T00:00", ends_at="2026-11-01T00:00"), "Tugash"), (dict(branch_id="9999"), "Filial")):
            _, q = await create("Xato", **kw)
            self.assertIn(needle, q.get("err", ""), kw)
        _, q = await create("Rasmsiz", file=False)
        self.assertIn("rasm", q["err"])
        _, q = await create("", link_type="")
        self.assertIn("Sarlavha", q["err"])
        async with self.tenancy.tenant_session(self.tid) as s:
            rows = {b.title: b for b in (await s.execute(select(Banner))).scalars().all()}
            self.assertEqual(set(rows), {"Hamma uchun", "Chilonzor", "Kelajak", "Tugagan", "To'xtatilgan", "Tovar"})
            self.assertEqual((rows["Tovar"].link_type, rows["Tovar"].link_value), ("product", "C"))
            s.add(Banner(title="Rasmi yo'q", company_id=self.tid, is_active=True))           # rasmsiz — chiqmaydi
            await s.commit()
            ids = {t: b.id for t, b in rows.items()}
        key = f"banners/{self.tid}/{ids['Hamma uchun']}.webp"
        self.assertEqual(opened(self.store.objects[key]).size, (600, 800))                  # 3:4, 600×800

        r1 = await self.banners(self.b1)
        self.assertEqual([b["title"] for b in r1["banners"]], ["Hamma uchun", "Tovar"])
        first = r1["banners"][0]
        self.assertEqual(first["link"], {"type": "category", "value": str(self.sweets)})
        self.assertTrue(first["image_url"].startswith(f"https://market.test/api/v1/mobile/companies/{self.tid}/banners/{ids['Hamma uchun']}/image?v="))
        self.assertIsNone(first["starts_at"])
        r2 = await self.banners(self.b2)
        self.assertEqual([b["title"] for b in r2["banners"]], ["Chilonzor", "Hamma uchun", "Tovar"])
        self.assertEqual(r2["banners"][0]["link"], {"type": "url", "value": "https://lola.uz/aksiya"})
        self.assertEqual([b["title"] for b in (await self.banners())["banners"]], ["Hamma uchun", "Tovar"])   # sukut — 1-filial

        # tahrirlash (rasmsiz — eski rasm qoladi), to'xtatish, o'chirish
        _, q = await self.admin_post(banner_update, "banners", ids["Kelajak"], title="Endi faol", link_type="promotion", link_value=str(self.p_a20.id),
                                     starts_at=(now - timedelta(hours=1)).strftime(fmt), ends_at=(now + timedelta(days=3)).strftime(fmt),
                                     sort_order="0", branch_id="", is_active="1", file=None)
        self.assertEqual(q.get("msg"), "Saqlandi")
        r1 = await self.banners(self.b1)
        self.assertEqual([b["title"] for b in r1["banners"]], ["Endi faol", "Hamma uchun", "Tovar"])
        self.assertEqual(r1["banners"][0]["link"], {"type": "promotion", "value": str(self.p_a20.id)})
        self.assertTrue(r1["banners"][0]["starts_at"] and r1["banners"][0]["ends_at"])
        await self.admin_post(banner_toggle, "banners", ids["Hamma uchun"])
        await self.admin_post(banner_delete, "banners", ids["Tovar"])
        self.assertEqual([b["title"] for b in (await self.banners(self.b1))["banners"]], ["Endi faol"])

        async with self.tenancy.control_session() as cs:
            resp = await banner_image(self.tid, ids["Hamma uchun"], SimpleNamespace(headers={}), session=cs)
            self.assertEqual((resp.status_code, resp.media_type), (200, "image/webp"))
            with self.assertRaises(HTTPException):
                await banner_image(self.tid, 9999, SimpleNamespace(headers={}), session=cs)

        html = await self.admin_page(banners_page, "banners", "/retail-admin/banners")
        for needle in ("Endi faol", "Chilonzor", "Tugagan", "Rasmsiz", "Kategoriya: Shirinliklar", "https://lola.uz/aksiya"):
            self.assertIn(needle, html)
        self.assertNotIn("<b>Tovar</b>", html)                                              # o'chirilgan
        # faqat ko'ruvchi rol (kassir) yoza olmaydi
        from apps.retail_admin import di
        di._current_section.set("banners")
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await banner_toggle(ids["Chilonzor"], session=s, user=self.cashier)
        self.assertIn("err", redirected(resp)[1])

    # ---- admin: tovar yorliqlari ----
    async def test_admin_product_labels(self):
        from apps.product.models import Product
        from apps.retail_admin.routes import product_detail, product_update

        form = dict(name="Bulochka", unit="dona", vat_rate="0", cost_price="", min_stock="", min_stock_field="", category_id=str(self.sweets),
                    brand_id="", sku="", mxik_code="", package_code="", gtin="", is_marked="", is_weighted="", is_active="1")
        _, q = await self.admin_post(product_update, "products", self.pid["B"], labels="Yangi, Variantlar bor, ,Yangi, " + "z" * 30, labels_field="1", **form)
        self.assertIn("msg", q)
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual((await s.get(Product, self.pid["B"])).labels, ["Yangi", "Variantlar bor"])
        _, q = await self.admin_post(product_update, "products", self.pid["B"], labels="", labels_field="", **form)   # eski forma — tegilmaydi
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual((await s.get(Product, self.pid["B"])).labels, ["Yangi", "Variantlar bor"])
        r = await self.catalog()
        b = next(p for p in r["products"] if p["external_id"] == "B")
        self.assertEqual(b["labels"], ["Yangi", "Variantlar bor", "2+1", "−10% (kamida 3 ta)"])
        _, q = await self.admin_post(product_update, "products", self.pid["B"], labels="", labels_field="1", **form)    # tozalash
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertIsNone((await s.get(Product, self.pid["B"])).labels)
        _, q = await self.admin_post(product_update, "products", self.pid["A"], labels="Yangi", labels_field="1", **{**form, "name": "Asal"})
        from apps.retail_admin import di
        di._current_section.set("products")
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as cs:
            resp = await product_detail(self.pid["A"], req(f"/retail-admin/products/{self.pid['A']}"), session=s, control=cs, user=self.adm)
        html = resp.body.decode()
        self.assertIn('name="labels"', html)
        self.assertIn('value="Yangi"', html)


if __name__ == "__main__":
    unittest.main()
