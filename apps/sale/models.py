import enum as python_enum
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import Boolean, DateTime
from sqlalchemy import Enum as SQLAlchemyEnum
from sqlalchemy import ForeignKey, Index, Integer, Numeric, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from apps.base.models import Base


class SaleStatus(str, python_enum.Enum):
    COMPLETED = "COMPLETED"
    RETURNED = "RETURNED"
    PARTIAL_RETURN = "PARTIAL_RETURN"
    CANCELLED = "CANCELLED"


class FiscalStatus(str, python_enum.Enum):
    NOT_REQUIRED = "NOT_REQUIRED"
    PENDING = "PENDING"
    DONE = "DONE"
    FAILED = "FAILED"


class PaymentType(str, python_enum.Enum):
    CASH = "CASH"
    CARD = "CARD"
    TRANSFER = "TRANSFER"
    BONUS = "BONUS"
    DEBT = "DEBT"
    OTHER = "OTHER"


class PaymentStatus(str, python_enum.Enum):
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class Cashbox(Base):
    __tablename__ = "cashboxes"

    name: Mapped[str] = mapped_column(String, nullable=False, index=True)
    external_id: Mapped[Optional[str]] = mapped_column(
        String(100), unique=True, nullable=True, index=True
    )
    branch_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("branches.id"), nullable=True, index=True
    )
    device_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("devices.id"), nullable=True, index=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    def __str__(self):
        return str(self.name)


class Sale(Base):
    __tablename__ = "sales"
    # Hisobotlar katta hajmda ham tez ishlashi uchun kompozit indekslar
    __table_args__ = (
        Index("ix_sales_branch_created", "branch_id", "created_at"),
        Index("ix_sales_created", "created_at"),
    )

    # POS yuboradigan unikal ID — dublikatdan himoya (idempotency)
    external_id: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False, index=True
    )
    branch_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("branches.id"), nullable=True, index=True
    )
    warehouse_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("warehouses.id"), nullable=True, index=True
    )
    cashbox_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("cashboxes.id"), nullable=True, index=True
    )
    cashier_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id"), nullable=True, index=True
    )
    customer_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("customers.id"), nullable=True, index=True
    )

    total_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(16, 2), default=Decimal("0"), nullable=False
    )
    status: Mapped[SaleStatus] = mapped_column(
        SQLAlchemyEnum(SaleStatus, native_enum=False),
        default=SaleStatus.COMPLETED,
        nullable=False,
        index=True,
    )
    fiscal_status: Mapped[FiscalStatus] = mapped_column(
        SQLAlchemyEnum(FiscalStatus, native_enum=False),
        default=FiscalStatus.NOT_REQUIRED,
        nullable=False,
        index=True,
    )

    sold_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    synced_to_1c: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    onec_document_id: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True
    )

    # Bekor qilish (storno): sotuv o'chirilmaydi, status CANCELLED bo'ladi.
    # Qoldiq omborga qaytadi, mijoz qarzi yopiladi, hisobotlarga kirmaydi.
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # Kim bekor qildi: "1C" yoki foydalanuvchi nomi
    cancelled_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    cancel_reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    # Tahrir tarixi: nechinchi versiya (0 — asl), oxirgi tahrir qachon va kim.
    # Har tahrirning oldingi/keyingi holati sale_revisions da to'liq saqlanadi.
    revision: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    edited_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    edited_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    items: Mapped[list["SaleItem"]] = relationship(
        "SaleItem", back_populates="sale_rel", cascade="all, delete-orphan"
    )
    payments: Mapped[list["Payment"]] = relationship(
        "Payment", back_populates="sale_rel", cascade="all, delete-orphan"
    )
    returns: Mapped[list["SaleReturn"]] = relationship(
        "SaleReturn", back_populates="sale_rel"
    )
    revisions: Mapped[list["SaleRevision"]] = relationship(
        "SaleRevision", back_populates="sale_rel", cascade="all, delete-orphan",
        order_by="SaleRevision.revision",
    )

    # 1C kodlari (branch/warehouse/cashbox_external_id) apps/base/external_refs.py
    # da column_property sifatida biriktiriladi — qo'shimcha so'rovsiz keladi

    def __str__(self):
        return f"{self.external_id} ({self.total_amount})"


class SaleItem(Base):
    __tablename__ = "sale_items"
    # BRIN — append-only jadvalda sana bo'yicha arzon diapazon indeksi
    __table_args__ = (
        Index("ix_sale_items_created_brin", "created_at", postgresql_using="brin"),
    )

    sale_id: Mapped[int] = mapped_column(
        ForeignKey("sales.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id"), nullable=False, index=True
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    discount: Mapped[Decimal] = mapped_column(
        Numeric(16, 2), default=Decimal("0"), nullable=False
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)

    sale_rel: Mapped["Sale"] = relationship("Sale", back_populates="items")

    def __str__(self):
        return f"sale {self.sale_id}: product {self.product_id} x {self.quantity}"


class Payment(Base):
    __tablename__ = "payments"

    sale_id: Mapped[int] = mapped_column(
        ForeignKey("sales.id", ondelete="CASCADE"), nullable=False, index=True
    )
    payment_type: Mapped[PaymentType] = mapped_column(
        SQLAlchemyEnum(PaymentType, native_enum=False), nullable=False, index=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    status: Mapped[PaymentStatus] = mapped_column(
        SQLAlchemyEnum(PaymentStatus, native_enum=False),
        default=PaymentStatus.COMPLETED,
        nullable=False,
    )
    # To'lov qaysi kassaga tushdi (aralash to'lovda har qatorga o'z kassasi).
    # POS ko'rsatmasa — sotuv kassasi yoziladi.
    cashbox_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("cashboxes.id"), nullable=True, index=True
    )

    sale_rel: Mapped["Sale"] = relationship("Sale", back_populates="payments")

    def __str__(self):
        return f"sale {self.sale_id}: {self.payment_type} {self.amount}"


class SaleReturn(Base):
    __tablename__ = "sale_returns"

    external_id: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False, index=True
    )
    sale_id: Mapped[int] = mapped_column(
        ForeignKey("sales.id"), nullable=False, index=True
    )
    total_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    # Qaytarilgan tovarlardagi umumiy chegirma (sotuvdagi kabi)
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(16, 2), default=Decimal("0"), server_default="0", nullable=False
    )
    reason: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    cashier_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    returned_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    synced_to_1c: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    onec_document_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    sale_rel: Mapped["Sale"] = relationship("Sale", back_populates="returns")
    items: Mapped[list["SaleReturnItem"]] = relationship(
        "SaleReturnItem", back_populates="return_rel", cascade="all, delete-orphan"
    )
    payments: Mapped[list["ReturnPayment"]] = relationship(
        "ReturnPayment", back_populates="return_rel", cascade="all, delete-orphan"
    )

    # 1C kodlari — apps/base/external_refs.py da biriktiriladi

    def __str__(self):
        return f"{self.external_id} (sale {self.sale_id})"


class SaleReturnItem(Base):
    __tablename__ = "sale_return_items"

    return_id: Mapped[int] = mapped_column(
        ForeignKey("sale_returns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id"), nullable=False, index=True
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    # Sotuvdagi kabi: chegirma alohida, amount esa brutto summa
    discount: Mapped[Decimal] = mapped_column(
        Numeric(16, 2), default=Decimal("0"), server_default="0", nullable=False
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)

    return_rel: Mapped["SaleReturn"] = relationship(
        "SaleReturn", back_populates="items"
    )

    def __str__(self):
        return f"return {self.return_id}: product {self.product_id} x {self.quantity}"


class ReturnPayment(Base):
    """Qaytarishda pul qaysi kassadan chiqdi (sotuvdagi Payment kabi).

    Aralash qaytarishda har qator o'z kassasiga tegishli bo'ladi; DEBT
    turi — pul berilmasdan mijoz qarzi kamaytirilgani.
    """

    __tablename__ = "return_payments"

    return_id: Mapped[int] = mapped_column(
        ForeignKey("sale_returns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    payment_type: Mapped[PaymentType] = mapped_column(
        SQLAlchemyEnum(PaymentType, native_enum=False), nullable=False, index=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    status: Mapped[PaymentStatus] = mapped_column(
        SQLAlchemyEnum(PaymentStatus, native_enum=False),
        default=PaymentStatus.COMPLETED,
        nullable=False,
    )
    cashbox_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("cashboxes.id"), nullable=True, index=True
    )

    return_rel: Mapped["SaleReturn"] = relationship(
        "SaleReturn", back_populates="payments"
    )

    def __str__(self):
        return f"return {self.return_id}: {self.payment_type} {self.amount}"


class SaleRevision(Base):
    """Sotuv tahririning tarixi: har o'zgarishda oldingi va keyingi to'liq holat.

    Hech qachon o'chirilmaydi (faqat sotuvning o'zi bilan). `before`/`after` —
    sotuv sarlavhasi, qatorlari va to'lovlarining JSON surati; `diff` — nima
    o'zgargani (maydonlar, tovar farqlari, to'lov farqlari).
    """
    __tablename__ = "sale_revisions"

    sale_id: Mapped[int] = mapped_column(
        ForeignKey("sales.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Tahrirdan KEYINGI versiya raqami (sales.revision bilan bir xil)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    changed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    # "1C" yoki foydalanuvchi nomi
    changed_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    # 1C | api | admin
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="api")
    reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    before: Mapped[dict] = mapped_column(JSONB, nullable=False)
    after: Mapped[dict] = mapped_column(JSONB, nullable=False)
    diff: Mapped[dict] = mapped_column(JSONB, nullable=False)

    sale_rel: Mapped["Sale"] = relationship("Sale", back_populates="revisions")

    def __str__(self):
        return f"sale {self.sale_id} rev {self.revision}"
