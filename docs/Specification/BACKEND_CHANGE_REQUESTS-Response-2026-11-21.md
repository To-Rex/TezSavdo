# MX Food — backend change requests: javob (2026-11-21)

So'rovlar: `BACKEND_CHANGE_REQUESTS_new.md` (CR2, CR3, CR4, CR6, CR7, CR8, CR9, CR10, CR11). To'liq kontrakt —
`docs/KITCHEN_V2.md` §6, xato kodlari — `docs/API_ERRORS.md` 5, o'zgarishlar — `docs/API_CHANGELOG.md` (2026-11-21).

**Umumiy qoida — hammasi qo'shimcha.** Yangi maydon yuborilmagan so'rov, yangi sozlama yoqilmagan filial va eski klient
uchun xatti-harakat avvalgidek: `print_receipt` standart `true`; `tickets.*` va `self_service.*` sozlamalari standart o'chiq;
`GET /menu` tarkibli taomni standart holatda bermaydi; `/app/version` ning avvalgi maydonlari va kassa manzili o'zgarmagan.
Imkoniyatni tekshirish — `GET /api/v1/kitchen/v2/context` → `capabilities`:

```json
{"sale_receipt_jobs": true, "kitchen_ticket_fallback_route": true, "station_required": true, "ticket_merge": true,
 "settle_print_receipt": true, "day_reopen": true, "bill_units_service_rate": true, "composite_dishes": true,
 "self_service": true, "bot_delegation": true}
```

Kalit yo'q (eski server) — imkoniyat yo'q deb hisoblang.

**Holat:** kodda bor — ha; testdan o'tgan — ha (real PostgreSQL: `tests/test_kitchen_v2_change_requests.py`,
`tests/test_kitchen_v2_delegation.py`, `tests/test_desktop_updates.py`, hamda butun mavjud to'plam regressiyasiz);
deploy — `new` branchiga push qilindi (server o'zi deploy qiladi; live tekshiruv shu hujjatda qayd etilmagan — prod'ga
ulanmadik). Migratsiyalar `al1d7e8f9a0b` va `am2e8f9a0b1c` (qator birligi snapshot'i) (tenant bazalar, startup'da avtomatik), markaziy jadvallar — `ALTER … IF NOT EXISTS` /
`create_all`.

---

## CR2 — yopilgan sotuvga chek

`POST /api/v1/kitchen/v2/sales/{sale_id}/receipt-jobs` (Idempotency-Key, huquq `print.manage` — CASHIER, MANAGER, OWNER)

```json
{"reason": "Chek chiqmay qoldi"}
```

- Shu sotuvga asl (nusxa emas) SALE_RECEIPT ishi bor — **200** `{…job, "created": false}` (qayta chop — mavjud
  `POST /print/jobs/{id}/copies`);
- yo'q — **201** `{…job, "created": true}`: saqlangan snapshot'dan (muzlagan qatorlar, summa, qarz — qayta hisoblanmaydi);
- 404 `SALE_NOT_FOUND` — shu filialning to'langan oshxona hisobi emas; 409 `PRINT_ROUTING_MISSING` — SALE_RECEIPT
  yo'nalishi / printeri yo'q.

Pul, sotuv, buyurtma, bandlik va kunga tegilmaydi; takror chaqiruv dublikat yaratmaydi.

## CR3 — bo'limsiz taom va bitta stolga bitta ticket

Filial sozlamasi (`PATCH /settings`, OWNER / MANAGER):

```json
{"expected_version": 4, "tickets": {"station_required": true, "merge_open_tickets": true}}
```

- `station_required` — bo'limsiz taomli yuborish butunlay rad: **400** `STATION_REQUIRED`
  `{"product_ids": [12], "names": ["Osh"]}`.
- `merge_open_tickets` — shu buyurtma × bo'limning ochiq (PENDING/READY) ticketiga qo'shiladi: javobda ticket
  `"merged": true, "document_version": 2`; chop — yangilangan ticket (hamma faol qatorlar, yangilari `"added": true`,
  `"update": true`, `"revision": 2`). Aniq yangi kurs — `OrderItemsIn.new_course: true`.
- Muqobil: `PUT /print/routing/KITCHEN_TICKET` `{expected_version, enabled, printer_id, copies}` — bo'limsiz ticketlar shu
  printerga chiqadi (bo'limlar yo'nalishi o'zgarmaydi).

## CR4 — settle'da «chek chiqarish» tanlovi

`SettleIn.print_receipt: bool = true`. `false` — sotuv to'liq odatdagidek, faqat `print_jobs: []` (replay ham job
yaratmaydi). Keyin kerak bo'lsa — CR2.

## CR6 — kunni o'sha sanada qayta ochish

`POST /api/v1/kitchen/v2/days/{day_id}/reopen` (Idempotency-Key, `days.manage`)

```json
{"expected_version": 3, "reason": "Kun xato bilan yopildi"}
```

→ **200** `day_out` (`status: "OPEN"`, `version: 4`, `reopen_count: 1`). Faqat bugungi sana, filialda boshqa ochiq kun yo'q.
Balans, movementlar, WRITE_OFF / CARRY_OUT (keyingi kunga o'tkazilgani keyingi kunga o'tadi), sotuvlar va Z hisobot —
o'zgarmaydi; yopilish va qayta ochish izi — `kitchen_days.reopen_log`; hodisa `kitchen.day.reopened`.
Xatolar: 404 `DAY_NOT_FOUND`; 409 `DAY_ALREADY_OPEN` (`open_day_id`), `DAY_REOPEN_NOT_TODAY`, `DAY_CARRIED_FORWARD`,
`VERSION_CONFLICT`.

## CR7 — chekda birlik va tarixiy xizmat foizi

PREBILL / SALE_RECEIPT hujjati: qatorda `"unit": "porsiya"` — qatorning birlik snapshot'i (taom buyurtmaga qo'shilgan
paytdagi birlik; katalog keyin o'zgarsa ham CR2 bilan qayta yaratilgan chek eski birlikni chiqaradi; buyurtma qatori
javobida ham `unit`). Fallback: birlik ustunidan (migratsiya `am2e8f9a0b1c`, 2026-11-21) oldingi qatorlarda snapshot yo'q
(`unit: null`) — hujjat yaratilayotgan paytdagi katalog birligi. Birlik bo'sh — `""`. Ildizda
`"service_rate": "12.00"`, `"service_rate_percent": "12.00"` (buyurtmaga muzlagan foiz; foizsiz — `"0.00"`), qo'shimcha
`service_mode`, `self_service`, `cashier_name`. Tarkibli taom qatorida `components`, `base_price`.

## CR8 — desktop yangilanishi

`GET /api/v1/app/version?app=food`:

```json
{"app": "food", "version": "1.0.1", "url": "https://market.mxsoft.uz/api/v1/app/download?app=food", "notes": "…",
 "mandatory": false, "release_id": 12, "sha256": "9f86…0a08", "size_bytes": 52428800,
 "release_url": "https://market.mxsoft.uz/api/v1/app/download?app=food&release_id=12"}
```

`GET /api/v1/app/download?app=food&release_id=12` — aynan shu yozuvning fayli (yo'q / olib qo'yilgan / boshqa dasturniki —
404). `release_id` siz — avvalgidek joriy reliz. `sha256` / `size_bytes` yuklashda (API va panel), ro'yxatga olishda
(ombordagi faylning o'zidan) va qayta joriy qilishda yoziladi; eski relizlarda birinchi so'rovdan keyin fonda to'ladi —
shu orada `null` (mijoz manifest tekshiruviga tayanadi). `url` dagi `http://` — serverning `PUBLIC_BASE_URL` sozlamasiga
bog'liq (o'zgartirilmadi).

## CR9 — hisobot boti uchun faqat o'qish kaliti

`POST /api/v1/kitchen/v2/bot-delegation` (egasi — OWNER roli — o'z JWT si bilan; body ixtiyoriy)

```json
{"client_name": "MX Food Companion Bot", "validity_days": 365}
```

→ **201**

```json
{"company_id": 17, "bot_client_token": "mxb_live_…", "token_id": "del_8f2a1b9c0d1e",
 "expires_at": "2027-11-21T10:00:00", "permissions": ["attendance.report", "branches.list", "catalog.read", "reports.read"],
 "client_name": "MX Food Companion Bot", "allowed_paths": ["…/attendance/sessions", "…/branches", "…/catalog/categories",
 "…/context", "…/menu", "…/reports/summary"]}
```

- Xom kalit faqat shu javobda (bazada SHA-256; API logida yashiriladi). Har chaqiruv — yangi kalit (aylantirish).
- `GET /bot-delegation` — ro'yxat (xom kalitsiz: holat, muddat, oxirgi foydalanish vaqti / IP / soni);
  `DELETE /bot-delegation/{token_id}` — darhol bekor.
- Kalit bilan faqat GET va faqat `allowed_paths`; boshqasi — 403 `DELEGATION_SCOPE`. Egasining hisobi o'chirilsa, roli
  OWNER dan tushirilsa, kompaniyasi o'zgarsa yoki kompaniya bloklansa — kalit o'sha so'rovda bekor (401
  `DELEGATION_REVOKED`, sabab `revoked_reason` da), rol qaytsa ham tirilmaydi. Muddati o'tgan / bekor / noto'g'ri — 401
  `DELEGATION_INVALID`. Har so'rov API logida `actor: {type: "BOT_DELEGATION", token_id, company_id}`.

## CR10 — tarkibli taomlar

**Narxlash modeli (bitta; egasi har taom uchun konfiguratsiyada tanlaydi — dasturchi taxmin qilmaydi):**
`porsiya narxi = asos + Σ (tanlangan miqdor × tarkib narxi)`; asos `base_mode`: CATALOG (taomning o'z katalog narxi) yoki
NONE (0); tarkib narxi `price_mode`: CATALOG (tarkib mahsulotining katalog narxi — ikkinchi narx manbai yo'q) yoki FIXED
(konfiguratsiyada, 0 — bepul, masalan sous). Yarim-yarim garnir — `qty_step: 0.5`, guruh `max_qty: 1`.
§2 dagi savollarga javob shu model bilan beriladi: har taomda egasi o'zi belgilaydi.

Konfiguratsiya: `PUT /catalog/products/{id}/composition` (`prices.manage`)

```json
{"expected_version": 0, "base_mode": "NONE", "groups": [
  {"name": "Garnir", "required": true, "min_qty": "1", "max_qty": "1", "options": [
     {"product_id": 201, "qty_step": "0.5", "max_qty": "1", "default_qty": "1"},
     {"product_id": 202, "qty_step": "0.5", "max_qty": "1"}]},
  {"name": "Kotlet", "required": true, "min_qty": "1", "max_qty": "3", "options": [
     {"product_id": 203, "min_qty": "1", "max_qty": "3", "default_qty": "1"}]},
  {"name": "Sous", "options": [{"product_id": 204, "price_mode": "FIXED", "price": "0", "max_qty": "1"}]}]}
```

→ konfiguratsiya + `configuration_version`, `price_from`, har variant `id`, `unit`, `unit_price`. O'zgartirishda guruh /
variant `id` sini yuboring (yo'q bo'lganlari nofaol bo'ladi, o'chirilmaydi). `GET …/composition` — o'qish.
**Birinchi bosqich: tarkibli taom bitta bo'limda tayyorlanadi** (tarkib boshqa bo'limniki bo'lsa 400 `COMPOSITION_INVALID`).

Menyu: `GET /menu?include_composite=true` → `"price_kind": "FROM"`, `"price": "13000.00"` (boshlang'ich narx),
`"composite": {"configuration_version": 1, "base_mode": "NONE", "price_from": "13000.00"}`. Parametrsiz — tarkibli taom
**berilmaydi** (eski klient noto'g'ri sotmasin).

Quote (hech narsa yozmaydi): `POST /menu/quote` (savat) yoki `POST /orders/{id}/quote-items`

```json
{"product_id": 100, "quantity": "2", "configuration_version": 1, "selections": [
  {"option_id": 11, "quantity": "0.5"}, {"option_id": 12, "quantity": "0.5"},
  {"option_id": 21, "quantity": "3"}, {"option_id": 31, "quantity": "1"}]}
```

→ `unit_price`, `total`, `base_price`, `components[]` (nom, birlik, `per_unit_quantity`, `quantity` = × porsiya,
`unit_price`, `amount`, `total`), `availability[]` (FINITE: kerak / bor), `valid`, `errors[]` (`code` + `group_id` /
`option_id`).

Buyurtma: `POST /orders/{id}/items` qatorida `selections`, `configuration_version`, `expected_unit_price` (quote'dagi
`unit_price`). Reviziya o'zgargan — 409 `CONFIGURATION_CHANGED`, narx — 409 `PRICE_CHANGED` (ikkalasida `details.quote` —
foydalanuvchiga qayta tasdiq uchun); tanlov xatosi — 400 (`SELECTION_REQUIRED`, `OPTION_INVALID`, `QTY_STEP_INVALID`,
`SELECTION_OUT_OF_RANGE`, `OPTION_PRICE_MISSING`); quote maydonlari yo'q — 400 `QUOTE_REQUIRED`; oddiy taomga
`selections` — 400 `SELECTIONS_NOT_ALLOWED`.

Qoldiq (narxlashdagi `base_mode` dan mustaqil): tarkibli taom yig'iladi — porsiya FAQAT tanlangan tarkiblardan kamayadi;
asosiy taom (Bishteks) porsiya hisobiga tushmaydi (qatorda `availability_mode: "COMPONENTS"`) va FINITE bo'la olmaydi —
konfiguratsiyani yoqishda (`COMPOSITION_INVALID`, problem `COMPOSITE_MAIN_FINITE`), faol tarkibli taomni FINITE qilishda va
oldin saqlangan shunday holatda quote / yuborishda (400 `COMPOSITE_MAIN_FINITE`) rad; mavjud qoldiqlarga tegilmaydi.
Har tarkib — o'z mahsuloti (FINITE — cheklangan, ON_DEMAND — tarix); sarf = qator miqdori × porsiya miqdori
(2 × 3 = 6 kotlet, 2 × 0.5 = 1 guruch). Yuborishda RESERVE (bitta tranzaksiya, yetmasa butun yuborish rad), berishda CONSUME, bekorda RELEASE /
WASTE. Tarkibli taom RESTOCK qilinmaydi (400 `DISPOSITION_INVALID`); alohida tarkibni qaytarish qo'llanmaydi — butun porsiya.
Sotuvga faqat asosiy taom bitta qator bo'lib tushadi (tushum bir marta); hisobotda `composites` (taom soni / qiymati va
tarkib sarfi — sotuv sifatida qo'shilmaydi). Ticket hujjatida tarkib narxsiz, chekda narxi bilan.

## CR11 — kassirning stolli o'ziga xizmat sotuvi

Sozlama `PATCH /settings` `{"self_service": {"enabled": true, "service_charge": false}}` (standart ikkalasi `false`).

`POST /orders` `{"external_id": "…", "place_id": 7, "service_mode": "SELF_SERVICE"}` — huquq `orders.self_service`
(CASHIER, MANAGER, OWNER). Xatolar: 409 `SELF_SERVICE_DISABLED`, 400 `PLACE_REQUIRED`, 400 `WAITER_NOT_ALLOWED`; band /
bronli stol — mavjud 409 `PLACE_OCCUPIED` / `RESERVATION_PRESENT`; oddiy buyurtma raqami bilan — 409 `EXTERNAL_ID_TAKEN`.

- **Sarf bosqichi:** `POST /orders/{id}/items` — ticket ham, oshxona chopi ham YARATILMAYDI; qator darhol «berilgan»,
  porsiya shu tranzaksiyada **bir marta** sarflanadi (RESERVE + CONSUME). To'lov xatosi taom faktini yo'qotmaydi — buyurtma
  UNPAID qoladi, sarf yozilgan. To'lovgacha xato kiritilgan taom — `POST /orders/{id}/returns` (NO_RESTOCK / WASTE; RESTOCK
  faqat `returnable_to_stock` taomda).
- **Xizmat haqi / komissiya:** narx siyosati hisob OCHILGANDA muzlaydi; komissiya 0; xizmat haqi faqat
  `self_service.service_charge: true` bo'lsa (egasining qarori kutiladi — standart: olinmaydi).
- **To'lov va chek:** mavjud settle (smena, kassa, aralash to'lov, `print_receipt`); bitta sotuv va bitta SALE_RECEIPT
  (`self_service: true`, ofitsiant nomi bo'sh, `cashier_name`). Chek chiqmasa — CR2.
- **Release:** alohida, mavjud `POST /orders/{id}/release` (to'lanmagan — 409 `ORDER_UNPAID`); qayta CONSUME qilmaydi.
  To'langan + release xatosi — faqat release takrorlanadi.
- **Hisobot:** `GET /reports/summary` → `service_modes[]` (STANDARD / SELF_SERVICE: soni, tushum, xizmat haqi, qaytarish);
  ofitsiant statistikasi oshmaydi.

---

## Ochiq biznes savollari (egasi bilan kelishiladi — server standart qiymatlari)

1. CR11: o'ziga xizmatda xizmat haqi — standart **olinmaydi** (`self_service.service_charge: false`).
2. CR10: tarkibli taom bitta bo'limda — turli bo'limli tarkib keyingi bosqich.
3. CR6: faqat bugungi sana; WRITE_OFF / CARRY_OUT qaytarilmaydi (kerak bo'lsa — kirim / tuzatish sabab bilan).
4. CR9: kalit muddati standart 365 kun; aylantirish — yangi kalit + eskisini bekor qilish.
