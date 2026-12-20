# Jonli ulanish (realtime)

Kassa dasturi va boshqa mijozlar serverdagi o'zgarishlarni **shu zahoti** oladi. Ikki yo'l bor, ikkalasi ham bitta oqimdan o'qiydi, shuning uchun WebSocket'siz ham hamma narsa ishlaydi (kechikish bilan).

## Oqim (Redis)

Har kompaniya (tenant) uchun Redis Stream `rt:{tenant_id}` (oxirgi ~2000 hodisa) va shu nomli pub/sub kanal. `apps/realtime/bus.py::publish` ikkalasiga yozadi. Redis bo'lmasa yoki ulanmasa — **xotira shinasi**: shu jarayonda oxirgi 2000 hodisa va shu jarayondagi WebSocket obunachilari (bitta `python app.py` jarayoni uchun to'liq yetarli; bir nechta worker'da Redis shart — `REDIS_URL`). HTTP API'lar har holda avvalgidek.

### Hodisalar

| type | qachon | maydonlar |
|---|---|---|
| `changed` | ORM commit'da tovar / narx / shtrix-kod / qoldiq / mijoz / kassa / aksiya o'zgarganda (API, admin panel, 1C yuk, sotuv, kirim, qaytarish — qayerdan bo'lsa ham) | `products`, `prices`, `barcodes`, `stocks` (product_id), `customers`, `cashboxes`, `promotions` — id ro'yxatlari, 200 tadan ko'p bo'lsa `more: true` |
| `label_request` | kassadan etiketka ro'yxati keldi (`POST /label-requests/`), chop etildi (`/printed`), qayta ochildi (`/reopen`) | `id`, `status` (NEW / PRINTED), `branch_id`, `document_id`, `item_count` |
| `no_barcode` | 1C shtrixsiz tovarlar navbatiga yozdi (`POST /sync/from-1c`, entity_type NO_BARCODE) | `added`, `updated`, `branch_ids` |
| `station` | sotuv nuqtasi holati o'zgarganda: smena ochildi/yopildi, kimdir egalladi/bo'shatdi (oddiy heartbeat hodisa bermaydi) | `station` — `StationStatusResponse` |
| `stations` | nuqtalar ro'yxati o'zgarganda (qo'shildi, nomi, faolligi, olib tashlandi) | — |
| `user` | xodimning kassa huquqi o'zgardi (sotish `can_sell`, chegirma `can_discount`, asosiy kassir `is_main_cashier`) — admin panel yoki menejer (`PATCH /user-manager/{id}`) | `user_id` — kassa o'z hisobi bo'lsa profilini qayta o'qiydi (qiymat xabarda emas, profilda) |

Har hodisada `at` (server vaqti) va oqimdan o'qilganda `id` (cursor).

`changed` hodisasi faqat **signal**: kassa dasturi uni olib `GET /api/v1/sync/catalog?updated_after=` (delta) / `GET /customers/` / `GET /cashboxes/` ni chaqiradi. Shu bois id'lar informatsion; ma'lumot hajmi kanal orqali ketmaydi.

Emitter: `apps/realtime/emitter.py` — SQLAlchemy `after_flush` (yig'adi) + `after_commit` (tarqatadi) — `app.py` lifespan'da `install()`.

## WebSocket — `GET /api/v1/realtime/ws?token=<token>`

(`Authorization: Bearer` sarlavhasi ham bo'ladi.) Ulangach:

```json
{"type":"hello","cursor":"1726480000000-0","server_time":"…","user_id":3,"branch_id":14}
```

so'ng hodisalar JSON qator sifatida. Mijoz `{"type":"ping"}` yuborsa `{"type":"pong"}`; server 30 s jimlikdan keyin `{"type":"ping"}` yuboradi. Yaroqsiz token — 4401 bilan yopiladi. Uzilib qayta ulanganda `hello.cursor` dan oldingi `cursor` bilan `GET /realtime/events?since=` chaqirib o'tkazib yuborilganlar tiklanadi.

## So'rov bilan — `GET /api/v1/realtime/events?since=<cursor>&limit=200`

WebSocket'siz rejim. `since`siz chaqirilsa faqat hozirgi `cursor` qaytadi (hodisa yo'q); keyin har 15–60 soniyada shu cursor bilan so'raladi, javobdagi `cursor` keyingisiga yuboriladi. `since=0-0` — oqim boshidan.

## MXManager

`mx_manager/scale/realtime.py`: kirishdan keyin bitta WebSocket (stdlib mijoz, `scale/ws.py`) ochiladi; `changed`
(tovar, narx, shtrix-kod, qoldiq, aksiya) → 0,7 s ichida bitta katalog delta-sinxroni + tarozi fayllari; `label_request` →
«Kelganlar» sinxroni (avtomatik chop etish bilan); `no_barcode` → «Shtrixsiz tovarlar» sinxroni. Uzilsa 1→30 s orasida
qayta ulanadi, qayta ulangach uchala manbani bir marta tortadi; WebSocket 3 marta ketma-ket o'tmasa 60 s davomida
`events?since=` bilan har 3 s so'raydi. Taymer bo'yicha yangilash zaxira sifatida qoladi. Holat: Tarozi sahifasi va
oynaning pastki «Jonli» nuqtasi, `GET /api/scale/status` → `realtime`.

## Kassa dasturi

`RealtimeService`: login'dan keyin WebSocket'ga ulanadi (sozlamalarda «Jonli ulanish» o'chirilishi mumkin), uzilsa 2→30 s orasida qayta uradi va shu paytda `events` so'rovi bilan (30 s) ishlaydi. `changed` → 1,5 s ichida bitta delta-sinxronlash; `station` → o'z nuqtasi bo'lsa holat darhol qo'llanadi (smena yopilsa «Kassa yopiq» sahifasi); `stations` → nuqtalar ro'yxati. Ulanish yo'q bo'lsa avvalgidek offline: mahalliy katalog, sotuvlar navbatda.

## `negative_sale` — 2026-10-06

Sotuv (POST /sales/ yoki /sync/pos) biror tovar qoldig'ini 0 dan pastga tushirsa, commitdan keyin jonli kanalga
`{"type": "negative_sale", "sale": {id, external_id, branch_id, warehouse_id, warehouse, cashier_id, cashier, station,
sold_at, total_amount}, "lines": [{product_id, external_id, name, unit, is_weighted, barcode, barcodes, category,
mxik_code, quantity, price, amount, stock_before, stock_after}]}` nashr qilinadi — faqat minusga tushgan qatorlar.
MXManager uni Telegram botga yuboradi (docs/TELEGRAM.md MXManager'da).

## `kitchen_order`, `kitchen_layout` — 2026-10-29 (oshxona)

Stol buyurtmasi o'zgarganda (commitdan keyin):
`{"type": "kitchen_order", "action": "opened|updated|items_added|item_updated|item_removed|moved|closed|cancelled",
"order_id", "external_id", "table_id", "branch_id", "status", ...}` — yopilganda `sale_id`, `sale_external_id`;
ko'chirishda `from_table_id`; qator o'zgarishida `item_id`, `item_status`. Xona/stol tuzilmasi o'zgarganda (API yoki
admin panel): `{"type": "kitchen_layout", "action": "hall_created|hall_updated|hall_deleted|table_created|table_updated|table_deleted",
"hall_id"?, "table_id"?, "branch_id"}`. Kassa (oshxona rejimi) shu hodisada `GET /kitchen/map` ni, oshxona ekrani
`GET /kitchen/queue` ni qayta so'raydi. Batafsil: docs/KITCHEN.md.

## Kitchen v2 — `GET /api/v1/kitchen/v2/events` (outbox) + jonli signal

V2 hodisalari domen yozuvi bilan **bitta tranzaksiyada** `kitchen_events` jadvaliga yoziladi; mijoz ularni kursor bilan
tortadi (`next_cursor`; tarix tugasa 409 RESYNC_REQUIRED → snapshot). Commitdan keyin o'sha hodisa jonli kanalga signal
bo'lib ham chiqadi (`type`, `event_id`, `cursor`, `branch_id`, `station_id`, `order_id`, `ticket_id`, `version`,
`target_user_id` — PII/moliya yo'q); signal kelganda mijoz `events` yoki tegishli GET'ni qayta so'raydi. Turlar:
`layout.changed`, `reservation.changed`, `occupancy.changed`, `order.changed`, `ticket.changed` (bo'lim bo'yicha — COOK
faqat o'z bo'limlarini oladi), `kitchen.item.ready` (faqat biriktirilgan ofitsiantga), `availability.changed`,
`kitchen.day.closed`, `attendance.changed`, `print.job.changed`, `image.ready`. Batafsil: docs/KITCHEN_V2.md.

## Kitchen v2 WebSocket — `WSS /api/v1/kitchen/v2/ws` (2026-11-10)

Ofitsiant, oshpaz, kassir, menejer va egasi uchun **filtrlangan, replay'li** jonli oqim (spec:
docs/Specification/MX-Food-WebSocket-Backend-Requirements.md; javob: docs/Specification/MX-Food-WebSocket-Backend-Response-2026-11-10.md).
Umumiy `/realtime/ws` o'zgarmagan — eski kassa/MXManager clientlari avvalgidek ishlaydi.

```
GET wss://market.mxsoft.uz/api/v1/kitchen/v2/ws?branch_id=12&cursor=<opaque>
Authorization: Bearer <access_token>          (moslik uchun ?token= ham qabul qilinadi; afzali sarlavha)
```

- **Doira**: bir ulanish = bitta hisob + bitta filial. Tenant tokendan; xodim faqat biriktirilgan filiali (boshqasi — 4403),
  OWNER/CEO/ADMIN `branch_id` ni aniq beradi (bo'lmasa 4403 `BRANCH_REQUIRED`). Rad accept'dan keyin `{"type":"error","code":…}`
  va close.
- **Ko'rinish** — `apps/kitchen/v2/events.py` `visible()`/`sql_filter()`, HTTP `/kitchen/v2/events` bilan **bitta funksiya**,
  replay'da ham, jonli oqimda ham: faqat o'z filiali; COOK — o'z bo'limlari + bo'limsiz oshxona signallari
  (`ticket.changed`, `kitchen.item.ready`, `availability.changed`, `kitchen.day.closed`, `layout.changed`); WAITER —
  `kitchen.item.ready` faqat o'ziga yo'naltirilgani; `sale.changed`/`sales_station.changed`/`cashbox.changed` — OWNER/MANAGER/CASHIER,
  `customer.balance.changed` — + WAITER; kompaniya miqyosidagi hodisa (`branch_id: null`) faqat shu resursni o'qiy oladigan rollarga;
  noma'lum tur — default-deny. Umumiy `changed`/`station` signallari bu kanalga kirmaydi.
- **Xabarlar** (tekis konvert, `EventOut` bilan bir xil):
  `hello` — `protocol_version: 1`, `connection_id`, `branch_id`, `role`, `server_time`, `heartbeat_interval_seconds: 30`,
  `resume_supported: true`, `resume_status: fresh | accepted | resync_required`, `cursor` (hozirgi bosh).
  Hodisa — `type`, `event_id` (`evt-<id>`), `cursor`, `branch_id`, `station_id`, `order_id`, `ticket_id`, `version`,
  `resource_type` (qaysi obyektning versiyasi: order/ticket/place/sale/…), `operation_id`, `target_user_id`, `occurred_at`,
  `payload` (faqat id/holat), `invalidate` (qayta o'qiladigan ro'yxatlar — maslahat). PII, summa, token, GPS yo'q.
  `{"type":"ping","id":"p-1"}` → `{"type":"pong","id":"p-1","server_time":…}`; server 30 s jimlikda o'zi `ping` yuboradi.
  `{"type":"resync_required","code":"RESYNC_REQUIRED","reason":"CURSOR_EXPIRED|QUEUE_OVERFLOW","branch_id","cursor","resources":[…]}`.
  `{"type":"error","code":"AUTH_REQUIRED|AUTH_EXPIRED|SCOPE_CHANGED|HEARTBEAT_TIMEOUT|OVERLOADED|<V2 kod>","retryable":bool}`.
- **Cursor / replay**: `cursor` — HTTP `/events` bilan bir xil opaque id-cursor (Redis id emas). Ulanishda avval obuna, keyin
  `kitchen_events` dan `id > cursor` ko'rinadiganlar tartib bilan, so'ng jonli oqim — oraliqda hodisa yo'qolmaydi, jonli
  xabar id bo'yicha tartiblanadi (bo'shliq sezilsa avval DB'dan). Yetkazish at-least-once: client `event_id` bilan dedupe qiladi.
  Cursor tarixdan eski/yaroqsiz/boshqa doiradan → `resync_required` (CURSOR_EXPIRED), oqim hozirgi boshdan davom etadi —
  client snapshot GET'larni qayta oladi. **Bootstrap tartibi**: ulan → `hello.cursor` (watermark) → snapshot GET'lar →
  replay/jonli hodisalar shu watermark'dan keladi (snapshot olish paytidagi o'zgarish ham signal bo'ladi).
- **Durable**: hodisa domen yozuvi bilan bitta tranzaksiyada `kitchen_events` ga yoziladi (commit bo'lmasa — yo'q); nashr
  commitdan keyin (`apps/realtime/emitter.py`, savepoint yopilishida emas). Har 10 s (va bo'shliq sezilganda) socket DB'dan
  `id > last_sent` ni tekshiradi — Redis uzilgan, worker yiqilgan, boshqa worker nashr qilmagan hodisa ham yetadi.
- **Sessiya**: har 30 s token (muddati), hisob/kompaniya bloki, filial va COOK bo'limlari qayta tekshiriladi → 4401 `AUTH_EXPIRED`,
  4403 `SCOPE_CHANGED` (client REST refresh'dan keyin yangi token bilan qayta ulanadi; refresh socket orqali emas).
- **Heartbeat/backpressure**: clientdan 90 s hech narsa kelmasa 4408; chiquvchi navbat (500) to'lsa jim tashlanmaydi —
  navbat tozalanadi, `resync_required` (QUEUE_OVERFLOW). Tenant bo'yicha 500 ulanish — 1013.
- **Close kodlari**: 4401 auth, 4403 doira/ruxsat, 4408 heartbeat, 1013 vaqtinchalik bandlik, 1000 oddiy yopilish.
- **Kassir hodisalari** (durable outbox, qaysi yo'ldan yozilganidan qat'i nazar — POS, admin, 1C, oshxona):
  `sale.changed` (`payload.kind`: created|cancelled|updated|returned|return_cancelled, `sale_id`, `external_id`, `status`,
  `customer_id`, `sales_station_id`), `customer.balance.changed` (`customer_id`; filialsiz), `sales_station.changed`
  (`sales_station_id`, `is_open`, `is_active`), `cashbox.changed` (`cashbox_id`, `branch_id`, `is_active`; filialsiz).
  Chop: mavjud `print.job.changed`. Settlement/return oshxona oqimida avvalgidek `order.changed` ham beradi.
- **Deploy**: Redis bilan ko'p worker ham ishlaydi (pub/sub + DB catch-up); Redis bo'lmasa — jarayon ichidagi shina + DB
  catch-up (10 s gacha kechikish). Reverse proxy WebSocket Upgrade va ≥ 120 s idle timeout.

## `customer_order` — 2026-10-29 (mijoz buyurtmasi, yig'uvchi)

Mijoz (mobil) buyurtmasi yaratilganda, yig'uvchi olganda/bo'shatganda/qator belgilaganda/yakunlaganda, kassir qabul
qilganda yoki bekor bo'lganda kompaniya kanaliga `{"type": "customer_order", "action": "created|picking|item|released|picked|
accepted|cancelled|courier|delivered|confirmed|photo", "order_id", "status", "branch_id", "picker_id", "picker_name", "total_amount"}` nashr qilinadi
(signal — kassa/yig'uvchi ilovasi `GET /api/v1/orders/picking` navbatini qayta so'raydi; `item` da `item_id` ham bor).
