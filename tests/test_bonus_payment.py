"""Kashbek bonusi bilan to'lash (to'lov turi BONUS) — real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_bonus_payment.py' -v

Tekshiriladi: BONUS qatori mijoz bonusidan yechiladi (SPEND manfiy, balans, 1C navbati BONUS + sotuv payloadida
`bonus_paid`, qator kassasiz); bonus bilan to'langan qismga kashbek hisoblanmaydi; rad etishlar — mijozsiz,
o'chirilgan, chekdan oshgan, foiz chegarasi, balans yetmasa 409 (sotuv yozilmaydi); storno — bonus qaytadi,
hisoblangan kashbek qaytarib olinadi; qaytarishda BONUS qatori pulsiz bonusga qaytadi, qaytarish bekor qilinsa
yana yechiladi (balans yetmasa — rad); tahrirda BONUS o'zgartirilmaydi; katalog `settings`; admin sahifa va
sozlama formasi; mobil `/mobile/cashback` javobida `pay` va sotuv havolasi.
"""
import unittest
from decimal import Decimal
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy import select, text

from tests import test_cashback_pull as M
from tests.test_customer_payments_page import req

D = Decimal


class BonusPaymentTests(M.CashbackPullTests):
    async def seed_bonus(self, balance="30000", rule_percent="5"):
        """Ota seed (kompaniya, F-01/K-01, F-02/K-02, mijoz C-1) + tovar P-1, mijoz bonusi, 5% ALL qoidasi."""
        from apps.cashback.models import CashbackRule
        from apps.customer.models import Customer
        from apps.product.models import Product

        await self.seed()
        async with self.Session() as s:
            product = Product(name="Non", company_id=self.company_id, external_id="P-1")
            s.add(product)
            if rule_percent:
                s.add(CashbackRule(name="Hammaga 5%", company_id=self.company_id, scope="ALL", percent=D(rule_percent)))
            await s.execute(text("UPDATE customers SET bonus_balance = :b WHERE id = :i"), {"b": D(balance), "i": self.customer_id})
            await s.flush()
            self.product_id = product.id
            await s.commit()

    def sale_data(self, ext, total="100000", bonus="20000", cash=None, customer=True, **extra):
        from apps.sale.schemas import SaleCreate

        total_d = D(total)
        payments = []
        if bonus and D(bonus) > 0:
            payments.append({"payment_type": "BONUS", "amount": str(bonus)})
        cash_d = D(cash) if cash is not None else total_d - (D(bonus) if bonus else D("0"))
        if cash_d > 0:
            payments.append({"payment_type": "CASH", "amount": str(cash_d), "cashbox_id": self.k1})
        return SaleCreate(**{
            "external_id": ext, "branch_id": self.b1, "cashbox_id": self.k1,
            "customer_id": self.customer_id if customer else None,
            "items": [{"product_id": self.product_id, "quantity": "1", "price": str(total), "amount": str(total)}],
            "payments": payments, "total_amount": str(total), "discount_amount": "0", **extra})

    async def create(self, data, accrue=True):
        from apps.cashback.service import accrue_after_sale
        from apps.sale.services import create_sale_idempotent

        async with self.Session() as s:
            sale, created = await create_sale_idempotent(s, data, cashier_id=None, company_id=self.company_id)
            await s.commit()
            if accrue:
                await accrue_after_sale(s, sale)
            return sale

    async def balance(self):
        return (await self.rows("SELECT bonus_balance FROM customers WHERE id = :i", i=self.customer_id))[0][0]

    async def exec_sql(self, sql, **params):
        async with self.eng.begin() as conn:
            await conn.execute(text(sql), params)

    async def bonus_rows(self):
        return [tuple(r) for r in await self.rows(
            "SELECT kind, amount, external_id FROM customer_bonus_transactions ORDER BY id")]

    async def test_bonus_spends_balance_and_cashback_skips_bonus_part(self):
        import json

        await self.schema()
        await self.seed_bonus()
        sale = await self.create(self.sale_data("S-1"))
        # 80 000 naqd + 20 000 bonus: SPEND −20 000, keyin 5% kashbek faqat 80 000 dan = 4 000
        self.assertEqual(await self.bonus_rows(), [("SPEND", D("-20000.00"), "CBS-S-1"), ("ACCRUAL", D("4000.00"), "CB-S-1")])
        self.assertEqual(await self.balance(), D("14000.00"))
        pays = await self.rows("SELECT payment_type, amount, cashbox_id FROM payments WHERE sale_id = :i ORDER BY id", i=sale.id)
        self.assertEqual([tuple(p) for p in pays], [("BONUS", D("20000.00"), None), ("CASH", D("80000.00"), self.k1)])
        # Mijoz qarzi: to'liq to'langan (bonus ham to'lov) — balans o'zgarmaydi
        self.assertEqual((await self.rows("SELECT balance FROM customers WHERE id = :i", i=self.customer_id))[0][0], D("-100000.00"))
        # 1C: sotuv payloadida BONUS qatori kassasiz + bonus_paid; BONUS navbatida SPEND va ACCRUAL
        q = await self.rows("SELECT entity_type, payload FROM sync_queue ORDER BY id")
        sale_payload = json.loads([p for t, p in q if t == "SALE"][0])
        self.assertEqual(sale_payload["bonus_paid"], "20000.00")
        bonus_leg = [p for p in sale_payload["payments"] if p["payment_type"] == "BONUS"][0]
        self.assertEqual((bonus_leg["cashbox_id"], bonus_leg["cashbox_external_id"]), (None, None))
        kinds = [json.loads(p)["kind"] for t, p in q if t == "BONUS"]
        self.assertEqual(kinds, ["SPEND", "ACCRUAL"])
        self.assertEqual(json.loads([p for t, p in q if t == "BONUS"][0])["amount"], "-20000.00")
        # Idempotent: o'sha sotuv qayta kelsa hech narsa o'zgarmaydi
        await self.create(self.sale_data("S-1"))
        self.assertEqual(await self.balance(), D("14000.00"))
        # Butun chek bonusdan: 14 000 lik chek — naqd 0, kashbek 0
        await self.create(self.sale_data("S-2", total="14000", bonus="14000"))
        self.assertEqual(await self.balance(), D("0.00"))
        self.assertEqual([r[0] for r in await self.bonus_rows()], ["SPEND", "ACCRUAL", "SPEND"])

    async def test_rejections_leave_no_trace(self):
        from apps.cashback import payment as bonus_pay

        await self.schema()
        await self.seed_bonus()

        async def refused(data, status, code):
            with self.assertRaises(HTTPException) as cm:
                await self.create(data, accrue=False)
            self.assertEqual(cm.exception.status_code, status)
            self.assertEqual(cm.exception.detail["code"], code)
            return cm.exception.detail

        await refused(self.sale_data("S-N", customer=False), 400, "BONUS_NEEDS_CUSTOMER")
        await refused(self.sale_data("S-T", total="10000", bonus="20000", cash="0"), 400, "BONUS_EXCEEDS_TOTAL")
        d = await refused(self.sale_data("S-B", bonus="30001", cash="69999"), 409, "BONUS_INSUFFICIENT")
        self.assertEqual((d["details"]["balance"], d["details"]["requested"]), ("30000.00", "30001.00"))
        # Foiz chegarasi: 10% → 100 000 lik chekda ko'pi bilan 10 000
        await self.exec_sql("UPDATE companies SET bonus_pay_max_percent = 10 WHERE id = :i", i=self.company_id)
        d = await refused(self.sale_data("S-L"), 400, "BONUS_LIMIT_EXCEEDED")
        self.assertEqual(d["details"]["limit"], "10000.00")
        await self.create(self.sale_data("S-OK", bonus="10000", cash="90000"), accrue=False)
        # O'chirilgan
        await self.exec_sql("UPDATE companies SET bonus_pay_enabled = FALSE, bonus_pay_max_percent = 0 WHERE id = :i", i=self.company_id)
        await refused(self.sale_data("S-D"), 400, "BONUS_PAY_DISABLED")
        async with self.Session() as s:
            self.assertEqual(await bonus_pay.settings(s, self.company_id), {"enabled": False, "max_percent": 0})
        # Rad etilganlardan sotuv ham, bonus harakati ham qolmagan
        exts = [r[0] for r in await self.rows("SELECT external_id FROM sales ORDER BY id")]
        self.assertEqual(exts, ["S-OK"])
        self.assertEqual(await self.balance(), D("20000.00"))
        # Bonussiz oddiy sotuv o'chirilgan holda ham avvalgidek o'tadi
        await self.create(self.sale_data("S-P", bonus="0", cash="100000"), accrue=False)
        self.assertEqual(await self.balance(), D("20000.00"))

    async def test_cancel_sale_refunds_bonus_and_revokes_cashback(self):
        from apps.sale.models import Sale
        from apps.sale.services import cancel_sale

        await self.schema()
        await self.seed_bonus()
        sale = await self.create(self.sale_data("S-1"))
        self.assertEqual(await self.balance(), D("14000.00"))
        async with self.Session() as s:
            locked = (await s.execute(select(Sale).where(Sale.id == sale.id))).scalar_one()
            snap = await cancel_sale(s, locked, cancelled_by="admin", reason="test", company_id=self.company_id)
            await s.commit()
        self.assertEqual((snap["bonus_refunded"], snap["bonus_revoked"]), (D("20000.00"), D("4000.00")))
        self.assertEqual(await self.balance(), D("30000.00"))
        rows = await self.bonus_rows()
        self.assertEqual(rows[2:], [("CORRECTION", D("20000.00"), "CBX-S-1"), ("CORRECTION", D("-4000.00"), "CBV-S-1")])
        self.assertIn("BONUS", [r["payment_type"].value for r in snap["reversed_payments"]])
        # Takror storno — hech narsa o'zgarmaydi
        async with self.Session() as s:
            locked = (await s.execute(select(Sale).where(Sale.id == sale.id))).scalar_one()
            snap2 = await cancel_sale(s, locked, cancelled_by="admin", company_id=self.company_id)
            await s.commit()
        self.assertTrue(snap2["already_cancelled"])
        self.assertEqual(await self.balance(), D("30000.00"))
        # Kashbek allaqachon sarflangan bo'lsa — balansdagi qismi qaytarib olinadi, manfiyga tushmaydi
        sale2 = await self.create(self.sale_data("S-2", total="50000", bonus="30000", cash="20000"))   # bonus 0, kashbek 1 000
        self.assertEqual(await self.balance(), D("1000.00"))
        await self.create(self.sale_data("S-3", total="1000", bonus="1000"), accrue=False)              # kashbek sarflandi
        self.assertEqual(await self.balance(), D("0.00"))
        async with self.Session() as s:
            locked = (await s.execute(select(Sale).where(Sale.id == sale2.id))).scalar_one()
            snap3 = await cancel_sale(s, locked, cancelled_by="admin", company_id=self.company_id)
            await s.commit()
        self.assertEqual((snap3["bonus_refunded"], snap3["bonus_revoked"]), (D("30000.00"), D("1000.00")))
        self.assertEqual(await self.balance(), D("29000.00"))

    async def test_return_to_bonus_and_cancel_return(self):
        from apps.sale.models import SaleReturn
        from apps.sale.schemas import ReturnCreate
        from apps.sale.services import ReturnCancelError, cancel_return, create_return_idempotent

        await self.schema()
        await self.seed_bonus(rule_percent="")
        sale = await self.create(self.sale_data("S-1"), accrue=False)
        self.assertEqual(await self.balance(), D("10000.00"))
        ret = ReturnCreate(external_id="R-1", sale_id=sale.id, total_amount="20000", discount_amount="0",
                           items=[{"product_id": self.product_id, "quantity": "0.2", "price": "100000", "amount": "20000"}],
                           payments=[{"payment_type": "BONUS", "amount": "20000"}])
        async with self.Session() as s:
            sale_return, created = await create_return_idempotent(s, ret, cashier_id=None, company_id=self.company_id)
            await s.commit()
        self.assertTrue(created)
        self.assertEqual(await self.balance(), D("30000.00"))
        self.assertEqual((await self.bonus_rows())[-1], ("CORRECTION", D("20000.00"), "CBR-R-1"))
        rp = await self.rows("SELECT payment_type, amount, cashbox_id FROM return_payments WHERE return_id = :i", i=sale_return.id)
        self.assertEqual([tuple(r) for r in rp], [("BONUS", D("20000.00"), None)])
        # Mijoz qarzi: pul berilmagan, qarz ham o'zgarmagan (bonusga qaytdi)
        self.assertEqual(sale_return.debt_amount, D("0"))
        # Qaytarish storno — bonus yana yechiladi
        async with self.Session() as s:
            r = (await s.execute(select(SaleReturn).where(SaleReturn.id == sale_return.id))).scalar_one()
            snap = await cancel_return(s, r, cancelled_by="admin", company_id=self.company_id)
            await s.commit()
        self.assertEqual(snap["bonus_reclaimed"], D("20000.00"))
        self.assertEqual(await self.balance(), D("10000.00"))
        # Balans yetmasa qaytarish bekor qilinmaydi
        ret2 = ReturnCreate(external_id="R-2", sale_id=sale.id, total_amount="20000", discount_amount="0",
                            items=[{"product_id": self.product_id, "quantity": "0.2", "price": "100000", "amount": "20000"}],
                            payments=[{"payment_type": "BONUS", "amount": "20000"}])
        async with self.Session() as s:
            sale_return2, _ = await create_return_idempotent(s, ret2, cashier_id=None, company_id=self.company_id)
            await s.commit()
        self.assertEqual(await self.balance(), D("30000.00"))
        await self.exec_sql("UPDATE customers SET bonus_balance = 5000 WHERE id = :i", i=self.customer_id)
        async with self.Session() as s:
            r = (await s.execute(select(SaleReturn).where(SaleReturn.id == sale_return2.id))).scalar_one()
            with self.assertRaises(ReturnCancelError):
                await cancel_return(s, r, cancelled_by="admin", company_id=self.company_id)
            await s.rollback()
        self.assertEqual((await self.rows("SELECT status FROM sale_returns WHERE id = :i", i=sale_return2.id))[0][0], "COMPLETED")

    async def test_update_sale_keeps_bonus_leg(self):
        from apps.sale.models import Sale
        from apps.sale.services import SaleUpdateError, update_sale

        await self.schema()
        await self.seed_bonus(rule_percent="")
        sale = await self.create(self.sale_data("S-1"), accrue=False)
        async with self.Session() as s:
            locked = (await s.execute(select(Sale).where(Sale.id == sale.id))).scalar_one()
            with self.assertRaises(SaleUpdateError):
                await update_sale(s, locked, {"payments": [{"payment_type": "CASH", "amount": "100000", "cashbox_id": self.k1}]},
                                  changed_by="admin", source="ADMIN")
            await s.rollback()
        self.assertEqual(await self.balance(), D("10000.00"))

    async def test_catalog_settings_admin_page_and_mobile(self):
        from apps.cashback import payment as bonus_pay
        from apps.retail_admin import di
        from apps.retail_admin.routes import cashback_page, cashback_settings
        from apps.user.models import UserType

        await self.schema()
        await self.seed_bonus()
        async with self.Session() as s:
            self.assertEqual(await bonus_pay.settings(s, self.company_id), {"enabled": True, "max_percent": 0})
            self.assertEqual(bonus_pay.max_bonus_for(D("100000"), 0), D("100000.00"))
            self.assertEqual(bonus_pay.max_bonus_for(D("100000"), 35), D("35000.00"))
        admin = SimpleNamespace(id=1, company_id=self.company_id, user_type=UserType.ADMIN, username="admin", branch_id=None)
        di._current_section.set("cashback")
        async with self.Session() as s:
            html = (await cashback_page(req("/retail-admin/cashback"), session=s, user=admin)).body.decode()
        for needle in ("Kassada kashbek bilan to‘lash", 'class="cb-pay-state on"', 'name="bonus_pay_max_percent"', "/retail-admin/cashback/settings",
                       'id="dlg-cb-pay"', "butun chekni"):
            self.assertIn(needle, html)
        async with self.Session() as s:
            loc = (await cashback_settings(req("/retail-admin/cashback"), bonus_pay_enabled="", bonus_pay_max_percent="30",
                                           session=s, user=admin)).headers["location"]
        self.assertIn("msg=", loc)
        async with self.Session() as s:
            self.assertEqual(await bonus_pay.settings(s, self.company_id), {"enabled": False, "max_percent": 30})
            html = (await cashback_page(req("/retail-admin/cashback"), session=s, user=admin)).body.decode()
            self.assertIn('class="cb-pay-state off"', html)
            loc = (await cashback_settings(req("/retail-admin/cashback"), bonus_pay_enabled="on", bonus_pay_max_percent="150",
                                           session=s, user=admin)).headers["location"]
        self.assertIn("err=", loc)
        async with self.Session() as s:
            loc = (await cashback_settings(req("/retail-admin/cashback"), bonus_pay_enabled="on", bonus_pay_max_percent="50",
                                           session=s, user=admin)).headers["location"]
            self.assertIn("msg=", loc)
        async with self.Session() as s:
            self.assertEqual(await bonus_pay.settings(s, self.company_id), {"enabled": True, "max_percent": 50})
        # Katalog: settings + mijozda bonus_balance
        from apps.sync.schemas import CatalogSettings, CatalogResponse
        from apps.customer.schemas import CustomerResponse
        self.assertEqual(CatalogSettings(bonus_pay_enabled=True, bonus_pay_max_percent=50).model_dump(),
                         {"bonus_pay_enabled": True, "bonus_pay_max_percent": 50,
                          "bonus_expiry_mode": "NONE", "bonus_expiry_value": 0, "bonus_expiry_unit": "DAY",
                          "debt_due_required": True,
                          "currency_sale": None})          # valyutada savdo: standart — yuborilmaydi (kassa «o'chiq» deb oladi)
        self.assertIn("settings", CatalogResponse.model_fields)
        self.assertIn("bonus_balance", CustomerResponse.model_fields)


for _name in [n for n in dir(M.CashbackPullTests) if n.startswith("test_")]:
    setattr(BonusPaymentTests, _name, None)


if __name__ == "__main__":
    unittest.main()
