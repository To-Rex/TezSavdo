# Filial bo'ylab umumiy kassa sozlamalari — «Hammaga yuklash»

Chek shabloni (`docs/RECEIPT_TEMPLATE.md`) bilan bir xil mexanizm, lekin kalit bo'yicha
istalgan kassa sozlamasi uchun. Kalitlar:

| Kalit | Nima | Qiymat |
|---|---|---|
| `packet_barcodes` | Paket turlari — sotuvda taklif qilinadigan tovarlar (Sozlamalar → Paketlar) | shtrix-kodlar ro'yxati, `["4780…", …]` |
| `settings_access` | Kassa Sozlamalar sahifasida **asosiy kassirga** ochiq bo'limlar (kassa dasturi: Menejer → Ruxsatlar). Faqat MANAGER / ADMIN / SUPERADMIN / CEO yuklaydi (asosiy kassir o'ziga ruxsat bera olmaydi); qiymat tekshiriladi va tartiblanadi, `about` doim qo'shiladi | `{"main_cashier": ["appearance", "scanning", "printer", "packets", "station", "fiscal", "sale", "shtrix", "about"]}` — kalitlar: appearance, scanning, launcher, kiosk, keyboard, printer, packets, station, fiscal, sale, shtrix, data, developer, about |
| `fiscal_rules` | Kassaning **E-POS qoidalari** (Sozlamalar → Sotuv; `docs/KASSA.md` «Fiskal modul»): `wait` — fiskal modul javob bermasa kassa uni kutadi, `wait_seconds` — qancha (30, 60, 120, 300 yoki 0 — javob kelguncha), `auto_resend` — modul rad etgan chek tovar tuzatilgach o'zi qayta yuboriladi. Ikkalasi standart holatda o'chiq; yo'q kalit standart qiymat oladi, noto'g'ri qiymat — 400. Menejer / admin / CEO yoki asosiy kassir yuklaydi | `{"wait": true, "wait_seconds": 60, "auto_resend": false}` |
| `allow_negative_products` | Kassaning **«1C ruxsat bergan tovar» qoidasi** (Sozlamalar → Sotuv): `enabled` — 1C (yoki admin) tovarni qoldiqsiz sotishga ruxsat bergan bo'lsa (`products.allow_negative`), kassa uni qoldiq 0 bo'lsa ham sotadimi. `false` — ruxsat berilgan bo'lsa ham **qat'iy nazorat**: qoldiqsiz sotilmaydi, miqdor qoldiqdan oshmaydi (oddiy tovar kabi). Standart **yoqilgan**; yo'q kalit standart qiymat oladi, noto'g'ri qiymat — 400. Menejer / admin / CEO yoki asosiy kassir yuklaydi | `{"enabled": true}` |

Kassa dasturidagi Sozlamalar → Paketlar bo'limida **menejer, admin, CEO yoki asosiy kassir**
«Hammaga yuklash» tugmasini bosadi: shu kassadagi tanlov filialga bog'lab serverga yoziladi.
Filialdagi har bir kassa uni **so'roqsiz** oladi — kirishda, «Katalogni yangilash»da va jonli
kanal ulangan bo'lsa yuklangan zahoti (`branch_setting` hodisasi). Internet bo'lmasa hech
narsa bo'lmaydi; boshqa filial hisobi bilan kirilgan kassa 0-versiyadan boshlaydi.

## Jadval

`branch_settings` (tenant bazasi, migratsiya `y3b9c7d0e1f2`): `branch_id`, `key`, `version`,
`value` (JSON matn), `uploaded_by`, `uploaded_by_name`, `note`. Har yuklash **yangi qator**
(`version = max + 1`), hech narsa o'chirilmaydi; `(branch_id, key, version)` unikal.

## API

| So'rov | Kim | Nima |
|---|---|---|
| `GET /api/v1/branch-settings/{key}?after_version=N` | filialning istalgan xodimi | Amaldagi qiymat. Versiya `N` dan yangi bo'lmasa — `{branch_id, key, version, changed: false}`; yangi bo'lsa `value` bilan. 404 — hali yuklanmagan yoki noma'lum kalit. |
| `GET /api/v1/branch-settings/{key}/history` | filialning istalgan xodimi | Versiyalar (yangi → eski). |
| `PUT /api/v1/branch-settings/{key}` | MANAGER / ADMIN / SUPERADMIN / CEO yoki asosiy kassir | Yangi versiya. Tana: `value`, ixtiyoriy `branch_id` (filialga biriktirilmagan rahbar uchun shart), `note`. `packet_barcodes` uchun `value` matnlar ro'yxati bo'lishi shart (aks holda 400). Keyin jonli kanalga `{"type":"branch_setting","key","branch_id","version"}`. |

Filial va huquq qoidalari chek shabloni bilan bir xil (`apps/receipt_template/routes.py`:
`can_publish`, `_resolve_branch`). Qiymat ≤ 200 000 belgi.

## Kassa dasturi

`BranchSettingsSync` (`lib/app/services/branch_settings_sync.dart`): kalitlar ro'yxati
(`packet_barcodes` → `SettingsService.packetBarcodes`, `settings_access` → `mainCashierSections`, `fiscal_rules` →
`fiscalWait` / `fiscalWaitSeconds` / `fiscalAutoResend`, `allow_negative_products` → `allowNegativeProducts`),
`pullAll()` (kirish, katalog yangilash,
jonli hodisa), `publish(key)` (Sozlamalar → Paketlar → «Hammaga yuklash»), versiyalar
`SettingsService.branchSettingVersions` / `branchSettingsBranchId`.
