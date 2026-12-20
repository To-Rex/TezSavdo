# Nasiya savdo (`NASIYASAVDA`) — muddatli to'lov moduli

Yangi faoliyat turi `NASIYASAVDA` («Nasiya savdo»): do'kon/supermarket (RETAIL) bilan bir xil
savdo, kassa, ombor, mijoz, 1C va hisobotlar **100% saqlanadi**, ustiga nasiya (muddatli to'lov)
va Distribution (`/trade`) paneli imkoniyatlari qo'shiladi.

## Hisob-kitob qoidasi (1C `Перерасчет()`)

`apps/nasiya/calc.py` — sof funksiyalar:

- `Цена = ЦенаСтандарт × (1 + Процент/100)` (`price_with_percent`, `recalc_items`), `Сумма = Цена × Колво`.
- Qo'lda `percent` berilmasa yoki `0` bo'lsa — tarifning foizi; aks holda kiritilgan foiz.
- `ВсегоОплата` — boshlang'ich to'lovlar yig'indisi; `Консигнация = total − paid`.
- `ГрафикаОплаты` — `financed / months` teng oylik to'lovlar; sana `add_months(first_date, k−1)`;
  `end_date = add_months(first_date, months−1)`. Oxirgi qator yaxlitlash qoldig'ini oladi — grafik
  yig'indisi `financed` ga **aynan** teng (999,99 kabi yaxlitlashda ham; tiyin aniqligi).

## Ma'lumot modeli (`apps/nasiya/models.py`, migratsiya `hf9c0d1e2f3a`)

- `credit_tariffs` — tariflar: `name`, `external_id`, `percent`, `months`, `is_active`.
- `installment_contracts` — shartnoma: `external_id`, `sale_id`, `customer_id`, `branch_id`,
  `tariff_id`, `tariff_name`, `percent`, `months`, `total_amount` (foiz bilan jami),
  `paid_amount` (boshlang'ich to'lov), `financed_amount` (nasiya), `monthly_amount`,
  `first_payment_date`, `end_date`, `status` (`ACTIVE`/`CLOSED`/`CANCELLED`), `source`
  (`LOCAL`/`1C`), `synced_to_1c`, `onec_document_id`.
- `installment_schedules` — grafik qatorlari: `contract_id`, `seq`, `due_date`, `amount`,
  `paid_amount`, `status` (`PENDING`/`PARTIAL`/`PAID`), `paid_at`.
- `installment_payments` — qabul qilingan to'lovlar: `contract_id`, `customer_transaction_id`,
  `amount`, `payment_type`, `cashbox_id`, `note`, `synced_to_1c`.

## Sotuv va to'lov oqimi (`apps/nasiya/service.py`)

- **Nasiya sotish** — `create_contract`: bitta tranzaksiyada oddiy sotuv
  (`create_sale_idempotent`, `origin="NASIYA"`), qarz (`DEBT` qatori `financed_amount` ga),
  shartnoma va grafik yoziladi; `external_id` yoki `sale_external_id` bo'yicha idempotent.
  Tovar narxi qatorda berilmasa do'kon narxi (`prices`, filial → kompaniya → umumiy) olinadi.
  Qoldiq, kassa, qarz, mijoz jurnali — mavjud yadro yo'llari bilan (1C `SALE` navbati ham chiqadi).
- **To'lov qabul qilish** — `receive_payment`: summa qolgan nasiyadan oshmaydi; mijoz jurnali
  `record_customer_transaction(PAYMENT)` orqali yoziladi (balans kamayadi, 1C `PAYMENT` navbati),
  keyin grafikning eng eski qatorlariga FIFO taqsimlanadi. Oxirgi to'lovda shartnoma `CLOSED`.
- **1C ga yuborish** — `SyncQueue`: `INSTALLMENT` (shartnoma + grafik + qatorlar + tarif) va
  `INSTALLMENT_PAYMENT` (to'lov). `gate.may_enqueue()` hurmat qilinadi; o'chirilgan kompaniyada
  navbat yozilmaydi, `synced_to_1c=true` bo'ladi. Mavjud `SALE` va `PAYMENT` payload'lari
  o'zgarmagan.

## 1C dan yuklash (`apps/sync/from-1c`)

- `CREDIT_TARIFF` — tariflar (`external_id`/nom bo'yicha upsert).
- `INSTALLMENT` — shartnoma + grafik (`external_id` bo'yicha idempotent; mijoz
  `customer_id`/`customer_external_id`, tarif `tariff_id`/`tariff_external_id`, grafik
  berilmasa `financed_amount` + `months` + `first_payment_date` dan quriladi).

## Panel (`/trade/nasiya`) va mobil API

- `NASIYASAVDA` kompaniyalarida `/trade` paneli (Distribution imkoniyatlari: xarita, mijozlar,
  buyurtmalar, moliya, ombor, hisobotlar, markirovka, foto hisobotlar, 1C) va yangi
  **Nasiya savdo** sahifasi ochiladi: KPI, tariflar CRUD, shartnomalar ro'yxati, yangi nasiya
  sotish (tovar/mijoz/tarif/to'lov, oldindan hisoblash), shartnoma detali, grafik va to'lov qabul.
- Panel JSON API: `/trade/api/nasiya/tariffs`, `/contracts`, `/contracts/{id}`,
  `/contracts/{id}/pay`, `/preview`, `/options`, `/summary`, tovar tamg'alari (`/tags/products`,
  `/products/{id}/tags...`, `/tags/{id}`).
- Mobil API (JWT): `/api/v1/trade/nasiya/tariffs`, `/summary`, `/contracts`,
  `/contracts/{id}`, `/contracts` (POST), `/contracts/{id}/pay`, `/preview` va o'sha tovar
  tamg'alari yo'llari.
- Ikkala API'ning umumiy biznes mantiqi — `apps/nasiya/handlers.py` da; `routes.py` / `api_routes.py`
  faqat manzil, autentifikatsiya (panel cookie / mobil JWT) va sxemalar uchun yupqa o'ramlar.
- `/trade/bootstrap` `features` ro'yxatiga `nasiya` faqat `NASIYASAVDA` kompaniyalarida qo'shiladi.
- Login yo'nalishi: nasiya kompaniyasida kassir/sotuvchi `/retail-admin/kassa` (RETAIL kabi),
  qolgan xodimlar `/trade`; adminlar `/retail-admin` da qoladi.

## Boshqa turlarga ta'sir

`DISTRIBUTION`, `RETAIL`, `KITCHEN`, `FITNESS`, `CLOTHING` uchun barcha mavjud yo'llar,
kontraktlar, vazifalar va ko'rinishlar o'zgarishsiz qoldi. `sync_queue.entity_type` ustuni
kengaytirildi (`VARCHAR(64)`), evalgar tur qiymatlari o'zgarmadi. Yangi `/trade/nasiya` va
`/api/v1/trade/nasiya/*` manzillari boshqa tur kompaniyalarida 404 qaytaradi.

## Tovar tamg'alari (`nasiya_product_tags`, migratsiya `ji2f3a4b5c6d`)

Har bir tovarga **cheksiz (1:N)** tamg'a biriktiriladi — alohida jadvalda, tovar yozuviga
JSON sifatida tiqilmaydi (minglab tamg'a uchun). `code` — tamg'a kodi (global UNIQUE),
`doc_id` — ixtiyoriy 1C hujjat id si (yagona EMAS: bitta hujjatda bir nechta tamg'a bo'ladi,
bir xil `doc_id` bir nechta tamg'ada qaytadi; qidiruv uchun partial indeks `doc_id IS NOT NULL
AND deleted_at IS NULL`), `created_by` — kim yaratgan. Kod avvalgidek global UNIQUE.

- **Generator** (`apps/nasiya/tags.py` `generate_code`) — foydalanuvchining ishlab turgan
  algoritmi aynan saqlangan: `part1 = random.randint(10, 99)`, `part2 = random.randint(10, 99)`,
  `seconds = (datetime.now() − datetime(1,1,1)).days * 86400 + delta.seconds`,
  `part3 = random.randint(1000000, 9999999)` → `f"{part1}{part2}{seconds}{part3}"` (22 raqam).
- **To'qnashuvga qarshi**: `code` bo'yicha UNIQUE cheklov + `INSERT ... ON CONFLICT DO NOTHING`
  va to'qnashgan kodni avtomatik qayta yaratish (retry). Algoritm/format o'zgarmaydi.
- **Mahalliy va 1C**: panel/mobil API dan generatsiya qilinganda `doc_id = NULL` (ixtiyoriy
  `doc_id` berilsa — barcha yaratilgan tamg'alarga qo'llanadi); 1C dan kelgan tamg'alar `doc_id`
  bilan saqlanadi; mavjud kodga keyin `doc_id` biriktiriladi (yoki almashtiriladi/tozalanadi).
  Bir xil `doc_id` bir nechta tamg'aga umumiy bo'lishi mumkin (bir hujjat → ko'p tamg'a).
  Soft-delete qilingan kod qayta yuklansa o'sha yozuv tiklanadi (dublikat yaratilmaydi).
  Migratsiya `yh2b3c4d5e6f` eski `uq_nasiya_product_tags_doc_id` UNIQUE indeksini oddiy indeksga
  almashtiradi.
- **Admin panel tovar kartasi (`/retail-admin/products/{id}`)**: «Nasiya tamg'alari» bloki — kod, `doc_id`,
  IMEI 1, IMEI 2, yaratilgan sana (oxirgi 100 ta, jami soni bilan; bo'sh bo'lsa izoh). Yuqoridagi havola
  `#pd-tags` ga olib boradi.
- **Panel (`/trade/nasiya`)**:
  - «Tovarlar tamg'alari» kartasi — qidiruv (kod, doc_id, IMEI), tovar bo'yicha tamg'a/doc_id sanoqlari; «Tamg'alar»
    dialogi: generatsiya (son + ixtiyoriy `doc_id`, bir martada 10 000 gacha), yuklash (matn/fayl:
    har qator `kod` yoki `kod | doc_id`; umumiy `doc_id`), qidiruv/holat filtri, sahifalash (50 tadan),
    nusxalash, `doc_id` biriktirish, o'chirish, ko'rinayotganini nusxalash.
  - **«Nasiya sotish» formasidagi har tovar qatorida** «Tamg'alar» tugmasi va sanoq — tovarni
    tanlaganda faollashadi, o'sha dialog shu tovar uchun ochiladi (formadan chiqmasdan).
  - **Reaktiv**: har o'zgarish `realtime` orqali `changed` hodisasi (`nasiya_tags`) yuboradi;
    ochiq sahifa/dialog ro'yxat va sanoqlarni sahifani yangilamasdan yangilaydi (WebSocket
    uzilsa 45 s da poll). `apps/trade/ws.py` endi `NASIYASAVDA` ni ham qabul qiladi.
  - Panel API: `GET /trade/api/nasiya/tags/products`, `GET /trade/api/nasiya/products/{id}/tags`,
    `POST .../tags`, `POST .../tags/generate`, `POST .../tags/upload`, `PATCH|PUT /trade/api/nasiya/tags/{id}`,
    `DELETE /trade/api/nasiya/tags/{id}`. Mobil API: xuddi shular `/api/v1/trade/nasiya/...`
    (yozish `service.can_write` rollari: SUPERADMIN/ADMIN/MANAGER/CEO/SALESMAN; o'qish hamma).
  - `/options` tovar qatoriga `tag_count` va `doc_count` qo'shadi.
- **Qurilma ma'lumotlari (2026-12-19, 1C uchun ixtiyoriy)**: har bir tamg'ada `imei1`, `imei2`
  (≤ 32 belgi, bo'shliqsiz) va 1C aytgan `created_at` (`YYYY-MM-DD` / `YYYY-MM-DDTHH:MM:SS`) saqlanadi.
  Mahalliy yaratilgan tamg'alarda IMEI bo'sh, `created_at` — server vaqti. `imei1`/`imei2`/`created_at`
  yuborilmasa mavjud tamg'ada avvalgi qiymat qoladi; `PATCH` (panel/mobil API) bilan tahrirlash/tozalash
  mumkin. Qidiruv (`q`) endi IMEI bo'yicha ham ishlaydi.
- **1C (`/sync/from-1c`)**:
  - Yangi tur `PRODUCT_TAG` — element: `product_external_id`/`product_id` + `tags` (kodlar yoki
    `{code, imei1?, imei2?, created_at?, doc_id?}` obyektlari; bitta obyekt ham qabul qilinadi) yoki
    bitta `tag`/`code` + ixtiyoriy `doc_id`/`imei1`/`imei2`/`created_at` (element darajasidagi
    qiymatlar `tags[]` ichidagi obyektlarda ustidan yozish mumkin). **`doc_id` `tags[]` ichida
    takrorlanishi shart emas** — element darajasida bir marta berilsa barcha tamg'alarga qo'llanadi
    (bir xil `doc_id` bir nechta tamg'ada — to'qnashuv emas). Idempotent; mavjud kodga `doc_id` /
    IMEI / sana biriktiriladi; `PRODUCT_TAG` sinov rejimida (`dry_run`) ishlaydi.
  - `PRODUCT` elementida ixtiyoriy `tags` / `nasiya_tags` / `product_tags` (o'sha maydonlar) — tovar
    yozilgach tamg'alar shu tovarga biriktiriladi (xatolari `errors[]`, tovar baribir yoziladi).
  - `INSTALLMENT` elementida ixtiyoriy `items[].tags` (yoki `tag`/`codes`/`tamga`) — shartnoma
    bilan birga tovar tamg'alari ham yuklanadi; xatolari `errors[]`.
- Migratsiya `xg1a2b3c4d5e` — `nasiya_product_tags.imei1`, `imei2`.
- Migratsiya `yh2b3c4d5e6f` — `doc_id` UNIQUE cheklovi olib tashlandi (bir hujjatda ko'p tamg'a).
- Testlar: `tests/test_nasiya_tags.py`.
