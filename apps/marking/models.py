import enum as python_enum
from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, Integer
from sqlalchemy import Enum as SQLAlchemyEnum
from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from apps.base.models import Base


class MarkingCodeStatus(str, python_enum.Enum):
    IN_STOCK = "IN_STOCK"
    SOLD = "SOLD"
    RETURNED = "RETURNED"
    WRITTEN_OFF = "WRITTEN_OFF"


class MarkingCode(Base):
    __tablename__ = "marking_codes"

    code: Mapped[str] = mapped_column(
        String(500), unique=True, nullable=False, index=True
    )
    gtin: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, index=True)
    product_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("products.id"), nullable=True, index=True
    )
    warehouse_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("warehouses.id"), nullable=True, index=True
    )
    sale_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("sales.id"), nullable=True, index=True
    )
    status: Mapped[MarkingCodeStatus] = mapped_column(
        SQLAlchemyEnum(MarkingCodeStatus, native_enum=False),
        default=MarkingCodeStatus.IN_STOCK,
        nullable=False,
        index=True,
    )
    received_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    sold_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Hisobdan chiqarish izi (tashqi savdo paneli «Markirovka chiqim»): kim, qachon, nima sababdan.
    written_off_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, index=True)
    written_off_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    write_off_reason: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    write_off_note: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    # ASL Belgisi integratsiyasi keyinroq qo'shiladi — hozircha holat saqlanadi
    asl_synced: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    asl_response: Mapped[Optional[str]] = mapped_column(String, nullable=True)

    def __str__(self):
        return f"{self.code[:30]} ({self.status})"
