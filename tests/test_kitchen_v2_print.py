"""Kitchen v2 — 5-bosqich: print agent (pairing, token, printerlar, yo'nalish, job lease/begin/result/resolve/copies) — real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_kitchen_v2_print.py' -v
"""
import json
import os
import unittest
import uuid
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


class FakeRequest:
    def __init__(self, method="POST", path="/k", key=None, headers=None):
        self.method = method
        self.headers = {"Idempotency-Key": key or str(uuid.uuid4()), **(headers or {})}
        self.url = SimpleNamespace(path=path, scheme="https", netloc="t", query="")
        self.state = SimpleNamespace()


def body(resp):
    return json.loads(resp.body)


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class KitchenV2PrintTests(unittest.IsolatedAsyncioTestCase):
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
        self.tid = (await tenancy.create_tenant("Kitchen V2 print", db_url=await self.new_db("tenant"))).id
        from apps.branch.models import Branch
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
            self.cook = User(username="cook", email="c@k.uz", password="x", user_type=UserType.COOK, company_id=self.tid, branch_id=b.id)
            self.waiter = User(username="waiter", email="w@k.uz", password="x", first_name="Javohir", user_type=UserType.WAITER, company_id=self.tid, branch_id=b.id)
            suv = Product(name="Suv", external_id="SUV")
            s.add_all([self.owner, self.manager, self.cashier, self.cook, self.waiter, suv])
            await s.flush()
            s.add(Price(product_id=suv.id, price=Decimal("5000"), company_id=self.tid, branch_id=None))
            await s.commit()
            self.suv = suv.id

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

    async def agent_call(self, fn, token, *args, **kw):
        """Agent endpointi: `X-Print-Agent-Token` bilan autentifikatsiya, keyin chaqiruv."""
        from apps.kitchen.v2.routes_print import agent_auth
        async with self.tenancy.tenant_session(self.tid) as s:
            agent = await agent_auth(FakeRequest(headers={"X-Print-Agent-Token": token, **kw.pop("headers", {})}), session=s)
            return await fn(*args, session=s, agent=agent, **kw)

    async def test_print_agent_flow(self):
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.routes_orders import open_order, prebill, send_items
        from apps.kitchen.v2.routes_places import create_hall, create_place
        from apps.kitchen.v2.routes_print import (agent_auth, begin_job, claim_jobs, copy_job, create_pairing_code, create_printer,
                                                  get_job, get_station_routing, heartbeat, job_document, job_result, lease_renew,
                                                  list_agents, list_jobs, pair_agent, patch_printer, put_branch_routing,
                                                  put_station_routing, resolve_job, revoke_agent)
        from apps.kitchen.v2.routes_stations import create_station, put_product_settings
        from apps.kitchen.v2.schemas import (AgentPairIn, AgentRevokeIn, BeginIn, ClaimIn, CopyIn, HallIn, HeartbeatIn,
                                             HeartbeatPrinterIn, LeaseIn, OrderItemsIn, OrderLineIn, OrderOpenIn, PairingCodeIn,
                                             PlaceIn, PrinterIn, PrinterPatch, ProductSettingPut, ResolveIn, ResultIn, RoutingPut,
                                             StationIn, VersionIn)

        K, W, M = self.cashier, self.waiter, self.manager
        st = body(await self.call(create_station, self.owner, StationIn(branch_id=self.b1, name="Grill"), FakeRequest()))
        await self.call(put_product_settings, M, self.suv, ProductSettingPut(expected_version=0, station_id=st["id"], availability_mode="ON_DEMAND"), FakeRequest())
        hall = body(await self.call(create_hall, M, HallIn(name="Zal"), FakeRequest()))
        p1 = body(await self.call(create_place, M, PlaceIn(hall_id=hall["id"], name="So'ri 3", place_type="SUPA"), FakeRequest(), branch_id=None))

        # --- E59/E60: pairing ---
        with self.assertRaises(V2Error) as ctx:
            await self.call(create_pairing_code, self.cook, PairingCodeIn(device_name="x"), FakeRequest())
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")
        pc = body(await self.call(create_pairing_code, K, PairingCodeIn(device_name="Asosiy kassa Windows"), FakeRequest()))
        self.assertTrue(pc["pairing_code"].isdigit() and len(pc["pairing_code"]) == 8 and pc["pairing_id"].startswith("pair-"))
        async with self.tenancy.tenant_session(self.tid) as s:
            with self.assertRaises(V2Error) as ctx:
                await pair_agent(AgentPairIn(pairing_code="00000000" if pc["pairing_code"] != "00000000" else "00000001", device_id="win-1"), session=s)
            self.assertEqual((ctx.exception.status, ctx.exception.code), (404, "PAIRING_CODE_INVALID"))
            ag = await pair_agent(AgentPairIn(pairing_code=pc["pairing_code"], device_id="win-1"), session=s)
            self.assertEqual(ag["branch_id"], self.b1)
            self.assertTrue(ag["agent_token"].startswith("pa_"))
            with self.assertRaises(V2Error) as ctx:   # boshqa qurilma — kod ishlatilgan
                await pair_agent(AgentPairIn(pairing_code=pc["pairing_code"], device_id="win-2"), session=s)
            self.assertEqual(ctx.exception.code, "PAIRING_CODE_USED")
            again = await pair_agent(AgentPairIn(pairing_code=pc["pairing_code"], device_id="win-1"), session=s)   # o'sha qurilma qayta — token rotatsiya
            self.assertEqual(again["agent_id"], ag["agent_id"])
            token = again["agent_token"]
            with self.assertRaises(V2Error) as ctx:   # eski token endi yaroqsiz
                await agent_auth(FakeRequest(headers={"X-Print-Agent-Token": ag["agent_token"]}), session=s)
            self.assertEqual((ctx.exception.status, ctx.exception.code), (401, "AGENT_TOKEN_INVALID"))
        aid = ag["agent_id"]

        # --- E63/E65/E66/E67/E68 ---
        hb = await self.agent_call(heartbeat, token, aid, HeartbeatIn(device_id="win-1", printers=[]))
        self.assertEqual(hb["next_poll_after_ms"], 2000)
        with self.assertRaises(V2Error) as ctx:
            await self.agent_call(heartbeat, token, aid, HeartbeatIn(device_id="win-9", printers=[]))
        self.assertEqual(ctx.exception.code, "DEVICE_MISMATCH")
        with self.assertRaises(ValueError):   # NETWORK → address+port shart (sxema)
            PrinterIn(agent_id=aid, name="Grill printer", connection_kind="NETWORK", address="192.168.1.50")
        with self.assertRaises(V2Error) as ctx:
            await self.call(create_printer, W, PrinterIn(agent_id=aid, name="x", connection_kind="WINDOWS_QUEUE", queue_name="Q"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")
        pr = body(await self.call(create_printer, K, PrinterIn(agent_id=aid, name="Grill printer", connection_kind="NETWORK", address="192.168.1.50", port=9100), FakeRequest(), branch_id=None))
        self.assertEqual((pr["branch_id"], pr["agent_id"], pr["is_active"], pr["version"], pr["paper_width_mm"]), (self.b1, aid, True, 1, 80))
        await self.agent_call(heartbeat, token, aid, HeartbeatIn(device_id="win-1", printers=[HeartbeatPrinterIn(printer_id=pr["id"], status="ONLINE")]))
        agents = await self.call(list_agents, K, branch_id=None, cursor=None, limit=50)
        self.assertEqual(agents.items[0]["printer_status"][str(pr["id"])]["status"], "ONLINE")
        with self.assertRaises(V2Error) as ctx:
            await self.call(put_station_routing, K, st["id"], RoutingPut(expected_version=0, enabled=True, printer_id=None), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "PRINTER_REQUIRED")
        rt = body(await self.call(put_station_routing, K, st["id"], RoutingPut(expected_version=0, enabled=True, printer_id=pr["id"], copies=1), FakeRequest(), branch_id=None))
        self.assertEqual((rt["station_id"], rt["enabled"], rt["printer_id"], rt["version"]), (st["id"], True, pr["id"], 1))
        self.assertEqual((await self.call(get_station_routing, W, st["id"], branch_id=None))["enabled"], True)

        # --- Taom yuborish → KITCHEN_TICKET job ---
        o = body(await self.call(open_order, W, OrderOpenIn(external_id="ORD-P1", place_id=p1["id"]), FakeRequest()))
        r = body(await self.call(send_items, W, o["id"], OrderItemsIn(expected_version=1, items=[OrderLineIn(client_line_id="a", product_id=self.suv, quantity="2", note="Muzsiz")]), FakeRequest(), branch_id=None))
        ticket = r["tickets"][0]
        jobs = await self.call(list_jobs, K, branch_id=None, status=None, order_id=o["id"], printer_id=None, document_type=None, cursor=None, limit=50)
        self.assertEqual(len(jobs.items), 1)
        job = jobs.items[0]
        self.assertEqual((job["document_type"], job["source_id"], job["status"], job["attempt"], job["printer_id"]), ("KITCHEN_TICKET", ticket["id"], "PENDING", 0, pr["id"]))
        self.assertEqual(len((await self.call(list_jobs, W, branch_id=None, status="PENDING", order_id=None, printer_id=None, document_type=None, cursor=None, limit=50)).items), 1)
        with self.assertRaises(V2Error) as ctx:
            await self.call(list_jobs, self.cook, branch_id=None, status=None, order_id=None, printer_id=None, document_type=None, cursor=None, limit=50)
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")

        # --- E71/E72/E73/E74/E75 ---
        cl = await self.agent_call(claim_jobs, token, aid, ClaimIn(printer_id=pr["id"], max_jobs=5))
        self.assertEqual(len(cl["jobs"]), 1)
        lj = cl["jobs"][0]
        self.assertEqual((lj["status"], lj["attempt"], lj["document_url"]), ("LEASED", 1, f"/api/v1/kitchen/v2/print/jobs/{job['id']}/document"))
        self.assertEqual((await self.agent_call(claim_jobs, token, aid, ClaimIn(printer_id=pr["id"])))["jobs"], [])
        with self.assertRaises(V2Error) as ctx:
            await self.agent_call(job_document, token, job["id"], FakeRequest(headers={"X-Print-Lease": "lease_wrong"}))
        self.assertEqual(ctx.exception.code, "LEASE_LOST")
        doc = await self.agent_call(job_document, token, job["id"], FakeRequest(headers={"X-Print-Lease": lj["lease_token"]}))
        self.assertEqual((doc["document_type"], doc["station_name"], doc["place_name"], doc["waiter_name"], doc["copy"], doc["paper_width_mm"]),
                         ("KITCHEN_TICKET", "Grill", "So'ri 3", "Javohir", False, 80))
        self.assertEqual(doc["lines"], [{"product_name": "Suv", "quantity": "2.000", "note": "Muzsiz"}])
        self.assertNotIn("unit_price", doc["lines"][0])                                 # ticketda narx yo'q
        rn = await self.agent_call(lease_renew, token, job["id"], LeaseIn(lease_token=lj["lease_token"]))
        self.assertEqual(rn["job_id"], job["id"])
        with self.assertRaises(V2Error) as ctx:
            await self.agent_call(begin_job, token, job["id"], BeginIn(lease_token=lj["lease_token"], document_sha256="0" * 64))
        self.assertEqual(ctx.exception.code, "DOCUMENT_SHA_MISMATCH")
        bg = await self.agent_call(begin_job, token, job["id"], BeginIn(lease_token=lj["lease_token"], document_sha256=lj["document_sha256"]))
        self.assertEqual((bg["status"], bg["attempt"]), ("SENDING", 1))
        self.assertEqual(await self.agent_call(begin_job, token, job["id"], BeginIn(lease_token=lj["lease_token"], document_sha256=lj["document_sha256"])), bg)
        with self.assertRaises(V2Error) as ctx:
            await self.agent_call(job_result, token, job["id"], ResultIn(lease_token=lj["lease_token"], outcome="FAILED", bytes_sent=100))
        self.assertEqual(ctx.exception.code, "RESULT_INVALID")
        rs = await self.agent_call(job_result, token, job["id"], ResultIn(lease_token=lj["lease_token"], outcome="UNKNOWN", bytes_sent=300, error_code="TIMEOUT"))
        self.assertEqual((rs["status"], rs["physically_verified"]), ("UNKNOWN", False))
        self.assertEqual(await self.agent_call(job_result, token, job["id"], ResultIn(lease_token=lj["lease_token"], outcome="UNKNOWN", bytes_sent=300)), rs)   # ACK replay
        with self.assertRaises(V2Error) as ctx:
            await self.agent_call(job_result, token, job["id"], ResultIn(lease_token=lj["lease_token"], outcome="SENT"))
        self.assertEqual(ctx.exception.code, "JOB_STATE_INVALID")
        self.assertEqual((await self.agent_call(claim_jobs, token, aid, ClaimIn(printer_id=pr["id"])))["jobs"], [])   # UNKNOWN avtomatik qayta emas

        # --- E76/E77 ---
        with self.assertRaises(V2Error) as ctx:
            await self.call(resolve_job, W, job["id"], ResolveIn(expected_version=rs["version"], resolution="CONFIRM_PRINTED", reason="x"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")
        with self.assertRaises(V2Error) as ctx:
            await self.call(resolve_job, K, job["id"], ResolveIn(expected_version=1, resolution="CONFIRM_PRINTED", reason="x"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "VERSION_CONFLICT")
        rv = body(await self.call(resolve_job, K, job["id"], ResolveIn(expected_version=rs["version"], resolution="CONFIRM_PRINTED", reason="Grill xodimi tasdiqladi"), FakeRequest(), branch_id=None))
        self.assertEqual((rv["status"], rv["physically_verified"]), ("SENT", True))
        detail = await self.call(get_job, K, job["id"], branch_id=None)
        self.assertEqual((detail["result_outcome"], detail["resolve_reason"]), ("UNKNOWN", "Grill xodimi tasdiqladi"))
        cp = body(await self.call(copy_job, K, job["id"], CopyIn(reason="Chek yo'qolgan"), FakeRequest(), branch_id=None))
        self.assertEqual((cp["copy_of"], cp["status"], cp["document_version"]), (job["id"], "PENDING", job["document_version"]))
        cl = await self.agent_call(claim_jobs, token, aid, ClaimIn(printer_id=pr["id"]))
        self.assertEqual([j["id"] for j in cl["jobs"]], [cp["id"]])
        cdoc = await self.agent_call(job_document, token, cp["id"], FakeRequest(headers={"X-Print-Lease": cl["jobs"][0]["lease_token"]}))
        self.assertTrue(cdoc["copy"])
        fl = await self.agent_call(job_result, token, cp["id"], ResultIn(lease_token=cl["jobs"][0]["lease_token"], outcome="FAILED", error_code="OFFLINE"))
        self.assertEqual((fl["status"], fl["attempt"]), ("PENDING", 1))                 # aniq xato → avtomatik qayta navbat
        with self.assertRaises(V2Error) as ctx:                                          # eski lease bilan kech ACK
            await self.agent_call(job_result, token, cp["id"], ResultIn(lease_token=cl["jobs"][0]["lease_token"], outcome="SENT"))
        self.assertEqual(ctx.exception.code, "LEASE_LOST")
        cl = await self.agent_call(claim_jobs, token, aid, ClaimIn(printer_id=pr["id"]))
        self.assertEqual(cl["jobs"][0]["attempt"], 2)
        ok = await self.agent_call(job_result, token, cp["id"], ResultIn(lease_token=cl["jobs"][0]["lease_token"], outcome="SENT", bytes_sent=1248, transport_receipt="spool-55"))
        self.assertEqual(ok["status"], "SENT")

        # --- Printer nofaol → PENDING joblar BLOCKED; qayta yoqilsa PENDING ---
        r = body(await self.call(send_items, W, o["id"], OrderItemsIn(expected_version=r["order"]["version"], items=[OrderLineIn(client_line_id="b", product_id=self.suv, quantity="1")]), FakeRequest(), branch_id=None))
        pending = (await self.call(list_jobs, K, branch_id=None, status="PENDING", order_id=o["id"], printer_id=None, document_type=None, cursor=None, limit=50)).items
        self.assertEqual(len(pending), 1)
        pp = body(await self.call(patch_printer, K, pr["id"], PrinterPatch(expected_version=1, is_active=False), FakeRequest(), branch_id=None))
        self.assertEqual((pp["is_active"], pp["version"]), (False, 2))
        self.assertEqual((await self.call(get_job, K, pending[0]["id"], branch_id=None))["status"], "BLOCKED")
        self.assertEqual((await self.agent_call(claim_jobs, token, aid, ClaimIn(printer_id=pr["id"])))["jobs"], [])
        with self.assertRaises(V2Error) as ctx:
            await self.call(copy_job, K, job["id"], CopyIn(reason="x"), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "PRINTER_INACTIVE")
        body(await self.call(patch_printer, K, pr["id"], PrinterPatch(expected_version=2, is_active=True), FakeRequest(), branch_id=None))
        self.assertEqual((await self.call(get_job, K, pending[0]["id"], branch_id=None))["status"], "PENDING")

        # --- Filial PREBILL yo'nalishi → prebill job + hujjat jamlari ---
        with self.assertRaises(V2Error) as ctx:
            await self.call(prebill, W, o["id"], VersionIn(expected_version=r["order"]["version"]), FakeRequest(), branch_id=None)
        self.assertEqual(ctx.exception.code, "PRINT_ROUTING_MISSING")
        body(await self.call(put_branch_routing, K, "PREBILL", RoutingPut(expected_version=0, enabled=True, printer_id=pr["id"]), FakeRequest(), branch_id=None))
        pb = body(await self.call(prebill, W, o["id"], VersionIn(expected_version=r["order"]["version"]), FakeRequest(), branch_id=None))
        self.assertEqual((len(pb["jobs"]), pb["jobs"][0]["document_type"], pb["jobs"][0]["source_id"]), (1, "PREBILL", o["id"]))
        cl = await self.agent_call(claim_jobs, token, aid, ClaimIn(printer_id=pr["id"], max_jobs=10))
        pbj = next(j for j in cl["jobs"] if j["document_type"] == "PREBILL")
        pdoc = await self.agent_call(job_document, token, pbj["id"], FakeRequest(headers={"X-Print-Lease": pbj["lease_token"]}))
        self.assertEqual((pdoc["totals"]["total"], pdoc["totals"]["paid"], pdoc["totals"]["debt"], len(pdoc["lines"])), ("15000.00", "0.00", "0.00", 2))
        self.assertEqual((pdoc["lines"][0]["unit_price"], pdoc["lines"][0]["strike_through"]), ("5000.00", False))

        # --- E62: revoke → SENDING UNKNOWN, token yaroqsiz ---
        await self.agent_call(begin_job, token, pbj["id"], BeginIn(lease_token=pbj["lease_token"], document_sha256=pbj["document_sha256"]))
        rvk = body(await self.call(revoke_agent, K, aid, AgentRevokeIn(reason="Kompyuter almashtirildi"), FakeRequest(), branch_id=None))
        self.assertEqual(rvk["status"], "REVOKED")
        self.assertEqual((await self.call(get_job, K, pbj["id"], branch_id=None))["status"], "UNKNOWN")
        with self.assertRaises(V2Error) as ctx:
            await self.agent_call(heartbeat, token, aid, HeartbeatIn(device_id="win-1"))
        self.assertEqual(ctx.exception.code, "AGENT_TOKEN_INVALID")


if __name__ == "__main__":
    unittest.main()
