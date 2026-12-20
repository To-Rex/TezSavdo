# Alohida mijoz ilovasi — bitta kompaniyaning o'z ilovasi

**Nima:** umumiy mijoz ilovasining (Play Market / App Store) bitta kompaniyaga qotirilgan nusxasi. Mijoz kompaniya
tanlamaydi: ilovani ochadi, telefon raqami bilan kiradi va darhol shu kompaniyaning katalogini ko'radi. Ilova o'z nomi,
ikonkasi va rangi bilan do'konlarda alohida turadi. Telegram do'kon boti bilan bir xil g'oya — faqat mobil ilovada.

**Nima o'zgarmagan:** umumiy ilova, kassa, 1C va Telegram bot. Mobil API (`docs/CUSTOMER_MOBILE_API.md`) o'sha — alohida
ilova ikki yo'l qo'shadi xolos. Mijoz ikkala ilovadan ham kira oladi: hisobi, buyurtmalari va keshbegi bitta.

Kod: `apps/customer_app/` (`control_models.py`, `service.py`, `routes.py`), admin — `apps/retail_admin/customer_app_pages.py`
(`/retail-admin/customer-app`, bo'lim `customer-app`). Testlar — `tests/test_customer_app.py` (real PostgreSQL).

## 1. Kompaniya tomoni (admin panel)

**Xizmatlar → Alohida mobil ilova** (`/retail-admin/customer-app`). Yozadi: SUPERADMIN, ADMIN, MANAGER; ko'radi: CEO.

| Amal | Nima bo'ladi |
|---|---|
| **Ilovani yoqish** | Kompaniya uchun kalit yaratiladi va ishlay boshlaydi. Standart holat — o'chiq: yoqilmaguncha bu yo'ldan kompaniyaga hech kim qo'shila olmaydi |
| **Kalit va manzillar** | Dasturchiga beriladigan narsa: kalit, API manzili, sozlama manzili, tayyor yig'ish buyrug'i |
| **Ko'rinish** | Ilova nomi (bo'sh — kompaniya nomi), asosiy rang (`#RRGGBB`), logotip — «Kompaniyalar» sahifasidagi logotip. Ilova har ochilganda serverdan oladi — qayta yig'ish shart emas |
| **Yangi mijozni ro'yxatdan o'tkazish** | Yoqilgan: raqami mijozlar ro'yxatida yo'q odam ilovada o'zi mijoz bo'ladi. O'chirilgan: faqat ro'yxatdagi mijozlar kiradi |
| **Yangi mijozni 1C ga yuborish** | 1C sozlangan kompaniyada yangi mijoz avval 1C da ochiladi (`add_client`); 1C javob bermasa mijoz ochilmaydi |
| **Do'konda tasdiqlash** | Yoqilgan (butun kompaniya yoki ayrim filiallar uchun): ilovada har yangi ulanish (yangi odam ham, ro'yxatdagi mijoz ham) darhol o'tmaydi — do'konda kassirga QR kodini ko'rsatadi, kassa skanerlagach ulanadi (2.2a). Qoida Telegram mijoz boti bilan umumiy; filial bo'yicha «Filiallar» sahifasida ham yoqiladi. **«Mijozlar»** sahifasida tasdiqlanmagan odam ro'yxatning ichida «Tasdiq kutilmoqda» belgisi bilan ko'rinadi va item menyusida **«Tasdiqlash»** bor (2026-12-11); xuddi shu tugma bot/ilova sahifalaridagi kartada ham bor (2026-12-10) — kassa QR skani bilan bir xil natija, so'rovda `via = ADMIN` |
| **Do'kon havolalari** | Play Market / App Store sahifasi (ixtiyoriy) — ilova «yangilash» tugmasida ishlatadi |
| **O'chirish** | Kalit ishlamaydi: ilova ochilmaydi, yangi kirish yopiladi. Mijozlar, buyurtmalar, umumiy ilova joyida qoladi |
| **Kalitni almashtirish** | Faqat ADMIN / SUPERADMIN, joriy kalitni yozib tasdiqlaydi. Eski kalit bilan chiqarilgan ilovalar ishlamay qoladi |
| **Ilovadagi mijozlar** | Ilova orqali kirganlar: qanday qo'shilgani, qurilma, versiya, oxirgi faollik; qidiruv, Excel |

Majburiy yangilanish — mavjud **Xizmatlar → Mobil ilovalar** bo'limida: har alohida ilova o'z tegi bilan ro'yxatga qo'shiladi.

## 2. Ilova tomoni (dasturchi uchun)

Ilova ichiga **bitta qiymat** yoziladi — kalit (`APP_CODE`). Kalit sir emas (ilova ichida turadi): u faqat «qaysi
kompaniya» ekanini bildiradi. Hisobga kirish baribir SMS kod bilan.

```
flutter build appbundle --dart-define=APP_CODE=<kalit>
```

Bitta koddan ko'p ilova (Flutter «flavor»): har kompaniya uchun o'z `applicationId` / `bundleId`, nomi, ikonkasi va
`APP_CODE`. `APP_CODE` bo'sh bo'lsa — ilova umumiy rejimda (kompaniya tanlash bilan), ya'ni kod bitta qoladi.

### Ishlash tartibi

| # | Qachon | So'rov | Natija |
|---|---|---|---|
| 1 | Ilova ochilganda | `GET /api/v1/mobile/app/{kalit}` | Kompaniya, nom, logotip, rang — token shart emas |
| 2 | Kirish | `POST /api/v1/mobile/auth/request-code` → `POST /api/v1/mobile/auth/verify` | Tokenlar (umumiy ilovadagi kabi) |
| 3 | Kirgach va har ochilganda | `POST /api/v1/mobile/app/{kalit}/join` | Hisob shu kompaniyaga qo'shiladi; javobda kompaniya yozuvi |
| 3a | 3-qadam `403 CONFIRM_REQUIRED` bersa | `GET /api/v1/mobile/qr` + `join` ni takrorlash | «Do'konda tasdiqlang» ekrani: QR kassirga ko'rsatiladi, kassa skanerlagach `join` `200` beradi (2.2a) |
| 4 | Keyin | mobil API — `tenant_id` bilan | Katalog, buyurtma, keshbek, qarz, manzillar |

Kompaniya ro'yxati (`GET /mobile/companies`) alohida ilovada ko'rsatilmaydi — `tenant_id` 1-qadamdan ma'lum.

### 2.1. Ilova sozlamasi

```
GET /api/v1/mobile/app/{kalit}
```

**Ochiq — token shart emas.** Javob `200`:

```json
{
  "code": "k7m2x9qp4d8fabcd",
  "tenant_id": 7,
  "company_name": "Shop Market",
  "title": "Shop Go",
  "business_type": "RETAIL",
  "logo_url": "https://market.mxsoft.uz/api/v1/mobile/companies/7/logo?v=1788933224",
  "color": "#C2410C",
  "signup": true,
  "signup_confirm": false,
  "signup_confirm_branches": [3],
  "android_url": "https://play.google.com/store/apps/details?id=uz.shopgo",
  "ios_url": null,
  "updated_at": "2026-11-19T16:01:00"
}
```

| Kalit | Turi | Tavsif |
|---|---|---|
| `tenant_id` | int | Kompaniya ID — keyingi hamma so'rovda (`/mobile/companies/{tenant_id}/…`, buyurtmada `tenant_id`) |
| `company_name` | string | Kompaniya nomi |
| `title` | string | Ilova nomi (sozlanmagan bo'lsa kompaniya nomi) |
| `business_type` | string | `RETAIL` — «Katalog», `KITCHEN` — «Menyu», `FITNESS` / `CLOTHING` — `RETAIL` kabi (umumiy ilovadagi kabi) |
| `logo_url` | string? | Kompaniya logotipi (public); yo'q — `null` |
| `color` | string? | Asosiy rang `#RRGGBB`; `null` — ilovaning o'z rangi |
| `signup` | bool | Ro'yxatda yo'q odam o'zi ro'yxatdan o'ta oladimi (kirish ekranidagi matn uchun) |
| `signup_confirm` | bool | Hamma yangi mijoz do'konda (kassada QR orqali) tasdiqlanadimi. Ma'lumot uchun — aniq javobni `join` beradi |
| `signup_confirm_branches` | int[] | Tasdiqlash faqat shu filiallar (`branch_id`) orqali kelgan yangi mijoz uchun yoqilgan; bo'sh — yo'q |
| `android_url`, `ios_url` | string? | Do'kondagi sahifa |
| `updated_at` | string | Sozlama oxirgi o'zgargan vaqt (kesh uchun) |

Javob `Cache-Control: public, max-age=60`. Ilova oxirgi javobni saqlab qo'ysin — internet bo'lmaganda ham o'z nomi va
rangi bilan ochilsin.

`404` `APP_NOT_FOUND` — kalit noto'g'ri, ilova o'chirilgan yoki kompaniya faol emas. Ilova «Ilova vaqtincha ishlamayapti»
deb ko'rsatadi (kirishga o'tmaydi).

### 2.2. Kompaniyaga qo'shilish

```
POST /api/v1/mobile/app/{kalit}/join
Authorization: Bearer <access_token>
```

Tana ixtiyoriy (hamma maydon ixtiyoriy):

| Kalit | Turi | Tavsif |
|---|---|---|
| `name` | string | Yangi mijozning ismi. Berilmasa — hisobdagi ism, u ham bo'lmasa «Mobil ilova mijozi» |
| `branch_id` | int | Mijoz tanlagan do'kon — sukut filial bo'ladi (kompaniyaniki bo'lmasa e'tiborsiz) |
| `platform` | string | `android` / `ios` — faqat admin paneldagi jurnal uchun |
| `app_version` | string | Ilova versiyasi — faqat jurnal uchun |

Javob `200`:

```json
{
  "status": "CREATED",
  "created": true,
  "company": {"tenant_id": 7, "company_name": "Shop Market", "business_type": "RETAIL", "logo_url": null,
              "customer_id": 412, "role": null, "customer_name": "Dilnoza", "last_branch_id": 3},
  "account": {"id": 95, "phone": "+998935550020", "name": "Dilnoza", "role": "CUSTOMER", "kind": "INDIVIDUAL",
              "gender": null, "birth_date": null, "age": null},
  "app": {"code": "…", "tenant_id": 7, "title": "Shop Go", "…": "2.1 dagi javob"}
}
```

| `status` | Ma'nosi |
|---|---|
| `EXISTING` | Hisob bu kompaniyaga allaqachon bog'langan (odatdagi holat — har ochilishda) |
| `LINKED` | Raqam kompaniyaning mijozlar ro'yxatida topildi va hisobga bog'landi |
| `CREATED` | Yangi mijoz ochildi (`created: true` — «xush kelibsiz» ko'rsatish uchun) |

`company` — `GET /mobile/companies` dagi yozuv shakli (`CUSTOMER_MOBILE_API.md` 3.1). Takror chaqirish xavfsiz: dublikat
mijoz ochilmaydi. Ilova buni **har ochilganda** chaqirsin — kompaniya mijozni qayta bog'lagan bo'lsa ham holat to'g'ri
qoladi va admin panelda «oxirgi faollik» yangilanadi.

Tartib kassadagi QR biriktirish va Telegram botidagi bilan bir xil (bitta funksiya — `customer_bot.register.join`):
bog'langan → telefon bo'yicha topildi → yangi mijoz.

### 2.2b. Ism yaroqsiz bo'lsa

Telegram profilidagi ism, SMS bilan kirgan hisobning ismi yoki ilovadan yuborilgan ism faqat raqam / emoji /
salomlashish bo'lishi mumkin (`😀😀😀`, `12345`, `salom`). Qoida — `customer_bot.register.name_problem` (bitta joy,
bot bilan umumiy):

| Yaroqli | Yaroqsiz |
|---|---|
| `Ali Valiyev`, `Али Валиев`, `O'ktam`, `Abdulla-Zoda`, `A. Valiyev`, `Ёқуб` | `😀😀😀`, `12345`, `Ali 123`, `salom`, `!!!` |

Qoida **keng** (kirill + lotin, apostrofning hamma ko'rinishi, chiziqcha, nuqta, bitta harfli ism ham o'tadi) —
yolg'on rad bermasin.

* **Bot:** ism yaroqsiz bo'lsa chat `ASKNAME` — raqam saqlanadi, hech narsa yaratilmaydi (hisob ham, mijoz ham,
  1C yozuvi ham). Bot ism so'raydi, yaroqli javobdan keyin oqim davom etadi.
* **Ilova:** `join` javobida `name_problem` (`null` — ism joyida; `empty` / `no_letter` / `bad_chars` / `hello` /
  `too_long`). Eski ilova javobni e'tiborsiz qoldiradi — xatti-harakat o'zgarmaydi (mijoz baribir yaratiladi);
  yangi ilova shu maydonni ko'rib o'z formasida ism so'raydi va `name` bilan qayta yuboradi yoki
  `PATCH /api/v1/mobile/profile` bilan to'g'rilaydi.

### 2.2a. Do'konda tasdiqlash (kompaniya yoqgan bo'lsa)

Kompaniya «Do'konda tasdiqlash» ni yoqqan bo'lsa hisob ilovada **birinchi marta ulanayotganda** (`join`) darhol
ulanmaydi — egasining qarori (2026-11-21): har ulanish tasdiqlanadi, raqami mijozlar ro'yxatida bor yoki hisobi
allaqachon bog'langan odam ham. Javob `403`:

```json
{
  "detail": "Ulanishni yakunlash uchun do'konda kassirga QR kodingizni ko'rsating.",
  "error": {
    "code": "CONFIRM_REQUIRED",
    "message": "Ulanishni yakunlash uchun do'konda kassirga QR kodingizni ko'rsating.",
    "details": {"company_name": "Shop Market", "qr_path": "/api/v1/mobile/qr", "qr_ttl": 60, "retry_after": 5}
  }
}
```

Bu xato emas, **holat**: hisob kutish ro'yxatiga yozildi, hech narsa ulanmagan (yangi odamga kompaniya mijozi ham, 1C
yozuvi ham hali ochilmagan). Ilova:

1. «Do'konda tasdiqlang» ekranini ko'rsatadi: `GET /api/v1/mobile/qr` (mijoz tokeni bilan — umumiy ilovadagi «Kassa uchun
   QR», kompaniyaga bog'lanmagan hisobda ham ishlaydi) → `qr_payload` dan QR chizadi. QR `qr_ttl` (60) soniya amal
   qiladi — muddati tugashidan oldin qayta so'raladi.
2. Shu ekranda `join` ni har `retry_after` (5) soniyada qayta yuboradi (o'sha tana bilan). Kassir QR ni skanerlagach
   javob `200` bo'ladi (`status: "EXISTING"`) — ilova odatdagidek ochiladi. «Tekshirish» tugmasi ham shu so'rov.
3. Ekran yopilib qayta ochilsa — yana `join`: holat serverda saqlanadi, hech narsa yo'qolmaydi.

Kassa tomoni — mavjud «QR bilan biriktirish» (`POST /api/v1/customers/attach-by-qr`), o'zgarmagan: ro'yxatdagi
mijozga ulanadi (dublikat yo'q), yo'q bo'lsa shu paytda ochiladi (1C sozlangan kompaniyada avval 1C da). Admin panelda
bunday hisob «do'konda tasdiqlandi» deb ko'rinadi. Tasdiq — faqat kassa skaneri (kassir mijozni telefon bilan qo'shishi
yoki mijoz 1C dan kelishi tasdiq emas).

Ilovada bir marta ulangan hisob (ilova jurnalida bor — `customer_app_users`) har ochilishda qayta so'ralmaydi; kompaniya
bilan bog'lanishi uzilgan bo'lsa — yangi ulanish, yana tasdiq. Qoida yoqilishidan oldin ulangan hisoblarga tegilmaydi.

Qoida `branch_id` ga ham bog'liq bo'lishi mumkin (kompaniya faqat ayrim filiallarda yoqgan — `signup_confirm_branches`):
`join` ga yuborilgan `branch_id` shu ro'yxatda bo'lsa tasdiqlash so'raladi; `branch_id` yuborilmasa (yoki yaroqsiz) va
qaysidir filialda qoida bor bo'lsa ham — qat'iyrog'i. Qoidasiz filialni tanlagan odam darhol ulanadi.

### 2.3. Xatolar

Umumiy format (`apps/base/errors.py`): matn — `detail`, barqaror kod — `error.code`.

| HTTP | `error.code` | Qachon | Ilova nima qiladi |
|---|---|---|---|
| 401 | `NOT_AUTHENTICATED` | Token yo'q / eskirgan / hisob bloklangan | Tokenni yangilaydi (`/mobile/auth/refresh`), bo'lmasa kirish ekrani |
| 404 | `APP_NOT_FOUND` | Kalit noto'g'ri yoki ilova o'chirilgan | «Ilova vaqtincha ishlamayapti» |
| 403 | `SIGNUP_CLOSED` | Raqam mijozlar ro'yxatida yo'q va o'zi ro'yxatdan o'tish yopiq | «Do'konga murojaat qiling» (`error.details.company_name`) |
| 403 | `ACCOUNT_BLOCKED` | Hisob bloklangan | Xabar, kirishga qaytaradi |
| 503 | `SIGNUP_UNAVAILABLE` | Yangi mijozni hozir ochib bo'lmadi (1C javob bermadi) | «Birozdan keyin urinib ko'ring», qayta urinish tugmasi |
| 403 | `CONFIRM_REQUIRED` | Ulanish do'konda tasdiqlanishi kerak (2.2a) — hali ulanmagan | QR ekrani; `join` ni `error.details.retry_after` soniyada takrorlaydi |

### 2.4. Bildirishnomalar, yangilanish, do'konlar

- **Bildirishnoma (push).** Har alohida ilova o'z `applicationId` / `bundleId` bilan Firebase loyihasiga qo'shiladi
  (umumiy ilova turgan loyihaga yangi ilova sifatida) — server tomonida o'zgarish kerak emas.
- **Majburiy yangilanish.** «Mobil ilovalar» bo'limida har ilova o'z tegi bilan — umumiy ilovadagi tekshiruv o'sha.
- **Do'konlar.** Har ilova alohida joylanadi. Apple shablon asosidagi ilovani odatda kompaniyaning o'z dasturchi
  hisobidan talab qiladi (bitta hisobdan ko'p nusxa rad etilishi mumkin).
- **SMS matni** umumiy («TezSavdo tasdiqlash kodi: …») — operator tasdiqlagan shablon, alohida ilova uchun o'zgarmaydi.
- **Do'kon tekshiruvi (App Review).** Demo raqamlar (`CUSTOMER_MOBILE_API.md` «OTP qoidalari») alohida ilovada ham
  ishlaydi: tekshiruvchi shu raqam bilan kiradi va kompaniyaga yangi mijoz bo'lib qo'shiladi — buning uchun «Yangi
  mijozni ro'yxatdan o'tkazish» yoqilgan bo'lsin (yoki demo raqam mijozlar ro'yxatiga oldindan kiritilsin).

## 3. Xavfsizlik

- Kalit **yoqilmagan** kompaniyaga bu yo'ldan hech kim qo'shila olmaydi (standart — o'chiq). Kompaniya raqami kalit emas:
  `tenant_id` ni sanab chiqish bilan kompaniyaga qo'shilib bo'lmaydi.
- Kalit orqali mumkin bo'lgan yagona narsa: **SMS kod bilan tasdiqlangan** telefon egasi shu kompaniyaning mijozi bo'ladi
  (bitta telefon — bitta mijoz). Boshqa kompaniyalarga hech narsa yozilmaydi.
- Kalit almashtirilsa eski ilovalar ishlamaydi — shuning uchun faqat ADMIN / SUPERADMIN va tasdiq bilan; MX Agent
  (yordamchi) bu amalni bajara olmaydi (`actions.EXCLUDED`).
- Kirish, token, bloklash — umumiy ilovadagi qoidalar (`mobile_service`).
- «Do'konda tasdiqlash» yoqilgan kompaniyada yangi mijoz faqat do'kon xodimi (kassa) QR ni skanerlagach ochiladi — kalitni
  bilgan odam masofadan o'zini mijoz qilib (1C ga ham) yoza olmaydi. QR imzolangan va 60 soniya amal qiladi.

## 4. Jadvallar (markaziy baza)

| Jadval | Nima |
|---|---|
| `customer_apps` | Kompaniyaning ilova sozlamasi (kompaniyaga bitta qator): `code` (unikal), `enabled`, `title`, `color`, `signup`, `signup_1c`, `android_url`, `ios_url` |
| `customer_app_users` | Ilova orqali kirgan hisoblar ((kompaniya, hisob) — bitta qator): `via` (EXISTING / LINKED / CREATED / CONFIRMED — do'konda tasdiqlangan), `platform`, `app_version`, `joined_at`, `last_seen_at` — faqat jurnal |
| `customer_signup_rules` | «Do'konda tasdiqlash» qoidalari (Telegram bot bilan umumiy): `tenant_id`, `branch_id` (`0` — butun kompaniya), `confirm` |
| `customer_signup_requests` | Tasdiq kutayotganlar ((kompaniya, hisob) — bitta qator): `source` (BOT / APP), `branch_id`, `status` (WAITING / CONFIRMED / CANCELLED), kim va qaysi filialda tasdiqlagani |

Mijozning o'zi va bog'lanishi avvalgi joyida: kompaniya bazasidagi `customers` va markaziy `customer_company_links`.
Ilovada o'zi ro'yxatdan o'tgan mijoz oddiy `customers` qatori bo'ladi (kassa, 1C, admin panel uni odatdagidek ko'radi).
