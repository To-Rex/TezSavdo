"""Filial bo'ylab umumiy kassa sozlamasi `fiscal_rules` — kassaning E-POS qoidalari: fiskal modul javobini kutish va
rad etilgan cheklarni o'zi qayta yuborish (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_branch_setting_fiscal -v

Qo'riqlanadigan qoidalar: ikkala qoida standart holatda o'chiq; qiymat tekshiriladi (kassalarga tushunarsiz qiymat
ketmaydi); menejer ham, asosiy kassir ham yuklaydi, oddiy kassir yuklamaydi; mavjud kalitlar avvalgidek.
"""
import os
import unittest

from fastapi import HTTPException

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


class FiscalRulesUnitTests(unittest.TestCase):
    def test_both_rules_are_off_by_default_and_the_value_is_checked(self):
        from apps.branch_setting.routes import (FISCAL_RULES_DEFAULT, FISCAL_WAIT_CHOICES, KNOWN_KEYS, MANAGER_ONLY_KEYS,
                                                normalize_fiscal_rules as n)

        self.assertIn("fiscal_rules", KNOWN_KEYS)
        self.assertNotIn("fiscal_rules", MANAGER_ONLY_KEYS)              # asosiy kassir ham yuklaydi
        self.assertEqual(FISCAL_RULES_DEFAULT, {"wait": False, "wait_seconds": 60, "auto_resend": False})
        self.assertEqual(n({}), FISCAL_RULES_DEFAULT)
        self.assertEqual(n({"wait": True}), {"wait": True, "wait_seconds": 60, "auto_resend": False})
        self.assertEqual(n({"wait": True, "wait_seconds": 0, "auto_resend": True, "bogus": 1}),
                         {"wait": True, "wait_seconds": 0, "auto_resend": True})
        for seconds in FISCAL_WAIT_CHOICES:
            self.assertEqual(n({"wait_seconds": seconds})["wait_seconds"], seconds)
        self.assertEqual(set(FISCAL_WAIT_CHOICES), {30, 60, 120, 300, 0})   # kassa dasturi bilan bir xil ro'yxat
        for bad in ("yes", None, [True], {"wait": "yes"}, {"wait": 1}, {"auto_resend": "on"}, {"wait_seconds": 45},
                    {"wait_seconds": "60"}, {"wait_seconds": True}, {"wait_seconds": 60.0}, {"wait_seconds": -1}):
            with self.assertRaises(HTTPException, msg=repr(bad)) as ctx:
                n(bad)
            self.assertEqual(ctx.exception.status_code, 400)


if TEST_POSTGRES_URL:
    from tests import test_customer_payments_page as M   # klass nomi modulga olinmaydi — ota testlar bu yerda qayta yurmasin

    class FiscalRulesBranchSettingTests(M.CustomerPaymentsPageTests):
        for _name in [n for n in dir(M.CustomerPaymentsPageTests) if n.startswith("test_")]:
            vars()[_name] = None
        del _name

        async def asyncSetUp(self):
            await super().asyncSetUp()
            from apps.user.models import User, UserType

            async with self.tenancy.tenant_session(self.tid) as s:
                self.manager = User(username="menejer", email="m@c.uz", password="x", user_type=UserType.MANAGER,
                                    company_id=self.tid, branch_id=self.branch_id)
                self.main = User(username="bosh", email="b@c.uz", password="x", user_type=UserType.CASHIER,
                                 company_id=self.tid, branch_id=self.branch_id, is_main_cashier=True)
                self.plain = User(username="oddiy", email="o@c.uz", password="x", user_type=UserType.CASHIER,
                                  company_id=self.tid, branch_id=self.branch_id)
                s.add_all([self.manager, self.main, self.plain])
                await s.commit()

        async def put(self, user, key, value, note=None):
            from apps.branch_setting.routes import publish_branch_setting
            from apps.branch_setting.schemas import BranchSettingIn

            async with self.tenancy.tenant_session(self.tid) as s:
                return await publish_branch_setting(key, BranchSettingIn(value=value, note=note), session=s, current_user=user)

        async def get(self, user, key, after=0):
            from apps.branch_setting.routes import get_branch_setting

            async with self.tenancy.tenant_session(self.tid) as s:
                return await get_branch_setting(key, session=s, current_user=user, branch_id=None, after_version=after)

        async def test_publish_and_pull(self):
            with self.assertRaises(HTTPException) as ctx:                 # hali yuklanmagan — kassa o'z sozlamasida qoladi
                await self.get(self.plain, "fiscal_rules")
            self.assertEqual(ctx.exception.status_code, 404)

            out = await self.put(self.manager, "fiscal_rules", {"wait": True, "wait_seconds": 120}, note="navbat katta")
            self.assertEqual((out.version, out.changed, out.branch_id), (1, True, self.branch_id))
            self.assertEqual(out.value, {"wait": True, "wait_seconds": 120, "auto_resend": False})

            got = await self.get(self.plain, "fiscal_rules")              # filialning istalgan xodimi o'qiydi
            self.assertEqual((got.version, got.value), (1, {"wait": True, "wait_seconds": 120, "auto_resend": False}))
            same = await self.get(self.plain, "fiscal_rules", after=1)    # kassada shu versiya bor — qiymat ketmaydi
            self.assertEqual((same.changed, same.value), (False, None))

            out = await self.put(self.main, "fiscal_rules", {"wait": False, "wait_seconds": 0, "auto_resend": True})
            self.assertEqual((out.version, out.value), (2, {"wait": False, "wait_seconds": 0, "auto_resend": True}))
            got = await self.get(self.plain, "fiscal_rules", after=1)
            self.assertEqual((got.changed, got.version, got.value["auto_resend"]), (True, 2, True))

        async def test_who_may_publish_and_what(self):
            with self.assertRaises(HTTPException) as ctx:                 # oddiy kassir yuklamaydi
                await self.put(self.plain, "fiscal_rules", {"wait": True})
            self.assertEqual(ctx.exception.status_code, 403)
            for bad in ({"wait_seconds": 45}, {"wait": "ha"}, "yoqilsin"):
                with self.assertRaises(HTTPException) as ctx:
                    await self.put(self.manager, "fiscal_rules", bad)
                self.assertEqual(ctx.exception.status_code, 400)
            with self.assertRaises(HTTPException) as ctx:
                await self.get(self.plain, "fiscal_rules")
            self.assertEqual(ctx.exception.status_code, 404, "rad etilgan qiymat yozilmagan")

            # Mavjud kalitlar avvalgidek ishlaydi.
            out = await self.put(self.main, "packet_barcodes", ["4780001", "4780002"])
            self.assertEqual((out.version, out.value), (1, ["4780001", "4780002"]))
            with self.assertRaises(HTTPException) as ctx:                 # bu kalit faqat boshqaruvchi rollarga
                await self.put(self.main, "settings_access", {"main_cashier": ["sale"]})
            self.assertEqual(ctx.exception.status_code, 403)
            with self.assertRaises(HTTPException) as ctx:
                await self.put(self.manager, "nomalum_kalit", 1)
            self.assertEqual(ctx.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
