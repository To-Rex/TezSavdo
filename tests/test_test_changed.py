"""`scripts/test_changed.py` — o'zgarishga tegishli testlarni tanlash (2026-12-12).

Kundalik ishda to'liq to'plam o'rniga faqat tegishli fayllar; xarita oshkora va test bilan qo'riqlanadi.
"""
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _module():
    spec = importlib.util.spec_from_file_location("test_changed", ROOT / "scripts" / "test_changed.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class MappingTests(unittest.TestCase):
    def test_app_module_selects_its_tests(self):
        mod = _module()
        picked = mod.map_tests(["apps/product/models_data.py"])
        self.assertIn("test_product_models", picked)
        self.assertIn("test_product_specs", picked)

    def test_static_asset_selects_its_page_tests(self):
        mod = _module()
        self.assertIn("test_shop_miniapp", mod.map_tests(["static/tgapp/shop.js"]))
        self.assertIn("test_landing", mod.map_tests(["templates/landing.html", "static/landing/demo-market.js"]))

    def test_migration_always_runs_migration_test(self):
        mod = _module()
        self.assertIn("test_migrations", mod.map_tests(["migrations/versions/fz3c4d5e6f7a_x.py"]))

    def test_changed_test_selects_itself(self):
        mod = _module()
        self.assertEqual(mod.map_tests(["tests/test_shop_miniapp.py"]), ["test_shop_miniapp"])

    def test_unknown_file_is_not_silently_ignored(self):
        mod = _module()
        self.assertEqual(mod.map_tests(["unknown/file.xyz"]), [])

    def test_high_risk_detection(self):
        mod = _module()
        self.assertTrue(mod.high_risk(["apps/sale/services.py"]))
        self.assertTrue(mod.high_risk(["config/tenancy.py"]))
        self.assertFalse(mod.high_risk(["static/tgapp/shop.js"]))
