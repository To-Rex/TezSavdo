"""MX Agent API bilimi: backenddagi HAMMA API ni biladi va o'zgarishlarga reaktiv.

    uv run python -m unittest tests.test_ai_api_knowledge -v

Nima tekshiriladi:
  * OpenAPI + yashirin (ichki JSON/`/api/`/`.json`/MCP) routelar katalogda 100% qamralgan, har biri topiladi;
  * 1C `entity_type` hujjatlari sync handlerlari bilan mos, audit kamchiliklarsiz;
  * yangi route qo'shilsa — katalog, `api_map` va `api_changes` darhol yangilanadi (restart kerak emas);
  * qo'llanma fayli va AI_KNOWLEDGE.md o'zgarsa kesh yangilanadi; diff aniq ko'rsatiladi;
  * `api_changes` tool ikkala MX Agent va MCP da mavjud.
"""
from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock


class ApiRegistryCoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as app_module
        from apps.retail_admin import api_docs

        cls.app = app_module.app
        cls.cat = api_docs.catalog_for(cls.app)

    def test_every_backend_api_is_in_catalog_and_found_by_get_endpoint(self):
        from apps.retail_admin import ai_assistant as base
        from apps.retail_admin import api_docs

        spec = self.app.openapi()
        openapi_ops = {(m.upper(), p) for p, item in (spec.get("paths") or {}).items()
                       for m in item if m in api_docs.METHOD_ORDER}
        hidden = {(m, p) for m, p, _r in api_docs._hidden_routes(self.app)}
        catalog_ops = {(o.method, o.path) for c in self.cat.by_slug.values() for o in c.ops}
        self.assertTrue(openapi_ops and hidden)
        self.assertEqual(openapi_ops - catalog_ops, set())                 # hech bir OpenAPI endpoint yo'qolmasin
        self.assertEqual(hidden - catalog_ops, set())                      # yashirin API lar ham katalogda
        self.assertEqual(len(catalog_ops), self.cat.op_count)
        self.assertEqual(self.cat.hidden_count, len(hidden))
        for c in self.cat.by_slug.values():
            for o in c.ops:
                self.assertTrue(o.purpose.strip(), f"{o.method} {o.path}: vazifa bo'sh")
        # Har bir endpoint `get_endpoint` orqali topiladi (aniq manzil, method bilan)
        for method, path in sorted(openapi_ops | hidden):
            out = base.get_endpoint(self.cat, method, path)
            self.assertNotIn("error", out, f"{method} {path}: {out.get('error')}")
            self.assertEqual((out["method"], out["path"]), (method, path))
            if (method, path) in hidden:
                self.assertTrue(out.get("hidden"), f"{method} {path}")

    def test_hidden_apis_have_descriptions_and_search_works(self):
        from apps.retail_admin import ai_assistant as base

        samples = (
            ("GET", "/api/v1/stock-analysis", "qoldiq analizlari", "qoldiq analiz"),
            ("GET", "/api/v1/low-stock", "tovar", "low-stock"),
            ("GET", "/retail-admin/promotions/{promotion_id}.json", "aksiya", "promotion"),
            ("GET", "/retail-admin/fitness/pos/api/catalog", "Katalog", "fitness pos katalog"),
            ("POST", "/mcp", "MCP", "mcp"),
        )
        for method, path, in_desc, query in samples:
            out = base.get_endpoint(self.cat, method, path)
            self.assertNotIn("error", out, path)
            self.assertTrue(out.get("hidden"), path)
            self.assertTrue(out.get("description") or out.get("purpose"), path)
            self.assertIn(in_desc.lower(), (out.get("description", "") + " " + out.get("purpose", "")).lower(), path)
            hits = base.search_api(self.cat, query)["matches"]
            self.assertTrue(any(h["method"] == method and h["path"] == path for h in hits), (query, hits[:3]))

    def test_hidden_apis_are_in_postman_collection(self):
        from apps.retail_admin import api_docs as apidocs

        col = apidocs.postman_collection(self.cat)
        reqs = []
        def walk(items):
            for item in items:
                if "request" in item:
                    reqs.append((item["request"]["method"], item["request"]["url"]["raw"].split("{{baseUrl}}", 1)[-1]))
                else:
                    walk(item.get("item", []))
        walk(col["item"])
        self.assertEqual(len(reqs), self.cat.op_count)
        self.assertTrue(any(m == "GET" and p.startswith("/api/v1/low-stock") for m, p in reqs))
        self.assertTrue(any(p == "/retail-admin/promotions/{promotion_id}.json" for _m, p in reqs))

    def test_hidden_category_is_in_sections_and_list_api_section(self):
        from apps.retail_admin import api_docs as apidocs

        slugs = {c.slug for sec in self.cat.sections for c in sec.categories}
        self.assertTrue({"retail-admin", "fitnes-pos", "mcp", "stock-analysis", "low-stock", "expiring"} <= slugs)
        admin = apidocs.catalog_for(self.app).by_slug["retail-admin"]
        self.assertTrue(any(o.hidden for o in admin.ops))
        self.assertTrue(any(o.path.endswith(".json") for o in admin.ops))

    def test_1c_entities_match_sync_handlers_and_audit_is_clean(self):
        from apps.retail_admin import api_docs_1c as docs_1c
        from apps.retail_admin import ai_assistant as base
        from apps.sync import dry_run, services

        self.assertEqual(set(docs_1c.BY_CODE), set(services.UPSERT_HANDLERS))
        self.assertTrue(dry_run.SUPPORTED <= set(docs_1c.BY_CODE))
        self.assertEqual(docs_1c.audit(), [])
        for code in docs_1c.BY_CODE:
            out = base.get_1c_entity(code)
            self.assertEqual(out["code"], code)
            self.assertTrue(out["keys"], code)
            self.assertTrue(out["examples"], code)
            self.assertEqual(set(out["methods"]), set(out["examples"]), code)

    def test_registry_health_and_baseline_are_valid(self):
        from apps.ai_chat import api_watch

        from apps.retail_admin import api_docs_1c as docs_1c

        h = api_watch.health(self.app)
        self.assertTrue(h["ok"], h["gaps"])
        self.assertEqual((h["ops"], h["hidden"], h["entities"]),
                         (self.cat.op_count, self.cat.hidden_count, len(docs_1c.ENTITIES)))
        base = api_watch._load_baseline()
        self.assertIsInstance(base, dict)
        self.assertEqual(base.get("version"), 1)
        self.assertTrue(base.get("digest"))
        self.assertEqual(set(base["counts"]), {"ops", "hidden", "entities", "guides"})


class ApiKnowledgeReactivityTests(unittest.TestCase):
    def _mini(self):
        from fastapi import FastAPI

        app = FastAPI(title="Demo")

        @app.get("/api/v1/demo-one", tags=["Demo"])
        def demo_one(q: int = 0):
            """Birinchi demo endpoint: demо ma'lumot qaytaradi."""
            return {"q": q}

        return app

    def test_new_openapi_and_hidden_routes_are_seen_without_restart(self):
        from apps.ai_chat import api_watch, knowledge
        from apps.retail_admin import ai_assistant as base
        from apps.retail_admin import api_docs

        mini = self._mini()
        with mock.patch.object(api_watch, "BASELINE_PATH", Path("/nonexistent-api-registry.json")):
            api_watch.reset_state()
            api_docs.catalog_for(mini)
            api_watch.observe(mini)
            before_map = knowledge.api_map(mini)
            self.assertIn("GET /api/v1/demo-one", {f"{o.method} {o.path}" for c in api_docs.catalog_for(mini).by_slug.values() for o in c.ops})

            @mini.get("/api/v1/demo-two", tags=["Demo"])
            def demo_two():
                """Ikkinchi demo endpoint."""
                return {"ok": True}

            @mini.get("/api/v1/demo-hidden", include_in_schema=False)
            def demo_hidden():
                """Yopiq demo endpoint: OpenAPI ga chiqmaydi."""
                return {"hidden": True}

            cat = api_docs.catalog_for(mini)                         # kesh reaktiv: route o'zgardi
            ops = {f"{o.method} {o.path}": o for c in cat.by_slug.values() for o in c.ops}
            self.assertIn("GET /api/v1/demo-two", ops)
            self.assertIn("GET /api/v1/demo-hidden", ops)
            self.assertTrue(ops["GET /api/v1/demo-hidden"].hidden)
            self.assertNotIn("error", base.get_endpoint(cat, "GET", "/api/v1/demo-hidden"))
            after_map = knowledge.api_map(mini)
            self.assertNotEqual(before_map, after_map)               # AI xaritasi ham yangilandi
            self.assertEqual(base.search_api(cat, "demo-two")["matches"][0]["path"], "/api/v1/demo-two")
            cur, d = api_watch.observe(mini)
            self.assertIsNotNone(d)
            added = {x["key"] for x in d["ops_added"]}
            self.assertIn("GET /api/v1/demo-two", added)
            self.assertIn("GET /api/v1/demo-hidden", added)
            text = api_watch.changes_text(mini)
            self.assertIn("+ yangi API: GET /api/v1/demo-two", text)
            self.assertIn("+ yangi API: GET /api/v1/demo-hidden", text)
            api_watch.reset_state(mini)

    def test_guide_and_ai_notes_are_reloaded_when_files_change(self):
        from apps.ai_chat import knowledge
        from apps.retail_admin import api_docs

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            guide = root / "DEMO.md"
            guide.write_text("# Birinchi sarlavha\n\nEski matn.\n", encoding="utf-8")
            with mock.patch.object(api_docs, "DOCS_DIR", root), mock.patch.object(api_docs, "GUIDES", [("demo", "DEMO.md")]):
                api_docs._GUIDE_CACHE.clear()
                first = api_docs.render_guide("demo")
                self.assertIn("Eski matn", first.html)
                guide.write_text("# Yangi sarlavha\n\nYangi matn — kattaroq.\n", encoding="utf-8")
                second = api_docs.render_guide("demo")                # mtime/size o'zgardi — kesh yangilanadi
                self.assertIn("Yangi matn", second.html)
                self.assertNotIn("Eski matn", second.html)
            notes = root / "AI_KNOWLEDGE.md"
            notes.write_text("# Eski\n\n- eski yangilik\n", encoding="utf-8")
            with mock.patch.object(knowledge, "AI_KNOWLEDGE_PATH", notes):
                knowledge._RECENT_CACHE.clear()
                n1 = knowledge.recent_notes()
                self.assertIn("eski yangilik", n1)
                notes.write_text("# Yangi\n\n- yangi yangilik\n", encoding="utf-8")
                n2 = knowledge.recent_notes()
                self.assertIn("yangi yangilik", n2)
                self.assertNotIn("eski yangilik", n2)

    def test_1c_entity_fingerprint_changes_when_docs_change(self):
        from apps.retail_admin import api_docs_1c as docs_1c

        before = docs_1c.fingerprint()
        entity = docs_1c.BY_CODE["STOCK"]
        entity.keys.append(docs_1c.EntityKey("__demo_key__", "yo'q", "test"))
        try:
            self.assertNotEqual(docs_1c.fingerprint(), before)
        finally:
            entity.keys.pop()
        self.assertEqual(docs_1c.fingerprint(), before)

    def test_diff_reports_entity_keys_and_guides(self):
        from apps.ai_chat import api_watch

        old = {
            "ops": {"GET /a": {"purpose": "Eski vazifa", "category": "x", "hidden": False, "digest": "1"},
                    "GET /gone": {"purpose": "O'chadi", "category": "x", "hidden": False, "digest": "1"}},
            "entities": {"STOCK": {"title": "Qoldiq", "purpose": "p", "methods": ["POST"], "keys": ["a", "b"], "digest": "1"}},
            "guides": {"1c": {"file": "A.md", "title": "1C", "digest": "1"}},
            "one_c": {"rules": ["eski"]},
        }
        new = {
            "ops": {"GET /a": {"purpose": "Yangi vazifa", "category": "x", "hidden": False, "digest": "2"},
                    "GET /new": {"purpose": "Yangi endpoint", "category": "x", "hidden": True, "digest": "1"}},
            "entities": {"STOCK": {"title": "Qoldiq", "purpose": "p", "methods": ["POST", "PATCH"], "keys": ["a", "c"], "digest": "2"},
                         "NEW": {"title": "Yangi", "purpose": "p", "methods": ["POST"], "keys": ["x"], "digest": "1"}},
            "guides": {"1c": {"file": "A.md", "title": "1C", "digest": "2"},
                       "new": {"file": "B.md", "title": "Yangi qo'llanma", "digest": "1"}},
            "one_c": {"rules": ["yangi"]},
        }
        d = api_watch.diff(old, new)
        self.assertFalse(d["equal"])
        self.assertEqual([x["key"] for x in d["ops_added"]], ["GET /new"])
        self.assertEqual([x["key"] for x in d["ops_removed"]], ["GET /gone"])
        self.assertEqual([x["key"] for x in d["ops_changed"]], ["GET /a"])
        ent = d["entities_changed"][0]
        self.assertEqual((ent["code"], ent["keys_added"], ent["keys_removed"]), ("STOCK", ["c"], ["b"]))
        self.assertEqual(ent["methods_new"], ["POST", "PATCH"])
        self.assertEqual({x["slug"] for x in d["guides_changed"]}, {"1c"})
        self.assertEqual({x["slug"] for x in d["guides_added"]}, {"new"})
        self.assertTrue(d["meta_changed"])
        text = api_watch.format_diff(d)
        for needle in ("+ yangi API: GET /new", "- olib tashlangan API: GET /gone", "~ o'zgargan API: GET /a",
                       "1C STOCK", "kalit qo'shildi: c", "yangi 1C turi: NEW", "qo'llanma yangilandi"):
            self.assertIn(needle, text)

    def test_baseline_difference_reaches_the_system_prompt(self):
        from apps.ai_chat import agent, api_watch, knowledge
        from apps.ai_chat.scope import Scope
        from apps.user.models import UserType

        import app as app_module

        cur = api_watch.manifest(app_module.app)
        old = json.loads(json.dumps(cur))
        old["ops"]["GET /api/v1/eski-demo"] = {"purpose": "Eski endpoint", "category": "sync", "hidden": False, "digest": "deadbeef"}
        old.pop("digest", None)
        old["digest"] = "old-demo-digest"
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "API_REGISTRY.json"
            p.write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
            with mock.patch.object(api_watch, "BASELINE_PATH", p):
                api_watch.reset_state()
                text = agent.system_prompt(Scope.of(SimpleNamespace(id=1, username="u", user_type=UserType.ADMIN,
                                                                    admin_sections=None, company_id=1)),
                                           app_module.app)
                self.assertIn("API O'ZGARISHLARI", text)
                self.assertIn("- olib tashlangan API: GET /api/v1/eski-demo", text)
                self.assertEqual(text, agent.system_prompt(Scope.of(SimpleNamespace(
                    id=1, username="u", user_type=UserType.ADMIN, admin_sections=None, company_id=1)), app_module.app))
                self.assertIn("GET /api/v1/eski-demo", knowledge.recent_notes(app=app_module.app))
        api_watch.reset_state()

    def test_api_changes_tool_exists_and_returns_report(self):
        from apps.ai_chat import tools
        from apps.ai_chat.scope import Scope
        from apps.mcp_server import tools as mcp_tools
        from apps.user.models import UserType

        import app as app_module

        scope = Scope.of(SimpleNamespace(id=1, username="u", user_type=UserType.ADMIN, admin_sections=None, company_id=1))
        self.assertIn("api_changes", [t.name for t in tools.specs(scope)])
        self.assertIn("api_changes", mcp_tools.BY_NAME)
        ctx = tools.Ctx(session=None, scope=scope, app=app_module.app)
        out = asyncio.run(tools.execute(ctx, "api_changes", {}))
        self.assertIsNone(out.error)
        content = out.content
        self.assertEqual(set(content["counts"]), {"ops", "hidden", "entities", "guides"})
        self.assertTrue(content["health"]["ok"])
        self.assertIn("endpoint", out.summary)


if __name__ == "__main__":
    unittest.main()
