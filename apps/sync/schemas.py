from datetime import datetime
from typing import Any, Optional, Union

from pydantic import BaseModel, ConfigDict, Field

from apps.customer.schemas import CustomerResponse
from apps.product.schemas import ProductResponse
from apps.promotion.schemas import PromotionResponse
from apps.sale.schemas import (
    ReturnCancelResponse,
    ReturnCreate,
    SaleCancelResponse,
    SaleDeleteResponse,
    SaleCreate,
    SaleImportResponse,
    SaleUpdateResponse,
)
from apps.sync.models import SyncEntityType, SyncOperation, SyncStatus
from apps.warehouse.schemas import StockResponse, WarehouseResponse


# ---------- POS -> Backend ----------
class PosSyncRequest(BaseModel):
    """POS offline to'plagan operatsiyalar to'plami (POST /api/v1/sync/pos).

    Har sotuv/qaytarish external_id bo'yicha idempotent — o'sha to'plam qayta
    yuborilsa dublikat yaratilmaydi (status duplicate). Xato elementlar
    boshqalarini to'xtatmaydi: har biri o'z natijasi bilan qaytadi.
    """

    device_uuid: Optional[str] = Field(
        None,
        description="POS qurilmaning UUID si — sinxronizatsiya jurnalida (sync_logs) to'plam qaysi qurilmadan kelganini ko'rsatadi. Berilmasa null.",
        examples=["3f9c1a7b-2d4e-4c1a-9b8e-1a2b3c4d5e6f"],
    )
    sales: list[SaleCreate] = Field(
        [],
        description="Offline to'plangan sotuvlar (har biri POST /sales/ tanasi bilan bir xil). Avval sotuvlar, keyin qaytarishlar qayta ishlanadi.",
        examples=[[{
            "external_id": "S-1788933224242-4", "branch_id": 5, "warehouse_id": 4, "cashbox_id": 1, "customer_id": 1,
            "total_amount": 75000, "discount_amount": 0, "sold_at": "2026-09-09T12:30:00",
            "items": [{"product_id": 1, "quantity": 1.5, "price": 50000, "discount": 0, "amount": 75000}],
            "payments": [{"payment_type": "CASH", "amount": 50000, "cashbox_id": 1}, {"payment_type": "DEBT", "amount": 25000, "cashbox_id": 1}],
            "marking_codes": [],
        }]],
    )
    returns: list[ReturnCreate] = Field(
        [],
        description="Offline to'plangan qaytarishlar (har biri POST /returns/ tanasi bilan bir xil). Shu to'plamdagi sotuvga sale_external_id bilan bog'lash mumkin.",
        examples=[[{
            "external_id": "R-1788933224242-4", "sale_id": None, "sale_external_id": "S-1788933224242-4",
            "total_amount": 25000, "discount_amount": 0, "reason": "Sifatsiz mahsulot", "returned_at": "2026-09-09T13:10:00",
            "items": [{"product_id": 1, "quantity": 0.5, "price": 50000, "discount": 0, "amount": 25000}],
            "payments": [{"payment_type": "CASH", "amount": 25000, "cashbox_id": 1}],
        }]],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "device_uuid": "3f9c1a7b-2d4e-4c1a-9b8e-1a2b3c4d5e6f",
                    "sales": [
                        {
                            "external_id": "S-1788933224242-4",
                            "branch_id": 5,
                            "warehouse_id": 4,
                            "cashbox_id": 1,
                            "customer_id": 1,
                            "total_amount": 75000,
                            "discount_amount": 0,
                            "sold_at": "2026-09-09T12:30:00",
                            "items": [
                                {"product_id": 1, "quantity": 1.5, "price": 50000, "discount": 0, "amount": 75000}
                            ],
                            "payments": [
                                {"payment_type": "CASH", "amount": 50000, "cashbox_id": 1},
                                {"payment_type": "DEBT", "amount": 25000, "cashbox_id": 1},
                            ],
                            "marking_codes": [],
                        }
                    ],
                    "returns": [
                        {
                            "external_id": "R-1788933224242-4",
                            "sale_id": None,
                            "sale_external_id": "S-1788933224242-4",
                            "total_amount": 25000,
                            "discount_amount": 0,
                            "reason": "Sifatsiz mahsulot",
                            "returned_at": "2026-09-09T13:10:00",
                            "items": [
                                {"product_id": 1, "quantity": 0.5, "price": 50000, "discount": 0, "amount": 25000}
                            ],
                            "payments": [
                                {"payment_type": "CASH", "amount": 25000, "cashbox_id": 1}
                            ],
                        }
                    ],
                }
            ]
        }
    )


class PosSyncResultItem(BaseModel):
    """To'plamdagi bitta sotuv/qaytarish natijasi."""

    external_id: str = Field(
        description="POS yuborgan external_id — natijani so'rovdagi element bilan bog'lash uchun.",
        examples=["S-1788933224242-4"],
    )
    status: str = Field(
        description="created — yangi yozildi; duplicate — bu external_id avval qabul qilingan (hech narsa o'zgarmadi); error — rad etildi (error/code ga qarang).",
        examples=["created"],
    )  # created | duplicate | error
    id: Optional[int] = Field(
        None,
        description="Yaratilgan yoki mavjud yozuvning TezSavdo id si; error da null.",
        examples=[8100],
    )
    # Xato: o'zbekcha izoh; asl texnik matn va barqaror kod alohida
    error: Optional[str] = Field(
        None,
        description="Xato izohi o'zbekcha (faqat status=error); foydalanuvchiga ko'rsatsa bo'ladi.",
        examples=["Kassalar topilmadi: [999]. cashbox_id (sotuvda yoki to'lovda) mavjud kassaga ishora qilishi kerak."],
    )
    error_raw: Optional[str] = Field(
        None,
        description="Asl (inglizcha/texnik) xato matni — eski integratsiyalar uchun.",
        examples=["Cashboxes not found: [999]"],
    )
    code: Optional[str] = Field(
        None,
        description="Barqaror xato kodi: CASHBOX_NOT_FOUND, CASHBOX_BRANCH_MISMATCH, PRODUCT_NOT_FOUND, TOTAL_MISMATCH, NOT_FOUND, VALIDATION, INTERNAL_ERROR va h.k.",
        examples=["CASHBOX_NOT_FOUND"],
    )


class PosSyncResponse(BaseModel):
    """POS to'plami natijasi — har element uchun alohida holat."""

    sales: list[PosSyncResultItem] = Field(
        [],
        description="Sotuvlar bo'yicha natijalar (so'rovdagi tartibda).",
        examples=[[{"external_id": "S-1788933224242-4", "status": "created", "id": 8100, "error": None, "error_raw": None, "code": None}]],
    )
    returns: list[PosSyncResultItem] = Field(
        [],
        description="Qaytarishlar bo'yicha natijalar (so'rovdagi tartibda).",
        examples=[[{"external_id": "R-1788933224242-4", "status": "created", "id": 301, "error": None, "error_raw": None, "code": None}]],
    )
    server_time: datetime = Field(
        description="Server vaqti (javob paytida) — POS o'z soatini solishtirishi uchun.",
        examples=["2026-09-09T12:31:00"],
    )


# ---------- Backend -> POS (katalog) ----------
class CatalogSettings(BaseModel):
    """Kompaniya sozlamalari — kassaga katalog bilan boradi (har sahifada bir xil)."""
    bonus_pay_enabled: bool = Field(True, description="Kashbek bonusi bilan to'lash (to'lov turi BONUS) yoqilganmi.", examples=[True])
    bonus_pay_max_percent: int = Field(0, description="Chekning ko'pi bilan necha foizi bonus bilan yopiladi; 0 — chegara yo'q.", examples=[50])
    bonus_expiry_mode: str = Field("NONE", description="Keshbek muddati: NONE — muddatsiz; ROLLING — olingan kunidan `bonus_expiry_value` kun/oy; "
                                                       "PERIOD — davr oxirida kuyadi.", examples=["ROLLING"])
    bonus_expiry_value: int = Field(0, description="Muddat uzunligi (`bonus_expiry_unit` birligida); NONE da 0.", examples=[30])
    bonus_expiry_unit: str = Field("DAY", description="DAY | MONTH.", examples=["DAY"])
    debt_due_required: bool = Field(True, description="Qarzga sotuvda qaytarish sanasi (`sales[].debt_due_date`) majburiymi — "
                                                  "yoqilgan bo'lsa kassa sanasiz qarzga sotmaydi. Standart: majburiy (egasining "
                                                  "qarori, 2026-11-15); administrator o'chira oladi.",
                                    examples=[False])
    currency_sale: Optional[dict] = Field(
        None,
        description="Valyutada savdo (docs/MULTI_CURRENCY.md): `enabled` — filialda yoqilgan VA kurs yuklangan; `base` — "
                    "asosiy valyuta (UZS); `rates[]` — amaldagi kurslar: `currency`, `rate` (1 birlik valyuta necha "
                    "so'm), `name`, `symbol`, `valid_from`. `enabled: false` (yoki kalit yo'q) — kassa avvalgidek faqat "
                    "so'mda ishlaydi.",
        examples=[{"enabled": True, "base": "UZS", "rates": [
            {"currency": "USD", "rate": "12850.5", "name": "AQSh dollari", "symbol": "$", "valid_from": "2026-11-21T09:00:00"}]}])


class CatalogPicture(BaseModel):
    """Tovarning bitta rasmi (`products[].images` elementi) — public manzillar, token shart emas."""
    image_url: Optional[str] = Field(
        None, description="Katta rasm (≤1200 px, WEBP).",
        examples=["https://market.mxsoft.uz/api/v1/mobile/companies/17/products/1/images/42?size=large&v=1761750000"])
    thumb_url: Optional[str] = Field(
        None, description="Thumbnail (300×300, WEBP).",
        examples=["https://market.mxsoft.uz/api/v1/mobile/companies/17/products/1/images/42?size=thumb&v=1761750000"])


class CatalogProduct(ProductResponse):
    """Katalog tovar qatori: `ProductResponse` + galereya. Qolgan maydonlar o'zgarmagan (kassa / MXManager kontrakti).
    To'plam maydonlari (`is_bundle`, `bundle`) — `ProductResponse` ning o'zida."""
    images: Optional[list[CatalogPicture]] = Field(
        None,
        description="Tovarning HAMMA rasmlari tartibda, birinchisi — asosiy (qatorning `image_url` / `thumb_url` i bilan "
        "bir xil). FAQAT tovarda bir nechta rasm bo'lsa keladi; bitta rasmli yoki rasmsiz tovarda null — uning rasmi "
        "avvalgidek `image_url` / `thumb_url` da. Rasm qo'shilsa / olinsa / tartibi o'zgarsa tovar deltada qayta keladi. "
        "Eski kassa va MXManager bu maydonni e'tiborsiz qoldiradi.",
        examples=[[
            {"image_url": "https://market.mxsoft.uz/api/v1/mobile/companies/17/products/1/image?size=large&v=1761750000",
             "thumb_url": "https://market.mxsoft.uz/api/v1/mobile/companies/17/products/1/image?size=thumb&v=1761750000"},
            {"image_url": "https://market.mxsoft.uz/api/v1/mobile/companies/17/products/1/images/42?size=large&v=1761750100",
             "thumb_url": "https://market.mxsoft.uz/api/v1/mobile/companies/17/products/1/images/42?size=thumb&v=1761750100"},
        ]],
    )


class CatalogResponse(BaseModel):
    """POS lokal bazasi uchun to'liq/inkremental katalog (GET /api/v1/sync/catalog).
    Har kolleksiya id bo'yicha tartiblangan va alohida sahifalanadi."""
    settings: Optional[CatalogSettings] = Field(
        None, description="Kompaniya sozlamalari (bonus bilan to'lash). Eski kassa e'tiborsiz qoldiradi.",
    )
    default_warehouse_id: Optional[int] = Field(
        None,
        description="Kassir uchun asosiy ombor id (admin panelda foydalanuvchiga biriktirilgan «asosiy» ombor; "
        "bittagina biriktirilgan bo'lsa — o'sha). Kassa ombor tanlanmagan bo'lsa shu omborni tanlaydi. "
        "Biriktirilmagan bo'lsa null.",
        examples=[4],
    )

    products: list[CatalogProduct] = Field(
        [],
        description="Tovarlar (narxlari va shtrix-kodlari bilan). Faqat shu kompaniya/filialga narx kiritilgan tovarlar; delta so'rovda o'chirilgan/noaktiv yozuvlar ham (tombstone).",
        examples=[[{
            "id": 1, "name": "Kolbasa Doktorskaya", "external_id": "76315", "sku": "KD-01",
            "category_id": 6, "brand_id": None, "company_id": None, "unit": "kg",
            "mxik_code": "01602001001000000", "gtin": None, "vat_rate": 12,
            "is_marked": False, "is_weighted": True, "is_active": True, "allow_negative": False,
            "category_external_id": "1C-CAT-06", "brand_external_id": None,
            "created_at": "2026-09-09T12:30:00", "updated_at": None, "deleted_at": None,
            "barcodes": [{"id": 1, "barcode": "4780012345678"}],
            "prices": [{"id": 94, "product_id": 1, "branch_id": 5, "company_id": 17,
                        "product_external_id": "76315", "branch_external_id": "1",
                        "price": 50000, "currency": "UZS", "scale_plu": 1234,
                        "created_at": "2026-09-09T12:30:00", "updated_at": None}],
        }]],
    )
    stocks: list[StockResponse] = Field(
        [],
        description="Ombor qoldiqlari (3 xona kasr); warehouse_id parametri bilan bitta omborga toraytiriladi.",
        examples=[[{"id": 10, "product_id": 1, "warehouse_id": 4, "product_external_id": "76315",
                    "warehouse_external_id": "003", "quantity": 14.37, "updated_at": "2026-09-09T12:30:00"}]],
    )
    warehouses: list[WarehouseResponse] = Field(
        [],
        description="Kompaniya/filial omborlari.",
        examples=[[{"id": 4, "name": "Asosiy ombor", "external_id": "003", "branch_id": 5, "company_id": 17,
                    "branch_external_id": "1", "created_at": "2026-09-09T12:30:00", "updated_at": None, "deleted_at": None}]],
    )
    customers: list[CustomerResponse] = Field(
        [],
        description="Kompaniya mijozlari (balanslari bilan).",
        examples=[[{"id": 1, "name": "Aliyev Vali", "external_id": "K-0001", "phone_number": "+998901234567",
                    "card_number": "CARD-0001", "address": "Toshkent, Amir Temur ko'chasi 15", "company_id": 17,
                    "balance": -60000, "created_at": "2026-09-09T12:30:00", "updated_at": None, "deleted_at": None,
                    "balances": [{"currency": "UZS", "amount": -60000}]}]],
    )
    promotions: list[PromotionResponse] = Field(
        [],
        description="Shu filialniki va butun kompaniya bo'ylab amal qiladigan aksiyalar.",
        examples=[[{"id": 2, "name": "Kolbasaga 10% chegirma", "external_id": "1C-PROMO-01", "company_id": 17,
                    "branch_id": None, "discount_type": "PERCENT", "value": 10,
                    "start_date": "2026-09-01T00:00:00", "end_date": "2026-09-30T23:59:59", "is_active": True,
                    "branch_external_id": None, "created_at": "2026-09-09T12:30:00", "updated_at": None, "deleted_at": None,
                    "products": [{"id": 1, "product_id": 1, "product_external_id": "76315"}]}]],
    )
    # Pagination: har bir kolleksiyada yana ma'lumot bor-yo'qligi.
    # Tavsiya etilgan usul — keyset: has_more=true bo'lsa POS o'sha
    # kolleksiyaning last_id sini after_id sifatida yuborib davom etadi
    # (katta hajmda ham doim tez). offset usuli ham ishlaydi (moslik uchun).
    has_more: dict[str, bool] = Field(
        {},
        description="Har kolleksiya uchun yana sahifa bormi (kalitlar: products, stocks, warehouses, customers, promotions). true bo'lsa after_id=last_id[k] bilan davom etiladi.",
        examples=[{"products": True, "stocks": False, "warehouses": False, "customers": False, "promotions": False}],
    )
    last_id: dict[str, Optional[int]] = Field(
        {},
        description="Har kolleksiyada shu sahifadagi oxirgi id (keyset uchun after_id); sahifa bo'sh bo'lsa null.",
        examples=[{"products": 1000, "stocks": 480, "warehouses": 4, "customers": 120, "promotions": None}],
    )
    limit: int = Field(
        description="So'rovda qo'llangan sahifa hajmi (default 1000, max 5000).",
        examples=[1000],
    )
    offset: int = Field(
        description="So'rovda qo'llangan offset (after_id berilganda e'tiborga olinmaydi).",
        examples=[0],
    )
    server_time: datetime = Field(
        description="Server vaqti so'rov BOSHIDA — keyingi delta so'rovda updated_after sifatida aynan shu qiymat yuboriladi (POS soatidan emas).",
        examples=["2026-09-09T12:30:00"],
    )
    catalog_epoch: str = Field(
        "0",
        description="Katalog epoch'i: oxirgi reset auditining id'si. POS bu qiymatni eslab qoladi; "
        "keyingi javobda u o'zgarsa (kompaniya/filial reset qilingan), delta o'rniga to'liq snapshot "
        "oladi. Reset bo'lmagan eski bazada '0'.",
        examples=["0", "17"],
    )


# ---------- 1C -> Backend ----------
class From1CRequest(BaseModel):
    """1C'dan katalog/operatsiya paketi (POST va PATCH /api/v1/sync/from-1c).

    Har element external_id bo'yicha upsert: bor bo'lsa yangilanadi, yo'q bo'lsa
    yaratiladi — qayta yuborish xavfsiz. Yaroqsiz elementlar so'rovni yiqitmaydi,
    javobdagi errors[]/problems[] ga tushadi. Element tuzilishi entity_type ga
    bog'liq — docs/1C_RETAIL_API.md 2-bo'lim. Huquq: ADMIN, SUPERADMIN.
    """

    entity_type: str = Field(
        description="PRODUCT | CATEGORY | BRAND | PRICE | SHELF_LIFE | STOCK | STOCK_TRANSFER | WRITE_OFF | SUPPLIER_RETURN | INVENTORY_AUDIT | WAREHOUSE | CASHBOX | BRANCH | CUSTOMER | PROMOTION | SALE | SALE_CANCEL | SALE_DELETE | RETURN_CANCEL | SALE_UPDATE | NO_BARCODE — paketdagi yozuvlar turi (katta-kichik harf farqsiz). Noma'lum tur 400 UNKNOWN_ENTITY_TYPE. PATCH faqat STOCK, WRITE_OFF, INVENTORY_AUDIT, PRICE, SHELF_LIFE, STOCK_TRANSFER, SALE_CANCEL, RETURN_CANCEL, SALE_UPDATE ni qabul qiladi. DELETE faqat WRITE_OFF, SUPPLIER_RETURN, STOCK (hujjatli), STOCK_TRANSFER, PROMOTION va SALE (sotuvni o'chirish — POST + SALE_DELETE bilan bir xil) ni qabul qiladi — hujjatni bekor qilish: yumshoq o'chirish, miqdor qoldiqqa qaytadi (ko'chirishda — manba omborga); PROMOTION: aksiya `external_id` bo'yicha yumshoq o'chiriladi, qayta POST tiklaydi.",
        examples=["PRODUCT"],
    )
    dry_run: bool = Field(
        False,
        description="Sinov rejimi: so'rov to'liq tekshiriladi va javob odatdagidek qaytadi, lekin hech narsa saqlanmaydi. "
                    "`?dry_run=1` yoki `X-Dry-Run: 1` sarlavhasi bilan ham yoqiladi; sinov kaliti (`mx1c_test_…`) bilan doim yoqiq.",
    )
    items: list[dict[str, Any]] = Field(
        min_length=1,
        description="1C yozuvlari (kamida 1 ta), har biri JSON obyekt; kalitlar entity_type ga bog'liq (masalan PRODUCT: external_id, name, barcodes[] — tovar kodlarining haqiqati: kamida bitta kod bilan kelsa tovarda aynan shu kodlar qoladi, ro'yxatda yo'qlari olib tashlanadi (javobda `detached`); kalit yo'q yoki [] — tegilmaydi; unit, vat_rate, mxik_code, package_code, is_marked/is_weighted/is_active/allow_negative — true/false, 0/1 yoki «ha»/«yo'q»; kalit yo'q — mavjud tovarda o'zgarmaydi, yangisida default; mxik_code va package_code uchun null yoki \"\" (bo'sh satr) ham «yuborilmagan» — mavjud kod saqlanadi, haqiqiy kod kelsa yangilanadi; is_marked=true — markirovkali tovar, kassa sotuvda DataMatrix kodni talab qiladi...; PRICE: product_external_id, price, branch_external_id, scale_plu, barcodes[] — narx bilan birga tovarga yangi shtrix-kodlar qo'shiladi (borlari o'zgarmaydi); STOCK: product_external_id, warehouse_external_id, quantity, document_id; WRITE_OFF — hisobdan chiqarish hujjati: product_external_id, warehouse_external_id, quantity (musbat, chiqim miqdori), document_id (majburiy), reason (sabab) — tarixda WRITE_OFF, qoldiq shunchaga kamayadi, PATCH bilan o'sha tana tuzatadi, quantity 0 bekor qiladi; INVENTORY_AUDIT — reviziya hujjati: product_external_id, warehouse_external_id, quantity (SANALGAN miqdor, ≥0), document_id (majburiy), note — tarixda INVENTORY_AUDIT harakati farq = sanalgan − hisobdagi (0 bo'lsa ham qator qoladi), qoldiq sanalganga tenglanadi, ro'yxatga kirmagan tovar tegilmaydi, PATCH sanalgan raqamni tuzatadi; NO_BARCODE — shtrixsiz tovarlar etiketkasi uchun MXManager navbati: external_id (tovarning 1C kodi), quantity (etiketka soni, standart 1), name, document_id, branch_external_id — bazaga yozilmaydi, MXManager `GET /sync/no-barcode` bilan olib «Shtrixsiz tovarlar» sahifasida chop etadi, olgach navbatdan o'chadi). Bitta so'rovda tavsiya ≤1000 element.",
        examples=[[{
            "external_id": "76315", "name": "Kolbasa Doktorskaya", "barcodes": ["4780012345678"], "sku": "KD-01",
            "unit": "kg", "mxik_code": "01602001001000000", "gtin": None, "vat_rate": 12,
            "is_marked": False, "is_weighted": True, "is_active": True, "allow_negative": False,
            "category_external_id": "1C-CAT-06", "brand_external_id": None,
        }]],
    )

    document: Optional[dict[str, Any]] = Field(
        None,
        description=(
            "YANGI (2026-12-19, ixtiyoriy) — bitta hujjat sarlavhasi `items`dan tashqarida (`STOCK` va "
            "`SUPPLIER_RETURN` uchun): `document_id` (majburiy), `supplier_external_id`, `total_amount` (hujjatning "
            "umumiy summasi), `comment`, `document_date`, `currency`. Shu `document_id` bilan kelgan qatorlarda "
            "`amount` (yoki `line_total` / `total_amount`) endi QATORNING O'Z SUMMASI bo'ladi. Eski usul — "
            "sarlavhani har qatorda takrorlash — o'zgarmaydi."
        ),
        examples=[{"document_id": "ПН-000127", "supplier_external_id": "1C-C-700", "total_amount": "258000",
                   "comment": "Dekabr yuki", "document_date": "2026-12-19", "currency": "UZS"}],
    )
    documents: Optional[list[dict[str, Any]]] = Field(
        None,
        description=(
            "YANGI (2026-12-19, ixtiyoriy) — bir nechta hujjat sarlavhasi `items`dan tashqarida (ro'yxat). Har biri "
            "`document_id` + `supplier_external_id` / `total_amount` / `comment` / `document_date` / `currency`. "
            "Faqat `STOCK` va `SUPPLIER_RETURN` uchun; eski usul o'zgarmaydi."
        ),
        examples=[[{"document_id": "ПН-000127", "supplier_external_id": "1C-C-700", "total_amount": "258000",
                    "comment": "Dekabr yuki", "document_date": "2026-12-19"}]],
    )
    apply_stock: bool = Field(
        default=False,
        description=(
            "FAQAT `entity_type: SALE` uchun: `true` — import qilinayotgan sotuvlar qoldiqqa ta'sir qiladi "
            "(ombordan yechiladi, SALE harakati yoziladi; `warehouse_external_id` majburiy); `false` (standart) — "
            "sotuvlar faqat tarix uchun yoziladi, qoldiqqa TEGILMAYDI. 1C boshqaradi: qoldiqni alohida STOCK "
            "bilan yuborsa `false` (ikki marta hisoblanishdan himoya), yubormasa `true`. Boshqa turlarda e'tiborga olinmaydi."
        ),
        examples=[False],
    )

    def document_headers(self) -> list[dict[str, Any]]:
        """`document` (bitta) va `documents` (ro'yxat) ni bitta ro'yxatga birlashtiradi."""
        out: list[dict[str, Any]] = []
        if isinstance(self.document, dict):
            out.append(self.document)
        if isinstance(self.documents, list):
            out.extend(d for d in self.documents if isinstance(d, dict))
        return out

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "entity_type": "PRODUCT",
                    "items": [
                        {
                            "external_id": "76315",
                            "name": "Kolbasa Doktorskaya",
                            "barcodes": ["4780012345678"],
                            "sku": "KD-01",
                            "unit": "kg",
                            "mxik_code": "01602001001000000",
                            "gtin": None,
                            "vat_rate": 12,
                            "is_marked": False,
                            "is_weighted": True,
                            "is_active": True,
                            "allow_negative": False,
                            "category_external_id": "1C-CAT-06",
                            "brand_external_id": None,
                        }
                    ],
                },
                {
                    "entity_type": "WRITE_OFF",
                    "items": [
                        {
                            "product_external_id": "76315",
                            "warehouse_external_id": "003",
                            "quantity": 5,
                            "document_id": "SPIS-000123",
                            "reason": "yaroqsiz, muddati o'tgan",
                        }
                    ],
                },
                {
                    "entity_type": "SUPPLIER_RETURN",
                    "items": [
                        {
                            "product_external_id": "76315",
                            "warehouse_external_id": "003",
                            "quantity": 3,
                            "document_id": "VOZVR-000045",
                            "reason": "ta'minotchiga qaytarildi: sifatsiz partiya",
                        }
                    ],
                },
                {
                    "entity_type": "INVENTORY_AUDIT",
                    "items": [
                        {
                            "product_external_id": "76315",
                            "warehouse_external_id": "003",
                            "quantity": 12.5,
                            "document_id": "INV-000045",
                            "note": "yillik reviziya",
                        },
                        {
                            "product_external_id": "80211",
                            "warehouse_external_id": "003",
                            "quantity": 0,
                            "document_id": "INV-000045",
                        },
                    ],
                },
            ]
        }
    )


class SyncProblem(BaseModel):
    """errors[] ning tuzilgan ko'rinishi: qaysi tur, qaysi element, nima uchun."""
    entity: Optional[str] = Field(
        None,
        description="Muammoli yozuv turi o'zbekcha (narx, qoldiq, ko'chirish, tovar, mijoz, shtrix-kod, tarozi sloti ...); aniqlanmasa null.",
        examples=["narx"],
    )   # narx, qoldiq, ko'chirish, ...
    item: Optional[str] = Field(
        None,
        description="Qaysi element: product 76315, S-1788933224242-4, ПМ-000045 va h.k.; aniqlanmasa null.",
        examples=["product 76315"],
    )     # product 1732, SALE-7821, ПМ-000045 ...
    code: str = Field(
        description="Barqaror kod: REQUIRED_FIELDS, INVALID_VALUE, INVALID_ITEM, BRANCH_NOT_FOUND, BRANCH_MISMATCH, COMPANY_MISMATCH, COMPANY_NOT_FOUND, PRODUCT_NOT_FOUND, WAREHOUSE_NOT_FOUND, DOCUMENT_NOT_FOUND, DOCUMENT_CONFLICT, INSUFFICIENT_STOCK, SAME_WAREHOUSE, BARCODE_TAKEN, SCALE_PLU_TAKEN, SCALE_PLU_RANGE, SCALE_PLU_NO_COMPANY, SALE_NOT_FOUND, SALE_HAS_RETURN, REJECTED.",
        examples=["BRANCH_NOT_FOUND"],
    )                      # BRANCH_NOT_FOUND, INSUFFICIENT_STOCK, REQUIRED_FIELDS ...
    message: str = Field(
        description="O'zbekcha izoh (errors[] dagi qator bilan bir xil).",
        examples=["narx (product 76315): '9' kodli filial sizning kompaniyangizda yo'q — BRANCH yuboring yoki kodni tekshiring"],
    )                   # o'zbekcha izoh
    raw: str = Field(
        description="Asl texnik matn (errors_raw[] dagi qator bilan bir xil).",
        examples=["price (product 76315): branch_external_id 9 not found in this company"],
    )                       # asl matn


class From1CResponse(BaseModel):
    """1C paketi natijasi: created + updated + errors soni = processed. errors[]
    bo'sh bo'lmasa o'sha elementlar tuzatib qayta yuboriladi (qolganlari qabul qilingan)."""

    dry_run: Optional[bool] = Field(
        None,
        description="Faqat sinov rejimida keladi (`true`): so'rov tekshirildi, hech narsa saqlanmadi.",
    )
    entity_type: str = Field(
        description="Qayta ishlangan tur (katta harfda).", examples=["PRODUCT"]
    )
    processed: int = Field(
        description="Paketdagi elementlar soni (items[] uzunligi).", examples=[2]
    )
    created: int = Field(
        description="Yangi yaratilgan yozuvlar soni (PATCH da doim 0).", examples=[1]
    )
    updated: int = Field(
        description="Yangilangan yozuvlar soni (SALE_CANCEL/SALE_UPDATE da — o'zgargan sotuvlar).",
        examples=[1],
    )
    renamed: int = Field(
        0,
        description="Endi ishlatilmaydi (har doim 0): STOCK'dagi `name` orqali tovar nomini "
                    "yangilash olib tashlangan — nom faqat PRODUCT entity orqali o'zgaradi.",
        examples=[0],
    )
    # O'zbekcha izohlar (odam o'qiydi); errors_raw — asl matn (eski integratsiyalar);
    # problems — tuzilgan ko'rinish (dastur uchun)
    detached: Optional[int] = Field(
        None,
        description="PRODUCT: 1C ro'yxatida qolmagani uchun tovarlardan olib tashlangan shtrix-kodlar soni (0 bo'lsa maydon yo'q).",
        examples=[1],
    )
    warnings: Optional[list[str]] = Field(
        None,
        description="Rad etilmagan, lekin e'tiborsiz qoldirilgan narsalar — masalan, shtrix-kod ro'yxatidagi `[]`, null yoki bo'sh element (1C tomonini to'g'rilash uchun). Bo'lmasa yo'q.",
        examples=[["barcode skipped for product id=8: empty list"]],
    )
    errors: list[str] = Field(
        [],
        description="Rad etilgan elementlar — o'zbekcha izohlar (ko'pi bilan 50 ta). Bo'sh — hammasi qabul qilindi.",
        examples=[["narx (product 76315): '9' kodli filial sizning kompaniyangizda yo'q — BRANCH yuboring yoki kodni tekshiring"]],
    )
    errors_raw: list[str] = Field(
        [],
        description="O'sha xatolarning asl (texnik) matni — eski integratsiyalar uchun.",
        examples=[["price (product 76315): branch_external_id 9 not found in this company"]],
    )
    problems: list[SyncProblem] = Field(
        [],
        description="O'sha xatolarning tuzilgan ko'rinishi (tur, element, kod, izoh, asl matn) — dastur uchun.",
        examples=[[{
            "entity": "narx", "item": "product 76315", "code": "BRANCH_NOT_FOUND",
            "message": "narx (product 76315): '9' kodli filial sizning kompaniyangizda yo'q — BRANCH yuboring yoki kodni tekshiring",
            "raw": "price (product 76315): branch_external_id 9 not found in this company",
        }]],
    )
    # Faqat SALE / SALE_CANCEL / SALE_UPDATE: har sotuv bo'yicha nima qaytgani
    # SALE (import) → SaleImportResponse, SALE_CANCEL → SaleCancelResponse,
    # SALE_UPDATE → SaleUpdateResponse, SALE_DELETE → SaleDeleteResponse (bekor qilish natijasi + o'chirish belgisi;
    # Union'da SaleCancelResponse dan KEYIN tursin — aks holda SALE_CANCEL javobiga ham `removed_*` qo'shilardi)
    sales: Optional[list[Union[SaleCancelResponse, SaleDeleteResponse, SaleUpdateResponse, SaleImportResponse]]] = Field(
        None,
        description="Faqat SALE (import) / SALE_CANCEL / SALE_UPDATE: har sotuv bo'yicha natija (SALE → SaleImportResponse: sotuv id, created/duplicate, apply_stock; SALE_CANCEL → SaleCancelResponse: qaytgan qoldiq, to'lovlar, qarz; SALE_UPDATE → SaleUpdateResponse: versiya, o'zgarishlar). Boshqa turlarda javobda bo'lmaydi.",
        examples=[
            [{
                "id": 8100, "external_id": "S-1788933224242-4", "status": "CANCELLED",
                "cancelled_at": "2026-09-09T12:45:00", "cancelled_by": "1C", "cancel_reason": "Kassir xato urgan",
                "fiscal_status": "NOT_REQUIRED", "onec_document_id": "СТ-000012", "already_cancelled": False,
                "restored_stocks": [{"product_id": 1, "product_external_id": "76315", "warehouse_id": 4,
                                     "warehouse_external_id": "003", "quantity": 1.5, "new_quantity": 14.37}],
                "reversed_payments": [{"payment_type": "CASH", "amount": 50000, "cashbox_id": 1, "cashbox_external_id": "K-01"}],
                "customer_debt_reversed": 25000,
            }],
            [{
                "external_id": "1C-SALE-000123", "sale_id": 8100, "created": True,
                "duplicate": False, "apply_stock": False, "total_amount": 250000,
            }],
        ],
    )
    # Faqat RETURN_CANCEL: har qaytarish bo'yicha nima qaytgani
    returns: Optional[list[ReturnCancelResponse]] = Field(
        None,
        description="Faqat RETURN_CANCEL: har qaytarish bo'yicha natija — qaytarish va sotuv holati, ombordan chiqqan tovar (`removed_stocks`), mijozdan qaytarib olinadigan pul (`reclaimed_payments`), tiklangan qarz (`customer_debt_restored`). Boshqa turlarda javobda bo'lmaydi.",
        examples=[[{
            "id": 301, "external_id": "R-1788933224242-4", "sale_id": 8100, "sale_external_id": "S-1788933224242-4",
            "sale_status": "COMPLETED", "status": "CANCELLED", "cancelled_at": "2026-11-07T12:45:00", "cancelled_by": "1C",
            "cancel_reason": "Kassir adashib qaytargan", "fiscal_status": "NOT_REQUIRED", "onec_document_id": "СТВ-000012",
            "already_cancelled": False, "total_amount": 25000,
            "removed_stocks": [{"product_id": 1, "product_external_id": "76315", "warehouse_id": 4,
                                "warehouse_external_id": "003", "quantity": 0.5, "new_quantity": 13.87}],
            "reclaimed_payments": [{"payment_type": "CASH", "amount": 25000, "cashbox_id": 1, "cashbox_external_id": "K-01"}],
            "customer_debt_restored": 0,
        }]],
    )


# ---------- Queue ----------
# ---------- Shtrixsiz tovarlar navbati (1C → MXManager) ----------
class NoBarcodeItem(BaseModel):
    """Navbatdagi bitta yozuv: 1C yuborgan kod + products jadvalidagi karta (topilsa)."""
    id: str = Field(description="Yozuv id — `POST /sync/no-barcode/ack` ga qaytariladi.", examples=["3f2a9c1d7e5b4a6c8d9e:17590000000000000"])
    external_id: str = Field(description="Tovarning 1C kodi.", examples=["76315"])
    quantity: int = Field(description="Etiketka soni (1C dan; standart 1).", examples=[3])
    name: Optional[str] = Field(None, description="Tovar nomi: bazadagi, bo'lmasa 1C yuborgani.", examples=["Kolbasa Doktorskaya"])
    document_id: Optional[str] = Field(None, description="1C hujjati (berilgan bo'lsa).", examples=["NB-2026-0925-01"])
    branch_id: Optional[int] = Field(None, description="Faqat shu filial uchun; null — kompaniyaning hamma MXManager'lari.", examples=[None])
    created_at: str = Field(description="1C yuborgan vaqt (server).", examples=["2026-09-26T10:15:00"])
    product: Optional[ProductResponse] = Field(
        None,
        description="products jadvalidagi karta (narxlar, shtrix-kodlar, birlik…) — MXManager shablon o'zgaruvchilarini shundan oladi; bazada yo'q bo'lsa null (nomi bilan chop etiladi).",
    )

    model_config = ConfigDict(from_attributes=True)


class NoBarcodeListResponse(BaseModel):
    """GET /api/v1/sync/no-barcode — MXManager «Shtrixsiz tovarlar» sahifasi uchun navbat."""
    items: list[NoBarcodeItem] = Field([], description="Kutayotgan yozuvlar, kelish tartibida.")
    count: int = Field(description="Shu javobdagi yozuvlar soni.", examples=[2])
    server_time: str = Field(description="Server vaqti.", examples=["2026-09-26T10:20:00"])


class NoBarcodeAckRequest(BaseModel):
    """MXManager olgan yozuvlarini tasdiqlaydi — ular navbatdan o'chadi."""
    ids: list[str] = Field(min_length=1, description="Olingan yozuvlarning `id` lari (GET javobidan).", examples=[["3f2a9c1d7e5b4a6c8d9e:17590000000000000"]])


class NoBarcodeAckResponse(BaseModel):
    removed: int = Field(description="O'chirilgan yozuvlar soni (takror ack — 0, xato emas).", examples=[2])
    pending: int = Field(description="Kompaniya navbatida qolganlar (hamma filiallar).", examples=[0])


class SyncQueueResponse(BaseModel):
    """TezSavdo → 1C navbati yozuvi (GET /api/v1/sync/queue): worker har yozuvni 1C servisiga yuboradi."""

    id: int = Field(description="Navbat yozuvi id (retry uchun).", examples=[123])
    entity_type: SyncEntityType = Field(
        description="Nima yuboriladi: SALE, RETURN, PAYMENT (mijoz qarz to'lovi), CUSTOMER, MARKING, STOCK_MOVEMENT.",
        examples=["SALE"],
    )
    entity_id: int = Field(
        description="Yuborilayotgan yozuvning TezSavdo id si (sotuv id, qaytarish id, tranzaksiya id).",
        examples=[8100],
    )
    external_id: Optional[str] = Field(
        None,
        description="Yozuvning tashqi raqami — 1C uchun idempotentlik kaliti (sotuv/qaytarish external_id, to'lovda TX-{id}).",
        examples=["S-1788933224242-4"],
    )
    operation: SyncOperation = Field(
        description="Operatsiya: CREATE (yangi), UPDATE (sotuv tahrirlandi), DELETE, CANCEL (sotuv bekor qilindi — storno).",
        examples=["CREATE"],
    )
    status: SyncStatus = Field(
        description="PENDING (kutmoqda), PROCESSING (yuborilmoqda), DONE (1C qabul qildi), FAILED (10 urinishdan keyin — admin retry qiladi).",
        examples=["PENDING"],
    )
    attempts: int = Field(
        description="Necha marta yuborishga urinildi (10 dan keyin FAILED).", examples=[0]
    )
    error: Optional[str] = Field(
        None,
        description="Oxirgi urinishdagi xato matni (1C javobi yoki tarmoq xatosi); muvaffaqiyatda null.",
        examples=["1C javob bermadi: timeout"],
    )
    processed_at: Optional[datetime] = Field(
        None, description="Oxirgi urinish vaqti; hali yuborilmagan bo'lsa null.", examples=["2026-09-09T12:31:00"]
    )
    company_id: Optional[int] = Field(
        None, description="Yozuv qaysi kompaniyaniki (izolyatsiya uchun).", examples=[17]
    )
    created_at: datetime = Field(
        description="Navbatga tushgan vaqt.", examples=["2026-09-09T12:30:05"]
    )

    model_config = ConfigDict(from_attributes=True)


class SyncLogResponse(BaseModel):
    """Sinxronizatsiya jurnali yozuvi (GET /api/v1/sync/logs): har paket/urinish uchun sonlar va sabablar."""

    id: int = Field(description="Jurnal yozuvi id.", examples=[501])
    entity_type: Optional[str] = Field(
        None,
        description="Paket/yozuv turi: from-1c turlari (PRODUCT, PRICE, STOCK ...), POS_BATCH (POS to'plami), SALE, RETURN, SALE_CANCEL, SALE_UPDATE va h.k.",
        examples=["PRICE"],
    )
    entity_id: Optional[str] = Field(
        None,
        description="Yozuv identifikatori (matn): sotuv id, POS to'plamida device_uuid; umumiy paketda null.",
        examples=["8100"],
    )
    direction: str = Field(
        description="Yo'nalish: FROM_1C (1C → TezSavdo paketi), TO_1C (TezSavdo → 1C yuborish), FROM_POS (POS to'plami), TO_POS.",
        examples=["FROM_1C"],
    )
    status: Optional[str] = Field(
        None,
        description="Natija: DONE (hammasi qabul qilindi), PARTIAL (from-1c da ba'zi elementlar errors[] ga tushdi), FAILED.",
        examples=["DONE"],
    )
    message: Optional[str] = Field(
        None,
        description="Qisqa xulosa: sonlar (processed/created/updated/errors) va birinchi sabablar o'zbekcha.",
        examples=["processed=2, created=1, updated=1, errors=0"],
    )
    company_id: Optional[int] = Field(
        None,
        description="Yozuv qaysi kompaniyaniki; null — umumiy/eski yozuv (hamma admin ko'radi).",
        examples=[17],
    )
    created_at: datetime = Field(
        description="Yozilgan vaqt.", examples=["2026-09-09T12:30:05"]
    )

    model_config = ConfigDict(from_attributes=True)
