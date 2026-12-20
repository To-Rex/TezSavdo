"""Qaytarishda mijoz qarzi bilan hisob-kitob (`debt_amount` / `paid_amount`) — real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_returns_debt.py' -v

Ssenariylar (sotuv: 100 000 qarzga, mijoz balansi −100 000; 40 000 qaytariladi):
  - eski kassa (tanlov yo'q): avvalgidek shu sotuvdan qolgan qarz yopiladi — debt_amount 40 000;
  - kassir «qarzdan ayirish» (debt_amount 40 000): qarz kamayadi, payments[] da DEBT qatori paydo bo'ladi;
  - kassir «pul berish» (debt_amount 0): qarzga tegilmaydi, paid_amount 40 000;
  - aralash: qarzi 25 000 qolgan mijoz — 25 000 qarzdan, 15 000 pul;
  - payments[] da DEBT qatori (debt_amount'siz) — shu ham aniq tanlov;
  - xatolar (400, hech narsa yozilmaydi): qarzdan ko'p, mijozsiz sotuvda qarz, yig'indi mos emas;
  - 1C navbati payload'i va ReturnResponse ikkala maydonni oladi;
  - migratsiya: eski qaytarishlarning debt_amount'i RETURN tranzaksiyasidan to'ldiriladi.
"""
import asyncio
import json
import os
import unittest
import uuid
from decimal import Decimal
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")
BEFORE_DEBT_COLUMN = "ii3f9a0b1c2d"


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class ReturnDebtTests(unittest.IsolatedAsyncioTestCase):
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
        self.db = f"test_ret_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{self.db}"'))
        self.db_url = self.url.set(database=self.db).render_as_string(hide_password=False)
        self.eng = None

    async def asyncTearDown(self):
        if self.eng is not None:
            await self.eng.dispose()
        await self.tenancy.dispose_all()
        async with self.admin.connect() as conn:
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{self.db}" WITH (FORCE)'))
        await self.admin.dispose()

    # ---- yordamchilar ----
    async def schema(self, revision: str | None = None):
        if revision:
            from alembic import command
            await asyncio.to_thread(command.upgrade, self.tenancy._alembic_config_for(self.db_url), revision)
            # Prod'dagi kabi: runtime kafolati keyingi ODDIY ustunlarni (RUNTIME_COLUMNS) migratsiyadan
            # oldin qo'shib qo'yadi — ORM bilan seed qilish yangi ustunlar paydo bo'lganda ham ishlaydi
            eng = create_async_engine(self.db_url, poolclass=None)
            try:
                await self.tenancy.ensure_runtime_columns(eng)
            finally:
                await eng.dispose()
        else:
            await self.tenancy.migrate_database(self.db_url)
        self.eng = create_async_engine(self.db_url, poolclass=None)
        self.Session = async_sessionmaker(self.eng, expire_on_commit=False)

    async def seed(self, *, balance=Decimal("-100000"), with_customer=True):
        """Sotuv 100 000 (5 × 20 000) — mijozga qarzga; mijoz balansi `balance`."""
        from apps.company.models import Company
        from apps.product.models import Product
        from apps.customer.models import Customer
        from apps.sale.models import Payment, PaymentType, Sale, SaleItem

        async with self.Session() as s:
            company = Company(name="Test Market")
            s.add(company)
            await s.flush()
            product = Product(name="Non", company_id=company.id)
            s.add(product)
            customer = None
            if with_customer:
                customer = Customer(name="Ali", balance=balance)
                s.add(customer)
            await s.flush()
            sale = Sale(external_id="S-1", total_amount=Decimal("100000"),
                        customer_id=customer.id if customer else None)
            s.add(sale)
            await s.flush()
            s.add(SaleItem(sale_id=sale.id, product_id=product.id, quantity=Decimal("5"),
                           price=Decimal("20000"), amount=Decimal("100000")))
            s.add(Payment(sale_id=sale.id, payment_type=PaymentType.DEBT if customer else PaymentType.CASH,
                          amount=Decimal("100000")))
            if customer:
                # Xom SQL: eski revizionda (migratsiya testi) ORM dagi yangi ustunlar hali yo'q
                await s.execute(text(
                    "INSERT INTO customer_transactions (customer_id, transaction_type, amount, currency, sale_id, created_at) "
                    "VALUES (:c, 'SALE', 100000, 'UZS', :s, now())"), {"c": customer.id, "s": sale.id})
            await s.commit()
            self.sale_id, self.product_id = sale.id, product.id
            self.customer_id = customer.id if customer else None

    def payload(self, external_id="R-1", total=40000, debt_amount=None, payments=None):
        from apps.sale.schemas import ReturnCreate

        body = {
            "external_id": external_id, "sale_id": self.sale_id, "total_amount": total,
            "items": [{"product_id": self.product_id, "quantity": 2, "price": 20000, "amount": total}],
            "payments": payments or [],
        }
        if debt_amount is not None:
            body["debt_amount"] = debt_amount
        return ReturnCreate(**body)

    async def do_return(self, data):
        from apps.sale.services import create_return_idempotent

        async with self.Session() as s:
            ret, created = await create_return_idempotent(s, data, cashier_id=None, company_id=None)
            await s.commit()
            return ret

    async def fail_return(self, data, code: str):
        from apps.base.errors import explain

        with self.assertRaises(HTTPException) as ctx:
            await self.do_return(data)
        msg, got = explain(ctx.exception.detail, ctx.exception.status_code)
        self.assertEqual((ctx.exception.status_code, got), (400, code), msg)

    async def one(self, sql: str, **params):
        async with self.eng.connect() as conn:
            return (await conn.execute(text(sql), params)).first()

    async def rows(self, sql: str, **params):
        async with self.eng.connect() as conn:
            return (await conn.execute(text(sql), params)).all()

    async def execute(self, sql: str, **params) -> None:
        async with self.eng.begin() as conn:
            await conn.execute(text(sql), params)

    async def balance(self) -> Decimal:
        return (await self.one("SELECT balance FROM customers WHERE id = :id", id=self.customer_id))[0]

    async def saved(self, external_id="R-1"):
        return await self.one("SELECT total_amount, debt_amount FROM sale_returns WHERE external_id = :e", e=external_id)

    async def return_payments(self, external_id="R-1"):
        return await self.rows(
            "SELECT p.payment_type, p.amount, p.cashbox_id FROM return_payments p "
            "JOIN sale_returns r ON r.id = p.return_id WHERE r.external_id = :e ORDER BY p.id", e=external_id)

    # ---- ssenariylar ----
    async def test_legacy_no_choice_closes_this_sales_debt_as_before(self):
        await self.schema()
        await self.seed()
        ret = await self.do_return(self.payload(payments=[{"payment_type": "CASH", "amount": 40000}]))
        self.assertEqual((ret.debt_amount, ret.paid_amount), (Decimal("40000"), Decimal("0")))
        self.assertEqual(await self.balance(), Decimal("-60000"))
        self.assertEqual(await self.saved(), (Decimal("40000"), Decimal("40000")))
        # Kassa «CASH 40 000 qaytarildi» deb yuborgan, server esa qarzni yopdi — yozuv haqiqatga
        # moslanadi: pul qatori yo'qoladi, DEBT 40 000 qoladi (1C «pul berildi» deb o'qimasin)
        self.assertEqual([(p[0], p[1]) for p in await self.return_payments()], [("DEBT", Decimal("40000"))])
        tx = await self.rows("SELECT transaction_type, amount FROM customer_transactions WHERE sale_id = :s ORDER BY id",
                             s=self.sale_id)
        self.assertEqual(tx, [("SALE", Decimal("100000")), ("RETURN", Decimal("40000"))])

    async def test_legacy_partial_debt_trims_money_lines(self):
        """Eski kassa: sotuvdan 25 000 qarz qolgan, 40 000 qaytarildi, kassa CASH 40 000 deb yubordi →
        25 000 qarzdan, 15 000 pul: payments[] = [CASH 15 000, DEBT 25 000]."""
        await self.schema()
        await self.seed()
        await self.execute("INSERT INTO customer_transactions (customer_id, transaction_type, amount, currency, sale_id, created_at) "
                           "VALUES (:c, 'PAYMENT', 75000, 'UZS', :s, now())", c=self.customer_id, s=self.sale_id)
        await self.execute("UPDATE customers SET balance = -25000 WHERE id = :c", c=self.customer_id)
        ret = await self.do_return(self.payload(payments=[{"payment_type": "CASH", "amount": 40000}]))
        self.assertEqual((ret.debt_amount, ret.paid_amount), (Decimal("25000"), Decimal("15000")))
        self.assertEqual([(p[0], p[1]) for p in await self.return_payments()],
                         [("CASH", Decimal("15000")), ("DEBT", Decimal("25000"))])
        self.assertEqual(await self.balance(), Decimal("0"))

    async def test_cashier_deducts_from_debt(self):
        await self.schema()
        await self.seed()
        ret = await self.do_return(self.payload(debt_amount=40000))
        self.assertEqual((ret.debt_amount, ret.paid_amount), (Decimal("40000"), Decimal("0")))
        self.assertEqual(await self.balance(), Decimal("-60000"))
        # 1C payments[] da «pul berilmay qarz kamaytirildi» qatori ko'rinadi
        self.assertEqual([(p[0], p[1], p[2]) for p in await self.return_payments()], [("DEBT", Decimal("40000"), None)])

    async def test_cashier_hands_out_money_debt_untouched(self):
        await self.schema()
        await self.seed()
        ret = await self.do_return(self.payload(debt_amount=0, payments=[{"payment_type": "CASH", "amount": 40000}]))
        self.assertEqual((ret.debt_amount, ret.paid_amount), (Decimal("0"), Decimal("40000")))
        self.assertEqual(await self.balance(), Decimal("-100000"))
        self.assertEqual([(p[0], p[1]) for p in await self.return_payments()], [("CASH", Decimal("40000"))])
        n = (await self.one("SELECT count(*) FROM customer_transactions WHERE transaction_type = 'RETURN'"))[0]
        self.assertEqual(n, 0)

    async def test_mixed_debt_and_cash(self):
        await self.schema()
        await self.seed(balance=Decimal("-25000"))
        ret = await self.do_return(self.payload(debt_amount=25000, payments=[
            {"payment_type": "DEBT", "amount": 25000}, {"payment_type": "CASH", "amount": 15000}]))
        self.assertEqual((ret.debt_amount, ret.paid_amount), (Decimal("25000"), Decimal("15000")))
        self.assertEqual(await self.balance(), Decimal("0"))
        self.assertEqual([(p[0], p[1]) for p in await self.return_payments()],
                         [("DEBT", Decimal("25000")), ("CASH", Decimal("15000"))])

    async def test_debt_payment_line_alone_is_an_explicit_choice(self):
        await self.schema()
        await self.seed()
        ret = await self.do_return(self.payload(payments=[{"payment_type": "DEBT", "amount": 40000}]))
        self.assertEqual((ret.debt_amount, ret.paid_amount), (Decimal("40000"), Decimal("0")))
        self.assertEqual(await self.balance(), Decimal("-60000"))
        self.assertEqual(len(await self.return_payments()), 1)

    async def test_rejections_write_nothing(self):
        await self.schema()
        await self.seed(balance=Decimal("-25000"))
        await self.fail_return(self.payload(debt_amount=40000), "RETURN_DEBT_EXCEEDS")
        await self.fail_return(self.payload(debt_amount=50000, total=40000), "RETURN_DEBT_EXCEEDS")
        await self.fail_return(self.payload(debt_amount=20000, payments=[{"payment_type": "CASH", "amount": 10000}]),
                               "RETURN_PAYMENTS_MISMATCH")
        await self.fail_return(self.payload(debt_amount=20000, payments=[{"payment_type": "DEBT", "amount": 15000},
                                                                         {"payment_type": "CASH", "amount": 25000}]),
                               "RETURN_PAYMENTS_MISMATCH")
        self.assertEqual((await self.one("SELECT count(*) FROM sale_returns"))[0], 0)
        self.assertEqual(await self.balance(), Decimal("-25000"))
        self.assertEqual((await self.one("SELECT status FROM sales WHERE id = :s", s=self.sale_id))[0], "COMPLETED")

    async def test_debt_without_customer_is_rejected(self):
        await self.schema()
        await self.seed(with_customer=False)
        await self.fail_return(self.payload(debt_amount=10000), "RETURN_DEBT_NO_CUSTOMER")
        # mijozsiz sotuvda pul bilan qaytarish avvalgidek ishlaydi
        ret = await self.do_return(self.payload(payments=[{"payment_type": "CASH", "amount": 40000}]))
        self.assertEqual((ret.debt_amount, ret.paid_amount), (Decimal("0"), Decimal("40000")))

    async def test_response_and_1c_queue_carry_both_amounts(self):
        from apps.sale.schemas import ReturnResponse
        from apps.sale.services import _return_query

        await self.schema()
        await self.seed(balance=Decimal("-25000"))
        await self.do_return(self.payload(debt_amount=25000, payments=[
            {"payment_type": "DEBT", "amount": 25000}, {"payment_type": "CASH", "amount": 15000}]))
        async with self.Session() as s:
            ret = (await s.execute(_return_query())).scalar_one()
            body = ReturnResponse.model_validate(ret, from_attributes=True).model_dump()
        self.assertEqual((body["total_amount"], body["debt_amount"], body["paid_amount"]),
                         (Decimal("40000"), Decimal("25000"), Decimal("15000")))
        self.assertEqual([p["payment_type"] for p in body["payments"]], ["DEBT", "CASH"])
        payload = json.loads((await self.one("SELECT payload FROM sync_queue WHERE entity_type = 'RETURN'"))[0])
        self.assertEqual(tuple(Decimal(payload[k]) for k in ("total_amount", "debt_amount", "paid_amount")),
                         (Decimal("40000"), Decimal("25000"), Decimal("15000")))

    async def test_migration_backfills_old_returns_from_return_transactions(self):
        await self.schema(BEFORE_DEBT_COLUMN)
        await self.seed()
        # Eski kod yozgan qaytarish: ustun yo'q, qarz yopilgani faqat RETURN tranzaksiyasida
        await self.execute("INSERT INTO sale_returns (external_id, sale_id, total_amount, synced_to_1c, created_at) "
                           "VALUES ('R-OLD', :s, 40000, false, now())", s=self.sale_id)
        await self.execute("INSERT INTO customer_transactions (customer_id, transaction_type, amount, sale_id, note, created_at) "
                           "VALUES (:c, 'RETURN', 40000, :s, 'Qaytarish R-OLD', now())", c=self.customer_id, s=self.sale_id)
        await self.execute("INSERT INTO sale_returns (external_id, sale_id, total_amount, synced_to_1c, created_at) "
                           "VALUES ('R-CASH', :s, 10000, false, now())", s=self.sale_id)
        await self.eng.dispose()
        await self.tenancy.migrate_database(self.db_url)
        self.eng = create_async_engine(self.db_url, poolclass=None)
        self.assertEqual(await self.saved("R-OLD"), (Decimal("40000"), Decimal("40000")))
        self.assertEqual(await self.saved("R-CASH"), (Decimal("10000"), Decimal("0")))


if __name__ == "__main__":
    unittest.main()
