# Sotuv nuqtalari (kassa stansiyalari)

**Nima:** «Kassa 1, Kassa 2 …» — kassa dasturi ishlayotgan joy. Kassalar (`cashboxes`: Naqd, Karta …)
1C'ga to'lov turi sifatida ketadi; sotuv nuqtasi (`pos_stations`) esa faqat TezSavdo ichida — hisobot uchun,
**1C'ga chiqmaydi** (navbat payload'ida ham, `branch-data` sotuvlarida ham yo'q).

**Jadval:** `pos_stations(id, name, branch_id, is_active, sort_order, …)`; `sales.station_id` (nullable).
Har filial `Kassa 1` bilan ochiladi (API va admin panel); migratsiya mavjud filiallarga ham beradi.

**API** (`/api/v1/stations`):
| Yo'l | Kim | Nima |
|---|---|---|
| `GET /` | hamma | ko'rinadigan nuqtalar (filialli xodimga o'z filiali + umumiy), `branch_id`, `is_active` |
| `POST /` | SUPERADMIN, ADMIN, MANAGER, CEO | yangi nuqta; nom filial ichida takrorlanmaydi (400) |
| `PUT /{id}` | shu | nomi, filial, faol, o'rin |
| `DELETE /{id}` | shu | ro'yxatdan olib tashlash (soft) — sotuvlar nuqtasini eslab qoladi |
| `GET /report` | MANAGER, ADMIN, CEO, SUPERADMIN — istalgan filial; asosiy kassir — o'z filiali; oddiy kassir — `X-Supervisor-Grant` bilan, o'z filiali | har nuqta: cheklar, miqdor, tushum, o'rtacha chek, qaytarishlar, `by_payment[]`, `by_cashier[]`, `by_cashbox[]`; `staff[]` — xodimlar kesimi (hamma nuqtalar bo'yicha: cheklar, miqdor, tushum, o'rtacha chek, chegirma, `by_payment[]`, `by_station[]`, `by_cashbox[]`, birinchi/oxirgi chek, o'zi bajargan qaytarishlar); `by_cashbox[]` butun davr bo'yicha ham — pul qaysi kassaga tushdi (kompaniya kassalari: NAQD PUL, UZCARD, HUMO …; kassa dasturidagi tartibda): `count`, `amount`, shu davrda shu kassadan qaytarilgan `returns`/`returned` va `net`; nasiya (DEBT) kassaga tushmaydi, kassasi ko'rsatilmagan to'lovlar «—» qatorida; `from`, `to`, `branch_id` (0 — kompaniya, faqat rahbar); nuqtasiz sotuvlar «Belgilanmagan». Kassa dasturi: Profil → «Sotuv nuqtalari va xodimlar» |

**Sotuvda:** `POST /sales/` va `/sync/pos` `station_id` qabul qiladi; yo'q, nofaol yoki begona filial nuqtasi → 400.
Kassa dasturi nuqta tanlanmaguncha sotishga ruxsat bermaydi (yagona nuqta avtomatik tanlanadi).

**Admin panel:** «Sotuv nuqtalari» sahifasi (qo'shish, tahrirlash, yoqish/o'chirish, olib tashlash) va «Hisobot» (davr, filial, Excel).

## Admin panel: ro'yxat va nuqta sahifasi

- `GET /retail-admin/stations` — nuqtalar **filiallar kesimida** alohida kartalarda (umumiylar oxirida). Har qatorda barcha vaqt bo'yicha cheklar soni, tushum va oxirgi sotuv vaqti; qator (yoki «Batafsil») nuqta sahifasiga olib boradi. Filial kartasida «Filial hisoboti» havolasi.
- `GET /retail-admin/stations/{id}` — nuqtaning to'liq sahifasi: ma'lumotlari (filial, holat, o'rin, ochilgan vaqti), barcha vaqt ko'rsatkichlari (cheklar, tushum, birinchi/oxirgi sotuv), tanlangan davr (`from`/`to`, sukut 30 kun) uchun cheklar, miqdor, tushum, o'rtacha chek, qaytarishlar, to'lov turlari, kassirlar, kunlar kesimi va oxirgi 100 chek (har biri `/retail-admin/sales/{id}` ga havola). Tahrirlash / o'chirish / olib tashlash shu sahifadan ham (`back=detail` formasi o'sha sahifaga qaytaradi).

## Bandlik (kim kassada) va smena (ochish/yopish)

Migratsiya `l0a6b4c5d7e8`: `pos_stations` ga `is_open, opened_at, opened_by, closed_at, closed_by, occupied_by, occupied_device, occupied_at, occupied_seen_at`.

- **Egallash** — kassa dasturi **login qilganda** `POST /api/v1/stations/{id}/occupy {device_id}`. Bir nuqtada bir vaqtda bitta qurilma: boshqa qurilma band qilib turgan bo'lsa (oxirgi signal 5 daqiqadan yangi) → `409` va detail'da kim, qachondan beri. Dastur bu holda kirishni to'xtatadi.
- **Heartbeat** — `POST /stations/{id}/heartbeat {device_id}` har daqiqa; 5 daqiqa signal bo'lmasa nuqta bo'sh hisoblanadi (kompyuter o'chib qolsa abadiy band qolmaydi). Javob `StationStatusResponse` — `is_open` ham keladi, dastur shundan sotish mumkinligini biladi.
- **Bo'shatish** — `POST /stations/{id}/release {device_id}` (logout/chiqish); menejer `force: true` bilan boshqa qurilmanikini majburan.
- **Smena** — `POST /stations/{id}/open` / `close` (MANAGER, ADMIN, CEO, SUPERADMIN, hamda **asosiy kassir** `is_main_cashier` — o'z filialidagi istalgan nuqta, boshqa kassa ham; `closed_by`/`opened_by` da kim). Oddiy kassir tokeni bilan ham — `X-Supervisor-Grant` sarlavhasi (verify-supervisor: asosiy kassir, menejer, admin yoki superadmin login-paroli) bo'lsa: kassa dasturidagi yopiq smena ekranidan shunday ochiladi, `opened_by` — tasdiqlagan hisob. Yopiq nuqtada kassa dasturi sotmaydi (kassir kirib turishi mumkin). Sotuvlar serverda rad etilmaydi — offline navbatdagi cheklar yo'qolmasin.
- **Jonli ko'rinish** — `GET /stations/live?branch_id=` (menejer rollari; asosiy kassir — faqat o'z filiali): har nuqtada kim, smena holati, smena boshidan (ochilgandan yoki bugun 00:00 dan; yopiq bo'lsa yopilgungacha) cheklar, tushum, miqdor, to'lov turlari, `cash_total` (kassadagi naqd), kassirlar, `items` (nimalar sotilgan) va `last_sale_at` (oxirgi chek — kassa dasturi boshqa kassani yopishdan oldin ko'rsatadi).
- `GET /stations/` javobida `is_open` va `occupant_name`.
- Admin panel: ro'yxatda «Smena» va «Hozir kassada» ustunlari, «Smenani ochish/yopish»; nuqta sahifasida «Hozir kassada» bloki (kassir, smena, naqd, to'lov turlari, kassirlar, nimalar sotildi) va «Bo'shatish». `POST /retail-admin/stations/{id}/open|close|release` (`back=detail`).
