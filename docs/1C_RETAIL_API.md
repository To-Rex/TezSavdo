# TezSavdo Retail ↔ 1C integratsiya API

Oziq-ovqat retail tizimi uchun 1C:Enterprise dasturchisiga mo'ljallangan to'liq spetsifikatsiya. Barcha so'rov tanalari **test uchun to'liq** — nusxalab to'g'ridan-to'g'ri yuborsa bo'ladi.

Integratsiya ikki yo'nalishli:

| Yo'nalish | Tashabbuskor | Nima uzatiladi |
|---|---|---|
| **A. 1C → TezSavdo** | 1C | Katalog: tovar, narx, qoldiq, ombor, mijoz, aksiya |
| **B. TezSavdo → 1C** | TezSavdo (worker) | Operatsiyalar: sotuv, qaytarish |

POS qurilmalari 1C bilan **hech qachon** to'g'ridan-to'g'ri bog'lanmaydi.

```
1C  ⇄  TezSavdo API (FastAPI)  ⇄  PostgreSQL + Redis  ⇄  POS (lokal baza, offline)
```

> **Kafolat:** 1C o'chiq yoki servis tayyor bo'lmasa ham savdo to'xtamaydi — operatsiyalar `sync_queue` da `PENDING` holatida kutadi va 1C ulangach avtomatik yetkaziladi. Hech narsa yo'qolmaydi.

---

## 0. Umumiy qoidalar

### 0.1 Ulanish

| Narsa | Qiymat |
|---|---|
| Bazaviy URL (A) | `https://{server}/api/v1` |
| 1C servisi URL (B) | 1C dasturchisi beradi → `.env` dagi `ONEC_SYNC_URL` |
| Format | JSON, `Content-Type: application/json; charset=utf-8` |
| Kodlash | UTF-8 |
| Timeout (B) | Worker 1C javobini **30 soniya** kutadi |
| Retry (B) | Har `ONEC_SYNC_INTERVAL` (default 15 s) da qayta urinish, jami **10 marta**; keyin `FAILED` — admin qo'lda qayta yuboradi (6-bo'lim) |

### 0.1a Sinov rejimi (dry-run) va sinov kaliti

`POST / PATCH / DELETE /api/v1/sync/from-1c` so'rovini **hech narsa saqlamasdan** tekshirish mumkin: so'rov to'liq
bajariladi (tovar, ombor, hujjat shu kompaniyaning haqiqiy ma'lumotidan qidiriladi), javob odatdagidek qaytadi
(`created`, `updated`, `errors[]`, `problems[]`), lekin tranzaksiya qaytariladi. Javobda `"dry_run": true`.

| Qanday yoqiladi | |
|---|---|
| manzilda | `?dry_run=1` |
| sarlavhada | `X-Dry-Run: 1` |
| tanada | `"dry_run": true` |
| sinov kaliti | `mx1c_test_…` (admin panel → «API kalitlar» → «Sinov kaliti») — doim sinov rejimi; boshqa yozuvchi so'rovlar `403` |

Belgi berilmasa hech narsa o'zgarmagan — so'rov avvalgidek saqlanadi. Sinov rejimida ishlaydigan turlar: `CATEGORY`,
`BRAND`, `WAREHOUSE`, `PRODUCT`, `PRICE`, `SHELF_LIFE`, `STOCK`, `STOCK_TRANSFER`, `WRITE_OFF`, `SUPPLIER_RETURN`, `SUPPLIER_PAYMENT`,
`INVENTORY_AUDIT`, `PROMOTION`, `CASHBOX`. Qolganlari (`CUSTOMER`, `BRANCH`, `SALE`, `SALE_CANCEL`, `SALE_DELETE`, `RETURN_CANCEL`,
`SALE_UPDATE`, `NO_BARCODE`) sinov rejimida `400` bilan rad etiladi — ularning ta'sirini qaytarib bo'lmaydi.
Yangi boshlovchilar uchun — `1C_QUICKSTART.md`; xatolar — `API_ERRORS.md`; o'zgarishlar — `API_CHANGELOG.md`.

### 0.2 Ma'lumot tiplari

| Tip | Format | Misol |
|---|---|---|
| `id` | butun son — TezSavdo ichki kodi | `1250` |
| `external_id` | string, max 100 belgi — **1C dagi kod/GUID**. Katalogda 1C beradi, operatsiyalarda POS beradi | `"1C-P-100"`, `"SALE-7821"` |
| `money` | TezSavdo javob/payloadlarida **string** (`"30000.00"`); A yo'nalishda qabulda son ham, string ham bo'ladi. So'mda. **Satr har qanday yozuvda qabul qilinadi:** `"600 000"`, `"600,000"`, `"600.000"`, `"1.600.000"` — hammasi 600 000 / 1 600 000; `"600 000,50"` yoki `"600,000.50"` — 600000.50 (ikkala ajratuvchi bo'lsa oxirgisi kasr); `"600,50"` / `"600.5"` — kasr. `"600000 so'm"` ham o'qiladi. Bo'sh satr `""` — berilmagan deb olinadi (o'zgarmaydi). Tushunarsiz yozuv — element `errors[]` ga | `"15000.00"`, `15000`, `"600 000"` |
| `qty` | 3 kasrgacha (tarozili tovar uchun). Satrda bo'shliq/NBSP e'tiborsiz; `,` ham kasr sifatida o'qiladi (`"2,500"` = 2.5); `money` dan farqli, bitta ajratuvchidan keyingi 3 raqam **kasr** (`"2.000"` = 2) | `"2.000"`, `0.454`, `"1 250"` |
| `datetime` | `YYYY-MM-DDTHH:MM:SS`, server (Toshkent) vaqti | `"2026-08-25T14:52:10"` |
| `bool` | `true` / `false` | |
| bo'sh qiymat | `null`; bo'sh ro'yxat — `[]` | |

### 0.3 Idempotentlik — eng muhim qoida

Har ikkala yo'nalish ham `external_id` ga tayanadi:

- **A:** TezSavdo yozuvni `external_id` bo'yicha qidiradi — bor bo'lsa **yangilaydi**, yo'q bo'lsa yaratadi. 1C bir xil to'plamni istalgancha qayta yuborishi xavfsiz.
- **B:** 1C ham xuddi shunday qilishi **shart**: bitta `external_id` (masalan `SALE-7821`) ikkinchi marta kelsa — yangi hujjat **yaratilmasin**, mavjud hujjat va uning `document_id` si qaytarilsin. Tarmoq uzilib qayta yuborilganda dublikat bo'lmasligi shunga bog'liq (TZ 16-bo'lim).

### 0.4 Xato formati (A yo'nalishda)

Har qanday xato bitta ko'rinishda keladi — **nima bo'lgani o'zbekcha**, mashina uchun kod, va serverda log bilan bog'laydigan `request_id`:

```json
{
  "detail": "Kassalar topilmadi: [999]. cashbox_id (sotuvda yoki to'lovda) mavjud kassaga ishora qilishi kerak.",
  "message": "Kassalar topilmadi: [999]. cashbox_id (sotuvda yoki to'lovda) mavjud kassaga ishora qilishi kerak.",
  "error": {
    "status": 400,
    "code": "CASHBOX_NOT_FOUND",
    "message": "Kassalar topilmadi: [999]. ...",
    "detail": "Cashboxes not found: [999]",
    "path": "/api/v1/sales/", "method": "POST",
    "request_id": "3f9c1a7b2d4e", "time": "2026-09-08T18:30:00"
  }
}
```

| Kalit | Izoh |
|---|---|
| `detail` / `message` | o'zbekcha izoh — foydalanuvchiga ko'rsatsa bo'ladi |
| `error.code` | barqaror kod: `NOT_AUTHENTICATED`, `FORBIDDEN`, `NOT_FOUND`, `VALIDATION`, `ALREADY_EXISTS`, `CASHBOX_BRANCH_MISMATCH`, `CASHBOX_NOT_FOUND`, `PRODUCT_NOT_FOUND`, `TOTAL_MISMATCH`, `DUPLICATE`, `UNKNOWN_ENTITY_TYPE`, `DOCUMENT_REJECTED`, `INTEGRITY_ERROR`, `INTERNAL_ERROR` … |
| `error.detail` | asl (inglizcha/texnik) matn — eski integratsiyalar shu matnga qarasa bo'ladi |
| `error.request_id` | server logidagi shu so'rov; javob sarlavhasida ham `X-Request-ID` |

| HTTP | Qachon |
|---|---|
| `401` | Token yo'q / eskirgan / noto'g'ri |
| `403` | Rol yetarli emas (`from-1c` uchun ADMIN kerak) |
| `400` | Noma'lum `entity_type`, noto'g'ri qiymat, so'rov tanasi sxemaga mos emas, biznes qoida buzilgan |
| `404` | Yozuv yoki manzil topilmadi |
| `409` | Bunday yozuv allaqachon bor (noyoblik) |
| `500` | Serverda kutilmagan xato — javobda istisno turi va `request_id` |

So'rov tanasi sxemaga mos kelmasa (masalan `items` bo'sh, maydon yetishmaydi, JSON buzuq) — `400` va **har bir muammo aniq izoh bilan** qaytadi:

```json
{
  "detail": "So'rov ma'lumotlari xato — 'items': ro'yxat bo'sh yoki juda qisqa — kamida 1 ta element bo'lishi kerak",
  "message": "So'rov ma'lumotlari xato — ...",
  "errors": [
    { "field": "items", "problem": "ro'yxat bo'sh yoki juda qisqa — kamida 1 ta element bo'lishi kerak", "value": [] }
  ],
  "error": { "status": 400, "code": "VALIDATION", "fields": [ ... ], "request_id": "…" }
}
```

`errors[].field` — muammoli maydon yo'li (masalan `items.0.name`), `errors[].problem` — tushunarli izoh, `errors[].value` — serverga yetib kelgan qiymat (1C tomonda nima jo'natilganini ko'rish uchun).

Yaroqsiz **alohida elementlar** so'rovni yiqitmaydi — ular `200` javobdagi `errors[]` ga tushadi, qolganlari qabul qilinadi. `errors[]` ham o'zbekcha; yoniga asl matn va tuzilgan ko'rinish keladi:

```json
{
  "entity_type": "PRICE", "processed": 2, "created": 1, "updated": 0,
  "errors": ["narx (product 1732): '9' kodli filial sizning kompaniyangizda yo'q — BRANCH yuboring yoki kodni tekshiring"],
  "errors_raw": ["price (product 1732): branch_external_id 9 not found in this company"],
  "problems": [
    { "entity": "narx", "item": "product 1732", "code": "BRANCH_NOT_FOUND",
      "message": "narx (product 1732): '9' kodli filial ...", "raw": "price (product 1732): branch_external_id 9 not found in this company" }
  ]
}
```

`problems[].code` lar: `REQUIRED_FIELDS`, `INVALID_VALUE`, `INVALID_ITEM`, `BRANCH_NOT_FOUND`, `BRANCH_MISMATCH`, `COMPANY_MISMATCH`, `COMPANY_NOT_FOUND`, `PRODUCT_NOT_FOUND`, `WAREHOUSE_NOT_FOUND`, `DOCUMENT_NOT_FOUND`, `DOCUMENT_CONFLICT`, `INSUFFICIENT_STOCK`, `SAME_WAREHOUSE`, `BARCODE_TAKEN`, `SCALE_PLU_TAKEN`, `SCALE_PLU_RANGE`, `SCALE_PLU_NO_COMPANY`, `SALE_NOT_FOUND`, `SALE_HAS_RETURN`, `REJECTED`. `POST /api/v1/sync/pos` da ham har element uchun `error` (o'zbekcha), `error_raw`, `code`. Admin paneldagi «API loglari» va «Sinxronizatsiya jurnali» xuddi shu sabablarni ko'rsatadi.

---

## 1. Autentifikatsiya

### 1.1 A yo'nalish (1C → TezSavdo): JWT token

1C uchun alohida `ADMIN` rolli foydalanuvchi ochiladi (admin panel orqali). Login:

```
POST /api/v1/authentication/login
Content-Type: application/json
```

```json
{
  "email": "onec@mxsoft.uz",
  "password": "parol123"
}
```

Javob `200`:

```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "refresh_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."
}
```

Keyingi har so'rovda sarlavha:

```
Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...
```

Token eskirsa (`401`):

```
POST /api/v1/authentication/refresh-token
```

```json
{
  "refresh_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."
}
```

Eng sodda taktika 1C tomonda: `401` kelganda bir marta qayta login qilib so'rovni takrorlash.

Test uchun curl:

```bash
curl -s -X POST https://SERVER/api/v1/authentication/login \
  -H "Content-Type: application/json" \
  -d '{"email":"onec@mxsoft.uz","password":"parol123"}'
```

### 1.1a A yo'nalish: API kalit bilan (tavsiya etiladi)

Login/parol o'rniga admin panelda (**API kalitlar** bo'limi) kompaniya uchun kalit yaratiladi — `mx1c_…` bilan boshlanadi, bitta kompaniyaga bog'langan, ADMIN huquqida ishlaydi (bu bo'limdagi hamma yuklash va o'qish so'rovlari). Bo'lim yuqoridagi menyuda tanlangan kompaniya bo'yicha ishlaydi: ro'yxatda faqat shu kompaniya kalitlari, yangi kalit ham shu kompaniyaga yaratiladi (SUPERADMIN kompaniya tanlamagan global rejimda — hamma kalitlar va formada kompaniya tanlash). Kalit parol kabi maxfiy; admin panelda bloklansa yoki muddati tugasa darhol ishlamaydi.

**Eng sodda usul — kalitning o'zi har so'rovda sarlavhada** (login yo'q, token muddati yo'q):

```
Authorization: Bearer mx1c_440878923de2c2d28dbc2f242e93c13587187xxx
```

(`X-API-KEY: mx1c_…` sarlavhasi ham xuddi shunday ishlaydi.) Kalit noto'g'ri/bloklangan bo'lsa — `401 API kalit noto'g'ri, bloklangan yoki muddati o'tgan`.

**Muqobil usul — kalitni tokenga almashtirish** (1C tomonda JWT bilan ishlash qulay bo'lsa):

```
POST /api/v1/authentication/api-key-login
Content-Type: application/json
```

```json
{ "api_key": "mx1c_440878923de2c2d28dbc2f242e93c13587187xxx" }
```

Javob `200`: `{"access_token": "eyJ…", "company_id": 17, "company_name": "…"}` — keyin `Authorization: Bearer eyJ…` (30 kun; tugasa yana `api-key-login`). Ikkala usul ham bir xil huquq beradi; eski login/parol (1.1) usuli ham avvalgidek ishlaydi.

Test uchun curl:

```bash
curl -s https://SERVER/api/v1/sync/catalog?limit=1 \
  -H "Authorization: Bearer mx1c_440878923de2c2d28dbc2f242e93c13587187xxx"
```

### 1.2 B yo'nalish (TezSavdo → 1C): Basic Auth

Worker har so'rovga `.env` dagi `ONEC_SYNC_LOGIN`/`ONEC_SYNC_PASSWORD` dan Basic Auth qo'shadi. Masalan `onec_user:123` →

```
Authorization: Basic b25lY191c2VyOjEyMw==
```

1C servisi noto'g'ri parolga `401` qaytarishi kerak.

---

## 2. A yo'nalish — 1C → TezSavdo (katalog)

Bitta universal endpoint:

```
POST /api/v1/sync/from-1c
Authorization: Bearer {access_token}
Content-Type: application/json
```

> **Kompaniya/filial bog'lanishi:** **WAREHOUSE, CASHBOX, CUSTOMER, PROMOTION** yozuvlari **bearer token egasining kompaniyasiga avtomatik bog'lanadi** — `items[].company_id` yuborish shart emas (yuborilsa ham e'tiborga olinmaydi). Faqat token egasi kompaniyasiz bo'lsa (SUPERADMIN) item'dagi `company_id` ishlatiladi; u bazada mavjud bo'lmasa element `errors[]` ga tushadi (500 emas).
>
> **CATEGORY, BRAND, PRODUCT esa UMUMIY spravochnik** — butun tizim uchun yagona oziq-ovqat katalogi, hech qaysi kompaniyaga bog'lanmaydi. Kompaniya katalogdagi tovarni "oladi" faqat unga **o'z narxini kiritganda** (PRICE, 2.5) — shundagina tovar o'sha kompaniya POS/katalogida ko'rinadi; narxlar esa qat'iy kompaniya/filial kesimida, boshqalarga ko'rinmaydi.
>
> **WAREHOUSE, CASHBOX va PRICE** da `branch_id` berilmasa token egasining filiali avtomatik olinadi (PRICE'da kompaniya darajasidagi narx uchun `"branch_id": 0` yuboriladi — 2.5 ga qarang). Har qanday joyda berilgan `branch_id` tekshiriladi: mavjud bo'lishi va token egasining kompaniyasiga tegishli bo'lishi shart — aks holda element `errors[]` ga tushadi. **PROMOTION** da `branch_id` yubormaslik = umumiy aksiya (avtomatik olinmaydi).

Javob formati (hamma turlar uchun bir xil), `200`:

```json
{
  "entity_type": "PRODUCT",
  "processed": 2,
  "created": 1,
  "updated": 1,
  "errors": []
}
```

`created + updated + errors soni = processed`. `errors` bo'sh bo'lmasa — o'sha elementlarni tuzatib qayta yuboriladi (qolganlari allaqachon qabul qilingan, qayta yuborish ham xavfsiz).

Quyida har bir `entity_type` uchun **test uchun to'liq tana**.

### 2.1 CATEGORY — kategoriya

```json
{
  "entity_type": "CATEGORY",
  "items": [
    {
      "external_id": "1C-CAT-05",
      "name": "Ichimliklar",
      "code": "01.02"
    },
    {
      "external_id": "1C-CAT-06",
      "name": "Non mahsulotlari"
    }
  ]
}
```

| Kalit | Tip | Majburiy | Izoh |
|---|---|---|---|
| `external_id` | string | **ha** | 1C dagi kategoriya kodi/GUID — upsert kaliti |
| `name` | string | **ha** | kategoriya nomi (POS da tovarlarni guruhlash uchun) |
| `code` | string | yo'q | kategoriya kodi (ichki/klassifikator kodi, ≤ 50 belgi) — `external_id` dan alohida; yuborilsa yoziladi (`""` — tozalanadi), yuborilmasa tegilmaydi. Hozircha faqat saqlanadi va panelda ko'rinadi |

Kategoriya **umumiy spravochnik** — kompaniyaga bog'lanmaydi, `company_id` yuborilmaydi.

### 2.2 BRAND — brend

```json
{
  "entity_type": "BRAND",
  "items": [
    {
      "external_id": "1C-BR-01",
      "name": "Coca-Cola Company"
    },
    {
      "external_id": "1C-BR-02",
      "name": "Nestle"
    }
  ]
}
```

| Kalit | Tip | Majburiy | Izoh |
|---|---|---|---|
| `external_id` | string | **ha** | 1C dagi brend kodi/GUID — upsert kaliti |
| `name` | string | **ha** | brend nomi |

Brend **umumiy spravochnik** — kompaniyaga bog'lanmaydi, `company_id` yuborilmaydi.

### 2.3 WAREHOUSE — ombor

```json
{
  "entity_type": "WAREHOUSE",
  "items": [
    {
      "external_id": "1C-WH-01",
      "name": "Markaziy ombor",
      "branch_id": 1
    },
    {
      "external_id": "1C-WH-02",
      "name": "Chilonzor filiali ombori",
      "branch_id": 2
    }
  ]
}
```

| Kalit | Tip | Majburiy | Izoh |
|---|---|---|---|
| `external_id` | string | **ha** | 1C dagi ombor kodi/GUID — upsert kaliti. Sotuv 1C ga qaytganda `warehouse_external_id` sifatida shu qaytadi |
| `name` | string | **ha** | ombor nomi |
| `branch_id` | id | yo'q | TezSavdo filial kodi (`GET /api/v1/branches/`). Berilmasa token egasining filiali avtomatik olinadi; berilsa mavjudligi va o'z kompaniyangizga tegishliligi tekshiriladi |
| `company_id` | id | yo'q | faqat SUPERADMIN token uchun; oddiy tokenlarda avtomatik |
| `branch_external_id` | string | yo'q | omborning filiali — **1C kodi** bilan (o'qishdagi `branch-data/{kod}` kabi); `branch_id` (ichki raqam) o'rniga yoki u bilan birga. Berilmasa — token filiali |
| `is_main` | bool | yo'q | `true` — **filialning asosiy ombori**: kassa dasturi sukut bo'yicha shu omborni tanlaydi (foydalanuvchiga admin panelda biriktirilgan «asosiy» ombor bo'lmasa). Filialda bittagina — `true` qilinsa o'sha filialdagi boshqalari `false` bo'ladi; `false` — asosiylikni olib tashlash; berilmasa o'zgarmaydi. Admin panelda «Omborlar → Asosiy qilish» / «Asosiydan chiqarish», API'da `PUT /api/v1/warehouses/{id} {"is_main": true|false}` |

### 2.4 PRODUCT — tovar

```json
{
  "entity_type": "PRODUCT",
  "items": [
    {
      "external_id": "1C-P-100",
      "name": "Coca-Cola 1.5L",
      "barcodes": [
        "5449000000996",
        "5449000000997"
      ],
      "sku": "CC-15",
      "unit": "dona",
      "mxik_code": "02202001002000000",
      "gtin": "05449000000996",
      "vat_rate": 12,
      "is_marked": false,
      "is_weighted": false,
      "is_active": true,
      "allow_negative": false,
      "category_external_id": "1C-CAT-05",
      "brand_external_id": "1C-BR-01"
    },
    {
      "external_id": "1C-P-200",
      "name": "Go'sht (mol, kg)",
      "barcodes": [
        "2000000000015"
      ],
      "sku": "GM-01",
      "unit": "kg",
      "mxik_code": "01602001001000000",
      "gtin": null,
      "vat_rate": 12,
      "is_marked": false,
      "is_weighted": true,
      "scale_plu": 583,
      "is_active": true,
      "category_external_id": "1C-CAT-06",
      "brand_external_id": null
    }
  ]
}
```

| Kalit | Tip | Majburiy | Izoh |
|---|---|---|---|
| `external_id` | string | **ha** | 1C dagi tovar kodi/GUID — upsert kaliti. Sotuvda `product_external_id` sifatida 1C ga qaytadi |
| `name` | string | **ha** | tovar nomi — POS ekrani va chekda shu ko'rinadi |
| `barcodes` | string[] | yo'q | shtrix-kodlar (bir tovarda bir nechta bo'lishi mumkin). Ro'yxat — tovar kodlarining **haqiqati**: kamida bitta kod bilan yuborilsa, tovarda aynan shu kodlar qoladi — yangilari qo'shiladi, ro'yxatda yo'qlari olib tashlanadi (qayta yuborish tahrirlaydi, ustiga qo'shmaydi; olib tashlanganlar soni javobda `detached`). Kalit yo'q yoki `[]` — mavjud kodlar tegilmaydi. Boshqa tovarga tegishli kod `errors[]` ga tushadi (o'sha tovar o'z ro'yxatisiz qayta yuborilganda kod bo'shaydi; bitta paketda kod tovardan tovarga o'tishi mumkin) |
| `sku` | string | yo'q | artikul (ichki hisob kodi) |
| `unit` | string | yo'q | o'lchov birligi: `dona` (default), `kg`, `litr`, `metr` va h.k. — POS da miqdor yonida ko'rsatiladi |
| `mxik_code` | string | yo'q | **МХИК** — O'zbekiston soliq klassifikatori kodi. Fiskal chekda majburiy bo'ladi, fiskalizatsiya ulangunga qadar ham to'ldirib yuborish tavsiya etiladi. **Kalit yo'q, `null` yoki `""` (bo'sh satr) — mavjud tovardagi kod o'zgarmaydi** (omborchi admin panelda to'ldirgani saqlanadi); haqiqiy kod kelsa — yangilanadi. `package_code` (fiskal o'ram kodi) ham shu qoidada — 2026-10-29 |
| `gtin` | string | yo'q | **GTIN** — xalqaro tovar kodi (shtrix-kod standarti). Markirovka (ASL Belgisi) da DataMatrix kod shu GTIN ga bog'lanadi |
| `vat_rate` | son | yo'q | **QQS (НДС) stavkasi foizda**: `12` = 12%. Default `0`. Fiskal chekda soliq summasini hisoblash uchun ishlatiladi |
| `cost_price` | son | yo'q | **Tannarx (kirim narxi)** so'mda — admin paneldagi sotuvlar statistikasida foyda shundan hisoblanadi. Kalit yo'q — mavjud tovarda o'zgarmaydi |
| `min_stock` | son | yo'q | **Minimal qoldiq** («tugayotgan» chegarasi, ≥ 0): qoldiq shu songa teng yoki kam bo'lsa tovar MXManager «Tugayotganlar» sahifasiga tushadi va xabar chiqadi. Kalit yo'q — mavjud tovarda o'zgarmaydi; tovarda o'z chegarasi bo'lmasa filialning umumiy chegarasi (dona / kg) amal qiladi. `docs/LOW_STOCK.md` |
| `is_marked` | bool | yo'q | `true` = **markirovkali tovar** (Asl belgisi) — kassa sotuvda har dona uchun DataMatrix kodni skanerlashni talab qiladi va fiskal chekda `label` sifatida yuboradi. Kalit **yo'q** yoki bo'sh: yangi tovar `false` bo'lib yaratiladi, **mavjud tovarda o'zgarmaydi**; belgini olib tashlash uchun aniq `false` yuboriladi |
| `is_weighted` | bool | yo'q | `true` = tarozili tovar — miqdor kasrli bo'ladi (masalan `0.454` kg). Kalit yo'q — o'zgarmaydi |
| `is_active` | bool | yo'q | `false` = tovar POS katalogidan yashiriladi (sotuvga chiqmaydi), tarixda qoladi. Kalit yo'q — o'zgarmaydi (yangi tovar `true`) |
| `allow_negative` | bool | yo'q | `true` = kassada «Qoldiqsiz sotish (minusga)» sozlamasi **o'chirilgan** bo'lsa ham shu tovar sotiladi (qoldiq 0 bo'lsa ham, miqdor qoldiq bilan cheklanmaydi) — masalan doim sotiladigan, qoldig'i kechikib keladigan tovarlar. Kalit yo'q — o'zgarmaydi (yangi tovar `false`); standart `false` — kassa avvalgidek. O'chirish uchun aniq `false` yuboriladi. Admin panelda tovar kartasida ham belgilanadi (`docs/KASSA.md`) |
| `scale_plu` | int | yo'q | **tarozi PLU sloti**, 1…65 535 — kompaniya ichida noyob (token kompaniyasiga bog'lanadi). `null` yoki `0` — bo'shatish. Band bo'lsa `errors[]` (`SCALE_PLU_TAKEN`, egasi tovarning 1C kodi bilan). Xuddi shu maydon PRICE (2.5) bilan ham yuborilishi mumkin — qoida bir xil; slot faqat tarozili tovarlarga kerak |

**Tovar tavsiflari (2026-12-10, hammasi ixtiyoriy).** Kiyim, supermarket, zargarlik va elektronika
uchun tovar kartasiga o'lcham, material, kafolat va boshqa maydonlar qo'shildi. Hammasi **ixtiyoriy**:
kalit yuborilmasa mavjud qiymat o'zgarmaydi (yangi tovarda bo'sh), kassa va MXManager javoblari
o'zgarmagan. Yaroqsiz qiymat o'sha tovar `errors[]` ga yoziladi, lekin tovarning qolgan maydonlari
yozilaveradi.

Kalitlar `specs: {...}` ichida ham, to'g'ridan-to'g'ri qator ichida ham berilishi mumkin (ikkalasi
bir xil). Admin panel: «Tovarlar» → yangi/tahrirlash → **Xususiyatlar** bo'limi; Excel importda shu
sarlavhalar bilan ustunlar bor; API da `ProductCreate`/`ProductUpdate`/javobdagi `specs` obyekti shu
kalitlardan.

| Kalit | Tip | Majburiy | Izoh |
|---|---|---|---|
| `height_mm` | son | yo'q | Bo'yi (mm) |
| `width_mm` | son | yo'q | Eni (mm) |
| `depth_mm` | son | yo'q | Chuqurligi (mm) |
| `diameter_mm` | son | yo'q | Diametri (mm) |
| `weight_g` | son | yo'q | Og'irligi (g) |
| `volume_ml` | son | yo'q | Hajmi (ml) |
| `color` | string | yo'q | Rangi |
| `color_code` | string | yo'q | Rang kodi (HEX) — #RRGGBB |
| `colors` | list | yo'q | Ranglar — bir nechta rang — vergul bilan |
| `material` | string | yo'q | Materiali |
| `metal` | string | yo'q | Metali |
| `metal_purity` | string | yo'q | Metall probasi — 585 / 750 / 925 |
| `metal_weight_g` | son | yo'q | Metall og'irligi (g) |
| `composition` | string | yo'q | Tarkibi |
| `size_grid` | string | yo'q | O'lchamlar — S/M/L yoki 36–46 |
| `has_warranty` | bool | yo'q | Kafolat bor — `true`/`false`, `1`/`0`, `"ha"`/`"yo'q"` |
| `warranty_months` | son | yo'q | Kafolat muddati (oy) |
| `service_life_months` | son | yo'q | Xizmat muddati (oy) |
| `warranty_terms` | string | yo'q | Kafolat shartlari |
| `model` | string | yo'q | Modeli |
| `manufacturer` | string | yo'q | Ishlab chiqaruvchi |
| `country_of_origin` | string | yo'q | Ishlab chiqarilgan davlat |
| `serial_required` | bool | yo'q | Seriya raqami talab qilinadi — `true`/`false`, `1`/`0`, `"ha"`/`"yo'q"` |
| `certificate` | string | yo'q | Sertifikat |
| `hs_code` | string | yo'q | HS / TNVED kodi |
| `packaging` | string | yo'q | Qadoq |
| `pieces_per_pack` | son | yo'q | Qadoqda (dona) |
| `storage_conditions` | string | yo'q | Saqlash sharti |
| `storage_life_days` | son | yo'q | Saqlash muddati (kun) |
| `gender` | string | yo'q | Jinsi |
| `age_group` | string | yo'q | Yosh guruhi |
| `season` | string | yo'q | Mavsum — yoz / qish / barcha mavsum |
| `care_instructions` | string | yo'q | Parvarish |
| `warning` | string | yo'q | Ogohlantirish |
| `attributes` | list | yo'q | Qo'shimcha maydonlar — kalit → qiymat |
| `documents` | list | yo'q | Hujjatlar — nom va havola |
| `description` | string | yo'q | Qisqa tavsif (mijoz ilovasi PDP) — 2000 belgigacha |
| `description_html` | string | yo'q | To'liq tavsif — xavfsiz HTML (p/b/i/u/s/ul/ol/li/h2–h4/a/br; boshqa teglar olib tashlanadi) |
| `models` | list | yo'q | Modellar: `[{code, name, barcode, stock, colors[], image_ids[], description, description_html, specs{}}]` — `specs` tovar tavsiflarining ustidan yoziladi; model `colors` rasmlarni filtrlaydi (2026-12-12) |

**Bayroqlarning yozilishi.** `is_marked`, `is_weighted`, `is_active`, `allow_negative` uchun `true`/`false`, `1`/`0`, `"ha"`/`"yo'q"`, `"да"`/`"нет"` qabul qilinadi (1C ba'zan matn yuboradi). Boshqa qiymat (masalan `"maybe"`) — o'sha element `errors[]` ga tushadi, paketning qolgan elementlari yoziladi.

**Tovar rasmi (2026-10-29).** 1C hozircha rasm yubormaydi; rasm admin panelda (tovar kartasi → «Rasm») yoki `PUT /api/v1/products/{id}/image` orqali yuklanadi — server EXIF bo'yicha to'g'rilab, sifatini saqlab WEBP'ga siqadi va ikki o'lcham saqlaydi (katta ≤1200 px, thumbnail 300×300). Katalog javoblarida (`GET /api/v1/products/`, `GET /api/v1/sync/catalog`, mijoz ilovasi) `image_url` / `thumb_url` — public manzil (token shart emas, `?v=` versiya), rasm yo'q — `null`. PRODUCT paketidagi boshqa kalitlar va kassa kontrakti o'zgarmagan (yangi kalitlar faqat qo'shiladi).

**Bir nechta rasm — galereya (2026-11-18).** Tovarga qo'shimcha rasmlar qo'yish mumkin (ko'pi bilan 10 ta, asosiy bilan).
Asosiy rasm — yuqoridagi `image_url` / `thumb_url`: kassa, MXManager va katalog shuni oladi, bu kontrakt o'zgarmagan.
`GET /api/v1/sync/catalog` tovar qatorida qo'shimcha ixtiyoriy `images` maydoni bor — tovarning hamma rasmlari tartibda
(`[{image_url, thumb_url}, …]`, birinchisi — asosiy, ya'ni qatorning o'z `image_url` / `thumb_url` i). U FAQAT bir nechta
rasmli tovarda keladi; bitta rasmli yoki rasmsiz tovarda `null` (javob og'irlashmaydi). Qo'shimcha rasm qo'shilsa,
olinsa yoki tartibi o'zgarsa tovar deltada qayta keladi (`updated_at`). Kassa va MXManager rasmni kattalashtirib
ko'rish oynasida shu ro'yxatni varaqlaydi; maydonni o'qimaydigan eski dastur uchun hech narsa o'zgarmaydi.
Galereya yo'llari (token bilan; yozish — SUPERADMIN / ADMIN / MANAGER / WAREHOUSE, o'qish — tovarni ko'ra oladigan har rol):

| Yo'l | Nima qiladi |
|---|---|
| `GET /api/v1/products/{id}/images` | Hamma rasmlar tartibda: `items[]` {`id` (0 — asosiy), `main`, `image_url`, `thumb_url`, `card_url`, `width`, `height`, `size_kb`, `created_at`}, `count`, `max`, `can_add`, `has_main` |
| `POST /api/v1/products/{id}/images` (multipart `file`) | Yana bitta rasm qo'shadi — mavjudlari o'zgarmaydi; tovarda rasm bo'lmasa shu rasm asosiy bo'ladi. `201`, javob — yangi holat + `added` {`id`, `main`}. Chegaradan oshsa yoki aynan shu rasm tovarda bor bo'lsa — `400` |
| `POST /api/v1/products/{id}/images/{image_id}/main` | Rasmni asosiy qiladi (birinchi o'ringa); avvalgi asosiy rasm galereyada qoladi — unga yangi `id` beriladi |
| `PUT /api/v1/products/{id}/images/order` `{"ids": [12, 0, 15]}` | Tartib; birinchi turgan rasm asosiy bo'ladi. Notanish id lar tashlanadi, aytilmaganlari oxiriga |
| `DELETE /api/v1/products/{id}/images/{image_id}` | Bitta rasmni olib tashlaydi; `0` — asosiy rasm: qo'shimcha rasm bo'lsa birinchisi asosiy bo'ladi |

`PUT /api/v1/products/{id}/image` avvalgidek faqat asosiy rasmni almashtiradi (qo'shimchalarga tegmaydi).
`DELETE /api/v1/products/{id}/image` — tovarda qo'shimcha rasm bo'lsa birinchisi asosiy bo'ladi (javobdagi `image_url`
shu rasm); qo'shimcha rasmi yo'q tovarda avvalgidek `null`. Asosiy rasm almashsa tovar deltada keladi (`updated_at`).

**Tovar yorliqlari (2026-11-17).** Tovar javoblarida (`GET /api/v1/products/`, `GET /api/v1/sync/catalog`) ixtiyoriy `labels` maydoni bor — admin panel tovar kartasida kiritilgan yorliqlar (`["Muzlatilgan", "Yangi"]`), yo'q bo'lsa `null`. 1C uni yubormaydi va o'qishi shart emas (mijoz ilovasi katalogi va MXManager etiketkasi uchun); PRODUCT paketi o'zgarmagan.

**Markirovkali tovarlar.** `is_marked: true` tovar katalogda (`GET /api/v1/sync/catalog`, `GET /api/v1/products/`) shu bayroq bilan keladi va admin panelda «markirovka» belgisi/filtri bilan ko'rinadi. Fiskal modul (E-POS) markirovkali tovar uchun kodsiz chekni rad etadi («поле маркировки не может быть пустым»), shuning uchun bunday tovarlarni 1C da belgilab yuborish shart; kassa tomonida DataMatrix skaneri shu bayroqqa tayanadi.
| `category_external_id` | string | yo'q | kategoriyaning 1C kodi — avval CATEGORY sifatida yuborilgan bo'lishi kerak (2.1), topilmasa e'tiborsiz qoldiriladi |
| `brand_external_id` | string | yo'q | brendning 1C kodi — avval BRAND sifatida yuborilgan bo'lishi kerak (2.2) |

Tovar **umumiy spravochnik** — kompaniyaga bog'lanmaydi (`company_id` yuborilmaydi). Kompaniya POS/katalogida tovar **faqat o'sha kompaniya PRICE kiritgach** ko'rinadi (2.5 dagi ko'rinish qoidasi).

**To'plam (sovg'a to'plami) — `bundle` kaliti (2026-12-04).** Bitta kod bilan sotiladigan tovarlar to'plami: PRODUCT elementiga
ixtiyoriy `bundle` obyekti qo'shiladi — `items[]` (ichidagi tovarlar: `product_external_id`, `quantity` — bitta to'plamdagi miqdor,
`mode`: `SUBTRACT` «ayir» / `ADD` «qo'sh»), `quantity` (shu omborda jami nechta to'plam, butun son) va `warehouse_external_id`.
Kalit yo'q yoki `null` — tegilmaydi; `{"items": []}` — tovar endi to'plam emas. To'plam sotuvi 1C ga bitta qator bo'lib keladi
(`is_bundle: true`, `bundle_items[]` — 3.1, 3.2; har tovar oddiy qatordagidek: `total_quantity` — miqdor, `price` — BIR DONA
narxi to'plam qoidasi bilan (qimmat to'plamda ustama ichida, arzonda do'kon narxi — farq `discount` da), `amount` — chegirmasiz
qator summasi (`total_quantity` × `price`) va `discount`: to'plam narxi ichidagi tovarlarga bo'lingani, to'langani = `amount` −
`discount`; `unit_price` — do'kondagi o'z narxi, ustamasiz — `BUNDLES.md` 5.4). Sochib yuborish — alohida tur `BUNDLE_BREAK` (`document_id`,
`product_external_id`, `quantity`, `warehouse_external_id`, `quantity_after`). Qoldiq kim tomonidan hisoblanishi (band), rad
etish sabablari, misollar — **`BUNDLES.md`**.

### 2.4a MXIK kodlarini 1C ga qaytarish — `GET /branch-data/{filial kodi}/mxik` (2026-10-30)

1C da tovarlarda МХИК bo'lmasa, omborchi admin paneldagi «MXIK» bo'limida to'ldirgan kodlarni 1C **o'zi tortib oladi**
(pull). Bu `products` dan farqli **yengil** javob: narx, kategoriya, rasm yo'q — faqat tovarni tanish uchun kalitlar va
fiskal kodlar. Boshqa hech narsa o'zgarmaydi: PRODUCT paketi, `products`, `sync/catalog` avvalgidek.

```
GET /api/v1/branch-data/{filial kodi}/mxik?only_filled=true&limit=2000&skip=0
GET /api/v1/branch-data/{filial kodi}/mxik?updated_after=2026-10-30T12:30:00      ← keyingi safar faqat o'zgarganlar
Authorization: Bearer <token>   (yoki X-API-Key)
```

Javob — massiv, har tovar:

```json
{
  "id": 412,
  "external_id": "1C-PRD-0001",
  "name": "Non buxanka",
  "sku": "N-001",
  "unit": "dona",
  "barcode": "4780012345678",
  "barcodes": ["4780012345678", "4780012345699"],
  "mxik_code": "01702001001000000",
  "mxik_name": null,
  "package_code": "1500284",
  "gtin": "04780012345678",
  "is_marked": false,
  "is_active": true,
  "updated_at": "2026-10-30T12:30:00"
}
```

| Kalit | Izoh |
|---|---|
| `external_id` | 1C dagi tovar kodi — **moslashtirish kaliti** (PRODUCT.external_id). 1C kodi bo'lmagan tovar javobga kirmaydi |
| `barcode`, `barcodes[]` | birinchi shtrix-kod va hammasi — kod bo'yicha ham moslashtirish mumkin |
| `mxik_code` | МХИК; bo'sh bo'lsa `null` (bo'sh satr qaytmaydi) |
| `package_code` | fiskal o'ram kodi (упаковка) |
| `mxik_name` | Tasnif ma'lumotnomasidagi nom — faqat `with_names=true` da, aks holda `null` |
| `gtin`, `is_marked`, `is_active`, `unit`, `sku` | qulaylik uchun, PRODUCT dagi ma'noda |
| `updated_at` | tovarning oxirgi o'zgarish vaqti — javobdagi eng kattasini saqlab, keyingi so'rovga `updated_after` sifatida berish kifoya |

| Parametr | Default | Izoh |
|---|---|---|
| `only_filled` | `true` | faqat MXIK **yoki** o'ram kodi to'ldirilganlar. `false` — hammasi (kodi yo'q tovarlarni topish uchun) |
| `updated_after` | — | delta: shu vaqtdan **keyin** o'zgarganlar (ISO, server vaqti). Birinchi yuklashda berilmaydi |
| `external_id` | — | aniq tovar(lar), vergul bilan: `A-1,A-2` |
| `barcode` | — | shtrix-kod bo'yicha bitta tovar |
| `search` | — | nom bo'yicha qidiruv |
| `with_names` | `false` | `mxik_name` ni ham qo'shish (biroz og'irroq) |
| `skip`, `limit` | `0`, `500` (≤ 2000) | sahifalash; tartib `updated_at, id` — barqaror |

Qamrov: filial **kompaniyasining barcha** tovarlari (narxi bo'lmasa ham) + umumiy spravochnikdan shu filialga narx
kiritilganlar; o'chirilganlar chiqmaydi. Boshqa kompaniya filiali kodi — `404` (`branch-data` dagi umumiy qoida).

Tavsiya etilgan tartib 1C tomonida: (1) bir marta `only_filled=true` bilan to'liq yuklab, `external_id` bo'yicha
tovar kartasiga `mxik_code`/`package_code` yoziladi; (2) keyin kuniga bir marta (yoki har sinxronizatsiyada)
`updated_after=<oxirgi updated_at>`; (3) 1C o'zi kod to'ldirsa — PRODUCT paketida `mxik_code` yuboradi, bazadagi
kod yangilanadi (2.4 dagi qoida), bo'sh yuborsa o'zgarmaydi.

### 2.5 PRICE — narx

```json
{
  "entity_type": "PRICE",
  "items": [
    {
      "product_external_id": "1C-P-100",
      "price": 15000,
      "currency": "UZS"
    },
    {
      "product_external_id": "1C-P-100",
      "branch_id": 2,
      "price": 15500,
      "currency": "UZS"
    },
    {
      "product_external_id": "1C-P-200",
      "price": 92000,
      "currency": "UZS"
    },
    {
      "product_external_id": "1C-P-300",
      "price": 10,
      "currency": "USD"
    }
  ]
}
```

> Oxirgi element — **dollardagi narx**: kassaga `price` = 10 × amaldagi USD kursi (so'mda) boradi, javoblarda
> `price_cur: 10`, `price_currency: "USD"`, `currency_rate`. USD kursi yuklanmagan bo'lsa shu element `errors[]` ga
> tushadi (`CURRENCY_RATE_MISSING`), qolganlari yoziladi.

| Kalit | Tip | Majburiy | Izoh |
|---|---|---|---|
| `product_external_id` | string | **ha*** | tovarning 1C kodi (*yoki `product_id` — TezSavdo ichki kodi; ikkalasidan biri shart) |
| `price` | money | **ha*** | sotuv narxi (so'mda). Qayta yuborilsa narx yangilanadi, tovar keshlari avtomatik tozalanadi. *`scale_plu` bilan kelganda ixtiyoriy — faqat slot o'rnatiladi, narx o'zgarmaydi |
| `scale_plu` | int | yo'q | **tarozi PLU sloti**, 1…65 535. Kompaniya ichida noyob (bitta slot → bitta tovar), kompaniyalar orasida takrorlanishi mumkin. Kassa taroziga `external_id` o'rniga shu raqamni yozadi. `null` yoki `0` — slotni bo'shatish. Faqat tarozili tovarlarga kerak |
| `branch_external_id` | string | yo'q | **filialning 1C kodi** — o'qishdagi `branch-data/{kod}` kabi. Berilsa narx shu filialga bog'lanadi (token filialidan ustun). Kod token kompaniyasi ichida qidiriladi; topilmasa element `errors[]` ga tushadi. Bitta hisob bilan barcha filiallarga yuborish uchun aynan shu maydon |
| `branch_id` | id | yo'q | TezSavdo ichki filial raqami (eski usul, ishlayveradi). **Ikkalasi ham berilmasa — token egasining filiali avtomatik olinadi.** `"branch_id": 0` — **kompaniya narxi**: token kompaniyasining barcha filiallari uchun default. `branch_external_id` bilan birga kelsa bir xil filialni ko'rsatishi shart |
| `currency` | string | yo'q | narx valyutasi, default `UZS` (`сум`, `so'm`, `860` ham so'm). **Boshqa valyuta** (`USD`, `EUR` …) — `price` shu valyutada: narx amaldagi kurs bilan so'mga o'giriladi (filial narxi — filial kursi, kompaniya narxi `branch_id: 0` — kompaniya kursi), asl qiymati `price_cur` da qoladi, kurs o'zgarsa so'mdagi narx o'zi qayta hisoblanadi. Kurs yuklanmagan bo'lsa narx yozilmaydi — `errors[]` da `CURRENCY_RATE_MISSING` (avval `CURRENCY_RATE` yuboring). Batafsil — `MULTI_CURRENCY.md` 11 |
| `barcodes` | string[] | yo'q | tovarning shtrix-kodlari — narx bilan birga yuboriladi. PRODUCT dagi bilan bir xil qoida: tovarda bor kod inobatga olinmaydi, yo'g'i **qo'shiladi**, mavjudlari o'chirilmaydi; boshqa tovarga tegishli kod `errors[]` ga tushadi (narx baribir yoziladi). Yangi kod olgan tovar kassaga keyingi delta sinxronizatsiyada keladi. Yuborilmasa — avvalgidek faqat narx |

> **Narx darajalari:** `filial narxi` → `kompaniya narxi (branch_id: 0)` → `umumiy narx` (faqat SUPERADMIN kompaniyasiz yuborganda). Har bir narx qatori kompaniyaga bog'lanadi — bir kompaniya boshqasining narxini ko'rmaydi va o'zgartira olmaydi.
>
> **Tarozi sloti:** tarozi 16 bitlik PLU oladi (65 535), katalog esa 80 000 dan oshiq — shuning uchun slot tovar kodi emas, kompaniyaning tovarga bergan joyi. Ishlab turgan tovarlarga slotni narxsiz biriktirish mumkin: `{"product_external_id": "76315", "scale_plu": 1234}` (narx o'zgarmaydi). Slot boshqa tovarda band bo'lsa element `errors[]` ga tushadi — avval o'shanikini bo'shating (`"scale_plu": null`) yoki boshqa raqam bering. Slot o'zgarganda tovar kassaga keyingi delta sinxronizatsiyada qayta keladi. `PATCH /sync/from-1c` PRICE uchun ham xuddi shu tanani qabul qiladi (natija POST bilan bir xil).
>
> **Ko'rinish qoidasi:** tovar kompaniya katalogida (POS, `GET /sync/catalog`, `GET /products`) **faqat shu kompaniya narx kiritganidan keyin** paydo bo'ladi. Shuning uchun tartib: avval PRODUCT, keyin PRICE — narx kelmaguncha tovar POS'da ko'rinmaydi (bu xato emas, kutilgan holat). Boshqa kompaniyaning tovariga narx qo'yish taqiqlanadi (`errors[]` ga tushadi); umumiy (kompaniyasiz) spravochnik tovarlariga har kim o'z narxini qo'yishi mumkin.

### 2.5a SHELF_LIFE — yaroqlilik muddati (sanalar)

```json
{
  "entity_type": "SHELF_LIFE",
  "items": [
    { "product_external_id": "1C-P-200", "branch_external_id": "F-02",
      "production_date": "2026-01-01T00:00:00", "end_date": "2026-02-02T23:59:59" },
    { "product_external_id": "1C-P-100", "branch_id": 0,
      "production_date": null, "end_date": null }
  ]
}
```

| Kalit | Tip | Majburiy | Izoh |
|---|---|---|---|
| `product_external_id` | string | **ha*** | tovarning 1C kodi (*yoki `product_id`) |
| `branch_external_id` | string | yo'q | filial kodi (yoki `branch_id`); `branch_id: 0` — kompaniya sanasi; ikkalasi ham yo'q — token filiali |
| `production_date` | string | **ha*** | ishlab chiqarilgan sana — ISO `YYYY-MM-DD` yoki `YYYY-MM-DDTHH:MM:SS` (vaqt e'tiborga olinmaydi) (*yoki `end_date`) |
| `end_date` | string | **ha*** | yaroqlilik tugash sanasi — ISO `YYYY-MM-DD` yoki `YYYY-MM-DDTHH:MM:SS` (vaqt e'tiborga olinmaydi) (*yoki `production_date`) |

> **Darajalar (narx kabi):** filial sanasi → kompaniya sanasi (`branch_id: 0`) → umumiy. Kassa/katalog va «muddati tugayotganlar» shu kaskadda o'qiydi. Sanalardan kamida bittasi majburiy; bo'sh/`null` — o'sha sana o'chiriladi, ikkalasi ham bo'sh — o'sha daraja qatori o'chiriladi. Noto'g'ri format, topilmagan tovar yoki begona kompaniya filiali element `errors[]`ga tushadi (avval PRODUCT/BRANCH yuboring). `updated_at` tegadi — kassa keyingi delta sinxronida, MXManager'ga `changed` hodisasi bilan boradi. `PATCH /sync/from-1c` ham xuddi shu tanani qabul qiladi (natija POST bilan bir xil).

### 2.6 STOCK — qoldiq

```json
{
  "entity_type": "STOCK",
  "items": [
    {
      "product_external_id": "1C-P-100",
      "warehouse_external_id": "1C-WH-01",
      "quantity": 120
    },
    {
      "product_external_id": "1C-P-200",
      "warehouse_external_id": "1C-WH-01",
      "quantity": "45.500"
    }
  ]
}
```

| Kalit | Tip | Majburiy | Izoh |
|---|---|---|---|
| `product_external_id` | string | **ha*** | tovarning 1C kodi (*yoki `product_id`) |
| `warehouse_external_id` | string | **ha*** | omborning 1C kodi (*yoki `warehouse_id`) — avval WAREHOUSE sifatida yuborilgan bo'lishi kerak (2.3) |
| `quantity` | qty | **ha** | **absolut qoldiq** (delta emas!): `120` = omborda hozir 120 dona bor. TezSavdo farqni o'zi hisoblab `stock_movements` tarixiga `ADJUSTMENT` sifatida yozadi — tarix yo'qolmaydi. Tarozili tovarda kasrli: `"45.500"` |
| `document_id` | string | yo'q | 1C hujjat raqami (`"ПН-000123"` kirim, `"СП-000045"` chiqim). **Berilsa item'ning ma'nosi o'zgaradi** — pastga qarang |
| `branch_external_id` | string | yo'q | **filial qo'riqchisi** — filialning 1C kodi. Berilsa ombor aynan shu filialniki ekani tekshiriladi: `"001"` (Oqtepa ombori) + `"branch_external_id": "3"` (Сафаробод) → element **rad etiladi, yozilmaydi**. Filialni ombor belgilaydi, bu maydon adashishdan saqlaydi. Tavsiya: har doim yuboring |
| `cost_price` | pul | yo'q | **tannarx** — bir dona (kg) uchun, so'mda, ≥ 0. Gibrid rejimda kirim shu narxdagi **partiya** bo'lib ochiladi (2.6.0) |
| `expiry_date` | sana | yo'q | partiyaning **yaroqlilik muddati** — `YYYY-MM-DD` (yoki `YYYY-MM-DDTHH:MM:SS`, vaqt e'tiborga olinmaydi) |
| `received_at` | sana | yo'q | **kirim sanasi** — `YYYY-MM-DD` yoki `YYYY-MM-DDTHH:MM:SS`. Partiyalar shu sana bo'yicha eng eskisidan sotiladi (FIFO). Berilmasa — so'rov kelgan vaqt; kelajak sana qabul qilinmaydi |
| `currency` | string | yo'q | `cost_price` ning **valyutasi** — xalqaro kod (`USD`, `EUR`, `RUB` …); bo'sh / `UZS` — so'm. Tannarx kirim kunidagi kurs bilan so'mga o'giriladi (2.6.0) |
| `allow_below_cost` | bool | yo'q | **tannarxidan past sotish mumkinmi** — `false`: shu kirimni tannarxidan past sotish taqiqlanadi (kassa arzonroq sotmaydi); `true` / berilmasa — cheklov yo'q (2.6.0) |
| `supplier_external_id` | string | yo'q | **ta'minotchi** — kontragentning 1C kodi; gibrid rejimda kirim hujjati uning qarzini `total_amount` ga oshiradi. Topilmasa — xato, hujjat yozilmaydi (2.6.5) |
| `total_amount` | pul | yo'q* | **hujjat summasi** — ta'minotchi qarzi shu summada yoziladi (*ta'minotchi bilan majburiy); ta'minotchisiz — nazorat summasi (2.6.5). Eski usulda hujjatning har qatorida bir xil takrorlanadi; yangi usulda (2.6.1a) qator ichida **qatorning o'z summasi** bo'ladi, hujjat umumiy summasi esa `items`dan tashqarida `document`/`documents` da beriladi |
| `comment` | string | yo'q | hujjat izohi (2.6.5) |
| `document_date` | sana | yo'q | hujjat sanasi (2.6.5) |

STOCK item ikki xil bo'ladi:

| | `document_id` **yo'q** — SURAT | `document_id` **bor** — HUJJAT |
|---|---|---|
| `quantity` ma'nosi | absolyut qoldiq: "hozir shuncha bor" | kirim (`+5`) yoki chiqim (`-2`) |
| Qoldiqqa ta'siri | qoldiq shu raqamga **tenglanadi** | qoldiqqa **qo'shiladi** |
| Takror yuborilsa | zararsiz (farq 0) | o'sha raqam → **almashtiriladi**, ikki marta qo'shilmaydi |
| Tarixda | farq, `1C_SYNC` | har hujjat o'z qatori, `1C_DOC`, raqami bilan |
| Tuzatish | to'g'ri raqamni qayta yuborish | `PATCH` — istalgan hujjat (2.6.1) |

Kundalik ish — hujjatlar (inson xatosini hujjat bo'yicha tuzatish mumkin). Surat — inventarizatsiya yoki "hammasini qayta tenglash" uchun; u hujjatlar ustidan yozadi, shuning uchun bilib turib yuboriladi. Bir paketda ikkalasi kelsa avval surat, keyin hujjatlar qo'llanadi.

Ikki shart: har hujjat **o'zgarmas noyob raqam** bilan (raqami har safar boshqa bo'lsa, qoldiq ikkilanadi); bitta hujjatda bir nechta tovar bo'lsa, har item'da o'sha raqam.

#### 2.6.0 Tannarx, yaroqlilik muddati va kirim sanasi — partiya (gibrid rejim)

Kompaniya **gibrid** rejimda bo'lsa (admin panel → Kompaniyalar → «1C bilan ishlash rejimi» → «Gibrid») TezSavdo partiya (FIFO) hisobini yuritadi: har kirim — alohida partiya (miqdor, tannarx, muddat, kirim sanasi), sotuv eng eski partiyadan chiqadi va sotuv tannarxi o'sha partiyadan olinadi. Buning uchun STOCK elementiga uchta **ixtiyoriy** maydon qo'shiladi — `cost_price`, `expiry_date`, `received_at`:

```json
{
  "entity_type": "STOCK",
  "items": [
    {
      "product_external_id": "1C-P-300",
      "warehouse_external_id": "1C-WH-01",
      "document_id": "ПН-000124",
      "quantity": 24,
      "cost_price": 7000,
      "expiry_date": "2027-06-30",
      "received_at": "2026-12-18"
    }
  ]
}
```

| | HUJJAT (`document_id` bor) | SURAT (`document_id` yo'q) |
|---|---|---|
| Kirim / qoldiq oshdi | shu ma'lumot bilan **partiya** (hujjat raqami bilan) | oshgan qismi — yangi partiya |
| Chiqim / qoldiq kamaydi | eng eski partiyadan (FIFO) | eng eski partiyadan (FIFO) |
| Qayta yuborish / `PATCH` | maydon berilsa partiyaning tannarxi / muddati / sanasi **tuzatiladi**; miqdor oshsa qo'shilgani o'sha hujjat ma'lumoti bilan, kamaysa — shu hujjat partiyasidan | — |
| `DELETE` | avval **shu hujjatning** partiyasidan olinadi, yetmagani (allaqachon sotilgan) — FIFO | — |
| Qoldiq o'zgarmadi | — | maydonlar ishlatilmaydi (`warnings[]`); `cost_price` faqat tannarxi **noma'lum (0)** partiyalarni to'ldiradi |

Qoidalar:
- maydonlar berilmasa hech narsa o'zgarmaydi — eski so'rovlar avvalgidek ishlaydi; gibridda tannarxsiz kirim partiyasi tovarning `cost_price` i bilan ochiladi;
- aniq tannarx uchun kirimni **hujjat** qilib yuboring: surat faqat farqni biladi, qaysi kirim ekanini bilmaydi;
- allaqachon sotilgan donalarning tannarxi (sotuv qatorida saqlangan) keyingi tuzatish bilan o'zgarmaydi — faqat qolgani yangi narxda chiqadi;
- yaroqsiz qiymat (manfiy tannarx, noto'g'ri sana, kelajakdagi kirim sanasi) — **o'sha element yozilmaydi** (`errors[]`, kod `INVALID_VALUE`), paketning qolgani yoziladi;
- kompaniya «1C boshqaradi» rejimida bo'lsa partiya hisobi yo'q: qoldiq avvalgidek yoziladi, uchta maydon **saqlanmaydi** va `warnings[]` da aytiladi;
- **tannarx boshqa valyutada** — `cost_price` yoniga `currency` (`"cost_price": "7.5", "currency": "USD"`):
  - partiya tannarxi baribir **so'mda** yuritiladi: `cost_price` × **kirim kunidagi kurs** (`received_at` kuni oxirigacha kuchga kirgan eng oxirgi kurs; `received_at` berilmasa — bugungi; ombor filialining kursi, bo'lmasa kompaniya kursi);
  - asl narx, valyuta va kurs partiyada saqlanadi; kurs keyin o'zgarsa partiya tannarxi **o'zgarmaydi**;
  - o'sha kunga kurs yuklanmagan — element **yozilmaydi** (`errors[]`, kod `CURRENCY_RATE_MISSING`): avval kursni yuboring (`CURRENCY_RATE`, `valid_from` — o'sha sanadan kech emas) yoki tannarxni so'mda bering; noto'g'ri kod — `INVALID_VALUE`;
  - valyuta kod bilan beriladi (kurs va narxdagi kabi) — valyutaning 1C tashqi kodi kerak emas; `currency` `cost_price` siz kelsa e'tiborga olinmaydi; tannarx keyin so'mda tuzatilsa asl valyuta belgisi tozalanadi;
  - «1C boshqaradi» rejimida `currency` ham saqlanmaydi va kurs talab qilinmaydi;
- **tannarxidan past sotish taqiqi** — `"allow_below_cost": false` (`"cost_price"` bilan birga):
  - belgi kirimga (partiyaga) yoziladi; kassalarga katalog bilan tovarning **eng past narxi** boradi
    (`GET /sync/catalog` → `stocks[].min_price`) — shu ombordagi taqiqlangan **ochiq** kirimlarning eng qimmat tannarxi
    (kassa qaysi kirimdan sotilayotganini bilmaydi, shuning uchun eng qat'iysi olinadi);
  - kassa kassir chegirmasini shu narxda to'xtatadi va qator summasi (chegirma va **aksiyadan keyin**) undan past
    bo'lsa sotuvni yakunlamaydi; ro'yxat narxining o'zi tannarxdan past bo'lsa ham sotilmaydi (narx ko'tarilishi kerak);
  - taqiq kirim sotilib bo'lguncha yoki `"allow_below_cost": true` kelguncha turadi; hujjat miqdori kalitsiz oshsa
    qo'shilgani ham taqiq bilan; qayta yuborish / `PATCH` belgini almashtiradi; **suratda** berilsa shu tovarning shu
    ombordagi hamma ochiq kirimlariga qo'yiladi (qoldiq o'zgarmasa ham);
  - tannarxi noma'lum (0) kirimda taqiq hech narsani cheklamaydi — `cost_price` ni ham yuboring;
  - server sotuvni **rad etmaydi** (internetsiz yoki eski versiyadagi kassadan kelgan sotuv yo'qolmasin) — bunday sotuv
    admin panelda «Sotuvlar» → holat «TANNARXDAN PAST» filtri va sotuv sahifasidagi «Kirim izi»da belgilanadi;
  - `true` / `false` dan boshqa qiymat — element yozilmaydi (`INVALID_VALUE`); «1C boshqaradi» rejimida saqlanmaydi (`warnings[]`);
- rejim gibridga o'tkazilganda partiyalar o'sha paytdagi qoldiqdan ochiladi (tannarx — tovarning `cost_price` i);
- reviziya (`INVENTORY_AUDIT`) gibridda partiyalarni ham tuzatadi: ortiqcha — yangi partiya (tovar tannarxi bilan), kamomad — eng eski partiyadan.

#### 2.6.1 Hujjatni tuzatish — `PATCH /api/v1/sync/from-1c`

Inson xatosi bilan noto'g'ri miqdor kiritilgan bo'lsa — **aynan shu tana, aynan shu manzil, faqat `PATCH`**:

```json
PATCH /api/v1/sync/from-1c
{
  "entity_type": "STOCK",
  "items": [
    {
      "document_id": "ПН-000123",
      "product_external_id": "1C-P-100",
      "warehouse_external_id": "1C-WH-01",
      "quantity": "4.500"
    }
  ]
}
```

| Kalit | Majburiy | Izoh |
|---|---|---|
| `document_id` | **ha** | qaysi hujjat tuzatilayotgani |
| `product_external_id` / `warehouse_external_id` | **ha** | POST dagi kabi (yoki `product_id` / `warehouse_id`) |
| `quantity` | **ha** | hujjatning **to'g'ri miqdori** (+kirim / −chiqim) |
| `cost_price` (+ `currency`) / `expiry_date` / `received_at` / `allow_below_cost` | yo'q | gibrid rejim: hujjat partiyasining tannarxi / muddati / kirim sanasi / tannarxidan past sotish taqiqini tuzatadi (2.6.0); miqdor o'zgarmasa ham ishlaydi |

Nima bo'ladi:
- **istalgan** hujjat tuzatiladi — 13 tadan 9-chisi ham. Farq (`yangi − eski`) o'sha qatorga ham, joriy qoldiqqa ham qo'llanadi; qolgan 12 tasi va oradagi sotuvlar joyida. Masalan hujjat `5` edi, `8` ga tuzatildi → qoldiq `+3`;
- yozuv o'chirilmaydi — eski miqdor qator izohida qoladi;
- tarix yig'indisi har doim joriy qoldiqqa teng;
- hujjat qatori bu tovar/ombor uchun **topilmasa** (1C hujjatga keyin tovar qo'shgan, hujjat avval kelmagan) — xato emas: qator **POST bilan kelganidek yaratiladi** (qoldiqqa qo'shiladi), javobda `created` va `warnings[]` da «line created». `quantity: 0` bilan kelgan noma'lum qator yozilmaydi (`warnings[]`). Shu hujjat shu tovar uchun boshqa omborda bo'lsa ogohlantirishda aytiladi — ikki marta hisoblanmasin. Faqat o'z kompaniyasi ombori;
- keyingi `PATCH`/`POST` yaratilgan qatorni oddiy hujjat qatori kabi yangilaydi; so'rovda kelmagan qatorlar hech qachon o'zgarmaydi (0 ga tushirish uchun qatorni `quantity: 0` bilan aniq yuboring);
- javob POST bilan bir xil: `processed / created / updated / errors[] / warnings[]`;
- takror `PATCH` zararsiz (bir xil miqdor → o'zgarish yo'q);
- kassa yangi qoldiqni keyingi delta sinxronizatsiyada oladi.

Qoida 1C uchun: **hujjat 1C da to'g'irlandi → o'sha `document_id` bilan `PATCH`** (yoki xuddi shu tana bilan qayta `POST` — natija bir xil).

#### 2.6.1a Hujjat sarlavhasi `items`dan tashqarida + qatorning o'z summasi (yangi rejim, 2026-12-19)

Qo'shimcha, ixtiyoriy rejim (`STOCK` va `SUPPLIER_RETURN`, `POST` va `PATCH`). Eski usul — sarlavhani har qatorda
takrorlash — 100% o'zgarmaydi. Yangi usulda so'rovning ildizida (`entity_type` va `items` yonida) hujjat sarlavhasi
beriladi:

- `document` — bitta hujjat sarlavhasi (obyekt);
- `documents` — bir nechta hujjat sarlavhalari ro'yxati.

Har sarlavha kalitlari:

| Kalit | Majburiy | Izoh |
|---|---|---|
| `document_id` | **ha** | Hujjat raqami — qatorlardagi `document_id` bilan mos keladi |
| `supplier_external_id` | yo'q | Ta'minotchi 1C kodi (gibrid rejim) |
| `total_amount` | yo'q* | **Hujjatning umumiy summasi** (hujjat valyutasida, ≥ 0); `supplier_external_id` bilan majburiy |
| `comment` | yo'q | Hujjat izohi |
| `document_date` | yo'q | Hujjat sanasi (`YYYY-MM-DD` yoki `YYYY-MM-DDTHH:MM:SS`, kelajak emas) |
| `currency` | yo'q | Hujjat summasi valyutasi (bo'sh — so'm) |

Shu `document_id` bilan kelgan qatorlarda (qatorning o'z summasi — ixtiyoriy):

| Kalit | Izoh |
|---|---|
| `amount` | **QATORNING O'Z SUMMASI** (`quantity × cost_price`) — tavsiya etilgan kalit |
| `line_total` | Xuddi shu ma'no (eskiroq nom) |
| `total_amount` | Xuddi shu ma'no (eski usul bilan moslik uchun) |

Ustunlik: `line_total` → `amount` → `total_amount` (bir nechasi berilsa, birinchisi olinadi).

Qoidalar:
- qator ichidagi `supplier_external_id` / `total_amount` / `comment` / `document_date` endi sarlavha emas — sarlavha
  faqat `document`/`documents` dan olinadi (top-level sarlavha ustun);
- agar `document`/`documents` berilgan bo'lsa, har bir hujjatli qatorning `document_id` shu ro'yxatda bo'lishi shart —
  bo'lmasa qator rad etiladi (`document X is not declared in documents[]`);
- hujjatdagi `total_amount` ta'minotchi qarzini yozadi; nazorat summasi qatorlarning o'z summalari (yoki ular
  bo'lmasa `quantity × cost_price`) yig'indisi bilan solishtiriladi — farq `warnings[]` da, rad etilmaydi;
- qatorning `amount`/`line_total`/`total_amount` i `quantity × cost_price` dan farq qilsa — alohida `warnings[]`;
  manfiy yoki son bo'lmagan qator summasi — o'sha qator `errors[]` (`INVALID_VALUE`);
- sarlavhada `document_id` yo'q, sarlavha obyekt emas yoki bir xil `document_id` `documents[]` da ikki xil qiymat
  bilan takrorlansa — hujjat yozilmaydi (`errors[]`); `documents[]` da bor, lekin shu so'rovda qatori yo'q sarlavha —
  `warnings[]` (hech narsa yozilmaydi);
- qator ichidagi eski sarlavha maydonlari (`supplier_external_id`, `comment`, `document_date`, `currency`) shu
  hujjat uchun e'tiborga olinmaydi — top-level sarlavha ustun; qatordagi `amount`/`line_total`/`total_amount` esa
  qator summasi bo'lib qoladi;
- `document_id` siz surat qatorlari avvalgidek ishlaydi (`documents[]` ularga tegmaydi).

Misol — bitta hujjat (`document`), ikki qator, har qatorning o'z summasi:

```json
{
  "entity_type": "STOCK",
  "document": {
    "document_id": "ПН-000127",
    "supplier_external_id": "1C-C-700",
    "total_amount": "85000",
    "comment": "Dekabr yuki",
    "document_date": "2026-12-19",
    "currency": "UZS"
  },
  "items": [
    {
      "product_external_id": "1C-P-300",
      "warehouse_external_id": "1C-WH-01",
      "document_id": "ПН-000127",
      "quantity": 10,
      "cost_price": 7000,
      "amount": 70000
    },
    {
      "product_external_id": "1C-P-301",
      "warehouse_external_id": "1C-WH-01",
      "document_id": "ПН-000127",
      "quantity": 5,
      "cost_price": 3000,
      "amount": 15000
    }
  ]
}
```

Bir nechta hujjat bitta paketda — `documents` ro'yxati:

```json
{
  "entity_type": "STOCK",
  "documents": [
    {"document_id": "ПН-000128", "supplier_external_id": "1C-C-700", "total_amount": 70000},
    {"document_id": "ПН-000129", "supplier_external_id": "1C-C-700", "total_amount": 30000}
  ],
  "items": [
    {"product_external_id": "1C-P-300", "warehouse_external_id": "1C-WH-01",
     "document_id": "ПН-000128", "quantity": 10, "cost_price": 7000, "amount": 70000},
    {"product_external_id": "1C-P-300", "warehouse_external_id": "1C-WH-01",
     "document_id": "ПН-000129", "quantity": 5, "cost_price": 6000, "amount": 30000}
  ]
}
```

`PATCH` ham xuddi shunday: `document`/`documents` yangi hujjat summasi bilan yuboriladi, qatorlarda yangi
`quantity`/`cost_price`/`amount` (yoki `line_total` / `total_amount`) beriladi. `SUPPLIER_RETURN` da ham
`document`/`documents` ishlaydi (hujjat summasi ta'minotchi qarzini kamaytiradi; qatorlar yig'indisi bilan
solishtiriladi — farq `warnings[]`).

#### 2.6.2 STOCK_TRANSFER — ombordan omborga ko'chirish

Bir hujjat = bir ko'chirish: manba omborga chiqim (`TRANSFER_OUT`), qabul qiluvchiga kirim (`TRANSFER_IN`), ikkalasi bir raqam bilan. Ikki yo'l, tana bir xil:

```
POST /api/v1/warehouses/stocks/transfer          ← to'g'ridan-to'g'ri (bitta hujjat)
POST /api/v1/sync/from-1c  { "entity_type": "STOCK_TRANSFER", "items": [ <hujjat>, <hujjat> ] }
```

```json
{
  "document_id": "ПМ-000045",
  "from_warehouse_external_id": "002",
  "to_warehouse_external_id": "003",
  "note": "Асосийдан Сафарободга",
  "items": [
    { "product_external_id": "76315", "quantity": "12.500" },
    { "product_external_id": "1001",  "quantity": 40 }
  ]
}
```

| Kalit | Majburiy | Izoh |
|---|---|---|
| `document_id` | **ha** | 1C dagi ko'chirish hujjati raqami — noyob, tuzatish kaliti |
| `document_date` | yo'q | hujjat sanasi (`YYYY-MM-DD` yoki to'liq ISO vaqt) — kechikkan hujjatni o'tgan sana bilan yuborish uchun; berilmasa `created_at` (hozir). Kelajak sana `400`. Pastda batafsil |
| `from_warehouse_external_id` | **ha*** | qaysi ombordan (*yoki `from_warehouse_id`) |
| `to_warehouse_external_id` | **ha*** | qaysi omborga (*yoki `to_warehouse_id`) |
| `items[].product_external_id` | **ha*** | tovar (*yoki `product_id`) |
| `items[].quantity` | **ha** | miqdor ≥ 0, kasr mumkin; **0 — shu tovar hujjatdan olib tashlanadi** (bekor qilish, pastda) |
| `note` | yo'q | izoh, tarixda ko'rinadi |

Qoidalar:
- **butun hujjat yoki o'tadi, yoki yozilmaydi**: tovar topilmasa, miqdor noto'g'ri bo'lsa yoki manba omborda qoldiq yetmasa — `400` (to'g'ridan-to'g'ri yo'lda) / `errors[]` (from-1c da), hech narsa o'zgarmaydi;
- ikkala ombor token kompaniyasiniki bo'lishi shart; `from` ≠ `to`;
- o'sha `document_id` **qayta** kelsa — almashtiriladi: har tovar bo'yicha farq qo'llanadi, hujjatdan chiqib ketgan tovar 0 ga qaytariladi, ikki marta ko'chirilmaydi. `PATCH` ham xuddi shu;
- **`"quantity": 0` — bekor qilish** (WRITE_OFF dagi kabi): shu tovar hujjatdan olib tashlanadi — qoldig'i qabul qiluvchidan olinib **manba omborga qaytadi**, qatorlari 0 bilan `transfer PER-000123 cancelled (was 1.5)` izohida qoladi (o'chirilmaydi); hujjatning **hamma** qatori 0 bo'lsa hujjat butunlay bekor qilinadi (natijasi `DELETE` bilan bir xil). Hujjatda bo'lmagan tovar uchun 0 hech narsa qilmaydi (`warnings[]`); TezSavdo da yo'q hujjatga faqat 0 lar kelsa — `errors[]`, yangi qator yaratilmaydi. Javobda `stocks[]` bekor qilingan tovarni ham `quantity: "0"` bilan ko'rsatadi;
- javobda `stocks[]` — har tovar bo'yicha ko'chirishdan keyingi qoldiq: `from_quantity` (manbada qolgani), `to_quantity` (qabul qiluvchida bo'lgani);
- kassalar yangi qoldiqni keyingi delta sinxronizatsiyada oladi. Admin panelda ombor sahifasida "Boshqa omborga o'tkazish" — xuddi shu mantiq.

**Kechiktirilgan hujjat (`document_date`, backdating)** — 1C hujjati o'tgan sanaga tegishli bo'lsa, sanani yuboring:

```json
{ "document_id": "ПМ-000045", "document_date": "2026-10-11",
  "from_warehouse_external_id": "002", "to_warehouse_external_id": "003",
  "items": [{ "product_external_id": "76315", "quantity": 1 }] }
```

- **qoldiq baribir HOZIRGI holatga qo'llanadi** — tovar jismonan ko'chgan, shuning uchun bugungi qoldiq o'zgaradi; `document_date` esa hisobotlar qaysi sana kesimida ko'rsatilishini belgilaydi;
- **kechiktirilgan kiritish ko'rinadi**: `stock_movements.created_at` (qachon kiritilgani — audit, o'zgarmaydi) va `document_date` (hujjat sanasi) farqidan; javobda `is_backdated: true` qaytadi, `sync_logs` izohida `backdated YYYY-MM-DD` yoziladi, `GET /warehouses/stock-movements` da ikkala sana ko'rinadi;
- **kelajak sana rad etiladi** (`400`), format noto'g'ri bo'lsa ham `400`; berilmasa — avvalgidek (sana = `created_at`), ya'ni eski integratsiyalar o'zgarmaydi;
- qayta yuborishda (`PATCH`/`POST`) `document_date` ham yangilanadi — hujjat tanasi to'liq almashtiriladi.

**Bekor qilish — `DELETE /api/v1/sync/from-1c`** (adashib boshqa omborga o'tkazib yuborilgan hujjat uchun), `items` va `quantity` kerak emas:

```
DELETE /api/v1/sync/from-1c
{"entity_type": "STOCK_TRANSFER", "items": [
  {"document_id": "PER-000123", "reason": "adashib boshqa omborga"},
  {"document_id": "PER-000124", "product_external_id": "76315",
   "from_warehouse_external_id": "SKL-01", "to_warehouse_external_id": "SKL-02"}
]}
```

| Kalit | Majburiy | Izoh |
|---|---|---|
| `document_id` | **ha** | qaysi ko'chirish hujjati |
| `product_external_id` | yo'q | (*yoki `product_id`) berilsa faqat o'sha tovarning qatorlari qaytadi, berilmasa butun hujjat |
| `from_/to_warehouse_external_id` | yo'q | (*yoki `_id`) berilsa hujjat aynan shu omborlar orasida bo'lgani tekshiriladi, boshqa bo'lsa `errors[]` |
| `reason` (yoki `note`) | yo'q | sabab — tarixdagi izohda |

- bazadan hech narsa o'chirilmaydi: `TRANSFER_OUT` va `TRANSFER_IN` qatorlari «o'chirilgan» deb belgilanadi (`deleted_at`, izohda `deleted by 1C: sabab`), tovar qabul qiluvchi ombordan olinib **manba omborga qaytadi**;
- qabul qiluvchi ombordan tovar allaqachon sotilgan bo'lsa, u yerda qoldiq minusga tushishi mumkin — amal baribir bajariladi, `warnings[]` da aytiladi;
- o'chirilgan qator `GET /warehouses/stock-movements`, admin tarixi va `PATCH` uchun yo'q hisoblanadi; o'sha `document_id` bilan qayta `POST`/`PATCH` kelsa **yangi** hujjat yoziladi (bekor qilingani tiklanmaydi);
- topilmagan yoki allaqachon bekor qilingan hujjat `errors[]` ga tushadi — takror DELETE zararsiz; javob POST/PATCH bilan bir xil (`updated` — belgilangan qatorlar soni, har tovar uchun 2 ta: chiqim + kirim).

#### 2.6.3 WRITE_OFF — hisobdan chiqarish (yaroqsiz, muddati o'tgan tovar)

STOCK hujjati bilan **bir xil tana**, faqat `entity_type` boshqa va `quantity` **musbat** (chiqim miqdori). Tarixda alohida **WRITE_OFF** harakati (`document_type = 1C_WRITE_OFF`, izohda hujjat raqami va sabab) — admin panelda oddiy chiqim/kirim hujjatlaridan ajralib turadi.

```
POST /api/v1/sync/from-1c
{
  "entity_type": "WRITE_OFF",
  "items": [
    {"product_external_id": "76315", "warehouse_external_id": "003",
     "quantity": 5, "document_id": "SPIS-000123", "reason": "yaroqsiz, muddati o'tgan"},
    {"product_external_id": "80211", "warehouse_external_id": "003",
     "quantity": 2.5, "document_id": "SPIS-000123", "reason": "sinib qolgan"}
  ]
}
```

| Kalit | Majburiy | Izoh |
|---|---|---|
| `product_external_id` | **ha*** | tovar (*yoki `product_id`) |
| `warehouse_external_id` | **ha*** | ombor (*yoki `warehouse_id`); `branch_external_id` berilsa ombor shu filialniki bo'lishi shart |
| `quantity` | **ha** | chiqim miqdori, **> 0**, kasr mumkin |
| `document_id` | **ha** | 1C hujjat raqami — idempotentlik va tuzatish kaliti |
| `reason` (yoki `note`) | yo'q | sabab — tarixdagi izohda, admin panelda ko'rinadi |

Qoidalar:
- har tovar×ombor bo'yicha bitta WRITE_OFF harakati, qoldiq shunchaga **kamayadi** (qoldiq qatori bo'lmasa yaratiladi — manfiyga ketishi mumkin, 1C qanday bo'lsa shunday);
- o'sha `document_id` **qayta** kelsa — almashtiriladi: farq qo'llanadi, ikki marta ayirilmaydi (tarmoq xatosida qayta yuborish xavfsiz);
- yaroqsiz element (`document_id` yo'q, `quantity` ≤ 0, tovar/ombor topilmadi) `errors[]` ga tushadi, qolganlari yoziladi;
- kassalar jonli `changed` hodisasi bilan qoldiqni darhol oladi.

**Tuzatish — `PATCH /api/v1/sync/from-1c`**, aynan shu tana, `quantity` — hujjatning **to'g'ri** miqdori:

```
PATCH /api/v1/sync/from-1c
{"entity_type": "WRITE_OFF", "items": [
  {"product_external_id": "76315", "warehouse_external_id": "003",
   "quantity": 3, "document_id": "SPIS-000123", "reason": "3 dona yaroqsiz"}
]}
```

- 5 → 3: farq (+2) qoldiqqa qaytadi, o'sha tarix qatori yangilanadi, izohda eski → yangi miqdor; `reason` berilsa izoh yangilanadi;
- `"quantity": 0` — hujjat **bekor qilinadi**: butun miqdor qoldiqqa qaytadi, qator "cancelled" izohi bilan qoladi (o'chirilmaydi);
- hujjat qatori bu tovar/ombor uchun topilmasa — xato emas: STOCK dagidek **POST bilan kelganidek yaratiladi** (chiqim qatori, qoldiq shunchaga kamayadi), javobda `created` va `warnings[]` da «line created»; `quantity: 0` bilan kelgan noma'lum qator yozilmaydi (`warnings[]`); so'rovda kelmagan qatorlar o'zgarmaydi. Takror PATCH zararsiz.

**Bekor qilish — `DELETE /api/v1/sync/from-1c`**, tana bir xil ko'rinishda, `quantity` kerak emas:

```
DELETE /api/v1/sync/from-1c
{"entity_type": "WRITE_OFF", "items": [
  {"document_id": "SPIS-000123", "reason": "xato kiritilgan"},
  {"product_external_id": "80211", "warehouse_external_id": "003", "document_id": "SPIS-000124"}
]}
```

- `document_id` majburiy; tovar + ombor berilsa faqat o'sha qator, berilmasa hujjatning hamma qatorlari;
- bazadan hech narsa o'chirilmaydi: qator «o'chirilgan» deb belgilanadi (`deleted_at`, izohda `deleted by 1C: sabab`), chiqarilgan miqdor **qoldiqqa qaytadi**;
- o'chirilgan qator `GET /warehouses/stock-movements`, admin tarixi, X/Z hisobot va `PATCH` uchun yo'q hisoblanadi; o'sha `document_id` bilan qayta `POST` kelsa yangi qator yaratiladi;
- topilmagan yoki allaqachon o'chirilgan hujjat `errors[]` ga tushadi — takror DELETE zararsiz; javob POST/PATCH bilan bir xil (`updated` — belgilangan qatorlar soni).

Sabab kerak bo'lmasa va tur muhim bo'lmasa — STOCK hujjati bilan manfiy miqdor ham WRITE_OFF harakatini yozadi (2.6), lekin izohsiz va `1C_DOC` sifatida.

#### 2.6.4 INVENTORY_AUDIT — reviziya (inventarizatsiya)

Reviziya natijasi **hujjat sifatida** — STOCK surati (2.6) dan farqi: tarixda alohida `INVENTORY_AUDIT` harakati, reviziya raqami, hisobda/sanaldi/farq — keyin istalgan vaqtda «bu o'zgarish qaysi reviziyadan» aniq bilinadi.

```
POST /api/v1/sync/from-1c
{
  "entity_type": "INVENTORY_AUDIT",
  "items": [
    {"product_external_id": "76315", "warehouse_external_id": "003",
     "quantity": 12.5, "document_id": "INV-000045", "note": "yillik reviziya"},
    {"product_external_id": "80211", "warehouse_external_id": "003",
     "quantity": 0, "document_id": "INV-000045"}
  ]
}
```

| Kalit | Majburiy | Izoh |
|---|---|---|
| `product_external_id` | **ha*** | tovar (*yoki `product_id`) |
| `warehouse_external_id` | **ha*** | ombor (*yoki `warehouse_id`); `branch_external_id` berilsa ombor shu filialniki bo'lishi shart |
| `quantity` | **ha** | **sanalgan** miqdor (absolyut), ≥ 0, kasr mumkin |
| `document_id` | **ha** | reviziya hujjati raqami — kalit |
| `note` (yoki `reason`) | yo'q | izoh |

Qoidalar:
- har tovar×ombor uchun tarixda `INVENTORY_AUDIT` qatori (`document_type = 1C_INVENTORY`): miqdori = sanalgan − hisobdagi (kamomad minus, ortiqcha plus); **farq 0 bo'lsa ham qator qoladi** («tekshirildi, farq yo'q»); izohda `book 10, counted 12.5, diff +2.5`;
- qoldiq sanalgan raqamga tenglanadi (qator bo'lmasa yaratiladi); **ro'yxatga kirmagan tovar tegilmaydi** — topilmagan tovar `quantity: 0` bilan aniq yuborilsin;
- o'sha `document_id` qayta kelsa — sanalgan raqam almashtiriladi, farq qayta hisoblanadi, ikki marta qo'llanmaydi;
- admin panelda ombor tarixida «Turi: INVENTORY_AUDIT» filtri, hujjat raqami, Excel; kassalar jonli hodisa bilan darhol oladi.

**Tuzatish — `PATCH /api/v1/sync/from-1c`**, aynan shu tana, `quantity` — **to'g'ri sanalgan** miqdor:

```
PATCH /api/v1/sync/from-1c
{"entity_type": "INVENTORY_AUDIT", "items": [
  {"product_external_id": "76315", "warehouse_external_id": "003",
   "quantity": 11, "document_id": "INV-000045", "note": "qayta sanaldi"}
]}
```

- 12.5 → 11: farq (−1.5) o'sha qatorga ham, joriy qoldiqqa ham qo'llanadi; reviziyadan keyingi sotuvlar tegilmaydi; izohda `edited from 12.5`;
- hujjat qatori bu tovar/ombor uchun topilmasa — xato emas: STOCK dagidek **POST bilan kelganidek yaratiladi** (farq = sanalgan − joriy qoldiq, qoldiq sanalganga tenglanadi), javobda `created` va `warnings[]` da «line created»; sanalgan `0` bilan kelgan noma'lum qator yozilmaydi (`warnings[]`); so'rovda kelmagan qatorlar o'zgarmaydi. Takror PATCH zararsiz;
- reviziyaga tovar qo'shish — o'sha `document_id` bilan `POST`; qatorni «yo'q qilish» — sanalgan miqdorni hisobdagiga tenglab yuborish (farq 0).

#### 2.6.5 Ta'minotchi bilan hisob-kitob — hujjat sarlavhasi, qaytarish, to'lov (gibrid rejim, 2026-12-19)

Gibrid rejimda ta'minotchi qarzini **1C ham, TezSavdo ham yuritadi**. Ikki marta hisoblanmasligi uchun bitta qoida:
**qarzni o'zgartiradigan har voqea bir marta, o'z hujjat raqami bilan o'tadi**. Ta'minotchi — oddiy kontragent
(`CUSTOMER`, 2.7); xaridor bo'lgan kontragent ham ta'minotchi bo'lishi mumkin — balansi bitta: **musbat — kompaniya
unga qarzdor, manfiy — u kompaniyaga qarzdor**.

**1. Kirim hujjati (`STOCK` + `document_id`) — sarlavha.** Hujjatning **har qatorida bir xil** takrorlanadi:

| Kalit | Tip | Majburiy | Izoh |
|---|---|---|---|
| `supplier_external_id` | string | yo'q | ta'minotchining 1C kodi. Berilsa kirim uning qarzini `total_amount` ga **oshiradi** |
| `total_amount` | pul | `supplier_external_id` bilan — **ha** | hujjat summasi (hujjat valyutasida, ≥ 0) — qarz **aynan shu summada** yoziladi. Ta'minotchisiz berilsa — faqat nazorat summasi |
| `comment` | string | yo'q | hujjat izohi (500 belgigacha) |
| `document_date` | sana | yo'q | hujjat sanasi (`YYYY-MM-DD` yoki `YYYY-MM-DDTHH:MM:SS`, kelajak emas) |
| `currency` | string | yo'q | summa (va `cost_price`) valyutasi; bo'sh — so'm. Dollardagi kirim ta'minotchining dollardagi balansiga yoziladi |

```json
{"entity_type": "STOCK", "items": [
  {"product_external_id": "1C-P-300", "warehouse_external_id": "1C-WH-01", "quantity": 24,
   "document_id": "ПН-000127", "cost_price": 7000,
   "supplier_external_id": "1C-C-700", "total_amount": 258000, "comment": "Dekabr yuki", "document_date": "2026-12-19"},
  {"product_external_id": "1C-P-301", "warehouse_external_id": "1C-WH-01", "quantity": 10,
   "document_id": "ПН-000127", "cost_price": 9000,
   "supplier_external_id": "1C-C-700", "total_amount": 258000, "comment": "Dekabr yuki", "document_date": "2026-12-19"}
]}
```

- **qayta kelgan hujjat qarzni takror yozmaydi**: o'sha `document_id` (POST yoki PATCH) — faqat `total_amount` farqi
  yoziladi; ta'minotchi yoki valyuta o'zgargan bo'lsa qarz eskisidan olinib yangisiga yoziladi;
- `DELETE` — hujjat to'liq o'chsa qarz ham qaytariladi; faqat bir qismi o'chirilsa qarz o'zgarmaydi (`warnings[]`) —
  yangi `total_amount` bilan qayta yuboring;
- sarlavhasiz tuzatish (masalan bitta qatorning miqdori) qarzga tegmaydi — summa o'zgargan bo'lsa `total_amount` ni ham yuboring;
- **ta'minotchi kodi topilmasa — xato** (`SUPPLIER_NOT_FOUND`): hujjatning **hech bir qatori yozilmaydi** (qoldiq ham,
  qarz ham). Avval kontragentni `CUSTOMER` bilan yuboring, keyin hujjatni qayta yuboring;
- hujjat yana rad etiladi: ta'minotchi `total_amount` siz (`REQUIRED_FIELDS`); qatorlarda ta'minotchi / summa / valyuta
  har xil yoki summa / sana noto'g'ri (`INVALID_VALUE`). Paketdagi boshqa hujjatlar yoziladi;
- **nazorat summasi**: so'rov hujjatni to'liq olib kelgan va har qatorda shu valyutadagi `cost_price` bo'lsa,
  `total_amount` qatorlar yig'indisi (miqdor × `cost_price`) bilan solishtiriladi — farq bo'lsa `warnings[]` (har
  qatorga 1 so'm / 0,01 yaxlitlash kechiriladi). Qarz baribir `total_amount` da yoziladi;
- ta'minotchi sifatida ko'rsatilgan kontragent «ta'minotchi» deb belgilanadi (`warnings[]` da aytiladi);
- sarlavha faqat hujjatda: suratda (`document_id` siz) e'tiborga olinmaydi (`warnings[]`).

**2. Ta'minotchiga qaytarish (`SUPPLIER_RETURN`).** O'sha sarlavha kalitlari; `supplier_external_id` + `total_amount`
berilsa qaytarish ta'minotchi qarzini **kamaytiradi**. Qoidalar bir xil: qayta kelsa — faqat farq, `DELETE` — qoldiq
ham, qarz ham qaytadi, ta'minotchi topilmasa — hujjat yozilmaydi. Sarlavhasiz hujjat avvalgidek — faqat qoldiq.

**3. Pul hujjati (`SUPPLIER_PAYMENT`)** — `POST` / `PATCH` / `DELETE /api/v1/sync/from-1c`:

```json
{"entity_type": "SUPPLIER_PAYMENT", "items": [
  {"external_id": "РКО-000045", "supplier_external_id": "1C-C-700", "amount": 150000,
   "paid_at": "2026-12-19", "comment": "Bank orqali"}
]}
```

| Kalit | Majburiy | Izoh |
|---|---|---|
| `external_id` | **ha** | to'lov hujjatining 1C raqami — kalit (`document_id` ham bo'ladi) |
| `supplier_external_id` | **ha** | ta'minotchining 1C kodi; topilmasa — `SUPPLIER_NOT_FOUND`, yozilmaydi |
| `amount` | **ha** | 0 emas. **Musbat** — kompaniya ta'minotchiga to'ladi (qarz kamayadi); **manfiy** — ta'minotchi pul qaytardi yoki **boshlang'ich qarz** (qarz oshadi) |
| `currency` | yo'q | valyuta kodi (bo'sh — so'm) |
| `paid_at` | yo'q | to'lov sanasi (`document_date` ham bo'ladi) |
| `comment` | yo'q | izoh |

O'sha raqam qayta kelsa — faqat farq (pul ikki marta hisoblanmaydi); `DELETE` — balans qaytariladi (topilmagan /
allaqachon bekor qilingan raqam — `DOCUMENT_NOT_FOUND`). «1C boshqaradi» rejimida bu tur qabul qilinmaydi (`HYBRID_ONLY`).

**4. `CUSTOMER` → `balance` ta'minotchi balansini o'zgartirmaydi.** Gibrid rejimda ta'minotchi kontragentining
`balance` / `balances` qiymati **faqat solishtiriladi** (farq bo'lsa `warnings[]`: 1C dagi va TezSavdo dagi summa) —
aks holda bitta kirim ham hujjat bilan, ham balans bilan ikki marta hisoblanardi. Gibridga o'tishdagi **boshlang'ich
qarz** — manfiy summali `SUPPLIER_PAYMENT` bilan bir marta yuboriladi. Oddiy mijoz balansi va «1C boshqaradi» rejimi —
avvalgidek.

**5. TezSavdo → 1C.** Dasturda kiritilgan ta'minotchi to'lovi 1C ga `SUPPLIER_PAYMENT` bo'lib ketadi (3.3b). 1C uni
**o'sha raqam** (`SP-<raqam>`) bilan saqlasin: shu raqam qaytib kelsa TezSavdo takror hisoblamaydi.

**6. Qarzdorlik ro'yxatini o'qish (1C tortib oladi).** Ikki `GET` yo'li — faqat o'qiydi, hech narsani o'zgartirmaydi.
Token — odatdagi 1C kaliti (`Authorization: Bearer …`).

```
GET /api/v1/suppliers/balances?state=nonzero&skip=0&limit=100
```

```json
[
  {
    "id": 15,
    "external_id": "1C-C-700",
    "name": "MCHJ \"Ta'minot\"",
    "phone_number": "+998901112233",
    "balance": "1350000.00",
    "balances": [
      {"currency": "UZS", "amount": "1350000.00", "direction": "WE_OWE"},
      {"currency": "USD", "amount": "-120.00", "direction": "OWES_US"}
    ],
    "updated_at": "2026-12-19T15:20:00"
  }
]
```

| Parametr | Izoh |
|---|---|
| `state` | `all` (standart) — hamma ta'minotchi; `debt` — **kompaniya qarzdor** bo'lganlar; `advance` — ta'minotchi qarzdor (avans berilgan); `nonzero` — balansi nol bo'lmaganlar |
| `search` | nom, telefon yoki 1C kodi bo'yicha qidiruv |
| `updated_since` | faqat shu vaqtdan keyin o'zgarganlar (delta) — balans o'zgarsa ham ta'minotchi yangilangan hisoblanadi |
| `skip`, `limit` | sahifalash (`limit` ≤ 1000); javob bo'sh ro'yxat bo'lguncha `skip` ni oshiring |

Ishora hamma joyda bitta: **musbat** `amount` — kompaniya ta'minotchiga qarzdor (`WE_OWE`), **manfiy** — ta'minotchi
kompaniyaga qarzdor (`OWES_US`). `balance` — so'mdagi balans; `balances[]` — nol bo'lmagan balanslar valyutalar
kesimida (hisob yopiq bo'lsa bo'sh). Ta'minotchi xaridor ham bo'lsa balans bitta — ikki tomonlama hisob o'zaro
yopilgan. Bu ro'yxat «1C boshqaradi» rejimida ham ishlaydi.

```
GET /api/v1/suppliers/documents?supplier_external_id=1C-C-700&date_from=2026-12-01
```

```json
[
  {"id": 41, "kind": "RECEIPT", "document_id": "ПН-000123", "supplier_id": 15, "supplier_external_id": "1C-C-700",
   "supplier_name": "MCHJ \"Ta'minot\"", "currency": "UZS", "amount": "1500000.00", "total_amount": "1500000.00",
   "comment": "Dekabr yuki", "document_date": "2026-12-15T00:00:00", "source": "1C", "deleted": false},
  {"id": 44, "kind": "PAYMENT", "document_id": "РКО-000045", "supplier_id": 15, "supplier_external_id": "1C-C-700",
   "supplier_name": "MCHJ \"Ta'minot\"", "currency": "UZS", "amount": "-150000.00", "total_amount": "150000.00",
   "comment": "Bank orqali", "document_date": "2026-12-19T00:00:00", "source": "1C", "deleted": false}
]
```

Balansni tashkil qilgan hujjatlar (gibrid rejim): `kind` — `RECEIPT` (kirim), `RETURN` (ta'minotchiga qaytarish),
`PAYMENT` (to'lov). `amount` — hujjatning balansga ta'siri: kirim **musbat** (qarz oshdi), qaytarish va to'lov
**manfiy** (qarz kamaydi). `source`: `1C` — 1C yuborgan, `APP` — dasturda kiritilgan to'lov (`SP-<raqam>`).
Parametrlar: `supplier_external_id`, `kind`, `source`, `date_from` / `date_to` (hujjat sanasi; `date_to` kirmaydi),
`updated_since`, `include_deleted=true` (bekor qilingan hujjatlar ham: `deleted: true`, `amount: 0`), `skip`, `limit`.
Solishtirish: 1C dagi qarz ≠ `balances[]` bo'lsa, shu ro'yxatdan qaysi hujjat yetishmayotgani yoki ortiqchaligi topiladi.
«1C boshqaradi» rejimida hujjat yuritilmaydi — ro'yxat bo'sh.

### 2.7 CUSTOMER — mijoz

```json
{
  "entity_type": "CUSTOMER",
  "items": [
    {
      "external_id": "1C-C-500",
      "name": "Aliyev Alisher",
      "phone_number": "+998901234567",
      "card_number": "CARD-0001",
      "address": "Toshkent, Amir Temur ko'chasi 15",
      "balances": {
        "UZS": -250000,
        "USD": 120.5
      }
    },
    {
      "external_id": "1C-C-501",
      "name": "MCHJ \"Do'stlik Savdo\"",
      "phone_number": "+998712004050",
      "card_number": null,
      "balance": -250000,
      "kind": "CORPORATE"
    },
    {
      "external_id": "1C-C-502",
      "name": "Karimov Sardor",
      "phone_number": "+998935554433",
      "kind": "INDIVIDUAL",
      "role": "HEAD",
      "parent_external_id": "1C-C-501",
      "is_active": true
    }
  ]
}
```

| Kalit | Tip | Majburiy | Izoh |
|---|---|---|---|
| `external_id` | string | **ha** | 1C dagi kontragent kodi/GUID — upsert kaliti. Sotuvda `customer_external_id` sifatida 1C ga qaytadi |
| `gender` | string | yo'q | Jinsi: `MALE` / `FEMALE` (sinonimlar: `erkak`/`ayol`, `муж`/`жен`, `m`/`f`, `1`/`2`). Kalit yo'q yoki tushunarsiz — o'zgarmaydi |
| `birth_date` | string | yo'q | Tug'ilgan sana `YYYY-MM-DD` (yoki `DD.MM.YYYY`). Kalit yo'q — o'zgarmaydi. O'rniga `age` (yosh, yil) ham yuborish mumkin — taxminiy sana yoziladi |
| `name` | string | **ha** | mijoz nomi / F.I.Sh. Telefonli mijozda ism **global** (bitta telefon = bitta hisob, hamma kompaniyada bir xil ism): 1C ismni **o'zgartirib** yuborsa (oldingi yuborganidan farqli) yangi ism hisobga va mijoz bog'langan hamma kompaniyaga tarqaladi; mijoz birinchi marta yuborilganda yoki eski ism qaytarib yuborilganda esa global ism ustun turadi va shu kompaniyadagi qator ham global ismga tenglashtiriladi |
| `phone_number` | string | yo'q | telefon (`+998...`) — POS da mijozni qidirish uchun |
| `phone_number1` | string | yo'q | **qo'shimcha (ikkinchi) telefon** — faqat aloqa uchun: mobil hisobga bog'lanmaydi, kassada qidiruvda ishlatilmaydi. Kalit yo'q — o'zgarmaydi; `""` — tozalanadi. `GET /customers/`, `/sync/catalog` javobida va `add_client`/`edit_client` so'rovida `phone_number1` bo'lib qaytadi |
| `address` | string | yo'q | mijoz manzili; berilsa saqlanadi va 1C ga qayta yuborishda ishlatiladi |
| `card_number` | string | yo'q | chegirma/lo'yallik kartasi raqami — POS da karta skanerlashda qidiriladi (unikal) |
| `is_supplier` | bool | yo'q | **Ta'minotchi**: mijoz kompaniyaga mahsulot ham yetkazib beradi. Kompaniyaga xos bayroq (`customers.is_supplier`) — A da ta'minotchi, B da oddiy mijoz bo'lishi mumkin; global hisob roliga tegmaydi. Xaridor sifatida hamma narsa avvalgidek (kassada sotib oladi, qarz, kashbek). Balansni 1C boshqaradi: `balance`/`balances` musbat — kompaniya ta'minotchiga qarzdor, manfiy — ta'minotchi kompaniyaga. Kalit yo'q — o'zgarmaydi (yangi mijozda `false`). `true/false`, `1/0`, `"ha"/"yo'q"` qabul qilinadi. Kassa katalogida (`/sync/catalog`) va `GET /customers/` javobida `is_supplier` bo'lib qaytadi; admin paneldan yaratilgan/tahrirlangan mijozda `add_client`/`edit_client` so'roviga ham qo'shiladi |
| `balance` | money | yo'q | 1C dagi UZS saldo (eski usul, ishlashda davom etadi): manfiy = mijoz qarzdor. **Yuborilsa TezSavdo balansini to'liq qayta yozadi.** `""` yoki `null` — berilmagan deb olinadi: mijoz qabul qilinadi, balans **o'zgarmaydi** (xato emas). `"600 000"`, `"600,000"` kabi yozuvlar ham o'qiladi (0.2 `money`) |
| `balances` | obyekt | yo'q | **Dinamik multivalyuta balanslar**: `{"UZS": -250000, "USD": 120.5, "EUR": 40}` — kalit istalgan valyuta kodi (2-10 belgi, harf/raqam/_, katta harfda tavsiya etiladi). Har valyuta alohida saqlanadi va upsert qilinadi; yangi valyuta uchun hech narsa sozlash shart emas. `UZS` kaliti yuborilsa asosiy `balance` ham shu qiymatga tenglashtiriladi. Summasi `""`/`null` bo'lgan valyuta o'tkazib yuboriladi (mavjud qoldiq o'zgarmaydi). Noto'g'ri kod/summa `errors[]` ga tushadi |
| `kind` | string | yo'q | `INDIVIDUAL` (jismoniy) yoki `CORPORATE` (yuridik). Telefon bo'lsa global mobil hisobning turi — **hamma kompaniyada bir xil**. Ism kabi: hisob faqat shu kompaniyaniki bo'lsa yoki 1C turni **o'zgartirib** yuborsa (oldingi yuborganidan farqli) — qo'llanadi va mijoz bog'langan hamma kompaniya kassalariga yetkaziladi; birinchi yuborish yoki eski turni qaytarish — global tur ustun. Berilmasa o'zgarmaydi |
| `role` | string | yo'q | `HEAD` / `MANAGER` / `STAFF` — korporativ mijoz xodimining kompaniyadagi lavozimi (kompaniya bog'lanishida saqlanadi). `CUSTOMER` / `COURIER` / `SUPPLIER` ham qabul qilinadi — global mobil hisob roli. Boshqa qiymat `warnings[]` ga tushadi |
| `parent_external_id` | string | yo'q | Korporativ xodim bog'langan **ota-mijozning 1C kodi** (`external_id`). Shu kompaniya bazasidan topilib, kompaniya bog'lanishiga `parent_customer_id` sifatida yoziladi. `""` — bog'lanishni tozalaydi; topilmasa `warnings[]` |
| `is_active` | bool | yo'q | `true` — kompaniyadagi bog'lanish faol; `false` — `INACTIVE` (mijoz shu kompaniyada faol emas; global hisob bloklanmaydi, boshqa kompaniyalardagi bog'lanishlariga tegilmaydi). Berilmasa o'zgarmaydi |
| `company_id` | id | yo'q | faqat SUPERADMIN token uchun |
| `tiers` | list | TIERED | pog'onalar: `[{"min_qty": <son>, "price": <money>}, …]` — `min_qty` shu miqdordan boshlab (o'lchov birligida: kg tovar uchun kg), `price` bir dona narxi so'mda. Berilsa to'liq almashtiriladi; kichikdan katta qilib saqlanadi |

**Global mobil hisob:** `phone_number` berilgan har bir mijoz uchun markaziy bazada `customer_accounts` yozuvi va shu kompaniyaga `customer_company_links` bog'lanishi avtomatik yaratiladi/yangilanadi. Shuning uchun 1C dan yuklangan mijoz darhol mobil ilovaga kira oladi va admin panelning **Mijozlar** ro'yxatida global hisob belgilari bilan ko'rinadi. Telefon o'zgarsa bog'lanish yangi raqamga o'tadi; qayta sync dublikat yaratmaydi.

**Teskari yo'nalish:** admin panelda yangi mijoz qo'shilganda, kompaniyaning 1C hisobi (`companies.onec_login` / `onec_password`) sozlangan bo'lsa, mijoz `hs/api/Orders/add_client` orqali 1C da ham ochiladi. So'rov **Basic auth** bilan kompaniyaning 1C logini/paroli yordamida yuboriladi (kassa dasturidagi kabi); kompaniya hisobi bo'sh bo'lsa — foydalanuvchining shaxsiy 1C logini ishlatiladi. So'rovga `name`, `phone_number`, `address`, `comment`, `qr_kod` va `kind` (INDIVIDUAL/CORPORATE), `role` (korporativda HEAD, oddiy mijozda CUSTOMER yoki biriktirilganda tanlangan lavozim), `is_active`, `card_number` va ota-korporativ mijoz bo'lsa `parent_external_id` kalitlari ham qo'shiladi. 1C `{"error":"Bu kontragent mavjud!","message":"exists","external_id":"67"}` ko‘rinishida javob bersa ham kod biriktiriladi (xato emas). Mijoz tahrirlanganda (1C kodi mavjud bo‘lsa) so‘rov `hs/api/Orders/edit_client` ga **PATCH** usulida, bir xil body + `external_id` bilan yuboriladi. Mijoz o‘chirilganda `DELETE .../hs/api/Orders/delete_client` ga `{"external_id": "..."}` yuboriladi; keyin lokal soft-delete va kompaniya bog‘lanishi INACTIVE bo‘ladi. 1C qaytargan `id`/`external_id` avtomatik `external_id` sifatida biriktiriladi — qo'lda kod kiritish shart emas. 1C javob bermasa mijoz lokal bazada saqlanadi va ro'yxatda «1C ga yuborilmagan» deb belgilanadi; keyin mijoz kartasidagi **«1C ga yuborish»** tugmasi bilan qayta yuborish mumkin.

### 2.8 PROMOTION — aksiya

Aksiyalar kassaga sinxronlanadi va savatga **avtomatik** qo'llanadi (kassir qo'l chegirmasidan alohida). Sotuv 1C ga qaytganda har qatorda `promotion_id`, `promotion_name`, `promo_discount` (qatordagi `discount` ning aksiya qismi) va sotuvda `promo_discount` bo'ladi (3.1).

```json
{
  "entity_type": "PROMOTION",
  "items": [
    {
      "external_id": "1C-PROMO-01",
      "name": "Ichimliklarga 10% chegirma",
      "discount_type": "PERCENT",
      "value": 10,
      "product_external_ids": ["76315", "1001"],
      "is_active": true
    },
    {
      "external_id": "1C-PROMO-02",
      "name": "Coca-Cola aksiya narxi",
      "discount_type": "FIXED_PRICE",
      "value": 13000,
      "product_external_ids": ["1001"],
      "branch_external_id": "F-02"
    },
    {
      "external_id": "1C-PROMO-03",
      "name": "Sut 2+1",
      "kind": "BUY_X_GET_Y",
      "buy_qty": 2, "get_qty": 1,
      "product_external_ids": ["2002", "2003"], "mix_and_match": true
    },
    {
      "external_id": "1C-PROMO-04",
      "name": "100 000 dan oshsa 5%",
      "kind": "CART", "scope": "ALL",
      "discount_type": "PERCENT", "value": 5, "min_amount": 100000, "max_discount": 50000,
      "days_of_week": "1,2,3,4,5", "time_from": "09:00", "time_to": "18:00"
    },
    {
      "external_id": "1C-PROMO-05",
      "name": "Nonushta to'plami",
      "kind": "BUNDLE", "value": 25000,
      "product_external_ids": ["3001", "3002", "3003"]
    }
  ]
}
```

**Umumiy kalitlar**

| Kalit | Tip | Majburiy | Izoh |
|---|---|---|---|
| `external_id` | string | **ha** | 1C dagi aksiya kodi/GUID — upsert kaliti |
| `name` | string | **ha** | aksiya nomi (kassada va chekda ko'rinadi; `receipt_text` bo'lsa chekda u) |
| `kind` | enum | yo'q | `PRODUCT` (default) · `BUY_X_GET_Y` · `CART` · `BUNDLE` · `TIERED` — quyida |
| `scope` | enum | yo'q | `PRODUCTS` (default) — `product_external_ids` ro'yxati; `CATEGORIES` — `category_external_ids` kategoriyalaridagi hamma tovar; `ALL` — hamma tovar (CART uchun odatda) |
| `product_external_ids` | list | yo'q | aksiya tovarlari (1C kodlari); `product_ids` (ichki id) ham bo'ladi. **Berilsa ro'yxat to'liq almashtiriladi**, berilmasa tegilmaydi; topilmagan kod `warnings[]` |
| `category_external_ids` | list | yo'q | scope = CATEGORIES uchun kategoriyalar (1C kodlari); `category_ids` ham bo'ladi |
| `discount_type` | enum | yo'q | `PERCENT` (default) — `value` foiz; `AMOUNT` — `value` so'mda ayirma; `FIXED_PRICE` — `value` qat'iy narx (faqat PRODUCT) |
| `value` | money/son | PRODUCT, BUNDLE | qiymat (ma'nosi `discount_type`/`kind` ga bog'liq); CART da chegirma, BUNDLE da to'plam narxi, BUY_X_GET_Y da kerak emas |
| `min_qty` | son | yo'q | PRODUCT: qatorda kamida shuncha dona bo'lsa («3 ta olsang 10%») |
| `max_discount` | money | yo'q | PERCENT chegirmaning so'mdagi yuqori chegarasi (0 = yo'q) |
| `priority` | son | yo'q | bir qatorga bir nechta aksiya to'g'ri kelsa kattasi avval; teng bo'lsa foydaliroq |
| `stackable` | bool | yo'q | `true` — boshqa aksiyalar bilan qo'shilib qo'llanadi; `false` (default) — qatorga eng foydali bittasi |
| `customer_only` | bool | yo'q | faqat mijoz (karta) biriktirilgan sotuvda |
| `days_of_week` | string | yo'q | «1,2,5» — dushanba = 1 … yakshanba = 7; bo'sh = har kuni |
| `time_from`, `time_to` | «HH:MM» | yo'q | kun ichidagi oraliq; bo'sh = butun kun |
| `receipt_text` | string | yo'q | chekdagi matn (bo'sh — nomi) |
| `start_date`, `end_date` | datetime | yo'q | amal qilish muddati |
| `is_active` | bool | yo'q | `false` = to'xtatilgan (kassa katalogiga tushmaydi) |
| `branch_id` / `branch_external_id` | id / string | yo'q | berilsa faqat shu filialda; berilmasa umumiy |
| `company_id` | id | yo'q | faqat SUPERADMIN token uchun |
| `tiers` | list | TIERED | pog'onalar: `[{"min_qty": <son>, "price": <money>}, …]` — `min_qty` shu miqdordan boshlab (o'lchov birligida: kg tovar uchun kg), `price` bir dona narxi so'mda. Berilsa to'liq almashtiriladi; kichikdan katta qilib saqlanadi |

**Turlar**

| `kind` | Qoida | Maxsus kalitlar |
|---|---|---|
| `PRODUCT` | ro'yxatdagi (yoki kategoriya / hamma) tovarga `discount_type`/`value` chegirma | `min_qty` |
| `BUY_X_GET_Y` | «1+1», «2+1», «3 ta olsang 2 taga»: `buy_qty` ta olsa `get_qty` tasi `get_discount_percent` foizga arzon (100 = bepul, default). 2+1 → `buy_qty` 2, `get_qty` 1; «3 ta olsang 2 taga» ham 2+1. Bir tovar bo'yicha; `mix_and_match: true` — ro'yxatdagi turli tovarlar birga sanaladi, eng arzonlari bepul | `buy_qty`*, `get_qty`*, `get_discount_percent`, `max_uses` (bir chekda necha marta, 0 = cheksiz), `mix_and_match` |
| `CART` | savat summasi (aksiya tovarlari bo'yicha, `scope: ALL` bo'lsa butun savat) ≥ `min_amount` bo'lsa: `PERCENT`/`AMOUNT` `value` chegirma (`max_discount` bilan chegaralab) va/yoki sovg'a — `gift_product_external_id` tovari savatda bo'lsa `gift_qty` donasi bepul | `min_amount`*, `value` yoki sovg'a, `gift_product_external_id` / `gift_product_id`, `gift_qty` |
| `BUNDLE` | ro'yxatdagi tovarlar to'plami — har biridan kamida 1 ta savatda bo'lsa, to'plam `value` narxda (necha to'plam sig'sa shuncha) | `value`* = to'plam narxi, faqat `scope: PRODUCTS` |
| `TIERED` | **pog'onali narx**: miqdorga mos eng katta pog'ona olinadi, BIR DONA (kg) narxi shu pog'onadan. Masalan 1 kg → 12 000, 2 kg dan → 10 000, 3 kg dan → 8 000 | `tiers`* = `[{"min_qty": 1, "price": 12000}, {"min_qty": 2, "price": 10000}]` (kamida 1 ta; `min_qty` o'sgani sari narx PASAYISHI shart; birinchi pog'ona 1 dan; ko'pi 100 ta) |

Qoidalar:
- mavjud aksiya `tiers` maydonisiz yangilanishi mumkin — TIERED bo'lsa avvalgi pog'onalari saqlanib qoladi
  (pog'onalarni almashtirish uchun `tiers` yuboring); yangi TIERED aksiyada `tiers` majburiy;
- noto'g'ri qoida (`BUY_X_GET_Y` da `buy_qty`/`get_qty` yo'q, `CART` da `min_amount` yo'q, PERCENT > 100, `TIERED` da pog'ona yo'q / narx o'sib boradi …) — element `errors[]` ga tushadi, yozilmaydi; `errors[]`/`problems[]` dagi sabab o'zbekcha, `errors_raw` da asl texnik matn qoladi;
- kassa avval `priority` bo'yicha, keyin foydaliroq aksiyani qo'llaydi; `stackable` bo'lmagan aksiyalar bir qatorga birga tushmaydi; qo'lda chegirma aksiyadan keyingi summaga beriladi;
- aksiya chegirmasi tovarning `min_price` chegarasiga bog'liq emas (rahbariyat bergan), kassir chegirmasi esa avvalgidek chegaralanadi — istisno: 1C tannarxidan past sotishni taqiqlagan kirim (`STOCK` → `allow_below_cost: false`, 2.6.0) — unda aksiya ham qatorni tannarxdan pastga tushira olmaydi, kassa sotuvni yakunlamaydi;
- eski tanadagi aksiya (`kind` siz) aynan avvalgidek: `PRODUCT` + `PRODUCTS`.

**Misollar** (to'liq galereya — admin panel → API hujjatlari → `from-1c` → Turlar → PROMOTION, 17 ta misol, har biri «Sinab ko'rish» bilan):

| Aksiya | Tana (items[0]) | Kassada |
|---|---|---|
| Tovarga 10% | `{"external_id":"P1","name":"Cola 10%","discount_type":"PERCENT","value":10,"product_external_ids":["1001"]}` | har donasiga 10% |
| 1+1 | `{"external_id":"P5","name":"Sut 1+1","kind":"BUY_X_GET_Y","buy_qty":1,"get_qty":1,"product_external_ids":["2002"]}` | 2 ta sut — 1 tasi bepul |
| 2+1 aralash | `{"external_id":"P7","name":"2+1","kind":"BUY_X_GET_Y","buy_qty":2,"get_qty":1,"mix_and_match":true,"max_uses":2,"product_external_ids":["2002","2003"]}` | 3 ta (aralash) — eng arzoni bepul, chekda 2 martagacha |
| Savat ≥ 100 000 → 5% | `{"external_id":"P11","name":"100k 5%","kind":"CART","scope":"ALL","discount_type":"PERCENT","value":5,"min_amount":100000,"max_discount":50000}` | chek 100 000 dan oshsa 5% (maks 50 000) |
| Savat ≥ 200 000 → sovg'a | `{"external_id":"P12","name":"Non sovg'a","kind":"CART","scope":"PRODUCTS","min_amount":200000,"gift_product_external_id":"3001","gift_qty":1,"product_external_ids":["1001","1002"]}` | savatda non bo'lsa 1 tasi bepul |
| To'plam | `{"external_id":"P13","name":"Nonushta","kind":"BUNDLE","value":25000,"product_external_ids":["3001","3002","3003"]}` | uchalasi birga — 25 000 |
| Muddat va mijoz | `{"external_id":"P14","name":"Mijozga 20%","discount_type":"PERCENT","value":20,"customer_only":true,"start_date":"2026-10-01","end_date":"2026-10-31T23:59:59","product_external_ids":["1001"]}` | faqat oktabrda, mijoz tanlanganda |
| Pog'onali narx | `{"external_id":"P15","name":"Kartoshka pog'onali","kind":"TIERED","tiers":[{"min_qty":1,"price":12000},{"min_qty":2,"price":10000},{"min_qty":3,"price":8000},{"min_qty":10,"price":5000}],"product_external_ids":["4001"]}` | 1 kg — 12 000; 2 kg — 10 000 dan; 3 kg — 8 000 dan; 10 kg — 5 000 dan |

`start_date` / `end_date` — ISO 8601 sana yoki sana-vaqt (`"2026-10-01"`, `"2026-10-31T23:59:59"`); `""`/`null` — muddat olib tashlanadi; noto'g'ri format — element `errors[]`.

**To'xtatish** — `"is_active": false` bilan POST: aksiya saqlanadi, kassaga tushmaydi (qayta `true` — yana ishlaydi).

**O'chirish — `DELETE /api/v1/sync/from-1c`**, item'da faqat `external_id`:

```json
DELETE /api/v1/sync/from-1c
{
  "entity_type": "PROMOTION",
  "items": [{"external_id": "1C-PROMO-01"}, {"external_id": "1C-PROMO-05"}]
}
```

- bazadan hech narsa o'chirilmaydi: yozuv `deleted_at` bilan belgilanadi — admin panel, `GET /promotions` va to'liq katalogda ko'rinmaydi, kassalar delta sync'da tombstone sifatida olib, aksiyani olib tashlaydi; `is_active` tegilmaydi;
- sotuvlardagi `promotion_id`, `promotion_name`, `promo_discount` tarixi saqlanadi;
- o'sha `external_id` bilan qayta POST kelsa aksiya avvalgi holatida tiklanadi (javobda `warnings[]`: `restored (was deleted)`);
- topilmagan yoki allaqachon o'chirilgan aksiya `errors[]` ga tushadi (takror DELETE zararsiz); boshqa kompaniyaning aksiyasi o'chirilmaydi; javob POST bilan bir xil (`updated` — o'chirilganlar soni).

### 2.9 CASHBOX — kassa

```json
{
  "entity_type": "CASHBOX",
  "items": [
    {
      "external_id": "1C-KASSA-01",
      "name": "Kassa 1",
      "is_active": true
    },
    {
      "external_id": "1C-KASSA-02",
      "name": "Kassa 2",
      "branch_id": 2,
      "is_active": true
    }
  ]
}
```

| Kalit | Tip | Majburiy | Izoh |
|---|---|---|---|
| `external_id` | string | **ha** | 1C kassa kodi/GUID — upsert kaliti |
| `name` | string | **ha** | kassa nomi |
| `branch_id` | id | yo'q | **berilmasa token egasining filiali avtomatik olinadi**; berilsa mavjudligi va o'z kompaniyaga tegishliligi tekshiriladi |
| `is_active` | bool | yo'q | `false` = kassa vaqtincha o'chirilgan |
| `branch_external_id` | string | yo'q | kassaning filiali — **1C kodi** bilan (o'qishdagi `branch-data/{kod}` kabi); `branch_id` (ichki raqam) o'rniga yoki u bilan birga. Berilmasa — token filiali |

Kassa filialga biriktirilgan bo'lishi kerak: kassa dasturi sotuvni faqat o'z filialidagi kassa bilan yuboradi, **boshqa filial kassasi** bilan kelgan sotuv/qaytarish backend tomonidan `400` bilan rad etiladi (`cashbox 7 (Naqd pul) belongs to branch 1 (Асосий филиал), but the sale is for branch 2 (Oqtepa filial)`). Filialsiz kassa (`branch_id` NULL) hamma filial uchun ochiq.

Kassa token egasining kompaniyasi/filialiga avtomatik bog'lanadi (WAREHOUSE bilan bir xil qoida). O'chirilgan kassa 1C qayta yuborsa tiklanadi.

Ixtiyoriy `currency` (2026-11-21) — kassa valyutasi (`USD`, `EUR` …): valyutadagi pul alohida kassada yuritilsa. Bo'sh yoki
`UZS` — belgilanmagan (so'm, avvalgidek); kalit yuborilmasa mavjud qiymat o'zgarmaydi. Tafsilot — `MULTI_CURRENCY.md` 3-bo'lim.

### 2.9a CURRENCY_RATE — valyuta kursi (2026-11-21)

Valyutada savdo uchun kurslar — tovar va narx kabi shu endpointdan yuklanadi. To'liq tavsif: `MULTI_CURRENCY.md`.

```json
{
  "entity_type": "CURRENCY_RATE",
  "items": [
    {"currency": "USD", "rate": 12850.5, "date": "2026-11-21"},
    {"currency": "EUR", "rate": 14100},
    {"currency": "RUB", "rate": 14200, "multiplier": 100},
    {"currency": "USD", "rate": 12900, "branch_external_id": "F-02"}
  ]
}
```

| Kalit | Tip | Majburiy | Izoh |
|---|---|---|---|
| `currency` | string | **ha** | valyuta kodi: `USD`, `EUR`, `RUB` … (`UZS` ga kurs berilmaydi) |
| `rate` | son | **ha** | **1 birlik valyuta necha so'm**, 0 dan katta (6 kasrgacha) |
| `multiplier` | son | yo'q | 1C «kratnost»: kurs shuncha birlik uchun berilgan (100 RUB = 14 200 → 142) |
| `date` | sana / vaqt | yo'q | qachondan amal qiladi; berilmasa — hozirdan. Kelajak sana o'sha paytda kuchga kiradi |
| `branch_external_id` / `branch_id` | — | yo'q | faqat shu filial uchun; berilmasa — kompaniyaning hamma filiali |
| `name`, `external_id` | string | yo'q | valyuta nomi; 1C yozuv kodi (berilsa qayta yuborish shu qatorni yangilaydi) |

Qayta yuborish xavfsiz (dublikat chiqmaydi): `external_id`, bo'lmasa (valyuta, filial, sana) bo'yicha yangilanadi. Kurs
yuklangach filialda valyutada savdo admin panelda yoqiladi (**Valyuta kurslari** yoki **Filiallar**); kursiz yoqib
bo'lmaydi. Sinov rejimi (`dry_run`) qo'llanadi.

### 2.10 BRANCH — filial

Filialni 1C o'zi ham yaratishi/yangilashi mumkin (yoki admin panelda filial ochib, unga "1C kodi" kiritiladi — natija bir xil).

```json
{
  "entity_type": "BRANCH",
  "items": [
    { "external_id": "F-01", "name": "Chilonzor filiali" },
    { "external_id": "F-02", "name": "Yunusobod filiali" }
  ]
}
```

| Kalit | Tip | Majburiy | Izoh |
|---|---|---|---|
| `external_id` | string | **ha** | 1C dagi filial kodi/GUID — upsert kaliti. Sotuv 1C ga qaytganda `branch_external_id` sifatida shu qaytadi |
| `name` | string | **ha** | filial nomi |
| `company_id` | id | yo'q | faqat SUPERADMIN token uchun; oddiy tokenlarda avtomatik |
| `latitude`, `longitude` | son | yo'q | **Joylashuv** (WGS84, 7 xonagacha) — 2026-10-29. Ikkala kalit birga: yuborilsa yoziladi, ikkalasi `null`/`""` — olib tashlanadi, kalit yo'q — o'zgarmaydi (admin panelda xaritadan belgilangani saqlanadi). Son bo'lmasa yoki diapazondan chiqsa (`±90`, `±180`) qator `errors[]` ga tushadi. Mijoz ilovasi `/mobile/companies/{id}/branches` da oladi |

Filial token kompaniyasiga bog'lanadi; boshqa kompaniya filialini o'zgartirishga urinish `errors[]` ga tushadi.

### 2.11 Muhim semantika

- **Tavsiya etilgan yuborish tartibi** (bog'lamlar topilishi uchun): `CATEGORY` → `BRAND` → `WAREHOUSE` → `CASHBOX` → `PRODUCT` → `PRICE` → `SHELF_LIFE` → `STOCK` → `CUSTOMER` → `PROMOTION`;
- Bitta so'rovda tavsiya: **≤ 1000 element** (PRODUCT/PRICE/STOCK/CUSTOMER bulk rejimda yoziladi — 500 talik paket ~1 sekundda qabul qilinadi);
- TezSavdo da o'chirilgan yozuv 1C dan qayta kelsa — **avtomatik tiklanadi** (1C katalogning yagona manbai);
- Narx/tovar yangilanganda POS keshlari avtomatik tozalanadi;
- POS lar yangilanishni `GET /api/v1/sync/catalog` (delta sync) orqali o'zi oladi — 1C bunga aralashmaydi.

Test uchun curl (to'liq):

```bash
TOKEN="eyJhbGciOi..."   # 1.1 dan olingan access_token

curl -s -X POST https://SERVER/api/v1/sync/from-1c \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "entity_type": "PRODUCT",
    "items": [
      {
        "external_id": "1C-P-100",
        "name": "Coca-Cola 1.5L",
        "barcodes": ["5449000000996"],
        "unit": "dona",
        "vat_rate": 12,
        "is_marked": false,
        "is_weighted": false,
        "is_active": true
      }
    ]
  }'
```

### 2.12 SALE_CANCEL — sotuvni bekor qilish (storno)

Adashib urilgan sotuv uchun. **Sotuv o'chirilmaydi**: holati `CANCELLED` bo'ladi, qachon/kim/nega yoziladi; tovar omborga qaytadi; mijozning shu sotuvdan qolgan qarzi yopiladi; hisobotlarga kirmaydi. Naqd/karta pulini kassir mijozga qaytaradi — javobda `reversed_payments` sifatida ko'rsatiladi. Ikki yo'l, tana bir xil:

```
POST  /api/v1/sync/from-1c   { "entity_type": "SALE_CANCEL", "items": [ <sotuv>, <sotuv> ] }
PATCH /api/v1/sync/from-1c   ← xuddi shu (qayta yuborish)
POST  /api/v1/sales/{id}/cancel   ← bitta sotuv, kassa/panel uchun (2.12.1)
```

```json
{
  "entity_type": "SALE_CANCEL",
  "items": [
    {
      "external_id": "SALE-7821",
      "branch_external_id": "3",
      "reason": "Кассир хато урган",
      "cancelled_at": "2026-09-08T11:42:00",
      "onec_document_id": "СТ-000012"
    }
  ]
}
```

| Kalit | Majburiy | Izoh |
|---|---|---|
| `external_id` | **ha*** | sotuvning POS raqami — `GET /api/v1/sales/` da `external_id` (*yoki `sale_id` — TezSavdo `id` si) |
| `branch_external_id` | yo'q, tavsiya | sotuv shu filialniki bo'lishi tekshiriladi; mos kelmasa xato, sotuv o'zgarmaydi |
| `reason` | yo'q | sabab, admin panel, jurnal va kassada ko'rinadi (≤ 500 belgi) |
| `cancelled_at` | yo'q | bo'lmasa server vaqti; ISO 8601 |
| `onec_document_id` | yo'q | 1C dagi storno hujjati raqami, sotuvga yoziladi |

Javob (`sales[]` faqat SALE_CANCEL da keladi):

```json
{
  "entity_type": "SALE_CANCEL",
  "processed": 1, "created": 0, "updated": 1, "errors": [],
  "sales": [
    {
      "id": 7821, "external_id": "SALE-7821",
      "status": "CANCELLED",
      "cancelled_at": "2026-09-08T11:42:00", "cancelled_by": "1C",
      "cancel_reason": "Кассир хато урган",
      "fiscal_status": "NOT_REQUIRED", "onec_document_id": "СТ-000012",
      "already_cancelled": false,
      "restored_stocks": [
        { "product_id": 1250, "product_external_id": "1732",
          "warehouse_id": 4, "warehouse_external_id": "003",
          "quantity": "1.870", "new_quantity": "14.370" }
      ],
      "reversed_payments": [
        { "payment_type": "CASH", "amount": "160000.00",
          "cashbox_id": 6, "cashbox_external_id": "K-01" }
      ],
      "customer_debt_reversed": "0.00"
    }
  ]
}
```

Qoidalar:
- **idempotent**: o'sha sotuv qayta kelsa hech narsa o'zgarmaydi — `updated` oshmaydi, `sales[]` da `already_cancelled: true`. Timeout'dan keyin bemalol qayta yuboring;
- **qaytarish hujjati bor** (`RETURNED` / `PARTIAL_RETURN`) sotuv bekor qilinmaydi — `errors[]`: `SALE-7900: qaytarish hujjati bor (PARTIAL_RETURN), bekor qilib bo'lmaydi`;
- boshqa xatolar ham `errors[]` da, qolgan sotuvlar bajariladi: `SALE-9999: topilmadi`, `SALE-8001: sotuv '16' filialniki, '3' emas`, `...: sotuv boshqa kompaniyaniki`, `...: cancelled_at noto'g'ri format`;
- ombor tarixida (`stock_movements`) har tovar uchun `SALE_CANCEL` qatori, hujjat raqami — sotuvning `external_id` si; `stocks[].new_quantity` — qaytgandan keyingi qoldiq;
- mijoz balansida `CORRECTION` qatori (`customer_debt_reversed` summasiga); to'lov qatorlari `CANCELLED` bo'ladi, o'chirilmaydi;
- **bonus** (2026-11-09): sotuvda bonus bilan to'langan qism mijoz bonus balansiga avtomatik qaytadi — javobda `bonus_refunded` (kassir qaytarmaydi; `reversed_payments[]` dagi `BONUS` qatori shu), shu sotuvdan hisoblangan kashbek qaytarib olinadi — `bonus_revoked` (mijoz uni sarflab bo'lgan bo'lsa, balansdagi qismi). Ikkisi ham `BONUS` navbatida `CORRECTION` bo'lib keladi (`CBX-<sotuv>` / `CBV-<sotuv>`), `CANCEL` konvertida ham `bonus_refunded`/`bonus_revoked` bor;
- markirovka kodlari yana `IN_STOCK`;
- **fiskal chek** (`fiscal_status: "DONE"`) TezSavdo tomonidan bekor qilinmaydi — buni 1C yoki kassa fiskal moduli qiladi;
- 1C dan kelgan bekor qilish 1C ga **qaytarib yuborilmaydi**. Kassa yoki admin paneldan qilingan bekor qilish esa B yo'nalishda `operation: "CANCEL"` bo'lib boradi (3.1.1);
- kassalar keyingi sinxronizatsiyada sotuvni `CANCELLED` holatida ko'radi (jurnalda «Bekor qilingan», hisobotdan chiqadi) va yangi qoldiqni oladi.

#### 2.12.1 Bitta sotuv — `POST /api/v1/sales/{id}/cancel`

Kassa dasturi va admin panel uchun. Tana ixtiyoriy: `{ "reason": "...", "cancelled_at": "...", "onec_document_id": "..." }`. Javob — yuqoridagi `sales[]` elementining o'zi. Huquqlar: kassir/sotuvchi faqat **o'z** sotuvini, sotuvdan `SALE_CANCEL_WINDOW_MINUTES` (standart 30) daqiqa ichida (`403`); menejer/admin — kompaniyasidagi istalgan sotuvni. Qaytarish hujjati bor sotuv — `400`. Admin panelda sotuv sahifasida «Sotuvni bekor qilish» tugmasi (ADMIN/SUPERADMIN).

### 2.12b SALE_DELETE — sotuvni o'chirish

Stornodan **alohida** amal (2026-12-08). O'chirish = storno + «O'chirilgan» belgisi; **bazadan hech narsa yo'qolmaydi**:

- sotuv hali bekor qilinmagan bo'lsa — bekor qilinadi (2.12 dagi hamma narsa: tovar omborga qaytadi, mijoz qarzi
  yopiladi, to'lov qatorlari `CANCELLED`, bonus tuzatiladi);
- avval bekor qilingan bo'lsa — ombor va pul **ikkinchi marta qaytmaydi**, faqat belgi qo'yiladi;
- sotuvda `removed_at` (qachon), `removed_by` (kim: `1C` yoki foydalanuvchi), `remove_reason` (nega) to'ladi;
- **yangi holat qo'shilmagan**: `status` — `CANCELLED` bo'lib qoladi; o'chirilganini `removed_at` (bo'sh emas)
  ko'rsatadi. Admin panelda sotuv «O'CHIRILGAN» bo'lib ko'rinadi, hisobotlarga kirmaydi.

```
POST   /api/v1/sync/from-1c   { "entity_type": "SALE_DELETE", "items": [ <sotuv>, <sotuv> ] }
DELETE /api/v1/sync/from-1c   { "entity_type": "SALE",        "items": [ <sotuv>, <sotuv> ] }   ← xuddi shu
POST   /api/v1/sales/{id}/delete   ← bitta sotuv, panel / API uchun (faqat ADMIN / SUPERADMIN)
```

Ikki yo'l **aynan bir xil** ishlaydi (o'sha qoidalar, o'sha javob) — qaysi biri qulay bo'lsa: `POST` da tur nomi
`SALE_DELETE`, `DELETE` usulida — `SALE`. `items[]` ikkalasida bir xil.

```json
{
  "entity_type": "SALE_DELETE",
  "items": [
    { "external_id": "SALE-7821", "branch_external_id": "3", "reason": "Sinov sotuvi",
      "removed_at": "2026-12-08T11:42:00", "onec_document_id": "РТ-000123" }
  ]
}
```

| Kalit | Majburiy | Izoh |
|---|---|---|
| `external_id` | **ha*** | sotuvning POS raqami (*yoki `sale_id`) |
| `branch_external_id` | yo'q, tavsiya | sotuv shu filialniki ekani tekshiriladi |
| `reason` | yo'q | sabab (≤ 500), panelda va tarixda ko'rinadi |
| `removed_at` | yo'q | ISO 8601; berilmasa server vaqti |
| `onec_document_id` | yo'q | 1C hujjat raqami |

Javob — `sales[]`, har element 2.12 dagi bekor qilish natijasi + o'chirish belgisi:

```json
{
  "entity_type": "SALE_DELETE", "processed": 1, "created": 0, "updated": 1, "errors": [],
  "sales": [
    {
      "id": 7821, "external_id": "SALE-7821", "status": "CANCELLED",
      "cancelled_at": "2026-12-08T11:42:00", "cancelled_by": "1C", "cancel_reason": "O'chirildi: Sinov sotuvi",
      "removed_at": "2026-12-08T11:42:00", "removed_by": "1C", "remove_reason": "Sinov sotuvi",
      "already_deleted": false, "already_cancelled": false,
      "restored_stocks": [
        { "product_id": 1250, "product_external_id": "1732", "warehouse_id": 4, "warehouse_external_id": "002",
          "quantity": "2.000", "new_quantity": "9.000" }
      ],
      "reversed_payments": [ { "payment_type": "CASH", "amount": "100000.00", "cashbox_external_id": "K-01" } ],
      "customer_debt_reversed": "0.00"
    }
  ]
}
```

Qoidalar:
- **idempotent**: o'sha sotuv qayta kelsa hech narsa o'zgarmaydi — `updated` oshmaydi, `already_deleted: true`;
- avval bekor qilingan sotuvda `already_cancelled: true`, `restored_stocks` / `reversed_payments` bo'sh — ombor
  o'zgarmagan; storno yozuvi (`cancelled_*`) o'z holicha qoladi;
- **qaytarish hujjati bor** (`RETURNED` / `PARTIAL_RETURN`) sotuv ham o'chiriladi — alohida `RETURN_CANCEL` yuborish
  shart emas: faol qaytarishlari **shu amalning o'zida** bekor qilinadi (2.12a dagi qoida: tovar ombordan qayta
  chiqadi, qaytarishda yopilgan qarz tiklanadi), keyin sotuv o'chiriladi. Oxirida ombor va mijoz qarzi sotuvdan
  **oldingi** holatda. Javobdagi `cancelled_returns[]` — bekor qilingan qaytarishlar (har biri 2.12a dagi `returns[]`
  elementi shaklida); qaytarishi bo'lmagan sotuvda bo'sh ro'yxat:

  ```json
  "cancelled_returns": [
    { "id": 301, "external_id": "RET-001", "sale_external_id": "SALE-7821", "sale_status": "CANCELLED",
      "status": "CANCELLED", "cancelled_by": "1C", "cancel_reason": "Sotuv o'chirildi: Sinov sotuvi",
      "removed_stocks": [ { "product_external_id": "1732", "quantity": "1.000", "new_quantity": "8.000" } ],
      "reclaimed_payments": [ { "payment_type": "CASH", "amount": "40000.00" } ],
      "customer_debt_restored": "60000.00" }
  ]
  ```

  Hech narsa yo'qolmaydi: qaytarish `status: "CANCELLED"` bilan qoladi (sabab — «Sotuv o'chirildi: …»), sotuv —
  «O'chirilgan». `reclaimed_payments` (qaytarishda berilgan pul) va `reversed_payments` (sotuv puli) bir-birini
  yopadi — to'liq qaytarilgan sotuvda mijoz bilan hisob-kitob qolmaydi;
- **yo hammasi, yo hech narsa**: qaytarishlardan birining **fiskal cheki chiqqan** bo'lsa (`fiscal_status: "DONE"` —
  TezSavdo fiskal qaytarish chekini ortga qaytara olmaydi) sotuv o'chirilmaydi va boshqa qaytarishlariga ham
  tegilmaydi — `errors[]`: `SALE-7900: qaytarishning fiskal cheki chiqarilgan (RET-002) — sotuvni o'chirib bo'lmaydi`;
- bu faqat 1C ning ikki yo'liga tegishli (`SALE_DELETE`, `DELETE` + `SALE`). Oddiy storno (`SALE_CANCEL`) va panel /
  `POST /api/v1/sales/{id}/delete` qaytarish hujjati bor sotuvni **avvalgidek rad etadi** («avval qaytarishni bekor
  qiling»);
- boshqa xatolar 2.12 dagidek (`topilmadi`, begona filial / kompaniya, `removed_at noto'g'ri format`);
- tarixda iz qoladi: ombor harakati (`SALE_CANCEL`) va mijoz jurnalidagi tuzatish izohida «O'chirildi: <sabab>»;
- sotuvlarni o'qiganda (`GET /branch-data/{kod}/sales`, `GET /sales/`) o'chirilgan sotuv **ko'rinadi**: `status:
  "CANCELLED"` + `removed_at` / `removed_by` / `remove_reason`. Oddiy bekor qilingan sotuvda bu uchtasi `null`;
- fiskal chek TezSavdo tomonidan bekor qilinmaydi; o'chirishni qaytarib bo'lmaydi;
- 1C dan kelgan o'chirish 1C ga **qaytarib yuborilmaydi**. Paneldan / API dan qilingani B yo'nalishda avval
  `operation: "CANCEL"` (3.1.1 — sotuv hali bekor qilinmagan bo'lsa), keyin `operation: "DELETE"` bo'lib boradi (3.1.3).

### 2.12a RETURN_CANCEL — qaytarishni bekor qilish (storno)

Adashib qaytarilgan chek uchun (2026-11-07). **Qaytarish o'chirilmaydi**: holati `CANCELLED` bo'ladi, qachon/kim/nega yoziladi; tovar ombordan **qayta chiqadi** (aynan shu qaytarishda kirgan miqdor); qaytarishda mijoz qarzidan ayirilgan qism (`debt_amount`) yana qarz bo'lib qaytadi; pul bilan qaytarilgan qismni (`paid_amount`) kassir mijozdan qaytarib oladi — javobda `reclaimed_payments`. Bekor qilingan qaytarish hisobotlarga kirmaydi; asl sotuv holati qayta hisoblanadi (faol qaytarish qolmasa `COMPLETED` — keyin sotuvni `SALE_CANCEL` bilan storno qilish ham mumkin). Ikki yo'l, tana bir xil:

```
POST  /api/v1/sync/from-1c   { "entity_type": "RETURN_CANCEL", "items": [ <qaytarish>, <qaytarish> ] }
PATCH /api/v1/sync/from-1c   ← xuddi shu (qayta yuborish)
POST  /api/v1/returns/{id}/cancel   ← bitta qaytarish, kassa/panel uchun (2.12a.1)
```

```json
{
  "entity_type": "RETURN_CANCEL",
  "items": [
    {
      "external_id": "RET-001",
      "branch_external_id": "3",
      "reason": "Кассир адашиб қайтарган",
      "cancelled_at": "2026-11-07T11:42:00",
      "onec_document_id": "СТВ-000012"
    }
  ]
}
```

| Kalit | Majburiy | Izoh |
|---|---|---|
| `external_id` | **ha*** | qaytarishning POS raqami — `GET /api/v1/returns/` da `external_id` (*yoki `return_id` — TezSavdo `id` si) |
| `branch_external_id` | yo'q, tavsiya | asl sotuv shu filialniki bo'lishi tekshiriladi; mos kelmasa xato, qaytarish o'zgarmaydi |
| `reason` | yo'q | sabab, admin panel, jurnal va kassada ko'rinadi (≤ 500 belgi) |
| `cancelled_at` | yo'q | bo'lmasa server vaqti; ISO 8601 |
| `onec_document_id` | yo'q | 1C dagi storno hujjati raqami, qaytarishga yoziladi |

Javob (`returns[]` faqat RETURN_CANCEL da keladi):

```json
{
  "entity_type": "RETURN_CANCEL",
  "processed": 1, "created": 0, "updated": 1, "errors": [],
  "returns": [
    {
      "id": 301, "external_id": "RET-001",
      "sale_id": 7821, "sale_external_id": "SALE-7821", "sale_status": "COMPLETED",
      "status": "CANCELLED",
      "cancelled_at": "2026-11-07T11:42:00", "cancelled_by": "1C",
      "cancel_reason": "Кассир адашиб қайтарган",
      "fiscal_status": "NOT_REQUIRED", "onec_document_id": "СТВ-000012",
      "already_cancelled": false,
      "total_amount": "15000.00",
      "removed_stocks": [
        { "product_id": 1250, "product_external_id": "1732",
          "warehouse_id": 4, "warehouse_external_id": "003",
          "quantity": "1.000", "new_quantity": "13.370" }
      ],
      "reclaimed_payments": [
        { "payment_type": "CASH", "amount": "15000.00",
          "cashbox_id": 6, "cashbox_external_id": "K-01" }
      ],
      "customer_debt_restored": "0.00"
    }
  ]
}
```

Qoidalar:
- **idempotent**: o'sha qaytarish qayta kelsa hech narsa o'zgarmaydi — `updated` oshmaydi, `returns[]` da `already_cancelled: true`;
- **fiskal qaytarish cheki chiqarilgan** (`fiscal_status: "DONE"`) qaytarish bekor qilinmaydi — `errors[]`: `RET-001: fiskal qaytarish cheki chiqarilgan — bekor qilib bo'lmaydi, tovarni yangi chek bilan qayta soting`;
- boshqa xatolar ham `errors[]` da, qolganlari bajariladi: `RET-9999: topilmadi`, `RET-8001: qaytarish '16' filialniki, '3' emas`, `...: qaytarish boshqa kompaniyaniki`;
- ombor tarixida (`stock_movements`) har tovar uchun `RETURN_CANCEL` qatori (minus), hujjat raqami — qaytarishning `external_id` si; `removed_stocks[].new_quantity` — chiqqandan keyingi qoldiq. Ombori yo'q sotuvda harakat bo'lmaydi;
- mijoz balansida manfiy `CORRECTION` qatori (`customer_debt_restored` summasiga, asl sotuvga bog'langan); qaytarishning to'lov qatorlari `CANCELLED` bo'ladi, o'chirilmaydi;
- markirovka: sotuvda boshqa faol qaytarish qolmasa `RETURNED` kodlar yana `SOLD`;
- 1C dan kelgan bekor qilish 1C ga **qaytarib yuborilmaydi**. Kassa yoki admin paneldan qilingan bekor qilish B yo'nalishda `entity_type: "RETURN", operation: "CANCEL"` bo'lib boradi (3.2.1). Pull rejimida (`GET /api/v1/returns/`, `GET /branch-data/{kod}/returns`) qaytarishning `status: "CANCELLED"`, `cancelled_at`, `cancelled_by`, `cancel_reason` maydonlari ko'rinadi;
- kassalar yangi qoldiqni keyingi sinxronizatsiyada oladi.

#### 2.12a.1 Bitta qaytarish — `POST /api/v1/returns/{id}/cancel`

Kassa dasturi va admin panel uchun. Tana ixtiyoriy: `{ "reason": "...", "cancelled_at": "...", "onec_document_id": "...", "supervisor_grant": "..." }`. Javob — yuqoridagi `returns[]` elementining o'zi. Huquqlar qaytarish yaratishdagi kabi: asosiy kassir va rahbarlar o'zi; oddiy kassir — bir martalik rahbar tasdig'i bilan (`supervisor_grant` yoki `X-Supervisor-Grant`, `action: "return"`), aks holda `403`. Fiskal cheki chiqarilgan qaytarish — `400`. Admin panelda «Qaytarishlar» sahifasida va sotuv kartasida «Qaytarishni bekor qilish» (yozish huquqi bor rollar).

### 2.13 SALE_UPDATE — sotuvni tahrirlash (tarix bilan)

Xato urilgan sotuvni bekor qilmasdan to'g'rilash: tovar miqdori/narxi, chegirma, to'lovlar, mijoz, sana. **Hech narsa o'chirilmaydi**: har tahrirda sotuvning oldingi va keyingi to'liq holati `sale_revisions` da qoladi (kim, qachon, nega, nima o'zgargani), sotuvda `revision` raqami oshadi. Ikki yo'l, tana bir xil:

```
POST  /api/v1/sync/from-1c   { "entity_type": "SALE_UPDATE", "items": [ <tahrir>, <tahrir> ] }
PATCH /api/v1/sync/from-1c   ← xuddi shu (qayta yuborish)
PATCH /api/v1/sales/{id}     ← bitta sotuv, kassa/panel uchun (2.13.1)
GET   /api/v1/sales/{id}/history   ← tahrir tarixi
```

```json
{
  "entity_type": "SALE_UPDATE",
  "items": [
    {
      "external_id": "SALE-7821",
      "branch_external_id": "3",
      "revision": 0,
      "reason": "Кассир 2 кг деб урган, аслида 3 кг",
      "items": [
        { "product_external_id": "1732", "quantity": "3.000", "price": "50000", "discount": "0" },
        { "product_external_id": "1001", "quantity": "3",     "price": "3000" }
      ],
      "payments": [
        { "payment_type": "CASH", "amount": "150000", "cashbox_external_id": "K-01" },
        { "payment_type": "DEBT", "amount": "9000" }
      ]
    }
  ]
}
```

| Kalit | Majburiy | Izoh |
|---|---|---|
| `external_id` | **ha*** | sotuvning POS raqami (*yoki `sale_id`) |
| `branch_external_id` | yo'q, tavsiya | sotuv shu filialniki ekani tekshiriladi |
| `revision` | yo'q, tavsiya | kutilgan joriy versiya (GET sotuvdagi `revision`); mos kelmasa tahrir rad etiladi — parallel tahrirdan himoya |
| `reason` | yo'q | sabab, tarixda va panelda ko'rinadi (≤ 500) |
| `items[]` | yo'q | **to'liq** yangi qatorlar: `product_external_id` (yoki `product_id`), `quantity`, `price`, `discount`, `amount` (berilmasa `quantity*price-discount`). Berilsa eski qatorlar almashadi |
| `payments[]` | yo'q | **to'liq** yangi to'lovlar: `payment_type` (`CASH`/`CARD`/`DEBT`…), `amount`, `cashbox_external_id` (yoki `cashbox_id`; berilmasa sotuv kassasi). Yig'indisi jami summaga teng bo'lishi shart. Faqat o'z filial kassasi |
| `discount_amount`, `total_amount` | yo'q | `total_amount` berilsa `Σamount − discount` ga teng bo'lishi shart; berilmasa o'zi hisoblanadi |
| — | — | Kassa yozib qo'yadigan `cash_received` / `change_amount` (qaytim, faqat chek uchun) 1C'ga kirmaydi: `branch-data` sotuvlarida ham, navbat payload'ida ham yo'q; `payments[]` sof summada |
| `customer_external_id` / `customer_id` / `clear_customer: true` | yo'q | mijozni almashtirish yoki olib tashlash |
| `sold_at` | yo'q | ISO 8601 |
| `onec_document_id` | yo'q | 1C hujjat raqami |

`items[]` berilsa har bir qatorda `price > 0` bo'lishi shart; joriy qoldiq
miqdori ham, kirim tarixi ham tekshirilmaydi.

**To'plam (sovg'a to'plami) sotilgan chek ham tahrirlanadi** (2026-12-08): to'plam `items[]` da oddiy qator bo'lib
yuboriladi (o'z kodi, `quantity` — butun son, `price`, `discount`); ichidagi tovarlar yuborilmaydi va tahrirlanmaydi —
server ularni sotuv paytidagi tarkibdan hisoblab, omborda shu farqqa qaytaradi / chiqaradi (`stock_changes[]` da
ko'rinadi). Chekda bo'lmagan to'plam tahrir bilan qo'shilmaydi. Batafsil — `docs/BUNDLES.md` 5.4a.

**Naqd yaxlitlash (2026-12-11):** kassa butun so'm oladi, 1C esa tortma qatorni aniq hisoblaydi —
0,495 kg × 44 900 = 22 225,50, to'lov 22 226. Shu sabab `payments[]` yig'indisi `total_amount` dan
**1 so'mgacha** farq qilsa, tahrir RAD ETILMAYDI: server bitta qatorni (avval `DEBT`, keyin `CASH`,
oxirida oxirgi qator) aniq summaga tuzatadi va farqni **qaytim** sifatida yozadi (`cash_received` —
berilgan summa, `change_amount` — qaytim). 1 so'mdan katta farq avvalgidek `errors[]` ga tushadi.
Takroriy tahrir o'sha holatni beradi — `no_change: true` (qaytim ikki marta qo'shilmaydi).

Faqat yuborilgan maydonlar o'zgaradi. Javob (`sales[]`):

```json
{
  "entity_type": "SALE_UPDATE", "processed": 1, "created": 0, "updated": 1, "errors": [],
  "sales": [
    {
      "id": 7821, "external_id": "SALE-7821", "revision": 1, "no_change": false,
      "changed": ["items", "total_amount", "payments"],
      "edited_at": "2026-09-08T18:40:12", "edited_by": "1C",
      "total_amount": "159000.00", "discount_amount": "0.00",
      "debt_amount": "9000.00", "paid_amount": "150000.00",
      "customer_id": 15, "customer_external_id": "K-0001",
      "stock_changes": [
        { "product_id": 1250, "product_external_id": "1732", "warehouse_id": 4, "warehouse_external_id": "002",
          "delta": "-1.000", "new_quantity": "7.000" }
      ],
      "customer_debt_delta": "0.00",
      "previous_customer_debt_closed": "0.00"
    }
  ]
}
```

Qoidalar:
- **qoldiq** — har tovar bo'yicha faqat farq qo'llanadi (`stock_movements`: `SALE_EDIT`, hujjat — sotuv raqami): miqdor oshsa qo'shimcha chiqim, kamaysa/olib tashlansa qaytim; `stock_changes[].delta` shu farq, `new_quantity` — yangi qoldiq;
- **mijoz qarzi** — shu sotuvdan qolgan qarz yangi holatga keltiriladi (`customer_debt_delta`); mijoz almashsa eskisining qarzi yopiladi (`previous_customer_debt_closed`), yangisiga ochiladi;
- **jami o'zgarib, `payments[]` yuborilmasa**: to'lov bitta bo'lsa u o'zi yangi jamiga moslashadi, ko'p bo'lsa `errors[]`: `payments[] ni ham yuboring`;
- **idempotent**: o'sha holat qayta kelsa hech narsa yozilmaydi — `no_change: true`, `updated` oshmaydi, tarixga yozuv qo'shilmaydi;
- tahrirlanmaydi: bekor qilingan (`CANCELLED`) va qaytarish hujjati bor (`RETURNED`/`PARTIAL_RETURN`) sotuv; eskirgan `revision`; begona filial kassasi; `total_amount` mos kelmasa; yig'indi mos kelmasa — hammasi `errors[]` da, sotuv o'zgarmaydi;
- 1C o'zi tahrirlagan sotuv 1C ga qaytarib yuborilmaydi; kassa/paneldan tahrir B yo'nalishda `operation: "UPDATE"` bo'lib boradi (3.1.2);
- `GET /api/v1/sales/` da tahrirlangan sotuv `revision`, `edited_at`, `edited_by` bilan keladi; kassa jurnalida «Tahrirlangan · vN» belgisi.

Tarix — `GET /api/v1/sales/{id}/history` (eng eskisi birinchi):

```json
[
  { "id": 1, "revision": 1, "changed_at": "2026-09-08T18:40:12", "changed_by": "1C", "source": "1C",
    "reason": "Кассир 2 кг деб урган, аслида 3 кг",
    "diff": { "changed": ["items", "total_amount", "payments"],
              "fields": { "total_amount": { "from": "109000.00", "to": "159000.00" } },
              "items": [ { "product_external_id": "1732",
                           "from": { "quantity": "2.000", "price": "50000.00", "discount": "0.00", "amount": "100000.00" },
                           "to":   { "quantity": "3.000", "price": "50000.00", "discount": "0.00", "amount": "150000.00" } } ],
              "payments": { "from": [ ... ], "to": [ ... ] },
              "stock_changes": [ ... ], "customer_debt_delta": "0.00" },
    "before": { ...sotuvning to'liq oldingi holati... },
    "after":  { ...keyingi holati... } }
]
```

#### 2.13.1 Bitta sotuv — `PATCH /api/v1/sales/{id}`

Tana — yuqoridagi item'ning o'zi (`external_id` siz): `reason`, `revision`, `items`, `payments`, `discount_amount`, `total_amount`, `customer_id`/`customer_external_id`/`clear_customer`, `sold_at`. Javob — `sales[]` elementi. Huquqlar: kassir/sotuvchi faqat **o'z** sotuvini, `SALE_CANCEL_WINDOW_MINUTES` (30) daqiqa ichida; menejer/admin — istalganini. Admin panelda sotuv sahifasida «O'zgarishlar tarixi» bloki.

### 2.14 NO_BARCODE — shtrixsiz tovarlar (MXManager etiketka navbati)

Shtrix-kodi yo'q (yoki etiketkasi kerak) tovarlar ro'yxati **MXManager**'ga. 1C tovar kodlarini yuboradi, MXManager
**«Shtrixsiz tovarlar»** sahifasida ko'rsatadi va istalgan shablon (etiketka yoki A4 varaq) bilan chop etadi.
Bu **bazaga yozilmaydi** — vaqtinchalik navbat (Redis, bo'lmasa xotira): MXManager olib ketgach backenddan o'chadi,
chop etilgach MXManager'dan ham o'chadi. Qoldiq, narx, sotuvga tegmaydi.

```json
POST /api/v1/sync/from-1c
{
  "entity_type": "NO_BARCODE",
  "items": [
    {"external_id": "76315", "quantity": 3},
    {"external_id": "1001", "quantity": 1, "document_id": "NB-2026-0926-01", "branch_external_id": "F-01"},
    {"external_id": "9999", "name": "Yangi tovar (hali yuklanmagan)", "quantity": 2}
  ]
}
```

| Maydon | Majburiy | Izoh |
|---|---|---|
| `external_id` | ha | tovarning 1C kodi (`product_external_id` ham bo'ladi). MXManager olganda `products` jadvalidagi karta (nom, narx, shtrix-kodlar, birlik) shu kod bo'yicha qo'shib beriladi |
| `quantity` | yo'q | nechta etiketka (standart 1, eng ko'pi 500 — ortig'i kesiladi, `warnings[]`) |
| `name` | yo'q | tovar bazada topilmasa shu nom bilan chop etiladi; bazada ham yo'q, nom ham yo'q — `errors[]` |
| `document_id` | yo'q | 1C hujjat raqami — idempotentlik kaliti: o'sha hujjat qayta kelsa kutayotgan yozuv almashadi (`updated`), ikkilanmaydi |
| `branch_external_id` | yo'q | faqat shu filialning MXManager'i ko'rsin; berilmasa kompaniyaning hamma MXManager'lari (birinchi olgani chop etadi) |

Javob: `created` (navbatga qo'shilganlar), `updated` (almashganlar), `warnings[]`, `errors[]`.

**MXManager tomoni** (omborchi/menejer hisobi, label-requests bilan bir xil huquqlar):

| Metod | Yo'l | Nima |
|---|---|---|
| GET | `/api/v1/sync/no-barcode` | Navbat: `items[]` — `id`, `external_id`, `quantity`, `name`, `document_id`, `branch_id`, `created_at`, `product` (products jadvalidagi karta, yo'q bo'lsa null). `branch_id` (default — hisob filiali, `0` — hammasi; filialsiz yozuvlar doim kiradi), `take=true` — olish bilan o'chirish |
| POST | `/api/v1/sync/no-barcode/ack` | `{"ids": [...]}` — olinganlar o'chadi (`removed`, `pending`); takror ack zararsiz. Olish bilan tasdiq orasida 1C o'sha kodni qayta yuborgan bo'lsa yangi nusxa qoladi |

Tartib: avval PRODUCT (va PRICE — narx etiketkada kerak bo'lsa), keyin NO_BARCODE. Olinmagan navbat 30 kundan
keyin (`NO_BARCODE_TTL_S`) o'z-o'zidan yo'qoladi.

### 2.15 Qoldiq analizi — `POST /api/v1/stock-analysis/`

Admin paneldagi **«Qoldiq analizi»** (`/retail-admin/analysis`) bilan bir xil ish, faqat **Excel fayl o'rniga** 1C
qoldiq ro'yxatini JSON bilan yuboradi. Har qator bazadagi tovar bilan solishtiriladi: qoldiq farqi (kamomat /
ortiqcha), sotuv narxi, tannarx, MXIK, shtrix-kodlar, faollik / markirovka / tarozili belgisi, birlik, nom,
kategoriya, PLU. **Bazadagi tovar va qoldiqlar o'zgarmaydi** — faqat analiz saqlanadi. Natija admin panelda
Excel analizlari qatorida **«1C API»** belgisi bilan chiqadi (har qatorda «Izlash» — farqning sababi), 1C o'zi
ham `GET` bilan o'qiy oladi.

```json
POST /api/v1/stock-analysis/
{
  "external_id": "ОСТ-000123",
  "title": "Остатки на 04.10.2026",
  "warehouse_external_id": "1000",
  "counted_at": "2026-10-04T10:54:00+05:00",
  "note": "kunlik sverka",
  "items": [
    {"code": "76315", "name": "Kolbasa Doktorskaya", "qty": 12.48, "barcodes": ["4780012345678"],
     "price": 89000, "cost": 72000, "unit": "kg", "weighted": true, "mxik": "01602001001000000",
     "category": "Kolbasa", "active": true, "marked": false},
    {"code": "129", "name": "PEPSI 0,5 л", "qty": 232, "price": 6900},
    {"code": "777", "name": "Qoldig'i noma'lum tovar"}
  ]
}
```

| Maydon | Majburiy | Izoh |
|---|---|---|
| `items` | ha | qatorlar — **hammasi bitta so'rovda** (100 000 tagacha): ro'yxatda yo'q, bazada qoldig'i bor tovarlar «Faylda yo'q» bo'lib chiqadi, shuning uchun bo'laklab yuborilmaydi |
| `external_id` | yo'q (tavsiya) | 1C hujjat / so'rov raqami — idempotentlik kaliti (pastda) |
| `title` | yo'q | analiz nomi (admin ro'yxatida «Fayl» ustuni); bo'sh — «1C API» |
| `warehouse_external_id` / `warehouse_id` | yo'q | bitta ombor (1C kodi yoki TezSavdo id); ikkalasi bo'sh — kompaniyaning hamma ombori yig'indisi. Topilmasa `404` |
| `counted_at` | yo'q | qoldiq qaysi paytga tegishli (1C hisobot vaqti). «Izlash» shundan keyingi sotuvlarni farqqa qo'shmaydi. Zonasiz — server vaqti; bo'sh — qabul qilingan vaqt |
| `note` | yo'q | izoh (300 belgigacha) |

**Qator kalitlari** (katta-kichik harf farqsiz; noma'lum kalit e'tiborsiz; yuborilmagan maydon bo'yicha solishtirilmaydi):

| Kalit | Boshqa nomlari | Izoh |
|---|---|---|
| `code` | `external_id`, `product_external_id` | tovarning 1C kodi — tovar shu bo'yicha topiladi, bo'lmasa shtrix-kod, bo'lmasa nom (bir ma'noli bo'lsa) |
| `name` | `product_name` | tovar nomi |
| `qty` | `quantity` | 1C qoldig'i; bo'sh — «miqdorsiz» (farq hisoblanmaydi) |
| `barcodes` | `barcode` | ro'yxat yoki vergul bilan matn |
| `price` / `cost` | `cost_price` | sotuv narxi / kirim narxi |
| `unit`, `category`, `parent`, `plu`, `weight` | `mxik_code` (`mxik` uchun) | birlik, kategoriya, ota kategoriya, tarozi PLU, og'irlik |
| `active`, `marked`, `weighted` | `is_active`, `is_marked`, `is_weighted` | true/false, 1/0, «Да»/«Нет» |
| `allow_negative` | `allow_negative` | 2026-11-29: kassa minusga sotish sozlamasi o'chiq bo'lsa ham shu tovar sotiladi |

Excel shablonining sarlavhalari ham kalit bo'ladi («Код», «Товар», «Количество Остаток», «Цена продажи», …) —
1C'dagi tayyor eksportni o'zgartirmasdan yuborsa ham bo'ladi. `code`, `name`, `barcodes` uchalasi ham bo'sh qator
o'tkazib yuboriladi (`summary.skipped`). Hech bir yaroqli qator bo'lmasa — `400`.

Javob (`200`):

```json
{
  "id": 7, "external_id": "ОСТ-000123", "source": "1C API", "title": "Остатки на 04.10.2026",
  "warehouse_id": 1, "warehouse_name": "OMBOR 1000 (ASOSIY)", "counted_at": "2026-10-04T10:54:00",
  "created_at": "2026-10-04T10:55:02", "uploaded_by_name": "1C Integratsiya", "rows_total": 3,
  "summary": {"kinds": {"surplus": 1, "match": 1, "no_qty": 1, "db_only": 214},
              "shortage": 0, "surplus": 1, "shortage_units": "0", "surplus_units": "1",
              "shortage_value": "0.00", "surplus_value": "6900.00", "not_found": 0, "issues": {"price": 1}, "...": "..."},
  "url": "/retail-admin/analysis/7",
  "duplicate": false
}
```

**Idempotentlik:** shu `external_id` bilan qayta yuborilsa yangi analiz yaratilmaydi — ma'lumot (qatorlar, ombor,
`counted_at`) xuddi shu bo'lsa avvalgisi `200` va `"duplicate": true` bilan qaytadi (timeout'dan keyin qayta
yuborish xavfsiz); boshqa ma'lumot bo'lsa — `409`. Yangi sverka — yangi `external_id`.
`external_id` siz har so'rov — yangi analiz.

**Natijani o'qish:**

| Metod | Yo'l | Nima |
|---|---|---|
| GET | `/api/v1/stock-analysis/` | analizlar (yangi → eski), xulosasi bilan: `external_id`, `source` (`1C_API` / `EXCEL`), `limit`, `offset` |
| GET | `/api/v1/stock-analysis/{id}` | bitta analiz — xulosa |
| GET | `/api/v1/stock-analysis/{id}/rows` | qatorlar: `code`, `name`, `kind` (`shortage` · `surplus` · `match` · `no_qty` · `not_found` · `db_only`), `file_qty` (1C), `db_qty` (baza), `diff` (1C − baza), narxlar, `diff_value`, `issues[]`. Filtr: `kind` (vergul bilan bir nechta), `issue`, `q`; `limit` (≤ 5000), `offset`. Tartib — farq qiymati bo'yicha |

**Huquq** — admin panelning «Qoldiq analizi» bo'limi bilan bir xil: yuborish — `ADMIN`, `SUPERADMIN`, `WAREHOUSE`
(foydalanuvchiga bo'lim «faqat ko'rish» qilib cheklangan bo'lsa — `403`); o'qish — bo'limni ko'radigan rollar
(menejer, CEO, supervayzer, merchandayzer ham). Tokeni — 1-bo'limdagi bilan bir xil.

---

### 2.16 SALE — 1C'dan sotuv importi (tarixiy)

1C'da allaqachon bo'lgan sotuvlarni TezSavdo bazasiga ko'chirish uchun. Sotuvlar
hisobot va analitikada ko'rinadi; `external_id` bo'yicha idempotent — qayta
yuborilgan sotuv dublikat bo'lmaydi.

**Sotuv tekshiruvi (barcha manbalar uchun):** har bir qatorda `price > 0`
bo'lishi shart. Narx yuklanmagan tovar sotuvni `errors[]` bilan rad etadi.
Joriy qoldiq miqdori ham, kirim tarixi ham tekshirilmaydi: narxi belgilangan
tovar qoldiq 0 yoki minus bo'lsa ham sotilaveradi.

**Qoldiq — `apply_stock` (so'rov darajasida, 1C o'zi boshqaradi):**

| Qiymat | Natija |
|---|---|
| `false` (standart) | Sotuv faqat tarix uchun yoziladi, **qoldiqqa tegilmaydi** — 1C qoldiqni alohida STOCK bilan yuboradi (ikki marta hisoblanishdan himoya) |
| `true` | Qoldiq shu sotuvlar bilan kamayadi (SALE harakati yoziladi); `warehouse_external_id` majburiy |

**Misol (POST `/api/v1/sync/from-1c`):**

```json
{
  "entity_type": "SALE",
  "apply_stock": false,
  "items": [
    {
      "external_id": "1C-SALE-000123",
      "branch_external_id": "F-01",
      "cashbox_external_id": "K-01",
      "warehouse_external_id": "O-01",
      "customer_external_id": "1C-MIJ-77",
      "cashier_1c_id": 45,
      "sold_at": "2026-08-01T14:32:00",
      "discount_amount": 0,
      "items": [
        {"product_external_id": "1732", "quantity": "2.000", "price": "100000"},
        {"product_external_id": "1001", "quantity": "1", "price": "50000"}
      ],
      "payments": [{"payment_type": "CASH", "amount": "250000"}]
    }
  ]
}
```

Kalitlar: `external_id` (majburiy), `branch_external_id`, `cashbox_external_id`,
`warehouse_external_id`, `customer_external_id`, `cashier_1c_id` (foydalanuvchining
«1C ID» si — kassirni biriktirish; yoki ichki `cashier_id`), `sold_at`,
`total_amount`/`total`, `discount_amount`/`discount`, `items[]`
(`product_external_id`, `quantity`, `price`, `discount?`, `amount?`),
`payments[]` (`payment_type`, `amount`, `cashbox_external_id?`), `marking_codes[]`.

Xulq: import qilingan sotuv **1C navbatiga qo'yilmaydi** va `synced_to_1c=true` —
1C'ga qaytarib yuborilmaydi; fiskal chek kutilmaydi; `sold_at` tarix tartibini
saqlaydi. Kassir `cashier_1c_id` bilan biriktiriladi (foydalanuvchining «1C ID» si;
berilmasa kassir bo'sh qoladi, aniq berilib topilmasa shu sotuv `errors[]` ga
tushadi) — shundan keyin u hisobotlarda «kim sotgan» kesimida ko'rinadi. Admin
panelda bunday sotuvlar **«Manba: 1C import»** belgisi bilan ko'rinadi va sotuvlar
ro'yxati/davr filtrlari `sold_at` (haqiqiy sotuv vaqti) bo'yicha ishlaydi; kassada
sotilganlari — «Kassa». Bitta so'rovda 300–500 sotuv tavsiya etiladi (maksimum ~1000).

Javob: `created` — yangi yozilganlar; `sales[]` — har sotuv
(`external_id`, `sale_id`, `created`/`duplicate` (true/false), `apply_stock`,
`total_amount`, `cashier_id?`); topilmagan tovar/kassa/mijoz/kassir/ombor va
noto'g'ri summa — `errors[]`/`problems[]`, qolgan sotuvlar baribir yoziladi.

## 3. B yo'nalish — TezSavdo → 1C (operatsiyalar)

1C dasturchisi yaratishi kerak bo'lgan **yagona universal HTTP-servis**. Worker unga har bir sotuv/qaytarishni alohida POST bilan yuboradi:

```
POST {ONEC_SYNC_URL}
Authorization: Basic b25lY191c2VyOjEyMw==
Content-Type: application/json
```

Konvert har doim bir xil: `entity_type` (`SALE`, `RETURN`, `PAYMENT`, `BONUS` — 3.3a; kelajakda `MARKING`), `operation` (`CREATE`; sotuv bekor qilinganda `CANCEL` — 3.1.1; qaytarish bekor qilinganda `CANCEL` — 3.2.1; tahrirlanganda `UPDATE` — 3.1.2; sotuv o'chirilganda `DELETE` — 3.1.3), `external_id` (idempotentlik kaliti) va `data`.

### 3.1 SALE — sotuv (to'liq test tanasi)

```json
{
  "entity_type": "SALE",
  "operation": "CREATE",
  "external_id": "SALE-7821",
  "data": {
    "external_id": "SALE-7821",
    "branch_id": 3,
    "branch_external_id": "F-01",
    "warehouse_id": 1,
    "warehouse_external_id": "1C-WH-01",
    "cashbox_id": 2,
    "cashbox_external_id": "1C-KS-01",
    "cashier_id": 15,
    "cashier_1c_id": 4242,
    "cashier_name": "Vali Aliyev",
    "customer_id": 8,
    "customer_external_id": "1C-C-500",
    "total_amount": "45400.00",
    "discount_amount": "1600.00",
    "sold_at": "2026-08-25T14:52:10",
    "items": [
      {
        "product_id": 1250,
        "product_external_id": "1C-P-100",
        "quantity": "2.000",
        "price": "15000.00",
        "discount": "0.00",
        "amount": "30000.00"
      },
      {
        "product_id": 1310,
        "product_external_id": "1C-P-200",
        "quantity": "0.185",
        "price": "92000.00",
        "discount": "1600.00",
        "amount": "17000.00"
      }
    ],
    "payments": [
      {
        "payment_type": "CASH",
        "amount": "20000.00",
        "cashbox_id": 2,
        "cashbox_external_id": "1C-KS-01"
      },
      {
        "payment_type": "CARD",
        "amount": "25400.00",
        "cashbox_id": 3,
        "cashbox_external_id": "1C-KS-02"
      }
    ],
    "marking_codes": []
  }
}
```

Markirovkali tovar sotilganda `data` ichidagi `marking_codes` maydoni bo'sh bo'lmaydi:

```json
{
  "marking_codes": [
    "010478900000001321qWx7abc123DEF",
    "010478900000001321zYv9ghi456JKL"
  ]
}
```

| Kalit | Izoh |
|---|---|
| `external_id` | POS bergan unikal sotuv raqami — 1C hujjat rekvizitida saqlansin |
| `*_external_id` | 1C dagi kodlar — **hujjat shakllantirishda shulardan foydalaning**; katalog 1C dan kelmagan yozuvlarda `null` bo'ladi |
| `branch_external_id` | **filialni ajratishning eng to'g'ridan-to'g'ri yo'li** — filialga biriktirilgan 1C kodi (2.10 yoki admin panel orqali). Kod biriktirilmagan bo'lsa `null` — u holda quyidagi ombor/kassa kodlaridan foydalaniladi |
| `warehouse_external_id`, `cashbox_external_id` | filialni ajratishning muqobil yo'li — "002" ombori qaysi filialniki ekanini 1C o'zi biladi. POS filial/omborni yubormagan bo'lsa ham server kassir filialidan avtomatik to'ldiradi (filialda yagona ombor bo'lsa) |
| `total_amount` | `items[].amount` yig'indisi − `discount_amount` |
| `sold_at` | POS dagi haqiqiy sotuv vaqti (offline bo'lsa yetib kelgan vaqtdan oldinroq bo'lishi normal) |
| `payments[].payment_type` | `CASH` / `CARD` / `TRANSFER` / `BONUS` / `DEBT` (nasiya) / `OTHER` |
| `payments[]` — `BONUS` qatori, `bonus_paid` | **kashbek bonusi bilan to'langan qism** (2026-11-09): mijoz yig'gan bonusdan yopilgan summa. Pul emas — qator **kassasiz** keladi (`cashbox_id: null`), kassaga tushmaydi, fiskal chekka kirmaydi; mijozning `bonus_balance` shuncha kamayadi va shu bilan birga `BONUS` navbatida `kind: "SPEND"` harakati (`CBS-<sotuv>`) keladi (3.3a). `bonus_paid` — shu qatorlar yig'indisi (bonussiz chekda `"0.00"`). Bonus bilan to'langan qismga kashbek hisoblanmaydi. Server tekshiradi: mijoz bo'lishi, kompaniyada yoqilgan bo'lishi (admin «Kashbek» sahifasi), chekning ruxsat etilgan foizidan oshmasligi, balans yetarli bo'lishi (aks holda `400 BONUS_*` / `409 BONUS_INSUFFICIENT`, sotuv yozilmaydi) |
| `cashier_1c_id`, `cashier_name` | **kim sotgani**: xodimning 1C kodi (`users.user_1c_id`) va ismi. Kod biriktirilmagan xodimda `cashier_1c_id: null` bo'ladi, ism baribir keladi |
| `payments[].cashbox_external_id` | **aralash to'lovda har qator o'z kassasiga tushadi** — masalan yarmi naqd kassaga, yarmi Click kassasiga. POS kassa ko'rsatmasa sotuv kassasi olinadi, ya'ni qiymat hech qachon yo'qolmaydi |
| `customer_id`, `customer_external_id` | mijozsiz sotuvda `null` |
| `debt_due_date`, `comment` | **qarz muddati va kassir izohi** (2026-11-15, ixtiyoriy): `debt_due_date` — qarzga sotuvda mijoz qarzni qaytarishi kerak bo'lgan sana (`YYYY-MM-DD`), faqat qarz qolgan sotuvda; `comment` — kassir izohi (500 belgigacha). Ikkalasi faqat bor bo'lsa keladi — muddatsiz va izohsiz sotuvning payloadi avvalgidek. Hisob-kitobga ta'sir qilmaydi; muddat keyin admin panelda o'zgartirilsa 1C ga qayta yuborilmaydi |
| `promo_discount`, `items[].promotion_id`, `items[].promotion_name`, `items[].promo_discount` | **aksiyalar** (2.8): sotuvdagi va har qatordagi chegirmaning aksiyadan kelgan qismi, qaysi aksiya (TezSavdo id) va uning chekdagi nomi; `items[].discount` = aksiya + kassir chegirmasi. Aksiyasiz qatorda `promotion_id: null`, `promo_discount: "0"` — eski integratsiyalar buzilmaydi |

**Valyuta (2026-11-21).** Sotuvda valyuta ishlatilgan bo'lsa (valyutadagi sotuv, valyutadagi to'lov yoki boshqa valyutada
berilgan qaytim) payload'ga qo'shiladi: `currency`, `currency_rate`, valyutadagi sotuvda `total_amount_cur`;
`items[].price_cur`, `amount_cur`; `payments[]` ning har qatorida `currency`, `currency_rate`, `amount_cur`, `is_change`
(`true` — boshqa valyutada berilgan qaytim: `amount` manfiy, pul shu kassadan chiqqan). Yuqoridagi mavjud maydonlar
**so'mda qoladi** (valyutadagi sotuvda — sotuv kursi bilan); mijoz qarzi (`DEBT` qatori) sotuv valyutasida yuradi.
Oddiy (so'mdagi) sotuvda bu maydonlar umuman kelmaydi — payload avvalgidek. Tafsilot va misollar — `MULTI_CURRENCY.md`.

#### 3.1.1 SALE bekor qilindi — `operation: "CANCEL"`

Kassa yoki admin paneldan bekor qilingan sotuv 1C ga shu konvert bilan boradi (1C o'zi bekor qilgan sotuv qaytarib yuborilmaydi). `external_id` — o'sha sotuvniki; 1C tomonda sotuv hujjati storno qilinadi:

```json
{
  "entity_type": "SALE",
  "operation": "CANCEL",
  "external_id": "SALE-8100",
  "data": {
    "external_id": "SALE-8100",
    "status": "CANCELLED",
    "branch_id": 3, "branch_external_id": "1",
    "warehouse_external_id": "002",
    "customer_external_id": "K-0001",
    "total_amount": "109000.00",
    "cancelled_at": "2026-09-08T16:00:25",
    "cancelled_by": "kassir",
    "reason": "Adashib urdim",
    "items": [
      { "product_id": 1, "product_external_id": "76315", "quantity": "2.000" },
      { "product_id": 3, "product_external_id": "1001",  "quantity": "3.000" }
    ]
  }
}
```

1C `200` qaytarsa — navbatdagi yozuv `DONE`. Sotuvning o'zi hali 1C ga yetib bormagan bo'lsa (`CREATE` navbatda), avval `CREATE`, keyin `CANCEL` keladi — tartib saqlanadi.

#### 3.1.3 SALE o'chirildi — `operation: "DELETE"`

Admin paneldan yoki API dan o'chirilgan sotuv (2.12b; 1C o'zi o'chirgani qaytarib yuborilmaydi). Sotuv hali bekor
qilinmagan bo'lsa undan OLDIN `CANCEL` (3.1.1) keladi — ombor va pul o'sha hujjat bilan tuzatiladi; `DELETE` faqat
belgi: 1C tomonda hujjat o'chirishga belgilanadi.

```json
{
  "entity_type": "SALE",
  "operation": "DELETE",
  "external_id": "SALE-8100",
  "data": {
    "external_id": "SALE-8100",
    "status": "CANCELLED",
    "removed": true,
    "branch_id": 3, "branch_external_id": "1",
    "total_amount": "109000.00",
    "removed_at": "2026-12-08T16:00:25",
    "removed_by": "admin",
    "reason": "Sinov sotuvi"
  }
}
```

1C `200` qaytarsa — navbatdagi yozuv `DONE`. Bu operatsiyani bilmaydigan 1C xato qaytarsa, yozuv bir necha urinishdan
keyin `FAILED` bo'lib qoladi — boshqa hujjatlarga ta'sir qilmaydi (storno `CANCEL` bilan allaqachon yetib borgan).

#### 3.1.2 SALE tahrirlandi — `operation: "UPDATE"`

Kassa yoki admin paneldan tahrirlangan sotuv 1C ga to'liq yangi holati bilan keladi (1C o'zi tahrirlagani qaytarilmaydi). `data` — 3.1 dagi sotuv tanasi + `revision`, `edited_at`, `edited_by`, `reason`, `changed[]`. 1C tomonda sotuv hujjati `revision` bo'yicha yangilanadi; `revision` eskisidan kichik yoki teng bo'lsa e'tiborsiz qoldiring.

```json
{
  "entity_type": "SALE", "operation": "UPDATE", "external_id": "SALE-8100",
  "data": {
    "external_id": "SALE-8100", "branch_external_id": "1", "warehouse_external_id": "002",
    "cashbox_external_id": "K-01", "customer_external_id": null,
    "total_amount": "59000.00", "discount_amount": "0.00", "sold_at": "2026-09-08T16:00:25",
    "status": "COMPLETED", "revision": 1, "edited_at": "2026-09-08T16:20:01", "edited_by": "kassir",
    "reason": "1 kg edi", "changed": ["items", "total_amount", "payments"],
    "items": [ { "product_external_id": "76315", "quantity": "1.000", "price": "50000.00", "discount": "0.00", "amount": "50000.00" },
               { "product_external_id": "1001",  "quantity": "3.000", "price": "3000.00",  "discount": "0.00", "amount": "9000.00" } ],
    "payments": [ { "payment_type": "CASH", "amount": "59000.00", "cashbox_external_id": "K-01" } ]
  }
}
```

### 3.2 RETURN — qaytarish (to'liq test tanasi)

```json
{
  "entity_type": "RETURN",
  "operation": "CREATE",
  "external_id": "RET-001",
  "data": {
    "external_id": "RET-001",
    "sale_external_id": "SALE-7821",
    "customer_external_id": "1C-C-500",
    "branch_id": 3,
    "branch_external_id": "F-01",
    "cashbox_external_id": "1C-KS-01",
    "warehouse_external_id": "1C-WH-01",
    "total_amount": "15000.00",
    "debt_amount": "0.00",
    "paid_amount": "15000.00",
    "discount_amount": "1000.00",
    "reason": "Sifatsiz mahsulot",
    "returned_at": "2026-08-25T16:03:00",
    "items": [
      {
        "product_id": 1250,
        "product_external_id": "1C-P-100",
        "quantity": "1.000",
        "price": "16000.00",
        "discount": "1000.00",
        "amount": "16000.00"
      }
    ],
    "payments": [
      {
        "payment_type": "CASH",
        "amount": "15000.00",
        "cashbox_id": 2,
        "cashbox_external_id": "1C-KS-01"
      }
    ]
  }
}
```

Qaytarish sotuv bilan bir xil tuzilishda: `discount_amount` va `items[].discount` — qaytarilgan tovardagi chegirma (`amount` brutto qoladi), `payments[]` esa **pul qaysi kassadan chiqqani** (aralash qaytarishda bir nechta qator; `DEBT` turi — pul berilmay mijoz qarzi kamaytirilgani). POS bu maydonlarni yubormasa qiymatlar `0` / bo'sh bo'ladi — eski integratsiyalar buzilmaydi.

**Qarzga sotilgan tovar qaytganda — `debt_amount` / `paid_amount`.** Qaytarish summasi har doim ikkiga bo'linadi va 1C hech narsa taxmin qilmaydi:

| Kalit | 1C nima qiladi |
|---|---|
| `debt_amount` | qaytarishning mijoz **qarzidan ayirilgan** qismi — pul berilmagan. `> 0` bo'lsa `customer_external_id` mijozning qarzi shuncha kamaytiriladi, kassa harakati yo'q |
| `paid_amount` | mijozga **pul bilan** qaytarilgan qism = `total_amount − debt_amount`. `> 0` bo'lsa `payments[]` dagi DEBT bo'lmagan qatorlar bo'yicha kassadan chiqim (qator bo'lmasa — asl sotuv kassasidan) |
| `payments[]` — `BONUS` qatori | (2026-11-09) pul berilmay **mijoz bonus balansiga qaytarilgan** qism — kassir sotuvda bonus bilan to'langan tovar qaytganda shuni tanlaydi; qator kassasiz, `paid_amount` ichida hisoblanadi (pul kabi — lekin kassadan chiqim emas). `BONUS` navbatida `CORRECTION` (`CBR-<qaytarish>`) keladi. Qaytarish bekor qilinsa (2.12a) bonus yana yechiladi (`bonus_reclaimed`; balans yetmasa bekor qilinmaydi — 400) |

Har doim `debt_amount + paid_amount = total_amount`. Kassir qaytarishda tanlaydi: qarzdan ayirish, pul berish yoki aralash (masalan, qarzi 25 000 qolgan mijozga 40 000 lik qaytarishda `debt_amount: 25000`, `paid_amount: 15000`, `payments: [DEBT 25000, CASH 15000]`). Eski kassa tanlov yubormasa server avvalgidek shu sotuvdan qolgan qarzni yopadi — bu ham `debt_amount` da aniq ko'rinadi, `payments[]` esa shunga **moslanadi**: kassa yuborgan pul qatorlari qarzdan ayirilgan summaga teng qisqartiriladi (nolga tushgani olib tashlanadi) va `DEBT` qatori qo'shiladi — `payments[]` hech qachon `debt_amount`/`paid_amount` ga zid bo'lmaydi. Xuddi shu ikki maydon `GET /api/v1/branch-data/{kod}/returns` va `GET /api/v1/returns/` javoblarida ham bor.

**Valyuta (2026-11-21).** Valyutadagi sotuv qaytarilganda (yoki pul valyutada qaytarilganda) qo'shiladi: `currency`,
`currency_rate` (asl sotuvniki), `total_amount_cur`, `debt_amount_cur` (qarz shu valyutada kamayadi);
`items[].price_cur`, `amount_cur`; `payments[].currency`, `currency_rate`, `amount_cur`. Mavjud maydonlar so'mda qoladi;
oddiy qaytarishda bu maydonlar kelmaydi. Tafsilot — `MULTI_CURRENCY.md` 5-bo'lim.

#### 3.2.1 RETURN bekor qilindi — `operation: "CANCEL"`

Kassa yoki admin paneldan bekor qilingan qaytarish 1C ga shu konvert bilan boradi (1C o'zi bekor qilgan qaytarish qaytarib yuborilmaydi). `external_id` — o'sha qaytarishniki; 1C tomonda qaytarish hujjati storno qilinadi: tovar ombordan qayta chiqadi, `debt_amount` mijoz qarziga qaytadi, `paid_amount` kassaga qaytadi:

```json
{
  "entity_type": "RETURN",
  "operation": "CANCEL",
  "external_id": "RET-001",
  "data": {
    "external_id": "RET-001",
    "sale_external_id": "SALE-7821",
    "status": "CANCELLED",
    "branch_id": 3, "branch_external_id": "F-01",
    "warehouse_external_id": "1C-WH-01",
    "customer_external_id": "1C-C-500",
    "total_amount": "15000.00",
    "debt_amount": "0.00",
    "paid_amount": "15000.00",
    "cancelled_at": "2026-11-07T16:00:25",
    "cancelled_by": "kassir",
    "reason": "Adashib qaytardim",
    "items": [
      { "product_id": 1250, "product_external_id": "1C-P-100", "quantity": "1.000" }
    ],
    "payments": [
      { "payment_type": "CASH", "amount": "15000.00", "cashbox_id": 2, "cashbox_external_id": "1C-KS-01" }
    ]
  }
}
```

1C `200` qaytarsa — navbatdagi yozuv `DONE`. Qaytarishning o'zi hali 1C ga yetib bormagan bo'lsa (`CREATE` navbatda), avval `CREATE`, keyin `CANCEL` keladi — tartib saqlanadi.

### 3.3 PAYMENT — mijozning qarz to'lovi

Mijoz qarzini to'laganda (sotuvsiz, alohida to'lov) TezSavdo buni ham 1C ga yuboradi. `currency` — qarz valyutasi (qarz shu
valyutada kamayadi). Qarz **boshqa valyutada** to'langanda (2026-11-21, masalan dollar qarzi so'mda) qo'shimcha
`received_currency`, `received_amount`, `received_rate` keladi — kassaga amalda tushgan pul; aks holda bu maydonlar yo'q.

```json
{
  "entity_type": "PAYMENT",
  "operation": "CREATE",
  "external_id": "TX-318",
  "data": {
    "external_id": "TX-318",
    "customer_id": 15,
    "customer_external_id": "1C-C-500",
    "amount": "40000.00",
    "currency": "UZS",
    "payment_type": "CASH",
    "cashbox_id": 2,
    "cashbox_external_id": "1C-KS-01",
    "note": "Qisman to'lov",
    "paid_at": "2026-09-01T15:20:00"
  }
}
```

| Kalit | Izoh |
|---|---|
| `external_id` | `TX-{id}` — idempotentlik kaliti, 1C shu bo'yicha dublikatdan saqlansin |
| `amount` | to'langan summa (musbat); mijoz qarzi shuncha kamayadi |
| `currency` | qaysi valyutadagi qarz to'landi (`UZS`, `USD`, ...) — balans o'sha valyuta bo'yicha yuritiladi |
| `payment_type` | `CASH` / `CARD` / `TRANSFER` — qarz qanday to'landi (ixtiyoriy) |
| `cashbox_external_id` | **pul qaysi kassaga tushdi**; POS kassa ko'rsatmasa kassirning filialidagi yagona kassa olinadi |

Faqat `PAYMENT` turidagi tranzaksiya yuboriladi — sotuv va qaytarish ichidagi hisob-kitoblar o'z hujjatlari bilan boradi.

**Pull rejimi (1C o'zi tortib oladi).** Worker sozlanmagan bo'lsa ham 1C qarz to'lovlarini sotuv/qaytarish kabi oladi:

```
GET /api/v1/branch-data/{filial kodi}/payments?synced_to_1c=false&limit=100
```

Javob — yuqoridagi `data` bilan bir xil maydonlar (`external_id` = `TX-{id}`, `customer_external_id`, `amount`, `currency`, `payment_type`, `cashbox_external_id`, `note`, `created_at`) va `synced_to_1c`. Javob qaytgan zahoti o'sha to'lovlar serverda `synced_to_1c = true` bo'ladi, navbatdagi yozuvi `DONE` — worker qayta yubormaydi, keyingi so'rovda chiqmaydi. Faqat ko'rish (belgini o'zgartirmasdan): `&mark_synced=false`; sana bo'yicha: `date_from`, `date_to`. Filial — pul **qaysi kassaga** tushgani orqali aniqlanadi (kassasiz to'lov filialga bog'lanmaydi). Worker yuborgan to'lovlar ham shu belgini oladi — ikki rejim birga ishlasa ham to'lov ikki marta kelmaydi.

### 3.3a BONUS — kashbek harakati (2026-11-07)

Mijozga kashbek hisoblanganda (`cashback_rules` bo'yicha, sotuvdan keyin) TezSavdo buni ham 1C ga yuboradi — navbat
`BONUS`, bitta sotuv uchun bitta yozuv (`CB-<sotuv raqami>`):

```json
{
  "entity_type": "BONUS",
  "operation": "CREATE",
  "external_id": "CB-SALE-7821",
  "data": {
    "id": 91,
    "external_id": "CB-SALE-7821",
    "customer_id": 15, "customer_external_id": "1C-C-500",
    "sale_id": 7821, "sale_external_id": "SALE-7821",
    "branch_id": 3, "branch_external_id": "F-01",
    "kind": "ACCRUAL",
    "amount": "2500.00",
    "note": "Kashbek: sotuv SALE-7821",
    "created_at": "2026-11-07T15:20:00",
    "expires_at": "2026-12-08T00:00:00",
    "synced_to_1c": false, "onec_document_id": null
  }
}
```

| Kalit | Izoh |
|---|---|
| `external_id` | idempotentlik kaliti: `CB-<sotuv>` — hisoblandi; `CBS-<sotuv>` — bonus bilan to'landi (SPEND); `CBX-<sotuv>` / `CBV-<sotuv>` — sotuv storno (bonus qaytdi / kashbek qaytarib olindi); `CBR-<qaytarish>` / `CBRX-<qaytarish>` — qaytarishda bonusga qaytarildi / qaytarish storno |
| `kind` | `ACCRUAL` (+ hisoblandi) · `SPEND` (− bonus bilan to'landi, `amount` manfiy) · `EXPIRE` (− muddati tugab kuydi, `external_id: "CBE-…"`, sotuvga bog'lanmaydi) · `CORRECTION` (± storno/qaytarish tuzatishlari) |
| `expires_at` | (2026-11-10) kirim (musbat harakat) qachon kuyadi — shu ondan boshlab ishlatib bo'lmaydi, har doim kun boshi: `2026-12-08T00:00:00` = 7-dekabr kuni oxirigacha amal qiladi. `null` — keshbek muddatsiz, yoki harakat kirim emas, yoki bonus avvalgi partiyasiga (o'sha muddati bilan) qaytgan |
| `amount` | bonus summasi (so'm); mijozning `bonus_balance` shu harakatlar yig'indisi (qarzdan alohida) |
| `sale_external_id`, `branch_external_id` | bonus hisoblangan sotuv va uning filiali |

Bonus bilan to'langan qism sotuvning o'zida `payments[].payment_type: "BONUS"` (+ `bonus_paid`) bo'lib keladi (3.1); bu yerda o'sha summa `kind: "SPEND"`, `amount` manfiy (masalan `"-20000.00"`), `external_id: "CBS-<sotuv>"` bo'lib keladi — 1C mijoz bonus hisobini shu harakatlar bilan yuritadi, sotuv payloadidan qayta hisoblamaydi.

**Keshbek muddati (2026-11-10).** Kompaniya admin panelning «Kashbek» sahifasida keshbek qancha saqlanishini tanlaydi
(`GET /api/v1/cashback/settings` → `expiry{mode, value, unit, label, since, period_start, period_end}`):

| `mode` | Ma'nosi |
|---|---|
| `NONE` | muddatsiz — keshbek ishlatilmaguncha turadi (standart) |
| `ROLLING` | har bir keshbek olingan kunidan `value` kun (`unit: DAY`) yoki oy (`MONTH`) saqlanadi: 10-noyabrda olingani (1 oy) 10-dekabr kuni oxirida, 12-noyabrdagisi 12-dekabr oxirida kuyadi |
| `PERIOD` | davr oxirida kuyadi: davr `value` kun (sozlama yoqilgan kundan ketma-ket) yoki `value` kalendar oy; davr ichida qaysi kuni olingan bo'lmasin, davr tugaganda ishlatilmagani kuyadi |

Kuyganda TezSavdo `kind: "EXPIRE"` harakatini yozadi (`amount` manfiy, bitta mijoz + bitta kuyish sanasi = bitta harakat,
`external_id: "CBE-<partiya>"`) va uni ham shu navbat/pull bilan beradi — 1C muddatni o'zi hisoblamaydi, bonus hisobini
harakatlar bilan yuritadi. To'lovda avval eng tez kuyadigan keshbek ishlatiladi; sotuv/qaytarish bekor qilinganda bonus
o'z muddati bilan qaytadi. Sozlama o'zgarsa yig'ilgan keshbek muddati o'zgarish kunidan qayta sanaladi.

**Pull rejimi.** Worker sozlanmagan bo'lsa ham 1C bonuslarni sotuv/qaytarish/qarz to'lovi kabi tortib oladi:

```
GET /api/v1/cashback/transactions?synced_to_1c=false&limit=100
GET /api/v1/branch-data/{filial kodi}/cashback?synced_to_1c=false&limit=100
```

Javob — yuqoridagi `data` bilan bir xil maydonlar ro'yxati. Javob qaytgan zahoti o'sha harakatlar `synced_to_1c = true`,
navbatdagi yozuvi `DONE` — keyingi so'rovda chiqmaydi, worker qayta yubormaydi. Faqat ko'rish: `&mark_synced=false`;
filtrlar: `kind`, `customer_id`, `sale_id`, `date_from`, `date_to`, `skip`/`limit`. Filial kesimi — bonus hisoblangan
sotuv orqali (sotuvsiz tuzatish faqat umumiy ro'yxatda). Bitta harakat: `GET /api/v1/cashback/transactions/{id}`.
Qoidalar (faqat o'qish): `GET /api/v1/cashback/rules?is_active=true&branch_id=…&customer_kind=INDIVIDUAL|CORPORATE` — `scope` (ALL/CATEGORY/PRODUCT), `customer_kind` (ALL — hamma mijoz, INDIVIDUAL — jismoniy, CORPORATE — korporativ va xodimlari; bonus mijoz turiga mos qoidalardan hisoblanadi),
`percent`/`fixed_amount`, `min_qty`/`min_amount`, `branch_external_id`, `product_external_id`, muddat.

### 3.3b SUPPLIER_PAYMENT — ta'minotchiga to'lov (gibrid rejim, 2026-12-19)

Gibrid rejimda admin panelda ta'minotchiga to'lov kiritilganda (mijoz kartasi → «Ta'minotchi hisob-kitobi» → «To'lov»)
TezSavdo uni 1C ga ham yuboradi — navbat `SUPPLIER_PAYMENT`, har to'lov bitta yozuv (`SP-<raqam>`):

```json
{
  "entity_type": "SUPPLIER_PAYMENT",
  "operation": "CREATE",
  "external_id": "SP-412",
  "data": {
    "external_id": "SP-412",
    "supplier_id": 15,
    "supplier_external_id": "1C-C-700",
    "supplier_name": "MCHJ \"Ta'minot\"",
    "amount": "150000",
    "currency": "UZS",
    "payment_type": "CASH",
    "cashbox_id": 2,
    "cashbox_external_id": "1C-KS-01",
    "comment": "Qisman to'lov",
    "paid_at": "2026-12-19T15:20:00"
  }
}
```

| Kalit | Izoh |
|---|---|
| `external_id` | `SP-{raqam}` — idempotentlik kaliti. 1C to'lovni **shu raqam bilan** saqlasin: keyin o'zi shu to'lovni `SUPPLIER_PAYMENT` qilib qaytarsa (2.6.5) TezSavdo uni takror hisoblamaydi; boshqa raqam bilan qaytarilsa to'lov ikki marta yoziladi |
| `amount` | to'langan summa (musbat) — kompaniyaning ta'minotchi oldidagi qarzi shuncha kamaydi |
| `currency` | qaysi valyutadagi qarz to'landi |
| `payment_type`, `cashbox_external_id` | qanday va qaysi kassadan to'landi (berilgan bo'lsa) |

«1C boshqaradi» rejimida va 1C o'chirilgan kompaniyada bu hujjat yuborilmaydi — hech narsa o'zgarmagan.

### 3.4 1C nima qaytarishi kerak

Javob `200` (yoki `201`):

```json
{
  "document_id": "РТ-000123"
}
```

- `document_id` ixtiyoriy, lekin **juda tavsiya etiladi** — TezSavdo uni sotuvga bog'lab saqlaydi (`sales.onec_document_id`), sverka shunga qurilgan;
- **Takroriy `external_id`** — yangi hujjat yaratmasdan o'sha `200` + mavjud `document_id` qaytarilsin;
- **`4xx`/`5xx` yoki timeout** — worker yozuvni `PENDING` da qoldirib keyingi siklda qayta uradi (10 urinishgacha). Xato tanasi `sync_queue.error` va `sync_logs` da saqlanadi;
- 1C validatsiya xatosi (masalan noma'lum tovar) — `400` + tushunarli matn qaytaring:

```json
{ "error": "Tovar topilmadi: 1C-P-999" }
```

### 3.4 1C servisini lokal test qilish

1C servisini worker'siz tekshirish uchun xuddi worker yuboradigan so'rovni qo'lda yuboring:

```bash
curl -s -X POST http://1C-SERVER/hs/tezsavdo/api/sync \
  -u onec_user:123 \
  -H "Content-Type: application/json" \
  -d '{
    "entity_type": "SALE",
    "operation": "CREATE",
    "external_id": "TEST-SALE-001",
    "data": {
      "external_id": "TEST-SALE-001",
      "branch_id": 1,
      "warehouse_id": 1,
      "warehouse_external_id": "1C-WH-01",
      "cashbox_id": 1,
      "cashier_id": 1,
      "customer_id": null,
      "customer_external_id": null,
      "total_amount": "15000.00",
      "discount_amount": "0.00",
      "sold_at": "2026-08-25T12:00:00",
      "items": [
        {
          "product_id": 1,
          "product_external_id": "1C-P-100",
          "quantity": "1.000",
          "price": "15000.00",
          "discount": "0.00",
          "amount": "15000.00"
        }
      ],
      "payments": [
        {
          "payment_type": "CASH",
          "amount": "15000.00"
        }
      ],
      "marking_codes": []
    }
  }'
```

Xuddi shu so'rovni **ikki marta** yuboring — ikkinchisida yangi hujjat yaratilmasligi kerak (idempotentlik testi).

---

## 4. Muhit sozlamalari (.env)

| O'zgaruvchi | Majburiy | Izoh |
|---|---|---|
| `ONEC_SYNC_URL` | B uchun ha | 1C HTTP-servis manzili. Bo'sh bo'lsa worker uxlaydi, navbat `PENDING` da to'planadi |
| `ONEC_SYNC_LOGIN` | yo'q | Basic Auth login |
| `ONEC_SYNC_PASSWORD` | yo'q | Basic Auth parol |
| `ONEC_SYNC_INTERVAL` | yo'q | Navbatni tekshirish oralig'i, soniya (default `15`) |

---

## 5. Monitoring va qayta yuborish

ADMIN roli bilan:

```bash
# Navbat holati (PENDING / PROCESSING / DONE / FAILED, urinishlar, xato matni)
curl -s "https://SERVER/api/v1/sync/queue?queue_status=PENDING" \
  -H "Authorization: Bearer $TOKEN"

# FAILED yozuvni qayta PENDING ga qaytarish (worker keyingi siklda yuboradi)
curl -s -X POST "https://SERVER/api/v1/sync/queue/123/retry" \
  -H "Authorization: Bearer $TOKEN"

# Har bir urinish jurnali (FROM_1C / TO_1C / FROM_POS)
curl -s "https://SERVER/api/v1/sync/logs?direction=TO_1C" \
  -H "Authorization: Bearer $TOKEN"
```

Xuddi shu ma'lumot admin panelda: `/admin` → **Sync Queue** va **Sync Log**.

Muvaffaqiyatli yuborilgan sotuvda `sales.synced_to_1c = true` va `sales.onec_document_id` to'ldiriladi — sverka uchun ikkala tomonda ham hujjat raqami bor.

**Pull rejimi (1C o'zi tortib oladi).** B yo'nalish sozlanmagan bo'lsa ham 1C sotuvlarni
`GET /api/v1/branch-data/{filial kodi}/sales?synced_to_1c=false` bilan olishi mumkin — javob
qaytarilgan zahoti o'sha sotuvlar `synced_to_1c = true` bo'ladi va keyingi so'rovda chiqmaydi
(`docs/DATA_READ_API.md` §8). Ikkala rejim birga ishlasa ham sotuv ikki marta yuborilmaydi:
tortib olingan sotuvning navbatdagi yozuvi `DONE` qilinadi.
Har sotuv qatorida `is_bundle` (`true` — to'plam / sovg'a to'plami, `false` — oddiy tovar) va `returned_quantity`
(faol qaytarishlar bo'yicha qaytarilgan miqdor; 2026-12-05 gacha bu yo'lda doim 0 kelardi). To'plam qatorining tarkibi —
`bundle` (`docs/BUNDLES.md` 5.4); `bundle.items[]` dagi `amount` (chegirmasiz qator summasi) va `discount` — to'plam narxi
ichidagi tovarlarga bo'lingani (2026-12-07; to'langani = `amount` − `discount`, yig'indisi = qatorning `amount` − `discount`).
Ichidagi tovar oddiy qatordagidek o'qiladi: `total_quantity` (jami miqdor) × `price` (BIR DONA narxi, to'plam qoidasi bilan:
qimmat to'plamda ustama ichida, arzonda do'kon narxi va farq `discount` da) = `amount`; bir dona narxi 2 xonagacha
yaxlitlanadi — aniq pul `amount` da. `unit_price` — tovarning do'kondagi o'z narxi (ustamasiz). `price` shu ma'noda FAQAT
shu yo'lda (`/branch-data/…`) va 1C ga yuboriladigan hujjatda; `GET /api/v1/sales/` da `bundle.items[].price` — qator summasi
(kassa kontrakti) — to'plamni u yerdan o'qimang.

**Qaytarishlarni tortib olish** (`GET /api/v1/branch-data/{filial kodi}/returns?synced_to_1c=false`) — bir xil qoida:
har qaytarish qatorida `is_bundle` va to'plam qatorida `bundle` (SOTUV paytidagi tarkib surati; 2026-12-07 gacha bu
maydonlar yo'q edi). To'plam faqat butunligicha qaytariladi, `quantity` — butun son. `bundle.items[]` dagi `amount` — SHU
qaytarishda shu tovarga qaytgan summa (yig'indisi = qaytarish qatorining `amount` − `discount`, `discount` 0),
`total_quantity` — shu qaytarishdagi jami miqdor, `price` — bir dona uchun qaytgan summa (`amount` ÷ `total_quantity`),
`unit_price` — sotuv paytidagi do'kon narxi (bir dona).

---

## 6. Ishga tushirish tartibi

1. TezSavdo adminidan 1C uchun `ADMIN` foydalanuvchi (login/parol) olinadi — A yo'nalish uchun;
2. 1C dan boshlang'ich katalog to'liq yuklanadi (2.10-tartibda): kategoriya → brend → ombor → kassa → tovar → narx → qoldiq → mijoz → aksiya;
3. 1C tomonida universal qabul servisi yoziladi (3-bo'lim) va manzili + Basic Auth ma'lumotlari backend jamoasiga beriladi (`.env` ga yoziladi);
4. Test: bitta sotuv o'tkaziladi → `sync_logs` da `TO_1C · DONE` va 1C da hujjat paydo bo'lishi tekshiriladi; o'sha yozuv retry qilinib dublikat yaratilmasligi tekshiriladi (3.4);
5. Doimiy rejim: 1C katalog o'zgarishlarini o'z jadvalida (har 5–15 daqiqada yoki hodisa bo'yicha) `from-1c` ga yuborib turadi.

---

## 7. 1C jamoasi uchun tekshiruv ro'yxati

- [ ] Universal qabul servisi `POST` qabul qiladi; Basic Auth tekshiradi, noto'g'ri parol → `401`
- [ ] Takroriy `external_id` ga **yangi hujjat yaratilmaydi** — mavjud holat `200` bilan qaytadi (idempotentlik, TZ 16)
- [ ] Hujjat shakllantirishda `product_external_id` / `warehouse_external_id` / `customer_external_id` ishlatiladi (ichki `*_id` emas)
- [ ] Javobda `document_id` qaytariladi — sverka shunga qurilgan
- [ ] `DEBT` to'lov turi nasiya sifatida qayd etiladi (mijoz qarzi 1C da ham oshadi)
- [ ] Katalog yuborishda summalar son yoki string, sanalar ISO formatda; `STOCK.quantity` — `document_id` siz absolut qoldiq (surat), `document_id` bilan kirim/chiqim hujjati (qo'shiladi); hujjat `PATCH /sync/from-1c` bilan tuzatiladi (2.6.1)
- [ ] Katalog o'zgarishi 15 daqiqadan kechikmay `from-1c` ga yetkaziladi (narx o'zgarishi POS ga tez yetishi uchun)
- [ ] Javob `errors[]` bo'sh emasligi kuzatiladi — yaroqsiz elementlar tuzatib qayta yuboriladi
- [ ] Tovarlarda МХИК yo'q bo'lsa `GET /branch-data/{kod}/mxik` dan (bir marta to'liq, keyin `updated_after` bilan delta) `external_id` bo'yicha tovar kartasiga yoziladi (2.4a)
- [ ] Qoldiq sverkasi `POST /stock-analysis/` ga **bitta so'rovda** to'liq ro'yxat bilan, har sverkaga yangi `external_id` va hisobot vaqti (`counted_at`) bilan yuboriladi (2.15)
- [ ] 1C servisi 30 soniyadan tez javob beradi (aks holda worker timeout → retry)
- [ ] Yakuniy test: offline to'plangan 500+ sotuvli bulk oqim dublikatlarsiz qabul qilinadi

---

Savollar: backend jamoasi — torex.amaki@gmail.com
