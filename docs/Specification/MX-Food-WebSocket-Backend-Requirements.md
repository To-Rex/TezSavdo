# MX Food — WebSocket backend talablari (oshxona + kassir, yagona hujjat)

Sana: 2026-11-09

Bu hujjat ikki avvalgi faylni mazmunini o‘zgartirmasdan birlashtiradi:

- **A qism** — oshxona (ofitsiant va oshpaz) WebSocket integratsiyasi talablari (`MX-Food-Kitchen-WebSocket-Backend-Requirements.md`).
- **B qism** — kassir uchun WebSocket backend talablari (`MX-Food-Cashier-WebSocket-Backend-Requirements.md`). Bu qism A qismdagi talablarni kassir oqimlari bilan kengaytiradi.

**Mundarija**

- A qism: A1 Kerakli natija · A2 Hozir kodda mavjud asoslar · A3 Aniqlangan bo‘shliqlar · A4 Alohida kitchen WebSocket · A5 Server filtrlashi · A6 Message kontrakti · A7 Reconnect, replay va snapshot · A8 Flutter yangilashi uchun event xaritasi · A9 Deploy va ekspluatatsiya · A10 Qabul testlari · A11 Backendchi topshiradigan natija · A12 Vazifa doirasidan tashqari
- B qism: B1 Maqsad va chegara · B2 Kassir ekranlari qachon yangilanadi · B3 Endpoint va autentifikatsiya · B4 Umumiy message shakli · B5 Event katalogi · B6 REST va WebSocket scope · B7 Replay, reconnect va snapshot · B8 Mutation va event atomarligi · B9 Printer oqimi · B10 Heartbeat va xatolar · B11 Qabul testlari · B12 Backendchi yakuniy natijasi

---

# A QISM — Oshxona WebSocket integratsiyasi uchun backend talablari

Sana: 2026-11-09  
Maqsad: ofitsiant va oshpaz ekranlarini qo‘lda yangilamasdan sinxronlash.  
Holat: lokal backend kodining read-only tahlili asosidagi taklif. Production deploy va real WebSocket ulanishi tekshirilmagan. Quyidagi yangi endpoint va message shakllari **taklif**, mavjud kontrakt deb qabul qilinmasin.

## A1. Kerakli natija

- Ofitsiant buyurtma yuborsa, tegishli oshpaz navbati yangilanadi.
- Oshpaz claim/start/partial ready qilsa, tegishli ticket/order ekranlari yangilanadi.
- Taom tayyor bo‘lsa, tegishli ofitsiant buni ko‘radi.
- Porsiya kirimi, rezerv, topshirish yoki bekor qilishdan keyin mavjud miqdor yangilanadi.
- Joy bandligi va release holati tegishli filial ekranlarida yangilanadi.
- Aloqa uzilib qaytsa, o‘tkazib yuborilgan o‘zgarishlar tiklanadi.

Bu vazifa Firebase, mobil background push yoki Telegram emas. Ochiq ilova ekranlariga realtime signal berish kerak. HTTP orqali biznes yozishlar, idempotency va expected_version mexanizmlari saqlanadi.

## A2. Hozir kodda mavjud asoslar

| Qism | Dalil / holat |
|---|---|
| Umumiy WebSocket | `apps/realtime/routes.py`, `/realtime/ws`: token autentifikatsiyasi, hello, ping/pong, tenant kanaliga obuna |
| Umumiy event polling | `/realtime/events?since=...`, Redis stream cursor |
| Oshxona event polling | `apps/kitchen/v2/routes_core.py`, `/kitchen/v2/events`: branch, COOK station va WAITER ready-target filtrlari |
| Oshxona event jadvali | `apps/kitchen/v2/models.py`, `KitchenEvent` |
| Event yaratish | `apps/kitchen/v2/transport.py`, `emit()` tranzaksiya ichida yozadi |
| Commitdan keyin signal | `idempotent()` commit’dan keyin `publish_pending()` chaqiradi |
| Tarqatish | `apps/realtime/bus.py`: Redis Stream + pub/sub; Redis bo‘lmasa process-local fallback |

Asosiy eventlar allaqachon bor: `order.changed`, `ticket.changed`, `kitchen.item.ready`, `availability.changed`, `occupancy.changed`, `reservation.changed`, `layout.changed`, `kitchen.day.closed`. Katalog/rasm/sozlamalarda ham signallar mavjud.

## A3. Aniqlangan bo‘shliqlar

### A3.1. WebSocket’da tenant ichidagi scope filtri yo‘q

Umumiy WebSocket tenant kanalidan kelgan payload’ni foydalanuvchiga bevosita uzatadi. `hello` ichidagi branch_id filtr emas. Yuborish yo‘lida branch, station, target_user_id va eventga tegishli permission tekshiruvi topilmadi.

Oqibat: bir kompaniyaning boshqa filiali/bo‘limi hodisalari yoki boshqa ofitsiantga tegishli ready signali yetib borishi mumkin. Payload faqat IDlardan iborat bo‘lsa ham bu ruxsat masalasini yo‘qotmaydi. Flutter’da yashirish serverdagi filtr o‘rnini bosa olmaydi.

### A3.2. Ulangan sessiya uchun revocation tekshiruvi yo‘q

Umumiy WS autentifikatsiyasi ulanishda bajariladi. Keyingi forwarding davomida token muddati, akkaunt/kompaniya/filial bloklanishi yoki role/station membership o‘zgarishiga qayta tekshiruv topilmadi.

### A3.3. Cursor va ulanish poygasi

- Umumiy Redis cursor va KitchenEvent cursor bir xil emas; aralashtirish mumkin emas.
- Umumiy WS pub/sub payload’ida Redis stream ID yo‘q; HTTP umumiy events uni `id` sifatida qo‘shadi.
- Kitchen signali esa o‘z `event_id` va `cursor`ini olib yuradi.
- Hozir `hello` cursor obunadan oldin olinadi. Oraliqdagi event replay qilinmasa yo‘qolishi mumkin.
- Redis stream cheklangan, local queue to‘lsa hodisa jim tashlanadi. Snapshot/resync qoidasi zarur.
- Publish DB commitdan keyin bajariladi; shu orada process yiqilsa DB eventi bor, push bo‘lmasligi mumkin. Durable event jadvali tiklash uchun ishlatilishi kerak.

## A4. Tavsiya: alohida kitchen WebSocket

Eski NaqdSavdoMobile/web clientlarini buzmaslik uchun yangi endpoint tavsiya qilinadi:

```text
WSS /api/v1/kitchen/v2/ws?branch_id=12&cursor=<opaque-kitchen-cursor>
Authorization: Bearer <access_token>
```

- Flutter Android/Windows Authorization header yubora oladi. Token URL query yoki loglarda yurmasin.
- Tenant/company token va server kontekstidan aniqlanadi, client bergan tenant_id ishonchli emas.
- OWNER o‘z kompaniyasidagi faol filialni aniq tanlaydi.
- Xodim faqat server biriktirgan filialda ishlaydi; boshqasini so‘rasa rad etiladi.
- Bir ulanish = bitta autentifikatsiyalangan account va branch scope.
- Filial/akkaunt almashganda eski socket yopiladi, yangi scope uchun yangi ulanish ochiladi.
- Mavjud umumiy `/realtime/ws` ushbu vazifada eski clientlarni buzadigan tarzda o‘zgartirilmasin. Uning yuqoridagi scope kamchiligi alohida xavfsizlik qarori sifatida qayd etilsin; yangi endpoint uni avtomatik tuzatmaydi.

Muqobil endpoint tanlansa ham quyidagi xavfsizlik va replay kafolatlari bir xil bo‘lishi kerak.

## A5. Server filtrlashi

HTTP kitchen events va yangi WS uchun bitta umumiy visibility funksiyasi ishlatilsin. Hozirgi HTTP filtrini boshlang‘ich asos deb olib, permission va target tekshiruvlari ham audit qilinsin.

| Scope | Qoida |
|---|---|
| Tenant/company | Boshqa kompaniya hodisasi hech qachon yuborilmaydi |
| Branch | Faqat ulanishning ruxsat etilgan filiali |
| COOK | Faqat biriktirilgan stationlar; bo‘limsiz umumiy signallar aniq allowlist bilan |
| WAITER | `kitchen.item.ready` faqat target_user_id mos bo‘lsa; boshqa eventlar tegishli read permission/scope asosida |
| OWNER/MANAGER | Amaldagi scope va permission doirasida; OWNER ham tanlangan branch oqimini oladi |
| Boshqa rollar | Faqat mavjud server permission modeli ruxsat bergan eventlar |

Filtrlash replay’da ham, yangi push’da ham bajarilsin. Client yuborgan station/user filtrlariga ishonib vakolat berilmasin. Noma’lum event turi default-deny bo‘lsin.

Server role/station/branch vakolatlari o‘zgarganda eskirgan cached ruxsat bilan event yubormasin. Token expiry/revoke va blok holatlari uchun tekshiruv mexanizmi, uning maksimal kechikishi hujjatlashtirilsin. Qayta login/refreshdan keyin client yangi token bilan qayta ulanadi; socket orqali biznes write yoki token yangilash protokoli zarur emas.

## A6. Taklif etilgan message kontrakti

### Hello

```json
{
  "type": "hello",
  "protocol_version": 1,
  "branch_id": 12,
  "server_time": "2026-11-09T08:00:00Z",
  "heartbeat_interval_seconds": 30,
  "resume_supported": true
}
```

### Hodisa

`EventOut` bilan mos tekis envelope saqlansin:

```json
{
  "type": "kitchen.item.ready",
  "event_id": "evt-1539",
  "cursor": "<opaque-kitchen-cursor>",
  "branch_id": 12,
  "station_id": 4,
  "order_id": 321,
  "ticket_id": 702,
  "version": 8,
  "resource_type": "order",
  "operation_id": "<operation-id>",
  "occurred_at": "2026-11-09T08:00:01Z"
}
```

`resource_type` — yangi taklif etilgan aniqlashtirish. Qo‘shilmasa event turi bo‘yicha `version` qaysi obyektga tegishli ekanligi jadvalda aniq hujjatlashtirilsin. `ticket.changed` ticket versiyasi bilan `kitchen.item.ready`/order versiyasi aralashtirilmasin. Versiyasi yo‘q hodisada `null` ruxsat etiladi.

Event o‘zgarish signalidir. To‘liq chek, moliyaviy summalar, telefon, token yoki GPS koordinatalari broadcast qilinmasin. Flutter signal bo‘yicha ruxsat tekshiriladigan mavjud GET endpointdan joriy holatni oladi; miqdor/pulni eventdan taxminan o‘zgartirmaydi.

### Heartbeat

```json
{"type":"ping"}
```

```json
{"type":"pong","server_time":"2026-11-09T08:00:30Z"}
```

Heartbeat timeout va uzilish qoidasi hujjatlashtirilsin. Har yangi event uchun barcha ro‘yxatlarni qayta yuborish kerak emas.

### Resync/error

```json
{
  "type": "resync_required",
  "code": "RESYNC_REQUIRED",
  "reason": "CURSOR_EXPIRED",
  "branch_id": 12
}
```

```json
{
  "type": "error",
  "code": "AUTH_EXPIRED",
  "retryable": false
}
```

Taklif etilgan close kodlari: 4401 auth/session; 4403 scope/permission; 1013 vaqtinchalik server bandligi. Yakuniy kod va message jadvali backendchi tomonidan tasdiqlansin. Handshake’dan oldingi HTTP rad va accept’dan keyingi WS close alohida hujjatlashtirilsin.

## A7. Reconnect, replay va snapshot

1. Kitchen HTTP events bilan bitta opaque cursor semantikasi ishlatilsin. Redis ID bilan aralashtirilmasin.
2. Qayta ulanishda cursor’dan KEYINGI ko‘rinadigan eventlar tartib bilan qaytarilsin.
3. Replay → live o‘tish orasida event yo‘qolmasin. Avval obuna/buffer, keyin DB catch-up kabi yechim yoki ekvivalent atomar watermark mexanizmi ishlatilsin.
4. Yetkazish at-least-once bo‘lishi mumkin; duplicate `event_id` clientda ajratiladi. Exactly-once da’vosi talab qilinmaydi.
5. Cursor tarixdan eski yoki noto‘g‘ri scope’da bo‘lsa to‘liq resync talab qilinsin. Boshqa scope cursor’i ma’lumotga ruxsat bermasligi shart.
6. Birinchi ulanishda snapshot bilan eventlar orasida ham poyga bo‘lmasin. Bootstrap watermark → snapshot GET → shu watermark’dan replay tartibi yoki ekvivalent xavfsiz tartib hujjatlashtirilsin. “Snapshot ol, keyin hozirgi cursor’ni ol” usuli oraliq o‘zgarishni yo‘qotishi mumkin.
7. HTTP sahifalashda `next_cursor=null` bo‘lsa oxirgi item cursor’ini saqlash, empty javobda oldingisini saqlash qoidasi yozilsin. Kerak bo‘lsa scope-bound high-watermark alohida maydon bilan berilsin.
8. Backpressure’da jim event tashlash o‘rniga resync/uzilish bilan tiklanadigan holat qaytarilsin. Queue cheksiz o‘smasin.
9. Worker/process qayta ishga tushganda yoki Redis uzilganda durable KitchenEvent orqali yetishmagan signal tiklansin. Commit bo‘lgan, publish bo‘lmagan eventni eventual yetkazish mexanizmi bo‘lsin.

## A8. Flutter yangilashi uchun event xaritasi

| Event | Qayta o‘qiladigan holat |
|---|---|
| `order.changed` | Tegishli order/detail va ochiq buyurtmalar |
| `ticket.changed` | Oshpaz queue va tegishli ticket |
| `kitchen.item.ready` | Tegishli ofitsiant orderidagi tayyor/topshiriladigan miqdor |
| `availability.changed` | Filial menyusi va tegishli kunlik mavjudlik |
| `occupancy.changed` | Stollar xaritasi |
| `reservation.changed`, `layout.changed` | Bron/xarita yoki tegishli sozlamalar |
| `kitchen.day.closed` | Kun holati va miqdor yozish imkoniyati |
| `catalog.changed`, `image.ready` | Katalog/menyu proyeksiyasi |

Client bir necha ketma-ket signalni birlashtirib GET qiladi. Draft, scroll, tanlangan ticket va durable pending saqlanadi. Signal hech qachon buyurtma/to‘lov/print mutation’ini qayta yubormaydi. Bu qism Flutter’da bajariladi; backend event semantikasini aniq beradi.

## A9. Deploy va ekspluatatsiya

- `market.mxsoft.uz` reverse proxy WebSocket Upgrade va uzoq ulanishni qo‘llasin.
- WSS/TLS ishlasin; heartbeat’ga mos proxy idle timeout belgilang.
- Ko‘p worker’da Redis/shared event transport zarur; process-local fallback boshqa worker eventlarini kafolatlamaydi. Redis yo‘q holat uchun degrade/resync tartibi yozilsin.
- Ulanish limiti, reconnect flood va sekin client backpressure himoyasi bo‘lsin.
- DB session/transaction butun socket umri davomida ochiq qolmasin.
- Auth header/token va PII logga tushmasin.
- Ulanishlar soni, auth radlari, reconnect, event lag, replay/resync va queue overflow bo‘yicha maxfiy ma’lumotsiz monitoring bo‘lsin.

## A10. Majburiy qabul testlari

- Ikki tenant, ikki filial, ikki station: ruxsatsiz event yetib bormaydi.
- Bir filialdagi ikki ofitsiant: ready-target tegishli ofitsiantgagina boradi.
- COOK o‘z station eventini oladi, boshqa station ticket/order identifikatorini olmaydi.
- Har muhim mutation: open/send/claim/start/partial-ready/handover/cancel/release/receipt/day-close eventlari va versiya semantikasi tekshiriladi.
- Rollback hodisa yubormaydi; commitdan oldin hodisa ko‘rinmaydi.
- Token expire/revoke, user/company/branch block va station membership o‘zgarishi faol socket’da kuchga kiradi.
- Replay va live o‘tish orasidagi event yo‘qolmaydi; bir xil event takror kelsa ID bir xil.
- Reconnect, eski cursor, noto‘g‘ri cursor va boshqa scope cursor’i tekshiriladi.
- Redis uzilishi, worker restart va commitdan keyin publish muvaffaqiyatsizligi tiklanadi.
- Slow consumer/queue overflow resync bilan hal qilinadi.
- Eski HTTP route va NaqdSavdoMobile/web oqimlari regressiyaga uchramaydi.
- Staging’da ikkita haqiqiy client: ofitsiant send → cook queue; cook ready → waiter detail. Kechikish o‘lchanadi.

Taklif etilgan maqsad: sog‘lom staging ulanishida commitdan event yetib kelishigacha p95 ≤2 soniya. Bu o‘lchangan natija emas; yakuniy SLA test muhiti va yuk bilan kelishilsin. Flutter GET/render vaqti alohida o‘lchansin.

## A11. Backendchi topshiradigan natija

1. Aniq WSS URL va auth usuli.
2. Message misollari, event turlari va har bir `version` obyektining ma’nosi.
3. Scope/permission va faol sessiya revocation qoidalari.
4. Cursor, bootstrap, replay, resync va retention muddati.
5. Error/close kodlari va client reconnect tartibi.
6. Test nomlari va haqiqiy natijalari.
7. Redis/proxy/worker sozlash talablari; migration kerakmi yoki yo‘qmi.
8. Commit va **kodda tayyor / staging’da tekshirildi / production’ga deploy qilindi** holatlari alohida.
9. Test uchun ajratilgan company/branch/accountlar — credentiallarni hujjat yoki Gitga yozmasdan xavfsiz kanal orqali.

## A12. Vazifa doirasidan tashqari

Firebase/push, Telegram, background GPS, order GPS sharti, offline yozuv navbati, yangi rol/provisioning modeli va avtomatik SENDING printer recovery qo‘shilmaydi. Realtime ulash mavjud biznes qoidalarini almashtirmaydi.

*A qism izohi:* Ushbu qism backendchiga texnik talab sifatida yuborish uchun yaratilgan. `C:\dev\savdo` ichidagi to‘rt loyiha o‘zgartirilmadi; backend testlari yoki serveri ishga tushirilmadi.

---

# B QISM — Kassir uchun WebSocket backend talablari

Sana: 2026-11-09

Holat: backendchiga implementatsiya uchun TAKLIF. Quyidagi yangi message va endpoint shakllari amaldagi/deploy qilingan kontrakt deb qabul qilinmasin. Bu qism avval yuborilgan oshxona talablarini (ushbu hujjatning **A qismi**, ilgari `MX-Food-Kitchen-WebSocket-Backend-Requirements.md`) kassir oqimlari bilan kengaytiradi. Backend kodi bu vazifada o‘zgartirilmadi.

## B1. Maqsad va chegara

Ofitsiant, oshpaz va kassir bitta buyurtmaning joriy holatini qo‘lda refresh qilmasdan ko‘rishi kerak. Kassir Windows, Android va planshetda bir xil server ruxsatlari bilan ishlaydi.

WebSocket faqat o‘zgarish signallarini yetkazadi. Buyurtma ochish/yuborish, settlement, qarz undirish, qaytarish/reversal, prebill, COPY va smena ochish/yopish mavjud REST route’lari orqali qoladi. Ularning idempotency, expected_version, audit va permission qoidalari o‘zgarmaydi. WebSocketdan pul yozish yoki avtomatik qayta to‘lash kiritilmasin.

Mavjud NaqdSavdoMobile/web clientlari buzilmasin. Yangi smena modeli, shift_id majburiyati, Firebase, Telegram yoki offline yozuv navbati talab qilinmaydi.

## B2. Kassir ekranlari qachon yangilanadi

| O‘zgarish | Kassirda yangilanadigan qism |
|---|---|
| Ofitsiant order ochdi, qator yubordi yoki bekor qildi | Stollar, ochiq hisoblar, order tafsiloti va server jami |
| Oshpaz qisman tayyor qildi / taom topshirildi | Order qatorlari va oshxona progressi |
| Ofitsiant almashtirildi | Orderdagi xodim va tegishli ro‘yxatlar |
| Settlement, aralash to‘lov yoki nasiya bajarildi | Hisob, sotuvlar, kassa ko‘rsatkichlari, kerak bo‘lsa mijoz qarzi |
| Qarz undirish / return / reversal bajarildi | Mijoz balansi, sotuv tafsiloti, order va ruxsat etilgan hisobotlar |
| Prebill so‘raldi yoki print job holati o‘zgardi | Chop etish navbati va orderdagi prebill holati |
| Asosiy kassir nuqtani ochdi/yopdi yoki Z oldi | Shu nuqtadagi smena holati va tegishli amallar |
| Joy band bo‘ldi, bron yoki release bajarildi | Joy xaritasi va hisoblagichlar |
| Porsiya/narx/rasm/faollik o‘zgardi | Stolsiz savdo menyusi va mavjudlik |
| To‘lov hisobi faol holati/turi o‘zgardi | To‘lov formasi hisoblari; tanlangan hisob qayta tekshiriladi |

Settlement stolni o‘z-o‘zidan bo‘shatmasin, tayyor bo‘lmagan taomni SERVED qilmasin. Realtime mavjud biznes chegaralarini saqlaydi.

## B3. Endpoint va autentifikatsiya

Tavsiya: ofitsiant/oshpaz uchun taklif qilingan kitchen WebSocket’ni CASHIER roli uchun ham kengaytirish. Alohida, takror kassir socket zarur emas.

```http
GET wss://market.mxsoft.uz/api/v1/kitchen/v2/ws?branch_id=12&cursor=<opaque-cursor>
Authorization: Bearer <access_token>
```

- Bir ulanish bitta kompaniya va bitta filial kontekstida ishlaydi.
- Tenant token orqali aniqlanadi; query’dagi branch server tomonidan tekshiriladi.
- CASHIER faqat biriktirilgan filialga kiradi. Sotuv nuqtasi cheklovi mavjud bo‘lsa, u ham serverda tekshiriladi.
- OWNER/CEO faqat o‘z kompaniyasidagi tanlangan filialni ko‘radi.
- Oddiy kassirga `is_main_cashier` vakolati berilmaydi. X/Z va smena boshqaruvi mavjud backend qoidalari bilan qoladi.
- Header tokeni loglarda maskalansin; access token URL query’da yuborilmasin.
- Token muddati tugashi, logout/revoke, foydalanuvchi/kompaniya bloklanishi yoki filial/ruxsat o‘zgarishida sessiya qayta tekshirilsin va zarur bo‘lsa yopilsin.
- Har event forwarding va replay’da ham ruxsat tekshiriladi. Faqat ulanish boshidagi tekshiruv yetarli emas.

## B4. Umumiy message shakli

Quyidagi envelope taklif; backend yakuniy nomlarni tasdiqlab yuborsin.

Server hello:

```json
{
  "type": "hello",
  "protocol_version": 1,
  "connection_id": "ws-cashier-01",
  "branch_id": 12,
  "resume_status": "accepted",
  "heartbeat_interval_seconds": 25,
  "server_time": "2026-11-09T10:00:00Z"
}
```

Event:

```json
{
  "type": "event",
  "event": {
    "event_id": "evt-8271",
    "cursor": "opaque-cursor-8271",
    "type": "order.changed",
    "branch_id": 12,
    "resource_type": "order",
    "resource_id": "501",
    "resource_version": 18,
    "order_id": 501,
    "sale_id": 804,
    "customer_id": null,
    "sales_station_id": 3,
    "kitchen_station_id": null,
    "operation_id": "op-9c74",
    "occurred_at": "2026-11-09T10:00:01Z",
    "invalidate": ["order", "open_orders", "sales", "till_summary"]
  }
}
```

- `resource_version` aynan `resource_type/resource_id` versiyasi; ticket/order/print-job versiyalarini aralashtirmaslik kerak.
- Versiya yoki operation_id manbada mavjud bo‘lmasa `null`; sun’iy qiymat yasalmaydi. Cursor tartibi resource versiyasi emas.
- POS sotuv nuqtasi va oshxona stansiyasi turli obyektlar: ikkisini bir xil `station_id` bilan chalkashtirmang.
- `invalidate` faqat ruxsat etilgan resurslarni qayta o‘qish bo‘yicha signal, yangi vakolat emas.
- Signal minimal ID/version bilan berilishi mumkin. Flutter mavjud GET orqali server tasdiqlagan holatni oladi; event asosida pulni lokal qo‘shib-ayirmaydi.
- Agar summalar berilsa Decimal(2) satr (`"60000.25"`), miqdor esa aniq kasr satr (`"2.500"`) bo‘lsin.
- Bearer, agent_token, lease_token, pairing_code, GPS koordinatalari, karta rekvizitlari yoki zarur bo‘lmagan mijoz ma’lumotlari eventga kiritilmasin.

## B5. Event katalogi

Mavjud eventlar qayta ishlatilsin; yangi nomlar quyida taklif sifatida keltirilgan. Bir mutation uchun barcha nomlarni albatta yuborish talab qilinmaydi: zarur ekranlar ishonchli invalidation olishi yetarli.

| Event | Talab qilinadigan resurs bog‘lanishi |
|---|---|
| `order.changed` | order_id, order version; qatorlar, assignment, moliyaviy/kitchen holat |
| `ticket.changed` / `kitchen.item.ready` | ticket_id, order_id; kassirga ruxsat etilgan progress |
| `occupancy.changed` | place_id va bog‘liq order_id |
| `reservation.changed` / `layout.changed` | tegishli bron/joy/qavat/zal ID |
| `availability.changed` | day_id, product_id, kitchen_station_id |
| `sale.changed` (taklif) | sale_id, bog‘liq order_id; settlement/return/reversaldan keyin |
| `customer.balance.changed` (taklif) | customer_id, tegishli transaction/order/sale ID imkon qadar |
| `sales_station.changed` (taklif) | sales_station_id, open/closed; open/close/Zdan keyin |
| `print.job.changed` (taklif yoki mavjud ekvivalenti) | job_id, printer_id, order_id, job versiyasi/holati |
| Katalog/narx/rasm eventlari | product_id; mavjud event nomlari tasdiqlansin |
| `cashbox.changed` (taklif) | cashbox_id va ta’sirlangan ruxsatli filiallar |

Kompaniya miqyosidagi product/customer/cashbox o‘zgarishini shunchaki `branch_id:null` qilib hammaga tarqatish mumkin emas. Resursni qaysi sessiyalar o‘qiy olishi tekshirilib, ularga signal berilsin. Mijozning umumiy balansi bir order qarzi sifatida ko‘rsatilmasin.

## B6. REST va WebSocket scope bir xil bo‘lsin

Live WebSocket, replay va HTTP events bitta umumiy authorization/filter funksiyasidan foydalansin.

- Tenant A hodisasi tenant B ga chiqmasin.
- Filial A kassiri filial B order/sale/print ma’lumotini olmasin.
- COOK faqat o‘z stansiya hodisalarini, WAITER o‘z scope’idagi hodisalarni olishi saqlansin.
- CASHIER kitchen progressini ko‘rishi unga COOK claim/start/ready vakolatini bermaydi.
- Hisobot yoki mijoz ledgerini o‘qishga ruxsat yo‘q akkauntga maxfiy summa event orqali ham berilmasin.
- Eski umumiy `/realtime/ws` orqali bu filtrni chetlab o‘tish qolmasin; eski clientlar bilan moslikni saqlagan holda xavfsizlik qoidalari tekshirilsin.

## B7. Replay, reconnect va snapshot

Yetkazish kafolati at-least-once: dublikat mumkin, event yo‘qolishi jim qolmasin. Flutter event_id bilan dedupe qiladi.

1. Client oxirgi qayta ishlangan cursorni account+company+branch+protocol scope’ida saqlaydi.
2. Reconnect aynan shu cursor bilan amalga oshadi. Boshqa filial cursorini ishlatish rad etiladi yoki resync talab qilinadi.
3. Server ruxsatli o‘tkazib yuborilgan eventlarni tartibda beradi, keyin live oqimga o‘tadi. Replay/live orasida bo‘shliq bo‘lmasin.
4. Hello/current-head cursori client ko‘rmagan eventlarni qayta ishlangan deb hisoblash uchun ishlatilmasin.
5. Cursor eski, retentiondan tashqarida yoki yaroqsiz bo‘lsa `resync_required` yuborilsin.
6. Snapshot olish va unga parallel kelgan eventlar orasidagi poyga uchun tasdiqlangan algoritm hujjatlashtirilsin: obuna+buffer+snapshot+drain yoki revision/watermark asosidagi ekvivalent.
7. Sekin client queue’si to‘lsa jim drop bo‘lmasin: resync yoki nazoratli disconnect bilan tiklash.
8. Mobil backgrounddan qaytganda reconnect va catch-up; doimiy background socket talabi yo‘q.

```json
{
  "type": "resync_required",
  "reason": "CURSOR_EXPIRED",
  "branch_id": 12,
  "resources": ["map", "open_orders", "sales", "print_jobs", "sales_station"]
}
```

Ruxsatli o‘qishlar uchun mavjud kitchen HTTP events polling fallback saqlansin. Redis va KitchenEvent cursor formatlari aralashtirilmasin. Agar kassa hodisalari boshqa event logda bo‘lsa, bitta resumable oqimga qanday birlashtirilishi aniq belgilanadi.

## B8. Mutation va event atomarligi

- Biznes yozuvi + audit + durable event/outbox bir DB tranzaksiyasida yozilsin.
- Faqat commit bo‘lgach event tarqatilsin; rollbackdan event chiqmasin.
- Commitdan keyin publishgacha process yiqilsa event durable manbadan qayta yetkazilsin.
- Idempotent replay ikkinchi to‘lov/return/print yaratmasin. Takror yetkazilgan signal clientda ham ikkinchi amal boshlatmasin.
- REST javobi kelishidan oldin tegishli event kelishi mumkin. `operation_id` imkon qadar bog‘lash uchun qaytsin, ammo event noaniq mutationning avtomatik retry buyrug‘i emas.
- Redis pub/sub yagona saqlash manbasi bo‘lmasin. Ko‘p worker/instance o‘rtasida tarqatish va reconnect tiklash ishlasin.

## B9. Printer oqimi

Ofitsiant prebill so‘raganda yoki kitchen qatori yuborganda server tegishli print joblarni yaratadi. Kassirga `print.job.changed` signali keladi, navbat ekrani yangilanadi.

WebSocket TPrints’ga bevosita chop buyrug‘i yubormaydi. Windows worker mavjud claim → document → begin → TPrints → result tartibini saqlaydi; claim serverda atomar bo‘ladi. Socket faqat workerni navbatni tekshirishga uyg‘otishi mumkin, mavjud polling zaxira bo‘lib qoladi.

- TPrints faqat Windows’da. Android/planshet faqat serverga so‘rov yuboradi va statusni ko‘radi.
- SHASHLIK/OSHXONA/KASSA yo‘nalishlari server station/printer mapping orqali, mahsulot nomiga qarab emas.
- SENT qog‘oz chiqqanining fizik tasdig‘i emas.
- SENDING/UNKNOWN hodisasi avtomatik qayta chop keltirmasin.
- Avtomatik SENDING recovery/sweep bu topshiriqqa kirmaydi — owner qarori. Qo‘lda resolve/COPY idempotent va auditli qoladi.

## B10. Heartbeat va xatolar

Ping/pong intervali, javob kutish muddati, token expiry va reconnect backoff chegaralari hujjatlashtirilsin. Tavsiya message:

```json
{"type":"ping","id":"p-17"}
```

```json
{"type":"pong","id":"p-17","server_time":"2026-11-09T10:00:25Z"}
```

Taklif close kodlari: 4401 auth/token expiry, 4403 scope/permission revoked, 1013 vaqtinchalik overload. Doimiy auth xatosida cheksiz reconnect bo‘lmasin; client REST refreshdan so‘ng yangi token bilan ulanadi. Reverse proxy WSS/Upgrade va idle timeout sozlamalari berilsin.

## B11. Qabul testlari

1. Ofitsiant yubordi → oshpaz navbati va kassir hisobi yangilandi.
2. Qisman ready/handover → kassir order progressi yangilandi, to‘lov avtomatik amalga oshmadi.
3. Settlement/nasiya/qarz undirish/return/reversal → faqat tegishli ekranlar yangi server holatini oldi.
4. Prebill → Windows queue’da paydo bo‘ldi; dublikat event ikkinchi qog‘oz chiqarmadi.
5. Main cashier smena yopdi → boshqa tegishli kassir sessiyasi yopiq holatni ko‘rdi; oddiy kassir vakolati kengaymadi.
6. Ikki filial va ikki tenant event izolyatsiyasi; company-wide resurslarda ham ruxsat tekshiruvi.
7. Socket ochiq paytida token expiry, account disable, branch permission o‘zgarishi.
8. Uzilish paytidagi eventlar reconnect’da tiklandi; duplicate/reordered event state’ni orqaga qaytarmadi.
9. Subscribe/snapshot/replay orasidagi parallel mutation yo‘qolmadi.
10. Commitdan keyingi publish crash, Redis uzilishi, multi-worker va queue overflow.
11. Event xatoligi moliyaviy REST amallarni ikki marta bajarishga olib kelmadi.
12. Eski NaqdSavdoMobile/web REST va realtime regressiyalari.

Sog‘lom staging tarmog‘ida commitdan kassirga signal yetib borishi uchun taklifiy maqsad p95 ≤2 soniya; bu kelishiladigan texnik maqsad. Amaldagi latency, ulanish soni va test sharoiti alohida ko‘rsatilsin.

## B12. Backendchi yakunida yuboradigan natija

- Aniq endpoint, auth va branch/sales-station scope qoidalari.
- Tasdiqlangan event katalogi va har biriga real JSON misol.
- Permission matritsasi: CASHIER/main cashier/WAITER/COOK/MANAGER/CEO.
- Cursor retention, replay/resync, snapshot algoritmi, heartbeat/close kodlari.
- Har biznes route qaysi eventni qachon chiqarishi xaritasi.
- Redis/outbox/proxy konfiguratsiyasi va migratsiya zarurati.
- Avtomatik testlar va o‘lchangan latency natijalari.
- “Lokal kod tayyor”, “staging tekshirildi”, “market.mxsoft.uz ga deploy qilindi” holatlari alohida.

Backend tayyor bo‘lgach Flutter’da alohida integratsiya kerak: sessiya socket lifecycle, scoped cursor, dedupe, refreshlarni birlashtirish, ochiq kassa ekranlarini yangilash va reconnect. Backendni deploy qilishning o‘zi Flutter kassirini realtime qilmaydi.
