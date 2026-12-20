"""Kitchen v2 — MX Food o'zgarish so'rovlari (2026-11-21): CR2, CR3, CR4, CR6, CR7, CR10, CR11 (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_kitchen_v2_change_requests.py' -v

Hammasi qo'shimcha: sozlamasi yoqilmagan filialda va yangi maydon yuborilmagan so'rovda xatti-harakat avvalgidek
(oddiy oqimlar `test_kitchen_v2_*` da). CR8 — `test_desktop_updates.py`, CR9 — `test_kitchen_v2_delegation.py`.
"""
import unittest
import uuid
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select

from tests import test_kitchen_v2_orders as M
from tests.test_kitchen_v2_orders import FakeRequest, body


@unittest.skipUnless(M.TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class KitchenChangeRequestTests(M.KitchenV2OrdersTests):
    # Asos klassdan faqat bazani tayyorlash olinadi — uning o'z testlari bu yerda qayta yurmaydi
    for _name in [n for n in dir(M.KitchenV2OrdersTests) if n.startswith("test_")]:
        vars()[_name] = None
    del _name

    # ---------- yordamchilar ----------
    async def settings(self, **blocks):
        from apps.kitchen.v2.routes_settings import get_settings, patch_settings
        from apps.kitchen.v2.schemas import SettingsPatch

        cur = await self.call(get_settings, self.manager, branch_id=None)
        return body(await self.call(patch_settings, self.manager, SettingsPatch(expected_version=cur["version"], **blocks), FakeRequest()))

    async def printer(self):
        """Agent + printer (to'g'ridan-to'g'ri bazaga — juftlash oqimi `test_kitchen_v2_print` da)."""
        from apps.kitchen.v2.models import KitchenPrintAgent, KitchenPrinter
        from apps.kitchen.v2.transport import now_utc

        async with self.tenancy.tenant_session(self.tid) as s:
            ag = KitchenPrintAgent(branch_id=self.b1, device_id="win-1", device_name="Kassa", token_hash=uuid.uuid4().hex,
                                   token_expires_at=now_utc() + timedelta(days=7), status="ACTIVE")
            s.add(ag)
            await s.flush()
            pr = KitchenPrinter(branch_id=self.b1, agent_id=ag.id, name="Printer", connection_kind="NETWORK", paper_width_mm=80, is_active=True)
            s.add(pr)
            await s.commit()
            return pr.id

    async def route(self, doc, printer_id, *, enabled=True):
        from apps.kitchen.v2.routes_print import get_branch_routing, put_branch_routing
        from apps.kitchen.v2.schemas import RoutingPut

        cur = await self.call(get_branch_routing, self.cashier, doc, branch_id=None)
        return body(await self.call(put_branch_routing, self.cashier, doc, RoutingPut(expected_version=cur["version"], enabled=enabled,
                                                                                      printer_id=printer_id), FakeRequest(), branch_id=None))

    async def jobs(self, **where):
        from apps.kitchen.v2.models import KitchenPrintJob

        async with self.tenancy.tenant_session(self.tid) as s:
            q = select(KitchenPrintJob).order_by(KitchenPrintJob.id)
            for k, v in where.items():
                q = q.where(getattr(KitchenPrintJob, k) == v)
            return (await s.execute(q)).scalars().all()

    async def order_row(self, order_id):
        from apps.kitchen.models import KitchenOrder

        async with self.tenancy.tenant_session(self.tid) as s:
            return await s.get(KitchenOrder, order_id)

    async def takeaway(self, ext, lines, *, user=None):
        """Kassir stolsiz buyurtma ochadi va taom yuboradi → (buyurtma, javob)."""
        from apps.kitchen.v2.routes_orders import open_order, send_items
        from apps.kitchen.v2.schemas import OrderItemsIn, OrderOpenIn

        u = user or self.cashier
        o = body(await self.call(open_order, u, OrderOpenIn(external_id=ext), FakeRequest()))
        r = body(await self.call(send_items, u, o["id"], OrderItemsIn(expected_version=o["version"], items=lines), FakeRequest(), branch_id=None))
        return o, r

    async def pay(self, order_id, *, user=None, print_receipt=None, key=None, version=None, amount=None):
        from apps.kitchen.v2.routes_orders import get_order, settle
        from apps.kitchen.v2.schemas import SettleIn, SettlePaymentIn

        u = user or self.cashier
        if version is None:
            o = await self.call(get_order, u, order_id, branch_id=None)
            version, amount = o["version"], o["total_amount"]
        extra = {} if print_receipt is None else {"print_receipt": print_receipt}
        out = body(await self.call(settle, u, order_id, SettleIn(expected_version=version, payments=[
            SettlePaymentIn(payment_type="CASH", amount=amount)], **extra), FakeRequest(key=key), branch_id=None))
        out["_sent"] = (version, amount)
        return out

    # ---------- CR2 + CR4 + CR7 ----------
    async def test_receipt_choice_recovery_and_bill_document(self):
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.routes_orders import sale_receipt_job
        from apps.kitchen.v2.schemas import OrderLineIn, RateIn, ReceiptJobIn
        from apps.product.models import Product

        await self.seed_kitchen()
        async with self.tenancy.tenant_session(self.tid) as s:
            (await s.get(Product, self.shashlik)).unit = "porsiya"
            await s.commit()
        await self.settings(service_charge=RateIn(enabled=True, rate_percent=Decimal("10")))
        pr = await self.printer()
        await self.route("SALE_RECEIPT", pr)

        # CR4: print_receipt=false — sotuv odatdagidek, chek ishi yo'q
        o1, _ = await self.takeaway("T-1", [OrderLineIn(client_line_id="a", product_id=self.shashlik, quantity="2")])
        k = str(uuid.uuid4())
        paid = await self.pay(o1["id"], print_receipt=False, key=k)
        sale1 = paid["sale"]["id"]
        self.assertEqual((paid["print_jobs"], paid["order"]["financial_status"], paid["sale"]["total_amount"]), ([], "PAID", "55000.00"))
        self.assertEqual(await self.jobs(source_id=sale1, document_type="SALE_RECEIPT"), [])
        replay = await self.pay(o1["id"], print_receipt=False, key=k, version=paid["_sent"][0], amount=paid["_sent"][1])   # replay
        self.assertEqual((replay["sale"]["id"], replay["print_jobs"]), (sale1, []))
        self.assertEqual(await self.jobs(source_id=sale1, document_type="SALE_RECEIPT"), [])

        # CR2: keyin chek — saqlangan snapshot'dan, bir marta
        with self.assertRaises(V2Error) as ctx:
            await self.call(sale_receipt_job, self.waiter, sale1, ReceiptJobIn(reason="x"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")
        k2 = str(uuid.uuid4())
        j = body(await self.call(sale_receipt_job, self.cashier, sale1, ReceiptJobIn(reason="Chek chiqmay qoldi"), FakeRequest(key=k2), branch_id=None))
        self.assertEqual((j["created"], j["document_type"], j["source_id"], j["status"]), (True, "SALE_RECEIPT", sale1, "PENDING"))
        again = await self.call(sale_receipt_job, self.cashier, sale1, ReceiptJobIn(reason="yana"), FakeRequest(), branch_id=None)
        self.assertEqual((again.status_code, body(again)["id"], body(again)["created"]), (200, j["id"], False))
        self.assertEqual(body(await self.call(sale_receipt_job, self.cashier, sale1, ReceiptJobIn(reason="Chek chiqmay qoldi"),
                                              FakeRequest(key=k2), branch_id=None))["id"], j["id"])
        self.assertEqual(len(await self.jobs(source_id=sale1, document_type="SALE_RECEIPT")), 1)
        doc = (await self.jobs(id=j["id"]))[0].document
        # CR7: qator birligi, muzlagan xizmat foizi, kassir; summa sotuvniki
        self.assertEqual([(ln["product_name"], ln["quantity"], ln["unit"], ln["unit_price"]) for ln in doc["lines"]],
                         [("Shashlik", "2.000", "porsiya", "25000.00")])
        self.assertEqual((doc["service_rate"], doc["service_rate_percent"], doc["totals"]["service"], doc["totals"]["total"]),
                         ("10.00", "10.00", "5000.00", "55000.00"))
        self.assertEqual((doc["self_service"], doc["service_mode"], doc["cashier_name"], doc["title"]), (False, "STANDARD", "cashier", "Chek"))
        row = await self.order_row(o1["id"])
        self.assertEqual((row.financial_status, row.sale_id), ("PAID", sale1))                    # buyurtmaga tegilmadi

        # Odatdagi settle (print_receipt berilmagan) — chek avvalgidek; tiklash yangi job yaratmaydi
        o2, _ = await self.takeaway("T-2", [OrderLineIn(client_line_id="a", product_id=self.suv, quantity="1")])
        paid2 = await self.pay(o2["id"])
        self.assertEqual(len(paid2["print_jobs"]), 1)
        doc2 = (await self.jobs(id=paid2["print_jobs"][0]["id"]))[0].document
        self.assertEqual((doc2["lines"][0]["unit"], doc2["service_rate"]), ("dona", "10.00"))   # birlik saqlanganicha
        r = await self.call(sale_receipt_job, self.cashier, paid2["sale"]["id"], ReceiptJobIn(reason="x"), FakeRequest(), branch_id=None)
        self.assertEqual((r.status_code, body(r)["id"], body(r)["created"]), (200, paid2["print_jobs"][0]["id"], False))

        # Yo'nalish o'chiq — 409, boshqa sotuv — 404; foizsiz buyurtmada 0
        await self.settings(service_charge=RateIn(enabled=False, rate_percent=Decimal("0")))
        o3, _ = await self.takeaway("T-3", [OrderLineIn(client_line_id="a", product_id=self.suv, quantity="1")])
        sale3 = (await self.pay(o3["id"], print_receipt=False))["sale"]["id"]
        await self.route("SALE_RECEIPT", pr, enabled=False)
        with self.assertRaises(V2Error) as ctx:
            await self.call(sale_receipt_job, self.cashier, sale3, ReceiptJobIn(reason="x"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "PRINT_ROUTING_MISSING")
        with self.assertRaises(V2Error) as ctx:
            await self.call(sale_receipt_job, self.cashier, 999999, ReceiptJobIn(reason="x"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "SALE_NOT_FOUND")
        await self.route("SALE_RECEIPT", pr)
        j3 = body(await self.call(sale_receipt_job, self.cashier, sale3, ReceiptJobIn(reason="x"), FakeRequest(), branch_id=None))
        self.assertEqual(((await self.jobs(id=j3["id"]))[0].document["service_rate"], j3["created"]), ("0.00", True))

    # ---------- CR3 ----------
    async def test_station_required_merge_and_fallback_route(self):
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.routes_orders import get_order, open_order, send_items
        from apps.kitchen.v2.routes_print import put_station_routing
        from apps.kitchen.v2.schemas import OrderItemsIn, OrderLineIn, OrderOpenIn, RoutingPut, TicketsIn

        st, p1, p2, day = await self.seed_kitchen()
        W = self.waiter
        pr = await self.printer()
        body(await self.call(put_station_routing, self.cashier, st["id"], RoutingPut(expected_version=0, enabled=True, printer_id=pr),
                             FakeRequest(), branch_id=None))
        o = body(await self.call(open_order, W, OrderOpenIn(external_id="M-1", place_id=p1["id"]), FakeRequest()))

        async def send(lines, **kw):
            cur = await self.call(get_order, W, o["id"], branch_id=None)
            return body(await self.call(send_items, W, o["id"], OrderItemsIn(expected_version=cur["version"], items=lines, **kw),
                                        FakeRequest(), branch_id=None))

        # Standart: bo'limsiz taom ham o'tadi (ticket station_id=null), chop yo'q; har yuborish — yangi ticket
        r = await send([OrderLineIn(client_line_id="s1", product_id=self.suv, quantity="1")])
        self.assertEqual([t["station_id"] for t in r["tickets"]], [None])
        self.assertEqual(await self.jobs(source_id=r["tickets"][0]["id"], document_type="KITCHEN_TICKET"), [])
        a = (await send([OrderLineIn(client_line_id="g1", product_id=self.shashlik, quantity="1")]))["tickets"][0]
        b = (await send([OrderLineIn(client_line_id="g2", product_id=self.shashlik, quantity="1")]))["tickets"][0]
        self.assertNotEqual(a["id"], b["id"])

        # station_required: bo'limsiz taom yuborishda rad (nomi bilan), bo'limlisi o'tadi
        s = await self.settings(tickets=TicketsIn(station_required=True))
        self.assertEqual(s["tickets"], {"station_required": True, "merge_open_tickets": False})
        with self.assertRaises(V2Error) as ctx:
            await send([OrderLineIn(client_line_id="s2", product_id=self.suv, quantity="1"),
                        OrderLineIn(client_line_id="g3", product_id=self.shashlik, quantity="1")])
        self.assertEqual((ctx.exception.code, ctx.exception.details["product_ids"], ctx.exception.details["names"]),
                         ("STATION_REQUIRED", [self.suv], ["Suv"]))
        self.assertEqual((await self.availability(day["id"], self.shashlik))["reserved"], "2.000")   # butun partiya rad

        # merge_open_tickets: shu bo'limning ochiq ticketiga qo'shiladi, qog'oz — yangilangan ticket
        await self.settings(tickets=TicketsIn(station_required=False, merge_open_tickets=True))
        r = await send([OrderLineIn(client_line_id="g4", product_id=self.shashlik, quantity="2")])
        t = r["tickets"][0]
        self.assertEqual((t["id"], t["merged"], t["document_version"]), (b["id"], True, 2))
        self.assertEqual([i["waiting_quantity"] for i in t["items"]], ["1.000", "2.000"])
        doc = (await self.jobs(source_id=b["id"], document_version=2))[0].document
        self.assertEqual((doc["update"], doc["revision"], [(ln["quantity"], ln["added"]) for ln in doc["lines"]]),
                         (True, 2, [("1.000", False), ("2.000", True)]))
        self.assertEqual(len(await self.jobs(source_id=b["id"])), 2)                                # v1 va v2
        r = await send([OrderLineIn(client_line_id="g5", product_id=self.shashlik, quantity="1")], new_course=True)
        self.assertNotIn(r["tickets"][0]["id"], (a["id"], b["id"]))                                 # aniq yangi kurs
        self.assertNotIn("merged", r["tickets"][0])

        # KITCHEN_TICKET filial yo'nalishi — bo'limsiz taom ticketi o'sha printerga chiqadi
        rt = await self.route("KITCHEN_TICKET", pr)
        self.assertEqual((rt["document_type"], rt["printer_id"]), ("KITCHEN_TICKET", pr))
        r = await send([OrderLineIn(client_line_id="s3", product_id=self.suv, quantity="1")])
        tid = r["tickets"][0]["id"]
        self.assertEqual([(j.document_type, j.printer_id) for j in await self.jobs(source_id=tid, document_type="KITCHEN_TICKET")],
                         [("KITCHEN_TICKET", pr)])

    # ---------- CR6 ----------
    async def test_reopen_day_same_date(self):
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.models import KitchenDay, KitchenDayMovement
        from apps.kitchen.v2.routes_core import events
        from apps.kitchen.v2.routes_days import close_day, current_day, open_day, reopen_day
        from apps.kitchen.v2.schemas import DayCloseIn, DayOpenIn, DayReopenIn

        st, p1, p2, day = await self.seed_kitchen()
        M_ = self.manager
        closed = body(await self.call(close_day, M_, day["id"], DayCloseIn(expected_version=day["version"], reason="Kun oxiri",
                                                                         confirm_write_off=True), FakeRequest(), branch_id=None))
        self.assertEqual(closed["status"], "CLOSED")

        async def moves():
            async with self.tenancy.tenant_session(self.tid) as s:
                return (await s.execute(select(func.count()).select_from(KitchenDayMovement).where(KitchenDayMovement.day_id == day["id"]))).scalar()
        before = await moves()
        with self.assertRaises(V2Error) as ctx:
            await self.call(reopen_day, self.waiter, day["id"], DayReopenIn(expected_version=closed["version"], reason="x"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")
        with self.assertRaises(V2Error) as ctx:
            await self.call(reopen_day, M_, day["id"], DayReopenIn(expected_version=closed["version"] - 1, reason="x"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "VERSION_CONFLICT")
        with self.assertRaises(V2Error) as ctx:
            await self.call(reopen_day, M_, 999999, DayReopenIn(expected_version=1, reason="x"), FakeRequest(), branch_id=None)
        self.assertEqual((ctx.exception.status, ctx.exception.code), (404, "DAY_NOT_FOUND"))

        k = str(uuid.uuid4())
        r = body(await self.call(reopen_day, M_, day["id"], DayReopenIn(expected_version=closed["version"], reason="Xato yopildi"),
                                 FakeRequest(key=k), branch_id=None))
        self.assertEqual((r["id"], r["status"], r["version"], r["reopen_count"], r["business_date"]),
                         (day["id"], "OPEN", closed["version"] + 1, 1, date.today().isoformat()))
        replay = body(await self.call(reopen_day, M_, day["id"], DayReopenIn(expected_version=closed["version"], reason="Xato yopildi"),
                                      FakeRequest(key=k), branch_id=None))
        self.assertEqual(replay, r)
        self.assertEqual((await self.call(current_day, M_, branch_id=None))["day"]["id"], day["id"])
        # Balans va tarix o'zgarmagan: hisobdan chiqqani chiqqanicha (WRITE_OFF qaytarilmaydi), yangi movement yo'q
        av = await self.availability(day["id"], self.shashlik)
        self.assertEqual((av["received"], av["written_off"], av["available"]), ("10.000", "10.000", "0.000"))
        self.assertEqual(await moves(), before)
        async with self.tenancy.tenant_session(self.tid) as s:
            d = await s.get(KitchenDay, day["id"])
            self.assertEqual((d.closed_at, d.closed_by, d.close_reason), (None, None, None))
            log = d.reopen_log
        self.assertEqual((len(log), log[0]["reason"], log[0]["close_reason"], log[0]["reopened_by"], log[0]["closed_by"]),
                         (1, "Xato yopildi", "Kun oxiri", M_.id, M_.id))
        ev = await self.call(events, M_, branch_id=None, cursor=None, limit=200)
        self.assertIn("kitchen.day.reopened", {e["type"] for e in ev.items})
        with self.assertRaises(V2Error) as ctx:                                               # ochiq kun
            await self.call(reopen_day, M_, day["id"], DayReopenIn(expected_version=r["version"], reason="x"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "DAY_ALREADY_OPEN")

        # Yana yopiladi; filialda boshqa ochiq kun bo'lsa — rad
        closed2 = body(await self.call(close_day, M_, day["id"], DayCloseIn(expected_version=r["version"], reason="Endi rost",
                                                                          confirm_write_off=True), FakeRequest(), branch_id=None))
        other = body(await self.call(open_day, M_, DayOpenIn(business_date=date.today() - timedelta(days=1)), FakeRequest()))
        with self.assertRaises(V2Error) as ctx:
            await self.call(reopen_day, M_, day["id"], DayReopenIn(expected_version=closed2["version"], reason="x"), FakeRequest(), branch_id=None)
        self.assertEqual((ctx.exception.code, ctx.exception.details["open_day_id"]), ("DAY_ALREADY_OPEN", other["id"]))
        body(await self.call(close_day, M_, other["id"], DayCloseIn(expected_version=other["version"], reason="x", confirm_write_off=True),
                             FakeRequest(), branch_id=None))
        with self.assertRaises(V2Error) as ctx:                                               # o'tgan sana
            await self.call(reopen_day, M_, other["id"], DayReopenIn(expected_version=other["version"] + 1, reason="x"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "DAY_REOPEN_NOT_TODAY")
        async with self.tenancy.tenant_session(self.tid) as s:                                # qoldig'i boshqa kunga o'tgan
            (await s.get(KitchenDay, day["id"])).carried_to_day_id = other["id"]
            await s.commit()
        with self.assertRaises(V2Error) as ctx:
            await self.call(reopen_day, M_, day["id"], DayReopenIn(expected_version=closed2["version"], reason="x"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "DAY_CARRIED_FORWARD")

    # ---------- CR10 ----------
    async def composite_world(self):
        """«Bishteks» (asos narxi yo'q — faqat tarkib): Garnir (majburiy, 1 porsiya: guruch / grechka, 0.5 qadam),
        Kotlet (majburiy, 1–3 dona, FINITE 5 ta), Sous (ixtiyoriy, bepul)."""
        from apps.kitchen.v2.routes_composition import put_composition
        from apps.kitchen.v2.routes_days import current_day, receipt
        from apps.kitchen.v2.routes_stations import put_product_settings
        from apps.kitchen.v2.schemas import (CompositionGroupIn, CompositionOptionIn, CompositionPut, ProductSettingPut,
                                             ReceiptIn)
        from apps.product.models import Price, Product

        st, p1, p2, day = await self.seed_kitchen()
        async with self.tenancy.tenant_session(self.tid) as s:
            main = Product(name="Bishteks", external_id="BSH", unit="porsiya")
            guruch, grechka = Product(name="Guruch", external_id="GR", unit="porsiya"), Product(name="Grechka", external_id="GRE", unit="porsiya")
            kotlet, sous = Product(name="Mol kotleti", external_id="KT", unit="dona"), Product(name="Sous", external_id="SO", unit="porsiya")
            from apps.company.models import Company
            other_co = Company(name="Begona kompaniya")
            s.add(other_co)
            await s.flush()
            foreign = Product(name="Begona", external_id="FR", company_id=other_co.id)
            s.add_all([main, guruch, grechka, kotlet, sous, foreign])
            await s.flush()
            s.add_all([Price(product_id=guruch.id, price=Decimal("8000"), company_id=self.tid),
                       Price(product_id=grechka.id, price=Decimal("7000"), company_id=self.tid),
                       Price(product_id=kotlet.id, price=Decimal("6000"), company_id=self.tid)])
            await s.commit()
            ids = {"main": main.id, "guruch": guruch.id, "grechka": grechka.id, "kotlet": kotlet.id, "sous": sous.id, "foreign": foreign.id}
        await self.call(put_product_settings, self.manager, ids["main"],
                        ProductSettingPut(expected_version=0, station_id=st["id"], qty_step="1.000", availability_mode="ON_DEMAND"), FakeRequest())
        await self.call(put_product_settings, self.manager, ids["kotlet"],
                        ProductSettingPut(expected_version=0, station_id=st["id"], qty_step="1.000", availability_mode="FINITE"), FakeRequest())
        cur = await self.call(current_day, self.manager, branch_id=None)
        await self.call(receipt, self.cook, cur["day"]["id"], ReceiptIn(product_id=ids["kotlet"], quantity="5", reason="Ertalab", expected_version=0),
                        FakeRequest(), branch_id=None)

        def cfg(expected, *, kotlet_price=None, keep=None):
            """`keep` — oldingi javob: guruh / variant id lari saqlanadi (o'zgartirish), yo'q — hammasi yangi."""
            gid = {g["name"]: g["id"] for g in (keep or {}).get("groups", [])}
            oid = {o["product_id"]: o["id"] for g in (keep or {}).get("groups", []) for o in g["options"]}
            o = lambda pid, **kw: CompositionOptionIn(id=oid.get(pid), product_id=pid, **kw)  # noqa: E731
            kotlet_opt = o(ids["kotlet"], qty_step="1", min_qty="1", max_qty="3", default_qty="1",
                           **({"price_mode": "FIXED", "price": kotlet_price} if kotlet_price else {}))
            return CompositionPut(expected_version=expected, base_mode="NONE", groups=[
                CompositionGroupIn(id=gid.get("Garnir"), name="Garnir", required=True, min_qty="1", max_qty="1", options=[
                    o(ids["guruch"], qty_step="0.5", max_qty="1", default_qty="1"), o(ids["grechka"], qty_step="0.5", max_qty="1")]),
                CompositionGroupIn(id=gid.get("Kotlet"), name="Kotlet", required=True, min_qty="1", max_qty="3", options=[kotlet_opt]),
                CompositionGroupIn(id=gid.get("Sous"), name="Sous", options=[o(ids["sous"], price_mode="FIXED", price="0", max_qty="1")]),
            ])
        put = lambda c: self.call(put_composition, self.manager, ids["main"], c, FakeRequest())  # noqa: E731
        return st, p1, ids, cfg, put, day

    async def test_composite_dish(self):
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.models import KitchenOrderItem
        from apps.kitchen.v2.models import KitchenDayMovement, KitchenOrderItemComponent
        from apps.kitchen.v2.routes_catalog import menu
        from apps.kitchen.v2.routes_composition import get_composition, menu_quote, order_quote, put_composition
        from apps.kitchen.v2.routes_orders import cancel_item, get_order, handover, open_order, send_items
        from apps.kitchen.v2.routes_print import put_station_routing
        from apps.kitchen.v2.routes_settings import summary
        from apps.kitchen.v2.schemas import (ItemCancelIn, OrderItemsIn, OrderLineIn, OrderOpenIn, QtyLine, QuoteIn, RoutingPut,
                                             SelectionIn, TicketQtyIn)
        from apps.sale.models import SaleItem

        st, p1, ids, cfg, put, day = await self.composite_world()
        # Konfiguratsiya: huquq, izolyatsiya, tekshiruv
        with self.assertRaises(V2Error) as ctx:
            await self.call(put_composition, self.waiter, ids["main"], cfg(0), FakeRequest())
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")
        with self.assertRaises(V2Error) as ctx:
            await self.call(get_composition, self.manager, ids["main"], branch_id=None)
        self.assertEqual(ctx.exception.code, "COMPOSITION_NOT_FOUND")
        from apps.kitchen.v2.schemas import CompositionGroupIn, CompositionOptionIn, CompositionPut
        with self.assertRaises(V2Error) as ctx:                                      # boshqa kompaniya mahsuloti
            await self.call(put_composition, self.manager, ids["main"], CompositionPut(expected_version=0, base_mode="NONE", groups=[
                CompositionGroupIn(name="X", options=[CompositionOptionIn(product_id=ids["foreign"], price_mode="FIXED", price="1")])]), FakeRequest())
        self.assertEqual((ctx.exception.code, ctx.exception.details["product_ids"]), ("PRODUCT_NOT_FOUND", [ids["foreign"]]))
        with self.assertRaises(V2Error) as ctx:                                      # katalog narxi yo'q (sous CATALOG)
            await self.call(put_composition, self.manager, ids["main"], CompositionPut(expected_version=0, base_mode="NONE", groups=[
                CompositionGroupIn(name="X", options=[CompositionOptionIn(product_id=ids["sous"])])]), FakeRequest())
        self.assertEqual(ctx.exception.code, "COMPOSITION_INVALID")
        c = body(await put(cfg(0)))
        self.assertEqual((c["configuration_version"], c["base_mode"], c["price_from"], [g["name"] for g in c["groups"]]),
                         (1, "NONE", "13000.00", ["Garnir", "Kotlet", "Sous"]))
        opt = {o["product_id"]: o for g in c["groups"] for o in g["options"]}
        G, GR, K, S = opt[ids["guruch"]]["id"], opt[ids["grechka"]]["id"], opt[ids["kotlet"]]["id"], opt[ids["sous"]]["id"]
        self.assertEqual((opt[ids["kotlet"]]["unit"], opt[ids["kotlet"]]["unit_price"], opt[ids["sous"]]["unit_price"]), ("dona", "6000.00", "0.00"))
        with self.assertRaises(V2Error) as ctx:
            await put(cfg(0))
        self.assertEqual(ctx.exception.code, "VERSION_CONFLICT")

        # Menyu: standart — tarkibli taom yo'q (eski klient noto'g'ri sotmasin); include_composite — «boshlang'ich narx»
        plain = await self.call(menu, self.waiter, branch_id=None, category_id=None, station_id=None, search=None, cursor=None, limit=200)
        self.assertNotIn(ids["main"], [i["id"] for i in plain.items])
        self.assertTrue(all(i["price_kind"] == "FIXED" and i["composite"] is None for i in plain.items))
        full = await self.call(menu, self.waiter, branch_id=None, category_id=None, station_id=None, search=None, cursor=None, limit=200,
                               include_composite=True)
        bsh = next(i for i in full.items if i["id"] == ids["main"])
        self.assertEqual((bsh["price"], bsh["price_kind"], bsh["composite"]), ("13000.00", "FROM",
                         {"configuration_version": 1, "base_mode": "NONE", "price_from": "13000.00"}))

        # Quote: yarim porsiya, 3 kotlet, bepul sous; 2 porsiya — sarf ikki baravar; hech narsa yozilmaydi
        async def counts():
            async with self.tenancy.tenant_session(self.tid) as s:
                return ((await s.execute(select(func.count()).select_from(KitchenOrderItem))).scalar(),
                        (await s.execute(select(func.count()).select_from(KitchenDayMovement))).scalar())
        before = await counts()
        sel = [SelectionIn(option_id=G, quantity="0.5"), SelectionIn(option_id=GR, quantity="0.5"), SelectionIn(option_id=K, quantity="3"),
               SelectionIn(option_id=S, quantity="1")]
        q = await self.call(menu_quote, self.waiter, QuoteIn(product_id=ids["main"], quantity="2", configuration_version=1, selections=sel))
        self.assertEqual((q["valid"], q["unit_price"], q["total"], q["base_price"], q["configuration_version"]), (False, "25500.00", "51000.00", "0.00", 1))
        self.assertEqual([(x["name"], x["unit"], x["per_unit_quantity"], x["quantity"], x["amount"], x["total"]) for x in q["components"]],
                         [("Guruch", "porsiya", "0.500", "1.000", "4000.00", "8000.00"), ("Grechka", "porsiya", "0.500", "1.000", "3500.00", "7000.00"),
                          ("Mol kotleti", "dona", "3.000", "6.000", "18000.00", "36000.00"), ("Sous", "porsiya", "1.000", "2.000", "0.00", "0.00")])
        self.assertEqual([e["code"] for e in q["errors"]], ["INSUFFICIENT_AVAILABLE"])           # 6 kotlet kerak, 5 bor
        self.assertEqual(q["availability"], [{"product_id": ids["kotlet"], "needed": "6.000", "available": "5.000", "sufficient": False}])
        self.assertEqual(await counts(), before)
        for bad, code in (([SelectionIn(option_id=G, quantity="1")], "SELECTION_REQUIRED"),
                          ([SelectionIn(option_id=G, quantity="0.3"), SelectionIn(option_id=K, quantity="1")], "QTY_STEP_INVALID"),
                          ([SelectionIn(option_id=G, quantity="1"), SelectionIn(option_id=K, quantity="4")], "SELECTION_OUT_OF_RANGE"),
                          ([SelectionIn(option_id=G, quantity="1"), SelectionIn(option_id=GR, quantity="1"), SelectionIn(option_id=K, quantity="1")],
                           "SELECTION_OUT_OF_RANGE"),
                          ([SelectionIn(option_id=G, quantity="1"), SelectionIn(option_id=K, quantity="1"), SelectionIn(option_id=987654, quantity="1")],
                           "OPTION_INVALID")):
            q = await self.call(menu_quote, self.waiter, QuoteIn(product_id=ids["main"], selections=bad))
            self.assertIn(code, [e["code"] for e in q["errors"]], (bad, q["errors"]))
        with self.assertRaises(V2Error) as ctx:
            await self.call(menu_quote, self.waiter, QuoteIn(product_id=self.shashlik))
        self.assertEqual(ctx.exception.code, "COMPOSITION_NOT_FOUND")

        # Buyurtma: quote majburiy, narx / reviziya o'zgarsa qayta tasdiq; yetishmovchilikda hech narsa yozilmaydi
        pr = await self.printer()
        await self.call(put_station_routing, self.cashier, st["id"], RoutingPut(expected_version=0, enabled=True, printer_id=pr), FakeRequest(), branch_id=None)
        o = body(await self.call(open_order, self.waiter, OrderOpenIn(external_id="B-1", place_id=p1["id"]), FakeRequest()))
        sel2 = [SelectionIn(option_id=GR, quantity="1"), SelectionIn(option_id=K, quantity="1")]
        oq = await self.call(order_quote, self.waiter, o["id"], QuoteIn(product_id=ids["main"], quantity="1", selections=sel2), branch_id=None)
        self.assertEqual((oq["valid"], oq["unit_price"]), (True, "13000.00"))

        async def send(lines):
            cur = await self.call(get_order, self.waiter, o["id"], branch_id=None)
            return body(await self.call(send_items, self.waiter, o["id"], OrderItemsIn(expected_version=cur["version"], items=lines), FakeRequest(), branch_id=None))

        def line(cid, qty, s, *, version=1, price=None):
            return OrderLineIn(client_line_id=cid, product_id=ids["main"], quantity=qty, selections=s, configuration_version=version,
                               expected_unit_price=price)
        for ln, code in ((OrderLineIn(client_line_id="x", product_id=ids["main"], quantity="1", selections=sel), "QUOTE_REQUIRED"),
                         (line("x", "1", sel, price="20000"), "PRICE_CHANGED"),
                         (line("x", "2", sel, price="25500"), "INSUFFICIENT_AVAILABLE"),
                         (line("x", "1", [SelectionIn(option_id=G, quantity="1")], price="8000"), "SELECTION_REQUIRED"),
                         (OrderLineIn(client_line_id="x", product_id=self.shashlik, quantity="1", selections=sel), "SELECTIONS_NOT_ALLOWED")):
            with self.assertRaises(V2Error) as ctx:
                await send([ln, OrderLineIn(client_line_id="sh", product_id=self.shashlik, quantity="1")])
            self.assertEqual(ctx.exception.code, code)
            if code in ("PRICE_CHANGED", "QUOTE_REQUIRED"):
                self.assertEqual(ctx.exception.details["quote"]["unit_price"], "25500.00")
        self.assertEqual(await counts(), before)                                             # atomik: qator ham, rezerv ham yo'q
        r = await send([line("b1", "1", sel, price="25500"), line("b2", "1", sel2, price="13000")])
        self.assertEqual(r["order"]["total_amount"], "38500.00")
        items = r["tickets"][0]["items"]
        self.assertEqual(len(items), 2)                                                      # farqli tarkib — alohida qator
        self.assertEqual([(c["name"], c["quantity"]) for c in items[0]["components"]],
                         [("Guruch", "0.500"), ("Grechka", "0.500"), ("Mol kotleti", "3.000"), ("Sous", "1.000")])
        self.assertNotIn("unit_price", items[0]["components"][0])                          # oshpazga narxsiz
        oi = next(i for i in r["order"]["items"] if i["id"] == items[0]["id"])
        self.assertEqual((oi["composition_version"], oi["base_price"], oi["unit_price"], oi["components"][2]["amount"]), (1, "0.00", "25500.00", "18000.00"))
        av = await self.availability(day["id"], ids["kotlet"])
        self.assertEqual((av["reserved"], av["available"]), ("4.000", "1.000"))                # 3 + 1 kotlet
        doc = (await self.jobs(source_id=r["tickets"][0]["id"]))[0].document
        self.assertEqual([(c["name"], c["quantity"]) for c in doc["lines"][0]["components"]][2], ("Mol kotleti", "3.000"))
        with self.assertRaises(V2Error) as ctx:                                              # o'sha client_line_id, boshqa tarkib
            await send([line("b1", "1", sel2, price="13000")])
        self.assertEqual(ctx.exception.code, "LINE_PAYLOAD_MISMATCH")
        self.assertTrue((await send([line("b1", "1", sel, price="25500")]))["duplicate"])

        # Reviziya o'zgardi — eski reviziya bilan 409 + yangi quote
        c2 = body(await put(cfg(1, kotlet_price="5000", keep=c)))
        self.assertEqual(c2["configuration_version"], 2)
        self.assertEqual({o["id"] for g in c2["groups"] for o in g["options"]}, {G, GR, K, S})          # id lar saqlandi
        with self.assertRaises(V2Error) as ctx:
            await send([line("b3", "1", sel2, price="13000")])
        self.assertEqual((ctx.exception.code, ctx.exception.details["quote"]["unit_price"], ctx.exception.details["quote"]["configuration_version"]),
                         ("CONFIGURATION_CHANGED", "12000.00", 2))
        full = await self.call(get_order, self.waiter, o["id"], branch_id=None)
        self.assertEqual(full["items"][0]["unit_price"], "25500.00")                         # eski snapshot o'zgarmagan

        # Bekor qilish: RESTOCK rad, WASTE — tarkib ham; berish — tarkib CONSUME
        b1, b2 = sorted((i for i in full["items"] if i["product_id"] == ids["main"]), key=lambda i: i["id"])
        from apps.kitchen.v2.routes_orders import claim_ticket, ready_ticket, start_ticket
        from apps.kitchen.v2.schemas import VersionIn
        with self.assertRaises(V2Error) as ctx:
            await self.call(cancel_item, self.waiter, o["id"], b2["id"], ItemCancelIn(expected_version=full["version"], quantity="1",
                            from_state="WAITING", disposition="RESTOCK", reason="x"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "DISPOSITION_INVALID")
        r = body(await self.call(cancel_item, self.waiter, o["id"], b2["id"], ItemCancelIn(expected_version=full["version"], quantity="1",
                                 from_state="WAITING", disposition="RELEASE", reason="Mijoz voz kechdi"), FakeRequest(), branch_id=None))
        av = await self.availability(day["id"], ids["kotlet"])
        self.assertEqual(av["reserved"], "3.000")                                             # b2 ning kotleti bo'shadi
        fresh = await self.call(get_order, self.waiter, o["id"], branch_id=None)
        t_id = fresh["tickets"][0]["id"]
        t = body(await self.call(claim_ticket, self.cook, t_id, VersionIn(expected_version=fresh["tickets"][0]["version"]), FakeRequest(), branch_id=None))
        t = body(await self.call(start_ticket, self.cook, t_id, TicketQtyIn(expected_version=t["version"], items=[QtyLine(item_id=b1["id"], quantity="1")]), FakeRequest(), branch_id=None))
        t = body(await self.call(ready_ticket, self.cook, t_id, TicketQtyIn(expected_version=t["version"], items=[QtyLine(item_id=b1["id"], quantity="1")]), FakeRequest(), branch_id=None))
        cur = await self.call(get_order, self.waiter, o["id"], branch_id=None)
        body(await self.call(handover, self.waiter, o["id"], TicketQtyIn(expected_version=cur["version"], items=[QtyLine(item_id=b1["id"], quantity="1")]), FakeRequest(), branch_id=None))
        av = await self.availability(day["id"], ids["kotlet"])
        self.assertEqual((av["reserved"], av["consumed"], av["available"]), ("0.000", "3.000", "2.000"))
        g = await self.availability(day["id"], ids["guruch"])
        self.assertEqual((g["availability_mode"], g["consumed"]), ("ON_DEMAND", "0.500"))      # ON_DEMAND — tarix yuritiladi

        # To'lov: sotuvga faqat asosiy taom (bitta qator, tarkib narx ichida) — tushum bir marta
        paid = await self.pay(o["id"], user=self.manager)
        self.assertEqual(paid["sale"]["total_amount"], "25500.00")
        async with self.tenancy.tenant_session(self.tid) as s:
            sale_items = (await s.execute(select(SaleItem).where(SaleItem.sale_id == paid["sale"]["id"]))).scalars().all()
            comps = (await s.execute(select(func.count()).select_from(KitchenOrderItemComponent).where(KitchenOrderItemComponent.order_id == o["id"]))).scalar()
        self.assertEqual([(si.product_id, str(si.quantity)) for si in sale_items], [(ids["main"], "1.000")])
        self.assertEqual(comps, 6)                                                           # b1: 4 ta, b2: 2 ta (snapshot qoladi)
        rep = await self.call(summary, self.manager, date_from=date.today(), date_to=date.today(), timezone="Asia/Tashkent", branch_id=None)
        self.assertEqual(rep["sales_total"], "25500.00")
        self.assertEqual(rep["composites"]["dishes"], [{"product_id": ids["main"], "name": "Bishteks", "quantity": "1.000", "gross_amount": "25500.00"}])
        self.assertEqual({c["name"]: c["quantity"] for c in rep["composites"]["components"]},
                         {"Guruch": "0.500", "Grechka": "0.500", "Mol kotleti": "3.000", "Sous": "1.000"})
        bill = (await self.jobs(document_type="SALE_RECEIPT"))
        self.assertEqual(bill, [])                                                           # chek yo'nalishi yo'q — chek yo'q (avvalgidek)

    async def test_composite_stock_comes_from_components_only(self):
        """CR10 aniqlashtirishi: tarkibli taom yig'iladi — porsiya faqat tanlangan tarkiblardan; asosiy taom ledgerga
        tushmaydi va FINITE bo'la olmaydi. 2 Bishteks × (3 kotlet + 0.5 guruch + 0.5 grechka) = 6 kotlet + 1 guruch."""
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.models import KitchenDayBalance, KitchenDayMovement, KitchenProductSetting
        from apps.kitchen.v2.routes_composition import menu_quote
        from apps.kitchen.v2.routes_days import close_preview, receipt
        from apps.kitchen.v2.routes_orders import claim_ticket, get_order, handover, open_order, ready_ticket, send_items, start_ticket
        from apps.kitchen.v2.routes_stations import put_product_settings
        from apps.kitchen.v2.schemas import (OrderItemsIn, OrderLineIn, OrderOpenIn, ProductSettingPut, QtyLine, QuoteIn, ReceiptIn,
                                             SelectionIn, TicketQtyIn, VersionIn)

        st, p1, ids, cfg, put, day = await self.composite_world()
        M_ = self.manager

        async def setting(pid):
            async with self.tenancy.tenant_session(self.tid) as s:
                return (await s.execute(select(KitchenProductSetting).where(KitchenProductSetting.product_id == pid))).scalar_one()

        async def set_mode(pid, mode, station=st["id"]):
            cur = await setting(pid)
            return await self.call(put_product_settings, M_, pid, ProductSettingPut(expected_version=cur.version, station_id=station, qty_step="1.000",
                                                                                    availability_mode=mode), FakeRequest())

        # Guruch ham cheklangan (10 porsiya), kotlet 5 + 5
        await self.call(put_product_settings, M_, ids["guruch"], ProductSettingPut(expected_version=0, station_id=st["id"], qty_step="0.500",
                                                                                availability_mode="FINITE"), FakeRequest())
        await self.call(receipt, self.cook, day["id"], ReceiptIn(product_id=ids["guruch"], quantity="10", reason="Ertalab", expected_version=0),
                        FakeRequest(), branch_id=None)
        kv = (await self.availability(day["id"], ids["kotlet"]))["version"]
        await self.call(receipt, self.cook, day["id"], ReceiptIn(product_id=ids["kotlet"], quantity="5", reason="Qo'shimcha", expected_version=kv),
                        FakeRequest(), branch_id=None)

        # Qoida: asosiy taom FINITE bo'lsa konfiguratsiya yoqilmaydi
        await set_mode(ids["main"], "FINITE")
        with self.assertRaises(V2Error) as ctx:
            await put(cfg(0))
        self.assertEqual(ctx.exception.code, "COMPOSITION_INVALID")
        self.assertIn("COMPOSITE_MAIN_FINITE", [p.get("code") for p in ctx.exception.details["problems"]])
        await set_mode(ids["main"], "ON_DEMAND")
        c = body(await put(cfg(0)))
        opt = {o["product_id"]: o["id"] for g in c["groups"] for o in g["options"]}
        # … va yoqilgandan keyin taom sozlamasini FINITE qilib bo'lmaydi
        with self.assertRaises(V2Error) as ctx:
            await set_mode(ids["main"], "FINITE")
        self.assertEqual((ctx.exception.status, ctx.exception.code), (400, "COMPOSITE_MAIN_FINITE"))
        self.assertEqual((await setting(ids["main"])).availability_mode, "ON_DEMAND")

        sel = [SelectionIn(option_id=opt[ids["guruch"]], quantity="0.5"), SelectionIn(option_id=opt[ids["grechka"]], quantity="0.5"),
               SelectionIn(option_id=opt[ids["kotlet"]], quantity="3")]
        q = await self.call(menu_quote, self.waiter, QuoteIn(product_id=ids["main"], quantity="2", configuration_version=1, selections=sel))
        self.assertEqual((q["valid"], q["unit_price"], q["total"]), (True, "25500.00", "51000.00"))
        self.assertEqual(sorted((a["product_id"], a["needed"]) for a in q["availability"]),
                         sorted([(ids["guruch"], "1.000"), (ids["kotlet"], "6.000")]))          # asosiy taom talab qilinmaydi

        async def ledger(pid):
            async with self.tenancy.tenant_session(self.tid) as s:
                moves = (await s.execute(select(func.count()).select_from(KitchenDayMovement).where(KitchenDayMovement.product_id == pid))).scalar()
                bal = (await s.execute(select(KitchenDayBalance).where(KitchenDayBalance.product_id == pid))).scalar_one_or_none()
            return moves, bal

        # Qoidadan oldin saqlangan holat (asosiy taom FINITE) — sotilmaydi, hech narsa yozilmaydi, qoldiqqa tegilmaydi
        async with self.tenancy.tenant_session(self.tid) as s:
            (await s.execute(select(KitchenProductSetting).where(KitchenProductSetting.product_id == ids["main"]))).scalar_one().availability_mode = "FINITE"
            await s.commit()
        q = await self.call(menu_quote, self.waiter, QuoteIn(product_id=ids["main"], quantity="2", configuration_version=1, selections=sel))
        self.assertEqual((q["valid"], q["errors"][0]["code"]), (False, "COMPOSITE_MAIN_FINITE"))
        o = body(await self.call(open_order, self.waiter, OrderOpenIn(external_id="BS-1", place_id=p1["id"]), FakeRequest()))
        line = OrderLineIn(client_line_id="b", product_id=ids["main"], quantity="2", selections=sel, configuration_version=1,
                           expected_unit_price="25500")
        kotlet_before = await self.availability(day["id"], ids["kotlet"])
        with self.assertRaises(V2Error) as ctx:
            await self.call(send_items, self.waiter, o["id"], OrderItemsIn(expected_version=o["version"], items=[line]), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "COMPOSITE_MAIN_FINITE")
        self.assertEqual(await self.availability(day["id"], ids["kotlet"]), kotlet_before)
        async with self.tenancy.tenant_session(self.tid) as s:
            (await s.execute(select(KitchenProductSetting).where(KitchenProductSetting.product_id == ids["main"]))).scalar_one().availability_mode = "ON_DEMAND"
            await s.commit()

        # Yuborish: 6 kotlet + 1 guruch + 1 grechka rezerv; asosiy taom bo'yicha harakat ham, balans ham yo'q
        k = str(uuid.uuid4())
        r = body(await self.call(send_items, self.waiter, o["id"], OrderItemsIn(expected_version=o["version"], items=[line]), FakeRequest(key=k), branch_id=None))
        kt, gr = await self.availability(day["id"], ids["kotlet"]), await self.availability(day["id"], ids["guruch"])
        self.assertEqual((kt["reserved"], kt["available"], gr["reserved"], gr["available"]), ("6.000", "4.000", "1.000", "9.000"))
        self.assertEqual((await self.availability(day["id"], ids["grechka"]))["reserved"], "1.000")
        self.assertEqual(await ledger(ids["main"]), (0, None))
        async with self.tenancy.tenant_session(self.tid) as s:
            from apps.kitchen.models import KitchenOrderItem
            item = (await s.execute(select(KitchenOrderItem).where(KitchenOrderItem.order_id == o["id"]))).scalar_one()
            self.assertEqual((item.availability_mode, item.unit), ("COMPONENTS", "porsiya"))
        # Retry (o'sha kalit) — qo'shimcha sarf yo'q
        replay = body(await self.call(send_items, self.waiter, o["id"], OrderItemsIn(expected_version=o["version"], items=[line]), FakeRequest(key=k), branch_id=None))
        self.assertEqual(replay, r)
        self.assertEqual((await self.availability(day["id"], ids["kotlet"]))["reserved"], "6.000")
        dup = body(await self.call(send_items, self.waiter, o["id"], OrderItemsIn(expected_version=r["order"]["version"], items=[line]), FakeRequest(), branch_id=None))
        self.assertTrue(dup["duplicate"])                                                     # boshqa kalit, o'sha qator — yangi sarf yo'q
        self.assertEqual((await self.availability(day["id"], ids["guruch"]))["reserved"], "1.000")

        # Berish: CONSUME faqat tarkiblarga
        cur = await self.call(get_order, self.waiter, o["id"], branch_id=None)
        t = cur["tickets"][0]
        iid = cur["items"][0]["id"]
        t = body(await self.call(claim_ticket, self.cook, t["id"], VersionIn(expected_version=t["version"]), FakeRequest(), branch_id=None))
        t = body(await self.call(start_ticket, self.cook, t["id"], TicketQtyIn(expected_version=t["version"], items=[QtyLine(item_id=iid, quantity="2")]), FakeRequest(), branch_id=None))
        t = body(await self.call(ready_ticket, self.cook, t["id"], TicketQtyIn(expected_version=t["version"], items=[QtyLine(item_id=iid, quantity="2")]), FakeRequest(), branch_id=None))
        cur = await self.call(get_order, self.waiter, o["id"], branch_id=None)
        hk = str(uuid.uuid4())
        hb = TicketQtyIn(expected_version=cur["version"], items=[QtyLine(item_id=iid, quantity="2")])
        body(await self.call(handover, self.waiter, o["id"], hb, FakeRequest(key=hk), branch_id=None))
        body(await self.call(handover, self.waiter, o["id"], hb, FakeRequest(key=hk), branch_id=None))          # retry
        kt, gr = await self.availability(day["id"], ids["kotlet"]), await self.availability(day["id"], ids["guruch"])
        self.assertEqual((kt["reserved"], kt["consumed"], kt["available"]), ("0.000", "6.000", "4.000"))
        self.assertEqual((gr["reserved"], gr["consumed"], gr["available"]), ("0.000", "1.000", "9.000"))
        self.assertEqual(await ledger(ids["main"]), (0, None))
        pv = await self.call(close_preview, M_, day["id"], branch_id=None)
        self.assertEqual(pv["blockers"], [])                                                 # asosiy taomdan osilib qolgan rezerv yo'q

    # ---------- CR2 / CR7 aniqlashtirishi ----------
    async def test_recovered_receipt_keeps_historic_unit(self):
        """Birlik qatorga snapshot bo'lib yoziladi: «porsiya» da sotildi → katalog «dona» bo'ldi → keyin yaratilgan chekda
        «porsiya». Birlik ustunidan oldingi qator (NULL) — katalogdagi joriy birlik (fallback)."""
        from apps.kitchen.models import KitchenOrderItem
        from apps.kitchen.v2.routes_orders import get_order, sale_receipt_job
        from apps.kitchen.v2.schemas import OrderLineIn, ReceiptJobIn
        from apps.product.models import Product

        await self.seed_kitchen()
        pr = await self.printer()
        await self.route("SALE_RECEIPT", pr)

        async def set_unit(unit):
            async with self.tenancy.tenant_session(self.tid) as s:
                (await s.get(Product, self.shashlik)).unit = unit
                await s.commit()

        await set_unit("porsiya")
        o1, r1 = await self.takeaway("U-1", [OrderLineIn(client_line_id="a", product_id=self.shashlik, quantity="2")])
        self.assertEqual(r1["order"]["items"][0]["unit"], "porsiya")
        sale1 = (await self.pay(o1["id"], print_receipt=False))["sale"]["id"]
        await set_unit("dona")                                                              # katalog keyin o'zgardi
        j = body(await self.call(sale_receipt_job, self.cashier, sale1, ReceiptJobIn(reason="Chek chiqmay qoldi"), FakeRequest(), branch_id=None))
        doc = (await self.jobs(id=j["id"]))[0].document
        self.assertEqual([(ln["product_name"], ln["unit"]) for ln in doc["lines"]], [("Shashlik", "porsiya")])
        self.assertEqual((await self.call(get_order, self.cashier, o1["id"], branch_id=None))["items"][0]["unit"], "porsiya")

        # Yangi buyurtma — yangi birlik
        o2, r2 = await self.takeaway("U-2", [OrderLineIn(client_line_id="a", product_id=self.shashlik, quantity="1")])
        self.assertEqual(r2["order"]["items"][0]["unit"], "dona")

        # Eski qator (birlik ustunidan oldin, NULL) — katalogdagi joriy birlik
        o3, _ = await self.takeaway("U-3", [OrderLineIn(client_line_id="a", product_id=self.shashlik, quantity="1")])
        sale3 = (await self.pay(o3["id"], print_receipt=False))["sale"]["id"]
        async with self.tenancy.tenant_session(self.tid) as s:
            (await s.execute(select(KitchenOrderItem).where(KitchenOrderItem.order_id == o3["id"]))).scalar_one().unit = None
            await s.commit()
        await set_unit("kg")
        j3 = body(await self.call(sale_receipt_job, self.cashier, sale3, ReceiptJobIn(reason="x"), FakeRequest(), branch_id=None))
        self.assertEqual((await self.jobs(id=j3["id"]))[0].document["lines"][0]["unit"], "kg")
        self.assertIsNone((await self.call(get_order, self.cashier, o3["id"], branch_id=None))["items"][0]["unit"])

    async def test_settle_refused_without_sell_right(self):
        """Kassirning sotish huquqi (`users.can_sell`) o'chirilgan — hisobni yopa olmaydi (403 SALE_NOT_ALLOWED);
        taom kiritish va boshqa ishlar qoladi; huquq qaytsa — odatdagidek."""
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.schemas import OrderLineIn

        await self.seed_kitchen()
        o, _ = await self.takeaway("CS-1", [OrderLineIn(client_line_id="a", product_id=self.suv, quantity="1")])
        self.cashier.can_sell = False
        try:
            with self.assertRaises(V2Error) as ctx:
                await self.pay(o["id"])
            self.assertEqual((ctx.exception.status, ctx.exception.code), (403, "SALE_NOT_ALLOWED"))
            self.assertEqual((await self.order_row(o["id"])).financial_status, "UNPAID")
        finally:
            self.cashier.can_sell = True
        self.assertEqual((await self.pay(o["id"]))["order"]["financial_status"], "PAID")

    # ---------- CR11 ----------
    async def test_self_service_table_sale(self):
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.models import KitchenTicket
        from apps.kitchen.v2.routes_orders import get_order, open_order, queue, release, return_items, send_items
        from apps.kitchen.v2.routes_print import put_station_routing
        from apps.kitchen.v2.routes_settings import summary
        from apps.kitchen.v2.schemas import (OrderItemsIn, OrderLineIn, OrderOpenIn, OrderReturnIn, RateIn, ReleaseIn, ReturnLineIn,
                                             RoutingPut, SelfServiceIn)

        st, p1, p2, day = await self.seed_kitchen()
        K = self.cashier
        pr = await self.printer()
        await self.call(put_station_routing, K, st["id"], RoutingPut(expected_version=0, enabled=True, printer_id=pr), FakeRequest(), branch_id=None)
        await self.route("KITCHEN_TICKET", pr)
        await self.route("SALE_RECEIPT", pr)
        await self.settings(service_charge=RateIn(enabled=True, rate_percent=Decimal("10")))
        ss = lambda ext, **kw: OrderOpenIn(external_id=ext, service_mode="SELF_SERVICE", **kw)  # noqa: E731

        with self.assertRaises(V2Error) as ctx:
            await self.call(open_order, K, ss("S-1", place_id=p1["id"]), FakeRequest())
        self.assertEqual(ctx.exception.code, "SELF_SERVICE_DISABLED")
        s = await self.settings(self_service=SelfServiceIn(enabled=True))
        self.assertEqual(s["self_service"], {"enabled": True, "service_charge": False})
        for user, kw, code in ((self.waiter, {"place_id": p1["id"]}, "PERMISSION_DENIED"), (K, {}, "PLACE_REQUIRED"),
                               (K, {"place_id": p1["id"], "waiter_id": self.waiter.id}, "WAITER_NOT_ALLOWED")):
            with self.assertRaises(V2Error) as ctx:
                await self.call(open_order, user, ss("S-1", **kw), FakeRequest())
            self.assertEqual(ctx.exception.code, code)
        # Oddiy stolli buyurtmaga kassir hali ham yubora olmaydi (U04 cheklovi o'z joyida)
        std = body(await self.call(open_order, self.waiter, OrderOpenIn(external_id="W-1", place_id=p2["id"]), FakeRequest()))
        with self.assertRaises(V2Error) as ctx:
            await self.call(send_items, K, std["id"], OrderItemsIn(expected_version=std["version"], items=[
                OrderLineIn(client_line_id="a", product_id=self.suv, quantity="1")]), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")
        with self.assertRaises(V2Error) as ctx:                                               # band stol
            await self.call(open_order, K, ss("S-1", place_id=p2["id"]), FakeRequest())
        self.assertEqual(ctx.exception.code, "PLACE_OCCUPIED")
        with self.assertRaises(V2Error) as ctx:                                               # oddiy buyurtma o'zlashtirilmaydi
            await self.call(open_order, K, ss("W-1", place_id=p1["id"]), FakeRequest())
        self.assertEqual(ctx.exception.code, "EXTERNAL_ID_TAKEN")

        o = body(await self.call(open_order, K, ss("S-1", place_id=p1["id"], guests=2), FakeRequest()))
        self.assertEqual((o["service_mode"], o["occupancy_status"], o["waiter_id"], o["kitchen_status"]), ("SELF_SERVICE", "OCCUPIED", None, "PENDING"))
        row = await self.order_row(o["id"])
        self.assertEqual((row.service_rate, row.commission_rate), (Decimal("0.00"), Decimal("0.00")))   # xizmat haqi olinmaydi (standart)
        k = str(uuid.uuid4())
        lines = [OrderLineIn(client_line_id="a", product_id=self.shashlik, quantity="1"),
                 OrderLineIn(client_line_id="b", product_id=self.suv, quantity="2")]
        r = body(await self.call(send_items, K, o["id"], OrderItemsIn(expected_version=o["version"], items=lines), FakeRequest(key=k), branch_id=None))
        self.assertEqual((r["tickets"], r["order"]["kitchen_status"], r["order"]["total_amount"], r["order"]["totals"]["service_total"]),
                         ([], "COMPLETED", "35000.00", "0.00"))
        self.assertEqual([(i["handed_quantity"], i["waiting_quantity"]) for i in r["order"]["items"]], [("1.000", "0.000"), ("2.000", "0.000")])
        replay = body(await self.call(send_items, K, o["id"], OrderItemsIn(expected_version=o["version"], items=lines), FakeRequest(key=k), branch_id=None))
        self.assertEqual(replay, r)
        av = await self.availability(day["id"], self.shashlik)
        self.assertEqual((av["reserved"], av["consumed"], av["available"]), ("0.000", "1.000", "9.000"))   # bir marta sarf
        async with self.tenancy.tenant_session(self.tid) as sx:
            self.assertEqual((await sx.execute(select(func.count()).select_from(KitchenTicket).where(KitchenTicket.order_id == o["id"]))).scalar(), 0)
        self.assertEqual(await self.jobs(document_type="KITCHEN_TICKET"), [])                  # oshxona qog'ozi yo'q
        self.assertEqual((await self.call(queue, self.cook, branch_id=None, station_id=None, status="ACTIVE", cursor=None, limit=50)).items, [])

        # To'lovgacha xato kiritilgan taom — kassir hisobdan chiqaradi (yeb bo'lingani avtomatik qoldiqqa qaytmaydi)
        cur = await self.call(get_order, K, o["id"], branch_id=None)
        sv = next(i for i in cur["items"] if i["product_id"] == self.suv)
        rr = body(await self.call(return_items, K, o["id"], OrderReturnIn(expected_version=cur["version"], reason="Xato kiritildi",
                                  items=[ReturnLineIn(item_id=sv["id"], quantity="1", disposition="NO_RESTOCK")]), FakeRequest(), branch_id=None))
        self.assertEqual(rr["order"]["total_amount"], "30000.00")

        paid = await self.pay(o["id"])
        self.assertEqual((paid["sale"]["total_amount"], len(paid["print_jobs"])), ("30000.00", 1))
        doc = (await self.jobs(id=paid["print_jobs"][0]["id"]))[0].document
        self.assertEqual((doc["self_service"], doc["service_mode"], doc["waiter_name"], doc["cashier_name"], doc["place_name"]),
                         (True, "SELF_SERVICE", "", "cashier", "T1"))
        cur = await self.call(get_order, K, o["id"], branch_id=None)
        rel = body(await self.call(release, K, o["id"], ReleaseIn(expected_version=cur["version"], customer_departed=True), FakeRequest(), branch_id=None))
        self.assertEqual((rel["occupancy_status"], rel["status"]), ("RELEASED", "CLOSED"))
        av = await self.availability(day["id"], self.shashlik)
        self.assertEqual(av["consumed"], "1.000")                                              # release ikkinchi marta sarflamaydi

        # Xizmat haqi o'ziga xizmatda ham — faqat egasi yoqsa; yoqilgandan keyin ochilgan hisobga
        await self.settings(self_service=SelfServiceIn(service_charge=True))
        o2 = body(await self.call(open_order, K, ss("S-2", place_id=p1["id"]), FakeRequest()))
        r2 = body(await self.call(send_items, K, o2["id"], OrderItemsIn(expected_version=o2["version"], items=[
            OrderLineIn(client_line_id="a", product_id=self.suv, quantity="2")]), FakeRequest(), branch_id=None))
        self.assertEqual((r2["order"]["totals"]["service_total"], r2["order"]["total_amount"]), ("1000.00", "11000.00"))
        await self.pay(o2["id"])
        rep = await self.call(summary, self.manager, date_from=date.today(), date_to=date.today(), timezone="Asia/Tashkent", branch_id=None)
        modes = {m["service_mode"]: m for m in rep["service_modes"]}
        self.assertEqual((modes["SELF_SERVICE"]["orders"], modes["SELF_SERVICE"]["sales_total"], modes["STANDARD"]["orders"]), (2, "41000.00", 0))
        self.assertEqual(rep["sales_total"], "41000.00")                                     # tushum bir marta
        self.assertEqual(rep["waiter_commission"], "0.00")

        # Hammasi xato kiritilib qaytarildi (to'lovgacha) — hisob 0, stol bo'shaydi (bekor), stol band qolib ketmaydi
        cur = await self.call(get_order, K, o2["id"], branch_id=None)
        body(await self.call(release, K, o2["id"], ReleaseIn(expected_version=cur["version"], customer_departed=True), FakeRequest(), branch_id=None))
        o3 = body(await self.call(open_order, K, ss("S-3", place_id=p1["id"]), FakeRequest()))
        r3 = body(await self.call(send_items, K, o3["id"], OrderItemsIn(expected_version=o3["version"], items=[
            OrderLineIn(client_line_id="a", product_id=self.suv, quantity="1")]), FakeRequest(), branch_id=None))
        it = r3["order"]["items"][0]
        rr = body(await self.call(return_items, K, o3["id"], OrderReturnIn(expected_version=r3["order"]["version"], reason="Xato", items=[
            ReturnLineIn(item_id=it["id"], quantity="1", disposition="NO_RESTOCK")]), FakeRequest(), branch_id=None))
        rel = body(await self.call(release, K, o3["id"], ReleaseIn(expected_version=rr["order"]["version"], customer_departed=True), FakeRequest(), branch_id=None))
        self.assertEqual((rel["financial_status"], rel["occupancy_status"], rel["status"]), ("CANCELLED", "RELEASED", "CLOSED"))
