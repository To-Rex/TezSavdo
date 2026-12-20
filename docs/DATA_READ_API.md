# MXSell'dan ma'lumot olish — sodda qo'llanma

Bu hujjat **1C (yoki boshqa tashqi tizim) MXSell'dagi ma'lumotlarni qanday o'qib olishini** tushuntiradi.

Yonidagi hujjatlar:
- [1C_RETAIL_API.md](1C_RETAIL_API.md) — **yozish**: 1C → MXSell yuklash (tovar, narx, qoldiq, mijoz...) va MXSell → 1C sotuvlar;
- [DATABASE_MAP.md](DATABASE_MAP.md) — **baza xaritasi**: jadvallar, bog'lanishlar, tozalash skriptlari.

---

## 1. Tizim qanday ishlaydi — bir qarashda

```
1C  ⇄  MXSell server  ⇄  Do'kondagi POS kassalar
```

- **1C** va **MXSell** — ikkita alohida tizim. Ikkalasida ham kompaniya va filiallar bor.
- 1C MXSell'ga katalog **yuklaydi** (tovar, narx, qoldiq, mijoz...).
- MXSell 1C'ga sotuv, qaytarish va qarz to'lovlarini **o'zi yuborib turadi**; 1C xohlasa istalgan ma'lumotni **o'zi tortib oladi** — bu hujjat ana shu "olish" haqida.

**Ikkala tizimni bitta narsa bog'laydi — `external_id`, ya'ni 1C'ning o'z kodi.** 1C nima yuklagan bo'lsa (tovar "1732", ombor "002", mijoz "K-0001") — hamma javoblarda o'sha kod qaytadi. 1C hech narsani taxmin qilmaydi.

---

## 2. To'rtta oddiy qoida

**1-qoida. Token = kim ekaningiz.**
Har so'rovda token yuboriladi. Token qaysi kompaniyaniki bo'lsa — javobda **faqat o'sha kompaniya ma'lumoti** keladi. Boshqa kompaniyanikini olish umuman mumkin emas. Token filialga ham biriktirilgan bo'lsa — javob **o'sha filial kesimida** keladi (4-qoida). (SUPERADMIN hamma narsani ko'radi.)

**2-qoida. Filialni 1C kodi ajratadi.**
Filialga "1C kodi" biriktiriladi (admin panelda filial ochganda kiritiladi, yoki 1C `BRANCH` paketi yuboradi). Har bir sotuv 1C'ga shu kod bilan qaytadi:

```json
{ "external_id": "SALE-7821", "branch_external_id": "F-01",
  "warehouse_external_id": "002", "cashbox_external_id": "K-01" }
```

Kassa dasturi filial/omborni yubormasa ham xavotir yo'q — server ularni **kassirning filialidan avtomatik to'ldiradi** (filialda yagona ombor bo'lsa). Sharti bitta: har kassir o'z filialiga biriktirilgan bo'lsin.

**Yozishda ham xuddi shu kod ishlaydi.** 1C narx, ombor, kassa yoki aksiya yuborganda item'ga `branch_external_id` qo'yadi — o'qishdagi `branch-data/{kod}` ning aynan o'zi:

```json
POST /api/v1/sync/from-1c
{ "entity_type": "PRICE",
  "items": [ { "product_external_id": "76315", "price": 100000, "branch_external_id": "1" },
             { "product_external_id": "76307", "price": 90000,  "branch_external_id": "2" } ] }
```

Shunda **bitta 1C hisobi** bilan barcha filiallarga yuboriladi — "qaysi hisobdan yubordim" degan xavotir yo'q. Uchta yo'l bir vaqtda ishlaydi, hech biri boshqasini buzmaydi:

| Item'da nima bor | Narx/ombor/kassa qaysi filialga tushadi |
|---|---|
| hech narsa | token egasining filiali (avvalgidek) |
| `branch_id: 14` | MXSell ichki raqami (avvalgidek) |
| `branch_external_id: "1"` | filialning 1C kodi — token filialidan ustun |

Kod token kompaniyasi ichida qidiriladi: begona kompaniya filialining kodi `errors[]` ga tushadi, yozilmaydi. `STOCK` da bu kerak emas — u ombor kodi (`warehouse_external_id`) orqali keladi, ombor o'z filialini biladi. Batafsil: [1C_RETAIL_API.md](1C_RETAIL_API.md) 2.3, 2.5, 2.8, 2.9.

**3-qoida. Tovar — umumiy katalog, narx — sizniki.**
Tovarlar bazasi (74 mingdan ortiq oziq-ovqat) hamma kompaniya uchun **bitta umumiy spravochnik**. Lekin tovar sizga **faqat siz unga narx kiritganingizdan keyin** ko'rinadi. Narxlaringiz faqat sizga ko'rinadi.

> Shuning uchun "tovar yukladim, lekin ro'yxat bo'sh" — xato emas: hali **narx yuborilmagan**. PRICE kiritilishi bilan tovar paydo bo'ladi.

**4-qoida. Narx qaysi filialga kiritilgan bo'lsa — tovar o'sha filialda ko'rinadi.**
Foydalanuvchi filialga biriktirilgan bo'lsa (`branch_id`), u **faqat o'z filiali narxini** oladi — qo'shni filialning narxi ham, u orqali tovari ham ko'rinmaydi. Uch xil narx bor:

| Narx qatori | Kimga ko'rinadi |
|---|---|
| `branch_id` = filial | faqat o'sha filialga |
| `branch_id` bo'sh, `company_id` = kompaniya | kompaniyaning **barcha** filiallariga |
| ikkalasi ham bo'sh | hammaga (milliy umumiy narx) |

1C `PRICE` yuborganda `branch_id` ko'rsatmasa — narx **token egasining filialiga** bog'lanadi. Butun kompaniya bo'ylab bir xil narx kerak bo'lsa, `branch_id: 0` yuboriladi.

Xuddi shu qoida qoldiq (ombor orqali), kassa va aksiyalarga ham tegishli. Filialga biriktirilmagan foydalanuvchi (masalan agent) avvalgidek butun kompaniya kesimini ko'radi.

> **Ombor va kassa uchun yumshoq qoida:** agar filialga hali ombor yoki kassa biriktirilmagan bo'lsa, ish to'xtab qolmasligi uchun kompaniya darajasi ko'rinadi. Filialga o'z kassasi qo'shilishi bilan ro'yxat avtomatik toraadi.
>
> **Kassa qo'riqchisi:** sotuv yoki qaytarish **boshqa filialning** kassasi bilan kelsa (masalan, Oqtepa kassiri Асосий filialning «Naqd pul» kassasini ko'rsatsa) backend uni `400` bilan rad etadi: `cashbox 7 (Naqd pul) belongs to branch 1 (Асосий филиал), but the sale is for branch 2 (Oqtepa filial)`. Filialsiz (kompaniya darajasidagi) kassa hamma filial uchun ochiq. Shuning uchun har filialga o'z kassalarini `CASHBOX` + `branch_external_id` bilan yuboring.

**5-qoida. Qoldiq ikki xil keladi — surat va hujjat.**
1C `STOCK` yuborganda item'da `document_id` bo'lmasa — bu **surat** ("hozir shuncha bor"), qoldiq shu raqamga tenglanadi. `document_id` bo'lsa — bu **hujjat** (kirim `+5` / chiqim `−2`), qoldiqqa **qo'shiladi** va tarixda o'z raqami bilan turadi. Xato hujjat `PATCH` bilan istalgan vaqtda tuzatiladi (8-bo'lim). Har ikkala holatda ham qoldiq o'qilganda bitta raqam — `stocks.quantity`, tarix esa `stock-movements` da.

**6-qoida. Tarozi sloti — kompaniyaniki.**
Tarozi PLU raqami 16 bitlik (1…65 535), katalog esa 80 000 dan oshiq. Shuning uchun 1C tarozili tovarga **slot** beradi (`PRICE` item'ida `scale_plu`), va u har narx qatorida `scale_plu` bo'lib qaytadi. Slot kompaniya ichida noyob, kompaniyalar orasida takrorlanishi mumkin — kassa faqat o'z kompaniyasi narxini oladi, begona slot unga hech qachon kelmaydi. Kassa taroziga `external_id` o'rniga slotni yozadi; slotsiz tovarda avvalgidek `external_id`.

---

## 3. Kirish (token olish)

```
POST /api/v1/authentication/login
Content-Type: application/json
```

```json
{ "email": "onec@mxsoft.uz", "password": "parol123" }
```

Javob:

```json
{ "access_token": "eyJhbGci...", "refresh_token": "eyJhbGci..." }
```

Keyin **har** so'rovda:

```
Authorization: Bearer eyJhbGci...
```

Token eskirsa (`401`) — `POST /api/v1/authentication/refresh-token` ga `{"refresh_token": "..."}` yuboriladi.

> Tokensiz hech qanday ma'lumot berilmaydi (`401`). 1C uchun panelda kompaniyaga biriktirilgan alohida **ADMIN** foydalanuvchi ochiladi.

---

## 4. Katalogni olish — bitta so'rovda hammasi

```
GET /api/v1/sync/catalog?limit=1000
```

Javobda beshta ro'yxat birga keladi: `products` (narxlari va shtrix-kodlari bilan), `stocks`, `warehouses`, `customers` (balanslari bilan), `promotions`; har biri uchun `has_more` (davomi bormi) va `last_id`.

**To'liq olish (birinchi marta):**

```
1. GET /sync/catalog?limit=1000
2. Javobdagi server_time ni saqlab qo'ying
3. has_more=true bo'lsa: GET /sync/catalog?limit=1000&after_id={last_id}
4. has_more hammasi false bo'lguncha davom eting
```

**Faqat o'zgarganlarni olish (kundalik):**

```
GET /api/v1/sync/catalog?updated_after=2026-08-29T12:00:00
```

`updated_after` ga **avvalgi javobdagi `server_time`** ni qo'ying (o'z soatingizni emas!). O'chirilganlar `deleted_at` belgisi bilan keladi — ularni o'z tomonda yashirasiz.

Parametrlar: `updated_after`, `warehouse_id`, `limit` (default 1000, max 5000), `after_id`, `offset`.

**Filial kesimi avtomatik:** token filialga biriktirilgan bo'lsa, `products` — faqat shu filialga narxi bor tovarlar, `prices[]` — faqat shu filialning (va kompaniya umumiy) narx qatorlari, `stocks`/`warehouses` — shu filial omborlari, `promotions` — shu filialniki va butun kompaniyaniki. Hech qanday parametr kerak emas.

Tovar ichidagi narx qatori:

```json
{ "id": 1, "external_id": "76315", "name": "Kolbasa", "is_weighted": true, "unit": "кг",
  "barcodes": [ { "barcode": "4780000000017" } ],
  "prices": [ { "id": 94, "branch_id": 15, "branch_external_id": "2",
                "price": "100000.00", "currency": "UZS",
                "scale_plu": 1234 } ] }
```

`scale_plu` — tarozi sloti (6-qoida); 1C bermagan bo'lsa `null`. Qoldiq qatori: `{ "product_id": 1, "product_external_id": "76315", "warehouse_id": 5, "warehouse_external_id": "001", "quantity": "1.870" }` — 3 xona kasr aniqligida.

---

## 5. Sotuvlarni olish

**Asosiy yo'l — o'zi keladi.** MXSell har sotuvni sizning qabul servisingizga (`ONEC_SYNC_URL`) avtomatik POST qiladi ([1C_RETAIL_API.md](1C_RETAIL_API.md), 3-bo'lim).

**Qo'shimcha yo'l — o'zingiz tortib olasiz:**

```
GET /api/v1/sales/?synced_to_1c=false&limit=100
```

Javob elementi:

```json
{
  "id": 8100,
  "external_id": "SALE-7821",
  "branch_id": 2,            "branch_external_id": "F-01",
  "warehouse_id": 4,         "warehouse_external_id": "002",
  "cashbox_id": 6,           "cashbox_external_id": "K-01",
  "customer_id": 15,         "customer_external_id": "K-0001",
  "cashier_id": 191,         "cashier_1c_id": 4242,
  "cashier_name": "Vali Aliyev",
  "total_amount": "30000.00",
  "discount_amount": "0.00",
  "debt_amount": "10000.00",
  "paid_amount": "20000.00",
  "status": "COMPLETED",
  "fiscal_status": "NOT_REQUIRED",
  "sold_at": "2026-08-29T11:40:00",
  "synced_to_1c": false,
  "items": [
    { "product_id": 1250, "product_external_id": "1732",
      "quantity": "2.000", "price": "15000.00",
      "discount": "0.00", "amount": "30000.00" }
  ],
  "payments": [
    { "payment_type": "CASH", "amount": "20000.00",
      "cashbox_id": 6, "cashbox_external_id": "K-01" },
    { "payment_type": "DEBT", "amount": "10000.00",
      "cashbox_id": 6, "cashbox_external_id": "K-01" }
  ]
}
```

**Filtrlar:** `branch_id`, `cashbox_id`, `customer_id`, `sale_status` (`COMPLETED`/`RETURNED`/`PARTIAL_RETURN`/`CANCELLED`), `synced_to_1c`, `has_debt`, `skip`, `limit`.

Bekor qilingan sotuv (`status: "CANCELLED"`) ro'yxatda qoladi va `cancelled_at`, `cancelled_by`, `cancel_reason` bilan keladi — uni hisobga olmang (pastda «Sotuvni bekor qilish»).

Bitta sotuv: `GET /api/v1/sales/by-external-id/SALE-7821` yoki `GET /api/v1/sales/{id}`.

> **`debt_amount` / `paid_amount`** — sotuvning qancha qismi qarzga qolgani va qanchasi to'langani. "Qarzga olinganmi?" degan savolga javob uchun `payments[]` ni sanab o'tirish shart emas. Aralash to'lovda ham to'g'ri bo'linadi.

### Qaytarishlar

```
GET /api/v1/returns/?limit=100
```

```json
{
  "external_id": "RET-101",
  "sale_id": 8100,           "sale_external_id": "SALE-7821",
  "branch_id": 2,            "branch_external_id": "F-01",
  "warehouse_id": 4,         "warehouse_external_id": "002",
  "cashbox_id": 6,           "cashbox_external_id": "K-01",
  "customer_id": 15,         "customer_external_id": "K-0001",
  "cashier_1c_id": 4242,     "cashier_name": "Vali Aliyev",
  "total_amount": "15000.00",
  "discount_amount": "1000.00",
  "reason": "Sifatsiz mahsulot",
  "returned_at": "2026-08-29T12:10:00",
  "items": [
    { "product_id": 1250, "product_external_id": "1732",
      "quantity": "1.000", "price": "16000.00",
      "discount": "1000.00", "amount": "16000.00" }
  ],
  "payments": [
    { "payment_type": "CASH", "amount": "15000.00",
      "cashbox_id": 6, "cashbox_external_id": "K-01" }
  ]
}
```

Qaytarishdagi `payments[]` — **pul qaysi kassadan chiqqani** (`DEBT` turi: pul berilmay mijoz qarzi kamaytirilgani). Filtr: `sale_id`, `skip`, `limit`.

### Sotuvni bekor qilish (storno)

Adashib urilgan sotuvni 1C o'zi bekor qila oladi. Sotuv **o'chirilmaydi**: `status` → `CANCELLED`, tovar omborga qaytadi, mijozning shu sotuvdan qolgan qarzi yopiladi, hisobotlarga kirmaydi. Qaytarish (return) dan farqi: qaytarish alohida hujjat, hisobotda sotuv ham, qaytarish ham qoladi; bekor qilish esa sotuvni «bo'lmagan» qiladi.

```
POST /api/v1/sync/from-1c
{ "entity_type": "SALE_CANCEL",
  "items": [ { "external_id": "SALE-7821", "branch_external_id": "3",
               "reason": "Кассир хато урган", "onec_document_id": "СТ-000012" } ] }
```

Javobda `sales[]` — har sotuv bo'yicha: `status`, `cancelled_at`, `cancelled_by` (`"1C"`), `restored_stocks[]` (tovar, ombor kodi, qaytgan miqdor, yangi qoldiq), `reversed_payments[]` (kassir mijozga qaytaradigan naqd/karta), `customer_debt_reversed`. Keyin `GET /api/v1/sales/` da shunday ko'rinadi:

```json
{ "id": 8100, "external_id": "SALE-7821", "status": "CANCELLED",
  "cancelled_at": "2026-09-08T11:42:00", "cancelled_by": "1C",
  "cancel_reason": "Кассир хато урган", "onec_document_id": "СТ-000012",
  "total_amount": "160000.00", "sold_at": "2026-09-08T11:30:05" }
```

Qoidalar: qayta yuborilsa hech narsa o'zgarmaydi (`already_cancelled: true`); qaytarish hujjati bor sotuv bekor qilinmaydi (`errors[]`); `branch_external_id` bersangiz sotuv shu filialniki ekani tekshiriladi; fiskal chek chiqqan bo'lsa (`fiscal_status`) uni 1C/kassa bekor qiladi. Kassa yoki admin paneldan bekor qilingan sotuv 1C ga `operation: "CANCEL"` bilan keladi. To'liq: [1C_RETAIL_API.md](1C_RETAIL_API.md) 2.12 va 3.1.1.

### Sotuvni tahrirlash (tarix bilan)

Xato urilgan sotuvni bekor qilmasdan to'g'rilash ham mumkin — tovar miqdori/narxi, chegirma, to'lovlar, mijoz, sana:

```
POST /api/v1/sync/from-1c
{ "entity_type": "SALE_UPDATE",
  "items": [ { "external_id": "SALE-7821", "branch_external_id": "3", "revision": 0, "reason": "2 кг эмас, 3 кг",
               "items": [ { "product_external_id": "1732", "quantity": "3.000", "price": "50000" } ],
               "payments": [ { "payment_type": "CASH", "amount": "150000", "cashbox_external_id": "K-01" } ] } ] }
```

Faqat yuborilgan maydonlar o'zgaradi; `items[]`/`payments[]` berilsa to'liq almashadi. Qoldiq va mijoz qarzi farq qadar to'g'rilanadi. **Hech narsa o'chirilmaydi**: har tahrir `sale_revisions` da (oldingi/keyingi holat, kim, qachon, nega, nima o'zgargani), sotuvda `revision` oshadi — `GET /api/v1/sales/{id}/history`. `GET /api/v1/sales/` da tahrirlangan sotuv `revision`, `edited_at`, `edited_by` bilan keladi. `revision` yuborsangiz eskirgan holat ustiga yozib qo'yishdan himoyalanasiz. Bekor qilingan va qaytarish hujjati bor sotuv tahrirlanmaydi. To'liq: [1C_RETAIL_API.md](1C_RETAIL_API.md) 2.13.

---

## 6. Mijozlar va qarz

| Nima kerak | So'rov |
|---|---|
| Mijozlar ro'yxati (balanslari bilan) | `GET /api/v1/customers/?search=Aliyev` |
| Bitta mijoz | `GET /api/v1/customers/15` |
| **Mijoz nima sotib olgan** — tovarlari, sanasi, qarzgami | `GET /api/v1/customers/15/sales` |
| Faqat **qarzga** olganlari | `GET /api/v1/customers/15/sales?has_debt=true` |
| Faqat **qarzsiz** (naqd/karta) olganlari | `GET /api/v1/customers/15/sales?has_debt=false` |
| Qarz harakati (olgan / to'lagan) | `GET /api/v1/customers/15/transactions` |
| **Yangi mijoz ochish** (avval 1C da, keyin MXSell da) | `POST /api/v1/customers/via-1c` |

### Yangi mijozni 1C orqali ochish

Kassada yangi mijoz qo'shilganda uni **avval 1C da** ochib, 1C bergan kod bilan MXSell ga yozish kerak — shunda sotuvlar 1C da to'g'ri mijozga tushadi.

```
POST /api/v1/customers/via-1c
Authorization: Bearer {token}
```

```json
{
  "client_name": "ООО TEST CLIENT24",
  "address": "г. Ташкент, ул. Амира Темура, 15",
  "phone": "+998901234563",
  "comment": "Создан через API"
}
```

Server nima qiladi:

1. Foydalanuvchi **kompaniyasining** 1C manziliga (`companies.base_url`) `.../hs/api/Orders/add_client` so'rovini yuboradi — **Basic auth** foydalanuvchining 1C login/paroli bilan;
2. 1C javobini kutadi:
   ```json
   { "error": null, "message": "success", "external_id": 28 }
   ```
3. **Faqat muvaffaqiyatda** mijozni bazaga o'sha `external_id` bilan yozadi va qaytaradi.

Xatolar aniq ajratilgan: 1C rad etsa (`error` bo'sh emas) — `400` va 1C ning xabari; 1C javob bermasa yoki HTTP xatosi — `502`; kompaniyada `base_url` yoki foydalanuvchida 1C login/parol sozlanmagan bo'lsa — `400` tushunarli izoh bilan. Har uch holatda ham **mijoz yaratilmaydi** — ikkala tizim bir-biriga mos qoladi.

> **Oddiy `POST /api/v1/customers/` ham xuddi shunday ishlaydi.** Kompaniyada 1C sozlangan bo'lsa (`base_url` + foydalanuvchining 1C login/paroli), u ham mijozni avval 1C da ochadi va o'sha kod bilan yozadi — ya'ni kassa dasturi yoki panel qaysi yo'ldan yaratsa ham mijoz 1C da paydo bo'ladi. Ikki istisno: `external_id` allaqachon berilgan bo'lsa (1C dan kelgan yozuv) va 1C sozlanmagan kompaniyalarda — u holda avvalgidek faqat bazaga yoziladi.

`/customers/{id}/sales` filtrlari: `has_debt`, `date_from`, `date_to`, `skip`, `limit`. Javob — 5-bo'limdagi sotuv formati (tovarlari, sanasi va `debt_amount`/`paid_amount` bilan).

**Mijozning joriy qarzi** — mijoz yozuvida:

```json
{ "external_id": "K-0001", "name": "Aliyev Vali",
  "balance": "-60000.00",
  "balances": [ { "currency": "UZS", "amount": "-60000.00" },
                { "currency": "USD", "amount": "-300.00" } ] }
```

Manfiy son — qarz. `balances[]` valyuta kesimida (`balance` — so'mdagi qiymat, moslik uchun).

**Qarz to'lovi tarixi** (`/transactions`):

```json
{ "transaction_type": "PAYMENT", "amount": "40000.00",
  "currency": "UZS", "payment_type": "CASH",
  "cashbox_id": 7, "cashbox_external_id": "K-02",
  "customer_external_id": "K-0001", "sale_external_id": null,
  "note": "Qisman to'lov", "created_at": "2026-09-01T15:20:00" }
```

Turlari: `SALE` (qarz oshgan), `PAYMENT` (to'lagan), `RETURN`, `BONUS`, `CORRECTION`.

> Qarz to'lovlari 1C ga **avtomatik ham yuboriladi** (`PAYMENT` turi bilan) — [1C_RETAIL_API.md](1C_RETAIL_API.md) 3.3-bo'lim.

---

## 7. Bitta filial kesimida — `branch-data`

Agar sizga **bitta filialning** hamma ma'lumoti kerak bo'lsa, uni filialning **1C kodi** orqali bitta joydan olish qulay:

```
GET /api/v1/branch-data/F-01/sales
Authorization: Bearer {token}
```

| So'rov | Nima qaytadi | Filtrlar |
|---|---|---|
| `/branch-data/{kod}/info` | filial haqida (nomi, kompaniya, id) | — |
| `/branch-data/{kod}/sales` | filial sotuvlari (items + payments bilan) | `sale_status`, `synced_to_1c`, `has_debt`, `customer_id`, `date_from`, `date_to` |
| `/branch-data/{kod}/returns` | filial qaytarishlari | — |
| `/branch-data/{kod}/warehouses` | filial omborlari | — |
| `/branch-data/{kod}/stocks` | filial omborlaridagi qoldiqlar | — |
| `/branch-data/{kod}/stock-movements` | qoldiq harakatlari tarixi | `product_id` |
| `/branch-data/{kod}/cashboxes` | filial kassalari | — |
| `/branch-data/{kod}/products` | filialga narxi kiritilgan tovarlar | `search` |
| `/branch-data/{kod}/prices` | filialga tegishli narxlar | `product_id` |
| `/branch-data/{kod}/customers` | kompaniya mijozlari (balanslari bilan) | `search` |
| `/branch-data/{kod}/promotions` | filialga tegishli aksiyalar | `is_active` |

Hammasida `skip`/`limit` bor. Misol:

```
GET https://market.mxsoft.uz/api/v1/branch-data/F-01/sales?has_debt=true&limit=100
Authorization: Bearer {token}
```

**Xavfsizlik:** token majburiy; faqat **o'z kompaniyangiz** filiallari ochiladi, begona kod `404` qaytaradi (filial bor-yo'qligi ham oshkor bo'lmaydi).

`/branch-data/{kod}/prices` va `/products` ham `scale_plu` ni qaytaradi; `/stock-movements` da har qator `document_id` va `document_type` bilan keladi (`1C_DOC` — 1C hujjati, `1C_SYNC` — 1C surati, `SALE` — kassa sotuvi, `ADMIN` — paneldan tuzatish).

---

## 8. Alohida ro'yxatlar

| Nima kerak | So'rov | Filtrlar |
|---|---|---|
| Tovarlar (narx + shtrix-kod bilan) | `GET /api/v1/products/` | `search`, `category_id`, `is_active` |
| Tovar shtrix-kod bo'yicha | `GET /api/v1/products/by-barcode/4780000000017` | — |
| Bitta tovar | `GET /api/v1/products/{id}` | — |
| Kategoriyalar / brendlar | `GET /api/v1/products/categories` · `/brands` | — |
| Narxlar | `GET /api/v1/products/prices` | `product_id`, `branch_id` |
| Omborlar | `GET /api/v1/warehouses/` | `branch_id` |
| Qoldiqlar | `GET /api/v1/warehouses/stocks` | `warehouse_id`, `product_id` |
| Qoldiq harakatlari tarixi | `GET /api/v1/warehouses/stock-movements` | `warehouse_id`, `product_id`, `document_id` — 1C hujjati raqami bo'yicha aynan o'sha qatorlar |
| Kassalar | `GET /api/v1/cashboxes/` | `branch_id`, `is_active` |
| Filiallar | `GET /api/v1/branches/` | — |
| Aksiyalar | `GET /api/v1/promotions/` | `is_active`, `branch_id` |
| Markirovka kodlari | `GET /api/v1/marking/` | `marking_status`, `product_id`, `sale_id` |
| Fiskal cheklar | `GET /api/v1/fiscal/receipts` | `receipt_status`, `sale_id` |
| 1C ga yuborish navbati | `GET /api/v1/sync/queue` | `queue_status` (`PENDING`/`DONE`/`FAILED`) |
| Sinxronlash jurnali | `GET /api/v1/sync/logs` | `direction` |

Sahifalash hamma joyda bir xil: `?skip=0&limit=100`, keyin `?skip=100&limit=100` — bo'sh `[]` kelguncha. (Faqat `/sync/catalog` da `offset`/`after_id` ishlatiladi.)

### Qoldiqni tuzatish — uch yo'l

| Yo'l | Qachon | Qanday |
|---|---|---|
| **1C hujjati bilan** (asosiy) | 1C da hujjat to'g'irlandi | `PATCH /api/v1/sync/from-1c` — `STOCK`, o'sha `document_id`, to'g'ri miqdor. Istalgan hujjat, so'nggisi shart emas; farq qoldiqqa qo'llanadi, oradagi sotuvlar saqlanadi ([1C_RETAIL_API.md](1C_RETAIL_API.md) 2.6.1) |
| **Surat bilan** | inventarizatsiya, "hammasini qayta tenglash" | `POST /sync/from-1c` — `STOCK` `document_id` siz; qoldiq shu raqamga tenglanadi, hujjatlar ustidan yozadi |
| **API / panel bilan** (farq) | qo'lda tuzatish | `POST /api/v1/warehouses/stocks/adjust` `{ "product_id", "warehouse_id", "quantity": -0.5, "movement_type": "ADJUSTMENT", "note": "..." }` — `quantity` **farq** (+/−), absolyut emas. Admin panelda ombor sahifasidagi "Qoldiq o'zgartirish" — xuddi shu |

Uchala holatda ham tarix (`stock-movements`) yo'qolmaydi. Narxni tuzatish — `PRICE` ni qayta yuborish (`POST` yoki `PATCH`, natija bir xil).

**Ombordan omborga ko'chirish** — `POST /api/v1/warehouses/stocks/transfer` (yoki `from-1c` da `STOCK_TRANSFER`): bitta hujjat, manbada `TRANSFER_OUT`, qabul qiluvchida `TRANSFER_IN`; qoldiq yetmasa butun hujjat rad; qayta yuborilsa almashadi; javobda ikkala ombordagi yangi qoldiq ([1C_RETAIL_API.md](1C_RETAIL_API.md) 2.6.2).

### Tarozi sloti (`scale_plu`)

Ishlab turgan tovarlarga slotni **narxsiz** biriktirish mumkin:

```json
POST /api/v1/sync/from-1c
{ "entity_type": "PRICE",
  "items": [ { "product_external_id": "76315", "scale_plu": 1234 },
             { "product_external_id": "76307", "scale_plu": 1235 } ] }
```

Narx o'zgarmaydi, faqat slot. Band slot → o'sha element `errors[]` ga tushadi; `null`/`0` → bo'shatish; 1…65 535. Slot `GET /api/v1/products/prices` va katalogdagi har narx qatorida `scale_plu` bo'lib qaytadi. Shart: tovarda o'sha kompaniya uchun narx allaqachon bo'lsin — aks holda tovar kassada ko'rinmaydi (3-qoida).

---

## 9. 1C kodlari — qayerda nima keladi

Javobdagi **har bir `*_id` yonida uning 1C kodi turadi**, shuning uchun moslik jadvali tuzish shart emas:

| Javob | Ichki id yonidagi kodlar |
|---|---|
| sotuv | `branch_external_id`, `warehouse_external_id`, `cashbox_external_id`, `customer_external_id`, `cashier_1c_id` + `cashier_name` |
| sotuv pozitsiyasi | `items[].product_external_id` |
| sotuv to'lovi | `payments[].cashbox_id` + `payments[].cashbox_external_id` |
| qaytarish | yuqoridagilarning hammasi + `sale_external_id` |
| tovar | `category_external_id`, `brand_external_id` |
| narx | `product_external_id`, `branch_external_id`, **`scale_plu`** (tarozi sloti) |
| qoldiq | `product_external_id`, `warehouse_external_id` |
| qoldiq harakati | `product_external_id`, `warehouse_external_id`, **`document_id`** (1C hujjati / sotuv raqami), `document_type` |
| ombor, kassa, aksiya | `branch_external_id` |
| mijoz tranzaksiyasi | `customer_external_id`, `sale_external_id`, `cashbox_external_id` |
| aksiya tarkibi | `products[].product_external_id` |
| markirovka | `product_external_id`, `warehouse_external_id`, `sale_external_id` |
| fiskal chek | `sale_external_id` |

Kod biriktirilmagan yozuvda qiymat `null` bo'ladi. Ichki id'lar (`product_id`, `cashbox_id`...) o'z joyida qoladi — hech narsa olib tashlanmagan.

---

## 10. To'liq nusxa olish

- **Butun bazani fayl qilib olish** (faqat SUPERADMIN): `GET /api/v1/database/export` — `pg_dump` fayli qaytadi.
- **CSV**: admin panel (`/retail-admin/`) har ro'yxat sahifasida CSV tugmasi bor — joriy filtr bo'yicha (tovar, sotuv, qaytarish, mijoz, qoldiq, harakatlar, sinxronizatsiya...). Excel uchun UTF-8 BOM bilan.

### Admin paneldagi qo'shimcha asboblar (SUPERADMIN)

- **API loglari** (`/retail-admin/api-logs`) — so'nggi so'rovlar: kim yuborgani (**1C → bizga**, kassa, mobil, brauzer), biz 1C ga yuborganlar, URL, tana, javob, davomiyligi. Filtr: yo'nalish, metod, holat, matn. Bufer cheklangan — shishmaydi, tezlikka ta'sir qilmaydi. 1C dasturchi uchun eng qulay diagnostika: "1C nima yubordi, server nima dedi" shu yerda.
- **Filialni tozalash** (Filiallar → «Tozalash…») — filialning sotuvlari, narxlari va qoldig'ini yangidek qilish; avval nima o'chishi ko'rsatiladi, 1C ga yetib bormagan sotuvlar haqida ogohlantiradi, CSV havolalari beradi, filial nomini yozib tasdiqlashni so'raydi. Batafsil — [DATABASE_MAP.md](DATABASE_MAP.md) §5.

---

## 10.1 Xato javobi qanday ko'rinadi

Har qanday xato (400/401/403/404/409/500) bir xil shaklda, **o'zbekcha izoh** bilan keladi:

```json
{ "detail": "Sotuv topilmadi: so'ralgan id yoki kod bazada yo'q (yoki sizning kompaniyangizga tegishli emas).",
  "message": "Sotuv topilmadi: ...",
  "error": { "status": 404, "code": "NOT_FOUND", "detail": "Sale not found",
             "path": "/api/v1/sales/999", "method": "GET", "request_id": "3f9c1a7b2d4e", "time": "2026-09-08T18:30:00" } }
```

`detail`/`message` — odamga ko'rsatiladigan matn; `error.code` — dastur uchun barqaror kod; `error.detail` — asl texnik matn; `error.request_id` — server logidagi shu so'rov (sarlavhada `X-Request-ID` ham bor). Validatsiya xatosida qo'shimcha `errors[]` (maydon, muammo, kelgan qiymat). Yozish (`from-1c`, `sync/pos`) javoblaridagi `errors[]` ham o'zbekcha, yonida `errors_raw[]` (asl matn) va `problems[]` (tur, element, kod, izoh). To'liq ro'yxat: [1C_RETAIL_API.md](1C_RETAIL_API.md) 0.4.

## 11. Ko'p so'raladigan savollar

**— 1C mendagi hamma ma'lumotni ololadimi?**
Ha — o'z kompaniyangizning hammasini: katalog, sotuvlar, qaytarishlar, qoldiqlar, mijozlar, qarzlar va tarix.

**— Filialni qanday ajratadi?**
Sotuvdagi `branch_external_id` (filialning 1C kodi), yoki `warehouse_external_id` / `cashbox_external_id` orqali — 2-bo'limdagi 2-qoida.

**— Bitta 1C hisobi bilan ikkala filialga narx yuborsam bo'ladimi?**
Ha — har item'ga `branch_external_id` (filialning 1C kodi) qo'ying. Qo'ymasangiz, narx token egasining filialiga tushadi — bir hisob bilan ikki filialga yuborib, hammasi bitta filialga tushib qolishining sababi shu. 2-qoida.

**— Mijoz nimani qarzga olganini qanday bilaman?**
`GET /customers/{id}/sales?has_debt=true` — 6-bo'lim. Har sotuvda `debt_amount` qancha qarz qolganini aytadi.

**— Kim sotgan?**
Har sotuvda `cashier_1c_id` (xodimning 1C kodi) va `cashier_name` (ismi).

**— Aralash to'lovda pul qaysi kassaga tushdi?**
`payments[]` da har qatorning o'z `cashbox_external_id` si bor — naqd bir kassaga, karta boshqasiga.

**— Boshqa kompaniya mening ma'lumotimni ko'radimi?**
Yo'q. Token faqat o'z kompaniyasini ochadi.

**— Bir kompaniyaning ikki filiali bir-birining tovarini ko'radimi?**
Yo'q. Kassir filialga biriktirilgan bo'lsa, u faqat o'z filialiga narx kiritilgan tovarlarni oladi. Ikkala filialga ham kerak bo'lgan tovar uchun narx `branch_id` siz (kompaniya darajasida) kiritiladi.

**— Tovar yuklandi lekin ko'rinmayapti?**
Narx kiritilmagan. PRICE yuboring — tovar shu zahoti ochiladi.

**— Delta so'rovga nimani qo'yaman?**
Avvalgi javobdagi `server_time` ni. O'z kompyuteringiz soatini emas.

**— Bir xil so'rovni ikki marta yuborsam?**
Hech nima — o'qish so'rovlari xavfsiz, yozishda `external_id` dublikatdan saqlaydi.

**— Qoldiq 1.818 kg — kasr saqlanadimi?**
Ha, 3 xona aniqlikda (`1.818`). Kassa ham kasr bilan ko'rsatadi (`1.82`), 1 kg dan kam qoldiq "tugagan" hisoblanmaydi.

**— 1C qoldiqni ikki-uch marta yuborsa?**
`document_id` siz (surat) — oxirgi raqam qoladi, qo'shilmaydi. `document_id` bilan (hujjat) — har yangi raqam qo'shiladi, bir xil raqam takror kelsa almashtiriladi, ikkilanmaydi. 5-qoida.

**— Noto'g'ri kiritilgan qoldiqni 1C dan qanday tuzataman?**
O'sha `document_id` bilan `PATCH /sync/from-1c` — 8-bo'lim, "Qoldiqni tuzatish".

**— Tarozi 65 535 dan ko'p tovarni olmaydi — nima qilamiz?**
`PRICE` da `scale_plu` yuboriladi — 6-qoida va 8-bo'lim. Faqat tarozili tovarlarga, kompaniya ichida noyob.

**— 1C so'rov yubordi, lekin natija yo'q — qayerdan ko'raman?**
Admin panel → API loglari → "1C dan kelgan" filtri: so'rovning tanasi va serverning javobi (`errors[]` bilan) ko'rinadi.

**— Xato kelsa?**
`401` — token yo'q yoki eskirgan (qayta kiring), `404` — topilmadi yoki sizga tegishli emas, `400` — so'rov xato (javobda har bir muammo o'zbekcha izoh bilan keladi).

**— Kassir adashib sotuv urib qo'ydi, o'chirsam bo'ladimi?**
O'chirilmaydi, bekor qilinadi: `SALE_CANCEL` (5-bo'lim). Sotuv `CANCELLED` bo'ladi, tovar omborga qaytadi, qarz yopiladi, hisobotdan chiqadi. Qaytarish hujjati ochilgan sotuvni bekor qilib bo'lmaydi.

**— Sotuvni tahrirlasam bo'ladimi?**
Ha — `SALE_UPDATE` (5-bo'lim). Tovar, to'lov, mijoz, sana o'zgaradi, qoldiq va qarz farq qadar to'g'rilanadi, oldingi holat tarixda qoladi (`/sales/{id}/history`).
