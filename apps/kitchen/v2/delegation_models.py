"""Hisobot boti uchun faqat o'qish kaliti (CR9) — MARKAZIY (control) bazada: kalit qaysi kompaniyaniki ekanini so'rov
tenant'i aniqlanmasdan oldin topish uchun (`tenant_middleware`). Xom kalit faqat yaratilganda bir marta beriladi;
bazada faqat SHA-256. Yozuvlar o'chirilmaydi — bekor qilinadi (`status=REVOKED`, sabab bilan)."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import JSON, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from config.tenancy import ControlBase


class KitchenBotDelegation(ControlBase):
    __tablename__ = "kitchen_bot_delegations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_id: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, index=True)     # del_… (ochiq)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    prefix: Mapped[str] = mapped_column(String(24), nullable=False)        # xom kalit boshi — ro'yxatda tanish uchun
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, nullable=False)
    owner_user_id: Mapped[int] = mapped_column(Integer, nullable=False)   # tenant `users.id` — egasi (OWNER roli)
    owner_username: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    client_name: Mapped[str] = mapped_column(String(100), nullable=False)
    permissions: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ACTIVE")       # ACTIVE | REVOKED
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    revoked_reason: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    revoked_by: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    last_used_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_used_ip: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    use_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
