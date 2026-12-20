"""AI chat (admin panel «MX Agent»): provayderlar, rol doirasi, vositalar, tasdiq bilan bajariladigan amallar, sahifa.

Haqiqiy AI provayderlarga so'rov YUBORILMAYDI: provayder javoblari soxta transport / skript bilan beriladi.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_ai_chat.py' -v
"""
import json
import os
import unittest
from decimal import Decimal
from unittest.mock import patch

import httpx

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


def _run(coro):
    import asyncio
    return asyncio.run(coro)


# =========================================================================== provayderlar (bazasiz)

class ProviderAdapterTests(unittest.TestCase):
    def setUp(self):
        from apps.ai_chat import providers

        self.P = providers
        self.seen = []
        self.addCleanup(lambda: providers.TEST_TRANSPORT.update({"httpx": None, "httpx2": None}))
        log = patch.object(providers, "_log", lambda *a, **k: None)      # API logiga yozilmaydi (fon vazifa kerak emas)
        log.start()
        self.addCleanup(log.stop)
        self.tools = [providers.ToolSpec("run_sql", "SQL o'qish", {"type": "object", "properties": {"sql": {"type": "string"}}, "required": ["sql"]})]

    def openai(self, reply, status=200):
        def handler(request: httpx.Request):
            self.seen.append((request.method, str(request.url), dict(request.headers), json.loads(request.content or b"null")))
            return httpx.Response(status, json=reply)
        self.P.TEST_TRANSPORT["httpx"] = httpx.MockTransport(handler)

    def test_kinds_put_the_main_providers_first(self):
        keys = list(self.P.KINDS)
        self.assertEqual(keys[:4], ["deploy", "openai", "anthropic", "deepseek"])
        self.assertEqual(self.P.KINDS["deploy"].base_url, "https://api.deploy.com/api/v1")
        self.assertEqual(self.P.KINDS["deploy"].models, ("deepseek-ai/deepseek-v4.1-flash-1214", "zai-org/glm-5.3-flash"))
        from apps.ai_chat import usage
        self.assertEqual(usage.PRICES["deepseek-ai/deepseek-v4.1-flash-1214"], ("0.10", "0.35", None))
        self.assertNotIn("deepseek-ai/deepseek-v4.1-flash-1017", usage.PRICES)
        self.assertEqual(self.P.KINDS["deepseek"].base_url, "https://api.deepseek.com")
        self.assertEqual(self.P.KINDS["anthropic"].models[0], "claude-opus-5-5")
        self.assertEqual({k.family for k in self.P.KINDS.values()}, {"openai", "anthropic", "gemini"})
        self.assertGreaterEqual(len(keys), 10)

    def test_openai_format_request_tool_call_and_answer(self):
        cfg = self.P.ProviderConfig(kind="deploy", api_key="sk-test", model="deepseek-ai/deepseek-v4.1-flash-1214", id=3)
        self.openai({"model": "m", "choices": [{"finish_reason": "tool_calls", "message": {
            "role": "assistant", "content": None,
            "tool_calls": [{"id": "call_1", "type": "function", "function": {"name": "run_sql", "arguments": "{\"sql\": \"SELECT 1\"}"}}]}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5}})
        done = _run(self.P.complete(cfg, "SYS", [{"role": "user", "text": "nechta?"}], self.tools))
        method, url, headers, body = self.seen[0]
        self.assertEqual((method, url), ("POST", "https://api.deploy.com/api/v1/chat/completions"))
        self.assertEqual(headers["authorization"], "Bearer sk-test")
        self.assertEqual(body["messages"], [{"role": "system", "content": "SYS"}, {"role": "user", "content": "nechta?"}])
        self.assertEqual(body["tools"][0], {"type": "function", "function": {"name": "run_sql", "description": "SQL o'qish",
                                                                             "parameters": self.tools[0].parameters}})
        self.assertNotIn("temperature", body)                       # yangi modellar rad etadigan parametrlar yuborilmaydi
        self.assertNotIn("max_tokens", body)
        self.assertEqual([(c.id, c.name, c.args) for c in done.tool_calls], [("call_1", "run_sql", {"sql": "SELECT 1"})])
        self.assertEqual(done.usage, {"input": 10, "output": 5, "cached": 0})

        # keyingi so'rov: assistant (o'z javobi) + vosita natijasi
        history = [{"role": "user", "text": "nechta?"},
                   {"role": "assistant", "text": "", "tool_calls": [{"id": "call_1", "name": "run_sql", "args": {"sql": "SELECT 1"}}],
                    "raw": done.raw, "provider_kind": "deploy", "provider_id": 3},
                   {"role": "tool", "tool_call_id": "call_1", "name": "run_sql", "content": "{\"rows\": [[1]]}"}]
        self.openai({"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "Bitta."}}]})
        done = _run(self.P.complete(cfg, "SYS", history, self.tools))
        self.assertEqual((done.text, done.tool_calls), ("Bitta.", []))
        sent = self.seen[-1][3]["messages"]
        self.assertEqual(sent[2]["tool_calls"][0]["function"]["name"], "run_sql")
        self.assertEqual(sent[3], {"role": "tool", "tool_call_id": "call_1", "content": "{\"rows\": [[1]]}"})

    def test_deepseek_reasoning_is_sent_back_only_to_the_same_provider(self):
        cfg = self.P.ProviderConfig(kind="deepseek", api_key="k", model="deepseek-v4-pro", id=5)
        self.openai({"choices": [{"finish_reason": "tool_calls", "message": {
            "role": "assistant", "content": "", "reasoning_content": "o'ylash…",
            "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "run_sql", "arguments": "{}"}}]}}]})
        done = _run(self.P.complete(cfg, "S", [{"role": "user", "text": "x"}], self.tools))
        self.assertEqual(done.raw["reasoning_content"], "o'ylash…")
        turn = {"role": "assistant", "text": "", "tool_calls": [{"id": "c1", "name": "run_sql", "args": {}}], "raw": done.raw,
                "provider_kind": "deepseek", "provider_id": 5}
        history = [{"role": "user", "text": "x"}, turn, {"role": "tool", "tool_call_id": "c1", "name": "run_sql", "content": "{}"}]
        self.assertEqual(self.P.openai_messages(cfg, "S", history)[2]["reasoning_content"], "o'ylash…")     # DeepSeek talabi
        other = self.P.ProviderConfig(kind="openai", api_key="k", model="gpt-5", id=6)
        msg = self.P.openai_messages(other, "S", history)[2]
        self.assertNotIn("reasoning_content", msg)                 # boshqa provayderga begona maydon ketmaydi
        self.assertEqual(msg["tool_calls"][0]["id"], "c1")

    def test_openai_errors_are_explained(self):
        cfg = self.P.ProviderConfig(kind="openai", api_key="bad", model="gpt-5")
        for status, needle in ((401, "API kaliti noto'g'ri"), (404, "topilmadi"), (429, "limiti"), (402, "mablag'"), (500, "serverida xato")):
            self.openai({"error": {"message": "nope"}}, status=status)
            with self.assertRaises(self.P.ProviderError) as ctx:
                _run(self.P.complete(cfg, "S", [{"role": "user", "text": "x"}], []))
            self.assertIn(needle, str(ctx.exception))
        with self.assertRaises(self.P.ProviderError):
            _run(self.P.complete(self.P.ProviderConfig(kind="openai", api_key="", model="m"), "S", [], []))
        with self.assertRaises(self.P.ProviderError):
            _run(self.P.complete(self.P.ProviderConfig(kind="custom", api_key="k", model="m"), "S", [], []))   # manzil yo'q

    def test_openai_models_list(self):
        cfg = self.P.ProviderConfig(kind="deepseek", api_key="k", model="")
        self.openai({"object": "list", "data": [{"id": "deepseek-v4-pro"}, {"id": "deepseek-flash"}]})
        self.assertEqual(_run(self.P.list_models(cfg)), ["deepseek-flash", "deepseek-v4-pro"])
        self.assertEqual(self.seen[0][:2], ("GET", "https://api.deepseek.com/models"))

    # ---- Claude (rasmiy SDK, soxta transport)
    def claude(self, replies):
        import httpx2

        queue = list(replies)

        def handler(request):
            self.seen.append((str(request.url), dict(request.headers), json.loads(request.content or b"null")))
            status, body = queue.pop(0)
            return httpx2.Response(status, json=body)
        self.P.TEST_TRANSPORT["httpx2"] = httpx2.MockTransport(handler)

    @staticmethod
    def claude_message(content, stop="end_turn", model="claude-opus-5-5"):
        return {"id": "msg_1", "type": "message", "role": "assistant", "model": model, "content": content, "stop_reason": stop,
                "stop_sequence": None, "usage": {"input_tokens": 12, "output_tokens": 7}}

    def test_claude_request_tools_fallback_and_raw_replay(self):
        cfg = self.P.ProviderConfig(kind="anthropic", api_key="sk-ant", model="claude-opus-5-5", id=9)
        thinking = {"type": "thinking", "thinking": "", "signature": "SIG"}
        self.claude([(200, self.claude_message([thinking, {"type": "tool_use", "id": "toolu_1", "name": "run_sql", "input": {"sql": "SELECT 1"}}],
                                               stop="tool_use"))])
        done = _run(self.P.complete(cfg, "SYS", [{"role": "user", "text": "nechta?"}], self.tools))
        url, headers, body = self.seen[0]
        self.assertTrue(url.endswith("/v1/messages?beta=true") or "/v1/messages" in url)
        self.assertIn("sk-ant", headers.get("authorization", "") + headers.get("x-api-key", ""))
        self.assertIn("server-side-fallback-2026-07-01", headers.get("anthropic-beta", ""))
        self.assertEqual(body["fallbacks"], "default")              # rad etilsa server o'zi boshqa modelga o'tkazadi
        # system — keshlanadigan blok (vositalar + system matni o'zgarmas prefiks); suhbat uchun avtomatik belgi
        self.assertEqual((body["model"], body["max_tokens"]), ("claude-opus-5-5", 16000))
        self.assertEqual(body["system"], [{"type": "text", "text": "SYS", "cache_control": {"type": "ephemeral"}}])
        self.assertEqual(body["cache_control"], {"type": "ephemeral"})
        self.assertEqual(body["tools"], [{"name": "run_sql", "description": "SQL o'qish", "input_schema": self.tools[0].parameters}])
        self.assertEqual(body["messages"], [{"role": "user", "content": "nechta?"}])
        for removed in ("temperature", "top_p", "thinking", "tool_choice"):
            self.assertNotIn(removed, body)
        self.assertEqual([(c.id, c.name, c.args) for c in done.tool_calls], [("toolu_1", "run_sql", {"sql": "SELECT 1"})])
        self.assertEqual(done.raw[0]["type"], "thinking")

        turn = {"role": "assistant", "text": "", "tool_calls": [{"id": "toolu_1", "name": "run_sql", "args": {"sql": "SELECT 1"}}],
                "raw": done.raw, "provider_kind": "anthropic", "provider_id": 9, "model": "claude-opus-5-5"}
        history = [{"role": "user", "text": "nechta?"}, turn,
                   {"role": "tool", "tool_call_id": "toolu_1", "name": "run_sql", "content": "{\"rows\": [[1]]}"},
                   {"role": "tool", "tool_call_id": "toolu_2", "name": "run_sql", "content": "{}"}]
        sent = self.P.claude_messages(cfg, history)
        self.assertEqual(sent[1]["content"][0], thinking)           # fikrlash bloki o'zgarmagan holda qaytadi
        self.assertEqual(sent[1]["content"][1]["type"], "tool_use")
        self.assertEqual(sent[2], {"role": "user", "content": [                        # natijalar BITTA user xabarida
            {"type": "tool_result", "tool_use_id": "toolu_1", "content": "{\"rows\": [[1]]}"},
            {"type": "tool_result", "tool_use_id": "toolu_2", "content": "{}"}]})
        stripped = self.P.claude_messages(cfg, history, keep_thinking=False)
        self.assertEqual([b["type"] for b in stripped[1]["content"]], ["tool_use"])     # tarix o'zgarsa — hammasi olib tashlanadi
        # boshqa provayderdan kelgan navbat — neytral bloklar, id tozalangan
        foreign = dict(turn, provider_kind="openai", raw={"role": "assistant"}, tool_calls=[{"id": "call:1/x", "name": "run_sql", "args": {}}])
        blocks = self.P.claude_messages(cfg, [{"role": "user", "text": "x"}, foreign])[1]["content"]
        self.assertEqual(blocks, [{"type": "tool_use", "id": "call_1_x", "name": "run_sql", "input": {}}])

    def test_claude_without_fallback_models_refusal_and_bad_request_retry(self):
        cfg = self.P.ProviderConfig(kind="anthropic", api_key="k", model="claude-haiku-5-5", id=9)
        self.claude([(200, self.claude_message([{"type": "text", "text": "Salom"}], model="claude-haiku-5-5"))])
        done = _run(self.P.complete(cfg, "S", [{"role": "user", "text": "x"}], []))
        self.assertEqual(done.text, "Salom")
        self.assertNotIn("fallbacks", self.seen[0][2])              # bu modelda server fallback yo'q — yuborilmaydi
        self.assertNotIn("tools", self.seen[0][2])

        cfg = self.P.ProviderConfig(kind="anthropic", api_key="k", model="claude-opus-5-5", id=9)
        self.claude([(200, self.claude_message([], stop="refusal"))])
        done = _run(self.P.complete(cfg, "S", [{"role": "user", "text": "x"}], self.tools))
        self.assertEqual((done.stop, done.tool_calls), ("refusal", []))
        self.assertIn("rad etdi", done.note)

        # 400 (tarix o'zgargani uchun fikrlash bloki yaroqsiz) → bloklar olib tashlanib bir marta qayta yuboriladi
        turn = {"role": "assistant", "text": "a", "tool_calls": [], "raw": [{"type": "thinking", "thinking": "", "signature": "S"},
                                                                          {"type": "text", "text": "a"}],
                "provider_kind": "anthropic", "provider_id": 9, "model": "claude-opus-5-5"}
        self.seen.clear()
        self.claude([(400, {"type": "error", "error": {"type": "invalid_request_error", "message": "thinking block prefix mismatch"}}),
                     (200, self.claude_message([{"type": "text", "text": "ok"}]))])
        done = _run(self.P.complete(cfg, "S", [{"role": "user", "text": "x"}, turn, {"role": "user", "text": "y"}], []))
        self.assertEqual(done.text, "ok")
        self.assertEqual(len(self.seen), 2)
        self.assertEqual([b["type"] for b in self.seen[0][2]["messages"][1]["content"]], ["thinking", "text"])
        self.assertEqual([b["type"] for b in self.seen[1][2]["messages"][1]["content"]], ["text"])

        self.claude([(401, {"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}})])
        with self.assertRaises(self.P.ProviderError) as ctx:
            _run(self.P.complete(cfg, "S", [{"role": "user", "text": "x"}], []))
        self.assertIn("API kaliti noto'g'ri", str(ctx.exception))

    def test_gemini_schema_and_contents(self):
        cfg = self.P.ProviderConfig(kind="gemini", api_key="g", model="gemini-2.5-flash", id=-1)
        self.assertEqual(self.P.gemini_schema(self.tools[0].parameters),
                         {"type": "OBJECT", "required": ["sql"], "properties": {"sql": {"type": "STRING"}}})
        self.openai({"candidates": [{"finishReason": "STOP", "content": {"parts": [
            {"functionCall": {"name": "run_sql", "args": {"sql": "SELECT 1"}}, "thoughtSignature": "TS"}]}}],
            "usageMetadata": {"promptTokenCount": 3, "candidatesTokenCount": 2}})
        done = _run(self.P.complete(cfg, "SYS", [{"role": "user", "text": "x"}], self.tools))
        method, url, headers, body = self.seen[0]
        self.assertTrue(url.endswith("/models/gemini-2.5-flash:generateContent"))
        self.assertEqual(headers["x-goog-api-key"], "g")
        self.assertEqual(body["tools"][0]["function_declarations"][0]["parameters"]["type"], "OBJECT")
        self.assertEqual(done.tool_calls[0].args, {"sql": "SELECT 1"})
        turn = {"role": "assistant", "text": "", "tool_calls": [{"id": done.tool_calls[0].id, "name": "run_sql", "args": {}}],
                "raw": done.raw, "provider_kind": "gemini", "provider_id": -1}
        contents = self.P.gemini_contents(cfg, [{"role": "user", "text": "x"}, turn,
                                                {"role": "tool", "tool_call_id": "g", "name": "run_sql", "content": "{\"n\": 1}"}])
        self.assertEqual(contents[1]["parts"][0]["thoughtSignature"], "TS")            # imzo o'zgarmagan holda qaytadi
        self.assertEqual(contents[2], {"role": "user", "parts": [{"functionResponse": {"name": "run_sql", "response": {"result": {"n": 1}}}}]})


class GuardsAndScopeUnitTests(unittest.TestCase):
    def test_write_guard(self):
        from apps.ai_chat import actions
        from apps.retail_admin.ai_assistant import SqlRefused

        ok = actions.guard_write("UPDATE products SET name = 'Yangi; nom' WHERE id = 5;")
        self.assertEqual(ok, "UPDATE products SET name = 'Yangi; nom' WHERE id = 5")
        actions.guard_write("INSERT INTO product_brands (name) VALUES ('X')")
        actions.guard_write("DELETE FROM banners WHERE id = 3")
        for bad in ("", "SELECT 1", "DROP TABLE products", "TRUNCATE products", "UPDATE products SET name = 'x'",
                    "DELETE FROM products", "UPDATE a SET b = 1 WHERE id = 1; DELETE FROM a WHERE id = 2",
                    "ALTER TABLE products ADD COLUMN x int", "UPDATE products SET name = pg_read_file('/etc/passwd') WHERE id = 1",
                    "INSERT INTO t SELECT 1; DROP TABLE t", "WITH x AS (DELETE FROM a WHERE id = 1 RETURNING *) SELECT * FROM x",
                    "GRANT ALL ON products TO public", "UPDATE products SET x = 1 WHERE id = 1 /* */; COMMIT"):
            with self.assertRaises(SqlRefused, msg=bad):
                actions.guard_write(bad)

    def test_every_role_has_the_assistant_and_it_follows_the_role(self):
        from types import SimpleNamespace

        from apps.ai_chat.scope import Scope, section_of_table
        from apps.retail_admin.di import ROLE_ACCESS
        from apps.user.models import UserType

        for role, access in ROLE_ACCESS.items():
            self.assertIn("ai", access, role)
        user = lambda t: SimpleNamespace(id=1, username="u", user_type=t, admin_sections=None)   # noqa: E731
        wh = Scope.of(user(UserType.WAREHOUSE))
        self.assertTrue(wh.can_act)
        self.assertTrue(wh.table_allowed("stocks") and wh.table_allowed("products") and wh.table_allowed("sync_logs"))
        for closed in ("sales", "customers", "users", "payments", "access_tokens", "ai_chat_messages", "ai_providers", "companies", "pg_class"):
            self.assertFalse(wh.table_allowed(closed), closed)
        self.assertTrue(wh.can_write("warehouses") and wh.can_write("promotions"))
        self.assertFalse(wh.can_write("products"))                  # ko'radi, o'zgartirmaydi
        self.assertFalse(wh.can_write("sales"))
        mgr = Scope.of(user(UserType.MANAGER))
        self.assertTrue(mgr.table_allowed("sales") and not mgr.can_write("sales"))    # ko'radi, o'zgartirmaydi
        self.assertTrue(mgr.can_write("kitchen"))                   # menejer oshxonani panelda ham boshqaradi
        self.assertFalse(mgr.table_allowed("access_tokens"))
        viewer = Scope.of(user(UserType.MERCHANDISER))              # faqat ko'radigan rol: o'zgartiradigan bo'limi yo'q
        self.assertEqual(viewer.sections_text()[0], [])
        self.assertFalse(any(viewer.can_write(s) for s in viewer.access if s != "ai"))
        root = Scope.of(user(UserType.SUPERADMIN))
        self.assertTrue(root.superadmin and root.can_act and root.table_allowed("access_tokens") and root.can_write("sales"))
        cashier = Scope.of(user(UserType.CASHIER))
        # kassir — faqat kassasi (kompaniya turi keshda yo'q — ENG TOR to'plam: faqat bosh sahifa/kassa)
        self.assertFalse(cashier.table_allowed("sales"))
        self.assertFalse(cashier.table_allowed("warehouses"))
        self.assertTrue(cashier.can_view("home"))
        self.assertEqual(section_of_table("kitchen_orders"), "kitchen")
        self.assertIsNone(section_of_table("security_keys"))
        # foydalanuvchiga qo'yilgan cheklov (bo'lim yopilgan / faqat ko'rish) yordamchiga ham amal qiladi
        limited = SimpleNamespace(id=2, username="x", user_type=UserType.ADMIN, admin_sections={"sales": "off", "products": "ro", "ai": "ro"})
        scope = Scope.of(limited)
        self.assertFalse(scope.table_allowed("sales"))
        self.assertFalse(scope.can_act)
        self.assertFalse(scope.can_write("products"))

    def test_tools_offered_depend_on_the_role(self):
        from types import SimpleNamespace

        from apps.ai_chat import agent, tools
        from apps.ai_chat.scope import Scope
        from apps.user.models import UserType

        names = lambda t: [x.name for x in tools.specs(Scope.of(SimpleNamespace(id=1, username="u", user_type=t, admin_sections=None)))]   # noqa: E731
        self.assertEqual(names(UserType.WAREHOUSE), ["list_tables", "describe_table", "run_sql", "show_chart", "export_excel", "read_guide", "list_admin_actions", "admin_action"])
        self.assertEqual(names(UserType.MANAGER)[:3], ["list_tables", "describe_table", "run_sql"])
        limited = SimpleNamespace(id=1, username="u", user_type=UserType.ADMIN, admin_sections={"ai": "ro"})
        self.assertNotIn("admin_action", [x.name for x in tools.specs(Scope.of(limited))])
        self.assertIn("FAQAT O'QIYSAN", agent.system_prompt(Scope.of(limited)))
        self.assertNotIn("api_logs", names(UserType.ADMIN))         # API loglari — faqat SUPERADMIN (sahifasi kabi)
        self.assertNotIn("run_sql_write", names(UserType.ADMIN))
        root = names(UserType.SUPERADMIN)
        for tool in ("api_logs", "api_log_entry", "system_health", "search_api", "admin_action", "run_sql_write"):
            self.assertIn(tool, root)
        # system matni barqaror (sana, sonlar yo'q) va rolga bog'liq
        scope = Scope.of(SimpleNamespace(id=1, username="omborchi1", user_type=UserType.WAREHOUSE, admin_sections=None))
        text = agent.system_prompt(scope)
        self.assertEqual(text, agent.system_prompt(scope))
        self.assertIn("Omborchi (WAREHOUSE)", text)
        self.assertIn("Omborlar", text.split("Faqat ko'ra oladigan")[0])
        self.assertNotIn("run_sql_write", text)


# =========================================================================== haqiqiy baza bilan

if TEST_POSTGRES_URL:
    from starlette.requests import Request

    from tests import test_customer_payments_page as M   # klass nomi modulga olinmaydi — ota testlar bu yerda qayta yurmasin

    def jreq(path, data, cookies=None):
        """JSON tanali POST so'rovi (route funksiyasini to'g'ridan-to'g'ri chaqirish uchun)."""
        body = json.dumps(data).encode()
        headers = [(b"host", b"market.test"), (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
        if cookies:
            headers.append((b"cookie", "; ".join(f"{k}={v}" for k, v in cookies.items()).encode()))
        sent = {"done": False}

        async def receive():
            if sent["done"]:
                return {"type": "http.disconnect"}
            sent["done"] = True
            return {"type": "http.request", "body": body, "more_body": False}
        import app as app_module
        return Request({"type": "http", "http_version": "1.1", "method": "POST", "scheme": "https", "server": ("market.test", 443),
                        "client": ("127.0.0.1", 0), "root_path": "", "path": path, "raw_path": path.encode(), "query_string": b"",
                        "headers": headers, "app": app_module.app}, receive)

    class Script:
        """Provayder o'rnida: navbat bilan tayyor javoblar beradi va nima yuborilganini eslab qoladi."""

        def __init__(self, *steps):
            self.steps, self.calls = list(steps), []

        async def __call__(self, cfg, system, messages, tools, *, keep_thinking=True):
            from apps.ai_chat import providers
            self.calls.append({"cfg": cfg, "system": system, "messages": [dict(m) for m in messages], "tools": [t.name for t in tools],
                               "keep_thinking": keep_thinking})
            step = self.steps.pop(0)
            if isinstance(step, Exception):
                raise step
            if isinstance(step, str):
                return providers.Completion(text=step, raw={"role": "assistant", "content": step}, model=cfg.model)
            calls = [providers.ToolCall(id=f"c{len(self.calls)}_{n}", name=name, args=args) for n, (name, args) in enumerate(step)]
            return providers.Completion(tool_calls=calls, raw={"role": "assistant", "content": None}, model=cfg.model)

        async def stream(self, cfg, system, messages, tools, *, keep_thinking=True):
            """Oqimli kirish: javob matni ikki bo'lak bo'lib keladi, oxirida to'liq Completion (agent shuni chaqiradi)."""
            done = await self(cfg, system, messages, tools, keep_thinking=keep_thinking)
            if done.text:
                half = max(1, len(done.text) // 2)
                yield done.text[:half]
                yield done.text[half:]
            yield done

    class AiChatTests(M.CustomerPaymentsPageTests):
        async def world(self):
            """Omborchi va SUPERADMIN, ombor + qoldiq, tovar, sotuv; admin cookie'si."""
            from apps.product.models import Product
            from apps.sale.models import Sale
            from apps.user.jwt_handler import create_access_token
            from apps.user.models import User, UserType
            from apps.warehouse.models import Stock, Warehouse

            async with self.tenancy.tenant_session(self.tid) as s:
                self.wh_user = User(username="omborchi1", email="w@c.uz", password="x", user_type=UserType.WAREHOUSE, company_id=self.tid)
                self.manager = User(username="menejer1", email="m@c.uz", password="x", user_type=UserType.MANAGER, company_id=self.tid)
                wh = Warehouse(name="Asosiy", branch_id=self.branch_id, company_id=self.tid)
                p = Product(name="Suv 1L", company_id=self.tid)
                s.add_all([self.wh_user, self.manager, wh, p])
                await s.flush()
                s.add_all([Stock(product_id=p.id, warehouse_id=wh.id, quantity=Decimal("7")),
                           Sale(external_id="S-1", total_amount=Decimal("15000"), branch_id=self.branch_id)])
                await s.commit()
                self.product_id = p.id
            self.root = User(id=900, username="root", email="r@c.uz", password="x", user_type=UserType.SUPERADMIN)
            token = lambda u: create_access_token({"sub": str(u.id), "username": u.username, "user_type": u.user_type.value, "tid": self.tid})  # noqa: E731
            self.cookies = {"admin": {"retail_admin_token": token(self.adm)}, "wh": {"retail_admin_token": token(self.wh_user)}}
            from apps.ai_chat import providers
            self.cfg = providers.ProviderConfig(kind="openai", api_key="k", model="gpt-test", id=1, title="Test")

        def ctx(self, user, work, who="admin"):
            from apps.ai_chat import tools
            from apps.ai_chat.scope import Scope
            import app as app_module
            return tools.Ctx(session=work, scope=Scope.of(user), app=app_module.app, cookies=self.cookies.get(who, {}),
                             host="market.test", tenant_id=self.tid)

        async def new_chat(self, store, user):
            from apps.ai_chat.models import AiChat
            chat = AiChat(user_id=user.id or 0, company_id=self.tid, title="Yangi suhbat")
            store.add(chat)
            await store.commit()
            await store.refresh(chat)
            return chat

        async def play(self, user, text, script, who="admin", chat_id=None):
            """Bitta yurish: (hodisalar, suhbat id). Provayder — `script`."""
            from apps.ai_chat import agent, providers
            from apps.ai_chat.models import AiChat
            from sqlalchemy import select

            with patch.object(providers, "complete", script), patch.object(providers, "stream", script.stream):
                async with self.tenancy.tenant_session(self.tid) as store, self.tenancy.tenant_session(self.tid) as work:
                    chat = (await store.execute(select(AiChat).where(AiChat.id == chat_id))).scalar_one() if chat_id else await self.new_chat(store, user)
                    events = [e async for e in agent.run(self.ctx(user, work, who), store, chat, self.cfg, text)]
                    return events, chat.id

        async def choose(self, user, chat_id, action_id, approve, script, who="admin"):
            from apps.ai_chat import agent, providers
            from apps.ai_chat.models import AiChat
            from sqlalchemy import select

            with patch.object(providers, "complete", script), patch.object(providers, "stream", script.stream):
                async with self.tenancy.tenant_session(self.tid) as store, self.tenancy.tenant_session(self.tid) as work:
                    chat = (await store.execute(select(AiChat).where(AiChat.id == chat_id))).scalar_one()
                    return [e async for e in agent.decide(self.ctx(user, work, who), store, chat, self.cfg, action_id, approve)]

        # ---------------------------------------------------------------- o'qish: rol doirasi
        async def test_reading_stays_inside_the_role(self):
            from apps.ai_chat.scope import Scope, scoped_select

            await self.world()
            wh, mgr, root = Scope.of(self.wh_user), Scope.of(self.manager), Scope.of(self.root)
            async with self.tenancy.tenant_session(self.tid) as s:
                ok = await scoped_select(s, wh, "SELECT p.name, s.quantity FROM stocks s JOIN products p ON p.id = s.product_id")
                self.assertEqual(ok["rows"], [["Suv 1L", "7.000"]])
                # yopiq jadvalga qanday yozilmasin — reja (EXPLAIN) ko'radi
                for sql in ("SELECT * FROM sales",
                            "SELECT count(*) FROM (SELECT 1 FROM customers) x",
                            "WITH c AS (SELECT * FROM users) SELECT username FROM c",
                            "SELECT name, (SELECT max(total_amount) FROM sales) FROM products",
                            "SELECT * FROM products WHERE EXISTS (SELECT 1 FROM payments)",
                            'SELECT * FROM "sales"', "TABLE sales",
                            "SELECT * FROM stocks UNION ALL SELECT id, id, id, id, null, null, null FROM sales",
                            "SELECT * FROM pg_catalog.pg_class", "SELECT * FROM information_schema.tables",
                            "SELECT * FROM ai_providers", "SELECT * FROM access_tokens"):
                    out = await scoped_select(s, wh, sql)
                    self.assertTrue(out.get("refused") or out.get("error"), sql)
                    self.assertNotIn("rows", out, sql)
                denied = await scoped_select(s, wh, "SELECT * FROM sales s JOIN customers c ON c.id = s.customer_id")
                self.assertEqual(denied["denied_tables"], ["customers", "sales"])
                self.assertIn("Omborchi", denied["error"])
                for sql in ("SELECT query_to_xml('select * from sales', true, false, '')", "SELECT pg_stat_get_activity(NULL)",
                            "SELECT current_user", "SELECT version()", "EXPLAIN SELECT * FROM products", "SHOW server_version"):
                    self.assertTrue((await scoped_select(s, wh, sql)).get("refused"), sql)
                # yozish — hech kimga (bu faqat o'qish vositasi)
                for scope in (wh, root):
                    self.assertTrue((await scoped_select(s, scope, "UPDATE products SET name = 'x' WHERE id = 1")).get("refused"))
                # menejer sotuvni ko'radi; tizim jadvallarini — yo'q; SUPERADMIN — hammasini
                self.assertEqual((await scoped_select(s, mgr, "SELECT external_id FROM sales"))["rows"], [["S-1"]])
                self.assertTrue((await scoped_select(s, mgr, "SELECT * FROM access_tokens")).get("refused"))
                self.assertIn("rows", await scoped_select(s, root, "SELECT count(*) FROM access_tokens"))
                self.assertIn("rows", await scoped_select(s, root, "SELECT relname FROM pg_class LIMIT 1"))
                # parol ustuni niqoblangan
                masked = await scoped_select(s, mgr, "SELECT username, password FROM users ORDER BY id LIMIT 1")
                self.assertEqual(masked["rows"][0][1], "***")

        async def test_tools_refuse_what_the_role_cannot_do(self):
            from apps.ai_chat import tools

            await self.world()
            async with self.tenancy.tenant_session(self.tid) as work:
                wh = self.ctx(self.wh_user, work, "wh")
                listed = (await tools.execute(wh, "list_tables", {})).content["tables"]
                names = {t["table"] for t in listed}
                self.assertTrue({"stocks", "warehouses", "products", "promotions"} <= names)
                self.assertFalse({"sales", "customers", "users", "access_tokens"} & names)
                self.assertTrue((await tools.execute(wh, "describe_table", {"table": "sales"})).content.get("refused"))
                self.assertIn("columns", (await tools.execute(wh, "describe_table", {"table": "stocks"})).content)
                # ro'yxatda yo'q vositani model «o'ylab topsa» ham — rad
                for name in ("api_logs", "run_sql_write", "system_health", "search_api"):
                    out = await tools.execute(wh, name, {"sql": "DELETE FROM products WHERE id = 1"})
                    self.assertTrue(out.content.get("refused"), name)
                    self.assertIsNone(out.pending)
                # panel amallari: faqat o'zgartira oladigan bo'limlari
                acts = (await tools.execute(wh, "list_admin_actions", {})).content
                sections = {a["section"] for a in acts["actions"]}
                self.assertTrue({"warehouses", "promotions"} <= sections)
                self.assertFalse({"products", "catalog", "sales", "users", "companies"} & sections)
                out = await tools.execute(wh, "admin_action", {"path": "/retail-admin/catalog/brand", "form": {"name": "X"}, "reason": "r"})
                self.assertIsNone(out.pending)
                self.assertIn("o'zgartira olmaydi", out.error)
                # menejer katalogni ko'radi, o'zgartirmaydi
                mgr = self.ctx(self.manager, work)
                self.assertTrue((await tools.execute(mgr, "admin_action", {"path": "/retail-admin/catalog/brand", "form": {"name": "X"}})).content.get("refused"))
                # admin: mavjud bo'lmagan / chiqarib tashlangan / ichki manzillar
                adm = self.ctx(self.adm, work)
                for path in ("/retail-admin/branches/1/reset", "/retail-admin/logout", "/retail-admin/ai/providers/save", "/api/v1/users/",
                             "/retail-admin/users/5/reset-password", "/retail-admin/users/5/admin-access", "/retail-admin/companies/1/delete",
                             "/retail-admin/catalog/brand/{brand_id}/update", "/retail-admin/nope"):
                    out = await tools.execute(adm, "admin_action", {"path": path, "form": {"name": "X"}, "reason": "r"})
                    self.assertIsNone(out.pending, path)
                    self.assertTrue(out.error, path)
                # majburiy maydon yo'q; maxfiy maydon to'ldirilgan
                out = await tools.execute(adm, "admin_action", {"path": "/retail-admin/catalog/brand", "form": {}, "reason": "r"})
                self.assertIn("Majburiy maydonlar", out.error)
                out = await tools.execute(adm, "admin_action", {"path": "/retail-admin/users/5/update", "form": {"password": "Qwerty1"}, "reason": "r"})
                self.assertIn("Maxfiy maydon", out.error)
                # to'g'ri so'rov — bajarilmaydi, tasdiq kutadi
                out = await tools.execute(adm, "admin_action", {"path": "catalog/brand", "form": {"name": "Hydrolife"}, "reason": "Yangi brend"})
                self.assertEqual(out.pending["kind"], "admin_action")
                self.assertEqual(out.pending["payload"]["path"], "/retail-admin/catalog/brand")
                self.assertEqual(out.content, {"status": "awaiting_user_confirmation"})
                # SQL yozuv: admin — yo'q; SUPERADMIN — sinov (rollback) bilan tasdiqqa
                self.assertTrue((await tools.execute(adm, "run_sql_write", {"sql": "UPDATE products SET name = 'x' WHERE id = 1"})).content.get("refused"))
                root = self.ctx(self.root, work)
                out = await tools.execute(root, "run_sql_write", {"sql": f"UPDATE products SET name = 'Suv 1.5L' WHERE id = {self.product_id}", "reason": "nom"})
                self.assertEqual((out.pending["kind"], out.pending["preview"]), ("sql_write", {"rows_affected": 1}))
                self.assertIsNone((await tools.execute(root, "run_sql_write", {"sql": "DROP TABLE products", "reason": "x"})).pending)
                self.assertIsNone((await tools.execute(root, "run_sql_write", {"sql": "UPDATE products SET name = 'x'", "reason": "x"})).pending)
            from apps.product.models import Product
            from sqlalchemy import select
            async with self.tenancy.tenant_session(self.tid) as s:   # sinov hech narsani saqlamadi
                self.assertEqual((await s.execute(select(Product.name).where(Product.id == self.product_id))).scalar(), "Suv 1L")

        # ---------------------------------------------------------------- yurish
        async def test_question_runs_tools_and_is_stored(self):
            from apps.ai_chat import agent
            from apps.ai_chat.models import AiMessage
            from apps.retail_admin.ai_models import AiAudit
            from sqlalchemy import select

            await self.world()
            script = Script([("list_tables", {})],
                            [("run_sql", {"sql": "SELECT sum(quantity) AS jami FROM stocks"}), ("run_sql", {"sql": "SELECT * FROM sales"})],
                            "Omborda **7** dona. Sotuvlar sizga yopiq.")
            events, chat_id = await self.play(self.wh_user, "Omborda nechta tovar bor?", script, who="wh")
            kinds = [e["type"] for e in events]
            # tuzilmani o'rganish qadami (list_tables) sahifaga chiqmaydi; o'qish qadami — betaraf nom bilan
            self.assertEqual(kinds, ["user", "thinking", "thinking", "step", "step", "thinking", "delta", "delta", "assistant", "done"])
            self.assertEqual(events[0]["text"], "Omborda nechta tovar bor?")
            sql_step, refused = events[3], events[4]
            self.assertEqual((sql_step["summary"], sql_step["detail"]["rows"], sql_step["exportable"]), ("Ma'lumot olindi — 1 qator", [["7.000"]], True))
            self.assertTrue(refused["error"])
            self.assertEqual((refused["summary"], refused["detail"], refused["exportable"]), ("Bu ma'lumot sizning rolingizga yopiq", None, False))
            shown = json.dumps([e for e in events if e["type"] in ("step", "assistant")], ensure_ascii=False)
            for secret in ("stocks", "sales", "SELECT", "SQL", "Baza", "jadval", "run_sql_write", "list_tables"):   # ichki tuzilish ko'rinmaydi
                self.assertNotIn(secret, shown)
            self.assertEqual("".join(e["text"] for e in events[6:8]), "Omborda **7** dona. Sotuvlar sizga yopiq.")   # javob bo'laklab oqadi
            answer = events[8]
            self.assertIn("<strong>7</strong>", answer["html"])
            done = events[-1]
            self.assertEqual({k: done[k] for k in ("type", "waiting", "chat_id", "title")},
                             {"type": "done", "waiting": False, "chat_id": chat_id, "title": "Omborda nechta tovar bor?"})
            self.assertEqual(done["spent"]["daily_limit"], 0)                           # standart holatda cheklov yo'q
            # model nimani ko'rdi: rol va ruxsatlar system matnida, rad etilgan natija — «refused»
            self.assertIn("Omborchi (WAREHOUSE)", script.calls[0]["system"])
            self.assertEqual(script.calls[0]["tools"], ["list_tables", "describe_table", "run_sql", "show_chart", "export_excel", "read_guide", "list_admin_actions", "admin_action",
                                                        "remember", "forget", "recall"])   # oxirida — xotira (o'rganish standart yoqiq, `learning.py`)
            last = script.calls[2]["messages"]
            self.assertEqual([m["role"] for m in last], ["user", "assistant", "tool", "assistant", "tool", "tool"])
            self.assertTrue(json.loads(last[5]["content"])["refused"])
            self.assertEqual(json.loads(last[4]["content"])["rows"], [["7.000"]])
            # bazada: xabarlar, tekshiruv izi
            async with self.tenancy.tenant_session(self.tid) as s:
                rows = (await s.execute(select(AiMessage).where(AiMessage.chat_id == chat_id).order_by(AiMessage.id))).scalars().all()
                self.assertEqual([m.role for m in rows], ["user", "assistant", "tool", "assistant", "tool", "tool", "assistant"])
                self.assertEqual({m.provider_kind for m in rows if m.role == "assistant"}, {"openai"})
                audit = (await s.execute(select(AiAudit).order_by(AiAudit.id.desc()).limit(1))).scalar_one()
                self.assertEqual((audit.username, audit.steps, audit.ok), ("omborchi1", 3, True))
                self.assertEqual(json.loads(audit.sql_queries), ["SELECT sum(quantity) AS jami FROM stocks", "SELECT * FROM sales"])
                view = await agent.render_chat(s, chat_id)
                self.assertEqual([i["type"] for i in view], ["user", "step", "step", "assistant"])
                self.assertNotIn("stocks", json.dumps(view, ensure_ascii=False))
                # SUPERADMIN ko'rinishi: qadam nomi o'sha betaraf, SQL — yopiq «batafsil» ichida
                full = await agent.render_chat(s, chat_id, reveal=True)
                self.assertEqual([(i["summary"], (i["detail"] or {}).get("sql")) for i in full if i["type"] == "step"],
                                 [("Ma'lumot olindi — 1 qator", "SELECT sum(quantity) AS jami FROM stocks"),
                                  ("Bu ma'lumot sizning rolingizga yopiq", "SELECT * FROM sales")])
                self.assertIn("sales", full[2]["detail"]["note"])
            # system matni: oddiy rolga — hech qachon aytilmaydi; SUPERADMIN ga — so'rasa aytiladi
            self.assertIn("ICHKI TUZILISH MAXFIY", script.calls[0]["system"])
            self.assertIn("faqat superadminga ochiq", script.calls[0]["system"])
            self.assertNotIn("to'liq va aniq javob ber", script.calls[0]["system"])
            root_prompt = agent.system_prompt(self.ctx(self.root, None).scope)
            self.assertIn("SUPERADMIN: u aynan shu haqda so'rasa", root_prompt)
            self.assertNotIn("faqat superadminga ochiq", root_prompt)
            # davom ettirish: tarix to'liq boradi
            script2 = Script("Yana savol bo'lsa yozing.")
            events, _ = await self.play(self.wh_user, "Rahmat", script2, who="wh", chat_id=chat_id)
            self.assertEqual([m["role"] for m in script2.calls[0]["messages"]][-2:], ["assistant", "user"])
            self.assertEqual(len(script2.calls[0]["messages"]), 8)

        async def test_provider_error_and_step_limit_are_shown_not_lost(self):
            from apps.ai_chat import agent, providers

            await self.world()
            events, chat_id = await self.play(self.adm, "Salom", Script(providers.ProviderError("ChatGPT (OpenAI): so'rovlar limiti tugadi (429)")))
            self.assertEqual([e["type"] for e in events], ["user", "thinking", "assistant", "done"])
            self.assertIn("limiti tugadi", events[2]["error"])
            # xato xabari keyingi so'rovda modelga yuborilmaydi
            script = Script("Salom!")
            await self.play(self.adm, "Yana", script, chat_id=chat_id)
            self.assertEqual([m["role"] for m in script.calls[0]["messages"]], ["user", "user"])
            with patch.object(agent, "MAX_STEPS", 2):
                events, _ = await self.play(self.adm, "Aylan", Script([("list_tables", {})], [("list_tables", {})]))
            self.assertIn("Juda ko'p qadam", events[-2]["error"])

        # ---------------------------------------------------------------- yozish: tasdiq bilan
        async def test_admin_action_waits_for_confirmation_then_runs_as_the_user(self):
            from apps.ai_chat.models import AiAction
            from apps.product.models import Brand
            from sqlalchemy import func, select

            await self.world()
            script = Script([("admin_action", {"path": "/retail-admin/catalog/brand", "form": {"name": "Hydrolife", "external_id": "B-7"},
                                               "reason": "Yangi brend qo'shish"})])
            events, chat_id = await self.play(self.adm, "Hydrolife brendini qo'sh", script)
            self.assertEqual([e["type"] for e in events], ["user", "thinking", "action", "done"])
            card = events[2]
            self.assertEqual((card["status"], card["kind"], card["payload"]["form"]), ("PENDING", "admin_action", {"name": "Hydrolife", "external_id": "B-7"}))
            self.assertTrue(events[-1]["waiting"])
            async with self.tenancy.tenant_session(self.tid) as s:   # hali HECH NARSA o'zgarmagan
                self.assertEqual((await s.execute(select(func.count()).select_from(Brand))).scalar(), 0)

            # tasdiq → amal panelning o'z yo'lidan, foydalanuvchi cookie'si bilan bajariladi; natija modelga qaytadi
            script2 = Script("Brend qo'shildi.")
            events = await self.choose(self.adm, chat_id, card["id"], True, script2)
            self.assertEqual([e["type"] for e in events], ["action", "thinking", "delta", "delta", "assistant", "done"])
            self.assertEqual((events[0]["status"], events[0]["result"]["ok"], events[0]["result"]["message"]), ("DONE", True, "Brend qo'shildi"))
            self.assertEqual(events[0]["decided_by"], "admin")
            result = json.loads(script2.calls[0]["messages"][-1]["content"])
            self.assertEqual((result["status"], result["message"]), ("executed", "Brend qo'shildi"))
            async with self.tenancy.tenant_session(self.tid) as s:
                brand = (await s.execute(select(Brand))).scalar_one()
                self.assertEqual((brand.name, brand.external_id, brand.company_id), ("Hydrolife", "B-7", self.tid))
                # ikkinchi marta bosish — qayta bajarmaydi
            events = await self.choose(self.adm, chat_id, card["id"], True, Script())
            self.assertEqual(events, [{"type": "error", "message": "Bu amal bo'yicha qaror allaqachon qabul qilingan"}])
            async with self.tenancy.tenant_session(self.tid) as s:
                self.assertEqual((await s.execute(select(func.count()).select_from(Brand))).scalar(), 1)
                self.assertEqual((await s.execute(select(AiAction.status))).scalars().all(), ["DONE"])

        async def test_rejection_and_moving_on_without_confirming(self):
            from apps.ai_chat.models import AiAction
            from apps.product.models import Brand
            from sqlalchemy import func, select

            await self.world()
            propose = [("admin_action", {"path": "/retail-admin/catalog/brand", "form": {"name": "Rad"}, "reason": "sinov"})]
            events, chat_id = await self.play(self.adm, "Brend qo'sh", Script(propose))
            script = Script("Mayli, qo'shmadim.")
            events = await self.choose(self.adm, chat_id, events[2]["id"], False, script)
            self.assertEqual((events[0]["status"], events[0]["result"]["ok"]), ("REJECTED", False))
            self.assertEqual(json.loads(script.calls[0]["messages"][-1]["content"])["status"], "rejected_by_user")
            # tasdiqlamay yangi xabar yozilsa — kutayotgan amal rad etilgan hisoblanadi va bajarilmaydi
            events, chat2 = await self.play(self.adm, "Yana brend qo'sh", Script(propose))
            pending_id = events[2]["id"]
            script = Script("Tushundim.")
            events, _ = await self.play(self.adm, "Kerak emas, boshqa savol", script, chat_id=chat2)
            self.assertEqual((events[0]["type"], events[0]["status"], events[0]["id"]), ("action", "REJECTED", pending_id))
            roles = [m["role"] for m in script.calls[0]["messages"]]
            self.assertEqual(roles, ["user", "assistant", "tool", "user"])     # har chaqiruvning natijasi bor
            async with self.tenancy.tenant_session(self.tid) as s:
                self.assertEqual((await s.execute(select(func.count()).select_from(Brand))).scalar(), 0)
                self.assertEqual(sorted((await s.execute(select(AiAction.status))).scalars().all()), ["REJECTED", "REJECTED"])

        async def test_the_panel_itself_refuses_when_the_role_cannot_write(self):
            """Ikkinchi qatlam: tekshiruv chetlab o'tilgan taqdirda ham amal foydalanuvchi nomidan bajariladi —
            panel yo'lining o'zi rad etadi."""
            from apps.ai_chat import actions
            from apps.product.models import Brand
            from sqlalchemy import func, select

            await self.world()
            out = await actions.run_admin_action(self.cookies["wh"], "market.test", "/retail-admin/catalog/brand", {"name": "Yashirin"})
            self.assertFalse(out["ok"])
            self.assertIn("faqat ko'rish", out["error"])
            out = await actions.run_admin_action({}, "market.test", "/retail-admin/catalog/brand", {"name": "Yashirin"})
            self.assertFalse(out["ok"])                                  # cookie'siz — kirish sahifasiga
            async with self.tenancy.tenant_session(self.tid) as s:
                self.assertEqual((await s.execute(select(func.count()).select_from(Brand))).scalar(), 0)
            # rol o'zgargan bo'lsa (tasdiq paytida) — qayta tekshiriladi
            from apps.ai_chat import tools
            async with self.tenancy.tenant_session(self.tid) as work:
                out = await tools.run_pending(self.ctx(self.wh_user, work, "wh"), "admin_action",
                                              {"path": "/retail-admin/catalog/brand", "form": {"name": "X"}})
                self.assertFalse(out["ok"])
                out = await tools.run_pending(self.ctx(self.adm, work), "sql_write", {"sql": "DELETE FROM products WHERE id = 1"})
                self.assertEqual(out, {"ok": False, "error": "Bazaga to'g'ridan-to'g'ri yozish faqat SUPERADMIN uchun"})

        async def test_superadmin_sql_write_after_confirmation(self):
            from apps.product.models import Product
            from sqlalchemy import select

            await self.world()
            sql = f"UPDATE products SET name = 'Suv 1.5L' WHERE id = {self.product_id}"
            events, chat_id = await self.play(self.root, "Nomini tuzat", Script([("run_sql_write", {"sql": sql, "reason": "Nom xato"})]))
            card = events[2]
            self.assertEqual((card["kind"], card["status"], card["preview"], card["payload"]["sql"]), ("sql_write", "PENDING", {"rows_affected": 1}, sql))
            async with self.tenancy.tenant_session(self.tid) as s:
                self.assertEqual((await s.execute(select(Product.name).where(Product.id == self.product_id))).scalar(), "Suv 1L")
            events = await self.choose(self.root, chat_id, card["id"], True, Script("Tuzatildi."))
            self.assertEqual((events[0]["status"], events[0]["result"]["rows_affected"]), ("DONE", 1))
            async with self.tenancy.tenant_session(self.tid) as s:
                self.assertEqual((await s.execute(select(Product.name).where(Product.id == self.product_id))).scalar(), "Suv 1.5L")

        async def test_superadmin_reads_api_logs(self):
            import time

            from apps.ai_chat import tools
            from apps.api_log import service

            await self.world()
            saved = (service._redis_ok, service._redis_retry_at, list(service._MEMORY))
            service._MEMORY.clear()
            service._redis_ok, service._redis_retry_at = False, time.time() + 3600
            try:
                await service.push({"direction": "in", "method": "POST", "path": "/api/v1/sync/from-1c", "status_code": 200, "duration_ms": 35,
                                    "source": "1c", "request_body": '{"entity_type": "STOCK"}',
                                    "response_body": '{"errors": ["qoldiq: product_external_id majburiy"], "processed": 458}'})
                await service.push({"direction": "in", "method": "GET", "path": "/api/v1/products/", "status_code": 200, "duration_ms": 12})
                async with self.tenancy.tenant_session(self.tid) as work:
                    out = await tools.execute(self.ctx(self.root, work), "api_logs", {"status": "error"})
                    self.assertEqual(out.content["matched"], 1)
                    entry = out.content["entries"][0]
                    self.assertEqual((entry["path"], entry["status"]), ("/api/v1/sync/from-1c", 200))
                    self.assertIn("1 ta xato", entry["summary"])
                    full = await tools.execute(self.ctx(self.root, work), "api_log_entry", {"id": entry["id"]})
                    self.assertIn("STOCK", full.content["request_body"])
                    # boshqa rollarga — yo'q
                    self.assertTrue((await tools.execute(self.ctx(self.adm, work), "api_logs", {})).content.get("refused"))
            finally:
                service._MEMORY.clear()
                service._MEMORY.extend(saved[2])
                service._redis_ok, service._redis_retry_at = saved[0], saved[1]

        # ---------------------------------------------------------------- sahifa va yo'llar
        async def test_page_send_stream_chats_and_providers(self):
            from apps.ai_chat import providers
            from apps.ai_chat.models import AiProvider
            from apps.retail_admin import ai_chat_pages as pages
            from apps.retail_admin import di
            from sqlalchemy import select

            await self.world()
            di._current_section.set("ai")
            env = patch.dict(os.environ, {"GEMINI_API_KEY": "", "GROQ_API_KEY": ""})
            env.start()
            self.addCleanup(env.stop)

            async def ndjson(resp):
                return [json.loads(line) for chunk in [c async for c in resp.body_iterator] for line in chunk.splitlines() if line.strip()]

            async with self.tenancy.tenant_session(self.tid) as s:
                html = (await pages.ai_page(M.req("/retail-admin/ai"), session=s, user=self.adm)).body.decode()
                for needle in ('id="aic-thread"', "Nimada yordam beray?", "Yangi suhbat", 'id="aic-provider"', "AI provayderlar", '"can_manage": true',
                               '"role_label": "Administrator"'):
                    self.assertIn(needle, html)
                # provayder ulanmagan — tushunarli xato
                resp = await pages.ai_send(jreq("/retail-admin/ai/send", {"text": "Salom"}), session=s, user=self.adm)
                self.assertEqual((resp.status_code, json.loads(resp.body)["not_configured"]), (400, True))

                # provayder qo'shish: kalit shifrlanadi, javobda niqoblangan; birinchi — standart
                save = lambda data, user=self.adm: pages.ai_provider_save(jreq("/retail-admin/ai/providers/save", data), session=s, user=user)  # noqa: E731
                out = json.loads((await save({"kind": "deepseek", "api_key": "sk-deepseek-secret-1234", "model": "deepseek-flash"})).body)
                self.assertEqual((out["provider"]["title"], out["provider"]["key"], out["provider"]["is_default"]), ("DeepSeek", "sk-d…1234", True))
                row = (await s.execute(select(AiProvider))).scalar_one()
                self.assertNotIn("sk-deepseek", row.api_key_enc)
                out = json.loads((await save({"kind": "anthropic", "api_key": "sk-ant-zzzzzzzz9999", "model": "claude-opus-5-5", "is_default": True})).body)
                claude_id = out["provider"]["id"]
                # kalit bo'sh — avvalgisi saqlanadi; model almashadi
                out = json.loads((await save({"id": claude_id, "api_key": "", "model": "claude-sonnet-5-5"})).body)
                self.assertEqual((out["provider"]["key"], out["provider"]["model"], out["provider"]["is_default"]), ("sk-a…9999", "claude-sonnet-5-5", True))
                # cheklovlar: ADMIN manzil va «custom» qo'sha olmaydi; boshqa rollar umuman sozlamaydi
                self.assertEqual((await save({"kind": "custom", "api_key": "k", "model": "m", "base_url": "https://x.uz/v1"})).status_code, 400)
                self.assertEqual((await save({"kind": "openai", "api_key": "k", "model": "m", "base_url": "http://10.0.0.5:8000/v1"})).status_code, 400)
                self.assertEqual((await save({"kind": "openai", "api_key": "k", "model": "m"}, self.wh_user)).status_code, 403)
                self.assertEqual((await save({"kind": "openai", "api_key": "k", "model": "m"}, self.manager)).status_code, 403)   # faqat SUPERADMIN / ADMIN
                self.assertEqual((await save({"kind": "openai", "api_key": "", "model": "m"})).status_code, 400)
                ok = await pages.ai_provider_save(jreq("/x", {"kind": "custom", "api_key": "k", "model": "m", "base_url": "https://llm.local/v1"}),
                                                  session=s, user=self.root)
                self.assertEqual(ok.status_code, 200)
                state = json.loads((await pages.ai_state(session=s, user=self.adm)).body)
                self.assertEqual([p["title"] for p in state["providers"]], ["Claude (Anthropic)", "DeepSeek", "Boshqa (OpenAI formati)"])
                self.assertEqual([k["key"] for k in state["kinds"]][:4], ["deploy", "openai", "anthropic", "deepseek"])
                self.assertNotIn("custom", [k["key"] for k in state["kinds"]])
                self.assertNotIn("sk-deepseek-secret-1234", json.dumps(state))
                # omborchi: sozlamaydi, lekin tanlay oladi
                wh_state = json.loads((await pages.ai_state(session=s, user=self.wh_user)).body)
                self.assertEqual((wh_state["can_manage"], wh_state["kinds"], wh_state["user"]["role_label"]), (False, [], "Omborchi"))
                self.assertEqual(len(wh_state["providers"]), 3)
                self.assertEqual({p["key"] for p in wh_state["providers"]}, {""})     # kalit niqobi ham ko'rinmaydi
                # sinash va modellar ro'yxati (soxta provayder)
                with patch.object(providers, "complete", Script("OK")):
                    test = json.loads((await pages.ai_provider_test(jreq("/x", {"id": claude_id}), session=s, user=self.adm)).body)
                self.assertEqual((test["ok"], test["reply"]), (True, "OK"))

                async def models(cfg):
                    return ["claude-opus-5-5", "claude-sonnet-5-5"]
                with patch.object(providers, "list_models", models):
                    got = json.loads((await pages.ai_provider_models(jreq("/x", {"id": claude_id}), session=s, user=self.adm)).body)
                self.assertEqual(got["models"], ["claude-opus-5-5", "claude-sonnet-5-5"])

                # xabar yuborish: NDJSON oqimi, tanlangan provayder va model bilan
                script = Script([("run_sql", {"sql": "SELECT count(*) FROM products"})], "Bitta tovar bor.")
                with patch.object(providers, "complete", script), patch.object(providers, "stream", script.stream):
                    resp = await pages.ai_send(jreq("/retail-admin/ai/send", {"text": "Nechta tovar bor?", "provider_id": claude_id,
                                                                               "model": "claude-haiku-5-5"}, self.cookies["admin"]),
                                               session=s, user=self.adm)
                    self.assertEqual(resp.media_type, "application/x-ndjson")
                    events = await ndjson(resp)
                self.assertEqual([e["type"] for e in events], ["chat", "user", "thinking", "step", "thinking", "delta", "delta", "assistant", "done"])
                cfg = script.calls[0]["cfg"]
                self.assertEqual((cfg.kind, cfg.model, cfg.api_key), ("anthropic", "claude-haiku-5-5", "sk-ant-zzzzzzzz9999"))
                chat_id = events[0]["chat_id"]

                # suhbat: ro'yxat, o'qish, nomlash, o'chirish; begona foydalanuvchi ko'rmaydi
                state = json.loads((await pages.ai_state(session=s, user=self.adm)).body)
                self.assertEqual([(c["id"], c["title"]) for c in state["chats"]], [(chat_id, "Nechta tovar bor?")])
                view = json.loads((await pages.ai_chat_get(chat_id, session=s, user=self.adm)).body)
                self.assertEqual([i["type"] for i in view["items"]], ["user", "step", "assistant"])
                self.assertEqual((await pages.ai_chat_get(chat_id, session=s, user=self.wh_user)).status_code, 404)
                self.assertEqual(json.loads((await pages.ai_state(session=s, user=self.wh_user)).body)["chats"], [])
                ren = json.loads((await pages.ai_chat_rename(chat_id, jreq("/x", {"title": "  Tovarlar   soni "}), session=s, user=self.adm)).body)
                self.assertEqual(ren["title"], "Tovarlar soni")

                # amal: oqim orqali taklif → tasdiq → bajarildi
                propose = Script([("admin_action", {"path": "/retail-admin/catalog/brand", "form": {"name": "Nestle"}, "reason": "brend"})])
                with patch.object(providers, "stream", propose.stream):
                    events = await ndjson(await pages.ai_send(jreq("/x", {"chat_id": chat_id, "text": "Nestle brendini qo'sh"}, self.cookies["admin"]),
                                                              session=s, user=self.adm))
                action = next(e for e in events if e["type"] == "action")
                self.assertTrue(events[-1]["waiting"])
                with patch.object(providers, "stream", Script("Qo'shildi.").stream):
                    events = await ndjson(await pages.ai_action_decide(action["id"], jreq("/x", {"chat_id": chat_id, "approve": True},
                                                                                         self.cookies["admin"]), session=s, user=self.adm))
                self.assertEqual((events[0]["type"], events[0]["status"], events[0]["result"]["ok"]), ("action", "DONE", True))
                self.assertEqual(events[-1]["waiting"], False)
                from apps.product.models import Brand
                self.assertEqual((await s.execute(select(Brand.name))).scalars().all(), ["Nestle"])
                # begona foydalanuvchi boshqaning amalini tasdiqlay olmaydi
                resp = await pages.ai_action_decide(action["id"], jreq("/x", {"chat_id": chat_id, "approve": True}), session=s, user=self.wh_user)
                self.assertEqual(resp.status_code, 404)

                self.assertTrue(json.loads((await pages.ai_chat_delete(chat_id, session=s, user=self.adm)).body)["ok"])
                self.assertEqual(json.loads((await pages.ai_state(session=s, user=self.adm)).body)["chats"], [])
                # eski forma manzili — savol yangi chatga
                legacy = await pages.ai_legacy_ask(question="Bugungi sotuv?", user=self.adm)
                self.assertEqual((legacy.status_code, legacy.headers["location"]), (303, "/retail-admin/ai?q=Bugungi%20sotuv%3F"))
                # provayderni o'chirish — standart boshqasiga o'tadi
                self.assertTrue(json.loads((await pages.ai_provider_delete(claude_id, session=s, user=self.adm)).body)["ok"])
                left = json.loads((await pages.ai_state(session=s, user=self.adm)).body)["providers"]
                self.assertEqual([(p["title"], p["is_default"]) for p in left][0], ("DeepSeek", True))

        async def test_through_the_real_app_cookie_stream_and_role_gate(self):
            """Butun yo'l ilovaning o'zi orqali: kirish cookie'si, bo'lim ruxsati, NDJSON oqimi (middleware'lar bilan)."""
            import app as app_module
            from apps.ai_chat import providers
            from apps.ai_chat.models import AiProvider
            from apps.apikey.service import encrypt_key

            await self.world()
            async with self.tenancy.tenant_session(self.tid) as s:
                s.add(AiProvider(company_id=self.tid, kind="deepseek", title="DeepSeek", api_key_enc=encrypt_key("sk-test-key-0001"),
                                 model="deepseek-flash", is_default=True))
                await s.commit()
            transport = httpx.ASGITransport(app=app_module.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://market.test", follow_redirects=False) as client:
                # kirmagan — kirish sahifasiga
                resp = await client.get("/retail-admin/ai")
                self.assertEqual(resp.status_code, 303)
                self.assertIn("/login", resp.headers["location"])
                # omborchi: sahifa ochiladi (ilgari bu bo'lim unga yopiq edi), sozlama tugmasi ishlamaydi
                client.cookies.update(self.cookies["wh"])
                resp = await client.get("/retail-admin/ai")
                self.assertEqual(resp.status_code, 200)
                self.assertIn('"role_label": "Omborchi"', resp.text)
                self.assertIn('"can_manage": false', resp.text)
                self.assertIn("MX Agent", resp.text)
                denied = await client.post("/retail-admin/ai/providers/save", json={"kind": "openai", "api_key": "k", "model": "m"})
                self.assertEqual(denied.status_code, 403)
                script = Script([("run_sql", {"sql": "SELECT sum(quantity) FROM stocks"}), ("run_sql", {"sql": "SELECT * FROM customers"})],
                                "Omborda 7 dona. Mijozlar sizga yopiq.")
                with patch.object(providers, "complete", script), patch.object(providers, "stream", script.stream):
                    resp = await client.post("/retail-admin/ai/send", json={"text": "Omborda nechta?"})
                self.assertEqual(resp.status_code, 200)
                self.assertTrue(resp.headers["content-type"].startswith("application/x-ndjson"))
                self.assertNotIn("content-encoding", resp.headers)          # oqim siqilmaydi — jonli keladi
                events = [json.loads(line) for line in resp.text.splitlines() if line.strip()]
                self.assertEqual([e["type"] for e in events], ["chat", "user", "thinking", "step", "step", "thinking", "delta", "delta", "assistant", "done"])
                self.assertEqual(events[3]["detail"]["rows"], [["7.000"]])
                self.assertTrue(events[4]["error"])
                self.assertEqual(script.calls[0]["cfg"].api_key, "sk-test-key-0001")
                chat_id = events[0]["chat_id"]
                view = (await client.get(f"/retail-admin/ai/chats/{chat_id}")).json()
                self.assertEqual([i["type"] for i in view["items"]], ["user", "step", "step", "assistant"])
                # admin shu suhbatni ko'rmaydi
                client.cookies.clear()
                client.cookies.update(self.cookies["admin"])
                self.assertEqual((await client.get(f"/retail-admin/ai/chats/{chat_id}")).status_code, 404)

    for _name in [n for n in dir(M.CustomerPaymentsPageTests) if n.startswith("test_")]:
        setattr(AiChatTests, _name, None)


if __name__ == "__main__":
    unittest.main()
