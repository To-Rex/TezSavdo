# TezSavdo Mijoz Ilovasi (Mobil) — API Hujjatlari

Mijoz mobil ilovasi uchun to'liq API. Barcha so'rovlar JSON, javoblar JSON.
Asosiy manzil: `https://market.mxsoft.uz`

---

## Umumiy qoidalar

| Qoida | Qiymat |
|---|---|
| Base URL | `https://market.mxsoft.uz` |
| Prefix | `/api/v1/mobile` (admin: `/api/v1/mobile-admin`) |
| Auth | `Authorization: Bearer <access_token>` sarlavhasi |
| Content-Type | `application/json` |
| Kodlash | UTF-8 |
| Sana formati | ISO 8601 (`2026-10-24T12:30:00`) |
| Pul | So'm, son yoki satr (`"150000"` yoki `150000`) |

### Sahifalash (infinite scroll)
Ro'yxat endpointlari **keyset** sahifalaydi — `offset` emas (narx/qoldiq o'zgarganda yoki yangi buyurtma qo'shilganda offset sahifalar siljib, element ikki marta kelishi yoki tushib qolishi mumkin):

| Endpoint | Tartib | So'rov | Standart `limit` |
|---|---|---|---|
| `GET /companies/{tid}/catalog` | nom bo'yicha (`discounted=1` — chegirma foizi bo'yicha kamayish) | `limit`, `after_id` | 100 (maks 500) |
| `GET /orders` | yangisi birinchi | `limit`, `before_id` | 100 (maks 500) |
| `GET /deliveries` | yangisi birinchi | `limit`, `before_id` | 100 (maks 500) |
| `GET /favorites` | yangisi birinchi | `limit`, `before_id` | 300 (maks 500) |
| `GET /cashback` (harakatlar) | yangisi birinchi | `limit`, `before_id` | 50 (maks 500) |

Har javobda `has_more` (bool — davomi bormi) va `last_id` (int? — shu sahifaning oxirgi elementi kursori). Keyingi sahifa: katalogda `?after_id=<last_id>`, qolganlarida `?before_id=<last_id>`, o'sha `limit` bilan. Kursor berilmasa — birinchi sahifa; eski ilovalar uchun javob avvalgidek (faqat ikki kalit qo'shilgan). Katalogda `search`/`category_id`/`branch_id` ni har sahifada bir xil yuboring; `after_id` tovari o'chirilgan bo'lsa birinchi sahifadan boshlanadi.

### Telefon formati
Barcha joylarda `+998901234567` shaklida (12 raqam, `998` bilan). Qabul qilinadi:
`998901234567`, `901234567` (9 xonali — avtomatik `998` qo'shiladi), `+998 90 123-45-67`, `8901234567`.

### OTP qoidalari
| Parametr | Qiymat |
|---|---|
| Kod uzunligi | 6 raqam |
| Amal qilish muddati | 180 soniya |
| Xato urinishlar | 5 ta (keyin kod bekor bo'ladi) |
| Qayta yuborish oralig'i | 30 soniya |
| SMS sozlanmagan bo'lsa | javobda `dev_code` qaytadi (test kodi) |
| Demo raqamlar | `+998901234567` va `+998901234568` — kod har doim `123456` (test/demo; env: `DEMO_OTP_PHONE`, `DEMO_OTP_EXTRA_PHONES`, `DEMO_OTP_CODE`) |

### Hisob rollari (`account.role`)
| Qiymat | Ma'nosi |
|---|---|
| `CUSTOMER` | Oddiy mijoz |
| `COURIER` | Kuryer (yetkazib beruvchi) |
| `SUPPLIER` | Ta'minotchi |

### Hisob turlari (`account.kind`)
| Qiymat | Ma'nosi |
|---|---|
| `INDIVIDUAL` | Jismoniy shaxs |
| `CORPORATE` | Korporativ mijoz |

### Korporativ xodim rollari (`link.role`)
| Qiymat | Ma'nosi |
|---|---|
| `HEAD` | Rahbar — xodimlar va yetkazib beruvchilarni boshqaradi |
| `MANAGER` | Menejer — xodimlar va yetkazib beruvchilarni boshqaradi |
| `STAFF` | Xodim — faqat buyurtma beradi |

### Buyurtma holatlari (`status`)
| Qiymat | Ma'nosi |
|---|---|
| `NEW` | Yangi — hali qabul qilinmagan (bekor qilish mumkin) |
| `PICKING` | Yig'ilmoqda — do'kon yig'uvchisi (PICKER) buyurtmani oldi, tovarlarni rastadan yig'ayapti (bekor qilish hali mumkin) |
| `PICKED` | Yig'ildi — hamma qator belgilandi (topildi / yo'q / o'rniga); `total_amount` yig'ilgan summaga teng; kassir qabulini kutadi |
| `ACCEPTED` | Qabul qilindi — sotuv + qarz (DEBT) yozildi (yig'ilgan buyurtmada — yig'ilgan miqdor va o'rniga olingan tovarlar bilan) |
| `READY` | Tayyor — yetkazib berishga tayyor |
| `COURIER` | Kuryerda — kuryerga biriktirilgan (mobil kuryer yoki Telegram bot kuryeri, `courier_name`) |
| `DELIVERED` | Yetkazildi (`delivered_at`); mijoz `POST /orders/{id}/confirm` bilan qabul qilganini tasdiqlaydi (`customer_confirmed_at`) |
| `CANCELLED` | Bekor qilindi |

### Xatolar
Xato javob standart shaklda: `{"detail": "Xato matni"}`.
| HTTP | Ma'nosi |
|---|---|
| `400` | Noto'g'ri so'rov (kod, miqdor, holat…) |
| `401` | Token yo'q, eskirgan yoki hisob bloklangan |
| `403` | Ruxsat yo'q (rol mos emas) |
| `404` | Topilmadi (buyurtma, kompaniya, manzil…) |
| `429` | Juda tez-tez — qayta yuborish oralig'i |

---

## 1. Kirish (Auth)

### 1.1. Kod so'rash
```
POST /api/v1/mobile/auth/request-code
```
Telefonga 6 xonali tasdiqlash kodi yuboradi.

**So'rov tana:**

| Kalit | Turi | Majburiy | Tavsif |
|---|---|---|---|
| `phone` | string | ✅ | Telefon raqam (yuqoridagi format) |

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `ok` | bool | Doim `true` |
| `expires_in` | int | Kod necha soniya amal qiladi (180) |
| `dev_code` | string? | SMS provayderi sozlanmagan bo'lsa — test kodi shu yerda |

**Xatolar:** `400` telefon noto'g'ri, `429` 30 soniya ichida qayta so'ralgan.

---

### 1.2. Kodni tasdiqlash (kirish)
```
POST /api/v1/mobile/auth/verify
```
Kodni tekshiradi. Hisob yo'q bo'lsa — **avtomatik ochiladi** (ro'yxatdan o'tish ham shu).

**So'rov tana:**

| Kalit | Turi | Majburiy | Tavsif |
|---|---|---|---|
| `phone` | string | ✅ | Telefon raqam |
| `code` | string | ✅ | SMS'dagi 6 xonali kod |

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `access_token` | string | Kirish tokeni — sarlavhaga qo'yiladi (30 kun) |
| `refresh_token` | string | Yangilash tokeni (90 kun) — faqat 1.3 uchun, sarlavhaga qo'yilmaydi |
| `token_type` | string | `bearer` |
| `expires_in` | int | Access tokenning amal qilish muddati, soniya |
| `refresh_expires_in` | int | Refresh tokenning amal qilish muddati, soniya |
| `account.id` | int | Hisob ID (global) |
| `account.phone` | string | Telefon |
| `account.name` | string? | Ism (bo'lmasa `null`) |
| `account.role` | string | Rol: `CUSTOMER`/`COURIER`/`SUPPLIER` |
| `account.kind` | string | Turi: `INDIVIDUAL`/`CORPORATE` |
| `account.avatar_url` | string? | Profil surati manzili (`/api/v1/mobile/me/avatar?v=...`, token bilan); surat yo'q — `null` |
| `companies` | array | Hisob bog'langan kompaniyalar (tuzilishi: 3.1) |

**Xatolar:** `400` kod noto'g'ri/muddati o'tgan, `403` hisob bloklangan.

---

### 1.3. Tokenni yangilash
```
POST /api/v1/mobile/auth/refresh
Content-Type: application/json

{ "refresh_token": "<refresh_token>" }
```
Access token tugaganda (yoki tugashiga yaqin) ilova shu so'rovni yuboradi — OTP qayta so'ralmaydi.
Yangi token **juftligi** qaytadi: eski refresh o'rniga yangisini saqlang.

Moslik: body'siz, `Authorization: Bearer <refresh_token>` (yoki hali amal qilayotgan `access_token`) bilan ham ishlaydi.

**Javob 200:** 1.2 dagi token maydonlari (`access_token`, `refresh_token`, `token_type`, `expires_in`, `refresh_expires_in`).

**Xatolar:** `401` — refresh token yo'q, yaroqsiz yoki muddati o'tgan (ilova OTP orqali qayta kiradi); hisob bloklangan.

---

## 2. Profil va balans

### 2.1. Mening profilim
```
GET /api/v1/mobile/me
```

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `account.id` | int | Hisob ID |
| `account.phone` | string | Telefon |
| `account.name` | string? | Ism |
| `account.role` | string | Rol |
| `account.kind` | string | Turi |
| `account.avatar_url` | string? | Profil surati manzili (`/api/v1/mobile/me/avatar?v=...`, token bilan); surat yo'q — `null` |
| `companies` | array | Kompaniyalar (3.1 tuzilishi) |

---

### 2.2. Profilni tahrirlash
```
PATCH /api/v1/mobile/me
```
**So'rov tana:**

| Kalit | Turi | Majburiy | Tavsif |
|---|---|---|---|
| `name` | string? | ❌ | Yangi ism; bo'sh satr — global hisobda o'chiriladi |
| `gender` | string? | ❌ | Jinsi: `MALE` yoki `FEMALE` (sinonimlar `erkak`/`ayol`, `m`/`f` ham qabul qilinadi); bo'sh satr — tozalanadi; boshqa qiymat — 400 |
| `birth_date` | string? | ❌ | Tug'ilgan sana `YYYY-MM-DD`; bo'sh — tozalanadi; kelajak sana — 400 |
| `age` | number? | ❌ | Yosh (0–150). `birth_date` berilmasa tug'ilgan sana «bugundan N yil oldin» deb yoziladi; ikkalasi kelsa sana ustun |

Ism **global**: yangi ism hisobda, `companies[].customer_name` da va mijoz bog'langan **har kompaniyaning** mijoz ro'yxatida (kassa ham) bir vaqtda o'zgaradi. Teskarisi ham to'g'ri — kompaniya (admin panel, kassa, 1C) ismni o'zgartirsa `GET /me` da yangisi ko'rinadi.

Jinsi va tug'ilgan sana ham **global** (ism kabi): hisobda saqlanadi va bog'langan har kompaniyaning mijoz qatoriga
tarqaladi (kassa va admin panel ko'radi). Kompaniya kiritgan qiymat hisobda bo'sh bo'lsa o'rganiladi, mijoz o'zi
yozganining ustidan yozilmaydi. `GET /me` va `POST /auth/verify` javobidagi `account` blokida `gender`, `birth_date`,
`age` (tug'ilgan sanadan hisoblangan) bor.

**Javob 200:** `{"ok": true, "account": {...}}` — `account` `GET /me` dagi kabi.

---

### 2.2a. Profil surati

Mijoz o'z profil suratini mobil ilovadan, Telegram do'kon ilovasidan yoki veb-kabinetdan yuklaydi. Rasm serverda
320×320 WEBP'ga keltiriladi (PNG, JPEG, WEBP, GIF; 5 MB gacha), global hisobga saqlanadi va hamma joyda ko'rinadi.

```
GET /api/v1/mobile/me/avatar
```
Profil surati (WEBP). `Authorization: Bearer <access_token>` majburiy. `ETag`/`304` ishlaydi; surat yo'q — `404`.

```
POST /api/v1/mobile/me/avatar
Content-Type: multipart/form-data
```
Maydon: `photo` (yoki `file`) — rasm fayli. Muvaffaqiyat: `200 {"ok": true, "account": {...}}` — `account.avatar_url`
yangi versiya bilan. Buzilgan/rasm bo'lmagan fayl — `400`; 5 MB dan katta — `400`.

```
DELETE /api/v1/mobile/me/avatar
```
Suratni olib tashlash: `200 {"ok": true, "account": {...}}` (`avatar_url: null`).

Veb-kabinet: `/mijoz/profil` sahifasidagi «Profil surati» bo'limi (yuklash / almashtirish / o'chirish) va
`GET /mijoz/profil/avatar` (cookie sessiyasi). Telegram do'kon ilovasi: `Hisobim → Profil` (xuddi shu API).

---

### 2.3. Balanslar (qarz)
```
GET /api/v1/mobile/balance
```
Hamma kompaniyalardagi balans/qarz.

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `balances` | array | Kompaniyalar kesimida |
| `balances[].tenant_id` | int | Kompaniya (tenant) ID |
| `balances[].company_name` | string | Kompaniya nomi |
| `balances[].customer_id` | int | Shu kompaniyadagi mijoz id (tenant `customers.id`) |
| `balances[].customer_name` | string? | Shu kompaniyadagi ism (global ism bilan bir xil) |
| `balances[].role` | string? | Korporativ lavozim `HEAD`/`MANAGER`/`STAFF`; oddiy mijozda `null` |
| `balances[].balance` | float? | UZS balans: musbat — qoldiq (ta'minotchida: kompaniya mijozga qarzdor), manfiy — qarz; kompaniya bazasi javob bermasa `null` |
| `balances[].balances` | obyekt | Multivalyuta balanslar `{"UZS": -250000.0, "USD": 120.5}` — 1C yuborgan har valyuta alohida |
| `balances[].bonus_balance` | float | Kashbek bonusi (qarzdan alohida; 0 — bonus yo'q) |
| `balances[].is_supplier` | bool | **Ta'minotchi** — mijoz shu kompaniyaga mahsulot ham yetkazib beradi (kompaniyaga xos; 1C `CUSTOMER.is_supplier` yoki admin panel belgilaydi). Ilovada badge va balans izohi ("kompaniya sizga qarzdor") uchun |
| `balances[].phone_number1` | string? | **Qo'shimcha telefon** — kompaniya shu mijoz uchun yozib qo'ygan ikkinchi aloqa raqami (quyidagi 2.3a); yo'q bo'lsa `null` |

Veb-kabinetda shu ma'lumot profil sahifasining «Balans» bo'limida (`/mijoz/profil#balans`).

### 2.3a. Qo'shimcha telefon (`phone_number1`)

Hisobning kaliti — bitta telefon (`account.phone`, OTP shu raqamga boradi). Undan tashqari **har kompaniya** mijoz uchun o'zining bazasida **ikkinchi aloqa raqamini** saqlashi mumkin — masalan, ta'minotchining ombor telefoni yoki korporativ mijozning buxgalteri. Bu raqam:

| Xususiyat | Qiymat |
|---|---|
| Qayerda saqlanadi | Kompaniya bazasi, `customers.phone_number1` — kompaniyaga xos (A da bor, B da yo'q bo'lishi mumkin) |
| Kim yozadi | 1C (`CUSTOMER.phone_number1`), admin panel (mijoz kartasi), kassa API (`POST/PUT /api/v1/customers/`) |
| Mobil ilovada | **faqat o'qish**: `GET /mobile/balance` → `balances[].phone_number1`; `PATCH /mobile/me` orqali o'zgartirilmaydi |
| Kirishga ta'siri | **yo'q** — bu raqam bilan OTP olib bo'lmaydi, global hisobga bog'lanmaydi, kassada mijoz qidiruvida ishlatilmaydi |
| Ko'rsatish | Kompaniya kartasida asosiy raqam yonida (veb-kabinet shunday qiladi); bo'sh bo'lsa ko'rsatilmaydi |

Mijoz bu raqamni o'zgartirmoqchi bo'lsa — kompaniya (kassir/administrator) yoki 1C tomonidan yangilanadi; ilova o'zgarishni keyingi `GET /mobile/balance` da ko'radi.

---

### 2.4. QR kod (kassa skanerlashi uchun)
```
GET /api/v1/mobile/qr
```
Mijozning QR payload'i — kassa skanerlab mijozni kompaniyaga biriktiradi (9-bo'lim). Veb-kabinetda xuddi shu payload QR rasm sifatida: `/mijoz/qr` sahifasi (`/mijoz/qr.svg`, 60 s da o'zi yangilanadi).

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `qr_payload` | string | Imzolangan payload (QR kodga aylantiriladi) |
| `expires_in` | int | Necha soniya amal qiladi (60) |

---

### 2.4a. Hisobni o'chirish
```
GET  /api/v1/mobile/me/deletion-check
DELETE /api/v1/mobile/me        body: {"confirm": true}
```
Hisob **faqat hamma kompaniyada hammasi 0 bo'lganda** o'chiriladi: qarz yo'q, kompaniya mijozga qarzdor emas (haq
yo'q), kashbek bonusi 0, yakunlanmagan buyurtma yo'q. `deletion-check` → `{"can_delete": bool, "blockers": [...]}`;
har `blocker`: `code` (`DEBT` / `CREDIT` / `BONUS` / `OPEN_ORDER` / `UNAVAILABLE`), `tenant_id`, `company_name`,
`message` (o'zbekcha, ilovada ko'rsatish uchun), qarz/haq uchun `currency`, `amount`; buyurtma uchun `order_id`, `status`.
`DELETE /me` to'siq bo'lsa `409` `{"detail": {"code": "ACCOUNT_HAS_OBLIGATIONS", "blockers": [...]}}`; `confirm` yo'q — `400`.
Muvaffaqiyat: `{"ok": true, "status": "DELETED", "deleted_at": "…"}` — tokenlar darhol yaroqsiz, telefon raqami bo'shaydi
(xohlasa qaytadan ro'yxatdan o'tadi — yangi hisob), kompaniyalardagi mijoz tarixi (sotuvlar, qarz tarixi) saqlanadi,
sevimlilar va manzillar olib tashlanadi.

### 2.5. Kashbek
```
GET /api/v1/mobile/cashback?tenant_id={tenant_id}&limit=50&before_id=
```
Bonus balansi (qarzdan **alohida**), harakatlar (yangisi birinchi, sahifalanadi) va faol qoidalar. Bonus sotuv yakunlanganda avtomatik hisoblanadi.

**Keshbek muddati (2026-11-10).** Kompaniya keshbek qancha saqlanishini belgilaydi — `expiry.mode`: `NONE` (muddatsiz),
`ROLLING` (har bir keshbek olingan kunidan `value` kun/oy), `PERIOD` (davr — `value` kun yoki kalendar oy — oxirida
ishlatilmagani kuyadi). Ilova `expiry.label` ni qoida sifatida, `expiry.next` ni ogohlantirish sifatida ko'rsatadi
(«2 500 so'm 10.12 gacha»); `valid_until` — oxirgi amal qiladigan kun (o'sha kuni ham ishlatsa bo'ladi). Kuygan summa
tarixda `EXPIRE` harakati bo'lib chiqadi. `bonus_balance` — hozir ishlatsa bo'ladigan summa (muddati o'tgani kirmaydi).

**Query:**

| Kalit | Turi | Majburiy | Tavsif |
|---|---|---|---|
| `tenant_id` | int | ✅ | Kompaniya ID (hisob bog'langan bo'lishi kerak) |
| `limit` | int? | ❌ | Sahifadagi harakatlar soni (standart 50, maks 500) |
| `before_id` | int? | ❌ | Sahifalash: oldingi javobdagi `last_id` — undan oldingi harakatlar |

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `tenant_id` | int | Kompaniya ID |
| `bonus_balance` | float | Joriy bonus balansi (so'm) |
| `pay.enabled` | bool | Kassada bonus bilan to'lash yoqilganmi (kompaniya sozlamasi). Mijoz kassada QR ko'rsatadi yoki kassir uni tanlaydi — chekning bir qismi/hammasi bonusdan yopiladi |
| `pay.max_percent` | int | Chekning ko'pi bilan necha foizi bonus bilan yopiladi; `0` — chegara yo'q |
| `expiry.mode` | string | `NONE` — muddatsiz; `ROLLING` — har bir keshbek olingan kunidan `value` kun/oy; `PERIOD` — davr oxirida kuyadi |
| `expiry.value` / `expiry.unit` | int / string | Muddat uzunligi va birligi (`DAY` \| `MONTH`); `NONE` da `0` |
| `expiry.label` | string | Qoidaning tayyor matni (o'zbekcha), masalan «Har bir kashbek olingan kunidan 30 kun saqlanadi, ishlatilmasa kuyadi» |
| `expiry.next` | object? | Eng yaqin kuyish: `{amount, valid_until, expires_at, days_left}`; kuyadigani yo'q yoki muddatsiz — `null` |
| `expiry.upcoming` | array | Yaqin kuyishlar sana bo'yicha (eng yaqini birinchi, ko'pi bilan 12 ta sana), har biri `next` bilan bir xil |
| `expiry.*.valid_until` | string | Oxirgi amal qiladigan kun (`YYYY-MM-DD`) — shu kuni ham ishlatsa bo'ladi |
| `expiry.*.expires_at` | string | Kuyadigan payt (ISO 8601, keyingi kun 00:00) |
| `expiry.*.days_left` | int | Necha kun qoldi; `0` — bugun oxirgi kun |
| `has_more` | bool | Keyingi (eskiroq) harakatlar bormi |
| `last_id` | int? | Kursor — keyingi so'rovda `before_id` |
| `transactions` | array | Harakatlar sahifasi |
| `transactions[].id` | int | Harakat ID |
| `transactions[].kind` | string | `ACCRUAL` (hisoblandi), `SPEND` (kassada bonus bilan to'landi — `amount` manfiy), `EXPIRE` (muddati tugab kuydi — `amount` manfiy), `CORRECTION` (sotuv/qaytarish bekor qilinganda tuzatish) |
| `transactions[].amount` | float | Summa: musbat — qo'shildi, manfiy — yechildi |
| `transactions[].note` | string? | Izoh (masalan, sotuv kodi) |
| `transactions[].sale_id` / `sale_external_id` | int? / string? | Harakat bog'langan sotuv (chek raqami) — `SPEND` da bonus bilan to'langan chek, `ACCRUAL` da kashbek hisoblangan chek; bo'lmasa `null` |
| `transactions[].created_at` | string | Vaqt (ISO 8601) |
| `transactions[].valid_until` | string? | Kirim (musbat harakat) qaysi kungacha amal qiladi (`YYYY-MM-DD`); muddatsiz yoki kirim emas — `null` |
| `transactions[].remaining` | float? | Shu kirimdan hali ishlatilmagan qoldiq; kirim emas — `null` |
| `transactions[].state` | string? | Kirim holati: `ACTIVE` (qoldiq bor), `USED` (to'liq ishlatilgan), `EXPIRED` (kuygan); kirim emas — `null` |
| `rules` | array | Faol kashbek qoidalari (mijozga ko'rsatish uchun) |
| `rules[].name` | string | Qoida nomi |
| `rules[].scope` | string | `ALL` (butun savat), `CATEGORY`, `PRODUCT` |
| `rules[].customer_kind` | string | `ALL` (hamma mijoz), `INDIVIDUAL` (jismoniy), `CORPORATE` (korporativ) — javobda faqat shu mijozga tegishli qoidalar keladi |
| `customer_kind` | string | Mijozning turi shu kompaniyada: `INDIVIDUAL` yoki `CORPORATE` (korporativ hisob yoki korporativ mijoz xodimi) |
| `rules[].percent` | float? | Foiz |
| `rules[].fixed_amount` | float? | Fiks bonus (so'm) |
| `rules[].min_qty` | float? | Minimal miqdor (dona/kg) |
| `rules[].min_amount` | float? | Minimal summa (so'm) |
| `rules[].starts_at` / `ends_at` | string? | Amal muddati (ISO 8601) |
| `rules[].branch_id` | int? | Filial (bo'sh — barcha filiallar) |

**Xatolar:** `404` — kompaniya hisobga bog'lanmagan yoki mijoz topilmadi.

---

## 3. Kompaniyalar va korporativ

### 3.1. Mening kompaniyalarim
```
GET /api/v1/mobile/companies
```

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `companies` | array | Bog'langan kompaniyalar |
| `companies[].tenant_id` | int | Kompaniya (tenant) ID |
| `companies[].company_name` | string | Kompaniya nomi |
| `companies[].business_type` | string | Faoliyat turi: `RETAIL` (magazin/supermarket — katalog), `KITCHEN` (oshxona — menyu), `FITNESS` (fitnes) yoki `CLOTHING` (kiyim-kechak — **`RETAIL` bilan bir xil**). Ilova shunga qarab "Katalog"/"Menyu" ko'rinishini tanlaydi; API'lar bir xil |
| `companies[].logo_url` | string? | **Kompaniya logotipi** (2026-10-29) — public rasm manzili (token shart emas), `?v=` versiya bilan: rasm almashsa manzil o'zgaradi, eskisini keshlab turish mumkin. Logotip yo'q — `null` (ilova nomning birinchi harfini ko'rsatadi). `GET /me` dagi `companies[]`, `/companies/{id}/branches` va `/companies/{id}/catalog` javoblarida ham bor |
| `companies[].customer_id` | int | Shu kompaniyadagi mijoz qatori ID |
| `companies[].last_branch_id` | int? | Oxirgi QR biriktirilgan (skanerlangan) filial ID |
| `companies[].role` | string? | Korporativ rol: `HEAD`/`MANAGER`/`STAFF`; oddiy mijozda `null` |
| `companies[].customer_name` | string? | Mijoz nomi (snapshot) |

---

### 3.1b. Kompaniya logotipi (rasm)
```
GET /api/v1/mobile/companies/{tenant_id}/logo?v=<versiya>
```
**Public — token shart emas.** `companies[].logo_url` dagi manzil. Javob: rasm (`image/png`, `image/jpeg`,
`image/webp` yoki `image/gif`), `Cache-Control: public, max-age=86400`, `ETag`; `If-None-Match` mos kelsa `304`.
Logotip yo'q — `404`. Admin panel → **Kompaniyalar → Logotip** (yoki `PUT /api/v1/companies/{id}/logo`, multipart
`file`; SUPERADMIN yoki o'z kompaniyasining ADMIN'i) orqali yuklanadi: PNG/JPEG/WEBP/GIF, 2 MB gacha, kvadrat tavsiya.

---

### 3.1a. Kompaniya filiallari (do'konlar)
```
GET /api/v1/mobile/companies/{tenant_id}/branches
```
Katalog va buyurtmada `branch_id` tanlash uchun. Faqat faol filiallar (o'chirilmagan, bloklanmagan).

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `tenant_id` | int | Kompaniya ID |
| `company_name` | string | Kompaniya nomi |
| `last_branch_id` | int? | Oxirgi QR biriktirilgan filial (kassa skanerlagan do'kon); hali biriktirilmagan bo'lsa `null` |
| `default_branch_id` | int? | Sukut filiali: `last_branch_id` (faol bo'lsa), aks holda birinchi faol filial; filial yo'q bo'lsa `null` |
| `branches` | array | Filiallar |
| `branches[].id` | int | Filial ID — katalog va buyurtmaga shu yuboriladi |
| `branches[].name` | string | Filial nomi (do'kon) |
| `branches[].external_id` | string? | 1C filial kodi |
| `branches[].latitude` | float? | Do'kon joylashuvi — kenglik (WGS84); admin panelda xaritadan belgilanadi. Belgilanmagan — `null` |
| `branches[].longitude` | float? | Do'kon joylashuvi — uzunlik. Ilova eng yaqin do'konni tanlash / xaritada ko'rsatish / yo'l ko'rsatish uchun ishlatadi (2026-10-29) |

**Xatolar:** `404` — kompaniya hisobga bog'lanmagan; `400` — kompaniya faol emas.

> Narx kaskadi: `branch_id` berilsa **filial narxi → kompaniya narxi → umumiy narx**. Berilmasa (2026-10-29 dan) server do'konni o'zi tanlaydi — xuddi `default_branch_id` qoidasi: **oxirgi QR biriktirilgan / tanlangan filial** (`last_branch_id`), u yo'q bo'lsa birinchi faol filial; filial umuman yo'q bo'lsa kompaniya/umumiy narx, u ham bo'lmasa istalgan filial narxi. Shuning uchun faqat filial narxlari bo'lgan kompaniyada ham katalog va sevimlilar bo'sh qolmaydi. Javobdagi `branch_id` — narx qaysi do'kon bo'yicha. Aniq do'kon tanlash uchun `branch_id` yuborish avvalgidek tavsiya etiladi.

---

### 3.2. Xodimlar ro'yxati
```
GET /api/v1/mobile/companies/{tenant_id}/employees
```
Faqat `HEAD`/`MANAGER`.

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `employees` | array | Kompaniya xodimlari |
| `employees[].account_id` | int | Xodimning global hisob ID |
| `employees[].customer_id` | int | Kompaniyadagi mijoz ID |
| `employees[].name` | string? | Ism |
| `employees[].role` | string | `HEAD`/`MANAGER`/`STAFF` |
| `employees[].status` | string | `ACTIVE` yoki `REMOVED` |

---

### 3.3. Xodim qo'shish
```
POST /api/v1/mobile/companies/{tenant_id}/employees
```
Faqat `HEAD`/`MANAGER`. Telefon bo'yicha mijoz qatori topiladi yoki ochiladi va global hisobga bog'lanadi.

**So'rov tana:**

| Kalit | Turi | Majburiy | Tavsif |
|---|---|---|---|
| `phone` | string | ✅ | Xodim telefoni |
| `name` | string | ✅ | Ism (mijoz yo'q bo'lsa shu nom bilan ochiladi) |
| `role` | string | ✅ | `HEAD` / `MANAGER` / `STAFF` |

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `ok` | bool | `true` |
| `customer_id` | int | Kompaniyadagi mijoz ID |
| `phone` | string | Normallashtirilgan telefon |

---

### 3.4. Xodimni o'chirish
```
DELETE /api/v1/mobile/companies/{tenant_id}/employees/{account_id}
```
Faqat `HEAD`/`MANAGER`. Bog'lanish `REMOVED` bo'ladi (tarix saqlanadi).

**Javob 200:** `{"ok": true}`

---

### 3.5. O'z yetkazib beruvchilarim
```
GET /api/v1/mobile/companies/{tenant_id}/suppliers
```
Faqat `HEAD`/`MANAGER`. Korporativ hisobning o'z yetkazib beruvchilari — kompaniya yetkazib beruvchilaridan alohida.

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `suppliers` | array | Faol yetkazib beruvchilar |
| `suppliers[].id` | int | ID |
| `suppliers[].name` | string | Nomi |
| `suppliers[].phone` | string? | Telefon |
| `suppliers[].inn` | string? | INN |
| `suppliers[].note` | string? | Izoh |

---

### 3.6. Yetkazib beruvchi qo'shish
```
POST /api/v1/mobile/companies/{tenant_id}/suppliers
```
Faqat `HEAD`/`MANAGER`.

**So'rov tana:**

| Kalit | Turi | Majburiy | Tavsif |
|---|---|---|---|
| `name` | string | ✅ | Nomi (1–255 belgi) |
| `phone` | string? | ❌ | Telefon (maks 30) |
| `inn` | string? | ❌ | INN (maks 50) |
| `note` | string? | ❌ | Izoh (maks 500) |

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `id` | int | Yangi yozuv ID |
| `name` | string | Nomi |

---

### 3.7. Yetkazib beruvchini o'chirish
```
DELETE /api/v1/mobile/companies/{tenant_id}/suppliers/{supplier_id}
```
Faqat `HEAD`/`MANAGER`, faqat o'z yozuvi. Yumshoq o'chirish.

**Javob 200:** `{"ok": true}`

---

## 4. Katalog va sevimlilar

### 4.1. Kompaniya katalogi
```
GET /api/v1/mobile/companies/{tenant_id}/catalog
```
Faqat hisob bog'langan kompaniyalar uchun. Narxlar server tomonda belgilanadi. `branch_id` — ixtiyoriy filial: narx kaskadi **filial → kompaniya → umumiy** (filiallar ro'yxati — 3.1a); berilmasa server do'konni o'zi tanlaydi (`last_branch_id` → birinchi faol filial) va javobda `branch_id` bilan aytadi.

**Query parametrlar:**

| Kalit | Turi | Majburiy | Tavsif |
|---|---|---|---|
| `search` | string? | ❌ | Nomi yoki SKU bo'yicha qidiruv |
| `category_id` | int? | ❌ | Kategoriya filtri |
| `limit` | int? | ❌ | Sahifadagi tovar soni (1–500, standart 100) |
| `after_id` | int? | ❌ | Sahifalash: oldingi javobdagi `last_id` — keyingi sahifa (tartib nom bo'yicha, keyset). Berilmasa — birinchi sahifa |
| `branch_id` | int? | ❌ | Filial (do'kon): narx kaskadi **filial → kompaniya → umumiy**. Berilmasa — oxirgi tanlangan do'kon (`last_branch_id`), u bo'lmasa birinchi faol filial; filial yo'q bo'lsa kompaniya/umumiy, u ham bo'lmasa istalgan filial narxi |
| `discounted` | bool? | ❌ | **Chegirmalar filtri** (2026-10-31): `1`/`true` — faqat `old_price > price` bo'lgan tovarlar, chegirma foizi bo'yicha kamayish tartibida (teng bo'lsa nom, id). `after_id`, `search`, `category_id` odatdagidek ishlaydi |

**Narx va aksiya (2026-10-31).** `price` — **sotiladigan** narx: tovarga hozir faol «Tovarga chegirma» aksiyasi
(admin panel → «Aksiyalar»; foiz, summa yoki belgilangan narx) bo'lsa — chegirmali narx, `old_price` — chegirmagacha
(oddiy) narx. Aksiya: faol, sana oralig'ida (tugash kuni ham), hafta kuni/soat oralig'ida, filiali bo'sh yoki shu
`branch_id`; qamrov — tovarlar, kategoriyalar yoki hammasi. Bir nechtasi mos kelsa — eng arzon narx. Miqdor shartli
(«kamida 3 ta»), N+M («2+1»), to'plam aksiyalari bir dona narxini o'zgartirmaydi — ular `labels` ga yorliq bo'lib
tushadi. Buyurtma (6.1) shu `price` bilan yoziladi. Kassa (POS) bilan bir xil manba — alohida «eski narx» maydoni yo'q.

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `tenant_id` | int | Kompaniya ID |
| `company_name` | string | Kompaniya nomi |
| `branch_id` | int? | Narxlar qaysi do'kon bo'yicha (so'rovdagi yoki server tanlagani); filial yo'q — `null` |
| `balance` | float? | Mijozning shu kompaniyadagi balansi (manfiy — qarz) |
| `categories` | array | Kategoriyalar |
| `categories[].id` | int | Kategoriya ID |
| `categories[].name` | string | Kategoriya nomi |
| `categories[].image_url` | string? | **Plitka rasmi** (2026-10-31) — shaffof WEBP, 300×200 ichiga sig'dirilgan (kesilmaydi), public, `?v=` versiya (4.1c). Yo'q — `null` |
| `categories[].color` | string? | Plitka foni — `#RRGGBB` yoki `#AARRGGBB` (katta harf, admin tanlaydi). Yo'q — `null` |
| `favorites` | array | Shu hisobning sevimli tovar kodlari (`external_id` lar) |
| `display` | object | **Ko'rinish sozlamasi** (2026-12-11, qo'shimcha): `{card: {...}, pdp: {...}}` — admin «Do'kon ilovasida ko'rinish» bo'limida belgilagan bayroqlar. Standart hammasi `true`; faqat Telegram mini ilova qo'llaydi, boshqa ilovalar e'tiborsiz qoldiradi (4.1f) |
| `has_more` | bool | Keyingi sahifa bormi |
| `last_id` | int? | Shu sahifaning oxirgi tovari kursori — keyingi so'rovda `after_id` |
| `products` | array | Tovarlar (narx kiritilganlari) |
| `products[].external_id` | string? | 1C kodi — buyurtmada shu yuboriladi |
| `products[].name` | string | Tovar nomi |
| `products[].unit` | string | O'lchov: `dona`, `kg`… |
| `products[].is_weighted` | bool | Vaznli tovar (miqdor kasr bo'lishi mumkin) |
| `products[].category_id` | int? | Kategoriya ID |
| `products[].category_name` | string? | Kategoriya nomi |
| `products[].price` | float | Sotiladigan narx (so'm); aksiya bo'lsa — chegirmali. Buyurtma summasi shundan |
| `products[].old_price` | float? | Chegirmagacha narx (2026-10-31); chegirma yo'q — `null`. Bor bo'lsa doim `old_price > price`. Foiz ilovada: `(1 − price / old_price) × 100` |
| `products[].labels` | string[] | Yorliqlar (2026-10-31): admin yozganlari («Yangi», «Muzlatilgan»…) + aksiya yorliqlari («2+1», «−10% (kamida 3 ta)»). Har biri ≤ 20 belgi, takrorsiz; yo'q — `[]` |
| `products[].image_url` | string? | **Tovar rasmi — karta** (2026-10-31): 400×400 kvadrat WEBP, rasm **kesilmaydi** (to'liq sig'adi, atrofi shaffof), public manzil (token shart emas), `?v=` versiya. Rasm yo'q — `null`. *(2026-10-29 dan 2026-10-31 gacha bu maydon katta rasm edi — endi `image_large_url`)* |
| `products[].image_large_url` | string? | Katta rasm (≤1200 px, WEBP) — tovar sahifasi/kattalashtirish uchun; yo'q — `null` |
| `products[].thumb_url` | string? | Thumbnail (300×300, markazdan kesilgan kvadrat, WEBP) — ro'yxat/kartalar uchun; rasm yo'q — `null` |
| `products[].images` | object[] | **Tovarning hamma rasmlari** (2026-11-18), tartibda: har biri `{id, image_url, image_large_url, thumb_url, colors[]}` (yuqoridagi uch maydon bilan bir xil o'lchamlar). `id` — rasm id (`0` — asosiy rasm, qo'shimcha rasm — `product_images.id`), `colors[]` — shu rasmga bog'langan ranglar (`products.image_colors`; bo'sh — `[]`). Bu ikkisi **qo'shimcha** (2026-12-12) — eski ilova o'qimaydi. Birinchisi — asosiy rasm (yuqoridagi `image_url` / `image_large_url` / `thumb_url` aynan shu). Bitta rasmli tovarda bitta element, rasmsizida `[]`. Tovar sahifasida varaqlanadigan galereya uchun; ro'yxat kartasida avvalgidek `image_url` yetarli |

**Bitta tovar so'ralganda** (`GET /api/v1/telegram/shop/products`, `detailed=True`) qo'shimcha: `description` (qisqa matn), `description_html` (xavfsiz HTML — p/b/i/ul/li/h2–h4/a/br), `models[]` — `{code, name, barcode, stock, colors[], image_ids[], image_url, images[], color_variants[], description, description_html, specs[]}`; har modelning suratlari va ranglari model ranglari bo'yicha filtrlanadi, `specs[]` — tovar tavsiflarining ustidan yozilgan ko'rsatishga tayyor qatorlar. `stock` — ko'rsatish uchun (ombor qoldig'i tovar darajasida).
| `products[].has_models` | bool | Tovarda modellar bor-yo'qligi (2026-12-12) — Mini App PDP'da to'liq ma'lumotni (modellar, tavsiflar) qachon so'rashini biladi. Ro'yxatda modellar to'liq yuborilmaydi (og'irlik) |
| `products[].has_description` | bool | Tovarda qisqa yoki HTML tavsif bor-yo'qligi (2026-12-12) |
| `products[].color_variants` | object[] | **Rang variantlari** (2026-12-12) — faqat **rasmi bor** ranglar, tovar ranglari tartibida: har biri `{name, hex, image_id, image_url, image_large_url, thumb_url}`. `hex` — palitradan yoki o'zi yaratilgan rangdan (`#RRGGBB`), bo'lmasa `""`. Mini App tovar sahifasida rang chiplari shundan; eski ilova o'qimaydi. Rasmi yo'q rang bu ro'yxatga **kirmaydi** |

---

### 4.1b. Tovar rasmi (rasm fayli)
```
GET /api/v1/mobile/companies/{tenant_id}/products/{product_id}/image?size=large|thumb|card&v=<versiya>
```
`size`: `large` — ≤1200 px; `thumb` — 300×300 (markazdan kesilgan); `card` — 400×400 (kesilmagan, shaffof fon; odatda
50–100 KB). Avval yuklangan rasmlarning kartasi birinchi so'rovda katta rasmdan tayyorlanib saqlanadi.
**Public — token shart emas.** `image_url` / `thumb_url` dagi manzil. Javob: `image/webp`, `Cache-Control: public,
max-age=86400`, `ETag`; `If-None-Match` mos kelsa `304`. Rasm yo'q — `404`. Rasmni admin panel (tovar kartasi → «Rasm»)
yoki `PUT /api/v1/products/{id}/image` (multipart `file`; SUPERADMIN/ADMIN/MANAGER/WAREHOUSE) yuklaydi — server EXIF
bo'yicha to'g'rilab, sifatini saqlab WEBP'ga siqadi va uch o'lcham saqlaydi. 1C hozircha rasm yubormaydi.

**Qo'shimcha rasmlar (galereya, 2026-11-18).** Bitta tovarga bir nechta rasm qo'yish mumkin (admin panel → «Tovarlar» →
rasm dialogi yoki tovar kartasi; ko'pi bilan 10 ta). Asosiy rasm yuqoridagi manzilda qoladi, qolganlari:
```
GET /api/v1/mobile/companies/{tenant_id}/products/{product_id}/images/{image_id}?size=large|thumb|card&v=<versiya>
```
**Public**, o'sha qoidalar (`image/webp`, kesh 1 kun, `ETag` / `304`, yo'q yoki olib tashlangan — `404`). Manzilni ilova
o'zi tuzmaydi — katalog javobidagi `products[].images[]` dan oladi (`image_id` va tartib o'zgarishi mumkin: admin rasmni
asosiy qilsa u asosiy manzilga ko'chadi).

---

### 4.1c. Kategoriya rasmi (plitka)
```
GET /api/v1/mobile/companies/{tenant_id}/categories/{category_id}/image?v=<versiya>
```
**Public — token shart emas.** `categories[].image_url` dagi manzil. `image/webp`, `Cache-Control: public, max-age=86400`,
`ETag`/`304`; rasm yo'q — `404`. Admin panel → «Kategoriya · Brend» → kategoriya menyusi → «Rasm yuklash» (shaffof
PNG/WebP tavsiya) va «Tahrirlash» → plitka foni (8 ta tayyor pastel rang yoki qo'lda `#RRGGBB`).

---

### 4.1d. Tavsiyalar (savat ostida)
```
GET /api/v1/mobile/companies/{tenant_id}/recommendations?branch_id=21&cart=P1,P7&limit=12
```
«Yana nimadir qo'shasizmi?» qatori. Token + kompaniyaga bog'lanish shart (katalog kabi).

| Kalit | Turi | Majburiy | Tavsif |
|---|---|---|---|
| `branch_id` | int? | ❌ | Filial; berilmasa — katalogdagi kabi sukut do'kon |
| `cart` | string? | ❌ | Savatdagi `external_id` lar, vergul bilan (≤ 100) — javobda qaytmaydi. Bo'sh savat — bermang |
| `limit` | int? | ❌ | 1–30, standart 12 |

Tartib (dublikatsiz): **birga sotib olinadi** (savatdagilar bilan bir chekda, oxirgi 90 kun, shu filial) →
**shu kategoriyadan** (chegirmalisi, keyin ommabopi oldin) → **chegirmalilar** (foiz bo'yicha) → **ommabop** (oxirgi
30 kun). Faqat shu filialda narxi bor faol tovarlar. Sotuv tarixidan hisoblangan ro'yxatlar 30 daqiqa keshlanadi;
narx/aksiya har so'rovda joriy.

**Javob 200:** `{"branch_id": 21, "display": {...}, "products": [...]}` — `products[]` katalogdagi (4.1) bilan bir xil
shakl (`price`, `old_price`, `labels`, `image_url`…); `display` ham katalogdagi kabi (4.1f).

---

### 4.1e. Bannerlar («Nima yangiliklar?»)
```
GET /api/v1/mobile/companies/{tenant_id}/banners?branch_id=21
```
Token + bog'lanish shart. Faqat hozir ko'rinadigan bannerlar: faol, rasmi bor, `starts_at ≤ hozir ≤ ends_at` (bo'sh
chegara — ochiq), filiali bo'sh (hamma filial) yoki shu `branch_id`; tartib — admin bergan `sort_order` (kichigi
oldin), keyin id. Admin panel → «Bannerlar».

```json
{
  "banners": [
    {
      "id": 5,
      "title": "Nescafe sovg'aga",
      "image_url": "https://market.mxsoft.uz/api/v1/mobile/companies/1/banners/5/image?v=1761900000",
      "link": {"type": "category", "value": "12"},
      "starts_at": "2026-11-01T00:00:00+05:00",
      "ends_at": "2026-11-30T23:59:00+05:00"
    }
  ]
}
```

| Kalit | Turi | Tavsif |
|---|---|---|
| `banners[].id` | int | Banner ID |
| `banners[].title` | string | Sarlavha |
| `banners[].image_url` | string | Rasm — 3:4, 600×800 WEBP (public, `?v=` versiya) |
| `banners[].link` | object? | `{type, value}` yoki `null`. `type`: `category` (value — kategoriya id), `product` (value — tovar `external_id`), `promotion` (value — aksiya id), `url` (value — https manzil) |
| `banners[].starts_at` / `ends_at` | string? | ISO 8601 (Toshkent, +05:00); chegara yo'q — `null` |

Rasm: `GET /api/v1/mobile/companies/{tenant_id}/banners/{id}/image?v=` — **public**, `image/webp`, kesh 1 kun, `ETag`/`304`.

---

### 4.1f. Katalog va tovar sahifasi ko'rinishi (`display`)
Admin panel: `/retail-admin/customer-bot` → **«Do'kon ilovasida ko'rinish»**. Sozlama **kompaniya** uchun umumiy
(`branch_id = 0`) yoki **har filial uchun alohida** bo'lishi mumkin; filial sozlamasi kompaniya sozlamasi ustiga
qo'yiladi. Standart — **hamma narsa ko'rinadi**: qator bo'lmasa yoki kalit yozilmagan bo'lsa `true` (eski
xatti-harakat).

```json
"display": {
  "card": {"image": true, "brand": true, "price": true, "old_price": true, "labels": true,
           "highlights": true, "unit": true},
  "pdp":  {"image": true, "gallery": true, "brand": true, "price": true, "old_price": true, "labels": true,
           "highlights": true, "specs": true, "note": true, "unit": true}
}
```

| Kalit | Qayerda | `false` bo'lsa |
|---|---|---|
| `card.image` | katalog kartasi | tovar surati ko'rinmaydi — karta matnli bo'ladi (nom, narx, savat qoladi) |
| `card.brand` | katalog kartasi | brend nomi ko'rinmaydi |
| `card.price` | katalog kartasi | joriy narx ko'rinmaydi (savat va buyurtmada narx baribir hisoblanadi) |
| `card.old_price` | katalog kartasi | eski narx va chegirma foizi ko'rinmaydi |
| `card.labels` | katalog kartasi | «Yangi», «TOP», «Aksiya» yorliqlari ko'rinmaydi |
| `card.highlights` | katalog kartasi | qisqa faktlar (kafolat/o'lcham/davlat) ko'rinmaydi |
| `card.unit` | katalog kartasi | narx yonidagi `/kg` ko'rinmaydi |
| `pdp.image` | tovar sahifasi | surat umuman ko'rinmaydi (galereya ham) |
| `pdp.gallery` | tovar sahifasi | bir nechta rasm galereyasi o'rniga faqat asosiy surat |
| `pdp.brand` | tovar sahifasi | brend nomi (yuqoridagi kichik yozuv ham kategoriyaga almashadi) |
| `pdp.price` | tovar sahifasi | joriy narx ko'rinmaydi; pastdagi tugmada summa o'rniga «Savatda · N» (savat va buyurtmada narx baribir hisoblanadi) |
| `pdp.old_price` | tovar sahifasi | eski narx va chegirma foizi ko'rinmaydi |
| `pdp.labels` | tovar sahifasi | yorliqlar ko'rinmaydi |
| `pdp.highlights` | tovar sahifasi | qisqa faktlar ko'rinmaydi |
| `pdp.specs` | tovar sahifasi | batafsil tavsiflar jadvali ko'rinmaydi (so'rov ham yuborilmaydi) |
| `pdp.note` | tovar sahifasi | pastdagi «Narx va mavjudlik…» eslatmasi ko'rinmaydi |
| `pdp.unit` | tovar sahifasi | narx yonidagi `/ kg` ko'rinmaydi |

**Funksional qismlar o'chirilmaydi:** katalogda tovar nomi, sevimlilar va savat tugmasi; tovar sahifasida nom,
sevimlilar va «Savatga qo'shish» har doim ko'rinadi. Surat va narxni ham yashirish mumkin, lekin savat, buyurtma va
narx hisobi 100% avvalgidek ishlaydi (savat va buyurtmada narx baribir ko'rsatiladi/hisoblanadi).

Maydon **qo'shimcha**: eski ilova uni o'qimaydi va hamma narsani avvalgidek ko'rsatadi. Admin paneldagi o'zgarish
darhol kuchga kiradi (mini ilova katalogni keyingi yangilashida oladi).

---

### 4.2. Sevimlilar ro'yxati
```
GET /api/v1/mobile/favorites?limit=300&before_id=&branch_id=
```
Nomi va narxi bilan (kompaniya katalogidan yechilgan). Yangisi birinchi; sahifalash `limit` (standart 300, maks 500) + `before_id` (oldingi javobdagi `last_id`).

Narx har kompaniya uchun do'kon bo'yicha (2026-10-29): so'rovdagi `branch_id` (shu kompaniyaning filiali bo'lsa) → bog'lanishdagi oxirgi tanlangan do'kon (`last_branch_id`) → birinchi faol filial → kompaniya/umumiy narx → istalgan filial narxi. Shuning uchun faqat filial narxlari bo'lgan kompaniyada ham ro'yxat bo'sh qolmaydi. Hech qayerda narxi yo'q yoki nofaol tovar ro'yxatga kirmaydi.

**Query parametrlar:** `limit`, `before_id`, `branch_id` (int?, ixtiyoriy — qaysi do'kon narxi; boshqa kompaniyalar uchun o'z sukut do'koni).

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `has_more` | bool | Keyingi sahifa bormi |
| `last_id` | int? | Kursor — keyingi so'rovda `before_id`. **Sevimli yozuvining id'si** (tovar kodi emas); hamma sevimli bitta sahifaga sig'sa eng eski yozuv id'si (masalan `1`) qaytadi — bu normal |
| `favorites` | array | Sevimli tovarlar (yangisi birinchi) |
| `favorites[].tenant_id` | int | Kompaniya ID |
| `favorites[].company_name` | string | Kompaniya nomi |
| `favorites[].product_external_id` | string | Tovar kodi |
| `favorites[].name` | string | Tovar nomi |
| `favorites[].unit` | string | O'lchov birligi |
| `favorites[].price` | float | Sotiladigan narx (aksiya bo'lsa — chegirmali, 4.1 dagi qoida) |
| `favorites[].old_price` | float? | Chegirmagacha narx (2026-10-31); chegirma yo'q — `null` |
| `favorites[].branch_id` | int? | Narx qaysi do'kondan; kompaniya/umumiy narxda `null` |
| `favorites[].image_url` | string? | Tovar rasmi — karta (400×400, kesilmagan) — 4.1b; yo'q — `null` |
| `favorites[].image_large_url` | string? | Katta rasm (≤1200 px); yo'q — `null` |
| `favorites[].thumb_url` | string? | Thumbnail (300×300); yo'q — `null` |
| `favorites[].images` | object[] | Tovarning hamma rasmlari — katalogdagi `products[].images` bilan bir xil (2026-11-18; 2026-12-12 dan har birida qo'shimcha `id`, `colors[]`); rasm yo'q — `[]` |
| `favorites[].color_variants` | object[] | Rang variantlari — katalogdagi `products[].color_variants` bilan bir xil (2026-12-12); rasmi bor rang yo'q — `[]` |
| `favorites[].has_models` / `favorites[].has_description` | bool | PDP uchun to'liq ma'lumot kerakmi (2026-12-12) — katalogdagi kabi |

---

### 4.3. Sevimlini qo'shish / o'chirish
```
POST /api/v1/mobile/favorites/toggle
```
Bor bo'lsa — o'chiradi, yo'q bo'lsa — qo'shadi.

**So'rov tana:**

| Kalit | Turi | Majburiy | Tavsif |
|---|---|---|---|
| `tenant_id` | int | ✅ | Kompaniya ID |
| `product_external_id` | string | ✅ | Tovar kodi |

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `favorite` | bool | Yangi holat: `true` — qo'shildi, `false` — o'chirildi |

**Xatolar:** `404` kompaniya bog'lanmagan.

---

## 5. Manzillar

### 5.1. Manzillar ro'yxati
```
GET /api/v1/mobile/addresses
```

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `addresses` | array | Faol manzillar (yangisi birinchi) |
| `addresses[].id` | int | ID |
| `addresses[].label` | string | Nomi: `Uy`, `Ofis`… |
| `addresses[].address` | string | To'liq manzil |

---

### 5.2. Manzil qo'shish
```
POST /api/v1/mobile/addresses
```

**So'rov tana:**

| Kalit | Turi | Majburiy | Tavsif |
|---|---|---|---|
| `label` | string? | ❌ | Nomi (maks 100); bo'sh bo'lsa manzilning 30 belgisi |
| `address` | string | ✅ | To'liq manzil (1–500) |

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `id` | int | Yangi yozuv ID |
| `label` | string | Nomi |
| `address` | string | Manzil |

---

### 5.3. Manzilni o'chirish
```
DELETE /api/v1/mobile/addresses/{address_id}
```
Faqat o'z manzili. Yumshoq o'chirish.

**Javob 200:** `{"ok": true}`

---

## 6. Buyurtmalar

### 6.1. Buyurtma yaratish
```
POST /api/v1/mobile/orders
```
Narx va nomlar **server katalogidan** olinadi — ilova yuborgan narxga ishonilmaydi.
Har qator `product_external_id` + `quantity`. Narx — katalogdagi `price` (faol aksiya bo'lsa chegirmali, 4.1); qatorda
aksiya (`old_price`, `promotion_id`, nomi) saqlanadi va xodim qabul qilganda sotuvga kassa kabi yoziladi: qator narxi —
oddiy narx, `discount`/`promo_discount` — aksiya farqi, `promotion_id`; sotuv summasi o'zgarmaydi. Yig'uvchi o'rniga
boshqa tovar qo'ysa — uning narxi ham aksiya bilan.

**So'rov tana:**

| Kalit | Turi | Majburiy | Tavsif |
|---|---|---|---|
| `tenant_id` | int | ✅ | Kompaniya ID |
| `customer_id` | int? | ❌ | Kompaniyadagi mijoz ID (odatda bo'sh — server bog'lanishdan oladi) |
| `branch_id` | int? | ❌ | Filial (do'kon): narx shu filial kaskadi bo'yicha; buyurtma shu filialga yoziladi |
| `items` | array | ✅ | Kamida 1 ta qator |
| `items[].product_external_id` | string | ✅ | Tovar kodi (katalogdagi) |
| `items[].quantity` | number | ✅ | Miqdor (> 0; vaznlida kasr) |
| `note` | string? | ❌ | Izoh (maks 500) |
| `address` | string? | ❌ | Yetkazib berish manzili (maks 500) |
| `lat` | float? | ❌ | Kenglik |
| `lng` | float? | ❌ | Uzunlik |

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `id` | int | Buyurtma ID |
| `status` | string | Doim `NEW` |
| `total_amount` | float | Jami summa (so'm) |

**Xatolar:** `400` tovar topilmadi (nom javobda), miqdor noto'g'ri, savat bo'sh.

---

### 6.2. Buyurtmalar ro'yxati
```
GET /api/v1/mobile/orders?limit=100&before_id=
```
Yangisi birinchi. Sahifalash: `limit` (standart 100, maks 500) + `before_id` (oldingi javobdagi `last_id`) — infinite scroll.

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `has_more` | bool | Keyingi (eskiroq) sahifa bormi |
| `last_id` | int? | Kursor — keyingi so'rovda `before_id` |
| `orders` | array | Buyurtmalar |
| `orders[].id` | int | Buyurtma ID |
| `orders[].tenant_id` | int | Kompaniya ID |
| `orders[].branch_id` | int? | Filial ID (buyurtma qilingan do'kon) |
| `orders[].branch_name` | string? | Filial nomi |
| `orders[].status` | string | Holat (yuqoridagi jadval) |
| `orders[].total_amount` | float | Jami summa |
| `orders[].note` | string? | Izoh |
| `orders[].created_at` | string | Yaratilgan vaqt (ISO 8601) |

---

### 6.3. Buyurtma batafsil
```
GET /api/v1/mobile/orders/{order_id}
```
Faqat o'z buyurtmasi.

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `id` | int | Buyurtma ID |
| `tenant_id` | int | Kompaniya ID |
| `branch_id` | int? | Filial ID |
| `branch_name` | string? | Filial nomi |
| `status` | string | Holat |
| `total_amount` | float | Jami summa — yig'ilgan/qabul qilingan buyurtmada **haqiqiy** (yig'ilgan) summa |
| `ordered_total` | float | Buyurtma qilingan (asl) summa |
| `picked_total` | float? | Yig'ilgan summa (yig'uvchi ishlamagan bo'lsa null) |
| `courier_name` | string? | Yetkazayotgan kuryer (Telegram bot orqali olgan xodim) |
| `delivered_at` | string? | Yetkazilgan vaqt |
| `customer_confirmed_at` | string? | Mijoz qabul qilganini tasdiqlagan vaqt |
| `picking` | object? | Yig'ish: `picker_name` (ism), `started_at`, `picked_at`, `note`, `missing_count`, `substituted_count`; yig'uvchi olmagan bo'lsa null |
| `note` | string? | Izoh |
| `address` | string? | Manzil |
| `lat` | float? | Kenglik |
| `lng` | float? | Uzunlik |
| `items` | array | Qatorlar |
| `items[].product_external_id` | string? | Tovar kodi |
| `items[].name` | string | Tovar nomi (buyurtma vaqtidagi) |
| `items[].quantity` | float | Buyurtma qilingan miqdor |
| `items[].price` | float | Birlik narxi (buyurtma vaqtidagi) |
| `items[].amount` | float | Qator summasi (buyurtma bo'yicha) |
| `items[].pick_status` | string | `PENDING` (hali belgilanmagan) · `FOUND` (to'liq topildi) · `PARTIAL` (qisman) · `MISSING` (yo'q) · `SUBSTITUTED` (o'rniga boshqa tovar) |
| `items[].picked_quantity` | float? | Yig'ilgan miqdor |
| `items[].effective_amount` | float | Hisobga kiradigan summa (yo'q — 0; o'rniga — o'rniga olingan tovar narxi × miqdor) |
| `items[].substitute` | object? | O'rniga olingan tovar: `product_external_id`, `name`, `price` |
| `items[].pick_note` | string? | Yig'uvchi izohi («Non tugagan») |

---

### 6.3a. Yetkazilgan buyurtmani qabul qilish
```
POST /api/v1/mobile/orders/{order_id}/confirm
```
Faqat `DELIVERED` holatda, faqat o'z buyurtmasi. `customer_confirmed_at` yoziladi, Telegram kuryeriga «mijoz qabul qildi»
xabari boradi; takror chaqirish — o'sha vaqt. **Javob 200:** `{"ok": true, "status": "DELIVERED", "customer_confirmed_at": "…"}`.
**Xatolar:** `400` hali yetkazilmagan.

### 6.4. Buyurtmani bekor qilish
```
POST /api/v1/mobile/orders/{order_id}/cancel
```
`NEW` yoki `PICKING` holatda (yig'uvchi hali yakunlamagan bo'lsa), faqat o'z buyurtmasi. `PICKED`/`ACCEPTED` dan keyin — do'kon orqali.

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `ok` | bool | `true` |
| `status` | string | `CANCELLED` |

**Xatolar:** `400` endi bekor qilib bo'lmaydi (qabul qilingan).

---

## 7. Kuryer (yetkazib berish)

Faqat roli `COURIER` bo'lgan hisoblar.

### 7.1. Yetkazib berishlar ro'yxati
```
GET /api/v1/mobile/deliveries?limit=100&before_id=
```
O'ziga biriktirilganlar + biriktirilmagan `COURIER` holatdagilar, yangisi birinchi. Sahifalash: `limit` (standart 100, maks 500) + `before_id`.

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `has_more` | bool | Keyingi sahifa bormi |
| `last_id` | int? | Kursor — keyingi so'rovda `before_id` |
| `deliveries` | array | Buyurtmalar |
| `deliveries[].id` | int | Buyurtma ID |
| `deliveries[].tenant_id` | int | Kompaniya ID |
| `deliveries[].status` | string | `COURIER` yoki `DELIVERED` |
| `deliveries[].address` | string? | Yetkazib berish manzili |
| `deliveries[].lat` | float? | Kenglik |
| `deliveries[].lng` | float? | Uzunlik |
| `deliveries[].total_amount` | float | Summa |

---

### 7.2. Holatni yangilash
```
PATCH /api/v1/mobile/deliveries/{order_id}/status
```
Boshqa kuryerniki — `403`. Biriktirilmagan buyurtmada `COURIER`/`DELIVERED` qo'yilsa — o'ziga biriktiriladi.

**So'rov tana:**

| Kalit | Turi | Majburiy | Tavsif |
|---|---|---|---|
| `status` | string | ✅ | `ACCEPTED` / `READY` / `COURIER` / `DELIVERED` / `CANCELLED` |

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `ok` | bool | `true` |
| `status` | string | Yangi holat |

---

### 7.3. Joylashuvni yozish
```
POST /api/v1/mobile/deliveries/{order_id}/location
```

**So'rov tana:**

| Kalit | Turi | Majburiy | Tavsif |
|---|---|---|---|
| `lat` | float | ✅ | Kenglik |
| `lng` | float | ✅ | Uzunlik |

**Javob 200:** `{"ok": true}`

---

## 8. Admin (SUPERADMIN)

Prefix: `/api/v1/mobile-admin`. Faqat `sa: true` (SUPERADMIN) tokeni.

### 8.1. Hisoblar ro'yxati
```
GET /api/v1/mobile-admin/accounts?role=COURIER
```
**Query:** `role` — `CUSTOMER`/`COURIER`/`SUPPLIER` (ixtiyoriy).

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `accounts` | array | Global hisoblar (oxirgi 200) |
| `accounts[].id` | int | Hisob ID |
| `accounts[].phone` | string | Telefon |
| `accounts[].name` | string? | Ism |
| `accounts[].role` | string | Rol |
| `accounts[].kind` | string | Turi |
| `accounts[].status` | string | `ACTIVE` / `BLOCKED` |

---

### 8.2. Hisobni tahrirlash
```
PATCH /api/v1/mobile-admin/accounts/{account_id}
```

**So'rov tana (hammasi ixtiyoriy):**

| Kalit | Turi | Tavsif |
|---|---|---|
| `role` | string? | `CUSTOMER` / `COURIER` / `SUPPLIER` |
| `kind` | string? | `INDIVIDUAL` / `CORPORATE` — global: hisob bog'langan hamma kompaniyada o'zgaradi, kassalar katalog deltasi bilan darhol oladi |
| `status` | string? | `ACTIVE` / `BLOCKED` |

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `ok` | bool | `true` |
| `role` | string | Yangi rol |
| `kind` | string | Yangi tur |
| `status` | string | Yangi holat |

---

### 8.3. Yetkazib berishlar (barchasi)
```
GET /api/v1/mobile-admin/deliveries
```
Qabul qilingan va yetkazilayotgan buyurtmalar.

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `deliveries` | array | Buyurtmalar |
| `deliveries[].id` | int | Buyurtma ID |
| `deliveries[].tenant_id` | int | Kompaniya ID |
| `deliveries[].status` | string | Holat |
| `deliveries[].courier_id` | int? | Biriktirilgan kuryer hisob ID |
| `deliveries[].address` | string? | Manzil |
| `deliveries[].lat` | float? | Kenglik |
| `deliveries[].lng` | float? | Uzunlik |

---

### 8.4. Kuryerga buyurtma biriktirish
```
POST /api/v1/mobile-admin/deliveries/{order_id}/assign
```

**So'rov tana:**

| Kalit | Turi | Majburiy | Tavsif |
|---|---|---|---|
| `courier_account_id` | int | ✅ | Kuryer hisob ID (roli `COURIER`, `ACTIVE` bo'lishi shart) |

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `ok` | bool | `true` |
| `courier_id` | int | Biriktirilgan kuryer ID |

Buyurtma holati avtomatik `COURIER` bo'ladi.

---

## 9. Xodimlar uchun buyurtma boshqaruvi (boshqa API)

Prefix: `/api/v1/orders`. Bu yerda mijoz tokeni emas, **xodim tokeni** ishlatiladi
(login orqali olingan `Authorization: Bearer`). Huquq: `SUPERADMIN`/`ADMIN`/`MANAGER`/`CASHIER`/`SALESMAN`.

### 9.1. Kompaniya buyurtmalari ro'yxati
```
GET /api/v1/orders/
```
Token egasining kompaniyasidagi buyurtmalar (oxirgi 200).

**Javob 200:** `orders[]` — `id`, `status`, `total_amount`, `note`, `address`, `sale_external_id`, `created_at`.

### 9.2. Buyurtmani qabul qilish (sotuv + qarz)
```
POST /api/v1/orders/{order_id}/accept
```
Buyurtma kompaniya bazasida **DEBT to'lovli sotuv** bo'lib yoziladi, mijoz qarzi ochiladi.
Idempotent: `MO-{order_id}` external_id.

**Javob 200:**

| Kalit | Turi | Tavsif |
|---|---|---|
| `ok` | bool | `true` |
| `order_id` | int | Buyurtma ID |
| `sale_id` | int | Yaratilgan sotuv ID |
| `sale_external_id` | string | Sotuv kodi (`MO-…`) |
| `status` | string | `ACCEPTED` |

**Xatolar:** `400` allaqachon qabul qilingan, tovar katalogda yo'q, mijoz yo'q; `404` topilmadi.

### 9.3. Buyurtmani rad etish
```
POST /api/v1/orders/{order_id}/reject
```
`NEW`, `PICKING` yoki `PICKED` holatda.

**Javob 200:** `{"ok": true, "status": "CANCELLED"}`

### 9.4. Yig'uvchi (PICKER) — buyurtmani do'konda yig'ish

Prefix: `/api/v1/orders/picking`, **xodim tokeni** (kassa ilovasi, Android). Huquq: `PICKER` (yangi rol — «Yig'uvchi»),
`CASHIER`, `SALESMAN`, `MANAGER`, `ADMIN`, `SUPERADMIN`. Yig'uvchi **o'z filiali** (`users.branch_id`) buyurtmalarini
ko'radi (filialsiz buyurtmalar ham); filialsiz xodim — kompaniyadagi hammasini. Oqim: `NEW` → **olish** (`PICKING`) →
qatorlarni skaner/qo'lda belgilash → **tayyor** (`PICKED`) → kassir `POST /api/v1/orders/{id}/accept` (sotuv + qarz
**yig'ilgan** miqdor va o'rniga olingan tovarlar bilan; yo'q tovar sotuvga kirmaydi). Har o'zgarishda jonli kanalga
`customer_order` hodisasi (docs/REALTIME.md) — ilova navbatni qayta so'raydi.

| Metod va yo'l | Nima | Javob / xato |
|---|---|---|
| `GET /api/v1/orders/picking?status=ACTIVE&limit=&before_id=` | Navbat (FIFO): `ACTIVE` — yangi + mening yig'ayotganlarim (menejerga hammaning), `NEW`, `PICKING`, `PICKED` (mening), `ALL` | `orders[]` (qatorlar bilan, `customer` {phone, name}, `picker_name`, `picked_total`, `pending_count`), `summary` {`new`, `picking_mine`, `picked_today_mine`}, `has_more`, `last_id` |
| `GET /api/v1/orders/picking/{id}` | Tafsilot: qatorlar + tovar ma'lumoti (`barcodes[]`, `image_url`/`thumb_url`, joriy `price`, `product_id`) | 404 — boshqa filial / yo'q |
| `POST /api/v1/orders/picking/{id}/claim` | Olish: `NEW` → `PICKING` (atomar, bitta yig'uvchi) | 409 — boshqa yig'uvchi olgan; o'zi qayta chaqirsa — o'sha holat |
| `POST /api/v1/orders/picking/{id}/release` | Navbatga qaytarish: `PICKING` → `NEW`, qator belgilari tozalanadi | 403 — boshqa yig'uvchiniki (menejer bo'shata oladi) |
| `POST /api/v1/orders/picking/{id}/scan` `{barcode, quantity=1}` | Skaner: kod → qator → yig'ilgan +quantity (buyurtmadan oshmaydi; to'lsa `FOUND`, aks holda `PARTIAL`) | `item`, `product`, `line_complete`, `picked_total`, `pending_count`; 404 kod yo'q; 404 `{"code": "ITEM_NOT_IN_ORDER", "product": {…}}` — tovar buyurtmada yo'q (o'rniga qo'shish uchun); 400 — allaqachon to'liq |
| `PATCH /api/v1/orders/picking/{id}/items/{item_id}` `{status, picked_quantity?, substitute_external_id?, note?}` | Qo'lda: `FOUND` (miqdor bo'sh — buyurtmadagi), `PARTIAL` (0 < q < buyurtma), `MISSING`, `SUBSTITUTED` (o'rniga tovar kodi — narx **katalogdan**), `PENDING` (bekor) | `item`, `picked_total`, `pending_count`; 400 — miqdor buyurtmadan ko'p / kod yo'q |
| `GET /api/v1/orders/picking/products/search?q=&branch_id=` | O'rniga tovar qidiruvi (nom yoki shtrix-kod; faqat narxi bor faol tovarlar) | `products[]` {external_id, name, price, thumb_url} |
| `POST /api/v1/orders/picking/{id}/complete` `{note?}` | Tayyor: `PICKED`, `total_amount` = yig'ilgan jami | 400 `{"code": "ITEMS_PENDING", "items": [...]}` — belgilanmagan qatorlar; 400 — hamma qator `MISSING` (buyurtmani rad eting) |

Admin panel («Mobil buyurtmalar»): yig'uvchi va yig'ilgan summa ustuni, buyurtma tafsiloti (qatorlar: topildi / yo'q / o'rniga),
«Bo'shatish» (yig'uvchini navbatga qaytarish), qabul `NEW` va `PICKED` da, rad `NEW`/`PICKING`/`PICKED` da.


### 9.5. Kassa «Buyurtmalar» sahifasi (2026-10-31)

Kassa ilovasida kassir (`CASHIER`/`SALESMAN`, shuningdek `MANAGER`/`ADMIN`/`SUPERADMIN`) mijoz ilovasidan kelgan
buyurtmalarni ko'radi va yuritadi. Xodim tokeni; **kassir filiali** buyurtmalari (filialsiz buyurtmalar ham),
filialsiz xodim — kompaniyadagi hammasi. Har o'zgarishda `customer_order` jonli hodisasi (`action`: `accepted`,
`cancelled`, `ready`, `courier`, `delivered`, …) — kassa ro'yxatni qayta so'raydi. Mavjud 9.1–9.4 o'zgarmagan.

| Metod va yo'l | Nima | Javob / xato |
|---|---|---|
| `GET /api/v1/orders/desk?group=NEW&limit=100&before_id=` | Guruh: `NEW` (yangi + yig'ilmoqda + yig'ildi — qabul kutilmoqda), `ACCEPTED` (qabul qilingan), `READY` (tayyor + kuryerda), `DONE` (yetkazildi + bekor), `ALL`. Ish guruhlari eskisi birinchi; `DONE`/`ALL` yangisi birinchi (`before_id` bilan sahifalash) | `orders[]` — 9.4 dagi buyurtma ko'rinishi (qatorlarsiz, `items_count`, `customer` {phone, name}, `picker_name`, `picked_total`) + `sale_external_id`, `courier_name`, `delivered_at`, `customer_confirmed_at`, `updated_at`, `lat`, `lng`; `summary` {`waiting` (yangi + yig'ilgan — qabul kutayotgan, nishon uchun), `new`, `picking`, `picked`, `accepted`, `ready`, `courier`, `done_today`, `groups` {NEW, ACCEPTED, READY, DONE}}; `has_more`, `last_id`. 400 — noma'lum guruh, 403 — rol |
| `GET /api/v1/orders/desk/{id}` | Tafsilot: yuqoridagi + `items[]` (yig'ish natijasi, tovar rasmi `image_url`/`thumb_url`, shtrix-kodlar) + `delivery_report.photos[]` (kuryer fotohisoboti; ro'yxatda faqat `delivery_report {status, count, reported_at}`) | 404 — boshqa filial / yo'q |
| `POST /api/v1/orders/{id}/accept` | Qabul (9.2) — sotuv + qarz, yig'ilgan bo'lsa yig'ilgan miqdor bilan | 9.2 |
| `POST /api/v1/orders/{id}/reject` | Rad etish (9.3) — `NEW`/`PICKING`/`PICKED` | 9.3 |
| `POST /api/v1/orders/{id}/status` `{"status": "READY"}` | «Tayyor»: faqat `ACCEPTED` dan. Telegram kuryer boti yoqilgan bo'lsa filial kuryerlariga taklif ketadi (docs/TELEGRAM_COURIER.md) | buyurtma (ro'yxat ko'rinishida); 400 — «Avval buyurtmani qabul qiling» / boshqa holat |
| `POST /api/v1/orders/{id}/status` `{"status": "DELIVERED"}` | «Mijoz olib ketdi»: faqat `READY` dan, `delivered_at` yoziladi. Kuryerdagi (`COURIER`) buyurtmani kuryer yakunlaydi | 400 — «Buyurtma kuryerda — uni kuryer yakunlaydi» / tayyor emas |
| `GET /api/v1/orders/delivery-reports?status=ALL&date_from=&date_to=&branch_id=&courier_user_id=&limit=30&before_id=` | **Yetkazish fotohisobotlari** (2026-11-06): Telegram kuryeri yetkazgan buyurtmalar, yangisi birinchi. `status`: `ALL` \| `DONE` (rasm bor) \| `PENDING` (kutilmoqda) \| `NONE` (so'ralmagan); sana — `delivered_at` bo'yicha. Har buyurtmada `delivery_report {status, count, reported_at, photos[{id, url, thumb_url, caption, width, height, courier_name, created_at}]}`; `summary {delivered, with_report, pending, photos}`. Ko'radi: ADMIN, MANAGER, CEO, SUPERVISOR, WAREHOUSE, FINANCIST, CASHIER, SALESMAN, SUPERADMIN — o'z kompaniyasi; filialli xodim — o'z filiali (va filialsiz) | 403 — boshqa rol; 400 — sana/holat noto'g'ri |
| `GET /api/v1/orders/delivery-photos/{id}?size=large\|thumb` | Fotohisobot rasmi (WEBP; `large` ≤ 1600 px, `thumb` ≤ 480 px) — shu token bilan (`photos[].url` / `thumb_url`) | 404 — boshqa kompaniya / filial yoki rasm yo'q; 403 |

Takror chaqirish (holat allaqachon shu) — xatosiz o'sha buyurtma. Admin panelda holat o'zgartirilganda ham endi jonli
hodisa ketadi (kassa sahifasi o'zi yangilanadi).

---

## 10. Ilova uchun ish oqimi (xulosa)

1. **Kirish:** `request-code` → `verify` → `access_token`ni saqlang.
2. **Bosh sahifa:** `GET /mobile/me` (hisob + kompaniyalar), `GET /mobile/balance` (qarz + bonus) va kashbek — `GET /mobile/cashback?tenant_id=…`.
3. **Filial:** `GET /mobile/companies/{id}/branches` → do'kon tanlang (`default_branch_id` — sukut).
4. **Katalog:** `GET /mobile/companies/{id}/catalog?branch_id=…` (narx: filial → kompaniya → umumiy).
5. **Buyurtma:** savatdagi `external_id` + miqdorlar + `branch_id` bilan `POST /mobile/orders`.
5. **Kuzatish:** `GET /mobile/orders` / `GET /mobile/orders/{id}` — `PICKING` (yig'ilmoqda) → `PICKED` (yig'ildi: qatorlarda topildi / yo'q / o'rniga, `total_amount` yangilanadi) → `ACCEPTED` …
6. **Kuryer rejimi** (roli `COURIER`): `GET /mobile/deliveries` → `PATCH …/status` → `POST …/location`.
7. **Korporativ** (`HEAD`/`MANAGER`): xodimlar (`/companies/{id}/employees`) va yetkazib beruvchilar (`/companies/{id}/suppliers`).
8. **Qulayliklar:** sevimlilar (`/favorites`), manzillar (`/addresses`).
9. **Kassada biriktirish:** `GET /mobile/qr` (mijoz) → kassa skanerlaydi → `POST /api/v1/customers/attach-by-qr`.

### 10.1. Alohida ilova (bitta kompaniya) — 2026-11-19

Shu ilovaning bitta kompaniyaga qotirilgan nusxasi (o'z nomi, ikonkasi va rangi bilan do'konlarda alohida turadi).
Yuqoridagi hamma yo'l **o'zgarmagan**; ikki yo'l qo'shiladi va ilova ichiga faqat kalit (`APP_CODE`) yoziladi:

| Yo'l | Nima |
|---|---|
| `GET /api/v1/mobile/app/{kalit}` | **Ochiq.** Ilova sozlamasi: `tenant_id`, `company_name`, `title`, `business_type`, `logo_url`, `color`, `signup`, `signup_confirm`, `signup_confirm_branches`, `android_url`, `ios_url`. `404 APP_NOT_FOUND` — kalit noto'g'ri yoki ilova o'chirilgan |
| `POST /api/v1/mobile/app/{kalit}/join` | Token bilan. Kirgan hisobni shu kompaniyaga qo'shadi (`status`: `EXISTING` / `LINKED` / `CREATED`), javobda `company` (3.1 shakli), `account`, `app`. Tana ixtiyoriy: `name`, `branch_id`, `platform`, `app_version`. Xatolar: `403 SIGNUP_CLOSED`, `403 ACCOUNT_BLOCKED`, `503 SIGNUP_UNAVAILABLE`, `403 CONFIRM_REQUIRED` |

**Do'konda tasdiqlash (2026-11-20).** Kompaniya yoqgan bo'lsa yangi odam `join` da darhol mijoz bo'lmaydi —
`403 CONFIRM_REQUIRED` (`error.details`: `company_name`, `qr_path`, `qr_ttl`, `retry_after`). Ilova `GET /mobile/qr` (9-bo'lim,
kompaniyaga bog'lanmagan hisobda ham ishlaydi) dagi QR ni ko'rsatadi; kassir uni kassada skanerlaydi (11.1 — o'zgarmagan),
shundan keyin `join` `200` qaytaradi. Standart holatda o'chiq — yoqilmagan kompaniyada hech narsa o'zgarmaydi.

Oqim: sozlama → `request-code` → `verify` → `join` (har ochilishda) → qolgani `tenant_id` bilan (4–8-bo'limlar).
Kompaniya kalitni admin panelda yoqadi (**Xizmatlar → Alohida mobil ilova**); yoqilmaguncha bu yo'llar yopiq.
To'liq qo'llanma — `docs/CUSTOMER_APP.md`.


## 11. Kassa uchun: QR bilan mijoz biriktirish (kassir tokeni)

Prefix: `/api/v1/customers`. Bu yerda **kassir tokeni** ishlatiladi (mijoz tokeni emas).
Huquq: `SUPERADMIN`/`ADMIN`/`MANAGER`/`CASHIER`/`SALESMAN`.

### 11.1. QR orqali mijozni kompaniyaga biriktirish
```
POST /api/v1/customers/attach-by-qr
Authorization: Bearer <kassir tokeni>
```
Mijoz mobil ilovasidagi QR payload'ini oladi (`GET /mobile/qr`) — imzoni tekshirib,
global hisobni kassirning kompaniyasiga bog'laydi. Idempotent: mijoz kompaniyada
bor bo'lsa o'shani qaytaradi, yo'q bo'lsa ochadi. Korporativ hisoblar ham shu
yo'l bilan bog'lanadi.

**Mijozni topish tartibi (2026-10-31):** (1) shu hisobning kompaniyadagi faol bog'lanishi;
(2) telefon bo'yicha (`+998…` yoki `998…`; bir nechta bo'lsa — eng eskisi, xato bermaydi);
(3) topilmasa — yangi mijoz. Kompaniyada 1C sozlangan bo'lsa yangi mijoz oddiy
`POST /customers/` kabi **avval 1C da ochiladi** va 1C kodi (`external_id`) bilan yoziladi;
1C rad etsa mijoz yaratilmaydi (`400`/`502`, matni 1C dan).

**Natija sarlavhada:** `X-Attach-Result: EXISTING | LINKED | CREATED` — allaqachon
bog'langan / kompaniyada bor edi, endi bog'landi / yangi mijoz. Javob tanasi o'zgarmagan.

**Kassa (Flutter, 2026-10-31):** HID skaner, kamera yoki klaviatura bilan o'qilgan kod mijoz
QR'i ko'rinishida bo'lsa (`eyJ….….…` — itsdangerous imzosi) u tovar qidiruviga emas, shu
endpointga ketadi; mijoz mahalliy ro'yxatga qo'shiladi va joriy sotuvga tanlanadi, ochiq
to'lov oynasi ham shu mijozga o'tadi. Mijoz tanlash oynalarida va «Mijozlar» sahifasida
«QR orqali biriktirish» tugmasi bor. Faqat onlayn (QR 60 soniya amal qiladi).

> **Filial eslab qolinadi:** kassirning filiali (`token.branch_id`) bog'lanishga
> `last_branch_id` sifatida yoziladi. Mobil ilova `GET /mobile/companies/{id}/branches`
> javobidagi `last_branch_id`/`default_branch_id`ni sukut do'kon sifatida tanlaydi —
> ya'ni oxirgi skanerlangan kassa filiali ilovada tanlangan turadi.

**So'rov tana:**

| Kalit | Turi | Majburiy | Tavsif |
|---|---|---|---|
| `qr_payload` | string | ✅ | Mobil ilovadagi QR payload (10–500 belgi) |

**Javob 200 — mijoz (`CustomerResponse`):**

| Kalit | Turi | Tavsif |
|---|---|---|
| `id` | int | Kompaniyadagi mijoz ID |
| `name` | string | Mijoz nomi |
| `phone_number` | string? | Telefon |
| `card_number` | string? | Karta |
| `external_id` | string? | 1C kontragent kodi |
| `balance` | float | Balans (manfiy — qarz) |

**Xatolar:**
- `400` — QR eskirgan (60 soniyadan oshgan) yoki noto'g'ri imzo;
- `403` — yozish huquqi yo'q;
- `404` — hisob topilmadi yoki bloklangan;
- `400`/`502` — yangi mijozni 1C rad etdi (faqat 1C sozlangan kompaniyada).
