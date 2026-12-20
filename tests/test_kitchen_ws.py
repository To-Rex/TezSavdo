"""Kitchen v2 WebSocket (`/kitchen/v2/ws`) va kassir hodisalari — real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_kitchen_ws.py' -v

Tekshiriladi: ko'rinish qoidalari (tenant/filial/bo'lim/ofitsiant/rol/noma'lum tur — HTTP va WS bitta funksiya);
hello + cursor replay (tartib, filtr), eski cursor → resync_required, oqim boshdan; jonli nashr → faqat ko'rinadigani,
replay bilan dublikat emas; nashr bo'lmagan (faqat DB) hodisa durable catch-up bilan yetadi; ping/pong; boshqa filial
so'ralsa 4403; tokensiz 4401; sotuv/mijoz balansi/smena/kassa o'zgarishi outbox'ga `sale.changed` /
`customer.balance.changed` / `sales_station.changed` / `cashbox.changed` bo'lib tushadi va bir marta nashr qilinadi;
HTTP `/events` kassirga ularni beradi, oshpazga bermaydi; kitchen mutatsiyasi hodisasi ikki marta nashr qilinmaydi.
"""
import asyncio
import json
import unittest
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select, text
from starlette.websockets import WebSocketState

from tests import test_kitchen_v2_orders as M

D = Decimal


class FakeWS:
    """Starlette WebSocket o'rnida: yuborilganlar `sent`, yopilish kodi `closed`."""

    def __init__(self, headers=None):
        self.headers = headers or {}
        self.sent: list[dict] = []
        self.closed = None
        self.client_state = WebSocketState.CONNECTED
        self._in: asyncio.Queue = asyncio.Queue()

    async def accept(self):
        pass

    async def send_text(self, s):
        self.sent.append(json.loads(s))

    async def send_json(self, o):
        self.sent.append(o)

    async def receive_text(self):
        return await self._in.get()

    async def close(self, code=1000, reason=""):
        self.closed = code
        self.client_state = WebSocketState.DISCONNECTED

    def push(self, obj):
        self._in.put_nowait(json.dumps(obj))

    def types(self):
        return [m.get("type") for m in self.sent]

    def events(self):
        return [m for m in self.sent if m.get("event_id")]


async def until(pred, timeout=5.0):
    loop = asyncio.get_event_loop()
    end = loop.time() + timeout
    while loop.time() < end:
        if pred():
            return True
        await asyncio.sleep(0.02)
    return pred()


class KitchenWsTests(M.KitchenV2OrdersTests):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        from unittest.mock import AsyncMock, patch
        from apps.realtime.emitter import install
        install()                                   # prod'dagi kabi: ORM commit → jonli nashr (outbox bilan)
        # Testda Redis yo'q — xotira shinasi (ulanishga urinib 1–2 s kutmasin)
        for target in ("apps.realtime.bus.get_redis", "apps.kitchen.v2.routes_ws.get_redis"):
            p = patch(target, AsyncMock(return_value=None))
            p.start()
            self.addCleanup(p.stop)

    async def add_event(self, type_, *, branch="own", station_id=None, target_user_id=None, order_id=None, payload=None):
        from apps.kitchen.v2.models import KitchenEvent
        async with self.tenancy.tenant_session(self.tid) as s:
            ev = KitchenEvent(branch_id=(self.b1 if branch == "own" else branch), station_id=station_id, type=type_,
                              order_id=order_id, target_user_id=target_user_id, payload=payload or {},
                              occurred_at=datetime.now().astimezone())
            s.add(ev)
            await s.commit()
            return ev.id

    def socket(self, user, *, branch_id=None, cursor=None, token=None):
        from apps.kitchen.v2.routes_ws import KitchenSocket
        ws = FakeWS()
        sock = KitchenSocket(ws, tenant_id=self.tid, user=user, branch_id=branch_id, cursor=cursor, token=token)
        task = asyncio.create_task(sock.run())
        return ws, sock, task

    async def stop(self, *tasks):
        for t in tasks:
            t.cancel()
            try:
                await t
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass

    # ---------- qoidalar ----------
    async def test_visibility_rules(self):
        from apps.kitchen.v2.events import Scope, visible

        cashier = Scope(tenant_id=1, user_id=10, role="CASHIER", branch_id=5)
        cook = Scope(tenant_id=1, user_id=11, role="COOK", branch_id=5, station_ids={3})
        waiter = Scope(tenant_id=1, user_id=12, role="WAITER", branch_id=5)

        def ev(type_, **kw):
            return {"type": type_, "branch_id": 5, "station_id": None, "target_user_id": None, **kw}

        self.assertTrue(visible(cashier, ev("order.changed")))
        self.assertFalse(visible(cashier, ev("order.changed", branch_id=6)), "boshqa filial")
        self.assertFalse(visible(cashier, ev("weird.event")), "noma'lum tur — default-deny")
        self.assertTrue(visible(cashier, ev("sale.changed")))
        self.assertFalse(visible(cook, ev("sale.changed")), "sotuv oshpazga emas")
        self.assertFalse(visible(waiter, ev("sale.changed")))
        self.assertTrue(visible(cashier, ev("customer.balance.changed", branch_id=None)), "kompaniya miqyosi — kassirga")
        self.assertTrue(visible(waiter, ev("customer.balance.changed", branch_id=None)))
        self.assertFalse(visible(cook, ev("customer.balance.changed", branch_id=None)))
        self.assertFalse(visible(cashier, ev("order.changed", branch_id=None)), "filialsiz order — hech kimga")
        self.assertTrue(visible(cook, ev("ticket.changed", station_id=3)))
        self.assertFalse(visible(cook, ev("ticket.changed", station_id=4)), "boshqa bo'lim")
        self.assertTrue(visible(cook, ev("availability.changed")), "bo'limsiz oshxona signali")
        self.assertFalse(visible(cook, ev("order.changed")), "bo'limsiz order oshpazga emas")
        self.assertTrue(visible(waiter, ev("kitchen.item.ready", target_user_id=12)))
        self.assertFalse(visible(waiter, ev("kitchen.item.ready", target_user_id=13)), "boshqa ofitsiantning tayyor signali")
        self.assertTrue(visible(cashier, ev("kitchen.item.ready", target_user_id=13)), "kassir progressni ko'radi")

    # ---------- WebSocket ----------
    async def test_replay_live_catchup_and_resync(self):
        from apps.kitchen.v2 import routes_ws
        from apps.kitchen.v2.events import encode_cursor, envelope
        from apps.kitchen.v2.models import KitchenEvent
        from apps.realtime import bus

        st, p1, p2, day = await self.seed_kitchen()           # o'z hodisalarini yozadi (layout, day, availability…)
        e_order = await self.add_event("order.changed", order_id=77)
        e_ticket = await self.add_event("ticket.changed", station_id=st["id"], order_id=77)
        e_other_station = await self.add_event("ticket.changed", station_id=st["id"] + 100, order_id=78)
        e_ready_w1 = await self.add_event("kitchen.item.ready", target_user_id=self.waiter.id, order_id=77)
        e_ready_w2 = await self.add_event("kitchen.item.ready", target_user_id=self.waiter2.id, order_id=79)
        e_other_branch = await self.add_event("order.changed", branch=self.b1 + 500, order_id=80)
        e_sale = await self.add_event("sale.changed", payload={"sale_id": 1})
        e_cw = await self.add_event("customer.balance.changed", branch=None, payload={"customer_id": self.customer})
        e_weird = await self.add_event("weird.event")

        # Kassir, cursor = boshi: replay faqat ko'rinadiganlar, tartibda
        ws, sock, task = self.socket(self.cashier, cursor=encode_cursor(0))
        await until(lambda: any(m.get("event_id") == f"evt-{e_cw}" for m in ws.sent))
        hello = ws.sent[0]
        self.assertEqual((hello["type"], hello["resume_status"], hello["branch_id"], hello["protocol_version"]),
                         ("hello", "accepted", self.b1, 1))
        ids = [int(m["event_id"][4:]) for m in ws.events()]
        self.assertEqual(ids, sorted(ids), "tartib id bo'yicha")
        for eid in (e_order, e_ticket, e_other_station, e_ready_w1, e_ready_w2, e_sale, e_cw):
            self.assertIn(eid, ids)
        for eid in (e_other_branch, e_weird):
            self.assertNotIn(eid, ids)
        sale_msg = next(m for m in ws.events() if m["event_id"] == f"evt-{e_sale}")
        self.assertEqual((sale_msg["resource_type"], sale_msg["payload"]["sale_id"]), ("sale", 1))
        self.assertIn("sales", sale_msg["invalidate"])
        # Jonli: yangi hodisa nashr qilinadi → yetadi; replay'dagisi qayta nashr qilinsa — dublikat emas
        e_live = await self.add_event("order.changed", order_id=81)
        async with self.tenancy.tenant_session(self.tid) as s:
            row = await s.get(KitchenEvent, e_live)
            await bus.publish(self.tid, envelope(row))
            old = await s.get(KitchenEvent, e_order)
            await bus.publish(self.tid, envelope(old))
        await until(lambda: any(m.get("event_id") == f"evt-{e_live}" for m in ws.sent))
        self.assertEqual(sum(1 for m in ws.events() if m["event_id"] == f"evt-{e_order}"), 1)
        # Durable: faqat DB'ga yozilgan (nashr yo'q) hodisa catch-up bilan yetadi
        e_silent = await self.add_event("order.changed", order_id=82)
        routes_ws.CATCHUP_EVERY = 0.5
        try:
            self.assertTrue(await until(lambda: any(m.get("event_id") == f"evt-{e_silent}" for m in ws.sent), timeout=6))
        finally:
            routes_ws.CATCHUP_EVERY = 10.0
        # Ping → pong (id bilan)
        ws.push({"type": "ping", "id": "p-1"})
        await until(lambda: any(m.get("type") == "pong" for m in ws.sent))
        self.assertEqual(next(m for m in ws.sent if m.get("type") == "pong")["id"], "p-1")
        await self.stop(task)

        # Ofitsiant: boshqa ofitsiantning ready signali yo'q, o'ziniki bor; sotuv hodisasi yo'q
        ws_w, _, task_w = self.socket(self.waiter, cursor=encode_cursor(0))
        await until(lambda: any(m.get("event_id") == f"evt-{e_ready_w1}" for m in ws_w.sent))
        await asyncio.sleep(0.2)
        ids_w = [int(m["event_id"][4:]) for m in ws_w.events()]
        self.assertIn(e_ready_w1, ids_w)
        self.assertNotIn(e_ready_w2, ids_w)
        self.assertNotIn(e_sale, ids_w)
        self.assertIn(e_cw, ids_w, "mijoz balansi — ofitsiant mijozni o'qiy oladi")
        await self.stop(task_w)

        # Oshpaz: faqat o'z bo'limi + bo'limsiz oshxona signallari
        ws_c, _, task_c = self.socket(self.cook, cursor=encode_cursor(0))
        await until(lambda: any(m.get("event_id") == f"evt-{e_ticket}" for m in ws_c.sent))
        await asyncio.sleep(0.2)
        ids_c = [int(m["event_id"][4:]) for m in ws_c.events()]
        self.assertIn(e_ticket, ids_c)
        self.assertIn(e_ready_w1, ids_c, "bo'limsiz oshxona signali (COOK_UNSCOPED_EVENTS) — oshpazga ham")
        for eid in (e_other_station, e_order, e_sale, e_cw, e_other_branch):
            self.assertNotIn(eid, ids_c)
        await self.stop(task_c)

        # Cursor'siz: replay yo'q, faqat keyingi jonli hodisalar
        ws_f, sock_f, task_f = self.socket(self.cashier)
        await until(lambda: ws_f.sent)
        self.assertEqual(ws_f.sent[0]["resume_status"], "fresh")
        await asyncio.sleep(0.2)
        self.assertEqual(ws_f.events(), [])
        await self.stop(task_f)

        # Eski cursor (tarix o'chirilgan) → resync_required, oqim boshdan
        async with self.tenancy.tenant_session(self.tid) as s:
            await s.execute(text("DELETE FROM kitchen_events WHERE id <= :i"), {"i": e_ticket})
            await s.commit()
        ws_r, _, task_r = self.socket(self.cashier, cursor=encode_cursor(1))
        await until(lambda: len(ws_r.sent) >= 2)
        self.assertEqual(ws_r.sent[0]["resume_status"], "resync_required")
        self.assertEqual((ws_r.sent[1]["type"], ws_r.sent[1]["reason"]), ("resync_required", "CURSOR_EXPIRED"))
        self.assertIn("sales", ws_r.sent[1]["resources"])
        await asyncio.sleep(0.2)
        self.assertEqual(ws_r.events(), [], "resync'dan keyin eski hodisalar qayta yuborilmaydi")
        await self.stop(task_r)

        # Yaroqsiz cursor ham resync
        ws_b, _, task_b = self.socket(self.cashier, cursor="xxx")
        await until(lambda: len(ws_b.sent) >= 2)
        self.assertEqual(ws_b.sent[1]["type"], "resync_required")
        await self.stop(task_b)

    async def test_scope_and_auth_refusals(self):
        from apps.kitchen.v2.routes_ws import CLOSE_AUTH, CLOSE_SCOPE, kitchen_ws

        # Kassir boshqa filialni so'radi → 4403 (ma'lumot chiqmaydi)
        ws, sock, task = self.socket(self.cashier, branch_id=self.b1 + 500)
        await asyncio.wait_for(task, 10)
        self.assertEqual(ws.closed, CLOSE_SCOPE)
        self.assertEqual(ws.sent[0]["type"], "error")
        # Egasi filialsiz → 4403 BRANCH_REQUIRED
        ws2, _, task2 = self.socket(self.owner)
        await asyncio.wait_for(task2, 10)
        self.assertEqual((ws2.closed, ws2.sent[0]["code"]), (CLOSE_SCOPE, "BRANCH_REQUIRED"))
        # Egasi filial bilan — ishlaydi
        ws3, _, task3 = self.socket(self.owner, branch_id=self.b1)
        await until(lambda: ws3.sent)
        self.assertEqual((ws3.sent[0]["type"], ws3.sent[0]["role"]), ("hello", "OWNER"))
        await self.stop(task3)
        # Tokensiz ulanish → 4401
        ws4 = FakeWS()
        await kitchen_ws(ws4, branch_id=None, cursor=None, token=None)
        self.assertEqual((ws4.closed, ws4.sent[0]["code"]), (CLOSE_AUTH, "AUTH_REQUIRED"))

    # ---------- kassir hodisalari (durable outbox) ----------
    async def test_business_events_outbox_and_publish_once(self):
        from apps.kitchen.v2.routes_core import events as http_events
        from apps.realtime import bus
        from apps.sale.models import Cashbox, Sale
        from apps.sale.schemas import SaleCreate
        from apps.sale.services import cancel_sale, create_sale_idempotent
        from apps.station.models import PosStation

        local = bus.subscribe_local(self.tid)
        try:
            async with self.tenancy.tenant_session(self.tid) as s:
                k = Cashbox(name="Kassa", branch_id=self.b1)
                s.add(k)
                await s.commit()
                cashbox_id = k.id
            data = SaleCreate(external_id="WS-S-1", branch_id=self.b1, cashbox_id=cashbox_id, customer_id=self.customer,
                              items=[{"product_id": self.shashlik, "quantity": "1", "price": "25000", "amount": "25000"}],
                              payments=[{"payment_type": "CASH", "amount": "10000", "cashbox_id": cashbox_id},
                                        {"payment_type": "DEBT", "amount": "15000"}],
                              total_amount="25000", discount_amount="0")
            async with self.tenancy.tenant_session(self.tid) as s:
                sale, created = await create_sale_idempotent(s, data, cashier_id=self.cashier.id, company_id=self.tid)
                await s.commit()
            async with self.tenancy.tenant_session(self.tid) as s:
                locked = (await s.execute(select(Sale).where(Sale.id == sale.id))).scalar_one()
                await cancel_sale(s, locked, cancelled_by="admin", company_id=self.tid)
                await s.commit()
                st = (await s.execute(select(PosStation).limit(1))).scalar_one()
                st.is_open = False
                await s.commit()
            rows = await self.rows("SELECT type, branch_id, payload FROM kitchen_events ORDER BY id")
            kinds = [(r[0], r[1], (r[2] or {}).get("kind")) for r in rows]
            self.assertIn(("cashbox.changed", None, None), kinds)
            self.assertIn(("sale.changed", self.b1, "created"), kinds)
            self.assertIn(("sale.changed", self.b1, "cancelled"), kinds)
            self.assertIn(("customer.balance.changed", None, None), kinds)
            self.assertIn(("sales_station.changed", self.b1, None), kinds)
            sale_created = next(r for r in rows if r[0] == "sale.changed" and r[2].get("kind") == "created")
            self.assertEqual((sale_created[2]["sale_id"], sale_created[2]["external_id"], sale_created[2]["customer_id"]),
                             (sale.id, "WS-S-1", self.customer))
            self.assertEqual(sum(1 for r in rows if r[0] == "customer.balance.changed"), 2, "har tranzaksiyada bir marta")
            # Jonli kanalga har hodisa bir marta
            await asyncio.sleep(0.2)
            published = []
            while not local.empty():
                published.append(json.loads(local.get_nowait()))
            ids = [m["event_id"] for m in published if m.get("event_id")]
            self.assertEqual(len(ids), len(set(ids)), "dublikat nashr yo'q")
            self.assertEqual(set(m["type"] for m in published if m.get("event_id")),
                             {"cashbox.changed", "sale.changed", "customer.balance.changed", "sales_station.changed"})
            # HTTP /events: kassir ko'radi, oshpaz ko'rmaydi
            page_k = await self.call(http_events, self.cashier, branch_id=None, cursor=None, limit=100)
            page_c = await self.call(http_events, self.cook, branch_id=None, cursor=None, limit=100)
            types_k = {i["type"] for i in page_k.items}
            types_c = {i["type"] for i in page_c.items}
            self.assertTrue({"sale.changed", "customer.balance.changed", "sales_station.changed", "cashbox.changed"} <= types_k)
            self.assertFalse(types_c & {"sale.changed", "customer.balance.changed", "sales_station.changed", "cashbox.changed"})
            sale_item = next(i for i in page_k.items if i["type"] == "sale.changed")
            self.assertEqual((sale_item["resource_type"], sale_item["payload"]["sale_id"]), ("sale", sale.id))
        finally:
            bus.unsubscribe_local(self.tid, local)

    async def test_kitchen_mutation_publishes_each_event_once(self):
        from apps.kitchen.v2.routes_orders import open_order
        from apps.kitchen.v2.schemas import OrderOpenIn
        from apps.realtime import bus

        st, p1, p2, day = await self.seed_kitchen()
        local = bus.subscribe_local(self.tid)
        try:
            await self.call(open_order, self.waiter, OrderOpenIn(external_id="ORD-WS", place_id=p1["id"], guests=2), M.FakeRequest())
            await asyncio.sleep(0.2)
            published = []
            while not local.empty():
                published.append(json.loads(local.get_nowait()))
            ids = [m["event_id"] for m in published if m.get("event_id")]
            self.assertTrue(ids)
            self.assertEqual(len(ids), len(set(ids)), "emitter va publish_pending — ikkisi ham nashr qilmaydi")
            self.assertIn("order.changed", {m["type"] for m in published})
            op = [m for m in published if m["type"] == "order.changed"][0]
            self.assertEqual((op["resource_type"], op["branch_id"]), ("order", self.b1))
            self.assertIsNotNone(op["operation_id"])
        finally:
            bus.unsubscribe_local(self.tid, local)

    async def rows(self, sql, **params):
        async with self.tenancy.tenant_session(self.tid) as s:
            return (await s.execute(text(sql), params)).all()


for _name in [n for n in dir(M.KitchenV2OrdersTests) if n.startswith("test_")]:
    setattr(KitchenWsTests, _name, None)


if __name__ == "__main__":
    unittest.main()
