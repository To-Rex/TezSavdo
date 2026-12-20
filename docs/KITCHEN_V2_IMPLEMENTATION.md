# Kitchen v2 — bajarilgan ishlar hisoboti (2026-10-29)

**Kimga:** spec muallifi (MX Food dasturchisi), kassa/mobil ilova dasturchilari, backend jamoasi.
**Asos:** `docs/Specification/MX-Food-Kitchen-API-Specification-v1.md` (85 endpoint, E01–E85).
**Kontrakt hujjati:** `docs/KITCHEN_V2.md` (transport, endpoint jadvali, invariantlar). Bu fayl — *nima qilindi, qanday
tekshirildi, spec'dan qayerda farq bor, nima qolgan* haqida.

## 1. Xulosa

| Savol | Javob |
|---|---|
| Qamrov | Spec'dagi **85/85** endpoint `/api/v1/kitchen/v2` ostida ishlaydi (+ bir necha xizmat marshruti, 4-bo'lim). Jami 90 marshrut. |
| Magazin (retail) tomoni | **O'zgarmagan.** Alohida prefiks, alohida `kitchen_*` jadvallar, alohida xato formati. Kassa, 1C va mijoz ilovasi kontraktlari avvalgidek. Retail test to'plami yashil. |
| V1 oshxona API (`/api/v1/kitchen`) | Ishlayveradi. V2 buyurtmasi (`workflow_version=2`) v1 yo'llari bilan o'zgartirilmaydi — 409 `WORKFLOW_VERSION_MISMATCH`. Ikkala yo'l stol bandligini bir-biridan ko'radi. |
| Testlar | 6 ta yangi test fayli, real PostgreSQL 16; to'liq suite **88/88** (retail + v1 + v2). |
| Deploy | 6 commit `new` branch'iga push qilingan; server o'zi deploy qiladi. Migratsiya `oo9f5a6b7c8d` (bitta Alembic head) + runtime kafolati. |

## 2. Bosqichlar va commitlar

| # | Commit | Endpointlar | Nima | Fayllar | Test |
|---|---|---|---|---|---|
| 1 | `2036a74` | E01–E16 | Transport (rol/filial konteksti, `Idempotency-Key`, `expected_version`, hodisalar outbox), qavat → hudud → xizmat joyi, xarita, bron, seating | `transport.py`, `errors.py`, `models.py`, `schemas.py`, `places.py`, `routes_core.py`, `routes_places.py`, migratsiya | `test_kitchen_v2_places.py` (3) |
| 2 | `17ebce2` | E18–E32 | Oshxona bo'limlari va a'zolar, taom sozlamalari (`qty_step`, FINITE/ON_DEMAND, `returnable_to_stock`), oshxona kuni va porsiya ledgeri | `days.py`, `routes_stations.py`, `routes_days.py` | `test_kitchen_v2_days.py` (2) |
| 3 | `b701c86` | E17, E33–E50 | Buyurtma (uch mustaqil holat), taom yuborish (narx serverdan, ticketlar), claim/start/ready/handover, bekor, qaytarish, **settle → oddiy sotuv**, release, prebill; chop yadrosi | `orders.py`, `printing.py`, `routes_orders.py`; v1 `services._ensure_open` guard | `test_kitchen_v2_orders.py` (2) |
| 4 | `b3476d0` | E51–E58 | GPS davomat: policy, bir martalik challenge, start/end (geofence, aniqlik, yangilik, soat, mock), hisobot, sababli tuzatish | `routes_attendance.py` | `test_kitchen_v2_attendance.py` (1) |
| 5 | `a7d9f64` | E59–E77 | Windows print agent: pairing kodi → filialga bog'langan token, printerlar, yo'nalishlar, lease'li joblar (claim/document/begin/result), resolve, copies | `routes_print.py` | `test_kitchen_v2_print.py` (1) |
| 6 | `32ddd15` | E78–E85 | Taom rasmlari: upload sessiyasi, tekshiruv va qayta ishlash, imzolangan URL, taomga biriktirish; hujjatlar | `routes_images.py`, `docs/*` | `test_kitchen_v2_images.py` (1) |

Barcha v2 kod `apps/kitchen/v2/` da; `router.py` modullarni ulaydi, `apps/routes.py` da `/api/v1` ostiga mount qilingan.

## 3. Asosiy arxitektura qarorlari

- **Izolyatsiya.** Yangi 23 jadval (`kitchen_idempotency_keys`, `kitchen_events`, `kitchen_floors`, `kitchen_reservations`,
  `kitchen_seatings`, `kitchen_stations`, `kitchen_station_members`, `kitchen_product_settings`, `kitchen_days`,
  `kitchen_day_balances`, `kitchen_day_movements`, `kitchen_tickets`, `kitchen_order_returns`, `kitchen_attendance_*` (4),
  `kitchen_print_*` (5), `kitchen_images`). Mavjud v1 jadvallar (`kitchen_halls`, `kitchen_tables`, `kitchen_orders`,
  `kitchen_order_items`) faqat **ixtiyoriy** ustunlar bilan kengaygan — v1 yozuvlarda standart qiymatlar turadi.
- **Mavjud yo'llar qayta ishlatiladi, nusxalanmaydi.** Hisob yopish (E46) — `create_sale_idempotent`: qoldiq, mijoz qarzi,
  fiskal, 1C navbati, kashbek magazin bilan bir xil. To'langan buyurtmadan qaytarish (E45) — `create_return_idempotent`
  (qarz-birinchi, aniq rejim). Rasmlar — `apps/product/images.py` (Pillow → WEBP). Hodisalar — mavjud realtime bus.
  Davomat policy'si yo'q bo'lsa — filialning xaritadagi nuqtasi (`branches.latitude/longitude`).
- **Porsiya ledgeri ≠ ombor.** Kunlik ledger (RESERVE/CONSUME/RELEASE/WASTE/RESTOCK/WRITE_OFF) retail ombor va 1C'dan
  ajralgan; sotuv omborni bir marta yechadi, porsiya uchun qayta yechilmaydi.
- **Uch holat.** `financial_status`, `kitchen_status` (bucketlardan hisoblanadi), `occupancy_status`; `status=CLOSED` faqat
  uchchalasi tugaganda. Qator bucketlari: `quantity = waiting + preparing + ready + handed + cancelled`.
- **Idempotentlik.** Har mutatsiya `Idempotency-Key` bilan; domen yozuvi, hodisalar va idempotency javobi bitta tranzaksiyada;
  xato javobi ham saqlanadi va replay'da o'sha xato qaytadi.
- **Rollar.** `UserType` ga **WAITER** va **COOK** qo'shildi (VARCHAR, migratsiya shart emas); CEO/ADMIN/SUPERADMIN → OWNER,
  WAREHOUSE → STOREKEEPER. Xodim o'z filialida (`users.branch_id`) ishlaydi; OWNER `branch_id` beradi.

## 4. Spec'dan farqlar — kelishib olish kerak

| Spec | Qilingani | Sabab |
|---|---|---|
| **E52** `PUT /platform/branches/{id}/attendance-policy` — «platform web auth» | Faqat **SUPERADMIN** hisobi (403 `PLATFORM_ONLY` boshqalarga). Policy yo'q bo'lsa filialning admin paneldagi xaritada belgilangan nuqtasi standart qoida bilan (radius 150 m, aniqlik 50 m, fix 60 s, skew 5 s; `version: 0`) ishlatiladi. | Alohida platform login yo'q; kompaniya o'zi filial joylashuvini belgilay oladi. |
| **E79** `PUT <presigned storage url>` | Server adapteri: `PUT /api/v1/kitchen/v2/images/uploads/{upload_id}/content` — xom baytlar, **o'sha Bearer token**, `Content-Type` sessiyadagi tur. `complete` (E80) sinxron: javob darhol READY yoki FAILED (`PROCESSING` bosqichi yo'q). | MinIO credential/ochiq bucket mijozga chiqmaydi; worker shart emas. |
| **E81/E83** signed storage URL | Imzolangan server URL (HMAC, 15 daqiqa): `GET /images/{id}/content?size=large\|thumb&t=&exp=&sig=` — tokensiz `<img>` yuklaydi. | Storage URL yo'q. |
| **E82** rasm biriktirish | Qo'shimcha: rasm tovarning **standart rasm o'rniga** ham yoziladi (`products.image_updated_at`, `/api/v1/mobile/.../image`) — mijoz ilovasi, admin panel va v2 bitta rasmni ko'radi. E84 ajratish standart o'rinni tozalaydi. | Bitta katalog rasmi. |
| Chop: faqat bo'lim yo'nalishi (E67/E68) | Qo'shimcha `PUT/GET /print/routing/{PREBILL\|SALE_RECEIPT}` (filial darajasi) va `GET /print/agents`. | E46 chek va E48 prebill qayerga chiqishini belgilash kerak. |
| Agent so'rovlari | `X-Print-Agent-Token` + **`X-Tenant-Id`** (kompaniya id) sarlavhalari; agent endpointlarida `Idempotency-Key` talab qilinmaydi (fencing lease token bilan idempotent). Token 7 kun, `renew` bilan rotatsiya. Pairing kodi 8 raqam, 5 daqiqa; o'sha qurilma 2 daqiqa ichida qayta so'rasa token almashtirib qaytariladi. | Multi-tenant baza tanlovi; agent protokoli soddaroq. |
| Job natijasi FAILED | 3 urinishgacha avtomatik PENDING (keyin FAILED, menejer `resolve`). UNKNOWN avtomatik qayta yuborilmaydi. | Spec ruxsat beradi, chegara aniqlashtirildi. |
| Ticket holati | PENDING (tayyorlanishi kerak) / READY (hammasi tayyor) / COMPLETED. Navbat `status=ACTIVE` = PENDING+READY. | Oshpaz ekranida «hammasi tayyor» ticketlar ajralsin. |
| Hodisalar | Spec ro'yxatiga qo'shimcha `ticket.changed` (bo'lim bo'yicha) va `occupancy.changed`. Buyurtma `version`i oshxona progressida ham o'sadi — ofitsiant `order.changed` kelganda qayta yuklaydi. | Oshpaz va xarita ekranlari uchun. |
| E33 | `OrderOpenIn` da qo'shimcha ixtiyoriy `seating_id`, `reservation_id`, `waiter_id`. Joyda joriy bron bo'lsa 409 `RESERVATION_PRESENT` `{reservation_id}` → `reservation_id` bilan qayta yuboriladi. | Bronni chetlab o'tirmaslik. |
| E47 | Hech narsa berilmagan va hisob 0 bo'lsa release buyurtmani `financial_status=CANCELLED` qiladi (mijoz buyurtma bermay ketdi). | Spec'da buyurtma bekor qilish endpointi yo'q. |
| E47 | PAID buyurtmada release tugallanmagan porsiyalarni o'zi «berildi» ga o'tkazadi (CONSUME, ticketlar COMPLETED, javobda `auto_served`); to'lanmagan hisobda 409 `UNFINISHED_ITEMS` o'zgarmagan. | `docs/Specification/BACKEND_CHANGE_REQUESTS.md` (2026-11-12): oshpaz ilovada bosmasa to'lab ketgan mijozning joyi bo'shamas edi. |

## 5. Qamrovga kirmagan / keyingi ishlar

- **Admin panel** — qo'shildi (2026-10-29): navigatsiyada «Oshxona» guruhi, alohida sahifalar — xonalar va stollar (joy turi, bronlar), qavatlar,
  buyurtmalar (v2 holatlari, ticketlar, qaytarishlar, joyni bo'shatish), bronlar, bo'limlar va taom sozlamalari, oshxona kuni,
  davomat, chop. Yozish v2 API funksiyalari orqali. Rasm sessiyalari uchun alohida sahifa yo'q (tovar rasmi «Tovarlar» da).
- **Mijoz tomonlari** — ofitsiant/oshpaz/kassir ilovasi va Windows print agent dasturi bu repoga kirmaydi.
- **WAITER / COOK** — «Foydalanuvchilar» da rol sifatida tanlanadi (Ofitsiant / Oshpaz); xodimga **filial biriktirish shart**.
- **Tozalash ishlari** — muddati o'tgan PENDING upload sessiyalari va `kitchen_events` tarixi uchun cron yo'q (hozircha
  cheksiz saqlanadi; `RESYNC_REQUIRED` mantiqi bor).
- **Pairing kodiga rate-limit** yo'q (kod 8 raqam, 5 daqiqa, bir martalik — brute-force amalda qiyin, lekin limit qo'shish mumkin).
- **Deploy tekshiruvi** — push'dan keyin kuzatilmagan (ko'rsatma bo'yicha). Serverda `uv run alembic current` →
  `oo9f5a6b7c8d` va `GET /api/v1/kitchen/v2/context` javobini bir marta tekshirish kifoya.
- Spec fayli (`docs/Specification/`) git'ga qo'shilmagan — kerak bo'lsa commit qilinadi.

## 6. Qanday tekshirish

```bash
uv run python -c "import app"                       # import + marshrutlar ulanishi
MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
  uv run python -m unittest discover -s tests -p 'test_kitchen_v2_*.py' -v     # 10 test, ~15 s
MXS_TEST_POSTGRES_URL=... uv run python -m unittest discover -s tests -p 'test_*.py'   # to'liq: 88
```

Smoke (prod/stage, xodim tokeni bilan):

```
GET  /api/v1/kitchen/v2/context                      → rol, filial, ruxsatlar, pul formati
GET  /api/v1/kitchen/v2/map?status=ALL               → joylar (bo'sh bo'lsa items: [])
POST /api/v1/kitchen/v2/floors  Idempotency-Key: <uuid>  {"name": "1-qavat"}   (OWNER: + "branch_id")
```

Swagger: `/docs` → teg **«Oshxona v2»**; admin panel API hujjatida «Kassa dasturi» bo'limida.

## 7. Integratsiya uchun eslatmalar (ilova dasturchilariga)

- **Sarlavhalar:** `Authorization: Bearer <token>`; mutatsiyalarda `Idempotency-Key: <uuid>` (8–100 belgi). OWNER so'rovlarida
  `branch_id` (query yoki body). Print agent: `X-Print-Agent-Token`, `X-Tenant-Id`, hujjat olishda `X-Print-Lease`.
- **Formatlar:** pul — string 2 kasr (`"45000.00"`), miqdor — string 3 kasr (`"2.500"`), vaqt — RFC3339 offset bilan
  (`+05:00`), sahifalash — `items` + `next_cursor`. Noma'lum JSON kalit — 422.
- **Versiya:** har o'zgartirishda `expected_version`; 409 `VERSION_CONFLICT` → `details.current_version` bilan qayta yuklab, qayta yuborish.
  Yangi yozuvlar (taom sozlamasi, chop yo'nalishi, policy) birinchi marta `expected_version: 0`.
- **Xato formati:** `{"error": {"code", "message", "details", "retryable"}, "request_id"}`. Asosiy kodlar:
  transport — `BRANCH_REQUIRED`, `BRANCH_ASSIGNMENT_REQUIRED`, `PERMISSION_DENIED`, `IDEMPOTENCY_PAYLOAD_MISMATCH`,
  `OPERATION_IN_PROGRESS`, `VERSION_CONFLICT`, `RESYNC_REQUIRED`; joylar — `PLACE_OCCUPIED`, `RESERVATION_CONFLICT`,
  `RESERVATION_PRESENT`; porsiya — `INSUFFICIENT_AVAILABLE`, `KITCHEN_DAY_NOT_OPEN`, `QTY_STEP_INVALID`, `DAY_CLOSE_BLOCKED`,
  `WRITE_OFF_CONFIRMATION_REQUIRED`; buyurtma — `PRICE_MISSING`, `LINE_PAYLOAD_MISMATCH`, `ORDER_NOT_ASSIGNED`,
  `TICKET_ALREADY_CLAIMED`, `QTY_EXCEEDS_BUCKET`, `USE_RETURN_FLOW`, `PAYMENTS_MISMATCH`, `CUSTOMER_REQUIRED`,
  `DEBT_DUE_DATE_REQUIRED`, `REFUND_ALLOCATION_REQUIRED`, `UNFINISHED_ITEMS`, `ORDER_UNPAID`, `PRINT_ROUTING_MISSING`;
  davomat — `GPS_OUTSIDE`, `GPS_LOW_ACCURACY`, `GPS_STALE`, `GPS_CLOCK_SKEW`, `GPS_MOCKED`, `CHALLENGE_EXPIRED`,
  `ATTENDANCE_ALREADY_OPEN`; chop — `LEASE_LOST`, `DOCUMENT_SHA_MISMATCH`, `PAIRING_CODE_USED`, `AGENT_TOKEN_INVALID`;
  rasm — `IMAGE_CHECKSUM_MISMATCH`, `IMAGE_TYPE_INVALID`, `IMAGE_TOO_LARGE`, `IMAGE_IN_USE`, `STORAGE_UNAVAILABLE`.
- **Hodisalar:** `GET /events?cursor=` + jonli signal (docs/REALTIME.md). COOK faqat o'z bo'limlari hodisalarini, WAITER faqat
  o'ziga yo'naltirilgan `kitchen.item.ready` ni oladi.
- **Narx va chegirma:** taom narxi faqat serverdan (filial → kompaniya → umumiy); v2 da qator chegirmasi yo'q.

## 8. Hujjatlar

`docs/KITCHEN_V2.md` (kontrakt), `docs/KITCHEN.md` (v1 + v2 ko'rsatkichi), `docs/DATABASE_MAP.md` (v2 jadvallar),
`docs/REALTIME.md` (v2 hodisalari), `apps/retail_admin/api_docs.py` (teg «Oshxona v2»), `CLAUDE.md` (kod xaritasi).
