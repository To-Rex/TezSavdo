"""Admin «Mijozlar»: sahifalash o'rniga cheksiz ro'yxat (infinite scroll) — real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_customers_infinite.py' -v

Birinchi yuklash avvalgidek birinchi qismni beradi («Oldingi / Keyingi» o'rniga yuklagich, `_infinite.html`); keyingi
qismlar `?part=rows&page=N` bilan JSON: faqat qatorlar (jadval yoki karta, qator menyusi va formalari bilan) va
yuqoridagi ko'rsatkichlar (ko'rsatilgan mijozlar soni, qarzdorlar, balans yig'indisi — sahifa ochilgan qismdan shu
qism oxirigacha). Qismlar birga butun ro'yxatni shu tartibda, takrorsiz beradi; qidiruv, filtrlar va saralash
qismlarda ham ishlaydi; teng qiymatli saralashda tartib barqaror; `span` — bir so'rovda bir nechta qism; boshqa
kompaniya mijozi ko'rinmaydi; oddiy `?page=N` va CSV o'zgarmagan.
"""
import json
import re
import unittest
from decimal import Decimal

from tests import test_customer_payments_page as M
from tests import xlsx_util


class CustomersInfiniteTests(M.CustomerPaymentsPageTests):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        from apps.customer.models import Customer
        from apps.retail_admin import routes
        self._per = routes.PER_PAGE
        routes.PER_PAGE = 3
        self.addCleanup(lambda: setattr(routes, "PER_PAGE", self._per))
        # Ali (0), Olim (0) + beshta: ikkitasi qarzdor; uchtasida balans bir xil (saralash barqarorligi uchun)
        async with self.tenancy.tenant_session(self.tid) as s:
            more = [Customer(name=n, company_id=self.tid, balance=Decimal(b), external_id=e)
                    for n, b, e in (("Botir", "-150000", "C-1"), ("Dilnoza", "500", None), ("Eldor", "-2500.50", None),
                                    ("Farida", "500", "C-4"), ("G‘ani", "500", None))]
            s.add_all(more)
            await s.commit()
            self.ids = {c.name: c.id for c in more} | {"Ali Valiyev": self.ali.id, "Olim Karimov": self.olim.id}

    async def page(self, query=""):
        from apps.retail_admin import di
        from apps.retail_admin.routes import customers_page
        di._current_section.set("customers")
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as cs:
            return await customers_page(M.req("/retail-admin/customers", query), session=s, control=cs, user=self.adm)

    async def html(self, query=""):
        return (await self.page(query)).body.decode()

    async def part(self, query=""):
        return json.loads((await self.page(("part=rows&" + query).rstrip("&"))).body)

    def names(self, html: str) -> list[str]:
        by_id = {v: k for k, v in self.ids.items()}
        return [by_id[int(i)] for i in re.findall(r'data-row-id="(\d+)"', html)]

    async def all_parts(self, query=""):
        names = self.names(await self.html(query))
        page, res = 2, None
        for _ in range(10):
            res = await self.part(f"page={page}&first=1&{query}".rstrip("&"))
            names += self.names(res["html"])
            if not res["has_next"]:
                break
            page = res["next_page"]
        return names, res

    async def test_first_page_and_parts(self):
        html = await self.html()
        self.assertEqual(self.names(html), ["G‘ani", "Farida", "Eldor"])
        for needle in ('id="inf-more"', 'data-list="#cust-table, #cust-cards"', 'data-key="customers"', 'data-next="2"',
                       'data-shown="3"', 'data-total="7"', 'data-per="3"', 'id="inf-sentinel"', "1–3 / 7 ta", 'id="cust-table"',
                       'data-inf-kpi="shown">3<', 'data-inf-kpi="debtors">1<', 'data-inf-kpi="balance">-1 500.50 so‘m<',
                       "Ko‘rsatilgan", "Jami mijozlar"):
            self.assertIn(needle, html)
        for gone in ("← Oldingi", "Keyingi →", "-sahifa", "Shu sahifada"):
            self.assertNotIn(gone, html)
        self.assertRegex(html, r'id="inf-btn" href="\?page=2"')            # JS'siz — oddiy keyingi sahifa havolasi
        self.assertNotIn("Begona Mijoz", html)

        res = await self.part("page=2&first=1")
        self.assertEqual(self.names(res["html"]), ["Dilnoza", "Botir", "Olim Karimov"])
        self.assertEqual((res["shown"], res["has_next"], res["next_page"], res["count"]), (6, True, 3, 3))
        # Ko'rsatkichlar: 1-qismdan shu qism oxirigacha (6 mijoz): qarzdorlar — Eldor, Botir
        self.assertEqual(res["kpi"], {"shown": "6", "debtors": "2", "balance": "-151 000.50 so‘m"})
        part = res["html"]
        self.assertEqual(len(re.findall(r"<tr ", part)), 3)
        self.assertTrue(part.lstrip().startswith("<tr "))
        for absent in ("<html", "<table", "ui-kpi", "<dialog", "<script", "inf-more", "Mijoz topilmadi"):
            self.assertNotIn(absent, part)
        # Qator avvalgidek: menyu, tahrirlash, 1C ga yuborish (kodi yo'q mijozda), o'chirish
        for needle in ("rmenuToggle(this)", "openEditDlg('dlg-edit', this)", f"/retail-admin/customers/{self.ids['Dilnoza']}/push-1c",
                       f"/retail-admin/customers/{self.ids['Botir']}/delete", "1C C-1", "-150 000"):
            self.assertIn(needle, part)
        self.assertNotIn(f"/retail-admin/customers/{self.ids['Botir']}/push-1c", part)   # 1C kodi bor

        names, last = await self.all_parts()
        self.assertEqual(names, ["G‘ani", "Farida", "Eldor", "Dilnoza", "Botir", "Olim Karimov", "Ali Valiyev"])
        self.assertEqual((last["shown"], last["has_next"], last["next_page"], last["count"]), (7, False, None, 1))
        self.assertEqual(last["kpi"], {"shown": "7", "debtors": "2", "balance": "-151 000.50 so‘m"})
        # Karta ko'rinishi
        res = await self.part("page=2&first=1&view=grid")
        self.assertEqual(len(re.findall(r'class="item-card"', res["html"])), 3)
        self.assertNotIn("<tr ", res["html"])
        self.assertEqual(self.names(res["html"]), ["Dilnoza", "Botir", "Olim Karimov"])
        self.assertIn('id="cust-cards"', await self.html("view=grid"))

    async def test_filters_sort_span_and_plain_pages(self):
        self.assertEqual((await self.all_parts("sort=name&dir=asc"))[0],
                         ["Ali Valiyev", "Botir", "Dilnoza", "Eldor", "Farida", "G‘ani", "Olim Karimov"])
        # Balans bo'yicha: teng balanslar (500 × 3, 0 × 2) — id bo'yicha barqaror, hech kim tushib qolmaydi
        names, _ = await self.all_parts("sort=balance&dir=desc")
        self.assertEqual(names, ["G‘ani", "Farida", "Dilnoza", "Olim Karimov", "Ali Valiyev", "Eldor", "Botir"])
        names, last = await self.all_parts("debt=1")
        self.assertEqual(names, ["Eldor", "Botir"])
        self.assertEqual((last["count"], last["has_next"]), (0, False))
        self.assertEqual((await self.all_parts("onec=0"))[0], ["G‘ani", "Eldor", "Dilnoza", "Olim Karimov", "Ali Valiyev"])
        self.assertEqual((await self.all_parts("search=ar"))[0], ["Farida", "Olim Karimov"])
        # span: bir so'rovda bir nechta qism; ko'rsatkichlar `first` dan
        res = await self.part("page=2&span=2&first=1")
        self.assertEqual(self.names(res["html"]), ["Dilnoza", "Botir", "Olim Karimov", "Ali Valiyev"])
        self.assertEqual((res["shown"], res["has_next"], res["count"], res["kpi"]["shown"]), (7, False, 4, "7"))
        self.assertEqual((await self.part("page=2&span=abc"))["count"], 3)
        self.assertEqual((await self.part("page=1&span=99999"))["count"], 7)
        # first berilmasa yoki noto'g'ri bo'lsa — faqat shu qism bo'yicha
        self.assertEqual((await self.part("page=2"))["kpi"], {"shown": "3", "debtors": "1", "balance": "-149 500 so‘m"})
        self.assertEqual((await self.part("page=2&first=9"))["kpi"]["shown"], "3")
        # Oddiy ?page=N avvalgidek o'sha qismdan boshlaydi
        html = await self.html("page=3")
        self.assertEqual(self.names(html), ["Ali Valiyev"])
        for needle in ("7–7 / 7 ta", "↑ Boshidan", "Hammasi ko‘rsatildi", 'data-next=""'):
            self.assertIn(needle, html)
        # Bo'sh natija: yuklagich yo'q, «topilmadi» bor
        html = await self.html("search=zzzz")
        self.assertIn("Mijoz topilmadi", html)
        self.assertNotIn('id="inf-more"', html)
        # Excel avvalgidek — hammasi
        self.assertEqual(len(xlsx_util.table(await self.page("format=xlsx"))) - 1, 7)


for _name in [n for n in dir(M.CustomerPaymentsPageTests) if n.startswith("test_")]:
    setattr(CustomersInfiniteTests, _name, None)


if __name__ == "__main__":
    unittest.main()
