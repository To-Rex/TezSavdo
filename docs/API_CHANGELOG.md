# API o'zgarishlar jurnali

Integratsiyaga (1C, kassa, mobil) ta'sir qiladigan o'zgarishlar — yangisi tepada. Mavjud so'rovlar ishlashda davom etadi:
o'zgarishlar faqat qo'shimcha (yangi ixtiyoriy maydon, yangi tur, yangi manzil), aks holda alohida yoziladi.

> API o'zgarganda shu faylga ham bir qator qo'shiladi (`CLAUDE.md` qoidasi).

## 2026-12-19

- **Nasiya tovar tamg'alari — `doc_id` endi yagona emas (bir hujjatda bir nechta tamg'a).**
  Eski partial UNIQUE cheklov 1C bitta hujjat ichida bir nechta tamg'a yuborganda `doc_id band`
  xatosiga olib kelardi. Endi bir xil `doc_id` bir nechta tamg'ada (turli tovarlarda ham) bo'lishi
  mumkin; migratsiya `yh2b3c4d5e6f` eski indeksni oddiy indeksga almashtiradi. `PRODUCT_TAG` da
  `doc_id` element darajasida bir marta beriladi — `tags[]` obyektlarida takrorlash shart emas
  (obyektdagi `doc_id` ixtiyoriy ustunlik qiladi); `tags` bitta obyekt bo'lib kelsa ham qabul
  qilinadi. Panel/mobil `PATCH /.../tags/{id}` va generatsiya (`count > 1` bilan umumiy `doc_id`)
  ham endi to'qnashuv bermaydi; `TAG_DOC_ID_TAKEN`, `TAG_DOC_ID_SINGLE` xatolari olib tashlandi.

- **Nasiya tovar tamg'alari — 1C dan ixtiyoriy IMEI 1 / IMEI 2 va `created_at`.** `PRODUCT_TAG`
  (shuningdek `PRODUCT` / `INSTALLMENT` ichidagi `tags[]`) elementlarida endi `imei1`, `imei2`
  (≤ 32 belgi) va 1C yaratilgan sanasi `created_at` (`YYYY-MM-DD` yoki `YYYY-MM-DDTHH:MM:SS`)
  yuboriladi — element darajasida umumiy yoki har bir tamg'a obyektida alohida. Bo'sh berilsa
  yangi tamg'ada IMEI bo'sh, sana — server vaqti; mavjud tamg'ada berilmagan maydon avvalgidek
  qoladi. Panel/mobil API `PATCH /trade/api/nasiya/tags/{id}` va
  `/api/v1/trade/nasiya/tags/{id}` endi `doc_id` bilan birga `imei1`, `imei2`, `created_at` ni
  ham tahrirlaydi; ro'yxat javobida bu maydonlar, qidiruvda IMEI ham qatnashadi. Migratsiya
  `xg1a2b3c4d5e`; yangi xato kodlari: `TAG_IMEI_INVALID`, `TAG_CREATED_AT_INVALID`.

- **Admin panel «API hujjatlari» va MX Agent — to'liq va reaktiv API bilimi.** OpenAPI dan yashirilgan ichki/yordamchi
  JSON API lar (`/.json`, `/api/`, `/mcp`, fitness POS API) ham katalogga qo'shildi; MX Agentda `api_changes()` vositasi
  va API o'zgarishlarini avtomatik aniqlash (`docs/API_REGISTRY.json`, `scripts/sync_api_registry.py`) ishlaydi.
  Mavjud API manzillari va kontraktlari o'zgarmagan.

- **1C — `STOCK` / `SUPPLIER_RETURN`: hujjat sarlavhasi `items`dan tashqarida va qatorning o'z summasi (yangi
  ixtiyoriy rejim).** So'rov ildizida `document` (bitta obyekt) yoki `documents` (ro'yxat) yuboriladi:
  `document_id` (majburiy), `supplier_external_id`, `total_amount` (hujjatning umumiy summasi), `comment`,
  `document_date`, `currency`. Shu hujjatning qatorlarida `amount` (yoki `line_total` / `total_amount`) endi
  **qatorning o'z summasi** (`quantity × cost_price`); ustunlik `line_total` → `amount` → `total_amount`. Umumiy
  summa faqat hujjat sarlavhasidan olinadi. Eski usul — sarlavhani har
  qatorda bir xil takrorlash — o'zgarmaydi. Nazorat summasi qatorlar yig'indisi bilan solishtiriladi (farq —
  `warnings[]`), noto'g'ri qator summasi — o'sha qator `errors[]`. `POST` va `PATCH` da ishlaydi; `document`/
  `documents` boshqa turlarga yuborilsa `400`. Batafsil: `docs/1C_RETAIL_API.md` 2.6.1a.

- **1C — ta'minotchilar qarzdorligini o'qish (yangi manzillar, faqat `GET`).** `GET /api/v1/suppliers/balances` —
  ta'minotchilar va balanslari valyutalar kesimida (`balances[]`: `currency`, `amount`, `direction` — `WE_OWE` /
  `OWES_US`; filtr `state` = `all` | `debt` | `advance` | `nonzero`, `search`, `updated_since`, `skip` / `limit`);
  `GET /api/v1/suppliers/documents` — balansni tashkil qilgan kirim / qaytarish / to'lov hujjatlari (gibrid rejim;
  filtr `supplier_external_id`, `kind`, `source`, `date_from` / `date_to`, `updated_since`, `include_deleted`).
  Ishora: musbat — kompaniya ta'minotchiga qarzdor. Hech narsa o'zgartirmaydi; mavjud so'rovlar avvalgidek.
  Kassir / sotuvchi tokeniga yopiq (403). Batafsil: `docs/1C_RETAIL_API.md` 2.6.5, 6-band.
- **1C — ta'minotchi bilan hisob-kitob hujjatlar orqali (gibrid rejim).** Hammasi qo'shimcha; kalitlar yuborilmasa
  va «1C boshqaradi» rejimida so'rov / javob avvalgidek. Batafsil: `docs/1C_RETAIL_API.md` 2.6.5, 3.3b.
  - `STOCK` (kirim hujjati, `document_id` bilan) va `SUPPLIER_RETURN` da to'rtta yangi IXTIYORIY kalit — hujjat
    sarlavhasi (har qatorda bir xil): `supplier_external_id`, `total_amount`, `comment`, `document_date`. Ta'minotchi
    berilsa kirim uning qarzini `total_amount` ga oshiradi, qaytarish kamaytiradi; ta'minotchisiz `total_amount` —
    nazorat summasi (qatorlar yig'indisidan farq qilsa `warnings[]`).
  - Qarz hujjat raqamiga bog'langan (`supplier_documents`, migratsiya `po8f9a0b1c2d`): qayta kelgan hujjat faqat farqni
    yozadi, `DELETE` qaytaradi — ikki marta hisoblanmaydi.
  - Yangi xatolar: `SUPPLIER_NOT_FOUND` (ta'minotchi kodi topilmadi — hujjatning hech bir qatori yozilmaydi),
    `HYBRID_ONLY`; ta'minotchi `total_amount` siz — `REQUIRED_FIELDS`; qatorlarda har xil sarlavha, noto'g'ri summa /
    sana — `INVALID_VALUE`.
  - Yangi tur **`SUPPLIER_PAYMENT`** (`POST` / `PATCH` / `DELETE /api/v1/sync/from-1c`, sinov rejimi ham): ta'minotchiga
    to'lov hujjati (`external_id`, `supplier_external_id`, `amount`, `currency`, `paid_at`, `comment`); manfiy `amount`
    — pul qaytdi / boshlang'ich qarz.
  - **Xatti-harakat o'zgarishi (faqat gibrid rejim):** ta'minotchi kontragentining `CUSTOMER` → `balance` / `balances`
    qiymati balansni endi USTIDAN YOZMAYDI — faqat solishtiriladi (`warnings[]`). Oddiy mijoz — avvalgidek.
  - **TezSavdo → 1C:** gibrid rejimda dasturda kiritilgan ta'minotchi to'lovi navbatga `SUPPLIER_PAYMENT` bo'lib tushadi
    (`SP-<raqam>`); 1C uni shu raqam bilan saqlasin — qaytib kelsa takror hisoblanmaydi.

## 2026-12-18

- **1C `STOCK` — tannarxidan past sotish taqiqi (`allow_below_cost`).** Qoldiq elementida yangi IXTIYORIY kalit
  `allow_below_cost` (`true` / `false`; berilmasa — cheklov yo'q, avvalgidek). Gibrid rejimda `false` kirim
  partiyasiga yoziladi (`stock_lots.allow_below_cost`, migratsiya `on7e8f9a0b1c`) va kassalarga tovarning eng past
  narxi boradi: **`GET /sync/catalog` → `stocks[].min_price`** (yangi ixtiyoriy kalit; taqiq yo'q — `null`; taqiq
  o'zgarsa qator deltaga tushadi). Kassa dasturi (yangi reliz) va veb-kassa shu narxdan past sotuvni yakunlamaydi.
  Server sotuvni rad etmaydi — «Sotuvlar»da yangi filtr «TANNARXDAN PAST» va nishon. Noto'g'ri qiymat —
  `INVALID_VALUE`. Eski kassa `min_price` ni o'qimaydi — yangilanmaguncha avvalgidek sotadi. Batafsil:
  `docs/1C_RETAIL_API.md` 2.6.0, `docs/KASSA.md` 4.

- **1C `STOCK` — tannarx boshqa valyutada.** Qoldiq elementida yangi IXTIYORIY kalit `currency` — `cost_price` ning
  valyutasi (xalqaro kod: `USD`, `EUR` …; bo'sh / `UZS` — so'm, avvalgidek). Gibrid rejimda tannarx KIRIM KUNIDAGI kurs
  bilan so'mga o'giriladi (partiya tannarxi so'mda qoladi), asl narx / valyuta / kurs partiyada saqlanadi
  (`stock_lots.cost_cur`, `cost_currency`, `currency_rate`; migratsiya `nm6d7e8f9a0b`). O'sha kunga kurs yuklanmagan —
  element yozilmaydi (`CURRENCY_RATE_MISSING`); noto'g'ri kod — `INVALID_VALUE`. Kalit yuborilmasa hech narsa
  o'zgarmaydi. Batafsil: `docs/1C_RETAIL_API.md` 2.6.0, `docs/MULTI_CURRENCY.md` 12.

- **1C `STOCK` — tannarx, yaroqlilik muddati va kirim sanasi (gibrid rejim).** Qoldiq elementida uchta yangi
  IXTIYORIY kalit: `cost_price` (bir dona tannarxi, ≥ 0), `expiry_date` (`YYYY-MM-DD`), `received_at` (kirim sanasi,
  kelajak emas) — `POST` va `PATCH /api/v1/sync/from-1c`. Kompaniya gibrid rejimda bo'lsa (`companies.onec_hybrid`)
  partiya (FIFO) hisobi yoqiladi: kirim hujjati shu ma'lumot bilan partiya ochadi, qayta yuborish / `PATCH`
  partiyani tuzatadi, `DELETE` shu hujjat partiyasidan oladi; suratda oshgan qismi partiya bo'ladi. Kalitlar
  berilmasa so'rov va javob avvalgidek. «1C boshqaradi» rejimida kalitlar saqlanmaydi — `warnings[]`. Yaroqsiz
  qiymat — o'sha element `errors[]` (`INVALID_VALUE`), yozilmaydi. Migratsiya `ml5c6d7e8f9a` (allaqachon gibrid
  kompaniyalarda partiyalar joriy qoldiqqa tenglanadi). Batafsil: `docs/1C_RETAIL_API.md` 2.6.0.

- **Ovozli boshqaruv — ovoz egasi tekshiruvi (speaker verification).** Yangi ichki admin yo'llari:
  `GET /retail-admin/voice/owner`, `POST /retail-admin/voice/owner/enroll`, `DELETE /retail-admin/voice/owner`,
  `POST /retail-admin/voice/verify` (multipart WAV) — profil `user_voiceprints` jadvalida (migratsiya
  `kj3a4b5c6d7e`). Boshqa odamning ovozi AI/parser/tasdiqqa o'tmaydi; tashqi 1C/kassa/mobil API o'zgarmagan.

## 2026-12-17

- **Nasiya savdo — tovar tamg'alari (yangi jadval `nasiya_product_tags`, migratsiya `ji2f3a4b5c6d`).**
  Bitta tovarga cheksiz tamg'a: `code` (noyob) va ixtiyoriy `doc_id` (faol yozuvlarda yagona).
  Yangi panel API: `GET /trade/api/nasiya/tags/products`, `GET /trade/api/nasiya/products/{id}/tags`,
  `POST /trade/api/nasiya/products/{id}/tags` (birlashgan), `/generate` (son + ixtiyoriy `doc_id`),
  `/upload` (matn yoki ro'yxat), `PATCH|PUT /trade/api/nasiya/tags/{id}` (`doc_id`), `DELETE /trade/api/nasiya/tags/{id}`;
  mobil API'da `/api/v1/trade/nasiya/...` xuddi shular. `GET /options` tovarda `tag_count`/`doc_count`
  qo'shadi. 1C: yangi `PRODUCT_TAG` turi; `PRODUCT` va `INSTALLMENT` elementlarida ixtiyoriy `tags`
  (mavjud payload'lar o'zgarishsiz). `/trade/ws` endi NASIYASAVDA kompaniyalarida ham ishlaydi;
  tamg'a o'zgarishi `changed` (`nasiya_tags`) sifatida real vaqtda yuboriladi. Batafsil: `docs/NASIYA.md`.

## 2026-12-17

- **Retail admin — MX Agent ovozli suhbat (`/retail-admin/ai/voice`, ichki sahifa).** Yangi `GET /retail-admin/ai/voice`
  — alohida real vaqtli suhbat sahifasi (faqat mikrofonni o‘chirish va tugatish tugmalari; yangi aurora/orb/zarracha
  dizayni): tinglash → `POST /retail-admin/ai/send` → javob oqimi **mahalliy Gapiring v2** bilan jumlama-jumla o‘qiladi →
  yana tinglash. Yangi `POST /retail-admin/ai/voice/speak` — `{text, voice?}` → NDJSON `start`/`audio` (24 kHz 16-bit PCM,
  base64)/`done` yoki `error`; `gapiring` yoki model bo‘lmasa 503 `TTS_UNAVAILABLE` (sahifa brauzer ovoziga qaytadi);
  matn saqlanmaydi. `POST /ai/send` ga ixtiyoriy `voice: true` qo‘shildi (javob modeliga shu tur uchun qisqa o‘zbekcha
  gapirish uslubi ko‘rsatmasi; tizim matni, ruxsatlar, limitlar, tarix va bazadagi xabar o‘zgarmaydi; standart `false` —
  avvalgi xatti-harakat). Ovozni tanish brauzer streaming yoki mavjud `POST /ai/voice` orqali; yangi yozuvchi endpoint
  yo‘q. `/retail-admin/ai` da «Ovozli suhbat» tugmasi. Batafsil: `docs/AI_CHAT.md`, testlar: `tests/test_ai_voice_call.py`.

- **1C `PROMOTION` POST/PATCH — MissingGreenlet 500 tuzatildi; xatolar o‘zbekcha.** Mavjud aksiya yangilanayotganda
  `tiers` yuborilmasa server eski pog‘onalarni alohida so‘rov bilan o‘qiydi (avval `promotion.tiers` lazy-load
  qilib `MissingGreenlet` / HTTP 500 berardi). Mavjud TIERED aksiya `tiers` siz yangilansa pog‘onalar saqlanadi;
  oddiy PRODUCT/BUY_X_GET_Y/CART/BUNDLE eski payload bilan avvalgidek ishlaydi. Noto‘g‘ri qoida/maydon (masalan
  `tiers` narxi pasaymasa, `value` son emas, `product_ids` ro‘yxat emas, filial/tovar topilmasa) endi HTTP 200
  javobidagi `errors[]` / `problems[]` da aniq o‘zbekcha sabab bilan qaytadi (`errors_raw` — asl texnik matn).
  Formalar/`errors[]` tuzilishi o‘zgarmagan.

- **Retail admin — ovozli boshqaruv (ichki API, `include_in_schema=False`).** `POST /retail-admin/voice/parse`
  — matn + joriy sahifa + ruxsat etilgan bo‘limlar → tuzilgan amal (`NAVIGATE`, `SEARCH`, `OPEN_DIALOG`, `THEME`,
  `SCROLL`, `BACK`, `REFRESH`, `CLOSE`, `STOP`, `HELP`, `UNKNOWN`); hech narsa yozmaydi, bo‘limlar
  `di.access_of(user)` bilan filtrlanadi. `POST /retail-admin/voice/transcribe` — 16 kHz mono WAV → matn (mavjud
  `/ai/voice` manbalari: tinyasr yoki provayder; xato kodlari bir xil; `ai` bo‘limi huquqi talab qilmaydi —
  ikkala yo‘l `voice → home` ko‘prigi bilan ochiladi). Brauzerda suzuvchi ovozli panel (SpeechRecognition streaming
  yoki MediaRecorder→WAV fallback, variantlar, tarix, sozlamalar, `Alt+V`) barcha admin sahifalarida. Mavjud
  endpointlar/funksiyalar o‘zgarmagan. Batafsil: `docs/VOICE_CONTROL.md`, testlar: `tests/test_voice_control.py`.

## 2026-12-16

- **Oshxona printerlari (`/api/v1/kitchen/v2/print/...`) — MX Food so'rovlari (1–12).** Hammasi qo'shimcha:
  `PATCH /print/printers/{id}` `agent_id` (shu filialning faol agenti; printer id/yo'nalishlar joyida, PENDING yangi
  agentga, UNKNOWN joyida); `GET /print/agents` qatorida `pending_jobs` va tokeni tugagan agent `status: "EXPIRED"`;
  yangi job javobida `agent_offline: true` agar agent tirik bo'lmasa; `POST /print/jobs/{id}/resolve`
  `resolution: "DISMISS"` (majburiy `reason`, PENDING/BLOCKED/UNKNOWN → `DISMISSED`); `POST /print/jobs/{id}/result`
  da `error_code` (1–200 belgi) yoki eski `error` (1–64 belgi; boshqaruv belgilari tozalanadi); har `VALIDATION`
  javobida `errors[].reason` va `error.details.{field,reason,fields}`; `paper_width_mm` 58/**76**/80, kenglik
  o'zgarganda PENDING/BLOCKED hujjat yangi kenglikda qayta yaratiladi (`document_sha256` yangilanadi), COPY ham
  hozirgi kenglikda; `POST /print/agents/{id}/renew` bir xil `device_id` + `Idempotency-Key` bilan 10 daqiqa ichida
  o'sha yangi tokenni qaytaradi, eski token 10 daqiqa grace; bir filial + `device_id` faol agentga qayta pairing
  o'sha agent id sini saqlaydi. `GET /sales/` va sotuv tafsilotida **yangi** (1C'ga chiqmaydi): `order_id` va
  `sale_receipt_job_id` (sotuvning oxirgi `SALE_RECEIPT` jobi). `POST /orders/{id}/items/{item_id}/cancel` WAITING/
  PREPARING dan bekor qilganda `KITCHEN_CANCEL` jobi (bo'limning `KITCHEN_TICKET` printeriga) — hujjatda
  `title: "BEKOR QILINDI"`, stol/buyurtma/ofitsiant/vaqt/taom/bekor va qolgan miqdor/sabab. `cancel_sale` bog'langan
  oshxona buyurtmasini `financial_status = CANCELLED` qiladi (hisobotdan chiqadi). Migratsiya `ig0d1e2f3a4b`.
  Batafsil: `docs/KITCHEN_V2.md` §6.10.

## 2026-12-15

- **Nasiya savdo (`NASIYASAVDA`) — yangi faoliyat turi va modul.** `companies.business_type` va
  `tenants.business_type` qiymati endi `NASIYASAVDA` ham bo‘lishi mumkin. Do‘kon funksiyalari (katalog,
  kassa, ombor, sotuv, mijoz, 1C) RETAIL bilan bir xil saqlanadi; `/trade` paneli va
  `/api/v1/trade/...` mobil API ham ochiladi (`bootstrap.features` ga `nasiya` qo‘shiladi). Yangi panel
  sahifasi `/trade/nasiya` va JSON API: `/trade/api/nasiya/tariffs`, `/contracts`, `/contracts/{id}`,
  `/contracts/{id}/pay`, `/preview`, `/options`, `/summary`; mobil API: `/api/v1/trade/nasiya/...`
  (JWT, faqat `NASIYASAVDA`). 1C: yangi `entity_type` — `CREDIT_TARIFF` (kredit tariflari) va
  `INSTALLMENT` (nasiya shartnomasi + to‘lov grafigi) kiruvchi `/sync/from-1c` da; chiquvchi navbatda
  `INSTALLMENT` va `INSTALLMENT_PAYMENT` turlari. Yangi jadvallar `credit_tariffs`,
  `installment_contracts`, `installment_schedules`, `installment_payments` (migratsiya `hf9c0d1e2f3a`);
  `sync_queue.entity_type` `VARCHAR(64)` ga kengaytirildi. Mavjud SALE/PAYMENT payload’lari va boshqa
  faoliyat turlari o‘zgarmagan. Batafsil: `docs/NASIYA.md`.

- **Bosh sahifa va qurilma faollashtirish (1C).** `/trade` bosh sahifasida «1C hisoboti» tabi: `get_sales_by_category`
  (kategoriya/agentlar, reja/bajarilish) + `get_report_by_client` (OKB/AKB/natija) — parallel; API
  `/trade/api/report/dashboard` va mobil `/api/v1/trade/reports/dashboard`. Qurilmalar: `GetListQueryActivation`
  (so‘rovlar) va `ActivationDevice` (POST `{id}` — tasdiqlash, faqat `marking.can_write` rollari; kesh tozalanadi) —
  `/trade/api/report/activation`, `POST /trade/report/activation`, mobil `/api/v1/trade/devices/activation`.
  `apps.trade.onec.sales_by_category` endi xulosa obyektini ham tushunadi (`sales[]`).

- **Yangi mobil API: `/api/v1/trade/...` (faqat `DISTRIBUTION` kompaniyalari).** JWT (`Authorization: Bearer …` yoki
  `X-API-KEY`) bilan ishlaydi; boshqa turdagi kompaniyalarda 404. `GET /api/v1/trade/bootstrap` — profil, ruxsatlar,
  imkoniyatlar; `/map`, `/location`, `/staff`, `/devices`, `/clients` (+ `/clients/{id}/akt-sverka`), `/orders`,
  `/finance`, `/sales`, `/payments`, `/customers`, `/warehouse`, `/reports/client`, `/reports/summary`, `/marking…`
  (ro‘yxat, 1C hisobotlari, preview/receive/write-off/restore), `/photo-reports/tabs|delivery|photo/{id}|1c-image`.
  1C javoblari serverda keshlanadi; 1C GET javoblariga `Cache-Control: private, max-age=30`. Realtime — mavjud
  `/api/v1/realtime/events` va `/realtime/ws`. Batafsil: `docs/TRADE.md` «Mobil API».

## 2026-12-13

- **Yangi faoliyat turi `CLOTHING` (Kiyim-kechak).** `companies.business_type` va markaziy
  `tenants.business_type` qiymati endi `RETAIL | KITCHEN | FITNESS | CLOTHING` bo'lishi mumkin. `CLOTHING`
  **ichki jihatdan `RETAIL` bilan bir xil** ishlaydi (katalog, kassa, ombor, 1C, hisobotlar — o'zgarishsiz);
  farq faqat admin panel ko'rinishida. Eski mijozlar tanimagan qiymatni oddiy `RETAIL` deb olsa bo'ladi.
  Migratsiya kerak emas (ustun avvaldan `VARCHAR(20)`).

## 2026-12-12

- **Tovar modellari va tavsiflari (Mini App + 1C).** `GET /api/v1/telegram/shop/products` (bitta tovar) javobiga **qo'shimcha**: `description`, `description_html` va `models[]` (har model: `code/name/barcode/stock/colors/image_ids/image_url/images/color_variants/description/description_html/specs`). Katalog/sevimlilar qatoriga **qo'shimcha** `has_models`, `has_description` (PDP qachon to'liq ma'lumot so'rashini biladi). 1C `PRODUCT` qabul qiladi: `description`, `description_html`, `models` (ixtiyoriy; kelmagan kalit o'zgarmaydi). Yangi ustunlar: `products.description`, `products.description_html`, `products.models` (migratsiya `fz3c4d5e6f7a`); kassa, MXManager va mavjud maydonlar o'zgarmagan. Batafsil: `docs/CUSTOMER_MOBILE_API.md`, `docs/TELEGRAM_SHOP.md`.

- **Mini App PDP: rang variantlari (rasm ↔ rang).** Katalog/sevimlilar javobida `images[]` har birida **qo'shimcha**
  `id` (rasm id; `0` — asosiy) va `colors[]` (shu rasmga bog'langan ranglar, `products.image_colors`), tovar
  qatorida esa **qo'shimcha** `color_variants[]` (`{name, hex, image_id, image_url, image_large_url, thumb_url}` —
  faqat **rasmi bor** ranglar, tovar ranglari tartibida) qo'shildi: `GET /api/v1/mobile/companies/{tid}/catalog`,
  `.../recommendations`, `.../favorites` va `GET /api/v1/telegram/shop/products`. Eski ilovalar bu maydonlarni
  o'qimaydi; mavjud maydonlar o'zgarmagan. Mini App tovar sahifasida rang chiplari shundan; batafsil:
  `docs/CUSTOMER_MOBILE_API.md` 4.1, 4.1b, `docs/TELEGRAM_SHOP.md`.

## 2026-12-11

- **Mini App: katalog kartasi va tovar sahifasida nima ko'rinishini sozlash.** Yangi admin bo'lim
  `/retail-admin/customer-bot` → «Do'kon ilovasida ko'rinish» (kompaniya uchun umumiy yoki har filial uchun
  alohida). API javoblariga **qo'shimcha** `display` maydoni qo'shildi:
  `GET /api/v1/mobile/companies/{tid}/catalog`, `.../recommendations`, `GET /api/v1/telegram/shop/products`.
  Shakli `{card: {...}, pdp: {...}}` (bayroqlar `true/false`; kalit yozilmagan — `true`). Eski ilovalar uni
  o'qimaydi va javob ular uchun avvalgidek ishlaydi; faqat Telegram mini ilova qo'llaydi. Funksional qismlar
  (nom, sevimlilar, savat, buyurtma) o'chirilmaydi; **surat va narxni ham yashirish mumkin** (`card.image`,
  `card.price`, `pdp.image`, `pdp.price`) — savat va buyurtmada narx baribir hisoblanadi. Yangi tenant jadvali
  `customer_shop_views` (migratsiya `fy2b3c4d5e6f`), 1C / kassa / MXManager / mobil ilova kontraktlari
  o'zgarmagan. Batafsil: `docs/CUSTOMER_MOBILE_API.md` 4.1f, `docs/TELEGRAM_SHOP.md`.

- **`SALE_UPDATE`: naqd yaxlitlash endi rad etilmaydi.** Kassa butun so'm oladi, 1C tortma qatorni aniq
  hisoblaydi (0,495 kg × 44 900 = 22 225,50; to'lov 22 226) — shu 0,50 farq tufayli tahrir `errors[]` ga
  tushardi. Endi `payments[]` yig'indisi `total_amount` dan **1 so'mgacha** farq qilsa qabul qilinadi:
  bitta qator (avval `DEBT`, keyin `CASH`, oxirida oxirgi) aniq summaga tuzatiladi, farq qaytim bo'lib
  yoziladi (`cash_received`, `change_amount`); 1 so'mdan katta farq avvalgidek rad etiladi. Takroriy
  tahrir — `no_change: true`. Mavjud so'rov/javob maydonlari o'zgarmagan.

- **MX Agent: ovozli xabar va provayder sozlamalari.** Tashqi API (1C, kassa, mobil) o'zgarmagan — faqat admin panel:
  - Yangi yo'l `POST /retail-admin/ai/voice/upload` (multipart `file`, `lang`, `provider_id`) — ovozni matnga aylantiradi
    va WAV faylni saqlaydi; javob `{ok, file:{id,name,kind:"AUDIO",size}, text, seconds, provider, engine}`.
  - `GET /retail-admin/ai/files/{id}` endi `kind=AUDIO` uchun `audio/wav` qaytaradi (faqat yuklagan odamga).
  - `GET /retail-admin/ai/state` da yangi maydon `tenant` (`{id, name}` — joriy kompaniya).
  - Panelda yangi provayder joriy tanlangan kompaniya `company_id` si bilan yoziladi (avval SUPERADMIN uchun eski
    kompaniya bo'lib qolishi mumkin edi); mavjud provayderlar va suhbatlar o'zgarmagan.

- **MX Agent ovozli savoli — mahalliy tanish (tinyasr).** Tashqi integratsiya (1C, kassa, mobil) o'zgarmagan;
  faqat admin panel ichidagi yo'llar, hammasi QO'SHIMCHA:
  - `POST /retail-admin/ai/voice` javobida yangi maydon `engine` (`local` — serverning o'zida, `provider` — bulut);
    `provider` matni manbani ko'rsatadi («Mahalliy · tinyasr (uz-Latn)»). Yangi xato kodi — `LOCAL` (502).
  - `POST /retail-admin/ai/voice/settings` yangi ixtiyoriy maydon `engine`: `auto` (standart — mahalliy bo'lsa shu,
    aks holda bulut) / `local` / `provider`. Eski so'rovlar (faqat `enabled`, `provider_id` bilan) avvalgidek ishlaydi.
  - Yangi yo'l `POST /retail-admin/ai/voice/local/check` — model o'rnatilgandan keyin holatni qayta tekshirish.
  - Model bo'lmagan serverda xatti-harakat 100% avvalgidek (bulutli provayder); sarf `ai_usage` da `provider_kind =
    local`, narx 0.

- **Tovar tavsiflari — MX Agent va panel formasi.** Integratsiya kontrakti o'zgarmagan (1C `PRODUCT`, kassa,
  MXManager, mobil — avvalgidek); faqat qo'shimcha:
  - MX Agent endi tavsiflarni **biladi** (1C `PRODUCT` hujjatining `specs` kaliti to'liq ro'yxat bilan —
    ro'yxat `apps/product/specs.FIELDS` dan generatsiya, yangi maydon o'zi qo'shiladi; bilim xaritasi va
    `api_map`) va **yozadi** (panel amallari katalogida tovar yaratish/tahrirlash bor).
  - Panel formalari (`POST /retail-admin/products/create`, `.../{id}/update`) ixtiyoriy `specs` maydonini
    qabul qiladi — JSON obyekt (`{"height_mm": 120, "warranty_months": 12}`); panelning `spec_*` maydonlari
    bilan birga kelsa JSON ustun. Noto'g'ri JSON — xato, hech narsa yozilmaydi. Brauzer formasiga ta'siri yo'q.

## 2026-12-10

- **Tovar tavsiflari** (`docs/1C_RETAIL_API.md` 2.4, `apps/product/specs.py`) — o'lcham, material, kafolat,
  model va hokazo 37 ta IXTIYORIY maydon. Mavjud so'rovlar va javoblar o'zgarmagan (bo'sh maydon javobga
  kirmaydi; kassa / MXManager katalogi tegmagan).
  - 1C → TezSavdo: `PRODUCT` da `specs: {...}` yoki yassi kalitlar (`height_mm`, `color`, `has_warranty`, …).
    Kalit yuborilmasa — mavjud qiymat o'zgarmaydi; yaroqsiz qiymat faqat o'sha tovar `errors[]` ga tushadi,
    tovar baribir yoziladi.
  - API: `ProductCreate` / `ProductUpdate` da ixtiyoriy `specs` obyekti; javobda faqat to'ldirilganlari.
    Yaroqsiz qiymat — `400` (o'zbekcha sabab bilan).
  - Admin: «Tovarlar» → yangi/tahrirlash → **Xususiyatlar**; tovar kartasida ko'rinadi. Excel importda
    shu sarlavhalar bilan ustunlar. Yangi migratsiya `fu8d9e0f1a2b` (faqat qo'shadi, hech narsani
    o'zgartirmaydi yoki o'chirmaydi).

## 2026-12-08

- **Sotuvni o'chirish** — stornodan alohida yangi amal (`docs/1C_RETAIL_API.md` 2.12b, 3.1.3); mavjud so'rovlar
  o'zgarmagan, bekor qilish (`SALE_CANCEL`, `POST /sales/{id}/cancel`) avvalgidek ishlaydi.
  - 1C → TezSavdo: yangi tur `SALE_DELETE` (`external_id` / `sale_id`, ixtiyoriy `branch_external_id`, `reason`,
    `removed_at`, `onec_document_id`); sinov rejimida (`dry_run`) rad etiladi. Xuddi shu ish `DELETE` usuli bilan ham:
    `DELETE /api/v1/sync/from-1c` + `entity_type: "SALE"` (avval `SALE` uchun `DELETE` 400 qaytarardi) — tana va javob
    (`sales[]`) bir xil.
  - Panel / API: `POST /api/v1/sales/{id}/delete` (tana ixtiyoriy: `reason`, `removed_at`, `onec_document_id`) — faqat
    ADMIN / SUPERADMIN, boshqa rol `403`.
  - O'chirish = storno + belgi: sotuv bazada qoladi, `status` — `CANCELLED` (**yangi holat qo'shilmagan**), tovar
    omborga qaytadi; avval bekor qilingan sotuvda ombor ikkinchi marta qaytmaydi. Qaytarish hujjati bor sotuv
    panel / API dan o'chirilmaydi (`400`).
  - **Qaytarishi bor sotuv 1C dan o'chiriladi** (`SALE_DELETE`, `DELETE` + `SALE`; avval `errors[]` ga tushardi):
    faol qaytarishlari shu amalning o'zida bekor qilinadi, javobdagi sotuvda yangi kalit `cancelled_returns[]`
    (qaytarishi bo'lmagan sotuvda bo'sh ro'yxat). Qaytarishning fiskal cheki chiqqan bo'lsa — rad, hech narsa
    o'zgarmaydi. Oddiy storno (`SALE_CANCEL`) va panel / API o'zgarmagan.
  - Sotuv javoblarida (`GET /api/v1/sales/`, `/branch-data/{kod}/sales`) uchta qo'shimcha maydon: `removed_at`,
    `removed_by`, `remove_reason` — o'chirilmagan sotuvda `null`.
  - TezSavdo → 1C: paneldan / API dan o'chirilgan sotuv `operation: "CANCEL"` (avvalgidek), keyin yangi
    `operation: "DELETE"` bo'lib boradi; `DELETE` ni bilmaydigan 1C uchun storno baribir `CANCEL` bilan yetadi.

- **To'plam sotilgan chek tahrirlanadi** (`PATCH /api/v1/sales/{id}`, 1C `SALE_UPDATE`; `docs/BUNDLES.md` 5.4a) —
  avval bunday chek rad etilardi («to'plam sotilgan chekni tahrirlab bo'lmaydi»), so'rov shakli o'zgarmagan.
  To'plam `items[]` da oddiy qator: soni (butun son), narxi, chegirmasi o'zgaradi yoki qator olib tashlanadi; shu
  chekdagi oddiy tovarlar, mijoz va to'lovlar avvalgidek tahrirlanadi. To'plamning ICHI tahrirlanmaydi — tarkib sotuv
  paytidagi suratdan; ichidagi «ayir» tovarlari shu farqqa ombordan chiqadi / qaytadi (`stock_changes[]`, harakat
  `SALE_EDIT`), pul yangi qator summasiga qayta bo'linadi. Chekda yo'q to'plam tahrir bilan qo'shilmaydi (avvalgidek
  rad). 1C ga boradigan `UPDATE` hujjatida va tahrir tarixida (`before` / `after`) to'plam qatori `is_bundle` +
  `bundle_items[]` bilan (oddiy qator o'zgarmagan). 1C hujjatidagi `bundle_items[].total_quantity` endi doim 3 xona
  kasr bilan yoziladi (`"4.000"`; avval qator miqdori qanday yozilganiga qarab `"4.0000"` ham bo'lardi — son o'sha).

## 2026-12-07

- **`POST /api/v1/mobile/app/{kalit}/join` javobida `name_problem`** (qo'shimcha maydon, eski ilova o'zgarmaydi):
  xato / bo'lmaganda `null`, aks holda kod — `empty`, `no_letter` (faqat raqam / emoji / tinish belgisi),
  `bad_chars` (raqam yoki boshqa belgi), `hello` (salomlashish), `too_long`. Mijoz baribir yaratiladi
  (eski xatti-harakat), lekin yangi ilova ismni qayta so'raydi (Telegram boti ham: chat `ASKNAME` — ism
  yaroqsiz bo'lsa hech narsa yaratilmaydi, raqam saqlanadi).

- **To'plam ichidagi tovarda `amount`** (qo'shimcha kalit, eski maydonlar o'zgarmagan; `docs/BUNDLES.md` 5.4):
  sotuv qatorining `bundle.items[]` ida (`GET /api/v1/sales/`, `/branch-data/{kod}/sales`) va 1C ga yuboriladigan
  hujjatning `bundle_items[]` ida har tovarda `amount` — shu tovarning qator summasi, CHEGIRMASIZ (oddiy qatordagi
  `amount` bilan bir xil ma'no) va `discount`; to'langani = `amount` − `discount`, yig'indisi = to'plam qatorining
  `amount` − `discount`. `bundle.items[].price` avvalgidek qoladi (`amount` bilan bir xil son, bir dona narxi emas).
  Kassa bo'linishni yubormagan sotuvda (veb-kassa, 1C importi) endi server o'zi hisoblaydi — pul kalitlari har yangi
  to'plam sotuvida bor. Qaytarishda (`bundle.items[]`, `bundle_items[]`) `amount` — SHU qaytarishda shu tovarga qaytgan
  summa (`discount` 0); avval qaytarish suratida butun sotuv qatorining `price` / `discount` i turardi.
  `SaleItemResponse.amount` tavsifi tuzatildi: qator summasi chegirmasiz (`total_amount` = Σ`amount` − `discount_amount`).

- **To'plam ichidagi tovarda `unit_price` va `total_quantity`** (qo'shimcha kalitlar, eski maydonlar o'zgarmagan;
  `docs/BUNDLES.md` 5.4) — ichidagi tovar oddiy sotuv qatoridagidek o'qilsin: `total_quantity` (shu qatordagi jami
  miqdor = `quantity` × to'plamlar soni) × `unit_price` (tovarning sotuv paytidagi O'Z narxi, bir dona) = `amount`
  (arzon / teng to'plamda; qimmat to'plamda `amount` kattaroq — farqi ustama), to'langani = `amount` − `discount`.
  Qayerda: sotuv va qaytarish qatorining `bundle.items[]` ida (`GET /api/v1/sales/`, `/returns/`,
  `/branch-data/{kod}/sales`, `/branch-data/{kod}/returns`) va 1C ga yuboriladigan hujjatning `bundle_items[]` ida
  (`total_quantity` u yerda avvaldan bor). `bundle.items[].price` O'ZGARMAGAN va bir dona narxi EMAS — `amount` bilan
  bir xil son (o'rnatilgan kassalar o'qiydigan eski nom): bir dona narxi uchun `unit_price` ni o'qing. Kassa
  so'rovidagi `bundle_items[]` da ixtiyoriy `unit_price` (yangilangan kassa yuboradi; yubormasa server sotuv
  paytidagi do'kon narxini yozadi). Shu kungacha yozilgan sotuvda `unit_price` yo'q (narx saqlanmagan).

- **1C o'qiydigan joylarda to'plam ichidagi `price` — BIR DONA narxi** (`docs/BUNDLES.md` 5.4; egasining talabi):
  - 1C ga yuboriladigan sotuv / qaytarish hujjatining `bundle_items[]` ida yangi kalit `price` (avval yo'q edi);
  - `GET /api/v1/branch-data/{kod}/sales` va `GET /api/v1/branch-data/{kod}/returns` javobida `bundle.items[].price`
    ning MA'NOSI O'ZGARDI: avval qator summasi (`amount` bilan bir xil son) edi, endi bir dona narxi. 1C `price` ni
    summa deb o'qigan bo'lsa — `amount` ga o'tsin (`amount` o'zgarmagan).
  Narx to'plam qoidasi bilan: to'plam ichidagilar yig'indisidan QIMMAT — ustama `price` ning ichida, `discount` 0;
  ARZON — `price` do'kon narxida, farq `discount` da; `total_quantity` × `price` = `amount` (bir dona narxi 2 xonagacha
  yaxlitlanadi — aniq pul `amount` da). `unit_price` — do'kondagi o'z narxi, ustamasiz. Eski sotuvlarga ham
  qo'llanadi (narx `amount` dan hisoblanadi). O'ZGARMAGAN: `GET /api/v1/sales/` va `GET /api/v1/returns/` (kassa
  o'qiydi) — u yerda `bundle.items[].price` qator summasi bo'lib qoladi; `amount` yo'q qaytarish qatori
  (2026-12-07 gacha yozilgan). OpenAPI da bu ikki yo'lning qator sxemasi nomi — `SaleItem1CResponse`,
  `ReturnItem1CResponse` (maydonlar o'sha).

- **Qaytarish qatorida `is_bundle` va `bundle`** (qo'shimcha maydon, eski so'rovlar o'zgarmaydi):
  `GET /api/v1/branch-data/{kod}/returns`, `GET /api/v1/returns/`, `GET /api/v1/returns/{id}` — HAR qatorda
  `is_bundle` (`true` — to'plam / sovg'a to'plami, `false` — oddiy tovar) va to'plam qatorida `bundle` — SOTUV paytidagi
  tarkib surati (`sale_return_items.bundle`). Sotuv qatoridagi bir xil maydonlar bilan bir ma'no
  (`SaleItemResponse`), 1C ga yuboriladigan qaytarish hujjatidagi `is_bundle` ham shu. To'plam faqat butunligicha
  qaytariladi (`quantity` — butun son). Oddiy qatorda `bundle: null`, `is_bundle: false`.

- **Kassa xatolar jurnalini serverga yuboradi** (yangi, qo'shimcha; mavjud yo'llar o'zgarmagan):
  `POST /api/v1/devices/logs` — tana `device_uuid`, `device_name`, `platform`, `os_version`, `app_version`,
  `entries[{key, at, kind, message, stack}]`; javob `{saved, keys}`. `key` bo'yicha idempotent, yozuv mazmuni uchun 4xx
  yo'q (uzun matn kesiladi, yaroqsiz yozuv tashlab ketiladi, kaliti baribir qaytadi), parol / token niqoblanadi; bitta
  qurilmadan sutkasiga 3000 tagacha, 30 kun saqlanadi. Har qanday rol (`INTEGRATOR` dan tashqari). Eski kassa bu yo'lni
  chaqirmaydi; yangi kassa eski serverdan 404 olsa qayta so'ramaydi. Admin panel: «Kassa xatolari»
  (`/retail-admin/till-logs`, faqat SUPERADMIN).

## 2026-12-05

- **Sotuv qatorida `is_bundle`** (qo'shimcha maydon, eski so'rovlar o'zgarmaydi): `GET /api/v1/branch-data/{kod}/sales`,
  `GET /api/v1/sales/`, `GET /api/v1/sales/{id}` va boshqa sotuv javoblarida HAR qatorda `is_bundle: true|false` — to'plam
  (sovg'a to'plami) qatori `bundle` ni tekshirmasdan ajraladi. 1C ga yuboriladigan hujjat (`is_bundle` faqat to'plam
  qatorida) o'zgarmagan.
- **Tuzatish: `GET /api/v1/branch-data/{kod}/sales` da `items[].returned_quantity`** endi haqiqiy (faol qaytarishlar
  bo'yicha); avval bu yo'lda doim `0` kelardi — to'liq qaytarilgan (`RETURNED`) chekda ham.

## 2026-12-04

- **Admin panelga passkey bilan kirish** (`docs/PASSKEY.md`; faqat admin panel — **kassa / 1C / mobil API
  o'zgarmagan**). Yangi sahifa `GET /retail-admin/profile` (har rolga) va JSON yo'llar `/retail-admin/passkey/…`
  (`register/options|verify`, `login/options|verify`, `{id}/rename|delete`). Admin sessiya tokeniga `iat` qo'shildi
  (faqat «yaqinda kirgan» belgisi uchun). Login sahifasida «Passkey bilan kirish» va login maydonida brauzer
  avtoto'ldirishi; parol bilan kirish o'zgarmagan.
- **MCP server — saytni superadminning o'z AI siga ulash** (`docs/MCP.md`; kassa / 1C / mobil API **o'zgarmagan**). Yangi
  manzillar: `POST /mcp` (Streamable HTTP, JSON-RPC 2.0, protokol 2025-06-18; `Authorization: Bearer mxmcp_live_…`) va
  `POST /mcp/k/<kalit>` (sarlavha yubora olmaydigan mijozlar — Claude Desktop / claude.ai custom connector); `GET` /
  `DELETE /mcp` — 405. Vositalar: `list_companies`, `describe_data`, `query`, `list_actions`, `perform_action`,
  `sql_write`, `undo_action`, `recent_actions`, API hujjatlari va loglar. Faqat markaziy superadmin (`may(user, "mcp")`);
  kalit `/retail-admin/ai/mcp` da yaratiladi. Yangi xato kodlari `MCP_*` (`API_ERRORS.md` 6). API logida `/mcp/k/…`
  manzilidagi va javob tanalaridagi `mxmcp_live_…` kalit endi `mxmcp_live_***` bo'lib yoziladi.

- **Fitnes: veb-kassa, bir martalik mijoz, xodimlar yuz terminalida** (faqat admin panel va ko'prik ichki yo'li —
  **kassa / 1C / mobil API o'zgarmagan**). Ko'prik (MXBridge) protokoli o'zgarmagan: xodim terminalda
  `mx{3000000000 + user_id}` raqami bilan, `GET /fitness/bridge/photos/{son}` shu oraliqda xodim rasmini beradi
  (`docs/FITNESS_FACE_TERMINAL.md` 4.11). Fitnes POS API (`/retail-admin/fitness/pos/api/*`): `checkout` JSON ham
  qabul qiladi, yangi `pay_debt` / `pay_bonus` / `cash_given` / `client_ref` / `debt_due_date`; yangi `boot`,
  `shift/open`, `sales`, `sales/{id}`. «Foydalanuvchilar» bo'limi endi «Xodimlar» deb ataladi (manzil o'sha —
  `/retail-admin/users`).

- **1C tugmasi va partiya (FIFO) tuzatishlari** (API shakli o'zgarmagan): mavjud FITNES kompaniyalarida 1C bir marta
  o'chirildi (ular 1C ga ulanmagan) — ularga `POST /sync/from-1c` endi `403 ONEC_DISABLED`, sotuvlari 1C navbatiga
  yozilmaydi; boshqa kompaniyalarda hech narsa o'zgarmagan. Kompaniya formasida 1C tugmasi bo'lmasa holat o'zgarmaydi.
  Partiya hisobi (faqat 1C o'chiq kompaniya): tannarx har chek qatoriga alohida, qaytarish sotuvda olingan partiyaga,
  ko'chirish tannarx va muddatni saqlaydi, partiyalar yig'indisi = max(qoldiq, 0).
- **To'plam (sovg'a to'plami)** — `docs/BUNDLES.md`. Hammasi qo'shimcha; to'plam ishlatmaydigan kompaniyada kassa / 1C /
  mobil API javoblari va 1C payload'i o'zgarmagan.
  - 1C → `POST /sync/from-1c`: `PRODUCT` da ixtiyoriy `bundle` (`items[]`: `product_external_id`, `quantity`, `mode`
    SUBTRACT / ADD; `quantity`; `warehouse_external_id`); yangi tur `BUNDLE_BREAK` (`document_id`, `product_external_id`,
    `quantity`, `warehouse_external_id`, `quantity_after`) — sinov rejimida ham ishlaydi. Yangi xato kodlari `BUNDLE_*`,
    `NOT_A_BUNDLE` (`API_ERRORS.md`).
  - Kassa: `GET /sync/catalog?bundles=1` — to'plamlar faqat shu parametr bilan (va MXManager'ga) boradi; tovar qatorida
    `is_bundle`, `bundle.items[]`; `stocks[].quantity` endi «qoldiq − to'plamlardagi band», yangi `stocks[].reserved`.
    Sotuv qatorida ixtiyoriy `bundle_items` (fiskal bo'linish), sotuv / qaytarish javobida qatorning `bundle` surati;
    `GET /fiscal/pending-returns` qatorida `bundle`. To'plam faqat butunligicha qaytariladi (`400 BUNDLE_RETURN_WHOLE`),
    to'plamli chek tahrirlanmaydi.
  - TezSavdo → 1C: sotuv va qaytarish hujjatining to'plam qatorida `is_bundle: true` va `bundle_items[]`.
  - `GET /products…` javoblarida `is_bundle` (va to'plamda `bundle`). `GET /warehouses/stocks` — avvalgidek to'liq qoldiq.

- **Fitnes: chegirma tasdiqlash olib tashlandi** (`docs/FITNESS.md` 8; faqat admin panel — **kassa / 1C / mobil API
  o'zgarmagan**): chegirmali abonement istalgan rolda darhol sotiladi, sabab ixtiyoriy. `GET /retail-admin/fitness/approvals`
  → 307 `/retail-admin/fitness/requests` (a'zo ilovasidan tarif so'rovlari); `POST /retail-admin/fitness/approvals/{id}/decide`
  olib tashlandi. Migratsiya `fj7e8f9a0b1c` kutib qolgan eski so'rovlarni yopadi va abonementlarni ochadi; mobil
  ilovada abonement holati «tasdiq kutadi» sababli `pending` bo'lib qolmaydi.
- **Fitnes: tekshiruv tuzatishlari** (faqat admin panel — **kassa / 1C / mobil API o'zgarmagan**): abonement sotuvida
  manfiy chegirma / 100% dan katta foiz / manfiy to'lov rad etiladi (`DISCOUNT_INVALID`, `PAYMENT_INVALID`); «Sotuv
  (POS)» da ADMIN / SUPERADMIN chegirma chegarasidan ozod (avval hech kim oshira olmasdi); a'zoni o'chirishda abonement
  holati qayta hisoblanadi, muzlatilgan abonement ham to'sadi; admin panel xabarlari (`?msg=` / `?err=`) har doim
  to'g'ri kodlanadi.

## 2026-12-03

- **Fitnes: panel tuzatishlari** (faqat admin panel; **kassa/1C/mobil API o'zgarmagan**): a'zoni o'chirish
  (`POST /retail-admin/fitness/members/{id}/delete`, faqat ADMIN/SUPERADMIN, soft-delete, ochiq abonement /
  qarz bo'lsa rad), trenerni tahrirlash va ishdan bo'shatish UI'si, «Abonement sotish» da chegirma %
  → summa avtomatik, vaqt tanlash chiplari. **`_redirect` xabarni URL-kodlaydi** — apostrof bilan
  (`A'zo o'chirildi`) avval 500 bo'lardi.

- **Fitnes — qarzni to'lash va ilovadan so'rovlar** (`docs/FITNESS.md` 7–8): `customer_transactions` ga ixtiyoriy
  `cash_shift_id` ustuni qo'shildi (standart NULL — kassa / 1C / mobil API javoblari va 1C payload'i o'zgarmagan).
  Admin: `POST /retail-admin/fitness/members/{id}/pay-debt`, `POST /retail-admin/fitness/requests/{id}/decline`;
  «Tasdiqlar» sahifasi a'zo ilovasidagi `POST /mobile/fitness/tariff-request` so'rovlarini ko'rsatadi.
- **Yuz terminali — terminaldagi odamlar** (`docs/FITNESS_FACE_TERMINAL.md` B24c): ko'prikka yangi buyruqlar
  `TERMINAL_ROSTER` (javob `people: [{employee_no, name, begin, end, faces, fingerprints, cards, has_face, ours}]`)
  va `TERMINAL_FACE` (`payload.employee_no`, javob `face` — base64 JPEG); panel ichida `TERMINAL_PEOPLE`. Sayt:
  `GET /retail-admin/fitness/terminals/people`, `GET …/people/compare/{request_id}`, `POST …/people/requeue`,
  `GET …/commands/{request_id}/face` (bir martalik); `GET …/commands/{id}` endi ro'yxat o'rniga `count`, rasm
  o'rniga `has_face` qaytaradi. Eski ko'prik yangi buyruqlarni bilmaydi — «noma'lum buyruq» bilan javob beradi.
- **Yuz terminali — hodisa suratlari** (`docs/FITNESS_FACE_TERMINAL.md` B24b): `POST /api/v1/fitness/bridge/events`
  javobida ixtiyoriy `pictures: [{terminal, serial_no}]` — server shu hodisalarning suratini so'raydi (sozlama
  `event_photo_mode`, standart — notanish va rad etilgan). Yangi `POST /api/v1/fitness/bridge/events/photo?terminal=…&serial_no=…`
  (tana — `image/jpeg`, ≤ 1 MB): javob doim 200 (`{"ok": true}` yoki `{"ok": false, "skipped": "not_wanted|unknown_event|unknown_terminal|invalid|too_large|disabled"}`),
  ombor vaqtincha ishlamasa 503 `PHOTO_UNAVAILABLE`. Eski ko'prik `pictures` ni e'tiborsiz qoldiradi — o'zgarish yo'q.
- **Yuz terminali — «Kirish va chiqish» (bitta terminal)**: terminal yo'nalishi endi `IN | OUT | BOTH`
  (`/api/v1/fitness/bridge/hello` va WebSocket `hello` dagi `terminals[].direction`, `CONFIGURE_TERMINAL`
  buyrug'ining `payload.direction`, hodisadagi `direction`). `BOTH` terminal hodisasida kirdimi-chiqdimi server
  hal qiladi (`docs/FITNESS_FACE_TERMINAL.md` B24a); jurnalga aniqlangan `IN`/`OUT` yoziladi (notanish yuz — `BOTH`).
  `POST /terminals/report` dagi ixtiyoriy `direction` faqat yangi terminal qatoriga o'tadi. Eski ko'prik ishlashda
  davom etadi (saytda `BOTH` bo'lsa «IN» hodisasi ham `BOTH` deb olinadi); `IN`/`OUT` o'zgarmagan.
- **Yuz terminali — sayt boshqaruvi**: `POST /retail-admin/fitness/terminals/{serial}/control/OPEN_DOOR` endi
  `{"reason": "…"}` talab qiladi (kamida 3 belgi; yo'q bo'lsa 400 `REASON_REQUIRED`), sabab buyruq yozuvida va
  jurnalda qoladi. Tarix natijasida karta raqami (`card_no`) endi yo'q; hodisa natijasi `PASS | DENIED | DOOR |
  UNKNOWN` (eshik holati — qulf ochildi / yopildi — alohida, «notanish yuz» emas). Ko'prikka API o'zgarmagan.

## 2026-12-02 (tuzatish)

- **Yuz terminali ko'prigi — tekshiruvdan keyingi tuzatishlar** (`docs/FITNESS_FACE_TERMINAL.md` 10a). Faqat
  `/api/v1/fitness/bridge/*` (MXBridge); kassa / 1C / mobil kontraktlari o'zgarmagan.
  - `mxfb_live_…` kalit bilan so'rov **kalit egasi kompaniyasiga** boradi (`X-Tenant-Id` e'tiborsiz).
  - Bog'lash javobida (`/retail-admin/…/pending/{id}/link`) kalit **yo'q**; ko'prik kalitni `POST /enroll/status`
    da o'z siri bilan oladi (`{"linked": true, "work_key": …}`; har so'rovda yangi, eskisi bekor; sir kalit birinchi
    ishlatilganda o'chadi).
  - `POST /enroll`: kutayotgan raqam boshqa sir bilan — 409 `BRIDGE_UID_TAKEN`; cheklov — 429 `BRIDGE_ENROLL_LIMIT`;
    `serials` endi `{serial, host, model, firmware}` ham bo'lishi mumkin (satr ham qabul qilinadi).
  - `GET /jobs` → `{"jobs": [...], "commands": [...]}` (buyruqlar alohida); ish qatorida `tries`.
  - `POST /jobs/ack`: natijada `retry: true` — vaqtinchalik xato, ish kutishda qoladi va qayta yuboriladi.
  - `POST /status` endi buyruq qaytarmaydi (`{"ok": true}`).
  - WebSocket: buyruqlar alohida xabar (`{"type": "<BUYRUQ>", "request_id", "payload"}`), ko'prik `ack` yuboradi;
    ishlar har soniyada tekshiriladi.
  - Hodisa vaqti mintaqasi bilan kelsa server mintaqasiga o'giriladi.
  - Kompaniya vaqtincha faol bo'lmasa — 403 `BRIDGE_TENANT_INACTIVE` (401 emas — ko'prik kalitini o'chirmaydi).
  - `GET /photos/{id}`: ombor javob bermasa — 503 `PHOTO_UNAVAILABLE` (ko'prik qayta urinadi).
  - Yangi qatorning `rev` i vaqtdan olinadi (daqiqalar) — o'chirib qayta yaratilgan qator «eski» bo'lib qolmaydi.
  - WebSocket: bitta ko'prikka bitta ulanish — yangisi ochilsa eskisi 4409 bilan yopiladi.

## 2026-12-02

- **Fitnes: yuz terminali (Face ID) — yangi API** (`docs/FITNESS_FACE_TERMINAL.md`). **STANDART O'CHIQ**:
  kompaniya `fitness_settings.values.face_enabled` ni yoqmaguncha hech qanday manzil javob bermaydi (404)
  va mavjud kassa/1C/mobil kontraktlariga tegilmagan. Yangi manzillar `/api/v1/fitness/bridge/*`:
  `POST /enroll` (ko'prik ro'yxatga olinadi — `PENDING`), `POST /hello`, `GET /jobs`, `POST /ack`,
  `POST /events` (mazmuni uchun **hech qachon 4xx emas** — ko'prik abadiy qayta yubormasin), `POST /terminals/report`,
  `GET /photos/{id}`, `POST /captures`, `POST /heartbeat`, `POST /status`, `GET /terminals`;
  WebSocket `WSS /api/v1/fitness/bridge/ws` (`hello` → `jobs` → jonli). Kalit — `mxfb_live_…`, **tor ruxsat**
  (`get_current_user` qabul qilmaydi). Terminal paroli **serverda saqlanmaydi**. Batafsil: `docs/FITNESS_FACE_TERMINAL.md` 6-bo'lim.

## 2026-12-06

- **Admin panel: kompaniya menyusi yangilandi** (faqat panel; **API/kassa/1C o'zgarmagan**). Yuqoridagi tanlov
  endi katta tugma + qidiruv, tur filtri (Magazin/Oshxona/Fitnes) va klaviatura bilan menyu (↑↓, Enter, Esc,
  Ctrl+K); ko'p kompaniya bo'lsa qidiruv serverda (`GET /retail-admin/companies/menu.json`).
  **Almashish yo'li o'zgarmagan** — `POST /retail-admin/tenants/{id}/switch`; eski `<select>` formasi
  zaxira sifatida qoldi (JS ishlamasa ham ishlaydi).
- **Tuzatildi:** SUPERADMIN almashishi ishlamayotgan edi — admin loginida tenant bazasidagi SUPERADMIN uchun ham
  JWT ga `tid` qo'yilardi va `retail_admin_tenant` cookie e'tiborsiz qolardi. Endi SUPERADMIN tokeni `sa` bilan,
  `tid` SIZ chiqadi; `resolve_request_tenant` SUPERADMIN uchun tanlangan kompaniyani cookie'dan oladi
  (oddiy foydalanuvchi va API kalitlari — o'zgarmagan, `tests/test_tenant_resolution.py` qo'riqlaydi).

## 2026-12-05

- **Fitnes: xavfsizlik va biznes-qoidalar tuzatildi** (faqat panel/ichki; **API shakli o'zgarmagan**):
  (1) override PIN endi **kodda emas** — `fitness_settings.override_pin_hash` (`pbkdf2_sha256`), PIN o'rnatilmagan
  bo'lsa override **butunlay yopiq**, 5 xato urinishdan keyin 15 daqiqa qulf, PIN faqat ADMIN/SUPERADMIN o'rnatadi;
  (2) abonement to'lovi (0 so'm bo'lsa ham) endi `create_sale_idempotent` orqali — qolgan qism `DEBT` qatori bo'lib
  mijoz balansiga tushadi (avval qarz umuman yozilmasdi); (3) chegirma rad etilganda mijoz balansiga tegilmaydi
  (avval qarz ikkinchi marta ayirilardi); (4) o'z tasdiq so'rovini o'zi tasdiqlash **taqiqlanadi** (har qanday rol);
  (5) tugagan muzlatish avtomatik ochiladi, kelajak sanaga muzlatish bugun bloklamaydi; (6) to'lov qaytarishda qarz
  to'g'ri qaytadi; (7) bekor qilingan abonement holati ustun.

## 2026-12-04

- **Fitnes mijoz kabineti (portal) — yangi endpointlar** (`/api/v1/mobile/fitness/*`, qo'shimcha; mavjud mobil
  autentifikatsiya ustida): `GET home`, `subscription`, `payments`, `visits`, `freezes`, `tariffs`, `schedule`,
  `trainers`; `POST tariff-request` (tarifga so'rov — abonement YARATILMAYDI, takroriy so'rov 409
  `already_requested`); `PATCH profile` (faqat ism va telefon). **Xavfsizlik:** `memberId` faqat sessiyadan —
  hech bir endpoint `member_id` qabul qilmaydi; boshqa a'zo ko'rilmaydi. Kompaniya fitnes bo'lmasa 404
  `FITNESS_UNAVAILABLE`; hisob bog'lanmagan bo'lsa 403 `NOT_LINKED`. Mavjud mobil yo'llar o'zgarmagan.
- **Admin panel** (API emas): «Sotuv (POS)» (`/retail-admin/fitness/pos`) — mahsulot sotuvi, savat, atomar
  qoldiq, smenaga bog'lash, dirектор bekor qilishi; «Mening mijozlarim» (`/retail-admin/fitness/my-clients`) —
  trener o'z mijozlari.

## 2026-12-03

- **Fitnes: terminal boshqaruvi** (faqat panel; **kassa/1C/mobil API o'zgarmagan**). Yangi yo'l `POST /retail-admin/fitness/terminals/{serial}/control/{kind}` — `OPEN_DOOR`, `TERMINAL_STATUS`, `TERMINAL_HISTORY`, `TERMINAL_STRANGERS`, `TERMINAL_SCHEDULE`, `SET_SCHEDULE`, `TERMINAL_REBOOT`, `TERMINAL_CAPS`. Buyruq `fitness_commands` ga tushadi, natija `GET /commands/{request_id}` da. Yangi sahifa `/retail-admin/fitness/terminals/access` — kirish/chiqish, rad etilgan, notanishlar. Parol bu yo'llar orqali o'tmaydi (faqat ko'prikda, shifrlangan). Haqiqiy DS-K1T343EFWX V4.48.0 da sinalgan: eshik ochish `PUT` + XML (JSON rad etiladi).
- **Fitnes zalda standart yopiq admin panel bo'limlari** (faqat admin panel; **API/kassa/1C/mobil o'zgarmagan**):
  `apps/company/business.py` dagi `FITNESS_HIDDEN` — aksiyalar, bannerlar, keshbek, mobil buyurtmalar,
  fotohisobotlar, savatdan o'chirilganlar, sotuv nuqtalari, valyuta kurslari, mijoz to'lovlari, qarz muddatlari,
  qoldiq analizi. `access_of` ularni joriy kompaniya turiga qarab olib tashlaydi — navbatda ko'rinmaydi va manzil
  bo'yicha «ochilmagan» xabari bilan qaytariladi. **Magazin va oshxonada ro'yxat bo'sh — xatti-harakat 100%
  avvalgidek.**
- **Qo'lda ochish va yopish saqlanadi** (`users.admin_sections`): `set` qiymati `on` — kompaniya turi yopgan
  bo'limni **shu foydalanuvchi** uchun qaytaradi (rol bermagan bo'limni `on` ham ochmaydi); `off` (yopiq) va
  `ro` (faqat ko'rish) avvalgidek. Foydalanuvchi sahifasidagi ruxsat jadvalida tur yopgan bo'limlar
  «tur bo'yicha yopiq» belgisi bilan ko'rinadi va «Ochiq» tanlovi bor.

## 2026-12-02

- **Mijoz turi (INDIVIDUAL / CORPORATE)** — admin panelda endi **SUPERADMIN, ADMIN, MANAGER va SUPERVISOR**
  o'zgartiradi (avval faqat SUPERADMIN). Yangi yo'l: `POST /retail-admin/customers/{id}/kind`
  (`kind=INDIVIDUAL|CORPORATE`, `next` — faqat `/customers…`). Tur **global** (`customer_accounts.kind`):
  bog'langan hamma kompaniyaning kassasi va mijoz ilovasi ko'radi — `mobile_service.set_account_kind`
  o'zgartiradi, `touch_account_customers` deltaga chiqaradi. Global hisobning **roli/holati/jinsi/tug'ilgan
  sanasi** baribir faqat SUPERADMIN (`/customer-accounts/{id}/update` — o'zgarmagan).
  **Kassa/1C/mobil API kontraktlari o'zgarmagan** — faqat admin panel huquqi kengaydi
  (`docs/API_CHANGELOG.md`, o'zgarish panel ichida). Menejerga `customers` bo'limida yozish huquqi berildi
  (kartochkadagi amallar ishlashi uchun). Telefonsiz mijozni korporativ qilib bo'lmaydi (global hisob
  telefon bilan bog'lanadi) — panel sababni ko'rsatadi. Amal `sync_logs` ga `CUSTOMER_KIND` bo'lib yoziladi.

## 2026-12-01

- **Uchinchi faoliyat turi — `FITNESS`** (fitnes zal): `companies.business_type` va `tenants.business_type`
  qiymatlari `RETAIL` / `KITCHEN` / `FITNESS`. Qo'shimcha — mavjud kompaniyalar `RETAIL` bo'lib qoladi,
  `normalize()` noma'lum qiymatni `RETAIL` deb oladi (`apps/company/business.py`).
- **`GET /api/v1/mobile/app/{code}`** javobida `business_type` endi `FITNESS` ham bo'lishi mumkin (maydon
  o'zgarmagan, faqat yangi qiymat). Kassa/mobil ilova noma'lum turni `RETAIL` kabi qabul qilishi kerak.
- **Admin panel** (API emas): `/retail-admin/fitness/*` — 11 sahifa (check-in, a'zolar, tariflar, kassa/smena,
  tasdiqlar, jadval, trenerlar, xarajatlar, hisobotlar, sozlamalar). Sahifalar **faqat FITNES kompaniyasida**
  ochiladi — boshqa turda 404; navbatda guruh ham ko'rinmaydi. Magazin va oshxona sahifalari/yorliqlari
  o'zgarmagan.
- **Sxema** (migratsiya `ff3a4b5c6d7e`): 15 `fitness_*` jadval (har tenant bazasida, bo'sh turadi) +
  `sales.fitness_shift_id`, `payments.cash_shift_id` (INTEGER, standart NULL — mavjud sotuvlarga ta'sir yo'q).
- Hujjat: `docs/FITNESS.md`.

## 2026-11-30

- **Filial sozlamasi `allow_negative_products`** (yangi kalit, qo'shimcha; `docs/BRANCH_SETTINGS.md`):
  `GET/PUT /api/v1/branch-settings/allow_negative_products` — `{"enabled": bool}`. Do'kon 1C ning tovar
  darajasidagi qoldiqsiz sotish ruxsatini (`allow_negative`) o'zi yopadi: `false` — ruxsat berilgan tovar ham
  qat'iy nazoratda (qoldiqsiz sotilmaydi, miqdor qoldiqdan oshmaydi). Standart **yoqilgan**; noto'g'ri qiymat — 400.
  Menejer / admin / CEO yoki asosiy kassir yuklaydi. Eski kassa bu kalitni so'ramaydi (404 → o'z sozlamasida
  qoladi); `/sync/catalog` va boshqa yo'llar o'zgarmagan.

## 2026-11-29

- **Tovar darajasida qoldiqsiz sotishga ruxsat** (qo'shimcha, ixtiyoriy): `PRODUCT` paketida yangi kalit
  `allow_negative` (bool) — `true` bo'lsa kassada «Qoldiqsiz sotish (minusga)» sozlamasi **o'chirilgan** bo'lsa ham
  shu tovar sotiladi (qoldiq 0 bo'lsa ham, miqdor qoldiq bilan cheklanmaydi). Kalit yo'q — mavjud tovarda
  o'zgarmaydi, yangi tovarrda `false`. Standart `false` — kassaning xatti-harakati o'zgarmaydi; `docs/1C_RETAIL_API.md`.
- **`GET /api/v1/sync/catalog`** tovar qatorida yangi maydon `allow_negative` (bool, standart `false`) — shu bayroq.
  Eski kassa uni o'qimaydi va avvalgidek ishlaydi (maydon faqat qo'shilgan). `GET /api/v1/products/`,
  `GET /api/v1/products/{id}`, `POST/PUT/PATCH` va admin panel Excel eksporti ham shu maydonni beradi/oladi.
- **Admin panel** (API emas): tovar kartasida va ro'yxat dialoglarida «Qoldiqsiz sotish» belgisi; ro'yxat qatorida
  «minusga» nishoni; Excel eksportida ustun. Forma maydonni bilmasa (`allow_negative_present` yuborilmasa) bayroq
  o'chirilmaydi — eski/to'liq bo'lmagan forma uni yo'qotmaydi.

## 2026-11-27

- **`POST /api/v1/products/package-codes`** (kassa kontrakti — so'rov / javob shakli o'zgarmagan): `overwrite=false` da bor
  kod avvalgidek saqlanadi, BITTA istisno bilan — maydonda o'ram kodi emas, shtrix-kod tursa (tovarning o'z shtrix-kodi
  yoki 12+ raqamli son), kassa topgan haqiqiy kod uni almashtiradi. Kassa yuborgan qiymatning o'zi shtrix-kod bo'lsa —
  yozilmaydi (`skipped`).
- **Fiskal chek natijasi matni** (`PUT /fiscal/sales/{external_id}` → `response`, shakl o'zgarmagan): yangi kassa
  markirovka kodi «sotilgan» donani chekdan chiqarib imzolatsa, `status = SUCCESS`, `response` — «OK; markirovka kodi
  sotilgan (muomaladan chiqarilgan) satrlar fiskal chekka kirmadi: …» (IKPU'siz satrlar matni avvalgidek, ikkalasi
  bo'lsa «; » bilan ketma-ket). Qaytarishda shunday dona bo'lsa — `NOT_REQUIRED`, «Fiskal chek shart emas: tovar
  sotuvning fiskal chekiga kirmagan…».
- **`POST /api/v1/fiscal/events`** (shakl o'zgarmagan): yangi kassa ikki xil qo'shimcha yozuv yuboradi — (1) fiskal chekdan
  chiqarilgan har dona: `outcome = NOT_SENT`, `status = DONE`, `error` — «Markirovka kodi sotilgan — dona fiskal chekdan
  chiqarildi: KOD», `request` — `{"sold": {"marking", "name", "classCode", "barcode"}}`; (2) modulning onlayn tekshiruvi
  kodni «sotilgan» degan holat: `method = onlineLabelValidation`, `outcome = REFUSED`, `request` da `marking`. Ikkalasi
  ham sabab turi `SOLD` bo'lib yoziladi; admin panelda «Fiskal cheklar → Sotilgan kodlar» shulardan o'qiydi.
- **Admin panel** (API emas): «Fiskal cheklar → Tovar kodlari» (`/retail-admin/fiscal/codes`) — noto'g'ri IKPU / o'ram
  kodli tovarlar; «E-POS muammolari»da yangi sabab turlari (chek summalari, naqd taqiqi, kod sotilgan, markirovka
  kiritilmagan, IKPU noto'g'ri, chek vaqti) va kassir E-POS ni o'zi o'chirgan sotuvlar muammo sifatida sanalmaydi.
  «Tovar kodlari» butun katalogni ham tekshiradi (Tasnif ma'lumotnomasida yo'q kod, shtrix-kod Tasnifda boshqa kodga
  biriktirilgan, tortma tovarning kodi donali, o'xshash nomli / kategoriyasidagi tovarlardan farq qiladigan kod).

## 2026-11-25

- **Filial sozlamasi `fiscal_rules`** (yangi kalit, qo'shimcha; `docs/BRANCH_SETTINGS.md`): `GET/PUT
  /api/v1/branch-settings/fiscal_rules` — kassaning ikki E-POS qoidasi filialdagi hamma kassaga: `{"wait": bool,
  "wait_seconds": 30|60|120|300|0, "auto_resend": bool}` (fiskal modul javobini kutish; rad etilgan chekni tovar
  tuzatilgach o'zi qayta yuborish). Ikkalasi standart holatda o'chiq; qiymat tekshiriladi (noto'g'risi — 400). Mavjud
  kalitlar va fiskal yo'llar o'zgarmagan; eski kassa bu kalitni so'ramaydi, yangi kassa eski serverdan 404 olsa o'z
  sozlamasida qoladi.
- **Kassa E-POS muammolarini serverga yuboradi** (yangi, qo'shimcha): `POST /api/v1/fiscal/events` — kassa fiskal
  jurnalining muammoli yozuvlari (`events`: modul javob bermadi `UNREACHABLE`, rad etdi `REFUSED`, kassa yubormadi
  `NOT_SENT`) va modul bilan aloqa holati (`link`: `ok` / `down`, qachondan beri, nechta chek kutmoqda). `key` bo'yicha
  idempotent; javob — `{saved, keys}`. Sotuvga, chek holatiga va urinishlar soniga ta'sir qilmaydi; hali `PENDING` turgan
  chekning `response` matni sabab bilan to'ldiriladi. Mavjud `PUT /fiscal/sales/{external_id}` va boshqa fiskal yo'llar
  o'zgarmagan; eski kassa bu yo'lni chaqirmaydi — u uchun hech narsa o'zgarmaydi. Admin panel: «Fiskal cheklar → E-POS
  muammolari», SUPERADMIN uchun «Hamma kassalar».

## 2026-11-23

- **Oshxona v2 hisobotlarida storno** (`KITCHEN_V2.md` §6.9): `GET /kitchen/v2/reports/summary` va
  `/reports/top-products` storno qilingan sotuvni (`Sale.status = CANCELLED`) va bekor qilingan qaytarishni olmaydi —
  retail hisobotlaridagi qoida. Oldin storno qilingan oshxona sotuvi hisobotda sotilgan bo'lib qolardi, summary esa bekor
  qilingan qaytarishni `returns_total`, `refund_total`, `debt_reduced_by_returns` va komissiyada hisoblardi. Javob shakli
  o'zgarmagan; storno bo'lmagan davrda raqamlar avvalgidek.

## 2026-11-22

- **Oshxona v2 (MX Food) — qo'shimcha o'qishlar** (`KITCHEN_V2.md` §6.8, hammasi qo'shimcha, migratsiyasiz):
  `KITCHEN_TICKET` hujjati ildizida `note`; `GET /kitchen/v2/days` (kunlar tarixi), `GET /kitchen/v2/company-profile`
  (`id`, `name`, `logo_url`), `GET /kitchen/v2/reports/top-products`. Hisobot boti kaliti endi `company-profile` va
  `reports/top-products` ni ham o'qiydi. `GET /context` → `capabilities` ga `kitchen_ticket_order_note`, `day_history`,
  `company_profile`, `kitchen_top_products`.
- **Narx boshqa valyutada (`PRICE` → `currency`).** 1C narxni dollar, yevro … da yuborishi mumkin: `{"price": 10,
  "currency": "USD"}` — narx amaldagi kurs bilan so'mga o'giriladi (`MULTI_CURRENCY.md` 11). Kurs yuklanmagan valyuta —
  element xatosi `CURRENCY_RATE_MISSING`, narx yozilmaydi. So'mda yuborilgan narx (kalitsiz, `UZS`, `сум`, `860`) aynan
  avvalgidek. Narx javoblarida (`/sync/catalog` → `prices[]`, `/products`, `/products/prices`, `/branch-data/{kod}/prices`)
  `price` va `currency` avvalgidek — so'mda / `UZS`; yangi ixtiyoriy maydonlar `price_cur`, `price_currency`,
  `currency_rate` (so'mdagi narxda `null`). Kurs o'zgarsa so'mdagi narx o'zi qayta hisoblanadi va tovar deltaga tushadi.
  `POST /products/prices` ham shu qoida bilan (400 `CURRENCY_RATE_MISSING` / `CURRENCY_INVALID`). Oldin `currency`
  qiymati e'tiborga olinmas edi — `"USD"` yuborilgan narx so'm deb yozilardi.
- **Sotish huquqi (`can_sell`, standart — yoqiq).** Kassir / sotuvchining sotish huquqini o'chirish mumkin (admin panel
  yoki `PATCH /user-manager/{id}` `{"can_sell": false}`): kassada «Sotish» yopiq, mijozlarni biriktirish qoladi.
  Profil va `/user-manager` javoblarida yangi maydon `can_sell` (eski javoblarda yo'q — `true` deb oling). Onlayn sotuv
  yo'llari — 403 `SALE_NOT_ALLOWED`; kassa offline navbati (`/sync/pos`) o'zgarmagan (rad etmaydi). Jonli kanalda yangi
  hodisa `{"type": "user", "user_id"}`. Batafsil — `MAIN_CASHIER.md`.

## 2026-11-21

- **Oshxona v2 aniqlashtirishlari (MX Food tekshiruvi):** (1) tarkibli taomning porsiyasi faqat tarkiblardan kamayadi —
  asosiy taom ledgerga tushmaydi va FINITE bo'la olmaydi (yangi kod `COMPOSITE_MAIN_FINITE`); (2) buyurtma qatorida birlik
  snapshot'i — qator javobida `unit`, chek / prebill shu birlikni chiqaradi (eski qatorda `unit: null` — katalogdagi joriy
  birlik).
- **MX Food (oshxona v2, `/api/v1/kitchen/v2`) — 9 ta o'zgarish so'rovi, hammasi qo'shimcha** (`KITCHEN_V2.md` §6,
  javob — `Specification/BACKEND_CHANGE_REQUESTS-Response-2026-11-21.md`). Yangi maydon yuborilmasa va yangi sozlama
  yoqilmasa hech narsa o'zgarmagan; imkoniyatlar `GET /context` → `capabilities`.
  - Chek: `SettleIn.print_receipt` (standart `true`); yopilgan sotuvga chek — `POST /sales/{sale_id}/receipt-jobs`;
    PREBILL / SALE_RECEIPT hujjatida `unit`, `service_rate`, `service_rate_percent`, `service_mode`, `self_service`,
    `cashier_name`.
  - Ticket: sozlama `tickets.station_required` (400 `STATION_REQUIRED`), `tickets.merge_open_tickets` (+ `new_course`),
    bo'limsiz taom uchun `PUT /print/routing/KITCHEN_TICKET`.
  - Kun: `POST /days/{id}/reopen` (faqat bugungi sana); `day_out` da `reopen_count`.
  - Tarkibli taomlar: `GET/PUT /catalog/products/{id}/composition`, `POST /menu/quote`, `POST /orders/{id}/quote-items`;
    qatorda `selections`, `configuration_version`, `expected_unit_price`; `GET /menu?include_composite=true` (standart
    holatda tarkibli taom berilmaydi), menyu qatorida `price_kind`, `composite`; hisobotda `composites`.
  - O'ziga xizmat: `POST /orders` `service_mode: "SELF_SERVICE"`, sozlama `self_service`; buyurtmada `service_mode`;
    hisobotda `service_modes`.
  - Hisobot boti kaliti: `POST/GET /bot-delegation`, `DELETE /bot-delegation/{token_id}` (`mxb_live_…`, faqat o'qish).
  - Yangi xato kodlari — `API_ERRORS.md` 5.
- **Desktop yangilanishi:** `GET /api/v1/app/version` javobiga ixtiyoriy `release_id`, `sha256`, `size_bytes`,
  `release_url`; `GET /api/v1/app/download?release_id=` — aynan shu reliz (olib qo'yilgan — 404). Avvalgi maydonlar va
  kassa manzili o'zgarmagan.

- **Do'konda tasdiqlash — har ulanishda.** Kompaniya «Do'konda tasdiqlash» ni yoqqan bo'lsa endi har bir yangi ulanish
  tasdiqlanadi: yangi odam ham, raqami mijozlar ro'yxatida bor / hisobi bog'langan mijoz ham, botdan chiqib (admin uzib)
  qayta ulanayotgan ham. Filial qoidasi filialsiz kelganlarga (oddiy bot havolasi, ilovada `branch_id` yo'q) ham tegadi.
  Faol ulanishlar (faol bot chati, ilovada allaqachon ulangan hisob) qayta so'ralmaydi. Javob shakli o'zgarmagan:
  alohida ilova `POST /mobile/app/{kalit}/join` va do'kon ilovasi `POST /telegram/shop/{bot}/session` — avvalgi
  `403 CONFIRM_REQUIRED` (endi ro'yxatdagi mijozga ham). Kassa `POST /customers/attach-by-qr` o'zgarmagan — ro'yxatdagi
  mijozni tasdiqlaganda `X-Attach-Result: LINKED` / `EXISTING`. `TELEGRAM_SHOP.md` 2a, `CUSTOMER_APP.md` 2.2a.
- **Valyutada savdo (ixtiyoriy, standart — o'chiq).** Filialda yoqilsa va kurs yuklangan bo'lsa kassa savatni dollar,
  yevro va boshqa valyutada hisoblaydi, to'lovni har xil valyutada qabul qiladi, qaytimni istalgan valyutada beradi;
  valyutada qarzga sotilsa qarz shu valyutada yuradi. Yoqilmagan filialda **hech narsa o'zgarmagan**. To'liq tavsif —
  `MULTI_CURRENCY.md`.
  - **1C → TezSavdo:** yangi tur `CURRENCY_RATE` (`POST /sync/from-1c`): `currency`, `rate` (1 birlik valyuta necha so'm),
    ixtiyoriy `multiplier`, `date`, `branch_external_id`, `name`, `external_id`. `CASHBOX` ga ixtiyoriy `currency`.
  - **Kassa:** `GET /sync/catalog` → `settings.currency_sale` (`enabled`, `base`, `rates[]`). Sotuvda ixtiyoriy
    `currency`, `currency_rate`, `total_amount_cur`, `change[]`; `items[].price_cur`, `amount_cur`;
    `payments[].currency`, `currency_rate`, `amount_cur`. Qaytarishda `currency`, `total_amount_cur`, `debt_amount_cur` va
    qator / to'lov darajasidagi shu maydonlar. Qarz undirishda (`POST /customers/transactions`) ixtiyoriy
    `received_currency`, `received_amount`, `received_rate`. Mavjud maydonlar **so'mda qoladi** va o'zgarmagan.
  - **TezSavdo → 1C:** `SALE`, `RETURN`, `PAYMENT` payload'iga valyuta maydonlari **faqat valyuta ishlatilgan hujjatda**
    qo'shiladi — oddiy (so'mdagi) hujjat payload'i aynan avvalgidek. Tortib olish javoblariga (`branch-data/{kod}/sales`,
    `returns`, `payments`) shu maydonlar qo'shildi (so'mda: `UZS` / `1` / `null`).
  - Yangi xato kodlari: `CURRENCY_INVALID`, `CURRENCY_RATE_REQUIRED` (`API_ERRORS.md` 3a).
  - Cheklov: valyuta ishlatilgan sotuv tahrirlanmaydi (`SALE_UPDATE` / PATCH rad etadi) — bekor qilib qaytadan sotiladi.
  - Ochiq qarzlar endi valyuta bo'yicha alohida hisoblanadi (avval boshqa valyutadagi to'lov so'mdagi qarzga aralashib
    ketardi); javoblarda har qarz qatorida `currency`.

## 2026-11-20

- **Yangi mijozni do'konda tasdiqlash (ixtiyoriy, standart — o'chiq).** Kompaniya yoqsa (admin panel → «Telegram bot
  (mijoz)» / «Alohida mobil ilova» → **Do'konda tasdiqlash**; filial bo'yicha — «Filiallar») Telegram botida yoki alohida
  ilovada o'zi ro'yxatdan o'tayotgan **yangi** odam darhol mijoz bo'lmaydi: kassa uning QR kodini skanerlagach ochiladi
  (1C sozlangan bo'lsa avval 1C da). Yoqilmagan kompaniyada hech narsa o'zgarmagan.
  - Alohida ilova: `POST /api/v1/mobile/app/{kalit}/join` yangi javob — `403 CONFIRM_REQUIRED`
    (`error.details`: `company_name`, `qr_path`, `qr_ttl`, `retry_after`); ilova mavjud `GET /api/v1/mobile/qr` dagi QR ni
    ko'rsatadi va `join` ni takrorlaydi — tasdiqlangach `200`. `GET /api/v1/mobile/app/{kalit}` javobiga ikki ixtiyoriy
    maydon qo'shildi: `signup_confirm`, `signup_confirm_branches`. Batafsil — `CUSTOMER_APP.md` 2.2a.
  - Telegram do'kon ilovasi: `POST /api/v1/telegram/shop/{bot}/session` yangi javob — `403 CONFIRM_REQUIRED`
    (`error.details.qr_svg`). Batafsil — `TELEGRAM_SHOP.md` 2a.
  - Kassa: `POST /api/v1/customers/attach-by-qr` **o'zgarmagan** (so'rov, javob, `X-Attach-Result`) — aynan shu skan
    ro'yxatdan o'tishni yakunlaydi. 1C `add_client` so'rovi ham o'zgarmagan.

## 2026-11-19

- **Alohida mijoz ilovasi (bitta kompaniyaning o'z ilovasi).** Mijoz mobil API'siga ikki yangi yo'l qo'shildi:
  `GET /api/v1/mobile/app/{kalit}` (ochiq — ilova sozlamasi: kompaniya, nom, logotip, rang) va
  `POST /api/v1/mobile/app/{kalit}/join` (mijoz tokeni bilan — hisobni shu kompaniyaga qo'shish: mavjud mijoz / telefon
  bo'yicha topildi / yangi mijoz, 1C sozlangan bo'lsa avval 1C da). Kalitni kompaniya admin panelda yoqadi
  (**Xizmatlar → Alohida mobil ilova**); yoqilmaguncha yo'llar `404 APP_NOT_FOUND` beradi. Yangi xato kodlari:
  `APP_NOT_FOUND`, `SIGNUP_CLOSED`, `ACCOUNT_BLOCKED`, `SIGNUP_UNAVAILABLE`. Mavjud mobil yo'llar, kirish (SMS kod),
  kassa va 1C kontraktlari **o'zgarmagan** — umumiy ilova avvalgidek ishlaydi. Batafsil — `CUSTOMER_APP.md`,
  `CUSTOMER_MOBILE_API.md` 10.1.

## 2026-11-18

- **GoDexManager endi MXManager deb ataladi.** Faqat nom o'zgardi: endpointlar, maydonlar va «Dastur yangilanishlari»
  kanali kaliti (`app=godex`, MinIO `updates/godex-<v>.zip`) **o'zgarmagan** — o'rnatilgan nusxalar shu kalit bilan
  so'raydi. Admin panel tabi, hujjatlar va Swagger tavsiflarida dastur MXManager deb yoziladi.
- **Tovarga bir nechta rasm (galereya).** Asosiy rasm o'z joyida: `image_url` / `thumb_url` (`GET /api/v1/sync/catalog`,
  `GET /api/v1/products/`, mijoz katalogi) va `…/products/{id}/image` manzili — kassa, MXManager va 1C uchun **hech
  narsa o'zgarmagan**. Qo'shilgani:
  - mijoz ilovasi: katalog, tavsiyalar va sevimlilar javobida yangi ixtiyoriy `images[]` — tovarning hamma rasmlari
    tartibda (`image_url`, `image_large_url`, `thumb_url`; birinchisi — asosiy); qo'shimcha rasm fayli —
    `GET /api/v1/mobile/companies/{tenant_id}/products/{product_id}/images/{image_id}?size=…` (public). Batafsil —
    `CUSTOMER_MOBILE_API.md` 4.1 va 4.1b;
  - xodim API: `GET` / `POST /api/v1/products/{id}/images`, `POST …/images/{image_id}/main`, `PUT …/images/order`,
    `DELETE …/images/{image_id}` — `1C_RETAIL_API.md` «Bir nechta rasm»;
  - bitta o'zgarish: `DELETE /api/v1/products/{id}/image` — tovarda QO'SHIMCHA rasm bo'lsa birinchisi asosiy bo'ladi
    (tovar rasmsiz qolmaydi). Qo'shimcha rasmi yo'q tovarda javob avvalgidek (`image_url: null`, takror — `404`).
- **Galereya kassa va MXManager'da.** `GET /api/v1/sync/catalog` tovar qatorida yangi ixtiyoriy `images` —
  tovarning hamma rasmlari tartibda (`[{image_url, thumb_url}, …]`, birinchisi — asosiy). Faqat bir nechta rasmli
  tovarda keladi, qolganlarida `null`; qatorning `image_url` / `thumb_url` va boshqa maydonlari **o'zgarmagan** —
  maydonni o'qimaydigan dastur avvalgidek ishlaydi. Qo'shimcha rasm o'zgarishi ham tovarni deltaga tushiradi
  (`updated_at`) va realtime `products` hodisasini beradi. `GET /api/v1/products/` javobi o'zgarmagan (galereya —
  `GET /api/v1/products/{id}/images`). Bir martalik: shu kungacha qo'shimcha rasm qo'yilgan tovarlarning `updated_at` i
  yangilandi (migratsiya `aj9b5c6d7e8f`) — ular keyingi deltada `images` bilan qayta keladi.

## 2026-11-17

- **MX Food desktop yangilanishi**: «Dastur yangilanishlari» da uchinchi dastur — `app=food` (kassa `pos` va MXManager
  `godex` yonida). `GET /api/v1/app/version?app=food` (public) → `{app, version, url, notes, mandatory}`,
  `GET /api/v1/app/download?app=food` → ZIP; yuklash `POST /api/v1/app/version/upload` (`app=food`) yoki admin panelning
  «MX Food (Windows)» tabi. Kassa va MXManager uchun hech narsa o'zgarmagan: `app` berilmasa — kassa, manzillar va
  javob shakli avvalgidek. Batafsil — `MX_FOOD_BACKEND.md` 6-bo'lim.
- **Tovar javobida `labels`** (`GET /api/v1/sync/catalog` → `products[]`, `GET /api/v1/products/` va tovar qaytaradigan
  boshqa yo'llar): tovar yorliqlari ro'yxati (`["Muzlatilgan", "Yangi"]`, admin panel tovar kartasida kiritiladi), yorliq
  yo'q — `null`. Yangi ixtiyoriy maydon — MXManager etiketkasidagi `{{tags}}` uchun; kassa va 1C uni o'qimaydi, qolgan
  maydonlar o'zgarmagan. Yorliq o'zgarsa tovar deltada keladi (`updated_at`).

## 2026-11-16

- **Telegram mijoz boti** (`docs/TELEGRAM_SHOP.md`): mijoz botda raqamini ulashib o'zi ro'yxatdan o'tishi mumkin — kompaniya
  sozlamasi yoqilgan va 1C sozlangan bo'lsa 1C ga odatdagi `add_client` (izoh «TezSavdo Telegram bot: mijoz o'zi ro'yxatdan
  o'tdi», `kind: INDIVIDUAL`, `role: CUSTOMER`) keladi. 1C uchun yangi maydon yoki tur yo'q.
- Yangi yo'llar (faqat Telegram do'kon ilovasi uchun, mijoz tokeni bilan): `POST /api/v1/telegram/shop/{bot}/session`,
  `GET /api/v1/telegram/shop/qr.svg`, `/debts`, `/history`, `/products`; webhook `POST /api/v1/telegram/shop/{tid}/webhook/{sir}`.
  Mobil ilova va kassa kontrakti o'zgarmagan.

## 2026-11-15

- **Qarz muddati va sotuv izohi**: kassa sotuvida (`POST /sync/pos` → `sales[]`, `POST /sales/`) ixtiyoriy `debt_due_date`
  (`YYYY-MM-DD`, faqat qarz qolgan sotuvda saqlanadi, o'tgan sana rad etilmaydi) va `comment` (500 belgidan uzuni
  qisqartiriladi, sotuv rad etilmaydi). Sotuv javobida ham shu ikki maydon. TezSavdo → 1C sotuv payloadida (3.1) faqat bor
  bo'lsa keladi. Oshxona nasiyasining `debt_due_date` i sotuvga ham yoziladi.
- **Katalog sozlamasi** `settings.debt_due_required` (`GET /sync/catalog`): qarzga sotuvda muddat majburiymi. Standart — `true`
  (shu kuni o'zgardi: avval `false`; mavjud kompaniyalarda ham yoqildi, administrator o'chira oladi). Kassa sanasiz qarzga
  sotmaydi; server esa sanasiz sotuvni rad etmaydi — eski / offline kassaning sotuvi yo'qolmasin.

## 2026-11-13

- **Sinov rejimi** `POST / PATCH / DELETE /api/v1/sync/from-1c`: `?dry_run=1`, sarlavha `X-Dry-Run: 1` yoki tanada
  `"dry_run": true` — so'rov to'liq tekshiriladi, hech narsa saqlanmaydi; javobda `"dry_run": true`. Belgi berilmasa hech narsa
  o'zgarmagan. Qo'llanadigan turlar — `1C_QUICKSTART.md` 2-bo'lim.
- **Sinov API kaliti** (`mx1c_test_…`): u bilan `from-1c` doim sinov rejimida, boshqa yozuvchi so'rovlar — `403`.
- **«Integrator» roli**: admin panelda faqat API hujjatlari, MX Agent va integratsiya jurnali.
- Yangi qo'llanmalar: tezkor boshlash (`quickstart`), xatolar lug'ati (`errors`), shu jurnal (`changelog`).

## 2026-11-10

- **Bonus bilan to'lash**: sotuvda `payment_type: "BONUS"` qatori (kompaniya sozlamasi yoqilgan bo'lsa).
- **Keshbek muddati**: kompaniya sozlamasi (muddatsiz / olingan kundan N kun-oy / davr oxirida); `/mobile/cashback` javobida `expiry`.

## 2026-11-07

- **Keshbek 1C ga**: hisoblangan bonuslar 1C navbatiga `BONUS` bo'lib tushadi; o'qish — `/cashback/transactions`,
  `/cashback/rules`, `/branch-data/{kod}/cashback`.
- **Keshbek qoidasi mijoz turi bo'yicha**: `customer_kind` — `ALL` | `INDIVIDUAL` | `CORPORATE`.
- **Qaytarishni bekor qilish (storno)**: 1C dan `RETURN_CANCEL`; TezSavdo → 1C `RETURN/CANCEL`.

## 2026-11-02

- **Mijoz jinsi va tug'ilgan sanasi**: `CUSTOMER` da `gender`, `birth_date` (ixtiyoriy).

## 2026-10-30

- **MXIK eksporti filial bo'yicha**: `GET /branch-data/{kod}/mxik`.

## 2026-10-29

- **`PRODUCT`**: bo'sh yoki `null` `mxik_code` / `package_code` endi saqlangan IKPU ni o'chirmaydi.
- **Tovar rasmi**: bir marta yuklanadi, server WEBP ga siqadi (katta + kichik), ochiq manzildan beriladi.
- **API kalitlar**: yuqori menyuda tanlangan kompaniya doirasida.
