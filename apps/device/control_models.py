"""Kassa xatolari jurnali — MARKAZIY (control) bazada: dasturchi (SUPERADMIN) hamma kompaniyaning kassalaridagi xatolarni
bitta sahifada ko'rishi uchun (`/retail-admin/till-logs`). Kassa o'z xatolar jurnalining (`crash.log`) har yozuvini fonda
yuboradi — `POST /api/v1/devices/logs` (`apps/device/logs.py`). Alembic yo'q: jadval `ensure_control_schema` da yaratiladi."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from config.tenancy import ControlBase


class TillLog(ControlBase):
    __tablename__ = "till_logs"
    __table_args__ = (
        Index("ux_till_logs_key", "tenant_id", "key", unique=True),             # kalit bo'yicha idempotent
        Index("ix_till_logs_device", "tenant_id", "device_uuid", "created_at"),  # kunlik chegara + qurilma filtri
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False)
    company_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    device_uuid: Mapped[str] = mapped_column(String(100), nullable=False)
    device_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    branch_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    branch_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    username: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    app_version: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    platform: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    os_version: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    key: Mapped[str] = mapped_column(String(160), nullable=False)               # kassa bergan kalit (qurilma + vaqt + tartib)
    at: Mapped[datetime] = mapped_column(DateTime, nullable=False)              # kassa soati
    kind: Mapped[str] = mapped_column(String(40), nullable=False, index=True)   # flutter | dart | startup | abort | scanner | …
    message: Mapped[str] = mapped_column(Text, nullable=False)
    stack: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now, index=True)   # server soati
