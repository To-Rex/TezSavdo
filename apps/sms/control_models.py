"""SMS shlyuzi — markaziy (control) baza jadvallari.

Har kompaniya (tenant) o'z Xabarchi API kalitini ulaydi (`kind=OWN`: kalit shifrlangan — `api_key_enc`, API
kalitlari kabi `JWT_SECRET_KEY` dan Fernet) **yoki** SUPERADMIN sozlagan **umumiy** shlyuzdan foydalanadi
(`kind=SHARED`: kalitsiz qator, `status=ENABLED` = kompaniya yoqdi). Umumiy shlyuzning o'zi — `tenant_id = 0`
(`GLOBAL_TENANT_ID`), `kind=GLOBAL`; mijoz ilovasining OTP kodi (kompaniyaga bog'lanmagan) ham shu orqali ketadi.
Har yuborilgan SMS `sms_messages` da: kimga, matn, nima uchun (`kind`), natija (provayder id/holati yoki xato sababi).
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from config.tenancy import ControlBase

GATEWAY_KINDS = ("OWN", "SHARED", "GLOBAL")     # OWN — kompaniyaning o'z kaliti; SHARED — umumiyni yoqgan; GLOBAL — umumiyning o'zi
GATEWAY_STATUSES = ("DISABLED", "ENABLED")
GLOBAL_TENANT_ID = 0
PROVIDER = "xabarchi"
# Nima uchun yuborilgan — admin paneldagi filtr va hisob uchun
MESSAGE_KINDS = ("OTP", "ORDER_ACCEPTED", "ORDER_READY", "ORDER_COURIER", "ORDER_DELIVERED", "ORDER_CANCELLED", "TEST", "MANUAL")
# Lokal holat: SENT — provayder qabul qildi (uning o'z holati `provider_status` da), FAILED — xato (sabab `fail_reason`)
MESSAGE_STATUSES = ("SENT", "FAILED")
PRIORITIES = ("urgent", "transactional", "bulk")


class SmsGateway(ControlBase):
    __tablename__ = "sms_gateways"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, unique=True, index=True)   # 0 — umumiy shlyuz
    kind: Mapped[str] = mapped_column(String(10), nullable=False, default="OWN")
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="DISABLED")
    provider: Mapped[str] = mapped_column(String(20), nullable=False, default=PROVIDER)
    api_key_enc: Mapped[str] = mapped_column(Text, nullable=False, default="")          # SHARED qatorida bo'sh
    key_hint: Mapped[str] = mapped_column(String(40), nullable=False, default="")       # ko'rsatish uchun: xab_live_7Kd2…9xRf
    base_url: Mapped[str] = mapped_column(String(300), nullable=False, default="")      # bo'sh — standart Xabarchi manzili
    device_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)         # Xabarchi `deviceId` (ixtiyoriy)
    sender_name: Mapped[str] = mapped_column(String(60), nullable=False, default="")    # xabar boshidagi nom; bo'sh — kompaniya nomi
    # Mijozga buyurtma holati SMS'lari (har biri alohida yoqiladi; pul sarflanadi — standart faqat «tayyor»)
    notify_accepted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notify_ready: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notify_courier: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notify_delivered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notify_cancelled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sent_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    last_error_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    enabled_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, onupdate=datetime.now)


class SmsMessage(ControlBase):
    """Yuborilgan (yoki yuborilmagan) SMS — audit va admin paneldagi ro'yxat."""
    __tablename__ = "sms_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)              # kim nomidan (0 — tizim/OTP)
    gateway_tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0)       # qaysi kalit bilan ketdi (0 — umumiy)
    phone: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    text: Mapped[str] = mapped_column(String(1000), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="MANUAL", index=True)
    priority: Mapped[str] = mapped_column(String(15), nullable=False, default="transactional")
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="SENT", index=True)
    segments: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    provider_message_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    provider_status: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)      # queued · sending · sent · delivered · failed
    fail_reason: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)        # xato kodi + xabari
    ref_kind: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)            # ORDER | OTP …
    ref_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)                 # masalan buyurtma id
    created_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now, index=True)
