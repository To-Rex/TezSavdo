"""MXManager qurilmalari — admin panelda masofadan boshqarish uchun (egasining talabi 2026-12-09).

MXManager — har do'kon/omborda ishlaydigan **lokal** etiketka/tarozi dasturi (PySide6). U o'zining
JSON HTTP API'sini `127.0.0.1:8580` da ko'taradi va **CORS ochiq** (`Access-Control-Allow-Origin: *`) —
ya'ni brauzer ham, server ham unga to'g'ridan-to'g'ri murojaat qila oladi.

Bu jadval — **manzillar kitobi**: qaysi do'konda qaysi dastur nima manzilda turadi. Har qator bitta
MXManager nusxasi.

  * `url` — dasturning API manzili (masalan `http://192.168.1.50:8580` yoki tarmoq orqali
    tashqariga ochilgan manzil). Faqat http/https.
  * `api_key` — dasturda `X-Api-Key` qo'yilgan bo'lsa; SHIFRLANGAN saqlanadi (`fernet:<...>`),
    panelda ko'rsatilmaydi, API'ga faqat server tomonda qo'shiladi.
  * `branch_id` — qaysi filialga tegishli (ixtiyoriy; hamma filiallar uchun umumiy bo'lishi mumkin).
  * `enabled` — o'chirilsa panel unga murojaat qilmaydi (dastur o'chirilgan / ko'chirilgan).
  * `auto` — qurilma O'ZI qo'shildi (`POST /api/v1/mxmanager/checkin`): Omborchi hisobi bilan kirilganda
    dastur o'zini bildiradi, kompaniya token ichidan, filial esa hisobdan olinadi. Panelda bunday qator
    «Avtomatik» belgisi bilan ko'rinadi; egasi nomini/manzilini tahrirlashi mumkin.

MARKAZIY baza (`control`) — Admin panel superadmin kompaniya tanlamasdan ham qurilmalarni ko'radi.
Alembic yo'q (`ensure_control_schema` import ro'yxatida).
"""
from __future__ import annotations

import base64
import hashlib
from datetime import datetime
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import Boolean, DateTime, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from config.tenancy import ControlBase


def _fernet() -> Fernet:
    from config.security import JWT_SECRET_KEY

    key = hashlib.sha256(JWT_SECRET_KEY.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_key(raw: str) -> str:
    """`X-Api-Key` qiymatini shifrlaydi. Bo'sh matn — bo'sh satr (kalit yo'q)."""
    text = (raw or "").strip()
    if not text:
        return ""
    return "fernet:" + _fernet().encrypt(text.encode()).decode()


def decrypt_key(enc: str) -> str:
    """Shifrlangan kalitni ochadi; buzuq/eski yozuv — bo'sh satr (kalitsiz urinish)."""
    text = (enc or "").strip()
    if not text:
        return ""
    raw = text[7:] if text.startswith("fernet:") else text
    try:
        return _fernet().decrypt(raw.encode()).decode()
    except (InvalidToken, ValueError):
        return ""


class MxManagerDevice(ControlBase):
    """Bitta MXManager nusxasi (bir do'kon/ombordagi dastur)."""

    __tablename__ = "mxmanager_devices"
    __table_args__ = (
        Index("ix_mxmanager_tenant", "tenant_id", "name"),   # panel ro'yxati (kompaniya bo'yicha)
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Faol kompaniya — panelda ko'rsatiladi; SUPERADMIN hamma kompaniyani ko'radi
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    url: Mapped[str] = mapped_column(String(300), nullable=False)
    api_key_enc: Mapped[str] = mapped_column(String(500), default="", server_default="", nullable=False)
    branch_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    # Oxirgi muvaffaqiyatli aloqa (fon tekshiruvi yozadi) — «tirik/tirik emas» ko'rsatkichi
    last_ok_at: Mapped[str | None] = mapped_column(String(30), nullable=True)
    last_error: Mapped[str] = mapped_column(String(300), default="", server_default="", nullable=False)
    # Dastur O'ZI qo'shgan qator (`/api/v1/mxmanager/checkin`) — Omborchi hisobidan kompaniya/filial
    auto: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    # Oxirgi check-in: dastur nomi va versiyasi (egasiga qaysi nusxa ekani ko'rinsin)
    device_uuid: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    app_version: Mapped[str | None] = mapped_column(String(30), nullable=True)
    platform: Mapped[str | None] = mapped_column(String(30), nullable=True)
    last_seen: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    def __str__(self):
        return f"{self.name} ({self.url})"
