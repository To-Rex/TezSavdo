"""Yig'uvchi (PICKER): navbat → olish → skaner/qo'lda belgilash (topildi, yo'q, o'rniga) → tayyor → qabul (sotuv yig'ilgan
miqdor bilan); bo'shatish, rad etish qoidalari, mijoz ko'rinishi, admin tafsilot sahifasi — real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_customer_picking.py' -v
"""
import os
import unittest
import uuid
from decimal import Decimal
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.requests import Request

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


def req(path: str) -> Request:
    return Request({"type": "http", "http_version": "1.1", "method": "GET", "scheme": "http", "server": ("test", 80), "client": ("127.0.0.1", 0),
                    "root_path": "", "path": path, "raw_path": path.encode(), "query_string": b"", "headers": [(b"host", b"test")]})


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class CustomerPickingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False), "PYTHON_DOTENV_DISABLED": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401
        import app  # noqa: F401 — admin shablonlari

        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Picking Market", db_url=await self.new_db("tenant"))).id
        from apps.branch.models import Branch
        from apps.customer.control_models import CustomerAccount, CustomerCompanyLink
        from apps.customer.models import Customer
        from apps.product.models import Price, Product, ProductBarcode
        from apps.user.models import User, UserType

        async with tenancy.tenant_session(self.tid) as s:
            b = Branch(name="Yunusobod", company_id=self.tid, external_id="F-01")
            s.add(b)
            await s.flush()
            self.b1 = b.id
            self.picker1 = User(username="picker1", email="p1@m.uz", password="x", first_name="Sardor", user_type=UserType.PICKER, company_id=self.tid, branch_id=b.id)
            self.picker2 = User(username="picker2", email="p2@m.uz", password="x", first_name="Dilshod", last_name="Karimov", user_type=UserType.PICKER, company_id=self.tid, branch_id=b.id)
            self.cashier = User(username="cashier", email="k@m.uz", password="x", user_type=UserType.CASHIER, company_id=self.tid, branch_id=b.id)
            self.manager = User(username="manager", email="m@m.uz", password="x", user_type=UserType.MANAGER, company_id=self.tid)
            self.adm = User(username="admin", email="a@m.uz", password="x", user_type=UserType.ADMIN, company_id=self.tid)
            self.waiter = User(username="waiter", email="w@m.uz", password="x", user_type=UserType.WAITER, company_id=self.tid, branch_id=b.id)
            pa, pb, pc = Product(name="Olma", external_id="A"), Product(name="Non", external_id="B"), Product(name="Choy", external_id="C")
            customer = Customer(name="Ali Valiyev", phone_number="+998901112233", company_id=self.tid)
            s.add_all([self.picker1, self.picker2, self.cashier, self.manager, self.adm, self.waiter, pa, pb, pc, customer])
            await s.flush()
            s.add_all([ProductBarcode(product_id=pa.id, barcode="111"), ProductBarcode(product_id=pb.id, barcode="222"), ProductBarcode(product_id=pc.id, barcode="333"),
                       Price(product_id=pa.id, price=Decimal("10000"), company_id=self.tid, branch_id=None),
                       Price(product_id=pb.id, price=Decimal("5000"), company_id=self.tid, branch_id=None),
                       Price(product_id=pc.id, price=Decimal("7000"), company_id=self.tid, branch_id=None)])
            await s.commit()
            self.customer_id = customer.id
        async with tenancy.control_session() as cs:
            acc = CustomerAccount(phone="+998901112233", name="Ali")
            cs.add(acc)
            await cs.flush()
            cs.add(CustomerCompanyLink(account_id=acc.id, tenant_id=self.tid, customer_id=self.customer_id))
            await cs.commit()
            self.account_id = acc.id

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_pick_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def make_order(self, lines: list[tuple[str, str]]) -> int:
        """Mijoz buyurtmasi (narx katalogdan — mobil `POST /orders` bilan bir xil qurilish)."""
        from apps.customer import catalog_service
        from apps.customer.control_models import CustomerOrder, CustomerOrderItem

        async with self.tenancy.tenant_session(self.tid) as ts:
            rows = await catalog_service.build_order_items(ts, self.tid, [{"product_external_id": e, "quantity": q} for e, q in lines], branch_id=self.b1)
        async with self.tenancy.control_session() as cs:
            order = CustomerOrder(account_id=self.account_id, tenant_id=self.tid, customer_id=self.customer_id, branch_id=self.b1,
                                  total_amount=sum((r["amount"] for r in rows), Decimal("0")), address="Yunusobod 4")
            cs.add(order)
            await cs.flush()
            for r in rows:
                cs.add(CustomerOrderItem(order_id=order.id, **r))
            await cs.commit()
            return order.id

    async def call(self, fn, user, *args, **kw):
        async with self.tenancy.tenant_session(self.tid) as ts, self.tenancy.control_session() as cs:
            return await fn(*args, session=ts, control=cs, user=user, **kw)

    async def call_c(self, fn, user, *args, **kw):
        async with self.tenancy.tenant_session(self.tid) as ts, self.tenancy.control_session() as cs:   # tenant context — tenancy.current_tenant_id()
            return await fn(*args, control=cs, user=user, **kw)

    async def order(self, order_id):
        from apps.customer.control_models import CustomerOrder
        async with self.tenancy.control_session() as cs:
            return await cs.get(CustomerOrder, order_id)

    async def test_cashier_desk_orders(self):
        """Kassa «Buyurtmalar» sahifasi: guruhlar va hisoblagichlar, filial chegarasi, tafsilot, qabul → «Tayyor»
        (Telegram taklifi, jonli hodisa) → «Mijoz olib ketdi»; noto'g'ri o'tishlar rad etiladi."""
        from apps.branch.models import Branch
        from apps.customer.control_models import CustomerOrder
        from apps.customer.order_routes import DeskStatusIn, accept_order_endpoint, desk_order_detail, desk_order_status, desk_orders, reject_order
        from apps.realtime import bus
        from apps.telegram_courier import service as tg_service

        K = self.cashier
        o1 = await self.make_order([("A", "2"), ("B", "1")])
        o2 = await self.make_order([("C", "1")])
        async with self.tenancy.tenant_session(self.tid) as s:
            b2 = Branch(name="Chilonzor", company_id=self.tid, external_id="F-02")
            s.add(b2)
            await s.commit()
        o3 = await self.make_order([("A", "1")])
        async with self.tenancy.control_session() as cs:
            (await cs.get(CustomerOrder, o3)).branch_id = b2.id          # boshqa filial — kassir ko'rmaydi
            await cs.commit()

        async def desk(group="NEW", user=K):
            return await self.call_c(desk_orders, user, group=group, limit=100, before_id=None)

        with self.assertRaises(HTTPException) as ctx:
            await desk(user=self.waiter)
        self.assertEqual(ctx.exception.status_code, 403)
        with self.assertRaises(HTTPException) as ctx:
            await desk("XYZ")
        self.assertEqual(ctx.exception.status_code, 400)
        r = await desk()
        self.assertEqual([o["id"] for o in r["orders"]], [o1, o2])                     # eskisi birinchi
        self.assertEqual((r["summary"]["waiting"], r["summary"]["groups"]["NEW"]), (2, 2))
        first = r["orders"][0]
        self.assertEqual((first["customer"]["name"], first["items_count"], first["address"], first["lat"]), ("Ali", 2, "Yunusobod 4", None))
        self.assertNotIn("items", first)
        self.assertEqual([o["id"] for o in (await desk(user=self.manager))["orders"]], [o1, o2, o3])   # filialsiz menejer — hammasi

        d = await self.call(desk_order_detail, K, o1)
        self.assertEqual(([i["name"] for i in d["items"]], d["items"][0]["barcodes"], d["status"]), (["Olma", "Non"], ["111"], "NEW"))
        with self.assertRaises(HTTPException) as ctx:
            await self.call(desk_order_detail, K, o3)
        self.assertEqual(ctx.exception.status_code, 404)

        events, offers = [], []

        async def fake_publish(tid, event):
            events.append(event)

        async def fake_offer(order_id):
            offers.append(order_id)
            return 0

        with patch.object(bus, "publish", fake_publish), patch.object(tg_service, "offer_order_safe", fake_offer):
            with self.assertRaises(HTTPException) as ctx:                               # avval qabul
                await self.call_c(desk_order_status, K, o1, body=DeskStatusIn(status="READY"))
            self.assertIn("qabul", ctx.exception.detail)
            await self.call(accept_order_endpoint, K, o1)
            r = await desk("ACCEPTED")
            self.assertEqual(([o["id"] for o in r["orders"]], r["orders"][0]["sale_external_id"], r["summary"]["waiting"]), ([o1], f"MO-{o1}", 1))
            with self.assertRaises(HTTPException):                                       # tayyor emas — olib ketdi yo'q
                await self.call_c(desk_order_status, K, o1, body=DeskStatusIn(status="DELIVERED"))
            with self.assertRaises(HTTPException):
                await self.call_c(desk_order_status, K, o1, body=DeskStatusIn(status="COURIER"))
            out = await self.call_c(desk_order_status, K, o1, body=DeskStatusIn(status="ready"))
            self.assertEqual(out["status"], "READY")
            self.assertEqual((offers, events[-1]["action"]), ([o1], "ready"))
            self.assertEqual((await self.call_c(desk_order_status, K, o1, body=DeskStatusIn(status="READY")))["status"], "READY")   # takror
            self.assertEqual(offers, [o1])
            self.assertEqual([o["id"] for o in (await desk("READY"))["orders"]], [o1])
            out = await self.call_c(desk_order_status, K, o1, body=DeskStatusIn(status="DELIVERED"))
            self.assertEqual(out["status"], "DELIVERED")
            self.assertIsNotNone(out["delivered_at"])
            self.assertEqual(events[-1]["action"], "delivered")
        self.assertEqual((await self.call_c(reject_order, K, o2))["status"], "CANCELLED")
        r = await desk("DONE")
        self.assertEqual(([o["id"] for o in r["orders"]], r["summary"]["done_today"], r["summary"]["waiting"]), ([o2, o1], 2, 0))
        self.assertEqual(len((await desk("ALL"))["orders"]), 2)

        async with self.tenancy.control_session() as cs:                               # kuryerdagi buyurtmani kassa yakunlamaydi
            o = await cs.get(CustomerOrder, o1)
            o.status, o.courier_name = "COURIER", "Jasur"
            await cs.commit()
        with self.assertRaises(HTTPException) as ctx:
            await self.call_c(desk_order_status, K, o1, body=DeskStatusIn(status="DELIVERED"))
        self.assertIn("kuryer", ctx.exception.detail)
        r = await desk("READY")
        self.assertEqual((r["orders"][0]["courier_name"], r["summary"]["courier"]), ("Jasur", 1))

    async def test_pick_flow_scan_substitute_complete_accept(self):
        from apps.customer.order_routes import accept_order_endpoint
        from apps.customer.picking_routes import (PickItemIn, ScanIn, claim_order, complete_order, picking_detail, picking_queue,
                                                  release_order, scan_barcode, search_substitutes, set_item)
        from apps.customer import picking_service as svc
        from apps.sale.models import Sale

        P1, P2, K, M = self.picker1, self.picker2, self.cashier, self.manager
        oid = await self.make_order([("A", "2"), ("B", "1")])
        self.assertEqual(Decimal((await self.order(oid)).total_amount), Decimal("25000"))

        with self.assertRaises(HTTPException) as ctx:   # ofitsiant yig'uvchi emas
            await self.call_c(picking_queue, self.waiter, status="ACTIVE", limit=100, before_id=None)
        self.assertEqual(ctx.exception.status_code, 403)
        q = await self.call_c(picking_queue, P1, status="ACTIVE", limit=100, before_id=None)
        self.assertEqual(([o["id"] for o in q["orders"]], q["summary"]["new"], q["orders"][0]["customer"]["phone"]), ([oid], 1, "+998901112233"))
        self.assertEqual(len(q["orders"][0]["items"]), 2)

        # Olish — atomar; boshqa yig'uvchi 409; o'zi qayta — o'sha
        o = await self.call_c(claim_order, P2, oid)
        self.assertEqual((o["status"], o["picker_id"], o["picker_name"]), ("PICKING", P2.id, "Dilshod Karimov"))
        with self.assertRaises(HTTPException) as ctx:
            await self.call_c(claim_order, P1, oid)
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual((await self.call_c(claim_order, P2, oid))["status"], "PICKING")
        q = await self.call_c(picking_queue, P1, status="ACTIVE", limit=100, before_id=None)
        self.assertEqual(q["orders"], [])                                               # boshqa yig'uvchining buyurtmasi ko'rinmaydi
        q = await self.call_c(picking_queue, M, status="ACTIVE", limit=100, before_id=None)
        self.assertEqual(len(q["orders"]), 1)                                           # menejer hammasini ko'radi
        with self.assertRaises(HTTPException) as ctx:   # yig'ilmoqda — qabul kutadi
            await self.call(accept_order_endpoint, K, oid)
        self.assertIn("yig'ilmoqda", ctx.exception.detail)

        # Tafsilot — tovar ma'lumoti (shtrix-kod, narx)
        d = await self.call(picking_detail, P2, oid)
        a_item = next(i for i in d["items"] if i["product_external_id"] == "A")
        b_item = next(i for i in d["items"] if i["product_external_id"] == "B")
        self.assertEqual((a_item["barcodes"], a_item["pick_status"], d["pending_count"]), (["111"], "PENDING", 2))

        # Skaner: 111 → 1 (qisman) → 2 (to'liq) → ortiq 400; noma'lum kod 404; buyurtmada yo'q tovar 404 + tovar
        with self.assertRaises(HTTPException) as ctx:
            await self.call(scan_barcode, P1, oid, ScanIn(barcode="111"))
        self.assertEqual(ctx.exception.status_code, 403)
        r = await self.call(scan_barcode, P2, oid, ScanIn(barcode="111"))
        self.assertEqual((r["item"]["pick_status"], r["item"]["picked_quantity"], r["line_complete"], r["picked_total"]), ("PARTIAL", 1.0, False, 15000.0))
        r = await self.call(scan_barcode, P2, oid, ScanIn(barcode="111"))
        self.assertEqual((r["item"]["pick_status"], r["item"]["picked_quantity"], r["line_complete"], r["pending_count"]), ("FOUND", 2.0, True, 1))
        with self.assertRaises(HTTPException) as ctx:
            await self.call(scan_barcode, P2, oid, ScanIn(barcode="111"))
        self.assertEqual(ctx.exception.status_code, 400)
        with self.assertRaises(HTTPException) as ctx:
            await self.call(scan_barcode, P2, oid, ScanIn(barcode="999"))
        self.assertEqual(ctx.exception.status_code, 404)
        with self.assertRaises(HTTPException) as ctx:
            await self.call(scan_barcode, P2, oid, ScanIn(barcode="333"))
        self.assertEqual((ctx.exception.status_code, ctx.exception.detail["code"], ctx.exception.detail["product"]["external_id"]), (404, "ITEM_NOT_IN_ORDER", "C"))
        with self.assertRaises(HTTPException) as ctx:   # yakunlash — B hali belgilanmagan
            await self.call(complete_order, P2, oid, None)
        self.assertEqual((ctx.exception.detail["code"], ctx.exception.detail["items"]), ("ITEMS_PENDING", ["Non"]))

        # O'rniga tovar: qidiruv + SUBSTITUTED (narx katalogdan)
        async with self.tenancy.tenant_session(self.tid) as ts:
            found = await search_substitutes(q="cho", branch_id=None, limit=20, session=ts, user=P2)
        self.assertEqual([p["external_id"] for p in found["products"]], ["C"])
        with self.assertRaises(HTTPException) as ctx:
            await self.call(set_item, P2, oid, b_item["id"], PickItemIn(status="SUBSTITUTED"))
        self.assertIn("substitute_external_id", ctx.exception.detail)
        r = await self.call(set_item, P2, oid, b_item["id"], PickItemIn(status="SUBSTITUTED", substitute_external_id="C", note="Non tugagan"))
        self.assertEqual((r["item"]["pick_status"], r["item"]["substitute"]["name"], r["item"]["substitute"]["price"], r["item"]["effective_amount"], r["picked_total"], r["pending_count"]),
                         ("SUBSTITUTED", "Choy", 7000.0, 7000.0, 27000.0, 0))

        # Tayyor → PICKED, summa yig'ilgan jamiga teng
        done = await self.call(complete_order, P2, oid, None)
        self.assertEqual((done["status"], done["total_amount"], done["picked_total"], done["ordered_total"]), ("PICKED", 27000.0, 27000.0, 25000.0))
        self.assertIsNotNone(done["picked_at"])
        q = await self.call_c(picking_queue, P2, status="PICKED", limit=100, before_id=None)
        self.assertEqual(([o["id"] for o in q["orders"]], q["summary"]["picked_today_mine"], q["summary"]["picking_mine"]), ([oid], 1, 0))
        with self.assertRaises(HTTPException) as ctx:   # PICKED — qayta belgilanmaydi
            await self.call(set_item, P2, oid, a_item["id"], PickItemIn(status="MISSING"))
        self.assertEqual(ctx.exception.status_code, 400)
        # Mijoz ko'rinishi
        async with self.tenancy.control_session() as cs:
            items = await svc.items_of(cs, oid)
        cust = [svc.customer_item_out(i) for i in items]
        self.assertEqual(({c["pick_status"] for c in cust}, cust[1]["substitute"]["name"], cust[1]["effective_amount"]), ({"FOUND", "SUBSTITUTED"}, "Choy", 7000.0))

        # Qabul — sotuv yig'ilgan qatorlar bilan: Olma 2 × 10 000 + Choy 1 × 7 000
        res = await self.call(accept_order_endpoint, K, oid)
        self.assertEqual((res["status"], res["sale_external_id"]), ("ACCEPTED", f"MO-{oid}"))
        from sqlalchemy.orm import selectinload
        async with self.tenancy.tenant_session(self.tid) as ts:
            sale = (await ts.execute(select(Sale).options(selectinload(Sale.items)).where(Sale.external_id == f"MO-{oid}"))).scalar_one()
            self.assertEqual(Decimal(sale.total_amount), Decimal("27000"))
            self.assertEqual(sorted((Decimal(i.quantity), Decimal(i.price)) for i in sale.items), [(Decimal("1"), Decimal("7000")), (Decimal("2"), Decimal("10000"))])
        self.assertEqual(Decimal((await self.order(oid)).total_amount), Decimal("27000"))

        # Bo'shatish va rad etish qoidalari
        oid2 = await self.make_order([("A", "1")])
        await self.call_c(claim_order, P2, oid2)
        with self.assertRaises(HTTPException) as ctx:
            await self.call_c(release_order, P1, oid2)
        self.assertEqual(ctx.exception.status_code, 403)
        self.assertEqual((await self.call_c(release_order, M, oid2))["status"], "NEW")
        o2 = await self.order(oid2)
        self.assertEqual((o2.picker_id, o2.picked_total), (None, None))
        await self.call_c(claim_order, P1, oid2)
        from apps.customer.order_routes import reject_order
        self.assertEqual((await self.call_c(reject_order, K, oid2))["status"], "CANCELLED")   # PICKING da rad etish mumkin
        # Hamma qator MISSING — yakunlanmaydi
        oid3 = await self.make_order([("B", "1")])
        await self.call_c(claim_order, P1, oid3)
        d3 = await self.call(picking_detail, P1, oid3)
        await self.call(set_item, P1, oid3, d3["items"][0]["id"], PickItemIn(status="MISSING"))
        with self.assertRaises(HTTPException) as ctx:
            await self.call(complete_order, P1, oid3, None)
        self.assertIn("Hech narsa", ctx.exception.detail)

        # Admin tafsilot sahifasi
        from apps.retail_admin import di
        from apps.retail_admin.routes import customer_order_detail_page
        di._current_section.set("customer-orders")
        async with self.tenancy.tenant_session(self.tid) as ts, self.tenancy.control_session() as cs:
            resp = await customer_order_detail_page(oid, req(f"/retail-admin/customer-orders/{oid}"), session=ts, control=cs, user=self.adm)
        html = resp.body.decode()
        self.assertEqual(resp.status_code, 200)
        self.assertIn("Choy", html)
        self.assertIn("Dilshod Karimov", html)
        self.assertIn("27", html)


if __name__ == "__main__":
    unittest.main()
