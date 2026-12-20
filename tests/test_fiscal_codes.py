"""«Fiskal cheklar → Tovar kodlari»: fiskal modul rad etgan cheklardan va katalogdan noto'g'ri IKPU / o'ram kodli tovarlarni
topish, sahifa va kodni tuzatish; kassadan kelgan o'ram kodining shtrix-kod o'rnini egallashi (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_fiscal_codes -v

Qo'riqlanadigan qoidalar: modulning haqiqiy javob matnlari to'g'ri o'qiladi; kod shu SOTUVNING tovarlari ichidan topiladi
(begona tovar ro'yxatga tushmaydi, tuzatilgan tovar o'zi tushib qoladi); boshqa kompaniya ko'rmaydi va yozolmaydi; faqat
ko'rish huquqi bor rol yozolmaydi; IKPU almashsa eski o'ram kodi tozalanadi; shtrix-kod o'ram kodi sifatida yozilmaydi;
kassa yuborgan o'ram kodi 1C / admin qiymati ustidan yozilmaydi — faqat maydonda shtrix-kod turgan bo'lsa.
"""
import os
import unittest
from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")

UNMARKED = "Поле маркировки не может быть пустым: [VAFLI SHIRMOY KG · 0.445 kg 08516006014000000]"
CASH = "Наличный расчёт запрещён (Указ Президента Республики Узбекистан № ПК-246)"
UNIT = 'Неправильный код единицы измерения: [TUSHYONKA TIL "POYQADAM" 0.4L  4780144700559]'
MISMATCH = "ИКПУ 02202002001010009 не совпадает со штрих-кодом товара 4780069000147"
SOLD_NEW = ("OK; IKPU (MXIK) kodi yo'q satrlar fiskal chekka kirmadi: PAKET; markirovka kodi sotilgan (muomaladan chiqarilgan) "
            "satrlar fiskal chekka kirmadi: COLA 1.5L")


class CodesUnitTests(unittest.TestCase):
    def test_the_modules_own_words_are_read(self):
        from apps.fiscal import codes as C

        (v,) = C.read_verdicts(UNMARKED)
        self.assertEqual((v.issue, v.codes), ("UNMARKED", ("08516006014000000",)))
        two = C.read_verdicts("Поле маркировки не может быть пустым: [Red bull Железная банка 0,25 л 02202003001002001, "
                              "MAYZ SOYLU 2 SORT KG 02202004004012002]")
        self.assertEqual(two[0].codes, ("02202003001002001", "02202004004012002"))        # nomdagi vergul adashtirmaydi
        self.assertEqual([v.issue for v in C.read_verdicts(CASH)], ["CASH"])
        self.assertEqual([v.issue for v in C.read_verdicts("Наличный расчет запрещен")], ["CASH"])
        (v,) = C.read_verdicts(UNIT)
        self.assertEqual((v.issue, v.codes), ("PACKAGE_WRONG", ("4780144700559",)))
        docs = C.read_verdicts("Неправильный код единицы измерения: [Red bull Железная банка 0,25 л 1234, Flash Апельсиновый, "
                               "Железная банка 0,25 л 1234]")
        self.assertEqual(docs[0].codes, ("1234",))
        (v,) = C.read_verdicts(MISMATCH)
        self.assertEqual((v.issue, v.codes, v.barcode), ("IKPU_MISMATCH", ("02202002001010009",), "4780069000147"))
        (v,) = C.read_verdicts("Коды ИКПУ с указанными значениями не найдены в базе данных: [Red bull 12202003001002001]")
        self.assertEqual((v.issue, v.codes), ("IKPU_UNKNOWN", ("12202003001002001",)))
        (v,) = C.read_verdicts(SOLD_NEW)
        self.assertEqual((v.issue, v.names), ("SOLD", "COLA 1.5L"))
        for text in (None, "", "OK", "cannot encode receipt", "OK; IKPU (MXIK) kodi yo'q satrlar fiskal chekka kirmadi: PAKET",
                     "Ошибка проверки маркировки онлайн: Данный код маркировки выведен из оборота (продан)."):
            self.assertEqual(C.read_verdicts(text), [], text)
        self.assertEqual(set(C.ISSUE_HINTS), set(C.ISSUES))
        self.assertLessEqual(set(C.IKPU_ISSUES) | set(C.PACKAGE_ISSUES), set(C.ISSUES))

    def test_a_barcode_is_not_a_package_code(self):
        from apps.fiscal import codes as C

        self.assertTrue(C.not_package_code("4780144700559"))                          # 13 raqam
        self.assertTrue(C.not_package_code("20012577", ["20012577"]))                 # qisqa, lekin shu tovarning shtrix-kodi
        self.assertTrue(C.not_package_code(" 478014470055 "))
        for ok in ("1332170", "35405", "186886", "", None):
            self.assertFalse(C.not_package_code(ok, ["4780144700559"]), ok)
        self.assertIsNone(C.check_package_code("1332170", ["4780144700559"]))
        self.assertIsNone(C.check_package_code("", []))
        self.assertIn("raqam", C.check_package_code("13A", []))
        self.assertIn("shtrix-kod", C.check_package_code("4780144700559", []))
        self.assertTrue(C.in_group("02403002001011039", C.CASH_GROUPS))
        self.assertTrue(C.in_group("08516006014000000", C.NOT_WEIGHED_GROUPS))
        self.assertFalse(C.in_group("01905002001000000", C.NOT_WEIGHED_GROUPS))
        self.assertFalse(C.in_group(None, C.CASH_GROUPS))

    def test_new_refusal_kinds_on_the_problems_page(self):
        from apps.fiscal import problems as P

        c = P.classify
        self.assertEqual(c("REFUSED", "FAILED", "cannot encode receipt", None), "SUMS")
        self.assertEqual(c("REFUSED", "FAILED", CASH, None), "CASH")
        self.assertEqual(c("REFUSED", "FAILED", "EN: ERROR_RECEIPT_TIME_PAST \n Ru: Время чека старое", None), "TIME")
        self.assertEqual(c("REFUSED", "FAILED", UNIT, None), "PACKAGE")
        self.assertEqual(c("REFUSED", "FAILED", "Ошибка проверки маркировки онлайн: Данный код маркировки выведен из оборота (продан). - 0104780", None), "SOLD")
        self.assertEqual(c("REFUSED", "FAILED", UNMARKED, None), "UNMARKED")
        self.assertEqual(c("REFUSED", "FAILED", MISMATCH, None), "IKPU")
        self.assertEqual(c("REFUSED", "FAILED", "Неправильная сумма НДС. Проверьте правильность вычисления налогов.", None), "VAT")
        self.assertEqual(c("NOT_SENT", "NOT_REQUIRED", None, "Fiskal chek shart emas: hech bir tovarda IKPU (MXIK) kodi yo'q — Non"), "NO_IKPU")
        self.assertEqual(set(P.REASON_HINTS), set(P.REASONS))
        self.assertLessEqual(set(P.NOT_PROBLEMS), set(P.REASONS))
        self.assertTrue(all(len(k) <= 24 for k in P.REASONS))


if TEST_POSTGRES_URL:
    from tests import test_customer_payments_page as M   # klass nomi modulga olinmaydi — ota testlar bu yerda qayta yurmasin

    req = M.req

    class FiscalCodesTests(M.CustomerPaymentsPageTests):
        for _name in [n for n in dir(M.CustomerPaymentsPageTests) if n.startswith("test_")]:
            vars()[_name] = None
        del _name

        async def asyncSetUp(self):
            await super().asyncSetUp()
            from apps.fiscal.models import FiscalReceipt, FiscalReceiptStatus as St
            from apps.mxik.models import MxikCode
            from apps.product.models import Product, ProductBarcode
            from apps.sale.models import Sale, SaleItem

            def product(name, mxik, pkg=None, *, weighed=False, company=None, ext=None, barcode=None, marked=False):
                p = Product(name=name, mxik_code=mxik, package_code=pkg, is_weighted=weighed, is_marked=marked,
                            company_id=self.tid if company is None else company, external_id=ext, unit="kg" if weighed else "dona")
                if barcode:
                    p.barcodes = [ProductBarcode(barcode=barcode)]
                return p

            async with self.tenancy.tenant_session(self.tid) as s:
                p = {
                    "vafli": product("VAFLI SHIRMOY KG", "08516006014000000", "1384336", weighed=True, ext="1c-77"),
                    "qazi": product("QAZI KESMA SALARI KG", "02204001001777001", "1078153", weighed=True),
                    "falga": product("FALGA GARNET 29x10M", "02403002001004135", "1236134"),
                    "stew": product('TUSHYONKA TIL "POYQADAM" 0.4L', "01602001001000000", "4780144700559", barcode="4780144700559"),
                    "water": product("SUV HYDROLIFE 0.5L", "02202002001010009", "1216197", barcode="4780069000147", marked=True),
                    "cola": product("COLA 1.5L", "02202003001004001", "1254790", barcode="4780069000154", marked=True),
                    "non": product("BUHANKA NON 1SHT", "01905002001000000", "1437634"),
                    "monster": product("MONSTER ENERGY 500ML", "02202003001077046", "1254790", barcode="5060947541443"),
                    "old": product("MAYZ SOYLU KG", "02202004004012002", "1356936"),
                    "gum": product("ZI-ZI DONA", "02106999018075008", "20012577", barcode="20012577"),
                    "alien": product("BEGONA VAFLI KG", "08516006014000000", "1384336", weighed=True, company=self.tid + 1000),
                }
                s.add_all(p.values())
                await s.flush()
                now = datetime.now()

                def sale(n, response, names, status=St.FAILED, days=1):
                    row = Sale(external_id=f"C-{n}", total_amount=Decimal("10000"), branch_id=self.branch_id,
                               sold_at=now - timedelta(days=days))
                    s.add(row)
                    return row, response, names, status

                plan = [
                    sale(1, UNMARKED, ["vafli", "non"]),
                    sale(2, UNMARKED, ["vafli"]),
                    sale(3, CASH, ["qazi", "falga", "non"]),
                    sale(4, UNIT, ["stew", "non"]),
                    sale(5, MISMATCH, ["water", "non"]),
                    sale(6, SOLD_NEW, ["cola", "non"], status=St.SUCCESS),
                    sale(7, "Поле маркировки не может быть пустым: [MAYZ SOYLU KG 02202004004012002]", ["old"], days=60),
                    sale(8, "cannot encode receipt", ["non"]),
                    sale(10, "Поле маркировки не может быть пустым: [MONSTER ENERGY 500ML 02202003001077046]", ["monster", "non"]),
                    sale(9, "OK", ["non"], status=St.SUCCESS),
                ]
                await s.flush()
                for row, response, names, status in plan:
                    s.add(FiscalReceipt(sale_id=row.id, status=status, attempts=1, response=response))
                    for name in names:
                        s.add(SaleItem(sale_id=row.id, product_id=p[name].id, quantity=Decimal("1"), price=Decimal("1000"),
                                       amount=Decimal("1000"), product_name=p[name].name))
                await s.commit()
                self.p = {k: v.id for k, v in p.items()}
            async with self.tenancy.control_session() as c:
                c.add_all([MxikCode(code="08516006014000000", name="Вафельницы электрические бытовые"),
                           MxikCode(code="01905007001000000", name="Вафли и вафельные облатки", strict_unit="кг"),
                           MxikCode(code="02204001001777001", name="Вино виноградное натуральное")])
                await c.commit()
            from apps.mxik import service as mxik_service
            mxik_service.invalidate_count()
            self.tips: dict[str, list] = {}

        def suggest(self):
            """Tasnif takliflari — testda aniq ro'yxat (qidiruv o'zi `apps/mxik` testlarida)."""
            from apps.mxik import suggest as mxik_suggest
            from apps.mxik.suggest import Suggestion

            async def fake(session, name, barcodes, limit=3):
                return [Suggestion(code, title, None, None, "кг", score, why) for code, title, score, why in self.tips.get(name, [])][:limit]

            original = mxik_suggest.suggest
            mxik_suggest.suggest = fake
            self.addCleanup(lambda: setattr(mxik_suggest, "suggest", original))

        async def page(self, query="", user=None):
            from apps.retail_admin import di
            from apps.retail_admin.fiscal_code_pages import fiscal_codes_page
            di._current_section.set("fiscal")
            async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as c:
                return await fiscal_codes_page(req("/retail-admin/fiscal/codes", query), session=s, control=c, user=user or self.adm)

        async def save(self, key, user=None, **form):
            from apps.retail_admin import di
            from apps.retail_admin.fiscal_code_pages import fiscal_codes_save
            di._current_section.set("fiscal")
            fields = {"mxik_code": "", "package_code": "", "package_set": "", "mark": "", "next": ""}
            fields.update(form)
            async with self.tenancy.tenant_session(self.tid) as s:
                return await fiscal_codes_save(self.p[key], session=s, user=user or self.adm, **fields)

        async def product(self, key):
            from apps.product.models import Product
            async with self.tenancy.tenant_session(self.tid) as s:
                return await s.get(Product, self.p[key])

        async def scan(self, **kw):
            from apps.fiscal import codes as C
            async with self.tenancy.tenant_session(self.tid) as s:
                return {f.product.name: f for f in await C.scan(s, self.tid, **kw)}

        async def test_found_from_the_refusals_and_from_the_catalog(self):
            found = await self.scan()
            self.assertEqual(set(found), {"VAFLI SHIRMOY KG", "QAZI KESMA SALARI KG", "FALGA GARNET 29x10M",
                                          'TUSHYONKA TIL "POYQADAM" 0.4L', "SUV HYDROLIFE 0.5L", "COLA 1.5L", "ZI-ZI DONA",
                                          "MONSTER ENERGY 500ML"})
            self.assertEqual(found["MONSTER ENERGY 500ML"].issues, {"UNMARKED": 1})
            vafli = found["VAFLI SHIRMOY KG"]
            self.assertEqual(vafli.issues, {"UNMARKED": 2, "WEIGHED_GROUP": 0})                 # ikki chek + katalogdan
            self.assertEqual((vafli.receipts, vafli.needs_ikpu, vafli.needs_package), (2, True, False))
            self.assertIn("08516006014000000", vafli.sample)
            self.assertEqual(found["QAZI KESMA SALARI KG"].issues, {"CASH": 1, "WEIGHED_GROUP": 0})
            self.assertEqual(found["FALGA GARNET 29x10M"].issues, {"CASH": 1})                  # tamaki guruhidagi kod
            stew = found['TUSHYONKA TIL "POYQADAM" 0.4L']
            self.assertEqual(stew.issues, {"PACKAGE_WRONG": 1, "PACKAGE_BARCODE": 0})
            self.assertEqual((stew.needs_ikpu, stew.needs_package, stew.barcodes), (False, True, ["4780144700559"]))
            self.assertEqual(found["SUV HYDROLIFE 0.5L"].issues, {"IKPU_MISMATCH": 1})
            self.assertEqual(found["COLA 1.5L"].issues, {"SOLD": 1})
            self.assertEqual(found["ZI-ZI DONA"].issues, {"PACKAGE_BARCODE": 0})                # o'z shtrix-kodi, qisqa bo'lsa ham
            # eng ko'p chek rad etilgani oldin
            self.assertEqual(next(iter(found)), "VAFLI SHIRMOY KG")
            # davr: 60 kun oldingi rad javobi faqat 90 kunlik ko'rinishda
            self.assertIn("MAYZ SOYLU KG", await self.scan(days=90))
            from apps.fiscal import codes as C
            counts = C.counts(list(found.values()))
            self.assertEqual((counts["UNMARKED"], counts["CASH"], counts["PACKAGE_BARCODE"], counts["WEIGHED_GROUP"]), (2, 2, 2, 2))

        async def test_page_shows_the_official_name_and_suggestions(self):
            from tests.xlsx_util import table

            self.suggest()
            self.tips["VAFLI SHIRMOY KG"] = [
                ("08516006014000000", "Вафельницы электрические бытовые", 96, "avvalgi tanlov (3 marta)"),   # joriy (noto'g'ri) kod
                ("08509001003015025", "Электромеханические приборы", 70, "nomi o'xshash"),                    # tortma bo'lolmaydi
                ("01905007001000000", "Вафли и вафельные облатки", 82, "nomi o'xshash: 1/2 so'z"),
            ]
            html = (await self.page()).body.decode()
            for text in ("VAFLI SHIRMOY KG", "Вафельницы электрические бытовые", "Modul markirovka kodini talab qildi · 2",
                         "01905007001000000", "Вафли и вафельные облатки", "Naqd sotish taqiqlangan guruh",
                         "Вино виноградное натуральное", "O‘ram kodi o‘rnida shtrix-kod".replace("‘", "&#39;"), "1C",
                         "Tovar kodlari", f"/retail-admin/fiscal/codes/{self.p['vafli']}", f"/retail-admin/products/{self.p['vafli']}"):
                self.assertIn(text, html, text)
            self.assertNotIn("BEGONA VAFLI", html)                                             # boshqa kompaniya tovari
            self.assertNotIn("BUHANKA NON", html)                                              # chekda bo'lgan, lekin kodi joyida
            self.assertNotIn("MAYZ SOYLU", html)                                               # 30 kundan eski
            self.assertNotIn('value="08509001003015025"', html)                                # tortmaga texnika kodi taklif qilinmaydi
            self.assertEqual(html.count('name="mxik_code" value="08516006014000000"'), 1)      # joriy kod — faqat qo'lda tanlash maydonida
            self.assertIn("Tasnif ma'lumotnomasida bunday kod yo‘q", html)                       # FALGA kodi ma'lumotnomada yo'q

            only = (await self.page("issue=PACKAGE_BARCODE")).body.decode()
            self.assertIn("TUSHYONKA", only)
            self.assertIn("ZI-ZI DONA", only)
            self.assertNotIn("VAFLI SHIRMOY", only.split("<table", 1)[1])
            self.assertIn("QAZI", (await self.page("q=qazi+02204")).body.decode().split("<table", 1)[1])
            self.assertIn("topilmadi", (await self.page("q=yoq-bunday-tovar")).body.decode())
            self.assertIn("MAYZ SOYLU", (await self.page("days=90")).body.decode())

            stranger = SimpleNamespace(id=5, username="x", user_type=self.adm.user_type, company_id=self.tid + 1000,
                                       admin_sections=None, branch_id=None)
            foreign = (await self.page(user=stranger)).body.decode()
            self.assertNotIn("VAFLI SHIRMOY KG", foreign)                                      # boshqa kompaniya ko'rmaydi
            self.assertIn("BEGONA VAFLI KG", foreign)                                          # o'ziniki — katalogdan

            sheet = table(await self.page("format=xlsx"))
            self.assertEqual(sheet[0][:8], ["Tovar", "Shtrix-kod", "Birlik", "Tortma", "Hozirgi IKPU", "Tasnifdagi nomi", "O'ram kodi", "Muammo"])
            row = next(r for r in sheet[1:] if r[0] == "VAFLI SHIRMOY KG")
            self.assertEqual((row[4], row[5], row[8], row[10], row[11], row[13]),
                             ("08516006014000000", "Вафельницы электрические бытовые", 2, "01905007001000000", "Вафли и вафельные облатки", "1c-77"))
            self.assertEqual(len(sheet), 9)
            # kod to'g'ri, tovar markirovkali: tugma faqat tortma bo'lmagan, belgisi yo'q tovarda
            self.assertEqual(html.count('name="mark" value="1"'), 1)

        async def test_fixing_the_ikpu_clears_the_old_package_code_and_is_logged(self):
            from sqlalchemy import select
            from apps.sync.models import SyncLog

            before = await self.product("vafli")
            resp = await self.save("vafli", mxik_code="01905007001000000", next="/retail-admin/fiscal/codes?issue=UNMARKED&days=30&msg=eski")
            self.assertEqual(resp.status_code, 303)
            self.assertTrue(resp.headers["location"].startswith("/retail-admin/fiscal/codes?issue=UNMARKED&days=30&msg="), resp.headers["location"])
            after = await self.product("vafli")
            self.assertEqual((after.mxik_code, after.package_code), ("01905007001000000", None))  # eski o'ram kodi eski IKPU niki edi
            self.assertIsNone(before.updated_at)
            self.assertIsNotNone(after.updated_at)                                              # kassalar deltada oladi
            async with self.tenancy.tenant_session(self.tid) as s:
                log = (await s.execute(select(SyncLog).where(SyncLog.entity_type == "PRODUCT_ADMIN",
                                                             SyncLog.entity_id == str(self.p["vafli"])))).scalars().all()
            self.assertEqual(len(log), 1)
            self.assertIn("08516006014000000 → 01905007001000000", log[0].message)
            self.assertIn("1C", resp.headers["location"].replace("%20", " "))                    # 1C eslatmasi
            # tuzatilgan tovar ro'yxatdan o'zi tushadi: modul aytgan kod endi unda yo'q, tortma guruh ham emas
            self.assertNotIn("VAFLI SHIRMOY KG", await self.scan())
            # IKPU bilan birga o'ram kodi ham berilsa — o'sha yoziladi
            await self.save("qazi", mxik_code="01601001001000000", package_code="1399453", package_set="1")
            qazi = await self.product("qazi")
            self.assertEqual((qazi.mxik_code, qazi.package_code), ("01601001001000000", "1399453"))

        async def test_package_code_fix_and_validation(self):
            bad = await self.save("stew", package_code="4780144700559", package_set="1")
            self.assertIn("err=", bad.headers["location"])
            self.assertEqual((await self.product("stew")).package_code, "4780144700559")
            self.assertIn("err=", (await self.save("stew", package_code="12A", package_set="1")).headers["location"])
            await self.save("stew", package_code="1399001", package_set="1")
            stew = await self.product("stew")
            self.assertEqual((stew.package_code, stew.mxik_code), ("1399001", "01602001001000000"))   # IKPU ga tegilmadi
            cleared = await self.save("gum", package_code="", package_set="1")                  # bo'sh — tozalash
            self.assertIn("msg=", cleared.headers["location"])
            self.assertIsNone((await self.product("gum")).package_code)
            self.assertNotIn("ZI-ZI DONA", await self.scan())
            self.assertIn("err=", (await self.save("non", mxik_code="12345")).headers["location"])   # 17 raqam emas
            self.assertEqual((await self.product("non")).mxik_code, "01905002001000000")
            same = await self.save("non", mxik_code="01905002001000000")
            self.assertIn("msg=", same.headers["location"])                                     # o'zgarish yo'q — xato ham emas
            self.assertEqual((await self.product("non")).package_code, "1437634")

        async def test_who_may_write_and_where_the_form_returns(self):
            from apps.retail_admin.fiscal_code_pages import HOME, _back
            from apps.user.models import UserType

            viewer = SimpleNamespace(id=7, username="fin", user_type=UserType.FINANCIST, company_id=self.tid, admin_sections=None, branch_id=None)
            denied = await self.save("vafli", user=viewer, mxik_code="01905007001000000")
            self.assertIn("err=", denied.headers["location"])
            self.assertEqual((await self.product("vafli")).mxik_code, "08516006014000000")
            keeper = SimpleNamespace(id=8, username="ombor", user_type=UserType.WAREHOUSE, company_id=self.tid, admin_sections=None, branch_id=None)
            await self.save("vafli", user=keeper, mxik_code="01905007001000000")               # omborchi IKPU ni yozadi
            self.assertEqual((await self.product("vafli")).mxik_code, "01905007001000000")
            stranger = SimpleNamespace(id=5, username="x", user_type=self.adm.user_type, company_id=self.tid + 1000,
                                       admin_sections=None, branch_id=None)
            other = await self.save("qazi", user=stranger, mxik_code="01601001001000000")
            self.assertIn("err=", other.headers["location"])
            self.assertEqual((await self.product("qazi")).mxik_code, "02204001001777001")
            html = (await self.page(user=viewer)).body.decode()
            self.assertIn("QAZI KESMA", html)                                                   # ko'radi
            self.assertNotIn('action="/retail-admin/fiscal/codes/', html)                       # forma yo'q
            # «kod to'g'ri — tovar markirovkali»: belgi qo'yiladi, IKPU ga tegilmaydi, tovar ro'yxatdan tushadi
            self.assertIn("err=", (await self.save("monster", user=keeper, mark="1")).headers["location"])   # omborchi — yo'q
            self.assertFalse((await self.product("monster")).is_marked)
            await self.save("monster", mark="1")
            monster = await self.product("monster")
            self.assertEqual((monster.is_marked, monster.mxik_code, monster.package_code), (True, "02202003001077046", "1254790"))
            self.assertNotIn("MONSTER ENERGY 500ML", await self.scan())
            for raw in ("", "https://evil.example/x", "//evil.example", "/retail-admin/products", "/retail-admin/fiscal/codesx?a=1"):
                self.assertEqual(_back(raw), HOME, raw)
            self.assertEqual(_back("/retail-admin/fiscal/codes?issue=CASH&err=x&page=2"), HOME + "?issue=CASH&page=2")

        async def test_a_package_code_from_the_till_replaces_only_a_barcode(self):
            from apps.product.routes import PackageCodeItem, PackageCodesIn, set_package_codes

            from apps.user.models import UserType
            till = SimpleNamespace(id=900, username="root", user_type=UserType.SUPERADMIN, company_id=None, branch_id=None)   # narxsiz tovarlar ham ko'rinsin

            async def push(items, overwrite=False):
                async with self.tenancy.tenant_session(self.tid) as s:
                    return await set_package_codes(PackageCodesIn(items=[PackageCodeItem(id=self.p[k], package_code=v) for k, v in items],
                                                                  overwrite=overwrite), session=s, current_user=till)

            out = await push([("stew", "1399001"), ("gum", "1332170"), ("non", "9999999"), ("falga", "4780000000017")])
            self.assertEqual(out.updated, 2)
            self.assertEqual((await self.product("stew")).package_code, "1399001")              # maydonda 13 raqamli shtrix-kod edi
            self.assertEqual((await self.product("gum")).package_code, "1332170")               # o'z shtrix-kodi edi
            self.assertEqual((await self.product("non")).package_code, "1437634")               # 1C / admin qiymati saqlanadi
            self.assertEqual((await self.product("falga")).package_code, "1236134")             # kassa shtrix-kod yuborsa — yozilmaydi
            await push([("non", "9999999")], overwrite=True)
            self.assertEqual((await self.product("non")).package_code, "9999999")               # overwrite avvalgidek ishlaydi

        async def test_the_cashiers_own_choice_is_not_counted_as_a_problem(self):
            from apps.fiscal.routes import report_fiscal_events
            from apps.fiscal.schemas import FiscalEventIn, FiscalEventsIn
            from apps.retail_admin import di
            from apps.retail_admin.fiscal_problem_pages import fiscal_problems_page
            from tests.xlsx_util import table

            at = datetime.now().replace(microsecond=0) - timedelta(minutes=5)
            events = [
                FiscalEventIn(key="d:1:1", at=at, method="fastSale", outcome="REFUSED", status="FAILED", error="cannot encode receipt",
                              external_id="C-8", duration_ms=10, amount=1000),
                FiscalEventIn(key="d:2:1", at=at, method="fastSale", outcome="NOT_SENT", status="NOT_REQUIRED", external_id="C-9",
                              error="Fiskal chek yuborilmadi: kassir E-POS'ni shu sotuv uchun o'chirgan", duration_ms=0, amount=1000),
                FiscalEventIn(key="d:3:1", at=at, method="fastSale", outcome="NOT_SENT", status="NOT_REQUIRED", external_id="C-9b",
                              error="Fiskal chek yuborilmadi: kassir E-POS'ni shu sotuv uchun o'chirgan", duration_ms=0, amount=1000),
            ]
            async with self.tenancy.tenant_session(self.tid) as s:
                await report_fiscal_events(FiscalEventsIn(device_uuid="dev-1", device_name="KASSA-1", app_version="1.6.6", events=events),
                                           session=s, current_user=self.api_user())

            async def problems(query=""):
                di._current_section.set("fiscal")
                async with self.tenancy.tenant_session(self.tid) as s:
                    return await fiscal_problems_page(req("/retail-admin/fiscal/problems", query), session=s, user=self.adm)

            html = (await problems()).body.decode()
            body = html.split("<table>", 1)[1]
            self.assertIn("cannot encode receipt", body)
            self.assertNotIn("kassir E-POS", body)                                              # ro'yxatda yo'q
            self.assertIn("1 ta yozuv", html)                                                   # sonda ham yo'q
            self.assertIn("Chek summalari hisobi xato", html)
            self.assertIn("muammo emas", html)                                                  # alohida, soni bilan
            off = (await problems("reason=OFF")).body.decode()
            self.assertIn("kassir E-POS", off.split("<table>", 1)[1])                           # so'ralsa — ko'rinadi
            self.assertIn("2 ta yozuv", off)
            self.assertEqual(len(table(await problems("format=xlsx"))), 2)                      # Excel: sarlavha + bitta muammo
            self.assertEqual(len(table(await problems("format=xlsx&reason=OFF"))), 3)


if __name__ == "__main__":
    unittest.main()
