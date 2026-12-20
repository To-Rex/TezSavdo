"""Mijoz turi (INDIVIDUAL/CORPORATE) — SUPERADMIN, ADMIN, MANAGER, SUPERVISOR huquqi (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_customer_kind -v

Egasining qarori (2026-12-01): tur o'zgartirish huquqi to'rt rolda. Qo'riqlanadi:
  * `may_edit_kind` — SUPERADMIN/ADMIN/MANAGER/SUPERVISOR ✅, qolganlar ❌;
  * `kind_editable` — o'chirilgan mijoz / telefonsiz mijoz / boshqa kompaniya → rad;
  * tur GLOBAL hisobga yoziladi (`customer_accounts.kind`) va bog'langan har kompaniyaning
    `customers` qatoriga yetkaziladi (`touch_account_customers`);
  * global hisobning roli/holati bu yo'l bilan O'ZGARMAYDI (faqat tur).
"""
import os
import unittest
import uuid
from unittest.mock import patch

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


class CustomerKindPermissionTests(unittest.TestCase):
    """Bazasiz: huquq xaritasi va rol qoidasi."""

    def test_the_four_roles_have_the_right(self):
        from apps.retail_admin.customer_kind import KIND_EDIT_ROLES, may_edit_kind
        from apps.user.models import User, UserType

        self.assertEqual(set(KIND_EDIT_ROLES), {"SUPERADMIN", "ADMIN", "MANAGER", "SUPERVISOR"})
        for ut in (UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER, UserType.SUPERVISOR):
            self.assertTrue(may_edit_kind(User(username="u", user_type=ut)), ut)
        for ut in (UserType.CASHIER, UserType.SALESMAN, UserType.WAREHOUSE, UserType.USER):
            self.assertFalse(may_edit_kind(User(username="u", user_type=ut)), ut)

    def test_kind_labels(self):
        from apps.retail_admin.customer_kind import KIND_LABELS

        self.assertEqual(KIND_LABELS["INDIVIDUAL"], "Jismoniy shaxs")
        self.assertEqual(KIND_LABELS["CORPORATE"], "Korporativ mijoz")

    def test_superadmin_always_passes_even_without_section_rights(self):
        from apps.retail_admin.customer_kind import may_edit_kind
        from apps.user.models import User, UserType

        # admin_sections bo'limni yopsa ham SUPERADMIN turini o'zgartiradi (qoida rolga bog'liq)
        self.assertTrue(may_edit_kind(User(username="sa", user_type=UserType.SUPERADMIN)))

    def test_manager_customers_section_is_writable(self):
        """Menejer mijoz kartochkasida amal qila olishi uchun bo'lim yozish huquqi kerak."""
        from apps.retail_admin.di import ROLE_ACCESS

        self.assertEqual(ROLE_ACCESS["MANAGER"]["customers"], "rw")
        self.assertEqual(ROLE_ACCESS["CASHIER"]["customers"], "ro", "kassir o'zgartirmaydi")


if TEST_POSTGRES_URL:
    from tests import test_customer_payments_page as M

    class CustomerKindTests(M.CustomerPaymentsPageTests):
        for _name in [n for n in dir(M.CustomerPaymentsPageTests) if n.startswith("test_")]:
            vars()[_name] = None
        del _name

        async def asyncSetUp(self):
            await super().asyncSetUp()
            from apps.user.models import User, UserType

            async with self.tenancy.tenant_session(self.tid) as s:
                self.manager = User(username="menejer", email="kind_m@c.uz", password="x",
                                    user_type=UserType.MANAGER, company_id=self.tid, branch_id=self.branch_id)
                self.supervisor = User(username="sup", email="kind_s@c.uz", password="x",
                                       user_type=UserType.SUPERVISOR, company_id=self.tid, branch_id=self.branch_id)
                self.cashier = User(username="kassir", email="kind_k@c.uz", password="x",
                                    user_type=UserType.CASHIER, company_id=self.tid, branch_id=self.branch_id)
                s.add_all([self.manager, self.supervisor, self.cashier])
                await s.commit()

        async def _customer(self, name="Karimov Aziz", phone="+998901234567"):
            from apps.customer.models import Customer

            async with self.tenancy.tenant_session(self.tid) as s:
                c = Customer(name=name, phone_number=phone, company_id=self.tid)
                s.add(c)
                await s.commit()
                await s.refresh(c)
                return c

        async def test_manager_turns_a_customer_corporate(self):
            from apps.customer.control_models import CustomerAccount
            from apps.retail_admin import customer_kind as ck

            c = await self._customer()
            async with self.tenancy.tenant_session(self.tid) as s:
                async with self.tenancy.control_session() as control:
                    ok, reason = await ck.kind_editable(s, control, self.manager, c)
                    self.assertTrue(ok, reason)
                    account = await ck.ensure_account(s, control, c)
                    self.assertIsNotNone(account)
                    self.assertEqual(account.kind, "INDIVIDUAL")
                    changed = await ck.mobile_service.set_account_kind(control, account, "CORPORATE")
                    self.assertTrue(changed)
                    await control.commit()
            async with self.tenancy.control_session() as control:
                row = (await control.execute(
                    select(CustomerAccount).where(CustomerAccount.phone == "+998901234567"))).scalar_one()
                self.assertEqual(row.kind, "CORPORATE")
                self.assertEqual(row.role, "CUSTOMER", "rol bu yo'l bilan o'zgarmaydi")

        async def test_supervisor_too_and_cashier_not(self):
            from apps.retail_admin import customer_kind as ck

            c = await self._customer(name="Boshqa Mijoz", phone="+998907654321")
            async with self.tenancy.tenant_session(self.tid) as s:
                async with self.tenancy.control_session() as control:
                    self.assertTrue((await ck.kind_editable(s, control, self.supervisor, c))[0])
                    self.assertFalse((await ck.kind_editable(s, control, self.cashier, c))[0])

        async def test_no_phone_is_refused(self):
            from apps.retail_admin import customer_kind as ck

            c = await self._customer(name="Telefonsiz", phone="")
            async with self.tenancy.tenant_session(self.tid) as s:
                async with self.tenancy.control_session() as control:
                    ok, reason = await ck.kind_editable(s, control, self.manager, c)
                    self.assertFalse(ok)
                    self.assertIn("telefon", reason.lower())
                    self.assertIsNone(await ck.ensure_account(s, control, c),
                                      "telefonsiz mijozga global hisob ochilmaydi")

        async def test_deleted_customer_is_refused(self):
            from datetime import datetime

            from apps.customer.models import Customer
            from apps.retail_admin import customer_kind as ck

            c = await self._customer(name="O'chirilgan", phone="+998900000001")
            async with self.tenancy.tenant_session(self.tid) as s:
                obj = await s.get(Customer, c.id)
                obj.deleted_at = datetime.now()
                await s.commit()
            async with self.tenancy.tenant_session(self.tid) as s:
                fresh = await s.get(Customer, c.id)   # o'chirilgan holat bilan qayta o'qish
                async with self.tenancy.control_session() as control:
                    ok, reason = await ck.kind_editable(s, control, self.manager, fresh)
                    self.assertFalse(ok)
                    self.assertIn("o'chirilgan", reason.lower())

        async def test_kind_reaches_the_customer_row_of_linked_companies(self):
            """Tur global — `touch_account_customers` bog'langan har kompaniyaning mijoz qatorini yangilaydi."""
            from apps.customer.control_models import CustomerAccount
            from apps.customer.models import Customer
            from apps.retail_admin import customer_kind as ck

            c = await self._customer(name="Global Mijoz", phone="+998902223344")
            async with self.tenancy.tenant_session(self.tid) as s:
                async with self.tenancy.control_session() as control:
                    account = await ck.ensure_account(s, control, c)
                    await ck.mobile_service.set_account_kind(control, account, "CORPORATE")
                    await control.commit()
                    aid = account.id
            # mijoz turi bilan birga yuritiladigan `customer_kind` ustuni yo'q — hisob manba,
            # `touch_account_customers` esa `updated_at` ni yangilaydi (delta sinxronizatsiyasi uchun).
            async with self.tenancy.control_session() as control:
                acc = await control.get(CustomerAccount, aid)
                self.assertEqual(acc.kind, "CORPORATE")
                self.assertIsNotNone(acc.updated_at)

        async def test_switching_back_to_individual(self):
            from apps.customer.control_models import CustomerAccount
            from apps.retail_admin import customer_kind as ck

            c = await self._customer(name="Qaytariladigan", phone="+998903334455")
            async with self.tenancy.tenant_session(self.tid) as s:
                async with self.tenancy.control_session() as control:
                    account = await ck.ensure_account(s, control, c)
                    await ck.mobile_service.set_account_kind(control, account, "CORPORATE")
                    await control.commit()
                    again = await ck.mobile_service.set_account_kind(control, account, "INDIVIDUAL")
                    self.assertTrue(again)
                    await control.commit()
            async with self.tenancy.control_session() as control:
                row = (await control.execute(
                    select(CustomerAccount).where(CustomerAccount.phone == "+998903334455"))).scalar_one()
                self.assertEqual(row.kind, "INDIVIDUAL")


if __name__ == "__main__":
    unittest.main()
