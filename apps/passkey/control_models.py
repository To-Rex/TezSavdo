"""Passkey — MARKAZIY baza jadvallari (`docs/PASSKEY.md`).

Nega markazda: login sahifasida passkey login so'ramaydi (usernameless) — brauzer qaytargan `credential_id`
bo'yicha BITTA qidiruv hisobni topishi kerak. Hisob esa markaziy superadmin (`control_users`) yoki istalgan
kompaniya bazasidagi xodim (`users`) — kompaniya bazalarini aylanib qidirib bo'lmaydi.

Hisobga havola: `owner_kind` = `CONTROL` (`user_id` = `control_users.id`, `tenant_id` bo'sh) yoki `TENANT`
(`tenant_id` + `user_id` = o'sha kompaniya bazasidagi `users.id`). Kirishda hisob HAR SAFAR qayta o'qiladi
(o'chirilgan / bloklangan / kompaniyasi nofaol hisobga passkey kirgizmaydi) va `account_created_at` solishtiriladi
— raqam boshqa odamga o'tib qolgan bo'lsa (baza qayta yaratilgan) eski passkey ishlamaydi.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, Index, Integer, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column

from config.tenancy import ControlBase

#: hisob turi
CONTROL, TENANT = "CONTROL", "TENANT"
#: challenge maqsadi
REGISTER, LOGIN = "register", "login"


class PasskeyCredential(ControlBase):
    """Bitta passkey (bitta qurilma / parol menejeridagi bitta yozuv)."""
    __tablename__ = "passkey_credentials"
    __table_args__ = (Index("ix_passkey_credentials_owner", "owner_kind", "tenant_id", "user_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    #: brauzer beradigan raqam (base64url) — login shu bo'yicha hisobni topadi
    credential_id: Mapped[str] = mapped_column(String(1400), nullable=False, unique=True)
    #: COSE ochiq kalit (yopiq kalit qurilmadan chiqmaydi)
    public_key: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    #: autentifikator hisoblagichi — kamayib ketsa (nusxa ko'chirilgan qurilma belgisi) kirish rad etiladi
    sign_count: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    transports: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    aaguid: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    device_type: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)   # single_device / multi_device
    backed_up: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    #: passkey qaysi domen uchun yaratilgan — boshqa domenda ishlamaydi (WebAuthn qoidasi)
    rp_id: Mapped[str] = mapped_column(String(255), nullable=False)

    owner_kind: Mapped[str] = mapped_column(String(10), nullable=False)
    tenant_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    #: WebAuthn user handle (base64url) — kirishda javobdagi bilan solishtiriladi
    user_handle: Mapped[str] = mapped_column(String(128), nullable=False)
    #: hisob yaratilgan vaqt (ro'yxatdan o'tkazish paytida) — raqam boshqa hisobga o'tganini sezish uchun
    account_created_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    #: hisob logini (faqat ko'rsatish / tekshiruv uchun; kirish qarori unga bog'liq emas)
    username: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    name: Mapped[str] = mapped_column(String(80), nullable=False)              # egasi qo'ygan nom
    device: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)  # «iCloud Keychain», «Windows Hello» …
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    last_used_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class PasskeyChallenge(ControlBase):
    """Bir martalik challenge: server beradi, autentifikator imzolaydi, tekshiruvda OLIB TASHLANADI (qayta
    ishlatib bo'lmaydi). `CHALLENGE_TTL` (5 daqiqa) dan keyin yaroqsiz; eskilari har yangi challenge'da tozalanadi.
    Server xotirasida emas, bazada — bir nechta worker jarayoni (`WEB_CONCURRENCY`) bir xil ko'radi."""
    __tablename__ = "passkey_challenges"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    challenge: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)   # base64url
    purpose: Mapped[str] = mapped_column(String(10), nullable=False)                  # register / login
    rp_id: Mapped[str] = mapped_column(String(255), nullable=False)
    origin: Mapped[str] = mapped_column(String(300), nullable=False)
    #: faqat `register` uchun — challenge kimga berilgan (tekshiruvda o'sha hisob bo'lishi shart)
    owner_kind: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    tenant_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
