"""Qarz to'lovi mijozsiz bo'lsa — xabar o'zbekcha va TO'LIQ bo'lsin (egasining talabi 2026-12-10).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \\
        uv run python -m unittest tests.test_sale_debt_message -v

Muammo: 1C `SALE_UPDATE` da `DEBT payment requires a customer` degan INGLIZCHA qator olardi — nima
qilish kerakligi tushunarsiz edi. Endi xabar o'zbekcha: qancha qarz, qaysi to'lov turlari bor va
uch yo'l (mijoz berish / to'lov turini almashtirish / qatorni olib tashlash). Eski inglizcha matn
kelsa ham `errors.explain_sync_error` uni o'zbekchaga o'giradi (1C kontrakti — kod saqlanadi).
"""
import unittest
from decimal import Decimal

from sqlalchemy import select

from tests import test_debt_due as B

D = Decimal


class DebtMessageUnitTests(unittest.TestCase):
    """Bazasiz: tarjima qatlami (apps/base/errors.py)."""

    def test_sync_line_is_translated_and_keeps_the_code(self):
        from apps.base import errors

        out = errors.explain_sync_error("S-17847981712711691-1: DEBT payment requires a customer")
        self.assertEqual(out["code"], "SALE_DEBT_NO_CUSTOMER")
        for needle in ("mijoz kerak", "DEBT", "customer_id", "CASH"):
            self.assertIn(needle, out["message"])
        self.assertEqual(out["raw"], "S-17847981712711691-1: DEBT payment requires a customer")

    def test_return_message_has_a_full_uzbek_explanation(self):
        from apps.base import errors

        text, code = errors.explain("DEBT return requires a customer", 400)
        self.assertEqual(code, "RETURN_DEBT_NO_CUSTOMER")
        for needle in ("mijoz", "qaytarish", "customer_id", "DEBT"):
            self.assertIn(needle, text)

    def test_unknown_english_is_still_passed_through(self):
        from apps.base import errors

        out = errors.explain_sync_error("something entirely unknown")
        self.assertEqual(out["code"], "REJECTED")


@unittest.skipUnless(B.TEST_POSTGRES_URL if hasattr(B, "TEST_POSTGRES_URL") else None,
                     "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class SaleUpdateDebtTests(B.DebtDueTests):
    # ota sinfning testlarini bu yerda qayta yurmaymiz — faqat o'z testimiz
    for _name in [n for n in dir(B.DebtDueTests) if n.startswith("test_")]:
        vars()[_name] = None
    del _name

    async def test_debt_without_customer_explains_in_uzbek(self):
        from apps.sale.models import Sale
        from apps.sale.services import SaleUpdateError, update_sale

        await self.create(self.sale_data("S-UPD", "50000", "50000"))     # to'liq naqd, mijoz bor
        async with self.Session() as s:
            sale = (await s.execute(select(Sale).where(Sale.external_id == "S-UPD"))).scalar_one()
            # mijozni olib tashlab, qarz qatorini qo'shamiz — rad etilishi kerak
            with self.assertRaises(SaleUpdateError) as caught:
                await update_sale(
                    s, sale,
                    {"clear_customer": True,
                     "payments": [{"payment_type": "CASH", "amount": D("30000"), "cashbox_id": self.k1},
                                  {"payment_type": "DEBT", "amount": D("20000"), "cashbox_id": self.k1}]},
                    changed_by="1C", source="1C", company_id=self.company_id)
        msg = str(caught.exception)
        for needle in ("S-UPD", "qarzga sotish uchun mijoz kerak", "20000",
                       "customer_id", "customer_external_id", "CASH", "olib tashlang"):
            self.assertIn(needle, msg)
        self.assertNotIn("requires a customer", msg)      # inglizcha qator qolmadi
