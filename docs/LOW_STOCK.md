# Tugayotgan tovarlar — chegara, ro'yxat, xabar, Excel

Qoldig'i **chegaraga teng yoki kam** tovar — «kam qoldi», **0 va undan kam** — «tugagan». Ro'yxatni backend
hisoblaydi; MXManager uni «Tugayotganlar» sahifasida ko'rsatadi, yangi kam qolgan / tugagan tovar haqida
Windows xabarini beradi va Excel'ga chiqaradi. Bazadan hech narsa o'chirilmaydi: chegaralar versiyalanadi.

## Chegara

| Qayerdan | Nima | Qayerda o'zgaradi |
|---|---|---|
| Tovarning o'zi — `products.min_stock` | shu tovar uchun son (hamma filialda) | MXManager (tanlangan tovar), admin panel → tovar sahifasi «Minimal qoldiq», 1C `PRODUCT.min_stock`, `PUT /low-stock/min-stock`, `PATCH /products/{id}` |
| Filialning umumiy chegarasi — filial sozlamasi `low_stock` `{"piece": 5, "weight": 2}` | o'z chegarasi yo'q tovarlarga: dona tovarlar `piece`, tarozi (kg) tovarlar `weight`; hali o'rnatilmagan bo'lsa 5 va 2 | MXManager «Umumiy chegarani saqlash», `PUT /low-stock/thresholds` (yoki `PUT /branch-settings/low_stock`) |

Bo'sh `min_stock` (null) — umumiy chegara. Admin formasidagi bo'sh maydon ham shuni anglatadi.

## Qaysi tovarlar, qaysi ombor

Faol, o'chirilmagan va hisoblangan omborlarda **qoldiq yozuvi bor** (ya'ni shu yerda yuradigan) tovarlar.
Ombor: so'ralgani (`warehouse_id`, faqat shu filialniki), bo'lmasa filialning **asosiy ombori** (`is_main`),
u ham bo'lmasa filialning hamma ombori — «BRAK» kabi omborlar asosiy ombor qoldig'ini buzmasligi uchun.
Har tovarda so'nggi `days` (sukut 30) kundagi sotuv shu omborlardan, kunlik o'rtacha va «necha kunga yetadi».
Tartib: tugaganlar (kamomadi kattasi birinchi), keyin chegaraga nisbatan eng kam qolganlar.

## API (`/api/v1/low-stock`)

| So'rov | Kim | Nima |
|---|---|---|
| `GET /` | do'kon xodimlari (rahbarlar, supervayzer, omborchi, merchandayzer, moliyachi, kassir, sotuvchi) — o'z filiali; rahbar `branch_id` bilan boshqa filialni | ro'yxat: `scope` = `low` (sukut, tugaganlar bilan) · `out` · `all`; `only_selling`, `days`, `q`, `warehouse_id`. Javobda filial omborlari, amaldagi chegaralar va sonlar |
| `GET /export.xlsx` | xuddi shunday | o'sha ro'yxat Excel'da: «Tugayotganlar» (holat, 1C kodi, shtrix-kod, nom, kategoriya, birlik, qoldiq, chegara va qayerdan, chegaragacha yetishmagani, sotuv, kunlik o'rtacha, necha kunga yetadi, oxirgi sotuv, narx, qoldiq qiymati) va «Ma'lumot» |
| `GET /thresholds` | xuddi shunday | umumiy chegaralar, versiya |
| `PUT /thresholds` | rahbarlar, supervayzer, omborchi, merchandayzer, asosiy kassir | yangi versiya; jonli kanalga `branch_setting` hodisasi |
| `PUT /min-stock` | xuddi shunday | `{"items": [{"product_id" yoki "external_id", "min_stock": son | null}]}` |

Qoldiq yoki tovar o'zgarsa jonli kanalga `changed` hodisasi ketadi (avvaldan bor) — MXManager ro'yxatni
qayta tekshiradi (30 soniyada bir martadan ko'p emas).

## MXManager

«Tugayotganlar» sahifasi: ko'rinishlar (kam qolganlar · tugaganlar · sotilayotganlar · barcha tovarlar), qidiruv,
umumiy chegara (dona / kg), tanlangan tovar chegarasi (saqlash / umumiyga qaytarish), Windows xabari yoqish,
fonda tekshirish va oralig'i, ombor, sotuv davri, **Excel** (ko'rinib turgan ro'yxat). Xabar har tovar uchun bir
marta: tovar to'ldirilib yana kamaysa yoki «kam»dan «tugadi»ga o'tsa — yana; dastur qayta ochilsa takrorlanmaydi.
Xabar bosilsa sahifa ochiladi; menyuda kam qolganlar soni.
