"""Kitchen v2.1 (spec v2 U11, U13, U14) — v2 katalog/mijoz yozuvlari (external_id, idempotent, versiya v1/1C yozuvi bilan
to'qnashuvni aniqlaydi, umumiy spravochnik o'zgarmaydi), filial narxi versiyasi va tarixi, menyu proyeksiyasi (narx,
oshxona sozlamasi, mavjudlik, rasm), carry-forward (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_kitchen_v2_catalog.py' -v
"""
import json
import os
import unittest
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


class FakeRequest:
    def __init__(self, method="POST", path="/k", key=None):
        self.method, self.headers = method, ({"Idempotency-Key": key or str(uuid.uuid4())})
        self.url = SimpleNamespace(path=path, scheme="https", netloc="t", query="")
        self.state = SimpleNamespace()


def body(resp):
    return json.loads(resp.body)


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class KitchenV2CatalogTests(unittest.IsolatedAsyncioTestCase):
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
        self.tid = (await tenancy.create_tenant("Kitchen V2 catalog", db_url=await self.new_db("tenant"))).id
        from apps.branch.models import Branch
        from apps.product.models import Category, Price, Product
        from apps.user.models import User, UserType

        async with tenancy.tenant_session(self.tid) as s:
            b = Branch(name="Chilonzor", company_id=self.tid, external_id="F-01")
            s.add(b)
            await s.flush()
            self.b1 = b.id
            mk = lambda name, t, **kw: User(username=name, email=f"{name}@k.uz", password="x", user_type=t, company_id=self.tid, **kw)  # noqa: E731
            self.owner, self.manager = mk("owner", UserType.CEO), mk("manager", UserType.MANAGER, branch_id=b.id)
            self.cashier, self.waiter = mk("cashier", UserType.CASHIER, branch_id=b.id), mk("waiter", UserType.WAITER, branch_id=b.id)
            self.storekeeper, self.cook = mk("store", UserType.WAREHOUSE, branch_id=b.id), mk("cook", UserType.COOK, branch_id=b.id)
            gcat = Category(name="Umumiy", external_id="G-CAT")
            gprod = Product(name="Umumiy suv", external_id="G-SUV")
            s.add_all([self.owner, self.manager, self.cashier, self.waiter, self.storekeeper, self.cook, gcat, gprod])
            await s.flush()
            s.add(Price(product_id=gprod.id, price=Decimal("4000"), company_id=self.tid))
            await s.commit()
            self.gcat, self.gprod = gcat.id, gprod.id

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_kv2c_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def call(self, fn, user, *args, **kw):
        async with self.tenancy.tenant_session(self.tid) as s:
            return await fn(*args, session=s, user=user, **kw)

    async def v1_write(self, model, row_id, **vals):
        """Eski v1/retail/1C yo'li: ORM orqali yozuv — `updated_at` yangilanadi."""
        async with self.tenancy.tenant_session(self.tid) as s:
            await s.execute(update(model).where(model.id == row_id).values(**vals, updated_at=datetime.now() + timedelta(seconds=1)))
            await s.commit()

    async def test_catalog_prices_and_customers(self):
        from apps.customer.models import Customer
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.routes_catalog import (create_category, create_customer, create_product, customer_by_external,
                                                    get_branch_price, patch_category, patch_customer, patch_product,
                                                    price_history, product_by_external, put_branch_price)
        from apps.kitchen.v2.schemas import (BranchPricePut, CatalogProductIn, CatalogProductPatch, CategoryIn, CategoryPatch,
                                             CustomerIn, CustomerPatch)
        from apps.product.models import Category, Price, Product

        M, O = self.manager, self.owner
        # --- kategoriya ---
        key = str(uuid.uuid4())
        c = body(await self.call(create_category, O, CategoryIn(external_id="cat-1", name="Salatlar"), FakeRequest(key=key), branch_id=None))
        self.assertEqual((c["external_id"], c["name"], c["company_id"]), ("cat-1", "Salatlar", self.tid))
        self.assertEqual(body(await self.call(create_category, O, CategoryIn(external_id="cat-1", name="Salatlar"), FakeRequest(key=key), branch_id=None)), c)
        again = await self.call(create_category, M, CategoryIn(external_id="cat-1", name="Boshqa nom"), FakeRequest(), branch_id=None)
        self.assertEqual((again.status_code, body(again)["id"]), (200, c["id"]))                      # timeout retry — dublikat yo'q
        with self.assertRaises(V2Error) as ctx:
            await self.call(create_category, M, CategoryIn(external_id="G-CAT", name="x"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "EXTERNAL_ID_TAKEN")
        with self.assertRaises(V2Error) as ctx:
            await self.call(patch_category, M, self.gcat, CategoryPatch(expected_version=0, name="x"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "GLOBAL_READONLY")
        c2 = body(await self.call(patch_category, M, c["id"], CategoryPatch(expected_version=c["version"], name="Salatlar va gazaklar"), FakeRequest(), branch_id=None))
        self.assertNotEqual(c2["version"], c["version"])
        await self.v1_write(Category, c["id"], name="1C dan nom")                                     # parallel v1 yozuvi
        with self.assertRaises(V2Error) as ctx:
            await self.call(patch_category, M, c["id"], CategoryPatch(expected_version=c2["version"], name="Eski versiya"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "VERSION_CONFLICT")

        # --- tovar ---
        with self.assertRaises(V2Error) as ctx:
            await self.call(create_product, self.waiter, CatalogProductIn(external_id="p-1", name="x"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")
        p = body(await self.call(create_product, self.storekeeper, CatalogProductIn(external_id="p-1", category_id=c["id"], name="Achchiq-chuchuk"), FakeRequest(), branch_id=None))
        self.assertEqual((p["name"], p["category_id"], p["is_active"], p["unit"]), ("Achchiq-chuchuk", c["id"], True, "dona"))
        self.assertEqual((await self.call(product_by_external, self.cashier, "p-1", branch_id=None))["id"], p["id"])
        p2 = body(await self.call(patch_product, M, p["id"], CatalogProductPatch(expected_version=p["version"], name="Achchiq-chuchuk salati"), FakeRequest(), branch_id=None))
        self.assertEqual((p2["name"], p2["category_id"]), ("Achchiq-chuchuk salati", c["id"]))         # o'zgarmagan maydon saqlanadi
        with self.assertRaises(V2Error) as ctx:
            await self.call(patch_product, M, self.gprod, CatalogProductPatch(expected_version=0, is_active=False), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "GLOBAL_READONLY")

        # --- filial narxi va tarixi ---
        with self.assertRaises(V2Error) as ctx:
            await self.call(put_branch_price, self.cashier, p["id"], BranchPricePut(expected_version=0, price="45000", reason="x"), FakeRequest())
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")
        none = await self.call(get_branch_price, M, p["id"], branch_id=None)
        self.assertEqual((none["price"], none["version"]), (None, 0))
        pr = body(await self.call(put_branch_price, M, p["id"], BranchPricePut(expected_version=0, price="40000", reason="Boshlang'ich"), FakeRequest()))
        pr2 = body(await self.call(put_branch_price, M, p["id"], BranchPricePut(expected_version=pr["version"], price="45000", reason="Narx yangilandi"), FakeRequest()))
        self.assertEqual((pr2["price"], pr2["currency"], pr2["branch_id"]), ("45000.00", "UZS", self.b1))
        async with self.tenancy.tenant_session(self.tid) as s:   # 1C/retail filial narxini yozdi (v1 set-to-value)
            price_id = (await s.execute(select(Price.id).where(Price.product_id == p["id"], Price.branch_id == self.b1))).scalar()
        await self.v1_write(Price, price_id, price=Decimal("47000"))
        with self.assertRaises(V2Error) as ctx:
            await self.call(put_branch_price, M, p["id"], BranchPricePut(expected_version=pr2["version"], price="50000", reason="x"), FakeRequest())
        self.assertEqual(ctx.exception.code, "VERSION_CONFLICT")
        hist = await self.call(price_history, M, p["id"], branch_id=None, cursor=None, limit=1)
        self.assertEqual([(h["old_price"], h["new_price"], h["reason"]) for h in hist.items], [("40000.00", "45000.00", "Narx yangilandi")])
        rest = await self.call(price_history, M, p["id"], branch_id=None, cursor=hist.next_cursor, limit=10)
        self.assertEqual([(h["old_price"], h["new_price"]) for h in rest.items], [(None, "40000.00")])

        # --- mijoz ---
        k = str(uuid.uuid4())
        cu = body(await self.call(create_customer, self.cashier, CustomerIn(external_id="cust-1", name="Test mijoz", phone="+998 90 000 00 01"), FakeRequest(key=k), branch_id=None))
        self.assertEqual((cu["phone"], cu["balance"], cu["external_id"]), ("+998900000001", "0.00", "cust-1"))
        self.assertEqual(body(await self.call(create_customer, self.cashier, CustomerIn(external_id="cust-1", name="Test mijoz", phone="+998 90 000 00 01"), FakeRequest(key=k), branch_id=None)), cu)
        dup = await self.call(create_customer, self.cashier, CustomerIn(external_id="cust-1", name="Boshqa"), FakeRequest(), branch_id=None)
        self.assertEqual((dup.status_code, body(dup)["id"]), (200, cu["id"]))
        same_phone = body(await self.call(create_customer, self.cashier, CustomerIn(external_id="cust-2", name="Test mijoz", phone="+998900000001"), FakeRequest(), branch_id=None))
        self.assertNotEqual(same_phone["id"], cu["id"])                                             # telefon bir xil — dublikat dalili emas
        with self.assertRaises(V2Error) as ctx:
            await self.call(create_customer, self.cashier, CustomerIn(external_id="cust-3", name="x", phone="12"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "PHONE_INVALID")
        with self.assertRaises(V2Error) as ctx:
            await self.call(patch_customer, self.cashier, cu["id"], CustomerPatch(expected_version=cu["version"], name="x"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")
        cu2 = body(await self.call(patch_customer, M, cu["id"], CustomerPatch(expected_version=cu["version"], address="Yunusobod 4"), FakeRequest(), branch_id=None))
        self.assertEqual((cu2["address"], cu2["name"]), ("Yunusobod 4", "Test mijoz"))
        await self.v1_write(Customer, cu["id"], name="Retail tahriri")
        with self.assertRaises(V2Error) as ctx:
            await self.call(patch_customer, M, cu["id"], CustomerPatch(expected_version=cu2["version"], name="x"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "VERSION_CONFLICT")
        self.assertEqual((await self.call(customer_by_external, self.waiter, "cust-1", branch_id=None))["name"], "Retail tahriri")

    async def test_menu_projection_and_carry_forward(self):
        from apps.kitchen.v2.models import KitchenImage
        from apps.kitchen.v2.routes_catalog import create_product, menu, put_branch_price
        from apps.kitchen.v2.routes_days import availability, close_day, close_preview, open_day, receipt
        from apps.kitchen.v2.routes_settings import patch_settings
        from apps.kitchen.v2.routes_stations import create_station, put_product_settings
        from apps.kitchen.v2.schemas import (BranchPricePut, CatalogProductIn, DayCloseIn, DayOpenIn, ProductSettingPut,
                                             ReceiptIn, SettingsPatch, StationIn)
        from apps.product.models import Product

        M = self.manager
        st = body(await self.call(create_station, self.owner, StationIn(branch_id=self.b1, name="Grill"), FakeRequest()))
        sh = body(await self.call(create_product, M, CatalogProductIn(external_id="sh", name="Shashlik"), FakeRequest(), branch_id=None))
        sal = body(await self.call(create_product, M, CatalogProductIn(external_id="sal", name="Salat"), FakeRequest(), branch_id=None))
        hidden = body(await self.call(create_product, M, CatalogProductIn(external_id="np", name="Narxsiz"), FakeRequest(), branch_id=None))
        for pid, price in ((sh["id"], "25000"), (sal["id"], "18000")):
            await self.call(put_branch_price, M, pid, BranchPricePut(expected_version=0, price=price, reason="x"), FakeRequest())
        await self.call(put_product_settings, M, sh["id"], ProductSettingPut(expected_version=0, station_id=st["id"], qty_step="1", availability_mode="FINITE"), FakeRequest())
        async with self.tenancy.tenant_session(self.tid) as s:   # salatda tovar rasmi, shashlikda v2 rasm
            await s.execute(update(Product).where(Product.id == sal["id"]).values(image_updated_at=datetime(2026, 10, 30, 12, 0)))
            s.add(KitchenImage(branch_id=self.b1, upload_id=uuid.uuid4().hex, status="READY", file_name="sh.webp", content_type="image/webp",
                               expires_at=datetime.now() + timedelta(days=1), attached_product_id=sh["id"], version=2))
            await s.commit()
        m = await self.call(menu, self.waiter, branch_id=None, category_id=None, station_id=None, search=None, cursor=None, limit=50)
        by = {i["id"]: i for i in m.items}
        self.assertNotIn(hidden["id"], by)                                                        # narxsiz — menyuda yo'q
        self.assertEqual(set(by), {self.gprod, sh["id"], sal["id"]})
        self.assertEqual((by[sh["id"]]["price"], by[sh["id"]]["station_id"], by[sh["id"]]["availability_mode"], by[sh["id"]]["available"]),
                         ("25000.00", st["id"], "FINITE", None))                                  # kun ochilmagan — null
        self.assertEqual((by[sh["id"]]["image"]["source"], by[sh["id"]]["image"]["version"]), ("KITCHEN", 2))
        self.assertIn("sig=", by[sh["id"]]["image"]["thumbnail_url"])
        self.assertIsNotNone(by[sh["id"]]["image"]["expires_at"])
        self.assertEqual((by[sal["id"]]["image"]["source"], "size=thumb" in by[sal["id"]]["image"]["thumbnail_url"]), ("PRODUCT", True))
        self.assertIsNone(by[self.gprod]["image"])
        only_grill = await self.call(menu, self.waiter, branch_id=None, category_id=None, station_id=st["id"], search=None, cursor=None, limit=50)
        self.assertEqual([i["id"] for i in only_grill.items], [sh["id"]])

        # --- carry-forward: standart o'chiq; yoqilganda qoldiq keyingi kunga o'tadi (bir marta) ---
        await self.call(patch_settings, M, SettingsPatch(expected_version=0, carry_forward={"enabled": True}), FakeRequest())
        d1 = body(await self.call(open_day, M, DayOpenIn(business_date=date.today() - timedelta(days=2)), FakeRequest()))
        self.assertEqual((d1["carry_forward_enabled"], d1["carried_in"]), (True, []))
        await self.call(receipt, self.owner, d1["id"], ReceiptIn(product_id=sh["id"], quantity="10", reason="Ertalab", expected_version=0), FakeRequest(), branch_id=self.b1)
        m = await self.call(menu, self.waiter, branch_id=None, category_id=None, station_id=st["id"], search=None, cursor=None, limit=50)
        self.assertEqual(m.items[0]["available"], "10.000")
        pv = await self.call(close_preview, M, d1["id"], branch_id=None)
        self.assertEqual((pv["write_off"], pv["carry_forward"]), ([], [{"product_id": sh["id"], "quantity": "10.000"}]))
        c1 = body(await self.call(close_day, M, d1["id"], DayCloseIn(expected_version=d1["version"], reason="Kun tugadi", confirm_write_off=False), FakeRequest(), branch_id=None))
        self.assertEqual((c1["carry_forward"], c1["write_off"]), ([{"product_id": sh["id"], "quantity": "10.000"}], []))
        key = str(uuid.uuid4())
        d2 = body(await self.call(open_day, M, DayOpenIn(business_date=date.today() - timedelta(days=1)), FakeRequest(key=key)))
        self.assertEqual(d2["carried_in"], [{"product_id": sh["id"], "quantity": "10.000", "from_day_id": d1["id"]}])
        self.assertEqual(body(await self.call(open_day, M, DayOpenIn(business_date=date.today() - timedelta(days=1)), FakeRequest(key=key))), d2)
        av = await self.call(availability, M, d2["id"], branch_id=None, station_id=None, product_id=sh["id"], cursor=None, limit=50)
        self.assertEqual((av.items[0]["carried_in"], av.items[0]["available"]), ("10.000", "10.000"))
        # Sozlama o'chirildi — ochiq kun snapshot bilan yopiladi (o'tkazadi), keyingi kun qoldiqni oladi, o'zi esa write-off
        await self.call(patch_settings, M, SettingsPatch(expected_version=1, carry_forward={"enabled": False}), FakeRequest())
        await self.call(close_day, M, d2["id"], DayCloseIn(expected_version=d2["version"], reason="x", confirm_write_off=False), FakeRequest(), branch_id=None)
        d3 = body(await self.call(open_day, M, DayOpenIn(business_date=date.today()), FakeRequest()))
        self.assertEqual((d3["carry_forward_enabled"], [x["quantity"] for x in d3["carried_in"]]), (False, ["10.000"]))
        pv = await self.call(close_preview, M, d3["id"], branch_id=None)
        self.assertEqual((pv["carry_forward"], pv["write_off"]), ([], [{"product_id": sh["id"], "quantity": "10.000"}]))


if __name__ == "__main__":
    unittest.main()
