import enum as python_enum
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import Boolean, DateTime
from sqlalchemy import Enum as SQLAlchemyEnum
from sqlalchemy import ForeignKey, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from apps.base.models import Base
from apps.promotion import rules


class DiscountType(str, python_enum.Enum):
    PERCENT = "PERCENT"
    AMOUNT = "AMOUNT"
    FIXED_PRICE = "FIXED_PRICE"


class PromotionKind(str, python_enum.Enum):
    """Aksiya qoidasi (apps/promotion/rules.py): PRODUCT — tovarga chegirma (avvalgi yagona tur),
    BUY_X_GET_Y — 1+1 / 2+1 / «3 ta olsang 2 taga», CART — savat summasi ≥ N bo'lsa, BUNDLE — to'plam narxi."""
    PRODUCT = "PRODUCT"
    BUY_X_GET_Y = "BUY_X_GET_Y"
    CART = "CART"
    BUNDLE = "BUNDLE"
    TIERED = "TIERED"


class PromotionScope(str, python_enum.Enum):
    """Aksiya qaysi tovarlarga: ro'yxat (promotion_products), kategoriyalar (promotion_categories), hammasi."""
    PRODUCTS = "PRODUCTS"
    CATEGORIES = "CATEGORIES"
    ALL = "ALL"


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

    # ---- qoida (rules.py): avvalgi aksiyalar PRODUCT / PRODUCTS bilan aynan avvalgidek ishlaydi
    kind: Mapped[str] = mapped_column(String(20), default="PRODUCT", server_default="PRODUCT", nullable=False)
    scope: Mapped[str] = mapped_column(String(20), default="PRODUCTS", server_default="PRODUCTS", nullable=False)
    buy_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=Decimal("0"), server_default="0", nullable=False)
    get_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=Decimal("0"), server_default="0", nullable=False)
    get_discount_percent: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), default=Decimal("100"), server_default="100", nullable=False
    )
    min_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=Decimal("0"), server_default="0", nullable=False)
    min_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=Decimal("0"), server_default="0", nullable=False)
    max_discount: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=Decimal("0"), server_default="0", nullable=False)
    max_uses: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    gift_product_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True
    )
    gift_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=Decimal("0"), server_default="0", nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    stackable: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    mix_and_match: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    customer_only: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    days_of_week: Mapped[str] = mapped_column(String(20), default="", server_default="", nullable=False)
    time_from: Mapped[str] = mapped_column(String(5), default="", server_default="", nullable=False)
    time_to: Mapped[str] = mapped_column(String(5), default="", server_default="", nullable=False)
    receipt_text: Mapped[str] = mapped_column(String(200), default="", server_default="", nullable=False)

    products: Mapped[list["PromotionProduct"]] = relationship(
        "PromotionProduct", back_populates="promotion_rel", cascade="all, delete-orphan"
    )
    categories: Mapped[list["PromotionCategory"]] = relationship(
        "PromotionCategory", back_populates="promotion_rel", cascade="all, delete-orphan"
    )
    # Pog'onali narx (kind = TIERED): har pog'ona — «shu miqdordan boshlab, bir donasi shu narxda».
    # `order_by` — kichikdan katta, saqlash tartibi ham shu (kassa oxirgi mos pog'onani oladi).
    tiers: Mapped[list["PromotionTier"]] = relationship(
        "PromotionTier", back_populates="promotion_rel", cascade="all, delete-orphan",
        order_by="PromotionTier.min_qty",
    )

    @property
    def rule_text(self) -> str:
        """Bir qatorlik qoida — «2+1», «≥ 100 000 so'm → −5%», «−10% (kamida 3 ta)»."""
        return rules.rule_text(
            kind=self.kind, discount_type=getattr(self.discount_type, "value", self.discount_type),
            value=self.value, buy_qty=self.buy_qty, get_qty=self.get_qty,
            get_discount_percent=self.get_discount_percent, min_qty=self.min_qty, min_amount=self.min_amount,
            max_discount=self.max_discount, gift_product_id=self.gift_product_id, gift_qty=self.gift_qty,
            max_uses=self.max_uses,
            tiers=[(t.min_qty, t.price) for t in self.tiers] if self.kind == "TIERED" else None,
        )

    @property
    def schedule_text(self) -> str:
        return rules.schedule_text(self.days_of_week, self.time_from, self.time_to)

    @property
    def kind_label(self) -> str:
        return rules.KIND_LABELS.get(self.kind, self.kind)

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


class PromotionCategory(Base):
    """Aksiya kategoriyaga (scope = CATEGORIES): shu kategoriyadagi hamma tovar aksiyada."""
    __tablename__ = "promotion_categories"
    __table_args__ = (
        UniqueConstraint("promotion_id", "category_id", name="uq_promotion_category"),
    )

    promotion_id: Mapped[int] = mapped_column(
        ForeignKey("promotions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category_id: Mapped[int] = mapped_column(
        ForeignKey("product_categories.id", ondelete="CASCADE"), nullable=False, index=True
    )

    promotion_rel: Mapped["Promotion"] = relationship(
        "Promotion", back_populates="categories"
    )

    def __str__(self):
        return f"promo {self.promotion_id} -> category {self.category_id}"


class PromotionTier(Base):
    """Pog'onali narx qatori (kind = TIERED): «shu miqdordan boshlab, bir donasi shu narxda».

    Misol (kartoshka): 1 kg → 12 000, 2 kg dan → 10 000, 3 kg dan → 8 000, 10 kg dan → 5 000.
    `min_qty` — shu pog'onaning PASTKI chegarasi; yuqori chegara — keyingi pog'onaning `min_qty` si
    (eng katta pog'ona — chegarasiz). Miqdor `min_qty` dan kichik bo'lsa — oldingi pog'ona (yoki oddiy narx).

    Nega ALOHIDA jadval: bitta aksiyada cheksiz pog'ona (10, 50, 100) bo'lishi mumkin — `promotions` ga
    ustun qo'shsak faqat 3-4 tasi sig'ardi; shu sabab `promotion_products` naqshidagi bog'langan jadval.
    Miqdor O'LCHOV BIRLIGIDA (kg tovar uchun — kg; dona tovar uchun — dona), narx — BIR DONA (kg) uchun.
    """
    __tablename__ = "promotion_tiers"
    __table_args__ = (
        UniqueConstraint("promotion_id", "min_qty", name="uq_promotion_tier_qty"),
    )

    promotion_id: Mapped[int] = mapped_column(
        ForeignKey("promotions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Shu miqdordan boshlab (o'lchov birligida; 0 — har doim, ya'ni tayanch narx)
    min_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    # Bir dona (kg) narxi — so'mda
    price: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)

    promotion_rel: Mapped["Promotion"] = relationship("Promotion", back_populates="tiers")

    def __str__(self):
        return f"promo {self.promotion_id}: {self.min_qty}+ → {self.price}"
