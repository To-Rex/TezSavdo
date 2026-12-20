"""MX Agent kengaytmalari: oqimli javob, sarf va cheklovlar, maxfiylik rejimi, saqlangan so'rovlar, Excel eksport,
diagrammalar, rejali hisobot va kuzatuv, tekshiruv sahifasi, ommaviy tasdiq, fayl biriktirish.

Haqiqiy AI provayderlarga so'rov YUBORILMAYDI: javoblar soxta transport / skript bilan beriladi.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_ai_chat_plus.py' -v
"""
import asyncio
import io
import json
import os
import unittest
from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import unquote

import httpx

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


def _run(coro):
    return asyncio.run(coro)


async def _collect(gen):
    return [x async for x in gen]


# =========================================================================== oqim (bazasiz, soxta transport)

class StreamingAdapterTests(unittest.TestCase):
    def setUp(self):
        from apps.ai_chat import providers

        self.P = providers
        self.seen = []
        self.addCleanup(lambda: providers.TEST_TRANSPORT.update({"httpx": None, "httpx2": None}))
        log = patch.object(providers, "_log", lambda *a, **k: None)
        log.start()
        self.addCleanup(log.stop)
        self.tools = [providers.ToolSpec("run_sql", "SQL", {"type": "object", "properties": {"sql": {"type": "string"}}, "required": ["sql"]})]

    def sse(self, chunks, done=True):
        return ("".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + ("data: [DONE]\n\n" if done else "")).encode()

    def test_openai_stream_text_tool_call_usage_and_reasoning(self):
        chunks = [{"model": "m1", "choices": [{"delta": {"role": "assistant", "reasoning_content": "o'y"}}]},
                  {"choices": [{"delta": {"content": "Sa"}}]}, {"choices": [{"delta": {"content": "lom"}}]},
                  {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c1", "type": "function",
                                                          "function": {"name": "run_sql", "arguments": "{\"sql\":"}}]}}]},
                  {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": " \"SELECT 1\"}"}}]}, "finish_reason": "tool_calls"}]},
                  {"choices": [], "usage": {"prompt_tokens": 11, "completion_tokens": 4, "prompt_tokens_details": {"cached_tokens": 8}}}]

        def handler(request):
            self.seen.append(json.loads(request.content))
            return httpx.Response(200, content=self.sse(chunks), headers={"content-type": "text/event-stream"})
        self.P.TEST_TRANSPORT["httpx"] = httpx.MockTransport(handler)
        cfg = self.P.ProviderConfig(kind="deepseek", api_key="k", model="deepseek-v4-pro", id=4)
        parts = _run(_collect(self.P.stream(cfg, "S", [{"role": "user", "text": "hi"}], self.tools)))
        self.assertEqual(parts[:-1], ["Sa", "lom"])                                   # matn kelishi bilan
        done = parts[-1]
        self.assertEqual((done.text, done.usage, done.model, done.stop), ("Salom", {"input": 11, "output": 4, "cached": 8}, "m1", "tool_calls"))
        self.assertEqual([(c.id, c.name, c.args) for c in done.tool_calls], [("c1", "run_sql", {"sql": "SELECT 1"})])
        self.assertEqual(done.raw["reasoning_content"], "o'y")                         # DeepSeek: keyingi so'rovda qaytariladi
        self.assertEqual((self.seen[0]["stream"], self.seen[0]["stream_options"]), (True, {"include_usage": True}))

    def test_provider_without_streaming_falls_back_to_a_plain_request(self):
        def handler(request):
            body = json.loads(request.content)
            self.seen.append(bool(body.get("stream")))
            if body.get("stream"):
                return httpx.Response(400, json={"error": {"message": "stream is not supported"}})
            return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "oddiy javob"}}]})
        self.P.TEST_TRANSPORT["httpx"] = httpx.MockTransport(handler)
        cfg = self.P.ProviderConfig(kind="custom", api_key="k", model="m", base_url="https://llm.example/v1")
        parts = _run(_collect(self.P.stream(cfg, "S", [{"role": "user", "text": "hi"}], [])))
        self.assertEqual((self.seen, len(parts), parts[0].text), ([True, False], 1, "oddiy javob"))
        # oqim o'rniga oddiy JSON qaytargan provayder ham ishlaydi; kalit xatosi qayta urinilmaydi
        self.P.TEST_TRANSPORT["httpx"] = httpx.MockTransport(lambda r: httpx.Response(200, json={
            "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "json"}}]}))
        self.assertEqual(_run(_collect(self.P.stream(cfg, "S", [{"role": "user", "text": "hi"}], [])))[-1].text, "json")
        calls = []

        def unauthorized(request):
            calls.append(1)
            return httpx.Response(401, json={"error": {"message": "bad key"}})
        self.P.TEST_TRANSPORT["httpx"] = httpx.MockTransport(unauthorized)
        with self.assertRaises(self.P.ProviderError) as ctx:
            _run(_collect(self.P.stream(cfg, "S", [{"role": "user", "text": "hi"}], [])))
        self.assertIn("API kaliti noto'g'ri", str(ctx.exception))
        self.assertEqual(len(calls), 1)

    def test_gemini_stream_merges_parts_and_sends_images(self):
        chunks = [{"candidates": [{"content": {"parts": [{"text": "Bir "}]}}]},
                  {"candidates": [{"content": {"parts": [{"text": "ikki"}, {"functionCall": {"name": "run_sql", "args": {"sql": "SELECT 2"}},
                                                                             "thoughtSignature": "SG"}]}, "finishReason": "STOP"}],
                   "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 3, "thoughtsTokenCount": 2, "cachedContentTokenCount": 4}}]

        def handler(request):
            self.seen.append((str(request.url), json.loads(request.content)))
            return httpx.Response(200, content=self.sse(chunks, done=False), headers={"content-type": "text/event-stream"})
        self.P.TEST_TRANSPORT["httpx"] = httpx.MockTransport(handler)
        cfg = self.P.ProviderConfig(kind="gemini", api_key="k", model="gemini-2.5-flash")
        message = {"role": "user", "text": "bu nima?", "images": [{"mime": "image/jpeg", "data": "QUJD"}]}
        parts = _run(_collect(self.P.stream(cfg, "S", [message], self.tools)))
        done = parts[-1]
        self.assertEqual((parts[:-1], done.text, done.usage), (["Bir ", "ikki"], "Bir ikki", {"input": 5, "output": 5, "cached": 4}))
        self.assertRegex(done.tool_calls[0].id, r"^g1_run_sql_[0-9a-f]{8}$")           # id suhbat ichida takrorlanmaydi
        self.assertEqual(done.raw, [{"text": "Bir ikki"}, {"functionCall": {"name": "run_sql", "args": {"sql": "SELECT 2"}}, "thoughtSignature": "SG"}])
        url, body = self.seen[0]
        self.assertTrue(url.endswith("/models/gemini-2.5-flash:streamGenerateContent?alt=sse"))
        self.assertEqual(body["contents"][0]["parts"], [{"inline_data": {"mime_type": "image/jpeg", "data": "QUJD"}}, {"text": "bu nima?"}])

    def test_claude_stream_through_the_official_sdk(self):
        import httpx2

        events = [
            {"type": "message_start", "message": {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "content": [],
                                                  "stop_reason": None, "stop_sequence": None,
                                                  "usage": {"input_tokens": 9, "output_tokens": 1, "cache_read_input_tokens": 700,
                                                            "cache_creation_input_tokens": 120}}},
            {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": "", "signature": ""}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "signature_delta", "signature": "SIG"}},
            {"type": "content_block_stop", "index": 0},
            {"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}},
            {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": "Hozir "}},
            {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": "tekshiraman"}},
            {"type": "content_block_stop", "index": 1},
            {"type": "content_block_start", "index": 2, "content_block": {"type": "tool_use", "id": "toolu_1", "name": "run_sql", "input": {}}},
            {"type": "content_block_delta", "index": 2, "delta": {"type": "input_json_delta", "partial_json": "{\"sql\": \"SELECT"}},
            {"type": "content_block_delta", "index": 2, "delta": {"type": "input_json_delta", "partial_json": " 1\"}"}},
            {"type": "content_block_stop", "index": 2},
            {"type": "message_delta", "delta": {"stop_reason": "tool_use", "stop_sequence": None}, "usage": {"output_tokens": 21}},
            {"type": "message_stop"}]
        body = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()

        def handler(request):
            self.seen.append(json.loads(request.content))
            return httpx2.Response(200, content=body, headers={"content-type": "text/event-stream"})
        self.P.TEST_TRANSPORT["httpx2"] = httpx2.MockTransport(handler)
        message = {"role": "user", "text": "nechta?", "images": [{"mime": "image/jpeg", "data": "QUJD"}]}
        for model, fallbacks in (("claude-opus-5-5", "default"), ("claude-haiku-5-5", None)):
            cfg = self.P.ProviderConfig(kind="anthropic", api_key="sk-ant", model=model, id=9)
            parts = _run(_collect(self.P.stream(cfg, "SYS", [message], self.tools)))
            done = parts[-1]
            self.assertEqual(parts[:-1], ["Hozir ", "tekshiraman"])
            self.assertEqual([(c.id, c.name, c.args) for c in done.tool_calls], [("toolu_1", "run_sql", {"sql": "SELECT 1"})])
            # kirish — jami (keshlanmagan 9 + keshga yozilgan 120 + keshdan o'qilgan 700)
            self.assertEqual((done.usage, [b["type"] for b in done.raw]),
                             ({"input": 829, "output": 21, "cached": 700, "cache_write": 120}, ["thinking", "text", "tool_use"]))
            sent = self.seen[-1]
            self.assertEqual((sent["stream"], sent.get("fallbacks")), (True, fallbacks))
            self.assertEqual(sent["messages"][0]["content"][0], {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "QUJD"}})
            self.assertNotIn("eager_input_streaming", sent["tools"][0])              # argumentlar server tekshirgan holda keladi
            self.assertEqual(sent["system"], [{"type": "text", "text": "SYS", "cache_control": {"type": "ephemeral"}}])
            self.assertEqual(sent["cache_control"], {"type": "ephemeral"})
        proxied = self.P.ProviderConfig(kind="anthropic", api_key="sk-ant", model="claude-haiku-5-5", base_url="https://proxy.example")
        _run(_collect(self.P.stream(proxied, "SYS", [message], self.tools)))
        self.assertNotIn("cache_control", self.seen[-1])                               # proksi orqali — faqat aniq belgi
        self.assertEqual(self.seen[-1]["system"][0]["cache_control"], {"type": "ephemeral"})

    def test_deepseek_reports_cache_hits_in_its_own_field(self):
        self.P.TEST_TRANSPORT["httpx"] = httpx.MockTransport(lambda r: httpx.Response(200, json={
            "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "ok"}}],
            "usage": {"prompt_tokens": 900, "completion_tokens": 20, "prompt_cache_hit_tokens": 640, "prompt_cache_miss_tokens": 260}}))
        cfg = self.P.ProviderConfig(kind="deepseek", api_key="k", model="deepseek-flash")
        self.assertEqual(_run(self.P.complete(cfg, "S", [{"role": "user", "text": "x"}], [])).usage, {"input": 900, "output": 20, "cached": 640})

    def test_openai_message_with_an_image(self):
        cfg = self.P.ProviderConfig(kind="openai", api_key="k", model="gpt-5")
        out = self.P.openai_messages(cfg, "S", [{"role": "user", "text": "bu nima?", "images": [{"mime": "image/jpeg", "data": "QUJD"}]}])
        self.assertEqual(out[1]["content"], [{"type": "text", "text": "bu nima?"},
                                             {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,QUJD"}}])


# =========================================================================== yordamchi modullar (bazasiz)

class HelperUnitTests(unittest.TestCase):
    def test_prices_and_limits_have_no_default_restriction(self):
        from apps.ai_chat import providers, usage

        self.assertEqual(usage.clean_limits(None), {"user_daily_tokens": 0, "user_monthly_tokens": 0, "user_monthly_cost": 0.0,
                                                    "company_monthly_tokens": 0, "company_monthly_cost": 0.0, "users": {}})
        self.assertFalse(usage.has_limits(usage.clean_limits({})))                    # standart — cheklov yo'q
        lim = usage.clean_limits({"user_daily_tokens": "100 000", "user_monthly_cost": "-3", "users": {"7": {"daily_tokens": 5}, "x": {}}})
        self.assertEqual((lim["user_daily_tokens"], lim["user_monthly_cost"], lim["users"]), (100000, 0.0, {"7": {"daily_tokens": 5, "monthly_tokens": 0}}))
        self.assertEqual(usage.user_limits(lim, 7), (5, 0, 0.0))                       # o'z chegarasi umumiysi o'rnida
        self.assertEqual(usage.user_limits(lim, 8), (100000, 0, 0.0))
        claude = providers.ProviderConfig(kind="anthropic", api_key="k", model="claude-opus-5-5")
        self.assertEqual(usage.cost_of(claude, 1_000_000, 1_000_000), Decimal("24.000000"))
        own = providers.ProviderConfig(kind="openai", api_key="k", model="gpt-x", price_in=Decimal("2"), price_out=Decimal("10"))
        self.assertEqual(usage.cost_of(own, 1000, 500), Decimal("0.007000"))
        self.assertIsNone(usage.cost_of(providers.ProviderConfig(kind="openai", api_key="k", model="gpt-x"), 10, 10))   # narx noma'lum
        self.assertEqual((usage.fmt_cost(0.0123), usage.fmt_cost(12.5), usage.fmt_cost(None), usage.fmt_tokens(1234567)),
                         ("$0.0123", "$12.50", "—", "1 234 567"))
        start, end, key = usage.period_of("prev", now=datetime(2026, 11, 13, 10))
        self.assertEqual((start, end, key), (datetime(2026, 10, 1), datetime(2026, 11, 1), "prev"))
        self.assertEqual(usage.period_of("custom", "2026-11-01", "2026-11-03")[:2], (datetime(2026, 11, 1), datetime(2026, 11, 4)))
        self.assertEqual(usage.period_of("custom", "x", "y")[2], "month")

    def test_cached_tokens_are_billed_cheaper_when_the_price_is_known(self):
        from apps.ai_chat import providers, usage

        claude = providers.ProviderConfig(kind="anthropic", api_key="k", model="claude-opus-5-5")
        # 1 mln kirish: 100 ming yangi ($4) + 800 ming keshdan ($0.20) + 100 ming keshga yozildi ($4 × 1.25)
        self.assertEqual(usage.cost_of(claude, 1_000_000, 0, cached_tokens=800_000, cache_write_tokens=100_000), Decimal("1.060000"))
        self.assertEqual(usage.cost_of(claude, 1_000_000, 0), Decimal("4.000000"))
        own = providers.ProviderConfig(kind="deepseek", api_key="k", model="deepseek-flash", price_in=Decimal("0.5"), price_out=Decimal("2"),
                                       price_cache=Decimal("0.05"))
        self.assertEqual(usage.cost_of(own, 1_000_000, 0, cached_tokens=600_000), Decimal("0.230000"))
        unknown = providers.ProviderConfig(kind="deepseek", api_key="k", model="deepseek-flash", price_in=Decimal("0.5"), price_out=Decimal("2"))
        self.assertEqual(usage.cost_of(unknown, 1_000_000, 0, cached_tokens=600_000), Decimal("0.500000"))   # kesh narxi noma'lum — kirish narxida
        deploy = providers.ProviderConfig(kind="deploy", api_key="k", model="zai-org/glm-5.3-flash")
        self.assertIsNone(usage.cache_price_of(deploy))
        self.assertEqual(usage.cost_of(claude, 100, 0, cached_tokens=900), Decimal("0.000020"))               # buzuq son hisobni buzmaydi

    def test_knowledge_map_is_role_scoped_compact_and_stable(self):
        from apps.ai_chat import agent, knowledge
        from apps.ai_chat.scope import Scope
        from apps.user.models import UserType

        mk = lambda t, name="u", uid=1: Scope.of(SimpleNamespace(id=uid, username=name, user_type=t, admin_sections=None, company_id=1))   # noqa: E731
        wh, admin = knowledge.schema_map(mk(UserType.WAREHOUSE)), knowledge.schema_map(mk(UserType.ADMIN))
        # omborchi: o'z bo'limlari — ustunlar, bog'lanishlar va enum qiymatlari bilan; boshqa rol tuzilmasi berilmaydi
        self.assertIn("stocks: product_id→products, warehouse_id→warehouses, quantity num", wh)
        self.assertIn("movement_type(INCOME|SALE|RETURN|", wh)
        for hidden in ("customers:", "sales:", "users:", "customers.balance", "sale_returns"):
            self.assertNotIn(hidden, wh)
        self.assertIn("Ombor qoldig'i: stocks.quantity", wh)
        self.assertIn("status(COMPLETED|RETURNED|PARTIAL_RETURN|CANCELLED)", admin)
        self.assertIn("customers.balance manfiy bo'lsa mijoz qarzdor", admin)
        self.assertIn("sales.status <> 'CANCELLED'", admin)
        for secret in ("password", "token", "api_key"):                                 # maxfiy ustunlar xaritada yo'q
            self.assertNotIn(secret, admin)
        self.assertNotIn("kitchen_orders:", admin)                                      # oshxona — faqat jadval nomlari
        self.assertIn("kitchen_orders", admin)
        self.assertLess(len(admin), knowledge.MAX_CHARS)
        self.assertLess(len(wh), len(admin) // 2)
        # barqaror: bir xil rol — bayt-bayt bir xil matn (provayder keshi shunga tayanadi); foydalanuvchi nomi, sana yo'q
        knowledge._cache.clear()
        self.assertEqual(knowledge.schema_map(mk(UserType.ADMIN)), admin)
        first, second = agent.system_prompt(mk(UserType.ADMIN, "zzuser77", 5)), agent.system_prompt(mk(UserType.ADMIN, "qquser88", 9))
        self.assertEqual(first, second)
        self.assertNotIn("zzuser77", first)
        self.assertTrue(first.rstrip().endswith("Pul — so'mda; filial bo'yicha kesim — branch_id."))   # xarita — matn oxirida
        self.assertIn("BITTA javobda birga chaqir", first)
        self.assertIn("list_tables / describe_table ni faqat xaritada yo'q narsa kerak bo'lganda", first)
        self.assertNotEqual(agent.system_prompt(mk(UserType.WAREHOUSE)), first)

    def test_api_questions_get_an_api_map_and_a_short_answer_format(self):
        import app as app_module

        from apps.ai_chat import agent, knowledge
        from apps.ai_chat.scope import Scope
        from apps.user.models import UserType

        mk = lambda t: Scope.of(SimpleNamespace(id=1, username="u", user_type=t, admin_sections=None, company_id=1))   # noqa: E731
        api = knowledge.api_map(app_module.app)
        # 1C hujjat turlari, integratsiya manzillari va qo'llanmalar — qidirmasdan topish uchun
        for needle in ("STOCK — Qoldiq [POST/PATCH/DELETE]", "PRODUCT — Tovar [POST]", "POST /api/v1/sync/from-1c — ",
                       "get_1c_entity(code)", "get_endpoint(method, path)", "1c — TezSavdo Retail ↔ 1C integratsiya API", "[1C sinxronizatsiya]"):
            self.assertIn(needle, api)
        self.assertLess(len(api), 12000)
        self.assertEqual(knowledge.api_map(app_module.app), api)                        # barqaror (kesh)
        self.assertEqual(knowledge.api_map(None), "")
        admin = agent.system_prompt(mk(UserType.ADMIN), app_module.app)
        for needle in ("API SAVOLLARI (dasturchilar: 1C, kassa, mobil ilova, integratsiya)", "minimal ishlaydigan so'rov — bitta JSON blok",
                       "maxfiy EMAS", "Maydonlarni xotiradan yozma", "API XARITASI", "ISTALGAN API haqida javob ber"):
            self.assertIn(needle, admin)
        self.assertEqual(admin, agent.system_prompt(mk(UserType.ADMIN), app_module.app))
        self.assertTrue(admin.index("API SAVOLLARI") < admin.index("BILIM XARITASI —") < admin.index("API XARITASI —"))   # xaritalar — oxirida
        # «API hujjatlari» bo'limi yo'q rolga API qismi umuman berilmaydi
        wh = agent.system_prompt(mk(UserType.WAREHOUSE), app_module.app)
        self.assertNotIn("API XARITASI", wh)
        self.assertNotIn("API SAVOLLARI", wh)
        self.assertNotIn("from-1c", wh)

    def test_privacy_masks_contacts_and_names_only_when_enabled(self):
        from apps.ai_chat import privacy

        result = {"columns": ["id", "name", "phone_number", "email", "note"], "row_count": 1,
                  "rows": [[1, "Ali Valiyev", "+998901234567", "ali@mail.uz", "tel +998 90 123 45 67, karta 8600 1234 5678 9012"]]}
        self.assertEqual(privacy.apply(result, privacy.OFF), (result, []))
        masked, touched = privacy.apply(result, privacy.CONTACTS)
        self.assertEqual(touched, ["phone_number", "email"])
        self.assertEqual(masked["rows"][0], [1, "Ali Valiyev", "+9••••••67", "a•••@mail.uz", "tel +998•••••••67, karta 8600 •••• •••• 9012"])
        self.assertEqual(result["rows"][0][2], "+998901234567")                       # asl natija (sahifadagi jadval) o'zgarmaydi
        strict, touched = privacy.apply({"columns": ["full_name", "barcode"], "rows": [["Ali Valiyev", "4780012345678"]]}, privacy.STRICT)
        self.assertEqual((strict["rows"], touched), ([["A••• V•••", "4780012345678"]], ["full_name"]))      # shtrix-kod telefon emas
        logs, touched = privacy.apply({"entries": [{"customer_name": "Ali", "path": "/x", "request_body": "{\"phone\": \"998901234567\"}"}]}, privacy.STRICT)
        self.assertEqual(logs["entries"][0], {"customer_name": "A•••", "path": "/x", "request_body": "{\"phone\": \"+998•••••••67\"}"})
        self.assertEqual((privacy.level_of(None), privacy.level_of({"mask": "strict"}), privacy.level_of({"mask": "zzz"})), ("OFF", "STRICT", "OFF"))

    def test_chart_spec_is_validated(self):
        from apps.ai_chat import charts

        spec, error = charts.normalize({"type": "bar", "title": "Top", "labels": ["a", "b"], "series": [{"name": "Soni", "values": [3, "1 250"]}], "unit": "dona"})
        self.assertEqual((error, spec["series"][0]["values"], spec["unit"]), ("", [3.0, 1250.0], "dona"))
        self.assertEqual(charts.table(spec), (["Nomi", "Soni (dona)"], [["a", 3.0], ["b", 1250.0]]))
        self.assertEqual(charts.normalize({"type": "pie", "title": "x", "labels": ["a", "b"], "series": [{"name": "s", "values": [1, 3]}]})[0]["type"], "share")
        for bad, needle in (
            ({"type": "donut", "labels": ["a"], "series": [{"name": "s", "values": [1]}]}, "type noto'g'ri"),
            ({"type": "bar", "labels": ["a", "b"], "series": [{"name": "s", "values": [1]}]}, "teng emas"),
            ({"type": "bar", "labels": ["a"], "series": [{"name": "s", "values": [1]}, {"name": "t", "values": [2]}]}, "ko'pi bilan 1 ta qator"),
            ({"type": "bar", "labels": [str(i) for i in range(31)], "series": [{"name": "s", "values": list(range(31))}]}, "Juda ko'p nuqta"),
            ({"type": "share", "labels": ["a"], "series": [{"name": "s", "values": [-1]}]}, "manfiy"),
            ({"type": "column", "labels": ["a"], "series": [{"name": "s", "values": ["x"]}]}, "son bo'lmagan"),
        ):
            self.assertIn(needle, charts.normalize(bad)[1])
        self.assertEqual(charts.normalize({"type": "line", "title": "t", "labels": ["a", "b"], "series": [{"name": "s", "values": [1, None]}]})[1], "")

    def test_answer_tables_for_excel(self):
        from apps.ai_chat import agent

        md = ("Natija:\n\n| Tovar | Soni | Summa |\n|---|---:|---:|\n| **Suv 1L** | 12 | 1 250 000 |\n| Non \\| oq | 3,5 | 15 000 so'm |\n\n"
              "```\n| a | b |\n|---|---|\n| 1 | 2 |\n```\n")
        tables = agent.answer_tables(md)
        self.assertEqual(tables, [(["Tovar", "Soni", "Summa"], [["**Suv 1L**", "12", "1 250 000"], ["Non | oq", "3,5", "15 000 so'm"]])])
        self.assertEqual([[agent.table_value(c) for c in r] for r in tables[0][1]], [["Suv 1L", 12, 1250000], ["Non | oq", 3.5, "15 000 so'm"]])
        self.assertEqual((agent.table_value("0012"), agent.table_value("998901234567890123")), ("0012", "998901234567890123"))   # kod — matn

    def test_files_are_normalised_or_refused(self):
        from PIL import Image

        from apps.ai_chat import files

        raw = io.BytesIO()
        Image.new("RGBA", (3000, 1000), (255, 0, 0, 120)).save(raw, "PNG")
        item = files.ingest("../a b.PNG", raw.getvalue())
        self.assertEqual((item["name"], item["kind"], item["mime"]), ("a b.PNG", "IMAGE", "image/jpeg"))
        self.assertEqual(Image.open(io.BytesIO(item["data"])).size, (1568, 523))       # kichraytirilgan
        self.assertEqual(files.ingest("x.csv", "a;b\n1;2".encode("cp1251"))["text"], "a;b\n1;2")
        import openpyxl
        book, out = openpyxl.Workbook(), io.BytesIO()
        book.active.title = "Narxlar"
        book.active.append(["Tovar", "Narx"])
        book.active.append(["Suv", 3500])
        book.save(out)
        self.assertEqual(files.ingest("narx.xlsx", out.getvalue())["text"], "## Varaq: Narxlar\nTovar\tNarx\nSuv\t3500")
        big = files.ingest("big.txt", ("x" * (files.MAX_TEXT + 50)).encode())["text"]
        self.assertIn("fayl kesildi", big)
        for name, data, needle in (("x.pdf", b"%PDF", "qo'llanmaydi"), ("x.png", b"not an image", "ochilmadi"), ("x.txt", b"", "bo'sh"),
                                   ("x.txt", b"a" * (files.MAX_BYTES + 1), "juda katta")):
            with self.assertRaises(files.FileRefused) as ctx:
                files.ingest(name, data)
            self.assertIn(needle, str(ctx.exception))

    def test_schedule_times_and_form(self):
        from apps.ai_chat import schedules
        from apps.ai_chat.scope import Scope
        from apps.user.models import UserType

        mk = lambda **kw: SimpleNamespace(**{"kind": "REPORT", "frequency": "DAILY", "at_time": "09:00", "weekday": 0, "monthday": 1,   # noqa: E731
                                             "interval_minutes": 60, **kw})
        now = datetime(2026, 11, 13, 10, 30)                                           # juma
        self.assertEqual(schedules.next_run(mk(), now), datetime(2026, 11, 14, 9, 0))
        self.assertEqual(schedules.next_run(mk(at_time="18:00"), now), datetime(2026, 11, 13, 18, 0))
        self.assertEqual(schedules.next_run(mk(frequency="WEEKLY", weekday=0), now), datetime(2026, 11, 16, 9, 0))
        self.assertEqual(schedules.next_run(mk(frequency="WEEKLY", weekday=4), now), datetime(2026, 11, 20, 9, 0))
        self.assertEqual(schedules.next_run(mk(frequency="MONTHLY", monthday=1), now), datetime(2026, 12, 1, 9, 0))
        self.assertEqual(schedules.next_run(mk(frequency="MONTHLY", monthday=28), now), datetime(2026, 11, 28, 9, 0))
        self.assertEqual(schedules.next_run(mk(kind="MONITOR", interval_minutes=30), now), datetime(2026, 11, 13, 11, 0))
        self.assertEqual((schedules.describe(mk(frequency="WEEKLY", weekday=4)), schedules.describe(mk(kind="MONITOR", interval_minutes=180))),
                         ("har hafta, juma 09:00", "har 3 soatda"))
        scope = Scope.of(SimpleNamespace(id=1, username="u", user_type=UserType.WAREHOUSE, admin_sections=None, company_id=1))
        fields, error = schedules.clean({"kind": "report", "title": "  Kunlik   hisobot ", "prompt": "Sotuv", "at_time": "7:05", "frequency": "weekly",
                                         "weekday": "9", "telegram_chat_id": "123456789", "provider_id": "3"}, scope)
        self.assertEqual((error, fields["title"], fields["at_time"], fields["frequency"], fields["weekday"], fields["telegram_chat_id"], fields["provider_id"]),
                         ("", "Kunlik hisobot", "07:05", "WEEKLY", 6, "123456789", 3))
        # kuzatuv: oddiy rol tayyor tekshiruvni NOMI bilan tanlaydi — SQL ni yozmaydi va ko'rmaydi
        self.assertEqual(schedules.clean({"kind": "MONITOR", "title": "x", "prompt": "y"}, scope)[1], "Tayyor tekshiruvlardan birini tanlang")
        self.assertEqual(schedules.clean({"kind": "MONITOR", "title": "x", "prompt": "y", "check_sql": "SELECT count(*) FROM users"}, scope)[1],
                         "Tayyor tekshiruvlardan birini tanlang")
        picked, error = schedules.clean({"kind": "MONITOR", "preset": "out_of_stock", "check_sql": "SELECT count(*) FROM users"}, scope)
        self.assertEqual((error, picked["title"], schedules.preset_of(picked["check_sql"])), ("", "Tugagan tovarlar", "out_of_stock"))
        self.assertNotIn("users", picked["check_sql"])
        kept, error = schedules.clean({"kind": "MONITOR", "title": "x", "prompt": "y", "preset": "keep"}, scope, "SELECT count(*) FROM stocks")
        self.assertEqual((error, kept["check_sql"]), ("", "SELECT count(*) FROM stocks"))
        root = Scope.of(SimpleNamespace(id=1, username="r", user_type=UserType.SUPERADMIN, admin_sections=None, company_id=None))
        own, error = schedules.clean({"kind": "MONITOR", "title": "x", "prompt": "y", "check_sql": "SELECT count(*) FROM users"}, root)
        self.assertEqual((error, own["check_sql"]), ("", "SELECT count(*) FROM users"))
        self.assertIn("tekshiruv so'rovini", schedules.clean({"kind": "MONITOR", "title": "x", "prompt": "y"}, root)[1])
        for _key, _title, _section, _sql, prompt in schedules.PRESETS:                  # topshiriq matni formada ko'rinadi — jadval nomisiz
            for word in ("sync_queue", "sync_logs", "stocks", "jadval"):
                self.assertNotIn(word, prompt)
        self.assertIn("Telegram chat ID", schedules.clean({"title": "x", "prompt": "y", "telegram_chat_id": "@me"}, scope)[1])
        self.assertIn("nomini", schedules.clean({"prompt": "y"}, scope)[1])
        text = schedules.telegram_text(SimpleNamespace(kind="MONITOR", title="Xato <b>"), "1 < 2 & 3", Decimal("4.0000"))
        self.assertEqual(text, "<b>🔔 Kuzatuv: Xato &lt;b&gt;\nO'lchov: 4</b>\n\n1 &lt; 2 &amp; 3")

    def test_central_superadmin_never_shares_an_owner_id_with_a_company_user(self):
        from apps.ai_chat.scope import Scope, owner_id
        from apps.user.models import UserType

        central = SimpleNamespace(id=7, username="root", user_type=UserType.SUPERADMIN, company_id=None, admin_sections=None)
        local = SimpleNamespace(id=7, username="ali", user_type=UserType.ADMIN, company_id=3, admin_sections=None)
        self.assertEqual((owner_id(central), owner_id(local)), (-7, 7))
        ro = Scope.of(local).readonly()
        self.assertEqual((ro.can_act, ro.can_view("products"), ro.user_id, Scope.of(local).can_act), (False, True, 7, True))


# =========================================================================== haqiqiy baza bilan

if TEST_POSTGRES_URL:
    from tests import test_ai_chat as A          # klass nomi modulga olinmaydi — ota testlar bu yerda qayta yurmasin
    from tests import xlsx_util

    def xl(resp):
        """httpx javobi → `xlsx_util` kutadigan ko'rinish."""
        return SimpleNamespace(media_type=resp.headers["content-type"], body=resp.content, headers=resp.headers)

    class Metered(A.Script):
        """Skript provayder + token hisobi (har chaqiruv: 1000 kirish, 500 chiqish)."""

        async def __call__(self, cfg, system, messages, tools, *, keep_thinking=True):
            done = await super().__call__(cfg, system, messages, tools, keep_thinking=keep_thinking)
            done.usage = {"input": 1000, "output": 500}
            return done

    class AiChatPlusTests(A.AiChatTests):
        async def setup(self):
            from apps.ai_chat import providers
            from apps.retail_admin import di

            await self.world()
            di._current_section.set("ai")
            self.cfg = providers.ProviderConfig(kind="openai", api_key="k", model="gpt-test", id=1, title="Test",
                                                price_in=Decimal("2"), price_out=Decimal("10"))
            env = patch.dict(os.environ, {"GEMINI_API_KEY": "", "GROQ_API_KEY": ""})
            env.start()
            self.addCleanup(env.stop)

        async def provider_row(self):
            from apps.ai_chat.models import AiProvider
            from apps.apikey.service import encrypt_key

            async with self.tenancy.tenant_session(self.tid) as s:
                row = AiProvider(company_id=self.tid, kind="deploy", title="Deploy", api_key_enc=encrypt_key("sk-test-key-0001"),
                                 model="zai-org/glm-5.3-flash", is_default=True)
                s.add(row)
                await s.commit()
                return row.id

        def client(self, who="admin"):
            import app as app_module

            client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app), base_url="http://market.test", follow_redirects=False)
            client.cookies.update(self.cookies[who])
            return client

        # ---------------------------------------------------------------- sarf va cheklovlar
        async def test_usage_is_recorded_per_user_and_limits_are_optional(self):
            from apps.ai_chat import usage
            from apps.ai_chat.models import AiUsage
            from apps.ai_chat.scope import Scope
            from sqlalchemy import select

            await self.setup()
            events, chat_id = await self.play(self.adm, "Nechta tovar?", Metered([("run_sql", {"sql": "SELECT count(*) FROM products"})], "Bitta."))
            self.assertEqual(events[-2]["tokens"], 1500)                                # javob ostida ko'rinadi
            self.assertEqual((events[-1]["spent"]["today_tokens"], events[-1]["spent"]["daily_limit"]), (3000, 0))
            async with self.tenancy.tenant_session(self.tid) as s:
                rows = (await s.execute(select(AiUsage).order_by(AiUsage.id))).scalars().all()
                self.assertEqual([(r.username, r.role, r.source, r.model, r.input_tokens, r.output_tokens, r.cost, r.estimated, r.chat_id) for r in rows],
                                 [("admin", "ADMIN", "CHAT", "gpt-test", 1000, 500, Decimal("0.007000"), False, chat_id)] * 2)
                # standart holatda cheklov yo'q
                self.assertIsNone(await usage.check(s, Scope.of(self.adm)))
                await usage.set_setting(s, "limits", usage.clean_limits({"user_daily_tokens": 2000}), "admin")
                await s.commit()
                blocked = await usage.check(s, Scope.of(self.adm))
                self.assertIn("Bugungi AI limitingiz tugadi: 3 000 / 2 000 token", blocked)
                self.assertIsNone(await usage.check(s, Scope.of(self.root)))            # SUPERADMIN cheklanmaydi
                self.assertIsNone(await usage.check(s, Scope.of(self.wh_user)))         # boshqa odam o'z hisobida
            # chegaraga yetgan foydalanuvchi: model chaqirilmaydi, sababi suhbatda
            script = Metered("Javob")
            events, _ = await self.play(self.adm, "Yana savol", script)
            self.assertEqual(script.calls, [])
            self.assertIn("limitingiz tugadi", events[-2]["error"])
            # yurish o'rtasida ham: omborchi birinchi chaqiruvdan keyin chegaradan oshadi
            async with self.tenancy.tenant_session(self.tid) as s:
                await usage.set_setting(s, "limits", usage.clean_limits({"user_daily_tokens": 1200}), "admin")
                await s.commit()
            script = Metered([("list_tables", {})], "yetib kelmaydi")
            events, _ = await self.play(self.wh_user, "Jadvallar", script, who="wh")
            self.assertEqual(len(script.calls), 1)
            self.assertEqual([e["type"] for e in events], ["user", "thinking", "assistant", "done"])     # tuzilma qadami ko'rinmaydi
            self.assertIn("1 500 / 1 200 token", events[-2]["error"])
            # alohida foydalanuvchiga o'z chegarasi (0 — cheklanmaydi) va oylik summa bo'yicha kompaniya chegarasi
            async with self.tenancy.tenant_session(self.tid) as s:
                await usage.set_setting(s, "limits", usage.clean_limits({"user_daily_tokens": 1200, "users": {str(self.wh_user.id): {}}}), "admin")
                await s.commit()
                self.assertIsNone(await usage.check(s, Scope.of(self.wh_user)))
                await usage.set_setting(s, "limits", usage.clean_limits({"company_monthly_cost": "0.01"}), "admin")
                await s.commit()
                self.assertIn("Kompaniyaning shu oylik AI limiti tugadi", await usage.check(s, Scope.of(self.wh_user)))
                report = await usage.report(s, usage.day_start(), usage.day_start() + timedelta(days=1))
                self.assertEqual([(u["username"], u["tokens"], u["calls"]) for u in report["users"]], [("admin", 3000, 2), ("omborchi1", 1500, 1)])
                self.assertEqual((report["total"]["tokens"], round(report["total"]["cost"], 3), report["models"][0]["model"]), (4500, 0.021, "gpt-test"))
            # provayder token sonini bermasa — taxmin, belgisi bilan
            async with self.tenancy.tenant_session(self.tid) as s:
                await usage.set_setting(s, "limits", {}, "admin")
                await s.commit()
            await self.play(self.adm, "Salom", A.Script("Salom, yordam beraman."))
            async with self.tenancy.tenant_session(self.tid) as s:
                last = (await s.execute(select(AiUsage).order_by(AiUsage.id.desc()).limit(1))).scalar_one()
                self.assertTrue(last.estimated)
                self.assertGreater(last.input_tokens, 100)

        async def test_cache_hits_are_recorded_and_shown(self):
            from apps.ai_chat.models import AiUsage
            from sqlalchemy import select

            await self.setup()
            self.cfg.price_cache = Decimal("0.2")

            class Cached(A.Script):
                async def __call__(inner, cfg, system, messages, tools, *, keep_thinking=True):
                    done = await A.Script.__call__(inner, cfg, system, messages, tools, keep_thinking=keep_thinking)
                    done.usage = {"input": 5000, "output": 100, "cached": 4000 if len(inner.calls) > 1 else 0}
                    return done

            script = Cached([("run_sql", {"sql": "SELECT count(*) FROM products"})], "Bitta.")
            await self.play(self.adm, "Nechta tovar?", script)
            # ikkala chaqiruvda system matni (bilim xaritasi bilan) bayt-bayt bir xil va tarix faqat oxiriga qo'shilgan
            self.assertEqual(script.calls[0]["system"], script.calls[1]["system"])
            self.assertIn("BILIM XARITASI", script.calls[0]["system"])
            self.assertEqual(script.calls[1]["messages"][:1], script.calls[0]["messages"])
            self.assertEqual(script.calls[0]["tools"], script.calls[1]["tools"])
            async with self.tenancy.tenant_session(self.tid) as s:
                rows = (await s.execute(select(AiUsage).order_by(AiUsage.id))).scalars().all()
                self.assertEqual([(r.input_tokens, r.cached_tokens) for r in rows], [(5000, 0), (5000, 4000)])
                # 1-chaqiruv: 5000×$2 + 100×$10; 2-chaqiruv: 1000×$2 + 4000×$0.2 + 100×$10 (1 mln tokenga)
                self.assertEqual([r.cost for r in rows], [Decimal("0.011000"), Decimal("0.003800")])
            async with self.client() as client:
                page = await client.get("/retail-admin/ai/usage")
                self.assertIn("40%", page.text)
                self.assertIn("Kirish keshdan o‘qildi (4 000 token)", page.text)

        async def test_a_1c_developer_question_goes_straight_to_the_document(self):
            """API savoli: model xaritadan turni topib, hujjatni bitta chaqiruvda oladi — qidiruv qadamlarisiz."""
            await self.setup()
            answer = ("`POST /api/v1/sync/from-1c` — qoldiqni yuboradi.\n\n```json\n{\"entity_type\": \"STOCK\", \"items\": []}\n```\n\n"
                      "Muhim: `product_external_id`, `warehouse_external_id` va `quantity` majburiy.")
            script = A.Script([("get_1c_entity", {"code": "STOCK"})], answer)
            events, _ = await self.play(self.adm, "1C dan qoldiqni qanday yuboraman?", script)
            self.assertEqual(len(script.calls), 2)
            system = script.calls[0]["system"]
            self.assertIn("STOCK — Qoldiq [POST/PATCH/DELETE]", system)                  # tur xaritada tayyor
            self.assertIn("API SAVOLLARI", system)
            doc = json.loads(script.calls[1]["messages"][-1]["content"])
            self.assertEqual((doc["code"], doc["title"]), ("STOCK", "Qoldiq"))
            self.assertIn("product_external_id", json.dumps(doc["keys"], ensure_ascii=False))
            self.assertIn("POST", doc["examples"])
            step = next(e for e in events if e["type"] == "step")
            self.assertEqual((step["tool"], step["error"]), ("get_1c_entity", False))    # API hujjati qadami ko'rinadi (maxfiy emas)
            final = events[-2]
            self.assertIn("<pre>", final["html"])
            self.assertIn("entity_type", final["html"])
            async with self.client() as client:
                self.assertIn("aic-code", (await client.get("/retail-admin/ai")).text)   # kod blokida «Nusxa» tugmasi
            # omborchi: API vositalari ham, xaritasi ham yo'q
            script = A.Script("Bu savol bo'yicha ma'lumotim yo'q.")
            await self.play(self.wh_user, "from-1c qanday ishlaydi?", script, who="wh")
            self.assertNotIn("get_1c_entity", script.calls[0]["tools"])
            self.assertNotIn("API XARITASI", script.calls[0]["system"])

        # ---------------------------------------------------------------- javobni to'xtatish
        async def test_a_running_answer_can_be_stopped(self):
            from apps.ai_chat import agent, providers
            from apps.ai_chat.models import AiChat, AiMessage, AiUsage
            from sqlalchemy import select

            await self.setup()
            state = {"cancelled": 0, "calls": 0}

            def slow(pieces):
                """Provayder: bo'laklarni beradi, keyin javobni tugatmay «osilib» qoladi (uzun generatsiya)."""
                async def stream(cfg, system, messages, tools, *, keep_thinking=True):
                    state["calls"] += 1
                    state["messages"] = [dict(m) for m in messages]
                    try:
                        for piece in pieces:
                            yield piece
                        await asyncio.Event().wait()
                    except asyncio.CancelledError:
                        state["cancelled"] += 1          # ulanish yopildi — provayder generatsiyani to'xtatadi
                        raise
                return stream

            async def run(text, stream, chat_id=None, on_event=None):
                with patch.object(providers, "stream", stream):
                    async with self.tenancy.tenant_session(self.tid) as store, self.tenancy.tenant_session(self.tid) as work:
                        chat = (await store.execute(select(AiChat).where(AiChat.id == chat_id))).scalar_one() if chat_id else await self.new_chat(store, self.adm)
                        events = []
                        async for event in agent.run(self.ctx(self.adm, work), store, chat, self.cfg, text):
                            events.append(event)
                            if on_event:
                                on_event(event, chat.id)
                        return events, chat.id

            # 1) javob oqib kelayotganda to'xtatish: shu paytgacha kelgan matn saqlanadi
            def stop_on_delta(event, cid):
                if event["type"] == "delta" and event["text"] == "ikki ":
                    self.assertTrue(agent.request_stop(self.tid, cid))
            events, chat_id = await asyncio.wait_for(run("Uzun hisobot yoz", slow(["Bir ", "ikki "]), on_event=stop_on_delta), 10)
            self.assertEqual([e["type"] for e in events], ["user", "thinking", "delta", "delta", "assistant", "done"])
            halted = events[-2]
            self.assertEqual((halted["text"], halted["stopped"], halted["error"]), ("Bir ikki", True, None))
            self.assertEqual(state["cancelled"], 1)
            self.assertFalse(agent.request_stop(self.tid, chat_id))                      # yurish tugagan — to'xtatadigan narsa yo'q
            async with self.tenancy.tenant_session(self.tid) as s:
                last = (await s.execute(select(AiMessage).where(AiMessage.chat_id == chat_id).order_by(AiMessage.id.desc()).limit(1))).scalar_one()
                self.assertEqual((last.role, last.content, last.error), ("assistant", "Bir ikki", agent.STOPPED))
                spent = (await s.execute(select(AiUsage).order_by(AiUsage.id.desc()).limit(1))).scalar_one()
                self.assertTrue(spent.estimated)                                         # oqim uzildi — sarf taxmin qilinadi
                self.assertGreater(spent.input_tokens, 100)
                view = await agent.render_chat(s, chat_id)
                self.assertEqual((view[-1]["stopped"], view[-1]["text"]), (True, "Bir ikki"))

            # 2) provayder hali hech narsa yubormagan («o'ylayapti») — baribir darhol to'xtaydi
            asyncio.get_running_loop().call_later(0.1, agent.request_stop, self.tid, chat_id)
            events, _ = await asyncio.wait_for(run("Yana", slow([]), chat_id=chat_id), 10)
            self.assertEqual([e["type"] for e in events], ["user", "thinking", "assistant", "done"])
            self.assertEqual((events[-2]["text"], events[-2]["stopped"]), ("", True))
            self.assertEqual(state["cancelled"], 2)
            # keyingi savolda tarix butun: to'xtatilgan qisman javob ham boradi, bo'sh to'xtatilgani — yo'q
            self.assertEqual([(m["role"], m.get("text")) for m in state["messages"]],
                             [("user", "Uzun hisobot yoz"), ("assistant", "Bir ikki"), ("user", "Yana")])

            # 3) vositalar bajarilayotganda to'xtatish: qolgan chaqiruvlar bajarilmaydi, lekin natijasiz ham qolmaydi
            script = A.Script([("run_sql", {"sql": "SELECT count(*) FROM products"}), ("run_sql", {"sql": "SELECT count(*) FROM stocks"}),
                               ("admin_action", {"path": "/retail-admin/catalog/brand", "form": {"name": "Nestle"}, "reason": "x"})], "yetib kelmaydi")

            def stop_on_step(event, cid):
                if event["type"] == "step":
                    agent.request_stop(self.tid, cid)
            events, chat2 = await asyncio.wait_for(run("Sanab ber", script.stream, on_event=stop_on_step), 10)
            self.assertEqual([e["type"] for e in events], ["user", "thinking", "step", "assistant", "done"])
            self.assertEqual((events[-2]["stopped"], events[-1]["waiting"], len(script.calls)), (True, False, 1))
            follow = A.Script("Davom etaman.")
            events, _ = await run("Davom et", follow.stream, chat_id=chat2)
            sent = follow.calls[0]["messages"]
            self.assertEqual([m["role"] for m in sent], ["user", "assistant", "tool", "tool", "tool", "user"])
            self.assertEqual([json.loads(m["content"]).get("status") for m in sent[3:5]], ["stopped_by_user", "stopped_by_user"])
            async with self.tenancy.tenant_session(self.tid) as s:
                from apps.ai_chat.models import AiAction
                self.assertEqual((await s.execute(select(AiAction))).scalars().all(), [])   # to'xtatilgan amal taklif ham qilinmadi
                shown = [i["type"] for i in await agent.render_chat(s, chat2)]
                self.assertEqual(shown, ["user", "step", "assistant", "user", "assistant"])   # «to'xtatildi» natijalari sahifada yo'q

            # 4) sahifa yo'li: javob ketmayotgan bo'lsa running=false; begona suhbat — 404; tugma sahifada bor
            async with self.client() as client:
                self.assertEqual((await client.post(f"/retail-admin/ai/chats/{chat_id}/stop")).json(), {"ok": True, "running": False})
                page = (await client.get("/retail-admin/ai")).text
                for needle in ("function stopRun()", "To‘xtatish (Esc)", "ICON.stop"):
                    self.assertIn(needle, page)
            async with self.client("wh") as client:
                self.assertEqual((await client.post(f"/retail-admin/ai/chats/{chat_id}/stop")).status_code, 404)

        # ---------------------------------------------------------------- maxfiylik rejimi
        async def test_privacy_mode_masks_what_goes_to_the_model_not_what_the_user_sees(self):
            from apps.ai_chat import usage
            from apps.customer.models import Customer

            await self.setup()
            async with self.tenancy.tenant_session(self.tid) as s:
                s.add(Customer(name="Ali Valiyev", phone_number="+998901234567", company_id=self.tid))
                await s.commit()
            sql = "SELECT name, phone_number FROM customers ORDER BY id"
            script = A.Script([("run_sql", {"sql": sql})], "Bitta mijoz.")
            events, _ = await self.play(self.adm, "Mijozlar", script)
            self.assertIn("+998901234567", script.calls[1]["messages"][-1]["content"])       # rejim o'chiq — o'zgarmagan
            async with self.tenancy.tenant_session(self.tid) as s:
                await usage.set_setting(s, "privacy", {"mask": "STRICT"}, "admin")
                await s.commit()
            script = A.Script([("run_sql", {"sql": sql})], "Bitta mijoz.")
            events, _ = await self.play(self.adm, "Mijozlar", script)
            sent = script.calls[1]["messages"][-1]["content"]
            self.assertNotIn("901234567", sent)
            self.assertNotIn("Valiyev", sent)                                            # odamlar jadvali: `name` ham ism
            self.assertIn("A••• V•••", sent)
            step = next(e for e in events if e["type"] == "step")
            self.assertEqual(step["detail"]["rows"][-1], ["Ali Valiyev", "+998901234567"])     # foydalanuvchi haqiqiysini ko'radi
            self.assertEqual(step["detail"]["masked"], ["name", "phone_number"])
            # tovar nomi — ism emas: niqoblanmaydi
            script = A.Script([("run_sql", {"sql": "SELECT name FROM products"})], "Suv.")
            await self.play(self.adm, "Tovarlar", script)
            self.assertIn("Suv 1L", script.calls[1]["messages"][-1]["content"])

        # ---------------------------------------------------------------- diagramma va Excel
        async def test_chart_and_excel_exports(self):
            await self.setup()
            chart = {"type": "bar", "title": "Qoldiq", "labels": ["Suv 1L"], "series": [{"name": "Soni", "values": [7]}], "unit": "dona"}
            answer = "Omborda:\n\n| Tovar | Soni |\n|---|---:|\n| Suv 1L | 7 |\n"
            script = A.Script([("run_sql", {"sql": "SELECT name, id FROM products ORDER BY id"})], [("show_chart", chart)],
                              [("show_chart", {"type": "bar", "title": "x", "labels": ["a", "b"], "series": [{"name": "s", "values": [1]}]})], answer)
            events, chat_id = await self.play(self.adm, "Qoldiqni diagrammada ko'rsat", script)
            steps = [e for e in events if e["type"] == "step"]
            self.assertEqual(steps[1]["detail"]["chart"], {**chart, "series": [{"name": "Soni", "values": [7.0]}]})
            self.assertEqual(json.loads(script.calls[2]["messages"][-1]["content"])["status"], "shown")
            self.assertTrue(steps[2]["error"])                                           # buzuq diagramma — modelga xato qaytadi
            final = events[-2]
            self.assertEqual((final["type"], final["tables"]), ("assistant", 1))
            async with self.client() as client:
                page = await client.get("/retail-admin/ai")
                self.assertIn("window.MXChart", page.text)
                # yon panel: MX Agent — «Bosh sahifa» ostida, eng yuqorida, bir marta
                nav = page.text
                self.assertEqual(nav.count('title="MX Agent"'), 1)
                self.assertTrue(nav.index('title="Bosh sahifa"') < nav.index('title="MX Agent"') < nav.index('title="Tovarlar"'))
                self.assertLess(nav.index('title="MX Agent"'), nav.index('<div class="sect">'))
                for needle in ('id="aic-file"', 'id="aic-prm-dlg"', 'id="aic-batch"', "/retail-admin/ai/schedules", '"upload": {"accept"'):
                    self.assertIn(needle, page.text)
                # Excel o'zi chiqmaydi: javob jadvali, o'qish qadami va diagrammada tugma yo'q — faqat so'ralganda fayl kartasi
                for gone in ("aic-tx", "Excel — to‘liq natija", "exportUrl: item.id"):
                    self.assertNotIn(gone, page.text)
                self.assertIn("function addFile(item)", page.text)
                # suhbatni qayta ochganda ham: o'qish qadami betaraf, SQL yo'q; Excel ishlayveradi
                view = (await client.get(f"/retail-admin/ai/chats/{chat_id}")).json()
                first = next(i for i in view["items"] if i["type"] == "step")
                self.assertEqual((first["summary"], first["exportable"], "sql" in first["detail"]), ("Ma'lumot olindi — 1 qator", True, False))
                self.assertNotIn("products", json.dumps(view["items"], ensure_ascii=False))
                # yashirin elementlar haqiqatan yashirin: ommaviy tasdiq paneli faqat ≥2 amal kutayotganda chiqadi
                self.assertIn('class="aic-batch" id="aic-batch" hidden', page.text)
                self.assertIn(".aic [hidden],.aic-dlg [hidden]{display:none!important}", page.text)
                self.assertIn("bar.hidden = n < 2 || busy;", page.text)
                # o'qilgan natija — to'liq, qayta bajarilib
                resp = await client.get(f"/retail-admin/ai/steps/{steps[0]['id']}/export")
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(xlsx_util.table(xl(resp)), [["name", "id"], ["Suv 1L", self.product_id]])
                resp = await client.get(f"/retail-admin/ai/steps/{steps[1]['id']}/export")       # diagramma ma'lumoti
                self.assertEqual(xlsx_util.table(xl(resp)), [["Nomi", "Soni (dona)"], ["Suv 1L", 7]])
                resp = await client.get(f"/retail-admin/ai/messages/{final['id']}/export?table=0")
                self.assertEqual(xlsx_util.table(xl(resp)), [["Tovar", "Soni"], ["Suv 1L", 7]])
                self.assertEqual((await client.get(f"/retail-admin/ai/messages/{final['id']}/export?table=3")).status_code, 404)
                self.assertEqual((await client.get(f"/retail-admin/ai/steps/{steps[2]['id']}/export")).status_code, 404)
            async with self.client("wh") as client:                                      # begona suhbat qadami — yo'q
                self.assertEqual((await client.get(f"/retail-admin/ai/steps/{steps[0]['id']}/export")).status_code, 404)
                self.assertEqual((await client.get(f"/retail-admin/ai/messages/{final['id']}/export")).status_code, 404)

        async def test_excel_is_made_only_when_the_user_asks_for_it(self):
            from apps.ai_chat import agent, tools
            from apps.ai_chat.scope import Scope

            await self.setup()
            scope = Scope.of(self.wh_user)
            prompt = agent.system_prompt(scope)
            for needle in ("QISQA, LO'NDA, TUSHUNARLI", "1–3 jumla yetarli", "FAQAT foydalanuvchi o'zi so'raganda", "taklif ham qilma"):
                self.assertIn(needle, prompt)
            spec = next(t for t in tools.specs(scope) if t.name == "export_excel")
            self.assertIn("FAQAT foydalanuvchi aniq so'raganda", spec.description)
            # so'ralganda: so'rov bilan — fayl yuklab olinayotganda to'liq yig'iladi
            sql = 'SELECT warehouse_id AS "Ombor", quantity AS "Qoldiq" FROM stocks ORDER BY id'
            script = A.Script([("export_excel", {"title": "Ombor qoldig'i", "sql": sql}),
                               ("export_excel", {"title": "Mijozlar", "sql": "SELECT name FROM customers"}),
                               ("export_excel", {"title": "Kichik jadval", "columns": ["Tovar", "Soni"], "rows": [["Suv 1L", 7], ["Non", 3]]}),
                               ("export_excel", {"title": "Bo'sh"})], "Fayllar tayyor.")
            events, chat_id = await self.play(self.wh_user, "Qoldiqni Excelga chiqarib ber", script, who="wh")
            steps = [e for e in events if e["type"] == "step"]
            ready, refused, inline, empty = steps
            self.assertEqual((ready["summary"], ready["detail"], ready["error"]),
                             ("Excel fayl — Ombor qoldig'i", {"file": {"title": "Ombor qoldig'i", "rows": 1}}, False))   # SQL ko'rinmaydi
            self.assertEqual((refused["summary"], refused["detail"], refused["error"]), ("Bu ma'lumot sizning rolingizga yopiq", None, True))
            self.assertEqual(inline["detail"], {"file": {"title": "Kichik jadval", "rows": 2}})
            self.assertTrue(empty["error"])
            self.assertNotIn("stocks", json.dumps(steps, ensure_ascii=False))
            results = [json.loads(m["content"]) for m in script.calls[1]["messages"] if m["role"] == "tool"]
            self.assertEqual((results[0]["status"], results[0]["rows_checked"], results[2]["status"], results[2]["rows"]), ("file_ready", 1, "file_ready", 2))
            self.assertTrue(results[1]["refused"])
            self.assertNotIn("7.000", json.dumps(results, ensure_ascii=False))            # fayl mazmuni modelga qaytmaydi
            async with self.client("wh") as client:
                book = await client.get(f"/retail-admin/ai/steps/{ready['id']}/export")
                self.assertEqual(xlsx_util.table(xl(book))[0], ["Ombor", "Qoldiq"])
                self.assertEqual(xlsx_util.table(xl(book))[1][1], 7)
                self.assertIn("mx-agent-Ombor", unquote(book.headers["content-disposition"]))
                self.assertEqual(xlsx_util.table(xl(await client.get(f"/retail-admin/ai/steps/{inline['id']}/export"))),
                                 [["Tovar", "Soni"], ["Suv 1L", 7], ["Non", 3]])
                self.assertEqual((await client.get(f"/retail-admin/ai/steps/{refused['id']}/export")).status_code, 404)
                view = (await client.get(f"/retail-admin/ai/chats/{chat_id}")).json()["items"]
                self.assertEqual([i["detail"] for i in view if i["type"] == "step"][0], {"file": {"title": "Ombor qoldig'i", "rows": 1}})
            async with self.client() as client:                                          # begona odam faylni ola olmaydi
                self.assertEqual((await client.get(f"/retail-admin/ai/steps/{ready['id']}/export")).status_code, 404)
            async with self.tenancy.tenant_session(self.tid) as s:                       # SUPERADMIN ko'rinishida so'rov yopiq tafsilotda
                full = [i for i in await agent.render_chat(s, chat_id, reveal=True) if i["type"] == "step"]
                self.assertEqual(full[0]["detail"]["sql"], sql)
                self.assertIn("customers", full[1]["detail"]["note"])

        async def test_export_reruns_the_query_inside_the_current_role(self):
            from apps.ai_chat.scope import Scope, scoped_export

            await self.setup()
            async with self.tenancy.tenant_session(self.tid) as s:
                denied = await scoped_export(s, Scope.of(self.wh_user), "SELECT * FROM customers")
                self.assertTrue(denied["refused"])
                self.assertEqual(denied["denied_tables"], ["customers"])
                self.assertTrue((await scoped_export(s, Scope.of(self.root), "DELETE FROM products"))["refused"])
                ok = await scoped_export(s, Scope.of(self.wh_user), "SELECT quantity FROM stocks")
                self.assertEqual((ok["columns"], ok["rows"], ok["truncated"]), (["quantity"], [[Decimal("7.000")]], False))
                hidden = await scoped_export(s, Scope.of(self.root), "SELECT username, password FROM users ORDER BY id LIMIT 1")
                self.assertEqual(hidden["rows"][0][1], "***")

        # ---------------------------------------------------------------- ommaviy tasdiq
        async def test_several_actions_are_confirmed_at_once(self):
            from apps.ai_chat import agent, providers
            from apps.ai_chat.models import AiAction, AiChat
            from apps.product.models import Brand
            from sqlalchemy import select

            await self.setup()
            await self.provider_row()
            brand = lambda name: ("admin_action", {"path": "/retail-admin/catalog/brand", "form": {"name": name}, "reason": "brend"})   # noqa: E731
            events, chat_id = await self.play(self.adm, "Uchta brend qo'sh", A.Script([brand("Nestle"), brand("Hydrolife"), brand("Agromir")]))
            cards = [e for e in events if e["type"] == "action"]
            self.assertEqual(([c["status"] for c in cards], events[-1]["waiting"]), (["PENDING"] * 3, True))
            self.assertIn("BITTA javobda", agent.system_prompt(self.ctx(self.adm, None).scope))

            async def decide_all(approve, script, cid):
                with patch.object(providers, "stream", script.stream):
                    async with self.tenancy.tenant_session(self.tid) as store, self.tenancy.tenant_session(self.tid) as work:
                        chat = (await store.execute(select(AiChat).where(AiChat.id == cid))).scalar_one()
                        return [e async for e in agent.decide_all(self.ctx(self.adm, work), store, chat, self.cfg, approve)]

            script = A.Script("Uchala brend qo'shildi.")
            events = await decide_all(True, script, chat_id)
            self.assertEqual([e["type"] for e in events], ["action", "action", "action", "thinking", "delta", "delta", "assistant", "done"])
            self.assertEqual([(e["status"], e["result"]["ok"]) for e in events[:3]], [("DONE", True)] * 3)
            self.assertEqual(len(script.calls), 1)                                       # yurish BIR marta davom etadi
            results = [json.loads(m["content"])["status"] for m in script.calls[0]["messages"] if m["role"] == "tool"]
            self.assertEqual(results, ["executed"] * 3)
            async with self.tenancy.tenant_session(self.tid) as s:
                self.assertEqual(sorted((await s.execute(select(Brand.name))).scalars().all()), ["Agromir", "Hydrolife", "Nestle"])
                self.assertEqual({a.decided_by for a in (await s.execute(select(AiAction))).scalars().all()}, {"admin"})
            self.assertEqual((await decide_all(True, A.Script("x"), chat_id))[0]["message"], "Tasdiq kutayotgan amal yo'q")
            # hammasini rad etish
            events, chat2 = await self.play(self.adm, "Yana ikkita", A.Script([brand("Coca"), brand("Pepsi")]))
            events = await decide_all(False, A.Script("Bekor qilindi."), chat2)
            self.assertEqual([e["status"] for e in events[:2]], ["REJECTED", "REJECTED"])
            async with self.tenancy.tenant_session(self.tid) as s:
                self.assertEqual(len((await s.execute(select(Brand.name))).scalars().all()), 3)
            # sahifa yo'li: oqim, begona suhbat — yo'q
            events, chat3 = await self.play(self.adm, "Bitta", A.Script([brand("Fanta"), brand("Sprite")]))
            with patch.object(providers, "stream", A.Script("Tayyor.").stream):
                async with self.client() as client:
                    resp = await client.post("/retail-admin/ai/actions/decide-all", json={"chat_id": chat3, "approve": True})
                    self.assertTrue(resp.headers["content-type"].startswith("application/x-ndjson"))
                    self.assertNotIn("content-encoding", resp.headers)
                    kinds = [json.loads(line)["type"] for line in resp.text.splitlines() if line.strip()]
                    self.assertEqual(kinds[:2] + kinds[-1:], ["action", "action", "done"])
                async with self.client("wh") as client:
                    self.assertEqual((await client.post("/retail-admin/ai/actions/decide-all", json={"chat_id": chat3, "approve": True})).status_code, 404)

        # ---------------------------------------------------------------- orqaga qaytarish
        async def test_a_wrong_action_can_be_undone(self):
            from apps.ai_chat import agent, providers
            from apps.ai_chat.models import AiAction, AiActionChange, AiChat
            from apps.product.models import Brand
            from sqlalchemy import func, select, update

            await self.setup()

            async def undo(user, chat_id, action_id, who="admin"):
                async with self.tenancy.tenant_session(self.tid) as store, self.tenancy.tenant_session(self.tid) as work:
                    chat = (await store.execute(select(AiChat).where(AiChat.id == chat_id))).scalar_one()
                    return await agent.undo_action(self.ctx(user, work, who), store, chat, action_id)

            async def brands():
                async with self.tenancy.tenant_session(self.tid) as s:
                    return [(b.name, b.external_id, b.deleted_at is None) for b in (await s.execute(select(Brand).order_by(Brand.id))).scalars().all()]

            # 1) yaratish → qaytarish: yozuv «o'chirilgan» deb belgilanadi (loyiha qoidasi — yozuv o'chirilmaydi)
            create = A.Script([("admin_action", {"path": "/retail-admin/catalog/brand", "form": {"name": "Nestle", "external_id": "B-1"}, "reason": "brend"})])
            events, chat_id = await self.play(self.adm, "Nestle brendini qo'sh", create)
            card = next(e for e in events if e["type"] == "action")
            done = (await self.choose(self.adm, chat_id, card["id"], True, A.Script("Qo'shildi.")))[0]
            self.assertEqual((done["status"], done["undo"]["available"], done["undo"]["rows"], done["undo"]["tables"]), ("DONE", True, 1, ["product_brands"]))
            self.assertEqual(await brands(), [("Nestle", "B-1", True)])
            async with self.tenancy.tenant_session(self.tid) as s:
                change = (await s.execute(select(AiActionChange).where(AiActionChange.action_id == card["id"]))).scalar_one()
                self.assertEqual((change.table_name, change.op, change.before), ("product_brands", "INSERT", None))
                self.assertIn('"name": "Nestle"', change.after)
                brand_id = json.loads(change.pk)["id"]
            out = await undo(self.adm, chat_id, card["id"])
            self.assertEqual((out["ok"], out["action"]["status"], out["action"]["undo"]["undone"], out["action"]["undo"]["by"]), (True, "UNDONE", True, "admin"))
            self.assertIn("orqaga qaytarildi — 1 ta yozuv", out["note"])
            self.assertEqual(await brands(), [("Nestle", "B-1", False)])
            again = await undo(self.adm, chat_id, card["id"])                            # ikkinchi marta — yo'q
            self.assertEqual((again["ok"], again["error"]), (False, "Bu amal allaqachon orqaga qaytarilgan"))
            # model keyingi savolda amal bekor bo'lganini biladi; sahifada — kichik izoh
            follow = A.Script("Tushunarli.")
            await self.play(self.adm, "Rahmat", follow, chat_id=chat_id)
            self.assertIn("ORQAGA QAYTARDI", json.dumps(follow.calls[0]["messages"], ensure_ascii=False))
            async with self.tenancy.tenant_session(self.tid) as s:
                view = await agent.render_chat(s, chat_id)
                self.assertIn("note", [i["type"] for i in view])
                self.assertEqual(next(i for i in view if i["type"] == "action")["status"], "UNDONE")

            # 2) tahrirlash → qaytarish: hamma ustun avvalgi qiymatga, `updated_at` — yangi (kassa qaytgan qiymatni oladi)
            async with self.tenancy.tenant_session(self.tid) as s:
                b = Brand(name="Hydrolife", external_id="B-2", company_id=self.tid)
                s.add(b)
                await s.commit()
                bid = b.id
            edit = A.Script([("admin_action", {"path": f"/retail-admin/catalog/brand/{bid}/update", "form": {"name": "Hidrolayf", "external_id": "B-2x"}, "reason": "nom"})])
            events, chat2 = await self.play(self.adm, "Brend nomini o'zgartir", edit)
            card2 = next(e for e in events if e["type"] == "action")
            done2 = (await self.choose(self.adm, chat2, card2["id"], True, A.Script("O'zgardi.")))[0]
            self.assertEqual((done2["result"]["ok"], done2["undo"]["available"]), (True, True), done2)
            self.assertIn(("Hidrolayf", "B-2x", True), await brands())
            # amaldan keyin yozuv yana o'zgargan bo'lsa — qaytarilmaydi (boshqa odamning ishi ustidan yozilmaydi)
            async with self.tenancy.tenant_session(self.tid) as s:
                await s.execute(update(Brand).where(Brand.id == bid).values(name="Boshqa odam o'zgartirdi"))
                await s.commit()
            blocked = await undo(self.adm, chat2, card2["id"])
            self.assertEqual(blocked["ok"], False)
            self.assertIn("amaldan keyin o'zgargan", blocked["error"])
            self.assertEqual(blocked["action"]["status"], "DONE")
            self.assertIn(("Boshqa odam o'zgartirdi", "B-2x", True), await brands())
            async with self.tenancy.tenant_session(self.tid) as s:                       # keyingi o'zgarish bekor qilinsa — qaytadi
                await s.execute(update(Brand).where(Brand.id == bid).values(name="Hidrolayf"))
                await s.commit()
            blocked = await undo(self.adm, chat2, card2["id"])
            self.assertFalse(blocked["ok"])                                              # updated_at ham farq qiladi — baribir rad
            # 3) begona odam va ruxsati yo'q rol qaytara olmaydi; sahifa yo'li
            async with self.client("wh") as client:
                self.assertEqual((await client.post(f"/retail-admin/ai/actions/{card2['id']}/undo", json={"chat_id": chat2})).status_code, 404)
            third = A.Script([("admin_action", {"path": "/retail-admin/catalog/brand", "form": {"name": "Agromir"}, "reason": "brend"})])
            events, chat3 = await self.play(self.adm, "Agromir", third)
            card3 = next(e for e in events if e["type"] == "action")
            await self.choose(self.adm, chat3, card3["id"], True, A.Script("Tayyor."))
            async with self.client() as client:
                page = (await client.get("/retail-admin/ai")).text
                for needle in ("Orqaga qaytarish", "function undoAction(", "UNDONE: [' off', 'Orqaga qaytarildi']"):
                    self.assertIn(needle, page)
                resp = await client.post(f"/retail-admin/ai/actions/{card3['id']}/undo", json={"chat_id": chat3})
                self.assertEqual((resp.status_code, resp.json()["ok"], resp.json()["action"]["status"]), (200, True, "UNDONE"))
                self.assertEqual((await client.post(f"/retail-admin/ai/actions/{card3['id']}/undo", json={"chat_id": chat3})).status_code, 409)
                view = (await client.get(f"/retail-admin/ai/chats/{chat3}")).json()["items"]
                self.assertEqual([i["type"] for i in view][-1], "note")
            self.assertIn(("Agromir", None, False), await brands())
            # rad etilgan / kutayotgan amalda qaytarish yo'q
            events, chat4 = await self.play(self.adm, "Yana", A.Script([("admin_action", {"path": "/retail-admin/catalog/brand", "form": {"name": "X"}, "reason": "x"})]))
            pending = next(e for e in events if e["type"] == "action")
            self.assertEqual((await undo(self.adm, chat4, pending["id"]))["error"], "Faqat bajarilgan amalni qaytarish mumkin")
            async with self.tenancy.tenant_session(self.tid) as s:
                self.assertEqual((await s.execute(select(func.count()).select_from(AiAction).where(AiAction.status == "UNDONE"))).scalar(), 2)

        async def test_journal_sees_orm_and_bulk_changes_and_flags_what_it_cannot_see(self):
            from apps.ai_chat import undo
            from apps.product.models import Brand
            from sqlalchemy import delete, select, text, update

            await self.setup()
            undo.install()
            async with self.tenancy.tenant_session(self.tid) as s:
                s.add_all([Brand(name="A", company_id=self.tid), Brand(name="B", company_id=self.tid), Brand(name="C", company_id=self.tid)])
                await s.commit()
            # jurnal yoqilmagan paytda hodisalar hech narsa yozmaydi (boshqa so'rovlarga ta'siri yo'q)
            self.assertIsNone(undo._current.get())
            journal, token = undo.start()
            try:
                async with self.tenancy.tenant_session(self.tid) as s:
                    a = (await s.execute(select(Brand).where(Brand.name == "A"))).scalar_one()
                    a.name = "A2"                                                         # ORM obyekti
                    s.add(Brand(name="D", company_id=self.tid))                           # yangi yozuv
                    await s.flush()
                    await s.execute(update(Brand).where(Brand.name == "B").values(name="B2"))     # ommaviy UPDATE
                    await s.execute(delete(Brand).where(Brand.name == "C"))                       # ommaviy DELETE
                    await s.commit()
                async with self.tenancy.tenant_session(self.tid) as s:                   # bekor qilingan tranzaksiya jurnalga tushmaydi
                    s.add(Brand(name="Bekor", company_id=self.tid))
                    await s.flush()
                    await s.rollback()
            finally:
                undo.stop(token)
            self.assertEqual((journal.untracked, journal.pending), ([], {}))
            got = sorted((c.op, json.loads(c.before)["name"] if c.before else None, json.loads(c.after)["name"] if c.after else None)
                         for c in journal.rows)
            self.assertEqual(got, [("DELETE", "C", None), ("INSERT", None, "D"), ("UPDATE", "A", "A2"), ("UPDATE", "B", "B2")])
            # jurnal ko'rmaydigan yozuv (to'g'ridan-to'g'ri SQL) — belgilanadi: bunday amal «qaytarib bo'lmaydi» bo'ladi
            journal, token = undo.start()
            try:
                async with self.tenancy.tenant_session(self.tid) as s:
                    await s.execute(text("UPDATE product_brands SET name = 'xom' WHERE name = 'D'"))
                    await s.commit()
            finally:
                undo.stop(token)
            self.assertEqual(len(journal.untracked), 1)
            async with self.tenancy.tenant_session(self.tid) as store:
                info = await undo.save(store, 1, journal)
                self.assertEqual(info["available"], False)
                self.assertIn("jurnal ko'rmaydigan yo'l bilan", info["reason"])

        async def test_superadmin_sql_write_is_undone_row_by_row(self):
            from apps.ai_chat import agent
            from apps.ai_chat.models import AiChat
            from apps.product.models import Brand, Product
            from sqlalchemy import select

            await self.setup()
            async with self.tenancy.tenant_session(self.tid) as s:
                s.add_all([Brand(name="Eski A", company_id=self.tid), Brand(name="Eski B", company_id=self.tid)])
                await s.commit()

            async def run(sql):
                script = A.Script([("run_sql_write", {"sql": sql, "reason": "tuzatish"})])
                events, chat_id = await self.play(self.root, "Tuzat", script, who="admin")
                card = next(e for e in events if e["type"] == "action")
                done = (await self.choose(self.root, chat_id, card["id"], True, A.Script("Bajarildi."), who="admin"))[0]
                return chat_id, done

            async def undo(chat_id, action_id, user=None):
                async with self.tenancy.tenant_session(self.tid) as store, self.tenancy.tenant_session(self.tid) as work:
                    chat = (await store.execute(select(AiChat).where(AiChat.id == chat_id))).scalar_one()
                    return await agent.undo_action(self.ctx(user or self.root, work), store, chat, action_id)

            async def names(model=Brand):
                async with self.tenancy.tenant_session(self.tid) as s:
                    return [(r.name, r.deleted_at is None) for r in (await s.execute(select(model).order_by(model.id))).scalars().all()]

            # UPDATE: ikki qator o'zgardi → ikkalasi avvalgi nomiga qaytadi
            chat_id, done = await run("UPDATE product_brands SET name = name || ' (yangi)' WHERE name LIKE 'Eski%'")
            self.assertEqual((done["result"]["rows_affected"], done["undo"]["available"], done["undo"]["rows"]), (2, True, 2))
            self.assertEqual(await names(), [("Eski A (yangi)", True), ("Eski B (yangi)", True)])
            self.assertEqual((await undo(chat_id, done["id"], self.adm))["error"], "SQL yozuvni faqat SUPERADMIN qaytara oladi")
            out = await undo(chat_id, done["id"])
            self.assertEqual((out["ok"], out["action"]["status"]), (True, "UNDONE"))
            self.assertEqual(await names(), [("Eski A", True), ("Eski B", True)])
            # DELETE: o'chirilgan qator qayta qo'yiladi (o'sha id bilan)
            chat_id, done = await run("DELETE FROM product_brands WHERE name = 'Eski B'")
            self.assertEqual((await names(), done["undo"]["rows"]), ([("Eski A", True)], 1))
            self.assertTrue((await undo(chat_id, done["id"]))["ok"])
            self.assertEqual(await names(), [("Eski A", True), ("Eski B", True)])
            # INSERT: qo'shilgan qator «o'chirilgan» deb belgilanadi
            chat_id, done = await run("INSERT INTO product_brands (name, company_id, created_at) VALUES ('Xato brend', %d, now())" % self.tid)
            self.assertEqual(done["undo"]["rows"], 1)
            self.assertTrue((await undo(chat_id, done["id"]))["ok"])
            self.assertEqual((await names())[-1], ("Xato brend", False))
            # hech narsani o'zgartirmagan yoki jurnal olinmaydigan buyruq — tugma chiqmaydi, sababi aytiladi
            chat_id, done = await run("UPDATE product_brands SET name = 'x' WHERE id = -1")
            self.assertEqual((done["undo"]["available"], done["undo"]["reason"]), (False, "Amal bazada hech narsani o'zgartirmadi"))
            chat_id, done = await run("UPDATE product_brands SET name = 'Eski A2' WHERE name = 'Eski A' RETURNING id")
            self.assertEqual((done["result"]["ok"], done["undo"]["available"]), (True, False))
            self.assertIn("avtomatik qaytarib bo'lmaydi", done["undo"]["reason"])
            self.assertEqual((await undo(chat_id, done["id"]))["ok"], False)
            self.assertEqual((await names(Product))[0], ("Suv 1L", True))               # boshqa jadvallarga tegilmagan

        # ---------------------------------------------------------------- fayllar
        async def test_files_are_attached_to_a_message_and_stay_private(self):
            from PIL import Image

            from apps.ai_chat import providers
            from apps.ai_chat.models import AiFile
            from sqlalchemy import select

            await self.setup()
            await self.provider_row()
            raw = io.BytesIO()
            Image.new("RGB", (40, 30), (0, 120, 200)).save(raw, "PNG")
            async with self.client() as client:
                img = (await client.post("/retail-admin/ai/upload", files={"file": ("chek.png", raw.getvalue(), "image/png")})).json()
                doc = (await client.post("/retail-admin/ai/upload", files={"file": ("narx.csv", b"tovar;narx\nSuv;3500", "text/csv")})).json()
                self.assertEqual((img["file"]["kind"], doc["file"]["kind"], doc["file"]["name"]), ("IMAGE", "TEXT", "narx.csv"))
                bad = await client.post("/retail-admin/ai/upload", files={"file": ("a.pdf", b"%PDF-1.4", "application/pdf")})
                self.assertEqual(bad.status_code, 400)
                self.assertIn("qo'llanmaydi", bad.json()["error"])
                got = await client.get(f"/retail-admin/ai/files/{img['file']['id']}")
                self.assertEqual((got.status_code, got.headers["content-type"]), (200, "image/jpeg"))
            async with self.client("wh") as client:                                      # boshqaning fayli ko'rinmaydi va biriktirilmaydi
                self.assertEqual((await client.get(f"/retail-admin/ai/files/{img['file']['id']}")).status_code, 404)
                wh = (await client.post("/retail-admin/ai/upload", files={"file": ("x.txt", b"omborchi fayli", "text/plain")})).json()
            script = A.Script("Chekda 3500 so'm.")
            with patch.object(providers, "stream", script.stream):
                async with self.client() as client:
                    resp = await client.post("/retail-admin/ai/send", json={"text": "", "files": [img["file"]["id"], doc["file"]["id"], wh["file"]["id"]]})
                    events = [json.loads(line) for line in resp.text.splitlines() if line.strip()]
                    chat_id = events[0]["chat_id"]
                    user_event = next(e for e in events if e["type"] == "user")
                    self.assertEqual([f["name"] for f in user_event["files"]], ["chek.png", "narx.csv"])     # begona fayl tushib qoldi
                    self.assertEqual((await client.post("/retail-admin/ai/send", json={"text": "", "files": []})).status_code, 400)
            sent = script.calls[0]["messages"][0]
            self.assertEqual((len(sent["images"]), sent["images"][0]["mime"]), (1, "image/jpeg"))
            self.assertIn("--- Biriktirilgan fayl: narx.csv ---\ntovar;narx\nSuv;3500", sent["text"])
            self.assertTrue(sent["text"].startswith("Biriktirilgan faylni ko'rib chiq"))
            # keyingi savolda ham fayl o'sha xabar bilan boradi; bir fayl ikki marta biriktirilmaydi
            script = A.Script("Ha.")
            with patch.object(providers, "stream", script.stream):
                async with self.client() as client:
                    await client.post("/retail-admin/ai/send", json={"chat_id": chat_id, "text": "Rostmi?", "files": [img["file"]["id"]]})
            self.assertEqual(len(script.calls[0]["messages"][0]["images"]), 1)
            self.assertNotIn("images", script.calls[0]["messages"][-1])
            async with self.tenancy.tenant_session(self.tid) as s:
                rows = (await s.execute(select(AiFile).order_by(AiFile.id))).scalars().all()
                self.assertEqual([(f.name, f.message_id is not None) for f in rows], [("chek.png", True), ("narx.csv", True), ("x.txt", False)])

        # ---------------------------------------------------------------- saqlangan so'rovlar
        async def test_saved_prompts_are_personal_or_shared_by_an_admin(self):
            await self.setup()
            async with self.client("wh") as wh, self.client() as adm:
                mine = (await wh.post("/retail-admin/ai/prompts/save", json={"title": "Qoldiq", "text": "Tugagan tovarlar?", "shared": True})).json()
                self.assertEqual([(p["title"], p["shared"], p["mine"]) for p in mine["prompts"]], [("Qoldiq", False, True)])   # omborchi ulasha olmaydi
                self.assertEqual((await wh.post("/retail-admin/ai/prompts/save", json={"title": "", "text": "x"})).status_code, 400)
                shared = (await adm.post("/retail-admin/ai/prompts/save", json={"title": "Kunlik sotuv", "text": "Kechagi sotuv", "shared": True})).json()
                self.assertEqual([(p["title"], p["shared"]) for p in shared["prompts"]], [("Kunlik sotuv", True)])          # birovning shaxsiysi ko'rinmaydi
                state = (await wh.get("/retail-admin/ai/state")).json()
                self.assertEqual([(p["title"], p["mine"], p["editable"]) for p in state["prompts"]], [("Qoldiq", True, True), ("Kunlik sotuv", False, False)])
                shared_id = shared["prompts"][0]["id"]
                self.assertEqual((await wh.post(f"/retail-admin/ai/prompts/{shared_id}/delete")).status_code, 404)
                edited = (await wh.post("/retail-admin/ai/prompts/save", json={"id": mine["prompts"][0]["id"], "title": "Qoldiq 2", "text": "Kam qolganlar?"})).json()
                self.assertEqual(edited["prompts"][0]["title"], "Qoldiq 2")
                gone = (await adm.post(f"/retail-admin/ai/prompts/{shared_id}/delete")).json()
                self.assertEqual(gone["prompts"], [])

        # ---------------------------------------------------------------- rejali hisobot va kuzatuv
        async def schedule(self, user, **fields):
            from apps.ai_chat.models import AiSchedule
            from apps.ai_chat.scope import owner_id

            async with self.tenancy.tenant_session(self.tid) as s:
                row = AiSchedule(**{"user_id": owner_id(user), "username": user.username, "title": "Kunlik", "prompt": "Kechagi sotuv",
                                    "is_active": True, "next_run_at": datetime.now() - timedelta(minutes=1), **fields})
                s.add(row)
                await s.commit()
                return row.id

        async def reload(self, model, row_id):
            from sqlalchemy import select

            async with self.tenancy.tenant_session(self.tid) as s:
                row = (await s.execute(select(model).where(model.id == row_id))).scalar_one()
                s.expunge(row)
                return row

        async def test_scheduled_report_runs_as_the_owner_read_only(self):
            from apps.ai_chat import providers, schedules
            from apps.ai_chat.models import AiChat, AiSchedule, AiUsage
            from apps.user.models import User, UserStatus
            from sqlalchemy import select

            await self.setup()
            await self.provider_row()
            sid = await self.schedule(self.wh_user, telegram_chat_id="123456789")
            sent = []

            async def telegram(tid, chat_id, text):
                sent.append((tid, chat_id, text))
                return ""
            script = Metered([("run_sql", {"sql": "SELECT sum(quantity) FROM stocks"}), ("run_sql", {"sql": "SELECT * FROM sales"})],
                             "Omborda 7 dona. Sotuvlar sizga yopiq.")
            with patch.object(providers, "stream", script.stream), patch.object(schedules, "_telegram", telegram):
                self.assertEqual(await schedules.sweep_once(), 1)
                self.assertEqual(await schedules.run_schedule(self.tid, sid), "SKIP")       # navbat olingan — ikkinchi marta bajarilmaydi
            row = await self.reload(AiSchedule, sid)
            self.assertEqual((row.last_status, row.last_note, row.runs), ("OK", "Bajarildi · Telegramga yuborildi", 1))
            self.assertGreater(row.next_run_at, datetime.now())
            self.assertNotIn("admin_action", script.calls[0]["tools"])                    # faqat o'qish — yozadigan vosita yo'q
            self.assertIn("FAQAT O'QIYSAN", script.calls[0]["system"])
            self.assertIn("Omborchi (WAREHOUSE)", script.calls[0]["system"])
            self.assertTrue(json.loads(script.calls[1]["messages"][-1]["content"])["refused"])   # rol doirasi rejada ham amal qiladi
            self.assertEqual((sent[0][0], sent[0][1]), (self.tid, "123456789"))
            self.assertIn("📊 Hisobot: Kunlik", sent[0][2])
            self.assertIn("Omborda 7 dona.", sent[0][2])
            chat = await self.reload(AiChat, row.last_chat_id)
            self.assertEqual((chat.user_id, chat.source, chat.schedule_id), (self.wh_user.id, "REPORT", sid))
            self.assertTrue(chat.title.startswith("📊 Kunlik — "))
            async with self.tenancy.tenant_session(self.tid) as s:
                self.assertEqual({(u.source, u.username) for u in (await s.execute(select(AiUsage))).scalars().all()}, {("REPORT", "omborchi1")})
                # egasi bloklansa reja to'xtatiladi
                user = (await s.execute(select(User).where(User.id == self.wh_user.id))).scalar_one()
                user.user_status = UserStatus.BLOCKED
                await s.commit()
            with patch.object(providers, "stream", A.Script("x").stream):
                self.assertEqual(await schedules.run_schedule(self.tid, sid, force=True), "ERROR")
            row = await self.reload(AiSchedule, sid)
            self.assertEqual((row.is_active, row.last_status), (False, "ERROR"))
            self.assertIn("bloklangan", row.last_note)

        async def test_monitor_wakes_the_assistant_only_when_the_number_changes(self):
            from apps.ai_chat import providers, schedules
            from apps.ai_chat.models import AiSchedule
            from apps.warehouse.models import Stock
            from sqlalchemy import select, update

            await self.setup()
            await self.provider_row()
            sid = await self.schedule(self.wh_user, kind="MONITOR", interval_minutes=30, prompt="Tugagan tovarlarni ko'rsat",
                                      check_sql="SELECT count(*) FROM stocks WHERE quantity <= 0")

            async def tick(script):
                async with self.tenancy.tenant_session(self.tid) as s:
                    await s.execute(update(AiSchedule).where(AiSchedule.id == sid).values(next_run_at=datetime.now() - timedelta(seconds=5)))
                    await s.commit()
                with patch.object(providers, "stream", script.stream):
                    return await schedules.run_schedule(self.tid, sid)

            quiet = A.Script("chaqirilmasligi kerak")
            self.assertEqual(await tick(quiet), "QUIET")                                  # 0 — model chaqirilmaydi (bepul)
            self.assertEqual(quiet.calls, [])
            row = await self.reload(AiSchedule, sid)
            self.assertEqual((row.last_status, row.last_value, row.runs, row.last_chat_id), ("QUIET", Decimal("0"), 0, None))
            async with self.tenancy.tenant_session(self.tid) as s:
                await s.execute(update(Stock).values(quantity=0))
                await s.commit()
            woke = A.Script("Suv 1L tugagan.")
            self.assertEqual(await tick(woke), "OK")
            self.assertIn("O'lchov hozir: 1 (avvalgi tekshiruvda: 0)", woke.calls[0]["messages"][0]["text"])
            self.assertIn("Tugagan tovarlarni ko'rsat", woke.calls[0]["messages"][0]["text"])
            row = await self.reload(AiSchedule, sid)
            self.assertEqual((row.last_status, row.last_value, row.runs), ("OK", Decimal("1"), 1))
            self.assertEqual(await tick(quiet), "QUIET")                                  # son o'zgarmadi — qayta bezovta qilmaydi
            self.assertEqual(quiet.calls, [])
            # rol doirasidan tashqari tekshiruv — xato, model chaqirilmaydi
            async with self.tenancy.tenant_session(self.tid) as s:
                await s.execute(update(AiSchedule).where(AiSchedule.id == sid).values(check_sql="SELECT count(*) FROM customers"))
                await s.commit()
            self.assertEqual(await tick(quiet), "ERROR")
            self.assertIn("Tekshiruv bajarilmadi", (await self.reload(AiSchedule, sid)).last_note)
            # {since} — oxirgi tekshiruv vaqti
            probe = SimpleNamespace(check_sql="SELECT count(*) FROM stock_movements WHERE created_at > {since}",
                                    last_run_at=datetime(2026, 11, 13, 9, 0), created_at=None)
            self.assertEqual(schedules._check_sql(probe), "SELECT count(*) FROM stock_movements WHERE created_at > TIMESTAMP '2026-11-13 09:00:00'")

        # ---------------------------------------------------------------- boshqaruv sahifalari
        async def test_manage_pages_usage_audit_and_schedules(self):
            from apps.ai_chat import providers, usage
            from apps.ai_chat.models import AiSchedule
            from sqlalchemy import select

            await self.setup()
            await self.provider_row()
            await self.play(self.adm, "Nechta tovar?", Metered([("run_sql", {"sql": "SELECT count(*) FROM products"})], "Bitta."))
            await self.play(self.wh_user, "Qoldiq?", Metered("7 dona."), who="wh")
            propose = Metered([("admin_action", {"path": "/retail-admin/catalog/brand", "form": {"name": "Nestle"}, "reason": "brend kerak"})])
            await self.play(self.adm, "Brend qo'sh", propose)
            async with self.client() as adm, self.client("wh") as wh:
                # --- Xarajatlar: kim qancha
                page = await adm.get("/retail-admin/ai/usage")
                self.assertEqual(page.status_code, 200)
                for needle in ("Kim qancha sarfladi", "omborchi1", "cheklov yo‘q", "Maxfiylik rejimi", "Taxminiy summa", "$0.021"):
                    self.assertIn(needle, page.text)
                book = await adm.get("/retail-admin/ai/usage?format=xlsx")
                rows = xlsx_util.table(xl(book))
                self.assertEqual(rows[0][:3] + rows[0][5:7], ["Foydalanuvchi", "Rol", "So'rovlar", "Jami token", "Taxminiy summa ($)"])
                self.assertEqual([(r[0], r[1], r[2], r[5]) for r in rows[1:]], [("admin", "Administrator", 3, 4500), ("omborchi1", "Omborchi", 1, 1500)])
                self.assertEqual(xlsx_util.table(xl((await adm.get("/retail-admin/ai/usage?format=xlsx&what=models"))))[1][1], "gpt-test")
                denied = await wh.get("/retail-admin/ai/usage")                           # oddiy rol — yo'q
                self.assertEqual(denied.status_code, 303)
                self.assertEqual((await wh.post("/retail-admin/ai/limits/save", data={"user_daily_tokens": "1"})).status_code, 303)
                async with self.tenancy.tenant_session(self.tid) as s:
                    self.assertFalse(usage.has_limits(await usage.limits(s)))            # omborchining urinishi hech narsa o'zgartirmadi
                # --- cheklov qo'yish (ixtiyoriy) va maxfiylik
                saved = await adm.post("/retail-admin/ai/limits/save", data={"user_daily_tokens": "50 000", "company_monthly_cost": "25"})
                self.assertEqual(saved.status_code, 303)
                await adm.post("/retail-admin/ai/limits/user", data={"user_id": str(self.wh_user.id), "daily_tokens": "1000", "monthly_tokens": ""})
                await adm.post("/retail-admin/ai/privacy/save", data={"mask": "CONTACTS"})
                async with self.tenancy.tenant_session(self.tid) as s:
                    lim = await usage.limits(s)
                    self.assertEqual((lim["user_daily_tokens"], lim["company_monthly_cost"], lim["users"]),
                                     (50000, 25.0, {str(self.wh_user.id): {"daily_tokens": 1000, "monthly_tokens": 0}}))
                    self.assertEqual(await usage.get_setting(s, "privacy"), {"mask": "CONTACTS"})
                page = await adm.get("/retail-admin/ai/usage?period=today")
                self.assertIn("cheklov qo‘yilgan", page.text)
                self.assertIn("kun 1 000", page.text)
                self.assertIn('"today_tokens": 1500', (await wh.get("/retail-admin/ai")).text)
                self.assertIn('"daily_limit": 1000', (await wh.get("/retail-admin/ai")).text)
                await adm.post("/retail-admin/ai/limits/user", data={"user_id": str(self.wh_user.id), "clear": "1"})
                async with self.tenancy.tenant_session(self.tid) as s:
                    self.assertEqual((await usage.limits(s))["users"], {})
                # --- Tekshiruv
                audit = await adm.get("/retail-admin/ai/audit")
                for needle in ("Nechta tovar?", "omborchi1", "1 o‘qish", "So‘rov matni faqat superadminga ko‘rinadi"):
                    self.assertIn(needle, audit.text)
                self.assertNotIn("SELECT count(*) FROM products", audit.text)            # ADMIN SQL ni ko'rmaydi…
                self.assertNotIn("Nechta tovar?", (await adm.get("/retail-admin/ai/audit?q=products")).text)   # …va SQL bo'yicha qidira olmaydi
                self.assertNotIn("Qoldiq?", (await adm.get("/retail-admin/ai/audit?user=admin")).text)
                actions = await adm.get("/retail-admin/ai/audit?view=actions")
                for needle in ("Tasdiq kutmoqda", "/retail-admin/catalog/brand", "brend kerak", "Nestle"):
                    self.assertIn(needle, actions.text)
                rows = xlsx_util.table(xl((await adm.get("/retail-admin/ai/audit?format=xlsx"))))
                self.assertEqual((rows[0][1], rows[0][4]), ("Foydalanuvchi", "O'qishlar soni"))
                self.assertEqual((len(rows), sorted(r[4] for r in rows[1:])), (4, [0, 0, 1]))
                rows = xlsx_util.table(xl((await adm.get("/retail-admin/ai/audit?view=actions&format=xlsx"))))
                self.assertEqual((rows[1][1], rows[1][3], rows[1][6]), ("admin", "Panel amali", "Tasdiq kutmoqda"))
                self.assertEqual((await wh.get("/retail-admin/ai/audit")).status_code, 303)
                # --- Rejalar: har kim o'ziniki
                page = await wh.get("/retail-admin/ai/schedules?kind=MONITOR")
                self.assertEqual(page.status_code, 200)
                self.assertIn('<option value="out_of_stock" >Tugagan tovarlar</option>', page.text)   # tayyor tekshiruv — nomi bilan
                for secret in ("SELECT count", "FROM stocks", "sync_queue", 'name="check_sql"', "{since}"):   # SQL va jadval nomlari ko'rinmaydi
                    self.assertNotIn(secret, page.text)
                self.assertNotIn("/retail-admin/ai/usage", page.text)
                made = await wh.post("/retail-admin/ai/schedules/save", data={"kind": "MONITOR", "title": "Tugaganlar", "prompt": "Ro'yxatini ber",
                                                                               "preset": "out_of_stock", "interval_minutes": "30"})
                self.assertIn("msg=Reja", made.headers["location"])
                refused = await wh.post("/retail-admin/ai/schedules/save", data={"kind": "MONITOR", "title": "Mijozlar", "prompt": "x",
                                                                                  "check_sql": "SELECT count(*) FROM customers"})
                self.assertIn("Tayyor tekshiruvlardan", unquote(refused.headers["location"]))   # oddiy rol o'z SQL ini bera olmaydi
                check = (await wh.post("/retail-admin/ai/schedules/check", json={"preset": "out_of_stock"})).json()
                self.assertEqual((check["ok"], str(check["value"])), (True, "0"))
                ignored = await wh.post("/retail-admin/ai/schedules/check", json={"check_sql": "SELECT 1 FROM customers"})
                self.assertEqual((ignored.status_code, ignored.json()["error"]), (400, "Tayyor tekshiruvni tanlang"))
                await adm.post("/retail-admin/ai/schedules/save", data={"kind": "REPORT", "title": "Ertalabki tushum", "prompt": "Kechagi sotuv",
                                                                         "frequency": "DAILY", "at_time": "08:30", "telegram_chat_id": "777000111"})
                async with self.tenancy.tenant_session(self.tid) as s:
                    rows = (await s.execute(select(AiSchedule).order_by(AiSchedule.id))).scalars().all()
                    self.assertEqual([(r.title, r.kind, r.username, r.is_active) for r in rows],
                                     [("Tugaganlar", "MONITOR", "omborchi1", True), ("Ertalabki tushum", "REPORT", "admin", True)])
                    self.assertEqual((rows[1].at_time, rows[1].telegram_chat_id, rows[1].next_run_at.strftime("%H:%M")), ("08:30", "777000111", "08:30"))
                    mine, theirs = rows[0].id, rows[1].id
                self.assertNotIn("Ertalabki tushum", (await wh.get("/retail-admin/ai/schedules")).text)
                listing = (await adm.get("/retail-admin/ai/schedules")).text                # administrator hammasini ko'radi
                self.assertIn("Tugaganlar", listing)
                self.assertIn("egasi: omborchi1", listing)
                self.assertIn("err=Reja", (await wh.post(f"/retail-admin/ai/schedules/{theirs}/delete")).headers["location"])
                await wh.post(f"/retail-admin/ai/schedules/{mine}/toggle")
                self.assertFalse((await self.reload(AiSchedule, mine)).is_active)
                edit = await adm.get(f"/retail-admin/ai/schedules?edit={mine}")
                self.assertIn("Rejani tahrirlash: Tugaganlar", edit.text)
                self.assertNotIn("FROM stocks", edit.text)                                 # ADMIN ham SQL ni ko'rmaydi
                self.assertIn('<option value="out_of_stock" selected>Tugagan tovarlar</option>', edit.text)
                # administrator boshqaning kuzatuvini tahrirlaydi: o'zgarish saqlanadi, tekshiruv EGASINING roli bilan sinaladi
                before = (await self.reload(AiSchedule, mine)).check_sql
                changed = await adm.post("/retail-admin/ai/schedules/save", data={
                    "id": str(mine), "kind": "MONITOR", "title": "Tugagan tovarlar soni", "prompt": "Ro'yxatini ber",
                    "preset": "out_of_stock", "interval_minutes": "180"})
                self.assertIn("msg=Reja", changed.headers["location"])
                row = await self.reload(AiSchedule, mine)
                self.assertEqual((row.title, row.interval_minutes, row.check_sql, row.username, row.is_active),
                                 ("Tugagan tovarlar soni", 180, before, "omborchi1", False))
                # «Hozir» — fonda bajariladi, natija suhbatga tushadi
                script = A.Script("Kecha 15 000 so'm sotuv bo'ldi.")
                with patch.object(providers, "stream", script.stream), patch.object(schedules_module(), "_telegram", fake_telegram):
                    run = await adm.post(f"/retail-admin/ai/schedules/{theirs}/run")
                    self.assertIn("ishga tushirildi", unquote(run.headers["location"]))
                    for _ in range(100):
                        row = await self.reload(AiSchedule, theirs)
                        if row.last_status in ("OK", "ERROR"):
                            break
                        await asyncio.sleep(0.05)
                self.assertEqual((row.last_status, row.runs), ("OK", 1))
                state = (await adm.get("/retail-admin/ai/state")).json()
                self.assertEqual((state["chats"][0]["source"], state["chats"][0]["id"]), ("REPORT", row.last_chat_id))
                opened = await adm.get(f"/retail-admin/ai?chat={row.last_chat_id}")
                self.assertIn(f"var openId = {row.last_chat_id};", opened.text)
                await adm.post(f"/retail-admin/ai/schedules/{theirs}/delete")
                self.assertNotIn("Ertalabki tushum", (await adm.get("/retail-admin/ai/schedules")).text)
                # sahifa holatida ichki vosita nomlari yo'q (oddiy rol)
                self.assertEqual((await wh.get("/retail-admin/ai/state")).json()["tools"], [])
                self.assertEqual((await adm.get("/retail-admin/ai/state")).json()["tools"], [])
            # SUPERADMIN: SQL va tekshiruv so'rovi ko'rinadi (tekshiruv izi, kuzatuv formasi, sahifa holati)
            from apps.retail_admin import ai_chat_pages as pages
            from apps.retail_admin import ai_manage_pages as manage

            async with self.tenancy.tenant_session(self.tid) as s:
                html = (await manage.ai_audit_page(A.M.req("/retail-admin/ai/audit"), session=s, user=self.root)).body.decode()
                self.assertIn("SELECT count(*) FROM products", html)
                self.assertIn("O‘qilgan SQL so‘rovlar", html)
                found = (await manage.ai_audit_page(A.M.req("/retail-admin/ai/audit", "q=products"), session=s, user=self.root)).body.decode()
                self.assertIn("Nechta tovar?", found)
                html = (await manage.ai_schedules_page(A.M.req("/retail-admin/ai/schedules", "kind=MONITOR"), session=s, user=self.root)).body.decode()
                for needle in ('name="check_sql"', "FROM sync_queue", "{since}"):
                    self.assertIn(needle, html)
                self.assertIn("run_sql", json.loads((await pages.ai_state(session=s, user=self.root)).body)["tools"])

        async def test_provider_price_is_saved_and_superadmin_chats_are_separate(self):
            from apps.ai_chat.models import AiChat
            from apps.retail_admin import ai_chat_pages as pages
            from sqlalchemy import select

            await self.setup()
            async with self.tenancy.tenant_session(self.tid) as s:
                saved = json.loads((await pages.ai_provider_save(A.jreq("/x", {"kind": "openai", "api_key": "sk-openai-secret-123456", "model": "gpt-5",
                                                                               "price_in": "1,25", "price_out": "10"}), session=s, user=self.adm)).body)
                self.assertEqual((saved["provider"]["price_in"], saved["provider"]["price_out"]), ("1.25", "10"))
                cfg = (await pages.available(s, self.adm))[0]
                self.assertEqual((cfg.price_in, cfg.price_out), (Decimal("1.25"), Decimal("10")))
                bad = await pages.ai_provider_save(A.jreq("/x", {"id": saved["provider"]["id"], "price_in": "arzon"}), session=s, user=self.adm)
                self.assertEqual(bad.status_code, 400)
                kept = json.loads((await pages.ai_provider_save(A.jreq("/x", {"id": saved["provider"]["id"], "title": "GPT"}), session=s, user=self.adm)).body)
                self.assertEqual(kept["provider"]["price_in"], "1.25")                     # narx yuborilmasa avvalgisi qoladi
                cleared = json.loads((await pages.ai_provider_save(A.jreq("/x", {"id": saved["provider"]["id"], "price_in": "", "price_out": ""}),
                                                                   session=s, user=self.adm)).body)
                self.assertEqual(cleared["provider"]["price_in"], "")
            # markaziy SUPERADMIN id si kompaniya foydalanuvchisi id si bilan bir xil bo'lsa ham suhbatlar aralashmaydi
            from apps.ai_chat import providers

            self.root.id = self.adm.id
            for user, text, reply in ((self.root, "Tizim holati?", "Hammasi joyida."), (self.adm, "Salom", "Salom!")):
                with patch.object(providers, "stream", A.Script(reply).stream):
                    async with self.tenancy.tenant_session(self.tid) as s:
                        resp = await pages.ai_send(A.jreq("/x", {"text": text}, self.cookies["admin"]), session=s, user=user)
                        [chunk async for chunk in resp.body_iterator]
            async with self.tenancy.tenant_session(self.tid) as s:
                self.assertEqual(sorted((await s.execute(select(AiChat.user_id))).scalars().all()), [-self.adm.id, self.adm.id])
                self.assertEqual([c["title"] for c in await pages._chats(s, self.adm)], ["Salom"])
                self.assertEqual([c["title"] for c in await pages._chats(s, self.root)], ["Tizim holati?"])

    def schedules_module():
        from apps.ai_chat import schedules
        return schedules

    async def fake_telegram(tid, chat_id, text):
        return ""

    for _name in [n for n in dir(A.AiChatTests) if n.startswith("test_") and n not in AiChatPlusTests.__dict__]:
        setattr(AiChatPlusTests, _name, None)


if __name__ == "__main__":
    unittest.main()
