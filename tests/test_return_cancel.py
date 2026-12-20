"""Qaytarishni bekor qilish (storno) — adashib qaytarilgan chek (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_return_cancel.py' -v

Ssenariylar:
  - kassa/admin: qaytarish CANCELLED, tovar ombordan qayta chiqadi (RETURN_CANCEL, aynan kirgani), qarzdan
    ayirilgan qism yana qarz (CORRECTION, manfiy, shu sotuvga), pul qatorlari CANCELLED va `reclaimed_payments`
    da, sotuv holati COMPLETED ga qaytadi, 1C navbatida RETURN/CANCEL; qayta chaqirish — `already_cancelled`;
  - bekor qilingan qaytarish hisobga kirmaydi: o'sha tovarni yana qaytarish mumkin, sotuvni storno qilish mumkin;
  - fiskal cheki chiqarilgan (DONE) qaytarish bekor qilinmaydi, hech narsa o'zgarmaydi;
  - 1C: `RETURN_CANCEL` (PATCH/POST /from-1c) — external_id bo'yicha, cancelled_by «1C», navbatga qaytmaydi,
    topilmagan — errors[], natija `returns[]`;
  - ReturnResponse `status`/`cancelled_*` maydonlarini oladi.
"""
import json
import unittest
from decimal import Decimal

from tests import test_returns_debt as M


class ReturnCancelTests(M.ReturnDebtTests):
    async def seed(self, **kw):
        """Ota seed + ombor (qoldiq 10) — qaytarish omborga kirim qiladi, bekor qilish chiqaradi."""
        await super().seed(**kw)
        from apps.warehouse.models import Stock, Warehouse

        async with self.Session() as s:
            wh = Warehouse(name="Asosiy")
            s.add(wh)
            await s.flush()
            s.add(Stock(product_id=self.product_id, warehouse_id=wh.id, quantity=Decimal("10")))
            await s.commit()
            self.warehouse_id = wh.id
        await self.execute("UPDATE sales SET warehouse_id = :w WHERE id = :s", w=self.warehouse_id, s=self.sale_id)

    async def stock(self) -> Decimal:
        return (await self.one("SELECT quantity FROM stocks WHERE product_id = :p AND warehouse_id = :w",
                               p=self.product_id, w=self.warehouse_id))[0]

    async def do_cancel(self, external_id="R-1", **kw):
        from apps.sale.models import SaleReturn
        from apps.sale.services import cancel_return
        from sqlalchemy import select

        async with self.Session() as s:
            ret = (await s.execute(select(SaleReturn).where(SaleReturn.external_id == external_id))).scalar_one()
            snap = await cancel_return(s, ret, cancelled_by=kw.pop("cancelled_by", "admin"), company_id=None, **kw)
            await s.commit()
            return snap

    async def test_cancel_reverses_stock_debt_payments_and_sale_status(self):
        await self.schema()
        await self.seed(balance=Decimal("-25000"))
        # 25 000 qarzdan, 15 000 pul — tovar 2 dona omborga kirdi
        await self.do_return(self.payload(debt_amount=25000, payments=[
            {"payment_type": "DEBT", "amount": 25000}, {"payment_type": "CASH", "amount": 15000}]))
        self.assertEqual(await self.stock(), Decimal("12"))
        self.assertEqual(await self.balance(), Decimal("0"))
        self.assertEqual((await self.one("SELECT status FROM sales WHERE id = :s", s=self.sale_id))[0], "PARTIAL_RETURN")

        snap = await self.do_cancel(reason="Kassir adashgan")
        self.assertFalse(snap["already_cancelled"])
        self.assertEqual((snap["status"], snap["sale_status"].value, snap["cancelled_by"], snap["cancel_reason"]),
                         ("CANCELLED", "COMPLETED", "admin", "Kassir adashgan"))
        self.assertEqual([(r["product_id"], r["quantity"], r["new_quantity"]) for r in snap["removed_stocks"]],
                         [(self.product_id, Decimal("2"), Decimal("10"))])
        self.assertEqual([(p["payment_type"].value, p["amount"]) for p in snap["reclaimed_payments"]], [("CASH", Decimal("15000"))])
        self.assertEqual(snap["customer_debt_restored"], Decimal("25000"))

        # Ombor: RETURN_CANCEL −2, qoldiq avvalgidek 10
        self.assertEqual(await self.stock(), Decimal("10"))
        mv = await self.rows("SELECT movement_type, quantity, document_type, document_id FROM stock_movements "
                             "WHERE product_id = :p ORDER BY id", p=self.product_id)
        self.assertEqual([tuple(r) for r in mv], [("RETURN", Decimal("2"), "RETURN", "R-1"),
                                                  ("RETURN_CANCEL", Decimal("-2"), "RETURN_CANCEL", "R-1")])
        # Mijoz: qarz yana 25 000; jurnalda manfiy CORRECTION — shu sotuvga
        self.assertEqual(await self.balance(), Decimal("-25000"))
        tx = await self.rows("SELECT transaction_type, amount, sale_id FROM customer_transactions ORDER BY id")
        self.assertEqual([tuple(r) for r in tx], [("SALE", Decimal("100000"), self.sale_id),
                                                  ("RETURN", Decimal("25000"), self.sale_id),
                                                  ("CORRECTION", Decimal("-25000"), self.sale_id)])
        # Qaytarish yozuvi saqlangan, holati CANCELLED; to'lov qatorlari CANCELLED
        row = await self.one("SELECT status, cancelled_by, cancel_reason, cancelled_at IS NOT NULL FROM sale_returns WHERE external_id = 'R-1'")
        self.assertEqual(tuple(row), ("CANCELLED", "admin", "Kassir adashgan", True))
        self.assertEqual({r[0] for r in await self.rows("SELECT status FROM return_payments")}, {"CANCELLED"})
        self.assertEqual((await self.one("SELECT status FROM sales WHERE id = :s", s=self.sale_id))[0], "COMPLETED")
        # 1C navbati: RETURN/CANCEL
        q = await self.rows("SELECT entity_type, operation, payload FROM sync_queue ORDER BY id")
        self.assertEqual([(r[0], r[1]) for r in q], [("RETURN", "CREATE"), ("RETURN", "CANCEL")])
        payload = json.loads(q[1][2])
        self.assertEqual((payload["external_id"], payload["sale_external_id"], payload["status"], payload["reason"]),
                         ("R-1", "S-1", "CANCELLED", "Kassir adashgan"))
        self.assertEqual((Decimal(payload["debt_amount"]), Decimal(payload["paid_amount"])), (Decimal("25000"), Decimal("15000")))
        self.assertEqual([p["payment_type"] for p in payload["payments"]], ["DEBT", "CASH"])

        # Takror — idempotent, hech narsa o'zgarmaydi
        again = await self.do_cancel()
        self.assertTrue(again["already_cancelled"])
        self.assertEqual(await self.stock(), Decimal("10"))
        self.assertEqual(await self.balance(), Decimal("-25000"))
        self.assertEqual((await self.one("SELECT count(*) FROM sync_queue"))[0], 2)

        # Bekor qilingan qaytarish hisobga kirmaydi: o'sha 2 donani yana qaytarish mumkin…
        from apps.sale.services import returned_by_product
        async with self.Session() as s:
            self.assertEqual(await returned_by_product(s, self.sale_id), {})
        ret2 = await self.do_return(self.payload(external_id="R-2", debt_amount=0, payments=[{"payment_type": "CASH", "amount": 40000}]))
        self.assertEqual(ret2.status, "COMPLETED")
        self.assertEqual(await self.stock(), Decimal("12"))
        # …va yana 3 dona (jami 5 — sotilgani) — 6-si rad etiladi
        ok = self.payload(external_id="R-3", total=60000)
        ok.items[0].quantity = Decimal("3"); ok.items[0].amount = Decimal("60000")
        await self.do_return(ok)
        self.assertEqual((await self.one("SELECT status FROM sales WHERE id = :s", s=self.sale_id))[0], "RETURNED")
        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as ctx:
            await self.do_return(self.payload(external_id="R-4", total=20000))
        self.assertIn("sotilganidan ko'p", str(ctx.exception.detail))

    async def test_after_cancel_sale_itself_can_be_voided(self):
        from apps.sale.models import Sale
        from apps.sale.services import SaleCancelError, cancel_sale
        from sqlalchemy import select

        await self.schema()
        await self.seed()
        await self.do_return(self.payload(payments=[{"payment_type": "CASH", "amount": 40000}]))
        async with self.Session() as s:
            sale = (await s.execute(select(Sale).where(Sale.id == self.sale_id))).scalar_one()
            with self.assertRaises(SaleCancelError):
                await cancel_sale(s, sale, cancelled_by="admin")
            await s.rollback()
        await self.do_cancel()
        async with self.Session() as s:
            sale = (await s.execute(select(Sale).where(Sale.id == self.sale_id))).scalar_one()
            snap = await cancel_sale(s, sale, cancelled_by="admin")
            await s.commit()
        self.assertEqual(snap["status"].value, "CANCELLED")
        self.assertEqual(await self.stock(), Decimal("15"))           # 10 + 5 (sotuv storno)
        self.assertEqual(await self.balance(), Decimal("0"))          # 100 000 qarz yopildi

    async def test_fiscalized_return_is_not_cancellable(self):
        from apps.sale.services import ReturnCancelError

        await self.schema()
        await self.seed()
        await self.do_return(self.payload(payments=[{"payment_type": "CASH", "amount": 40000}]))
        await self.execute("UPDATE sale_returns SET fiscal_status = 'DONE' WHERE external_id = 'R-1'")
        with self.assertRaises(ReturnCancelError) as ctx:
            await self.do_cancel()
        self.assertIn("fiskal", str(ctx.exception))
        row = await self.one("SELECT status, cancelled_at FROM sale_returns WHERE external_id = 'R-1'")
        self.assertEqual(tuple(row), ("COMPLETED", None))
        self.assertEqual(await self.stock(), Decimal("12"))
        self.assertEqual(await self.balance(), Decimal("-60000"))
        self.assertEqual((await self.one("SELECT count(*) FROM sync_queue WHERE operation = 'CANCEL'"))[0], 0)

    async def test_1c_return_cancel_entity(self):
        from apps.sale.schemas import ReturnResponse
        from apps.sale.services import _return_query
        from apps.sync.services import apply_from_1c

        await self.schema()
        await self.seed()
        await self.do_return(self.payload(debt_amount=40000))
        self.assertEqual(await self.balance(), Decimal("-60000"))
        async with self.Session() as s:
            result = await apply_from_1c(s, "RETURN_CANCEL", [
                {"external_id": "R-1", "reason": "1C storno", "onec_document_id": "СТВ-7"},
                {"external_id": "R-NOPE"},
                {"return_id": "abc"},
            ])
            await s.commit()
        self.assertEqual((result.updated, len(result.returns)), (1, 1))
        self.assertEqual(len(result.errors), 2)
        self.assertTrue(any("R-NOPE" in e and "topilmadi" in e for e in result.errors))
        snap = result.returns[0]
        self.assertEqual((snap["status"], snap["cancelled_by"], snap["onec_document_id"], snap["customer_debt_restored"]),
                         ("CANCELLED", "1C", "СТВ-7", Decimal("40000")))
        self.assertEqual(await self.balance(), Decimal("-100000"))
        self.assertEqual(await self.stock(), Decimal("10"))
        # 1C o'zi bekor qildi — navbatga CANCEL tushmaydi
        self.assertEqual([r[0] for r in await self.rows("SELECT operation FROM sync_queue ORDER BY id")], ["CREATE"])
        # Takror — xatosiz, updated 0
        async with self.Session() as s:
            again = await apply_from_1c(s, "RETURN_CANCEL", [{"external_id": "R-1"}])
            await s.commit()
        self.assertEqual((again.updated, again.errors, again.returns[0]["already_cancelled"]), (0, [], True))
        # ReturnResponse holatni oladi (pull rejimi: 1C GET bilan ham ko'radi)
        async with self.Session() as s:
            ret = (await s.execute(_return_query())).scalar_one()
            body = ReturnResponse.model_validate(ret, from_attributes=True).model_dump()
        self.assertEqual((body["status"], body["cancelled_by"], body["cancel_reason"], body["onec_document_id"]),
                         ("CANCELLED", "1C", "1C storno", "СТВ-7"))
        self.assertIsNotNone(body["cancelled_at"])


# Ota sinf testlari o'z faylida yuradi — bu yerda takror ishlamasin
for _name in [n for n in dir(M.ReturnDebtTests) if n.startswith("test_")]:
    setattr(ReturnCancelTests, _name, None)


if __name__ == "__main__":
    unittest.main()
