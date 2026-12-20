"""IKPU haqiqiyligini katalog bo'yicha tekshirish (`apps/fiscal/code_checks.py`) va uning «Tovar kodlari» sahifasida
ko'rinishi (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_fiscal_code_checks -v

Qo'riqlanadigan qoidalar: Tasnif ma'lumotnomasi to'liq bo'lmasa «Tasnifda yo'q» tekshiruvi O'TKAZILMAYDI (aks holda hamma
tovar xato bo'lib chiqardi); shtrix-kod faqat haqiqiy GS1 kodi bo'lsa solishtiriladi va joriy kod Tasnifdagi kodlardan biri
bo'lsa xato emas; «qo'shnilaridan farq qiladi» — faqat izchil va yetarlicha katta guruhda, bobi yolg'iz bo'lgan tovarga, va
u SHUBHA (aniq xato deb ko'rsatilmaydi, yashirib qo'yish mumkin); boshqa kompaniya tovari tekshirilmaydi; hech narsa
yozilmaydi.
"""
import os
import unittest
from datetime import datetime
from types import SimpleNamespace

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")

WAFER, WAFER2, SWEET, IRON, RAISIN, DRINK, BREAD = ("01905007001000000", "01905007001131001", "01704001016091001",
                                                   "08516006014000000", "00806002001000000", "02202004004012002", "01905002001000000")


def item(n, name, mxik, *, weighed=False, category=None, barcodes=()):
    from apps.fiscal.code_checks import Item
    return Item(n, name, mxik, weighed, category, list(barcodes))


class CodeChecksUnitTests(unittest.TestCase):
    def test_small_helpers(self):
        from apps.fiscal import code_checks as K

        self.assertEqual(K.head_word('VAFLI "CHOCO BREAK" 18GR'), "vafli")
        self.assertEqual(K.head_word('"COCA COLA" 1.5L'), "coca")
        self.assertEqual(K.head_word("Вафли шоколадли"), "vafli")                       # alifbo farq qilmaydi
        self.assertIsNone(K.head_word("1.5L 900G"))
        for unit in ("дона", "dona", "шт", "Штука"):
            self.assertTrue(K.is_piece_unit(unit), unit)
        for unit in ("килограмм", "kg", "литр", None, ""):
            self.assertFalse(K.is_piece_unit(unit), unit)
        self.assertEqual((K.bare("04780069000154"), K.bare(" 0000 "), K.bare("4780069000154")), ("4780069000154", "0", "4780069000154"))

    def test_not_in_tasnif_only_when_the_reference_is_complete(self):
        from apps.fiscal import code_checks as K

        items = [item(1, "A", WAFER), item(2, "B", SWEET), item(3, "C", IRON), item(4, "D", "09999999999999999")]
        known = {WAFER: ("Вафли", None), SWEET: ("Конфет", None), IRON: ("Вафельница", "дона")}
        flags, ready = K.check_tasnif(items, known)
        self.assertTrue(ready)
        self.assertEqual([(f.product_id, f.issue) for f in flags], [(4, "NOT_IN_TASNIF")])
        # ma'lumotnoma deyarli bo'sh: hamma tovarni «yo'q» deb chiqarmaslik uchun tekshiruv o'tkazilmaydi
        self.assertEqual(K.check_tasnif(items, {WAFER: ("Вафли", None)}), ([], False))
        self.assertEqual(K.check_tasnif(items, {}), ([], False))
        self.assertEqual(K.check_tasnif([], known), ([], False))

    def test_barcode_bound_to_another_code(self):
        from apps.fiscal import code_checks as K

        bound = {"4780069000147": [("02201001001009005", "Сув Hydrolife 0,5 л")],
                 "4780069000154": [("02202003001004001", "Coca-Cola 1,5 л"), ("02202003001004002", "Coca-Cola 1,5 л (янги)")],
                 "20012577": [("01704001016001006", "Тасодифан мос келган ички код")]}
        items = [
            item(1, "SUV", "02202002001010009", barcodes=["4780069000147"]),             # Tasnifda boshqa kod
            item(2, "COLA", "02202003001004002", barcodes=["04780069000154"]),            # Tasnifdagi kodlardan biri — joyida
            item(3, "COLA eski", "02202003001009999", barcodes=["4780069000154"]),        # ikkalasidan ham emas
            item(4, "ZI-ZI", "02106999018075008", barcodes=["20012577"]),                 # ichki kod — solishtirilmaydi
            item(5, "NON", BREAD, barcodes=["4780000000017"]),                            # Tasnifda bu shtrix-kod yo'q
            item(6, "IKKI KODLI", "02201001001009005", barcodes=["4780000000024", "4780069000147"]),   # biri to'g'ri keladi
        ]
        flags = {f.product_id: f for f in K.check_barcodes(items, bound)}
        self.assertEqual(set(flags), {1, 3})
        self.assertEqual(flags[1].issue, "BARCODE_OTHER")
        self.assertIn("4780069000147", flags[1].detail)
        self.assertIn("02201001001009005", flags[1].detail)
        self.assertEqual(flags[1].tips, [("02201001001009005", "shtrix-kod Tasnifda shu kodga biriktirilgan")])
        self.assertEqual([code for code, _ in flags[3].tips], ["02202003001004001", "02202003001004002"])

    def test_weighed_goods_with_a_piece_code(self):
        from apps.fiscal import code_checks as K

        known = {IRON: ("Вафельницы электрические", "дона"), RAISIN: ("Майиз", "килограмм"), WAFER: ("Вафли", None)}
        items = [item(1, "VAFLI KG", IRON, weighed=True), item(2, "MAYIZ KG", RAISIN, weighed=True),
                 item(3, "VAFLI KG 2", WAFER, weighed=True), item(4, "VAFELNITSA", IRON)]
        flags = K.check_units(items, known)
        self.assertEqual([(f.product_id, f.issue) for f in flags], [(1, "UNIT_MISMATCH")])
        self.assertIn("дона", flags[0].detail)

    def test_the_loner_among_similarly_named_goods(self):
        from apps.fiscal import code_checks as K

        group = ([item(n, f"VAFLI SORT {n}", WAFER) for n in range(1, 8)] + [item(n, f"VAFLI SHOKO {n}", WAFER2) for n in range(8, 10)]
                 + [item(n, f"VAFLI KARAMEL {n}", SWEET) for n in range(10, 13)] + [item(13, "VAFLI SHIRMOY KG", IRON, weighed=True)])
        self.assertEqual(len(group), 13)
        flags = K.check_name_neighbours(group)
        self.assertEqual([(f.product_id, f.issue) for f in flags], [(13, "NAME_OUTLIER")])
        self.assertIn("VAFLI", flags[0].detail)
        self.assertIn("085", flags[0].detail)
        self.assertEqual(flags[0].tips, [(WAFER, "o'xshash nomli 7 ta tovarda shu kod")])     # eng ko'p uchraydigan kod
        # guruh kichik — xulosa qilinmaydi
        self.assertEqual(K.check_name_neighbours(group[:6] + [group[-1]]), [])
        # guruh izchil emas (brend nomi: har xil tovar, sakkiz bob, hech biri odatiy emas) — xulosa qilinmaydi
        spread = [f"0{c}001001000000000" for c in (17, 18, 19, 20, 21, 22, 33, 34)]
        mixed = [item(n, f"NESTLE {n}", spread[n % 8]) for n in range(1, 17)] + [item(99, "NESTLE G'ALATI", IRON)]
        self.assertEqual(K.check_name_neighbours(mixed), [])
        # bitta bob odatiy (20 %), qolgan tovarlar har biri o'z bobida — guruh izchil emas: hech kim ayblanmaydi
        scattered = ([item(n, f"LOLA {n}", WAFER) for n in range(1, 4)]
                     + [item(10 + n, f"LOLA X{n}", f"0{20 + n}001001000000000") for n in range(1, 13)])
        self.assertEqual(K.check_name_neighbours(scattered), [])
        # bir necha odatiy bob bo'lsa ham (sharbat: ichimlik va sok) yolg'izi baribir ko'rinadi
        juices = [item(n, f"SOK {n}", [DRINK, "02009001006081016"][n % 2]) for n in range(1, 13)] + [item(99, "SOK G'ALATI", IRON)]
        self.assertEqual([f.product_id for f in K.check_name_neighbours(juices)], [99])
        # bobi ikki tovarda uchrasa — yolg'iz emas
        pair = group[:-1] + [item(13, "VAFLI A", IRON), item(14, "VAFLI B", IRON)]
        self.assertEqual(K.check_name_neighbours(pair), [])
        # boshqa so'z bilan boshlanadigan tovar guruhga kirmaydi
        self.assertEqual(K.check_name_neighbours(group[:-1] + [item(13, "PECHENYE VAFLI", IRON)]), [])

    def test_the_loner_in_its_category(self):
        from apps.fiscal import code_checks as K

        sweets = ([item(n, f"TOVAR {n}", WAFER, category=7) for n in range(1, 21)] + [item(n, f"BOSHQA {n}", SWEET, category=7) for n in range(21, 31)]
                  + [item(31, "FALGA", "02403002001004135", category=7)])
        flags = K.check_categories(sweets, {7: "Shirinliklar"})
        self.assertEqual([(f.product_id, f.issue) for f in flags], [(31, "CATEGORY_OUTLIER")])
        self.assertIn("Shirinliklar", flags[0].detail)
        self.assertEqual(flags[0].tips, [])                                              # kategoriya juda keng — kod taklif qilinmaydi
        self.assertEqual(K.check_categories(sweets[:20] + [sweets[-1]], {7: "Shirinliklar"}), [])    # kategoriya kichik
        self.assertEqual(K.check_categories([item(1, "X", IRON)], {}), [])                           # kategoriyasiz


if TEST_POSTGRES_URL:
    from tests import test_customer_payments_page as M   # klass nomi modulga olinmaydi — ota testlar bu yerda qayta yurmasin

    req = M.req

    class CodeChecksPageTests(M.CustomerPaymentsPageTests):
        for _name in [n for n in dir(M.CustomerPaymentsPageTests) if n.startswith("test_")]:
            vars()[_name] = None
        del _name

        async def asyncSetUp(self):
            await super().asyncSetUp()
            from apps.mxik.models import MxikCode
            from apps.product.models import Category, Product, ProductBarcode

            def product(name, mxik, *, weighed=False, company=None, barcode=None, active=True, category=None):
                p = Product(name=name, mxik_code=mxik, is_weighted=weighed, is_active=active, category_id=category,
                            company_id=self.tid if company is None else company, unit="kg" if weighed else "dona")
                if barcode:
                    p.barcodes = [ProductBarcode(barcode=barcode)]
                return p

            async with self.tenancy.tenant_session(self.tid) as s:
                cat = Category(name="Shirinliklar", company_id=self.tid)
                s.add(cat)
                await s.flush()
                named = {
                    "vafli": product("VAFLI SHIRMOY KG", IRON, weighed=True),                       # o'xshash nomlilardan farq + tortma/donali + begona guruh
                    "suv": product("SUV HYDROLIFE 0.5L", "02202002001010009", barcode="4780069000147"),   # shtrix-kod boshqa kodga biriktirilgan
                    "eski": product("ESKI KODLI TOVAR", "09999999999999999"),                      # Tasnifda yo'q
                    "falga": product("FALGA GARNET", "02403002001004135", category=cat.id),         # kategoriyasida yolg'iz
                    "ochiq": product("O'CHIRILGAN VAFLI", IRON, active=False),                     # faol emas — tekshirilmaydi
                    "begona": product("BEGONA ESKI KODLI", "09999999999999998", company=self.tid + 1000),
                }
                rest = ([product(f"VAFLI SORT {n}", WAFER) for n in range(1, 9)] + [product(f"VAFLI SHOKO {n}", WAFER2) for n in range(1, 4)]
                        + [product(f"KONFET {n}", SWEET, category=cat.id) for n in range(1, 21)]
                        + [product(f"PECHENYE {n}", WAFER, category=cat.id) for n in range(1, 12)])
                s.add_all([*named.values(), *rest])
                await s.commit()
                self.p = {k: v.id for k, v in named.items()}
            async with self.tenancy.control_session() as c:
                c.add_all([
                    MxikCode(code=WAFER, name="Вафли ва вафли облаткалари", strict_unit="килограмм"),
                    MxikCode(code=WAFER2, name="Шоколадли вафли"), MxikCode(code=SWEET, name="Конфетлар"),
                    MxikCode(code=IRON, name="Вафельницалар электр", strict_unit="дона"),
                    MxikCode(code="02403002001004135", name="Чекиладиган тамаки"),
                    MxikCode(code="02202002001010009", name="Алкоголсиз ичимлик"),
                    MxikCode(code="02201001001009005", name="Ичимлик суви Hydrolife 0,5 л", barcode="04780069000147"),
                ])
                await c.commit()

        async def scan(self):
            from apps.fiscal import codes as C
            reports = []
            async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as c:
                found = {f.product.name: f for f in await C.scan(s, self.tid, control=c, report=reports)}
            return found, reports[0]

        async def page(self, query="", user=None):
            from apps.retail_admin import di
            from apps.retail_admin.fiscal_code_pages import fiscal_codes_page
            di._current_section.set("fiscal")
            async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as c:
                return await fiscal_codes_page(req("/retail-admin/fiscal/codes", query), session=s, control=c, user=user or self.adm)

        async def test_the_whole_catalog_is_checked(self):
            found, report = await self.scan()
            self.assertEqual((report.checked, report.codes, report.in_tasnif, report.tasnif_ready), (46, 7, 6, True))
            self.assertEqual(set(found), {"VAFLI SHIRMOY KG", "SUV HYDROLIFE 0.5L", "ESKI KODLI TOVAR", "FALGA GARNET"})
            vafli = found["VAFLI SHIRMOY KG"]
            self.assertEqual(set(vafli.issues), {"WEIGHED_GROUP", "UNIT_MISMATCH", "NAME_OUTLIER"})
            self.assertFalse(vafli.suspect_only)
            self.assertEqual(vafli.tips, [(WAFER, "o'xshash nomli 8 ta tovarda shu kod")])
            self.assertIn("дона", vafli.details["UNIT_MISMATCH"])
            suv = found["SUV HYDROLIFE 0.5L"]
            self.assertEqual((set(suv.issues), suv.tips), ({"BARCODE_OTHER"}, [("02201001001009005", "shtrix-kod Tasnifda shu kodga biriktirilgan")]))
            self.assertEqual(set(found["ESKI KODLI TOVAR"].issues), {"NOT_IN_TASNIF"})
            falga = found["FALGA GARNET"]
            self.assertEqual((set(falga.issues), falga.suspect_only), ({"CATEGORY_OUTLIER"}, True))
            self.assertIn("Shirinliklar", falga.details["CATEGORY_OUTLIER"])
            # aniq xatolar oldin, shubhalar oxirida
            self.assertEqual(list(found)[-1], "FALGA GARNET")

        async def test_the_page_shows_it_and_a_fix_removes_it(self):
            from sqlalchemy import func, select
            from apps.product.models import Product
            from apps.retail_admin.fiscal_code_pages import fiscal_codes_save
            from apps.retail_admin import di
            from tests.xlsx_util import table

            async with self.tenancy.tenant_session(self.tid) as s:
                before = (await s.execute(select(func.count(), func.max(Product.updated_at)).select_from(Product))).one()
            html = (await self.page()).body.decode()
            for text in ("Katalog tekshirildi", "<b>46</b> ta faol tovar", "<b>6</b> tasi topildi",
                         "IKPU Tasnif ma&#39;lumotnomasida yo&#39;q", "Shtrix-kod Tasnifda boshqa IKPU&#39;ga biriktirilgan",
                         "Tortma tovar — kod donali", "shubha · O&#39;xshash nomli tovarlardan farq qiladi",
                         "shubha · Kategoriyasidagi tovarlardan farq qiladi", "Faqat aniq xatolar",
                         "Ичимлик суви Hydrolife 0,5 л", "shtrix-kod Tasnifda shu kodga biriktirilgan", "tekshiruvdan",
                         "o&#39;xshash nomli 8 ta tovarda shu kod", "Вафельницалар электр"):
                self.assertIn(text, html, text)
            self.assertNotIn("BEGONA ESKI KODLI", html)                                   # boshqa kompaniya
            self.assertNotIn("O&#39;CHIRILGAN VAFLI", html)                                # faol emas
            async with self.tenancy.tenant_session(self.tid) as s:                        # ko'rish hech narsa yozmaydi
                after = (await s.execute(select(func.count(), func.max(Product.updated_at)).select_from(Product))).one()
            self.assertEqual(tuple(before), tuple(after))

            sure = (await self.page("sure=1")).body.decode().split("<table", 1)[1]
            self.assertNotIn("FALGA GARNET", sure)                                        # faqat shubha — yashirildi
            self.assertIn("VAFLI SHIRMOY KG", sure)                                       # aniq xatosi ham bor — qoladi
            only = (await self.page("issue=BARCODE_OTHER")).body.decode().split("<table", 1)[1]
            self.assertIn("SUV HYDROLIFE", only)
            self.assertNotIn("ESKI KODLI", only)

            sheet = table(await self.page("format=xlsx"))
            self.assertEqual(sheet[0][-2:], ["Ishonch", "Tafsilot"])
            rows = {r[0]: r for r in sheet[1:]}
            self.assertEqual((rows["SUV HYDROLIFE 0.5L"][10], rows["SUV HYDROLIFE 0.5L"][11], rows["SUV HYDROLIFE 0.5L"][14]),
                             ("02201001001009005", "Ичимлик суви Hydrolife 0,5 л", "aniq"))
            self.assertEqual(rows["FALGA GARNET"][14], "shubha")
            self.assertIn("Shirinliklar", rows["FALGA GARNET"][15])

            # taklifni qo'llash: kod Tasnifdagiga almashadi va tovar ro'yxatdan tushadi
            di._current_section.set("fiscal")
            async with self.tenancy.tenant_session(self.tid) as s:
                await fiscal_codes_save(self.p["suv"], mxik_code="02201001001009005", package_code="", package_set="", mark="", next="",
                                        session=s, user=self.adm)
            found, _ = await self.scan()
            self.assertNotIn("SUV HYDROLIFE 0.5L", found)
            async with self.tenancy.tenant_session(self.tid) as s:
                await fiscal_codes_save(self.p["vafli"], mxik_code=WAFER, package_code="", package_set="", mark="", next="", session=s, user=self.adm)
            self.assertNotIn("VAFLI SHIRMOY KG", (await self.scan())[0])

        async def test_an_incomplete_reference_accuses_nobody(self):
            from sqlalchemy import delete
            from apps.mxik.models import MxikCode

            async with self.tenancy.control_session() as c:                               # ma'lumotnomada bitta kod qoldi
                await c.execute(delete(MxikCode).where(MxikCode.code != WAFER))
                await c.commit()
            found, report = await self.scan()
            self.assertFalse(report.tasnif_ready)
            self.assertFalse(any("NOT_IN_TASNIF" in f.issues for f in found.values()))
            self.assertIn("to‘liq yuklanmagan", (await self.page()).body.decode())
            # Tasnifsiz ham ishlaydi: katalogning o'z ichidagi tekshiruvlar
            from apps.fiscal import codes as C
            async with self.tenancy.tenant_session(self.tid) as s:
                alone = {f.product.name: f for f in await C.scan(s, self.tid)}
            self.assertIn("NAME_OUTLIER", alone["VAFLI SHIRMOY KG"].issues)
            self.assertNotIn("ESKI KODLI TOVAR", alone)


if __name__ == "__main__":
    unittest.main()
