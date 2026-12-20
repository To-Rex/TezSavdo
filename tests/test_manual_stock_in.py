"""«Kirim» — tovar sahifasidan qo'lda qoldiq kiritish (egasining talabi 2026-12-08).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_manual_stock_in -v

Egasining talabi: kompaniya dialogida **1C'siz rejim** bo'lsin; yoqilganda «Tovarlar» sahifasida
**Kirim** paydo bo'lsin.

Qo'riqlanadigan qoidalar:
  * `manual_stock` — `_manual_stock_allowed` = `not gate.is_enabled()` (1C o'chiq kompaniya);
  * 1C YOQILGAN kompaniyada Kirim tugmasi CHIQMAYDI va POST ham rad etiladi (qoldiq 1C dan keladi —
    ikki marta hisoblanmasin);
  * 1C O'CHIQ: `POST /products/{id}/stock-in` — `apply_stock_change(INCOME)`, qoldiq oshadi;
  * ombor berilmasa — asosiy ombor; berilsa — o'sha (kompaniya doirasi);
  * tannarx + yaroqlilik — partiya (FIFO) shu kirimdan boshlanadi;
  * miqdor ≤ 0 — rad; boshqa kompaniya tovari — rad; faqat o'qish roli — rad;
  * kompaniya formasida 1C tugmasi va «1C'siz rejim» izohi bor.
"""
import unittest
from decimal import Decimal

from tests import test_debt_due as D


class ManualStockInTests(D.DebtDueTests):

    def req(self, path, query=""):
        from tests.test_signup_confirm import req as R
        return R(path, query)

    def _tenant(self):
        """`gate.is_enabled`/`lots.enabled` kompaniyani `current_tenant_id()` dan oladi."""
        from config import tenancy
        tenancy.set_current_tenant(self.company_id)

    async def products_page(self, query=""):
        from apps.retail_admin.routes import products_page
        self._tenant()
        async with self.Session() as s:
            return await products_page(self.req("/retail-admin/products", query), session=s, user=self.adm)

    def html(self, resp):
        from html import unescape
        return unescape(resp.body.decode())

    async def seed_product(self, *, onec=False):
        """Bitta tovar + ombor; `onec` — kompaniya bayrog'i."""
        from apps.company.models import Company
        from apps.product.models import Product
        from apps.warehouse.models import Warehouse

        from sqlalchemy import text as sql_upd

        async with self.Session() as s:
            # to'g'ridan-to'g'ri SQL — ORM keshi/`flush` tartibiga bog'lanmasin
            await s.execute(sql_upd("UPDATE companies SET onec_enabled = :v WHERE id = :i"),
                            {"v": onec, "i": self.company_id})
            await s.commit()
        async with self.Session() as s:
            product = Product(name="Kirim tovari", company_id=self.company_id, unit="dona")
            wh = Warehouse(name="Asosiy ombor", company_id=self.company_id, is_main=True)
            s.add_all([product, wh])
            await s.commit()
            # 1C bayrog'i o'zgardi — partiya hisobi keshini sessiyada tozalaymiz (route ham shunday qiladi)
            from apps.warehouse import lots as lot_svc
            lot_svc.forget_enabled(s)
            return product.id, wh.id

    async def stock_in(self, product_id, user=None, **form):
        from apps.retail_admin.routes import product_stock_in
        self._tenant()
        async with self.Session() as s:
            return await product_stock_in(product_id, session=s, user=user or self.adm, **{
                "warehouse_id": "", "quantity": "", "cost_price": "", "expiry_date": "",
                "note": "", "supplier_id": "", **form})

    async def stock_of(self, product_id, wh_id):
        from sqlalchemy import text as sql
        async with self.eng.connect() as conn:
            row = (await conn.execute(sql(
                "SELECT coalesce(quantity, 0) FROM stocks WHERE product_id = :p AND warehouse_id = :w"),
                {"p": product_id, "w": wh_id})).first()
        return Decimal(str(row[0])) if row else Decimal("0")

    # ------------------------------------------------------------------ ko'rinish

    async def test_the_button_is_hidden_when_onec_is_on(self):
        """1C YOQILGAN — «Kirim» yo'q (qoldiq 1C dan keladi — ikki marta hisoblanmasin)."""
        await self.seed_product(onec=True)
        body = self.html(await self.products_page())
        self.assertNotIn('id="dlg-stock-in"', body)
        self.assertNotIn(">Kirim</span>", body)

    async def test_the_button_appears_without_onec(self):
        """1C O'CHIQ — «Kirim» tugmasi va dialog sahifada."""
        await self.seed_product(onec=False)
        body = self.html(await self.products_page())
        self.assertIn('id="dlg-stock-in"', body)
        self.assertIn('action="/retail-admin/products/', body)
        self.assertIn("Kirim", body)
        self.assertIn("Tannarx", body)
        self.assertIn("Yaroqlilik", body)

    # ------------------------------------------------------------------ yozish

    async def test_stock_in_adds_quantity_and_creates_a_lot(self):
        from sqlalchemy import text as sql

        product_id, wh_id = await self.seed_product(onec=False)
        resp = await self.stock_in(product_id, quantity="10", cost_price="2500", expiry_date="2027-06-01")
        self.assertEqual(resp.status_code, 303)
        self.assertIn("msg=", resp.headers["location"])
        self.assertEqual(await self.stock_of(product_id, wh_id), Decimal("10"))
        async with self.eng.connect() as conn:
            lot = (await conn.execute(sql(
                "SELECT quantity, cost_price FROM stock_lots WHERE product_id = :p"), {"p": product_id})).first()
        self.assertIsNotNone(lot, "partiya (FIFO) ochilishi kerak")
        self.assertEqual(Decimal(str(lot[0])), Decimal("10"))
        self.assertEqual(Decimal(str(lot[1])), Decimal("2500"))

    async def test_two_entries_accumulate(self):
        product_id, wh_id = await self.seed_product(onec=False)
        await self.stock_in(product_id, quantity="5")
        await self.stock_in(product_id, quantity="7")
        self.assertEqual(await self.stock_of(product_id, wh_id), Decimal("12"))

    async def test_stock_in_is_refused_when_onec_is_on(self):
        product_id, wh_id = await self.seed_product(onec=True)
        resp = await self.stock_in(product_id, quantity="10")
        self.assertIn("err=", resp.headers["location"])
        self.assertEqual(await self.stock_of(product_id, wh_id), Decimal("0"))

    async def test_zero_or_negative_quantity_is_refused(self):
        product_id, wh_id = await self.seed_product(onec=False)
        for qty in ("0", "-5", ""):
            resp = await self.stock_in(product_id, quantity=qty)
            self.assertIn("err=", resp.headers["location"], qty)
        self.assertEqual(await self.stock_of(product_id, wh_id), Decimal("0"))

    async def test_read_only_role_cannot_add(self):
        from apps.user.models import User, UserType

        product_id, wh_id = await self.seed_product(onec=False)
        async with self.Session() as s:
            viewer = User(username="viewer_kirim", email="v@x.uz", password="x",
                          user_type=UserType.SUPERVISOR, company_id=self.company_id)
            s.add(viewer)
            await s.commit()
            viewer_id = viewer.id
        async with self.Session() as s:
            viewer = await s.get(User, viewer_id)
            resp = await self.stock_in(product_id, user=viewer, quantity="10")
        self.assertIn("err=", resp.headers["location"])
        self.assertEqual(await self.stock_of(product_id, wh_id), Decimal("0"))

    async def test_another_company_product_is_refused(self):
        from apps.company.models import Company
        from apps.product.models import Product

        await self.seed_product(onec=False)
        async with self.Session() as s:
            other = Company(name=f"Boshqa kirim {self.company_id}")
            s.add(other)
            await s.flush()
            alien = Product(name="Begona", company_id=other.id)
            s.add(alien)
            await s.commit()
            alien_id = alien.id
        resp = await self.stock_in(alien_id, quantity="10")
        self.assertIn("err=", resp.headers["location"])


class SupplierInStockInTests(D.DebtDueTests):
    """«Kirim» dialogida ta'minotchi (egasining talabi 2026-12-09): tanlash + shu yerda yaratish."""

    def _tenant(self):
        from config import tenancy
        tenancy.set_current_tenant(self.company_id)

    async def seed_stock(self):
        """Tovar + asosiy ombor + 1C o'chirilgan kompaniya (ota-sinf `seed()` ni bosmaydi)."""
        from sqlalchemy import text as sql

        from apps.product.models import Product
        from apps.warehouse.models import Warehouse

        async with self.Session() as s:
            await s.execute(sql("UPDATE companies SET onec_enabled = false WHERE id = :i"),
                            {"i": self.company_id})
            await s.commit()
        async with self.Session() as s:
            product = Product(name="Kirim tovari", company_id=self.company_id, unit="dona")
            wh = Warehouse(name="Asosiy ombor", company_id=self.company_id, is_main=True)
            s.add_all([product, wh])
            await s.commit()
            pid, wid = product.id, wh.id
        from apps.warehouse import lots as lot_svc
        async with self.Session() as s:
            lot_svc.forget_enabled(s)
        self._tenant()
        return pid, wid

    async def make_supplier(self, name="Sut zavodi", supplier=True):
        from apps.customer.models import Customer

        async with self.Session() as s:
            c = Customer(name=name, company_id=self.company_id, is_supplier=supplier)
            s.add(c)
            await s.commit()
            return c.id

    async def stock_in(self, product_id, **form):
        from apps.retail_admin.routes import product_stock_in

        base = {"warehouse_id": "", "quantity": "", "cost_price": "", "expiry_date": "",
                "note": "", "supplier_id": ""}
        base.update(form)
        self._tenant()
        async with self.Session() as s:
            return await product_stock_in(product_id, session=s, user=self.adm, **base)

    async def stock_of(self, product_id):
        from sqlalchemy import text as sql

        async with self.eng.connect() as conn:
            return Decimal(str((await conn.execute(sql(
                "SELECT coalesce(sum(quantity), 0) FROM stocks WHERE product_id = :p"),
                {"p": product_id})).scalar()))

    async def balance_of(self, customer_id):
        from sqlalchemy import text as sql

        async with self.eng.connect() as conn:
            return Decimal(str((await conn.execute(sql(
                "SELECT coalesce(balance, 0) FROM customers WHERE id = :i"), {"i": customer_id})).scalar()))

    async def test_without_a_supplier_it_is_a_plain_receipt(self):
        """Ta'minotchi tanlanmasa — avvalgidek: faqat qoldiq, hech qanday qarz yozilmaydi."""
        pid, _ = await self.seed_stock()
        resp = await self.stock_in(pid, quantity="10", cost_price="5000")
        self.assertEqual(resp.status_code, 303)
        self.assertIn("msg=", resp.headers["location"])
        self.assertEqual(await self.stock_of(pid), Decimal("10"))

    async def test_with_a_supplier_it_receives_and_records_the_debt(self):
        """Ta'minotchi tanlansa — QABUL: qoldiq oshadi + unga miqdor×tannarx qarz yoziladi."""
        pid, _ = await self.seed_stock()
        sid = await self.make_supplier()
        resp = await self.stock_in(pid, quantity="10", cost_price="5000",
                                   supplier_id=str(sid))
        self.assertEqual(resp.status_code, 303)
        self.assertIn("msg=", resp.headers["location"])
        self.assertIn("qarz", resp.headers["location"])
        self.assertEqual(await self.stock_of(pid), Decimal("10"))
        self.assertEqual(await self.balance_of(sid), Decimal("50000"))

    async def test_a_supplier_receipt_needs_a_cost_price(self):
        """Qabulda tannarx MAJBURIY — qarz summasi shundan; yo'q bo'lsa rad va hech narsa yozilmaydi."""
        pid, _ = await self.seed_stock()
        sid = await self.make_supplier()
        resp = await self.stock_in(pid, quantity="10", cost_price="", supplier_id=str(sid))
        self.assertIn("err=", resp.headers["location"])
        self.assertEqual(await self.stock_of(pid), Decimal("0"))
        self.assertEqual(await self.balance_of(sid), Decimal("0"))

    async def test_a_non_supplier_customer_is_refused(self):
        """«Ta'minotchi» belgisi bo'lmagan mijoz — rad (ombor ham, qarz ham tegmaydi)."""
        pid, _ = await self.seed_stock()
        cid = await self.make_supplier(name="Oddiy mijoz", supplier=False)
        resp = await self.stock_in(pid, quantity="10", cost_price="1000", supplier_id=str(cid))
        self.assertIn("err=", resp.headers["location"])
        self.assertEqual(await self.stock_of(pid), Decimal("0"))
        self.assertEqual(await self.balance_of(cid), Decimal("0"))

    async def test_a_supplier_of_another_company_is_refused(self):
        from apps.company.models import Company
        from apps.customer.models import Customer

        pid, _ = await self.seed_stock()
        async with self.Session() as s:
            other = Company(name=f"Boshqa {self.company_id}")
            s.add(other)
            await s.flush()
            alien = Customer(name="Begona ta'minotchi", company_id=other.id, is_supplier=True)
            s.add(alien)
            await s.commit()
            alien_id = alien.id
        resp = await self.stock_in(pid, quantity="10", cost_price="1000", supplier_id=str(alien_id))
        self.assertIn("err=", resp.headers["location"])
        self.assertEqual(await self.stock_of(pid), Decimal("0"))

    # ------------------------------------------------------------------ yaratish

    async def create_supplier(self, name="Yangi ta'minotchi", phone="", user=None):
        from apps.retail_admin.routes import product_supplier_create

        self._tenant()
        async with self.Session() as s:
            return await product_supplier_create(name=name, phone_number=phone, session=s,
                                                 user=user or self.adm)

    async def test_a_new_supplier_can_be_created_from_the_dialog(self):
        """«Yangi ta'minotchi» — JSON javob, `is_supplier = True`, kompaniya doirasida."""
        import json

        resp = await self.create_supplier("Kartoshka fermasi", "+998901112233")
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.body)
        self.assertTrue(data.get("id"))
        self.assertEqual(data["name"], "Kartoshka fermasi")
        from sqlalchemy import select

        from apps.customer.models import Customer
        async with self.Session() as s:
            c = (await s.execute(select(Customer).where(Customer.id == data["id"]))).scalar_one()
        self.assertTrue(c.is_supplier)
        self.assertEqual(c.company_id, self.company_id)
        self.assertEqual(c.phone_number, "+998901112233")

    async def test_the_new_supplier_then_receives_a_receipt(self):
        """Yaratilgan ta'minotchi darhol qabulda ishlatiladi."""
        import json

        pid, _ = await self.seed_stock()
        resp = await self.create_supplier("Yangi zavod")
        sid = json.loads(resp.body)["id"]
        out = await self.stock_in(pid, quantity="4", cost_price="2500", supplier_id=str(sid))
        self.assertIn("msg=", out.headers["location"])
        self.assertEqual(await self.stock_of(pid), Decimal("4"))
        self.assertEqual(await self.balance_of(sid), Decimal("10000"))

    async def test_an_empty_supplier_name_is_refused(self):
        import json

        resp = await self.create_supplier("   ")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("nom", json.loads(resp.body)["error"].lower())

    async def test_a_read_only_role_cannot_create_a_supplier(self):
        from apps.user.models import User, UserType

        async with self.Session() as s:
            viewer = User(username="viewer_sup_new", email="vsn@x.uz", password="x",
                          user_type=UserType.SUPERVISOR, company_id=self.company_id)
            s.add(viewer)
            await s.commit()
            vid = viewer.id
        async with self.Session() as s:
            viewer = await s.get(User, vid)
        resp = await self.create_supplier("Ruxsatsiz", user=viewer)
        self.assertEqual(resp.status_code, 403)

    # ------------------------------------------------------------------ ko'rinish

    async def test_the_dialog_lists_suppliers_and_offers_to_create_one(self):
        """Sahifada: ta'minotchi tanlash, «Yangi» tugmasi va yaratish formasi."""
        from html import unescape

        from apps.retail_admin.routes import products_page
        from tests.test_signup_confirm import req as R

        pid, _ = await self.seed_stock()
        await self.make_supplier(name="Sut zavodi MChJ")
        await self.make_supplier(name="Oddiy mijoz", supplier=False)
        self._tenant()
        async with self.Session() as s:
            html = unescape((await products_page(
                R("/retail-admin/products"), session=s, user=self.adm)).body.decode())
        self.assertIn('id="si-supplier"', html)
        self.assertIn("Sut zavodi MChJ", html)
        self.assertNotIn("Oddiy mijoz", html, "ta'minotchi bo'lmagan mijoz ro'yxatda yo'q")
        self.assertIn("/products/suppliers/create", html)
        self.assertIn('id="si-sup-new-box"', html)
        self.assertIn('id="si-sup-name"', html)


class CompanyFormTests(unittest.TestCase):
    """Kompaniya dialogida «1C'siz rejim» izohi (bazasiz — fayl darajasida)."""

    def test_the_form_explains_the_no_onec_mode(self):
        from pathlib import Path

        src = (Path(__file__).resolve().parent.parent / "templates" / "retail_admin" / "companies.html").read_text()
        self.assertIn("onec-off", src)
        self.assertIn("1C'siz rejim", src)
        self.assertIn("Kirim", src)
        # ikkala dialogda (yangi + tahrirlash) ham
        self.assertGreaterEqual(src.count('data-onec-off>'), 2)   # ikkala dialogda (yangi + tahrirlash)

    def test_both_dialogs_pick_one_of_three_1c_modes(self):
        """1C boshqaradi / gibrid / dastur boshqaradi — ikkala dialogda (egasining talabi 2026-12-18)."""
        from pathlib import Path

        from apps.retail_admin.routes import ONEC_MODES

        src = (Path(__file__).resolve().parent.parent / "templates" / "retail_admin" / "companies.html").read_text()
        for mode in ONEC_MODES:                                          # uchta kartochka (radio) × ikki dialog
            self.assertEqual(src.count(f'<input type="radio" name="onec_mode" value="{mode}"'), 2, mode)
            self.assertIn(f'input[value="{mode}"]:checked', src)        # tanlangan rejim izohi JS'siz ko'rinadi
        self.assertEqual(src.count("data-onec-hybrid>"), 2)
        # yangi kompaniyada standart tanlov bor; tahrirlashda YO'Q — rejim tugmadan qo'yiladi, qo'yilmasa
        # forma rejim yubormaydi va server holatni o'zgartirmaydi
        self.assertEqual(src.count('name="onec_mode" value="onec" checked'), 1)
        edit = src.split('<dialog id="dlg-edit">', 1)[1].split("</fieldset>", 1)[0]
        self.assertIn('name="onec_mode"', edit)
        self.assertNotIn(" checked", edit)
        # tahrirlash: rejim dialog ochilishidan OLDIN qo'yiladi; atribut nomi maydon nomidan boshqa —
        # `data-onec_mode` bo'lsa umumiy `openEditDlg` birinchi radioning qiymatini almashtirib qo'yardi
        self.assertIn('onclick="onecPick(this);openEditDlg(\'dlg-edit\', this)"', src)
        self.assertIn('data-onecmode="', src)
        self.assertNotIn("data-onec_mode", src)
        # tanlov yuborilmay qolsa 1C jimgina O'CHMASIN: «tugma formada bor» belgisi endi dialogda yo'q
        self.assertNotIn('name="onec_present"', src)


if __name__ == "__main__":
    unittest.main()
