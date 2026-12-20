"""Kitchen v2 — 3-bosqich: buyurtma, ticketlar, bucketlar, ledger bog'lanishi, settle (Sale), qaytarish, release (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_kitchen_v2_orders.py' -v
"""
import json
import os
import unittest
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import select, text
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
class KitchenV2OrdersTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False), "PYTHON_DOTENV_DISABLED": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        # Standart tenant — `.env` dan (masalan `DEFAULT_TENANT_ID=18`). Sinov markaziy bazasi bo'sh, unda o'sha
        # kompaniya yo'q: `effective_tenant_id()` mavjud bo'lmagan kompaniyaga olib, so'rov 404 bo'lardi.
        self._default_tid = patch.object(tenancy, "DEFAULT_TENANT_ID", None)
        self._default_tid.start()
        self.addCleanup(self._default_tid.stop)
        import apps  # noqa: F401

        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Kitchen V2 orders", db_url=await self.new_db("tenant"))).id
        from apps.branch.models import Branch
        from apps.customer.models import Customer
        from apps.product.models import Price, Product
        from apps.user.models import User, UserType

        async with tenancy.tenant_session(self.tid) as s:
            b = Branch(name="Chilonzor", company_id=self.tid, external_id="F-01")
            s.add(b)
            await s.flush()
            self.b1 = b.id
            self.owner = User(username="owner", email="o@k.uz", password="x", user_type=UserType.CEO, company_id=self.tid)
            self.manager = User(username="manager", email="m@k.uz", password="x", user_type=UserType.MANAGER, company_id=self.tid, branch_id=b.id)
            self.cashier = User(username="cashier", email="k@k.uz", password="x", user_type=UserType.CASHIER, company_id=self.tid, branch_id=b.id)
            self.cook = User(username="cook", email="c@k.uz", password="x", first_name="Alisher", user_type=UserType.COOK, company_id=self.tid, branch_id=b.id)
            self.cook2 = User(username="cook2", email="c2@k.uz", password="x", user_type=UserType.COOK, company_id=self.tid, branch_id=b.id)
            self.waiter = User(username="waiter", email="w@k.uz", password="x", first_name="Bobur", user_type=UserType.WAITER, company_id=self.tid, branch_id=b.id)
            self.waiter2 = User(username="waiter2", email="w2@k.uz", password="x", user_type=UserType.WAITER, company_id=self.tid, branch_id=b.id)
            shashlik, suv, nonpriced = Product(name="Shashlik", external_id="SH"), Product(name="Suv", external_id="SUV"), Product(name="Narxsiz", external_id="NP")
            customer = Customer(name="Ali Valiyev", phone_number="+998901112233", company_id=self.tid)
            s.add_all([self.owner, self.manager, self.cashier, self.cook, self.cook2, self.waiter, self.waiter2, shashlik, suv, nonpriced, customer])
            await s.flush()
            s.add_all([Price(product_id=shashlik.id, price=Decimal("25000"), company_id=self.tid, branch_id=None),
                       Price(product_id=suv.id, price=Decimal("5000"), company_id=self.tid, branch_id=b.id)])
            from apps.station.models import PosStation
            s.add(PosStation(name="Kassa 1", branch_id=b.id, is_open=True))   # spec v2: settle faqat ochiq smenada
            await s.commit()
            self.shashlik, self.suv, self.nonpriced, self.customer = shashlik.id, suv.id, nonpriced.id, customer.id

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_kv2o_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def call(self, fn, user, *args, **kw):
        async with self.tenancy.tenant_session(self.tid) as s:
            return await fn(*args, session=s, user=user, **kw)

    async def seed_kitchen(self):
        """Bo'lim Grill (cook a'zo), shashlik FINITE/Grill, suv ON_DEMAND/returnable, zal + 2 joy, ochiq kun, 10 porsiya."""
        from apps.kitchen.v2.routes_days import open_day, receipt
        from apps.kitchen.v2.routes_places import create_hall, create_place
        from apps.kitchen.v2.routes_stations import create_station, put_members, put_product_settings
        from apps.kitchen.v2.schemas import DayOpenIn, HallIn, MembersPut, PlaceIn, ProductSettingPut, ReceiptIn, StationIn

        st = body(await self.call(create_station, self.owner, StationIn(branch_id=self.b1, name="Grill"), FakeRequest()))
        await self.call(put_members, self.manager, st["id"], MembersPut(expected_version=1, user_ids=[self.cook.id]), FakeRequest(), branch_id=None)
        await self.call(put_product_settings, self.manager, self.shashlik,
                        ProductSettingPut(expected_version=0, station_id=st["id"], qty_step="1.000", availability_mode="FINITE"), FakeRequest())
        await self.call(put_product_settings, self.manager, self.suv,
                        ProductSettingPut(expected_version=0, station_id=None, qty_step="1.000", availability_mode="ON_DEMAND", returnable_to_stock=True), FakeRequest())
        hall = body(await self.call(create_hall, self.manager, HallIn(name="Zal"), FakeRequest()))
        p1 = body(await self.call(create_place, self.manager, PlaceIn(hall_id=hall["id"], name="T1"), FakeRequest(), branch_id=None))
        p2 = body(await self.call(create_place, self.manager, PlaceIn(hall_id=hall["id"], name="T2"), FakeRequest(), branch_id=None))
        day = body(await self.call(open_day, self.manager, DayOpenIn(business_date=date.today()), FakeRequest()))
        await self.call(receipt, self.cook, day["id"], ReceiptIn(product_id=self.shashlik, quantity="10", reason="Ertalab", expected_version=0), FakeRequest(), branch_id=None)
        return st, p1, p2, day

    async def availability(self, day_id, product_id):
        from apps.kitchen.v2.routes_days import availability
        av = await self.call(availability, self.manager, day_id, branch_id=None, station_id=None, product_id=product_id, cursor=None, limit=50)
        return av.items[0] if av.items else None

    async def test_full_order_lifecycle(self):
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.routes_core import events
        from apps.kitchen.v2.routes_days import close_preview
        from apps.kitchen.v2.routes_orders import (assign_waiter, cancel_item, claim_ticket, get_order, handover, list_orders, open_order,
                                                   prebill, queue, ready_ticket, release, return_items, send_items, settle, start_ticket)
        from apps.kitchen.v2.routes_places import get_map
        from apps.kitchen.v2.schemas import (AssignWaiterIn, ItemCancelIn, OrderItemsIn, OrderLineIn, OrderOpenIn, OrderReturnIn,
                                             QtyLine, RefundAllocationIn, ReleaseIn, ReturnLineIn, SettleIn, SettlePaymentIn,
                                             TicketQtyIn, VersionIn)

        st, p1, p2, day = await self.seed_kitchen()
        W, M, K, C = self.waiter, self.manager, self.cashier, self.cook

        # --- E33: ochish, external_id idempotent, joy band, ko'rinish ---
        k_open = str(uuid.uuid4())
        o = body(await self.call(open_order, W, OrderOpenIn(external_id="ORD-1", place_id=p1["id"], guests=3), FakeRequest(key=k_open)))
        self.assertEqual((o["financial_status"], o["kitchen_status"], o["occupancy_status"], o["status"], o["version"]),
                         ("UNPAID", "PENDING", "OCCUPIED", "OPEN", 1))
        self.assertEqual((o["waiter_id"], o["waiter_name"], o["workflow_version"]), (W.id, "Bobur", 2))
        self.assertIsNotNone(o["seating_id"])
        again = body(await self.call(open_order, W, OrderOpenIn(external_id="ORD-1", place_id=p1["id"], guests=3), FakeRequest()))
        self.assertEqual(again["id"], o["id"])                                   # boshqa kalit, o'sha external_id → mavjud
        with self.assertRaises(V2Error) as ctx:
            await self.call(open_order, W, OrderOpenIn(external_id="ORD-2", place_id=p1["id"]), FakeRequest())
        self.assertEqual(ctx.exception.code, "PLACE_OCCUPIED")
        with self.assertRaises(V2Error) as ctx:
            await self.call(get_order, self.waiter2, o["id"], branch_id=None)
        self.assertEqual(ctx.exception.code, "ORDER_NOT_ASSIGNED")
        m = await self.call(get_map, W, branch_id=None, floor_id=None, hall_id=None, place_type=None, status="ALL", search=None, cursor=None, limit=50)
        busy = next(p for p in m.items if p.id == p1["id"])
        self.assertEqual((busy.status, busy.order.id), ("BUSY", o["id"]))

        # --- E36: narx serverdan, qadam, FINITE rezerv, ticketlar, client_line_id ---
        with self.assertRaises(V2Error) as ctx:
            await self.call(send_items, W, o["id"], OrderItemsIn(expected_version=1, items=[OrderLineIn(client_line_id="l0", product_id=self.nonpriced, quantity="1")]), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "PRICE_MISSING")
        with self.assertRaises(V2Error) as ctx:
            await self.call(send_items, W, o["id"], OrderItemsIn(expected_version=1, items=[OrderLineIn(client_line_id="l0", product_id=self.shashlik, quantity="20")]), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "INSUFFICIENT_AVAILABLE")
        self.assertEqual((await self.availability(day["id"], self.shashlik))["reserved"], "0.000")   # butun partiya qaytdi
        with self.assertRaises(V2Error) as ctx:
            await self.call(send_items, W, o["id"], OrderItemsIn(expected_version=0, items=[OrderLineIn(client_line_id="l0", product_id=self.shashlik, quantity="1")]), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "VERSION_CONFLICT")
        k_send = str(uuid.uuid4())
        lines = [OrderLineIn(client_line_id="l1", product_id=self.shashlik, quantity="3", note="achchiqsiz"),
                 OrderLineIn(client_line_id="l2", product_id=self.suv, quantity="2")]
        r = body(await self.call(send_items, W, o["id"], OrderItemsIn(expected_version=1, items=lines), FakeRequest(key=k_send), branch_id=None))
        self.assertEqual((r["order"]["version"], r["order"]["total_amount"], r["order"]["kitchen_status"]), (2, "85000.00", "PENDING"))
        self.assertEqual({t["station_id"] for t in r["tickets"]}, {st["id"], None})
        grill = next(t for t in r["tickets"] if t["station_id"] == st["id"])
        bar = next(t for t in r["tickets"] if t["station_id"] is None)
        sh = grill["items"][0]
        self.assertEqual((sh["waiting_quantity"], sh["course"], grill["course"], grill["status"]), ("3.000", 1, 1, "PENDING"))
        self.assertEqual((await self.availability(day["id"], self.shashlik))["reserved"], "3.000")
        replay = body(await self.call(send_items, W, o["id"], OrderItemsIn(expected_version=1, items=lines), FakeRequest(key=k_send), branch_id=None))
        self.assertEqual(replay, r)                                                   # idempotent replay
        dup = body(await self.call(send_items, W, o["id"], OrderItemsIn(expected_version=2, items=lines), FakeRequest(), branch_id=None))
        self.assertTrue(dup["duplicate"])                                            # bir xil client_line_id lar — qayta yaratilmaydi
        with self.assertRaises(V2Error) as ctx:
            await self.call(send_items, W, o["id"], OrderItemsIn(expected_version=2, items=[OrderLineIn(client_line_id="l1", product_id=self.shashlik, quantity="4")]), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "LINE_PAYLOAD_MISMATCH")
        full = await self.call(get_order, W, o["id"], branch_id=None)
        self.assertEqual((len(full["items"]), len(full["tickets"]), full["items"][0]["unit_price"]), (2, 2, "25000.00"))
        cook_view = await self.call(get_order, C, o["id"], branch_id=None)
        self.assertNotIn("total_amount", cook_view)                                  # COOK — moliyasiz proyeksiya

        # --- E38/E39/E41/E42: navbat, claim, start, ready ---
        qc = await self.call(queue, C, branch_id=None, station_id=None, status="ACTIVE", cursor=None, limit=50)
        self.assertEqual({t["id"] for t in qc.items}, {grill["id"], bar["id"]})     # o'z bo'limi + bo'limsiz
        qc2 = await self.call(queue, self.cook2, branch_id=None, station_id=None, status="ACTIVE", cursor=None, limit=50)
        self.assertEqual({t["id"] for t in qc2.items}, {bar["id"]})
        self.assertEqual(qc.items[0]["order"]["place_name"], "T1")
        with self.assertRaises(V2Error) as ctx:
            await self.call(claim_ticket, self.cook2, grill["id"], VersionIn(expected_version=1), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "STATION_SCOPE")
        t = body(await self.call(claim_ticket, C, grill["id"], VersionIn(expected_version=1), FakeRequest(), branch_id=None))
        self.assertEqual((t["claimed_by"], t["version"]), (C.id, 2))
        with self.assertRaises(V2Error) as ctx:   # boshqa oshpaz (egasi) olmoqchi — band
            await self.call(claim_ticket, self.owner, grill["id"], VersionIn(expected_version=2), FakeRequest(), branch_id=self.b1)
        self.assertEqual(ctx.exception.code, "TICKET_ALREADY_CLAIMED")
        t = body(await self.call(start_ticket, C, grill["id"], TicketQtyIn(expected_version=2, items=[QtyLine(item_id=sh["id"], quantity="3")]), FakeRequest(), branch_id=None))
        self.assertEqual((t["items"][0]["waiting_quantity"], t["items"][0]["preparing_quantity"], t["version"]), ("0.000", "3.000", 3))
        with self.assertRaises(V2Error) as ctx:
            await self.call(ready_ticket, C, grill["id"], TicketQtyIn(expected_version=3, items=[QtyLine(item_id=sh["id"], quantity="5")]), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "QTY_EXCEEDS_BUCKET")
        t = body(await self.call(ready_ticket, C, grill["id"], TicketQtyIn(expected_version=3, items=[QtyLine(item_id=sh["id"], quantity="2")]), FakeRequest(), branch_id=None))
        self.assertEqual((t["items"][0]["preparing_quantity"], t["items"][0]["ready_quantity"], t["status"]), ("1.000", "2.000", "PENDING"))
        self.assertEqual((await self.call(get_order, W, o["id"], branch_id=None))["kitchen_status"], "IN_PROGRESS")
        ev_w = await self.call(events, W, branch_id=None, cursor=None, limit=200)
        ev_w2 = await self.call(events, self.waiter2, branch_id=None, cursor=None, limit=200)
        self.assertIn("kitchen.item.ready", {e["type"] for e in ev_w.items})
        self.assertNotIn("kitchen.item.ready", {e["type"] for e in ev_w2.items})    # faqat biriktirilgan ofitsiantga

        # --- E43: qo'lga berish → CONSUME ---
        order = await self.call(get_order, W, o["id"], branch_id=None)
        r = body(await self.call(handover, W, o["id"], TicketQtyIn(expected_version=order["version"], items=[QtyLine(item_id=sh["id"], quantity="2")]), FakeRequest(), branch_id=None))
        item = next(i for i in r["items"] if i["id"] == sh["id"])
        self.assertEqual((item["ready_quantity"], item["handed_quantity"]), ("0.000", "2.000"))
        av = await self.availability(day["id"], self.shashlik)
        self.assertEqual((av["reserved"], av["consumed"], av["available"]), ("1.000", "2.000", "7.000"))

        # --- E44: tayyorlanayotgan 1 ta shashlik bekor (WASTE) ---
        with self.assertRaises(V2Error) as ctx:
            await self.call(cancel_item, W, o["id"], sh["id"], ItemCancelIn(expected_version=r["version"], quantity="1", from_state="PREPARING", disposition="RELEASE", reason="x"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "DISPOSITION_INVALID")
        r = body(await self.call(cancel_item, W, o["id"], sh["id"], ItemCancelIn(expected_version=r["version"], quantity="1", from_state="PREPARING", disposition="WASTE", reason="Mijoz rad etdi"), FakeRequest(), branch_id=None))
        item = next(i for i in r["items"] if i["id"] == sh["id"])
        self.assertEqual((item["preparing_quantity"], item["cancelled_quantity"], item["amount"], r["total_amount"]), ("0.000", "1.000", "50000.00", "60000.00"))
        av = await self.availability(day["id"], self.shashlik)
        self.assertEqual((av["reserved"], av["wasted"], av["available"]), ("0.000", "1.000", "7.000"))
        self.assertEqual(r["kitchen_status"], "IN_PROGRESS")                           # suv hali WAITING

        # Suv ticketi (bo'limsiz): cook2 ham ko'radi
        sv = bar["items"][0]
        body(await self.call(start_ticket, self.cook2, bar["id"], TicketQtyIn(expected_version=1, items=[QtyLine(item_id=sv["id"], quantity="2")]), FakeRequest(), branch_id=None))
        t = body(await self.call(ready_ticket, self.cook2, bar["id"], TicketQtyIn(expected_version=2, items=[QtyLine(item_id=sv["id"], quantity="2")]), FakeRequest(), branch_id=None))
        self.assertEqual(t["status"], "READY")
        order = await self.call(get_order, W, o["id"], branch_id=None)
        self.assertEqual(order["kitchen_status"], "READY")
        r = body(await self.call(handover, W, o["id"], TicketQtyIn(expected_version=order["version"], items=[QtyLine(item_id=sv["id"], quantity="2")]), FakeRequest(), branch_id=None))
        self.assertEqual(r["kitchen_status"], "COMPLETED")
        self.assertEqual((await self.call(queue, C, branch_id=None, station_id=None, status="ACTIVE", cursor=None, limit=50)).items, [])

        # --- E45 (to'lovgacha): 1 suv qaytdi → hisob kamayadi, RESTOCK ---
        r = body(await self.call(return_items, W, o["id"], OrderReturnIn(expected_version=r["version"], reason="Ochilmagan",
                                                                        items=[ReturnLineIn(item_id=sv["id"], quantity="1", disposition="RESTOCK")]), FakeRequest(), branch_id=None))
        self.assertEqual((r["return"]["unpaid_bill_reduction"], r["return"]["sale_return_id"], r["order"]["total_amount"]), ("5000.00", None, "55000.00"))
        self.assertEqual((await self.availability(day["id"], self.suv))["restocked"], "1.000")

        # --- E48: prebill yo'nalishi yo'q ---
        with self.assertRaises(V2Error) as ctx:
            await self.call(prebill, W, o["id"], VersionIn(expected_version=r["order"]["version"]), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "PRINT_ROUTING_MISSING")

        # --- E37: ofitsiant almashtirish ---
        with self.assertRaises(V2Error) as ctx:
            await self.call(assign_waiter, M, o["id"], AssignWaiterIn(expected_version=r["order"]["version"], waiter_id=self.cook.id, reason="x"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "WAITER_INVALID")
        order = body(await self.call(assign_waiter, M, o["id"], AssignWaiterIn(expected_version=r["order"]["version"], waiter_id=self.waiter2.id, reason="Smena"), FakeRequest(), branch_id=None))
        self.assertEqual(order["waiter_id"], self.waiter2.id)
        self.assertEqual([x["id"] for x in (await self.call(list_orders, W, branch_id=None, status="OPEN", financial_status=None, kitchen_status=None,
                                                             place_id=None, waiter_id=None, since=None, cursor=None, limit=50)).items], [])
        W = self.waiter2
        ver = order["version"]

        # --- E46: settle ---
        with self.assertRaises(V2Error) as ctx:
            await self.call(settle, W, o["id"], SettleIn(expected_version=ver, payments=[SettlePaymentIn(payment_type="CASH", amount="55000")]), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")
        with self.assertRaises(V2Error) as ctx:
            await self.call(settle, K, o["id"], SettleIn(expected_version=ver, payments=[SettlePaymentIn(payment_type="CASH", amount="50000")]), FakeRequest(), branch_id=None)
        self.assertEqual((ctx.exception.code, ctx.exception.details["total_amount"]), ("PAYMENTS_MISMATCH", "55000.00"))
        with self.assertRaises(V2Error) as ctx:
            await self.call(settle, K, o["id"], SettleIn(expected_version=ver, payments=[SettlePaymentIn(payment_type="CASH", amount="40000"), SettlePaymentIn(payment_type="DEBT", amount="15000")]), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "CUSTOMER_REQUIRED")
        with self.assertRaises(V2Error) as ctx:
            await self.call(settle, K, o["id"], SettleIn(expected_version=ver, customer_id=self.customer, payments=[SettlePaymentIn(payment_type="CASH", amount="40000"), SettlePaymentIn(payment_type="DEBT", amount="15000")]), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "DEBT_DUE_DATE_REQUIRED")
        k_settle = str(uuid.uuid4())
        settle_in = SettleIn(expected_version=ver, customer_id=self.customer, debt_due_date=date.today() + timedelta(days=7),
                             payments=[SettlePaymentIn(payment_type="CASH", amount="40000"), SettlePaymentIn(payment_type="DEBT", amount="15000")])
        r = body(await self.call(settle, K, o["id"], settle_in, FakeRequest(key=k_settle), branch_id=None))
        self.assertEqual((r["order"]["financial_status"], r["order"]["debt_amount"], r["order"]["status"], r["sale"]["created"], r["sale"]["total_amount"]),
                         ("PAID", "15000.00", "OPEN", True, "55000.00"))
        self.assertEqual(r["sale"]["external_id"], "KS-ORD-1")
        replay = body(await self.call(settle, K, o["id"], settle_in, FakeRequest(key=k_settle), branch_id=None))
        self.assertEqual(replay, r)
        with self.assertRaises(V2Error) as ctx:
            await self.call(settle, K, o["id"], SettleIn(expected_version=r["order"]["version"], payments=[SettlePaymentIn(payment_type="CASH", amount="55000")]), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "ORDER_ALREADY_PAID")
        from apps.customer.models import Customer
        from apps.sale.models import Sale
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual(Decimal((await s.execute(select(Customer.balance).where(Customer.id == self.customer))).scalar()), Decimal("-15000"))
            from sqlalchemy.orm import selectinload
            sales = (await s.execute(select(Sale).options(selectinload(Sale.items)).where(Sale.external_id == "KS-ORD-1"))).scalars().all()
            self.assertEqual((len(sales), Decimal(sales[0].total_amount), len(sales[0].items)), (1, Decimal("55000"), 2))
            self.assertEqual({(i.product_id, Decimal(i.quantity)) for i in sales[0].items}, {(self.shashlik, Decimal("2")), (self.suv, Decimal("1"))})
        with self.assertRaises(V2Error) as ctx:   # to'langan buyurtmaga taom qo'shilmaydi / bekor — qaytarish orqali
            await self.call(cancel_item, W, o["id"], sh["id"], ItemCancelIn(expected_version=r["order"]["version"], quantity="1", from_state="WAITING", disposition="RELEASE", reason="x"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "USE_RETURN_FLOW")

        # --- E45 (to'langan): qarz-birinchi qaytarish ---
        ver = r["order"]["version"]
        with self.assertRaises(V2Error) as ctx:   # ofitsiant to'langan buyurtmadan qaytara olmaydi
            await self.call(return_items, W, o["id"], OrderReturnIn(expected_version=ver, reason="x", items=[ReturnLineIn(item_id=sh["id"], quantity="1", disposition="WASTE")]), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")
        with self.assertRaises(V2Error) as ctx:   # 25 000: 15 000 qarzdan, 10 000 pul — allocation kerak
            await self.call(return_items, K, o["id"], OrderReturnIn(expected_version=ver, reason="Sifatsiz", items=[ReturnLineIn(item_id=sh["id"], quantity="1", disposition="WASTE")]), FakeRequest(), branch_id=None)
        self.assertEqual((ctx.exception.code, ctx.exception.details), ("REFUND_ALLOCATION_REQUIRED", {"refund_due": "10000.00", "debt_reduced": "15000.00"}))
        r = body(await self.call(return_items, K, o["id"], OrderReturnIn(expected_version=ver, reason="Sifatsiz",
                                                                        items=[ReturnLineIn(item_id=sh["id"], quantity="1", disposition="WASTE")],
                                                                        refund_allocations=[RefundAllocationIn(amount="10000", payment_type="CASH")]), FakeRequest(), branch_id=None))
        self.assertEqual((r["return"]["debt_reduced"], r["return"]["refunded"], r["return"]["total_amount"]), ("15000.00", "10000.00", "25000.00"))
        self.assertIsNotNone(r["return"]["sale_return_id"])
        self.assertEqual(r["order"]["total_amount"], "55000.00")                       # PAID — hisob muzlagan
        from apps.sale.models import ReturnPayment, SaleReturn
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual(Decimal((await s.execute(select(Customer.balance).where(Customer.id == self.customer))).scalar()), Decimal("0"))
            sr = (await s.execute(select(SaleReturn).where(SaleReturn.id == r["return"]["sale_return_id"]))).scalar_one()
            pays = (await s.execute(select(ReturnPayment).where(ReturnPayment.return_id == sr.id))).scalars().all()
            self.assertEqual({(str(getattr(p.payment_type, "value", p.payment_type)), Decimal(p.amount)) for p in pays},
                             {("DEBT", Decimal("15000")), ("CASH", Decimal("10000"))})
            self.assertEqual(Decimal(sr.total_amount), Decimal("25000"))
        with self.assertRaises(V2Error) as ctx:   # berilganidan ko'p qaytarib bo'lmaydi (2 berilgan, 1 qaytgan)
            await self.call(return_items, K, o["id"], OrderReturnIn(expected_version=r["order"]["version"], reason="x", items=[ReturnLineIn(item_id=sh["id"], quantity="2", disposition="WASTE")],
                                                                    refund_allocations=[RefundAllocationIn(amount="50000")]), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "QTY_EXCEEDS_BUCKET")

        # --- E47: release → CLOSED, joy FREE ---
        with self.assertRaises(V2Error) as ctx:
            await self.call(release, W, o["id"], ReleaseIn(expected_version=r["order"]["version"], customer_departed=False), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "CUSTOMER_DEPARTED_REQUIRED")
        r = body(await self.call(release, W, o["id"], ReleaseIn(expected_version=r["order"]["version"], customer_departed=True), FakeRequest(), branch_id=None))
        self.assertEqual((r["status"], r["occupancy_status"], r["place_status"], r["kitchen_status"]), ("CLOSED", "RELEASED", "FREE", "COMPLETED"))
        m = await self.call(get_map, W, branch_id=None, floor_id=None, hall_id=None, place_type=None, status="ALL", search=None, cursor=None, limit=50)
        self.assertEqual(next(p for p in m.items if p.id == p1["id"]).status, "FREE")
        with self.assertRaises(V2Error) as ctx:
            await self.call(send_items, W, o["id"], OrderItemsIn(expected_version=r["version"], items=[OrderLineIn(client_line_id="z", product_id=self.suv, quantity="1")]), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "ORDER_NOT_OPEN")
        closed = (await self.call(list_orders, M, branch_id=None, status="CLOSED", financial_status=None, kitchen_status=None, place_id=None, waiter_id=None, since=None, cursor=None, limit=50)).items
        self.assertEqual([x["id"] for x in closed], [o["id"]])
        # Kun yopiladi: rezerv 0, qoldiq 7 write-off
        pv = await self.call(close_preview, M, day["id"], branch_id=None)
        self.assertEqual((pv["can_close"], pv["write_off"]), (True, [{"product_id": self.shashlik, "quantity": "7.000"}]))

    async def test_reservation_seat_release_cancel_and_v1_guard(self):
        from fastapi import HTTPException

        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.routes_orders import get_order, open_order, release, seat_reservation
        from apps.kitchen.v2.routes_places import create_reservation, get_map
        from apps.kitchen.v2.schemas import OrderOpenIn, ReleaseIn, ReservationIn, SeatIn

        st, p1, p2, day = await self.seed_kitchen()
        W = self.waiter
        now = datetime.now(timezone.utc)
        res = body(await self.call(create_reservation, W, ReservationIn(place_id=p2["id"], customer_name="Ali", guests=4, starts_at=now - timedelta(minutes=5),
                                                                        estimated_ends_at=now + timedelta(hours=2)), FakeRequest(), branch_id=None))
        with self.assertRaises(V2Error) as ctx:   # joriy bron bor — reservation_id siz ochilmaydi
            await self.call(open_order, W, OrderOpenIn(external_id="ORD-R", place_id=p2["id"]), FakeRequest())
        self.assertEqual((ctx.exception.code, ctx.exception.details), ("RESERVATION_PRESENT", {"reservation_id": res["id"]}))
        with self.assertRaises(V2Error) as ctx:
            await self.call(seat_reservation, W, res["id"], SeatIn(expected_version=0, order_external_id="ORD-R"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "VERSION_CONFLICT")
        s = body(await self.call(seat_reservation, W, res["id"], SeatIn(expected_version=res["version"], order_external_id="ORD-R"), FakeRequest(), branch_id=None))
        self.assertEqual((s["reservation_status"], s["place_status"], s["place_id"], s["order_version"]), ("SEATED", "BUSY", p2["id"], 1))
        o = await self.call(get_order, W, s["order_id"], branch_id=None)
        self.assertEqual((o["external_id"], o["guests"], o["seating_id"], o["occupancy_status"]), ("ORD-R", 4, s["seating_id"], "OCCUPIED"))
        with self.assertRaises(V2Error) as ctx:   # o'sha bron ikkinchi marta o'tirmaydi
            await self.call(seat_reservation, W, res["id"], SeatIn(expected_version=s["reservation_version"], order_external_id="ORD-R2"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "RESERVATION_NOT_CONFIRMED")
        # Mijoz buyurtma bermay ketdi → release: moliya CANCELLED, buyurtma CLOSED, joy FREE
        r = body(await self.call(release, W, o["id"], ReleaseIn(expected_version=o["version"], customer_departed=True), FakeRequest(), branch_id=None))
        self.assertEqual((r["financial_status"], r["status"], r["place_status"]), ("CANCELLED", "CLOSED", "FREE"))
        m = await self.call(get_map, W, branch_id=None, floor_id=None, hall_id=None, place_type=None, status="ALL", search=None, cursor=None, limit=50)
        self.assertEqual(next(p for p in m.items if p.id == p2["id"]).status, "FREE")
        # Stolsiz buyurtma — bandlik NOT_APPLICABLE
        t = body(await self.call(open_order, W, OrderOpenIn(external_id="TAKE-1", place_id=None), FakeRequest()))
        self.assertEqual((t["occupancy_status"], t["place_id"], t["seating_id"]), ("NOT_APPLICABLE", None, None))
        # v1 yo'li v2 buyurtmasini o'zgartirmaydi (409 WORKFLOW_VERSION_MISMATCH)
        from apps.base.errors import explain
        from apps.kitchen import services as v1
        from apps.kitchen.models import KitchenOrder
        async with self.tenancy.tenant_session(self.tid) as sess:
            order = (await sess.execute(select(KitchenOrder).where(KitchenOrder.id == t["id"]))).scalar_one()
            with self.assertRaises(HTTPException) as ctx:
                v1._ensure_open(order)
            self.assertEqual(ctx.exception.status_code, 409)
            self.assertEqual(explain(ctx.exception.detail, 409)[1], "WORKFLOW_VERSION_MISMATCH")


if __name__ == "__main__":
    unittest.main()
