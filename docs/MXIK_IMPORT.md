# Tasnif (MXIK/IKPU) ma'lumotnomasi — `mxik_codes`

Markaziy (`MXMarket`) bazadagi alohida jadval, hamma kompaniya uchun umumiy. Kompaniya
tovarlariga (`products`) tegmaydi — bu ma'lumotnoma. Startup'da `ensure_control_schema`
jadvalni yaratadi (migratsiya shart emas).

## Manba — Excel shabloni (`docs/shablon.xlsx`)

Sarlavha 2 qatorli; ma'lumot 3-qatordan. Ustunlar joyi bo'yicha:

| Ustun | Maydon | Jadval |
|---|---|---|
| A | ГУРУҲ НОМИ | `group_name` |
| B | СИНФ НОМИ | `class_name` |
| C | ПОЗИЦИЯ НОМИ | `position_name` |
| D | СУБПОЗИЦИЯ НОМИ | `subposition_name` |
| E | БРЕНД НОМИ | `brand_name` |
| F | AТРИБУТ НОМИ | `attribute_name` |
| G | **МХИК КОДИ** (17 raqam, kalit) | `code` |
| H | МХИК НОМИ | `name` |
| I | ШТРИХ КОДИ | `barcode` |
| J | Биriktirilgan: ўлчов гуруҳи | `strict_unit_group` |
| K | Биriktirilgan: ўлчов бирлиги | `strict_unit` |
| L | Биriktirilgan: қадоқлар | `strict_packages` |
| M | Tavsiya: ўлчов гуруҳи | `recommended_unit_group` |
| N | Tavsiya: ўлчов бирлиги | `recommended_unit` |
| O | ИМТИЁЗ ИД | `benefit_id` |

G ustuni 17 raqamli kod bo'lmagan qator o'tkazib yuboriladi (`skipped`). Kod bo'yicha
upsert: yangisi yoziladi, bori yangilanadi (`updated_at`), hech narsa o'chirilmaydi.

## API

- `POST /api/v1/mxik/import` — `multipart/form-data`, `file` = xlsx (ADMIN/SUPERADMIN).
  Javob: `{"processed","created","updated","skipped","errors":[]}`.
- `GET /api/v1/mxik?q=&limit=` — raqam → kod boshi yoki shtrix-kod, matn → nom/brend.
- `GET /api/v1/mxik/count` — kodlar soni.

## Admin panel

Tovarlar sahifasi → «Import — Tasnif (MXIK) ma'lumotnomasi» → xlsx tanlab «Yuklash».
Natija (yangi/yangilandi/o'tkazildi) sahifa xabarida.

## Tovarlarga MXIK'ni Tasnif'dan to'ldirish (shtrix-kod bo'yicha)

Kompaniya tovarlarining **bo'sh** yoki **noto'g'ri formatdagi** `mxik_code`i markaziy ma'lumotnomadan
shtrix-kod bo'yicha to'ldiriladi — avval reja, keyin tasdiq.

Noto'g'ri format — maydon bo'sh emas, lekin 17 ta raqam emas: masalan, MXIK katagiga markirovka
(DataMatrix, `01…21…`) kodi skan qilib qo'yilgan. Kassa uni fiskal modulga `classCode` sifatida yuboradi
va modul markirovkani/chekni rad etadi («Markirovka kodi yaroqsiz»). Reja sahifasida bunday tovarlar
«Noto'g'ri formatdagi MXIK» bo'limida hozirgi qiymati va holati bilan chiqadi: Tasnif'dan almashtiriladi /
noaniq / shtrix-kodi Tasnif'da yo'q / GS1 kodsiz (oxirgi uchtasi tovar sahifasida qo'lda tanlanadi).
Tovarlar ro'yxatida ham «IKPU noto'g'ri» belgisi ko'rinadi (bosilsa — reja sahifasi).

Qoidalar (aralashib ketmasin):
- faqat haqiqiy GS1 kodlar: EAN-8/UPC/EAN-13/GTIN-14, nazorat raqami to'g'ri; do'kon ichki
  diapazoni (EAN-13 `2xx…`, GTIN-14 `02…`) va tarozi kodlari hisobga olinmaydi;
- tovarning barcha kodlari Tasnif'da **aynan bitta** MXIK'ga ishora qilsagina yoziladi;
  ikki xil MXIK chiqsa — «noaniq», ro'yxatda qoladi, qo'lda tanlanadi;
- faqat `mxik_code` bo'sh yoki noto'g'ri formatdagi tovarlar; to'g'ri 17 raqamli kod o'zgarmaydi
  (reja bilan qo'llash orasida kimdir to'g'ri kod kiritgan bo'lsa ham tegilmaydi); hech narsa o'chirilmaydi;
- qo'llash `sync_logs`ga `MXIK_FILL` bo'lib yoziladi (kim, nechta, noaniq/topilmagan soni, almashtirilgan
  noto'g'ri qiymatlar `#id eski → yangi` ko'rinishida).

- `POST /api/v1/mxik/fill-products?dry_run=true` — reja (`matched` — `old_code` bo'sh bo'lmasa noto'g'ri qiymat
  almashtiriladi, `ambiguous`, `unmatched`, `no_gtin`, `bad` — noto'g'ri formatdagilar holati bilan);
  `dry_run=false` — bir ma'noli mosliklar yoziladi (`applied`, shundan `fixed` — almashtirilganlari).
  ADMIN/SUPERADMIN, o'z kompaniyasi.
- Admin panel: Tovarlar → Import bo'limi → «MXIK'ni Tasnif'dan to'ldirish» → reja sahifasi
  (tovar ↔ Tasnif nomi yonma-yon) → «Qo'llash (N)». Kassalar katalogni navbatdagi sinxronda oladi.

## Avtomatik to'ldirish (`apps/mxik/autofill.py`)

Kassa IKPU'siz tovar satrini fiskal chekka kiritmaydi — shu holat sotuvgacha o'zi hal bo'ladi. Qoidalar
yuqoridagi sahifaniki bilan bir xil (faqat haqiqiy GS1 kod, aynan bitta MXIK, to'g'ri kod o'zgarmaydi, hech
narsa o'chirilmaydi); odam «Qo'llash» bosmaydi. Uch nuqta:

- **Yozuvda** — tovar yaratilganda / tahrirlanganda / unga shtrix-kod qo'shilganda (admin panel, API, kassadan
  yaratish): MXIK'i bo'sh yoki noto'g'ri formatda bo'lsa, commit'dan keyin fonda faqat o'sha tovarlar uchun
  Tasnif so'raladi (2–3 so'rov; katalog hajmiga bog'liq emas) va kod yoziladi.
- **1C yukida** (`PRODUCT`) — partiya uchun shu tranzaksiyada (`fill_in_session`); 1C to'g'ri kod yuborgan
  bo'lsa tegilmaydi.
- **Supurish** — startup'da bir marta (90 soniya kechikib) va Tasnif shabloni yuklanganda, hamma kompaniya
  bo'yicha, faqat IKPU'siz tovarlar ustidan (`sweep_all`, advisory lock — bitta jarayon). Davriy emas.

Jurnal: `sync_logs` `MXIK_AUTOFILL` — manba (`[1C]`, `[yozuv]`, `[startup]`, `[tasnif]`), qaysi tovarga qaysi
kod, almashtirilgan noto'g'ri qiymatlar. Yozuv commit'i jonli `changed(products)` hodisasini beradi — kassa
katalogni delta bilan oladi, Sozlamalar → Fiskal modul → Tovarlar bo'limida tovar «Tayyor» bo'ladi; rad etilgan
chekni o'sha sahifadan «Qayta yuborish» mumkin. Qo'lda qoladigan holatlar: noaniq (ikki xil MXIK), Tasnif'da
yo'q shtrix-kod, ichki (2xx…) kodli yoki kodsiz tovar — ular avvalgidek mxik-fill sahifasida ko'rinadi.

## Qidiruv (API `GET /api/v1/mxik?q=`, admin tanlagichi «Tasnif ▾»)

- Raqam — kod boshi (`00201`) yoki shtrix-kod (Tasnif'dagi bosh nollar e'tiborga olinmaydi).
- Matn — nom, brend, pozitsiya va subpozitsiya bo'yicha, har so'z alohida tekshiriladi (hammasi uchrashi kerak).
- **Lotin yoki kirill farq qilmaydi:** so'z `apps/mxik/translit.py` orqali ikkala alifboga o'giriladi va uchala
  ko'rinish (asl, kirill, lotin) birga qidiriladi — «mol go'shti» ham «мол гўшти» ni, «Промеат» — «Promeat» ni topadi.
  Apostrofning har qanday ko'rinishi (`'`, `ʻ`, `‘`) bir xil qabul qilinadi; «h» ham ҳ, ham х deb tekshiriladi.
