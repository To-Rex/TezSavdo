"""Kompaniya menyusi (yuqori navbar, SUPERADMIN) — qatorlar, qidiruv, tur belgisi, almashish.

    uv run python -m unittest tests.test_company_menu -v

Egasining talabi (2026-12-01): menyu chiroyli, qulay, ko'p kompaniya bo'lsa ham ishlatish oson.
Funksionallik 100% saqlanishi shart — almashish eski `POST /tenants/{id}/switch` bilan.
"""
import unittest


class _T:
    """Tenant o'rnini bosuvchi (test uchun)."""

    def __init__(self, id, name, business_type=None, db_name=None, logo=None):
        self.id = id
        self.name = name
        self.business_type = business_type
        self.db_name = db_name
        self.logo_updated_at = logo
        self.status = "active"


class CompanyMenuRowsTests(unittest.TestCase):
    def test_rows_carry_the_fields_the_menu_draws(self):
        from apps.retail_admin.routes import _company_menu_rows

        rows = _company_menu_rows([
            _T(1, "Lola Market", "RETAIL", "company_1_db"),
            _T(2, "Oqtepa Lavash", "KITCHEN", "company_2_db"),
            _T(3, "Olymp Fitness", "FITNESS", "company_3_db", logo="2026-12-01"),
        ])
        self.assertEqual([r["name"] for r in rows], ["Lola Market", "Oqtepa Lavash", "Olymp Fitness"])
        self.assertEqual([r["kind"] for r in rows], ["Magazin", "Oshxona", "Fitnes"])
        self.assertEqual([r["initial"] for r in rows], ["L", "O", "O"])
        self.assertEqual(rows[2]["db_name"], "company_3_db")
        self.assertTrue(rows[2]["logo"], "logotip belgisi o'tadi (menyuda rasm)")
        self.assertFalse(rows[0]["logo"])

    def test_unknown_business_type_reads_as_shop(self):
        """Eski/noma'lum tur magazin bo'lib ko'rinadi (boshqa joydagi `normalize` bilan bir xil)."""
        from apps.retail_admin.routes import _company_menu_rows

        rows = _company_menu_rows([_T(9, "Eski", None), _T(10, "G'alati", "SOMETHING")])
        self.assertEqual([r["kind"] for r in rows], ["Magazin", "Magazin"])
        self.assertEqual([r["business_type"] for r in rows], ["RETAIL", "RETAIL"])

    def test_search_by_name_id_and_db(self):
        from apps.retail_admin.routes import _company_menu_rows

        tenants = [
            _T(1, "Lola Market", "RETAIL", "company_1_db"),
            _T(2, "Olymp Fitness", "FITNESS", "company_2_db"),
            _T(10, "Chorsu Bozor", "RETAIL", "company_10_db"),
        ]
        # nom bo'yicha (registrga befarq)
        self.assertEqual([r["name"] for r in _company_menu_rows(tenants, query="FITNESS")], ["Olymp Fitness"])
        self.assertEqual([r["name"] for r in _company_menu_rows(tenants, query="lola")], ["Lola Market"])
        # id bo'yicha
        self.assertEqual([r["name"] for r in _company_menu_rows(tenants, query="2")], ["Olymp Fitness"])
        # baza kodi bo'yicha
        self.assertEqual([r["name"] for r in _company_menu_rows(tenants, query="company_10")], ["Chorsu Bozor"])
        # topilmasa — bo'sh
        self.assertEqual(_company_menu_rows(tenants, query="zzzz"), [])

    def test_missing_name_falls_back_to_the_id(self):
        from apps.retail_admin.routes import _company_menu_rows

        rows = _company_menu_rows([_T(7, "")])
        self.assertEqual(rows[0]["name"], "#7")
        self.assertEqual(rows[0]["initial"], "#")

    def test_limit_protects_a_huge_list(self):
        from apps.retail_admin.routes import COMPANY_MENU_LIMIT, _company_menu_rows

        tenants = [_T(i, f"Kompaniya {i}", "RETAIL") for i in range(1, COMPANY_MENU_LIMIT + 50)]
        self.assertEqual(len(_company_menu_rows(tenants)), COMPANY_MENU_LIMIT)

    def test_empty_tenant_list(self):
        from apps.retail_admin.routes import _company_menu_rows

        self.assertEqual(_company_menu_rows([]), [])


class CompanyMenuContractTests(unittest.TestCase):
    """Shablon va yo'l — almashish eski `switch` bilan qolishi."""

    def test_switch_route_is_unchanged(self):
        """Almashish YANGI yo'l emas — mavjud `POST /tenants/{id}/switch` (funksionallik saqlanadi)."""
        from apps.retail_admin.routes import router

        paths = {(m, r.path) for r in router.routes for m in getattr(r, "methods", set())}
        self.assertIn(("POST", "/retail-admin/tenants/{tenant_id}/switch"), paths)

    def test_menu_json_route_exists_for_big_lists(self):
        from apps.retail_admin.routes import router

        paths = {r.path for r in router.routes}
        self.assertIn("/retail-admin/companies/menu.json", paths)

    def test_template_keeps_the_fallback_form(self):
        """JS ishlamasa ham almashish mumkin — eski forma `companies-menu-fallback` ichida qoladi."""
        from pathlib import Path

        html = (Path(__file__).resolve().parents[1] /
                "templates/retail_admin/base.html").read_text()
        self.assertIn("companies-menu-fallback", html)
        self.assertIn('id="tenant-select"', html, "eski select saqlanadi")
        self.assertIn('id="cm-btn"', html)
        self.assertIn('id="cm-data"', html)
        self.assertIn('id="cm-q"', html)


if __name__ == "__main__":
    unittest.main()
