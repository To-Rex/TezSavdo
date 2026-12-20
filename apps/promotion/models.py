import enum as python_enum
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import Boolean, DateTime
from sqlalchemy import Enum as SQLAlchemyEnum
from sqlalchemy import ForeignKey, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from apps.base.models import Base


class DiscountType(str, python_enum.Enum):
    PERCENT = "PERCENT"
    AMOUNT = "AMOUNT"
    FIXED_PRICE = "FIXED_PRICE"


class Promotion(Base):
    __tablename__ = "promotions"

    name: Mapped[str] = mapped_column(String, nullable=False, index=True)
    external_id: Mapped[Optional[str]] = mapped_column(
        String(100), unique=True, nullable=True, index=True
    )
    company_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("companies.id"), nullable=True, index=True
    )
    branch_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("branches.id"), nullable=True, index=True
    )

    discount_type: Mapped[DiscountType] = mapped_column(
        SQLAlchemyEnum(DiscountType, native_enum=False),
        default=DiscountType.PERCENT,
        nullable=False,
    )
    value: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)

    start_date: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    end_date: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    products: Mapped[list["PromotionProduct"]] = relationship(
        "PromotionProduct", back_populates="promotion_rel", cascade="all, delete-orphan"
    )

    def __str__(self):
        return str(self.name)


class PromotionProduct(Base):
    __tablename__ = "promotion_products"
    __table_args__ = (
        UniqueConstraint("promotion_id", "product_id", name="uq_promotion_product"),
    )

    promotion_id: Mapped[int] = mapped_column(
        ForeignKey("promotions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )

    promotion_rel: Mapped["Promotion"] = relationship(
        "Promotion", back_populates="products"
    )

    def __str__(self):
        return f"promo {self.promotion_id} -> product {self.product_id}"
