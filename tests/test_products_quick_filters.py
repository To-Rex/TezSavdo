"""Admin «Tovarlar»: tez filtrlar qatori — Tugagan / Kam qolgan / Yaxshi sotilyapti / Sotilmayapti / Muddat /
Kamchiliklar, «Sotildi» ustuni va sotuv bo'yicha saralash (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_products_quick_filters.py' -v
"""
import json
import re
import unittest
from datetime import datetime, timedelta
from decimal import Decimal

from tests import test_customer_payments_page as M
from tests import xlsx_util
from tests import test_products_attention as PA   # klass nomi modulga olinmaydi — ota testlar bu yerda qayta yurmasin


class ProductsQuickFiltersTests(PA.ProductsAttentionTests):
    async def seed_more(self):
        """seed_products ustiga: Gilos (50, ko'p sotilgan, rasmli), Hurmo (tarozi, 1.5), Ip (min 100, qoldiq 60),
        Jiyda (min 1, qoldiq 3; faqat bekor qilingan sotuvi bor). Sotuvlar: 30 kun ichida Gilos 40 (3 chek),
        Ip 10 (2 chek), Alma 2 (1 chek); 60 kun oldin Choy 5."""
        from apps.product.models import Product
        from apps.sale.models import Sale, SaleItem, SaleStatus
        from apps.warehouse.models import Stock, Warehouse

        await self.seed_products()
        now = datetime.now()
        async with self.tenancy.tenant_session(self.tid) as s:
            wh = (await s.execute(__import__("sqlalchemy").select(Warehouse).where(Warehouse.name == "Asosiy"))).scalar_one()
            wh2 = Warehouse(name="Zaxira", branch_id=self.branch_id, company_id=self.tid)
            extra = [Product(name="Gilos", company_id=self.tid, image_updated_at=now),
                     Product(name="Hurmo", company_id=self.tid, is_weighted=True),
                     Product(name="Ip", company_id=self.tid, min_stock=Decimal("100")),
                     Product(name="Jiyda", company_id=self.tid, min_stock=Decimal("1"))]
            s.add_all(extra + [wh2])
            await s.flush()
            self.ids.update({p.name: p.id for p in extra})
            self.wh, self.wh2 = wh.id, wh2.id
            ids = self.ids
            s.add_all([Stock(product_id=ids["Gilos"], warehouse_id=wh.id, quantity=Decimal("50")),
                       Stock(product_id=ids["Hurmo"], warehouse_id=wh.id, quantity=Decimal("1.5")),
                       Stock(product_id=ids["Ip"], warehouse_id=wh.id, quantity=Decimal("60")),
                       Stock(product_id=ids["Jiyda"], warehouse_id=wh.id, quantity=Decimal("3"))])

            def sale(ext, days_ago, lines, status=SaleStatus.COMPLETED):
                sl = Sale(external_id=ext, total_amount=Decimal("1"), branch_id=self.branch_id, warehouse_id=wh.id,
                          status=status, sold_at=now - timedelta(days=days_ago), created_at=now - timedelta(days=days_ago))
                s.add(sl)
                return sl, lines

            plan = [sale("Q-1", 1, [("Gilos", "20"), ("Alma", "2")]), sale("Q-2", 5, [("Gilos", "15"), ("Ip", "4")]),
                    sale("Q-3", 20, [("Gilos", "5"), ("Ip", "6")]), sale("Q-OLD", 60, [("Choy", "5")]),
                    sale("Q-CANCEL", 2, [("Jiyda", "9")], status=SaleStatus.CANCELLED)]
            await s.flush()
            for sl, lines in plan:
                for name, qty in lines:
                    s.add(SaleItem(sale_id=sl.id, product_id=ids[name], quantity=Decimal(qty), price=Decimal("1"), amount=Decimal(qty)))
            await s.commit()

    def chip(self, html, key_value):
        """Tez filtr tugmasi: (soni, yoqilganmi, havola)."""
        m = re.search(r'<a class="prod-q ([^"]*)" href="([^"]*)" data-quick-filter="%s"[^>]*>'
                      r'<span class="dot" aria-hidden="true"></span><b>([^<]*)</b><i>([\d ]+)</i>' % re.escape(key_value), html, re.S)
        self.assertIsNotNone(m, key_value)
        return int(m.group(4).replace(" ", "")), " on" in (" " + m.group(1)), m.group(2).replace("&amp;", "&")

    def sold_cell(self, html, name):
        row = re.search(r'<tr class="prod-open[^"]*" data-quick-id="%d".*?</tr>' % self.ids[name], html, re.S).group(0)
        m = re.search(r'<td data-label="Sotildi \((\d+) kun\)" class="num sold-val">(.*?)</td>', row, re.S)
        return m.group(1), re.sub(r"<[^>]+>", " ", m.group(2)).split()

    async def test_quick_filter_panel_is_collapsed_by_default(self):
        """«Tez filtrlar» — «Batafsil filtrlar» kabi YOPIQ turadi (egasining talabi 2026-12-10);
        faol tez filtr bo'lsa ochiladi va sarlavhada sanoq ko'rinadi. Funksionallik o'zgarmagan."""
        await self.seed_more()
        html = await self.page_html()
        self.assertIn('<details class="prod-quick" aria-label="Tez filtrlar">', html)     # yopiq
        self.assertNotIn('<details class="prod-quick" aria-label="Tez filtrlar" open>', html)
        self.assertIn("<span>Tez filtrlar</span>", html)
        self.assertNotIn('class="prod-filter-count"', html)                                # faol filtr yo'q — sanoq yo'q
        self.assertEqual(self.chip(html, "stock=zero")[:2], (3, False))                    # tugmalar joyida
        opened = await self.page_html("stock=zero")
        self.assertIn('<details class="prod-quick" aria-label="Tez filtrlar" open>', opened)
        self.assertRegex(opened, r'<span class="prod-filter-count">1</span>')
        self.assertTrue(self.chip(opened, "stock=zero")[1])                                # yoqilgani ko'rinadi
        # boshqa turdagi filtr (qidiruv) tez filtrlar panelini ochmaydi
        search_only = await self.page_html("search=Gilos")
        self.assertNotIn('<details class="prod-quick" aria-label="Tez filtrlar" open>', search_only)

    async def test_quick_filter_bar_counts_and_toggles(self):
        await self.seed_more()
        html = await self.page_html()
        expected = {"stock=zero": 3, "stock=low": 4, "sales=top": 3, "sales=none": 3, "expiry=expired": 2, "expiry=soon": 0,
                    "priced=no": 10, "flag=no_mxik": 10, "image=no": 9}
        for key, count in expected.items():
            n, on, href = self.chip(html, key)
            self.assertEqual((key, n, on), (key, count, False))
            self.assertIn(key, href)                                                   # bosilsa — shu filtr yoqiladi
        for label in ("Tugagan", "Kam qolgan", "Yaxshi sotilyapti", "Sotilmayapti", "Muddati o&#39;tgan", "Muddati yaqin",
                      "Narxi yo&#39;q", "IKPU yo&#39;q", "Rasmi yo&#39;q"):
            self.assertIn(f"<b>{label}</b><i>", html)
        self.assertIn('aria-label="Tez filtrlar"', html)
        # filtr yo'q: «Hammasi» yonib turadi, tozalash tugmasi yo'q, izoh satri yo'q
        self.assertEqual(self.chip(html, "all")[:2], (10, True))
        self.assertIn("Filtr yoqilmagan — butun katalog", html)
        self.assertNotIn("data-clear-filters", html)
        self.assertNotIn('id="prod-quick-explain"', html)
        for cap in ("<b>Katalog</b>", "<b>Qoldiq</b>", "<b>Sotuv</b>", "<b>Muddat</b>", "<b>Kamchilik</b>"):
            self.assertIn(cap, html)
        # avvalgi ko'rsatkichlar, qidiruv, batafsil filtrlar joyida
        self.assertRegex(html, r'<b class="val">3</b><span class="lbl">Tugagan</span>')
        self.assertIn('name="search"', html)
        self.assertIn("Batafsil filtrlar", html)
        self.assertIn('<option value="low" ', html)
        self.assertIn('name="sales"', html)
        self.assertIn('name="image"', html)

        # Yoqilgan tugma belgilangan, havolasi uni olib tashlaydi; boshqa filtrlar saqlanadi
        html = await self.page_html("stock=low&search=a")
        n, on, href = self.chip(html, "stock=low")
        self.assertTrue(on)
        self.assertNotIn("stock=", href)
        self.assertIn("search=a", href)
        self.assertIn("search=a", self.chip(html, "sales=top")[2])
        self.assertIn("stock=low", self.chip(html, "sales=top")[2])                    # qo'shiladi, almashtirmaydi
        # tugmasi yonib turgan filtr pastda takrorlanmaydi va batafsil panelni ochmaydi; qidiruv chipi qoladi
        self.assertNotIn("Qoldiq: Kam qolgan", html)
        self.assertIn("Qidiruv: a", html)
        self.assertNotIn('<details class="prod-filters" open', html)
        self.assertIn('<option value="low" selected', html)                            # batafsil shaklda ham tanlangan
        # tozalash: holat, tugma va «Hammasi» — hammasi filtrlarni olib tashlaydi (qidiruvni ham)
        self.assertIn("2 ta filtr yoqilgan", html)
        clear = re.search(r'<a class="prod-quick-clear" href="([^"]*)" data-clear-filters', html).group(1)
        self.assertEqual(clear, "?")
        self.assertEqual(self.chip(html, "all"), (10, False, "?"))
        self.assertRegex(html, r"<b>Ko‘rsatilmoqda:</b> qoldig&#39;i kam qolgan tovarlar \(yana 1 ta filtr bilan\) — <b>1 ta</b>")
        # saralash, ko'rinish va «Muammolilar yuqorida» holati tozalashda saqlanadi
        html3 = await self.page_html("stock=low&sales=top&category_id=1&expiry_days=40&sales_days=90&view=grid&sort=name&dir=asc&pin=off")
        clear = re.search(r'<a class="prod-quick-clear" href="([^"]*)" data-clear-filters', html3).group(1).replace("&amp;", "&")
        self.assertEqual(sorted(clear.lstrip("?").split("&")), ["dir=asc", "pin=off", "sort=name", "view=grid"])
        self.assertIn("3 ta filtr yoqilgan", html3)
        self.assertIn("qoldig&#39;i kam qolgan, so&#39;nggi 90 kunda sotilgan (ko&#39;p sotilganidan boshlab) tovarlar", html3)
        cleared = await self.page_html(clear.lstrip("?"))
        self.assertEqual(len(self.order_of(cleared)), 10)
        self.assertTrue(self.chip(cleared, "all")[1])
        self.assertIn('class="prod-grid"', cleared)
        # batafsil paneldagina bor filtr — panel ochiq, chip bor
        html2 = await self.page_html("stock=low&status=active")
        self.assertIn('<details class="prod-filters" open', html2)
        self.assertIn("Holat: Aktiv", html2)
        self.assertIn("Qoldiq: Qoldig&#39;i bor", await self.page_html("stock=yes"))    # tugmasi yo'q qiymat — chip bilan
        # «Muddati yaqin» soni tanlangan kun oralig'iga qaraydi
        self.assertEqual(self.chip(await self.page_html("expiry_days=40"), "expiry=soon")[0], 1)

    async def test_low_stock_filter_uses_own_minimum_then_default(self):
        await self.seed_more()
        # Alma 5 ≤ 5; Choy 3; Hurmo (tarozi) 1.5 ≤ 2; Ip 60 ≤ o'z chegarasi 100. Jiyda 3 > o'z chegarasi 1; Gilos 50.
        html = await self.page_html("stock=low")
        self.assertEqual(self.order_of(html), ["Choy", "Ip", "Hurmo", "Alma"])         # muddati o'tgan Choy — birinchi (pin)
        self.assertEqual(html.count('class="prod-stock low"'), 4)
        self.assertEqual(self.order_of(await self.page_html("stock=low&pin=off")), ["Ip", "Hurmo", "Choy", "Alma"])
        html = await self.page_html()
        self.assertEqual(html.count('class="prod-stock low"'), 4)                      # ro'yxatda ham sariq nishon
        # avvalgi qoldiq filtrlari o'zgarmagan
        self.assertEqual(self.order_of(await self.page_html("stock=zero")), ["Fanta", "Elak", "Banan"])
        self.assertEqual(set(self.order_of(await self.page_html("stock=yes"))), {"Alma", "Choy", "Gilos", "Hurmo", "Ip", "Jiyda"})

    async def test_selling_well_and_not_selling(self):
        await self.seed_more()
        # Yaxshi sotilyapti: 30 kunda sotilganlar, ko'p sotilganidan — bekor qilingan va eski sotuv hisobga kirmaydi
        html = await self.page_html("sales=top")
        self.assertEqual(self.order_of(html), ["Gilos", "Ip", "Alma"])
        self.assertEqual(self.sold_cell(html, "Gilos"), ("30", ["40", "37", "kunga"]))   # 50 / (40/30) = 37 kun
        self.assertEqual(self.sold_cell(html, "Ip"), ("30", ["10", "180", "kunga"]))
        self.assertEqual(self.sold_cell(html, "Alma"), ("30", ["2", "75", "kunga"]))
        self.assertIn("3 ta chek", html)
        self.assertRegex(html, r'class="on">Sotildi\s*<span class="arr">▼</span>')        # o'zi sotuv bo'yicha saralangan
        self.assertIn("sotuv saralashida yo‘q", html)
        self.assertEqual(self.order_of(await self.page_html("sales=top&dir=asc")), ["Alma", "Ip", "Gilos"])
        self.assertEqual(self.order_of(await self.page_html("sales=top&sort=name&dir=asc")), ["Alma", "Gilos", "Ip"])
        # davr: 90 kunda Choy ham bor (5)
        html = await self.page_html("sales=top&sales_days=90")
        self.assertEqual(self.order_of(html), ["Gilos", "Ip", "Choy", "Alma"])
        self.assertEqual(self.sold_cell(html, "Choy")[0], "90")
        self.assertRegex(html, r'data-quick-filter="sales=top"\s+title="So&#39;nggi 90 kunda sotilgan')
        self.assertRegex(html, r'<a class="on" href="[^"]*">90 kun</a>')
        self.assertEqual(self.chip(html, "sales=top")[0], 4)
        self.assertEqual(self.order_of(await self.page_html("sales=top&sales_days=7")), ["Gilos", "Ip", "Alma"])
        self.assertEqual(self.order_of(await self.page_html("sales=top&sales_days=3")), ["Gilos", "Alma"])

        # Sotilmayapti: qoldig'i bor, 30 kunda sotilmagan (Don — qoldiqsiz, kirmaydi)
        self.assertEqual(self.order_of(await self.page_html("sales=none&pin=off")), ["Jiyda", "Hurmo", "Choy"])
        self.assertEqual(self.order_of(await self.page_html("sales=none")), ["Choy", "Jiyda", "Hurmo"])
        self.assertEqual(self.order_of(await self.page_html("sales=none&sales_days=90&pin=off")), ["Jiyda", "Hurmo"])

        # Birga: kam qolgan VA yaxshi sotilyapti — birinchi navbatda olib kelinadigani
        self.assertEqual(self.order_of(await self.page_html("stock=low&sales=top")), ["Ip", "Alma"])
        # Har qanday ro'yxatda sotuv bo'yicha saralash mumkin; sotilmaganlar oxirida
        order = self.order_of(await self.page_html("sort=sold&dir=desc"))
        self.assertEqual(order[:3], ["Gilos", "Ip", "Alma"])
        self.assertEqual(len(order), 10)
        # Ombor tanlansa — sotuv ham shu ombor bo'yicha
        self.assertEqual(self.order_of(await self.page_html(f"sales=top&warehouse={self.wh}")), ["Gilos", "Ip", "Alma"])
        self.assertEqual(self.order_of(await self.page_html(f"sales=top&warehouse={self.wh2}")), [])

    async def test_image_filter_exports_and_infinite_part(self):
        await self.seed_more()
        self.assertEqual(self.order_of(await self.page_html("image=yes")), ["Gilos"])
        self.assertEqual(len(self.order_of(await self.page_html("image=no"))), 9)
        self.assertTrue(self.chip(await self.page_html("image=no"), "image=no")[1])
        self.assertIn("Rasm: Rasmi bor", await self.page_html("image=yes"))
        # Excel filtr bilan — ishlaydi, tartib sahifadagidek
        rows = xlsx_util.table(await self.page_html("sales=top&format=xlsx"), "Tovarlar")
        self.assertEqual([r[1] for r in rows[1:]], ["Gilos", "Ip", "Alma"])
        from apps.retail_admin import di
        from apps.retail_admin.routes import products_page
        di._current_section.set("products")
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as cs:
            xlsx = await products_page(M.req("/retail-admin/products", "stock=low&sales=top&format=xlsx"), session=s, control=cs, user=self.adm)
            self.assertEqual(xlsx.status_code, 200)
            self.assertTrue(xlsx.body[:2] == b"PK")
            # Cheksiz ro'yxat qismi: faqat qatorlar, «Sotildi» katagi bilan
            part = await products_page(M.req("/retail-admin/products", "sales=top&part=rows&page=1"), session=s, control=cs, user=self.adm)
            data = json.loads(part.body)
            self.assertEqual([int(i) for i in re.findall(r'data-quick-id="(\d+)"', data["html"])],
                             [self.ids["Gilos"], self.ids["Ip"], self.ids["Alma"]])
            self.assertIn("sold-val", data["html"])
            self.assertNotIn("prod-quick", data["html"])
            # karta ko'rinishi ham
            grid = await products_page(M.req("/retail-admin/products", "sales=top&view=grid"), session=s, control=cs, user=self.adm)
            html = grid.body.decode()
            self.assertIn("Sotildi · 30 kun", html)
            self.assertEqual(self.order_of(html), ["Gilos", "Ip", "Alma"])


for _name in [n for n in dir(PA.ProductsAttentionTests) if n.startswith("test_")]:
    setattr(ProductsQuickFiltersTests, _name, None)


if __name__ == "__main__":
    unittest.main()
