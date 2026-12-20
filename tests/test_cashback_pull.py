"""Kashbek 1C ga: navbat `BONUS` + pull `GET /cashback/transactions`, `GET /branch-data/{kod}/cashback`,
`GET /cashback/rules` — real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_cashback_pull.py' -v

Tekshiriladi: sotuvdan hisoblangan bonus navbatga BONUS/CREATE bo'lib tushadi (payload 1C kodlari bilan); pull
yangisi birinchi, javob 1C kodlari bilan; tortib olingach `synced_to_1c=true` + navbat DONE (ikkinchi so'rov bo'sh);
`mark_synced=false` o'zgartirmaydi; filial kesimida faqat shu filial sotuvi bonusi; boshqa kompaniya ko'rmaydi;
worker belgilashi; qoidalar ro'yxati 1C kodlari bilan; mavjud kashbek hisobi (bonus_balance) o'zgarmagan.
"""
import unittest
from decimal import Decimal
from types import SimpleNamespace

from tests import test_payments_pull as M

D = Decimal


class CashbackPullTests(M.PaymentsPullTests):
    async def seed_cashback(self):
        """Ota seed + tovar, 5% ALL qoidasi, ikki filialda bittadan sotuv (mijoz C-1), bonus hisoblanadi."""
        from apps.cashback.models import CashbackRule
        from apps.cashback.service import accrue_after_sale
        from apps.product.models import Product
        from apps.sale.models import Payment, PaymentType, Sale, SaleItem

        await self.seed()
        async with self.Session() as s:
            product = Product(name="Non", company_id=self.company_id, external_id="P-1")
            s.add(product)
            s.add(CashbackRule(name="Hammaga 5%", company_id=self.company_id, scope="ALL", percent=D("5")))
            s.add(CashbackRule(name="Non 10%", company_id=self.company_id, branch_id=self.b1, scope="PRODUCT",
                               product_id=None, percent=D("10"), is_active=False))
            await s.flush()
            self.product_id = product.id
            self.sales = {}
            for ext, branch, cashbox, total in (("S-A1", self.b1, self.k1, "100000"), ("S-B1", self.b2, self.k2, "40000")):
                sale = Sale(external_id=ext, total_amount=D(total), customer_id=self.customer_id, branch_id=branch, cashbox_id=cashbox)
                s.add(sale)
                await s.flush()
                s.add(SaleItem(sale_id=sale.id, product_id=product.id, quantity=D("1"), price=D(total), amount=D(total)))
                s.add(Payment(sale_id=sale.id, payment_type=PaymentType.CASH, amount=D(total), cashbox_id=cashbox))
                self.sales[ext] = sale
            await s.commit()
            for sale in self.sales.values():
                await accrue_after_sale(s, sale)

    async def pull_cb(self, **kw):
        from apps.cashback.routes import list_bonus_transactions

        params = dict(synced_to_1c=False, mark_synced=True, customer_id=None, sale_id=None, kind=None,
                      date_from=None, date_to=None, skip=0, limit=100)
        params.update(kw)
        async with self.Session() as s:
            return await list_bonus_transactions(session=s, current_user=kw.pop("user", None) or self.user(), **{k: v for k, v in params.items() if k != "user"})

    async def pull_branch(self, code, **kw):
        from apps.branch_data.routes import branch_cashback

        params = dict(synced_to_1c=False, kind=None, date_from=None, date_to=None, skip=0, limit=100, mark_synced=True)
        params.update(kw)
        async with self.Session() as s:
            return await branch_cashback(code, session=s, current_user=self.user(), **params)

    async def test_accrual_is_queued_and_pulled_once(self):
        await self.schema()
        await self.seed_cashback()
        # Bonus balansi avvalgidek: 5 000 + 2 000
        self.assertEqual((await self.rows("SELECT bonus_balance FROM customers WHERE id = :c", c=self.customer_id))[0][0], D("7000"))
        queue = await self.rows("SELECT external_id, operation, status, payload FROM sync_queue WHERE entity_type = 'BONUS' ORDER BY id")
        self.assertEqual([(q[0], q[1], q[2]) for q in queue], [("CB-S-A1", "CREATE", "PENDING"), ("CB-S-B1", "CREATE", "PENDING")])
        import json
        p = json.loads(queue[0][3])
        self.assertEqual((p["external_id"], p["customer_external_id"], p["sale_external_id"], p["branch_external_id"], p["kind"], p["amount"]),
                         ("CB-S-A1", "C-1", "S-A1", "F-01", "ACCRUAL", "5000.00"))

        # Pull — yangisi birinchi, 1C kodlari bilan, tortib olingan holat false
        got = await self.pull_cb()
        self.assertEqual([g.external_id for g in got], ["CB-S-B1", "CB-S-A1"])
        a = got[1]
        self.assertEqual((a.customer_external_id, a.sale_external_id, a.branch_external_id, a.kind, a.amount, a.synced_to_1c),
                         ("C-1", "S-A1", "F-01", "ACCRUAL", D("5000.00"), False))
        # Belgilandi: baza true, navbat DONE, jurnal; ikkinchi pull bo'sh
        self.assertEqual({r[0] for r in await self.rows("SELECT synced_to_1c FROM customer_bonus_transactions")}, {True})
        self.assertEqual({r[0] for r in await self.rows("SELECT status FROM sync_queue WHERE entity_type = 'BONUS'")}, {"DONE"})
        self.assertEqual(await self.rows("SELECT entity_type, status FROM sync_logs WHERE entity_type = 'BONUS_PULL'"), [("BONUS_PULL", "DONE")])
        self.assertEqual(await self.pull_cb(), [])
        self.assertEqual(len(await self.pull_cb(synced_to_1c=None)), 2)
        self.assertEqual([g.external_id for g in await self.pull_cb(synced_to_1c=None, sale_id=self.sales["S-B1"].id)], ["CB-S-B1"])
        # Boshqa kompaniya — ko'rmaydi
        from apps.user.models import UserType
        other = SimpleNamespace(company_id=self.company_id + 777, user_type=UserType.ADMIN, username="x", branch_id=None)
        self.assertEqual(await self.pull_cb(synced_to_1c=None, user=other), [])

    async def test_branch_pull_and_mark_synced_false(self):
        await self.schema()
        await self.seed_cashback()
        peek = await self.pull_branch("F-01", mark_synced=False)
        self.assertEqual([g.external_id for g in peek], ["CB-S-A1"])
        self.assertEqual({r[0] for r in await self.rows("SELECT synced_to_1c FROM customer_bonus_transactions")}, {False})
        got = await self.pull_branch("F-01")
        self.assertEqual([(g.external_id, g.branch_external_id) for g in got], [("CB-S-A1", "F-01")])
        marks = dict(await self.rows("SELECT external_id, synced_to_1c FROM customer_bonus_transactions"))
        self.assertEqual(marks, {"CB-S-A1": True, "CB-S-B1": False})
        queue = dict(await self.rows("SELECT external_id, status FROM sync_queue WHERE entity_type = 'BONUS'"))
        self.assertEqual(queue, {"CB-S-A1": "DONE", "CB-S-B1": "PENDING"})
        self.assertEqual(await self.pull_branch("F-01"), [])
        self.assertEqual([g.external_id for g in await self.pull_branch("F-02")], ["CB-S-B1"])
        # Noto'g'ri kind — 400
        from fastapi import HTTPException
        with self.assertRaises(HTTPException):
            await self.pull_branch("F-02", kind="GIFT")

    async def test_worker_marks_bonus_synced(self):
        from apps.sync.models import SyncQueue
        from apps.sync.worker import _mark_entity_synced
        from sqlalchemy import select

        await self.schema()
        await self.seed_cashback()
        async with self.Session() as s:
            item = (await s.execute(select(SyncQueue).where(SyncQueue.external_id == "CB-S-A1"))).scalar_one()
            await _mark_entity_synced(s, item, "БН-000007")
            await s.commit()
        row = await self.rows("SELECT synced_to_1c, onec_document_id FROM customer_bonus_transactions WHERE external_id = 'CB-S-A1'")
        self.assertEqual(row, [(True, "БН-000007")])
        got = await self.pull_cb(synced_to_1c=None, sale_id=self.sales["S-A1"].id)
        self.assertEqual((got[0].synced_to_1c, got[0].onec_document_id), (True, "БН-000007"))

    async def test_rules_listing(self):
        from apps.cashback.routes import list_cashback_rules

        await self.schema()
        await self.seed_cashback()
        async with self.Session() as s:
            rules = await list_cashback_rules(session=s, current_user=self.user(), is_active=None, branch_id=None, customer_kind=None)
            active = await list_cashback_rules(session=s, current_user=self.user(), is_active=True, branch_id=self.b2, customer_kind=None)
        self.assertEqual([(r.name, r.scope, r.percent, r.branch_external_id, r.is_active) for r in rules],
                         [("Hammaga 5%", "ALL", D("5.00"), None, True), ("Non 10%", "PRODUCT", D("10.00"), "F-01", False)])
        self.assertEqual([r.name for r in active], ["Hammaga 5%"])


for _name in [n for n in dir(M.PaymentsPullTests) if n.startswith("test_")]:
    setattr(CashbackPullTests, _name, None)


if __name__ == "__main__":
    unittest.main()
