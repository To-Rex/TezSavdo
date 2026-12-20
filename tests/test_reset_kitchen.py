"""Oshxona filialini / kompaniyasini tozalash — real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_reset_kitchen.py' -v

2026-11-10: oshxona filialida «Sotuvlar»ni tozalash `kitchen_orders.sale_id` FK tufayli yiqilardi. Tekshiriladi:
`sales` doirasi — yopilgan stol hisobi sotuvdan uziladi, sotuv va kashbek harakatlari ketadi, bonus balansi
teskari qaytadi; yangi `kitchen` doirasi — buyurtmalar/ticketlar/bandliklar/chop navbati/porsiya harakatlari ketadi,
zal/stol/bo'lim/kun/kirim qoladi, idempotency kaliti qayta ishlaydi, jonli signal yoziladi; `full` oshxona filialida
xatosiz; kompaniya `products` va `full` tozalashi FK yopilishi bilan oshxona ma'lumotida ham o'tadi.
"""
import unittest
from decimal import Decimal

from sqlalchemy import text

from tests import test_kitchen_v2_orders as M

D = Decimal


class ResetKitchenTests(M.KitchenV2OrdersTests):
    async def rows(self, sql, **params):
        async with self.tenancy.tenant_session(self.tid) as s:
            return (await s.execute(text(sql), params)).all()

    async def count(self, sql, **params):
        return int((await self.rows(sql, **params))[0][0] or 0)

    async def settled_order(self, with_bonus_rule=True):
        """Zal/joy/bo'lim/kun + buyurtma (shashlik 3, suv 2 = 85 000) → kassir to'lovi → sotuv. Kashbek 10% qoidasi."""
        from apps.kitchen.v2.routes_orders import open_order, send_items, settle
        from apps.kitchen.v2.schemas import OrderItemsIn, OrderLineIn, OrderOpenIn, SettleIn, SettlePaymentIn

        st, p1, p2, day = await self.seed_kitchen()
        if with_bonus_rule:
            from apps.cashback.models import CashbackRule
            async with self.tenancy.tenant_session(self.tid) as s:
                s.add(CashbackRule(name="Hammaga 10%", company_id=self.tid, scope="ALL", percent=D("10")))
                await s.commit()
        o = M.body(await self.call(open_order, self.waiter, OrderOpenIn(external_id="ORD-R1", place_id=p1["id"], guests=2), M.FakeRequest()))
        r = M.body(await self.call(send_items, self.waiter, o["id"], OrderItemsIn(expected_version=1, items=[
            OrderLineIn(client_line_id="l1", product_id=self.shashlik, quantity="3"),
            OrderLineIn(client_line_id="l2", product_id=self.suv, quantity="2")]), M.FakeRequest(), branch_id=None))
        order = r["order"]
        settled = M.body(await self.call(settle, self.cashier, o["id"], SettleIn(
            expected_version=order["version"], customer_id=self.customer,
            payments=[SettlePaymentIn(payment_type="CASH", amount=order["total_amount"])]), M.FakeRequest(), branch_id=None))
        return st, p1, day, o["id"], settled

    async def test_branch_reset_sales_unlinks_kitchen_and_reverses_bonus(self):
        from apps.branch.reset import preview_branch_reset, reset_branch

        st, p1, day, order_id, settled = await self.settled_order()
        sale_rows = await self.rows("SELECT id, sale_id FROM kitchen_orders WHERE id = :o", o=order_id)
        self.assertIsNotNone(sale_rows[0][1], "yopilgan hisob sotuvga bog'langan")
        self.assertEqual(await self.count("SELECT count(*) FROM sales WHERE branch_id = :b", b=self.b1), 1)
        bonus_before = (await self.rows("SELECT bonus_balance FROM customers WHERE id = :c", c=self.customer))[0][0]
        self.assertGreater(bonus_before, 0, "kashbek hisoblangan")
        async with self.tenancy.tenant_session(self.tid) as s:
            pv = await preview_branch_reset(s, self.b1)
        self.assertEqual((pv.sales, pv.kitchen_linked_orders, pv.bonus_transactions, pv.kitchen_orders), (1, 1, 1, 1))
        self.assertAlmostEqual(pv.bonus_reversal, -float(bonus_before))
        # Avval FK xatosi berardi — endi o'tadi
        async with self.tenancy.tenant_session(self.tid) as s:
            before = await reset_branch(s, self.b1, {"sales"}, actor="test", branch_name="Chilonzor")
            await s.commit()
        self.assertEqual(before.sales, 1)
        self.assertEqual(await self.count("SELECT count(*) FROM sales WHERE branch_id = :b", b=self.b1), 0)
        self.assertEqual(await self.count("SELECT count(*) FROM customer_bonus_transactions"), 0)
        self.assertEqual((await self.rows("SELECT bonus_balance FROM customers WHERE id = :c", c=self.customer))[0][0], D("0.00"))
        row = (await self.rows("SELECT sale_id, financial_status FROM kitchen_orders WHERE id = :o", o=order_id))[0]
        self.assertEqual((row[0], row[1]), (None, "PAID"), "hisob qoladi (to'langan), sotuvdan uzilgan")
        self.assertEqual(await self.count("SELECT count(*) FROM sync_queue WHERE entity_type IN ('SALE','BONUS')"), 0)
        self.assertEqual(await self.count("SELECT count(*) FROM kitchen_events WHERE type = 'sale.changed' AND payload->>'kind' = 'reset'"), 1)

    async def test_branch_reset_kitchen_scope(self):
        from apps.branch.reset import preview_branch_reset, reset_branch
        from apps.kitchen.v2.routes_orders import open_order
        from apps.kitchen.v2.schemas import OrderOpenIn

        st, p1, day, order_id, settled = await self.settled_order(with_bonus_rule=False)
        bal = (await self.rows("SELECT received, reserved, consumed FROM kitchen_day_balances WHERE day_id = :d AND product_id = :p",
                               d=day["id"], p=self.shashlik))[0]
        self.assertEqual(bal[0], D("10.000"))
        self.assertGreater(bal[1] + bal[2], 0, "buyurtma porsiya band qilgan")
        async with self.tenancy.tenant_session(self.tid) as s:
            pv = await preview_branch_reset(s, self.b1)
        self.assertEqual((pv.kitchen_orders, pv.kitchen_order_items), (1, 2))
        self.assertGreaterEqual(pv.kitchen_tickets, 2)
        self.assertGreaterEqual(pv.kitchen_seatings, 1)
        self.assertGreaterEqual(pv.kitchen_movements, 1)
        async with self.tenancy.tenant_session(self.tid) as s:
            await reset_branch(s, self.b1, {"kitchen"}, actor="test", branch_name="Chilonzor")
            await s.commit()
        for table in ("kitchen_orders", "kitchen_order_items", "kitchen_tickets", "kitchen_seatings", "kitchen_print_jobs",
                      "kitchen_order_returns", "kitchen_idempotency_keys"):
            self.assertEqual(await self.count(f"SELECT count(*) FROM {table}"), 0, table)
        self.assertEqual(await self.count("SELECT count(*) FROM kitchen_day_movements WHERE type IN ('RESERVE','RELEASE','CONSUME','RESTOCK')"), 0)
        self.assertGreaterEqual(await self.count("SELECT count(*) FROM kitchen_day_movements WHERE type = 'RECEIPT'"), 1, "kirim qoladi")
        bal = (await self.rows("SELECT received, reserved, consumed, restocked FROM kitchen_day_balances WHERE day_id = :d AND product_id = :p",
                               d=day["id"], p=self.shashlik))[0]
        self.assertEqual(tuple(bal), (D("10.000"), D("0.000"), D("0.000"), D("0.000")))
        # Sotuv (sales doirasi tanlanmagan) qoladi; zal/stol/bo'lim/kun qoladi
        self.assertEqual(await self.count("SELECT count(*) FROM sales WHERE branch_id = :b", b=self.b1), 1)
        for table in ("kitchen_halls", "kitchen_tables", "kitchen_stations", "kitchen_days", "kitchen_product_settings"):
            self.assertGreaterEqual(await self.count(f"SELECT count(*) FROM {table}"), 1, table)
        self.assertEqual(await self.count("SELECT count(*) FROM kitchen_events WHERE type IN ('order.changed','ticket.changed','occupancy.changed')"), 1,
                         "buyurtma hodisalari o'chdi, faqat reset signali")
        self.assertEqual(await self.count("SELECT count(*) FROM kitchen_events WHERE type = 'layout.changed' AND payload->>'reset' = 'true'"), 1)
        # Joy bo'sh, o'sha external_id bilan yangi hisob ochiladi (idempotency kaliti tozalangan)
        o2 = M.body(await self.call(open_order, self.waiter, OrderOpenIn(external_id="ORD-R1", place_id=p1["id"], guests=1), M.FakeRequest()))
        self.assertEqual(o2["status"], "OPEN")

    async def test_branch_full_reset_on_kitchen_branch(self):
        from apps.branch.reset import SCOPES, normalize_scopes, reset_branch

        await self.settled_order()
        self.assertIn("kitchen", normalize_scopes(["full"]))
        self.assertEqual(set(SCOPES), normalize_scopes(["full"]))
        async with self.tenancy.tenant_session(self.tid) as s:
            before = await reset_branch(s, self.b1, None, actor="test", branch_name="Chilonzor")
            await s.commit()
        self.assertEqual((before.sales, before.kitchen_orders), (1, 1))
        self.assertEqual(await self.count("SELECT count(*) FROM sales"), 0)
        self.assertEqual(await self.count("SELECT count(*) FROM kitchen_orders"), 0)
        self.assertEqual(await self.count("SELECT count(*) FROM branches WHERE id = :b", b=self.b1), 1, "filialning o'zi qoladi")
        self.assertEqual(await self.count("SELECT count(*) FROM kitchen_tables"), 2)

    async def test_company_reset_products_and_full_with_kitchen_data(self):
        from apps.company import reset as company_reset

        closure = company_reset.fk_closure(company_reset.PRODUCT_TABLES)
        for t in ("kitchen_order_items", "kitchen_day_balances", "kitchen_product_settings", "cashback_rules", "product_expiry"):
            self.assertIn(t, closure, t)
        self.assertNotIn("companies", company_reset.full_tables())
        self.assertIn("kitchen_orders", company_reset.full_tables())
        self.assertNotIn("reset_audits", company_reset.full_tables())

        await self.settled_order()
        async with self.tenancy.tenant_session(self.tid) as s:
            await company_reset.reset_company(s, {"products"}, actor="test")   # sales ham qo'shiladi (FK)
            await s.commit()
        self.assertEqual(await self.count("SELECT count(*) FROM products"), 0)
        self.assertEqual(await self.count("SELECT count(*) FROM sales"), 0)
        self.assertEqual(await self.count("SELECT count(*) FROM kitchen_order_items"), 0)
        self.assertEqual(await self.count("SELECT count(*) FROM kitchen_orders"), 1, "buyurtma sarlavhasi qoladi, sotuvdan uzilgan")
        self.assertIsNone((await self.rows("SELECT sale_id FROM kitchen_orders LIMIT 1"))[0][0])
        self.assertEqual(await self.count("SELECT count(*) FROM users"), 7)
        # To'liq: hamma jadval (oshxona bilan) bo'shaydi, kompaniya qatori qoladi
        async with self.tenancy.tenant_session(self.tid) as s:
            await company_reset.reset_company(s, {"full"}, actor="test")
            await s.commit()
        for table in ("kitchen_orders", "kitchen_halls", "kitchen_days", "users", "branches", "customers", "cashback_rules"):
            self.assertEqual(await self.count(f"SELECT count(*) FROM {table}"), 0, table)
        self.assertEqual(await self.count("SELECT count(*) FROM companies"), 1)
        self.assertGreaterEqual(await self.count("SELECT count(*) FROM reset_audits"), 2, "audit qoladi")


for _name in [n for n in dir(M.KitchenV2OrdersTests) if n.startswith("test_")]:
    setattr(ResetKitchenTests, _name, None)


if __name__ == "__main__":
    unittest.main()
