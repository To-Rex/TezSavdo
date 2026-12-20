"""Kiyim-kechak — alohida faoliyat turi, ichki mantiq esa to'liq RETAIL (magazin/supermarket) bilan bir xil.

    PYTHON_DOTENV_DISABLED=1 uv run python -m unittest tests.test_business_clothing -v

Egasining talabi (2026-12-13): kompaniya yaratish/tahrirlashda «Kiyim-kechak» alohida yo'nalish bo'lsin,
lekin orqa tomonda do'kon/supermarket ishlaydigan bo'lsin — barcha funksiyalar 100% saqlanadi.
"""
import unittest
from types import SimpleNamespace


class ClothingBusinessTypeTests(unittest.TestCase):
    def test_clothing_is_a_business_type(self):
        from apps.company.business import BUSINESS_TYPES, CLOTHING, normalize

        self.assertEqual(CLOTHING, "CLOTHING")
        self.assertIn(CLOTHING, BUSINESS_TYPES)
        self.assertEqual(BUSINESS_TYPES[CLOTHING], "Kiyim-kechak")
        self.assertEqual(normalize("clothing"), CLOTHING)
        self.assertEqual(normalize(" CLOTHING "), CLOTHING)

    def test_clothing_behaves_exactly_like_retail(self):
        from apps.company.business import business_context

        retail = business_context(SimpleNamespace(business_type="RETAIL"))
        cloth = business_context(SimpleNamespace(business_type="CLOTHING"))
        self.assertEqual(cloth["type"], "CLOTHING")
        self.assertEqual(cloth["label"], "Kiyim-kechak")
        self.assertEqual(cloth["brand"], "Kiyim-kechak")
        self.assertTrue(cloth["is_clothing"])
        self.assertFalse(cloth["is_kitchen"])
        self.assertFalse(cloth["is_fitness"])
        # Atamalar, bo'limlar va yashirilgan bo'limlar — RETAIL bilan AYNAN bir xil
        self.assertEqual(cloth["t"], retail["t"])
        self.assertEqual(cloth["sections"], {})
        self.assertEqual(cloth["hidden"], frozenset())
        self.assertEqual(cloth["t"]["products"], "Tovarlar")
        self.assertEqual(cloth["t"]["customers"], "Mijozlar")

    def test_retail_and_old_values_are_unchanged(self):
        from apps.company.business import business_context, normalize

        self.assertEqual(normalize(None), "RETAIL")
        self.assertEqual(normalize("SOMETHING"), "RETAIL")
        retail = business_context(None)
        self.assertEqual(retail["type"], "RETAIL")
        self.assertEqual(retail["brand"], "Retail")
        self.assertFalse(retail["is_clothing"])

    def test_company_menu_uses_the_short_label(self):
        from apps.retail_admin.routes import COMPANY_KIND_SHORT, _company_kind_label, _company_menu_rows

        self.assertEqual(COMPANY_KIND_SHORT["CLOTHING"], "Kiyim-kechak")
        self.assertEqual(_company_kind_label("CLOTHING"), "Kiyim-kechak")
        rows = _company_menu_rows([SimpleNamespace(
            id=7, name="Moda Kiyim", business_type="CLOTHING", db_name="company_7_db",
            logo_updated_at=None, status="active")])
        self.assertEqual(rows[0]["kind"], "Kiyim-kechak")
        self.assertEqual(rows[0]["business_type"], "CLOTHING")


class ClothingMarkupTests(unittest.TestCase):
    def setUp(self):
        from pathlib import Path
        root = Path(__file__).resolve().parent.parent
        self.base = (root / "templates/retail_admin/base.html").read_text("utf-8")
        self.companies = (root / "templates/retail_admin/companies.html").read_text("utf-8")

    def test_clothing_has_its_own_accent_and_badge(self):
        self.assertIn('html[data-biz="clothing"]{--accent:#6d28d9', self.base)
        self.assertIn('html[data-biz="clothing"][data-theme="dark"]{--accent:#c4b5fd', self.base)
        self.assertIn('biz.is_clothing', self.base)
        self.assertIn("Kiyim-kechak</span>", self.base)
        # Kompaniya menyusi: tur belgisi, filtri va rangi
        self.assertIn('data-kind="CLOTHING" role="tab">Kiyim-kechak', self.base)
        self.assertIn("CLOTHING: 'Kiyim-kechak'", self.base)
        self.assertIn('.cm-kind[data-kind="CLOTHING"]', self.base)

    def test_cashier_home_is_the_same_as_retail(self):
        from apps.retail_admin.di import TILL_HOME, TILL_SECTIONS

        self.assertEqual(TILL_HOME["CLOTHING"], TILL_HOME["RETAIL"])
        self.assertEqual(TILL_SECTIONS["CLOTHING"], TILL_SECTIONS["RETAIL"])

    def test_company_dialogs_list_every_business_type(self):
        # Ikkala dialog ham BUSINESS_TYPES dan chizadi — yangi tur avtomatik qo'shiladi
        self.assertEqual(self.companies.count("{% for k, label in business_types.items() %}"), 2)
        self.assertIn("c.business_type == 'CLOTHING'", self.companies)
        self.assertIn(">Kiyim-kechak</span>", self.companies)


if __name__ == "__main__":
    unittest.main()
