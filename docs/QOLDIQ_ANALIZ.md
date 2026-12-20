# Qoldiq analizi (admin panel)

`/retail-admin/analysis` — `docs/qoldiqshablon.xlsx` shaklidagi fayl yuklanadi va bazadagi
tovarlar, narxlar, qoldiqlar bilan solishtiriladi. Bazadagi hech narsa o'zgarmaydi: faqat
analiz natijasi (`stock_analyses` + `stock_analysis_rows`) saqlanadi, tarixda qoladi.

## Fayl

Birinchi varaq, sarlavha qatori ustun nomlari bilan (tartibi muhim emas, yetishmagan ustun
bo'yicha solishtirish o'tkazib yuboriladi):

`Код` (tovarning 1C kodi — `external_id`) · `Товар` · `PLU код` · `Вес (кг.)` · `Родитель` ·
`Ед изм` · `Все штрих кода` (vergul/nuqta-vergul bilan) · `Категория` · `MXIK код` ·
`Активный` · `Маркировка` · `Весовой` (Да/Нет) · `Приходная цена` · `Цена продажи` ·
`Количество Остаток`.

Shablonning o'zi: `/retail-admin/analysis/template`.

## 1C dan API orqali (faylsiz)

1C xuddi shu qatorlarni JSON bilan yuboradi: `POST /api/v1/stock-analysis/` — `items` (har qator bitta obyekt:
`code`, `name`, `qty`, `barcodes`, `price`, `cost`, `unit`, `category`, `mxik`, `plu`, `active`, `marked`, `weighted`;
Excel sarlavhalari ham kalit bo'ladi), `warehouse_external_id` / `warehouse_id`, `counted_at`, `title`, `note`,
`external_id`. Qatorlar fayldagidek o'qiladi va solishtiriladi (natija Excel bilan aynan bir xil; qator raqami —
ro'yxatdagi o'rni), analiz shu ro'yxatda **«1C API»** belgisi bilan chiqadi (`stock_analyses.source = "1C_API"`).
`external_id` — 1C hujjat raqami: shu raqam bilan bir xil ma'lumot qayta kelsa avvalgi analiz qaytadi
(`duplicate: true`), boshqa ma'lumot — `409`. Natijani 1C ham o'qiydi: `GET /api/v1/stock-analysis/`, `/{id}`,
`/{id}/rows`. Huquq — shu bo'lim bilan bir xil (yuborish — bo'limda yozish huquqi borlar). To'liq tavsif:
`docs/1C_RETAIL_API.md` 2.15.

## Solishtirish

- Tovar topish: `Код` → shtrix-kod → nom (faqat bir ma'noli bo'lsa).
- Qoldiq: tanlangan ombor yoki kompaniyaning hamma ombori bo'yicha yig'indi.
  Farq = fayl − baza: manfiy — **kamomat** (bazada ko'proq yozilgan), musbat — **ortiqcha**,
  nol — mos; miqdor bo'sh — «miqdorsiz». Farq qiymati — baza sotuv narxi (bo'lmasa fayl narxi)
  bilan.
- Faylda yo'q, bazada qoldig'i bor tovarlar — alohida «Faylda yo'q» qatorlari (qoldig'i
  tekshirilmagan); faylda yo'q faol tovarlar soni xulosada.
- Qator muammolari: sotuv narxi / tannarx farqi yoki bazada yo'qligi, MXIK farqi / yo'qligi,
  faylda yangi yoki bazada ortiqcha shtrix-kod, faollik / markirovka / tarozili belgisi,
  birlik, nom, kategoriya, PLU farqi, faylda takror kod, bazada qoldiq yozilmagani.

## Natija sahifasi

Xulosa plitalari (qatorlar, kamomat/ortiqcha soni, birligi, qiymati, mos qatorlar, jami qoldiq
va qiymati fayl/baza, tannarxda, faylda yo'qlar, boshqa farqlar), holat va muammo bo'yicha
filtrlar, qidiruv (kod, nom, shtrix-kod), saralash, sahifalash, Excel eksport.

## Farqni izlash («Izlash»)

Natija sahifasidagi har bir topilgan qator uchun `/analysis/{id}/rows/{row_id}`:

- **Sanoq vaqti** yuklashda kiritiladi (bo'sh — yuklangan vaqt, server soati bilan). Bazadagi
  hozirgi qoldiqdan sanoqdan keyingi harakatlar ayirilib, sanoq vaqtidagi baza qoldig'i chiqadi;
  **farq = fayl − shu qoldiq** (sanoqdan keyingi sotuvlar farqqa kirmaydi).
- **Sabab nomzodlari** ombor harakatlari jurnalidan: 1C ga yetib bormagan cheklar / qaytarishlar
  (fayl 1C dan bo'lsa, 1C qoldig'i shunchaga farq qiladi), bekor qilingan lekin omborga qaytmagan
  sotuv, bir chek ikki marta ayirilgani, manfiy qoldiqqa sotilgan cheklar, 1C tuzatishlari va
  hujjatlari, jurnal yig'indisi qoldiqqa teng emasligi. Aniq sabablar (qaytmagan bekor, takror)
  ayirilgach **tushuntirilmagan farq** qoladi — haqiqiy kamomat / ortiqcha; 1C navbati hisobga
  olingan variant alohida ko'rsatiladi.
- **Harakatlar jurnali** (7 / 30 / 90 / 365 kun): kassa vaqti (sold_at / returned_at — kechikib
  yuklangan chek o'z davriga tushadi, «kechikib yuklangan» belgisi bilan), ombor, harakat turi,
  hujjat (chek / qaytarish sahifasiga havola), miqdor, keyingi qoldiq, 1C holati (✓ / navbat
  holati), kassir, nuqta va smena (Z hisobotga havola), izoh; sanoqdan keyingilar «keyin» belgisi
  bilan. Sinxronizatsiya xatolari (ERROR / PARTIAL) shu hujjatlar yoki tovar bo'yicha alohida.
- **Qo'shimcha manbalar:** omborsiz sotuvlar (ombor biriktirilmagan — qoldiq umuman ayirilmagan,
  aniq sabab), boshqa omborga yozilgan sotuvlar, kechikib yuklangan cheklar, sotuv tahrirlari
  (kim, qachon, nega), server rad etgan kassa yuklashlari (`sync_logs` POS_BATCH xabari, qurilma
  nomi va oxirgi ulanishi bilan; tovar nomi ko'rsatilmagan xatoli yuklashlar soni alohida), API
  loglaridagi xatoli POS so'rovlari (shu tovar bilan).
- **Qachon — kunlar bo'yicha:** har kun sotuv soni va miqdori, qaytish, 1C tuzatish va belgilar
  (1C navbat, bekor qaytmagan, omborsiz sotuv, boshqa ombor, takror, manfiy qoldiq, kechikib
  yuklangan, rad etilgan yuklash, API xato, sanoqdan keyin); sanoq kuni va 1C surati kuni
  belgilangan.
- Kassaning o'zida navbatda turgan (hali yuborilmagan) cheklar serverga yetguncha ko'rinmaydi.
