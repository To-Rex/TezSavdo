# To'plam (sovg'a to'plami)

Bayramga do'kondagi tovarlardan sovg'a to'plami yig'iladi: «Yangi yil sovg'asi» ichida 2 ta snikers, 1 ta bounti,
1 ta o'yinchoq. Kassir **bitta kodni** skanerlaydi — to'plam bitta qator bo'lib sotiladi. Egasining talabi
(2026-12-04); kod — `apps/product/bundles.py`.

## 1. Qisqacha

| Savol | Javob |
|---|---|
| To'plam nima? | Oddiy tovar (o'z nomi, shtrix-kodi / QR kodi, narxi), ichida boshqa tovarlar ro'yxati |
| Kim yuklaydi? | 1C — `PRODUCT` ning `bundle` kaliti bilan |
| Kassada qanday sotiladi? | Bitta kod skanerlanadi → chekda bitta qator. Tovarda «To'plam» belgisi, ichidagilarini ko'rish mumkin |
| Mijoz cheki | Bitta qator: «Yangi yil sovg'asi» — ichidagi tovarlar yozilmaydi |
| Fiskal chek | Ichidagi HAR tovar o'z IKPU kodi bilan alohida qator (soliq saytida ham shunday ko'rinadi) |
| Qaytarish | Faqat butun to'plam (ichidan bitta tovar qaytarilmaydi) |
| Qayerda sotiladi? | Faqat kassada. Mijoz ilovasi, Telegram do'kon, oshxona va fitnesda ko'rinmaydi |
| Eski kassa | To'plamni umuman olmaydi (yangilanmagan kassa uni noto'g'ri sotardi) |

## 2. Ichidagi tovar: «ayir» va «qo'sh»

To'plam ichidagi har tovarga 1C kalit beradi (`mode`):

| Kalit | Qachon | To'plam yuklanganda | To'plam sotilganda | To'plam sochilganda |
|---|---|---|---|---|
| `SUBTRACT` — **«ayir»** (standart) | Tovar do'kon qoldig'idan olingan | Tovar **band** bo'ladi: kassada 100 emas, 98 ko'rinadi | Tovar qoldig'i ham kamayadi (100 → 98), band bo'shaydi | Band bo'shaydi: kassada yana 100 |
| `ADD` — **«qo'sh»** | Tovar qoldiqqa kirmagan (alohida olingan) | Hech narsa o'zgarmaydi (100 ligicha) | Hech narsa o'zgarmaydi | Tovar qoldiqqa **qo'shiladi**: 100 → 102 |

**Band** — «shu tovarning to'plamlar ichida turgan qismi» = to'plamlar soni × bitta to'plamdagi miqdor. U alohida
hisoblanadi: ombordagi raqamning o'zi o'zgarmaydi, kassaga «qoldiq − band» boradi. Sabab: 1C qoldiqni har safar
to'liq raqam bilan yuboradi — raqamdan ayirilsa keyingi yuborishda yo'qolardi. Admin panelda tovar kartasida uch raqam
ko'rinadi: qoldiq, band, kassada.

## 3. Yuklash qoidalari

To'plam **qabul qilinmaydi** (tovarning o'zi ham yozilmaydi, sababi javobda):

- ichida **markirovkali** tovar bor (har donasining kodi skanerlanishi shart — bitta kod buni bermaydi);
- ichidagi tovarga **narx o'rnatilmagan**;
- ichidagi tovarda **IKPU kodi yo'q** (fiskal chekka kira olmaydi);
- ichidagi tovar topilmadi, nofaol, yoki o'zi to'plam (to'plam ichida to'plam bo'lmaydi);
- «ayir» tovarining **bo'sh qoldig'i yetmaydi** (masalan 20 ta to'plam × 2 = 40 ta kerak, bo'sh 35 ta) — va tovarda
  qoldiqsiz sotishga ruxsat yo'q.

«Ayir» tovarida qoldiq yetmasa-yu, tovarda **qoldiqsiz sotishga ruxsat** (`allow_negative`) bo'lsa — to'plam qabul
qilinadi va javobda **ogohlantirish** qaytadi (qaysi tovar, nechta yetmagani). Filialda «1C ruxsat bergan tovar» qoidasi
o'chirilgan bo'lsa — ruxsat hisobga olinmaydi. «Qo'sh» tovarida qoldiq umuman tekshirilmaydi.

Bo'sh qoldiq = qoldiq − boshqa to'plamlardagi band (bitta tovar ikki marta band qilinmaydi).

## 4. Sotuv

- Chekda **bitta qator**: to'plam, soni, narxi. Qatorga «to'plam sotuvi» tamg'asi qo'yiladi — sotuv paytidagi tarkib
  shu qatorda saqlanadi. Tarkib keyin o'zgarsa ham eski chek o'z tarkibi bilan qoladi (qaytarish shu bo'yicha).
- Ombor: to'plam soni kamayadi; «ayir» tovarlari ham chiqadi; «qo'sh» tovarlariga tegilmaydi.
- **1C ga bitta qator** boradi (to'plamning o'zi) + belgi: `is_bundle: true` va `bundle_items[]` (ichidagilar). Oddiy
  sotuvning payload'i o'zgarmagan.
- Hisobotlarda to'plam bitta tovar bo'lib ko'rinadi; ichidagi tovarlar o'z sotuv hisobotiga qo'shilmaydi (ombor
  harakatlarida «To'plam ichida: …» izohi bilan ko'rinadi).
- Aksiyalar to'plam ichidagi tovarlarga qo'llanmaydi.
- To'plam sotilgan chek **tahrirlanadi** (2026-12-08; avval faqat storno + qayta sotuv edi) — masalan 1 ta o'rniga
  10 ta urilgan to'plam 1 taga tuzatiladi. Tahrirlanadi: to'plam qatorining **soni** (butun son), **narxi**,
  **chegirmasi**, qatorni chekdan olib tashlash, shu chekdagi oddiy tovarlar, mijoz, to'lovlar. **Tahrirlanmaydi:
  to'plamning ichi** — tarkib sotuv paytidagi suratdan olinadi (katalogdagi tarkib keyin o'zgargan bo'lsa ham);
  chekda bo'lmagan to'plam tahrir bilan qo'shilmaydi (yangi sotuv qilinadi). Soni o'zgarsa to'plam bilan birga
  ichidagi «ayir» tovarlari ham shu farqqa omborga qaytadi / chiqadi (harakat turi `SALE_EDIT`, izoh «To'plam
  ichida: …»), ichidagi tovarlarning puli yangi qator summasiga o'sha qoida bilan qayta bo'linadi (5.4).
  Fiskal chek tahrir bilan o'zgarmaydi (oddiy chek tahriridagidek). Yo'llar o'sha: `PATCH /api/v1/sales/{id}` va
  1C `SALE_UPDATE`.
- Storno va qaytarish to'plamni ham, ichidagi «ayir» tovarlarini ham omborga qaytaradi.

### Fiskal chekdagi narx

Ichidagi har tovar do'kondagi o'z narxi bilan yoziladi; to'plam narxi bilan farq **hamma tovarga bir xil foizda**
taqsimlanadi:

| Holat | Misol | Fiskal chekda |
|---|---|---|
| Tovarlar yig'indisi = to'plam narxi | 100 000 = 100 000 | Har tovar o'z narxida |
| Yig'indi **katta** | tovarlar 105 000, to'plam 100 000 | Har tovarga ~4,8% **chegirma** |
| Yig'indi **kichik** | tovarlar 90 000, to'plam 100 000 | Har tovar narxi ~11,1% **ustama** bilan |

Jami har doim to'plam narxiga aynan teng (yaxlitlashdan qolgan tiyinlar eng katta qatorga qo'shiladi). To'plam qatoriga
berilgan chegirma (kassir, aksiya) ham shu ulushda tarqatiladi. Hisobni kassa qiladi va sotuv bilan birga serverga
yuboradi — qaytarish cheki shu bo'yicha yoziladi. Qoida ikki joyda bir xil: `bundles.split` (server) va
`lib/app/services/set_split.dart` (kassa).

## 5. 1C dasturchisi uchun

### 5.1 Tartib

1. Ichidagi tovarlar — `PRODUCT` (IKPU kodi bilan), narxlari — `PRICE`, qoldiqlari — `STOCK`.
2. To'plam — `PRODUCT` + `bundle`.
3. To'plamning o'z narxi — `PRICE` (narxsiz tovar kassada ko'rinmaydi).

### 5.2 To'plamni yuklash — `PRODUCT`

```json
{
  "entity_type": "PRODUCT",
  "items": [{
    "external_id": "1C-SET-01",
    "name": "Yangi yil sovg'asi",
    "barcodes": ["2900000000017"],
    "unit": "dona",
    "bundle": {
      "quantity": 20,
      "warehouse_external_id": "1C-WH-01",
      "items": [
        {"product_external_id": "1C-P-501", "quantity": 2, "mode": "SUBTRACT"},
        {"product_external_id": "1C-P-502", "quantity": 1, "mode": "SUBTRACT"},
        {"product_external_id": "1C-P-900", "quantity": 1, "mode": "ADD"}
      ]
    }
  }]
}
```

| Kalit | Majburiy | Ma'nosi |
|---|---|---|
| `bundle.items[]` | ha (birinchi yuklashda) | ichidagi tovarlar. Keyin yuborilmasa — tarkib o'zgarmaydi; `[]` — tovar endi to'plam emas |
| `items[].product_external_id` | ha | ichidagi tovarning 1C kodi |
| `items[].quantity` | ha | **bitta** to'plamdagi miqdor (> 0) |
| `items[].mode` | yo'q | `SUBTRACT` («ayir», standart) yoki `ADD` («qo'sh»). `AYIR` / `QOSH` ham qabul qilinadi |
| `bundle.quantity` | yo'q | shu omborda **jami nechta to'plam** bor (butun son). Yuborilmasa son o'zgarmaydi |
| `bundle.warehouse_external_id` | ha* | to'plam turgan ombor; bitta asosiy ombor bo'lsa shart emas |

`bundle` kaliti yo'q yoki `null` — to'plamga tegilmaydi (oddiy nom / shtrix-kod yangilanishi xavfsiz). Bir xil paketni
qayta yuborish xavfsiz: `quantity` — jami son, qo'shilmaydi.

### 5.3 Qoldiq hisobi — MUHIM

1C qoldiqni to'liq raqam bilan yuboradi, shuning uchun **kim nimani hisoblashi** aniq bo'lishi kerak:

| | «ayir» (`SUBTRACT`) | «qo'sh» (`ADD`) |
|---|---|---|
| 1C yuboradigan qoldiq (`STOCK`) | qutidagi tovarni **qo'shib** (100 ta) | qutidagi tovarni **qo'shmasdan** (100 ta, quti alohida) |
| Kassa ko'radi | 98 (band ayirilgan) | 100 |
| To'plam sotilganda TezSavdo | tovar qoldig'ini 2 ga kamaytiradi | tegmaydi |
| To'plam sotuvi 1C ga kelganda 1C | o'z qoldig'idan ham 2 tani **ayirishi kerak** | hech narsa qilmaydi |

«Ayir» kalitida 1C to'plam yig'ilganda o'z qoldig'idan ayirmasin — aks holda tovar ikki marta ayiriladi (1C 98
yuboradi, TezSavdo yana 2 tani band qiladi → kassa 96 ko'radi).

### 5.4 To'plam sotuvi 1C ga qanday keladi

Sotuv hujjatida to'plam — bitta qator, ikki qo'shimcha kalit bilan (faqat to'plam qatorida):

```json
{
  "product_external_id": "1C-SET-01", "quantity": "3.000", "price": "100000", "amount": "300000",
  "is_bundle": true,
  "bundle_items": [
    {"product_id": 12, "product_external_id": "1C-P-501", "quantity": "2.000", "total_quantity": "6.000", "mode": "SUBTRACT",
     "unit_price": "20000.00", "price": "20000.00", "discount": "0.00", "amount": "120000.00"},
    {"product_id": 13, "product_external_id": "1C-P-502", "quantity": "1.000", "total_quantity": "3.000", "mode": "SUBTRACT",
     "unit_price": "30000.00", "price": "30000.00", "discount": "0.00", "amount": "90000.00"},
    {"product_id": 31, "product_external_id": "1C-P-900", "quantity": "1.000", "total_quantity": "3.000", "mode": "ADD",
     "unit_price": "30000.00", "price": "30000.00", "discount": "0.00", "amount": "90000.00"}
  ]
}
```

`quantity` — bitta to'plamdagi miqdor, `total_quantity` — shu qatordagi jami. Qaytarish hujjatida ham xuddi shunday.

**Ichidagi tovarning puli — `price`, `discount`, `amount` (2026-12-07).** Ichidagi tovar oddiy sotuv qatoridagidek
o'qiladi: miqdor × bir dona narxi = summa, undan chegirma ayiriladi. To'plam narxi ichidagi tovarlarga bir xil foizda
bo'linadi (4-bo'lim, «Fiskal chekdagi narx»), natija har tovarda:

| Kalit | Oddiy sotuv qatoridagi o'xshashi | Ma'nosi |
|---|---|---|
| `total_quantity` | `quantity` | shu tovarning qatordagi JAMI miqdori (`quantity` × to'plamlar soni) |
| `price` | `price` | BIR DONA narxi (so'm), to'plam qoidasi bilan: to'plam QIMMAT bo'lsa ustama narxning ichida, ARZON bo'lsa — do'kon narxining o'zi (farq `discount` da) |
| `discount` | `discount` | shu tovarga tushgan chegirma (so'm) |
| `amount` | `amount` | shu tovarning qator summasi (so'm), CHEGIRMASIZ — `total_quantity` × `price` |
| `unit_price` | — | tovarning do'kondagi O'Z narxi, bir dona (ustamasiz) — ma'lumot uchun: qimmat to'plamda `price` − `unit_price` = bir donaga tushgan ustama |

- `total_quantity` × `price` = `amount`. Bir dona narxi butun tiyinga bo'linmasa `price` 2 xonagacha yaxlitlanadi
  (masalan 100 000 ÷ 3 = 33 333,33) — aniq pul `amount` da, hisobda `amount` ga ishoning;
- shu tovar uchun to'langani = `amount` − `discount`;
- hammasining yig'indisi = to'plam qatorining `amount` − `discount` (tiyinigacha);
- to'plam ichidagi tovarlar narxidan ARZON — `price` do'kon narxida (`unit_price` bilan teng), farq `discount` da;
  QIMMAT — `price` do'kon narxidan baland (ustama ichida), `discount` 0; teng — `price` do'kon narxida, `discount` 0;
- alohida «chegirma / ustama» belgisi va `payment_type` yo'q — to'lov qatorlari to'plamga bog'liq emas.

Misol (to'plam 90 000, ichida 2 ta choy 30 000 dan va 1 ta shokolad 40 000): choy `total_quantity` 2 / `price`
30 000 / `discount` 6 000 / `amount` 60 000, shokolad 1 / 40 000 / 4 000 / 40 000 — to'langani 54 000 + 36 000 = 90 000.
To'plam 110 000 bo'lsa: choy 2 / `price` 33 000 / 0 / `amount` 66 000 (`unit_price` 30 000 — donasiga 3 000 ustama),
shokolad 1 / 44 000 / 0 / 44 000.

**`price` qaysi javobda nima (2026-12-07).** Bir dona narxi — 1C O'QIYDIGAN uch joyda: 1C ga yuboriladigan hujjat
(`bundle_items[]`), `GET /api/v1/branch-data/{filial kodi}/sales` va `GET /api/v1/branch-data/{filial kodi}/returns`
(`bundle.items[]`). Kassa o'qiydigan `GET /api/v1/sales/` va `GET /api/v1/returns/` javobida `bundle.items[].price`
ESKI ma'noda qoladi — qator summasi (`amount` bilan bir xil son): o'rnatilgan kassalar fiskal qaytarish chekini shundan
bo'ladi. 1C to'plamni shu yo'llardan o'qimasin; qolgan kalitlar (`total_quantity`, `unit_price`, `discount`, `amount`)
hamma joyda bir xil.

Bo'linishni kassa hisoblaydi (fiskal chekdagi sonlar) va sotuv bilan yuboradi; kassa yubormagan sotuvda (veb-kassa,
1C importi) server o'zi hisoblaydi — o'sha qoida, sotuv paytidagi do'kon narxi (kassa kabi: o'z filiali → boshqa
filial → filialsiz narx). Shuning uchun 2026-12-07 dan har to'plam sotuvida bor; undan oldingi sotuvda kassa
yubormagan bo'lsa — yo'q (o'sha paytdagi narxlar saqlanmagan, o'ylab topilmaydi).

`unit_price` ni yangilangan kassa o'zi yuboradi (sotuv paytida kassada turgan narx — oflayn sotuvda ham aniq);
yangilanmagan kassa sotuvida server yozadi — sotuv serverga yetgan paytdagi do'kon narxi (oflayn sotuv kech kelsa va
narx orada o'zgargan bo'lsa — yangi narx; `amount` va `discount` baribir kassaniki, aniq). 2026-12-07 gacha yozilgan
sotuvda `unit_price` yo'q.

**Qaytarish hujjatida** `amount` — SHU qaytarishda shu tovarga qaytgan summa: qaytarish qatorining `amount` − `discount`
ichidagi tovarlarga sotuvda to'langan ulushda bo'linadi (kassadagi fiskal qaytarish cheki bilan bir xil qoida),
yig'indisi aynan teng, `discount` — 0. 3 ta to'plamdan 1 tasi qaytsa — 1 tasining puli. `price` — bir dona uchun qaytgan
summa (`amount` ÷ `total_quantity`, 2 xonagacha yaxlitlangan), `unit_price` — sotuv paytidagi do'kon narxi.

**Tortib olishda (`GET /api/v1/branch-data/{filial kodi}/sales`, `GET /api/v1/sales/`) — 2026-12-05.** Har sotuv qatorida
`is_bundle` (`true` — to'plam, `false` — oddiy tovar; HAR qatorda bor) va to'plam qatorida `bundle` — sotuv paytidagi tarkib
surati (`items[]`: `product_id`, `external_id`, `name`, `unit`, `quantity` — bitta to'plamdagi, `total_quantity` — shu
qatordagi jami, `mode`). `bundle.items[]` da o'sha pul kalitlari: `price`, `discount`, `amount`, `unit_price` (yuqoridagi
ma'no, butun sotuv qatori uchun). **`/branch-data/{filial kodi}/sales` da `price` — bir dona narxi** (1C shuni o'qiydi);
`GET /api/v1/sales/` da esa `bundle.items[].price` — qator summasi, `amount` bilan BIR XIL son (kassa kontrakti —
yuqorida «`price` qaysi javobda nima»).
Qaytarish qatorining `bundle.items[]` ida `total_quantity` — shu qaytarishdagi jami miqdor, `unit_price` — sotuv
paytidagi narx, `amount` — shu qaytarishda qaytgan summa (`discount` 0), `price` — `/branch-data/{filial kodi}/returns`
da bir dona uchun qaytgan summa, `GET /api/v1/returns/` da `amount` ning o'zi;
`amount` yo'q qaytarishda (2026-12-07 gacha yozilgan) `price` / `discount` butun SOTUV qatoriniki. `returned_quantity` — shu
qatordan faol qaytarishlar bo'yicha qaytarilgan to'plamlar soni (bekor qilingan qaytarish hisoblanmaydi).

**Qaytarishlarni tortib olishda (`GET /api/v1/branch-data/{filial kodi}/returns`, 2026-12-07).** Har qaytarish
qatorida ham `is_bundle` va to'plam qatorida `bundle` — SOTUV paytidagi tarkib surati (`sale_return_items.bundle`,
sotuvdagi `sale_items.bundle` dan). To'plam faqat butunligicha qaytariladi, shuning uchun `quantity` — butun son.
Oddiy qatorda `is_bundle: false`, `bundle: null`. `ReturnItemResponse` — `is_bundle` computed maydon (saqlanmaydi),
`sale_items` dagi bilan bir xil ma'no; 1C ga yuboriladigan qaytarish hujjatidagi `is_bundle` ham shu.

### 5.4a To'plamli chekni tahrirlash — `SALE_UPDATE`

Oddiy chek tahriri bilan bir xil so'rov (`docs/1C_RETAIL_API.md` 2.13) — to'plam qatori ham `items[]` da oddiy qator
bo'lib yuboriladi: `product_external_id` (to'plamning kodi), `quantity`, `price`, `discount`. Ichidagi tovarlar
**yuborilmaydi** — server ularni sotuv paytidagi tarkibdan o'zi hisoblaydi:

```json
{ "entity_type": "SALE_UPDATE", "items": [
  { "external_id": "SALE-7821", "revision": 0, "reason": "10 ta emas, 1 ta",
    "items": [ { "product_external_id": "1C-SET-01", "quantity": 1, "price": "50000" } ] } ] }
```

- `quantity` — butun son (yarimta to'plam bo'lmaydi); `stock_changes[]` da to'plam ham, ichidagi «ayir» tovarlari ham
  ko'rinadi (masalan 10 → 1: to'plam `+9`, ichidagi 2 donali tovar `+18`).
- Chekda yo'q to'plamni `items[]` ga qo'shib bo'lmaydi — `errors[]` («to'plam; tahrir bilan chekka qo'shilmaydi»).
- Tahrirni kassa / panel qilganda 1C ga boradigan `UPDATE` hujjatida (`after.items[]`) to'plam qatori sotuvdagidek
  `is_bundle: true` va `bundle_items[]` bilan keladi — `total_quantity` va pul yangi songa mos.

### 5.5 To'plamni sochib yuborish — `BUNDLE_BREAK`

```json
{
  "entity_type": "BUNDLE_BREAK",
  "items": [{
    "document_id": "RAZ-000015",
    "product_external_id": "1C-SET-01",
    "warehouse_external_id": "1C-WH-01",
    "quantity": 5,
    "quantity_after": 15
  }]
}
```

- to'plamlar soni kamayadi; «ayir» tovarlarining bandi bo'shaydi; «qo'sh» tovarlari qoldiqqa **qo'shiladi**;
- `document_id` bo'yicha idempotent — o'sha hujjat qayta kelsa hech narsa takrorlanmaydi;
- `quantity_after` (ixtiyoriy, tavsiya etiladi) — sochilgandan keyin qolgan to'plamlar soni: to'plam qoldig'i shunga
  tenglanadi, `PRODUCT` bilan yuborilgan yangi son bilan tartibga bog'liq bo'lmaydi;
- «qo'sh» tovarlari uchun shu voqeaga alohida `STOCK` **hujjati** (`document_id` bilan) yubormang — ikki marta
  qo'shiladi. Hujjatsiz qoldiq surati — mumkin;
- faqat «ayir» tovarli to'plam uchun `PRODUCT` bilan `bundle.quantity` ni kamaytirish ham yetadi.

Sinov rejimi (`?dry_run=1`) ikkala turda ishlaydi.

### 5.6 Xatolar

| Kod | Sabab |
|---|---|
| `BUNDLE_ITEM_MARKED` | ichida markirovkali tovar |
| `BUNDLE_ITEM_NO_PRICE` | ichidagi tovarga narx o'rnatilmagan |
| `BUNDLE_ITEM_NO_MXIK` | ichidagi tovarda IKPU kodi yo'q |
| `BUNDLE_ITEM_NOT_FOUND` / `BUNDLE_ITEM_INACTIVE` | ichidagi tovar topilmadi / nofaol |
| `BUNDLE_NESTED` | to'plam ichida to'plam yoki o'zi |
| `BUNDLE_STOCK_SHORT` | «ayir» tovarining bo'sh qoldig'i yetmaydi |
| `BUNDLE_WAREHOUSE_REQUIRED` | omborlar bir nechta — `warehouse_external_id` kerak |
| `BUNDLE_ITEMS_REQUIRED` / `BUNDLE_MODE_INVALID` / `BUNDLE_INVALID` | tana noto'g'ri |
| `NOT_A_BUNDLE` / `BUNDLE_COUNT_SHORT` | `BUNDLE_BREAK`: tovar to'plam emas / bor to'plamdan ko'pi so'raldi |
| `BUNDLE_RETURN_WHOLE` | qaytarishda to'plam miqdori butun son emas (400) |

## 6. Kassa

- Katalog so'rovi `GET /sync/catalog?bundles=1` — to'plamni sota oladigan kassa shu bilan so'raydi. Tovar qatorida
  `is_bundle: true` va `bundle.items[]` (ichidagi tovarlar: `product_id`, `quantity`, `mode`).
- `stocks[]` da `quantity` — «qoldiq − band», `reserved` — band (bor bo'lsa).
- Sotuv qatorida kassa `bundle_items` yuboradi: fiskal chekdagi bo'linish (`product_id`, `price` — qator summasi,
  `discount`) va `unit_price` — shu tovarning kassadagi bir dona narxi (2026-12-07; ixtiyoriy — eski kassa
  yubormaydi, server o'zi yozadi). Faqat ma'lumot — noto'g'ri qiymat sotuvni rad etmaydi.
- Sotuv javobida qatorning `bundle` maydoni — tarkib surati; boshqa kassa fiskal qaytarishni shu bo'yicha qiladi.
  Kassa `bundle_items` yubormagan sotuvda (veb-kassa) `price` / `discount` ni server o'zi hisoblab yozadi (5.4).
- Qaytarish javobida ham xuddi shunday: `is_bundle` + `bundle` (2026-12-07) — to'plam qaytarilganini 1C ajratadi;
  undagi `price` / `discount` / `amount` — shu qaytarish qatorining puli (kassa kutilayotgan fiskal qaytarishni
  `price` − `discount` ulushida bo'ladi — natija o'sha).
- Fiskal modul javob bermasa / rad etsa — mavjud qoidalar (kutish, qayta yuborish) to'plam cheki uchun ham bir xil.

## 7. Cheklovlar

- Sotuv faqat kassada (birinchi bosqich).
- To'plam ichida markirovkali tovar va boshqa to'plam bo'lmaydi.
- Ikki kassa oxirgi to'plamni bir vaqtda sotishi mumkin (oflayn sotuv rad etilmaydi) — boshqa tovarlar bilan bir xil.
- 1C eskirgan sonni qayta yuborsa (sotuvlarni hali olmagan holda) to'plam soni vaqtincha ko'p ko'rinadi — keyingi
  yuborishda tuzaladi (oddiy qoldiq bilan bir xil holat).
