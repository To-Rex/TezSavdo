"""Filial sozlamasi `allow_negative_products` — «1C ruxsat bergan tovar» qoidasi (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_branch_setting_allow_negative -v

Qoida: 1C (yoki admin) tovarni `allow_negative` bilan ruxsat bergan bo'lsa, kassa uni qoldiq 0 bo'lsa ham sotadi.
Shu filial sozlamasi `false` bo'lsa — ruxsat berilgan bo'lsa ham kassa qat'iy nazorat qiladi (qoldiqsiz sotilmaydi).

Qo'riqlanadi:
  * standart yoqilgan — mavjud kassalar o'zgarmaydi;
  * qiymat tekshiriladi (`{"enabled": bool}`), noto'g'risi — 400: kassalarga tushunarsiz qiymat ketmaydi;
  * menejer ham, asosiy kassir ham yuklaydi, oddiy kassir yuklamaydi (fiscal_rules bilan bir xil qoida);
  * versiya va pull oqimi o'zgarmagan; mavjud kalitlar avvalgidek.
"""
import os
import unittest

from fastapi import HTTPException

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


class AllowNegativeRuleUnitTests(unittest.TestCase):
    """Bazasiz tekshiruvlar: standart, tekshiruv qoidasi, ro'yxatlar."""

    def test_on_by_default_and_the_value_is_checked(self):
        from apps.branch_setting.routes import (ALLOW_NEGATIVE_DEFAULT, KNOWN_KEYS, MANAGER_ONLY_KEYS,
                                                normalize_allow_negative_products as n)

        self.assertIn("allow_negative_products", KNOWN_KEYS)
        self.assertNotIn("allow_negative_products", MANAGER_ONLY_KEYS)      # asosiy kassir ham yuklaydi
        self.assertEqual(ALLOW_NEGATIVE_DEFAULT, {"enabled": True})
        self.assertEqual(n({}), {"enabled": True})
        self.assertEqual(n({"enabled": True}), {"enabled": True})
        self.assertEqual(n({"enabled": False}), {"enabled": False})
        self.assertEqual(n({"enabled": False, "bogus": 1}), {"enabled": False})
        for bad in ("yoqilsin", None, [True], {"enabled": "ha"}, {"enabled": 1}, {"enabled": 0}, {"enabled": None}):
            with self.assertRaises(HTTPException, msg=repr(bad)) as ctx:
                n(bad)
            self.assertEqual(ctx.exception.status_code, 400)


if TEST_POSTGRES_URL:
    from tests import test_customer_payments_page as M   # klass nomi modulga olinmaydi — ota testlar bu yerda qayta yurmasin

    class AllowNegativeBranchSettingTests(M.CustomerPaymentsPageTests):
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
                return await publish_branch_setting(key, BranchSettingIn(value=value, note=note), session=s,
                                                    current_user=user)

        async def get(self, user, key, after=0):
            from apps.branch_setting.routes import get_branch_setting

            async with self.tenancy.tenant_session(self.tid) as s:
                return await get_branch_setting(key, session=s, current_user=user, branch_id=None, after_version=after)

        async def test_publish_and_pull(self):
            with self.assertRaises(HTTPException) as ctx:      # hali yuklanmagan — kassa o'z sozlamasida qoladi
                await self.get(self.plain, "allow_negative_products")
            self.assertEqual(ctx.exception.status_code, 404)

            out = await self.put(self.manager, "allow_negative_products", {"enabled": False}, note="qat'iy nazorat")
            self.assertEqual((out.version, out.changed, out.branch_id), (1, True, self.branch_id))
            self.assertEqual(out.value, {"enabled": False})

            got = await self.get(self.plain, "allow_negative_products")        # filialning istalgan xodimi o'qiydi
            self.assertEqual((got.version, got.value), (1, {"enabled": False}))
            same = await self.get(self.plain, "allow_negative_products", after=1)
            self.assertEqual((same.changed, same.value), (False, None))

            out = await self.put(self.main, "allow_negative_products", {"enabled": True})   # asosiy kassir ham
            self.assertEqual((out.version, out.value), (2, {"enabled": True}))
            got = await self.get(self.plain, "allow_negative_products", after=1)
            self.assertEqual((got.changed, got.version, got.value["enabled"]), (True, 2, True))

        async def test_who_may_publish_and_what(self):
            with self.assertRaises(HTTPException) as ctx:      # oddiy kassir yuklamaydi
                await self.put(self.plain, "allow_negative_products", {"enabled": False})
            self.assertEqual(ctx.exception.status_code, 403)
            for bad in ({"enabled": "ha"}, {"enabled": 1}, "o'chirilsin", []):
                with self.assertRaises(HTTPException) as ctx:
                    await self.put(self.manager, "allow_negative_products", bad)
                self.assertEqual(ctx.exception.status_code, 400)
            with self.assertRaises(HTTPException) as ctx:
                await self.get(self.plain, "allow_negative_products")
            self.assertEqual(ctx.exception.status_code, 404, "rad etilgan qiymat yozilmagan")

            # Kalit yo'q tana — standart (yoqilgan) yoziladi.
            out = await self.put(self.manager, "allow_negative_products", {})
            self.assertEqual(out.value, {"enabled": True})

            # Mavjud kalitlar avvalgidek ishlaydi.
            out = await self.put(self.main, "fiscal_rules", {"wait": True})
            self.assertEqual(out.value["wait"], True)


if __name__ == "__main__":
    unittest.main()
