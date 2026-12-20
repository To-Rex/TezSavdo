"""Kashbek qoidasi mijoz turi bo'yicha (jismoniy / korporativ / hamma) — real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_cashback_kind.py' -v

Tekshiriladi: `rule_applies_to`/`active_rules(customer_kind=)`; sotuvda bonus mijoz turiga mos qoidalardan
(jismoniy — ALL + INDIVIDUAL; korporativ — ALL + CORPORATE); eski qoidalar (ALL) avvalgidek hammaga; admin forma
`customer_kind` bilan yaratadi va noto'g'ri qiymatni rad etadi; `GET /cashback/rules?customer_kind=` filtri.
"""
import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from tests import test_cashback_pull as M

D = Decimal


class RuleKindUnitTests(unittest.TestCase):
    def test_rule_applies_to(self):
        from apps.cashback.service import rule_applies_to

        r = lambda k: SimpleNamespace(customer_kind=k)  # noqa: E731
        self.assertTrue(rule_applies_to(r("ALL"), "INDIVIDUAL") and rule_applies_to(r(None), "CORPORATE"))
        self.assertTrue(rule_applies_to(r("INDIVIDUAL"), "INDIVIDUAL") and rule_applies_to(r("CORPORATE"), "CORPORATE"))
        self.assertFalse(rule_applies_to(r("INDIVIDUAL"), "CORPORATE") or rule_applies_to(r("CORPORATE"), "INDIVIDUAL"))
        self.assertTrue(rule_applies_to(r("corporate"), "CORPORATE"))
        self.assertTrue(rule_applies_to(r("CORPORATE"), None))           # tur berilmasa — hamma faol qoidalar


class CashbackKindTests(M.CashbackPullTests):
    async def seed_kind_rules(self):
        from apps.cashback.models import CashbackRule

        await self.seed()
        async with self.Session() as s:
            from apps.product.models import Product
            product = Product(name="Non", company_id=self.company_id, external_id="P-1")
            s.add(product)
            s.add_all([
                CashbackRule(name="Hammaga 2%", company_id=self.company_id, scope="ALL", percent=D("2")),              # eski/ALL
                CashbackRule(name="Jismoniy 5%", company_id=self.company_id, scope="ALL", percent=D("5"), customer_kind="INDIVIDUAL"),
                CashbackRule(name="Korporativ 10%", company_id=self.company_id, scope="ALL", percent=D("10"), customer_kind="CORPORATE"),
            ])
            await s.commit()
            self.product_id = product.id

    async def sale_bonus(self, ext, kind):
        """Sotuv 100 000 → mijoz turi `kind` deb hisoblanganda qancha bonus yoziladi."""
        from apps.cashback import service
        from apps.sale.models import Payment, PaymentType, Sale, SaleItem

        async with self.Session() as s:
            sale = Sale(external_id=ext, total_amount=D("100000"), customer_id=self.customer_id, branch_id=self.b1, cashbox_id=self.k1)
            s.add(sale)
            await s.flush()
            s.add(SaleItem(sale_id=sale.id, product_id=self.product_id, quantity=D("1"), price=D("100000"), amount=D("100000")))
            s.add(Payment(sale_id=sale.id, payment_type=PaymentType.CASH, amount=D("100000"), cashbox_id=self.k1))
            await s.commit()

            async def fake_kind(customer_id, tenant_id=None):
                return kind
            with patch.object(service, "resolve_customer_kind", fake_kind):
                return await service.accrue_after_sale(s, sale)

    async def test_bonus_follows_customer_kind(self):
        from apps.cashback.service import active_rules

        await self.schema()
        await self.seed_kind_rules()
        async with self.Session() as s:
            self.assertEqual([r.name for r in await active_rules(s, self.b1, customer_kind="INDIVIDUAL")], ["Hammaga 2%", "Jismoniy 5%"])
            self.assertEqual([r.name for r in await active_rules(s, self.b1, customer_kind="CORPORATE")], ["Hammaga 2%", "Korporativ 10%"])
            self.assertEqual(len(await active_rules(s, self.b1)), 3)
        # ALL qoidalar savat bo'yicha eng kattasi olinadi: jismoniy 5%, korporativ 10%
        self.assertEqual(await self.sale_bonus("S-IND", "INDIVIDUAL"), D("5000.00"))
        self.assertEqual(await self.sale_bonus("S-CORP", "CORPORATE"), D("10000.00"))
        self.assertEqual((await self.rows("SELECT bonus_balance FROM customers WHERE id = :c", c=self.customer_id))[0][0], D("15000"))
        # Markaziy baza yo'q (bog'lanish yo'q) — jismoniy deb olinadi
        from apps.cashback.service import resolve_customer_kind
        self.assertEqual(await resolve_customer_kind(self.customer_id), "INDIVIDUAL")

    async def test_admin_form_and_rules_api(self):
        from apps.cashback.routes import list_cashback_rules
        from apps.retail_admin.routes import cashback_create
        from apps.user.models import UserType

        await self.schema()
        await self.seed_kind_rules()
        admin = SimpleNamespace(id=1, company_id=self.company_id, user_type=UserType.ADMIN, username="admin", branch_id=None)

        async def create(**kw):
            params = dict(name="Yangi", scope="ALL", branch_id="", category_id="", product_external_id="", min_qty="", min_amount="",
                          percent="3", fixed_amount="", starts_at="", ends_at="", is_active="1", customer_kind="ALL")
            params.update(kw)
            async with self.Session() as s:
                return (await cashback_create(session=s, user=admin, **params)).headers["location"]
        self.assertIn("msg=", await create(name="Korp 7%", percent="7", customer_kind="corporate"))
        self.assertIn("err=", await create(name="Xato", customer_kind="VIP"))
        rows = await self.rows("SELECT name, customer_kind FROM cashback_rules ORDER BY id")
        self.assertEqual([tuple(r) for r in rows][-1], ("Korp 7%", "CORPORATE"))
        self.assertEqual(len(rows), 4)
        async with self.Session() as s:
            corp = await list_cashback_rules(session=s, current_user=self.user(), is_active=None, branch_id=None, customer_kind="CORPORATE")
            ind = await list_cashback_rules(session=s, current_user=self.user(), is_active=None, branch_id=None, customer_kind="individual")
            every = await list_cashback_rules(session=s, current_user=self.user(), is_active=None, branch_id=None, customer_kind=None)
        self.assertEqual([r.name for r in corp], ["Hammaga 2%", "Korporativ 10%", "Korp 7%"])
        self.assertEqual([r.name for r in ind], ["Hammaga 2%", "Jismoniy 5%"])
        self.assertEqual([(r.name, r.customer_kind) for r in every][:2], [("Hammaga 2%", "ALL"), ("Jismoniy 5%", "INDIVIDUAL")])
        # Admin sahifa: ustun va forma tanlovi
        from apps.retail_admin import di
        from apps.retail_admin.routes import cashback_page
        from tests.test_customer_payments_page import req
        di._current_section.set("cashback")
        async with self.Session() as s:
            html = (await cashback_page(req("/retail-admin/cashback"), session=s, user=admin)).body.decode()
        for needle in ('name="customer_kind"', 'class="cb-kindb CORPORATE"', 'class="cb-kindb INDIVIDUAL"', 'class="cb-kindb ALL"',
                       'id="dlg-cb-new"', 'id="dlg-cb-edit"', "/retail-admin/cashback/create", 'data-customer_kind="CORPORATE"'):
            self.assertIn(needle, html)
        # Filtrlar: faqat korporativ / qidiruv
        async with self.Session() as s:
            html_k = (await cashback_page(req("/retail-admin/cashback", "kind=CORPORATE"), session=s, user=admin)).body.decode()
            html_q = (await cashback_page(req("/retail-admin/cashback", "q=jismoniy"), session=s, user=admin)).body.decode()
        self.assertEqual(html_k.count('<article class="cb-rule'), 2)      # Korporativ 10%, Korp 7%
        self.assertEqual(html_q.count('<article class="cb-rule'), 1)
        # Tahrirlash: foiz, tur, nom o'zgaradi; noto'g'ri — rad, qoida o'zgarmaydi
        from apps.retail_admin.routes import cashback_update
        rid = rows[-1][0] if len(rows[-1]) > 2 else (await self.rows("SELECT id FROM cashback_rules ORDER BY id DESC LIMIT 1"))[0][0]
        async def update(**kw):
            params = dict(name="Korp 8%", scope="ALL", branch_id="", category_id="", product_external_id="", min_qty="", min_amount="1000",
                          percent="8", fixed_amount="", starts_at="", ends_at="", is_active="", customer_kind="INDIVIDUAL")
            params.update(kw)
            async with self.Session() as s:
                return (await cashback_update(rid, session=s, user=admin, **params)).headers["location"]
        self.assertIn("msg=", await update())
        self.assertEqual(tuple((await self.rows("SELECT name, percent, customer_kind, is_active, min_amount FROM cashback_rules WHERE id = :i", i=rid))[0]),
                         ("Korp 8%", D("8.00"), "INDIVIDUAL", False, D("1000.00")))
        self.assertIn("err=", await update(percent="", fixed_amount=""))
        self.assertEqual((await self.rows("SELECT percent FROM cashback_rules WHERE id = :i", i=rid))[0][0], D("8.00"))
        self.assertIn("err=", await update(scope="CATEGORY", category_id=""))
        async with self.Session() as s:
            resp = await cashback_update(999999, session=s, user=admin, name="x", scope="ALL", branch_id="", category_id="", product_external_id="",
                                         min_qty="", min_amount="", percent="1", fixed_amount="", starts_at="", ends_at="", is_active="1", customer_kind="ALL")
        self.assertIn("topilmadi", resp.headers["location"].replace("%20", " "))


for _name in [n for n in dir(M.CashbackPullTests) if n.startswith("test_")]:
    setattr(CashbackKindTests, _name, None)


if __name__ == "__main__":
    unittest.main()
