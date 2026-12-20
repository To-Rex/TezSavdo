# TezSavdo'dan ma'lumot olish — sodda qo'llanma

Bu hujjat **1C (yoki boshqa tashqi tizim) TezSavdo'dagi ma'lumotlarni qanday o'qib olishini** tushuntiradi.

Yonidagi hujjatlar:
- [1C_RETAIL_API.md](1C_RETAIL_API.md) — **yozish**: 1C → TezSavdo yuklash (tovar, narx, qoldiq, mijoz...) va TezSavdo → 1C sotuvlar;
- [DATABASE_MAP.md](DATABASE_MAP.md) — **baza xaritasi**: jadvallar, bog'lanishlar, tozalash skriptlari.

---

## 1. Tizim qanday ishlaydi — bir qarashda

```
1C  ⇄  TezSavdo server  ⇄  Do'kondagi POS kassalar
```

- **1C** va **TezSavdo** — ikkita alohida tizim. Ikkalasida ham kompaniya va filiallar bor.
- 1C TezSavdo'ga katalog **yuklaydi** (tovar, narx, qoldiq, mijoz...).
- TezSavdo 1C'ga sotuv, qaytarish va qarz to'lovlarini **o'zi yuborib turadi**; 1C xohlasa istalgan ma'lumotni **o'zi tortib oladi** — bu hujjat ana shu "olish" haqida.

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
| `branch_id: 14` | TezSavdo ichki raqami (avvalgidek) |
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

**Asosiy yo'l — o'zi keladi.** TezSavdo har sotuvni sizning qabul servisingizga (`ONEC_SYNC_URL`) avtomatik POST qiladi ([1C_RETAIL_API.md](1C_RETAIL_API.md), 3-bo'lim).

**Qo'shimcha yo'l — o'zingiz tortib olasiz:**

```
GET /api/v1/sales/?synced_to_1c=false&limit=100
GET /api/v1/sales/?mine=true            # faqat token egasi sotgan cheklar
GET /api/v1/sales/?cashier_id=193       # ma'lum kassirning cheklari
GET /api/v1/sales/?date_from=2026-10-03T00:00:00&date_to=2026-10-04T00:00:00   # davr (sotuv vaqti bo'yicha)
GET /api/v1/sales/summary?date_from=2026-10-03T00:00:00&date_to=2026-10-04T00:00:00  # shu ro'yxatning jami summasi
```

`date_from` (kiradi) / `date_to` (kirmaydi) — sotuv vaqti (`sold_at`, bo'lmasa `created_at`) bo'yicha, vaqt zonasiz
(kassa vaqti); berilmasa avvalgidek hamma davr. `GET /api/v1/sales/summary` xuddi shu filtrlar bilan butun
ro'yxatni sahifalashsiz hisoblaydi: `receipts` (hamma cheklar), `sales` / `revenue` / `debt` (faqat COMPLETED va
PARTIAL_RETURN — sotuv nuqtalari hisoboti va analitika bilan bir xil qoida), `cancelled` / `cancelled_amount`,
`returned` / `returned_amount` (to'liq qaytarilgan) va `by_day` (kunlar bo'yicha tushum). Kassa dasturidagi Sotuvlar
oynasi sarlavhasi shundan oladi.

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
      "product_name": "Non", "unit": "dona",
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

> **Qator maydonlari (`items[]`)** — `product_name` va `unit` sotuv paytidagi **snapshot**: tovar keyin qayta nomlansa
> yoki o'chirilsa eski chek o'zgarmaydi (snapshotsiz eski qatorda joriy tovar nomi, tovar ham yo'q bo'lsa `null`).
> `quantity` — `unit` birligida (3 xona), `price` — bir birlik narxi chegirmasiz (2 xona), `discount` — qatorning jami
> chegirmasi (aksiya `promo_discount` + kassir), `amount = quantity × price − discount`. Pul — `Decimal(2)` matn.

### Kursorli sahifalash — `GET /api/v1/sales/page`

`GET /sales/` `skip`/`limit` bilan ishlaydi va javobida `total`/`has_more` yo'q — ikki so'rov orasida yangi savdo
kelsa sahifalar siljiydi. Mobil/veb klient uchun kursorli variant (eski ro'yxat o'zgarmagan):

```
GET /api/v1/sales/page?limit=50&with_total=true                  # birinchi sahifa
GET /api/v1/sales/page?limit=50&cursor=MjAyNi0xMS0wMVQxNToyMDowMHw4MTAw   # keyingisi — javobdagi next_cursor
```

```json
{ "items": [ { "...": "GET /sales/ elementi bilan bir xil" } ],
  "has_more": true, "next_cursor": "MjAyNi0xMS0wMVQxNToyMDowMHw4MTAw", "total": 1240, "limit": 50 }
```

Filtrlar va ko'rinish qoidasi `GET /sales/` bilan bir xil (`branch_id`, `cashbox_id`, `customer_id`, `sale_status`,
`synced_to_1c`, `has_debt`, `cashier_id`, `mine`, `date_from`/`date_to`). Tartib: sotuv vaqti (`sold_at`, bo'lmasa
`created_at`) kamayish, teng vaqtda `id` kamayish — bir xil vaqtli cheklar ham barqaror. `next_cursor` — oxirgi
yozuvning (vaqt, id) juftligi; keyingi sahifa undan «eskiroq» yozuvlarni oladi, shuning uchun orada kelgan yangi savdo
takror yoki tushib qolish bermaydi (u keyingi birinchi sahifada chiqadi). `total` faqat `with_total=true` da
(qo'shimcha COUNT); sanash uchun `has_more` ga tayaning. Buzuq kursor — `400 CURSOR_INVALID`; oxirgi sahifada
`has_more: false`, `next_cursor: null`.

Bekor qilingan sotuv (`status: "CANCELLED"`) ro'yxatda qoladi va `cancelled_at`, `cancelled_by`, `cancel_reason` bilan keladi — uni hisobga olmang (pastda «Sotuvni bekor qilish»). O'chirilgan sotuv ham shunday keladi (`status: "CANCELLED"`), faqat yonida `removed_at`, `removed_by`, `remove_reason` to'lgan bo'ladi (`1C_RETAIL_API.md` 2.12b); oddiy bekor qilingan sotuvda bu uchtasi `null`.

Bitta sotuv: `GET /api/v1/sales/by-external-id/SALE-7821` yoki `GET /api/v1/sales/{id}`.

> **`debt_amount` / `paid_amount`** — sotuvning qancha qismi qarzga qolgani va qanchasi to'langani. "Qarzga olinganmi?" degan savolga javob uchun `payments[]` ni sanab o'tirish shart emas. Aralash to'lovda ham to'g'ri bo'linadi.

> **`cash_received` / `change_amount`** — qaytim, faqat chek uchun ma'lumot. Kassa mijozdan jamidan ko'p naqd olsa (100 000 → 90 000 lik xarid) shu ikkisini yuboradi: olingan 100 000 va qaytarilgan 10 000. `payments[]` va `paid_amount` esa sof 90 000 ni ko'rsatadi — hisob-kitob, qarz, hisobotlar o'zgarmaydi. Qaytimsiz sotuvda ikkalasi 0. 1C uchun `branch-data` eksportida bu maydonlar yo'q.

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

Qaytarishdagi `payments[]` — **pul qaysi kassadan chiqqani** (`DEBT` turi: pul berilmay mijoz qarzi kamaytirilgani). Filtr: `sale_id`, `synced_to_1c`, `mark_synced`, `skip`, `limit`.

**1C pull rejimi** — sotuvlar bilan bir xil: `GET /api/v1/returns/?synced_to_1c=false&limit=100` faqat 1C hali olmagan
qaytarishlarni beradi va javob qaytgan zahoti ularni `synced_to_1c = true` deb belgilaydi (keyingi so'rovda chiqmaydi,
B yo'nalish navbatidagi yozuvlari `DONE`, jurnalda `RETURN_PULL`). Javobning o'zida tortib olingan holat
(`"synced_to_1c": false`) turadi. Faqat ko'rish uchun (belgini o'zgartirmasdan): `&mark_synced=false`.
Filtrsiz yoki `synced_to_1c=true` — hech narsa belgilanmaydi.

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
| **Yangi mijoz ochish** (avval 1C da, keyin TezSavdo da) | `POST /api/v1/customers/via-1c` |

### Yangi mijozni 1C orqali ochish

Kassada yangi mijoz qo'shilganda uni **avval 1C da** ochib, 1C bergan kod bilan TezSavdo ga yozish kerak — shunda sotuvlar 1C da to'g'ri mijozga tushadi.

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

> Bu — TezSavdo API'sining **kiruvchi** formati (`client_name`, `phone`). 1C `add_client` ga ular **`name`** va **`phone_number`** nomlari bilan yuboriladi — takroriy eski nomlar yuborilmaydi.

Server nima qiladi:

1. Foydalanuvchi **kompaniyasining** 1C manziliga (`companies.base_url`) `.../hs/api/Orders/add_client` so'rovini yuboradi — **Basic auth** avval kompaniya 1C hisobi (`companies.onec_login` / `onec_password`), bo'sh bo'lsa foydalanuvchining 1C login/paroli bilan. Kompaniya `onec_id` berilgan bo'lsa, u `organization_id`/`company_id` sifatida yuboriladi. Asosiy maydonlar: `name`, `phone_number`, `address`, `comment`, `qr_kod`; qo'shimcha kalitlar (berilganda): `kind` (`INDIVIDUAL`/`CORPORATE`), `role` (`HEAD`/`MANAGER`/`STAFF` yoki `CUSTOMER`/`COURIER`/`SUPPLIER`), `is_active`, `card_number`, `parent_external_id`;
2. 1C javobini kutadi:
   ```json
   { "error": null, "message": "success", "external_id": 28 }
   ```
   Javobdagi kod `external_id`, `id`, `code`, `kod`, `client_id` yoki `Код` nomlaridan biri bilan kelishi mumkin — hammasi qabul qilinadi;
3. **Faqat muvaffaqiyatda** mijozni bazaga 1C qaytargan kod bilan yozadi va qaytaradi. 1C `{"error":"Bu kontragent mavjud!","message":"exists","external_id":"67"}` ko‘rinishida javob bersa ham bu xato emas: mavjud kod mijozga biriktiriladi.

Xatolar aniq ajratilgan: 1C rad etsa (`error` bo'sh emas) — `400` va 1C ning xabari; 1C javob bermasa yoki HTTP xatosi — `502`; kompaniyada `base_url` yoki foydalanuvchida 1C login/parol sozlanmagan bo'lsa — `400` tushunarli izoh bilan. Har uch holatda ham **mijoz yaratilmaydi** — ikkala tizim bir-biriga mos qoladi.

> **Oddiy `POST /api/v1/customers/` ham xuddi shunday ishlaydi.** Kompaniyada 1C sozlangan bo'lsa (`base_url` + foydalanuvchining 1C login/paroli), u ham mijozni avval 1C da ochadi va o'sha kod bilan yozadi — ya'ni kassa dasturi yoki panel qaysi yo'ldan yaratsa ham mijoz 1C da paydo bo'ladi. Ikki istisno: `external_id` allaqachon berilgan bo'lsa (1C dan kelgan yozuv) va 1C sozlanmagan kompaniyalarda — u holda avvalgidek faqat bazaga yoziladi.
>
> **Admin panelda** 1C javob bermasa mijoz lokal bazada saqlanadi va «1C ga yuborilmagan» deb belgilanadi; keyin mijoz kartasidagi **«1C ga yuborish (add_client)»** tugmasi bilan qayta yuborish mumkin.
> **Mijozni tahrirlash:** mijozda `external_id` bo‘lsa, admin panel `.../hs/api/Orders/edit_client` ga **PATCH** usulida bir xil body + `external_id` bilan yuboradi.
> **Mijozni o‘chirish:** `DELETE /api/v1/customers/{id}` (SUPERADMIN) yoki admin paneldagi «O‘chirish». 1C kodi bo‘lsa, avval `DELETE .../hs/api/Orders/delete_client` ga `{"external_id": "67"}` yuboriladi; keyin lokal mijoz soft-delete qilinadi va kompaniya bog‘lanishi nofaol bo‘ladi.

`/customers/{id}/sales` filtrlari: `has_debt`, `date_from`, `date_to`, `skip`, `limit`. Javob — 5-bo'limdagi sotuv formati (tovarlari, sanasi va `debt_amount`/`paid_amount` bilan); har qatorda `returned_quantity` — shu tovardan keyin qancha qaytarilgani.

**Mijoz jinsi va yoshi** (2026-11-02) — `GET /customers/`, `/customers/{id}`, `/summary` javoblarida `gender` (`MALE` | `FEMALE` | null),
`birth_date` (`YYYY-MM-DD` | null) va `age` (tug'ilgan sanadan hisoblangan yosh | null). Yozishda (`POST /customers/`, `PUT /customers/{id}`):
`gender` (sinonimlar `erkak`/`ayol`, `m`/`f` ham), `birth_date` yoki `age` (yosh berilsa «bugundan N yil oldin» sana saqlanadi; ikkalasi kelsa
sana ustun; PUT'da bo'sh — tozalanadi, yuborilmasa o'zgarmaydi; noto'g'ri qiymat — 422). Admin panel «Mijozlar» va mijoz ilovasi profili
(`PATCH /api/v1/mobile/me`) ham shu maydonlarni yuritadi; 1C `CUSTOMER` upsert'ida ixtiyoriy `gender`/`birth_date`.

**Mijoz haqida umumiy ma'lumot** — `GET /customers/{id}/summary` (kassadagi mijoz kartasining boshi): `phone_number`, `phone_number1`, `address`, `external_id`, `is_supplier`, `gender`/`birth_date`/`age`, `is_corporate`/`role`/`corporate_name`, `balance` + `debt`/`credit`, `bonus_balance`, va hamma vaqt bo'yicha yig'indilar: `sales_count`/`sales_total`/`sales_debt_total`/`first_sale_at`/`last_sale_at`, `returns_count`/`returns_total`/`returns_debt_total`, `payments_count`/`payments_total`/`last_payment_at` (bekor qilingan sotuvlar hisobga olinmaydi).

**Hamma harakatlar bitta ro'yxatda** — `GET /customers/{id}/history` (kassadagi «Xaridlar tarixi» shu yerdan oladi): xaridlar (`kind: "SALE"`, `status` va qatorlarda `returned_quantity`), qaytarishlar (`"RETURN"` — `debt_amount` qarzdan ayirilgani, `paid_amount` pul bilan qaytarilgani, `sale_external_id` asl sotuv, `items[]` qaytgan tovarlar) va qarz to'lovlari (`"PAYMENT"` — `external_id` = `TX-{id}`, `payment_type`, `cashbox_external_id`), `at` bo'yicha yangisi birinchi. Filtrlar: `kinds=SALE,RETURN,PAYMENT` (berilmasa hammasi), `has_debt` (faqat xaridlarga), `date_from`/`date_to`, `skip`/`limit`.

```json
[
  { "kind": "PAYMENT", "id": 318, "external_id": "TX-318", "at": "2026-10-28T15:20:00",
    "total_amount": "20000.00", "debt_amount": "0", "paid_amount": "20000.00",
    "payment_type": "CASH", "cashbox_external_id": "K-01", "note": "Qisman to'lov", "items": [], "payments": [] },
  { "kind": "RETURN", "id": 301, "external_id": "R-1788933224242-4", "at": "2026-10-28T14:30:00",
    "total_amount": "40000.00", "debt_amount": "40000.00", "paid_amount": "0",
    "sale_id": 8100, "sale_external_id": "S-1788933224242-4", "note": "Sifatsiz mahsulot",
    "items": [ { "product_id": 1250, "product_external_id": "76315", "quantity": "2.000", "price": "20000.00", "amount": "40000.00" } ],
    "payments": [ { "payment_type": "DEBT", "amount": "40000.00", "cashbox_external_id": null } ] },
  { "kind": "SALE", "id": 8100, "external_id": "S-1788933224242-4", "at": "2026-10-27T11:05:00",
    "total_amount": "100000.00", "debt_amount": "100000.00", "paid_amount": "0", "status": "PARTIAL_RETURN",
    "items": [ { "product_id": 1250, "product_external_id": "76315", "quantity": "5.000", "price": "20000.00", "amount": "100000.00", "returned_quantity": "2.000" } ],
    "payments": [ { "payment_type": "DEBT", "amount": "100000.00", "cashbox_external_id": "K-01" } ] }
]
```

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

### Qarz to'lovini yozish — `POST /api/v1/customers/transactions` (idempotent)

```
POST /api/v1/customers/transactions
Authorization: Bearer {token}
Idempotency-Key: b7e9d0d4-3f2a-4c1e-9b7a-6f1d2c3e4a5b      # yoki tanada "idempotency_key"
```

```json
{ "customer_id": 15, "transaction_type": "PAYMENT", "amount": "40000.00",
  "currency": "UZS", "cashbox_id": 7, "payment_type": "CASH", "sale_id": null, "note": "Qisman to'lov" }
```

Javob (`201` — yangi yozuv; `200` — shu kalit bilan avval yozilgan natija qaytdi):

```json
{ "id": 318, "external_id": "TX-318", "operation": "CREATED",
  "customer_id": 15, "customer_external_id": "K-0001",
  "transaction_type": "PAYMENT", "amount": "40000.00", "currency": "UZS", "payment_type": "CASH",
  "cashbox_id": 7, "cashbox_external_id": "K-02", "branch_id": 2,
  "cashier_id": 191, "cashier_name": "Vali Aliyev",
  "idempotency_key": "b7e9d0d4-3f2a-4c1e-9b7a-6f1d2c3e4a5b",
  "balance_after": "-60000.00", "server_time": "2026-11-01T15:20:00",
  "created_at": "2026-11-01T15:20:00", "synced_to_1c": false, "onec_document_id": null }
```

Qoidalar:

- **Idempotentlik.** Klient har to'lov uchun yangi kalit (UUID) yaratadi va timeoutda **xuddi shu kalit** bilan qayta
  yuboradi. Bir kalit + bir xil tana → avvalgi tranzaksiya (`200`, `operation: "REPLAYED"`, ikkinchi pul yozuvi ham,
  1C navbatida ikkinchi yozuv ham yo'q); bir kalit + boshqa tana → `409 IDEMPOTENCY_CONFLICT`; parallel bir xil
  so'rovlar — mijoz qatori qulflanadi, bitta yozuv. `40000` va `40000.00` bir xil tana. Kalit tranzaksiya qatori bilan
  birga **cheksiz** saqlanadi (yozuvlar o'chirilmaydi). Kalitsiz so'rov — avvalgidek (eski kassa dasturi).
- **Natijani tekshirish:** `GET /api/v1/customers/transactions/by-key/{key}` — shu kalit bilan yozilgan tranzaksiya;
  `404 TRANSACTION_NOT_FOUND` — hech narsa yozilmagan, qayta yuborish xavfsiz. `GET /api/v1/customers/transactions/{id}` —
  id bo'yicha.
- **Operator va vaqt** server tomonidan: `cashier_id`/`cashier_name` — token egasi, `created_at`/`server_time` — server.
- **Balans ishorasi.** `balance_after` — mijozning shu `currency` bo'yicha **umumiy** balansi: musbat — mijoz haqdor
  (avans), manfiy — qarzdor (`qarz = −balance`). `PAYMENT`/`RETURN`/`BONUS` oshiradi, `SALE` kamaytiradi, `CORRECTION`
  ishorasi bilan. Bu bitta buyurtma/sotuv qarzi emas — sotuv qarzi `GET /sales/{id}`.`debt_amount`; `sale_id` berilsa
  to'lov shu sotuvga bog'lanadi (tarixda ko'rinadi), balans esa umumiy.
- **Filial / kassa.** `cashbox_id` — filialli kassirning o'z filiali kassasi yoki umumiy (filialsiz, `branch_id: null`)
  kassa; boshqa filial kassasi → `400 CASHBOX_BRANCH_MISMATCH`, yo'q/begona kompaniya kassasi → `400 CASHBOX_NOT_FOUND`.
  Berilmasa kassir filialidagi **yagona** kassa olinadi; kalitli `PAYMENT`da kassa aniqlanmasa → `400 CASHBOX_REQUIRED`
  (kalitsiz eski so'rovda avvalgidek kassasiz yoziladi). Yangi smena/shift modeli talab qilinmaydi.
- Pul — `Decimal(2)` matn; `amount` musbat (`CORRECTION` ishorali). Huquq: SUPERADMIN, ADMIN, MANAGER, CASHIER, SALESMAN;
  mijoz faqat o'z kompaniyasidan (`404 NOT_FOUND`).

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
| `/branch-data/{kod}/sales` | filial sotuvlari (items + payments bilan; to'plam qatorida `bundle` — ichidagi tovarda `price` bir dona narxi, `BUNDLES.md` 5.4) | `sale_status`, `synced_to_1c`, `has_debt`, `customer_id`, `date_from`, `date_to`, `mark_synced` |
| `/branch-data/{kod}/returns` | filial qaytarishlari (qatorda `is_bundle` + `bundle` — to'plam qaytarilgani; ichidagi tovarda `price` — bir dona uchun qaytgan summa, `BUNDLES.md` 5.4) | `synced_to_1c`, `mark_synced` |
| `/branch-data/{kod}/payments` | filialdagi mijoz qarz to'lovlari (`PAYMENT`, 1C ga `TX-{id}`; filial — pul tushgan kassa orqali) | `synced_to_1c`, `date_from`, `date_to`, `mark_synced` |
| `/branch-data/{kod}/cashback` | filial sotuvlaridan hisoblangan kashbek harakatlari (`BONUS`, 1C ga `CB-<sotuv>`; mijoz/sotuv/filial 1C kodlari bilan) | `synced_to_1c`, `kind`, `date_from`, `date_to`, `mark_synced` |
| `/branch-data/{kod}/warehouses` | filial omborlari | — |
| `/branch-data/{kod}/stocks` | filial omborlaridagi qoldiqlar | — |
| `/branch-data/{kod}/stock-movements` | qoldiq harakatlari tarixi | `product_id` |
| `/branch-data/{kod}/cashboxes` | filial kassalari | — |
| `/branch-data/{kod}/products` | filialga narxi kiritilgan tovarlar | `search` |

**1C pull rejimi — avtomatik «sinxronlangan» belgisi.** `GET /api/v1/branch-data/{kod}/sales?synced_to_1c=false`
(va `.../returns?synced_to_1c=false`, `.../payments?synced_to_1c=false`, `.../cashback?synced_to_1c=false`) javobi qaytarilgan zahoti o'sha sotuvlar/qaytarishlar/qarz to'lovlari/kashbeklar serverda
`synced_to_1c = true` bo'ladi — keyingi so'rovda ular chiqmaydi, 1C faqat yangilarini oladi. Javobning o'zida
esa tortib olingan holat (`"synced_to_1c": false`) turadi. Ularning B yo'nalish navbatidagi (`sync_queue`)
kutayotgan yozuvlari `DONE` bo'ladi — server ularni 1C ga qayta yubormaydi; jurnalda (`sync_logs`,
`SALE_PULL`/`RETURN_PULL`/`PAYMENT_PULL`/`BONUS_PULL`) kim, qaysi filial, nechta yozuv olgani qoladi.
Faqat ko'rish uchun (belgini o'zgartirmasdan): `&mark_synced=false`. Filtrsiz yoki `synced_to_1c=true`
so'rovlar hech narsani o'zgartirmaydi. Ehtiyot: 1C javobni olmay qolsa (tarmoq uzilsa) o'sha sahifa
«olingan» hisoblanadi — 1C uni `GET /api/v1/sales/by-external-id/...` bilan qayta so'rashi yoki
`mark_synced=false` bilan avval ko'rib, keyin oddiy so'rov bilan olishi mumkin.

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

### Kashbek (bonus) — `GET /api/v1/cashback/transactions`

Mijozlarga hisoblangan kashbek harakatlari (`kind`: `ACCRUAL` hisoblandi, `SPEND` bonus bilan to'landi, `EXPIRE`, `CORRECTION`),
har biri mijoz, sotuv va filialning 1C kodlari bilan; `external_id` = `CB-<sotuv raqami>`. 1C pull rejimi: `?synced_to_1c=false`
— olinganlar avtomatik belgilanadi (`mark_synced=false` — faqat ko'rish); filtrlar `customer_id`, `sale_id`, `kind`, `date_from`,
`date_to`. Bitta harakat — `/cashback/transactions/{id}`; qoidalar — `GET /api/v1/cashback/rules` (`is_active`, `branch_id`).
Mijozning joriy bonus qoldig'i avvalgidek `GET /customers/{id}/summary`.`bonus_balance`. Tafsilot: `1C_RETAIL_API.md` 3.3a.

| Nima kerak | So'rov | Filtrlar |
|---|---|---|
| Tovarlar (narx + shtrix-kod bilan) | `GET /api/v1/products/` | `search`, `category_id`, `is_active` |
| Tovar shtrix-kod bo'yicha | `GET /api/v1/products/by-barcode/4780000000017` | — |
| Bitta tovar | `GET /api/v1/products/{id}` | — |
| Kategoriyalar / brendlar | `GET /api/v1/products/categories` · `/brands` | — (kategoriyada `code` — kategoriya kodi, 1C kodidan alohida) |
| Narxlar | `GET /api/v1/products/prices` | `product_id`, `branch_id` |
| Omborlar | `GET /api/v1/warehouses/` | `branch_id` |
| Qoldiqlar | `GET /api/v1/warehouses/stocks` | `warehouse_id` yoki `warehouse_external_id` (ombor 1C kodi, masalan `?warehouse_external_id=003`; ko'rinadigan faol omborlarda yo'q kod — 404), `product_id`, `date_from` / `date_to` — faqat shu davrda o'zgargan qoldiqlar (oxirgi o'zgarish vaqti `updated_at`, hali o'zgarmaganida yaratilgan vaqt; `date_from` kiradi, `date_to` kirmaydi; vaqt zonasiz — server vaqti). `quantity` — joriy qoldiq. Masalan 1C oxirgi so'rovidan beri o'zgarganlarini oladi: `?date_from=2026-10-10T09:00:00`. Tartib — id bo'yicha |
| Qoldiq harakatlari tarixi | `GET /api/v1/warehouses/stock-movements` | `warehouse_id`, `product_id`, `document_id` — 1C hujjati raqami bo'yicha aynan o'sha qatorlar |
| Tovarni kod bo'yicha topish | `GET /api/v1/products/lookup/{code}` | shtrix-kod (asosiy/qo'shimcha), 1C kodi yoki TezSavdo id; **narxsiz tovar ham** topiladi (kassa dasturidagi omborchi kirimi uchun), faqat o'z kompaniyasi; `/by-barcode` esa avvalgidek faqat narxli tovarni beradi |
| Kassalar | `GET /api/v1/cashboxes/` | `branch_id`, `is_active`. Javobda `id`, `name`, `type` (`CASH` / `CARD` / `TRANSFER` / `OTHER`; eski kassada `null` — tur belgilanmagan, nomidan taxmin qilinmaydi, admin panel «Kassalar» yoki `PUT /cashboxes/{id}` `{"type": "CARD"}` bilan belgilanadi), `is_active`, `branch_id` (`null` — umumiy, hamma filial uchun), `branch_external_id`, `sort_order`. Smena/X hisobotidagi `by_cashbox[].type` bilan bir xil lug'at |
| Kassalar tartibi | `POST /api/v1/cashboxes/reorder` `{"ids": [3,1,2]}` | ro'yxat `sort_order` (keyin id) bo'yicha keladi; admin panel «Kassalar» sahifasida ↑↓ va o'rin raqami bilan ham o'zgartiriladi; kassa dasturi to'lov maydonlarini shu tartibda ko'rsatadi |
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
| **API / panel bilan** | qo'lda yoki 1C dan bitta/bir nechta tuzatish | `POST /api/v1/warehouses/stocks/adjust` (pastda) — `quantity` **farq** (+/−) yoki `absolute_quantity` (tenglash); tovar/ombor id yoki 1C kodi bilan; `document_id` berilsa takror ikki marta qo'llanmaydi. Ko'p tovar: `.../stocks/adjust/batch`. Admin panelda ombor sahifasidagi "Qoldiq o'zgartirish" — xuddi shu |

Uchala holatda ham tarix (`stock-movements`) yo'qolmaydi. Narxni tuzatish — `PRICE` ni qayta yuborish (`POST` yoki `PATCH`, natija bir xil).

**Tuzatish API — 1C uchun** (`POST /api/v1/warehouses/stocks/adjust`):

```json
{
  "product_external_id": "76315",
  "warehouse_external_id": "003",
  "quantity": -0.5,
  "movement_type": "ADJUSTMENT",
  "document_type": "1C_DOC",
  "document_id": "ИНВ-000012",
  "note": "Inventarizatsiya 10.09"
}
```

- tovar/ombor: `product_id`/`warehouse_id` (server id) **yoki** `product_external_id`/`warehouse_external_id` (1C kodi);
- miqdor: `quantity` — farq (+/−, kasr mumkin) **yoki** `absolute_quantity` — qoldiq aynan shu songa tenglanadi (farq server hisoblaydi);
- `document_id` — **hujjat rejimi (tavsiya)**: o'sha hujjat (tovar+ombor+`document_type` bo'yicha) qayta kelsa ikki marta
  qo'llanmaydi — javobda `already_applied: true`, `applied_delta: 0`; hujjat 1C da tuzatilib qayta yuborilsa faqat farq
  qo'llanadi. `document_id` siz — avvalgidek: har so'rov farqni qo'llaydi;
- javob: `StockResponse` + `applied_delta` (shu so'rovda qo'llangan farq), `already_applied`, `document_id`;
- xatolar: `404 PRODUCT_NOT_FOUND` / `WAREHOUSE_NOT_FOUND` (kod topilmadi), `400 WAREHOUSE_ARCHIVED` (arxivlangan ombor),
  `400 REQUIRED_FIELDS` (tovar/ombor/miqdor yo'q), `403` (kassir), boshqa kompaniya tovari/ombori — topilmadi;
- tarix `stock_movements` da (`movement_type`, `document_type`, `document_id`, `note`), `stocks.updated_at` yangilanadi —
  kassalar keyingi delta sinxronizatsiyada oladi.

Ko'p tovar bitta so'rovda — `POST /api/v1/warehouses/stocks/adjust/batch`
`{ "items": [ <tuzatish>, <tuzatish> ], "stop_on_error": false }`: har element alohida, xatolisi `errors[]`
(`items[1]: ...`) va `problems[]` (`index`, `product`, `warehouse`, `code`, `message`) ga tushadi, qolganlari
qo'llanadi; javobda `processed`, `applied`, `already_applied`, `failed`, `stocks[]`.

**Hisobdan chiqarish (yaroqsiz tovar)** — `from-1c` da `WRITE_OFF` (POST — hujjat, PATCH — tuzatish, `quantity: 0` — bekor): tarixda `WRITE_OFF`, `document_type = 1C_WRITE_OFF`, izohda sabab ([1C_RETAIL_API.md](1C_RETAIL_API.md) 2.6.3).

**Reviziya** — `from-1c` da `INVENTORY_AUDIT` (POST — hujjat, PATCH — sanalgan miqdorni tuzatish): tarixda `INVENTORY_AUDIT`, `document_type = 1C_INVENTORY`, izohda book/counted/diff, farq 0 bo'lsa ham qator ([1C_RETAIL_API.md](1C_RETAIL_API.md) 2.6.4).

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

### Tovarni tahrirlash

```
PATCH /api/v1/products/{id}                       ← server id bo'yicha (PUT ham xuddi shu)
PATCH /api/v1/products/by-external/{1C kodi}      ← 1C kodi bo'yicha, id kerak emas
Authorization: Bearer <ADMIN / MANAGER / WAREHOUSE tokeni>
```

```json
{
  "name": "Kolbasa Doktorskaya",
  "unit": "kg",
  "vat_rate": 12,
  "is_weighted": true,
  "category_external_id": "CAT-02",
  "brand_external_id": "",
  "barcodes": ["4780012345678", "4780012345685"]
}
```

Qoidalar:
- **faqat yuborilgan maydonlar o'zgaradi** — qolganlari tegilmaydi; hech narsa o'zgarmasa `updated_at` ham yangilanmaydi;
- maydonlar: `name`, `external_id` (1C kodi, unikal — band bo'lsa `409 ALREADY_EXISTS`), `sku`, `unit`, `mxik_code`, `gtin`,
  `vat_rate`, `cost_price` (tannarx, foyda hisobi uchun), `is_marked`, `is_weighted`, `is_active` (`false` — kassada yashirish), `category_id`/`brand_id` yoki
  `category_external_id`/`brand_external_id` (1C kodi; ikkalasi bo'lsa kod ustun; `""` — olib tashlash; topilmasa `404 REF_NOT_FOUND`);
- shtrix-kodlar: `barcodes` — **to'liq yangi ro'yxat** (yo'qlari qo'shiladi, ortiqchalari olib tashlanadi, `[]` — hammasi),
  yoki `add_barcodes` / `remove_barcodes` — faqat qo'shish/olib tashlash. Kod boshqa tovarda band bo'lsa
  `400 BARCODE_TAKEN` va **hech narsa o'zgarmaydi**;
- `company_id` — ADMIN o'z kompaniyasidan boshqasini ko'rsata olmaydi (`403 COMPANY_MISMATCH`);
- kassir (CASHIER) tahrirlay olmaydi (`403`); o'chirilgan tovar `404`;
- o'zgarish bo'lsa `updated_at` yangilanadi — kassalar tovarni keyingi delta sinxronizatsiyada (`updated_after`) oladi,
  shtrix-kod keshlari tozalanadi;
- javob — to'liq tovar (`ProductResponse`: shtrix-kodlar va narxlar bilan). Narx alohida: `POST /api/v1/products/prices`.

1C tomonidan xuddi shu tahrir `POST /api/v1/sync/from-1c` `entity_type: "PRODUCT"` bilan (external_id bo'yicha upsert,
`docs/1C_RETAIL_API.md` §2.1) — u yerda ham nom, birlik, kategoriya/brend kodi, shtrix-kodlar yangilanadi.

### Foydalanuvchiga ombor biriktirish (kassa qaysi omborda ishlaydi)

Admin panel → Foydalanuvchilar → foydalanuvchi (yoki «Tahrirlash») → **Omborlar**: o'z filialidagi
omborlardan istalganchasi belgilanadi, bittasi «asosiy». Ta'siri:

- kassa katalogi (`/api/v1/sync/catalog`) qoldiq va ombor ro'yxatini **faqat biriktirilgan** omborlardan oladi;
- sotuvda `warehouse_id` yuborilmasa **asosiy** ombor qo'llanadi (bittagina biriktirilgan bo'lsa — o'sha),
  qoldiq shu ombordan kamayadi; kassa aniq yuborgan `warehouse_id` har doim ustun;
- hech narsa biriktirilmagan foydalanuvchi uchun **hech narsa o'zgarmaydi**: filialning hamma omborlari
  ko'rinadi, sotuvda ombor faqat filialda bitta ombor bo'lsa avtomatik olinadi (aks holda bo'sh qoladi).
- **omborchi (`WAREHOUSE`) uchun istisno:** qoldiq (`GET /api/v1/warehouses/stocks`, katalogdagi `stocks`),
  ombor ro'yxati va harakatlar kompaniyaning **hamma** omborlaridan (filialidan qat'i nazar) keladi — biriktirilgan
  omborlari faqat asosiy omborni (`default_warehouse_id`) belgilaydi. Kassa dasturida mahsulot dialogining
  «Omborlar bo'yicha qoldiq» bo'limi shu qoidaga amal qiladi: kassir faqat o'ziga biriktirilgan omborlarni,
  omborchi hammasini ko'radi.

Filial ikki va undan ko'p omborli bo'lsa, har kassirga o'z omborini biriktiring — shunda sotuvlar omborsiz qolmaydi.
Jadval: `user_warehouses (user_id, warehouse_id, is_default)`; foydalanuvchi filiali almashsa boshqa filial
omborlari qabul qilinmaydi (xato), belgilanmaganlari olib tashlanadi.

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
- **Excel**: admin panel (`/retail-admin/`) har ro'yxat sahifasida «Excel» tugmasi bor (`?format=xlsx`) — joriy filtr bo'yicha (tovar, sotuv, qaytarish, mijoz, qoldiq, harakatlar, sinxronizatsiya...). Haqiqiy `.xlsx` fayl: sonlar — son, sanalar — sana, shtrix-kod va telefonlar — matn. CSV eksporti yo'q (eski `?format=csv` havolasi ham shu Excel faylni beradi).

### Admin paneldagi qo'shimcha asboblar (SUPERADMIN)

- **API loglari** (`/retail-admin/api-logs`) — so'nggi so'rovlar: kim yuborgani (**1C → bizga**, kassa, mobil, brauzer), biz 1C ga yuborganlar, URL, tana, javob, davomiyligi. Tana `API_LOG_BODY_LIMIT` baytgacha saqlanadi (standart 4096, eng ko'pi 65536); undan katta so'rov yoki javob tashlab yuborilmaydi — boshidagi sig'gan qismi «jami N bayt, qisqartirildi» belgisi bilan ko'rinadi, xato javobining matni «Xulosa»da chiqadi. Fayl yuklash, rasm va katta HTML sahifalar tanasi yozilmaydi. Filtr: yo'nalish, metod, holat, matn. Bufer cheklangan — shishmaydi, tezlikka ta'sir qilmaydi. 1C dasturchi uchun eng qulay diagnostika: "1C nima yubordi, server nima dedi" shu yerda.
- **Filialni tozalash** (Filiallar → «Tozalash…») — filialning sotuvlari, narxlari va qoldig'ini yangidek qilish; avval nima o'chishi ko'rsatiladi, 1C ga yetib bormagan sotuvlar haqida ogohlantiradi, Excel havolalari beradi, filial nomini yozib tasdiqlashni so'raydi. Batafsil — [DATABASE_MAP.md](DATABASE_MAP.md) §5.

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
Ikki yo'l bor. Bekor qilish — `SALE_CANCEL` (5-bo'lim): sotuv `CANCELLED` bo'ladi, tovar omborga qaytadi, qarz yopiladi, hisobotdan chiqadi. O'chirish — `SALE_DELETE` (`1C_RETAIL_API.md` 2.12b): xuddi shu + sotuv «O'chirilgan» deb belgilanadi (`removed_at`); bazadan baribir yo'qolmaydi. Qaytarish hujjati ochilgan sotuvni bekor qilib bo'lmaydi; o'chirish (`SALE_DELETE`) esa uning qaytarishlarini o'zi bekor qilib o'chiradi (qaytarishning fiskal cheki chiqqan bo'lsa — rad).

**— Kassir adashib qaytarish qilib qo'ydi?**
Qaytarish ham o'chirilmaydi, bekor qilinadi: `RETURN_CANCEL` (`1C_RETAIL_API.md` 2.12a) yoki `POST /api/v1/returns/{id}/cancel`. Qaytarish `CANCELLED` bo'ladi, tovar ombordan qayta chiqadi, qaytarishda yopilgan qarz tiklanadi, hisobotdan chiqadi; sotuv holati qayta hisoblanadi — faol qaytarish qolmasa sotuvni ham bekor qilish mumkin. Fiskal cheki chiqarilgan qaytarish bekor qilinmaydi.

**— Sotuvni tahrirlasam bo'ladimi?**
Ha — `SALE_UPDATE` (5-bo'lim). Tovar, to'lov, mijoz, sana o'zgaradi, qoldiq va qarz farq qadar to'g'rilanadi, oldingi holat tarixda qoladi (`/sales/{id}/history`).
