"""`/api/v1/sync/from-1c` — har bir `entity_type` bo'yicha to'liq ma'lumotnoma (admin API hujjat sahifasi).

OpenAPI sxemasi bu endpoint uchun faqat `entity_type` va `items[]` (ixtiyoriy obyektlar) ni ko'rsatadi —
elementning kalitlari turga bog'liq. Shu yerda har tur uchun kalitlar, misol tana, qoidalar va POST/PATCH/DELETE
ma'nosi yoziladi (manba: docs/1C_RETAIL_API.md, 2-bo'lim). Faqat ma'lumot — ishlash mantig'iga ta'sir qilmaydi.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field


@dataclass
class EntityKey:
    name: str
    required: str  # "ha" | "ha*" (muqobili bilan) | "yo'q"
    desc: str


@dataclass
class EntityExample:
    """Bitta tushunarli misol: sarlavha, qachon kerak, tana, kassada nima bo'ladi."""
    title: str
    note: str
    body: dict
    result: str = ""

    @property
    def json(self) -> str:
        return json.dumps(self.body, ensure_ascii=False, indent=2)


@dataclass
class Entity:
    code: str
    title: str
    purpose: str
    methods: dict[str, str]  # POST | PATCH | DELETE -> shu usulda nima bo'ladi
    keys: list[EntityKey]
    example: dict
    notes: list[str] = field(default_factory=list)
    patch_example: dict | None = None
    delete_example: dict | None = None
    response: str = ""
    examples: list[EntityExample] = field(default_factory=list)  # POST tanasi bo'yicha nomlangan misollar

    @property
    def example_json(self) -> str:
        return json.dumps(self.example, ensure_ascii=False, indent=2)

    def example_for(self, method: str) -> str:
        ex = {"PATCH": self.patch_example, "DELETE": self.delete_example}.get(method.upper()) or self.example
        return json.dumps(ex, ensure_ascii=False, indent=2)

    @property
    def method_list(self) -> list[str]:
        return [m for m in ("POST", "PATCH", "DELETE") if m in self.methods]


def _k(name: str, required: str, desc: str) -> EntityKey:
    return EntityKey(name, required, desc)


def _specs_desc() -> str:
    """Tovar tavsiflari — registrdan (`apps/product/specs.FIELDS`). Yangi maydon qo'shilsa bu matn O'ZI yangilanadi
    (MX Agent ham, admin API hujjati ham shu yerdan o'qiydi — ro'yxat ayrilib ketmaydi)."""
    from apps.product import specs as product_specs

    groups: dict[str, list[str]] = {}
    for spec in product_specs.FIELDS:
        label = spec.label + (f", {spec.unit}" if spec.unit else "")
        groups.setdefault(product_specs.GROUPS[spec.group], []).append(f"`{spec.name}` — {label}")
    body = "; ".join(f"{title}: " + ", ".join(items) for title, items in groups.items())
    return ("Tovar tavsiflari (hammasi IXTIYORIY): `specs` obyekti ichida yoki to'g'ridan-to'g'ri qatorda (yassi "
            "kalitlar). Kelmagan kalit TEGILMAYDI (qisman yangilash xavfsiz); yaroqsiz qiymat `errors[]` ga tushadi, "
            "tovar baribir saqlanadi. " + body + ".")


_BRANCH_KEYS = [
    _k("branch_id", "yo'q", "TezSavdo filial id si; berilmasa token egasining filiali."),
    _k("branch_external_id", "yo'q", "filialning 1C kodi — `branch_id` o'rniga yoki u bilan birga (barcha filiallarga bitta hisob bilan yuborish uchun)."),
    _k("company_id", "yo'q", "faqat SUPERADMIN token uchun; oddiy tokenlarda avtomatik."),
]

ENTITIES: list[Entity] = [
    Entity(
        code="CATEGORY", title="Kategoriya",
        purpose="Tovar kategoriyalari (POS da guruhlash, aksiyalar «kategoriya bo'yicha»). Umumiy spravochnik — kompaniyaga bog'lanmaydi.",
        methods={"POST": "external_id bo'yicha upsert: bor — yangilanadi, yo'q — yaratiladi."},
        keys=[
            _k("external_id", "ha", "1C dagi kategoriya kodi/GUID — upsert kaliti."),
            _k("name", "ha", "kategoriya nomi."),
            _k("code", "yo'q", "ichki/klassifikator kodi (≤ 50 belgi); yuborilsa yoziladi (`\"\"` — tozalanadi), yuborilmasa tegilmaydi."),
        ],
        example={"entity_type": "CATEGORY", "items": [
            {"external_id": "1C-CAT-05", "name": "Ichimliklar", "code": "01.02"},
            {"external_id": "1C-CAT-06", "name": "Non mahsulotlari"}]},
        notes=["Tovar `category_external_id` bilan bog'lanishi uchun kategoriya avval yuborilgan bo'lishi kerak.",
               "O'chirilgan kategoriya qayta kelsa tiklanadi."],
    ),
    Entity(
        code="BRAND", title="Brend",
        purpose="Tovar brendlari. Umumiy spravochnik — kompaniyaga bog'lanmaydi.",
        methods={"POST": "external_id bo'yicha upsert."},
        keys=[_k("external_id", "ha", "1C dagi brend kodi/GUID — upsert kaliti."), _k("name", "ha", "brend nomi.")],
        example={"entity_type": "BRAND", "items": [{"external_id": "1C-BR-01", "name": "Coca-Cola Company"}, {"external_id": "1C-BR-02", "name": "Nestle"}]},
        notes=["Tovar `brand_external_id` bilan bog'lanishi uchun brend avval yuborilgan bo'lishi kerak."],
    ),
    Entity(
        code="WAREHOUSE", title="Ombor",
        purpose="Omborlar — qoldiq shu yerda yuritiladi, sotuv 1C ga `warehouse_external_id` bilan qaytadi.",
        methods={"POST": "external_id bo'yicha upsert; filial va kompaniya tokendan avtomatik."},
        keys=[
            _k("external_id", "ha", "1C dagi ombor kodi/GUID — upsert kaliti."),
            _k("name", "ha", "ombor nomi."),
            *_BRANCH_KEYS,
            _k("is_main", "yo'q", "`true` — filialning asosiy ombori (kassa sukut bo'yicha shuni tanlaydi); filialda bittagina, boshqalari `false` bo'ladi; `false` — asosiylikni olib tashlash; berilmasa o'zgarmaydi."),
        ],
        example={"entity_type": "WAREHOUSE", "items": [
            {"external_id": "1C-WH-01", "name": "Markaziy ombor", "branch_external_id": "F-01", "is_main": True},
            {"external_id": "1C-WH-02", "name": "Chilonzor ombori", "branch_id": 2}]},
        notes=["Berilgan filial mavjudligi va o'z kompaniyaga tegishliligi tekshiriladi; o'chirilgan ombor qayta kelsa tiklanadi."],
    ),
    Entity(
        code="PRODUCT", title="Tovar",
        purpose="Tovar kartochkasi: nom, shtrix-kodlar, birlik, MXIK, GTIN, QQS, bayroqlar, kategoriya/brend. Umumiy spravochnik; kompaniya katalogida tovar **faqat PRICE kelganidan keyin** ko'rinadi.",
        methods={"POST": "external_id bo'yicha upsert; `barcodes` ro'yxati — kodlarning haqiqati (qayta yuborish tahrirlaydi, ustiga qo'shmaydi)."},
        keys=[
            _k("external_id", "ha", "1C dagi tovar kodi/GUID — upsert kaliti; sotuvda `product_external_id` bo'lib qaytadi."),
            _k("name", "ha", "tovar nomi — kassa ekrani va chekda."),
            _k("barcodes", "yo'q", "shtrix-kodlar ro'yxati. Kamida bitta kod bilan kelsa tovarda aynan shu kodlar qoladi (yangilari qo'shiladi, ro'yxatda yo'qlari olib tashlanadi — javobda `detached`); kalit yo'q yoki `[]` — tegilmaydi. Boshqa tovarga tegishli kod `errors[]` ga tushadi (bitta paketda kod tovardan tovarga o'tishi mumkin)."),
            _k("sku", "yo'q", "artikul."),
            _k("unit", "yo'q", "o'lchov birligi: `dona` (default), `kg`, `litr`, `metr`…"),
            _k("mxik_code", "yo'q", "MXIK (IKPU) kodi — fiskal chekda majburiy. Kalit yo'q, null yoki \"\" — mavjud kod o'zgarmaydi; kod kelsa yangilanadi."),
            _k("package_code", "yo'q", "fiskal o'ram (qadoq) kodi — Tasnif, IKPU ga bog'liq. null yoki \"\" — mavjud kod o'zgarmaydi."),
            _k("gtin", "yo'q", "GTIN — markirovka (Asl belgisi) DataMatrix kodi shunga bog'lanadi."),
            _k("vat_rate", "yo'q", "QQS foizi (`12` = 12%), default 0."),
            _k("cost_price", "yo'q", "tannarx (kirim narxi) so'mda — admin paneldagi sotuv statistikasida foyda shundan hisoblanadi. Kalit yo'q — o'zgarmaydi."),
            _k("is_marked", "yo'q", "`true` — markirovkali tovar: kassa har dona uchun DataMatrix kod talab qiladi. Kalit yo'q — mavjud tovarda o'zgarmaydi."),
            _k("is_weighted", "yo'q", "`true` — tarozili tovar (kasr miqdor, kg). Kalit yo'q — o'zgarmaydi."),
            _k("is_active", "yo'q", "`false` — kassa katalogidan yashiriladi (tarix qoladi). Kalit yo'q — o'zgarmaydi."),
            _k("allow_negative", "yo'q", "`true` — kassada «Qoldiqsiz sotish (minusga)» sozlamasi o'chiq bo'lsa ham shu tovar sotiladi (qoldiq 0 bo'lsa ham). Kalit yo'q — o'zgarmaydi; standart `false`."),
            _k("scale_plu", "yo'q", "tarozi PLU sloti 1…65535, kompaniya ichida noyob (token kompaniyasiga); `null`/`0` — bo'shatish. Band bo'lsa `errors[]`. PRICE bilan ham kelishi mumkin."),
            _k("category_external_id", "yo'q", "kategoriyaning 1C kodi (avval CATEGORY yuborilgan bo'lsin); topilmasa e'tiborsiz."),
            _k("brand_external_id", "yo'q", "brendning 1C kodi (avval BRAND yuborilgan bo'lsin)."),
            _k("bundle", "yo'q", "TO'PLAM (sovg'a to'plami): tovar ichida do'kondagi boshqa tovarlar. Obyekt: `items[]` — ichidagi tovarlar (`product_external_id`, `quantity` — BITTA to'plamdagi miqdor, `mode`: `SUBTRACT` «ayir» / `ADD` «qo'sh»); `quantity` — nechta to'plam yig'ilgan (butun son, shu ombordagi JAMI soni); `warehouse_external_id` — to'plam turgan ombor (bitta ombor bo'lsa shart emas). Kalit yo'q yoki null — tegilmaydi; `{\"items\": []}` — tovar endi to'plam emas. To'liq qoidalar — `BUNDLES.md`."),
            _k("specs", "yo'q", _specs_desc()),
            _k("description", "yo'q", "qisqa tavsif (mijoz ilovasi tovar sahifasi) — 2000 belgigacha. Kalit yo'q — o'zgarmaydi."),
            _k("description_html", "yo'q", "to'liq tavsif — XAVFSIZ HTML (p, b, i, u, s, ul/ol/li, h2–h4, a, br; boshqa teglar olib tashlanadi). Kalit yo'q — o'zgarmaydi."),
            _k("models", "yo'q", "tovarning MODELLARI (bitta tovarda bir nechta): ro'yxat — har biri `{code, name, barcode, stock, colors[], image_ids[], description, description_html, specs{}}`. `colors` rasmlarni filtrlaydi (rasm ↔ rang — `image_colors`), `specs` tovar tavsiflarining ustidan yozadi, `stock` — ko'rsatish uchun. Kalit yo'q — modellar o'zgarmaydi (2026-12-12)."),
            _k("tags / nasiya_tags", "yo'q", "Nasiya tovar tamg'alari (1 tovar → cheksiz) — kodlar ro'yxati yoki `{code, imei1?, imei2?, created_at?, doc_id?}` obyektlari. `doc_id` element darajasida umumiy beriladi (bir hujjatda bir nechta tamg'a bo'lishi mumkin), obyektdagi qiymat ustun. Mavjud kodga `doc_id` / IMEI / sana biriktiriladi. Alohida `PRODUCT_TAG` ham bor."),
        ],
        example={"entity_type": "PRODUCT", "items": [
            {"external_id": "1C-P-100", "name": "Coca-Cola 1.5L", "barcodes": ["5449000000996", "5449000000997"],
             "sku": "CC-15", "unit": "dona", "mxik_code": "02202001002000000", "gtin": "05449000000996", "vat_rate": 12,
             "is_marked": False, "is_weighted": False, "is_active": True, "allow_negative": False,
             "category_external_id": "1C-CAT-05", "brand_external_id": "1C-BR-01"},
            {"external_id": "1C-P-200", "name": "Go'sht (mol, kg)", "barcodes": ["2000000000015"], "unit": "kg",
             "mxik_code": "01602001001000000", "vat_rate": 12, "is_weighted": True, "scale_plu": 583,
             "category_external_id": "1C-CAT-06"}]},
        notes=["Bayroqlar uchun `true`/`false`, `1`/`0`, `\"ha\"`/`\"yo'q\"`, `\"да\"`/`\"нет\"` qabul qilinadi; boshqa qiymat — element `errors[]` ga.",
               "Tovar tavsiflari (`specs` yoki yassi: `height_mm`, `warranty_months`, `country_of_origin` …) — ixtiyoriy; kelmagan kalit o'zgarmaydi. To'liq ro'yxat `specs` kaliti tavsifida; batafsil — hujjat 2.4.",
               "Modellar (`models`) va tavsiflar (`description`, `description_html`) — ixtiyoriy, 2026-12-12; kalit kelmasa o'zgarmaydi. Model `colors` rasmlarni filtrlaydi; `stock` — ko'rsatish uchun (ombor tovar darajasida).",
               "Tartib: avval PRODUCT, keyin PRICE — narx kelmaguncha tovar kassada ko'rinmaydi (bu xato emas).",
               "`scale_plu` slotni tovar (PRODUCT) bilan ham, narx (PRICE) bilan ham yuborish mumkin — qoida bir xil.",
               "Javobda `detached` — ro'yxatdan chiqib ketgani uchun olib tashlangan shtrix-kodlar soni.",
               "To'plam (`bundle`): avval ichidagi tovarlar (PRODUCT), ularning narxi (PRICE) va qoldig'i (STOCK) yuborilgan bo'lsin, keyin to'plam, keyin to'plamning o'z narxi (PRICE). Rad etiladi (tovarning o'zi ham yozilmaydi): ichida markirovkali / narxsiz / IKPU'siz / nofaol tovar, boshqa to'plam; «ayir» tovarining bo'sh qoldig'i yetmasa — tovarda `allow_negative` bo'lsa `warnings[]` bilan qabul, bo'lmasa rad.",
               "To'plamda «ayir» (`SUBTRACT`): 1C qoldiqqa qutidagi tovarni QO'SHIB yuboradi (100 ta) — TezSavdo kassaga 98 ni ko'rsatadi (band). To'plam sotilganda sotuv 1C ga BITTA qator bo'lib boradi (`is_bundle: true`, `bundle_items[]`) — 1C ichidagi tovarlarni o'z qoldig'idan o'zi ayiradi. `bundle_items[]` ning har tovari oddiy qatordagidek o'qiladi: `total_quantity` (jami miqdor), `price` (BIR DONA narxi to'plam qoidasi bilan), `discount` va `amount` (shu tovarning qator summasi, chegirmasiz — oddiy qatordagi `amount` kabi): to'plam narxi ichidagi tovarlarga bir xil foizda bo'lingani; `total_quantity` × `price` = `amount` (bir dona narxi 2 xonagacha yaxlitlanadi — aniq pul `amount` da), to'langani = `amount` − `discount`, yig'indisi = to'plam qatorining `amount` − `discount`. To'plam ichidagilar yig'indisidan QIMMAT bo'lsa ustama `price` ning ichida (`discount` 0), ARZON bo'lsa `price` do'kon narxida va farq `discount` da. `unit_price` — tovarning do'kondagi o'z narxi (ustamasiz). Tortib olishda (`/branch-data/{kod}/sales`, `/branch-data/{kod}/returns`) `bundle.items[]` da ham xuddi shu kalitlar. «Qo'sh» (`ADD`): 1C qoldiqqa qutidagi tovarni QO'SHMAYDI; sotuvda hech narsa ayirilmaydi."],
        response="`created`/`updated`, `detached` (olib tashlangan kodlar), `warnings[]` (bo'sh/noto'g'ri kod elementlari), `errors[]`.",
        examples=[
            EntityExample("To'plam (sovg'a to'plami)", "Do'kondagi tovarlardan 20 ta sovg'a qutisi yig'ildi: har birida 2 ta snikers va 1 ta bounti (do'kon qoldig'idan — «ayir») hamda 1 ta o'yinchoq (qoldiqqa kirmagan — «qo'sh»).",
                          {"entity_type": "PRODUCT", "items": [{
                              "external_id": "1C-SET-01", "name": "Yangi yil sovg'asi", "barcodes": ["2900000000017"], "unit": "dona",
                              "bundle": {"quantity": 20, "warehouse_external_id": "1C-WH-01", "items": [
                                  {"product_external_id": "1C-P-501", "quantity": 2, "mode": "SUBTRACT"},
                                  {"product_external_id": "1C-P-502", "quantity": 1, "mode": "SUBTRACT"},
                                  {"product_external_id": "1C-P-900", "quantity": 1, "mode": "ADD"}]}}]},
                          "Kassada «Yangi yil sovg'asi» — bitta tovar (20 ta). Snikers qoldig'i 100 bo'lsa kassa 60 ni ko'radi (40 tasi band), bounti 50 → 30. Narxini PRICE bilan yuboring. Sotilganda mijoz chekida bitta qator, fiskal chekda ichidagi tovarlar alohida."),
            EntityExample("To'plamlar sonini o'zgartirish", "Yana 5 ta quti yig'ildi (jami 25) — tarkib o'zgarmagan: `items` yubormasa ham bo'ladi.",
                          {"entity_type": "PRODUCT", "items": [{"external_id": "1C-SET-01", "name": "Yangi yil sovg'asi",
                                                               "bundle": {"quantity": 25, "warehouse_external_id": "1C-WH-01"}}]},
                          "To'plam qoldig'i 25 ga tenglanadi; «ayir» tovarlarining bandi shunga yarasha ko'payadi (qoldiq yetishi tekshiriladi)."),
            EntityExample("Tovar tavsiflari bilan (o'lcham, kafolat, davlat)", "Kiyim do'koni: o'lcham, material, kafolat va ishlab chiqarilgan davlat. Hammasi ixtiyoriy — keyin faqat bittasini yangilash ham mumkin.",
                          {"entity_type": "PRODUCT", "items": [{
                              "external_id": "1C-P-300", "name": "Erkaklar ko'ylagi", "unit": "dona",
                              "specs": {"color": "ko'k", "colors": "ko'k, oq", "material": "paxta", "size_grid": "S/M/L",
                                        "gender": "erkak", "country_of_origin": "O'zbekiston",
                                        "has_warranty": True, "warranty_months": 12,
                                        "height_mm": 720, "width_mm": 520, "weight_g": 250,
                                        "model": "K-101", "care_instructions": "30° da yuving"}}]},
                          "Tavsiflar saqlanadi (kelmagan maydon o'zgarmaydi). Admin panelda «Xususiyatlar» blokida, mijoz ilovasi katalogida `specs` (bitta tovar) va `highlights` bilan ko'rinadi."),
        ],
    ),
    Entity(
        code="PRICE", title="Narx",
        purpose="Sotuv narxi (filial yoki kompaniya bo'yicha), tarozi PLU sloti, narx bilan birga qo'shimcha shtrix-kodlar. Narx kelgach tovar kompaniya katalogida paydo bo'ladi.",
        methods={"POST": "tovar × filial bo'yicha narx yoziladi/yangilanadi; keshlar tozalanadi, kassa keyingi delta sinxronida oladi.",
                 "PATCH": "aynan shu tana — natija POST bilan bir xil."},
        keys=[
            _k("product_external_id", "ha*", "tovarning 1C kodi (*yoki `product_id`)."),
            _k("price", "ha*", "sotuv narxi `currency` da (standart — so'm). *`scale_plu` bilan kelganda ixtiyoriy — faqat slot o'rnatiladi."),
            _k("scale_plu", "yo'q", "tarozi PLU sloti 1…65535, kompaniya ichida noyob; `null`/`0` — bo'shatish. Band bo'lsa `errors[]`."),
            _k("branch_external_id", "yo'q", "filialning 1C kodi — narx shu filialga (token filialidan ustun)."),
            _k("branch_id", "yo'q", "ichki filial raqami; ikkalasi ham berilmasa token filiali; `0` — kompaniya narxi (hamma filial uchun default)."),
            _k("currency", "yo'q", "narx valyutasi, default `UZS`. `USD`, `EUR` … — narx amaldagi kurs bilan so'mga o'giriladi (asl qiymati `price_cur` da, kurs o'zgarsa o'zi qayta hisoblanadi); kurs yuklanmagan bo'lsa narx yozilmaydi — `errors[]` da `CURRENCY_RATE_MISSING`."),
            _k("barcodes", "yo'q", "tovarga qo'shiladigan shtrix-kodlar (borlari o'chirilmaydi, faqat qo'shiladi); begona kod `errors[]`, narx baribir yoziladi."),
        ],
        example={"entity_type": "PRICE", "items": [
            {"product_external_id": "1C-P-100", "price": 15000, "currency": "UZS"},
            {"product_external_id": "1C-P-100", "branch_external_id": "F-02", "price": 15500},
            {"product_external_id": "1C-P-200", "price": 92000, "scale_plu": 1234},
            {"product_external_id": "1C-P-300", "price": 10, "currency": "USD"}]},
        notes=["Narx darajalari: filial narxi → kompaniya narxi (`branch_id: 0`) → umumiy narx.",
               "Valyutadagi narx (`currency: USD` …): filial narxi filial kursi, kompaniya narxi kompaniya kursi (filialsiz) bilan so'mga o'giriladi; kassa, etiketka, mijoz ilovasi so'mdagi narxni oladi. Avval `CURRENCY_RATE` yuboring.",
               "Boshqa kompaniya tovariga narx qo'yish taqiqlanadi (`errors[]`); umumiy spravochnik tovariga har kim o'z narxini qo'yadi."],
    ),
    Entity(
        code="SHELF_LIFE", title="Yaroqlilik muddati",
        purpose="Tovarning ishlab chiqarilgan sanasi va yaroqlilik tugash sanasi — filial yoki kompaniya darajasida (narx kabi). «Muddati tugayotganlar» ro'yxati `end_date`dan hisoblanadi.",
        methods={"POST": "tovar bo'yicha sanalar yoziladi/yangilanadi; tovar `updated_at` tegadi — kassa keyingi delta sinxronida oladi.",
                 "PATCH": "aynan shu tana — natija POST bilan bir xil."},
        keys=[
            _k("product_external_id", "ha*", "tovarning 1C kodi (*yoki `product_id`)."),
            _k("branch_external_id", "yo'q", "filial kodi (yoki `branch_id`); `branch_id: 0` — kompaniya sanasi; ikkalasi ham yo'q — token filiali."),
            _k("production_date", "ha*", "ishlab chiqarilgan sana — ISO `YYYY-MM-DD` yoki `YYYY-MM-DDTHH:MM:SS` (vaqt e'tiborga olinmaydi) (*yoki `end_date`)."),
            _k("end_date", "ha*", "yaroqlilik tugash sanasi — ISO `YYYY-MM-DD` yoki `YYYY-MM-DDTHH:MM:SS` (vaqt e'tiborga olinmaydi) (*yoki `production_date`)."),
        ],
        example={"entity_type": "SHELF_LIFE", "items": [
            {"product_external_id": "1C-P-200", "branch_external_id": "F-02",
             "production_date": "2026-01-01T00:00:00", "end_date": "2026-02-02T23:59:59"},
            {"product_external_id": "1C-P-100", "branch_id": 0, "production_date": None, "end_date": None}]},
        notes=["Darajalar: filial sanasi → kompaniya sanasi (`branch_id: 0`) → umumiy; kassa/katalog shu kaskadda oladi.",
               "Sanalardan kamida bittasi majburiy; ikkalasi bo'sh — o'sha daraja qatori o'chiriladi.",
               "Topilmagan tovar yoki begona kompaniya filiali `errors[]` (avval PRODUCT/BRANCH yuboring). Narx kabi ommaviy."],
    ),
    Entity(
        code="STOCK", title="Qoldiq",
        purpose="Ombor qoldig'i: SURAT (`document_id` siz) yoki HUJJAT (`document_id` bilan — kirim `+`, chiqim `−`, idempotent); sarlavha `items`dan tashqarida ham.",
        methods={"POST": "surat — qoldiq shu raqamga tenglanadi (farq tarixga `ADJUSTMENT`); hujjat — qoldiqqa qo'shiladi, o'sha raqam qayta kelsa almashtiriladi.",
                 "PATCH": "hujjatni tuzatish: `document_id` + tovar + ombor + to'g'ri `quantity`; farq qatorga va qoldiqqa qo'llanadi. Qator topilmasa — POST kabi yaratiladi (`created`, `warnings[]`); `quantity: 0` bilan noma'lum qator yozilmaydi; so'rovda kelmagan qatorlar o'zgarmaydi.",
                 "DELETE": "hujjatni bekor qilish (faqat `document_id` bilan kelgani): qator «o'chirilgan» deb belgilanadi, ta'siri qoldiqdan qaytariladi; tovar+ombor berilsa faqat o'sha qator."},
        keys=[
            _k("product_external_id", "ha*", "tovarning 1C kodi (*yoki `product_id`)."),
            _k("warehouse_external_id", "ha*", "omborning 1C kodi (*yoki `warehouse_id`); ombor avval WAREHOUSE bo'lib kelgan bo'lsin."),
            _k("quantity", "ha", "suratda — absolyut qoldiq; hujjatda — kirim (`+5`) / chiqim (`-2`). Kasr mumkin (`\"45.500\"`)."),
            _k("document / documents", "yo'q", "SO'ROV ILDIZIDA: `document`/`documents` — `document_id`, `supplier_external_id`, `total_amount` (hujjat summasi), `comment`, `document_date`, `currency`; qator `amount`/`line_total`/`total_amount` — QATOR SUMMASI (ustunlik: `line_total` → `amount` → `total_amount`)."),
            _k("document_id", "yo'q", "1C hujjat raqami — element HUJJAT bo'ladi; o'zgarmas/noyob (bir hujjatda bir nechta tovar — har item'da o'sha raqam). Yangi rejimda `document_id` sarlavhadagi bilan mos."),
            _k("branch_external_id", "yo'q", "filial qo'riqchisi: ombor aynan shu filialniki ekani tekshiriladi, mos kelmasa element rad etiladi. Tavsiya: har doim yuboring."),
            _k("reason", "yo'q", "DELETE da: bekor qilish sababi (izohga yoziladi)."),
            _k("cost_price", "yo'q", "TANNARX — bir dona (kg) uchun, so'mda, ≥ 0. Kompaniya GIBRID rejimda bo'lsa kirim shu narxdagi PARTIYA bo'lib ochiladi va sotuv tannarxi partiyadan (FIFO) olinadi. Berilmasa — tovarning `cost_price` i."),
            _k("expiry_date", "yo'q", "partiyaning yaroqlilik muddati — `YYYY-MM-DD` (yoki `YYYY-MM-DDTHH:MM:SS`, vaqt e'tiborga olinmaydi)."),
            _k("received_at", "yo'q", "kirim sanasi — `YYYY-MM-DD` yoki `YYYY-MM-DDTHH:MM:SS`; partiyalar shu sana bo'yicha eng eskisidan sotiladi (FIFO). Berilmasa — so'rov kelgan vaqt. Kelajak sana qabul qilinmaydi."),
            _k("currency", "yo'q", "`cost_price` ning VALYUTASI — xalqaro kod: `USD`, `EUR`, `RUB` … (bo'sh / `UZS` — so'm, avvalgidek). Tannarx KIRIM KUNIDAGI kurs bilan so'mga o'giriladi (ombor filialining kursi, bo'lmasa kompaniya kursi), asl narx va kurs partiyada saqlanadi. O'sha kunga kurs yuklanmagan bo'lsa element yozilmaydi (`CURRENCY_RATE_MISSING`) — avval `CURRENCY_RATE` yuboring. `cost_price` siz kelsa e'tiborga olinmaydi."),
            _k("supplier_external_id", "yo'q", "TA'MINOTCHI — kontragentning 1C kodi (`CUSTOMER` → `external_id`; xaridor bo'lgan kontragent ham bo'lishi mumkin — balansi bitta). Faqat HUJJATDA (`document_id` bilan) va GIBRID rejimda: kirim hujjati ta'minotchining qarzini `total_amount` ga OSHIRADI (musbat balans — kompaniya ta'minotchiga qarzdor). Kod TOPILMASA — xato (`SUPPLIER_NOT_FOUND`): hujjatning HECH BIR qatori yozilmaydi — avval kontragentni `CUSTOMER` bilan yuboring. Bitta hujjatning hamma qatorida bir xil bo'lsin."),
            _k("total_amount", "yo'q*", "ESKI usulda: HUJJAT SUMMASI (≥ 0) — ta'minotchi qarzi aynan shu summada; `supplier_external_id` bilan MAJBURIY, hamma qatorda bir xil. Ta'minotchisiz — nazorat summasi (qatorlar yig'indisi bilan, farq — `warnings[]`). YANGI rejimda: qatordagi `total_amount` — QATOR SUMMASI; hujjat summasi — `document.total_amount`."),
            _k("comment", "yo'q", "hujjat izohi (500 belgigacha) — ta'minotchi harakatida va hujjat yozuvida ko'rinadi."),
            _k("document_date", "yo'q", "hujjat sanasi — `YYYY-MM-DD` yoki `YYYY-MM-DDTHH:MM:SS`, kelajak emas. Faqat ma'lumot (ta'minotchi harakati izohida); partiyalar tartibi `received_at` dan."),
            _k("allow_below_cost", "yo'q", "TANNARXIDAN PAST SOTISH MUMKINMI — `true` / `false` (default: mumkin, avvalgidek). `false` — shu kirimni tannarxidan past sotish TAQIQLANADI: kassa tovarni shu kirim tannarxidan arzon sotmaydi (chegirma va aksiya bilan ham). Taqiq kirim (partiya) sotilib bo'lguncha yoki `true` yuborilguncha turadi. Faqat GIBRID rejimda saqlanadi; tannarx (`cost_price`) ham berilgan bo'lishi kerak — tannarxi noma'lum kirimda taqiq hech narsani cheklamaydi."),
        ],
        example={"entity_type": "STOCK", "items": [
            {"product_external_id": "1C-P-100", "warehouse_external_id": "1C-WH-01", "quantity": 120},
            {"product_external_id": "1C-P-200", "warehouse_external_id": "1C-WH-01", "quantity": "45.500", "branch_external_id": "F-01"},
            {"product_external_id": "1C-P-100", "warehouse_external_id": "1C-WH-01", "quantity": 5, "document_id": "ПН-000123"}]},
        patch_example={"entity_type": "STOCK", "items": [
            {"document_id": "ПН-000123", "product_external_id": "1C-P-100", "warehouse_external_id": "1C-WH-01", "quantity": "4.500"}]},
        examples=[
            EntityExample("Kirim hujjati tannarx bilan (gibrid rejim)", "24 dona, bir donasi 7 000 so'mdan, muddati 2027-06-30 gacha — partiya shu ma'lumot bilan ochiladi.",
                          {"entity_type": "STOCK", "items": [
                              {"product_external_id": "1C-P-300", "warehouse_external_id": "1C-WH-01", "quantity": 24,
                               "document_id": "ПН-000124", "cost_price": 7000, "expiry_date": "2027-06-30",
                               "received_at": "2026-12-18"}]},
                          "Qoldiq +24; 7 000 so'mlik partiya ochiladi. Sotuv eng eski partiyadan chiqadi va sotuv tannarxi shu partiyadan olinadi. «1C boshqaradi» rejimida qoldiq baribir yoziladi, uchta maydon saqlanmaydi (`warnings[]`)."),
            EntityExample("Tannarxni tuzatish (hujjatni qayta yuborish)", "Hujjatda tannarx noto'g'ri kiritilgan: o'sha raqam, miqdor o'sha, narx 7 200. Xuddi shu tana `PATCH` bilan ham yuboriladi.",
                          {"entity_type": "STOCK", "items": [
                              {"document_id": "ПН-000124", "product_external_id": "1C-P-300", "warehouse_external_id": "1C-WH-01",
                               "quantity": 24, "cost_price": 7200}]},
                          "Hujjat partiyasining tannarxi 7 200 bo'ladi. Allaqachon sotilgan donalarning tannarxi o'zgarmaydi — faqat qolgani yangi narxda chiqadi."),
            EntityExample("Tannarx dollarda (gibrid rejim)", "Tovar dollarda olingan: bir donasi 7,5 USD. Kirim kunidagi kurs dasturda bo'lishi kerak (`CURRENCY_RATE`).",
                          {"entity_type": "STOCK", "items": [
                              {"product_external_id": "1C-P-300", "warehouse_external_id": "1C-WH-01", "quantity": 24,
                               "document_id": "ПН-000125", "cost_price": "7.5", "currency": "USD",
                               "received_at": "2026-12-18"}]},
                          "Kurs 12 800 bo'lsa partiya tannarxi 96 000 so'm bo'ladi; asl narx (7,5 USD) va kurs partiyada saqlanadi. O'sha kunga USD kursi yuklanmagan bo'lsa element yozilmaydi (`errors[]`, `CURRENCY_RATE_MISSING`)."),
            EntityExample("Tannarxidan past sotish taqiqlangan kirim (gibrid rejim)", "Kirim hujjati: 24 dona, tannarxi 7 000 so'm — bu kirimni tannarxidan past sotib bo'lmaydi.",
                          {"entity_type": "STOCK", "items": [
                              {"product_external_id": "1C-P-300", "warehouse_external_id": "1C-WH-01", "quantity": 24,
                               "document_id": "ПН-000126", "cost_price": 7000, "allow_below_cost": False}]},
                          "Kassalar shu tovarni 7 000 so'mdan arzon sotmaydi (keyingi katalog sinxronidan boshlab). Taqiqni olib tashlash — shu hujjatni `\"allow_below_cost\": true` bilan qayta yuboring yoki PATCH qiling."),
            EntityExample("Kirim hujjati ta'minotchi bilan (eski usul)", "Ikki tovarli kirim, ta'minotchi `1C-C-700`, hujjat summasi 258 000 so'm. Sarlavha (ta'minotchi, summa, izoh, sana) hujjatning har qatorida bir xil takrorlanadi.",
                          {"entity_type": "STOCK", "items": [
                              {"product_external_id": "1C-P-300", "warehouse_external_id": "1C-WH-01", "quantity": 24,
                               "document_id": "ПН-000127", "cost_price": 7000,
                               "supplier_external_id": "1C-C-700", "total_amount": 258000,
                               "comment": "Dekabr yuki", "document_date": "2026-12-19"},
                              {"product_external_id": "1C-P-301", "warehouse_external_id": "1C-WH-01", "quantity": 10,
                               "document_id": "ПН-000127", "cost_price": 9000,
                               "supplier_external_id": "1C-C-700", "total_amount": 258000,
                               "comment": "Dekabr yuki", "document_date": "2026-12-19"}]},
                          "Qoldiq +24 va +10, ikki partiya ochiladi; ta'minotchi balansi +258 000 (kompaniya qarzdor). Shu hujjat qayta kelsa qarz IKKI MARTA yozilmaydi; summasi o'zgargan bo'lsa faqat farq yoziladi; `DELETE` qarzni ham qaytaradi."),
            EntityExample("Hujjat sarlavhasi itemsdan tashqarida", "Sarlavha `document` da (85 000), qatorda `amount` (yoki `line_total`/`total_amount`) — qator summasi.",
                          {"entity_type": "STOCK",
                           "document": {"document_id": "D-1", "supplier_external_id": "K-1", "total_amount": 85000},
                           "items": [{"product_external_id": "P-1", "warehouse_external_id": "W-1",
                                      "document_id": "D-1", "quantity": 10, "cost_price": 7000, "amount": 70000},
                                     {"product_external_id": "P-2", "warehouse_external_id": "W-1",
                                      "document_id": "D-1", "quantity": 5, "cost_price": 3000, "amount": 15000}]},
                          "Qarz hujjat summasi bo'yicha; farq — `warnings[]`."),
        ],
        delete_example={"entity_type": "STOCK", "items": [
            {"document_id": "ПН-000123", "reason": "xato kiritilgan"}]},
        notes=["Bir paketda surat va hujjat kelsa avval surat, keyin hujjatlar qo'llanadi.",
               "YANGI REJIM: sarlavha `items`dan tashqarida `document`/`documents`; qatorda `amount` — QATOR SUMMASI; eski usul o'zgarmagan.",
               "HUJJAT SARLAVHASI (eski usul — `supplier_external_id`, `total_amount`, `comment`, `document_date` har qatorda bir xil) — faqat GIBRID rejimda va faqat hujjatda (`document_id` bilan); suratda e'tiborga olinmaydi (`warnings[]`). «1C boshqaradi» rejimida saqlanmaydi (bitta `warnings[]`), qoldiq avvalgidek yoziladi.",
               "TA'MINOTCHI QARZI IKKI MARTA HISOBLANMAYDI: qarz hujjat raqamiga bog'langan. O'sha `document_id` qayta kelsa (POST yoki PATCH) — faqat `total_amount` farqi yoziladi; ta'minotchi yoki valyuta o'zgargan bo'lsa qarz eskisidan olinib yangisiga yoziladi; `DELETE` (hujjat to'liq o'chsa) qarzni qaytaradi. Hujjatning bir qismi o'chirilsa qarz o'zgarmaydi (`warnings[]`) — yangi `total_amount` ni qayta yuboring. Sarlavhasiz tuzatish (masalan bitta qator miqdori) qarzga tegmaydi.",
               "Hujjat RAD etiladi (hamma qatori, `errors[]`): ta'minotchi topilmadi (`SUPPLIER_NOT_FOUND`), ta'minotchi `total_amount` siz keldi (`REQUIRED_FIELDS`), qatorlarda ta'minotchi / summa / valyuta har xil yoki summa / sana noto'g'ri (`INVALID_VALUE`). Paketdagi boshqa hujjatlar yoziladi.",
               "Summa valyutasi — elementdagi `currency` (bo'sh — so'm): dollarda kelgan kirim ta'minotchining DOLLARDAGI balansiga yoziladi. Nazorat summasi so'rov hujjatni TO'LIQ olib kelganda va har qatorda shu valyutadagi `cost_price` bo'lganda tekshiriladi (har qatorga 1 so'm / 0,01 yaxlitlash kechiriladi).",
               "Ta'minotchi sifatida ko'rsatilgan kontragent «ta'minotchi» deb belgilanadi (`is_supplier`), `warnings[]` da aytiladi.",
               "Surat DELETE bilan bekor qilinmaydi — yangi surat yuboriladi.",
               "Bekor qilingan hujjatdan keyin surat kelgan bo'lsa yoki qoldiq minusga tushsa — `warnings[]`; kassalar yangi qoldiqni keyingi delta sinxronida oladi.",
               "Partiya maydonlari (`cost_price`, `expiry_date`, `received_at`, `allow_below_cost`) — faqat GIBRID rejimdagi kompaniyada saqlanadi (admin panel → Kompaniyalar → «1C bilan ishlash rejimi»). «1C boshqaradi» rejimida qoldiq avvalgidek yoziladi, maydonlar saqlanmaydi va `warnings[]` da aytiladi.",
               "HUJJAT (kirim, `quantity` > 0) — shu ma'lumot bilan partiya. O'sha raqam qayta kelsa yoki PATCH qilinsa va maydon berilsa — partiyaning tannarxi / muddati / sanasi ham tuzatiladi (allaqachon sotilgan donalarning tannarxi o'zgarmaydi). Miqdor kamaytirilsa yoki hujjat DELETE qilinsa — avval SHU hujjatning partiyasidan olinadi.",
               "SURAT — qoldiq oshgan qismi shu ma'lumot bilan yangi partiya, kamaygani eng eski partiyadan (FIFO) yechiladi; suratdagi `cost_price` yana tannarxi noma'lum (0) partiyalarni to'ldiradi, ma'lum tannarxga tegmaydi. Qoldiq o'zgarmasa maydonlar ishlatilmaydi (`warnings[]`) — aniq tannarx uchun kirimni HUJJAT qilib yuboring.",
               "Tannarxidan past sotish taqiqi (`allow_below_cost: false`): kassaga tovarning ENG PAST NARXI boradi — shu ombordagi taqiqlangan ochiq kirimlarning eng qimmat tannarxi (kassa qaysi kirimdan sotilayotganini bilmaydi). Kassa chegirmani shu narxda to'xtatadi va undan past sotuvni yakunlamaydi. Hujjat miqdori kalitsiz oshsa — qo'shilgani ham taqiq bilan; qayta yuborish / PATCH taqiqni almashtiradi; SURATDA berilsa — shu tovarning shu ombordagi HAMMA ochiq kirimlariga qo'yiladi. Internetsiz yoki eski kassadan kelgan sotuv rad etilmaydi — admin panelda «Tannarxdan past» belgisi bilan ko'rinadi.",
               "Yaroqsiz qiymat (manfiy tannarx, noto'g'ri sana, noto'g'ri valyuta kodi, `allow_below_cost` da true / false dan boshqa qiymat) — o'sha element YOZILMAYDI (`errors[]`, kod `INVALID_VALUE`), paketning qolgani yoziladi.",
               "Tannarx boshqa valyutada (`currency`): partiya tannarxi baribir so'mda yuritiladi — kirim kunidagi kurs bilan o'giriladi (`received_at` kuni oxirigacha kuchga kirgan eng oxirgi kurs; `received_at` berilmasa — bugungi). Kurs keyin o'zgarsa partiya tannarxi O'ZGARMAYDI. Kurs yuklanmagan sana — `CURRENCY_RATE_MISSING`: kursni `CURRENCY_RATE` bilan (`valid_from` — o'sha sanadan kech emas) yuboring yoki tannarxni so'mda bering."],
        response="`processed`, `created`/`updated`, `warnings[]`, `errors[]`.",
    ),
    Entity(
        code="STOCK_TRANSFER", title="Ombordan omborga ko'chirish",
        purpose="Bir hujjat = bir ko'chirish: manba omborga chiqim (`TRANSFER_OUT`), qabul qiluvchiga kirim (`TRANSFER_IN`), ikkalasi bir raqam bilan. Butun hujjat yoki o'tadi, yoki umuman yozilmaydi.",
        methods={"POST": "hujjat qo'llanadi; o'sha `document_id` qayta kelsa almashtiriladi (farq qo'llanadi, ikki marta ko'chirilmaydi). Qatorda `quantity: 0` — shu tovar hujjatdan chiqadi (qoldiq manbaga qaytadi); hamma qator 0 — hujjat butunlay bekor.",
                 "PATCH": "aynan shu tana — POST bilan bir xil.",
                 "DELETE": "hujjatni bekor qilish: qatorlar «o'chirilgan» deb belgilanadi, tovar manba omborga qaytadi; `product_external_id` berilsa faqat o'sha tovar; `from_/to_` berilsa mosligi tekshiriladi."},
        keys=[
            _k("document_id", "ha", "1C ko'chirish hujjati raqami — noyob, tuzatish/bekor qilish kaliti."),
            _k("from_warehouse_external_id", "ha*", "qaysi ombordan (*yoki `from_warehouse_id`)."),
            _k("to_warehouse_external_id", "ha*", "qaysi omborga (*yoki `to_warehouse_id`); `from` ≠ `to`."),
            _k("items[].product_external_id", "ha*", "tovar (*yoki `product_id`)."),
            _k("items[].quantity", "ha", "miqdor ≥ 0, kasr mumkin; 0 — qator bekor qilinadi."),
            _k("note", "yo'q", "izoh, tarixda ko'rinadi."),
        ],
        example={"entity_type": "STOCK_TRANSFER", "items": [
            {"document_id": "PER-000123", "from_warehouse_external_id": "SKL-01", "to_warehouse_external_id": "SKL-02",
             "note": "Asosiydan filialga", "items": [{"product_external_id": "76315", "quantity": 1.5}, {"product_external_id": "1001", "quantity": 40}]}]},
        delete_example={"entity_type": "STOCK_TRANSFER", "items": [
            {"document_id": "PER-000123", "reason": "adashib boshqa omborga"}]},
        notes=["Biror qatorda tovar topilmasa, miqdor noto'g'ri bo'lsa yoki manba omborda qoldiq yetmasa — hujjat `errors[]` ga tushadi, hech narsa o'zgarmaydi.",
               "Qabul qiluvchi ombordan tovar allaqachon sotilgan bo'lsa bekor qilishda qoldiq minusga tushadi — `warnings[]`.",
               "Bekor qilingan `document_id` qayta POST kelsa yangi hujjat yoziladi."],
        response="`stocks[]` — har tovar bo'yicha ko'chirishdan keyingi qoldiq (`from_quantity`, `to_quantity`); DELETE da `updated` — belgilangan qatorlar soni (har tovar uchun 2 ta).",
    ),
    Entity(
        code="WRITE_OFF", title="Hisobdan chiqarish",
        purpose="Yaroqsiz / muddati o'tgan tovarni hisobdan chiqarish hujjati — tarixda alohida `WRITE_OFF` harakati (`1C_WRITE_OFF`), sabab bilan.",
        methods={"POST": "har tovar×ombor bo'yicha bitta harakat, qoldiq `quantity` ga kamayadi; o'sha `document_id` qayta kelsa almashtiriladi.",
                 "PATCH": "tuzatish: `quantity` — hujjatning to'g'ri miqdori (farq qoldiqqa qaytadi); `quantity: 0` — qator bekor (butun miqdor qaytadi, qator «cancelled» izohi bilan qoladi). Qator topilmasa — POST kabi yaratiladi (`created`, `warnings[]`); `0` bilan noma'lum qator yozilmaydi.",
                 "DELETE": "hujjatni bekor qilish: qator «o'chirilgan» deb belgilanadi, miqdor qoldiqqa qaytadi; tovar+ombor berilsa faqat o'sha qator."},
        keys=[
            _k("product_external_id", "ha*", "tovar (*yoki `product_id`)."),
            _k("warehouse_external_id", "ha*", "ombor (*yoki `warehouse_id`); `branch_external_id` berilsa ombor shu filialniki bo'lishi shart."),
            _k("quantity", "ha", "chiqim miqdori, > 0, kasr mumkin."),
            _k("document_id", "ha", "1C hujjat raqami — idempotentlik va tuzatish kaliti."),
            _k("reason", "yo'q", "sabab (`note` ham bo'ladi) — tarixdagi izohda, admin panelda."),
        ],
        example={"entity_type": "WRITE_OFF", "items": [
            {"product_external_id": "76315", "warehouse_external_id": "003", "quantity": 5, "document_id": "SPIS-000123", "reason": "muddati o'tgan"},
            {"product_external_id": "80211", "warehouse_external_id": "003", "quantity": 2.5, "document_id": "SPIS-000123", "reason": "sinib qolgan"}]},
        patch_example={"entity_type": "WRITE_OFF", "items": [
            {"product_external_id": "76315", "warehouse_external_id": "003", "quantity": 3, "document_id": "SPIS-000123", "reason": "3 dona yaroqsiz"}]},
        delete_example={"entity_type": "WRITE_OFF", "items": [{"document_id": "SPIS-000123", "reason": "xato kiritilgan"}]},
        notes=["Qoldiq qatori bo'lmasa yaratiladi — manfiyga ketishi mumkin (1C qanday bo'lsa shunday).",
               "O'chirilgan qator tarix, admin, X/Z hisobot va PATCH uchun yo'q hisoblanadi; o'sha raqam bilan qayta POST kelsa yangi qator."],
    ),
    Entity(
        code="SUPPLIER_RETURN", title="Ta'minotchiga qaytarish",
        purpose="Tovarni yetkazib beruvchiga qaytarish hujjati. WRITE_OFF bilan aynan bir xil ishlaydi; farqi — tarixda `SUPPLIER_RETURN` harakati (`1C_SUPPLIER_RETURN`): tovar yo'qotilmadi, qaytarildi.",
        methods={"POST": "har tovar×ombor bo'yicha harakat, qoldiq kamayadi; hujjat qayta kelsa almashtiriladi.",
                 "PATCH": "tuzatish (to'g'ri miqdor; 0 — qator bekor). Qator topilmasa — POST kabi yaratiladi (`created`, `warnings[]`); `0` bilan noma'lum qator yozilmaydi.",
                 "DELETE": "hujjatni bekor qilish — miqdor omborga qaytadi, qator belgilanadi."},
        keys=[
            _k("product_external_id", "ha*", "tovar (*yoki `product_id`)."),
            _k("warehouse_external_id", "ha*", "ombor (*yoki `warehouse_id`)."),
            _k("quantity", "ha", "qaytarilgan miqdor, > 0."),
            _k("document_id", "ha", "1C hujjat raqami."),
            _k("reason", "yo'q", "sabab / izoh."),
            _k("supplier_external_id", "yo'q", "TA'MINOTCHI — kontragentning 1C kodi (`CUSTOMER` → `external_id`; xaridor bo'lgan kontragent ham bo'lishi mumkin — balansi bitta). Faqat HUJJATDA (`document_id` bilan) va GIBRID rejimda: qaytarish hujjati ta'minotchi qarzini `total_amount` ga KAMAYTIRADI. Kod TOPILMASA — xato (`SUPPLIER_NOT_FOUND`): hujjatning HECH BIR qatori yozilmaydi — avval kontragentni `CUSTOMER` bilan yuboring. Bitta hujjatning hamma qatorida bir xil bo'lsin."),
            _k("total_amount", "yo'q*", "HUJJAT SUMMASI (hujjat valyutasida, ≥ 0) — ta'minotchi qarzi AYNAN shu summada yoziladi (ikkala tomonda bitta son bo'lsin). *`supplier_external_id` berilsa MAJBURIY. Bitta hujjatning hamma qatorida bir xil bo'lsin."),
            _k("comment", "yo'q", "hujjat izohi (500 belgigacha) — ta'minotchi harakatida va hujjat yozuvida ko'rinadi."),
            _k("document_date", "yo'q", "hujjat sanasi — `YYYY-MM-DD` yoki `YYYY-MM-DDTHH:MM:SS`, kelajak emas. Faqat ma'lumot (ta'minotchi harakati izohida)."),
            _k("currency", "yo'q", "`total_amount` ning valyutasi (bo'sh — so'm)."),
        ],
        example={"entity_type": "SUPPLIER_RETURN", "items": [
            {"product_external_id": "76315", "warehouse_external_id": "003", "quantity": 10, "document_id": "VOZ-000007", "reason": "brak partiya"}]},
        examples=[
            EntityExample("Qaytarish ta'minotchi qarzini kamaytiradi (gibrid rejim)", "10 dona ta'minotchiga qaytarildi, summasi 70 000 so'm.",
                          {"entity_type": "SUPPLIER_RETURN", "items": [
                              {"product_external_id": "76315", "warehouse_external_id": "003", "quantity": 10,
                               "document_id": "VOZ-000008", "supplier_external_id": "1C-C-700", "total_amount": 70000}]},
                          "Qoldiq −10; ta'minotchi balansi −70 000 (kompaniya qarzi kamaydi). Qayta kelsa takror yozilmaydi; `DELETE` qoldiqni ham, qarzni ham qaytaradi."),
        ],
        delete_example={"entity_type": "SUPPLIER_RETURN", "items": [{"document_id": "VOZ-000007"}]},
        notes=["Sarlavha kalitlari (`supplier_external_id`, `total_amount`, `comment`, `document_date`) — faqat GIBRID rejimda; qoidalari `STOCK` kirim hujjatidagi bilan bir xil (ta'minotchi topilmasa hujjat yozilmaydi, qayta kelgan hujjat faqat farqni yozadi). Sarlavhasiz hujjat avvalgidek — faqat qoldiq.",
               "Yangi rejim (`STOCK` 2.6.1a kabi): sarlavha `items`dan tashqarida `document`/`documents` bilan ham; eski usul o'zgarmagan."],
    ),
    Entity(
        code="SUPPLIER_PAYMENT", title="Ta'minotchi bilan pul hujjati",
        purpose="Ta'minotchiga to'langan (yoki undan qaytgan) pul — hujjat sifatida. FAQAT GIBRID rejimda: ta'minotchi balansini hujjatlar yuritadi (kirim, qaytarish, to'lov), shuning uchun har to'lov bir marta, o'z raqami bilan keladi.",
        methods={"POST": "to'lov yoziladi: ta'minotchi balansi `amount` ga kamayadi. O'sha `external_id` qayta kelsa — faqat farq (pul ikki marta hisoblanmaydi).",
                 "PATCH": "tuzatish — POST bilan bir xil ishlaydi (to'g'ri summa / ta'minotchi yuboriladi).",
                 "DELETE": "to'lovni bekor qilish — balans qaytariladi; topilmagan yoki allaqachon bekor qilingan raqam `errors[]` (`DOCUMENT_NOT_FOUND`)."},
        keys=[
            _k("external_id", "ha", "to'lov hujjatining 1C raqami — kalit, o'zgarmas va noyob (`document_id` deb ham yuborish mumkin)."),
            _k("supplier_external_id", "ha", "ta'minotchining 1C kodi (`CUSTOMER` → `external_id`). Topilmasa — xato (`SUPPLIER_NOT_FOUND`), to'lov yozilmaydi."),
            _k("amount", "ha", "summa, 0 emas. MUSBAT — kompaniya ta'minotchiga to'ladi (qarz kamayadi). MANFIY — teskari yo'nalish: ta'minotchi pul qaytardi yoki BOSHLANG'ICH QARZ (qarz oshadi)."),
            _k("currency", "yo'q", "valyuta kodi (bo'sh — so'm); to'lov shu valyutadagi balansga yoziladi."),
            _k("paid_at", "yo'q", "to'lov sanasi — `YYYY-MM-DD` yoki `YYYY-MM-DDTHH:MM:SS`, kelajak emas (`document_date` ham bo'ladi)."),
            _k("comment", "yo'q", "izoh (500 belgigacha)."),
        ],
        example={"entity_type": "SUPPLIER_PAYMENT", "items": [
            {"external_id": "РКО-000045", "supplier_external_id": "1C-C-700", "amount": 150000, "paid_at": "2026-12-19", "comment": "Bank orqali"}]},
        examples=[
            EntityExample("Boshlang'ich qarz (gibridga o'tishda)", "Gibrid rejimga o'tilgan kuni kompaniya ta'minotchiga 1 200 000 so'm qarzdor edi — manfiy summali hujjat bilan bir marta yuboriladi.",
                          {"entity_type": "SUPPLIER_PAYMENT", "items": [
                              {"external_id": "OPEN-1C-C-700", "supplier_external_id": "1C-C-700", "amount": -1200000, "comment": "Boshlang'ich qoldiq"}]},
                          "Ta'minotchi balansi +1 200 000 (kompaniya qarzdor). Raqam o'zgarmasa qayta yuborish zararsiz."),
        ],
        delete_example={"entity_type": "SUPPLIER_PAYMENT", "items": [{"external_id": "РКО-000045"}]},
        notes=["«1C boshqaradi» rejimida bu tur qabul qilinmaydi (`HYBRID_ONLY`) — u yerda ta'minotchi balansi `CUSTOMER` → `balance` bilan keladi.",
               "Dasturda (admin panel → mijoz kartasi → «Ta'minotchi hisob-kitobi» → «To'lov») kiritilgan to'lov 1C ga shu tur bilan `SP-<raqam>` bo'lib yuboriladi (3-bo'lim). Uni 1C da O'SHA raqam bilan saqlang: shu raqam qaytib kelsa dastur takror hisoblamaydi; boshqa raqam bilan qaytarilsa to'lov IKKI MARTA yoziladi.",
               "Gibrid rejimda ta'minotchi kontragentining `CUSTOMER` → `balance` / `balances` qiymati balansni O'ZGARTIRMAYDI — faqat solishtiriladi (farq bo'lsa `warnings[]`)."],
    ),
    Entity(
        code="INVENTORY_AUDIT", title="Reviziya (inventarizatsiya)",
        purpose="Reviziya natijasi hujjat sifatida: har tovar×ombor uchun tarixda `INVENTORY_AUDIT` qatori (hisobda / sanaldi / farq), qoldiq sanalgan raqamga tenglanadi.",
        methods={"POST": "sanalgan miqdor qo'llanadi (farq 0 bo'lsa ham qator qoladi); o'sha `document_id` qayta kelsa sanalgan raqam almashtiriladi.",
                 "PATCH": "tuzatish: `quantity` — to'g'ri sanalgan miqdor, farq qatorga va qoldiqqa qo'llanadi; qator topilmasa — POST kabi yaratiladi (`created`, `warnings[]`), sanalgan `0` bilan noma'lum qator yozilmaydi."},
        keys=[
            _k("product_external_id", "ha*", "tovar (*yoki `product_id`)."),
            _k("warehouse_external_id", "ha*", "ombor (*yoki `warehouse_id`); `branch_external_id` berilsa ombor shu filialniki bo'lishi shart."),
            _k("quantity", "ha", "SANALGAN miqdor (absolyut), ≥ 0, kasr mumkin."),
            _k("document_id", "ha", "reviziya hujjati raqami — kalit."),
            _k("note", "yo'q", "izoh (`reason` ham bo'ladi)."),
        ],
        example={"entity_type": "INVENTORY_AUDIT", "items": [
            {"product_external_id": "76315", "warehouse_external_id": "003", "quantity": 12.5, "document_id": "INV-000045", "note": "yillik reviziya"},
            {"product_external_id": "80211", "warehouse_external_id": "003", "quantity": 0, "document_id": "INV-000045"}]},
        patch_example={"entity_type": "INVENTORY_AUDIT", "items": [
            {"product_external_id": "76315", "warehouse_external_id": "003", "quantity": 11, "document_id": "INV-000045", "note": "qayta sanaldi"}]},
        notes=["Ro'yxatga kirmagan tovar tegilmaydi — topilmagan tovar `quantity: 0` bilan aniq yuborilsin.",
               "Reviziyaga tovar qo'shish — o'sha `document_id` bilan POST; qatorni «yo'q qilish» — sanalganni hisobdagiga tenglash."],
    ),
    Entity(
        code="CUSTOMER", title="Mijoz",
        purpose="Kontragentlar: nom, telefon, chegirma/lo'yallik kartasi, balans (multivalyuta). Kassada telefon yoki karta bo'yicha topiladi, nasiya sotuv qarzga yoziladi.",
        methods={"POST": "external_id bo'yicha upsert; `balance`/`balances` yuborilsa balans to'liq qayta yoziladi."},
        keys=[
            _k("external_id", "ha", "1C dagi kontragent kodi/GUID; sotuvda `customer_external_id` bo'lib qaytadi."),
            _k("name", "ha", "mijoz nomi / F.I.Sh."),
            _k("phone_number", "yo'q", "telefon (`+998…`) — kassada qidirish uchun."),
            _k("phone_number1", "yo'q", "qo'shimcha (ikkinchi) telefon — faqat aloqa uchun; mobil hisobga bog'lanmaydi. Kalit yo'q — o'zgarmaydi, `\"\"` — tozalanadi."),
            _k("address", "yo'q", "mijoz manzili; saqlanadi va 1C ga qayta yuborishda ishlatiladi."),
            _k("card_number", "yo'q", "chegirma/lo'yallik kartasi raqami (unikal) — kassada karta skanerida."),
            _k("balance", "yo'q", "UZS saldo: manfiy = mijoz qarzdor. Yuborilsa TezSavdo balansini to'liq qayta yozadi; `\"\"`/null — o'zgarmaydi (xato emas). `\"600 000\"`, `\"600,000\"` kabi yozuvlar ham o'qiladi."),
            _k("balances", "yo'q", "multivalyuta balanslar: `{\"UZS\": -250000, \"USD\": 120.5}` — har valyuta alohida; `UZS` kaliti asosiy `balance` ni ham tenglashtiradi."),
            _k("kind", "yo'q", "`INDIVIDUAL` yoki `CORPORATE` — global mobil hisob turi; berilmasa o'zgarmaydi."),
            _k("role", "yo'q", "`HEAD` / `MANAGER` / `STAFF` (kompaniyadagi lavozim) yoki `CUSTOMER` / `COURIER` / `SUPPLIER` (global hisob roli)."),
            _k("parent_external_id", "yo'q", "korporativ xodim bog'langan ota-mijozning 1C kodi; `\"\"` — tozalaydi."),
            _k("is_active", "yo'q", "`false` — kompaniyadagi bog'lanish INACTIVE; global hisob va boshqa kompaniyalar tegilmaydi."),
            _k("is_supplier", "yo'q", "`true` — ta'minotchi: mijoz kompaniyaga mahsulot ham yetkazib beradi (shu kompaniyada). Xaridor sifatida avvalgidek; balansni 1C boshqaradi (musbat — kompaniya ta'minotchiga qarzdor); GIBRID rejimda esa balansni HUJJATLAR yuritadi — pastdagi izohga qarang. Berilmasa o'zgarmaydi."),
            _k("company_id", "yo'q", "faqat SUPERADMIN token uchun."),
        ],
        example={"entity_type": "CUSTOMER", "items": [
            {"external_id": "1C-C-500", "name": "Aliyev Alisher", "phone_number": "+998901234567", "card_number": "CARD-0001", "address": "Toshkent, Amir Temur ko'chasi 15", "balances": {"UZS": -250000, "USD": 120.5}},
            {"external_id": "1C-C-501", "name": "MCHJ \"Do'stlik Savdo\"", "phone_number": "+998712004050", "balance": -250000, "kind": "CORPORATE"},
            {"external_id": "1C-C-502", "name": "Karimov Sardor", "phone_number": "+998935554433", "role": "HEAD", "parent_external_id": "1C-C-501"}]},
        notes=["Telefon berilgan mijoz uchun global mobil hisob va kompaniyaga bog'lanish avtomatik yaratiladi/yangilanadi — mijoz darhol «Mijozlar» ro'yxatida va mobil ilovada ko'rinadi.",
               "Admin panelda yangi mijoz qo'shilganda kompaniya 1C hisobi sozlangan bo'lsa, mijoz `kind`, `role`, `is_active`, `card_number` va ota-korporativ bo'lsa `parent_external_id` bilan `add_client` orqali 1C da ham ochiladi va 1C qaytargan `id`/`external_id` avtomatik biriktiriladi.",
               "1C `{\"error\":\"Bu kontragent mavjud!\",\"message\":\"exists\",\"external_id\":\"67\"}` qaytarsa ham bu xato emas — mavjud kod mijozga biriktiriladi.",
               "Mijoz tahrirlanganda 1C kodi mavjud bo‘lsa, o‘zgarishlar `edit_client` ga **PATCH** usulida, bir xil body + `external_id` bilan yuboriladi.",
               "Mijoz o‘chirilganda `delete_client` ga **DELETE** usulida `{\"external_id\": \"67\"}` yuboriladi; keyin lokal soft-delete.",
               "Mijozning to'lovlari va qarz o'zgarishlari 1C ga PAYMENT / SALE sifatida qaytadi (3-bo'lim).",
               "GIBRID rejimda TA'MINOTCHI kontragentining (`is_supplier`) `balance` / `balances` qiymati balansni USTIDAN YOZMAYDI — balans hujjatlar bilan yuritiladi (`STOCK` + `supplier_external_id`, `SUPPLIER_RETURN`, `SUPPLIER_PAYMENT`), aks holda bitta kirim ikki marta hisoblanardi. Qiymat faqat solishtiriladi: farq bo'lsa `warnings[]` (1C dagi va dasturdagi summa bilan). Oddiy mijoz va «1C boshqaradi» rejimi — avvalgidek."],
    ),
    Entity(
        code="PROMOTION", title="Aksiya",
        purpose="Aksiyalar kassaga sinxronlanadi va savatga avtomatik qo'llanadi. Turlar: PRODUCT (tovarga chegirma), BUY_X_GET_Y (1+1, 2+1 …), CART (savat summasi bo'yicha, sovg'a bilan), BUNDLE (to'plam narxi).",
        methods={"POST": "external_id bo'yicha upsert; tovar/kategoriya ro'yxatlari berilsa to'liq almashtiriladi, berilmasa tegilmaydi; noto'g'ri qoida `errors[]`. O'chirilgan aksiya o'sha kod bilan qayta kelsa tiklanadi (`warnings[]`).",
                 "DELETE": "aksiyani o'chirish: item'da faqat `external_id`. Yozuv `deleted_at` bilan belgilanadi (bazadan yo'qolmaydi) — admin, API ro'yxatlari va to'liq katalogda ko'rinmaydi, kassalar delta sync'da olib tashlaydi; sotuv tarixidagi `promotion_id`/`promotion_name`/`promo_discount` saqlanadi; `is_active` tegilmaydi. Topilmagan / allaqachon o'chirilgan — `errors[]` (takror DELETE zararsiz); boshqa kompaniyaniki o'chirilmaydi."},
        keys=[
            _k("external_id", "ha", "1C dagi aksiya kodi — upsert kaliti; DELETE da yagona kalit."),
            _k("name", "ha", "aksiya nomi (kassada va chekda; `receipt_text` bo'lsa chekda u)."),
            _k("kind", "yo'q", "`PRODUCT` (default) · `BUY_X_GET_Y` · `CART` · `BUNDLE`."),
            _k("scope", "yo'q", "`PRODUCTS` (default, `product_external_ids`) · `CATEGORIES` (`category_external_ids`) · `ALL` (hamma tovar)."),
            _k("product_external_ids", "yo'q", "aksiya tovarlari (1C kodlari; `product_ids` ham bo'ladi) — berilsa ro'yxat to'liq almashtiriladi; topilmagan kod `warnings[]`."),
            _k("category_external_ids", "yo'q", "scope = CATEGORIES uchun kategoriyalar (`category_ids` ham bo'ladi)."),
            _k("discount_type", "yo'q", "`PERCENT` (default) · `AMOUNT` (so'mda) · `FIXED_PRICE` (qat'iy narx, faqat PRODUCT)."),
            _k("value", "PRODUCT, BUNDLE", "chegirma qiymati (foiz / so'm / qat'iy narx); CART da chegirma; BUNDLE da to'plam narxi; BUY_X_GET_Y da kerak emas."),
            _k("min_qty", "yo'q", "PRODUCT: qatorda kamida shuncha dona bo'lsa («3 ta olsang 10%»)."),
            _k("buy_qty / get_qty", "BUY_X_GET_Y", "nechta olsa / nechtasi chegirmali: 1+1 → 1/1, 2+1 → 2/1, «3 ta olsang 2 taga» → 2/1."),
            _k("get_discount_percent", "yo'q", "BUY_X_GET_Y: «get» donalariga foiz, 100 = bepul (default), 50 = yarim narx."),
            _k("mix_and_match", "yo'q", "BUY_X_GET_Y: ro'yxatdagi turli tovarlar birga sanaladi (eng arzoni bepul)."),
            _k("max_uses", "yo'q", "BUY_X_GET_Y: bir chekda necha marta (0 = cheksiz)."),
            _k("min_amount", "CART", "savat summasi shundan boshlab (so'm)."),
            _k("max_discount", "yo'q", "PERCENT chegirmaning so'mdagi chegarasi (0 = yo'q)."),
            _k("gift_product_external_id / gift_qty", "yo'q", "CART: sovg'a tovar (savatda bo'lsa shuncha donasi bepul)."),
            _k("priority", "yo'q", "bir qatorga bir nechta aksiya to'g'ri kelsa kattasi avval."),
            _k("stackable", "yo'q", "`true` — boshqa aksiyalar bilan qo'shiladi; `false` — qatorga eng foydali bittasi."),
            _k("customer_only", "yo'q", "faqat mijoz (karta) biriktirilgan sotuvda."),
            _k("days_of_week", "yo'q", "«1,2,5» (dushanba = 1 … yakshanba = 7); bo'sh = har kuni."),
            _k("time_from / time_to", "yo'q", "«HH:MM» — kun ichidagi oraliq."),
            _k("receipt_text", "yo'q", "chekdagi matn (bo'sh — nomi)."),
            _k("start_date / end_date", "yo'q", "amal qilish muddati (ISO 8601)."),
            _k("is_active", "yo'q", "`false` — to'xtatilgan (kassaga tushmaydi)."),
            *_BRANCH_KEYS[:2],
        ],
        example={"entity_type": "PROMOTION", "items": [
            {"external_id": "1C-PROMO-01", "name": "Ichimliklarga 10%", "discount_type": "PERCENT", "value": 10, "product_external_ids": ["76315", "1001"]},
            {"external_id": "1C-PROMO-03", "name": "Sut 2+1", "kind": "BUY_X_GET_Y", "buy_qty": 2, "get_qty": 1, "product_external_ids": ["2002", "2003"], "mix_and_match": True},
            {"external_id": "1C-PROMO-04", "name": "100 000 dan oshsa 5%", "kind": "CART", "scope": "ALL", "discount_type": "PERCENT", "value": 5, "min_amount": 100000, "max_discount": 50000, "days_of_week": "1,2,3,4,5"},
            {"external_id": "1C-PROMO-05", "name": "Nonushta to'plami", "kind": "BUNDLE", "value": 25000, "product_external_ids": ["3001", "3002", "3003"]}]},
        delete_example={"entity_type": "PROMOTION", "items": [{"external_id": "1C-PROMO-01"}, {"external_id": "1C-PROMO-05"}]},
        examples=[
            EntityExample("Tovarga 10% chegirma", "Eng oddiy aksiya: ro'yxatdagi tovarlarning har donasiga foiz chegirma (`kind` yozilmasa PRODUCT).",
                          {"entity_type": "PROMOTION", "items": [{"external_id": "1C-PROMO-01", "name": "Cola 10%", "discount_type": "PERCENT", "value": 10, "product_external_ids": ["1001", "1002"]}]},
                          "Kassada: 1001 va 1002 tovarining har donasi narxidan 10% ayiriladi, chekda «Cola 10%» yoziladi."),
            EntityExample("So'mda chegirma (AMOUNT)", "Har donasiga qat'iy summa chegirma.",
                          {"entity_type": "PROMOTION", "items": [{"external_id": "1C-PROMO-02", "name": "Sutga 2 000 so'm", "discount_type": "AMOUNT", "value": 2000, "product_external_ids": ["2002"]}]},
                          "Kassada: har bir sut 2 000 so'mga arzon; 3 ta sut — 6 000 so'm chegirma."),
            EntityExample("Qat'iy aksiya narxi (FIXED_PRICE)", "Tovar oddiy narxidan qat'i nazar shu narxda sotiladi (faqat PRODUCT).",
                          {"entity_type": "PROMOTION", "items": [{"external_id": "1C-PROMO-03", "name": "Non 1 900", "discount_type": "FIXED_PRICE", "value": 1900, "product_external_ids": ["3001"]}]},
                          "Kassada: non narxi 1 900 so'm bo'ladi; farq chekda aksiya chegirmasi sifatida ko'rinadi."),
            EntityExample("«3 ta olsang 10%» (min_qty)", "Chegirma faqat qatorda kamida `min_qty` dona bo'lsa ishlaydi.",
                          {"entity_type": "PROMOTION", "items": [{"external_id": "1C-PROMO-04", "name": "3 ta qatiq — 10%", "discount_type": "PERCENT", "value": 10, "min_qty": 3, "product_external_ids": ["2003"]}]},
                          "Kassada: 2 ta qatiq — chegirma yo'q; 3 ta va undan ko'p — hammasiga 10%."),
            EntityExample("1+1 (BUY_X_GET_Y)", "Bittasini olsa bittasi bepul: `buy_qty` 1, `get_qty` 1. `value` kerak emas.",
                          {"entity_type": "PROMOTION", "items": [{"external_id": "1C-PROMO-05", "name": "Sut 1+1", "kind": "BUY_X_GET_Y", "buy_qty": 1, "get_qty": 1, "product_external_ids": ["2002"]}]},
                          "Kassada: 2 ta sut — 1 tasi bepul; 3 ta — 1 tasi bepul; 4 ta — 2 tasi bepul (har juftlikka bittadan)."),
            EntityExample("2+1 / «3 ta olsang 2 taga»", "Ikkitasini olsa uchinchisi bepul: `buy_qty` 2, `get_qty` 1. «3 ta olsang 2 taga to'la» ham aynan shu qoida.",
                          {"entity_type": "PROMOTION", "items": [{"external_id": "1C-PROMO-06", "name": "Qatiq 2+1", "kind": "BUY_X_GET_Y", "buy_qty": 2, "get_qty": 1, "product_external_ids": ["2003"]}]},
                          "Kassada: 3 ta qatiq — 1 tasi bepul (2 tasiga pul to'lanadi); 6 ta — 2 tasi bepul; 4 ta — 1 tasi bepul."),
            EntityExample("2+1 aralash (mix_and_match) va chekda ko'pi bilan 2 marta", "Ro'yxatdagi turli tovarlar birga sanaladi, eng arzoni bepul; `max_uses` — bir chekda necha marta; `receipt_text` — chekdagi yozuv.",
                          {"entity_type": "PROMOTION", "items": [{"external_id": "1C-PROMO-07", "name": "Sut-qatiq 2+1", "kind": "BUY_X_GET_Y", "buy_qty": 2, "get_qty": 1, "mix_and_match": True, "max_uses": 2, "receipt_text": "AKSIYA 2+1", "product_external_ids": ["2002", "2003"]}]},
                          "Kassada: 2 ta sut + 1 ta qatiq — eng arzoni bepul; 9 ta olsa ham faqat 2 tasi bepul (max_uses 2)."),
            EntityExample("2+1 yarim narxga (get_discount_percent)", "«Bepul» o'rniga foiz: uchinchi donaga 50% chegirma.",
                          {"entity_type": "PROMOTION", "items": [{"external_id": "1C-PROMO-08", "name": "Shokolad 2+1 (−50%)", "kind": "BUY_X_GET_Y", "buy_qty": 2, "get_qty": 1, "get_discount_percent": 50, "product_external_ids": ["4001"]}]},
                          "Kassada: 3 ta shokolad — uchinchisi yarim narxda."),
            EntityExample("Kategoriya bo'yicha 15%", "`scope: CATEGORIES` — kategoriya kodlari beriladi, tovar ro'yxati kerak emas.",
                          {"entity_type": "PROMOTION", "items": [{"external_id": "1C-PROMO-09", "name": "Ichimliklar 15%", "scope": "CATEGORIES", "discount_type": "PERCENT", "value": 15, "category_external_ids": ["CAT-DRINK"]}]},
                          "Kassada: shu kategoriyadagi har qanday tovarga 15% (keyin qo'shilgan tovarlarga ham)."),
            EntityExample("Hamma tovarga 5% — faqat dam olish kunlari 09:00–18:00", "`scope: ALL` + jadval: `days_of_week` (1 = dushanba … 7 = yakshanba), `time_from` / `time_to`.",
                          {"entity_type": "PROMOTION", "items": [{"external_id": "1C-PROMO-10", "name": "Dam olish kuni 5%", "scope": "ALL", "discount_type": "PERCENT", "value": 5, "days_of_week": "6,7", "time_from": "09:00", "time_to": "18:00"}]},
                          "Kassada: shanba va yakshanba 09:00–18:00 oralig'ida har qanday tovarga 5%; boshqa vaqtda aksiya ko'rinmaydi."),
            EntityExample("Savat 100 000 so'mdan oshsa 5% (maks 50 000)", "`kind: CART` — summa `min_amount` dan boshlab chegirma; `max_discount` so'mdagi chegara.",
                          {"entity_type": "PROMOTION", "items": [{"external_id": "1C-PROMO-11", "name": "100 000 dan 5%", "kind": "CART", "scope": "ALL", "discount_type": "PERCENT", "value": 5, "min_amount": 100000, "max_discount": 50000}]},
                          "Kassada: chek 100 000 so'mdan oshsa butun savatga 5% (ko'pi bilan 50 000 so'm); 99 000 — chegirma yo'q."),
            EntityExample("Savat 200 000 dan oshsa sovg'a", "CART + sovg'a: `gift_product_external_id` tovari savatda bo'lsa `gift_qty` donasi bepul. `value` bermasa ham bo'ladi.",
                          {"entity_type": "PROMOTION", "items": [{"external_id": "1C-PROMO-12", "name": "200 000 dan non sovg'a", "kind": "CART", "scope": "PRODUCTS", "min_amount": 200000, "gift_product_external_id": "3001", "gift_qty": 1, "product_external_ids": ["1001", "1002"]}]},
                          "Kassada: 1001/1002 tovarlar summasi 200 000 dan oshsa va savatda non bo'lsa — 1 ta non bepul."),
            EntityExample("To'plam (BUNDLE) 25 000 so'm", "Ro'yxatdagi har tovardan kamida 1 ta bo'lsa to'plam `value` narxda; necha to'plam sig'sa shuncha.",
                          {"entity_type": "PROMOTION", "items": [{"external_id": "1C-PROMO-13", "name": "Nonushta to'plami", "kind": "BUNDLE", "value": 25000, "product_external_ids": ["3001", "3002", "3003"]}]},
                          "Kassada: non + sariyog' + pishloq birga — 25 000 so'm (alohida narxlari yig'indisi o'rniga)."),
            EntityExample("Faqat mijozli sotuvda, muddat, ustuvorlik", "`customer_only` — mijoz (karta) biriktirilganda; `start_date`/`end_date` — muddat; `priority` — bir qatorga bir nechta aksiya to'g'ri kelsa kattasi avval; `stackable: false` — boshqa aksiya bilan qo'shilmaydi.",
                          {"entity_type": "PROMOTION", "items": [{"external_id": "1C-PROMO-14", "name": "Doimiy mijozga 20%", "discount_type": "PERCENT", "value": 20, "customer_only": True, "priority": 10, "stackable": False, "start_date": "2026-10-01", "end_date": "2026-10-31T23:59:59", "product_external_ids": ["1001", "2002"]}]},
                          "Kassada: faqat oktabr oyida va faqat mijoz tanlangan chekda; shu tovarga boshqa aksiya ham tushsa — eng foydalisi bittasi qo'llanadi."),
            EntityExample("Filialga xos aksiya", "`branch_external_id` berilsa aksiya faqat o'sha filial kassalariga tushadi; berilmasa — umumiy.",
                          {"entity_type": "PROMOTION", "items": [{"external_id": "1C-PROMO-15", "name": "Chilonzor 7%", "discount_type": "PERCENT", "value": 7, "branch_external_id": "F-02", "product_external_ids": ["1001"]}]},
                          "Kassada: F-02 filiali kassalarida 1001 tovariga 7%; boshqa filiallar bu aksiyani olmaydi."),
            EntityExample("To'xtatish va qayta yoqish", "`is_active: false` — aksiya saqlanadi, kassaga tushmaydi (kassalar delta sync'da olib tashlaydi); `true` — yana ishlaydi. Boshqa maydonlar tegilmaydi.",
                          {"entity_type": "PROMOTION", "items": [{"external_id": "1C-PROMO-05", "name": "Sut 1+1", "is_active": False}]},
                          "Kassada: 1+1 to'xtaydi; o'chirish (DELETE) dan farqi — ro'yxatlarda qoladi."),
            EntityExample("Tovar ro'yxatini yangilash (qayta yuborish)", "O'sha `external_id` bilan qayta yuborilsa berilgan maydonlar yangilanadi; `product_external_ids` berilsa ro'yxat TO'LIQ almashadi, berilmasa tegilmaydi.",
                          {"entity_type": "PROMOTION", "items": [{"external_id": "1C-PROMO-01", "name": "Cola 10%", "product_external_ids": ["1001"]}]},
                          "Natija: aksiya endi faqat 1001 ga tegishli (1002 chiqib ketdi); foiz, tur va boshqa maydonlar avvalgidek."),
        ],
        notes=["Kassa ustuvorlik, keyin foydaliroq aksiyani qo'llaydi; kassir chegirmasi aksiyadan keyingi summaga beriladi.",
               "To'xtatish o'chirish emas: `is_active: false` bilan POST — aksiya qoladi, kassaga tushmaydi; DELETE — ro'yxatlardan ham chiqadi, qayta POST tiklaydi.",
               "Sotuv 1C ga qaytganda har qatorda `promotion_id`, `promotion_name`, `promo_discount` bo'ladi."],
    ),
    Entity(
        code="CASHBOX", title="Kassa",
        purpose="Kassalar (naqd, karta, Click …) — to'lov qaysi kassaga tushgani shu bo'yicha; sotuv 1C ga `cashbox_external_id` bilan qaytadi.",
        methods={"POST": "external_id bo'yicha upsert; filial tokendan avtomatik."},
        keys=[
            _k("external_id", "ha", "1C kassa kodi/GUID — upsert kaliti."),
            _k("name", "ha", "kassa nomi."),
            _k("is_active", "yo'q", "`false` — vaqtincha o'chirilgan."),
            *_BRANCH_KEYS,
        ],
        example={"entity_type": "CASHBOX", "items": [{"external_id": "1C-KASSA-01", "name": "Kassa 1", "is_active": True}, {"external_id": "1C-KASSA-02", "name": "Click", "branch_external_id": "F-02"}]},
        notes=["Kassa dasturi sotuvni faqat o'z filialidagi kassa bilan yuboradi; boshqa filial kassasi bilan kelgan sotuv 400 bilan rad etiladi. Filialsiz kassa hamma uchun ochiq.",
               "Ixtiyoriy `currency` (USD, EUR …) — valyuta kassasi: valyutada savdo yoqilgan filialda valyutadagi pul shu kassada yuritiladi. Bo'sh yoki UZS — so'm (avvalgidek); kalit yuborilmasa o'zgarmaydi."],
    ),
    Entity(
        code="CURRENCY_RATE", title="Valyuta kursi",
        purpose="Valyutada savdo uchun kurslar (1 birlik valyuta necha so'm). Kurs yuklangach filialda valyutada savdo admin panelda yoqiladi; kassa savatni shu kurs bilan boshqa valyutada hisoblaydi. To'liq tavsif: docs/MULTI_CURRENCY.md.",
        methods={"POST": "kurs qo'shiladi; `external_id` bo'yicha, bo'lmasa (valyuta, filial, sana) bo'yicha qayta yuborilgani yangilanadi. Har kurs tarixda qoladi."},
        keys=[
            _k("currency", "ha", "valyuta kodi: USD, EUR, RUB … (UZS ga kurs berilmaydi)."),
            _k("rate", "ha", "1 birlik valyuta necha so'm; 0 dan katta, 6 kasrgacha."),
            _k("multiplier", "yo'q", "1C «kratnost»: kurs shuncha birlik uchun berilgan (100 RUB = 14200 → 142)."),
            _k("date", "yo'q", "qachondan amal qiladi (`YYYY-MM-DD` yoki ISO vaqt); berilmasa — hozirdan. Kelajak sana o'sha paytda kuchga kiradi."),
            _k("branch_external_id / branch_id", "yo'q", "faqat shu filial uchun; berilmasa — kompaniyaning hamma filiali."),
            _k("name", "yo'q", "valyuta nomi (ko'rsatish uchun)."),
            _k("external_id", "yo'q", "1C yozuv kodi — berilsa qayta yuborish shu qatorni yangilaydi."),
        ],
        example={"entity_type": "CURRENCY_RATE", "items": [{"currency": "USD", "rate": 12850.5, "date": "2026-11-21"}, {"currency": "RUB", "rate": 14200, "multiplier": 100}, {"currency": "USD", "rate": 12900, "branch_external_id": "F-02"}]},
        notes=["Amaldagi kurs — sanasi eng oxirgi (kelajakdagisi hali emas); filialning o'z kursi va kompaniya kursi bo'lsa — yangirog'i.",
               "Sotuv 1C ga qaytganda valyuta ishlatilgan bo'lsa `currency`, `currency_rate`, `total_amount_cur`, `items[].price_cur/amount_cur`, `payments[].currency/currency_rate/amount_cur/is_change` qo'shiladi; mavjud summalar so'mda qoladi. Oddiy sotuv payload'i o'zgarmagan.",
               "Sinov rejimida (`dry_run`) tekshirsa bo'ladi."],
    ),
    Entity(
        code="BRANCH", title="Filial",
        purpose="Filiallar — 1C o'zi yaratishi/yangilashi mumkin; sotuv 1C ga `branch_external_id` bilan qaytadi. Ixtiyoriy: fiskal modul sozlamalari.",
        methods={"POST": "external_id bo'yicha upsert (token kompaniyasiga bog'lanadi); filial o'zgargach xodimlarining keshlangan sessiyasi yangilanadi."},
        keys=[
            _k("external_id", "ha", "1C dagi filial kodi/GUID — upsert kaliti."),
            _k("name", "ha", "filial nomi."),
            _k("fiscal_base_url / fiscal_token / fiscal_port / fiscal_company_name / fiscal_inn / fiscal_address", "yo'q", "fiskal modul (E-POS) sozlamalari — berilgani yoziladi, berilmagani tegilmaydi."),
            _k("company_id", "yo'q", "faqat SUPERADMIN token uchun."),
        ],
        example={"entity_type": "BRANCH", "items": [{"external_id": "F-01", "name": "Chilonzor filiali"}, {"external_id": "F-02", "name": "Yunusobod filiali"}]},
    ),
    Entity(
        code="SALE", title="Sotuvni import qilish (1C'dan tarixiy)",
        purpose="1C'da allaqachon bo'lgan sotuvlarni TezSavdo bazasiga ko'chirish — hisobot va analitikada ko'rinadi. `external_id` bo'yicha idempotent: qayta yuborilgan sotuv dublikat bo'lmaydi.",
        methods={"POST": "har item bitta sotuv; yaroqsizlari `errors[]` ga tushadi, qolganlari yoziladi.",
                 "PATCH": "qo'llanmaydi (tahrir uchun `SALE_UPDATE`).",
                 "DELETE": "sotuvni O'CHIRISH — `POST` + `SALE_DELETE` bilan aynan bir xil: item'da `external_id` (yoki `sale_id`), ixtiyoriy `branch_external_id`, `reason`, `removed_at`, `onec_document_id`. Sotuv bekor qilinadi (tovar omborga qaytadi) va «O'chirilgan» deb belgilanadi; bazadan yo'qolmaydi. Storno uchun — `SALE_CANCEL`."},
        keys=[
            _k("external_id", "ha", "1C sotuv raqami/GUID (≤100 belgi) — idempotentlik kaliti."),
            _k("branch_external_id", "yo'q, tavsiya", "filial 1C kodi (yoki `branch_id`); berilmasa token filiali olinadi."),
            _k("warehouse_external_id", "apply_stock=true da ha", "qoldiq yechiladigan ombor 1C kodi (yoki `warehouse_id`)."),
            _k("cashbox_external_id", "yo'q", "sotuv kassasi 1C kodi (yoki `cashbox_id`)."),
            _k("customer_external_id", "yo'q", "mijoz 1C kodi (yoki `customer_id`); berilsa to'lanmagan qism qarz bo'ladi."),
            _k("cashier_1c_id", "yo'q", "kassir — foydalanuvchining «1C ID» si (yoki `cashier_id`); berilmasa kassir bo'sh qoladi, topilmasa sotuv rad etiladi — shundan keyin u hisobotda «kim sotgan» kesimida ko'rinadi."),
            _k("sold_at", "yo'q", "ISO 8601 — sotuvning haqiqiy vaqti (tarix tartibi saqlanadi)."),
            _k("total_amount / discount_amount", "yo'q", "`total`/`discount` ham qabul qilinadi; `total_amount` berilmasa Σamount − chegirma hisoblanadi (farq ±0.01 dan katta bo'lsa element rad etiladi)."),
            _k("items[]", "ha", "`product_external_id` (yoki `product_id`), `quantity`, `price`, `discount?`, `amount?` (berilmasa quantity×price), ixtiyoriy promo maydonlari."),
            _k("payments[]", "yo'q", "`payment_type` (CASH/CARD/TRANSFER/BONUS/DEBT/OTHER), `amount`, `cashbox_external_id?`; bo'sh bo'lsa to'lov yozilmaydi. 1C importida BONUS qatori mijoz bonus balansiga tegmaydi (1C o'zi yuritadi)."),
            _k("marking_codes[]", "yo'q", "markirovkali sotuvda DataMatrix kodlar."),
        ],
        example={"entity_type": "SALE", "apply_stock": False, "items": [
            {"external_id": "1C-SALE-000123", "branch_external_id": "F-01", "cashbox_external_id": "K-01",
             "warehouse_external_id": "O-01", "customer_external_id": "1C-MIJ-77", "cashier_1c_id": 45,
             "sold_at": "2026-08-01T14:32:00",
             "discount_amount": 0,
             "items": [{"product_external_id": "1732", "quantity": "2.000", "price": "100000"},
                        {"product_external_id": "1001", "quantity": "1", "price": "50000"}],
             "payments": [{"payment_type": "CASH", "amount": "250000"}]}]},
        notes=["Har qatorda `price > 0` bo'lishi shart; joriy qoldiq miqdori ham, kirim tarixi ham tekshirilmaydi (qoldiq 0 bo'lsa ham sotilaveradi). Narx yuklanmagan tovar `errors[]` bilan rad etiladi.",
               "`apply_stock` so'rov darajasida (1C o'zi boshqaradi): `false` (standart) — qoldiqqa tegilmaydi (1C STOCK'ni alohida yuboradi); `true` — qoldiq shu sotuvlar bilan kamayadi va `warehouse_external_id` majburiy.",
               "Import qilingan sotuvlar 1C navbatiga QO'YILMAYDI va `synced_to_1c=true` bo'ladi — 1C'ga qaytarib yuborilmaydi.",
               "Fiskal chek kutilmaydi (`NOT_REQUIRED`) — tarixiy sotuv uchun fiskal ma'no yo'q.",
               "Bitta so'rovda 300–500 sotuv tavsiya (maksimum ~1000); har sotuv alohida saqlanadi — bittasi xato bo'lsa qolganlari yoziladi."],
        delete_example={"entity_type": "SALE", "items": [
            {"external_id": "SALE-7821", "branch_external_id": "3", "reason": "Sinov sotuvi"}]},
        response="`sales[]` — har sotuv: `external_id`, `sale_id`, `created` yoki `duplicate: true`, `apply_stock`, `total_amount`, `cashier_id?`. `DELETE` da — `SALE_DELETE` javobi (`status`, `removed_at`, `removed_by`, `already_deleted`, `restored_stocks[]` …).",
    ),
    Entity(
        code="SALE_CANCEL", title="Sotuvni bekor qilish (storno)",
        purpose="Adashib urilgan sotuv: holati `CANCELLED` bo'ladi (o'chirilmaydi), tovar omborga qaytadi, mijoz qarzi yopiladi, hisobotlarga kirmaydi.",
        methods={"POST": "har sotuv bekor qilinadi; idempotent — qayta kelsa `already_cancelled: true`.",
                 "PATCH": "xuddi shu (qayta yuborish)."},
        keys=[
            _k("external_id", "ha*", "sotuvning POS raqami (*yoki `sale_id` — TezSavdo id si)."),
            _k("branch_external_id", "yo'q, tavsiya", "sotuv shu filialniki bo'lishi tekshiriladi."),
            _k("reason", "yo'q", "sabab (≤ 500) — panel, jurnal, kassada ko'rinadi."),
            _k("cancelled_at", "yo'q", "ISO 8601; bo'lmasa server vaqti."),
            _k("onec_document_id", "yo'q", "1C dagi storno hujjati raqami."),
        ],
        example={"entity_type": "SALE_CANCEL", "items": [
            {"external_id": "SALE-7821", "branch_external_id": "3", "reason": "Kassir xato urgan", "cancelled_at": "2026-09-08T11:42:00", "onec_document_id": "СТ-000012"}]},
        notes=["Qaytarish hujjati bor (`RETURNED`/`PARTIAL_RETURN`) sotuv bekor qilinmaydi — `errors[]`.",
               "Fiskal chek TezSavdo tomonidan bekor qilinmaydi — 1C yoki kassa fiskal moduli qiladi.",
               "1C dan kelgan bekor qilish 1C ga qaytarib yuborilmaydi."],
        response="`sales[]` — har sotuv: `status`, `already_cancelled`, `restored_stocks[]` (qaytgan qoldiq), `reversed_payments[]`, `customer_debt_reversed`.",
    ),
    Entity(
        code="SALE_DELETE", title="Sotuvni o'chirish",
        purpose="Stornodan ALOHIDA amal: sotuv bekor qilinadi (hali qilinmagan bo'lsa — tovar omborga qaytadi, mijoz qarzi yopiladi) va «O'chirilgan» deb belgilanadi. Bazadan hech narsa yo'qolmaydi: sotuv `status: CANCELLED` bilan qoladi, `removed_at` / `removed_by` / `remove_reason` to'ladi; panelda «O'chirilgan» bo'lib ko'rinadi, hisobotlarga kirmaydi.",
        methods={"POST": "har sotuv o'chiriladi; idempotent — qayta kelsa `already_deleted: true`. Xuddi shu ishni `DELETE /api/v1/sync/from-1c` + `entity_type: \"SALE\"` ham qiladi (tana shu, faqat tur nomi `SALE`)."},
        keys=[
            _k("external_id", "ha*", "sotuvning POS raqami (*yoki `sale_id` — TezSavdo id si)."),
            _k("branch_external_id", "yo'q, tavsiya", "sotuv shu filialniki bo'lishi tekshiriladi."),
            _k("reason", "yo'q", "sabab (≤ 500) — panelda va tarixda ko'rinadi."),
            _k("removed_at", "yo'q", "ISO 8601; bo'lmasa server vaqti."),
            _k("onec_document_id", "yo'q", "1C dagi hujjat raqami."),
        ],
        example={"entity_type": "SALE_DELETE", "items": [
            {"external_id": "SALE-7821", "branch_external_id": "3", "reason": "Sinov sotuvi", "removed_at": "2026-12-08T11:42:00"}]},
        notes=["Avval bekor qilingan (`SALE_CANCEL`) sotuvni ham o'chirish mumkin — ombor va pul ikkinchi marta qaytmaydi (`already_cancelled: true`, ro'yxatlar bo'sh), faqat belgi qo'yiladi.",
               "Qaytarish hujjati bor (`RETURNED`/`PARTIAL_RETURN`) sotuv ham o'chiriladi: faol qaytarishlari shu amalning o'zida bekor qilinadi (`RETURN_CANCEL` dagi qoida — tovar ombordan qayta chiqadi, qarz tiklanadi), keyin sotuv o'chiriladi; javobda `cancelled_returns[]`. Alohida `RETURN_CANCEL` yuborish shart emas. Oxirida ombor va mijoz qarzi sotuvdan OLDINGI holatda.",
               "Yo hammasi, yo hech narsa: qaytarishlardan birining fiskal cheki chiqqan bo'lsa (`fiscal_status: DONE`) sotuv o'chirilmaydi va boshqa qaytarishlariga ham tegilmaydi — `errors[]`: `…: qaytarishning fiskal cheki chiqarilgan (RET-001) — sotuvni o'chirib bo'lmaydi`.",
               "Yangi holat QO'SHILMAGAN: sotuvlarni o'qiganda `status` — `CANCELLED`; o'chirilganini `removed_at` (bo'sh emas) ko'rsatadi.",
               "Fiskal chek TezSavdo tomonidan bekor qilinmaydi. O'chirishni qaytarib bo'lmaydi.",
               "1C dan kelgan o'chirish 1C ga qaytarib yuborilmaydi; kassa / paneldan qilingani 1C ga `CANCEL`, keyin `DELETE` bo'lib boradi."],
        response="`sales[]` — `SALE_CANCEL` dagi natija (`status`, `already_cancelled`, `restored_stocks[]`, `reversed_payments[]`, `customer_debt_reversed`) + `removed_at`, `removed_by`, `remove_reason`, `already_deleted` va `cancelled_returns[]` (birga bekor qilingan qaytarishlar — har biri `RETURN_CANCEL` natijasi shaklida; qaytarishi bo'lmagan sotuvda bo'sh).",
    ),
    Entity(
        code="RETURN_CANCEL", title="Qaytarishni bekor qilish (storno)",
        purpose="Adashib qaytarilgan chek: qaytarish holati `CANCELLED` bo'ladi (o'chirilmaydi), tovar ombordan qayta chiqadi, qaytarishda yopilgan mijoz qarzi tiklanadi, pul bilan berilgan qismni kassir mijozdan qaytarib oladi; hisobotlarga kirmaydi, sotuv holati qayta hisoblanadi.",
        methods={"POST": "har qaytarish bekor qilinadi; idempotent — qayta kelsa `already_cancelled: true`.",
                 "PATCH": "xuddi shu (qayta yuborish)."},
        keys=[
            _k("external_id", "ha*", "qaytarishning POS raqami (*yoki `return_id` — TezSavdo id si)."),
            _k("branch_external_id", "yo'q, tavsiya", "asl sotuv shu filialniki bo'lishi tekshiriladi."),
            _k("reason", "yo'q", "sabab (≤ 500) — panel, jurnal, kassada ko'rinadi."),
            _k("cancelled_at", "yo'q", "ISO 8601; bo'lmasa server vaqti."),
            _k("onec_document_id", "yo'q", "1C dagi storno hujjati raqami."),
        ],
        example={"entity_type": "RETURN_CANCEL", "items": [
            {"external_id": "RET-001", "branch_external_id": "3", "reason": "Kassir adashib qaytargan", "cancelled_at": "2026-11-07T11:42:00", "onec_document_id": "СТВ-000012"}]},
        notes=["Fiskal qaytarish cheki chiqarilgan (`fiscal_status: DONE`) qaytarish bekor qilinmaydi — `errors[]`; tovar yangi chek bilan qayta sotiladi.",
               "Ombor tarixida `RETURN_CANCEL` (minus) qatori — aynan shu qaytarishda kirgan miqdor; mijoz jurnalida manfiy `CORRECTION`.",
               "1C dan kelgan bekor qilish 1C ga qaytarib yuborilmaydi; kassa/paneldan qilingani B yo'nalishda `RETURN` + `operation: CANCEL` bo'lib boradi.",
               "Pull rejimida `GET /api/v1/returns/` va `GET /branch-data/{kod}/returns` javobida `status`, `cancelled_at`, `cancelled_by`, `cancel_reason` ko'rinadi."],
        response="`returns[]` — har qaytarish: `status`, `sale_status`, `already_cancelled`, `removed_stocks[]` (chiqqan qoldiq), `reclaimed_payments[]`, `customer_debt_restored`.",
    ),
    Entity(
        code="SALE_UPDATE", title="Sotuvni tahrirlash (tarix bilan)",
        purpose="Xato urilgan sotuvni bekor qilmasdan to'g'rilash: qatorlar, to'lovlar, chegirma, mijoz, sana. Har tahrir `sale_revisions` da qoladi, `revision` oshadi.",
        methods={"POST": "faqat yuborilgan maydonlar o'zgaradi; `items[]`/`payments[]` to'liq almashadi; idempotent (`no_change: true`).",
                 "PATCH": "xuddi shu (qayta yuborish)."},
        keys=[
            _k("external_id", "ha*", "sotuvning POS raqami (*yoki `sale_id`)."),
            _k("branch_external_id", "yo'q, tavsiya", "sotuv shu filialniki ekani tekshiriladi."),
            _k("revision", "yo'q, tavsiya", "kutilgan joriy versiya — mos kelmasa tahrir rad etiladi (parallel tahrirdan himoya)."),
            _k("reason", "yo'q", "sabab (≤ 500)."),
            _k("items[]", "yo'q", "to'liq yangi qatorlar: `product_external_id` (yoki `product_id`), `quantity`, `price`, `discount`, `amount` (berilmasa `quantity×price−discount`), ixtiyoriy `promotion_id`/`promotion_name`/`promo_discount`."),
            _k("payments[]", "yo'q", "to'liq yangi to'lovlar: `payment_type` (`CASH`/`CARD`/`DEBT`…), `amount`, `cashbox_external_id` (yoki `cashbox_id`); yig'indisi jamiga teng bo'lsin."),
            _k("discount_amount / total_amount", "yo'q", "`total_amount` berilsa `Σamount − discount` ga teng bo'lishi shart."),
            _k("customer_external_id / customer_id / clear_customer", "yo'q", "mijozni almashtirish yoki olib tashlash (`clear_customer: true`)."),
            _k("sold_at", "yo'q", "ISO 8601."),
            _k("onec_document_id", "yo'q", "1C hujjat raqami."),
        ],
        example={"entity_type": "SALE_UPDATE", "items": [
            {"external_id": "SALE-7821", "branch_external_id": "3", "revision": 0, "reason": "2 kg emas, 3 kg",
             "items": [{"product_external_id": "1732", "quantity": "3.000", "price": "50000", "discount": "0"}, {"product_external_id": "1001", "quantity": "3", "price": "3000"}],
             "payments": [{"payment_type": "CASH", "amount": "150000", "cashbox_external_id": "K-01"}, {"payment_type": "DEBT", "amount": "9000"}]}]},
        notes=["`items[]` berilsa har bir qatorda `price > 0` bo'lishi shart; qoldiq miqdori ham, kirim tarixi ham tekshirilmaydi.",
               "Tahrirlanmaydi: bekor qilingan va qaytarish hujjati bor sotuv, eskirgan `revision`, begona filial kassasi, mos kelmagan summalar — `errors[]`.",
               "To'plam (sovg'a to'plami) sotilgan chek ham tahrirlanadi: to'plam `items[]` da oddiy qator (o'z kodi, `quantity` — butun son, `price`, `discount`). Ichidagi tovarlar yuborilmaydi va tahrirlanmaydi — server sotuv paytidagi tarkibdan hisoblab, omborda shu farqqa qaytaradi / chiqaradi (`stock_changes[]`). Chekda yo'q to'plam tahrir bilan qo'shilmaydi.",
               "Jami o'zgarib `payments[]` yuborilmasa: to'lov bitta bo'lsa moslashadi, ko'p bo'lsa `errors[]`.",
               "Tarix: `GET /api/v1/sales/{id}/history`."],
        response="`sales[]` — har sotuv: `revision`, `no_change`, `changed[]`, `stock_changes[]`, `customer_debt_delta`, `paid_amount`, `debt_amount`.",
    ),
    Entity(
        code="BUNDLE_BREAK", title="To'plamni sochib yuborish",
        purpose="To'plam (sovg'a to'plami) asliga qaytarildi — qutilar ochilib, ichidagi tovarlar yana alohida sotiladi. To'plamlar soni kamayadi; «ayir» (`SUBTRACT`) tovarlarining bandi bo'shaydi (kassada 98 → 100), «qo'sh» (`ADD`) tovarlari qoldiqqa QO'SHILADI (100 → 102).",
        methods={"POST": "`document_id` bo'yicha idempotent: o'sha hujjat qayta kelsa hech narsa takrorlanmaydi (`updated`, `warnings[]`)."},
        keys=[
            _k("document_id", "ha", "1C hujjat raqami (razukomplektatsiya) — idempotentlik kaliti."),
            _k("product_external_id", "ha", "to'plamning 1C kodi (`external_id` ham qabul qilinadi)."),
            _k("quantity", "ha", "nechta to'plam sochildi — butun musbat son."),
            _k("warehouse_external_id", "ha*", "to'plam turgan ombor; kompaniyada (filialda) bitta asosiy ombor bo'lsa shart emas."),
            _k("quantity_after", "yo'q", "sochilgandan keyin shu omborda qolgan to'plamlar soni. Berilsa to'plam qoldig'i shunga tenglanadi — PRODUCT bilan yuborilgan yangi son bilan tartibga bog'liq bo'lmaydi (tavsiya etiladi). Berilmasa to'plam qoldig'i `quantity` ga kamayadi."),
        ],
        example={"entity_type": "BUNDLE_BREAK", "items": [
            {"document_id": "RAZ-000015", "product_external_id": "1C-SET-01", "warehouse_external_id": "1C-WH-01",
             "quantity": 5, "quantity_after": 15}]},
        notes=["Bor to'plamdan ko'pini sochib bo'lmaydi (`quantity_after` berilmagan bo'lsa) — `errors[]`.",
               "«Qo'sh» tovarlari shu hujjat bilan qoldiqqa qo'shiladi — ular uchun alohida STOCK HUJJATI (`document_id` bilan) yubormang, aks holda ikki marta qo'shiladi. Qoldiq surati (hujjatsiz STOCK) — mumkin: u raqamni tenglaydi.",
               "Faqat «ayir» tovarli to'plamni sochish uchun PRODUCT bilan `bundle.quantity` ni kamaytirib yuborish ham yetadi (band o'zi bo'shaydi); «qo'sh» tovarlarini qoldiqqa qaytarish — faqat shu tur orqali.",
               "To'liq qoidalar — `BUNDLES.md`."],
        response="`created` (qo'llangan hujjatlar), `updated` (takror kelganlar — o'zgarishsiz), `warnings[]`, `errors[]`.",
    ),
    Entity(
        code="NO_BARCODE", title="Shtrixsiz tovarlar (etiketka navbati)",
        purpose="Shtrix-kodi yo'q (yoki etiketkasi kerak) tovarlar ro'yxati MXManager'ga: 1C tovar kodlarini yuboradi, MXManager «Shtrixsiz tovarlar» sahifasida ko'rsatib istalgan shablon bilan chop etadi. **Bazaga yozilmaydi** — vaqtinchalik navbat (Redis / xotira): MXManager olib ketgach backenddan o'chadi, chop etilgach MXManager'dan ham o'chadi.",
        methods={"POST": "navbatga qo'shish; kalit `document_id + external_id` (document_id bo'lmasa kod) — qayta yuborish kutayotgan yozuvni almashtiradi (`updated`), ikkilanmaydi."},
        keys=[
            _k("external_id", "ha", "tovarning 1C kodi (`product_external_id` ham qabul qilinadi). MXManager olganda `products` jadvalidagi karta (nom, narx, shtrix-kodlar, birlik) shu kod bo'yicha qo'shib beriladi."),
            _k("quantity", "yo'q", "nechta etiketka (standart 1, eng ko'pi 500 — ortig'i kesiladi, `warnings[]`)."),
            _k("name", "yo'q", "tovar nomi — tovar bazada topilmasa shu nom bilan chop etiladi; bazada ham yo'q, nom ham yo'q — element `errors[]` ga."),
            _k("document_id", "yo'q", "1C hujjat raqami — idempotentlik kaliti (o'sha hujjat qayta kelsa almashadi)."),
            _k("branch_external_id", "yo'q", "faqat shu filialning MXManager'i ko'rsin; berilmasa kompaniyaning hamma MXManager'lariga chiqadi (birinchi olgani chop etadi)."),
        ],
        example={"entity_type": "NO_BARCODE", "items": [
            {"external_id": "76315", "quantity": 3},
            {"external_id": "1001", "quantity": 1, "document_id": "NB-2026-0926-01", "branch_external_id": "F-01"},
            {"external_id": "9999", "name": "Yangi tovar (hali yuklanmagan)", "quantity": 2}]},
        notes=["Navbat jadvalga yozilmaydi: `GET /api/v1/sync/no-barcode` (MXManager hisobi — omborchi/menejer) olib, `POST /api/v1/sync/no-barcode/ack` bilan tasdiqlaydi — yozuv o'chadi; tasdiqlanmasa keyingi so'rovda yana keladi. `?take=true` — olish bilan o'chirish.",
               "MXManager sahifasi: «Shtrixsiz tovarlar» — istalgan shablon (etiketka yoki A4 varaq), nusxa soni `quantity` yoki 1 tadan; chop etilgach ro'yxatdan chiqadi.",
               "Tartib: avval PRODUCT (va PRICE — narx etiketkada kerak bo'lsa), keyin NO_BARCODE. Tovar hali yuklanmagan bo'lsa `name` bilan yuboring — nomi bilan chiqadi.",
               "Olinmagan navbat 30 kundan keyin (NO_BARCODE_TTL_S) o'z-o'zidan yo'qoladi; qoldiq, narx, sotuvga tegmaydi."],
        response="`created` (navbatga qo'shilganlar), `updated` (almashganlar), `warnings[]` (bazada yo'q tovar nomi bilan, kesilgan soni), `errors[]`.",
        examples=[
            EntityExample("Bir nechta tovar, 3 tadan etiketka", "Omborga shtrix-kodsiz tovar keldi — MXManager'da etiketka chiqarish kerak.",
                          {"entity_type": "NO_BARCODE", "items": [{"external_id": "76315", "quantity": 3}, {"external_id": "1001", "quantity": 3}]},
                          "MXManager «Shtrixsiz tovarlar»da 2 qator (nom, narx bazadan), har biriga 3 ta etiketka; chop etilgach yo'qoladi."),
            EntityExample("Hujjat bilan, faqat bitta filialga", "1C hujjati asosida; F-01 filialidagi MXManager ko'radi, boshqalari yo'q.",
                          {"entity_type": "NO_BARCODE", "items": [{"external_id": "76315", "quantity": 5, "document_id": "NB-2026-0926-01", "branch_external_id": "F-01"}]},
                          "O'sha hujjat qayta yuborilsa qator almashadi (`updated`), ikkita bo'lmaydi."),
            EntityExample("Bazada hali yo'q tovar — nomi bilan", "PRODUCT hali yuklanmagan, etiketka esa hozir kerak.",
                          {"entity_type": "NO_BARCODE", "items": [{"external_id": "9999", "name": "Sut 1 L (yangi)", "quantity": 2}]},
                          "`warnings[]`: bazada yo'q — MXManager yuborilgan nom bilan chop etadi (narx bo'sh)."),
        ],
    ),
    Entity(
        code="CREDIT_TARIFF", title="Kredit tarifi (nasiya)",
        purpose="Nasiya savdo kredit tariflari: foiz va oylar soni (1C `Справочник.ТарифКредита`). Faqat NASIYASAVDA kompaniyalarida ishlatiladi.",
        methods={"POST": "`external_id` (yoki mavjud nom) bo'yicha upsert: bor — yangilanadi, yo'q — yaratiladi."},
        keys=[
            _k("external_id", "yo'q*", "1C dagi tarif kodi/GUID — upsert kaliti. Berilmasa nom bo'yicha qidiriladi."),
            _k("name", "ha", "tarif nomi (≤ 120 belgi)."),
            _k("percent", "ha", "foiz (0–1000); narx `ЦенаСтандарт × (1 + percent/100)` bo'ladi."),
            _k("months", "ha", "oylar soni (1–360) — to'lov grafigi necha oyga bo'linadi."),
            _k("is_active", "yo'q", "false — tarif ro'yxatda tanlanmaydi (faol shartnomalarga ta'sir qilmaydi)."),
        ],
        example={"entity_type": "CREDIT_TARIFF", "items": [
            {"external_id": "1C-TRF-01", "name": "12 oy 15%", "percent": 15, "months": 12}]},
        notes=["Shartnoma yaratishda foiz `percent=0` yoki bo'sh kelsa tarif foizi olinadi (1C `Перерасчет()` qoidasi)."],
    ),
    Entity(
        code="INSTALLMENT", title="Nasiya shartnomasi (grafik bilan)",
        purpose="1C dan nasiya shartnomasi va to'lov grafigini yuklash: mijoz, tarif, jami/boshlang'ich to'lov/nasiya summasi, oylik to'lov, birinchi to'lov sanasi, grafik qatorlari.",
        methods={"POST": "`external_id` bo'yicha idempotent: qayta kelsa yangilanadi, grafik qatorlari almashtiriladi (to'langan qism berilmasa saqlanadi)."},
        keys=[
            _k("external_id", "ha", "1C hujjat raqami/GUID (`id` yoki `number` ham qabul qilinadi)."),
            _k("customer_id / customer_external_id", "ha*", "mijoz (mahalliy id yoki 1C kodi)."),
            _k("tariff_id / tariff_external_id", "yo'q", "tarif havolasi (avval `CREDIT_TARIFF` yuklangan bo'lsin)."),
            _k("percent", "yo'q", "foiz; berilmasa tarif foizi."),
            _k("months", "yo'q", "oylar soni; berilmasa tarif oylari."),
            _k("total_amount", "ha*", "jami summa (foiz qo'shilgan); berilmasa `paid + financed`."),
            _k("paid_amount", "yo'q", "boshlang'ich to'lov (`ВсегоОплата`), default 0."),
            _k("financed_amount / consignment", "ha*", "nasiya summasi (`Консигнация`); berilmasa `total − paid`."),
            _k("monthly_amount", "yo'q", "oylik to'lov; berilmasa grafikning birinchi qatoridan."),
            _k("first_payment_date / payment_start", "yo'q", "birinchi to'lov sanasi (`КогдаОплатить`)."),
            _k("end_date", "yo'q", "tugash sanasi (`ДатаОкончания`); berilmasa grafikdan."),
            _k("schedule[]", "yo'q", "grafik qatorlari: `due_date`/`date`, `amount`, ixtiyoriy `paid_amount`, `status`, `seq`. Berilmasa `financed_amount`, `months`, `first_payment_date` bo'yicha quriladi."),
            _k("sale_external_id / sale_id", "yo'q", "shartnoma qaysi sotuvga bog'lanishi (mavjud bo'lsa)."),
            _k("comment, status", "yo'q", "izoh (≤ 500), holat `ACTIVE` / `CLOSED` / `CANCELLED`."),
        ],
        example={"entity_type": "INSTALLMENT", "items": [
            {"external_id": "1C-NS-001", "customer_external_id": "1C-CUST-01",
             "tariff_external_id": "1C-TRF-01", "total_amount": "1150000.00", "paid_amount": "250000.00",
             "financed_amount": "900000.00", "months": 12, "percent": "15",
             "first_payment_date": "2026-02-01", "comment": "12 oy nasiya"}]},
        notes=["Grafik qatorlari yig'indisi nasiya summasiga teng bo'lishi kerak; oxirgi qator yaxlitlash qoldig'ini oladi.",
               "1C tomonidan yuborilgan shartnoma `source: 1C`, `synced_to_1c: true` bo'lib saqlanadi va qayta 1C navbatiga qo'yilmaydi."],
    ),
    Entity(
        code="PRODUCT_TAG", title="Tovar tamg'alari (nasiya)",
        purpose="Nasiya savdo tovar tamg'alari: bitta tovarga cheksiz tamg'a (kod) biriktirish / 1C `doc_id` yuklash. Mahalliy yaratilgan tamg'alarda `doc_id` bo'sh; 1C dan kelgani `doc_id` bilan saqlanadi, mavjud kodga keyin `doc_id` biriktiriladi. Faqat NASIYASAVDA kompaniyalarida ishlatiladi.",
        methods={"POST": "kod bo'yicha idempotent: yangi kod yaratiladi, bor kod shu tovarga tegishli bo'lsa `doc_id` biriktiriladi/yangilanadi (`updated`), o'zgarsiz qolsa `updated`. `doc_id` bitta 1C hujjatining id si — bir hujjatda bir nechta tamg'a bo'lishi mumkin, shu sabab bir xil `doc_id` bir nechta tamg'ada qaytishi odatiy hol."},
        keys=[
            _k("product_external_id / product_id", "ha*", "tovar (1C kodi yoki ichki id) — tamg'a shu tovarga biriktiriladi."),
            _k("tags", "ha*", "tamg'alar: kodlar ro'yxati (`[\"123…\", …]`), obyektlar (`[{\"code\": \"123…\", \"imei1\": \"356…\", \"imei2\": \"356…\", \"created_at\": \"2026-12-17T10:20:30\"}]`) yoki bitta obyekt. `doc_id` obyekt ichida shart emas — element darajasida bittasi barcha tamg'alarga beriladi (*yoki bitta `tag`/`code` maydoni)."),
            _k("tag / code / tamga", "ha*", "bitta tamg'a kodi (bitta element yuborilganda) (*yoki `tags[]`)."),
            _k("doc_id / document_id", "yo'q", "1C hujjat id si — element darajasida berilsa `tags[]` dagi barcha tamg'alarga biriktiriladi (bir hujjatda ko'p tamg'a — bir xil `doc_id` qayta-qayta yuborilishi mumkin). Har bir tamg'aga alohida kerak bo'lsa `tags[]` obyektida `doc_id` ham bo'lishi mumkin (u element darajasidagidan ustun)."),
            _k("imei1", "yo'q", "1-IMEI (qurilma identifikatori), ≤ 32 belgi, bo'shliqsiz. `tags[]` obyektida alohida yoki element darajasida umumiy bo'lishi mumkin (obyektdagi qiymat ustun). Faqat yuborilganda yoziladi; bo'sh — avvalgi qiymat qoladi."),
            _k("imei2", "yo'q", "2-IMEI (dual-SIM qurilmalar uchun), `imei1` bilan bir xil qoidalar."),
            _k("created_at", "yo'q", "1C aytgan YARATILGAN vaqt — ISO `YYYY-MM-DD` yoki `YYYY-MM-DDTHH:MM:SS` (`createdAt` / `external_created_at` ham qabul qilinadi). Berilmasa: yangi tamg'ada server vaqti, mavjudida avvalgi sana qoladi."),
        ],
        example={"entity_type": "PRODUCT_TAG", "items": [
            {"product_external_id": "1C-P-100", "doc_id": "1C-DOC-001", "tags": [
                {"code": "9815234567812345678901",
                 "imei1": "356789012345678", "imei2": "356789012345679", "created_at": "2026-12-17T10:20:30"},
                {"code": "9815234567812345678902"}]},
            {"product_external_id": "1C-P-100", "tag": "9815234567812345678903",
             "doc_id": "1C-DOC-002", "imei1": "356789012345680", "created_at": "2026-12-18"}]},
        notes=["Mahalliy panelda tamg'a algoritmi bilan generatsiya qilinadi; bu yerdan kelgan kodlar aynan saqlanadi (algoritm qo'llanmaydi).",
               "Mavjud kodga keyin `doc_id`, `imei1`, `imei2` yoki `created_at` biriktirish/yangilash mumkin — kod takror yuborilsa yangi tamg'a yaratilmaydi.",
               "`doc_id` bir 1C hujjatining id si: bitta hujjatda bir nechta tamg'a bo'ladi, shuning uchun bir xil `doc_id` bir nechta tamg'ada qaytishi mumkin — bu xato emas. Element darajasidagi `doc_id` barcha `tags[]` ga qo'llanadi; `tags[]` obyektidagi `doc_id` (ixtiyoriy) ustunlik qiladi.",
               "`imei1` / `imei2` / `created_at` element darajasida umumiy, `tags[]` ichidagi obyektda esa alohida beriladi; yaroqsiz qiymat o'sha tamg'ani o'tkazib yuboradi (`errors[]`), qolganlari yoziladi.",
               "Kod boshqa tovarga tegishli bo'lsa rad etiladi (`errors[]`).",
               "`PRODUCT` va `INSTALLMENT` ichidagi `tags` ham xuddi shu maydonlarni qabul qiladi."],
        response="`created` (yangi kodlar), `updated` (mavjud / `doc_id` biriktirilganlar), `errors[]`.",
    ),
]

BY_CODE: dict[str, Entity] = {e.code: e for e in ENTITIES}

# Har usul qaysi turlarni qabul qiladi (routes.py bilan bir xil ro'yxat)
METHOD_ENTITIES: dict[str, list[str]] = {
    "POST": [e.code for e in ENTITIES],
    "PATCH": ["STOCK", "WRITE_OFF", "SUPPLIER_RETURN", "INVENTORY_AUDIT", "PRICE", "STOCK_TRANSFER", "SALE_CANCEL", "RETURN_CANCEL", "SALE_UPDATE",
              "SUPPLIER_PAYMENT"],
    "DELETE": ["WRITE_OFF", "SUPPLIER_RETURN", "STOCK", "STOCK_TRANSFER", "PROMOTION", "SALE", "SUPPLIER_PAYMENT"],
}

METHOD_INTRO: dict[str, str] = {
    "POST": "Yangi yozuvlar va yangilanishlar: har element `external_id` (hujjatlarda `document_id`) bo'yicha upsert — qayta yuborish xavfsiz. Yaroqsiz elementlar so'rovni yiqitmaydi: `errors[]`/`problems[]` ga tushadi, qolganlari yoziladi. `STOCK` / `SUPPLIER_RETURN` da `document`/`documents` bilan sarlavha `items`dan tashqarida, qator summasi esa `amount`/`line_total`/`total_amount` bilan bo'ladi.",
    "PATCH": "Hujjatni tuzatish: aynan POST tanasi, faqat usul boshqa — `quantity` hujjatning TO'G'RI miqdori (farq qatorga va qoldiqqa qo'llanadi, yangi qator yaratilmaydi). `STOCK` / `SUPPLIER_RETURN` da `document`/`documents` bilan sarlavha ham yangilanadi. PRICE, STOCK_TRANSFER, SALE_CANCEL, RETURN_CANCEL, SALE_UPDATE uchun POST bilan bir xil natija.",
    "DELETE": "Hujjatni bekor qilish: `document_id` bilan (tovar + ombor berilsa faqat o'sha qator), `quantity` kerak emas. Bazadan hech narsa o'chirilmaydi — qator «o'chirilgan» deb belgilanadi, ta'siri qoldiqdan qaytariladi; takror DELETE zararsiz. PROMOTION: aksiya `external_id` bilan yumshoq o'chiriladi (kassalardan chiqadi, tarix qoladi), qayta POST tiklaydi.",
}

RESPONSE_KEYS: list[tuple[str, str]] = [
    ("entity_type", "qayta ishlangan tur (katta harfda)."),
    ("processed", "paketdagi elementlar soni."),
    ("created / updated", "yaratilgan / yangilangan yozuvlar (PATCH va DELETE da `created` doim 0; DELETE da `updated` — belgilangan qatorlar)."),
    ("renamed", "Endi ishlatilmaydi (har doim 0)."),
    ("detached", "PRODUCT: ro'yxatdan chiqib ketgani uchun olib tashlangan shtrix-kodlar soni (0 bo'lsa maydon yo'q)."),
    ("errors[] / errors_raw[] / problems[]", "rad etilgan elementlar: o'zbekcha izoh, asl matn va tuzilgan ko'rinish (`code`, `item`, `message`)."),
    ("warnings[]", "rad etilmagan, lekin e'tiborsiz qoldirilgan narsalar (bo'sh kod, topilmagan aksiya tovari, minusga tushgan qoldiq …)."),
    ("stocks[]", "STOCK_TRANSFER: har tovar bo'yicha ko'chirishdan keyingi qoldiq."),
    ("sales[]", "SALE / SALE_CANCEL / SALE_UPDATE: har sotuv bo'yicha natija."),
    ("returns[]", "RETURN_CANCEL: har qaytarish bo'yicha natija."),
]

ORDER = "CATEGORY → BRAND → WAREHOUSE → CASHBOX → PRODUCT → PRODUCT_TAG → PRICE → SHELF_LIFE → STOCK → CUSTOMER → PROMOTION"

RULES: list[str] = [
    "Bitta so'rovda tavsiya ≤ 1000 element; PRODUCT/PRICE/STOCK/CUSTOMER bulk rejimda yoziladi.",
    "SALE importida `apply_stock` so'rov darajasida: false (standart) — qoldiqqa ta'sir yo'q, true — qoldiq shu sotuvlar bilan kamayadi (`warehouse_external_id` majburiy).",
    "TezSavdo da o'chirilgan yozuv 1C dan qayta kelsa avtomatik tiklanadi — 1C katalogning yagona manbai.",
    "Kodlar (`external_id`, shtrix-kod) normalizatsiya qilinadi: «1 732» → «1732».",
    "Narx/tovar yangilanganda kassa keshlari tozalanadi; kassalar yangilanishni `GET /api/v1/sync/catalog` (delta) orqali o'zi oladi.",
    "Huquq: ADMIN, SUPERADMIN tokeni (SUPERADMIN kompaniyani `X-Tenant-Id` yoki `company_id` bilan tanlaydi).",
]


def entities_for(method: str) -> list[Entity]:
    return [BY_CODE[c] for c in METHOD_ENTITIES.get(method.upper(), [])]


def search_terms() -> str:
    """Bosh sahifadagi qidiruv indeksi uchun: turlar va ularning kalitlari."""
    words: list[str] = []
    for e in ENTITIES:
        words.append(e.code)
        words.extend(k.name for k in e.keys)
        words.extend(x.title for x in e.examples)
    return " ".join(dict.fromkeys(words))


def fingerprint() -> str:
    """Tur hujjatlari (kalitlar, misollar, qoidalar) imzosi — MX Agent keshini reaktiv qilish uchun.
    Hujjat o'zgarsa imzo ham o'zgaradi va AI xaritasi qayta yig'iladi (deployni kutmasdan, jarayon ichida ham)."""
    payload = {
        "entities": [
            {
                "code": e.code, "title": e.title, "purpose": e.purpose, "methods": e.methods,
                "keys": [(k.name, k.required, k.desc) for k in e.keys],
                "example": e.example, "patch": e.patch_example, "delete": e.delete_example,
                "notes": e.notes, "response": e.response,
                "examples": [(x.title, x.note, x.body, x.result) for x in e.examples],
            }
            for e in ENTITIES
        ],
        "method_entities": METHOD_ENTITIES, "method_intro": METHOD_INTRO,
        "response_keys": RESPONSE_KEYS, "order": ORDER, "rules": RULES,
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def audit() -> list[str]:
    """Hujjat to'liqligini tekshiradi: hamma `entity_type` hujjatlashtirilgan, kalit/misol/usul to'liq.
    Bo'sh ro'yxat — hamma tur 100% tavsiflangan (MX Agent `api_changes` vositasi ham shuni ko'rsatadi)."""
    gaps: list[str] = []
    for e in ENTITIES:
        if e.code not in BY_CODE:
            gaps.append(f"{e.code}: BY_CODE da yo'q")
        if not (e.purpose or "").strip():
            gaps.append(f"{e.code}: purpose bo'sh")
        if not e.keys:
            gaps.append(f"{e.code}: keys bo'sh")
        if not e.example:
            gaps.append(f"{e.code}: example bo'sh")
        if not e.methods:
            gaps.append(f"{e.code}: methods bo'sh")
        for method in e.method_list:
            if not e.example_for(method):
                gaps.append(f"{e.code}: {method} misoli yo'q")
    for method, codes in METHOD_ENTITIES.items():
        for code in codes:
            if code not in BY_CODE:
                gaps.append(f"METHOD_ENTITIES[{method}]: {code} mavjud emas")
    try:
        from apps.sync import services as sync_services
        from apps.sync import dry_run

        for code in sync_services.UPSERT_HANDLERS:
            if code not in BY_CODE:
                gaps.append(f"UPSERT_HANDLERS: {code} hujjatlashtirilmagan")
        for code in dry_run.SUPPORTED:
            if code not in BY_CODE:
                gaps.append(f"dry_run.SUPPORTED: {code} hujjatlashtirilmagan")
    except Exception as exc:  # noqa: BLE001 — import xatosi auditni buzmasin
        gaps.append(f"sync handlerlarini tekshirib bo'lmadi: {exc}")
    return gaps
