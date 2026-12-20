"""Kassaning E-POS (fiskal modul) bilan aloqasi — MARKAZIY (control) bazada: SUPERADMIN hamma kompaniyaning kassalarini
bitta sahifada ko'rishi uchun (`/retail-admin/fiscal/tills`). Har kassa (qurilma) uchun bitta qator — kassa har 5 daqiqada
va holat o'zgarganda yangilaydi (`POST /fiscal/events` → `link`, `apps/fiscal/problems.py`). Muammolarning o'zi kompaniya
bazasida (`fiscal_events`)."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from config.tenancy import ControlBase


class FiscalLink(ControlBase):
    __tablename__ = "fiscal_links"
    __table_args__ = (Index("ux_fiscal_links_device", "tenant_id", "device_uuid", unique=True),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    company_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    device_uuid: Mapped[str] = mapped_column(String(100), nullable=False)
    device_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    branch_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    branch_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    username: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    app_version: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    link: Mapped[str] = mapped_column(String(10), nullable=False, default="UNKNOWN")    # OK | DOWN | UNKNOWN
    message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)                 # aloqa xatosi (DOWN bo'lsa)
    link_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)        # oxirgi almashinuv (kassa soati)
    down_since: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)     # qachondan beri javob yo'q (kassa soati)
    pending: Mapped[int] = mapped_column(Integer, nullable=False, default=0)            # modulni kutayotgan cheklar
    last_problem: Mapped[Optional[str]] = mapped_column(Text, nullable=True)            # oxirgi rad javobi (keyingi imzogacha)
    address: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)          # Communicator manzili (tokensiz)
    reported_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)   # server soati
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
