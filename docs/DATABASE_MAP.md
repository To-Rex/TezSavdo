# Ma'lumotlar ombori xaritasi

PostgreSQL bazasi qanday qurilgan, qaysi jadval nima uchun kerak va bir filialni
(yoki butun bazani) qanday tozalash mumkin.

> Bu hujjat **amaliy** — har bo'limda tayyor SQL bor. Ularni `psql` da ishlatish mumkin:
> ```bash
> PGPASSWORD=parol psql -h 95.182.117.242 -U postgres -d MxSale
> ```

---


> **Multi-tenant (2026-09-09):** bu xarita BITTA kompaniya bazasining
> (`company_<id>_db`) tuzilishi. Har kompaniyaning o'z bazasi bor, `companies`
> jadvalida faqat o'zining qatori. Kompaniyalar ro'yxati, superadminlar va
> login→tenant indeksi markaziy `MXMarket` bazasida (`tenants`, `control_users`,
> `user_index`, `token_index`). Qarang: [MULTI_TENANT.md](MULTI_TENANT.md).
> Filialni tozalash SQL'lari o'sha kompaniya bazasida yuritiladi.

## 1. Umumiy manzara

Butun tizim **beshta qatlam**dan iborat:

```
KOMPANIYA (companies)
   └── FILIAL (branches)                    ← 1C dagi filial kodi shu yerda
         ├── OMBOR (warehouses)             ← qoldiq shu yerda turadi
         ├── KASSA (cashboxes)              ← sotuv shu kassada bo'ladi
         └── FOYDALANUVCHI (users)          ← kassir shu filialga biriktiriladi

TOVAR (products)                            ← MILLIY katalog, hech kimga tegishli emas
   └── NARX (prices)                        ← tovarni filialga "biriktiruvchi" halqa
   └── SHTRIX-KOD (product_barcodes)
   └── QOLDIQ (stocks)                      ← ombor bo'yicha

SOTUV (sales) ──> sotuv qatorlari, to'lovlar, qaytarishlar
MIJOZ (customers) ──> qarz harakatlari, balans
```

### Eng muhim uchta qoida

**1) Tovar hammaniki, narx — sizniki.**
`products` jadvalidagi 74 000 dan ortiq tovar **umummilliy spravochnik**. Hech qaysi
kompaniyaga bog'lanmagan. Tovar do'konga faqat **narx kiritilganda** ko'rinadi.

**2) Narx qaysi filialga kiritilgan bo'lsa — tovar o'sha filialda ko'rinadi.**

| `prices` qatori | Kimga ko'rinadi |
|---|---|
| `branch_id` = 15 | faqat 15-filialga |
| `branch_id` bo'sh, `company_id` = 17 | 17-kompaniyaning **barcha** filiallariga |
| ikkalasi ham bo'sh | **hammaga** (milliy narx) |

> Uchinchi tur juda ehtiyotkorlik talab qiladi: bitta bunday qator butun O'zbekiston
> bo'ylab hamma kassaga chiqadi. Odatda kerak emas.

**3) Ma'lumot o'chirilmaydi, arxivlanadi.**
Deyarli hamma jadvalda `deleted_at` ustuni bor. `DELETE` o'rniga sana qo'yiladi —
yozuv bazada qoladi, lekin API va kassaga chiqmaydi. Qaytarish uchun `NULL` qilinadi.

```sql
-- narxni arxivlash (o'chirmasdan)
UPDATE prices SET deleted_at = now() WHERE id = 94;
-- qaytarish
UPDATE prices SET deleted_at = NULL WHERE id = 94;
```

---

## 2. Jadvallar ro'yxati

### Tashkiliy tuzilma

| Jadval | Nima saqlaydi | Muhim ustunlar |
|---|---|---|
| `companies` | Kompaniyalar | `name`, `inn`, `base_url` (1C manzili), `asl_belgi_token` |
| `branches` | Filiallar | `name`, `company_id`, **`external_id`** (1C dagi filial kodi) |
| `warehouses` | Omborlar | `name`, **`external_id`** (1C ombor kodi), `branch_id`, `company_id` |
| `cashboxes` | Kassalar | `name`, **`external_id`** (1C kassa kodi), `branch_id`, `is_active` |
| `users` | Foydalanuvchilar | `username`, `user_type`, `company_id`, **`branch_id`**, `user_1c_login/password` |
| `access_tokens` | Kirish tokenlari | `access_token`, `user_id`, `expires_in` |

> `external_id` — bu **1C dagi kod**. 1C bilan bog'lanish shu ustunlar orqali ketadi.
> Filialga 1C kodi biriktirilmasa, 1C u filialning sotuvini ajrata olmaydi.

### Katalog

| Jadval | Nima saqlaydi | Eslatma |
|---|---|---|
| `products` | Tovarlar | Milliy katalog. `company_id` odatda bo'sh. `image_updated_at` — rasm belgisi (rasm MinIO'da: `products/{tenant}/{id}/large.webp`, `thumb.webp`, `card.webp`). `labels` (JSONB, matnlar ro'yxati) — mijoz ilovasi yorliqlari («Yangi»…), admin yozadi. `min_stock` — «tugayotgan» chegarasi. `allow_negative` — kassa minusga sotish sozlamasi o'chiq bo'lsa ham shu tovar sotiladi (1C `PRODUCT` / admin kartasi; standart `false`) |
| `product_images` | Tovarning QO'SHIMCHA rasmlari (galereya) | Asosiy rasm `products.image_updated_at` da qoladi; bu yerda undan keyingilari: `product_id`, `position` (tartib), `width` / `height` / `size_bytes`, `image_hash` (sha1 — takror qo'yilmasin), `uploaded_by`. Fayllar MinIO'da: `products/{tenant}/{product}/g/{id}/large.webp`, `thumb.webp`, `card.webp`. Asosiyga ko'tarilgan yoki olib tashlangan yozuv — `deleted_at` (fayllari o'chiriladi) |
| `product_bundle_items` | To'plam (sovg'a to'plami) tarkibi — `docs/BUNDLES.md` | To'plamning o'zi — oddiy tovar (`products.is_bundle = true`), soni — uning `stocks` dagi qoldig'i. Bu yerda ichidagi tovarlar: `bundle_id` (to'plam), `product_id`, `quantity` (BITTA to'plamdagi miqdor), `mode` (`SUBTRACT` «ayir» — do'kon qoldig'idan band; `ADD` «qo'sh» — qoldiqdan tashqari), `position`. Tarkibdan chiqarilgan — `deleted_at`. BAND saqlanmaydi, hisoblanadi: shu ombordagi to'plamlar soni × `quantity` (faqat SUBTRACT) — kassaga «qoldiq − band» boradi |
| `product_categories` | Kategoriyalar | `parent_id` orqali daraxt. `image_updated_at` — mijoz ilovasi plitka rasmi belgisi (MinIO: `categories/{tenant}/{id}.webp`), `color` — plitka foni `#RRGGBB`/`#AARRGGBB` |
| `product_brands` | Brendlar | |
| `product_barcodes` | Shtrix-kodlar | Bitta tovarda bir nechta bo'lishi mumkin |
| `prices` | **Narxlar** | `product_id` + `branch_id`/`company_id`. Tovar ko'rinishini shu hal qiladi. `price` har doim so'mda; narx valyutada yuklangan bo'lsa asl qiymati `price_cur`, valyutasi `price_currency`, o'girilgan kurs `currency_rate` (so'mdagi narxda bo'sh; kurs o'zgarsa `price` qayta hisoblanadi — `MULTI_CURRENCY.md` 11) |
| `promotions`, `promotion_products` | Aksiyalar | `branch_id` bo'sh bo'lsa — butun kompaniyaga. Mijoz ilovasidagi `old_price`/chegirmali narx ham shundan (alohida «eski narx» ustuni yo'q) |
| `banners` | Mijoz ilovasi bannerlari («Nima yangiliklar?») | `branch_id` bo'sh — hamma filial; `starts_at`/`ends_at`, `sort_order`, `is_active`, `link_type`/`link_value`; rasm MinIO'da (`banners/{tenant}/{id}.webp`), jadvalda `image_updated_at` belgisi. O'chirish — `deleted_at` |
| `customer_shop_views` | Telegram mini ilova ko'rinishi: katalog kartasi va tovar sahifasida nima ko'rinadi | `company_id`; `branch_id = 0` — butun kompaniya (umumiy), `> 0` — shu filialning alohida sozlamasi (kompaniya ustiga qo'yiladi). `card` / `pdp` — JSONB bayroqlar (`apps/customer_bot/shop_views.py` registri); kalit yo'q — ko'rinadi. Filial qatori olib tashlansa — `deleted_at` (keyingi saqlashda tiklanadi) |

### Qoldiq

| Jadval | Nima saqlaydi | Eslatma |
|---|---|---|
| `stocks` | Joriy qoldiq | `product_id` + `warehouse_id` = bitta qator |
| `stock_movements` | Qoldiq tarixi | Har o'zgarish: `INCOME`, `SALE`, `ADJUSTMENT`, `RETURN` |
| `marking_codes` | Markirovka kodlari | Sotilganda `sale_id` biriktiriladi |

### Savdo

| Jadval | Nima saqlaydi | Bog'lanish |
|---|---|---|
| `sales` | Sotuv sarlavhasi; qarzga sotuvda `debt_due_date` (qaytarish sanasi), kassir izohi `comment`; valyutada savdo: `currency`, `currency_rate`, `total_amount_cur` (summalar har doim so'mda — `MULTI_CURRENCY.md`) | `branch_id`, `warehouse_id`, `cashbox_id`, `cashier_id`, `customer_id` |
| `sale_items` | Sotuv qatorlari | `sale_id` (sotuv o'chsa — birga o'chadi). `bundle` (JSON) — «to'plam sotuvi» tamg'asi: qator to'plam bo'lsa sotuv paytidagi tarkibi va fiskal bo'linish; oddiy qatorda NULL (`sale_return_items.bundle` ham shunday) |
| `payments` | To'lov usullari; qator valyutasi `currency` / `currency_rate` / `amount_cur`, `is_change` — boshqa valyutada berilgan qaytim (manfiy) | `sale_id`, `cashbox_id`, `payment_type` (`CASH`/`CARD`/`DEBT`...) |
| `sale_revisions` | Sotuv tahriri tarixi: oldingi/keyingi holat (JSON), kim, qachon, nega | `sale_id` (sotuv o'chsa — birga o'chadi) |
| `sale_returns` | Qaytarishlar | `sale_id` |
| `sale_return_items` | Qaytarish qatorlari | `return_id` |
| `return_payments` | Qaytarishdagi pul | `return_id`, `cashbox_id` |
| `fiscal_receipts` | Fiskal cheklar | `sale_id` |
| `fiscal_events` | Kassaning E-POS (fiskal modul) bilan muammolari — kassa fonda yuboradi (`POST /fiscal/events`): javob bermadi / rad etdi / yuborilmadi, sabab turi, modul so'zlari. Faqat ko'rish uchun (admin «E-POS muammolari»); sotuvga ta'sir qilmaydi | `sale_id` (FK emas), `event_key` (noyob) |

### Mijozlar

| Jadval | Nima saqlaydi |
|---|---|
| `customers` | Mijozlar, `balance` (UZS qarzi), `external_id` (1C kodi) |
| `currency_rates` | Valyuta kurslari (1C / admin), tarix bilan — `docs/MULTI_CURRENCY.md` | `company_id`, `branch_id` (bo'sh — hamma filial), `currency`, `rate`, `valid_from` |
| `customer_balances` | Valyuta bo'yicha balans |
| `customer_transactions` | Qarz harakati: `SALE` (qarzga oldi), `PAYMENT` (to'ladi); `cash_shift_id` — fitnes smenasi (qarz to'lovi fitnes kartasidan olinsa, aks holda NULL) |

Markaziy bazada (kompaniya bazasida emas): mobil hisoblar va buyurtmalar (`customer_accounts`, `customer_company_links`,
`customer_orders` …), Telegram mijoz boti — `customer_bots` (bot va sozlamalar), `customer_bot_links` (chat ↔ mijoz) —
`docs/TELEGRAM_SHOP.md`. Botda o'zi ro'yxatdan o'tgan mijoz oddiy `customers` qatori bo'ladi. Alohida mijoz ilovasi
(bitta kompaniyaning o'z mobil ilovasi) — `customer_apps` (kalit va sozlama, kompaniyaga bitta qator), `customer_app_users`
(ilova orqali kirgan hisoblar — jurnal) — `docs/CUSTOMER_APP.md`; ilovada ro'yxatdan o'tgan mijoz ham oddiy `customers` qatori.
Yangi mijozni do'konda tasdiqlash (bot va alohida ilova uchun umumiy, `apps/customer/signup_confirm.py`) —
`customer_signup_rules` (qoida: butun kompaniya `branch_id = 0` yoki filial) va `customer_signup_requests` (tasdiq
kutayotganlar: `WAITING` → kassa QR ni skanerlagach `CONFIRMED`); kutayotgan odamning kompaniya bazasida mijoz qatori YO'Q.

### Oshxona (KITCHEN) — 2026-10-29

Faqat oshxona rejimida ishlatiladi; magazinda bo'sh turadi. Buyurtma yopilganda **oddiy sotuv** yaratiladi
(`kitchen_orders.sale_id` → `sales`), buyurtma o'zi 1C'ga chiqmaydi. Batafsil: `docs/KITCHEN.md`.

| Jadval | Nima saqlaydi | Bog'lanish |
|---|---|---|
| `kitchen_halls` | Xona / zal (filial bo'yicha) | `company_id`, `branch_id` |
| `kitchen_tables` | Stol: xona, nomi/raqami, o'rindiq, xaritadagi joyi | `hall_id` |
| `kitchen_orders` | Stol buyurtmasi: `external_id` (kassa kodi), `status` OPEN/CLOSED/CANCELLED, mehmonlar, mijoz, ofitsiant, hisob, `sale_id` | `table_id`, `customer_id`, `waiter_id`, `sale_id` |
| `kitchen_order_items` | Taom qatorlari: nomi (surat), miqdor, narx, summa, `status` NEW/COOKING/READY/SERVED/CANCELLED, `course` | `order_id` (buyurtma o'chsa — birga), `product_id` |

**Kitchen v2 (restoran kontrakti, migratsiya `oo9f5a6b7c8d`, `docs/KITCHEN_V2.md`).** Mavjud to'rt jadval ixtiyoriy ustunlar bilan
kengaygan (`kitchen_halls.floor_id/version`, `kitchen_tables.place_type/version`, `kitchen_orders.workflow_version/seating_id/
financial_status/kitchen_status/occupancy_status/version/debt_amount/debt_due_date/paid_at`, `kitchen_order_items.ticket_id/
client_line_id/station_id/day_id/availability_mode/waiting_qty…returned_qty/version`; 2026-11-21: `kitchen_orders.service_mode`
STANDARD/SELF_SERVICE, `kitchen_order_items.composition_version/base_price/unit` (birlik snapshot'i; `availability_mode`
`COMPONENTS` — tarkibli qator, porsiya faqat tarkiblardan)); v1 buyurtmada standart qiymatlar turadi.

| Jadval | Nima saqlaydi |
|---|---|
| `kitchen_idempotency_keys` | `Idempotency-Key` yozuvi: scope hash (tenant+filial+aktor+method+path+kalit) → birinchi javob (SUCCEEDED/FAILED) |
| `kitchen_events` | Hodisalar outbox (`GET /kitchen/v2/events` kursori): tur, filial, bo'lim, buyurtma, ticket, maqsadli xodim |
| `kitchen_floors`, `kitchen_reservations`, `kitchen_seatings` | Qavat; bron (CONFIRMED/SEATED/CANCELLED, [start,end) kesishmaydi); joy bandligi (bitta OCCUPIED — qisman unikal indeks) |
| `kitchen_stations`, `kitchen_station_members`, `kitchen_product_settings` | Oshxona bo'limi, a'zo oshpazlar, taomning filialdagi sozlamasi (bo'lim, `qty_step`, FINITE/ON_DEMAND, `returnable_to_stock`) |
| `kitchen_days`, `kitchen_day_balances`, `kitchen_day_movements` | Oshxona kuni (filialda bitta OPEN; `carried_to_day_id`; `reopen_log` — qayta ochish izi, CR6), kun × taom balansi (`carried_in/carried_out`), o'zgarmas harakatlar (RECEIPT/ADJUSTMENT/RESERVE/RELEASE/CONSUME/RESTOCK/WASTE/WRITE_OFF/CARRY_OUT/CARRY_IN) — retail ombordan **ajralgan** |
| `kitchen_tickets`, `kitchen_order_returns` | Ticket (buyurtma × course × bo'lim; claim; PENDING/READY/COMPLETED); buyurtma qaytarishi (`kind` RETURN/REVERSAL; to'lovgacha hisob kamayishi yoki `sale_return_id`; xizmat haqi va komissiya ulushi) |
| `kitchen_branch_settings` | Restoran sozlamasi (filial): xizmat haqi, ofitsiant komissiyasi (standart o'chiq), carry-forward, `station_required`, `merge_open_tickets`, `self_service_enabled`, `self_service_service_charge` (2026-11-21, standart o'chiq); versiya. Buyurtmada snapshot (`kitchen_orders.pricing_policy_version/service_rate/commission_rate/discount_percent/service_amount/commission_amount`) |
| `kitchen_price_history` | V2 orqali filial narxi o'zgarishi: eski/yangi narx, kim, sabab, narx versiyasi |
| `kitchen_attendance_policies`, `_challenges`, `_sessions`, `_corrections` | GPS qoida (platform), bir martalik challenge, davomat sessiyasi (bitta OPEN), sababli tuzatish |
| `kitchen_print_pairing_codes`, `_agents`, `kitchen_printers`, `kitchen_print_routes`, `kitchen_print_jobs` | Print agent ulash kodi, agent (token hash), printer, yo'nalish (bo'lim → KITCHEN_TICKET; filial → PREBILL/SALE_RECEIPT), job (o'zgarmas hujjat + SHA-256, lease) |
| `kitchen_images` | Rasm upload sessiyasi / tayyor rasm (PENDING→READY/FAILED/DELETED), taomga biriktirish |
| `kitchen_compositions`, `_composition_groups`, `_composition_options` | Tarkibli taom konfiguratsiyasi (filial × taom, reviziya `version`, `base_mode`), guruhlar (majburiy, min/max), variantlar (tarkib mahsuloti, qadam, chegaralar, CATALOG/FIXED narx) — CR10 |
| `kitchen_order_item_components` | Buyurtma qatoridagi tarkib snapshot'i: variant, guruh, mahsulot, nom, birlik, porsiya miqdori, narx, summa, bo'lim, rejim (qatorda `composition_version`, `base_price`) — CR10 |

### Xizmat jadvallari

| Jadval | Nima saqlaydi |
|---|---|
| `sync_queue` | 1C ga yuborilmagan sotuv/qaytarish/to'lov navbati |
| `sync_logs` | Sinxronizatsiya jurnali (kim, qachon, nechta, xato) |
| `devices`, `working_sessions` | Qurilmalar va kassa sessiyalari |
| `apps`, `app_versions` | Ilova versiyalari |
| `kitchen_bot_delegations` (markaziy) | Hisobot boti uchun faqat o'qish kaliti (CR9): `token_id`, SHA-256, kompaniya, egasi, ruxsatlar, muddat, bekor qilish (sabab), oxirgi foydalanish |
| ~~`desktop_app_versions`~~ | 2026-09-14 dan desktop dasturlar relizlari (ustun `app`: kassa `pos`, MXManager `godex`, MX Food `food`) **faqat markaziy (MXMarket) bazada** — hamma kompaniya uchun bitta, SUPERADMIN bir marta e'lon qiladi; `sha256`, `size_bytes` — tarqatilayotgan ZIP (2026-11-21). Tenantdagi eski jadval startup'da markaziyga ko'chirilib, har yozuvi borligi tekshirilgach olib tashlanadi (migratsiya e3f9a7b8c0d1) |
| `notifications` | Bildirishnomalar |
| `label_requests` | Kassa (omborchi) «Yuborish» qilgan tovarlar ro'yxati — MXManager «Kelganlar» sahifasi uchun etiketka chop etish. Mustaqil jadval (FK yo'q), qoldiq/sotuv/harakatga ta'sir qilmaydi; qatorlar JSON surat |
| `fiscal_links` (markaziy) | Har kassa uchun bitta qator: E-POS bilan aloqa bor / yo'q, qachondan beri, nechta chek kutmoqda, oxirgi rad javobi — kassa har 5 daqiqada va o'zgarganda yangilaydi. SUPERADMIN «Hamma kassalar» sahifasi shundan |
| `till_logs` (markaziy) | Kassa xatolari jurnali — kassa `crash.log` yozuvlarini fonda yuboradi (`POST /devices/logs`, `apps/device/logs.py`): dastur xatosi, to'satdan yopilish, tashlab yuborilgan skan sababi; kim / qaysi kassa / versiya bilan. `key` bo'yicha idempotent, 30 kun saqlanadi, qurilmaga sutkasiga 3000 ta. SUPERADMIN «Kassa xatolari» sahifasi shundan |
| `ai_memories`, `ai_user_graph` | MX Agent foydalanuvchini o'rganadi (`docs/AI_CHAT.md`, `apps/ai_chat/learning.py`): shaxsiy eslatmalar (tur, matn, holat ACTIVE / PROPOSED / REJECTED, manba) va graf (egasi ↔ bo'lim / filial / tovar / ombor / mijoz / javob shakli / faol soat, so'nadigan og'irlik). Faqat egasiniki — biznes ma'lumotiga ta'sir qilmaydi; `ai_chat_messages.profile_note` (modelga borgan profil) va `.feedback` (👍 / 👎, qayta so'ralgan) shu ishga |

---

## 3. Kim kimga bog'langan (o'chirish tartibi uchun)

`CASCADE` — ota yozuv o'chsa, bola o'zi o'chadi. Qolganini **qo'lda** o'chirish kerak.

```
sales ──CASCADE──> sale_items, payments, sale_revisions, fiscal_receipts
      ──QO'LDA───> sale_returns, customer_transactions, marking_codes

sale_returns ──CASCADE──> sale_return_items, return_payments

customers ──CASCADE──> customer_balances, customer_transactions
products  ──CASCADE──> prices, product_barcodes, stocks, promotion_products
warehouses ─CASCADE──> stocks
           ─QO'LDA───> stock_movements, marking_codes
```

**Shuning uchun sotuvni o'chirishda tartib shunday:**
`return_payments` → `sale_return_items` → `sale_returns` → `customer_transactions` →
`marking_codes` (uzish) → `sale_revisions` → `payments` → `sale_items` → `sales`

---

## 4. Tekshirish uchun tayyor so'rovlar

### Umumiy manzara

```sql
SELECT c.id AS kompaniya, c.name, b.id AS filial, b.name AS filial_nomi,
       b.external_id AS filial_1c_kodi,
       (SELECT count(*) FROM prices  p WHERE p.branch_id = b.id AND p.deleted_at IS NULL) AS narxlar,
       (SELECT count(*) FROM warehouses w WHERE w.branch_id = b.id AND w.deleted_at IS NULL) AS omborlar,
       (SELECT count(*) FROM cashboxes k WHERE k.branch_id = b.id AND k.deleted_at IS NULL) AS kassalar,
       (SELECT count(*) FROM sales   s WHERE s.branch_id = b.id) AS sotuvlar
FROM companies c LEFT JOIN branches b ON b.company_id = c.id
ORDER BY c.id, b.id;
```

### Bitta filial nechta tovar ko'radi

```sql
-- 15 (filial) va 17 (kompaniya) o'rniga o'zingiznikini qo'ying
SELECT count(DISTINCT product_id) AS koradigan_tovarlar
FROM prices
WHERE deleted_at IS NULL
  AND (branch_id = 15
    OR (company_id = 17 AND branch_id IS NULL)
    OR (company_id IS NULL AND branch_id IS NULL));
```

### Muammo qidirish

```sql
-- 1) HAMMAGA ko'rinadigan narxlar — odatda xato, filial narxini bosib qo'yadi
SELECT pr.id, p.external_id AS tovar_1c, p.name, pr.price
FROM prices pr JOIN products p ON p.id = pr.product_id
WHERE pr.company_id IS NULL AND pr.branch_id IS NULL AND pr.deleted_at IS NULL;

-- 2) Bitta tovarda bir nechta ko'rinadigan narx (kassa qaysinisini olishi noaniq)
SELECT product_id, count(*), string_agg(price::text || ' (filial ' ||
       coalesce(branch_id::text,'yo''q') || ')', ' | ')
FROM prices WHERE deleted_at IS NULL GROUP BY product_id HAVING count(*) > 1;

-- 3) Filiali kompaniyaga to'g'ri kelmaydigan ombor/kassa
SELECT w.id, w.name, w.company_id AS ombor_kompaniyasi, b.company_id AS filial_kompaniyasi
FROM warehouses w JOIN branches b ON b.id = w.branch_id
WHERE w.company_id IS DISTINCT FROM b.company_id;

-- 4) Filialsiz foydalanuvchilar (ular butun kompaniya kesimini ko'radi)
SELECT id, username, user_type, company_id FROM users
WHERE branch_id IS NULL AND user_type <> 'SUPERADMIN' AND deleted_at IS NULL;

-- 5) Ombori yo'q filiallar (qoldiq yozib bo'lmaydi)
SELECT b.id, b.name FROM branches b
WHERE NOT EXISTS (SELECT 1 FROM warehouses w WHERE w.branch_id = b.id AND w.deleted_at IS NULL);

-- 6) 1C sinxronizatsiyasidagi xatolar
SELECT entity_type, company_id, status, count(*), max(created_at) AS oxirgi
FROM sync_logs WHERE created_at > now() - interval '1 day'
GROUP BY 1,2,3 ORDER BY 1;
```

---

## 5. Bitta filialni tozalash

> **Diqqat.** Bu yerdagi so'rovlar yozuvni butunlay o'chiradi. Avval `BEGIN;` bilan
> boshlang, natijani ko'ring, keyin `COMMIT;` qiling. Noto'g'ri ketsa — `ROLLBACK;`.

Quyida `15` — filial id si. Uni o'zingiznikiga almashtiring.

### 5.1. Avval nima o'chishini ko'ring

```sql
SELECT 'sotuvlar' t, count(*) FROM sales WHERE branch_id = 15
UNION ALL SELECT 'narxlar', count(*) FROM prices WHERE branch_id = 15
UNION ALL SELECT 'omborlar', count(*) FROM warehouses WHERE branch_id = 15
UNION ALL SELECT 'qoldiq qatorlari', count(*) FROM stocks
    WHERE warehouse_id IN (SELECT id FROM warehouses WHERE branch_id = 15)
UNION ALL SELECT 'kassalar', count(*) FROM cashboxes WHERE branch_id = 15;
```

### 5.2. Filialning sotuvlari va qoldig'ini tozalash

> Butun kompaniyani (sotuvlar / tovarlar / foydalanuvchilar / to'liq) tozalash — admin panel
> Kompaniyalar → «Tozalash…» (`apps/company/reset.py`, tavsif `docs/MULTI_TENANT.md`); u kompaniya
> bazasidagi jadvallarni bo'shatadi, oldin `pg_dump` nusxa oladi.

Filial, ombor va kassalar **saqlanadi** — faqat harakat ma'lumoti ketadi.

> Kodda (`apps/branch/reset.py`, 2026-11-10) qo'shimcha: «Sotuvlar» doirasi oshxona filialida yopilgan stol
> hisoblarini sotuvdan uzadi (`UPDATE kitchen_orders SET sale_id = NULL`, `kitchen_order_returns.sale_return_id`),
> sotuvga bog'liq kashbek harakatlarini o'chirib mijoz `bonus_balance` ni teskari qaytaradi; alohida «Oshxona
> buyurtmalari» (`kitchen`) doirasi stol hisoblari, ticketlar, bandliklar, chop navbati, buyurtma porsiya harakatlarini
> o'chiradi (zal/stol/bo'lim/kun/kirim qoladi). Kompaniya tozalashida (`apps/company/reset.py`) TRUNCATE ro'yxati
> modellardan FK bo'yicha avtomatik yopiladi (`fk_closure`), «to'liq» — `KEEP_TABLES` dan tashqari hamma jadval.
>
> Keshbek muddati (2026-11-10): `customer_bonus_lots` (har kirim — partiya: `amount`, `remaining`, `expired`,
> `expires_at`) va `customer_bonus_lot_uses` (sarf qaysi partiyadan yechgani). `customers.bonus_balance` = ochiq
> partiyalar qoldig'i; tozalash yoki qo'lda SQL balansni o'zgartirsa partiyalar keyingi amalda / fon vazifada o'zi
> tenglashadi (`apps/cashback/expiry.py` `settle`) — partiya jadvallarini qo'lda tuzatish shart emas.

```sql
BEGIN;

-- Shu filialning sotuvlari
-- 15 ni o'zingizning filial id ingizga almashtiring
CREATE TEMP TABLE _sales AS SELECT id FROM sales      WHERE branch_id = 15;
CREATE TEMP TABLE _wh    AS SELECT id FROM warehouses WHERE branch_id = 15;

-- 0) 1C navbati — faqat shu filial sotuv/qaytarishlariniki, id'lar hali turganda
DELETE FROM sync_queue WHERE (entity_type = 'SALE' AND entity_id IN (SELECT id FROM _sales))
   OR (entity_type = 'RETURN' AND entity_id IN (SELECT id FROM sale_returns WHERE sale_id IN (SELECT id FROM _sales)));

-- 1) Qaytarishlar
DELETE FROM return_payments  WHERE return_id IN (SELECT id FROM sale_returns WHERE sale_id IN (SELECT id FROM _sales));
DELETE FROM sale_return_items WHERE return_id IN (SELECT id FROM sale_returns WHERE sale_id IN (SELECT id FROM _sales));
DELETE FROM sale_returns      WHERE sale_id IN (SELECT id FROM _sales);

-- 2) Qarz harakatlari (sotuvdan kelib chiqqan)
DELETE FROM customer_transactions WHERE sale_id IN (SELECT id FROM _sales);

-- 3) Fiskal va markirovka
DELETE FROM fiscal_receipts WHERE sale_id IN (SELECT id FROM _sales);
UPDATE marking_codes SET sale_id = NULL, status = 'IN_STOCK', sold_at = NULL
 WHERE sale_id IN (SELECT id FROM _sales);

-- 4) Sotuvning o'zi
DELETE FROM payments   WHERE sale_id IN (SELECT id FROM _sales);
DELETE FROM sale_items WHERE sale_id IN (SELECT id FROM _sales);
DELETE FROM sales      WHERE id IN (SELECT id FROM _sales);

-- 5) Qoldiq va tarixi
DELETE FROM stock_movements WHERE warehouse_id IN (SELECT id FROM _wh);
DELETE FROM stocks          WHERE warehouse_id IN (SELECT id FROM _wh);

-- 6) Narxlar
DELETE FROM prices WHERE branch_id = 15;

DROP TABLE _sales; DROP TABLE _wh;

COMMIT;
```

### 5.3. Faqat narxlarni tozalash (tovarlarni filialdan uzish)

```sql
DELETE FROM prices WHERE branch_id = 15;
```

Yoki o'chirmasdan, arxivlash:

```sql
UPDATE prices SET deleted_at = now() WHERE branch_id = 15 AND deleted_at IS NULL;
```

### 5.4. Faqat qoldiqni nolga tushirish

```sql
UPDATE stocks SET quantity = 0, updated_at = now()
WHERE warehouse_id IN (SELECT id FROM warehouses WHERE branch_id = 15);
```

### 5.5. Filialni butunlay yopish (arxivlash)

Yozuvlar o'chmaydi, faqat ko'rinmay qoladi:

```sql
BEGIN;
UPDATE cashboxes  SET deleted_at = now() WHERE branch_id = 15;
UPDATE warehouses SET deleted_at = now() WHERE branch_id = 15;
UPDATE prices     SET deleted_at = now() WHERE branch_id = 15;
UPDATE branches   SET deleted_at = now() WHERE id = 15;
COMMIT;
```

> Filialdagi foydalanuvchilarni ham qarang: `UPDATE users SET user_status='INACTIVE' WHERE branch_id = 15;`

---

## 6. Butun bazani "noldan boshlash"

Tovarlar, mijozlar, filiallar, omborlar, kassalar, foydalanuvchilar **saqlanadi** —
faqat narx, qoldiq va savdo ketadi.

```sql
BEGIN;

-- 1) Savdo
DELETE FROM return_payments;
DELETE FROM sale_return_items;
DELETE FROM sale_returns;
DELETE FROM customer_transactions;
DELETE FROM fiscal_receipts;
UPDATE marking_codes SET sale_id = NULL, status = 'IN_STOCK', sold_at = NULL WHERE sale_id IS NOT NULL;
DELETE FROM payments;
DELETE FROM sale_items;
DELETE FROM sales;

-- 2) Mijoz balanslari nolga
UPDATE customers SET balance = 0 WHERE balance <> 0;
DELETE FROM customer_balances;

-- 3) Qoldiq
DELETE FROM stock_movements;
DELETE FROM stocks;

-- 4) Narxlar
DELETE FROM prices;

-- 5) 1C navbati
DELETE FROM sync_queue WHERE entity_type IN ('SALE','RETURN','PAYMENT');

COMMIT;
```

Natijani tekshirish:

```sql
SELECT 'prices' t, count(*) FROM prices
UNION ALL SELECT 'stocks', count(*) FROM stocks
UNION ALL SELECT 'sales', count(*) FROM sales
UNION ALL SELECT 'saqlangan tovarlar', count(*) FROM products
UNION ALL SELECT 'saqlangan mijozlar', count(*) FROM customers;
```

### Tozalagandan keyin

1. **Kassalarda tovar ko'rinmaydi** — bu normal. 1C dan `PRICE` kelishi bilan paydo bo'ladi.
2. Har kassada bir marta **"yangilash"** tugmasi bosilsin — lokal bazadagi eski
   narx va qoldiq shunda tozalanadi.
3. 1C dan avval `PRODUCT`, keyin `PRICE`, keyin `STOCK` yuborilsin.

---

## 7. Nimaga tegmaslik kerak

| Jadval | Nega |
|---|---|
| `alembic_version` | Migratsiya holati. O'chirilsa, keyingi deploy bazani buzadi |
| `fitness_*` (15 jadval) | Fitnes zal (`docs/FITNESS.md`): `fitness_tariffs` (tarif), `fitness_subscriptions` (abonement → `customers` + `sales`), `fitness_visits` (check-in), `fitness_freezes`, `fitness_shifts` (kassa smenasi), `fitness_approvals` (chegirma/void/refund), `fitness_members` (karta UID, trener, blok), `fitness_trainers`, `fitness_schedules`/`fitness_sessions`/`fitness_attendance`, `fitness_salaries`, `fitness_expenses`, `fitness_settings`, `fitness_tariff_requests`; yuz terminali — `fitness_terminals`, `fitness_terminal_people` (a'zo YOKI xodim: `customer_id` / `user_id`), `fitness_terminal_events`, `fitness_access_marks`, `fitness_staff_faces` (xodim rasmi, rozilik, terminalga biriktirilgan); `fitness_guest_visits` (bir martalik mijoz → `sales`, `fitness_shifts`, terminal surati). Magazin/oshxonada bo'sh turadi |
| `products`, `product_barcodes` | Milliy katalog — 74 000 tovar. Qayta yuklash uzoq davom etadi |
| `companies`, `branches` | Butun tuzilma shularga bog'langan |
| `users`, `access_tokens` | Kirish yo'qoladi |
| `sync_logs` | Diagnostika tarixi. Shishib ketsa, eskisini kesish mumkin: `DELETE FROM sync_logs WHERE created_at < now() - interval '30 days';` |

---

## 8. Tez-tez uchraydigan holatlar

**"Kassada tovar ko'rinmayapti"**
Narx kiritilganmi? `SELECT count(*) FROM prices WHERE branch_id = <filial> AND deleted_at IS NULL;`
0 bo'lsa — 1C dan `PRICE` yuborilmagan.

**"Qo'shni filialning tovarlari ko'rinyapti"**
Narx `branch_id` siz kiritilgan (kompaniya darajasida) yoki umuman `company_id` siz.
4-bo'limdagi 1- va 2-so'rov bilan tekshiring.

**"Narx noto'g'ri ko'rsatilyapti"**
Bitta tovarda bir nechta ko'rinadigan narx bor. 4-bo'limdagi 2-so'rov. Ortiqchasini arxivlang.

**"Qoldiq kelmayapti"**
1C yuborayotgan ombor kodi bazada bormi?
`SELECT external_id, name, branch_id FROM warehouses WHERE deleted_at IS NULL;`
Kod topilmasa, 1C ning har bir qatori rad etiladi — `sync_logs` da `STOCK ... errors=N` bo'lib ko'rinadi.

**"Sotuv 1C ga ketmayapti"**
`SELECT status, count(*) FROM sync_queue GROUP BY 1;` — `FAILED` bo'lsa, `error` ustunini o'qing.
Qayta yuborish: `UPDATE sync_queue SET status='PENDING', error=NULL WHERE status='FAILED';`
