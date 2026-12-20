"""Sessiya keshi (Redis) — foydalanuvchi va kompaniyasi to'liq saqlanib tiklanadi (bazasiz test).

2026-10-29: `companies.business_type` keshga yozilmagani uchun keshdan tiklangan kompaniyada
None bo'lib, `GET /authentication/profile` (`CompanyResponse.business_type: str`) 500 berardi —
birinchi (bazadan) so'rov o'tib, keyingi 10 daqiqadagilar yiqilardi. Bu test keshning har ikki
yo'nalishini va eski (maydonsiz) kesh yozuvini tekshiradi.
"""
import os
import unittest
from datetime import datetime
from unittest.mock import patch


class SessionCacheTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = patch.dict(os.environ, {
            "CONTROL_DATABASE_URL": os.environ.get("CONTROL_DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x"),
            "PYTHON_DOTENV_DISABLED": "1",
        })
        cls.env.start()
        import apps  # noqa: F401 — modellar

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()

    def user(self, business_type="KITCHEN"):
        from apps.branch.models import Branch
        from apps.company.models import Company
        from apps.user.models import User, UserStatus, UserType

        company = Company(id=18, name="lola_market", inn="305", base_url="http://1c", asl_belgi_token="",
                          business_type=business_type, onec_id="ORG-1", onec_login="kassa", onec_password="s3cret",
                          is_blocked=False, created_at=datetime(2026, 10, 1, 12, 0))
        branch = Branch(id=3, name="Markaz", company_id=18, external_id="F-01", created_at=datetime(2026, 10, 1))
        manager = User(id=1, username="boss", email="b@x.uz", password="x", user_type=UserType.MANAGER,
                       user_status=UserStatus.ACTIVE, company_id=18, created_at=datetime(2026, 10, 1))
        manager.company_rel = company
        manager.branch_rel = branch
        user = User(id=7, username="kassir", email="k@x.uz", password="x", first_name="Ali", user_type=UserType.CASHIER,
                    user_status=UserStatus.ACTIVE, company_id=18, branch_id=3, manager_id=1, created_at=datetime(2026, 10, 2))
        user.company_rel = company
        user.branch_rel = branch
        user.manager = manager
        return user

    def test_round_trip_keeps_business_type_and_1c_account(self):
        from apps.user.di import _cache_to_user, _user_to_cache

        restored = _cache_to_user(_user_to_cache(self.user("KITCHEN")))
        c = restored.company_rel
        self.assertEqual((c.id, c.name, c.business_type, c.onec_id, c.onec_login, c.onec_password, c.base_url),
                         (18, "lola_market", "KITCHEN", "ORG-1", "kassa", "s3cret", "http://1c"))
        self.assertEqual(c.created_at, datetime(2026, 10, 1, 12, 0))
        self.assertFalse(c.is_blocked)
        self.assertEqual(restored.manager.company_rel.business_type, "KITCHEN")
        self.assertEqual(restored.branch_rel.external_id, "F-01")

    def test_profile_response_validates_from_cache(self):
        """Aynan yiqilgan joy: keshdan tiklangan foydalanuvchi `UserResponse` ga sig'adi."""
        from apps.user import schemas
        from apps.user.di import _cache_to_user, _user_to_cache

        restored = _cache_to_user(_user_to_cache(self.user("RETAIL")))
        out = schemas.UserResponse.model_validate(restored)
        self.assertEqual(out.company_rel.business_type, "RETAIL")
        self.assertEqual(out.manager.company_rel.business_type, "RETAIL")
        self.assertEqual(out.company_rel.onec_login, "kassa")

    def test_old_cache_entry_without_business_type_defaults_to_retail(self):
        """Deploy'dan oldin yozilgan kesh (maydon yo'q) — RETAIL, 500 yo'q."""
        from apps.company.schemas import CompanyResponse
        from apps.user.di import _cache_to_user, _user_to_cache

        data = _user_to_cache(self.user("KITCHEN"))
        for block in (data["_company"], data["_manager"]["_company"]):
            for key in ("business_type", "onec_id", "onec_login", "onec_password", "ai_api_key", "ai_model", "blocked_at"):
                block.pop(key, None)
        restored = _cache_to_user(data)
        self.assertEqual(restored.company_rel.business_type, "RETAIL")
        self.assertEqual(restored.company_rel.onec_login, "")
        self.assertEqual(CompanyResponse.model_validate(restored.company_rel).business_type, "RETAIL")
        self.assertEqual(CompanyResponse.model_validate(restored.manager.company_rel).business_type, "RETAIL")

    def test_unknown_business_type_normalizes(self):
        from apps.user.di import _cache_to_user, _user_to_cache

        restored = _cache_to_user(_user_to_cache(self.user("oshxona?")))
        self.assertEqual(restored.company_rel.business_type, "RETAIL")


if __name__ == "__main__":
    unittest.main()
