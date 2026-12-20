"""Nasiya savdo moduli — kredit tariflari, nasiya shartnomalari, to'lov grafigi va to'lovlar.

1C `Перерасчет()` mantig'i: tarif foizi narx ustiga ustama bo'lib qo'shiladi;
`ВсегоОплата` — birdaniga to'langan summa; `Консигнация = Сумма − ВсегоОплата` —
nasiyaga ketgan qoldiq; `ГрафикаОплаты` — teng oylik to'lovlar (annuitetsiz).
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from apps.base.models import Base


class CreditTariff(Base):
    """Kredit tarifi: foiz va oylar soni (1C `Справочник.ТарифКредита`)."""
    __tablename__ = "credit_tariffs"

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    external_id: Mapped[Optional[str]] = mapped_column(String(100), unique=True, nullable=True, index=True)
    percent: Mapped[Decimal] = mapped_column(Numeric(9, 4), default=Decimal("0"), server_default="0", nullable=False)
    months: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)

    def __str__(self):
        return f"{self.name} ({self.percent}% / {self.months} oy)"


class InstallmentContract(Base):
    """Nasiya shartnomasi — odatdagi sotuvga (`sales`) bog'langan muddatli to'lov."""
    __tablename__ = "installment_contracts"

    external_id: Mapped[Optional[str]] = mapped_column(String(100), unique=True, nullable=True, index=True)
    sale_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("sales.id"), unique=True, nullable=True, index=True
    )
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), nullable=False, index=True)
    branch_id: Mapped[Optional[int]] = mapped_column(ForeignKey("branches.id"), nullable=True, index=True)
    tariff_id: Mapped[Optional[int]] = mapped_column(ForeignKey("credit_tariffs.id"), nullable=True, index=True)
    # Tarifning sotuv paytidagi nusxasi — tarif keyin o'zgarsa tarix buzilmaydi
    tariff_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    percent: Mapped[Decimal] = mapped_column(Numeric(9, 4), default=Decimal("0"), server_default="0", nullable=False)
    months: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    # СуммаСоСкидками — foiz qo'shilgan jami; ВсегоОплата — boshlang'ich to'lov;
    # Консигнация — nasiyaga ketgan qoldiq.
    total_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=Decimal("0"), server_default="0", nullable=False)
    paid_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=Decimal("0"), server_default="0", nullable=False)
    financed_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=Decimal("0"), server_default="0", nullable=False)
    monthly_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=Decimal("0"), server_default="0", nullable=False)
    first_payment_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    end_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    # ACTIVE / CLOSED / CANCELLED
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE", server_default="ACTIVE", nullable=False, index=True)
    # LOCAL / 1C
    source: Mapped[str] = mapped_column(String(10), default="LOCAL", server_default="LOCAL", nullable=False)
    comment: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    created_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    cancel_reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    synced_to_1c: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    onec_document_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    schedule: Mapped[list["InstallmentSchedule"]] = relationship(
        "InstallmentSchedule", back_populates="contract_rel", cascade="all, delete-orphan",
        order_by="InstallmentSchedule.seq",
    )
    payments: Mapped[list["InstallmentPayment"]] = relationship(
        "InstallmentPayment", back_populates="contract_rel", cascade="all, delete-orphan",
    )

    def __str__(self):
        return self.external_id or f"NS-{self.id}"


class InstallmentSchedule(Base):
    """Nasiya to'lov grafigi qatori (1C `ГрафикаОплаты`)."""
    __tablename__ = "installment_schedules"
    __table_args__ = (
        UniqueConstraint("contract_id", "seq", name="uq_installment_schedule_seq"),
    )

    contract_id: Mapped[int] = mapped_column(
        ForeignKey("installment_contracts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    paid_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=Decimal("0"), server_default="0", nullable=False)
    # PENDING / PARTIAL / PAID
    status: Mapped[str] = mapped_column(String(20), default="PENDING", server_default="PENDING", nullable=False)
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    contract_rel: Mapped["InstallmentContract"] = relationship("InstallmentContract", back_populates="schedule")

    @property
    def remaining(self) -> Decimal:
        return max(Decimal("0"), Decimal(self.amount or 0) - Decimal(self.paid_amount or 0))


class InstallmentPayment(Base):
    """Nasiya shartnomasi bo'yicha qabul qilingan to'lov (mijoz jurnaliga yozilgan)."""
    __tablename__ = "installment_payments"

    contract_id: Mapped[int] = mapped_column(
        ForeignKey("installment_contracts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    customer_transaction_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("customer_transactions.id"), nullable=True, index=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    payment_type: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    cashbox_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cashboxes.id"), nullable=True)
    note: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    created_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    synced_to_1c: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    onec_document_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    contract_rel: Mapped["InstallmentContract"] = relationship("InstallmentContract", back_populates="payments")


class ProductTag(Base):
    """Nasiya tovari tamg'asi — bitta tovarga cheksiz (1:N) tamg'a.

    Tamg'a — o'ziga xos raqamli kod (generatsiya generatori `apps/nasiya/tags.py`).
    `doc_id` — 1C hujjat id si: mahalliy yaratilgan tamg'alarda NULL, keyinchalik
    biriktiriladi. Bitta 1C hujjatida bir nechta tamg'a bo'ladi — shu sabab `doc_id`
    yagona emas (ko'p tamg'a bir hujjatga tegishli bo'ladi). Kod global UNIQUE;
    1C tez-tez bir xil `doc_id` bilan bir nechta tamg'a yuboradi.
    """
    __tablename__ = "nasiya_product_tags"
    __table_args__ = (
        Index("uq_nasiya_product_tags_code", "code", unique=True),
        Index("ix_nasiya_product_tags_doc_id", "doc_id",
              postgresql_where=text("doc_id IS NOT NULL AND deleted_at IS NULL")),
        Index("ix_nasiya_product_tags_product_id", "product_id"),
        Index("ix_nasiya_product_tags_product_created", "product_id", "id"),
    )

    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    doc_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    # Qurilma identifikatorlari — 1C dan ixtiyoriy (2026-12-19); mahalliy tamg'alarda bo'sh
    imei1: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    imei2: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    created_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)

    def __str__(self):
        return self.code


__all__ = ["CreditTariff", "InstallmentContract", "InstallmentSchedule", "InstallmentPayment", "ProductTag"]
