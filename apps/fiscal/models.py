import enum as python_enum
from typing import Optional

from sqlalchemy import Enum as SQLAlchemyEnum
from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from apps.base.models import Base


class FiscalReceiptStatus(str, python_enum.Enum):
    NOT_REQUIRED = "NOT_REQUIRED"
    PENDING = "PENDING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"


class FiscalReceipt(Base):
    __tablename__ = "fiscal_receipts"

    sale_id: Mapped[int] = mapped_column(
        ForeignKey("sales.id", ondelete="CASCADE"), nullable=False, index=True
    )
    fiscal_number: Mapped[Optional[str]] = mapped_column(
        String(200), nullable=True, index=True
    )
    qr_code: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[FiscalReceiptStatus] = mapped_column(
        SQLAlchemyEnum(FiscalReceiptStatus, native_enum=False),
        default=FiscalReceiptStatus.PENDING,
        nullable=False,
        index=True,
    )
    response: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    def __str__(self):
        return f"sale {self.sale_id}: {self.status}"
