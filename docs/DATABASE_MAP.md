# Ma'lumotlar ombori xaritasi

PostgreSQL bazasi qanday qurilgan, qaysi jadval nima uchun kerak va bir filialni
(yoki butun bazani) qanday tozalash mumkin.

> Bu hujjat **amaliy** — har bo'limda tayyor SQL bor. Ularni `psql` da ishlatish mumkin:
> ```bash
> PGPASSWORD=parol psql -h 95.182.117.242 -U postgres -d MxSale
> ```

---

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
| `products` | Tovarlar | Milliy katalog. `company_id` odatda bo'sh |
| `product_categories` | Kategoriyalar | `parent_id` orqali daraxt |
| `product_brands` | Brendlar | |
| `product_barcodes` | Shtrix-kodlar | Bitta tovarda bir nechta bo'lishi mumkin |
| `prices` | **Narxlar** | `product_id` + `branch_id`/`company_id`. Tovar ko'rinishini shu hal qiladi |
| `promotions`, `promotion_products` | Aksiyalar | `branch_id` bo'sh bo'lsa — butun kompaniyaga |

### Qoldiq

| Jadval | Nima saqlaydi | Eslatma |
|---|---|---|
| `stocks` | Joriy qoldiq | `product_id` + `warehouse_id` = bitta qator |
| `stock_movements` | Qoldiq tarixi | Har o'zgarish: `INCOME`, `SALE`, `ADJUSTMENT`, `RETURN` |
| `marking_codes` | Markirovka kodlari | Sotilganda `sale_id` biriktiriladi |

### Savdo

| Jadval | Nima saqlaydi | Bog'lanish |
|---|---|---|
| `sales` | Sotuv sarlavhasi | `branch_id`, `warehouse_id`, `cashbox_id`, `cashier_id`, `customer_id` |
| `sale_items` | Sotuv qatorlari | `sale_id` (sotuv o'chsa — birga o'chadi) |
| `payments` | To'lov usullari | `sale_id`, `cashbox_id`, `payment_type` (`CASH`/`CARD`/`DEBT`...) |
| `sale_revisions` | Sotuv tahriri tarixi: oldingi/keyingi holat (JSON), kim, qachon, nega | `sale_id` (sotuv o'chsa — birga o'chadi) |
| `sale_returns` | Qaytarishlar | `sale_id` |
| `sale_return_items` | Qaytarish qatorlari | `return_id` |
| `return_payments` | Qaytarishdagi pul | `return_id`, `cashbox_id` |
| `fiscal_receipts` | Fiskal cheklar | `sale_id` |

### Mijozlar

| Jadval | Nima saqlaydi |
|---|---|
| `customers` | Mijozlar, `balance` (UZS qarzi), `external_id` (1C kodi) |
| `customer_balances` | Valyuta bo'yicha balans |
| `customer_transactions` | Qarz harakati: `SALE` (qarzga oldi), `PAYMENT` (to'ladi) |

### Xizmat jadvallari

| Jadval | Nima saqlaydi |
|---|---|
| `sync_queue` | 1C ga yuborilmagan sotuv/qaytarish/to'lov navbati |
| `sync_logs` | Sinxronizatsiya jurnali (kim, qachon, nechta, xato) |
| `devices`, `working_sessions` | Qurilmalar va kassa sessiyalari |
| `apps`, `app_versions`, `desktop_app_versions` | Ilova versiyalari |
| `notifications` | Bildirishnomalar |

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

Filial, ombor va kassalar **saqlanadi** — faqat harakat ma'lumoti ketadi.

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
