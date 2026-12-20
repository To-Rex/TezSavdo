"""Kitchen v2 — 2-bosqich: bo'limlar va a'zolar, taom sozlamalari, oshxona kuni va porsiya ledgeri (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_kitchen_v2_days.py' -v
"""
import json
import os
import unittest
import uuid
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import text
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
class KitchenV2DaysTests(unittest.IsolatedAsyncioTestCase):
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
        self.tid = (await tenancy.create_tenant("Kitchen V2 days", db_url=await self.new_db("tenant"))).id
        from apps.branch.models import Branch
        from apps.product.models import Product
        from apps.user.models import User, UserType

        async with tenancy.tenant_session(self.tid) as s:
            b = Branch(name="Chilonzor", company_id=self.tid, external_id="F-01")
            s.add(b)
            await s.flush()
            self.b1 = b.id
            self.owner = User(username="owner", email="o@k.uz", password="x", user_type=UserType.CEO, company_id=self.tid)
            self.manager = User(username="manager", email="m@k.uz", password="x", user_type=UserType.MANAGER, company_id=self.tid, branch_id=b.id)
            self.cook = User(username="cook", email="c@k.uz", password="x", first_name="Alisher", user_type=UserType.COOK, company_id=self.tid, branch_id=b.id)
            self.cook2 = User(username="cook2", email="c2@k.uz", password="x", user_type=UserType.COOK, company_id=self.tid, branch_id=b.id)
            self.waiter = User(username="waiter", email="w@k.uz", password="x", user_type=UserType.WAITER, company_id=self.tid, branch_id=b.id)
            shashlik, suv = Product(name="Shashlik", external_id="SH"), Product(name="Suv", external_id="SUV")
            s.add_all([self.owner, self.manager, self.cook, self.cook2, self.waiter, shashlik, suv])
            await s.commit()
            self.shashlik, self.suv = shashlik.id, suv.id

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_kv2d_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def call(self, fn, user, *args, **kw):
        async with self.tenancy.tenant_session(self.tid) as s:
            return await fn(*args, session=s, user=user, **kw)

    async def test_stations_members_and_settings(self):
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.routes_stations import (create_station, list_members, list_product_settings, list_stations,
                                                     patch_station, put_members, put_product_settings)
        from apps.kitchen.v2.schemas import MembersPut, ProductSettingPut, StationIn, StationPatch

        with self.assertRaises(V2Error) as ctx:   # bo'lim yaratish faqat OWNER
            await self.call(create_station, self.manager, StationIn(name="Grill"), FakeRequest())
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")
        st = body(await self.call(create_station, self.owner, StationIn(branch_id=self.b1, name="Grill"), FakeRequest()))
        self.assertEqual((st["branch_id"], st["version"]), (self.b1, 1))
        with self.assertRaises(V2Error) as ctx:
            await self.call(create_station, self.owner, StationIn(branch_id=self.b1, name="grill"), FakeRequest())
        self.assertEqual(ctx.exception.code, "STATION_NAME_TAKEN")

        # A'zolar: faqat shu filialdagi COOK; ofitsiant — 400
        with self.assertRaises(V2Error) as ctx:
            await self.call(put_members, self.manager, st["id"], MembersPut(expected_version=1, user_ids=[self.cook.id, self.waiter.id]), FakeRequest(), branch_id=None)
        self.assertEqual((ctx.exception.code, ctx.exception.details["user_ids"]), ("MEMBER_INVALID", [self.waiter.id]))
        m = body(await self.call(put_members, self.manager, st["id"], MembersPut(expected_version=1, user_ids=[self.cook.id, self.cook2.id]), FakeRequest(), branch_id=None))
        self.assertEqual((m["user_ids"], m["version"]), (sorted([self.cook.id, self.cook2.id]), 2))
        members = await self.call(list_members, self.manager, st["id"], branch_id=None)
        self.assertEqual({x["display_name"] for x in members.items}, {"Alisher", "cook2"})
        # Oshpaz faqat o'z bo'limini ko'radi
        lst = await self.call(list_stations, self.cook, branch_id=None, cursor=None, limit=50)
        self.assertEqual([x["id"] for x in lst.items], [st["id"]])
        other = body(await self.call(create_station, self.owner, StationIn(branch_id=self.b1, name="Salat"), FakeRequest()))
        lst = await self.call(list_stations, self.cook, branch_id=None, cursor=None, limit=50)
        self.assertEqual([x["id"] for x in lst.items], [st["id"]])
        self.assertEqual(len((await self.call(list_stations, self.manager, branch_id=None, cursor=None, limit=50)).items), 2)

        # Taom sozlamasi: birinchi versiya 0
        with self.assertRaises(V2Error) as ctx:
            await self.call(put_product_settings, self.manager, self.shashlik, ProductSettingPut(expected_version=1, station_id=st["id"]), FakeRequest())
        self.assertEqual(ctx.exception.code, "VERSION_CONFLICT")
        cfg = body(await self.call(put_product_settings, self.manager, self.shashlik,
                                   ProductSettingPut(expected_version=0, station_id=st["id"], qty_step="1.000", availability_mode="FINITE"), FakeRequest()))
        self.assertEqual((cfg["station_id"], cfg["qty_step"], cfg["availability_mode"], cfg["version"]), (st["id"], "1.000", "FINITE", 1))
        cfg2 = body(await self.call(put_product_settings, self.manager, self.suv,
                                    ProductSettingPut(expected_version=0, station_id=None, qty_step="1.000", availability_mode="ON_DEMAND", returnable_to_stock=True), FakeRequest()))
        self.assertTrue(cfg2["returnable_to_stock"])
        lst = await self.call(list_product_settings, self.waiter, branch_id=None, product_id=None, station_id=st["id"], cursor=None, limit=50)
        self.assertEqual([x["product_id"] for x in lst.items], [self.shashlik])
        # Yo'nalishi bor bo'limni deaktivatsiya → 409
        with self.assertRaises(V2Error) as ctx:
            await self.call(patch_station, self.owner, st["id"], StationPatch(expected_version=1, is_active=False), FakeRequest(), branch_id=self.b1)
        self.assertEqual(ctx.exception.code, "STATION_IN_USE")
        r = body(await self.call(patch_station, self.owner, other["id"], StationPatch(expected_version=1, is_active=False), FakeRequest(), branch_id=self.b1))
        self.assertEqual((r["is_active"], r["version"]), (False, 2))

    async def test_day_ledger(self):
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.routes_days import adjustment, availability, close_day, close_preview, current_day, movements, open_day, receipt
        from apps.kitchen.v2.routes_stations import create_station, put_members, put_product_settings
        from apps.kitchen.v2.schemas import AdjustmentIn, DayCloseIn, DayOpenIn, MembersPut, ProductSettingPut, ReceiptIn, StationIn

        st = body(await self.call(create_station, self.owner, StationIn(branch_id=self.b1, name="Grill"), FakeRequest()))
        await self.call(put_members, self.manager, st["id"], MembersPut(expected_version=1, user_ids=[self.cook.id]), FakeRequest(), branch_id=None)
        await self.call(put_product_settings, self.manager, self.shashlik,
                        ProductSettingPut(expected_version=0, station_id=st["id"], qty_step="1.000", availability_mode="FINITE"), FakeRequest())

        self.assertIsNone((await self.call(current_day, self.cook, branch_id=None))["day"])
        with self.assertRaises(V2Error) as ctx:
            await self.call(open_day, self.manager, DayOpenIn(business_date=date.today() + timedelta(days=1)), FakeRequest())
        self.assertEqual(ctx.exception.code, "BUSINESS_DATE_FUTURE")
        day = body(await self.call(open_day, self.manager, DayOpenIn(business_date=date.today()), FakeRequest()))
        self.assertEqual((day["status"], day["carry_forward_enabled"], day["version"]), ("OPEN", False, 1))
        with self.assertRaises(V2Error) as ctx:
            await self.call(open_day, self.manager, DayOpenIn(business_date=date.today() - timedelta(days=1)), FakeRequest())
        self.assertEqual(ctx.exception.code, "KITCHEN_DAY_ALREADY_OPEN")
        self.assertEqual((await self.call(current_day, self.cook, branch_id=None))["day"]["id"], day["id"])

        # Kirim (oshpaz, o'z bo'limi), qadam, versiya
        with self.assertRaises(V2Error) as ctx:
            await self.call(receipt, self.waiter, day["id"], ReceiptIn(product_id=self.shashlik, quantity="20", reason="x", expected_version=0), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")
        with self.assertRaises(V2Error) as ctx:
            await self.call(receipt, self.cook, day["id"], ReceiptIn(product_id=self.shashlik, quantity="2.5", reason="x", expected_version=0), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "QTY_STEP_INVALID")
        r = body(await self.call(receipt, self.cook, day["id"], ReceiptIn(product_id=self.shashlik, quantity="20", reason="Ertalabki porsiyalar", expected_version=0), FakeRequest(), branch_id=None))
        self.assertEqual((r["movement"]["type"], r["movement"]["quantity"], r["availability"]["available"], r["availability"]["version"]),
                         ("RECEIPT", "20.000", "20.000", 1))
        self.assertEqual(r["availability"]["station_id"], st["id"])
        with self.assertRaises(V2Error) as ctx:   # eski versiya
            await self.call(receipt, self.cook, day["id"], ReceiptIn(product_id=self.shashlik, quantity="1", reason="x", expected_version=0), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.details, {"current_version": 1})
        with self.assertRaises(V2Error) as ctx:   # boshqa bo'lim oshpazi
            await self.call(receipt, self.cook2, day["id"], ReceiptIn(product_id=self.shashlik, quantity="1", reason="x", expected_version=1), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "STATION_SCOPE")
        # Tuzatish: −2 → 18; −30 → 409
        r = body(await self.call(adjustment, self.cook, day["id"], AdjustmentIn(product_id=self.shashlik, delta="-2", reason="Sifatsiz", expected_version=1), FakeRequest(), branch_id=None))
        self.assertEqual((r["availability"]["adjustment"], r["availability"]["available"], r["availability"]["version"]), ("-2.000", "18.000", 2))
        with self.assertRaises(V2Error) as ctx:
            await self.call(adjustment, self.cook, day["id"], AdjustmentIn(product_id=self.shashlik, delta="-30", reason="x", expected_version=2), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "INSUFFICIENT_AVAILABLE")
        # ON_DEMAND taom — available null, limit yo'q
        await self.call(put_product_settings, self.manager, self.suv, ProductSettingPut(expected_version=0, availability_mode="ON_DEMAND"), FakeRequest())
        r = body(await self.call(receipt, self.owner, day["id"], ReceiptIn(product_id=self.suv, quantity="5", reason="x", expected_version=0), FakeRequest(), branch_id=self.b1))
        self.assertIsNone(r["availability"]["available"])
        av = await self.call(availability, self.waiter, day["id"], branch_id=None, station_id=None, product_id=None, cursor=None, limit=50)
        self.assertEqual({a["product_id"]: a["available"] for a in av.items}, {self.shashlik: "18.000", self.suv: None})
        mv = await self.call(movements, self.manager, day["id"], branch_id=None, product_id=self.shashlik, station_id=None, cursor=None, limit=50)
        self.assertEqual([m["type"] for m in mv.items], ["RECEIPT", "ADJUSTMENT"])
        self.assertTrue(all(m["operation_id"].startswith("op-") for m in mv.items))

        # Yopish: preview write-off 18; confirm shart; yopilgach immutable
        pv = await self.call(close_preview, self.manager, day["id"], branch_id=None)
        self.assertEqual((pv["can_close"], pv["write_off"]), (True, [{"product_id": self.shashlik, "quantity": "18.000"}]))
        with self.assertRaises(V2Error) as ctx:
            await self.call(close_day, self.manager, day["id"], DayCloseIn(expected_version=1, reason="Kun yakuni", confirm_write_off=False), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "WRITE_OFF_CONFIRMATION_REQUIRED")
        with self.assertRaises(V2Error) as ctx:
            await self.call(close_day, self.cook, day["id"], DayCloseIn(expected_version=1, reason="x", confirm_write_off=True), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")
        k = str(uuid.uuid4())
        closed = body(await self.call(close_day, self.manager, day["id"], DayCloseIn(expected_version=1, reason="Kun yakuni", confirm_write_off=True), FakeRequest(key=k), branch_id=None))
        self.assertEqual((closed["status"], closed["write_off"], closed["version"]), ("CLOSED", [{"product_id": self.shashlik, "quantity": "18.000"}], 2))
        again = body(await self.call(close_day, self.manager, day["id"], DayCloseIn(expected_version=1, reason="Kun yakuni", confirm_write_off=True), FakeRequest(key=k), branch_id=None))
        self.assertEqual(again, closed)                                  # replay — ikkinchi write-off yo'q
        with self.assertRaises(V2Error) as ctx:
            await self.call(close_day, self.manager, day["id"], DayCloseIn(expected_version=2, reason="x", confirm_write_off=True), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "DAY_ALREADY_CLOSED")
        with self.assertRaises(V2Error) as ctx:
            await self.call(receipt, self.cook, day["id"], ReceiptIn(product_id=self.shashlik, quantity="1", reason="x", expected_version=3), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "KITCHEN_DAY_CLOSED")
        av = await self.call(availability, self.manager, day["id"], branch_id=None, station_id=None, product_id=self.shashlik, cursor=None, limit=50)
        self.assertEqual((av.items[0]["written_off"], av.items[0]["available"]), ("18.000", "0.000"))
        self.assertIsNone((await self.call(current_day, self.cook, branch_id=None))["day"])
        # Yangi kun — qoldiq 0
        day2 = body(await self.call(open_day, self.manager, DayOpenIn(business_date=date.today() - timedelta(days=1)), FakeRequest()))
        av = await self.call(availability, self.manager, day2["id"], branch_id=None, station_id=None, product_id=None, cursor=None, limit=50)
        self.assertEqual(av.items, [])


if __name__ == "__main__":
    unittest.main()
