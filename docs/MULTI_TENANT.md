# Multi-tenant: har kompaniyaga alohida baza

```
PostgreSQL (CONTROL_DATABASE_URL serveri, masalan 95.182.117.242:5433)
├── MXMarket           ← markaziy (control) baza
│     tenants          kompaniyalar ro'yxati: id, nomi, baza nomi, holati
│     control_users    SUPERADMIN hisoblari (hamma kompaniyaga kiradi)
│     user_index       login/email → qaysi tenant (login paytida to'ldiriladi)
│     token_index      legacy (JWT bo'lmagan) token → qaysi tenant
├── company_12_db      ← har kompaniyaning O'Z bazasi, bir xil sxema
├── company_16_db         (tovarlar, narxlar, omborlar, sotuvlar, mijozlar,
├── company_17_db          foydalanuvchilar, 1C navbati/jurnali, ...)
└── ...
```

Qoidalar:
- **tenant id = kompaniya id.** Har tenant bazasidagi `companies` jadvalida faqat
  o'zining bitta qatori (id = tenant id).
- **Tovarlar umumiy emas.** Har kompaniyaning tovarlari, kategoriyalari, brendlari,
  shtrix-kodlari o'z bazasida. `external_id` faqat kompaniya ichida unikal.
- **Filial narxi** avvalgidek: `prices (product, branch)` — filialda o'z narxi,
  bo'lmasa kompaniya narxi (`branch_id` bo'sh).
- **1C va kassa dasturi o'zgarmaydi.** Token qaysi kompaniyaniki bo'lsa, so'rov
  o'sha bazaga tushadi. Manzillar avvalgidek.

## So'rov qaysi bazaga boradi

`apps/base/tenant_middleware.py` har so'rovda aniqlaydi:

1. `X-Tenant-Id` sarlavhasi yoki `?tenant_id=` (SUPERADMIN uchun aniq tanlov);
2. `Authorization: Bearer <token>` / `X-API-KEY`:
   JWT ichida `tid` (kompaniya id) — login paytida yoziladi;
   SUPERADMIN tokenida `sa: true` va `tid` yo'q — 1-banddan yoki cookie'dan;
   legacy token → markaziy `token_index` (kesh), yo'q bo'lsa tenantlar aylanib topiladi;
3. admin panel cookie'lari: `retail_admin_token` (JWT `tid`), SUPERADMIN uchun
   `retail_admin_tenant` (tanlangan kompaniya);
4. hech biri bo'lmasa — `DEFAULT_TENANT_ID` (ommaviy so'rovlar: desktop yangilanish
   tekshiruvi kabi).

Natija `config.tenancy.current_tenant_id()` da; `get_async_session()` va
`async_session_maker()` shu tenantning sessiyasini beradi. Kod boshqa joyda
o'zgarmagan — kompaniya qo'riqchilari (`scoping.py`) ham ishlayveradi.

## Login

`POST /api/v1/authentication/login` — login/email bo'yicha tenant topiladi:
avval markaziy SUPERADMIN, keyin `user_index`, keyin hamma tenant bazalari
aylanib qidiriladi (topilgani indeksga yoziladi). JWT `tid` bilan qaytadi.
Refresh token ham `tid` ni saqlaydi. `/login-legacy` tokeni `token_index` ga
yoziladi. Indeks eskirgan bo'lsa (foydalanuvchi ko'rsatilgan bazada yo'q) login
paytida tenantlar qayta aylanib topiladi va indeks tuzatiladi.

**Login va email butun tizimda noyob (2026-09-25).** `user_index` endi band nomlar
ro'yxati ham: foydalanuvchi yaratishning hamma yo'llari (admin panel, `POST
/api/v1/user-manager/create`, `/register`) avval shu kompaniya bazasida, keyin
indeksda tekshiradi va nomni band qiladi (`tenancy.claim_login`, poyga holatida
unique cheklov ikkinchisini to'xtatadi) — band bo'lsa aniq xabar («Login «x»
«Kompaniya» kompaniyasida band — yaratib bo'lmaydi»), hech narsa yozilmaydi;
API'da 409. Nom/email o'zgartirishda ham shu tekshiruv (`login_conflict`), indeks
yangilanadi (`reindex_user`). Startda fon vazifasi `rebuild_user_index` hamma
bazani aylanib yo'q yozuvlarni to'ldiradi va takror loginlarni logga yozadi;
bosh sahifadagi diagnostika «Loginlar» kartasi takrorlarni ko'rsatadi (mavjud
takror avtomatik o'zgartirilmaydi — birini qo'lda qayta nomlang; takror login
bilan faqat indeks ko'rsatgan kompaniyaga kirib bo'ladi).

## Admin panel

- Kompaniya admini o'z bazasida ishlaydi, hech narsa o'zgarmagan.
- SUPERADMIN login qilgach (hali kompaniya tanlamagan bo'lsa) **Kompaniyalar** sahifasiga tushadi
  (`/retail-admin/companies`): kartadagi «Kirish» yoki yuqoridagi tanlov — shu kompaniya bazasi hamma
  sahifalarga qo'llanadi. Alohida «Kompaniya tanlash» sahifasi (`/retail-admin/tenants`) olib tashlangan —
  eski manzil «Kompaniyalar»ga yo'naltiradi; bo'lim huquqi bo'yicha `/tenants/...` manzillari «Kompaniyalar»
  bo'limiga kiradi (`di.SECTION_ALIASES`).
- **Oylik billing:** ixtiyoriy `tenant_billing` (control DB): narx bo‘sh bo‘lsa
  to‘lov undirilmaydi. Narx kiritilganda keyingi to‘lov sanasi, 3 kunlik grace,
  to‘lovlar tarixi va audit yuritiladi. Grace tugagach scheduler kompaniyani
  avtomatik bloklaydi; SUPERADMIN to‘lovni qabul qilganda blok ochiladi.
- **Kompaniya/filial bloklash:** SUPERADMIN kompaniyani, ADMIN/SUPERADMIN filialni
  bloklashi mumkin. Blok ma'lumotlarni o'chirmaydi; kompaniya yoki filial
  foydalanuvchilari admin panel, kassa va MXManager API'laridan foydalana
  olmaydi. Blok ochilganda kirish qaytadi. Bloklangan filialning o'z admini
  o'zini bloklay olmaydi.
- **Superadminlar boshqaruvi:** `/retail-admin/superadmins` — faqat markaziy SUPERADMIN
  ko‘radigan bo‘lim; markaziy `control_users` hisoblarini qo‘shadi/tahrirlaydi, parol va holatni
  yangilaydi. Tenant `users` jadvaliga ta’sir qilmaydi; o‘z hisobini bloklash taqiqlangan.
- **Sahifa yuqorisida (topbar) kompaniya tanlovi**: SUPERADMIN har sahifada
  yuqoridagi «Kompaniya» ro'yxatidan boshqa kompaniyani tanlaydi — cookie
  almashadi va u **shu bo'limda** qoladi (masalan Filiallar sahifasida boshqa
  kompaniyaning filiallari ochiladi). Yozuv sahifasidan (`/sales/322`) bo'lim
  ro'yxatiga qaytadi, chunki o'sha yozuv boshqa bazada yo'q. Ro'yxat markaziy
  tenant keshidan (`config.tenancy.cached_tenants()`, faol tenantlar).
  «barchasi» havolasi — Kompaniyalar sahifasi (yangi kompaniya yaratish ham
  o'sha yerda). Oddiy admin uchun tanlov yo'q, kompaniya nomi rol yonida.
  Marshrut: `POST /retail-admin/tenants/{id}/switch`, `next` maydoni faqat
  `/retail-admin/<bo'lim>` ko'rinishida qabul qilinadi (tashqi manzil rad).
- **Yangi kompaniya** = yangi baza: Kompaniyalar sahifasidagi «Yangi kompaniya»
  (ixtiyoriy ID va izoh bilan; eski `POST /retail-admin/tenants/create` ham ishlaydi; `POST /api/v1/companies/` ham):
  markaziy yozuv → `CREATE DATABASE company_<id>_db` → Alembic `upgrade head`
  → `companies` qatori. Bir necha soniya.
- Kompaniyalar sahifasi hamma tenantlarni o'z bazalaridan yig'ib ko'rsatadi
  (baza nomi, izoh, «tanlangan» belgisi bilan); faol bo'lmagan (o'chirilgan) bazalar
  ro'yxat ostida alohida ko'rinadi.
- **«Yangi filial» / «Yangi foydalanuvchi» dialoglarida** SUPERADMIN uchun
  «Kompaniya» ro'yxati markaziy tenantlardan olinadi (hamma kompaniya, joriysi
  tanlangan). Boshqa kompaniya tanlansa yozuv **o'sha kompaniya bazasiga**
  yoziladi va admin avtomatik shu kompaniyaga o'tadi (cookie), yangi yozuv
  ro'yxatda darhol ko'rinadi. Foydalanuvchi dialogida kompaniya almashsa
  filial/manager ro'yxati o'sha bazadan yuklanadi
  (`GET /retail-admin/tenants/{id}/options.json`, faqat SUPERADMIN); boshqa
  kompaniyaning filiali/manageri bilan yaratishga urinish tushunarli xato
  bilan rad etiladi. Oddiy admin uchun hech narsa o'zgarmagan (o'z kompaniyasi).
- Mavjud filialni tahrirlashda boshqa kompaniyani tanlash rad etiladi —
  filial boshqa bazaga «ko'chmaydi», uni o'sha kompaniyada yangi yaratish kerak.
- **Kompaniyani tozalash** (Kompaniyalar sahifasi → «Tozalash…», faqat
  SUPERADMIN): kompaniya bazasidan tanlangan doiralar o'chiriladi —
  **Sotuvlar** (sotuv/qaytarish/to'lov/tahrir tarixi/fiskal, sotuvdan kelib
  chiqqan qarz harakatlari — mijoz balansi teskari qaytariladi, sotuv turidagi
  qoldiq harakatlari — **sotilgan miqdor qoldiqqa qaytariladi**: harakatlar
  o'chirilishidan oldin teskarisi qo'shiladi, qoldiq qatori yo'q bo'lsa
  yaratiladi; tovarlar ham tozalanayotgan bo'lsa — qoldiq bilan birga
  o'chadi, 1C navbatidagi sotuv/qaytarish; markirovka kodlari «omborda»
  holatiga qaytadi), **Tovarlar** (tovar, kategoriya, brend,
  shtrix-kod, narx, qoldiq va tarixi, tarozi PLU, aksiya, markirovka; sotuvlar
  ham avtomatik), **Foydalanuvchilar** (foydalanuvchi, token, joylashuv, ish
  sessiyasi; sotuvlarda kassir bo'sh qoladi; markaziy login indeksi va sessiya
  keshi tozalanadi), **To'liq** (hammasi + mijozlar, filial/ombor/kassa,
  qurilmalar, bildirishnomalar, 1C navbati). Kompaniya qatori, 1C jurnali,
  API loglari, xavfsizlik kalitlari va dastur versiyalari doim qoladi.
  Sahifa avval nima o'chishini sanab ko'rsatadi; kompaniya nomi qo'lda yozib
  tasdiqlanadi; `pg_dump` mavjud bo'lsa tozalashdan oldin bazaning to'liq
  nusxasi `backups/company_<id>_before_reset_<vaqt>.dump` ga (va MinIO'ga)
  olinadi, nusxa olinmasa tozalash boshlanmaydi; bitta tranzaksiya, natija
  `sync_logs` ga `COMPANY_RESET` bo'lib yoziladi, ketma-ketliklar (id) qayta
  boshlanadi. **Har tozalash `reset_audits` jadvaliga ham audit yozadi** —
  o'chirilgan sotuvlarning `external_id`, id, sotuv vaqti va summasi JSONB da
  saqlanadi va resetdan keyin ham qoladi; panelda «Tozalash tarixi»
  (`/retail-admin/reset-audits`, faqat SUPERADMIN) — POS raqami bo'yicha
  qidirish va JSON eksporti. Kod: `apps/company/reset.py`, `apps/branch/reset.py`,
  `apps/audit/`.

## Startup va migratsiya

`create_all_tables()` (lifespan): markaziy sxema (`create_all`) → har faol
tenant uchun baza bor-yo'qligi, Alembic `upgrade head`, indekslar, kompaniya
qatori. Yangi migratsiya qo'shilsa deploy'da hamma tenantlarga qo'llanadi.
Alembic CLI (`alembic upgrade head`) `CONTROL_DATABASE_URL`/`DATABASE_URL`
ga — bitta bazaga — ishlaydi; ko'p baza uchun ilova startup'i.

**Kompaniya ID'lari:** markaziy sxema tayyorlanganda eski bazaga ham
`tenants_id_seq` yaratiladi. Kompaniya yaratish bu tekshiruvni takrorlaydi;
avtomatik ID faqat `nextval()` orqali olinadi (`MAX(id)+1` zaxirasi yo'q).
Startup va yaratish bir xil tranzaksiya qulfi bilan muvofiqlashtiriladi.
Sequence mavjud, o'chirilgan va importda aniq berilgan ID'lardan keyinga
suriladi; oldin band qilingan qiymatdan orqaga qaytmaydi. Bo'sh bazada
birinchi ID — 1. Mavjud kompaniyalar va ularning ID'lari o'zgarmaydi.

1C sync worker har tenant bazasidagi navbatni alohida yuradi. Shtrix-kod keshi
kalitlari tenant bo'yicha (`retail:barcode:<tid>:<kod>`). Eski `/admin`
(sqladmin) standart tenant bazasiga bog'lanadi.

## Env

| O'zgaruvchi | Ma'nosi |
|---|---|
| `CONTROL_DATABASE_URL` | markaziy baza, masalan `postgresql+asyncpg://postgres:toor@95.182.117.242:5433/MXMarket`. Bo'lmasa `DATABASE_URL` shu vazifada |
| `TENANT_DB_NAME_TEMPLATE` | tenant baza nomi, standart `company_{id}_db` (markaziy server, o'sha login/parol) |
| `DEFAULT_TENANT_ID` | tokensiz so'rovlar va `/admin` uchun standart kompaniya (bo'lmasa eng kichik id) |
| `TENANT_POOL_SIZE` / `TENANT_POOL_OVERFLOW` | har tenant engine'ining pool hajmi (5 / 10) |

Tenant bazasini boshqa serverda saqlash: markaziy `tenants.db_url` ustuniga
to'liq manzil yoziladi.

## Eski bazadan ko'chirish

```bash
python scripts/migrate_to_tenants.py \
  --source  postgresql://postgres:toor@95.182.117.242:5432/MxSale \
  --control postgresql://postgres:toor@95.182.117.242:5433/MXMarket \
  [--only 17,16] [--orphans-to 17] [--force] [--dry-run]
```

- Manba bazaga hech narsa yozilmaydi.
- Har kompaniya uchun: tenant yozuvi + baza + migratsiya, keyin qatorlar
  **id'lari saqlangan holda** ko'chiriladi (kassa keshlari, 1C ichki id'lar
  o'zgarmaydi), ketma-ketliklar qayta o'rnatiladi.
- Tovar qaysi kompaniyaga: `products.company_id`, bo'lmasa narx/qoldiq/sotuv/
  aksiya/slot bog'lanishi bor kompaniyalarga (bir tovar bir nechta bazada
  bo'lishi mumkin); yetim tovarlar `--orphans-to` (standart: narxi eng ko'p
  kompaniya) ga.
- Boshqa kompaniya filialida ishlagan kassir shu kompaniya bazasiga ham
  ko'chiriladi (`company_id` shu kompaniya qilinadi); chet FK'lar NULL yoki
  qator tashlanadi — hisobot chiqadi. Unikal 1C login takrorlansa asl
  kompaniya foydalanuvchisida qoladi.
- SUPERADMIN → `control_users`; `user_index`/`token_index` to'ldiriladi.
- Tenant bazasi bo'sh bo'lmasa `--force` siz ko'chirilmaydi.

## Testlar

Scratchpad harness `tenant_harness.py`: markaziy baza + har test uchun tenant
bazalari; barcha 18 regression suite multi-tenant rejimda o'tadi (470 tekshiruv),
qo'shimcha izolyatsiya tekshiruvlari `t_sale_cancel_test.py` da, SUPERADMIN'ning
boshqa kompaniyaga filial/foydalanuvchi qo'shishi `t_admin_cross_tenant_test.py` da,
kompaniyani tozalash `t_company_reset_test.py` da, tovar tahriri `t_product_edit_test.py` da,
foydalanuvchiga ombor biriktirish `t_user_warehouses_test.py` da, 1C pull rejimi `t_branch_pull_sync_test.py` da, qoldiq tuzatish API `t_stock_adjust_test.py` da, tovarlar sahifasi qoldiq filtri `t_products_stock_filter_test.py` da, kategoriya kodi `t_category_code_test.py` da.

## Kompaniyalar va Filiallar sahifalari — 2026-10-06

Satr amallari bitta **«⋯» menyuda** (`templates/retail_admin/_rmenu.html`, `base.html`dagi `rmenuToggle`):
ustunlar toraymaydi, ma'lumot sig'adi. Menyu ekranga nisbatan joylashadi (jadval o'rami kesmaydi), pastga
sig'masa yuqoriga ochiladi, ↑↓/Esc bilan boshqariladi, tashqariga bosilsa yopiladi; karta (grid) ko'rinishida ham
o'sha menyu. Kompaniyalar: Tahrirlash · Xavfsizlik kalitlari (alohida oynada: ro'yxat, o'chirish, yangi/almashtirish)
· Filiallari · Tozalash… · O'chirish…; jadvalda «Kalitlar» ustuni (soni). Filiallar: Tahrirlash · Qoldiqni
qaytarish… · Tozalash…; fiskal modul sozlangan filialda «fiskal» belgisi. Xavfsizlik kaliti endi **shu
kompaniyaning o'z bazasiga** yoziladi/o'chiriladi (`_company_db`), topbar'da qaysi kompaniya tanlanganidan qat'i
nazar (o'chirish formasi `company_id` yuboradi; `company_id`siz eski so'rov — avvalgidek joriy sessiya).

## Kompaniyani o'chirish — 2026-10-06

`/retail-admin/companies` → «O'chirish…» (faqat SUPERADMIN). Tasdiqlash sahifasi nima o'chishini ko'rsatadi: baza nomi
va hajmi, filiallar, qatorlar (sotuv, tovar, foydalanuvchi, mijoz …), 1C ga yetib bormagan sotuvlar; kompaniya nomi
aynan yoziladi va SUPERADMIN o'z parolini qayta kiritadi. Keyin:

1. `pg_dump` bo'lsa to'liq nusxa `backups/company_<id>_before_delete_<vaqt>.dump` (MinIO'ga ham) — nusxa olinmasa
   o'chirish boshlanmaydi; `pg_dump` yo'q bo'lsa nusxasiz davom etadi (xabarda aytiladi);
2. `tenancy.delete_tenant`: markaziy yozuv `deleting` → ulanish havzasi yopiladi → `user_index` / `token_index`
   dan uning qatorlari o'chadi (loginlar bo'shaydi) → `DROP DATABASE … WITH (FORCE)` (ulanishlar avval uziladi;
   PostgreSQL < 13 da oddiy DROP) → markaziy yozuv `deleted` holatida qoladi (kim, qachon, nusxa fayli — `note`);
   id qayta ishlatilmaydi;
3. Redis: `user:session:<id>:*`, `retail:barcode:<id>:*`, `rt:<id>` o'chadi.

Cheklovlar: standart (ommaviy) tenant (`DEFAULT_TENANT_ID`) va oxirgi faol kompaniya o'chirilmaydi; o'chirilayotgan
kompaniya admin panelda tanlangan bo'lsa, tanlov bekor bo'lib Kompaniya tanlash sahifasiga qaytadi. Boshqa
kompaniyalarning bazalari, markaziy MXIK ma'lumotnomasi, dastur versiyalari va SUPERADMIN hisoblari tegilmaydi.
Kod: `config/tenancy.py` (`delete_tenant`, `drop_tenant_database`), `apps/retail_admin/routes.py`
(`company_delete_page/apply`), `apps/company/reset.py` (`dump_tenant_database(…, "before_delete")`,
`after_delete_cleanup`), shablon `company_delete.html`.

