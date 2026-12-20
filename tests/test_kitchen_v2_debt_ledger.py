"""Kitchen v2 — review 2026-11-01 topilmalari R1, R2, R3, R5 (R4 bu bosqichda emas): qarz va hisob chegarasi
SOTUV HUJJATI kesimida (`apps/kitchen/v2/debt_ledger.py`), hisobot filial bo'yicha, kumulyativ yaxlitlash.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_kitchen_v2_debt_ledger.py' -v
"""
import os
import unittest
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy import select

from tests import test_kitchen_v2_finance as FT
from tests.test_kitchen_v2_finance import FakeRequest, body

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")
D = Decimal


def tx(i, t, amount, *, sale_id=None, cashbox_id=None, payment_type=None, note=None, cashier_id=None, at=None):
    return SimpleNamespace(id=i, transaction_type=t, amount=D(amount), sale_id=sale_id, cashbox_id=cashbox_id,
                           payment_type=payment_type, note=note, cashier_id=cashier_id,
                           created_at=at or datetime(2026, 11, 1, 10, 0, 0) + timedelta(minutes=i))


class RefundValueUnitTests(unittest.TestCase):
    """R5 — ketma-ket qisman qaytarishda yaxlitlash qator summasidan oshmaydi."""

    def test_cumulative_rounding(self):
        from apps.kitchen.v2.finance import refund_value

        item = SimpleNamespace(id=1, amount=D("0.02"), service_amount=D("0"), settled_qty=D("4"), price=D("0.005"))
        done = (D("0"), D("0"))
        parts = []
        for _ in range(4):
            v = refund_value(item, D("1"), done)
            parts.append(v)
            done = (done[0] + 1, done[1] + v)
        self.assertEqual(parts, [D("0.01"), D("0.00"), D("0.01"), D("0.00")])     # avval: 0.01+0.01+0.01+0 = 0.03 > 0.02
        self.assertEqual(sum(parts), D("0.02"))

        item = SimpleNamespace(id=2, amount=D("100.00"), service_amount=D("10.00"), settled_qty=D("3"), price=D("40"))
        done = (D("0"), D("0"))
        parts = []
        for _ in range(3):
            v = refund_value(item, D("1"), done)
            parts.append(v)
            done = (done[0] + 1, done[1] + v)
        self.assertEqual((parts, sum(parts)), ([D("36.67"), D("36.66"), D("36.67")], D("110.00")))
        # Kasr miqdor: 2.5 dan 0.7 + 0.8 + 1.0
        item = SimpleNamespace(id=3, amount=D("33.33"), service_amount=D("0"), settled_qty=D("2.5"), price=D("13.332"))
        done = (D("0"), D("0"))
        parts = []
        for q in ("0.7", "0.8", "1.0"):
            v = refund_value(item, D(q), done)
            parts.append(v)
            done = (done[0] + D(q), done[1] + v)
        self.assertEqual(sum(parts), D("33.33"))
        self.assertTrue(all(ZERO <= p for p in parts))
        # Eski buyurtma (settled_qty yo'q) — avvalgidek miqdor × narx
        old = SimpleNamespace(id=4, amount=D("50"), service_amount=D("0"), settled_qty=None, price=D("25"))
        self.assertEqual(refund_value(old, D("2"), (D("0"), D("0"))), D("50.00"))


ZERO = D("0")


class LedgerReplayUnitTests(unittest.TestCase):
    """`debt_ledger.replay` — sof funksiya: hujjatlar, FIFO (filial-birinchi), hovuz, sotuv paytidagi to'lov."""

    def test_documents_fifo_and_accounts(self):
        from apps.kitchen.v2 import debt_ledger as L

        sale_meta = {10: (1, 100), 20: (2, 200), 30: (1, 100)}     # sale → (filial, kassa)
        cashbox_branch = {100: 1, 200: 2, 101: 1}
        txs = [
            tx(1, "SALE", "100000", sale_id=10), tx(2, "PAYMENT", "60000", sale_id=10, note="POS to'lov"),     # A: qarz 40 000 (filial 1)
            tx(3, "SALE", "200000", sale_id=20), tx(4, "PAYMENT", "0", sale_id=20, note="POS to'lov"),         # B: qarz 200 000 (filial 2)
            tx(5, "SALE", "50000", sale_id=30), tx(6, "PAYMENT", "10000", sale_id=30, note="POS to'lov"),      # C: qarz 40 000 (filial 1)
            tx(7, "PAYMENT", "30000", cashbox_id=101, payment_type="CASH"),        # filial 1 kassasi → A (eng eski shu filialda)
            tx(8, "PAYMENT", "50000", cashbox_id=200, payment_type="CARD"),        # filial 2 → B
            tx(9, "PAYMENT", "20000", sale_id=30, cashbox_id=100, payment_type="CASH"),   # aniq C ga
            tx(10, "RETURN", "5000", sale_id=10),                                   # A ga qaytarish — pulsiz kamayish
            tx(11, "PAYMENT", "300000"),                                            # kassasiz: FIFO A → B → C, ortig'i hovuz
        ]
        led = L.replay(txs, sale_meta, cashbox_branch)
        a, b, c = led.for_sale(10), led.for_sale(20), led.for_sale(30)
        self.assertEqual((a.issued, a.reduced, a.collected, a.outstanding), (D("40000"), D("5000"), D("35000"), ZERO))
        # Kassasiz/tursiz undirish (tx 11) — UNKNOWN hisob: CASH deb olinmaydi, sotuv kassasiga biriktirilmaydi (B02)
        self.assertEqual(a.collected_by_account(100), {("CASH", 101): D("30000"), ("UNKNOWN", None): D("5000")})
        self.assertEqual((a.collected_unattributed, b.collected_unattributed), (D("5000"), D("150000")))
        self.assertEqual((b.issued, b.collected, b.outstanding), (D("200000"), D("200000"), ZERO))
        self.assertEqual(b.collected_by_account(200), {("CARD", 200): D("50000"), ("UNKNOWN", None): D("150000")})
        self.assertEqual((c.issued, c.collected, c.outstanding), (D("40000"), D("40000"), ZERO))
        self.assertEqual(c.collected_by_account(100), {("CASH", 100): D("20000"), ("UNKNOWN", None): D("20000")})
        self.assertEqual((len(led.pool), led.pool[0].amount, led.outstanding_total), (1, D("125000"), ZERO))
        # Hovuz keyingi qarzga biriktiriladi (oldindan to'lov)
        txs.append(tx(12, "SALE", "30000", sale_id=40))
        txs.append(tx(13, "PAYMENT", "0", sale_id=40, note="POS to'lov"))
        led = L.replay(txs, {**sale_meta, 40: (1, 100)}, cashbox_branch)
        d40 = led.for_sale(40)
        self.assertEqual((d40.outstanding, d40.collected, led.pool[0].amount), (ZERO, D("30000"), D("95000")))
        # `until` — davr oxiridagi holat: 7-tranzaksiyagacha
        led = L.replay(txs, sale_meta, cashbox_branch, until=txs[6].created_at)
        self.assertEqual((led.for_sale(10).outstanding, led.for_sale(20).outstanding, led.for_sale(30).outstanding),
                         (D("40000"), D("200000"), D("40000")))

    def test_corrections_and_unlinked_debt(self):
        from apps.kitchen.v2 import debt_ledger as L

        txs = [tx(1, "CORRECTION", "-7000"), tx(2, "SALE", "9000"), tx(3, "BONUS", "2000"), tx(4, "PAYMENT", "10000", payment_type="CASH")]
        led = L.replay(txs, {}, {})
        d1, d2 = led.docs[("tx", 1)], led.docs[("tx", 2)]
        self.assertEqual((d1.issued, d1.reduced, d1.collected, d1.outstanding), (D("7000"), D("2000"), D("5000"), ZERO))
        self.assertEqual((d2.issued, d2.collected, d2.outstanding), (D("9000"), D("5000"), D("4000")))
        self.assertEqual(led.outstanding_total, D("4000"))


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class KitchenV2DebtLedgerTests(FT.KitchenV2FinanceTests):
    """Fixture — `KitchenV2FinanceTests` niki (modul orqali — discover uni ikki marta yig'masin); uning testlari bu yerda o'chirilgan."""
    test_cashier_takeaway_shift_accounts_and_sale_identity = None
    test_reversal_debt_first_account_caps_and_stock = None
    test_cook_scope_events_and_parallel_open = None

    async def settle_debt(self, order, cash, debt, cashbox, user=None):
        from apps.kitchen.v2.routes_orders import settle
        from apps.kitchen.v2.schemas import SettleIn, SettlePaymentIn
        pays = [SettlePaymentIn(payment_type="CASH", amount=str(cash), cashbox_id=cashbox)]
        if debt:
            pays.append(SettlePaymentIn(payment_type="DEBT", amount=str(debt)))
        return body(await self.call(settle, user or self.cashier, order["id"],
                                    SettleIn(expected_version=order["version"], customer_id=self.customer,
                                             debt_due_date=date.today() + timedelta(days=5), payments=pays),
                                    FakeRequest(), branch_id=None))

    async def pay_debt(self, amount, *, cashbox_id=None, payment_type=None, sale_id=None):
        from apps.customer.models import Customer, CustomerTransactionType
        from apps.customer.services import record_customer_transaction

        async def run(s):
            c = (await s.execute(select(Customer).where(Customer.id == self.customer).with_for_update())).scalar_one()
            await record_customer_transaction(s, c, transaction_type=CustomerTransactionType.PAYMENT, amount=D(amount),
                                              company_id=self.tid, cashbox_id=cashbox_id, payment_type=payment_type, sale_id=sale_id,
                                              note="qarz to'lovi")
        await self.sql(run)

    async def outstanding(self, sale_id):
        from apps.kitchen.v2 import debt_ledger as L
        async with self.tenancy.tenant_session(self.tid) as s:
            doc = await L.sale_doc(s, self.customer, sale_id)
            return doc.outstanding if doc else ZERO

    async def test_r1_r2_refund_uses_only_this_orders_debt_and_accounts(self):
        from apps.kitchen.v2.errors import V2Error
        from apps.kitchen.v2.routes_orders import reverse_items
        from apps.kitchen.v2.schemas import RefundAllocationIn, ReversalIn, ReversalLineIn

        await self.seed_stations()
        K, W = self.cashier, self.waiter
        a, _ = await self.order_with(W, "ORD-A", [(self.sh, 4)], place_id=(await self.place("T1"))["id"])   # 100 000
        ra = await self.settle_debt(a, 60000, 40000, self.naqd)
        b, _ = await self.order_with(W, "ORD-B", [(self.sh, 2)], place_id=(await self.place("T2"))["id"])   # 50 000
        rb = await self.settle_debt(b, 10000, 40000, self.naqd)
        sale_a, sale_b = ra["order"]["sale_id"], rb["order"]["sale_id"]
        self.assertEqual(await self.balance(), D("-80000"))
        # A qarzi karta orqali undirildi (FIFO — A eski); B ochiq
        await self.pay_debt(40000, cashbox_id=self.karta, payment_type="CARD")
        self.assertEqual((await self.balance(), await self.outstanding(sale_a), await self.outstanding(sale_b)),
                         (D("-40000"), ZERO, D("40000")))

        it = self.item(ra["order"], self.sh)
        one = lambda: [ReversalLineIn(item_id=it["id"], from_state="WAITING", quantity="1", disposition="RELEASE")]  # noqa: E731
        ver = ra["order"]["version"]
        # R1: A ning qarzi yo'q — mijozning umumiy qarzi (B) 40 000 bo'lsa ham qarzdan ayirilmaydi, pul kerak
        with self.assertRaises(V2Error) as ctx:
            await self.call(reverse_items, K, a["id"], ReversalIn(expected_version=ver, reason="x", items=one()), FakeRequest(), branch_id=None)
        self.assertEqual((ctx.exception.code, ctx.exception.details), ("REFUND_ALLOCATION_REQUIRED", {"refund_due": "25000.00", "debt_reduced": "0.00"}))
        rv = body(await self.call(reverse_items, K, a["id"], ReversalIn(expected_version=ver, reason="x", items=one(),
                  refund_allocations=[RefundAllocationIn(payment_type="CASH", amount="25000", payment_account_id=self.naqd)]), FakeRequest(), branch_id=None))
        self.assertEqual((rv["debt_reduction"], rv["refund_total"], rv["debt_outstanding"]), ("0.00", "25000.00", "0.00"))
        self.assertEqual((await self.balance(), await self.outstanding(sale_b)), (D("-40000"), D("40000")))   # B o'zgarmadi

        # R2: A uchun kartaga 40 000 undirilgan — karta hisobidan shuncha qaytarish mumkin, ortig'i yo'q
        rv = body(await self.call(reverse_items, K, a["id"], ReversalIn(expected_version=rv["version"], reason="x", items=one(),
                  refund_allocations=[RefundAllocationIn(payment_type="CARD", amount="25000", payment_account_id=self.karta)]), FakeRequest(), branch_id=None))
        self.assertEqual(rv["refund_total"], "25000.00")
        with self.assertRaises(V2Error) as ctx:                       # kartada 15 000 qolgan
            await self.call(reverse_items, K, a["id"], ReversalIn(expected_version=rv["version"], reason="x", items=one(),
                            refund_allocations=[RefundAllocationIn(payment_type="CARD", amount="20000", payment_account_id=self.karta),
                                                RefundAllocationIn(payment_type="CASH", amount="5000", payment_account_id=self.naqd)]), FakeRequest(), branch_id=None)
        self.assertEqual((ctx.exception.code, ctx.exception.details["refundable"], ctx.exception.details["requested"]),
                         ("REFUND_ACCOUNT_LIMIT", "15000.00", "20000.00"))
        rv = body(await self.call(reverse_items, K, a["id"], ReversalIn(expected_version=rv["version"], reason="x", items=one(),
                  refund_allocations=[RefundAllocationIn(payment_type="CASH", amount="25000", payment_account_id=self.naqd)]), FakeRequest(), branch_id=None))
        with self.assertRaises(V2Error) as ctx:                       # naqd: 60 000 − 25 000 − 25 000 = 10 000 qolgan; 11 000 ko'p
            await self.call(reverse_items, K, a["id"], ReversalIn(expected_version=rv["version"], reason="x", items=one(),
                            refund_allocations=[RefundAllocationIn(payment_type="CASH", amount="11000", payment_account_id=self.naqd),
                                                RefundAllocationIn(payment_type="CARD", amount="14000", payment_account_id=self.karta)]), FakeRequest(), branch_id=None)
        self.assertEqual((ctx.exception.code, ctx.exception.details["payment_type"], ctx.exception.details["refundable"]), ("REFUND_ACCOUNT_LIMIT", "CASH", "10000.00"))
        rv = body(await self.call(reverse_items, K, a["id"], ReversalIn(expected_version=rv["version"], reason="x", items=one(),
                  refund_allocations=[RefundAllocationIn(payment_type="CASH", amount="10000", payment_account_id=self.naqd),
                                      RefundAllocationIn(payment_type="CARD", amount="15000", payment_account_id=self.karta)]), FakeRequest(), branch_id=None))
        self.assertEqual((rv["refund_status"], rv["kitchen_status"]), ("REFUNDED", "CANCELLED"))   # jami: naqd 60 000 + karta 40 000 = 100 000
        self.assertEqual(await self.balance(), D("-40000"))

        # B: o'z qarzi 40 000 — qarz-birinchi; keyin aynan B ga (`sale_id`) 15 000 to'lov → B yopiladi
        itb = self.item(rb["order"], self.sh)
        rv = body(await self.call(reverse_items, K, b["id"], ReversalIn(expected_version=rb["order"]["version"], reason="x", items=[
            ReversalLineIn(item_id=itb["id"], from_state="WAITING", quantity="1", disposition="RELEASE")]), FakeRequest(), branch_id=None))
        self.assertEqual((rv["debt_reduction"], rv["refund_total"], rv["debt_outstanding"], await self.balance()), ("25000.00", "0.00", "15000.00", D("-15000")))
        await self.pay_debt(15000, cashbox_id=self.naqd, payment_type="CASH", sale_id=sale_b)
        self.assertEqual((await self.outstanding(sale_b), await self.balance()), (ZERO, ZERO))

    async def test_r3_report_counts_only_this_branch_kitchen_debt(self):
        from apps.kitchen.v2.routes_settings import summary
        from apps.sale.schemas import PaymentCreate, SaleCreate, SaleItemCreate
        from apps.sale.services import create_sale_idempotent
        from apps.sale.models import PaymentType

        await self.seed_stations()
        # Retail (magazin) qarzi — boshqa filial kassasi; oshxonadan OLDIN ochilgan (FIFO uni avval yopardi)
        async def retail(s):
            sale, _ = await create_sale_idempotent(s, SaleCreate(
                external_id="RETAIL-1", branch_id=self.b2, customer_id=self.customer, total_amount=D("50000"), discount_amount=ZERO,
                items=[SaleItemCreate(product_id=self.suv, quantity=D("10"), price=D("5000"), discount=ZERO, amount=D("50000"))],
                payments=[PaymentCreate(payment_type=PaymentType.DEBT, amount=D("50000"))]), cashier_id=self.cashier.id, company_id=self.tid)
            return sale.id
        retail_sale = await self.sql(retail)
        a, _ = await self.order_with(self.waiter, "ORD-A", [(self.sh, 4)], place_id=(await self.place("T1"))["id"])
        ra = await self.settle_debt(a, 60000, 40000, self.naqd)
        self.assertEqual(await self.balance(), D("-90000"))
        # Shu filial kassasiga 30 000 → filial-birinchi: oshxona A ga (retail eski bo'lsa ham)
        await self.pay_debt(30000, cashbox_id=self.naqd, payment_type="CASH")
        # Kassasiz 20 000 (admin panel) → FIFO: eng eski — retail
        await self.pay_debt(20000)
        self.assertEqual((await self.outstanding(ra["order"]["sale_id"]), await self.outstanding(retail_sale)), (D("10000"), D("30000")))

        today = date.today()
        rep = await self.call(summary, self.manager, date_from=today, date_to=today, timezone="Asia/Tashkent", branch_id=None)
        self.assertEqual((rep["debt_issued"], rep["debt_collected"], rep["outstanding_debt"]), ("40000.00", "30000.00", "10000.00"))
        naqd = next(x for x in rep["accounts"] if x["id"] == self.naqd)
        self.assertEqual((naqd["received"], naqd["debt_collected"], naqd["refunded"]), ("90000.00", "30000.00", "0.00"))
        # Kechagi davr: oshxona qarzi hali yo'q edi — hammasi 0
        y = today - timedelta(days=1)
        rep = await self.call(summary, self.manager, date_from=y, date_to=y, timezone="Asia/Tashkent", branch_id=None)
        self.assertEqual((rep["debt_issued"], rep["debt_collected"], rep["outstanding_debt"]), ("0.00", "0.00", "0.00"))


if __name__ == "__main__":
    unittest.main()
