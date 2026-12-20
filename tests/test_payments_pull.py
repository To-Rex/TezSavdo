"""1C qarz to'lovlarini tortib oladi: `GET /branch-data/{kod}/payments` — real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:5432/postgres \
        uv run python -m unittest discover -s tests -p 'test_payments_pull.py' -v

Tekshiriladi: faqat shu filial kassasiga tushgan PAYMENT lar (SALE/RETURN va boshqa filial emas),
javobda 1C kodlari va `TX-{id}`, tortib olingach `synced_to_1c=true` + navbat DONE (ikkinchi so'rov
bo'sh), `mark_synced=false` hech narsani o'zgartirmaydi, worker yuborgani ham belgilanadi,
eski DONE navbat yozuvlari migratsiyada `synced_to_1c=true` bo'ladi.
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
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")
BEFORE_SYNC_COLUMNS = "jj4a0b1c2d3e"


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class PaymentsPullTests(unittest.IsolatedAsyncioTestCase):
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
        self.db = f"test_pay_{uuid.uuid4().hex[:10]}"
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

    async def seed(self):
        """Kompaniya, ikki filial (F-01: K-01, F-02: K-02), qarzdor mijoz C-1."""
        from apps.branch.models import Branch
        from apps.company.models import Company
        from apps.customer.models import Customer
        from apps.sale.models import Cashbox

        async with self.Session() as s:
            company = Company(name="Pull Market")
            s.add(company)
            await s.flush()
            b1 = Branch(name="Markaz", company_id=company.id, external_id="F-01")
            b2 = Branch(name="Chilonzor", company_id=company.id, external_id="F-02")
            s.add_all([b1, b2])
            await s.flush()
            k1 = Cashbox(name="Kassa 1", external_id="K-01", branch_id=b1.id)
            k2 = Cashbox(name="Kassa 2", external_id="K-02", branch_id=b2.id)
            customer = Customer(name="Ali", external_id="C-1", company_id=company.id, balance=Decimal("-100000"))
            s.add_all([k1, k2, customer])
            await s.commit()
            self.company_id, self.b1, self.b2 = company.id, b1.id, b2.id
            self.k1, self.k2, self.customer_id = k1.id, k2.id, customer.id

    async def pay(self, amount, cashbox_id, tx_type=None, **fields):
        from apps.customer.models import Customer, CustomerTransactionType
        from apps.customer.services import record_customer_transaction
        from sqlalchemy import select

        async with self.Session() as s:
            customer = (await s.execute(select(Customer).where(Customer.id == self.customer_id))).scalar_one()
            tx = await record_customer_transaction(
                s, customer, transaction_type=tx_type or CustomerTransactionType.PAYMENT,
                amount=Decimal(amount), company_id=self.company_id, cashbox_id=cashbox_id,
                payment_type="CASH", **fields)
            await s.commit()
            return tx.id

    def user(self):
        from apps.user.models import UserType
        return SimpleNamespace(company_id=self.company_id, user_type=UserType.ADMIN, username="1c", branch_id=None)

    async def pull(self, code, **kw):
        from apps.branch_data.routes import branch_payments

        params = dict(synced_to_1c=False, date_from=None, date_to=None, skip=0, limit=100, mark_synced=True)
        params.update(kw)
        async with self.Session() as s:
            return await branch_payments(code, session=s, current_user=self.user(), **params)

    async def rows(self, sql, **params):
        async with self.eng.connect() as conn:
            return (await conn.execute(text(sql), params)).all()

    async def test_pull_returns_only_this_branch_payments_and_marks_them(self):
        from apps.customer.models import CustomerTransactionType

        await self.schema()
        await self.seed()
        p1 = await self.pay(40000, self.k1, note="Qisman")
        p2 = await self.pay(10000, self.k1)
        other = await self.pay(5000, self.k2)
        await self.pay(100000, self.k1, tx_type=CustomerTransactionType.SALE)   # sotuv — bu yerga kirmaydi

        got = await self.pull("F-01")
        self.assertEqual([g.id for g in got], [p2, p1], "faqat shu filial, yangisi birinchi")
        first = got[1]
        self.assertEqual((first.external_id, first.customer_external_id, first.cashbox_external_id,
                          first.payment_type, first.amount, first.note, first.synced_to_1c, first.transaction_type),
                         (f"TX-{p1}", "C-1", "K-01", "CASH", Decimal("40000"), "Qisman", False,
                          CustomerTransactionType.PAYMENT))

        # Belgilangan: baza true, navbat DONE; boshqa filialniki tegilmagan
        marks = dict(await self.rows("SELECT id, synced_to_1c FROM customer_transactions WHERE id IN (:a, :b, :c)",
                                     a=p1, b=p2, c=other))
        self.assertEqual(marks, {p1: True, p2: True, other: False})
        queue = dict(await self.rows("SELECT entity_id, status FROM sync_queue WHERE entity_type = 'PAYMENT'"))
        self.assertEqual(queue, {p1: "DONE", p2: "DONE", other: "PENDING"})
        self.assertEqual((await self.rows("SELECT entity_type, status FROM sync_logs WHERE entity_type = 'PAYMENT_PULL'")),
                         [("PAYMENT_PULL", "DONE")])

        # Ikkinchi so'rov — yangisi yo'q; filtrsiz — hammasi
        self.assertEqual(await self.pull("F-01"), [])
        self.assertEqual(len(await self.pull("F-01", synced_to_1c=None)), 2)
        # Boshqa filial o'zinikini oladi
        self.assertEqual([g.id for g in await self.pull("F-02")], [other])

    async def test_mark_synced_false_only_looks(self):
        await self.schema()
        await self.seed()
        p1 = await self.pay(40000, self.k1)
        got = await self.pull("F-01", mark_synced=False)
        self.assertEqual([g.id for g in got], [p1])
        self.assertEqual(await self.rows("SELECT synced_to_1c FROM customer_transactions WHERE id = :a", a=p1), [(False,)])
        self.assertEqual(await self.rows("SELECT status FROM sync_queue WHERE entity_id = :a", a=p1), [("PENDING",)])
        self.assertEqual([g.id for g in await self.pull("F-01")], [p1], "keyin haqiqiy tortib olish ishlaydi")

    async def test_foreign_company_branch_is_not_found(self):
        from fastapi import HTTPException

        await self.schema()
        await self.seed()
        async with self.Session() as s:
            from apps.branch_data.routes import branch_payments
            from apps.user.models import UserType

            stranger = SimpleNamespace(company_id=self.company_id + 1, user_type=UserType.ADMIN, username="x", branch_id=None)
            with self.assertRaises(HTTPException) as ctx:
                await branch_payments("F-01", session=s, current_user=stranger, synced_to_1c=False,
                                      date_from=None, date_to=None, skip=0, limit=100, mark_synced=True)
            self.assertEqual(ctx.exception.status_code, 404)

    async def test_worker_push_marks_payment_too(self):
        from apps.sync.models import SyncQueue
        from apps.sync.worker import _mark_entity_synced
        from sqlalchemy import select

        await self.schema()
        await self.seed()
        p1 = await self.pay(40000, self.k1)
        async with self.Session() as s:
            item = (await s.execute(select(SyncQueue).where(SyncQueue.entity_id == p1))).scalar_one()
            await _mark_entity_synced(s, item, "РТ-000123")
            await s.commit()
        self.assertEqual(await self.rows("SELECT synced_to_1c, onec_document_id FROM customer_transactions WHERE id = :a", a=p1),
                         [(True, "РТ-000123")])
        self.assertEqual(await self.pull("F-01"), [], "worker yuborgani pull'da qayta chiqmaydi")

    async def test_response_from_attributes_has_external_id(self):
        from apps.customer.models import CustomerTransaction
        from apps.customer.schemas import CustomerTransactionResponse
        from sqlalchemy import select

        await self.schema()
        await self.seed()
        p1 = await self.pay(40000, self.k1)
        async with self.Session() as s:
            tx = (await s.execute(select(CustomerTransaction).where(CustomerTransaction.id == p1))).scalar_one()
            body = CustomerTransactionResponse.model_validate(tx, from_attributes=True)
        self.assertEqual((body.external_id, body.synced_to_1c, body.onec_document_id), (f"TX-{p1}", False, None))

    async def test_migration_marks_payments_the_worker_already_sent(self):
        await self.schema(BEFORE_SYNC_COLUMNS)
        await self.seed()
        # Eski kod yozgan to'lovlar (ustunlar hali yo'q) — xom SQL: biri worker yuborgan (DONE), biri kutmoqda
        ids = {}
        async with self.eng.begin() as conn:
            for name, status in (("sent", "DONE"), ("pending", "PENDING")):
                tx_id = (await conn.execute(text(
                    "INSERT INTO customer_transactions (customer_id, transaction_type, amount, currency, cashbox_id, "
                    "payment_type, created_at) VALUES (:c, 'PAYMENT', 10000, 'UZS', :k, 'CASH', now()) RETURNING id"),
                    {"c": self.customer_id, "k": self.k1})).scalar_one()
                await conn.execute(text(
                    "INSERT INTO sync_queue (entity_type, entity_id, external_id, operation, payload, status, attempts, created_at) "
                    "VALUES ('PAYMENT', :id, :ext, 'CREATE', '{}', :st, 0, now())"),
                    {"id": tx_id, "ext": f"TX-{tx_id}", "st": status})
                ids[name] = tx_id
        sent, pending = ids["sent"], ids["pending"]
        await self.eng.dispose()
        await self.tenancy.migrate_database(self.db_url)
        self.eng = create_async_engine(self.db_url, poolclass=None)
        marks = dict(await self.rows("SELECT id, synced_to_1c FROM customer_transactions WHERE id IN (:a, :b)",
                                     a=sent, b=pending))
        self.assertEqual(marks, {sent: True, pending: False})


if __name__ == "__main__":
    unittest.main()
