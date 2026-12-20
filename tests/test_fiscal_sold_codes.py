"""«Fiskal cheklar → Sotilgan kodlar»: fiskal modul «muomaladan chiqarilgan (sotilgan)» deb topgan markirovka kodlari
ro'yxati — kassa yuborgan muammolardan o'qiladi (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_fiscal_sold_codes -v

Qo'riqlanadigan qoidalar: kod uch xil yozuvdan to'g'ri o'qiladi (kassa chekdan chiqargan dona, onlayn tekshiruv, rad etilgan
chek); modul kodni aytmagan va chekda bir nechta kod bo'lsa — «taxminiy», aniq deb ko'rsatilmaydi; bitta sotuvning bitta
kodi bir marta chiqadi va aniq yozuv taxminiyni siqib chiqaradi; tovar GTIN bo'yicha FAQAT o'z kompaniyasi katalogidan
topiladi; boshqa kompaniya ko'rmaydi; sahifa hech narsa yozmaydi.
"""
import json
import os
import unittest
from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")

GS = "\x1d"
SOLD = "Ошибка проверки маркировки онлайн: Данный код маркировки выведен из оборота (продан)."
DROP = "Markirovka kodi sotilgan — dona fiskal chekdan chiqarildi"


def code(gtin, serial, tail="93TEST"):
    return f"01{gtin}21{serial}{GS}{tail}"


COLA, FLASH, WATER = "04780069000154", "04780068020047", "04780012960092"
C1, C2, C3 = code(COLA, "AAAAAAAAAAAA1"), code(COLA, "BBBBBBBBBBBB2"), code(COLA, "CCCCCCCCCCCC3")
F1, W1 = code(FLASH, "FFFFFFFFFFFF1"), code(WATER, "WWWWWWWWWWWW1")


def bare(c):
    return c.split(GS)[0]


def sale_request(*items):
    """Kassa modulga yuborgan chek so'rovi (jurnaldagi shaklda): (nom, kod | '') juftliklari."""
    return json.dumps({"method": "fastSale", "token": "••••", "params": {"items": [
        {"name": name, "price": 900000, "discount": 0, "amount": 1000, "classCode": "02202003001004001", "label": label}
        for name, label in items]}}, ensure_ascii=False)


def row(n, **kw):
    base = dict(id=n, occurred_at=datetime(2026, 11, 27, 10, n % 60), method="fastSale", outcome="REFUSED", status="FAILED",
                error=SOLD, note=None, request=None, external_id=f"S-{n}", sale_id=None, device_uuid="dev-1", device_name="KASSA-1",
                username="kassir1", branch_id=1, amount=Decimal("9000"))
    return SimpleNamespace(**{**base, **kw})


class SoldCodesUnitTests(unittest.TestCase):
    def test_a_code_is_read_in_every_shape_it_arrives_in(self):
        from apps.fiscal import sold_codes as S

        want = (COLA, "AAAAAAAAAAAA1")
        self.assertEqual(S.parse_code(C1), want)                                       # skanerdan: ajratuvchi + dum
        self.assertEqual(S.parse_code(C1.replace(GS, " ")), want)                      # serverda ajratuvchi bo'sh joyga aylangan
        self.assertEqual(S.parse_code(bare(C1)), want)                                 # modul rad javobida aytgan shakl
        self.assertEqual(S.parse_code(bare(C1) + "93TEST"), want)                      # ajratuvchisiz yopishgan dum
        self.assertEqual(S.parse_code("  " + C1 + " "), want)
        self.assertEqual(S.parse_code("04780012345678ABCDEFG12345678"), ("04780012345678", "ABCDEFG"))   # tamaki
        for junk in (None, "", "4780069000154", "salom", "01" + COLA):
            self.assertIsNone(S.parse_code(junk), junk)
        self.assertEqual(S.shown(*want), bare(C1))
        self.assertEqual(S.barcodes_of(COLA), [COLA, "4780069000154"])
        self.assertEqual(S.barcodes_of("00000012345670"), ["00000012345670", "12345670", "0000012345670"])
        self.assertEqual(set(S.HOW_HINTS), set(S.HOWS))

    def test_the_three_kinds_of_rows(self):
        from apps.fiscal import sold_codes as S

        # 1. kassa donani chekdan chiqargan
        dropped = row(1, outcome="NOT_SENT", status="DONE", error=f"{DROP}: {bare(C1)}", note="COLA 1.5L",
                      request=json.dumps({"sold": {"marking": C1, "name": "COLA 1.5L", "classCode": "02202003001004001", "barcode": "4780069000154"}}))
        (e,) = S.read_event(dropped)
        self.assertEqual((e.how, e.certain, e.gtin, e.serial, e.name, e.code), ("DROPPED", True, COLA, "AAAAAAAAAAAA1", "COLA 1.5L", bare(C1)))
        (e,) = S.read_event(row(2, outcome="NOT_SENT", status="DONE", error=f"{DROP}: {bare(C2)}", note="COLA 1.5L"))   # so'rovsiz ham
        self.assertEqual((e.how, e.serial, e.name), ("DROPPED", "BBBBBBBBBBBB2", "COLA 1.5L"))
        # 2. onlayn tekshiruv
        (e,) = S.read_event(row(3, method="onlineLabelValidation", external_id=None,
                                request=json.dumps({"method": "onlineLabelValidation", "token": "••••", "marking": F1})))
        self.assertEqual((e.how, e.certain, e.gtin, e.external_id), ("SCAN", True, FLASH, None))
        # 3. rad etilgan chek: modul kodni aytgan
        (e,) = S.read_event(row(4, error=f"{SOLD} - {bare(C2)}", request=sale_request(("NON", ""), ("COLA 1.5L", C1), ("COLA 1.5L", C2))))
        self.assertEqual((e.how, e.certain, e.serial, e.name), ("REFUSED", True, "BBBBBBBBBBBB2", "COLA 1.5L"))
        #    aytmagan, chekda bitta kod — o'sha
        (e,) = S.read_event(row(5, request=sale_request(("NON", ""), ("FLASH 0.45L", F1))))
        self.assertEqual((e.certain, e.gtin, e.name), (True, FLASH, "FLASH 0.45L"))
        #    aytmagan, chekda uch kod — hammasi taxminiy
        maybe = S.read_event(row(6, request=sale_request(("COLA 1.5L", C1), ("FLASH 0.45L", F1), ("SUV", W1))))
        self.assertEqual([(e.certain, e.others, e.gtin) for e in maybe], [(False, 3, COLA), (False, 3, FLASH), (False, 3, WATER)])
        #    so'rov kesilgan (yaroqsiz JSON) — kodlar matndan
        cut = sale_request(("COLA 1.5L", C1), ("FLASH 0.45L", F1), ("NON", ""))[:-25] + "… [120 ta belgi qisqartirildi]"
        self.assertEqual([e.gtin for e in S.read_event(row(7, request=cut))], [COLA, FLASH])
        #    kodi aytilgan, so'rov yo'q
        (e,) = S.read_event(row(8, error=f"{SOLD} - {bare(W1)}", request=None))
        self.assertEqual((e.certain, e.gtin, e.name), (True, WATER, ""))
        # mavzuga oid bo'lmagan yozuvlar
        for other in (row(9, error="cannot encode receipt", request=sale_request(("COLA", C1))),
                      row(10, outcome="NOT_SENT", error="Nasiya (qarzga) sotuv: fiskal chek avtomatik berilmaydi"),
                      row(11, outcome="UNREACHABLE", error="Communicator javob bermadi", request=sale_request(("COLA", C1))),
                      row(12, method="onlineLabelValidation", error="Код маркировки не найден", request=json.dumps({"marking": C1})),
                      row(13, request=sale_request(("NON", "")))):
            self.assertEqual(S.read_event(other), [], other.error)

    def test_one_code_of_one_sale_once_and_the_exact_row_wins(self):
        from apps.fiscal import sold_codes as S

        refused = row(1, external_id="S-A", request=sale_request(("COLA 1.5L", C1), ("COLA 1.5L", C2), ("FLASH 0.45L", F1)))   # taxminiy ×3
        probe = row(2, external_id="S-A", method="onlineLabelValidation", request=json.dumps({"marking": C2}))                  # aniq: C2
        dropped = row(3, external_id="S-A", outcome="NOT_SENT", status="DONE", error=f"{DROP}: {bare(C2)}", note="COLA 1.5L")
        found = S.collect([refused, probe, dropped])
        self.assertEqual([(e.how, e.certain, e.serial) for e in found], [("DROPPED", True, "BBBBBBBBBBBB2")])    # bitta qator
        self.assertEqual([(e.how, e.serial) for e in S.collect([refused, probe])], [("SCAN", "BBBBBBBBBBBB2")])   # chiqarilmagan bo'lsa ham aniq
        self.assertEqual(len(S.collect([refused])), 3)                                                            # hech narsa aniq emas
        # bitta shishani kassir uch marta skanerladi — bitta qator; boshqa kuni — yana bitta
        scans = [row(n, external_id=None, method="onlineLabelValidation", request=json.dumps({"marking": F1}),
                     occurred_at=datetime(2026, 11, 27 if n < 13 else 28, 9, n)) for n in (10, 11, 12, 13)]
        self.assertEqual(len(S.collect(scans)), 2)
        # boshqa sotuvda o'sha kod — alohida holat; yangisi tepada
        again = row(20, external_id="S-B", error=f"{SOLD} - {bare(C2)}", occurred_at=datetime(2026, 11, 27, 23, 0))
        self.assertEqual([e.external_id for e in S.collect([dropped, again])], ["S-B", "S-A"])

    def test_the_tills_row_is_classified_as_a_sold_code(self):
        from apps.fiscal import problems as P

        self.assertEqual(P.classify("NOT_SENT", "DONE", f"{DROP}: {bare(C1)}", "COLA 1.5L"), "SOLD")
        self.assertEqual(P.classify("REFUSED", "FAILED", SOLD, None), "SOLD")
        self.assertEqual(P.classify("NOT_SENT", "FAILED", "Nasiya (qarzga) sotuv: fiskal chek avtomatik berilmaydi", None), "DEBT")


if TEST_POSTGRES_URL:
    from tests import test_customer_payments_page as M   # klass nomi modulga olinmaydi — ota testlar bu yerda qayta yurmasin

    req = M.req

    class SoldCodesPageTests(M.CustomerPaymentsPageTests):
        for _name in [n for n in dir(M.CustomerPaymentsPageTests) if n.startswith("test_")]:
            vars()[_name] = None
        del _name

        async def asyncSetUp(self):
            await super().asyncSetUp()
            from apps.fiscal.models import FiscalReceipt, FiscalReceiptStatus as St
            from apps.fiscal.routes import report_fiscal_events
            from apps.fiscal.schemas import FiscalEventIn, FiscalEventsIn
            from apps.marking.models import MarkingCode, MarkingCodeStatus
            from apps.product.models import Product, ProductBarcode
            from apps.sale.models import Sale

            self.now = datetime.now().replace(microsecond=0)
            async with self.tenancy.tenant_session(self.tid) as s:
                cola = Product(name='"COCA COLA" 1.5L', company_id=self.tid, is_marked=True, barcodes=[ProductBarcode(barcode="4780069000154")])
                flash = Product(name='ENERGY DRINK "FLASH" 0.45L', company_id=self.tid, is_marked=True, barcodes=[ProductBarcode(barcode=FLASH)])
                alien = Product(name="BEGONA SUV", company_id=self.tid + 1000, barcodes=[ProductBarcode(barcode="4780012960092")])
                sales = {k: Sale(external_id=k, total_amount=Decimal("21000"), branch_id=self.branch_id) for k in ("S-A", "S-B", "S-C")}
                s.add_all([cola, flash, alien, *sales.values()])
                await s.flush()
                s.add_all([FiscalReceipt(sale_id=sales["S-A"].id, status=St.SUCCESS, attempts=1),
                           FiscalReceipt(sale_id=sales["S-B"].id, status=St.FAILED, attempts=1, response=SOLD),
                           FiscalReceipt(sale_id=sales["S-C"].id, status=St.FAILED, attempts=1, response=SOLD)])
                # shu davrda sotuvga kirgan donalar: COLA — 4 ta kod (ulardan 2 tasi «sotilgan» chiqadi)
                for n, c in enumerate([C1, C2, C3, code(COLA, "DDDDDDDDDDDD4")]):
                    s.add(MarkingCode(code=c, status=MarkingCodeStatus.SOLD, sale_id=sales["S-A" if n < 2 else "S-B"].id))
                await s.commit()
                self.cola, self.flash, self.sale_a = cola.id, flash.id, sales["S-A"].id

            def ev(n, minutes, **kw):
                base = dict(key=f"dev-1:{n}:1", at=self.now - timedelta(minutes=minutes), method="fastSale", outcome="REFUSED", status="FAILED",
                            error=SOLD, duration_ms=900, amount=21000)
                return FiscalEventIn(**{**base, **kw})

            events = [
                # S-A: rad javobi (kodsiz, 2 kod) → onlayn tekshiruv C2 ni topdi → kassa uni chekdan chiqardi
                ev(1, 50, external_id="S-A", request=sale_request(('"COCA COLA" 1.5L', C1), ('"COCA COLA" 1.5L', C2), ("NON", ""))),
                ev(2, 49, external_id="S-A", method="onlineLabelValidation", request=json.dumps({"method": "onlineLabelValidation", "marking": C2})),
                ev(3, 48, external_id="S-A", outcome="NOT_SENT", status="DONE", error=f"{DROP}: {bare(C2)}", note='"COCA COLA" 1.5L', amount=9000,
                   request=json.dumps({"sold": {"marking": C2, "name": '"COCA COLA" 1.5L', "classCode": "02202003001004001", "barcode": "4780069000154"}})),
                # S-B: eski kassa — modul kodni aytgan
                ev(4, 30, external_id="S-B", error=f"{SOLD} - {bare(C3)}", request=sale_request(('"COCA COLA" 1.5L', C3), ("NON", ""))),
                # S-C: kodsiz rad javobi, chekda ikki xil tovar — taxminiy
                ev(5, 20, external_id="S-C", request=sale_request(('ENERGY DRINK "FLASH" 0.45L', F1), ("SUV HYDROLIFE", W1))),
                # skanerlashda: FLASH
                ev(6, 10, external_id=None, method="onlineLabelValidation", request=json.dumps({"method": "onlineLabelValidation", "marking": code(FLASH, "GGGGGGGGGGGG2")})),
                # mavzuga oid emas
                ev(7, 5, external_id="S-X", error="cannot encode receipt", request=sale_request(("COLA", C1))),
                # eski (10 kun oldin)
                ev(8, 60 * 24 * 10, external_id="S-OLD", error=f"{SOLD} - {bare(F1)}"),
            ]
            async with self.tenancy.tenant_session(self.tid) as s:
                await report_fiscal_events(FiscalEventsIn(device_uuid="dev-1", device_name="KASSA-1", app_version="1.6.7", events=events),
                                           session=s, current_user=self.api_user())

        async def page(self, query="", user=None):
            from apps.retail_admin import di
            from apps.retail_admin.fiscal_sold_pages import fiscal_sold_codes_page
            di._current_section.set("fiscal")
            async with self.tenancy.tenant_session(self.tid) as s:
                return await fiscal_sold_codes_page(req("/retail-admin/fiscal/sold-codes", query), session=s, user=user or self.adm)

        async def test_the_list_the_products_and_the_filters(self):
            from apps.fiscal import sold_codes as S
            from apps.fiscal.models import FiscalEvent
            from sqlalchemy import func, select
            from tests.xlsx_util import table

            async with self.tenancy.tenant_session(self.tid) as s:
                found = await S.load(s, self.tid, date_from=self.now - timedelta(days=6))
                lines = {p.gtin: p for p in await S.by_product(s, found, since=self.now - timedelta(days=6))}
                before = (await s.execute(select(func.count(), func.max(FiscalEvent.updated_at)).select_from(FiscalEvent))).one()
            self.assertEqual([(e.external_id, e.how, e.certain, e.serial) for e in found], [
                (None, "SCAN", True, "GGGGGGGGGGGG2"),
                ("S-C", "REFUSED", False, "FFFFFFFFFFFF1"), ("S-C", "REFUSED", False, "WWWWWWWWWWWW1"),
                ("S-B", "REFUSED", True, "CCCCCCCCCCCC3"),
                ("S-A", "DROPPED", True, "BBBBBBBBBBBB2"),                              # uchta yozuvdan bitta qator
            ])
            by_serial = {e.serial: e for e in found}
            self.assertEqual(by_serial["BBBBBBBBBBBB2"].product.id, self.cola)           # GTIN nollarsiz shtrix-kod bilan topildi
            self.assertEqual(by_serial["GGGGGGGGGGGG2"].product.id, self.flash)
            self.assertIsNone(by_serial["WWWWWWWWWWWW1"].product)                        # boshqa kompaniya tovari biriktirilmaydi
            self.assertEqual(by_serial["WWWWWWWWWWWW1"].title, "SUV HYDROLIFE")          # kassa aytgan nom
            self.assertEqual(by_serial["BBBBBBBBBBBB2"].sale_id, self.sale_a)
            cola = lines[COLA]
            self.assertEqual((cola.codes, cola.maybe, cola.sold_units, cola.share), (2, 0, 4, 50))   # 4 donadan 2 tasi
            self.assertEqual((lines[FLASH].codes, lines[FLASH].maybe), (1, 1))

            html = (await self.page()).body.decode()
            for text in ("Sotilgan kodlar", "&#34;COCA COLA&#34; 1.5L", "ENERGY DRINK &#34;FLASH&#34; 0.45L", "BBBBBBBBBBBB2", "CCCCCCCCCCCC3",
                         "Chekdan chiqarildi — qolgani imzolandi", "Chek rad etildi", "Skanerlashda aniqlandi", "taxminiy · 2 koddan biri",
                         f"/retail-admin/sales/{self.sale_a}", f"/retail-admin/products/{self.cola}", "KASSA-1", "Chilonzor", "imzolangan",
                         "sotuvga kirgan 4 donadan 50%", "5 ta kod", "katalogda topilmadi"):
                self.assertIn(text, html, text)
            self.assertNotIn("AAAAAAAAAAAA1", html)                                      # shu sotuvda sotilgani aniq boshqa kod edi
            self.assertNotIn("S-OLD", html)                                              # 7 kundan eski
            self.assertNotIn("BEGONA SUV", html)
            self.assertNotIn("cannot encode", html)

            def body(page):
                return page.body.decode().split('<table class="fs-table">', 1)[1]

            self.assertEqual(body(await self.page("how=DROPPED")).count('class="fs-code"'), 1)
            self.assertEqual(body(await self.page("exact=1")).count('class="fs-code"'), 3)
            self.assertEqual(body(await self.page(f"gtin={FLASH}")).count('class="fs-code"'), 2)
            self.assertEqual(body(await self.page("q=coca+S-B")).count('class="fs-code"'), 1)
            self.assertIn("yo‘q", body(await self.page("q=bunday-tovar-yoq")))
            self.assertIn("S-OLD", (await self.page(f"date_from={(self.now - timedelta(days=30)).date()}")).body.decode())

            stranger = SimpleNamespace(id=5, username="x", user_type=self.adm.user_type, company_id=self.tid + 1000, admin_sections=None,
                                       branch_id=None)
            foreign = (await self.page(user=stranger)).body.decode()
            self.assertNotIn("BBBBBBBBBBBB2", foreign)                                   # boshqa kompaniya ko'rmaydi
            self.assertIn("Sotilgan deb topilgan kod yo‘q", foreign)

            sheet = table(await self.page("format=xlsx"))
            self.assertEqual(sheet[0][:7], ["Vaqt", "Tovar", "GTIN", "Markirovka kodi", "Aniqlik", "Nima bo'ldi", "Hujjat"])
            self.assertEqual(len(sheet), 6)
            dropped = next(r for r in sheet[1:] if r[6] == "S-A")
            self.assertEqual(dropped[1:8], ['"COCA COLA" 1.5L', COLA, bare(C2), "aniq", "Chekdan chiqarildi — qolgani imzolandi", "S-A", "imzolangan"])
            self.assertIn("taxminiy (2 koddan biri)", [r[4] for r in sheet[1:]])

            async with self.tenancy.tenant_session(self.tid) as s:                      # sahifa hech narsa yozmaydi
                after = (await s.execute(select(func.count(), func.max(FiscalEvent.updated_at)).select_from(FiscalEvent))).one()
            self.assertEqual(tuple(before), tuple(after))

        async def test_the_problems_page_counts_the_tills_row_as_a_sold_code(self):
            from apps.retail_admin import di
            from apps.retail_admin.fiscal_problem_pages import fiscal_problems_page
            di._current_section.set("fiscal")
            async with self.tenancy.tenant_session(self.tid) as s:
                html = (await fiscal_problems_page(req("/retail-admin/fiscal/problems", "reason=SOLD"), session=s, user=self.adm)).body.decode()
            self.assertIn("dona fiskal chekdan chiqarildi", html)
            self.assertIn("Sotilgan kodlar", html)                                       # bo'lim tugmasi


if __name__ == "__main__":
    unittest.main()
