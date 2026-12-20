"""Mijoz ilovasi bannerlari («Nima yangiliklar?») — kompaniya yoki filial bo'yicha, sana oralig'i va tartib bilan.

Rasm MinIO'da (`apps/banner/images.py`: 3:4, ~600×800 WEBP); jadvalda faqat `image_updated_at` belgisi (bor/yo'q + versiya).
Havola: `link_type` category | product | promotion | url, `link_value` — id yoki https manzil. Yozuv o'chirilmaydi —
`deleted_at`.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from apps.base.models import Base

LINK_TYPES = ("category", "product", "promotion", "url")


class Banner(Base):
    __tablename__ = "banners"

    company_id: Mapped[Optional[int]] = mapped_column(ForeignKey("companies.id"), nullable=True, index=True)
    branch_id: Mapped[Optional[int]] = mapped_column(ForeignKey("branches.id"), nullable=True, index=True)  # NULL — hamma filial
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    link_type: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    link_value: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    starts_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    ends_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    image_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_by: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)

    def __str__(self):
        return self.title or f"Banner #{self.id}"
