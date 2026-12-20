"""«Valyutada savdo» — kompaniya darajasi «Kompaniyalar» sahifasida (egasining talabi 2026-12-19).

Qator menyusi va qo'shish / tahrirlash dialogi: bir bosishda hamma filial, tanlov `companies.currency_sale_enabled` da
saqlanadi va yangi filial shu holatda tug'iladi. Filial tugmasi va «Filiallar» / «Valyuta kurslari» sahifalaridagi
kompaniya tugmasi avvalgidek — ularni `tests/test_multi_currency.py` qo'riqlaydi.
"""
import unittest
from unittest.mock import patch
from urllib.parse import unquote

from sqlalchemy import select

from tests import test_customer_payments_page as P
from tests import test_stock_lot_fixes as F


@unittest.skipUnless(P.TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class CompanyCurrencyTests(F.CompanyFormTests):
    for _name in [n for n in dir(F.CompanyFormTests) if n.startswith("test_")]:
        vars()[_name] = None
    del _name

    async def _branch(self, name, company_id=None):
        from apps.branch.models import Branch

        async with self.tenancy.tenant_session(self.tid) as s:
            b = Branch(name=name, company_id=company_id or self.tid)
            s.add(b)
            await s.commit()
            return b.id

    async def _rate(self, currency="USD", rate="12850", branch=None):
        from apps.currency import service

        async with self.tenancy.tenant_session(self.tid) as s:
            await service.set_rate(s, company_id=self.tid, branch_id=branch, currency=currency, rate=rate, source="ADMIN")
            await s.commit()

    async def _state(self, company_id=None):
        """(kompaniya tanlovi, {filial nomi: yoqilganmi})."""
        from apps.branch.models import Branch
        from apps.company.models import Company

        cid = company_id or self.tid
        async with self.tenancy.tenant_session(self.tid) as s:
            choice = (await s.execute(select(Company.currency_sale_enabled).where(Company.id == cid))).scalar_one()
            rows = (await s.execute(select(Branch.name, Branch.currency_sale_enabled)
                                    .where(Branch.company_id == cid))).all()
        return bool(choice), {name: bool(on) for name, on in rows}

    async def _switch(self, on, user=None):
        from apps.retail_admin.currency_pages import company_row_currency_sale

        return unquote((await company_row_currency_sale(self.tid, on=on, user=user or self.sa)).headers["location"])

    async def _page(self):
        from apps.retail_admin.routes import companies_page

        async with self.tenancy.tenant_session(self.tid) as s:
            return (await companies_page(P.req("/retail-admin/companies"), session=s, user=self.sa)).body.decode()

    async def test_row_menu_switches_every_branch_and_keeps_the_choice(self):
        from apps.retail_admin import di

        self.assertEqual(di.section_of(f"/retail-admin/companies/{self.tid}/currency-sale"), "companies")
        action = f'action="/retail-admin/companies/{self.tid}/currency-sale"'
        page = await self._page()
        self.assertIn(action + '><input type="hidden" name="on" value="1">', page)       # menyuda «yoqish»
        self.assertNotIn("Valyutada savdoni o‘chirish", page)
        self.assertIn('data-currency_sale="0"', page)
        self.assertEqual(page.count('name="currency_sale" value="1"'), 2)                 # ikkala dialogda
        self.assertEqual(page.count('name="currency_present"'), 1)                        # faqat tahrirlashda

        # Kurs yo'q — yoqilmaydi, tanlov ham saqlanmaydi
        loc = await self._switch("1")
        self.assertIn("err=", loc)
        self.assertIn("avval kamida bitta valyuta kursini yuklang", loc)
        self.assertEqual(await self._state(), (False, {"Chilonzor": False}))

        # Kurs faqat bitta filialda — o'shanisi yoqiladi, ikkinchisi nomi bilan aytiladi; tanlov saqlanadi
        second = await self._branch("Yunusobod")
        await self._rate("CHF", "14500", branch=second)
        loc = await self._switch("1")
        self.assertIn("1 ta filialda yoqildi", loc)
        self.assertIn("Chilonzor", loc)
        self.assertEqual(await self._state(), (True, {"Chilonzor": False, "Yunusobod": True}))
        page = await self._page()
        self.assertIn("1 / 2", page)
        self.assertIn("Valyutada savdoni yoqish", page)
        self.assertIn("Valyutada savdoni o‘chirish", page)
        self.assertIn('data-currency_sale="1"', page)

        # Kompaniya kursi yuklandi — hamma filialda; yangi filial YOQILGAN holda tug'iladi
        await self._rate()
        self.assertIn("hamma filialda yoqildi (2 ta)", await self._switch("1"))
        await self._branch("Sergeli")
        self.assertEqual(await self._state(), (True, {"Chilonzor": True, "Yunusobod": True, "Sergeli": True}))
        page = await self._page()
        self.assertIn("3 / 3", page)
        self.assertNotIn("Valyutada savdoni yoqish", page)

        # O'chirish — hamma filialda; yangi filial yana o'chiq tug'iladi
        self.assertIn("hamma filialda o'chirildi", await self._switch(""))
        await self._branch("Olmazor")
        choice, flags = await self._state()
        self.assertFalse(choice)
        self.assertEqual(set(flags.values()), {False})

        # Faqat SUPERADMIN
        self.assertIn("Faqat SUPERADMIN", await self._switch("1", user=self.adm))
        self.assertFalse((await self._state())[0])

    async def test_a_company_without_branches_keeps_the_choice_for_new_ones(self):
        from apps.currency import service

        other = self.tid + 1000                                # filiali yo'q kompaniya
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual(await service.switch_company(s, other, True),
                             (True, "Valyutada savdo yoqildi — filial qo'shilganda shu holatda ochiladi"))
            await s.commit()
        await self._branch("Yangi filial", company_id=other)
        self.assertEqual(await self._state(other), (True, {"Yangi filial": True}))
        self.assertEqual(await self._state(), (False, {"Chilonzor": False}))               # qo'shni kompaniyaga tegmaydi

    async def test_the_edit_dialog_applies_the_switch_only_when_it_changed(self):
        from apps.company.models import Company

        await self._branch("Yunusobod")
        await self._rate()

        # Tugmasiz forma (eski sahifa, MX Agent) — holat o'zgarmaydi
        await self._update(currency_sale="1")
        self.assertEqual(await self._state(), (False, {"Chilonzor": False, "Yunusobod": False}))

        loc = unquote((await self._update(currency_present="1", currency_sale="1")).headers["location"])
        self.assertIn("hamma filialda yoqildi (2 ta)", loc)
        self.assertEqual(await self._state(), (True, {"Chilonzor": True, "Yunusobod": True}))

        # Bitta filial qo'lda o'chirilgan — boshqa maydonni tahrirlash uni qayta yoqmaydi
        from apps.branch.models import Branch
        async with self.tenancy.tenant_session(self.tid) as s:
            (await s.execute(select(Branch).where(Branch.name == "Yunusobod"))).scalar_one().currency_sale_enabled = False
            await s.commit()
        loc = unquote((await self._update(currency_present="1", currency_sale="1", inn="123456789")).headers["location"])
        self.assertTrue(loc.endswith("msg=Saqlandi"), loc)
        self.assertEqual(await self._state(), (True, {"Chilonzor": True, "Yunusobod": False}))

        await self._update(currency_present="1", currency_sale="")
        self.assertEqual(await self._state(), (False, {"Chilonzor": False, "Yunusobod": False}))

        # Kurs yo'q kompaniyada yoqib bo'lmaydi — qolgan maydonlar baribir saqlanadi
        async with self.tenancy.tenant_session(self.tid) as s:
            from sqlalchemy import text
            await s.execute(text("UPDATE currency_rates SET deleted_at = now()"))
            await s.commit()
        loc = unquote((await self._update(currency_present="1", currency_sale="1", inn="987654321")).headers["location"])
        self.assertIn("err=", loc)
        self.assertIn("valyutada savdo yoqilmadi", loc)
        async with self.tenancy.tenant_session(self.tid) as s:
            self.assertEqual((await s.execute(select(Company.inn).where(Company.id == self.tid))).scalar_one(), "987654321")
        self.assertFalse((await self._state())[0])

    async def test_a_new_company_is_created_with_the_choice(self):
        from apps.company.models import Company
        from apps.retail_admin.routes import company_create

        real, made = self.tenancy.create_tenant, []

        async def create(name, tenant_id=None, db_url=None, note=None, scale_indexes=None, business_type="RETAIL"):
            t = await real(name, tenant_id=tenant_id, db_url=await self.new_db("made"), note=note, business_type=business_type)
            made.append(t.id)
            return t

        form = dict(inn="", base_url="", asl_belgi_token="", onec_id="", onec_login="", onec_password="",
                    monthly_price="", next_due_date="", tenant_id="", note="", business_type="RETAIL", onec_mode="onec")
        with patch.object(self.tenancy, "create_tenant", create):
            async with self.tenancy.tenant_session(self.tid) as s:
                await company_create(name="Valyutali do'kon", currency_sale="1", session=s, user=self.sa, **form)
                await company_create(name="Oddiy do'kon", session=s, user=self.sa, **form)   # tugmasiz — o'chiq
        flags = []
        for tid in made:
            async with self.tenancy.tenant_session(tid) as s:
                flags.append((await s.execute(select(Company.currency_sale_enabled).where(Company.id == tid))).scalar_one())
        self.assertEqual(flags, [True, False])


if __name__ == "__main__":
    unittest.main()
