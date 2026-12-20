"""Profil sahifasi dizayni: zamonaviy, gradientlarsiz; barcha funksiyalar/hooklar saqlangan."""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class ProfileDesignTests(unittest.TestCase):
    def setUp(self):
        self.html = (ROOT / "templates/retail_admin/profile.html").read_text()

    def test_no_gradients(self):
        self.assertNotIn("gradient", self.html.lower())

    def test_modern_layout_and_identity_present(self):
        for needle in (".pf-top", ".pf-id", ".pf-acc", ".pf-acc-stats", ".pf-metric", ".pf-facts",
                       ".pf-status", "pf-passkeys", ".pf-learn", ".pf-learn-foot",
                       ".pk-list", ".pk-item.here", ".pf-id-chips",
                       ".pf-ava-wrap", ".pf-ava-edit", ".pf-photo-btn", ".pf-photo-dlg"):
            self.assertIn(needle, self.html, needle)
        for text in ("Biometrik kirish yoqilgan", "Passkey hali qo‘shilmagan", "Hisob ma'lumotlari",
                     "Hisob holati", "Himoyalangan", "Mening passkey'larim", "Passkey nima?",
                     "pf-acc-title"):
            self.assertIn(text, self.html, text)

    def test_all_functional_hooks_are_preserved(self):
        for ident in ("passkeys", "pk-title", "pk-unsupported", "pk-reauth", "pk-add", "pk-add-form",
                      "pk-add-err", "pk-add-go", "pk-name", "pk-pass", "pk-rename", "pk-rename-form",
                      "pk-new-name", "pk-rename-err", "pk-delete", "pk-delete-form", "pk-delete-name",
                      "pk-delete-err", "pf-photo", "pf-photo-form", "pf-photo-file", "pf-photo-go",
                      "pf-photo-err", "pf-photo-pic", "pf-photo-del", "profil-surati"):
            self.assertIn(f'id="{ident}"', self.html, ident)
        for hook in ("data-pk-add", "data-pk-rename", "data-pk-delete", "/retail-admin/passkey/",
                     "/static/passkey/passkey.js", "pk-reauth", "data-avatar-open",
                     "/retail-admin/profile/avatar", "/retail-admin/profile/avatar/delete"):
            self.assertIn(hook, self.html, hook)
        # Jinja shartlari va tayyor matnlar saqlangan
        for text in ("{% if owner_error %}", "{% if passkeys %}", "{% for p in passkeys %}",
                     "Hali passkey qo'shilmagan", "Hamma kompaniyalar", "Surat yuklash",
                     "Suratni almashtirish", "Profil surati"):
            self.assertIn(text, self.html, text)


if __name__ == "__main__":
    unittest.main()
