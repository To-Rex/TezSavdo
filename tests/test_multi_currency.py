"""Valyutada savdo (docs/MULTI_CURRENCY.md): kurslar (1C dan yuklash, amaldagi kurs), filial sozlamasi va kassaga
uzatish, sxema (mavjud qatorlar so'mda qoladi) — real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_multi_currency.py' -v
"""
import asyncio
import os
import unittest
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")
D = Decimal


class MoneyTests(unittest.TestCase):
    def test_codes(self):
        from apps.currency import money
        self.assertEqual([money.normalize(c) for c in ("usd", " EUR ", "", None, "sum", "UZS")],
                         ["USD", "EUR", "UZS", "UZS", "UZS", "UZS"])
        for bad in ("U", "US DOLLAR", "US$", "ДОЛЛАР"):
            with self.assertRaises(money.CurrencyError):
                money.normalize(bad)
        self.assertTrue(money.is_base("uzs") and money.is_base(None))
        self.assertFalse(money.is_base("USD") or money.is_base("??"))
        self.assertEqual((money.name_of("USD"), money.symbol_of("USD")), ("AQSh dollari", "$"))
        self.assertEqual((money.name_of("XAU"), money.symbol_of("XAU"), money.name_of("USD", "Dollar")), ("XAU", "XAU", "Dollar"))

    def test_rates_are_read_exactly(self):
        """Kurs aniq o'qiladi: pul maydonlaridagi «600.000 = 600 ming» taxmini kursga qo'llanmaydi."""
        from apps.currency import money
        for raw, want in ((12850, "12850"), (12850.5, "12850.5"), ("12850.500000", "12850.5"), ("12 850,50", "12850.5"),
                          ("600.000", "600"), ("0.000078", "0.000078"), (D("142.123456789"), "142.123457")):
            self.assertEqual(money.trim(money.parse_rate(raw)), want, raw)
        self.assertEqual(money.trim(money.parse_rate(14200, 100)), "142")          # 1C kratnost: 100 RUB = 14 200 so'm
        for bad in (0, -5, "", None, "abc", True, "1e400", 10 ** 9):
            with self.assertRaises(money.CurrencyError):
                money.parse_rate(bad)
        with self.assertRaises(money.CurrencyError):
            money.parse_rate(100, 0)

    def test_conversion_keeps_cents_and_tiyin(self):
        """Yaxlitlash yo'q — faqat pulning o'z aniqligi (2 kasr)."""
        from apps.currency import money
        self.assertEqual(money.to_base("2.80", "12850"), D("35980.00"))
        self.assertEqual(money.to_base("61.09", "12850.37"), D("785029.10"))
        self.assertEqual(money.from_base("36000", "12850"), D("2.80"))
        self.assertEqual(money.from_base("514014.80", "12850.37"), D("40.00"))
        self.assertEqual(money.from_base("100", "1"), D("100.00"))
        self.assertEqual(money.q2("1.005"), D("1.01"))

    def test_contract_defaults(self):
        """Yoqilmagan filialda kassaga hech narsa bormaydi; eski so'rov shakllari o'zgarmagan."""
        from apps.sync.dry_run import SUPPORTED
        from apps.sync.schemas import CatalogSettings
        from apps.sync.services import UPSERT_HANDLERS
        self.assertIsNone(CatalogSettings().currency_sale)
        self.assertIn("CURRENCY_RATE", UPSERT_HANDLERS)
        self.assertIn("CURRENCY_RATE", SUPPORTED)

    def test_runtime_guarantee_lists_every_new_column(self):
        """Migratsiya o'tmasa ham ustunlar qo'shiladi: migratsiya ro'yxati va RUNTIME_COLUMNS bir xil."""
        import importlib.util

        from config import tenancy
        spec = importlib.util.spec_from_file_location("mig", "migrations/versions/ak0c6d7e8f9a_multi_currency.py")
        mig = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mig)
        runtime = {(t, c): d for t, c, d in tenancy.RUNTIME_COLUMNS}
        for table, column, ddl in mig.COLUMNS:
            self.assertEqual(runtime.get((table, column)), ddl, f"{table}.{column}")
        self.assertIn("currency_rates", [name for name, _ in tenancy._runtime_tables()])


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class CurrencyBase(unittest.IsolatedAsyncioTestCase):
    """Umumiy tayyorlov: bitta kompaniya bazasi, ikki filial, kassalar, mijoz, tovar."""

    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
                                           "PYTHON_DOTENV_DISABLED": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401
        import app  # noqa: F401

        self.tenancy = tenancy
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.db = f"test_cur_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{self.db}"'))
        self.db_url = self.url.set(database=self.db).render_as_string(hide_password=False)
        await tenancy.migrate_database(self.db_url)
        self.eng = create_async_engine(self.db_url, poolclass=None)
        self.Session = async_sessionmaker(self.eng, expire_on_commit=False)
        await self.seed()

    async def asyncTearDown(self):
        from config import tasks
        for _ in range(6):
            pending = [t for t in list(tasks._tasks) if not t.done()]
            if not pending:
                break
            await asyncio.gather(*pending, return_exceptions=True)
        await self.eng.dispose()
        await self.tenancy.dispose_all()
        async with self.admin.connect() as conn:
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{self.db}" WITH (FORCE)'))
        await self.admin.dispose()

    async def seed(self):
        from apps.branch.models import Branch
        from apps.company.models import Company
        from apps.customer.models import Customer
        from apps.product.models import Product
        from apps.sale.models import Cashbox
        from apps.user.models import User, UserType

        async with self.Session() as s:
            company = Company(name="Valyuta Market")
            s.add(company)
            await s.flush()
            b1 = Branch(name="Markaz", company_id=company.id, external_id="F-01")
            b2 = Branch(name="Chilonzor", company_id=company.id, external_id="F-02")
            s.add_all([b1, b2])
            await s.flush()
            k1 = Cashbox(name="Naqd so'm", external_id="K-01", branch_id=b1.id, type="CASH")
            kusd = Cashbox(name="Naqd dollar", external_id="K-USD", branch_id=b1.id, type="CASH", currency="USD")
            kcard = Cashbox(name="Karta", external_id="K-CARD", branch_id=b1.id, type="CARD")
            ali = Customer(name="Ali Valiyev", phone_number="+998901112233", external_id="C-1", company_id=company.id)
            product = Product(name="Non", company_id=company.id, external_id="P-1")
            self.adm = User(username="admin", email="a@c.uz", password="x", user_type=UserType.ADMIN, company_id=company.id)
            self.manager = User(username="menejer", email="m@c.uz", password="x", user_type=UserType.MANAGER, company_id=company.id)
            s.add_all([k1, kusd, kcard, ali, product, self.adm, self.manager])
            await s.commit()
            self.company_id = company.id
            self.b1, self.b2, self.k1, self.kusd, self.kcard = b1.id, b2.id, k1.id, kusd.id, kcard.id
            self.ali, self.product_id = ali.id, product.id

    async def rows(self, sql, **params):
        async with self.eng.connect() as conn:
            return (await conn.execute(text(sql), params)).all()

    async def from_1c(self, entity, items, branch_id=None):
        from apps.sync.services import apply_from_1c
        async with self.Session() as s:
            result = await apply_from_1c(s, entity, items, default_company_id=self.company_id, default_branch_id=branch_id)
            await s.commit()
            return result

    async def rate(self, currency, rate, *, branch=None, when=None):
        from apps.currency import service
        async with self.Session() as s:
            await service.set_rate(s, company_id=self.company_id, branch_id=branch, currency=currency, rate=rate,
                                   valid_from=when, source="ADMIN")
            await s.commit()

    async def enable(self, branch_id, on=True):
        from apps.branch.models import Branch
        async with self.Session() as s:
            (await s.get(Branch, branch_id)).currency_sale_enabled = on
            await s.commit()

    async def settings(self, branch_id):
        from apps.currency import service
        async with self.Session() as s:
            return await service.sale_settings(s, branch_id)


class RateTests(CurrencyBase):
    async def test_rates_from_1c_and_current_rate(self):
        from apps.currency import service
        from apps.currency.models import CurrencyRate

        now = datetime.now().replace(microsecond=0)
        yesterday, tomorrow = now - timedelta(days=1), now + timedelta(days=1)
        result = await self.from_1c("CURRENCY_RATE", [
            {"currency": "usd", "rate": "12 800,00", "date": yesterday.isoformat(), "name": "Dollar"},
            {"currency": "USD", "rate": 12850.5, "date": now.isoformat()},
            {"currency": "USD", "rate": 13000, "date": tomorrow.isoformat()},              # hali kuchga kirmagan
            {"currency": "EUR", "rate": "14100", "date": now.date().isoformat()},
            {"currency": "RUB", "rate": 14200, "multiplier": 100, "date": yesterday.strftime("%d.%m.%Y")},
        ], branch_id=self.b1)                                                             # kalit filialga bog'langan bo'lsa ham
        self.assertEqual((result.created, result.updated, result.errors), (5, 0, []))
        async with self.Session() as s:
            current = await service.current_rates(s, self.b1)
            self.assertEqual([(r.currency, service.money.trim(r.rate), r.name, r.symbol, r.branch_id) for r in current],
                             [("EUR", "14100", "Yevro", "€", None), ("RUB", "142", "Rossiya rubli", "₽", None),
                              ("USD", "12850.5", "AQSh dollari", "$", None)])
            self.assertEqual(await service.rate_of(s, self.b2, "usd"), D("12850.500000"))   # kompaniya kursi — hamma filialga
            self.assertEqual(await service.rate_of(s, self.b1, "UZS"), D("1"))
            self.assertIsNone(await service.rate_of(s, self.b1, "GBP"))
            # Ertangi kurs ertaga kuchga kiradi
            self.assertEqual(await service.rate_of(s, self.b1, "USD", at=tomorrow + timedelta(minutes=1)), D("13000"))
            rows = (await s.execute(select(CurrencyRate).where(CurrencyRate.currency == "USD"))).scalars().all()
            self.assertEqual({(r.company_id, r.branch_id, r.source) for r in rows}, {(self.company_id, None, "1C")})

        # Qayta yuborish — dublikat emas: o'sha (valyuta, sana) qatori yangilanadi
        again = await self.from_1c("CURRENCY_RATE", [{"currency": "USD", "rate": 12860, "date": now.isoformat()}])
        self.assertEqual((again.created, again.updated), (0, 1))
        async with self.Session() as s:
            self.assertEqual(await service.rate_of(s, self.b1, "USD"), D("12860"))
        self.assertEqual((await self.rows("SELECT count(*) FROM currency_rates WHERE currency = 'USD'"))[0][0], 3)

        # `external_id` bilan: sanasi o'zgarsa ham o'sha qator
        await self.from_1c("CURRENCY_RATE", [{"external_id": "KURS-1", "currency": "GBP", "rate": 16000, "date": yesterday.isoformat()}])
        moved = await self.from_1c("CURRENCY_RATE", [{"external_id": "KURS-1", "currency": "GBP", "rate": 16100, "date": now.isoformat()}])
        self.assertEqual((moved.created, moved.updated), (0, 1))
        self.assertEqual((await self.rows("SELECT count(*), max(rate) FROM currency_rates WHERE currency = 'GBP'"))[0], (1, D("16100.000000")))

        # Filialning o'z kursi: faqat shu filialda, kompaniyanikidan yangiroq bo'lgani uchun ustun
        own = await self.from_1c("CURRENCY_RATE", [{"currency": "USD", "rate": 12900, "branch_external_id": "F-02",
                                                     "date": (now + timedelta(seconds=-1)).isoformat()}])
        self.assertEqual(own.errors, [])
        async with self.Session() as s:
            self.assertEqual(await service.rate_of(s, self.b2, "USD"), D("12860"))          # kompaniya kursi yangiroq
        await self.rate("USD", 12950, branch=self.b2)                                     # hozir — filialniki yangiroq
        async with self.Session() as s:
            self.assertEqual(await service.rate_of(s, self.b2, "USD"), D("12950"))
            self.assertEqual(await service.rate_of(s, self.b1, "USD"), D("12860"))          # boshqa filialga tegmaydi

    async def test_bad_rates_are_reported_and_nothing_else_is_lost(self):
        result = await self.from_1c("CURRENCY_RATE", [
            {"currency": "USD", "rate": 12850},
            {"currency": "UZS", "rate": 1},                       # asosiy valyutaga kurs berilmaydi
            {"currency": "EUR", "rate": 0},
            {"currency": "EUR", "rate": "abc"},
            {"rate": 100},
            {"currency": "EUR"},
            {"currency": "US DOLLAR", "rate": 5},
            {"currency": "EUR", "rate": 14000, "date": "kecha"},
            {"currency": "EUR", "rate": 14000, "branch_external_id": "YOQ"},
        ])
        self.assertEqual((result.created, len(result.errors)), (1, 8), result.errors)
        for needle in ("asosiy valyuta", "0 dan katta", "son kutilgan", "majburiy", "valyuta kodi", "date noto'g'ri"):
            self.assertTrue(any(needle in e for e in result.errors), needle)
        self.assertEqual((await self.rows("SELECT currency FROM currency_rates"))[0][0], "USD")

    async def test_dry_run_saves_nothing(self):
        """Sinov rejimi: ishlovchi faqat berilgan sessiyaga yozadi — rollback hammasini qaytaradi."""
        from apps.sync.services import apply_from_1c
        async with self.Session() as s:
            result = await apply_from_1c(s, "CURRENCY_RATE", [{"currency": "USD", "rate": 12850}], default_company_id=self.company_id)
            self.assertEqual(result.created, 1)
            await s.rollback()
        self.assertEqual((await self.rows("SELECT count(*) FROM currency_rates"))[0][0], 0)

    async def test_till_gets_rates_only_when_enabled_and_loaded(self):
        """Kassaga «yoqilgan» faqat ikkala shart bilan boradi: filialda yoqilgan VA kurs yuklangan."""
        from apps.currency import service
        off = {"enabled": False, "base": "UZS", "rates": []}

        self.assertEqual(await self.settings(self.b1), off)                    # standart — o'chiq
        self.assertEqual(await self.settings(None), off)
        async with self.Session() as s:
            self.assertFalse(await service.can_enable(s, self.b1))             # kurs yo'q — yoqib bo'lmaydi
        await self.enable(self.b1)                                              # (baribir yoqilgan bo'lsa ham)
        self.assertEqual(await self.settings(self.b1), off)                    # kurs yuklanmagan — xuddi o'chirilgandek

        await self.rate("USD", "12850.5")
        async with self.Session() as s:
            self.assertTrue(await service.can_enable(s, self.b1))
        on = await self.settings(self.b1)
        self.assertEqual((on["enabled"], on["base"], len(on["rates"])), (True, "UZS", 1))
        rate = on["rates"][0]
        self.assertEqual((rate["currency"], rate["rate"], rate["name"], rate["symbol"]), ("USD", "12850.5", "AQSh dollari", "$"))
        self.assertTrue(rate["valid_from"])
        self.assertEqual(await self.settings(self.b2), off)                    # boshqa filial yoqilmagan

        await self.enable(self.b1, False)
        self.assertEqual(await self.settings(self.b1), off)

    async def test_cashbox_currency_from_1c(self):
        from apps.sale.models import Cashbox
        result = await self.from_1c("CASHBOX", [
            {"external_id": "K-EUR", "name": "Naqd yevro", "type": "CASH", "currency": "eur"},
            {"external_id": "K-USD", "name": "Naqd dollar", "currency": "UZS"},            # so'm — belgilanmagan
            {"external_id": "K-01", "name": "Naqd so'm"},                                 # kalit yo'q — tegilmaydi
            {"external_id": "K-BAD", "name": "Xato", "currency": "DOLLAR $"},
        ], branch_id=self.b1)
        self.assertEqual(len(result.errors), 1)
        async with self.Session() as s:
            got = dict((await s.execute(select(Cashbox.external_id, Cashbox.currency))).all())
        self.assertEqual((got["K-EUR"], got["K-USD"], got["K-01"]), ("EUR", None, None))


class SchemaTests(CurrencyBase):
    async def test_existing_rows_stay_in_som_after_the_migration(self):
        """Oldingi versiyadagi baza (ma'lumoti bilan) yangilanadi: eski sotuv, to'lov va qaytarish so'mda qoladi."""
        from alembic import command

        name = f"test_cur_mig_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        url = self.url.set(database=name).render_as_string(hide_password=False)
        eng = create_async_engine(url, poolclass=None)
        try:
            cfg = self.tenancy._alembic_config_for(url)
            await asyncio.to_thread(command.upgrade, cfg, "aj9b5c6d7e8f")
            async with eng.begin() as conn:
                await conn.execute(text("INSERT INTO branches (name, created_at) VALUES ('Markaz', now())"))
                await conn.execute(text("INSERT INTO cashboxes (name, branch_id, is_active, created_at) VALUES ('Kassa', 1, true, now())"))
                await conn.execute(text("INSERT INTO products (name, unit, vat_rate, created_at, is_active, is_marked, is_weighted) "
                                        "VALUES ('Non', 'dona', 0, now(), true, false, false)"))
                await conn.execute(text(
                    "INSERT INTO sales (external_id, branch_id, cashbox_id, total_amount, discount_amount, status, fiscal_status, "
                    "synced_to_1c, revision, created_at) VALUES ('S-OLD', 1, 1, 50000, 0, 'COMPLETED', 'NOT_REQUIRED', false, 0, now())"))
                await conn.execute(text("INSERT INTO sale_items (sale_id, product_id, quantity, price, discount, amount, created_at) "
                                        "VALUES (1, 1, 1, 50000, 0, 50000, now())"))
                await conn.execute(text("INSERT INTO payments (sale_id, payment_type, amount, status, cashbox_id, created_at) "
                                        "VALUES (1, 'CASH', 50000, 'COMPLETED', 1, now())"))
                await conn.execute(text("INSERT INTO sale_returns (external_id, sale_id, total_amount, synced_to_1c, created_at) "
                                        "VALUES ('R-OLD', 1, 50000, false, now())"))
                await conn.execute(text("INSERT INTO return_payments (return_id, payment_type, amount, status, cashbox_id, created_at) "
                                        "VALUES (1, 'CASH', 50000, 'COMPLETED', 1, now())"))
            await asyncio.to_thread(command.upgrade, cfg, "head")
            async with eng.connect() as conn:
                self.assertEqual((await conn.execute(text("SELECT currency, currency_rate, total_amount_cur, total_amount FROM sales"))).one(),
                                 ("UZS", D("1.000000"), None, D("50000.00")))
                self.assertEqual((await conn.execute(text("SELECT price_cur, amount_cur, amount FROM sale_items"))).one(), (None, None, D("50000.00")))
                self.assertEqual((await conn.execute(text("SELECT currency, currency_rate, amount_cur, is_change, amount FROM payments"))).one(),
                                 ("UZS", D("1.000000"), None, False, D("50000.00")))
                self.assertEqual((await conn.execute(text("SELECT currency, currency_rate, total_amount_cur, debt_amount_cur FROM sale_returns"))).one(),
                                 ("UZS", D("1.000000"), None, None))
                self.assertEqual((await conn.execute(text("SELECT currency, currency_rate, amount_cur FROM return_payments"))).one(),
                                 ("UZS", D("1.000000"), None))
                self.assertEqual((await conn.execute(text("SELECT currency_sale_enabled FROM branches"))).scalar_one(), False)
                self.assertIsNone((await conn.execute(text("SELECT currency FROM cashboxes"))).scalar_one())
                self.assertEqual((await conn.execute(text("SELECT count(*) FROM currency_rates"))).scalar_one(), 0)
            # Qayta ishga tushirish zararsiz (idempotent)
            await asyncio.to_thread(command.upgrade, cfg, "head")
        finally:
            await eng.dispose()
            async with self.admin.connect() as conn:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))

    async def test_runtime_guarantee_adds_columns_when_the_migration_did_not_run(self):
        """Migratsiya o'tmagan bazada ham ustunlar va jadval paydo bo'ladi (startdagi kafolat)."""
        from alembic import command

        name = f"test_cur_rt_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        url = self.url.set(database=name).render_as_string(hide_password=False)
        eng = create_async_engine(url, poolclass=None)
        try:
            cfg = self.tenancy._alembic_config_for(url)
            await asyncio.to_thread(command.upgrade, cfg, "aj9b5c6d7e8f")
            async with eng.connect() as conn:
                self.assertIn(("sales", "currency"), await self.tenancy.missing_runtime_columns(conn))
            self.assertTrue(await self.tenancy.ensure_runtime_columns(eng))
            async with eng.connect() as conn:
                self.assertEqual(await self.tenancy.missing_runtime_columns(conn), [])
                self.assertEqual((await conn.execute(text("SELECT to_regclass('public.currency_rates')"))).scalar_one(), "currency_rates")
        finally:
            await eng.dispose()
            async with self.admin.connect() as conn:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))


# Oddiy (so'mdagi) sotuvning 1C payload'i — valyuta qo'shilishidan OLDINGI kalitlar. Bu ro'yxat o'zgarmasligi kerak.
PLAIN_SALE_KEYS = {"external_id", "branch_id", "branch_external_id", "warehouse_id", "warehouse_external_id", "cashbox_id",
                   "cashbox_external_id", "cashier_id", "cashier_1c_id", "cashier_name", "customer_id", "customer_external_id",
                   "total_amount", "discount_amount", "promo_discount", "sold_at", "items", "payments", "bonus_paid", "marking_codes"}
PLAIN_ITEM_KEYS = {"product_id", "product_external_id", "quantity", "price", "discount", "amount", "promotion_id",
                   "promotion_name", "promo_discount"}
PLAIN_PAYMENT_KEYS = {"payment_type", "amount", "cashbox_id", "cashbox_external_id"}
RATE = "12850"


class SaleHelpers(CurrencyBase):
    """Sotuv yordamchilari (testlarsiz — meros olgan sinflar testlarni qayta yuritmaydi)."""

    def sale(self, ext, total, payments, *, customer=None, items=None, **extra):
        from apps.sale.schemas import SaleCreate
        return SaleCreate(**{
            "external_id": ext, "branch_id": self.b1, "cashbox_id": self.k1, "customer_id": customer,
            "items": items or [{"product_id": self.product_id, "quantity": "1", "price": str(total), "amount": str(total)}],
            "payments": payments, "total_amount": str(total), "discount_amount": "0", **extra})

    async def create(self, data):
        from apps.sale.services import create_sale_idempotent
        async with self.Session() as s:
            sale, created = await create_sale_idempotent(s, data, cashier_id=None, company_id=self.company_id)
            await s.commit()
            return sale

    async def loaded(self, ext):
        from sqlalchemy.orm import selectinload

        from apps.sale.models import Sale
        async with self.Session() as s:
            return (await s.execute(select(Sale).where(Sale.external_id == ext)
                                    .options(selectinload(Sale.items), selectinload(Sale.payments)))).scalar_one()

    async def queued(self, ext):
        import json
        row = (await self.rows("SELECT payload FROM sync_queue WHERE external_id = :e AND entity_type = 'SALE'", e=ext))[0]
        return json.loads(row[0])

    async def balances(self, customer_id=None):
        from apps.customer.models import Customer, CustomerBalance
        async with self.Session() as s:
            customer = await s.get(Customer, customer_id or self.ali)
            rows = dict((await s.execute(select(CustomerBalance.currency, CustomerBalance.amount)
                                         .where(CustomerBalance.customer_id == customer.id))).all())
            return D(customer.balance), {k: D(v) for k, v in rows.items()}

    async def ledger(self, customer_id=None):
        return [(r[0], r[1], D(r[2])) for r in await self.rows(
            "SELECT transaction_type, currency, amount FROM customer_transactions WHERE customer_id = :c ORDER BY id",
            c=customer_id or self.ali)]



class SaleTests(SaleHelpers):
    async def test_plain_som_sale_is_exactly_as_before(self):
        """Valyuta maydonlari yuborilmagan sotuv: ustunlar standart, 1C payload'ida bitta ham yangi kalit yo'q."""
        await self.create(self.sale("S-UZS", 75000, [{"payment_type": "CASH", "amount": "50000", "cashbox_id": self.k1},
                                                     {"payment_type": "DEBT", "amount": "25000", "cashbox_id": self.k1}],
                                    customer=self.ali, debt_due_date="2026-12-01"))
        sale = await self.loaded("S-UZS")
        self.assertEqual((sale.currency, sale.currency_rate, sale.total_amount_cur, sale.total_amount), ("UZS", D("1"), None, D("75000.00")))
        self.assertEqual([(i.price_cur, i.amount_cur) for i in sale.items], [(None, None)])
        self.assertEqual([(p.payment_type.value, p.amount, p.currency, p.currency_rate, p.amount_cur, p.is_change) for p in sale.payments],
                         [("CASH", D("50000.00"), "UZS", D("1"), None, False), ("DEBT", D("25000.00"), "UZS", D("1"), None, False)])
        self.assertIsNotNone(sale.debt_due_date)
        self.assertEqual(await self.balances(), (D("-25000.00"), {"UZS": D("-25000.00")}))
        self.assertEqual(await self.ledger(), [("SALE", "UZS", D("75000.00")), ("PAYMENT", "UZS", D("50000.00"))])
        payload = await self.queued("S-UZS")
        self.assertEqual(set(payload), PLAIN_SALE_KEYS | {"debt_due_date"})
        self.assertEqual(set(payload["items"][0]), PLAIN_ITEM_KEYS)
        self.assertEqual([set(p) for p in payload["payments"]], [PLAIN_PAYMENT_KEYS, PLAIN_PAYMENT_KEYS])
        self.assertEqual([(p["payment_type"], p["amount"]) for p in payload["payments"]], [("CASH", "50000"), ("DEBT", "25000")])

    async def test_sale_in_dollars_paid_in_dollars(self):
        """Savat dollarda: so'mdagi summalar hisobotlar uchun o'z joyida, yonida valyutadagi asl qiymatlar."""
        await self.create(self.sale(
            "S-USD", 128500, [{"payment_type": "CASH", "amount": "128500", "cashbox_id": self.kusd, "currency": "usd",
                               "currency_rate": RATE, "amount_cur": "10.00"}],
            items=[{"product_id": self.product_id, "quantity": "2", "price": "64250", "amount": "128500",
                    "price_cur": "5", "amount_cur": "10.00"}],
            currency="USD", currency_rate=RATE, total_amount_cur="10.00"))
        sale = await self.loaded("S-USD")
        self.assertEqual((sale.currency, sale.currency_rate, sale.total_amount_cur, sale.total_amount),
                         ("USD", D("12850.000000"), D("10.00"), D("128500.00")))
        self.assertEqual([(i.price, i.amount, i.price_cur, i.amount_cur) for i in sale.items],
                         [(D("64250.00"), D("128500.00"), D("5.000000"), D("10.00"))])
        self.assertEqual([(p.payment_type.value, p.amount, p.currency, p.currency_rate, p.amount_cur, p.cashbox_id, p.is_change)
                          for p in sale.payments], [("CASH", D("128500.00"), "USD", D("12850.000000"), D("10.00"), self.kusd, False)])
        # Hisobotlar ko'radigan hisoblangan maydonlar — so'mda
        row = (await self.rows("SELECT (SELECT coalesce(sum(amount), 0) FROM payments WHERE sale_id = s.id AND payment_type <> 'DEBT') "
                               "FROM sales s WHERE external_id = 'S-USD'"))[0]
        self.assertEqual(D(row[0]), D("128500.00"))
        payload = await self.queued("S-USD")
        self.assertEqual(set(payload), PLAIN_SALE_KEYS | {"currency", "currency_rate", "total_amount_cur"})
        self.assertEqual((payload["currency"], payload["currency_rate"], payload["total_amount_cur"], payload["total_amount"]),
                         ("USD", "12850", "10.00", "128500"))
        self.assertEqual((payload["items"][0]["price_cur"], payload["items"][0]["amount_cur"], payload["items"][0]["amount"]),
                         ("5", "10.00", "128500"))
        self.assertEqual(payload["payments"], [{"payment_type": "CASH", "amount": "128500", "cashbox_id": self.kusd,
                                                "cashbox_external_id": "K-USD", "currency": "USD", "currency_rate": "12850",
                                                "amount_cur": "10.00", "is_change": False}])

    async def test_dollar_sale_on_credit_keeps_the_debt_in_dollars(self):
        """Dollarda qarzga sotilsa qarz dollarda yuradi: so'm balansiga tegilmaydi; aralash to'lov (dollar + so'm)."""
        await self.create(self.sale(
            "S-DEBT", 1285000, [
                {"payment_type": "CASH", "amount": "771000", "cashbox_id": self.kusd, "currency": "USD", "currency_rate": RATE, "amount_cur": "60"},
                {"payment_type": "CASH", "amount": "128500", "cashbox_id": self.k1},                      # so'mda: $10
                {"payment_type": "DEBT", "amount": "385500", "cashbox_id": self.k1, "amount_cur": "30"},     # valyuta — sotuvniki
            ], customer=self.ali, currency="USD", currency_rate=RATE, total_amount_cur="100.00", debt_due_date="2026-12-01"))
        sale = await self.loaded("S-DEBT")
        self.assertEqual([(p.payment_type.value, p.amount, p.currency, p.amount_cur) for p in sale.payments],
                         [("CASH", D("771000.00"), "USD", D("60.00")), ("CASH", D("128500.00"), "UZS", None),
                          ("DEBT", D("385500.00"), "USD", D("30.00"))])
        self.assertEqual(str(sale.debt_due_date), "2026-12-01")
        self.assertEqual(await self.balances(), (D("0.00"), {"USD": D("-30.00")}))
        self.assertEqual(await self.ledger(), [("SALE", "USD", D("100.00")), ("PAYMENT", "USD", D("70.00"))])
        # Kassa mijozni delta bilan oladi: dollar balansi o'zgarganda ham mijoz qatori «yangilangan» bo'ladi
        touched = (await self.rows("SELECT updated_at FROM customers WHERE id = :c", c=self.ali))[0][0]
        self.assertIsNotNone(touched)
        from apps.customer import debt
        from apps.customer.models import Customer
        async with self.Session() as s:
            customer = await s.get(Customer, self.ali)
            self.assertEqual(await debt.outstanding_debt(s, customer, "USD"), D("30.00"))
            self.assertEqual(await debt.outstanding_debt(s, customer, "UZS"), D("0"))
        payload = await self.queued("S-DEBT")
        self.assertEqual([(p["payment_type"], p["currency"], p["amount_cur"], p["amount"]) for p in payload["payments"]],
                         [("CASH", "USD", "60.00", "771000"), ("CASH", "UZS", "128500", "128500"), ("DEBT", "USD", "30.00", "385500")])

    async def test_fully_paid_dollar_sale_leaves_no_debt_despite_rounding(self):
        """Kurs yaxlitlashidan «o'zidan-o'zi» qarz paydo bo'lmaydi: valyutadagi sotuvda qarz — faqat aniq DEBT qatori."""
        rate = "12850.37"
        await self.create(self.sale(
            "S-ROUND", "1285037.00", [
                {"payment_type": "CASH", "amount": "500000", "cashbox_id": self.k1},                      # $38.91
                {"payment_type": "CASH", "amount": "785029.10", "cashbox_id": self.kusd, "currency": "USD", "currency_rate": rate,
                 "amount_cur": "61.09"},
            ], customer=self.ali, currency="USD", currency_rate=rate, total_amount_cur="100.00", debt_due_date="2026-12-01"))
        sale = await self.loaded("S-ROUND")
        self.assertIsNone(sale.debt_due_date)                               # qarz yo'q — muddat ham yo'q
        self.assertEqual(await self.balances(), (D("0.00"), {"USD": D("0.00")}))
        self.assertEqual(await self.ledger(), [("SALE", "USD", D("100.00")), ("PAYMENT", "USD", D("100.00"))])

    async def test_change_given_in_another_currency(self):
        """Mijoz dollar berdi, qaytim so'mda: dollar kassasiga kirim, so'm kassasidan chiqim (manfiy qator)."""
        await self.create(self.sale(
            "S-CHANGE", 1000000, [{"payment_type": "CASH", "amount": "1285000", "cashbox_id": self.kusd, "currency": "USD",
                                   "currency_rate": RATE, "amount_cur": "100"}],
            customer=self.ali, change=[{"amount": "285000", "cashbox_id": self.k1}], cash_received="1285000", change_amount="285000"))
        sale = await self.loaded("S-CHANGE")
        self.assertEqual((sale.currency, sale.total_amount_cur), ("UZS", None))
        self.assertEqual([(p.payment_type.value, p.amount, p.currency, p.amount_cur, p.cashbox_id, p.is_change) for p in sale.payments],
                         [("CASH", D("1285000.00"), "USD", D("100.00"), self.kusd, False),
                          ("CASH", D("-285000.00"), "UZS", None, self.k1, True)])
        by_box = dict((r[0], D(r[1])) for r in await self.rows(
            "SELECT cashbox_id, sum(amount) FROM payments WHERE sale_id = :i GROUP BY cashbox_id", i=sale.id))
        self.assertEqual(by_box, {self.kusd: D("1285000.00"), self.k1: D("-285000.00")})     # jami — sotuv summasi
        self.assertEqual(await self.balances(), (D("0.00"), {"UZS": D("0.00")}))               # to'liq to'langan — qarz yo'q
        payload = await self.queued("S-CHANGE")
        self.assertEqual((payload["currency"], payload["currency_rate"]), ("UZS", "1"))
        self.assertNotIn("total_amount_cur", payload)
        self.assertEqual([(p["amount"], p["currency"], p["is_change"]) for p in payload["payments"]],
                         [("1285000", "USD", False), ("-285000", "UZS", True)])
        # Qaytim valyutada ham bo'lishi mumkin (so'mdagi to'lovdan dollar qaytim)
        await self.create(self.sale(
            "S-CHANGE2", 100000, [{"payment_type": "CASH", "amount": "228500", "cashbox_id": self.k1}],
            change=[{"amount": "128500", "currency": "USD", "currency_rate": RATE, "amount_cur": "10", "cashbox_id": self.kusd}]))
        sale = await self.loaded("S-CHANGE2")
        self.assertEqual([(p.amount, p.currency, p.amount_cur, p.is_change) for p in sale.payments],
                         [(D("228500.00"), "UZS", None, False), (D("-128500.00"), "USD", D("-10.00"), True)])

    async def test_bad_currency_fields_are_refused_before_anything_is_written(self):
        from fastapi import HTTPException
        cases = (
            ({"currency": "USD"}, [{"payment_type": "CASH", "amount": "100", "cashbox_id": self.k1}], "CURRENCY_RATE_REQUIRED"),
            ({"currency": "US DOLLAR", "currency_rate": RATE}, [{"payment_type": "CASH", "amount": "100", "cashbox_id": self.k1}], "CURRENCY_INVALID"),
            ({}, [{"payment_type": "CASH", "amount": "100", "cashbox_id": self.kusd, "currency": "USD"}], "CURRENCY_RATE_REQUIRED"),
            ({}, [{"payment_type": "CASH", "amount": "100", "cashbox_id": self.k1, "currency": "$$"}], "CURRENCY_INVALID"),
        )
        for i, (extra, payments, code) in enumerate(cases):
            with self.assertRaises(HTTPException) as ctx:
                await self.create(self.sale(f"S-BAD{i}", 100, payments, **extra))
            self.assertEqual((ctx.exception.status_code, ctx.exception.detail["code"]), (400, code), extra)
        # DEBT qatori mijozsiz — avvalgidek 400
        with self.assertRaises(HTTPException) as ctx:
            await self.create(self.sale("S-BAD9", 100, [{"payment_type": "DEBT", "amount": "100", "currency": "USD", "currency_rate": RATE}],
                                        currency="USD", currency_rate=RATE))
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual((await self.rows("SELECT count(*) FROM sales"))[0][0], 0)
        self.assertEqual((await self.rows("SELECT count(*) FROM payments"))[0][0], 0)

    async def test_offline_sale_is_accepted_even_if_the_branch_switch_is_off(self):
        """Kassa oxirgi yuklangan kurs bilan sotgan: filialda keyin o'chirilgan / kurs yo'q bo'lsa ham sotuv yo'qolmaydi."""
        self.assertEqual((await self.settings(self.b1))["enabled"], False)
        await self.create(self.sale("S-OFF", 128500, [{"payment_type": "CASH", "amount": "128500", "cashbox_id": self.k1, "currency": "USD",
                                                       "currency_rate": "12849.99", "amount_cur": "10"}],
                                    currency="USD", currency_rate="12849.99", total_amount_cur="10"))
        sale = await self.loaded("S-OFF")
        self.assertEqual((sale.currency, sale.currency_rate), ("USD", D("12849.990000")))          # kassa kursi — o'zgarmagan
        # Takror yuborilsa — o'sha sotuv (idempotent)
        again = await self.create(self.sale("S-OFF", 128500, [], currency="USD", currency_rate="1"))
        self.assertEqual(again.id, sale.id)

    async def test_values_are_derived_when_the_till_sends_only_the_rate(self):
        """`*_cur` yuborilmasa — so'mdagi summa va kursdan hisoblanadi (2 kasr)."""
        await self.create(self.sale("S-DER", 36000, [{"payment_type": "CASH", "amount": "36000", "cashbox_id": self.kusd, "currency": "USD",
                                                      "currency_rate": RATE}],
                                    items=[{"product_id": self.product_id, "quantity": "3", "price": "12000", "amount": "36000"}],
                                    currency="USD", currency_rate=RATE))
        sale = await self.loaded("S-DER")
        self.assertEqual(sale.total_amount_cur, D("2.80"))
        self.assertEqual([(i.price_cur, i.amount_cur) for i in sale.items], [(D("0.933852"), D("2.80"))])
        self.assertEqual([p.amount_cur for p in sale.payments], [D("2.80")])


PLAIN_RETURN_KEYS = {"external_id", "sale_external_id", "customer_external_id", "branch_id", "branch_external_id",
                     "warehouse_external_id", "cashbox_external_id", "cashier_id", "cashier_1c_id", "cashier_name", "total_amount",
                     "debt_amount", "paid_amount", "discount_amount", "reason", "returned_at", "items", "payments"}


class ReturnHelpers(SaleHelpers):
    async def dollar_debt_sale(self, ext="S-D"):
        """$100 lik sotuv: $70 to'langan (dollar kassasiga), $30 qarzga."""
        return await self.create(self.sale(
            ext, 1285000, [
                {"payment_type": "CASH", "amount": "899500", "cashbox_id": self.kusd, "currency": "USD", "currency_rate": RATE, "amount_cur": "70"},
                {"payment_type": "DEBT", "amount": "385500", "cashbox_id": self.k1, "amount_cur": "30"},
            ], customer=self.ali, currency="USD", currency_rate=RATE, total_amount_cur="100.00",
            items=[{"product_id": self.product_id, "quantity": "10", "price": "128500", "amount": "1285000",
                    "price_cur": "10", "amount_cur": "100"}]))

    async def give_back(self, ext, sale_ext, total, payments, qty="5", **extra):
        from apps.sale.schemas import ReturnCreate
        from apps.sale.services import create_return_idempotent
        data = ReturnCreate(**{"external_id": ext, "sale_external_id": sale_ext, "total_amount": str(total),
                               "items": [{"product_id": self.product_id, "quantity": qty, "price": str(D(total) / D(qty)),
                                          "amount": str(total)}],
                               "payments": payments, **extra})
        async with self.Session() as s:
            ret, _ = await create_return_idempotent(s, data, cashier_id=None, company_id=self.company_id)
            await s.commit()
            return ret.id

    async def the_return(self, ext):
        from sqlalchemy.orm import selectinload

        from apps.sale.models import SaleReturn
        async with self.Session() as s:
            return (await s.execute(select(SaleReturn).where(SaleReturn.external_id == ext)
                                    .options(selectinload(SaleReturn.items), selectinload(SaleReturn.payments)))).scalar_one()

    async def return_payload(self, ext):
        import json
        row = (await self.rows("SELECT payload FROM sync_queue WHERE external_id = :e AND entity_type = 'RETURN' "
                               "AND operation = 'CREATE'", e=ext))[0]
        return json.loads(row[0])



class ReturnTests(ReturnHelpers):
    async def test_return_of_a_dollar_sale_reduces_the_dollar_debt(self):
        await self.dollar_debt_sale()
        self.assertEqual(await self.balances(), (D("0.00"), {"USD": D("-30.00")}))
        # Yarmini qaytaradi ($50): $30 qarzdan ayiriladi, $20 dollar bilan qaytariladi
        await self.give_back("R-D", "S-D", 642500, [
            {"payment_type": "CASH", "amount": "257000", "cashbox_id": self.kusd, "currency": "USD", "currency_rate": RATE, "amount_cur": "20"},
            {"payment_type": "DEBT", "amount": "385500", "amount_cur": "30"},
        ], total_amount_cur="50", debt_amount_cur="30")
        ret = await self.the_return("R-D")
        self.assertEqual((ret.currency, ret.currency_rate, ret.total_amount, ret.total_amount_cur, ret.debt_amount, ret.debt_amount_cur),
                         ("USD", D("12850.000000"), D("642500.00"), D("50.00"), D("385500.00"), D("30.00")))
        self.assertEqual(ret.paid_amount, D("257000.00"))
        self.assertEqual([(i.amount, i.price_cur, i.amount_cur) for i in ret.items], [(D("642500.00"), D("10.000000"), D("50.00"))])
        self.assertEqual([(p.payment_type.value, p.amount, p.currency, p.amount_cur, p.cashbox_id) for p in ret.payments],
                         [("CASH", D("257000.00"), "USD", D("20.00"), self.kusd), ("DEBT", D("385500.00"), "USD", D("30.00"), self.k1)])
        self.assertEqual(await self.balances(), (D("0.00"), {"USD": D("0.00")}))                 # dollar qarzi yopildi
        self.assertEqual((await self.ledger())[-1], ("RETURN", "USD", D("30.00")))
        payload = await self.return_payload("R-D")
        self.assertEqual(set(payload), PLAIN_RETURN_KEYS | {"currency", "currency_rate", "total_amount_cur", "debt_amount_cur"})
        self.assertEqual((payload["currency"], payload["currency_rate"], payload["total_amount_cur"], payload["debt_amount_cur"],
                          payload["debt_amount"], payload["paid_amount"]), ("USD", "12850", "50.00", "30.00", "385500.00", "257000.00"))
        self.assertEqual((payload["items"][0]["price_cur"], payload["items"][0]["amount_cur"]), ("10", "50.00"))
        self.assertEqual([(p["payment_type"], p["currency"], p["amount_cur"]) for p in payload["payments"]],
                         [("CASH", "USD", "20.00"), ("DEBT", "USD", "30.00")])

        # Qarzdan mijoz qarzidan ko'p ayirib bo'lmaydi (endi qarz yo'q)
        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as ctx:
            await self.give_back("R-D2", "S-D", 128500, [{"payment_type": "DEBT", "amount": "128500", "amount_cur": "10"}],
                                 qty="1", total_amount_cur="10", debt_amount_cur="10")
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertIn("exceeds customer debt", str(ctx.exception.detail))
        # Boshqa valyutada qaytarish deb yuborilsa — rad
        with self.assertRaises(HTTPException) as ctx:
            await self.give_back("R-D3", "S-D", 128500, [], qty="1", currency="EUR")
        self.assertEqual(ctx.exception.detail["code"], "CURRENCY_INVALID")

    async def test_old_till_returning_a_dollar_sale_closes_the_debt_automatically(self):
        """Eski kassa (qarz maydonisiz, hammasini «so'mda naqd qaytardim» deb): avvalgidek shu sotuvdan qolgan qarz
        yopiladi — dollarda; pul qatori shunga qisqaradi."""
        await self.dollar_debt_sale()
        await self.give_back("R-AUTO", "S-D", 642500, [{"payment_type": "CASH", "amount": "642500", "cashbox_id": self.k1}])
        ret = await self.the_return("R-AUTO")
        self.assertEqual((ret.currency, ret.total_amount_cur, ret.debt_amount_cur, ret.debt_amount), ("USD", D("50.00"), D("30.00"), D("385500.00")))
        self.assertEqual([(p.payment_type.value, p.amount, p.currency, p.amount_cur) for p in ret.payments],
                         [("CASH", D("257000.00"), "UZS", None), ("DEBT", D("385500.00"), "USD", D("30.00"))])
        self.assertEqual(await self.balances(), (D("0.00"), {"USD": D("0.00")}))

    async def test_cancelling_the_return_and_the_sale_moves_the_dollar_debt_back(self):
        from apps.sale.models import Sale, SaleReturn
        from apps.sale.services import cancel_return, cancel_sale
        from sqlalchemy.orm import selectinload

        await self.dollar_debt_sale()
        await self.give_back("R-C", "S-D", 642500, [{"payment_type": "DEBT", "amount": "385500", "amount_cur": "30"},
                                                    {"payment_type": "CASH", "amount": "257000", "cashbox_id": self.k1}],
                             total_amount_cur="50", debt_amount_cur="30")
        self.assertEqual((await self.balances())[1]["USD"], D("0.00"))
        async with self.Session() as s:
            ret = (await s.execute(select(SaleReturn).where(SaleReturn.external_id == "R-C")
                                   .options(selectinload(SaleReturn.items), selectinload(SaleReturn.payments),
                                            selectinload(SaleReturn.sale_rel).selectinload(Sale.items)))).scalar_one()
            snap = await cancel_return(s, ret, cancelled_by="admin", reason="adashib", company_id=self.company_id)
            await s.commit()
        self.assertEqual((snap["currency"], snap["customer_debt_restored"], snap["customer_debt_restored_cur"]),
                         ("USD", D("385500.00"), D("30.00")))
        self.assertEqual(await self.balances(), (D("0.00"), {"USD": D("-30.00")}))               # qarz dollarda tiklandi
        self.assertEqual((await self.ledger())[-1], ("CORRECTION", "USD", D("-30.00")))

        async with self.Session() as s:
            sale = (await s.execute(select(Sale).where(Sale.external_id == "S-D")
                                    .options(selectinload(Sale.items), selectinload(Sale.payments), selectinload(Sale.returns)))).scalar_one()
            snap = await cancel_sale(s, sale, cancelled_by="admin", reason="xato", company_id=self.company_id)
            await s.commit()
        self.assertEqual((snap["currency"], snap["customer_debt_reversed"], snap["customer_debt_reversed_cur"]),
                         ("USD", D("385500.00"), D("30.00")))
        self.assertEqual([(p["payment_type"].value, p["amount"], p["currency"], p["amount_cur"], p["is_change"]) for p in snap["reversed_payments"]],
                         [("CASH", D("899500.00"), "USD", D("70.00"), False)])
        self.assertEqual(await self.balances(), (D("0.00"), {"USD": D("0.00")}))                 # qarz yopildi, so'mga tegilmadi
        self.assertEqual((await self.ledger())[-1], ("CORRECTION", "USD", D("30.00")))

    async def test_plain_return_is_exactly_as_before(self):
        await self.create(self.sale("S-P", 100000, [{"payment_type": "CASH", "amount": "60000", "cashbox_id": self.k1},
                                                    {"payment_type": "DEBT", "amount": "40000", "cashbox_id": self.k1}],
                                    customer=self.ali,
                                    items=[{"product_id": self.product_id, "quantity": "10", "price": "10000", "amount": "100000"}]))
        await self.give_back("R-P", "S-P", 50000, [{"payment_type": "CASH", "amount": "10000", "cashbox_id": self.k1},
                                                   {"payment_type": "DEBT", "amount": "40000"}], debt_amount="40000")
        ret = await self.the_return("R-P")
        self.assertEqual((ret.currency, ret.currency_rate, ret.total_amount_cur, ret.debt_amount_cur, ret.debt_amount),
                         ("UZS", D("1"), None, None, D("40000.00")))
        self.assertEqual([(p.payment_type.value, p.amount, p.currency, p.amount_cur) for p in ret.payments],
                         [("CASH", D("10000.00"), "UZS", None), ("DEBT", D("40000.00"), "UZS", None)])
        self.assertEqual(await self.balances(), (D("0.00"), {"UZS": D("0.00")}))
        payload = await self.return_payload("R-P")
        self.assertEqual(set(payload), PLAIN_RETURN_KEYS)
        self.assertEqual([set(p) for p in payload["payments"]], [PLAIN_PAYMENT_KEYS, PLAIN_PAYMENT_KEYS])
        self.assertEqual(set(payload["items"][0]), {"product_id", "product_external_id", "quantity", "price", "discount", "amount"})

    async def test_som_sale_refunded_in_dollars(self):
        """So'mdagi sotuv puli dollar bilan qaytarildi: sentgacha yaxlitlanishi mumkin — so'mdagi yig'indi shu farq bilan qabul."""
        await self.create(self.sale("S-X", 100000, [{"payment_type": "CASH", "amount": "100000", "cashbox_id": self.k1}],
                                    items=[{"product_id": self.product_id, "quantity": "10", "price": "10000", "amount": "100000"}]))
        await self.give_back("R-X", "S-X", 100000, [{"payment_type": "CASH", "amount": "99973", "cashbox_id": self.kusd, "currency": "USD",
                                                     "currency_rate": RATE, "amount_cur": "7.78"}], qty="10")
        ret = await self.the_return("R-X")
        self.assertEqual((ret.currency, ret.total_amount_cur), ("UZS", None))
        self.assertEqual([(p.amount, p.currency, p.amount_cur) for p in ret.payments], [(D("99973.00"), "USD", D("7.78"))])
        from fastapi import HTTPException
        with self.assertRaises(HTTPException):                                # katta farq — xato, yaxlitlash emas
            await self.give_back("R-X2", "S-X", 100000, [{"payment_type": "CASH", "amount": "90000", "cashbox_id": self.kusd,
                                                          "currency": "USD", "currency_rate": RATE, "amount_cur": "7"}], qty="10")


class DebtTests(ReturnHelpers):
    async def test_dollar_and_som_debts_are_kept_apart(self):
        """Bir mijozda so'm qarzi ham, dollar qarzi ham: har biri o'z valyutasida, to'lov ham o'z valyutasidagi qarzni yopadi."""
        from apps.customer import debt, debt_due
        from apps.customer.models import Customer, CustomerTransactionType
        from apps.customer.services import record_customer_transaction
        from apps.kitchen.v2 import debt_ledger

        await self.create(self.sale("S-SOM", 100000, [{"payment_type": "DEBT", "amount": "100000", "cashbox_id": self.k1}],
                                    customer=self.ali, debt_due_date="2026-12-10"))
        await self.dollar_debt_sale("S-USD")                                    # $30 qarz
        self.assertEqual(await self.balances(), (D("-100000.00"), {"UZS": D("-100000.00"), "USD": D("-30.00")}))

        async with self.Session() as s:
            customer = await s.get(Customer, self.ali)
            rows = await debt_due.customer_debts(s, customer)
            self.assertEqual(sorted((r.external_id, r.currency, r.issued, r.outstanding) for r in rows),
                             [("S-SOM", "UZS", D("100000.00"), D("100000.00")), ("S-USD", "USD", D("30.00"), D("30.00"))])
            total = debt_due.summary(rows)["ALL"]
            self.assertEqual((total["n"], total["sum"], total["by_currency"]), (2, D("100000.00"), {"USD": D("30.00")}))
            # Ledger har valyutada alohida: so'mdagisi dollarni ko'rmaydi
            self.assertEqual((await debt_ledger.load(s, self.ali)).outstanding_total, D("100000.00"))
            self.assertEqual((await debt_ledger.load(s, self.ali, currency="USD")).outstanding_total, D("30.00"))
            self.assertEqual(await debt.outstanding_debt(s, customer, "USD"), D("30.00"))
            # Hamma qarzdorlar ro'yxati: so'm balansi manfiy bo'lmasa ham dollar qarzi bor mijoz ko'rinadi
            listed = await debt_due.open_debts(s)
            self.assertEqual({(r.external_id, r.currency) for r in listed}, {("S-SOM", "UZS"), ("S-USD", "USD")})

        # Dollar qarzini dollarda to'laydi — so'm qarzi o'zgarmaydi
        async with self.Session() as s:
            customer = (await s.execute(select(Customer).where(Customer.id == self.ali).with_for_update())).scalar_one()
            await debt.check_debt_collection(s, customer, D("20"), "USD")
            await record_customer_transaction(s, customer, transaction_type=CustomerTransactionType.PAYMENT, amount=D("20"),
                                              company_id=self.company_id, cashbox_id=self.kusd, payment_type="CASH", currency="USD")
            await s.commit()
        self.assertEqual(await self.balances(), (D("-100000.00"), {"UZS": D("-100000.00"), "USD": D("-10.00")}))
        async with self.Session() as s:
            customer = await s.get(Customer, self.ali)
            rows = {r.external_id: r for r in await debt_due.customer_debts(s, customer)}
            self.assertEqual((rows["S-USD"].outstanding, rows["S-SOM"].outstanding), (D("10.00"), D("100000.00")))
            # Qolgan dollar qarzidan ko'p undirib bo'lmaydi (B01 qoidasi valyuta bo'yicha)
            from fastapi import HTTPException
            with self.assertRaises(HTTPException):
                await debt.check_debt_collection(s, customer, D("10.01"), "USD")

    async def test_dollar_debt_paid_in_som_at_the_till(self):
        """Dollar qarzi so'mda to'landi: qarz dollarda kamayadi, kassaga tushgan so'm va kurs yozuvda va 1C payload'ida."""
        import json

        from fastapi import HTTPException, Response

        from apps.customer.routes import create_customer_transaction
        from apps.customer.schemas import CustomerTransactionCreate
        from apps.customer.services import transaction_fingerprint

        await self.dollar_debt_sale("S-PAY")                                    # $30 qarz
        async with self.Session() as s:
            adm = await s.merge(self.adm)
            tx = await create_customer_transaction(
                CustomerTransactionCreate(customer_id=self.ali, transaction_type="PAYMENT", amount="20", currency="usd",
                                          cashbox_id=self.k1, payment_type="CASH", received_currency="uzs",
                                          received_amount="257000", received_rate=RATE, idempotency_key="pay-1"),
                Response(), session=s, current_user=adm, idempotency_key=None)
            self.assertEqual((tx.currency, tx.amount, tx.received_currency, tx.received_amount, tx.received_rate, tx.cashbox_id),
                             ("USD", D("20.00"), "UZS", D("257000.00"), D("12850.000000"), self.k1))
            self.assertEqual(D(tx.balance_after), D("-10.00"))
        self.assertEqual(await self.balances(), (D("0.00"), {"USD": D("-10.00")}))
        row = (await self.rows("SELECT payload FROM sync_queue WHERE entity_type = 'PAYMENT' ORDER BY id DESC LIMIT 1"))[0]
        payload = json.loads(row[0])
        self.assertEqual((payload["amount"], payload["currency"], payload["received_currency"], payload["received_amount"],
                          payload["received_rate"]), ("20.00", "USD", "UZS", "257000.00", "12850"))
        # Qolgan qarzdan ko'p undirib bo'lmaydi — dollarda hisoblanadi
        async with self.Session() as s:
            adm = await s.merge(self.adm)
            with self.assertRaises(HTTPException) as ctx:
                await create_customer_transaction(
                    CustomerTransactionCreate(customer_id=self.ali, transaction_type="PAYMENT", amount="10.01", currency="USD",
                                              cashbox_id=self.k1, payment_type="CASH"),
                    Response(), session=s, current_user=adm, idempotency_key=None)
            self.assertEqual(ctx.exception.status_code, 409)
            # Summasiz «boshqa valyutada» — rad
            with self.assertRaises(HTTPException) as ctx:
                await create_customer_transaction(
                    CustomerTransactionCreate(customer_id=self.ali, transaction_type="PAYMENT", amount="5", currency="USD",
                                              cashbox_id=self.k1, payment_type="CASH", received_currency="UZS"),
                    Response(), session=s, current_user=adm, idempotency_key=None)
            self.assertEqual(ctx.exception.detail["code"], "CURRENCY_INVALID")
        # Oddiy to'lov: yangi maydonlar yozuvga ham, 1C payload'iga ham, so'rov iziga ham qo'shilmaydi
        async with self.Session() as s:
            adm = await s.merge(self.adm)
            tx = await create_customer_transaction(
                CustomerTransactionCreate(customer_id=self.ali, transaction_type="PAYMENT", amount="10", currency="USD",
                                          cashbox_id=self.kusd, payment_type="CASH", idempotency_key="pay-2"),
                Response(), session=s, current_user=adm, idempotency_key=None)
            self.assertEqual((tx.received_currency, tx.received_amount, tx.received_rate), (None, None, None))
            old_shape = transaction_fingerprint(customer_id=self.ali, transaction_type=tx.transaction_type, amount=D("10"),
                                                cashbox_id=self.kusd, payment_type="CASH", currency="USD", sale_id=None, note=None)
            self.assertEqual(tx.idempotency_hash, old_shape)                    # deploydan oldingi iz bilan bir xil
        payload = json.loads((await self.rows("SELECT payload FROM sync_queue WHERE entity_type = 'PAYMENT' ORDER BY id DESC LIMIT 1"))[0][0])
        self.assertEqual(set(payload), {"external_id", "customer_id", "customer_external_id", "amount", "currency", "payment_type",
                                        "cashbox_id", "cashbox_external_id", "note", "paid_at"})
        self.assertEqual(await self.balances(), (D("0.00"), {"USD": D("0.00")}))

    async def test_only_dollar_debtor_is_listed(self):
        """So'm balansi 0, lekin dollarda qarzdor mijoz ham «Qarz muddatlari» da chiqadi."""
        from apps.customer import debt_due
        await self.dollar_debt_sale("S-ONLY")
        async with self.Session() as s:
            listed = await debt_due.open_debts(s)
        self.assertEqual([(r.external_id, r.currency, r.outstanding) for r in listed], [("S-ONLY", "USD", D("30.00"))])


class ShiftReportTests(SaleHelpers):
    async def test_shift_report_shows_foreign_money_per_cashbox(self):
        """Smena hisoboti so'mda qoladi; valyutada pul tushgan bo'lsa `extra.by_currency` — kassa × valyuta, o'z
        valyutasida (qaytim ayirilgan). So'mdagi oddiy smenada bu kalit umuman yo'q."""
        from datetime import datetime, timedelta

        from apps.station import shift_reports
        from apps.station.models import PosStation

        async with self.Session() as s:
            st = PosStation(name="Kassa 1", branch_id=self.b1, is_active=True)
            s.add(st)
            await s.commit()
            station_id = st.id
        since, until = datetime.now() - timedelta(hours=1), datetime.now() + timedelta(hours=1)

        await self.create(self.sale("S-R1", 50000, [{"payment_type": "CASH", "amount": "50000", "cashbox_id": self.k1}], station_id=station_id))
        async with self.Session() as s:
            report = await shift_reports.compute(s, await s.get(PosStation, station_id), since, until)
        self.assertNotIn("by_currency", report["extra"])                       # oddiy smena — hisobot avvalgidek
        self.assertEqual(set(report["receipts"][0]["payments"][0]), {"type", "amount"})

        # $100 olindi (dollar kassasiga), qaytim 285 000 so'm; yana $10 lik valyutadagi sotuv
        await self.create(self.sale("S-R2", 1000000, [{"payment_type": "CASH", "amount": "1285000", "cashbox_id": self.kusd, "currency": "USD",
                                                       "currency_rate": RATE, "amount_cur": "100"}],
                                    change=[{"amount": "285000", "cashbox_id": self.k1}], station_id=station_id))
        await self.create(self.sale("S-R3", 128500, [{"payment_type": "CASH", "amount": "128500", "cashbox_id": self.kusd, "currency": "USD",
                                                      "currency_rate": RATE, "amount_cur": "10"}],
                                    currency="USD", currency_rate=RATE, total_amount_cur="10", station_id=station_id))
        async with self.Session() as s:
            report = await shift_reports.compute(s, await s.get(PosStation, station_id), since, until)
        self.assertEqual((report["sales"], report["gross"], report["received"]), (3, D("1178500.00"), D("1178500.00")))   # so'mda, sof
        self.assertEqual(report["extra"]["by_currency"], [
            {"cashbox_id": self.kusd, "name": "Naqd dollar", "currency": "USD", "amount_cur": "110.00", "amount": "1413500.00", "count": 2}])
        by_box = {r["cashbox_id"]: r["amount"] for r in report["extra"]["by_cashbox"]}
        self.assertEqual(by_box, {self.kusd: "1413500.00", self.k1: "-235000.00"})     # so'm kassasi: +50 000 − 285 000 qaytim
        pays = {r["number"]: r["payments"] for r in report["receipts"]}
        self.assertEqual(pays["S-R2"], [{"type": "CASH", "amount": "1285000.00", "currency": "USD", "amount_cur": "100.00"},
                                        {"type": "CASH", "amount": "-285000.00", "is_change": True}])


def _req(path, query: str = ""):
    from starlette.requests import Request
    return Request({"type": "http", "http_version": "1.1", "method": "GET", "scheme": "https", "server": ("market.test", 443),
                    "client": ("127.0.0.1", 0), "root_path": "", "path": path, "raw_path": path.encode(),
                    "query_string": query.encode(), "headers": [(b"host", b"market.test")]})


class AdminTests(CurrencyBase):
    async def page(self, user=None):
        from apps.retail_admin import di
        from apps.retail_admin.currency_pages import currency_page
        di._current_section.set("currency")
        async with self.Session() as s:
            return (await currency_page(_req("/retail-admin/currency"), session=s, user=user or self.adm)).body.decode()

    async def post(self, fn, section="currency", user=None, **kwargs):
        from apps.retail_admin import di
        di._current_section.set(section)
        async with self.Session() as s:
            return (await fn(session=s, user=user or self.adm, **kwargs)).headers["location"]

    async def test_section_and_roles(self):
        from apps.retail_admin import di
        self.assertEqual(di.SECTIONS["currency"], "Valyuta kurslari")
        self.assertEqual((di.ROLE_ACCESS["ADMIN"]["currency"], di.ROLE_ACCESS["MANAGER"]["currency"], di.ROLE_ACCESS["CEO"]["currency"]),
                         ("rw", "ro", "ro"))
        self.assertNotIn("currency", di.ROLE_ACCESS["CASHIER"])
        self.assertEqual(di.section_of("/retail-admin/currency/rates"), "currency")
        self.assertEqual(di.section_of("/retail-admin/branches/3/currency-sale"), "branches")
        from apps.ai_chat import scope
        self.assertEqual(scope.TABLE_SECTIONS["currency_rates"], "currency")

    async def test_rates_page_branch_switch_and_cashbox_currency(self):
        from apps.branch.models import Branch
        from apps.currency import service
        from apps.retail_admin import di
        from apps.retail_admin.currency_pages import (branch_currency_sale, currency_branch_toggle, currency_cashbox,
                                                      currency_rate_add, currency_rate_delete)
        from apps.retail_admin.routes import branches_page, cashboxes_page
        from apps.sale.models import Cashbox
        from urllib.parse import unquote

        html = await self.page()
        for needle in ("Kurs hali yuklanmagan", "Kurs yuklanmagan", "CURRENCY_RATE", "Avval kurs yuklang", 'action="/retail-admin/currency/rates"',
                       "Naqd dollar", "Markaz", "Chilonzor"):
            self.assertIn(needle, html, needle)

        # Kurs yo'q — filialda yoqib bo'lmaydi (ikkala joydan ham)
        for fn, section in ((currency_branch_toggle, "currency"), (branch_currency_sale, "branches")):
            loc = unquote(await self.post(fn, section, branch_id=self.b1, on="1"))
            self.assertIn("err=", loc)
            self.assertIn("avval kamida bitta valyuta kursini yuklang", loc)
        async with self.Session() as s:
            self.assertFalse((await s.get(Branch, self.b1)).currency_sale_enabled)

        # Kurs kiritish: noto'g'ri qiymatlar rad, to'g'risi saqlanadi
        for bad in ({"currency": "USD", "rate": "0"}, {"currency": "USD", "rate": "abc"}, {"currency": "USD", "custom": "$$$", "rate": "5"},
                    {"currency": "UZS", "rate": "1"}, {"currency": "USD", "rate": "5", "valid_from": "kecha"}):
            loc = await self.post(currency_rate_add, **{"custom": "", "valid_from": "", "branch_id": "", **bad})
            self.assertIn("err=", loc, bad)
        loc = unquote(await self.post(currency_rate_add, currency="USD", custom="", rate="12 850,5", valid_from="", branch_id=""))
        self.assertIn("1 USD = 12850.5 so'm", loc)
        await self.post(currency_rate_add, currency="USD", custom="chf", rate="14500", valid_from="", branch_id=str(self.b2))
        rows = await self.rows("SELECT currency, rate, branch_id, source, created_by FROM currency_rates ORDER BY id")
        self.assertEqual([(r[0], D(r[1]), r[2], r[3]) for r in rows], [("USD", D("12850.5"), None, "ADMIN"), ("CHF", D("14500"), self.b2, "ADMIN")])

        # Endi yoqsa bo'ladi
        self.assertIn("msg=", await self.post(currency_branch_toggle, branch_id=self.b1, on="1"))
        self.assertEqual((await self.settings(self.b1))["enabled"], True)
        self.assertEqual((await self.settings(self.b2))["enabled"], False)
        self.assertIn("msg=", await self.post(branch_currency_sale, "branches", branch_id=self.b2, on="1"))
        self.assertEqual(sorted(r["currency"] for r in (await self.settings(self.b2))["rates"]), ["CHF", "USD"])

        # Kassa valyutasi
        self.assertIn("msg=", await self.post(currency_cashbox, cashbox_id=self.k1, currency="eur"))
        self.assertIn("err=", await self.post(currency_cashbox, cashbox_id=self.k1, currency="EURO €"))
        self.assertIn("err=", await self.post(currency_cashbox, cashbox_id=99999, currency="EUR"))
        async with self.Session() as s:
            self.assertEqual((await s.get(Cashbox, self.k1)).currency, "EUR")
        await self.post(currency_cashbox, cashbox_id=self.k1, currency="")
        async with self.Session() as s:
            self.assertIsNone((await s.get(Cashbox, self.k1)).currency)

        html = await self.page()
        for needle in ("12850.5", "AQSh dollari", "2 ta filialda ishlayapti", "Ishlayapti: ", "Filialning o‘z kursi: CHF 14500",
                       'action="/retail-admin/currency/cashboxes/', "Kurslar tarixi", "qo‘lda", 'action="/retail-admin/currency/rates/'):
            self.assertIn(needle, html, needle)

        # «Filiallar» va «Kassalar» sahifalaridagi belgilar
        di._current_section.set("branches")
        async with self.Session() as s:
            page = (await branches_page(_req("/retail-admin/branches"), session=s, user=self.adm)).body.decode()
        self.assertIn(">valyuta<", page)
        self.assertIn(f'action="/retail-admin/branches/{self.b1}/currency-sale"', page)
        self.assertIn("yoqilgan — o‘chirish", page)
        di._current_section.set("cashboxes")
        async with self.Session() as s:
            page = (await cashboxes_page(_req("/retail-admin/cashboxes"), session=s, user=self.adm)).body.decode()
        self.assertIn(">USD</span>", page)

        # Faqat ko'radigan rol (menejer): ko'radi, o'zgartira olmaydi
        html = await self.page(self.manager)
        self.assertIn("12850.5", html)
        for absent in ('action="/retail-admin/currency/rates"', 'action="/retail-admin/currency/branches/', 'action="/retail-admin/currency/cashboxes/'):
            self.assertNotIn(absent, html, absent)
        for fn, kwargs in ((currency_rate_add, {"currency": "USD", "custom": "", "rate": "1", "valid_from": "", "branch_id": ""}),
                           (currency_branch_toggle, {"branch_id": self.b1, "on": ""}),
                           (currency_cashbox, {"cashbox_id": self.k1, "currency": "USD"}),
                           (currency_rate_delete, {"rate_id": 1})):
            self.assertIn("err=", await self.post(fn, user=self.manager, **kwargs))
        self.assertIn("err=", await self.post(branch_currency_sale, "branches", user=self.manager, branch_id=self.b1, on=""))
        self.assertEqual((await self.settings(self.b1))["enabled"], True)

        # Oxirgi kurs olib tashlansa — yoqilgan filial ham xuddi o'chirilgandek bo'ladi (kassa so'mda)
        usd_id = (await self.rows("SELECT id FROM currency_rates WHERE currency = 'USD'"))[0][0]
        self.assertIn("msg=", await self.post(currency_rate_delete, rate_id=usd_id))
        self.assertIn("err=", await self.post(currency_rate_delete, rate_id=usd_id))          # ikkinchi marta — topilmaydi
        self.assertEqual(await self.settings(self.b1), {"enabled": False, "base": "UZS", "rates": []})
        self.assertEqual((await self.settings(self.b2))["enabled"], True)                      # unda CHF kursi bor
        async with self.Session() as s:
            self.assertFalse(await service.can_enable(s, self.b1))
        self.assertIn("valyuta: kurs yo‘q", (await self._branches_page()))
        # O'chirish har doim mumkin
        self.assertIn("msg=", await self.post(currency_branch_toggle, branch_id=self.b1, on=""))

    async def _branches_page(self, user=None, query=""):
        from apps.retail_admin import di
        from apps.retail_admin.routes import branches_page
        di._current_section.set("branches")
        async with self.Session() as s:
            return (await branches_page(_req("/retail-admin/branches", query), session=s, user=user or self.adm)).body.decode()

    async def _flags(self):
        return [bool(r[0]) for r in await self.rows("SELECT currency_sale_enabled FROM branches ORDER BY id")]

    async def test_company_switch_turns_every_branch_on_and_off(self):
        """Kompaniya darajasi: bir bosishda hamma filial. Alohida belgi saqlanmaydi — holat filiallardan o'qiladi."""
        from apps.retail_admin import di
        from apps.retail_admin.currency_pages import branch_currency_sale, company_currency_sale, currency_company_toggle
        from urllib.parse import unquote

        self.assertEqual(di.section_of("/retail-admin/branches/currency-sale"), "branches")
        self.assertEqual(di.section_of("/retail-admin/currency/branches"), "currency")
        ON, OFF = 'action="/retail-admin/branches/currency-sale"><input type="hidden" name="on" value="1">', "Hamma filialda o‘chirish"

        # Kurs yo'q — hech bir filial yoqilmaydi (ikkala sahifadan ham), tugma o'chiq
        for fn, section in ((company_currency_sale, "branches"), (currency_company_toggle, "currency")):
            loc = unquote(await self.post(fn, section, on="1"))
            self.assertIn("err=", loc)
            self.assertIn("avval kamida bitta valyuta kursini yuklang", loc)
        self.assertEqual(await self._flags(), [False, False])
        page = await self._branches_page()
        self.assertIn("Valyutada savdo — butun kompaniya", page)
        self.assertIn('disabled title="Avval valyuta kursini yuklang"', page)
        self.assertNotIn(OFF, page)

        # Kurs faqat bitta filialda — o'shanisi yoqiladi, kursi yo'q filial nomi bilan aytiladi
        await self.rate("CHF", "14500", branch=self.b2)
        loc = unquote(await self.post(company_currency_sale, "branches", on="1"))
        self.assertIn("msg=", loc)
        self.assertIn("1 ta filialda yoqildi", loc)
        self.assertIn("Markaz", loc)
        self.assertEqual(await self._flags(), [False, True])
        page = await self._branches_page()
        self.assertIn("1 / 2 filialda", page)
        self.assertIn(ON, page)
        self.assertIn(OFF, page)                                         # qisman — ikkala tugma ham

        # Kompaniya kursi bor — hamma filialda yoqiladi, kassalar oladi
        await self.rate("USD", "12850")
        loc = unquote(await self.post(currency_company_toggle, on="1"))
        self.assertIn("hamma filialda yoqildi (2 ta)", loc)
        self.assertEqual(await self._flags(), [True, True])
        self.assertEqual([(await self.settings(b))["enabled"] for b in (self.b1, self.b2)], [True, True])
        self.assertIn("allaqachon yoqilgan", unquote(await self.post(company_currency_sale, "branches", on="1")))
        page = await self._branches_page(query="q=Markaz")               # qidiruv kompaniya holatini buzmaydi
        self.assertIn("Hamma filialda yoqilgan (2 ta)", page)
        self.assertNotIn(ON, page)
        self.assertIn(OFF, page)
        self.assertIn("kompaniya: hamma filialda yoqilgan", await self.page())

        # Alohida filial tugmasi avvalgidek ishlaydi — kompaniya holati «qisman» bo'ladi
        self.assertIn("msg=", await self.post(branch_currency_sale, "branches", branch_id=self.b1, on=""))
        self.assertEqual(await self._flags(), [False, True])
        self.assertIn("kompaniya: 1 / 2 filialda", await self.page())

        # Faqat ko'radigan rol: holatni ko'radi, o'zgartira olmaydi
        for fn, section in ((company_currency_sale, "branches"), (currency_company_toggle, "currency")):
            self.assertIn("err=", await self.post(fn, section, user=self.manager, on=""))
        self.assertEqual(await self._flags(), [False, True])
        self.assertNotIn('action="/retail-admin/currency/branches"', await self.page(self.manager))
        self.assertIn("kompaniya: 1 / 2 filialda", await self.page(self.manager))

        # O'chirish — hamma filialda, kurs bo'lsa ham bo'lmasa ham
        loc = unquote(await self.post(company_currency_sale, "branches", on=""))
        self.assertIn("hamma filialda o'chirildi", loc)
        self.assertEqual(await self._flags(), [False, False])
        self.assertEqual([(await self.settings(b))["enabled"] for b in (self.b1, self.b2)], [False, False])
        self.assertIn("allaqachon o'chiq", unquote(await self.post(currency_company_toggle, on="")))


if __name__ == "__main__":
    unittest.main()
