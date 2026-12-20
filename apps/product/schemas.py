from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


# ---------- Category ----------
class CategoryBase(BaseModel):
    name: str = Field(
        description="Kategoriya nomi — POS'da tovarlarni guruhlash uchun.",
        examples=["Go'sht mahsulotlari"],
    )
    external_id: Optional[str] = Field(
        None,
        description="1C'dagi kategoriya kodi (tashqi id); tizim bo'ylab unikal. Tovar 1C'dan "
        "category_external_id bilan kelganda shu kod bo'yicha bog'lanadi.",
        examples=["1C-CAT-05"],
    )
    parent_id: Optional[int] = Field(
        None,
        description="Ota kategoriya id (daraxt tuzilishi). Berilmasa — ildiz kategoriya.",
        examples=[2],
    )
    company_id: Optional[int] = Field(
        None,
        description="Kompaniya id. ADMIN uchun berilmaydi — o'z kompaniyasi avtomatik; boshqa kompaniya "
        "ko'rsatilsa 403 COMPANY_MISMATCH. 1C (from-1c) orqali kelgan kategoriya umumiy (null).",
        examples=[17],
    )
    code: Optional[str] = Field(
        None,
        description="Kategoriya kodi (ichki/klassifikator kodi, 50 belgigacha) — 1C kodi (external_id) dan "
        "alohida. Hozircha faqat saqlanadi va ko'rsatiladi; berilmasa bo'sh.",
        examples=["01.02"],
    )


class CategoryCreate(CategoryBase):
    """Yangi kategoriya yaratish (ADMIN/MANAGER/WAREHOUSE)."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "Go'sht mahsulotlari",
                    "external_id": "1C-CAT-05",
                    "parent_id": 2,
                    "company_id": 17,
                    "code": "01.02",
                }
            ]
        }
    )


class CategoryUpdate(BaseModel):
    """Kategoriyani tahrirlash — faqat yuborilgan maydonlar o'zgaradi."""

    name: Optional[str] = Field(
        None, description="Yangi nom; berilmasa o'zgarmaydi.", examples=["Go'sht mahsulotlari"]
    )
    external_id: Optional[str] = Field(
        None, description="1C'dagi kategoriya kodi; berilmasa o'zgarmaydi.", examples=["1C-CAT-05"]
    )
    parent_id: Optional[int] = Field(
        None, description="Ota kategoriya id; berilmasa o'zgarmaydi.", examples=[2]
    )
    company_id: Optional[int] = Field(
        None,
        description="Kompaniya id. ADMIN o'z kompaniyasidan boshqasini ko'rsata olmaydi (403); "
        "berilmasa o'zgarmaydi.",
        examples=[17],
    )
    code: Optional[str] = Field(
        None, description="Kategoriya kodi; berilmasa o'zgarmaydi, \"\" — tozalash.", examples=["01.02"]
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "Go'sht mahsulotlari",
                    "external_id": "1C-CAT-05",
                    "parent_id": 2,
                    "company_id": 17,
                    "code": "01.02",
                }
            ]
        }
    )


class CategoryResponse(CategoryBase):
    id: int = Field(description="Kategoriya id (TezSavdo ichki kodi).", examples=[3])
    created_at: datetime = Field(
        description="Yaratilgan vaqt (server, Toshkent).", examples=["2026-09-09T12:30:00"]
    )

    model_config = ConfigDict(from_attributes=True)


# ---------- Brand ----------
class BrandBase(BaseModel):
    name: str = Field(description="Brend (ishlab chiqaruvchi) nomi.", examples=["Rozmetov"])
    external_id: Optional[str] = Field(
        None,
        description="1C'dagi brend kodi (tashqi id); tizim bo'ylab unikal. Tovar 1C'dan "
        "brand_external_id bilan kelganda shu kod bo'yicha bog'lanadi.",
        examples=["1C-BR-01"],
    )
    company_id: Optional[int] = Field(
        None,
        description="Kompaniya id. ADMIN uchun berilmaydi — o'z kompaniyasi avtomatik; boshqa kompaniya "
        "ko'rsatilsa 403 COMPANY_MISMATCH. 1C (from-1c) orqali kelgan brend umumiy (null).",
        examples=[17],
    )


class BrandCreate(BrandBase):
    """Yangi brend yaratish (ADMIN/MANAGER/WAREHOUSE)."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"name": "Rozmetov", "external_id": "1C-BR-01", "company_id": 17}]
        }
    )


class BrandUpdate(BaseModel):
    """Brendni tahrirlash — faqat yuborilgan maydonlar o'zgaradi."""

    name: Optional[str] = Field(
        None, description="Yangi brend nomi; berilmasa o'zgarmaydi.", examples=["Rozmetov"]
    )
    external_id: Optional[str] = Field(
        None, description="1C'dagi brend kodi; berilmasa o'zgarmaydi.", examples=["1C-BR-01"]
    )
    company_id: Optional[int] = Field(
        None,
        description="Kompaniya id. ADMIN o'z kompaniyasidan boshqasini ko'rsata olmaydi (403); "
        "berilmasa o'zgarmaydi.",
        examples=[17],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"name": "Rozmetov", "external_id": "1C-BR-01", "company_id": 17}]
        }
    )


class BrandResponse(BrandBase):
    id: int = Field(description="Brend id (TezSavdo ichki kodi).", examples=[2])
    created_at: datetime = Field(
        description="Yaratilgan vaqt (server, Toshkent).", examples=["2026-09-09T12:30:00"]
    )

    model_config = ConfigDict(from_attributes=True)


# ---------- Product ----------
class ProductBase(BaseModel):
    name: str = Field(
        description="Tovar nomi — POS ekrani va chekda shu ko'rinadi.",
        examples=["Kolbasa Doktorskaya"],
    )
    external_id: Optional[str] = Field(
        None,
        description="1C'dagi tovar kodi (tashqi id); tizim bo'ylab unikal. Sotuvda product_external_id "
        "sifatida 1C'ga qaytadi. Berilmasa null.",
        examples=["76315"],
    )
    sku: Optional[str] = Field(
        None, description="Artikul (ichki hisob kodi); ixtiyoriy.", examples=["KD-01"]
    )
    category_id: Optional[int] = Field(
        None,
        description="Kategoriya id (GET /api/v1/products/categories); berilmasa kategoriyasiz.",
        examples=[3],
    )
    brand_id: Optional[int] = Field(
        None, description="Brend id (GET /api/v1/products/brands); berilmasa brendsiz.", examples=[2]
    )
    company_id: Optional[int] = Field(
        None,
        description="Kompaniya id. ADMIN uchun berilmaydi — o'z kompaniyasi avtomatik; boshqa kompaniya "
        "ko'rsatilsa 403 COMPANY_MISMATCH. 1C (from-1c) orqali kelgan tovar umumiy spravochnik (null) — "
        "kompaniya uni o'z narxini kiritganda 'oladi'.",
        examples=[17],
    )
    unit: str = Field(
        "dona",
        description="O'lchov birligi: dona (default), kg, litr, metr va h.k. — POS'da miqdor yonida "
        "ko'rsatiladi.",
        examples=["kg"],
    )
    package_code: Optional[str] = Field(
        None,
        description="Fiskal chekdagi o'ram / o'lchov birligi kodi (tasnif.soliq.uz, IKPU ga bog'liq, "
        "masalan «dona» = 1306793). Bo'sh bo'lsa kassa fiskal moduldan IKPU bo'yicha o'zi tanlaydi.",
        examples=["1306793"],
    )
    mxik_code: Optional[str] = Field(
        None,
        description="MXIK (МХИК) — O'zbekiston soliq klassifikatori kodi (17 raqam). Fiskal chekda "
        "majburiy; hozirdan to'ldirish tavsiya etiladi.",
        examples=["02202001002000000"],
    )
    gtin: Optional[str] = Field(
        None,
        description="GTIN — xalqaro tovar kodi (shtrix-kod standarti). Markirovkali tovarda DataMatrix "
        "kod shu GTIN'ga bog'lanadi.",
        examples=["04780012345678"],
    )
    vat_rate: Decimal = Field(
        Decimal("0"),
        description="QQS (НДС) stavkasi foizda: 12 = 12%. Default 0. Fiskal chekda soliq summasi "
        "shundan hisoblanadi.",
        examples=[12],
    )
    cost_price: Optional[Decimal] = Field(
        None,
        description="Tannarx (kirim narxi), so'mda: admin paneldagi sotuv statistikasida foyda "
        "shundan hisoblanadi. Berilmasa — tovar foyda hisobiga kirmaydi.",
        examples=[6500],
    )
    min_stock: Optional[Decimal] = Field(
        None, ge=0,
        description="Minimal qoldiq: qoldiq shu songa teng yoki kam bo'lsa tovar «tugayotgan» (MXManager, "
        "GET /low-stock/). Berilmasa — filialning umumiy chegarasi (dona / kg).",
        examples=[5],
    )
    is_marked: bool = Field(
        False,
        description="true = markirovkali tovar — POS sotuvda DataMatrix kod skanerlashni talab qiladi "
        "(ASL Belgisi). Default false.",
        examples=[False],
    )
    is_weighted: bool = Field(
        False,
        description="true = tarozili tovar — miqdor kasrli (masalan 1.5 kg), tarozi PLU sloti "
        "(scale_plu) shu tovarlarga beriladi. Default false.",
        examples=[True],
    )
    is_active: bool = Field(
        True,
        description="false = tovar POS katalogidan yashiriladi (sotuvga chiqmaydi), tarixda qoladi. "
        "Default true.",
        examples=[True],
    )
    allow_negative: bool = Field(
        False,
        description="true = kassada «Qoldiqsiz sotish (minusga)» sozlamasi O'CHIRILGAN bo'lsa ham shu tovar "
        "sotiladi (qoldiq 0 bo'lsa ham, miqdor qoldiq bilan cheklanmaydi). Default false — sozlama "
        "qanday bo'lsa, shunday. 1C `PRODUCT` da `allow_negative` bilan beradi.",
        examples=[True],
    )
    specs: Optional[dict] = Field(
        None,
        description="Tovar tavsiflari — IXTIYORIY. Kalitlar: `height_mm`, `width_mm`, `depth_mm`, "
        "`diameter_mm`, `weight_g`, `volume_ml` (o'lcham); `color`, `color_code`, `colors[]`, `material`, "
        "`metal`, `metal_purity`, `metal_weight_g`, `composition`, `size_grid`; `has_warranty`, "
        "`warranty_months`, `warranty_terms`, `service_life_months`; `model`, `manufacturer`, "
        "`country_of_origin`, `serial_required`, `certificate`, `hs_code`, `packaging`, "
        "`pieces_per_pack`, `storage_conditions`, `storage_life_days`, `gender`, `age_group`, `season`, "
        "`care_instructions`, `warning`, `attributes` (obyekt), `documents` (ro'yxat). Berilmasa — "
        "o'zgarmaydi (tahrirda); javobda faqat to'ldirilganlari qaytadi.",
        examples=[{"height_mm": 120, "width_mm": 80, "color": "qizil", "material": "paxta",
                   "has_warranty": True, "warranty_months": 12}],
    )


class ProductCreate(ProductBase):
    """Yangi tovar yaratish (ADMIN/MANAGER/WAREHOUSE). Kassada ko'rinishi uchun keyin narx kiritiladi
    (POST /api/v1/products/prices)."""

    barcodes: list[str] = Field(
        [],
        description="Shtrix-kodlar ro'yxati (bir tovarda bir nechta bo'lishi mumkin). Tizim bo'ylab "
        "unikal — biri boshqa tovarda band bo'lsa 400. Bo'sh — shtrix-kodsiz.",
        examples=[["4780012345678"]],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "Kolbasa Doktorskaya",
                    "external_id": "76315",
                    "sku": "KD-01",
                    "category_id": 3,
                    "brand_id": 2,
                    "company_id": 17,
                    "unit": "kg",
                    "mxik_code": "02202001002000000",
                    "gtin": "04780012345678",
                    "vat_rate": 12,
                    "is_marked": False,
                    "is_weighted": True,
                    "is_active": True,
                    "allow_negative": False,
                    "barcodes": ["4780012345678"],
                }
            ]
        }
    )


class ProductUpdate(BaseModel):
    """Tovarni tahrirlash (PATCH/PUT /api/v1/products/{id}, PATCH /api/v1/products/by-external/{1C kodi}):
    faqat yuborilgan maydonlar o'zgaradi; kategoriya/brend id yoki 1C kodi bilan; shtrix-kodlar to'liq
    ro'yxat (barcodes) yoki qo'shish/olib tashlash (add_barcodes/remove_barcodes) bilan. O'zgarish bo'lsa
    updated_at yangilanadi — kassalar keyingi delta sinxronizatsiyada oladi; shtrix-kod keshlari tozalanadi."""

    name: Optional[str] = Field(
        None, description="Tovar nomi; berilmasa o'zgarmaydi.", examples=["Kolbasa Doktorskaya"]
    )
    external_id: Optional[str] = Field(
        None, description="1C'dagi tovar kodi (tizim bo'ylab unikal); berilmasa o'zgarmaydi.",
        examples=["76315"],
    )
    sku: Optional[str] = Field(None, description="Artikul; berilmasa o'zgarmaydi.", examples=["KD-01"])
    category_id: Optional[int] = Field(
        None, description="Kategoriya id; berilmasa o'zgarmaydi.", examples=[3]
    )
    brand_id: Optional[int] = Field(None, description="Brend id; berilmasa o'zgarmaydi.", examples=[2])
    company_id: Optional[int] = Field(
        None,
        description="Kompaniya id. ADMIN o'z kompaniyasidan boshqasini ko'rsata olmaydi (403); "
        "berilmasa o'zgarmaydi.",
        examples=[17],
    )
    unit: Optional[str] = Field(
        None, description="O'lchov birligi (dona, kg, litr...); berilmasa o'zgarmaydi.", examples=["kg"]
    )
    mxik_code: Optional[str] = Field(
        None, description="MXIK kodi; berilmasa o'zgarmaydi.", examples=["02202001002000000"]
    )
    package_code: Optional[str] = Field(
        None, description="Fiskal o'ram / o'lchov birligi kodi; berilmasa o'zgarmaydi.", examples=["1306793"]
    )
    gtin: Optional[str] = Field(
        None, description="GTIN; berilmasa o'zgarmaydi.", examples=["04780012345678"]
    )
    vat_rate: Optional[Decimal] = Field(
        None, description="QQS stavkasi foizda (12 = 12%); berilmasa o'zgarmaydi.", examples=[12]
    )
    cost_price: Optional[Decimal] = Field(
        None, description="Tannarx (kirim narxi), so'mda; berilmasa o'zgarmaydi.", examples=[6500]
    )
    min_stock: Optional[Decimal] = Field(
        None, ge=0,
        description="Minimal qoldiq («tugayotgan» chegarasi); berilmasa o'zgarmaydi, null — umumiy chegaraga qaytadi.",
        examples=[5],
    )
    is_marked: Optional[bool] = Field(
        None, description="Markirovkali tovarmi; berilmasa o'zgarmaydi.", examples=[False]
    )
    is_weighted: Optional[bool] = Field(
        None, description="Tarozili tovarmi; berilmasa o'zgarmaydi.", examples=[True]
    )
    is_active: Optional[bool] = Field(
        None, description="false = POS katalogidan yashirish; berilmasa o'zgarmaydi.", examples=[True]
    )
    allow_negative: Optional[bool] = Field(
        None,
        description="true = kassada «Qoldiqsiz sotish (minusga)» sozlamasi o'chiq bo'lsa ham shu tovar sotiladi "
        "(qoldiq 0 bo'lsa ham); berilmasa o'zgarmaydi.",
        examples=[True],
    )
    category_external_id: Optional[str] = Field(
        None,
        description="Kategoriyaning 1C kodi — category_id o'rniga (ikkalasi berilsa kod ustun). "
        "Topilmasa 404 CATEGORY_NOT_FOUND. Bo'sh satr \"\" — kategoriyani olib tashlash.",
        examples=["CAT-01"],
    )
    brand_external_id: Optional[str] = Field(
        None,
        description="Brendning 1C kodi — brand_id o'rniga (ikkalasi berilsa kod ustun). "
        "Topilmasa 404 BRAND_NOT_FOUND. Bo'sh satr \"\" — brendni olib tashlash.",
        examples=["BR-01"],
    )
    specs: Optional[dict] = Field(
        None,
        description="Tovar tavsiflari (o'lcham, material, kafolat, model…) — ProductCreate dagi kalitlar. "
        "Faqat yuborilgan kalitlar o'zgaradi; berilmasa — tegilmaydi.",
        examples=[{"warranty_months": 24, "color": "qizil"}],
    )
    barcodes: Optional[list[str]] = Field(
        None,
        description="Shtrix-kodlarning TO'LIQ yangi ro'yxati: ro'yxatda yo'qlari qo'shiladi, tovardagi "
        "ortiqchalari olib tashlanadi; berilmasa o'zgarmaydi. Kod boshqa tovarda band bo'lsa 400 BARCODE_TAKEN, "
        "hech narsa o'zgarmaydi.",
        examples=[["4780012345678", "4780012345685"]],
    )
    add_barcodes: list[str] = Field(
        [],
        description="Faqat qo'shiladigan shtrix-kodlar (mavjudlari qoladi). Tovarda allaqachon bo'lsa e'tiborsiz.",
        examples=[["4780012345685"]],
    )
    remove_barcodes: list[str] = Field(
        [],
        description="Faqat olib tashlanadigan shtrix-kodlar. Tovarda bo'lmasa e'tiborsiz.",
        examples=[["4780012345600"]],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "Kolbasa Doktorskaya",
                    "external_id": "76315",
                    "sku": "KD-01",
                    "category_id": 3,
                    "brand_id": 2,
                    "company_id": 17,
                    "unit": "kg",
                    "mxik_code": "02202001002000000",
                    "gtin": "04780012345678",
                    "vat_rate": 12,
                    "is_marked": False,
                    "is_weighted": True,
                    "is_active": True,
                    "category_external_id": "CAT-01",
                    "brand_external_id": "BR-01",
                    "barcodes": ["4780012345678", "4780012345685"],
                    "add_barcodes": [],
                    "remove_barcodes": [],
                }
            ]
        }
    )


class ProductBarcodeResponse(BaseModel):
    id: int = Field(description="Shtrix-kod yozuvi id.", examples=[1])
    barcode: str = Field(description="Shtrix-kod (EAN-13 va h.k.).", examples=["4780012345678"])

    model_config = ConfigDict(from_attributes=True)


class PriceResponse(BaseModel):
    id: int = Field(description="Narx qatori id.", examples=[94])
    product_id: int = Field(description="Tovar id.", examples=[1])
    branch_id: Optional[int] = Field(
        None,
        description="Filial id; null — kompaniya darajasidagi (company_id bilan) yoki umumiy narx.",
        examples=[5],
    )
    company_id: Optional[int] = Field(
        None,
        description="Narx egasi kompaniya (filial narxida ham filial kompaniyasi). null + branch_id null = "
        "hamma uchun umumiy narx.",
        examples=[17],
    )
    product_external_id: Optional[str] = Field(
        None, description="Tovarning 1C kodi; yo'q bo'lsa null.", examples=["76315"]
    )
    branch_external_id: Optional[str] = Field(
        None, description="Filialning 1C kodi; filial yoki kodi yo'q bo'lsa null.", examples=["1"]
    )
    price: Decimal = Field(description="Sotuv narxi (so'mda, 2 kasr). Narx boshqa valyutada yuklangan bo'lsa ham "
                           "shu yerda so'mdagisi (amaldagi kurs bilan o'girilgan).", examples=[50000])
    currency: str = Field(description="`price` ning valyutasi (default UZS).", examples=["UZS"])
    # Valyutadagi narx (docs/MULTI_CURRENCY.md 11): so'mdagi narxda hammasi null
    price_cur: Optional[Decimal] = Field(
        None, description="Narx boshqa valyutada yuklangan bo'lsa — asl qiymati (`price_currency` da); so'mdagi narxda null.",
        examples=[None])
    price_currency: Optional[str] = Field(
        None, description="Asl narx valyutasi (USD, EUR …); null — narx so'mda yuklangan.", examples=[None])
    currency_rate: Optional[Decimal] = Field(
        None, description="`price` qaysi kurs bilan o'girilgan (1 birlik valyuta necha so'm); so'mdagi narxda null.",
        examples=[None])
    # Tarozi PLU sloti (kompaniya bo'yicha); yo'q bo'lsa kassa external_id ni yozadi
    scale_plu: Optional[int] = Field(
        None,
        description="Tarozi PLU sloti (1…65535), kompaniya ichida noyob — kassa taroziga shu raqamni yozadi; "
        "null bo'lsa external_id yoziladi. Faqat tarozili tovarlarga kerak.",
        examples=[1234],
    )
    created_at: datetime = Field(
        description="Yaratilgan vaqt (server).", examples=["2026-09-09T12:30:00"]
    )
    updated_at: Optional[datetime] = Field(
        None, description="Oxirgi o'zgartirilgan vaqt; null — o'zgarmagan.",
        examples=["2026-09-09T12:30:00"],
    )

    model_config = ConfigDict(from_attributes=True)


class ProductMxikResponse(BaseModel):
    """1C uchun yengil MXIK javobi — faqat identifikatsiya va fiskal kodlar (narx, kategoriya, rasm yo'q).
    `GET /api/v1/branch-data/{code}/mxik`."""

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(description="Tovar id (TezSavdo ichki kodi).", examples=[1])
    external_id: Optional[str] = Field(
        None, description="1C dagi tovar kodi — moslashtirish kaliti (PRODUCT.external_id).", examples=["1C-PRD-0001"]
    )
    name: str = Field(description="Tovar nomi (bazadagi).", examples=["Non buxanka"])
    sku: Optional[str] = Field(None, description="Artikul.", examples=["N-001"])
    unit: str = Field(description="O'lchov birligi.", examples=["dona"])
    barcode: Optional[str] = Field(
        None, description="Birinchi shtrix-kod (qulaylik uchun); hammasi `barcodes[]` da.", examples=["4780012345678"]
    )
    barcodes: list[str] = Field([], description="Tovarning barcha shtrix-kodlari.", examples=[["4780012345678"]])
    mxik_code: Optional[str] = Field(
        None, description="МХИК (soliq klassifikatori) kodi — admin panel/1C dan to'ldirilgan; bo'sh — null.",
        examples=["01702001001000000"],
    )
    mxik_name: Optional[str] = Field(
        None, description="MXIK kodining nomi (Tasnif ma'lumotnomasidan) — faqat `with_names=true` da to'ldiriladi.",
        examples=["Non va non mahsulotlari"],
    )
    package_code: Optional[str] = Field(None, description="Fiskal o'ram (упаковка) kodi.", examples=["1500284"])
    gtin: Optional[str] = Field(None, description="GTIN.", examples=["04780012345678"])
    is_marked: bool = Field(False, description="Markirovkali tovar (Asl belgisi).")
    is_active: bool = Field(True, description="Tovar POS katalogida faolmi.")
    updated_at: Optional[datetime] = Field(
        None, description="Oxirgi o'zgarish vaqti — keyingi so'rovda `updated_after` sifatida beriladi (delta).",
        examples=["2026-10-30T12:30:00"],
    )


class BundleItemOut(BaseModel):
    """To'plam (sovg'a to'plami) ichidagi bitta tovar."""
    product_id: int = Field(description="Ichidagi tovar id (oddiy tovar).", examples=[12])
    product_external_id: Optional[str] = Field(None, description="Ichidagi tovarning 1C kodi.", examples=["SNICKERS"])
    name: Optional[str] = Field(None, description="Ichidagi tovar nomi.", examples=["Snickers 50 g"])
    unit: Optional[str] = Field(None, description="O'lchov birligi.", examples=["dona"])
    quantity: Decimal = Field(description="BITTA to'plamdagi miqdori.", examples=[2])
    mode: str = Field(description="`SUBTRACT` («ayir») — do'kon qoldig'idan band qilingan; `ADD` («qo'sh») — qoldiqdan "
                                  "tashqari. Kassa uchun faqat ma'lumot (ombor hisobi serverda).", examples=["SUBTRACT"])

    model_config = ConfigDict(from_attributes=True)


class BundleOut(BaseModel):
    """To'plam tarkibi (`docs/BUNDLES.md`)."""
    items: list[BundleItemOut] = Field([], description="Ichidagi tovarlar, tartibda.")


class ProductResponse(ProductBase):
    id: int = Field(description="Tovar id (TezSavdo ichki kodi).", examples=[1])
    is_bundle: bool = Field(
        False,
        description="Tovar — TO'PLAM (sovg'a to'plami): ichida boshqa tovarlar (`bundle.items`). Kassa uni bitta qator "
        "qilib sotadi, fiskal chekda ichidagi tovarlar alohida. `GET /sync/catalog` da to'plamlar faqat `?bundles=1` "
        "bilan so'ragan kassaga (va MXManager'ga) boradi — to'plamni bilmaydigan eski kassa uni oddiy tovar deb sotib "
        "yubormasin. Eski mijozlar bu maydonni e'tiborsiz qoldiradi.",
        examples=[False],
    )
    bundle: Optional[BundleOut] = Field(
        None, description="To'plam tarkibi (katalogda va `?bundles=1` bilan so'ralgan qidiruvda); oddiy tovarda null.",
        examples=[None],
    )
    category_external_id: Optional[str] = Field(
        None, description="Kategoriyaning 1C kodi (category_id bo'yicha); yo'q bo'lsa null.",
        examples=["1C-CAT-05"],
    )
    brand_external_id: Optional[str] = Field(
        None, description="Brendning 1C kodi (brand_id bo'yicha); yo'q bo'lsa null.",
        examples=["1C-BR-01"],
    )
    created_at: datetime = Field(
        description="Yaratilgan vaqt (server, Toshkent).", examples=["2026-09-09T12:30:00"]
    )
    updated_at: Optional[datetime] = Field(
        None,
        description="Oxirgi o'zgartirilgan vaqt (narx/shtrix-kod qo'shilganda ham yangilanadi — POS delta "
        "sync uchun).",
        examples=["2026-09-09T12:30:00"],
    )
    deleted_at: Optional[datetime] = Field(
        None,
        description="O'chirilgan vaqt (soft delete). null — faol; POS delta sync'da tombstone.",
        examples=["2026-09-09T12:30:00"],
    )
    barcodes: list[ProductBarcodeResponse] = Field(
        [], description="Tovarning shtrix-kodlari.",
        examples=[[{"id": 1, "barcode": "4780012345678"}]],
    )
    prices: list[PriceResponse] = Field(
        [],
        description="Token egasiga ko'rinadigan narx qatorlari (filial → kompaniya → umumiy daraja); "
        "arxivlangan narxlar kirmaydi.",
        examples=[[{"id": 94, "product_id": 1, "branch_id": 5, "company_id": 17,
                    "product_external_id": "76315", "branch_external_id": "1",
                    "price": 50000, "currency": "UZS", "scale_plu": 1234,
                    "created_at": "2026-09-09T12:30:00", "updated_at": None}]],
    )
    image_url: Optional[str] = Field(
        None,
        description="Tovar rasmi (katta, ≤1200 px, WEBP) — public manzil (token shart emas, `?v=` versiya). "
        "Yuklash: `PUT /api/v1/products/{id}/image` (multipart `file`) yoki admin panel tovar kartasi. Rasm yo'q — null.",
        examples=["https://market.mxsoft.uz/api/v1/mobile/companies/17/products/1/image?size=large&v=1761750000"],
    )
    thumb_url: Optional[str] = Field(
        None,
        description="Thumbnail (300×300, markazdan kesilgan, WEBP) — ro'yxatlar/kartalar uchun. Rasm yo'q — null.",
        examples=["https://market.mxsoft.uz/api/v1/mobile/companies/17/products/1/image?size=thumb&v=1761750000"],
    )
    labels: Optional[list[str]] = Field(
        None,
        description="Tovar yorliqlari («Muzlatilgan», «Yangi» …) — admin panel tovar kartasida kiritiladi. Mijoz ilovasi "
        "katalogida va MXManager etiketkasida (`{{tags}}`) ko'rinadi; kassa va 1C uchun ixtiyoriy ma'lumot. "
        "Yorliq yo'q — null.",
        examples=[["Muzlatilgan", "Yangi"]],
    )

    model_config = ConfigDict(from_attributes=True)

    @field_validator("labels", mode="before")
    @classmethod
    def _labels(cls, value):
        """Bazadagi qiymat qanday bo'lsa ham javob buzilmaydi (katalog — kassaning asosiy yo'li): faqat matnli
        ro'yxat o'tadi, boshqa hamma narsa — null."""
        if not isinstance(value, (list, tuple)):
            return None
        out = [x.strip() for x in value if isinstance(x, str) and x.strip()]
        return out or None


class ProductLookupResponse(BaseModel):
    """Tovarni kod bo'yicha topish (GET /api/v1/products/lookup/{code}) — kassa
    dasturidagi omborchi kirimi uchun. `/by-barcode` dan farqi: narxi
    kiritilmagan tovar ham topiladi — kirim aynan narxi hali yo'q tovarga
    ham qilinadi. Faqat o'z kompaniyasi tovarlari."""

    id: int = Field(description="Tovar id (TezSavdo ichki kodi).", examples=[1])
    external_id: Optional[str] = Field(None, description="Tovarning 1C kodi — kirim hujjatida id_product_order.", examples=["2321"])
    name: str = Field(description="Nomi.", examples=["Gugurt"])
    unit: str = Field("dona", description="O'lchov birligi.", examples=["dona"])
    is_weighted: bool = Field(False, description="Vaznli tovar (kg).", examples=[False])
    is_active: bool = Field(True, description="Faol tovar.", examples=[True])
    barcodes: list[str] = Field([], description="Tovarning barcha shtrix-kodlari.", examples=[["4870000000011"]])
    prices: list[PriceResponse] = Field([], description="Foydalanuvchi ko'ra oladigan narx qatorlari; bo'sh — narx hali kiritilmagan.")

    model_config = ConfigDict(json_schema_extra={"examples": [{
        "id": 1, "external_id": "2321", "name": "Gugurt", "unit": "dona", "is_weighted": False,
        "is_active": True, "barcodes": ["4870000000011"], "prices": [],
    }]})


# ---------- Price ----------
class PriceUpsert(BaseModel):
    """Narx kiritish/yangilash (upsert): tovar + filial bo'yicha mavjud bo'lsa yangilanadi, aks holda
    yaratiladi. Tovar kassada faqat narx kiritilgach ko'rinadi."""

    product_id: int = Field(
        description="Tovar id (GET /api/v1/products/); topilmasa yoki boshqa kompaniyaniki bo'lsa 400.",
        examples=[1],
    )
    branch_id: Optional[int] = Field(
        None,
        description="Filial id. Berilsa — faqat shu filial narxi (o'z kompaniyangiz filiali bo'lishi shart, "
        "aks holda 400); berilmasa — token kompaniyasining barcha filiallari uchun narx "
        "(SUPERADMIN kompaniyasiz → hamma uchun umumiy narx).",
        examples=[5],
    )
    price: Decimal = Field(description="Sotuv narxi `currency` da (2 kasrgacha; so'mda — avvalgidek).", examples=[50000])
    currency: str = Field("UZS", description="Narx valyutasi; default UZS. Boshqa valyuta (USD, EUR …) — narx amaldagi "
                          "kurs bilan so'mga o'giriladi, asl qiymati `price_cur` da qoladi; kurs yuklanmagan bo'lsa 400 "
                          "CURRENCY_RATE_MISSING, kod noto'g'ri — 400 CURRENCY_INVALID.", examples=["UZS"])

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"product_id": 1, "branch_id": 5, "price": 50000, "currency": "UZS"}]
        }
    )


class BarcodeCreate(BaseModel):
    """Tovarga qo'shimcha shtrix-kod biriktirish; javobda to'liq tovar qaytadi."""

    product_id: int = Field(
        description="Tovar id (GET /api/v1/products/); topilmasa yoki boshqa kompaniyaniki bo'lsa 404.",
        examples=[1],
    )
    barcode: str = Field(
        description="Shtrix-kod (EAN-13 va h.k.); tizim bo'ylab unikal — band bo'lsa 400.",
        examples=["4780012345678"],
    )

    model_config = ConfigDict(
        json_schema_extra={"examples": [{"product_id": 1, "barcode": "4780012345678"}]}
    )
