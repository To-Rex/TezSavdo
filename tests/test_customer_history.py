"""Mijoz harakatlari tarixi — `GET /customers/{id}/history` (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_customer_history.py' -v

Sotuv (qarzga) → qaytarish (qarzdan ayirib) → qarz to'lovi: tarix uchalasini yangisi birinchi beradi,
sotuv qatorida qaytarilgan miqdor, qaytarishda qarz/pul bo'linishi, to'lovda kassa; `kinds` va
`has_debt` filtrlari; `/customers/{id}/sales` da ham `returned_quantity` bor.
"""
import os
import unittest
import uuid
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class CustomerHistoryTests(unittest.IsolatedAsyncioTestCase):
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
        self.db = f"test_hist_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{self.db}"'))
        self.db_url = self.url.set(database=self.db).render_as_string(hide_password=False)
        await tenancy.migrate_database(self.db_url)
        self.eng = create_async_engine(self.db_url, poolclass=None)
        self.Session = async_sessionmaker(self.eng, expire_on_commit=False)
        await self.seed()

    async def asyncTearDown(self):
        await self.eng.dispose()
        await self.tenancy.dispose_all()
        async with self.admin.connect() as conn:
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{self.db}" WITH (FORCE)'))
        await self.admin.dispose()

    async def seed(self):
        """Qarzga sotuv 100 000 (5 × 20 000) → 2 dona (40 000) qarzdan ayirib qaytarildi → 20 000 qarz to'landi."""
        from apps.branch.models import Branch
        from apps.company.models import Company
        from apps.customer.models import Customer, CustomerTransactionType
        from apps.customer.services import record_customer_transaction
        from apps.product.models import Product
        from apps.sale.models import Cashbox, Payment, PaymentType, Sale, SaleItem
        from apps.sale.schemas import ReturnCreate
        from apps.sale.services import create_return_idempotent

        async with self.Session() as s:
            company = Company(name="Tarix Market")
            s.add(company)
            await s.flush()
            branch = Branch(name="Markaz", company_id=company.id, external_id="F-01")
            s.add(branch)
            await s.flush()
            cashbox = Cashbox(name="Kassa 1", external_id="K-01", branch_id=branch.id)
            product = Product(name="Non", company_id=company.id, external_id="76315")
            customer = Customer(name="Ali", external_id="C-1", company_id=company.id, balance=Decimal("-100000"))
            s.add_all([cashbox, product, customer])
            await s.flush()
            sale = Sale(external_id="S-1", total_amount=Decimal("100000"), customer_id=customer.id,
                        branch_id=branch.id, cashbox_id=cashbox.id)
            s.add(sale)
            await s.flush()
            s.add(SaleItem(sale_id=sale.id, product_id=product.id, quantity=Decimal("5"),
                           price=Decimal("20000"), amount=Decimal("100000")))
            s.add(Payment(sale_id=sale.id, payment_type=PaymentType.DEBT, amount=Decimal("100000"),
                          cashbox_id=cashbox.id))
            await s.execute(text(
                "INSERT INTO customer_transactions (customer_id, transaction_type, amount, currency, sale_id, created_at) "
                "VALUES (:c, 'SALE', 100000, 'UZS', :s, now())"), {"c": customer.id, "s": sale.id})
            await s.commit()
            self.company_id, self.customer_id, self.sale_id, self.product_id, self.cashbox_id = (
                company.id, customer.id, sale.id, product.id, cashbox.id)

        async with self.Session() as s:
            ret, _ = await create_return_idempotent(s, ReturnCreate(
                external_id="R-1", sale_id=self.sale_id, total_amount=40000, debt_amount=40000, reason="Sifatsiz",
                items=[{"product_id": self.product_id, "quantity": 2, "price": 20000, "amount": 40000}],
            ), cashier_id=None, company_id=self.company_id)
            await s.commit()
            self.return_id = ret.id

        async with self.Session() as s:
            from sqlalchemy import select
            customer = (await s.execute(select(Customer).where(Customer.id == self.customer_id))).scalar_one()
            tx = await record_customer_transaction(
                s, customer, transaction_type=CustomerTransactionType.PAYMENT, amount=Decimal("20000"),
                company_id=self.company_id, cashbox_id=self.cashbox_id, payment_type="CASH", note="Qisman to'lov")
            await s.commit()
            self.payment_id = tx.id

    def user(self, company_id=None):
        from apps.user.models import UserType
        return SimpleNamespace(company_id=company_id or self.company_id, user_type=UserType.ADMIN,
                               username="kassir", branch_id=None, id=1)

    async def history(self, **kw):
        from apps.customer.routes import list_customer_history

        params = dict(kinds=None, has_debt=None, date_from=None, date_to=None, skip=0, limit=100)
        params.update(kw)
        async with self.Session() as s:
            return await list_customer_history(self.customer_id, session=s, current_user=self.user(), **params)

    async def test_all_movements_newest_first_with_returned_quantities(self):
        got = await self.history()
        self.assertEqual([(e.kind, e.id) for e in got],
                         [("PAYMENT", self.payment_id), ("RETURN", self.return_id), ("SALE", self.sale_id)])
        pay, ret, sale = got
        self.assertEqual((pay.external_id, pay.total_amount, pay.paid_amount, pay.debt_amount, pay.payment_type,
                          pay.cashbox_external_id, pay.note),
                         (f"TX-{self.payment_id}", Decimal("20000"), Decimal("20000"), Decimal("0"), "CASH",
                          "K-01", "Qisman to'lov"))
        self.assertEqual((ret.external_id, ret.total_amount, ret.debt_amount, ret.paid_amount, ret.sale_id,
                          ret.sale_external_id, ret.note),
                         ("R-1", Decimal("40000"), Decimal("40000"), Decimal("0"), self.sale_id, "S-1", "Sifatsiz"))
        self.assertEqual([(i.product_external_id, i.quantity) for i in ret.items], [("76315", Decimal("2"))])
        self.assertEqual([p.payment_type.value for p in ret.payments], ["DEBT"])
        self.assertEqual((sale.external_id, sale.total_amount, sale.debt_amount, sale.paid_amount, sale.status),
                         ("S-1", Decimal("100000"), Decimal("100000"), Decimal("0"), "PARTIAL_RETURN"))
        self.assertEqual([(i.quantity, i.returned_quantity, i.product_external_id) for i in sale.items],
                         [(Decimal("5"), Decimal("2"), "76315")])
        self.assertEqual([(p.payment_type.value, p.cashbox_external_id) for p in sale.payments], [("DEBT", "K-01")])

    async def test_kind_and_debt_filters_and_paging(self):
        self.assertEqual([e.kind for e in await self.history(kinds="RETURN")], ["RETURN"])
        self.assertEqual([e.kind for e in await self.history(kinds="sale, payment")], ["PAYMENT", "SALE"])
        self.assertEqual([e.kind for e in await self.history(kinds="SALE", has_debt=True)], ["SALE"])
        self.assertEqual(await self.history(kinds="SALE", has_debt=False), [])
        self.assertEqual([e.kind for e in await self.history(skip=1, limit=1)], ["RETURN"])
        with self.assertRaises(HTTPException) as ctx:
            await self.history(kinds="SALE,BONUS")
        self.assertEqual(ctx.exception.status_code, 400)

    async def test_foreign_company_cannot_read(self):
        from apps.customer.routes import list_customer_history

        async with self.Session() as s:
            with self.assertRaises(HTTPException) as ctx:
                await list_customer_history(self.customer_id, session=s, current_user=self.user(self.company_id + 1),
                                            kinds=None, has_debt=None, date_from=None, date_to=None, skip=0, limit=100)
        self.assertEqual(ctx.exception.status_code, 404)

    async def test_summary_totals(self):
        from apps.customer.routes import get_customer_summary

        async with self.Session() as s:
            got = await get_customer_summary(self.customer_id, session=s, current_user=self.user())
        self.assertEqual((got.name, got.external_id, got.is_supplier, got.is_corporate), ("Ali", "C-1", False, False))
        # Qarzga 100 000 oldi, 40 000 qarzdan ayirib qaytardi, 20 000 to'ladi → qarz 40 000
        self.assertEqual((got.balance, got.debt, got.credit), (Decimal("-40000"), Decimal("40000"), Decimal("0")))
        self.assertEqual((got.sales_count, got.sales_total, got.sales_debt_total), (1, Decimal("100000"), Decimal("100000")))
        self.assertEqual((got.returns_count, got.returns_total, got.returns_debt_total), (1, Decimal("40000"), Decimal("40000")))
        self.assertEqual((got.payments_count, got.payments_total), (1, Decimal("20000")))
        self.assertIsNotNone(got.last_sale_at)
        self.assertIsNotNone(got.last_payment_at)
        with self.assertRaises(HTTPException) as ctx:
            async with self.Session() as s:
                await get_customer_summary(self.customer_id, session=s, current_user=self.user(self.company_id + 1))
        self.assertEqual(ctx.exception.status_code, 404)

    async def test_customer_sales_carry_returned_quantity(self):
        from apps.customer.routes import list_customer_sales

        async with self.Session() as s:
            sales = await list_customer_sales(self.customer_id, session=s, current_user=self.user(),
                                              has_debt=None, date_from=None, date_to=None, skip=0, limit=100)
        self.assertEqual([(i.quantity, i.returned_quantity) for i in sales[0].items], [(Decimal("5"), Decimal("2"))])


if __name__ == "__main__":
    unittest.main()
