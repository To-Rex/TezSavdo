"""Bitta Excel fayl, uch varaq — qisman muvaffaqiyat va reaktiv oqim (egasining talabi 2026-12-08).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_bulk_import -v

Qo'riqlanadigan qoidalar:
  * **BITTA fayl, uch varaq** (`Tovarlar` / `Qoldiq` / `Narxlar`) — bitta shablon, bitta yuklash;
    varaq nomidan tur aniqlanadi (inglizcha nomlar ham), nom tanilmasa sarlavhalardan;
    bajarish tartibi HAR DOIM: tovarlar → qoldiq → narxlar (qoldiq/narx tovarga bog'lanadi);
  * **QISMAN MUVAFFAQIYAT**: muammoli qator tashlab ketiladi, qolgani YOZILADI (butun fayl bekor qilinmaydi);
  * kalit 1C kodi → shtrix-kod; bor tovar YANGILANADI, yo'q YARATILADI (qayta yuklash dublikat qo'shmaydi);
  * qoldiq — `apply_stock_change(INCOME)`, partiya (FIFO) ochiladi; 1C yoqilgan bo'lsa varaq O'TKAZIB
    YUBORILADI (sabab `warnings` da), tovar/narx esa ishlayveradi;
  * narx — filial/kompaniya darajasi (`prices.apply`), filial narxida ham `company_id`;
  * boshqa kompaniya egallagan `1C kodi`/`shtrix-kod` va fayl ichidagi takror kalit — aniq sabab (IntegrityError emas);
  * o'qib bo'lmaydigan fayl / `MAX_ROWS` / tanilmagan varaq — `fatal` (xato emas, tushunarli sabab);
  * oqim (`iter_import`) hodisalari: start → sheet → progress → sheet_done → done.
"""
import io
import unittest
from decimal import Decimal

from tests import test_debt_due as D


def xlsx(rows, header=None):
    """Sinov Excel fayli — sarlavha + qatorlar (baytlar)."""
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    if header:
        ws.append(header)
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def workbook(sheets: dict):
    """Ko'p varaqli sinov fayli: {"Tovarlar": (header, rows), ...}."""
    import openpyxl

    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for title, (header, rows) in sheets.items():
        ws = wb.create_sheet(title=title)
        if header:
            ws.append(header)
        for row in rows:
            ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class TemplateTests(unittest.TestCase):
    """Bazasiz — shablon tuzilishi va nom aniqlash."""

    def test_the_default_template_has_three_sheets(self):
        import openpyxl

        from apps.retail_admin import product_import as imp

        wb = openpyxl.load_workbook(io.BytesIO(imp.template_bytes()))
        self.assertEqual(wb.sheetnames, ["Tovarlar", "Qoldiq", "Narxlar"])

    def test_each_sheet_has_headers_hints_and_a_sample(self):
        import openpyxl

        from apps.retail_admin import product_import as imp

        wb = openpyxl.load_workbook(io.BytesIO(imp.template_bytes()))
        for kind, title in imp.SHEET_TITLES.items():
            ws = wb[title]
            head = [c.value for c in ws[1]]
            self.assertEqual(head, [t for _, t, _, _ in imp.COLUMNS[kind]], title)
            self.assertTrue(all(ws.cell(row=2, column=i + 1).value for i in range(len(head))), title)
            sample = " ".join(str(ws.cell(row=3, column=i + 1).value) for i in range(len(head)))
            self.assertIn("NAMUNA", sample, title)

    def test_a_single_sheet_template_still_works(self):
        """`?kind=stock` — faqat shu varaq (eski havolalar uchun)."""
        import openpyxl

        from apps.retail_admin import product_import as imp

        wb = openpyxl.load_workbook(io.BytesIO(imp.template_bytes("stock")))
        self.assertEqual(len(wb.sheetnames), 1)
        self.assertEqual([c.value for c in wb.active[1]],
                         [t for _, t, _, _ in imp.COLUMNS[imp.KIND_STOCK]])

    def test_sheet_names_are_recognised_in_both_languages(self):
        from apps.retail_admin import product_import as imp

        self.assertEqual(imp.detect_kind("Tovarlar", []), imp.KIND_PRODUCT)
        self.assertEqual(imp.detect_kind("Qoldiq", []), imp.KIND_STOCK)
        self.assertEqual(imp.detect_kind("Narxlar", []), imp.KIND_PRICE)
        self.assertEqual(imp.detect_kind("Products", []), imp.KIND_PRODUCT)
        self.assertEqual(imp.detect_kind(" STOCKS ", []), imp.KIND_STOCK)
        self.assertEqual(imp.detect_kind("Narx lar", []), imp.KIND_PRICE)

    def test_an_unknown_sheet_name_falls_back_to_headers(self):
        from apps.retail_admin import product_import as imp

        header = [t for _, t, _, _ in imp.COLUMNS[imp.KIND_PRODUCT]]
        self.assertEqual(imp.detect_kind("Sheet1", header), imp.KIND_PRODUCT)
        header = [t for _, t, _, _ in imp.COLUMNS[imp.KIND_PRICE]]
        self.assertEqual(imp.detect_kind("Varaq 2", header), imp.KIND_PRICE)
        self.assertIsNone(imp.detect_kind("Bo'sh", []))

    def test_the_hint_row_is_detected(self):
        from apps.retail_admin import product_import as imp

        hints = tuple(hint for _, _, _, hint in imp.COLUMNS[imp.KIND_PRODUCT])
        self.assertTrue(imp._is_hint_row(imp.KIND_PRODUCT, hints))
        self.assertFalse(imp._is_hint_row(imp.KIND_PRODUCT, ("Cola", "P-1")))
        # sarlavha qatori izoh deb olinmaydi
        titles = tuple(title for _, title, _, _ in imp.COLUMNS[imp.KIND_PRODUCT])
        self.assertFalse(imp._is_hint_row(imp.KIND_PRODUCT, titles))


class BulkImportTests(D.DebtDueTests):
    def _tenant(self):
        from config import tenancy
        tenancy.set_current_tenant(self.company_id)

    async def set_onec(self, enabled: bool):
        from sqlalchemy import text as sql

        async with self.Session() as s:
            await s.execute(sql("UPDATE companies SET onec_enabled = :v WHERE id = :i"),
                            {"v": enabled, "i": self.company_id})
            await s.commit()
        from apps.warehouse import lots as lot_svc
        async with self.Session() as s:
            lot_svc.forget_enabled(s)
        self._tenant()

    async def seed_refs(self):
        """Kategoriya, brend, ombor (filial `seed()` da bor: «Markaz» / F-01)."""
        from apps.product.models import Brand, Category
        from apps.warehouse.models import Warehouse

        async with self.Session() as s:
            cat = Category(name="Ichimliklar", company_id=self.company_id)
            brand = Brand(name="Coca-Cola", company_id=self.company_id)
            wh = Warehouse(name="Asosiy ombor", company_id=self.company_id, is_main=True)
            s.add_all([cat, brand, wh])
            await s.commit()
            return cat.id, brand.id, wh.id

    def header(self, kind):
        from apps.retail_admin import product_import as imp
        return [t for _, t, _, _ in imp.COLUMNS[kind]]

    async def run_import(self, data, commit=True):
        from apps.retail_admin import product_import as imp

        self._tenant()
        async with self.Session() as s:
            result = await imp.import_workbook(s, data, company_id=self.company_id,
                                               username="admin", commit=commit)
            if not commit:
                await s.rollback()
        return result

    async def stock_of(self, product_id):
        from sqlalchemy import text as sql

        async with self.eng.connect() as conn:
            return Decimal(str((await conn.execute(sql(
                "SELECT coalesce(sum(quantity), 0) FROM stocks WHERE product_id = :p"),
                {"p": product_id})).scalar()))

    async def product(self, external_id):
        from sqlalchemy import select

        from apps.product.models import Product
        async with self.Session() as s:
            return (await s.execute(
                select(Product).where(Product.external_id == external_id))).scalars().first()

    def product_row(self, name="Cola 1L", ext="P-100", barcode="4780000000009", **over):
        values = {"name": name, "external_id": ext, "barcode": barcode, "sku": "", "category": "",
                  "brand": "", "unit": "dona", "vat_rate": 12, "cost_price": 5000, "min_stock": 0,
                  "mxik_code": "", "package_code": "", "gtin": "", "is_marked": "yo'q",
                  "is_weighted": "yo'q", "is_active": "ha"}
        values.update(over)
        from apps.retail_admin import product_import as imp
        return [values.get(key, "") for key, _, _, _ in imp.COLUMNS[imp.KIND_PRODUCT]]

    # ------------------------------------------------------------------ bitta fayl, uch varaq

    async def test_all_three_sheets_are_applied_from_one_file(self):
        """Bitta fayl: tovar yaratiladi, qoldiq oshadi, narx yoziladi — hammasi bir yuklashda."""
        await self.set_onec(False)
        cat_id, _, wh_id = await self.seed_refs()
        from apps.product.models import Price
        from sqlalchemy import select

        from apps.retail_admin import product_import as imp
        data = workbook({
            "Tovarlar": (self.header(imp.KIND_PRODUCT),
                         [self.product_row(category="Ichimliklar")]),
            "Qoldiq": (self.header(imp.KIND_STOCK),
                       [["P-100", "", "Asosiy ombor", 10, 4200, "2027-01-01", ""]]),
            "Narxlar": (self.header(imp.KIND_PRICE), [["P-100", "", "", 12500]]),
        })
        res = await self.run_import(data)
        self.assertEqual((res.failed, res.warnings), (0, []), res.rows)
        self.assertEqual((res.created, res.updated), (3, 0))
        product = await self.product("P-100")
        self.assertEqual(product.category_id, cat_id)
        self.assertEqual(await self.stock_of(product.id), Decimal("10"))
        async with self.Session() as s:
            price = (await s.execute(
                select(Price).where(Price.product_id == product.id))).scalars().first()
        self.assertEqual(Decimal(price.price), Decimal("12500"))
        # varaq bo'yicha sanoqlar
        self.assertEqual(set(res.sheets), {"Tovarlar", "Qoldiq", "Narxlar"})
        self.assertEqual(res.sheets["Qoldiq"]["created"], 1)

    async def test_sheets_run_in_order_even_if_the_file_is_reversed(self):
        """Qoldiq varaq'i oldin yozilgan bo'lsa ham tovar AVVAL yaratiladi (bog'lanish buzilmasin)."""
        await self.set_onec(False)
        await self.seed_refs()
        from apps.retail_admin import product_import as imp
        data = workbook({
            "Narxlar": (self.header(imp.KIND_PRICE), [["P-200", "", "", 9000]]),
            "Qoldiq": (self.header(imp.KIND_STOCK), [["P-200", "", "", 5, 4000, "", ""]]),
            "Tovarlar": (self.header(imp.KIND_PRODUCT), [self.product_row(ext="P-200", barcode="")]),
        })
        res = await self.run_import(data)
        self.assertEqual(res.failed, 0, res.rows)
        product = await self.product("P-200")
        self.assertEqual(await self.stock_of(product.id), Decimal("5"))

    async def test_a_bad_row_does_not_stop_the_rest(self):
        """QISMAN MUVAFFAQIYAT: bitta xato qator — qolganlari yoziladi (butun fayl bekor qilinmaydi)."""
        await self.set_onec(False)
        cat_id, _, _ = await self.seed_refs()
        from apps.retail_admin import product_import as imp
        good = self.product_row(name="Yaxshi", ext="OK-1", barcode="4780000000111")
        bad = self.product_row(name="Xato", ext="BAD-1", barcode="4780000000222",
                               category="Yo'q kategoriya")
        other = self.product_row(name="Yana yaxshi", ext="OK-2", barcode="4780000000333")
        res = await self.run_import(workbook({
            "Tovarlar": (self.header(imp.KIND_PRODUCT), [good, bad, other])}))
        self.assertEqual((res.created, res.failed), (2, 1), res.rows)
        self.assertIsNotNone(await self.product("OK-1"))
        self.assertIsNotNone(await self.product("OK-2"))
        self.assertIsNone(await self.product("BAD-1"))
        self.assertIn("Kategoriya topilmadi", res.errors[0].error)

    async def test_stock_sheet_is_skipped_when_onec_is_on_but_products_are_written(self):
        """1C yoqilgan: qoldiq varaq'i O'TKAZIB YUBORILADI (sabab `warnings`), tovar/narx ishlaydi."""
        await self.set_onec(True)
        await self.seed_refs()
        from apps.retail_admin import product_import as imp
        data = workbook({
            "Tovarlar": (self.header(imp.KIND_PRODUCT), [self.product_row()]),
            "Qoldiq": (self.header(imp.KIND_STOCK), [["P-100", "", "", 10, 4000, "", ""]]),
            "Narxlar": (self.header(imp.KIND_PRICE), [["P-100", "", "", 15000]]),
        })
        res = await self.run_import(data)
        self.assertTrue(any("1C yoqilgan" in w for w in res.warnings), res.warnings)
        product = await self.product("P-100")
        self.assertIsNotNone(product, "tovar yozilishi kerak")
        self.assertEqual(await self.stock_of(product.id), Decimal("0"), "qoldiq tegilmaydi")
        self.assertEqual(res.sheets["Qoldiq"]["failed"], 1)   # qator o'tkazilgani hisoblanadi

    async def test_the_sample_and_hint_rows_are_skipped(self):
        """Shablondagi izoh (2-qator) va `NAMUNA` qatori — o'tkaziladi, xato emas."""
        from apps.retail_admin import product_import as imp

        header = self.header(imp.KIND_PRODUCT)
        hints = [h for _, _, _, h in imp.COLUMNS[imp.KIND_PRODUCT]]
        res = await self.run_import(workbook({
            "Tovarlar": (header, [hints, imp._sample_row(imp.KIND_PRODUCT)])}))
        self.assertEqual((res.created, res.updated, res.failed), (0, 0, 0), res.rows)
        self.assertEqual(res.skipped, 1)

    # ------------------------------------------------------------------ tovar

    async def test_a_product_is_updated_not_duplicated(self):
        """Qayta yuklash: kalit 1C kodi → YANGILANADI, dublikat qo'shilmaydi."""
        await self.seed_refs()
        from apps.retail_admin import product_import as imp
        header = self.header(imp.KIND_PRODUCT)
        await self.run_import(workbook({
            "Tovarlar": (header, [self.product_row(name="Eski nom")])}))
        res = await self.run_import(workbook({
            "Tovarlar": (header, [self.product_row(name="Yangi nom")])}))
        self.assertEqual((res.created, res.updated), (0, 1), res.rows)
        product = await self.product("P-100")
        self.assertEqual(product.name, "Yangi nom")

    async def test_a_code_owned_by_another_company_is_a_clear_error(self):
        """`external_id`/`barcode` GLOBAL unikal — boshqa kompaniya kodi tushunarsiz xato bermasin."""
        from apps.company.models import Company
        from apps.product.models import Product, ProductBarcode
        from apps.retail_admin import product_import as imp

        async with self.Session() as s:
            other = Company(name="Boshqa import")
            s.add(other)
            await s.flush()
            alien = Product(name="Begona", company_id=other.id, external_id="FOREIGN-1", unit="dona")
            s.add(alien)
            await s.flush()
            s.add(ProductBarcode(product_id=alien.id, barcode="4780000000777"))
            await s.commit()

        header = self.header(imp.KIND_PRODUCT)
        row = self.product_row(name="Yangi", ext="FOREIGN-1", barcode="")
        res = await self.run_import(workbook({"Tovarlar": (header, [row])}))
        self.assertEqual(res.failed, 1)
        self.assertIn("boshqa kompaniya", res.errors[0].error)

        row = self.product_row(name="Yangi 2", ext="", barcode="4780000000777")
        res = await self.run_import(workbook({"Tovarlar": (header, [row])}))
        self.assertEqual(res.failed, 1)
        self.assertIn("boshqa kompaniya", res.errors[0].error)

    async def test_a_code_repeated_inside_the_file_is_reported(self):
        """Bir faylda takror `1C kodi` — ikkinchisi sabab bilan rad (bazada urilmaydi)."""
        from apps.retail_admin import product_import as imp
        header = self.header(imp.KIND_PRODUCT)
        one = self.product_row(name="Birinchi", ext="DUP-1", barcode="4780000000888")
        two = self.product_row(name="Ikkinchi", ext="DUP-1", barcode="")
        res = await self.run_import(workbook({"Tovarlar": (header, [one, two])}))
        self.assertEqual((res.created, res.failed), (1, 1), res.rows)
        self.assertIn("faylda", res.errors[0].error)

    # ------------------------------------------------------------------ qoldiq / narx

    async def test_stock_rows_open_a_lot_and_receive_the_cost(self):
        await self.set_onec(False)
        await self.seed_refs()
        from sqlalchemy import text as sql

        from apps.retail_admin import product_import as imp
        data = workbook({
            "Tovarlar": (self.header(imp.KIND_PRODUCT), [self.product_row()]),
            "Qoldiq": (self.header(imp.KIND_STOCK),
                       [["P-100", "", "Asosiy ombor", 7, 4200, "2027-03-01", ""]]),
        })
        res = await self.run_import(data)
        self.assertEqual(res.failed, 0, res.rows)
        product = await self.product("P-100")
        async with self.eng.connect() as conn:
            lot = (await conn.execute(sql(
                "SELECT quantity, cost_price FROM stock_lots WHERE product_id = :p"),
                {"p": product.id})).first()
        self.assertIsNotNone(lot, "partiya ochilishi kerak")
        self.assertEqual(Decimal(str(lot[0])), Decimal("7"))
        self.assertEqual(Decimal(str(lot[1])), Decimal("4200"))

    async def test_a_stock_row_for_an_unknown_product_is_reported(self):
        """Qoldiq varaq'ida bo'lmagan tovar — aniq sabab (boshqa qatorlar yoziladi)."""
        await self.set_onec(False)
        await self.seed_refs()
        from apps.retail_admin import product_import as imp
        data = workbook({
            "Tovarlar": (self.header(imp.KIND_PRODUCT), [self.product_row()]),
            "Qoldiq": (self.header(imp.KIND_STOCK),
                       [["P-100", "", "", 5, 1000, "", ""],
                        ["YO-Q-1", "", "", 5, 1000, "", ""]]),
        })
        res = await self.run_import(data)
        self.assertEqual((res.created, res.failed), (2, 1), res.rows)   # tovar + 1 qoldiq
        self.assertIn("Tovar topilmadi", res.errors[0].error)

    async def test_price_rows_write_company_and_branch_levels(self):
        await self.seed_refs()
        from sqlalchemy import select

        from apps.product.models import Price
        from apps.retail_admin import product_import as imp
        data = workbook({
            "Tovarlar": (self.header(imp.KIND_PRODUCT), [self.product_row()]),
            "Narxlar": (self.header(imp.KIND_PRICE),
                        [["P-100", "", "", 12000], ["P-100", "", "Markaz", 13500]]),
        })
        res = await self.run_import(data)
        self.assertEqual((res.created, res.failed), (3, 0), res.rows)
        product = await self.product("P-100")
        async with self.Session() as s:
            rows = (await s.execute(select(Price).where(Price.product_id == product.id))).scalars().all()
        self.assertEqual(len(rows), 2)
        company = next(r for r in rows if r.branch_id is None)
        branch = next(r for r in rows if r.branch_id is not None)
        self.assertEqual((Decimal(company.price), Decimal(branch.price)),
                         (Decimal("12000"), Decimal("13500")))
        # filial narxida ham `company_id` yoziladi (model izohi; admin formasi bilan bir xil)
        self.assertEqual((company.company_id, branch.company_id),
                         (self.company_id, self.company_id))

    async def test_a_foreign_branch_name_is_an_error(self):
        await self.seed_refs()
        from apps.retail_admin import product_import as imp
        data = workbook({
            "Tovarlar": (self.header(imp.KIND_PRODUCT), [self.product_row()]),
            "Narxlar": (self.header(imp.KIND_PRICE), [["P-100", "", "Yoq filial", 1000]]),
        })
        res = await self.run_import(data)
        self.assertEqual(res.failed, 1)
        self.assertIn("Filial topilmadi", res.errors[0].error)

    # ------------------------------------------------------------------ rad etish

    async def test_a_broken_file_is_refused_clearly(self):
        from apps.retail_admin import product_import as imp

        self._tenant()
        async with self.Session() as s:
            result = await imp.import_workbook(s, b"bu Excel emas", company_id=self.company_id,
                                               commit=False)
            await s.rollback()
        self.assertIn("o'qib bo'lmadi", result.fatal)
        self.assertEqual(result.touched, 0)

    async def test_a_file_without_known_sheets_is_refused(self):
        from apps.retail_admin import product_import as imp

        data = workbook({"Tasodif": (["A", "B"], [[1, 2]])})
        self._tenant()
        async with self.Session() as s:
            result = await imp.import_workbook(s, data, company_id=self.company_id, commit=False)
            await s.rollback()
        self.assertIn("tanilgan varaq yo'q", result.fatal)

    async def test_the_row_limit_is_enforced_per_sheet(self):
        from apps.retail_admin import product_import as imp
        header = self.header(imp.KIND_PRODUCT)
        orig = imp.MAX_ROWS
        imp.MAX_ROWS = 2
        try:
            rows = [self.product_row(name=f"T{i}", ext=f"L-{i}", barcode="") for i in range(5)]
            res = await self.run_import(workbook({"Tovarlar": (header, rows)}))
            self.assertIn("qatordan ko'p", res.fatal)
        finally:
            imp.MAX_ROWS = orig

    # ------------------------------------------------------------------ oqim

    async def test_the_stream_reports_every_stage(self):
        """`iter_import` hodisalari: start → sheet(lar) → progress → sheet_done → done."""
        await self.set_onec(False)
        await self.seed_refs()
        from apps.retail_admin import product_import as imp

        data = workbook({
            "Tovarlar": (self.header(imp.KIND_PRODUCT),
                         [self.product_row(name=f"T{i}", ext=f"S-{i}", barcode="") for i in range(3)]),
        })
        self._tenant()
        events = []
        async with self.Session() as s:
            async for event in imp.iter_import(s, data, company_id=self.company_id,
                                               username="admin", commit=True):
                events.append(event["type"])
        self.assertEqual(events[0], "start")
        self.assertEqual(events[-1], "done")
        self.assertIn("sheet", events)
        self.assertIn("sheet_done", events)
        self.assertEqual(events.count("sheet_done"), 1)

    async def test_the_stream_sends_progress_every_step(self):
        """`PROGRESS_STEP` qatorlarda bir marta progress — foydalanuvchi jarayonni ko'radi."""
        from apps.retail_admin import product_import as imp
        header = self.header(imp.KIND_PRODUCT)
        rows = [self.product_row(name=f"P{i}", ext=f"PR-{i}", barcode="") for i in range(3)]
        data = workbook({"Tovarlar": (header, rows)})
        orig = imp.PROGRESS_STEP
        imp.PROGRESS_STEP = 1
        try:
            self._tenant()
            async with self.Session() as s:
                kinds = [e["type"] async for e in imp.iter_import(
                    s, data, company_id=self.company_id, username="admin", commit=False)]
                await s.rollback()
        finally:
            imp.PROGRESS_STEP = orig
        self.assertGreaterEqual(kinds.count("progress"), 3)

    async def test_import_file_still_applies_a_single_kind(self):
        """Eski API (`import_file(kind=...)`) — bir varaqli fayl shu tur sifatida o'qiladi."""
        await self.seed_refs()
        from apps.product.models import Product
        from sqlalchemy import func, select

        from apps.retail_admin import product_import as imp
        header = self.header(imp.KIND_PRODUCT)
        data = xlsx([self.product_row()], header)
        self._tenant()
        async with self.Session() as s:
            res = await imp.import_file(s, data, kind=imp.KIND_PRODUCT,
                                        company_id=self.company_id, username="admin")
            await s.commit()
        self.assertEqual((res.created, res.failed), (1, 0), res.rows)
        async with self.Session() as s:
            self.assertEqual((await s.execute(
                select(func.count()).select_from(Product)
                .where(Product.external_id == "P-100"))).scalar(), 1)


if __name__ == "__main__":
    unittest.main()
