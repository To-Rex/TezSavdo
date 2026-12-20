# Kitchen v2 — restoran kontrakti (`/api/v1/kitchen/v2`)

**Nima:** oshxona/restoran uchun to'liq API (spec: `docs/Specification/MX-Food-Kitchen-API-Specification-v1.md`, 85 endpoint;
v2 tuzatishlari — `…-v2.md`, holati §5)
— qavat → hudud → xizmat joyi (stol/xona/so'ri), bron va seating, oshxona bo'limlari va kunlik porsiya ledgeri, buyurtma
(moliya / oshxona / bandlik — **uch mustaqil holat**), ticketlar va **miqdor bucketlari** (qisman tayyorlash), hisobni yopish
(→ **oddiy sotuv**), qaytarish, GPS davomat, Windows print agent, taom rasmlari.

**Magazin uchun hech narsa o'zgarmaydi:** alohida prefiks, alohida `kitchen_*` jadvallar (mavjud to'rt v1 jadval faqat
ixtiyoriy ustunlar bilan kengaygan), alohida xato formati (`V2Error`) — retail endpointlar, kassa va 1C kontraktlari
avvalgidek. V1 oshxona API (`/api/v1/kitchen`, `docs/KITCHEN.md`) ham ishlayveradi; v2 buyurtmasi (`workflow_version=2`)
v1 yo'llari bilan o'zgartirilmaydi (409 `WORKFLOW_VERSION_MISMATCH`), ikkala yo'l stol bandligini bir-biridan ko'radi.

Kod: `apps/kitchen/v2/` — `transport.py` (kontekst, ruxsatlar, Decimal, vaqt, cursor, versiya, Idempotency-Key, hodisalar),
`errors.py`, `models.py`, `schemas.py`, `places.py`, `days.py`, `orders.py`, `printing.py`, `routes_core.py`, `routes_places.py`,
`routes_stations.py`, `routes_days.py`, `routes_orders.py`, `routes_attendance.py`, `routes_print.py`, `routes_images.py`,
`router.py`, `finance.py` (to'lovdan keyingi qaytarish/reversal hisob-kitobi), `pricing.py` (chegirma, xizmat haqi, komissiya),
`routes_settings.py` (sozlamalar, restoran hisoboti), `routes_catalog.py` (v2 katalog/mijoz yozuvlari, filial narxi, menyu),
`composition.py` + `routes_composition.py` (tarkibli taomlar, quote — §6.5), `delegation.py` + `delegation_models.py` +
`routes_delegation.py` (hisobot boti kaliti — §6.7).
Migratsiyalar `oo9f5a6b7c8d`, `pp0a6b7c8d9e`, `qq1b7c8d9e0f`, `rr2c8d9e0f1a`, `al1d7e8f9a0b`, `am2e8f9a0b1c` (§6)
(+ runtime kafolati `RUNTIME_TABLE_ORDER`, `RUNTIME_COLUMNS`). Testlar: `tests/test_kitchen_v2_*.py` (real PostgreSQL).

## 1. Transport kontrakti

- **Auth** — mavjud Bearer token (xodim). Rollar: `UserType` → v2 roli: SUPERADMIN/ADMIN/CEO → **OWNER**, MANAGER, CASHIER,
  **WAITER**, **COOK** (yangi turlar), WAREHOUSE → **STOREKEEPER**. Boshqa tur — 403 `ROLE_NOT_ALLOWED`. Ruxsatlar
  `transport.PERMISSIONS` (E01 `permissions[]` da qaytadi).
- **Filial.** Xodim o'z filialida ishlaydi (`users.branch_id`; bo'sh — 403 `BRANCH_ASSIGNMENT_REQUIRED`; boshqa filial id —
  404). OWNER har so'rovda `branch_id` (query yoki body) beradi — 400 `BRANCH_REQUIRED`. Boshqa filial/tenant ma'lumoti
  xatoda chiqmaydi (404).
- **Idempotency-Key** — har mutatsiyada majburiy (UUID, 8–100 belgi). Scope: tenant + filial + aktor + method + path + kalit.
  Bir xil kalit + bir xil body → birinchi javob (`Idempotency-Replayed: true`, `X-Operation-Id`); boshqa body — 409
  `IDEMPOTENCY_PAYLOAD_MISMATCH`; tugamagan — 409 `OPERATION_IN_PROGRESS` (`Retry-After`). Xato javobi ham saqlanadi va
  replay'da o'sha xato qaytadi. Domen yozuvi, hodisalar va idempotency yozuvi **bitta tranzaksiyada**. `GET /operations/lookup`.
- **expected_version** — har o'zgartirishda joriy versiya; mos kelmasa 409 `VERSION_CONFLICT` `{current_version}`.
  Yangi yozuv versiyasi 1 (taom sozlamasi, chop yo'nalishi, davomat policy — birinchi yozuvda `expected_version: 0`).
- **Xato formati:** `{"error": {"code", "message" (o'zbekcha), "details", "retryable"}, "request_id"}`. 400 biznes
  validatsiya, 401 token, 403 ruxsat, 404 yo'q/boshqa filial, 409 konflikt, 413/415 rasm, 422 sxema (`extra="forbid"` —
  noma'lum kalit rad), 503 ombor.
- **Pul** — string, 2 kasr (`"45000.00"`); **miqdor** — string, 3 kasr (`"2.500"`). Vaqt — RFC3339 offset bilan (filial
  vaqti, `KITCHEN_TZ`, standart Asia/Tashkent). Sahifalash — `items` + `next_cursor` (base64 `id:N`, `limit` 1–100/500).
- **Hodisalar** — `GET /events?cursor=` (outbox, tranzaksiya ichida yozilgan) + jonli signal: `WSS /kitchen/v2/ws?branch_id=&cursor=` (filtrlangan, replay'li; docs/REALTIME.md «Kitchen v2 WebSocket»; 2026-11-10 — javobda `resource_type`, `invalidate`, `payload`, kassir uchun `sale.changed`/`customer.balance.changed`/`sales_station.changed`/`cashbox.changed`). Server
  filtrlaydi: o'z filiali; COOK — o'z bo'limlari hodisalari va bo'limsiz `ticket.changed` / `kitchen.item.ready` /
  `availability.changed` / `kitchen.day.closed` / `layout.changed` (boshqa bo'lim buyurtmasi `order.changed`, bandlik, bron,
  chop — yo'q); WAITER — faqat o'ziga yo'naltirilgan `kitchen.item.ready`.

## 2. Endpointlar

Barcha manzillar `/api/v1/kitchen/v2` ostida. Ruxsat — rol bo'yicha (`PERMISSIONS`); «xodim» — har qanday v2 roli.

| # | Metod va yo'l | Nima | Ruxsat |
|---|---|---|---|
| E01 | `GET /context` | Rol, filial, ruxsatlar, bo'limlar, vaqt zonasi, pul formati | xodim |
| E02 | `GET /branches` | Egasi uchun kompaniya filiallari | OWNER |
| E03 | `GET /operations/lookup?idempotency_key=` | Amal natijasi (operation_id, status, resurs) | xodim |
| E04–E06 | `GET/POST /floors`, `PATCH /floors/{id}` | Qavatlar (deaktivatsiya — faol hududi bo'lsa 409) | manager+ |
| E07–E09 | `GET/POST /halls`, `PATCH /halls/{id}` | Hududlar (zal) — `floor_id` ixtiyoriy | manager+ |
| E10–E11 | `POST /places`, `PATCH /places/{id}` | Xizmat joyi: `place_type` TABLE/ROOM/SUPA, `seats`; band/bronli joy strukturaviy o'zgarmaydi | manager+ |
| — | `GET /places`, `GET /places/{id}` | Joylar ro'yxati (`floor_id`, `hall_id`, `include_inactive` — boshqaruv huquqi bilan) va versiyali o'qish (nofaol joyni qayta faollashtirish uchun) — spec v2 U02 | xodim |
| E12 | `GET /map` | Filtrlangan xarita: FREE/BUSY/RESERVED, `counts`, buyurtma qisqacha, joriy/keyingi bron. Tartib va cursor bitta kalit — (qavat, hudud, joy tartibi, id); cursor filtrga bog'langan | xodim |
| E13–E16 | `GET/POST /reservations`, `PATCH /reservations/{id}`, `POST …/cancel` | Bron: `[starts_at, estimated_ends_at)` kesishuvi 409 `RESERVATION_CONFLICT` | waiter/manager+ |
| E17 | `POST /reservations/{id}/seat` | Bronni o'tirtirish: SEATED + seating + buyurtma (`order_external_id`) | orders.open |
| E18–E22 | `GET/POST /stations`, `PATCH /stations/{id}`, `GET/PUT /stations/{id}/members` | Oshxona bo'limlari (yaratish — OWNER), a'zolar — shu filial COOK'lari; `members_version` (ro'yxatda va a'zolar javobida) — PUT `expected_version`i | manager+ |
| E23–E24 | `GET /products/kitchen-settings`, `PUT /products/{id}/kitchen-settings` | Taom: bo'lim, `qty_step`, FINITE/ON_DEMAND, `returnable_to_stock` | manager+ |
| E25–E32 | `GET /days/current`, `POST /days`, `GET /days/{id}/availability`, `POST …/receipts`, `POST …/adjustments`, `GET …/movements`, `GET …/close-preview`, `POST …/close` | Oshxona kuni (filialda bitta OPEN; yarim tunda avtomatik yopilmaydi), porsiya ledgeri, yopish (blockerlar, WRITE_OFF tasdig'i; carry-forward yoqilgan kunda CARRY_OUT → keyingi kun ochilganda CARRY_IN, `carried_in`) | days.* |
| E33 | `POST /orders` | Buyurtma ochish: `external_id` idempotent (takror — 200), `place_id` → seating (band 409 `PLACE_OCCUPIED`; joriy bron 409 `RESERVATION_PRESENT` → `reservation_id` bilan), `place_id: null` — stolsiz | orders.open |
| E34–E35 | `GET /orders/{id}`, `GET /orders/by-external/{external_id}` | Tafsilot (+ `tickets`, `returns` (`kind` RETURN/REVERSAL), `refund_status`); WAITER faqat o'zinikini (403 `ORDER_NOT_ASSIGNED`); COOK — moliyasiz, faqat o'z bo'limi (va bo'limsiz) qatorlari/ticketlari, boshqa bo'lim buyurtmasi 404 | orders.read |
| E36 | `POST /orders/{id}/items` | Taom yuborish: narx **serverdan** (filial → kompaniya → umumiy; 400 `PRICE_MISSING`), `qty_step`, FINITE → RESERVE (409 `KITCHEN_DAY_NOT_OPEN` / `INSUFFICIENT_AVAILABLE` — butun partiya rad), yangi `course`, bo'lim bo'yicha ticketlar, `client_line_id` takror — qayta yaratilmaydi (409 `LINE_PAYLOAD_MISMATCH`), to'langan — 409 `ORDER_PAID`; kassir — faqat stolsiz buyurtmaga | orders.send |
| E37 | `POST /orders/{id}/assign-waiter` | Ofitsiant almashtirish (sabab bilan) | manager+ |
| — | `POST /orders/{id}/discount` | Chegirma: `amount` yoki `percent` (OWNER/MANAGER, to'lovgacha), qatorlarga aniq taqsimlanadi — spec v2 U08 | manager+ |
| — | `GET/PATCH /settings` | Xizmat haqi, ofitsiant komissiyasi (alohida, standart o'chiq), carry-forward — spec v2 U08/U13 | xodim / manager+ |
| — | `GET /reports/summary?date_from&date_to&timezone` | Restoran hisoboti: sotuv, chegirma, xizmat haqi, qaytarish, qarz oqimi va davr oxiridagi qoldiq (faqat shu filial oshxona buyurtmalari — `debt_ledger`; hisoblarda `debt_collected`), komissiya (ofitsiantlar kesimida), hisoblar alohida; storno qilingan sotuv va bekor qilingan qaytarish kirmaydi — §6.9 | manager+ |
| E38 | `GET /queue` | Ticket navbati (FIFO), `status=ACTIVE|PENDING|READY|COMPLETED|ALL`, `station_id`; COOK — o'z bo'limlari | queue.read |
| E39–E40 | `POST /tickets/{id}/claim`, `POST /tickets/{id}/reassign` | Claim (409 `TICKET_ALREADY_CLAIMED`), menejer qayta biriktirish (`cook_id: null` — bo'shatish) | cook / manager+ |
| E41–E42 | `POST /tickets/{id}/start`, `POST /tickets/{id}/ready` | WAITING→PREPARING, PREPARING→READY (qator va miqdor bo'yicha, qisman); `ready` — `kitchen.item.ready` ofitsiantga | tickets.start_ready |
| E43 | `POST /orders/{id}/handover` | READY→HANDED, ledger CONSUME; kassir — faqat stolsiz buyurtmada | kitchen.handover |
| E44 | `POST /orders/{id}/items/{item_id}/cancel` | WAITING→RELEASE; PREPARING/READY→WASTE yoki RESTOCK (returnable); to'langan — 409 `USE_RETURN_FLOW` (berilgani E45, berilmagani reversals) | orders.cancel_item |
| E45 | `POST /orders/{id}/returns` | HANDED qatordan qaytarish (RESTOCK / WASTE / NO_RESTOCK; RELEASE — 400): UNPAID — hisob kamayadi; PAID — `SaleReturn` **qarz-birinchi** (faqat SHU sotuvning qolgan qarzi — `debt_ledger`), qolgan pul `refund_allocations` (400 `REFUND_ALLOCATION_REQUIRED`, hisob bo'yicha shu sotuvga tushgan + shu sotuv uchun undirilgandan oshsa 400 `REFUND_ACCOUNT_LIMIT`); javobda `debt_outstanding`; retail omborga faqat RESTOCK qaytadi | return.prepaid / return.postpaid |
| — | `POST /orders/{id}/reversals` | **To'langan, lekin berilmagan** qism (spec v2 U05): WAITING→RELEASE, PREPARING/READY→WASTE/RESTOCK, pul qarz-birinchi (shu sotuv hujjati) + `refund_allocations` (`payment_account_id` = kassa; hisob chegarasi), `refund_status`, `debt_outstanding`; UNPAID — 409 `USE_CANCEL_FLOW` | CASHIER / manager+ |
| E46 | `POST /orders/{id}/settle` | Hisob: Σ payments = hisob (400 `PAYMENTS_MISMATCH`), DEBT → mijoz (telefonli) + `debt_due_date` (limit yo'q), **ochiq smena** (`pos_station_id` yoki kassir egallagan / yagona ochiq nuqta; 409 `SHIFT_REQUIRED` / `SHIFT_CLOSED` / `SHIFT_NOT_YOURS`, begona 404 `SHIFT_NOT_FOUND`), kassa shu filialniki (400 `PAYMENT_ACCOUNT_INVALID`), begona sotuv raqami 409 `SALE_EXTERNAL_ID_TAKEN` → `create_sale_idempotent` (ombor, qarz, fiskal, 1C, kashbek — magazin bilan bir xil), moliya PAID, SALE_RECEIPT job | orders.settle |
| E47 | `POST /orders/{id}/release` | Joyni bo'shatish (`customer_departed: true`): to'lanmagan 409 `ORDER_UNPAID` (hech narsa berilmagan va hisob 0 — CANCELLED). Tugallanmagan taom (waiting / preparing / ready > 0): hisob **to'lanmagan** — 409 `UNFINISHED_ITEMS`; hisob **PAID** — qolgan porsiyalar shu so'rovda «berildi» ga o'tadi (kunlik porsiya `handover` dagidek CONSUME, ticketlar COMPLETED, har ticketga `ticket.changed` `{auto_served: true}`), javobda va `order.changed` da `auto_served: [{item_id, quantity}]` (odatda `[]`). Buyurtma CLOSED, joy FREE/RESERVED | places.release |
| E48 | `POST /orders/{id}/prebill` | Oldindan hisob chop so'rovi (filial PREBILL yo'nalishi shart — 409 `PRINT_ROUTING_MISSING`) | prebill.request |
| E49–E50 | `GET /orders`, `GET /tickets/{id}` | Ro'yxat (status, moliya, oshxona, joy, ofitsiant, `since`), ticket tafsiloti | orders.read / tickets.read |
| E51–E52 | `GET /attendance/policy`, `PUT /platform/branches/{id}/attendance-policy` | GPS qoida: platform (SUPERADMIN) yozadi; yo'q bo'lsa filialning xaritadagi nuqtasi standart radius 150 m bilan (version 0); hech biri yo'q — 409 `ATTENDANCE_POLICY_MISSING` | xodim / platform |
| E53–E55 | `POST /attendance/challenges`, `POST /attendance/start`, `POST /attendance/end` | Bir martalik challenge (60 s, user+filial+qurilma+amal); start/end: 409 `GPS_MOCKED` / `GPS_LOW_ACCURACY` / `GPS_CLOCK_SKEW` / `GPS_STALE` / `GPS_OUTSIDE` / `CHALLENGE_*` / `ATTENDANCE_ALREADY_OPEN` | xodim (end — egasi) |
| E56–E58 | `GET /attendance/me`, `GET /attendance/sessions`, `POST /attendance/sessions/{id}/corrections` | O'z davomati; hisobot; sababli tuzatish (`effective_*`, CORRECTED, GPS-verified emas, kesishuv 409) | xodim / manager+ |
| E59–E63 | `POST /print/pairing-codes`, `POST /print/agents/pair`, `POST /print/agents/{id}/renew`, `…/revoke`, `…/heartbeat`, `GET /print/agents` | Agent ulash: 8 raqamli kod (5 daqiqa, bir martalik) → token (`X-Print-Agent-Token`, 7 kun, rotatsiya; eski token 10 daqiqa grace, `Idempotency-Key` bilan renew takrori o'sha tokenni qaytaradi); bir filial + `device_id` faol agent bo'lsa pairing o'sha agentga token beradi; `GET /print/agents` da `pending_jobs`, tokeni tugagan — `EXPIRED`; revoke — SENDING → UNKNOWN | print.manage / AGENT |
| E64–E66 | `GET/POST /print/printers`, `PATCH /print/printers/{id}` | Printer: NETWORK (address+port) yoki WINDOWS_QUEUE (queue_name); `paper_width_mm` 58/76/80; nofaol → PENDING joblar BLOCKED; `PATCH` `agent_id` — shu filialning faol agentiga ko'chirish (printer id/yo'nalish joyida, PENDING yangi agentga, UNKNOWN joyida); kenglik o'zgarsa PENDING/BLOCKED hujjat yangi kenglikda qayta yaratiladi | print.manage |
| E67–E68 | `PUT/GET /stations/{id}/print-routing` | Bo'lim → KITCHEN_TICKET printeri, `copies` 1..3 (`enabled=false` — faqat telefon); `KITCHEN_CANCEL` alohida yo'nalish bo'lmasa shu printerga chiqadi | print.manage |
| — | `PUT/GET /print/routing/{PREBILL|SALE_RECEIPT|KITCHEN_TICKET|KITCHEN_CANCEL}` | Filial hujjat yo'nalishi (spec'da yo'q — E46/E48 uchun kerak) | print.manage |
| E69–E70 | `GET /print/jobs`, `GET /print/jobs/{id}` | Navbat/holat: PENDING, LEASED, SENDING, SENT, FAILED, UNKNOWN, BLOCKED, DISMISSED; WAITER — o'z so'rovlari | print.jobs.read |
| E71–E75 | `POST /print/agents/{id}/claims`, `GET /print/jobs/{id}/document` (`X-Print-Lease`), `POST …/lease-renew`, `…/begin`, `…/result` | Agent: FIFO claim (lease 30 s, fencing token — eskirgan 409 `LEASE_LOST`), o'zgarmas hujjat (+ SHA-256), begin (SHA mos), natija SENT / FAILED (3 urinishgacha avtomatik PENDING) / UNKNOWN; xato maydoni `error_code` (1–200 belgi) yoki eski `error` (1–64 belgi) | AGENT |
| E76–E77 | `POST /print/jobs/{id}/resolve`, `POST /print/jobs/{id}/copies` | Menejer: CONFIRM_PRINTED / AUTHORIZE_RETRY / **DISMISS** (majburiy sabab; PENDING/BLOCKED/UNKNOWN → DISMISSED, tarix saqlanadi); sababli COPY (`copy_of`, hozirgi kenglikda) | print.manage |
| E78–E80 | `POST /images/uploads`, `PUT /images/uploads/{upload_id}/content`, `POST /images/uploads/{upload_id}/complete` | Rasm sessiyasi (JPEG/PNG/WebP ≤10 MiB) → xom baytlar **serverga** (o'sha Bearer) → tekshiruv (409 `IMAGE_CHECKSUM_MISMATCH`, 415 `IMAGE_TYPE_INVALID`, 413) va qayta ishlash (EXIF strip, WEBP large+thumb) — READY | images.manage |
| E81 | `GET /images/{id}` | Holat, o'lcham, **imzolangan** ko'rish URLlari (15 daqiqa; `GET /images/{id}/content?…&sig=`) | catalog.read |
| E82–E84 | `PUT/GET/DELETE /products/{id}/image` | Taomga biriktirish (READY rasm; tovarning standart rasmi ham yangilanadi — mijoz ilovasi/admin bitta rasmni ko'radi), o'qish, ajratish (body bilan DELETE) | images.manage / catalog.read |
| E85 | `DELETE /images/{id}` | Ishlatilmayotgan rasmni o'chirish (biriktirilgan — 409 `IMAGE_IN_USE`), 204 | images.manage |
| — | `GET /catalog/categories`, `GET …/by-external/{external_id}`, `POST /catalog/categories`, `PATCH /catalog/categories/{id}` | Kategoriya (mavjud `product_categories`): `external_id` idempotent, versiya `updated_at` dan, umumiy — 403 `GLOBAL_READONLY` — spec v2 U11 | catalog.read / catalog.manage |
| — | `GET /catalog/products/by-external/{external_id}`, `POST /catalog/products`, `PATCH /catalog/products/{id}` | Tovar/taom (mavjud `products`, kompaniya tovari) — U11 | catalog.read / catalog.manage (OWNER, MANAGER, STOREKEEPER) |
| — | `GET/PUT /catalog/products/{id}/price`, `GET …/price-history` | Filial narxi — versiyali (v1/1C narx yozuvi bilan to'qnashuv 409), tarix — U11 | catalog.read / prices.manage |
| — | `GET /menu` | Menyu proyeksiyasi: narx, bo'lim, qadam, FINITE mavjudligi, rasm (imzolangan thumbnail yoki tovar rasmi) — bitta so'rov — U14 | catalog.read |
| — | `GET /customers/by-external/{external_id}`, `POST /customers`, `PATCH /customers/{id}` | Mijoz (mavjud `customers`): `external_id` idempotent, telefon normallashtiriladi (dublikat dalili emas), qarz limiti yo'q; yaratish — CASHIER ham, tahrir — menejer/egasi — U11 | customers.* |
| CR2 | `POST /sales/{sale_id}/receipt-jobs` | Yopilgan sotuvga chek ishi (saqlangan snapshot'dan; bor bo'lsa o'sha — 200 `created:false`, yo'q — 201) — §6.1 | print.manage |
| CR3 | `PUT/GET /print/routing/KITCHEN_TICKET` | Bo'limsiz taom ticketi chiqadigan filial printeri — §6.2 | print.manage |
| CR6 | `POST /days/{id}/reopen` | Xato yopilgan kunni o'sha sanada qayta ochish — §6.4 | days.manage |
| CR10 | `GET/PUT /catalog/products/{id}/composition`, `POST /menu/quote`, `POST /orders/{id}/quote-items` | Tarkibli taom konfiguratsiyasi va narxni oldindan hisoblash (hech narsa yozmaydi) — §6.5 | catalog.read / prices.manage |
| CR9 | `POST/GET /bot-delegation`, `DELETE /bot-delegation/{token_id}` | Hisobot boti uchun faqat o'qish kaliti (`mxb_live_…`) — §6.7 | OWNER (JWT) |
| — | `GET /days?status=&limit=&cursor=` | Oshxona kunlari tarixi (yangisi oldin) — yopilgan kunni yangi sessiyada topish — §6.8 | days.read |
| — | `GET /company-profile` | O'z kompaniyasi: faqat `id`, `name`, `logo_url` (menyu / bot uchun) — §6.8 | catalog.read |
| — | `GET /reports/top-products?date_from&date_to&timezone&limit&sort` | Eng ko'p sotilgan taomlar (sotuv − qaytarish, NET) — §6.8 | reports.read |

## 2.1 Admin panel

`/retail-admin/kitchen…` (bo'lim `kitchen`, navigatsiyada «Oshxona» guruhi — har biri alohida sahifa): xonalar va stollar (joy turi, bugungi bronlar), qavatlar, buyurtmalar (v1 va v2,
v2 holatlari/ticketlari/qaytarishlari, «Joyni bo'shatish»), bronlar, bo'limlar va taom sozlamalari, oshxona kuni (ochish, kirim,
tuzatish, yopish), davomat (hisobot, tuzatish, GPS qoidasi), chop (ulash kodi, agentlar, printerlar, yo'nalish, navbat),
**restoran hisoboti** (`/kitchen/report`) va **sozlamalar** (`/kitchen/settings` — xizmat haqi, ofitsiant komissiyasi, carry-forward).
Kod: `apps/retail_admin/kitchen_v2_pages.py` (yangi sahifalar), `kitchen_pages.py` (v1 sahifalar v2 maydonlari bilan).
**Yozish v2 API funksiyalari orqali** (`_v2()` ko'prigi: sun'iy so'rov + Idempotency-Key) — ruxsat, `expected_version`,
hodisalar API bilan bir xil; admin paneldan xona/joy o'zgarsa ham `layout.changed` hodisasi yoziladi. Rasm sessiyalari (E78–E85)
admin panelda alohida yo'q — tovar rasmi mavjud «Tovarlar» sahifasidan yuklanadi (bitta rasm o'rni).

## 3. Majburiy invariantlar

- **Uch holat.** `financial_status` UNPAID → PAID | CANCELLED; `kitchen_status` bucketlardan hisoblanadi (PENDING, IN_PROGRESS,
  READY, COMPLETED, CANCELLED); `occupancy_status` OCCUPIED → RELEASED | NOT_APPLICABLE. `status` CLOSED — faqat uchchalasi
  tugaganda. To'lov taom berishni to'xtatmaydi; release to'lovsiz bo'lmaydi.
- **To'langan hisobni bo'shatish oshxonani yakunlaydi.** Oshpaz ko'pincha chop etilgan chekka qarab ishlaydi va ilovada
  bosqichlarni bosmaydi; kassir va ofitsiantda esa `tickets.start_ready` / stol uchun `kitchen.handover` huquqi yo'q. Shu sababli
  PAID buyurtmada release ochiq porsiyalarni o'zi yopadi (`routes_orders._serve_remaining`). To'lanmagan hisobda bu hech qachon
  bo'lmaydi: to'langan buyurtmaga taom qo'shilmaydi (409 `ORDER_PAID`), demak yopilayotgan har porsiya uchun pul olingan.
- **Bucketlar.** `quantity = waiting + preparing + ready + handed + cancelled`; qaytarish `returned_qty ≤ handed`.
  start W→P, ready P→R, handover R→H, cancel {W|P|R}→cancelled. Bucketdan ko'p so'rov — 409 `QTY_EXCEEDS_BUCKET`.
  Hisob: to'lovgacha `(quantity − cancelled − returned) × narx`; PAID'da summa muzlaydi, qaytarish `SaleReturn` orqali.
- **Ledger ≠ ombor.** Porsiya ledgeri (kunlik) retail ombor/1C'dan ajralgan: send RESERVE, handover CONSUME, bekor RELEASE/WASTE,
  qaytarish RESTOCK, kun yopish WRITE_OFF. Sotuv (`settle`) omborni `create_sale_idempotent` orqali **bir marta** yechadi,
  porsiya uchun qayta yechilmaydi. ON_DEMAND taomda limit yo'q (available null), harakat tarixi yuritiladi.
- **Narx serverdan** (`effective_prices`): filial → kompaniya → umumiy; narxsiz taom yuborilmaydi.
- **Parallel seating.** Bitta joyda bitta OCCUPIED seating — DB qisman unikal indeks; yutqazgan 409 `PLACE_OCCUPIED`.
  V1 OPEN buyurtma ham joyni band qiladi.
- **Settle = oddiy sotuv** (`KS-<external_id>` yoki `sale_external_id`): qoldiq, mijoz qarzi (`debt_amount`, telefonli mijoz,
  muddat), fiskal, 1C navbati, kashbek (`accrue_after_sale`) — magazin yo'li bilan bir xil. PAID'dan keyin qaytarish —
  `create_return_idempotent` aniq rejimda: qarz-birinchi (`debt_amount`), qolgani `refund_allocations` (kassa) — yig'indi
  teng bo'lishi shart.
- **Qarz ledgeri (sotuv hujjati kesimi)** — `apps/kitchen/v2/debt_ledger.py` (review 2026-11-01 R1–R3). `customer_transactions`
  jurnali vaqt tartibida qayta o'ynatiladi: `SALE` − sotuv paytidagi `POS to'lov` = hujjat qarzi (POS to'lovi hovuz
  biriktirilishidan OLDIN ayiriladi — B03, 2026-11-07; undirish hisobi `payment_type` → kassa turi → `UNKNOWN`, CASH deb
  taxmin qilinmaydi — B02, `docs/MX_FOOD_BACKEND.md` 5-bo'lim); `PAYMENT` — `sale_id` bilan
  o'sha hujjatga, aks holda FIFO (avval to'lov kassasining filialidagi hujjatlar, keyin qolganlari), ortig'i oldindan to'lov
  hovuzi; `RETURN`/`BONUS`/musbat `CORRECTION` — pulsiz kamaytirish. Har hujjat: `issued − reduced − Σcollections = outstanding`;
  undirish bo'laklari hisob (to'lov turi, kassa) va vaqt bilan. Yangi jadval yo'q, hech narsa yozilmaydi — kassa/1C/admin
  yo'llari o'zgarmagan. Qaytarish/reversal shu hujjat qoldig'idan ayiradi, hisob chegarasi shu hujjat undirishlarini qo'shadi,
  filial hisoboti faqat shu filial oshxona hujjatlarini yig'adi (`debt_collected` hisob kesimida ham).
- **Qisman qaytarish yaxlitlashi (R5)** — kumulyativ: `q2(total × (qaytarilgan + q) / settled) − avval qaytarilgan`, har qadam
  0 ≤ summa ≤ qolgan qiymat; oxirgi qism qolganini oladi (0.02 / 4 dona → 0.01, 0.00, 0.01, 0.00 = 0.02).
- **Davomat.** Vaqt serverdan; challenge bir martalik; tuzatish asl GPS/vaqtni o'zgartirmaydi (CORRECTED, `gps_verified=false`).
- **Chop.** Ticketda narx yo'q; PREBILL/SALE_RECEIPT da qatorlar (`quantity`, `unit_price`, `amount`, `returned_quantity`,
  `strike_through`) va `totals` (subtotal, discount, service, total, paid, debt). Job (printer, hujjat turi, manba, versiya)
  bo'yicha unikal — outbox qayta yetkazsa dublikat yo'q. Printer yo'q bo'lsa ticket telefonda, oshxona bloklanmaydi.

## 4. Spec'dan farqlar (adapterlar)

- **E52** «platform web auth» — bu tizimda SUPERADMIN (platform) hisobi; kompaniya egasi/menejeri 403 `PLATFORM_ONLY`.
  Kompaniya o'zi filial joylashuvini admin paneldan xaritada belgilasa — standart qoida shundan (radius 150 m).
- **E79** presigned storage URL o'rniga server adapteri: `PUT /images/uploads/{upload_id}/content` (xom baytlar, Bearer).
  Ko'rish URLlari HMAC imzoli (`JWT_SECRET_KEY`), 15 daqiqa; `complete` sinxron READY/FAILED qaytaradi (worker shart emas).
- **Filial hujjat yo'nalishi** (`/print/routing/{PREBILL|SALE_RECEIPT}`) va `GET /print/agents` — spec'da yo'q, kerak.
- Agent endpointlari `Idempotency-Key` talab qilmaydi (claim/result tabiatan fencing token bilan idempotent).
- Ticket holatlari: PENDING (tayyorlanishi kerak), READY (hammasi tayyor), COMPLETED. Qo'shimcha hodisalar: `ticket.changed`,
  `occupancy.changed`. Buyurtma `version`i oshxona progressida ham o'sadi (ofitsiant `order.changed` bilan yangilaydi).
- Taom rasmi biriktirilganda tovarning standart rasm o'rni (`products.image_updated_at`, `/api/v1/mobile/.../image`) ham
  yangilanadi — mijoz ilovasi, admin panel va v2 bitta rasmni ko'radi.

## 5. Spec v2 (2026-10-30) — U01–U16 holati

Spec v2 (`docs/Specification/MX-Food-Kitchen-API-Specification-v2.md`) A bo'limi bo'yicha. Hammasi additive: mavjud
endpoint/javob shakllari saqlangan, yangi maydon va yo'llar qo'shilgan. Magazin (retail), kassa va 1C yo'llari o'zgarmagan —
yagona umumiy o'zgarish `create_return_idempotent(restock=...)` ixtiyoriy parametri (berilmasa avvalgidek).

| ID | Holat | Nima qilindi |
|---|---|---|
| U04 | DONE | CASHIER `orders.send` + `kitchen.handover` — faqat stolsiz (joysiz) buyurtmada; stol buyurtmasi 403 `PERMISSION_DENIED`. Stolsiz buyurtma to'langan va berilgach o'zi CLOSED bo'ladi |
| U05 | DONE | `POST /orders/{id}/reversals` — to'langan, berilmagan qism; moliya PAID qoladi, `refund_status` NONE/PARTIALLY_REFUNDED/REFUNDED (spec misolidagi `PARTIALLY_REFUNDED` moliya holati o'rniga — mavjud PAID mantig'i buzilmasin) |
| U06 | DONE | WASTE/NO_RESTOCK retail omborni oshirmaydi (reversalda tayyorlanmagan RELEASE va RESTOCK qaytadi); E45 da RELEASE rad; qarz qismi — **aynan shu sotuv hujjatining** qolgan qarzi (`debt_ledger`, review R1): boshqa buyurtma qarzi yoki umumiy balans hisobga olinmaydi |
| U07 | DONE | Settle: ochiq smena (mavjud `pos_stations` smenasi, yangi tizim yo'q), kassa filialniki, begona sotuv raqami rad, sotuv `station_id` = smena nuqtasi (X/Z hisobotga tushadi). Har hisob bo'yicha qaytarish ≤ shu sotuvga tushgan + shu sotuv qarzi uchun SHU hisobga undirilgan − avvalgi qaytarishlar; hisoblar orasida hovuz yo'q (review R2) |
| U12 | DONE (qisman: staff directory endpointi v2 da yo'q) | COOK `/orders`, `/orders/{id}`, by-external, events — o'z bo'limi bo'yicha; yagona qulf tartibi buyurtma → ticket → kun balansi (claim/start/ready ham); v1 `open_order`/`move_order` stol qatorini qulflaydi — v1/v2 parallel ochishda bitta faol bandlik |
| U01 | DONE | `members_version` — bo'lim ro'yxatida va `GET /stations/{id}/members` javobida (`station_id`, `members_version`, `items`, `next_cursor`); PUT javobidagi `version` = members_version |
| U02 | DONE | `GET /places` (`include_inactive` — `layout.manage`), `GET /places/{id}` |
| U03 | DONE | `/map` tartibi va cursor bitta kalit; cursor filial+filtr imzosiga bog'langan (boshqasida 400 `CURSOR_INVALID`); 250 joy — dublikatsiz va tashlab ketishsiz (test) |
| U08 | DONE | Sozlamalar (`kitchen_branch_settings`), birinchi yuborishda snapshot (`pricing_policy_version`, stavkalar), chegirma (summa/foiz), `totals` (items_gross, discount_total, items_net, service_total, total, waiter_commission, …), settle sotuvi, qaytarishda xizmat/komissiya ulushi, `GET /reports/summary` |
| U09–U10 | DEFERRED | Chop desktop (Windows kassa + TPrints) dasturida; backend print job/routing endpointlari (E59–E77) o'zgarmagan. Prebill/chek hujjatida `totals.service` endi haqiqiy xizmat haqi |
| U11 | DONE | V2 o'ram: kategoriya/tovar/mijoz `external_id` bilan (takror — mavjud, 200), Idempotency-Key, `expected_version` = `updated_at` mikrosekund — eski v1/retail/1C yozuvi ham uni yangilagani uchun to'qnashuv aniqlanadi (last-write-wins emas), v1 javoblari o'zgarmagan; umumiy spravochnik v2 da o'zgarmaydi; filial narxi versiyali + `kitchen_price_history`. Ikkinchi katalog/mijoz bazasi yo'q |
| U13 | DONE | Carry-forward: standart o'chiq (`settings.carry_forward`), kun ochilganda snapshot; yopishda CARRY_OUT, keyingi kun ochilganda CARRY_IN (atomar, `carried_to_day_id` — takroriy ochishda dublikat yo'q); o'chiq kunda avvalgidek WRITE_OFF |
| U14 | DONE | `GET /menu` — narx, oshxona sozlamasi, mavjudlik va rasm (v2 rasmi — imzolangan thumbnail + `expires_at`, yo'q bo'lsa tovar rasmi, bo'lmasa `image: null`) bitta so'rovda; mavjud binary upload (E79 server adapteri) o'zgarmagan |
| U15 | DONE (tekshiruv) | GPS himoyalari kodda bor edi — regressiya testlari: radius/aniqlik/eskirgan/kelajak vaqt/soxta GPS, challenge replay (idempotent — USED deb rad etilmaydi), ishlatilgan challenge, ikkinchi ochiq sessiya, **parallel start — bitta OPEN** (yangi test) |
| U16 | DEFERRED | Push, Telegram hisobotlari, QR menyu, shablon server sync — spec bo'yicha keyingi bosqich |

**Qator qiymati (qaytarish summasi).** Settle paytida har qator uchun `settled_qty` (to'langan miqdor) va `service_amount`
muzlaydi; qisman qaytarish/reversal summasi kumulyativ: `q2((amount + service_amount) × (qaytarilgan + q) / settled_qty)` −
avval qaytarilgan summa (0.01 HALF_UP, 0 dan qolgan qiymatgacha), qatorning oxirgi qismi qolgan summani oladi — yig'indi hech
qachon oshmaydi va aynan to'langanga teng tugaydi. Eski (settled_qty siz) buyurtmalarda avvalgidek `q × narx`.

**Narx siyosati (U08).** Buyurtmaga birinchi taom yuborilganda filial sozlamasi snapshot bo'ladi (`pricing_policy_version`,
xizmat haqi % va komissiya % — o'chiq bo'lsa 0). Hisob: `items_gross = Σ to'lanadigan miqdor × narx`; chegirma (faqat
OWNER/MANAGER, summa yoki foiz) qatorlarga proporsional taqsimlanadi; `items_net = gross − chegirma`; `service_total =
items_net × xizmat%`; `total = items_net + service_total`; `waiter_commission = items_net × komissiya%` (ofitsiantsiz/egasining
buyurtmasida 0, xizmat haqidan hisoblanmaydi). Pul Decimal 0.01 HALF_UP; qator ulushlari eng katta qoldiq usuli bilan — yig'indi
jamiga aynan teng. Settle sotuvida qator summasi = `miqdor × narx + xizmat ulushi`, qator chegirmasi = ulushi, sotuv
`discount_amount` = jami chegirma (Σ amount − discount = total). Sozlama o'chiq bo'lsa (standart) hamma narsa avvalgidek.
Qaytarish/reversal xizmat haqi ulushini va komissiya kamayishini yozadi (`kitchen_order_returns.service_amount`,
`commission_amount`); oxirgi qaytarish qolganini oladi.


## 6. MX Food o'zgarish so'rovlari (2026-11-21) — CR2, CR3, CR4, CR6, CR7, CR8, CR9, CR10, CR11

So'rovlar — `docs/Specification/BACKEND_CHANGE_REQUESTS_new.md`, javob — `docs/Specification/BACKEND_CHANGE_REQUESTS-Response-2026-11-21.md`.
**Hammasi qo'shimcha:** yangi maydon yuborilmagan so'rov, yangi sozlama yoqilmagan filial va eski klient uchun xatti-harakat
bayt-bayt avvalgidek (`print_receipt` standart `true`, sozlamalar standart o'chiq, menyu tarkibli taomni standart holatda
bermaydi). Imkoniyatlar `GET /context` → `capabilities` da (`sale_receipt_jobs`, `kitchen_ticket_fallback_route`,
`station_required`, `ticket_merge`, `settle_print_receipt`, `day_reopen`, `bill_units_service_rate`, `composite_dishes`,
`self_service`, `bot_delegation`). Migratsiyalar `al1d7e8f9a0b`, `am2e8f9a0b1c` (qator birligi) (+ `RUNTIME_COLUMNS`, `RUNTIME_TABLE_ORDER`). Testlar:
`tests/test_kitchen_v2_change_requests.py`, `tests/test_kitchen_v2_delegation.py`, `tests/test_desktop_updates.py` (CR8).

### 6.1 Chek: settle'da tanlov (CR4) va keyin chiqarish (CR2), hujjatda birlik va foiz (CR7)

- `SettleIn.print_receipt` (standart `true`): `false` — sotuv, to'lov, ombor, qarz, fiskal, 1C, kashbek odatdagidek, faqat
  SALE_RECEIPT job yaratilmaydi (`print_jobs: []`; replay ham yaratmaydi).
- `POST /sales/{sale_id}/receipt-jobs` `{reason}` (Idempotency-Key): shu filialning TO'LANGAN oshxona hisobi (`sale_id`) —
  aks holda 404 `SALE_NOT_FOUND`. Asl (nusxa emas) chek ishi bor bo'lsa — o'sha (200, `created: false`; qayta chop —
  mavjud `POST /print/jobs/{id}/copies`); yo'q bo'lsa saqlangan snapshot'dan (muzlagan qatorlar `settled_qty`, summa, qarz —
  hech narsa qayta hisoblanmaydi) yangi job (201, `created: true`). Yo'nalish / printer yo'q — 409 `PRINT_ROUTING_MISSING`.
  Pul, sotuv, buyurtma, bandlik, kun — tegilmaydi.
- PREBILL / SALE_RECEIPT hujjatida (qo'shimcha): qatorda `unit` — qatorning birlik SNAPSHOT'i (`kitchen_order_items.unit`,
  taom buyurtmaga qo'shilgan paytdagi `products.unit`; keyin katalog o'zgarsa ham keyingi chek / prebill eski birlikni
  chiqaradi; buyurtma qatori javobida ham `unit`). **Fallback:** birlik ustunidan (migratsiya `am2e8f9a0b1c`) oldingi
  qatorlarda snapshot yo'q (NULL, to'ldirilmaydi; javobda `unit: null`) — ular uchun hujjat yaratilayotgan paytdagi
  katalog birligi (avvalgi xatti-harakat, bitta so'rovda),
  ildizda `service_rate` va `service_rate_percent` (buyurtmaga birinchi yuborishda muzlagan foiz, `"12.00"`; foizsiz — `"0.00"`),
  `service_mode`, `self_service`, `cashier_name` (hisobni yopgan xodim). Tarkibli taom qatorida `components`, `base_price`.

### 6.2 Bo'limsiz taom va bitta stolga bitta ticket (CR3)

Filial sozlamasi `PATCH /settings` → `tickets: {station_required, merge_open_tickets}` (ikkalasi standart `false`):
- `station_required: true` — yangi qatorning taomida oshxona bo'limi yo'q bo'lsa butun yuborish 400 `STATION_REQUIRED`
  (`details.product_ids`, `names`).
- `merge_open_tickets: true` — shu buyurtma × bo'limning ochiq (PENDING/READY) ticketi bo'lsa yangi qatorlar O'SHANGA qo'shiladi:
  `document_version` +1, ticket holati qayta hisoblanadi, chop — yangilangan ticket (hujjatda hamma faol qatorlar, yangilari
  `added: true`, `update: true`, `revision`); javobda ticket `merged: true`, `document_version`. `OrderItemsIn.new_course: true`
  — baribir yangi ticket (kurs).
- Muqobil: filial yo'nalishi `PUT /print/routing/KITCHEN_TICKET` — bo'limsiz (`station_id = null`) ticketlar shu printerga
  chiqadi (bo'limlarning o'z yo'nalishi o'zgarmaydi). Yo'nalish yo'q — avvalgidek chop yo'q.

### 6.3 O'ziga xizmat (CR11) — kassirning stolli hisobi

- Filial sozlamasi `self_service: {enabled, service_charge}` (ikkalasi standart `false`). `POST /orders` `service_mode:
  "SELF_SERVICE"` (o'zgarmas): ruxsat `orders.self_service` (CASHIER, MANAGER, OWNER), yoqilmagan filial — 409
  `SELF_SERVICE_DISABLED`, joy shart — 400 `PLACE_REQUIRED`, ofitsiant berilmaydi — 400 `WAITER_NOT_ALLOWED`. Bandlik, bron,
  seating qoidalari oddiy stolniki (band — 409 `PLACE_OCCUPIED`); oddiy buyurtma `external_id` si bilan o'ziga xizmat
  ochilmaydi (409 `EXTERNAL_ID_TAKEN`) — jim o'tkazish yo'q.
- Narx siyosati OCHILGANDA muzlaydi (`pricing.snapshot_self_service`): komissiya 0, xizmat haqi faqat `service_charge: true`
  bo'lsa (egasining qarori; standart — yo'q).
- `POST /orders/{id}/items`: ticket va oshxona chopi YARATILMAYDI; qator darhol «berilgan» (`handed`), porsiya shu
  tranzaksiyada BIR MARTA sarflanadi (RESERVE + CONSUME; FINITE yetmasa 409 `INSUFFICIENT_AVAILABLE`, kun yo'q — 409
  `KITCHEN_DAY_NOT_OPEN`). `kitchen_status` — COMPLETED (qator bor) / PENDING. Kassirning oddiy stolli buyurtmaga yuborish
  cheklovi (U04) o'z joyida.
- To'lovgacha xato kiritilgan taom — `POST /orders/{id}/returns` (kassir ham, `orders.self_service` bilan): NO_RESTOCK / WASTE /
  RESTOCK (faqat `returnable_to_stock`) — yeb bo'lingan taom avtomatik qoldiqqa qaytmaydi.
- Settle — oddiy (smena, kassa, `print_receipt`), bitta sotuv va bitta SALE_RECEIPT (hujjatda `self_service: true`,
  ofitsiant nomi bo'sh, `cashier_name`). Release — oddiy; qayta CONSUME qilmaydi. Hisobot: `service_modes`.

### 6.4 Kunni qayta ochish (CR6)

`POST /days/{id}/reopen` `{expected_version, reason}` (days.manage, Idempotency-Key): faqat filialning BUGUNGI sanasidagi
yopilgan kun, filialda boshqa ochiq kun yo'q. Status OPEN, `closed_*` tozalanadi, versiya +1, `reopen_log` ga yozuv (kim, qachon,
sabab va oldingi yopilish ma'lumoti), hodisa `kitchen.day.reopened`, javob — `day_out` (`reopen_count`). Balans, movementlar,
WRITE_OFF / CARRY_OUT, sotuvlar va Z hisobotlarga TEGILMAYDI (hisobdan chiqqani chiqqanicha; keyingi kunga o'tkazilgani keyingi
kunga o'tadi). Xatolar: 404 `DAY_NOT_FOUND`; 409 `DAY_ALREADY_OPEN` (kun ochiq yoki filialda boshqa ochiq kun — `open_day_id`),
`DAY_REOPEN_NOT_TODAY`, `DAY_CARRIED_FORWARD` (qoldig'i boshqa kunga o'tib bo'lgan), `VERSION_CONFLICT`.

### 6.5 Tarkibli taomlar (CR10)

**Model (bitta, egasi har taom uchun belgilaydi):** `porsiya narxi = asos + Σ (tanlangan miqdor × tarkib narxi)`; asos —
`base_mode` CATALOG (taomning katalog narxi) yoki NONE (0); tarkib narxi — `price_mode` CATALOG (tarkib mahsulotining katalog
narxi — yagona narx manbai) yoki FIXED (konfiguratsiyada; 0 — bepul). Yarim porsiya — `qty_step` 0.5. Guruh: `required`,
`min_qty`/`max_qty` (guruh jami); variant: `qty_step`, `min_qty`/`max_qty`, `default_qty`, `is_active`. Konfiguratsiya filial
bo'yicha (`kitchen_compositions` / `_groups` / `_options`), har yozuvda reviziya (`configuration_version`) +1.

- `GET /catalog/products/{id}/composition` (catalog.read; yo'q — 404 `COMPOSITION_NOT_FOUND`), `PUT …` (prices.manage;
  to'liq konfiguratsiya, `expected_version`, mavjud guruh / variant `id` bilan — yo'q bo'lganlar nofaol, o'chirilmaydi).
  Rad: 400 `COMPOSITION_INVALID` (`details.problems`: qadam, chegara, narxsiz CATALOG variant, tarkib — o'zi tarkibli,
  tarkib boshqa bo'limda), 404/400 `PRODUCT_NOT_FOUND` (yo'q, nofaol yoki boshqa kompaniyaniki).
  **Birinchi bosqich: tarkibli taom bitta bo'limda tayyorlanadi** — tarkib mahsulotining o'z bo'limi taomnikidan farq qilsa rad.
- `GET /menu`: standart holatda tarkibli taom BERILMAYDI (eski klient uni oddiy narxda sotmasin); `include_composite=true` —
  beriladi: `price_kind: "FROM"`, `price` — boshlang'ich narx (har majburiy guruhning eng arzon to'ldirilishi), `composite:
  {configuration_version, base_mode, price_from}`. Oddiy taomda `price_kind: "FIXED"`, `composite: null`.
- `POST /menu/quote` (savat, buyurtmasiz) va `POST /orders/{id}/quote-items` — `{product_id, quantity, configuration_version?,
  selections: [{option_id, quantity}]}` (selections BITTA porsiya uchun). Javob: `components[]` (nom, birlik, porsiya va jami
  miqdor, birlik narxi, summa), `base_price`, `unit_price`, `total`, `configuration_version`, `availability[]` (FINITE),
  `valid`, `errors[]` (kod + guruh / variant). HECH NARSA yozilmaydi.
- `POST /orders/{id}/items` qatorida `selections`, `configuration_version`, `expected_unit_price` (quote'dagi `unit_price`).
  Tartib: reviziya farq qilsa 409 `CONFIGURATION_CHANGED` (yangi `quote`); tanlov xatosi — 400 `SELECTION_REQUIRED` /
  `OPTION_INVALID` / `QTY_STEP_INVALID` / `SELECTION_OUT_OF_RANGE` / `OPTION_PRICE_MISSING` / `PRICE_MISSING` (`errors`,
  `quote`); quote maydonlari yo'q — 400 `QUOTE_REQUIRED`; narx farq qilsa 409 `PRICE_CHANGED` (yangi `quote`) — yashirin yangi
  summada yuborilmaydi. Oddiy taomga `selections` — 400 `SELECTIONS_NOT_ALLOWED`. Bir xil `client_line_id`, boshqa tarkib —
  409 `LINE_PAYLOAD_MISMATCH`; farqli tarkiblar alohida qator.
- **Snapshot** (`kitchen_order_item_components`; qatorda `composition_version`, `base_price`): tarkib nomi, guruhi, birligi,
  porsiya miqdori, narxi, summasi, bo'limi, rejimi — keyingi katalog / narx o'zgarishi eski hisobga tegmaydi.
- **Porsiya (qoldiq siyosati, narxlashdagi `base_mode` dan mustaqil):** tarkibli taom yig'iladi — alohida tayyor zaxirasi
  yo'q, porsiya FAQAT tanlangan tarkiblardan kamayadi. Har tarkib — o'z mahsuloti bo'yicha (FINITE — cheklangan, ON_DEMAND —
  tarix), sarf = qator miqdori × porsiya miqdori (2 × 3 kotlet = 6, 2 × 0.5 guruch = 1). Asosiy taom ledgerga TUSHMAYDI
  (qatorda `availability_mode: "COMPONENTS"`) va FINITE bo'la olmaydi: konfiguratsiyani yoqishda (400 `COMPOSITION_INVALID`,
  problem `COMPOSITE_MAIN_FINITE`), faol tarkibli taom sozlamasini FINITE qilishda va oldin saqlangan shunday holatda
  quote / yuborishda (400 `COMPOSITE_MAIN_FINITE`) rad; mavjud qoldiqlarga tegilmaydi. Qoidadan oldin yuborilgan tarkibli
  qatorlar o'z rejimida (FINITE / ON_DEMAND) yakunlanadi — rezervi o'sha bo'yicha yopiladi. Hammasi bitta tranzaksiyada (yetmasa
  butun yuborish rad, yarim yozuv yo'q; retry qo'shimcha sarf yaratmaydi); handover / `_serve_remaining` — CONSUME, bekor —
  RELEASE / WASTE, qaytarish / reversal — tarkib ham (bitta yo'l: `composition.move_item`). Tarkibli taom
  **RESTOCK qilinmaydi** (400 `DISPOSITION_INVALID`); alohida tarkibni qaytarish yo'q — butun porsiya qaytariladi.
- **Pul:** sotuvga faqat asosiy taom (bitta qator, narx = porsiya narxi) — tushum bir marta; xizmat haqi / chegirma /
  komissiya mavjud siyosat bilan. Ticket hujjatida tarkib (narxsiz), prebill / chekda — narxi bilan.
- Hisobot `GET /reports/summary` → `composites: {dishes[] (soni, qiymati), components[] (sarf)}` — sarf sotuvga qo'shilmaydi.

### 6.6 Desktop yangilanishi (CR8)

`GET /api/v1/app/version[?app=]` javobiga qo'shimcha: `release_id`, `sha256` (tarqatilayotgan ZIP, hex), `size_bytes`,
`release_url` (aynan shu relizga mahkamlangan `…/app/download?…&release_id=`). `GET /api/v1/app/download?release_id=` —
aynan o'sha yozuvning fayli (yo'q / olib qo'yilgan / boshqa dasturniki — 404); `release_id` siz — avvalgidek joriy reliz.
Yig'indi va hajm yuklashda (API va panel), ro'yxatga olishda (ombordagi faylning o'zidan) va qayta joriy qilishda yoziladi;
eski yozuvlarda birinchi so'rovdan keyin fonda to'ladi (shu orada `null`). Kassa (`pos`) manzili va eski maydonlar o'zgarmagan.

### 6.7 Hisobot boti kaliti (CR9)

- `POST /bot-delegation` `{client_name?, validity_days? (1–365, standart 365)}` — faqat kompaniya egasi (OWNER roli) o'z JWT si
  bilan (boshqa rol, API kalit, delegatsiya — 403 `OWNER_REQUIRED`). Javob: `bot_client_token` (`mxb_live_…`, FAQAT shu yerda;
  bazada SHA-256, API logida yashirin), `token_id` (`del_…`), `company_id`, `expires_at`, `permissions`, `allowed_paths`.
  Har chaqiruv — yangi kalit (aylantirish: yangisini oling, eskisini bekor qiling).
- `GET /bot-delegation` (egasi yoki SUPERADMIN) — ro'yxat: holat, muddat, oxirgi foydalanish (vaqt, IP, soni); xom kalit yo'q.
  `DELETE /bot-delegation/{token_id}` — darhol bekor (takror — o'sha javob; yo'q — 404 `DELEGATION_NOT_FOUND`).
- Kalit bilan: faqat GET / HEAD va faqat `/context`, `/branches`, `/reports/summary`, `/attendance/sessions`, `/menu`,
  `/catalog/categories`, `/company-profile`, `/reports/top-products` (oxirgi ikkitasi — §6.8); ruxsatlar `reports.read`, `attendance.report`, `catalog.read`, `branches.list` bilan kesishadi.
  Boshqa har qanday yo'l / usul (yozish, buyurtmalar, retail API, WebSocket, kalit boshqaruvi) — 403 `DELEGATION_SCOPE` / 401.
- Egasiga bog'lanish har so'rovda: hisobi bor va faol, roli OWNER, kompaniyasi shu va bloklanmagan — bittasi buzilsa kalit
  darhol bekor (`revoked_reason`: `OWNER_DEMOTED`, `OWNER_INACTIVE`, `OWNER_NOT_FOUND`, `OWNER_COMPANY_CHANGED`,
  `COMPANY_BLOCKED`) → 401 `DELEGATION_REVOKED`; rol qaytsa ham kalit tirilmaydi. Muddati o'tgan / bekor / noto'g'ri — 401
  `DELEGATION_INVALID`.
- Audit: API logida har so'rov `actor: {type: "BOT_DELEGATION", token_id, company_id}` bilan (manzil, vaqt, IP — log yozuvida);
  kalitda `last_used_at`, `last_used_ip`, `use_count`. Jadval markaziy: `kitchen_bot_delegations`.

### 6.8 MX Food qo'shimcha o'qishlari (2026-11-22, `kitchen` branchi → `new`)

Batafsil kontrakt — `docs/Specification/KITCHEN_COMPANION_ADDITIONS-2026-11-22.md`, topshirish xati —
`docs/Specification/MX-Food-Backend-Topshirish-2026-11-22.md`. Hammasi qo'shimcha va faqat o'qish; migratsiya yo'q.
Capability'lar: `kitchen_ticket_order_note`, `day_history`, `company_profile`, `kitchen_top_products`. Testlar:
`tests/test_kitchen_v2_companion_reads.py`.

- **Ticketda umumiy izoh:** yangi `KITCHEN_TICKET` hujjati ildizida `note` (`order.note`), taom izohi avvalgidek
  `lines[].note`; oddiy va birlashtirilgan ticketda ikkalasi. Eski saqlangan ishlar va nusxalari qayta yozilmaydi, o'zidan
  qayta chop yo'q.
- **`GET /days`** — filial kunlari, `id` kamayishida, `status` (`OPEN` / `CLOSED`), `limit` 1–100 (30), `cursor`; qator —
  `day_out` (`version`, `reopen_count` bilan). Qayta ochish qoidalari (§6.4) o'zgarmagan. Bot kalitiga ochilmagan.
- **`GET /company-profile`** — kompaniya autentifikatsiyadan (so'rovda kompaniya tanlanmaydi); faqat `id`, `name`,
  `logo_url` (yo'q — `null`). Bot `/api/v1/companies/{id}` o'rniga shuni ishlatadi (u kalitga yopiq qoladi).
- **`GET /reports/top-products`** — faqat `PAID` v2 buyurtmalar, sotuv `paid_at` bo'yicha, qaytarish yaratilgan vaqti
  bo'yicha (to'lovli qaytarish / reversal, saqlangan qator summalari). Storno qilingan sotuv va bekor qilingan qaytarish
  kirmaydi (§6.9 — summary bilan bir xil qoida). Summa = muzlagan qator summasi (chegirmadan keyin) + xizmat ulushi. Guruh
  `(product_id, snapshot birligi)`; tarkib alohida tushum emas; oldingi davr sotuvining qaytarishi NET ni manfiy qilishi
  mumkin. `sort` `quantity` | `amount`, `limit` 1–100 (10), `totals` — top-N kesilishidan oldingi hamma guruh. Sxema xatosi —
  400 `VALIDATION`. Davr / vaqt zonasi — summary `_window()` qoidasi; filial — kontekst qoidasi (begona filial rad etiladi,
  jim almashtirilmaydi). Qaytarish qatoriga mos tarixiy taom qatori topilmasa (buzilgan ma'lumot) — 409
  `REPORT_SNAPSHOT_MISSING`.

### 6.9 Hisobotlarda storno (2026-11-23)

`GET /reports/summary` va `GET /reports/top-products` (admin panel «Oshxona» hisoboti ham — u summary'ni chaqiradi)
retail hisobotlaridagi qoidaga o'tdi:

- **Storno qilingan sotuv** (`Sale.status = CANCELLED` — admin panel, `POST /sales/{id}/cancel` yoki 1C CANCEL) hech bir
  ko'rsatkichga kirmaydi: `settled_orders`, `sales_total`, `items_net`, xizmat haqi, chegirma, `debt_issued`, komissiya,
  hisoblar `received`, xizmat rejimlari, tarkibli taomlar, top-taomlar. `cancel_sale` bog'langan oshxona buyurtmasining
  `financial_status` ini ham `CANCELLED` qiladi (2026-12-16 dan; eski yozuvlarda `PAID` qolgan bo'lsa ham hisobot
  `_sale_active()` bilan chiqaradi). Oldin bunday sotuv hisobotda sotilgan bo'lib qolardi.
- **Bekor qilingan qaytarish** (`SaleReturn.status = CANCELLED`, `cancel_return`) `returns_total`, `refund_total`,
  `service_refunded`, `debt_reduced_by_returns`, komissiya qaytishi va xizmat rejimlaridagi `returns_total` ga kirmaydi.
  Oldin faqat hisoblar `refunded` va top-taomlar uni chiqarardi, qolgan ko'rsatkichlar qaytarishni hali amalda deb olardi.
- `outstanding_debt` / `debt_collected` avvalgidek `debt_ledger` dan (storno tuzatish yozuvlari u yerda bor edi).
- Storno'siz davrda javob bayt-bayt avvalgidek; javob shakli o'zgarmagan. Testlar: `tests/test_kitchen_v2_report_storno.py`.

### 6.10 Printer so'rovlari (2026-12-16, `BACKEND-PRINTER-SOROVLAR.md` 1–12)

Hammasi qo'shimcha; mavjud printer/agent/kassa/1C yo'llari saqlangan. Migratsiya `ig0d1e2f3a4b`
(`kitchen_print_agents.prev_token_hash` / `prev_token_expires_at`). Testlar: `tests/test_kitchen_v2_print_fixes.py`.

- **Printer transferi** — `PATCH /print/printers/{id}` `agent_id` (shu filialning faol, tokeni muddati tugamagan agenti)
  va `expected_version`. Printer id, yo'nalishlar o'zgarmaydi; PENDING joblar shu printerda qolib yangi agent tomonidan
  claim qilinadi; eski agentning LEASED jobi PENDING ga, SENDING — UNKNOWN (tekshiruv) ga o'tadi; UNKNOWN/FAILED/BLOCKED
  joyida qoladi. Ro'yxat/yaratishda ham expired agent rad etiladi (`AGENT_INVALID`).
- **Agent holati** — `GET /print/agents` har agentda `pending_jobs` (printerlaridagi PENDING/LEASED/SENDING/BLOCKED
  ishlar soni); tokeni muddati tugagan `ACTIVE` agent `status: "EXPIRED"` bo'lib qaytadi. Yangi ish yaratilganda
  printer agenti tirik bo'lmasa job javobida `agent_offline: true` (settle `print_jobs[]`, prebill `jobs[]`).
- **DISMISS** — `POST /print/jobs/{id}/resolve` `resolution: "DISMISS"` + bo'sh bo'lmagan `reason`; PENDING/BLOCKED/
  UNKNOWN jobni `DISMISSED` qiladi, sabab `resolve_reason` da, yozuv o'chirilmaydi.
- **Natija xatosi** — `POST /print/jobs/{id}/result` da `error_code` (1–200 belgi) yoki eski `error` (1–64 belgi);
  boshqaruv belgilari bo'sh joyga almashtiriladi, chetlari kesiladi, bo'sh qolsa `null`; ikkalasi bo'lsa `error_code`
  ustun. `VALIDATION` javobida `errors[]` qatorlarida `reason` (masalan `max_length 64`) va
  `error.details` da `field`, `reason`, `fields`/`errors` mavjud.
- **Qog'oz kengligi** — `paper_width_mm`: 58, **76** (XP-76C) yoki 80 (yaratish/tahrirlash, admin panel ham).
  `PATCH` kenglikni o'zgartirsa shu printerdagi PENDING/BLOCKED joblarning `document.paper_width_mm` yangilanadi,
  `document_sha256` qayta hisoblanadi, job `version` oshadi. `POST …/copies` nusxasi printerning hozirgi kengligida.
- **Sotuvda buyurtma/chek** — `SaleResponse` (`GET /sales/`, `/sales/page`, tafsilot, lookup, by-external) ga
  qo'shildi: `order_id` (oshxona buyurtmasi `kitchen_orders.sale_id`; bo'lmasa null) va `sale_receipt_job_id` (sotuvning
  oxirgi `SALE_RECEIPT` jobi). 1C javobida (`Sale1CResponse`) chiqmaydi.
- **KITCHEN_CANCEL** — `POST /orders/{id}/items/{item_id}/cancel` WAITING yoki PREPARING dan bekor qilganda bo'lim
  printeriga `KITCHEN_CANCEL` jobi yaratiladi (alohida yo'nalish bo'lmasa bo'limning `KITCHEN_TICKET` yo'nalishi ishlaydi).
  Hujjat: `title: "BEKOR QILINDI"`, `order_id`, `external_id`, `ticket_id`, `place_name`, `station_name`, `waiter_name`,
  `cancelled_at`, `product_name`, `cancelled_quantity`, `remaining_quantity`, `reason`, `lines[]` (taom, birlik, bekor
  qilingan/qolgan miqdor, sabab). READY/HANDED bekor qilishda chek yaratilmaydi.
- **Renew xavfsizligi** — `POST /print/agents/{id}/renew`: eski token 10 daqiqa grace ishlaydi; bir xil `device_id` va
  bir xil `Idempotency-Key` bilan 10 daqiqa ichida takror so'rov o'sha yangi tokenni qaytaradi (`Idempotency-Key`
  berilmasa avvalgidek rotatsiya + eski token grace).
- **Pairing** — bir filialda shu `device_id` bilan `ACTIVE` agent bo'lsa (tokeni tugagan bo'lsa ham) yangi kod
  o'sha agentga token beradi: agent id o'zgarmaydi, printerlar va yo'nalishlar joyida qoladi.
- **Stol sotuvini bekor qilish** — `cancel_sale` (`POST /sales/{id}/cancel`, delete, 1C CANCEL) `kitchen_orders.sale_id`
  orqali bog'langan buyurtmani topib `financial_status = CANCELLED`, `cancel_reason` yozadi va `order.changed` hodisasini
  chiqaradi; restoran hisobotlari uni `financial_status == "PAID"` filtri bilan chiqarib tashlaydi (qo'shimcha
  `_sale_active()` zaxirasi). Sotuv CANCELLED bo'lishi, ombor/qarz storno qoidalari o'zgarmagan.

