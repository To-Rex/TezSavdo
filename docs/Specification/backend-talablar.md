# Mijoz ilovasi uchun backend talablari (Korzinka uslubidagi yangilanish)

Mijoz ilovasi (Tez Savdo) yangi ko'rinishga o'tdi:
- chegirma narxi va foizi;
- mahsulot va kategoriya rasmlari;
- savat ostida tavsiyalar;
- kompaniya logotipi.

Ilova bu maydonlarni hozirdan o'qiydi. Backend ularni qo'shmaguncha ekran avvalgidek ishlaydi.

**Asosiy qoida: barcha yangi maydonlar ixtiyoriy.**
- Maydon kelmasa yoki noto'g'ri kelsa, ilova uni e'tiborsiz qoldiradi va katalog yiqilmaydi.
- Eski ilova versiyalari noma'lum maydonlarni o'qimaydi, shuning uchun qo'shish xavfsiz.
- Mavjud maydonlarning nomi, turi va ma'nosi o'zgarmasin.

Barcha yo'llar `/api/v1/mobile` ostida.

## Ustuvorlik

| # | Nima | Endpoint | Ilovada nima ochiladi | Ilova tayyormi |
|---|---|---|---|---|
| 1 | Mahsulot: `old_price`, `labels`, `image_url` | `GET /companies/{tenant_id}/catalog` | Chegirma foizi, chizilgan eski narx, yorliqlar, mahsulot surati | Ha |
| 2 | Kategoriya: `image_url`, `color` | shu javobdagi `categories` | Chiplar o'rniga rangli rasmli plitkalar | Ha |
| 3 | Kompaniya: `logo_url` | `GET /companies` | Sarlavhada bosh harflar o'rniga logotip | Yo'q, keyin ulanadi |
| 4 | Chegirma filtri: `discounted=1` | `GET /companies/{tenant_id}/catalog` | "Chegirmalar" tez havolasi | Yo'q, keyin ulanadi |
| 5 | Tavsiyalar | yangi: `GET /companies/{tenant_id}/recommendations` | Savat ostidagi "Yana nimadir qo'shasizmi?" qatori aqlliroq bo'ladi | Hozir katalogdan o'zi tanlaydi |
| 6 | Bannerlar | yangi: `GET /companies/{tenant_id}/banners` | Katalog tepasidagi "Nima yangiliklar?" kartalari | Yo'q, keyin ulanadi |

1 va 2 eng muhimi. Ular qo'shilishi bilan ilova yangilanmasdan o'zgarish ko'rinadi.

---

## 1. Mahsulot: chegirma, yorliq, rasm

`GET /companies/{tenant_id}/catalog?branch_id=…` javobidagi `products[]` ning har bir elementiga quyidagilar qo'shiladi:

```json
{
  "external_id": "P1",
  "name": "Nestle shirin bolalar shokoladi",
  "unit": "dona",
  "is_weighted": false,
  "category_id": 12,
  "category_name": "Shirinliklar",
  "price": 23230,

  "old_price": 30980,
  "labels": ["Variantlar bor"],
  "image_url": "https://cdn.tezsavdo.uz/products/P1-400.webp"
}
```

| Maydon | Turi | Qoida |
|---|---|---|
| `price` | son | **O'zgarmaydi**: bu sotiladigan, ya'ni chegirmali narx. Buyurtma summasi shundan hisoblanadi. |
| `old_price` | son yoki `null` | Chegirmagacha narx. Chegirma yo'q bo'lsa yubormang yoki `null` bering. Ilova faqat `old_price > price` bo'lsa chegirma ko'rsatadi. |
| `labels` | matnlar ro'yxati | Rasm ustidagi qisqa yorliq ("Muzlatilgan", "Yangi", "Variantlar bor"). Ilova ko'pi bilan 2 tasini katta harfda ko'rsatadi. Har biri 20 belgigacha bo'lsin. Bo'sh matn va matn bo'lmagan qiymat tashlab yuboriladi. |
| `image_url` | matn yoki `null` | **To'liq https manzil.** `/uploads/...` kabi nisbiy yo'l ishlamaydi. |

Chegirma foizi ilovada hisoblanadi: `(1 − price / old_price) × 100`, butungacha yaxlitlanadi. Backend foiz yuborishi shart emas.

**Narx filialga bog'liq:** `branch_id` berilganda `price` va `old_price` o'sha filial narxlari bo'lsin.

**Rasm talablari:**
- WebP yoki JPEG, kvadrat, kamida 400×400 px, 100 KB atrofida.
- Fon oq yoki shaffof: ilova rasmni qirqmay, to'liq sig'diradi.
- Ilova rasmni karta o'lchamida dekodlaydi. Shunga qaramay katta original (2–3 MB) yubormang: ro'yxatda o'nlab rasm bor, past telefonlarda trafik va skroll sekinlashadi.
- CDN yoki `Cache-Control: max-age` bilan bering.

**Favorites ham:** `GET /favorites` elementlariga ham `old_price` va `image_url` qo'shilsin. Sevimlilar sahifasini ilovada shundan keyin shu ko'rinishga o'tkazamiz. Bu 1-bandga nisbatan ixtiyoriy.

### Admin panelda

- Mahsulot (yoki filial narxi) kartasida "Eski narx" maydoni. Bo'sh qoldirilsa chegirma yo'q.
- Mahsulot yorliqlari: bir nechtasini tanlash yoki qo'lda yozish.
- Rasm yuklash. Server o'lchamini o'zi kichraytirib, CDN manzilini qaytaradi.

---

## 2. Kategoriya: rasm va fon rangi

Shu katalog javobidagi `categories[]` ning har bir elementiga:

```json
{
  "id": 12,
  "name": "Shirinliklar",
  "image_url": "https://cdn.tezsavdo.uz/categories/12.webp",
  "color": "#F8D7E3"
}
```

| Maydon | Turi | Qoida |
|---|---|---|
| `image_url` | matn yoki `null` | To'liq https. Kamida bitta kategoriyada rasm bo'lsa, ilova chiplar o'rniga plitkalar qatorini ko'rsatadi. Rasmi yo'q kategoriya plitkada belgi bilan chiqadi. |
| `color` | `"#RRGGBB"` yoki `"#AARRGGBB"` | Plitka foni. Noto'g'ri format e'tiborsiz qoldiriladi va mavzu rangi olinadi. Och, pastel rang tanlang: ustida qora matn turadi. Qorong'i rejimda ilova rangni o'zi xiralashtiradi. |

**Rasm talablari:**
- Shaffof fonli PNG yoki WebP, taxminan 300×200 px.
- Rasm plitkaning pastki o'ng burchagiga joylashadi, tepa chapda nom turadi.

Kategoriyalar ilovada keshlanadi. Rasm yoki rang o'zgarsa, ilova keyingi so'rovda yangisini oladi.

### Admin panelda

Kategoriya kartasida rasm yuklash va rang tanlagich. Rang uchun 6–8 ta tayyor pastel variant bo'lsin.

---

## 3. Kompaniya logotipi

`GET /companies` javobidagi `companies[]` elementiga:

```json
{ "tenant_id": 1, "company_name": "LOLA MARKET", "customer_id": 55, "logo_url": "https://cdn.tezsavdo.uz/companies/1.png" }
```

- Kvadrat, 256×256 px, shaffof yoki oq fonli.
- Ilova hozircha bosh harflarni ko'rsatadi. Maydon kelgach ulaymiz.

---

## 4. Chegirmalar filtri

`GET /companies/{tenant_id}/catalog?branch_id=…&discounted=1`

- Faqat `old_price > price` bo'lgan mahsulotlar qaytadi.
- Javob formati, `after_id` sahifalash va `category_id`, `search` filtrlari odatdagidek ishlaydi.
- Tartibi: chegirma foizi bo'yicha kamayish.

Ilovada katalog tepasida "Chegirmalar" havolasi paydo bo'ladi. U faqat shu filtr ishlaganda qo'shiladi: hozir yuklangan sahifani qidirish noto'g'ri natija beradi.

---

## 5. Tavsiyalar (savat ostida)

**Hozirgi holat:** ilova savat ostida "Yana nimadir qo'shasizmi?" qatorini katalogda yuklangan mahsulotlardan tuzadi:
- savatdagi mahsulotlar kategoriyasidagi va chegirmali mahsulotlar birinchi turadi;
- savatda bor mahsulot ko'rsatilmaydi;
- ko'pi bilan 12 ta.

Bu ishlaydi, lekin faqat ekranga yuklangan sahifadan oladi.

**Taklif:**

```
GET /companies/{tenant_id}/recommendations?branch_id=21&cart=P1,P7&limit=12
```

```json
{
  "products": [ /* katalogdagi mahsulot bilan bir xil format, 1-banddagi maydonlar bilan */ ]
}
```

- `cart` — savatdagi `external_id` lar, vergul bilan. Ular javobda qaytmasin.
- Mantiq backend ixtiyorida: birga sotib olinadiganlar (buyurtma tarixidan), shu kategoriya, chegirmalar, ommabop mahsulotlar.
- Faqat shu filialda sotuvda bor mahsulotlar.
- Javob tez bo'lsin (300 ms dan kam): sahifa ochilganda so'raladi.
- Bo'sh savatda `cart` berilmaydi, ommabop yoki chegirmali mahsulotlarni qaytaring.

---

## 6. Bannerlar ("Nima yangiliklar?")

```
GET /companies/{tenant_id}/banners?branch_id=21
```

```json
{
  "banners": [
    {
      "id": 5,
      "title": "Nescafe sovg'aga",
      "image_url": "https://cdn.tezsavdo.uz/banners/5.webp",
      "link": { "type": "category", "value": "12" },
      "starts_at": "2026-11-01T00:00:00+05:00",
      "ends_at": "2026-11-30T23:59:59+05:00"
    }
  ]
}
```

- `link.type`: `category` | `product` | `promotion` | `url`. `value` — tegishli id yoki https manzil.
- Faqat hozir faol bannerlar qaytsin (`starts_at ≤ hozir ≤ ends_at`), admin bergan tartibda.
- Rasm 3:4 nisbatda, taxminan 600×800 px, matn rasmning o'zida bo'lishi mumkin.
- Admin panelda: banner yaratish, rasm, havola turi, sana oralig'i, tartib, kompaniya yoki filial.

---

## Tekshirish ro'yxati (backend tayyor degani)

- [ ] Katalog javobida `old_price`, `labels`, `image_url` bor. `price` avvalgidek chegirmali narx.
- [ ] `branch_id` bilan ikkala narx ham filialniki.
- [ ] Kategoriyalarda `image_url` va `color` (`#RRGGBB`) bor.
- [ ] Hamma rasm manzillari to'liq https, ochiladi, hajmi 300 KB dan kichik.
- [ ] Chegirmasiz mahsulotda `old_price` yo'q yoki `null`. `old_price ≤ price` holati bo'lmasin.
- [ ] Eski maydonlar o'zgarmagan. Eski ilova versiyasi bilan katalog ochiladi.
- [ ] Admin panelda eski narx, yorliq, mahsulot rasmi, kategoriya rasmi va rangi tahrirlanadi.
- [ ] Demo kompaniyada 3–5 ta mahsulotga chegirma va 2–3 ta kategoriyaga rasm qo'yilgan: ilovada shu bilan tekshiramiz.

Savollar bo'lsa, ilova tomondagi kod: `lib/features/mobile/data/models/catalog_model.dart`. U yerda maydonlar qanday o'qilishi va nima e'tiborsiz qoldirilishi ko'rinadi.
