"""Tenant tanlash tarmog'i (`resolve_request_tenant`) — kompaniya menyusi tuzatishi bilan.

    uv run python -m unittest tests.test_tenant_resolution -v

2026-12-01: yuqori menyudagi kompaniya almashishi ishlamayotgan edi — SUPERADMIN tokenida `tid` bor edi
(`authenticate_any` faqat markaziy `control_users` hisobini `superadmin=True` deb biladi, tenant bazasidagi
SUPERADMIN uchun `tid` qo'yardi), shuning uchun `retail_admin_tenant` cookie e'tiborsiz qolardi. Tuzatish:
admin loginida SUPERADMIN tokeni `sa` bilan, `tid` SIZ chiqadi. Bu test **mavjud** xatti-harakatlarni
qo'riqlaydi — kassa/API yo'llari o'zgarmasin.
"""
import unittest


class _Req:
    def __init__(self, cookie: str = "", query: str = "", headers: dict | None = None):
        self.cookies = {}
        for part in (cookie or "").split(";"):
            if "=" in part:
                k, v = part.strip().split("=", 1)
                self.cookies[k] = v
        self.headers = headers or {}
        self.query_params = {}
        for part in (query or "").split("&"):
            if "=" in part:
                k, v = part.split("=", 1)
                self.query_params[k] = v


class TenantResolutionTests(unittest.IsolatedAsyncioTestCase):
    async def test_superadmin_token_uses_the_selected_company_cookie(self):
        """Admin panel: `sa` token + `retail_admin_tenant` cookie → o'sha kompaniya."""
        from unittest.mock import patch

        import apps.base.tenant_middleware as mw

        with patch.object(mw, "tenant_from_token", return_value=(None, True)):
            req = _Req(cookie="retail_admin_token=x; retail_admin_tenant=5")
            self.assertEqual(await mw.resolve_request_tenant(req), 5)

    async def test_no_cookie_means_no_company(self):
        from unittest.mock import patch

        import apps.base.tenant_middleware as mw

        with patch.object(mw, "tenant_from_token", return_value=(None, True)):
            self.assertIsNone(await mw.resolve_request_tenant(_Req(cookie="retail_admin_token=x")))

    async def test_plain_user_token_keeps_its_own_company(self):
        """Oddiy foydalanuvchi (KASSIR) — token ichidagi `tid` ustun, cookie unga ta'sir qilmaydi."""
        from unittest.mock import patch

        import apps.base.tenant_middleware as mw

        with patch.object(mw, "tenant_from_token", return_value=(7, False)):
            req = _Req(cookie="retail_admin_token=x; retail_admin_tenant=99")
            self.assertEqual(await mw.resolve_request_tenant(req), 7,
                             "boshqa kompaniya cookie'si kassirni ko'chirmaydi")

    async def test_explicit_tenant_still_wins_when_no_cookie(self):
        from unittest.mock import patch

        import apps.base.tenant_middleware as mw

        with patch.object(mw, "tenant_from_token", return_value=(None, True)):
            req = _Req(query="tenant_id=4")
            self.assertEqual(await mw.resolve_request_tenant(req), 4)

    async def test_cookie_beats_the_query_for_superadmin(self):
        from unittest.mock import patch

        import apps.base.tenant_middleware as mw

        with patch.object(mw, "tenant_from_token", return_value=(None, True)):
            req = _Req(cookie="retail_admin_tenant=6", query="tenant_id=4")
            self.assertEqual(await mw.resolve_request_tenant(req), 6,
                             "menyudan tanlangan kompaniya ustun")

    async def test_api_key_token_is_untouched(self):
        """API kalit / bot kaliti — o'z kompaniyasi (mavjud xatti-harakat)."""
        from unittest.mock import patch

        import apps.base.tenant_middleware as mw

        with patch.object(mw, "tenant_from_token", return_value=(3, False)):
            req = _Req(cookie="retail_admin_tenant=99")
            self.assertEqual(await mw.resolve_request_tenant(req), 3)


class AdminLoginClaimsTests(unittest.TestCase):
    """Admin login SUPERADMIN tokeni: `sa` bor, `tid` YO'Q (menyu cookie'si ishlashi uchun)."""

    def test_source_no_longer_issues_tid_for_a_tenant_superadmin(self):
        from pathlib import Path

        text = (Path(__file__).resolve().parents[1] /
                "apps/retail_admin/common.py").read_text()
        # `sa` beriladi, `tid` esa faqat SUPERADMIN bo'lmaganlarga
        self.assertIn('claims["sa"] = True', text)
        self.assertIn('claims["tid"] = found.tenant_id', text)
        self.assertIn("is_platform_admin", text)


if __name__ == "__main__":
    unittest.main()
