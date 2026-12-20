"""Markaziy bank kursi — ixtiyoriy manba (`apps/currency/cbu.py`, egasining talabi 2026-12-19).

Tugma bilan yuklash va standart O'CHIQ avtomatik yuklash. Sinov saytga CHIQMAYDI: yagona tarmoq so'rovi
(`cbu._download`) almashtiriladi; javob shakli haqiqiy saytnikidek (`Ccy`, `Rate`, `Nominal`, `Date`, `CcyNm_UZ`).
"""
import unittest
from datetime import datetime, timedelta
from decimal import Decimal as D
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import unquote

from sqlalchemy import select

from tests import test_multi_currency as M

TODAY = datetime.now().date()


def payload(day=None, usd="12118.67"):
    stamp = (day or TODAY).strftime("%d.%m.%Y")
    return [
        {"id": 68, "Code": "840", "Ccy": "USD", "CcyNm_UZ": "AQSH dollari", "Nominal": "1", "Rate": usd, "Date": stamp},
        {"id": 21, "Code": "978", "Ccy": "EUR", "CcyNm_UZ": "EVRO", "Nominal": "1", "Rate": "14210.35", "Date": stamp},
        {"id": 33, "Code": "392", "Ccy": "JPY", "CcyNm_UZ": "Yaponiya iyenasi", "Nominal": "1", "Rate": "77.52", "Date": stamp},
        {"id": 30, "Code": "360", "Ccy": "IDR", "CcyNm_UZ": "Indoneziya rupiyasi", "Nominal": "10", "Rate": "6.59", "Date": stamp},
        {"id": 99, "Code": "000", "Ccy": "ZZZ", "CcyNm_UZ": "Yangi valyuta", "Nominal": "1", "Rate": "5", "Date": stamp},
        {"id": 1, "Ccy": "UZS", "Nominal": "1", "Rate": "1", "Date": stamp},                 # so'm — tashlanadi
        {"id": 2, "Ccy": "GBP", "Nominal": "1", "Rate": "x", "Date": stamp},                 # buzuq — tashlanadi
        "bu qator emas",
    ]


class PureTests(unittest.TestCase):
    def test_the_site_answer_is_read_per_one_unit(self):
        from apps.currency import cbu, money

        found = cbu.parse(payload())
        self.assertEqual(sorted(found), ["EUR", "IDR", "JPY", "USD", "ZZZ"])
        self.assertEqual((found["USD"].rate, found["USD"].day, found["USD"].name), (D("12118.670000"), TODAY, None))
        self.assertEqual(found["IDR"].rate, D("0.659000"))                                   # 10 birlik uchun berilgan
        self.assertEqual(found["ZZZ"].name, "Yangi valyuta")                                 # ro'yxatda yo'q — saytdagi nomi
        self.assertEqual(cbu.parse({"xato": 1}), {})

        self.assertEqual(cbu.codes_of("usd, EUR;rub  sum USD"), ["USD", "EUR", "RUB"])
        with self.assertRaises(money.CurrencyError):
            cbu.codes_of("USD, $")
        # Dunyo valyutalari: nom bor, asosiy ro'yxat bilan kesishmaydi
        self.assertEqual(money.name_of("JPY"), "Yaponiya iyenasi")
        self.assertEqual(money.name_of("USD"), "AQSh dollari")
        self.assertFalse(set(money.WORLD) & set(money.KNOWN))
        self.assertGreaterEqual(len(money.WORLD) + len(money.KNOWN), 74)
        self.assertTrue(cbu.listed("CHF") and not cbu.listed("ZZZ"))


@unittest.skipUnless(M.TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class CbuTests(M.AdminTests):
    for _name in [n for n in dir(M.AdminTests) if n.startswith("test_")]:
        vars()[_name] = None
    del _name

    async def asyncSetUp(self):
        await super().asyncSetUp()
        from apps.currency import cbu

        self.cbu = cbu
        cbu._cache = None
        self.calls, self.answer = 0, payload()

        async def download():
            self.calls += 1
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer

        self._download = patch.object(cbu, "_download", download)
        self._download.start()
        self.addCleanup(self._download.stop)

    def publish(self, answer):
        """Saytda yangi javob (kesh ham tozalanadi)."""
        self.answer, self.cbu._cache = answer, None

    async def load(self, codes, force):
        async with self.Session() as s:
            result = await self.cbu.load(s, self.company_id, codes, force=force)
            await s.commit()
        return result

    async def current(self, at=None):
        from apps.currency import service

        async with self.Session() as s:
            return {r.currency: (r.rate, r.source) for r in await service.current_rates(s, None, company_id=self.company_id, at=at)}

    async def count(self):
        return (await self.rows("SELECT count(*) FROM currency_rates"))[0][0]

    async def auto(self):
        return (await self.rows("SELECT cbu_auto_currencies FROM companies WHERE id = :id", id=self.company_id))[0][0]

    async def test_the_button_loads_the_official_rate_from_now(self):
        await self.rate("USD", "12500")                                                     # qo'lda kiritilgan
        result = await self.load(["USD", "IDR", "XXX"], force=True)
        self.assertEqual(([c for c, _r, _d in result["loaded"]], result["missing"]), (["USD", "IDR"], ["XXX"]))
        self.assertEqual(await self.current(), {"USD": (D("12118.670000"), "CBU"), "IDR": (D("0.659000"), "CBU")})
        before = await self.count()
        await self.load(["USD", "IDR"], force=True)                                          # yana bosildi — tarix ko'paymaydi
        self.assertEqual((await self.count(), self.calls), (before, 1))                      # sayt bir marta so'raldi (kesh)
        self.assertIn("1 USD = 12118.67 so'm", self.cbu.loaded_text(result))
        self.assertIn("Markaziy bank ro'yxatida yo'q: XXX", self.cbu.loaded_text(result))

    async def test_automatic_load_writes_each_date_once_and_keeps_a_manual_rate(self):
        from apps.currency import service

        self.assertEqual([c for c, _r, _d in (await self.load(["USD"], force=False))["loaded"]], ["USD"])
        # Sinovda ikkala kurs bir soniyada yoziladi (kalit bir xil bo'lib, bitta qatorga tushardi) — yuklash «ertalab» bo'lgan
        async with self.eng.begin() as conn:
            await conn.execute(M.text("UPDATE currency_rates SET valid_from = valid_from - interval '1 hour' WHERE source = 'CBU'"))
        await self.rate("USD", "12500")                                                     # administrator tuzatdi
        self.assertEqual((await self.load(["USD"], force=False))["same"], ["USD"])
        self.assertEqual((await self.current())["USD"], (D("12500.000000"), "ADMIN"))        # qo'lda kiritilgani kuchda

        # Administrator Markaziy bank kursini olib tashladi — avtomatik yuklash uni tiriltirmaydi, tugma tiriltiradi
        row_id = (await self.rows("SELECT id FROM currency_rates WHERE source = 'CBU'"))[0][0]
        async with self.Session() as s:
            await service.delete_rate(s, row_id, company_id=self.company_id)
            await s.commit()
        self.assertEqual((await self.load(["USD"], force=False))["loaded"], [])
        self.assertEqual(await self.rows("SELECT count(*) FROM currency_rates WHERE source = 'CBU' AND deleted_at IS NULL"), [(0,)])

        # Ertangi sana e'lon qilindi — o'sha kundan amal qiladi; bugun qo'lda kiritilgani qoladi
        tomorrow = TODAY + timedelta(days=1)
        self.publish(payload(tomorrow, usd="12200"))
        self.assertEqual([c for c, _r, _d in (await self.load(["USD"], force=False))["loaded"]], ["USD"])
        self.assertEqual((await self.current())["USD"], (D("12500.000000"), "ADMIN"))
        noon = datetime.combine(tomorrow, datetime.min.time()) + timedelta(hours=12)
        self.assertEqual((await self.current(at=noon))["USD"], (D("12200.000000"), "CBU"))

    async def test_a_silent_site_changes_nothing(self):
        self.publish(TimeoutError("sayt jim"))
        before = await self.count()
        with self.assertRaises(self.cbu.CbuError) as failed:
            await self.load(["USD"], force=True)
        self.assertIn("Markaziy bank sayti javob bermadi", str(failed.exception))
        self.assertEqual(await self.count(), before)

    async def test_the_page_loads_now_and_switches_the_daily_load(self):
        from apps.retail_admin.currency_pages import currency_cbu_auto, currency_cbu_load

        page = await self.page()
        self.assertIn("Markaziy bank kursi", page)
        self.assertIn("avtomatik yuklash o‘chiq", page)                                      # standart — o'chiq
        self.assertIn('action="/retail-admin/currency/cbu/load"', page)
        self.assertIn('<option value="JPY">Yaponiya iyenasi</option>', page)                 # dunyo valyutalari
        self.assertNotIn('action="/retail-admin/currency/cbu/load"', await self.page(self.manager))

        loc = unquote(await self.post(currency_cbu_load, codes=["USD"], more="jpy"))
        self.assertIn("Markaziy bank kursi yuklandi: 1 USD = 12118.67 so'm, 1 JPY = 77.52 so'm", loc)
        self.assertEqual(sorted(await self.current()), ["JPY", "USD"])
        self.assertIn("Markaziy bank", await self.page())
        for kwargs in (dict(codes=[], more=""), dict(codes=["USD"], more="$$")):
            self.assertIn("err=", await self.post(currency_cbu_load, **kwargs))
        self.assertIn("err=", await self.post(currency_cbu_load, user=self.manager, codes=["USD"], more=""))

        # Har kuni o'zi: ro'yxat saqlanadi va darhol yuklanadi
        self.assertEqual(await self.auto(), "")
        loc = unquote(await self.post(currency_cbu_auto, codes=["USD", "EUR"], more="", off=""))
        self.assertIn("Har kuni o'zi yuklanadi: USD, EUR", loc)
        self.assertEqual((await self.auto(), sorted(await self.current())), ("USD,EUR", ["EUR", "JPY", "USD"]))
        self.assertIn("har kuni o‘zi yuklanadi: USD, EUR", await self.page())
        self.assertIn("kurs e'lon qilmaydi: ZZZ", unquote(await self.post(currency_cbu_auto, codes=["USD"], more="ZZZ", off="")))
        self.assertIn("err=", await self.post(currency_cbu_auto, user=self.manager, codes=["USD"], more="", off=""))
        self.assertEqual(await self.auto(), "USD,EUR")

        # Sayt jim — sozlama baribir saqlanadi
        self.publish(TimeoutError("sayt jim"))
        loc = unquote(await self.post(currency_cbu_auto, codes=["USD", "RUB"], more="", off=""))
        self.assertIn("keyinroq o'zi yuklanadi", loc)
        self.assertEqual(await self.auto(), "USD,RUB")
        self.assertIn("o'chirildi", unquote(await self.post(currency_cbu_auto, codes=[], more="", off="1")))
        self.assertEqual(await self.auto(), "")

    async def test_the_worker_asks_the_site_only_for_companies_that_turned_it_on(self):
        tenancy = self.tenancy

        async def tenants():
            return [SimpleNamespace(id=1)]

        with patch.object(tenancy, "list_tenants", tenants), patch.object(tenancy, "tenant_session", lambda _tid: self.Session()):
            self.assertEqual(await self.cbu.sweep_once(), {"companies": 0, "rates": 0})
            self.assertEqual(self.calls, 0)                                                  # hech kim yoqmagan — so'rov yo'q
            async with self.Session() as s:
                from apps.company.models import Company
                (await s.execute(select(Company).where(Company.id == self.company_id))).scalar_one().cbu_auto_currencies = "USD,EUR"
                await s.commit()
            self.assertEqual(await self.cbu.sweep_once(), {"companies": 1, "rates": 2})
            self.assertEqual(await self.cbu.sweep_once(), {"companies": 0, "rates": 0})      # shu sana — qayta yozilmaydi
            self.assertEqual((await self.current())["EUR"], (D("14210.350000"), "CBU"))
            self.publish(TimeoutError("sayt jim"))
            self.assertEqual(await self.cbu.sweep_once(), {"companies": 0, "rates": 0})      # yiqilmaydi


if __name__ == "__main__":
    unittest.main()
