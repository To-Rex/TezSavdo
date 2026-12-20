"""MCP server (docs/MCP.md) — protokol, kirish, ruxsatlar, jurnal, boshqaruv sahifasi va MX Agent orqali boshqarish.

Bazasiz qism (protokol yordamchilari, log niqobi) doim yuradi; qolgani haqiqiy PostgreSQL bilan, ilova ASGI orqali
(`httpx.ASGITransport` — TenantMiddleware, ApiLog va panel yo'llari bilan birga):

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_mcp_server -v
"""
import json
import logging
import os
import unittest
import uuid
from unittest.mock import patch

from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


class TokenMaskTests(unittest.TestCase):
    """Kalit hech qayerda logga tushmaydi: yashirin manzil, sozlama namunasi, uvicorn access log."""

    def test_api_log_hides_the_token_everywhere(self):
        from apps.api_log import service as api_log

        raw = "mxmcp_live_" + "A1b2_C3-d4" * 4
        self.assertEqual(api_log.redact_path(f"/mcp/k/{raw}"), "/mcp/k/mxmcp_live_***")
        body = json.dumps({"ok": True, "token": raw, "claude_code": f"claude mcp add … --header \"Authorization: Bearer {raw}\"",
                           "secret_url": f"https://x.uz/mcp/k/{raw}"}).encode()
        clipped = api_log.clip_body(body)
        self.assertNotIn(raw, clipped)
        self.assertIn("mxmcp_live_***", clipped)
        self.assertNotIn(raw, api_log.clip_body(f"cut … {raw}".encode(), total=10_000))   # kesilgan tana ham

    def test_uvicorn_access_log_is_masked(self):
        from apps.mcp_server import service

        raw = "mxmcp_live_" + "z" * 43
        record = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d',
                                   ("1.2.3.4:5", "POST", f"/mcp/k/{raw}", "1.1", 200), None)
        service._AccessLogMask().filter(record)
        self.assertNotIn(raw, record.getMessage())
        self.assertIn("/mcp/k/mxmcp_live_***", record.getMessage())

    def test_token_shape(self):
        from apps.mcp_server import service

        raw = service.generate_token()
        self.assertTrue(raw.startswith("mxmcp_live_") and service.looks_like_token(raw))
        self.assertEqual(len(service.hash_token(raw)), 64)
        self.assertFalse(service.looks_like_token("mxmcp_live_short"))
        self.assertFalse(service.looks_like_token("mx1c_" + "a" * 40))
        self.assertEqual(service.prefix_of(raw), raw[:17])


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class McpServerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
                                           "PYTHON_DOTENV_DISABLED": "1", "MCP_PUBLIC_URL": ""})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401
        import app  # noqa: F401

        self.tenancy = tenancy
        default = patch.object(tenancy, "DEFAULT_TENANT_ID", None)
        default.start()
        self.addCleanup(default.stop)
        from apps.mcp_server import service
        service._fails.clear()
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Demo Market", db_url=await self.new_db("a"))).id
        self.other = (await tenancy.create_tenant("Boshqa Market", db_url=await self.new_db("b"))).id
        from apps.product.models import Product
        from apps.user.models import User, UserType

        async with tenancy.tenant_session(self.tid) as s:
            self.adm = User(username="admin", email="a@c.uz", password="x", user_type=UserType.ADMIN, company_id=self.tid)
            s.add_all([self.adm, Product(name="Suv 1L", company_id=self.tid), Product(name="Non", company_id=self.tid)])
            await s.commit()
        async with tenancy.tenant_session(self.other) as s:
            s.add(Product(name="Begona tovar", company_id=self.other))
            await s.commit()
        async with tenancy.control_session() as c:
            self.owner = tenancy.ControlUser(username="torex", password="x", is_owner=True)
            self.sa = tenancy.ControlUser(username="sa2", password="x", is_owner=False)
            c.add_all([self.owner, self.sa])
            await c.commit()
        await tenancy.refresh_tenants(force=True)

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_mcp_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    # ------------------------------------------------------------------ yordamchilar

    def http(self):
        import httpx
        import app as app_module

        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app), base_url="https://market.test")

    async def connect(self, owner=None, mode="READ", company=None, default=None) -> str:
        from apps.mcp_server import service

        owner = owner or self.owner
        async with self.tenancy.control_session() as c:
            _row, raw = await service.create(c, owner.id, owner.username, name="Claude Code", mode=mode, company=company,
                                             default_company=default if default is not None else self.tid)
            await c.commit()
        return raw

    async def set_user(self, cu, **fields):
        async with self.tenancy.control_session() as c:
            row = await c.get(self.tenancy.ControlUser, cu.id)
            for k, v in fields.items():
                setattr(row, k, v)
            await c.commit()

    async def rpc(self, client, raw, method, params=None, mid=1, path=None, headers=None):
        body = {"jsonrpc": "2.0", "id": mid, "method": method}
        if params is not None:
            body["params"] = params
        h = {"Accept": "application/json, text/event-stream", **(headers or {})}
        if path is None:
            h["Authorization"] = f"Bearer {raw}"
        return await client.post(path or "/mcp", json=body, headers=h)

    async def tool(self, client, raw, name, args=None):
        r = await self.rpc(client, raw, "tools/call", {"name": name, "arguments": args or {}})
        self.assertEqual(r.status_code, 200, r.text)
        res = r.json()["result"]
        return res, json.loads(res["content"][0]["text"])

    def sa_cookies(self, cu, tid=None):
        from apps.user.jwt_handler import create_access_token

        token = create_access_token({"sub": str(cu.id), "username": cu.username, "user_type": "SUPERADMIN", "sa": True})
        return {"retail_admin_token": token, "retail_admin_tenant": str(tid or self.tid)}

    # ------------------------------------------------------------------ protokol

    async def test_initialize_negotiation_and_transport_rules(self):
        raw = await self.connect()
        async with self.http() as client:
            r = await self.rpc(client, raw, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                                          "clientInfo": {"name": "claude-code", "version": "2.1"}})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.headers["content-type"], "application/json")
            res = r.json()["result"]
            self.assertEqual((res["protocolVersion"], res["serverInfo"]["name"]), ("2025-06-18", "tezsavdo"))
            self.assertEqual(res["capabilities"], {"tools": {"listChanged": False}})
            self.assertIn("list_companies", res["instructions"])
            self.assertNotIn("mcp-session-id", {k.lower() for k in r.headers})            # holatsiz server
            # eski versiya kelishiladi, noma'lumiga — eng yangisi
            r = await self.rpc(client, raw, "initialize", {"protocolVersion": "2025-03-26"})
            self.assertEqual(r.json()["result"]["protocolVersion"], "2025-03-26")
            r = await self.rpc(client, raw, "initialize", {"protocolVersion": "1999-01-01"})
            self.assertEqual(r.json()["result"]["protocolVersion"], "2025-06-18")
            # bildirishnoma — 202, tanasiz
            r = await client.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"},
                                  headers={"Authorization": f"Bearer {raw}"})
            self.assertEqual((r.status_code, r.content), (202, b""))
            # GET / DELETE — 405 (SSE oqimi va sessiya yo'q)
            self.assertEqual((await client.get("/mcp", headers={"Authorization": f"Bearer {raw}"})).status_code, 405)
            self.assertEqual((await client.delete("/mcp")).status_code, 405)
            # qo'llanmaydigan protokol sarlavhasi — 400
            r = await self.rpc(client, raw, "ping", headers={"MCP-Protocol-Version": "2020-01-01"})
            self.assertEqual(r.status_code, 400)
            r = await self.rpc(client, raw, "ping", headers={"MCP-Protocol-Version": "2025-06-18"})
            self.assertEqual(r.json(), {"jsonrpc": "2.0", "id": 1, "result": {}})
            # JSON-RPC xatolari
            r = await client.post("/mcp", content=b"{not json", headers={"Authorization": f"Bearer {raw}",
                                                                          "Content-Type": "application/json"})
            self.assertEqual((r.status_code, r.json()["error"]["code"]), (400, -32700))
            r = await self.rpc(client, raw, "resources/list")
            self.assertEqual(r.json()["error"]["code"], -32601)
            r = await self.rpc(client, raw, "tools/call", {"name": "drop_everything", "arguments": {}})
            self.assertEqual(r.json()["error"]["code"], -32602)
            r = await client.post("/mcp", json={"id": 3, "method": "ping"}, headers={"Authorization": f"Bearer {raw}"})
            self.assertEqual(r.json()["error"]["code"], -32600)
            # to'plam (2025-03-26): javoblar ro'yxati, bildirishnomasiz
            r = await client.post("/mcp", json=[{"jsonrpc": "2.0", "id": "a", "method": "ping"},
                                                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                                                {"jsonrpc": "2.0", "id": "b", "method": "tools/list"}],
                                  headers={"Authorization": f"Bearer {raw}"})
            self.assertEqual([x["id"] for x in r.json()], ["a", "b"])
            # boshqa saytdan (brauzer) — rad; o'z domenidan va Origin siz — ruxsat
            r = await self.rpc(client, raw, "ping", headers={"Origin": "https://evil.example"})
            self.assertEqual(r.status_code, 403)
            r = await self.rpc(client, raw, "ping", headers={"Origin": "https://market.test"})
            self.assertEqual(r.status_code, 200)
        from apps.mcp_server.control_models import McpCall, McpConnection
        async with self.tenancy.control_session() as c:
            row = (await c.execute(select(McpConnection))).scalar_one()
            self.assertEqual(row.last_client, "claude-code 2.1")
            self.assertEqual(row.uses, 0)                          # initialize — chaqiruv sanalmaydi
            self.assertIn("initialize", (await c.execute(select(McpCall.tool))).scalars().all())

    async def test_tools_list_follows_mode_and_permissions(self):
        async def names(raw):
            async with self.http() as client:
                r = await self.rpc(client, raw, "tools/list")
                return {t["name"]: t for t in r.json()["result"]["tools"]}

        read = await names(await self.connect(mode="READ"))
        self.assertIn("query", read)
        self.assertNotIn("perform_action", read)
        self.assertNotIn("sql_write", read)
        self.assertTrue(read["query"]["annotations"]["readOnlyHint"])
        self.assertEqual(read["query"]["inputSchema"]["required"], ["sql"])
        rw = await names(await self.connect(mode="READ_WRITE"))
        self.assertTrue({"perform_action", "list_actions", "undo_action", "sql_write"} <= set(rw))
        self.assertTrue(rw["perform_action"]["annotations"]["destructiveHint"])
        # oddiy superadmin: SQL yozuv ruxsati olingan — sql_write ko'rinmaydi; tahrirlash olingan — yozuv yo'q
        await self.set_user(self.sa, permissions={"ai_sql_write": False})
        sa_rw = await names(await self.connect(owner=self.sa, mode="READ_WRITE"))
        self.assertIn("perform_action", sa_rw)
        self.assertNotIn("sql_write", sa_rw)
        await self.set_user(self.sa, permissions={"mcp_write": False})
        self.assertNotIn("perform_action", await names(await self.connect(owner=self.sa, mode="READ_WRITE")))

    # ------------------------------------------------------------------ o'qish

    async def test_read_query_companies_and_scope(self):
        raw = await self.connect()
        async with self.http() as client:
            res, out = await self.tool(client, raw, "list_companies")
            self.assertFalse(res["isError"])
            self.assertEqual({c["id"] for c in out["companies"]}, {self.tid, self.other})
            self.assertEqual(out["connection"]["mode"], "READ")
            self.assertFalse(out["connection"]["write"])
            self.assertIn("write", out["connection"]["why_not"])
            res, out = await self.tool(client, raw, "query", {"sql": "SELECT name FROM products WHERE deleted_at IS NULL ORDER BY name"})
            self.assertFalse(res["isError"], out)
            self.assertEqual(out["rows"], [["Non"], ["Suv 1L"]])
            res, out = await self.tool(client, raw, "query", {"sql": "SELECT name FROM products", "company_id": self.other})
            self.assertEqual(out["rows"], [["Begona tovar"]])
            # yozuvchi SQL o'qish vositasida — rad (isError, JSON-RPC xatosi emas)
            res, out = await self.tool(client, raw, "query", {"sql": "DELETE FROM products"})
            self.assertTrue(res["isError"])
            self.assertTrue(out.get("refused"))
            res, out = await self.tool(client, raw, "describe_data")
            self.assertIn("BILIM XARITASI", out["knowledge_map"])
            self.assertTrue(any(t.startswith("products — ") for t in out["tables"]))
            res, out = await self.tool(client, raw, "describe_data", {"table": "products"})
            self.assertFalse(res["isError"])
            res, out = await self.tool(client, raw, "read_guide", {"slug": "mcp"})
            self.assertFalse(res["isError"], out)
            # MX Agent bo'limida qolgan yozuvchi vosita READ ulanishda — rad
            res, out = await self.tool(client, raw, "perform_action", {"path": "/retail-admin/catalog/brand", "form": {"name": "X"},
                                                                       "reason": "sinov"})
            self.assertTrue(res["isError"])
            self.assertIn("faqat o'qish", out["error"])
        # bitta kompaniyaga cheklangan ulanish boshqasini ko'rmaydi
        only = await self.connect(company=self.tid)
        async with self.http() as client:
            _res, out = await self.tool(client, only, "list_companies")
            self.assertEqual([c["id"] for c in out["companies"]], [self.tid])
            res, out = await self.tool(client, only, "query", {"sql": "SELECT 1", "company_id": self.other})
            self.assertTrue(res["isError"])
            self.assertIn(f"#{self.tid}", out["error"])
        # tekshiruv izi — kompaniyaning ai_audit ida, model «MCP · …»
        from apps.retail_admin.ai_models import AiAudit
        async with self.tenancy.tenant_session(self.tid) as s:
            rows = (await s.execute(select(AiAudit).order_by(AiAudit.id))).scalars().all()
            self.assertTrue(rows)
            self.assertTrue(all(r.model.startswith("MCP · ") and r.user_id == -self.owner.id for r in rows))
            self.assertIn("SELECT name FROM products", rows[0].sql_queries)

    async def test_privacy_mode_masks_mcp_results(self):
        from apps.ai_chat import usage
        from apps.customer.models import Customer

        async with self.tenancy.tenant_session(self.tid) as s:
            s.add(Customer(name="Ali Valiyev", phone_number="+998901112233", company_id=self.tid))
            await usage.set_setting(s, "privacy", {"mask": "STRICT"})
            await s.commit()
        raw = await self.connect()
        async with self.http() as client:
            _res, out = await self.tool(client, raw, "query", {"sql": "SELECT name, phone_number FROM customers"})
        self.assertNotIn("+998901112233", json.dumps(out))
        self.assertNotIn("Ali Valiyev", json.dumps(out))

    # ------------------------------------------------------------------ yozish

    async def test_write_action_is_journaled_visible_and_undoable(self):
        from apps.ai_chat.models import AiAction, AiChat
        from apps.product.models import Brand

        raw = await self.connect(mode="READ_WRITE")
        async with self.http() as client:
            res, out = await self.tool(client, raw, "list_actions", {"query": "brand"})
            self.assertIn("/retail-admin/catalog/brand", [a["path"] for a in out["actions"]])
            self.assertFalse(any(a["path"].startswith("/retail-admin/ai") for a in out["actions"]))   # EXCLUDED o'sha
            res, out = await self.tool(client, raw, "perform_action", {"path": "/retail-admin/catalog/brand",
                                                                       "form": {"name": "MCP brend"}, "reason": "Yangi brend"})
            self.assertFalse(res["isError"], out)
            self.assertEqual(out["message"], "Brend qo'shildi")
            self.assertTrue(out["undo"]["available"])
            action_id = out["action_id"]
            async with self.tenancy.tenant_session(self.tid) as s:
                brand = (await s.execute(select(Brand).where(Brand.name == "MCP brend"))).scalar_one()
                self.assertIsNone(brand.deleted_at)
                action, chat = (await s.execute(select(AiAction, AiChat).join(AiChat, AiChat.id == AiAction.chat_id))).one()
                self.assertEqual((chat.source, chat.user_id, action.status), ("MCP", -self.owner.id, "DONE"))
                self.assertEqual((action.payload["via"], action.decided_by), ("MCP", "torex · MCP"))
            res, out = await self.tool(client, raw, "recent_actions")
            self.assertEqual((out["actions"][0]["action_id"], out["actions"][0]["via"]), (action_id, "MCP"))
            self.assertTrue(out["actions"][0]["undo_available"])
            # panelda: MX Agent «Tekshiruv → Amallar» va egasining suhbatlari ro'yxati
            async with self.http() as panel:
                panel.cookies.update(self.sa_cookies(self.owner))
                r = await panel.get("/retail-admin/ai/audit?view=actions")
                self.assertEqual(r.status_code, 200)
                self.assertIn("MCP «Claude Code»", r.text)
                self.assertIn("torex · MCP", r.text)
            # taqiqlangan yo'l (EXCLUDED) — rad
            res, out = await self.tool(client, raw, "perform_action", {"path": "/retail-admin/ai/mcp/create", "form": {"name": "x"},
                                                                       "reason": "x"})
            self.assertTrue(res["isError"])
            # qaytarish
            res, out = await self.tool(client, raw, "undo_action", {"action_id": action_id})
            self.assertFalse(res["isError"], out)
            self.assertEqual(out["status"], "UNDONE")
            res, out = await self.tool(client, raw, "undo_action", {"action_id": action_id})
            self.assertTrue(res["isError"])                                       # ikkinchi marta — yo'q
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertIsNotNone((await s.execute(select(Brand.deleted_at).where(Brand.name == "MCP brend"))).scalar())

    async def test_write_refused_by_mode_and_by_owner_permissions(self):
        from apps.product.models import Brand

        await self.set_user(self.sa, permissions={"mcp_write": False})
        raw = await self.connect(owner=self.sa, mode="READ_WRITE")
        async with self.http() as client:
            res, out = await self.tool(client, raw, "perform_action", {"path": "/retail-admin/catalog/brand", "form": {"name": "Y"},
                                                                       "reason": "sinov"})
            self.assertTrue(res["isError"])
            self.assertIn("tahrirlash ruxsatini bermagan", out["error"])
            _res, out = await self.tool(client, raw, "list_companies")
            self.assertFalse(out["connection"]["write"])
        # ruxsat qaytarilsa — o'sha kalit darhol yoza oladi (har so'rovda qayta o'qiladi)
        await self.set_user(self.sa, permissions={"mcp_write": True})
        async with self.http() as client:
            res, out = await self.tool(client, raw, "perform_action", {"path": "/retail-admin/catalog/brand", "form": {"name": "Y"},
                                                                       "reason": "sinov"})
            self.assertFalse(res["isError"], out)
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual((await s.execute(select(func.count()).select_from(Brand))).scalar(), 1)

    async def test_sql_write_needs_its_own_permission_dry_runs_first_and_undoes(self):
        from apps.product.models import Product

        await self.set_user(self.sa, permissions={"ai_sql_write": False})
        denied = await self.connect(owner=self.sa, mode="READ_WRITE")
        sql = "UPDATE products SET name = 'Suv 1.5L' WHERE name = 'Suv 1L'"
        async with self.http() as client:
            res, out = await self.tool(client, denied, "sql_write", {"sql": sql, "reason": "nom"})
            self.assertTrue(res["isError"])
            self.assertIn("to'g'ridan-to'g'ri yozish", out["error"])
            raw = await self.connect(mode="READ_WRITE")                           # egasi — hamma ruxsat
            res, out = await self.tool(client, raw, "sql_write", {"sql": sql, "reason": "nom"})
            self.assertEqual((res["isError"], out["dry_run"], out["rows_affected"]), (False, True, 1))
            async with self.tenancy.tenant_session(self.tid) as s:
                self.assertEqual((await s.execute(select(func.count()).select_from(Product).where(Product.name == "Suv 1L"))).scalar(), 1)
            res, out = await self.tool(client, raw, "sql_write", {"sql": "DROP TABLE products", "reason": "x", "dry_run": False})
            self.assertTrue(res["isError"])
            res, out = await self.tool(client, raw, "sql_write", {"sql": sql, "reason": "nom", "dry_run": False})
            self.assertFalse(res["isError"], out)
            self.assertEqual(out["rows_affected"], 1)
            async with self.tenancy.tenant_session(self.tid) as s:
                self.assertEqual((await s.execute(select(func.count()).select_from(Product).where(Product.name == "Suv 1.5L"))).scalar(), 1)
            res, out = await self.tool(client, raw, "undo_action", {"action_id": out["action_id"]})
            self.assertFalse(res["isError"], out)
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual((await s.execute(select(func.count()).select_from(Product).where(Product.name == "Suv 1L"))).scalar(), 1)

    # ------------------------------------------------------------------ kirish

    async def test_revoked_blocked_and_withdrawn_permission_are_refused_at_once(self):
        from apps.mcp_server import service
        from apps.mcp_server.control_models import McpConnection

        raw = await self.connect(owner=self.sa)
        async with self.http() as client:
            self.assertEqual((await self.rpc(client, raw, "ping")).status_code, 200)
            await self.set_user(self.sa, user_status="BLOCKED")
            r = await self.rpc(client, raw, "ping")
            self.assertEqual((r.status_code, r.json()["error"]["data"]["code"]), (403, "MCP_OWNER_BLOCKED"))
            await self.set_user(self.sa, user_status="ACTIVE", permissions={"mcp": False})
            r = await self.rpc(client, raw, "tools/list")
            self.assertEqual((r.status_code, r.json()["error"]["data"]["code"]), (403, "MCP_NOT_ALLOWED"))
            await self.set_user(self.sa, permissions=None)
            self.assertEqual((await self.rpc(client, raw, "ping")).status_code, 200)
            async with self.tenancy.control_session() as c:
                row = (await c.execute(select(McpConnection).where(McpConnection.owner_id == self.sa.id))).scalar_one()
                await service.revoke(c, row, "torex")
                await c.commit()
            r = await self.rpc(client, raw, "ping")
            self.assertEqual((r.status_code, r.json()["error"]["data"]["code"]), (401, "MCP_TOKEN_REVOKED"))
            # egasini cheklab bo'lmaydi (policy: is_owner — doim ruxsat)
            await self.set_user(self.owner, permissions={"mcp": False, "mcp_write": False})
            own = await self.connect(mode="READ_WRITE")
            _res, out = await self.tool(client, own, "list_companies")
            self.assertTrue(out["connection"]["write"])

    async def test_secret_url_wrong_token_and_rate_limit(self):
        from apps.mcp_server import service

        raw = await self.connect()
        async with self.http() as client:
            r = await self.rpc(client, None, "initialize", {"protocolVersion": "2025-06-18"}, path=f"/mcp/k/{raw}")
            self.assertEqual(r.status_code, 200, r.text)
            r = await self.rpc(client, None, "tools/call", {"name": "list_companies", "arguments": {}}, path=f"/mcp/k/{raw}")
            self.assertFalse(r.json()["result"]["isError"])
            self.assertEqual((await client.get(f"/mcp/k/{raw}")).status_code, 405)
            wrong = "mxmcp_live_" + "x" * 43
            r = await self.rpc(client, wrong, "ping")
            self.assertEqual(r.status_code, 401)
            self.assertIn("Bearer", r.headers["www-authenticate"])
            self.assertEqual(r.json()["error"]["data"]["code"], "MCP_TOKEN_INVALID")
            self.assertEqual((await self.rpc(client, None, "ping", path="/mcp/k/nonsense")).status_code, 401)
            r = await client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})       # sarlavhasiz
            self.assertEqual(r.status_code, 401)
            # oddiy JWT (kompaniya foydalanuvchisi tokeni) MCP kaliti emas
            r = await self.rpc(client, self.sa_cookies(self.owner)["retail_admin_token"], "ping")
            self.assertEqual(r.status_code, 401)
            for _ in range(service.FAIL_LIMIT):
                await self.rpc(client, wrong, "ping")
            r = await self.rpc(client, raw, "ping")                               # to'g'ri kalit ham — vaqtincha
            self.assertEqual(r.status_code, 429)
        service._fails.clear()

    async def test_tenant_middleware_never_scans_companies_for_mcp_tokens(self):
        from apps.base import tenant_middleware

        async def boom(_token):
            raise AssertionError("legacy token qidiruvi chaqirilmasligi kerak")

        with patch.object(self.tenancy, "lookup_token_tenant", boom):
            self.assertEqual(await tenant_middleware.tenant_from_token("mxmcp_live_" + "q" * 43), (None, False))

    # ------------------------------------------------------------------ boshqaruv sahifasi

    async def test_management_page_create_once_revoke_and_owner_view(self):
        from apps.mcp_server.control_models import McpConnection
        from apps.user.jwt_handler import create_access_token

        async with self.http() as client:
            client.cookies.update(self.sa_cookies(self.sa))
            r = await client.get("/retail-admin/ai/mcp")
            self.assertEqual(r.status_code, 200, r.text[:300])
            self.assertIn("Saytni o‘z AI ingizga ulang", r.text)
            r = await client.post("/retail-admin/ai/mcp/create", json={"name": "Cursor — ish", "mode": "READ_WRITE", "company": ""},
                                  headers={"Accept": "application/json"})
            self.assertEqual(r.status_code, 200, r.text)
            j = r.json()
            raw = j["token"]
            self.assertTrue(raw.startswith("mxmcp_live_"))
            self.assertIn(f"--header \"Authorization: Bearer {raw}\"", j["claude_code"])
            self.assertEqual(j["secret_url"], f"https://market.test/mcp/k/{raw}")
            self.assertEqual(json.loads(j["cursor"])["mcpServers"]["cursor-ish"]["url"], "https://market.test/mcp")
            self.assertEqual(r.headers["cache-control"], "no-store")
            r = await client.get("/retail-admin/ai/mcp")
            self.assertNotIn(raw, r.text)                                         # kalit qayta ko'rinmaydi
            self.assertIn(raw[:17], r.text)                                       # faqat boshi
            # kalit bazada ochiq turmaydi
            async with self.tenancy.control_session() as c:
                row = (await c.execute(select(McpConnection))).scalar_one()
                dump = json.dumps({k: str(v) for k, v in vars(row).items() if not k.startswith("_")})
                self.assertNotIn(raw, dump)
                conn_id = row.id
            # noto'g'ri forma
            r = await client.post("/retail-admin/ai/mcp/create", json={"name": " ", "mode": "READ"}, headers={"Accept": "application/json"})
            self.assertEqual(r.status_code, 400)
            # egasi boshqalarning ulanishini ko'radi va bekor qiladi; oddiy superadmin egasinikini — yo'q
            client.cookies.update(self.sa_cookies(self.owner))
            self.assertIn("Cursor — ish", (await client.get("/retail-admin/ai/mcp")).text)
            mine = await self.connect()
            async with self.tenancy.control_session() as c:
                owner_conn = (await c.execute(select(McpConnection.id).where(McpConnection.owner_id == self.owner.id))).scalar_one()
            client.cookies.update(self.sa_cookies(self.sa))
            r = await client.post(f"/retail-admin/ai/mcp/{owner_conn}/revoke", headers={"Accept": "application/json"})
            self.assertEqual(r.status_code, 404)
            async with self.http() as other:
                self.assertEqual((await self.rpc(other, mine, "ping")).status_code, 200)
            client.cookies.update(self.sa_cookies(self.owner))
            r = await client.post(f"/retail-admin/ai/mcp/{conn_id}/revoke", follow_redirects=False)
            self.assertEqual(r.status_code, 303)
            self.assertIn("bekor+qilindi", r.headers["location"].replace("%20", "+"))
            async with self.http() as other:
                self.assertEqual((await self.rpc(other, raw, "ping")).status_code, 401)
            # MCP ruxsati olingan superadmin sahifaga ham kira olmaydi
            await self.set_user(self.sa, permissions={"mcp": False})
            client.cookies.update(self.sa_cookies(self.sa))
            r = await client.post("/retail-admin/ai/mcp/create", json={"name": "x"}, headers={"Accept": "application/json"})
            self.assertEqual(r.status_code, 403)
            # kompaniya foydalanuvchisi (ADMIN) — markaziy superadmin emas
            token = create_access_token({"sub": str(self.adm.id), "username": "admin", "user_type": "ADMIN", "tid": self.tid})
            client.cookies.clear()
            client.cookies.update({"retail_admin_token": token})
            r = await client.post("/retail-admin/ai/mcp/create", json={"name": "x"}, headers={"Accept": "application/json"})
            self.assertEqual(r.status_code, 403)
            r = await client.get("/retail-admin/ai/mcp", follow_redirects=False)
            self.assertEqual(r.status_code, 303)
        async with self.tenancy.control_session() as c:
            self.assertEqual((await c.execute(select(func.count()).select_from(McpConnection).where(
                McpConnection.owner_id == self.sa.id))).scalar(), 1)

    # ------------------------------------------------------------------ MX Agent orqali

    async def test_mx_agent_lists_creates_and_revokes_without_seeing_the_key(self):
        from apps.ai_chat import agent, providers, tools as ai_tools
        from apps.ai_chat.models import AiAction, AiChat, AiMessage
        from apps.ai_chat.scope import Scope
        from apps.mcp_server.control_models import McpConnection
        from apps.user.di import control_user_to_user
        import app as app_module

        class Script:
            def __init__(self, *steps):
                self.steps, self.calls = list(steps), []

            async def __call__(self, cfg, system, messages, tools, *, keep_thinking=True):
                self.calls.append({"messages": [dict(m) for m in messages], "tools": [t.name for t in tools]})
                step = self.steps.pop(0)
                if isinstance(step, str):
                    return providers.Completion(text=step, raw={"role": "assistant", "content": step}, model=cfg.model)
                calls = [providers.ToolCall(id=f"c{len(self.calls)}_{n}", name=n_, args=a) for n, (n_, a) in enumerate(step)]
                return providers.Completion(tool_calls=calls, raw={"role": "assistant", "content": None}, model=cfg.model)

            async def stream(self, cfg, system, messages, tools, *, keep_thinking=True):
                yield await self(cfg, system, messages, tools, keep_thinking=keep_thinking)

        async with self.tenancy.control_session() as c:
            cu = await c.get(self.tenancy.ControlUser, self.owner.id)
        user = control_user_to_user(cu)
        cfg = providers.ProviderConfig(kind="openai", api_key="k", model="gpt-test", id=1, title="Test")

        def ctx(work):
            return ai_tools.Ctx(session=work, scope=Scope.of(user), app=app_module.app, host="market.test", tenant_id=self.tid)

        self.assertTrue(Scope.of(user).mcp)
        script = Script([("mcp_create", {"name": "Claude Desktop", "mode": "READ", "reason": "Uyda ishlash"})], "Kartani tasdiqlang.")
        with patch.object(providers, "complete", script), patch.object(providers, "stream", script.stream):
            async with self.tenancy.tenant_session(self.tid) as store, self.tenancy.tenant_session(self.tid) as work:
                chat = AiChat(user_id=-self.owner.id, company_id=self.tid, title="Yangi suhbat")
                store.add(chat)
                await store.commit()
                await store.refresh(chat)
                events = [e async for e in agent.run(ctx(work), store, chat, cfg, "MCP ulanish yarat")]
                card = next(e for e in events if e.get("type") == "action")
                self.assertEqual((card["kind"], card["status"]), ("mcp_create", "PENDING"))
                self.assertIn("mcp_connections", script.calls[0]["tools"])
        async with self.tenancy.control_session() as c:
            self.assertEqual((await c.execute(select(func.count()).select_from(McpConnection))).scalar(), 0)   # hali yo'q
        script = Script("Tayyor — kalit kartada.")
        with patch.object(providers, "complete", script), patch.object(providers, "stream", script.stream):
            async with self.tenancy.tenant_session(self.tid) as store, self.tenancy.tenant_session(self.tid) as work:
                chat = (await store.execute(select(AiChat).where(AiChat.id == chat.id))).scalar_one()
                events = [e async for e in agent.decide(ctx(work), store, chat, cfg, card["id"], True)]
        done = events[0]
        self.assertEqual(done["status"], "DONE")
        raw = done["once"]["token"]
        self.assertTrue(raw.startswith("mxmcp_live_"))
        self.assertIn(raw, done["once"]["claude_code"])
        self.assertFalse(done["undo"]["available"])
        # kalit modelga ham, bazaga ham tushmagan
        self.assertNotIn(raw, json.dumps(script.calls[0]["messages"], ensure_ascii=False))
        async with self.tenancy.tenant_session(self.tid) as s:
            stored = json.dumps([a.result for a in (await s.execute(select(AiAction))).scalars().all()], ensure_ascii=False)
            stored += json.dumps([m.content for m in (await s.execute(select(AiMessage))).scalars().all()], ensure_ascii=False)
        self.assertNotIn(raw, stored)
        self.assertNotIn("_once", stored)
        async with self.http() as client:                                         # kalit ishlaydi
            self.assertEqual((await self.rpc(client, raw, "ping")).status_code, 200)
        # ro'yxat va bekor qilish
        async with self.tenancy.tenant_session(self.tid) as work:
            listed = await ai_tools.execute(ctx(work), "mcp_connections", {})
            self.assertEqual([c["name"] for c in listed.content["connections"]], ["Claude Desktop"])
            self.assertNotIn(raw, json.dumps(listed.content))
            conn_id = listed.content["connections"][0]["id"]
            out = await ai_tools.run_pending(ctx(work), "mcp_revoke", {"form": {"id": str(conn_id)}})
            self.assertTrue(out["ok"], out)
        async with self.http() as client:
            self.assertEqual((await self.rpc(client, raw, "ping")).status_code, 401)
        # kompaniya ADMIN i — MCP vositalari yo'q; ruxsati olingan superadmin — ham
        from types import SimpleNamespace
        from apps.user.models import UserType
        admin_scope = Scope.of(SimpleNamespace(id=5, username="admin", user_type=UserType.ADMIN, company_id=self.tid, admin_sections=None))
        self.assertNotIn("mcp_connections", [t.name for t in ai_tools.specs(admin_scope)])
        await self.set_user(self.sa, permissions={"mcp": False})
        async with self.tenancy.control_session() as c:
            sa_user = control_user_to_user(await c.get(self.tenancy.ControlUser, self.sa.id))
        self.assertFalse(Scope.of(sa_user).mcp)
        async with self.tenancy.tenant_session(self.tid) as work:
            out = await ai_tools.run_pending(ai_tools.Ctx(session=work, scope=Scope.of(sa_user), app=app_module.app,
                                                          host="market.test", tenant_id=self.tid),
                                             "mcp_create", {"form": {"name": "x"}})
            self.assertFalse(out["ok"])
