# Savatdan o'chirilganlar

Kassa dasturida savatga kiritilib, **sotilmasdan chiqib ketgan** har bir tovar yoziladi: aynan qaysi tovar,
qancha (dona yoki kg), qancha pulga, kim, qaysi sotuv nuqtasida, qachon va — savat sotilgan bo'lsa — qaysi
chekdan. Hech narsa o'chirilmaydi (`cart_removals` jadvali).

## Qachon yoziladi (kassa dasturi)

| `kind` | Nima bo'ldi |
|---|---|
| `REMOVE` | qator o'chirildi (kartadagi o'chirish, «−» bilan 1 dan pastga, keypad «o'chirish») |
| `DECREASE` | soni yoki og'irligi kamaytirildi — yoziladi faqat farqi |
| `CLEAR` | butun savat tozalandi (supurgi tugmasi) |
| `TAB_CLOSE` | tovarli mijoz tabi yopildi |
| `RESET` | sozlamalardagi «ma'lumotlarni tiklash» yoki hisobdan chiqish paytida savatda qolganlar |

Omborchi (Кладовщик) savati yozilmaydi — u sotuv emas. Kassada o'chirish «Qaytarish» bilan bekor qilinsa,
yozuv `undone: true` bo'ladi (ro'yxatlarda ko'rinmaydi, kerak bo'lsa «Bekor qilinganlar ham»).

Har savatning raqami bor (`cart_id`). Savat sotilsa, uning yozuvlari chekka bog'lanadi (`sale_external_id` —
chekning POS raqami) va tab yangi savat raqami bilan davom etadi. Savatni tozalash (supurgi tugmasi) savatni
yangilamaydi: tozalangan tovarlar ham shu savatda qoladi — kassada savat ustidagi «Savatdan o'chirildi» qatorida
ko'rinib turadi va savat sotilganda o'sha chekka bog'lanadi. Tab yopilsa — chek yo'q. Yozuvlar avval kassaning
ichki bazasiga tushadi (internet bo'lmasa ham yo'qolmaydi) va sotuvlar navbati bilan birga serverga boradi.

## API

- `POST /api/v1/cart-removals/` — kassa yuboradi: `{"device_uuid": "...", "items": [...]}` (1000 tagacha).
  `external_id` bo'yicha idempotent: yangi — yoziladi; bor — faqat `sale_external_id` (savat sotilgach) va
  `undone` yangilanadi. Noma'lum `kind` — `rejected` ro'yxatida. Filial — sotuv nuqtasiniki, bo'lmasa kassirniki.
  Sotuv qila oladigan rollar yozadi; omborchi — 403.
- `GET /api/v1/cart-removals/` — ro'yxat (yangi → eski): `sale_id` yoki `sale_external_id` (shu chek savatidan
  o'chirilganlar), `cashier_id`, `station_id`, `branch_id`, `product_id`, `kind`, `date_from` / `date_to`
  (kassa vaqti), `q` (tovar, shtrix-kod, chek raqami), `include_undone`. Har qatorda `station_name`,
  `cashier_name`, `sale_id`. Rahbarlar (menejer, admin, CEO, superadmin) — kompaniya bo'yicha; asosiy kassir —
  faqat o'z filiali; oddiy kassir — 403.

## Qayerda ko'rinadi

- **Admin panel → Savdo → «Savatdan o'chirilganlar»** (`/retail-admin/cart-removals`): kirishda — bugun;
  davr tugmalari, filial, kassir, sotuv nuqtasi, turi, «savat sotilgan / sotilmagan», qidiruv; yig'indilar
  (qatorlar, summa, sotilgan cheklardan, kassirlar), kassirlar bo'yicha va ko'p o'chirilgan tovarlar; har yozuv
  chekka havola bilan; Excel (yozuvlar, kassirlar bo'yicha, tovarlar bo'yicha). Bo'lim: menejer, CEO, admin,
  supervayzer, moliyachi (foydalanuvchi cheklovlari bilan yopsa bo'ladi).
- **Admin panel → chek sahifasi** — «Savatdan o'chirilganlar» bo'limi.
- **Kassa dasturi → Sotuvlar → chekni ochish** — asosiy kassir va menejer uchun «Savatdan o'chirilganlar».
