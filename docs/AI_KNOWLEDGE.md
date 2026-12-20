# MX Agent — so'nggi o'zgarishlar (bilim)

Bu fayl **MX Agent** tizim matniga qo'shiladi (oxirgi bo'lim) va `read_guide("updates")` orqali to'liq o'qiladi.
Qoida: foydalanuvchiga ko'rinadigan har bir o'zgarish shu yerga **qisqa, sana bilan, eng yangisi tepada** yoziladi
(yangi jadval/ustun, API maydoni, admin sahifasi, mini ilova, kassa/MXManager/1C kontrakti). Texnik tafsilot
`CLAUDE.md` da qoladi — bu yerda AI tushunadigan qisqa xulosa.

## 2026-12-19 — Nasiya tamg'alarida `doc_id` bir hujjatda bir nechta tamg'aga umumiy
- `nasiya_product_tags.doc_id` endi yagona emas: bitta 1C hujjatida bir nechta tamg'a bo'ladi
  (masalan, bitta hujjatda 4 tamg'a bitta tovarda + 1 tamg'a boshqa tovarda) — bir xil `doc_id`
  qayta-qayta yuborilganda `doc_id band` xatosi chiqmaydi. Migratsiya `yh2b3c4d5e6f`.
- 1C `PRODUCT_TAG`: `doc_id` element darajasida bir marta beriladi (`tags[]` ichida takrorlash shart
  emas); `tags[]` obyektidagi `doc_id` bo'lsa u ustunlik qiladi. `tags` bitta obyekt bo'lib kelsa
  ham qabul qilinadi. Panel/mobil API `PATCH /.../tags/{id}` boshqa tamg'adagi `doc_id` ni ham
  bemalol biriktiradi; generatsiyada `count > 1` bilan umumiy `doc_id` ruxsat etiladi.
  `TAG_DOC_ID_TAKEN` / `TAG_DOC_ID_SINGLE` xatolari endi chiqmaydi.

## 2026-12-19 — Admin panel tovar kartasida nasiya tamg'alari ko'rinadi
- `/retail-admin/products/{id}` sahifasida «Nasiya tamg'alari» bloki: kod, `doc_id`, IMEI 1, IMEI 2 va
  yaratilgan sana (oxirgi 100 tasi, jami soni bilan; bo'sh bo'lsa izoh). Yuqoridagi «Tamg'alar (N)»
  havolasi shu blokga olib boradi.

## 2026-12-19 — Nasiya tovar tamg'alarida IMEI 1 / IMEI 2 va 1C `created_at`
- `PRODUCT_TAG` (va `PRODUCT`/`INSTALLMENT` ichidagi `tags[]`) endi har bir tamg'ada ixtiyoriy
  `imei1`, `imei2` (≤ 32 belgi) va `created_at` (`YYYY-MM-DD` / `YYYY-MM-DDTHH:MM:SS`) qabul qiladi —
  element darajasida umumiy yoki `tags[]` obyektida alohida. Berilmasa yangi tamg'ada server vaqti /
  bo'sh IMEI, mavjudida avvalgi qiymat qoladi; qayta yuborishda yangilanadi.
- Panel/mobil API `PATCH /.../tags/{id}` `doc_id` bilan birga `imei1`, `imei2`, `created_at` ni ham
  tahrirlaydi; tamg'a ro'yxati qidiruvi IMEI bo'yicha ham ishlaydi. Yangi xato kodlari:
  `TAG_IMEI_INVALID`, `TAG_CREATED_AT_INVALID`. Migratsiya `xg1a2b3c4d5e`.

## 2026-12-19 — MX Agent API bilimi reaktiv: backenddagi hamma API va o'zgarishlar darhol ko'rinadi
- API registri (`apps/ai_chat/api_watch.py`) OpenAPI (668 endpoint) + OpenAPI dan yashirilgan 39 ichki JSON/`/api/`/
  `/mcp` endpointni, 27 ta 1C turini va 36 qo'llanmani bir suratga yig'adi; AI xaritasi har o'zgarishda yangilanadi.
- Yangi `api_changes()` vositasi: qo'shilgan/o'zgargan/o'chgan endpointlar, 1C turidagi kalit/usul o'zgarishlari,
  qo'llanmalar va hujjat kamchiliklarini ko'rsatadi. O'zgarish bo'lsa system promptga «API O'ZGARISHLARI» ham qo'shiladi.
- Yopiq/ichki API larni ham `search_api`, `list_api_section`, `get_endpoint` (`hidden: true`) topadi. Baza:
  `docs/API_REGISTRY.json`; yangilash — `uv run python scripts/sync_api_registry.py` (`--check` tekshiruv).

## 2026-12-19 — 1C `STOCK` / `SUPPLIER_RETURN`: hujjat sarlavhasi `items`dan tashqarida
- Yangi ixtiyoriy rejim: so'rov ildizida `document` (bitta obyekt) yoki `documents` (ro'yxat) yuboriladi —
  `document_id` (majburiy), `supplier_external_id`, `total_amount` (hujjatning UMUMIY summasi), `comment`,
  `document_date`, `currency`. Shu `document_id` bilan kelgan qatorlarda `amount` (yoki `line_total` / `total_amount`)
  endi **qatorning o'z summasi** (`quantity × cost_price`); hujjat umumiy summasi faqat sarlavhadan olinadi.
- Ta'minotchi qarzi hujjat umumiy `total_amount` bo'yicha yoziladi; nazorat summasi qatorlar yig'indisi bilan
  solishtiriladi (farq — `warnings[]`), noto'g'ri qator summasi — o'sha qator `errors[]`.
- Eski usul (sarlavha har qatorda bir xil takrorlanadi) 100% o'zgarmagan. `document`/`documents` boshqa turlarga
  yuborilsa `400`; `POST` va `PATCH` da ishlaydi. Batafsil: `docs/1C_RETAIL_API.md` 2.6.1a.

## 2026-12-19 — MX Agent yana kategoriya va brend qo'sha oladi
- 2026-12-12 dagi «Katalog» qayta dizaynidan beri «Kategoriya qo'shish» va «Brend qo'shish» amallari MX Agent va MCP
  ro'yxatidan tushib qolgan edi (rasm yuklash qo'shilgani uchun). Tuzatildi: ikkala amal yana bajariladi (tasdiq bilan,
  avvalgidek); rasmni panelning o'zida qo'shish ham avvalgidek ishlaydi.

## 2026-12-19 — Valyutada savdo kompaniya darajasida, Markaziy bank kursi, ta'minotchilar qarzdorligi (1C o'qiydi)
- **«Kompaniyalar» sahifasi** (faqat SUPERADMIN): kompaniya qatorining menyusida «Valyutada savdoni yoqish / o'chirish»
  (yonida «N / M» — nechta filialda yoqilgan) va «Yangi kompaniya» / «Tahrirlash» dialogida «Valyutada savdo» tugmasi.
  Bir bosishda kompaniyaning HAMMA filialida yoqiladi / o'chiriladi; tanlov kompaniyada saqlanadi
  (`companies.currency_sale_enabled`) va **yangi filial shu holatda ochiladi**. Kursi yuklanmagan filial yoqilmaydi
  (nomi aytiladi) — kurs yuklangach yana bir marta yoqiladi; hech bir filialda kurs bo'lmasa «avval kurs yuklang».
  Tahrirlash dialogi tugma holati o'zgargandagina filiallarga tegadi. Alohida filial tugmasi avvalgidek ishlaydi.
- **Markaziy bank kursi** («Valyuta kurslari» sahifasi, yozuvchi rollar): kurs asosan QO'LDA kiritiladi; qo'shimcha —
  «Markaziy bankdan hozir yuklash» (tanlangan valyutalar, rasmiy cbu.uz kursi, hamma filialga) va «Har kuni o'zi
  yuklansin» (STANDART O'CHIQ; valyutalar ro'yxati `companies.cbu_auto_currencies`). Avtomatik yuklash har sananing
  kursini bir marta yozadi va keyin qo'lda kiritilgan kursni keyingi kungacha bosib ketmaydi. Kurs tarixida manba
  «Markaziy bank» (`currency_rates.source = 'CBU'`; boshqalari `1C`, `ADMIN` — qo'lda). Sayt javob bermasa hech narsa
  o'zgarmaydi. Dunyo valyutalari (74 ta, nomi bilan) «Boshqa kod» maydonida tanlanadi; kod baribir erkin.
- **1C uchun ta'minotchilar qarzdorligi** (faqat o'qish): `GET /api/v1/suppliers/balances` (har ta'minotchi balansi
  valyutalar kesimida; `state=debt` — biz qarzdorlar, `advance` — ta'minotchi qarzdor) va
  `GET /api/v1/suppliers/documents` (balansni tashkil qilgan kirim / qaytarish / to'lov hujjatlari). Ishora: musbat —
  kompaniya ta'minotchiga qarzdor. Qarzni 1C o'zgartiradi: to'laydi — `SUPPLIER_PAYMENT` musbat summa, qarzdor qilib
  qo'yadi — manfiy summa (yoki kirim hujjati). Kassirga yopiq.
- Tannarxidan past sotish taqiqi **kirim (partiya) bo'yicha** qoladi — egasi tasdiqladi (2026-12-19).
- Migratsiya `rq0b1c2d3e4f` (ikki ustun `companies` da; mavjud kompaniyalarda hech narsa o'zgarmaydi).

## 2026-12-19 — Mijozlar ham profiliga surat yuklaydi
- Mijoz o'z profil suratini **mobil ilovadan**, **Telegram do'kon ilovasidan** (Hisobim → Profil) va **veb-kabinetdan**
  (`/mijoz/profil` → «Profil surati») yuklaydi, almashtiradi yoki o'chiradi. Rasm 320×320 WEBP (5 MB gacha),
  global hisobda saqlanadi; `/mijoz` sarlavhasi, bosh sahifa va profil sahifasida ko'rinadi.
- Mobil API: `GET/POST/DELETE /api/v1/mobile/me/avatar` (token bilan), javoblarda `account.avatar_url`; batafsil
  `docs/CUSTOMER_MOBILE_API.md` 2.2a.
- Surat admin panelning **«Mijozlar»** ro'yxati (karta/jadval) va global hisob kartasida ham ko'rinadi.
- Yangi maydon: `customer_accounts.avatar_updated_at` (markaziy baza, `ensure_control_schema` ALTER).

## 2026-12-19 — Profilga surat yuklash (xodim va superadmin)
- `/retail-admin/profile` sahifasida har bir xodim va markaziy superadmin o'z **profil suratini** yuklaydi,
  almashtiradi yoki o'chiradi (avatar yonidagi kamera tugmasi yoki «Surat yuklash»). Surat 320×320 WEBP bo'lib
  saqlanadi, profil sahifasi va yon menyu / yuqori paneldagi avatarda ko'rinadi.
- Xodim surati **«Xodimlar»** (`/retail-admin/users`) ro'yxatida, superadmin surati **«Superadminlar»**
  (`/retail-admin/superadmins`) sahifasida ham ko'rinadi (karta/jadval avatarlarida).
- Rasm formatlari: PNG, JPEG, WEBP, GIF (5 MB gacha). Buzilgan yoki rasm bo'lmagan fayl rad etiladi, eskisi qoladi.
- `users.avatar_updated_at` (migratsiya `qp9a0b1c2d3e`), markaziy superadmin uchun `control_users.avatar_updated_at`.

## 2026-12-19 — Ta'minotchi bilan hisob-kitob hujjatlar orqali (gibrid rejim)
- 1C kirim hujjati (`STOCK` + `document_id`) endi **sarlavha** ham olib keladi: `supplier_external_id` (ta'minotchi),
  `total_amount` (hujjat summasi), `comment` (izoh), `document_date` (hujjat sanasi). Faqat gibrid rejimda saqlanadi.
- Ta'minotchi berilsa kirim uning qarzini hujjat summasiga oshiradi. Ta'minotchi — oddiy mijoz («Ta'minotchi» belgisi
  bilan); xaridor ham bo'lsa balansi bitta: musbat — kompaniya unga qarzdor, manfiy — u kompaniyaga qarzdor.
- Qarzni 1C ham, dastur ham yuritadi va **ikki marta hisoblanmaydi**: qarz hujjat raqamiga bog'langan — qayta kelgan
  hujjat faqat farqni yozadi, bekor qilingani qaytaradi.
- **Ta'minotchi kodi topilmasa — xato**: hujjat butunlay yozilmaydi (qoldiq ham). Avval ta'minotchi mijoz sifatida
  yuboriladi (`CUSTOMER`).
- Hujjat summasi qatorlar yig'indisidan (miqdor × tannarx) farq qilsa — ogohlantirish (nazorat summasi).
- Ta'minotchiga qaytarish (`SUPPLIER_RETURN`) shu kalitlar bilan qarzni kamaytiradi; yangi tur `SUPPLIER_PAYMENT` —
  ta'minotchiga to'lov hujjati (manfiy summa — pul qaytdi yoki boshlang'ich qarz).
- Gibrid rejimda ta'minotchining balansini 1C `balance` maydoni endi ustidan yozmaydi — faqat solishtiriladi, farq
  bo'lsa ogohlantirish. Oddiy mijozlarda va «1C boshqaradi» rejimida hech narsa o'zgarmagan.
- Dasturda kiritilgan ta'minotchi to'lovi (mijoz kartasi → «Ta'minotchi hisob-kitobi» → «To'lov») gibrid rejimda 1C ga
  ham yuboriladi (`SP-<raqam>`).
- Sotuv sahifasidagi «Kirim izi»da kirim hujjati yonida **ta'minotchi nomi** ko'rinadi.
- Yangi jadval `supplier_documents` (kirim / qaytarish / to'lov hujjatlari: ta'minotchi, summa, izoh, sana).

## 2026-12-18 — Tannarxidan past sotish taqiqi (1C kirimida)
- 1C qoldiq (`STOCK`) elementida yangi kalit **`allow_below_cost`**: `false` — shu kirimni tannarxidan past sotib
  bo'lmaydi; `true` yoki kalit yo'q — cheklov yo'q (avvalgidek). Tannarx (`cost_price`) bilan birga yuboriladi,
  faqat gibrid rejimda saqlanadi.
- Kassa dasturi (yangi versiya) va veb-kassa bunday tovarni kirim tannarxidan arzon sotmaydi: chegirma shu narxda
  to'xtaydi, aksiya yoki ro'yxat narxi pastroq bo'lsa sotuv yakunlanmaydi va «Tannarxidan past sotib bo'lmaydi»
  oynasi chiqadi. Rahbar paroli ham ochmaydi — taqiqni 1C qo'yadi va 1C olib tashlaydi.
- Bir tovarda bir nechta taqiqlangan kirim bo'lsa eng qimmat tannarx olinadi. Taqiq kirim sotilib bo'lgach yoki 1C
  `allow_below_cost: true` yuborgach o'zi ketadi.
- Eski versiyadagi kassa bu qoidani bilmaydi; server bunday sotuvni rad etmaydi, lekin belgilaydi: «Sotuvlar»
  sahifasida holat filtri **«TANNARXDAN PAST»** va qatorda qizil nishon, sotuv sahifasidagi «Kirim izi»da
  «tannarxidan past sotilgan». Bu belgilar faqat «Tovarlar» bo'limini ko'ra oladigan rolga ko'rinadi.
- Kassa uchun katalog qoldiq qatorida yangi ixtiyoriy maydon `min_price` (eng past narx, so'mda; taqiq yo'q — bo'sh).

## 2026-12-18 — Sotuv sahifasida «Kirim izi»
- Sotuv sahifasida («Sotuvlar» → sotuv raqami) har tovar qatori ostida **«Kirim izi»** chiqadi: tovar qaysi kirimdan
  (partiyadan) necha dona chiqqani, kirim sanasi va hujjat raqami, tannarx, yaroqlilik muddati.
- Tovar dollarda (yoki boshqa valyutada) kirim qilingan bo'lsa — asl narx va **kirim kunidagi kurs**
  («7.5 USD × 12 000 = 90 000 so'm»), yonida **sotuv kunidagi kurs** va shu kursdagi tannarx («sotuv kuni: 1 USD =
  12 800 so'm → 96 000 so'm»). Shundan «nega o'sha kuni shu narxda sotilgan» ko'rinadi.
- Qatorning bir dona tannarxi va **foydasi** (yoki zarari) summada va foizda.
- Qoldiq yetmay minusga sotilgan miqdor «partiyasiz» deb ko'rsatiladi; partiya tannarxi sotuvdan keyin tuzatilgan
  bo'lsa — shu ham aytiladi (sotuv avvalgi tannarx bilan chiqqan).
- Faqat partiya hisobi yoqilgan kompaniyada (gibrid yoki «dastur boshqaradi» rejimi) va shu hisob yoqilgandan keyingi
  sotuvlarda chiqadi; «Tovarlar» bo'limini ko'ra olmaydigan rolga ko'rinmaydi. Bu faqat ko'rsatish — sotuv, kassa va
  1C ga ta'sir qilmaydi.

## 2026-12-18 — 1C qoldig'ida tannarx boshqa valyutada
- 1C qoldiq (`STOCK`) elementida tannarx endi dollar, yevro va boshqa valyutada ham keladi: `cost_price` yoniga
  `currency` (masalan `"cost_price": "7.5", "currency": "USD"`). Valyuta xalqaro kodi bilan beriladi.
- Gibrid rejimda dastur tannarxni **kirim kunidagi kurs** bilan so'mga o'giradi; partiya tannarxi va sotuv tannarxi
  so'mda qoladi, asl narx va kurs partiyada saqlanadi. Kurs keyin o'zgarsa partiya tannarxi o'zgarmaydi.
- Kirim kuniga o'sha valyutaning kursi yuklanmagan bo'lsa element yozilmaydi (xato `CURRENCY_RATE_MISSING`) — avval
  kurs yuklanadi («Valyuta kurslari» yoki 1C `CURRENCY_RATE`).
- Valyuta yuborilmasa hammasi avvalgidek (tannarx so'mda). To'liq: `docs/MULTI_CURRENCY.md` 12.

## 2026-12-18 — Valyutada savdo: kompaniya darajasidagi tugma
- «Filiallar» sahifasida (ro'yxat tepasida «Valyutada savdo — butun kompaniya») va «Valyuta kurslari» sahifasida
  («Filiallarda valyutada savdo» bo'limi) endi **bir bosishda hamma filialda** yoqish / o'chirish bor:
  «Hamma filialda yoqish», «Hamma filialda o'chirish».
- Holat filiallardan o'qiladi: «yoqilgan» (hamma filialda), «2 / 3 filialda» (qisman) yoki «o'chiq».
- Kursi yuklanmagan filial yoqilmaydi — qolganlari yoqiladi va xabarda qaysi filial qolgani aytiladi; hech birida
  kurs bo'lmasa avval «Valyuta kurslari»da kurs kiritiladi.
- Har filialning o'z tugmasi (filial menyusi) avvalgidek ishlaydi. Yangi qo'shilgan filial o'chiq bo'ladi —
  kerak bo'lsa kompaniya tugmasi yana bosiladi.

## 2026-12-18 — Gibrid rejim: partiya hisobi va 1C qoldig'ida tannarx
- **Gibrid** rejimdagi kompaniyada endi partiya (FIFO) hisobi ISHLAYDI (avval rejim faqat saqlanardi): har kirim —
  alohida partiya (miqdor, tannarx, yaroqlilik muddati, kirim sanasi), sotuv eng eski partiyadan chiqadi va sotuv
  qatorining tannarxi shu partiyadan olinadi. 1C bilan ayirboshlash avvalgidek to'liq ishlaydi.
- 1C qoldiq (`STOCK`) elementida uchta yangi ixtiyoriy maydon: `cost_price` (bir dona tannarxi), `expiry_date`
  (yaroqlilik muddati), `received_at` (kirim sanasi). Kirim HUJJATI (`document_id` bilan) shu ma'lumot bilan partiya
  ochadi; hujjat qayta yuborilsa / PATCH qilinsa partiya ham tuzatiladi; bekor qilinsa shu partiyadan olinadi.
  SURATda (hujjatsiz) faqat oshgan qismi partiya bo'ladi — aniq tannarx uchun kirim hujjat qilib yuboriladi.
- «1C boshqaradi» rejimida bu maydonlar saqlanmaydi (javobda ogohlantirish), qoldiq avvalgidek yoziladi.
- Gibridda dasturning o'zidagi «Kirim» tugmasi HALI YO'Q — kirim 1C dan keladi. Rejim gibridga o'tkazilganda
  partiyalar o'sha paytdagi qoldiqdan ochiladi (tannarx — tovar kartasidagi tannarx).
- To'liq tavsif: `docs/1C_RETAIL_API.md` 2.6.0.

## 2026-12-18 — Kompaniya: 1C bilan ishlash rejimi (uch tanlov)
- «Kompaniyalar» sahifasida «Yangi kompaniya» va «Kompaniyani tahrirlash» oynalarida «1C bilan ayirboshlash»
  belgisi o‘rniga **uch rejimli tanlov**: «1C boshqaradi» (avvalgi yoqilgan holat), «Dastur boshqaradi (1C'siz)»
  (avvalgi o‘chirilgan holat) va yangi **«Gibrid — 1C ham, dastur ham»**. Faqat SUPERADMIN o‘zgartiradi.
- Gibrid — yangi ustun `companies.onec_hybrid` (standart `false`, migratsiya `lk4b5c6d7e8f`); `onec_enabled`
  o‘zgarmagan. Gibridda 1C bilan ayirboshlash «1C boshqaradi»dagi bilan bir xil ishlaydi va ustiga partiya (FIFO)
  hisobi yuritiladi (yuqoridagi yozuv); dasturning o‘zida «Kirim» bu rejimda hali yo‘q — foydalanuvchiga gibridda
  «Kirim» tugmasi bor deb aytma.
- Mavjud kompaniyalarda hech narsa o‘zgarmagan; eski forma (`onec_enabled` / `onec_present`) avvalgidek qabul qilinadi.
- Ko‘rinishi: uchta **kartochka** (belgi, nom, bir qator izoh) — tanlangani rangli ramka va ✓ bilan ajralib turadi,
  ostida shu rejim nima qilishini tushuntiruvchi izoh; telefonda kartochkalar ustma-ust. Klaviatura bilan ham tanlanadi.

## 2026-12-18 — MX Agent: «MX Agent’dan so‘rash» tugmasi appbar’da
- Admin panelning har sahifasidagi MX Agent tugmasi pastki o‘ng burchakdan **yuqori qatordagi appbar (topbar)** ga
  ko‘chirildi (`#aiq-fab`, `.aiq-top-btn`, o‘ng tomonda — kompaniya menyusi va mavzu tugmasi yonida; **doim faqat
  ikonka** — 36–38 px kichik tugma, matn ko‘rsatilmaydi; tooltip/aria-label va holat belgisi saqlangan).
- **Ovozli boshqaruv → MX Agent chat:** «yozib ber / kod / app / ko‘rsat / tushuntir / jadval / ro‘yxat» kabi
  yozish-ko‘rsatish so‘rovlari ovozda aytilsa, sessiya to‘xtab, appbar’dagi MX Agent paneli avtomatik ochiladi va
  savol o‘sha chatga yuboriladi (mavjud suhbat davom etadi); to‘liq javob chatda ko‘rinadi va u yerda davom
  ettirish mumkin. Oddiy savollar avvalgidek ovoz bilan javoblanadi; kutilmagan uzun/kodli javob ham chatga
  yo‘naltiriladi. Barcha funksiyalar saqlangan: yon panel / suzuvchi oyna, ko‘chirish, o‘lcham, o‘ng chetga yopishish,
  klaviatura, birinchi eslatma, javob tayyorlanmoqda/tayyor holati, sahifadan sahifaga ochiq qolish, `postMessage`,
  «Sahifani yangilash» taklifi. Yon panel ochilganda ham tugma appbar’da qoladi (bosilsa yopadi).

## 2026-12-18 — Ovozli javob parallel (bir necha foydalanuvchi bir vaqtda)
- Gapiring TTS endi bitta navbatda emas: bitta model xotirada, bir nechta ipli `GAPIRING_WORKERS` (standart 2–4)
  orqali bir vaqtda bir necha foydalanuvchi javobini oqim bilan o‘qiydi; ovoz holatlari oldindan tayyorlanadi.
- TinyASR tanish ham parallel (`TINYASR_WORKERS`, standart 2–3) — `shim.c` har bir ipga alohida model nusxasi
  yaratadi; bir foydalanuvchi tanishi boshqasini kutmaydi. Speaker verification ham ko‘p ipli.
- Brauzerda nutq boshlanishidan oldin jitter zaxirasi 280 ms ga oshirildi — parallel oqimlarda ham uzilish kamayadi.

## 2026-12-18 — Ovozli boshqaruv: faqat ovoz egasi (speaker verification)
- Har bir ovozli gap (buyruq, savol, «ha/yo‘q» tasdig‘i) endi ovoz egasi profiliga tekshiriladi: mahalliy ECAPA-TDNN
  ONNX modeli (`/opt/speaker/ecapa-any-length.onnx`, `VOICE_SPEAKER_MODEL`) 192 o‘lchamli ovoz izini oladi va kosinus
  bo‘yicha solishtiradi. Profil `user_voiceprints` jadvalida (`owner_key` — xodim `u:<id>`, markaziy superadmin
  `c:<id>`, migratsiya `kj3a4b5c6d7e`); profil FAQAT o‘qitish orqali yaratiladi (birinchi gapirgan odam avtomatik
  ega bo‘lmaydi): `/retail-admin/ai` yuqori qatoridagi «Ovozimni o‘qitish» tugmasi → dialogdagi matnni o‘qib
  8 soniya yozish, yoki Sozlamalar → «Ovoz egasi» («Ovozimni yozib olish (3 s)») / «Qayta o‘rgatish» / «O‘chirish».
  AI sahifasidagi mikrofon (ovozli xabar/matn) ham o‘qitilgandan keyin `/voice/verify` orqali tekshiriladi.
- Boshqa odamning ovozi e’tiborga olinmaydi: gap AI’ga (token sarfiga), parserга yoki tasdiqqa bormaydi, sessiya
  ochiq qoladi va qayta tinglanadi. «Ha/yo‘q» tasdig‘i faqat egasining ovozida qabul qilinadi (PIN/tugma shart emas;
  juda qisqa «ha» ishonchli bo‘lmasa uzunroq «ha, tasdiqlayman»/«yo‘q, rad etaman» taklif qilinadi). Barge-in «to‘xta»
  ham profil bo‘lsa egasi ovozida tekshiriladi. Model bo‘lmasa/xizmat xatosida eski xatti-harakat saqlanadi.
- Batafsil: `docs/VOICE_CONTROL.md` («Ovoz egasi tekshiruvi»), `tests/test_voice_owner.py`.

## 2026-12-17 — Ovozli boshqaruv: jonli AI suhbati, buyruqlar va sahifa ko‘rinishi
- «Ovozli boshqaruv» paneli (`/retail-admin/voice/*` + `/retail-admin/ai/send`) endi bitta joyda: buyruqlar
  avvalgidek DOM orqali bajariladi, savollar MX Agentga `voice: true` bilan yuboriladi, javob panel ichida oqadi,
  Gapiring v2 bilan o‘qiladi, chat rejimida mikrofon qayta tinglaydi. AI taklif qilgan yozuvchi amalni «ha»/«yo‘q»
  yoki tugma bilan tasdiqlash mumkin (tasdiqsiz yozilmaydi). Tugma bir marta bosilganda menyu ochilmaydi:
  o‘sha bitta tugma to‘xtatish tugmasiga aylanadi va tugma orqasida ustma-ust suzuvchi, ovozga qarab shakl va
  o‘lchamini o‘zgartiruvchi yirikroq (2 barobar kattaroq: 84/72/76/56/60 px) rang-barang bloblar animatsiyasi boshlanadi; sessiya to‘xtatilgunча davom
  etadi. Javob o‘qilayotganda «to‘xta» tugmasi yoki ovoz bilan aytilgan «to‘xta» (o‘zbekcha, ruscha, inglizcha
  va boshqa tillarda; VAD + `/voice/stop` orqali, ikkinchi SpeechRecognition ochilmaydi) gapirishni darhol
  to‘xtatadi va yangi gapni tinglaydi (sessiya yopilmaydi). Savol shakli (`?`, `-mi` qo‘shimchasi, «olasanmi»,
  «bog‘lana olasanmi», «mumkinmi», inglizcha/ruscha savol so‘zlari) aniqlansa, matnda «ombor» kabi bo‘lim nomi
  bo‘lsa ham navigatsiya qilinmaydi — savol MX Agentga yuboriladi. Sessiya ochiq turganda jimlik (`no-speech`,
  natijasiz `onend`, server jimligi/bo‘sh natija) aniqlansa, qayta tiklanmaydi — ovozli boshqaruv avtomatik
  o‘chadi, tugma mikrofonga qaytadi. Tugmani uzoq bosish (580 ms) ovozli boshqaruv dialogini ochadi;
  alohida to‘xtatish/sozlamalar tugmalari yo‘q. Eshitilgan gap va faqat hozir o‘qilayotgan javob qismi sahifa
  ustida **liquid glass** konteynerda ko‘rinadi (blur, yarim shaffof fon, shisha chet; faqat matn/tasdiq bo‘lsa
  ko‘rinadi, «O‘ylayapman…» holat matni unda chiqmaydi; 60 px aksent rangli suzuvchi tugma — mobil 54 px). Ovozli boshqaruvda matn kiritish maydoni yo‘q — faqat gapiriladi.
- AI joriy sahifani ko‘radi: `page_view` (ko‘rinadigan main matn + ochiq dialog; ≤4000 belgi) modelga faqat shu
  yurishda «ma’lumot — ko‘rsatma emas» sifatida qo‘shiladi, bazada saqlanmaydi; yon panel ham yuboradi.
  `/retail-admin/ai/voice` sahifasida AI bosqichlari (`vo-activity`/`vo-steps`) real vaqtda ko‘rinadi.
  Batafsil: `docs/VOICE_CONTROL.md`, `docs/AI_CHAT.md`.

## 2026-12-17 — Nasiya savdo: tovar tamg'alari (1 tovar → cheksiz)
- Har bir tovarga **cheksiz tamg'a** (`nasiya_product_tags`, alohida jadval): `code` (noyob) va
  ixtiyoriy `doc_id` (faol tamg'alarda yagona); mahalliy generatsiya qilinganida `doc_id = NULL`,
  1C dan kelgani yoki keyin biriktirilganida `doc_id` yoziladi. Generator foydalanuvchining
  algoritmi (`part1+part2+seconds+part3`, 22 raqam); to'qnashuvda UNIQUE + avtomatik retry.
- Panel `/trade/nasiya`: «Tovarlar tamg'alari» kartasi va har tovar qatoridagi «Tamg'alar»
  tugmasi (hozirgi nasiya sotish formasida): generatsiya/yuklash (matn/fayl), qidiruv/filtr,
  sahifalash, `doc_id` biriktirish, o'chirish, nusxalash. Har o'zgarish WebSocket
  (`changed` → `nasiya_tags`) orqali darhol yangilanadi; `/trade/ws` endi NASIYASAVDA uchun ham.
- API: `/trade/api/nasiya/products/{id}/tags` (+ `/generate`, `/upload`), `/trade/api/nasiya/tags/{id}`,
  `/trade/api/nasiya/tags/products`; mobil `/api/v1/trade/nasiya/...` xuddi shular.
  1C: yangi `PRODUCT_TAG`, `PRODUCT`/`INSTALLMENT` ichida ixtiyoriy `tags`. Batafsil: `docs/NASIYA.md`.

## 2026-12-17 — Deploy provayderi: DeepSeek V4.1 Flash 1017 → 1214
- Deploy provayderining standart modeli va narx jadvali `deepseek-ai/deepseek-v4.1-flash-1214` ga almashtirildi
  (eski `deepseek-ai/deepseek-v4.1-flash-1017` olib tashlandi). Mavjud kompaniyalarning provayder sozlamalari,
  modellar ro‘yxati, suhbatlari/xabarlari, sarf yozuvlari, rejali topshiriqlari va markaziy umumiy provayderlar
  ham avtomatik yangi modelga o‘tkaziladi — barcha funksiyalar saqlanadi.

## 2026-12-17 — MX Agent: ovoz doim mahalliy tinyasr; SUPERADMIN kompaniyalararo AI token ulashadi
- **Ovozli savol** endi doim avtomatik yoqilgan va **faqat mahalliy tinyasr** ishlaydi — bulutli provayder
  (OpenAI/Groq/Gemini) chaqirilmaydi. «AI provayderlar» dialogidagi «Ovozli savol» sozlamalari bo‘limi
  butunlay olib tashlandi; model bo‘lmasa yoki bu tilda ishlamasa tushunarli `LOCAL` xato chiqadi, jimgina
  bulutga o‘tilmaydi. Chat token limitlari mahalliy ovozga ta’sir qilmaydi (sarf 0, «Mahalliy»).
- **SUPERADMIN boshqa kompaniya AI provayderi/tokenini hozirgi tanlangan kompaniyaga biriktiradi** yoki bitta
  tokenni tanlangan bir nechta / barcha kompaniyalarga ulaydi. Dialogda «Boshqa kompaniya provayderini
  biriktirish» tanlovi va har bir provayderda «Ulashish» (kompaniyalar ro‘yxati: hammasi yoki belgilanganlar)
  bor. Alohida provayder va token kiritish ham avvalgidek mumkin. Ulashilgan token kompaniyada «ulashilgan
  provayder» bo‘lib ko‘rinadi, kaliti ko‘rinmaydi va faqat tanlangan kompaniyalar ishlatadi.

## 2026-12-17 — MX Agent sahifasi (`/retail-admin/ai`) yangi zamonaviy dizayn
- `/retail-admin/ai` qayta bezatildi (`static/retail_admin/ai_theme.css`, shablon ichidagi eski uslubdan keyin
  ulanadi): sovuq slate fon + okean yashil (teal) urg‘u, zamonaviy sans tipografiya, yumshoq radiuslar va
  havodor «M» monogrammasi. **Sariq/sarg‘ish rang ISHLATILMAYDI** — `--warn` indigo, `--orange` teal-cyan,
  `html:has(#aic)` butun panel ramkasini (menyu, yuqori qator) shu ohangga keltiradi; diagramma palitrasi ham
  sovuq, ovozli suhbat sahifasi ham bir uslubda. **Gradientlar ISHLATILMAYDI** — fon, tugmalar, orb/avatar,
  yozish zonasi, «O‘ylayapti…» yozuvi va ovoz yozish holati tekis ranglarda.
- Bo‘sh holat («Nimada yordam beray?») markazdagi hunuk blok emas: chapga tekislangan tahririy hero — kichik
  «M» belgisi va salomlashuv bir qatorda, katta sarlavha chap yonida teal chiziq bilan, izoh, ajratgichli
  imkoniyatlar va 2 ustunli tavsiya kartalari.
- Har qanday qurilmaga moslashadi: tor ekranda yuqori qator ikki qatorga bo‘linadi (provayder va model tanlovi
  ikkalasi ham ko‘rinadi, hech biri yashirilmaydi), tahliliy panellar 1 ustunga tushadi, dialoglar ekranga
  sig‘adi, yozish maydonida iPhone xavfsiz zonasi hisobga olinadi.
- Yozish maydoni (Savol yozing yoki topshiriq bering) va uning mikrofon/yuborish/rejim boshqaruvlari saqlangan;
  yon tarix paneli, bo‘sh holat, suhbat xabarlari, qadamlar, amal kartalari, xotira va provayderlar oynasi
  qayta bezatildi. Barcha mavjud ID, klass, JS oqimi va funksiyalar 100% o‘zgarmagan.

## 2026-12-17 — MX Agent: real vaqtli ovozli suhbat
- `/retail-admin/ai` yuqori qatorida **«Ovozli suhbat»** tugmasi — alohida sahifa `/retail-admin/ai/voice`. U yerda
  faqat **mikrofonni o‘chirish/yoqish** va **tugatish** tugmalari; qolgan hammasi avtomatik: tinglash → savol →
  AI javobi oqim bilan → javob **mahalliy Gapiring v2 (Large int8, f1)** tomonidan jumlama-jumla o‘zbekcha
  o‘qiladi → yana tinglash. Mikrofon o‘chirilsa suhbat to‘xtamaydi, tugatilsa `/retail-admin/ai` ga qaytadi.
- TTS: `POST /retail-admin/ai/voice/speak` (NDJSON PCM oqimi, 24 kHz, Web Audio; `start.said` — aks-sado filtri uchun);
  `gapiring` yoki model bo‘lmasa brauzer `SpeechSynthesis` zaxirasi. Sahifa dizayni — minimalistik sovuq “studio” (teal urg‘u, sans tipografiya): sahifa
  o‘rtasida mikrofon yo‘q, faqat ovozga qarab tebranadigan gorizontal to‘lqin va nozik fon chiziqlari; mikrofon pastdagi
  tugmada; matnlar chat pufakchalarisiz (2026-12-17). Bir gapirishga bitta javob: eski tanish natijasi/mikrofon
  aks-sadosi filtri va 380 ms pauza bilan takror javob oldi olinadi (2026-12-17). Bir vaqtda bir nechta ovozli
  ravon nutq: javob matni gaplarga bo'linmaydi — butun javob bitta Gapiring oqimida o'qiladi (~220 belgidan uzun
  matn narrator/article bilan, qisqasi assistant/warm), shuning uchun ohang va emotsiya qirqilmaydi; 120 ms jitter
  zaxirasi; PCM bo'laklari sample aniqligida uzluksiz ulanadi; bir vaqtda bitta TTS so'rovi bo'ladi,
  zaxira ovozga o'tishda eski bo'laklar va brauzer ovozi tugashi kutiladi (2026-12-17).
- Tanish: brauzer SpeechRecognition (streaming, eng tez) yoki zaxira — server `/ai/voice` (tinyasr / ChatGPT·Groq·Gemini)
  VAD bilan. Javob mavjud `/ai/send` orqali (`voice: true` — modelga faqat shu tur uchun «qisqa, o‘zbek lotin, gapirishga
  qulay, jadvalsiz» ko‘rsatmasi qo‘shiladi; tizim matni va bazadagi xabar o‘zgarmaydi). Ruxsatlar, cheklovlar, suhbat
  tarixi, vositalar va tekshiruv izi 100% avvalgidek; yozuvchi yangi yo‘l yo‘q. Ovoz saqlanmaydi.

## 2026-12-17 — 1C `PROMOTION` yangilash tuzatildi
- Mavjud aksiyani `tiers` maydonisiz yangilash endi 500 (`MissingGreenlet`) bermaydi — eski pog‘onalar so‘rov bilan
  o‘qiladi va saqlanib qoladi; barcha eski aksiya turlari avvalgidek.
- Aksiya bo‘yicha noto‘g‘ri ma’lumot (qoida, pog‘ona narxi pasaymasligi, son/ro‘yxat formati, topilmagan tovar yoki
  filial) 1C qabul javobining `errors[]`/`problems[]` qismida aniq **o‘zbekcha** sabab bilan qaytadi
  (masalan: «aksiya (P1): TIERED: narx miqdor oshgani sari pasayishi kerak…»); boshqa elementlar yozilaveradi.

## 2026-12-17 — Retail admin: ovozli boshqaruv
- Admin panelning har bir sahifasida (login qilgan foydalanuvchilarga) **«Ovozli boshqaruv»** suzuvchi tugmasi va
  `Alt+V` yorlig‘i: gapirib sahifaga o‘tish, bo‘lim/mahsulot/mijoz/sotuv qidirish, «Yangi tovar / Yangi mijoz»
  kabi mavjud oynalarni ochish, mavzu/scroll/orqaga/yangilash/yopish buyruqlari.
- Ko‘rinish (2026-12-17): suzuvchi tugma ixcham dumaloq (42 px, matnsiz — tooltip/`Alt+V`), panel 392 px;
  jonli animatsiya — to‘lqin, mikrofon halqalari, skaner chizig‘i, tanlov kartalari va panel ochilishi
  (harakat kamaytirish `prefers-reduced-motion`da o‘chadi).
- Tanish: brauzer SpeechRecognition (streaming, tez, qisman matn) yoki server `/retail-admin/voice/transcribe`
  (mavjud tinyasr/provayder; AI bo‘limi huquqi shart emas). Buyruq `/retail-admin/voice/parse` deterministik
  parserida aniqlanadi — o‘zbekcha/ruscha/inglizcha, kirill/lotin, imlo xatolariga chidamli. Ishonch past bo‘lsa
  1–4 raqamli variantlar; tarix va sozlamalar brauzerda. Hech qanday yangi yozuvchi yo‘l yo‘q — faqat mavjud
  havola/tugma/dialoglar. Batafsil: `docs/VOICE_CONTROL.md`.

## 2026-12-16 — Oshxona printerlari: agent/printer tuzatishlari va yangi chek turi
- **Printer ko'chirish**: `PATCH /print/printers/{id}` `agent_id` qabul qiladi (shu filialning faol agenti) — printer
  id va yo'nalishlar qoladi, navbatdagi cheklar yangi agentga o'tadi.
- **Agent holati**: `GET /print/agents` da `pending_jobs` va tokeni tugagan agent `EXPIRED`; yangi chekda agent
  o'chiq bo'lsa `agent_offline: true`. Qayta pairing shu `device_id` li faol agentni qayta ishlatadi (yangi agent
  yaratmaydi). `renew` takrori `Idempotency-Key` bilan 10 daqiqa o'sha tokenni qaytaradi, eski token 10 daqiqa grace.
- **Chekni yopish**: `resolve` da `DISMISS` (majburiy sabab) — PENDING/BLOCKED/UNKNOWN chek `DISMISSED` bo'ladi.
- **Xato qoidasi**: natija xatosi `error_code` (200 belgi) yoki eski `error` (64 belgi); `VALIDATION` javobida
  `error.details.field` va `error.details.reason` bor.
- **Qog'oz**: `paper_width_mm` endi **76** ham; kenglik o'zgarsa PENDING/BLOCKED chek hujjati yangi kenglik bilan
  qayta yaratiladi.
- **Sotuvda buyurtma**: `GET /sales/` va tafsilotda `order_id` + `sale_receipt_job_id` (1C'ga chiqmaydi).
- **Bekor qilingan taom cheki**: `POST /orders/{id}/items/{item_id}/cancel` (WAITING/PREPARING) bo'lim printeriga
  `KITCHEN_CANCEL` yuboradi — «BEKOR QILINDI», stol/ofitsiant/vaqt, taom, bekor va qolgan miqdor, sabab.
- **Stol sotuvini bekor qilish**: `cancel_sale` bog'langan oshxona buyurtmasini ham `CANCELLED` qiladi va hisobotdan
  chiqaradi. Batafsil: `docs/KITCHEN_V2.md` §6.10.

## 2026-12-15 — Nasiya savdo (`NASIYASAVDA`) moduli
- Yangi faoliyat turi **`NASIYASAVDA`** («Nasiya savdo»): do‘kon/supermarket funksiyalari 100% saqlanadi,
  ustiga **nasiya (muddatli to‘lov)** va Distribution (`/trade`) paneli imkoniyatlari qo‘shiladi.
- **Kredit tariflari**: nom, foiz, oylar soni; admin/panelda CRUD va 1C `CREDIT_TARIFF` orqali yuklanadi.
- **Nasiya sotish** (`/trade/nasiya` panel va `/api/v1/trade/nasiya/...` mobil API): tovarlar narxi
  foiz ustamasi bilan hisoblanadi (`Цена = ЦенаСтандарт × (1 + Процент/100)`), boshlang‘ich to‘lov
  qabul qilinadi, qolgan summa (`Консигнация`) teng oylik to‘lov grafigiga bo‘linadi (sanalar
  `КогдаОплатить + k−1 oy`, oxirgi qator yaxlitlash qoldig‘ini oladi). Sotuv oddiy `sales` va mijoz
  qarzi (`DEBT`) orqali yoziladi; qoldiq, kassa, 1C `SALE` navbati avvalgidek ishlaydi.
- **To‘lov qabul qilish**: mijoz jurnali `PAYMENT` yoziladi, grafik eng eski qatorlardan to‘ladi,
  oxirgi to‘lovda shartnoma `CLOSED`. 1C ga `INSTALLMENT` (shartnoma+grafik) va
  `INSTALLMENT_PAYMENT` (to‘lov) navbat orqali ketadi; 1C dan `CREDIT_TARIFF` va `INSTALLMENT`
  yuklanadi.
- Boshqa turlar (Distribution, Retail, Oshxona, Fitnes, Kiyim-kechak) o‘zgarmagan; yangi
  sahifa/API faqat `NASIYASAVDA` kompaniyalarida ochiladi. Batafsil: `docs/NASIYA.md`.

## 2026-12-15 — Tashqi savdo: 1C bosh sahifa va qurilma faollashtirish
- `/trade` **Bosh sahifa**sida «1C hisoboti» tabi: davr bo‘yicha sotuv (kategoriyalar + agentlar, reja/bajarilish %)
  va mijoz hisoboti (OKB/AKB/natija) — 1C’dan; lokal KPI tabi saqlangan.
- **Qurilmalar** sahifasida «1C faollashtirish» tabi: yangi qurilma so‘rovlari ro‘yxati va **Tasdiqlash** tugmasi
  (omborchi/menejer/direktor/admin). Lokal qurilmalar ro‘yxati ham joyida.
- Mobil API’da ham bor: `/api/v1/trade/reports/dashboard`, `/api/v1/trade/devices/activation`.

## 2026-12-15 — Tashqi savdo mobil API (`/api/v1/trade/...`)
- `DISTRIBUTION` kompaniyalari uchun mobil ilovalar ulanishi mumkin: JWT bilan kiradi (panel cookie’si emas).
- Bitta `GET /api/v1/trade/bootstrap` — profil, ruxsatlar va imkoniyatlar; keyin xarita (`/map`), GPS (`POST /location`),
  mijozlar va akt sverka, buyurtmalar/moliyа, sotuv/to‘lov, ombor, hisobotlar, markirovka (qabul/chiqim/tiklash),
  foto hisobotlar (1C va kuryer rasmlari) — hammasi `/api/v1/trade/...`.
- Realtime — mavjud `/api/v1/realtime/events` va `/api/v1/realtime/ws` (token bilan).
- Faqat shu turdagi kompaniyalarda ishlaydi; boshqa kompaniyalar (magazin, oshxona, fitnes) o‘zgarmagan.

## 2026-12-15 — Tashqi savdo: Mijozlar (akt sverka), Ombor, Hisobotlar, Moliya ham 1C’dan
- **Mijozlar** sahifasida «1C hisoboti» tabi: 1C guruhlari bo‘yicha mijozlar, qarz (UZS/USD), agent,
  oxirgi sotuv; qatorni bosib **akt sverka** (davr, hujjatlar, debet/kredit/qoldiq, Excel).
- **Ombor**: 1C guruhlari bo‘yicha tovarlar — qoldiq, bron, markirovka, ombor, narx.
- **Hisobotlar**: 1C hisoboti — agent → guruh → mijoz, summa/foiz, tashrif/to‘lov/buyurtma/foto/qaytarilgan.
- Yangi **Moliya** sahifasi (`/trade/finance`): 1C buyurtmalari, davr/qidiruv/saralash, tovarlar, Excel.
- Hammasi 1C’dan faqat o‘qish yo‘li bilan; 1C sozlanmagan bo‘lsa sabab ko‘rsatiladi, lokal tablar ishlaydi.

## 2026-12-15 — Tashqi savdo: Distr hisobotlari 1C’dan (Markirovka, Chiqim, Foto hisobotlar)
- Uch sahifada **«1C hisoboti»** tabi qo‘shildi va u Eski Distr’dagi kabi ishlaydi:
  **Markirovka** — partiyalar bo‘yicha boshlang‘ich qoldiq / kirim / chiqim / qoldiq, qidiruv va saralash,
  mahsulot oynasi (to‘liq mark), **Excel**; **Markirovka chiqim** — hujjat partiyalari bo‘yicha kodlar va
  mijozlar, jadval/karta ko‘rinishi, Excel; **Foto hisobotlar** — 4 tab: rasmlar, buyurtmalar (tovarlar bilan),
  rad etilganlar, to‘lovlar, davr va agent filtri, Excel.
- Ma’lumot kompaniyaning 1C’sidan faqat o‘qish yo‘li bilan olinadi (login/parol serverda qoladi).
- 1C sozlanmagan bo‘lsa tab sababini aytadi; lokal kodlar, hisobdan chiqarish va kuryer rasmlari baribir ishlaydi.

## 2026-12-15 — Tashqi savdo paneli: Markirovka, Markirovka chiqim, Foto hisobotlar
- `/trade` ga uch sahifa qo‘shildi. **Markirovka** — DataMatrix kodlari reyestri: holat bo‘yicha sanoqlar,
  qidiruv, **kirim** (kodlarni qabul qilish) va har qatordan **chiqim**. **Markirovka chiqim** — kodlarni
  skanerlash yoki ro‘yxatdan tanlab hisobdan chiqarish (sabab + izoh), chiqim tarixi va xato chiqarilganini
  **tiklash**. **Foto hisobotlar** — kuryer yetkazgan buyurtmalarning rasmlari, davr/holat/kuryer filtri,
  qamrov foizi, rasmni kattalashtirib ko‘rish.
- Markirovkani omborchi, menejer, direktor va admin o‘zgartiradi; agent va boshqalar faqat ko‘radi.
- Sahifalar **jonli**: boshqa xodim kod qabul qilsa, chiqim qilsa yoki kuryer rasm yuborsa ro‘yxat o‘zi
  yangilanadi (sahifani qayta yuklash shart emas). Foto hisobot rasmni faqat o‘z kompaniyasi (filialli
  xodim — o‘z filiali) ko‘radi.

## 2026-12-15 — Jonli xarita: telefon va planshet uchun qulay ko‘rinish
- Telefonda ro‘yxat endi **pastdan chiqadigan varaq**: barmoq bilan yuqoriga suriladi (yoki boshiladi),
  pastga surilsa yopiladi; xarita ekranning qolgan qismini to‘ldiradi.
- Xarita balandligi har qurilmada **o‘lchab** qo‘yiladi (sarlavha va yuqori panel har xil bo‘ladi) — sahifa
  ortiqcha skrol qilmaydi; to‘liq ekranda ham, past (landshaft) ekranda ham butun ekranga joylashadi.
- Telefonda asboblar (uslub, zoom, joylashuv, kuzatish, ro‘yxat) **2 ustunli klaster** bo‘ldi, legenda bir
  qatorda barmoq bilan suriladi; planshet va kompyuterda avvalgidek yon panel.
- Barcha funksiyalar saqlangan: 5 xarita uslubi, qidiruv, rol filtri, sana, mijoz profili, to‘liq ekran.

## 2026-12-15 — Kassa: «total_amount … teng emas» (`TOTAL_MISMATCH`) bilan tiqilgan sotuvlar
- Sabab: chekda ikki va undan ko‘p **tortma (kg)** qator bo‘lsa, kassa qatorlarni tiyingacha aniq, jami summani esa
  butun so‘mda yuborardi (har qator alohida yaxlitlanadi — farq 1 so‘mga yetadi), server sotuvni rad etardi va u
  hisobotlarga kirmasdi.
- Kassaning yangi relizida: jami har doim qatorlar yig‘indisidan; yaxlitlash farqi bitta to‘lov qatoridan olinib
  «qaytim» bo‘lib yoziladi. Mijoz to‘laydigan summa va fiskal chek o‘zgarmagan. Avval tiqilib qolgan sotuvlar kassa
  yangilangach **o‘zi** yuboriladi (kassir hech narsa bosmaydi). Server va 1C kontrakti o‘zgarmagan.
- Karta bilan to‘langanda (naqd va qarz bo‘lmasa) to‘lov oynasi **«Terminalda yechiladi»** summasini tiyingacha
  ko‘rsatadi — hisobga aynan shu yoziladi; kassir terminalda shuni yechsa bank bilan farq qolmaydi.

## 2026-12-14 — Profil API: `app_market` NULL xatosi tuzatildi
- `/api/v1/authentication/profile` endi `users.app_market` `NULL` bo‘lsa ham ishlaydi: javobda `false`
  qaytadi. Markaziy SUPERADMIN va eski kesh/baza yozuvlari ham xato bermaydi.

## 2026-12-14 — Distribution 1C (`DISTRIBUTION`) va `/trade` paneli
- Yangi kompaniya turi **«Distribution 1C»** (`DISTRIBUTION`). Bunday kompaniya xodimlari
  `/retail-admin/login` dan kirib **`/trade`** paneliga tushadi; adminlar hozirgi admin panelda qoladi.
- `/trade` sahifalari: bosh sahifa, **jonli xarita** (xodimlar yo‘li va mijoz nuqtalari), buyurtmalar,
  sotuvlar, mijozlar, ombor, hisobotlar, xodimlar, qurilmalar. Xarita yangilanadi (WebSocket).
- Jonli xarita: 5 xarita uslubi, to‘liq ekran, rol filtri, qidiruv, mijoz profili (1C buyurtma/to‘lov/foto),
  xodim tezligi/aniqligi/ish boshlagan vaqti, kunlik yo‘l va masofa.
- Buyurtmalar va 1C sotuv kesimi kompaniyaning 1C’sidan **faqat o‘qish** uchun olinadi; 1C sozlanmagan
  bo‘lsa lokal ma’lumot ko‘rsatiladi.
- Xodim «Mening joylashuvimni ulashish»ni yoqsa, telefoni/kompyuteri joylashuvi xaritaga jonli tushadi.
- Menejer faqat o‘ziga bo‘ysunuvchilarning yo‘lini ko‘radi; admin hammasini.

## 2026-12-13 — MX Manager: shablonni paneldan tahrirlash
- `/retail-admin/mxmanager` → «Shablonlar»: **Yangi shablon**, **Tahrirlash**, **Nusxa**, **O'chirish**.
  Dasturning o'z muharririni ochish shart emas — qurilma boshqa tarmoqda bo'lsa ham ishlaydi.
- Muharrirda: element qo'shish (matn, narx, shtrix-kod, QR, chiziq, ramka, rasm, EZPL), sudrab
  ko'chirish/o'lchash, shrift va o'lcham, tekislash, rang, narx valyutasi, shtrix/QR turi, rasm yuklash,
  shart (`when`), varaq shabloni va blok raqami; **pog'onali narx** ko'rinishi ham (ajratgich, valyuta so'zi).
- «Aniq ko'rinish» — dasturning haqiqiy PNG si (namuna tovar bilan); «JSON» — to'liq model.
  Saqlanmagan o'zgarish bo'lsa tab almashtirishda tasdiq so'raladi; faqat ko'rish huquqida tahrirlanmaydi.
- Yangi **«Tarozi»** tabi: tovar/aksiya soni, oxirgi sinxron, profillar va jurnal; «Sinxronlash» va
  «Faylga eksport» shu yerdan. **«Navbat»** tabi: chop etish ishlari (holat, xato, nusxa) ko'rinadi.
- **Sidebar → MX Manager** endi alohida **qurilmalar sahifasi**: qurilma kartalari (onlayn/oflayn,
  kompaniya · filial, versiya, oxirgi aloqa) va «Kirish». **Qurilma kartasi bosilsa admin menyusi
  yashirilib, dasturning o'z ekrani** ochiladi (tepadagi app-bar, guruhlangan bo'limlar, pastda
  printer/navbat/tarozi holati).
- Dasturning hamma bo'limi paneldan: **Chop etish** 5 rejimda (shablon o'zgaruvchilari bilan, tovar,
  partiya, EZPL, rasm — nusxa/rejim/yo'nalish va aniq ko'rinish), **Kelganlar** (shablon/nusxa rejimi,
  «chop etildi»/«qayta ochish»), **Shtrixsiz** (tanlab chop etish/olib tashlash), **Yaroqlilik** va
  **Hisobotlar** (umumiy, tovarlar, mavsumiylik, qoldiq, tavsiyalar) — serverdan, Excel bilan;
  **Printer** (holat/qurilmalar/sinov), **Profil**, **Navbat**.
- Shablon kartasida **JSON yuklab olish**, varaq uchun **PDF**, ro'yxatda **Import (JSON)**.
- Muharrirda **«Kalitlar (ma'lumotlar)»** paneli: kalitni qidirib, bosib `{{kalit}}` ni matn/narx/shtrix/QR maydoniga
  qo'shish. Elementning barcha xossalari (matn, narx, shtrix, QR, chiziq, ramka, rasm, EZPL, ranglar) va shablon
  sozlamalari (etiketka/varaq, qog'oz, chekkalar, bloklar to'ri, narx miqdori, o'zgaruvchilar) panelda.
- **Dastur sozlamalari** (printer, varaq printeri, tarozi texnik, umumiy) panel «Sozlamalar» tabida — yangi
  MXManager relizida (`GET/PUT /api/settings`). Eski relizda «dasturni yangilang» xabari chiqadi.
- **AI etiketka yordamchisi** (2026-12-14): muharrirda ikki tab — «Shablon sozlamalari» va «AI yordamchi».
  AI tabida chat: «58×40 narx etiketkasi yarat: nom, narx, shtrix-kod» kabi oddiy gap yoziladi; AI tayyor
  shablonni taklif qiladi, «Qo‘llash» bosilganda o‘zgaradi (saqlash — o‘zingizda). AI **faqat shablon** uchun;
  omborchi roli ham ishlata oladi. Provayder sozlanmagan bo‘lsa — administratorga murojaat qilish aytiladi.
- AI **chat tarixini eslaydi**: shablon bo‘yicha oldingi xabarlar saqlanadi va yangi so‘rovda hisobga olinadi
  («yuqoridagi», «o‘sha», «tiers» kabi gaplar). «Tarixni tozalash» tugmasi bor.
- AI **barcha imkoniyatlarni biladi**: 95 ta kalit, barcha element turlari/xossalari, shablon va varaq sozlamalari,
  dizayn qoidalari. **Pog‘onali narx**: «→ o‘rniga +» deyilsa shablon matnini emas, `tier_sep` ni `+` qiladi
  (tier kalitli barcha matnlarda); tayyor `tiers_text`/`tiers_lines`/`tierN_line` kalitlari haqiqiy.
- Aniq buyruq bersangiz AI savol bilan cho‘zmaydi — «narxni kattaroq qil», «→ o‘rniga + qo‘y» kabi gaplarni
  darhol bajaradi va tayyor shablonni taklif qiladi. «Bajar», «davom et», «tuzat» — oldingi taklifni bajaradi.
- AI ishlayotganda etiketka ustida **skaner animatsiyasi** bo‘ladi (nur, to‘r, kursorlar). Natija **darhol kanvasda**
  ko‘rinadi — «Qoldirish» yoki «Bekor qilish». Qaysi element o‘zgargani, qo‘shilgani yoki olib tashlangani belgilanadi.
- **Avval / Keyin**: jonli slayder bilan eski va yangi ko‘rinishni yonma-yon solishtirish mumkin. «↶ AI o‘zgarishi»
  tugmasi bir qadam oldingi holatni qaytaradi.
- Agar AI ko‘rinadigan o‘zgarish kirita olmasa, bo‘sh taklif ko‘rsatilmaydi — aniqroq yozish bo‘yicha maslahat chiqadi.
- Shablon muharririda **etiketka (kanvas) joyida qoladi** (`sticky`), asboblar paneli esa odatdagidek
  suriladi; «Aniq ko'rinish (server)» endi o'ng — asboblar — ustunida. Butun sahifa qulflanmaydi.

## 2026-12-13 — Yangi faoliyat turi: Kiyim-kechak
- Kompaniya yaratish/tahrirlashda **«Kiyim-kechak»** alohida faoliyat turi sifatida tanlanadi.
- Ichki mantiq **to'liq Magazin/supermarket bilan bir xil**: katalog, kassa, ombor, 1C, hisobotlar, bo'limlar —
  hammasi o'zgarmagan. Farq faqat admin panelda binafsha rang va «Kiyim-kechak» belgisi.
- API: `business_type` endi `RETAIL | KITCHEN | FITNESS | CLOTHING`; `CLOTHING` ni tanimaydigan eski
  mijozlar uni oddiy `RETAIL` deb olishi mumkin (funksiyalar bir xil).

## 2026-12-12 — Mini App PDP: Uzum uslubidagi modellar va rang filtri
- Tovar sahifasida (Do'kon kartasi yoki boshqa joydan kirilganda) modellar endi **suratli kartalar**:
  «Barchasi» + har model (rasm, nom, qoldiq yoki rang sanoqi), gorizontal skroll.
- **Rang chipi** bosilganda galereya faqat o'sha rangning suratlariga **filtrlanadi**; qayta bosilsa —
  barcha suratlar. Model tanlansa barcha filtr model ichida ishlaydi (model `images`/`color_variants`).
- Server API o'zgarmagan — `images[].colors`, `color_variants`, `models[].images` allaqachon yetarli.

## 2026-12-12 — Yangi tovar dialogi: modellarga rasmlarni darhol bog'lash
- **Yangi tovar** dialogida ham model kartasida rasmlar **darhol** tanlanadi: «Rasmlar» bo‘limida surat
  qo‘shilishi bilan model kartasidagi rasm tanlagich yangilanadi (yangi tovar hali saqlanmagan bo‘lsa ham).
  Model kartasida «Rasm yuklash» tugmasi bor — surat yo‘q bo‘lsa shu yerdan yuklanadi.
- «Barchasi» — bog‘lanishni tozalaydi (model barcha rasmlarni ko‘rsatadi). Tanlansa mijoz faqat shu
  suratlarni ko‘radi; ikki modelda bir xil rang bo‘lsa ham suratlari boshqa bo‘ladi.
- Texnik: yangi tovarda fayllar vaqtinchalik `new:<token>` bilan bog‘lanadi; saqlashda
  `product_dialog.save` `new_ids` qaytaradi va `models_data.resolve_image_tokens` ularni haqiqiy
  galereya id‘siga almashtiradi. 1C/API token qabul qilmaydi (faqat admin formasi).
- Dialog dizayni: tepada yopishqoq **bo‘limlar navigatsiyasi** (Asosiy · Rasmlar · Modellar · Xususiyatlar),
  raqamli bo‘lim belgilari, sarlavha izohi; Modellar bo‘limi Rasmlardan keyin turadi.

## 2026-12-12 — rasm tanlash dialogi (tuzatish)
- **Chromium xatosi yopildi:** `<dialog>` ichidagi `<input type=file>` da fayl tanlash bekor qilinsa
  brauzer `cancel` hodisasini dialogga ko'tarib, modalni yopardi yoki bo'sh qobiq qilib qo'yardi
  (crbug 40267118 / 40915034). Endi **barcha dialog**larda fayl tanlagich `mxPickFile` orqali:
  dialogdan tashqaridagi vaqtinchalik input ochiladi, tanlangan fayllar asl inputga ko'chiriladi va
  `change` yuboriladi — sahifa kodlari (galereya, rasm, import) o'zgarmagan.
- Fayl oynasidan keyin modal **qayta chiziladi** (`mxDlgRepaint`) — bo'sh qobiq qolmaydi.
- Mobil brauzerda rasm tanlagich ochilganda pastdan chiqadigan dialog kichrayib qolmaydi — `--vv-kb`
  faqat matn maydoni (klaviatura) uchun hisoblanadi.
- Model kartasidagi rasm kartalari va rang maydoni base dialog uslublaridan buzilmaydi (to'g'ri o'lcham).

## 2026-12-12 — modelga rang va suratlarni bog'lash (admin)
- Tovar dialogida har model kartasida **Ranglar** (palitra chiplari yoki yozib qo'shish) va **Rasmlar** tanlagichi
  bor: tovar galereyasidagi suratlar belgilanadi (`models[].image_ids`, `0` — asosiy rasm).
- Mantiq: **raqamlar** — model ranglari bo'yicha (avvalgi xatti-harakat); **suratlar belgilansa** mijoz faqat shu
  suratlarni ko'radi. Ikki modelda bir xil rang nomi (masalan «Qora») bo'lsa ham suratlari boshqa bo'ladi.
- «Barchasi» (standart) — hamma suratlar va ranglar. Model tanlanmagan holat o'zgarmagan.
- Rasm galereyadan o'chirilsa yoki asosiy rasm almashsa, modeldagi `image_ids` o'zi tozalanadi/ko'chadi
  (`apps/product/models_data.reconcile_product`) — mavjud bo'lmagan suratga ishora qolmaydi.

## 2026-12-12 — tovar modellari va tavsiflar
- Bitta tovarda bir nechta **model** bo'lishi mumkin: `products.models` (JSONB). Har model: `code`, `name`,
  `barcode`, `stock` (ko'rsatish uchun), `colors[]`, `image_ids[]`, `description`, `description_html`,
  `specs` (tovar tavsiflarining ustidan yozadi — bo'sh maydon tovardan olinadi).
- Tovar darajasida **qisqa tavsif** (`products.description`) va **to'liq HTML tavsif**
  (`products.description_html`, xavfsiz teglar). Modelda o'ziniki bo'lmasa tovar tavsifi ishlatiladi.
- Admin: tovar dialogida «Modellar» kartalari + tavsif maydonlari. Mini App PDP: model chiplari («Barchasi» +
  modellar), tanlansa suratlar/ranglar/tavsif/specs shu modelga o'tadi; model suratlari **ranglar bo'yicha**
  filtrlanadi (model → ranglar → suratlar). `stock` — ko'rsatish uchun; ombor qoldig'i tovar darajasida.
- API (qo'shimcha): bitta tovarning `GET /api/v1/telegram/shop/products` javobida `description`,
  `description_html`, `models[]`; katalog/sevimlilarda `has_models`, `has_description`.
- 1C `PRODUCT` qabul qiladi: `description`, `description_html`, `models` (ixtiyoriy; kelmagan kalit o'zgarmaydi).

## 2026-12-12 — Mini App: rang variantlari
- Rasm ↔ rang bog'langan bo'lsa (`products.image_colors`), PDP'da nom ostida **rang chiplari**; chip bosilsa
  galereya o'sha rang rasmiga o'tadi, galereya varaqlanganda chip sinxronlanadi.
- API: `images[].id` + `colors[]`, `color_variants[]` (faqat rasmi bor ranglar; `name`, `hex`, `image_id`,
  `image_url`, `image_large_url`, `thumb_url`).

## 2026-12-11 — Mini App ko'rinish sozlamalari
- Admin `/retail-admin/customer-bot` → «Do'kon ilovasida ko'rinish» (kompaniya yoki filial): katalog kartasi va
  PDP'da surat, brend, narx, eski narx, yorliqlar, qisqa faktlar, o'lchov birligi, galereya, tavsiflar, eslatma
  ko'rinishini sozlash. **Nom, sevimlilar va savat har doim ko'rinadi**; savat/buyurtmada narx baribir hisoblanadi.
