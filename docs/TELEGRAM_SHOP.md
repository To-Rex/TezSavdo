# Telegram mijoz boti (do'kon boti)

Mijoz uchun Telegram bot: telefon raqamini bir tugma bilan ulashib **SMS kodsiz** kompaniyaga ulanadi, bot ichida
mobil ilovadagi hamma narsa bor (Telegram Mini App), buyurtma holati va xarid cheki shu chatga keladi. Kuryer botidan
(`docs/TELEGRAM_COURIER.md`) butunlay alohida: alohida bot, alohida jadvallar, alohida admin sahifa.

Kod: `apps/customer_bot/`, admin — `apps/retail_admin/customer_bot_pages.py` (`/retail-admin/customer-bot`, bo'lim
`customer-bot`), ilova — `templates/tgapp/shop.html` + `static/tgapp/shop.{js,css}`. Testlar — `tests/test_customer_bot.py`.

## 1. Ulash (admin panel → «Telegram bot (mijoz)»)

**Har kompaniya o'z botini ulaydi** — mijozlar uchun umumiy bot yo'q (egasining qarori, 2026-11-17; kuryer botida umumiy
bot avvalgidek). @BotFather'da yangi bot, token kiritiladi (getMe bilan tekshiriladi, shifrlab saqlanadi), «Ishga
tushirish»: **Webhook** (HTTPS; `/api/v1/telegram/shop/{tid}/webhook/{sir}`) yoki **Polling**. Bitta bot faqat bitta
kompaniyaga ulanadi: kuryer botining tokeni ham, boshqa kompaniyaning mijoz boti ham qabul qilinmaydi (va kuryer boti
tomonida aksincha). Avvalgi umumiy bot yozuvlari server ishga tushganda bir marta yopiladi (`service.retire_shared`):
umumiy botning o'zi o'chiriladi, uni tanlagan kompaniya «bot ulanmagan» holatiga qaytadi — sozlamalari va botdagi
mijozlari saqlanadi.

Ishga tushirishda server manzili (`app_base`) saqlanadi — do'kon ilovasi shu manzildan ochiladi. Telegram faqat HTTPS
manzildagi ilovani ochadi: HTTPS bo'lmasa bot matnli menyu bilan ishlaydi, ilova tugmalari chiqmaydi.

Sahifada mijozlarga **havola va QR** (kompaniya va har filial uchun — `?start=b<FILIAL>`, mijozning sukut do'koni bo'ladi),
«Chop etish», sozlamalar, botdagi mijozlar ro'yxati (qidiruv, holat, Excel, uzish).

## 2. Mijoz qanday kiradi

1. Havola / QR → «Start» → salomlashish (kompaniya logotipi banneri, sozlamadagi matn) va **«📱 Raqamni ulashish»**
   (`request_contact`) tugmasi.
2. Kontakt **faqat yozayotgan akkauntniki** bo'lsa qabul qilinadi (`contact.user_id == from.id`) — Telegram bunday
   kontaktda akkauntning tasdiqlangan raqamini beradi, OTP kerak emas. Faqat `+998` raqamlar (`normalize_phone`).
3. `register.join` (kassadagi QR biriktirish tartibi bilan bir xil):
   * hisob kompaniyaga allaqachon bog'langan → `EXISTING`;
   * kompaniyada shu telefonli mijoz bor → bog'lanadi, `LINKED`;
   * yo'q va **«Yangi mijozni ro'yxatdan o'tkazish»** yoqilgan → yangi mijoz (Telegramdagi ismi bilan), `CREATED`.
     **«1C ga yuborish»** yoqilgan va kompaniyada 1C sozlangan bo'lsa avval 1C da (`add_client`, izoh «TezSavdo Telegram
     bot: mijoz o'zi ro'yxatdan o'tdi») va o'sha kod bilan yoziladi. 1C javob bermasa mijoz ochilmaydi, mijozga «keyinroq
     urinib ko'ring», xato admin sahifada (`last_error`);
   * **ism yaroqsiz** (`register.name_problem`) — Telegram nomi faqat raqam / emoji / salomlashish (`😀😀😀`, `12345`,
     `salom`): chat `ASKNAME` holatiga o'tadi, raqam saqlanadi, **hech narsa yaratilmaydi** (mijoz ham, hisob ham,
     1C yozuvi ham). Bot «ism va familiyani yozing» deb so'raydi; yaroqli ism yozilgach oqim davom etadi
     (`join(ask_name=False)`). Ro'yxatdagi mijozning ismi bazada bor — so'ralmaydi. Qoida qasddan **keng** (yumshatma
     emas): kirill va lotin, apostrofning hamma ko'rinishi, chiziqcha, nuqta; bitta harfli ism ham o'tadi —
     yolg'on rad bermasin. Ilova yo'lida eski xatti-harakat saqlanadi (`ask_name=False`) va javobda `name_problem`
     ko'rsatiladi — yangi ilova o'zi ism so'raydi;
   * ro'yxatdan o'tkazish o'chiq → «do'konga murojaat qiling».
   * **«Do'konda tasdiqlash»** yoqilgan (2a-bo'lim) → yangi odam darhol mijoz bo'lmaydi, `WAITING`.
   Global hisob va bog'lanish — `mobile_service.ensure_account_and_link` (mobil ilova, kassa bilan bir xil hisob).
4. Chat ↔ mijoz: `customer_bot_links` (`ACTIVE`). Bitta hisob — bitta chat (raqam yangi Telegram akkauntiga o'tsa eski
   chat uziladi). Kompaniya — bot egasi, (kompaniya, chat) bo'yicha bitta bog'lanish.

**Faqat raqam ulashish** (egasining qarori, 2026-11-16): bot va do'kon ilovasida SMS / kod (OTP) bilan kirish yo'q va
qo'shilmaydi. Raqamini ulashmagan odamga bot har safar «Raqamni ulashish» tugmasini eslatadi, do'kon ilovasi esa
«Avval raqamingizni ulashing» sahifasini ko'rsatadi (`NOT_LINKED`) — hech narsa yuborilmaydi, hisob ham ochilmaydi. Kod bilan
kirish faqat mobil ilovada (`/api/v1/mobile/auth/request-code`, `/verify`) — u o'zgarmagan.

## 2a. Do'konda tasdiqlash (ixtiyoriy)

Standart holatda yangi odam botda o'zi ro'yxatdan o'tadi, ro'yxatdagi mijoz darhol ulanadi. Kompaniya **«Do'konda
tasdiqlash»** ni yoqsa (`apps/customer/signup_confirm.py`; sahifadagi alohida karta) **har bir yangi ulanish** kassada
tasdiqlanadi — egasining qarori (2026-11-21): yangi odam ham, raqami mijozlar ro'yxatida bor odam (`LINKED`) ham, hisobi
allaqachon bog'langan odam (`EXISTING` — masalan admin / kassa mijozni telefon bilan yaratgan) ham:

1. Raqamini ulashadi → chat `WAITING`: hech narsa ulanmaydi; yangi odamga kompaniya mijozi ham, 1C yozuvi ham
   **ochilmaydi**. Faqat markaziy hisob (`customer_accounts` — QR shu hisobga imzolanadi) va `customer_signup_requests`
   qatori (`WAITING`) bo'ladi.
2. Bot yo'riqnoma va QR yuboradi: «do'konda kassirga ko'rsating». Pastki menyu qisqa: `🔲 QR kodni ko'rsatish`,
   `🔄 Tekshirish`, `📍 Do'konlar` (faqat manzillar). Do'kon bo'limlari (katalog, buyurtma, hisob) va do'kon ilovasi
   (Mini App — `403 CONFIRM_REQUIRED`, QR bilan) hali yopiq.
3. Kassir kassada mijoz QR ini skanerlaydi — kassadagi mavjud «QR bilan biriktirish»
   (`POST /api/v1/customers/attach-by-qr`, kassa kontrakti **o'zgarmagan**). Ro'yxatdagi mijozga ulanadi
   (`X-Attach-Result: LINKED` / `EXISTING`, dublikat ochilmaydi), yo'q bo'lsa shu paytda ochiladi (`CREATED`;
   kompaniyada 1C sozlangan bo'lsa **avval 1C da** — `add_client`; 1C javob bermasa odam kutishda qoladi).
4. Botga **«✅ Tasdiqlandi»** xabari boradi, chat `ACTIVE` (`via = CONFIRMED`), to'liq menyu va do'kon ochiladi.

**Admin panelidan ham tasdiqlash mumkin** (egasining talabi 2026-12-10/11): **«Mijozlar»** sahifasida
(`/retail-admin/customers`) tasdiq kutayotgan odam **«Mijozlar ro'yxati»ning ichida** oddiy item bo'lib ko'rinadi —
nomi yonida kichik **«Tasdiq kutilmoqda»** belgisi va manbasi (Telegram bot / Mobil ilova), `Hisob` ustunida
«Ulanmagan». Tasdiqlash o'sha itemning **menyusida** («⋯» → **Tasdiqlash**,
`POST /retail-admin/customers/signup-request/{id}/confirm`) — alohida panel ham, alohida sahifa ham shart emas.
Xuddi shu tugma «Telegram bot (mijoz)» / «Alohida mobil ilova» sahifalaridagi kartada ham bor
(`…/customer-bot|…/customer-app/signup-request/{id}/confirm`). Natija kassa skani bilan **bir xil**
(`attach_account` — bitta yo'l): mijoz shu yerda ochiladi (1C sozlangan bo'lsa avval 1C da), hisob kompaniyaga
bog'lanadi, so'rov `CONFIRMED` (`via = ADMIN`, tasdiqlagan xodim `confirmed_by` da), botdagi chat faollashadi va
«tasdiqlandi» xabari boradi. Tugma faqat shu bo'limda **yozuvchi** rolga ko'rinadi (ko'ruvchiga 403); yopilgan /
boshqa kompaniya so'rovi — xato. Mijoz baribir do'konda ko'rilsin desa, kassa QR yo'li avvalgidek ishlaydi.

**Qayta ulanish ham yangi ulanish:** mijoz «🚪 Botdan chiqish» ni bosgan yoki admin chatni uzgan bo'lsa, qayta `/start`
→ raqam ulashganda yana kassada tasdiqlanadi (avvalgi tasdiq bekor — so'rov qaytadan `WAITING`). Boshqa Telegram
akkauntdan o'sha raqam ham — yangi ulanish. Faol chat (`ACTIVE`) esa qayta `/start` yoki raqamni qayta ulashganda
so'ralmaydi; kompaniya bilan bog'lanishi uzilgan bo'lsa — yangi ulanish. Qoida yoqilishidan oldin faol bo'lgan chatlarga
tegilmaydi.

Qoida ikki darajali — ikkalasi ham Telegram bot va alohida mobil ilova uchun **umumiy**:

| Daraja | Qayerda yoqiladi | Kimga tegadi |
|---|---|---|
| Butun kompaniya | «Telegram bot (mijoz)» yoki «Alohida mobil ilova» → **Do'konda tasdiqlash** → «Hamma yangi mijoz…» | Har qanday havola bilan ulanayotgan odam |
| Filial | O'sha kartadagi filiallar ro'yxati yoki **Filiallar** → filial menyusi → «Mijozni do'konda tasdiqlash» | Shu filial havolasi / QR si (`?start=b<ID>`) bilan kelgan **va filialsiz kelgan** (oddiy `t.me/<bot>`, `/start`) odam |

Filialsiz kelgan odam qaysi do'konga borishi noma'lum — qaysidir filialda qoida yoqilgan bo'lsa qat'iyrog'i olinadi
(tasdiq kerak). Qoidasiz filial havolasi bilan kelgan odam avvalgidek darhol ulanadi.

«Yangi mijozni ro'yxatdan o'tkazish» o'chiq bo'lsa ro'yxatda yo'q odamga avvalgi javob («do'konga murojaat qiling») —
tasdiqlash qoidasi bu holda ishlamaydi.

Tasdiq — faqat kassa QR skaneri: kassir odamni telefon raqami bilan «Mijozlar»ga qo'shishi yoki mijoz 1C dan kelishi
endi tasdiq emas (ro'yxatdagi mijoz ham tasdiqlanadi). Qoida o'chirilsa (yoki filial qoidasi olinsa) kutayotgan odam
`🔄 Tekshirish` ni bosganda (yoki botga biror narsa yozganda, do'kon ilovasini ochganda) avvalgi tartibda ulanadi.
Admin «Botdagi mijozlar» ro'yxatida kutayotgan chatni uzsa so'rovi bekor bo'ladi (`CANCELLED`).

## 3. Bot menyusi

`🛍 Do'kon` (ilova tugmasi), `📦 Buyurtmalarim` (sahifali, karta, bekor qilish — `NEW`/`PICKING` da, «✅ Qabul qildim» —
`DELIVERED` da; mobil ilova qoidalari bilan bir xil), `💳 Hisobim` (balans, valyutalar, ochiq qarzlar to'lash muddati bilan —
`debt_due.customer_debts`, bonus va yaqin kuyish), `🎁 Keshbek`, `🔲 Kassa uchun QR` (mobil ilova QR imzosi, 60 soniya —
kassa `attach-by-qr` bilan o'qiydi), `📍 Do'konlar` (sukut do'konni tanlash), `👤 Profil` (chiqish). Chat pastidagi «Menu»
tugmasi — do'kon ilovasi.

## 4. Do'kon ilovasi (Mini App)

`GET /tgapp/{bot_tid}?c={kompaniya}&p={sahifa}` (`p`: `order-ID`, `categories`, `cart`, `orders`, `account`). Kirish:
`POST /api/v1/telegram/shop/{bot_tid}/session` — `initData` imzosi bot tokeni bilan tekshiriladi (`webapp.verify`, 24 soat),
foydalanuvchi shu bot orqali raqamini ulashgan bo'lsa mobil ilova bilan bir xil mijoz tokenlari beriladi (token xotirada,
saqlanmaydi). Xatolar umumiy formatda (`apps/base/errors.py`): kod `error.code` da, `detail` — oddiy matn. Imzo xato —
`401 BAD_INIT_DATA`; hisob bloklangan — `403 ACCOUNT_BLOCKED`; raqam ulashilmagan — `403 NOT_LINKED` (`error.details.bot` —
bot nomi); raqam ulashilgan, lekin do'konda hali tasdiqlanmagan (2a-bo'lim) — `403 CONFIRM_REQUIRED`: token berilmaydi,
`error.details` da `qr_svg` (kassirga ko'rsatiladigan QR rasmi), `expires_in` (60 soniya), `company`, `bot`.

**Raqam ulashilmagan mijoz** ilovada «Telefon raqamingizni ulashing» sahifasini ko'radi: uch qadam va «Raqamni ulashish»
tugmasi (`Telegram.WebApp.requestContact` — Telegram'ning o'z oynasi, kontakt botga boradi, bot odatdagidek bog'laydi; ilova
`prompt: false` bilan natijani kutib o'zi ochiladi). Telegram bu oynani qo'llamasa — «Botga qaytish»: server shu payt chatga
«📱 Raqamni ulashish» tugmasini yuborgan (`bot.prompt_contact`, 90 soniyada bir marta) va chatni «raqam kutilmoqda» qilib
qo'ygan.

**Do'konda tasdiq kutayotgan odam** (`CONFIRM_REQUIRED`) ilovada «Do'konda tasdiqlang» sahifasini ko'radi: QR kod (javobning
o'zida keladi), «Tekshirish» va «Botga qaytish». Sahifa QR ni muddati tugashidan oldin o'zi yangilaydi — har yangilash
shu `session` so'rovi (`prompt: false`), u holatni ham tekshiradi: kassa skanerlagan bo'lsa do'kon o'zi ochiladi. Server
shu so'rovda kutayotgan chatni qayta tekshiradi (kassir telefon bilan qo'shgan bo'lsa ham kirish ochiladi).

Ilova mobil API'dan foydalanadi (`/api/v1/mobile/...`): katalog (qidiruv, kategoriyalar, chegirmalar, cheksiz ro'yxat,
filial narxi), bannerlar, tavsiyalar, sevimlilar, savat, buyurtma (yetkazib berish — saqlangan / yangi manzil, joylashuv;
yoki olib ketish), buyurtmalar va holati (yig'ish natijasi, o'rniga olingan / topilmagan tovar), bekor qilish, qabul
qilish, qayta buyurtma, balans, keshbek, manzillar, do'konlar, profil (ism, jins, tug'ilgan sana), korporativ xodimlar va
yetkazib beruvchilar (HEAD/MANAGER). Qo'shimcha (mijoz tokeni bilan):

| Yo'l | Nima |
|---|---|
| `GET /api/v1/telegram/shop/qr.svg` | Kassa QR rasmi (`X-QR-TTL`) |
| `GET /api/v1/telegram/shop/debts?tenant_id=` | Ochiq qarzlar xarid kesimida: `outstanding`, `due_date`, `state`, `days_text`, `comment` |
| `GET /api/v1/telegram/shop/history?tenant_id=&skip=&limit=` | Xaridlar, qaytarishlar, qarz to'lovlari (tovar nomlari bilan) |
| `GET /api/v1/telegram/shop/products?tenant_id=&codes=` | Tovarlar 1C kodi bo'yicha — katalog shakli va narxi + **to'liq `specs`** (tovar sahifasi, banner havolasi, qayta buyurtma) |

**Dizayn (2026-12-11, egasining talabi: «minimalistik, zamonaviy, AI shablonlarisiz — gradient va AI ranglarisiz»).**
Uslub — «jurnal»: iliq qog'oz fon, deyarli qora siyoh, BITTA chuqur yashil urg'u; **gradient, soya va «shisha» (blur)
effekti YO'Q** — faqat ingichka chiziqlar, bo'sh joy va tipografiya (`shop.css` boshidagi o'zgaruvchilar; yorug'/qorong'i —
`html[data-scheme]`). Katta sarlavhalar — serif (`--serif`: Iowan Old Style / Palatino / Georgia), interfeys — sans,
narxlar jadval raqamlarida. Pastki navigatsiya tekis, ustki chiziqli (`--i` bilan siljiydigan 2px belgi), yuqori panel
yopishqoq (aylantirilganda ostida chiziq — `html.scrolled`); telefonda maydonga yozilayotganda panel yashiriladi (`#app.kb`).
Emoji ishlatilmaydi — chiziqli ikonlar `shop.js` dagi `ICONS` da. «Orqaga» — Telegram BackButton va sahifadagi o'q;
buyurtma tugmasi — MainButton.

**Pastki panel — Do'kon · Kategoriyalar · Savat · Hisobim.** «Buyurtmalar» alohida tab emas: `Hisobim` sahifasidagi qator
(stack sahifa; `?p=orders` ham shu yerda ochiladi). **Yuqori panel (appbar):** kompaniya logotipi/nomi + filial tanlagichi,
o'ngda **sevimlilar tugmasi** — nishon sevimlilar sonini ko'rsatadi (`syncFavBadges` joyida yangilaydi) va bosilganda
ALOHIDA `Sevimlilar` sahifasi ochiladi (`push`); ichki sahifa sarlavhasi ixtiyoriy kichik izoh bilan (`pageHead(title,
extra, {sub, fav})`). **Kategoriyalar sahifasi** — plitkalar: «Barcha tovarlar», «Chegirmalar» va kategoriyalar (rasm
`contain` — to'liq, orqasida kategoriya rangi; nom ikki qatorgacha), bosilsa do'kon shu bo'limda filtrlanib ochiladi.
Mayda animatsiya: plitkalar navbat bilan chiqadi, tab ikonkasi ko'tariladi, sahifa mayin paydo bo'ladi — gradient, soya
va blur ishlatilmaydi.

**Ko'rinish sozlamasi (2026-12-11).** Admin `/retail-admin/customer-bot` → «Do'kon ilovasida ko'rinish»:
katalog kartasi va tovar sahifasida qaysi ma'lumot ko'rinishini **kompaniya** yoki **har filial** uchun alohida
belgilash mumkin. Sozlama katalog javobidagi qo'shimcha `display` maydoni bilan keladi (standart hammasi `true` —
o'zgartirilmasa ilova avvalgidek). Mini ilova shunga qarab **surat**, **narx**, brend, eski narx/chegirma, yorliqlar,
qisqa faktlar, o'lchov birligi, galereya, batafsil tavsiflar va pastdagi eslatmani yashiradi; **nom, sevimlilar va
savat har doim ko'rinadi** (surat/narx yashirilganda ham savat va buyurtma 100% avvalgidek ishlaydi — savatda narx
ko'rinadi). Boshqa ilovalar (`display` ni o'qimaydi) avvalgidek hamma narsani ko'rsatadi.

**Katalog kartasi:** `brand_name` (katta harfli mayda yozuv, bo'lsa), narx (chegirmada — g'isht rang + eski narx),
nom, va `highlights` — kafolat / o'lcham / ishlab chiqarilgan davlat kabi 2 ta qisqa fakt (server
`Product.specs.highlights` bilan tayyorlaydi). Rasmda «+» (savatda «− miqdor +»), sevimlilar va do'konda pastda
suzuvchi «Savatga o'tish» paneli.

**Tovar sahifasi (PDP)** — karta (yoki banner) bosilganda **alohida sahifa** ochiladi (`push` — oyna emas; orqaga —
stack va Telegram BackButton):
* **modellar** (2026-12-12) — tovarda `models` bo'lsa, nom ostida **suratli model kartalari** (Uzum uslubida, gorizontal skroll: «Barchasi» + modellar — har birida rasm, nom, qoldiq/rang sanoqi). Model tanlansa suratlar, ranglar, tavsif va tavsiflar shu modelga o'tadi; «Barchasi»ga qaytsa — umumiy. Model tanlash ixtiyoriy;
* **tavsif** — qisqa matn va yig'iladigan «Batafsil tavsif» (xavfsiz HTML); modelda o'ziniki bo'lmasa tovar tavsifi ishlatiladi;
* **rang variantlari** (2026-12-12) — tovarda `color_variants` bo'lsa (ya'ni ranglarga rasm bog'langan bo'lsa), nom ostida rang chiplari chiqadi; chip bosilsa galereya **faqat shu rangning suratlariga filtrlanadi** (galereya o'chirilgan bo'lsa — bitta rasm o'sha rangga almashadi), chip qayta bosilsa — barcha suratlar qaytadi. Model tanlanganda filtr model ichida ishlaydi. Faqat rasmi bor ranglar ko'rsatiladi; nom, narx, savat va boshqa funksiyalar o'zgarmagan;
* galereya — tovarning hamma rasmlari (`images[]`) barmoq bilan varaqlanadi (scroll-snap), ostida nuqtalar va kichik
  rasmlar (`.pdp-thumbs`; bosilsa — o'sha rasmga);
* serif nom, brend, katta narx (eski narx, chegirma %), yorliqlar, faktlar (`.pdp-facts`);
* pastda yopishqoq panel — `− miqdor +` va «Savatga qo'shish» / savatda bo'lsa «Tayyor · sum»; tarozi tovarida
  miqdor maydoni;
* **to'liq ma'lumotlar** — guruhlangan qatorlar (`.pdp-specs`): o'lcham/vazn, ko'rinish/material, kafolat, qo'shimcha
  (model, ishlab chiqarilgan davlat, qadoq, saqlash sharti, parvarish …). Bitta so'rov:
  `GET /api/v1/telegram/shop/products?codes=<1C kodi>` → `catalog_item(..., detailed=True)` `specs` beradi
  (`apps/product/specs.for_display` — `attributes` / `documents` kirmaydi, `Yo'q` bo'lgan mantiqiy maydon ko'rsatilmaydi).
  Katalog ro'yxatida `specs` YO'Q (javob og'irlashmasin) — kartada faqat `highlights`; `brand_name` katalogda ham bor.

## 5. Xabarlar (bepul, SMS dan alohida)

* **Buyurtma** (`notify_orders`) — `picking_service.notify` dan: yangi, yig'ilmoqda, yig'ildi, tasdiqlandi, tayyor, yo'lda,
  yetkazildi («✅ Qabul qildim»), bekor. Tugmalar hodisaga qarab (chaqiruvchi commit qilishidan oldin yuborilishi mumkin).
* **Xarid cheki** (`notify_sales`) — `cashback.service.accrue_after_sale` dan (sotuvning hamma yo'li): tovarlar, jami,
  bonus bilan to'langan, qarzga qolgan va to'lash muddati, keshbek, joriy balans. Mobil buyurtma sotuvi (`MO-…`) chiqmaydi.
* Hammasi fon vazifasi va alohida sessiyada — xatosi sotuv / buyurtmani buzmaydi. Telegram 403 (mijoz botni bloklagan) →
  bog'lanish `BLOCKED`, mijoz botga qayta yozsa o'zi tiklanadi.

## 6. Ma'lumotlar (markaziy baza)

* `customer_bots` — bot va kompaniya sozlamalari: `kind`, `token_enc`, `mode`, `status`, `webhook_*`, `app_base`,
  `signup`, `signup_1c`, `notify_orders`, `notify_sales`, `welcome_text`.
* `customer_bot_links` — chat ↔ kompaniya mijozi: `tenant_id`, `chat_id`, `tg_*`, `account_id`, `customer_id`, `phone`,
  `status` (`PENDING`/`WAITING`/`ACTIVE`/`BLOCKED`/`UNLINKED`; `WAITING` — raqam ulashilgan, do'konda tasdiq
  kutilmoqda, `customer_id` bo'sh), `via` (`EXISTING`/`LINKED`/`CREATED`/`CONFIRMED`), `branch_id`.
* `customer_signup_rules` — «do'konda tasdiqlash» qoidalari: `tenant_id`, `branch_id` (`0` — butun kompaniya), `confirm`.
* `customer_signup_requests` — tasdiq kutayotganlar ((kompaniya, hisob) — bitta qator): `phone`, `name`, `source`
  (`BOT`/`APP`), `branch_id`, `status` (`WAITING`/`CONFIRMED`/`CANCELLED`), `confirmed_at`, `customer_id`,
  `confirmed_by`, `confirmed_branch_id`, `via` (`QR` — kassa skanerladi; `LINKED`/`CREATED`/`EXISTING` — keyingi tekshiruvda).

Kompaniya bazasiga yangi jadval yo'q: yangi mijoz — oddiy `customers` qatori (1C kodi bilan yoki kodsiz).

## 7. Cheklovlar

* Bot faqat uni bir marta ishga tushirgan (`/start`) mijozga yoza oladi.
* Ilovani yopib-ochish yangi `initData` beradi; 24 soatdan eski imzo qabul qilinmaydi.
* Kuryer roli (mobil ilovadagi «yetkazib berishlar») bot ilovasida yo'q — kuryerlarning o'z boti bor.
