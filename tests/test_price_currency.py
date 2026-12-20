"""Valyutadagi narx (docs/MULTI_CURRENCY.md 11): 1C / xodim API / admin panel narxni dollar, yevro … da yozadi —
`prices.price` so'mda (amaldagi kurs bilan, yaxlitlangan), asl narx yonida; kurs yuklanmagan valyuta — xato; kurs
o'zgarsa narx qayta hisoblanadi va kassaga deltada boradi. So'mdagi narx — bayt-bayt avvalgidek.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_price_currency.py' -v
"""
import os
import unittest
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, patch
from urllib.parse import unquote, urlencode

from tests import test_multi_currency as TM   # klass nomi modulga olinmaydi — ota testlar bu yerda qayta yurmasin

D = Decimal
TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


class ConversionTests(unittest.TestCase):
    def test_som_value_and_rounding(self):
        from apps.currency import prices as P
        self.assertEqual(P.to_som(D("10"), D("12850.5")), D("128505.00"))
        self.assertEqual(P.to_som(D("9.99"), D("12850.5")), D("128376.00"))          # 128 376.495 — yarmi yuqoriga
        self.assertEqual(P.to_som(D("9.99"), D("12850.5"), 100), D("128400.00"))
        self.assertEqual(P.to_som(D("9.99"), D("12850.5"), 1000), D("128000.00"))
        self.assertEqual(P.to_som(D("2.5"), D("142"), 50), D("350.00"))
        self.assertEqual(P.to_som(D("0.01"), D("12850"), 1000), D("129.00"))         # musbat narx 0 bo'lib qolmaydi
        self.assertEqual(P.to_som(D("0"), D("12850"), 100), D("0.00"))
        self.assertEqual(P.to_som(D("1"), D("12850"), 7), D("12850.00"))              # ruxsat etilmagan qadam — 1
        self.assertEqual([P.round_step(v) for v in (None, "", "100", 500, "abc", 3)], [1, 1, 100, 500, 1, 1])
        self.assertEqual([P.amount_text(v) for v in (D("10"), D("10.5"), D("0.125"), D("1234.5"), D("0"))],
                         ["10.00", "10.50", "0.125", "1 234.50", "0.00"])
        self.assertEqual(P.label(D("12.000000"), "EUR"), "12.00 EUR")

    def test_currency_codes(self):
        from apps.currency import prices as P
        for raw in (None, "", " UZS ", "uzs", "сум", "СУМ.", "so'm", "so‘m", "SUM", "860", "сўм"):
            self.assertEqual(P.parse_code(raw), "UZS", raw)
        self.assertEqual([P.parse_code(c) for c in ("usd", " EUR ", "USD.", "rub")], ["USD", "EUR", "USD", "RUB"])
        for bad in ("ДОЛЛАР", "US$", "U", "US DOLLAR"):
            with self.assertRaises(P.PriceCurrencyError) as ctx:
                P.parse_code(bad)
            self.assertEqual(ctx.exception.code, "CURRENCY_INVALID")
            self.assertTrue(ctx.exception.raw.startswith("invalid currency code"))

    def test_1c_error_texts(self):
        from apps.base.errors import explain_sync_error
        cases = {
            "price (product P-1): currency EUR has no rate loaded": ("CURRENCY_RATE_MISSING", "EUR kursi yuklanmagan"),
            "price (product P-1): currency GBP has no company-wide rate loaded": ("CURRENCY_RATE_MISSING", "kompaniya kursi"),
            "price (product P-1): currency USD price needs a company": ("CURRENCY_NEEDS_COMPANY", "faqat so'mda"),
            "price (product P-1): invalid currency code 'ДОЛЛАР'": ("INVALID_VALUE", "valyuta kodi noto'g'ri"),
        }
        for raw, (code, needle) in cases.items():
            got = explain_sync_error(raw)
            self.assertEqual((got["entity"], got["item"], got["code"]), ("narx", "product P-1", code), raw)
            self.assertIn(needle, got["message"])

    def test_runtime_guarantee_and_head(self):
        import importlib.util

        from config import tenancy
        spec = importlib.util.spec_from_file_location("mig", "migrations/versions/aq6c2d3e4f5a_price_currency.py")
        mig = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mig)
        runtime = {(t, c): d for t, c, d in tenancy.RUNTIME_COLUMNS}
        for table, column, ddl in mig.COLUMNS:
            self.assertEqual(runtime.get((table, column)), ddl, f"{table}.{column}")

    def test_response_keeps_the_old_keys(self):
        """Kassa / MXManager kontrakti: avvalgi kalitlar joyida, `price` so'mda, `currency` — uning valyutasi."""
        from apps.product.schemas import PriceResponse
        row = PriceResponse(id=1, product_id=2, branch_id=None, company_id=3, price=D("15000"), currency="UZS",
                            created_at=datetime(2026, 11, 22)).model_dump(mode="json")
        for key in ("id", "product_id", "branch_id", "company_id", "product_external_id", "branch_external_id", "price",
                    "currency", "scale_plu", "created_at", "updated_at"):
            self.assertIn(key, row)
        self.assertEqual((row["price_cur"], row["price_currency"], row["currency_rate"]), (None, None, None))


def _form_req(path: str, data: dict):
    from starlette.requests import Request
    body = urlencode(data).encode()

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}
    return Request({"type": "http", "http_version": "1.1", "method": "POST", "scheme": "https", "server": ("market.test", 443),
                    "client": ("127.0.0.1", 0), "root_path": "", "path": path, "raw_path": path.encode(), "query_string": b"",
                    "headers": [(b"host", b"market.test"), (b"content-type", b"application/x-www-form-urlencoded")]}, receive)


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class PriceCurrencyTests(TM.CurrencyBase):
    async def seed(self):
        await super().seed()
        from apps.product.models import Product
        from apps.user.models import User, UserType
        async with self.Session() as s:
            p2 = Product(name="Choy", company_id=self.company_id, external_id="P-2")
            p3 = Product(name="Shakar", company_id=self.company_id, external_id="P-3")
            self.cashier = User(username="kassir", email="k@c.uz", password="x", user_type=UserType.CASHIER,
                                company_id=self.company_id, branch_id=self.b1)
            s.add_all([p2, p3, self.cashier])
            await s.commit()
            self.p2, self.p3 = p2.id, p3.id

    async def price_rows(self, product_id):
        return await self.rows(
            "SELECT branch_id, price, currency, price_cur, price_currency, currency_rate FROM prices "
            "WHERE product_id = :p ORDER BY branch_id NULLS FIRST", p=product_id)

    async def product_touched(self, product_id):
        return (await self.rows("SELECT updated_at FROM products WHERE id = :p", p=product_id))[0][0]

    async def test_1c_price_in_dollars_is_kept_in_som_with_the_original(self):
        await self.rate("USD", "12850.5")
        await self.rate("USD", 12900, branch=self.b2)                     # filialning o'z kursi (yangiroq)
        await self.rate("GBP", 16000, branch=self.b2)                     # faqat filialda — kompaniya kursi yo'q
        result = await self.from_1c("PRICE", [
            {"product_external_id": "P-1", "price": 10, "currency": "usd", "branch_id": 0},        # kompaniya narxi
            {"product_external_id": "P-1", "price": "10,00", "currency": "USD", "branch_external_id": "F-02"},
            {"product_external_id": "P-2", "price": 15000, "currency": "UZS", "branch_id": 0},      # avvalgidek
            {"product_external_id": "P-3", "price": 7000, "branch_id": 0},                          # kalitsiz — so'm
            {"product_external_id": "P-2", "price": 5, "currency": "EUR", "branch_id": self.b1},    # kurs yo'q
            {"product_external_id": "P-2", "price": 5, "currency": "ДОЛЛАР", "branch_id": self.b1},
            {"product_external_id": "P-3", "price": 3, "currency": "GBP", "branch_id": 0},          # kompaniya kursi yo'q
            {"product_external_id": "P-3", "price": 3, "currency": "GBP", "branch_external_id": "F-02"},
        ])
        self.assertEqual((result.created, len(result.errors)), (5, 3), result.errors)
        from apps.base.errors import explain_sync_error
        self.assertEqual(sorted(explain_sync_error(e)["code"] for e in result.errors),
                         ["CURRENCY_RATE_MISSING", "CURRENCY_RATE_MISSING", "INVALID_VALUE"])
        self.assertEqual(await self.price_rows(self.product_id), [
            (None, D("128505.00"), "UZS", D("10.000000"), "USD", D("12850.500000")),
            (self.b2, D("129000.00"), "UZS", D("10.000000"), "USD", D("12900.000000")),
        ])
        self.assertEqual(await self.price_rows(self.p2), [(None, D("15000.00"), "UZS", None, None, None)])
        self.assertEqual(await self.price_rows(self.p3), [
            (None, D("7000.00"), "UZS", None, None, None),
            (self.b2, D("48000.00"), "UZS", D("3.000000"), "GBP", D("16000.000000"))])

        # So'mda qayta yuborilsa — valyuta belgilari tozalanadi, keyingi kurs unga tegmaydi
        again = await self.from_1c("PRICE", [{"product_external_id": "P-1", "price": 130000, "branch_id": 0}])
        self.assertEqual((again.updated, again.errors), (1, []))
        self.assertEqual((await self.price_rows(self.product_id))[0], (None, D("130000.00"), "UZS", None, None, None))
        await self.from_1c("CURRENCY_RATE", [{"currency": "USD", "rate": 13000}])
        self.assertEqual((await self.price_rows(self.product_id))[0][1], D("130000.00"))

    async def test_som_prices_are_written_exactly_as_before(self):
        """Kalit / qiymat avvalgidek saqlanadi: valyuta ustunlari bo'sh, `currency` 1C yuborganicha."""
        result = await self.from_1c("PRICE", [
            {"product_external_id": "P-1", "price": "600 000 so'm", "currency": "сум", "branch_id": 0},
            {"product_external_id": "P-2", "price": 1500, "currency": "860", "branch_id": 0},
            {"product_external_id": "P-3", "price": 900, "branch_id": 0},
        ])
        self.assertEqual((result.created, result.errors), (3, []))
        rows = await self.rows("SELECT product_id, price, currency, price_cur, price_currency, currency_rate FROM prices ORDER BY product_id")
        self.assertEqual(rows, [(self.product_id, D("600000.00"), "сум", None, None, None),
                                (self.p2, D("1500.00"), "860", None, None, None),
                                (self.p3, D("900.00"), "UZS", None, None, None)])

    async def test_rate_changes_reprice_and_reach_the_till(self):
        from apps.currency import prices as P
        from apps.currency import service
        # Kurs kaliti — (valyuta, sana): bir soniyada ikki kurs bitta qator bo'lmasin, birinchisi bir soat oldin
        await self.rate("USD", 12850, when=datetime.now().replace(microsecond=0) - timedelta(hours=1))
        await self.from_1c("PRICE", [{"product_external_id": "P-1", "price": 10, "currency": "USD", "branch_id": 0}])
        before = await self.product_touched(self.product_id)

        # 1C dan yangi kurs — narx shu tranzaksiyada qayta hisoblanadi, tovar deltaga tushadi
        await self.from_1c("CURRENCY_RATE", [{"currency": "USD", "rate": 13000}])
        self.assertEqual((await self.price_rows(self.product_id))[0][1:], (D("130000.00"), "UZS", D("10.000000"), "USD", D("13000.000000")))
        after = await self.product_touched(self.product_id)
        self.assertGreater(after, before)
        catalog = await self.catalog(updated_after=before)
        self.assertEqual([p["id"] for p in catalog["products"]], [self.product_id])

        # Kelajak sanali kurs — o'z vaqtida (fon vazifa)
        tomorrow = datetime.now().replace(microsecond=0) + timedelta(days=1)
        await self.from_1c("CURRENCY_RATE", [{"currency": "USD", "rate": 13500, "date": tomorrow.isoformat()}])
        self.assertEqual((await self.price_rows(self.product_id))[0][1], D("130000.00"))
        async with self.Session() as s:
            self.assertEqual(await P.reprice(s), 0)                                    # hali kuchga kirmagan
            self.assertEqual(await P.reprice(s, at=tomorrow + timedelta(minutes=1)), 1)
            await s.rollback()

        # Kurs o'zgarmasa — hech narsa yozilmaydi, tovarga tegilmaydi
        touched = await self.product_touched(self.product_id)
        async with self.Session() as s:
            self.assertEqual(await P.reprice(s), 0)
            await s.commit()
        self.assertEqual(await self.product_touched(self.product_id), touched)

        # Kurs olib tashlansa — avvalgi amaldagi kurs; hammasi olib tashlansa — oxirgi so'mdagi narx turadi
        ids = [r[0] for r in await self.rows("SELECT id FROM currency_rates WHERE currency = 'USD' ORDER BY valid_from DESC")]
        async with self.Session() as s:
            await service.delete_rate(s, ids[1], company_id=self.company_id)        # 13000 (bugungi)
            await P.reprice(s, company_id=self.company_id)
            await s.commit()
        self.assertEqual((await self.price_rows(self.product_id))[0][1], D("128500.00"))
        async with self.Session() as s:
            for rid in ids:
                await service.delete_rate(s, rid, company_id=self.company_id)
            self.assertEqual(await P.reprice(s, company_id=self.company_id), 0)
            await s.commit()
        self.assertEqual((await self.price_rows(self.product_id))[0][1:3], (D("128500.00"), "UZS"))

    async def test_rate_only_change_touches_nothing(self):
        """Kurs o'zgardi, yaxlitlangan so'mdagi narx esa yo'q — faqat kurs belgisi: narx versiyasi va tovar deltasi tinch."""
        from apps.company.models import Company
        from apps.currency import prices as P
        await self.rate("USD", 12850, when=datetime.now().replace(microsecond=0) - timedelta(hours=1))
        await self.from_1c("PRICE", [{"product_external_id": "P-1", "price": 10, "currency": "USD", "branch_id": 0}])
        async with self.Session() as s:
            await P.set_round_step(s, await s.get(Company, self.company_id), 1000)
            await s.commit()
        stamp = (await self.rows("SELECT updated_at FROM prices WHERE product_id = :p", p=self.product_id))[0][0]
        touched = await self.product_touched(self.product_id)
        await self.from_1c("CURRENCY_RATE", [{"currency": "USD", "rate": "12850.4"}])
        self.assertEqual((await self.price_rows(self.product_id))[0][1:], (D("129000.00"), "UZS", D("10.000000"), "USD", D("12850.400000")))
        self.assertEqual((await self.rows("SELECT updated_at FROM prices WHERE product_id = :p", p=self.product_id))[0][0], stamp)
        self.assertEqual(await self.product_touched(self.product_id), touched)

    async def test_rounding_step(self):
        from apps.company.models import Company
        from apps.currency import money
        from apps.currency import prices as P
        await self.rate("USD", "12850.5")
        await self.from_1c("PRICE", [{"product_external_id": "P-1", "price": "9.99", "currency": "USD", "branch_id": 0}])
        self.assertEqual((await self.price_rows(self.product_id))[0][1], D("128376.00"))
        async with self.Session() as s:
            company = await s.get(Company, self.company_id)
            with self.assertRaises(money.CurrencyError):
                await P.set_round_step(s, company, "7")
            self.assertTrue(await P.set_round_step(s, company, "100"))
            self.assertFalse(await P.set_round_step(s, company, 100))
            await s.commit()
        self.assertEqual((await self.price_rows(self.product_id))[0][1], D("128400.00"))
        await self.from_1c("PRICE", [{"product_external_id": "P-2", "price": "1.01", "currency": "USD", "branch_id": 0}])
        self.assertEqual((await self.price_rows(self.p2))[0][1], D("13000.00"))   # yangi narx ham shu qadam bilan

    async def catalog(self, updated_after=None):
        from apps.sync.routes import get_catalog
        async with self.Session() as s:
            res = await get_catalog(session=s, current_user=self.cashier, updated_after=updated_after,
                                    warehouse_id=None, limit=1000, offset=0, after_id=None)
            return res.model_dump(mode="json")

    async def test_till_catalog_gets_som_price_and_the_original(self):
        await self.rate("USD", "12850.5")
        await self.from_1c("PRICE", [{"product_external_id": "P-1", "price": 10, "currency": "USD", "branch_id": 0},
                                     {"product_external_id": "P-2", "price": 15000, "branch_id": 0}])
        body = await self.catalog()
        rows = {p["id"]: p["prices"] for p in body["products"]}
        dollar, som = rows[self.product_id][0], rows[self.p2][0]
        self.assertEqual((dollar["price"], dollar["currency"]), ("128505.00", "UZS"))       # kassa / MXManager — so'm
        self.assertEqual((D(dollar["price_cur"]), dollar["price_currency"], D(dollar["currency_rate"])),
                         (D("10"), "USD", D("12850.5")))
        self.assertEqual((som["price"], som["currency"], som["price_cur"], som["price_currency"], som["currency_rate"]),
                         ("15000.00", "UZS", None, None, None))

    async def test_dry_run_writes_nothing(self):
        from apps.sync.services import apply_from_1c
        await self.rate("USD", 12850)
        async with self.Session() as s:
            result = await apply_from_1c(s, "PRICE", [{"product_external_id": "P-1", "price": 10, "currency": "USD", "branch_id": 0}],
                                         default_company_id=self.company_id)
            self.assertEqual(result.created, 1)
            await s.rollback()
        self.assertEqual(await self.price_rows(self.product_id), [])

    async def test_staff_api(self):
        from fastapi import HTTPException

        from apps.product.routes import upsert_price
        from apps.product.schemas import PriceUpsert
        await self.rate("EUR", 14100)
        async with self.Session() as s:
            out = await upsert_price(PriceUpsert(product_id=self.product_id, price=D("2.5"), currency="eur"), session=s,
                                     current_user=self.adm)
            self.assertEqual((out.price, out.currency, out.price_cur, out.price_currency), (D("35250.00"), "UZS", D("2.5"), "EUR"))
        for currency, code in (("USD", "CURRENCY_RATE_MISSING"), ("ДОЛЛАР", "CURRENCY_INVALID")):
            async with self.Session() as s:
                with self.assertRaises(HTTPException) as ctx:
                    await upsert_price(PriceUpsert(product_id=self.product_id, price=D("3"), currency=currency), session=s,
                                       current_user=self.adm)
                self.assertEqual((ctx.exception.status_code, ctx.exception.detail["code"]), (400, code))
        self.assertEqual((await self.price_rows(self.product_id))[0][1], D("35250.00"))     # o'zgarmagan
        async with self.Session() as s:
            out = await upsert_price(PriceUpsert(product_id=self.product_id, price=D("40000")), session=s, current_user=self.adm)
            self.assertEqual((out.price, out.currency, out.price_cur), (D("40000"), "UZS", None))

    async def test_admin_price_form_and_currency_page(self):
        from apps.product.models import Product
        from apps.retail_admin import di
        from apps.retail_admin.currency_pages import currency_price_reprice, currency_price_round
        from apps.retail_admin.routes import _price_branch_view, _price_texts, product_set_price
        from sqlalchemy import select
        from sqlalchemy.orm import selectinload

        async def set_price(price, currency="", branch=""):
            di._current_section.set("products")
            data = {"price": price, "currency": currency, "branch_id": branch}
            async with self.Session() as s:
                resp = await product_set_price(_form_req(f"/retail-admin/products/{self.product_id}/price", data),
                                               product_id=self.product_id, price=price, branch_id=branch, scale_plu="",
                                               production_date="", end_date="", currency=currency, session=s, user=self.adm)
                return unquote(resp.headers["location"])

        self.assertIn("Narx saqlanmadi: USD kursi", await set_price("10", "USD", str(self.b1)))
        self.assertIn("kompaniya kursi (filialsiz)", await set_price("10", "USD"))
        await self.rate("USD", 12850)
        self.assertIn("msg=", await set_price("10", "USD"))
        self.assertEqual((await self.price_rows(self.product_id))[0][1:5], (D("128500.00"), "UZS", D("10.000000"), "USD"))
        self.assertIn("msg=", await set_price("5", "", str(self.b1)))                          # filialda — so'mda
        async with self.Session() as s:
            product = (await s.execute(select(Product).options(selectinload(Product.prices))
                                       .where(Product.id == self.product_id))).scalar_one()
            view = _price_branch_view(product, [], {})
            texts = _price_texts(product, {})
        company_row = [r for r in view["rows"] if r["is_company"]][0]
        self.assertEqual((company_row["cur_text"], company_row["cur_rate"]), ("10.00 USD", "1 USD = 12850 so'm"))
        self.assertEqual([r["cur_text"] for r in view["rows"] if not r["is_company"]], [""])
        self.assertIn("10.00 USD dan o'girilgan", texts[1])

        # «Valyuta kurslari» → «Valyutadagi narxlar»
        html = await self.page()
        for needle in ('id="narxlar"', "Valyutadagi narxlar", "1 <small>ta tovar</small>", "kompaniya kursi 12850",
                       'action="/retail-admin/currency/prices/round"', 'action="/retail-admin/currency/prices/reprice"',
                       "CURRENCY_RATE_MISSING"):
            self.assertIn(needle, html, needle)
        self.assertIn("msg=", await self.post(currency_price_round, step="1000"))
        self.assertEqual((await self.price_rows(self.product_id))[0][1], D("129000.00"))      # 128 500 — yarmi yuqoriga
        self.assertIn("err=", await self.post(currency_price_round, step="3"))
        self.assertIn("o'zgarish yo'q", unquote(await self.post(currency_price_reprice)))
        # Faqat ko'radigan rol: forma yo'q, yozish rad
        html = await self.page(self.manager)
        self.assertIn("Valyutadagi narxlar", html)
        self.assertNotIn('action="/retail-admin/currency/prices/round"', html)
        self.assertIn("err=", await self.post(currency_price_round, user=self.manager, step="1"))
        self.assertIn("err=", await self.post(currency_price_reprice, user=self.manager))

    async def page(self, user=None):
        from apps.retail_admin import di
        from apps.retail_admin.currency_pages import currency_page
        di._current_section.set("currency")
        async with self.Session() as s:
            return (await currency_page(TM._req("/retail-admin/currency"), session=s, user=user or self.adm)).body.decode()

    async def post(self, fn, section="currency", user=None, **kwargs):
        from apps.retail_admin import di
        di._current_section.set(section)
        async with self.Session() as s:
            return (await fn(session=s, user=user or self.adm, **kwargs)).headers["location"]

    async def test_background_sweep(self):
        from types import SimpleNamespace

        from apps.currency import price_worker
        await self.rate("USD", 12850)
        await self.from_1c("PRICE", [{"product_external_id": "P-1", "price": 10, "currency": "USD", "branch_id": 0}])
        # Kurs qo'lda (qayta hisoblashsiz) o'zgardi — fon vazifa tuzatadi
        async with self.eng.begin() as conn:
            from sqlalchemy import text
            await conn.execute(text("UPDATE currency_rates SET rate = 13000"))
        with patch.object(price_worker.tenancy, "list_tenants", AsyncMock(return_value=[SimpleNamespace(id=1)])), \
                patch.object(price_worker.tenancy, "tenant_session", side_effect=lambda tid: self.Session()):
            self.assertEqual(await price_worker.sweep_once(), {"tenants": 1, "prices": 1})
            self.assertEqual(await price_worker.sweep_once(), {"tenants": 0, "prices": 0})
        self.assertEqual((await self.price_rows(self.product_id))[0][1], D("130000.00"))


if __name__ == "__main__":
    unittest.main()
