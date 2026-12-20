"""Ta'minotchi hisob-kitobi (egasining talabi 2026-12-08).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_supplier_ledger -v

Qo'riqlanadigan qoidalar:
  * ta'minotchi — oddiy mijoz (`customers.is_supplier`), ALOHIDA jadval yo'q;
  * **qabul**: omborga kirim (`apply_stock_change(INCOME)`, partiya/FIFO) + `CORRECTION` tranzaksiyasi
    — BITTA tranzaksiyada (biri yiqilsa ikkalasi ham qaytadi);
  * **to'lov**: `PAYMENT` tranzaksiyasi — qarz kamayadi;
  * balans ma'nosi teskari: musbat = KOMPANIYA ta'minotchiga qarzdor;
  * ta'minotchi bo'lmagan mijozga ikkala amal ham rad; miqdor/summa/tannarx ≤ 0 — rad;
  * mijoz kartasi: `supplier` konteksti faqat belgi bo'lsa, qabul formasi tovarlari/omborlari bilan.
"""
import unittest
from decimal import Decimal

from tests import test_debt_due as D


class SupplierLedgerTests(D.DebtDueTests):
    def _tenant(self):
        from config import tenancy
        tenancy.set_current_tenant(self.company_id)

    async def set_onec(self, enabled: bool):
        """1C bayrog'i — qabul faqat 1C o'chirilgan kompaniyada ishlaydi (Kirim bilan bir qoida)."""
        from sqlalchemy import text as sql

        async with self.Session() as s:
            await s.execute(sql("UPDATE companies SET onec_enabled = :v WHERE id = :i"),
                            {"v": enabled, "i": self.company_id})
            await s.commit()
        from apps.warehouse import lots as lot_svc
        async with self.Session() as s:
            lot_svc.forget_enabled(s)
        self._tenant()

    async def make_supplier(self, *, supplier=True, name="Sut zavodi"):
        from apps.customer.models import Customer
        from apps.warehouse.models import Warehouse

        async with self.Session() as s:
            c = Customer(name=name, company_id=self.company_id, is_supplier=supplier)
            s.add(c)
            wh = (await s.execute(
                __import__("sqlalchemy").select(Warehouse)
                .where(Warehouse.company_id == self.company_id))).scalars().first()
            if wh is None:
                s.add(Warehouse(name="Asosiy ombor", company_id=self.company_id, is_main=True))
            await s.commit()
            return c.id

    async def receive(self, customer_id, **kw):
        from apps.retail_admin import supplier_ledger as L

        self._tenant()
        async with self.Session() as s:
            customer = await s.get(__import__("apps.customer.models", fromlist=["Customer"]).Customer, customer_id)
            try:
                res = await L.receive_from_supplier(
                    s, customer=customer, product_id=kw.get("product_id", self.product_id),
                    quantity=Decimal(str(kw.get("quantity", 10))),
                    cost_price=Decimal(str(kw.get("cost_price", 5000))),
                    warehouse_id=kw.get("warehouse_id"), expiry_date=kw.get("expiry_date"),
                    note=kw.get("note", ""), company_id=self.company_id, username="admin")
                await s.commit()
                return res
            except Exception as e:  # noqa: BLE001 — test sababni tekshiradi
                await s.rollback()
                return e

    async def pay_supplier(self, customer_id, amount="10000", **kw):
        from apps.retail_admin import supplier_ledger as L
        from apps.customer.models import Customer

        self._tenant()
        async with self.Session() as s:
            customer = await s.get(Customer, customer_id)
            try:
                balance = await L.pay_supplier(
                    s, customer=customer, amount=Decimal(amount),
                    cashbox_id=kw.get("cashbox_id"), note=kw.get("note", ""),
                    company_id=self.company_id)
                await s.commit()
                return balance
            except Exception as e:  # noqa: BLE001
                await s.rollback()
                return e

    async def balance_of(self, customer_id):
        from sqlalchemy import text as sql

        async with self.eng.connect() as conn:
            return Decimal(str((await conn.execute(
                sql("SELECT coalesce(balance, 0) FROM customers WHERE id = :i"), {"i": customer_id})).scalar()))

    async def stock_of(self, product_id):
        from sqlalchemy import text as sql

        async with self.eng.connect() as conn:
            row = (await conn.execute(sql(
                "SELECT coalesce(sum(quantity), 0) FROM stocks WHERE product_id = :p"), {"p": product_id})).first()
        return Decimal(str(row[0])) if row else Decimal("0")

    async def txs(self, customer_id):
        from sqlalchemy import text as sql

        async with self.eng.connect() as conn:
            return (await conn.execute(sql(
                "SELECT transaction_type, amount FROM customer_transactions "
                "WHERE customer_id = :i ORDER BY id"), {"i": customer_id})).all()

    # ------------------------------------------------------------------ qabul

    async def test_receiving_adds_stock_and_a_debt_to_the_supplier(self):
        """Qabul: qoldiq oshadi + ta'minotchiga qarz yoziladi (10 × 5 000 = 50 000)."""
        await self.set_onec(False)
        cid = await self.make_supplier()
        res = await self.receive(cid, quantity=10, cost_price=5000)
        self.assertNotIsInstance(res, Exception, str(res))
        self.assertEqual(await self.stock_of(self.product_id), Decimal("10"))
        self.assertEqual(await self.balance_of(cid), Decimal("50000"))
        rows = await self.txs(cid)
        self.assertEqual([(r[0], Decimal(str(r[1]))) for r in rows], [("CORRECTION", Decimal("50000"))])

    async def test_receiving_opens_a_lot_with_the_cost(self):
        """Tannarx + yaroqlilik partiyaga (FIFO) tushadi."""
        from sqlalchemy import text as sql

        await self.set_onec(False)
        cid = await self.make_supplier()
        await self.receive(cid, quantity=7, cost_price=4200)
        async with self.eng.connect() as conn:
            lot = (await conn.execute(sql(
                "SELECT quantity, cost_price FROM stock_lots WHERE product_id = :p"),
                {"p": self.product_id})).first()
        self.assertIsNotNone(lot, "partiya ochilishi kerak")
        self.assertEqual(Decimal(str(lot[0])), Decimal("7"))
        self.assertEqual(Decimal(str(lot[1])), Decimal("4200"))

    async def test_several_receipts_accumulate(self):
        await self.set_onec(False)
        cid = await self.make_supplier()
        await self.receive(cid, quantity=5, cost_price=1000)
        await self.receive(cid, quantity=3, cost_price=2000)
        self.assertEqual(await self.stock_of(self.product_id), Decimal("8"))
        self.assertEqual(await self.balance_of(cid), Decimal("11000"))   # 5 000 + 6 000

    async def test_a_non_supplier_customer_is_refused(self):
        """«Ta'minotchi» belgisi bo'lmasa — na ombor, na qarz o'zgaradi."""
        cid = await self.make_supplier(supplier=False, name="Oddiy mijoz")
        res = await self.receive(cid, quantity=10, cost_price=1000)
        self.assertIsInstance(res, Exception)
        self.assertIn("ta'minotchi emas", str(res))
        self.assertEqual(await self.stock_of(self.product_id), Decimal("0"))
        self.assertEqual(await self.balance_of(cid), Decimal("0"))

    async def test_zero_quantity_or_cost_is_refused(self):
        await self.set_onec(False)
        cid = await self.make_supplier()
        for qty, cost in ((0, 1000), (-5, 1000), (10, 0), (10, -100)):
            res = await self.receive(cid, quantity=qty, cost_price=cost)
            self.assertIsInstance(res, Exception, f"{qty}/{cost}")
        self.assertEqual(await self.stock_of(self.product_id), Decimal("0"))
        self.assertEqual(await self.balance_of(cid), Decimal("0"))

    async def test_nothing_is_written_when_the_stock_step_fails(self):
        """Bitta tranzaksiya: qoldiq yozilmasa qarz ham yozilmaydi."""
        await self.set_onec(False)
        cid = await self.make_supplier()
        res = await self.receive(cid, product_id=999_999)      # yo'q tovar
        self.assertIsInstance(res, Exception)
        self.assertEqual(await self.balance_of(cid), Decimal("0"))

    # ------------------------------------------------------------------ to'lov

    async def test_paying_reduces_the_debt(self):
        await self.set_onec(False)
        cid = await self.make_supplier()
        await self.receive(cid, quantity=10, cost_price=5000)      # 50 000 qarz
        balance = await self.pay_supplier(cid, "20000")
        self.assertNotIsInstance(balance, Exception, str(balance))
        self.assertEqual(await self.balance_of(cid), Decimal("30000"))
        rows = await self.txs(cid)
        self.assertEqual([(r[0], Decimal(str(r[1]))) for r in rows],
                         [("CORRECTION", Decimal("50000")), ("CORRECTION", Decimal("-20000"))])

    async def test_payment_to_a_non_supplier_is_refused(self):
        cid = await self.make_supplier(supplier=False, name="Oddiy")
        res = await self.pay_supplier(cid, "1000")
        self.assertIsInstance(res, Exception)
        self.assertEqual(await self.balance_of(cid), Decimal("0"))

    async def test_zero_or_negative_payment_is_refused(self):
        await self.set_onec(False)
        cid = await self.make_supplier()
        for amount in ("0", "-500"):
            self.assertIsInstance(await self.pay_supplier(cid, amount), Exception, amount)
        self.assertEqual(await self.balance_of(cid), Decimal("0"))

    # ------------------------------------------------------------------ xulosa

    async def test_summary_shows_balance_received_and_paid(self):
        from apps.retail_admin import supplier_ledger as L

        await self.set_onec(False)
        cid = await self.make_supplier()
        await self.receive(cid, quantity=10, cost_price=5000)
        await self.pay_supplier(cid, "15000")
        self._tenant()
        async with self.Session() as s:
            customer = await s.get(__import__("apps.customer.models", fromlist=["Customer"]).Customer, cid)
            summary = await L.supplier_summary(s, customer)
        self.assertEqual(summary["received"], Decimal("50000"))
        self.assertEqual(summary["paid"], Decimal("15000"))
        self.assertEqual(summary["count"], 2)

    # ------------------------------------------------------------------ karta

    async def test_the_customers_list_shows_the_supplier_balance_meaning(self):
        """Ro'yxatda ta'minotchi balansi TESKARI o'qiladi: musbat = biz qarzdormiz."""
        from apps.retail_admin.routes import customers_page
        from tests.test_signup_confirm import req as R

        await self.set_onec(False)
        cid = await self.make_supplier()
        await self.receive(cid, quantity=10, cost_price=5000)     # 50 000 — biz qarzdormiz
        self._tenant()
        async with self.Session() as s:
            html = (await customers_page(
                R("/retail-admin/customers", "supplier=1"), session=s, user=self.adm,
                control=None)).body.decode()
        # jadval ko'rinishida «(biz)» belgisi, karta ko'rinishida «biz qarzdor»
        self.assertIn("(biz)", html)
        self.assertIn("Ta'minotchi: musbat = kompaniya qarzdor", html)

    async def test_the_customer_card_shows_the_supplier_block_only_for_suppliers(self):
        from apps.retail_admin.routes import customer_detail
        from tests.test_signup_confirm import req as R

        await self.set_onec(False)
        supplier_id = await self.make_supplier()
        plain_id = await self.make_supplier(supplier=False, name="Oddiy mijoz")

        async with self.Session() as s:
            html = (await customer_detail(supplier_id, R(f"/retail-admin/customers/{supplier_id}"),
                                          session=s, user=self.adm)).body.decode()
        self.assertIn("Ta’minotchi hisob-kitobi", html)
        self.assertIn("supplier-receipt", html)
        self.assertIn("supplier-pay", html)

        async with self.Session() as s:
            html = (await customer_detail(plain_id, R(f"/retail-admin/customers/{plain_id}"),
                                          session=s, user=self.adm)).body.decode()
        self.assertNotIn("supplier-receipt", html)


if __name__ == "__main__":
    unittest.main()
