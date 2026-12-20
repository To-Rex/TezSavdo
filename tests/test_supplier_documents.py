"""Ta'minotchi hujjatlari — gibrid rejim (egasining talabi 2026-12-19).

1C kirimi (`STOCK` hujjati) sarlavha ham olib keladi: ta'minotchi, hujjat summasi (nazorat summasi), izoh, hujjat sanasi.
Ta'minotchi qarzini 1C ham, dastur ham yuritadi va IKKI MARTA HISOBLAMAYDI:

  * qarz hujjat raqamiga bog'lanadi — qayta kelgan hujjat faqat farqni yozadi, bekor qilingani qaytaradi;
  * ta'minotchi topilmasa — xato, hujjat yozilmaydi (qoldiq ham, qarz ham);
  * ta'minotchiga qaytarish (`SUPPLIER_RETURN`) va to'lov (`SUPPLIER_PAYMENT`) ham hujjat bilan;
  * gibridda ta'minotchi balansini 1C `balance` USTIDAN YOZMAYDI — faqat solishtiriladi;
  * dasturda ta'minotchiga to'langan pul 1C navbatiga tushadi, qaytib kelsa takror sanalmaydi;
  * «1C boshqaradi» rejimida hech narsa o'zgarmaydi.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \\
        uv run python -m unittest tests.test_supplier_documents -v
"""
import pathlib
import unittest
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select

from tests import test_stock_lot_1c as H

D = Decimal
ROOT = pathlib.Path(__file__).resolve().parents[1]


class PureTests(unittest.TestCase):
    def test_the_document_head_is_parsed_and_checked(self):
        from apps.sync.services import _doc_head

        head, problem = _doc_head({"supplier_external_id": " K-1 ", "total_amount": "70 000", "comment": " Dekabr ",
                                   "document_date": "2026-12-15", "currency": "usd"})
        self.assertIsNone(problem)
        self.assertEqual(tuple(head), ("K-1", D("70000"), "Dekabr", datetime(2026, 12, 15), "USD"))
        self.assertEqual(tuple(_doc_head({"quantity": 5})[0]), (None,) * 5)             # sarlavhasiz — avvalgidek
        self.assertEqual(_doc_head({"total_amount": 0})[0].total, D("0"))               # 0 — «qarz yo'q», xato emas
        for bad in ({"total_amount": "-1"}, {"total_amount": "ko'p"}, {"document_date": "kecha"},
                    {"document_date": "2099-01-01"}, {"total_amount": 5, "currency": "dollar!"}):
            head, problem = _doc_head(bad)
            self.assertTrue(problem and problem.startswith("stock: invalid "), bad)

    def test_the_errors_are_explained_in_uzbek(self):
        from apps.base.errors import explain_sync_error

        for raw, code, word in (
            ("stock: supplier K-9 not found — send it as a CUSTOMER first; document D-1 was not written: {}",
             "SUPPLIER_NOT_FOUND", "ta'minotchi topilmadi"),
            ("stock: total_amount is required with supplier_external_id (it is the supplier's debt for document D-1) "
             "— nothing written: {}", "REQUIRED_FIELDS", "total_amount"),
            ("stock: document D-1 carries different total_amount on its lines — nothing written: {}",
             "INVALID_VALUE", "har xil"),
            ("supplier_payment: invalid amount: 0 — a number other than 0 is expected: {}", "INVALID_VALUE", "to'lov"),
            ("supplier_payment: document_id P-1 not found or already deleted: {}", "DOCUMENT_NOT_FOUND", "P-1"),
        ):
            told = explain_sync_error(raw)
            self.assertEqual(told["code"], code, raw)
            self.assertIn(word, told["message"])
        from apps.sync.services import SUPPLIER_PAYMENT_OFF
        self.assertEqual(explain_sync_error(f"{SUPPLIER_PAYMENT_OFF}: {{}}")["code"], "HYBRID_ONLY")

    def test_the_table_is_created_at_runtime_and_known_to_the_assistant(self):
        from apps.ai_chat import scope
        from config import tenancy

        self.assertIn("supplier_documents", [name for name, _table in tenancy._runtime_tables()])
        self.assertEqual(scope.TABLE_SECTIONS["supplier_documents"], "customers")
        self.assertTrue((ROOT / "migrations/versions/po8f9a0b1c2d_supplier_documents.py").exists())


class SupplierDocumentTests(H.HybridStockTests):
    for _name in [n for n in dir(H.HybridStockTests) if n.startswith("test_")]:
        vars()[_name] = None
    del _name

    async def asyncSetUp(self):
        await super().asyncSetUp()
        from apps.customer.models import Customer
        from apps.product.models import Product

        async with self.Session() as s:
            s.add_all([Customer(name="Ta'minotchi", external_id="K-1", company_id=1, is_supplier=True),
                       Customer(name="Oddiy mijoz", external_id="K-2", company_id=1),
                       Product(name="Kreatin", external_id="P-2", cost_price=D("3000"), is_active=True)])
            await s.commit()

    # ------------------------------------------------------------------ yordamchilar

    async def _qty(self):
        from apps.warehouse.models import Stock

        async with self.Session() as s:                     # qator hali yo'q (hujjat rad etilgan) — 0
            return D((await s.execute(select(Stock.quantity).where(
                Stock.product_id == self.pid, Stock.warehouse_id == self.wid))).scalar_one_or_none() or 0)

    async def _balance(self, code="K-1", currency="UZS"):
        from apps.customer.models import Customer
        from apps.customer.services import customer_balance_in

        async with self.Session() as s:
            customer = (await s.execute(select(Customer).where(Customer.external_id == code))).scalar_one()
            return await customer_balance_in(s, customer, currency)

    async def _moves(self, code="K-1"):
        """Ta'minotchining harakatlari: (summa, izoh)."""
        from apps.customer.models import Customer, CustomerTransaction

        async with self.Session() as s:
            rows = (await s.execute(
                select(CustomerTransaction).join(Customer, Customer.id == CustomerTransaction.customer_id)
                .where(Customer.external_id == code).order_by(CustomerTransaction.id))).scalars().all()
        return [(r.amount, r.note) for r in rows]

    async def _doc(self, document_id, kind="RECEIPT"):
        from apps.customer.models import SupplierDocument

        async with self.Session() as s:
            return (await s.execute(select(SupplierDocument).where(
                SupplierDocument.kind == kind, SupplierDocument.document_id == document_id))).scalar_one_or_none()

    async def _call(self, entity, *items, how="post"):
        from apps.sync import services

        handlers = {("SUPPLIER_RETURN", "patch"): services.correct_supplier_returns,
                    ("SUPPLIER_RETURN", "delete"): services.delete_supplier_returns,
                    ("SUPPLIER_PAYMENT", "delete"): services.delete_supplier_payments}
        async with self.Session() as s:
            if (entity, how) in handlers:
                result = await handlers[(entity, how)](s, list(items), default_company_id=1)
            else:
                result = await services.apply_from_1c(s, entity, list(items), default_company_id=1)
            await s.commit()
        return result

    def _line(self, **extra):
        return {"product_external_id": "P-1", "warehouse_external_id": "W-1", **extra}

    RECEIPT = {"quantity": 10, "document_id": "D-1", "cost_price": 7000, "supplier_external_id": "K-1",
               "total_amount": 70000}

    # ------------------------------------------------------------------ kirim: qarz bir marta

    async def test_a_receipt_with_a_supplier_records_the_debt_once(self):
        result = await self._send({**self.RECEIPT, "comment": "Dekabr yuki", "document_date": "2026-12-15"})
        self.assertFalse(result.errors or result.warnings, (result.errors, result.warnings))
        self.assertEqual(await self._qty(), D("10"))
        self.assertEqual(await self._balance(), D("70000"))                     # musbat — kompaniya qarzdor
        self.assertEqual(await self._moves(), [(D("70000.00"), "1C kirim D-1 · 15.12.2026 · Dekabr yuki")])
        doc = await self._doc("D-1")
        self.assertEqual((doc.amount, doc.total_amount, doc.comment, doc.document_date, doc.currency, doc.source),
                         (D("70000.00"), D("70000.00"), "Dekabr yuki", datetime(2026, 12, 15), "UZS", "1C"))
        for _again in range(2):                                                 # qayta keldi — hech narsa qo'shilmaydi
            await self._send({**self.RECEIPT, "comment": "Dekabr yuki", "document_date": "2026-12-15"})
        self.assertEqual(await self._balance(), D("70000"))
        self.assertEqual(len(await self._moves()), 1)
        await self._assert_balanced()

    async def test_a_changed_total_moves_the_debt_by_the_difference(self):
        await self._send(self.RECEIPT)
        await self._send({**self.RECEIPT, "quantity": 12, "total_amount": 84000})
        self.assertEqual(await self._balance(), D("84000"))
        self.assertEqual((await self._moves())[-1], (D("14000.00"), "1C kirim D-1 — summasi tuzatildi"))
        result = await self._send({**self.RECEIPT, "quantity": 8, "total_amount": 56000}, how="patch")
        self.assertFalse(result.errors, result.errors)
        self.assertEqual((await self._balance(), await self._qty()), (D("56000"), D("8")))
        # sarlavhasiz tuzatish (bitta qator) — qarzga tegilmaydi: hujjat summasini faqat 1C aytadi
        await self._send({"quantity": 9, "document_id": "D-1"}, how="patch")
        self.assertEqual((await self._balance(), await self._qty()), (D("56000"), D("9")))

    async def test_cancelling_a_receipt_takes_the_debt_back_and_a_resend_restores_it(self):
        await self._send(self.RECEIPT)
        result = await self._send({"document_id": "D-1"}, how="delete")
        self.assertFalse(result.errors, result.errors)
        self.assertEqual((await self._balance(), await self._qty()), (D("0"), D("0")))
        self.assertEqual((await self._moves())[-1], (D("-70000.00"), "1C kirim D-1 — bekor qilindi"))
        self.assertIsNotNone((await self._doc("D-1")).deleted_at)
        await self._send(self.RECEIPT)                                          # o'sha raqam bilan qayta keldi
        self.assertEqual((await self._balance(), await self._qty()), (D("70000"), D("10")))
        self.assertIsNone((await self._doc("D-1")).deleted_at)

    async def test_deleting_one_line_keeps_the_debt_and_says_so(self):
        await self._send(self.RECEIPT, {**self.RECEIPT, "product_external_id": "P-2", "cost_price": 0})
        result = await self._send({"document_id": "D-1"}, how="delete")         # `_send` — faqat P-1 qatori
        self.assertEqual(await self._balance(), D("70000"))
        self.assertTrue(any("still has lines" in w for w in result.warnings), result.warnings)

    # ------------------------------------------------------------------ rad etish

    async def test_an_unknown_supplier_rejects_the_whole_document(self):
        from apps.base.errors import explain_sync_error

        result = await self._send({**self.RECEIPT, "supplier_external_id": "K-404"},
                                  {**self.RECEIPT, "product_external_id": "P-2", "supplier_external_id": "K-404"},
                                  {"quantity": 3, "document_id": "D-2", "cost_price": 5000})
        self.assertEqual(len(result.errors), 2, result.errors)                  # hujjatning ikkala qatori
        self.assertEqual(explain_sync_error(result.errors[0])["code"], "SUPPLIER_NOT_FOUND")
        self.assertEqual(await self._qty(), D("3"))                             # boshqa hujjat yozildi
        self.assertIsNone(await self._doc("D-1"))
        self.assertEqual(await self._moves(), [])

    async def test_a_deleted_supplier_counts_as_unknown(self):
        from apps.customer.models import Customer

        async with self.Session() as s:
            (await s.execute(select(Customer).where(Customer.external_id == "K-1"))).scalar_one().deleted_at = \
                datetime.now()
            await s.commit()
        result = await self._send(self.RECEIPT)
        self.assertEqual(len(result.errors), 1, result.errors)
        self.assertEqual(await self._qty(), D("0"))

    async def test_a_supplier_needs_a_total_and_the_lines_must_agree(self):
        result = await self._send({"quantity": 10, "document_id": "D-1", "supplier_external_id": "K-1"})
        self.assertIn("total_amount is required", result.errors[0])
        result = await self._send(self.RECEIPT, {**self.RECEIPT, "product_external_id": "P-2", "total_amount": 1})
        self.assertEqual(len(result.errors), 2, result.errors)
        self.assertIn("different total_amount", result.errors[0])
        result = await self._send({**self.RECEIPT, "total_amount": "-5"})
        self.assertIn("invalid total_amount", result.errors[0])
        self.assertEqual((await self._qty(), await self._balance()), (D("0"), D("0")))

    # ------------------------------------------------------------------ ta'minotchi

    async def test_a_customer_named_in_a_receipt_becomes_a_supplier(self):
        from apps.customer.models import Customer

        result = await self._send({**self.RECEIPT, "supplier_external_id": "K-2"})
        self.assertFalse(result.errors, result.errors)
        self.assertTrue(any("K-2" in w and "marked as a supplier" in w for w in result.warnings), result.warnings)
        async with self.Session() as s:
            self.assertTrue((await s.execute(select(Customer).where(Customer.external_id == "K-2"))).scalar_one()
                            .is_supplier)
        self.assertEqual(await self._balance("K-2"), D("70000"))

    async def test_a_resend_with_another_supplier_moves_the_whole_debt(self):
        await self._send(self.RECEIPT)
        await self._send({**self.RECEIPT, "supplier_external_id": "K-2"})
        self.assertEqual((await self._balance("K-1"), await self._balance("K-2")), (D("0"), D("70000")))

    async def test_a_supplier_who_also_buys_is_netted_in_one_balance(self):
        from apps.customer.models import Customer, CustomerTransactionType
        from apps.customer.services import record_customer_transaction

        async with self.Session() as s:                                         # nasiyaga 100 000 lik xarid qilgan
            customer = (await s.execute(select(Customer).where(Customer.external_id == "K-1"))).scalar_one()
            await record_customer_transaction(s, customer, transaction_type=CustomerTransactionType.SALE,
                                              amount=D("100000"))
            await s.commit()
        await self._send(self.RECEIPT)                                          # undan 70 000 lik tovar olindi
        self.assertEqual(await self._balance(), D("-30000"))                    # u kompaniyaga 30 000 qarzdor

    # ------------------------------------------------------------------ valyuta

    async def test_a_dollar_receipt_makes_a_dollar_debt(self):
        await self._rate("USD", "12500", 3)
        result = await self._send({"quantity": 10, "document_id": "D-1", "cost_price": 10, "currency": "USD",
                                   "received_at": self._day(1), "supplier_external_id": "K-1", "total_amount": 100})
        self.assertFalse(result.errors or result.warnings, (result.errors, result.warnings))
        self.assertEqual((await self._balance(currency="USD"), await self._balance()), (D("100"), D("0")))
        self.assertEqual((await self._doc("D-1")).currency, "USD")

    # ------------------------------------------------------------------ nazorat summasi

    async def test_the_control_total_is_compared_with_the_lines(self):
        result = await self._send({**self.RECEIPT, "total_amount": 75000})
        self.assertTrue(any("differs from its lines" in w for w in result.warnings), result.warnings)
        self.assertEqual(await self._balance(), D("75000"))                     # qarz — 1C aytgan summa
        result = await self._send({**self.RECEIPT, "total_amount": 70000.4})    # yaxlitlash farqi — signal emas
        self.assertFalse(result.warnings, result.warnings)

    async def test_a_partial_resend_gives_no_false_alarm(self):
        both = [{**self.RECEIPT, "total_amount": 100000},
                {**self.RECEIPT, "product_external_id": "P-2", "cost_price": 3000, "total_amount": 100000}]
        result = await self._send(*both)
        self.assertFalse(result.errors or result.warnings, (result.errors, result.warnings))
        result = await self._send(both[0], how="patch")                         # faqat bitta qator, sarlavha o'sha
        self.assertFalse(result.errors or result.warnings, (result.errors, result.warnings))
        self.assertEqual(await self._balance(), D("100000"))
        result = await self._send({"quantity": 10, "document_id": "D-9", "total_amount": 5})   # tannarxsiz — tekshirilmaydi
        self.assertFalse(result.warnings, result.warnings)

    async def test_a_head_without_a_supplier_is_kept_and_writes_no_debt(self):
        result = await self._send({"quantity": 10, "document_id": "D-1", "cost_price": 7000, "total_amount": 70000,
                                   "comment": "Ombor to'ldirildi", "document_date": "2026-12-10"})
        self.assertFalse(result.errors or result.warnings, (result.errors, result.warnings))
        doc = await self._doc("D-1")
        self.assertEqual((doc.customer_id, doc.amount, doc.total_amount, doc.comment),
                         (None, D("0.00"), D("70000.00"), "Ombor to'ldirildi"))
        await self._send(self.RECEIPT)                                          # keyin ta'minotchi bilan keldi
        await self._send({"quantity": 10, "document_id": "D-1", "comment": "Tuzatilgan izoh"})
        doc = await self._doc("D-1")                                            # ta'minotchisiz sarlavha qarzni olib tashlamaydi
        self.assertEqual((await self._balance(), doc.comment), (D("70000"), "Tuzatilgan izoh"))

    # ------------------------------------------------------------------ boshqa rejim / surat / sinov

    async def test_in_1c_mode_the_head_is_not_kept_and_stock_is_written_as_before(self):
        await self._mode(True, False)
        result = await self._send({"quantity": 10, "document_id": "D-1", "supplier_external_id": "K-404",
                                   "total_amount": 70000})
        self.assertFalse(result.errors, result.errors)
        self.assertEqual([w for w in result.warnings if "supplier_external_id" in w][0].split(":")[0], "stock")
        self.assertEqual(len(result.warnings), 1)
        self.assertEqual((await self._qty(), await self._doc("D-1")), (D("10"), None))

    async def test_a_snapshot_cannot_carry_a_head(self):
        result = await self._send({"quantity": 10, "supplier_external_id": "K-1", "total_amount": 70000})
        self.assertFalse(result.errors, result.errors)
        self.assertTrue(any("without document_id" in w for w in result.warnings), result.warnings)
        self.assertEqual((await self._qty(), await self._balance()), (D("10"), D("0")))

    async def test_a_dry_run_writes_no_debt(self):
        from apps.sync import dry_run, services

        async with self.Session() as s:
            dry_run.arm(s)
            result = await services.apply_from_1c(s, "STOCK", [self._line(**self.RECEIPT)], default_company_id=1)
            await services.apply_from_1c(s, "SUPPLIER_PAYMENT", [
                {"external_id": "PAY-1", "supplier_external_id": "K-1", "amount": 5000}], default_company_id=1)
            await s.commit()
        self.assertFalse(result.errors, result.errors)
        self.assertEqual((await self._qty(), await self._balance(), await self._doc("D-1")), (D("0"), D("0"), None))

    # ------------------------------------------------------------------ ta'minotchiga qaytarish

    async def test_a_supplier_return_lowers_the_debt_and_its_cancel_restores_it(self):
        await self._send(self.RECEIPT)
        back = self._line(quantity=2, document_id="R-1", supplier_external_id="K-1", total_amount=14000,
                          comment="Yaroqsiz")
        result = await self._call("SUPPLIER_RETURN", back)
        self.assertFalse(result.errors or result.warnings, (result.errors, result.warnings))
        self.assertEqual((await self._balance(), await self._qty()), (D("56000"), D("8")))
        self.assertEqual((await self._moves())[-1], (D("-14000.00"), "1C ta'minotchiga qaytarish R-1 · Yaroqsiz"))
        await self._call("SUPPLIER_RETURN", back)                               # qayta keldi
        self.assertEqual(await self._balance(), D("56000"))
        await self._call("SUPPLIER_RETURN", {**back, "quantity": 3, "total_amount": 21000}, how="patch")
        self.assertEqual((await self._balance(), await self._qty()), (D("49000"), D("7")))
        await self._call("SUPPLIER_RETURN", {"document_id": "R-1"}, how="delete")
        self.assertEqual((await self._balance(), await self._qty()), (D("70000"), D("10")))
        result = await self._call("SUPPLIER_RETURN", {**back, "document_id": "R-2", "supplier_external_id": "K-404"})
        self.assertEqual(len(result.errors), 1, result.errors)
        self.assertEqual(await self._qty(), D("10"))

    async def test_a_write_off_ignores_the_head(self):
        await self._send(self.RECEIPT)
        result = await self._call("WRITE_OFF", self._line(quantity=1, document_id="W-9", supplier_external_id="K-404",
                                                          total_amount=7000))
        self.assertFalse(result.errors or result.warnings, (result.errors, result.warnings))
        self.assertEqual((await self._balance(), await self._qty()), (D("70000"), D("9")))

    # ------------------------------------------------------------------ to'lov hujjati

    async def test_a_payment_document_lowers_the_debt_once(self):
        await self._send(self.RECEIPT)
        pay = {"external_id": "PAY-1", "supplier_external_id": "K-1", "amount": 50000, "paid_at": "2026-12-16",
               "comment": "Bank orqali"}
        result = await self._call("SUPPLIER_PAYMENT", pay)
        self.assertFalse(result.errors or result.warnings, (result.errors, result.warnings))
        self.assertEqual((result.created, await self._balance()), (1, D("20000")))
        self.assertEqual((await self._moves())[-1],
                         (D("-50000.00"), "1C ta'minotchiga to'lov PAY-1 · 16.12.2026 · Bank orqali"))
        result = await self._call("SUPPLIER_PAYMENT", pay)                      # takror — pul ikki marta sanalmaydi
        self.assertEqual((result.updated, await self._balance()), (1, D("20000")))
        await self._call("SUPPLIER_PAYMENT", {**pay, "amount": 60000})          # 1C summani tuzatdi
        self.assertEqual(await self._balance(), D("10000"))
        await self._call("SUPPLIER_PAYMENT", {"external_id": "PAY-1"}, how="delete")
        self.assertEqual(await self._balance(), D("70000"))
        again = await self._call("SUPPLIER_PAYMENT", {"external_id": "PAY-1"}, how="delete")
        self.assertIn("not found or already deleted", again.errors[0])
        # manfiy summa — teskari yo'nalish (boshlang'ich qarz / ta'minotchi pul qaytardi): qarz oshadi
        await self._call("SUPPLIER_PAYMENT", {"external_id": "OPEN-1", "supplier_external_id": "K-1", "amount": -5000})
        self.assertEqual(await self._balance(), D("75000"))

    async def test_a_bad_payment_is_rejected(self):
        result = await self._call(
            "SUPPLIER_PAYMENT",
            {"external_id": "PAY-1", "supplier_external_id": "K-404", "amount": 100},
            {"external_id": "PAY-2", "supplier_external_id": "K-1", "amount": 0},
            {"supplier_external_id": "K-1", "amount": 100},
            {"external_id": "PAY-4", "supplier_external_id": "K-1", "amount": 100, "currency": "dollar!"})
        self.assertEqual(len(result.errors), 4, result.errors)
        self.assertEqual(await self._balance(), D("0"))
        await self._mode(True, False)                                           # «1C boshqaradi» — hujjat qabul qilinmaydi
        result = await self._call("SUPPLIER_PAYMENT", {"external_id": "PAY-5", "supplier_external_id": "K-1",
                                                       "amount": 100})
        self.assertIn("only in the hybrid mode", result.errors[0])
        self.assertEqual(await self._balance(), D("0"))

    # ------------------------------------------------------------------ 1C `balance` ustidan yozmaydi

    async def _customers(self, *items):
        from apps.sync import services

        async with self.Session() as s:
            result = await services.upsert_customers(s, list(items), default_company_id=1)
            await s.commit()
        return [w for w in result.warnings if "supplier's balance" in w], result

    async def test_in_hybrid_1c_balance_does_not_overwrite_a_supplier(self):
        await self._send(self.RECEIPT)
        # 1C balansi kirimni allaqachon o'z ichiga oladi — ustidan yozilsa ham, qo'shilsa ham xato bo'lardi
        told, result = await self._customers({"external_id": "K-1", "name": "Ta'minotchi", "balance": 70000})
        self.assertFalse(result.errors or told, (result.errors, told))          # mos — jim
        told, _result = await self._customers({"external_id": "K-1", "name": "Ta'minotchi", "balance": 999})
        self.assertEqual(len(told), 1)
        self.assertIn("UZS: 1C 999, here 70000", told[0])
        self.assertEqual(await self._balance(), D("70000"))
        # yangi ta'minotchi ham 0 dan boshlanadi; oddiy mijoz — avvalgidek ustidan yoziladi
        told, _result = await self._customers(
            {"external_id": "K-3", "name": "Yangi", "is_supplier": True, "balances": {"USD": 40}},
            {"external_id": "K-2", "name": "Oddiy mijoz", "balance": -15000})
        self.assertEqual(len(told), 1)
        self.assertEqual((await self._balance("K-3", "USD"), await self._balance("K-2")), (D("0"), D("-15000")))

    async def test_in_1c_mode_the_balance_is_overwritten_as_before(self):
        await self._mode(True, False)
        told, result = await self._customers({"external_id": "K-1", "name": "Ta'minotchi", "balance": 999})
        self.assertFalse(result.errors or told, (result.errors, told))
        self.assertEqual(await self._balance(), D("999"))

    # ------------------------------------------------------------------ dasturdagi to'lov → 1C

    async def _pay(self, amount):
        from apps.customer.models import Customer
        from apps.retail_admin import supplier_ledger

        async with self.Session() as s:
            customer = (await s.execute(select(Customer).where(Customer.external_id == "K-1"))).scalar_one()
            await supplier_ledger.pay_supplier(s, customer=customer, amount=D(str(amount)), company_id=1)
            await s.commit()

    async def _queued(self):
        import json

        from apps.sync.models import SyncEntityType, SyncQueue

        async with self.Session() as s:
            rows = (await s.execute(select(SyncQueue).where(
                SyncQueue.entity_type == SyncEntityType.SUPPLIER_PAYMENT).order_by(SyncQueue.id))).scalars().all()
        return [(r.external_id, json.loads(r.payload)) for r in rows]

    async def test_a_payment_made_here_goes_to_1c_and_its_echo_is_not_counted_twice(self):
        await self._send(self.RECEIPT)
        await self._pay(30000)
        self.assertEqual(await self._balance(), D("40000"))
        (number, payload), = await self._queued()
        self.assertTrue(number.startswith("SP-"))
        self.assertEqual((payload["external_id"], payload["supplier_external_id"], payload["amount"],
                          payload["currency"]), (number, "K-1", "30000", "UZS"))
        doc = await self._doc(number, "PAYMENT")
        self.assertEqual((doc.amount, doc.source), (D("-30000.00"), "APP"))
        # 1C shu to'lovni o'sha raqam bilan qaytarib yubordi — takror hisoblanmaydi
        result = await self._call("SUPPLIER_PAYMENT", {"external_id": number, "supplier_external_id": "K-1",
                                                       "amount": 30000})
        self.assertFalse(result.errors, result.errors)
        self.assertEqual(await self._balance(), D("40000"))

    async def test_outside_hybrid_a_payment_made_here_is_not_queued(self):
        for onec, hybrid in ((True, False), (False, False)):
            await self._mode(onec, hybrid)
            await self._pay(1000)
        self.assertEqual(await self._queued(), [])
        self.assertEqual(await self._balance(), D("-2000"))                     # to'lovning o'zi avvalgidek yoziladi

    # ------------------------------------------------------------------ sotuv sahifasi

    async def test_the_sale_page_names_the_supplier_of_the_receipt(self):
        await self._send(self.RECEIPT)
        sale_id = await self._sell("S-1", [(self.pid, 2, 9000)])
        entry, _rest = await self._trail(sale_id)
        self.assertEqual([row["supplier"] for row in entry["rows"]], ["Ta'minotchi"])
        self.assertTrue("ta’minotchi <b>Ta'minotchi</b>" in await self._sale_page(sale_id))   # sahifa `unescape` qilingan

    # ------------------------------------------------------------------ 1C o'qiydi: qarzdorlik ro'yxati va hujjatlar

    async def _read(self, fn, user_type="ADMIN", company_id=1, **params):
        from apps.customer import supplier_routes as R
        from apps.user.models import User, UserType

        defaults = {R.supplier_balances: dict(state="all", search=None, updated_since=None),
                    R.supplier_documents: dict(supplier_external_id=None, kind=None, source=None, date_from=None,
                                               date_to=None, updated_since=None, include_deleted=False)}[fn]
        user = R._reader(User(id=7, username="u", user_type=UserType(user_type), company_id=company_id))
        async with self.Session() as s:
            return await fn(session=s, user=user, **{**defaults, "skip": 0, "limit": 100, **params})

    async def test_1c_reads_the_list_of_supplier_debts(self):
        from fastapi import HTTPException

        from apps.company.models import Company
        from apps.customer import supplier_routes as R
        from apps.customer.models import Customer, CustomerBalance

        await self._send(self.RECEIPT)                                              # kirim: 70 000 qarz
        pay = {"external_id": "PAY-1", "supplier_external_id": "K-1", "amount": 20000}
        self.assertFalse((await self._call("SUPPLIER_PAYMENT", pay)).errors)
        async with self.Session() as s:
            s.add(Company(id=2, name="Boshqa"))
            await s.flush()
            s.add_all([Customer(name="Begona ta'minotchi", external_id="X-1", company_id=2, is_supplier=True, balance=D("5")),
                       Customer(name="Yopiq hisob", external_id="K-3", company_id=1, is_supplier=True)])
            await s.commit()

        rows = await self._read(R.supplier_balances)
        self.assertEqual([r.external_id for r in rows], ["K-1", "K-3"])              # mijoz va begona kompaniya yo'q
        self.assertEqual((rows[0].balance, [b.model_dump() for b in rows[0].balances], rows[1].balances),
                         (D("50000.00"), [{"currency": "UZS", "amount": D("50000.00"), "direction": "WE_OWE"}], []))
        self.assertEqual([r.external_id for r in await self._read(R.supplier_balances, state="debt")], ["K-1"])
        self.assertEqual(await self._read(R.supplier_balances, state="advance"), [])
        self.assertEqual([r.external_id for r in await self._read(R.supplier_balances, search="yopiq")], ["K-3"])

        # Ortiqcha to'landi (so'mda) va dollarda avans — ta'minotchi qarzdor
        self.assertFalse((await self._call("SUPPLIER_PAYMENT", {**pay, "external_id": "PAY-2", "amount": 80000})).errors)
        async with self.Session() as s:
            k3 = (await s.execute(select(Customer).where(Customer.external_id == "K-3"))).scalar_one()
            s.add(CustomerBalance(customer_id=k3.id, currency="USD", amount=D("12.5")))
            await s.commit()
        rows = {r.external_id: r for r in await self._read(R.supplier_balances, state="nonzero")}
        self.assertEqual([b.model_dump() for b in rows["K-1"].balances],
                         [{"currency": "UZS", "amount": D("-30000.00"), "direction": "OWES_US"}])
        self.assertEqual([(b.currency, b.direction) for b in rows["K-3"].balances], [("USD", "WE_OWE")])
        self.assertEqual([r.external_id for r in await self._read(R.supplier_balances, state="advance")], ["K-1"])
        self.assertEqual([r.external_id for r in await self._read(R.supplier_balances, state="debt")], ["K-3"])

        # Hujjatlar: yig'indi = balans; bekor qilingani standartda ko'rinmaydi
        docs = await self._read(R.supplier_documents)
        self.assertEqual([(d.kind, d.document_id, d.amount, d.source, d.deleted) for d in docs],
                         [("RECEIPT", "D-1", D("70000.00"), "1C", False), ("PAYMENT", "PAY-1", D("-20000.00"), "1C", False),
                          ("PAYMENT", "PAY-2", D("-80000.00"), "1C", False)])
        self.assertEqual((docs[0].supplier_external_id, docs[0].total_amount), ("K-1", D("70000.00")))
        self.assertEqual(sum(d.amount for d in docs), await self._balance())
        self.assertEqual([d.document_id for d in await self._read(R.supplier_documents, kind="payment")], ["PAY-1", "PAY-2"])
        self.assertEqual(await self._read(R.supplier_documents, supplier_external_id="K-3"), [])
        await self._call("SUPPLIER_PAYMENT", {"external_id": "PAY-2"}, how="delete")
        self.assertEqual([d.document_id for d in await self._read(R.supplier_documents)], ["D-1", "PAY-1"])
        gone = (await self._read(R.supplier_documents, include_deleted=True))[-1]
        self.assertEqual((gone.document_id, gone.deleted, gone.amount), ("PAY-2", True, D("0.00")))

        # Kim o'qiydi: 1C kaliti (ADMIN), sinov kaliti (INTEGRATOR); kassirga yopiq; boshqa kompaniya — o'ziniki
        self.assertEqual(len(await self._read(R.supplier_balances, user_type="INTEGRATOR")), 2)
        self.assertEqual([r.external_id for r in await self._read(R.supplier_balances, company_id=2)], ["X-1"])
        self.assertEqual(await self._read(R.supplier_documents, company_id=2), [])
        with self.assertRaises(HTTPException) as denied:
            await self._read(R.supplier_balances, user_type="CASHIER")
        self.assertEqual(denied.exception.status_code, 403)
        for bad in (dict(fn=R.supplier_balances, state="x"), dict(fn=R.supplier_documents, kind="x")):
            with self.assertRaises(HTTPException) as wrong:
                await self._read(bad.pop("fn"), **bad)
            self.assertEqual(wrong.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
