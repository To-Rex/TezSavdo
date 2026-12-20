import enum as python_enum
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime
from sqlalchemy import Enum as SQLAlchemyEnum
from sqlalchemy import ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from apps.base.models import Base


class SyncEntityType(str, python_enum.Enum):
    SALE = "SALE"
    RETURN = "RETURN"
    PAYMENT = "PAYMENT"
    # Kashbek bonus harakati (customer_bonus_transactions): CB-<sotuv raqami>
    BONUS = "BONUS"
    CUSTOMER = "CUSTOMER"
    MARKING = "MARKING"
    STOCK_MOVEMENT = "STOCK_MOVEMENT"
    # Nasiya savdo: shartnoma + to'lov grafigi va nasiya to'lovi
    INSTALLMENT = "INSTALLMENT"
    INSTALLMENT_PAYMENT = "INSTALLMENT_PAYMENT"
    # Gibrid rejim: dasturda ta'minotchiga to'langan pul (`SP-<tranzaksiya id>`) — apps/retail_admin/supplier_ledger.py
    SUPPLIER_PAYMENT = "SUPPLIER_PAYMENT"


class SyncOperation(str, python_enum.Enum):
    CREATE = "CREATE"
    UPDATE = "UPDATE"
    DELETE = "DELETE"
    # Sotuv bekor qilindi (storno) — 1C ga shu operatsiya bilan boradi
    CANCEL = "CANCEL"


class SyncStatus(str, python_enum.Enum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    DONE = "DONE"
    FAILED = "FAILED"


class SyncDirection(str, python_enum.Enum):
    TO_1C = "TO_1C"
    FROM_1C = "FROM_1C"
    FROM_POS = "FROM_POS"
    TO_POS = "TO_POS"


class SyncQueue(Base):
    __tablename__ = "sync_queue"
    # Partial indeks: DONE yozuvlar millionlab to'plansa ham worker faqat
    # aktiv (PENDING/PROCESSING) qismni ko'radi — o'chirish umuman kerak emas
    __table_args__ = (
        Index(
            "ix_sync_queue_active",
            "status",
            "id",
            postgresql_where=text("status IN ('PENDING', 'PROCESSING')"),
        ),
    )

    entity_type: Mapped[SyncEntityType] = mapped_column(
        SQLAlchemyEnum(SyncEntityType, native_enum=False), nullable=False, index=True
    )
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    external_id: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True, index=True
    )
    operation: Mapped[SyncOperation] = mapped_column(
        SQLAlchemyEnum(SyncOperation, native_enum=False),
        default=SyncOperation.CREATE,
        nullable=False,
    )
    payload: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[SyncStatus] = mapped_column(
        SQLAlchemyEnum(SyncStatus, native_enum=False),
        default=SyncStatus.PENDING,
        nullable=False,
        index=True,
    )
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    processed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    company_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("companies.id"), nullable=True, index=True
    )

    def __str__(self):
        return f"{self.entity_type}:{self.entity_id} {self.status}"


class SyncLog(Base):
    __tablename__ = "sync_logs"
    __table_args__ = (
        Index("ix_sync_logs_direction_created", "direction", "created_at"),
        Index("ix_sync_logs_created_brin", "created_at", postgresql_using="brin"),
    )

    entity_type: Mapped[Optional[str]] = mapped_column(
        String(50), nullable=True, index=True
    )
    entity_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    direction: Mapped[SyncDirection] = mapped_column(
        SQLAlchemyEnum(SyncDirection, native_enum=False), nullable=False, index=True
    )
    status: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Kompaniya izolyatsiyasi uchun: log qaysi kompaniyaga tegishli
    # (NULL — umumiy/eski yozuvlar, hamma admin ko'radi)
    company_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("companies.id"), nullable=True, index=True
    )

    def __str__(self):
        return f"{self.direction} {self.entity_type}:{self.entity_id}"
