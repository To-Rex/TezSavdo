"""Telegram mijoz boti — markaziy (control) baza jadvallari.

Har kompaniya FAQAT o'z botini ulaydi (`kind=OWN`, token shifrlangan — `token_enc`; webhook yoki polling). Mijozlar
uchun umumiy bot yo'q (egasining qarori, 2026-11-17) — `kind` ustuni eski yozuvlar uchun qolgan, ular ishga tushishda
`service.retire_shared` bilan yopiladi. Kuryer botidan butunlay alohida jadvallar (u yerda umumiy bot avvalgidek).

Mijoz botga kirib «📱 Raqamni ulashish» tugmasini bosadi: Telegram faqat shu akkauntning o'z (tasdiqlangan) raqamini
yuboradi — OTP kerak emas. Chat ↔ kompaniya mijozi bog'lanishi `customer_bot_links` da ((kompaniya, chat) — bitta qator).
`PENDING` — chat botni ochdi, raqam hali ulashilmagan.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import BigInteger, Boolean, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from config.tenancy import ControlBase

BOT_KINDS = ("OWN",)                                           # faqat kompaniyaning o'z boti
LINK_STATUSES = ("PENDING", "ACTIVE", "UNLINKED", "BLOCKED")   # BLOCKED — mijoz botni bloklagan (Telegram 403)
LINK_VIA = ("EXISTING", "LINKED", "CREATED")                   # ulangan paytda: allaqachon bog'langan / mijoz topildi / yangi mijoz


class CustomerBot(ControlBase):
    __tablename__ = "customer_bots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, unique=True, index=True)   # kompaniya — bitta bot
    token_enc: Mapped[str] = mapped_column(Text, nullable=False, default="")
    kind: Mapped[str] = mapped_column(String(10), nullable=False, default="OWN")
    bot_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    bot_username: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    bot_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    mode: Mapped[str] = mapped_column(String(10), nullable=False, default="WEBHOOK")          # WEBHOOK | POLLING
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="STOPPED")        # STOPPED | RUNNING | ERROR
    webhook_secret: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    webhook_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    # Do'kon (Mini App) manzili asosi — ishga tushirishda yoziladi (Telegram faqat HTTPS manzilni ochadi)
    app_base: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    last_update_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    last_event_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, onupdate=datetime.now)
    # ---- kompaniya sozlamalari ----
    # Raqami mijozlar ro'yxatida yo'q odam: yangi mijoz ochiladi (signup) va 1C da ham yaratiladi (signup_1c,
    # kompaniyada 1C sozlangan bo'lsa); o'chirilgan bo'lsa «do'konga murojaat qiling» deyiladi.
    signup: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    signup_1c: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    # Xabarlar: buyurtma holati (qabul qilindi / tayyor / yo'lda / yetkazildi / bekor) va do'kondagi xarid cheki
    notify_orders: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    notify_sales: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    welcome_text: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)


class CustomerBotLink(ControlBase):
    """Telegram chat ↔ kompaniya mijozi. `account_id`/`customer_id` — markaziy hisob va kompaniya bazasidagi mijoz
    (PENDING da bo'sh). `branch_id` — havola/QR dagi do'kon (ulanganda mijozning sukut do'koni bo'ladi)."""
    __tablename__ = "customer_bot_links"
    __table_args__ = (UniqueConstraint("tenant_id", "chat_id", name="uq_customer_bot_chat"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    tg_user_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True, index=True)
    tg_username: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    tg_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    account_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    customer_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="PENDING")
    via: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    branch_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    linked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    unlinked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
