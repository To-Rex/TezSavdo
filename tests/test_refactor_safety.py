"""Refactor xavfsizligi (1-bosqich): joriy xatti-harakatning golden qo'riqchisi.

Katta fayllarni bo'lishdan oldin: route inventari, OpenAPI sxemalari, API hujjatlari katalogi va MX Agent API
manifesti `tests/golden/refactor_baseline.json` ga yozilgan. Refactor davomida bu testlar o'tishi shart — URL,
metod, parametr, javob/tana kalitlari va hujjat tavsiflari o'zgarmaganini qo'riqlaydi.

Ataylab o'zgartirishdan keyin baseline yangilanadi:
    PYTHON_DOTENV_DISABLED=1 uv run python scripts/refresh_refactor_baseline.py
"""
from __future__ import annotations

import unittest

from tests import refactor_baseline_tool as tool


class RefactorBaselineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as app_module

        cls.app = app_module.app
        cls.golden = tool.load_snapshot()
        cls.current = tool.build(cls.app)

    def test_golden_baseline_exists(self):
        self.assertIsNotNone(self.golden, f"Golden yo'q: {tool.GOLDEN_PATH}")
        self.assertEqual(self.golden.get("version"), 1)
        self.assertGreater(self.golden.get("route_count", 0), 1000)
        self.assertTrue(self.golden.get("openapi_ops"))
        self.assertTrue(self.golden.get("catalog_ops"))

    def test_routes_openapi_catalog_and_ai_manifest_are_unchanged(self):
        diffs = tool.snapshot_differences(self.golden, self.current)
        self.assertEqual(diffs, [], "Refactor kontraktni o'zgartirdi:\n" + "\n".join(diffs[:80]))

    def test_refresh_script_check_passes(self):
        import subprocess
        import sys

        proc = subprocess.run(
            [sys.executable, str(tool.ROOT / "scripts" / "refresh_refactor_baseline.py"), "--check"],
            cwd=str(tool.ROOT), capture_output=True, text=True, timeout=120,
            env={**__import__("os").environ, "PYTHON_DOTENV_DISABLED": "1"},
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("OK:", proc.stdout)

    def test_panel_and_mobile_nasiya_routes_are_paired(self):
        """Ikki dublikat nasiya API oilasi (`/trade/api/nasiya` va `/api/v1/trade/nasiya`) bir xil qamrovda."""
        spec = self.app.openapi()
        paths = spec.get("paths") or {}
        panel_prefix = "/trade/api/nasiya/"
        mobile_prefix = "/api/v1/trade/nasiya/"
        # Hozirgi kodda faqat panelda qolgan yo'llar (xatti-harakat saqlanishi uchun sanab qo'yiladi)
        panel_only = {"/trade/api/nasiya/options", "/trade/api/nasiya/tariffs/{tariff_id}"}
        panel_extra_methods = {"/trade/api/nasiya/tariffs": {"post"}}
        pairs = 0
        for path, item in paths.items():
            if not path.startswith(panel_prefix):
                continue
            twin = mobile_prefix + path[len(panel_prefix):]
            if path in panel_only:
                self.assertNotIn(twin, paths, f"Kutilmagan mobile jufti: {twin}")
                continue
            self.assertIn(twin, paths, f"Panel yo'li uchun mobile jufti yo'q: {path}")
            expected = set(item) - panel_extra_methods.get(path, set())
            self.assertEqual(expected, set(paths[twin]), f"Metodlar farq qiladi: {path} ↔ {twin}")
            pairs += 1
        self.assertGreater(pairs, 10)
        # Panel-only yo'llar ham katalogda bo'lishi kerak (yo'qolmasin)
        for path in panel_only:
            self.assertIn(path, paths)

    def test_nasiya_api_routes_delegate_to_shared_handlers(self):
        """Ikki nasiya API oilasi bitta mantiqni ishlatadi: route modullarida faqat yupqa o'ramlar."""
        import ast

        root = tool.ROOT / "apps" / "nasiya"
        used: dict[str, set[str]] = {}
        for fname in ("routes.py", "api_routes.py"):
            tree = ast.parse((root / fname).read_text("utf-8"))
            names: set[str] = set()
            for node in tree.body:
                if not isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)):
                    continue
                decos = [ast.unparse(d) for d in node.decorator_list]
                if not any(d.startswith("router.") for d in decos):
                    continue
                if node.name == "nasiya_page":
                    continue
                calls = {
                    ast.unparse(sub.func).split(".", 1)[1]
                    for sub in ast.walk(node)
                    if isinstance(sub, ast.Call) and ast.unparse(sub.func).startswith("handlers.")
                }
                self.assertTrue(calls, f"{fname}:{node.name} umumiy handler chaqirmaydi")
                names |= calls
            used[fname] = names
        shared = used["routes.py"] & used["api_routes.py"]
        self.assertGreaterEqual(len(shared), 12)
        # Mobil API har bir endpointi uchun panelda ham o'sha umumiy handler ishlatiladi
        self.assertEqual(used["api_routes.py"] - used["routes.py"], set())


if __name__ == "__main__":
    unittest.main()
