"""Admin panel yon menyusi pastidagi profil kartasi: chiroyli, /retail-admin/profile ga o'tadi.

    uv run python -m unittest tests.test_sidebar_profile -v
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class SidebarProfileTests(unittest.TestCase):
    def setUp(self):
        self.base = (ROOT / "templates/retail_admin/base.html").read_text()

    def test_sidebar_profile_card_links_to_profile(self):
        self.assertIn('class="sprof', self.base)
        self.assertIn('href="/retail-admin/profile"', self.base)
        self.assertIn('title="Profil va passkey sahifasiga o‘tish"', self.base)
        self.assertIn('aria-label="Profil:', self.base)
        self.assertIn("sprof-ava", self.base)
        self.assertIn("sprof-tx", self.base)
        self.assertIn("sprof-go", self.base)
        self.assertIn("Profil menyusi", self.base)          # yig'ilgan sidebarda menyu saqlanadi
        self.assertIn('id="side-profile"', self.base)
        self.assertIn('id="side-user-menu"', self.base)

    def test_logout_and_existing_controls_are_preserved(self):
        self.assertIn('class="sprof-out" href="/retail-admin/logout"', self.base)
        self.assertIn('href="/retail-admin/logout"', self.base)
        self.assertIn('id="user-menu"', self.base)          # yuqori o'ng menyu ham o'zgarmagan
        self.assertIn('id="user-btn"', self.base)

    def test_profile_card_styles_and_collapsed_state(self):
        for needle in (".sidebar>.foot .sprof{", ".sidebar>.foot .sprof:hover", ".sprof-tx b",
                       ".sprof-out", "html.sb-collapsed .sidebar>.foot .sprof{",
                       "html.sb-collapsed .sidebar>.foot .sprof-tx"):
            self.assertIn(needle, self.base, needle)


if __name__ == "__main__":
    unittest.main()
