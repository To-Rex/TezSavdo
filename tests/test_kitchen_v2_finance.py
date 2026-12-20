"""Kitchen v2.1 (spec v2 U04–U07, U12) — kassir stolsiz savdosi, smena va to'lov hisobi tekshiruvi, begona sotuv
raqami, to'lovdan keyingi reversal (qarz-birinchi, hisob chegarasi, undirilgan qarz), WASTE retail omborni
oshirmasligi, oshpaz ko'rinish chegarasi, v1/v2 parallel ochish (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_kitchen_v2_finance.py' -v
"""
import asyncio
import json
import os
import unittest
import uuid
from datetime import date, datetime, timedelta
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
class KitchenV2FinanceTests(unittest.IsolatedAsyncioTestCase):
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
        self.tid = (await tenancy.create_tenant("Kitchen V2 finance", db_url=await self.new_db("tenant"))).id
        from apps.branch.models import Branch
        from apps.customer.models import Customer
        from apps.product.models import Price, Product
        from apps.sale.models import Cashbox
        from apps.station.models import PosStation
        from apps.user.models import User, UserType
        from apps.warehouse.models import Stock, Warehouse

        async with tenancy.tenant_session(self.tid) as s:
            b, b2 = Branch(name="Chilonzor", company_id=self.tid, external_id="F-01"), Branch(name="Yunusobod", company_id=self.tid, external_id="F-02")
            s.add_all([b, b2])
            await s.flush()
            self.b1, self.b2 = b.id, b2.id
            mk = lambda name, t, **kw: User(username=name, email=f"{name}@k.uz", password="x", user_type=t, company_id=self.tid, **kw)  # noqa: E731
            self.owner = mk("owner", UserType.CEO)
            self.manager = mk("manager", UserType.MANAGER, branch_id=b.id)
            self.cashier = mk("cashier", UserType.CASHIER, branch_id=b.id)
            self.cashier2 = mk("cashier2", UserType.CASHIER, branch_id=b.id)
            self.waiter = mk("waiter", UserType.WAITER, branch_id=b.id, first_name="Bobur")
            self.cook = mk("cook", UserType.COOK, branch_id=b.id)
            self.cook2 = mk("cook2", UserType.COOK, branch_id=b.id)
            sh, lg, suv = Product(name="Shashlik", external_id="SH"), Product(name="Lag'mon", external_id="LG"), Product(name="Suv", external_id="SUV")
            customer = Customer(name="Ali Valiyev", phone_number="+998901112233", company_id=self.tid)
            s.add_all([self.owner, self.manager, self.cashier, self.cashier2, self.waiter, self.cook, self.cook2, sh, lg, suv, customer])
            await s.flush()
            s.add_all([Price(product_id=sh.id, price=Decimal("25000"), company_id=self.tid),
                       Price(product_id=lg.id, price=Decimal("30000"), company_id=self.tid),
                       Price(product_id=suv.id, price=Decimal("5000"), company_id=self.tid)])
            wh = Warehouse(name="Oshxona ombori", branch_id=b.id, company_id=self.tid)
            naqd, karta, begona = Cashbox(name="Naqd", branch_id=b.id), Cashbox(name="Karta", branch_id=b.id), Cashbox(name="Begona", branch_id=b2.id)
            self.pos = PosStation(name="Kassa 1", branch_id=b.id, is_open=True)
            self.pos_b2 = PosStation(name="Kassa B2", branch_id=b2.id, is_open=True)
            s.add_all([wh, naqd, karta, begona, self.pos, self.pos_b2])
            await s.flush()
            s.add_all([Stock(product_id=p.id, warehouse_id=wh.id, quantity=Decimal("100")) for p in (sh, lg, suv)])
            await s.commit()
            self.sh, self.lg, self.suv, self.customer, self.wh = sh.id, lg.id, suv.id, customer.id, wh.id
            self.naqd, self.karta, self.begona = naqd.id, karta.id, begona.id
            self.pos_id, self.pos_b2_id = self.pos.id, self.pos_b2.id

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_kv2f_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def call(self, fn, user, *args, **kw):
        async with self.tenancy.tenant_session(self.tid) as s:
            return await fn(*args, session=s, user=user, **kw)

    async def sql(self, fn):
        async with self.tenancy.tenant_session(self.tid) as s:
            out = await fn(s)
            await s.commit()
            return out

    async def stock(self, product_id):
        from apps.warehouse.models import Stock
        return await self.sql(lambda s: _scalar(s, select(Stock.quantity).where(Stock.product_id == product_id, Stock.warehouse_id == self.wh)))

    async def balance(self):
        from apps.customer.models import Customer
        return await self.sql(lambda s: _scalar(s, select(Customer.balance).where(Customer.id == self.customer)))

    async def seed_stations(self):
        """Grill (cook): shashlik; Oshxona (cook2): lag'mon; suv — bo'limsiz, returnable. Hammasi ON_DEMAND."""
        from apps.kitchen.v2.routes_stations import create_station, put_members, put_product_settings
        from apps.kitchen.v2.schemas import MembersPut, ProductSettingPut, StationIn

        grill = body(await self.call(create_station, self.owner, StationIn(branch_id=self.b1, name="Grill"), FakeRequest()))
        osh = body(await self.call(create_station, self.owner, StationIn(branch_id=self.b1, name="Oshxona"), FakeRequest()))
        await self.call(put_members, self.manager, grill["id"], MembersPut(expected_version=1, user_ids=[self.cook.id]), FakeRequest(), branch_id=None)
        await self.call(put_members, self.manager, osh["id"], MembersPut(expected_version=1, user_ids=[self.cook2.id]), FakeRequest(), branch_id=None)
        for pid, st, ret in ((self.sh, grill["id"], False), (self.lg, osh["id"], False), (self.suv, None, True)):
            await self.call(put_product_settings, self.manager, pid,
                            ProductSettingPut(expected_version=0, station_id=st, qty_step="1.000", availability_mode="ON_DEMAND", returnable_to_stock=ret),
                            FakeRequest())
        return grill, osh

    async def place(self, name):
        from apps.kitchen.v2.routes_places import create_hall, create_place
        from apps.kitchen.v2.schemas import HallIn, PlaceIn
        hall = body(await self.call(create_hall, self.manager, HallIn(name=f"Zal {name}"), FakeRequest()))
        return body(await self.call(create_place, self.manager, PlaceIn(hall_id=hall["id"], name=name), FakeRequest(), branch_id=None))

    async def order_with(self, user, external_id, lines, place_id=None):
        from apps.kitchen.v2.routes_orders import open_order, send_items
        from apps.kitchen.v2.schemas import OrderItemsIn, OrderLineIn, OrderOpenIn
        o = body(await self.call(open_order, user, OrderOpenIn(external_id=external_id, place_id=place_id), FakeRequest()))
        r = body(await self.call(send_items, user, o["id"], OrderItemsIn(expected_version=o["version"], items=[
            OrderLineIn(client_line_id=f"{external_id}-{i}", product_id=pid, quantity=str(q)) for i, (pid, q) in enumerate(lines)]),
            FakeRequest(), branch_id=None))
        return r["order"], r["tickets"]

    def item(self, order, product_id):
        return next(i for i in order["items"] if i["product_id"] == product_id)

    # ------------------------------------------------------------------
    async def test_cashier_takeaway_shift_accounts_and_sale_identity(self):
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.routes_orders import handover, release, send_items, settle
        from apps.kitchen.v2.schemas import OrderItemsIn, OrderLineIn, QtyLine, ReleaseIn, SettleIn, SettlePaymentIn, TicketQtyIn
        from apps.sale.models import Sale
        from apps.station.models import PosStation

        grill, osh = await self.seed_stations()
        K = self.cashier
        o, _t = await self.order_with(K, "TAKE-1", [(self.suv, 2)])                     # kassir: stolsiz ochadi va yuboradi
        self.assertEqual((o["total_amount"], o["occupancy_status"]), ("10000.00", "NOT_APPLICABLE"))
        p1 = await self.place("T1")
        table, _ = await self.order_with(self.waiter, "TBL-1", [(self.suv, 1)], place_id=p1["id"])
        with self.assertRaises(V2Error) as ctx:                                         # stol buyurtmasi — kassir ishi emas
            await self.call(send_items, K, table["id"], OrderItemsIn(expected_version=table["version"], items=[OrderLineIn(client_line_id="x", product_id=self.suv, quantity="1")]), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")

        pay = [SettlePaymentIn(payment_type="CASH", amount="10000", cashbox_id=self.naqd)]

        async def set_pos(vals):
            async def run(s):
                for pid, v in vals.items():
                    st = await s.get(PosStation, pid)
                    for k, val in v.items():
                        setattr(st, k, val)
            await self.sql(run)

        async def settle_err(**kw):
            with self.assertRaises(V2Error) as ctx:
                await self.call(settle, K, o["id"], SettleIn(expected_version=o["version"], payments=kw.pop("payments", pay), **kw), FakeRequest(), branch_id=None)
            return ctx.exception

        await set_pos({self.pos_id: {"is_open": False}})
        self.assertEqual((await settle_err()).code, "SHIFT_REQUIRED")                    # filialda ochiq smena yo'q
        self.assertEqual((await settle_err(pos_station_id=self.pos_id)).code, "SHIFT_CLOSED")
        self.assertEqual((await settle_err(pos_station_id=self.pos_b2_id)).code, "SHIFT_NOT_FOUND")   # begona filial
        await set_pos({self.pos_id: {"is_open": True, "occupied_by": self.cashier2.id, "occupied_seen_at": datetime.now()}})
        self.assertEqual((await settle_err(pos_station_id=self.pos_id)).code, "SHIFT_NOT_YOURS")
        self.assertEqual((await settle_err()).code, "SHIFT_REQUIRED")                    # yagona nuqtani boshqa kassir egallagan
        await set_pos({self.pos_id: {"occupied_by": None, "occupied_seen_at": None}})
        second = await self.sql(lambda s: _add(s, PosStation(name="Kassa 2", branch_id=self.b1, is_open=True)))
        e = await settle_err()
        self.assertEqual((e.code, sorted(e.details["pos_station_ids"])), ("SHIFT_REQUIRED", sorted([self.pos_id, second])))
        await set_pos({second: {"occupied_by": K.id, "occupied_seen_at": datetime.now()}})   # kassir o'zi egallagani olinadi
        self.assertEqual((await settle_err(payments=[SettlePaymentIn(payment_type="CASH", amount="10000", cashbox_id=self.begona)])).code,
                         "PAYMENT_ACCOUNT_INVALID")
        # Begona retail sotuv (summasi teng) — o'zlashtirilmaydi
        from apps.sale.schemas import PaymentCreate, SaleCreate, SaleItemCreate
        from apps.sale.services import create_sale_idempotent
        from apps.sale.models import PaymentType

        async def retail(s):
            await create_sale_idempotent(s, SaleCreate(external_id="RETAIL-1", branch_id=self.b1, total_amount=Decimal("10000"),
                                                       items=[SaleItemCreate(product_id=self.suv, quantity=Decimal("2"), price=Decimal("5000"), amount=Decimal("10000"))],
                                                       payments=[PaymentCreate(payment_type=PaymentType.CASH, amount=Decimal("10000"))]),
                                         cashier_id=K.id, company_id=self.tid, cashier_branch_id=self.b1)
        await self.sql(retail)
        self.assertEqual((await settle_err(sale_external_id="RETAIL-1")).code, "SALE_EXTERNAL_ID_TAKEN")
        r = body(await self.call(settle, K, o["id"], SettleIn(expected_version=o["version"], payments=pay), FakeRequest(), branch_id=None))
        self.assertEqual((r["order"]["financial_status"], r["pos_station_id"], r["sale"]["created"]), ("PAID", second, True))
        sale_station = await self.sql(lambda s: _scalar(s, select(Sale.station_id).where(Sale.id == r["sale"]["id"])))
        self.assertEqual(sale_station, second)                                           # sotuv smena hisobotiga tushadi
        # Kassir stolsiz taomni o'zi beradi va yopadi
        item = self.item(r["order"], self.suv)
        await self.call(_progress_all, self.cook, item["ticket_id"], [(item["id"], "2")])
        order = await self.call(_get_order, K, o["id"])
        h = body(await self.call(handover, K, o["id"], TicketQtyIn(expected_version=order["version"], items=[QtyLine(item_id=item["id"], quantity="2")]), FakeRequest(), branch_id=None))
        self.assertEqual((h["kitchen_status"], h["status"]), ("COMPLETED", "CLOSED"))      # stolsiz: to'langan + berilgan — yopiladi

    async def test_reversal_debt_first_account_caps_and_stock(self):
        from apps.customer.models import Customer, CustomerTransactionType
        from apps.customer.services import record_customer_transaction
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.routes_orders import get_order, return_items, reverse_items, settle, start_ticket, claim_ticket
        from apps.kitchen.v2.schemas import (OrderReturnIn, QtyLine, RefundAllocationIn, ReturnLineIn, ReversalIn, ReversalLineIn,
                                             SettleIn, SettlePaymentIn, TicketQtyIn, VersionIn)

        grill, osh = await self.seed_stations()
        K, M, W = self.cashier, self.manager, self.waiter
        p1 = await self.place("T1")
        o, tickets = await self.order_with(W, "ORD-100", [(self.sh, 4)], place_id=p1["id"])       # 100 000
        self.assertEqual(o["total_amount"], "100000.00")
        with self.assertRaises(V2Error) as ctx:                                                    # to'lanmagan — cancel (E44)
            await self.call(reverse_items, K, o["id"], ReversalIn(expected_version=o["version"], reason="x",
                            items=[ReversalLineIn(item_id=self.item(o, self.sh)["id"], from_state="WAITING", quantity="1", disposition="RELEASE")]), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "USE_CANCEL_FLOW")
        due = date.today() + timedelta(days=5)
        r = body(await self.call(settle, K, o["id"], SettleIn(expected_version=o["version"], customer_id=self.customer, debt_due_date=due, payments=[
            SettlePaymentIn(payment_type="CASH", amount="60000", cashbox_id=self.naqd), SettlePaymentIn(payment_type="DEBT", amount="40000")]),
            FakeRequest(), branch_id=None))
        self.assertEqual((r["order"]["financial_status"], r["order"]["kitchen_status"], r["order"]["occupancy_status"]), ("PAID", "PENDING", "OCCUPIED"))
        self.assertEqual((await self.balance(), await self.stock(self.sh)), (Decimal("-40000"), Decimal("96")))
        sh_item = self.item(r["order"], self.sh)
        ver = r["order"]["version"]

        with self.assertRaises(V2Error) as ctx:                                                    # ofitsiantda huquq yo'q
            await self.call(reverse_items, W, o["id"], ReversalIn(expected_version=ver, reason="x", items=[
                ReversalLineIn(item_id=sh_item["id"], from_state="WAITING", quantity="1", disposition="RELEASE")]), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")
        with self.assertRaises(V2Error) as ctx:
            await self.call(reverse_items, K, o["id"], ReversalIn(expected_version=ver, reason="x", items=[
                ReversalLineIn(item_id=sh_item["id"], from_state="WAITING", quantity="1", disposition="WASTE")]), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "DISPOSITION_INVALID")

        # 1) 20 000 reversal → hammasi qarzdan, pul qaytmaydi; tayyorlanmagan — omborga qaytadi
        key = str(uuid.uuid4())
        rev_in = ReversalIn(expected_version=ver, reason="Mijoz tayyorlanmagan taomdan voz kechdi", items=[
            ReversalLineIn(item_id=sh_item["id"], from_state="WAITING", quantity="1", disposition="RELEASE")])
        rv = body(await self.call(reverse_items, K, o["id"], rev_in, FakeRequest(key=key), branch_id=None))
        self.assertEqual((rv["reversed_amount"], rv["debt_reduction"], rv["refund_total"], rv["financial_status"], rv["refund_status"]),
                         ("25000.00", "25000.00", "0.00", "PAID", "PARTIALLY_REFUNDED"))
        self.assertEqual((await self.balance(), await self.stock(self.sh)), (Decimal("-15000"), Decimal("97")))
        again = body(await self.call(reverse_items, K, o["id"], rev_in, FakeRequest(key=key), branch_id=None))
        self.assertEqual(again, rv)                                                                # replay — dublikat yo'q
        self.assertEqual(await self.balance(), Decimal("-15000"))

        # 2) 2 ta tayyorlanayotgan shashlik WASTE (50 000): 15 000 qarzdan, 35 000 pul; ombor o'zgarmaydi
        from apps.kitchen.v2.models import KitchenTicket
        tv = await self.sql(lambda s: _scalar(s, select(KitchenTicket.version).where(KitchenTicket.id == sh_item["ticket_id"])))
        t = body(await self.call(claim_ticket, self.cook, sh_item["ticket_id"], VersionIn(expected_version=tv), FakeRequest(), branch_id=None))
        body(await self.call(start_ticket, self.cook, sh_item["ticket_id"], TicketQtyIn(expected_version=t["version"], items=[QtyLine(item_id=sh_item["id"], quantity="2")]), FakeRequest(), branch_id=None))
        ver = (await self.call(get_order, K, o["id"], branch_id=None))["version"]
        waste = [ReversalLineIn(item_id=sh_item["id"], from_state="PREPARING", quantity="2", disposition="WASTE")]
        with self.assertRaises(V2Error) as ctx:
            await self.call(reverse_items, K, o["id"], ReversalIn(expected_version=ver, reason="Kuyib ketdi", items=waste), FakeRequest(), branch_id=None)
        self.assertEqual((ctx.exception.code, ctx.exception.details), ("REFUND_ALLOCATION_REQUIRED", {"refund_due": "35000.00", "debt_reduced": "15000.00"}))
        with self.assertRaises(V2Error) as ctx:                                                    # kartaga tushum yo'q
            await self.call(reverse_items, K, o["id"], ReversalIn(expected_version=ver, reason="Kuyib ketdi", items=waste,
                            refund_allocations=[RefundAllocationIn(payment_type="CARD", amount="35000", payment_account_id=self.karta)]), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "REFUND_ACCOUNT_LIMIT")
        rv = body(await self.call(reverse_items, K, o["id"], ReversalIn(expected_version=ver, reason="Kuyib ketdi", items=waste,
                  refund_allocations=[RefundAllocationIn(payment_type="CASH", amount="35000", payment_account_id=self.naqd)]), FakeRequest(), branch_id=None))
        self.assertEqual((rv["debt_reduction"], rv["refund_total"], rv["refund_allocations"][0]["payment_account_id"]), ("15000.00", "35000.00", self.naqd))
        self.assertEqual((await self.balance(), await self.stock(self.sh)), (Decimal("0"), Decimal("97")))
        sh_now = self.item(rv["order"], self.sh)
        self.assertEqual((sh_now["waiting_quantity"], sh_now["preparing_quantity"], sh_now["cancelled_quantity"]), ("1.000", "0.000", "3.000"))
        # Oxirgi shashlik: buyurtma qarzi tugagan — 25 000 pul; Naqdda 60 000 − 35 000 = 25 000 qolgan — yetadi
        rv = body(await self.call(reverse_items, K, o["id"], ReversalIn(expected_version=rv["version"], reason="x", items=[
            ReversalLineIn(item_id=sh_item["id"], from_state="WAITING", quantity="1", disposition="RELEASE")],
            refund_allocations=[RefundAllocationIn(payment_type="CASH", amount="25000", payment_account_id=self.naqd)]), FakeRequest(), branch_id=None))
        self.assertEqual((rv["reversed_amount"], rv["debt_reduction"], rv["refund_total"], rv["refund_status"], rv["kitchen_status"]),
                         ("25000.00", "0.00", "25000.00", "REFUNDED", "CANCELLED"))
        self.assertEqual((await self.balance(), await self.stock(self.sh)), (Decimal("0"), Decimal("98")))

        # Buyurtma 2: keyin qarz undirilgan holat — eski debt_amount qayta kamaytirilmaydi
        o2, _ = await self.order_with(W, "ORD-50", [(self.sh, 2)], place_id=(await self.place("T2"))["id"])
        r2 = body(await self.call(settle, K, o2["id"], SettleIn(expected_version=o2["version"], customer_id=self.customer, debt_due_date=due, payments=[
            SettlePaymentIn(payment_type="CASH", amount="10000", cashbox_id=self.naqd), SettlePaymentIn(payment_type="DEBT", amount="40000")]),
            FakeRequest(), branch_id=None))

        async def pay_debt(s):
            c = (await s.execute(select(Customer).where(Customer.id == self.customer))).scalar_one()
            await record_customer_transaction(s, c, transaction_type=CustomerTransactionType.PAYMENT, amount=Decimal("40000"),
                                              company_id=self.tid, cashbox_id=self.naqd, payment_type="CASH")
        await self.sql(pay_debt)
        self.assertEqual(await self.balance(), Decimal("0"))
        it2 = self.item(r2["order"], self.sh)
        one = [ReversalLineIn(item_id=it2["id"], from_state="WAITING", quantity="1", disposition="RELEASE")]
        with self.assertRaises(V2Error) as ctx:                                                    # qarz yo'q — hammasi pul bilan
            await self.call(reverse_items, K, o2["id"], ReversalIn(expected_version=r2["order"]["version"], reason="x", items=one), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.details, {"refund_due": "25000.00", "debt_reduced": "0.00"})
        rv = body(await self.call(reverse_items, K, o2["id"], ReversalIn(expected_version=r2["order"]["version"], reason="x", items=one,
                  refund_allocations=[RefundAllocationIn(payment_type="CASH", amount="25000", cashbox_id=self.naqd)]), FakeRequest(), branch_id=None))
        self.assertEqual((rv["debt_reduction"], rv["refund_total"], await self.balance()), ("0.00", "25000.00", Decimal("0")))
        rv = body(await self.call(reverse_items, K, o2["id"], ReversalIn(expected_version=rv["version"], reason="x", items=one,
                  refund_allocations=[RefundAllocationIn(payment_type="CASH", amount="25000", cashbox_id=self.naqd)]), FakeRequest(), branch_id=None))
        self.assertEqual((rv["refund_total"], rv["refund_status"], rv["kitchen_status"]), ("25000.00", "REFUNDED", "CANCELLED"))

        # Berilgan taom qaytishi: WASTE — ombor oshmaydi; RESTOCK (suv) — oshadi
        o3, _ = await self.order_with(W, "ORD-S", [(self.suv, 2)], place_id=(await self.place("T3"))["id"])
        it3 = self.item(o3, self.suv)
        await self.call(_progress_all, self.cook, it3["ticket_id"], [(it3["id"], "2")])
        cur = await self.call(get_order, W, o3["id"], branch_id=None)
        from apps.kitchen.v2.routes_orders import handover
        h = body(await self.call(handover, W, o3["id"], TicketQtyIn(expected_version=cur["version"], items=[QtyLine(item_id=it3["id"], quantity="2")]), FakeRequest(), branch_id=None))
        r3 = body(await self.call(settle, K, o3["id"], SettleIn(expected_version=h["version"], payments=[SettlePaymentIn(payment_type="CASH", amount="10000", cashbox_id=self.naqd)]),
                                  FakeRequest(), branch_id=None))
        self.assertEqual(await self.stock(self.suv), Decimal("98"))
        with self.assertRaises(V2Error) as ctx:
            await self.call(return_items, K, o3["id"], OrderReturnIn(expected_version=r3["order"]["version"], reason="x",
                            items=[ReturnLineIn(item_id=it3["id"], quantity="1", disposition="RELEASE")]), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "DISPOSITION_INVALID")
        rr = body(await self.call(return_items, K, o3["id"], OrderReturnIn(expected_version=r3["order"]["version"], reason="To'kildi",
                  items=[ReturnLineIn(item_id=it3["id"], quantity="1", disposition="WASTE")],
                  refund_allocations=[RefundAllocationIn(amount="5000", cashbox_id=self.naqd)]), FakeRequest(), branch_id=None))
        self.assertEqual((rr["return"]["kind"], await self.stock(self.suv)), ("RETURN", Decimal("98")))
        rr = body(await self.call(return_items, K, o3["id"], OrderReturnIn(expected_version=rr["order"]["version"], reason="Ochilmagan",
                  items=[ReturnLineIn(item_id=it3["id"], quantity="1", disposition="RESTOCK")],
                  refund_allocations=[RefundAllocationIn(amount="5000", cashbox_id=self.naqd)]), FakeRequest(), branch_id=None))
        self.assertEqual(await self.stock(self.suv), Decimal("99"))
        full = await self.call(get_order, K, o3["id"], branch_id=None)
        self.assertEqual(([x["kind"] for x in full["returns"]], full["refund_status"]), (["RETURN", "RETURN"], "REFUNDED"))

    async def test_cook_scope_events_and_parallel_open(self):
        from fastapi import HTTPException

        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.routes_core import events
        from apps.kitchen.v2.routes_orders import get_order, list_orders, open_order
        from apps.kitchen.v2.schemas import OrderOpenIn

        grill, osh = await self.seed_stations()
        W, C, C2 = self.waiter, self.cook, self.cook2
        g, _ = await self.order_with(W, "G-1", [(self.sh, 1)])
        l, _ = await self.order_with(W, "L-1", [(self.lg, 1)])
        mixed, _ = await self.order_with(W, "M-1", [(self.sh, 1), (self.lg, 1), (self.suv, 1)])
        ids = lambda page: [x["id"] for x in page.items]  # noqa: E731
        lst = await self.call(list_orders, C, branch_id=None, status="OPEN", financial_status=None, kitchen_status=None, place_id=None,
                              waiter_id=None, since=None, cursor=None, limit=50)
        self.assertEqual(ids(lst), [g["id"], mixed["id"]])
        self.assertEqual({i["product_id"] for i in lst.items[1]["items"]}, {self.sh, self.suv})     # o'z bo'limi + bo'limsiz
        self.assertNotIn("total_amount", lst.items[0])
        with self.assertRaises(V2Error) as ctx:
            await self.call(get_order, C, l["id"], branch_id=None)
        self.assertEqual(ctx.exception.status, 404)
        view = await self.call(get_order, C2, mixed["id"], branch_id=None)
        self.assertEqual(({i["product_id"] for i in view["items"]}, {t["station_id"] for t in view["tickets"]}), ({self.lg, self.suv}, {osh["id"], None}))
        self.assertEqual(view["returns"], [])
        ev = await self.call(events, C, branch_id=None, cursor=None, limit=500)
        self.assertNotIn("order.changed", {e["type"] for e in ev.items})
        self.assertTrue(all(e["station_id"] in (None, grill["id"]) for e in ev.items))

        # v1 va v2 bir stolga parallel — bitta faol bandlik
        from apps.kitchen import services as v1
        from apps.kitchen.models import KitchenOrder
        from apps.kitchen.schemas import OrderOpen
        p = await self.place("Parallel")

        async def via_v1():
            async with self.tenancy.tenant_session(self.tid) as s:
                order, _ = await v1.open_order(s, self.manager, OrderOpen(table_id=p["id"]))
                await asyncio.sleep(0.2)
                await s.commit()
                return order.id

        async def via_v2():
            await asyncio.sleep(0.05)
            return body(await self.call(open_order, W, OrderOpenIn(external_id="PAR-2", place_id=p["id"]), FakeRequest()))["id"]

        results = await asyncio.gather(via_v1(), via_v2(), return_exceptions=True)
        ok = [r for r in results if isinstance(r, int)]
        errs = [r for r in results if isinstance(r, Exception)]
        self.assertEqual(len(ok), 1, results)
        self.assertTrue(isinstance(errs[0], (V2Error, HTTPException)), errs)
        open_count = await self.sql(lambda s: _scalar(s, select(__import__("sqlalchemy").func.count(KitchenOrder.id)).where(
            KitchenOrder.table_id == p["id"], KitchenOrder.status == "OPEN")))
        self.assertEqual(open_count, 1)


async def _scalar(s, q):
    v = (await s.execute(q)).scalar()
    return Decimal(str(v)) if isinstance(v, (Decimal, float)) else v


async def _add(s, obj):
    s.add(obj)
    await s.flush()
    return obj.id


async def _progress_all(ticket_id, lines, *, session, user):
    """Oshpaz: claim → start → ready (qator, miqdor)."""
    from apps.kitchen.v2.routes_orders import claim_ticket, ready_ticket, start_ticket
    from apps.kitchen.v2.schemas import QtyLine, TicketQtyIn, VersionIn
    from apps.kitchen.v2.models import KitchenTicket
    v = (await session.execute(select(KitchenTicket.version).where(KitchenTicket.id == ticket_id))).scalar()
    t = body(await claim_ticket(ticket_id, VersionIn(expected_version=v), FakeRequest(), session=session, user=user, branch_id=None))
    qty = [QtyLine(item_id=i, quantity=q) for i, q in lines]
    t = body(await start_ticket(ticket_id, TicketQtyIn(expected_version=t["version"], items=qty), FakeRequest(), session=session, user=user, branch_id=None))
    return body(await ready_ticket(ticket_id, TicketQtyIn(expected_version=t["version"], items=qty), FakeRequest(), session=session, user=user, branch_id=None))


async def _get_order(order_id, *, session, user):
    from apps.kitchen.v2.routes_orders import get_order
    return await get_order(order_id, session=session, user=user, branch_id=None)


if __name__ == "__main__":
    unittest.main()
