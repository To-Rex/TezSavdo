# MX Food (Flutter) — backend kontrakt bo'shliqlari: bajarilgan ishlar

Flutter jamoasi yuborgan 4 band (R1–R5 dan alohida) uchun backend javobi. Hamma o'zgarish **orqaga mos**:
mavjud kassa (NaqdSavdoMobile), veb va 1C yo'llari o'zgarmagan — yangi maydonlar ixtiyoriy, yangi
route'lar alohida. Barcha yo'llar `/api/v1` ostida, `Authorization: Bearer {token}`.

Umumiy: pul — `Decimal(2)` matn (`"40000.00"`), miqdor — 3 xona (`"2.000"`); tenant/filial/huquq
tekshiruvi serverda; moliyaviy yozuv + balans + 1C navbati + idempotentlik izi bitta tranzaksiyada (atomar);
klient yuborgan operator/vaqt/jami qabul qilinmaydi — server belgilaydi; xatolar
`{"detail", "error": {"status", "code", "message"}}` ko'rinishida (`error.code` barqaror).

Holat belgilari: **Kodda tayyor** — repo `new` branch'ida; **Deploy** — `market.mxsoft.uz` ga push bilan avtomatik
chiqadi (migratsiya startup'da o'zi o'tadi).

---

## 1. Qarz undirishda takroriy yozuvdan himoya

**Route:** `POST /api/v1/customers/transactions` (mavjud; kengaytirildi) ·
lookup: `GET /api/v1/customers/transactions/by-key/{key}`, `GET /api/v1/customers/transactions/{id}` (yangi).

**Request:**

```
POST /api/v1/customers/transactions
Idempotency-Key: b7e9d0d4-3f2a-4c1e-9b7a-6f1d2c3e4a5b
```
```json
{ "customer_id": 15, "transaction_type": "PAYMENT", "amount": "40000.00", "currency": "UZS",
  "cashbox_id": 7, "payment_type": "CASH", "sale_id": null, "note": "Qisman to'lov" }
```
Kalit sarlavhada **yoki** tanada `idempotency_key` (ikkalasi kelsa bir xil bo'lsin). 1–100 belgi, UUID tavsiya.

**Response** — `201` yangi yozuv, `200` qayta o'ynatildi:

```json
{ "id": 318, "external_id": "TX-318", "operation": "CREATED",
  "customer_id": 15, "customer_external_id": "K-0001",
  "transaction_type": "PAYMENT", "amount": "40000.00", "currency": "UZS", "payment_type": "CASH",
  "cashbox_id": 7, "cashbox_external_id": "K-02", "branch_id": 2,
  "cashier_id": 191, "cashier_name": "Vali Aliyev",
  "idempotency_key": "b7e9d0d4-3f2a-4c1e-9b7a-6f1d2c3e4a5b",
  "balance_after": "-60000.00", "server_time": "2026-11-01T15:20:00",
  "created_at": "2026-11-01T15:20:00", "sale_id": null, "sale_external_id": null,
  "note": "Qisman to'lov", "synced_to_1c": false, "onec_document_id": null }
```

- `operation`: `CREATED` | `REPLAYED` (faqat POST javobida; ro'yxatlarda `null`).
- `balance_after` — mijozning shu `currency` bo'yicha **umumiy** balansi. **Ishora:** musbat — mijoz haqdor (avans),
  manfiy — mijoz qarzdor (`qarz = −balance_after`). `PAYMENT`/`RETURN`/`BONUS` oshiradi, `SALE` kamaytiradi,
  `CORRECTION` ishorasi bilan. Bu bitta buyurtma/sotuv qarzi **emas** — sotuv qarzi `GET /sales/{id}`.`debt_amount`
  (R1/R2 bo'yicha order/sale taqsimoti shu maydonlar orqali; `sale_id` berilsa to'lov shu sotuvga bog'lanadi).
- Operator (`cashier_id`/`cashier_name`) va vaqt (`created_at`, `server_time`) — server tomonidan.

**Permission / scope:** SUPERADMIN, ADMIN, MANAGER, CASHIER, SALESMAN. Mijoz faqat o'z kompaniyasidan (`404`).
Kassa: filialli kassir — o'z filiali kassasi yoki umumiy (filialsiz, `branch_id: null`) kassa; boshqa filial kassasi
→ `400 CASHBOX_BRANCH_MISMATCH` (sotuv/qaytarishdagi qoida bilan bir xil). Umumiy kassa qoidasi: `branch_id: null`
kassa kompaniyaning hamma filiali uchun ochiq — javobda `branch_id: null`. `cashbox_id` berilmasa kassir filialidagi
**yagona** kassa olinadi; kalitli `PAYMENT`da kassa aniqlanmasa → `400 CASHBOX_REQUIRED` (kalitsiz eski so'rov
avvalgidek kassasiz yoziladi). Yangi `shift_id`/smena modeli talab qilinmaydi — mavjud filial/kassa mexanizmi.

**Idempotency / reconcile:**

| Holat | Natija |
|---|---|
| Bir kalit + bir xil tana | avvalgi tranzaksiya, `200`, `operation: REPLAYED`; ikkinchi pul yozuvi ham, 1C navbatida ikkinchi yozuv ham yo'q |
| Bir kalit + boshqa tana | `409 IDEMPOTENCY_CONFLICT`, hech narsa yozilmaydi |
| Parallel bir xil so'rovlar | mijoz qatori `FOR UPDATE` qulflanadi + kalitga unikal indeks — bitta yozuv, qolganlari `200 REPLAYED` |
| Timeout | xuddi shu kalit bilan qayta yuborish (xavfsiz) yoki `GET /customers/transactions/by-key/{key}`; `404` — yozilmagan |
| Saqlanish muddati | kalit va natija tranzaksiya qatori bilan birga **cheksiz** (yozuvlar o'chirilmaydi) |

Tana izi: `customer_id`, `transaction_type`, `amount` (2 xonaga tenglashtirilgan — `40000` ≡ `40000.00`), `currency`
(katta harf, bo'sh = UZS), `cashbox_id` (kelgan ko'rinishida), `payment_type`, `sale_id`, `note`.

**Error kodlari:** `400 IDEMPOTENCY_KEY_INVALID` (bo'sh/100+ belgi/sarlavha≠tana), `409 IDEMPOTENCY_CONFLICT`,
`400 CASHBOX_REQUIRED`, `400 CASHBOX_BRANCH_MISMATCH`, `400 CASHBOX_NOT_FOUND`, `404 NOT_FOUND` (mijoz / tranzaksiya),
`403 FORBIDDEN`, `422 VALIDATION`.

**Testlar** (`tests/test_mx_food_contracts.py`, real PostgreSQL): replay bitta yozuv + bitta 1C navbat yozuvi;
`40000` vs `40000.00` bir xil; boshqa tana → 409; sarlavha≠tana → 400; 6 ta parallel so'rov → 1 yozuv
(1×201 + 5×200); by-key/id lookup va kompaniya chegarasi (404); boshqa filial kassasi → 400 (matn bilan); umumiy kassa
→ `branch_id: null`; kalitli PAYMENT kassasiz → 400; kalitsiz eski so'rov → 201 avvalgidek.

**Migratsiya:** `tt4e0f1a2b3c` — `customer_transactions.idempotency_key`, `idempotency_hash`, `cashier_id` (FK users),
qisman unikal indeks `uq_customer_transactions_idempotency_key`. Startup'da avtomatik; `RUNTIME_COLUMNS` da ham.

---

## 2. Chek/sotuv tafsilotida mahsulot nomi

**Route:** `GET /api/v1/sales/{id}` (mavjud; `items[]` kengaytirildi — `GET /sales/`, `/sales/page`,
`/sales/by-external-id/{ext}`, `/customers/{id}/sales`, `/customers/{id}/history` qatorlarida ham).

**Response (`items[]` qatori):**

```json
{ "id": 1, "product_id": 1250, "product_external_id": "1732",
  "product_name": "Non", "unit": "dona",
  "quantity": "2.000", "price": "15000.00", "discount": "0.00", "amount": "30000.00",
  "promotion_id": null, "promotion_name": null, "promo_discount": "0.00", "returned_quantity": "0.000" }
```

- `product_name`, `unit` — **sotuv paytidagi snapshot** (`sale_items.product_name/unit`): tovar keyin qayta nomlansa
  yoki o'chirilsa eski chek o'zgarmaydi. Mavjud cheklar migratsiyada tovar jadvalidan bir marta to'ldirildi;
  snapshotsiz qator qolsa server joriy tovar nomini qo'yadi (bitta `IN` so'rovi — **N+1 yo'q**), tovar ham yo'q
  bo'lsa `null`.
- Semantika: `quantity` — `unit` birligida (3 xona); `price` — bir birlik narxi, chegirmasiz (2 xona); `discount` —
  qatorning jami chegirmasi (aksiya `promo_discount` + kassir qismi); `amount = quantity × price − discount`;
  `returned_quantity` — shu qatordan keyin qaytarilgani.

**Permission / scope:** mavjud — sotuv ko'rinishi (`scope_sales`: o'z kompaniyasi filiallari / kassirlari).
**Idempotency:** o'qish. **Error:** `404 NOT_FOUND`.

**Testlar:** snapshot tovar qayta nomlangandan keyin ham «Non»/«dona»; snapshotsiz qator joriy nom bilan to'ladi va
bazaga **yozilmaydi** (`session.dirty` bo'sh); migratsiya eski qatorlarni to'ldiradi (ss3d9e0f1a2b → head).

**Migratsiya:** `tt4e0f1a2b3c` — `sale_items.product_name`, `sale_items.unit` + backfill `UPDATE … FROM products`.

---

## 3. To'lov hisoblari ro'yxatida hisob turi

**Route:** `GET /api/v1/cashboxes/` (mavjud; `type` qo'shildi). Belgilash: `POST /cashboxes/`, `PUT /cashboxes/{id}`
(`{"type": "CARD"}`), admin panel «Kassalar» (yaratish/tahrirlash oynasida «Turi», jadvalda ustun, Excel),
1C `CASHBOX` upsert (`type` ixtiyoriy).

**Response elementi:**

```json
{ "id": 7, "name": "Uzcard terminal", "type": "CARD", "is_active": true,
  "branch_id": 2, "branch_external_id": "F-01", "external_id": "K-02", "device_id": null,
  "sort_order": 1, "created_at": "2026-09-09T12:30:00" }
```

- `type` enum: `CASH` (naqd), `CARD` (terminal/karta), `TRANSFER` (Click/Payme/hisob raqam), `OTHER`.
  Smena/X hisobotidagi `by_cashbox[].type` bilan bir xil lug'at (u yerda `BONUS`/`DEBT` ham to'lov turi sifatida
  chiqadi — kassa turi bo'lmaydi).
- **Legacy:** `type: null` — tur belgilanmagan; klient nomidan taxmin qilmasin, «belgilanmagan» deb ko'rsatsin;
  admin panelda belgilanadi.
- Scope: `branch_id` — filial; `null` — umumiy kassa (hamma filial uchun). Naqd/terminal/karta hisoblari alohida
  `id` va `name` bilan — avvalgidek.

**Permission:** ro'yxat — har qanday token (filialli foydalanuvchi o'z filiali + umumiy kassalarni ko'radi);
yozish — SUPERADMIN, ADMIN, MANAGER. **Error:** `422 VALIDATION` (lug'atdan tashqari `type`), `404`.

**Testlar:** `type="card"` → `CARD`; ro'yxatda `CASH`/`null`/`TRANSFER`/`CARD` va `branch_id`/`is_active`;
`PUT {"type": ""}` → `null`; `type` yuborilmasa o'zgarmaydi; `BITCOIN` → validatsiya xatosi.

**Migratsiya:** `tt4e0f1a2b3c` — `cashboxes.type VARCHAR(20)` (nullable).

---

## 4. Sotuvlar ro'yxatida pagination

**Route:** `GET /api/v1/sales/page` (yangi; eski `GET /sales/` o'zgarmagan).

**Request:**

```
GET /api/v1/sales/page?limit=50&with_total=true&date_from=2026-11-01T00:00:00&date_to=2026-11-02T00:00:00
GET /api/v1/sales/page?limit=50&cursor=MjAyNi0xMS0wMVQxNToyMDowMHw4MTAw
```
Filtrlar `GET /sales/` bilan bir xil: `branch_id`, `cashbox_id`, `customer_id`, `sale_status`, `synced_to_1c`,
`has_debt`, `cashier_id`, `mine`, `date_from`/`date_to` (sotuv vaqti bo'yicha, `date_to` kirmaydi). `limit` server
chegarasi bilan kesiladi (javobdagi `limit` — amaldagi).

**Response:**

```json
{ "items": [ { "id": 8100, "external_id": "S-1788933224242-4", "sold_at": "2026-11-01T15:20:00", "...": "GET /sales/ elementi" } ],
  "has_more": true,
  "next_cursor": "MjAyNi0xMS0wMVQxNToyMDowMHw4MTAw",
  "total": 1240,
  "limit": 50 }
```

- Tartib: sotuv vaqti (`sold_at`, bo'lmasa `created_at`) kamayish, teng vaqtda `id` kamayish — bir xil vaqtli cheklar
  barqaror.
- `next_cursor` — oxirgi yozuvning (vaqt, id) juftligi (base64url); keyingi sahifa undan «eskiroq» yozuvlar — orada
  kelgan yangi savdo takror/tushib qolish bermaydi (u keyingi birinchi sahifada chiqadi). Oxirgi sahifada
  `has_more: false`, `next_cursor: null`.
- `total` faqat `with_total=true` da (qo'shimcha COUNT), aks holda `null`.

**Permission / scope:** `GET /sales/` bilan bir xil (filial miqyosi: filialli foydalanuvchi o'z filiali va o'zi
sotgan cheklar; SUPERADMIN cheklanmagan). **Idempotency:** o'qish. **Error:** `400 CURSOR_INVALID`.

**Testlar:** 7 chek (3 tasi bir xil vaqtda), `limit=2` bilan oxirigacha — takror yo'q, tushib qolgan yo'q, tartib
kutilgandek; 1-sahifadan keyin yangi savdo qo'shilsa keyingi sahifalar o'zgarmaydi, yangi savdo keyingi 1-sahifada
birinchi; `with_total=true` → 7; buzuq kursor → 400.

**Migratsiya:** kerak emas.

---

## 5. B01–B03 (so'rov 2026-11-06): qarz chegarasi, aniq hisob, avans/POS taqsimoti

Tuzatish 2026-11-07. Kod: `apps/customer/debt.py` (qoidalar), `apps/customer/routes.py` (`POST /customers/transactions`),
`apps/retail_admin/routes.py` (`customer_add_tx` — admin forma), `apps/kitchen/v2/debt_ledger.py` (replay),
`apps/kitchen/v2/routes_settings.py` (hisobot), `apps/retail_admin/customer_payment_pages.py` (backfill),
`apps/base/errors.py` (`error.details`). Testlar: `tests/test_debt_collection_rules.py` (8 ta, real PostgreSQL).
Migratsiya/backfill: **yo'q** — yangi ustun yo'q, tarix o'zgartirilmaydi.

### B01 — undirish qolgan qarzdan oshmaydi

`POST /api/v1/customers/transactions` `transaction_type: PAYMENT` (va admin panel «Tranzaksiya qo'shish» PAYMENT):

| Holat | Natija |
|---|---|
| qarz 100 000.00, to'lov 60 000.00 | `201`, qarz 40 000.00 |
| qarz 100 000.00, to'lov 100 000.00 | `201`, qarz 0.00 |
| qarz 100 000.00, to'lov 100 000.01 | `409 DEBT_EXCEEDED` |
| qarz 0.00 yoki mijoz haqdor (balans > 0) | `409 NO_OUTSTANDING_DEBT` |
| 0, manfiy, 2 xonadan ortiq kasr (`10.005`) | `422 AMOUNT_INVALID` (0.25 qabul) |

Balans ishorasi: musbat — mijoz haqdor (avans), manfiy — qarzdor; `outstanding = max(−balance, 0)` **shu valyuta**
bo'yicha (`currency`, bo'sh = UZS) — boshqa valyuta qarzi qo'shilmaydi. Tartib: ruxsat/kompaniya → mijoz qatori
`FOR UPDATE` → kalit replay (muvaffaqiyatli so'rovning qayta yuborilishi qarz 0 bo'lsa ham `200 REPLAYED`) → kassa/hisob →
qarz bilan solishtirish → PAYMENT + balans + 1C navbati + kalit bitta tranzaksiyada. Parallel (qarz 100 000; 70 000 va
60 000 turli kalit bilan bir vaqtda): ikkinchisi birinchisining commit'ini kutadi va yangilangan qarz asosida
`409 DEBT_EXCEEDED` oladi — avans hosil bo'lmaydi. Rad etilganda balans, `customer_transactions`, `sync_queue` o'zgarmaydi.
Sotuv paytidagi ichki `POS to'lov`, `RETURN`, `BONUS`, `CORRECTION`, 1C `CUSTOMER` balans surati — bu qoidaga tegmaydi.

Xato konverti (amaldagi envelope, qo'shimcha `error.details`):

```json
{ "detail": "To'lov (100000.01) qolgan qarzdan (100000.00) katta.", "message": "…",
  "error": { "status": 409, "code": "DEBT_EXCEEDED", "message": "…",
             "details": { "outstanding_debt": "100000.00", "requested_amount": "100000.01", "currency": "UZS" },
             "path": "/api/v1/customers/transactions", "method": "POST", "request_id": "…", "time": "…" } }
```

### B02 — aniq to'lov hisobi

Naqd / Uzcard / Humo — uchta alohida **kassa** (`GET /api/v1/cashboxes/`: `id`, `name`, `type`): Naqd — `type: CASH`,
Uzcard va Humo — ikkita alohida `id`, ikkalasi `type: CARD`. Klient **`cashbox_id`** yuboradi, nomdan tur taxmin qilmaydi
(nom o'zgarsa ham `id`/`type` ishlaydi). Yangi enum yo'q; `TRANSFER`/`OTHER` saqlanadi.

PAYMENT'da server: kassa mavjud, o'chirilmagan va **faol** (`400 PAYMENT_ACCOUNT_INACTIVE`); kompaniya/filial doirasi
(`400 CASHBOX_NOT_FOUND` / `CASHBOX_BRANCH_MISMATCH`, avvalgidek); kalitli so'rovda kassa majburiy (`400 CASHBOX_REQUIRED` —
bu `PAYMENT_ACCOUNT_REQUIRED` ma'nosida, kod saqlangan); **canonical `payment_type` kassaning `type`idan** — `payment_type`
yuborilmasa to'ldiriladi, yuborilib mos kelmasa `400 PAYMENT_TYPE_MISMATCH` (CARD kassaga CASH deb yozilmaydi). Turi
belgilanmagan (legacy `type: null`) kassada `payment_type` kelgan ko'rinishida qoladi (null ham) — jim CASH bo'lmaydi.
Kalitsiz eski so'rov (NaqdSavdoMobile: kassa ixtiyoriy, `payment_type` yo'q) avvalgidek yoziladi; faol kassa va turi bo'lsa
`payment_type` to'ldiriladi — regressiya yo'q.

Ledger (`debt_ledger`): undirish hisobi = `payment_type`, bo'lmasa kassa turi, bo'lmasa **`UNKNOWN`** (alohida hisob, kassa
`null`; avval CASH + sotuv kassasi deb olinardi). `UNKNOWN` undirish hech bir hisobning qaytarish chegarasini
(`REFUND_ACCOUNT_LIMIT`) oshirmaydi; `collected = known + unattributed`, yig'indi yo'qolmaydi. Hisobot
(`GET /kitchen/v2/reports/summary`): `accounts[]` da `{"id": null, "payment_type": "UNKNOWN", "name": "Noma'lum hisob (legacy)"}`
qatori va yangi `debt_collected_unattributed` maydoni.

Legacy yozuvlar: o'chirilmaydi, avtomatik ko'chirilmaydi. **Manual resolution:** admin «Mijoz to'lovlari» sahifasida hisobi
noma'lum PAYMENT qatorida «Biriktirish» (`POST /retail-admin/customer-payments/{id}/account`, kassa + kerak bo'lsa tur):
faqat bo'sh maydon to'ldiriladi, summa/vaqt o'zgarmaydi, izohga `[hisob biriktirildi: kim, qachon, kassa/tur]`, `sync_logs`
`PAYMENT_ACCOUNT`, 1C navbatida PENDING bo'lsa payload yangilanadi; biriktirilgan qator qayta yozilmaydi. `UNKNOWN`
undirishdan pul qaytarish — avval shu biriktirish, keyin oddiy `refund_allocations`. Ommaviy backfill qilinmadi (dalil yo'q).

### B03 — avans va boshlang'ich POS to'lov taqsimoti

`replay`: hujjat ochilganda **avval** shu sotuvning `POS to'lov` yozuvi(lari) `issued`dan ayiriladi, **keyin** oldindan
to'lov hovuzi sof qarzga biriktiriladi. Misol: oldindan Naqd 100 000; sotuv 100 000, POS Uzcard 60 000 → sotuvga
hovuzdan 40 000 (manba: o'sha Naqd kassasi, o'sha vaqt), hovuzda 60 000 qoladi, qarz 0, sotuvga ishlatilgan pul 100 000
(160 000 emas); keyingi 60 000 to'lovsiz sotuv hovuz bilan yopiladi. POS 0 / qisman / to'liq; teng `created_at` da tartib
`(created_at, id)` deterministik, POS yozuvi id bo'yicha oldin kelsa ham natija bir xil; `until` kelajakdagi yozuvni
kiritmaydi; POS to'lovi undirish sifatida qayta hisoblanmaydi; `outstanding ≥ 0`. Qaytarish chegarasi (`refundable_accounts`)
hovuzdan kelgan bo'lakning asl hisobi bilan hisoblanadi. Mijozning asosiy `balance` maydoni o'zgarmagan — faqat
per-sale taqsimot, cap va hisobot.

### Flutter uchun

- Qarz to'lovida `cashbox_id` yuboring (Naqd/Uzcard/Humo — serverdan olingan kassa `id`), `payment_type` yubormasa ham
  bo'ladi; `error.code` mapping: `DEBT_EXCEEDED`, `NO_OUTSTANDING_DEBT` (409), `AMOUNT_INVALID` (422),
  `PAYMENT_ACCOUNT_INACTIVE`, `PAYMENT_TYPE_MISMATCH`, `CASHBOX_REQUIRED`, `CASHBOX_BRANCH_MISMATCH`, `CASHBOX_NOT_FOUND` (400);
  `error.details.outstanding_debt` ni formada ko'rsatish mumkin. Summani clientda qarz bilan cheklash — qulaylik,
  server tekshiruvi o'rnini bosmaydi.

---

## 6. Dastur yangilanishi (auto-update) — `app=food`

MX Food desktop (Windows) relizlari kassa dasturi bilan **bir xil yo'ldan** tarqatiladi: ZIP fayl MinIO'da, versiya
markaziy bazada (hamma kompaniya uchun bitta ro'yxat — SUPERADMIN bir marta e'lon qiladi). Dasturlar bir-biridan
`app` kaliti bilan ajraladi: kassa — `pos` (standart), MXManager — `godex`, **MX Food — `food`**. Har dasturning
relizlari alohida: MX Food'ga yuklangan versiya kassaga ko'rinmaydi va aksincha; bir xil versiya raqami ikkalasida ham
bo'la oladi.

**E'lon qilish (SUPERADMIN).** Admin panel → «Dastur yangilanishlari» (`/retail-admin/desktop-updates`) → «MX Food
(Windows)» tabi → «+ Yangi versiya yuklash»: versiya, ZIP (`flutter build windows` natijasi — ichida `.exe` va DLL'lar),
o'zgarishlar izohi, «Majburiy yangilanish». Tahrirlash, ro'yxatdan olib qo'yish (ZIP arxivga ko'chadi), tiklash, eski
versiyani qayta joriy qilish va ZIP'ni yuklab olish — kassa tabidagi kabi. CI uchun API ham bor (SUPERADMIN tokeni):
`POST /api/v1/app/version/upload` (multipart: `app=food`, `version`, `file`, `notes`, `mandatory`) yoki ZIP allaqachon
MinIO'da bo'lsa `POST /api/v1/app/version` (`{"app": "food", "version", "object_key", ...}`).

**Dastur tekshiradi (token shart emas).**

```
GET /api/v1/app/version?app=food
200 {"app": "food", "version": "1.1.0", "url": "https://market.mxsoft.uz/api/v1/app/download?app=food",
     "notes": "Stol xaritasi", "mandatory": false}
404 — MX Food uchun hali reliz e'lon qilinmagan
400 — `app` noma'lum qiymat
```

- Joriy versiya — eng oxirgi yuklangan (olib qo'yilmagan) reliz. Server «sizda qaysi versiya» deb so'ramaydi —
  taqqoslash dasturda (`version` o'zidagidan yangi bo'lsa — yangilanish bor).
- `url` — tayyor yuklab olish manzili: shu manzilga `GET` → ZIP oqimi (`Content-Type: application/zip`,
  `Content-Length` bor — yuklanish foizini ko'rsatish mumkin). Manzilni o'zingiz yig'mang, javobdagisini ishlating
  (server sozlamasiga qarab MinIO havolasi ham bo'lishi mumkin).
- `mandatory: true` — dastur yangilanmasdan ishlamasligi kerak (kassada shunday); `notes` — foydalanuvchiga
  ko'rsatiladigan «nima o'zgardi».
- **`app=food` ni doim yuboring**: parametrsiz so'rov KASSA relizini qaytaradi (eski kassalar shunday ishlaydi).
- Server ZIP ichini tekshirmaydi (faqat ZIP ekanini) — arxivni ochish va almashtirish dasturning ishi. Tayyor namuna —
  kassa dasturidagi `lib/app/data/sources/app_update_api_client.dart` (so'rov), `lib/app/services/desktop_updater_service.dart`
  (yuklab olish va o'rnatish), `lib/app/core/widgets/app_update_flow.dart` (oyna); MX Food'da farqi faqat `?app=food`.

Testlar: `tests/test_desktop_updates.py`.

---

## Umumiy natija

- **Kodda tayyor:** 4/4 band. Testlar: `tests/test_mx_food_contracts.py` — 9 ta (real PostgreSQL), butun to'plam
  bilan birga o'tadi; `uv run python -c "import app"` toza; `alembic heads` — bitta (`tt4e0f1a2b3c`).
- **Migratsiya:** bitta — `tt4e0f1a2b3c` (3 jadvalga ustunlar + unikal indeks + sale_items backfill). Tenant bazalarda
  startup'da avtomatik; `RUNTIME_COLUMNS` qo'shimcha kafolat.
- **Deploy:** `new` branch'iga push → `market.mxsoft.uz` o'zi deploy qiladi (bir-ikki daqiqa). Deploy'dan keyin
  `GET /api/v1/cashboxes/` javobida `type` maydoni paydo bo'lishi — tekshiruv belgisi.
- **Eski klientlar:** `GET /sales/`, `GET /cashboxes/`, `POST /customers/transactions` (kalitsiz) javob/so'rov
  shakli o'zgarmagan — faqat yangi ixtiyoriy maydonlar qo'shildi.
- Admin panel: `apps/retail_admin/api_docs.py` tavsiflari yangilandi; to'liq hujjat — [DATA_READ_API.md](DATA_READ_API.md)
  5-, 6-, 8-bo'limlar.
