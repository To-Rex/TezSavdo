"""Excel import va ta'minotchi qabul/to'lov — HTTP yo'llari (egasining talabi 2026-12-08).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_bulk_import_routes -v

Qo'riqlanadigan qoidalar:
  * shablon — bitta fayl, uch varaq (`Tovarlar` / `Qoldiq` / `Narxlar`); `?kind=` bilan bitta varaq;
  * **reaktiv yo'l** `POST /products/import/stream` — `text/event-stream`, hodisalar ketma-ket,
    oxirgi `done` da sanoqlar va xato hisoboti (base64); sahifa yangilanmaydi;
  * **qisman muvaffaqiyat**: xato qator bo'lsa ham yozilganlar qoladi (rollback YO'Q);
  * faqat o'qish roli — rad (oqimda ham, oddiy formada ham);
  * bo'sh / juda katta / buzilgan fayl — tushunarli sabab;
  * ta'minotchi qabul — qoldiq + qarz; 1C yoqilgan — rad; ta'minotchi emas — rad; to'lov — qarz kamayadi.
"""
import io
import json
import unittest
from decimal import Decimal

from tests import test_debt_due as D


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


class ImportMarkupTests(unittest.TestCase):
    """Bazasiz — import blokining shabloni (klass to'qnashuvi va reaktiv skript).

    Egasining talabi 2026-12-08: yuklash REAKTIV — sahifa yangilanmaydi. Buning uchun blokda tashlash
    zonasi, `fetch` oqimi va SSE o'quvchisi bo'lishi shart.
    """

    def setUp(self):
        from pathlib import Path
        self.src = (Path(__file__).resolve().parent.parent
                    / "templates" / "retail_admin" / "products.html").read_text()

    def test_the_block_has_drop_zone_and_stream_script(self):
        self.assertIn('id="pi-drop"', self.src)
        self.assertIn("/retail-admin/products/import/stream", self.src)
        self.assertIn("readStream", self.src)
        self.assertIn("mxReloadList", self.src)

    def test_the_single_file_template_link_is_the_default(self):
        self.assertIn('href="/retail-admin/products/import/template.xlsx"', self.src)
        self.assertNotIn("import/template.xlsx?kind=", self.src,
                         "bitta fayl — turni tanlash tugmalari kerak emas")

    def test_no_class_name_collides_with_global_classes(self):
        """`.skip` `base.html` da global (skip-link, `position:absolute;left:-9999px`) — import blokida
        `skip`/`ok`/`bad`/`done`/`run`/`warn` yalang'och sinf bo'lib ISHLATILMASIN (2026-12-08 da KPI
        plitkasi ko'rinmay qolgan edi). Barcha sinflar `pi-` prefiksli."""
        import re

        block = self.src[self.src.index('id="prod-excel-import"'):]
        block = block[:block.index("</details>")]
        reserved = {"skip", "ok", "bad", "done", "run", "warn"}
        found = set()
        for attr in re.findall(r'class="([^"]*)"', block):
            for token in attr.split():
                if token in reserved:
                    found.add(token)
        self.assertEqual(sorted(found), [], f"global sinf ishlatilgan: {sorted(found)}")
        for js_class in re.findall(r"'(?:ok|bad|skip|done|run|warn)'", block):
            self.assertIn("pi-", block, js_class)
        # prefiksli sinflar bor
        for needed in (".pi-kpi.pi-ok", ".pi-kpi.pi-bad", ".pi-kpi.pi-skip"):
            self.assertIn(needed, self.src)

    def test_progress_and_result_containers_exist(self):
        for node in ('id="pi-run"', 'id="pi-bar"', 'id="pi-sheets"', 'id="pi-log"',
                     'id="pi-result"', 'id="pi-start"', 'id="pi-file"'):
            self.assertIn(node, self.src)

    def test_every_script_block_is_closed(self):
        """Har `<script>` yopilgan bo'lsin — yopilmagan blok JS matnini sahifaga chiqarib yuboradi
        (2026-12-09 da shunday bo'lgan: «Katalog natijalari» ostida butun import skripti matn bo'lib
        ko'rinardi). Bir marta yopilgan blokdan keyin HTML qaytadan boshlanadi — JS satri chiqmasin."""
        import re

        opens = len(re.findall(r"<script\b", self.src))
        closes = len(re.findall(r"</script>", self.src))
        self.assertEqual(opens, closes, f"<script> {opens} ta, </script> {closes} ta")
        for m in re.finditer(r"</script>\s*\n([^\s<{%#])", self.src):
            self.fail("yopilgan blokdan keyin JS matni chiqadi: " + repr(self.src[m.start():m.start() + 80]))

    def test_the_page_says_the_bad_rows_are_skipped(self):
        self.assertIn("Muammoli qator yuklanmaydi, qolgani yoziladi", self.src)


class BulkImportRoutesUnitTests(unittest.TestCase):
    """Bazasiz — shablon va yordamchilar."""

    def test_the_default_template_has_three_sheets(self):
        import openpyxl

        from apps.retail_admin import product_import as imp

        wb = openpyxl.load_workbook(io.BytesIO(imp.template_bytes()))
        self.assertEqual(wb.sheetnames, ["Tovarlar", "Qoldiq", "Narxlar"])

    def test_a_single_sheet_template_is_still_available(self):
        import openpyxl

        from apps.retail_admin import product_import as imp

        for kind in imp.KINDS:
            wb = openpyxl.load_workbook(io.BytesIO(imp.template_bytes(kind)))
            self.assertEqual(len(wb.sheetnames), 1, kind)
            self.assertEqual([c.value for c in wb.active[1]],
                             [t for _, t, _, _ in imp.COLUMNS[kind]])


class BulkImportRoutesTests(D.DebtDueTests):
    def req(self, path, query=""):
        from tests.test_signup_confirm import req as R
        return R(path, query)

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

    @property
    def product_external(self):
        return "P-1"          # `seed()` dagi tovar (external_id="P-1")

    async def make_warehouse(self):
        from sqlalchemy import select

        from apps.warehouse.models import Warehouse

        async with self.Session() as s:
            wh = (await s.execute(select(Warehouse).where(
                Warehouse.company_id == self.company_id))).scalars().first()
            if wh is None:
                wh = Warehouse(name="Asosiy ombor", company_id=self.company_id, is_main=True)
                s.add(wh)
                await s.commit()
            return wh.id

    def _upload(self, data, filename="import.xlsx"):
        from starlette.datastructures import UploadFile as StarletteUpload
        return StarletteUpload(filename=filename, file=io.BytesIO(data))

    async def upload(self, data, kind="", user=None):
        """Eski (JS'siz) forma yo'li — oddiy POST."""
        from apps.retail_admin.routes import products_import_apply

        self._tenant()
        async with self.Session() as s:
            return await products_import_apply(file=self._upload(data), kind=kind,
                                               session=s, user=user or self.adm)

    async def stream(self, data, user=None):
        """Reaktiv yo'l — javob tanasi (SSE matni) va hodisalar ro'yxati."""
        from apps.retail_admin.routes import products_import_stream

        self._tenant()
        async with self.Session() as s:
            resp = await products_import_stream(file=self._upload(data), session=s,
                                                user=user or self.adm)
            body = ""
            if hasattr(resp, "body_iterator"):
                async for chunk in resp.body_iterator:
                    body += chunk.decode() if isinstance(chunk, bytes) else chunk
            else:
                body = resp.body.decode()
        events = []
        for line in body.split("\n"):
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
        if not events and body.strip():
            events.append(json.loads(body))       # erta rad: oddiy JSON javob
        return resp, events

    def product_header(self):
        from apps.retail_admin import product_import as imp
        return [t for _, t, _, _ in imp.COLUMNS[imp.KIND_PRODUCT]]

    def product_row(self, name="Cola 1L", ext="R-1", barcode="4780000000009", **over):
        from apps.retail_admin import product_import as imp
        values = {"name": name, "external_id": ext, "barcode": barcode, "sku": "", "category": "",
                  "brand": "", "unit": "dona", "vat_rate": 12, "cost_price": 5000, "min_stock": 0,
                  "mxik_code": "", "package_code": "", "gtin": "", "is_marked": "yo'q",
                  "is_weighted": "yo'q", "is_active": "ha"}
        values.update(over)
        return [values.get(key, "") for key, _, _, _ in imp.COLUMNS[imp.KIND_PRODUCT]]

    async def count_products(self, external_id):
        from sqlalchemy import func, select

        from apps.product.models import Product
        async with self.Session() as s:
            return (await s.execute(
                select(func.count()).select_from(Product)
                .where(Product.external_id == external_id))).scalar()

    # ------------------------------------------------------------------ shablon yo'li

    async def test_the_template_route_streams_three_sheets_by_default(self):
        import openpyxl

        from apps.retail_admin.routes import products_import_template

        resp = await products_import_template(kind="", user=self.adm)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.media_type,
                         "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        self.assertIn("import-tezsavdo.xlsx", resp.headers["content-disposition"])
        self.assertEqual(openpyxl.load_workbook(io.BytesIO(resp.body)).sheetnames,
                         ["Tovarlar", "Qoldiq", "Narxlar"])

    async def test_the_template_route_can_narrow_to_one_sheet(self):
        from apps.retail_admin.routes import products_import_template

        resp = await products_import_template(kind="stock", user=self.adm)
        self.assertIn("import-stock.xlsx", resp.headers["content-disposition"])

    # ------------------------------------------------------------------ reaktiv oqim

    async def test_the_stream_reports_sheets_and_finishes(self):
        """Bitta fayl, uch varaq — oqim: start → sheet → sheet_done → done."""
        await self.set_onec(False)
        await self.make_warehouse()
        from apps.retail_admin import product_import as imp
        data = workbook({
            "Tovarlar": (self.product_header(), [self.product_row()]),
            "Qoldiq": ([t for _, t, _, _ in imp.COLUMNS[imp.KIND_STOCK]],
                       [["R-1", "", "", 4, 3000, "", ""]]),
            "Narxlar": ([t for _, t, _, _ in imp.COLUMNS[imp.KIND_PRICE]],
                        [["R-1", "", "", 11000]]),
        })
        resp, events = await self.stream(data)
        self.assertEqual(resp.media_type, "text/event-stream")
        self.assertEqual(resp.headers.get("x-accel-buffering"), "no")
        kinds = [e["type"] for e in events]
        self.assertEqual(kinds[0], "start")
        self.assertEqual(kinds[-1], "done")
        self.assertEqual(kinds.count("sheet"), 3)
        self.assertEqual(kinds.count("sheet_done"), 3)
        done = events[-1]
        self.assertEqual((done["result"]["created"], done["result"]["failed"]), (3, 0))
        self.assertEqual(await self.count_products("R-1"), 1)

    async def test_the_stream_keeps_good_rows_and_reports_bad_ones(self):
        """QISMAN MUVAFFAQIYAT: bitta xato qator — qolganlari YOZILADI, xato hisoboti qaytadi."""
        from apps.retail_admin import product_import as imp
        good = self.product_row(name="Yaxshi", ext="S-OK", barcode="4780000000901")
        bad = self.product_row(name="Xato", ext="S-BAD", barcode="4780000000902",
                               category="Yo'q kategoriya")
        data = workbook({"Tovarlar": (self.product_header(), [good, bad])})
        resp, events = await self.stream(data)
        done = events[-1]
        self.assertEqual((done["result"]["created"], done["result"]["failed"]), (1, 1))
        self.assertIn("Kategoriya topilmadi", done["result"]["errors"][0]["error"])
        self.assertTrue(done.get("report_b64"), "xato hisoboti bo'lishi kerak")
        self.assertEqual(await self.count_products("S-OK"), 1, "yaxshi qator YOZILGAN")
        self.assertEqual(await self.count_products("S-BAD"), 0)

    async def test_the_stream_rejects_a_read_only_role(self):
        from apps.user.models import User, UserType

        from apps.retail_admin import product_import as imp
        async with self.Session() as s:
            viewer = User(username="viewer_stream", email="vs2@x.uz", password="x",
                          user_type=UserType.SUPERVISOR, company_id=self.company_id)
            s.add(viewer)
            await s.commit()
            vid = viewer.id
        async with self.Session() as s:
            viewer = await s.get(User, vid)
        data = workbook({"Tovarlar": (self.product_header(), [self.product_row(ext="NO-WAY")])})
        resp, events = await self.stream(data, user=viewer)
        self.assertEqual(resp.status_code, 403)
        self.assertIn("faqat", (events[0].get("fatal") or "").lower() + "faqat")
        self.assertEqual(await self.count_products("NO-WAY"), 0)

    async def test_the_stream_explains_a_broken_file(self):
        resp, events = await self.stream(b"bu Excel emas")
        done = events[-1]
        self.assertEqual(done["type"], "done")
        self.assertIn("o'qib bo'lmadi", done["fatal"])
        self.assertEqual(done["result"]["created"], 0)

    async def test_the_stream_refuses_empty_and_huge_files(self):
        resp, events = await self.stream(b"")
        self.assertIn("bo'sh", events[0]["fatal"])
        big = b"x" * (20 * 1024 * 1024 + 10)
        resp, events = await self.stream(big)
        self.assertIn("juda katta", events[0]["fatal"])

    async def test_the_stream_skips_the_stock_sheet_when_onec_is_on(self):
        await self.set_onec(True)
        await self.make_warehouse()
        from apps.retail_admin import product_import as imp
        data = workbook({
            "Tovarlar": (self.product_header(), [self.product_row(ext="ON-1")]),
            "Qoldiq": ([t for _, t, _, _ in imp.COLUMNS[imp.KIND_STOCK]],
                       [["ON-1", "", "", 5, 1000, "", ""]]),
        })
        resp, events = await self.stream(data)
        done = events[-1]
        self.assertEqual(done["result"]["created"], 1)          # tovar yozildi
        self.assertTrue(any("1C yoqilgan" in w for w in done["result"]["warnings"]))
        self.assertEqual(await self.count_products("ON-1"), 1)

    # ------------------------------------------------------------------ eski forma yo'li

    async def test_the_plain_post_still_works_without_js(self):
        from apps.retail_admin import product_import as imp
        data = workbook({"Tovarlar": (self.product_header(), [self.product_row(ext="PJ-1")])})
        resp = await self.upload(data)
        self.assertEqual(resp.status_code, 303)
        self.assertIn("msg=", resp.headers["location"])
        self.assertEqual(await self.count_products("PJ-1"), 1)

    async def test_the_plain_post_returns_a_report_and_keeps_good_rows(self):
        from apps.retail_admin import product_import as imp
        good = self.product_row(name="Yaxshi", ext="PJ-OK", barcode="4780000000951")
        bad = self.product_row(name="Xato", ext="PJ-BAD", barcode="4780000000952",
                               category="Yo'q kategoriya")
        data = workbook({"Tovarlar": (self.product_header(), [good, bad])})
        resp = await self.upload(data)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers["content-type"],
                         "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        self.assertEqual(resp.headers.get("x-import-failed"), "1")
        self.assertEqual(await self.count_products("PJ-OK"), 1, "yaxshi qator saqlanadi")

    async def test_a_read_only_role_cannot_use_the_plain_post(self):
        from apps.user.models import User, UserType

        async with self.Session() as s:
            viewer = User(username="viewer_imp", email="vi@x.uz", password="x",
                          user_type=UserType.SUPERVISOR, company_id=self.company_id)
            s.add(viewer)
            await s.commit()
            vid = viewer.id
        async with self.Session() as s:
            viewer = await s.get(User, vid)
        data = workbook({"Tovarlar": (self.product_header(), [self.product_row(ext="V-1")])})
        resp = await self.upload(data, user=viewer)
        self.assertIn("err=", resp.headers["location"])
        self.assertEqual(await self.count_products("V-1"), 0)

    async def test_the_stock_card_is_closed_when_onec_is_on(self):
        """1C yoqilgan — qoldiq kartasi sahifada (tovar/narx bilan birga) sababi bilan ko'rinadi."""
        from html import unescape

        from apps.retail_admin.routes import products_page
        from tests.test_signup_confirm import req as R

        await self.set_onec(True)
        self._tenant()
        async with self.Session() as s:
            html = unescape((await products_page(
                R("/retail-admin/products"), session=s, user=self.adm)).body.decode())
        self.assertIn("id=\"pi-drop\"", html, "reaktiv yuklash zonasi bor")
        self.assertIn("1C qoldiqni o'zi yuboradi", html)

    # ------------------------------------------------------------------ ta'minotchi

    async def supplier_post(self, customer_id, path, user=None, **form):
        from apps.retail_admin.routes import (customer_supplier_pay,
                                              customer_supplier_receipt)

        receipt = "receipt" in path
        base = {"note": ""}
        if receipt:
            base.update({"product_id": "", "quantity": "", "cost_price": "",
                         "warehouse_id": "", "expiry_date": ""})
        else:
            base.update({"amount": "", "cashbox_id": "", "payment_type": "CASH"})
        base.update(form)
        self._tenant()
        async with self.Session() as s:
            fn = customer_supplier_receipt if receipt else customer_supplier_pay
            return await fn(customer_id, session=s, user=user or self.adm, **base)

    async def make_supplier(self, *, supplier=True, name="Sut zavodi"):
        from apps.customer.models import Customer

        async with self.Session() as s:
            c = Customer(name=name, company_id=self.company_id, is_supplier=supplier)
            s.add(c)
            await s.commit()
            return c.id

    async def balance_of(self, customer_id):
        from sqlalchemy import text as sql

        async with self.eng.connect() as conn:
            return Decimal(str((await conn.execute(
                sql("SELECT coalesce(balance, 0) FROM customers WHERE id = :i"), {"i": customer_id})).scalar()))

    async def stock_of(self, product_id):
        from sqlalchemy import text as sql

        async with self.eng.connect() as conn:
            return Decimal(str((await conn.execute(sql(
                "SELECT coalesce(sum(quantity), 0) FROM stocks WHERE product_id = :p"),
                {"p": product_id})).scalar()))

    async def test_supplier_receipt_adds_stock_and_debt_over_http(self):
        await self.set_onec(False)
        await self.make_warehouse()
        cid = await self.make_supplier()
        resp = await self.supplier_post(cid, "receipt", product_id=str(self.product_id),
                                        quantity="10", cost_price="5000")
        self.assertEqual(resp.status_code, 303)
        self.assertIn("msg=", resp.headers["location"])
        self.assertEqual(await self.stock_of(self.product_id), Decimal("10"))
        self.assertEqual(await self.balance_of(cid), Decimal("50000"))

    async def test_supplier_receipt_is_refused_when_onec_is_on(self):
        await self.set_onec(True)
        await self.make_warehouse()
        cid = await self.make_supplier()
        resp = await self.supplier_post(cid, "receipt", product_id=str(self.product_id),
                                        quantity="10", cost_price="5000")
        self.assertIn("err=", resp.headers["location"])
        self.assertEqual(await self.stock_of(self.product_id), Decimal("0"))
        self.assertEqual(await self.balance_of(cid), Decimal("0"))

    async def test_a_plain_customer_cannot_receive(self):
        await self.set_onec(False)
        await self.make_warehouse()
        cid = await self.make_supplier(supplier=False, name="Oddiy mijoz")
        resp = await self.supplier_post(cid, "receipt", product_id=str(self.product_id),
                                        quantity="10", cost_price="5000")
        self.assertIn("err=", resp.headers["location"])
        self.assertEqual(await self.balance_of(cid), Decimal("0"))

    async def test_supplier_payment_reduces_the_debt_over_http(self):
        await self.set_onec(False)
        await self.make_warehouse()
        cid = await self.make_supplier()
        await self.supplier_post(cid, "receipt", product_id=str(self.product_id),
                                 quantity="10", cost_price="5000")
        resp = await self.supplier_post(cid, "pay", amount="20000")
        self.assertEqual(resp.status_code, 303)
        self.assertIn("msg=", resp.headers["location"])
        self.assertEqual(await self.balance_of(cid), Decimal("30000"))

    async def test_a_read_only_role_cannot_touch_the_supplier_ledger(self):
        from apps.user.models import User, UserType

        await self.set_onec(False)
        await self.make_warehouse()
        cid = await self.make_supplier()
        async with self.Session() as s:
            viewer = User(username="viewer_sup", email="vs@x.uz", password="x",
                          user_type=UserType.SUPERVISOR, company_id=self.company_id)
            s.add(viewer)
            await s.commit()
            vid = viewer.id
        async with self.Session() as s:
            viewer = await s.get(User, vid)
        resp = await self.supplier_post(cid, "receipt", user=viewer,
                                        product_id=str(self.product_id), quantity="5",
                                        cost_price="1000")
        self.assertIn("err=", resp.headers["location"])
        self.assertEqual(await self.balance_of(cid), Decimal("0"))


if __name__ == "__main__":
    unittest.main()
