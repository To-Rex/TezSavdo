# Kassa dasturi (MXSale) — to'liq qo'llanma

Kassa dasturi — do'kondagi sotuv joyi (POS): tovarni skanerlash, savat, to'lov, chek, mijoz, qaytarish,
smena. Ichki nomi **MXSale** (`pubspec` `mxsale`, versiya 1.6.6). Manba: `NaqdSavdoMobile` repozitoriysi,
branch `oziq-ovqat` (Flutter + GetX + Drift/SQLite). Dastur **faqat TezSavdo backend** bilan gaplashadi
(`https://market.mxsoft.uz/api/v1`, JWT) — 1C bilan to'g'ridan-to'g'ri ishlamaydi; 1C ma'lumotni backend
orqali ko'radi.

Bu hujjat ikki o'quvchi uchun: do'kon xodimi (kassir, asosiy kassir, menejer, egasi) — «nima qayerda va
nega shunday ishlaydi»; dasturchi (1C, integrator) — «qaysi endpoint, qaysi maydon, oflaynda nima bo'ladi».

## 1. Umumiy tuzilma

**Platformalar.** Windows (asosiy kompyuter kassa), macOS, Android (telefon, planshet, PM84 qo'l
terminali). Ko'rinish oyna kengligiga qarab tanlanadi:

| Ko'rinish | Qachon |
|---|---|
| Kompyuter ko'rinishi (yon panel, pastki to'lov paneli) | Windows/macOS va oyna kengligi ≥ 900 px |
| Telefon ko'rinishi (pastki tugmalar, sotuv oynasi) | qolgan hamma holat — Android planshet ham |
| «Vitrina» (rasmli tovar devori) | Sozlamalarda yoqilsa; keng ekranda (≥ 900) savat + devor, torda devor + savat sahifasi |
| «Kategoriya menyusi», «Tez tugmalar» | Sozlamalarda yoqilsa; Vitrina kabi: keng ekranda savat + devor, torda devor + savat sahifasi |
| «Supermarket», «Yirik va kontrast» | Sozlamalarda yoqilsa; klassik ko'rinishning o'zi (kompyuter / telefon), boshqacha chizilgan |

Oynani toraytirsangiz ko'rinish shu zahoti telefon ko'rinishiga o'tadi. Tillar: O'zbekcha (standart),
Русский, English.

**Oflayn birinchi.** Katalog (tovar, narx, qoldiq, shtrix-kod, aksiya, ombor), mijozlar, kassalar va
sotuv nuqtalari qurilmadagi bazaga (SQLite) yuklanadi. Skanerlash, qidiruv, aksiya hisobi — internetsiz,
shu bazadan. Har sotuv **avval qurilmaga yoziladi**, keyin `POST /sync/pos` bilan serverga ketadi;
internet bo'lmasa navbatda kutadi va aloqa qaytishi bilan o'zi yuboriladi.

**Qaysi ishlar internetsiz bo'lmaydi:** qaytarish, chekni bekor qilish (storno), qarz undirish, yangi
mijoz ochish, mijozni QR bilan biriktirish, keshbek bilan to'lash (balans jonli tekshiriladi),
rahbar tasdig'i (qaytarish uchun), hisobotlar, menejer paneli, buyurtmalar va yig'ish.

## 2. Ishga tushish, kirish, sessiya

**Yo'l:** Splash → (sessiya bor) «Sinxronizatsiya» → kassa ekrani / «Kassa yopiq» / «Yig'ish»;
sessiya yo'q → kirish sahifasi; hisob tasdiqlanmagan → «Qurilma tasdiqlanmagan».

**Kirish.** `POST /authentication/login` — `{email: <login>, password, device_id, firebase_token: ""}` →
`access_token`, `refresh_token`; keyin `GET /authentication/profile` (ism, filial, `user_type`,
`is_main_cashier`, `can_discount`, `can_sell`, filialning fiskal sozlamalari). Profildagi `user_status`
`ACTIVE` bo'lmasa — «Qurilma tasdiqlanmagan» sahifasi: administrator tasdiqlagach «Qayta urinish»
bosiladi (holat qayta ishga tushirishda ham saqlanadi).

**Sessiya saqlanadi:** dastur qayta ochilganda login so'ralmaydi. Token eskirsa —
`POST /authentication/refresh-token`; u ham eskirgan bo'lsa saqlangan login-parol bilan jim qayta kiradi.
Profil har kirishda yangilanadi (filial, rol, huquqlar).

**Qurilma raqami (`device_id`).** Birinchi ishga tushishda bir marta yaratiladi va saqlanadi. U har sotuv
`external_id` siga kiradi (`S-<device_id>-<ms>-<n>`) — ikki kassa hech qachon bir xil raqam chiqarmaydi.
**Hard Reset** yoki qayta o'rnatish yangi raqam beradi (admin panelda yangi qurilma bo'lib ko'rinadi).

**«Sinxronizatsiya» ekrani** (har kirish va har ishga tushish shu yerdan o'tadi), parallel:
- mahsulotlar — `GET /sync/catalog` (majburiy qadam);
- mijozlar — o'sha `/sync/catalog` (`customers`);
- kassalar — `GET /cashboxes/?limit=1000`; kompaniyada birorta kassa bo'lmasa dastur `NAQD KASSA` ni
  o'zi yaratadi (`POST /cashboxes/`, ruxsat bo'lsa);
- sotuv nuqtalari — `GET /stations/?is_active=true`; bitta bo'lsa o'zi tanlanadi.

Keyin: navbatdagi sotuvlar yuboriladi, filial chek shabloni va umumiy sozlamalar olinadi, kategoriyalar
(`GET /products/categories`), sotuv nuqtasi egallanadi, qurilma o'zini bildiradi (`POST /devices/checkin`),
jonli ulanish ochiladi. Katalog yuklanmasa, lekin oldingisi qurilmada bo'lsa — «Oflayn rejim: saqlangan
katalog ishlatilmoqda» bilan kiradi; umuman katalog bo'lmasa — «Yuklab bo'lmadi», «Davom etish» bilan
katalogsiz kirish mumkin.

**Chiqish** (Profil → «Chiqish»): sotuv nuqtasi bo'shatiladi (`POST /stations/{id}/release`), jonli
ulanish va qurilma signali to'xtaydi, savat tablari tozalanadi (zaxira qaytadi). **Navbatdagi
yuborilmagan sotuvlar o'chmaydi** — keyingi kirishda yuboriladi. Boshqa hisob kirsa oldingisining
stoli tozalanadi; boshqa kompaniya/filial hisobi kirsa katalog to'liq qayta yuklanadi.

**Bloklash.** Ctrl+L, avatarni uzoq bosish, Profil → «Dasturni bloklash» yoki bo'sh turish taymeri
(Sozlamalar → Kiosk → «Avto-bloklash», standart o'chiq). Ekran: «Dastur bloklangan». Kassirning
**o'z paroli** bilan ochiladi (internetsiz ham — qurilmada saqlangan ma'lumot bilan). Savat joyida qoladi.
Blok ekranidan asosiy kassir yoki menejer «Kassirni chiqarish» qila oladi.

**Yangilanish.** Faqat Windows: ishga tushishda bir marta jim `GET /app/version` (token shart emas) —
yangi versiya bo'lsa «Yangilanish mavjud» oynasi («Yangilash» / «Keyinroq»; `mandatory: true` bo'lsa
«Keyinroq» yo'q). ZIP yuklanadi, dastur yopiladi, fayllar almashtiriladi va o'zi qayta ochiladi. Qo'lda:
Sozlamalar → «Ilova haqida» → «Yangilanishni tekshirish». Relizlar admin panel «Dastur yangilanishlari» dan
(kassa — `pos` dasturi; so'rovda `?app=` yo'q).

## 3. Rollar va huquqlar

Rol profildagi `user_type` dan olinadi:

| `user_type` | Kassadagi rol | Bosh ekran |
|---|---|---|
| `CASHIER`, `SALESMAN`, `EXTERNAL_SELLER` | Sotuvchi | kassa ekrani |
| `ADMIN`, `SUPERADMIN` | Administrator | kassa ekrani (sozlamalar to'liq) |
| `CEO` | CEO | kassa ekrani |
| `MANAGER` | Menejer | «Boshqaruv paneli» — sotmaydi |
| `WAREHOUSE` | Omborchi | kassa ekrani, lekin asosiy tugma «Yuborish» (etiketkaga); sarlavhada «Kirim (markirovka)» va «Sanoq» |
| `PICKER` | Yig'uvchi | «Yig'ish» (buyurtma yig'ish navbati) |
| `AGENT`, `VENDOR_AGENT` | Distribyutor agenti | eski «Qabul partiyasi» ekrani; buyurtma yuborish endi ishlamaydi («Buyurtma yuborish endi qo'llab-quvvatlanmaydi…») |
| boshqa / noma'lum | — | kassa ekrani |

**Huquq belgilari** (rol emas, belgi — `docs/MAIN_CASHIER.md`):

| Belgi | Kimga ta'sir qiladi | Kassada nima beradi |
|---|---|---|
| `is_main_cashier` | kassir/sotuvchi | qaytarish va storno o'zi (rahbarsiz), smenani o'z paroli bilan ochish/yopish, X/Z, filial hisoboti, chek shablonini «Hammaga yuklash», sozlamalarning ruxsat berilgan bo'limlari. Menejer, admin, CEO bu huquqlarga roli bilan ega |
| `can_discount` (standart o'chiq) | faqat Sotuvchi roli | satr chegirmasi, dona narxini pasaytirish, «Yakuniy summa». Belgisiz maydonlar qulf belgisi bilan; jami summa bosilsa «Chegirma huquqi yo'q — menejer beradi». Aksiya va boshqa avtomatik chegirmalar baribir qo'llanadi |
| `can_sell` (standart **yoqiq**) | faqat Sotuvchi roli | o'chirilsa «Sotish» tugmasi yopiq: «Sotish huquqi o'chirilgan», to'lov tasdig'i ustida «Administrator sotishni o'chirgan — mijozlarni biriktirishingiz mumkin». Savat yig'ish, mijoz tanlash, QR bilan biriktirish, mijoz qo'shish, hisobotlar ochiq qoladi |

Huquq o'zgarsa server jonli `{"type": "user", "user_id"}` hodisasini yuboradi — faqat shu hisobning kassasi
profilni qayta o'qiydi va tugma shu zahoti yopiladi/ochiladi.

**Smena yopiqligi kimni to'xtatadi:** kassa ekranida ishlaydigan hamma (sotuvchi, admin, CEO).
Menejer, omborchi va agentni to'xtatmaydi; yig'uvchi sotuv nuqtasini umuman egallamaydi.

**Rahbar tasdig'i** («Rahbar tasdig'i» oynasi) — kassir hisobidan chiqmasdan rahbar login-parolini kiritadi;
server `POST /authentication/verify-supervisor` bilan tekshiradi va **bir martalik**, aniq amalga bog'langan
grant beradi (`docs/MAIN_CASHIER.md`). Faqat kassa ichidagi amallar (sozlamalar, sotuv nuqtasini tanlash,
kiosk) uchun internet bo'lmasa — shu qurilmada oxirgi 12 soat ichida serverda tasdiqlangan login-parol
qabul qilinadi.

## 4. Kassa ekrani

**Sarlavha:** «Katalogni yangilash» (kompyuterda), «Sotuvlar», «Buyurtmalar» (nishon — qabul kutayotganlar
soni), «Mijozlar», «Sozlamalar», avatar (bosish — Profil, uzoq bosish — bloklash). Telefonda hammasi «…»
menyusida. Apparat skaner yoqiq bo'lsa «Skaner tayyor» belgisi.

**Kompyuter ko'rinishi:** chapda savat, yon panelda tovar soni, «Mahsulotlar summasi» (bosilsa «Pul sanash»),
sotuv nuqtasi qatori, sensorli klaviatura, «Mijozlar» va sotish tugmasi. Panel joyi chap/o'ng («Panel joyi»),
kengligi suriladi. Sotish ikki qadam: «Sotish» pastda to'lov panelini ochadi, tugma «Sotuvni yakunlash»
bo'ladi. **Telefon ko'rinishi:** pastda «Skanerlash», «Mahsulot qidirish» va keng «Sotish»; to'lov alohida
oynada. Ro'yxatni pastga tortish — katalogni yangilash.

**Sotuv ekrani ko'rinishlari** (Sozlamalar → Ko'rinish → «Sotuv ekrani ko'rinishi», qurilmada saqlanadi, darhol
almashadi; savat, to'lov, skaner va hamma oynalar hammasida bir xil — faqat ekran boshqacha chiziladi):
«Klassik» (standart), «Vitrina», «Supermarket», «Kategoriya menyusi», «Tez tugmalar», «Yirik va kontrast».

**«Supermarket»** — skaner bilan tez ishlash uchun: savat chek lentasi kabi jadval (№ · Mahsulot · Miqdor × narx ·
Summa · Soni; raqam skanerlash tartibida — birinchi tovar 1, eng yangisi tepada eng katta raqam bilan), ustida
«Oxirgi tovar» katta (nomi, nechta, narxi), yon panelda «Jami to'lov» yirik (bosilsa — pul sanash oynasi).
Qatorni bosish, uzoq bosish, surib o'chirish, +/- avvalgidek. Tor oynada qatorlar oddiy kartochka bo'lib chiqadi.

**«Kategoriya menyusi»** — sensorli ekran uchun: chapda kategoriyalar ustuni («Hammasi», kategoriyalar nomi
bo'yicha, «Boshqa» — kategoriyasizlar; har birida tovarlar soni), o'rtada tanlangan kategoriya tovarlari katta
tugmalarda (rasmsiz; bosish — 1 dona, uzoq bosish — miqdor), o'ngda savat; qidiruv kategoriya ichida.
Telefonda kategoriyalar tepada chip bo'lib turadi.

**«Tez tugmalar»** — «Tez tovarlar» ro'yxati (Sozlamalarda tanlanadi) katta tugmalarda, javonlari tepada chip;
kompyuterda klaviatura doim yonida ochiq (berkitilmaydi). Ro'yxat bo'sh bo'lsa «Mahsulot tanlash» taklif qilinadi.

**«Yirik va kontrast»** — klassik ekran, yozuvlar ~15% katta va kontrast kuchli (ko'zi zaif kassir, uzoqdan
ko'riladigan ekran); oynalar (to'lov, qidiruv) odatiy o'lchamda.

**«Vitrina»** (Sozlamalar → Ko'rinish → «Sotuv ekrani ko'rinishi»: «Vitrina», qurilmada
saqlanadi): rasmli tovar plitkalari, javonlar «Barcha mahsulotlar», «Tanlanganlar» (tez sotiladiganlar),
«Ko'p sotilgan»; kategoriya chiplari («Hammasi» bilan) faqat server kategoriya bersa; ular oldida «Brend»
chipi (server brend bersa) — bir yoki bir nechta brendni tanlash oynasi, tanlangan brend chipida ✕ bilan
olib tashlanadi, kategoriya sonlari tanlangan brendga moslashadi. Bosish — 1 dona,
uzoq bosish — miqdor, o'ng tugma — rasmlar. Plitkalar 60 tadan yuklanadi. Rasm oynasida bir nechta
rasm varaqlanadi (savatga tegmaydi).

**Savat tablari.** «Mijoz 1», «Mijoz 2»… va «+»: bir nechta xaridor navbatda tursa har biri o'z tabida
(chegirmalari ham). Tabni yopish (uzoq bosish yoki ✕) tovarlarni o'chiradi va zaxirani qaytaradi; oxirgi
tab yopilmaydi. Dastur yopilib ochilsa tablar qaytadi (qo'lda kiritilgan chegirmalar qaytmaydi); sotuvi
saqlangan savat qayta sotilmaydi — tozalanadi.

**Qidiruv.** Nom (lotin/kirill, tutuq belgisi va x/h farqisiz), har qanday shtrix-kod, 1C kodi
(`external_id`), mahsulot id si. Tartib: nomi shu bilan boshlanganlar, so'z mosligi, keyin «ichida bor».
Qator ostida 8 tagacha natija, bitta natija bo'lsa Enter qo'shadi; «Katalog» — to'liq ro'yxat («Sotuvda bor» /
«Tugagan» filtrlari, saralash; «Kategoriya» va «Brend» filtrlari — tanlash oynasida har variant yonida
tovarlar soni, nom bo'yicha qidiruv, bir nechtasini tanlash, «Kategoriyasiz» / «Brendsiz», «Ko'rsatish (N)»;
tanlanganlar qidiruv ostida ✕ li chip bo'lib turadi, «Tozalash» hammasini olib tashlaydi; filtrlar
qidiruv so'zi va «Sotuvda bor» bilan birga ishlaydi).

**Kategoriya va brend tovarda** (Sozlamalar → Ko'rinish → «Tovarda kategoriya va brend», STANDART O'CHIQ —
o'chiq bo'lsa hamma narsa avvalgidek): katalog qatorlarida kod ostida, savat kartochkasida kod qatori oxirida,
Vitrinada rasm ustida (ixcham plitkada nom ostida). Nomlar kassa kirganda serverdan olinadi
(`GET /products/categories`, `GET /products/brands`), qurilmada saqlanadi; nomi kelmagan tovarda ko'rinmaydi.

**Skanerlash.**
- Bluetooth/USB skaner (klaviatura rejimi, HID) — Sozlamalar → «Bluetooth skaner» (standart yoqiq).
  «Shtrix-kod eng kam uzunligi» (standart 6) dan qisqa kod **jim e'tiborsiz qoldiriladi**.
- PM84 terminalining o'z skaneri — «Qurilmaning o'z skaneri (PM84)».
- Kamera — Android, iOS, macOS da; Windows da yo'q.
- «Skanerni sinash» — kod va katalogda bor-yo'qligini ko'rsatadi.
- Katalogda yo'q kod: «Mahsulot katalogdan topilmadi».

**Tarozi etiketkasi** (EAN-13 `PP CCCCC VVVVV K`): PP — prefiks (standart 20), CCCCC — tovar/PLU kodi,
VVVVV — gramm (dona etiketkasida — soni), K — nazorat raqami. **Narx etiketkadan emas, kassa katalogidan
olinadi.** Rongta yoki TM-A faol tarozi qilib tanlansa o'sha formatlar o'qiladi.

**Markirovkali tovar.** Oddiy shtrix-kodi skanerlansa «Markirovkali mahsulot» oynasi chiqadi va hech narsa
qo'shilmaydi — DataMatrix kodini skanerlash kerak: har kod 1 dona («Markirovka kodi qabul qilindi — 1 dona
savatda»), bir dona ikki marta o'tmaydi. Kodlar sotuvga `marking_codes` bo'lib ketadi.

**Tez tovarlar.** Klaviaturadagi «Tez» tugmasi (kompyuter yon paneli va Vitrina panelida) — «Tez sotiladigan
mahsulotlar», «Bir bosish — bir dona savatga». Ro'yxat Sozlamalar → Sotuv → «Tez sotiladigan mahsulotlar».
To'lovda «Top tovarlar» — so'nggi 30 kunning eng ko'p sotilgan 10 tasi (`GET /analytics/top-products`).

**Satrni o'zgartirish.** Bosish — klaviatura shu satrga yozadi; uzoq bosish — «Mahsulot haqida to'liq
ma'lumot»; surish — o'chirish. «Narxni o'zgartirish» minimal narxdan pastga tushmaydi («Minimal summa/narx…»).

**Aksiyalar** katalog bilan keladi va kassada internetsiz hisoblanadi: ustuvorlik, keyin chegirma kattaligi;
qo'shilmaydigan aksiya band qilgan satrga boshqasi tushmaydi; «faqat mijozga» aksiya mijoz tanlanganda.
Qo'lda chegirma aksiyadan keyin.

**Pog'onali narx** (`kind = TIERED`): bitta aksiyada cheksiz pog'ona — «1 kg 12 000, 2 kg dan 10 000,
3 kg dan 8 000». Kassa satrning MIQDORIGA mos **eng katta** pog'onani oladi (kg tovar uchun kilogramm,
dona uchun dona) va bir dona narxini shundan hisoblaydi; hech bir pog'ona mos kelmasa — oddiy narx. Qoida
server, kassa (`promotion_engine.dart`) va veb-kassada (`retail.js`) bir xil — uch hisob
`tests/data/tier_vectors.json` bilan solishtiriladi.

**Qoldiqsiz (minusga) sotish** — Sozlamalar → Sotuv → «Qoldiqsiz sotish (minusga)», **standart yoqiq**:
tugagan tovar ham sotiladi. O'chirilsa: «Mahsulot tugagan», miqdor qoldiqdan oshmaydi («Omborda faqat
@count dona bor»). Sozlama qurilmaniki.

**Tugma o'chirilganda kassa hech bir yo'l bilan qoldiqdan ortiq sotmaydi** (qat'iy nazorat; yoqiq turganda
— hech narsa cheklanmaydi, avvalgidek):
- **Hamma yo'l tekshiriladi:** savatdagi «+», miqdorni qo'lda yozish, klaviatura («Miqdor»), qayta
  skanerlash, qidiruv / vitrina / tez tovarlardan bir nechta dona qo'shish, tarozi yorlig'i.
- **Qoldiq jonli hisoblanadi:** serverdan kelgan qoldiq − shu kassa sotgan, lekin server qoldig'iga hali
  kirmagan tovar (oflayn navbatdagi sotuvlar ham) − **hamma** mijoz savatlaridagi miqdor. Ikki savat bitta
  qoldiqni bo'lishadi («Omborda 5 dona bor, shundan 3 donasi boshqa mijoz savatida»).
- **Tortma tovar grammigacha:** yorliq qoldiqqa sig'masa butunlay rad etiladi («Omborda faqat @count kg bor»);
  1 kg dan kam qolgan bo'lsa, qidiruvdan qo'shilganda satr shu qoldiq bilan ochiladi.
- **Qoldiq yozuvi umuman yo'q tovar — nol.** Server unga hech qachon qoldiq yubormagan (kirim qilinmagan):
  birinchi sotuvi qoldiqni minusga ochardi, shuning uchun sotilmaydi. Istisno: kassaga qoldiq umuman
  kelmaydigan bo'lsa (hisob hech bir omborni ko'rmaydi) — cheklov yo'q, avvalgidek.
- **Satr har doim kamaytiriladi**, hatto u allaqachon qoldiqdan oshib ketgan bo'lsa ham; faqat o'smaydi.
- **To'lovdagi yakuniy tekshiruv:** savat boshqa yo'l bilan qoldiqdan oshib qolgan bo'lsa (tugma yoqiq
  paytda to'ldirilgan, qayta ishga tushgandan keyin tiklangan, qoldiq sinxronlashda kamaygan) — sotuv
  yozilmaydi, «Qoldiq yetmaydi» oynasi qaysi tovardan nechta ortiqligini ko'rsatadi. Kassa hech narsani o'zi
  o'chirmaydi — kassir kamaytiradi. Boshqa savatdagi tovar bu yerda hisobga olinmaydi: kim birinchi to'lasa,
  tovar o'shaniki.
- **Chegarasi:** kassa faqat o'zi bilgan qoldiqqa tayanadi. Ikki kassa bir vaqtda (yoki biri oflayn) oxirgi
  donani sotsa, serverda minus chiqishi mumkin — server sotuvni qoldiq uchun rad etmaydi (oflayn sotuv
  yo'qolmasin). Mobil ilova buyurtmasi ham serverda rasmiylashadi, bu tugma unga tegmaydi.

Kodda: `HomeController` — «The strict stock guard» (`_freeStock`, `stockShortfalls`),
`InventoryRepository.sellableStock`; testlar `test/strict_stock_guard_test.dart`.

**Tovar darajasidagi istisno — `allow_negative`.** Sozlama o'chirilgan bo'lsa ham, server (1C `PRODUCT`
yoki admin panel tovar kartasi) `allow_negative: true` deb belgilagan tovar sotiladi va uning miqdori qoldiq
bilan cheklanmaydi. Kassirga ««@name» qoldig'i yo'q — minusga sotilmoqda» degan jim eslatma chiqadi, tovar
plinkasi o'chiq holda qoraymaydi. Bayroqsiz tovarlar va standart holat o'zgarmagan; bayroq `/sync/catalog`
bilan keladi (`docs/1C_RETAIL_API.md` — PRODUCT).

**Do'kon bu istisnoni o'zi ham yopadi — «1C ruxsat bergan tovar».** Sozlamalar → Sotuv →
«1C ruxsat bergan tovar» (`allowNegativeProducts`, standart **yoqilgan**): o'chirilsa, 1C ruxsat bergan
bo'lsa ham tovar qoldiqsiz sotilmaydi va miqdori qoldiqdan oshmaydi — qat'iy nazorat oddiy tovar kabi.
Tugma faqat «Qoldiqsiz sotish (minusga)» o'chirilganda faol (u yoqilganda bayroq hech narsani hal qilmaydi).
Menejer / asosiy kassir «Hammaga yuklash» bilan filialdagi hamma kassaga yuboradi
(`docs/BRANCH_SETTINGS.md`, kalit `allow_negative_products`). Eski kassa bu kalitni so'ramaydi — 404,
o'z sozlamasida qoladi.

**Tannarxidan past sotish taqiqi — «eng past narx».** 1C kirimni «tannarxidan past sotib bo'lmaydi» deb yuklasa
(`STOCK` → `allow_below_cost: false`, gibrid rejim), kassaga katalog bilan shu tovarning eng past narxi keladi
(`/sync/catalog` → `stocks[].min_price`, mahalliy `catalog_stocks.min_price` → `Product.minPrice`). Kassa:
- kassir chegirmasini (qator va umumiy) va qo'lda yozilgan narxni shu narxda to'xtatadi («Minimal narx: …»);
- sotuvni yakunlashda yana tekshiradi: qator summasi (aksiya va chegirmadan keyin) «eng past narx × miqdor» dan
  kam bo'lsa sotuv YAKUNLANMAYDI — «Tannarxidan past sotib bo'lmaydi» oynasi qaysi tovar, eng past narx va hozirgi
  summani aytadi. Ro'yxat narxining o'zi yoki aksiya chegaradan past bo'lsa ham shunday — kassir narxni ko'taradi
  (qatordagi narx maydoni) yoki chegirmani kamaytiradi. Rahbar paroli bu to'siqni OCHMAYDI — taqiqni 1C qo'yadi va
  1C olib tashlaydi (`allow_below_cost: true`) yoki kirim sotilib bo'lgach o'zi ketadi.
Taqiq yo'q tovarda hech narsa o'zgarmaydi. Eski kassa `min_price` ni o'qimaydi — yangilanmaguncha avvalgidek sotadi;
bunday sotuv serverda rad etilmaydi, admin panelda «Sotuvlar» → «TANNARXDAN PAST» bo'lib ko'rinadi. Kodda:
`HomeController.priceFloorBreaches` / `explainPriceFloor`, `SellerController` (yakuniy tekshiruv); testlar
`test/strict_stock_guard_test.dart` («the price floor»).

**Paketlar.** To'lovdagi «Paket» qatori («Paketsiz» / paket turi) — Sozlamalar → «Paketlar» da paket
tovarlari tanlanganda chiqadi; filialga «Hammaga yuklash» mumkin.

**To'plam (sovg'a to'plami).** 1C yuklagan to'plam (`BUNDLES.md`) kassada oddiy tovar kabi turadi, lekin
**«To'plam»** belgisi bilan (qidiruv qatori, savat qatori; vitrinada — sovg'a belgisi). Bitta kod skanerlanadi —
savatga **bitta qator** tushadi; qatorni uzoq bosganda («Qator ma'lumoti») ichidagi tovarlar ro'yxati ko'rinadi.

- **Mijoz cheki** — bitta qator (to'plam nomi, soni, narxi); ichidagi tovarlar yozilmaydi.
- **Fiskal chek** — ichidagi har tovar o'z IKPU kodi bilan alohida qator; to'plam narxi ularga bir xil foizda
  bo'linadi (yig'indidan arzon bo'lsa — chegirma, qimmat bo'lsa — ustama), jami to'plam narxiga aynan teng.
  Soliq saytida QR ochilganda ham ichidagi tovarlar ko'rinadi. Ichidagi tovarlardan biri kassa katalogida bo'lmasa
  yoki kodi yo'q bo'lsa — to'plam fiskal chekka kirmaydi (kodsiz tovar kabi).
- **Qoldiq** — to'plamning o'z soni kamayadi (qat'iy nazoratda oddiy tovar kabi). Ichidagi tovarlar qoldig'ini
  server hisoblaydi: to'plamda turgan tovar kassada kamroq ko'rinadi (100 ta, 2 tasi to'plamda → 98).
- **Qaytarish** — faqat butun to'plam; fiskal qaytarish cheki ham ichidagi tovarlar bo'yicha.
- To'plamlar faqat yangilangan kassaga keladi (kassa katalogni `bundles=1` bilan so'raydi) — eski kassa ularni
  ko'rmaydi. Kod: `lib/app/services/set_split.dart` (bo'lish — server bilan bir xil hisob),
  `FiscalLine.parts`, `Product.setItems`; test `test/gift_set_test.dart`.

## 5. To'lov

**Kassalar.** To'lov qatorlari — kompaniya kassalari (`/cashboxes/`: «NAQD PUL», «UZCARD»…), har biri
o'z qatori. «Qolgani» — qolgan summani shu qatorga qo'yadi va boshqalari o'zgarsa moslashadi. Bir nechta
qator to'ldirilsa — aralash to'lov («Ko'p usulda to'lov»). «Mijoz berdi» / «Aniq» tez tugmalari.

**To'lov turi kassa NOMIDAN aniqlanadi** (serverga `payment_type`):

| Nomida bo'lsa | `payment_type` |
|---|---|
| bonus, бонус, keshbek, cashback, кешбэк | `BONUS` (kassasiz) |
| click, payme, uzum, humo, uzcard, karta, card, terminal, visa, master | `CARD` |
| перечис, o'tkaz, otkaz, transfer, bank | `TRANSFER` |
| boshqa hammasi | `CASH` |
| to'lanmagan qoldiq (mijoz tanlangan) | `DEBT` qatori o'zi qo'shiladi |

**Qaytim** faqat naqd kassadan (nomida NAQD/НАЛ/CASH yoki turi noma'lum); karta (KARTA, CARD, PLASTIK,
UZCARD, HUMO), mobil (CLICK, PAYME, APELSIN, MOBIL) va keshbek qaytim bermaydi — ortiqcha to'lov
«To'lov summadan oshib ketdi». Qaytim bo'lsa «Qaytim bering» oynasi; sotuv «Qaytim berildi» dan keyin
saqlanadi. «Pul sanash» — kupyuralar bo'yicha sanab chek summasi bilan solishtiradi (hech narsani o'zgartirmaydi).

**Nasiya (qarzga) sotish.**
- Qurilma sozlamasi «Qarzga (nasiya) sotish» — **standart o'chiq**. O'chiq bo'lsa kam to'lov «Yetmayapti»,
  tasdiq yopiq («Qarzga sotish o'chirilgan — to'liq to'lov kerak (Sozlamalar → Qarzga sotish)»).
- Mijoz shart: «Qarzga sotish uchun mijozni tanlang» («Naqd xaridor (mijozsiz)» mijoz emas).
- «Qarzni qaytarish sanasi» (3 kun / 1 hafta / 2 hafta / 1 oy / «Boshqa sana») — **majburiy**, faqat kompaniya
  `/sync/catalog` → `settings.debt_due_required: false` qilgan bo'lsa ixtiyoriy (kalit kelmasa ham majburiy).
  Yo'q bo'lsa: «Qarzni qaytarish sanasini tanlang — bu kompaniyada majburiy».
- «Kassir izohi» → sotuv `comment`. Sana faqat qarz qolgan sotuvda yuboriladi (`debt_due_date`, `yyyy-MM-dd`).

**Keshbek bilan to'lash** (serverda `BONUS`). Kompaniya `settings.bonus_pay_enabled` o'chirmagan, mijozda
balans bor bo'lsa summa ostida bitta qator: «Ishlatish» (ruxsat etilganicha), pul kam bo'lsa
«Yetmaganini yopish», ✕ — olib tashlash. Chegara `settings.bonus_pay_max_percent` (chekning ko'pi bilan
N %; 0 — cheklovsiz). Saqlashdan oldin balans **jonli** so'raladi (`GET /customers/{id}/summary`, 4 s):
javob bo'lmasa «Keshbek bilan to'lash uchun server bilan aloqa kerak…» — keshbeksiz to'lanadi. Muddatli
keshbekda «@sum so'm @date gacha amal qiladi» (oxirgi 3 kunda qizil). Keshbek qismiga kassa yo'q, fiskal chekda
naqdsiz hisoblanadi.

**Valyutada savdo** (`docs/MULTI_CURRENCY.md` 10-bo'lim). Faqat `settings.currency_sale.enabled == true` VA
kamida bitta kurs bo'lsa. Savat ustida «Savat valyutasi» menyusi («1 USD = … so'm»; 24 soat va eskiroq kurs
qizil). Pul shu valyuta kassalariga olinadi («So'mda ham olish» so'm qatorlarini ham ko'rsatadi); qaytim
standart so'mda, «Qaytim:» da valyutani tanlash mumkin. Kurs — oxirgi sinxronizatsiyaniki (oflaynda ham).
Sotuv summalari baribir so'mda yuboriladi, valyuta maydonlari (`currency`, `currency_rate`, `*_cur`,
`change[]`) faqat valyuta ishlatilganda qo'shiladi.

**Valyutada yuklangan narx** (`docs/MULTI_CURRENCY.md` 11-bo'lim). 1C narxni dollar / yevro … da yuborsa server uni
amaldagi kurs bilan so'mga o'girib `prices[].price` da beradi — kassa avvalgidek shu so'mdagi narx bilan sotadi
(kurs o'zgarsa server narxni qayta hisoblaydi, tovar deltada keladi). Savat dollarga o'tkazilsa narx kurs bilan
dollarga qaytadi (10.00 USD → 128 505 so'm → 10.00 USD). Asl narx (`price_cur`, `price_currency`) faqat ko'rsatiladi:
qidiruv natijasida so'mdagi narx ostida kichik «10.00 USD» va tovar ma'lumoti oynasida «Valyutadagi narx (1C)».
Kassaning pul hisobi o'zgarmagan.

**Chek va E-POS tugmalari** (to'lov panelida): «Chek chiqarish» (faqat kompyuterda, standart yoqiq) va
«E-POS fiskal» (filialda fiskal modul bo'lsa; har sotuvdan keyin yana yoqiladi).

**«Sotish» bosilganda** tartib bilan tekshiriladi: summa > 0; sotish huquqi; ortiqcha to'lov; nasiya qoidalari;
keshbek; kassa bor («Kassa topilmadi — sozlash uchun qayta kiring»); sotuv nuqtasi tanlangan («Sotuv nuqtasini
tanlang — tanlanmaguncha sotib bo'lmaydi»); smena ochiq va nuqta boshqa qurilmada emas (jonli ulanish
bo'lmasa shu yerda 2 s ichida qayta so'raladi). Keyin:
1. Savatga yangi `external_id` biriktiriladi (sotuv paytida dastur yopilsa ham savat ikki marta sotilmaydi —
   «Bu savat allaqachon sotilgan…»).
2. Sotuv qurilma bazasiga yoziladi (har doim).
3. **Internet bo'lsa** darhol `POST /sync/pos` (eski navbat ham birga), 4 s kutadi:
   qabul qilinsa — serverning «№…» raqami; **rad etilsa — qurilmadagi yozuv o'chiriladi va serverning o'z
   so'zi chiqadi** (savat joyida qoladi).
4. **Internet yo'q yoki 4 s javob bo'lmasa** — sotuv navbatda qoladi, keyin o'zi yuboriladi.
5. Fiskal chek (modul bo'lsa) va qog'oz chek; «Sotuv muvaffaqiyatli yakunlandi».

## 6. Oflayn navbat va sinxronizatsiya (dasturchi uchun)

**Sotuv navbati** (`POST /sync/pos`, idempotent `external_id` bo'yicha). Tana:
`{device_uuid, sales: [...], returns: [...]}`, javob har element uchun `created` / `duplicate` / `error`.
Sotuv elementi: `external_id`, `customer_id`, `station_id`, `cashbox_id`, `warehouse_id`, `total_amount`,
`discount_amount`, `sold_at` (kassa vaqti, zonasiz), `items[]` (`product_id`, `quantity` — tarozi tovarida kg,
3 xonagacha; `price`, `discount`, `amount` — yalpi), `payments[]` (`payment_type`, `amount`, `cashbox_id`).
Faqat kerak bo'lganda qo'shiladi: `promo_discount` (+ satrda `promotion_id`, `promotion_name`),
`cash_received` / `change_amount` (qaytim bo'lsa), `debt_due_date`, `comment`, `marking_codes`, valyuta maydonlari.
Oddiy sotuv payload'i shu sabab o'zgarmaydi.
- Navbat eskisidan boshlab 50 tadan yuboriladi. Tarmoq xatosi — jim to'xtaydi, keyin qayta.
- Rad etilgan sotuv navbatda qoladi; **10 marta** rad etilsa `FAILED` — o'zi qayta yuborilmaydi,
  «Sotuvlar» da «Yuborilmadi» + «Qayta yuborish» (o'sha `external_id` bilan).
- **Jami har doim qatorlardan** (2026-12-15): `total_amount` = Σ `items[].amount` − `discount_amount` — server aynan
  shuni tekshiradi (`TOTAL_MISMATCH`). Tortma qator tiyingacha aniq ketadi (0,495 × 44 900 = 22 225,50), kassir esa
  butun so'm oladi va har qator o'zi yaxlitlanadi (22 226) — ikki tortma qatorda farq 1 so'mga yetadi. Kassa bu
  farqni bitta to'lov qatoridan oladi (avval `DEBT`, keyin `CASH`, oxirida oxirgi qator — `ExactMoney.settle`,
  `rounded:`) va `cash_received` / `change_amount` ga yozadi: mijoz to'lagani va fiskal chek o'zgarmaydi (butun so'm,
  qatorlar yig'indisi), hisob esa tiyingacha aniq. Avvalgi versiyada shunday sotuv butun so'mdagi jami bilan yozilib
  rad etilgan: u yuborish paytida o'zi tuzatiladi (`SalesQueue._payload`), `FAILED` ga tushganlari esa dastur har
  ishga tushganda bir marta navbatga qaytadi (`requeueTotalMismatch`) — kassir hech narsa bosmaydi.
- **Kartada aniq summa** (2026-12-15): yaxlitlash farqi karta / o'tkazma qatoriga tushsa (naqd ham, qarz ham yo'q),
  hisobga shu qatorning aniq summasi yoziladi (66 678 emas, 66 676,50) — karta qaytim bermaydi, shuning uchun to'lov
  oynasi «To'landi» yonida **«Terminalda yechiladi: 66 676,50»** ni ko'rsatadi (`ExactMoney.exactCharge`, sotuv
  yoziladigan qoidaning o'zi): kassir terminalda shuni yechsa bank ko'chirmasi sotuv bilan tiyingacha teng chiqadi.
  Bonus (keshbek) qatori yaxlitlashni faqat boshqa qator ko'tara olmaganda oladi. Fiskal chek butun so'mda qoladi.
- Navbat qachon yuboriladi: aloqa qaytganda (keyin 5 / 15 / 40 s da qayta), dastur oldinga chiqqanda,
  katalog yuklangandan keyin, har 2 daqiqada. «Saqlangan sotuv yuborildi: …» xabari chiqadi.
- Savatdan o'chirilganlar (`POST /cart-removals/`, `docs/CART_REMOVALS.md`) shu paytlarda, sotuvlardan keyin.

**Aloqa holati.** Ikki narsa: operatsion tizim tarmoq bormi va oxirgi so'rov serverga yetdimi. So'rov
yetmasa 30 soniya «oflayn» deb hisoblanadi (sotish tugmasi kutib qolmasligi uchun), keyin yana urinadi.

**Katalog** (`GET /sync/catalog?updated_after=&limit=5000&offset=`):
- Birinchi marta to'liq (snapshot), keyin delta (`updated_after` = oldingi javobning `server_time`).
  Deltada `deleted_at` / `is_active: false` qatorlar kassadan ham o'chiriladi.
- To'liq snapshot faqat **hamma sahifa olinsa** va javobda `server_time` hamda har to'plam uchun
  `has_more` bo'lsa, server bermagan qatorlarni o'chiradi (yarim javob katalogni o'chirib yubormaydi).
- `catalog_epoch` o'zgarsa (kompaniya katalogi tozalangan) delta tashlanadi va to'liq olinadi.
- Birinchi sahifadagi `default_warehouse_id` va `settings` (`bonus_pay_*`, `bonus_expiry_*`,
  `debt_due_required`, `currency_sale`) saqlanadi.
- Narx: shu filial qatori → boshqa filial qatori → filialsiz qator. Qoldiq omborlar bo'yicha yig'iladi.
- Qachon: kirishda; har 15 daqiqada delta (internet bo'lsa); aloqa qaytganda va qo'lda «Katalogni yangilash»
  da to'liq; jonli `changed` hodisasida delta.
- Mahsulot qatoridan: `id`, `external_id`, `name`, `sku`, `category_id`, `brand_id`, `unit`, `mxik_code`,
  `package_code`, `gtin`, `vat_rate`, `is_marked`, `is_weighted`, `barcodes`, `prices[]` (`branch_id`,
  `price`, `currency`, `scale_plu`), `thumb_url`/`images`; mijozdan `balance`, `bonus_balance`, `balances[]`,
  `is_corporate`, `corporate_*`; aksiyalarning qoidalari (`kind`, `scope`, `buy_qty`, `priority`, `stackable`,
  `customer_only`, `days_of_week`, `time_from/to` …).

**Jonli ulanish** (`wss://market.mxsoft.uz/api/v1/realtime/ws?token=…`, `docs/REALTIME.md`). Sozlamalar →
Sotuv nuqtasi → «Jonli ulanish» (standart yoqiq). `hello` (cursor) → hodisalar; har 45 s `ping`. Uzilsa
2 → 30 s oraliq bilan qayta ulanadi, oraliqda va sozlama o'chiq bo'lsa har 30 s
`GET /realtime/events?since=<cursor>`. Socket faqat xabarchi — ma'lumot oddiy HTTP bilan olinadi.

| Hodisa | Kassa nima qiladi |
|---|---|
| `changed` (`products`/`prices`/`barcodes`/`stocks`) | katalog delta |
| `changed` (`customers`) | mijozlar |
| `changed` (`cashboxes`) | kassalar ro'yxati |
| `catalog_reset` | to'liq katalog (yo'qolmaydigan majburiyat sifatida saqlanadi) |
| `station` | o'z nuqtasining smenasi / bandligi |
| `stations` | sotuv nuqtalari ro'yxati |
| `receipt_template` | filial chek shabloni |
| `branch_setting` | filial umumiy sozlamalari |
| `user` (`user_id` o'ziniki) | profil qayta o'qiladi (huquqlar) |
| `customer_order` | «Buyurtmalar» va «Yig'ish» ro'yxati yangilanadi |

**Qurilma signali** (`POST /devices/checkin`, admin «Qurilmalar» va «Ish sessiyalari»): har kirish va har
ishga tushishda (`start: true` — ish sessiyasi), keyin har 5 daqiqada. Tana: `device_uuid` (= `device_id`),
`name` (kompyuter nomi / Android modeli), `platform`, `model`, `os_version`, `app_version`, `app: "mxsale"`,
`start`, `is_testing`. Xato jim o'tadi, ochilmagan sessiya keyingi signalda yuboriladi.

**Xatolar jurnali serverga** (`POST /devices/logs`, admin «Kassa xatolari» — faqat SUPERADMIN; 2026-12-07): kassa o'z
xatolar jurnaliga (`logs/crash.log`) yozgan har yozuvni — dastur xatosi, ishga tushish (`start`), oldingi seansning
to'satdan yopilishi (`abort`), tashlab yuborilgan skan sababi (`scanner`) — FONDA, yozuvdan ~2 soniya keyin yuboradi
(`crash_log_shipper.dart`). Sotuv yo'lida hech narsa kutmaydi. Internet yo'q yoki kirilmagan bo'lsa yozuv navbatda
(lokal bazada, eng yangi 200 tasi) turadi va qurilma signali bilan birga (har 5 daqiqada, kirishda) ketadi. Tana:
`device_uuid`, `device_name`, `platform`, `os_version`, `app_version`, `entries[{key, at, kind, message, stack}]`;
javobdagi `keys` — qabul qilinganlar (kassa ularni navbatdan o'chiradi). Eski server 404 bersa kassa keyingi ishga
tushishgacha qayta so'ramaydi. Soatiga 500 tadan ortiq yozuv yuborilmaydi (aylanib qolgan xato tarmoqni band qilmasin).

**Lokal sotuv jadvallari indekslari** (`AppDatabase.ensureIndexes`, 2026-12-07): kassadagi sotuvlar o'chirilmaydi
(sotuvlar jurnali, fiskal chekni qayta yuborish, qaytarish shu qatorlarga tayanadi), shuning uchun `local_sales`,
`local_sale_items`, `local_payments`, `sync_queue_entries` ga indekslar baza ochilgandan KEYIN fonda quriladi
(`beforeOpen` da emas — ishga tushish bazani cheklangan vaqt kutadi). 300 000 sotuvda o'lchangan: sotuvlar ro'yxati
185 ms → 0,2 ms, chek qatorlari 91 ms → 0,2 ms.

**Sotuv nuqtasini egallash** (`docs/STATIONS.md`): kirishda `POST /stations/{id}/occupy {device_id}` —
`409` bo'lsa kirish rad etiladi; har 60 s `/heartbeat` (javobdagi `is_open` — smena holati); chiqishda
`/release`. Server 5 daqiqa signalsiz nuqtani o'zi bo'shatadi. Tanlangan nuqta qurilmaning sozlamasi.

## 7. Mijozlar

«Mijozlar» oynasi: «Jami» / «Qarzdorlar» / «Jami qarz», chiplar «Barchasi» / «Qarzdorlar» / «Haqdorlar».
Qidiruv nom, telefon, manzil va guruh bo'yicha (maydon yozuvi «Ism bo'yicha qidirish» bo'lsa ham).
Ro'yxat katalog sinxronizatsiyasidan — oflaynda ham bor; boshqa joyda ochilgan mijoz jonli hodisa yoki
yangilash bilan keladi.

- **Mijoz qo'shish** — «Nomi», «Mijoz turi» («Oddiy mijoz» / «Korporativ mijoz»), «Telefon», «Manzil»,
  «Izoh (ixtiyoriy)» → `POST /customers/` (`name`, `phone_number`, `address`, `comment`, `kind`). Internet
  kerak («Internet yo'q — mijoz saqlanmadi»).
- **QR orqali biriktirish** — mijoz ilovasidagi QR (60 soniya amal qiladi; savatga skanerlansa ham
  ishlaydi) → `POST /customers/attach-by-qr {qr_payload}`. `X-Attach-Result`: `EXISTING` — «Mavjud mijoz»,
  `CREATED` — «Yangi mijoz», boshqa — «Biriktirildi»; mijoz shu sotuvga tanlanadi, qarzi/haqi ko'rsatiladi.
  Xatolar: 400 — «QR eskirgan yoki noto'g'ri…», 401 — «Sessiya tugagan — qayta kiring», 403 — «Sizda mijoz
  qo'shish huquqi yo'q», 404 — «Mijoz hisobi topilmadi yoki bloklangan»; internetsiz — «Internet yo'q — QR
  orqali biriktirish uchun aloqa kerak». Omborchida ishlamaydi. Bu yo'l `can_sell` o'chiq kassirda ham ochiq.
  (Do'konda tasdiqlash qoidasi — `docs/TELEGRAM_SHOP.md` 2a — shu skaner orqali server tomonida.)
- **Xaridlar tarixi** — `GET /customers/{id}/summary` (balans, keshbek, jami xarid/qaytarish/to'lov) va
  `GET /customers/{id}/history` (chiplar «Hammasi» / «Qarzga» / «To'langan» / «Qaytarishlar» / «To'lovlar»).
- **Qarzni to'lash** → `POST /customers/transactions` (`transaction_type: PAYMENT`, `amount`, `cashbox_id`;
  bir nechta so'm kassasi bo'lsa «Kassa» tanlanadi, aks holda server filial kassasini qo'yadi). Qolgan
  qarzdan ko'p bo'lmaydi («…avans qabul qilinmaydi»), qarzi yo'q mijozdan olinmaydi. Valyutadagi qarz —
  valyuta chipi va «So'mda to'lash» (`currency`, `received_*`). **Faqat internet bilan** («Qarz to'lash uchun
  internet kerak») — takroriy urinish ikki marta yozmasligi uchun.

## 8. Qaytarish, storno, sotuvlar jurnali

**«Sotuvlar»** — serverdagi cheklar (`GET /sales/`, jami `GET /sales/summary`) va shu kassaning hali
yuborilmagan / rad etilgan sotuvlari («Yuborilmoqda», «Yuborilmadi», «Qayta yuborish»). Davr: «Bugun» /
«7 kun» / «30 kun» / «Sana». Kimniki: «Meniki» / «Hamma kassirlar» / «Kassir…» — oddiy kassir faqat
o'zinikini ko'radi (`mine=true`). Filtrlar «Qarz», «Fiskal chek yo'q», «Qaytarilganlar» (qaytgan tovarlar
yig'indisi bilan). Chekni qayta chiqarish — «Kvitansiya» → «Chek chiqarish» (kompyuterda). Chek ichida
«Savatdan o'chirilganlar» (`GET /cart-removals/?sale_id=`) — asosiy kassir va rahbarlarga.

**Chek raqami bilan topish:** «Chek raqami — qaytarish uchun» → «Topish» (`GET /sales/lookup/{raqam}` —
TezSavdo id, kassa `external_id` yoki 1C raqami); chek kodi skanerlansa ham ochiladi.

**Qaytarish** («Mahsulotni qaytarish»: tovarni skanerlash yoki «Hammasini qaytarish» → «Qaytarish»).
- Asosiy kassir, admin, CEO, menejer — o'zi. Oddiy kassirda tugma qulf belgili: oyna ochilishidan oldin
  «Qaytarishni tasdiqlash» (asosiy kassir, supervayzer, menejer yoki admin login-paroli, `action: return`,
  bir marta).
- Pul qayerdan: «Pul qaysi kassadan qaytadi» (standart — sotuv kassasi), «Qarzdan ayirish» (mijoz qarzi bo'lsa,
  avval qarzdan), keshbekka (keshbek bilan to'langan qismgacha). Taqsimot summaga teng bo'lishi shart.
- Yuborish: `POST /sync/pos` `returns` — **navbatga tushmaydi**, faqat internet bilan («Internet yo'q — sotuv
  yuborilmadi, qayta urining»); rad etilsa hech narsa saqlanmaydi. Muvaffaqiyat — «Qaytarish qabul qilindi»,
  keyin fiskal qaytarish cheki (modul bo'lsa).
- Tarozi tovari qaytarishda kg da (`docs/MAIN_CASHIER.md`).

**Qaytarishni bekor qilish** — «Qaytarish bekori» → `POST /returns/{id}/cancel` (sababi ixtiyoriy; oddiy
kassirga o'sha tasdiq). Fiskal qaytarish cheki chiqqan bo'lsa bekor qilinmaydi.

**Chekni bekor qilish (storno)** — «Bekor qilish» → `POST /sales/{id}/cancel` («Sabab (ixtiyoriy)»). Faqat
asosiy kassir va rahbarlarga, serverga yetgan, bekor qilinmagan, qaytarishi yo'q chekda. Hali yetmagan chek:
«Bu chek hali serverga yetmagan…». Server rad etsa uning o'z so'zi ko'rsatiladi.

**Sotuvni o'chirish** kassada yo'q — uni faqat administrator admin panelda (sotuv kartasi → «O'chirish») yoki 1C
(`SALE_DELETE`) qiladi. O'chirilgan sotuv kassada oddiy «Bekor qilingan» chek bo'lib ko'rinadi (serverda holati
`CANCELLED`, yonida `removed_at` belgisi); admin panelda — «O'CHIRILGAN». 1C qaytarishi bor sotuvni o'chirsa, shu
sotuvning qaytarishlari ham bekor bo'ladi (kassada — bekor qilingan qaytarish); fiskal cheki chiqqan qaytarish bo'lsa
server o'chirishni rad etadi.

## 9. Smena va hisobotlar

- **«Kassa yopiq»** ekrani (smena yopiq bo'lsa kassir shu yerga tushadi): «"@name" smenasi yopiq…»;
  dastur o'zi tekshirib turadi va ochilishi bilan kassaga qaytadi. «Smenani ochish»: asosiy kassir va
  rahbar — o'z paroli bilan; oddiy kassir uchun asosiy kassir / menejer / admin / superadmin shu yerda o'z
  login-paroli bilan (`X-Supervisor-Grant`). «Chiqish» ham bor.
- **Profil → «Hisobotlar»:** «Dasturni bloklash», «Mening hisobotlarim», «Sotuv nuqtalari va xodimlar»
  (`GET /stations/report`, X hisobot darvozasi bilan), «Kassalar va smenalar» (faqat asosiy kassir va rahbar —
  filialdagi har kassani ochish/yopish; band kassani yopishda «Kassada hozir @who ishlamoqda…»), «X hisobot»
  (`GET /stations/{id}/reports/x` — smena ochiq qoladi), «Z hisobot — smenani yopish»
  (`POST /stations/{id}/reports/z` — raqamlanadi va smena yopiladi).
- Profilda yana: filial, ombor, lavozim, «Tahrirlash» (email, telefon, parol — joriy parol bilan,
  `PATCH /user-manager/{id}`).

## 10. Buyurtmalar (kassir) va yig'ish

**«Buyurtmalar»** — mijoz ilovasi / Telegram buyurtmalari. Ko'radi: `SUPERADMIN`, `ADMIN`, `MANAGER`,
`CASHIER`, `SALESMAN` (omborchi emas). Guruhlar «Yangi», «Qabul qilingan», «Tayyor», «Yakunlangan»
(`GET /orders/desk?group=`, `GET /orders/desk/{id}`). Amallar: «Qabul qilish» (`POST /orders/{id}/accept` —
buyurtma mijoz qarziga sotuv bo'ladi), «Rad etish» (`/reject`, qaytarib bo'lmaydi), «Tayyor»
(`/status READY` — kuryerlarga taklif), «Olib ketdi» (`DELIVERED`). Yangi buyurtma jonli hodisa bilan keladi.

**«Yig'ish»** (faqat `PICKER`): «Navbat» / «Menda» / «Yig'ilgan». `GET /orders/picking`, «Olish»
(`/claim`; boshqa yig'uvchi olgan bo'lsa «Buyurtmani boshqa yig'uvchi olib qo'ydi»), skaner (`/scan`), qator
holati (`PATCH …/items/{id}`: «Topildi», «Qisman», «Yo'q», «O'rniga»), «Navbatga qaytarish» (`/release`),
yakun (`/complete`) — hamma qator hal bo'lmaguncha yopiq. Yig'ilgan buyurtma kassirga o'tadi.

## 11. Omborchi: etiketka, kirim, sanoq

- **«Yuborish» → «Etiketkaga yuborish»** — savatdagi tovarlar MXManager «Kelganlar» sahifasiga boradi
  (`POST /label-requests/`, `docs/LABEL_REQUESTS.md`). **Qoldiqqa ta'sir qilmaydi**; savat tozalanadi.
- **«Kirim (markirovka)»** — markirovka kodlari Asl Belgi milliy reestrida tekshiriladi (oq/qora) va 1C ga
  backend ko'prigi orqali yuboriladi (`/bridge/onec/hs/mark/api/input_marks`); oddiy tovar skanerlansa
  miqdor va narx so'raladi va 1C kirim hujjati bo'lib ketadi (`/bridge/onec/hs/api/Orders/add_order_stock`,
  filialning 1C kodi va xodimning 1C id si kerak). «Kirim tarixi» — qurilmada.
- **«Sanoq (qoldiqni tekshirish)»** — skanerlangan tovarning nomi va qoldig'i; omborlar bo'yicha
  `GET /warehouses/stocks?product_id=`. Hech narsani o'zgartirmaydi.

## 12. Menejer paneli («Boshqaruv paneli»)

Faqat `MANAGER` ning bosh ekrani. Davrlar: Bugun / 7 kun / 30 kun (standart) / Bu oy / Bu yil / Davr tanlash;
«Butun kompaniya» (`branch_id=0`).

| Tab | Manba |
|---|---|
| «Umumiy» | `GET /analytics/overview` |
| «Tovarlar» | `GET /analytics/products` |
| «Mavsum» | `GET /analytics/seasonality` |
| «Qoldiq» | `GET /analytics/stock`, `GET /analytics/recommendations` |
| «Xodimlar» | `GET /user-manager`; `PATCH /user-manager/{id}`: «Bloklash», «Asosiy kassir qilish…», «Chegirma huquqini berish…», «Sotishga ruxsat berish» / «Sotishni o'chirish…» |
| «Kassalar» | `/cashboxes/` tartibi — `POST /cashboxes/reorder` |
| «Sotuv nuqtalari» | `/stations/` qo'shish/tahrir/o'chirish, `/stations/report`, jonli `/stations/live`, ochish/yopish/bo'shatish |
| «Ruxsatlar» | asosiy kassirga ochiladigan sozlama bo'limlari → filialga «Hammaga yuklash» |

Admin, rahbar va boshqa menejerlarni bu yerda boshqarib bo'lmaydi («…faqat admin boshqaradi»).

## 13. Sozlamalar

**Kim nimani ko'radi:** menejer, admin, CEO — hammasi. Oddiy kassir — «Ko'rinish», «Klaviatura»,
«Dasturchi», fiskal modul (smena tugmalarisiz), «Ilova haqida». Asosiy kassir — menejer «Ruxsatlar» da
bergan bo'limlar (standart: ko'rinish, skanerlash, kiosk, klaviatura, printer, paketlar, sotuv nuqtasi, fiskal,
sotuv, tarozi). Cheklangan kirishda «To'liq kirish» — rahbar login-paroli. Kirish sahifasidagi sozlamalar
eshigi ham rahbar tasdig'i bilan.

| Bo'lim | Asosiy sozlamalar |
|---|---|
| «Ko'rinish» | «Mavzu» (tizim/yorug'/qorong'i), «Sotuv ekrani ko'rinishi» (Klassik / Vitrina / Supermarket / Kategoriya menyusi / Tez tugmalar / Yirik va kontrast), «Tovarda kategoriya va brend» (standart o'chiq), «Yengil rejim» (Windows da standart yoqiq), «Til» |
| «Skanerlash» | «Bluetooth skaner», «Qurilmaning o'z skaneri (PM84)», «Shtrix-kod eng kam uzunligi», «Skanerni sinash», «Uzluksiz skanerlash», tebranish, ovoz, «Asl belgi tekshiruvi» |
| «Bosh ekran (Launcher)» | faqat Android (PM84): kassani bosh ekran qilish, ruxsat etilgan ilovalar — rahbar paroli bilan |
| «Kiosk rejimi (kompyuter)» | kompyuterda: to'liq ekran, avtoishga tushish, «Dasturdan chiqish» parol bilan; «Avto-bloklash» |
| «Klaviatura» | «Maxsus klaviatura» — suzuvchi ekran klaviaturasi (kompyuter, standart o'chiq) |
| «Printer» | kompyuterda; 14-bo'lim |
| «Paketlar» | «Paket turlari», «Hammaga yuklash» |
| «Sotuv nuqtasi» | qaysi nuqtadan sotadi (tanlash/o'zgartirish rahbar paroli bilan), «Jonli ulanish» |
| «Sotuv» | fiskal modul, «Qoldiqsiz sotish (minusga)» (yoqiq), «1C ruxsat bergan tovar» (yoqiq), «Qarzga (nasiya) sotish» (o'chiq), «Markirovkani onlayn tekshirish» (o'chiq), «Tez sotiladigan mahsulotlar» |
| Tarozilar | ShtrixPrint, «Rongta RLS tarozi», «TM-A tarozi» |
| «Ma'lumotlar» | «Ma'lumotlarni tozalash» (savat, tarix, tablar, sozlamalar standartga), «Hard Reset» |
| «Dasturchi» | «API loglari» (xotirada, 200 tagacha, maxfiy sarlavhalar yashirilgan; kirish sahifasida shiorni uzoq bosish). Reliz versiyada katta javobning faqat boshi (200 KB) saqlanadi — to'liq saqlash sahifa tepasidagi tugma bilan shu seans uchun yoqiladi (yoqilganda kassa sekinroq) |
| «Ilova haqida» | versiya, «Xato jurnali» (`logs/crash.log`, 512 KB da almashadi; yozuvlar serverga ham boradi — admin «Kassa xatolari»), «Yangilanishni tekshirish» (Windows) |

Sozlamalar **qurilmaniki** (har kassa o'ziniki). Filial bo'yicha umumiy faqat uchtasi (`docs/BRANCH_SETTINGS.md`,
`GET/PUT /branch-settings/{key}`): `packet_barcodes` (paketlar), `settings_access` (asosiy kassir bo'limlari) va
`fiscal_rules` (E-POS qoidalari: javobni kutish, rad etilgan cheklarni qayta yuborish);
chek shabloni alohida (14-bo'lim). Ularni asosiy kassir va rahbar «Hammaga yuklash» bilan yuboradi, kassalar
kirishda, yangilashda va jonli hodisada oladi.

**Hard Reset** — qurilmadagi HAMMA narsa o'chadi: katalog, sessiya, sozlamalar va **hali yuborilmagan
sotuvlar navbati ham**; qurilma raqami yangilanadi. Oldin «Sotuvlar» da «Yuborilmoqda» / «Yuborilmadi» chek
yo'qligini tekshiring.

## 14. Chop etish, chek shabloni, fiskal modul, tarozilar

**Qog'oz chek — faqat kompyuterda** (Windows/macOS). «Chop etish usuli»: «Klassik» (standart; printer drayveri
orqali), «ESC/POS» (xom ma'lumot), «Native» (tizim shriftlari), «TPrints» (alohida yordamchi xizmat — Windows da
dastur bilan birga, jim ishga tushadi; tarmoqda «Qidirish»), «Rasm + navbat» (chek rasm bo'lib, 3 urinish).
Printer: «Avtomatik» (nomida XPrinter → tizim standarti → birinchi printer) yoki aniq printer; USB/tarmoq
printerlari operatsion tizimga o'rnatilgan bo'lishi kerak. Qog'oz 58/80 mm (printer nomi/drayveridan).
«Sinov cheki». Nusxa soni sozlamasi yo'q. Chop etilmasa sotuv saqlangan qoladi, xabar «Chek chop etilmadi —
printerni tekshiring»; aniq rad bo'lsa ESC/POS bilan bir marta qayta urinadi, vaqt tugashida qayta urinmaydi
(ikki chek chiqmasin). Windows da xato bergan yoki 90 s dan ortiq turgan navbatdagi ishlar oldin tozalanadi.

**Veb-kassa — to'liq ekran va PWA (2026-12-08).** Ikki yo'l birga ishlaydi: (1) **PWA** — kassa brauzerda «Ilova sifatida o'rnatish» bilan ilova bo'lib o'rnatiladi (`/retail-admin/kassa.webmanifest`, `display: standalone` — chromesiz oyna, tablarsiz; nom va ikonka kompaniya nomi/logotipidan); (2) **Fullscreen API** — asboblar qatoridagi tugma yoki `F11`. Sozlamalar → «Ko'rinish» → «To'liq ekran»: **Qo'lda** (standart), **Avtomatik** (o'rnatilgan ilovada kirishda o'zi — brauzer imo-ishorasi bilan), **O'chiq**. `Esc` fullscreen'dan chiqaradi (brauzer xavfsizligi — bloklab bo'lmaydi), ilova yopilmaydi. Service worker (`/retail-admin/kassa-sw.js`) **faqat kassa sahifasida** (scope `/retail-admin/kassa`): JS/CSS/shrift qobiq keshlanadi, API va POST **keshdan berilmaydi** — sotuv/katalog/mijoz serverga boradi. Manifest va ikonkalar ommaviy (token shart emas), ikonka Pillow bilan yasaladi (logotip bo'lsa undan, bo'lmasa standart «MX»). Kod `apps/retail_admin/pwa.py`; testlar `tests/test_webpos_pwa.py`.

**Veb-kassa da TPrints (2026-12-08).** Brauzerdagi veb-kassa ham chekni lokal TPrints xizmatiga yubora oladi — kassa dasturi bilan **bir xil kontrakt** (`POST http://127.0.0.1:9100/print`, `{paper: 58|80, wait:false, image_base64}`). Kassa sozlamalari → «TPrints»: yoqish/o'chirish, manzil (bu kompyuter yoki lokal tarmoq: `192.168.x.x:9101`), printer nomi, «Ulanishni tekshirish», «Sinov cheki». STANDART O'CHIQ — yoqilmaguncha brauzer oynasi ishlaydi. Chek raster rasm bo'lib boradi (shablon, logo, ustunlar qog'ozda ekrandagidek). **Shart:** TPrints javobida CORS (`Access-Control-Allow-Origin`) va Chrome Private Network Access sarlavhalari bo'lishi kerak — aks holda brauzer javobni bloklaydi (xato «ulanib bo'lmadi … CORS» deb aytiladi). Bu TPrints tomonida hal qilinadi. Chop etilmasa sotuv serverda qoladi.

**Chek shabloni** («Chek shabloni»): bo'limli tahrir (logo, sarlavha, mahsulotlar, jami, minnatdorchilik, chek
kodi…) yoki «Erkin dizayn»; 58/80 mm ko'rinish, tayyor uslublar. Asosiy kassir va rahbar «Hammaga yuklash» →
`PUT /receipt-templates/branch` (yangi versiya); kassalar `GET /receipt-templates/branch?after_version=` bilan
kirishda, yangilashda va `receipt_template` hodisasida o'zi oladi (`docs/RECEIPT_TEMPLATE.md`).

**Fiskal modul (E-POS).** Faqat filial profilida `fiscal_base_url` va `fiscal_token` bo'lsa (admin panel,
filial sozlamalari; kassada yoqib/o'chirib bo'lmaydi — aks holda «Filialda sozlanmagan…»). Modul — kassa
kompyuteridagi E-POS Communicator xizmati.
- Sotuv avval saqlanadi, keyin modulga; natija `PUT /fiscal/sales/{external_id}` bilan serverga (holatlar
  `SUCCESS` / `FAILED` / `NOT_REQUIRED` / `PENDING`). **Fiskal xato sotuvni hech qachon bekor qilmaydi.**
- Nasiya (qarz qismi bor) sotuvda fiskal chek avtomatik berilmaydi. IKPU (MXIK) kodi yo'q satr chekka
  kirmaydi; birortasida yo'q bo'lsa — «Fiskal chek shart emas…».
- **Chek qatori — modul hujjatidagi shaklda** (`docs/Universal_Communicator_…postman_collection.json`, «Sale —
  полный json»): `price` — BUTUN qator summasi («с учётом количества», bir dona narxi × soni, chegirmasiz), `amount` —
  soni ×1000 (modul unga ko'paytirmaydi), `discount` — qator chegirmasi, `vat` — `(price − discount) × stavka /
  (100 + stavka)`; qabul qilingan pul = qatorlardagi `price − discount` yig'indisi. Avvalgi kassa `price` ga bir dona
  narxini yuborardi: 2 va undan ko'p donali har qator «cannot encode receipt» (modul hujjatida — «неправильный расчёт
  сумм в чеке»), chegirmali bo'lsa «Неправильная сумма НДС» bilan rad etilardi. Bir donali qator o'zgarmagan.
- **Markirovka kodi «sotilgan» bo'lsa** (modul: «…код маркировки выведен из оборота (продан)» — kod do'konga kelguncha
  muomaladan chiqarilgan): kassa o'sha DONANI fiskal chekdan chiqaradi va qolganini imzolatadi (egasining qarori
  2026-11-27; IKPU'siz satr doim shunday chiqarilgan). Qaysi kod — modul javobida aytilgani; aytilmasa har kod modulning
  `onlineLabelValidation` tekshiruvidan so'raladi; modul aytmasa — rad javobi avvalgidek qoladi. Qayta yuborishdan oldin
  moduldan «chek bormi» so'raladi. Kassirga xabar chiqadi («…sotilgan N ta tovar chekka kirmadi: …»), serverda chek
  `SUCCESS`, `response` da «markirovka kodi sotilgan … satrlar fiskal chekka kirmadi: …». Sotuvda faqat shunday tovar
  bo'lsa — chek yo'q, rad javobi turadi. Chiqarilgan dona keyin qaytarilsa, qaytarish chekiga ham kirmaydi (kodlar shu
  kassada eslab qolinadi; boshqa kassadan qaytarilsa — eslanmaydi). Har chiqarilgan dona jurnalga alohida yoziladi
  («Markirovka kodi sotilgan — dona fiskal chekdan chiqarildi: KOD») va serverga boradi; modulning onlayn tekshiruvi
  kodni «sotilgan» degan har holat ham (chek imzolanayotganda yoki kassir skanerlaganda) serverga yuboriladi.
  **Admin panel: «Fiskal cheklar → Sotilgan kodlar»** (`/retail-admin/fiscal/sold-codes`) — har bir shunday kod: tovar,
  kod, vaqt, kassa / kassir, nima bo'ldi (chekdan chiqarildi / chek rad etildi / skanerlashda aniqlandi) va chek hozir
  qaysi holatda; tovarlar kesimi (nechta kod, sotuvga kirgan donalarning necha foizi) — yetkazib beruvchi bilan
  gaplashish uchun; filtrlar, Excel. Eski kassadan kelgan rad javobida modul kodni aytmagan va chekda bir nechta kod
  bo'lsa — kodlar «taxminiy» deb ko'rsatiladi.
- **O'ram kodi o'rnida shtrix-kod** (tovarning o'z shtrix-kodi yoki 12+ raqam) — kassa uni kod deb olmaydi: to'g'risini
  moduldan (`getICPCPackage`) so'raydi, «O'ram kodlarini to'ldirish» esa serverga ham yozadi.
- Navbatdan qayta yuborilgan chekda sotuvning markirovka kodlari qatorlariga qaytariladi (oldin kodsiz ketardi va
  markirovkali tovar «Поле маркировки не может быть пустым» bilan rad etilardi).
- **Muammolar serverga ham boradi** (`POST /fiscal/events`, fonda — sotuvni kutdirmaydi): modul javob bermagan yoki
  rad etgan har chek, kassa yubormagan har chek (nasiya, IKPU yo'q, o'ram kodi yo'q, kassir E-POS ni o'chirgan) va modul
  bilan aloqa holati (har 5 daqiqada va o'zgarganda). Admin panel: «Fiskal cheklar → E-POS muammolari» — mijozga QR kodli
  chek nega chiqmagani shu yerdan ko'rinadi; SUPERADMIN hamma kompaniyaning kassalarini «Hamma kassalar»da ko'radi.
  Kassir E-POS ni o'zi o'chirgan sotuvlar muammo sifatida SANALMAYDI (sonlar va ro'yxatga kirmaydi, alohida «muammo
  emas» tugmasi bilan ko'rinadi). **«Tovar kodlari»** sahifasi (`/retail-admin/fiscal/codes`): modul rad etgan cheklardan
  va katalogdan noto'g'ri IKPU / o'ram kodli tovarlar — markirovka so'ralgan, naqd taqiqlangan (alkogol / tamaki guruhidagi
  kod), shtrix-kodga mos kelmagan, tortma bo'la turib begona guruhda turgan, o'ram kodi o'rniga shtrix-kod yozilgan;
  yonida joriy kodning Tasnifdagi rasmiy nomi va to'g'ri kodga takliflar, bir bosishda almashtirish, Excel. IKPU
  almashsa eski o'ram kodi tozalanadi (kassa to'g'risini moduldan so'raydi). 1C dan kelgan tovarda kodni 1C da ham
  tuzatish kerak — 1C keyingi yuklashda o'zinikini qayta yozadi. Sahifa modul rad etishini kutmaydi: har ochilganda
  BUTUN katalogni tekshiradi — kod Tasnif ma'lumotnomasida yo'q; shtrix-kod Tasnifda boshqa IKPU ga biriktirilgan (modul
  ham shuni rad etadi); tortma tovarning kodi donali; va ikki SHUBHA — kodi o'xshash nomli tovarlardan yoki o'z
  kategoriyasidagi tovarlardan farq qiladi (hukm emas, «Faqat aniq xatolar» tugmasi ularni yashiradi). Tekshiruv
  serverdagi Tasnif nusxasiga tayanadi: u to'liq yuklanmagan bo'lsa «Tasnifda yo'q» tekshiruvi o'tkazilmaydi.
  Imzolangan cheklar va tekshiruv so'rovlari yuborilmaydi; internet yo'q bo'lsa — keyin yuboriladi (oxirgi 3 kun).
- Modul javob bermasa: «Fiskal chek berilmadi: modul javob bermadi, keyinroq qayta yuboriladi» — 20 s, 40 s,
  1, 2, 5 daqiqada qayta, keyin QR li alohida fiskal varaq chiqadi; qayta yuborishdan oldin modul chekni
  allaqachon olganmi so'raladi (ikki marta imzolanmasin). Server kutayotganlar: `GET /fiscal/pending`,
  `GET /fiscal/pending-returns`; qaytarish natijasi `PUT /fiscal/returns/{external_id}`.
- **Ikki qoida, ikkalasi STANDART O'CHIQ** (Sozlamalar → «Sotuv», fiskal modul plitkalari ostida; asosiy kassir va
  rahbar yoqadi, oddiy kassir faqat ko'radi; «Hammaga yuklash» — filialdagi hamma kassaga, kalit `fiscal_rules`).
  Tugmalar FAQAT filialda E-POS sozlangan bo'lsa ko'rinadi (manzil va token kiritilgan — «Fiskal modul (E-POS)»
  plitkasi «yoqilgan»); E-POS sozlanmagan filial kassasida ular yo'q:
  - **«E-POS javobini kutish»** — modul javob bermasa kassa chekni QR'siz chiqarishga shoshilmaydi: tanlangan muddat
    (30 soniya / 1 / 2 / 5 daqiqa / «Javob kelguncha») kutadi, ekranda «E-POS javobi kutilmoqda» oynasi (o'tgan vaqt,
    modulning oxirgi javobi). Kutish paytida kassa avval moduldan «chek bormi?» deb so'raydi, yo'q bo'lsagina o'sha
    chekni qayta yuboradi — ikki marta imzolanmaydi. Kassir istalgan payt **«Kutmasdan davom etish»**ni bosadi: chek
    QR'siz chiqadi, qolgani avvalgidek (navbat, keyin QR li fiskal varaq). O'chiq bo'lsa — hech narsa o'zgarmagan.
    Faqat sotuv chekiga; qaytarish cheki avvalgidek.
  - **«Rad etilgan cheklarni o'zi qayta yuborish»** — modul rad etgan (yoki o'ram kodi yo'qligi uchun kassa
    yubormagan) chek tovar ma'lumoti tuzatilgach (IKPU, o'ram kodi, QQS, birlik, shtrix-kod — katalog yangilanganda)
    o'zi navbatga qaytadi va yuboriladi; jurnalda «Avtomatik qayta yuborish» yozuvi. Yana: 20 urinishdan keyin
    to'xtatilgan chek modul yana chek imzolay boshlaganda qaytadi. Chegaralar: faqat oxirgi 3 kunlik sotuv, bitta chek
    ko'pi bilan 3 marta, nasiya sotuv / kassir E-POS ni o'chirgan sotuv / «shart emas» chek HECH QACHON; eski sotuv
    (30 daqiqadan oshgan) imzolansa qog'oz varaq chiqmaydi (QR — «Sotuvlar»dan qayta chop etiladi). Yoqilishidan oldin
    rad etilgan cheklar faqat eslab qolinadi — keyingi tuzatishdan boshlab ishlaydi; ularga «Qayta yuborish» tugmasi.
- Sozlamalar → «Cheklar jurnali va tovarlar»: «Cheklar» («Imzolandi» / «Rad etildi» / «Kutilmoqda» /
  «Shart emas» / «Modulsiz», «Qayta yuborish»), «Jurnal» (modul bilan har almashuv), «Tovarlar». «O'ram
  kodlarini to'ldirish» → `POST /products/package-codes`.

**Tarozilar.** ShtrixPrint (UDP): jonli og'irlik, etiketka formati, PLU jadvali; «Avtomatik sinxronizatsiya»
(standart yoqiq) — har katalog yuklanishidan keyin `is_weighted` tovarlar taroziga yuboriladi. TM-A / TM-xA
(TCP): bir nechta tarozi, etiketka dizayneri, PLU («Avtomatik yuborish» yoqiq; «Dona tovarlarni ham yuborish»
o'chiq). Rongta RLS: faqat ulanish sinovi va etiketkani o'qish — PLU yuklash kassada yo'q (MXManager dan).
Bir vaqtda bitta tarozi turi etiketka o'qiydi («… — faol tarozi»).

## 15. «Ulanishlar» kartasi

Kassa ekranidagi karta: «Onlayn»/«Oflayn», jonli ulanish belgisi, fiskal modul belgisi (eng yomon holat
rangida). O'zi so'rov yubormaydi — kassaning so'rovlari natijasini ko'rsatadi. Bosish — «Ulanishlar»;
uzoq bosish — hammasini tekshiradi: server (`GET /app/version`): «Server bilan aloqa bor» / «Tarmoq yo'q —
sotuvlar navbatda turadi, ulanganda yuboriladi» / «Tarmoq bor, server javob bermayapti»; jonli ulanish
(qayta ulanadi; «Ulanmagan — har 30 soniyada so'rov bilan yangilanadi»); fiskal: «Modul javob beryapti»,
«@n ta chek kutmoqda», «Oxirgi chek rad etildi: …», «Modul bilan bog'lanib bo'lmadi: …».

## 16. Tez-tez uchraydigan muammolar

**«Sotish» tugmasi bosilmayapti / sotuv o'tmayapti** — tugmadagi yoki xabardagi so'zga qarang:
- savat bo'sh;
- «Kassani tanlang» — sotuv nuqtasi tanlanmagan (server nuqta bergan bo'lsa majburiy). Tanlash rahbar paroli
  bilan: kompyuterda yon paneldagi nuqta qatori yoki Sozlamalar → «Sotuv nuqtasi»;
- «Kassa yopiq — menejer ochishi kerak» — smena yopiq (9-bo'lim);
- «Bu kassa boshqa kompyuterda band» / «Bu kassani @name egalladi» — shu nuqtani boshqa qurilma ushlab turibdi;
  o'sha qurilmadan chiqing yoki menejer bo'shatsin; signal to'xtagan bo'lsa server 5 daqiqada o'zi bo'shatadi;
- «Sotish huquqi o'chirilgan» — admin/menejer `can_sell` ni o'chirgan;
- «Yetmayapti» — to'lov kam va «Qarzga (nasiya) sotish» shu kassada o'chiq; yoqilgan bo'lsa ham mijoz va qarz
  sanasi kerak;
- «To'lov summadan oshib ketdi» — ortiqcha pul karta/mobil qatorida (qaytimni faqat naqd kassa beradi);
- «Kassa topilmadi — sozlash uchun qayta kiring» — kassalar yuklanmagan;
- keshbek: «…server bilan aloqa kerak…» — internet yo'q, keshbeksiz to'lang.

**«Sotuv serverga ketmadi».** «Sotuvlar» da chek belgisi: «Yuborilmoqda» — navbatda, internet qaytsa o'zi
ketadi (hisobotlarga hali kirmagan); «Yuborilmadi» — server rad etgan (sababi yozilgan) yoki 10 urinish
tugagan: sababni tuzatib «Qayta yuborish». Internet bor paytda rad etilgan sotuv kassada umuman saqlanmaydi —
xabar darhol chiqadi va savat qoladi. Chiqish navbatni o'chirmaydi; Hard Reset o'chiradi.

**«Narx eski» / «qoldiq noto'g'ri».** Narx kassa katalogidan (shu filial narxi ustun). O'zgarish jonli hodisa
bilan bir necha soniyada, jonli ulanishsiz 30 s ichida, aks holda har 15 daqiqada keladi. Darhol olish —
«Katalogni yangilash» (telefonda ro'yxatni pastga torting) — to'liq qayta yuklaydi. Oflayn kassa oxirgi
yuklangan narx bilan sotadi. Tarozi etiketkasidagi narx hisobga olinmaydi.

**«Mijoz topilmayapti».** Ro'yxat oxirgi sinxronizatsiyadan; yangi mijoz jonli hodisa yoki «Katalogni yangilash»
bilan keladi. Qidiruv nom, telefon, manzil, guruh bo'yicha. Ilovadagi mijozni darhol ulash — «QR orqali
biriktirish» (internet bilan, QR 60 soniya).

**«Mahsulot topilmadi» / skaner o'qimayapti.** Kod katalogda yo'q (tovar o'chirilgan, nofaol yoki kassaga
kelmagan) → «Katalogni yangilash». Skaner hech narsa qilmasa — kod «Shtrix-kod eng kam uzunligi» (standart 6)
dan qisqa bo'lishi mumkin; «Skanerni sinash» bilan tekshiring. Markirovkali tovarda DataMatrix kerak. Windows
da kamera skaneri yo'q.

**Skaner birdan savatga qo'shmay qoldi (katalogdagi «+» ishlaydi).** Tashlab yuborilgan har skanning SABABI xatolar
jurnaliga yoziladi va admin panelda «Kassa xatolari» da (tur «Skaner») ko'rinadi: «skan uzilib qoldi» (kod o'rtasida
pauza — tugatuvchi Enter kelmagan), «qabul qilinmadi: N belgi» (kod eng kam uzunlikdan qisqa), «har belgi o'rtacha
N ms» (skaner sekin — handheld bo'lsa «O'rnatilgan skaner» rejimi), «savatga tushmadi: …» (ekran qulflangan,
menejer rejimi, skan boshqa sahifaga berilgan, tovar topilmadi yoki rad etildi — bu yozuv boshida kod qayerdan
kelgani turadi: «skaner», «kamera» yoki «klaviatura»), «skaner yopilgan oynada qolib
ketgan edi — savatga qaytarildi». Bir sabab 10 daqiqada bir marta yoziladi (qolganlari sanab qo'shiladi); kodning
o'zi faqat oddiy shtrix-kod (14 raqamgacha) bo'lsa yoziladi — mijoz QR'i va markirovka kodi faqat uzunligi bilan.
Skanerni o'ziga olgan oyna (qaytarish, «Mijoz QR») yopilganda uni DOIM savatga qaytaradi; yopilgan oynada qolib
ketgan egalik keyingi skanda o'zi bekor bo'ladi. Jurnalda hech narsa bo'lmasa — tugmalar bosilishi dasturga
yetib kelmayapti (oyna fokusi yoki skaner ulanishi): boshqa oynaga o'tib qayting, skanerni qayta ulang.

**«Kassa ro'yxatda ko'rinmayapti»** — qaysi ro'yxat:
- admin «Qurilmalar»: kassa har kirish/ishga tushishda va har 5 daqiqada o'zini bildiradi; internetsiz
  yetmaydi (keyin yuboriladi). Hard Reset yoki qayta o'rnatishdan keyin yangi qurilma bo'lib chiqadi;
- sotuv nuqtalari: faqat faol nuqtalar («Sotuv nuqtasi yo'q — admin panelda yoki menejer sahifasida oching»);
  yangi nuqta jonli hodisa, 15 daqiqalik yangilash yoki qayta kirish bilan keladi;
- to'lov kassalari: `/cashboxes/` — kirishda, «Katalogni yangilash» da va jonli hodisada yangilanadi.

**Kirib bo'lmayapti.** «Bu kassa boshqa kompyuterda band» — nuqta boshqa qurilmada (yuqoriga qarang).
«Qurilma tasdiqlanmagan» — hisob holati `ACTIVE` emas, admin tasdiqlasin. «Kirish amalga oshmadi…» —
login/parol yoki internet.

**Qaytarish tugmasi qulf belgili** — oddiy kassir: rahbar tasdig'i kerak; qaytarish faqat internet bilan.
**Chegirma maydoni qulf belgili** — `can_discount` yo'q (menejer beradi).
**Chek chiqmayapti** — qog'oz chek faqat kompyuterda; to'lovda «Chek chiqarish» yoqiqmi; Sozlamalar → Printer
→ «Sinov cheki»; qayta chiqarish — «Sotuvlar» → «Kvitansiya».
**Fiskal chek yo'q** — nasiya sotuv, IKPU kodi yo'q, kassir E-POS ni o'chirgan, yoki modul javob bermagan
(o'zi qayta yuboradi; jurnalda «Qayta yuborish»). Modul sekin javob bersa — Sozlamalar → «E-POS javobini kutish»;
tovar kodi tuzatilgach rad etilgan chek o'zi ketishi uchun — «Rad etilgan cheklarni o'zi qayta yuborish». Aniq sabab: kassada fiskal jurnal, admin panelda «Fiskal cheklar →
E-POS muammolari» (har holat sababi bilan; kassaning modul bilan aloqasi hozir bormi — o'sha sahifaning yuqorisida).

## 17. Backend bilan aloqa

Hammasi `https://market.mxsoft.uz/api/v1` ostida, `Authorization: Bearer <JWT>` bilan (`/app/version` dan tashqari).

| Endpoint | Kassa nima uchun ishlatadi |
|---|---|
| `POST /authentication/login`, `GET /authentication/profile`, `POST /authentication/refresh-token` | kirish, profil (rol, filial, huquqlar, fiskal sozlama), tokenni yangilash |
| `POST /authentication/verify-supervisor` | rahbar tasdig'i (bir martalik grant, `action`) |
| `PATCH /user-manager/{id}`, `GET /user-manager` | o'z profilini tahrirlash; menejer — xodimlar, `can_sell`/`can_discount`/`is_main_cashier`/blok |
| `GET /sync/catalog` | katalog, mijozlar, aksiyalar, omborlar, `settings` (to'liq/delta) |
| `POST /sync/pos` | sotuvlar navbati va qaytarishlar (idempotent) |
| `GET /realtime/events`, `WSS /realtime/ws` | jonli hodisalar / so'rov bilan zaxira |
| `GET /cashboxes/`, `POST /cashboxes/`, `POST /cashboxes/reorder` | to'lov kassalari (kassa bo'lmasa `NAQD KASSA` yaratish), tartib |
| `GET/POST/PUT/DELETE /stations/…`, `/occupy`, `/heartbeat`, `/release`, `/open`, `/close` | sotuv nuqtasi, bandlik, smena |
| `GET /stations/{id}/reports/x`, `POST …/reports/z`, `GET …/reports`, `GET /stations/report`, `GET /stations/live` | X/Z hisobot, filial hisoboti, jonli ko'rinish |
| `POST /devices/checkin` | qurilma va ish sessiyasi |
| `POST /devices/logs` | xatolar jurnali (fonda; admin «Kassa xatolari») |
| `GET /app/version` | yangilanish (Windows), server bilan aloqa tekshiruvi |
| `GET /sales/`, `GET /sales/summary`, `GET /sales/lookup/{n}`, `POST /sales/{id}/cancel` | sotuvlar jurnali, chek bo'yicha topish, storno |
| `GET /returns/?sale_id=`, `POST /returns/{id}/cancel` | chek qaytarishlari, qaytarishni bekor qilish |
| `POST /cart-removals/`, `GET /cart-removals/` | savatdan o'chirilganlar |
| `POST /customers/`, `POST /customers/attach-by-qr` | yangi mijoz, QR bilan biriktirish |
| `GET /customers/{id}/summary`, `/history`, `/sales` | mijoz kartasi, jonli keshbek balansi |
| `POST /customers/transactions` | qarz undirish (PAYMENT) |
| `GET /products/categories`, `GET /products/brands`, `GET /analytics/top-products` | kategoriya va brend nomlari (Vitrina chiplari, katalog filtri, tovardagi yorliq), «Top tovarlar» |
| `GET /products/lookup/{code}`, `GET /warehouses/`, `GET /warehouses/stocks` | kirim uchun tovar, omborlar, «Sanoq» |
| `GET/PUT /receipt-templates/branch`, `GET/PUT /branch-settings/{key}` | filial chek shabloni va umumiy sozlamalar |
| `PUT /fiscal/sales/{ext}`, `PUT /fiscal/returns/{ext}`, `GET /fiscal/pending`, `GET /fiscal/pending-returns`, `POST /products/package-codes` | fiskal natijalar, kutilayotganlar, o'ram kodlari |
| `GET /orders/desk`, `GET /orders/desk/{id}`, `POST /orders/{id}/accept`, `/reject`, `/status` | kassir «Buyurtmalar» |
| `/orders/picking` (`GET`, `/{id}`, `/claim`, `/release`, `/scan`, `PATCH /items/{id}`, `/complete`, `/products/search`) | yig'uvchi |
| `POST /label-requests/` | omborchi — MXManager etiketkasi |
| `GET /analytics/overview`, `/products`, `/seasonality`, `/stock`, `/recommendations` | menejer paneli |
| `/bridge/onec/hs/mark/api/input_marks`, `/bridge/onec/hs/api/Orders/add_order_stock` | omborchi kirimi 1C ga (backend ko'prigi) |

## 18. Veb-kassa (brauzerda)

Kassa dasturini o'rnatmasdan ham sotish mumkin: magazin kassiri saytga (`/retail-admin/login`) o'z login-paroli bilan
kirsa, to'g'ri **veb-kassa** ochiladi (`/retail-admin/kassa`; rahbarlar menyudagi «Veb-kassa» bilan). Ekran — kassa
dasturining «Klassik» ko'rinishi: qidiruv, katalog, tez kiritish klaviaturasi, mijoz tablari, ko'p usulda to'lov,
qaytim, nasiya (sozlamada yoqilsa), keshbek, chek (58 / 80 mm, filial shabloni bilan), sotuvlar jurnali, storno,
qaytarish, X / Z hisobot, sotuv nuqtasi va smena, tarozi yorlig'i, markirovka kodi, mijoz QR kodi. 1C tannarxidan
past sotishni taqiqlagan tovar (`stocks[].min_price`) veb-kassada ham eng past narxdan arzon sotilmaydi.

Ma'lumot kassa dasturi ishlatadigan o'sha API dan keladi, shuning uchun qoidalar bir xil. Internet uzilsa sotuv
brauzerda navbatga yoziladi va qaytganda o'zi yuboriladi (ikkinchi chek ochilmaydi). Brauzerda yo'q: fiskal modul
(E-POS), apparat chek printeri (brauzer chop etish oynasi ishlatiladi) va tarozini to'g'ridan-to'g'ri boshqarish —
bular uchun kassa dasturi kerak.

## Manbalar

Kassa repozitoriysidagi yo'llar (`NaqdSavdoMobile`, branch `oziq-ovqat`):

- Umumiy, platforma, ishga tushish: `lib/main.dart`, `lib/decktop/decktop.dart`, `lib/app/routes/app_pages.dart`,
  `lib/app/core/config/api_config.dart`, `lib/app/core/config/app_info.dart`, `README.md`.
- Kirish, sessiya, rollar: `lib/app/data/repositories/auth_repository.dart`, `lib/app/data/sources/auth_api_client.dart`,
  `lib/app/data/models/user_profile.dart`, `lib/app/data/models/user_roles.dart`, `lib/app/modules/login/login_controller.dart`,
  `lib/app/modules/pending_approval/pending_approval_controller.dart`, `lib/app/modules/splash/splash_view.dart`,
  `lib/app/services/sign_out.dart`, `lib/app/services/account_reset.dart`, `lib/app/services/lock_service.dart`,
  `lib/app/core/widgets/supervisor_gate_dialog.dart`, `lib/app/modules/home/home_view.dart`.
- Sinxronizatsiya, navbat, jonli ulanish: `lib/app/modules/sync/sync_controller.dart`,
  `lib/app/data/repositories/catalog_sync_engine.dart`, `lib/app/data/repositories/sales_queue.dart`,
  `lib/app/data/repositories/inventory_repository.dart`, `lib/app/services/order_outbox_service.dart`,
  `lib/app/services/network_status.dart`, `lib/app/services/realtime_service.dart`,
  `lib/app/services/device_checkin_service.dart`, `lib/app/services/station_session_service.dart`,
  `lib/app/data/sources/backend_api_client.dart`.
- Yangilanish: `lib/app/services/desktop_updater_service.dart`, `lib/app/core/widgets/app_update_flow.dart`,
  `lib/app/data/sources/app_update_api_client.dart`.
- Kassa ekrani va to'lov: `lib/app/modules/seller/seller_view.dart`, `seller_controller.dart`,
  `seller_showcase_view.dart`, `widgets/showcase_pane.dart`, `widgets/sale_sheet.dart`, `widgets/change_dialog.dart`,
  `widgets/cash_counter_dialog.dart`, `widgets/pos_keypad.dart`, `widgets/station_picker.dart`, `widgets/link_status.dart`,
  `widgets/label_send_sheet.dart`, `lib/app/modules/home/home_controller.dart`, `home/widgets/customer_tabs.dart`,
  `home/widgets/inline_product_search.dart`, `lib/app/core/utils/product_search_index.dart`,
  `lib/app/core/utils/weight_barcode.dart`, `lib/app/data/promotions/promotion_engine.dart`,
  `lib/app/data/models/currency_sale.dart`, `lib/app/core/widgets/currency_menu.dart`.
- Mijozlar, qaytarish, jurnal: `lib/app/modules/seller/widgets/clients_sheet.dart`, `customer_sales_sheet.dart`,
  `sale_return_sheet.dart`, `return_cancel_sheet.dart`, `sales_log_sheet.dart`, `lib/app/modules/home/widgets/customer_qr_card.dart`,
  `lib/app/data/models/customer_qr_outcome.dart`, `lib/app/core/utils/customer_qr.dart`, `lib/app/data/repositories/cart_log.dart`.
- Smena va hisobotlar: `lib/app/modules/station_closed/*`, `lib/app/modules/home/widgets/profile_sheet.dart`,
  `till_shifts_sheet.dart`, `shift_report_dialog.dart`, `branch_report_dialog.dart`.
- Buyurtmalar, yig'ish, omborchi: `lib/app/modules/orders/*`, `lib/app/data/sources/desk_orders_api_client.dart`,
  `lib/app/modules/picking/*`, `lib/app/data/sources/picking_api_client.dart`, `lib/app/modules/intake/*`,
  `lib/app/data/sources/stock_intake_api_client.dart`, `mark_api_client.dart`, `asl_belgi_api_client.dart`,
  `lib/app/modules/count/*`.
- Menejer: `lib/app/modules/manager/manager_controller.dart`, `manager_view.dart`, `widgets/*`.
- Sozlamalar: `lib/app/modules/settings/settings_view.dart`, `settings_controller.dart`,
  `lib/app/services/settings_service.dart`, `lib/app/core/config/settings_access.dart`,
  `lib/app/services/branch_settings_sync.dart`, `lib/app/services/storage_service.dart`,
  `lib/app/services/kiosk_service.dart`, `lib/app/services/launcher_service.dart`, `lib/app/services/crash_log_service.dart`,
  `lib/app/core/utils/api_log_store.dart`.
- Chop etish, shablon, fiskal, tarozi: `lib/app/services/receipt_printer_service.dart`, `receipt_print_dispatcher.dart`,
  `raster_receipt_printer_service.dart`, `tprints_launcher_service.dart`, `print_queue_guard.dart`,
  `windows_printer_list.dart`, `receipt_template_sync.dart`, `lib/app/modules/settings/receipt_template_view.dart`,
  `lib/app/services/fiscal_service.dart` (`fastSaleWaiting`, `_requeueFixed`), `fiscal_slip_printer.dart`,
  `lib/app/modules/seller/widgets/fiscal_wait_dialog.dart`, `lib/app/modules/settings/fiscal/*`,
  `lib/app/services/shtrix/*`, `lib/app/services/tma/*`, `lib/app/services/rongta/*`.
- UI matnlari: `lib/app/core/localization/languages/uz_uz.dart`.
