# MXManager — etiketka, narx yorlig'i va tarozi dasturi

**MXManager** (avvalgi nomi **GoDex Manager / GoDexManager**) — do'kon kompyuterida ishlaydigan dastur: tovarlarga
etiketka va narx yorlig'i chop etadi (Godex, Xprinter printerlari, oddiy A4 printer), tarozilarga tovar va narx
yuboradi, kassadan kelgan etiketka ro'yxatlarini, 1C ning shtrixsiz tovarlarini, kam qolgan va muddati
o'tayotgan tovarlarni ko'rsatadi. Asosan **Windows** da ishlatiladi (macOS va Linux'da ham ishlaydi).

Kim ishlatadi: **omborchi** (WAREHOUSE) yoki **menejer** — filialga biriktirilgan hisob bilan. Dastur faqat
TezSavdo backend bilan gaplashadi (1C bilan to'g'ridan-to'g'ri emas): katalog, narx, qoldiq, aksiyalar va ro'yxatlar
backenddan keladi. Kassa (NaqdSavdo) va MXManager bitta backendga ulanadi.

Bu qo'llanmada: o'rnatish va yangilanish, kirish, har bir sahifa, etiketka o'zgaruvchilari (`{{…}}`), printerlar,
tarozilar, tez-tez uchraydigan muammolar va oxirida dasturchilar uchun **backend bilan kelishuv** (MXManager
o'qiydigan endpointlar va maydonlar — o'zgartirilmasin).

## Qisqacha: MXManager nima qiladi

- **Mahsulotlar** — katalogdan tovarni qidirib shablon bo'yicha etiketka chop etish (rasm, narx, qoldiq, aksiya bilan).
- **Shablonlar va muharrir** — etiketka dizayni; `{{name}}`, `{{price}}` kabi o'zgaruvchilar tovardan o'zi to'ladi.
- **Chop etish** — Godex (EZPL yoki Bitmap rejimi), Xprinter / TSC (TSPL), oddiy printer yoki PDF (varaq shablonlari).
- **Tarozi** — tovar va narxlarni tarozi dasturi papkasiga fayl qilib yozadi (Rongta va shunga o'xshash) yoki
  tarmoqdagi TM-A / TM-xA tarozisiga to'g'ridan-to'g'ri yuboradi.
- **Kelganlar** — kassada omborchi yig'ib «Yuborish» bosgan etiketka ro'yxatlari.
- **Shtrixsiz tovarlar** — 1C `NO_BARCODE` bilan yuborgan, etiketkasi kerak tovarlar.
- **Tugayotganlar** — qoldig'i chegaraga yetgan / tugagan tovarlar, Windows xabari, Excel.
- **Yaroqlilik** — muddati o'tgan va yaqin kunlarda tugaydigan tovarlar.
- **Hisobotlar** — sotuv, qoldiq, mavsumiylik, olib kelish tavsiyalari (Excel bilan).
- **Telegram bot** — omborchi telefonida minusga sotilganlar, kam qolganlar, tugaganlar.
- **Lokal HTTP API** — boshqa dasturlar (kassa, 1C, Excel) shu kompyuterdagi MXManager orqali etiketka chop etadi.
- **Jonli yangilanish** — backenddagi o'zgarish (narx, tovar, aksiya, Kelganlar) bir necha soniyada keladi.

## O'rnatish va yangilanish

### O'rnatish

Tayyor dastur ZIP ko'rinishida tarqatiladi: ZIP ochiladi va `MXManager.exe` ishga tushiriladi, birinchi ochilishda
kirish oynasi chiqadi. Dastur **bitta nusxada** ishlaydi (ikkinchi marta ochilsa mavjud oyna chiqadi).
**Sozlamalar → Fon rejimi**: avtozagruzka, «Ishga tushganda treyga yashirish», «Yopilganda fonda ishlashda davom
etish» (oyna yopilsa sinxron, Kelganlar, API ishlayveradi; to'liq chiqish — trey menyusidagi «Chiqish»).

### Yangilanish — backend «Dastur yangilanishlari»

- Relizni **SUPERADMIN** backend admin panelida yuklaydi: «Dastur yangilanishlari»
  (`/retail-admin/desktop-updates`) → **MXManager** tabi → versiya, ZIP, izoh, «majburiy» belgisi.
- Dastur ishga tushgandan ~6 soniya keyin va har 6 soatda `GET /api/v1/app/version?app=godex` bilan tekshiradi
  (token kerak emas). Faqat joriydan **katta** versiya taklif qilinadi.
- Yangi versiya bo'lsa yon panel pastida «Yangilanish bor: vX» yozuvi va trey xabari chiqadi; **Sozlamalar →
  Yangilanish** da «Tekshirish» va «Yuklab olib o'rnatish». Dastur yopilib, yangi versiya bilan qayta ochiladi.
- Manbadan (`python run.py`) ishga tushirilgan nusxa o'zini almashtirmaydi — ZIP yuklanadi, papka ochiladi,
  qo'lda o'rnatiladi.

### Eski nom: GoDexManager (o'zgartirilmasin)

Dastur 1.2.3 versiyagacha **GoDex Manager** deb atalgan. Eski o'rnatilgan nusxalar buzilmasligi uchun:

- Reliz kanali kaliti backendda **`godex`** bo'lib qolgan — o'rnatilgan nusxalar shu kalit bilan so'raydi.
- Har reliz ZIP'ida **`GoDexManager.exe`** ham bor (`MXManager.exe` ning aynan o'zi, eski nom bilan). Eski
  nusxaning yangilagichi aynan shu faylni qidiradi — u bo'lmasa eski nusxa yangilanmaydi.
- Eski yorliq, avtozagruzka va Windows brandmauer qoidasi `GoDexManager.exe` ga qaraydi va ishlayveradi.
- Eski va yangi nusxa bir vaqtda ishlamaydi.

### Ma'lumotlar papkasi

Windows'da `%APPDATA%\MXManager`. Avval GoDex Manager ishlagan kompyuterda eski papka (`%APPDATA%\GoDexManager`)
o'z joyida ishlatilaveradi — ko'chirilmaydi. Aniq papka **Sozlamalar** sahifasida («Papkani ochish»). Ichida:
`settings.json` (sozlamalar), `templates/` (shablonlar), `logs/app.log` (jurnal), `scale/catalog.json` (lokal
katalog keshi), `inbox/`, `nobarcode/`, `pictures/` (tovar rasmlari keshi), `update/`.

> `settings.json` da hisob paroli, tokenlar va Telegram bot tokeni saqlanadi — bu faylni boshqalarga yubormang.

## Dasturga kirish va hisob

- Birinchi ochilishda **«Dasturga kirish»** oynasi: omborchi (yoki menejer) hisobining **login va paroli**. Login
  backendda tekshiriladi (`POST /api/v1/authentication/login`). Tavsiya: admin panelda filialga biriktirilgan
  alohida omborchi (WAREHOUSE) yoki menejer (MANAGER) hisobi.
- **Filial hisobdan olinadi**: narxlar, Kelganlar, Shtrixsiz tovarlar, Tugayotganlar — hammasi shu hisob
  biriktirilgan filial bo'yicha. Boshqa filial kerak bo'lsa — boshqa filial hisobi bilan kiriladi.
- Server manzili sozlamalarda ko'rsatilmaydi — standart `https://market.mxsoft.uz`.
- **Sessiya saqlanadi**: keyingi ochilishlarda login so'ralmaydi, token muddati tugasa o'zi yangilanadi.
- **Oflayn kirish**: server bilan aloqa yo'q bo'lsa, shu kompyuterda oxirgi marta tasdiqlangan login/parol bilan
  kirish mumkin (lokal katalog bilan chop etiladi, aloqa tiklangach sinxron o'zi davom etadi). Noto'g'ri parol
  hech qachon qabul qilinmaydi.
- **Bloklash** (kassa dasturidagidek): Profil → «Bloklash», trey menyusi yoki **Ctrl+L**. Oyna parol bilan yopiladi,
  fonda sinxron, Kelganlar (avtomatik chop etish bilan), chop etish va API ishlayveradi. Sozlamalar → Umumiy:
  «Harakatsizlikdan keyin bloklash (daqiqa)» va «Dastur ochilganda bloklangan bo'lsin».
- **Profil** (yon panel pastidagi ism): kim kirgan (ism, lavozim, login, filial, kompaniya, server, kirgan vaqti),
  jonli ulanish holati, katalog / Kelganlar / Shtrixsiz hisoblagichlari; «Ulanishni tekshirish», «Katalogni hozir
  yangilash», «Hisobdan chiqish» (parol va tokenlar unutiladi; boshqa odam kirsa katalog qaytadan olinadi).

## Yon menyu — sahifalar

| Sahifa | Nima uchun |
|---|---|
| Shablonlar | etiketka va varaq shablonlari ro'yxati: yaratish, tahrirlash, nusxa, import / eksport (JSON) |
| Chop etish | shablonni tanlab ma'lumotni qo'lda yozib chop etish, «So'nggi ishlar» |
| Mahsulotlar | katalogdan tovar tanlab etiketka chop etish |
| Kelganlar | kassadan yuborilgan etiketka ro'yxatlari (yonida chop etilmaganlar soni) |
| Shtrixsiz tovarlar | 1C yuborgan shtrixsiz tovarlar navbati (soni bilan) |
| Tugayotganlar | kam qolgan va tugagan tovarlar (soni bilan) |
| Yaroqlilik | muddati o'tgan / tugayotgan tovarlar (soni bilan) |
| Hisobotlar | sotuv, narx, qoldiq, mavsumiylik, tavsiyalar |
| Printer | etiketka printeri ulanishi va sozlamalari, oddiy printer (A4) |
| Tarozi | tarozilar ro'yxati: fayl orqali va TM-A tarmoq tarozilari |
| Sozlamalar | til, mavzu, fon rejimi, bloklash, HTTP API, Tarozi (texnik), Telegram bot, yangilanish |
| Profil | kirgan hisob va ulanish holati |

Yon panel pastida holat nuqtalari: **printer**, **API** va **Jonli** (yashil — ulangan, sariq — ulanmoqda yoki so'rov
rejimi, qizil — uzildi) va versiya raqami.

## Mahsulotlar sahifasi

### Ro'yxat, karta va rasm

- Chapda katalogdagi tovarlar — **karta**: rasm, to'liq nom (hech qachon «…» bilan kesilmaydi, sig'masa keyingi
  qatorga o'tadi), shtrix-kod · kod · birlik, brend · kategoriya, o'ngda narx va qoldiq.
- **Qidiruv**: nomi, shtrix-kod, 1C kodi, artikul yoki tarozi PLU bo'yicha; har so'z topilishi kerak. Ekranda ko'pi
  bilan **300 ta** qator ko'rinadi («Birinchi 300 tasi ko'rsatilmoqda — qidiruvni aniqlashtiring»), lekin
  «Hammasini chop etish (N)» qidiruvga mos **hamma** tovarni oladi.
- **Rasm** fonda yuklanadi va diskda saqlanadi; rasmi yo'q tovarda nomining bosh harfi yozilgan rangli katak.
  Rasmga bosilsa katta oynada ochiladi (← / → — keyingi tovarlar, Esc — yopish); rasmga bosish tovarni tanlamaydi.
  Admin panelda tovarga bir nechta rasm qo'yilgan bo'lsa kartada soni («3») turadi, katta oynada hammasi varaqlanadi.
  Etiketkaga doim **asosiy** rasm chiqadi.
- **Aksiya**: chegirma nishoni (−10%, 2+1 …), eski narx ustidan chizilgan. **Muddati o'tgan** tovarda qizil
  ogohlantirish. Sichqoncha kartaga olib borilsa hamma ma'lumot (kodlar, yaroqlilik, yorliqlar …) so'z bilan chiqadi.

### Qoldiq nishoni va filtr

- Qoldiq rangi: **yashil** — yetarli, **to'q sariq** — kam qoldi (tovarning o'z minimal qoldig'i, bo'lmasa filialning
  umumiy chegarasi — «Tugayotganlar» bilan bir xil qoida), **qizil** — «Tugagan» yoki manfiy (ortiqcha sotilgan).
- Qoldiq — hisob ko'radigan omborlar bo'yicha **jami**, oxirgi yangilanishdagi son. Qoldiq ma'lum bo'lmasa nishon
  chiqmaydi.
- Filtr (qidiruv ostida): «Hammasi» / «Qoldiqda bor» / «Tugagan». «Hammasini chop etish» filtrdan o'tganlarni oladi.

### Chop etish

1. Chapdan tovar(lar)ni tanlang — bir bosish bilan istalgancha («Hammasini tanlash» / «Bekor qilish», Ctrl+A).
2. O'rtada shablon va **«Nusxa (har biriga)»**; o'ngda ko'rinish.
3. «Chop etish» (Ctrl+P) — tanlanganlar; «Hammasini chop etish (N)» — qidiruvga mos hammasi. Hammasi **bitta ish**
   bo'lib printerga ketadi; **30 tadan ko'p** etiketkada tasdiq so'raladi, **40 tadan ko'p** bo'lsa fonda tayyorlanadi
   (holat qatorida «N ta etiketka tayyorlanmoqda…», oyna ishlayveradi).
4. «Ma'lumotni tahrirlab chop etish» — tovar Chop etish sahifasiga o'tadi, matnni qo'lda o'zgartirib chiqarish mumkin.

Shablon tanlanganda sahifa yozib turadi: qaysi o'zgaruvchi **tovardan to'ldiriladi**, qaysisi **shablon qiymatida
qoladi**. Hech biri mos kelmasa ogohlantirish chiqadi — bu holda hamma etiketka bir xil chiqadi.
F5 / «Katalogni yangilash» — katalogni hozir olish.

## Shablonlar va muharrir

### Tayyor shablonlar

| Shablon | O'lcham | Turi |
|---|---|---|
| Narx etiketkasi 40×25 | 40 × 25 mm | etiketka |
| Mahsulot etiketkasi 58×40 | 58 × 40 mm | etiketka |
| Narx yorlig'i 58×40 (narx bloki) | 58 × 40 mm | etiketka |
| Chegirma yorlig'i 58×40 | 58 × 40 mm | etiketka (eski narx ustidan chizilgan, aksiya belgisi) |
| QR etiketka 40×30 | 40 × 30 mm | etiketka |
| Oddiy matn 58×40 | 58 × 40 mm | etiketka |
| Yetkazib berish 100×60 | 100 × 60 mm | etiketka |
| Narx varag'i A4 (2×4) | A4, 8 ta blok | varaq (oddiy printer) |

Istalgancha yangi shablon yaratish mumkin («Yangi shablon», «Yangi varaq (A4)»), import / eksport — JSON fayl.
O'chirilgan tayyor shablon qayta kelmaydi.

### Muharrir

- Elementlar: **matn**, **narx bloki**, **shtrix-kod**, **QR**, **chiziq**, **to'rtburchak**, **rasm** (fayl yoki «Tovar
  rasmi (katalogdan)»), **xom EZPL** (faqat Godex). Undo/redo, nusxalash, guruhlash (Ctrl+G), masshtab (Ctrl + g'ildirak).
- **Matn**: shrift (64 ta dastur bilan keladi) va qalinlik, sig'masa — kesiladi / keyingi qatorga / kichraytiriladi /
  «…» bilan; teskari (oq / qora), kontur, ramka. Shrift faqat **Bitmap** rejimida aynan chiqadi; **EZPL** rejimida
  matnni printer o'z shrifti bilan chizadi.
- **Shtrix-kod**: turi standart **Avto** — to'g'ri nazorat raqamli 13 raqam → EAN-13, 8 → EAN-8, 12 → UPC-A,
  14 → ITF-14, qolgani → Code 128 (aynan shu matn). Shtrix-kod hech qachon bo'sh qolmaydi.
- **Etiketka sozlamalari** (bo'sh joyni bosing): eni, bo'yi, oraliq (gap), DPI, qoralik, tezlik, yo'nalish, burilish,
  standart rejim, «Narx miqdori», shablon turi (Etiketka / Varaq).

### Ko'rsatish sharti

Har element uchun: **Doim** / **Chegirma bo'lsa** / **Chegirmasiz** / **Aksiya bo'lsa** / **Aksiyasiz** / **Matn bo'sh
bo'lmasa**. «Matn bo'sh bo'lmasa» — element faqat ko'rsatadigan narsasi bo'lsa chiqadi: masalan `{{yorliq}}` nishoni
yorlig'i yo'q tovarda bo'sh qora quti bo'lib qolmaydi; «Tovar rasmi» elementi faqat rasmi bor tovarda chiqadi.
Muharrirda shartli element doim ko'rinadi, chop etishda tovarga qarab chiqadi yoki chiqmaydi.

### Yo'nalish: To'g'ri va Yoniga

Shablon doim o'z dizayn o'lchamida chiziladi (masalan 58 × 40). **To'g'ri** (portrait) — dizayn qanday bo'lsa
shunday; **Yoniga** (landscape) — dizayn 90° buriladi va lentaning eni bilan uzunligi almashadi (58 × 40 yoniga
chiqarilsa eni 40 mm lenta kerak). Yo'nalish muharrirda (shablonning doimiy qiymati), Chop etish sahifasida (bir
marta) yoki API'da (`"orientation": "landscape"`) tanlanadi. «Dizayn / Qog'ozda» tugmasi printerdan qanday chiqishini
ko'rsatadi.

### Narx bloki, narx miqdori, yaxlitlash

- **Narx bloki** — bitta elementda katta raqam + kichik valyuta: minglar ajratiladi (`134 239`), oxirgi 3 xona
  kichik / yuqorida bo'lishi mumkin, uslublar saqlanadi va bir bosishda qo'llanadi.
- **Narx miqdori** (shablon sozlamasi): 100 g, 1.5 kg, 10 dona … — narx shu miqdor uchun hisoblanadi; `{{qty_label}}`
  «100 g», `{{unit_price}}` — 1 kg (1 dona) narxi. Gramm / kilogramm tarozi tovarlariga, dona — dona tovarlarga.
- **Yaxlitlangan narx** `{{rounding_price}}`: 500 / 1 000 so'mgacha (16 385 → 16 000, 16 585 → 16 500,
  16 812 → 17 000). `{{price}}` aniq narxligicha qoladi.
- Tarozi fayli va kassa har doim aniq, 1 kg (1 dona) narxida qoladi.

## Etiketka o'zgaruvchilari (`{{…}}`)

Matn, narx, shtrix-kod, QR va xom EZPL elementlarida `{{kalit}}` yoki `{{kalit|standart}}` yoziladi. Tovar
tanlanganda (Mahsulotlar, Kelganlar, Shtrixsiz tovarlar, `POST /api/print/product`) kalitlar tovardan to'ladi.
Muharrirdagi **«Kalitlar»** ro'yxatida hammasi izoh bilan bor (bosilsa kursor joyiga qo'shiladi).

Qoidalar:
- Katta-kichik harf ahamiyatsiz (`{{Nom}}` = `{{nom}}`). O'zbekcha va ruscha nomlar ham ishlaydi (pastdagi jadvallar).
- **Ma'lumot yo'q bo'lsa kalit bo'sh chiqadi** — taxminiy qiymat yozilmaydi (yuklanmagan qoldiq «0» emas, bo'sh).
- Ro'yxatda yo'q nom (masalan `{{url}}`) tovardan to'lmaydi — shablonning o'z qiymatida qoladi.
- Tovar kalitlari shablondagi xuddi shu nomli qo'lda to'ldiriladigan o'zgaruvchidan ustun. Qo'lda yozmoqchi bo'lsangiz
  boshqa nom bering (masalan `{{brend_matn}}`).

### Asosiy kalitlar

| Kalit | Boshqa nomlari | Qiymat |
|---|---|---|
| `{{name}}`, `{{title}}` | `nom`, `nomi`, `tovar`, `tovar_nomi`, `mahsulot`, `product`, `товар`, `наименование`, `название`; `sarlavha` | tovar nomi |
| `{{price}}` | `narx`, `narxi`, `narh`, `summa`, `цена`, `стоимость` | filial narxi, minglar ajratilgan (`12 500`); aksiya bo'lsa — chegirmali narx |
| `{{price_raw}}` | `narx_raw`, `narx_son` | narx raqam bo'lib (`12500`) |
| `{{price_main}}`, `{{price_tail}}` | `narx_bosh`, `narx_oxiri` | narxning oxirgi 3 xonasiz qismi va oxirgi 3 xonasi |
| `{{currency}}`, `{{currency_label}}` | `valyuta`, `valyutasi`, `валюта` | `UZS` va `so'm` |
| `{{barcode}}` | `shtrix`, `shtrixkod`, `shtrix_kod`, `штрихкод`, `ean`, `ean13` | eng yaxshi shtrix-kod: to'g'ri EAN-13 / EAN-8 / UPC-A, bo'lmasa eng uzuni; shtrix-kod yo'q bo'lsa raqamli 1C kodi |
| `{{barcodes}}` | | hamma shtrix-kodlar, vergul bilan |
| `{{code}}` | `kod`, `kodi`, `artikul`, `артикул`, `код` | 1C kodi, bo'lmasa artikul, bo'lmasa id |
| `{{external_id}}` | `ic_kod`, `id_1c`, `kod_1c` | 1C kodi |
| `{{sku}}`, `{{id}}` | | artikul, TezSavdo id |
| `{{unit}}` | `birlik`, `birligi`, `olchov`, `o'lchov`, `единица` | o'lchov birligi |
| `{{plu}}` | `tarozi`, `tarozi_kodi`, `plu_kod` | tarozi sloti (PLU) |
| `{{mxik}}`, `{{gtin}}` | | MXIK kodi, GTIN |
| `{{weighted}}` | | tarozi tovari: `1` yoki bo'sh |
| `{{text}}` | `matn`, `tavsif`, `описание` | «Nomi  12 500 so'm» bir qatorda |

### Narx, aksiya va yaxlitlash kalitlari

| Kalit | Boshqa nomlari | Qiymat |
|---|---|---|
| `{{old_price}}`, `{{old_price_raw}}` | `eski_narx`, `chegirmagacha`, `старая_цена` | chegirmagacha narx (chegirma bo'lmasa bo'sh) |
| `{{discount_text}}`, `{{discount_percent}}` | `chegirma`, `скидка`; `chegirma_foiz`, `foiz` | «−10%» va `10` |
| `{{saving}}` | `tejash`, `экономия` | tejaladigan summa |
| `{{promotion}}` | | chegirma bergan aksiya nomi |
| `{{has_discount}}` | | chegirma bor: `1` yoki bo'sh |
| `{{promo_badge}}` | `aksiya`, `aksiya_belgisi`, `акция` | aksiya belgisi: `−10%`, `2+1`, savat qoidasi |
| `{{promo_rule}}`, `{{promo_kind}}`, `{{promo_name}}`, `{{promo_until}}`, `{{promo_count}}` | `aksiya_qoidasi`, `aksiya_turi`, `aksiya_nomi`, `aksiya_gacha` | har qanday turdagi aksiya: qoidasi, turi, nomi, tugash sanasi, soni |
| `{{has_promo}}` | | har qanday aksiya bor: `1` yoki bo'sh |
| `{{qty_label}}`, `{{unit_price}}` | `narx_miqdori`; `price_kg`, `kg_narxi` | «Narx miqdori»: «100 g» va 1 kg (1 dona) narxi |
| `{{rounding_price}}` (+ `_raw`, `_main`, `_tail`), `{{rounding_old_price}}` | `yaxlit_narx`, `yaxlitlangan_narx`, `rounded_price` | 500 / 1 000 gacha yaxlitlangan narx |

Narxni faqat **tovarga chegirma** (aksiya turi PRODUCT: foiz / summa / qat'iy narx; sana, hafta kuni, soat bo'yicha
hozir amal qilayotgan) o'zgartiradi. 1+1 / 2+1, savat, to'plam, «kamida N ta» va «faqat mijoz bilan» aksiyalari bir
dona narxini o'zgartirmaydi — ular faqat `promo_*` kalitlarida ko'rinadi. Bir nechta mos aksiyadan kassa tanlaydigan
birinchisi (priority) olinadi; chegirmalar qo'shilmaydi.

### Kategoriya, brend, QQS, qoldiq, yaroqlilik, rasm kalitlari

| Kalit | Boshqa nomlari | Qiymat |
|---|---|---|
| `{{category}}` | `kategoriya`, `kategoriyasi`, `категория` | kategoriya nomi |
| `{{category_path}}` | `kategoriya_yoli`, `kategoriya_toliq` | ota kategoriyalari bilan («Go'sht / Kolbasa») |
| `{{brand}}` | `brend`, `brendi`, `ishlab_chiqaruvchi`, `бренд`, `производитель` | brend |
| `{{vat_rate}}`, `{{vat_text}}` | `qqs`, `qqs_foiz`, `ндс`; `qqs_matn` | QQS foizi; «QQS 12%» yoki «QQSsiz» |
| `{{vat_amount}}`, `{{price_without_vat}}` | `qqs_summa`, `сумма_ндс`; `qqssiz_narx`, `цена_без_ндс` | narx ichidagi QQS summasi va QQSsiz narx |
| `{{package_code}}` | `qadoq_kodi`, `oram_kodi`, `код_упаковки` | qadoq (o'ram) kodi — fiskal |
| `{{tags}}`; `{{tag}}`, `{{tag2}}`, `{{tag3}}`; `{{has_tags}}` | `yorliqlar`, `метки`; `yorliq`, `метка` | tovar yorliqlari (admin panel tovar kartasida: «Muzlatilgan», «Yangi» …) |
| `{{stock}}`, `{{stock_text}}`, `{{in_stock}}` | `qoldiq`, `qoldigi`, `остаток`; `qoldiq_matn`; `qoldiq_bor` | qoldiq (jami), birligi bilan, bor: `1` |
| `{{expiry_date}}` | `yaroqlilik`, `yaroqlilik_muddati`, `tugash_sanasi`, `годен_до` | yaroqlilik tugash sanasi |
| `{{production_date}}` | `ishlab_chiqarilgan`, `дата_изготовления` | ishlab chiqarilgan sana |
| `{{days_left}}`, `{{shelf_life_days}}` | `qolgan_kun`; `saqlash_muddati` | tugashiga qolgan kun (0 — oxirgi kun, manfiy — o'tgan); saqlash muddati, kun |
| `{{expired}}`, `{{has_expiry}}` | `muddati_otgan` | `1` yoki bo'sh |
| `{{image_url}}`, `{{image_large_url}}`, `{{has_image}}` | `rasm_url`, `katta_rasm_url` | tovar rasmi manzili (kichik / katta), rasmi bor: `1` |

- **QQS** narx ichida deb olinadi: 112 000 so'mdan 12 % — 12 000, QQSsiz 100 000 (chegirma bo'lsa chegirmali narxdan).
  Tovarda stavka kiritilmagan bo'lsa hamma QQS kalitlari bo'sh.
- **Qoldiq** sotuv bilan o'zgaradi — peshtaxta yorlig'idan ko'ra ombor / inventarizatsiya yorlig'iga mos.
- **Yaroqlilik** sanalari backendda (1C `SHELF_LIFE` yoki admin panel tovar kartasi); `{{days_left}}` chop etish
  kuniga nisbatan.

### Kelganlar, sana va hisoblagich kalitlari

| Kalit | Qiymat |
|---|---|
| `{{quantity}}` (`soni`, `miqdor`) | kassadan / 1C dan yuborilgan soni |
| `{{weight}}` (`vazn`, `ogirlik`), `{{weight_grams}}` | og'irlik, kg va gramm (Kelganlar) |
| `{{sent_name}}` | kassada / 1C da yozilgan nom |
| `{{document_id}}` | hujjat raqami (Shtrixsiz tovarlar) |
| `{{found}}` | tovar katalogda topilgan: `1` |
| `{{date}}`, `{{time}}`, `{{datetime}}`, `{{year}}`, `{{month}}`, `{{day}}` | chop etish sanasi va vaqti |
| `{{counter}}` | nusxa raqami 1, 2, 3 … (varaqda — bloklar ketma-ket) |
| `{{page}}`, `{{pages}}` | varaq shablonida sahifa raqami / jami |

## Chop etish va printerlar

### Godex (EZPL) — G500-U va boshqalar

- **Printer → Ulanish usuli**: *Avtomatik* (avval nomida «Godex» bor tizim printeri, keyin USB'dagi Godex),
  *Tizim printeri (drayver)*, *USB (to'g'ridan-to'g'ri)*, *Tarmoq (TCP 9100)*, *Faylga yozish (sinov)*.
- **Windows**: Godex rasmiy drayverini o'rnating va *Tizim printeri* → Godex — ma'lumot RAW holatda spooler orqali
  ketadi, eng ishonchli yo'l. To'g'ridan-to'g'ri USB uchun printerga Zadig bilan WinUSB drayveri qo'yiladi (shunda
  Windows drayveri ishlamaydi).
- **Ikki rejim** (har chop etishda tanlanadi, standarti Sozlamalarda):
  - **EZPL** — printerning o'z buyruqlari: tez, shtrix-kodni printer chizadi, matn printer shriftida.
  - **Bitmap** — etiketka rasmga aylantirilib yuboriladi: istalgan shrift, ekranda ko'ringandek chiqadi.
- «Sinov etiketkasi», «Holatni tekshirish». Holat kodi faqat USB yoki tarmoq orqali o'qiladi (spooler faqat yozadi):
  `00` tayyor, `01` lenta tugagan, `02` lenta tiqilgan, `03` ribbon tugagan, `04` printer kallagi ochiq,
  `09` buyruq xatosi, `20` pauza, `50` chop etmoqda.

### Xprinter · TSC (TSPL) — XP-365B va boshqalar

- **Printer → Printer turi → Xprinter · TSC (TSPL)**, keyin «Topilgan qurilmalar» dan printerni tanlang (Windows'da
  drayver bilan, *Tizim printeri*). TSC, Gprinter, HPRT kabi TSPL printerlar ham shu yo'l bilan.
- Printer **etiketka (label) rejimida** bo'lsin, chek rejimida emas. Bo'shliq sensorini bir marta kalibrlang.
- Har etiketka bitta rasm bo'lib ketadi — ko'rinish oldindan ko'rishdagidek; EZPL / Bitmap tanlovi ta'sir qilmaydi,
  xom EZPL elementi yuborilmaydi. XP-365B eni **80 mm gacha** etiketka chop etadi.
- Sozlamalar: to'qlik (DENSITY 0–15), tezlik, sensor (bo'shliq / qora belgi / uzluksiz lenta), yo'nalish (180°
  burish), DPI (203 / 300), chap chekka, vertikal siljish, «Bitmapni teskari qilish».

### Oddiy printer va varaq shablonlari (A4 / A3)

- **Varaq shabloni** — kanvasi butun qog'oz (A4, A3, A5, A6, Letter, Legal yoki ixtiyoriy o'lcham). Ustiga bloklar
  («Mahsulot №» 1, 2, 3 …) qo'yiladi: bloklar soni = bir varaqqa nechta yorliq. «Umumiy» (№ 0) elementlar har varaqda
  takrorlanadi (sarlavha, sana, `{{page}}/{{pages}}`). «To'rga joylash», «Blok qo'shish», «Kesish belgilari».
- Godex'ga emas, **oddiy printerga** (Canon, Epson, HP — tizimdagi istalgani) yoki **PDF faylga** chiqadi:
  **Printer → «Oddiy printer (A4 / A3 varaqlar)»**: chiqish (Printer / PDF fayl), printer, sifat (DPI), «Sinov varag'i».
- Varaq rangli bo'lishi mumkin (element rangi, fon, blok foni); Godex etiketkalari qora-oq.
- Mahsulotlar, Kelganlar, Shtrixsiz tovarlar va Chop etish sahifalari varaq shablonini o'zi tushunadi: tovarlar
  bloklarni ketma-ket to'ldiradi, hammasi bitta ish.

### Printer sozlamalari (Godex)

| Sozlama | Ma'nosi |
|---|---|
| DPI | 203 (G500-U) yoki 300 — printernikiga mos bo'lsin |
| Qoralik | `^H` 0–19 |
| Tezlik | `^S` 2–7 |
| Chop usuli | Printer sozlamasi / Direct thermal / Thermal transfer |
| To'xtash pozitsiyasi, Chap chekka, Vertikal siljish | etiketka joyini surish (to'xtash pozitsiyasi -1 — yuborilmaydi) |
| Bitmap buyrug'i | `~G` (standart) yoki `Q` — printer `~G` ni qabul qilmasa |
| Bitmapni teskari qilish, Dizering, Threshold | rasm negativ chiqsa / kulrang rasmlar uchun |

Shablonning o'z qoraligi va tezligi bo'lsa (-1 emas), shu shablon uchun o'shalar ishlatiladi.

## Tarozilar

### Qanday ishlaydi

**Tarozi** sahifasida tarozilar ro'yxati, har biri ikki turdan biri:

| Turi | Qanday |
|---|---|
| **Fayl (Rongta)** | MXManager tovarlarni tarozi **yuklovchi dasturi** kuzatadigan papkaga fayl qilib yozadi; taroziga yuklovchi dastur yuboradi |
| **TM-A / TM-xA (tarmoq)** | MXManager tarmoqdagi taroziga o'z protokoli bilan (TCP 33581) PLU'larni to'g'ridan-to'g'ri yozadi |

Ikkalasi ham bitta katalogdan: backendda tovar, narx yoki aksiya o'zgarishi bilanoq (jonli kanal) faqat o'zgargan
tovarlar olinadi va tarozi fayli / tarozining o'zi yangilanadi. Zaxira sifatida har 5 daqiqada delta tekshiruv ham
bor. Bir nechta tarozi — bir nechta yozuv, hammasi bitta hisob bilan.

### Qaysi tovar taroziga tushadi (PLU)

- Faqat **tarozi sloti (PLU)** berilgan tovarlar. Slot 1C dan (`PRODUCT` / `PRICE` dagi `scale_plu`) yoki admin
  panel → tovar sahifasi → **«Tarozi sloti»** (1…65 535, kompaniya ichida noyob) bilan beriladi. Slotsiz tovar
  taroziga **tushmaydi**.
- «Qaysi tovarlar»: *Tortiladigan tovarlar* (standart; `is_weighted` yoki birligi kg / g), *PLU berilgan hamma
  tovarlar*, *Hamma tovarlar (PLU berilganlar)*.
- O'chirilgan va faol bo'lmagan tovarlar tushmaydi. Bir xil PLU ikki tovarda bo'lsa birinchisi qoladi.
- Narx — hisob filialining narxi (filial narxi bo'lmasa kompaniya narxi).

### Fayl orqali (Rongta va boshqa yuklovchi dasturlar)

1. «Tarozi qo'shish» → turi *Fayl (Rongta)* → nomi, **tarozi dasturi papkasi** («Tanlash…»), qaysi tovarlar, yoqilgan.
2. «Faylni hozir yozish» — faylni darhol yozadi; «Hozir yangilash» — katalogni olib fayllarni yozadi.
3. **Sozlamalar → Tarozi (texnik)**: ШТ / КГ tur kodlari (standart `10` / `20` — yuklovchi dastur sozlamasi bilan bir xil
   bo'lsin, 0 bilan boshlanmasin), fayl formati, «Nomlarni tozalab yozish», «Tarozi fayliga chegirmali narx».

| Format | Fayl | Ko'rinishi |
|---|---|---|
| **Tarozi.txt** (standart) | `Tarozi.txt` | nuqta-vergul, sarlavhasiz, 13 ustun: `3;BANAN kg;0;17000;0;0;0;20003;0;0;0;13.09.2026;20` — narx so'mda o'zgarishsiz, Code = tur kodi + 3 xonali PLU |
| **plu.csv** (eski) | `plu.csv` | `Col1,LFCode,Code,Narxi,Col5,Col6,Col7,Nomi` — narx **100 ga bo'lingan** (yuklovchi ×100 qiladi), Code = tur kodi + 4 xonali PLU |

- Nomlar tozalanadi: qo'shtirnoq, apostrof va bezak belgilari olib tashlanadi (`"Pepsi" 2L` → `Pepsi 2L`,
  `Bo'yin go'shti` → `Boyin goshti`).
- Fayl avval vaqtinchalik nom bilan yozilib keyin almashtiriladi — yuklovchi yarim faylni ko'rmaydi. Mazmun
  o'zgarmasa fayl qayta yozilmaydi. Windows'da yuklovchi faylni band qilib turgan bo'lsa bir necha marta qayta
  uriniladi; bo'lmasa «fayl yozilmadi: … band» xabari chiqadi va keyingi yangilanishda yana uriniladi.

### TM-A / TM-xA tarmoq tarozilari

1. «Tarozi qo'shish» → turi *TM-A / TM-xA (tarmoq)* → nomi, **IP manzil**, port (`33581`), etiketka formati
   (10–39; 0 — tarozining o'zi). Yoki «Tarmoqdan izlash» — shu tarmoqdagi tarozilar topiladi (UDP 33583/33584 va
   TCP 33581; tarozi yoqilgan va shu tarmoqda bo'lsin).
2. Kartadagi tugmalar: «Aloqani tekshirish» (nomi, proshivka, MAC, tarozidagi PLU soni), «Katalog yuborish» (faqat
   o'zgarganlar), «To'liq qayta yozish», «Etiketkalar» (tarozining etiketka formatlarini chizish, taroziga yuborish,
   tarozidan o'qish).
3. **TM-A sozlamalari (umumiy)**: «Katalog o'zgarganda avtomatik yuborish» (standart yoqilgan), «Dona tovarlar ham
   yuborilsin» (standart o'chiq — faqat tortiladigan tovarlar), «Katalogdan chiqqan tovar tarozidan o'chirilsin»
   (to'liq qayta yozish bilan), «Har sinxronda tarozi soati o'rnatilsin», shtrix format ID (vaznli 10, dona 11).

- PLU raqami **1…99 999** bo'lishi kerak (etiketka shtrix-kodiga 5 xona sig'adi); bundan kattasi yuborilmaydi.
- Tarozi etiketkasidagi shtrix-kod EAN-13: tur kodi (КГ / ШТ, 2 xona) + PLU (5 xona) + og'irlik yoki soni (5 xona).
- TM-A taroziga **ro'yxat narxi** yuboriladi (aksiya chegirmasi qo'llanmaydi) — fayl turidagi tarozidan farqi shu.

### Narx va chegirma tarozida

- **Fayl turi**: amal qilayotgan tovar chegirmasi bo'lsa faylga chegirmali narx yoziladi (Banan 100 000, −10% →
  90 000); aksiya boshlanishi / tugashi bilan fayl o'zi qayta yoziladi. O'chirish: Sozlamalar → Tarozi (texnik) →
  «Tarozi fayliga chegirmali narx».
- Tarozi faylida narx har doim **1 kg (1 dona)** narxida — tarozi o'zi tortib hisoblaydi.

## Kelganlar — kassadan etiketka so'rovlari

Kassa dasturida **omborchi** tovarlarni skanerlab yig'adi va **«Yuborish»** bosadi; ro'yxat backendga
(`POST /api/v1/label-requests/`) va MXManager **«Kelganlar»** sahifasiga keladi. Bu faqat chop etish ro'yxati:
qoldiq, sotuv, narxga ta'sir qilmaydi. Batafsil backend tomoni: `labels` qo'llanmasi (LABEL_REQUESTS.md).

- Ro'yxatlar MXManager hisobining **filiali** bo'yicha keladi. Jonli kanal bilan darhol, zaxira — har 2 daqiqada
  («Yangilash» — hozir). Yangi ro'yxat kelsa xabar chiqadi, yon panelda «Kelganlar (N)».
- **Chop etish**: so'rovni tanlang → istalgan shablon (etiketka yoki varaq) → nusxa rejimi *Soni bo'yicha* (dona tovar —
  yuborilgan soni, tarozi tovari — 1 ta) yoki *1 tadan*. Butun so'rov bitta ish bo'lib chiqadi, keyin backendda
  «chop etildi» deb belgilanadi (belgilanmasa — «Chop etildi deb belgilash»).
- **Kelishi bilan chop etish** — yoqilsa yangi so'rov tanlangan shablon bilan darhol chiqadi (bloklangan holatda ham).
- **Qayta ochish** — chop etilgan so'rovni yana «chop etilmagan» ga qaytaradi.
- Tovar lokal katalogdan **id → shtrix-kod → 1C kodi** bo'yicha topiladi (narx va boshqa kalitlar shundan); topilmasa
  kassada yuborilgan nomi, shtrix-kodi va kodi bilan chiqadi.

## Shtrixsiz tovarlar — 1C navbati

1C shtrix-kodi yo'q (yoki etiketkasi kerak) tovarlar kodlarini yuboradi: `POST /api/v1/sync/from-1c`,
`entity_type: "NO_BARCODE"` (1C qo'llanmasi 2.14). Backend bu ro'yxatni **bazaga yozmaydi** — vaqtinchalik navbat
(30 kun). MXManager uni oladi, har kodga backend tovar kartasini (nom, narx, shtrix-kodlar, birlik) qo'shib beradi va
olingani backenddan o'chadi.

- Ro'yxat hisob filiali bo'yicha (1C filial bermagan qatorlar hamma filialga — birinchi olgan MXManager chop etadi).
- Chapdan tovarlar tanlanadi, istalgan shablon, nusxa rejimi *1C soni bo'yicha* yoki *1 tadan*; «Chop etish» /
  «Hammasini chop etish» — bitta ish, chop etilgan qatorlar ro'yxatdan chiqadi (30 tadan ko'pida tasdiq).
- «Kelishi bilan chop etish», «Ro'yxatdan olib tashlash» (chop etmasdan), «Tozalash» (hammasini lokal o'chirish —
  backendda ular allaqachon yo'q, qayta kelmaydi).
- Tovar katalogda bo'lmasa «bazada yo'q — nomi bilan chop etiladi» (narx bo'sh).

## Tugayotganlar — kam qolgan tovarlar

Ro'yxatni backend hisoblaydi (`GET /api/v1/low-stock/`, batafsil — `low-stock` qo'llanmasi): qoldiq **chegaraga teng
yoki kam** — «kam qoldi», **0 va kam** — «tugagan». Chegara: tovarning o'z «Minimal qoldig'i», bo'lmasa filialning
umumiy chegarasi (dona / kg; o'rnatilmagan bo'lsa 5 va 2).

- Ko'rinishlar: Kam qolganlar · Tugaganlar · Sotilayotganlar · Barcha tovarlar; qidiruv (nom, 1C kodi, shtrix-kod).
  Har qatorda «qoldiq / chegara», kunlik sotuv, «~N kunga yetadi».
- **Chegaralar**: «Umumiy chegarani saqlash» (filialdagi hamma MXManager va kassalar uchun bitta) va tanlangan
  tovar chegarasi («Saqlash» / «Umumiyga qaytarish») — backendga yoziladi.
- **Windows xabari** — tovar chegaraga yetsa yoki tugasa, har tovar uchun bir marta (to'ldirilib yana kamaysa — yana).
  «Fonda tekshirib turish» — qoldiq o'zgarishi bilan (jonli kanal, 30 soniyada bir martadan ko'p emas) va har N daqiqada.
- Ombor (standart — filialning asosiy ombori), sotuv davri (kun), **Excel** — ko'rinib turgan ro'yxat.

## Yaroqlilik — muddati o'tayotgan tovarlar

Ro'yxatni backend beradi (`GET /api/v1/expiring/`). Sanalar backendda yoziladi — 1C `SHELF_LIFE` yoki admin panel
tovar kartasi; MXManager ularni o'zgartirmaydi.

- Ko'rinishlar: Muddati o'tganlar · Tugayotganlar («Tugaydi» oralig'i, standart 7 kun) · Sanasi borlar; qidiruv.
- Qator belgisi: «muddati o'tgan», «bugun tugaydi», «N kun»; ishlab chiqarilgan sana ham ko'rinadi.
- Windows xabari (har tovar va holat uchun bir marta), fonda tekshirish (standart har 60 daqiqada; tovar o'zgarsa
  tezroq), ro'yxatni **CSV** faylga saqlash.
- Shu ro'yxat etiketkadagi `{{expiry_date}}`, `{{days_left}}` kalitlarining manbai ham.

## Hisobotlar

Do'kon nimani sotayotgani, nimani ushlab turgani va qachon sotayotgani. Ko'pchiligi serverning tahlilidan
(`/api/v1/analytics/*`, faqat o'qish, **hisobning o'z filiali**); narx hisobotlari — lokal katalogdan.

| Guruh | Hisobotlar |
|---|---|
| Sotuvlar | Umumiy ko'rsatkichlar (oldingi davrga nisbatan), Eng ko'p / Eng kam sotilganlar, Sotilmayotganlar |
| Narxlar | Eng qimmat / Eng arzon |
| Qoldiqlar | Eng ko'p / Eng kam qoldiqlilar, Tez tugaydiganlar, Tugaganlar, Sotilmayotgan qoldiqlar |
| Mavsumiylik | Hafta kunlari, Oylar, Yillar, Soatlar, Kunlar — butun do'kon yoki bitta tovar |
| Tavsiyalar | Olib kelish tavsiyalari — keyingi kunlarda nima tugaydi, qancha olib kelish kerak |

Davr: 7 / 30 / 90 kun, 1 yil yoki ikki sana; qator soni 10–500; jadval istalgan ustun bo'yicha tartiblanadi;
**Excel** — ko'rinib turgan jadval. Eski server bo'lsa «Server bu hisobni hisobotlarga qo'ymadi» deb chiqadi.

## Telegram bot

MXManager ichida ishlaydigan bot — omborchi telefonida qoldiqni kuzatadi.

1. Telegram'da **@BotFather** → `/newbot` → token.
2. **Sozlamalar → Telegram bot**: «Bot yoqilgan», token, «Tekshirish» (bot nomi chiqadi).
3. Omborchi botga **/start** → **login** → **parol** (MXManager / backend hisobi; parol xabari chatdan o'chiriladi;
   5 marta xato — 10 daqiqa kutish).
4. Tugmalar: **Minusga sotilayotganlar**, **Kam qolganlar**, **Tugaganlar**, **Chiqish**.

O'zi keladigan xabarlar: **Minusga sotildi** — kassa sotuvi qoldiqni 0 dan pastga tushirsa darhol (chek, kassir,
tovar, qoldiq oldin → keyin) va **Tugayotganlar** xabari. Ikkalasini sozlamada o'chirish mumkin. Bot faqat MXManager
ishlab turganda ishlaydi (fon rejimida ham); server, webhook, tashqi IP kerak emas. Guruhlar e'tiborga olinmaydi.

## Jonli yangilanish (realtime)

Kirishdan keyin MXManager backendning jonli kanaliga ulanadi (`wss://…/api/v1/realtime/ws`). Hodisa kelganda:

| Hodisa | Nima bo'ladi |
|---|---|
| `changed` (tovar, narx, shtrix-kod, qoldiq, aksiya) | ~0,7 s ichida katalog delta-sinxroni → tarozilar, Mahsulotlar, aksiyalar; qoldiq / tovar bo'lsa Tugayotganlar, tovar bo'lsa Yaroqlilik ham |
| `catalog_reset` | katalog to'liq qayta yuklanadi |
| `branch_setting` (`low_stock`) | Tugayotganlar qayta olinadi |
| `label_request` | Kelganlar sinxroni (avtomatik chop etish bilan) |
| `no_barcode` | Shtrixsiz tovarlar sinxroni |
| `negative_sale` | Telegram botga «Minusga sotildi» |

Uzilsa 1→30 s oralig'ida qayta ulanadi va qayta ulangach hamma manbani bir marta tortadi (uzilishdagi o'zgarish
yo'qolmaydi). WebSocket 3 marta ketma-ket o'tmasa (proksi, firewall) 60 s davomida har 3 soniyada
`GET /realtime/events?since=` bilan so'raydi. Holat — yon paneldagi «Jonli» nuqtasi; o'chirish — Sozlamalar → Tarozi
(texnik) → «Jonli yangilanish (WebSocket)». Vaqt bo'yicha yangilash zaxira bo'lib qoladi.

## Lokal HTTP API (shu kompyuterdagi)

Boshqa dasturlar (kassa, 1C, Excel, skript) MXManager orqali etiketka chop etishi uchun. Standart manzil
`http://127.0.0.1:8580` (faqat shu kompyuter; tarmoqdan kirish uchun Sozlamalar → HTTP API → manzil `0.0.0.0`).
API kalit sozlansa `X-Api-Key` sarlavhasi (yoki `?api_key=`) kerak. Brauzerda `http://127.0.0.1:8580/` — qisqa
yo'riqnoma sahifasi.

| Yo'l | Nima |
|---|---|
| `GET /api/health` | xizmat holati (versiya, printer, printer turi, navbat) |
| `GET /api/printer`, `/api/printers`, `/api/page-printer` | printer holati, topilgan qurilmalar, oddiy printer |
| `GET/POST/PUT/DELETE /api/templates[/{id}]`, `…/preview`, `…/pdf` | shablonlar, PNG ko'rinish, varaq → PDF |
| `POST /api/print`, `/api/print/batch`, `/api/print/raw`, `/api/print/image` | shablon bo'yicha, bir nechta, tayyor EZPL / TSPL, rasm |
| `GET /api/products?q=`, `/api/products/{id yoki shtrix-kod yoki kod}` | lokal katalogdan tovar va uning kalitlari |
| `POST /api/print/product`, `/api/print/products` | tovar etiketkasi: `{"product": "4780012345678", "template": "...", "copies": 1}` |
| `GET /api/scale/status`, `POST /api/scale/sync`, `/api/scale/export`, `GET /api/scale/preview` | tarozi |
| `GET /api/inbox`, `POST /api/inbox/sync`, `/api/inbox/{id}/print`, `/printed`, `/reopen` | Kelganlar |
| `GET /api/nobarcode`, `POST /api/nobarcode/sync`, `/print`, `/remove` | Shtrixsiz tovarlar |
| `GET /api/jobs[/{id}]` | chop etish ishlari tarixi |

Shablon `{id}` o'rniga nomi ham ishlaydi. Xato: `{"ok": false, "error": "..."}` (400, 401, 404, 503).

## Sozlamalar

| Bo'lim | Nima bor |
|---|---|
| Umumiy | til (o'zbek / ingliz), mavzu (yorug' / qorong'i), standart chop rejimi (EZPL / Bitmap), bloklash |
| Fon rejimi | avtozagruzka, treyga yashirish, yopilganda fonda ishlash |
| HTTP API server | yoqish, manzil, port, API kalit |
| Tarozi (texnik) | ШТ / КГ tur kodlari, fayl formati, nomlarni tozalash, chegirmali narx, jonli yangilanish, «Katalogni to'liq qayta yuklash», «Lokal katalogni tozalash» |
| Telegram bot | yoqish, token, xabarlar, «Hamma chatlarni chiqarish» |
| Yangilanish | joriy versiya, «Tekshirish», «Yuklab olib o'rnatish» |
| Ma'lumotlar papkasi | papka manzili, «Papkani ochish» |

## Muammolar va yechimlar

#### Printer hech narsa chiqarmayapti

1. Yon paneldagi printer nuqtasi va **Printer** sahifasi: printer tanlanganmi, **Printer turi** to'g'rimi (Godex —
   EZPL, Xprinter / TSC — TSPL). Godex tanlangan bo'lsa Xprinter chiqarmaydi va aksincha.
2. Windows: printer drayveri o'rnatilgan va *Tizim printeri* ro'yxatidan aynan shu printer tanlangan bo'lsin.
3. «Sinov etiketkasi» bosing. USB / tarmoqda «Holatni tekshirish»: `01` lenta tugagan, `02` tiqilgan, `04` kallak
   ochiq, `20` pauza.
4. Godex Bitmap rejimida chiqmasa: Printer → Qo'shimcha → «Bitmap buyrug'i» → `Q`; yoki EZPL rejimini sinang.
5. Xprinter: printer **etiketka rejimida** bo'lsin (chek rejimida emas), bo'shliq sensori kalibrlangan bo'lsin.
6. Chop etish sahifasidagi «So'nggi ishlar» da ish holati (Navbatda / Chop etilmoqda / Tayyor / Xato) va xato matni.

#### Etiketka o'lchami yoki joyi noto'g'ri, lenta o'tib ketyapti

- Shablonning eni, bo'yi va **oraliq (gap)** lentadagi etiketkaga mos bo'lsin (muharrir → etiketka sozlamalari).
- **Yoniga** yo'nalishda eni va uzunligi almashadi — 58 × 40 yoniga chiqsa eni 40 mm lenta kerak.
- DPI printernikiga mos bo'lsin (G500-U — 203). Siljish: Chap chekka, Vertikal siljish, To'xtash pozitsiyasi.
- Xprinter bir necha yorliq o'tib ketsa — sensor kalibrlanmagan yoki noto'g'ri sensor tanlangan. XP-365B 80 mm dan
  keng etiketkani sig'dirmaydi.

#### Rasm negativ yoki matn teskari chiqyapti

Hammasi negativ (qora fon) — «Bitmapni teskari qilish». Xprinter'da matn teskari — Yo'nalish (DIRECTION) ni
almashtiring. Chiroyli shrift EZPL rejimida chiqmaydi — Bitmap rejimini tanlang.

#### Etiketkada tovar ma'lumoti o'rniga namuna matn, hamma etiketka bir xil

Shablondagi `{{…}}` nomlari kalitlar ro'yxatida yo'q — Mahsulotlar sahifasi «Shablon qiymati qoladi: …» deb yozadi.
Nomni ro'yxatdagisiga almashtiring (`{{name}}`, `{{narx}}`, `{{shtrix}}` …). Qo'lda yozilgan Chop etish sahifasidan
chiqarilgan etiketka tovardan to'lmaydi — tovarni Mahsulotlar sahifasidan tanlang.

#### Narx noto'g'ri yoki chegirma chiqmayapti

- Narx — MXManager hisobining **filiali** narxi (filial narxi bo'lmasa kompaniya narxi). Boshqa filial narxi kerak
  bo'lsa — o'sha filial hisobi bilan kiring.
- Narxni faqat amal qilayotgan **tovarga chegirma** o'zgartiradi; 2+1, savat, to'plam aksiyalari faqat `{{promo_badge}}`
  kabi kalitlarda ko'rinadi. Aksiya sanasi, hafta kuni va soatiga qarang.
- Backendda o'zgargan narx kelmasa: «Jonli» nuqtasi, Profil → «Katalogni hozir yangilash».

#### Tarozi narx olmayapti (fayl turidagi tarozi)

1. Tovarga **tarozi sloti (PLU)** berilganmi — admin panel tovar sahifasi «Tarozi sloti» yoki 1C `scale_plu`.
   Slotsiz tovar faylga tushmaydi.
2. Tarozi yozuvi yoqilganmi, **papka** tanlanganmi va bu yuklovchi dastur kuzatadigan papkami («Papkani ochish»).
3. «Qaysi tovarlar» — standart faqat tortiladigan tovarlar; dona tovar kerak bo'lsa «PLU berilgan hamma tovarlar».
4. Fayl formati yuklovchi dasturnikiga mos (Tarozi.txt yoki plu.csv), ШТ / КГ tur kodlari yuklovchi sozlamasidagi bilan
   bir xil (standart 10 / 20).
5. Xato «fayl yozilmadi: … band» — yuklovchi faylni ochib turibdi; keyingi yangilanishda yana yoziladi.
6. «Faylni hozir yozish», so'ng yuklovchi dasturda import. Tarozi sahifasidagi xato matni va hisob holatiga qarang.

#### TM-A tarozi narx olmayapti

- IP manzil va port (`33581`) to'g'ri, tarozi yoqilgan va shu tarmoqda — «Aloqani tekshirish» yoki «Tarmoqdan izlash».
- PLU 1…99 999 oralig'ida bo'lsin; dona tovarlar faqat «Dona tovarlar ham yuborilsin» yoqilganda ketadi.
- «To'liq qayta yozish» — hamma PLU qayta yoziladi. TM-A ga ro'yxat narxi ketadi (chegirma qo'llanmaydi).

#### Tovar rasmi chiqmayapti

- Rasm admin panelda tovarga yuklangan bo'lishi kerak. Etiketkada rasm elementining **Rasm manbai** — «Tovar rasmi
  (katalogdan)».
- Rasm faqat MXManager kirgan serverdan olinadi va diskda saqlanadi; internet yo'q bo'lsa 30 soniya kutib qayta
  uriniladi, rasmi yuklanmagan etiketkada joy bo'sh chiqadi.
- Termal printerda rasm oq-qora: rasm elementida «dither» odatda yaxshiroq chiqadi.

#### Tovar ro'yxatda ko'rinmayapti

- Ro'yxat ko'pi bilan 300 qator ko'rsatadi — qidiruvni aniqlashtiring. Filtr «Qoldiqda bor / Tugagan» yoqilmaganini
  tekshiring.
- O'chirilgan yoki faol bo'lmagan tovar ko'rinmaydi. Katalog hisob filiali bo'yicha keladi.
- Profil → «Katalogni hozir yangilash»; bo'lmasa Sozlamalar → Tarozi (texnik) → «Katalogni to'liq qayta yuklash».

#### Kelganlar / Shtrixsiz tovarlar kelmayapti

- MXManager hisobi va kassa (yoki 1C yuborgan filial) bir xil **filialdami**.
- «Jonli» nuqtasi yashilmi; «Yangilash» tugmasi. Avtomatik yangilash o'chirilmaganini tekshiring.
- Shtrixsiz tovarlarni boshqa filialning MXManager'i olib ketgan bo'lishi mumkin (1C filial bermagan qatorlar).

#### Oyna qotyapti, katalog katta

Dasturning so'nggi versiyasini o'rnating (Sozlamalar → Yangilanish): ro'yxat faqat o'zgarish bo'lganda qayta
chiziladi (oddiy sotuvdan keyin faqat qoldiq raqami yangilanadi), 40 tadan ko'p etiketka fonda tayyorlanadi, rasmlar
fonda yuklanadi. Juda ko'p tovar chop etilganda holat qatorida «tayyorlanmoqda…» yozuvi — kuting.

#### Kirish xatosi, «HTTP 401»

Login yoki parol noto'g'ri (yoki serverda o'zgartirilgan). «HTTP 429» — juda ko'p urinish, bir daqiqadan keyin.
«Serverga ulanib bo'lmadi» — internet yo'q; avval tasdiqlangan hisob bilan oflayn kirish mumkin. Hisobotlarda
«Server bu hisobni hisobotlarga qo'ymadi» — server eski yoki hisob roli tahlilga ruxsatsiz.

## Backend bilan aloqa (dasturchilar uchun)

MXManager stdlib HTTP mijozi bilan ishlaydi: har so'rovda `Authorization: Bearer <access>`; 401 kelsa avval
refresh-token, keyin saqlangan login/parol bilan qayta kirib, so'rovni bir marta takrorlaydi. Xato matni
javobdagi `detail` / `message` / `error` dan olinib foydalanuvchiga ko'rsatiladi. Quyidagilar **MXManager
kontrakti** — shakli, nomlari va ma'nosi o'zgartirilmasin (yangi ixtiyoriy maydon qo'shish mumkin).

### Endpointlar

| Endpoint | MXManager nima uchun | O'zgarmasin |
|---|---|---|
| `POST /api/v1/authentication/login` | kirish, Telegram bot logini | tana `{"email": <login>, "password"}`; javob `access_token`, `refresh_token` |
| `POST /api/v1/authentication/refresh-token` | token yangilash | `{"refresh_token"}` → `access_token`, `refresh_token` |
| `GET /api/v1/authentication/profile` | Profil, filial | `id`, `username`, `email`, `first_name`, `last_name`, `phone_number`, `user_type`, `branch_id`, `branch_rel.name`, `company_rel.name` |
| `GET /api/v1/sync/catalog` | katalog, tarozi, etiketka | `limit=1000`, keyset `after_id`, delta `updated_after`; javob `products`, `promotions`, `stocks`, `has_more.products` / `has_more.stocks`, `last_id.products`, `server_time`, `catalog_epoch` |
| `GET /api/v1/products/categories` | `{{category}}`, `{{category_path}}` | `skip` / `limit=5000`, JSON massiv; `id`, `name`, `parent_id`, `deleted_at` |
| `GET /api/v1/products/brands` | `{{brand}}` | `skip` / `limit=5000`; `id`, `name`, `deleted_at` |
| `GET /api/v1/warehouses/stocks` | `{{stock}}`, qoldiq nishoni | `skip` / `limit=5000`, `date_from`; `product_id`, `warehouse_id`, `quantity`, `deleted_at`; id bo'yicha tartib |
| `GET /api/v1/expiring/` | Yaroqlilik, `{{expiry_date}}` | `scope=all`, `days`, `limit=10000`; `items[]`: `product_id`, `name`, `external_id`, `barcodes`, `production_date`, `end_date`, `days_left`, `status` (`expired` / `soon` / `ok`) |
| `GET /api/v1/label-requests/` | Kelganlar | `status=ALL`, `since`, `after_id`, `limit=200`; `requests[]`, `server_time`, `has_more`, `last_id`; qator `product_id`, `barcode`, `product_external_id`, `name`, `quantity`, `weight_grams` |
| `POST /api/v1/label-requests/{id}/printed`, `…/reopen` | chop etildi / qayta ochish | idempotent |
| `GET /api/v1/sync/no-barcode` | Shtrixsiz tovarlar | `items[]`: `id`, `external_id`, `quantity`, `name`, `document_id`, `branch_id`, `created_at`, `product` (katalog qatori shaklida) |
| `POST /api/v1/sync/no-barcode/ack` | olinganlarni tasdiqlash | `{"ids": [...]}` → `removed`, `pending`; takror ack zararsiz |
| `GET /api/v1/low-stock/` (+ `export.xlsx`) | Tugayotganlar, Telegram | `scope`, `days`, `warehouse_id`, `only_selling`, `q`; `items[]`: `product_id`, `name`, `external_id`, `barcode`, `category`, `unit`, `quantity`, `threshold`, `threshold_source`, `status` (`low` / `out`), `sold`, `avg_daily`, `days_left` |
| `GET` / `PUT /api/v1/low-stock/thresholds` | umumiy chegara | `{"piece", "weight"}` |
| `PUT /api/v1/low-stock/min-stock` | tovar chegarasi | `{"items": [{"product_id", "min_stock"}]}` (son yoki `null` — umumiyga qaytish) → `not_found` |
| `GET /api/v1/analytics/overview`, `/products`, `/seasonality`, `/stock`, `/recommendations` | Hisobotlar | WAREHOUSE hisobi o'z filiali bo'yicha so'ray olsin; `group=year` |
| `WSS /api/v1/realtime/ws?token=` | jonli kanal | `hello`, `ping` / `pong`, hodisalar (pastda), 4401 — token eskirgan |
| `GET /api/v1/realtime/events?since=&limit=200` | so'rov rejimi | `cursor`, `events` |
| `GET /api/v1/app/version?app=godex` | yangilanish | `version`, `url` (yuklab olish), `notes`, `mandatory`; 404 — reliz yo'q; kalit **`godex`** |
| `…/products/{id}/image?size=thumb&v=…` va galereya manzillari | tovar rasmi | public (token yo'q); rasm almashsa manzil (`v=`) o'zgarsin |
| `POST /api/v1/mxmanager/checkin` | **o'zini ro'yxatga olish** (ixtiyoriy, yangi) | tana: `device_uuid`, `name`, `url`, `api_key`, `branch_id`, `version`, `platform` — hammasi ixtiyoriy; javob `device_id`, `name`, `url`, `company`, `branch`, `auto`. Kompaniya token ichidan, filial hisobdan; qurilma admin panelning «MX Manager» sahifasida ko'rinadi |

### Jonli kanal — panel dasturni to'g'ridan-to'g'ri boshqaradi (2026-12-10)

Dastur ishga tushganda serverga **o'zi chiqib** WebSocket ochadi:
`wss://<server>/api/v1/mxmanager/ws?token=<access>&device=<uuid>&name=<kompyuter>&version=<v>&platform=<os>`.
Admin panel `/retail-admin/mxmanager` dagi har amalni shu kanal orqali yuboradi:
server → `{"id","method","path","params","body"}`, dastur o'z lokal API'sida bajarib
`{"id","status","json" | "raw_b64","content_type"}` qaytaradi. Natijada **qurilmaning manzili
umuman kerak emas** — do'kon tarmog'i (NAT) orqasidan ham hamma bo'lim ishlaydi: shablonlar va
rasmlari, chop etish, mahsulotlar, kelganlar, shtrixsiz tovarlar, sozlamalar.

- Uzilsa dastur o'zi qayta ulanadi (`tunnel.interval_s`, standart 20 s); token eskirsa
  (`401/403`) avval yangilab oladi.
- `settings.tunnel.device_uuid` — qurilmaning doimiy id si (birinchi ishga tushishda yaratiladi);
  qurilma panelda shu bilan ko'rinadi.
- Kanal ishlamasa (masalan eski versiya), panel qurilma manziliga (`http://…:8580`) urinadi,
  u ham bo'lmasa — brauzer to'g'ridan-to'g'ri `http://127.0.0.1:8580` ga uradi (panel dastur
  turgan kompyuterda ochilgan bo'lsa).

### Panel: qurilmalar sahifasi va dastur ekrani (2026-12-13)

- **Sidebar → MX Manager** alohida **tanlash sahifasini** ochadi: qurilma kartalari (onlayn/oflayn,
  kompaniya · filial, versiya, oxirgi aloqa), «Kirish», qo‘lda qo‘shish. Yangi qurilma o‘zi
  qo‘shilsa — 12 soniyada ko‘rinadi.
- **Qurilma kartasi bosilganda** admin menyusi va yuqori qatori yashiriladi — dasturning o‘z
  ekrani ochiladi: tepada logo, kompaniya/filial, qurilma almashtirgich, «Jonli kanal / HTTP zaxira»,
  versiya va «← Qurilmalar»; chapda guruhlangan bo‘limlar (Ish · Kuzatuv · Sozlash) va pastda
  printer/navbat/tarozi holati.
- Bo‘limlar dasturdagidek: Shablonlar, Chop etish, Mahsulotlar, Kelganlar, Shtrixsiz tovarlar,
  Tugayotganlar, Yaroqlilik, Hisobotlar, Printer, Tarozi, Profil, Navbat, Sozlamalar.
- **Chop etish** 5 rejimda: shablon (o‘zgaruvchilar + aniq ko‘rinish), tovar, partiya (qidiruv yoki
  hammasi), EZPL buyruqlari va rasm. Nusxa, rejim (avto/EZPL/Bitmap) va yo‘nalish tanlanadi.
- **Hisobotlar** serverda hisoblanadi: umumiy ko‘rsatkichlar, tovarlar, mavsumiylik, qoldiq va
  olib kelish tavsiyalari — har biri Excel’ga chiqadi. **Yaroqlilik** va **Tugayotganlar** ham
  serverdan (qurilma o‘chiq bo‘lsa ham) va Excel bilan.
- **Printer** tabi holat, topilgan qurilmalar, varaq printeri va sinov cheklarini ko‘rsatadi;
  transport/chuqurlik kabi apparat sozlamalari dasturning o‘zida qoladi.
- **Profil** qurilma ma’lumotlari va dasturga kirgan hisobni ko‘rsatadi (`GET /api/profile` —
  parol/token qaytmaydi); panel foydalanuvchisi ham shu yerda.

### Shablon muharriri — paneldan (2026-12-13)

«Shablonlar» tabida shablon **paneldan tahrirlanadi** — dasturning o'z muharririni ochish shart
emas, qurilma boshqa tarmoqda bo'lsa ham ishlaydi (jonli kanal).

- «Yangi shablon», har kartada «Tahrirlash» · «Nusxa» · «O'chirish»; tahrirlash dasturning
  JSON modeli bilan (`GET /api/templates/{id}`, `POST /api/templates`, `PUT`/`DELETE
  /api/templates/{id}`).
- Canvas — millimetrda: elementni sudrab ko'chirish, burchagidan o'lchash, zoom; qo'shish
  (matn, narx, shtrix-kod, QR, chiziq, ramka, rasm, EZPL), o'chirish, nusxa, tartib, ko'rinish,
  qulf. Har tur o'z xossalari: shrift va o'lcham, tekislash, sig'masa nima bo'lsin, rang/fon,
  narxda valyuta va minglik ajratgich, shtrix/QR turi, rasm (tovar rasmi yoki fayl), shart
  (`when`) va varaqda blok raqami.
- **Pog'onali narx** ko'rinishi ham shu yerda: miqdor↔narx ajratgichi, narx yonidagi so'z,
  pog'onalar orasidagi matn (`tier_sep` / `tier_currency` / `tier_gap`).
- «Aniq ko'rinish» — dasturning **haqiqiy** PNG si (namuna tovar ma'lumotlari bilan); «JSON» —
  to'liq model (nusxalash/qo'llash). Saqlashdan oldin nom kerak; saqlanmagan o'zgarish bo'lsa
  tab almashtirishda tasdiq so'raladi. `ro` huquqida muharrir faqat ko'rsatadi.
- Shablon kartasida **Yuklab olish** (JSON), varaq shabloni uchun **PDF**, ro'yxat tepasida
  **Import (JSON)** — dasturning import/eksporti bilan bir xil model.

### Muharrir — to‘liq xossalar va kalitlar (2026-12-14)

- Elementning **barcha** xossalari dasturdagi kabi: joylashuv/o‘lcham, burilish, qulf/ko‘rinish, shart,
  etiketkaga nisbatan tekislash, uslub nusxalash/qo‘yish; matn (shrift, o‘lcham, qalinlik, overflow,
  oraliqlar, kontur/ramka, harf holati, EZPL), narx (valyuta, oxirgi 3 xona, ajratgich, kasr), shtrix/QR,
  chiziq/ramka, rasm (manba, fit, aks, mono, chegara), EZPL; varaqda ranglar.
- **«Kalitlar (ma’lumotlar)»**: qidiruv + kalitlar ro‘yxati; bosilganda oxirgi matn/narx/shtrix/QR maydoniga
  `{{kalit}}` qo‘shiladi. Kalitlar `GET /api/variables` dan (MXManager), zaxira — `static/mxmanager/variables.json`.
- **Shablon sozlamalari**: etiketka/varaq, o‘lcham, qog‘oz preseti/yo‘nalish, chekkalar, bloklar to‘ri,
  kesish belgilari, varaq ranglari/DPI, narx miqdori (g/kg/dona + yaxlitlash), o‘zgaruvchilar va standart qiymatlari.
- Varaq bloklari: «+ Blok», «To‘rga joylash», «Dizaynni bloklarga qo‘yish» —
  `POST /api/templates/{id}/blocks/…` (yangi reliz).
- **Dastur sozlamalari** «Sozlamalar» tabida: printer, varaq printeri, tarozi texnik va umumiy sozlamalar
  (`GET/PUT /api/settings`; parol/token qaytmaydi). Bu yangi MXManager relizini talab qiladi.

### AI etiketka yordamchisi — faqat shablon (2026-12-14)

- Muharrirning o‘ng panelida **ikki tab**: «Shablon sozlamalari» va **«AI yordamchi»**. AI tanlansa faqat chat
  ko‘rinadi; «Shablon sozlamalari»ga qaytilsa barcha eski asboblar joyida — qo‘lda tahrirlash, saqlash, chop etish.
- Chat oddiy o‘zbek tilida: «58×40 narx etiketkasi yarat: nom, narx va shtrix-kod», «Faqat nom va narx qolsin»,
  «Narxni kattaroq qil», «A4 varaq shabloni qil». AI tayyor shablonni taklif qiladi, «Qo‘llash» bosilguncha
  shablon **o‘zgarmaydi**; bekor qilsa hech narsa yo‘qolmaydi.
- AI **faqat shu etiketka shablonini** o‘zgartiradi — boshqa tizim ma’lumotlariga, sotuvga, tovarlarga tegmaydi.
  Natija serverda tekshiriladi (element turlari, o‘lchamlar, id, rasmlar saqlanadi). AI yangi elementga o‘zi rasm
  yo‘li yoki base64 qo‘sha olmaydi — rasm faqat avvalgi shu `id` li elementdan qaytadi. Saqlash baribir foydalanuvchida.
- **Chat tarixi eslab qolinadi** — har shablon (qurilma + shablon) uchun oldingi xabarlar brauzerda saqlanadi
  va yangi so‘rovda provayderga yuboriladi («yuqoridagi», «o‘sha», «tiers» kabi gaplar o‘sha xabarlarga ishonadi).
  «Tarixni tozalash» tugmasi bor; yangi shablon saqlanganda tarix yangi shablon kalitiga ko‘chadi.
- AI **barcha imkoniyatlarni biladi**: 95 ta kalit, barcha element turlari va xossalari, shablon/varaq sozlamalari,
  dizayn qoidalari. Aniq buyruq berilsa ozgina savol bilan cho‘zmaydi — bir marta majburan bajarishga urinadi.
- **Pog‘onali narx (tiers)**: «→ o‘rniga +» deyilsa AI matnni emas, o‘sha matn elementidagi `tier_sep` ni `+` qiladi
  (`tier_currency`, `tier_gap` ham shu yerda). `tiers_text`, `tiers_lines`, `tierN_line` — haqiqiy kalitlar.
- **Jonli skaner animatsiyasi**: AI o‘ylayotganda etiketka ustidan yorqin **skaner nuri** o‘tadi, to‘r va burchak
  ramkalari ko‘rinadi, 4 kursor harakatlanadi. Taklif kelganda o‘zgargan, yangi va olib tashlangan elementlar ustida
  yorliqli belgilar paydo bo‘ladi, 3 kursor ularga uchadi. `prefers-reduced-motion`da harakatlar o‘chadi.
- **Natija darhol kanvasda**: AI shablonni qaytarishi bilan yangi ko‘rinish chiziladi (saqlanmaydi). Karta:
  «Qoldirish», «Bekor qilish», «Avval / Keyin». «Bekor qilish» — avvalgi holatga qaytaradi.
- **Avval / Keyin taqqoslash**: toolbar'dagi «Avval / Keyin» yoki kartadagi tugma **to‘liq ekranda** jonli
  split-slider ochadi — chapda avvalgi, o‘ngda AI natijasi; chiziqni yoki slayderni surib farqni ko‘rish mumkin
  (fon bosilsa yoki Esc bosilsa yopiladi). «↶ AI o‘zgarishi» tugmasi har qanday paytda bir qadam oldingi holatni
  qaytaradi (saqlash baribir foydalanuvchida).
- **Ishonchlilik**: vosita chaqiruvini qo‘llamaydigan model bo‘lsa ham server matndagi JSON orqali shablonni oladi
  (vosita → undash → faqat-JSON). AI ko‘rinadigan o‘zgarish kirita olmasa, «Qo‘llash» kartasi chiqmaydi —
  sabab va aniqroq so‘rov maslahati ko‘rsatiladi.
- Kompaniyaning AI provayderi ishlatiladi (`MX Agent → Provayderlar`); limitlar va sarf hisobi amal qiladi.
  Omborchi roli ham foydalanadi.

### Tarozi va navbat — paneldan (2026-12-13)

- **«Tarozi»** tabi: profil holati (tovar/aksiya soni, oxirgi sinxron, xato), har profil (fayl / TM-A)
  va qatorlar soni, jurnal. «Sinxronlash» katalogni fonda yangilaydi (`POST /api/scale/sync`,
  `wait: false`), «Faylga eksport» tarozi faylini yozadi (`POST /api/scale/export`). Yozish faqat
  yozuv huquqi bo'lganda.
- **«Navbat»** tabi: chop etish ishlari (`GET /api/jobs`) — vaqt, tur, shablon, nusxa, holat,
  xatosi va transport. Faqat o'qish: dasturda ishni bekor qilish yo'li yo'q.

### O'zini ro'yxatga olish (admin panel «MX Manager» sahifasi)

Dastur o'rnatilgach admin panelning `/retail-admin/mxmanager` sahifasida **o'zi ko'rinadi**: server MXManager
so'rovlarini `User-Agent: MXManager-…` bo'yicha taniydi, kompaniyani token ichidan, filialni esa kirgan
**Omborchi hisobidan** oladi (egasi hech narsa yozmaydi). Manzil faqat ichki tarmoq IP sidan taxmin qilinadi;
dastur o'z manzilini aniq aytmoqchi bo'lsa (VPN, boshqa tarmoq) — `POST /api/v1/mxmanager/checkin`.
Bu qo'shimcha, kontrakt emas: yubormasa ham qurilma ro'yxatda paydo bo'ladi.

### `/sync/catalog` tovar qatori

| Maydon | Nima uchun |
|---|---|
| `id`, `name`, `deleted_at`, `is_active` | ro'yxat; deltada `deleted_at` / `is_active: false` — tovar lokal katalogdan olib tashlanadi |
| `unit`, `is_weighted` | birlik, tarozi tovari (kg / g birligi ham tarozi deb olinadi) |
| `external_id`, `sku`, `barcodes[].barcode`, `mxik_code`, `gtin` | kodlar, shtrix-kod, qidiruv, Kelganlar bo'yicha topish |
| `prices[]`: `branch_id`, `price`, `currency`, `scale_plu` | narx (filial qatori birinchi, bo'lmasa kompaniya qatori), tarozi PLU |
| `category_id`, `brand_id` | kategoriya / brend nomi (yuqoridagi ro'yxatlardan); yangi id uchraganda ro'yxatlar qayta o'qiladi |
| `vat_rate`, `package_code`, `labels` | QQS, qadoq kodi, yorliqlar (`labels` — satrlar massivi yoki `null`) |
| `thumb_url`, `image_url` | asosiy rasm (kichik / katta) — `{{image_url}}`, `{{image_large_url}}`, kartalar |
| `images` | galereya — faqat bir nechta rasmli tovarda `[{image_url, thumb_url}, …]`, birinchisi asosiy; qolganida `null` |
| `min_stock` | qoldiq nishoni (kam qoldi) |

Sahifadagi `stocks` (`product_id`, `warehouse_id`, `quantity`) — deltada aynan o'zgargan qatorlar; `has_more.stocks`
bo'lsa MXManager `GET /warehouses/stocks?date_from=<server_time>` ni o'qiydi. `promotions` qatori: `id`, `name`,
`kind`, `scope`, `products`, `categories`, `discount_type`, `value`, `max_discount`, `get_discount_percent`, `min_qty`,
`min_amount`, `customer_only`, `priority`, `rule_text`, `start_date`, `end_date`, `days_of_week`, `time_from`,
`time_to`, `is_active`, `deleted_at` — narx hisobi kassa qoidasi bilan bir xil bo'lishi uchun.

### Yana nimalarga tayanadi

- **`skip` / `limit` ro'yxatlar**: MXManager `limit=5000` (backend `API_MAX_PAGE`) bilan o'qiydi va javobda `limit`
  dan kam qator kelsa ro'yxat tugadi deb hisoblaydi — chegarani 5000 dan kamaytirish ro'yxatni kesib qo'yadi.
- **Delta**: `server_time` keyingi `updated_after` bo'ladi; `catalog_epoch` o'zgarsa yoki `catalog_reset` hodisasi
  kelsa to'liq qayta yuklanadi (TRUNCATE dan keyin tombstone yo'q).
- **Filial** token ichidan: narx, Kelganlar, Shtrixsiz, Tugayotganlar, analitika — hisob filiali bo'yicha.
- **Jonli hodisalar**: `changed` (`products`, `prices`, `barcodes`, `stocks`, `promotions` maydonlaridan biri bo'sh
  bo'lmasa), `catalog_reset`, `branch_setting` (`key: "low_stock"`), `label_request`, `no_barcode`, `negative_sale`
  (`sale`, `lines` — REALTIME.md).
- **Reliz ZIP'i**: ichida `MXManager.exe` va uning eski nomdagi nusxasi `GoDexManager.exe` bo'lishi shart; kanal
  kaliti `godex` o'zgarmasin.
- Rasm manzilidan faqat **yo'l** olinadi (rasm doim MXManager kirgan serverdan so'raladi) va manzil bo'yicha diskda
  abadiy saqlanadi — rasm almashganda manzil o'zgarmasa, MXManager eski rasmni ko'rsataveradi.

## Manbalar

MXManager repo (`mxsoft-company/MXManager`, branch `main`):

- `README.md`; `docs/API.md`, `EDITOR.md`, `EXTRAS.md`, `EZPL.md`, `INBOX.md`, `NOBARCODE.md`, `PRICE.md`, `REPORTS.md`,
  `SCALE.md`, `SHEETS.md`, `TELEGRAM.md`, `UPDATE.md`, `XPRINTER.md`
- Kod: `mx_manager/scale/backend_client.py` (backend endpointlari), `scale/service.py`, `scale/products.py` (kalitlar),
  `scale/extras.py`, `scale/csv_export.py`, `scale/realtime.py`, `scale/lowstock.py`, `scale/expiring.py`,
  `scale/auth.py`, `tma/` (TM-A / TM-xA), `config.py`, `update.py`, `legacy.py`, `i18n.py` (sahifa matnlari)

Backend tomonida: [LABEL_REQUESTS.md](LABEL_REQUESTS.md), [LOW_STOCK.md](LOW_STOCK.md), [REALTIME.md](REALTIME.md),
[1C_RETAIL_API.md](1C_RETAIL_API.md) (2.14 NO_BARCODE, `scale_plu`, `SHELF_LIFE`), [ECOSYSTEM.md](ECOSYSTEM.md).
