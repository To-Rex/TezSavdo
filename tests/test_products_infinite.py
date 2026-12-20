"""Admin «Tovarlar»: sahifalash o'rniga cheksiz ro'yxat (infinite scroll) — real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_products_infinite.py' -v

Birinchi yuklash avvalgidek birinchi qismni beradi (endi «Oldingi / Keyingi» o'rniga yuklagich); keyingi qismlar
`?part=rows&page=N` bilan JSON bo'lib keladi: faqat qatorlar (jadval yoki karta), tez ko'rish ma'lumoti va davomi
bor-yo'qligi. Qismlar birga butun ro'yxatni xuddi shu tartibda, takrorsiz beradi; filtr, qidiruv, saralash va
«Muammolilar yuqorida» qismlarda ham ishlaydi; `span` bir so'rovda bir nechta qismni beradi (joyni tiklash);
oddiy `?page=N` havolasi va CSV o'zgarmagan.
"""
import json
import re
import unittest

from tests import test_products_attention as M
from tests import xlsx_util


class ProductsMobileMarkupTests(unittest.TestCase):
    """Telefon (<=640px) ko'rinishi — shablon darajasida (egasining talabi 2026-12-09).

    Jadval → kartochka o'tishini `base.html` ning umumiy `.rtable` tizimi qiladi; bu yerda
    tovar sahifasiga xos QOIDALAR qo'riqlanadi. Ma'lumot KAMAYMASIN: har katakning o'z
    `data-label` i bor (kartochkada yorliq bo'ladi), yordamchi ustunlar «batafsil» bilan
    ochiladi — funksiyalar 100% saqlanadi.
    """

    def setUp(self):
        from pathlib import Path
        self.src = (Path(__file__).resolve().parent.parent
                    / "templates" / "retail_admin" / "products.html").read_text()

    def _mobile_block(self) -> str:
        start = self.src.index("@media (max-width:640px){")
        # birinchi `@media (max-width:640px)` — mobil blok oxiri `@media (min-width:641px)`
        end = self.src.index("@media (min-width:641px)", start)
        return self.src[start:end]

    def test_every_row_cell_has_a_label_for_the_card(self):
        """Kartochkada yorliq bo'lishi uchun HAR `<td>` da `data-label` — ma'lumot yo'qolmaydi."""
        import re
        row = self.src[self.src.index("{% macro row_tr(p)"):]
        row = row[:row.index("{%- endmacro %}")]
        cells = re.findall(r"<td\b([^>]*)>", row)
        self.assertGreaterEqual(len(cells), 10, "jadval ustunlari")
        for attrs in cells:
            self.assertIn("data-label=", attrs, f"yorliqsiz katak: {attrs[:60]}")

    def test_the_mobile_block_hides_the_column_head(self):
        """Telefonda sarlavha ustunlari (TOVAR / ID / …) yashiriladi — kartochka o'z yorlig'ini beradi."""
        block = self._mobile_block()
        self.assertIn(".rtable-head{display:none", block.replace(" ", ""))

    def test_the_mobile_card_is_compact(self):
        """Kartochka ikki qatorli va zich (egasining talabi: «kichik va chiroyli»).

        ① avatar + nom (to'liq kenglik)  ② narx · qoldiq · birlik · belgilar + amallar.
        Shrift va o'lchamlar kichik, padding ixcham (~92px).
        """
        block = self._mobile_block()
        self.assertIn("flex-wrap:wrap", block)
        self.assertIn("padding:8px 10px", block)
        self.assertIn("font-size:12.5px", block)      # nom
        self.assertIn("font-size:9px", block)          # meta / SKU
        self.assertIn("width:26px", block.replace(" ", ""))   # avatar

    def test_the_action_buttons_are_icon_only_on_phones(self):
        """Amal tugmalari telefonda faqat IKONKA — matn joy egallab, 3-qator ochmasin.
        `title` / `aria-label` qoladi (ekran o'quvchi va sichqoncha uchun)."""
        block = self._mobile_block()
        self.assertIn('.prod-edit>span{display:none', block.replace(" ", ""))
        self.assertIn("width:28px;height:28px", block.replace(" ", ""))

    def test_the_global_rtable_justify_is_overridden(self):
        """`base.html` da `.rtable td{justify-content:space-between}` — matnni o'ngga
        surib yuborardi. Bu sahifada hamma katak CHAPDAN boshlanadi."""
        block = self._mobile_block()
        self.assertIn("justify-content:flex-start!important", block.replace(" ", ""))

    def test_the_attention_stripe_survives(self):
        """«Tugagan» / «Muddati o'tgan» — chap chetida rangli chiziq (kartochkada)."""
        block = self._mobile_block()
        self.assertIn("attn-expired{box-shadow:inset4px0", block.replace(" ", "")
                      .replace("inset3px0", "inset4px0"))
        self.assertIn("attn-out{box-shadow:inset3px0", block.replace(" ", ""))

    def test_the_blank_cells_do_not_take_space(self):
        """Bo'sh katak («—») telefonda ko'rinmasin — joy egallamasin."""
        block = self._mobile_block()
        self.assertIn("td.rt-nil", block.replace(" ", ""))

    def test_the_tier_labels_do_not_break_a_line(self):
        """Qoldiq yorlig'i («QOLDIQ») tor joyda 2 qatorga bo'linmasin — yorliq yashirilgan."""
        block = self._mobile_block()
        self.assertIn('td[data-label="Qoldiq"]{order:3', block.replace(" ", ""))

    def test_the_mobile_block_keeps_the_actions_and_hides_duplicate_icons(self):
        """Amallar («Kirim» / «Tahrirlash») KO'RINADI; «Belgilar» dagi takror ikonkalar yashiriladi."""
        block = self._mobile_block()
        self.assertIn('td[data-label="Amal"]', block)
        self.assertIn('td[data-label="Belgilar"] .prod-inline-edit{display:none', block.replace("!important", ""))

    def test_helper_columns_are_hidden_but_reachable(self):
        """ID / 1C / Qo'shilgan / shtrix — telefonda yashirin, «batafsil» bilan ochiladi."""
        block = self._mobile_block()
        for label in ("ID", "1C kodi", "Qo'shilgan", "Shtrix-kod"):
            self.assertIn(f'td[data-label="{label}"]', block, label)
        self.assertIn("tr.prod-m-open", block)
        self.assertIn(".prod-m-more", block)

    def test_the_desktop_view_is_untouched(self):
        """«Batafsil» tugmasi faqat telefonda ko'rinadi — kompyuterda jadval avvalgidek."""
        self.assertIn("@media (min-width:641px){ .prod-m-more{display:none!important} }", self.src)

    def test_the_more_button_does_not_open_the_quick_view(self):
        """«Batafsil» bosilganda tez ko'rish oynasi ochilmasin (`button` — istisno ro'yxatida)."""
        self.assertIn("window.prodMore = function (e, btn)", self.src)
        self.assertIn("e.stopPropagation()", self.src)
        self.assertIn("closest('a,button,input,select,textarea,label,summary')", self.src)


class ProductsInfiniteTests(M.ProductsAttentionTests):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        from apps.retail_admin import routes
        self._per = routes.PER_PAGE
        routes.PER_PAGE = 2
        self.addCleanup(lambda: setattr(routes, "PER_PAGE", self._per))
        await self.seed_products()

    async def part(self, query=""):
        resp = await self.page_html(("part=rows&" + query).rstrip("&"))
        return json.loads(resp)

    async def all_parts(self, query=""):
        """Brauzer qilganidek: birinchi sahifa, keyin davomi tugaguncha qismlar."""
        names = self.order_of(await self.page_html(query))
        page, guard = 2, 0
        while True:
            res = await self.part(f"page={page}&{query}".rstrip("&"))
            names += self.order_of(res["html"])
            guard += 1
            if not res["has_next"] or guard > 10:
                return names, res
            page = res["next_page"]

    async def test_first_page_has_loader_instead_of_pager(self):
        html = await self.page_html()
        self.assertEqual(self.order_of(html), ["Fanta", "Choy"])
        for needle in ('id="inf-more"', 'data-next="2"', 'data-shown="2"', 'data-total="6"', 'data-per="2"',
                       'id="inf-sentinel"', "Yana ko‘rsatish", "1–2 / 6 ta tovar", 'id="inf-top"'):
            self.assertIn(needle, html)
        for gone in ("← Oldingi", "Keyingi →", "prod-page-current"):
            self.assertNotIn(gone, html)
        self.assertNotRegex(html, r"\d+/\d+ sahifa")
        # JS'siz ham ishlaydi: tugma oddiy keyingi sahifa havolasi
        self.assertRegex(html, r'id="inf-btn" href="\?page=2"')
        # Oddiy ?page=N avvalgidek o'sha qismdan boshlaydi, «Boshidan» havolasi bilan
        html = await self.page_html("page=3")
        self.assertEqual(self.order_of(html), ["Don", "Alma"])
        self.assertIn("5–6 / 6 ta tovar", html)
        self.assertIn("↑ Boshidan", html)
        self.assertIn("Hammasi ko‘rsatildi", html)
        self.assertIn('data-next=""', html)

    async def test_parts_give_the_whole_list_in_order(self):
        names, last = await self.all_parts()
        self.assertEqual(names, ["Fanta", "Choy", "Elak", "Banan", "Don", "Alma"])
        self.assertEqual((last["shown"], last["has_next"], last["next_page"], last["count"]), (6, False, None, 2))
        res = await self.part("page=2")
        self.assertEqual((res["shown"], res["has_next"], res["next_page"]), (4, True, 3))
        # Faqat qatorlar: sahifa qobig'i, filtr formasi, dialoglar yo'q
        html = res["html"]
        self.assertEqual(len(re.findall(r"<tr ", html)), 2)
        self.assertTrue(html.lstrip().startswith("<tr "))
        for absent in ("<html", "<table", "prod-filter-form", "<dialog", "<script", "prod-kpi"):
            self.assertNotIn(absent, html)
        # Qator avvalgi ko'rinishda: belgi, tahrir tugmasi, rasm tugmasi, tez ko'rish ma'lumoti
        self.assertIn('class="prod-open attn-out"', html)
        self.assertIn("openEditDlg('dlg-edit', this)", html)
        self.assertIn("openImageDlg(this)", html)
        self.assertEqual(sorted(res["quick"]), sorted(str(self.ids[n]) for n in ("Elak", "Banan")))
        self.assertEqual(res["quick"][str(self.ids["Elak"])]["stock"], "-2")
        # Karta ko'rinishi
        res = await self.part("page=2&view=grid")
        self.assertEqual(len(re.findall(r"<article ", res["html"])), 2)
        self.assertNotIn("<tr ", res["html"])
        self.assertEqual(self.order_of(res["html"]), ["Elak", "Banan"])

    async def test_filters_sort_and_span(self):
        self.assertEqual((await self.all_parts("sort=name&dir=asc"))[0], ["Choy", "Fanta", "Banan", "Elak", "Alma", "Don"])
        self.assertEqual((await self.all_parts("pin=off"))[0], ["Fanta", "Elak", "Don", "Choy", "Banan", "Alma"])
        self.assertEqual((await self.all_parts("stock=zero"))[0], ["Fanta", "Elak", "Banan"])
        names, last = await self.all_parts("search=an")
        self.assertEqual(names, ["Fanta", "Banan"])
        self.assertEqual((last["count"], last["has_next"]), (0, False))
        # span: bitta so'rovda bir nechta qism (orqaga qaytganda joyni tiklash)
        res = await self.part("page=2&span=2")
        self.assertEqual(self.order_of(res["html"]), ["Elak", "Banan", "Don", "Alma"])
        self.assertEqual((res["shown"], res["has_next"], res["count"]), (6, False, 4))
        res = await self.part("page=1&span=2")
        self.assertEqual((res["shown"], res["has_next"], res["next_page"]), (4, True, 3))
        # noto'g'ri span — bitta qism; juda katta — chegaralanadi
        self.assertEqual((await self.part("page=2&span=abc"))["count"], 2)
        self.assertEqual((await self.part("page=1&span=99999"))["count"], 6)
        # span faqat qism so'rovida: oddiy sahifa hajmi o'zgarmaydi
        self.assertEqual(self.order_of(await self.page_html("span=3")), ["Fanta", "Choy"])
        # Excel avvalgidek — hammasi
        self.assertEqual(len(xlsx_util.table(await self.page_html("format=xlsx"), "Tovarlar")) - 1, 6)


for _name in [n for n in dir(M.ProductsAttentionTests) if n.startswith("test_")]:
    setattr(ProductsInfiniteTests, _name, None)


if __name__ == "__main__":
    unittest.main()
