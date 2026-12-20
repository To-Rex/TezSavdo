# MX Food — backend B01–B03 tuzatish talabi

Sana: 2026-11-06

## Maqsad va chegara

MX Food Flutter integratsiyasida aniqlangan qarz undirish, to‘lov hisoblari va sotuvga pul taqsimlash muammolarini tuzatish.

Ushbu hujjat foydalanuvchining B01–B03 tuzatishlarini backendchiga topshirish haqidagi eng so‘nggi so‘roviga asoslangan. Oldin B01/B02ni majburiy emas deb muhokama qilingan qarordan keyin uchala band uchun ham tuzatish so‘raldi.

- Mavjud NaqdSavdoMobile va web clientlarining request/response shakllarini buzmaslik.
- Kerak bo‘lsa additive maydon yoki yangi v2 route ishlatish.
- Flutter hisoblagan jami yoki clientdagi tekshiruv server tekshiruvini almashtirmaydi.
- Pul aniq Decimal(2), miqdor tegishli aniq kasr bilan; float ishlatilmasin.
- Yangi smena modeli yoki yangi shift_id talab qilinmaydi. Mavjud sotuv nuqtasi/smena tartibi saqlanadi.
- Printer avtomatik SENDING recovery ushbu topshiriqqa kirmaydi.
- Quyidagi fayl manzillari oldingi lokal kod auditidagi yo‘nalishlar; satr raqamlari va kod yangilangan bo‘lishi mumkin. Avval joriy holatda qayta tasdiqlang, mavjud to‘g‘ri yechimni takror yozmang.

## B01 — qarzdan ortiq PAYMENT yozilishini cheklash

### Muammo

Oldingi auditda `POST /customers/transactions` orqali PAYMENT mijoz balansiga qo‘shilardi, ammo undirilayotgan summa qolgan qarzdan oshmasligi serverda tekshirilmagan edi.

Tekshirish yo‘nalishlari:
- `apps/customer/routes.py` — transaction yaratish route’i;
- `apps/customer/services.py` — `record_customer_transaction`, balance update;
- shu servisni chaqiradigan web/admin va boshqa payment yo‘llari.

### Talab

Qarz undirish avans yaratmasin:
- qarz 100 000.00, to‘lov 60 000.00 → qabul; qarz 40 000.00;
- qarz 100 000.00, to‘lov 100 000.00 → qabul; qarz 0.00;
- qarz 100 000.00, to‘lov 100 000.01 → rad;
- qarz 0.00 yoki mijozning musbat krediti bor → qarz undirish rad;
- nol/manfiy undirish rad.

Balansning amaldagi ishora qoidasini hujjatlashtiring. Agar manfiy balans qarz bo‘lsa, shu valyuta uchun outstanding = max(-balance, 0). Multivalyuta mavjud bo‘lsa boshqa valyuta qarzini UZS to‘loviga qo‘shmang.

### Atomarlik va idempotency

1. Permission, tenant, mijoz, filial va hisob scope’ini tekshiring.
2. Shu key bilan avval bajarilgan bir xil so‘rov bo‘lsa, mavjud natijani qaytaring. Yangi balans kam bo‘lgani uchun muvaffaqiyatli replay’ni rad etmang.
3. Yangi amal uchun tegishli mijoz/balans qatorini lock ostida qayta o‘qing.
4. Summani joriy qarz bilan solishtiring.
5. PAYMENT, balans, audit, tegishli outbox/sync va idempotent natija bitta transactionda yozilsin.

Parallel misol: qarz 100 000.00, ikki xil key bilan 70 000.00 va 60 000.00 bir paytda keladi. Faqat bittasi qabul qilinishi, ikkinchisi yangilangan qarz asosida rad etilishi kerak. Ikkalasi qabul qilinib avans hosil bo‘lmasin.

Muhim: bu tekshiruvni umumiy balance servisiga ko‘r-ko‘rona qo‘shib, sotuvning ichki boshlang‘ich POS to‘lovi yoki boshqa buxgalteriya amallarini buzmang. Qarz undirish semantikasi aniq ajratilsin; web/admin orqali shu undirishni chetlab o‘tish mumkin bo‘lmasin.

### Xato kontrakti

Amaldagi error envelope saqlansin. Mos kod bo‘lmasa tavsiya:
- `DEBT_EXCEEDED` — 409;
- `NO_OUTSTANDING_DEBT` — 409;
- `AMOUNT_INVALID` — 422.

Misol (tavsiya, mavjud envelope’ga moslang):

```json
{
  "error": {
    "code": "DEBT_EXCEEDED",
    "message": "To‘lov qolgan qarzdan katta.",
    "details": {
      "outstanding_debt": "100000.00",
      "requested_amount": "100000.01",
      "currency": "UZS"
    }
  }
}
```

### Qabul testlari

- Yuqoridagi beshta summa holati, jumladan 0.25 kabi kasr.
- Ikki xil key bilan parallel over-collection.
- Bir xil key + bir xil body: faqat bitta PAYMENT, avvalgi javob.
- Bir xil key + boshqa body: konflikt, yangi yozuv yo‘q.
- Yozuv commit bo‘lib javob yo‘qolishi → by-key orqali aynan shu natija.
- Rad etilganda balans, ledger, audit/sync moliyaviy yozuvlari qisman qolmasligi.
- Boshqa tenant/filial/valyuta va ruxsatsiz akkaunt.

## B02 — aniq to‘lov hisobi, noma’lum turni CASH deb olmaslik

### Biznes talabi

MX Food foydalanuvchisi uch variantdan tanlaydi: **Naqd, Uzcard, Humo**.

Bu uchta majburiy yangi backend enum degani emas:
- Naqd — `CASH` turidagi aniq hisob ID;
- Uzcard — `CARD` turidagi alohida hisob ID;
- Humo — `CARD` turidagi boshqa hisob ID.

Hisob IDlari hardcode qilinmasin; ro‘yxat serverdan olinadi. Uzcard/Humo nomini parsing qilib hisob turi taxmin qilinmasin. Hisob nomi o‘zgarsa ham identifikatsiya yo‘qolmasin.

Mavjud boshqa clientlarga kerak bo‘lgan TRANSFER/OTHER enumlarini global o‘chirib tashlamang. MX Food uchun mos hisoblar server konfiguratsiyasi yoki orqaga mos metadata orqali aniq ajratilsin. Client qaysi maydonga tayanishini hujjatlashtiring.

### Oldingi auditdagi muammo

`apps/kitchen/v2/debt_ledger.py` ichida:
- `DEFAULT_ACCOUNT_TYPE = "CASH"`;
- `Collection.account()` noma’lum payment type’ni CASHga aylantiradi;
- cashbox yo‘q bo‘lsa sotuvning default cashbox’iga biriktirishi mumkin.

Bu haqiqiy pul qaysi hisobga tushganini taxmin qiladi va refund limitini noto‘g‘ri hisobga ko‘chirishi mumkin.

### Talab

Yangi undirish va tegishli pul to‘lovlarida:
- cashbox_id majburiy, mavjud va faol;
- tenant/filial/sotuv nuqtasi scope’i mos;
- umumiy company hisobiga ruxsat bo‘lsa bu alohida aniq policy bilan;
- canonical payment type serverdagi hisobdan olinadi;
- request payment_type ham yuborsa, hisob turi bilan mosligi tekshiriladi;
- CARD hisobiga CASH deb yuborish rad etiladi;
- noma’lum type yoki yo‘q hisob jim CASH/default hisobga aylanmaydi.

### Legacy yozuvlar

Eski tarixni o‘chirmang va dalilsiz yangi hisobga ko‘chirmang.

- Noma’lum account/type alohida UNKNOWN/unattributed holatda hisobga olinsin.
- Umumiy summa yo‘qolmasin: known + unattributed yig‘indisi asl summaga teng bo‘lsin.
- Noma’lum collection boshqa hisobning refundable cap’ini oshirmasin.
- Ishonchli mapping manbasi mavjud bo‘lsa, boshqariladigan/auditli backfill rejasi bering.
- Hisobot noma’lum qismini nol yoki Naqd deb yashirmasin.
- Legacy UNKNOWN yozuvdan refund qilish bo‘yicha aniq manual resolution qoidasi bo‘lsin.

Tavsiya xato kodlari: `PAYMENT_ACCOUNT_REQUIRED`, `PAYMENT_ACCOUNT_INACTIVE`, `PAYMENT_ACCOUNT_TYPE_UNKNOWN`, `PAYMENT_TYPE_MISMATCH`. Mavjud kodlar bo‘lsa ularni saqlab, HTTP statuslari bilan hujjatlashtiring. Foreign-object javoblari amaldagi scope/404 qoidasiga mos bo‘lsin.

### Qabul testlari

- Naqd, Uzcard, Humo uchta alohida hisob orqali to‘lov va hisobot.
- Hisob nomi o‘zgarsa tur/ID bo‘yicha ishlash saqlanishi.
- CARD hisob + CASH request rad etilishi.
- Yo‘q/nofaol/boshqa tenant yoki filial hisobi.
- Legacy payment_type=null va cashbox_id=null.
- Noma’lum collection CASH/default hisob refund limitini oshirmasligi.
- Eski NaqdSavdoMobile/web clientlarining qonuniy to‘lovlari regressiyasi.

## B03 — legacy avans va boshlang‘ich POS to‘lov allocation’i

### Muammo

Oldingi auditda `apps/kitchen/v2/debt_ledger.py` replay yo‘lida:
1. SALE to‘liq summasi `issued`ga qo‘shiladi.
2. `absorb_pool()` oldindan mavjud pulni shu to‘liq summaga taqsimlaydi.
3. Boshlang‘ich `POS to'lov` PAYMENT keyin `issued`dan ayriladi.

Natijada oldindan ajratilgan pulning ortiqcha qismi poolga qaytmay qolishi mumkin. Bu mijozning asosiy balance maydoni albatta buzilgan degani emas; per-sale allocation, refund account cap va hisobot taqsimoti noto‘g‘ri bo‘lishi mumkin.

### Aniq misol

| Amal | Summa |
|---|---:|
| Oldindan Naqd hisobiga kelgan pul | 100 000.00 |
| Yangi sotuv jami | 100 000.00 |
| Shu sotuvda Uzcard orqali yangi POS to‘lov | 60 000.00 |
| Oldingi puldan sotuvga kerakli qism | 40 000.00 |
| Keyingi sotuv uchun qolishi kerak bo‘lgan oldingi pul | **60 000.00** |

To‘g‘ri taqsimot:
- joriy sotuv: Uzcard POS 60 000.00 + oldingi Naqd collection 40 000.00;
- Naqd pool: 60 000.00;
- shu sotuvning qolgan qarzi: 0.00;
- shu sotuvga jami ishlatilgan pul: 100 000.00, 160 000.00 emas.

Keyingi sotuv 60 000.00 va yangi to‘lovsiz bo‘lsa, qolgan pool shu sotuvni qoplay olishi kerak. Original collection manbasi, vaqti va hisob identifikatsiyasi saqlansin.

### Tuzatish talabi

- Boshlang‘ich POS to‘lovi va sotuvning sof qarzi pool allocation’dan oldin to‘g‘ri hisobga olinsin yoki ortiqcha allocation original manbaga qaytarilsin.
- Algoritmni mavjud ledger/refund semantikasiga mos tanlang; clientda kompensatsion hisob qilmang.
- Dastlabki POS to‘lovi collection sifatida yana hisoblanmasin.
- Pool, per-sale allocation va credit o‘rtasida pul yo‘qolmasin/ko‘paymasin.
- Manfiy outstanding yoki cap hosil bo‘lmasin.
- Refund cap hisob ID + turi bo‘yicha haqiqiy net to‘lovdan oshmasin.
- Qaytarish/reversal bir xil collection’ni ikki marta ozod qilmasin yoki qaytarmasin.
- Historical `until`/davr chegaralari bilan ishlash tekshirilsin: kelajakdagi to‘lovni oldingi hisobotga qo‘shmang.
- Teng vaqtli SALE/PAYMENT yozuvlari uchun deterministic tartib va semantika bo‘lsin.

B01 kelajakdagi avansni bloklashi eski avans ma’lumotlarini tuzatmaydi. Eski musbat balans, BONUS/CORRECTION va oldingi qaytarishdan qolgan credit ham alohida test qilinsin.

### Qabul testlari

1. Yuqoridagi 100 000 / 100 000 / 60 000 misoli: 40 000 allocation, 60 000 pool.
2. Keyingi 60 000 sotuv qolgan pool bilan qoplanishi.
3. POS to‘lovi 0, qisman va to‘liq bo‘lishi.
4. Avans bo‘lmagan oddiy nasiya regressiyasi.
5. Naqd va karta turli hisoblarda: allocation va refund cap manbasi saqlanishi.
6. Takroriy qisman qaytarish va to‘liq qaytarish: jami cap oshmasligi, pul ikki marta qaytmasligi.
7. Reversal, BONUS/CORRECTION, legacy UNKNOWN hisoblar.
8. Bir xil timestamp va davrning `until` chegarasi.
9. Boshqa filial sotuvlari: company balance bilan branch report aralashmasligi.
10. Decimal(2) kasrlar va kumulativ yaxlitlash regressiyasi.

## Yakuniy hisobot talabi

Har band B01, B02, B03 bo‘yicha quyidagilarni yuboring:

1. Joriy kodda muammo tasdiqlandimi yoki avval tuzatilganmi?
2. O‘zgargan fayllar va yechimning qisqa izohi.
3. Route/method, request/response JSON misollari, permission va scope.
4. Idempotency/replay/by-key/lookup qoidalari va error kodlari.
5. Bajarilgan testlarning nomi va haqiqiy natijasi, shu jumladan parallel holatlar.
6. NaqdSavdoMobile/web backward-compatibility natijasi.
7. Migratsiya/backfill kerakmi; eski ma’lumot qanday saqlanadi va tekshiriladi?
8. Commit identifikatori.
9. **Kodda tayyor**, **deploy qilingan**, **deploydan keyin tekshirilgan** holatlari alohida.
10. Flutter’da qaysi endpoint/maydon/error mapping o‘zgarishi kerakligi.

Real mijozlarning tarixiy moliyaviy yozuvlarini ommaviy qayta yozishdan oldin dry-run natijasi, ta’sir doirasi va rollback rejasini tayyorlang. Dalilsiz tarixni “tozalash” yoki UNKNOWNni CASHga aylantirish mumkin emas.

Qabul mezoni: uchala band testlar bilan yopilgan, mavjud clientlar buzilmagan, deploy holati aniq, Flutter uchun kerakli kontraktlar hujjatlashtirilgan bo‘lsin. Faqat “tayyor” degan javob yetarli emas.
