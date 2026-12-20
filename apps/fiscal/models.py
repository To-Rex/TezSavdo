import enum as python_enum
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import DateTime, Index, Numeric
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
    # Fiskal modul (E-POS Communicator) javobi: terminal, chek raqami, fiskal
    # belgi, vaqt (yyyyMMddHHmmss) — kassa chekka bosadi, admin tekshiradi.
    terminal_id: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    receipt_seq: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    fiscal_sign: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    fiscal_time: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)

    def __str__(self):
        return f"sale {self.sale_id}: {self.status}"


class FiscalEvent(Base):
    """Kassaning E-POS (fiskal modul) bilan MUAMMOSI — kassa o'z fiskal jurnalidan fonda yuboradi
    (`POST /fiscal/events`, `apps/fiscal/problems.py`): modul javob bermadi, chekni rad etdi yoki kassa chekni
    yubormadi (nasiya, IKPU yo'q, o'ram kodi topilmadi, kassir E-POS'ni o'chirgan). Muvaffaqiyatli almashinuvlar
    yuborilmaydi. `event_key` — kassa bergan kalit (qurilma + jurnal qatori + vaqt): qayta kelgan yozuv yangilanadi.
    Sotuvga ta'sir qilmaydi — faqat ko'rish uchun (admin panel «E-POS muammolari»)."""
    __tablename__ = "fiscal_events"
    __table_args__ = (Index("ux_fiscal_events_key", "event_key", unique=True),
                      Index("ix_fiscal_events_company_at", "company_id", "occurred_at"))

    event_key: Mapped[str] = mapped_column(String(160), nullable=False)
    company_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    branch_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    username: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    device_uuid: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    device_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    app_version: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)          # kassa soati
    method: Mapped[str] = mapped_column(String(40), nullable=False)                  # fastSale, refund, openZreport …
    external_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)   # sotuv / qaytarish raqami
    sale_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)           # topilgan sotuv (FK emas)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)                 # UNREACHABLE | REFUSED | NOT_SENT
    status: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)         # chek holati: PENDING | FAILED | NOT_REQUIRED
    reason: Mapped[str] = mapped_column(String(24), nullable=False, index=True)      # `problems.REASONS` kaliti
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)                # modulning o'z so'zlari
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=0, server_default="0")
    # Modulga ketgan so'rov (token niqoblangan) va javobi — qisqartirilgan; admin panelda faqat SUPERADMIN ko'radi
    request: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    response: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
