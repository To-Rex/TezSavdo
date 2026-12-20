"""Fitnes zalda standart yopiq admin panel bo'limlari + qo'lda ochish (`users.admin_sections = "on"`).

    uv run python -m unittest tests.test_fitness_hidden_sections -v

Egasining qarori (2026-12-02): fitnes zalda magazin uchun kerak bo'lgan ba'zi sahifalar standart YOPIQ,
lekin **qo'lda ochish va yopish saqlanadi** (foydalanuvchi sahifasidagi ruxsat jadvali).
Magazin va oshxonada yashiq ro'yxat bo'sh — xatti-harakat 100% avvalgidek.
"""
import unittest
from unittest.mock import patch


class FitnessHiddenSectionsTests(unittest.TestCase):
    """Bazasiz: yopiq ro'yxat va tuzatishlar mantiqi."""

    def test_the_list_matches_the_owner_decision(self):
        from apps.company.business import FITNESS_HIDDEN

        self.assertEqual(FITNESS_HIDDEN, frozenset({
            "promotions", "banners", "cashback", "customer-orders", "delivery-reports",
            "cart-removals", "stations", "currency", "customer-payments", "debt-due", "analysis",
        }))
        # Asosiy ish sahifalari HECH QACHON yopilmaydi
        for keep in ("home", "products", "sales", "customers", "warehouses", "fitness"):
            self.assertNotIn(keep, FITNESS_HIDDEN, keep)

    def test_only_fitness_hides_anything(self):
        from apps.company.business import business_context

        class F:
            business_type = "FITNESS"

        class K:
            business_type = "KITCHEN"

        class R:
            business_type = "RETAIL"

        class None_:
            business_type = None

        self.assertEqual(len(business_context(F())["hidden"]), 11)
        for t in (K(), R(), None_):
            self.assertEqual(business_context(t)["hidden"], frozenset(), "magazin/oshxona o'zgarmaydi")

    def test_fitness_exposes_the_flag(self):
        from apps.company.business import business_context

        class F:
            business_type = "FITNESS"

        biz = business_context(F())
        self.assertTrue(biz["is_fitness"])
        self.assertIn("hidden", biz)

    def test_default_access_drops_hidden_but_keeps_the_rest(self):
        from apps.retail_admin.di import apply_overrides

        base = {"home": "ro", "products": "rw", "promotions": "rw", "cashback": "ro", "sales": "rw"}
        hidden = frozenset({"promotions", "cashback"})
        out = apply_overrides(base, None, hidden=hidden)
        self.assertEqual(out, {"home": "ro", "products": "rw", "sales": "rw"})

    def test_market_unchanged(self):
        from apps.retail_admin.di import apply_overrides

        base = {"home": "ro", "promotions": "rw", "cashback": "ro"}
        self.assertEqual(apply_overrides(base, None, hidden=frozenset()), base,
                         "yopiq ro'yxat bo'sh — avvalgidek")

    def test_on_restores_a_hidden_section(self):
        from apps.retail_admin.di import apply_overrides

        base = {"home": "ro", "products": "rw", "promotions": "rw", "sales": "rw"}
        out = apply_overrides(base, {"promotions": "on"}, hidden=frozenset({"promotions"}))
        self.assertIn("promotions", out)
        self.assertEqual(out["promotions"], "rw", "rol bergan huquq qaytadi")

    def test_on_cannot_grant_a_section_the_role_lacks(self):
        from apps.retail_admin.di import apply_overrides

        base = {"home": "ro", "products": "ro"}          # rollarda cashback yo'q
        out = apply_overrides(base, {"cashback": "on"}, hidden=frozenset({"cashback"}))
        self.assertNotIn("cashback", out, "rol bermagan bo'limni on ham ochmaydi")

    def test_off_still_wins_and_home_is_never_closed(self):
        from apps.retail_admin.di import apply_overrides

        base = {"home": "ro", "products": "rw", "sales": "rw"}
        out = apply_overrides(base, {"sales": "off", "home": "off"}, hidden=frozenset())
        self.assertNotIn("sales", out)
        self.assertIn("home", out, "bosh sahifa yopilmaydi")

    def test_ro_still_downgrades(self):
        from apps.retail_admin.di import apply_overrides

        base = {"home": "ro", "products": "rw"}
        out = apply_overrides(base, {"products": "ro"}, hidden=frozenset())
        self.assertEqual(out["products"], "ro")

    def test_clean_overrides_accepts_on(self):
        from apps.retail_admin.di import clean_overrides

        self.assertEqual(clean_overrides({"promotions": "on"}), {"promotions": "on"})
        self.assertEqual(clean_overrides({"promotions": "maybe"}), None)
        self.assertEqual(clean_overrides({"nope": "on"}), None, "noma'lum bo'lim tashlanadi")

    def test_access_of_applies_the_current_company_type(self):
        """`access_of` joriy tenant turini o'qiydi — fitnesda yopiq, magazinda ochiq."""
        from apps.retail_admin import di
        from apps.user.models import User, UserType

        user = User(username="m", user_type=UserType.MANAGER)

        class T:
            business_type = "FITNESS"

        with patch.object(di, "_business_hidden", return_value=frozenset({"promotions"})):
            access = di.access_of(user)
        self.assertNotIn("promotions", access)
        self.assertIn("products", access)

        with patch.object(di, "_business_hidden", return_value=frozenset()):
            access = di.access_of(user)
        self.assertIn("promotions", access, "magazinda o'zgarmaydi")

    def test_superadmin_is_never_hidden(self):
        from apps.retail_admin import di
        from apps.user.models import User, UserType

        user = User(username="sa", user_type=UserType.SUPERADMIN)
        with patch.object(di, "_business_hidden", return_value=frozenset({"promotions"})):
            self.assertIn("promotions", di.access_of(user))

    def test_a_missing_tenant_does_not_hide_anything(self):
        """Tenant keshida yo'q bo'lsa — hech narsa yashirilmaydi (panelli ishlashdan to'xtamaydi)."""
        from apps.retail_admin import di

        with patch("config.tenancy.current_tenant_id", return_value=None):
            self.assertEqual(di._business_hidden(), frozenset())


if __name__ == "__main__":
    unittest.main()


class BusinessThemeTests(unittest.TestCase):
    """Panel ramkasi kompaniya turiga qarab rang oladi — oshxona kabi fitnes ham (2026-12-03).

    Egasining talabi: fitnes kompaniya tanlangan bo'lsa sahifa dizayni ham o'zgarishi kerak
    (xuddi Food kabi). Tuzilma, sahifalar va funksiyalar o'zgarmaydi — faqat urg'u ranglari.
    """

    def setUp(self):
        import pathlib

        root = pathlib.Path(__file__).resolve().parent.parent
        self.base = (root / "templates" / "retail_admin" / "base.html").read_text(encoding="utf-8")
        self.style = (root / "templates" / "retail_admin" / "fitness" / "_style.html").read_text(encoding="utf-8")

    def test_every_business_type_has_its_own_accent(self):
        """Magazin / oshxona / fitnes / kiyim / tashqi savdo — har biri o'z rangiga ega."""
        self.assertNotIn('data-biz="retail"', self.base, "magazin — asosiy rang (almashtirish kerak emas)")
        for kind in ("kitchen", "fitness", "clothing", "distribution"):
            self.assertIn(f'html[data-biz="{kind}"]{{--accent:', self.base, kind)
            self.assertIn(f'html[data-biz="{kind}"][data-theme="dark"]', self.base, f"{kind} qorong'i")

        def accent(kind: str) -> str:
            import re

            m = re.search(rf'html\[data-biz="{kind}"\]\{{--accent:(#[0-9a-f]{{6}})', self.base)
            self.assertIsNotNone(m, kind)
            return m.group(1)          # type: ignore[union-attr]

        colors = {accent("kitchen"), accent("fitness"), accent("clothing"), accent("distribution")}
        self.assertEqual(len(colors), 4, "har turning urg'u rangi boshqa bo'lsin")

    def test_fitness_accent_is_green(self):
        """Fitnes — yashil (mashq/sog'liq); oshxona — issiq to'q sariq."""
        import re

        kitchen = re.search(r'html\[data-biz="kitchen"\]\{--accent:(#[0-9a-f]{6})', self.base).group(1)
        fitness = re.search(r'html\[data-biz="fitness"\]\{--accent:(#[0-9a-f]{6})', self.base).group(1)

        def parts(color: str) -> tuple[int, int, int]:
            return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))   # type: ignore[return-value]

        kr, kg, _kb = parts(kitchen)
        fr, fg, _fb = parts(fitness)
        self.assertGreater(kr, kg, "oshxona qizilroq")
        self.assertGreater(fg, fr, "fitnes yashilroq")

    def test_fitness_buttons_use_the_accents_on_ink(self):
        """Urg'u fondagi tugma matni `--on-ink` bo'lsin — `--accent-ink` fonda o'qilmaydi."""
        self.assertIn(".ft-btn-primary{background:var(--accent);border-color:var(--accent);color:var(--on-ink)}",
                      self.style)
        self.assertIn("color:var(--on-ink)", self.style)
        # oddiy `.btn` ham fitnes sahifalarida urg'u rangida
        self.assertIn(".ft-page .btn", self.style)
        self.assertNotIn("color:var(--accent-ink);\n  border:1px solid var(--accent)", self.style)

    def test_fitness_info_tile_uses_the_accent_not_blue(self):
        """«Ko'rsatilgan/jami» plitkasi ko'k emas — kompaniya urg'usi bilan bir oilada."""
        self.assertNotIn(".ft-tile.t-info .num{color:var(--info)}", self.style)
        self.assertIn(".ft-tile.t-info .num{color:var(--accent-ink)}", self.style)

    def test_style_has_no_text_outside_style_tags(self):
        """CSS `<style>` tegidan TASHQARIDA matn qolmasin (2026-12-03 da shunday xato bo'lgan:
        kassa sahifasi yuqorisida CSS kodi ko'rinib turgan)."""
        import re

        outside = re.sub(r"<style>.*?</style>", "", self.style, flags=re.S)
        outside = re.sub(r"\{#.*?#\}", "", outside, flags=re.S)
        self.assertEqual(outside.strip(), "", "`<style>` tashqarisida matn qoldi")
        self.assertEqual(self.style.count("<style>"), self.style.count("</style>"),
                         "ochilgan/yopilgan `<style>` soni teng bo'lsin")

    def test_tile_layout_is_not_overridden_globally(self):
        """`.ft-tile` bir marta (vertikal) e'lon qilinadi; terminal sahifalaridagi gorizontal
        ko'rinish faqat `.ft-tiles .ft-tile` bilan cheklanadi.

        Aks holda bosh sahifa / kassa plitkalarida sarlavha, raqam va izoh yonma-yon bo'lib
        qoladi (egasining shikoyati 2026-12-03: «kassa yuqorisi hunuk»)."""
        import re

        css = "\n".join(re.findall(r"<style>(.*?)</style>", self.style, re.S))
        base_decls = re.findall(r"(?m)^\.ft-tile\{([^}]*)\}", css)
        self.assertEqual(len(base_decls), 1, "`.ft-tile` faqat bir marta e'lon qilinsin")
        self.assertIn("display:block", base_decls[0])
        # gorizontal ko'rinish — `.ft-tiles` ichida
        self.assertIn(".ft-tiles .ft-tile{display:flex", css)
        self.assertNotIn("\n.ft-tile{display:flex", css)

    # ------------------------------------------------------------------ dizayn tizimi
    # Egasining talabi (2026-12-04): sahifa elementlari PREMIUM ko'rinishi va simmetriyasi
    # ataylab qurilgan bo'lsin. Quyidagi tekshiruvlar shu tizimni qo'riqlaydi — o'lchov
    # tokenlari, teng balandlik qoidasi va yagona tugma uslubi.

    def test_design_tokens_are_declared_once(self):
        """O'lchov tokenlari (`--ft-*`) bir marta e'lon qilinadi — sahifalar bir ritmda turadi."""
        import re

        for token in ("--ft-gap", "--ft-pad", "--ft-r", "--ft-ctl", "--ft-lift"):
            # `--ft-lift` qorong'i mavzuda ataylab boshqacha (soyasimon) — 2 ta e'lon normal
            expected = 2 if token == "--ft-lift" else 1
            self.assertEqual(len(re.findall(rf"{token}:", self.style)), expected, token)

    def test_cards_do_not_stretch_outside_grids(self):
        """`.ft-card` da global `height:100%` BO'LMASIN.

        Vertikal oqimda (kartalar ustma-ust) u har kartani cho'zib, sahifani buzadi —
        teng balandlik faqat to'r ichida kerak (`.ft-grid > .ft-card` kabi)."""
        import re

        block = re.search(r"(?m)^\.ft-card\{([^}]*)\}", self.style).group(1)
        self.assertNotIn("height:100%", block, "vertikal oqimda karta cho'ziladi")
        self.assertIn(".ft-grid > .ft-card", self.style)

    def test_form_buttons_use_the_accent(self):
        """Forma ichidagi oddiy tugma (`Saqlash`, `Sotish`) ham urg'u rangida.

        `.btn` klassi qo'yilmagan tugmalar panelning qora rangida qolib, sahifa
        «chala» ko'rinardi (2026-12-04 da topildi)."""
        self.assertIn(".ft-page .ft-form button:not(.ghost)", self.style)
        self.assertIn("background:var(--accent)", self.style)

    def test_checkbox_keeps_its_own_size(self):
        """Chekbox maydon o'lchamini (`--ft-ctl`) OLMAYDI — aks holda 38px kub bo'lib qoladi."""
        self.assertIn(".ft-toolbar input[type=checkbox]", self.style)
        self.assertIn("min-height:0", self.style)

    def test_table_links_are_not_green(self):
        """Jadval qatoridagi ism yashil bo'lmasin — har qator yashil bo'lsa ko'z charchaydi."""
        self.assertIn("table.ft-t a{color:var(--ink);text-decoration:none}", self.style)
        self.assertIn("table.ft-t a:hover{color:var(--accent-ink)", self.style)

    # ------------------------------------------------------------------ joylashuv
    # Egasining shikoyati (2026-12-04): elementlar bir-birining ustiga chiqardi, jadval
    # tor ustunda tashqariga chiqardi, ikki ustun balansi buzilardi.

    def test_card_is_a_container_for_width_based_layout(self):
        """`.ft-card` — container konteksti: ichidagi jadval KARTANING kengligini biladi.

        Shu sabab tor ustunda jadval viewport'dan qat'i nazar kartochkaga aylanadi."""
        self.assertIn("container-type:inline-size", self.style)
        self.assertIn("container-name:ftcard", self.style)
        self.assertIn("@container ftcard", self.style)

    def test_tables_stack_inside_narrow_cards(self):
        """Tor kartada jadval `stack` rejimiga o'tadi — ustun sarlavhasi `data-l` dan olinadi."""
        self.assertIn("table.ft-t.stack", self.style)
        self.assertIn('td[data-l]::before{content:attr(data-l)', self.style)

        import glob
        import pathlib
        import re

        root = pathlib.Path(__file__).resolve().parent.parent / "templates" / "retail_admin" / "fitness"
        for f in sorted(glob.glob(str(root / "*.html"))):
            html = pathlib.Path(f).read_text(encoding="utf-8")
            for tbl in re.findall(r'<table class="ft-t stack">.*?</table>', html, re.S):
                body = re.search(r"<tbody>(.*?)</tbody>", tbl, re.S)
                if not body:
                    continue
                b = body.group(1)
                self.assertEqual(b.count("<tr"), b.count("</tr>"),
                                 f"{pathlib.Path(f).name}: `<tr>` ochilmagan/yopilmagan")
                if "<td" in b:
                    self.assertIn("data-l=", b, f"{pathlib.Path(f).name}: katakda `data-l` yo'q")

    def test_member_card_has_sticky_action_panel(self):
        """A'zo kartochkasi: asosiy ustun + yon panel (sticky) — pastda bo'sh joy qolmasin."""
        self.assertIn(".ft-detail{display:grid", self.style)
        self.assertIn(".ft-detail-side{position:sticky", self.style)

    def test_no_global_height_on_cards_in_vertical_flow(self):
        """Karta faqat to'r ichida teng balandlikda — vertikal oqimda cho'zilmaydi."""
        import re

        block = re.search(r"(?m)^\.ft-card\{([^}]*)\}", self.style).group(1)
        self.assertNotIn("height:100%", block)

    def test_kitchen_is_not_touched(self):
        """Oshxona mavzusi va uning chip'i avvalgidek qoladi."""
        self.assertIn('html[data-biz="kitchen"]{--accent:#c2410c', self.base)
        self.assertIn(".biz-chip", self.base)


if __name__ == "__main__":
    unittest.main()
