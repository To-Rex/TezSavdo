from decimal import Decimal
from typing import Optional

from sqlalchemy import Boolean, ForeignKey, Index, Integer, Numeric, String, UniqueConstraint, text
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
    gtin: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    vat_rate: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), default=Decimal("0"), nullable=False
    )

    is_marked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_weighted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    barcodes: Mapped[list["ProductBarcode"]] = relationship(
        "ProductBarcode", back_populates="product_rel", cascade="all, delete-orphan"
    )
    prices: Mapped[list["Price"]] = relationship(
        "Price", back_populates="product_rel", cascade="all, delete-orphan"
    )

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
    price: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="UZS", nullable=False)

    product_rel: Mapped["Product"] = relationship(
        "Product", back_populates="prices"
    )

    def __str__(self):
        return f"{self.product_id} -> {self.price}"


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
