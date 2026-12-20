"""Kitchen v2.1 (spec v2 U01–U03, U08) — bo'lim a'zolari versiyasi, nofaol joylarni o'qish, xarita sahifalash (250 joy,
dublikatsiz), restoran sozlamalari, chegirma (aniq taqsimot), xizmat haqi va ofitsiant komissiyasi snapshoti, settle
sotuvi, reversalda ulushlar, restoran hisoboti (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_kitchen_v2_pricing.py' -v
"""
import json
import os
import unittest
import uuid
from datetime import date, timedelta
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
class KitchenV2PricingTests(unittest.IsolatedAsyncioTestCase):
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
        self.tid = (await tenancy.create_tenant("Kitchen V2 pricing", db_url=await self.new_db("tenant"))).id
        from apps.branch.models import Branch
        from apps.customer.models import Customer
        from apps.product.models import Price, Product
        from apps.sale.models import Cashbox
        from apps.station.models import PosStation
        from apps.user.models import User, UserType

        async with tenancy.tenant_session(self.tid) as s:
            b = Branch(name="Chilonzor", company_id=self.tid, external_id="F-01")
            s.add(b)
            await s.flush()
            self.b1 = b.id
            mk = lambda name, t, **kw: User(username=name, email=f"{name}@k.uz", password="x", user_type=t, company_id=self.tid, **kw)  # noqa: E731
            self.owner, self.manager = mk("owner", UserType.CEO), mk("manager", UserType.MANAGER, branch_id=b.id)
            self.cashier, self.waiter = mk("cashier", UserType.CASHIER, branch_id=b.id), mk("waiter", UserType.WAITER, branch_id=b.id, first_name="Bobur")
            self.cook, self.cook2 = mk("cook", UserType.COOK, branch_id=b.id), mk("cook2", UserType.COOK, branch_id=b.id)
            prods = [Product(name=n, external_id=e) for n, e in (("Shashlik", "SH"), ("A", "A"), ("B", "B"), ("C", "C"))]
            customer = Customer(name="Ali", phone_number="+998901112233", company_id=self.tid)
            s.add_all([self.owner, self.manager, self.cashier, self.waiter, self.cook, self.cook2, customer, *prods])
            await s.flush()
            for p, price in zip(prods, ("25000", "10000", "20000", "30000")):
                s.add(Price(product_id=p.id, price=Decimal(price), company_id=self.tid))
            naqd = Cashbox(name="Naqd", branch_id=b.id)
            s.add_all([naqd, PosStation(name="Kassa 1", branch_id=b.id, is_open=True)])
            await s.commit()
            self.sh, self.pa, self.pb, self.pc = (p.id for p in prods)
            self.customer, self.naqd = customer.id, naqd.id

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_kv2p_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def call(self, fn, user, *args, **kw):
        async with self.tenancy.tenant_session(self.tid) as s:
            return await fn(*args, session=s, user=user, **kw)

    async def order_with(self, user, external_id, lines, place_id=None):
        from apps.kitchen.v2.routes_orders import open_order, send_items
        from apps.kitchen.v2.schemas import OrderItemsIn, OrderLineIn, OrderOpenIn
        o = body(await self.call(open_order, user, OrderOpenIn(external_id=external_id, place_id=place_id, branch_id=self.b1 if user is self.owner else None), FakeRequest()))
        r = body(await self.call(send_items, user, o["id"], OrderItemsIn(expected_version=o["version"], items=[
            OrderLineIn(client_line_id=f"{external_id}-{i}", product_id=pid, quantity=str(q)) for i, (pid, q) in enumerate(lines)]),
            FakeRequest(), branch_id=self.b1 if user is self.owner else None))
        return r["order"]

    # ------------------------------------------------------------------
    async def test_members_version_and_inactive_places(self):
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.routes_places import create_hall, create_place, get_place, list_places, patch_place
        from apps.kitchen.v2.routes_stations import create_station, list_members, list_stations, put_members
        from apps.kitchen.v2.schemas import HallIn, MembersPut, PlaceIn, PlacePatch, StationIn

        st = body(await self.call(create_station, self.owner, StationIn(branch_id=self.b1, name="Grill"), FakeRequest()))
        self.assertEqual((st["version"], st["members_version"]), (1, 1))
        mem = await self.call(list_members, self.manager, st["id"], branch_id=None)
        self.assertEqual((mem.station_id, mem.members_version, mem.items, mem.next_cursor), (st["id"], 1, [], None))
        r = body(await self.call(put_members, self.manager, st["id"], MembersPut(expected_version=1, user_ids=[self.cook.id]), FakeRequest(), branch_id=None))
        self.assertEqual(r["version"], 2)                                                     # javobdagi version = members_version
        with self.assertRaises(V2Error) as ctx:                                               # parallel ikkinchi tahrir
            await self.call(put_members, self.manager, st["id"], MembersPut(expected_version=1, user_ids=[self.cook2.id]), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "VERSION_CONFLICT")
        lst = await self.call(list_stations, self.manager, branch_id=None, cursor=None, limit=50)
        self.assertEqual((lst.items[0]["version"], lst.items[0]["members_version"]), (1, 2))   # station.version ≠ members_version
        mem = await self.call(list_members, self.manager, st["id"], branch_id=None)
        self.assertEqual((mem.members_version, [m["user_id"] for m in mem.items]), (2, [self.cook.id]))

        hall = body(await self.call(create_hall, self.manager, HallIn(name="Zal"), FakeRequest()))
        p1 = body(await self.call(create_place, self.manager, PlaceIn(hall_id=hall["id"], name="T1"), FakeRequest(), branch_id=None))
        p2 = body(await self.call(create_place, self.manager, PlaceIn(hall_id=hall["id"], name="X3", place_type="ROOM", seats=6), FakeRequest(), branch_id=None))
        off = body(await self.call(patch_place, self.manager, p2["id"], PlacePatch(expected_version=p2["version"], is_active=False), FakeRequest(), branch_id=None))
        plain = await self.call(list_places, self.waiter, branch_id=None, floor_id=None, hall_id=None, include_inactive=False, cursor=None, limit=50)
        self.assertEqual([p["id"] for p in plain.items], [p1["id"]])
        with self.assertRaises(V2Error) as ctx:
            await self.call(list_places, self.waiter, branch_id=None, floor_id=None, hall_id=None, include_inactive=True, cursor=None, limit=50)
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")
        allp = await self.call(list_places, self.manager, branch_id=None, floor_id=None, hall_id=hall["id"], include_inactive=True, cursor=None, limit=1)
        self.assertEqual(([p["id"] for p in allp.items], allp.next_cursor is not None), ([p1["id"]], True))
        rest = await self.call(list_places, self.manager, branch_id=None, floor_id=None, hall_id=hall["id"], include_inactive=True, cursor=allp.next_cursor, limit=1)
        self.assertEqual((rest.items[0]["id"], rest.items[0]["is_active"], rest.next_cursor), (p2["id"], False, None))
        fresh = await self.call(get_place, self.manager, p2["id"], branch_id=None)
        self.assertEqual((fresh.version, fresh.is_active), (off["version"], False))
        back = body(await self.call(patch_place, self.manager, p2["id"], PlacePatch(expected_version=fresh.version, is_active=True), FakeRequest(), branch_id=None))
        self.assertTrue(back["is_active"])

    async def test_map_pagination_is_complete_and_stable(self):
        from apps.kitchen.models import KitchenHall, KitchenTable
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.models import KitchenFloor
        from apps.kitchen.v2.routes_places import get_map

        async with self.tenancy.tenant_session(self.tid) as s:   # 250 joy: aralash sort_order, 2 qavat, 5 hudud
            f1, f2 = KitchenFloor(branch_id=self.b1, name="2-qavat", sort_order=2), KitchenFloor(branch_id=self.b1, name="1-qavat", sort_order=1)
            s.add_all([f1, f2])
            await s.flush()
            halls = [KitchenHall(name=f"H{i}", company_id=self.tid, branch_id=self.b1, floor_id=(f1.id if i % 2 else f2.id),
                                 sort_order=(5 - i), is_active=True) for i in range(5)]
            s.add_all(halls)
            await s.flush()
            for n in range(250):
                h = halls[n % 5]
                s.add(KitchenTable(hall_id=h.id, company_id=self.tid, name=f"P{n}", sort_order=(n * 7) % 13, is_active=True))
            await s.commit()
        seen, cursor, pages = [], None, 0
        while True:
            m = await self.call(get_map, self.waiter, branch_id=None, floor_id=None, hall_id=None, place_type=None, status="ALL",
                                search=None, cursor=cursor, limit=37)
            seen.extend(p.id for p in m.items)
            pages += 1
            cursor = m.next_cursor
            if cursor is None:
                break
        self.assertEqual((len(seen), len(set(seen)), pages), (250, 250, 7))                      # aynan bir marta, oxirida null
        full = await self.call(get_map, self.waiter, branch_id=None, floor_id=None, hall_id=None, place_type=None, status="ALL",
                               search=None, cursor=None, limit=100)
        self.assertEqual(seen[:100], [p.id for p in full.items])                                  # sahifalash = yagona tartib
        self.assertEqual(full.counts["all"], 250)
        first = await self.call(get_map, self.waiter, branch_id=None, floor_id=None, hall_id=None, place_type=None, status="ALL",
                                search=None, cursor=None, limit=10)
        with self.assertRaises(V2Error) as ctx:                                                   # boshqa filtr — cursor yaroqsiz
            await self.call(get_map, self.waiter, branch_id=None, floor_id=None, hall_id=None, place_type="TABLE", status="ALL",
                            search=None, cursor=first.next_cursor, limit=10)
        self.assertEqual(ctx.exception.code, "CURSOR_INVALID")
        self.assertNotIn("sort_key", full.model_dump(mode="json")["items"][0])

    async def test_settings_discount_service_commission_settle_report(self):
        from apps.kitchen.v2 import printing as PR
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.routes_orders import get_order, reverse_items, set_discount, settle
        from apps.kitchen.v2.routes_settings import get_settings, patch_settings, summary
        from apps.kitchen.v2.schemas import (DiscountIn, RateIn, ReversalIn, ReversalLineIn, SettingsPatch, SettleIn,
                                             SettlePaymentIn)
        from apps.sale.models import Sale

        cur = await self.call(get_settings, self.waiter, branch_id=None)
        self.assertEqual((cur["version"], cur["service_charge"], cur["waiter_commission"]["enabled"]),
                         (0, {"enabled": False, "rate_percent": "0.00"}, False))
        with self.assertRaises(V2Error) as ctx:
            await self.call(patch_settings, self.waiter, SettingsPatch(expected_version=0, service_charge=RateIn(enabled=True, rate_percent="10")), FakeRequest())
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")
        st = body(await self.call(patch_settings, self.manager, SettingsPatch(expected_version=0, service_charge=RateIn(enabled=True, rate_percent="10"),
                                                                              waiter_commission=RateIn(enabled=True, rate_percent="3")), FakeRequest()))
        self.assertEqual((st["version"], st["service_charge"]["rate_percent"], st["waiter_commission"]["rate_percent"]), (1, "10.00", "3.00"))
        with self.assertRaises(V2Error) as ctx:
            await self.call(patch_settings, self.manager, SettingsPatch(expected_version=0, carry_forward={"enabled": True}), FakeRequest())
        self.assertEqual(ctx.exception.code, "VERSION_CONFLICT")

        o = await self.order_with(self.waiter, "SVC-1", [(self.sh, 4)])                  # 100 000 brutto
        self.assertEqual((o["totals"]["service_total"], o["total_amount"], o["totals"]["pricing_policy_version"]), ("10000.00", "110000.00", 1))
        with self.assertRaises(V2Error) as ctx:                                            # chegirma — faqat menejer/egasi
            await self.call(set_discount, self.waiter, o["id"], DiscountIn(expected_version=o["version"], amount="10000", reason="x"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")
        with self.assertRaises(V2Error) as ctx:
            await self.call(set_discount, self.manager, o["id"], DiscountIn(expected_version=o["version"], amount="200000", reason="x"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "DISCOUNT_TOO_LARGE")
        d = body(await self.call(set_discount, self.manager, o["id"], DiscountIn(expected_version=o["version"], amount="10000", reason="Doimiy mijoz"), FakeRequest(), branch_id=None))
        self.assertEqual(d["totals"], {"items_gross": "100000.00", "discount_total": "10000.00", "items_net": "90000.00", "service_total": "9000.00",
                                       "total": "99000.00", "waiter_commission": "2700.00", "discount_percent": None, "service_rate_percent": "10.00",
                                       "commission_rate_percent": "3.00", "pricing_policy_version": 1})
        # Sozlama o'zgaradi — yuborilgan buyurtma snapshot bilan qoladi, yangi buyurtma yangi stavka bilan
        await self.call(patch_settings, self.manager, SettingsPatch(expected_version=1, service_charge=RateIn(enabled=True, rate_percent="15")), FakeRequest())
        self.assertEqual((await self.call(get_order, self.waiter, o["id"], branch_id=None))["totals"]["service_total"], "9000.00")
        o2 = await self.order_with(self.waiter, "SVC-2", [(self.pa, 1), (self.pb, 1), (self.pc, 1)])
        self.assertEqual((o2["totals"]["service_rate_percent"], o2["totals"]["pricing_policy_version"]), ("15.00", 2))
        d2 = body(await self.call(set_discount, self.manager, o2["id"], DiscountIn(expected_version=o2["version"], amount="10", reason="x"), FakeRequest(), branch_id=None))
        shares = [Decimal(i["discount_amount"]) for i in sorted(d2["items"], key=lambda i: i["id"])]
        self.assertEqual((shares, sum(shares)), ([Decimal("1.67"), Decimal("3.33"), Decimal("5.00")], Decimal("10.00")))   # aynan jami
        self.assertEqual(sum(Decimal(i["service_amount"]) for i in d2["items"]), Decimal(d2["totals"]["service_total"]))
        pct = body(await self.call(set_discount, self.manager, o2["id"], DiscountIn(expected_version=d2["version"], percent="10", reason="x"), FakeRequest(), branch_id=None))
        self.assertEqual((pct["totals"]["discount_total"], pct["totals"]["discount_percent"]), ("6000.00", "10.00"))
        own = await self.order_with(self.owner, "OWN-1", [(self.pa, 1)])                    # egasining (ofitsiantsiz) buyurtmasi
        self.assertEqual(own["totals"]["waiter_commission"], "0.00")
        cook_view = await self.call(get_order, self.cook, o["id"], branch_id=None)
        self.assertNotIn("totals", cook_view)

        # Prebill hujjati — xizmat haqi va chegirma
        from apps.kitchen.models import KitchenOrder
        from sqlalchemy.orm import selectinload
        async with self.tenancy.tenant_session(self.tid) as s:
            row = (await s.execute(select(KitchenOrder).options(selectinload(KitchenOrder.items)).where(KitchenOrder.id == o["id"]))).scalar_one()
            doc = PR.bill_document(row, list(row.items), place_name=None, paid=Decimal("0"), debt=Decimal("0"), title="Oldindan hisob")
        self.assertEqual(doc["totals"], {"subtotal": "100000.00", "discount": "10000.00", "service": "9000.00", "total": "99000.00",
                                         "paid": "0.00", "debt": "0.00"})

        # Settle: 60 000 naqd + 39 000 qarz; sotuv qatorlari xizmat haqi bilan, chegirma sotuv darajasida
        due = date.today() + timedelta(days=3)
        r = body(await self.call(settle, self.cashier, o["id"], SettleIn(expected_version=d["version"], customer_id=self.customer, debt_due_date=due, payments=[
            SettlePaymentIn(payment_type="CASH", amount="60000", cashbox_id=self.naqd), SettlePaymentIn(payment_type="DEBT", amount="39000")]),
            FakeRequest(), branch_id=None))
        self.assertEqual((r["sale"]["total_amount"], r["order"]["totals"]["waiter_commission"]), ("99000.00", "2700.00"))
        from sqlalchemy.orm import selectinload as sl
        async with self.tenancy.tenant_session(self.tid) as s:
            sale = (await s.execute(select(Sale).options(sl(Sale.items)).where(Sale.id == r["sale"]["id"]))).scalar_one()
            self.assertEqual((Decimal(sale.discount_amount), sum(Decimal(i.amount) for i in sale.items)), (Decimal("10000"), Decimal("109000")))
        # Reversal: 1/4 qism = (90 000 + 9 000) / 4 = 24 750 — qarzdan; xizmat ulushi 2 250, komissiya kamayishi 675
        item = r["order"]["items"][0]
        rv = body(await self.call(reverse_items, self.cashier, o["id"], ReversalIn(expected_version=r["order"]["version"], reason="Voz kechdi", items=[
            ReversalLineIn(item_id=item["id"], from_state="WAITING", quantity="1", disposition="RELEASE")]), FakeRequest(), branch_id=None))
        self.assertEqual((rv["reversed_amount"], rv["debt_reduction"], rv["refund_total"]), ("24750.00", "24750.00", "0.00"))
        self.assertEqual((rv["reversal"]["kind"], rv["order"]["totals"]["total"]), ("REVERSAL", "99000.00"))   # to'langan hisob muzlagan

        rep = await self.call(summary, self.manager, date_from=date.today(), date_to=date.today(), timezone="Asia/Tashkent", branch_id=None)
        self.assertEqual({k: rep[k] for k in ("settled_orders", "items_net", "service_total", "discount_total", "sales_total", "debt_issued",
                                              "returns_total", "refund_total", "service_refunded", "debt_reduced_by_returns", "outstanding_debt",
                                              "waiter_commission", "debt_collected")},
                         {"settled_orders": 1, "items_net": "90000.00", "service_total": "9000.00", "discount_total": "10000.00",
                          "sales_total": "99000.00", "debt_issued": "39000.00", "returns_total": "24750.00", "refund_total": "0.00",
                          "service_refunded": "2250.00", "debt_reduced_by_returns": "24750.00", "outstanding_debt": "14250.00",
                          "waiter_commission": "2025.00", "debt_collected": "0.00"})
        self.assertEqual(rep["accounts"], [{"id": self.naqd, "payment_type": "CASH", "name": "Naqd", "received": "60000.00", "refunded": "0.00",
                                            "debt_collected": "0.00"}])
        self.assertEqual([(w["waiter_id"], w["orders"], w["commission"]) for w in rep["waiters"]], [(self.waiter.id, 1, "2025.00")])
        with self.assertRaises(V2Error) as ctx:
            await self.call(summary, self.waiter, date_from=date.today(), date_to=date.today(), timezone="Asia/Tashkent", branch_id=None)
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")
        with self.assertRaises(V2Error) as ctx:
            await self.call(summary, self.manager, date_from=date.today(), date_to=date.today() - timedelta(days=1), timezone="Asia/Tashkent", branch_id=None)
        self.assertEqual(ctx.exception.code, "PERIOD_INVALID")


if __name__ == "__main__":
    unittest.main()
