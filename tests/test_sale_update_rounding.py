"""1C `SALE_UPDATE` — naqd yaxlitlash 1 so'mdan kam bo'lsa rad ETILMASIN.

Egasining talabi (2026-12-11): tortma tovar 0,495 kg × 44 900 = 22 225,50,
kassa esa butun so'm oladi (to'lov 22 226). 1C to'lovlarni o'zgartirmay,
jami summani aniq yuborganda farq 0,50 bo'ladi — bu qaytim, xato emas.
Server bitta to'lov qatorini tuzatib, qaytimni yozadi; katta farq avvalgidek
rad etiladi.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \\
        uv run python -m unittest tests.test_sale_update_rounding -v
"""
import unittest
from decimal import Decimal

from sqlalchemy import select

from tests import test_debt_due as B

D = Decimal


@unittest.skipUnless(B.TEST_POSTGRES_URL if hasattr(B, "TEST_POSTGRES_URL") else None,
                     "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class SaleUpdateRoundingTests(B.DebtDueTests):
    for _name in [n for n in dir(B.DebtDueTests) if n.startswith("test_")]:
        vars()[_name] = None
    del _name

    WEIGHED = [{"product_id": None, "quantity": "0.495", "price": "44900", "amount": "22226",
                "discount": "0", "promo_discount": "0"}]
    EXACT = [{"product_id": None, "quantity": "0.495", "price": "44900", "amount": "22225.50",
              "discount": "0", "promo_discount": "0"}]

    async def test_half_som_cash_rounding_is_accepted_and_booked(self):
        from apps.sale.models import Payment, Sale
        from apps.sale.services import update_sale

        items = [dict(self.WEIGHED[0], product_id=self.product_id)]
        exact = [dict(self.EXACT[0], product_id=self.product_id)]
        await self.create(self.sale_data("S-CENT", "22226", "22226", items=items))
        async with self.Session() as s:
            sale = (await s.execute(select(Sale).where(Sale.external_id == "S-CENT"))).scalar_one()
            result = await update_sale(
                s, sale,
                {"total_amount": "22225.50", "items": exact,
                 "payments": [{"payment_type": "CASH", "amount": "22226", "cashbox_id": self.k1}]},
                changed_by="1C", source="1C", company_id=self.company_id)
            await s.commit()
        self.assertFalse(result.get("errors"))
        self.assertEqual(result["total_amount"], D("22225.50"))
        async with self.Session() as s:
            sale = (await s.execute(select(Sale).where(Sale.external_id == "S-CENT"))).scalar_one()
            paid = sum((D(p.amount) for p in (await s.execute(
                select(Payment).where(Payment.sale_id == sale.id))).scalars().all()), D("0"))
            self.assertEqual(sale.total_amount, D("22225.50"))
            self.assertEqual(paid, D("22225.50"))          # the leg carries the exact total
            self.assertEqual(sale.cash_received, D("22226"))   # what the customer handed over
            self.assertEqual(sale.change_amount, D("0.50"))    # the rounding came back
            # A repeated update from 1C must be a no-op, not add another 0.50.
            again = await update_sale(
                s, sale,
                {"total_amount": "22225.50", "items": exact,
                 "payments": [{"payment_type": "CASH", "amount": "22226", "cashbox_id": self.k1}]},
                changed_by="1C", source="1C", company_id=self.company_id)
            await s.commit()
            self.assertTrue(again["no_change"])
            self.assertEqual(sale.change_amount, D("0.50"))

    async def test_a_real_mismatch_is_still_refused(self):
        from apps.sale.models import Sale
        from apps.sale.services import SaleUpdateError, update_sale

        items = [dict(self.WEIGHED[0], product_id=self.product_id)]
        await self.create(self.sale_data("S-BAD", "22226", "22226", items=items))
        async with self.Session() as s:
            sale = (await s.execute(select(Sale).where(Sale.external_id == "S-BAD"))).scalar_one()
            with self.assertRaises(SaleUpdateError) as caught:
                await update_sale(
                    s, sale,
                    {"total_amount": "22225.50",
                     "items": [dict(self.EXACT[0], product_id=self.product_id)],
                     "payments": [{"payment_type": "CASH", "amount": "20000", "cashbox_id": self.k1}]},
                    changed_by="1C", source="1C", company_id=self.company_id)
        self.assertIn("teng emas", str(caught.exception))
