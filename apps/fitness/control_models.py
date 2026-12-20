"""Yuz terminali — MARKAZIY baza jadvallari (`docs/FITNESS_FACE_TERMINAL.md`, B7, B7a).

Ko'prik hali kompaniyaga bog'lanmagan bo'lishi mumkin (`PENDING`), shuning uchun uning yozuvi
kompaniya bazasida turolmaydi: kalit bo'yicha kompaniya topilmaguncha qaysi bazaga ulanish
noma'lum. Aynan shu sabab `api_keys` va `kitchen_bot_delegations` ham markazda turadi.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from config.tenancy import ControlBase

#: Ko'prik holati (B7)
PENDING, ACTIVE, REVOKED = "PENDING", "ACTIVE", "REVOKED"

#: Xom kalit prefiksi — `Authorization: Bearer mxfb_live_…` (faqat ko'prik yo'llarida ishlaydi, Q7)
PREFIX = "mxfb_"
LIVE_PREFIX = "mxfb_live_"

#: `PENDING` yozuv shuncha soatdan keyin o'zi o'chadi (B59; egasi tasdig'i — 72 soat)
PENDING_TTL_HOURS = 72


class FitnessBridge(ControlBase):
    """Bitta ko'prik dasturi (zaldagi kompyuter) — kalitlari va holati.

    Ikki sir bor, ikkalasi ham faqat **xeshi** bilan saqlanadi:

    * `enroll_secret_hash` — birinchi ulanish siri; ko'prik o'zi yaratadi, bog'langach bekor bo'ladi;
    * `work_key_hash` — ish kaliti `mxfb_live_…`; bog'langanda **bir marta** beriladi (B58).
    """
    __tablename__ = "fitness_bridges"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    #: ko'prikning o'z raqami — o'rnatilgandan beri bitta (B59); takroriy ro'yxatga yozish shu bo'yicha
    uid: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)       # administrator qo'yadi
    status: Mapped[str] = mapped_column(String(10), nullable=False, default=PENDING, server_default=PENDING)

    #: bog'languncha bo'sh; bog'langach kompaniya va filial (Q12 — faqat SUPERADMIN bog'laydi)
    tenant_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    branch_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    company_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)   # ko'rsatish uchun

    enroll_secret_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    work_key_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, unique=True, index=True)
    work_key_prefix: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)   # ro'yxatda tanish uchun

    #: muhit (K42 — ko'prik joylashuvni yubormaydi, server o'zi yozadi)
    hostname: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    os_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    app_version: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    #: ko'prik ko'rgan terminallar — `[{serial, host, model, firmware}]`
    seen_terminals: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    #: joylashuv — **qo'shimcha signal, himoya emas** (B61). Server ulanish manzilidan yozadi.
    first_ip: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    last_ip: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    last_place: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    place_changed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    #: boshqa kompaniyaga o'tkazish (`apps/fitness/bridge_move.py`): qayerga, qachon so'ralgan, kim — eski kompaniya
    #: odamlari qurilmadan o'chirilgach o'zi tugaydi (bo'sh — o'tkazish yo'q)
    move_tenant_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    move_branch_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    move_requested_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    move_by: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)

    #: holat (K34)
    undeclared_events: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    crash_streak: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    last_error: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_connect_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    #: kim bog'ladi (audit — B64)
    linked_by: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    linked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    revoked_reason: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)

    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)   # PENDING TTL (B59)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, onupdate=datetime.now)


class FitnessTerminalSerial(ControlBase):
    """Kutilayotgan terminal seriya raqami (B7a) — bog'lashning **asosiy belgisi** (Q12).

    Seriya raqami butun tizimda noyob: bitta jismoniy terminal bitta kompaniyaniki bo'ladi.
    SUPERADMIN saytga kiritadi; ko'prik tarmoqda shu raqamni ko'rsagina bog'lash mumkin —
    soxta ko'prik (seriya raqamini ko'rmagan) bog'lanmaydi.
    """
    __tablename__ = "fitness_terminal_serials"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    serial: Mapped[str] = mapped_column(String(80), nullable=False, unique=True, index=True)
    tenant_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    branch_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    model: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    bridge_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)   # qaysi ko'prik ko'rgan
    matched_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_by: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, onupdate=datetime.now)


class FitnessCommand(ControlBase):
    """Saytdan yuborilgan bir martalik buyruq (B62) — ko'prik `ack` qaytarguncha turadi.

    Holat ishlari (UPSERT/CLOSE/DELETE) bu yerda emas: ular `fitness_terminal_people` dan hosil
    qilinadi (Q3). Bu jadval faqat `CAPTURE`, `DISCOVER`, `RESYNC`, `RESTART`, … uchun.
    """
    __tablename__ = "fitness_commands"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[str] = mapped_column(String(40), nullable=False, unique=True, index=True)
    bridge_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)      # CONFIGURE_TERMINAL | TEST_TERMINAL | …
    payload: Mapped[Optional[str]] = mapped_column(Text, nullable=True)   # JSON (parol — faqat bir marta)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="PENDING", server_default="PENDING")
    result: Mapped[Optional[str]] = mapped_column(Text, nullable=True)    # JSON javob
    error: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    created_by: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now, index=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)   # aloqada bo'lmasa darhol xato
    done_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
