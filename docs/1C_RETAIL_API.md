# MXSell Retail ↔ 1C integratsiya API

Oziq-ovqat retail tizimi uchun 1C:Enterprise dasturchisiga mo'ljallangan to'liq spetsifikatsiya. Barcha so'rov tanalari **test uchun to'liq** — nusxalab to'g'ridan-to'g'ri yuborsa bo'ladi.

Integratsiya ikki yo'nalishli:

| Yo'nalish | Tashabbuskor | Nima uzatiladi |
|---|---|---|
| **A. 1C → MXSell** | 1C | Katalog: tovar, narx, qoldiq, ombor, mijoz, aksiya |
| **B. MXSell → 1C** | MXSell (worker) | Operatsiyalar: sotuv, qaytarish |

POS qurilmalari 1C bilan **hech qachon** to'g'ridan-to'g'ri bog'lanmaydi.

```
1C  ⇄  MXSell API (FastAPI)  ⇄  PostgreSQL + Redis  ⇄  POS (lokal baza, offline)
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

### 0.2 Ma'lumot tiplari

| Tip | Format | Misol |
|---|---|---|
| `id` | butun son — MXSell ichki kodi | `1250` |
| `external_id` | string, max 100 belgi — **1C dagi kod/GUID**. Katalogda 1C beradi, operatsiyalarda POS beradi | `"1C-P-100"`, `"SALE-7821"` |
| `money` | MXSell javob/payloadlarida **string** (`"30000.00"`); A yo'nalishda qabulda son ham, string ham bo'ladi. So'mda | `"15000.00"` yoki `15000` |
| `qty` | 3 kasrgacha (tarozili tovar uchun) | `"2.000"`, `0.454` |
| `datetime` | `YYYY-MM-DDTHH:MM:SS`, server (Toshkent) vaqti | `"2026-08-25T14:52:10"` |
| `bool` | `true` / `false` | |
| bo'sh qiymat | `null`; bo'sh ro'yxat — `[]` | |

### 0.3 Idempotentlik — eng muhim qoida

Har ikkala yo'nalish ham `external_id` ga tayanadi:

- **A:** MXSell yozuvni `external_id` bo'yicha qidiradi — bor bo'lsa **yangilaydi**, yo'q bo'lsa yaratadi. 1C bir xil to'plamni istalgancha qayta yuborishi xavfsiz.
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

### 1.1 A yo'nalish (1C → MXSell): JWT token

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

### 1.2 B yo'nalish (MXSell → 1C): Basic Auth

Worker har so'rovga `.env` dagi `ONEC_SYNC_LOGIN`/`ONEC_SYNC_PASSWORD` dan Basic Auth qo'shadi. Masalan `onec_user:123` →

```
Authorization: Basic b25lY191c2VyOjEyMw==
```

1C servisi noto'g'ri parolga `401` qaytarishi kerak.

---

## 2. A yo'nalish — 1C → MXSell (katalog)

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
      "name": "Ichimliklar"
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
| `branch_id` | id | yo'q | MXSell filial kodi (`GET /api/v1/branches/`). Berilmasa token egasining filiali avtomatik olinadi; berilsa mavjudligi va o'z kompaniyangizga tegishliligi tekshiriladi |
| `company_id` | id | yo'q | faqat SUPERADMIN token uchun; oddiy tokenlarda avtomatik |
| `branch_external_id` | string | yo'q | omborning filiali — **1C kodi** bilan (o'qishdagi `branch-data/{kod}` kabi); `branch_id` (ichki raqam) o'rniga yoki u bilan birga. Berilmasa — token filiali |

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
| `barcodes` | string[] | yo'q | shtrix-kodlar (bir tovarda bir nechta bo'lishi mumkin). Mavjudlariga **qo'shiladi**, o'chirmaydi; boshqa tovarga tegishli kod `errors[]` ga tushadi |
| `sku` | string | yo'q | artikul (ichki hisob kodi) |
| `unit` | string | yo'q | o'lchov birligi: `dona` (default), `kg`, `litr`, `metr` va h.k. — POS da miqdor yonida ko'rsatiladi |
| `mxik_code` | string | yo'q | **МХИК** — O'zbekiston soliq klassifikatori kodi. Fiskal chekda majburiy bo'ladi, fiskalizatsiya ulangunga qadar ham to'ldirib yuborish tavsiya etiladi |
| `gtin` | string | yo'q | **GTIN** — xalqaro tovar kodi (shtrix-kod standarti). Markirovka (ASL Belgisi) da DataMatrix kod shu GTIN ga bog'lanadi |
| `vat_rate` | son | yo'q | **QQS (НДС) stavkasi foizda**: `12` = 12%. Default `0`. Fiskal chekda soliq summasini hisoblash uchun ishlatiladi |
| `is_marked` | bool | yo'q | `true` = markirovkali tovar — POS sotuvda DataMatrix kod skanerlashni talab qiladi (ASL Belgisi) |
| `is_weighted` | bool | yo'q | `true` = tarozili tovar — miqdor kasrli bo'ladi (masalan `0.454` kg) |
| `is_active` | bool | yo'q | `false` = tovar POS katalogidan yashiriladi (sotuvga chiqmaydi), tarixda qoladi |
| `category_external_id` | string | yo'q | kategoriyaning 1C kodi — avval CATEGORY sifatida yuborilgan bo'lishi kerak (2.1), topilmasa e'tiborsiz qoldiriladi |
| `brand_external_id` | string | yo'q | brendning 1C kodi — avval BRAND sifatida yuborilgan bo'lishi kerak (2.2) |

Tovar **umumiy spravochnik** — kompaniyaga bog'lanmaydi (`company_id` yuborilmaydi). Kompaniya POS/katalogida tovar **faqat o'sha kompaniya PRICE kiritgach** ko'rinadi (2.5 dagi ko'rinish qoidasi).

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
    }
  ]
}
```

| Kalit | Tip | Majburiy | Izoh |
|---|---|---|---|
| `product_external_id` | string | **ha*** | tovarning 1C kodi (*yoki `product_id` — MXSell ichki kodi; ikkalasidan biri shart) |
| `price` | money | **ha*** | sotuv narxi (so'mda). Qayta yuborilsa narx yangilanadi, tovar keshlari avtomatik tozalanadi. *`scale_plu` bilan kelganda ixtiyoriy — faqat slot o'rnatiladi, narx o'zgarmaydi |
| `scale_plu` | int | yo'q | **tarozi PLU sloti**, 1…65 535. Kompaniya ichida noyob (bitta slot → bitta tovar), kompaniyalar orasida takrorlanishi mumkin. Kassa taroziga `external_id` o'rniga shu raqamni yozadi. `null` yoki `0` — slotni bo'shatish. Faqat tarozili tovarlarga kerak |
| `branch_external_id` | string | yo'q | **filialning 1C kodi** — o'qishdagi `branch-data/{kod}` kabi. Berilsa narx shu filialga bog'lanadi (token filialidan ustun). Kod token kompaniyasi ichida qidiriladi; topilmasa element `errors[]` ga tushadi. Bitta hisob bilan barcha filiallarga yuborish uchun aynan shu maydon |
| `branch_id` | id | yo'q | MXSell ichki filial raqami (eski usul, ishlayveradi). **Ikkalasi ham berilmasa — token egasining filiali avtomatik olinadi.** `"branch_id": 0` — **kompaniya narxi**: token kompaniyasining barcha filiallari uchun default. `branch_external_id` bilan birga kelsa bir xil filialni ko'rsatishi shart |
| `currency` | string | yo'q | valyuta, default `UZS` |

> **Narx darajalari:** `filial narxi` → `kompaniya narxi (branch_id: 0)` → `umumiy narx` (faqat SUPERADMIN kompaniyasiz yuborganda). Har bir narx qatori kompaniyaga bog'lanadi — bir kompaniya boshqasining narxini ko'rmaydi va o'zgartira olmaydi.
>
> **Tarozi sloti:** tarozi 16 bitlik PLU oladi (65 535), katalog esa 80 000 dan oshiq — shuning uchun slot tovar kodi emas, kompaniyaning tovarga bergan joyi. Ishlab turgan tovarlarga slotni narxsiz biriktirish mumkin: `{"product_external_id": "76315", "scale_plu": 1234}` (narx o'zgarmaydi). Slot boshqa tovarda band bo'lsa element `errors[]` ga tushadi — avval o'shanikini bo'shating (`"scale_plu": null`) yoki boshqa raqam bering. Slot o'zgarganda tovar kassaga keyingi delta sinxronizatsiyada qayta keladi. `PATCH /sync/from-1c` PRICE uchun ham xuddi shu tanani qabul qiladi (natija POST bilan bir xil).
>
> **Ko'rinish qoidasi:** tovar kompaniya katalogida (POS, `GET /sync/catalog`, `GET /products`) **faqat shu kompaniya narx kiritganidan keyin** paydo bo'ladi. Shuning uchun tartib: avval PRODUCT, keyin PRICE — narx kelmaguncha tovar POS'da ko'rinmaydi (bu xato emas, kutilgan holat). Boshqa kompaniyaning tovariga narx qo'yish taqiqlanadi (`errors[]` ga tushadi); umumiy (kompaniyasiz) spravochnik tovarlariga har kim o'z narxini qo'yishi mumkin.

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
| `quantity` | qty | **ha** | **absolut qoldiq** (delta emas!): `120` = omborda hozir 120 dona bor. MXSell farqni o'zi hisoblab `stock_movements` tarixiga `ADJUSTMENT` sifatida yozadi — tarix yo'qolmaydi. Tarozili tovarda kasrli: `"45.500"` |
| `document_id` | string | yo'q | 1C hujjat raqami (`"ПН-000123"` kirim, `"СП-000045"` chiqim). **Berilsa item'ning ma'nosi o'zgaradi** — pastga qarang |
| `branch_external_id` | string | yo'q | **filial qo'riqchisi** — filialning 1C kodi. Berilsa ombor aynan shu filialniki ekani tekshiriladi: `"001"` (Oqtepa ombori) + `"branch_external_id": "3"` (Сафаробод) → element **rad etiladi, yozilmaydi**. Filialni ombor belgilaydi, bu maydon adashishdan saqlaydi. Tavsiya: har doim yuboring |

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

Nima bo'ladi:
- **istalgan** hujjat tuzatiladi — 13 tadan 9-chisi ham. Farq (`yangi − eski`) o'sha qatorga ham, joriy qoldiqqa ham qo'llanadi; qolgan 12 tasi va oradagi sotuvlar joyida. Masalan hujjat `5` edi, `8` ga tuzatildi → qoldiq `+3`;
- yozuv o'chirilmaydi, yangi qator yaratilmaydi — eski miqdor qator izohida qoladi;
- tarix yig'indisi har doim joriy qoldiqqa teng;
- hujjat topilmasa element `errors[]` ga tushadi, qolganlari bajariladi. Faqat o'z kompaniyasi ombori;
- javob POST bilan bir xil: `processed / updated / errors[]`, `created` doim `0`;
- takror `PATCH` zararsiz (bir xil miqdor → o'zgarish yo'q);
- kassa yangi qoldiqni keyingi delta sinxronizatsiyada oladi.

Qoida 1C uchun: **hujjat 1C da to'g'irlandi → o'sha `document_id` bilan `PATCH`** (yoki xuddi shu tana bilan qayta `POST` — natija bir xil).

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
| `from_warehouse_external_id` | **ha*** | qaysi ombordan (*yoki `from_warehouse_id`) |
| `to_warehouse_external_id` | **ha*** | qaysi omborga (*yoki `to_warehouse_id`) |
| `items[].product_external_id` | **ha*** | tovar (*yoki `product_id`) |
| `items[].quantity` | **ha** | miqdor > 0, kasr mumkin |
| `note` | yo'q | izoh, tarixda ko'rinadi |

Qoidalar:
- **butun hujjat yoki o'tadi, yoki yozilmaydi**: tovar topilmasa, miqdor noto'g'ri bo'lsa yoki manba omborda qoldiq yetmasa — `400` (to'g'ridan-to'g'ri yo'lda) / `errors[]` (from-1c da), hech narsa o'zgarmaydi;
- ikkala ombor token kompaniyasiniki bo'lishi shart; `from` ≠ `to`;
- o'sha `document_id` **qayta** kelsa — almashtiriladi: har tovar bo'yicha farq qo'llanadi, hujjatdan chiqib ketgan tovar 0 ga qaytariladi, ikki marta ko'chirilmaydi. `PATCH` ham xuddi shu;
- javobda `stocks[]` — har tovar bo'yicha ko'chirishdan keyingi qoldiq: `from_quantity` (manbada qolgani), `to_quantity` (qabul qiluvchida bo'lgani);
- kassalar yangi qoldiqni keyingi delta sinxronizatsiyada oladi. Admin panelda ombor sahifasida "Boshqa omborga o'tkazish" — xuddi shu mantiq.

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
      "balance": -250000
    }
  ]
}
```

| Kalit | Tip | Majburiy | Izoh |
|---|---|---|---|
| `external_id` | string | **ha** | 1C dagi kontragent kodi/GUID — upsert kaliti. Sotuvda `customer_external_id` sifatida 1C ga qaytadi |
| `name` | string | **ha** | mijoz nomi / F.I.Sh. |
| `phone_number` | string | yo'q | telefon (`+998...`) — POS da mijozni qidirish uchun |
| `card_number` | string | yo'q | chegirma/lo'yallik kartasi raqami — POS da karta skanerlashda qidiriladi (unikal) |
| `balance` | money | yo'q | 1C dagi UZS saldo (eski usul, ishlashda davom etadi): manfiy = mijoz qarzdor. **Yuborilsa MXSell balansini to'liq qayta yozadi** |
| `balances` | obyekt | yo'q | **Dinamik multivalyuta balanslar**: `{"UZS": -250000, "USD": 120.5, "EUR": 40}` — kalit istalgan valyuta kodi (2-10 belgi, harf/raqam/_, katta harfda tavsiya etiladi). Har valyuta alohida saqlanadi va upsert qilinadi; yangi valyuta uchun hech narsa sozlash shart emas. `UZS` kaliti yuborilsa asosiy `balance` ham shu qiymatga tenglashtiriladi. Noto'g'ri kod/summa `errors[]` ga tushadi |
| `company_id` | id | yo'q | faqat SUPERADMIN token uchun |

### 2.8 PROMOTION — aksiya

```json
{
  "entity_type": "PROMOTION",
  "items": [
    {
      "external_id": "1C-PROMO-01",
      "name": "Ichimliklarga 10% chegirma",
      "discount_type": "PERCENT",
      "value": 10,
      "is_active": true,
      "branch_id": null
    },
    {
      "external_id": "1C-PROMO-02",
      "name": "Coca-Cola aksiya narxi",
      "discount_type": "FIXED_PRICE",
      "value": 13000,
      "is_active": true,
      "branch_id": 2
    }
  ]
}
```

| Kalit | Tip | Majburiy | Izoh |
|---|---|---|---|
| `external_id` | string | **ha** | 1C dagi aksiya kodi/GUID — upsert kaliti |
| `name` | string | **ha** | aksiya nomi (POS chekida ko'rsatilishi mumkin) |
| `value` | money/son | **ha** | chegirma qiymati — ma'nosi `discount_type` ga bog'liq (quyida) |
| `discount_type` | enum | yo'q | `PERCENT` (default) — `value` foiz (10 = 10% chegirma); `AMOUNT` — `value` so'mda ayirma (5000 = 5000 so'm arzon); `FIXED_PRICE` — `value` yangi qat'iy narx (13000 = aksiya narxi 13 000 so'm) |
| `is_active` | bool | yo'q | `false` = aksiya to'xtatilgan (POS katalogiga tushmaydi) |
| `branch_id` | id | yo'q | berilsa — faqat shu filialda amal qiladi; **berilmasa — umumiy** (hamma filiallarda). Tekshiriladi (mavjudlik + o'z kompaniyasi) |
| `company_id` | id | yo'q | faqat SUPERADMIN token uchun |
| `branch_external_id` | string | yo'q | aksiyaning filiali — **1C kodi** bilan (o'qishdagi `branch-data/{kod}` kabi); `branch_id` (ichki raqam) o'rniga yoki u bilan birga. Berilmasa — token filiali |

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

Filial token kompaniyasiga bog'lanadi; boshqa kompaniya filialini o'zgartirishga urinish `errors[]` ga tushadi.

### 2.11 Muhim semantika

- **Tavsiya etilgan yuborish tartibi** (bog'lamlar topilishi uchun): `CATEGORY` → `BRAND` → `WAREHOUSE` → `CASHBOX` → `PRODUCT` → `PRICE` → `STOCK` → `CUSTOMER` → `PROMOTION`;
- Bitta so'rovda tavsiya: **≤ 1000 element** (PRODUCT/PRICE/STOCK/CUSTOMER bulk rejimda yoziladi — 500 talik paket ~1 sekundda qabul qilinadi);
- MXSell da o'chirilgan yozuv 1C dan qayta kelsa — **avtomatik tiklanadi** (1C katalogning yagona manbai);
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
| `external_id` | **ha*** | sotuvning POS raqami — `GET /api/v1/sales/` da `external_id` (*yoki `sale_id` — MXSell `id` si) |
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
- markirovka kodlari yana `IN_STOCK`;
- **fiskal chek** (`fiscal_status: "DONE"`) MXSell tomonidan bekor qilinmaydi — buni 1C yoki kassa fiskal moduli qiladi;
- 1C dan kelgan bekor qilish 1C ga **qaytarib yuborilmaydi**. Kassa yoki admin paneldan qilingan bekor qilish esa B yo'nalishda `operation: "CANCEL"` bo'lib boradi (3.1.1);
- kassalar keyingi sinxronizatsiyada sotuvni `CANCELLED` holatida ko'radi (jurnalda «Bekor qilingan», hisobotdan chiqadi) va yangi qoldiqni oladi.

#### 2.12.1 Bitta sotuv — `POST /api/v1/sales/{id}/cancel`

Kassa dasturi va admin panel uchun. Tana ixtiyoriy: `{ "reason": "...", "cancelled_at": "...", "onec_document_id": "..." }`. Javob — yuqoridagi `sales[]` elementining o'zi. Huquqlar: kassir/sotuvchi faqat **o'z** sotuvini, sotuvdan `SALE_CANCEL_WINDOW_MINUTES` (standart 30) daqiqa ichida (`403`); menejer/admin — kompaniyasidagi istalgan sotuvni. Qaytarish hujjati bor sotuv — `400`. Admin panelda sotuv sahifasida «Sotuvni bekor qilish» tugmasi (ADMIN/SUPERADMIN).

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
| `customer_external_id` / `customer_id` / `clear_customer: true` | yo'q | mijozni almashtirish yoki olib tashlash |
| `sold_at` | yo'q | ISO 8601 |
| `onec_document_id` | yo'q | 1C hujjat raqami |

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

---

## 3. B yo'nalish — MXSell → 1C (operatsiyalar)

1C dasturchisi yaratishi kerak bo'lgan **yagona universal HTTP-servis**. Worker unga har bir sotuv/qaytarishni alohida POST bilan yuboradi:

```
POST {ONEC_SYNC_URL}
Authorization: Basic b25lY191c2VyOjEyMw==
Content-Type: application/json
```

Konvert har doim bir xil: `entity_type` (`SALE` yoki `RETURN`, kelajakda `PAYMENT`, `MARKING`), `operation` (`CREATE`; sotuv bekor qilinganda `CANCEL` — 3.1.1; tahrirlanganda `UPDATE` — 3.1.2), `external_id` (idempotentlik kaliti) va `data`.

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
| `cashier_1c_id`, `cashier_name` | **kim sotgani**: xodimning 1C kodi (`users.user_1c_id`) va ismi. Kod biriktirilmagan xodimda `cashier_1c_id: null` bo'ladi, ism baribir keladi |
| `payments[].cashbox_external_id` | **aralash to'lovda har qator o'z kassasiga tushadi** — masalan yarmi naqd kassaga, yarmi Click kassasiga. POS kassa ko'rsatmasa sotuv kassasi olinadi, ya'ni qiymat hech qachon yo'qolmaydi |
| `customer_id`, `customer_external_id` | mijozsiz sotuvda `null` |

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

### 3.3 PAYMENT — mijozning qarz to'lovi

Mijoz qarzini to'laganda (sotuvsiz, alohida to'lov) MXSell buni ham 1C ga yuboradi:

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

### 3.4 1C nima qaytarishi kerak

Javob `200` (yoki `201`):

```json
{
  "document_id": "РТ-000123"
}
```

- `document_id` ixtiyoriy, lekin **juda tavsiya etiladi** — MXSell uni sotuvga bog'lab saqlaydi (`sales.onec_document_id`), sverka shunga qurilgan;
- **Takroriy `external_id`** — yangi hujjat yaratmasdan o'sha `200` + mavjud `document_id` qaytarilsin;
- **`4xx`/`5xx` yoki timeout** — worker yozuvni `PENDING` da qoldirib keyingi siklda qayta uradi (10 urinishgacha). Xato tanasi `sync_queue.error` va `sync_logs` da saqlanadi;
- 1C validatsiya xatosi (masalan noma'lum tovar) — `400` + tushunarli matn qaytaring:

```json
{ "error": "Tovar topilmadi: 1C-P-999" }
```

### 3.4 1C servisini lokal test qilish

1C servisini worker'siz tekshirish uchun xuddi worker yuboradigan so'rovni qo'lda yuboring:

```bash
curl -s -X POST http://1C-SERVER/hs/mxsell/api/sync \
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

---

## 6. Ishga tushirish tartibi

1. MXSell adminidan 1C uchun `ADMIN` foydalanuvchi (login/parol) olinadi — A yo'nalish uchun;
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
- [ ] 1C servisi 30 soniyadan tez javob beradi (aks holda worker timeout → retry)
- [ ] Yakuniy test: offline to'plangan 500+ sotuvli bulk oqim dublikatlarsiz qabul qilinadi

---

Savollar: backend jamoasi — torex.amaki@gmail.com
