# Filial chek shabloni — «Hammaga yuklash»

Kassa dasturidagi «Chek shabloni» sahifasida **menejer, admin, CEO yoki asosiy kassir**
(`is_main_cashier`) «Hammaga yuklash» tugmasini bosadi: shu kassadagi shablon JSON'i va
logotip (base64, joylashuvi, kengligi) filialga bog'lab serverga yoziladi. Filialdagi har
bir kassa uni **so'roqsiz** oladi va o'z shablonini almashtiradi:

- kirishda (login, qayta login — sinxron sahifasi orqali),
- appbar'dagi «Katalogni yangilash» bosilganda,
- jonli kanal ulangan bo'lsa — yuklangan zahoti (`receipt_template` hodisasi).

Internet bo'lmasa hech narsa bo'lmaydi va hech narsa ko'rsatilmaydi; keyingi urinish tortadi.
Boshqa filial hisobi bilan kirilganda kassa 0-versiyadan boshlaydi — o'z filialining shablonini oladi.

## Jadval

`receipt_templates` (tenant bazasi, migratsiya `x2a8b6c9d0e1`): `branch_id`, `version`,
`template` (JSON matn, server talqin qilmaydi), `logo` (base64, bo'sh = yo'q), `logo_align`
(`left|center|right`), `logo_scale` (0.2–1.0), `has_logo`, `uploaded_by`, `uploaded_by_name`,
`note`. Har yuklash **yangi qator** (`version = max + 1`) — hech narsa o'chirilmaydi, tarix
saqlanadi; amaldagi shablon filialning eng katta versiyasi. `(branch_id, version)` unikal.

## API

| So'rov | Kim | Nima |
|---|---|---|
| `GET /api/v1/receipt-templates/branch?after_version=N` | filialning istalgan xodimi | Amaldagi shablon. Versiya `N` dan yangi bo'lmasa — faqat `{branch_id, version, changed: false}` (logotip baytlari yurmaydi); yangi bo'lsa to'liq paket `changed: true`. 404 — hali yuklanmagan. |
| `GET /api/v1/receipt-templates/branch/history` | filialning istalgan xodimi | Versiyalar ro'yxati (yangi → eski): kim, qachon, izoh. |
| `PUT /api/v1/receipt-templates/branch` | MANAGER / ADMIN / SUPERADMIN / CEO yoki asosiy kassir | Yangi versiya. Tana: `template` (obyekt), `logo`, `logo_align`, `logo_scale`, ixtiyoriy `branch_id` (filialga biriktirilmagan rahbar uchun shart), `note`. Javob — saqlangan paket, `version` bilan. Keyin jonli kanalga `{"type":"receipt_template","branch_id","version"}` ketadi. |

Filial: hisob biriktirilgan filial; `branch_id` ko'rsatilsa — faqat o'z kompaniyasiniki, filialga
biriktirilgan hisob boshqa filialga yozolmaydi (403). Kassir/sotuvchi PUT qilsa 403.
Chegaralar: logotip base64 ≤ 2 000 000 belgi, shablon JSON ≤ 400 000 belgi.

## Kassa dasturi

`ReceiptTemplateSync` (`lib/app/services/receipt_template_sync.dart`): `pull()` (uch nuqtadan
chaqiriladi, `settings.receiptTemplateVersion` / `receiptTemplateBranchId` bilan solishtiradi,
`SettingsService.receiptTemplate/receiptLogo/receiptLogoAlign/receiptLogoScale` ni yozadi, ochiq
muharrir `applied` hisoblagichi orqali darhol yangilanadi) va `publish()` (muharrirdagi tugma,
`UserProfile.canPublishReceiptTemplate`). Chop etish, JSON eksport/import o'zgarmagan.
