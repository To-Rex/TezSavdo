"""API kalitlar — foydalanuvchi yaratmasdan tizimga kirish (masalan 1C uchun).

Kalit markaziy bazada turadi, ma'lum bir kompaniyaga bog'lanadi. Xom kalit
faqat yaratilganda bir marta ko'rsatiladi; bazada faqat SHA-256 hash.
Kirish: POST /api/v1/authentication/api-key-login → JWT (ichida tid,
api_key_id) — keyingi so'rovlar oddiy token kabi ishlaydi, `users` jadvaliga
tegilmaydi.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from config.tenancy import ControlBase

PREFIX = "mx1c_"


class ApiKey(ControlBase):
    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    # Xom kalit — shifrlangan holda (server siri bilan): ro'yxatdan nusxalash uchun
    key_enc: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Xom kalitning ko'rinadigan boshi (masalan mx1c_a1b2c3d4) — ro'yxatda tanib olish uchun
    prefix: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ACTIVE")
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_used_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_by: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)


def hash_key(raw: str) -> str:
    return hashlib.sha256(raw.strip().encode()).hexdigest()


def generate_key() -> str:
    return PREFIX + secrets.token_hex(20)
