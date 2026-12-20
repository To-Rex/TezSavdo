"""Mijoz ilovasi: katalog va sevimlilar narxi — do'kon (filial) o'zi tanlanadi (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_mobile_catalog_prices.py' -v

2026-10-29: lola_market kabi kompaniyalarda narx FAQAT filial darajasida turadi; `GET /mobile/favorites`
narxni filialsiz qidirib bo'sh ro'yxat qaytarardi, `branch_id` siz katalog ham bo'sh edi. Endi do'kon
`default_branch_id` qoidasi bilan tanlanadi (so'rovdagi → oxirgi tanlangan → birinchi faol), sevimlilarda
istalgan filial narxi ham fallback. Aniq `branch_id` berilgan katalog avvalgidek qat'iy.
"""
import asyncio
import os
import unittest
import uuid
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class MobileCatalogPriceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {
            "CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
            "PYTHON_DOTENV_DISABLED": "1",
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401

        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases: list[str] = []
        # Markaziy baza + tenant (create_tenant: baza, migratsiya, companies qatori)
        control_url = await self.new_db("ctl")
        tenancy.rebind_control(control_url)
        await tenancy.ensure_control_schema()
        self.tenant = await tenancy.create_tenant("Lola Market", db_url=await self.new_db("tenant"))
        self.tid = self.tenant.id
        await self.seed()

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag: str) -> str:
        name = f"test_mcat_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    async def seed(self):
        """Filiallar 1, 2 (faol) va 3 (bloklangan). Narxlar: A — filial 1 (10 000) va 2 (12 000);
        B — faqat filial 2 (5 000); C — kompaniya darajasi (7 000); D — narxsiz; E — faqat bloklangan filial 3."""
        from apps.branch.models import Branch
        from apps.customer.control_models import CustomerAccount, CustomerCompanyLink, CustomerFavorite
        from apps.product.models import Price, Product

        async with self.tenancy.tenant_session(self.tid) as ts:
            b1 = Branch(name="Markaz", company_id=self.tid, external_id="F-01")
            b2 = Branch(name="Chilonzor", company_id=self.tid, external_id="F-02")
            b3 = Branch(name="Yopiq", company_id=self.tid, external_id="F-03", is_blocked=True)
            ts.add_all([b1, b2, b3])
            await ts.flush()
            prods = {k: Product(name=n, external_id=k, company_id=None) for k, n in
                     (("A", "Asal"), ("B", "Bulochka"), ("C", "Choy"), ("D", "Dori"), ("E", "Eski"))}
            ts.add_all(prods.values())
            await ts.flush()
            ts.add_all([
                Price(product_id=prods["A"].id, branch_id=b1.id, company_id=self.tid, price=Decimal("10000")),
                Price(product_id=prods["A"].id, branch_id=b2.id, company_id=self.tid, price=Decimal("12000")),
                Price(product_id=prods["B"].id, branch_id=b2.id, company_id=self.tid, price=Decimal("5000")),
                Price(product_id=prods["C"].id, branch_id=None, company_id=self.tid, price=Decimal("7000")),
                Price(product_id=prods["E"].id, branch_id=b3.id, company_id=self.tid, price=Decimal("1")),
            ])
            await ts.commit()
            self.b1, self.b2, self.b3 = b1.id, b2.id, b3.id
            self.pid = {k: p.id for k, p in prods.items()}

        async with self.tenancy.control_session() as cs:
            account = CustomerAccount(phone="+998901234567", name="Demo")
            cs.add(account)
            await cs.flush()
            cs.add(CustomerCompanyLink(account_id=account.id, tenant_id=self.tid, customer_id=1,
                                       last_branch_id=self.b2, status="ACTIVE"))
            for ext in ("A", "B", "D"):
                cs.add(CustomerFavorite(account_id=account.id, tenant_id=self.tid, product_external_id=ext))
            cs.add(CustomerFavorite(account_id=account.id, tenant_id=999, product_external_id="X"))  # yo'q kompaniya
            await cs.commit()
            self.account = account
            self.fav_ids = sorted(r[0] for r in (await cs.execute(
                text("SELECT id FROM customer_favorites WHERE account_id = :a"), {"a": account.id})).all())

    # ---- xizmat qatlami ----
    async def test_effective_prices_levels_and_fallback(self):
        from apps.customer import catalog_service as cs

        async with self.tenancy.tenant_session(self.tid) as ts:
            plain = await cs.effective_prices(ts, self.tid)                       # avvalgidek: faqat kompaniya/umumiy
            self.assertEqual(plain, {self.pid["C"]: Decimal("7000")})
            b1 = await cs.effective_prices(ts, self.tid, self.b1)                 # filial 1 + kompaniya
            self.assertEqual(b1, {self.pid["A"]: Decimal("10000"), self.pid["C"]: Decimal("7000")})
            fb = await cs.effective_prices_detailed(ts, self.tid, None, fallback_any_branch=True)
            self.assertEqual(fb[self.pid["A"]], (Decimal("10000"), self.b1))      # eng kichik filial id — barqaror
            self.assertEqual(fb[self.pid["B"]], (Decimal("5000"), self.b2))
            self.assertEqual(fb[self.pid["C"]], (Decimal("7000"), None))
            self.assertEqual(fb[self.pid["E"]], (Decimal("1"), self.b3))
            self.assertNotIn(self.pid["D"], fb)
            fb1 = await cs.effective_prices_detailed(ts, self.tid, self.b1, fallback_any_branch=True)
            self.assertEqual(fb1[self.pid["A"]], (Decimal("10000"), self.b1))     # tanlangan filial ustun
            self.assertEqual(fb1[self.pid["B"]], (Decimal("5000"), self.b2))      # faqat 2-filialda — fallback

    async def test_default_branch_rule(self):
        from apps.customer import catalog_service as cs

        async with self.tenancy.tenant_session(self.tid) as ts:
            self.assertEqual(await cs.default_branch_id(ts), self.b1)                                  # birinchi faol
            self.assertEqual(await cs.default_branch_id(ts, preferred=self.b2), self.b2)              # oxirgi tanlangan
            self.assertEqual(await cs.default_branch_id(ts, requested=self.b1, preferred=self.b2), self.b1)
            self.assertEqual(await cs.default_branch_id(ts, requested=999, preferred=self.b2), self.b2)  # noto'g'ri so'rov
            self.assertEqual(await cs.default_branch_id(ts, requested=self.b3), self.b1)              # bloklangan — yo'q
            self.assertEqual(await cs.default_branch_id(ts, preferred=self.b3), self.b1)

    # ---- API ----
    def _patched_account(self):
        from apps.customer import mobile_routes

        async def fake(session, authorization=None):
            return self.account
        return patch.object(mobile_routes, "account_by_token", fake)

    async def test_favorites_use_last_branch_and_fallback(self):
        from apps.customer.mobile_routes import list_favorites

        with self._patched_account():
            async with self.tenancy.control_session() as cs:
                r = await list_favorites(None, limit=300, before_id=None, branch_id=None, authorization="Bearer x", session=cs)
        by_ext = {f["product_external_id"]: f for f in r["favorites"]}
        self.assertEqual(set(by_ext), {"A", "B"})                          # D narxsiz, X — yo'q kompaniya
        self.assertEqual((by_ext["A"]["price"], by_ext["A"]["branch_id"]), (12000.0, self.b2))  # oxirgi tanlangan do'kon
        self.assertEqual((by_ext["B"]["price"], by_ext["B"]["branch_id"]), (5000.0, self.b2))
        self.assertEqual(by_ext["A"]["company_name"], "Lola Market")
        self.assertEqual([f["product_external_id"] for f in r["favorites"]], ["B", "A"])   # yangisi birinchi
        self.assertFalse(r["has_more"])
        self.assertEqual(r["last_id"], self.fav_ids[0])                     # kursor — eng eski sevimli yozuvi

        with self._patched_account():
            async with self.tenancy.control_session() as cs:
                r = await list_favorites(None, limit=300, before_id=None, branch_id=self.b1, authorization="Bearer x", session=cs)
        by_ext = {f["product_external_id"]: f for f in r["favorites"]}
        self.assertEqual((by_ext["A"]["price"], by_ext["A"]["branch_id"]), (10000.0, self.b1))  # so'ralgan do'kon
        self.assertEqual((by_ext["B"]["price"], by_ext["B"]["branch_id"]), (5000.0, self.b2))   # faqat 2-da — fallback

    async def test_catalog_picks_default_branch_when_none_given(self):
        from apps.customer.mobile_routes import company_catalog

        async def call(branch_id):
            with self._patched_account():
                async with self.tenancy.control_session() as cs:
                    return await company_catalog(self.tid, request=None, search=None, category_id=None, limit=100,
                                                 branch_id=branch_id, after_id=None, authorization="Bearer x", session=cs)

        r = await call(None)
        self.assertEqual(r["branch_id"], self.b2)                            # oxirgi tanlangan do'kon
        prices = {p["external_id"]: p["price"] for p in r["products"]}
        self.assertEqual(prices, {"A": 12000.0, "B": 5000.0, "C": 7000.0})
        self.assertEqual(sorted(r["favorites"]), ["A", "B", "D"])

        r = await call(self.b1)                                              # aniq do'kon — avvalgidek qat'iy
        self.assertEqual(r["branch_id"], self.b1)
        self.assertEqual({p["external_id"]: p["price"] for p in r["products"]}, {"A": 10000.0, "C": 7000.0})

    async def test_catalog_without_any_branch_falls_back_to_branch_prices(self):
        """Filiallar yo'q (o'chirilgan) bo'lsa ham filial darajasidagi narxlar ko'rinadi."""
        from apps.customer.mobile_routes import company_catalog

        async with self.tenancy.tenant_session(self.tid) as ts:
            await ts.execute(text("UPDATE branches SET deleted_at = now()"))
            await ts.commit()
        with self._patched_account():
            async with self.tenancy.control_session() as cs:
                r = await company_catalog(self.tid, request=None, search=None, category_id=None, limit=100,
                                          branch_id=None, after_id=None, authorization="Bearer x", session=cs)
        self.assertIsNone(r["branch_id"])
        self.assertEqual({p["external_id"]: p["price"] for p in r["products"]},
                         {"A": 10000.0, "B": 5000.0, "C": 7000.0, "E": 1.0})


if __name__ == "__main__":
    unittest.main()
