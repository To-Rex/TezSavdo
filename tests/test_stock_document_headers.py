"""Yangi 1C STOCK rejimi: hujjat sarlavhasi `items`dan tashqarida + qatorning o'z summasi.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \\
        uv run python -m unittest tests.test_stock_document_headers -v

Eski usul (sarlavha har qatorda bir xil takrorlanadi) 100% saqlanadi. Yangi usul:
  * `document` (bitta) yoki `documents` (ro'yxat) — `document_id`, `supplier_external_id`, `total_amount` (hujjat
    umumiy summasi), `comment`, `document_date`, `currency`;
  * shu `document_id` bilan kelgan qatorda `amount` (yoki `line_total` / `total_amount`) — QATORNING O'Z SUMMASI;
  * qarz hujjat umumiy summasidan yoziladi; nazorat summasi qatorlar yig'indisi bilan solishtiriladi.
"""
import unittest
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select

from tests import test_stock_lot_1c as H

D = Decimal


class StockDocumentHeaderSchemaTests(unittest.TestCase):
    def test_request_combines_document_and_documents(self):
        from apps.sync.schemas import From1CRequest

        one = {"document_id": "D-1", "total_amount": 100}
        two = {"document_id": "D-2", "total_amount": 200}
        self.assertEqual(From1CRequest(entity_type="STOCK", items=[{}], document=one).document_headers(), [one])
        self.assertEqual(From1CRequest(entity_type="STOCK", items=[{}], documents=[one, two]).document_headers(),
                         [one, two])
        req = From1CRequest(entity_type="STOCK", items=[{}], document=one, documents=[two])
        self.assertEqual(req.document_headers(), [one, two])
        self.assertEqual(From1CRequest(entity_type="STOCK", items=[{}]).document_headers(), [])

    def test_line_total_aliases_and_precedence(self):
        from apps.sync.services import _line_total

        self.assertEqual(_line_total({"amount": "70000"}), (D("70000"), None))
        self.assertEqual(_line_total({"line_total": 1, "amount": 2, "total_amount": 3})[0], D("1"))
        self.assertEqual(_line_total({"amount": 2, "total_amount": 3})[0], D("2"))
        self.assertEqual(_line_total({"total_amount": 3})[0], D("3"))
        self.assertEqual(_line_total({"total_amount": ""}), (None, None))
        value, problem = _line_total({"amount": "ko'p"})
        self.assertIsNone(value)
        self.assertIn("invalid line total_amount", problem)

    def test_new_errors_are_explained_in_uzbek(self):
        from apps.base.errors import explain_sync_error

        for raw, code, word in (
            ("stock: invalid line total_amount: 'ko\'p' — a number >= 0 is expected: {}",
             "INVALID_VALUE", "qator summasi"),
            ("stock: document header #1: document_id is required", "REQUIRED_FIELDS", "document_id"),
            ("stock: document header #1 must be an object", "INVALID_ITEM", "obyekt"),
            ("stock: document D-1 is declared more than once with different header values — nothing written: {}",
             "INVALID_VALUE", "ikki marta"),
            ("stock: document D-1 is not declared in documents[] — add its header to documents[] or use the old "
             "per-line header format (without documents[]): {}", "REQUIRED_FIELDS", "documents[]"),
        ):
            told = explain_sync_error(raw)
            self.assertEqual(told["code"], code, raw)
            self.assertIn(word, told["message"])


class StockDocumentHeaderTests(H.HybridStockTests):
    for _name in [n for n in dir(H.HybridStockTests) if n.startswith("test_")]:
        vars()[_name] = None
    del _name

    async def asyncSetUp(self):
        await super().asyncSetUp()
        from apps.customer.models import Customer
        from apps.product.models import Product

        async with self.Session() as s:
            s.add_all([Customer(name="Ta'minotchi", external_id="K-1", company_id=1, is_supplier=True),
                       Product(name="Kreatin", external_id="P-2", cost_price=D("3000"), is_active=True)])
            await s.commit()

    # ------------------------------------------------------------------ yordamchilar

    async def _qty(self, ext="P-1"):
        from apps.product.models import Product
        from apps.warehouse.models import Stock

        async with self.Session() as s:
            pid = (await s.execute(select(Product.id).where(Product.external_id == ext))).scalar_one()
            return D((await s.execute(select(Stock.quantity).where(
                Stock.product_id == pid, Stock.warehouse_id == self.wid))).scalar_one_or_none() or 0)

    async def _balance(self, code="K-1", currency="UZS"):
        from apps.customer.models import Customer
        from apps.customer.services import customer_balance_in

        async with self.Session() as s:
            customer = (await s.execute(select(Customer).where(Customer.external_id == code))).scalar_one()
            return await customer_balance_in(s, customer, currency)

    async def _doc(self, document_id, kind="RECEIPT"):
        from apps.customer.models import SupplierDocument

        async with self.Session() as s:
            return (await s.execute(select(SupplierDocument).where(
                SupplierDocument.kind == kind, SupplierDocument.document_id == document_id))).scalar_one_or_none()

    async def _post(self, *items, documents=None):
        from apps.sync import services

        async with self.Session() as s:
            result = await services.apply_from_1c(s, "STOCK", list(items), default_company_id=1, documents=documents)
            await s.commit()
        return result

    async def _patch(self, *items, documents=None):
        from apps.sync import services

        async with self.Session() as s:
            result = await services.correct_stocks(s, list(items), default_company_id=1, documents=documents)
            await s.commit()
        return result

    async def _return(self, *items, documents=None):
        from apps.sync import services

        async with self.Session() as s:
            result = await services.upsert_supplier_returns(s, list(items), default_company_id=1, documents=documents)
            await s.commit()
        return result

    def _line(self, product="P-1", **extra):
        return {"product_external_id": product, "warehouse_external_id": "W-1", **extra}

    # ------------------------------------------------------------------ asosiy yangi rejim

    async def test_document_header_outside_items_and_a_per_line_total(self):
        doc = {"document_id": "D-1", "supplier_external_id": "K-1", "total_amount": "85000",
               "comment": "Dekabr yuki", "document_date": "2026-12-15"}
        result = await self._post(
            self._line(document_id="D-1", quantity=10, cost_price=7000, total_amount=70000),
            self._line("P-2", document_id="D-1", quantity=5, cost_price=3000, line_total=15000),
            documents=[doc],
        )
        self.assertFalse(result.errors or result.warnings, (result.errors, result.warnings))
        self.assertEqual((await self._qty("P-1"), await self._qty("P-2")), (D("10"), D("5")))
        self.assertEqual(await self._balance(), D("85000"))
        row = await self._doc("D-1")
        self.assertEqual((row.amount, row.total_amount, row.comment, row.document_date),
                         (D("85000.00"), D("85000.00"), "Dekabr yuki", datetime(2026, 12, 15)))
        await self._assert_balanced()

    async def test_multiple_documents_and_different_line_totals_in_one_request(self):
        documents = [
            {"document_id": "D-1", "supplier_external_id": "K-1", "total_amount": 70000, "comment": "Birinchi"},
            {"document_id": "D-2", "supplier_external_id": "K-1", "total_amount": 30000, "comment": "Ikkinchi"},
        ]
        result = await self._post(
            self._line(document_id="D-1", quantity=10, cost_price=7000, total_amount=70000),
            self._line("P-2", document_id="D-2", quantity=10, cost_price=3000, total_amount=30000),
            documents=documents,
        )
        self.assertFalse(result.errors or result.warnings, (result.errors, result.warnings))
        self.assertEqual(await self._balance(), D("100000"))
        self.assertEqual(((await self._doc("D-1")).amount, (await self._doc("D-2")).amount),
                         (D("70000.00"), D("30000.00")))
        self.assertEqual((await self._qty("P-1"), await self._qty("P-2")), (D("10"), D("10")))
        await self._assert_balanced()

    async def test_document_total_and_line_total_are_checked_with_warnings_not_rejected(self):
        result = await self._post(
            self._line(document_id="D-1", quantity=10, cost_price=7000, total_amount=70000),
            self._line("P-2", document_id="D-1", quantity=5, cost_price=3000, total_amount=15000),
            documents=[{"document_id": "D-1", "supplier_external_id": "K-1", "total_amount": 86000}],
        )
        self.assertFalse(result.errors, result.errors)
        self.assertTrue(any("differs from its lines" in w and "declared line totals" in w for w in result.warnings),
                        result.warnings)
        self.assertEqual(await self._balance(), D("86000"))                      # qarz — hujjat umumiy summasi
        result = await self._post(
            self._line(document_id="D-2", quantity=1, cost_price=7000, total_amount=6000),
            documents=[{"document_id": "D-2", "supplier_external_id": "K-1", "total_amount": 6000}],
        )
        self.assertFalse(result.errors, result.errors)
        self.assertTrue(any("line " in w and "differs from quantity × cost_price" in w for w in result.warnings),
                        result.warnings)
        self.assertEqual(await self._balance(), D("92000"))
        await self._assert_balanced()

    async def test_items_amount_alias_is_a_per_line_total(self):
        result = await self._post(
            self._line(document_id="D-1", quantity=10, cost_price=7000, amount=70000),
            self._line("P-2", document_id="D-1", quantity=5, cost_price=3000, amount=15000),
            documents=[{"document_id": "D-1", "supplier_external_id": "K-1", "total_amount": 85000}],
        )
        self.assertFalse(result.errors or result.warnings, (result.errors, result.warnings))
        self.assertEqual((await self._qty(), await self._balance()), (D("10"), D("85000")))
        # amount ustun: bir xil qatorda total_amount ham bo'lsa, amount olinadi
        result = await self._post(
            self._line(document_id="D-2", quantity=2, cost_price=5000, amount=10000, total_amount=99999),
            documents=[{"document_id": "D-2", "supplier_external_id": "K-1", "total_amount": 10000}],
        )
        self.assertFalse(result.errors or result.warnings, (result.errors, result.warnings))
        self.assertEqual(await self._balance(), D("95000"))

    async def test_amount_mismatch_warns_and_bad_amount_rejects_the_line(self):
        result = await self._post(
            self._line(document_id="D-1", quantity=10, cost_price=7000, amount=71000),
            documents=[{"document_id": "D-1", "supplier_external_id": "K-1", "total_amount": 71000}],
        )
        self.assertFalse(result.errors, result.errors)
        self.assertTrue(any("line " in w and "differs from quantity × cost_price" in w for w in result.warnings),
                        result.warnings)
        self.assertEqual(await self._balance(), D("71000"))
        bad = await self._post(
            self._line("P-2", document_id="D-2", quantity=1, cost_price=3000, amount="ko'p"),
            documents=[{"document_id": "D-2", "supplier_external_id": "K-1", "total_amount": 3000}],
        )
        self.assertEqual(len(bad.errors), 1, bad.errors)
        self.assertIn("invalid line total_amount", bad.errors[0])
        self.assertEqual((await self._qty("P-2"), await self._balance()), (D("0"), D("71000")))

    async def test_supplier_return_accepts_amount_and_checks_its_total(self):
        result = await self._return(
            self._line("P-2", document_id="R-1", quantity=5, amount=15000),
            documents=[{"document_id": "R-1", "supplier_external_id": "K-1", "total_amount": 15000}],
        )
        self.assertFalse(result.errors or result.warnings, (result.errors, result.warnings))
        self.assertEqual((await self._qty("P-2"), await self._balance()), (D("-5"), D("-15000")))
        result = await self._return(
            self._line("P-2", document_id="R-2", quantity=5, amount=10000),
            documents=[{"document_id": "R-2", "supplier_external_id": "K-1", "total_amount": 15000}],
        )
        self.assertFalse(result.errors, result.errors)
        self.assertTrue(any("supplier_return: document R-2" in w and "declared line totals = 10000" in w
                            for w in result.warnings), result.warnings)
        self.assertEqual(await self._balance(), D("-30000"))                      # qarz hujjat summasi bo'yicha
        bad = await self._return(
            self._line("P-2", document_id="R-3", quantity=1, amount=-5),
            documents=[{"document_id": "R-3", "supplier_external_id": "K-1", "total_amount": 100}],
        )
        self.assertEqual(len(bad.errors), 1, bad.errors)
        self.assertIn("invalid line total_amount", bad.errors[0])
        self.assertEqual((await self._qty("P-2"), await self._balance()), (D("-10"), D("-30000")))

    async def test_patch_supplier_return_accepts_amount(self):
        from apps.sync import services

        result = await self._return(
            self._line("P-2", document_id="R-1", quantity=5, amount=10000),
            documents=[{"document_id": "R-1", "supplier_external_id": "K-1", "total_amount": 10000}],
        )
        self.assertFalse(result.errors or result.warnings, (result.errors, result.warnings))
        async with self.Session() as s:
            result = await services.correct_supplier_returns(
                s,
                [self._line("P-2", document_id="R-1", quantity=3, amount=6000)],
                default_company_id=1,
                documents=[{"document_id": "R-1", "supplier_external_id": "K-1", "total_amount": 6000}],
            )
            await s.commit()
        self.assertFalse(result.errors or result.warnings, (result.errors, result.warnings))
        self.assertEqual((await self._qty("P-2"), await self._balance()), (D("-3"), D("-6000")))

    async def test_invalid_line_total_rejects_the_line(self):
        for bad in ("ko'p", -100):
            result = await self._post(
                self._line(document_id="D-1", quantity=10, cost_price=7000, total_amount=bad),
                documents=[{"document_id": "D-1", "supplier_external_id": "K-1", "total_amount": 70000}],
            )
            self.assertEqual(len(result.errors), 1, result.errors)
            self.assertIn("invalid line total_amount", result.errors[0])
            self.assertEqual((await self._qty("P-1"), await self._balance(), await self._doc("D-1")),
                             (D("0"), D("0"), None))

    async def test_item_without_legacy_header_must_still_have_its_document_declared(self):
        result = await self._post(
            self._line(document_id="D-1", quantity=10, cost_price=7000),
            documents=[{"document_id": "D-OTHER", "supplier_external_id": "K-1", "total_amount": 70000}],
        )
        self.assertEqual(len(result.errors), 1, result.errors)
        self.assertIn("document D-1 is not declared in documents", result.errors[0])
        self.assertEqual((await self._qty("P-1"), await self._balance()), (D("0"), D("0")))

    async def test_top_level_header_wins_over_item_level_legacy_fields(self):
        result = await self._post(
            self._line(document_id="D-1", quantity=10, cost_price=7000, supplier_external_id="K-404",
                       total_amount=70000, comment="eski izoh"),
            documents=[{"document_id": "D-1", "supplier_external_id": "K-1", "total_amount": 70000,
                        "comment": "yangi izoh"}],
        )
        self.assertFalse(result.errors, result.errors)
        self.assertEqual(await self._balance(), D("70000"))
        row = await self._doc("D-1")
        self.assertEqual((row.amount, row.comment), (D("70000.00"), "yangi izoh"))

    async def test_unreferenced_header_warns_and_malformed_one_is_reported(self):
        result = await self._post(
            self._line("P-2", quantity=1, cost_price=3000),      # surat — hujjatsiz
            documents=[{"document_id": "D-9", "supplier_external_id": "K-1", "total_amount": 1}],
        )
        self.assertFalse(result.errors, result.errors)
        self.assertTrue(any("D-9" in w and "has no lines" in w for w in result.warnings), result.warnings)
        self.assertEqual((await self._qty("P-2"), await self._balance()), (D("1"), D("0")))
        bad = await self._post(
            self._line(document_id="D-8", quantity=2, cost_price=3000),
            documents=[{"document_id": "D-8", "total_amount": -5}],
        )
        self.assertTrue(any("invalid total_amount" in e for e in bad.errors), bad.errors)
        self.assertEqual(await self._qty("P-2"), D("1"))

    async def test_bad_header_or_unknown_supplier_rejects_the_whole_document(self):
        result = await self._post(
            self._line(document_id="D-1", quantity=10, cost_price=7000, total_amount=70000),
            documents=[{"document_id": "D-1", "supplier_external_id": "K-404", "total_amount": 70000}],
        )
        self.assertEqual(len(result.errors), 1, result.errors)
        self.assertIn("supplier K-404 not found", result.errors[0])
        self.assertEqual((await self._qty("P-1"), await self._balance()), (D("0"), D("0")))

        result = await self._post(self._line(document_id="D-2", quantity=3, cost_price=7000, total_amount=21000),
                                  documents=[{"total_amount": 21000}])
        self.assertTrue(result.errors, result.errors)
        self.assertTrue(any("document_id is required" in e for e in result.errors), result.errors)
        self.assertTrue(any("not declared in documents" in e for e in result.errors), result.errors)
        self.assertEqual(await self._qty("P-1"), D("0"))

        duplicate = [{"document_id": "D-3", "supplier_external_id": "K-1", "total_amount": 100},
                     {"document_id": "D-3", "supplier_external_id": "K-1", "total_amount": 200}]
        result = await self._post(self._line(document_id="D-3", quantity=1, cost_price=100, total_amount=100),
                                  documents=duplicate)
        self.assertEqual(len(result.errors), 1, result.errors)
        self.assertIn("declared more than once", result.errors[0])
        self.assertEqual(await self._balance(), D("0"))

    async def test_one_document_field_also_works_and_supplier_return_uses_it(self):
        from apps.sync import services

        doc = {"document_id": "D-1", "supplier_external_id": "K-1", "total_amount": 70000}
        async with self.Session() as s:
            result = await services.apply_from_1c(
                s, "STOCK", [self._line(document_id="D-1", quantity=10, cost_price=7000, total_amount=70000)],
                default_company_id=1, documents=[doc])
            await s.commit()
        self.assertFalse(result.errors or result.warnings, (result.errors, result.warnings))
        self.assertEqual(await self._balance(), D("70000"))
        result = await self._return(
            self._line("P-2", document_id="R-1", quantity=5),
            documents=[{"document_id": "R-1", "supplier_external_id": "K-1", "total_amount": 15000,
                        "comment": "Yaroqsiz"}],
        )
        self.assertFalse(result.errors or result.warnings, (result.errors, result.warnings))
        self.assertEqual((await self._balance(), await self._qty("P-2")), (D("55000"), D("-5")))
        self.assertEqual((await self._doc("R-1", "RETURN")).amount, D("-15000.00"))

    async def test_patch_accepts_a_new_style_document_header_and_line_total(self):
        doc = {"document_id": "D-1", "supplier_external_id": "K-1", "total_amount": 85000}
        result = await self._post(
            self._line(document_id="D-1", quantity=10, cost_price=7000, total_amount=70000),
            self._line("P-2", document_id="D-1", quantity=5, cost_price=3000, total_amount=15000),
            documents=[doc],
        )
        self.assertFalse(result.errors or result.warnings, (result.errors, result.warnings))
        # PATCH: sarlavha yangi summasi + bitta qatorning yangi summasi/tannarxi
        result = await self._patch(
            self._line(document_id="D-1", quantity=10, cost_price=7500, total_amount=75000),
            documents=[{"document_id": "D-1", "supplier_external_id": "K-1", "total_amount": 90000}],
        )
        self.assertFalse(result.errors or result.warnings, (result.errors, result.warnings))
        self.assertEqual(await self._balance(), D("90000"))
        self.assertEqual(((await self._doc("D-1")).total_amount, await self._qty("P-1")), (D("90000.00"), D("10")))
        self.assertIn(D("7500.0000"), {cost for _doc, _left, cost, *_rest in await self._open()})
        await self._assert_balanced()

    async def test_mx_agent_knows_the_new_document_header_mode(self):
        import app as app_module
        from apps.ai_chat import knowledge
        from apps.retail_admin import api_docs_1c

        doc_info = api_docs_1c.BY_CODE["STOCK"]
        text = " ".join([doc_info.purpose, *(k.name + " " + k.desc for k in doc_info.keys),
                         *doc_info.notes, *(ex.title + " " + ex.note for ex in doc_info.examples)])
        self.assertIn("document / documents", text)
        self.assertIn("yangi rejim", text.lower())
        self.assertTrue(any("itemsdan tashqarida" in ex.title.lower() for ex in doc_info.examples))
        api_map = knowledge.api_map(app_module.app)
        self.assertIn("items`dan tashqarida", api_map)
        self.assertIn("line_total", api_map)
        self.assertIn("amount", api_map)
        self.assertIn("amount", text)

    async def test_http_route_accepts_documents_and_rejects_it_for_other_entities(self):
        from fastapi import HTTPException
        from starlette.requests import Request

        from apps.sync.routes import sync_from_1c
        from apps.sync.schemas import From1CRequest
        from apps.user.models import User, UserType

        req = Request({"type": "http", "http_version": "1.1", "method": "POST", "scheme": "https",
                       "server": ("market.test", 443), "client": ("127.0.0.1", 0), "root_path": "",
                       "path": "/api/v1/sync/from-1c", "raw_path": b"/api/v1/sync/from-1c", "query_string": b"",
                       "headers": [(b"host", b"market.test")]})
        user = User(id=7, username="onec", email="onec@test.uz", password="x",
                    user_type=UserType.ADMIN, company_id=1)
        data = From1CRequest(
            entity_type="STOCK",
            document={"document_id": "D-ROUTE", "supplier_external_id": "K-1", "total_amount": 70000},
            items=[self._line(document_id="D-ROUTE", quantity=10, cost_price=7000, total_amount=70000)],
        )
        async with self.Session() as s:
            resp = await sync_from_1c(data, req, session=s, current_user=user)
        self.assertFalse(resp.errors, resp.errors)
        self.assertEqual(await self._balance(), D("70000"))
        bad = From1CRequest(entity_type="PRODUCT", documents=[{"document_id": "X", "total_amount": 1}],
                            items=[{"external_id": "P-X", "name": "X"}])
        async with self.Session() as s:
            with self.assertRaises(HTTPException) as ctx:
                await sync_from_1c(bad, req, session=s, current_user=user)
        self.assertEqual(ctx.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
