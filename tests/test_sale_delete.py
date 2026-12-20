"""Sotuvni o'chirish — stornodan ALOHIDA amal (egasining talabi 2026-12-08), real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \\
        uv run python -m unittest tests.test_sale_delete -v

Qo'riqlanadigan qoidalar (`apps/sale/services.delete_sale`):

  * o'chirish = storno + «O'chirilgan» belgisi: tovar omborga qaytadi, to'lov va mijoz qarzi qaytariladi, sotuv bazada
    TO'LIQ qoladi (`deleted_at` bo'sh — ro'yxatda ko'rinadi), holati `CANCELLED` (kassa / 1C kontrakti), `removed_*`
    to'ladi; tarixda «O'chirildi» deb yoziladi;
  * allaqachon bekor qilingan sotuv ham o'chiriladi — ombor va pul ikkinchi marta QAYTMAYDI, storno yozuvi o'z holicha;
  * qaytarish hujjati bor sotuv panel / API dan o'chirilmaydi; 1C dan (`SALE_DELETE`, `DELETE` + `SALE`) — faol
    qaytarishlar shu amalning o'zida bekor qilinadi (`cancelled_returns`), yo hammasi yo hech narsa; fiskal
    cheki chiqqan qaytarish — rad; qayta chaqirish — `already_deleted`;
  * 1C ga `CANCEL`, keyin `DELETE`; 1C o'zi o'chirsa (`SALE_DELETE`) navbatga qaytmaydi;
  * `DELETE /sync/from-1c` + `entity_type: "SALE"` — `POST` + `SALE_DELETE` ning o'zi (o'sha javob);
  * faqat ADMIN / SUPERADMIN (API va panel); panelda sabab majburiy;
  * panel: «O‘CHIRILGAN» nishoni, alohida filtr (bekor qilinganlarga aralashmaydi), kartada forma.
  * bekor qilish (storno) o'zi avvalgidek ishlaydi.
"""
import json
import unittest
from decimal import Decimal
from html import unescape
from urllib.parse import unquote

from fastapi import HTTPException
from sqlalchemy import select, text

from tests import test_debt_due as B

D = Decimal


class SaleDeleteTests(B.DebtDueTests):
    async def seed(self):
        await super().seed()
        from apps.warehouse.models import Stock, Warehouse

        async with self.Session() as s:
            wh = Warehouse(name="Asosiy")
            s.add(wh)
            await s.flush()
            s.add(Stock(product_id=self.product_id, warehouse_id=wh.id, quantity=D("10")))
            await s.commit()
            self.wh = wh.id

    # ---- yordamchilar ----
    async def rows(self, sql, **kw):
        async with self.Session() as s:
            return [tuple(r) for r in (await s.execute(text(sql), kw)).all()]

    async def one(self, sql, **kw):
        return (await self.rows(sql, **kw))[0]

    async def stock(self) -> Decimal:
        return (await self.one("SELECT quantity FROM stocks WHERE product_id = :p", p=self.product_id))[0]

    async def debt(self) -> Decimal:
        return (await self.one("SELECT balance FROM customers WHERE id = :c", c=self.ali))[0]

    async def queue(self, ext="S-1"):
        return await self.rows("SELECT operation, payload FROM sync_queue WHERE entity_type = 'SALE' "
                               "AND external_id = :e ORDER BY id", e=ext)

    async def sell(self, ext="S-1", total=100000, paid=40000):
        """1 × 100 000: 40 000 naqd, 60 000 qarzga (Ali) — ombordan 1 dona chiqadi (10 → 9)."""
        return (await self.create(self.sale_data(ext, total, paid, warehouse_id=self.wh))).id

    async def act(self, name, ext="S-1", **kw):
        from apps.sale import services
        from apps.sale.models import Sale

        async with self.Session() as s:
            sale = (await s.execute(select(Sale).where(Sale.external_id == ext))).scalar_one()
            snap = await getattr(services, name)(s, sale, company_id=self.company_id, **kw)
            await s.commit()
            return snap

    def req(self, path, query=""):
        from tests.test_signup_confirm import req as R
        return R(path, query)

    # ------------------------------------------------------------------ xizmat

    async def test_delete_voids_the_sale_and_keeps_everything(self):
        from apps.sale.schemas import SaleResponse
        from apps.sale.services import _sale_query

        await self.sell()
        self.assertEqual((await self.stock(), await self.debt()), (D("9"), D("-60000")))
        snap = await self.act("delete_sale", deleted_by="admin", reason="Sinov sotuvi")
        self.assertEqual((snap["already_deleted"], snap["already_cancelled"], snap["status"].value,
                          snap["removed_by"], snap["remove_reason"]), (False, False, "CANCELLED", "admin", "Sinov sotuvi"))
        self.assertIsNotNone(snap["removed_at"])
        self.assertEqual([(r["product_id"], r["quantity"], r["new_quantity"]) for r in snap["restored_stocks"]],
                         [(self.product_id, D("1"), D("10"))])
        self.assertEqual([(p["payment_type"].value, p["amount"]) for p in snap["reversed_payments"]], [("CASH", D("40000"))])
        self.assertEqual(snap["customer_debt_reversed"], D("60000"))
        # Ombor va qarz qaytdi
        self.assertEqual((await self.stock(), await self.debt()), (D("10"), D("0")))
        # Sotuv bazada TO'LIQ qolgan: yashirilmagan (`deleted_at` bo'sh), holati CANCELLED, kim / qachon / nega yozilgan
        row = await self.one("SELECT status, deleted_at, removed_at IS NOT NULL, removed_by, remove_reason, cancelled_by, "
                             "cancel_reason, cancelled_at = removed_at FROM sales WHERE external_id = 'S-1'")
        self.assertEqual(row, ("CANCELLED", None, True, "admin", "Sinov sotuvi", "admin", "O'chirildi: Sinov sotuvi", True))
        self.assertEqual(await self.one("SELECT count(*) FROM sale_items"), (1,))
        self.assertEqual(await self.rows("SELECT payment_type, status FROM payments ORDER BY id"),
                         [("CASH", "CANCELLED"), ("DEBT", "CANCELLED")])
        # Tarix: ombor harakati va mijoz jurnalida «O'chirildi»
        self.assertEqual(await self.rows("SELECT quantity, note FROM stock_movements WHERE movement_type = 'SALE_CANCEL'"),
                         [(D("1"), "O'chirildi: Sinov sotuvi")])
        note = (await self.one("SELECT note FROM customer_transactions WHERE transaction_type = 'CORRECTION'"))[0]
        self.assertIn("O'chirildi: Sinov sotuvi", note)
        # 1C ga: storno (mavjud hujjat — 1C omborni shundan tuzatadi), keyin o'chirish
        sent = await self.queue()
        self.assertEqual([op for op, _ in sent], ["CREATE", "CANCEL", "DELETE"])
        doc = json.loads(sent[2][1])
        self.assertEqual({k: doc[k] for k in ("external_id", "status", "removed", "removed_by", "reason", "branch_external_id")},
                         {"external_id": "S-1", "status": "CANCELLED", "removed": True, "removed_by": "admin",
                          "reason": "Sinov sotuvi", "branch_external_id": "F-01"})
        self.assertEqual(D(doc["total_amount"]), D("100000"))
        # Takror — hech narsa o'zgarmaydi
        again = await self.act("delete_sale", deleted_by="boshqa", reason="yana")
        self.assertEqual((again["already_deleted"], again["removed_by"], again["restored_stocks"]), (True, "admin", []))
        self.assertEqual((await self.stock(), await self.debt(), len(await self.queue())), (D("10"), D("0"), 3))
        # Javob (kassa / 1C o'qiydigan): holat avvalgidek CANCELLED, yonida o'chirish belgisi
        async with self.Session() as s:
            sale = (await s.execute(_sale_query())).scalar_one()
            body = SaleResponse.model_validate(sale, from_attributes=True).model_dump()
        self.assertEqual((body["status"].value, body["removed_by"], body["remove_reason"]), ("CANCELLED", "admin", "Sinov sotuvi"))
        self.assertIsNotNone(body["removed_at"])

    async def test_cancel_still_works_and_a_cancelled_sale_can_be_deleted_later(self):
        """Storno o'z holicha: bekor qilingan sotuv «O'chirilgan» EMAS. Keyin o'chirilsa ombor ikkinchi marta qaytmaydi."""
        await self.sell()
        cancel = await self.act("cancel_sale", cancelled_by="kassir", reason="xato urilgan")
        self.assertEqual((cancel["status"].value, cancel["already_cancelled"]), ("CANCELLED", False))
        self.assertNotIn("removed_at", cancel)
        self.assertEqual(await self.one("SELECT status, removed_at, removed_by FROM sales"), ("CANCELLED", None, None))
        self.assertEqual((await self.stock(), await self.debt()), (D("10"), D("0")))
        self.assertEqual([op for op, _ in await self.queue()], ["CREATE", "CANCEL"])

        snap = await self.act("delete_sale", deleted_by="admin", reason="tozalash")
        self.assertEqual((snap["already_deleted"], snap["already_cancelled"], snap["restored_stocks"], snap["reversed_payments"]),
                         (False, True, [], []))
        self.assertEqual((await self.stock(), await self.debt()), (D("10"), D("0")))            # ikkinchi marta qaytmadi
        self.assertEqual(await self.one("SELECT count(*) FROM stock_movements WHERE movement_type = 'SALE_CANCEL'"), (1,))
        # storno yozuvi o'z joyida, o'chirish alohida yozilgan
        self.assertEqual(await self.one("SELECT cancelled_by, cancel_reason, removed_by, remove_reason, removed_at > cancelled_at "
                                        "FROM sales"), ("kassir", "xato urilgan", "admin", "tozalash", True))
        self.assertEqual([op for op, _ in await self.queue()], ["CREATE", "CANCEL", "DELETE"])

    async def test_sale_with_a_return_is_not_deleted(self):
        from apps.sale.schemas import ReturnCreate
        from apps.sale.services import SaleDeleteError, cancel_return, create_return_idempotent
        from apps.sale.models import SaleReturn

        sale_id = await self.sell()
        async with self.Session() as s:
            await create_return_idempotent(s, ReturnCreate(external_id="R-1", sale_id=sale_id, total_amount=100000, items=[
                {"product_id": self.product_id, "quantity": 1, "price": 100000, "amount": 100000}], payments=[]),
                cashier_id=None, company_id=self.company_id)
            await s.commit()
        with self.assertRaises(SaleDeleteError) as ctx:
            await self.act("delete_sale", deleted_by="admin", reason="x")
        self.assertIn("qaytarish hujjati bor", str(ctx.exception))
        self.assertEqual(await self.one("SELECT status, removed_at FROM sales"), ("RETURNED", None))
        self.assertEqual([op for op, _ in await self.queue()], ["CREATE"])
        # qaytarish bekor qilingach — o'chirish mumkin
        async with self.Session() as s:
            ret = (await s.execute(select(SaleReturn))).scalar_one()
            await cancel_return(s, ret, cancelled_by="admin", company_id=self.company_id)
            await s.commit()
        snap = await self.act("delete_sale", deleted_by="admin", reason="x")
        self.assertEqual((snap["already_deleted"], snap["status"].value), (False, "CANCELLED"))

    # ------------------------------------------------------------------ 1C

    async def test_1c_sale_delete_entity(self):
        from apps.sync.schemas import From1CResponse
        from apps.sync.services import apply_from_1c

        await self.sell()
        await self.sell("S-2")
        async with self.Session() as s:
            result = await apply_from_1c(s, "SALE_DELETE", [
                {"external_id": "S-1", "branch_external_id": "F-01", "reason": "1C da o'chirildi",
                 "removed_at": "2026-12-01T10:00:00", "onec_document_id": "РТ-9"},
                {"external_id": "S-NOPE"},
                {"external_id": "S-2", "branch_external_id": "F-02"},          # begona filial — rad
                {"external_id": "S-2", "removed_at": "kecha"},
            ], default_company_id=self.company_id)
            await s.commit()
        self.assertEqual((result.updated, len(result.sales), len(result.errors)), (1, 1, 3))
        self.assertTrue(any("S-NOPE" in e and "topilmadi" in e for e in result.errors))
        self.assertTrue(any("removed_at noto'g'ri format" in e for e in result.errors))
        snap = result.sales[0]
        self.assertEqual((snap["status"].value, snap["removed_by"], snap["cancelled_by"], snap["remove_reason"],
                          snap["onec_document_id"], snap["removed_at"].isoformat()),
                         ("CANCELLED", "1C", "1C", "1C da o'chirildi", "РТ-9", "2026-12-01T10:00:00"))
        self.assertEqual(await self.stock(), D("9"))                              # S-1 qaytdi (10 − 2 + 1), S-2 tegilmadi
        self.assertEqual(await self.one("SELECT status, removed_at FROM sales WHERE external_id = 'S-2'"), ("COMPLETED", None))
        # 1C o'zi o'chirdi — navbatga na CANCEL, na DELETE tushadi
        self.assertEqual([op for op, _ in await self.queue()], ["CREATE"])
        # Javob shakli: o'chirishda `removed_*` bor; oddiy SALE_CANCEL javobiga ular QO'SHILMAGAN
        sent = From1CResponse(entity_type="SALE_DELETE", processed=1, created=0, updated=1, errors=[], sales=result.sales)
        self.assertEqual(sent.model_dump(mode="json")["sales"][0]["removed_by"], "1C")
        async with self.Session() as s:
            again = await apply_from_1c(s, "SALE_DELETE", [{"external_id": "S-1"}], default_company_id=self.company_id)
            cancel = await apply_from_1c(s, "SALE_CANCEL", [{"external_id": "S-2"}], default_company_id=self.company_id)
            await s.commit()
        self.assertEqual((again.updated, again.errors, again.sales[0]["already_deleted"]), (0, [], True))
        plain = From1CResponse(entity_type="SALE_CANCEL", processed=1, created=0, updated=1, errors=[], sales=cancel.sales)
        self.assertNotIn("removed_at", plain.model_dump(mode="json")["sales"][0])
        self.assertNotIn("already_deleted", plain.model_dump(mode="json")["sales"][0])

    async def test_1c_delete_method_with_entity_sale_is_the_same_action(self):
        """Egasining talabi: `DELETE /sync/from-1c` + `entity_type: "SALE"` — `POST` + `SALE_DELETE` ning o'zi."""
        from apps.sync.routes import delete_from_1c
        from apps.sync.schemas import From1CRequest

        await self.sell()
        await self.sell("S-2")
        path = "/api/v1/sync/from-1c"
        async with self.Session() as s:
            resp = await delete_from_1c(From1CRequest(entity_type="sale", items=[
                {"external_id": "S-1", "branch_external_id": "F-01", "reason": "1C o'chirdi"}, {"external_id": "S-NOPE"}]),
                self.req(path), session=s, current_user=self.adm)
        body = resp.model_dump(mode="json", exclude_none=True)
        self.assertEqual((body["entity_type"], body["processed"], body["updated"], len(body["errors"])), ("SALE", 2, 1, 1))
        self.assertIn("topilmadi", body["errors"][0])
        sale = body["sales"][0]
        self.assertEqual((sale["external_id"], sale["status"], sale["removed_by"], sale["remove_reason"], sale["already_deleted"],
                          sale["already_cancelled"]), ("S-1", "CANCELLED", "1C", "1C o'chirdi", False, False))
        self.assertEqual([(r["product_id"], D(r["quantity"]), D(r["new_quantity"])) for r in sale["restored_stocks"]],
                         [(self.product_id, D("1"), D("9"))])
        self.assertEqual(await self.one("SELECT status, removed_by, remove_reason FROM sales WHERE external_id = 'S-1'"),
                         ("CANCELLED", "1C", "1C o'chirdi"))
        self.assertEqual(await self.stock(), D("9"))
        self.assertEqual([op for op, _ in await self.queue()], ["CREATE"])       # 1C o'zi o'chirdi — qaytib bormaydi
        self.assertEqual((await self.one("SELECT message FROM sync_logs WHERE entity_type = 'SALE' ORDER BY id DESC LIMIT 1"))[0][:40],
                         "delete: processed=2, deleted=1, errors=1")
        # takror — zararsiz
        async with self.Session() as s:
            again = await delete_from_1c(From1CRequest(entity_type="SALE", items=[{"external_id": "S-1"}]),
                                         self.req(path), session=s, current_user=self.adm)
        self.assertEqual((again.updated, again.errors, again.sales[0].already_deleted), (0, [], True))
        # sinov rejimida rad (ta'sirini qaytarib bo'lmaydi); sotuvchi — 403; boshqa sotuv turlari DELETE da avvalgidek yo'q
        for request, user, entity, code, word in (
                (self.req(path, "dry_run=1"), self.adm, "SALE", 400, "sinov rejimida"),
                (self.req(path), self.salesman, "SALE", 403, "permissions"),
                (self.req(path), self.adm, "SALE_UPDATE", 400, "DELETE supports only")):
            async with self.Session() as s:
                with self.assertRaises(HTTPException) as ctx:
                    await delete_from_1c(From1CRequest(entity_type=entity, items=[{"external_id": "S-2"}]), request,
                                         session=s, current_user=user)
            self.assertEqual(ctx.exception.status_code, code)
            self.assertIn(word, str(ctx.exception.detail))
        self.assertEqual(await self.one("SELECT status, removed_at FROM sales WHERE external_id = 'S-2'"), ("COMPLETED", None))

    # ---- qaytarishi bor sotuv: 1C o'chiradi, qaytarishlar shu amalda bekor bo'ladi ----
    async def give_back(self, ext, sale_id, quantity=1, amount=100000, cash=0):
        from apps.sale.schemas import ReturnCreate
        from apps.sale.services import create_return_idempotent

        async with self.Session() as s:
            await create_return_idempotent(s, ReturnCreate(external_id=ext, sale_id=sale_id, total_amount=amount, items=[
                {"product_id": self.product_id, "quantity": quantity, "price": amount / quantity, "amount": amount}],
                payments=[{"payment_type": "CASH", "amount": cash, "cashbox_id": self.k1}] if cash else []),
                cashier_id=None, company_id=self.company_id)
            await s.commit()

    async def onec(self, entity, items):
        from apps.sync.services import apply_from_1c

        async with self.Session() as s:
            result = await apply_from_1c(s, entity, items, default_company_id=self.company_id)
            await s.commit()
            return result

    async def moves(self):
        return [(t, D(q)) for t, q in await self.rows("SELECT movement_type, quantity FROM stock_movements ORDER BY id")]

    async def test_1c_deletes_a_sale_with_a_return_and_cancels_the_return_itself(self):
        """Egasining talabi 2026-12-08: qaytarilgan sotuv ham 1C dan o'chiriladi — oxirida sotuv bo'lmagandek."""
        from apps.sale.routes import delete_sale_endpoint
        from apps.sync.schemas import From1CResponse

        sale_id = await self.sell()
        await self.give_back("R-1", sale_id, cash=100000)     # kassa butun summani yuboradi: 60 000 qarzdan, 40 000 naqd
        self.assertEqual((await self.stock(), await self.debt()), (D("10"), D("0")))
        self.assertEqual((await self.one("SELECT status FROM sales"))[0], "RETURNED")
        # panel / API va 1C ning oddiy stornosi (SALE_CANCEL) AVVALGIDEK rad etadi — faqat 1C o'chirishi o'tadi
        async with self.Session() as s:
            with self.assertRaises(HTTPException) as ctx:
                await delete_sale_endpoint(sale_id, None, session=s, current_user=self.adm)
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertIn("avval qaytarishni bekor qiling", str(ctx.exception.detail))
        plain = await self.onec("SALE_CANCEL", [{"external_id": "S-1"}])
        self.assertEqual((plain.updated, len(plain.errors)), (0, 1))
        self.assertEqual(await self.one("SELECT s.status, r.status FROM sales s JOIN sale_returns r ON r.sale_id = s.id"),
                         ("RETURNED", "COMPLETED"))

        result = await self.onec("SALE_DELETE", [{"external_id": "S-1", "reason": "Sinov"}])
        self.assertEqual((result.updated, result.errors), (1, []))
        snap = result.sales[0]
        self.assertEqual((snap["status"].value, snap["removed_by"], snap["already_deleted"], snap["already_cancelled"]),
                         ("CANCELLED", "1C", False, False))
        back = snap["cancelled_returns"]
        self.assertEqual([(r["external_id"], r["status"], r["sale_status"].value, r["cancelled_by"], r["cancel_reason"],
                           r["customer_debt_restored"]) for r in back],
                         [("R-1", "CANCELLED", "CANCELLED", "1C", "Sotuv o'chirildi: Sinov", D("60000"))])
        self.assertEqual([(m["quantity"], m["new_quantity"]) for m in back[0]["removed_stocks"]], [(D("1"), D("9"))])
        self.assertEqual([p["amount"] for p in back[0]["reclaimed_payments"]], [D("40000")])
        self.assertEqual([p["amount"] for p in snap["reversed_payments"]], [D("40000")])   # ikkalasi bir-birini yopadi
        # baza: hech narsa yo'qolmagan, ombor va qarz sotuvdan OLDINGI holatda
        self.assertEqual(await self.one(
            "SELECT s.status, s.removed_by, s.remove_reason, s.deleted_at, r.status, r.cancelled_by, r.cancel_reason, "
            "r.deleted_at FROM sales s JOIN sale_returns r ON r.sale_id = s.id"),
            ("CANCELLED", "1C", "Sinov", None, "CANCELLED", "1C", "Sotuv o'chirildi: Sinov", None))
        self.assertEqual((await self.stock(), await self.debt()), (D("10"), D("0")))
        self.assertEqual(await self.moves(), [("SALE", D("-1")), ("RETURN", D("1")), ("RETURN_CANCEL", D("-1")),
                                              ("SALE_CANCEL", D("1"))])
        # 1C o'zi o'chirdi — unga hech narsa qaytib bormaydi (na qaytarish, na sotuv bo'yicha)
        self.assertEqual(await self.rows("SELECT entity_type, operation FROM sync_queue ORDER BY id"),
                         [("SALE", "CREATE"), ("RETURN", "CREATE")])
        sent = From1CResponse(entity_type="SALE_DELETE", processed=1, created=0, updated=1, errors=[], sales=result.sales)
        body = sent.model_dump(mode="json")["sales"][0]
        self.assertEqual((body["removed_by"], body["cancelled_returns"][0]["external_id"],
                          body["cancelled_returns"][0]["sale_status"]), ("1C", "R-1", "CANCELLED"))
        again = await self.onec("SALE_DELETE", [{"external_id": "S-1"}])          # takror — zararsiz
        self.assertEqual((again.updated, again.sales[0]["already_deleted"], again.sales[0]["cancelled_returns"]), (0, True, []))
        self.assertEqual(await self.stock(), D("10"))

    async def test_1c_delete_method_takes_a_partly_returned_sale_and_stops_at_a_fiscal_return(self):
        from apps.sync.routes import delete_from_1c
        from apps.sync.schemas import From1CRequest

        two = [{"product_id": self.product_id, "quantity": "2", "price": "50000", "amount": "100000"}]
        first = (await self.create(self.sale_data("S-1", 100000, 100000, warehouse_id=self.wh, items=two))).id
        second = (await self.create(self.sale_data("S-2", 100000, 100000, warehouse_id=self.wh, items=two))).id
        await self.give_back("R-1", first, amount=50000)                           # S-1: 2 tadan 1 tasi qaytgan
        await self.give_back("R-2", second, amount=50000)                          # S-2: ikki qaytarish,
        await self.give_back("R-3", second, amount=50000)                          #      ikkinchisining fiskal cheki chiqqan
        async with self.Session() as s:
            await s.execute(text("UPDATE sale_returns SET fiscal_status = 'DONE' WHERE external_id = 'R-3'"))
            await s.commit()
        self.assertEqual(await self.stock(), D("9"))                               # 10 − 4 + 3
        async with self.Session() as s:
            resp = await delete_from_1c(From1CRequest(entity_type="SALE", items=[{"external_id": "S-1"}, {"external_id": "S-2"}]),
                                        self.req("/api/v1/sync/from-1c"), session=s, current_user=self.adm)
        body = resp.model_dump(mode="json", exclude_none=True)
        self.assertEqual((body["processed"], body["updated"], [s["external_id"] for s in body["sales"]]), (2, 1, ["S-1"]))
        self.assertEqual(body["errors"], ["S-2: qaytarishning fiskal cheki chiqarilgan (R-3) — sotuvni o'chirib bo'lmaydi"])
        self.assertEqual([r["external_id"] for r in body["sales"][0]["cancelled_returns"]], ["R-1"])
        # S-1 o'chdi (qaytgan 1 dona qayta chiqib, 2 dona qaytdi); S-2 ga UMUMAN tegilmadi — R-2 ham faol qoldi
        self.assertEqual(await self.rows(
            "SELECT s.external_id, s.status, s.removed_by, r.external_id, r.status FROM sales s "
            "JOIN sale_returns r ON r.sale_id = s.id ORDER BY r.id"),
            [("S-1", "CANCELLED", "1C", "R-1", "CANCELLED"), ("S-2", "RETURNED", None, "R-2", "COMPLETED"),
             ("S-2", "RETURNED", None, "R-3", "COMPLETED")])
        self.assertEqual(await self.stock(), D("10"))                              # 9 − 1 + 2

    async def test_delete_with_returns_is_all_or_nothing(self):
        """Qaytarish bekor bo'lgach storno yiqilsa — qaytarish ham o'z holiga qaytadi (yarim holat qolmaydi)."""
        from unittest import mock
        from apps.sale import services

        sale_id = await self.sell()
        await self.give_back("R-1", sale_id)
        before = await self.moves()
        with mock.patch.object(services, "cancel_sale", side_effect=services.SaleCancelError("S-1: sinov xatosi")):
            result = await self.onec("SALE_DELETE", [{"external_id": "S-1"}, {"external_id": "S-NOPE"}])
        self.assertEqual((result.updated, result.sales), (0, []))
        self.assertEqual(result.errors, ["S-1: sinov xatosi", "S-NOPE: topilmadi"])
        self.assertEqual(await self.one("SELECT s.status, s.removed_at, r.status, r.cancelled_at FROM sales s "
                                        "JOIN sale_returns r ON r.sale_id = s.id"), ("RETURNED", None, "COMPLETED", None))
        self.assertEqual((await self.moves(), await self.stock(), await self.debt()), (before, D("10"), D("0")))
        ok = await self.onec("SALE_DELETE", [{"external_id": "S-1"}])             # keyin oddiy yo'l bilan o'tadi
        self.assertEqual((ok.updated, [r["external_id"] for r in ok.sales[0]["cancelled_returns"]]), (1, ["R-1"]))

    def test_docs_list_the_delete_method_for_sales(self):
        from apps.retail_admin import api_docs_1c as docs

        self.assertIn("SALE", docs.METHOD_ENTITIES["DELETE"])
        self.assertIn("SALE_DELETE", docs.METHOD_ENTITIES["POST"])
        self.assertEqual(json.loads(docs.BY_CODE["SALE"].example_for("DELETE"))["items"][0]["external_id"], "SALE-7821")

    # ------------------------------------------------------------------ API

    async def test_api_only_an_administrator_deletes(self):
        from apps.sale.routes import delete_sale_endpoint
        from apps.sale.schemas import SaleDeleteRequest

        sale_id = await self.sell()
        for user in (self.manager, self.salesman):
            async with self.Session() as s:
                with self.assertRaises(HTTPException) as ctx:
                    await delete_sale_endpoint(sale_id, SaleDeleteRequest(reason="x"), session=s, current_user=user)
            self.assertEqual(ctx.exception.status_code, 403)
        self.assertEqual(await self.one("SELECT status, removed_at FROM sales"), ("COMPLETED", None))
        async with self.Session() as s:
            body = await delete_sale_endpoint(sale_id, SaleDeleteRequest(reason="Sinov"), session=s, current_user=self.adm)
        self.assertEqual((body["removed_by"], body["remove_reason"], body["already_deleted"]), ("admin", "Sinov", False))
        self.assertEqual(await self.one("SELECT status, removed_by FROM sales"), ("CANCELLED", "admin"))
        self.assertEqual(await self.one("SELECT entity_type, message FROM sync_logs WHERE entity_type = 'SALE_DELETE'"),
                         ("SALE_DELETE", "admin o'chirdi S-1: Sinov"))
        async with self.Session() as s:                                           # tanasiz, qayta — xatosiz
            again = await delete_sale_endpoint(sale_id, None, session=s, current_user=self.adm)
        self.assertTrue(again["already_deleted"])
        async with self.Session() as s:
            with self.assertRaises(HTTPException) as ctx:
                await delete_sale_endpoint(987654, None, session=s, current_user=self.adm)
        self.assertEqual(ctx.exception.status_code, 404)

    # ------------------------------------------------------------------ admin panel

    async def page(self, func, *args, user=None, query=""):
        async with self.Session() as s:
            resp = await func(*args, session=s, user=user or self.adm)
        return unescape(resp.body.decode()) if getattr(resp, "body", None) else unquote(resp.headers.get("location", ""))

    async def test_panel_form_roles_reason_and_marks(self):
        from apps.retail_admin.routes import sale_delete_apply, sale_detail, sale_quick_json, sales_page

        sale_id = await self.sell()
        other_id = await self.sell("S-2")
        await self.act("cancel_sale", "S-2", cancelled_by="admin", reason="xato")
        path = f"/retail-admin/sales/{sale_id}"
        # kartada forma faqat administratorga; bekor qilingan sotuvda ham bor
        body = await self.page(sale_detail, sale_id, self.req(path))
        self.assertIn('id="sale-delete"', body)
        self.assertIn(f'action="/retail-admin/sales/{sale_id}/delete"', body)
        self.assertNotIn('id="sale-delete"', await self.page(sale_detail, sale_id, self.req(path), user=self.manager))
        self.assertIn('id="sale-delete"', await self.page(sale_detail, other_id, self.req(f"/retail-admin/sales/{other_id}")))
        # menejer o'chira olmaydi; sababsiz ham bo'lmaydi
        self.assertIn("faqat administrator", await self.page(sale_delete_apply, sale_id, "Sinov", user=self.manager))
        self.assertIn("sababini yozing", await self.page(sale_delete_apply, sale_id, "   "))
        self.assertEqual(await self.one("SELECT status, removed_at FROM sales WHERE id = :i", i=sale_id), ("COMPLETED", None))
        done = await self.page(sale_delete_apply, sale_id, "Sinov sotuvi")
        self.assertIn("Sotuv o'chirildi: 1 tovar omborga qaytdi", done)
        self.assertEqual(await self.one("SELECT status, removed_by, remove_reason FROM sales WHERE id = :i", i=sale_id),
                         ("CANCELLED", "admin", "Sinov sotuvi"))
        self.assertIn("allaqachon o'chirilgan", await self.page(sale_delete_apply, sale_id, "yana"))
        # karta: «O‘CHIRILGAN», kim va nega; forma yo'q
        body = await self.page(sale_detail, sale_id, self.req(path))
        for piece in ("O‘CHIRILGAN", "Bu sotuv o‘chirilgan.", "Sinov sotuvi", "admin"):
            self.assertIn(piece, body)
        self.assertNotIn('id="sale-delete"', body)
        # ro'yxat: nishon; «O'chirilgan» va «Bekor qilingan» filtrlari aralashmaydi
        async with self.Session() as s:
            listing = unescape((await sales_page(self.req("/retail-admin/sales"), session=s, user=self.adm)).body.decode())
            removed = unescape((await sales_page(self.req("/retail-admin/sales", "status=REMOVED"), session=s,
                                                 user=self.adm)).body.decode())
            cancelled = unescape((await sales_page(self.req("/retail-admin/sales", "status=CANCELLED"), session=s,
                                                   user=self.adm)).body.decode())
            quick = json.loads((await sale_quick_json(sale_id, session=s, user=self.adm)).body)
        self.assertIn('<option value="REMOVED"', listing)
        self.assertIn("O‘CHIRILGAN</span>", listing)
        self.assertIn(f"/retail-admin/sales/{sale_id}\"", removed)
        self.assertNotIn(f"/retail-admin/sales/{other_id}\"", removed)
        self.assertIn(f"/retail-admin/sales/{other_id}\"", cancelled)
        self.assertNotIn(f"/retail-admin/sales/{sale_id}\"", cancelled)
        self.assertEqual((quick["status"], quick["removed_by"], quick["remove_reason"]), ("CANCELLED", "admin", "Sinov sotuvi"))
        self.assertIsNotNone(quick["removed_at"])

    def test_excel_marks_a_removed_sale(self):
        from datetime import datetime

        from apps.retail_admin import sale_export as X

        sale = X.ExportSale(id=1, external_id="S-1", status="CANCELLED", removed_at=datetime(2026, 12, 8, 10, 0),
                            removed_by="admin", remove_reason="Sinov")
        row = dict(zip(X.SALE_HEADERS, X.sale_row(sale)))
        self.assertEqual(len(X.SALE_HEADERS), len(X.sale_row(sale)))
        self.assertEqual((row["Holat"], row["Holat kodi"], row["Kim o'chirdi"], row["O'chirish sababi"]),
                         ("O'chirilgan", "CANCELLED", "admin", "Sinov"))
        self.assertTrue(row["O'chirilgan"])
        plain = dict(zip(X.SALE_HEADERS, X.sale_row(X.ExportSale(id=2, external_id="S-2", status="CANCELLED"))))
        self.assertEqual((plain["Holat"], plain["Kim o'chirdi"]), ("Bekor qilingan", ""))


# Ota sinf testlari o'z faylida yuradi — bu yerda takror ishlamasin
for _name in [n for n in dir(B.DebtDueTests) if n.startswith("test_")]:
    setattr(SaleDeleteTests, _name, None)


if __name__ == "__main__":
    unittest.main()
