"""Integratsiyani o'rganish vositalari: sinov rejimi (dry-run), sinov API kaliti, «Integrator» roli.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_integrator.py' -v
"""
import json
import os
import unittest

import httpx

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")
URL = "/api/v1/sync/from-1c"


class DryRunUnitTests(unittest.TestCase):
    def test_supported_types_exclude_what_cannot_be_rolled_back(self):
        from apps.retail_admin import api_docs_1c as docs_1c
        from apps.sync import dry_run

        for code in ("CUSTOMER", "BRANCH", "SALE", "SALE_CANCEL", "RETURN_CANCEL", "SALE_UPDATE", "NO_BARCODE"):
            self.assertNotIn(code, dry_run.SUPPORTED)          # markaziy baza, sotuv hujjatlari, navbat — qaytarib bo'lmaydi
        self.assertTrue(dry_run.SUPPORTED <= set(docs_1c.BY_CODE))
        for code in ("PRODUCT", "PRICE", "STOCK", "STOCK_TRANSFER", "WRITE_OFF", "INVENTORY_AUDIT", "PROMOTION"):
            self.assertIn(code, dry_run.SUPPORTED)

    def test_test_key_is_marked_by_its_own_prefix(self):
        from types import SimpleNamespace

        from apps.apikey import service
        from apps.apikey.control_models import generate_key

        self.assertEqual(service.SANDBOX_PREFIX, "mx1c_test_")
        self.assertTrue(service.is_sandbox(SimpleNamespace(prefix="mx1c_test_")))
        for _ in range(200):                                    # oddiy kalit hech qachon sinov kalitiga o'xshab qolmaydi
            self.assertFalse(service.is_sandbox(SimpleNamespace(prefix=generate_key()[:10])))


class DocumentCheckTests(unittest.TestCase):
    def test_types_that_cannot_run_are_checked_against_the_docs(self):
        from apps.ai_chat import integration
        from apps.sync import dry_run

        self.assertIsNone(integration.document_check("POST", {"entity_type": "STOCK", "items": [{}]}))     # bu tur haqiqatan bajariladi
        out = integration.document_check("PATCH", {"entity_type": "customer", "items": [{"external_id": "C-1", "name": "Ali"}, "x", {"name": "B"}]})
        self.assertEqual((out["mode"], out["ok"], out["processed"], out["items_with_missing_keys"]), ("document_check", True, 3, 2))
        self.assertEqual(out["problems"], [{"item": 1, "problem": "element obyekt ({…}) bo'lishi kerak"}, {"item": 2, "missing_required": ["external_id"]}])
        self.assertIn("PATCH usulini qo'llamaydi", out["method_note"])
        self.assertIn("get_1c_entity", out["note"])
        sale = integration.document_check("POST", {"entity_type": "SALE", "items": [{"external_id": "S-1", "items": [{"product_external_id": "P", "quantity": 1}]}]})
        self.assertEqual((sale["problems"], sale["required_keys"]), ([], ["external_id", "items"]))
        self.assertIn("Mavjud turlar: CATEGORY", integration.document_check("POST", {"entity_type": "ZZZ", "items": [{}]})["error"])
        from apps.retail_admin import api_docs_1c as docs_1c
        for code in set(docs_1c.BY_CODE) - dry_run.SUPPORTED:                    # har qo'llanmaydigan tur tekshiriladi, rad etilmaydi
            self.assertEqual(integration.document_check("POST", {"entity_type": code, "items": [{}]})["mode"], "document_check", code)


class GuideTests(unittest.TestCase):
    def test_guides_exist_are_registered_and_match_the_code(self):
        from apps.base import errors
        from apps.retail_admin import ai_assistant as base
        from apps.retail_admin import api_docs as apidocs
        from apps.retail_admin import api_docs_1c as docs_1c
        from apps.sync import dry_run

        slugs = dict(apidocs.GUIDES)
        self.assertEqual((slugs["quickstart"], slugs["errors"], slugs["changelog"]), ("1C_QUICKSTART.md", "API_ERRORS.md", "API_CHANGELOG.md"))
        listed = [g["slug"] for g in base.read_guide("")["guides"]]
        for slug in ("quickstart", "errors", "changelog"):
            self.assertIn(slug, listed)
        quick = (apidocs.DOCS_DIR / "1C_QUICKSTART.md").read_text(encoding="utf-8")
        for code in dry_run.SUPPORTED:                                # sinov rejimidagi turlar ro'yxati kod bilan bir xil
            self.assertIn(f"`{code}`", quick)
        for code in ("WAREHOUSE", "PRODUCT", "PRICE", "STOCK"):       # misollar hujjatdagi haqiqiy misollardan
            example = json.loads(docs_1c.BY_CODE[code].example_for("POST"))
            self.assertIn(json.dumps(example, ensure_ascii=False, indent=2), quick)
        for needle in ("X-API-KEY", "?dry_run=1", "X-Dry-Run: 1", "mx1c_test_", "```bsl", "HTTPСоединение", "ВызватьHTTPМетод", "ЗаписатьJSON"):
            self.assertIn(needle, quick)
        found = base.read_guide("quickstart", "1C kodi")
        self.assertIn("HTTPСоединение", json.dumps(found, ensure_ascii=False))       # yordamchi 1C namunasini shu yerdan oladi
        errs = (apidocs.DOCS_DIR / "API_ERRORS.md").read_text(encoding="utf-8")
        for code in {code for _rx, code, _fn in errors.SYNC_REASON_RULES} | {"BARCODE_TAKEN", "SCALE_PLU_TAKEN", "REJECTED"}:
            self.assertIn(f"`{code}`", errs, code)                    # koddagi har xato kodi lug'atda bor
        self.assertIn("dry_run", (apidocs.DOCS_DIR / "API_CHANGELOG.md").read_text(encoding="utf-8"))


if TEST_POSTGRES_URL:
    from tests import test_ai_chat as A

    class IntegratorTests(A.AiChatTests):
        async def setup(self):
            from apps.retail_admin import di
            from apps.user.jwt_handler import create_access_token
            from apps.user.models import User, UserType

            await self.world()
            di._current_section.set("ai")
            async with self.tenancy.tenant_session(self.tid) as s:
                self.dev = User(username="dev1c", email="d@c.uz", password="x", user_type=UserType.INTEGRATOR, company_id=self.tid)
                s.add(self.dev)
                await s.commit()
            token = lambda u: create_access_token({"sub": str(u.id), "username": u.username, "user_type": u.user_type.value, "tid": self.tid})  # noqa: E731
            self.tokens = {"admin": token(self.adm), "dev": token(self.dev), "manager": token(self.manager)}
            self.cookies["dev"] = {"retail_admin_token": self.tokens["dev"]}

        def api(self, who="admin", key=None):
            import app as app_module

            headers = {"X-API-KEY": key} if key else {"Authorization": "Bearer " + self.tokens[who]}
            return httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app), base_url="http://market.test", headers=headers)

        async def fingerprint(self) -> dict:
            """Kompaniya bazasidagi hamma jadvallarning mazmuni (qatorlar soni va yig'indisi)."""
            from sqlalchemy import text

            out = {}
            async with self.tenancy.tenant_session(self.tid) as s:
                names = (await s.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1"))).scalars().all()
                for name in names:
                    row = (await s.execute(text(
                        f'SELECT count(*), coalesce(md5(string_agg(t::text, \'|\' ORDER BY t::text)), \'\') FROM "{name}" t'))).one()
                    out[name] = (row[0], row[1])
            return out

        async def test_dry_run_checks_everything_and_saves_nothing(self):
            from apps.product.models import Product
            from apps.sync.models import SyncLog
            from sqlalchemy import func, select

            await self.setup()
            body = {"entity_type": "PRODUCT", "items": [{"external_id": "P-1", "name": "Olma sharbati 1L", "unit": "dona"}, {"name": "kodsiz"}]}
            before = await self.fingerprint()
            async with self.api() as client:
                for kwargs in ({"params": {"dry_run": "1"}}, {"headers": {"X-Dry-Run": "1"}}, {"json": {**body, "dry_run": True}}):
                    resp = await client.post(URL, **{"json": body, **kwargs})
                    data = resp.json()
                    self.assertEqual((resp.status_code, data["dry_run"], data["processed"], data["created"]), (200, True, 2, 1), data)
                    self.assertEqual(len(data["errors"]), 1)               # xatolar haqiqiydagidek ko'rsatiladi
                    self.assertEqual(await self.fingerprint(), before)     # baza o'zgarmadi (sinxron jurnali ham)
                # belgisiz — avvalgidek saqlanadi va javobda `dry_run` yo'q (kontrakt o'zgarmagan)
                real = await client.post(URL, json=body)
                self.assertEqual((real.status_code, real.json()["created"]), (200, 1))
                self.assertNotIn("dry_run", real.json())
                async with self.tenancy.tenant_session(self.tid) as s:
                    self.assertEqual((await s.execute(select(func.count()).select_from(Product).where(Product.external_id == "P-1"))).scalar(), 1)
                    self.assertEqual((await s.execute(select(func.count()).select_from(SyncLog))).scalar(), 1)
                # qaytarib bo'lmaydigan tur sinov rejimida rad etiladi
                before = await self.fingerprint()
                refused = await client.post(URL, params={"dry_run": "1"}, json={"entity_type": "CUSTOMER", "items": [{"external_id": "C-1", "name": "Ali"}]})
                self.assertEqual(refused.status_code, 400)
                self.assertIn("sinov rejimida qo'llanmaydi", json.dumps(refused.json(), ensure_ascii=False))
                self.assertEqual(await self.fingerprint(), before)

        async def test_every_supported_type_leaves_the_database_untouched(self):
            """Hujjatdagi har misol sinov rejimida yuboriladi (POST / PATCH / DELETE) — baza bayt-bayt o'zgarmaydi."""
            from apps.retail_admin import api_docs_1c as docs_1c
            from apps.sync import dry_run

            await self.setup()
            async with self.api() as client:
                # haqiqiy asos: misollardagi ombor, kategoriya, brend, tovar, kassa — keyingi turlar ularga tayanadi
                for code in ("CATEGORY", "BRAND", "WAREHOUSE", "PRODUCT", "CASHBOX"):
                    resp = await client.post(URL, json=json.loads(docs_1c.BY_CODE[code].example_for("POST")))
                    self.assertEqual(resp.status_code, 200, resp.text)
                before = await self.fingerprint()
                wrote = 0
                for code in sorted(dry_run.SUPPORTED):
                    entity = docs_1c.BY_CODE[code]
                    for method in entity.method_list:
                        resp = await client.request(method, URL, headers={"X-Dry-Run": "1"}, json=json.loads(entity.example_for(method)))
                        self.assertEqual(resp.status_code, 200, f"{method} {code}: {resp.text[:300]}")
                        data = resp.json()
                        self.assertTrue(data["dry_run"], f"{method} {code}")
                        wrote += data["created"] + data["updated"]
                        self.assertEqual(await self.fingerprint(), before, f"{method} {code} bazani o'zgartirdi")
                self.assertGreater(wrote, 5)                               # so'rovlar haqiqatan ishlagan (yozgan bo'lardi)

        async def test_test_key_and_integrator_can_never_write(self):
            from apps.apikey import service as apikey_service
            from apps.product.models import Product
            from sqlalchemy import func, select

            await self.setup()
            async with self.tenancy.control_session() as control:
                test_key, raw_test = await apikey_service.create_key(control, name="Yangi dasturchi", company_id=self.tid, sandbox=True)
                _real, raw_real = await apikey_service.create_key(control, name="1C", company_id=self.tid)
            self.assertTrue(raw_test.startswith("mx1c_test_"))
            self.assertEqual((test_key.prefix, raw_real.startswith("mx1c_test_")), ("mx1c_test_", False))
            body = {"entity_type": "PRODUCT", "items": [{"external_id": "P-9", "name": "Sinov tovari"}]}
            before = await self.fingerprint()
            for client in (self.api(key=raw_test), self.api("dev")):
                async with client:
                    # belgi bermasa ham — sinov rejimi; hech narsa saqlanmaydi
                    resp = await client.post(URL, json=body)
                    self.assertEqual((resp.status_code, resp.json()["dry_run"], resp.json()["created"]), (200, True, 1), resp.text)
                    self.assertEqual(await self.fingerprint(), before)
                    # boshqa har qanday yozuvchi so'rov — 403, tushunarli sabab bilan
                    for method, path in (("POST", "/api/v1/products/"), ("POST", "/api/v1/sales/"), ("DELETE", "/api/v1/products/1"),
                                         ("POST", "/api/v1/customers/transactions")):
                        denied = await client.request(method, path, json={})
                        self.assertEqual(denied.status_code, 403, f"{method} {path}: {denied.status_code}")
                    self.assertIn("Integrator hisobi", json.dumps((await client.post("/api/v1/products/", json={})).json(), ensure_ascii=False))
                    self.assertEqual(await self.fingerprint(), before)
                    self.assertLess((await client.get("/api/v1/products/categories")).status_code, 500)     # o'qish — taqiqlanmagan
            # oddiy kalit va ADMIN — avvalgidek yozadi; MANAGER — avvalgidek 403
            async with self.api(key=raw_real) as client:
                real = await client.post(URL, json=body)
                self.assertEqual((real.status_code, real.json()["created"]), (200, 1))
                self.assertNotIn("dry_run", real.json())
            async with self.tenancy.tenant_session(self.tid) as s:
                self.assertEqual((await s.execute(select(func.count()).select_from(Product).where(Product.external_id == "P-9"))).scalar(), 1)
            async with self.api("manager") as client:
                self.assertEqual((await client.post(URL, json=body)).status_code, 403)
                self.assertEqual((await client.post(URL, params={"dry_run": "1"}, json=body)).status_code, 403)

        async def test_integrator_role_sees_only_docs_assistant_and_log(self):
            from apps.ai_chat import agent, tools
            from apps.ai_chat.scope import Scope
            from apps.retail_admin.routes import ROLE_LABELS, ROLE_ORDER

            await self.setup()
            self.assertEqual(ROLE_LABELS["INTEGRATOR"], "Integrator (1C dasturchisi)")
            self.assertIn("INTEGRATOR", ROLE_ORDER)                                     # foydalanuvchi yaratishda tanlanadi
            scope = Scope.of(self.dev)
            self.assertEqual(scope.access, {"home": "ro", "api-docs": "ro", "sync": "ro", "ai": "rw"})
            names = [t.name for t in tools.specs(scope)]
            for tool in ("try_request", "integration_log", "integration_log_entry", "get_1c_entity", "read_guide", "run_sql"):
                self.assertIn(tool, names)
            self.assertNotIn("api_logs", names)                                          # to'liq API loglari — faqat SUPERADMIN
            prompt = agent.system_prompt(scope)
            self.assertIn("Integrator (INTEGRATOR)", prompt)
            self.assertIn("sync_queue:", prompt)                                         # o'z bo'limi — sinxron jurnali
            self.assertNotIn("customers:", prompt)
            for needle in ("SINOV REJIMIDA haqiqatan", 'read_guide("quickstart")', "1C tilidagi kod FAQAT so'ralganda", "?dry_run=1"):
                self.assertIn(needle, prompt)
            import app as app_module
            client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app), base_url="http://market.test", follow_redirects=False)
            client.cookies.update(self.cookies["dev"])
            async with client:
                for path in ("/retail-admin/ai", "/retail-admin/api-docs", "/retail-admin/integration", "/retail-admin/api-docs/guide/quickstart",
                             "/retail-admin/api-docs/guide/errors", "/retail-admin/api-docs/guide/changelog", "/retail-admin/sync"):
                    self.assertEqual((await client.get(path)).status_code, 200, path)
                for path in ("/retail-admin/products", "/retail-admin/customers", "/retail-admin/sales", "/retail-admin/users",
                             "/retail-admin/api-keys", "/retail-admin/ai/usage", "/retail-admin/api-logs"):
                    self.assertEqual((await client.get(path)).status_code, 303, path)    # yopiq bo'limlar
                state = (await client.get("/retail-admin/ai/state")).json()
                self.assertEqual((state["user"]["role_label"], state["api_docs"], state["can_try"], state["can_manage"]),
                                 ("Integrator", True, True, False))
                page = (await client.get("/retail-admin/ai")).text
                for needle in ("Sinab ko‘rish", 'id="aic-link-integration"', "1C dan qoldiqni qanday yuboraman?"):
                    self.assertIn(needle, page)
                docs = (await client.get("/retail-admin/api-docs")).text
                self.assertIn('href="/retail-admin/integration"', docs)
                self.assertIn("Tezkor boshlash", docs)

        async def test_assistant_checks_a_request_in_dry_run_and_reads_the_company_log(self):
            import time

            from apps.api_log import service

            await self.setup()
            body = {"entity_type": "PRODUCT", "items": [{"external_id": "P-5", "name": "Yangi tovar"}, {"name": "kodsiz"}]}
            async def business() -> dict:
                """Suhbatning o'z jadvallaridan (ai_…) tashqari hamma narsa."""
                return {name: value for name, value in (await self.fingerprint()).items() if not name.startswith("ai_")}

            before = await business()
            customers = {"entity_type": "CUSTOMER", "items": [{"external_id": "C-1", "name": "Ali", "fio": "x"}, {"phone_number": "+998901234567"}]}
            script = A.Script([("try_request", {"body": body}), ("try_request", {"method": "POST", "body": customers}),
                               ("try_request", {"body": {"items": []}})], "1 ta element o'tadi, ikkinchisida `external_id` yo'q.")
            events, _ = await self.play(self.dev, "Shu so'rovni tekshirib ber", script, who="dev")
            steps = [e for e in events if e["type"] == "step"]
            self.assertEqual(steps[0]["summary"], "Sinov: 2 ta element — 1 tasi qabul qilinardi, 1 tasida xato (hech narsa saqlanmadi)")
            self.assertIn('"dry_run": true', steps[0]["detail"]["json"])
            # bajarib sinab bo'lmaydigan tur RAD ETILMAYDI — hujjat bo'yicha tekshiriladi
            self.assertFalse(steps[1]["error"])
            self.assertEqual(steps[1]["summary"],
                             "Hujjat bo'yicha tekshirildi: 2 ta element — 1 tasida majburiy kalit yetishmaydi (bu tur sinab bajarilmaydi)")
            checked = json.loads([m["content"] for m in script.calls[1]["messages"] if m["role"] == "tool"][1])
            self.assertEqual((checked["mode"], checked["required_keys"]), ("document_check", ["external_id", "name"]))
            self.assertEqual(checked["problems"], [{"item": 0, "not_in_docs": ["fio"]}, {"item": 1, "missing_required": ["external_id", "name"]}])
            self.assertTrue(steps[2]["error"])
            sent = json.loads(next(m["content"] for m in script.calls[1]["messages"] if m["role"] == "tool"))
            self.assertEqual((sent["status"], sent["ok"], sent["response"]["created"], len(sent["response"]["errors"])), (200, True, 1, 1))
            self.assertEqual(await business(), before)                           # chatdan sinash ham hech narsa saqlamaydi
            # MANAGER hujjatni o'qiydi, lekin so'rov yubora olmaydi — yo'lning o'zi rad etadi
            script = A.Script([("try_request", {"body": body})], "Sizda bu huquq yo'q.")
            self.cookies["manager"] = {"retail_admin_token": self.tokens["manager"]}
            events, _ = await self.play(self.manager, "Tekshir", script, who="manager")
            self.assertIn("rad etildi (403)", next(e for e in events if e["type"] == "step")["summary"])
            self.assertEqual(await business(), before)

            # jurnal: faqat shu kompaniyaning 1C so'rovlari
            saved = (service._redis_ok, service._redis_retry_at, list(service._MEMORY))
            service._MEMORY.clear()
            service._redis_ok, service._redis_retry_at = False, time.time() + 3600
            try:
                mine = {"direction": "in", "method": "POST", "path": "/api/v1/sync/from-1c", "duration_ms": 35, "source": "1c", "tenant": self.tid}
                await service.push({**mine, "id": "own-bad", "status_code": 200, "request_body": '{"entity_type": "STOCK", "password": "x"}',
                                    "response_body": '{"errors": ["qoldiq: product_external_id majburiy"], "processed": 3}'})
                await service.push({**mine, "id": "own-ok", "status_code": 200, "query": "dry_run=1", "response_body": '{"errors": [], "processed": 1}'})
                await service.push({**mine, "id": "foreign", "tenant": self.tid + 77, "status_code": 500, "error": "boshqa kompaniya"})
                await service.push({"direction": "in", "method": "GET", "path": "/retail-admin/products", "status_code": 200, "tenant": self.tid,
                                    "source": "web", "id": "web"})
                script = A.Script([("integration_log", {"status": "error"}), ("integration_log_entry", {"id": "own-bad"}),
                                   ("integration_log_entry", {"id": "foreign"})], "Bitta xato bor.")
                events, _ = await self.play(self.dev, "Oxirgi xatolarimni ko'rsat", script, who="dev")
                results = [json.loads(m["content"]) for m in script.calls[1]["messages"] if m["role"] == "tool"]
                self.assertEqual((results[0]["total"], [e["id"] for e in results[0]["entries"]]), (2, ["own-bad"]))
                self.assertIn("product_external_id majburiy", results[1]["response_body"])
                self.assertIn("topilmadi", results[2]["error"])                          # begona kompaniya yozuvi berilmaydi
                import app as app_module
                client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app), base_url="http://market.test", follow_redirects=False)
                client.cookies.update(self.cookies["dev"])
                async with client:
                    page = (await client.get("/retail-admin/integration")).text
                    self.assertIn("Hammasi (2)", page)
                    self.assertIn("sinov", page)
                    self.assertNotIn("boshqa kompaniya", page)
                    only_bad = (await client.get("/retail-admin/integration?status=error")).text
                    self.assertEqual((only_bad.count('data-entry="'), 'data-entry="own-bad"' in only_bad), (1, True))
                    self.assertEqual((await client.get("/retail-admin/integration/own-bad")).json()["status"], 200)
                    self.assertEqual((await client.get("/retail-admin/integration/foreign")).status_code, 404)
                    self.assertEqual((await client.get("/retail-admin/integration/web")).status_code, 404)
            finally:
                service._MEMORY.clear()
                service._MEMORY.extend(saved[2])
                service._redis_ok, service._redis_retry_at = saved[0], saved[1]

        async def test_assistant_can_explain_any_api_and_every_1c_type(self):
            from apps.ai_chat import agent, tools
            from apps.ai_chat.scope import Scope
            from apps.retail_admin import api_docs_1c as docs_1c

            await self.setup()
            import app as app_module
            prompt = agent.system_prompt(Scope.of(self.dev), app_module.app)
            for needle in ("ISTALGAN API haqida javob ber", "«ma'lumot bera olmayman» dema", "list_api_section(kalit)",
                           "haqida ham TO'LIQ javob ber", "sales — Sotuvlar (", "customer-mobile — Customer Mobile ("):
                self.assertIn(needle, prompt)
            async with self.tenancy.tenant_session(self.tid) as work:
                ctx = self.ctx(self.dev, work, "dev")
                # istalgan bo'lim: ro'yxat → bo'lim endpointlari → bitta endpoint hujjati
                sections = (await tools.execute(ctx, "list_api_section", {})).content["sections"]
                self.assertGreater(len(sections), 40)
                sales = (await tools.execute(ctx, "list_api_section", {"section": "sales"})).content
                self.assertEqual(sales["title"], "Sotuvlar")
                self.assertIn(("POST", "/api/v1/sales/"), [(e["method"], e["path"]) for e in sales["endpoints"]])
                by_title = (await tools.execute(ctx, "list_api_section", {"section": "oshxona v2"})).content
                self.assertGreater(by_title["total"], 50)
                missing = await tools.execute(ctx, "list_api_section", {"section": "yo'q-bo'lim"})
                self.assertTrue(missing.error)
                self.assertIn("sales — Sotuvlar", missing.content["sections"])
                doc = (await tools.execute(ctx, "get_endpoint", {"method": "POST", "path": "/api/v1/sales/"})).content
                self.assertEqual(doc["method"], "POST")
                self.assertTrue(doc["body"]["keys"])                                    # har kalit: turi, majburiyligi, izohi
                # sinab bo'lmaydigan turlar haqida ham to'liq ma'lumot bor: kalitlar izohi, usullar, misol
                for code in ("CUSTOMER", "BRANCH", "SALE", "SALE_CANCEL", "RETURN_CANCEL", "SALE_UPDATE", "NO_BARCODE"):
                    info = (await tools.execute(ctx, "get_1c_entity", {"code": code})).content
                    self.assertEqual(info["code"], code)
                    self.assertTrue(all(k["description"] for k in info["keys"]), code)
                    self.assertTrue(info["examples"] and info["methods"], code)
                    self.assertIn(code, docs_1c.BY_CODE)

        async def test_test_key_is_created_from_the_admin_panel(self):
            from apps.apikey.control_models import ApiKey
            from sqlalchemy import select

            await self.setup()
            import app as app_module
            client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app), base_url="http://market.test", follow_redirects=False)
            client.cookies.update(self.cookies["admin"])
            async with client:
                made = await client.post("/retail-admin/api-keys/create", data={"name": "Yangi dasturchi", "sandbox": "1"})
                self.assertEqual(made.status_code, 303)
                await client.post("/retail-admin/api-keys/create", data={"name": "1C asosiy"})
                page = (await client.get("/retail-admin/api-keys")).text
                self.assertIn("Sinov kaliti (hech narsani o‘zgartirmaydi)", page)
                self.assertEqual(page.count('>sinov</span>'), 1)
            async with self.tenancy.control_session() as control:
                keys = {k.name: k.prefix for k in (await control.execute(select(ApiKey).where(ApiKey.company_id == self.tid))).scalars().all()}
            self.assertEqual(keys["Yangi dasturchi"], "mx1c_test_")
            self.assertFalse(keys["1C asosiy"].startswith("mx1c_test"))

    for _name in [n for n in dir(A.AiChatTests) if n.startswith("test_") and n not in IntegratorTests.__dict__]:
        setattr(IntegratorTests, _name, None)


if __name__ == "__main__":
    unittest.main()
