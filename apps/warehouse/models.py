import enum as python_enum
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import Boolean, DateTime, Enum as SQLAlchemyEnum
from sqlalchemy import ForeignKey, Index, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from apps.base.models import Base


class MovementType(str, python_enum.Enum):
    INCOME = "INCOME"
    SALE = "SALE"
    RETURN = "RETURN"
    TRANSFER_IN = "TRANSFER_IN"
    TRANSFER_OUT = "TRANSFER_OUT"
    ADJUSTMENT = "ADJUSTMENT"
    WRITE_OFF = "WRITE_OFF"
    # Ta'minotchiga qaytarish (1C SUPPLIER_RETURN): tovar omborda kamayadi,
    # lekin bu hisobdan chiqarish emas — yuk yetkazib beruvchiga qaytarildi
    SUPPLIER_RETURN = "SUPPLIER_RETURN"
    # Bekor qilingan sotuv tovari omborga qaytdi
    SALE_CANCEL = "SALE_CANCEL"
    # Qaytarish bekor qilindi (adashib qaytarilgan): tovar ombordan qayta chiqdi (minus)
    RETURN_CANCEL = "RETURN_CANCEL"
    # Sotuv tahrirlandi: farq qadar (minus — qo'shimcha sotildi, plus — qaytdi)
    SALE_EDIT = "SALE_EDIT"
    # Reviziya (1C INVENTORY_AUDIT): hisobdagi va sanalgan miqdor farqi —
    # kamomad (minus) / ortiqcha (plus), farq 0 bo'lsa ham qator qoladi
    INVENTORY_AUDIT = "INVENTORY_AUDIT"
    # To'plam (sovg'a to'plami, `apps/product/bundles.py`): to'plamlar soni 1C dan o'rnatildi (yig'ildi / tuzatildi)
    BUNDLE_ASSEMBLE = "BUNDLE_ASSEMBLE"
    # To'plam sochib yuborildi (1C BUNDLE_BREAK): to'plam kamaydi (minus), «qo'sh» tovarlari qoldiqqa qo'shildi (plus)
    BUNDLE_BREAK = "BUNDLE_BREAK"


class Warehouse(Base):
    __tablename__ = "warehouses"

    name: Mapped[str] = mapped_column(String, nullable=False, index=True)
    external_id: Mapped[Optional[str]] = mapped_column(
        String(100), unique=True, nullable=True, index=True
    )
    branch_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("branches.id"), nullable=True, index=True
    )
    company_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("companies.id"), nullable=True, index=True
    )

    # Filialning asosiy ombori (filialda bittagina): kassa dasturi sukut bo'yicha shuni tanlaydi
    is_main: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)

    stocks: Mapped[list["Stock"]] = relationship(
        "Stock", back_populates="warehouse_rel", cascade="all, delete-orphan"
    )

    def __str__(self):
        return str(self.name)


class Stock(Base):
    __tablename__ = "stocks"
    __table_args__ = (
        UniqueConstraint("product_id", "warehouse_id", name="uq_stock_product_warehouse"),
    )

    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    warehouse_id: Mapped[int] = mapped_column(
        ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    quantity: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), default=Decimal("0"), nullable=False
    )

    warehouse_rel: Mapped["Warehouse"] = relationship(
        "Warehouse", back_populates="stocks"
    )

    def __str__(self):
        return f"{self.product_id}@{self.warehouse_id}: {self.quantity}"


class StockMovement(Base):
    __tablename__ = "stock_movements"
    # Eng tez o'sadigan jadval — tarix hisobotlari katta hajmda ham tez
    # ishlashi uchun kompozit + BRIN indekslar (ma'lumot hech qachon o'chmaydi)
    __table_args__ = (
        Index("ix_stock_movements_product_created", "product_id", "created_at"),
        Index("ix_stock_movements_warehouse_created", "warehouse_id", "created_at"),
        Index("ix_stock_movements_created_brin", "created_at", postgresql_using="brin"),
    )

    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id"), nullable=False, index=True
    )
    warehouse_id: Mapped[int] = mapped_column(
        ForeignKey("warehouses.id"), nullable=False, index=True
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    movement_type: Mapped[MovementType] = mapped_column(
        SQLAlchemyEnum(MovementType, native_enum=False), nullable=False, index=True
    )
    document_type: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    document_id: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True, index=True
    )
    # Hujjat sanasi (1C'dan, backdating): qoldiq baribir HOZIRGI holatga
    # qo'llanadi (tovar jismonan ko'chgan), lekin hisobotlar shu sana kesimida
    # ko'rsatiladi. `created_at` — qachon kiritilgani (audit, o'zgarmaydi);
    # NULL — hujjat sanasi berilmagan, `created_at` bilan bir xil hisoblanadi.
    document_date: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True, index=True
    )
    note: Mapped[Optional[str]] = mapped_column(String, nullable=True)

    def __str__(self):
        return f"{self.movement_type} {self.quantity} ({self.product_id}@{self.warehouse_id})"
