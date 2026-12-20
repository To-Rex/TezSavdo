# Xatolar lug'ati — 1C integratsiyasi

Eng ko'p uchraydigan xatolar: qanday ko'rinadi, nega chiqadi va qanday tuzatiladi. Xato ikki darajada bo'ladi:

- **So'rov darajasi** — butun so'rov rad etiladi (HTTP 4xx), hech narsa qabul qilinmaydi.
- **Element darajasi** — so'rov qabul qilinadi (HTTP 200), lekin ayrim elementlar `errors[]` / `problems[]` ga tushadi;
  qolganlari saqlanadi. Tuzatib **faqat xato elementlarni** qayta yuboring.

Avval sinov rejimida tekshiring (`?dry_run=1` yoki sinov kaliti — `1C_QUICKSTART.md` 2-bo'lim): xatolar xuddi shu ko'rinishda
chiqadi, lekin hech narsa saqlanmaydi.

## 1. So'rov darajasidagi xatolar (HTTP)

| Holat | Qachon | Tuzatish |
|---|---|---|
| `401` | Kalit yo'q, noto'g'ri, bloklangan yoki muddati o'tgan | `X-API-KEY: mx1c_…` sarlavhasini tekshiring; kalit holati — admin panel → «API kalitlar» |
| `403` «Not enough permissions» | Hisob yozish huquqiga ega emas (faqat ADMIN / SUPERADMIN kaliti yozadi) | To'g'ri kalitdan foydalaning |
| `403` «Integrator hisobi (sinov kaliti) bilan ma'lumot o'zgartirib bo'lmaydi» | Sinov kaliti yoki Integrator hisobi bilan `from-1c` dan boshqa yozuvchi so'rov | Sinov kaliti faqat sinash uchun; haqiqiy yozuv uchun asosiy kalit kerak |
| `400` «… turi sinov rejimida qo'llanmaydi» | `CUSTOMER`, `BRANCH`, `SALE`, `SALE_CANCEL`, `SALE_DELETE`, `RETURN_CANCEL`, `SALE_UPDATE`, `NO_BARCODE` sinov rejimida yuborildi | Bu turlar faqat haqiqiy kalit bilan, sinov rejimisiz ishlaydi |
| `400` «PATCH supports only …» / «DELETE supports only …» | Bu tur uchun `PATCH` yoki `DELETE` yo'q | Tur qaysi usullarni qo'llashini `1C_RETAIL_API.md` dan ko'ring; tuzatish uchun ko'pincha qayta `POST` yetarli |
| `400` «document / documents is supported only for STOCK and SUPPLIER_RETURN» | So'rov ildizida `document` yoki `documents` boshqa turga yuborildi (yangi rejim faqat qoldiq kirimi va ta'minotchiga qaytarishda) | Sarlavhani olib tashlab eski per-qator usulida yuboring yoki `entity_type` ni tekshiring (`1C_RETAIL_API.md` 2.6.1a) |
| `400` «Integrity error …» | Bazadagi cheklov buzildi (masalan takror noyob kod) | Xabardagi maydonni tekshiring; `external_id` takrorlanmasin |
| `422` | Tana tuzilishi noto'g'ri: `entity_type` yo'q, `items` bo'sh yoki ro'yxat emas, JSON buzuq | Tana: `{"entity_type": "TUR", "items": [ {…} ]}` — kamida bitta element |
| `403` `SALE_NOT_ALLOWED` | Kassir / sotuvchining sotish huquqi o'chirilgan (`users.can_sell`): `POST /sales/`, oshxona hisobini yopish, mijoz buyurtmasini qabul qilish. Kassa offline navbati (`/sync/pos`) bu kodni bermaydi | Admin panel → «Foydalanuvchilar» → «Sotish huquqi» (`MAIN_CASHIER.md`) |

## 2. Element darajasidagi xatolar (`problems[].code`)

| Kod | Ma'nosi | Tuzatish |
|---|---|---|
| `REQUIRED_FIELDS` | Majburiy maydon yuborilmagan. Masalan qoldiqda `product_external_id`, `warehouse_external_id` va `quantity`; tovarda `external_id` va `name`; yangi `document`/`documents` rejimida sarlavhada `document_id` yoki qatordagi `document_id` `documents[]` da yo'q | Xabarda sanab o'tilgan maydonlarni qo'shing. Maydon nomi aynan hujjatdagidek bo'lsin; `document`/`documents` da har bir hujjatli qatorning `document_id` sari bo'lsin (`1C_RETAIL_API.md` 2.6.1a) |
| `PRODUCT_NOT_FOUND` / `NOT_FOUND` (tovar) | Ko'rsatilgan kodli tovar bu kompaniyada yo'q | Avval `PRODUCT` yuboring; `product_external_id` 1C dagi kod bilan aynan bir xil ekanini tekshiring (bo'shliq, katta-kichik harf) |
| `WAREHOUSE_NOT_FOUND` / `NOT_FOUND` (ombor) | Ko'rsatilgan kodli ombor yo'q | Avval `WAREHOUSE` yuboring |
| `BRANCH_NOT_FOUND` | Ko'rsatilgan kodli filial bu kompaniyada yo'q | `BRANCH` yuboring yoki `branch_external_id` ni tekshiring |
| `BRANCH_MISMATCH` | `branch_external_id` va `branch_id` boshqa-boshqa filialni ko'rsatadi | Bittasini qoldiring |
| `COMPANY_MISMATCH` / `COMPANY_NOT_FOUND` | Filial yoki yozuv boshqa kompaniyaga tegishli / kompaniya topilmadi | Kalit qaysi kompaniyaniki ekanini tekshiring; `company_id` yuborish shart emas |
| `INVALID_VALUE` | Qiymat o'qilmadi: narx, miqdor, balans, QQS stavkasi, sana, ha / yo'q belgisi (`STOCK` → `allow_below_cost`); yangi rejimda qatorning `amount`/`line_total`/`total_amount` i yoki `documents[]` da bir xil `document_id` ikki xil sarlavha bilan | Pul va miqdor — son yoki satr (`"30000.00"`, `"2,5"`); sana — `YYYY-MM-DD` yoki `YYYY-MM-DDTHH:MM:SS`; belgi — `true` / `false`; qator summasi — 0 yoki undan katta son; bitta hujjat sarlavhasi bir marta yuborilsin |
| `INVALID_QUANTITY` | Miqdor 0 dan katta bo'lishi kerak | Musbat miqdor yuboring (bekor qilish uchun — hujjat turiga qarab `0` yoki `DELETE`) |
| `INVALID_ITEM` | Element yoki hujjat tuzilishi noto'g'ri | Element — obyekt (`{…}`), hujjat qatorlari — ro'yxat |
| `DOCUMENT_NOT_FOUND` | `PATCH` / `DELETE` dagi `document_id` topilmadi yoki allaqachon o'chirilgan | Hujjat avval `POST` bilan yuborilgan bo'lishi kerak; raqamni tekshiring. Takror `DELETE` zararsiz |
| `SUPPLIER_NOT_FOUND` | Gibrid rejim: hujjatdagi `supplier_external_id` (kirim `STOCK`, `SUPPLIER_RETURN`, `SUPPLIER_PAYMENT`) bu kompaniyada yo'q yoki o'chirilgan — hujjat BUTUNLAY yozilmadi (qoldiq ham, qarz ham) | Avval kontragentni `CUSTOMER` bilan yuboring, keyin hujjatni qayta yuboring. `1C_RETAIL_API.md` 2.6.5 |
| `HYBRID_ONLY` | `SUPPLIER_PAYMENT` gibrid bo'lmagan kompaniyaga yuborildi — yozilmadi | «1C boshqaradi» rejimida ta'minotchi balansi `CUSTOMER` → `balance` bilan keladi; pul hujjati kerak bo'lsa kompaniyani gibrid rejimga o'tkazing |
| `DOCUMENT_CONFLICT` | Shu raqamli hujjat boshqa omborlar bilan allaqachon bor | Boshqa `document_id` bering |
| `DOCUMENT_UNREADABLE` | Hujjat qatori o'qilmadi | Yangi hujjat sifatida qayta yuboring |
| `SNAPSHOT_NOT_DELETABLE` | `document_id` siz kelgan qoldiq (surat) o'chirilmaydi | Yangi surat yuboring — qoldiq o'sha raqamga tenglanadi |
| `INSUFFICIENT_STOCK` | Omborda yetarli qoldiq yo'q (ko'chirish, hisobdan chiqarish) | Xabarda «bor / kerak» ko'rsatiladi: avval qoldiqni yuboring yoki miqdorni kamaytiring |
| `SAME_WAREHOUSE` | Ko'chirishda manba va qabul qiluvchi ombor bir xil | Ikki xil ombor ko'rsating |
| `BUNDLE_ITEM_MARKED` | To'plam (sovg'a to'plami, `BUNDLES.md`) ichida markirovkali tovar — to'plam yozilmadi | Markirovkali tovar to'plamga qo'shilmaydi — ro'yxatdan olib tashlang |
| `BUNDLE_ITEM_NO_PRICE` | To'plam ichidagi tovarga narx o'rnatilmagan — to'plam yozilmadi | Avval shu tovar narxini `PRICE` bilan yuboring |
| `BUNDLE_ITEM_NO_MXIK` | To'plam ichidagi tovarda IKPU kodi (`mxik_code`) yo'q — fiskal chekka kira olmaydi | Tovarni `PRODUCT` bilan IKPU kodi bilan yuboring |
| `BUNDLE_ITEM_NOT_FOUND` / `BUNDLE_ITEM_INACTIVE` | To'plam ichidagi tovar topilmadi / nofaol | Avval tovarning o'zini `PRODUCT` bilan yuboring; kodni tekshiring |
| `BUNDLE_NESTED` | To'plam ichida boshqa to'plam yoki o'zi | To'plam ichida faqat oddiy tovar bo'ladi |
| `BUNDLE_STOCK_SHORT` | «Ayir» (`SUBTRACT`) tovarining bo'sh qoldig'i (qoldiq − boshqa to'plamlardagi band) yetmaydi; xabarda «bor / kerak» | Qoldiqni yuboring, `bundle.quantity` ni kamaytiring yoki tovarga `allow_negative: true` bering (shunda ogohlantirish bilan qabul qilinadi) |
| `BUNDLE_WAREHOUSE_REQUIRED` | Omborlar bir nechta — to'plam qaysi omborda turgani noma'lum | `bundle.warehouse_external_id` (yoki `BUNDLE_BREAK` da `warehouse_external_id`) yuboring |
| `BUNDLE_ITEMS_REQUIRED` / `BUNDLE_MODE_INVALID` / `BUNDLE_INVALID` | `bundle` tanasi noto'g'ri: tarkib yo'q, `mode` SUBTRACT / ADD emas, obyekt / ro'yxat emas, tovar ikki marta | `BUNDLES.md` 5.2 dagi misol bo'yicha tuzating |
| `NOT_A_BUNDLE` / `BUNDLE_COUNT_SHORT` | `BUNDLE_BREAK`: tovar to'plam emas / omborda so'ralganidan kam to'plam bor | To'plam kodini va sonini tekshiring; `quantity_after` bilan yuborsangiz son tenglanadi |
| `BARCODE_TAKEN` | Shtrix-kod boshqa tovarga biriktirilgan | Bir kod — bitta tovarda. Xabarda qaysi tovarda ekani ko'rsatiladi: u yerdan olib tashlang yoki boshqa kod bering |
| `SCALE_PLU_TAKEN` / `SCALE_PLU_RANGE` / `SCALE_PLU_NO_COMPANY` | Tarozi sloti band / chegaradan tashqari / kompaniya aniqlanmadi | Bo'sh va ruxsat etilgan oraliqdagi slot bering |
| `CURRENCY_RATE_MISSING` | `PRICE` da `currency` so'mdan boshqa (USD, EUR …), lekin shu valyutaning amaldagi kursi yo'q — narx yozilmadi (10 dollarlik tovar 10 so'mga sotilib ketmasin). Kompaniya narxi (`branch_id: 0`) kompaniya kursini (filialsiz) talab qiladi | Avval `CURRENCY_RATE` yuboring (yoki admin panel → «Valyuta kurslari»), keyin narxni qayta yuboring. Faqat filial kursi bo'lsa — narxni filial bo'yicha yuboring. `MULTI_CURRENCY.md` 11 |
| `CURRENCY_RATE_MISSING` | `STOCK` da `cost_price` + `currency` (tannarx boshqa valyutada), lekin KIRIM KUNIGA shu valyutaning kursi yuklanmagan — element yozilmadi (qoldiq ham) | Kursni yuboring (`CURRENCY_RATE`, `valid_from` — kirim sanasidan kech emas) yoki tannarxni so'mda bering, keyin elementni qayta yuboring. `MULTI_CURRENCY.md` 12 |
| `CURRENCY_NEEDS_COMPANY` | Valyutadagi narx kompaniyasiz (umumiy) yozilmoqchi | Umumiy narx faqat so'mda; valyutadagi narxni kompaniya yoki filial narxi qilib yuboring |
| `SALE_DEBT_NO_CUSTOMER` | `SALE_UPDATE` da `payments[]` ichida `DEBT` (qarz) to'lovi bor, lekin sotuvda mijoz yo'q — qarzni kimga yozish noma'lum. Xabarda qarz summasi va to'lov turlari ko'rsatiladi | `customer_id` yoki `customer_external_id` (1C kodi) yuboring; yoki `DEBT` qatorini `CASH`/`CARD`/`P2P` ga almashtiring; yoki qatorni `payments[]` dan olib tashlang |
| `RETURN_DEBT_NO_CUSTOMER` | Qaytarishda qarzdan ayirish (`DEBT`) so'ralgan, sotuvda esa mijoz yo'q | Mijozni (`customer_id` / `customer_external_id`) yuboring yoki qaytarishni faqat pul qatorlari bilan qiling (`DEBT` ni olib tashlang) |
| `REJECTED` | Boshqa sabab — matni `message` da to'liq yozilgan | Xabarni o'qing; tushunarsiz bo'lsa MX Agent ga xato matnini bering |

Kassa (`POST /sync/pos`, `POST /returns/`): `400 BUNDLE_RETURN_WHOLE` — to'plam faqat butunligicha qaytariladi (qator miqdori butun
son bo'lsin).

## 3. Tez-tez uchraydigan holatlar

**«qoldiq: product_external_id, warehouse_external_id va quantity majburiy»** — elementda shu uch maydondan biri yo'q yoki nomi
boshqacha yozilgan (masalan `product_id` o'rniga `productId`). To'g'ri element:

```json
{"product_external_id": "1C-P-100", "warehouse_external_id": "1C-WH-1", "quantity": 25}
```

**Qoldiq yuborildi, lekin «tovar topilmadi»** — tartib buzilgan: `PRODUCT` va `WAREHOUSE` qoldiqdan oldin yuboriladi.

**Hamma element xato, `created: 0`** — odatda `entity_type` boshqa turga yozilgan yoki elementlar boshqa tur tuzilishida.

**Bir xil paket ikki marta ketdi** — xavfsiz: `external_id` (hujjatlarda `document_id`) bo'yicha yozuv yangilanadi, ikkilanmaydi.

Xatoni o'zingiz topa olmasangiz: admin paneldagi MX Agent ga so'rov tanasi yoki xato matnini bering — u sinov rejimida
tekshirib, qaysi maydon noto'g'riligini va tuzatilgan JSON ni ko'rsatadi.

## 3a. Valyutada savdo (kassa → `POST /sync/pos`, `POST /sales/`, `POST /returns/`)

Kod `error.code` da (kassa sotuvi uchun — har element natijasidagi `code`). Tafsilot: `MULTI_CURRENCY.md`.

| HTTP | Kod | Sababi | Tuzatish |
|---|---|---|---|
| 400 | `CURRENCY_INVALID` | Valyuta kodi noto'g'ri (`currency`, to'lov / qaytim qatoridagi `currency`, `received_currency`) yoki qaytarish valyutasi asl sotuvnikidan boshqa | Kod — 2–10 belgi (`USD`, `EUR`); qaytarishda `currency` yubormang yoki sotuvnikini yuboring |
| 400 | `CURRENCY_RATE_REQUIRED` | So'mdan boshqa valyutadagi sotuv yoki qator kurssiz keldi (`currency_rate` yo'q yoki 0) | Kassa ishlatgan kursni yuboring: 1 birlik valyuta necha so'm |
| 400 | `CURRENCY_RATE_MISSING` | `POST /products/prices` da `currency` so'mdan boshqa, lekin uning amaldagi kursi yuklanmagan (kompaniya narxi uchun — kompaniya kursi) | Avval kursni yuklang; narx yozilmagan |
| 400 | `CURRENCY_NEEDS_COMPANY` | Valyutadagi narx kompaniyasiz (umumiy) yozilmoqchi (`POST /products/prices`, SUPERADMIN) | Umumiy narx faqat so'mda |

Narxda `currency` noto'g'ri bo'lsa (`POST /products/prices`) — 400 `CURRENCY_INVALID`; 1C `PRICE` da — element xatosi
`INVALID_VALUE` («valyuta kodi noto'g'ri»).

1C `CURRENCY_RATE` yuklashda xatolar element darajasida (`errors[]`): «valyuta kodi noto'g'ri», «kurs 0 dan katta bo'lishi
kerak», «son kutilgan», «so'm — asosiy valyuta, unga kurs berilmaydi», «date noto'g'ri format», filial topilmadi — xato
element o'tkazib yuboriladi, qolganlari saqlanadi.

## 4. Mijoz ilovasi — alohida ilova (`/api/v1/mobile/app/{kalit}`)

Bu yo'llar 1C uchun emas, mijoz mobil ilovasi uchun (`CUSTOMER_APP.md`). Xato umumiy formatda, kod — `error.code`.

| HTTP | `error.code` | Sababi | Ilova nima qiladi |
|---|---|---|---|
| 404 | `APP_NOT_FOUND` | Kalit noto'g'ri, ilova admin panelda o'chirilgan yoki kompaniya faol emas | «Ilova vaqtincha ishlamayapti» |
| 403 | `SIGNUP_CLOSED` | Raqam mijozlar ro'yxatida yo'q, kompaniya o'zi ro'yxatdan o'tishni yopgan | «Do'konga murojaat qiling» |
| 403 | `ACCOUNT_BLOCKED` | Mijoz hisobi bloklangan | Xabar, kirish ekraniga qaytadi |
| 503 | `SIGNUP_UNAVAILABLE` | Yangi mijozni hozir ochib bo'lmadi (1C javob bermadi) — hech narsa yozilmagan | Birozdan keyin qayta urinadi |
| 403 | `CONFIRM_REQUIRED` | Kompaniya har yangi ulanishni do'konda tasdiqlaydi (yangi odam ham, ro'yxatdagi mijoz ham): hisob kutish ro'yxatida, hali ulanmagan (xato emas — holat) | QR ko'rsatadi (`GET /api/v1/mobile/qr`), `join` ni `error.details.retry_after` soniyada takrorlaydi; kassa skanerlagach `200` |

`CONFIRM_REQUIRED` Telegram do'kon ilovasi kirishida ham qaytadi (`POST /api/v1/telegram/shop/{bot}/session`): token
berilmaydi, `error.details.qr_svg` — kassirga ko'rsatiladigan QR (`TELEGRAM_SHOP.md` 2a va 4-bo'lim).

## 5. Oshxona v2 — MX Food o'zgarish so'rovlari (`/api/v1/kitchen/v2`, 2026-11-21)

Format — kitchen v2 xatosi (`error.code`, `error.details`). Tafsilot: `KITCHEN_V2.md` §6.

| HTTP | Kod | Qayerda | Sababi |
|---|---|---|---|
| 404 | `SALE_NOT_FOUND` | `POST /sales/{id}/receipt-jobs` | Sotuv shu filialning to'langan oshxona hisobi emas |
| 400 | `STATION_REQUIRED` | `POST /orders/{id}/items` | Filialda «bo'lim majburiy» yoqilgan, taomda bo'lim yo'q (`details.product_ids`, `names`) |
| 404 | `DAY_NOT_FOUND` | `POST /days/{id}/reopen` | Kun yo'q yoki boshqa filialniki |
| 409 | `DAY_ALREADY_OPEN` | `POST /days/{id}/reopen` | Kun ochiq yoki filialda boshqa ochiq kun bor (`open_day_id`) |
| 409 | `DAY_REOPEN_NOT_TODAY` | `POST /days/{id}/reopen` | Faqat bugungi sanadagi kun qayta ochiladi |
| 409 | `DAY_CARRIED_FORWARD` | `POST /days/{id}/reopen` | Kun qoldig'i boshqa kunga o'tib bo'lgan |
| 404 / 400 | `COMPOSITION_NOT_FOUND` | composition, quote | Taomda tarkib konfiguratsiyasi yo'q (oddiy taom) |
| 400 | `COMPOSITION_INVALID` | `PUT …/composition` | Konfiguratsiya xato (`details.problems`) |
| 400 | `SELECTIONS_NOT_ALLOWED` | `POST /orders/{id}/items` | Oddiy taomga `selections` berildi |
| 400 | `QUOTE_REQUIRED` | `POST /orders/{id}/items` | Tarkibli taomda `configuration_version` / `expected_unit_price` yo'q (`details.quote`) |
| 409 | `CONFIGURATION_CHANGED` | `POST /orders/{id}/items` | Konfiguratsiya reviziyasi o'zgargan — yangi `quote` bilan qayta tasdiq |
| 409 | `PRICE_CHANGED` | `POST /orders/{id}/items` | Porsiya narxi quote'dagidan farq qiladi — yangi `quote` bilan qayta tasdiq |
| 400 | `SELECTION_REQUIRED` | quote / items | Majburiy guruh tanlanmagan (`group_id`) |
| 400 | `OPTION_INVALID` | quote / items | Variant bu taomniki emas yoki nofaol (`option_id`) |
| 400 | `QTY_STEP_INVALID` | quote / items | Miqdor variant qadamiga karrali emas |
| 400 | `SELECTION_OUT_OF_RANGE` | quote / items | Variant yoki guruh miqdori chegaradan tashqarida (`min`, `max`) |
| 400 | `OPTION_PRICE_MISSING` | quote / items | CATALOG variantning katalog narxi yo'q |
| 400 | `COMPOSITE_MAIN_FINITE` | `PUT …/kitchen-settings`, quote / items (va `COMPOSITION_INVALID` ichida problem) | Tarkibli taomning o'zi FINITE — porsiyasi tarkiblardan kamayadi; asosiy taomni ON_DEMAND qiling |
| 409 | `SELF_SERVICE_DISABLED` | `POST /orders` | Filialda o'ziga xizmat yoqilmagan |
| 400 | `PLACE_REQUIRED` | `POST /orders` | O'ziga xizmat hisobi stolsiz ochilmaydi |
| 400 | `WAITER_NOT_ALLOWED` | `POST /orders` | O'ziga xizmat hisobida ofitsiant bo'lmaydi |
| 403 | `OWNER_REQUIRED` | `/bot-delegation` | Kalitni faqat kompaniya egasi o'z hisobi bilan boshqaradi |
| 404 | `DELEGATION_NOT_FOUND` | `DELETE /bot-delegation/{id}` | Kalit yo'q |
| 403 | `DELEGATION_SCOPE` | hisobot boti kaliti bilan | Kalit faqat hisobot / menyuni o'qiydi (yo'l yoki usul ruxsat etilmagan) |
| 401 | `DELEGATION_INVALID` | hisobot boti kaliti bilan | Kalit noto'g'ri, bekor qilingan yoki muddati o'tgan |
| 401 | `DELEGATION_REVOKED` | hisobot boti kaliti bilan | Egasi hisobi o'zgargan yoki kompaniya bloklangan — kalit shu so'rovda bekor qilindi |

### Yuz terminali ko'prigi (`/api/v1/fitness/bridge/*`, `docs/FITNESS_FACE_TERMINAL.md`)

Kalit — `mxfb_live_…`; `get_current_user` uni **qabul qilmaydi** (tor ruxsat). Ko'prik kaliti bilan kelgan
so'rov oddiy foydalanuvchi yo'llariga kira olmaydi.

| Holat | `error.code` | Qachon |
|---|---|---|
| 400/401 | `BRIDGE_KEY_INVALID` | Kalit yo'q yoki formati noto'g'ri; `enroll` da raqam (`[A-Za-z0-9_-]{8,64}`) yoki sir noto'g'ri; `enroll/status` da sir mos kelmadi |
| 401 | `BRIDGE_REVOKED` | Kalit bekor qilingan (saytdan uzilgan), kompaniya topilmadi, ko'prik o'chirilgan; `enroll` da — SUPERADMIN rad etgan (72 soat). Ko'prik faqat shu kodda kalitni o'chiradi (ikki marta tekshirib) |
| 403 | `BRIDGE_TENANT_INACTIVE` | Kompaniya vaqtincha faol emas (masalan bloklangan) — kalit o'chirilmaydi, ko'prik kutib qayta ulanadi |
| 403 | `BRIDGE_PENDING` | Ko'prik ro'yxatga olingan, lekin hali kompaniyaga **bog'lanmagan** — faqat enroll/status yo'llari ochiq |
| 403 | `BRIDGE_TENANT_MISMATCH` | So'rov kalit egasi bo'lmagan kompaniyaga yo'naltirilgan (himoya; odatda bo'lmaydi — kompaniya kalitdan aniqlanadi) |
| 403 | `FACE_DISABLED` | Kompaniya fitnes emas yoki yuz terminali o'chiq (`/photos`) |
| 409 | `BRIDGE_UID_TAKEN` | `enroll`: bu raqam band (boshqa sir bilan kutayotgan yoki bog'langan ko'prik) — ko'prik yangi raqam bilan yoziladi |
| 429 | `BRIDGE_ENROLL_LIMIT` | `enroll`: bitta manzildan 5 tadan, jami 300 tadan ko'p kutayotgan ko'prik — keyinroq |
| 400 | `FACE_CONSENT_REQUIRED` | Rasm (yuklash / terminalda suratga olish) — a'zoning roziligi belgilanmagan |
| 400/404 | `PHOTO_REQUIRED` / `PHOTO_REJECTED` | Rasm yo'q (yoki bu ko'prik terminalida bo'lmagan odamniki) / rasm qabul qilinmadi |
| 503 | `PHOTO_UNAVAILABLE` | Rasm bor, lekin ombordan hozir o'qib bo'lmadi (yoki hodisa suratini — `POST /events/photo` — saqlab bo'lmadi) — ko'prik keyinroq qayta urinadi |
| 409 | — | Sayt: terminal buyrug'i — ko'prik shu kompaniyaga bog'lanmagan yoki uzilgan |
| 400 | `REASON_REQUIRED` | Sayt: eshikni masofadan ochish — sabab yozilmagan (audit uchun majburiy) |

**Muhim:** `POST /events` (terminal hodisalari) mazmuni uchun **hech qachon 4xx qaytarmaydi** — noto'g'ri
yozuv ham 200 bo'lib qabul qilinadi (`accepted`/`skipped`), aks holda ko'prik o'sha hodisani abadiy qayta
yuborardi (`/fiscal/events` qoidasi). Faqat kalit/ruxsat xatolari 401/403.

### Passkey bilan kirish (faqat admin panel, 2026-12-04, `docs/PASSKEY.md`)

`/retail-admin/passkey/…` yo'llari umumiy xato formatida (`error.code`, o'zbekcha `message`) javob beradi:

| Kod | Qachon |
|---|---|
| `400 INSECURE_ORIGIN` | Sayt https orqali ochilmagan (lokal `localhost` dan tashqari) |
| `403 BAD_ORIGIN` | `Origin` sarlavhasi shu sayt emas (boshqa sahifadan so'rov) |
| `400 CHALLENGE_EXPIRED` | Challenge 5 daqiqadan eski, allaqachon ishlatilgan yoki boshqa hisobniki |
| `400/403 INVALID` | Imzo, origin yoki RP ID tekshiruvdan o'tmadi |
| `400/403 UV_REQUIRED` | Qurilma foydalanuvchini tasdiqlamadi (yuz / barmoq izi / PIN) |
| `403 COUNTER_MISMATCH` | Hisoblagich kamaydi yoki takrorlandi (nusxa ko'chirilgan autentifikator belgisi) |
| `404 NOT_REGISTERED` | Passkey tizimda yo'q (o'chirilgan) |
| `403 ACCOUNT_BLOCKED` / `ACCOUNT_GONE` / `COMPANY_INACTIVE` | Hisob bloklangan / o'chirilgan / kompaniya nofaol |
| `403 REAUTH_REQUIRED` / `REAUTH_FAILED` | Passkey qo'shish uchun parol kerak (sessiya 10 daqiqadan eski) / parol noto'g'ri |
| `409 ALREADY_ADDED` · `400 TOO_MANY` | Bu passkey bor · hisobda 20 ta passkey bor |
| `404 NOT_FOUND` | Passkey topilmadi yoki boshqa odamniki |
| `429 RATE_LIMITED` | Juda ko'p urinish |

### Terminal boshqaruvi (faqat admin panel, 2026-12-03)

`POST /retail-admin/fitness/terminals/{serial}/control/{kind}` — `{error}` bilan 400/404 qaytaradi
(kalit/ruxsat xatolari avvalgidek):

| Holat | Qachon |
|---|---|
| 400 | Noma'lum `kind` · `SET_SCHEDULE` da `days` yo'q |
| 404 | Terminal seriyasi topilmadi |
| 409 | Bu terminalning ko'prigi shu kompaniyaga bog'lanmagan |

Qurilma tomonidagi xato (`DOOR_UNSUPPORTED`, `AUTH_FAILED`, `TERMINAL_OFFLINE`) **HTTP xatosi emas** —
buyruq natijasida `{ok: false, code, error}` bo'lib qaytadi (`GET /commands/{request_id}`).

Mavjud kodlar yangi holatlarda ham: `DISPOSITION_INVALID` (tarkibli taomni RESTOCK), `INSUFFICIENT_AVAILABLE` /
`KITCHEN_DAY_NOT_OPEN` (FINITE tarkib), `PRICE_MISSING` (tarkibli taom narxi 0), `PRINT_ROUTING_MISSING` (chekni tiklash),
`EXTERNAL_ID_TAKEN` (oddiy buyurtma raqami bilan o'ziga xizmat).

## 6. MCP server (`POST /mcp`, `POST /mcp/k/<kalit>`, `docs/MCP.md`, 2026-12-04)

Kirish xatolari — HTTP holati + JSON-RPC xatosi (`error.code = -32001`, aniq sabab `error.data.code` da):

| HTTP | `error.data.code` | Qachon | Tuzatish |
|---|---|---|---|
| 401 | `MCP_TOKEN_INVALID` | Kalit yo'q, noto'g'ri shaklda yoki bazada topilmadi | `Authorization: Bearer mxmcp_live_…` (yoki yashirin manzil) — kalitni sahifadan yangidan yarating |
| 401 | `MCP_TOKEN_REVOKED` | Ulanish bekor qilingan | `/retail-admin/ai/mcp` da yangi ulanish |
| 401 | `MCP_OWNER_GONE` | Ulanish egasi (superadmin) o'chirilgan | Boshqa superadmin o'z ulanishini yaratadi |
| 403 | `MCP_OWNER_BLOCKED` | Ulanish egasi bloklangan | Asosiy superadmin blokdan chiqaradi |
| 403 | `MCP_NOT_ALLOWED` | Asosiy superadmin «MCP ulanishi» ruxsatini olgan | «Superadminlar» sahifasida ruxsat |
| 429 | — | Bir IP dan juda ko'p noto'g'ri kalit (10 daqiqada 20 ta) | Kuting (`Retry-After`) va kalitni tekshiring |
| 400 | — | `MCP-Protocol-Version` qo'llanmaydi, JSON buzuq (`-32700`) yoki to'plam bo'sh / 20 tadan katta | Protokol `2025-06-18` / `2025-03-26` |
| 403 | — | Brauzerdan begona `Origin` (DNS rebinding himoyasi) | Server tomondan ulaning yoki `MCP_ALLOWED_ORIGINS` |

Vosita xatolari (ruxsat yo'q — masalan «Bu MCP ulanishi faqat o'qish uchun», SQL xato, panel amali rad etildi) HTTP xatosi
EMAS: `200`, `result.isError = true`, sababi matnda — AI uni o'qib boshqa yo'l tanlaydi. Noma'lum vosita — JSON-RPC `-32602`.

### Nasiya tovar tamg'alari (`/trade/api/nasiya/.../tags`, `/api/v1/trade/nasiya/.../tags`, 2026-12-17)

| Holat | `error.code` | Qachon |
|---|---|---|
| 400 | `TAG_COUNT_INVALID` | Generatsiya soni 1…10000 dan tashqarida |
| 400 | `TAG_DOC_ID_INVALID` / `TAG_DOC_ID_REQUIRED` | `doc_id` noto'g'ri/uzun yoki PATCH/PUT da `doc_id`/`imei1`/`imei2`/`created_at` dan hech biri berilmagan |
| 400 | `TAG_IMEI_INVALID` | `imei1` / `imei2` 32 belgidan uzun, bo'shliq yoki boshqaruv belgisi bor |
| 400 | `TAG_CREATED_AT_INVALID` | `created_at` sanasi/vaqti o'qilmadi (`YYYY-MM-DD` yoki `YYYY-MM-DDTHH:MM:SS` kutilgan) |
| 400 | `TAG_UPLOAD_TOO_MANY` / `TAG_UPLOAD_INVALID` | Bir martada 20 000 tadan ko'p yoki `tags` ro'yxat/obyekt/matn emas |
| 404 | `TAG_NOT_FOUND` / `PRODUCT_NOT_FOUND` | Tamg'a yoki tovar topilmadi |
| 500 | `TAG_COLLISION` | Generator ketma-ket to'qnashuvdan keyin ham yangi kod bera olmadi (amalda bo'lmaydi) |

Ro'yxat yuklashda noto'g'ri yoki boshqa tovarga tegishli kodi bor elementlar butun so'rovni yiqitmaydi — `errors[]` ga tushadi,
qolganlari yoziladi (`created`/`updated`/`unchanged`/`skipped`).
