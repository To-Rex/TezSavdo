"""Kassir/sotuvchi — faqat o'z kassasi (egasining talabi 2026-12-08).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_till_only_access -v

Muammo: `CASHIER`/`SALESMAN` `ROLE_ACCESS`da sales, returns, customers, products, ai … bo'limlarini ko'rardi
(`_STAFF_RO`), shu sabab login'dan keyin boshqa admin sahifalariga bemalol o'tib ketardi.

Qo'riqlanadigan qoidalar:

  * `access_of` kassir uchun bo'limlarni faoliyat turi bo'yicha qisqartiradi:
    magazin → faqat `home` (veb-kassa + profil); fitnes → `home` + `fitness`; oshxona → `home` + `kitchen`;
  * `ROLE_ACCESS` O'ZGARMAYDI (ruxsat muharriri va boshqa tekshiruvlar avvalgidek) — qulf faqat `access_of` da;
  * `admin_sections` `on` bilan ham kassir boshqa bo'limni ocha olmaydi (qulf eng oxirida);
  * boshqa rollar (SUPERADMIN, ADMIN, MANAGER, SUPERVISOR …) — 100% avvalgidek;
  * kompaniya keshda yo'q bo'lsa — ENG TOR to'plam (RETAIL), ya'ni kassir baribir boshqa sahifaga o'tmaydi;
  * `till_home_for` — kirish sahifasi; `landing_for` (login) va bosh sahifa yo'naltirishi shundan;
  * yopiq sahifaga urinish — `AdminForbidden(till=…)`, `app.py` handleri kassaga qaytaradi (bosh sahifaga emas);
  * kassirning o'z kassasi ochiq qoladi (`can_view`, `/kassa` → `home`), kassa sahifasida «Panelga qaytish» yo'q.
"""
import unittest
from unittest.mock import patch

from apps.retail_admin import di
from apps.user.models import User, UserType


def user(ut, **kw):
    return User(username="u", user_type=ut, **kw)


class TillAccessUnitTests(unittest.TestCase):
    """Bazasiz: faqat ruxsat xaritasi va yo'naltirish qoidalari."""

    def test_the_retail_cashier_sees_the_till_only(self):
        with patch.object(di, "tenant_business", return_value="RETAIL"):
            access = di.access_of(user(UserType.CASHIER))
        self.assertEqual(set(access), {"home"})

    def test_the_salesman_is_locked_the_same_way(self):
        with patch.object(di, "tenant_business", return_value="RETAIL"):
            self.assertEqual(set(di.access_of(user(UserType.SALESMAN))), {"home"})

    def test_fitness_cashier_keeps_the_fitness_module(self):
        """Fitnes kassiri check-in / a'zolar / smena sahifalarini ishlatadi — modul qoladi, qolgani yopiladi."""
        with patch.object(di, "tenant_business", return_value="FITNESS"):
            access = di.access_of(user(UserType.CASHIER))
        self.assertEqual(set(access), {"home", "fitness"})

    def test_kitchen_cashier_keeps_the_kitchen_module(self):
        with patch.object(di, "tenant_business", return_value="KITCHEN"):
            self.assertEqual(set(di.access_of(user(UserType.CASHIER))), {"home", "kitchen"})

    def test_the_rights_mode_inside_the_module_does_not_change(self):
        """Qulf faqat bo'limlarni qisqartiradi — huquq (ro/rw) avvalgidek."""
        with patch.object(di, "tenant_business", return_value="FITNESS"):
            self.assertEqual(di.access_of(user(UserType.CASHIER))["fitness"], "ro")
        with patch.object(di, "tenant_business", return_value="RETAIL"):
            self.assertEqual(di.access_of(user(UserType.CASHIER))["home"], "ro")

    def test_an_unknown_company_type_locks_to_the_retail_till(self):
        """Keshda kompaniya yo'q — xavfsiz tomon: kassir baribir faqat kassasida qoladi."""
        with patch.object(di, "tenant_business", return_value=None):
            self.assertEqual(set(di.access_of(user(UserType.CASHIER))), {"home"})

    def test_role_access_itself_is_untouched(self):
        """`ROLE_ACCESS` (ruxsat muharriri, boshqa testlar) o'zgarmaydi — kassir hali ham sales ni «ko'radi»."""
        self.assertIn("sales", di.ROLE_ACCESS["CASHIER"])
        self.assertIn("products", di.ROLE_ACCESS["CASHIER"])
        self.assertIn("ai", di.ROLE_ACCESS["CASHIER"])

    def test_an_override_cannot_reopen_a_page(self):
        """«Ochiq» (`on`) qilingan bo'lim ham kassirni qulfdan chiqarmaydi — qulf eng oxirida."""
        cashier = user(UserType.CASHIER, admin_sections={"sales": "on", "products": "on"})
        with patch.object(di, "tenant_business", return_value="RETAIL"):
            self.assertEqual(set(di.access_of(cashier)), {"home"})

    def test_other_roles_are_completely_unchanged(self):
        with patch.object(di, "tenant_business", return_value="RETAIL"):
            for ut in (UserType.ADMIN, UserType.MANAGER, UserType.SUPERVISOR, UserType.FINANCIST,
                       UserType.WAREHOUSE, UserType.MARKETING, UserType.CEO):
                self.assertGreater(len(di.access_of(user(ut))), 3, ut.value)
            self.assertIn("sales", di.access_of(user(UserType.SUPERVISOR)))
            self.assertIn("warehouses", di.access_of(user(UserType.WAREHOUSE)))

    def test_superadmin_is_never_locked(self):
        with patch.object(di, "tenant_business", return_value="RETAIL"):
            access = di.access_of(user(UserType.SUPERADMIN))
        self.assertIn("sales", access)
        self.assertIn("companies", access)

    def test_till_home_depends_on_the_company_type(self):
        for btype, path in (("RETAIL", "/retail-admin/kassa"),
                            ("FITNESS", "/retail-admin/fitness"),
                            ("KITCHEN", "/retail-admin/kitchen")):
            with patch.object(di, "tenant_business", return_value=btype):
                self.assertEqual(di.till_home_for(user(UserType.CASHIER)), path)
                self.assertEqual(di.till_home_for(user(UserType.SALESMAN)), path)

    def test_till_home_is_none_for_other_roles(self):
        with patch.object(di, "tenant_business", return_value="RETAIL"):
            for ut in (UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER, UserType.SUPERVISOR, UserType.WAREHOUSE):
                self.assertIsNone(di.till_home_for(user(ut)), ut.value)

    def test_the_till_paths_belong_to_the_open_sections(self):
        """Kassa sahifalari (`section_of`) kassirga ochiq bo'limga tushadi — qulf ularni yopmaydi."""
        self.assertEqual(di.section_of("/retail-admin/kassa"), "home")
        self.assertEqual(di.section_of("/retail-admin/profile"), "home")
        self.assertEqual(di.section_of("/retail-admin/passkey/register/options"), "home")
        self.assertEqual(di.section_of("/retail-admin/fitness/checkin"), "fitness")
        self.assertEqual(di.section_of("/retail-admin/kitchen/orders"), "kitchen")

    def test_the_forbidden_error_carries_the_till(self):
        with patch.object(di, "tenant_business", return_value="RETAIL"):
            err = di.AdminForbidden("sales", till=di.till_home_for(user(UserType.CASHIER)))
        self.assertEqual(err.till, "/retail-admin/kassa")
        self.assertEqual(err.section, "sales")
        # rahbarda kassa manzili yo'q — sahifa avvalgidek `/` ga qaytariladi
        self.assertIsNone(di.AdminForbidden("sales").till)

    def test_page_sections_are_closed_for_the_cashier(self):
        """Kassir uchun barcha boshqa bo'limlar yopiq — `can_view` aynan shu manbadan o'qiydi."""
        cashier = user(UserType.CASHIER)
        with patch.object(di, "tenant_business", return_value="RETAIL"):
            for sec in ("sales", "returns", "customers", "products", "warehouses", "cashboxes",
                        "users", "branches", "ai", "sync", "fiscal", "api-docs", "cashback"):
                self.assertFalse(di.can_view(cashier, sec), sec)
            self.assertTrue(di.can_view(cashier, "home"))
            self.assertTrue(di.can_view(cashier, di.PUBLIC))


if __name__ == "__main__":
    unittest.main()
