"""«Aksiyalar» sahifasi — cheksiz skrol va reaktiv filtrlar (egasining shikoyati 2026-12-08:

«bir kompaniyada 1050 ta aksiya, sahifa qotishlar bilan ishlayapti»).

Sabab: butun ro'yxat bir sahifada yuklanardi va HAR aksiyaning tahrirlash JSON'i HTML'ga solinardi
(1050 × ~2.5 KB = ~2.6 MB) — brauzer qotardi.

Qo'riqlanadigan qoidalar:
  * ro'yxat SAHIFALANADI (`products`/`customers` naqshi): 25 qator, `?part=rows&page=N` — faqat qatorlar;
  * `data-promo` faqat ko'rinib turgan qatorlarga; qolgani `GET /promotions/{id}.json` dan (HTML shishmasin);
  * KPI sanoqlari ALOHIDA so'rovdan — sahifalashda ham to'g'ri, `?part=rows` javobida yangilanadi;
  * holat filtri (`state=running|upcoming|ended|paused`) SERVERDA — sahifalash bilan birga ishlaydi;
  * mavjud funksiyalar 100%: qidiruv, turi/filial/holat/chegirma turi filtrlari, saralash, 2 ko'rinish,
    Excel (sahifadan qat'i nazar hammasi), tahrirlash oynasi, toggle.
"""
import json
import unittest
from decimal import Decimal

from tests import test_debt_due as D


class PromotionsPageTests(D.DebtDueTests):
    """Mavjud test bazasi (kompaniya, foydalanuvchi, sessiya) — o'z jadvalini yaratmaydi."""

    async def seed_promos(self, count=60):
        from apps.promotion.models import DiscountType, Promotion
        from sqlalchemy import select

        async with self.Session() as s:
            for i in range(count):
                s.add(Promotion(
                    company_id=self.company_id, name=f"Aksiya {i + 1:03d}", external_id=f"P{i + 1}",
                    kind="PRODUCT", scope="ALL", discount_type=DiscountType.PERCENT,
                    value=Decimal("10"), is_active=(i % 5 != 0),
                ))
            await s.commit()
            return (await s.execute(select(Promotion.id).order_by(Promotion.id))).scalars().all()

    def req(self, query=""):
        from tests.test_signup_confirm import req as R
        return R("/retail-admin/promotions", query)

    async def promos(self, query=""):
        from apps.retail_admin.routes import promotions_page
        async with self.Session() as s:
            return await promotions_page(self.req(query), session=s, user=self.adm)

    def html(self, resp):
        from html import unescape
        return unescape(resp.body.decode())

    def json_of(self, resp):
        return json.loads(resp.body)

    # ------------------------------------------------------------------ sahifalash

    async def test_the_list_is_paginated(self):
        """1050 aksiya ham 25 tadan — sahifa yengil qoladi (`data-row-id` faqat bir sahifada)."""
        await self.seed_promos(60)
        body = self.html(await self.promos())
        self.assertEqual(body.count('data-row-id="'), 25)
        self.assertIn("inf-more", body)               # cheksiz skrol makrosi
        self.assertRegex(body, r'href="\?[^"]*page=2')   # JS'siz zaxira havola

    async def test_the_second_page_returns_only_rows(self):
        """`?part=rows&page=2` — JSON: faqat qatorlar, sahifa qobig'i YO'Q, HTML ixcham."""
        await self.seed_promos(60)
        first = self.json_of(await self.promos("part=rows&page=1"))
        second = self.json_of(await self.promos("part=rows&page=2"))
        self.assertEqual(first["count"], 25)
        self.assertTrue(first["has_next"])
        self.assertEqual(second["next_page"], 3)
        self.assertNotIn("<html", second["html"])
        self.assertNotIn("<dialog", second["html"])
        self.assertNotIn("<style", second["html"])
        self.assertLess(len(second["html"]), 90000, "partial javob ixcham bo'lsin (25 qator, to'liq sahifa ~260 KB)")
        self.assertEqual(second["html"].count('data-row-id="'), 25)

    async def test_the_last_page_has_no_next(self):
        await self.seed_promos(60)
        last = self.json_of(await self.promos("part=rows&page=3"))
        self.assertEqual((last["count"], last["has_next"], last["next_page"]), (10, False, None))

    async def test_the_span_loads_several_pages_at_once(self):
        """Orqaga qaytganda ko'rilgan joy bir so'rovda tiklanadi (mavjud `span` qoidasi)."""
        await self.seed_promos(60)
        out = self.json_of(await self.promos("part=rows&page=1&span=2"))
        self.assertEqual(out["count"], 50)
        self.assertEqual(out["next_page"], 3)

    async def test_the_page_is_small_even_with_many_promotions(self):
        """Asosiy talab: sahifa hajmi aksiyalar soniga BOG'LIQ EMAS (avval 1050 × 2.5 KB edi)."""
        await self.seed_promos(60)
        body = self.html(await self.promos())
        self.assertLess(len(body), 400000, "sahifa bir necha yuz KB dan oshmasin")
        # `data-promo` faqat ko'rinib turgan 25 qatorga
        self.assertLessEqual(body.count("data-promo="), 25)

    async def test_kpi_counts_are_computed_separately(self):
        """Sanoqlar alohida so'rovdan — sahifalashda ham JAMI to'g'ri ko'rsatiladi."""
        await self.seed_promos(60)
        body = self.html(await self.promos())
        self.assertIn('data-inf-kpi="state-total">60<', body)
        out = self.json_of(await self.promos("part=rows&page=1"))
        self.assertEqual(out["kpi_text"]["state-total"], "60")

    # ------------------------------------------------------------------ reaktiv filtrlar

    async def test_filters_still_work_and_are_paginated(self):
        await self.seed_promos(60)
        body = self.html(await self.promos("q=Aksiya 01"))
        self.assertEqual(body.count('data-row-id="'), 10)          # 001…019
        body = self.html(await self.promos("active=0"))
        self.assertEqual(body.count('data-row-id="'), 12)          # har 5-chi → 12 ta

    async def test_the_state_filter_is_applied_on_the_server(self):
        """Yuqoridagi holat satri SERVERDA filtrlaydi (avval klientda edi — sahifalashda buzilardi)."""
        from apps.promotion.models import Promotion
        from sqlalchemy import update as sql_update

        await self.seed_promos(60)
        async with self.Session() as s:
            # hammasi «tugagan» bo'lsin
            from datetime import datetime as _dt
            await s.execute(sql_update(Promotion).values(end_date=_dt(2020, 1, 1)))
            await s.commit()
        ended = self.json_of(await self.promos("part=rows&page=1&state=ended"))
        running = self.json_of(await self.promos("part=rows&page=1&state=running"))
        self.assertEqual(ended["count"], 25)
        self.assertEqual(running["count"], 0, "tugagan aksiya «ishlayapti» bo'lmasin")

    async def test_view_and_sort_are_kept(self):
        await self.seed_promos(30)
        grid = self.json_of(await self.promos("part=rows&page=1&view=grid"))
        self.assertIn("pr-card", grid["html"])
        table = self.json_of(await self.promos("part=rows&page=1&view=table"))
        self.assertIn("<tr", table["html"])
        az = self.html(await self.promos("sort=name&dir=asc"))
        self.assertLess(az.index("Aksiya 001"), az.index("Aksiya 025"))

    # ------------------------------------------------------------------ tahrirlash JSON'i

    async def test_the_edit_json_route_serves_one_promotion(self):
        ids = await self.seed_promos(30)
        from apps.retail_admin.routes import promotion_edit_json
        async with self.Session() as s:
            resp = await promotion_edit_json(ids[0], session=s, user=self.adm)
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.body)
        self.assertEqual(data["name"], "Aksiya 001")
        self.assertEqual(data["action"], f"/retail-admin/promotions/{ids[0]}/update")
        self.assertIn("product_ids", data)

    async def test_the_edit_json_is_scoped_to_the_company(self):
        """Boshqa kompaniyaning aksiyasi — 404 (ma'lumot chiqmaydi)."""
        from apps.company.models import Company
        from apps.promotion.models import Promotion
        from apps.retail_admin.routes import promotion_edit_json
        from apps.user.models import User, UserType

        ids = await self.seed_promos(3)
        async with self.Session() as s:
            other = Company(name=f"Boshqa {ids[0]}")
            s.add(other)
            await s.flush()
            foreign = Promotion(company_id=other.id, name="Begona", external_id="X", kind="PRODUCT",
                                scope="ALL", discount_type="PERCENT", value=Decimal("5"))
            s.add(foreign)
            stranger = User(username="other_promo", email="o@t.uz", password="x",
                            user_type=UserType.ADMIN, company_id=other.id)
            s.add(stranger)
            await s.commit()
            foreign_id = foreign.id
        async with self.Session() as s:
            resp = await promotion_edit_json(ids[0], session=s, user=self.adm)
            self.assertEqual(resp.status_code, 200)
            stranger = await s.get(User, stranger.id)
            resp = await promotion_edit_json(ids[0], session=s, user=stranger)
            self.assertEqual(resp.status_code, 404)
            resp = await promotion_edit_json(foreign_id, session=s, user=self.adm)
            self.assertEqual(resp.status_code, 404)

    async def test_unknown_promotion_is_404(self):
        from apps.retail_admin.routes import promotion_edit_json
        async with self.Session() as s:
            self.assertEqual((await promotion_edit_json(999999, session=s, user=self.adm)).status_code, 404)

    # ------------------------------------------------------------------ Excel


    # ------------------------------------------------------------------ qo'shimcha filtrlar

    async def test_unused_filter_uses_the_sales_evidence(self):
        """`usage=none` — sotuv qatorlarida uchramagan aksiya (faqat `sale_items.promotion_id`, yangi jadval yo'q).

        Bekor qilingan sotuv hisobga OLINMAYDI (eksport statistikasi bilan bir xil qoida)."""
        from decimal import Decimal as D
        from apps.sale.models import Payment, PaymentType, Sale, SaleItem, SaleStatus
        from apps.promotion.models import Promotion

        ids = await self.seed_promos(10)
        async with self.Session() as s:
            used, cancelled = ids[0], ids[1]
            sale = Sale(external_id="S-PROMO", total_amount=D("1000"), status=SaleStatus.COMPLETED)
            s.add(sale)
            await s.flush()
            s.add(SaleItem(sale_id=sale.id, product_id=self.product_id, quantity=D("1"),
                           price=D("1000"), amount=D("1000"), promotion_id=used))
            dead = Sale(external_id="S-DEAD", total_amount=D("1000"), status=SaleStatus.CANCELLED)
            s.add(dead)
            await s.flush()
            s.add(SaleItem(sale_id=dead.id, product_id=self.product_id, quantity=D("1"),
                           price=D("1000"), amount=D("1000"), promotion_id=cancelled))
            await s.commit()

        unused = self.json_of(await self.promos("part=rows&page=1&usage=none"))
        self.assertEqual(unused["count"], 9, "bekor qilingan sotuvdagi aksiya ham ishlatilmagan sanaladi")
        used_rows = self.json_of(await self.promos("part=rows&page=1&usage=used"))
        self.assertEqual(used_rows["count"], 1)
        self.assertIn('data-row-id="%d"' % ids[0], used_rows["html"])

    async def test_expiring_filter_counts_days_left(self):
        """`expires=N` — faol va N kun ichida tugaydigan; undan keyingi va o'tgani kirmaydi."""
        from datetime import datetime as dt, timedelta as td
        from apps.promotion.models import Promotion

        ids = await self.seed_promos(4)
        now = dt.now()
        async with self.Session() as s:
            promo = await s.get(Promotion, ids[1])     # `ids[0]` seedda NOFAOL (is_active=False)
            promo.end_date = now + td(days=5)           # 10 kun ichida — kiradi
            late = await s.get(Promotion, ids[2])
            late.end_date = now + td(days=40)           # 10 kundan keyin — kirmaydi
            await s.commit()
        out = self.json_of(await self.promos("part=rows&page=1&expires=10"))
        self.assertEqual(out["count"], 1)
        self.assertIn('data-row-id="%d"' % ids[1], out["html"])
        self.assertNotIn('data-row-id="%d"' % ids[2], out["html"])

    async def test_muddatsiz_filter(self):
        """`expires=never` — faol va tugash sanasi yo'q (`seed_promos` har 5-chini nofaol qiladi)."""
        await self.seed_promos(5)
        out = self.json_of(await self.promos("part=rows&page=1&expires=never"))
        self.assertEqual(out["count"], 4)

    async def test_starts_today_filter(self):
        from datetime import datetime as dt
        from apps.promotion.models import Promotion

        ids = await self.seed_promos(3)
        async with self.Session() as s:
            promo = await s.get(Promotion, ids[1])   # `ids[0]` NOFAOL
            # bugun, kun boshidan (yarim tunda `now()` bilan chegara buzilmasin)
            promo.start_date = dt.now().replace(hour=0, minute=0, second=0, microsecond=0)
            await s.commit()
        out = self.json_of(await self.promos("part=rows&page=1&starts=today"))
        self.assertEqual(out["count"], 1)

    async def test_week_day_filter(self):
        from apps.promotion.models import Promotion

        ids = await self.seed_promos(3)
        async with self.Session() as s:
            promo = await s.get(Promotion, ids[0])
            promo.days_of_week = "1,3"
            await s.commit()
        out = self.json_of(await self.promos("part=rows&page=1&day=3"))
        self.assertEqual(out["count"], 1)
        self.assertIn('data-row-id="%d"' % ids[0], out["html"])

    async def test_flag_filters(self):
        from apps.promotion.models import Promotion

        ids = await self.seed_promos(4)
        async with self.Session() as s:
            a = await s.get(Promotion, ids[0]); a.priority = 5
            b = await s.get(Promotion, ids[1]); b.customer_only = True
            c = await s.get(Promotion, ids[2]); c.stackable = True
            await s.commit()
        self.assertEqual(self.json_of(await self.promos("part=rows&page=1&flags=priority"))["count"], 1)
        self.assertEqual(self.json_of(await self.promos("part=rows&page=1&flags=customer_only"))["count"], 1)
        self.assertEqual(self.json_of(await self.promos("part=rows&page=1&flags=stackable"))["count"], 1)

    async def test_value_range_filter(self):
        from decimal import Decimal as D
        from apps.promotion.models import Promotion

        ids = await self.seed_promos(3)
        async with self.Session() as s:
            p0 = await s.get(Promotion, ids[0]); p0.value = D("5")
            p1 = await s.get(Promotion, ids[1]); p1.value = D("50")
            await s.commit()
        out = self.json_of(await self.promos("part=rows&page=1&min_value=10"))
        self.assertEqual(out["count"], 2)   # 10 (seed) va 50
        self.assertIn('data-row-id="%d"' % ids[1], out["html"])

    async def test_the_new_counters_are_in_the_response(self):
        """KPI: `used` / `unused` / `expiring` — alohida so'rovdan (sahifalashda ham JAMI to'g'ri)."""
        await self.seed_promos(12)
        out = self.json_of(await self.promos("part=rows&page=1"))
        kpi = out["kpi_text"]
        self.assertEqual(kpi["state-total"], "12")
        self.assertEqual(int(kpi["state-used"]) + int(kpi["state-unused"]), 12)
        self.assertIn("state-expiring", kpi)

    async def test_new_filters_are_reactive_in_the_form(self):
        """Yangi maydonlar formada bor va JS reaktiv (`params`) ularni saqlaydi."""
        body = self.html(await self.promos())
        for needle in ('name="usage"', 'name="expires"', 'name="starts"', 'name="day"', 'name="flags"',
                       'data-q="usage=none"', 'data-q="expires=10"'):
            self.assertIn(needle, body, needle)
        self.assertIn("'flags','min_value','max_value'", body)


    # ------------------------------------------------------------------ dizayn (2026-12-08)

    async def test_the_statistics_are_rich_cards(self):
        """Statistika «hunuk» emas: har plitka — ikonka, foiz va progress bilan (egasining shikoyati)."""
        await self.seed_promos(20)
        body = self.html(await self.promos())
        self.assertIn('class="pr-stats"', body)
        # har holat plitkasi: ikonka + sanoq + foiz + progress
        for kind in ("all", "running", "upcoming", "ended", "paused", "unused", "expiring"):
            self.assertIn(f'class="pr-stat {kind}', body, kind)
        self.assertIn("pr-stat-ic", body)
        self.assertIn("pr-stat-b", body)          # progress chizig'i
        self.assertIn("% jami", body)             # jami ulushi
        self.assertIn('data-inf-kpi="state-total"', body)

    async def test_the_filter_panel_is_grouped_and_chips(self):
        """Filtr paneli: ochiladigan, guruhlangan (Asosiy/Muddat/Belgilar) va faol filtrlar chip bo'lib."""
        await self.seed_promos(20)
        body = self.html(await self.promos("usage=none&expires=10&q=test"))
        self.assertIn('class="pr-filters open"', body)     # faol filtr bo'lsa ochiq
        self.assertIn("pr-f-body", body)
        for group in ("Asosiy", "Muddat", "Belgilar"):
            self.assertIn(group, body, group)
        self.assertIn("pr-f-chip", body)           # faol filtr chipi
        self.assertIn("Hammasini tozalash", body)
        self.assertIn("pr-f-toggle", body)         # «Filtrlar» tugmasi

    async def test_the_closed_panel_is_compact(self):
        """Filtrsiz — panel yopiq (faqat qidiruv + «Filtrlar»), ro'yxat ustida ko'p joy egallamaydi."""
        await self.seed_promos(5)
        body = self.html(await self.promos())
        self.assertIn('class="pr-filters"', body)
        self.assertNotIn('class="pr-filters open"', body)

    async def test_reset_clears_every_field(self):
        """«Tozalash» — barcha maydon (qidiruv ham) bo'shaydi."""
        await self.seed_promos(5)
        body = self.html(await self.promos())
        self.assertIn("function promoFiltersReset", body)
        self.assertIn('onclick="promoFiltersReset(this.form)"', body)

    async def test_stat_click_marks_the_card(self):
        """Plitka bosilganda tanlangan holat JS bilan belgilanadi (sahifa qayta yuklanmaydi)."""
        await self.seed_promos(5)
        body = self.html(await self.promos())
        self.assertIn("strip.querySelectorAll('.pr-stat')", body)
        self.assertIn("c.classList.toggle('on'", body)

    async def test_excel_exports_every_promotion_not_just_the_page(self):
        """Excel baribir HAMMASINI oladi (sahifadan qat'i nazar) — mavjud xatti-harakat."""
        await self.seed_promos(60)
        resp = await self.promos("format=xlsx")
        self.assertEqual(resp.status_code, 200)
        self.assertGreater(len(resp.body), 5000)


if __name__ == "__main__":
    unittest.main()
