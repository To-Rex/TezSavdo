# TezSavdo ekotizimi — dasturlar, ular nima qiladi va qanday bog'lanadi

TezSavdo — oziq-ovqat do'konlari (va restoranlar) uchun ko'p kompaniyali tizim. Markazda **backend** (server: API, admin
panel, ma'lumotlar bazasi) turadi; qolgan hamma dastur faqat u bilan gaplashadi. Bu qo'llanma — umumiy xarita: qaysi dastur
nima qiladi, kim kim bilan qanday bog'langan, qaysi savolga qaysi qo'llanmada batafsil javob bor.

## 1. Bir qarashda

| Dastur | Kim ishlatadi | Qayerda ishlaydi | Nima qiladi | Batafsil |
|---|---|---|---|---|
| **Backend + admin panel** (`market.mxsoft.uz`, `/retail-admin`) | egasi, administrator, menejer, buxgalter, 1C dasturchisi | server, brauzer | tovarlar, narxlar, qoldiq, sotuvlar, mijozlar, aksiyalar, hisobotlar, sozlamalar; 1C bilan almashinuv | `admin-roles`, `1c`, `read` |
| **Kassa dasturi** (NaqdSavdo) | kassir, sotuvchi, menejer | Windows kompyuter, Android planshet / telefon | savdo (sotish, qaytarish), mijozlar, qarz, smena, chek chiqarish — internet bo'lmasa ham | `kassa` |
| **MXManager** (avvalgi nomi GoDexManager) | omborchi, menejer | Windows kompyuter | narx etiketkalari (Godex, Xprinter printerlari), tarozilar, shtrixsiz tovarlar, muddati o'tayotganlar | `mxmanager`, `labels` |
| **MX Food** | restoran kassiri, ofitsiant, oshpaz, egasi | Windows desktop | restoran: zallar, stollar, buyurtma, oshxona navbati, hisob, kunlik porsiya | `mx-food`, `kitchen-v2` |
| **Mijoz mobil ilovasi** | do'kon mijozi | telefon | katalog, buyurtma, qarz, keshbek, QR | `customer-mobile` |
| **Alohida mijoz ilovasi** | bitta kompaniyaning mijozi | telefon | o'sha mobil ilova, bitta kompaniyaga qotirilgan | `customer-app` |
| **Telegram do'kon boti** (+ Mini App) | do'kon mijozi | Telegram | ro'yxatdan o'tish, buyurtma, cheklar, qarz | `telegram-shop` |
| **Telegram kuryer boti** | kuryer | Telegram | tayyor buyurtmani olish va yetkazish, fotohisobot | `telegram-courier` |
| **1C** | buxgalteriya / 1C dasturchisi | 1C:Enterprise | tovar, narx, qoldiq, mijoz, kassa, valyuta kursi yuboradi; sotuv, qaytarish, to'lov, bonusni oladi | `1c`, `quickstart`, `errors` |

## 2. Kim kim bilan gaplashadi

```
            1C  ──(tovar, narx, qoldiq, mijoz, kurs)──►  BACKEND  ──(sotuv, qaytarish, to'lov, bonus)──►  1C
                                                          ▲   ▲   ▲
   Kassa dasturi ──(sotuv navbati, katalog, mijozlar)─────┘   │   └──── Mijoz ilovasi / Telegram botlari
   MXManager ─────(katalog, qoldiq, etiketka so'rovlari)──────┤
   MX Food ───────(oshxona v2 API, sotuv, qarz)───────────────┘
```

- **Hamma dastur faqat backend bilan gaplashadi.** Kassa 1C ga to'g'ridan-to'g'ri ulanmaydi: kassa sotuvni backendga
  yuboradi, backend uni navbat orqali 1C ga yetkazadi. MXManager ham, MX Food ham shunday.
- **Kompaniyalar alohida.** Har kompaniyaning ma'lumoti o'z bazasida (multi-tenant); xodim faqat o'z kompaniyasini (va
  odatda o'z filialini) ko'radi.
- **Jonli xabar (realtime).** Backend o'zgarish bo'lganda (narx, qoldiq, mijoz, smena, xodim huquqi…) kassa va boshqa
  dasturlarga darhol xabar beradi; dastur yangi ma'lumotni o'zi tortib oladi. Aloqa uzilsa — davriy so'rov bilan yetib oladi
  (`realtime`).

## 3. Asosiy oqimlar (oddiy tilda)

**Tovar va narx.** 1C yuboradi (yoki admin panelda kiritiladi) → backend saqlaydi → kassa va MXManager katalogni
sinxronlaydi. Narx filial bo'yicha bo'lishi mumkin: filial narxi → kompaniya narxi → umumiy narx.

**Sotuv (kassada).** Kassir tovarni skanerlaydi → «Sotish» → to'lov (naqd, karta, aralash, qarz, bonus, boshqa valyuta) →
sotuv AVVAL kassaning o'zida saqlanadi → internet bo'lsa darhol, bo'lmasa keyinroq backendga ketadi (`POST /sync/pos`) →
backend qoldiqni kamaytiradi, mijoz qarzini yozadi, keshbekni hisoblaydi, 1C navbatiga qo'yadi. Internetsiz qilingan sotuv
yo'qolmaydi — shuning uchun server navbatdagi sotuvni rad etmaydi.

**Qaytarish va bekor qilish.** Kassada — faqat asosiy kassir yoki rahbar tasdig'i bilan (`main-cashier`). Admin panelda
storno ham bor; hammasi 1C ga ham boradi.

**Mijoz.** Kassada qo'shiladi yoki 1C dan keladi; mijoz ilovasi / Telegram botida o'zi ro'yxatdan o'tishi mumkin. Mijozni
kompaniya va filialga biriktirish — kassada mijozning QR kodini skanerlash. Kompaniya yoqqan bo'lsa yangi ulanish kassada
tasdiqlanadi.

**Etiketka.** Kassa «etiketka chiqarish» ro'yxatini yuboradi → MXManager «Kelganlar» bo'limida ko'rinadi → omborchi chop etadi
(`labels`). MXManager tarozilarga narx va PLU yuboradi.

**Buyurtma (mijozdan).** Mijoz ilovasi yoki Telegram botidan buyurtma → yig'uvchi yig'adi → kassa «Buyurtmalar» sahifasida
ko'rinadi → qabul qilinadi (sotuv, qarz) → tayyor → kuryer boti orqali yetkazish yoki mijoz olib ketadi.

**Restoran (MX Food).** Stol uchun buyurtma ochiladi → taom oshxona bo'limiga ticket bo'lib boradi → oshpaz tayyorlaydi →
ofitsiant beradi → kassir hisobni yopadi (oddiy sotuv bo'lib tushadi) → stol bo'shatiladi. Kunlik porsiya hisobi, chek va
oshxona printerlari, davomat (GPS) ham bor (`kitchen-v2`, `mx-food`).

## 4. Xodim rollari va huquqlar

- Rol — xodim qaysi ishni qiladi: kassir / sotuvchi, menejer, administrator, rahbar (CEO), omborchi, yig'uvchi, buxgalter,
  integrator (1C dasturchisi — faqat o'qiydi va sinov rejimida tekshiradi) va boshqalar. Admin paneldagi bo'limlar rolga qarab
  ochiladi (`admin-roles`).
- Kassirga alohida belgilar: **asosiy kassir** (qaytarish va chekni bekor qilish), **chegirma huquqi**, **sotish huquqi**
  (o'chirilsa kassada «Sotish» yopiq, mijozlarni biriktirish qoladi) — `main-cashier`.
- Kassa (sotuv nuqtasi) va smena: kassir sotuv nuqtasini egallaydi, smena ochiq bo'lishi kerak (`stations`).

## 5. Muammo qayerda? (birinchi qadam)

| Belgi | Avval qarang |
|---|---|
| Kassada yangi narx / tovar ko'rinmayapti | kassa internetga ulanganmi, katalog sinxroni (`kassa`), 1C yuborganmi (`1c`) |
| Sotuv 1C ga tushmagan | sotuv backendda bormi (admin «Sotuvlar»), 1C navbati va xatosi (admin «Sinxronizatsiya», `errors`) |
| Kassada «Sotish» bosilmayapti | smena yopiq yoki nuqta boshqa qurilmada (`stations`), sotish huquqi o'chirilgan (`main-cashier`) |
| Kassa ro'yxatda yo'q | kassa filiali, valyuta belgisi, kassa ro'yxatini yangilash (`kassa`, `multi-currency`) |
| Etiketka chiqmayapti / tarozi narx olmayapti | MXManager sozlamalari va printer / tarozi ulanishi (`mxmanager`) |
| Mijoz botda ulana olmayapti | do'konda tasdiqlash yoqilganmi, raqam ulashilganmi (`telegram-shop`, `customer-app`) |
| Restoranda hisob yopilmayapti | ochiq smena, to'lov summasi, kassir huquqi (`kitchen-v2`) |

## 6. Atamalar lug'ati

- **Kompaniya (tenant)** — tizimdagi bitta mijoz-biznes; ma'lumoti boshqalardan ajratilgan.
- **Filial** — kompaniyaning do'koni; narx, ombor, kassa, sozlamalar filial bo'yicha bo'lishi mumkin.
- **Kassa (pul kassasi)** — pul qayd etiladigan hisob: naqd, karta, valyuta va h.k. (`cashboxes`).
- **Sotuv nuqtasi (stansiya)** — kassa kompyuteri / ish joyi; smena shu yerda ochiladi va yopiladi.
- **Ombor va qoldiq** — tovar qayerda va qancha; sotuv qoldiqni kamaytiradi.
- **1C navbati** — backenddan 1C ga ketishi kerak bo'lgan hujjatlar ro'yxati (sotuv, qaytarish, to'lov, bonus).
- **Offline-first** — kassa internetsiz ham ishlaydi; ma'lumotni keyin yuboradi.
- **Keshbek / bonus** — xariddan qaytadigan ball; keyingi xaridda to'lov sifatida ishlatiladi, muddati bo'lishi mumkin.
- **Valyutada savdo** — filialda yoqilsa dollar / yevroda sotish; summa baribir so'mda ham yoziladi (`multi-currency`).

## 7. Qo'llanmalar ro'yxati (yordamchi uchun: `read_guide(slug, savol)`)

| Mavzu | slug |
|---|---|
| Kassa dasturi | `kassa` |
| MXManager (etiketka, tarozi) | `mxmanager`; etiketka so'rovlari — `labels` |
| MX Food va restoran | `mx-food`, `kitchen-v2`; eski oshxona — `kitchen` |
| 1C integratsiyasi | `1c`, `quickstart`, `errors`, `changelog` |
| Sotuv nuqtalari va smena | `stations` |
| Kassir huquqlari | `main-cashier` |
| Valyutada savdo | `multi-currency` |
| Mijoz ilovalari va botlar | `customer-mobile`, `customer-app`, `telegram-shop`, `telegram-courier`, `sms` |
| Kam qolgan tovarlar, qoldiq tahlili | `low-stock`, `stock-analysis` |
| Savatdan olib tashlanganlar | `cart-removals` |
| Filial sozlamalari, chek shabloni | `branch-settings`, `receipt-template` |
| Admin panel rollari | `admin-roles` |
| Hisobotlar va analitika API | `analytics`, `read` |
| Realtime | `realtime` |
| MXIK (Tasnif) | `mxik` |
| AI yordamchining o'zi | `ai-chat` |
