"""Admin «Xodimlar» (avval «Foydalanuvchilar»): ro'yxat elementlari (karta va jadval qatori) — real PostgreSQL.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_users_page_items.py' -v

Element: ism (bo'lmasa login) + @login · #id, rol o'zbekcha nomi bilan (rol guruhi rangi), telefon va email
bosiladigan, kassa huquqlari belgilari. Holat alohida ustun/qator emas: avatardagi nuqta, faol bo'lmasa ism yonida
belgi (Bloklangan / Nofaol / Kutilmoqda). Filial — bitta ixcham belgi; omborlar biriktirilgan bo'lsa «+N», bosilganda
ro'yxat (asosiysi belgilangan). Jadval: ustunlar eniga bo'linadi (gorizontal aylantirishsiz), amallar ustuni doim
ko'rinadi; tor ekranda qator kartaga aylanadi (CSS, `data-no-cards`). Saralash — ro'yxat ustidagi belgilar.
Amallar saqlangan: tahrirlash (dialog ma'lumoti bilan), bloklash/blokdan chiqarish, batafsil sahifa; faqat ko'rish
huquqidagi rol amal tugmalarini ko'rmaydi; kompaniya faqat SUPERADMIN'da; filtrlar va CSV o'zgarmagan.

Dialoglar («Yangi foydalanuvchi», «Tahrirlash»): bo'limlarga bo'lingan forma (Xodim, Kirish, Rol va huquqlar, Ish
joyi, 1C), sarlavha va tugmalar doim ko'rinadi; maydon nomlari, yashirin belgilar (`main_present`,
`warehouses_present`) va manzillar avvalgidek — serverga ketadigan ma'lumot o'zgarmagan.
"""
import re
import unittest

from tests import test_customer_payments_page as M
from tests import xlsx_util


class UsersPageItemsTests(M.CustomerPaymentsPageTests):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        from apps.user.models import User, UserStatus, UserType
        from apps.warehouse.models import Warehouse
        async with self.tenancy.tenant_session(self.tid) as s:
            wh = Warehouse(name="Asosiy ombor", branch_id=self.branch_id, company_id=self.tid)
            s.add(wh)
            self.malika = User(username="malika", email="malika@mx.uz", password="x", user_type=UserType.CASHIER, company_id=self.tid,
                               first_name="Malika", last_name="Yusupova", phone_number="+998 93 555 44 33", branch_id=self.branch_id,
                               is_main_cashier=True, can_discount=True, admin_sections={"sales": "ro"})
            self.sardor = User(username="sardor_k2", email="s@mx.uz", password="x", user_type=UserType.WAREHOUSE, company_id=self.tid,
                               first_name="Sardor", user_status=UserStatus.BLOCKED)
            self.nofaol = User(username="eski.xodim", email="e@mx.uz", password="x", user_type=UserType.MANAGER, company_id=self.tid,
                               user_status=UserStatus.INACTIVE)
            s.add_all([self.malika, self.sardor, self.nofaol])
            await s.flush()
            from apps.user.models import UserWarehouse
            s.add(UserWarehouse(user_id=self.malika.id, warehouse_id=wh.id, is_default=True))
            await s.commit()
            self.ids = {"malika": self.malika.id, "sardor": self.sardor.id, "nofaol": self.nofaol.id}

    async def page(self, query="", user=None, section_user=None):
        from apps.retail_admin import di
        from apps.retail_admin.routes import users_page
        di._current_section.set("users")
        async with self.tenancy.tenant_session(self.tid) as s:
            return await users_page(M.req("/retail-admin/users", query), session=s, user=user or self.adm)

    async def html(self, query="", user=None):
        return (await self.page(query, user)).body.decode()

    def item(self, html: str, uid: int, tag: str) -> str:
        """Bitta foydalanuvchi elementi (karta <article> yoki jadval <tr>) matni."""
        for chunk in re.findall(rf"<{tag}[ >].*?</{tag}>", html, flags=re.S):
            if f'href="/retail-admin/users/{uid}"' in chunk:
                return chunk
        self.fail(f"foydalanuvchi {uid} elementi topilmadi")

    async def test_card_item(self):
        html = await self.html("view=grid")
        self.assertIn('class="us-grid"', html)
        card = self.item(html, self.ids["malika"], "article")
        for needle in ("Malika Yusupova", "@malika", f"#{self.ids['malika']}", ">MY<",                       # ism, login, bosh harflar
                       'class="us-role t-cash" title="Rol: CASHIER">Kassir<',                                 # rol o'zbekcha
                       'href="tel:+998935554433"', "+998 93 555 44 33", 'href="mailto:malika@mx.uz"',         # bosiladigan aloqa
                       ">Asosiy kassir<", ">Chegirma<", ">Panel cheklangan<",                                  # huquqlar
                       'us-dot s-ok', 'title="Holat: Aktiv"',                                                  # holat — nuqta
                       f'data-action="/retail-admin/users/{self.ids["malika"]}/update"', 'data-first_name="Malika"',
                       'data-is_main_cashier="1"', 'data-can_discount="1"', f'data-branch_id="{self.branch_id}"',
                       f'action="/retail-admin/users/{self.ids["malika"]}/toggle-status"', ">Bloklash<", "Batafsil sahifa"):
            self.assertIn(needle, card)
        self.assertEqual(card.count("openUserEdit(this)"), 2)                 # karta tugmasi + menyu bandi
        self.assertEqual(card.count('data-wh_ids="'), 2)
        self.assertNotIn("us-flag", card)                                     # faol — qo'shimcha belgi yo'q
        self.assertNotIn("is-off", card)
        self.assertNotIn("&lt;svg", card)
        # Filial: ixcham belgi «Chilonzor +1», ostidagi ro'yxatda filial va ombor (asosiysi belgilangan)
        for needle in ('class="rmenu-btn us-place"', 'onclick="rmenuToggle(this)"', "<span>Chilonzor</span><b>+1</b>",
                       'class="rmenu-pop us-place-pop"', "Biriktirilgan omborlar · 1 ta", "<span>Asosiy ombor</span><em>asosiy</em>"):
            self.assertIn(needle, card)
        # Bloklangan: element xiralashadi, ism yonida belgi, menyuda «Blokdan chiqarish»; filial/telefon yo'q
        card = self.item(html, self.ids["sardor"], "article")
        for needle in ("us-card is-off is-blocked", 'class="us-flag s-bad">Bloklangan<', 'us-dot s-bad', ">Blokdan chiqarish<",
                       ">Omborchi<", "t-stock", 'class="us-place plain none"', "Filialsiz", ">Sardor<"):
            self.assertIn(needle, card)
        for absent in (">Bloklash<", 'href="tel:', "us-place-pop"):
            self.assertNotIn(absent, card)
        # Haqiqiy holat (avval bloklanmagan hammasi «AKTIV» chiqardi); ismsiz — login sarlavhada
        card = self.item(html, self.ids["nofaol"], "article")
        for needle in ("us-card is-off", 'class="us-flag s-mute">Nofaol<', ">eski.xodim</a>", "@eski.xodim", ">Menejer<", "t-lead"):
            self.assertIn(needle, card)
        self.assertNotIn("is-blocked", card)
        # Holat qatori / ustuni yo'q; kompaniya — faqat SUPERADMIN ko'radi
        self.assertNotIn("us-status", html)
        self.assertNotIn('title="Kompaniya:', html)

    async def test_table_row_and_sorting(self):
        html = await self.html()
        for needle in ('class="us-table" data-no-cards', '<col class="w-act">', "<th>Xodim</th>", "<th>Rol va huquqlar</th>",
                       "<th>Filial</th>", '<th class="act"', 'class="us-sortbar"'):
            self.assertIn(needle, html)
        for gone in ("Holat</th>", ">Holat</a></th>", "<th>ID", "Kompaniya</th>"):
            self.assertNotIn(gone, html)
        # Saralash — ro'yxat ustidagi belgilar (ID, login, rol, holat, qo'shilgan); kompaniya faqat SUPERADMIN'da
        for sort in ("sort=id", "sort=username", "sort=role", "sort=status", "sort=created"):
            self.assertIn(sort, html)
        self.assertNotIn("sort=company", html)
        self.assertIn('class="us-sort on"', html)
        self.assertIn('class="us-sort on"', await self.html("sort=status&dir=asc&view=grid"))     # karta ko'rinishida ham
        row = self.item(html, self.ids["malika"], "tr")
        for needle in ('class="us-row"', "Malika Yusupova", "@malika", f"#{self.ids['malika']}", 'href="tel:+998935554433"',
                       'href="mailto:malika@mx.uz"', ">Kassir<", ">Asosiy kassir<", ">Chegirma<", ">Panel cheklangan<",
                       "<span>Chilonzor</span><b>+1</b>", "<span>Asosiy ombor</span><em>asosiy</em>",
                       '<td class="act">', "openUserEdit(this)", "toggle-status", "Batafsil sahifa"):
            self.assertIn(needle, row)
        row = self.item(html, self.ids["sardor"], "tr")
        for needle in ('class="us-row is-off is-blocked"', 'class="us-flag s-bad">Bloklangan<', 'href="mailto:s@mx.uz"'):
            self.assertIn(needle, row)
        # Filtrlar va qidiruv avvalgidek
        only = await self.html("status=BLOCKED")
        self.assertIn("sardor_k2", only)
        self.assertNotIn("@malika", only)
        self.assertIn("@malika", await self.html("q=yusup"))
        self.assertNotIn("sardor_k2", await self.html("main=1"))
        # Saralash ishlaydi: holat bo'yicha — faol (ACTIVE) lar bloklangandan oldin
        asc = await self.html("sort=status&dir=asc")
        self.assertLess(asc.index("@malika"), asc.index("@sardor_k2"))
        # Excel: ustunlar avvalgi ro'yxatdagidek
        rows = xlsx_util.table(await self.page("format=xlsx"))
        self.assertEqual(rows[0][:12], ["ID", "Username", "Email", "Ism", "Familiya", "Telefon", "Rol", "Holat", "Kompaniya", "Filial",
                                        "1C kodi", "Yaratilgan"])
        self.assertIn("malika", [r[1] for r in rows[1:]])

    async def test_superadmin_and_read_only(self):
        from apps.user.models import User, UserType
        sa = User(id=900, username="root", email="r@c.uz", password="x", user_type=UserType.SUPERADMIN)
        for view, tag in (("view=grid", "article"), ("", "tr")):
            html = await self.html(view, user=sa)
            self.assertIn("sort=company", html)                                  # kompaniya bo'yicha saralash
            self.assertIn('title="Kompaniya: Demo Market"', self.item(html, self.ids["malika"], tag))
        self.assertIn("<th>Filial · kompaniya</th>", await self.html("", user=sa))
        # Faqat ko'rish (MANAGER): tahrirlash / bloklash yo'q, «Batafsil» bor; filial ro'yxati ochiladi
        mgr = User(id=901, username="mgr", email="m@c.uz", password="x", user_type=UserType.MANAGER, company_id=self.tid)
        for view, tag in (("view=grid", "article"), ("", "tr")):
            item = self.item(await self.html(view, user=mgr), self.ids["malika"], tag)
            for absent in ("openUserEdit", "toggle-status", "data-action=", "us-iconbtn"):
                self.assertNotIn(absent, item)
            self.assertIn(">Batafsil</a>", item)
            self.assertEqual(item.count("rmenuToggle(this)"), 1)                 # faqat filial belgisi


    def form(self, html: str, form_id: str) -> str:
        m = re.search(rf'<form class="uf-form" id="{form_id}".*?</form>', html, flags=re.S)
        self.assertIsNotNone(m, form_id)
        return m.group(0)

    async def test_dialogs_keep_every_field(self):
        html = await self.html()
        names = lambda chunk: set(re.findall(r'name="([a-z_0-9]+)"', chunk))   # noqa: E731
        # ---- Yangi foydalanuvchi
        new = self.form(html, "uf-new-form")
        self.assertIn('method="post" action="/retail-admin/users/create"', new)
        self.assertEqual(names(new), {"first_name", "last_name", "phone_number", "email", "username", "password", "user_type",
                                      "is_main_cashier", "can_discount", "can_sell", "sell_present", "branch_id", "manager_id", "warehouses_present",
                                      "warehouse_ids", "default_warehouse_id", "user_1c_id", "user_1c_login", "user_1c_password",
                                      # App Store / Play Market — BITTA sozlama (2026-12-09), saqlanadi
                                      "app_market", "apps_present"})
        for needle in ('name="email" type="email" required', 'name="username" required', 'id="new-user-username-hint"',
                       'name="password" id="new-user-password" required minlength="6"', 'data-pass-gen="new-user-password"',
                       'id="new-user-branch"', 'id="new-user-manager"', 'data-role-select', 'data-role-hint',
                       '<option value="CASHIER" data-hint="Kassa dasturida sotuv qiladi.', ">Kassir · CASHIER<",
                       'name="is_main_cashier" value="1"', 'name="can_discount" value="1"',
                       'name="warehouses_present" value="1"', "data-wh-block", 'class="wh-row" data-branch=',
                       "Xodim", "Kirish ma’lumotlari", "Rol va huquqlar", "Ish joyi", "1C bilan bog‘lash",
                       'name="app_market" value="1"', 'name="apps_present" value="1"',
                       "App Store", "Play Market", "To'liq kirish"):
            self.assertIn(needle, new)
        self.assertNotIn('name="company_id"', new)                               # kompaniya tanlovi — faqat SUPERADMIN
        self.assertNotIn('value="SUPERADMIN"', new)                              # admin SUPERADMIN yarata olmaydi
        self.assertIn('<button type="submit" form="uf-new-form">Xodimni yaratish</button>', html)
        # ---- Tahrirlash
        edit = self.form(html, "uf-edit-form")
        self.assertIn('method="post" action=""', edit)
        self.assertEqual(names(edit), {"first_name", "last_name", "phone_number", "email", "user_type", "user_status", "is_main_cashier",
                                       "can_discount", "can_sell", "sell_present", "main_present", "branch_id", "manager_id", "warehouses_present", "warehouse_ids",
                                       "default_warehouse_id", "password", "user_1c_id", "user_1c_login", "user_1c_password",
                                       "app_market", "apps_present"})
        for needle in ('name="main_present" value="1"', 'name="warehouses_present" value="1"', '<select name="user_status" hidden',
                       'name="password" id="edit-user-password" type="password" minlength="6"', 'data-pass-eye="edit-user-password"',
                       "Parolni almashtirish", "data-onec"):
            self.assertIn(needle, edit)
        for st in ("ACTIVE", "INACTIVE", "PENDING", "BLOCKED"):
            self.assertIn(f'<option value="{st}">', edit)
            self.assertIn(f'data-status="{st}"', edit)
        self.assertIn('<button type="submit" form="uf-edit-form">Saqlash</button>', html)
        # Tahrirlash tugmasi dialogga kimligini ham beradi (sarlavha uchun)
        row = self.item(html, self.ids["malika"], "tr")
        self.assertIn(f'data-uid="{self.ids["malika"]}" data-username="malika"', row)
        for needle in ('id="ue-name"', 'id="ue-login"', 'id="ue-ava"', "function openUserEdit(btn)", "pass.value = ''",
                       "/retail-admin/users/suggest-username?", "/options.json"):
            self.assertIn(needle, html)
        # ---- SUPERADMIN: kompaniya tanlovi ikkala dialogda, SUPERADMIN roli mavjud
        from apps.user.models import User, UserType
        sa = User(id=900, username="root", email="r@c.uz", password="x", user_type=UserType.SUPERADMIN)
        html = await self.html("", user=sa)
        self.assertIn('name="company_id" id="new-user-company"', self.form(html, "uf-new-form"))
        self.assertIn('<select name="company_id">', self.form(html, "uf-edit-form"))
        # ---- Faqat ko'rish: dialoglar umuman chizilmaydi
        mgr = User(id=901, username="mgr", email="m@c.uz", password="x", user_type=UserType.MANAGER, company_id=self.tid)
        html = await self.html("", user=mgr)
        for absent in ('id="dlg-new"', 'id="dlg-edit"', "uf-new-form", "Yangi foydalanuvchi</button>"):
            self.assertNotIn(absent, html)


for _name in [n for n in dir(M.CustomerPaymentsPageTests) if n.startswith("test_")]:
    setattr(UsersPageItemsTests, _name, None)


if __name__ == "__main__":
    unittest.main()
