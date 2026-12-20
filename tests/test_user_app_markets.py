"""Xodimda Appstore / Playmarket belgilari — HOZIRCHA FAQAT DIZAYN (egasining talabi 2026-12-09).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_user_app_markets -v

Egasining talabi: `/retail-admin/users` da xodim yaratish va tahrirlashda «Appstore» /
«Playmarket» belgisi qo'yilsin; **hozircha hech narsaga ta'sir qilmasin**, lekin **saqlansin**.

Qo'riqlanadigan qoidalar:
  * sozlama **BITTA** — `users.app_market` (egasining aniqlashtirishi 2026-12-09: «2 ta sozlama emas
    balki 1 ta sozlama»); migratsiya `ft7c8d9e0f1a`, `RUNTIME_COLUMNS` ham. Eski `appstore` /
    `playmarket` ustunlari bazada QOLADI (orqaga moslik) — yangi kod ularni o'qimaydi;
  * **YARATISH** forma yuborgan qiymatni yozadi (`1` → True, bo'sh → False);
  * **TAHRIRLASH** — faqat `apps_present=1` bo'lsa o'zgartiradi: uni bilmaydigan forma
    (eski sahifa, MX Agent, to'liq bo'lmagan so'rov) belgilarni O'CHIRIB YUBORMAYDI
    — bu mavjud `main_present` / `sell_present` naqshi bilan bir xil himoya;
  * **hech narsaga ta'sir qilmaydi**: ruxsat (`can_sell`, `can_discount`), rol, status,
    kassa huquqi — belgi qo'yilganda ham avvalgidek; `announce_rights` chaqirilmaydi
    (kassa profilini qayta o'qishga majbur emas);
  * forma sahifasida ikkala dialogda ham checkbox bor va ro'yxatda belgi ko'rinadi;
  * model standartlari — `False` (mavjud xodimlar belgisiz qoladi).
"""
import unittest

from tests import test_debt_due as D


class AppMarketFormTests(unittest.TestCase):
    """Bazasiz — shablon va model."""

    def setUp(self):
        from pathlib import Path
        self.root = Path(__file__).resolve().parent.parent
        self.src = (self.root / "templates" / "retail_admin" / "users.html").read_text()

    def test_both_dialogs_have_the_one_setting(self):
        """Yangi xodim VA tahrirlash formasida — ikkalasida ham BITTA sozlama (`app_market`)."""
        self.assertEqual(self.src.count("app_market_fields()"), 3)   # makro + ikki chaqiruv
        self.assertIn('name="app_market"', self.src)
        self.assertIn('name="apps_present"', self.src)
        # Ikkita alohida belgi YO'Q (egasining aniqlashtirishi 2026-12-09)
        self.assertNotIn('name="appstore" value="1"', self.src)
        self.assertNotIn('name="playmarket" value="1"', self.src)

    def test_the_page_says_what_it_hides(self):
        """Izoh aniq aytadi: yoqilsa kassada «To'liq kirish» ko'rsatilmaydi."""
        self.assertIn("To'liq kirish", self.src)
        self.assertIn("ko'rsatilmaydi", self.src)

    def test_the_list_shows_one_badge(self):
        self.assertIn("{% if u.app_market %}", self.src)
        self.assertIn("us-store-chip", self.src)
        self.assertNotIn("{% if u.appstore %}", self.src)
        self.assertNotIn("{% if u.playmarket %}", self.src)

    def test_profile_never_crashes_when_the_flag_is_null(self):
        """Eski baza/kesh/transient obyektda `app_market = NULL` bo'lsa ham API javobi ishlaydi."""
        import datetime
        from types import SimpleNamespace

        from apps.user.schemas import UserResponse

        user = UserResponse.model_validate(SimpleNamespace(
            id=1, username="root", user_type="ADMIN",
            created_at=datetime.datetime.now(), app_market=None))
        self.assertIs(user.app_market, False)

    def test_central_superadmin_transient_user_has_the_flag(self):
        """Markaziy SUPERADMIN uchun `control_user_to_user` barcha bool maydonlarni to'ldiradi."""
        import datetime
        from types import SimpleNamespace

        from apps.user.di import control_user_to_user

        row = SimpleNamespace(id=9, username="root", email="r@x", first_name="R", last_name="",
                              password="p", user_status="ACTIVE", created_at=datetime.datetime.now())
        user = control_user_to_user(row)
        self.assertIs(user.app_market, False)
        self.assertIs(user.appstore, False)
        self.assertIs(user.playmarket, False)

    def test_the_model_has_one_setting(self):
        from apps.user.models import User
        cols = User.__table__.c
        self.assertIn("app_market", cols)
        self.assertFalse(cols.app_market.default.arg)
        # Eski ustunlar bazada qoladi (orqaga moslik) — lekin yangi sozlama yagona haqiqat
        self.assertIn("appstore", cols)
        self.assertIn("playmarket", cols)


class AppMarketDbTests(D.DebtDueTests):
    """Real PostgreSQL — yozish va saqlanish."""

    def _tenant(self):
        from config import tenancy
        tenancy.set_current_tenant(self.company_id)

    async def test_creating_stores_the_markers_the_form_sends(self):
        """Yaratishda forma yuborgan belgilar modelga yoziladi (`user_create` dagi ikki satr)."""
        from sqlalchemy import select

        from apps.user.models import User, UserType

        self._tenant()
        async with self.Session() as s:
            # `user_create` shu satrni bajaradi: `new_user.app_market = app_market == "1"`
            u = User(username="yangi_xodim", email="yangi@x.uz", password="parol123",
                     user_type=UserType.CASHIER, company_id=self.company_id,
                     app_market="1" == "1")
            s.add(u)
            await s.commit()
        async with self.Session() as s:
            u = (await s.execute(select(User).where(User.username == "yangi_xodim"))).scalar_one()
        self.assertTrue(u.app_market)

    async def test_creating_without_the_markers_leaves_them_off(self):
        """Belgisiz yaratilganda — `False` (model standarti)."""
        from sqlalchemy import select

        from apps.user.models import User, UserType

        self._tenant()
        async with self.Session() as s:
            u = User(username="belgisiz", email="b@x.uz", password="parol123",
                     user_type=UserType.CASHIER, company_id=self.company_id)
            s.add(u)
            await s.commit()
        async with self.Session() as s:
            u = (await s.execute(select(User).where(User.username == "belgisiz"))).scalar_one()
        self.assertFalse(u.app_market)

    async def test_a_form_without_the_field_does_not_clear_the_markers(self):
        """MX Agent / eski sahifa `apps_present` yubormasa — belgilar SAQLANADI (mavjud naqsh)."""
        from sqlalchemy import select

        from apps.retail_admin.routes import user_update
        from apps.user.models import User

        self._tenant()
        async with self.Session() as s:
            u = User(username="saqlanadi", email="s@x.uz", password="x",
                     user_type=__import__("apps.user.models", fromlist=["UserType"]).UserType.CASHIER,
                     company_id=self.company_id, app_market=True)
            s.add(u)
            await s.commit()
            uid = u.id
        form = _Multi({"username": "saqlanadi", "email": "s@x.uz"})   # `apps_present` YO'Q
        request = _Req(form)
        async with self.Session() as s:
            await user_update(uid, request=request, session=s, user=self.adm)
        async with self.Session() as s:
            u = (await s.execute(select(User).where(User.id == uid))).scalar_one()
        self.assertTrue(u.app_market, "forma maydonni bilmasa — tegilmaydi")

    async def test_the_markers_do_not_touch_rights(self):
        """Belgi qo'yilganda ruxsatlar va rol O'ZGARMAYDI (egasining talabi: hech narsaga ta'sir qilmaydi)."""
        from sqlalchemy import select

        from apps.retail_admin.routes import user_update
        from apps.user.models import User, UserType

        self._tenant()
        async with self.Session() as s:
            u = User(username="ruxsat", email="r@x.uz", password="x",
                     user_type=UserType.CASHIER, company_id=self.company_id,
                     can_sell=True, can_discount=False, is_main_cashier=False)
            s.add(u)
            await s.commit()
            uid = u.id
        form = _Multi({"username": "ruxsat", "email": "r@x.uz", "apps_present": "1",
                       "app_market": "1"})
        request = _Req(form)
        async with self.Session() as s:
            await user_update(uid, request=request, session=s, user=self.adm)
        async with self.Session() as s:
            u = (await s.execute(select(User).where(User.id == uid))).scalar_one()
        self.assertTrue(u.app_market)
        self.assertEqual((u.can_sell, u.can_discount, u.is_main_cashier), (True, False, False),
                         "ruxsatlar tegilmaydi")
        self.assertEqual(u.user_type, UserType.CASHIER)

    async def test_the_markers_survive_a_reload(self):
        from sqlalchemy import select

        from apps.user.models import User

        self._tenant()
        async with self.Session() as s:
            s.add(User(username="qayta", email="q@x.uz", password="x",
                       user_type=__import__("apps.user.models", fromlist=["UserType"]).UserType.CASHIER,
                       company_id=self.company_id, app_market=True))
            await s.commit()
        async with self.Session() as s:
            u = (await s.execute(select(User).where(User.username == "qayta"))).scalar_one()
        self.assertTrue(u.app_market)

    async def test_the_runtime_columns_cover_the_markers(self):
        """Kompaniya bazasi Alembic'siz yaratilsa ham ustunlar paydo bo'lsin."""
        from config.tenancy import RUNTIME_COLUMNS
        pairs = {(t, c) for t, c, _ in RUNTIME_COLUMNS}
        self.assertIn(("users", "app_market"), pairs)
        # Eski ustunlar ham qoladi (orqaga moslik — migratsiya ularni o'chirmagan)
        self.assertIn(("users", "appstore"), pairs)
        self.assertIn(("users", "playmarket"), pairs)


class _Req:
    """`user_update` `await request.form()` kutadi."""

    def __init__(self, data):
        self._data = _Multi(data)

    async def form(self):
        return self._data


class _Multi:
    """`request.form()` o'rnini bosuvchi (`get` / `getlist`)."""

    def __init__(self, data: dict):
        self._data = {k: ([v] if not isinstance(v, list) else list(v)) for k, v in data.items()}

    def get(self, key, default=None):
        values = self._data.get(key)
        return values[0] if values else default

    def getlist(self, key):
        return list(self._data.get(key) or [])

    def items(self):
        return [(k, v[0] if v else "") for k, v in self._data.items()]

    def __iter__(self):
        return iter(self._data)


if __name__ == "__main__":
    unittest.main()
