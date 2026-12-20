# SMS shlyuzi (Xabarchi)

Backend SMS'ni [Xabarchi](https://xabarchiapp.uz) orqali yuboradi — bu foydalanuvchining Xabarchi hisobiga
ulangan **telefon (SIM)** orqali yuboradigan shlyuz (operator SMS-markazi emas). Model — Telegram kuryer boti
bilan bir xil: kompaniya **o'z API kalitini** ulaydi yoki SUPERADMIN sozlagan **umumiy** shlyuzni yoqadi.

Kod: `apps/sms/` (`xabarchi.py` — REST mijoz, `service.py` — mantiq, `control_models.py` — markaziy jadvallar),
admin panel `apps/retail_admin/sms_pages.py` (+ `templates/retail_admin/sms.html`, `sms_global.html`),
testlar `tests/test_sms_gateway.py`.

## Xabarchi API (hujjat: xabarchiapp.uz/docs)

| | |
|---|---|
| Bazaviy manzil | hujjatdagi `…/api/v1` (`XABARCHI_API_URL` env yoki shlyuzda `base_url` bilan o'zgartiriladi) |
| Auth | `X-API-Key: xab_live_…` — panelning «API» bo'limida, ruxsatlar `sms.send`, `sms.read` |
| Yuborish | `POST /public/messages` `{to: [...], text, priority: urgent\|transactional\|bulk, deviceId?, scheduledAt?}` → `201` + xabarlar massivi (`id, to, text, status, segments, …`) |
| Ro'yxat | `GET /public/messages?status=&search=&page=&pageSize=` → `items[], total, countsByStatus` (`sms.read`) |
| Holatlar | `scheduled → queued → sending → sent → delivered` yoki `failed` (`failReason`: `no_sim`, `no_balance` …) / `canceled` |
| Xatolar | `{code, message}`: `auth_error`, `forbidden`, `quota_exceeded` (oylik limit; bepul 500/oy), `invalid_phone`, `rate_limited` (30 so'rov/daqiqa) |

160 belgidan (kirillcha 70) uzun matn segmentlarga bo'linadi va har biri alohida hisoblanadi — shuning uchun
xabar matnlari lotin o'zbekchada va qisqa.

## Ikki rejim

| | Kompaniya kaliti (`OWN`) | Umumiy shlyuz (`SHARED` → `GLOBAL`) |
|---|---|---|
| Kim sozlaydi | kompaniya admini — «SMS shlyuzi» sahifasi (menejer faqat jurnalni ko'radi) | SUPERADMIN — «Umumiy shlyuzni boshqarish» (`/retail-admin/sms/global`) |
| Kalit | kompaniyaning o'z Xabarchi hisobi, o'z qurilmasi va limiti | bitta kalit, hamma yoqgan kompaniya uchun |
| Qator | `sms_gateways.tenant_id = <tid>, kind=OWN` | kompaniya: `kind=SHARED` (kalitsiz); umumiy: `tenant_id=0, kind=GLOBAL` |
| Yoqilgan | `status=ENABLED` va kalit bor | kompaniya `ENABLED` **va** umumiy `ENABLED` + kalit |

Kalit Xabarchi'da tekshirilib (`GET /public/messages?pageSize=1`; `forbidden` — kalit haqiqiy, faqat yuborish
ruxsati) `JWT_SECRET_KEY` dan Fernet bilan shifrlanadi (`api_key_enc`), ko'rsatish uchun `key_hint`
(`xab_live_7Kd2…9xRf`). Umumiyga o'tganda o'z kalit saqlanib qoladi — qaytish oson.

`service.runtime(control, tid)` → `(kompaniya qatori, kalit egasi qatori)` yoki `None` (SMS ketmaydi).
Hisoblagichlar (`sent_count`, `failed_count`, `last_error`) ikkala qatorda ham yuritiladi.

## Nima yuboriladi

| Tur (`sms_messages.kind`) | Qachon | Shlyuz |
|---|---|---|
| `OTP` | mijoz ilovasi tasdiqlash kodi (`POST /api/v1/mobile/auth/request-code`) | **faqat umumiy** (kompaniyaga bog'lanmagan); yo'q bo'lsa eski `.env` provayderi, u ham yo'q bo'lsa kod logga va javobda `dev_code` |
| `ORDER_ACCEPTED` / `ORDER_READY` / `ORDER_COURIER` / `ORDER_DELIVERED` / `ORDER_CANCELLED` | mobil buyurtma hodisasi (`picking_service.notify`) — kompaniyaning `notify_*` bayrog'i yoqilgan bo'lsa; telefon — mijoz hisobi (`customer_accounts.phone`) | kompaniya shlyuzi (o'z yoki umumiy) |
| `TEST` | admin paneldagi «Sinov SMS» | shu sahifaning shlyuzi |
| `MANUAL` | `service.send(...)` bilan boshqa joylardan | — |

Standart bayroqlar: faqat `notify_ready` yoqilgan (har SMS pul). Matn boshida yuboruvchi nomi (`sender_name`,
bo'sh — kompaniya nomi): `Lola Market: #1240 buyurtmangiz tayyor — olib ketishingiz mumkin.` (manzilli
buyurtmada «tez orada kuryer yetkazadi»). Hodisa SMS'i **fon vazifasida** (`spawn`) alohida control sessiyada —
xatosi buyurtma oqimini hech qachon buzmaydi.

Har yuborish `sms_messages` ga yoziladi: `SENT` (Xabarchi qabul qildi — `provider_message_id`, `provider_status`,
`segments`) yoki `FAILED` (`fail_reason` — kod + o'zbekcha izoh). Admin sahifasida oxirgi 30 kun, tur/holat filtri.

## Admin panel

- «Xizmatlar → SMS shlyuzi» (`/retail-admin/sms`, bo'lim kaliti `sms`; ADMIN va SUPERADMIN yozadi; MANAGER, CEO va SUPERVISOR faqat ko'radi — sozlash, yoqish / o'chirish va sinov SMS ularga yo'q): KPI (bugun /
  xato / oy), ulanish kartasi (umumiyni yoqish · o'z kalitimni ulash · almashtirish · o'chirish · kalitni o'chirish),
  «Xabarchi bilan tekshirish» (`?check=1` — kalit holati, `countsByStatus`), hodisa bayroqlari + yuboruvchi nomi +
  `deviceId`, sinov SMS, yuborilganlar ro'yxati. Ro'yxatda **tasdiqlash kodi SMS'lari** ham bor (2026-11-11): OTP
  kompaniyaga bog'lanmagan (`tenant_id = 0`), shuning uchun faqat shu kompaniya mijozlariga ketganlari chiqadi —
  telefon (oxirgi 9 raqam) kompaniya `customers` dagi asosiy/qo'shimcha raqamga teng yoki mijoz hisobi kompaniyaga
  bog'langan (`service.company_otp_phones`); mijoz ismi kartasiga havola bilan. Faqat SUPERADMIN / ADMIN / MANAGER /
  SUPERVISOR ko'radi (`sms_pages.can_see_otp`; SUPERVISOR bo'limni faqat o'qiydi), boshqa rollarda (CEO) ro'yxat
  avvalgidek. SMS matni **kod bilan to'liq** ko'rsatiladi (egasining qarori, 2026-11-11 — mijozga kodni aytib
  yuborish uchun; kod 3 daqiqa amal qiladi), shuning uchun ro'yxat faqat shu to'rt rolga ochiq. Umumiy sahifada
  (`/sms/global`) kod avvalgidek yashirin.
- SUPERADMIN: `/retail-admin/sms/global` — umumiy kalit, yoqish/o'chirish, manzil/qurilma, sinov, qaysi kompaniyalar
  tanlagan, OTP statistikasi (kod matni yashirin).

## Sozlash va ko'chish

- Markaziy jadvallar `sms_gateways`, `sms_messages` — `ensure_control_schema` (create_all) bilan o'zi yaratiladi;
  Alembic yo'q.
- Eski usul `.env`: `XABARCHI_API_KEY` (+ `XABARCHI_API_URL`). Birinchi ishga tushishda umumiy qator yo'q bo'lsa
  kalit **umumiy shlyuzga ko'chadi** (`service.bootstrap_from_env`), keyin admin paneldan boshqariladi. Env kalit
  zaxira sifatida (`apps/customer/sms_providers.py`, yangi kontraktga o'tkazilgan) qoladi.
- Testlar: `xabarchi.transport` ga `httpx.MockTransport` qo'yiladi (haqiqiy SMS ketmaydi).
