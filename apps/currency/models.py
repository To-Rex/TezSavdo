"""Valyuta kurslari — kompaniya bazasida (`docs/MULTI_CURRENCY.md`).

Asosiy valyuta — so'm (UZS). Kurs: 1 birlik chet el valyutasi necha so'm (`rate`). Har yuklash tarixda qoladi: amaldagi
kurs — `valid_from` i eng oxirgi (kelajakdagilari hali kuchga kirmagan) qator. `branch_id` bo'sh — butun kompaniya uchun;
filial ko'rsatilgan bo'lsa faqat shu filialda (kompaniya kursidan yangiroq bo'lsa ustun — `service.current_rates`).
"""
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Index, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from apps.base.models import Base


class CurrencyRate(Base):
    __tablename__ = "currency_rates"
    __table_args__ = (Index("ix_currency_rates_lookup", "currency", "branch_id", "valid_from"),)

    company_id: Mapped[Optional[int]] = mapped_column(ForeignKey("companies.id"), nullable=True, index=True)
    # NULL — kompaniyaning hamma filiali uchun
    branch_id: Mapped[Optional[int]] = mapped_column(ForeignKey("branches.id"), nullable=True, index=True)
    currency: Mapped[str] = mapped_column(String(10), nullable=False, index=True)       # USD, EUR, RUB …
    # 1 birlik valyuta = `rate` so'm (kratnost 1 ga keltirilgan)
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    valid_from: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now, index=True)
    name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)             # 1C dagi nomi (ixtiyoriy)
    # 1C yozuv identifikatori (ixtiyoriy): berilsa qayta yuborish shu qatorni yangilaydi
    external_id: Mapped[Optional[str]] = mapped_column(String(100), unique=True, nullable=True, index=True)
    source: Mapped[str] = mapped_column(String(10), default="1C", server_default="1C", nullable=False)   # 1C | ADMIN
    created_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)           # admin panelda kim kiritdi

    def __str__(self):
        return f"{self.currency} = {self.rate} ({self.valid_from:%Y-%m-%d %H:%M})"
