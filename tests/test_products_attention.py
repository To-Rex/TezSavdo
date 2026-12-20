"""Admin «Tovarlar»: muddati o'tgan va qoldig'i tugagan tovarlar birinchi qatorlarda (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_products_attention.py' -v

Tartib: muddati o'tgan → qoldig'i tugagan (yozilgan, ≤ 0) → qolganlari; har guruh ichida tanlangan saralash
(standart id desc). `pin=off` — oddiy saralash. Filtrlar avvalgidek: `expiry=expired`, `stock=zero` faqat o'shalarni
beradi; KPI sonlari kompaniya bo'yicha. Qator belgilari («Muddati o‘tgan» / «Tugagan») va CSV tartibi ham shunday.
"""
import re
import unittest
from datetime import date, timedelta
from decimal import Decimal

from tests import test_customer_payments_page as M
from tests import xlsx_util


class ProductsAttentionTests(M.CustomerPaymentsPageTests):
    async def seed_products(self):
        from apps.product.models import Product, ProductExpiry
        from apps.warehouse.models import Stock, Warehouse

        today = date.today()
        async with self.tenancy.tenant_session(self.tid) as s:
            wh = Warehouse(name="Asosiy", branch_id=self.branch_id, company_id=self.tid)
            s.add(wh)
            await s.flush()
            names = ["Alma", "Banan", "Choy", "Don", "Elak", "Fanta"]
            prods = [Product(name=n, company_id=self.tid) for n in names]
            s.add_all(prods)
            await s.flush()
            ids = {p.name: p.id for p in prods}
            # Alma — oddiy (qoldiq 5); Banan — tugagan (0); Choy — muddati o'tgan (qoldiq 3);
            # Don — qoldiq yozilmagan, sanasi 30 kun keyin; Elak — manfiy qoldiq; Fanta — muddati o'tgan VA tugagan
            s.add_all([
                Stock(product_id=ids["Alma"], warehouse_id=wh.id, quantity=Decimal("5")),
                Stock(product_id=ids["Banan"], warehouse_id=wh.id, quantity=Decimal("0")),
                Stock(product_id=ids["Choy"], warehouse_id=wh.id, quantity=Decimal("3")),
                Stock(product_id=ids["Elak"], warehouse_id=wh.id, quantity=Decimal("-2")),
                Stock(product_id=ids["Fanta"], warehouse_id=wh.id, quantity=Decimal("0")),
                ProductExpiry(product_id=ids["Choy"], company_id=self.tid, end_date=today - timedelta(days=3)),
                ProductExpiry(product_id=ids["Don"], company_id=self.tid, end_date=today + timedelta(days=30)),
                ProductExpiry(product_id=ids["Fanta"], company_id=self.tid, end_date=today - timedelta(days=1)),
            ])
            await s.commit()
            self.ids = ids

    async def page_html(self, query=""):
        from apps.retail_admin import di
        from apps.retail_admin.routes import products_page
        di._current_section.set("products")
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as cs:
            resp = await products_page(M.req("/retail-admin/products", query), session=s, control=cs, user=self.adm)
            return resp if "format=" in query else resp.body.decode()   # eksport — javobning o'zi (xlsx)

    def order_of(self, html: str) -> list[str]:
        """Jadvaldagi tovar nomlari tartibi (qator havolalari bo'yicha)."""
        by_id = {v: k for k, v in self.ids.items()}
        return [by_id[int(i)] for i in re.findall(r'data-quick-id="(\d+)"', html) if int(i) in by_id]

    async def test_problem_products_come_first_and_filters_still_work(self):
        await self.seed_products()
        html = await self.page_html()
        # Guruhlar: muddati o'tgan (id desc: Fanta, Choy) → tugagan (Elak, Banan) → qolganlari (Don, Alma)
        self.assertEqual(self.order_of(html), ["Fanta", "Choy", "Elak", "Banan", "Don", "Alma"])
        self.assertIn("Muddati o‘tgan</span>", html)
        self.assertIn("Tugagan</span>", html)
        self.assertIn('class="prod-open attn-expired"', html)
        self.assertIn('class="prod-open attn-out"', html)
        # KPI: 2 ta muddati o'tgan, 3 ta tugagan (Banan, Elak, Fanta)
        self.assertRegex(html, r'<b class="val">2</b><span class="lbl">Muddati o‘tgan</span>')
        self.assertRegex(html, r'<b class="val">3</b><span class="lbl">Tugagan</span>')
        self.assertIn("prod-pin on", html)

        # Nom bo'yicha saralash — guruhlar saqlanadi, ichida alifbo
        html = await self.page_html("sort=name&dir=asc")
        self.assertEqual(self.order_of(html), ["Choy", "Fanta", "Banan", "Elak", "Alma", "Don"])
        # pin=off — oddiy saralash (id desc), belgilar baribir ko'rinadi
        html = await self.page_html("pin=off")
        self.assertEqual(self.order_of(html), ["Fanta", "Elak", "Don", "Choy", "Banan", "Alma"])
        self.assertIn('name="pin" value="off"', html)
        self.assertIn("Tugagan</span>", html)
        # Filtrlar avvalgidek
        self.assertEqual(self.order_of(await self.page_html("expiry=expired")), ["Fanta", "Choy"])
        self.assertEqual(self.order_of(await self.page_html("stock=zero")), ["Fanta", "Elak", "Banan"])
        self.assertEqual(self.order_of(await self.page_html("stock=yes")), ["Choy", "Alma"])
        self.assertEqual(self.order_of(await self.page_html("search=an")), ["Fanta", "Banan"])
        # Excel ham shu tartibda; yaroqlilik tugash sanasi ustuni bor
        rows = xlsx_util.table(await self.page_html("format=xlsx"), "Tovarlar")
        self.assertEqual([r[1] for r in rows[1:]], ["Fanta", "Choy", "Elak", "Banan", "Don", "Alma"])
        col = rows[0].index("Yaroqlilik tugashi")
        self.assertEqual([r[col] for r in rows[1:]],
                         [(date.today() - timedelta(days=1)).isoformat(), (date.today() - timedelta(days=3)).isoformat(), "", "",
                          (date.today() + timedelta(days=30)).isoformat(), ""])


for _name in [n for n in dir(M.CustomerPaymentsPageTests) if n.startswith("test_")]:
    setattr(ProductsAttentionTests, _name, None)


if __name__ == "__main__":
    unittest.main()
