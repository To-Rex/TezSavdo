"""MX Food B01–B03 (so'rov 2026-11-06) — qarz undirish chegarasi, aniq to'lov hisobi, avans/POS taqsimoti.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_debt_collection_rules.py' -v

B01 — `POST /customers/transactions` PAYMENT: qarz 100 000 → 60 000 qabul (qarz 40 000), 100 000 qabul (0),
      100 000.01 rad (409 DEBT_EXCEEDED, details), qarz 0 / haqdor rad (409 NO_OUTSTANDING_DEBT), 0/manfiy/3 xona
      rad (422 AMOUNT_INVALID), 0.25 kasr qabul; parallel ikki kalit (70 000 + 60 000) — bittasi o'tadi; muvaffaqiyatli
      kalit replay'i qarz 0 bo'lsa ham rad etilmaydi; rad etilganda balans/ledger/1C navbati o'zgarmaydi; boshqa
      valyuta qarzi UZS to'loviga qo'shilmaydi; admin panel formasi ham shu qoidadan o'tadi.
B02 — hisob: nofaol kassa rad (PAYMENT_ACCOUNT_INACTIVE), CARD kassaga CASH rad (PAYMENT_TYPE_MISMATCH), tur
      berilmasa kassa turidan, legacy tursiz kassada kelgan ko'rinishida; ledgerda UNKNOWN hisob boshqa hisob
      chegarasini oshirmaydi; hisobotda noma'lum qism alohida; admin backfill — auditli.
B03 — replay: oldindan 100 000 (naqd) + sotuv 100 000 + POS 60 000 (karta) → sotuvga 40 000 hovuzdan, hovuzda
      60 000 qoladi; keyingi 60 000 sotuv hovuz bilan yopiladi; POS 0 / qisman / to'liq; teng vaqt; `until`.
"""
import asyncio
import unittest
from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

from fastapi import HTTPException, Response

from tests import test_mx_food_contracts as M

D = Decimal
ZERO = D("0")


def tx(i, t, amount, *, sale_id=None, cashbox_id=None, payment_type=None, note=None, cashier_id=None, at=None):
    return SimpleNamespace(id=i, transaction_type=t, amount=D(amount), sale_id=sale_id, cashbox_id=cashbox_id,
                           payment_type=payment_type, note=note, cashier_id=cashier_id,
                           created_at=at or datetime(2026, 11, 6, 10, 0, 0) + timedelta(minutes=i))


class LedgerPrepaymentUnitTests(unittest.TestCase):
    """B03 — `debt_ledger.replay`: POS to'lovi hovuz biriktirilishidan oldin ayiriladi."""

    def test_prepaid_pool_covers_only_the_net_debt(self):
        from apps.kitchen.v2 import debt_ledger as L

        base = datetime(2026, 11, 6, 12, 0, 0)
        txs = [
            tx(1, "PAYMENT", "100000", cashbox_id=100, payment_type="CASH", at=base),                     # oldindan naqd
            tx(2, "SALE", "100000", sale_id=10, at=base + timedelta(minutes=5)),                           # sotuv 100 000
            tx(3, "PAYMENT", "60000", sale_id=10, note="POS to'lov", at=base + timedelta(minutes=5)),     # Uzcard POS 60 000 (bir vaqt)
        ]
        led = L.replay(txs, {10: (1, 200)}, {100: 1, 200: 1})
        d = led.for_sale(10)
        self.assertEqual((d.issued, d.collected, d.outstanding), (D("40000"), D("40000"), ZERO))
        self.assertEqual(d.collected_by_account(200), {("CASH", 100): D("40000")})           # manba, hisob saqlanadi
        self.assertEqual([c.tx_id for c in d.collections], [1])
        self.assertEqual((len(led.pool), led.pool[0].amount, led.pool[0].payment_type, led.pool[0].cashbox_id),
                         (1, D("60000"), "CASH", 100))                                        # hovuzda 60 000, avval 0 edi
        # Keyingi 60 000 sotuv, to'lovsiz — hovuz yopadi
        txs += [tx(4, "SALE", "60000", sale_id=20, at=base + timedelta(minutes=9)),
                tx(5, "PAYMENT", "0", sale_id=20, note="POS to'lov", at=base + timedelta(minutes=9))]
        led = L.replay(txs, {10: (1, 200), 20: (1, 200)}, {100: 1, 200: 1})
        d20 = led.for_sale(20)
        self.assertEqual((d20.issued, d20.collected, d20.outstanding, led.pool, led.outstanding_total),
                         (D("60000"), D("60000"), ZERO, [], ZERO))
        self.assertEqual(d20.collected_by_account(), {("CASH", 100): D("60000")})
        # `until` — sotuv ochilgan, lekin keyingi hujjatgacha: hovuzda 60 000 turibdi, kelajakdagi yozuv kirmaydi
        led = L.replay(txs, {10: (1, 200), 20: (1, 200)}, {100: 1, 200: 1}, until=base + timedelta(minutes=9))
        self.assertEqual((led.for_sale(20), led.pool[0].amount), (None, D("60000")))

    def test_pos_payment_zero_partial_full_and_same_timestamp_order(self):
        from apps.kitchen.v2 import debt_ledger as L

        at = datetime(2026, 11, 6, 13, 0, 0)
        pre = tx(1, "PAYMENT", "50000", cashbox_id=100, payment_type="CARD", at=at)
        for pos, want_issued, want_from_pool, want_pool_left in (("0", "100000", "50000", "0"), ("30000", "70000", "50000", "0"),
                                                                 ("100000", "0", "0", "50000"), ("80000", "20000", "20000", "30000")):
            txs = [pre, tx(2, "SALE", "100000", sale_id=10, at=at + timedelta(minutes=1)),
                   tx(3, "PAYMENT", pos, sale_id=10, note="POS to'lov", at=at + timedelta(minutes=1))]
            led = L.replay(txs, {10: (1, 100)}, {100: 1})
            d = led.for_sale(10)
            pool_left = sum((c.amount for c in led.pool), ZERO)
            self.assertEqual((d.issued, d.collected, pool_left), (D(want_issued), D(want_from_pool), D(want_pool_left)), pos)
            self.assertEqual(d.outstanding, max(ZERO, D(want_issued) - D(want_from_pool)))
            self.assertGreaterEqual(d.outstanding, ZERO)
        # POS yozuvi id bo'yicha SALE dan OLDIN kelsa ham (bir xil vaqt) natija o'sha — deterministik
        txs = [pre, tx(3, "PAYMENT", "60000", sale_id=10, note="POS to'lov", at=at + timedelta(minutes=1)),
               tx(2, "SALE", "100000", sale_id=10, at=at + timedelta(minutes=1))]
        d = L.replay(txs, {10: (1, 100)}, {100: 1}).for_sale(10)
        self.assertEqual((d.issued, d.collected, d.outstanding), (D("40000"), D("40000"), ZERO))
        # Avans yo'q — oddiy nasiya avvalgidek: POS 60 000, qarz 40 000, undirish 40 000
        txs = [tx(2, "SALE", "100000", sale_id=10), tx(3, "PAYMENT", "60000", sale_id=10, note="POS to'lov"),
               tx(4, "PAYMENT", "40000", cashbox_id=100, payment_type="CASH")]
        d = L.replay(txs, {10: (1, 100)}, {100: 1}).for_sale(10)
        self.assertEqual((d.issued, d.collected, d.outstanding), (D("40000"), D("40000"), ZERO))

    def test_unknown_account_is_separate_and_cashbox_type_fills_missing_payment_type(self):
        from apps.kitchen.v2 import debt_ledger as L

        txs = [tx(1, "SALE", "90000", sale_id=10), tx(2, "PAYMENT", "0", sale_id=10, note="POS to'lov"),
               tx(3, "PAYMENT", "30000", cashbox_id=7),                       # turi yo'q, kassa turi CARD → CARD
               tx(4, "PAYMENT", "20000"),                                     # legacy: hisob yo'q → UNKNOWN
               tx(5, "PAYMENT", "40000", cashbox_id=8, payment_type="cash")]  # kelgan tur (katta harfga)
        d = L.replay(txs, {10: (1, 8)}, {7: 1, 8: 1}, cashbox_type={7: "CARD"}).for_sale(10)
        self.assertEqual(d.collected_by_account(8), {("CARD", 7): D("30000"), ("UNKNOWN", None): D("20000"), ("CASH", 8): D("40000")})
        self.assertEqual((d.collected, d.collected_unattributed, d.outstanding), (D("90000"), D("20000"), ZERO))


class DebtCollectionRuleTests(M.MxFoodContractTests):
    """B01/B02 — route va admin; fixture `MxFoodContractTests` niki (uning testlari bu yerda o'chirilgan)."""

    def code_of(self, exc: HTTPException) -> tuple[int, str, dict]:
        from apps.base.errors import explain
        msg, code = explain(exc.detail, exc.status_code)
        details = exc.detail.get("details", {}) if isinstance(exc.detail, dict) else {}
        return exc.status_code, code, details

    async def queue_count(self):
        from sqlalchemy import text
        async with self.Session() as s:
            return await s.scalar(text("SELECT count(*) FROM sync_queue WHERE entity_type = 'PAYMENT'"))

    async def set_debt(self, balance):
        from sqlalchemy import text
        async with self.Session() as s:
            await s.execute(text("UPDATE customers SET balance = :b WHERE id = :c"), {"b": balance, "c": self.customer_id})
            await s.commit()

    # ---- B01 ----
    async def test_collection_never_exceeds_outstanding_debt(self):
        await self.schema()
        await self.seed()                                   # qarz 100 000
        tx1, code = await self.pay(key="D-1", amount="60000", cashbox_id=self.box_a)
        self.assertEqual((code, tx1.balance_after), (201, D("-40000")))
        # 100 000.01 → rad, details bilan; hech narsa yozilmaydi
        with self.assertRaises(HTTPException) as ctx:
            await self.pay(key="D-2", amount="40000.01", cashbox_id=self.box_a)
        self.assertEqual(self.code_of(ctx.exception), (409, "DEBT_EXCEEDED",
                         {"outstanding_debt": "40000.00", "requested_amount": "40000.01", "currency": "UZS"}))
        self.assertEqual((await self.balance(), len(await self.tx_rows()), await self.queue_count()), (D("-40000"), 1, 1))
        # Kasr qabul; keyin aynan qolgan qarz → 0
        tx2, _ = await self.pay(key="D-3", amount="0.25", cashbox_id=self.box_a)
        self.assertEqual(tx2.balance_after, D("-39999.75"))
        tx3, _ = await self.pay(key="D-4", amount="39999.75", cashbox_id=self.box_a)
        self.assertEqual(tx3.balance_after, ZERO)
        # Qarz 0 → rad; muvaffaqiyatli kalit replay'i esa o'tadi (avval replay, keyin tekshiruv)
        with self.assertRaises(HTTPException) as ctx:
            await self.pay(key="D-5", amount="1000", cashbox_id=self.box_a)
        self.assertEqual(self.code_of(ctx.exception)[:2], (409, "NO_OUTSTANDING_DEBT"))
        again, code = await self.pay(key="D-4", amount="39999.75", cashbox_id=self.box_a)
        self.assertEqual((code, again.operation, again.id), (200, "REPLAYED", tx3.id))
        # Mijoz haqdor bo'lsa ham undirish yo'q
        await self.set_debt("25000")
        with self.assertRaises(HTTPException) as ctx:
            await self.pay(key="D-6", amount="1000", cashbox_id=self.box_a)
        self.assertEqual(self.code_of(ctx.exception)[:2], (409, "NO_OUTSTANDING_DEBT"))
        # Nol / manfiy / 3 xona kasr — 422
        await self.set_debt("-100000")
        for bad in ("0", "-5", "10.005"):
            with self.assertRaises(HTTPException) as ctx:
                await self.pay(key=f"D-bad-{bad}", amount=bad, cashbox_id=self.box_a)
            self.assertEqual(self.code_of(ctx.exception)[:2], (422, "AMOUNT_INVALID"), bad)
        # Boshqa valyuta: USD qarzi yo'q — UZS qarzi bo'lsa ham USD undirish rad
        with self.assertRaises(HTTPException) as ctx:
            await self.pay(key="D-usd", amount="10", currency="USD", cashbox_id=self.box_a)
        self.assertEqual(self.code_of(ctx.exception)[1:], ("NO_OUTSTANDING_DEBT", {"outstanding_debt": "0.00", "requested_amount": "10.00", "currency": "USD"}))
        # Kalitsiz eski kassa so'rovi ham chegaradan o'tmaydi (kassasiz) — qoida umumiy
        with self.assertRaises(HTTPException) as ctx:
            await self.pay(amount="100000.01", user=self.admin_user())
        self.assertEqual(self.code_of(ctx.exception)[:2], (409, "DEBT_EXCEEDED"))
        legacy, code = await self.pay(amount="100000", user=self.admin_user())
        self.assertEqual((code, legacy.balance_after), (201, ZERO))

    async def test_parallel_collections_with_different_keys_only_one_fits(self):
        await self.schema()
        await self.seed()
        results = await asyncio.gather(self.pay(key="P-70", amount="70000", cashbox_id=self.box_a),
                                       self.pay(key="P-60", amount="60000", cashbox_id=self.box_a), return_exceptions=True)
        ok = [r for r in results if not isinstance(r, Exception)]
        failed = [r for r in results if isinstance(r, Exception)]
        self.assertEqual((len(ok), len(failed)), (1, 1))
        self.assertEqual(self.code_of(failed[0])[:2], (409, "DEBT_EXCEEDED"))
        rows = await self.tx_rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(await self.balance(), D("-100000") + D(str(rows[0][1])))
        self.assertGreaterEqual(await self.balance(), D("-100000"))
        self.assertLessEqual(await self.balance(), ZERO)                    # avans yo'q

    async def test_admin_form_follows_the_same_rules(self):
        from apps.retail_admin.routes import customer_add_tx
        from sqlalchemy import text

        await self.schema()
        await self.seed()
        admin = self.admin_user()

        async def add(**kw):
            async with self.Session() as s:
                resp = await customer_add_tx(self.customer_id, session=s, user=admin, **kw)
                return resp.headers["location"]
        loc = await add(transaction_type="PAYMENT", amount="150000", note="", cashbox_id=str(self.box_a))
        self.assertIn("err=", loc)
        self.assertIn("qarzdan", loc.replace("%20", " ").replace("+", " "))
        loc = await add(transaction_type="PAYMENT", amount="40000", note="", cashbox_id="")
        self.assertIn("kassani", loc.replace("%20", " ").replace("+", " "))
        self.assertEqual((await self.balance(), len(await self.tx_rows())), (D("-100000"), 0))
        loc = await add(transaction_type="PAYMENT", amount="40000", note="", cashbox_id=str(self.box_a))
        self.assertIn("msg=", loc)
        rows = await self.tx_rows()
        self.assertEqual((len(rows), rows[0][2], rows[0][4], await self.balance()), (1, self.box_a, self.admin_id, D("-60000")))
        async with self.Session() as s:
            self.assertEqual(await s.scalar(text("SELECT payment_type FROM customer_transactions WHERE id = :i"), {"i": rows[0][0]}), "CASH")
        # BONUS/CORRECTION — avvalgidek, kassasiz va chegarasiz (undirish emas)
        loc = await add(transaction_type="BONUS", amount="500000", note="", cashbox_id="")
        self.assertIn("msg=", loc)

    # ---- B02 ----
    async def test_account_truth_inactive_mismatch_canonical_and_legacy(self):
        from sqlalchemy import text

        await self.schema()
        await self.seed()
        # CARD kassaga CASH deb yuborish — rad
        async with self.Session() as s:
            await s.execute(text("UPDATE cashboxes SET type = 'CARD', name = 'Uzcard' WHERE id = :i"), {"i": self.box_b})
            await s.execute(text("UPDATE cashboxes SET branch_id = NULL WHERE id = :i"), {"i": self.box_b})   # umumiy — kassir A ham ko'radi
            await s.commit()
        with self.assertRaises(HTTPException) as ctx:
            await self.pay(key="A-1", cashbox_id=self.box_b, payment_type="CASH")
        self.assertEqual(self.code_of(ctx.exception)[:2], (400, "PAYMENT_TYPE_MISMATCH"))
        self.assertEqual(len(await self.tx_rows()), 0)
        # Tur berilmasa — kassa turidan (CARD); nomi o'zgarsa ham id/turi bo'yicha ishlaydi
        async with self.Session() as s:
            await s.execute(text("UPDATE cashboxes SET name = 'Humo terminal' WHERE id = :i"), {"i": self.box_b})
            await s.commit()
        t1, _ = await self.pay(key="A-2", amount="10000", cashbox_id=self.box_b, payment_type=None)
        self.assertEqual((t1.cashbox_id, t1.payment_type), (self.box_b, "CARD"))
        t2, _ = await self.pay(key="A-3", amount="10000", cashbox_id=self.box_b, payment_type="card")
        self.assertEqual(t2.payment_type, "CARD")
        # Nofaol kassa — rad
        async with self.Session() as s:
            await s.execute(text("UPDATE cashboxes SET is_active = false WHERE id = :i"), {"i": self.box_a})
            await s.commit()
        with self.assertRaises(HTTPException) as ctx:
            await self.pay(key="A-4", amount="10000", cashbox_id=self.box_a)
        self.assertEqual(self.code_of(ctx.exception)[:2], (400, "PAYMENT_ACCOUNT_INACTIVE"))
        # Legacy: turi yo'q kassa — kelgan tur qoladi; tur ham yo'q bo'lsa null (CASH deb yozilmaydi)
        async with self.Session() as s:
            await s.execute(text("UPDATE cashboxes SET is_active = true, type = NULL WHERE id = :i"), {"i": self.box_a})
            await s.commit()
        t3, _ = await self.pay(key="A-5", amount="10000", cashbox_id=self.box_a, payment_type="transfer")
        t4, _ = await self.pay(key="A-6", amount="10000", cashbox_id=self.box_a, payment_type=None)
        self.assertEqual((t3.payment_type, t4.payment_type), ("TRANSFER", None))
        self.assertEqual(await self.balance(), D("-60000"))

    async def test_admin_backfill_of_unattributed_payment_is_audited(self):
        from apps.retail_admin.customer_payment_pages import customer_payment_set_account
        from sqlalchemy import text

        await self.schema()
        await self.seed()
        legacy, _ = await self.pay(amount="30000", user=self.admin_user(), payment_type=None)   # kalitsiz, kassasiz — UNKNOWN
        self.assertEqual((legacy.cashbox_id, legacy.payment_type), (None, None))
        admin = self.admin_user()
        async with self.Session() as s:
            resp = await customer_payment_set_account(legacy.id, cashbox_id=str(self.box_a), payment_type="", next="",
                                                      session=s, user=admin)
        self.assertIn("msg=", resp.headers["location"])
        async with self.Session() as s:
            row = (await s.execute(text("SELECT cashbox_id, payment_type, note FROM customer_transactions WHERE id = :i"), {"i": legacy.id})).one()
            logs = await s.scalar(text("SELECT count(*) FROM sync_logs WHERE entity_type = 'PAYMENT_ACCOUNT'"))
        self.assertEqual((row[0], row[1]), (self.box_a, "CASH"))
        self.assertIn("hisob biriktirildi", row[2])
        self.assertEqual(logs, 1)
        # Ikkinchi marta — allaqachon biriktirilgan, o'zgarmaydi
        async with self.Session() as s:
            resp = await customer_payment_set_account(legacy.id, cashbox_id=str(self.box_b), payment_type="", next="",
                                                      session=s, user=admin)
        self.assertIn("err=", resp.headers["location"])


for _name in [n for n in dir(M.MxFoodContractTests) if n.startswith("test_")]:
    setattr(DebtCollectionRuleTests, _name, None)


if __name__ == "__main__":
    unittest.main()
