# Valyutada savdo (so'mdan tashqari dollar, yevro …)

Holat: 2026-11-22. Kod: `apps/currency/` (kurslar, filial sozlamasi, valyutadagi narx — `prices.py`), `apps/sale/currency.py`
(sotuv va qaytarishda valyuta), `apps/customer/` (qarz valyuta bo'yicha), admin `apps/retail_admin/currency_pages.py`.
Testlar: `tests/test_multi_currency.py`, `tests/test_price_currency.py`.

**Standart holatda o'chiq.** Filialda yoqilmaguncha — yoki yoqilgan bo'lsa-yu kurs yuklanmagan bo'lsa — hamma narsa
avvalgidek: kassa faqat so'mda ishlaydi, sotuv / to'lov / qaytarish so'rovlari va 1C ga ketadigan ma'lumot o'zgarmagan.

## 1. Qoidalar

| Qoida | Tafsilot |
|---|---|
| Asosiy valyuta | So'm (`UZS`). Kurs — **1 birlik valyuta necha so'm** (`12850.5`), 6 kasrgacha |
| Kurs manbai | 1C (`CURRENCY_RATE`) yoki admin panel → **Valyuta kurslari**. Har kurs tarixda qoladi; amaldagisi — sanasi eng oxirgi (kelajak sanali kurs o'z vaqtida kuchga kiradi) |
| Filial | `branches.currency_sale_enabled` — standart o'chiq. Kassaga «yoqilgan» faqat **belgi yoqilgan VA kurs yuklangan** bo'lsa boradi. Kurs yo'q — xuddi o'chirilgandek; admin panel kursiz yoqishga qo'ymaydi |
| So'mdagi summalar | Mavjud maydonlar (`total_amount`, `price`, `amount`, to'lov `amount` …) **har doim so'mda**. Valyutadagi sotuvda kassa ularni o'z kursi bilan so'mga o'girib yuboradi — hisobotlar, keshbek, fiskal chek va 1C ning eski maydonlari o'zgarmaydi |
| Valyutadagi qiymat | Yonida: `currency`, `currency_rate`, `*_cur` (jami, qator, to'lov). So'mdagi sotuvda bo'sh |
| Kurs kimniki | Kassaniki: sotuv paytidagi kurs sotuvga yoziladi. Server qayta hisoblamaydi va joriy kurs bilan solishtirmaydi — offline sotuv (oxirgi yuklangan kurs bilan) rad etilmaydi; kurs keyin o'zgarsa eski sotuv o'zgarmaydi |
| Qarz | Sotuv valyutasida yuradi: dollarda qarzga sotilsa mijozning **dollar** qarzi oshadi (`customer_balances`), so'm balansiga tegilmaydi. Qarz — faqat aniq `DEBT` qatori (kurs yaxlitlashidan o'zidan-o'zi qarz paydo bo'lmaydi) |
| Aralash to'lov | Har to'lov qatori o'z valyutasi va kursi bilan: dollardagi sotuvga so'm, so'mdagi sotuvga dollar kiritsa bo'ladi |
| Qaytim | O'sha valyutadagi qaytim — avvalgidek to'lov qatoridan ayirib yoziladi. **Boshqa** valyutada berilgan qaytim — alohida manfiy qator (`is_change`): har valyuta kassasining qoldig'i to'g'ri chiqadi |
| Yaxlitlash | Yo'q. Faqat pulning o'z aniqligi: 2 kasr (tiyin / sent) |
| Tahrirlash | Valyuta ishlatilgan sotuv tahrirlanmaydi (`SALE_UPDATE` rad etadi) — bekor qilinadi (storno) va qaytadan sotiladi. Qaytarish va bekor qilish ishlaydi |

## 2. Kurslar

### 2.1. 1C dan — `POST /api/v1/sync/from-1c`, `entity_type: CURRENCY_RATE`

```json
{
  "entity_type": "CURRENCY_RATE",
  "items": [
    {"currency": "USD", "rate": 12850.5, "date": "2026-11-21"},
    {"currency": "EUR", "rate": 14100},
    {"currency": "RUB", "rate": 14200, "multiplier": 100},
    {"currency": "USD", "rate": 12900, "branch_external_id": "F-02"}
  ]
}
```

| Kalit | Majburiy | Tavsif |
|---|---|---|
| `currency` | ha | Valyuta kodi: `USD`, `EUR`, `RUB` … (2–10 belgi, lotin harfi / raqam). `UZS` ga kurs berilmaydi |
| `rate` | ha | 1 birlik valyuta necha so'm; 0 dan katta. Son yoki satr (`"12 850,50"` ham o'qiladi) |
| `multiplier` | yo'q | 1C «kratnost»: kurs shuncha birlik uchun berilgan (100 RUB = 14 200 → `rate: 14200, multiplier: 100` → 142) |
| `date` | yo'q | Qachondan amal qiladi: `YYYY-MM-DD` yoki ISO vaqt. Berilmasa — hozirdan. Kelajak sana — o'sha paytda kuchga kiradi |
| `branch_external_id` / `branch_id` | yo'q | Faqat shu filial uchun. Berilmasa — kompaniyaning hamma filiali (API kalit filialga bog'langan bo'lsa ham) |
| `name` | yo'q | Valyuta nomi (ko'rsatish uchun) |
| `external_id` | yo'q | 1C yozuv kodi — berilsa qayta yuborish shu qatorni yangilaydi |

Qayta yuborish xavfsiz: `external_id` bo'yicha, u bo'lmasa (valyuta, filial, sana) bo'yicha o'sha qator yangilanadi.
Filialning o'z kursi va kompaniya kursi bir vaqtda bo'lsa — **yangirog'i** amal qiladi (teng bo'lsa filialniki).
Sinov rejimi (`?dry_run=1`) qo'llanadi. Xatolar element darajasida (`errors[]`): noto'g'ri kod, `rate ≤ 0`, noto'g'ri sana,
topilmagan filial — qolgan elementlar saqlanadi.

### 2.2. Admin panel

**Infratuzilma → Valyuta kurslari** (`/retail-admin/currency`; SUPERADMIN, ADMIN — yozadi; MANAGER, CEO — ko'radi):
amaldagi kurslar, qo'lda kurs kiritish, filialda yoqish / o'chirish, valyuta kassalari, kurslar tarixi (xato kursni olib
tashlash — yozuv tarixda qoladi). Filialni «Filiallar» sahifasidagi filial menyusidan ham yoqsa bo'ladi.

**Kompaniya darajasi** (2026-12-18): ikkala sahifada ham «Hamma filialda yoqish» / «Hamma filialda o'chirish» —
bir bosishda kompaniyaning hamma filiali (`POST /retail-admin/branches/currency-sale`,
`POST /retail-admin/currency/branches`; `on=1` — yoqish, bo'sh — o'chirish). Qoida filial tugmasiniki bilan bitta
(`service.set_company_flag` → `set_branch_flag`): kursi yuklanmagan filial yoqilmaydi (qolganlari yoqiladi, xabarda nomi
aytiladi), o'chirish har doim mumkin. Sahifalardagi holat filiallardan o'qiladi: «yoqilgan» (hamma filialda) /
«N / M filialda» / «o'chiq». Alohida filial keyin o'z tugmasi bilan o'zgartiriladi.

**Kompaniya tanlovi va «Kompaniyalar» sahifasi** (2026-12-19): kompaniya darajasidagi har yoqish / o'chirish
`companies.currency_sale_enabled` da saqlanadi (`service.set_company_choice`) va **yangi filial shu holatda tug'iladi**
(`apps/branch/models.py`, filial qayerdan yaratilmasin — panel, API, 1C `BRANCH`; standart — o'chiq). SUPERADMIN buni
«Kompaniyalar» sahifasidan ham boshqaradi: qator menyusi «Valyutada savdoni yoqish / o'chirish»
(`POST /retail-admin/companies/{id}/currency-sale`, yonida «N / M») va «Yangi kompaniya» / «Tahrirlash» dialogidagi
tugma (`currency_sale`; tahrirlashda `currency_present` — tugmani bilmaydigan forma holatni o'zgartirmaydi, tugma holati
o'zgargandagina filiallarga qo'llanadi). Filiallari bor, lekin hech birida kurs yo'q kompaniyada yoqish rad etiladi va
tanlov saqlanmaydi; filiali yo'q kompaniyada faqat tanlov saqlanadi. Kassaga boradigan holat baribir filialniki
(`branches.currency_sale_enabled` + yuklangan kurs); alohida filial tugmasi kompaniya tanloviga tegmaydi.

### 2.2a. Markaziy bank kursi (ixtiyoriy manba, 2026-12-19)

Kurs asosan **qo'lda** (yoki 1C dan) kiritiladi. Qo'shimcha manba — O'zbekiston Markaziy bankining rasmiy kursi
(`apps/currency/cbu.py`; «Valyuta kurslari» → «Markaziy bank kursi», yozuvchi rollar):

| Amal | Nima qiladi |
|---|---|
| «Markaziy bankdan hozir yuklash» (`POST /retail-admin/currency/cbu/load`) | Belgilangan valyutalar (`codes`, `more` — «JPY, CHF») kursi **hozirdan** amal qiladi, hamma filialga (kompaniya kursi); valyutadagi narxlar qayta hisoblanadi |
| «Har kuni o'zi yuklansin» (`POST /retail-admin/currency/cbu/auto`) | Ro'yxat `companies.cbu_auto_currencies` da saqlanadi va darhol yuklanadi; `off=1` — o'chiradi. **Standart — o'chiq** |

Avtomatik yuklash (fon vazifa, `CBU_RATES_INTERVAL` sekund — standart 3600, `0` — o'chiq): Markaziy bankning har
**sanasi** kursi bir marta yoziladi (kalit `CBU-<kompaniya>-<valyuta>-<sana>`); shu sana uchun yozuv bor bo'lsa
(administrator olib tashlagan bo'lsa ham) qayta tegilmaydi — keyin qo'lda kiritilgan kurs keyingi sanagacha o'z kuchida.
Ertangi sana e'lon qilingan bo'lsa kurs o'sha kundan amal qiladi. Tarixda manba — «Markaziy bank» (`source = CBU`).
Sayt javob bermasa hech narsa o'zgarmaydi; hech bir kompaniya yoqmagan bo'lsa saytga so'rov ketmaydi; saytga faqat
oddiy `GET` yuboriladi (kompaniya haqida hech narsa). Manzil — `CBU_RATES_URL` (standart — rasmiy JSON). Dunyo
valyutalari ro'yxati (`money.WORLD`, Markaziy bank kurs beradigan 74 valyuta, nomi bilan) — «Boshqa kod» maydonlarida
tanlov uchun; kod baribir erkin. Testlar `tests/test_currency_cbu.py`, `tests/test_company_currency.py`.

### 2.3. Kassaga — `GET /api/v1/sync/catalog` → `settings.currency_sale`

```json
"currency_sale": {
  "enabled": true, "base": "UZS",
  "rates": [{"currency": "USD", "rate": "12850.5", "name": "AQSh dollari", "symbol": "$", "valid_from": "2026-11-21T09:00:00"}]
}
```

`enabled: false` (yoki kalit yo'q / `null`) — kassa faqat so'mda ishlaydi. Kassa kurslarni o'zida saqlaydi va internet
yo'q paytda oxirgi yuklangani bilan sotadi.

## 3. Kassa valyutasi (ixtiyoriy)

`cashboxes.currency` — `USD`, `EUR` …; bo'sh — belgilanmagan (so'm, avvalgidek). 1C dan `CASHBOX` ichida `currency` bilan
keladi yoki admin panelda (**Valyuta kurslari → Valyuta kassalari**) belgilanadi. `GET /api/v1/cashboxes/` javobida
`currency` bor. Kassa dasturi valyutadagi pulni FAQAT shu valyuta belgilangan kassalarga yozadi (har biri o'z nomi bilan
alohida maydon); belgilangan kassa bo'lmasa — valyutadagi pul olinmaydi (so'mda olinadi, kassa sababini aytadi), so'm
kassasiga ham, umumiy «USD» ga ham yozilmaydi. Server to'lov valyutasi bilan kassa valyutasini solishtirib rad etmaydi
(offline sotuv yo'qolmasin).

## 4. Sotuv — `POST /api/v1/sync/pos` (`sales[]`) va `POST /api/v1/sales/`

Hamma yangi maydon **ixtiyoriy**. Yubormagan (eski) kassa uchun hech narsa o'zgarmaydi.

| Qayerda | Maydon | Tavsif |
|---|---|---|
| sotuv | `currency` | Sotuv valyutasi (kassir savatni shu valyutaga o'tkazgan). Berilmasa — so'm |
| sotuv | `currency_rate` | Sotuv kursi. So'mdan boshqa valyutada **majburiy** |
| sotuv | `total_amount_cur` | Jami sotuv valyutasida (berilmasa `total_amount / currency_rate`) |
| sotuv | `change[]` | Boshqa valyutada berilgan qaytim: `amount` (so'mda, musbat), `currency`, `currency_rate`, `amount_cur`, `cashbox_id`, `payment_type` (odatda `CASH`) |
| `items[]` | `price_cur`, `amount_cur` | Narx va qator summasi sotuv valyutasida |
| `payments[]` | `currency`, `currency_rate`, `amount_cur` | Shu qator qaysi valyutada to'landi. Berilmasa — so'm; `DEBT` qatorida — sotuv valyutasi |

Misol — savat dollarda ($100), mijoz $60 va 128 500 so'm berdi, $30 qarzga:

```json
{
  "external_id": "S-1788933224242-9", "customer_id": 17, "cashbox_id": 1,
  "currency": "USD", "currency_rate": 12850, "total_amount_cur": 100.00,
  "total_amount": 1285000, "discount_amount": 0, "debt_due_date": "2026-12-01",
  "items": [{"product_id": 5, "quantity": 10, "price": 128500, "amount": 1285000, "price_cur": 10, "amount_cur": 100.00}],
  "payments": [
    {"payment_type": "CASH", "amount": 771000, "cashbox_id": 2, "currency": "USD", "currency_rate": 12850, "amount_cur": 60},
    {"payment_type": "CASH", "amount": 128500, "cashbox_id": 1},
    {"payment_type": "DEBT", "amount": 385500, "amount_cur": 30}
  ]
}
```

Natija: mijozning **dollar** qarzi +30 (so'm balansi o'zgarmaydi); `sales.total_amount` = 1 285 000 (hisobotlar uchun).

Misol — so'mdagi sotuv (1 000 000), mijoz $100 berdi, qaytim so'mda:

```json
{
  "total_amount": 1000000, "cash_received": 1285000, "change_amount": 285000,
  "payments": [{"payment_type": "CASH", "amount": 1285000, "cashbox_id": 2, "currency": "USD", "currency_rate": 12850, "amount_cur": 100}],
  "change": [{"amount": 285000, "cashbox_id": 1}]
}
```

Server ikki qator saqlaydi: dollar kassasiga `+1 285 000` (100 USD) va so'm kassasidan `−285 000` (`is_change: true`).

Xatolar (sotuv yozilmaydi): `400 CURRENCY_INVALID` — valyuta kodi noto'g'ri; `400 CURRENCY_RATE_REQUIRED` — so'mdan boshqa
valyutada kurs berilmagan. Filialda valyutada savdo keyin o'chirilgan bo'lsa ham kelgan sotuv **qabul qilinadi** (pul
olingan — offline navbat tiqilib qolmasin).

Javoblarda (`SaleResponse`, `GET /sales/…`, `GET /branch-data/{kod}/sales`): `currency`, `currency_rate`,
`total_amount_cur`; `items[].price_cur`, `amount_cur`; `payments[].currency`, `currency_rate`, `amount_cur`, `is_change`.
So'mdagi sotuvda — `UZS`, `1`, `null`, `false`.

## 5. Qaytarish — `returns[]` / `POST /api/v1/returns/`

Qaytarish valyutasi va kursi — **asl sotuvniki** (server sotuvdan oladi; boshqa `currency` yuborilsa 400).

| Maydon | Tavsif |
|---|---|
| `total_amount_cur` | Qaytarilgan jami sotuv valyutasida (berilmasa `total_amount / sotuv kursi`) |
| `debt_amount_cur` | Qarzdan ayiriladigan qism sotuv valyutasida (mijozning shu valyutadagi qarzidan oshmasin) |
| `items[].price_cur`, `amount_cur` | Qator summalari sotuv valyutasida |
| `payments[].currency`, `currency_rate`, `amount_cur` | Pul qaysi valyutada qaytarildi (har qatorda o'z kursi) |

Eski kassa (bu maydonlarsiz) valyutadagi sotuvni qaytarsa — avvalgidek avtomatik rejim: shu sotuvdan qolgan qarz (sotuv
valyutasida) yopiladi, pul qatori shunga qisqaradi. So'mdagi yig'indi tekshiruvida kurs aniqligi uchun kichik farqqa ruxsat
bor (har valyutadagi qatorga yarim sent). Bekor qilish (storno) qarzni o'sha valyutada qaytaradi; javobda
`currency`, `customer_debt_reversed_cur` / `customer_debt_restored_cur`.

## 6. Qarz va uni undirish

- Mijozning har valyutadagi balansi alohida: so'm — `customers.balance`, boshqalari — `customer_balances`
  (`GET /customers/…` javobidagi `balances[]`).
- Ochiq qarzlar (`apps/customer/debt_due.py`, «Qarz muddatlari», mijoz sahifasi, Telegram bot) har valyutada alohida
  hisoblanadi; har qatorda `currency`. Yig'indida `sum` — faqat so'm, boshqa valyutalar `by_currency` da.
- Undirish — `POST /api/v1/customers/transactions` (`transaction_type: PAYMENT`): `currency` — qarz valyutasi, `amount` —
  qarz qancha kamayadi (shu valyutada; qolgan qarzdan oshmaydi — 409 `DEBT_EXCEEDED`). Qarz **boshqa valyutada**
  to'lansa qo'shimcha: `received_currency`, `received_amount`, `received_rate` — kassaga amalda tushgan pul.
  Masalan dollar qarzi so'mda: `{"amount": 20, "currency": "USD", "received_currency": "UZS", "received_amount": 257000, "received_rate": 12850}`.

## 7. 1C ga (TezSavdo → 1C)

Valyuta maydonlari **faqat valyuta ishlatilgan** hujjatda qo'shiladi — oddiy (so'mdagi) sotuv, qaytarish va to'lovning
payload'i aynan avvalgidek.

| Hujjat | Qo'shiladigan maydonlar |
|---|---|
| `SALE` | `currency`, `currency_rate`; valyutadagi sotuvda `total_amount_cur`; `items[].price_cur`, `amount_cur`; `payments[]` ning har qatorida `currency`, `currency_rate`, `amount_cur`, `is_change` (boshqa valyutadagi qaytim — manfiy `amount`) |
| `RETURN` | `currency`, `currency_rate`; valyutadagi sotuvda `total_amount_cur`, `debt_amount_cur`; `items[].price_cur`, `amount_cur`; `payments[].currency`, `currency_rate`, `amount_cur` |
| `PAYMENT` | `currency` avvaldan bor; boshqa valyutada to'langanda `received_currency`, `received_amount`, `received_rate` |

Mavjud maydonlar (`total_amount`, `amount` …) so'mda qoladi — 1C dagi hozirgi qabul qilish ishlayveradi; valyutani
hisobga olish uchun 1C yangi maydonlarni o'qiydi. Tortib olish (`GET /branch-data/{kod}/sales|returns|payments`)
javoblarida ham shu maydonlar bor (so'mda — `UZS` / `1` / `null`).

## 8. Hisobotlar

Hammasi so'mda (valyutadagi sotuv — sotuv kursi bilan). Smena hisobotida (X / Z) valyutada pul tushgan bo'lsa
`extra.by_currency` qo'shiladi: kassa × valyuta bo'yicha shu valyutadagi sof summa (boshqa valyutadagi qaytim ayirilgan) —
kassir valyuta kassasini shunga solishtiradi. Cheklar ro'yxatida valyutadagi to'lov qatorida `currency`, `amount_cur`.

## 9. Jadvallar

| Jadval | Ustunlar |
|---|---|
| `currency_rates` (yangi) | `company_id`, `branch_id` (bo'sh — hamma filial), `currency`, `rate`, `valid_from`, `name`, `external_id`, `source` (1C / ADMIN), `created_by` |
| `branches` | `currency_sale_enabled` |
| `cashboxes` | `currency` |
| `sales` | `currency`, `currency_rate`, `total_amount_cur` |
| `sale_items` | `price_cur`, `amount_cur` |
| `payments` | `currency`, `currency_rate`, `amount_cur`, `is_change` |
| `sale_returns` | `currency`, `currency_rate`, `total_amount_cur`, `debt_amount_cur` |
| `sale_return_items` | `price_cur`, `amount_cur` |
| `return_payments` | `currency`, `currency_rate`, `amount_cur` |
| `customer_transactions` | `received_currency`, `received_amount`, `received_rate` |
| `prices` | `price_cur`, `price_currency`, `currency_rate` — valyutadagi narx (11-bo'lim) |
| `companies` | `price_round` — valyutadagi narxni so'mga o'girishda yaxlitlash qadami |
| `stock_lots` | `cost_cur`, `cost_currency`, `currency_rate` — valyutadagi tannarx (12-bo'lim) |

Migratsiya `ak0c6d7e8f9a` — hammasi qo'shimcha va standart qiymatli (mavjud qatorlar: `UZS` / `1` / bo'sh). Valyutadagi
narx — `aq6c2d3e4f5a` (mavjud narxlar so'mda qoladi, yangi ustunlar bo'sh). Valyutadagi tannarx — `nm6d7e8f9a0b`.

## 10. Kassa dasturi (NaqdSavdoMobile, `oziq-ovqat`)

Faqat `settings.currency_sale.enabled = true` bo'lganda ko'rinadi; aks holda kassa avvalgidek.

- **Savatdagi valyuta menyusi:** savat tepasida — mijoz tablari va qidiruv qatorining o'ng chetida (telefonda va vitrina
  savatida mijoz tablari yonida) kichik tugma (joriy valyuta belgisi va kodi; so'mdan boshqa valyutada rangli). Bosilsa
  menyu: har valyuta — belgisi, nomi, kursi (1 kundan eski kurs qizil, sanasi maslahat oynasida) va savat shu valyutada
  qancha bo'lishi, joriysi belgilangan. Yon panel va jami kartasida faqat summalar. Tanlansa savat qatorlari
  (summa valyutada, yonida so'm) va jami (valyutada, ostida so'm) shu valyutaga o'tadi. To'lov oynasida ham shu menyu
  («To'lov valyutasi»; har valyuta yonida uni qabul qiladigan kassalar soni yoki qizil «kassa yo'q»). To'lov oynasidagi
  tanlov bilan
  BITTA holat (`TillCurrency` ↔ `SellerController.saleCurrency`): qaysi biri bosilsa ham ikkalasi birga o'zgaradi, to'lov
  oynasi ochiq bo'lsa maydonlari darhol qayta taqsimlanadi. Kurs sinxronda yo'qolsa savat yana so'mda.
- **To'lov oynasi:** valyuta tanlansa — jami shu valyutada, ostida so'm va kurs (offline kassa oxirgi kurs bilan sotadi;
  1 kundan eski kurs qizil, ogohlantirish belgisi bilan, sana — maslahat oynasida). Valyutada FAQAT shu valyuta
  kassalari ko'rinadi (`cashboxes.currency`, 3-bo'lim) — har biri o'z nomi bilan (masalan «NAQD DOLLAR», «KARTA DOLLAR»),
  sentlar bilan, pul aynan o'sha kassaga yoziladi; birinchisi qoldiqni oladi, «qolgani» tugmasi kassalar orasida
  ko'chadi, kursor birinchisida. So'm kassalari «So'mda ham olish» ortida (pul kiritilgan bo'lsa ochiq turadi) —
  dollardagi savatga so'm ham kiritiladi. Shu valyutada kassa yo'q bo'lsa — ogohlantirish, pul so'm kassasida olinadi.
  Kompyuterdagi pastki panelda valyuta menyusi «Ko'p usulda to'lov» kartasi sarlavhasidagi kichik tugma (valyuta qancha
  bo'lsa ham joy olmaydi), telefonda — tasma bo'ylab; «To'lanishi kerak» kartasida To'landi /
  Qarz / Qaytim ikkala valyutada. Telefonda valyuta kassalari tanlov ostida, pastda to'langan va qaytim ikkala valyutada.
  Qolgan summani aniq yopgan valyuta maydonlari so'mda ham aynan qoldiqqa teng olinadi (kurs yaxlitlashidan qarz
  qolmaydi). Kam berilsa — qarz valyutada ko'rinadi.
- **Qaytim:** so'mda yoki savat valyutasida (kassir tanlaydi). Dollar to'lovidan so'mda qaytim — so'm kassasidan alohida
  qator (`change[]`), dollarda qaytim — naqd dollar qatoridan ayiriladi (karta qatoridan emas).
- **Valyuta kassasi:** `cashboxes.currency` belgilangan kassa faqat o'z valyutasini oladi (so'm maydonlari orasida yo'q).
  Kassa dasturi kassalar ro'yxatini to'liq oladi (`?limit=1000`; standart sahifa 100 ta).
- **Chek:** jami valyutada, kurs, olingan valyuta, qaytim va qarz valyutada.
- **Mijozlar:** valyutadagi qarz katalog bilan keladi (`customers[].balances`), ro'yxatda ko'rinadi; «qarz to'lash»
  oynasi qarz valyutasini tanlaydi — shu valyutada yoki so'mda (kassa kursi bilan, `received_*`). Pul tushadigan kassa
  pulga qarab: dollar — dollar kassasiga, so'm — so'm kassasiga; dollar kassasi bo'lmasa dollarda qabul qilinmaydi.
- Mahalliy bazada sotuvning valyuta ma'lumoti bitta JSON ustunda (`LocalSales.currencyData`), mijozniki —
  `CatalogCustomers.balances`.

## 11. Valyutadagi narx (1C `PRICE`, admin panel)

Narxni so'mdan boshqa valyutada ham yuklash mumkin. Hozirgi holat o'zgarmagan: so'mda yuborilgan narx (kalitsiz,
`"UZS"`, `"сум"`, `"so'm"`, `"860"`) aynan avvalgidek yoziladi. Kod — `apps/currency/prices.py`.

```json
{
  "entity_type": "PRICE",
  "items": [
    {"product_external_id": "1C-P-100", "price": 10, "currency": "USD"},
    {"product_external_id": "1C-P-200", "branch_external_id": "F-02", "price": 9.5, "currency": "EUR"},
    {"product_external_id": "1C-P-300", "price": 15000}
  ]
}
```

| Qoida | Tafsilot |
|---|---|
| So'mdagi narx | `price` (va kassa, MXManager etiketkasi, mijoz ilovasi, oshxona, hisobotlar o'qiydigan hamma joy) **har doim so'mda**: `10 × kurs`. `currency` — shu so'mdagi narxning valyutasi (`UZS`). Kassa va MXManager kontrakti o'zgarmagan |
| Asl narx | Yonida: `price_cur` (10), `price_currency` (`USD`), `currency_rate` (o'girilgan kurs). So'mdagi narxda — `null` |
| Qaysi kurs | Narx qatorining o'z doirasidan: **filial narxi** — shu filialning amaldagi kursi (filialniki yoki kompaniyaniki, yangirog'i — kassa ham aynan shu kursni oladi); **kompaniya narxi** (`branch_id: 0`) — kompaniya kursi (filialsiz). Umumiy (kompaniyasiz) narx faqat so'mda (`CURRENCY_NEEDS_COMPANY`) |
| Kurs yo'q | Narx **yozilmaydi** — element xatosi `CURRENCY_RATE_MISSING` (10 dollarlik tovar 10 so'mga sotilib ketmasin). Qolgan elementlar saqlanadi. Noto'g'ri kod — `INVALID_VALUE` |
| Yaxlitlash | So'mga o'girilgan narx kompaniya qadamigacha yaxlitlanadi (yarmi yuqoriga): 1 (standart, butun so'm), 10, 50, 100, 500, 1000 so'm — admin «Valyuta kurslari» → «Valyutadagi narxlar». Musbat narx 0 ga yaxlitlanmaydi |
| Kurs o'zgarsa | So'mdagi narx o'zi qayta hisoblanadi: kurs yozilganda (1C `CURRENCY_RATE`, admin panel, kursni olib tashlash, yaxlitlash o'zgarganda) — o'sha tranzaksiyada; kelajak sanali kurs kuchga kirganda — fon vazifa (`apps/currency/price_worker.py`, `PRICE_RATE_INTERVAL`, standart 120 s). So'mdagi narxi o'zgargan tovar «touch» qilinadi — kassa / MXManager deltasi, jonli hodisa, shtrix-kod keshi |
| Kurs qolmasa | Valyutaning amaldagi kursi olib tashlanib boshqasi qolmasa narx oxirgi so'mdagi qiymatida qoladi (sotuv to'xtamaydi); admin sahifasi buni qizil bilan ko'rsatadi |
| So'mga qaytarish | Shu tovarga keyin so'mda narx yuborilsa (1C, admin, MX Food) valyuta belgilari tozalanadi — kurs o'zgarishi unga endi tegmaydi |
| Sinov rejimi | `?dry_run=1` qo'llanadi (narx ham, qayta hisoblash ham bir sessiyada) |

Narx javoblarida (`/sync/catalog` → `products[].prices[]`, `GET /products`, `GET /products/prices`,
`GET /branch-data/{kod}/prices`) yangi maydonlar:

```json
{"id": 94, "product_id": 1, "branch_id": null, "price": "128505.00", "currency": "UZS",
 "price_cur": "10.000000", "price_currency": "USD", "currency_rate": "12850.500000", "scale_plu": null}
```

**Kassa.** So'mdagi narx serverda hisoblangan — kassa avvalgidek `price` ni oladi: savat so'mda bo'lsa narx so'mda,
valyutada savdo yoqilgan filialda kassir savatni dollarga o'tkazsa `price / kurs` — dollardagi narxning o'zi (standart
yaxlitlashda sentigacha aniq: 10.00 USD → 128 505 so'm → 10.00 USD). Katta yaxlitlash qadami (500 / 1000 so'm) bilan
dollardagi ko'rinish bir necha sentga farq qilishi mumkin. Kassa pul hisobi o'zgarmagan; asl narx faqat ko'rsatish
uchun saqlanadi (`CatalogPrices.priceCur` / `priceCurrency`, `Product.foreignPriceLabel`): qidiruv natijasida so'mdagi
narx ostida «10.00 USD», tovar ma'lumoti oynasida «Valyutadagi narx (1C)». Eski kassa yangi maydonlarni e'tiborsiz
qoldiradi va baribir to'g'ri (so'mdagi) narx bilan sotadi. MXManager etiketkasi ham so'mdagi narxni chiqaradi.

**Admin panel.** «Valyuta kurslari» → «Valyutadagi narxlar»: har valyuta bo'yicha tovarlar va narxlar soni, kompaniya
kursi, kursi qolmagan narxlar, yaxlitlash qadami, «Hozir qayta hisoblash». Tovar kartasida narx yonida asl narx
(«10.00 USD», kurs — maslahat oynasida) va narx formasida «Narx valyutasi» (kursi yuklangan valyutalar; so'm — standart).
«Tovarlar» ro'yxatida so'mdagi narx, asl narx — maslahat oynasida.

**Xodim API.** `POST /api/v1/products/prices` — `currency` xuddi shu qoida bilan: kurs yo'q — 400 `CURRENCY_RATE_MISSING`,
noto'g'ri kod — 400 `CURRENCY_INVALID`. Oshxona v2 (`PUT /kitchen/v2/catalog/products/{id}/price`) — faqat so'mda
(avvalgidek); yozilganda valyuta belgilari tozalanadi.

## 12. Valyutadagi tannarx (1C `STOCK`, gibrid rejim)

Partiya (FIFO) hisobi yoqilgan kompaniyada (gibrid rejim — `docs/1C_RETAIL_API.md` 2.6.0) 1C qoldiq elementida
tannarxni boshqa valyutada ham yuboradi: `cost_price` yoniga `currency`.

```json
{"entity_type": "STOCK", "items": [
  {"product_external_id": "1C-P-300", "warehouse_external_id": "1C-WH-01", "document_id": "ПН-000125",
   "quantity": 24, "cost_price": "7.5", "currency": "USD", "received_at": "2026-12-18"}
]}
```

- **Partiya tannarxi baribir so'mda** (`stock_lots.cost_price`) — sotuv tannarxi (`sale_items.cost_price`) va hisobotlar
  o'zgarmaydi. Asl qiymat yonida: `cost_cur` (7.5), `cost_currency` (USD), `currency_rate` (12 800).
- **Kurs — kirim kunidagi**: `received_at` kuni oxirigacha (lekin hozirdan kech emas) kuchga kirgan eng oxirgi kurs;
  `received_at` berilmasa — bugungi. Doira narxdagidek: ombor filialining kursi, bo'lmasa kompaniya kursi
  (`sync.services._CostRates`). So'mdagi tannarx 4 kasrgacha (`cost_price` ustuni aniqligi), narxdagi yaxlitlash qadami
  (`price_round`) bu yerda QO'LLANMAYDI.
- **Kurs o'zgarsa partiya tannarxi qayta hisoblanmaydi** (narxdan farqi: sotuv narxi «hozirgi» qiymat, tannarx esa
  bo'lib o'tgan xarid) — `prices.reprice` partiyalarga tegmaydi.
- **Kurs yuklanmagan sana — element yozilmaydi** (`CURRENCY_RATE_MISSING`; bu tekshiruvni yumshatma — 7,5 dollarlik
  tovar 7,5 so'mlik bo'lib qolmasin). Noto'g'ri kod — `INVALID_VALUE`.
- `currency` faqat `cost_price` bilan ma'noli (tannarxsiz kelsa e'tiborga olinmaydi); bo'sh / `UZS` / `сум` — so'm,
  avvalgidek. Hujjat qayta yuborilsa / `PATCH` — partiyaning asl valyutasi ham tuzatiladi; so'mda tuzatilsa tozalanadi.
  Hujjat miqdori maydonsiz oshirilsa qo'shilgan qism hujjat partiyasining narxi va valyutasini oladi.
- Suratda (`document_id` siz) — oshgan qism va tannarxi noma'lum (0) partiyalar shu narx bilan (valyutasi bilan).
- «1C boshqaradi» rejimida `currency` ham saqlanmaydi, kurs talab qilinmaydi (`warnings[]`).
- Ombordan omborga ko'chirishda yangi partiyaga faqat so'mdagi tannarx o'tadi (asl valyuta belgisi ko'chmaydi).

**Qayerda ko'rinadi.** Sotuv sahifasi (`/retail-admin/sales/{id}`) — har tovar qatori ostida «Kirim izi»
(`apps/retail_admin/sale_trail.py`): qaysi partiyadan necha dona, kirim sanasi / hujjati, asl narx × kirim kunidagi
kurs, yonida SOTUV kunidagi kurs (kurslar tarixidan — `current_rates(at=sotuv vaqti)`) va shu kursdagi tannarx,
qator foydasi. Faqat o'qish; so'mda kelgan partiyada kurs qatori yo'q.

Testlar `tests/test_stock_lot_1c.py`.
