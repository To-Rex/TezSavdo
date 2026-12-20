# Menejer hisobotlari — `/api/v1/analytics`

Kassa dasturida **menejer** roli sotmaydi: u hisobotlarni ko'radi va xodimlarni boshqaradi. Barcha
endpointlar faqat o'qiydi (kompaniya bazasi, ixtiyoriy filial kesimi). Ruxsat: MANAGER, ADMIN, CEO,
SUPERADMIN. Sotuv hisobga kiradi: `COMPLETED`, `PARTIAL_RETURN` (bekor qilingan / to'liq qaytarilgan
kirmaydi); vaqt — `sold_at` (yo'q bo'lsa `created_at`).

Umumiy parametrlar: `from`, `to` (ISO; default oxirgi 30 kun), `branch_id` (berilmasa hisob filiali;
`0` — butun kompaniya).

| Yo'l | Nima |
|---|---|
| `GET /overview` | Tushum, cheklar, birliklar, o'rtacha chek; oldingi shunday davr bilan % farq; top-5; kam qolgan / tugagan soni; tavsiyalar soni |
| `GET /products?mode=top\|bottom\|dead&q=&limit=&offset=` | Tovarlar kesimi: sotilgan miqdor, tushum, cheklar, ulush %, oxirgi sotuv, qoldiq. `bottom` — eng kam sotilganlar, `dead` — qoldig'i bor, umuman sotilmaganlar |
| `GET /seasonality?group=month\|weekday\|hour\|day\|year&product_id=` | Mavsumiylik: butun do'kon yoki bitta tovar; har guruh uchun miqdor, tushum, cheklar, ulush; `best` / `worst` |
| `GET /stock?mode=low\|out\|idle\|all&days=30&threshold_days=7` | Qoldiq holati: qoldiq, kunlik o'rtacha sotuv, necha kunga yetadi; holat `out` / `low` / `ok` / `idle` |
| `GET /recommendations?horizon_days=7&history_days=56&safety_pct=15` | Olib kelish tavsiyalari: keyingi N kun uchun kutilayotgan sotuv **hafta kunlari profili** bo'yicha (masalan juma kuni gugurt ko'p) qoldiqdan ko'p bo'lsa — qancha olib kelish; `urgency` today/soon/plan, `peak_weekday`, `weekday_avg[7]` |

Xodimlar: `GET /api/v1/user-manager`, `PATCH /api/v1/user-manager/{id}` (`user_status`: ACTIVE / BLOCKED).
MANAGER faqat o'zidan quyi rollarni boshqaradi (admin, CEO, boshqa menejerlarni emas, ularga rol ham bera
olmaydi); ADMIN / SUPERADMIN / CEO avvalgidek.


## Kassa tez tanlovi — `GET /api/v1/analytics/top-products`

Kassir va sotuvchi ham so'ray oladi (o'z filiali bo'yicha, `branch_id` e'tiborga olinmaydi); menejer/admin
`branch_id` bera oladi (`0` — butun kompaniya). Parametrlar: `days` (1–365, sukut 30), `limit` (1–50, sukut 10).
Reyting: davrda nechta chekda uchragani (`sales`), teng bo'lsa miqdor (`qty`). Javobda pul yo'q.
Kassa dasturi sotuv panelidagi «Ko'p sotilganlar» dialogida shu ro'yxatni ko'rsatadi va bosilganda tovarni batchga qo'shadi.

## Omborchi hisobi (MXManager) — 2026-10-05

`WAREHOUSE` turidagi foydalanuvchi ham barcha `/analytics/*` so'rovlarini bera oladi — MXManager'ning «Hisobotlar»
sahifasi shu hisob bilan ishlaydi. Cheklov: faqat o'z filiali; `branch_id` (shu jumladan `0` — butun kompaniya)
e'tiborga olinmaydi. Mavsumiylikka `group=year` qo'shildi (davrdagi har bir yil, `key` = `YYYY`).
