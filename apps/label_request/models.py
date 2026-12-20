"""Etiketka so'rovlari: kassa (omborchi) yig'ib «Yuborish» qilgan tovarlar ro'yxati —
MXManager'dagi «Kelganlar» sahifasi uchun.

Mustaqil jadval: qoldiq, harakatlar, sotuv, narx, tovar jadvallariga FK yo'q —
ro'yxat tovarlarning yuborilgan paytdagi SURATI (nomi, kodlari, soni) sifatida
JSON'da saqlanadi. Hech qanday hisob-kitobga ta'sir qilmaydi; faqat chop etish
uchun. Tenant (kompaniya) bazasida yashaydi.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from apps.base.models import Base


class LabelRequestStatus:
    NEW = "NEW"
    PRINTED = "PRINTED"


class LabelRequest(Base):
    __tablename__ = "label_requests"
    __table_args__ = (
        Index("ix_label_requests_branch_status", "branch_id", "status"),
        Index("ix_label_requests_updated", "updated_at"),
    )

    # Kassa bergan hujjat raqami (LBL-<qurilma>-<vaqt>) — bir marta yuboriladi
    document_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    branch_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    warehouse_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    username: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    device_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=LabelRequestStatus.NEW, index=True)
    item_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # [{product_id, product_external_id, barcode, name, quantity, weight_grams, unit}]
    items: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    printed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    printed_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    def __str__(self):
        return f"{self.document_id} ({self.item_count} items, {self.status})"
