"""MX Agent sahifasi dizayni (`/retail-admin/ai`): tashqi mavzu fayli ulangan, mavjud funksiyalar saqlangan.

    uv run python -m unittest tests.test_ai_theme -v
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class AiThemeTests(unittest.TestCase):
    def test_theme_is_linked_after_the_legacy_style(self):
        html = (ROOT / "templates/retail_admin/ai.html").read_text()
        link = '<link rel="stylesheet" href="/static/retail_admin/ai_theme.css?v=6">'
        self.assertIn(link, html)
        self.assertLess(html.index("</style>"), html.index(link))        # eski uslubdan keyin — ustidan yozadi
        self.assertLess(html.index(link), html.index('id="aic"'))
        self.assertIn("Nimada yordam beray?", html)
        self.assertIn("Savol yozing yoki topshiriq bering…", html)

    def test_no_yellow_or_warm_accents(self):
        """Sahifada sariq/sarg'ish ohang bo'lmasin — yorug' va qorong'i mavzuda ham."""
        css = (ROOT / "static/retail_admin/ai_theme.css").read_text().lower()
        for bad in ("#c2410c", "#9a3412", "#faeae1", "#fb923c", "#fdba74", "#a16207",
                    "#fbf1dd", "#fbbf24", "#2a2110", "#ea580c", "#8a5a00", "#fdf4e0",
                    "#f59e0b", "#d97706", "#b45309", "#fcd34d", "#fde68a", "#fef3c7", "terrakota"):
            self.assertNotIn(bad, css)
        # `--warn` va `--orange` tokenlari ham sariq emas (indigo / teal-cyan)
        self.assertIn("--warn: #4f46e5", css)
        self.assertIn("--warn: #a5b4fc", css)
        self.assertIn("--orange: #0e7490", css)
        # Butun panel ramkasi shu sahifada bir ohangda (`:has` — eski brauzerda shunchaki qo'llanmaydi)
        self.assertIn("html:has(#aic)", css)
        self.assertIn("html[data-theme=\"dark\"]:has(#aic)", css)
        # Bog'liq AI qismlari ham sariq emas: diagramma palitrasi, ovozli suhbat, sahifadan so'rash belgisi
        chart = (ROOT / "templates/retail_admin/_ai_chart.html").read_text().lower()
        for bad in ("#eda100", "#c98500", "#eb6834", "#d95926"):
            self.assertNotIn(bad, chart)
        voice = (ROOT / "static/retail_admin/ai_voice.css").read_text().lower()
        for bad in ("#c2410c", "#fb923c", "#fdba74", "#f4f1ea", "#efebe1"):
            self.assertNotIn(bad, voice)
        ask = (ROOT / "templates/retail_admin/_ai_ask.html").read_text().lower()
        self.assertNotIn("#ffd166", ask)

    def test_no_gradients_anywhere_on_the_ai_page(self):
        """Egasining talabi: gradientlar ishlatilmasin — mavzu, diagramma, ovozli suhbat va widget ham tekis rangda."""
        for rel in ("static/retail_admin/ai_theme.css", "static/retail_admin/ai_voice.css",
                    "templates/retail_admin/_ai_chart.html", "templates/retail_admin/_ai_ask.html"):
            text = (ROOT / rel).read_text().lower()
            self.assertNotIn("gradient", text, rel)
        css = (ROOT / "static/retail_admin/ai_theme.css").read_text()
        self.assertIn("background: none;", css)                   # «O'ylayapti…» yozuvi ham gradient emas
        self.assertIn("background: var(--aic-paper);", css)       # sahifa va yozish zonasi tekis rang
        # Bo'sh holat — chapga tekislangan tahririy hero (markazdagi «Nimada yordam beray?» hunuk ko'rinmasin)
        self.assertIn(".aic .aic-empty h2", css)
        self.assertIn("grid-template-columns: auto minmax(0, 1fr)", css)
        self.assertIn("border-left: 3px solid var(--aic-accent-local)", css)
        self.assertIn("text-align: left", css)

    def test_mobile_fits_every_screen_without_hiding_functionality(self):
        css = (ROOT / "static/retail_admin/ai_theme.css").read_text()
        # tor ekranda yuqori qator ikki qatorga bo'linadi, provayder va model tanlovi ikkalasi ham qoladi
        self.assertIn("flex-wrap: wrap", css)
        self.assertIn(".aic-pick select + select", css)
        self.assertNotIn(".aic-pick select + select { display: none", css)
        self.assertNotIn(".aic-modes { display: none", css)
        # dialog va yozish maydoni ekrandan chiqib ketmaydi
        self.assertIn("100dvh", css)
        self.assertIn("env(safe-area-inset-bottom", css)
        self.assertIn("max-height: calc(100dvh - 16px)", css)
        self.assertIn("overflow-wrap: anywhere", css)

    def test_theme_file_is_scoped_and_preserves_existing_markup_hooks(self):
        css = (ROOT / "static/retail_admin/ai_theme.css").read_text()
        self.assertTrue((ROOT / "static/retail_admin/ai_theme.css").is_file())
        self.assertIn(".aic, .aic-dlg", css)
        self.assertIn("html[data-theme=\"dark\"] .aic", css)
        self.assertIn("prefers-reduced-motion", css)
        self.assertIn(".aic-orb svg { display: none; }", css)
        self.assertIn('content: "M"', css)
        self.assertEqual(css.count("{"), css.count("}"))
        # Dizayn yangilanishi mavjud klasslarni almashtirmaydi — faqat CSS ustidan yozadi
        for hook in (".aic-box", ".aic-send", ".aic-mic", ".aic-thread", ".aic-sugg", ".aic-side", ".aic-dlg"):
            self.assertIn(hook, css)

    def test_voice_settings_are_gone_and_superadmin_sharing_ui_is_present(self):
        html = (ROOT / "templates/retail_admin/ai.html").read_text()
        # Egasining talabi: dialogda «Ovozli savol» sozlamalari yo'q — ovoz doim yoqilgan, mahalliy tinyasr
        for gone in ('id="aic-voice-set"', 'id="vs-engine"', 'id="vs-prov"', 'id="vs-on"', 'id="vs-save"',
                     'id="vs-local"', 'id="vs-note"', 'id="vs-status"', 'renderVoiceSet', '/voice/settings'):
            self.assertNotIn(gone, html)
        # SUPERADMIN: boshqa kompaniya provayderini tanlab joriy kompaniyaga biriktirish / bir nechta kompaniyaga ulashish
        for present in ('id="aic-cross"', 'id="aic-cross-pick"', 'id="aic-cross-attach"', 'id="aic-cross-share"',
                        'id="aic-share-dlg"', 'id="aic-share-all"', 'id="aic-share-list"', 'id="aic-share-save"',
                        'id="aic-share-stop"', "Boshqa kompaniya provayderini biriktirish", "/providers/catalog",
                        "/providers/share"):
            self.assertIn(present, html, present)

    def test_owner_training_ui_is_present(self):
        html = (ROOT / "templates/retail_admin/ai.html").read_text()
        for needle in ('id="aic-owner-btn"', 'id="aic-owner-dlg"', 'id="aic-owner-text"', 'id="aic-owner-rec"',
                       "Ovozimni o‘qitish", "/retail-admin/voice/owner"):
            self.assertIn(needle, html, needle)
        self.assertIn(".aic-owner-link", (ROOT / "static/retail_admin/ai_theme.css").read_text())

    def test_critical_functional_markup_and_script_are_untouched(self):
        html = (ROOT / "templates/retail_admin/ai.html").read_text()
        for ident in ("aic-state", "aic-input", "aic-send", "aic-mic", "aic-provider", "aic-model", "aic-thread",
                      "aic-empty", "aic-sugg", "aic-chat", "aic-dlg", "aic-prm-dlg", "aic-form", "aic-voice-call"):
            # `aic-chat` — JS yaratadigan klass; shablonda uslubda bor
            if ident == "aic-chat":
                self.assertIn(".aic-chat", html)
            else:
                self.assertIn(f'id="{ident}"', html)
        # Klass nomlari o'zgartirilmagan (JS shularga tayanadi)
        for cls in ("aic-box", "aic-thread", "aic-msg", "aic-bubble", "aic-sugg", "aic-side", "aic-compose"):
            self.assertIn(cls, html)


if __name__ == "__main__":
    unittest.main()
