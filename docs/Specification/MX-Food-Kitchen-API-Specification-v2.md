# MX Food — MXSellBackend Kitchen API specification v2

Sana: 2026-10-30. Hujjat versiyasi: **2.0 — birlashtirilgan topshiriq**.

Bu fayl avval yuborilgan specification o‘rniga yuboriladi. Unda E01–E85 boshlang‘ich request/response kontraktlari hamda Flutter integratsiyasida aniqlangan tuzatishlar birlashtirilgan. **Hujjat tasdiqlangan biznes talablarini ifodalaydi; yangi JSON maydonlari va qo‘shimcha route takliflari hali implementatsiya/deploy dalili emas.**

## 0. Hujjatni qanday ishlatish kerak

- **A bo‘lim** — joriy holat, ustuvor tuzatishlar va aniqlashtirilgan kontraktlar. B bo‘lim bilan farq bo‘lsa A ustuvor.
- **B bo‘lim** — to‘liq E01–E85 bazaviy kontrakt, request/response namunalari va acceptance talablari. Bu amaldagi serverning OpenAPI eksporti emas. Ishlayotgan API shaklini buzib, eski namunaga qaytarish talab qilinmaydi.
- **C bo‘lim** — 2026-10-30 kuni lokal router fayllaridan o‘qilgan route inventari. Bu deploy yoki runtime tekshiruvi emas.
- **D bo‘lim** — backendchi topshiradigan yakuniy dalillar va qabul qilish shartlari.
- Backendchi amaldagi OpenAPI bilan yakuniy request/response shakllarini tasdiqlaydi. Mavjud Flutter adapterlari uchun farqlar alohida migration jadvalida beriladi.
- `C:\dev\savdo` ichidagi to‘rt loyiha bu hujjatni tayyorlashda faqat o‘qildi. Backend/DB/reference fayllariga o‘zgartirish kiritilmadi; test, import, xizmat yoki migratsiya bajarilmadi. Bu fayl boshqa agentga shu katalogni tahrirlash uchun ruxsat bermaydi.

## A1. O‘zgarmaydigan biznes chegaralari

1. Bitta kompaniya/filial scoping; oddiy xodim, shu jumladan MANAGER, biriktirilgan filialda ishlaydi. Filialsiz xodimga barcha filiallar ochilmaydi. OWNER/CEO faqat o‘z kompaniyasi filialini tanlaydi.
2. Kompaniya/filial/akkaunt/rol/membership va to‘lov hisoblarini yaratish — platform web. Mobile/desktopga platform admin roli ochilmaydi.
3. OWNER o‘z identitysi bilan operatsion amallarni bajaradi; MANAGER oddiy cook prepare/ready qilmaydi. COOK faqat biriktirilgan station; CASHIER stolsiz buyurtmani yuborib sotuvni yakunlay olishi kerak.
4. Pul API’da **ikki kasrli Decimal satr**, masalan `"45000.00"`; float bilan hisoblanmaydi. Miqdor 3 kasrli satr, masalan `"1.500"`; taomning qty_step talabiga mos.
5. Aralash to‘lov bor; hisobni mijozlar bo‘yicha bo‘lish yo‘q. Nasiya bor; **qarz limiti olib tashlangan**, qayta qo‘shilmasin. Nasiya uchun mijoz telefoni va qaytarish sanasi kerak.
6. Moliyaviy settlement, oshxonadagi tayyorlash/topshirish va mijoz ketgach stolni release qilish mustaqil. Settlement faol taomlarni avtomatik HANDED/SERVED qilmaydi va stolni bo‘shatmaydi.
7. Bekor/qaytarish sababi majburiy. Faqat returnable mahsulot va RESTOCK uchun qayta kirim; WASTE/NO_RESTOCK uchun qayta kirim yo‘q. Tarix o‘chirilmaydi; chekda bekor/qaytarilgan qator ko‘rinadi, summadan chiqariladi.
8. Kunlik tayyor porsiyalar ledgeri retail/1C xomashyo ombori bilan aralashtirilmaydi. 1C ishlab chiqarish keyingi bosqich.
9. Offline faqat o‘qish. Internet yo‘q paytdagi order/payment/attendance yozuvlarini yig‘ib keyin yuborish bu bosqichga kirmaydi.
10. Printer faqat kassadagi **Windows + TPrints** orqali. Android/iOS servis yoki printerga bevosita ulanmaydi.
11. Push/Firebase va Telegram avtomatik hisobotlari keyinga qoldirilgan. QR menyu dastlabki talabda bor, lekin joriy route qamrovi alohida tasdiqlanishi kerak; uni mavjud deb e’lon qilmaslik kerak.

## A2. Holat va ishlar ro‘yxati

Quyidagilar lokal kod va Flutter integratsiya reviewlaridan olingan. Barcha holatlar serverda real yurish bilan tasdiqlanmagan; backendchi yangi o‘zgarishlari bo‘lsa dalil bilan yangilaydi.

| ID | Turi | Qolgan ish / aniqlashtirish | Ustuvorlik |
|---|---|---|---|
| U01 | Kontrakt bo‘shlig‘i | Station a’zolarini o‘qishda members_version berish | Yuqori |
| U02 | Qo‘shimcha o‘qish | Nofaol place’larni olish va versiyasini qaytarish | Yuqori |
| U03 | Xato tuzatish | Map sort_order va id cursor mosligini tuzatish | Yuqori |
| U04 | Ruxsat | CASHIER stolsiz savdoda orders.send ishlatishi | Yuqori |
| U05 | Workflow | PAID, lekin HANDED bo‘lmagan taom uchun moliyaviy reversal + bucket cancellation | Kritik |
| U06 | Ledger xatosi | WASTE/NO_RESTOCK retail stockni oshirmasligi; debt refund joriy ledgerdan | Kritik |
| U07 | Moliyaviy invariant | Faol smena, payment account scope, retail sale identity bilan settlement | Kritik |
| U08 | Yetishmayotgan kontrakt | Xizmat haqi, chegirma, komissiya, snapshot va restoran hisoboti | Yuqori |
| U09 | Tiklash xatosi | Heartbeat endpoint bor; eskirgan SENDING jobni xavfsiz UNKNOWNga o‘tkazish kerak | Kritik |
| U10 | Chop kontrakti | Station→printer routing, cashier vakolati, immutable doc/dedupe, COPY | Yuqori |
| U11 | Xavfsiz yozuv | Katalog/kategoriya/mijoz create/edit, price version/history | Yuqori |
| U12 | Scope/concurrency | COOK orders station scope, yagona lock tartibi, legacy/v2 parallel ochish | Kritik |
| U13 | Rejalangan funksiya | Carry-forward implementatsiya va test, default OFF | O‘rta |
| U14 | Media qo‘shimchasi | List uchun rasm/thumbnail projection; amaldagi binary upload saqlansin | O‘rta |
| U15 | Mavjud — qayta yaratmaslik | GPS policy/challenge/start/end/server tekshiruvi kodda bor | Tekshirish |
| U16 | Keyingi bosqich | Push, Telegram, QR menyu qamrovi va shablon server sync | Alohida reja |

**Muhim tuzatish:** oldingi hisobotlarda “heartbeat yo‘q” va “server GPS tekshiruvi yo‘q” iboralari ishlatilgan. Lokal kodda `POST /print/agents/{id}/heartbeat` ham, `verify_location()` ham mavjud. Talab ularni qayta yaratish emas: heartbeat asosidagi crash recovery’ni yakunlash va GPS’ning mavjud himoyalarini regressiyada tasdiqlash.

## A3. U01 — station a’zolari versiyasi

Mavjud `PUT /stations/{station_id}/members` body.expected_version’ni **members_version** bilan solishtiradi; StationOut.version esa stationning boshqa versiyasi. Ularni aralashtirmaslik kerak.

Taklif: mavjud GET members javobiga additive metadata, GET stations elementiga members_version qo‘shish. `items` va `next_cursor` saqlansin. Body yo‘q.

`GET /api/v1/kitchen/v2/stations/7/members?branch_id=5` — 200:
```json
{"station_id":7,"members_version":4,"items":[{"user_id":12,"display_name":"Ali","role":"COOK"}],"next_cursor":null}
```

Station list elementi — 200 response ichida:
```json
{"id":7,"branch_id":5,"name":"Shashlik","is_active":true,"version":2,"members_version":4}
```

Mavjud mutation saqlanadi: `PUT /stations/7/members?branch_id=5`, Idempotency-Key:
```json
{"expected_version":4,"user_ids":[12,18]}
```
200 (amaldagi javob nomi saqlanadi):
```json
{"station_id":7,"user_ids":[12,18],"version":5}
```
Bu response.version = members_version. Parallel ikki tahrirdan biri 409 VERSION_CONFLICT oladi. Boshqa filial COOK’i rad etiladi; faol claim egasini olib tashlash ACTIVE_CLAIM_EXISTS. Bu akkaunt/rol/membership yaratish emas.

## A4. U02–U03 — nofaol joylar va to‘g‘ri pagination

**Yangi additive route taklifi:** `GET /api/v1/kitchen/v2/places?branch_id=5&include_inactive=true&floor_id=2&hall_id=9&cursor=...&limit=100`. Body yo‘q. `limit` 1..100; branch xodim scope’idan olinadi, owner uchun aniq tanlanadi; include_inactive management vakolatiga bog‘lanadi. `GET /places/{id}` ham versionli read-back uchun berilishi tavsiya qilinadi.

200:
```json
{"items":[{"id":31,"branch_id":5,"floor_id":2,"hall_id":9,"name":"Xona 3","place_type":"ROOM","seats":6,"is_active":false,"sort_order":3,"version":8}],"next_cursor":null}
```
Joy tahriri E11 saqlanadi. Nofaol yozuvni qayta faollashtirish uchun fresh version o‘qilishi mumkin bo‘lsin. Boshqa filial IDsi 404; band/bronli joyga nomuvofiq strukturaviy tahrir 409 PLACE_IN_USE.

`GET /map` uchun sort va cursor bitta tartibni ifodalasin: masalan `(floor_order, hall_order, place_order, place_id)` tuple yoki sodda `id` tartibi. Opaque cursor branch/filter/tartib bilan bog‘lansin, yakunda null. Dublikat yoki tashlab ketish **1000 dan kam yozuvda ham** yuz berishi mumkin; frontendning limitini oshirish tuzatish emas. Barqaror datasetda aralash sort_order va IDli 250 yozuvni to‘liq/yagona olish acceptance testi bo‘lsin. Parallel layout o‘zgarishida snapshot yoki qayta yuklash semantikasi hujjatlashtirilsin; as_of timestampning o‘zi snapshot kafolati emas.

## A5. U04–U07 — kassa va moliyaviy tuzatishlar

### Kassir stolsiz savdosi
Mavjud `POST /orders` → `POST /orders/{id}/items` → settlement oqimida CASHIER’ga o‘z filialidagi ruxsatli orderga `orders.send` kerak. Yangi rol bilan chetlab o‘tilmasin. API body E33/E36 saqlanadi, bir xil client_line_id/key ikkinchi qator yaratmasin.

### PAID, ammo hali topshirilmagan qator
Mavjud cancel PAID uchun USE_RETURN_FLOW, return esa HANDED talab qilishi oqimni berk qilmoqda. Paid reversal uchun mavjud return kontraktini backward-compatible kengaytirish yoki yangi atomic reversal endpoint qo‘shish mumkin; **yakuniy route OpenAPI’da aniq tanlansin**. Quyidagi **taklif** yangi `/orders/{id}/reversals` misolidir, hozir mavjud degani emas:

`POST /api/v1/kitchen/v2/orders/120/reversals`, Idempotency-Key:
```json
{"expected_version":9,"reason":"Mijoz tayyorlanmagan taomdan voz kechdi","items":[{"item_id":501,"from_state":"WAITING","quantity":"1.000","disposition":"RELEASE"}],"refund_allocations":[{"payment_account_id":4,"amount":"10000.00"}]}
```
200:
```json
{"operation_id":"op-demo-reversal","order_id":120,"version":10,"reversed_amount":"50000.00","debt_reduction":"40000.00","refund_total":"10000.00","refund_allocations":[{"payment_account_id":4,"amount":"10000.00"}],"financial_status":"PARTIALLY_REFUNDED","occupancy_status":"OCCUPIED"}
```
Misol: asl hisob 100000.00, to‘langan 60000.00, **joriy outstanding** 40000.00. 20000.00 reversal → debt_reduction 20000.00, refund 0.00. 50000.00 reversal → debt_reduction 40000.00, refund 10000.00. Agar keyin qarz to‘liq to‘langan bo‘lsa, eski order.debt_amount yana kamaytirilmaydi: refundable paid ledger va avvalgi reversallar hisobga olinadi.

WAITING→RELEASE; PREPARING/READY→WASTE yoki mahsulot ruxsat bersa RESTOCK; HANDED qaytarilishi return qoidalari bilan. Bitta tranzaksiyada financial ledger + quantity bucket + kerakli stock/day movement + audit + idempotency/outbox. WASTE/NO_RESTOCK retail stockni oshirmaydi. Release va restock alohida. Faqat CASHIER/MANAGER/OWNER o‘z scope’ida to‘lovdan keyingi reversal qiladi. Har bir refund account bo‘yicha haqiqiy tushum minus avvalgi refunddan oshmaydi; boshqa sotuv/mijozning puli qo‘shilmaydi.

### Settlement va smena
E44 settlement request/response bazasi saqlansin. `pos_station_id`/shift bilan mavjud bog‘lanish ichki tekshirilsin; stansiya tanlashning o‘zi faol smena isboti emas. Faol, shu branch/company/device/cashier yoki ruxsatli acting actor’ga tegishli smena bo‘lmasa settlement 409 SHIFT_REQUIRED/SHIFT_CLOSED; begona station/shift 404 yoki scope rad javobi. Payment account active + scope tekshirilsin. Mavjud smena APIlari mapping bilan berilsin; yangi parallel smena tizimi yaratilmasin.

`sale_external_id` faqat summa tengligi bilan begona mavjud retail sale’ga bog‘lanmasin. Atomar, unikal order→sale mapping, customer/branch/company/currency/ledger invarianti kerak. Boshqa orderga bog‘langan external_id hozir rad etiladi — bu yaxshilanish saqlansin. Bir vaqtning o‘zida ikki settle faqat bitta sale yaratadi.

Nasiya to‘lov sanasi va telefonni talab qilsin; limit yo‘q. Qarzni undirish/refund smena va haqiqiy ledger bilan bog‘liq. Prebill to‘lov emas, settlement/release/handed holatini o‘zgartirmaydi. To‘liq qaytarilgan qator ham chekda struck-through/void flag va sabab bilan saqlansin; qog‘oz renderer qanday chizishi client vazifasi.

## A6. U08 — sozlamalar, snapshot, restoran hisoboti

Quyidagi route/fieldlar **additive kontrakt taklifi**; mavjud mos sozlama route bo‘lsa shu semantika bilan foydalanib yakuniy yo‘lni bildiring. Muhim: service charge va waiter commission alohida, default 0/off. OWNER/MANAGER scope ichida sozlaydi; branch nomi/manzili/GPS platformada qoladi.

`GET /api/v1/kitchen/v2/settings?branch_id=5` — body yo‘q; 200:
```json
{"branch_id":5,"version":3,"service_charge":{"enabled":false,"rate_percent":"0.00"},"waiter_commission":{"enabled":false,"rate_percent":"0.00"},"currency":"UZS","money_scale":2}
```
`PATCH /settings?branch_id=5`, Idempotency-Key:
```json
{"expected_version":3,"service_charge":{"enabled":true,"rate_percent":"10.00"},"waiter_commission":{"enabled":true,"rate_percent":"3.00"}}
```
200 — ayni schema, version 4, yangi qiymatlar. Rate diapazoni 0..100, server validatsiya. Oylik/kunlik ish haqi hisoblash yangi scope sifatida qo‘shilmasin.

Order send paytida narx/sozlama snapshoti; keyin sozlama tahriri eski yuborilgan qatorni o‘zgartirmaydi. Chegirma faqat OWNER/MANAGER, discounted subtotal’dan xizmat haqi va commission; commission service’dan tashqari, OWNER-as-waiter uchun 0. Settlementda, shu jumladan debt qismida commission recognition; reversalda kamayadi. Pul Decimal HALF_UP bilan **0.01** aniqlikkacha. Line discount proportional; qoldiq server belgilagan deterministic tartibda, natija jami bilan aynan teng. B bo‘limdagi eski integer-rounding misoli bo‘lsa ushbu qoida ustuvor.

Server order/prebill/settlement projectioniga additive totals va policy snapshot qo‘shilsin:
```json
{"items_gross":"100000.00","discount_total":"10000.00","items_net":"90000.00","service_total":"9000.00","total":"99000.00","waiter_commission":"2700.00","pricing_policy_version":4}
```
Client bu qiymatlarni hisoblab server o‘rniga yubormaydi. Kam huquqli COOK’ga moliyaviy maydonlar berilmaydi.

Restoran hisoboti uchun **taklif** `GET /reports/summary?branch_id=5&date_from=2026-10-30&date_to=2026-10-30&timezone=Asia/Tashkent` (to‘liq prefix kitchen/v2), body yo‘q:
```json
{"branch_id":5,"period":{"date_from":"2026-10-30","date_to":"2026-10-30","timezone":"Asia/Tashkent"},"settled_orders":1,"items_net":"90000.00","service_total":"9000.00","discount_total":"10000.00","sales_total":"99000.00","refund_total":"0.00","debt_issued":"39000.00","debt_collected":"0.00","outstanding_debt":"39000.00","waiter_commission":"2700.00","accounts":[{"id":4,"name":"Naqd","received":"60000.00","refunded":"0.00"}]}
```
outstanding_debt — davr oxiridagi qoldiq; debt_issued/collected — davrdagi oqim. Summalarni biri-biriga noto‘g‘ri qo‘shmaslik uchun recognition va period semantikasi aniq yozilsin. Hisobot DB aggregates/ledgerdan, barcha sahifalarni Flutter qo‘shishidan emas. Accountlar alohida qoladi, terminal/karta bitta NONCASHga yig‘ilib yo‘qolmasin. Mavjud `/analytics/overview` retail hisoboti restoran hisoboti deb qayta nomlanmasin.

## A7. U09–U10 — Windows print agent, uch yo‘nalish va recovery

Amaldagi zanjir: telefon → backend job → Windows worker → TPrints → printer. Windows apparat/shablon sozlamalari kassada. Android/iOS TPrints’ga bevosita HTTP bermaydi. SHASHLIK/OSHXONA/KASSA boshlang‘ich yo‘nalishlar, lekin model 3 ta fizik printerga qattiq bog‘lanmaydi.

Routing station ID orqali, product nomi orqali emas. Senddan keyin server faqat yangi qatorlar uchun immutable hujjat yaratadi. Shashlik/oshxona faqat o‘z qatorlarini oladi; prebill/cash receipt KASSAga ketadi. O‘chirilgan yoki mapping yo‘q yo‘nalish tasodifiy default printerga ketmaydi. Oshxona printerini o‘chirish mobil queue/ready hodisalarini o‘chirmaydi. Server allaqachon ajratgan jobni client yana ajratib dublikat yaratmasin.

**Heartbeat route mavjud.** Uning hozirgi kodi last_seen_at va printer_status saqlaydi. Yetishmayotgan ish: server boshqaradigan liveness timeout + recovery worker/procedure. Agent crash/restart/revoke holatlarini bir xil qoidaga keltirish:
- LEASED, begin bo‘lmagan, lease tugagan job → xavfsiz qayta claim qilinishi mumkin.
- SENDING yoki begin’dan keyin javobi yo‘q job → UNKNOWN, **avtomatik qayta chop emas**.
- Kechikkan eski lease/token bilan result yangi attempt’ni o‘zgartirmasin.
- Operator tekshiruvi va sababli COPY E76/E77 orqali; asl tarix o‘zgarmaydi.

E63–E77 bodylari B bo‘limda. Quyidagi qo‘shimcha job projection **taklif**, mavjud javobga additive qo‘shiladi:
```json
{"id":901,"status":"UNKNOWN","document_version":1,"document_sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","delivery_key":"job-901-doc-1","attempt_id":"attempt-demo-1","last_error":{"code":"AGENT_LOST_AFTER_BEGIN","message":"Chop natijasi aniqlanmadi"},"version":6}
```
`delivery_key` backend job/document identitydan barqaror hosil bo‘lsin; `attempt_id` fizik uzatish urinishini ajratsin. Claim/lease/hash/ACK qoidalari mavjud kontraktga mos yakuniy OpenAPI’da berilsin. TPrints 2xx faqat queue accepted, fizik qog‘oz chiqdi degani emas. **Backendning o‘zi TPrints’da exactly-once chopni kafolatlay olmaydi**: companion dedupe/job-status imkoni yoki UNKNOWN + operator siyosati talab qilinadi. TPrints kengaytmasi alohida egasi bilan kelishiladi, backend deliverable deb yashirilmaydi.

CASHIER o‘z branchidagi printer/routingni ko‘rishi va tasdiqlangan apparat sozlamalarini boshqarishi mumkin; moliyaviy/provisioning huquqi bunga qo‘shilmaydi. Amaldagi print permissionlarini audit qiling, mavjud to‘g‘ri read route’larni qayta yaratmang.

Chek shablon muharriri hozir clientda, branch/account/device bo‘yicha lokal. **Server shablon sync hozir majburiy blocker emas**; serverga saqlandi deb ko‘rsatilmasin. Keyinchalik kerak bo‘lsa versionli template kontrakti alohida qo‘shiladi. Lokal shablon va backend immutable hujjati uchun template_version hamda render inputs kelishuvi hujjatlashtirilsin.

## A8. U11 — v1’ni buzmasdan xavfsiz katalog va mijoz yozuvlari

Eski NaqdSavdoMobile APIlari va response shakllari saqlansin. Ikki mos yo‘l: (a) existing route’da optional header/metadata orqali opt-in himoya; (b) restaurant v2 wrapper va ichki eski service’ni qayta ishlatish. Quyidagi **taklif** v2 wrapperni ko‘rsatadi; backendchi bitta yo‘lni tanlab canonical kontrakt beradi. Ikkita mustaqil katalog yoki mijoz bazasi yaratilmasin.

Umumiy contract: create’da `external_id`, mutationlarda Idempotency-Key, edit’da expected_version; `GET .../by-external/{external_id}` yoki E03 lookup. Unique scope tenant + entity turi + external_id. Mijoz nomi/telefonini dublikat niyatni aniqlovchi yagona dalil deb olmang; 1C’dagi existing customerga biriktirish alohida aniq ID bilan bo‘lsin.

**Yangi route takliflari va namunalar:**

`POST /api/v1/kitchen/v2/catalog/categories`
```json
{"external_id":"category-demo-001","name":"Salatlar"}
```
201:
```json
{"id":11,"external_id":"category-demo-001","name":"Salatlar","version":1}
```

`POST /api/v1/kitchen/v2/catalog/products`
```json
{"external_id":"product-demo-001","category_id":11,"name":"Achchiq-chuchuk","is_active":true}
```
201:
```json
{"id":73,"external_id":"product-demo-001","category_id":11,"name":"Achchiq-chuchuk","is_active":true,"version":1}
```
Bu minimal kitchen projection; existing retail model qo‘shimcha required field talab qilsa yakuniy OpenAPI’da ko‘rsatilsin, maxfiy default yaratilmasin. Global productni branchga biriktirilgan STOREKEEPER tahrirlasa boshqa filialga ta’siri aniq belgilansin; branch offer o‘zgarishi global disablega aylanmasin.

`PATCH /catalog/products/73`
```json
{"expected_version":1,"name":"Achchiq-chuchuk salati"}
```
200 — yuqoridagi to‘liq projection, name yangi, version 2. Category edit ham shu versionli qoidada. O‘zgarmagan maydonlar response’da saqlanadi.

`POST /api/v1/kitchen/v2/customers`
```json
{"external_id":"customer-demo-001","name":"Test mijoz","phone":"+998900000001"}
```
201:
```json
{"id":81,"external_id":"customer-demo-001","name":"Test mijoz","phone":"+998900000001","balance":"0.00","version":1}
```
CASHIER create qilishi mumkin; qarz limiti fieldi yo‘q. Global balans va boshqa filial transaction tafsilotlari ruxsatsiz ochilmasin. Customer edit ruxsati mavjud tasdiqlangan rol siyosati bo‘yicha alohida; CASHIER create huquqi avtomatik hamma edit huquqi emas.

Versionli branch price taklifi `PUT /catalog/products/73/price?branch_id=5`:
```json
{"expected_version":2,"price":"45000.00","currency":"UZS","reason":"Narx yangilandi"}
```
200:
```json
{"product_id":73,"branch_id":5,"price":"45000.00","currency":"UZS","version":3}
```
`GET /catalog/products/73/price-history?branch_id=5&cursor=...&limit=50` — body yo‘q; 200:
```json
{"items":[{"id":8,"old_price":"40000.00","new_price":"45000.00","currency":"UZS","actor_id":18,"reason":"Narx yangilandi","changed_at":"2026-10-30T07:00:00Z","version":3}],"next_cursor":null}
```
V1 set-to-value yozuvi hozir last-write-wins. Yangi wrapper/opt-in versiyani eski v1 yozuv ham yangilaydigan yoki conflictni aniqlaydigan qilib bajaring; aks holda himoya chetlab o‘tiladi. V1 response backwards-compatible qoladi.

## A9. U12–U15 — scope, concurrency, availability, media, GPS

### Scope va lock
- COOK `/orders`/detail orqali boshqa station ticketlarini olmasin. Queue, ticket, order projection, media va eventlar bir xil scope modelida tekshirilsin; moliyaviy fieldni yashirishning o‘zi yetarli emas.
- Barcha mutationlarda bitta lock tartibi belgilang; ticket→order va order→ticket aralashmasin. Reservation/place/day/stock uchun ham hujjatlashtirilgan tartib bo‘lsin. Parallel integration testlar bir xil DB’da bajarilsin.
- V1/v2 bir stolga parallel buyurtma ochishda umumiy invariant: bitta faol occupancy. V2 ichidagi unique indeks legacy yo‘l bilan aylanib o‘tilmasin.
- Staff directory va mijoz/retail hisobot scope’i serverda filtrlanishi kerak; Flutterda keyin filtrlanishi ma’lumot chiqishini to‘xtatmaydi. OWNER o‘z kompaniyasi, manager assigned branch.

### Carry-forward
Default OFF; kun yakunida qoldiq explicit write-off bilan nolga tushadi. Carry-forward kelajakda yoqiladigan implementatsiya va test sifatida qoladi, kommentga olingan dead code emas. ON bo‘lganda oldingi kundan chiqim va yangi kunga opening movement atomar, auditli va takroriy close/open’da dublikat bo‘lmasin. Joriy server doim false qaytarsa shu holat ochiq yoziladi. E25–E32 contract bilan moslang.

### Rasm va kun natijalari
Amaldagi upload yo‘li binary `PUT /images/uploads/{id}/content` bo‘lsa uni tashqi presigned storage uploadga majburan almashtirmang. E79 namunasi transport varianti sifatida qaralsin. `upload_url`, `required_headers`, `max_size_bytes`, MIME, expiry, complete, attach versionlari amaldagi OpenAPI bilan aniq berilsin. Boshqa hostga API bearer yuborilmasin.

List rasm projectioni **taklif** (existing product listga optional additive field yoki v2 menu projection):
```json
{"id":73,"name":"Achchiq-chuchuk","image":{"id":901,"version":2,"thumbnail_url":"https://example.invalid/signed/demo-thumb","expires_at":"2026-10-30T08:15:00Z"}}
```
Rasm yo‘q bo‘lsa image:null. URL ruxsat/expiryga mos, ro‘yxat har taomga alohida HTTP so‘rovni talab qilmasin. Bulk projectionni backend join/query bilan, N+1’siz bajaring. OpenDay/closeDay response’ni Flutter eski `{day:...}` taxmini uchun qayta o‘ramang — joriy server response canonical OpenAPI’da e’lon qilinadi.

### GPS — mavjud himoya saqlansin
Kodda policy, challenge, start/end/me/sessions/corrections bor. verify_location radius, accuracy, freshness, future skew va is_mocked signalini tekshiradi; server timestamp va unique open attendance mavjud. Bularni yangi gap deb yozmang. Lokal kod mavjudligi deployment/real-device tekshiruvi emas.

`POST /attendance/challenges` misol:
```json
{"action":"START","branch_id":5,"device_id":"device-demo-1"}
```
201:
```json
{"challenge_id":"challenge-demo-1","action":"START","server_time":"2026-10-30T08:00:00Z","expires_at":"2026-10-30T08:01:00Z"}
```
`POST /attendance/start`, Idempotency-Key:
```json
{"challenge_id":"challenge-demo-1","device_id":"device-demo-1","location":{"latitude":41.3,"longitude":69.2,"accuracy_m":15.0,"captured_at":"2026-10-30T08:00:05Z","is_mocked":false}}
```
201:
```json
{"session_id":77,"user_id":12,"branch_id":5,"status":"OPEN","started_at":"2026-10-30T08:00:07Z","gps_verified":true,"version":1}
```
GPS payloadida koordinata/accuracy JSON number, pul/quantity esa decimal string. Challenge_idning amaldagi ID turi OpenAPI’da saqlansin; yuqoridagi tokenlar sun’iy misol. E51–E58 bilan semantika bir xil. Bitta challenge account/branch/device/actionga bog‘langan, expiryli, bir martalik; idempotent replay muvaffaqiyatli amalni challenge USED deb noto‘g‘ri rad etmasin.

GPSsiz end faqat platform policy ruxsat bersa va biznes qarori aniq bo‘lsa; gps_verified:false/requires_review:true. Tuzatish original timestamp/GPS dalilini o‘chirmaydi. Xodim nomi/rolini session projectioniga additive qo‘shish qulaylik, mavjud directory mapping borligi sabab majburiy blocker emas.

Noaniq attendance natijasini “me hozir bo‘sh” deb amal bajarilmadi deyish yetarli emas: E03 operation holati va transaction yakuni bilan reconcile qiling. Kechikayotgan start/end bilan yangi key race regressiya testida qoplansin. Bu frontend tuzatishi bo‘lishi mumkin; avtomatik yangi backend endpoint talab qilinmaydi.

## A10. Yakuniy amaldagi kontraktni yetkazish

Backendchi ushbu hujjatdagi takliflarni existing kod bilan moslab:
1. Har U01–U16 uchun DONE/PARTIAL/NOT STARTED/DEFERRED, commit va test dalili beradi.
2. Amaldagi generated OpenAPI JSON/YAML: body field required/optional/nullability, enum, Decimal precision, response/status/error, permission, query va headerlar.
3. Eski→yangi kontrakt farqlari: saqlangan route, additive field, yangi wrapper; eski NaqdSavdoMobile regressiyasi.
4. Lokal source commit, migratsiyalar va deploy qilingan build/commit alohida. Lokal kodni “productionda bor” deb ko‘rsatmaydi.
5. Test branch/company va har rol uchun xavfsiz test muhiti tayyorligi. Parollar/service credentials hujjatga yozilmaydi.

---

# B. E01–E85 bazaviy to‘liq request/response kontraktlari

Quyidagi material 2026-10-29 specification’dan saqlangan. U **v2 hujjatning bazaviy talablar bo‘limi**, yangi mustaqil v1 topshirig‘i emas. Oldingi sana/source commit tarixiy. A bo‘limdagi aniqlashtirishlar, mavjud deployed API bilan backwards compatibility va canonical OpenAPI ustuvor. Misollarni amaldagi route/body bilan tekshirmasdan mavjud deb hisoblamang.


## B.0 Bazaviy specification (E01–E85)
Sana: 2026-10-29 · Versiya: 1.0 · Holat: **PROPOSED — implementatsiya/deploy tasdiqlanmagan**

## 1. Maqsad va chegaralar
Backend joriy manbasi: MXSellBackend commit `433c3dc`, `docs/KITCHEN.md`, `apps/kitchen/{routes,schemas,services,models}.py`, kitchen migratsiyasi va testlari.
Bu hujjat backend kodi emas. Hech qaysi backend fayli yoki baza o‘zgartirilmagan. JSON namunalar sun’iy ma’lumot; bajarilgan API natijalari emas.

Foydalanuvchi tasdiqlagan talablar:
- Bron; qavat/hudud va STOL/XONA/SO‘RI; kunlik porsiya; GPS davomat; oshxona print jobs; taom rasmlari.
- Settlement, haqiqiy topshirish va mijoz ketgach joyni bo‘shatish alohida.
- Qisman tayyor/topshirish, atomar claim, bo‘limga biriktirish, vakolat va filial himoyasi.
- Qayta yuborish va parallel buyurtmalar xavfsizligi.
- **Pul ikki kasrli Decimal UZS**. Avvalgi butun UZS talabi almashtiriladi. Qarz limiti qo‘shilmaydi.
- Xodim, jumladan menejer, biriktirilgan faol filialda ishlaydi; filial tanlamaydi. Faqat egasi o‘z kompaniyasi filiallarini ko‘radi.
- Offline faqat oldin yuklangan ma’lumotlarni o‘qish. Buyurtma/to‘lov/davomat/print so‘rovini keyinga yozib qo‘yish yo‘q.

### Moslik strategiyasi
Mavjud retail API yo‘llari, javoblari va retail mijozlarining ishlashi saqlanadi.
Yangi kontrakt uchun **`/api/v1/kitchen/v2`** prefiksi taklif qilinadi (quyida **K**). Bu yangi taklif, joriy ishlaydigan yo‘l emas.
V2 mavjud company/branch/product/customer/sale/hall/table yozuvlarini qayta ishlatadi; parallel mustaqil katalog yoki sotuv bazasi yaratilmaydi.
V2 buyurtmasida `workflow_version=2`; eski kitchen close/item PATCH orqali v2 qoidalarini chetlab o‘tish **409 WORKFLOW_VERSION_MISMATCH** bilan to‘xtatiladi.
Bu guard legacy RETAIL xatti-harakatini o‘zgartirmasligi kerak. Eski kitchen’ni joyida yangilash tanlansa, release/versiya kelishuvi alohida zarur; ikkala xavfli yo‘lni birga faol qoldirish mumkin emas.
Endpoint nomlari, headerlar, enumlar va namunadagi texnik limitlar — ushbu taklifning qismlari; backend jamoasi implementatsiya oldidan kontraktni muzlatadi.

## 2. Umumiy transport kontrakti
- Auth: mavjud company Bearer token; platform boshqaruvi alohida mavjud platform autentifikatsiyasi. Mobil uchun PLATFORM rol yaratilmaydi.
- ID: serverdagi musbat integer. `external_id`, `operation_id`, lease/upload tokenlar — string.
- Pul: JSON string `"45000.00"`, server Decimal/NUMERIC(16,2); float/double arifmetika emas. Klient pulni exact decimal yoki eng kichik birlikdagi integer bilan hisoblaydi. Legacy number javob adapterda decimal sifatida o‘qiladi.
- Yangi V2 pul kirishida 2 tadan ortiq kasr rad etiladi; oraliq hisobda Decimal, yakuniy 0.01 ga HALF_UP. To‘lov tengligi exact; ±0.01 tolerans yo‘q.
- Miqdor: JSON string `"2.500"`, NUMERIC(14,3), taom `qty_step`iga karrali. Ko‘proq aniqlik rad etiladi.
- Vaqt: RFC3339 offset bilan; saqlash UTC, business_date filial timezone bo‘yicha. Namunalar Asia/Tashkent. `2026-10-29` — sana, timestamp emas.
- GET body yo‘q. Quyidagi GET “Query” JSONlari URL parametrlarining tushuntirish namunasidir; body sifatida yuborilmaydi.
- Yangi list javoblari: `items,next_cursor`; limit 1..100 (default 50), barqaror tartib + ID tie-break; cursor ayni scope/filtrga tegishli. Summary hisoblari butun filtrlangan to‘plam bo‘yicha.
- Jadval/zal kabi kichik list ham cursor orqali yakunigacha o‘qiladi.
- JSON schema yozilishi: request misolidagi maydonlar majburiy, **Izoh**da optional deyilgani bundan mustasno. Query parametrlari default optional, required alohida yoziladi.
- Response namunalaridagi maydonlar kontraktga kiradi; `null` — ma’lumot yo‘q, huquq yo‘q degani emas. IDlar resurs bo‘yicha tekshiriladi. Namunalar turli ssenariylar, bir uzluksiz fixture emas.
- Client yozadigan maydonlardan tashqari qo‘shimcha body kalitlar **422**; `company_id`, actor, ledger totals serverdan, klientdan qabul qilinmaydi.
- Maxlength: nom 100, izoh 500; sabab trimdan keyin 1..500. Raqam diapazoni DB turidan oshmasin.

### 2.1 Idempotency va concurrency
Barcha V2 mutationlar (POST/PUT/PATCH/DELETE) `Idempotency-Key: <UUID>` oladi; upload URLga binary PUT bundan mustasno.
Bir biznes urinish qayta yuborilganda ayni kalit va ayni normalizatsiyalangan body saqlanadi.
Kalit scope: tenant + branch + actor + method + canonical path + key. Payload hash tekshiriladi.
- Bir xil key/body: birinchi HTTP status va response qaytadi; `Idempotency-Replayed: true`.
- Bir xil key, boshqa body: **409 IDEMPOTENCY_PAYLOAD_MISMATCH**.
- Hali tugamagan ayni amal: **409 OPERATION_IN_PROGRESS**, Retry-After; yangi key yaratilmaydi.
- Har safar hozirgi akkaunt/filial/permission qayta tekshiriladi; eski response boshqa scope’ga ochilmaydi.
- Mavjud agregatni yozishda, namunada ko‘rsatilgan amallar uchun `expected_version` shart; lease/challenge amallari o‘z maxsus guardidan foydalanadi; server lock ichida tekshiradi, o‘zgarishda version +1. Ayni key replay version tekshiruvidan oldin, lekin auth/scope tekshiruvidan keyin aniqlanadi.
- Domen yozuvi, audit, idempotency response va outbox hodisa **bir DB tranzaksiyada**. Moliyaviy amal ledger bilan bog‘langan unikal operation_id’ga ega; key TTL tugashi pulni qayta yechishga sabab bo‘lmasin.
- Idempotency lookup boshqa kompaniya/filialga hech qachon o‘tmaydi.
- Network timeout: status/reconcile, keyin ayni amal; yangi buyurtma/to‘lov yaratib retry qilish yo‘q.

Mutation response header: `X-Operation-Id`. Status lookup query’sida method/path/key ishlatiladi; hali serverga kelmagan yoki boshqa scope’dagi operation uchun 404 bir xil.
Moliyaviy va print amal identifikatorlari tarix bilan saqlanadi. Oddiy response cache retention texnik siyosat bilan belgilanadi; unikal domen operation_id yo‘qolmasin.

### 2.2 Xatolar
```json
{"error":{"code":"VERSION_CONFLICT","message":"Ma’lumot yangilangan. Qayta yuklang.","details":{"current_version":4},"retryable":false},"request_id":"req-demo-1"}
```
400 — biznes validatsiya; 401 — token; 403 — o‘z scope’ida permission yo‘q;
404 — yo‘q/boshqa filial yoki tenant obyekti; 409 — version, bron, stok, claim yoki workflow konflikt;
422 — schema; 429 — tezlik limiti; 503 — storage/print dependency mavjud emas.
Validation error details maydon yo‘lini ko‘rsatadi. Boshqa filial/tenant ma’lumotini xatoda chiqarmang.

## 3. Rollar va filial — sodda tushuntirish
Masalan, Ali Chilonzor filialiga biriktirilgan. U faqat Chilonzor buyurtmalarini ko‘radi.
Ali Yunusobod buyurtmasining IDsi yoki external_id’sini bilsa ham 404 oladi. Idempotency replay ham shu tekshiruvdan o‘tadi.
Alining branch_id’si bo‘sh bo‘lsa, “hammasini ko‘rsat” emas, **403 BRANCH_ASSIGNMENT_REQUIRED**.
OWNER/CEO o‘z kompaniyasidagi filialni tanlashi mumkin; boshqa kompaniyaniki 404.
“Filialsiz umumiy zal/buyurtma” V2da taqiqlanadi. Legacy null yozuvlar explicit biriktirilmaguncha V2da ko‘rinmaydi.
Katalog global/shared bo‘lishi mumkin, lekin sotiladigan branch offer, narx, porsiya, buyurtma, davomad va printer scope’i aniq.

| Rol | Ruxsat |
|---|---|
| Platform web | kompaniya/filial/akkaunt/rol/membership; payment account; filial GPS hududi; reset/blok |
| OWNER (backend CEO mapping) | o‘z kompaniyasi filiallari; manager amallari; o‘z identitysi bilan waiter/cook/cashier; komissiya 0 |
| MANAGER | faqat biriktirilgan filial; joylar, bron, nazorat, chegirma, to‘lov/qaytarish, kitchen-day, assignment, davomat correction; ordinary prepare/ready yo‘q |
| CASHIER | o‘z filialida settlement, prebill, mijoz yaratish, nasiya, to‘lovdan keyingi return, print agent pairing/config; katalog narxi/chegirma yo‘q |
| WAITER | o‘z filialida xizmat joyi/bron, o‘z/biriktirilgan buyurtma, send, ready handover, sababli pre-payment return, prebill, explicit release; settlement/narx/chegirma yo‘q |
| COOK | faqat tayinlangan kitchen station; claim/start/ready; assigned taom kunlik kirim/tuzatish; narx/settlement/day close yo‘q |
| STOREKEEPER (backend WAREHOUSE mapping) | o‘z filialidagi kategoriya/taom/offer/narx/rasm; buyurtma/prepare/settlement yo‘q |

Kassir va ofitsiantga cheklangan operatsion “cook/manager” rolini berib muammoni aylanib o‘tmang.
Markaziy permission xaritasi + alohida company/branch/station/order scope; UI yashirishi yetarli emas.
O‘z/biriktirilgan waiter buyurtmalari: yaratuvchi yoki manager/owner qayta biriktirgan ofitsiant.
Egasi boshqa filialni tanlasa read query yoki yangi body branch_id orqali beradi; xodim yuborgan boshqa branch_id rad etiladi.
Role mapping explicit: CEO→OWNER, WAREHOUSE→STOREKEEPER; SALESMAN avtomatik WAITER emas. WAITER/COOK yoki teng aniq permission profili platform tomonidan biriktiriladi.


## Endpoint ko‘rsatkichi
**84 backend HTTP operatsiya + 1 signed storage PUT**. Bularning barchasi taklif; joriy backenddagi mavjud API soni emas.
GET querydagi null qiymat yuborilmaydi. Yo‘l placeholderlari integer ID, external_id string URL-encoded.

| ID | Method va yo‘l | Maqsad |
|---|---|---|
| E01 | `GET K/context` | Joriy kitchen konteksti |
| E02 | `GET K/branches` | Egasi uchun filiallar |
| E03 | `GET K/operations/lookup` | Amal natijasini tekshirish |
| E04 | `GET K/floors` | Qavatlar ro‘yxati |
| E05 | `POST K/floors` | Qavat yaratish |
| E06 | `PATCH K/floors/{floor_id}` | Qavat tahriri/deaktivatsiyasi |
| E07 | `GET K/halls` | Zal/hududlar |
| E08 | `POST K/halls` | Zal yaratish |
| E09 | `PATCH K/halls/{hall_id}` | Zal tahriri |
| E10 | `POST K/places` | Xizmat joyi yaratish |
| E11 | `PATCH K/places/{place_id}` | Xizmat joyi tahriri |
| E12 | `GET K/map` | Filtrlangan joylar xaritasi |
| E13 | `GET K/reservations` | Bronlar ro‘yxati |
| E14 | `POST K/reservations` | Bron yaratish |
| E15 | `PATCH K/reservations/{reservation_id}` | Bron tahriri |
| E16 | `POST K/reservations/{reservation_id}/cancel` | Bron bekor qilish |
| E17 | `POST K/reservations/{reservation_id}/seat` | Bron bo‘yicha joylashtirish |
| E18 | `GET K/stations` | Oshxona bo‘limlari |
| E19 | `POST K/stations` | Bo‘lim yaratish |
| E20 | `PATCH K/stations/{station_id}` | Bo‘lim tahriri |
| E21 | `GET K/stations/{station_id}/members` | Bo‘lim a’zolari |
| E22 | `PUT K/stations/{station_id}/members` | Mavjud oshpazlarni biriktirish |
| E23 | `GET K/product-settings` | Taomning kitchen sozlamalari |
| E24 | `PUT K/products/{product_id}/kitchen-settings` | Taomni bo‘limga yo‘naltirish |
| E25 | `GET K/days/current` | Joriy oshxona kuni |
| E26 | `POST K/days` | Oshxona kunini ochish |
| E27 | `GET K/days/{day_id}/availability` | Kunlik miqdorlar |
| E28 | `POST K/days/{day_id}/receipts` | Porsiya kirimi |
| E29 | `POST K/days/{day_id}/adjustments` | Porsiya tuzatish |
| E30 | `GET K/days/{day_id}/movements` | O‘zgarmas movement tarixi |
| E31 | `GET K/days/{day_id}/close-preview` | Kun yopishni oldindan tekshirish |
| E32 | `POST K/days/{day_id}/close` | Oshxona kunini yakunlash |
| E33 | `POST K/orders` | Buyurtma ochish / bronsiz joylashtirish |
| E34 | `GET K/orders/{order_id}` | Buyurtma tafsiloti |
| E35 | `GET K/orders/by-external-id/{external_id}` | Buyurtma tashqi kodi orqali reconcile |
| E36 | `POST K/orders/{order_id}/items` | Qo‘shimcha taomlarni yuborish |
| E37 | `POST K/orders/{order_id}/assign-waiter` | Buyurtma ofitsiantini almashtirish |
| E38 | `GET K/queue` | Kitchen navbati |
| E39 | `POST K/tickets/{ticket_id}/claim` | Ticketni atomar qabul qilish |
| E40 | `POST K/tickets/{ticket_id}/reassign` | Ticketni qayta biriktirish |
| E41 | `POST K/tickets/{ticket_id}/start` | Qisman tayyorlashni boshlash |
| E42 | `POST K/tickets/{ticket_id}/ready` | Qisman tayyor belgilash |
| E43 | `POST K/tickets/{ticket_id}/handover` | Qisman topshirish |
| E44 | `POST K/orders/{order_id}/items/{item_id}/cancel` | Tayyorlanmagan/tayyorlanayotgan qismni bekor qilish |
| E45 | `POST K/orders/{order_id}/returns` | Topshirilgan taomni qaytarish |
| E46 | `POST K/orders/{order_id}/settle` | Hisobni to‘lov bilan yopish |
| E47 | `POST K/seatings/{seating_id}/release` | Joyni mijoz ketgach bo‘shatish |
| E48 | `POST K/orders/{order_id}/prebill` | Prebill chop so‘rovi |
| E49 | `GET K/orders` | Buyurtmalar ro‘yxati |
| E50 | `GET K/tickets/{ticket_id}` | Ticket tafsiloti va reconcile |
| E51 | `GET K/attendance/policy` | Filial GPS qoidasi |
| E52 | `PUT K/platform/branches/{branch_id}/attendance-policy` | GPS hududini belgilash |
| E53 | `POST K/attendance/challenges` | Bir martalik GPS challenge |
| E54 | `POST K/attendance/start` | Ish boshlash |
| E55 | `POST K/attendance/end` | Ish yakunlash |
| E56 | `GET K/attendance/me` | O‘z davomati |
| E57 | `GET K/attendance/sessions` | Davomat hisoboti |
| E58 | `POST K/attendance/sessions/{session_id}/corrections` | Sababli davomat tuzatishi |
| E59 | `POST K/print/pairing-codes` | Print agent ulash kodi |
| E60 | `POST K/print/agents/pair` | Agent pairing |
| E61 | `POST K/print/agents/{agent_id}/renew` | Agent token rotatsiyasi |
| E62 | `POST K/print/agents/{agent_id}/revoke` | Agentni uzish |
| E63 | `POST K/print/agents/{agent_id}/heartbeat` | Agent heartbeat |
| E64 | `GET K/print/printers` | Printerlar |
| E65 | `POST K/print/printers` | Printer yaratish |
| E66 | `PATCH K/print/printers/{printer_id}` | Printer tahriri |
| E67 | `PUT K/stations/{station_id}/print-routing` | Bo‘lim chop yo‘nalishi |
| E68 | `GET K/stations/{station_id}/print-routing` | Bo‘lim chop sozlamasini o‘qish |
| E69 | `GET K/print/jobs` | Print navbati |
| E70 | `GET K/print/jobs/{job_id}` | Print job holati |
| E71 | `POST K/print/agents/{agent_id}/claims` | Agent atomar job claim |
| E72 | `GET K/print/jobs/{job_id}/document` | Immutable chop payload |
| E73 | `POST K/print/jobs/{job_id}/lease-renew` | Lease uzaytirish |
| E74 | `POST K/print/jobs/{job_id}/begin` | Yuborishni boshlash |
| E75 | `POST K/print/jobs/{job_id}/result` | Agent chop natijasi |
| E76 | `POST K/print/jobs/{job_id}/resolve` | Noaniq chopni tekshirgach qaror |
| E77 | `POST K/print/jobs/{job_id}/copies` | Sababli COPY |
| E78 | `POST K/images/uploads` | Rasm upload sessiyasi |
| E79 | `PUT <upload_url>` | Binary faylni yuborish |
| E80 | `POST K/images/uploads/{upload_id}/complete` | Uploadni yakunlash/tekshirish |
| E81 | `GET K/images/{image_id}` | Rasm holati va ko‘rish URLlari |
| E82 | `PUT K/products/{product_id}/image` | Taomga rasm biriktirish |
| E83 | `GET K/products/{product_id}/image` | Taom rasmi |
| E84 | `DELETE K/products/{product_id}/image` | Taomdan rasmni ajratish |
| E85 | `DELETE K/images/{image_id}` | Ishlatilmayotgan rasmni o‘chirish |


## 4. Kontekst, qavat, hudud, joy va bron

### E01. Joriy kitchen konteksti

**`GET /api/v1/kitchen/v2/context`**  
Ruxsat: Barcha faol xodimlar.

Request body: **yo‘q**. Query namunasi:
```json
{}
```

Response **200**:
```json
{
  "user_id": 8,
  "company_id": 2,
  "role": "WAITER",
  "branch_id": 14,
  "branch_name": "Chilonzor",
  "timezone": "Asia/Tashkent",
  "can_switch_branch": false,
  "permissions": [
    "orders.open",
    "orders.send",
    "kitchen.handover",
    "reservations.manage",
    "prebill.request",
    "places.release"
  ],
  "kitchen_station_ids": [],
  "workflow_version": 2,
  "capabilities": {
    "reservations": true,
    "partial_kitchen": true,
    "images": true,
    "print_jobs": true
  },
  "money": {
    "currency": "UZS",
    "scale": 2
  }
}
```

OWNERda branch_id null va can_switch_branch true bo‘lishi mumkin; ish amali oldidan branch majburiy. capability faqat haqiqatan deploy bo‘lgan modul uchun true.

### E02. Egasi uchun filiallar

**`GET /api/v1/kitchen/v2/branches`**  
Ruxsat: OWNER.

Request body: **yo‘q**. Query namunasi:
```json
{}
```

Response **200**:
```json
{
  "items": [
    {
      "id": 14,
      "name": "Chilonzor",
      "timezone": "Asia/Tashkent",
      "is_active": true
    }
  ],
  "next_cursor": null
}
```

Xodim va managerga endpoint 403. Platform bu API orqali filial yaratmaydi.

### E03. Amal natijasini tekshirish

**`GET /api/v1/kitchen/v2/operations/lookup`**  
Ruxsat: Amal egasi yoki tegishli nazorat huquqi.

Request body: **yo‘q**. Query namunasi:
```json
{
  "method": "POST",
  "path": "/api/v1/kitchen/v2/orders/41/items",
  "idempotency_key": "7c9a1adc-64bf-4e4b-9390-035c5f54790b"
}
```

Response **200**:
```json
{
  "operation_id": "op-101",
  "state": "SUCCEEDED",
  "method": "POST",
  "path": "/api/v1/kitchen/v2/orders/41/items",
  "resource": {
    "type": "order",
    "id": 41
  },
  "http_status": 200,
  "result": {
    "order_id": 41,
    "version": 2,
    "course": 2,
    "item_ids": [
      101
    ]
  }
}
```

Uch query maydoni required. state IN_PROGRESS|SUCCEEDED|FAILED; in-progress’da result/http_status null, failed’da result original error. 404 hech qachon yangi key bilan retry qilishga ruxsat emas; ayni key bilan qayta yuboriladi.

### E04. Qavatlar ro‘yxati

**`GET /api/v1/kitchen/v2/floors`**  
Ruxsat: Barcha xodimlar.

Request body: **yo‘q**. Query namunasi:
```json
{
  "branch_id": 14
}
```

Response **200**:
```json
{
  "items": [
    {
      "id": 2,
      "branch_id": 14,
      "name": "Yuqori",
      "sort_order": 2,
      "is_active": true,
      "version": 1
    }
  ],
  "next_cursor": null
}
```

Umumiy auth/scope, schema va mutation qoidalari amal qiladi.

### E05. Qavat yaratish

**`POST /api/v1/kitchen/v2/floors`**  
Ruxsat: OWNER/MANAGER.

Request body:
```json
{
  "branch_id": 14,
  "name": "Yuqori",
  "sort_order": 2
}
```

Response **201**:
```json
{
  "id": 2,
  "branch_id": 14,
  "name": "Yuqori",
  "sort_order": 2,
  "is_active": true,
  "version": 1
}
```

branch_id xodimda profildan olinishi mumkin; OWNER uchun required.

### E06. Qavat tahriri/deaktivatsiyasi

**`PATCH /api/v1/kitchen/v2/floors/{floor_id}`**  
Ruxsat: OWNER/MANAGER.

Request body:
```json
{
  "expected_version": 1,
  "name": "2-qavat",
  "sort_order": 2,
  "is_active": true
}
```

Response **200**:
```json
{
  "id": 2,
  "branch_id": 14,
  "name": "2-qavat",
  "sort_order": 2,
  "is_active": true,
  "version": 2
}
```

name/sort_order/is_active optional, kamida bittasi. Faol hudud/bron/seating bo‘lsa deaktivatsiya 409 FLOOR_IN_USE; hard delete yo‘q.

### E07. Zal/hududlar

**`GET /api/v1/kitchen/v2/halls`**  
Ruxsat: Barcha xodimlar.

Request body: **yo‘q**. Query namunasi:
```json
{
  "branch_id": 14,
  "floor_id": 2
}
```

Response **200**:
```json
{
  "items": [
    {
      "id": 1,
      "branch_id": 14,
      "floor_id": 2,
      "name": "Katta zal",
      "is_active": true,
      "sort_order": 1,
      "version": 1
    }
  ],
  "next_cursor": null
}
```

Umumiy auth/scope, schema va mutation qoidalari amal qiladi.

### E08. Zal yaratish

**`POST /api/v1/kitchen/v2/halls`**  
Ruxsat: OWNER/MANAGER.

Request body:
```json
{
  "branch_id": 14,
  "floor_id": 2,
  "name": "Katta zal",
  "sort_order": 1
}
```

Response **201**:
```json
{
  "id": 1,
  "branch_id": 14,
  "floor_id": 2,
  "name": "Katta zal",
  "is_active": true,
  "sort_order": 1,
  "version": 1
}
```

floor_id optional/null; mavjud kitchen_halls yozuvi kengaytiriladi.

### E09. Zal tahriri

**`PATCH /api/v1/kitchen/v2/halls/{hall_id}`**  
Ruxsat: OWNER/MANAGER.

Request body:
```json
{
  "expected_version": 1,
  "floor_id": 2,
  "name": "VIP hudud",
  "is_active": true
}
```

Response **200**:
```json
{
  "id": 1,
  "branch_id": 14,
  "floor_id": 2,
  "name": "VIP hudud",
  "is_active": true,
  "sort_order": 1,
  "version": 2
}
```

O‘zgartiriladigan maydonlar optional; floor_id:null bog‘lanishni olib tashlaydi. Branch boshqa filialga ko‘chirilmaydi. Band/kelajak bronli joylari bor hududni deaktivatsiya qilish 409 HALL_IN_USE.

### E10. Xizmat joyi yaratish

**`POST /api/v1/kitchen/v2/places`**  
Ruxsat: OWNER/MANAGER.

Request body:
```json
{
  "hall_id": 1,
  "name": "So‘ri 3",
  "place_type": "SUPA",
  "seats": 6,
  "sort_order": 3
}
```

Response **201**:
```json
{
  "id": 7,
  "branch_id": 14,
  "hall_id": 1,
  "floor_id": 2,
  "name": "So‘ri 3",
  "place_type": "SUPA",
  "seats": 6,
  "is_active": true,
  "sort_order": 3,
  "version": 1
}
```

place_type TABLE|ROOM|SUPA. kitchen_tables jadvali kengaytiriladi, IDlar saqlanadi. Branch/floor hall’dan. ROOM bitta xizmat joyi; uning ichidagi stollarni ikkinchi marta band deb sanash yo‘q.

### E11. Xizmat joyi tahriri

**`PATCH /api/v1/kitchen/v2/places/{place_id}`**  
Ruxsat: OWNER/MANAGER.

Request body:
```json
{
  "expected_version": 1,
  "name": "So‘ri 3",
  "seats": 8,
  "is_active": true
}
```

Response **200**:
```json
{
  "id": 7,
  "branch_id": 14,
  "hall_id": 1,
  "floor_id": 2,
  "name": "So‘ri 3",
  "place_type": "SUPA",
  "seats": 8,
  "is_active": true,
  "sort_order": 3,
  "version": 2
}
```

name, seats, place_type, sort_order, hall_id, is_active optional. Band/bronli joyni strukturaviy ko‘chirish yoki deaktivatsiya 409 PLACE_IN_USE; faqat shu filialdagi hall. hard delete yo‘q.

### E12. Filtrlangan joylar xaritasi

**`GET /api/v1/kitchen/v2/map`**  
Ruxsat: Barcha xodimlar.

Request body: **yo‘q**. Query namunasi:
```json
{
  "branch_id": 14,
  "floor_id": 2,
  "hall_id": 1,
  "place_type": "SUPA",
  "status": "BUSY",
  "search": "3",
  "cursor": null,
  "limit": 50
}
```

Response **200**:
```json
{
  "as_of": "2026-10-29T18:30:00+05:00",
  "branch_id": 14,
  "counts": {
    "all": 3,
    "free": 1,
    "busy": 1,
    "reserved": 1
  },
  "items": [
    {
      "id": 7,
      "branch_id": 14,
      "hall_id": 1,
      "floor_id": 2,
      "name": "So‘ri 3",
      "place_type": "SUPA",
      "seats": 6,
      "is_active": true,
      "sort_order": 3,
      "version": 1,
      "status": "BUSY",
      "seating_id": 91,
      "order": {
        "id": 41,
        "total_amount": "225000.00",
        "financial_status": "UNPAID",
        "waiter_name": "Javohir"
      },
      "reservation": null,
      "next_reservation": {
        "id": 32,
        "starts_at": "2026-10-29T21:00:00+05:00"
      }
    }
  ],
  "next_cursor": null
}
```

status ALL|FREE|BUSY|RESERVED. counts qavat/hudud/tur/search bo‘yicha, status filtri qo‘llanishidan oldin. BUSY seating release bo‘lmaguncha ustun; joriy CONFIRMED bron va ochiq seating yo‘q bo‘lsa RESERVED; kelajak bron faqat badge. Estimated end o‘tgan CONFIRMED bron avtomatik bo‘shamaydi; overdue flag beriladi, xodim cancel/seat qiladi. Faqat kelajak bronli joy hozir FREE. Bron intervali [start,end). Bo‘sh order/reservation null. Server vaqtiga qarab hisoblaydi.

### E13. Bronlar ro‘yxati

**`GET /api/v1/kitchen/v2/reservations`**  
Ruxsat: WAITER/CASHIER(read)/OWNER/MANAGER.

Request body: **yo‘q**. Query namunasi:
```json
{
  "branch_id": 14,
  "place_id": 7,
  "date": "2026-10-29",
  "status": "CONFIRMED"
}
```

Response **200**:
```json
{
  "items": [
    {
      "id": 31,
      "branch_id": 14,
      "place_id": 7,
      "customer_name": "Ali",
      "phone": "+998901234567",
      "guests": 4,
      "starts_at": "2026-10-29T18:00:00+05:00",
      "estimated_ends_at": "2026-10-29T20:00:00+05:00",
      "status": "CONFIRMED",
      "note": null,
      "version": 1
    }
  ],
  "next_cursor": null
}
```

Status CONFIRMED|SEATED|CANCELLED; sana filial timezone. CASHIER faqat o‘qiydi.

### E14. Bron yaratish

**`POST /api/v1/kitchen/v2/reservations`**  
Ruxsat: WAITER/OWNER/MANAGER.

Request body:
```json
{
  "place_id": 7,
  "customer_name": "Ali",
  "phone": "+998901234567",
  "guests": 4,
  "starts_at": "2026-10-29T18:00:00+05:00",
  "estimated_ends_at": "2026-10-29T20:00:00+05:00",
  "note": null
}
```

Response **201**:
```json
{
  "id": 31,
  "branch_id": 14,
  "place_id": 7,
  "customer_name": "Ali",
  "phone": "+998901234567",
  "guests": 4,
  "starts_at": "2026-10-29T18:00:00+05:00",
  "estimated_ends_at": "2026-10-29T20:00:00+05:00",
  "status": "CONFIRMED",
  "note": null,
  "version": 1
}
```

note optional. Phone optional/null, ism va vaqt required; depozit yo‘q. guests>0; end>start. Shu joydagi CONFIRMED/SEATED rejalashtirilgan interval kesishsa 409 RESERVATION_CONFLICT. Transaction+DB exclusion/ekvivalent lock bilan parallel race himoyasi.

### E15. Bron tahriri

**`PATCH /api/v1/kitchen/v2/reservations/{reservation_id}`**  
Ruxsat: WAITER/OWNER/MANAGER.

Request body:
```json
{
  "expected_version": 1,
  "starts_at": "2026-10-29T18:30:00+05:00",
  "estimated_ends_at": "2026-10-29T20:30:00+05:00"
}
```

Response **200**:
```json
{
  "id": 31,
  "branch_id": 14,
  "place_id": 7,
  "customer_name": "Ali",
  "phone": "+998901234567",
  "guests": 4,
  "starts_at": "2026-10-29T18:30:00+05:00",
  "estimated_ends_at": "2026-10-29T20:30:00+05:00",
  "status": "CONFIRMED",
  "note": null,
  "version": 2
}
```

Faqat CONFIRMED; create maydonlari optional patch, kamida biri. O‘sha parallel overlap tekshiruvi.

### E16. Bron bekor qilish

**`POST /api/v1/kitchen/v2/reservations/{reservation_id}/cancel`**  
Ruxsat: WAITER/OWNER/MANAGER.

Request body:
```json
{
  "expected_version": 1,
  "reason": "Mijoz kelmaydi"
}
```

Response **200**:
```json
{
  "id": 31,
  "branch_id": 14,
  "place_id": 7,
  "customer_name": "Ali",
  "phone": "+998901234567",
  "guests": 4,
  "starts_at": "2026-10-29T18:00:00+05:00",
  "estimated_ends_at": "2026-10-29T20:00:00+05:00",
  "status": "CANCELLED",
  "note": null,
  "version": 2,
  "cancel_reason": "Mijoz kelmaydi"
}
```

Faqat CONFIRMED. O‘tirgan mijozning seating/order’i bu endpoint bilan yopilmaydi.

### E17. Bron bo‘yicha joylashtirish

**`POST /api/v1/kitchen/v2/reservations/{reservation_id}/seat`**  
Ruxsat: WAITER/OWNER/MANAGER.

Request body:
```json
{
  "expected_version": 1,
  "order_external_id": "KO-demo-001"
}
```

Response **201**:
```json
{
  "reservation_id": 31,
  "reservation_status": "SEATED",
  "seating_id": 91,
  "order_id": 41,
  "place_id": 7,
  "place_status": "BUSY",
  "order_version": 1,
  "reservation_version": 2
}
```

Joy amalda band bo‘lsa 409 PLACE_OCCUPIED, hatto bron vaqti o‘tgan bo‘lsa ham. Seating+order+bron bir transaction. Retry bir xil obyektlar.

## 5. Kitchen bo‘limlari va kunlik porsiya

### E18. Oshxona bo‘limlari

**`GET /api/v1/kitchen/v2/stations`**  
Ruxsat: Barcha xodimlar.

Request body: **yo‘q**. Query namunasi:
```json
{
  "branch_id": 14
}
```

Response **200**:
```json
{
  "items": [
    {
      "id": 5,
      "branch_id": 14,
      "name": "Grill",
      "is_active": true,
      "version": 1
    }
  ],
  "next_cursor": null
}
```

COOK faqat biriktirilgan stationlar. Mavjud /api/v1/stations POS nuqtasi; bu kitchen stations alohida resurs.

### E19. Bo‘lim yaratish

**`POST /api/v1/kitchen/v2/stations`**  
Ruxsat: OWNER.

Request body:
```json
{
  "branch_id": 14,
  "name": "Grill"
}
```

Response **201**:
```json
{
  "id": 5,
  "branch_id": 14,
  "name": "Grill",
  "is_active": true,
  "version": 1
}
```

OWNER kompaniyasi ichida.

### E20. Bo‘lim tahriri

**`PATCH /api/v1/kitchen/v2/stations/{station_id}`**  
Ruxsat: OWNER.

Request body:
```json
{
  "expected_version": 1,
  "name": "Shashlik",
  "is_active": true
}
```

Response **200**:
```json
{
  "id": 5,
  "branch_id": 14,
  "name": "Shashlik",
  "is_active": true,
  "version": 2
}
```

name/is_active optional; faol ticket/taom routing bo‘lsa deactivate 409 STATION_IN_USE.

### E21. Bo‘lim a’zolari

**`GET /api/v1/kitchen/v2/stations/{station_id}/members`**  
Ruxsat: OWNER/MANAGER.

Request body: **yo‘q**. Query namunasi:
```json
{}
```

Response **200**:
```json
{
  "items": [
    {
      "user_id": 9,
      "display_name": "Alisher",
      "role": "COOK"
    }
  ],
  "next_cursor": null
}
```

Umumiy auth/scope, schema va mutation qoidalari amal qiladi.

### E22. Mavjud oshpazlarni biriktirish

**`PUT /api/v1/kitchen/v2/stations/{station_id}/members`**  
Ruxsat: OWNER/MANAGER.

Request body:
```json
{
  "expected_version": 1,
  "user_ids": [
    9,
    10
  ]
}
```

Response **200**:
```json
{
  "station_id": 5,
  "user_ids": [
    9,
    10
  ],
  "version": 2
}
```

To‘liq replacement. User yangi yaratilmaydi, role/branch membership o‘zgarmaydi. Faqat shu filialdagi faol COOK; owner o‘z identitysi bilan company-scope cook action qila oladi. Aktiv claim egasini olib tashlashda 409 ACTIVE_CLAIM_EXISTS yoki alohida audited reassign talab.

### E23. Taomning kitchen sozlamalari

**`GET /api/v1/kitchen/v2/product-settings`**  
Ruxsat: Barcha xodimlar.

Request body: **yo‘q**. Query namunasi:
```json
{
  "branch_id": 14,
  "product_id": 1
}
```

Response **200**:
```json
{
  "items": [
    {
      "product_id": 1,
      "branch_id": 14,
      "station_id": 5,
      "qty_step": "1.000",
      "availability_mode": "FINITE",
      "returnable_to_stock": false,
      "version": 1
    }
  ],
  "next_cursor": null
}
```

Umumiy auth/scope, schema va mutation qoidalari amal qiladi.

### E24. Taomni bo‘limga yo‘naltirish

**`PUT /api/v1/kitchen/v2/products/{product_id}/kitchen-settings`**  
Ruxsat: OWNER/MANAGER.

Request body:
```json
{
  "branch_id": 14,
  "expected_version": 1,
  "station_id": 5,
  "qty_step": "1.000",
  "availability_mode": "FINITE",
  "returnable_to_stock": false
}
```

Response **200**:
```json
{
  "product_id": 1,
  "branch_id": 14,
  "station_id": 5,
  "qty_step": "1.000",
  "availability_mode": "FINITE",
  "returnable_to_stock": false,
  "version": 2
}
```

Birinchi config expected_version=0. availability_mode FINITE|ON_DEMAND; ON_DEMANDda available=null, limit emas; harakat va sotilgan miqdor tarixi baribir bor. Mavjud ticket routing snapshot o‘zgarmaydi. qty_step o‘zgarishi aktiv rezervni buzsa 409. Restock faqat sozlamada mos non/suv kabi mahsulot; tayyor taom uchun false.

### E25. Joriy oshxona kuni

**`GET /api/v1/kitchen/v2/days/current`**  
Ruxsat: Barcha xodimlar.

Request body: **yo‘q**. Query namunasi:
```json
{
  "branch_id": 14
}
```

Response **200**:
```json
{
  "day": {
    "id": 70,
    "branch_id": 14,
    "business_date": "2026-10-29",
    "timezone": "Asia/Tashkent",
    "status": "OPEN",
    "carry_forward_enabled": false,
    "version": 1
  }
}
```

Ochilmagan bo‘lsa day:null. Midnight avtomatik close emas.

### E26. Oshxona kunini ochish

**`POST /api/v1/kitchen/v2/days`**  
Ruxsat: OWNER/MANAGER.

Request body:
```json
{
  "branch_id": 14,
  "business_date": "2026-10-29"
}
```

Response **201**:
```json
{
  "id": 70,
  "branch_id": 14,
  "business_date": "2026-10-29",
  "status": "OPEN",
  "carry_forward_enabled": false,
  "version": 1
}
```

Filialda bitta OPEN kun. Yangi kun qoldig‘i 0; carry-forward OFF. Ishonchli server sanasi/timezone; kelajak sanaga oddiy ochish rad.

### E27. Kunlik miqdorlar

**`GET /api/v1/kitchen/v2/days/{day_id}/availability`**  
Ruxsat: Barcha xodimlar.

Request body: **yo‘q**. Query namunasi:
```json
{
  "station_id": 5,
  "product_id": 1
}
```

Response **200**:
```json
{
  "items": [
    {
      "product_id": 1,
      "station_id": 5,
      "day_id": 70,
      "qty_step": "1.000",
      "availability_mode": "FINITE",
      "received": "20.000",
      "adjustment": "0.000",
      "restocked": "0.000",
      "reserved": "5.000",
      "consumed": "3.000",
      "wasted": "0.000",
      "written_off": "0.000",
      "available": "12.000",
      "version": 4
    }
  ],
  "next_cursor": null
}
```

COOK assigned scope; waiter read. Qolgan huquqlar branch bo‘yicha.

### E28. Porsiya kirimi

**`POST /api/v1/kitchen/v2/days/{day_id}/receipts`**  
Ruxsat: COOK(assigned)/OWNER.

Request body:
```json
{
  "product_id": 1,
  "station_id": 5,
  "quantity": "20.000",
  "reason": "Ertalabki tayyor porsiyalar",
  "expected_version": 0
}
```

Response **201**:
```json
{
  "movement": {
    "id": 900,
    "day_id": 70,
    "product_id": 1,
    "type": "RECEIPT",
    "quantity": "20.000",
    "reason": "Ertalabki tayyor porsiyalar",
    "actor_id": 9,
    "at": "2026-10-29T09:00:00+05:00",
    "operation_id": "op-900"
  },
  "availability": {
    "product_id": 1,
    "station_id": 5,
    "day_id": 70,
    "qty_step": "1.000",
    "availability_mode": "FINITE",
    "received": "20.000",
    "adjustment": "0.000",
    "restocked": "0.000",
    "reserved": "0.000",
    "consumed": "0.000",
    "wasted": "0.000",
    "written_off": "0.000",
    "available": "20.000",
    "version": 1
  }
}
```

expected_version mahsulotning day balance version’i, birinchi yozuv 0. quantity>0 va step. Kun yopilgan bo‘lsa 409 KITCHEN_DAY_CLOSED.

### E29. Porsiya tuzatish

**`POST /api/v1/kitchen/v2/days/{day_id}/adjustments`**  
Ruxsat: COOK(assigned)/OWNER.

Request body:
```json
{
  "product_id": 1,
  "station_id": 5,
  "delta": "-2.000",
  "reason": "Ikki porsiya sifatsiz",
  "expected_version": 4
}
```

Response **201**:
```json
{
  "movement": {
    "id": 901,
    "day_id": 70,
    "product_id": 1,
    "type": "ADJUSTMENT",
    "quantity": "-2.000",
    "reason": "Ikki porsiya sifatsiz",
    "actor_id": 9,
    "at": "2026-10-29T09:00:00+05:00",
    "operation_id": "op-901"
  },
  "availability": {
    "product_id": 1,
    "station_id": 5,
    "day_id": 70,
    "qty_step": "1.000",
    "availability_mode": "FINITE",
    "received": "20.000",
    "adjustment": "-2.000",
    "restocked": "0.000",
    "reserved": "5.000",
    "consumed": "3.000",
    "wasted": "0.000",
    "written_off": "0.000",
    "available": "10.000",
    "version": 5
  }
}
```

delta≠0; client Qo‘shish/Ayirish tanlovidan signed delta chiqaradi. available manfiy bo‘lsa 409 INSUFFICIENT_AVAILABLE; rezerv qoldig‘i tuzatish bilan yo‘qolmaydi.

### E30. O‘zgarmas movement tarixi

**`GET /api/v1/kitchen/v2/days/{day_id}/movements`**  
Ruxsat: COOK(assigned)/OWNER/MANAGER.

Request body: **yo‘q**. Query namunasi:
```json
{
  "product_id": 1,
  "station_id": 5,
  "limit": 50
}
```

Response **200**:
```json
{
  "items": [
    {
      "id": 900,
      "day_id": 70,
      "product_id": 1,
      "type": "RECEIPT",
      "quantity": "20.000",
      "reason": "Ertalabki tayyor porsiyalar",
      "actor_id": 9,
      "at": "2026-10-29T09:00:00+05:00",
      "operation_id": "op-900"
    }
  ],
  "next_cursor": null
}
```

Receipt/adjustment/reserve/release/consume/restock/waste/write-off uchun actor, source order/item, operation_id saqlansin; edit/delete yo‘q.

### E31. Kun yopishni oldindan tekshirish

**`GET /api/v1/kitchen/v2/days/{day_id}/close-preview`**  
Ruxsat: OWNER/MANAGER.

Request body: **yo‘q**. Query namunasi:
```json
{}
```

Response **200**:
```json
{
  "day_id": 70,
  "version": 1,
  "can_close": false,
  "blockers": [
    {
      "code": "UNFINISHED_KITCHEN_ITEMS",
      "order_id": 41,
      "item_id": 101,
      "quantity": "5.000"
    }
  ],
  "write_off": [
    {
      "product_id": 1,
      "quantity": "12.000"
    }
  ]
}
```

Bu preview lock emas. close qayta lock/tekshirish qiladi; pending items va reserved>0 blocker.

### E32. Oshxona kunini yakunlash

**`POST /api/v1/kitchen/v2/days/{day_id}/close`**  
Ruxsat: OWNER/MANAGER.

Request body:
```json
{
  "expected_version": 1,
  "reason": "Kun yakuni",
  "confirm_write_off": true
}
```

Response **200**:
```json
{
  "id": 70,
  "status": "CLOSED",
  "closed_at": "2026-10-29T23:00:00+05:00",
  "carry_forward_enabled": false,
  "write_off": [
    {
      "product_id": 1,
      "quantity": "12.000"
    }
  ],
  "version": 2
}
```

Misol blockerlar hal etilgandan keyingi response. Qolgan available WRITE_OFF harakati bilan 0; tarix o‘chmaydi. Tugallanmagan ticketlar qo‘lda topshiriladi yoki sababli cancel/disposition; avtomatik SERVED yo‘q. Ayni key replay yana write-off qilmaydi; yangi key CLOSED kunga 409 DAY_ALREADY_CLOSED.

## 6. Buyurtma, qisman oshxona oqimi, to‘lov va release

### E33. Buyurtma ochish / bronsiz joylashtirish

**`POST /api/v1/kitchen/v2/orders`**  
Ruxsat: WAITER/CASHIER/OWNER/MANAGER.

Request body:
```json
{
  "external_id": "KO-demo-001",
  "branch_id": 14,
  "place_id": 7,
  "guests": 4,
  "customer_id": null,
  "note": null
}
```

Response **201**:
```json
{
  "id": 41,
  "external_id": "KO-demo-001",
  "workflow_version": 2,
  "branch_id": 14,
  "place_id": 7,
  "seating_id": 91,
  "waiter_id": 8,
  "customer_id": null,
  "financial_status": "UNPAID",
  "kitchen_status": "PENDING",
  "occupancy_status": "OCCUPIED",
  "status": "OPEN",
  "total_amount": "0.00",
  "version": 1,
  "items": []
}
```

customer_id/note optional; place_id null stolsiz; guests>=0. Yangi order itemlarsiz, draft lokal. Place lock va active seating unique DB invariant; parallel ochishda bittasi201 ikkinchisi409 PLACE_OCCUPIED. Ayni vaqtga CONFIRMED bron bo‘lsa409 RESERVATION_PRESENT va /reservations/{id}/seat ishlatiladi. Kelajak bron badge, hozir bo‘sh joyga avtomatik taqiq emas; taxminiy chiqish vaqtini majburlamaymiz.

### E34. Buyurtma tafsiloti

**`GET /api/v1/kitchen/v2/orders/{order_id}`**  
Ruxsat: WAITER(assigned)/CASHIER/OWNER/MANAGER.

Request body: **yo‘q**. Query namunasi:
```json
{}
```

Response **200**:
```json
{
  "id": 41,
  "external_id": "KO-demo-001",
  "workflow_version": 2,
  "branch_id": 14,
  "place_id": 7,
  "seating_id": 91,
  "waiter_id": 8,
  "customer_id": null,
  "financial_status": "UNPAID",
  "kitchen_status": "PENDING",
  "occupancy_status": "OCCUPIED",
  "status": "OPEN",
  "total_amount": "225000.00",
  "version": 1,
  "items": [
    {
      "id": 101,
      "product_id": 1,
      "quantity": "5.000",
      "unit_price": "45000.00",
      "discount_amount": "0.00",
      "amount": "225000.00",
      "course": 1,
      "station_id": 5,
      "note": "Piyozsiz"
    }
  ]
}
```

COOK uchun moliyaviy tafsilot emas, assigned queue/ticket proyeksiyasi. Javobda barcha item quantity bucketlari va ticket_id ham qaytarilsin; namuna hisob qatorlarini ko‘rsatadi.

### E35. Buyurtma tashqi kodi orqali reconcile

**`GET /api/v1/kitchen/v2/orders/by-external-id/{external_id}`**  
Ruxsat: WAITER(assigned)/CASHIER/OWNER/MANAGER.

Request body: **yo‘q**. Query namunasi:
```json
{}
```

Response **200**:
```json
{
  "id": 41,
  "external_id": "KO-demo-001",
  "workflow_version": 2,
  "branch_id": 14,
  "place_id": 7,
  "seating_id": 91,
  "waiter_id": 8,
  "customer_id": null,
  "financial_status": "UNPAID",
  "kitchen_status": "PENDING",
  "occupancy_status": "OCCUPIED",
  "status": "OPEN",
  "total_amount": "225000.00",
  "version": 1,
  "items": [
    {
      "id": 101,
      "product_id": 1,
      "quantity": "5.000",
      "unit_price": "45000.00",
      "discount_amount": "0.00",
      "amount": "225000.00",
      "course": 1,
      "station_id": 5,
      "note": "Piyozsiz"
    }
  ]
}
```

Tenant+branch+order visibility har safar, shu jumladan idempotent open replay. Boshqa scope external_id’si 404.

### E36. Qo‘shimcha taomlarni yuborish

**`POST /api/v1/kitchen/v2/orders/{order_id}/items`**  
Ruxsat: WAITER(assigned)/OWNER/MANAGER.

Request body:
```json
{
  "expected_version": 1,
  "items": [
    {
      "client_line_id": "line-uuid-1",
      "product_id": 1,
      "quantity": "5.000",
      "note": "Piyozsiz"
    }
  ]
}
```

Response **200**:
```json
{
  "order_id": 41,
  "version": 2,
  "course": 1,
  "item_ids": [
    101
  ],
  "tickets": [
    {
      "id": 501,
      "order_id": 41,
      "branch_id": 14,
      "station_id": 5,
      "course": 1,
      "claimed_by": null,
      "version": 1,
      "items": [
        {
          "id": 101,
          "product_id": 1,
          "name": "Shashlik",
          "quantity": "5.000",
          "waiting_quantity": "5.000",
          "preparing_quantity": "0.000",
          "ready_quantity": "0.000",
          "handed_quantity": "0.000",
          "cancelled_quantity": "0.000",
          "note": "Piyozsiz"
        }
      ]
    }
  ],
  "total_amount": "225000.00"
}
```

Narx clientdan olinmaydi: faol branch offer narxi, qty_step va station serverdan; send payti snapshot. Yetarli porsiya bo‘lmasa butun batch 409 INSUFFICIENT_AVAILABLE, qisman yozish yo‘q. Reservelar bir transactionda tartibli product locks. course hisoblash lock ichida. Idempotency-Key va order+client_line_id unikal; ayni line ID boshqa payload bo‘lsa 409 LINE_PAYLOAD_MISMATCH. Noaniq retry ikki porsiya rezerv qilmaydi.

### E37. Buyurtma ofitsiantini almashtirish

**`POST /api/v1/kitchen/v2/orders/{order_id}/assign-waiter`**  
Ruxsat: OWNER/MANAGER.

Request body:
```json
{
  "expected_version": 2,
  "waiter_id": 12,
  "reason": "Smena almashdi"
}
```

Response **200**:
```json
{
  "order_id": 41,
  "waiter_id": 12,
  "version": 3
}
```

Faqat shu filialdagi faol WAITER; audit va yangi notification routing. Oldingi waiterning boshqa identitysi bilan ishlash yo‘q.

### E38. Kitchen navbati

**`GET /api/v1/kitchen/v2/queue`**  
Ruxsat: COOK(assigned)/OWNER; MANAGER read-only.

Request body: **yo‘q**. Query namunasi:
```json
{
  "branch_id": 14,
  "station_id": 5,
  "state": "PENDING",
  "limit": 50
}
```

Response **200**:
```json
{
  "items": [
    {
      "id": 501,
      "order_id": 41,
      "branch_id": 14,
      "station_id": 5,
      "course": 1,
      "claimed_by": null,
      "version": 1,
      "items": [
        {
          "id": 101,
          "product_id": 1,
          "name": "Shashlik",
          "quantity": "5.000",
          "waiting_quantity": "5.000",
          "preparing_quantity": "0.000",
          "ready_quantity": "0.000",
          "handed_quantity": "0.000",
          "cancelled_quantity": "0.000",
          "note": "Piyozsiz"
        }
      ]
    }
  ],
  "next_cursor": null
}
```

Moliyaviy narx/jami kerak emas. Tartib created_at,id FIFO; faqat UNPAID emas, PAID hali tugamagan ticketlar ham kiradi. state PENDING|COMPLETED|ALL. Claim egasi va quantity buckets ko‘rinsin.

### E39. Ticketni atomar qabul qilish

**`POST /api/v1/kitchen/v2/tickets/{ticket_id}/claim`**  
Ruxsat: COOK(assigned)/OWNER.

Request body:
```json
{
  "expected_version": 1
}
```

Response **200**:
```json
{
  "id": 501,
  "order_id": 41,
  "branch_id": 14,
  "station_id": 5,
  "course": 1,
  "claimed_by": 9,
  "version": 2,
  "items": [
    {
      "id": 101,
      "product_id": 1,
      "name": "Shashlik",
      "quantity": "5.000",
      "waiting_quantity": "5.000",
      "preparing_quantity": "0.000",
      "ready_quantity": "0.000",
      "handed_quantity": "0.000",
      "cancelled_quantity": "0.000",
      "note": "Piyozsiz"
    }
  ]
}
```

Bitta winner, ikkinchisi 409 TICKET_ALREADY_CLAIMED. Oddiy claim vaqt o‘tishi bilan avtomatik boshqa cookka berilmaydi; manager sabab bilan qayta biriktiradi.

### E40. Ticketni qayta biriktirish

**`POST /api/v1/kitchen/v2/tickets/{ticket_id}/reassign`**  
Ruxsat: OWNER/MANAGER.

Request body:
```json
{
  "expected_version": 2,
  "cook_id": 10,
  "reason": "Oshpaz ishini yakunladi"
}
```

Response **200**:
```json
{
  "id": 501,
  "order_id": 41,
  "branch_id": 14,
  "station_id": 5,
  "course": 1,
  "claimed_by": 10,
  "version": 3,
  "items": [
    {
      "id": 101,
      "product_id": 1,
      "name": "Shashlik",
      "quantity": "5.000",
      "waiting_quantity": "5.000",
      "preparing_quantity": "0.000",
      "ready_quantity": "0.000",
      "handed_quantity": "0.000",
      "cancelled_quantity": "0.000",
      "note": "Piyozsiz"
    }
  ]
}
```

cook_id null claimni bo‘shatadi; oldingi cook keyingi mutationda 409/403 oladi. Tayyorlik miqdorlari o‘zgarmaydi.

### E41. Qisman tayyorlashni boshlash

**`POST /api/v1/kitchen/v2/tickets/{ticket_id}/start`**  
Ruxsat: Claim egasi COOK / OWNER.

Request body:
```json
{
  "expected_version": 2,
  "items": [
    {
      "item_id": 101,
      "quantity": "2.000"
    }
  ]
}
```

Response **200**:
```json
{
  "ticket_id": 501,
  "version": 3,
  "items": [
    {
      "item_id": 101,
      "waiting_quantity": "3.000",
      "preparing_quantity": "2.000",
      "ready_quantity": "0.000",
      "handed_quantity": "0.000",
      "cancelled_quantity": "0.000"
    }
  ]
}
```

waiting→preparing; quantity waiting’dan oshmaydi. Batch atomic. Manager ordinary start qila olmaydi.

### E42. Qisman tayyor belgilash

**`POST /api/v1/kitchen/v2/tickets/{ticket_id}/ready`**  
Ruxsat: Claim egasi COOK / OWNER.

Request body:
```json
{
  "expected_version": 3,
  "items": [
    {
      "item_id": 101,
      "quantity": "2.000"
    }
  ]
}
```

Response **200**:
```json
{
  "ticket_id": 501,
  "version": 4,
  "items": [
    {
      "item_id": 101,
      "waiting_quantity": "3.000",
      "preparing_quantity": "0.000",
      "ready_quantity": "2.000",
      "handed_quantity": "0.000",
      "cancelled_quantity": "0.000"
    }
  ],
  "notification_id": 601
}
```

Faqat preparing→ready. Transactional outbox assigned waiterga notification yaratadi. Bir key replay ikkinchi notification/miqdor emas.

### E43. Qisman topshirish

**`POST /api/v1/kitchen/v2/tickets/{ticket_id}/handover`**  
Ruxsat: WAITER(assigned)/OWNER.

Request body:
```json
{
  "expected_version": 4,
  "items": [
    {
      "item_id": 101,
      "quantity": "2.000"
    }
  ]
}
```

Response **200**:
```json
{
  "ticket_id": 501,
  "version": 5,
  "items": [
    {
      "item_id": 101,
      "waiting_quantity": "3.000",
      "preparing_quantity": "0.000",
      "ready_quantity": "0.000",
      "handed_quantity": "2.000",
      "cancelled_quantity": "0.000"
    }
  ],
  "movement": {
    "type": "CONSUME",
    "quantity": "2.000"
  }
}
```

ready→handed; reserved kamayib consumed oshadi. COOK ready qiladi, waiter qabul/topshiradi; bir amalni ikkalasi alohida consume qilmaydi. Server statusni quantitylardan hosil qiladi.

### E44. Tayyorlanmagan/tayyorlanayotgan qismni bekor qilish

**`POST /api/v1/kitchen/v2/orders/{order_id}/items/{item_id}/cancel`**  
Ruxsat: WAITER(assigned) to‘lovgacha; OWNER/MANAGER.

Request body:
```json
{
  "expected_version": 2,
  "quantity": "1.000",
  "from_state": "WAITING",
  "disposition": "RELEASE",
  "reason": "Mijoz rad etdi"
}
```

Response **200**:
```json
{
  "order_id": 41,
  "item_id": 101,
  "cancelled_quantity": "1.000",
  "financial_adjustment": "45000.00",
  "new_total_amount": "180000.00",
  "order_version": 3,
  "ticket_version": 2,
  "movement": {
    "type": "RELEASE",
    "quantity": "1.000"
  }
}
```

from_state WAITING|PREPARING|READY; HANDED uchun /returns. WAITING→RELEASE; PREPARING/READY→WASTE (default, qayta sotilmaydi), yoki returnable product uchun RESTOCK. Rezerv har holatda bir marta kamayadi; READY restock mavjud rezervni bo‘shatadi, qayta RECEIPT qo‘shmaydi. PAID orderda bu endpoint 409 USE_RETURN_FLOW; reason required. Tegishli ticket/balance ham lock va version+1.

### E45. Topshirilgan taomni qaytarish

**`POST /api/v1/kitchen/v2/orders/{order_id}/returns`**  
Ruxsat: WAITER to‘lovgacha(assigned); CASHIER/OWNER/MANAGER to‘lovdan keyin.

Request body:
```json
{
  "expected_version": 4,
  "items": [
    {
      "item_id": 102,
      "quantity": "1.000",
      "disposition": "RESTOCK",
      "from_state": "HANDED"
    }
  ],
  "reason": "Ochilmagn suv qaytdi",
  "refund_allocations": []
}
```

Response **201**:
```json
{
  "return_id": 71,
  "order_id": 41,
  "total_amount": "5000.00",
  "debt_reduced": "0.00",
  "refunded": "0.00",
  "unpaid_bill_reduction": "5000.00",
  "order_version": 5,
  "items": [
    {
      "item_id": 102,
      "quantity": "1.000",
      "restocked": "1.000"
    }
  ]
}
```

from_state HANDED|WAITING|PREPARING|READY. UNPAIDda HANDED uchun return; boshqa qismlar /cancel. PAIDda hali topshirilmagan qismni ham shu audited return bilan moliyaviy revers qilish mumkin. Miqdor tegishli bucket qolganidan oshmasin. WAITING→RELEASE, PREPARING/READY→WASTE yoki returnable mahsulot uchun RELEASE; HANDED→RESTOCK yoki NO_RESTOCK. Tayyor taom restock emas. PAIDda debt-first, qolgani original account remaining cap; refund_allocations [{cashbox_id,amount}] pul qaytsa required. 100000/60000/40000: return20000→debt_reduced20000/refund0; return50000→debt_reduced40000/refund10000. Asl qator saqlanadi, chekda qaytgan qism ustidan chiziq. HANDED return’da original handed history saqlanib returned_quantity alohida yuradi. Yopilgan kundagi handed RESTOCK yangi OPEN kun ledgeriga, original kun o‘zgarmaydi; OPEN kun yo‘q bo‘lsa RESTOCK rad. Namuna UNPAID suv returni.

### E46. Hisobni to‘lov bilan yopish

**`POST /api/v1/kitchen/v2/orders/{order_id}/settle`**  
Ruxsat: CASHIER/OWNER/MANAGER.

Request body:
```json
{
  "expected_version": 4,
  "sale_external_id": "KS-demo-001",
  "pos_station_id": 3,
  "customer_id": 15,
  "debt_due_date": "2026-11-05",
  "payments": [
    {
      "payment_type": "CASH",
      "cashbox_id": 1,
      "amount": "60000.00"
    },
    {
      "payment_type": "DEBT",
      "cashbox_id": null,
      "amount": "40000.00"
    }
  ],
  "cash_received": "60000.00",
  "change_amount": "0.00"
}
```

Response **200**:
```json
{
  "order_id": 41,
  "sale_id": 5120,
  "sale_external_id": "KS-demo-001",
  "total_amount": "100000.00",
  "financial_status": "PAID",
  "debt_amount": "40000.00",
  "kitchen_status": "PENDING",
  "occupancy_status": "OCCUPIED",
  "place_status": "BUSY",
  "version": 5
}
```

100000lik boshqa fixture misoli. Mavjud Sale/Payment/1C queue qayta ishlatiladi. pos_station_id — POS, kitchen station emas. company/branch kelishilgan active shift tekshiriladi. customer_id/debt_due_date faqat DEBT bo‘lsa required, qarz mijozida telefon shart; limit yo‘q. cash_received/change_amount naqd bo‘lmasa 0; net CASH = received−change. Payments net jami exact total. PAID qarz ham ledgerga yozilib moliyaviy hisob yakunlanganini anglatadi. Tayyorlik, queue, seating o‘zgarmaydi. PAID hali tayyorlanayotgan ticket ishlashda davom etadi; qayta taom qo‘shish rad.

### E47. Joyni mijoz ketgach bo‘shatish

**`POST /api/v1/kitchen/v2/seatings/{seating_id}/release`**  
Ruxsat: WAITER(assigned)/CASHIER/OWNER/MANAGER.

Request body:
```json
{
  "expected_version": 1,
  "customer_departed": true
}
```

Response **200**:
```json
{
  "seating_id": 91,
  "occupancy_status": "RELEASED",
  "released_at": "2026-10-29T20:10:00+05:00",
  "place_id": 7,
  "place_status": "FREE",
  "version": 2
}
```

Financial PAID yoki qonuniy CANCELLED, customer_departed true va tugallanmagan xizmat ticketi yo‘q. Blocker bo‘lsa 409 RELEASE_BLOCKED. Keyingi active bron bo‘lsa status RESERVED, FREE emas. Offline/logout/shift close/estimated end avtomatik release qilmaydi.

### E48. Prebill chop so‘rovi

**`POST /api/v1/kitchen/v2/orders/{order_id}/prebill`**  
Ruxsat: WAITER(assigned)/CASHIER/OWNER/MANAGER.

Request body:
```json
{
  "expected_version": 4
}
```

Response **202**:
```json
{
  "print_job_id": 801,
  "order_id": 41,
  "document_type": "PREBILL",
  "status": "PENDING",
  "financial_status": "UNPAID",
  "occupancy_status": "OCCUPIED"
}
```

Printer mapping serverdan; requester ixtiyoriy boshqa filial printerini tanlamaydi. Receipt snapshot immutable. Hisob/to‘lov/stol holatini o‘zgartirmaydi.

### E49. Buyurtmalar ro‘yxati

**`GET /api/v1/kitchen/v2/orders`**  
Ruxsat: WAITER(assigned)/CASHIER/OWNER/MANAGER.

Request body: **yo‘q**. Query namunasi:
```json
{
  "branch_id": 14,
  "financial_status": "UNPAID",
  "limit": 50
}
```

Response **200**:
```json
{
  "items": [
    {
      "id": 41,
      "external_id": "KO-demo-001",
      "workflow_version": 2,
      "branch_id": 14,
      "place_id": 7,
      "seating_id": 91,
      "waiter_id": 8,
      "customer_id": null,
      "financial_status": "UNPAID",
      "kitchen_status": "PENDING",
      "occupancy_status": "OCCUPIED",
      "status": "OPEN",
      "total_amount": "225000.00",
      "version": 1,
      "items": [
        {
          "id": 101,
          "product_id": 1,
          "quantity": "5.000",
          "unit_price": "45000.00",
          "discount_amount": "0.00",
          "amount": "225000.00",
          "course": 1,
          "station_id": 5,
          "note": "Piyozsiz"
        }
      ]
    }
  ],
  "next_cursor": null
}
```

Filtrlar financial_status, kitchen_status, occupancy_status, place_id, date_from/date_to. Bu yangi V2 envelope; legacy GET /kitchen/orders javobi o‘zgarmaydi.

### E50. Ticket tafsiloti va reconcile

**`GET /api/v1/kitchen/v2/tickets/{ticket_id}`**  
Ruxsat: COOK(assigned)/OWNER/MANAGER(read)/WAITER(assigned order).

Request body: **yo‘q**. Query namunasi:
```json
{}
```

Response **200**:
```json
{
  "id": 501,
  "order_id": 41,
  "branch_id": 14,
  "station_id": 5,
  "course": 1,
  "claimed_by": null,
  "version": 1,
  "items": [
    {
      "id": 101,
      "product_id": 1,
      "name": "Shashlik",
      "quantity": "5.000",
      "waiting_quantity": "5.000",
      "preparing_quantity": "0.000",
      "ready_quantity": "0.000",
      "handed_quantity": "0.000",
      "cancelled_quantity": "0.000",
      "note": "Piyozsiz"
    }
  ]
}
```

Joriy version, claimed_by va barcha quantity buckets. Qayta ulanishda tiklash; to‘langan hali tugamagan ticket ham ko‘rinadi.

## 7. GPS va xodim davomati

### E51. Filial GPS qoidasi

**`GET /api/v1/kitchen/v2/attendance/policy`**  
Ruxsat: Barcha xodimlar.

Request body: **yo‘q**. Query namunasi:
```json
{
  "branch_id": 14
}
```

Response **200**:
```json
{
  "branch_id": 14,
  "geofence": {
    "latitude": 41.285,
    "longitude": 69.204,
    "radius_m": 150
  },
  "max_accuracy_m": 50,
  "max_fix_age_seconds": 60,
  "max_future_skew_seconds": 5,
  "require_gps_at_end": true,
  "version": 1
}
```

Raqamlar texnik misol, venue kalibrlash kerak. Boshqa filial policy’si xodimga ochilmaydi.

### E52. GPS hududini belgilash

**`PUT /api/v1/kitchen/v2/platform/branches/{branch_id}/attendance-policy`**  
Ruxsat: Faqat PLATFORM WEB auth.

Request body:
```json
{
  "expected_version": 1,
  "geofence": {
    "latitude": 41.285,
    "longitude": 69.204,
    "radius_m": 150
  },
  "max_accuracy_m": 50,
  "max_fix_age_seconds": 60,
  "max_future_skew_seconds": 5,
  "require_gps_at_end": true
}
```

Response **200**:
```json
{
  "branch_id": 14,
  "version": 2
}
```

K prefiksi ostida alohida platform auth dependency; company token rad. Latitude −90..90 longitude −180..180, radius/aniqlik/TTL musbat. Yangi platform login emas.

### E53. Bir martalik GPS challenge

**`POST /api/v1/kitchen/v2/attendance/challenges`**  
Ruxsat: Barcha xodimlar.

Request body:
```json
{
  "action": "START",
  "branch_id": 14,
  "device_id": "device-demo-1"
}
```

Response **201**:
```json
{
  "challenge_id": "challenge-1",
  "action": "START",
  "server_time": "2026-10-29T09:00:00+05:00",
  "expires_at": "2026-10-29T09:01:00+05:00"
}
```

action START|END. TTL misol60s. User+branch+device+actionga bog‘langan. GPS spoof to‘liq aniqlanadi degan kafolat yo‘q.

### E54. Ish boshlash

**`POST /api/v1/kitchen/v2/attendance/start`**  
Ruxsat: Barcha xodimlar.

Request body:
```json
{
  "challenge_id": "challenge-1",
  "device_id": "device-demo-1",
  "location": {
    "latitude": 41.285,
    "longitude": 69.204,
    "accuracy_m": 18,
    "captured_at": "2026-10-29T09:00:00+05:00",
    "is_mocked": false
  }
}
```

Response **201**:
```json
{
  "session_id": 301,
  "user_id": 8,
  "branch_id": 14,
  "status": "OPEN",
  "started_at": "2026-10-29T09:00:01+05:00",
  "gps_verified": true,
  "version": 1
}
```

Server geofence/accuracy/freshness/future time/mock flag tekshiradi. 409 GPS_UNKNOWN|GPS_OUTSIDE|GPS_LOW_ACCURACY|GPS_STALE|GPS_MOCKED|CHALLENGE_EXPIRED. Bitta OPEN attendance, parallel dublikat 409 ATTENDANCE_ALREADY_OPEN. Vaqt serverdan; replay consumed challenge sabab qayta rad emas.

### E55. Ish yakunlash

**`POST /api/v1/kitchen/v2/attendance/end`**  
Ruxsat: Sessiya egasi.

Request body:
```json
{
  "session_id": 301,
  "expected_version": 1,
  "challenge_id": "challenge-end-1",
  "device_id": "device-demo-1",
  "location": {
    "latitude": 41.285,
    "longitude": 69.204,
    "accuracy_m": 18,
    "captured_at": "2026-10-29T18:00:00+05:00",
    "is_mocked": false
  }
}
```

Response **200**:
```json
{
  "session_id": 301,
  "status": "CLOSED",
  "started_at": "2026-10-29T09:00:01+05:00",
  "ended_at": "2026-10-29T18:00:01+05:00",
  "worked_seconds": 32400,
  "version": 2
}
```

END challenge oldindan. GPSsiz desktop avtomatik bypass emas; GPSli qurilmadan yoki audited correction. Cashier shift alohida, attendance start uchun cashier shift shart emas.

### E56. O‘z davomati

**`GET /api/v1/kitchen/v2/attendance/me`**  
Ruxsat: Barcha xodimlar.

Request body: **yo‘q**. Query namunasi:
```json
{
  "date_from": "2026-10-01",
  "date_to": "2026-10-29"
}
```

Response **200**:
```json
{
  "current_session": {
    "id": 301,
    "status": "OPEN",
    "started_at": "2026-10-29T09:00:01+05:00",
    "version": 1
  },
  "items": [],
  "next_cursor": null
}
```

Ochiq qolgan sessiya avtomatik yopilmaydi.

### E57. Davomat hisoboti

**`GET /api/v1/kitchen/v2/attendance/sessions`**  
Ruxsat: OWNER/MANAGER.

Request body: **yo‘q**. Query namunasi:
```json
{
  "branch_id": 14,
  "date_from": "2026-10-01",
  "date_to": "2026-10-29",
  "user_id": 8
}
```

Response **200**:
```json
{
  "items": [
    {
      "id": 301,
      "user_id": 8,
      "branch_id": 14,
      "started_at": "2026-10-29T09:00:01+05:00",
      "ended_at": null,
      "status": "OPEN",
      "worked_seconds": null,
      "requires_review": true,
      "version": 1
    }
  ],
  "next_cursor": null
}
```

Salary yo‘q; OPEN duration yakuniy ishlangan vaqt emas. Summa/day cut filial timezone.

### E58. Sababli davomat tuzatishi

**`POST /api/v1/kitchen/v2/attendance/sessions/{session_id}/corrections`**  
Ruxsat: OWNER/MANAGER.

Request body:
```json
{
  "expected_version": 1,
  "started_at": "2026-10-29T09:00:01+05:00",
  "ended_at": "2026-10-29T18:00:01+05:00",
  "reason": "Xodim chiqishni unutgan"
}
```

Response **201**:
```json
{
  "correction_id": 401,
  "session_id": 301,
  "status": "CORRECTED",
  "effective_started_at": "2026-10-29T09:00:01+05:00",
  "effective_ended_at": "2026-10-29T18:00:01+05:00",
  "worked_seconds": 32400,
  "version": 2
}
```

Asl timestamp/GPS saqlanadi. End>=start, sessiya overlap rad. Kim/nima sabab audit.

## 8. Windows print agent va oshxona printerlari

### E59. Print agent ulash kodi

**`POST /api/v1/kitchen/v2/print/pairing-codes`**  
Ruxsat: CASHIER/OWNER/MANAGER.

Request body:
```json
{
  "branch_id": 14,
  "device_name": "Asosiy kassa Windows"
}
```

Response **201**:
```json
{
  "pairing_id": "pair-1",
  "pairing_code": "12345678",
  "expires_at": "2026-10-29T12:05:00+05:00"
}
```

Kod namuna, bir martalik qisqa TTL, rate-limit; branch va requesterga bog‘lanadi. Financial grant bermaydi.

### E60. Agent pairing

**`POST /api/v1/kitchen/v2/print/agents/pair`**  
Ruxsat: Pairing code capability.

Request body:
```json
{
  "pairing_code": "12345678",
  "device_id": "windows-device-1"
}
```

Response **201**:
```json
{
  "agent_id": 11,
  "branch_id": 14,
  "agent_token": "REDACTED-EXAMPLE",
  "expires_at": "2026-10-29T20:00:00+05:00"
}
```

Bir martalik pairing code evaziga kriptografik kuchli, branch+agent-scoped credential beriladi; faqat print endpointlari. Device_idning o‘zi autentifikatsiya emas. Token OS secure storage’da, loglarda emas. TLS required; TTL texnik misol. Pairing kodining ishlatilishi va token berilishi atomar.

### E61. Agent token rotatsiyasi

**`POST /api/v1/kitchen/v2/print/agents/{agent_id}/renew`**  
Ruxsat: AGENT.

Request body:
```json
{
  "device_id": "windows-device-1"
}
```

Response **200**:
```json
{
  "agent_id": 11,
  "agent_token": "REDACTED-ROTATED",
  "expires_at": "2026-10-30T04:00:00+05:00"
}
```

Amaldagi credential tekshiriladi; revoked/expired agent re-pair. Rotation replay encrypted response muddati doirasida ayni tokenni qaytaradi; loglarda token yo‘q.

### E62. Agentni uzish

**`POST /api/v1/kitchen/v2/print/agents/{agent_id}/revoke`**  
Ruxsat: CASHIER/OWNER/MANAGER.

Request body:
```json
{
  "reason": "Kassa kompyuteri almashtirildi"
}
```

Response **200**:
```json
{
  "agent_id": 11,
  "status": "REVOKED"
}
```

Faol SENDING natijasi UNKNOWN, avtomatik reprint yo‘q.

### E63. Agent heartbeat

**`POST /api/v1/kitchen/v2/print/agents/{agent_id}/heartbeat`**  
Ruxsat: AGENT.

Request body:
```json
{
  "device_id": "windows-device-1",
  "printers": [
    {
      "printer_id": 21,
      "status": "ONLINE",
      "message": null
    }
  ]
}
```

Response **200**:
```json
{
  "agent_id": 11,
  "server_time": "2026-10-29T12:00:00+05:00",
  "next_poll_after_ms": 2000
}
```

ONLINE fizik chop kafolati emas. Har heartbeat yangi operation/key.

### E64. Printerlar

**`GET /api/v1/kitchen/v2/print/printers`**  
Ruxsat: CASHIER/OWNER/MANAGER.

Request body: **yo‘q**. Query namunasi:
```json
{
  "branch_id": 14
}
```

Response **200**:
```json
{
  "items": [
    {
      "id": 21,
      "branch_id": 14,
      "agent_id": 11,
      "name": "Grill printer",
      "connection_kind": "NETWORK",
      "address": "192.168.1.50",
      "port": 9100,
      "paper_width_mm": 80,
      "is_active": true,
      "version": 1
    }
  ],
  "next_cursor": null
}
```

Umumiy auth/scope, schema va mutation qoidalari amal qiladi.

### E65. Printer yaratish

**`POST /api/v1/kitchen/v2/print/printers`**  
Ruxsat: CASHIER/OWNER/MANAGER.

Request body:
```json
{
  "agent_id": 11,
  "name": "Grill printer",
  "connection_kind": "NETWORK",
  "address": "192.168.1.50",
  "port": 9100,
  "paper_width_mm": 80
}
```

Response **201**:
```json
{
  "id": 21,
  "branch_id": 14,
  "agent_id": 11,
  "name": "Grill printer",
  "connection_kind": "NETWORK",
  "address": "192.168.1.50",
  "port": 9100,
  "paper_width_mm": 80,
  "is_active": true,
  "version": 1
}
```

NETWORK address/port; WINDOWS_QUEUE bo‘lsa queue_name required, address/port yo‘q. Agent scope tekshiriladi. LAN discovery Windowsda, backend masofaviy LANni skan qilmaydi.

### E66. Printer tahriri

**`PATCH /api/v1/kitchen/v2/print/printers/{printer_id}`**  
Ruxsat: CASHIER/OWNER/MANAGER.

Request body:
```json
{
  "expected_version": 1,
  "is_active": false
}
```

Response **200**:
```json
{
  "id": 21,
  "branch_id": 14,
  "agent_id": 11,
  "name": "Grill printer",
  "connection_kind": "NETWORK",
  "address": "192.168.1.50",
  "port": 9100,
  "paper_width_mm": 80,
  "is_active": false,
  "version": 2
}
```

Create konfiguratsiya maydonlari optional patch, kamida biri. Pending jobs o‘chmaydi, BLOCKED bo‘ladi.

### E67. Bo‘lim chop yo‘nalishi

**`PUT /api/v1/kitchen/v2/stations/{station_id}/print-routing`**  
Ruxsat: CASHIER/OWNER/MANAGER.

Request body:
```json
{
  "expected_version": 0,
  "enabled": true,
  "printer_id": 21,
  "copies": 1
}
```

Response **200**:
```json
{
  "station_id": 5,
  "branch_id": 14,
  "enabled": true,
  "printer_id": 21,
  "copies": 1,
  "version": 1
}
```

enabled=false, printer_id:null → faqat telefon, yangi jobs yaratilmaydi. copies 1..3 texnik limit. UNKNOWN ish qayta yuborilmaydi. Birinchi version0.

### E68. Bo‘lim chop sozlamasini o‘qish

**`GET /api/v1/kitchen/v2/stations/{station_id}/print-routing`**  
Ruxsat: CASHIER/OWNER/MANAGER.

Request body: **yo‘q**. Query namunasi:
```json
{}
```

Response **200**:
```json
{
  "station_id": 5,
  "branch_id": 14,
  "enabled": false,
  "printer_id": null,
  "copies": 1,
  "version": 0
}
```

Umumiy auth/scope, schema va mutation qoidalari amal qiladi.

### E69. Print navbati

**`GET /api/v1/kitchen/v2/print/jobs`**  
Ruxsat: CASHIER/OWNER/MANAGER; WAITER o‘z so‘rovlari.

Request body: **yo‘q**. Query namunasi:
```json
{
  "branch_id": 14,
  "status": "PENDING",
  "order_id": 41
}
```

Response **200**:
```json
{
  "items": [
    {
      "id": 801,
      "branch_id": 14,
      "printer_id": 21,
      "document_type": "KITCHEN_TICKET",
      "source_id": 501,
      "document_version": 1,
      "status": "PENDING",
      "attempt": 0,
      "created_at": "2026-10-29T12:00:00+05:00",
      "copy_of": null,
      "version": 1
    }
  ],
  "next_cursor": null
}
```

State PENDING|LEASED|SENDING|SENT|FAILED|UNKNOWN|BLOCKED. COOK moliyaviy cheklarni ko‘rmaydi.

### E70. Print job holati

**`GET /api/v1/kitchen/v2/print/jobs/{job_id}`**  
Ruxsat: Job visibility scope.

Request body: **yo‘q**. Query namunasi:
```json
{}
```

Response **200**:
```json
{
  "id": 801,
  "branch_id": 14,
  "printer_id": 21,
  "document_type": "KITCHEN_TICKET",
  "source_id": 501,
  "document_version": 1,
  "status": "PENDING",
  "attempt": 0,
  "created_at": "2026-10-29T12:00:00+05:00",
  "copy_of": null,
  "version": 1
}
```

Umumiy auth/scope, schema va mutation qoidalari amal qiladi.

### E71. Agent atomar job claim

**`POST /api/v1/kitchen/v2/print/agents/{agent_id}/claims`**  
Ruxsat: AGENT.

Request body:
```json
{
  "printer_id": 21,
  "max_jobs": 1
}
```

Response **200**:
```json
{
  "jobs": [
    {
      "id": 801,
      "branch_id": 14,
      "printer_id": 21,
      "document_type": "KITCHEN_TICKET",
      "source_id": 501,
      "document_version": 1,
      "status": "LEASED",
      "attempt": 1,
      "created_at": "2026-10-29T12:00:00+05:00",
      "copy_of": null,
      "version": 2,
      "lease_token": "LEASE-DEMO-1",
      "lease_expires_at": "2026-10-29T12:00:30+05:00",
      "document_url": "/api/v1/kitchen/v2/print/jobs/801/document",
      "document_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    }
  ]
}
```

FIFO per printer; bitta winner, max_jobs1..10. Empty jobs:[] normal. Lease30s misol. LEASED hali begin bo‘lmagan expired job qayta queue; SENDING/UNKNOWN avtomatik qayta queue emas.

### E72. Immutable chop payload

**`GET /api/v1/kitchen/v2/print/jobs/{job_id}/document`**  
Ruxsat: Claim egasi AGENT.

Request body: **yo‘q**. Query namunasi:
```json
{}
```

Response **200**:
```json
{
  "schema_version": 1,
  "document_type": "KITCHEN_TICKET",
  "paper_width_mm": 80,
  "order_id": 41,
  "course": 1,
  "station_name": "Grill",
  "place_name": "So‘ri 3",
  "waiter_name": "Javohir",
  "copy": false,
  "lines": [
    {
      "product_name": "Shashlik",
      "quantity": "5.000",
      "note": "Piyozsiz"
    }
  ]
}
```

Header X-Print-Lease required. Immutable JSON→Windows ESC/POS/raster. Ticketda narx yo‘q. PREBILL/SALE_RECEIPTda line quantity/unit_price/amount/returned_quantity/strike_through va totals: subtotal,discount,service,total,paid,debt Decimal strings. SHA server canonical bytes’dan.

### E73. Lease uzaytirish

**`POST /api/v1/kitchen/v2/print/jobs/{job_id}/lease-renew`**  
Ruxsat: Claim egasi AGENT.

Request body:
```json
{
  "lease_token": "LEASE-DEMO-1"
}
```

Response **200**:
```json
{
  "job_id": 801,
  "lease_expires_at": "2026-10-29T12:01:00+05:00"
}
```

Fencing token, eskirgan claim409 LEASE_LOST. Renewal printni qayta boshlamaydi.

### E74. Yuborishni boshlash

**`POST /api/v1/kitchen/v2/print/jobs/{job_id}/begin`**  
Ruxsat: Claim egasi AGENT.

Request body:
```json
{
  "lease_token": "LEASE-DEMO-1",
  "document_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
}
```

Response **200**:
```json
{
  "job_id": 801,
  "status": "SENDING",
  "attempt": 1,
  "version": 3
}
```

Birinchi byte/spooldan OLDIN server ACK. Begin timeout’da reconcile bo‘lmaguncha yubormang. Local durable spool job+attempt dedup; server statusning o‘zi exactly-once fizik chop kafolati emas.

### E75. Agent chop natijasi

**`POST /api/v1/kitchen/v2/print/jobs/{job_id}/result`**  
Ruxsat: Claim egasi AGENT.

Request body:
```json
{
  "lease_token": "LEASE-DEMO-1",
  "outcome": "SENT",
  "bytes_sent": 1248,
  "transport_receipt": "spool-55",
  "error_code": null
}
```

Response **200**:
```json
{
  "job_id": 801,
  "status": "SENT",
  "attempt": 1,
  "physically_verified": false,
  "version": 4
}
```

outcome SENT|FAILED|UNKNOWN. SENT=spool/transport qabul qildi. FAILED faqat aniq jo‘natilmagan, bytes_sent=0; qisman/timeout/crash UNKNOWN. ACK replay no-op; kech ACK faqat o‘sha attempt/fence bilan audited reconcile.

### E76. Noaniq chopni tekshirgach qaror

**`POST /api/v1/kitchen/v2/print/jobs/{job_id}/resolve`**  
Ruxsat: CASHIER/OWNER/MANAGER.

Request body:
```json
{
  "expected_version": 4,
  "resolution": "CONFIRM_PRINTED",
  "reason": "Grill xodimi chek chiqqanini tasdiqladi"
}
```

Response **200**:
```json
{
  "job_id": 801,
  "status": "SENT",
  "physically_verified": true,
  "version": 5
}
```

resolution CONFIRM_PRINTED|AUTHORIZE_RETRY. Retry faqat tekshirilgan NOT_PRINTED va oldingi attempt to‘xtatilgan/fenced bo‘lsa PENDING. Hali noaniq bo‘lsa originalni qayta yuborish emas, /copies bilan COPY.

### E77. Sababli COPY

**`POST /api/v1/kitchen/v2/print/jobs/{job_id}/copies`**  
Ruxsat: CASHIER/OWNER/MANAGER.

Request body:
```json
{
  "reason": "Chek yo‘qolgan"
}
```

Response **201**:
```json
{
  "id": 802,
  "branch_id": 14,
  "printer_id": 21,
  "document_type": "KITCHEN_TICKET",
  "source_id": 501,
  "document_version": 1,
  "status": "PENDING",
  "attempt": 0,
  "created_at": "2026-10-29T12:00:00+05:00",
  "copy_of": 801,
  "version": 1
}
```

Original snapshot, katta COPY yozuvi va sabab/actor/time. Yangi job; original holat buzilmaydi.

## 9. Taom rasmlari va storage

### E78. Rasm upload sessiyasi

**`POST /api/v1/kitchen/v2/images/uploads`**  
Ruxsat: STOREKEEPER/OWNER/MANAGER.

Request body:
```json
{
  "branch_id": 14,
  "file_name": "shashlik.jpg",
  "content_type": "image/jpeg",
  "size_bytes": 182400,
  "sha256": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
}
```

Response **201**:
```json
{
  "upload_id": "upload-401",
  "image_id": 401,
  "status": "PENDING",
  "method": "PUT",
  "upload_url": "https://storage.example.invalid/signed-upload/401",
  "required_headers": {
    "Content-Type": "image/jpeg"
  },
  "expires_at": "2026-10-29T12:10:00+05:00",
  "max_size_bytes": 10485760
}
```

10MiB texnik limit taklifi; JPEG/PNG/WebP. Tenant+branch scoping, oldindan extension emas magic bytes keyin tekshiriladi. Fayl nomi object key bo‘lmaydi, private random key. Storage yo‘q503 STORAGE_UNAVAILABLE. URL faqat shu object va qisqa TTL; MinIO admin credential yo‘q.

### E79. Binary faylni yuborish

**`PUT <upload_url>`**  
Ruxsat: Signed storage capability.

Request body:
Binary JPEG/PNG/WebP bytes — JSON emas

Response **200**:
Body yo‘q.

Presigned URL aynan ishlatiladi; bu K route emas. Company Bearer uchinchi storage hostiga yuborilmaydi. Content-Type/size/signature mos. Response200 bo‘sh, storagega qarab204 ham adapterda kelishiladi. Shu binary qayta PUT o‘sha pending object, READY immutable object ustiga yozilmaydi.

### E80. Uploadni yakunlash/tekshirish

**`POST /api/v1/kitchen/v2/images/uploads/{upload_id}/complete`**  
Ruxsat: Upload egasi yoki scope’da catalog yozuv huquqi.

Request body:
```json
{
  "sha256": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
  "size_bytes": 182400
}
```

Response **202**:
```json
{
  "image_id": 401,
  "status": "PROCESSING",
  "version": 1
}
```

Server mavjud object, size/checksum va decode tekshiradi; MIME soxtaligi/ruxsatsiz format415 IMAGE_TYPE_INVALID, hajm413 IMAGE_TOO_LARGE, checksum409 IMAGE_CHECKSUM_MISMATCH. EXIF/location strip, orient, thumbnail256/512. SVG/HTML rad, decompression pixel limit texnik. Worker yakunida READY yoki FAILED. Complete retry yangi image yaratmaydi.

### E81. Rasm holati va ko‘rish URLlari

**`GET /api/v1/kitchen/v2/images/{image_id}`**  
Ruxsat: Shu filial katalogini o‘qish huquqi.

Request body: **yo‘q**. Query namunasi:
```json
{}
```

Response **200**:
```json
{
  "id": 401,
  "branch_id": 14,
  "status": "READY",
  "content_type": "image/jpeg",
  "size_bytes": 182400,
  "width": 1200,
  "height": 800,
  "version": 2,
  "original_url": "https://storage.example.invalid/signed-read/401",
  "thumbnail_url": "https://storage.example.invalid/signed-read/401-512",
  "expires_at": "2026-10-29T12:15:00+05:00",
  "error_code": null
}
```

PENDING/PROCESSINGda URLlar null; FAILEDda error_code. READ URL expiry bo‘lsa shu API’dan yangilanadi. Token URL log/analyticsga kirmasin. QR public publication alohida explicit whitelist; private rasmni avtomatik public qilmang.

### E82. Taomga rasm biriktirish

**`PUT /api/v1/kitchen/v2/products/{product_id}/image`**  
Ruxsat: STOREKEEPER/OWNER/MANAGER.

Request body:
```json
{
  "branch_id": 14,
  "expected_version": 1,
  "image_id": 401
}
```

Response **200**:
```json
{
  "product_id": 1,
  "branch_id": 14,
  "image_id": 401,
  "version": 2
}
```

Branch offer/catalog projection image version’i; shared global productni boshqa filial nomidan o‘zgartirmaslik. READY va ayni tenant/branch rasm required. Oldingi image association atomar almashadi; eski binary referenced bo‘lsa o‘chirilmaydi.

### E83. Taom rasmi

**`GET /api/v1/kitchen/v2/products/{product_id}/image`**  
Ruxsat: Filial katalogini o‘qish huquqi.

Request body: **yo‘q**. Query namunasi:
```json
{
  "branch_id": 14
}
```

Response **200**:
```json
{
  "product_id": 1,
  "branch_id": 14,
  "image_id": 401,
  "version": 2,
  "thumbnail_url": "https://storage.example.invalid/signed-read/401-512",
  "expires_at": "2026-10-29T12:15:00+05:00"
}
```

Rasmsiz image_id/thumbnail_url/expires_at null, version0. Menyu/list V2 projection ham image_id+thumbnail metadata bilan kengaytiriladi.

### E84. Taomdan rasmni ajratish

**`DELETE /api/v1/kitchen/v2/products/{product_id}/image`**  
Ruxsat: STOREKEEPER/OWNER/MANAGER.

Request body:
```json
{
  "branch_id": 14,
  "expected_version": 2
}
```

Response **200**:
```json
{
  "product_id": 1,
  "branch_id": 14,
  "image_id": null,
  "version": 3
}
```

DELETE uchun bu body, GET emas. Ajratish binaryni darhol o‘chirmaydi.

### E85. Ishlatilmayotgan rasmni o‘chirish

**`DELETE /api/v1/kitchen/v2/images/{image_id}`**  
Ruxsat: STOREKEEPER/OWNER/MANAGER.

Request body:
```json
{
  "expected_version": 2
}
```

Response **204**:
Body yo‘q.

204 bo‘sh javob. Bog‘langan bo‘lsa409 IMAGE_IN_USE. Soft delete/tombstone va grace-period object cleanup; pending upload expiry ham cleanup. Retry shu key bilan204.

## 10. Birgalikdagi majburiy biznes/texnik invariantlar

### 10.1 To‘lov, oshxona va bandlik uch xil holat
- Financial: UNPAID | PAID | CANCELLED. Qaytarilgan summa/refund tarixi alohida; PAID qaytadan UNPAID bo‘lib, ikkinchi settlementga ruxsat bermaydi.
- Kitchen: PENDING | IN_PROGRESS | READY | COMPLETED | CANCELLED — qator bucketlaridan hisoblanadi.
- Occupancy: OCCUPIED | RELEASED | NOT_APPLICABLE. Stolsizda NOT_APPLICABLE.
- Order umumiy OPEN/CLOSED/CANCELLED: CLOSED faqat financial yopiq, kitchen terminal va seating release bo‘lsa. Stolsizda kitchen+financial yetadi.
- `settle` na status READY/SERVED, na seating release bajaradi. Kitchen queue moliyaviy status bilan yashirilmaydi.
- Mijoz ketmagan bo‘lsa, to‘langan joy ham BUSY. Kelajakdagi bron o‘tirgan mijozni chiqarishga sabab emas.
- To‘lovdan keyin yangi taom qo‘shilmaydi. Qo‘shimcha savdo alohida kelishiladigan oqim; yashirin qayta ochish yo‘q.
- Buyurtma taomining WAITING/PREPARING/READY qismlari bekor qilinishi mumkin; PAID bo‘lsa moliyaviy revers /returns orqali birga.
- Stol ko‘chirish eski endpoint bilan v2 uchun ochiq qolmasin; zarur bo‘lsa yangi versiyadagi move ham source+target seating lock bilan yoziladi. Bu hujjat yangi move UXini talab qilmaydi.
- Prebill va print hech qachon settlement emas.

### 10.2 Qisman tayyorlik arifmetikasi
Har qator uchun, uch kasr aniqlikda:
```text
ordered = waiting + preparing + ready + handed + cancelled
barcha bucketlar >= 0
start:    waiting -= q; preparing += q
ready:    preparing -= q; ready += q
handover: ready -= q; handed += q
cancel:   tanlangan bucket -= q; cancelled += q
handed return: handed tarixi o‘zgarmaydi; returned_quantity += q <= handed
```
Claim owner + branch + station tekshiruvi har start/ready mutationda. MANAGER prepare/ready qilmaydi.
Transitionni xom arbitrary status PATCH bilan chetlab o‘tish taqiqlanadi; SERVED→NEW qaytish yo‘q.
Muayyan partial cancellation qaysi bucketdan ekanligi requestda explicit; server taxminiy FIFO qilib tayyor ovqatni stokda ko‘paytirmaydi.

### 10.3 Kunlik balance va retail/1C bilan chegara
FINITE mahsulot uchun:
```text
available = received + adjustment + restocked
            - reserved - consumed - wasted - written_off

send: reserve += q; available -= q
handover: reserve -= q; consumed += q; available o‘zgarmaydi
unprepared cancel: reserve -= q; available += q
prepared discard: reserve -= q; wasted += q; available o‘zgarmaydi
handed eligible restock: restocked += q; available += q
day close: written_off += available; available = 0
```
Receipt/adjustment va har event unique operation/item-source bilan. Balance locklar branch+day+product bo‘yicha barqaror tartibda.
Bir xil oxirgi porsiyani ikki ofitsiant parallel olsa, bittasi muvaffaqiyat, bittasi409; ikkala buyurtma qisman yozilmaydi.
ON_DEMAND miqdor tarixini saqlaydi, ammo available=null va FINITE reserve limitiga kirmaydi.
Cook kunlik miqdor qo‘shishi katalogda taom yoki narx yaratish emas.
Taom xomashyosi/retsept 1C’da bo‘lishi mumkin; bu hujjat yangi ishlab chiqarish/retsept backendini talab qilmaydi.

**Ikki marta stok ayirmang:** kitchen-day porsiya ledgeri va retail warehouse/1C ledgerining vazifasi explicit ajratiladi.
Taklif: kunlik porsiya send/handover bilan yuradi; mavjud sale yaratish physical retail/1C sotuv yozuvini **bir marta** yaratadi. Kitchen porsiya consumption uchun eski warehouse’ni yana ayirish chaqirilmaydi.
Agar ayni physical stock ledger handoverda ham yuritilsa, settlementda ikkinchi deduction qat’iy bostirilishi shart; buni client body flagi emas serverdagi v2 workflow policy boshqaradi.
Paid-unfinished buyurtmada sale ilgari yaratilgan bo‘lishi mumkin: keyingi handover sale/1C yozuvini takrorlamaydi.
Qaytarish ham bir xil qoida: retail return va daily restock alohida ledger projection, bitta physical inventoryga ikki RESTOCK yozilmaydi.

Yopilgan kun immutable. Qo‘lda yangi kun ochiladi, default0. Carry-forward defaultOFF; flag UIga qo‘shilmaydi. Kelajakdagi yoqiladigan strategiya testlanadigan code path, kommentga olingan dead code emas.
Yangi send joriy OPEN dayga, oldin sent item o‘z day snapshotiga tegishli; unfinished eski kun yopilmaydi.

### 10.4 Parallel seating / idempotency
- DB unique invariant: bitta `place_id`ga bitta RELEASE qilinmagan seating. Faqat `order.status=OPEN`ga unique yetmaydi: PAID joy ham band.
- Active seatingni yaratish va move targetni olish row lock + DB constraint bilan; faqat SELECT tekshirish emas.
- Table/hall deactivate va seating/create ham bir xil lock tartibiga rioya qiladi.
- Order external_id tenantda unikal bo‘lsa ham lookupdan keyin branch/order permission tekshiriladi; boshqa scope record response’da qaytmaydi.
- Ayni external_id boshqa normalized payload bilan kelishi409; “bir xil key boshqa stolga bo‘lsa ham eski buyurtmani qaytarish” qabul qilinmaydi.
- `client_line_id` order ichida unique; course transaction ichida oshadi. Send retry oldingi course/item/ticketlarni qaytaradi.
- Existing aggregate `expected_version` ishlatadi; yangi resurslar va lease/challenge bilan himoyalangan agent/davomat amallari namunasidagi maxsus guarddan foydalanadi.
- Price/discount clientdan erkin kelmaydi; server branch offer snapshot va narx tahriri/chegirma permissionini tekshiradi. Eski price PATCH yo‘li v2ni bypass qilmasin.

### 10.5 Filial, role va eventlar
V2 order/hall/place/day/ticket/attendance/printer/image association branch_id’si NOT NULL yoki qat’iy validation bilan majburiy.
Xodim o‘z branch_id’sini body/query bilan almashtira olmaydi. OWNER companydagi faol filialni explicit beradi.
Legacy null yozuvlar assignment qilinmaguncha V2ga chiqarilmaydi; huquqni “null=all” qilib kengaytirish yo‘q.
COOK station scope, WAITER assigned order scope filial tekshiruviga qo‘shimcha. Boshqa branch IDsi body ichidagi nested product/image/agent/customer reference orqali ham bypass qilinmaydi.

Realtime tenant bo‘yicha tarqatishning o‘zi yetmaydi: subscriber branch/station/permission bo‘yicha serverda filtrlanadi.
Token/session revoke va user/company/branch block WebSocket/poll/file/print jobda ham kuchga kiradi.
Outbox transactiondan keyin tarqaladi. Disconnectdan keyin cursor catch-up; cursor history tugagan bo‘lsa `RESYNC_REQUIRED` va GET snapshot.
Hodisa faqat o‘zgarish signali; UIga to‘liq financial/PII payload broadcast qilinmaydi.
```json
{
  "event_id": "evt-1001",
  "cursor": "1793260800000-1",
  "type": "kitchen.item.ready",
  "branch_id": 14,
  "station_id": 5,
  "order_id": 41,
  "ticket_id": 501,
  "version": 4,
  "operation_id": "op-ready-1",
  "occurred_at": "2026-10-29T12:00:00+05:00"
}
```
Turlar: layout.changed, reservation.changed, order.changed, kitchen.item.ready, availability.changed, kitchen.day.closed, attendance.changed, print.job.changed, image.ready.
Repeated event event_id/version bo‘yicha clientda dedup. Tayyor notification waiterga yo‘naltiriladi, umumiy broadcast “hamma ko‘rsin” emas.
Print jobs source ticket+course+document_version+printer bo‘yicha unique; outbox qayta yetkazsa dublikat chek yaratilmaydi.

### 10.6 GPS aniqligi va saqlash
Ish boshlash tugmasi client precheck orqali ko‘rsatilishi mumkin, lekin yakuniy ruxsat serverdan.
Geofence server hisoblaydi: markazgacha masofa <= radius, accuracy <= policy max, fix server vaqtiga nisbatan fresh.
Device clock noto‘g‘ri bo‘lsa xato izohi, jim qabul yo‘q. Challenge joylashuvni kriptografik isbotlamaydi; is_mocked OS signali ham mutlaq kafolat emas.
GPS bo‘lmasa kompyuterda attendance verified deb belgilanmaydi. Corrected session GPS-verified deb ko‘rsatilmaydi.
Davomatdagi GPS faqat shu maqsad va ruxsatli menejer/egaga; doimiy background tracking talab qilinmaydi.
Ofitsiantning har send/handoverida GPS talab qilish siyosati bu hujjatda yangidan belgilanmadi; attendance va transaction geofence alohida kontrakt.

### 10.7 Rasm va printer UI mosligi
Mock/local rasmni upload deb ko‘rsatish yo‘q; haqiqiy adapter READY image linkdan keyin yangilanadi.
Storage not ready ->503, eski rasm saqlanadi. Picker cancel API mutation yaratmaydi.
PNG/JPEG/WebP original+thumbnail source resursi bitta; telefon kichik thumbnail ishlatadi, originalni har list qatorda yuklamaydi.
Signed URL expire bo‘lishi image yo‘qolganini anglatmaydi; metadata qayta olinadi.
Telefon printer driver host qilmaydi. Server orqali job yuboradi, Windows authorized agent LAN/USB/Windows queuega chiqaradi.
Printer OFF bo‘lsa kitchen ticket telefonda bor; print sozlamasi food prep’ni bloklamaydi.

## 11. Backend jamoasi uchun aniq tuzatishlar
| Joriy joy | Tuzatish / qabul mezoni |
|---|---|
| kitchen close barcha itemni SERVED qiladi | V2 settle buni qilmaydi; paid-pending item /queue’da qoladi |
| close stolni FREE qiladi | Active seating explicit release bo‘lmaguncha BUSY |
| quantity uchun bitta status | Bucketlar, partial start/ready/handover/cancel/return; audit va limitlar |
| any-user status PATCH | COOK assigned claim/station; OWNER own identity; manager ordinary prepare taqiqi |
| _ORDER_ROLES narx/discount/close | Permissionlar alohida; waiter settlement/price/discount qilmaydi |
| POST items retry | Idempotency+client_line_id, transaction+outbox; dublikat qator/rezerv yo‘q |
| stol bandligini SELECT bilan tekshirish | DB unique active seating + locked create/move |
| external_id lookup scope’siz | Auth+company+branch+order scope; retry ham 404 izolyatsiya |
| null branch=all | Xodim missing branch403; OWNER explicit company branch; null legacy yozuvlar hidden |
| realtime tenant broadcast | Branch/station/permission filtering + revoke + resync |
| Existing stock and return side effects | Daily vs retail ledger ajratiladi, bir inventoryga ikki marta deduct/restock yo‘q |

Oldingi RETAIL API’larni client talabiga ko‘ra buzish emas: v2 adapter va backend ichki reuse. Xavfsizlikdagi legacy bypasslar tegishli guardlar bilan yopiladi.
Bu ishni sherik backend jamoasi qiladi; hujjat yaratilganda ularning kodi tahrir qilinmagan.

## 12. Acceptance / tekshiruvlar
1. Har rol/company/branch/station kombinatsiyasi: foreign IDs va replay404; missing branch403; OWNER company-only.
2. Ikki parallel open/seat/move: bitta active seating; loser409; orphan order yo‘q.
3. Bron overlap parallel: bitta muvaffaqiyat; estimated end odamni chiqarib yubormaydi.
4. Map: BUSY > current reservation; kelajak bron badge; qavat/hudud/place type + status filtirlari va counts.
5. Bir key turli payload409; bir key ayni payload exact result; boshqa actor/branch response’ni olmaydi.
6. Ikki parallel last-portion send: bitta winner; balance≥0; batch atomar; retry course/reserve/job dublikat emas.
7. 5 porsiya: 2 start→2ready→1handover; qolganlari to‘g‘ri bucketda; over-ready/handover409.
8. Claim race winner bitta, manager reassign keyin oldingi cook mutation rad.
9. Price edit yangi sendga; old sent price snapshot o‘zgarmaydi. WAITER price/discount/settle403.
10. Settle paid-pending: ready/handed o‘zgarmaydi, queue’da qoladi, joy BUSY. Payment replay bitta Sale/ledger/1C outbox.
11. Paid unprepared cancellation: moliyaviy return+tegishli release/waste; ikki marta revers yo‘q.
12. Pre-payment bread/water return va prepared food no-restock; post-payment waiter403; debt-first misollar.
13. Decimal: 0.10+0.20=0.30 exact; .001 money422; quantity step; exact payments sum, change daromad emas.
14. Day close pending/reserved bilan409; hal etilgach write-off bir marta; yangi kun0; carry-forwardOFF.
15. GPS inside/outside/accuracy/stale/future/mock/expired challenge; user+branch replay va parallel open attendance.
16. Missing checkout flagged; correction original timestampni o‘chirmaydi; overlap rad.
17. Print duplicate event/job claim/ACK/lease expiry/agent crash; UNKNOWN avtomatik reprint emas; COPY reason.
18. Agent boshqa filial/printerga403/404; revoke; telefon server orqali.
19. Image type/size/checksum/decode fail; cross-tenant attach404; PROCESSING attach409; in-use delete409; expired read URL refresh.
20. Realtime reconnect+cursor gap+duplicate events+branch isolation; token revoked WS ham yopiladi.
21. Offline mutation yo‘q; cache boshqa account/branchga o‘tmaydi; internet qaytganda snapshot reconcile.
22. Existing RETAIL regression: auth/catalog/sale/returns/sync/1C pipeline eski mijozlar uchun ishlashi saqlanadi.

Testlar serverda haqiqiy PostgreSQL transaction/concurrency bilan, HTTP authorization boundary orqali ham bajariladi; xizmat funksiyasini to‘g‘ri user bilan to‘g‘ridan chaqirish yetarli emas.
Printer/network/GPS/storage real sinovlari alohida; mock PASS real hardware PASS emas.

## 13. Qamrov va hali tasdiqlanmagan texnik nuqtalar
- Request/response va yo‘llar taklif; OpenAPI’ga ko‘chirilib partnerning real staging deployida tekshirilmaguncha Flutter live adapterga VERIFIED emas.
- GPS radius/TTL, image10MiB, print30s lease kabi qiymatlar texnik default taklif; venue/infraga qarab sozlanadi.
- Xizmat haqi/ofitsiant foizi, umumiy hisobot, Telegram, public QR va kassir smena API’larining to‘liq specificationi bu olti modul hujjatiga kirmaydi. Oldingi mahsulot talablari bekor qilinmadi; ularning partner kontrakti alohida moslashtiriladi.
- Station member/taom routing vakolatlari va place modeli yuqoridagi tavsiya sifatida explicit; platform provisioning huquqi mobilga berilmaydi.
- Nasiya limiti ataylab yo‘q; telefon va qaytarish sanasi talab qilinadi.
- Real backend endpoint chaqiruvi, migrate, install, test, build, Git commit/push bu hujjat yaratilishida bajarilmagan.

## 14. Integratsiya uchun beriladigan materiallar
Backend jamoasi yakunlagach: yangi OpenAPI JSON, staging base URL, version/commit, role test akkauntlari xavfsiz kanal orqali, event misollari, idempotency/concurrency test natijalari, image storage va print-agent protokolini beradi.
Flutterda avval identity/context+readonly map/catalog, keyin bron/orders, quantity/kitchen, finance/release, attendance, print/images adapterlari contract tests bilan ulanadi. Bu ketma-ketlik ruxsat etilgan yangi ish boshlanishi emas, kelajak integratsiya yo‘riqnomasi.



# C. Lokal koddan o‘qilgan route inventari

Sana: 2026-10-30. Prefix: /api/v1/kitchen/v2. Faqat dekoratorlar inventari; runtime, biznes mantiqi yoki deploy dalili emas. A bo‘limdagi yangi taklif route’lari bu ro‘yxatda bo‘lmasligi tabiiy. Manba: MXSellBackend/apps/kitchen/v2.

| Method | Relative path | Manba |
|---|---|---|
| GET | `/attendance/policy` | routes_attendance.py:73 |
| PUT | `/platform/branches/{branch_id}/attendance-policy` | routes_attendance.py:83 |
| POST | `/attendance/challenges` | routes_attendance.py:152 |
| POST | `/attendance/start` | routes_attendance.py:198 |
| POST | `/attendance/end` | routes_attendance.py:231 |
| GET | `/attendance/me` | routes_attendance.py:292 |
| GET | `/attendance/sessions` | routes_attendance.py:309 |
| POST | `/attendance/sessions/{session_id}/corrections` | routes_attendance.py:327 |
| GET | `/context` | routes_core.py:25 |
| GET | `/branches` | routes_core.py:44 |
| GET | `/operations/lookup` | routes_core.py:66 |
| GET | `/events` | routes_core.py:98 |
| GET | `/days/current` | routes_days.py:25 |
| POST | `/days` | routes_days.py:37 |
| GET | `/days/{day_id}/availability` | routes_days.py:71 |
| POST | `/days/{day_id}/receipts` | routes_days.py:116 |
| POST | `/days/{day_id}/adjustments` | routes_days.py:131 |
| GET | `/days/{day_id}/movements` | routes_days.py:146 |
| GET | `/days/{day_id}/close-preview` | routes_days.py:170 |
| POST | `/days/{day_id}/close` | routes_days.py:182 |
| POST | `/images/uploads` | routes_images.py:111 |
| PUT | `/images/uploads/{upload_id}/content` | routes_images.py:143 |
| POST | `/images/uploads/{upload_id}/complete` | routes_images.py:175 |
| GET | `/images/{image_id}` | routes_images.py:228 |
| GET | `/images/{image_id}/content` | routes_images.py:240 |
| PUT | `/products/{product_id}/image` | routes_images.py:289 |
| GET | `/products/{product_id}/image` | routes_images.py:327 |
| DELETE | `/products/{product_id}/image` | routes_images.py:340 |
| DELETE | `/images/{image_id}` | routes_images.py:365 |
| POST | `/reservations/{reservation_id}/seat` | routes_orders.py:160 |
| POST | `/orders` | routes_orders.py:185 |
| GET | `/orders` | routes_orders.py:207 |
| GET | `/orders/by-external/{external_id}` | routes_orders.py:243 |
| GET | `/orders/{order_id}` | routes_orders.py:256 |
| GET | `/tickets/{ticket_id}` | routes_orders.py:279 |
| GET | `/queue` | routes_orders.py:292 |
| POST | `/orders/{order_id}/items` | routes_orders.py:327 |
| POST | `/orders/{order_id}/assign-waiter` | routes_orders.py:422 |
| POST | `/tickets/{ticket_id}/claim` | routes_orders.py:454 |
| POST | `/tickets/{ticket_id}/reassign` | routes_orders.py:480 |
| POST | `/tickets/{ticket_id}/start` | routes_orders.py:555 |
| POST | `/tickets/{ticket_id}/ready` | routes_orders.py:571 |
| POST | `/orders/{order_id}/handover` | routes_orders.py:591 |
| POST | `/orders/{order_id}/items/{item_id}/cancel` | routes_orders.py:641 |
| POST | `/orders/{order_id}/returns` | routes_orders.py:704 |
| POST | `/orders/{order_id}/settle` | routes_orders.py:805 |
| POST | `/orders/{order_id}/release` | routes_orders.py:904 |
| POST | `/orders/{order_id}/prebill` | routes_orders.py:963 |
| GET | `/floors` | routes_places.py:34 |
| POST | `/floors` | routes_places.py:48 |
| PATCH | `/floors/{floor_id}` | routes_places.py:65 |
| GET | `/halls` | routes_places.py:92 |
| POST | `/halls` | routes_places.py:118 |
| PATCH | `/halls/{hall_id}` | routes_places.py:140 |
| POST | `/places` | routes_places.py:171 |
| PATCH | `/places/{place_id}` | routes_places.py:195 |
| GET | `/map` | routes_places.py:230 |
| GET | `/reservations` | routes_places.py:253 |
| POST | `/reservations` | routes_places.py:283 |
| PATCH | `/reservations/{reservation_id}` | routes_places.py:306 |
| POST | `/reservations/{reservation_id}/cancel` | routes_places.py:340 |
| POST | `/print/pairing-codes` | routes_print.py:102 |
| POST | `/print/agents/pair` | routes_print.py:127 |
| POST | `/print/agents/{agent_id}/renew` | routes_print.py:155 |
| POST | `/print/agents/{agent_id}/revoke` | routes_print.py:166 |
| GET | `/print/agents` | routes_print.py:193 |
| POST | `/print/agents/{agent_id}/heartbeat` | routes_print.py:208 |
| GET | `/print/printers` | routes_print.py:222 |
| POST | `/print/printers` | routes_print.py:240 |
| PATCH | `/print/printers/{printer_id}` | routes_print.py:261 |
| PUT | `/stations/{station_id}/print-routing` | routes_print.py:327 |
| GET | `/stations/{station_id}/print-routing` | routes_print.py:343 |
| PUT | `/print/routing/{document_type}` | routes_print.py:363 |
| GET | `/print/routing/{document_type}` | routes_print.py:379 |
| GET | `/print/jobs` | routes_print.py:399 |
| GET | `/print/jobs/{job_id}` | routes_print.py:435 |
| POST | `/print/agents/{agent_id}/claims` | routes_print.py:461 |
| GET | `/print/jobs/{job_id}/document` | routes_print.py:495 |
| POST | `/print/jobs/{job_id}/lease-renew` | routes_print.py:509 |
| POST | `/print/jobs/{job_id}/begin` | routes_print.py:519 |
| POST | `/print/jobs/{job_id}/result` | routes_print.py:538 |
| POST | `/print/jobs/{job_id}/resolve` | routes_print.py:572 |
| POST | `/print/jobs/{job_id}/copies` | routes_print.py:605 |
| GET | `/stations` | routes_stations.py:34 |
| POST | `/stations` | routes_stations.py:52 |
| PATCH | `/stations/{station_id}` | routes_stations.py:74 |
| GET | `/stations/{station_id}/members` | routes_stations.py:109 |
| PUT | `/stations/{station_id}/members` | routes_stations.py:124 |
| GET | `/product-settings` | routes_stations.py:174 |
| PUT | `/products/{product_id}/kitchen-settings` | routes_stations.py:194 |
# D. Qabul qilish va backend topshirish checklisti

## D1. Majburiy regressiya ssenariylari

- [ ] Tenant/branch: barcha GET/POST, lookup, images, reports, printer jobs uchun boshqa tenant/filial 404/ruxsat rad; filialsiz staffga barcha branch ochilmaydi.
- [ ] CASHIER stolsiz order ochadi, faqat o‘z ruxsatli buyurtmasiga line yuboradi, faol smenada hisobni yopadi.
- [ ] Settlement orderni avtomatik HANDED/SERVED qilmaydi va stolni bo‘shatmaydi; PAID+OPEN order ready taomini handover qilish mumkin.
- [ ] 5 porsiya → 2 ready → 1 handover: 1 ready qoladi; cancelled/returned bucketlar qayta sarflanmaydi.
- [ ] PAID+WAITING/PREPARING/READY reversal: pul, quantity, audit, stock/day movement atomar, qayta key replay dublikat yaratmaydi.
- [ ] 100000/60000/40000 debt-first misollari; keyin qarz undirilgan holat; ikkinchi partial refund; account cap; joriy ledger.
- [ ] WASTE/NO_RESTOCK stockni oshirmaydi; RESTOCK faqat returnable; RELEASE rezervni bo‘shatadi, iste’molni takror qaytarmaydi.
- [ ] Yopiq smena/boshqa branch pos station bilan settlement rad; external_id bilan unrelated retail sale o‘zlashtirilmaydi.
- [ ] Ikki parallel settlement, oxirgi porsiyaga send, bir stolga v1/v2 parallel open va ikki cook claim: yagona winner/ledger; deadlock siyosati hujjatlangan.
- [ ] Timeoutdan keyin E03 lookup; idempotent replay bir xil response; key/body mismatch 409; auth/scope o‘zgarishi replayda ham qayta tekshiriladi.
- [ ] Members GET version → PUT; ikkita parallel editdan ikkinchisi conflict; station.version members_version emas.
- [ ] Nofaol place read → reactivate; boshqa filial hall ID rad; active occupancy structural delete/disable rad.
- [ ] Turli sort_order va idli 250 map row barcha sahifada aynan bir marta; filter/cursor scope; pagination tugashi.
- [ ] COOK boshqa station order/ticket/financial projection/eventni o‘qiy olmaydi.
- [ ] Service/discount/commission server totals; .01 rounding va satrlar yig‘indisi; OWNER commission 0; return commissionni kamaytiradi; accountlar alohida.
- [ ] Kun takroriy close/open, write-off, carry-forward OFF/ON; harakatlar balansi saqlanadi.
- [ ] Katalog/customer create timeout retry dublikat yaratmaydi; v1/v2 parallel edit version siyosati ishlaydi.
- [ ] Rasm upload expiry, noto‘g‘ri MIME/size, complete takrori, uncertain attach, signed thumbnail expiry va boshqa tenant rasmiga kirish.
- [ ] GPS radius/accuracy/freshness/future skew/is_mocked, challenge replay, concurrent start, correction audit; server vaqti yakuniy.
- [ ] Printer station bo‘yicha ajratish; qo‘shimcha send faqat yangi lines; kassaga prebill; o‘chirilgan/unmapped yo‘nalish default printerga tushmaydi.
- [ ] Print crash: begin oldin LEASED recovery, begin keyin SENDING→UNKNOWN; yangi leasega eski result kelishi rad; UNKNOWN avtomatik reprint emas.
- [ ] NaqdSavdoMobile mavjud v1 klient regressiyasi: eski request/response/biznes xatti-harakati buzilmagan.

## D2. Dalillar formati

| ID | Yakuniy route/schema | Kod commit | Test nomi va natija | Deploy versiyasi | Qolgan cheklov |
|---|---|---|---|---|---|
| U01–U16 | Backendchi to‘ldiradi | — | — | — | — |

Yangi endpointlar uchun request va success/error response namunalari, curl/OpenAPI, rol/filial ruxsati, version/idempotency va migration mosligi berilsin. Secret/parol/tokenlar namunalarga kiritilmasin.

“Endpoint bor”, “fixture test PASS”, “lokal PostgreSQL integration PASS”, “stagingda real oqim PASS” va “production deploy” alohida holatlar. Birini boshqasining dalili deb ko‘rsatmaslik kerak. Flutter real testlari hozir keyinga qoldirilgan.

## D3. Manbalar va chegaralar

Ushbu fayl mustaqil yuboriladi; quyidagi manbalarni ochish shart emas, ular kelib chiqishni ko‘rsatadi:
- 2026-10-29 MX-Food-Kitchen-API-Specification-v1.md — E01–E85 to‘liq bazaviy body/response.
- 2026-10-29 MXSellBackend-Kitchen-v2-Review — dastlabki statik audit; eskirgan “yo‘q” da’volari A bo‘limda aniqlashtirildi.
- MX-Food docs/api/PARTNER_MAPPING.md — integratsiya va blockerlar.
- docs/reviews/F5-E-management-integration.md va F5-E2-management-followup.md — members version, inactive places, v1 yozuvlar, retail report cheklovlari.
- docs/PRINTING_INTEGRATION.md — Windows/TPrints adapteri va server job tiklanishi chegarasi.
- docs/ATTENDANCE_INTEGRATION.md — GPS kontrakti; “deployed” degan manba iborasi ushbu hujjatda mustaqil deploy tasdig‘i sifatida qabul qilinmadi.
- MXSellBackend apps/kitchen/v2/routes_stations.py, schemas.py, routes_places.py, routes_print.py, routes_attendance.py — 2026-10-30 aniqlashtirishlari.

Bu hujjat yig‘ilganda backend testlari, DB/migratsiya, servis yoki real HTTP chaqiruvi bajarilmadi. Eski specification o‘chirilmadi; yangi v2 alohida fayl.