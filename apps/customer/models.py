import enum as python_enum
from decimal import Decimal
from typing import Optional

from sqlalchemy import Enum as SQLAlchemyEnum
from sqlalchemy import ForeignKey, Index, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from apps.base.models import Base


class CustomerTransactionType(str, python_enum.Enum):
    SALE = "SALE"
    RETURN = "RETURN"
    PAYMENT = "PAYMENT"
    BONUS = "BONUS"
    CORRECTION = "CORRECTION"


class Customer(Base):
    __tablename__ = "customers"

    name: Mapped[str] = mapped_column(String, nullable=False, index=True)
    external_id: Mapped[Optional[str]] = mapped_column(
        String(100), unique=True, nullable=True, index=True
    )
    phone_number: Mapped[Optional[str]] = mapped_column(
        String(50), nullable=True, index=True
    )
    card_number: Mapped[Optional[str]] = mapped_column(
        String(100), unique=True, nullable=True, index=True
    )
    address: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    company_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("companies.id"), nullable=True, index=True
    )
    balance: Mapped[Decimal] = mapped_column(
        Numeric(16, 2), default=Decimal("0"), nullable=False
    )

    transactions: Mapped[list["CustomerTransaction"]] = relationship(
        "CustomerTransaction", back_populates="customer_rel", cascade="all, delete-orphan"
    )
    # Dinamik multivalyuta balanslar (USD, EUR, ... — istalgan kod).
    # lazy="selectin": async so'rovlarda avtomatik yuklanadi.
    balances: Mapped[list["CustomerBalance"]] = relationship(
        "CustomerBalance", back_populates="customer_rel",
        cascade="all, delete-orphan", lazy="selectin",
    )

    def __str__(self):
        return str(self.name)


class CustomerBalance(Base):
    __tablename__ = "customer_balances"
    __table_args__ = (
        UniqueConstraint("customer_id", "currency", name="uq_customer_balance_currency"),
    )

    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    currency: Mapped[str] = mapped_column(String(10), nullable=False)
    amount: Mapped[Decimal] = mapped_column(
        Numeric(16, 2), default=Decimal("0"), nullable=False
    )

    customer_rel: Mapped["Customer"] = relationship(
        "Customer", back_populates="balances"
    )

    def __str__(self):
        return f"customer {self.customer_id}: {self.currency} {self.amount}"


class CustomerTransaction(Base):
    __tablename__ = "customer_transactions"
    # Mijoz ledger'i bo'yicha tarix so'rovlari uchun
    __table_args__ = (
        Index("ix_customer_transactions_customer_created", "customer_id", "created_at"),
    )

    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    transaction_type: Mapped[CustomerTransactionType] = mapped_column(
        SQLAlchemyEnum(CustomerTransactionType, native_enum=False),
        nullable=False,
        index=True,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    # Qaysi valyutada (multivalyuta balans bilan bir xil kod)
    currency: Mapped[str] = mapped_column(
        String(10), default="UZS", server_default="UZS", nullable=False, index=True
    )
    # Qarz to'lovi qaysi kassaga tushdi va qanday to'landi
    cashbox_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("cashboxes.id"), nullable=True, index=True
    )
    payment_type: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True, index=True
    )
    sale_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("sales.id"), nullable=True, index=True
    )
    note: Mapped[Optional[str]] = mapped_column(String, nullable=True)

    customer_rel: Mapped["Customer"] = relationship(
        "Customer", back_populates="transactions"
    )

    def __str__(self):
        return f"{self.transaction_type} {self.amount} (customer {self.customer_id})"
