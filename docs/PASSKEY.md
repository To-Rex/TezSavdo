# Passkey bilan kirish (admin panel)

Egasining talabi (2026-12-04): «Saytga superadminlar, xodimlar va boshqalar passkey yordamida kira olsin; passkey'ni
har kim o'z profilida sozlasin.»

## Foydalanuvchi uchun

- **Passkey nima** — parol o'rnini bosadigan kalit. Telefon yoki kompyuterda saqlanadi, yuz (Face ID), barmoq izi
  (Touch ID), Windows Hello yoki ekran qulfi PIN-kodi bilan ochiladi. Qurilmadan chiqmaydi, soxta saytda ishlamaydi.
- **Qo'shish**: yuqori o'ngdagi menyu → «Profil va passkey» (`/retail-admin/profile`) → «Passkey qo'shish» → nom
  (masalan «Ish telefonim») → «Davom etish» → qurilma tasdiqlashni so'raydi. Har qurilmaga alohida qo'shiladi.
  Kirganingizdan 10 daqiqadan ko'p o'tgan bo'lsa — xavfsizlik uchun parol bir marta so'raladi.
- **Kirish**: login sahifasida «Passkey bilan kirish» tugmasi yoki login maydonini bosganda brauzer taklif qilgan
  passkey. Kompyuterda telefondagi passkey'ni QR-kod orqali ishlatish ham mumkin (brauzerning o'zi taklif qiladi).
- **Domen**: passkey qaysi manzilda yaratilgan bo'lsa FAQAT o'sha yerda ishlaydi (`market.mxsoft.uz` dagisi
  `tezsavdo.uz` da ko'rinmaydi) — bu WebAuthn qoidasi. Boshqa manzil uchun o'sha manzilda alohida qo'shiladi.
  Profil sahifasi buni ko'rsatadi («… uchun» belgisi).
- **Telefon yo'qolsa** — profil sahifasidan o'sha passkey'ni o'chiring. Parol bilan kirish har doim ishlayveradi.
- **Profil surati** — «Profil» sahifasining yuqori chapidagi avatar yonidagi tugma yoki «Surat yuklash» orqali
  xodim ham, markaziy superadmin ham o'z suratini yuklaydi / almashtiradi / o'chiradi. Surat 320×320 WEBP bo'lib
  qayta ishlanadi, profil va yon menyuda ko'rinadi; boshqa odamning surati ochilmaydi.
  Xodimning surati «Xodimlar» (`/retail-admin/users`) ro'yxatida, markaziy superadminning surati
  «Superadminlar» (`/retail-admin/superadmins`) sahifasida ham ko'rinadi.

## Qoidalar (yumshatilmasin)

Kod: `apps/passkey/` (`control_models.py`, `service.py`), yo'llar `apps/retail_admin/passkey_pages.py`, sahifalar
`templates/retail_admin/profile.html`, `login.html`, umumiy JS `static/passkey/passkey.js`. Kutubxona — `webauthn`
(py_webauthn, Duo).

1. **Markaziy baza**: `passkey_credentials` (credential_id → egasi: `CONTROL` + `control_users.id` yoki `TENANT` +
   `tenant_id` + `users.id`) va `passkey_challenges`. Login so'ralmaydi — brauzer qaytargan `credential_id` bo'yicha
   bitta qidiruv hisobni topadi.
2. **Kirish — yagona yo'l**: passkey tekshirilgach `_LoginResult` quriladi va `routes.login_response` chaqiriladi
   (cookie va yo'nalish parol bilan kirishdagi bilan bir xil: kassir — veb-kassaga, superadmin — kompaniyaga /
   «Kompaniyalar»ga). Passkey yo'lida alohida cookie yozilmaydi.
3. **Hisob har kirishda qayta o'qiladi**: o'chirilgan (`deleted_at` / yo'q), `BLOCKED` / `INACTIVE`, kompaniya yoki
   filial bloklangan (`account_block_reason`), kompaniya nofaol — rad. `account_created_at` mos kelmasa (raqam boshqa
   hisobga o'tgan) — rad. Hisob o'chirilganda (`DELETE /user-manager/{id}`, kompaniya o'chirilganda) passkey'lari ham
   o'chadi.
4. **Challenge** bazada, 5 daqiqa, BIR MARTALIK (tekshiruvdan oldin `DELETE … RETURNING`, darhol commit).
   Ro'yxatdan o'tkazish challenge'i egasiga bog'langan — boshqa odam ishlata olmaydi.
5. **Domen**: RP ID va origin so'rov domenidan (`X-Forwarded-Host` / `X-Forwarded-Proto`), faqat HTTPS; istisno —
   `localhost` / `127.0.0.1` (lokal sinov). O'zgartiruvchi har so'rovda `Origin` sarlavhasi shu origin bo'lishi shart
   (CSRF).
6. **Foydalanuvchini tasdiqlash (UV) majburiy** (qo'shishda ham, kirishda ham): passkey parol O'RNIGA ishlaydi.
   Parametrlar: rezident kalit majburiy, UV `preferred` (server baribir talab qiladi), ES256 + RS256, attestatsiya
   `none`, mavjudlari `excludeCredentials` da.
7. **Hisoblagich** kamaysa yoki teng qolsa (0 dan tashqari) — rad (`COUNTER_MISMATCH`, logga «nusxa ko'chirilgan
   autentifikator» ogohlantirishi); yangilash shartli (`WHERE sign_count = eski`).
8. **Yangi passkey** — faqat yaqinda kirgan sessiyada (`FRESH_SECONDS` = 10 daqiqa; `login_response` tokenga `iat`
   yozadi) yoki parolni qayta kiritib: o'g'irlangan cookie bilan doimiy passkey qo'shib olinmasin.
9. **Faqat o'ziniki**: nomini o'zgartirish / o'chirish faqat egasiga (boshqasiniki — 404). Administrator ham boshqa
   odamning passkey'ini ko'rmaydi. MX Agent orqali passkey yo'llari chaqirilmaydi (`ai_chat/actions.EXCLUDED`).
10. **Tenant bazasidagi SUPERADMIN** (markaziy `control_users` da yo'q) — passkey yo'q: uning sessiyasi `sa` token
    bilan va qaysi kompaniyada ekani bir ma'noli emas.
11. Profil sahifasi har rolga ochiq: `di.SECTION_ALIASES` — `profile` va `passkey` → `home` (bosh sahifa bo'limi
    hech qachon yopilmaydi).

## Yo'llar (faqat admin panel, JSON)

| Yo'l | Kim | Nima |
|---|---|---|
| `GET /retail-admin/profile` | kirgan har kim | profil + passkey ro'yxati |
| `GET /retail-admin/profile/avatar` | kirgan har kim | o'z profil surati (WEBP, ETag/304) |
| `POST /retail-admin/profile/avatar` | kirgan har kim | surat yuklash/almashtirish (`photo`, 5 MB gacha) |
| `POST /retail-admin/profile/avatar/delete` | kirgan har kim | suratni olib tashlash |
| `GET /retail-admin/users/{id}/avatar` | `users` bo'limi | xodim surati (joriy kompaniya doirasida) |
| `GET /retail-admin/superadmins/{id}/avatar` | markaziy SUPERADMIN | superadmin surati |
| `POST /retail-admin/passkey/register/options` | kirgan | `{password?}` → `{publicKey}` |
| `POST /retail-admin/passkey/register/verify` | kirgan | `{credential, name}` → `{id, name, device}` |
| `POST /retail-admin/passkey/login/options` | hamma | → `{publicKey}` (allowCredentials bo'sh, UV `required`) |
| `POST /retail-admin/passkey/login/verify` | hamma | `{credential}` → `{redirect}` + sessiya cookie'si |
| `POST /retail-admin/passkey/{id}/rename` | egasi | `{name}` |
| `POST /retail-admin/passkey/{id}/delete` | egasi | → `{credential_id, rp_id}` (brauzer Signal API bilan qurilmaga bildiradi) |

Xato kodlari (`error.code`): `INSECURE_ORIGIN`, `BAD_ORIGIN`, `BAD_REQUEST`, `BAD_RESPONSE`, `CHALLENGE_EXPIRED`,
`INVALID`, `UV_REQUIRED`, `COUNTER_MISMATCH`, `NOT_REGISTERED`, `WRONG_DOMAIN`, `ALREADY_ADDED`, `TOO_MANY` (20 ta),
`REAUTH_REQUIRED`, `REAUTH_FAILED`, `ACCOUNT_BLOCKED`, `ACCOUNT_GONE`, `COMPANY_INACTIVE`, `SUPERADMIN_TENANT`,
`ACCOUNT_UNKNOWN`, `NOT_FOUND`, `NAME_REQUIRED`, `RATE_LIMITED`.

Testlar: `tests/test_passkey.py` — testdagi dasturiy autentifikator (EC P-256, `fmt: none`) bilan to'liq oqim.
