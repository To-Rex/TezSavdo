# Etiketka so'rovlari — kassa → MXManager «Kelganlar»

Omborchi kassa dasturida (omborchi roli) tovarlarni skanerlab yig'adi va **«Yuborish»** bosadi.
Ro'yxat backendga saqlanadi va MXManager'ning **«Kelganlar»** sahifasida paydo bo'ladi —
u yerda shablon tanlanib Godex printeridan etiketka chop etiladi.

Bu **faqat chop etish uchun ro'yxat**: qoldiq, harakatlar, sotuv, narxlarga ta'sir qilmaydi.
Jadval `label_requests` mustaqil (FK yo'q), qatorlar tovarning yuborilgan paytdagi surati (nomi,
kodlari, soni). Kompaniya (tenant) bazasida yashaydi.

## API (`/api/v1/label-requests`)

Ruxsat: SUPERADMIN, ADMIN, MANAGER, WAREHOUSE, CASHIER, SALESMAN.

| Metod | Yo'l | Kim | Nima |
|---|---|---|---|
| POST | `/label-requests/` | kassa | Ro'yxatni yuborish. `document_id` takrorlansa mavjud yozuv 200 bilan qaytadi |
| GET | `/label-requests/?status=NEW` | MXManager | Chop etilmaganlar (id o'sib boruvchi). `status=PRINTED|ALL`, `branch_id` (default — hisob filiali, `0` — hammasi), `since`, `after_id`, `limit` |
| GET | `/label-requests/{id}` | | Bitta so'rov |
| POST | `/label-requests/{id}/printed` | MXManager | Chop etildi (idempotent) |
| POST | `/label-requests/{id}/reopen` | MXManager | Qayta «Kelganlar»ga |

```json
POST /api/v1/label-requests/
{"document_id": "LBL-A1B2C3D4-20260914120000", "note": "Ertalabki partiya", "warehouse_id": 4,
 "items": [{"product_id": 1, "product_external_id": "76315", "barcode": "4780012345678",
            "name": "Kolbasa Doktorskaya", "quantity": 3, "unit": "dona"},
           {"product_id": 7, "name": "Go'sht", "quantity": 0.5, "weight_grams": 500, "unit": "kg"}]}
```

Javob: so'rov (`id`, `status`, `branch_id`, `items`, `created_at` ...). Ro'yxat javobida qo'shimcha
`server_time` (keyingi `since` uchun), `last_id`, `has_more`, `new_count`.

MXManager tovarni o'z katalogidan `product_id` → `barcode` → `product_external_id` bo'yicha
topadi (narx va boshqa o'zgaruvchilar uchun); topilmasa yuborilgan nomi bilan chop etadi.
Nusxa soni: dona uchun `quantity`, tarozili (`weight_grams` > 0) uchun 1.

## Shtrixsiz tovarlar — 1C → MXManager (bazasiz navbat)

1C `POST /api/v1/sync/from-1c` ga `entity_type: "NO_BARCODE"` bilan tovar kodlarini yuboradi
([1C_RETAIL_API.md](1C_RETAIL_API.md) 2.14). Bu ro'yxat **jadvalga yozilmaydi**: kompaniya bo'yicha
Redis'da (`nobarcode:<tenant>`, bo'lmasa jarayon xotirasida) turadi. MXManager **«Shtrixsiz tovarlar»**
sahifasi uni oladi va chop etilgach o'chiradi.

| Metod | Yo'l | Kim | Nima |
|---|---|---|---|
| GET | `/sync/no-barcode` | MXManager | Navbat + har kodga `products` jadvalidagi karta (`product`). `branch_id` (default — hisob filiali, `0` — hammasi), `take=true` — olish bilan o'chirish |
| POST | `/sync/no-barcode/ack` | MXManager | `{"ids": [...]}` — olinganlar backenddan o'chadi (takror ack zararsiz) |

Ruxsat: label-requests bilan bir xil. Olinmagan navbat 30 kundan keyin (`NO_BARCODE_TTL_S`) yo'qoladi.

