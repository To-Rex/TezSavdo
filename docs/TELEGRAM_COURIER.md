# Telegram kuryer boti — 2026-10-29

**Nima:** kompaniya o'z Telegram botini admin paneldan ulaydi **yoki** SUPERADMIN sozlagan **umumiy** botni yoqadi
(2026-10-30, pastda); kuryerlar (xodimlar) bir martalik kod bilan botga kiradi;
**tayyor** (`READY`) mijoz buyurtmasi filial kuryerlariga taklif bo'lib tushadi — birinchi «Olaman» bosgan oladi, yetkazib
«Yetkazildi» bosadi, mijoz ilovada «Qabul qildim» bosadi — kuryerga xabar boradi. Magazin sotuv yo'li o'zgarmaydi: bot
mavjud mijoz-buyurtma oqimining yana bir interfeysi.

Kod: `apps/telegram_courier/` — `control_models.py` (markaziy jadvallar), `api.py` (Bot API, httpx), `service.py`
(mantiq), `poller.py` (polling rejimi), `routes.py` (webhook); admin panel `apps/retail_admin/telegram_pages.py` +
`templates/retail_admin/telegram_bot.html`; testlar `tests/test_telegram_courier.py` (soxta Telegram API, real PostgreSQL).

## Admin panel — «Telegram bot (kuryer)» (`/retail-admin/telegram`, bo'lim `telegram`)

Huquq: ADMIN, SUPERADMIN, MANAGER — yozadi; boshqa rollarga bo'lim ko'rinmaydi.

1. **Token** — @BotFather bergan token; `getMe` bilan tekshirilib Fernet (`JWT_SECRET_KEY`) bilan shifrlangan holda saqlanadi,
   sahifada ko'rsatilmaydi. «Tokenni almashtirish» — ishlayotgan bot to'xtaydi, kuryer bog'lanishlari saqlanadi.
2. **Ishga tushirish** — rejim:
   - **Webhook** (tavsiya): `setWebhook` → `https://<server>/api/v1/telegram/courier/{tenant_id}/webhook/{secret}`;
     Telegram har so'rovda `X-Telegram-Bot-Api-Secret-Token` yuboradi, server ikkalasini tekshiradi. Ommaviy HTTPS manzil shart
     (`PUBLIC_BASE_URL` yoki so'rov hosti; formada o'zgartirish mumkin).
   - **Polling**: server o'zi `getUpdates` (long polling, 25 s) bilan so'rab turadi — ommaviy manzilsiz ham ishlaydi; app
     qayta ishga tushganda RUNNING+POLLING botlar o'zi ko'tariladi (`poller.start_all`).
3. **To'xtatish** — `deleteWebhook`, polling to'xtaydi; yangi takliflar yuborilmaydi, bog'lanishlar qoladi.
4. **Holat** — Telegram tomonidan jonli: bot nomi, webhook o'rnatilganmi, kutilayotgan yangilanishlar, oxirgi xato/hodisa.
5. **Kuryerlar** — «Foydalanuvchilar»dagi xodimlar (rol **DELIVERER — Yetkazib beruvchi**; «Hamma xodimlar» bilan boshqa rollar ham):
   «Kod berish» → 6 xonali kod 10 daqiqa, bir marta; kuryer botga `/start KOD` yuboradi yoki kodni yozadi. «Sinov xabari»,
   «Uzish» (kuryerga xabar boradi). Bitta xodim — bitta telefon: yangi chatdan ulansa eskisi uziladi.
   Kod berilgach sahifa **kod oynasini** ochadi (`?code=…&uid=…`, 2026-11-11): katta kod, qolgan vaqt, tayyor havola
   `https://t.me/<bot>?start=KOD` (nusxalash tugmasi) va shu havolaning QR kodi — kuryer skanerlaydi yoki havolani
   ochib «Start»ni bosadi. Kod bazada faqat xesh, shuning uchun oyna manzildagi kod shu kompaniyada shu xodimga
   berilgan, ishlatilmagan va muddati o'tmagan kodning xeshiga teng bo'lsagina chiqadi (`telegram_pages._fresh_code`).
6. **Yetkazish** — oxirgi 3 kun: tayyor / yo'lda / yetkazildi, kuryer, mijoz tasdig'i; READY buyurtmani «Kuryerlarga yuborish»
   (bot keyin yoqilgan bo'lsa).

## Umumiy bot — hamma kompaniyalar uchun bitta (2026-10-30)

Kompaniya ikki yo'ldan birini tanlaydi (ikkalasi ham to'liq ishlaydi, istalgan vaqt almashtirish mumkin):

| | O'z boti (`kind=OWN`) | Umumiy bot (`kind=SHARED`) |
|---|---|---|
| Kim sozlaydi | kompaniya admin: @BotFather token, webhook/polling | SUPERADMIN — `/retail-admin/telegram/global`: token, webhook/polling, to'xtatish; kompaniya faqat «Umumiy botni yoqish» bosadi |
| Bazada | `telegram_bots` qatori `tenant_id=<kompaniya>`, token shifrlangan | umumiy bot — `telegram_bots` qatori **`tenant_id=0`**, `kind=GLOBAL`; kompaniya — o'z qatori `kind=SHARED`, tokensiz, `status=RUNNING` = yoqilgan |
| Webhook | `/api/v1/telegram/courier/{tenant_id}/webhook/{secret}` | `/api/v1/telegram/courier/0/webhook/{secret}` (bitta) |
| Kuryer kirishi | kompaniya kodi → shu bot | kod → **kod qaysi kompaniyaniki bo'lsa** chat o'shanga ulanadi (kodlar butun tizimda noyob); kompaniya umumiy botni yoqmagan bo'lsa kod rad etiladi («o'z botiga kiring») |
| Xabar | filial nomi | filial + **🏪 kompaniya nomi** — bir kuryer bir nechta kompaniyada ishlashi mumkin, `/orders`, `/my` hammasini birlashtiradi |
| Tugmalar | buyurtma → kompaniya `tenant_id` dan | xuddi shunday; chat o'sha kompaniyaga ulanmagan bo'lsa — ogohlantirish |
| `/logout` | shu kompaniya bog'lanishi uziladi | umumiy botdagi hamma kompaniya bog'lanishlari uziladi |

Almashtirish: «Umumiy botga o'tish» — o'z boti to'xtaydi (webhook o'chadi, polling to'xtaydi), **tokeni saqlanadi**; «O'z botimga
o'tish» — `kind=OWN`, to'xtatilgan holatda, token bo'lsa «Ishga tushirish», bo'lmasa token kiritiladi (token kiritish ham
avtomatik o'z botiga o'tkazadi). Kuryer bog'lanishlari (`telegram_courier_links`) tegilmaydi — chat_id Telegram'da bot
bo'ylab bir xil, lekin kuryer **boshqa botga** yozishi kerak, shuning uchun o'tgach kuryerlarga yangi botni aytish lozim
(xohlasa qayta kod berish shart emas: bog'lanish bor, bot almashgan). Kod `service.runtime(control, tid)` orqali
«hozir qaysi bot ishlayapti» ni topadi: o'z boti RUNNING yoki (SHARED va umumiy bot RUNNING); yo'q bo'lsa xabar
yuborilmaydi, buyurtma oqimi buzilmaydi.

SUPERADMIN sahifasi umumiy botni tanlagan kompaniyalarni (yoqilgan/o'chirilgan, kuryerlar soni, oxirgi hodisa/xato)
ko'rsatadi. Umumiy bot to'xtatilsa uni yoqgan **hamma** kompaniyalarga xabar bormaydi — kompaniya sahifasida qizil
belgi chiqadi.

## Bot oqimi (kuryer tomoni)

| Hodisa | Nima bo'ladi |
|---|---|
| `/start` (ulanmagan) | kod so'raladi (eski pastki menyu bo'lsa olib tashlanadi) |
| `/id` (ulanmagan odam ham) | bot chat ID ni aytadi — MX Agent rejali hisobot / kuzatuv natijasini shu chatga yuborish uchun («MX Agent → Rejalar» formasiga kiritiladi, `docs/AI_CHAT.md`) |
| `/start 123456` yoki `123456` | kod to'g'ri → ulandi (`telegram_courier_links`: chat ↔ xodim, nom va filial snapshot); kompaniya logotipi bo'lsa **salomlashish banneri**, keyin yo'riqnoma + **pastki menyu**. Ulangan kuryer yangi kod yuborsa ham qayta ulanadi |
| buyurtma `READY` bo'ldi (admin «Tayyor») | filial kuryerlariga (filialsiz kuryer — hammaga) karta: № , filial, mijoz, 📞 telefon (bosib qo'ng'iroq), manzil + xarita havolasi, tarkib (yig'ilgan miqdor, yo'q tovar chiqmaydi), jami, izoh, vaqt + **«🚚 Olaman»** / «🗺 Xarita» |
| «Olaman» | atomar `UPDATE … WHERE status='READY' AND courier_user_id IS NULL` → `COURIER`, `courier_user_id`/`courier_name`; o'z xabari «Sizning buyurtmangiz» + **«📦 Yetkazildi» / «🗺 Google» «🧭 Yandex» (yo'l) / «↩️ Qaytarish»**; boshqalarning xabari «… — Jasur oldi» (tugmasiz); kech qolgan — «olgan» ogohlantirishi |
| «Yetkazildi» | tasdiq so'raladi (shu xabar tugmalari «✅ Ha, yetkazdim / ✖️ Yo'q») → faqat egasi → `DELIVERED`, `delivered_at`, kuryer hisobchisi +1; xabar «yetkazildi · vaqt, mijoz tasdig'i kutilmoqda» |
| **fotohisobot** (2026-11-06) | «Yetkazildi» dan keyin (rejim `OFF` bo'lmasa) buyurtma `photo_report=PENDING`, karta ostida «📸 Fotohisobot yuborish · #N» va alohida so'rov xabari. Kuryer **rasm(lar)ni shu chatga yuboradi** (rasm yoki rasm-fayl, izoh — caption; 10 tagacha) → «✅ qabul qilindi (N ta rasm)» + «✅ Tugatdim». Rasm yuborilmasa «Mening buyurtmalarim» va «Hisobim» eslatadi; «Majburiy» rejimda yangi buyurtma olinmaydi |
| mijoz `POST /api/v1/mobile/orders/{id}/confirm` | `customer_confirmed_at`; kuryerga «✅ Mijoz … qabul qildi» |
| «Qaytarish» | tasdiq so'raladi → `READY`, kuryer bo'sh, eski karta «navbatga qaytarildi» (tugmasiz), hammaga qayta taklif |
| `/orders` · «🛒 Tayyor buyurtmalar» | **bitta xabar**, 5 tadan sahifa (◀️ 1/3 ▶️, «🔄 Yangilash»): №, summa, tovar soni, manzil, filial; har biriga «🚚 Olaman · #N» (olgach karta keladi, ro'yxat yangilanadi) va «📋 Batafsil» (to'liq karta) |
| `/my` · «🚚 Mening buyurtmalarim» | `COURIER` buyurtmalarim — kartalar «Yetkazildi»/«Qaytarish» bilan |
| `/today` · «📊 Hisobim» | bugun yetkazilgan (soni, summasi), mijoz tasdiqlagan, yo'ldagi, olinmagan tayyor, jami yetkazganlar |
| `/profile` · «👤 Profil» | ism, kompaniya, filial, ulangan sana, yetkazganlar; «🚪 Botdan chiqish» (tasdiq bilan) |
| `/help` · «ℹ️ Yordam», tanilmagan matn | yo'riqnoma + pastki menyu |
| `/logout` | bog'lanish uziladi, pastki menyu olib tashlanadi |

**Ko'rinish (2026-10-31)** — `apps/telegram_courier/ui.py` (matnlar, tugmalar, banner; bazaga tegmaydi):
- **Pastki menyu** (reply keyboard, doimiy): «🛒 Tayyor buyurtmalar», «🚚 Mening buyurtmalarim», «📊 Hisobim», «👤 Profil»,
  «ℹ️ Yordam». Ulanganda, `/start`, yordam, sinov xabari (admin) va «mijoz qabul qildi» xabari bilan keladi — oldin ulangan
  kuryerlarga ham shu yo'l bilan yetib boradi. Tugma matni qo'lda yozilsa ham (emoji'siz) tushuniladi.
- **Bot profili**: «Menu» tugmasidagi buyruqlar (`setMyCommands`), bo'sh chatdagi tavsif va qisqa tavsif (kompaniya nomi
  bilan; umumiy botda nomsiz). «Ishga tushirish»da o'rnatiladi; oldin yoqilgan botlarda — jarayondagi birinchi yangilanishda
  bir marta. Xatosi botni to'xtatmaydi.
- **Salomlashish banneri**: kompaniya logotipi (admin «Kompaniya»da yuklangan) 1280×640 rasmga — logotip rangidagi och fon,
  o'rtada oq karta; matn rasmga yozilmaydi (kirill/shrift muammosi yo'q), sarlavha izohda. Logotip yo'q — faqat matn.
- **Callback'lar**: `take:ID`, `done:ID`, `drop:ID` — avvalgidek (eski xabarlardagi tugmalar ham ishlaydi); yangilari
  `cdone:`/`cdrop:` (tasdiq so'rovi), `back:` (tugmalarni qaytarish), `card:`, `lt:ID:SAHIFA`, `pg:SAHIFA`, `out:ask|yes|no`.
  Ro'yxat xabari kuzatilmaydi (kimdir olsa «Olaman» ogohlantirish beradi va ro'yxat yangilanadi); kartalar avvalgidek
  `telegram_order_messages` da.
- Buyurtma oqimi, holatlar, atomar olish, filial filtri, umumiy bot yo'naltirishi — o'zgarmagan.

Jonli kanalga `customer_order` hodisalari: `courier`, `delivered`, `confirmed` (docs/REALTIME.md) — admin panel/kassa yangilanadi.

## Yetkazish fotohisoboti — 2026-11-06

Kuryer buyurtmani topshirgach botga rasm yuboradi; rasmlar rahbariyat va xodimlarga ko'rinadi. Kod:
`apps/telegram_courier/photos.py` (rejim, qabul, saqlash, doira), bot oqimi `service.py` (`deliver_order`, `_on_photo`,
`ph:`/`phd:` tugmalari), admin `apps/retail_admin/delivery_report_pages.py` + `templates/retail_admin/delivery_reports.html`,
xodim API `apps/customer/order_routes.py`; testlar `tests/test_delivery_photos.py`.

- **Rejim** — kompaniya sozlamasi (`telegram_bots.photo_report`, «Telegram bot» sahifasi → «Yetkazish» → «📸 Fotohisobot»):
  `OFF` — so'ralmaydi (avvalgi xatti-harakat); `ON` (standart) — so'raladi va eslatiladi; `REQUIRED` — yetkazilgan
  buyurtmasining rasmi yuborilmaguncha kuryer yangi buyurtma **ololmaydi** («📸 Avval fotohisobot yuboring: #N»).
- **Qaysi buyurtmaga** — «Yetkazildi» chatni shu buyurtmaga bog'laydi (3 soat); «📸 Fotohisobot yuborish · #N» tugmasi
  boshqa buyurtmani tanlaydi; nishon yo'q bo'lsa kutilayotgan yagona buyurtma olinadi, bir nechta bo'lsa bot tanlashni so'raydi.
  Faqat o'zi yetkazgan (`DELIVERED`) buyurtmaga; umumiy botda ham ishlaydi (kompaniya — buyurtmadan).
- **Saqlash** — Telegram'dan yuklab olinadi (`getFile`), Pillow bilan WEBP: `large` ≤ 1600 px, `thumb` ≤ 480 px (EXIF
  to'g'rilanadi), MinIO `delivery/{tenant}/{order}/{photo}_large.webp|_thumb.webp` (tovar rasmlari ombori). Telegram/MinIO
  vaqtincha ishlamasa yozuv baribir qoladi (`stored=false`, `tg_file_id`) — rasm birinchi ko'rilganda bot orqali olib kelinadi
  va saqlanadi. Bir rasm ikki marta yozilmaydi (`tg_unique_id`), buyurtmaga 10 tagacha.
- **Kim ko'radi** — admin panel «Fotohisobotlar» (`/retail-admin/delivery-reports`, bo'lim `delivery-reports`, faqat o'qish):
  SUPERADMIN, ADMIN, MANAGER, CEO, SUPERVISOR, WAREHOUSE (omborchi), FINANCIST, CASHIER. Kartalar (buyurtma, kuryer, filial,
  mijoz, manzil, rasmlar — bosilsa kattalashadi), filtrlar (holat, kuryer, filial, davr, qidiruv), yig'indilar (qamrov %).
  Shuningdek «Mobil buyurtmalar» kartasida «Yetkazish fotohisoboti» bloki va «Telegram bot» sahifasidagi «Foto» ustuni.
  Xodim API: `GET /api/v1/orders/delivery-reports`, `GET /api/v1/orders/delivery-photos/{id}`, desk javoblarida
  `delivery_report` (docs/CUSTOMER_MOBILE_API.md).
- **Doira** — faqat o'z kompaniyasi (`tenant_id`); filialga biriktirilgan xodim — o'z filiali va filialsiz buyurtmalar
  (`photos.scope_orders` / `in_scope` — kassa «Buyurtmalar» va yig'uvchi bilan bir xil qoida); begona rasm — 404.
- Jonli kanal: `customer_order` hodisasi `action=photo` (`photo_count`). Mijozga SMS yuborilmaydi.

## Baza (markaziy)

| Jadval / ustun | Nima |
|---|---|
| `telegram_bots` | tenant → `kind` OWN/SHARED/GLOBAL, `token_enc` (SHARED da bo'sh), `bot_username`, `mode` WEBHOOK/POLLING/SHARED, `status` STOPPED/RUNNING/ERROR, `webhook_secret`, `webhook_url`, `last_update_id`, `last_error`, `last_event_at`; umumiy bot — `tenant_id=0` |
| `telegram_courier_links` | chat_id ↔ `user_id` (+ `user_name`, `user_branch_id`), `tg_username`, `status` ACTIVE/UNLINKED, `deliveries` |
| `telegram_pairing_codes` | kod hash (butun tizimda noyob — umumiy bot kod bo'yicha kompaniyani topadi), xodim, 10 daqiqa, `used_at`; bir kundan eski kodlar yangi kod berilganda tozalanadi |
| `telegram_order_messages` | buyurtma taklifi qaysi chatga qanday `message_id` bilan ketgani (olingach tahrirlash uchun) |
| `customer_orders.courier_user_id`, `courier_name`, `delivered_at`, `customer_confirmed_at` | Telegram kuryeri (tenant xodimi); mobil kuryer `courier_id` bilan birga — biri bo'lsa boshqasi bo'sh |
| `delivery_photos` | fotohisobot rasmi: `tenant_id`, `order_id`, `branch_id` (snapshot — doira uchun), kuryer, `tg_file_id`/`tg_unique_id` (unikal buyurtma ichida), `stored`, o'lcham, `caption` |
| `customer_orders.photo_report`, `photo_count`, `photo_reported_at` | fotohisobot holati: NULL (so'ralmagan) / `PENDING` / `DONE`, rasm soni, birinchi rasm vaqti |
| `telegram_bots.photo_report`; `telegram_courier_links.photo_order_id`, `photo_order_at` | kompaniya rejimi `OFF`/`ON`/`REQUIRED`; chat hozir qaysi buyurtma uchun rasm yuboryapti |

Jadvallar `ensure_control_schema` (create_all) bilan, yangi ustunlar `ALTER … IF NOT EXISTS` (config/tenancy.py).

## Cheklovlar

- Bitta kompaniya — bitta o'z boti. Bir nechta kompaniyaga xizmat qiladigan yagona bot — faqat SUPERADMIN'ning umumiy boti (`tenant_id=0`).
- Guruh chatlari qo'llanmaydi — faqat shaxsiy chat.
- Kuryer o'zi filialga biriktirilgan bo'lsa faqat o'z filiali (va filialsiz) buyurtmalarini ko'radi.
