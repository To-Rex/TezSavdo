"""MX Agent API savollariga aniq javob beradi (egasining shikoyati 2026-12-05: «/api/v1/branch-data/1/sales?skip=0&limit=100
da is_bundle bor» degan edi — yo'q edi). Sabablar: aniq manzil (`/1/`, `?skip=`) shablonga mos kelmay «topilmadi» bo'lardi va
javob kalitlari 60 tada kesilardi. Endi manzil har qanday ko'rinishda topiladi, kalitlar to'liq, `field` bor-yo'qni aniq aytadi.
Bazasiz:

    uv run python -m unittest tests.test_ai_api_accuracy -v
"""
import unittest

SALES = "/api/v1/branch-data/{code}/sales"


class ApiAccuracyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as app_module

        from apps.retail_admin import api_docs as apidocs

        cls.cat = apidocs.catalog_for(app_module.app)

    def endpoint(self, path, method="", field=""):
        from apps.retail_admin import ai_assistant as base

        return base.get_endpoint(self.cat, method, path, field)

    def test_concrete_url_finds_the_template_with_every_response_key(self):
        for asked in ("/api/v1/branch-data/1/sales?skip=0&limit=100", "https://fit.mxsoft.uz/api/v1/branch-data/1/sales/",
                      "/branch-data/1/sales", SALES):
            out = self.endpoint(asked)
            self.assertEqual((out.get("method"), out.get("path")), ("GET", SALES), asked)
        out = self.endpoint("/api/v1/branch-data/1/sales?skip=0&limit=100")
        self.assertEqual(out["matched"]["path_params"], {"code": "1"})
        keys = [k["key"] for k in out["responses"][0]["keys"]]
        self.assertGreater(len(keys), 60)                          # avval 60 da kesilardi — is_bundle undan keyin turadi
        for k in ("[].items[].is_bundle", "[].items[].returned_quantity", "[].payments[].is_change"):
            self.assertIn(k, keys)
        self.assertIn("HAMMA kalitlar", out["keys_note"])

    def test_field_check_is_exact(self):
        out = self.endpoint("/api/v1/branch-data/1/sales?skip=0", "GET", "is_bundle")
        self.assertTrue(out["field_check"]["exists"])
        self.assertEqual(out["field_check"]["in_response"], ["[].items[].is_bundle"])
        made_up = self.endpoint("/api/v1/branch-data/1/sales", "GET", "bundle_price")["field_check"]
        self.assertFalse(made_up["exists"])
        self.assertIn("HOZIR YO'Q", made_up["note"])
        self.assertEqual(self.endpoint(SALES, "GET", "skip")["field_check"]["in_params"], ["skip"])
        self.assertTrue(self.endpoint(SALES, "GET", "items[].is_bundle")["field_check"]["exists"])

    def test_literal_segment_beats_a_parameter_and_unknown_path_is_reported(self):
        from apps.retail_admin import ai_assistant as base

        self.assertEqual(base._path_rank("/a/{id}", "/a/today"), 1)
        self.assertEqual(base._path_rank("/a/today", "/a/today"), 0)
        self.assertIsNone(base._path_rank("/a/{id}", "/a/today/x"))
        self.assertEqual(base._clean_path("https://h.uz/api/v1/x/?a=1#t"), "/api/v1/x")
        out = self.endpoint("/api/v1/bunday-yol-yoq/1")
        self.assertIn("topilmadi", out["error"])

    def test_search_puts_the_pasted_url_first(self):
        from apps.retail_admin import ai_assistant as base

        hit = base.search_api(self.cat, "/api/v1/branch-data/1/sales?skip=0&limit=100 da is_bundle bormi")["matches"][0]
        self.assertEqual((hit["method"], hit["path"]), ("GET", SALES))

    def test_tools_and_prompt_tell_the_model_how_to_answer(self):
        from apps.ai_chat import agent
        from apps.mcp_server import tools as mcp_tools

        self.assertIn('field="X"', agent.API_GUIDE)
        self.assertIn("Hozir:", agent.API_GUIDE)
        self.assertIn("Taklif:", agent.API_GUIDE)
        self.assertIn("field", mcp_tools.BY_NAME["get_endpoint"].schema["properties"])


if __name__ == "__main__":
    unittest.main()
