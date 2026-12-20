# Fitnes Zal CRM — funksional spetsifikatsiya

> Bu hujjat **funksionallikni** tavsiflaydi: tizim nima qiladi va qaysi qoidalar bilan.
> UI, komponentlar va texnik tafsilotlar haqida emas.
> Maqsad: istalgan backend (yoki yangi frontend) shu qoidalar asosida ulanadi.
>
> Tegishli hujjatlar: [API endpointlari](API.md) · [Sahifalar](FRONTEND-PAGES.md)

---

## 1. Maqsad va qamrov

Bitta fitnes zalni boshqarish tizimi. Qamrov:

**A'zolar** · **Abonementlar** · **Check-in** · **Kassa/smena** · **To'lovlar** ·
**Chegirma va tasdiqlar** · **Mahsulot sotuvi** · **Jadval va davomat** ·
**Trenerlar va maosh** · **Hisobotlar** · **Mijoz kabineti** · **Face ID kirish**

Qamrovdan tashqarida: bar/ombor kompleksi, lidlar, SMS/Telegram, Payme/Click, fiskal chek.

---

## 2. Rollar va huquqlar

| Rol | Vazifa | Asosiy cheklov |
|---|---|---|
| **Direktor** | To'liq nazorat | — |
| **Resepshn** | Kundalik ish: check-in, sotuv, kassa | To'lovni **o'chira olmaydi** — faqat so'rov yuboradi |
| **Trener** | Faqat o'z darslari va o'z mijozlari | Boshqa trenerning mijozini ko'ra olmaydi |
| **Mijoz** | Faqat o'z kabineti | Boshqa a'zo ma'lumotini **hech qachon** ko'rmaydi |

**Qoida:** ruxsat faqat UI'da yashirilmaydi — har amal serverda tekshiriladi.
Rol va `memberId` har so'rovda bazadan qayta o'qiladi (tokendagi rol huquq oshirmaydi).

**Resepshn chegirma limiti:** sozlamadagi foizdan (`receptionDiscountLimit`, default **10%**)
oshsa — avtomatik direktor tasdig'iga ketadi.
**Mijoz o'ziga abonement yozib ololmaydi** — faqat so'rov qoldiradi, faollashtirish kassada.

---

## 3. Asosiy obyektlar

| Obyekt | Vazifa | Muhim maydonlar |
|---|---|---|
| **A'zo** | Zalga qatnaydigan shaxs | F.I.O, telefon, jins, karta UID, trener |
| **Tarif** | Sotiladigan reja | Tur (kun/tashrif/aralash), davomiylik, narx, ruxsat vaqti |
| **Abonement** | A'zoga sotilgan tarif nusxasi | **Narx surati**, chegirma, to'langan, sana oralig'i, holat |
| **Muzlatish** | Abonementni to'xtatish | Sana oralig'i, kunlar, sabab, qo'llangan kunlar |
| **Tashrif** | Zalga kirish | Vaqt, natija, limit ayirildimi |
| **To'lov** | Pul harakati | Summa, taqsimot (naqd/terminal/p2p), holat |
| **Smena** | Kassir ish smenasi | Boshlang'ich naqd, kutilgan, haqiqiy, farq |
| **Tasdiq** | Direktor qarorini kutayotgan so'rov | Tur (chegirma/void/qaytarish), sabab |
| **Sotuv** | Mahsulot sotilishi | Qatorlar, tannarx, foyda, smena |
| **Maosh** | Trenerga hisoblangan haq | Davr, darslar soni, summa |

**Pul:** butun son, so'mda (float yo'q). **Vaqt:** UTC'da saqlanadi, Toshkentda ko'rsatiladi.

---

## 4. Check-in (asosiy kirish nuqtasi)

**Kirish uchun identifikatsiya:** karta UID → telefon (oxirgi 4/7+ raqam) → ism.

**Natija uch xil:**

| Rang | Ma'no | Amal |
|---|---|---|
| 🟢 Yashil | Ruxsat | Kirish, limit ayiriladi |
| 🟡 Sariq | Qarz bor, lekin ruxsat chegarasida | Kirish, ogohlantiriladi |
| 🔴 Qizil | Bloklangan | Kirish yo'q — **sabab ko'rsatiladi** |

**Tekshirish tartibi (ustuvorlik bo'yicha):**

1. Abonement yo'q → 🔴
2. A'zo bloklangan → 🔴
3. Abonement bekor qilingan → 🔴
4. **`repeatVisitHours` ichida qayta kirish** → 🟢 takroriy, **tashrif ayirilmaydi**
5. Chegirma tasdiqlanmagan → 🔴
6. Muzlatilgan → 🔴
7. Boshlanish sanasi kelajakda → 🔴
8. "Birinchi tashrifdan" + `firstVisitWaitDays` o'tgan → 🔴
9. "Birinchi tashrifdan" + qarz `debtAllowPercent`dan oshgan → 🔴
10. Birinchi tashrif → **abonement shu yerda faollashadi** → 🟢/🟡
11. Tashriflar tugagan → 🔴
12. Muddati o'tgan → 🔴
13. Tarif ruxsat vaqtidan tashqarida → 🔴
14. Qarz muddati o'tgan **yoki** qarz `debtAllowPercent`dan oshgan → 🔴
15. Qarz bor (chegara ichida) → 🟡
16. Aks holda → 🟢

**Override:** 🔴 holatda faqat **direktor PIN** + majburiy sabab bilan kirish mumkin.
Bunday tashrif 🔴 sifatida saqlanadi va auditga yoziladi; **tashrif limitidan ayirilmaydi**.

**Avtomatik chiqish:** `autoCheckoutHours`dan (default 3 soat) oshgan ochiq tashrif yopiladi.

---

## 5. Abonementlar

### Sotish

```
discountValue = round(narx × chegirma% / 100) + chegirma(summa)
totalPrice    = narx − discountValue
paidAmount    = to'langan summa (0..totalPrice)
startDate     = "bugundan" → bugun; "birinchi tashrifdan" → null
endDate       = startDate + tarif davomiyligi
```

**Qoidalar:**
- **Narx surati** (`priceSnapshot`) saqlanadi — tarif narxi keyin o'zgarsa eski abonementga ta'sir qilmaydi.
- To'lov faqat **ochiq smenada** qabul qilinadi.
- To'lov taqsimoti yig'indisi to'langan summaga teng bo'lishi shart (naqd + terminal + p2p).
- Chegirma limitidan oshsa → `pending` holat + tasdiq so'rovi.
- Bir nechta abonement bo'lsa, **yangisi eskisi tugagach boshlanadi**.
- Tarif **o'chirilmaydi** — faqat nofaol qilinadi.

### Holatlar

```
cancelled  ← bekor qilingan (qaytarilmaydi)
pending    ← chegirma tasdiqlanmagan YOKI hali boshlanmagan
frozen     ← muzlatilgan
exhausted  ← tashriflar tugagan
expired    ← muddati o'tgan
active     ← amalda
```

**Hisoblash tartibi:** `cancelled` → `pending (tasdiq)` → `frozen` → `pending (boshlanmagan)` →
`exhausted (tashrif=0)` → `expired (muddat o'tgan)` → `active`.

**A'zo ro'yxatidagi qo'shimcha holatlar:**
- `expiring` — `active` + kun ≤ `expiringDays` **yoki** tashrif ≤ `expiringVisits`
- `debtor` — (`active` yoki `expiring`) + qarz > 0
- `no_sub` — abonement yo'q

### Muzlatish

- Faqat `active` abonementni muzlatish mumkin.
- Bir martada `freezeMinDays … freezeMaxDays` kun (default 3–30).
- Jami muzlatish `freezeTotalDays`dan (default 60) oshmasligi kerak.
- Sabab majburiy.
- **Muddat uzaytiriladi** — lekin faqat abonement amal qilayotgan davrga tushgan kunlar hisobida.
- **Erta tugatilsa** — faqat **kelmagan** kunlar qaytariladi.

### Bekor qilish

Faqat direktor. Abonement `cancelled` bo'ladi — keyingi check-in rad etiladi.

---

## 6. To'lovlar

**To'lov hech qachon o'chirilmaydi** — faqat holati o'zgaradi:

| Holat | Ma'no |
|---|---|
| `paid` | To'langan |
| `voided` | Bekor qilingan |
| `refunded` | Qaytarilgan |

**Qarz to'lovi** eng eski abonementdan boshlab taqsimlanadi va taqsimot (`allocations`)
saqlanadi — bekor qilinsa aynan shu abonementlardan qaytariladi.

**Bekor qilish / qaytarish:**
- Resepshn → faqat **so'rov** yuboradi.
- Direktor → bevosita bajaradi.
- **Faqat ochiq smenada** — smena yopilgan bo'lsa avval yangi smena ochiladi.
- Qaytarilganda abonementning `paidAmount` tuzatiladi, qarz qayta hisoblanadi.

---

## 7. Smena va kassa

- Bir vaqtda **faqat bitta** ochiq smena bo'ladi.
- To'lov va mahsulot sotuvi faqat ochiq smenada.
- **Smena yopilgach** o'sha smenadagi to'lovlar o'zgarmaydi.

**Kutilgan naqd (yopishda hisoblanadi):**

```
expected = boshlang'ich naqd
         + Σ naqd to'lovlar (shu smenada, paid)
         + Σ naqd mahsulot sotuvi (shu smenada, paid)
         − Σ naqd qaytarishlar (boshqa smenada to'langan, shu smenada qaytarilgan)

farq = haqiqiy naqd − expected
```

Kamomad/ortiqcha yozib qo'yiladi.

---

## 8. Chegirma va tasdiqlar

**Tasdiq turlari:** chegirma · to'lovni bekor qilish · to'lovni qaytarish.

**Har bir so'rovda:** kim so'radi, sabab, summa, vaqt — saqlanadi.
**Qaror:** kim, qachon, izoh bilan.

| Tur | Tasdiqlansa | Rad etilsa |
|---|---|---|
| Chegirma | Abonement faollashadi | Chegirma bekor, narx tiklanadi, to'lov summasi qisqartiriladi, qarz qayta hisoblanadi |
| Bekor qilish | To'lov `voided` | To'lov `paid` qoladi |
| Qaytarish | To'lov `refunded` | To'lov `paid` qoladi |

---

## 9. Mahsulot sotuvi (POS)

- Katalog: sport oziqasi, ichimlik, jihoz, kiyim, aksessuar (narx + **tannarx** + qoldiq + SKU).
- Mijoz **ixtiyoriy** — bog'lanmasa "o'tib ketuvchi xaridor".
- To'lov: naqd / terminal / p2p yoki **aralash**.
- **Ombor atomar kamayadi** — bir mahsulot yetmasa **butun sotuv bloklanadi** (qismiy sotuv yo'q).
- Sotuv smenaga bog'lanadi, foyda hisoblanadi (`total − tannarx`).
- Chegirma resepshn limitidan oshsa bloklanadi (tasdiqqa yuborilmaydi).
- **Bekor qilish:** faqat direktor, sabab majburiy, ombor qaytariladi.
- Kam qoldiq ogohlantirishi (`lowStockAt` chegarasi).

---

## 10. Trenerlar va maosh

**Bog'lanish:** har a'zoga bitta trener biriktiriladi (ixtiyoriy). Trener faqat o'z mijozlarini
ko'radi — API darajasida cheklangan.

**To'lov modellari:**

| Model | Hisoblash |
|---|---|
| `fixed` | Oylik belgilangan summa |
| `per_session` | Stavka × **o'tkazilgan** darslar soni |
| `percent` | O'z mijozlari to'lovlaridan foiz |

**Qoidalar:**
- Bir davr uchun takroriy hisoblash bloklanadi.
- Maosh faqat **o'tkazilgan** darslar bo'yicha.
- To'langanda xarajatga **bitta** yozuv tushadi; sana — **davr oxiri** (to'lov sanasi emas),
  aks holda oylik hisobot davrlari siljiydi.

---

## 11. Jadval va davomat

- **Shablon:** trener, dars nomi, hafta kuni, vaqt, davomiylik, sig'im.
- Shablondan aniq darslar (sessiyalar) avtomatik generatsiya qilinadi — takroriy yaratilmaydi.
- Davomat: **keldi / kechikdi / kelmadi**.
- Sig'im to'lgan bo'lsa a'zo qo'shib bo'lmaydi.
- Trener faqat **o'z darsiga** davomat yozadi.

---

## 12. Hisobotlar

```
Yalpi tushum = Σ to'lovlar (paid + refunded) + Σ mahsulot sotuvi (paid)
Qaytarish    = Σ refunded to'lovlar
Sof tushum   = Yalpi tushum − Qaytarish          ← refund FAQAT BIR MARTA ayiriladi
Xarajat      = Σ xarajatlar (davr)
Sof foyda    = Sof tushum − Xarajat
```

**Qoidalar:**
- **Qarz tushumga kirmaydi** — faqat haqiqatan olingan pul.
- To'lov usuli bo'yicha ajratiladi: naqd / terminal / p2p.
- Xarajat kategoriyasi bo'yicha ajratiladi.
- Davr bo'yicha kunlik taqsimot.
- Qo'shimcha ro'yxatlar: muddati tugayotganlar, qarzdorlar.
- **Sof foyda** faqat direktor ko'radi.

---

## 13. Import

Excel/CSV dan a'zolarni ommaviy yuklash: F.I.O, telefon, tarif, boshlanish, tugash, qarz.

- Avval **tekshirish (preview)** — xatolar ko'rsatiladi, keyin tasdiqlanadi.
- Telefon normalizatsiya qilinadi (`+998XXXXXXXXX`).
- **Dublikat telefon** — o'tkazib yuboriladi, yangi a'zo yaratilmaydi.
- Tarif nomi topilmasa — xato.
- Import qilingan abonementlar `isImported` bilan belgilanadi.

---

## 14. Mijoz kabineti

Mijoz o'zi ko'radi: abonement holati, qolgan kun/tashrif, to'lovlar, tashriflar, muzlatishlar,
tariflar, jadval, profil.

**Qoidalar:**
- `memberId` **faqat sessiyadan** olinadi — so'rovdan hech qachon (boshqa a'zo ko'rilmaydi).
- Mijoz faqat o'z ismi, telefoni va rasmini o'zgartira oladi.
- **Abonement sotib ololmaydi** — faqat tarifga **so'rov** qoldiradi; faollashtirish va to'lov kassada.
- O'z chekini ko'radi, boshqaning chekini — yo'q.

---

## 15. Face ID kirish

**Oqim:** yuz vektori → 1:N qidiruv → a'zo topiladi → abonement baholanadi → ruxsat bo'lsa tashrif yoziladi.

| Amal | Natija |
|---|---|
| Ro'yxatga olish (enroll) | A'zo yuz vektori saqlanadi (bir a'zoda bitta profil) |
| Tanish (identify) | A'zoni topadi va baholaydi — **tashrif yaratmaydi** |
| Kirish (checkin) | Taniydi → baholaydi → **tashrif yozadi va limit ayiradi** |
| Tekshirish (verify) | Aniq a'zoning yuzini 1:1 tasdiqlaydi |

**Qoidalar:**
- Baholash **check-in bilan aynan bir xil** qoidalar bo'yicha.
- Yuz vektori ikki formatda: 128-o'lchamli (masofa) yoki 512-o'lchamli (kosinus o'xshashlik).
- Yuz vektori **hech qachon qaytarilmaydi** — faqat holati ko'rsatiladi.
- Apparat turniket (Hikvision/Dahua/ZKTeco) webhook orqali ulanadi; takroriy xabar
  **dublikat tashrif yaratmaydi**.
- Aniqlanmagan yuz → tashrif yozilmaydi.

---

## 16. Sozlamalar (biznes-qoidalarni boshqaradi)

| Sozlama | Default | Nima boshqaradi |
|---|---:|---|
| `expiringDays` | 3 | "Tugayotgan" — qolgan kun |
| `expiringVisits` | 2 | "Tugayotgan" — qolgan tashrif |
| `receptionDiscountLimit` | 10% | Resepshn chegirma chegarasi |
| `freezeMinDays` / `freezeMaxDays` | 3 / 30 | Bir martada muzlatish |
| `freezeTotalDays` | 60 | Jami muzlatish |
| `debtTermDays` | 14 | Qarz muddati |
| `debtAllowPercent` | 50% | Qarz bilan kirish chegarasi |
| `repeatVisitHours` | 3 | Takroriy kirish (tashrif ayirilmaydi) |
| `autoCheckoutHours` | 3 | Avtomatik chiqish |
| `firstVisitWaitDays` | 30 | Birinchi tashrifdan kutish |
| `clubName`, `receiptDisclaimer` | — | Chek matni |

---

## 17. O'zgarmas qoidalar (invariants)

Buzilmasligi shart:

1. **To'lov o'chirilmaydi** — faqat holati o'zgaradi.
2. **Chek raqami noyob** va takrorlanmaydi.
3. **To'lov taqsimoti = to'langan summa.**
4. **Qarz = totalPrice − paidAmount** (har doim ≥ 0).
5. **Tashrif faqat bir marta ayiriladi** — takroriy kirishda ayirilmaydi.
6. **Bekor qilingan tashrif** faqat haqiqatan ayirilgan bo'lsa qaytariladi.
7. **Yopilgan smenadagi to'lov o'zgarmaydi.**
8. **Chegirma rad etilsa** narx va to'lov izchil holatga qaytadi.
9. **Muzlatishda qo'shilgan kunlar** erta tugatilganda faqat kelmagan qismi qaytariladi.
10. **Ombor manfiy bo'lmaydi** — yetmasa sotuv bloklanadi.
11. **Mijoz faqat o'z ma'lumotini ko'radi va o'zgartiradi.**
12. **Audit** — barcha muhim amallar (kirish, to'lov, chegirma, override, bekor qilish) yoziladi.

---

## 18. Backend uchun minimal talab

Yangi backend shu shartnomani bajarsa, mavjud frontend o'zgarishsiz ishlaydi:

1. **Rol tekshiruvi serverda** — har amalda.
2. **Biznes-qoidalar serverda** — holat hisoblash, check-in baholash, kassa hisobi.
3. **Xato formati bir xil:** `{ code, message }` (kod o'zgarmas, matn tarjima qilinadi).
4. **Pul butun son**, vaqt ISO UTC.
5. **Ro'yxatlar davr/filtr bo'yicha** so'raladi.
6. **Pul amallari idempotent** — takroriy so'rov dublikat yaratmaydi.
7. **Audit jurnali** yuritiladi.

To'liq endpoint ro'yxati: [API.md](API.md).
