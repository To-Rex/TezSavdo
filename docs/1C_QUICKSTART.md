# 1C dasturchisi uchun tezkor boshlash

Yangi integratsiyani bir kunda ishga tushirish uchun: nima kerak, qaysi tartibda yuborish, so'rovni xavfsiz sinash va 1C tilidagi tayyor namuna. To'liq spetsifikatsiya — `1C_RETAIL_API.md` (qo'llanma `1c`), xatolar — `API_ERRORS.md` (`errors`), o'zgarishlar — `API_CHANGELOG.md` (`changelog`).

## 1. Nima kerak

| Narsa | Qiymat |
|---|---|
| Manzil | `https://{server}/api/v1/sync/from-1c` |
| Usul | `POST` (yaratish / yangilash), `PATCH` (hujjatni tuzatish), `DELETE` (hujjatni bekor qilish) |
| Kalit | sarlavha `X-API-KEY: mx1c_…` (yoki `Authorization: Bearer mx1c_…`). Kalit: admin panel → «API kalitlar» |
| Format | `Content-Type: application/json; charset=utf-8` |
| Tana | `{"entity_type": "TUR", "items": [ … ]}` |

Kalit qaysi kompaniyaga berilgan bo'lsa, yozuvlar o'sha kompaniyaga tushadi — kompaniya kodini yuborish shart emas.

## 2. Sinov rejimi — avval shu yerda sinang

Sinov rejimida so'rov **to'liq tekshiriladi** (tovar, ombor, hujjat shu kompaniyaning haqiqiy ma'lumotidan qidiriladi) va javob odatdagidek qaytadi, lekin **hech narsa saqlanmaydi**. Javobda `"dry_run": true` bo'ladi.

Yoqish (bittasi yetarli):

- manzilga `?dry_run=1`;
- sarlavha `X-Dry-Run: 1`;
- tanada `"dry_run": true`;
- **sinov kaliti** (`mx1c_test_…`, admin panel → «API kalitlar» → «Sinov kaliti») — u bilan har so'rov doim sinov rejimida, boshqa hech narsani o'zgartirib bo'lmaydi. Yangi dasturchiga avval shu kalit beriladi.

Sinov rejimida ishlaydigan turlar: `BRAND`, `BUNDLE_BREAK`, `CASHBOX`, `CATEGORY`, `CURRENCY_RATE`, `INVENTORY_AUDIT`, `PRICE`, `PRODUCT`, `PRODUCT_TAG`, `PROMOTION`, `SHELF_LIFE`, `STOCK`, `STOCK_TRANSFER`, `SUPPLIER_PAYMENT`, `SUPPLIER_RETURN`, `WAREHOUSE`, `WRITE_OFF`.

Sinov rejimida **rad etiladi** (ta'sirini qaytarib bo'lmaydi — faqat haqiqiy kalit bilan): `CUSTOMER`, `BRANCH`, `SALE`, `SALE_CANCEL`, `RETURN_CANCEL`, `SALE_UPDATE`, `NO_BARCODE`.

Admin paneldagi MX Agent ham so'rovingizni sinov rejimida tekshirib beradi: JSON ni yozing va «tekshirib ber» deng.

## 3. Birinchi kun — yuborish tartibi

Har qadamda bitta so'rov. Tartib muhim: keyingi tur oldingisiga tayanadi (qoldiq — tovar va omborga, narx — tovarga).

### 3.1 Ombor — `WAREHOUSE`

Tovar qoldig'i omborlarda turadi — avval ombor kerak.

```json
{
  "entity_type": "WAREHOUSE",
  "items": [
    {
      "external_id": "1C-WH-01",
      "name": "Markaziy ombor",
      "branch_external_id": "F-01",
      "is_main": true
    },
    {
      "external_id": "1C-WH-02",
      "name": "Chilonzor ombori",
      "branch_id": 2
    }
  ]
}
```

### 3.2 Kategoriya — `CATEGORY`

Ixtiyoriy, lekin tovarni yuborishdan oldin bo'lgani ma'qul.

```json
{
  "entity_type": "CATEGORY",
  "items": [
    {
      "external_id": "1C-CAT-05",
      "name": "Ichimliklar",
      "code": "01.02"
    },
    {
      "external_id": "1C-CAT-06",
      "name": "Non mahsulotlari"
    }
  ]
}
```

### 3.3 Brend — `BRAND`

Ixtiyoriy.

```json
{
  "entity_type": "BRAND",
  "items": [
    {
      "external_id": "1C-BR-01",
      "name": "Coca-Cola Company"
    },
    {
      "external_id": "1C-BR-02",
      "name": "Nestle"
    }
  ]
}
```

### 3.4 Tovar — `PRODUCT`

Shtrix-kodlari bilan. Nom faqat shu tur orqali o'zgaradi.

```json
{
  "entity_type": "PRODUCT",
  "items": [
    {
      "external_id": "1C-P-100",
      "name": "Coca-Cola 1.5L",
      "barcodes": [
        "5449000000996",
        "5449000000997"
      ],
      "sku": "CC-15",
      "unit": "dona",
      "mxik_code": "02202001002000000",
      "gtin": "05449000000996",
      "vat_rate": 12,
      "is_marked": false,
      "is_weighted": false,
      "is_active": true,
      "allow_negative": false,
      "category_external_id": "1C-CAT-05",
      "brand_external_id": "1C-BR-01"
    },
    {
      "external_id": "1C-P-200",
      "name": "Go'sht (mol, kg)",
      "barcodes": [
        "2000000000015"
      ],
      "unit": "kg",
      "mxik_code": "01602001001000000",
      "vat_rate": 12,
      "is_weighted": true,
      "scale_plu": 583,
      "category_external_id": "1C-CAT-06"
    }
  ]
}
```

### 3.5 Narx — `PRICE`

Tovar × filial bo'yicha. Narxsiz tovar kassada sotilmaydi. Narx so'mda (standart) yoki boshqa valyutada
(`"currency": "USD"`) — valyutadagi narx amaldagi kurs bilan so'mga o'giriladi, shuning uchun avval o'sha valyuta kursini
`CURRENCY_RATE` bilan yuboring (kurs yo'q bo'lsa narx yozilmaydi — `CURRENCY_RATE_MISSING`; `MULTI_CURRENCY.md` 11).

```json
{
  "entity_type": "PRICE",
  "items": [
    {
      "product_external_id": "1C-P-100",
      "price": 15000,
      "currency": "UZS"
    },
    {
      "product_external_id": "1C-P-100",
      "branch_external_id": "F-02",
      "price": 15500
    },
    {
      "product_external_id": "1C-P-200",
      "price": 92000,
      "scale_plu": 1234
    },
    {
      "product_external_id": "1C-P-300",
      "price": 10,
      "currency": "USD"
    }
  ]
}
```

### 3.6 Qoldiq — `STOCK`

Tovar va ombor oldin yuborilgan bo'lishi shart — aks holda `errors[]`.

```json
{
  "entity_type": "STOCK",
  "items": [
    {
      "product_external_id": "1C-P-100",
      "warehouse_external_id": "1C-WH-01",
      "quantity": 120
    },
    {
      "product_external_id": "1C-P-200",
      "warehouse_external_id": "1C-WH-01",
      "quantity": "45.500",
      "branch_external_id": "F-01"
    },
    {
      "product_external_id": "1C-P-100",
      "warehouse_external_id": "1C-WH-01",
      "quantity": 5,
      "document_id": "ПН-000123"
    }
  ]
}
```

Hujjat sarlavhasini `items`dan tashqarida ham yuborish mumkin (yangi ixtiyoriy rejim): `document` yoki `documents`
ichida `document_id`, `supplier_external_id`, `total_amount` (hujjat umumiy summasi), `comment`, `document_date`,
`currency`; qatordagi `amount` (yoki `line_total` / `total_amount`) esa qatorning o'z summasi. Eski usul
o'zgarmagan — batafsil `1C_RETAIL_API.md` 2.6.1a.

Har so'rovga javob bir xil ko'rinishda:

```json
{
  "entity_type": "PRODUCT",
  "processed": 2,
  "created": 1,
  "updated": 1,
  "errors": []
}
```

To'plam (sovg'a to'plami — bitta kod bilan sotiladigan tovarlar to'plami): `PRODUCT` ning `bundle` kaliti va `BUNDLE_BREAK`
— `BUNDLES.md`.

Keyin: `CUSTOMER` (mijozlar), `PROMOTION` (aksiyalar), `CASHBOX` (kassalar), `CURRENCY_RATE` (valyuta kurslari — valyutada savdo uchun, `MULTI_CURRENCY.md`) va hujjatlar — `STOCK_TRANSFER`, `WRITE_OFF`, `SUPPLIER_RETURN`, `INVENTORY_AUDIT`; gibrid rejimda ta'minotchi bilan hisob-kitob — kirim hujjatidagi `supplier_external_id` + `total_amount` va `SUPPLIER_PAYMENT` (`1C_RETAIL_API.md` 2.6.5). Har turning kalitlari va misoli — `1C_RETAIL_API.md` da.

## 4. Javobni o'qish

| Kalit | Ma'nosi |
|---|---|
| `processed` | paketdagi elementlar soni |
| `created` / `updated` | yaratilgan / yangilangan yozuvlar |
| `errors[]` | qabul qilinmagan elementlar — sababi o'zbekcha; qolganlari qabul qilingan |
| `problems[]` | o'sha xatolar tuzilgan holda: `entity`, `item`, `code`, `message` |
| `warnings[]` | qabul qilingan, lekin e'tibor berish kerak bo'lgan holatlar |
| `dry_run` | faqat sinov rejimida: `true` |

`created + updated + errors soni = processed`. Xatosi bor elementlarni tuzatib **faqat o'shalarni** qayta yuboring. Bir xil paketni qayta yuborish xavfsiz: `external_id` bo'yicha yozuv yangilanadi, ikkilanmaydi.

## 5. 1C kodi (1C:Enterprise 8.3) — namuna

Quyidagi funksiya istalgan turni yuboradi. O'z konfiguratsiyangizga moslang va avval `ТолькоПроверка = Истина` bilan sinang (namuna TezSavdo tomonida 1C muhitida ishga tushirib tekshirilmagan).

```bsl
// Отправка пакета в TezSavdo. Элементы — Массив структур с ключами как в документации.
// ТолькоПроверка = Истина — режим проверки: запрос проверяется, ничего не сохраняется.
Функция ОтправитьВTezSavdo(ТипСущности, Элементы, HTTPМетод = "POST", ТолькоПроверка = Ложь) Экспорт

	Сервер  = "market.mxsoft.uz";   // адрес сервера TezSavdo
	КлючAPI = "mx1c_...";            // ключ: админ-панель → «API kalitlar»

	Тело = Новый Структура;
	Тело.Вставить("entity_type", ТипСущности);
	Тело.Вставить("items", Элементы);
	Если ТолькоПроверка Тогда
		Тело.Вставить("dry_run", Истина);
	КонецЕсли;

	ЗаписьJSON = Новый ЗаписьJSON;
	ЗаписьJSON.УстановитьСтроку();
	ЗаписатьJSON(ЗаписьJSON, Тело);
	ТекстЗапроса = ЗаписьJSON.Закрыть();

	Заголовки = Новый Соответствие;
	Заголовки.Вставить("Content-Type", "application/json; charset=utf-8");
	Заголовки.Вставить("X-API-KEY", КлючAPI);

	Соединение = Новый HTTPСоединение(Сервер, 443, , , , 60, Новый ЗащищенноеСоединениеOpenSSL);
	Запрос = Новый HTTPЗапрос("/api/v1/sync/from-1c", Заголовки);
	Запрос.УстановитьТелоИзСтроки(ТекстЗапроса, КодировкаТекста.UTF8, ИспользованиеByteOrderMark.НеИспользовать);

	Ответ = Соединение.ВызватьHTTPМетод(HTTPМетод, Запрос);

	ЧтениеJSON = Новый ЧтениеJSON;
	ЧтениеJSON.УстановитьСтроку(Ответ.ПолучитьТелоКакСтроку(КодировкаТекста.UTF8));
	Результат = ПрочитатьJSON(ЧтениеJSON, Истина);   // Соответствие
	ЧтениеJSON.Закрыть();

	Если Ответ.КодСостояния <> 200 Тогда
		ВызватьИсключение "TezSavdo " + Формат(Ответ.КодСостояния, "ЧГ=") + ": " + Строка(Результат.Получить("message"));
	КонецЕсли;

	Возврат Результат;   // processed, created, updated, errors, problems, warnings

КонецФункции

// Пример: остаток товара на складе (ключи элемента — как в разделе STOCK)
Элементы = Новый Массив;
Элемент = Новый Структура;
Элемент.Вставить("product_external_id", "1C-P-100");
Элемент.Вставить("warehouse_external_id", "1C-WH-1");
Элемент.Вставить("quantity", 25);
Элементы.Добавить(Элемент);

Результат = ОтправитьВTezSavdo("STOCK", Элементы, "POST", Истина);   // сначала проверка
Для Каждого Ошибка Из Результат.Получить("errors") Цикл
	Сообщить(Ошибка);
КонецЦикла;
```

## 6. Foydali

- **Postman to'plami**: admin panel → «API hujjatlari» → «Postman» (hamma endpointlar tayyor so'rovlar bilan).
- **O'z so'rovlaringiz jurnali**: admin panel → «API hujjatlari» → «Integratsiya jurnali» — kompaniyaga 1C dan kelgan so'nggi so'rovlar, holati va xatosi; MX Agent dan ham so'rash mumkin («oxirgi xatolarimni ko'rsat»).
- **Integrator hisobi**: administrator sizga «Integrator» rolidagi foydalanuvchi ochib beradi — admin panelda faqat API hujjatlari, MX Agent va integratsiya jurnali; ma'lumotni o'zgartira olmaydi.
- **Tuzatish va bekor qilish**: `PATCH` va `DELETE` — o'sha manzil, o'sha tana; qaysi turlar qo'llanishi `1C_RETAIL_API.md` da.
