"""Kitchen v2 — to'langan hisobni bo'shatishda oshxonani yakunlash (E47, real PostgreSQL).

Oshpaz ilovada «boshladim / tayyor» ni bosmagan bo'lsa ham to'lab ketgan mijozning joyi bo'shaydi: qolgan porsiyalar
«berildi» ga o'tadi, kunlik porsiya CONSUME bo'ladi. To'lanmagan hisob avvalgidek 409 UNFINISHED_ITEMS.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_kitchen_release_autocomplete.py' -v
"""
import uuid
from decimal import Decimal

from sqlalchemy import func, select

from tests import test_kitchen_v2_orders as base   # klass nomi modulga olinmaydi — ota testlar bu yerda qayta yurmasin

FakeRequest, body = base.FakeRequest, base.body


class KitchenReleaseAutocompleteTests(base.KitchenV2OrdersTests):
    # ---------- yordamchilar ----------
    async def open_and_send(self, user, external_id, place_id, lines):
        """Buyurtma ochadi va taom yuboradi. lines: [(product_id, qty)] → (order, {product_id: item}, {station_id: ticket})."""
        from apps.kitchen.v2.routes_orders import open_order, send_items
        from apps.kitchen.v2.schemas import OrderItemsIn, OrderLineIn, OrderOpenIn

        o = body(await self.call(open_order, user, OrderOpenIn(external_id=external_id, place_id=place_id, guests=2), FakeRequest()))
        r = body(await self.call(send_items, user, o["id"], OrderItemsIn(expected_version=o["version"], items=[
            OrderLineIn(client_line_id=f"{external_id}-{n}", product_id=pid, quantity=qty) for n, (pid, qty) in enumerate(lines)]),
            FakeRequest(), branch_id=None))
        items = {i["product_id"]: i for i in r["order"]["items"]}
        tickets = {t["station_id"]: t for t in r["tickets"]}
        return r["order"], items, tickets

    async def pay(self, order_id, version, amount):
        from apps.kitchen.v2.routes_orders import settle
        from apps.kitchen.v2.schemas import SettleIn, SettlePaymentIn

        r = body(await self.call(settle, self.cashier, order_id, SettleIn(expected_version=version, payments=[
            SettlePaymentIn(payment_type="CASH", amount=amount)]), FakeRequest(), branch_id=None))
        self.assertEqual(r["order"]["financial_status"], "PAID")
        return r["order"]

    async def do_release(self, user, order_id, version, key=None):
        from apps.kitchen.v2.routes_orders import release
        from apps.kitchen.v2.schemas import ReleaseIn

        branch = self.b1 if user.branch_id is None else None                             # egasi filialni o'zi aytadi
        return body(await self.call(release, user, order_id, ReleaseIn(expected_version=version, customer_departed=True),
                                    FakeRequest(key=key), branch_id=branch))

    async def moves(self, order_id, type_="CONSUME"):
        from apps.kitchen.v2.models import KitchenDayMovement

        async with self.tenancy.tenant_session(self.tid) as s:
            rows = (await s.execute(select(KitchenDayMovement).where(
                KitchenDayMovement.order_id == order_id, KitchenDayMovement.type == type_).order_by(KitchenDayMovement.id))).scalars().all()
            return [(m.product_id, Decimal(m.quantity), m.reason, m.actor_id) for m in rows]

    async def order_events(self, order_id, type_):
        from apps.kitchen.v2.models import KitchenEvent

        async with self.tenancy.tenant_session(self.tid) as s:
            rows = (await s.execute(select(KitchenEvent).where(KitchenEvent.order_id == order_id, KitchenEvent.type == type_)
                                    .order_by(KitchenEvent.id))).scalars().all()
            return [(e.ticket_id, e.payload or {}) for e in rows]

    # ---------- to'langan: oshpaz hech narsa bosmagan ----------
    async def test_paid_order_releases_and_serves_what_the_cook_never_marked(self):
        from apps.kitchen.models import KitchenItemStatus, KitchenOrderItem
        from apps.kitchen.v2.models import KitchenTicket
        from apps.kitchen.v2.routes_days import close_preview
        from apps.kitchen.v2.routes_orders import get_order, queue
        from apps.kitchen.v2.routes_places import get_map

        st, p1, p2, day = await self.seed_kitchen()
        o, items, tickets = await self.open_and_send(self.waiter, "REL-1", p1["id"], [(self.shashlik, "3"), (self.suv, "2")])
        self.assertEqual((await self.availability(day["id"], self.shashlik))["reserved"], "3.000")
        o = await self.pay(o["id"], o["version"], "85000")
        self.assertEqual((o["kitchen_status"], o["status"]), ("PENDING", "OPEN"))       # to'landi, oshxona esa «kutmoqda»

        # Kassir: stol buyurtmasida na «tayyor», na «berildi» huquqi bor — bo'shatish esa bor.
        key = str(uuid.uuid4())
        r = await self.do_release(self.cashier, o["id"], o["version"], key=key)
        self.assertEqual((r["status"], r["financial_status"], r["kitchen_status"], r["occupancy_status"], r["place_status"]),
                         ("CLOSED", "PAID", "COMPLETED", "RELEASED", "FREE"))
        by_product = {i["product_id"]: i for i in r["items"]}
        for pid, qty in ((self.shashlik, "3.000"), (self.suv, "2.000")):
            i = by_product[pid]
            self.assertEqual((i["waiting_quantity"], i["preparing_quantity"], i["ready_quantity"], i["handed_quantity"]),
                             ("0.000", "0.000", "0.000", qty))
        self.assertEqual(r["auto_served"], [{"item_id": i["id"], "quantity": i["handed_quantity"]} for i in sorted(r["items"], key=lambda x: x["id"])])
        self.assertEqual(r["total_amount"], "85000.00")                                  # hisob muzlagan — o'zgarmadi

        # Kunlik porsiya: handover bilan bir xil CONSUME (rezerv → sarf), kim bo'shatgani yozilgan.
        av = await self.availability(day["id"], self.shashlik)
        self.assertEqual((av["reserved"], av["consumed"]), ("0.000", "3.000"))
        sh_moves = [m for m in await self.moves(o["id"]) if m[0] == self.shashlik]
        self.assertEqual(sh_moves, [(self.shashlik, Decimal("3"), f"Buyurtma #{o['id']} (to'langan hisob bo'shatildi)", self.cashier.id)])

        # Ticketlar tugadi, oshpaz navbatidan chiqdi, v1 ko'rinishida qator SERVED.
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual({t.status for t in (await s.execute(select(KitchenTicket).where(KitchenTicket.order_id == o["id"]))).scalars().all()}, {"COMPLETED"})
            rows = (await s.execute(select(KitchenOrderItem).where(KitchenOrderItem.order_id == o["id"]))).scalars().all()
            self.assertEqual({i.status for i in rows}, {KitchenItemStatus.SERVED})
            self.assertTrue(all(i.served_at is not None for i in rows))
        qc = await self.call(queue, self.cook, branch_id=None, station_id=None, status="ACTIVE", cursor=None, limit=50)
        self.assertEqual(qc.items, [])
        full = await self.call(get_order, self.manager, o["id"], branch_id=None)
        self.assertEqual({t["status"] for t in full["tickets"]}, {"COMPLETED"})

        # Hodisalar: har ticket bo'yicha bitta `ticket.changed` (auto_served belgisi bilan), buyurtmada ro'yxat.
        tev = [e for e in await self.order_events(o["id"], "ticket.changed") if e[1].get("auto_served")]
        self.assertEqual({e[0] for e in tev}, {t["id"] for t in tickets.values()})
        self.assertTrue(all(e[1]["status"] == "COMPLETED" for e in tev))
        oev = (await self.order_events(o["id"], "order.changed"))[-1][1]
        self.assertEqual((oev["status"], oev["kitchen_status"], oev["auto_served"]), ("CLOSED", "COMPLETED", r["auto_served"]))

        # Joy bo'sh; kunni yopishga to'siq qolmadi (ilgari UNFINISHED_KITCHEN_ITEMS turardi).
        m = await self.call(get_map, self.waiter, branch_id=None, floor_id=None, hall_id=None, place_type=None, status="ALL", search=None, cursor=None, limit=50)
        self.assertEqual(next(p for p in m.items if p.id == p1["id"]).status, "FREE")
        pv = await self.call(close_preview, self.manager, day["id"], branch_id=None)
        self.assertEqual((pv["can_close"], pv["write_off"]), (True, [{"product_id": self.shashlik, "quantity": "7.000"}]))

        # Takror (o'sha kalit): o'sha javob, ikkinchi CONSUME yo'q.
        again = await self.do_release(self.cashier, o["id"], o["version"], key=key)
        self.assertEqual(again, r)
        self.assertEqual(len([m for m in await self.moves(o["id"]) if m[0] == self.shashlik]), 1)
        self.assertEqual((await self.availability(day["id"], self.shashlik))["consumed"], "3.000")

    # ---------- to'lanmagan: avvalgi 409, hech narsa yozilmaydi ----------
    async def test_unpaid_order_with_open_portions_still_refuses_and_writes_nothing(self):
        from apps.kitchen.models import KitchenOrder, KitchenOrderItem
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.models import KitchenDayMovement, KitchenTicket

        st, p1, p2, day = await self.seed_kitchen()
        o, items, tickets = await self.open_and_send(self.waiter, "REL-2", p1["id"], [(self.shashlik, "2"), (self.suv, "1")])
        async with self.tenancy.tenant_session(self.tid) as s:
            before_moves = (await s.execute(select(func.count()).select_from(KitchenDayMovement))).scalar()
        for user in (self.waiter, self.cashier, self.manager, self.owner):
            with self.assertRaises(V2Error) as ctx:
                await self.do_release(user, o["id"], o["version"])
            self.assertEqual((ctx.exception.code, ctx.exception.status), ("UNFINISHED_ITEMS", 409))
            self.assertEqual(sorted(ctx.exception.details["item_ids"]), sorted(i["id"] for i in items.values()))
        async with self.tenancy.tenant_session(self.tid) as s:
            order = (await s.execute(select(KitchenOrder).where(KitchenOrder.id == o["id"]))).scalar_one()
            self.assertEqual((order.financial_status, order.kitchen_status, order.occupancy_status, order.version), ("UNPAID", "PENDING", "OCCUPIED", o["version"]))
            rows = (await s.execute(select(KitchenOrderItem).where(KitchenOrderItem.order_id == o["id"]))).scalars().all()
            self.assertEqual({(Decimal(i.waiting_qty), Decimal(i.handed_qty)) for i in rows}, {(Decimal("2"), Decimal("0")), (Decimal("1"), Decimal("0"))})
            self.assertEqual({t.status for t in (await s.execute(select(KitchenTicket).where(KitchenTicket.order_id == o["id"]))).scalars().all()}, {"PENDING"})
            self.assertEqual((await s.execute(select(func.count()).select_from(KitchenDayMovement))).scalar(), before_moves)
        self.assertEqual((await self.availability(day["id"], self.shashlik))["reserved"], "2.000")
        self.assertEqual([e for e in await self.order_events(o["id"], "occupancy.changed") if e[1].get("status") == "FREE"], [])

    # ---------- to'langan, yarim yo'lda: har bucket, avval berilgani ikki marta sanalmaydi ----------
    async def test_paid_order_midway_serves_only_what_is_still_open(self):
        from apps.kitchen.v2.routes_orders import handover, ready_ticket, start_ticket
        from apps.kitchen.v2.schemas import QtyLine, TicketQtyIn

        st, p1, p2, day = await self.seed_kitchen()
        o, items, tickets = await self.open_and_send(self.waiter, "REL-3", p1["id"], [(self.shashlik, "4"), (self.suv, "2")])
        sh, grill = items[self.shashlik], tickets[st["id"]]
        # shashlik 4: 3 tasi boshlandi, 2 tasi tayyor, 1 tasi berildi → kutmoqda 1, tayyorlanmoqda 1, tayyor 1, berilgan 1
        t = body(await self.call(start_ticket, self.cook, grill["id"], TicketQtyIn(expected_version=grill["version"], items=[QtyLine(item_id=sh["id"], quantity="3")]), FakeRequest(), branch_id=None))
        t = body(await self.call(ready_ticket, self.cook, grill["id"], TicketQtyIn(expected_version=t["version"], items=[QtyLine(item_id=sh["id"], quantity="2")]), FakeRequest(), branch_id=None))
        from apps.kitchen.v2.routes_orders import get_order
        cur = await self.call(get_order, self.waiter, o["id"], branch_id=None)
        cur = body(await self.call(handover, self.waiter, o["id"], TicketQtyIn(expected_version=cur["version"], items=[QtyLine(item_id=sh["id"], quantity="1")]), FakeRequest(), branch_id=None))
        i = next(x for x in cur["items"] if x["id"] == sh["id"])
        self.assertEqual((i["waiting_quantity"], i["preparing_quantity"], i["ready_quantity"], i["handed_quantity"]), ("1.000", "1.000", "1.000", "1.000"))
        o = await self.pay(o["id"], cur["version"], "110000")

        r = await self.do_release(self.waiter, o["id"], o["version"])                    # ofitsiant ham bo'shata oladi
        self.assertEqual((r["status"], r["kitchen_status"], r["place_status"]), ("CLOSED", "COMPLETED", "FREE"))
        i = next(x for x in r["items"] if x["id"] == sh["id"])
        self.assertEqual((i["waiting_quantity"], i["preparing_quantity"], i["ready_quantity"], i["handed_quantity"]), ("0.000", "0.000", "0.000", "4.000"))
        self.assertEqual(sorted((a["item_id"], a["quantity"]) for a in r["auto_served"]),
                         sorted([(sh["id"], "3.000"), (items[self.suv]["id"], "2.000")]))
        # ledger: 1 (handover) + 3 (bo'shatish) = 4, rezerv 0
        self.assertEqual([m[1] for m in await self.moves(o["id"]) if m[0] == self.shashlik], [Decimal("1"), Decimal("3")])
        av = await self.availability(day["id"], self.shashlik)
        self.assertEqual((av["reserved"], av["consumed"]), ("0.000", "4.000"))

    # ---------- to'langan va hammasi berilgan: avvalgidek, auto_served bo'sh ----------
    async def test_paid_order_with_everything_handed_releases_as_before(self):
        from apps.kitchen.v2.routes_orders import get_order, handover, ready_ticket, start_ticket
        from apps.kitchen.v2.schemas import QtyLine, TicketQtyIn

        st, p1, p2, day = await self.seed_kitchen()
        o, items, tickets = await self.open_and_send(self.waiter, "REL-4", p1["id"], [(self.shashlik, "1")])
        sh, grill = items[self.shashlik], tickets[st["id"]]
        line = [QtyLine(item_id=sh["id"], quantity="1")]
        t = body(await self.call(start_ticket, self.cook, grill["id"], TicketQtyIn(expected_version=grill["version"], items=line), FakeRequest(), branch_id=None))
        await self.call(ready_ticket, self.cook, grill["id"], TicketQtyIn(expected_version=t["version"], items=line), FakeRequest(), branch_id=None)
        cur = await self.call(get_order, self.waiter, o["id"], branch_id=None)
        cur = body(await self.call(handover, self.waiter, o["id"], TicketQtyIn(expected_version=cur["version"], items=line), FakeRequest(), branch_id=None))
        o = await self.pay(o["id"], cur["version"], "25000")
        r = await self.do_release(self.cashier, o["id"], o["version"])
        self.assertEqual((r["status"], r["kitchen_status"], r["auto_served"]), ("CLOSED", "COMPLETED", []))
        self.assertEqual(len(await self.moves(o["id"])), 1)                              # faqat handover'ning CONSUME'i
        self.assertEqual([e for e in await self.order_events(o["id"], "ticket.changed") if e[1].get("auto_served")], [])
        self.assertNotIn("auto_served", (await self.order_events(o["id"], "order.changed"))[-1][1])

    # ---------- olib ketish (stolsiz): to'langan buyurtma ham shu yo'l bilan yopiladi ----------
    async def test_paid_takeaway_order_is_completed_by_release(self):
        st, p1, p2, day = await self.seed_kitchen()
        o, items, tickets = await self.open_and_send(self.cashier, "REL-TAKE", None, [(self.shashlik, "2")])
        self.assertEqual(o["occupancy_status"], "NOT_APPLICABLE")
        o = await self.pay(o["id"], o["version"], "50000")
        self.assertEqual(o["status"], "OPEN")                                            # oshxona tugamagan — ochiq turadi
        r = await self.do_release(self.cashier, o["id"], o["version"])
        self.assertEqual((r["status"], r["kitchen_status"], r["occupancy_status"], r["place_status"]), ("CLOSED", "COMPLETED", "NOT_APPLICABLE", None))
        self.assertEqual(r["auto_served"], [{"item_id": items[self.shashlik]["id"], "quantity": "2.000"}])
        self.assertEqual((await self.availability(day["id"], self.shashlik))["consumed"], "2.000")

    # ---------- bo'sh buyurtma: mijoz buyurtma bermay ketdi — o'zgarmagan ----------
    async def test_empty_unpaid_order_is_still_cancelled_on_release(self):
        from apps.kitchen.v2.routes_orders import open_order
        from apps.kitchen.v2.schemas import OrderOpenIn

        st, p1, p2, day = await self.seed_kitchen()
        o = body(await self.call(open_order, self.waiter, OrderOpenIn(external_id="REL-EMPTY", place_id=p1["id"], guests=1), FakeRequest()))
        r = await self.do_release(self.waiter, o["id"], o["version"])
        self.assertEqual((r["status"], r["financial_status"], r["place_status"], r["auto_served"]), ("CLOSED", "CANCELLED", "FREE", []))

    # ---------- admin panel: «Joyni bo'shatish» ----------
    async def test_admin_panel_release_says_how_many_dishes_it_closed(self):
        from urllib.parse import parse_qs, urlsplit

        from apps.retail_admin.kitchen_v2_pages import order_release

        from apps.user.models import User, UserType

        st, p1, p2, day = await self.seed_kitchen()
        async with self.tenancy.tenant_session(self.tid) as s:
            admin = User(username="admin", email="a@k.uz", password="x", user_type=UserType.ADMIN, company_id=self.tid)
            s.add(admin)
            await s.commit()
        o, items, tickets = await self.open_and_send(self.waiter, "REL-ADM", p1["id"], [(self.shashlik, "1"), (self.suv, "1")])
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await order_release(o["id"], session=s, user=admin)
        q = parse_qs(urlsplit(resp.headers["location"]).query)
        self.assertIn("UNFINISHED_ITEMS", q["err"][0])                                   # to'lanmagan — avvalgidek rad
        await self.pay(o["id"], o["version"], "30000")
        async with self.tenancy.tenant_session(self.tid) as s:
            resp = await order_release(o["id"], session=s, user=admin)
        q = parse_qs(urlsplit(resp.headers["location"]).query)
        self.assertNotIn("err", q)
        self.assertIn("Buyurtma yakunlandi", q["msg"][0])
        self.assertIn("2 ta taom «berildi» deb yopildi", q["msg"][0])


for _name in [n for n in dir(base.KitchenV2OrdersTests) if n.startswith("test_")]:
    setattr(KitchenReleaseAutocompleteTests, _name, None)   # ota klass testlari bu faylda qayta yurmaydi
