"""Companion additions: real PostgreSQL fixtures; never use a production database URL."""
import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy import select

from tests import test_kitchen_v2_change_requests as CR
from tests.test_kitchen_v2_orders import FakeRequest, body


class TicketNoteTests(unittest.TestCase):
    def test_order_and_dish_notes_are_independent_in_all_revisions(self):
        from apps.kitchen.v2.printing import ticket_document

        order = SimpleNamespace(id=1, waiter_name="Ali", note="Birga olib keling")
        ticket = SimpleNamespace(id=2, course=1, document_version=2)
        item = SimpleNamespace(id=3, quantity=Decimal("1"), cancelled_qty=0,
                               product_name="Osh", note="Piyozsiz", product_id=4)
        for note in (None, "", "Birga olib keling"):
            order.note = note
            for added in (None, {3}):
                doc = ticket_document(order, ticket, [item], station_name="Grill", place_name="1",
                                      added_ids=added)
                self.assertEqual(doc["note"], note)
                self.assertEqual(doc["lines"][0]["note"], "Piyozsiz")
                if added:
                    self.assertTrue(doc["update"])
                    self.assertTrue(doc["lines"][0]["added"])


class CompanionReadTests(CR.KitchenChangeRequestTests):
    for _name in [n for n in dir(CR.KitchenChangeRequestTests) if n.startswith("test_")]:
        vars()[_name] = None
    del _name

    async def asyncSetUp(self):
        await super().asyncSetUp()
        # Testda Redis yo'q: production `publish()` xotira shinasiga tushsin, har nashrda 1 s timeout kutmasin
        from unittest.mock import AsyncMock, patch
        for target in ("apps.realtime.bus.get_redis", "apps.kitchen.v2.routes_ws.get_redis"):
            p = patch(target, AsyncMock(return_value=None))
            p.start()
            self.addCleanup(p.stop)

    async def test_note_persists_in_new_and_merged_jobs_without_rewriting_old_job(self):
        from apps.kitchen.v2.routes_orders import open_order, send_items
        from apps.kitchen.v2.routes_print import put_station_routing
        from apps.kitchen.v2.schemas import OrderOpenIn, OrderItemsIn, OrderLineIn, RoutingPut, TicketsIn

        station, place, _, _ = await self.seed_kitchen()
        printer = await self.printer()
        await self.call(put_station_routing, self.cashier, station["id"],
                        RoutingPut(expected_version=0, enabled=True, printer_id=printer), FakeRequest(), branch_id=None)
        await self.settings(tickets=TicketsIn(merge_open_tickets=True))
        order = body(await self.call(open_order, self.waiter,
                                    OrderOpenIn(external_id="NOTED", place_id=place["id"], note="Birga keltiring"), FakeRequest()))
        first = body(await self.call(send_items, self.waiter, order["id"],
                                     OrderItemsIn(expected_version=order["version"], items=[
                                         OrderLineIn(client_line_id="a", product_id=self.shashlik, quantity="1", note="Piyozsiz")]),
                                     FakeRequest(), branch_id=None))
        original = (await self.jobs())[0]
        self.assertEqual(original.document["note"], "Birga keltiring")
        self.assertEqual(original.document["lines"][0]["note"], "Piyozsiz")
        await self.call(send_items, self.waiter, order["id"],
                        OrderItemsIn(expected_version=first["order"]["version"], items=[
                            OrderLineIn(client_line_id="b", product_id=self.shashlik, quantity="1", note="Achchiq emas")]),
                        FakeRequest(), branch_id=None)
        jobs = await self.jobs()
        self.assertEqual(len(jobs), 2)
        self.assertEqual(jobs[0].document, original.document)
        self.assertEqual(jobs[1].document["note"], "Birga keltiring")
        self.assertEqual([ln["note"] for ln in jobs[1].document["lines"]], ["Piyozsiz", "Achchiq emas"])
        self.assertTrue(jobs[1].document["update"])

    async def test_closed_days_history_pagination_scope_and_reopen(self):
        from apps.branch.models import Branch
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.models import KitchenDay
        from apps.kitchen.v2.routes_days import close_day, list_days, reopen_day
        from apps.kitchen.v2.schemas import DayCloseIn, DayReopenIn

        _, _, _, day = await self.seed_kitchen()
        closed = body(await self.call(close_day, self.manager, day["id"],
                                     DayCloseIn(expected_version=day["version"], reason="xato", confirm_write_off=True),
                                     FakeRequest(), branch_id=None))
        async with self.tenancy.tenant_session(self.tid) as s:
            other = Branch(name="Other", company_id=self.tid, external_id="OTHER")
            s.add(other)
            await s.flush()
            other_id = other.id
            s.add_all([KitchenDay(branch_id=self.b1, business_date=date.today() - timedelta(days=1), status="CLOSED"),
                       KitchenDay(branch_id=other_id, business_date=date.today(), status="CLOSED")])
            await s.commit()
        first = await self.call(list_days, self.manager, branch_id=None, status="CLOSED", cursor=None, limit=1)
        second = await self.call(list_days, self.manager, branch_id=None, status="CLOSED", cursor=first.next_cursor, limit=1)
        self.assertEqual(len(first.items) + len(second.items), 2)
        self.assertTrue(all(d["branch_id"] == self.b1 for d in first.items + second.items))
        found = next(d for d in first.items + second.items if d["id"] == day["id"])
        self.assertEqual(found["version"], closed["version"])
        self.assertIn("reopen_count", found)
        reopened = body(await self.call(reopen_day, self.manager, found["id"],
                                       DayReopenIn(expected_version=found["version"], reason="Qayta ochish"),
                                       FakeRequest(), branch_id=None))
        self.assertEqual(reopened["status"], "OPEN")
        with self.assertRaises(V2Error):
            await self.call(list_days, self.manager, branch_id=other_id, status="CLOSED", cursor=None, limit=30)

    async def test_top_products_uses_frozen_sales_and_return_period(self):
        from apps.kitchen.models import KitchenOrder, KitchenOrderItem
        from apps.kitchen.v2.models import KitchenOrderReturn, KitchenOrderItemComponent
        from apps.kitchen.v2.routes_settings import top_products
        from apps.kitchen.v2.schemas import OrderLineIn, RateIn

        await self.seed_kitchen()
        await self.settings(service_charge=RateIn(enabled=True, rate_percent=Decimal("10")))
        o, _ = await self.takeaway("TOP", [OrderLineIn(client_line_id="one", product_id=self.suv, quantity="2")])
        await self.pay(o["id"], print_receipt=False)
        # Unpaid orders do not contribute.
        await self.takeaway("UNPAID", [OrderLineIn(client_line_id="one", product_id=self.suv, quantity="10")])
        today = date.today()
        args = dict(date_from=today, date_to=today, timezone="Asia/Tashkent", branch_id=None, limit=10, sort="quantity")
        report = await self.call(top_products, self.manager, **args)
        self.assertEqual(report["totals"]["sold_amount"], "11000.00")
        self.assertEqual(report["items"][0]["sold_quantity"], "2.000")
        async with self.tenancy.tenant_session(self.tid) as s:
            item = (await s.execute(select(KitchenOrderItem).where(KitchenOrderItem.order_id == o["id"]))).scalar_one()
            # Report reads only main rows even when composition snapshots exist.
            s.add(KitchenOrderItemComponent(order_id=o["id"], item_id=item.id, product_id=self.shashlik,
                                           option_id=1, group_id=1, name="Component", quantity=3, unit_price=100, amount=300,
                                           availability_mode="ON_DEMAND"))
            s.add(KitchenOrderReturn(order_id=o["id"], branch_id=self.b1, sale_return_id=999,
                                     reason="fixture", total_amount=5500, items=[
                                         {"item_id": item.id, "product_id": self.suv, "quantity": "1", "amount": "5500.00"}]))
            await s.commit()
        report = await self.call(top_products, self.manager, **args)
        self.assertEqual(report["total_products"], 1)
        self.assertEqual(report["totals"], {"sold_amount": "11000.00", "returned_amount": "5500.00", "net_amount": "5500.00"})
        async with self.tenancy.tenant_session(self.tid) as s:
            (await s.get(KitchenOrder, o["id"])).paid_at = datetime.now() - timedelta(days=2)
            await s.commit()
        report = await self.call(top_products, self.manager, **args)
        self.assertEqual(report["items"][0]["net_quantity"], "-1.000")
        self.assertEqual(report["totals"]["net_amount"], "-5500.00")

    async def test_top_products_ignores_cancelled_returns(self):
        from apps.kitchen.models import KitchenOrderItem
        from apps.kitchen.v2.models import KitchenOrderReturn
        from apps.kitchen.v2.routes_settings import top_products
        from apps.kitchen.v2.schemas import OrderLineIn
        from apps.sale.models import RETURN_STATUS_CANCELLED, RETURN_STATUS_COMPLETED, SaleReturn

        await self.seed_kitchen()
        o, _ = await self.takeaway("STORNO", [OrderLineIn(client_line_id="one", product_id=self.suv, quantity="4")])
        paid = await self.pay(o["id"], print_receipt=False)
        sale_id = paid["sale"]["id"]
        today = date.today()
        args = dict(date_from=today, date_to=today, timezone="Asia/Tashkent", branch_id=None, limit=10, sort="quantity")
        async with self.tenancy.tenant_session(self.tid) as s:
            item = (await s.execute(select(KitchenOrderItem).where(KitchenOrderItem.order_id == o["id"]))).scalar_one()
            for tag, status, amount in (("OK", RETURN_STATUS_COMPLETED, "5000.00"), ("STORNO", RETURN_STATUS_CANCELLED, "5000.00")):
                sr = SaleReturn(external_id=f"SR-{tag}", sale_id=sale_id, total_amount=Decimal(amount), status=status)
                s.add(sr)
                await s.flush()
                s.add(KitchenOrderReturn(order_id=o["id"], branch_id=self.b1, sale_return_id=sr.id, reason=tag,
                                         total_amount=Decimal(amount), items=[
                                             {"item_id": item.id, "product_id": self.suv, "quantity": "1", "amount": amount}]))
            await s.commit()
        report = await self.call(top_products, self.manager, **args)
        # Faqat COMPLETED qaytarish ayiriladi; storno qilingan qaytarish hisobga tushmaydi
        self.assertEqual(report["totals"]["returned_amount"], "5000.00")
        self.assertEqual(report["totals"]["net_amount"], "15000.00")
        self.assertEqual(report["items"][0]["returned_quantity"], "1.000")

    async def test_plain_ticket_order_and_dish_notes_are_independent(self):
        from apps.kitchen.v2.routes_orders import open_order, send_items
        from apps.kitchen.v2.routes_print import put_station_routing
        from apps.kitchen.v2.schemas import OrderOpenIn, OrderItemsIn, OrderLineIn, RoutingPut

        station, place, _, _ = await self.seed_kitchen()
        printer = await self.printer()
        await self.call(put_station_routing, self.cashier, station["id"],
                        RoutingPut(expected_version=0, enabled=True, printer_id=printer), FakeRequest(), branch_id=None)
        order = body(await self.call(open_order, self.waiter,
                                    OrderOpenIn(external_id="PLAIN-NOTE", place_id=place["id"], note="Stol izohi"), FakeRequest()))
        first = body(await self.call(send_items, self.waiter, order["id"],
                                     OrderItemsIn(expected_version=order["version"], items=[
                                         OrderLineIn(client_line_id="a", product_id=self.shashlik, quantity="1", note="Piyozsiz"),
                                         OrderLineIn(client_line_id="b", product_id=self.shashlik, quantity="2", note="Achchiq")]),
                                     FakeRequest(), branch_id=None))
        self.assertNotIn("merged", first["tickets"][0])
        jobs = await self.jobs(source_id=first["tickets"][0]["id"], document_version=1)
        self.assertEqual(len(jobs), 1)
        doc = jobs[0].document
        self.assertEqual(doc["note"], "Stol izohi")
        self.assertEqual([ln["note"] for ln in doc["lines"]], ["Piyozsiz", "Achchiq"])
        job_id = jobs[0].id

        await self.call(send_items, self.waiter, order["id"],
                        OrderItemsIn(expected_version=first["order"]["version"], items=[
                            OrderLineIn(client_line_id="c", product_id=self.shashlik, quantity="1", note="Piyozsiz emas")]),
                        FakeRequest(), branch_id=None)
        jobs2 = await self.jobs(source_id=first["tickets"][0]["id"], document_version=1)
        self.assertEqual(len(jobs2), 1)
        self.assertEqual(jobs2[0].id, job_id)
        self.assertEqual(jobs2[0].document, doc)          # eski job qayta yozilmaydi
        new_ticket = (await self.jobs(document_version=1))[-1]
        self.assertNotEqual(new_ticket.source_id, first["tickets"][0]["id"])
        self.assertEqual(new_ticket.document["note"], "Stol izohi")
        self.assertEqual([ln["note"] for ln in new_ticket.document["lines"]], ["Piyozsiz emas"])

    async def test_top_products_discount_service_share_and_branch_isolation(self):
        from apps.branch.models import Branch
        from apps.company.models import Company
        from apps.kitchen.models import KitchenOrder, KitchenOrderItem
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.routes_orders import set_discount
        from apps.kitchen.v2.routes_settings import top_products
        from apps.kitchen.v2.schemas import DiscountIn, OrderLineIn, RateIn

        await self.seed_kitchen()
        await self.settings(service_charge=RateIn(enabled=True, rate_percent=Decimal("10")))
        order, sent = await self.takeaway("DISC", [OrderLineIn(client_line_id="one", product_id=self.shashlik, quantity="2")])
        await self.call(set_discount, self.manager, order["id"],
                        DiscountIn(expected_version=sent["order"]["version"], amount="5000", reason="Do'stona"), FakeRequest(),
                        branch_id=None)
        await self.pay(order["id"])
        today = date.today()
        args = dict(date_from=today, date_to=today, timezone="Asia/Tashkent", branch_id=None, limit=10, sort="amount")
        report = await self.call(top_products, self.manager, **args)
        # gross 50 000 − chegirma 5 000 = 45 000; xizmat 10% = 4 500; jami 49 500 (chegirma tushmaydi)
        self.assertEqual((report["totals"]["sold_amount"], report["items"][0]["sold_quantity"]), ("49500.00", "2.000"))

        # Boshqa filial savdosi shu filial hisobotiga qo'shilmaydi (o'z kompaniyasi va begona kompaniya)
        async with self.tenancy.tenant_session(self.tid) as s:
            foreign = Company(name="Foreign company")
            sibling = Branch(name="Sibling branch", company_id=self.tid, external_id="SIB-TOP")
            s.add_all([foreign, sibling])
            await s.flush()
            sibling_id = sibling.id
            other = Branch(name="Foreign branch", company_id=foreign.id, external_id="FR-TOP")
            s.add(other)
            await s.flush()
            foreign_id = other.id
            for ext, bid, cid, qty in (("SIB-ORDER", sibling_id, self.tid, Decimal("3")),
                                       ("FR-ORDER", foreign_id, foreign.id, Decimal("50"))):
                s.add(KitchenOrder(external_id=ext, branch_id=bid, company_id=cid, workflow_version=2,
                                   financial_status="PAID", paid_at=datetime.now(), total_amount=Decimal("999999"),
                                   service_amount=Decimal("0"), version=1))
                await s.flush()
                row = (await s.execute(select(KitchenOrder).where(KitchenOrder.external_id == ext))).scalar_one()
                s.add(KitchenOrderItem(order_id=row.id, product_id=self.suv, product_name="Suv", quantity=qty,
                                       price=Decimal("5000"), amount=qty * Decimal("5000"), settled_qty=qty,
                                       service_amount=Decimal("0"), unit="dona"))
            await s.commit()
        report = await self.call(top_products, self.manager, **args)
        self.assertEqual(report["totals"]["sold_amount"], "49500.00")
        self.assertEqual(report["branch_id"], self.b1)
        sibling_report = await self.call(top_products, self.owner, **{**args, "branch_id": sibling_id})
        self.assertEqual((sibling_report["totals"]["sold_amount"], sibling_report["total_products"]), ("15000.00", 1))
        # Begona kompaniya filiali jim almashtirilmaydi — 404
        with self.assertRaises(V2Error) as ctx:
            await self.call(top_products, self.owner, **{**args, "branch_id": foreign_id})
        self.assertEqual((ctx.exception.status, ctx.exception.code), (404, "NOT_FOUND"))

    async def test_top_products_period_timezone_and_fresh_session_day_discovery(self):
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.routes_days import close_day, list_days
        from apps.kitchen.v2.routes_settings import top_products
        from apps.kitchen.v2.schemas import DayCloseIn

        _, _, _, day = await self.seed_kitchen()
        today = date.today()
        base = dict(date_from=today, date_to=today, timezone="Asia/Tashkent", branch_id=None, limit=10, sort="quantity")
        for overrides, code in (({"timezone": "UTC"}, "TIMEZONE_UNSUPPORTED"),
                                ({"date_from": today, "date_to": today - timedelta(days=1)}, "PERIOD_INVALID"),
                                ({"date_from": today - timedelta(days=400)}, "PERIOD_TOO_LONG")):
            with self.assertRaises(V2Error) as ctx:
                await self.call(top_products, self.manager, **{**base, **overrides})
            self.assertEqual(ctx.exception.code, code)

        closed = body(await self.call(close_day, self.manager, day["id"],
                                     DayCloseIn(expected_version=day["version"], reason="yopish", confirm_write_off=True),
                                     FakeRequest(), branch_id=None))
        # Yangi sessiya (yangi ulanish) — yopilgan kun bazadan topiladi, keshdan emas
        async with self.tenancy.tenant_session(self.tid) as fresh:
            found = await list_days(session=fresh, user=self.manager, branch_id=None, status="CLOSED", cursor=None, limit=30)
        self.assertIn(day["id"], [d["id"] for d in found.items])
        row = next(d for d in found.items if d["id"] == day["id"])
        self.assertEqual((row["status"], row["version"]), ("CLOSED", closed["version"]))

    async def test_top_products_composite_revenue_counted_once(self):
        from apps.kitchen.v2.routes_composition import menu_quote, put_composition
        from apps.kitchen.v2.routes_orders import open_order, send_items
        from apps.kitchen.v2.routes_settings import top_products
        from apps.kitchen.v2.schemas import OrderItemsIn, OrderLineIn, OrderOpenIn, QuoteIn, SelectionIn

        st, place, ids, cfg, put, _day = await self.composite_world()
        c = body(await put(cfg(0)))
        opt = {o["product_id"]: o["id"] for g in c["groups"] for o in g["options"]}
        sel = [SelectionIn(option_id=opt[ids["grechka"]], quantity="1"), SelectionIn(option_id=opt[ids["kotlet"]], quantity="1")]
        quote = await self.call(menu_quote, self.waiter, QuoteIn(product_id=ids["main"], quantity="1", configuration_version=1,
                                                                 selections=sel))
        self.assertEqual((quote["valid"], quote["unit_price"]), (True, "13000.00"))
        order = body(await self.call(open_order, self.waiter, OrderOpenIn(external_id="COMP-TOP", place_id=place["id"]), FakeRequest()))
        body(await self.call(send_items, self.waiter, order["id"],
                             OrderItemsIn(expected_version=order["version"], items=[
                                 OrderLineIn(client_line_id="c1", product_id=ids["main"], quantity="1", selections=sel,
                                             configuration_version=1, expected_unit_price="13000")]),
                             FakeRequest(), branch_id=None))
        await self.pay(order["id"])
        report = await self.call(top_products, self.manager, date_from=date.today(), date_to=date.today(),
                                 timezone="Asia/Tashkent", branch_id=None, limit=10, sort="quantity")
        self.assertEqual(report["total_products"], 1)          # tarkib alohida sotuv emas
        self.assertEqual(report["items"][0]["product_id"], ids["main"])
        self.assertEqual((report["items"][0]["sold_quantity"], report["totals"]["sold_amount"]), ("1.000", "13000.00"))

    async def test_delegation_reads_scope_expiry_revoke_and_no_writes(self):
        import httpx
        import app as app_module
        from apps.branch.models import Branch
        from apps.company.models import Company
        from apps.kitchen.v2.delegation_models import KitchenBotDelegation
        from apps.user.jwt_handler import create_access_token

        await self.seed_kitchen()
        async with self.tenancy.tenant_session(self.tid) as s:
            foreign = Company(name="Foreign company")
            s.add(foreign)
            await s.flush()
            other = Branch(name="Foreign branch", company_id=foreign.id, external_id="FOREIGN")
            s.add(other)
            await s.flush()
            foreign_id, other_id = foreign.id, other.id
            await s.commit()
        kv = "/api/v1/kitchen/v2"
        jwt = create_access_token({"sub": str(self.owner.id), "username": self.owner.username,
                                   "user_type": self.owner.user_type.value, "tid": self.tid})
        owner = {"Authorization": f"Bearer {jwt}"}
        today = date.today().isoformat()
        query = f"date_from={today}&date_to={today}&branch_id={self.b1}"
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app), base_url="https://test.local") as c:
            issued = (await c.post(f"{kv}/bot-delegation", headers=owner, json={})).json()
            bot = {"Authorization": f"Bearer {issued['bot_client_token']}"}
            profile = await c.get(f"{kv}/company-profile?company_id={foreign_id}", headers=bot)
            self.assertEqual(profile.status_code, 200, profile.text)
            self.assertEqual(set(profile.json()), {"id", "name", "logo_url"})
            self.assertEqual(profile.json()["id"], self.tid)  # selector is not part of this endpoint
            report = await c.get(f"{kv}/reports/top-products?{query}", headers=bot)
            self.assertEqual(report.status_code, 200, report.text)
            self.assertEqual(report.json()["branch_id"], self.b1)
            # Repo-wide contract: RequestValidationError is mapped to 400 VALIDATION, not 422
            bad_limit = await c.get(f"{kv}/reports/top-products?{query}&limit=0", headers=bot)
            self.assertEqual(bad_limit.status_code, 400, bad_limit.text)
            self.assertEqual(bad_limit.json()["error"]["code"], "VALIDATION")
            self.assertEqual((await c.get(f"{kv}/reports/top-products?{query}&timezone=UTC", headers=bot)).status_code, 400)
            self.assertEqual((await c.get(f"{kv}/days?branch_id={self.b1}", headers=bot)).status_code, 403)
            denied = await c.get(f"{kv}/reports/top-products?date_from={today}&date_to={today}&branch_id={other_id}", headers=bot)
            self.assertEqual(denied.status_code, 404, denied.text)
            self.assertEqual((await c.get(f"/api/v1/companies/{foreign_id}", headers=bot)).status_code, 403)
            write = await c.post(f"{kv}/orders", headers=bot, json={"external_id": "NO", "branch_id": self.b1})
            self.assertEqual(write.status_code, 403)
            self.assertEqual(write.json()["error"]["code"], "DELEGATION_SCOPE")
            await c.delete(f"{kv}/bot-delegation/{issued['token_id']}", headers=owner)
            self.assertEqual((await c.get(f"{kv}/company-profile", headers=bot)).status_code, 401)
            fresh = (await c.post(f"{kv}/bot-delegation", headers=owner, json={})).json()
            async with self.tenancy.control_session() as s:
                row = (await s.execute(select(KitchenBotDelegation).where(
                    KitchenBotDelegation.token_id == fresh["token_id"]))).scalar_one()
                row.expires_at = datetime.now() - timedelta(seconds=1)
                await s.commit()
            self.assertEqual((await c.get(f"{kv}/reports/top-products?{query}", headers={
                "Authorization": f"Bearer {fresh['bot_client_token']}"})).status_code, 401)
