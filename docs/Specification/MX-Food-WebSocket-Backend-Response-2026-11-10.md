# MX Food — WebSocket backend: bajarilgan ish (javob)

Sana: 2026-11-10. Talab hujjati: `MX-Food-WebSocket-Backend-Requirements.md` (A va B qismlar).
Holat: **lokal kod tayyor, avtomatik testlar o'tdi; `new` branch'ga push → `market.mxsoft.uz` avtomatik deploy.** Staging'da ikki
haqiqiy Flutter client bilan o'lchov hali qilinmagan (Flutter integratsiyasi alohida ish — B12 oxirgi band).
Texnik tafsilot: `docs/REALTIME.md` → «Kitchen v2 WebSocket». Kod: `apps/kitchen/v2/events.py`, `apps/kitchen/v2/routes_ws.py`,
`apps/realtime/emitter.py`.

## 1. Endpoint va auth (A4, B3)

```
GET wss://market.mxsoft.uz/api/v1/kitchen/v2/ws?branch_id=12&cursor=<opaque>
Authorization: Bearer <access_token>
```
- `Authorization` sarlavhasi — asosiy yo'l; `?token=` faqat sarlavha yubora olmaydigan eski client uchun qabul qilinadi (loglanmaydi).
- Tenant tokendan aniqlanadi; `branch_id` server tekshiradi: xodim (CASHIER/WAITER/COOK/MANAGER/STOREKEEPER) faqat biriktirilgan
  filiali — boshqasi 4403; OWNER/CEO/ADMIN `branch_id` ni aniq beradi (bo'lmasa 4403 `BRANCH_REQUIRED`).
- Bir ulanish = bitta hisob + bitta filial doirasi. Filial/hisob almashsa client yangi ulanish ochadi.
- Umumiy `/api/v1/realtime/ws` **o'zgartirilmadi** (eski kassa/MXManager clientlari). Uning filtrsizligi alohida xavfsizlik masalasi
  sifatida qoladi; yangi kanalga umumiy `changed`/`station` signallari kirmaydi.

## 2. Xabarlar (A6, B4)

Hello:
```json
{"type":"hello","protocol_version":1,"connection_id":"ws-4c10b5ffd6","branch_id":12,"role":"CASHIER",
 "server_time":"2026-11-10T05:55:08Z","heartbeat_interval_seconds":30,"resume_supported":true,
 "resume_status":"accepted","cursor":"aWQ6MjA"}
```
`resume_status`: `fresh` (cursor berilmadi — faqat keyingi hodisalar), `accepted` (replay cursor'dan keyin), `resync_required`.

Hodisa (tekis, HTTP `GET /kitchen/v2/events` `EventOut` bilan bir xil):
```json
{"type":"kitchen.item.ready","event_id":"evt-1539","cursor":"aWQ6MTUzOQ","branch_id":12,"station_id":4,
 "order_id":321,"ticket_id":702,"version":8,"resource_type":"order","operation_id":"op-9c74…",
 "target_user_id":55,"occurred_at":"2026-11-10T08:00:01+00:00","payload":{"status":"READY"},
 "invalidate":["order","open_orders"]}
```
`version` — `resource_type` obyektining versiyasi (`order.changed`/`kitchen.item.ready` → order, `ticket.changed` → ticket); manbada
bo'lmasa `null`. `payload` — faqat id/holat; summa, telefon, token, GPS yo'q.

| Tur | resource_type | invalidate |
|---|---|---|
| `order.changed` | order | order, open_orders, map |
| `ticket.changed` | ticket | queue, ticket, order |
| `kitchen.item.ready` | order | order, open_orders |
| `availability.changed` | availability | availability, menu |
| `occupancy.changed` | place | map, open_orders |
| `reservation.changed` / `layout.changed` | reservation / layout | reservations, map / map, layout |
| `kitchen.day.closed` | day | day, availability |
| `attendance.changed` | attendance | attendance |
| `print.job.changed` | print_job | print_jobs, order |
| `image.ready` / `catalog.changed` / `settings.changed` | image / catalog / settings | catalog, menu / settings |
| **`sale.changed`** (yangi) | sale | sales, sale, till_summary, order |
| **`customer.balance.changed`** (yangi) | customer | customer, customers |
| **`sales_station.changed`** (yangi) | sales_station | sales_station, stations |
| **`cashbox.changed`** (yangi) | cashbox | cashboxes, payment_accounts |

Heartbeat: `{"type":"ping","id":"p-17"}` → `{"type":"pong","id":"p-17","server_time":…}`; server 30 s jimlikda `{"type":"ping"}`.
Resync: `{"type":"resync_required","code":"RESYNC_REQUIRED","reason":"CURSOR_EXPIRED|QUEUE_OVERFLOW","branch_id":12,"cursor":"<bosh>","resources":[…]}`.
Error: `{"type":"error","code":"AUTH_REQUIRED|AUTH_EXPIRED|SCOPE_CHANGED|HEARTBEAT_TIMEOUT|OVERLOADED|BRANCH_REQUIRED|NOT_FOUND|…","retryable":bool}`.

Close kodlari: **4401** auth (token yo'q / eskirgan / hisob-kompaniya bloki), **4403** doira (filial/rol o'zgardi yoki ruxsat yo'q),
**4408** heartbeat timeout (90 s clientdan hech narsa yo'q), **1013** vaqtinchalik bandlik (tenantga 500 ulanish), 1000 oddiy.
Handshake'dan oldin HTTP rad yo'q — hamma rad accept'dan keyin `error` + close (Flutter'da bir xil yo'l).
Doimiy 4401 da cheksiz reconnect qilinmasin: REST refresh → yangi token bilan ulanish.

## 3. Scope va permission matritsasi (A5, B6)

Bitta funksiya — `events.visible()` (jonli) va `events.sql_filter()` (replay/HTTP), ikkisi bir xil natija beradi (test bilan).

| Rol | Ko'radi | Ko'rmaydi |
|---|---|---|
| OWNER / MANAGER | tanlangan filialning hamma hodisalari + kompaniya miqyosidagi `customer.balance.changed`, `cashbox.changed`, `catalog.changed`, `settings.changed`, `image.ready` | boshqa filial |
| CASHIER | filial hodisalari (order/ticket/ready progress, joy, bron, chop, kun, mavjudlik) + `sale.changed`, `sales_station.changed` + kompaniya miqyosidagilar | boshqa filial; COOK vakolati berilmaydi (faqat ko'radi) |
| WAITER | filial hodisalari; `kitchen.item.ready` faqat `target_user_id` o'ziniki; `customer.balance.changed` | boshqa ofitsiant ready signali; `sale.changed`, `sales_station.changed`, `cashbox.changed` |
| COOK | o'z bo'limlari (`station_id ∈ a'zo`) hodisalari + bo'limsiz `ticket.changed`, `kitchen.item.ready`, `availability.changed`, `kitchen.day.closed`, `layout.changed` | boshqa bo'lim ticket/order; bo'limsiz `order.changed`, `occupancy`, bron, chop; sotuv/mijoz/kassa/smena |
| STOREKEEPER | filial hodisalari (katalog/rasm/sozlama) | sotuv/mijoz/kassa/smena |
| Noma'lum tur | — | hammaga (default-deny) |

Faol sessiya: har 30 s token muddati, hisob/kompaniya bloki, filial va COOK bo'limlari qayta tekshiriladi — maksimal kechikish 30 s.
Blok/muddat → 4401, filial/rol o'zgarishi → 4403 `SCOPE_CHANGED`; bo'lim a'zoligi o'zgarsa doira joyida yangilanadi.

## 4. Cursor, bootstrap, replay, resync (A7, B7)

- Cursor — HTTP `/kitchen/v2/events` bilan **bir xil** opaque id-cursor (`aWQ6…`); Redis stream id bu kanalda ishlatilmaydi.
- Ulanish: avval kanalga obuna → `hello` (hozirgi bosh `cursor`) → `cursor` bo'lsa DB'dan `id > cursor` ko'rinadiganlar tartib bilan
  → jonli. Jonli xabar faqat `id > last_sent` bo'lsa va bo'shliq bo'lmasa to'g'ridan-to'g'ri; bo'shliq bo'lsa avval DB (watermark
  avval olinadi, keyin qatorlar — oraliqdagi commit keyingi aylanishga qoladi, hech qachon tashlab yuborilmaydi).
- Yetkazish at-least-once: `event_id` takrorlanishi mumkin, client dedupe qiladi; exactly-once da'vo qilinmaydi.
- Cursor tarixdan eski (jadvalning eng eski qatori − 1 dan kichik), yaroqsiz yoki boshdan katta → `resync_required`
  (CURSOR_EXPIRED), `last_sent` = bosh: eski hodisalar qayta yuborilmaydi, client snapshot GET'larni oladi. Boshqa doiraning
  cursor'i hech qanday qo'shimcha ma'lumot bermaydi — replay baribir shu ulanish doirasi bilan filtrlanadi.
- Bootstrap poygasi: **ulan → `hello.cursor` ni saqla → snapshot GET'lar → shu cursor'dan keyingi hodisalar allaqachon oqimda** —
  snapshot paytidagi o'zgarish signal bo'lib keladi, yo'qolmaydi. HTTP sahifalashda `next_cursor=null` bo'lsa oxirgi item cursor'i saqlanadi.
- Retention: `kitchen_events` o'chirilmaydi (hozircha tozalash yo'q) — eski cursor amalda faqat qo'lda tozalashdan keyin eskiradi.
- Backpressure: chiquvchi navbat 500; to'lsa jim tashlanmaydi — navbat tozalanadi, `resync_required` (QUEUE_OVERFLOW), bosh cursor beriladi.

## 5. Atomarlik va durable yetkazish (A3.3, B8)

- Domen yozuvi + idempotency javobi + hodisa — bitta tranzaksiya (`kitchen_events`, avvalgidek). Kassir hodisalari
  (`sale.changed`, `customer.balance.changed`, `sales_station.changed`, `cashbox.changed`) ORM flush hooklari orqali o'sha
  tranzaksiyada outbox'ga yoziladi — POS, admin panel, 1C import, oshxona settlement — qaysi yo'ldan bo'lsa ham.
- Nashr faqat **tashqi commitdan keyin** (`apps/realtime/emitter.py`; savepoint yopilishi hisobga olinmaydi — rollbackdan hodisa
  chiqmaydi, `operation_id` to'liq bo'ladi). Bir hodisa jonli kanalga bir marta (`publish_pending` endi faqat zaxira).
- Commit bo'lgan, nashr bo'lmagan hodisa (Redis uzilgan, worker yiqilgan, boshqa worker): har ulanish 10 s da bir DB'dan
  `id > last_sent` ni tekshiradi — eventual yetkazish kafolati. Redis pub/sub saqlash manbasi emas.
- Hodisa biznes amalini qayta boshlamaydi; settlement stolni bo'shatmaydi, SERVED qilmaydi — REST qoidalari o'zgarmagan.

## 6. Printer oqimi (B9)

O'zgarmadi: `print.job.changed` mavjud outbox hodisasi (claim → document → begin → TPrints → result REST'da); SENDING/UNKNOWN
avtomatik tiklanmaydi (owner qarori, A12/B9). Socket faqat Windows worker'ni navbatni tekshirishga uyg'otadi; polling zaxira.

## 7. Deploy (A9)

- Redis bor: ko'p worker, pub/sub + har 10 s DB catch-up. Redis yo'q: jarayon ichidagi shina (bitta worker) + DB catch-up —
  boshqa worker hodisasi 10 s gacha kechikadi, yo'qolmaydi.
- Reverse proxy (Dokploy/Traefik): WebSocket Upgrade standart; idle timeout ≥ 120 s (server 30 s da ping beradi).
- Migratsiya kerak emas (jadval mavjud; `branch_id` allaqachon nullable). Ulanish chegarasi tenantga 500 (1013).
- Loglarda token/PII yo'q (`kitchen.ws` logger faqat kodlar/xatolar).

## 8. Testlar (A10, B11) — `tests/test_kitchen_ws.py`, real PostgreSQL

| Test | Nima tekshiradi |
|---|---|
| `test_visibility_rules` | tenant/filial/bo'lim/ofitsiant/rol/noma'lum tur matritsasi (`visible()`) |
| `test_replay_live_catchup_and_resync` | hello + cursor replay (tartib, filtr: boshqa filial/bo'lim/ofitsiant/noma'lum tur yo'q, kompaniya miqyosi bor); jonli nashr → faqat ko'rinadigan, replay bilan dublikat emas; nashr bo'lmagan hodisa DB catch-up bilan yetadi; ping/pong; cursor'siz — replay yo'q; eski va yaroqsiz cursor → resync_required, eski hodisa qayta kelmaydi; WAITER/COOK doiralari |
| `test_scope_and_auth_refusals` | boshqa filial → 4403; egasi filialsiz → 4403 BRANCH_REQUIRED; egasi filial bilan — hello; tokensiz → 4401 |
| `test_business_events_outbox_and_publish_once` | sotuv yaratish/bekor, mijoz balansi, smena yopish, kassa yaratish → outbox qatorlari; har biri jonli kanalga bir marta; HTTP `/events` kassirga beradi, oshpazga bermaydi |
| `test_kitchen_mutation_publishes_each_event_once` | oshxona mutatsiyasi (`open_order`) hodisalari bir marta nashr qilinadi, `operation_id` bilan |

Jami backend to'plami: 198 test (real Postgres), hammasi o'tdi. Latency o'lchovi (p95 ≤ 2 s) staging'da ikki client bilan
alohida qilinadi — lokal testda commit → ulanishga yetib kelish < 100 ms.

## 9. Flutter uchun eslatma (A8, B12)

Backend deploy'i o'z-o'zidan ekranni realtime qilmaydi: kassa/ofitsiant/oshpaz ilovasi socket lifecycle (account+company+branch
scope'ida cursor saqlash), `event_id` dedupe, bir necha signalni birlashtirib GET qilish, `resync_required` da snapshot va 4401 da
REST refresh → qayta ulanishni amalga oshiradi. Hozircha NaqdSavdoMobile oshxona rejimi UI yo'q (alohida vazifa).
