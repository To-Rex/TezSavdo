# Oshxona (KITCHEN): xonalar, stollar, stol buyurtmalari

**Nima:** oshxona (kafe, restoran, choyxona) rejimi uchun **xonalar (zallar) → stollar → stol buyurtmasi**.
Buyurtma stolga ochiladi, taomlar qo'shiladi (bir necha «yuborish» — `course`), oshxona ekrani taom holatini
yuritadi (NEW → COOKING → READY → SERVED), hisob yopilganda **oddiy SOTUV** yaratiladi — `POST /sales/` bilan
bir xil qoidalar (qoldiq yechiladi, mijozning to'lanmagan qismi qarz, fiskal kutiladi, 1C navbatiga tushadi).
Buyurtmaning o'zi 1C'ga **chiqmaydi** (sotuv nuqtasi kabi ichki). Magazin (RETAIL) kompaniyalarida hech narsa
o'zgarmaydi — jadvallar bo'sh turadi, bo'lim navigatsiyada ko'rinmaydi.

Kompaniya turi: `companies.business_type = KITCHEN` (admin panel → Kompaniyalar); kassa dasturi va mijoz ilovasi
`business_type` ga qarab rejimini tanlaydi. Migratsiya: `ll6c2d3e4f5a` (idempotent, runtime kafolati bilan).

> **Kitchen v2.** Restoran uchun to'liq kontrakt (`/api/v1/kitchen/v2`: qavat/hudud/joy, bron, oshxona bo'limlari, kunlik
> porsiya, ticketlar, uch holatli buyurtma, settle, qaytarish, GPS davomat, print agent, rasmlar) — `docs/KITCHEN_V2.md`.
> Bu hujjatdagi v1 API (`/api/v1/kitchen`) o'zgarmagan; v2 buyurtmasi (`workflow_version=2`) v1 yo'llari bilan
> o'zgartirilmaydi (409 WORKFLOW_VERSION_MISMATCH), ikkala yo'l stol bandligini bir-biridan ko'radi.

## Jadvallar

| Jadval | Nima | Bog'lanish |
|---|---|---|
| `kitchen_halls` | Xona / zal: nomi, filial (`branch_id`, null — umumiy), faol, o'rin, izoh | `company_id`, `branch_id` |
| `kitchen_tables` | Stol: xona, nomi/raqami (xona ichida takrorlanmaydi), o'rindiq, faol, o'rin, `pos_x/pos_y` (xarita) | `hall_id` |
| `kitchen_orders` | Buyurtma: `external_id` (kassa kodi, unikal), stol (null — stolsiz/olib ketish), `status` OPEN/CLOSED/CANCELLED, mehmonlar, mijoz, ofitsiant, `total_amount`, `discount_amount`, ochilgan/yopilgan, `sale_id` | `table_id`, `customer_id`, `waiter_id`, `sale_id` |
| `kitchen_order_items` | Taom qatori: tovar, nomi (surat), miqdor, narx, chegirma, summa, `status` NEW/COOKING/READY/SERVED/CANCELLED, izoh, `course`, tayyor/berilgan vaqti | `order_id` (buyurtma o'chsa birga), `product_id` |

Yozuvlar o'chirilmaydi: xona/stol — `deleted_at`; buyurtma — CANCELLED; taom qatori — CANCELLED (hisobga kirmaydi).
Bir stolda bir vaqtda **bitta** OPEN buyurtma.

## API — `/api/v1/kitchen` (teg «Oshxona»)

Huquqlar: **xona/stol** — SUPERADMIN, ADMIN, MANAGER, CEO; **buyurtma** (ochish, taom, ko'chirish, yopish) — shu rollar +
CASHIER, SALESMAN, SUPERVISOR; **taom holati** (`PATCH …/items/{id}` faqat `status`) — istalgan hisob (oshxona ekrani);
**ko'rish** — hamma. Filialga biriktirilgan xodim o'z filiali (va umumiy) xonalari/buyurtmalarini ko'radi.

| Yo'l | Nima |
|---|---|
| `GET /halls` · `POST /halls` · `PUT /halls/{id}` · `DELETE /halls/{id}` | Xonalar; `branch_id`, `is_active` filtri; javobda `tables_count`, `busy_tables`. O'chirishda ochiq buyurtma bo'lsa 400 `KITCHEN_HALL_BUSY` |
| `GET /tables` · `POST /tables` · `PUT /tables/{id}` · `DELETE /tables/{id}` | Stollar; `hall_id`, `branch_id`, `is_active`, `status=FREE|BUSY`; javobda `status` va `open_order` (qisqacha). Band stolni o'chirish → 400 `KITCHEN_TABLE_BUSY` |
| `GET /map?branch_id=&include_inactive=` | **Stol xaritasi** — kassa bosh ekrani: xonalar → stollar (FREE/BUSY, hisob, berilmagan taomlar), stolsiz ochiq buyurtmalar (`takeaway`), `tables_total/busy_tables/free_tables/open_orders/open_total` |
| `GET /queue?branch_id=&hall_id=&status=NEW,COOKING,READY&limit=` | **Oshxona ekrani**: ochiq buyurtmalardagi taomlar (eski birinchi), stol/xona, `waiting_seconds` |
| `GET /orders?status=&table_id=&branch_id=&customer_id=&date_from=&date_to=&skip=&limit=` | Buyurtmalar (yangisi birinchi) |
| `POST /orders` | **Ochish** — `external_id` bo'yicha idempotent; `table_id` (null — stolsiz), `guests`, `customer_id`, `note`, `items[]`. Band stol → 409 `KITCHEN_TABLE_BUSY` |
| `GET /orders/{id}` · `GET /orders/by-external-id/{ext}` | Bitta buyurtma (taomlar holati bilan) |
| `PATCH /orders/{id}` | `guests`, `customer_id` / `clear_customer`, `note`, `discount_amount` (OPEN) |
| `POST /orders/{id}/items` | Taom qo'shish — yangi `course`; qatorlar NEW |
| `PATCH /orders/{id}/items/{item_id}` | `quantity`/`price`/`discount`/`note` (buyurtma rollari) yoki `status` (oshxona). `status: CANCELLED` — olib tashlash |
| `DELETE /orders/{id}/items/{item_id}` | Taomni olib tashlash (qator CANCELLED). NEW — buyurtma rollari; tayyorlanayotgan/berilgan — asosiy kassir yoki menejer (403) |
| `POST /orders/{id}/move` | Boshqa bo'sh stolga ko'chirish (409 band bo'lsa) |
| `POST /orders/{id}/close` | **Yopish** → sotuv. `payments[]` yig'indisi = hisob (400 `KITCHEN_PAYMENTS_MISMATCH`); bo'sh va mijoz bor — butun summa DEBT; bo'sh va mijozsiz — 400 `KITCHEN_PAYMENTS_REQUIRED`; taomsiz — 400 `KITCHEN_ORDER_EMPTY`. Javob: `order`, `sale_id`, `sale_external_id`, `created` (false — takroriy) |
| `POST /orders/{id}/cancel` | Sotuvsiz bekor (stol bo'shaydi). Taomli buyurtmani — asosiy kassir / menejer / admin / CEO |

`external_id` kassa bergan kod (masalan `KO-<vaqt>-<kassa>`); bermasa server `KO-…` beradi. Yopishda sotuvning
`external_id` si `sale_external_id` (kassa chek raqami), bermasa `KS-<buyurtma external_id>`. Sotuv `cashier_id` —
yopgan xodim; `branch_id` — stol xonasining filiali; `warehouse_id` berilmasa sotuv qoidasi (yagona ombor).

### Kassa oqimi

1. Login → `GET /kitchen/map` (filial tokendan). Jonli kanal (`/realtime/ws`) `kitchen_order` / `kitchen_layout`
   hodisasida xaritani qayta so'raydi.
2. Bo'sh stol → `POST /kitchen/orders {external_id, table_id, guests, items[]}` → 201, buyurtma OPEN, stol BUSY.
3. Taom qo'shish → `POST /kitchen/orders/{id}/items {items[]}`; oshxona ekrani `GET /kitchen/queue` → `PATCH …/items/{id} {status: COOKING|READY}`;
   ofitsiant bergach `SERVED`.
4. Hisob → `POST /kitchen/orders/{id}/close {sale_external_id, cashbox_id, station_id, payments[]}` → sotuv yaratildi
   (`sale_id`), kassa chekni odatdagidek chop etadi / fiskallashtiradi (`POST /fiscal/receipts/...` sotuv bo'yicha), stol FREE.
5. Mijoz ketib qolsa → `POST /kitchen/orders/{id}/cancel {reason}`.

Offline: buyurtmalar serverda yuritiladi (bir stolga bir necha kassa/planshet ulanishi uchun); ulanish bo'lmasa kassa
oddiy sotuv rejimida ishlayveradi (`/sync/pos` navbati) — stol buyurtmasi faqat onlayn.

### JSON — ochish

```json
POST /api/v1/kitchen/orders
{"external_id": "KO-1788933224242-4", "table_id": 7, "guests": 2,
 "items": [{"product_id": 1, "quantity": 2, "price": 45000, "note": "achchiqsiz"}]}

201 → {"id": 41, "external_id": "KO-1788933224242-4", "status": "OPEN", "branch_id": 14,
       "table_id": 7, "table_name": "5", "hall_id": 1, "hall_name": "Asosiy zal", "guests": 2,
       "waiter_name": "Ali", "items_total": 90000, "discount_amount": 0, "total_amount": 90000,
       "opened_at": "2026-10-29T12:30:00", "sale_id": null,
       "items": [{"id": 101, "product_id": 1, "product_name": "Lag'mon", "quantity": 2, "price": 45000,
                  "discount": 0, "amount": 90000, "status": "NEW", "note": "achchiqsiz", "course": 1, ...}]}
```

### JSON — yopish

```json
POST /api/v1/kitchen/orders/41/close
{"sale_external_id": "S-1788933224242-4", "cashbox_id": 1, "station_id": 1,
 "payments": [{"payment_type": "CASH", "amount": 90000, "cashbox_id": 1}]}

200 → {"sale_id": 5120, "sale_external_id": "S-1788933224242-4", "created": true, "total_amount": 90000,
       "order": {"id": 41, "status": "CLOSED", "sale_id": 5120, "closed_at": "…", "closed_by_name": "Ali", ...}}
```

Qarzga: `"payments": [{"payment_type": "DEBT", "amount": 90000}]` (buyurtmada `customer_id` bo'lsin) yoki `payments`
bo'sh — butun summa qarz. Aralash: CASH + CARD + DEBT, yig'indi = `total_amount`.

### Xato kodlari (`error.code`)

`KITCHEN_TABLE_BUSY` (409 ochishda / 400 o'chirishda), `KITCHEN_HALL_BUSY`, `KITCHEN_ORDER_NOT_OPEN`,
`KITCHEN_ORDER_EMPTY`, `KITCHEN_PAYMENTS_REQUIRED`, `KITCHEN_PAYMENTS_MISMATCH`, `DUPLICATE`; sotuv yaratishdagi
xatolar sotuvniki (`PRODUCT_NOT_FOUND`, `CASHBOX_BRANCH_MISMATCH`, `STATION_INVALID`, «DEBT payment requires customer_id» …).

## Jonli kanal

`{"type": "kitchen_order", "action": "opened|updated|items_added|item_updated|item_removed|moved|closed|cancelled",
"order_id", "external_id", "table_id", "branch_id", "status", ...}` — buyurtma o'zgarganda (yopilganda `sale_id`,
`sale_external_id`; ko'chirishda `from_table_id`; qator o'zgarishida `item_id`, `item_status`).
`{"type": "kitchen_layout", "action": "hall_created|hall_updated|hall_deleted|table_created|table_updated|table_deleted", ...}`
— xona/stol tuzilmasi o'zgarganda. Kassa va oshxona ekrani shu hodisada `map` / `queue` ni qayta so'raydi.

## Admin panel

Bo'lim **«Xonalar va stollar»** (`/retail-admin/kitchen`, «Infratuzilma» guruhida) — navigatsiyada **faqat oshxona
kompaniyasida** ko'rinadi (manzil orqali rol ruxsati bo'lsa har kompaniyada ochiladi):

- xonalar kartalari, ichida stollar (bo'sh / **band** — sariq, hisob summasi, ofitsiant, vaqt); xona va stol qo'shish,
  tahrirlash, yoqish/o'chirish, olib tashlash; «+ Stol» da nom raqam va «Nechta» > 1 bo'lsa ketma-ket stollar (1, 2, 3 …);
- `/retail-admin/kitchen/orders` — buyurtmalar (ochiq / yopilgan / bekor; filial, davr), `/kitchen/orders/{id}` — buyurtma
  sahifasi (taomlar holati, yopilgan bo'lsa sotuvga havola, ochiqni sotuvsiz bekor qilish).

Huquq: ADMIN, SUPERADMIN, **MANAGER** — yozadi; CEO, SUPERVISOR, FINANCIST, CASHIER — ko'radi (docs/RETAIL_ADMIN_ROLES.md).

## Kod

`apps/kitchen/` (`models.py`, `schemas.py`, `services.py` — scoping, stol bandligi, `open_order`/`add_items`/`close_order`
(→ `create_sale_idempotent`)/`cancel_order`, `build_map`, `queue`; `routes.py`), admin: `apps/retail_admin/kitchen_pages.py`,
shablonlar `templates/retail_admin/kitchen*.html`; testlar `tests/test_kitchen.py` (real PostgreSQL).
