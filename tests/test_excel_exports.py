"""Admin panel eksportlari faqat Excel (xlsx): har ro'yxat sahifasi haqiqiy xlsx beradi, CSV hech qayerda yo'q.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_excel_exports.py' -v
"""
import glob
import inspect
import io
import os
import re
import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from tests import test_customer_payments_page as M   # klass nomi modulga olinmaydi — ota testlar bu yerda qayta yurmasin
from tests import xlsx_util

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TableExportUnitTests(unittest.TestCase):
    """`apps/retail_admin/table_export.py` — bazasiz."""

    def load(self, content):
        import openpyxl
        return openpyxl.load_workbook(io.BytesIO(content))

    def test_values_keep_their_types(self):
        from apps.retail_admin import table_export

        aware = datetime(2026, 11, 13, 9, 30, tzinfo=timezone(timedelta(hours=5)))
        content = table_export.build_workbook(
            ["ID", "Nomi", "Summa", "Sana", "Vaqt", "Shtrix-kod", "Faol", "Izoh"],
            [[7, "Olma", Decimal("12500.50"), date(2026, 11, 1), aware, "4780000000017", True, None],
             [8, "=1+1", 3.5, None, datetime(2026, 1, 2, 3, 4, 5), "000123", False, "bir\x07 ikki"]],
            sheet="Tovarlar: [sinov]/1")
        self.assertEqual(content[:2], b"PK")
        wb = self.load(content)
        ws = wb.worksheets[0]
        self.assertEqual(ws.title, "Tovarlar   sinov  1")                    # varaq nomiga yaramaydigan belgilar almashtirilgan
        rows = list(ws.iter_rows(values_only=True))
        self.assertEqual(rows[0], ("ID", "Nomi", "Summa", "Sana", "Vaqt", "Shtrix-kod", "Faol", "Izoh"))
        self.assertEqual(rows[1][0], 7)
        self.assertEqual(rows[1][2], 12500.5)                                 # son — Excel'da yig'iladi
        self.assertEqual(rows[1][3], datetime(2026, 11, 1))                   # sana — sana
        self.assertEqual(rows[1][4], datetime(2026, 11, 13, 9, 30))           # vaqt mintaqasi olib tashlangan, soat o'sha
        self.assertEqual(rows[1][5], "4780000000017")                         # shtrix-kod — matn (songa aylanmaydi)
        self.assertEqual((rows[1][6], rows[2][6]), ("ha", "yo'q"))
        self.assertIsNone(rows[1][7])                                         # bo'sh katak
        self.assertEqual(rows[2][5], "000123")                                # bosh nollar joyida
        self.assertEqual(rows[2][7], "bir ikki")                              # boshqaruv belgisi tashlab yuborilgan
        # «=» bilan boshlangan matn — formula emas, matn
        self.assertEqual((ws["B3"].value, ws["B3"].data_type), ("=1+1", "s"))
        self.assertTrue(ws["A1"].font.bold)
        self.assertEqual(ws.freeze_panes, "A2")
        self.assertEqual(ws.auto_filter.ref, "A1:H3")
        self.assertGreaterEqual(ws.column_dimensions["F"].width, 13)

    def test_empty_table_and_file_name(self):
        from apps.retail_admin import table_export

        wb = self.load(table_export.build_workbook(["ID", "Nomi"], []))
        self.assertEqual(list(wb.worksheets[0].iter_rows(values_only=True)), [("ID", "Nomi")])
        self.assertEqual(table_export.xlsx_name("tovarlar.csv"), "tovarlar.xlsx")
        self.assertEqual(table_export.xlsx_name("tovarlar"), "tovarlar.xlsx")
        self.assertEqual(table_export.xlsx_name('qoldiq "A/B": 1.xlsx'), "qoldiq _A_B_ 1.xlsx")
        cd = table_export.content_disposition("qoldiqlar_Asosiy ombor №1.csv")
        cd.encode("latin-1")                                                  # sarlavha HTTP uchun yaroqli
        self.assertIn('filename="qoldiqlar_Asosiy ombor 1.xlsx"', cd)
        self.assertIn("filename*=UTF-8''qoldiqlar_Asosiy%20ombor%20%E2%84%961.xlsx", cd)
        cd = table_export.content_disposition("Қолдиқлар")
        cd.encode("latin-1")
        self.assertIn('filename="export.xlsx"', cd)

    def test_no_csv_left_in_code_or_templates(self):
        """Regressiya qo'riqchisi: admin kodida CSV javobi, shablonlarda CSV tugmasi yoki havolasi yo'q."""
        for path in glob.glob(os.path.join(ROOT, "apps", "**", "*.py"), recursive=True):
            src = open(path, encoding="utf-8").read()
            self.assertNotIn("text/csv", src, path)
            self.assertNotIn("_csv_response", src, path)
            self.assertIsNone(re.search(r"^import csv$", src, re.M), path)
        for path in glob.glob(os.path.join(ROOT, "templates", "**", "*.html"), recursive=True):
            src = re.sub(r"data:image/svg\+xml[^\"']*", "", open(path, encoding="utf-8").read())
            # Fayl YUKLASH oynasining `accept` ro'yxati eksport emas (masalan, tamg'a kodlari matn fayldan o'qiladi).
            src = re.sub(r"""accept=["'][^"']*["']""", "", src)
            # MXManager tarozi fayl formati (`scale.file_format`: `loader_csv` → plu.csv) — dastur kontrakti, eksport emas.
            src = re.sub(r"""\['loader_csv', 'plu\.csv'\]""", "", src)
            self.assertIsNone(re.search(r"csv", src, re.I), path)


class ExcelExportPagesTests(M.CustomerPaymentsPageTests):
    async def seed_world(self):
        """Har sahifada kamida bitta qator: tovar (kategoriya, brend, shtrix-kod), ombor (qoldiq, harakat), mijoz,
        sotuv, qurilma + ish sessiyasi."""
        from apps.device.models import Device
        from apps.product.models import Brand, Category, Product, ProductBarcode
        from apps.sale.models import Sale, SaleItem
        from apps.warehouse.models import MovementType, Stock, StockMovement, Warehouse
        from apps.working_session_tracking.models import WorkingSession

        async with self.tenancy.tenant_session(self.tid) as s:
            await self.seed(s)
            cat, brand = Category(name="Ichimliklar", company_id=self.tid), Brand(name="Hydrolife", company_id=self.tid)
            wh = Warehouse(name="Asosiy ombor №1", branch_id=self.branch_id, company_id=self.tid)
            s.add_all([cat, brand, wh])
            await s.flush()
            p = Product(name="Suv 1L", company_id=self.tid, category_id=cat.id, brand_id=brand.id, external_id="P-1")
            s.add(p)
            await s.flush()
            dev = Device(device_uuid="dev-1", name="KASSA-1", platform="windows", user_id=self.kassir.id)
            sale = Sale(external_id="X-1", total_amount=Decimal("15000"), branch_id=self.branch_id, warehouse_id=wh.id,
                        cashier_id=self.kassir.id, sold_at=datetime.now())
            s.add_all([ProductBarcode(product_id=p.id, barcode="4780000000017"),
                       Stock(product_id=p.id, warehouse_id=wh.id, quantity=Decimal("12.5")),
                       StockMovement(product_id=p.id, warehouse_id=wh.id, movement_type=MovementType.INCOME, quantity=Decimal("12.5")),
                       dev, sale])
            await s.flush()
            s.add_all([SaleItem(sale_id=sale.id, product_id=p.id, quantity=Decimal("3"), price=Decimal("5000"), amount=Decimal("15000")),
                       WorkingSession(user_id=self.kassir.id, device_name="KASSA-1", session=datetime.now().astimezone(), app="mxsale")])
            await s.commit()
            self.product_id, self.warehouse_id = p.id, wh.id

    async def export(self, fn, section, query, *path_args, fmt="xlsx", user=None):
        from apps.retail_admin import di

        di._current_section.set(section)
        q = (query + "&" if query else "") + f"format={fmt}"
        path = f"/retail-admin/{section}" + "".join(f"/{a}" for a in path_args)
        async with self.tenancy.tenant_session(self.tid) as s, self.tenancy.control_session() as cs:
            kw = {"session": s, "user": user or self.adm}
            if "control" in inspect.signature(fn).parameters:
                kw["control"] = cs
            return await fn(*path_args, M.req(path, q), **kw)

    async def test_every_list_page_exports_a_real_workbook(self):
        from apps.retail_admin import routes as R
        from apps.retail_admin.customer_payment_pages import customer_payments_page

        from apps.user.models import User, UserType

        await self.seed_world()
        root = User(id=900, username="root", email="r@c.uz", password="x", user_type=UserType.SUPERADMIN)   # «Kompaniyalar» — faqat SUPERADMIN
        pages = [
            # (funksiya, bo'lim, so'rov, yo'l argumentlari, kutilgan birinchi ustunlar, kamida shuncha qator)
            (R.companies_page, "companies", "", (), ["ID", "Nomi"], 1),
            (R.branches_page, "branches", "", (), ["ID", "Nomi", "1C kodi", "Kompaniya"], 1),
            (R.users_page, "users", "", (), ["ID", "Username"], 2),
            (R.products_page, "products", "", (), ["ID", "Nomi", "1C kodi"], 1),
            (R.product_detail, "products", "", (self.product_id,), None, 0),
            (R.catalog_page, "catalog", "what=categories", (), ["ID", "Nomi", "1C kodi", "Ota kategoriya", "Tovarlar"], 1),
            (R.catalog_page, "catalog", "what=brands", (), ["ID", "Nomi", "1C kodi", "Tovarlar"], 1),
            (R.warehouses_page, "warehouses", "", (), ["ID", "Nomi", "1C kodi", "Filial"], 1),
            (R.warehouse_detail, "warehouses", "what=stocks", (self.warehouse_id,), ["Tovar ID", "Tovar", "Qoldiq"], 1),
            (R.warehouse_detail, "warehouses", "what=movements", (self.warehouse_id,), None, 1),
            (R.customers_page, "customers", "", (), ["ID", "Nomi", "Telefon"], 2),
            (R.promotions_page, "promotions", "", (), ["ID", "Nomi", "1C kodi"], 0),
            (R.sales_page, "sales", "", (), ["ID", "POS raqami"], 1),
            (R.returns_page, "returns", "", (), None, 0),
            (R.cashboxes_page, "cashboxes", "", (), ["ID", "Nomi", "Turi", "1C kodi", "Filial", "Holat", "O'rin"], 1),
            (R.marking_page, "marking", "", (), ["ID", "Kod", "GTIN", "Holat", "Sotuv", "Sotilgan", "ASL"], 0),
            (R.fiscal_page, "fiscal", "", (), ["ID", "Sotuv", "Fiskal raqam", "Holat", "Urinishlar", "Vaqt"], 0),
            (R.sync_page, "sync", "", (), None, 0),
            (R.sessions_page, "sessions", "", (), ["ID", "Foydalanuvchi", "Qurilma", "Ilova", "Vaqt", "Test"], 1),
            (R.devices_page, "devices", "", (), None, 1),
            (R.notifications_page, "notifications", "", (), None, 0),
            (R.apps_page, "apps", "", (), None, 0),
            (R.stations_report_page, "stations", "", (), None, 0),
            (customer_payments_page, "customer-payments", "all=1", (), ["ID", "Vaqt", "Mijoz", "Telefon"], 5),
        ]
        for fn, section, query, args, head, least in pages:
            with self.subTest(page=fn.__name__, query=query):
                who = root if section == "companies" else None
                resp = await self.export(fn, section, query, *args, user=who)
                rows = xlsx_util.table(resp)                                # media turi, PK, .xlsx nomi shu yerda tekshiriladi
                self.assertTrue(rows and all(isinstance(h, str) and h for h in rows[0]), rows[:1])
                if head:
                    self.assertEqual(rows[0][:len(head)], head)
                self.assertGreaterEqual(len(rows) - 1, least)
                resp.headers["content-disposition"].encode("latin-1")
                # eski havola (`format=csv`) — o'sha Excel; CSV hech qayerdan chiqmaydi
                legacy = await self.export(fn, section, query, *args, fmt="csv", user=who)
                self.assertEqual(xlsx_util.table(legacy)[0], rows[0])

    async def test_numbers_dates_and_texts_in_the_files(self):
        from apps.retail_admin import routes as R

        await self.seed_world()
        # Ombor qoldiqlari: qoldiq — son; fayl nomida ombor nomi (ASCII zaxira + UTF-8)
        resp = await self.export(R.warehouse_detail, "warehouses", "what=stocks", self.warehouse_id)
        rows = xlsx_util.table(resp)
        self.assertEqual(rows[1], [self.product_id, "Suv 1L", 12.5])
        cd = resp.headers["content-disposition"]
        self.assertIn('filename="qoldiqlar_Asosiy ombor 1.xlsx"', cd)
        self.assertIn("filename*=UTF-8''qoldiqlar_Asosiy%20ombor%20%E2%84%961.xlsx", cd)
        # Mijozlar: balans — son, telefon — matn
        rows = xlsx_util.table(await self.export(R.customers_page, "customers", ""))
        col = {n: i for i, n in enumerate(rows[0])}
        ali = next(r for r in rows[1:] if r[col["Nomi"]] == "Ali Valiyev")
        self.assertEqual(ali[col["Telefon"]], "+998901112233")
        self.assertIsInstance(ali[col["Balans"]], (int, float))
        # Tovarlar: boy kitob — to'rt varaq + ma'lumot; shtrix-kod matn
        wb = xlsx_util.workbook(await self.export(R.products_page, "products", ""))
        self.assertEqual(wb.sheetnames, ["Tovarlar", "Shtrix-kodlar", "Narxlar", "Qoldiqlar", "Ma'lumot"])
        self.assertEqual(list(wb["Shtrix-kodlar"].iter_rows(values_only=True))[1], (self.product_id, "Suv 1L", "4780000000017"))
        # Sotuvlar: boy kitob, sotuv bor
        sales = xlsx_util.table(await self.export(R.sales_page, "sales", ""))
        self.assertIn("X-1", [r[1] for r in sales[1:]])


for _name in [n for n in dir(M.CustomerPaymentsPageTests) if n.startswith("test_")]:
    setattr(ExcelExportPagesTests, _name, None)


if __name__ == "__main__":
    unittest.main()
