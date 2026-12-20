# Retail admin — rollar va bo'limlar

Admin panelga **har qanday rol** kiradi (`/retail-admin/login`). Ko'radigan bo'limlari va yozish huquqi rolga bog'liq
(`apps/retail_admin/di.py` → `ROLE_ACCESS`):

- **rw** — bo'limni ko'radi va o'zgartiradi (yaratish / tahrirlash / o'chirish);
- **ro** — faqat ko'radi: sahifa ochiladi, POST'lar «Bu bo'limda sizda faqat ko'rish huquqi bor» bilan rad etiladi,
  sarlavhada «faqat ko'rish» yozuvi turadi;
- **—** — bo'lim chap menyuda ko'rinmaydi; manzil orqali kirilsa bosh sahifaga «… bo'limi sizning rolingiz uchun ochilmagan» bilan qaytariladi.

SUPERADMIN — hamma bo'limda rw. ADMIN — «Superadminlar»dan tashqari hamma bo'limda rw (avvalgidek; «Kompaniya tanlash», «Kompaniyalar», «API loglari», «Tizim holati» faqat
SUPERADMIN'ga ko'rinadi). MANAGER — «Superadminlar»dan tashqari hamma bo'limda ro (avvalgidek). «Superadminlar» bo'limi faqat markaziy SUPERADMIN uchun. Bosh sahifa hammaga ochiq, undagi kartalar
(sotuvlar, tovarlar, mijozlar, kam qoldiq, 1C navbati, diagnostika) rolning bo'limlariga qarab chiqadi.
«MX Agent» (AI chat) — hamma rolga ochiq: yordamchi shu rolning ruxsatlari doirasida ishlaydi (o'qiydigani — rol ko'radigan bo'limlar, o'zgartiradigani — rol o'zgartiradigan bo'limlar, har biri tasdiq bilan; `docs/AI_CHAT.md`). Jadvalda ko'rsatilmagan rollar (WAITER, COOK, PICKER) ham. **Integrator** (1C dasturchisi, `INTEGRATOR`): faqat «API hujjatlari» (ko'rish), «1C sinxronizatsiya» (ko'rish), «MX Agent» va «Integratsiya jurnali» (`/integration` — kompaniyaning 1C so'rovlari; «API hujjatlari» bo'limi bor har rolga ochiq). API orqali hech narsa yoza olmaydi: `from-1c` — faqat sinov rejimida. Sinov API kaliti (`mx1c_test_…`) ham shu rol bilan ishlaydi. «Rejalar» (`/ai/schedules`) — har kim o'zinikini; «Xarajatlar» (`/ai/usage`: kim qancha sarfladi, cheklovlar, maxfiylik rejimi) va «Tekshiruv» (`/ai/audit`) — faqat SUPERADMIN va ADMIN.
Bo'limga kirmaydigan manzillar: `/mxik/*` → Tovarlar, `/shift-reports/*` → Sotuvlar, `/diagnostics.json`, `/security-keys/*` → Tizim holati.

| Bo'lim | ADMIN<br>Administrator | MANAGER<br>Menejer | CASHIER<br>Kassir | WAREHOUSE<br>Omborchi | SALESMAN<br>Sotuvchi | SUPERVISOR<br>Supervayzer | MERCHANDISER<br>Merchandayzer | AGENT<br>Agent | VENDOR_AGENT<br>Yetkazib beruvchi agenti | EXTERNAL_SELLER<br>Tashqi sotuvchi | DELIVERER<br>Yetkazib beruvchi | FINANCIST<br>Moliyachi | HR<br>Kadrlar | MARKETING<br>Marketing | CEO<br>Rahbar | DEALER<br>Diler | FACTORY<br>Ishlab chiqaruvchi | CLIENT<br>Mijoz | USER<br>Foydalanuvchi | SUPERADMIN<br>Superadmin |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **Bosh sahifa** (`/`) | rw | ro | ro | ro | ro | ro | ro | ro | ro | ro | ro | ro | ro | ro | ro | ro | ro | ro | ro | rw |
| **Tovarlar** (`/products`) | rw | ro | ro | ro | ro | ro | ro | ro | ro | ro | ro | ro | — | ro | ro | ro | ro | ro | ro | rw |
| **Kategoriya · Brend** (`/catalog`) | rw | ro | ro | ro | ro | ro | ro | ro | ro | ro | — | ro | — | ro | ro | ro | ro | — | — | rw |
| **Aksiyalar** (`/promotions`) | rw | ro | ro | rw | ro | ro | ro | ro | ro | ro | — | ro | — | rw | ro | ro | — | — | — | rw |
| **Sotuvlar** (`/sales`) | rw | ro | ro | — | ro | ro | — | — | — | — | — | ro | — | ro | ro | — | — | — | — | rw |
| **Qaytarishlar** (`/returns`) | rw | ro | ro | — | ro | ro | — | — | — | — | — | ro | — | ro | ro | — | — | — | — | rw |
| **Mijozlar** (`/customers`) | rw | ro | ro | — | rw | ro | — | ro | ro | ro | ro | ro | — | ro | ro | ro | — | — | — | rw |
| **Omborlar** (`/warehouses`) | rw | ro | — | rw | — | ro | ro | — | — | — | — | — | — | — | ro | — | — | — | — | rw |
| **Qoldiq analizi** (`/analysis`) | rw | ro | — | rw | — | ro | ro | — | — | — | — | — | — | — | ro | — | — | — | — | rw |
| **Kassalar** (`/cashboxes`) | rw | ro | ro | — | — | ro | — | — | — | — | — | ro | — | — | ro | — | — | — | — | rw |
| **Sotuv nuqtalari** (`/stations`) | rw | ro | ro | — | — | ro | — | — | — | — | — | ro | — | — | ro | — | — | — | — | rw |
| **Xonalar va stollar** (`/kitchen`, oshxona) | rw | rw | ro | — | — | ro | — | — | — | — | — | ro | — | — | ro | — | — | — | — | rw |
| **Kompaniyalar** (`/companies`) | rw | ro | — | — | — | — | — | — | — | — | — | — | — | — | ro | — | — | — | — | rw |
| **Filiallar** (`/branches`) | rw | ro | — | ro | — | ro | — | — | — | — | — | ro | ro | — | ro | — | — | — | — | rw |
| **Foydalanuvchilar** (`/users`) | rw | ro | — | — | — | ro | — | — | — | — | — | — | ro | — | ro | — | — | — | — | rw |
| **1C Sinxronizatsiya** (`/sync`) | rw | ro | — | ro | — | — | — | — | — | — | — | — | — | — | ro | — | — | — | — | rw |
| **Markirovka** (`/marking`) | rw | ro | ro | ro | — | ro | — | — | — | — | — | — | — | — | ro | — | — | — | — | rw |
| **Fiskal cheklar** (`/fiscal`) | rw | ro | ro | — | — | ro | — | — | — | — | — | ro | — | — | ro | — | — | — | — | rw |
| **Ish sessiyalari** (`/sessions`) | rw | ro | ro | ro | — | ro | — | — | — | — | — | ro | ro | — | ro | — | — | — | — | rw |
| **Qurilmalar** (`/devices`) | rw | ro | — | ro | — | ro | — | — | — | — | — | — | ro | — | ro | — | — | — | — | rw |
| **API loglari** (`/api-logs`) | rw | ro | — | — | — | — | — | — | — | — | — | — | — | — | ro | — | — | — | — | rw |
| **Tizim holati** (`/system`) | rw | ro | — | — | — | — | — | — | — | — | — | — | — | — | ro | — | — | — | — | rw |
| **Bildirishnomalar** (`/notifications`) | rw | ro | ro | ro | ro | ro | ro | ro | ro | ro | ro | ro | rw | rw | ro | ro | ro | ro | ro | rw |
| **Mobil ilovalar** (`/apps`) | rw | ro | — | — | — | — | — | — | — | — | — | — | — | ro | ro | — | — | — | — | rw |
| **Dastur yangilanishlari** (`/desktop-updates`) | rw | ro | — | — | — | — | — | — | — | — | — | — | — | — | ro | — | — | — | — | rw |
| **MX Agent** (`/ai`) | rw | rw | rw | rw | rw | rw | rw | rw | rw | rw | rw | rw | rw | rw | rw | rw | rw | rw | rw | rw |
| **API hujjatlari** (`/api-docs`) | rw | ro | — | — | — | — | — | — | — | — | — | — | — | — | ro | — | — | — | — | rw |

## Kassir va sotuvchi — faqat o'z kassasi (egasining talabi 2026-12-08)

`CASHIER` va `SALESMAN` admin panelda boshqa sahifalarga **o'ta olmaydi** — faqat o'z kassasi bilan ishlaydi.
Jadval (`ROLE_ACCESS`) **o'zgarmagan**: ruxsat muharriri, MX Agent va boshqa rol tekshiruvlari avvalgidek ishlaydi —
qulf `access_of` da, eng oxirida qo'llanadi (na rol, na `admin_sections` uni ochib bera olmaydi).

| Kompaniya turi | Kassirga ochiq bo'limlar | Kirish sahifasi |
|---|---|---|
| Magazin (`RETAIL`) | `home` — veb-kassa + «Profil va passkey» | `/retail-admin/kassa` |
| Oshxona (`KITCHEN`) | `home` + `kitchen` — stollar, buyurtmalar | `/retail-admin/kitchen` |
| Fitnes (`FITNESS`) | `home` + `fitness` — check-in, bir martalik mijozlar, smena, POS | `/retail-admin/fitness` |

Qoidalar:

- login (parol va passkey) → `landing_for` → o'sha turning kassa sahifasi; `/` (va `?panel=1`) ham shu yerga qaytaradi —
  kassir panelni ocholmaydi;
- yopiq sahifa (GET yoki POST) → `AdminForbidden(till=…)` → **o'z kassasiga** `?err=` bilan (bosh sahifaga emas —
  aks holda `/` → kassa → `/` aylanardi);
- kompaniya keshda yo'q / tur noma'lum → **eng tor to'plam** (`RETAIL`): kassir baribir faqat kassasida qoladi;
- kassa sahifasida «Panelga qaytish» havolasi **yo'q** (kassir uchun `back_url` bo'sh); `?err=` toast bilan bir marta
  ko'rsatiladi va manzildan olib tashlanadi;
- kassa ichidagi yozish huquqi **o'zgarmagan**: sotuv (`POST /sync/pos`), mijoz yaratish (`POST /customers/`),
  qarz to'lovi — hammasi kassa API si orqali, u `ROLE_ACCESS`/`access_of` ni o'qimaydi;
- boshqa rollar (SUPERADMIN, ADMIN, MANAGER, SUPERVISOR, WAREHOUSE …) — 100% avvalgidek.

Kod: `apps/retail_admin/di.py` (`TILL_ONLY_ROLES`, `TILL_SECTIONS`, `TILL_HOME`, `tenant_business`, `_till_access`,
`till_home_for`); `app.py` `AdminForbidden` handleri. Testlar: `tests/test_till_only_access.py`,
`tests/test_webpos_shop.py` (`test_the_cashier_cannot_open_other_admin_pages_through_the_real_app` — haqiqiy HTTP).

Rol qo'shilsa (`UserType`) va `ROLE_ACCESS`da yo'q bo'lsa — faqat bosh sahifa, ko'rish.
Mavjud `can_write(user)` chaqiruvlari joriy bo'limga qarab ishlaydi (`get_admin_user` bo'limni context'ga qo'yadi);
so'rovdan tashqarida (skript, test) avvalgi qoida: SUPERADMIN va ADMIN yozadi.

## Foydalanuvchi uchun cheklash (faqat admin panel)

Foydalanuvchi sahifasi → «Admin panel ruxsatlari»: rol bergan har bir bo'lim uchun **Roldagidek / Faqat ko'rish /
Yopiq**. Masalan, omborchiga faqat «Omborlar»ni qoldirib qolganini yopish mumkin. Saqlanadi: `users.admin_sections`
(`{"products": "off", "sales": "ro"}` — faqat cheklashlar; null = rol bo'yicha). Qoidalar:

- faqat pasaytiradi — rol bermagan bo'limni ochmaydi; bosh sahifa yopilmaydi;
- «Roldagidek» qoldirilgan bo'limlar rol o'zgarsa yangi rolga ergashadi;
- SUPERADMIN cheklanmaydi; o'z hisobini cheklab bo'lmaydi (o'zini yopib qo'ymasin);
- o'zgarish darhol amal qiladi (sessiya keshi tashlanadi);
- **faqat admin panelga** ta'sir qiladi — API (`/api/v1/*`), kassa dasturi, MXManager va 1C sinxroni bu maydonni
  o'qimaydi, ular avvalgidek rol va token bo'yicha ishlaydi.

## Oshxona — 2026-10-29 (v2 bilan kengaytirildi)

Bo'lim `kitchen` (`/retail-admin/kitchen…`). Navigatsiyada **faqat oshxona (KITCHEN) kompaniyasida** ko'rinadi — magazin
admin paneli o'zgarmaydi; manzil orqali rol ruxsati bo'lsa har kompaniyada ochiladi. Navigatsiyada alohida «Oshxona» guruhi:

| Sahifa | Manzil | Nima |
|---|---|---|
| Xonalar va stollar | `/kitchen` | Xonalar (zal) va joylar (stol / xona / so'ri), bandlik va bugungi bronlar — v1 sahifa, v2 maydonlari bilan |
| Qavatlar | `/kitchen/floors` | Qavatlar: yaratish, tahrir, yoqish/o'chirish; xonalar/joylar soni |
| Buyurtmalar | `/kitchen/orders` | v1 (kassa) va v2 (ofitsiant ilovasi) buyurtmalari; v2 da moliya/oshxona/bandlik holatlari, ticketlar, qaytarishlar; «Joyni bo'shatish» |
| Bronlar | `/kitchen/reservations` | Kun bo'yicha bronlar, yaratish, bekor qilish |
| Bo'limlar va taomlar | `/kitchen/stations` | Oshxona bo'limlari, oshpazlar, taom sozlamalari (bo'lim, qadam, FINITE/ON_DEMAND, stokka qaytadi) |
| Oshxona kuni | `/kitchen/days` | Kunni ochish/yopish, porsiya kirimi va tuzatish, kunlik miqdorlar, harakatlar |
| Davomat (GPS) | `/kitchen/attendance` | Xodim sessiyalari, sababli tuzatish, GPS qoidasi (platform yozadi) |
| Chop (printerlar) | `/kitchen/print` | Print agent ulash kodi, agentlar, printerlar, yo'nalish, chop navbati (tasdiqlash / qayta / nusxa) |

Ruxsat (bo'lim `kitchen`): ADMIN, SUPERADMIN, **MANAGER** — yozadi; CEO, SUPERVISOR, FINANCIST, CASHIER, **WAITER**, **COOK** —
ko'radi. **Yozish v2 API funksiyalari orqali** — API ruxsati ham amal qiladi: bo'lim yaratish faqat egasi (ADMIN/CEO/SUPERADMIN),
porsiya kirimi egasi yoki bo'lim oshpazi (menejer emas), GPS qoidasi faqat SUPERADMIN; yetmasa xato xabari chiqadi.
Yangi xodim turlari **WAITER (Ofitsiant)** va **COOK (Oshpaz)** «Foydalanuvchilar» da yaratiladi — filialga biriktirish shart.
Batafsil: docs/KITCHEN.md (v1), docs/KITCHEN_V2.md (v2).

## Omborchi va aksiyalar — 2026-10-28

`WAREHOUSE` «Aksiyalar» bo'limida endi **to'liq yozadi** (`rw`): yangi aksiya yaratish, mavjudini tahrirlash,
to'xtatish/yoqish — ADMIN va MARKETING kabi. Sabab: aksiyalar ombor/tovar harakati bilan birga yuritiladi va
omborchi ularni o'zi boshqarishi kerak. Tovarlar va katalog unga avvalgidek faqat ko'rish (MXIK bundan mustasno,
pastga qarang). Foydalanuvchi darajasidagi cheklash (`admin_sections`: `ro`/`off`) avvalgidek ustun — kerak bo'lsa
alohida omborchiga aksiyalarni faqat ko'rish yoki yopish mumkin.

## Omborchi va IKPU (MXIK) kodi — 2026-10-05

`WAREHOUSE` tovarlar bo'limida avvalgidek faqat ko'radi, lekin **IKPU (MXIK) kodi va fiskal o'ram kodini yoza oladi**:
tovar sahifasida shu ikki maydon ochiq («IKPU kodini saqlash»), qolgan maydonlar faqat ko'rish (`POST /products/{id}/update`
omborchidan faqat `mxik_code` va `package_code` ni oladi); ro'yxatda «IKPU (MXIK) yo'q» filtri va «IKPU yo'q: N» belgisi;
`/products/mxik-fill` (Tasnif'dan to'ldirish) rejasini u ham qo'llay oladi. Tasnif'ni yuklash (`import-mxik`) va
takliflarni o'rgatish — avvalgidek faqat admin. Bo'lim `admin_sections` bilan yopilgan (off) bo'lsa — bu huquq ham yo'q.
Kod: `apps/retail_admin/di.py` → `can_edit_mxik()`, shablonlarda `mxik_writable`.
Ro'yxatda «IKPU yo'q» belgisi (IKPU huquqi borlarga) dialog ochadi: tovarga eng yaqin Tasnif takliflari va Tasnif
qidiruvi, tanlangan kod `POST /products/{id}/mxik` bilan yoziladi (17 raqam tekshiriladi, o'ram kodi ixtiyoriy),
sahifa filtrlari bilan ro'yxatga qaytadi.

## Yig'uvchi (PICKER) va mobil buyurtmalar — 2026-10-29

Yangi xodim roli **PICKER («Yig'uvchi»)** — magazin xodimi, kassa ilovasida (Android) mijoz buyurtmasini oladi, tovarlarni
rastadan skaner bilan yig'adi va tayyor deb belgilaydi (API: docs/CUSTOMER_MOBILE_API.md 9.4). Admin panelda faqat «Mobil
buyurtmalar»ni ko'radi (ro). «Foydalanuvchilar»da rol sifatida tanlanadi; filialga biriktirish — o'z filiali navbatini ko'rish uchun.
«Mobil buyurtmalar» (`/customer-orders`): yig'uvchi ustuni, buyurtma tafsiloti (`/customer-orders/{id}` — qatorlar: topildi /
qisman / yo'q / o'rniga, yig'ilgan summa), yig'uvchini **bo'shatish** (PICKING → NEW), qabul NEW va PICKED da (PICKED —
yig'ilgan miqdor bilan), rad NEW/PICKING/PICKED da. Yozish huquqi — bo'lim `customer-orders` bo'yicha avvalgidek.

## Alohida mobil ilova — 2026-11-19

Bo'lim `customer-app` (`/retail-admin/customer-app`, «Xizmatlar» guruhida): kompaniyaning o'z nomi bilan chiqadigan mijoz
ilovasi — yoqish / o'chirish, dasturchiga kalit va manzillar, ilova nomi va rangi, yangi mijozni ro'yxatdan o'tkazish
va 1C ga yuborish, do'kon havolalari, ilova orqali kirgan mijozlar (Excel). ADMIN, SUPERADMIN, **MANAGER** — rw;
CEO — ko'radi; boshqa rollarga ko'rinmaydi. Kalitni almashtirish — faqat ADMIN / SUPERADMIN (chiqarilgan ilovalar
ishlamay qoladi; joriy kalitni yozib tasdiqlanadi). Batafsil: docs/CUSTOMER_APP.md.

## Valyuta kurslari — 2026-11-21

Bo'lim `currency` (`/retail-admin/currency`, «Infratuzilma» guruhida): valyutada savdo — amaldagi kurslar, qo'lda kurs
kiritish, filialda yoqish / o'chirish (kurs yuklanmaguncha yoqib bo'lmaydi), valyuta kassalari, kurslar tarixi.
ADMIN, SUPERADMIN — rw; MANAGER, CEO — ko'radi; boshqa rollarga ko'rinmaydi. Filialda yoqish «Filiallar» sahifasidagi
filial menyusida ham bor (u yerda `branches` bo'limi huquqi). Batafsil: docs/MULTI_CURRENCY.md.

## Do'konda tasdiqlash (yangi mijoz) — 2026-11-20

Alohida bo'lim emas — «Telegram bot (mijoz)» va «Alohida mobil ilova» sahifalaridagi umumiy karta (qoida ikkala kanal
uchun bitta): yangi mijoz darhol ochilmaydi, kassa QR kodini skanerlagach ochiladi. Yozish huquqi karta turgan
sahifaning bo'limi bo'yicha (`customer-bot` / `customer-app`): ADMIN, SUPERADMIN, **MANAGER** — rw; CEO — ko'radi.
Bitta filial uchun yoqish / o'chirish «Filiallar» sahifasida ham bor (filial menyusi) — u yerda `branches` bo'limi
huquqi kerak (ADMIN, SUPERADMIN). Batafsil: docs/TELEGRAM_SHOP.md 2a, docs/CUSTOMER_APP.md 2.2a.

## Telegram bot (kuryer) — 2026-10-29

Bo'lim `telegram` (`/retail-admin/telegram`, «Xizmatlar» guruhida): bot tokeni (shifrlangan), ishga tushirish (webhook /
polling), to'xtatish, jonli holat, kuryerlarga bir martalik kod, uzish, sinov xabari, READY buyurtmani qayta taklif qilish.
ADMIN, SUPERADMIN, **MANAGER** — rw; boshqa rollarga ko'rinmaydi. Kuryer — «Foydalanuvchilar»dagi **DELIVERER** xodim.
Batafsil: docs/TELEGRAM_COURIER.md.
