"""Sotuv nuqtasi (kassa stansiyasi): Kassa 1, Kassa 2 … — kassa dasturi
ishlayotgan joy. Kassalar (Naqd, Karta — `cashboxes`) 1C'ga to'lov turi sifatida
ketadi; sotuv nuqtasi esa faqat TezSavdo ichida: hisobot uchun, 1C'ga chiqmaydi.
"""
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from apps.base.models import Base


class PosStation(Base):
    __tablename__ = "pos_stations"

    name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    # Filialga bog'lanadi; null — hamma filial uchun umumiy (tavsiya etilmaydi)
    branch_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("branches.id"), nullable=True, index=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)

    # Smena: menejer ochadi/yopadi. Yopiq nuqtada kassa dasturi sotmaydi.
    is_open: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    opened_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    opened_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    closed_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)

    # Bandlik: kassir login qilganda qurilma nuqtani egallaydi; heartbeat bilan
    # ushlab turadi; 5 daqiqa jim bo'lsa bo'sh hisoblanadi.
    occupied_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    occupied_device: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    occupied_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    occupied_seen_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    def __str__(self):
        return str(self.name)


class ShiftReport(Base):
    """X / Z hisobot — sotuv nuqtasining smena hisoboti.

    X — oraliq: smena (oxirgi Z dan, bo'lmasa smena ochilganidan, bo'lmasa bugun
    00:00 dan) hozirgacha; smenani yopmaydi, istalgancha olinadi. Z — yakuniy:
    xuddi shu oyna, lekin olingach smena YOPILADI, nuqta bo'yicha raqamlanadi
    (1, 2, 3 …), keyingi X/Z shu vaqtdan boshlanadi. Yozuv o'chirilmaydi.
    Raqamlar sotuv jadvallaridan hisoblanib shu yerga muhrlanadi — keyin
    sotuv tahrirlansa ham hisobot o'zgarmaydi (fiskal Z kabi).
    """
    __tablename__ = "shift_reports"

    station_id: Mapped[int] = mapped_column(ForeignKey("pos_stations.id"), nullable=False, index=True)
    branch_id: Mapped[Optional[int]] = mapped_column(ForeignKey("branches.id"), nullable=True, index=True)
    company_id: Mapped[Optional[int]] = mapped_column(ForeignKey("companies.id"), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(1), nullable=False, index=True)          # 'X' | 'Z'
    number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)             # Z: nuqta bo'yicha tartib raqami
    period_from: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    period_to: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    generated_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    generated_by_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    supervisor_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)  # kim tasdiqladi
    sales: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    items: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=0, nullable=False)
    gross: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=0, nullable=False)
    discount: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=0, nullable=False)
    received: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=0, nullable=False)   # qarzsiz to'lovlar
    debt: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=0, nullable=False)       # qarzga
    cash_received: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=0, nullable=False)
    change_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=0, nullable=False)
    returns: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    returned: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=0, nullable=False)
    cancelled: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    by_payment: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    by_cashier: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    top_products: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    # Sotilgan tovarlarning TO'LIQ ro'yxati: nomi, narxi, miqdori, summasi (tovar×narx bo'yicha)
    lines: Mapped[list] = mapped_column(JSON, default=list, nullable=False, server_default="[]")
    # Cheklar bo'yicha: har bir chek (raqami, vaqti, kassir, mijoz, summa, to'lovlar)
    # o'z tovarlari bilan — kassa hisobotni chek-chek ko'rsatadi va xohlasa chop etadi
    receipts: Mapped[list] = mapped_column(JSON, default=list, nullable=False, server_default="[]")
    # Qo'shimcha ko'rsatkichlar: o'rtacha chek, birinchi/oxirgi sotuv vaqti, mijozlar,
    # chegirmali/qarzli cheklar soni, soatlar bo'yicha oqim
    extra: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False, server_default="{}")
    shift_closed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)

    def __str__(self):
        return f"{self.kind}{'#' + str(self.number) if self.number else ''} station {self.station_id}"
