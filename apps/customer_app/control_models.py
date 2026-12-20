"""Alohida mijoz ilovasi — markaziy (control) baza jadvallari.

Umumiy mijoz ilovasida mijoz bir nechta kompaniyani ko'radi. «Alohida ilova» — o'sha ilovaning bitta kompaniyaga
qotirilgan nusxasi: o'z nomi, ikonkasi va rangi bilan do'konlarga (Play Market / App Store) alohida joylanadi.
Ilova ichiga bitta narsa yoziladi — `code` (ochiq, lekin taxmin qilib bo'lmaydigan kalit); qolgan hammasini serverdan
oladi (`GET /api/v1/mobile/app/{code}`): kompaniya, nom, logotip, rang.

`customer_apps` — kompaniyaning ilova sozlamasi (kompaniyaga bitta qator). `enabled` o'chiq bo'lsa ilova kodi
ishlamaydi: bu kalit orqali kompaniyaga hech kim qo'shila olmaydi (standart — o'chiq; kompaniya o'zi yoqadi).
`customer_app_users` — ilova orqali kirgan hisoblar ((kompaniya, hisob) — bitta qator): qanday qo'shilgani va oxirgi
faolligi. Mijozning o'zi va bog'lanishi avvalgi joyida (`customers`, `customer_company_links`) — bu faqat jurnal.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from config.tenancy import ControlBase

JOIN_VIA = ("EXISTING", "LINKED", "CREATED")     # allaqachon bog'langan / telefon bo'yicha topildi / yangi mijoz ochildi


class CustomerApp(ControlBase):
    __tablename__ = "customer_apps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, unique=True, index=True)   # kompaniya — bitta ilova
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, index=True)     # ilova ichiga yoziladigan kalit
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    # Ko'rinish: ilova nomi (bo'sh — kompaniya nomi) va asosiy rang (#RRGGBB; bo'sh — ilovaning o'z rangi)
    title: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    color: Mapped[Optional[str]] = mapped_column(String(7), nullable=True)
    # Raqami mijozlar ro'yxatida yo'q odam: yangi mijoz ochiladi (signup) va 1C da ham yaratiladi (signup_1c,
    # kompaniyada 1C sozlangan bo'lsa); o'chirilgan bo'lsa «do'konga murojaat qiling» deyiladi — Telegram botidagi kabi.
    signup: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    signup_1c: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    # Do'konlardagi sahifa (ixtiyoriy): ilova «yangilash» havolasi, admin panel va xabarlar uchun
    android_url: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    ios_url: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    created_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, onupdate=datetime.now)


class CustomerAppUser(ControlBase):
    """Ilova orqali kompaniyaga kirgan markaziy hisob. `via` — birinchi kirishda nima bo'lgani."""
    __tablename__ = "customer_app_users"
    __table_args__ = (UniqueConstraint("tenant_id", "account_id", name="uq_customer_app_user"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    account_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    customer_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    via: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    platform: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)          # android | ios | …
    app_version: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    joined_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
