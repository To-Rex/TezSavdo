"""Admin panel «API kalitlar»: ro'yxat va yaratish yuqorida tanlangan kompaniya bo'yicha (bazasiz).

2026-10-29: SUPERADMIN uchun kalitlar faqat navigatsiyada tanlangan kompaniya bo'yicha ko'rsatiladi,
yangi kalit ham shu kompaniyaga yaratiladi (formada kompaniya tanlash yo'q). Kompaniya tanlanmagan
global rejimda — avvalgidek: hamma kalitlar va formada kompaniya tanlash. ADMIN — o'z kompaniyasi.
"""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch


class _Result:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows


class _Control:
    """Soxta control sessiya: bajarilgan so'rovni eslab qoladi."""

    def __init__(self):
        self.query = None

    async def execute(self, query):
        self.query = query
        return _Result([])


def _tenant(id_, name, status="active"):
    return SimpleNamespace(id=id_, name=name, status=status)


class ApiKeysScopeTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = patch.dict(os.environ, {
            "CONTROL_DATABASE_URL": os.environ.get("CONTROL_DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x"),
            "PYTHON_DOTENV_DISABLED": "1",
        })
        cls.env.start()

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()

    def setUp(self):
        from apps.user.models import UserType

        self.sa = SimpleNamespace(user_type=UserType.SUPERADMIN, company_id=None, username="sa")
        self.admin = SimpleNamespace(user_type=UserType.ADMIN, company_id=16, username="admin")
        self.tenants = {16: _tenant(16, "sell test"), 18: _tenant(18, "lola_market"), 19: _tenant(19, "eski", "blocked")}

    @staticmethod
    def _sql(query) -> str:
        from sqlalchemy.dialects import postgresql
        return str(query.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))

    async def _ctx(self, user, selected):
        from apps.retail_admin import routes

        control = _Control()
        with patch.object(routes.tenancy, "cached_tenants", return_value=self.tenants), \
                patch.object(routes.tenancy, "current_tenant_id", return_value=selected):
            ctx = await routes._api_keys_context(control, user)
        return ctx, self._sql(control.query)

    async def test_superadmin_with_selected_company_sees_only_its_keys(self):
        ctx, sql = await self._ctx(self.sa, selected=18)
        self.assertIn("api_keys.company_id = 18", sql)
        self.assertEqual(ctx["companies"], [])                      # formada kompaniya tanlash yo'q
        self.assertEqual((ctx["scope_id"], ctx["scope_name"]), (18, "lola_market"))

    async def test_superadmin_without_company_keeps_old_behaviour(self):
        ctx, sql = await self._ctx(self.sa, selected=None)
        self.assertNotIn("company_id =", sql)                        # hamma kalitlar
        self.assertEqual(ctx["companies"], [(16, "sell test"), (18, "lola_market")])  # faqat faol tenantlar
        self.assertIsNone(ctx["scope_id"])

    async def test_admin_scoped_to_own_company_even_if_other_selected(self):
        ctx, sql = await self._ctx(self.admin, selected=18)
        self.assertIn("api_keys.company_id = 16", sql)
        self.assertEqual(ctx["companies"], [])
        self.assertEqual(ctx["scope_id"], 16)

    def test_scope_helper(self):
        from apps.retail_admin import routes

        with patch.object(routes.tenancy, "current_tenant_id", return_value=18):
            self.assertEqual(routes._api_keys_scope(self.sa), 18)
            self.assertEqual(routes._api_keys_scope(self.admin), 16)
        with patch.object(routes.tenancy, "current_tenant_id", return_value=None):
            self.assertIsNone(routes._api_keys_scope(self.sa))


if __name__ == "__main__":
    unittest.main()
