from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from apps.base.models import Base


class Category(Base):
    __tablename__ = "product_categories"

    name: Mapped[str] = mapped_column(String, nullable=False, index=True)
    external_id: Mapped[Optional[str]] = mapped_column(
        String(100), unique=True, nullable=True, index=True
    )
    parent_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("product_categories.id"), nullable=True
    )
    company_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("companies.id"), nullable=True, index=True
    )
    # Kategoriya kodi — ichki/klassifikator kodi (1C kodi `external_id` dan alohida).
    # Hozircha faqat saqlanadi va ko'rsatiladi; mantiq keyin qo'shiladi.
    code: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, index=True)
    # Mijoz ilovasi plitkasi (ss3d9e0f1a2b): rasm MinIO'da (apps/product/category_images.py) — bu yerda belgi
    # (bor/yo'q + versiya); fon rangi `#RRGGBB` / `#AARRGGBB`; `icon` — tanlangan SVG ikonka kodi.
    # Hammasi ixtiyoriy, kassa/1C ga ta'sir yo'q.
    image_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    color: Mapped[Optional[str]] = mapped_column(String(9), nullable=True)
    icon: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)

    def __str__(self):
        return str(self.name)


class Brand(Base):
    __tablename__ = "product_brands"

    name: Mapped[str] = mapped_column(String, nullable=False, index=True)
    external_id: Mapped[Optional[str]] = mapped_column(
        String(100), unique=True, nullable=True, index=True
    )
    company_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("companies.id"), nullable=True, index=True
    )
    # Brend rasmi/logotipi (ga4d5e6f7a8b): MinIO'da (apps/product/brand_images.py) — ixtiyoriy, kassa/1C ga ta'sir yo'q.
    image_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    def __str__(self):
        return str(self.name)


class Product(Base):
    __tablename__ = "products"

    name: Mapped[str] = mapped_column(String, nullable=False, index=True)
    external_id: Mapped[Optional[str]] = mapped_column(
        String(100), unique=True, nullable=True, index=True
    )
    sku: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    category_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("product_categories.id"), nullable=True, index=True
    )
    brand_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("product_brands.id"), nullable=True, index=True
    )
    company_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("companies.id"), nullable=True, index=True
    )

    unit: Mapped[str] = mapped_column(String(50), default="dona", nullable=False)
    mxik_code: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    # Fiskal chekdagi o'ram / o'lchov birligi kodi (tasnif.soliq.uz, IKPU ga bog'liq).
    # Bo'sh bo'lsa kassa Communicator'dan (getICPCPackage) o'zi tanlaydi.
    package_code: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    gtin: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    vat_rate: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), default=Decimal("0"), nullable=False
    )
    # Tannarx (kirim narxi), so'mda: admin paneldagi sotuv statistikasida
    # foyda shundan hisoblanadi. Yo'q bo'lsa tovar foyda hisobiga kirmaydi.
    cost_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    # Minimal qoldiq: qoldiq shu songa teng yoki undan kam bo'lsa tovar «tugayotgan» (MXManager sahifasi va
    # xabari, GET /low-stock/). Bo'sh — filialning umumiy chegarasi (dona / kg, `low_stock` filial sozlamasi).
    min_stock: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 3), nullable=True)
    # Qoldiqsiz sotishga ruxsat: kassada «Qoldiqsiz sotish (minusga)» sozlamasi O'CHIRILGAN bo'lsa ham shu tovar sotiladi
    # (qoldiq 0 yoki undan past bo'lsa ham). Standart false — xatti-harakat o'zgarmaydi. 1C PRODUCT bilan beradi.
    allow_negative: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    is_marked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_weighted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # To'plam (sovg'a to'plami): tovar ichida boshqa tovarlar (`product_bundle_items`, `apps/product/bundles.py`).
    # 1C PRODUCT ning `bundle` kaliti bilan belgilanadi. Standart false — oddiy tovarlar uchun hech narsa o'zgarmaydi.
    is_bundle: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    # Rasm belgisi (nn8e4f5a6b7c): rasm MinIO'da (apps/product/images.py), bu yerda bor/yo'q + versiya.
    # None — rasm yo'q. `image_url` / `thumb_url` xususiyatlari joriy tenant bo'yicha manzil beradi.
    image_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # Mijoz ilovasi yorliqlari (ss3d9e0f1a2b): ["Muzlatilgan", "Yangi"] — admin paneldan; ixtiyoriy, kassa/1C ga ta'sir yo'q
    labels: Mapped[Optional[list]] = mapped_column(JSONB, nullable=True)
    # ---- tovar tavsiflari (egasining talabi 2026-12-10, apps/product/specs.py) ----
    # Hammasi IXTIYORIY: bo'sh bo'lsa hech qanday javob/hisobot o'zgarmaydi. Ro'yxat va izohlar
    # `apps/product/specs.FIELDS` da — admin forma, 1C, Excel va API shu yerdan o'qiydi.
    height_mm: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)   # bo'yi, mm
    width_mm: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)    # eni, mm
    depth_mm: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)    # chuqurligi, mm
    diameter_mm: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)  # diametri, mm
    weight_g: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)    # og'irligi, g
    volume_ml: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)   # hajmi, ml
    color: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    color_code: Mapped[Optional[str]] = mapped_column(String(9), nullable=True)           # #RRGGBB
    colors: Mapped[Optional[list]] = mapped_column(JSONB, nullable=True)                  # bir nechta rang
    material: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    metal: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)               # oltin / kumush …
    metal_purity: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)        # 585 / 750 / 925
    metal_weight_g: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)
    composition: Mapped[Optional[str]] = mapped_column(Text, nullable=True)               # tarkibi
    size_grid: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)          # S/M/L yoki 36–46
    has_warranty: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    warranty_months: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    warranty_terms: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    service_life_months: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    model: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    manufacturer: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    country_of_origin: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    serial_required: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    certificate: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    hs_code: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    packaging: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    pieces_per_pack: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    storage_conditions: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    storage_life_days: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    gender: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    age_group: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    season: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    care_instructions: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    warning: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    attributes: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)              # kalit → qiymat
    documents: Mapped[Optional[list]] = mapped_column(JSONB, nullable=True)               # [{name, url}]
    # Rasm ↔ rang bog'lanishi (egasining talabi 2026-12-10): {"0": ["qizil"], "<image_id>": ["ko'k"]} —
    # 0 = asosiy rasm, qolganlari galereya qatorlari. Rangi tanlanganda mos rasm ko'rsatiladi (keyingi
    # bosqichlarda ishlatiladi); bo'sh — hech narsa o'zgarmaydi.
    image_colors: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    # O'zi yaratilgan ranglarning HEX'i (egasining talabi 2026-12-10): {"Yashil neon": "#39FF14"}.
    # Palitradagi ranglar HEX'siz ham ma'lum (`specs.PALETTE_HEX`); bu yerda faqat YANGI ranglar.
    color_swatches: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    # Modellar va tavsiflar (egasining talabi 2026-12-12, `apps/product/models_data.py`):
    # bitta tovarning bir nechta modeli, har biriga ranglar / suratlar / tavsif / specs.
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    description_html: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    models: Mapped[Optional[list]] = mapped_column(JSONB, nullable=True)
    barcodes: Mapped[list["ProductBarcode"]] = relationship(
        "ProductBarcode", back_populates="product_rel", cascade="all, delete-orphan"
    )
    prices: Mapped[list["Price"]] = relationship(
        "Price", back_populates="product_rel", cascade="all, delete-orphan"
    )

    @property
    def image_url(self) -> Optional[str]:
        """Katta rasm (≤1200 px, WEBP) — public manzil; rasm yo'q — None."""
        from apps.product.images import product_image_url
        return product_image_url(self, "large")

    @property
    def thumb_url(self) -> Optional[str]:
        """Thumbnail (300×300, WEBP) — ro'yxatlar uchun; rasm yo'q — None."""
        from apps.product.images import product_image_url
        return product_image_url(self, "thumb")

    @property
    def specs(self) -> dict:
        """To'ldirilgan tavsiflar (o'lcham, material, kafolat …) — API/eksport uchun; bo'shlari kirmaydi."""
        from apps.product import specs as product_specs
        return product_specs.as_dict(self)

    def __str__(self):
        return str(self.name)


class ProductBarcode(Base):
    __tablename__ = "product_barcodes"

    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    barcode: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False, index=True
    )

    product_rel: Mapped["Product"] = relationship(
        "Product", back_populates="barcodes"
    )

    def __str__(self):
        return str(self.barcode)


class Price(Base):
    __tablename__ = "prices"
    __table_args__ = (
        UniqueConstraint("product_id", "branch_id", name="uq_price_product_branch"),
        # Narx darajalari: filial (branch_id) > kompaniya (company_id, branch NULL)
        # > umumiy (ikkalasi NULL). Har daraja uchun alohida unique — bulk
        # ON CONFLICT ishlashi uchun.
        Index("uq_price_product_company", "product_id", "company_id", unique=True,
              postgresql_where=text("branch_id IS NULL AND company_id IS NOT NULL")),
        Index("uq_price_product_global", "product_id", unique=True,
              postgresql_where=text("branch_id IS NULL AND company_id IS NULL")),
    )

    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    branch_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("branches.id"), nullable=True, index=True
    )
    # Narx kimniki: filial narxida ham filial kompaniyasi yoziladi.
    # NULL + branch NULL = hamma uchun umumiy narx.
    company_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("companies.id"), nullable=True, index=True
    )
    # HAR DOIM so'mda — kassa, MXManager, mijoz ilovasi, hisobotlar shuni o'qiydi; `currency` — shu narxning valyutasi
    price: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="UZS", nullable=False)
    # Valyutadagi narx (docs/MULTI_CURRENCY.md 11, `apps/currency/prices.py`): 1C narxni USD, EUR … da yuborgan bo'lsa
    # asl qiymati, valyutasi va so'mga o'girilgan kurs; `price` = `price_cur` × kurs (yaxlitlangan). Bo'sh — so'mdagi narx.
    # Kurs o'zgarsa `price` ni fon vazifa qayta hisoblaydi.
    price_cur: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 6), nullable=True)
    price_currency: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    currency_rate: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 6), nullable=True)

    product_rel: Mapped["Product"] = relationship(
        "Product", back_populates="prices"
    )

    def __str__(self):
        return f"{self.product_id} -> {self.price}"


class ProductBundleItem(Base):
    """To'plam tarkibi (egasining talabi 2026-12-04, `apps/product/bundles.py`, `docs/BUNDLES.md`): `bundle_id` —
    to'plam tovari (`products.is_bundle`), `product_id` — ichidagi tovar, `quantity` — BITTA to'plamdagi miqdori.

    `mode`: `SUBTRACT` («ayir») — tovar do'kon qoldig'idan olingan: to'plam turgan omborda `to'plamlar soni × quantity`
    BAND bo'ladi (kassaga «qoldiq − band» boradi), to'plam sotilganda tovar qoldig'i ham kamayadi; `ADD` («qo'sh») —
    tovar qoldiqqa kirmagan: sotuvda qoldiqqa tegilmaydi, to'plam sochilsa (BUNDLE_BREAK) qoldiqqa qo'shiladi.
    Tarkibdan chiqarilgan qator — `deleted_at` (tarix qoladi); qayta qo'shilsa o'sha qator tiriladi."""
    __tablename__ = "product_bundle_items"
    __table_args__ = (
        UniqueConstraint("bundle_id", "product_id", name="uq_product_bundle_item"),
    )

    bundle_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    mode: Mapped[str] = mapped_column(String(10), nullable=False, default="SUBTRACT", server_default="SUBTRACT")
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")


class ProductExpiry(Base):
    """Tovar yaroqlilik sanalari: filial yoki kompaniya darajasida (narx kabi).

    Darajalar: filial qatori (`branch_id`) > kompaniya qatori (`company_id`,
    `branch_id` NULL) > umumiy (ikkalasi NULL). Sanalar ixtiyoriy — ikkalasi
    ham bo'sh bo'lsa qator saqlanmaydi (o'chiriladi). «Muddati tugayotganlar»
    `end_date`dan hisoblanadi; tarozi/dona farqi yo'q."""
    __tablename__ = "product_expiry"
    __table_args__ = (
        UniqueConstraint("product_id", "branch_id", name="uq_product_expiry_product_branch"),
        # Har daraja uchun alohida unique — bulk upsert ON CONFLICT uchun (prices kabi)
        Index("uq_product_expiry_product_company", "product_id", "company_id", unique=True,
              postgresql_where=text("branch_id IS NULL AND company_id IS NOT NULL")),
        Index("uq_product_expiry_product_global", "product_id", unique=True,
              postgresql_where=text("branch_id IS NULL AND company_id IS NULL")),
        Index("ix_product_expiry_end_date", "end_date"),
    )

    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    branch_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("branches.id"), nullable=True, index=True
    )
    # Yozuv kimniki: filial qatorida ham filial kompaniyasi; NULL + branch NULL — umumiy.
    company_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("companies.id"), nullable=True, index=True
    )
    production_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    end_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    def __str__(self):
        return f"{self.product_id} @ {self.branch_id or self.company_id or 'global'}: {self.end_date}"


class ScaleSlot(Base):
    """Tarozi PLU sloti (1…65535). Tarozi 16 bitlik raqam oladi, katalog
    esa 80 000 dan oshiq — shuning uchun slot tovar kodi emas, kompaniyaning
    tovarga bergan joyi. Kompaniya ichida noyob (slot → tovar, tovar → slot),
    kompaniyalar orasida takrorlanishi mumkin: kassa faqat o'z kompaniyasi
    narxlarini oladi, boshqa kompaniyaning sloti unga hech qachon kelmaydi.
    Bo'shatish — deleted_at (yozuv o'chirilmaydi)."""
    __tablename__ = "scale_slots"
    __table_args__ = (
        Index("uq_scale_slot_company_plu", "company_id", "scale_plu", unique=True,
              postgresql_where=text("deleted_at IS NULL")),
        Index("uq_scale_slot_company_product", "company_id", "product_id", unique=True,
              postgresql_where=text("deleted_at IS NULL")),
    )

    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    scale_plu: Mapped[int] = mapped_column(Integer, nullable=False)

    def __str__(self):
        return f"PLU {self.scale_plu} -> product {self.product_id} (company {self.company_id})"


class ProductImageJob(Base):
    """Rasmsiz tovarlarga internetdan (Open Food Facts oilasi) ommaviy rasm topish vazifasi — admin panel.

    Fon vazifa (`apps/product/image_jobs.py`): rasmsiz va shtrix-kodli tovarlarni oladi, har biri uchun manbalardan
    so'raydi. `mode`: AUTO — topilgan rasm darhol qo'yiladi; REVIEW — nomzodlar saqlanadi, admin ko'rib tanlaydi.
    Rasmi bor tovarga tegilmaydi (uni qo'lda almashtirish avvalgidek). Holatlar: QUEUED → RUNNING → DONE
    (AUTO) / REVIEW (REVIEW rejimida qidiruv tugadi) / CANCELLED / FAILED. `heartbeat_at` — jarayon tirikligi (server
    qayta ishga tushsa «Davom ettirish»)."""
    __tablename__ = "product_image_jobs"

    company_id: Mapped[Optional[int]] = mapped_column(ForeignKey("companies.id"), nullable=True, index=True)
    mode: Mapped[str] = mapped_column(String(10), nullable=False, default="REVIEW")
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="QUEUED", index=True)
    # Qamrov: kategoriya (ixtiyoriy) — filtr JSON (kengaytirish uchun)
    category_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    filters: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    found: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    applied: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    not_found: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    errors: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    heartbeat_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    message: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)


class ProductImageJobItem(Base):
    """Vazifadagi bitta tovar: PENDING → FOUND (nomzod bor) / NOT_FOUND / ERROR; FOUND → APPLIED (rasm qo'yildi)
    yoki SKIPPED (admin rad etdi / tovarga shu orada rasm qo'yilgan)."""
    __tablename__ = "product_image_job_items"
    __table_args__ = (
        Index("ix_product_image_job_items_job_status", "job_id", "status"),
        UniqueConstraint("job_id", "product_id", name="uq_product_image_job_items_job_product"),
    )

    job_id: Mapped[int] = mapped_column(ForeignKey("product_image_jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="PENDING")
    barcode: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    # Tanlangan nomzod (image_lookup nomzodi: image_url, thumb_url, name, brand, source_name, license …)
    # Nom bo'yicha topilgan bo'lsa (`image_search`): qo'shimcha `match="NAME"`, `score`, `confidence`, `page_url`
    candidate: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    # Boshqa nomzodlar (REVIEW rejimida tanlash uchun)
    candidates: Mapped[Optional[list]] = mapped_column(JSONB, nullable=True)
    message: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class ProductImage(Base):
    """Tovarning QO'SHIMCHA rasmi (galereya, `apps/product/gallery.py`). ASOSIY rasm avvalgidek tovarning o'zida
    (`products.image_updated_at` + asosiy fayllar) — kassa, MXManager va katalog kontraktlari shu rasmni oladi; bu
    jadvalda faqat undan keyingilari. Fayllar MinIO'da: `products/{tenant}/{product}/g/{id}/{large|thumb|card}.webp`,
    bitta `id` ning fayllari hech qachon almashmaydi (asosiyga ko'tarilsa yozuv yopiladi, eski asosiy yangi yozuv
    bo'lib tushadi). Tartib — `position` (kichigi oldin), tengida `id`. O'chirilgan — `deleted_at`, fayllari
    ombordan olib tashlanadi."""
    __tablename__ = "product_images"
    __table_args__ = (
        Index("ix_product_images_product_position", "product_id", "position"),
    )

    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    width: Mapped[int] = mapped_column(Integer, nullable=False, default=0)          # katta rasm o'lchami (px)
    height: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)     # katta rasm hajmi
    # Katta rasm baytlarining sha1 — bitta tovarga bir xil rasm ikki marta qo'yilmasin
    image_hash: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    uploaded_by: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
