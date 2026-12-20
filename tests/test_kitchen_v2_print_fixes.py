"""Kitchen v2 chop tuzatishlari (2026-12-16, `BACKEND-PRINTER-SOROVLAR.md` 1–12):

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_kitchen_v2_print_fixes -v

Agent/printer transferi, EXPIRED + pending_jobs + agent_offline, DISMISS, natija xatosi validatsiyasi,
qog'oz kengligi (76 mm + PENDING/BLOCKED qayta yaratish), sotuvda order_id / sale_receipt_job_id,
KITCHEN_CANCEL cheki, renew idempotentligi, qayta pairing, bog'langan sotuvni bekor qilish.
"""
import hashlib
import json
import unittest
import uuid
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy import select

from tests import test_kitchen_v2_change_requests as CR
from tests.test_kitchen_v2_orders import FakeRequest, body


class KitchenPrintFixTests(CR.KitchenChangeRequestTests):
    for _name in [n for n in dir(CR.KitchenChangeRequestTests) if n.startswith("test_")]:
        vars()[_name] = None
    del _name

    async def asyncSetUp(self):
        await super().asyncSetUp()
        for target in ("apps.realtime.bus.get_redis", "apps.kitchen.v2.routes_ws.get_redis"):
            p = patch(target, AsyncMock(return_value=None))
            p.start()
            self.addCleanup(p.stop)

    # ---------- yordamchilar ----------
    async def make_agent(self, device_id="win-2", *, expired=False):
        from apps.kitchen.v2.models import KitchenPrintAgent
        from apps.kitchen.v2.transport import now_utc

        raw = f"pa_test_{uuid.uuid4().hex}"
        async with self.tenancy.tenant_session(self.tid) as s:
            ag = KitchenPrintAgent(branch_id=self.b1, device_id=device_id, device_name=f"PC {device_id}",
                                   token_hash=hashlib.sha256(raw.encode()).hexdigest(),
                                   token_expires_at=now_utc() + (timedelta(days=-1) if expired else timedelta(days=7)),
                                   status="ACTIVE")
            s.add(ag)
            await s.flush()
            aid = ag.id
            await s.commit()
        return aid, raw

    async def make_printer(self, agent_id, *, width=80, active=True):
        from apps.kitchen.v2.models import KitchenPrinter

        async with self.tenancy.tenant_session(self.tid) as s:
            pr = KitchenPrinter(branch_id=self.b1, agent_id=agent_id, name="Printer", connection_kind="NETWORK",
                                address="10.0.0.5", port=9100, paper_width_mm=width, is_active=active)
            s.add(pr)
            await s.flush()
            pid = pr.id
            await s.commit()
        return pid

    @staticmethod
    def _req(token, *, key=None, headers=None):
        req = FakeRequest(key=key)
        req.headers.update({"X-Print-Agent-Token": token, **(headers or {})})
        return req

    async def agent_call(self, fn, token, *args, **kw):
        from apps.kitchen.v2.routes_print import agent_auth

        async with self.tenancy.tenant_session(self.tid) as s:
            ag = await agent_auth(self._req(token), session=s)
            return await fn(*args, session=s, agent=ag, **kw)

    async def agent_request(self, fn, token, *args, key=None, headers=None, **kw):
        from apps.kitchen.v2.routes_print import agent_auth

        req = self._req(token, key=key, headers=headers)
        async with self.tenancy.tenant_session(self.tid) as s:
            ag = await agent_auth(req, session=s)
            return await fn(*args, session=s, agent=ag, request=req, **kw)

    async def pair_new(self, device_id="win-pair"):
        from apps.kitchen.v2.routes_print import create_pairing_code, pair_agent
        from apps.kitchen.v2.schemas import AgentPairIn, PairingCodeIn

        pc = body(await self.call(create_pairing_code, self.cashier, PairingCodeIn(device_name="PC"),
                                  FakeRequest()))
        async with self.tenancy.tenant_session(self.tid) as s:
            return await pair_agent(AgentPairIn(pairing_code=pc["pairing_code"], device_id=device_id), session=s)

    # ---------- 1, 2, 9, 10, 11 ----------
    async def test_agents_renew_pairing_reuse_expired_pending_and_offline_warning(self):
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.routes_orders import prebill
        from apps.kitchen.v2.routes_print import (create_printer, heartbeat, list_agents, renew_agent)
        from apps.kitchen.v2.schemas import AgentRenewIn, HeartbeatIn, OrderLineIn, PrinterIn, VersionIn

        await self.seed_kitchen()
        ag = await self.pair_new("win-1")
        aid, token1 = ag["agent_id"], ag["agent_token"]

        # 10: boshqa kod bilan qayta pairing — eski agent id o'zgarmaydi, yangi agent yaratilmaydi
        before = (await self.call(list_agents, self.cashier, branch_id=None, cursor=None, limit=50)).items
        self.assertEqual([a["id"] for a in before], [aid])
        ag2 = await self.pair_new("win-1")
        self.assertEqual(ag2["agent_id"], aid)
        self.assertNotEqual(ag2["agent_token"], token1)
        after = (await self.call(list_agents, self.cashier, branch_id=None, cursor=None, limit=50)).items
        self.assertEqual([a["id"] for a in after], [aid])
        with self.assertRaises(V2Error) as ctx:
            await self.agent_call(heartbeat, token1, aid, HeartbeatIn(device_id="win-1"))
        self.assertEqual(ctx.exception.code, "AGENT_TOKEN_INVALID")
        token2 = ag2["agent_token"]

        # Printer token2 egasi bilan yaratiladi (76 mm ham qabul qilinadi)
        pr = body(await self.call(create_printer, self.cashier, PrinterIn(
            agent_id=aid, name="XP-76C", connection_kind="NETWORK", address="10.0.0.5", port=9100,
            paper_width_mm=76), FakeRequest(), branch_id=None))
        self.assertEqual(pr["paper_width_mm"], 76)
        self.assertEqual(pr["agent_id"], aid)
        await self.route("PREBILL", pr["id"])

        # 9: renew bir xil device_id + Idempotency-Key bilan 10 daqiqada o'sha tokenni qaytaradi
        key = "renew-key-" + uuid.uuid4().hex
        req = self._req(token2, key=key)
        async with self.tenancy.tenant_session(self.tid) as s:
            from apps.kitchen.v2.routes_print import agent_auth
            agent_row = await agent_auth(req, session=s)
            r1 = await renew_agent(aid, AgentRenewIn(device_id="win-1"), req, session=s, agent=agent_row)
        self.assertEqual(r1["agent_id"], aid)
        token3 = r1["agent_token"]
        self.assertNotEqual(token3, token2)
        # Eski token (grace) va yangi token ikkalasi ishlaydi
        await self.agent_call(heartbeat, token2, aid, HeartbeatIn(device_id="win-1"))
        await self.agent_call(heartbeat, token3, aid, HeartbeatIn(device_id="win-1"))
        # Takror so'rov eski token bilan (javob yo'lda yo'qolgan stsenariy) — AYNAN o'sha yangi token
        r2 = await self.agent_request(renew_agent, token2, aid, AgentRenewIn(device_id="win-1"), key=key)
        self.assertEqual(r2, r1)

        # 2: tokeni muddati tugagan agent EXPIRED + pending_jobs + yaratishda agent_offline
        from apps.kitchen.v2.models import KitchenPrintAgent
        from apps.kitchen.v2.transport import now_utc
        async with self.tenancy.tenant_session(self.tid) as s:
            row = await s.get(KitchenPrintAgent, aid)
            row.token_expires_at = now_utc() - timedelta(seconds=1)
            await s.commit()

        o, r = await self.takeaway("EXP-1", [OrderLineIn(client_line_id="a", product_id=self.suv, quantity="1")])
        pb = body(await self.call(prebill, self.manager, o["id"], VersionIn(expected_version=r["order"]["version"]),
                                  FakeRequest(), branch_id=None))
        self.assertEqual(len(pb["jobs"]), 1)
        self.assertTrue(pb["jobs"][0]["agent_offline"])
        agents = (await self.call(list_agents, self.cashier, branch_id=None, cursor=None, limit=50)).items
        mine = next(a for a in agents if a["id"] == aid)
        self.assertEqual((mine["status"], mine["pending_jobs"]), ("EXPIRED", 1))

    # ---------- 1, 3, 4, 5, 6, 11 ----------
    async def test_transfer_width_dismiss_and_result_error(self):
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.routes_print import (begin_job, claim_jobs, get_job, job_document, job_result,
                                                  list_jobs, patch_printer, put_station_routing, resolve_job)
        from apps.kitchen.v2.schemas import (BeginIn, ClaimIn, OrderLineIn, PrinterPatch, ResolveIn, ResultIn,
                                             RoutingPut)

        st, p1, p2, day = await self.seed_kitchen()
        ag1, token1 = await self.make_agent("old-pc")
        ag2, token2 = await self.make_agent("new-pc")
        pr_id = await self.make_printer(ag1, width=80)
        body(await self.call(put_station_routing, self.cashier, st["id"], RoutingPut(
            expected_version=0, enabled=True, printer_id=pr_id), FakeRequest(), branch_id=None))

        o, r = await self.takeaway("TR-1", [OrderLineIn(client_line_id="a", product_id=self.shashlik, quantity="1")])
        first = (await self.jobs(printer_id=pr_id, document_type="KITCHEN_TICKET"))[0]
        self.assertEqual((first.status, first.document["paper_width_mm"]), ("PENDING", 80))
        self.assertEqual(first.document_sha256, hashlib.sha256(
            json.dumps(first.document, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest())

        # 11: PATCH agent_id — printer id va yo'nalish joyida; PENDING job yangi agentga o'tadi
        pp = body(await self.call(patch_printer, self.cashier, pr_id, PrinterPatch(expected_version=1, agent_id=ag2),
                                  FakeRequest(), branch_id=None))
        self.assertEqual((pp["id"], pp["agent_id"], pp["version"]), (pr_id, ag2, 2))
        # Eski agent claim qila olmaydi, yangi agent oladi
        with self.assertRaises(V2Error) as ctx:
            await self.agent_call(claim_jobs, token1, ag1, ClaimIn(printer_id=pr_id))
        self.assertEqual(ctx.exception.status, 404)
        cl = await self.agent_call(claim_jobs, token2, ag2, ClaimIn(printer_id=pr_id))
        self.assertEqual([j["id"] for j in cl["jobs"]], [first.id])
        lease = cl["jobs"][0]["lease_token"]
        # UNKNOWN qilingach transferda tekshiruv talab qiladigan holatda qoladi
        await self.agent_call(begin_job, token2, first.id, BeginIn(lease_token=lease, document_sha256=first.document_sha256))
        unk = await self.agent_call(job_result, token2, first.id, ResultIn(
            lease_token=lease, outcome="UNKNOWN", bytes_sent=10, error="TIMEOUT\x00"))   # eski `error` maydon ham
        self.assertEqual(unk["status"], "UNKNOWN")
        detail = await self.call(get_job, self.cashier, first.id, branch_id=None)
        self.assertEqual(detail["result_error"], "TIMEOUT")

        pp = body(await self.call(patch_printer, self.cashier, pr_id, PrinterPatch(expected_version=2, agent_id=ag1),
                                  FakeRequest(), branch_id=None))
        self.assertEqual((pp["agent_id"], pp["version"]), (ag1, 3))
        self.assertEqual((await self.call(get_job, self.cashier, first.id, branch_id=None))["status"], "UNKNOWN")

        # 3: DISMISS — majburiy sabab, tarix saqlanadi, chek o'chmaydi. Bo'sh sabab validatsiya xatosi
        with self.assertRaises(ValidationError):
            ResolveIn(expected_version=detail["version"], resolution="DISMISS", reason="   ")
        rv = body(await self.call(resolve_job, self.cashier, first.id, ResolveIn(
            expected_version=detail["version"], resolution="DISMISS", reason="Eski buyurtma, kerak emas"),
            FakeRequest(), branch_id=None))
        self.assertEqual(rv["status"], "DISMISSED")
        d2 = await self.call(get_job, self.cashier, first.id, branch_id=None)
        self.assertEqual((d2["status"], d2["resolve_reason"]), ("DISMISSED", "Eski buyurtma, kerak emas"))
        self.assertEqual(len(await self.jobs(id=first.id)), 1)

        # 5/6: keyingi PENDING job 80 mm da; printer 76 mm ga o'zgarsa hujjat qayta yaratiladi (SHA yangi)
        o2, r2 = await self.takeaway("TR-2", [OrderLineIn(client_line_id="a", product_id=self.shashlik, quantity="1")])
        second = (await self.jobs(printer_id=pr_id, document_type="KITCHEN_TICKET", source_id=second_ticket_id(r2)))[0]
        old_sha = second.document_sha256
        pp = body(await self.call(patch_printer, self.cashier, pr_id, PrinterPatch(expected_version=3, paper_width_mm=76),
                                  FakeRequest(), branch_id=None))
        self.assertEqual(pp["paper_width_mm"], 76)
        async with self.tenancy.tenant_session(self.tid) as s:
            from apps.kitchen.v2.models import KitchenPrintJob
            j2 = await s.get(KitchenPrintJob, second.id)
            self.assertEqual((j2.status, j2.document["paper_width_mm"]), ("PENDING", 76))
            self.assertNotEqual(j2.document_sha256, old_sha)
            want_sha = hashlib.sha256(json.dumps(j2.document, sort_keys=True, separators=(",", ":"),
                                                 ensure_ascii=False).encode()).hexdigest()
            self.assertEqual(j2.document_sha256, want_sha)
            self.assertEqual(j2.document["lines"], second.document["lines"])   # faqat kenglik/SHA yangilandi

        # 4: natija xatosi maydoni qoidalari va VALIDATION javobida field + reason
        with self.assertRaises(ValidationError):
            ResultIn(lease_token="lease_1234", outcome="FAILED", error="x" * 65)
        self.assertEqual(ResultIn(lease_token="lease_1234", outcome="FAILED", error="A\x00B\nC").error, "A B C")
        self.assertEqual(ResultIn(lease_token="lease_1234", outcome="FAILED", error_code="E" * 200).error_code, "E" * 200)

        from apps.base.errors import validation_exception_handler
        req = SimpleNamespace(method="POST", url=SimpleNamespace(path="/api/v1/kitchen/v2/print/jobs/1/result"),
                              state=SimpleNamespace(request_id="req-1"))
        err = RequestValidationError([{"type": "string_too_long", "loc": ("body", "error"),
                                       "msg": "String should have at most 64 characters",
                                       "input": "x" * 65, "ctx": {"max_length": 64}}])
        resp = await validation_exception_handler(req, err)
        data = json.loads(resp.body)
        self.assertEqual(data["error"]["code"], "VALIDATION")
        det = data["error"]["details"]
        self.assertEqual((det["field"], det["reason"]), ("error", "max_length 64"))
        self.assertEqual((data["errors"][0]["field"], data["errors"][0]["reason"]), ("error", "max_length 64"))
        self.assertEqual(det["fields"][0]["field"], "error")

        # BLOCKED holatni ham DISMISS qilsa bo'ladi (printer nofaol)
        pp = body(await self.call(patch_printer, self.cashier, pr_id, PrinterPatch(expected_version=4, is_active=False),
                                  FakeRequest(), branch_id=None))
        self.assertEqual((await self.call(get_job, self.cashier, second.id, branch_id=None))["status"], "BLOCKED")
        dv = await self.call(get_job, self.cashier, second.id, branch_id=None)
        rv = body(await self.call(resolve_job, self.cashier, second.id, ResolveIn(
            expected_version=dv["version"], resolution="DISMISS", reason="Kerak emas"), FakeRequest(), branch_id=None))
        self.assertEqual(rv["status"], "DISMISSED")
        self.assertEqual(len((await self.call(list_jobs, self.cashier, branch_id=None, status="DISMISSED", order_id=None,
                                              printer_id=None, document_type=None, cursor=None, limit=50)).items), 2)

    # ---------- 7, 8, 12 ----------
    async def test_kitchen_cancel_receipt_sale_links_and_cancel_sale(self):
        from apps.kitchen.models import KitchenOrder
        from apps.kitchen.v2.routes_orders import (cancel_item, claim_ticket, get_order, open_order, send_items,
                                                   start_ticket)
        from apps.kitchen.v2.routes_print import put_station_routing
        from apps.kitchen.v2.schemas import (ItemCancelIn, OrderItemsIn, OrderLineIn, OrderOpenIn, QtyLine, RoutingPut,
                                             TicketQtyIn, VersionIn)
        from apps.sale.models import Sale, SaleStatus
        from apps.sale.routes import get_sale, list_sales
        from apps.sale.schemas import Sale1CResponse, SaleResponse
        from apps.sale.services import cancel_sale

        async def sale_call(fn, user, *args, **kw):
            async with self.tenancy.tenant_session(self.tid) as s:
                return await fn(*args, session=s, current_user=user, **kw)

        st, p1, p2, day = await self.seed_kitchen()
        ag, token = await self.make_agent("cancel-pc")
        pr_id = await self.make_printer(ag, width=80)
        body(await self.call(put_station_routing, self.cashier, st["id"], RoutingPut(
            expected_version=0, enabled=True, printer_id=pr_id), FakeRequest(), branch_id=None))
        await self.route("SALE_RECEIPT", pr_id)

        # 8: WAITING va PREPARING dan bekor qilish → bo'lim printeriga KITCHEN_CANCEL (KITCHEN_TICKET yo'nalishi orqali)
        o = body(await self.call(open_order, self.waiter, OrderOpenIn(external_id="K-CAN-1", place_id=p1["id"]),
                                 FakeRequest()))
        r = body(await self.call(send_items, self.waiter, o["id"], OrderItemsIn(
            expected_version=o["version"],
            items=[OrderLineIn(client_line_id="a", product_id=self.shashlik, quantity="2")]),
            FakeRequest(), branch_id=None))
        item = r["tickets"][0]["items"][0]
        body(await self.call(cancel_item, self.waiter, o["id"], item["id"], ItemCancelIn(
            expected_version=r["order"]["version"], quantity="1", from_state="WAITING", disposition="RELEASE",
            reason="Mijoz voz kechdi"), FakeRequest(), branch_id=None))
        cjobs = await self.jobs(printer_id=pr_id, document_type="KITCHEN_CANCEL", source_id=item["id"])
        self.assertEqual(len(cjobs), 1)
        doc = cjobs[0].document
        self.assertEqual((cjobs[0].branch_id, cjobs[0].order_id), (self.b1, o["id"]))
        self.assertEqual((doc["title"], doc["order_id"], doc["place_name"], doc["waiter_name"], doc["station_name"]),
                         ("BEKOR QILINDI", o["id"], "T1", "Bobur", "Grill"))
        self.assertEqual((doc["product_name"], doc["cancelled_quantity"], doc["remaining_quantity"], doc["reason"]),
                         ("Shashlik", "1.000", "1.000", "Mijoz voz kechdi"))
        self.assertTrue(doc["cancelled_at"])
        ln = doc["lines"][0]
        self.assertEqual((ln["product_name"], ln["cancelled_quantity"], ln["remaining_quantity"], ln["reason"]),
                         ("Shashlik", "1.000", "1.000", "Mijoz voz kechdi"))

        cur = await self.call(get_order, self.waiter, o["id"], branch_id=None)
        tid = cur["tickets"][0]["id"]
        t = body(await self.call(claim_ticket, self.cook, tid, VersionIn(
            expected_version=cur["tickets"][0]["version"]), FakeRequest(), branch_id=None))
        t = body(await self.call(start_ticket, self.cook, tid, TicketQtyIn(
            expected_version=t["version"], items=[QtyLine(item_id=item["id"], quantity="1")]),
            FakeRequest(), branch_id=None))
        cur = await self.call(get_order, self.waiter, o["id"], branch_id=None)
        body(await self.call(cancel_item, self.waiter, o["id"], item["id"], ItemCancelIn(
            expected_version=cur["version"], quantity="1", from_state="PREPARING", disposition="WASTE",
            reason="Kuyib ketdi"), FakeRequest(), branch_id=None))
        cjobs = await self.jobs(printer_id=pr_id, document_type="KITCHEN_CANCEL", source_id=item["id"])
        self.assertEqual(len(cjobs), 2)
        d2 = cjobs[1].document
        self.assertEqual((d2["cancelled_quantity"], d2["remaining_quantity"], d2["reason"]),
                         ("1.000", "0.000", "Kuyib ketdi"))
        self.assertNotEqual(cjobs[0].document_version, cjobs[1].document_version)

        # 7: sotuv ro'yxati/tafsilotida order_id va sale_receipt_job_id; 1C javobida chiqmaydi
        o2, _ = await self.takeaway("SALE-LINK-1", [OrderLineIn(client_line_id="a", product_id=self.suv, quantity="1")])
        paid = await self.pay(o2["id"])
        sale_id = paid["sale"]["id"]
        job_id = paid["print_jobs"][0]["id"]
        self.assertEqual(paid["print_jobs"][0]["document_type"], "SALE_RECEIPT")
        sale_obj = await sale_call(get_sale, self.cashier, sale_id)
        sresp = SaleResponse.model_validate(sale_obj, from_attributes=True)
        self.assertEqual((sresp.order_id, sresp.sale_receipt_job_id), (o2["id"], job_id))
        rows = await sale_call(list_sales, self.cashier, branch_id=None, cashbox_id=None, customer_id=None,
                               sale_status=None, synced_to_1c=None, has_debt=None, cashier_id=None, mine=None,
                               date_from=None, date_to=None, skip=0, limit=100)
        row = next(x for x in rows if x.id == sale_id)
        rresp = SaleResponse.model_validate(row, from_attributes=True)
        self.assertEqual((rresp.order_id, rresp.sale_receipt_job_id), (o2["id"], job_id))
        one_c = Sale1CResponse.model_validate(sale_obj, from_attributes=True).model_dump()
        self.assertNotIn("order_id", one_c)
        self.assertNotIn("sale_receipt_job_id", one_c)

        # order_id bo'lmasa (buyurtma uzilgan bo'lsa) sale_receipt_job_id qoladi
        async with self.tenancy.tenant_session(self.tid) as s:
            ko = await s.get(KitchenOrder, o2["id"])
            ko.sale_id = None
            await s.commit()
        sresp2 = SaleResponse.model_validate(await sale_call(get_sale, self.cashier, sale_id), from_attributes=True)
        self.assertEqual((sresp2.order_id, sresp2.sale_receipt_job_id), (None, job_id))
        async with self.tenancy.tenant_session(self.tid) as s:
            ko = await s.get(KitchenOrder, o2["id"])
            ko.sale_id = sale_id
            await s.commit()

        # 12: sotuvni bekor qilish bog'langan oshxona buyurtmasini ham CANCELLED qiladi (hisobotdan chiqadi)
        async with self.tenancy.tenant_session(self.tid) as s:
            sale_row = await s.get(Sale, sale_id)
            snap = await cancel_sale(s, sale_row, cancelled_by="test", reason="Xato kiritildi", company_id=self.tid)
            await s.commit()
        self.assertEqual(snap["status"], SaleStatus.CANCELLED)
        ko = await self.order_row(o2["id"])
        self.assertEqual((ko.financial_status, ko.sale_id), ("CANCELLED", sale_id))
        async with self.tenancy.tenant_session(self.tid) as s:
            sale_row = await s.get(Sale, sale_id)
            snap2 = await cancel_sale(s, sale_row, cancelled_by="test", reason="Takror", company_id=self.tid)
            await s.commit()
        self.assertTrue(snap2["already_cancelled"])
        self.assertEqual((await self.order_row(o2["id"])).financial_status, "CANCELLED")


def second_ticket_id(r):
    return r["tickets"][0]["id"]


if __name__ == "__main__":
    unittest.main()
