"""Telegram kuryer boti — markaziy (control) baza jadvallari.

Har kompaniya (tenant) o'z botini ulaydi (`kind=OWN`: token shifrlangan holda — `token_enc`, API kalitlari kabi
`JWT_SECRET_KEY` dan Fernet; admin paneldan ishga tushiriladi/to'xtatiladi — webhook yoki polling) **yoki** SUPERADMIN
sozlagan **umumiy** botdan foydalanadi (`kind=SHARED`: tokensiz qator, `status=RUNNING` = kompaniya yoqdi). Umumiy botning
o'zi — `tenant_id = 0` (`GLOBAL_TENANT_ID`), `kind=GLOBAL` qatori; uning yangilanishlari chat ↔ kompaniya bog'lanishi
orqali kompaniyaga yo'naltiriladi (bir chat bir nechta kompaniyada kuryer bo'lishi mumkin).
Kuryer — kompaniya xodimi (tenant `users`, odatda DELIVERER): admin panel bergan bir martalik kod bilan
botga kiradi, `telegram_courier_links` chat_id ↔ xodimni bog'laydi. Buyurtma taklif xabarlari
(`telegram_order_messages`) saqlanadi — kimdir olgach boshqalarning xabari tahrirlanadi.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import BigInteger, Boolean, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from config.tenancy import ControlBase

BOT_MODES = ("WEBHOOK", "POLLING", "SHARED")     # SHARED — kompaniya umumiy botdan foydalanadi (o'z rejimi yo'q)
BOT_STATUSES = ("STOPPED", "RUNNING", "ERROR")
BOT_KINDS = ("OWN", "SHARED", "GLOBAL")           # OWN — kompaniyaning o'z boti; SHARED — umumiy botni yoqgan; GLOBAL — umumiy botning o'zi
GLOBAL_TENANT_ID = 0                               # umumiy bot qatorining tenant_id si
# Fotohisobot (yetkazilgandan keyin kuryer rasm yuboradi): OFF — so'ralmaydi; ON — so'raladi va eslatiladi;
# REQUIRED — fotohisobot yubormaguncha kuryer yangi buyurtma ololmaydi.
PHOTO_MODES = ("OFF", "ON", "REQUIRED")


class TelegramBot(ControlBase):
    __tablename__ = "telegram_bots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, unique=True, index=True)   # 0 — umumiy bot
    token_enc: Mapped[str] = mapped_column(Text, nullable=False)                               # SHARED qatorida bo'sh bo'lishi mumkin
    kind: Mapped[str] = mapped_column(String(10), nullable=False, default="OWN")
    bot_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    bot_username: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    bot_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    # WEBHOOK — Telegram serverga o'zi yuboradi (ommaviy URL kerak); POLLING — server o'zi so'rab turadi
    mode: Mapped[str] = mapped_column(String(10), nullable=False, default="WEBHOOK")
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="STOPPED")
    webhook_secret: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    webhook_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    last_update_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    last_event_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, onupdate=datetime.now)
    # Kompaniya sozlamasi (o'z qatorida — OWN ham, SHARED ham): yetkazilgandan keyingi fotohisobot rejimi
    photo_report: Mapped[str] = mapped_column(String(10), nullable=False, default="ON", server_default="ON")


class TelegramCourierLink(ControlBase):
    """Telegram chat ↔ kompaniya xodimi (kuryer). Nom/filial — ulanish paytidagi snapshot."""
    __tablename__ = "telegram_courier_links"
    __table_args__ = (UniqueConstraint("tenant_id", "chat_id", name="uq_telegram_courier_chat"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    user_name: Mapped[str] = mapped_column(String(150), nullable=False, default="")
    user_branch_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    tg_username: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    tg_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="ACTIVE")   # ACTIVE | UNLINKED
    linked_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    unlinked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    deliveries: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Fotohisobot: chat hozir qaysi buyurtma uchun rasm yuboryapti (yetkazilganda yoki «📸» tugmasi bilan o'rnatiladi)
    photo_order_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    photo_order_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class TelegramPairingCode(ControlBase):
    """Bir martalik 6 xonali kod — admin panel beradi, kuryer botga yuboradi (10 daqiqa)."""
    __tablename__ = "telegram_pairing_codes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    user_name: Mapped[str] = mapped_column(String(150), nullable=False, default="")
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    used_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)


class TelegramOrderMessage(ControlBase):
    """Buyurtma taklif xabari qaysi chatga qanday message_id bilan ketgani — kimdir olgach tahrirlash uchun."""
    __tablename__ = "telegram_order_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    order_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    message_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="OFFER")   # OFFER | MINE
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)


class DeliveryPhoto(ControlBase):
    """Yetkazish fotohisoboti: kuryer buyurtmani topshirgach botga yuborgan rasm.

    Rasm MinIO'da (`delivery/{tenant}/{order}/{id}_large.webp`, `_thumb.webp`) — `stored`; saqlab bo'lmagan bo'lsa
    Telegram `file_id` qoladi va ko'rsatishda bot orqali olib kelinadi (keyin saqlanadi). `branch_id` — buyurtma
    filiali (snapshot): xodimlar faqat o'z filiali hisobotlarini ko'radi. (order_id, tg_unique_id) unikal —
    Telegram yangilanishni qayta yetkazsa dublikat bo'lmaydi."""
    __tablename__ = "delivery_photos"
    __table_args__ = (UniqueConstraint("order_id", "tg_unique_id", name="uq_delivery_photo_file"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    order_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    branch_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    courier_user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    courier_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    chat_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    tg_file_id: Mapped[str] = mapped_column(String(255), nullable=False)
    tg_unique_id: Mapped[str] = mapped_column(String(100), nullable=False)
    stored: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    width: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    height: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    size_bytes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    caption: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now, index=True)
