"""MX Food (Flutter) kontraktlari — real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_mx_food_contracts.py' -v

1) `POST /customers/transactions` idempotent: bir kalit + bir xil tana → avvalgi natija (200, REPLAYED),
   boshqa tana → 409, parallel bir xil so'rovda bitta yozuv, `by-key` / `{id}` lookup, filial qoidasi
   (boshqa filial kassasi 400; umumiy kassa mumkin), kalitli PAYMENT'da kassa talab qilinadi, kalitsiz
   eski so'rov avvalgidek.
2) `GET /sales/{id}` qatorlarida `product_name`/`unit` snapshoti — tovar qayta nomlansa chek o'zgarmaydi;
   snapshotsiz eski qator joriy nom bilan to'ldiriladi (bazaga yozilmaydi); migratsiya eski qatorlarni to'ldiradi.
3) `GET /cashboxes/` da `type` (CASH/CARD/TRANSFER/OTHER, legacy null), noto'g'ri qiymat 422.
4) `GET /sales/page` keyset sahifalash: bir xil vaqtli cheklarda ham takror/tushib qolish yo'q, orada yangi savdo
   kelsa keyingi sahifa buzilmaydi, `with_total`, buzuq kursor 400.
"""
import asyncio
import os
import unittest
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException, Response
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")
BEFORE_THIS_MIGRATION = "ss3d9e0f1a2b"


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class MxFoodContractTests(unittest.IsolatedAsyncioTestCase):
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
        import apps.base.external_refs  # noqa: F401 — javoblardagi 1C kodlari / filial / operator ismi (app.py kabi)

        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.db = f"test_mxf_{uuid.uuid4().hex[:10]}"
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
            # Prod'dagi kabi: runtime kafolati keyingi ODDIY ustunlarni (RUNTIME_COLUMNS) migratsiyadan oldin
            # qo'shib qo'yadi — ORM bilan seed qilish yangi ustunlar paydo bo'lganda ham ishlaydi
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
        """Kompaniya, ikki filial (A: kassa K-A, B: kassa K-B), umumiy kassa, tovar «Non», qarzdor mijoz, kassir A."""
        from apps.branch.models import Branch
        from apps.company.models import Company
        from apps.customer.models import Customer
        from apps.product.models import Product
        from apps.sale.models import Cashbox
        from apps.user.models import User, UserType

        async with self.Session() as s:
            company = Company(name="MX Food Test")
            s.add(company)
            await s.flush()
            a = Branch(name="Filial A", company_id=company.id, external_id="F-A")
            b = Branch(name="Filial B", company_id=company.id, external_id="F-B")
            s.add_all([a, b])
            await s.flush()
            box_a = Cashbox(name="Naqd A", external_id="K-A", branch_id=a.id, type="CASH")
            box_b = Cashbox(name="Naqd B", external_id="K-B", branch_id=b.id)
            shared = Cashbox(name="Click (umumiy)", external_id="K-SH", branch_id=None, type="TRANSFER")
            product = Product(name="Non", unit="dona", company_id=company.id, external_id="76315")
            customer = Customer(name="Ali", external_id="C-1", company_id=company.id, balance=Decimal("-100000"))
            cashier = User(username="kassir_a", email="ka@m.uz", password="x", first_name="Vali", last_name="Aliyev",
                           user_type=UserType.CASHIER, company_id=company.id, branch_id=a.id)
            admin = User(username="admin_c", email="ad@m.uz", password="x", user_type=UserType.ADMIN,
                         company_id=company.id, branch_id=None)
            s.add_all([box_a, box_b, shared, product, customer, cashier, admin])
            await s.commit()
            self.company_id, self.branch_a, self.branch_b = company.id, a.id, b.id
            self.box_a, self.box_b, self.shared = box_a.id, box_b.id, shared.id
            self.product_id, self.customer_id = product.id, customer.id
            self.cashier_id, self.admin_id = cashier.id, admin.id

    def cashier(self):
        from apps.user.models import UserType
        return SimpleNamespace(id=self.cashier_id, company_id=self.company_id, user_type=UserType.CASHIER,
                               username="kassir_a", branch_id=self.branch_a)

    def admin_user(self, company_id=None):
        from apps.user.models import UserType
        return SimpleNamespace(id=self.admin_id, company_id=company_id or self.company_id, user_type=UserType.ADMIN,
                               username="admin_c", branch_id=None)

    async def pay(self, *, key=None, header=None, user=None, response=None, **body):
        from apps.customer.routes import create_customer_transaction
        from apps.customer.schemas import CustomerTransactionCreate

        data = dict(customer_id=self.customer_id, transaction_type="PAYMENT", amount=40000, payment_type="CASH")
        data.update(body)
        if key is not None:
            data["idempotency_key"] = key
        response = response or Response()
        async with self.Session() as s:
            tx = await create_customer_transaction(
                CustomerTransactionCreate(**data), response, session=s, current_user=user or self.cashier(),
                idempotency_key=header,
            )
            return tx, response.status_code

    async def tx_rows(self):
        async with self.Session() as s:
            return (await s.execute(text(
                "SELECT id, amount, cashbox_id, idempotency_key, cashier_id FROM customer_transactions "
                "WHERE transaction_type = 'PAYMENT' ORDER BY id"))).all()

    async def balance(self):
        async with self.Session() as s:
            return Decimal(await s.scalar(text("SELECT balance FROM customers WHERE id = :c"), {"c": self.customer_id}))

    # ---- 1. Idempotentlik ----
    async def test_keyed_payment_replays_without_a_second_write(self):
        await self.schema()
        await self.seed()
        key = "b7e9d0d4-3f2a-4c1e-9b7a-6f1d2c3e4a5b"
        first, code = await self.pay(key=key)
        self.assertEqual(code, 201)  # Response ichida o'zgarmagan — route 201 bilan yaratadi
        self.assertEqual((first.operation, first.balance_after, first.cashier_id, first.cashbox_id, first.branch_id),
                         ("CREATED", Decimal("-60000"), self.cashier_id, self.box_a, self.branch_a))
        self.assertEqual((first.idempotency_key, first.cashier_name), (key, "Vali Aliyev"))
        self.assertIsNotNone(first.server_time)

        # xuddi shu so'rov qayta: summa `40000.00` ko'rinishida, sarlavha orqali kalit — bir xil hisoblanadi
        again, code = await self.pay(header=key, amount=Decimal("40000.00"))
        self.assertEqual((code, again.operation, again.id), (200, "REPLAYED", first.id))
        self.assertEqual(again.balance_after, Decimal("-60000"))
        self.assertEqual(len(await self.tx_rows()), 1)
        self.assertEqual(await self.balance(), Decimal("-60000"))
        async with self.Session() as s:
            queued = await s.scalar(text("SELECT count(*) FROM sync_queue WHERE entity_type = 'PAYMENT'"))
        self.assertEqual(int(queued), 1)  # 1C navbatida ham bitta

    async def test_same_key_with_a_different_body_conflicts(self):
        await self.schema()
        await self.seed()
        await self.pay(key="K-1")
        with self.assertRaises(HTTPException) as ctx:
            await self.pay(key="K-1", amount=50000)
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertIn("different request", ctx.exception.detail)
        # sarlavha va tana farq qilsa — 400
        with self.assertRaises(HTTPException) as ctx:
            await self.pay(key="K-2", header="K-3")
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(len(await self.tx_rows()), 1)
        self.assertEqual(await self.balance(), Decimal("-60000"))

    async def test_parallel_identical_requests_write_once(self):
        await self.schema()
        await self.seed()
        results = await asyncio.gather(*(self.pay(key="PAR-1") for _ in range(6)))
        ids = {tx.id for tx, _ in results}
        self.assertEqual(len(ids), 1)
        self.assertEqual(sorted(code for _, code in results), [200] * 5 + [201])
        self.assertEqual(len(await self.tx_rows()), 1)
        self.assertEqual(await self.balance(), Decimal("-60000"))

    async def test_lookup_by_key_and_id_is_company_scoped(self):
        from apps.customer.routes import get_transaction, get_transaction_by_key

        await self.schema()
        await self.seed()
        created, _ = await self.pay(key="LOOK-1")
        async with self.Session() as s:
            by_key = await get_transaction_by_key("LOOK-1", session=s, current_user=self.cashier())
            by_id = await get_transaction(created.id, session=s, current_user=self.admin_user())
            self.assertEqual((by_key.id, by_id.id, by_key.external_id), (created.id, created.id, f"TX-{created.id}"))
            for call in (lambda: get_transaction_by_key("NOPE", session=s, current_user=self.cashier()),
                         lambda: get_transaction_by_key("LOOK-1", session=s, current_user=self.admin_user(self.company_id + 1)),
                         lambda: get_transaction(created.id + 100, session=s, current_user=self.cashier())):
                with self.assertRaises(HTTPException) as ctx:
                    await call()
                self.assertEqual(ctx.exception.status_code, 404)

    async def test_branch_rule_and_cashbox_requirement(self):
        await self.schema()
        await self.seed()
        # Boshqa filial kassasi — rad etiladi, hech narsa yozilmaydi
        with self.assertRaises(HTTPException) as ctx:
            await self.pay(key="BR-1", cashbox_id=self.box_b)
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertIn("belongs to branch F-B (Filial B), but the payment is for branch F-A (Filial A)", ctx.exception.detail)
        # Umumiy (filialsiz) kassa — mumkin, filial null; to'lov turi kassa turidan (TRANSFER) olinadi (B02)
        tx, _ = await self.pay(key="BR-2", cashbox_id=self.shared, payment_type=None)
        self.assertEqual((tx.cashbox_id, tx.branch_id, tx.payment_type), (self.shared, None, "TRANSFER"))
        # Filialsiz admin, kassa berilmagan: kalitli PAYMENT — kassa talab qilinadi
        with self.assertRaises(HTTPException) as ctx:
            await self.pay(key="BR-3", user=self.admin_user())
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertTrue(ctx.exception.detail.startswith("Cashbox required"))
        # Kalitsiz eski so'rov — avvalgidek kassasiz yoziladi (eski kassa buzilmaydi)
        legacy, code = await self.pay(user=self.admin_user())
        self.assertEqual((code, legacy.cashbox_id, legacy.idempotency_key, legacy.cashier_id), (201, None, None, self.admin_id))
        self.assertEqual(len(await self.tx_rows()), 2)

    # ---- 2. Chek qatorida tovar nomi ----
    async def seed_sale(self, number: str, *, sold_at=None, total="20000", qty="1"):
        from apps.sale.schemas import SaleCreate
        from apps.sale.services import create_sale_idempotent

        async with self.Session() as s:
            sale, created = await create_sale_idempotent(s, SaleCreate(
                external_id=number, branch_id=self.branch_a, cashbox_id=self.box_a, total_amount=total, discount_amount=0,
                sold_at=sold_at, items=[{"product_id": self.product_id, "quantity": qty, "price": "20000", "amount": total}],
                payments=[{"payment_type": "CASH", "amount": total}],
            ), cashier_id=self.cashier_id, company_id=self.company_id, require_fiscal=False)
            await s.commit()
            return sale.id

    async def test_sale_items_keep_the_product_name_snapshot(self):
        from apps.sale.routes import get_sale

        await self.schema()
        await self.seed()
        sale_id = await self.seed_sale("S-1")
        async with self.Session() as s:
            await s.execute(text("UPDATE products SET name = 'Non (yangi nom)', unit = 'kg' WHERE id = :p"), {"p": self.product_id})
            await s.commit()
        async with self.Session() as s:
            sale = await get_sale(sale_id, session=s, current_user=self.cashier())
            self.assertEqual([(i.product_name, i.unit, i.product_external_id) for i in sale.items], [("Non", "dona", "76315")])
        # Snapshotsiz eski qator — joriy nom bilan to'ldiriladi, lekin bazaga yozilmaydi
        async with self.Session() as s:
            await s.execute(text("UPDATE sale_items SET product_name = NULL, unit = NULL WHERE sale_id = :s"), {"s": sale_id})
            await s.commit()
        async with self.Session() as s:
            sale = await get_sale(sale_id, session=s, current_user=self.cashier())
            self.assertEqual([(i.product_name, i.unit) for i in sale.items], [("Non (yangi nom)", "kg")])
            self.assertFalse(s.dirty)
        async with self.Session() as s:
            stored = (await s.execute(text("SELECT product_name FROM sale_items WHERE sale_id = :s"), {"s": sale_id})).scalar()
        self.assertIsNone(stored)

    async def test_migration_backfills_existing_sale_items(self):
        from alembic import command
        from apps.branch.models import Branch
        from apps.company.models import Company
        from apps.product.models import Product
        from apps.sale.models import Sale

        await self.schema(BEFORE_THIS_MIGRATION)
        async with self.Session() as s:
            company = Company(name="Eski")
            s.add(company)
            await s.flush()
            branch = Branch(name="F", company_id=company.id)
            product = Product(name="Sut", unit="l", company_id=company.id)
            s.add_all([branch, product])
            await s.flush()
            sale = Sale(external_id="OLD-1", total_amount=Decimal("5000"), branch_id=branch.id)
            s.add(sale)
            await s.flush()
            await s.execute(text(
                "INSERT INTO sale_items (sale_id, product_id, quantity, price, discount, amount, created_at) "
                "VALUES (:s, :p, 1, 5000, 0, 5000, now())"), {"s": sale.id, "p": product.id})
            await s.commit()
        await self.eng.dispose()
        await asyncio.to_thread(command.upgrade, self.tenancy._alembic_config_for(self.db_url), "head")
        self.eng = create_async_engine(self.db_url, poolclass=None)
        async with self.eng.connect() as conn:
            row = (await conn.execute(text("SELECT product_name, unit FROM sale_items"))).one()
            box_type = (await conn.execute(text("SELECT count(*) FROM information_schema.columns "
                                                "WHERE table_name = 'cashboxes' AND column_name = 'type'"))).scalar()
        self.assertEqual((tuple(row), int(box_type)), (("Sut", "l"), 1))

    # ---- 3. Kassa turi ----
    async def test_cashbox_type_is_listed_validated_and_optional(self):
        from pydantic import ValidationError
        from apps.sale.routes import create_cashbox, list_cashboxes, update_cashbox
        from apps.sale.schemas import CashboxCreate, CashboxUpdate

        await self.schema()
        await self.seed()
        async with self.Session() as s:
            made = await create_cashbox(CashboxCreate(name="Uzcard", branch_id=self.branch_a, type="card"),
                                        session=s, current_user=self.admin_user())
            self.assertEqual(made.type, "CARD")
            rows = await list_cashboxes(session=s, current_user=self.admin_user(), branch_id=None, is_active=None, skip=0, limit=100)
            by_name = {c.name: (c.type, c.branch_id, c.is_active) for c in rows}
            self.assertEqual(by_name["Naqd A"], ("CASH", self.branch_a, True))
            self.assertEqual(by_name["Naqd B"], (None, self.branch_b, True))  # legacy — tur belgilanmagan
            self.assertEqual(by_name["Click (umumiy)"], ("TRANSFER", None, True))
            self.assertEqual(by_name["Uzcard"], ("CARD", self.branch_a, True))
            cleared = await update_cashbox(made.id, CashboxUpdate(type=""), session=s, current_user=self.admin_user())
            self.assertIsNone(cleared.type)
            kept = await update_cashbox(made.id, CashboxUpdate(name="Uzcard 2"), session=s, current_user=self.admin_user())
            self.assertEqual((kept.name, kept.type), ("Uzcard 2", None))
        with self.assertRaises(ValidationError):
            CashboxCreate(name="X", type="BITCOIN")

    # ---- 4. Sotuvlar sahifalash ----
    async def page(self, **kw):
        from apps.sale.routes import list_sales_page

        params = dict(branch_id=None, cashbox_id=None, customer_id=None, sale_status=None, synced_to_1c=None, has_debt=None,
                      cashier_id=None, mine=None, date_from=None, date_to=None, cursor=None, with_total=False, limit=2)
        params.update(kw)
        async with self.Session() as s:
            return await list_sales_page(session=s, current_user=self.cashier(), **params)

    async def test_sales_page_is_stable_with_equal_timestamps_and_new_sales(self):
        await self.schema()
        await self.seed()
        base = datetime(2026, 11, 1, 12, 0, 0)
        ids = []
        for n in range(7):  # 3 ta chek bir xil vaqtda, qolganlari har xil
            ids.append(await self.seed_sale(f"P-{n}", sold_at=base + timedelta(minutes=0 if n < 3 else n)))
        # Vaqti kattasi oldin (P-6 … P-3), teng vaqtlilar id kamayish (P-2, P-1, P-0) — ya'ni id teskari tartibi
        expected = list(reversed(ids))

        first = await self.page(with_total=True)
        self.assertEqual((first["has_more"], first["total"], first["limit"]), (True, 7, 2))
        seen = [s.id for s in first["items"]]
        # Orada yangi savdo keldi — eski sahifalar siljimaydi
        newest = await self.seed_sale("P-NEW", sold_at=base + timedelta(hours=1))
        cursor = first["next_cursor"]
        while cursor:
            nxt = await self.page(cursor=cursor)
            seen += [s.id for s in nxt["items"]]
            cursor = nxt["next_cursor"]
            if not nxt["has_more"]:
                self.assertIsNone(cursor)
        self.assertEqual(seen, expected)  # takror yo'q, tushib qolgan yo'q, tartib barqaror
        self.assertNotIn(newest, seen)
        self.assertEqual([s.product_name for s in first["items"][0].items], ["Non"])
        # Yangi savdo endi birinchi sahifada
        fresh = await self.page()
        self.assertEqual(fresh["items"][0].id, newest)
        with self.assertRaises(HTTPException) as ctx:
            await self.page(cursor="buzuq!!")
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(ctx.exception.detail, "Cursor invalid")


if __name__ == "__main__":
    unittest.main()
