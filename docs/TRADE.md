# Distribution 1C paneli (`/trade`)

Distribyutorlik / tashqi savdo kompaniyalari uchun **alohida xodim paneli**. TezSavdo admin
panelidan (`/retail-admin`) mustaqil ko'rinish, lekin **bitta login** va bitta sessiya
cookie'si (`retail_admin_token`) ishlatiladi. Faqat `business_type = DISTRIBUTION`
kompaniyalarida ochiladi — boshqa turlarda 404, shu sabab mavjud modullarga ta'sir qilmaydi.

## Kirish va yo'naltirish

1. Xodim `https://market.mxsoft.uz/retail-admin/login` dan kiradi (parol yoki passkey).
2. `apps/retail_admin/routes.landing_for`:
   - `SUPERADMIN` / `ADMIN` → hozirgi admin panel (`/retail-admin/`);
   - qolgan rollar, agar kompaniya `DISTRIBUTION` bo'lsa → `/trade`;
   - boshqa turdagi kompaniyalarda xatti-harakat avvalgidek.
3. `/trade` sahifalari `apps.trade.auth.trade_ctx` bilan himoyalangan: sessiya, kompaniya
   turi tekshiriladi. Sessiya yo'q — `/retail-admin/login` ga 303.

## Sahifalar

| Yo'l | Vazifa |
|---|---|
| `/trade` | **1C bosh sahifa** tabi (sotuv: kategoriya/agentlar; mijoz hisoboti: OKB/AKB/natija) + lokal KPI |
| `/trade/map` | Jonli xarita: 5 uslub (standart/tungi/sputnik/gibrid/topografik), filiallar, 1C mijoz nuqtalari va profili, xodimlar (rol ranglari, onlayn holat, tezlik), kunlik yo'l va masofa, rol filtri, qidiruv, to‘liq ekran, GPS ulashish |
| `/trade/orders` | 1C buyurtmalari (`GetlistordersAll`); 1C yo'q bo'lsa lokal qarz savdolari |
| `/trade/sales` | Lokal sotuvlar + 1C kategoriya kesimi |
| `/trade/customers` | **1C mijozlar** tabi (guruhlar, balans, **akt sverka**) + lokal baza; `/trade/customers/{id}` kartasi |
| `/trade/payments` | Mijozlardan qabul qilingan to‘lovlar (davr, qidiruv, jami) |
| `/trade/finance` | **Moliya** — 1C buyurtmalari: davr, qidiruv, saralash, tovarlar, Excel |
| `/trade/warehouse` | **1C ombor** tabi (guruhlar, bron, markirovka, narx) + lokal qoldiqlar |
| `/trade/marking` | **Markirovka**: kodlar reyestri, holat sanoqlari, qidiruv, qabul (kirim), hisobdan chiqarish/tiklash |
| `/trade/marking-output` | **Markirovka chiqim**: skanerlash yoki ro‘yxatdan tanlash, sabab + izoh, chiqim tarixi |
| `/trade/photo-reports` | **Foto hisobotlar**: kuryer yetkazgan buyurtmalar, rasmlar, qamrov, rasm ko‘rish oynasi |
| `/trade/reports` | **1C hisoboti** tabi (agent → guruh → mijoz, foizlar) + lokal grafiklar |
| `/trade/staff` | Xodimlar, rollar, onlayn holat, oxirgi GPS nuqtasi |
| `/trade/devices` | **1C faollashtirish** tabi (so‘rovlar, tasdiqlash) + lokal qurilmalar (platforma, versiya) |
| `/trade/profile` | Profil, passkey sahifasiga havola, chiqish |

## Markirovka va foto hisobotlar

**Markirovka** (`/trade/marking`, `/trade/marking-output`) — kassa va 1C yozadigan
`marking_codes` reyestri (yangi modul emas): qabul (`receive`) kodni `IN_STOCK` qiladi
va avvalgi chiqim izini tozalaydi; hisobdan chiqarish (`write_off`) faqat `IN_STOCK`
kodga ishlaydi, qolganini sabab bilan o‘tkazib yuboradi va `written_off_at` /
`written_off_by` / `write_off_reason` / `write_off_note` ni yozadi; `restore` xato
chiqarilgan kodni omborga qaytaradi. Sabablar — `apps/trade/marking.REASONS`
(DAMAGED / EXPIRED / LOST / SUPPLIER / OTHER). Yozish huquqi: `SUPERADMIN`, `ADMIN`,
`MANAGER`, `CEO`, `WAREHOUSE`; boshqa rollar faqat ko‘radi. Ustunlar migratsiya
`ge8b9c0d1e2f` va `RUNTIME_COLUMNS` orqali.

### Eski Distr hisobotlari (1C)

Panelning uch sahifasi Distr’dagi bilan bir xil 1C hisobotlarini ko‘rsatadi (yangi tab):

- **Markirovka → «1C hisoboti»** — `Getmarksbygroup`: guruh (partiya) → mahsulotlar, boshlang‘ich qoldiq,
  kirim, chiqim, ohirgi qoldiq; qidiruv, partiya filtri, saralash, mahsulot oynasi (to‘liq mark).
  Excel — `GET /trade/report/marks.xlsx`.
- **Markirovka chiqim → «1C chiqimi»** — `GetInvoicemarksbygroup`: hujjat guruhi → mahsulot + mijoz
  (yuridik nom), jadval/karta ko‘rinishi, qidiruv/saralash; Excel — `/trade/report/invoice-marks.xlsx`.
- **Foto hisobotlar → «1C hisoboti»** — 4 tab: rasmlar (`GetlistPhotoAll`), buyurtmalar
  (`GetlistordersAll`, tovarlar bilan), rad etilganlar (`GetlistRejectedAll`), to‘lovlar
  (`GetlistPaymentsAll`); davr (boshlanish/tugash), agent va holat filtri, qidiruv; Excel —
  `/trade/report/photos.xlsx?tab=…`. Rasm `GET /trade/report/1c-image?path=…` proksisidan
  (faqat kompaniyaning 1C hosti, `onec.client_image`).

1C yo‘llari `apps/trade/onec.ALLOWED` da: `Getmarksbygroup`, `GetInvoicemarksbygroup`, `akt_sverka`,
`GetClientsbyGroup`, `Getproductsbygroup`, `get_report_by_client`, `get_sales_by_category` (bosh sahifa),
`GetListQueryActivation`, `ActivationDevice` (qurilmalar), `GetlistordersAll` (moliya) va boshqalar. Kompaniya `base_url` + `onec_login/password` ishlatiladi — brauzerga
chiqmaydi; javob 60–120 s keshlanadi. 1C sozlanmagan yoki javob bermasa tab sababni ko‘rsatadi,
lokal tablar (kodlar reyestri, hisobdan chiqarish, kuryer rasmlari) ishlayveradi.

API (sahifa qayta yuklanmaydi, JSON):

- `GET /trade/api/marking?status=&q=&page=&per=&warehouse_id=&reason=&period=` — ro‘yxat,
  holat sanoqlari (`counts`), KPI (`kpis`), sahifalash; `q` kod/GTIN/tovar nomi bo‘yicha;
- `GET /trade/api/marking/warehouses`, `GET /trade/api/marking/products?q=` — kirim oynasi;
- `POST /trade/api/marking/receive` — `{codes, product_id?, gtin?, warehouse_id?}`;
- `POST /trade/api/marking/preview` — skanerlangan kodlar holati (chiqimdan oldin);
- `POST /trade/api/marking/write-off` — `{codes[] | ids[], reason, note?}`;
- `POST /trade/api/marking/restore` — `{codes[] | ids[]}`;
- `GET /trade/api/report/marks`, `/trade/api/report/invoice-marks` — 1C hisobotlari (Distr shakli);
- `GET /trade/api/report/photos?tab=photos|orders|rejected|payments&date_from=&date_to=` — 1C foto hisobot;
- `GET /trade/api/report/clients`, `/trade/report/clients.xlsx` — 1C mijoz guruhlari;
- `GET /trade/api/report/akt-sverka?client_id=&date_from=&date_to=` (+ `.xlsx`) — akt sverka (hujjatlar, debet/kredit/qoldiq);
- `GET /trade/api/report/warehouse`, `/trade/report/warehouse.xlsx` — 1C ombor guruhlari;
- `GET /trade/api/report/client-report?date_from=&date_to=&branch_id=` (+ `.xlsx`) — agent/guruh/mijoz hisoboti;
- `GET /trade/api/report/finance?date_from=&date_to=`, `/trade/report/finance.xlsx` — moliya (1C buyurtmalar);
- `GET /trade/api/report/dashboard?date_from=&date_to=` — bosh sahifa (1C sotuv xulosasi + mijoz hisoboti, parallel);
- `GET /trade/api/report/activation`, `POST /trade/report/activation` — qurilma faollashtirish so‘rovlari va tasdiqlash
  (`GetListQueryActivation`, `ActivationDevice`; yozish — `marking.can_write` rollari);
- `GET /trade/report/marks.xlsx`, `/invoice-marks.xlsx`, `/photos.xlsx?tab=` — Excel;
- `GET /trade/report/1c-image?path=` — 1C rasmi (proksi).

**Foto hisobotlar** (`/trade/photo-reports`) — kuryer Telegram boti yuborgan rasmlar
(`customer_orders.photo_report` + `delivery_photos`, `apps.telegram_courier.photos`).
Davr (bugun / kecha / 7 / 30 kun / hammasi), holat (bor / kutilmoqda / so‘ralmagan),
kuryer va qidiruv; KPI: yetkazilgan, fotohisobotli, kutilmoqda, qamrov %. Rasm
`GET /trade/photo-reports/photo/{id}?size=thumb|large` orqali (filial/kompaniya doirasi
`photos.photo_in_scope`, begona rasm — 404). JSON: `GET /trade/api/photo-reports?...`.

## Mobil API — `/api/v1/trade/...`

`apps/trade/api_routes.py`: ilovalar uchun **JWT** (`Authorization: Bearer …` yoki `X-API-KEY`),
panel cookie'si emas. Kompaniya turi `DISTRIBUTION` bo'lmasa — **404**; token yo'q — 401.
Javoblar ixcham JSON (Decimal → son, sana → ISO). 1C javoblari serverda 45–120 s keshlanadi;
1C GET javoblariga `Cache-Control: private, max-age=30` qo‘yiladi (mobil kesh).

| Metod va yo‘l | Natija |
|---|---|
| `GET /bootstrap` | profil, kompaniya, `onec_ready`, `can_write_marking`, `features[]`, realtime manzillari, markirovka sabablari — ilova ishga tushishi uchun **bitta so‘rov** |
| `GET /profile` | `{user, company, role, onec_ready, can_write_marking}` |
| `GET /dashboard` | bugungi/oylik sotuv, mijozlar, qarz, onlayn, so‘nggi sotuvlar |
| `GET /map?user_id=&day=` | xodimlar, yo‘llar, filiallar + 1C mijoz nuqtalari (parallel yuklanadi) |
| `POST /location` | `{lat, lng, accuracy, speed, bearing, device}` — GPS nuqtasi |
| `GET /staff`, `GET /devices` | xodimlar (ko‘rish doirasi bilan), qurilmalar |
| `GET /clients`, `GET /clients/{id}/akt-sverka` | 1C mijoz guruhlari, akt sverka |
| `GET /orders`, `GET /finance` | 1C buyurtmalar (davr), moliya xulosasi bilan |
| `GET /sales`, `GET /payments`, `GET /customers`, `GET /customers/{id}` | lokal (kassa) ma’lumotlari |
| `GET /warehouse` | 1C ombor (`source: "1c"`) yoki lokal qoldiq (`source: "local"`) |
| `GET /reports/client`, `GET /reports/summary`, `GET /reports/dashboard` | 1C agent→guruh→mijoz hisoboti; lokal kunlik/top; 1C bosh sahifa |
| `GET /devices/activation`, `POST /devices/activation` | 1C qurilma faollashtirish so‘rovlari (`{id}` bilan tasdiqlash) |
| `GET /marking`, `/marking/marks`, `/marking/invoice`, `/marking/warehouses`, `/marking/products` | kodlar reyestri va 1C hisobotlari |
| `POST /marking/preview`, `/marking/receive`, `/marking/write-off`, `/marking/restore` | skanerlash/tekshirish, qabul, chiqim, tiklash (yozish — `WAREHOUSE`/`MANAGER`/`CEO`/`ADMIN`, boshqalarga 403) |
| `GET /photo-reports/tabs?tab=photos|orders|rejected|payments&date_from=&date_to=` | 1C foto hisobot tablari |
| `GET /photo-reports/delivery?period=&status=&courier=&q=&page=` | kuryer (Telegram) fotohisobotlari — rasm manzillari `/api/v1/trade/photo-reports/photo/{id}` |
| `GET /photo-reports/photo/{id}?size=thumb|large` | kuryer rasmi (baytlar, filial/kompaniya doirasi) |
| `GET /photo-reports/1c-image?path=` | 1C rasmi (faqat kompaniyaning 1C hosti) |

Realtime uchun alohida oqim yo‘q — mavjud `GET /api/v1/realtime/events?since=` va
`WS /api/v1/realtime/ws?token=…` (kompaniya oqimi: `trade.location`, `trade.marking`, `trade.photos`,
`changed`). Login — mavjud `/api/v1/authentication/login|profile`.

## Jonli (reactive) qism

- `GET /trade/ws` — cookie bilan autentifikatsiya, `apps.realtime.bus` oqimiga obuna.
  `trade.location` (GPS), `status_update`, `all_admvs`, `changed` hodisalari keladi.
- Markirovka yozuvlari (`receive`, `write_off`, `restore`) `trade.marking`, kuryer
  yetkazishi va yangi rasm `trade.photos` hodisasini tarqatadi — ochiq sahifalar 350–500 ms
  debounce bilan o‘zi yangilanadi (WebSocket uzilsa 30–45 s poll zaxirasi).
- GPS: brauzerdagi «Mening joylashuvimni ulashish» `navigator.geolocation` bilan
  `POST /trade/api/location` ga yuboradi (10 soniyada bir marta). Nuqta `locations`
  jadvaliga yoziladi va shu zahoti shinaga chiqadi.
- Xarita 60 soniyada 1C mijoz nuqtalarini yangilaydi; lokal xodim nuqtalari WS orqali.
- GPS nuqtasida `speed` / `bearing` / `accuracy` ham saqlanadi (migratsiya `gd7a8b9c0d1e`) — sidebar tezlikni,
  aniqlikni va oxirgi nuqta vaqtini ko‘rsatadi; yo‘l masofasi nuqtalardan hisoblanadi.
- Mijoz markeri bosilsa 1C’dan `get_client_info` + `get_visit_data_by_client` olinadi: telefon, INN,
  kategoriya, izoh, buyurtma/to‘lov/fotohisobot xulosasi; rasmlar `GET /trade/api/client-image` orqali
  (faqat kompaniyaning 1C hosti, 8 MB gacha) ko‘rsatiladi.
- `GET /trade/api/history?user_id=&day=` — tanlangan xodimning kunlik yo‘li; sana tanlash mumkin.
- Ko'rish doirasi: `ADMIN`/`SUPERADMIN` — hamma; `MANAGER`/`CEO`/`SUPERVISOR` — o'ziga
  bo'ysunuvchilar; boshqa rollar — faqat o'zi.

## 1C (faqat o'qish)

`apps/trade/onec.py`: kompaniya `base_url` + `onec_login/password` bilan Basic auth,
`httpx`, 25 s timeout, Redis kesh 45–120 s. **Faqat `ALLOWED` ro'yxatidagi yo'llar**
(`/hs/manager/api/...`): buyurtmalar, sotuv kesimi, mijoz nuqtalari, mijoz/agent
ma'lumotlari. `..`, boshqa prefiks, login/parolli URL — rad. 1C sozlanmagan yoki
javob bermasa panel lokal ma'lumot bilan ishlaydi va sababni ko'rsatadi.

Kelajakda 1C'dan to'liq lokal bazaga o'tish uchun `companies.onec_enabled` va mavjud
`apps.sync` ishlatiladi — panel shart emas.

## Xavfsizlik

- Admin cookie'si `HttpOnly`; `/trade/ws` token brauzerga chiqmaydi.
- 1C proxy faqat GET va aniq yo'llar — yozuv yo'q.
- GPS yozuvi faqat joriy foydalanuvchi nomidan; koordinatalar tekshiriladi.
- Boshqa kompaniya/filial ma'lumoti ko'rinmaydi (tenant middleware + `visible_user_ids`).

## Testlar

`tests/test_trade.py`: biznes turi, login yo'naltirishi, boshqa turda 404, 1C yo'l
cheklovi, sahifalar renderi, GPS yozish/tarix, ko'rish doirasi.

`tests/test_trade_marking.py`: markirovka qabuli (yangilash + chiqim izini tozalash),
chiqim faqat `IN_STOCK` ga, kim/qachon/sabab, tiklash, preview, sabab filtri, yozish
huquqi (agent — 403); foto hisobotlar ro'yxati/KPI/doira va rasm baytlari (begona — 404).


## Nasiya savdo (`NASIYASAVDA`)

`NASIYASAVDA` kompaniyalarida `/trade` paneli va mobil API ham ochiladi (xuddi `DISTRIBUTION` kabi),
ustiga **Nasiya savdo** sahifasi (`/trade/nasiya`) va mobil `/api/v1/trade/nasiya/...` qo'shiladi.
Kredit tariflari, nasiya shartnomalari, to'lov grafigi, nasiya to'lovlari va 1C integratsiyasi —
`docs/NASIYA.md`. Boshqa turlarda bu sahifa/API 404 qaytaradi; mavjud Distribution sahifalari
o'zgarmagan.
