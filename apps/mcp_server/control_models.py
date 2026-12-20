"""MCP ulanishlari — MARKAZIY baza jadvallari (`docs/MCP.md`).

Ulanish — markaziy SUPERADMIN o'z AI mijoziga (Claude Code, Claude Desktop / claude.ai, Cursor …) beradigan kalit.
Xom kalit (`mxmcp_live_…`) faqat yaratilganda BIR MARTA ko'rsatiladi; bazada faqat SHA-256 hash (`token_hash`) va
ro'yxatda tanib olish uchun boshi (`prefix`). Ulanish egasi — `control_users.id`; har so'rovda egasining HOZIRGI
holati qayta o'qiladi (bloklangan / ruxsati olingan — darhol rad).

`mcp_calls` — ulanish orqali har chaqiruv (vosita, kompaniya, natija, vaqt) — boshqaruv sahifasidagi «Foydalanish jurnali».
Markaziy bazada Alembic yo'q — jadvallar `ensure_control_schema` dagi `create_all` bilan yaratiladi.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from config.tenancy import ControlBase

READ, READ_WRITE = "READ", "READ_WRITE"
MODES = (READ, READ_WRITE)
MODE_TITLES = {READ: "Faqat o'qish", READ_WRITE: "O'qish va yozish"}


class McpConnection(ControlBase):
    """Bitta MCP ulanishi (kalit). `company_id` bo'sh — hamma kompaniya; aks holda faqat shu kompaniya."""
    __tablename__ = "mcp_connections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)          # control_users.id
    owner_username: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    prefix: Mapped[str] = mapped_column(String(32), nullable=False)                      # mxmcp_live_ab12cd — ro'yxat uchun
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    mode: Mapped[str] = mapped_column(String(12), nullable=False, default=READ)          # READ | READ_WRITE
    company_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)            # None — hamma kompaniya
    default_company_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    last_used_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_ip: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    last_client: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)       # initialize → clientInfo
    uses: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    revoked_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)


class McpCall(ControlBase):
    """Ulanish orqali bitta chaqiruv: qaysi vosita, qaysi kompaniyada, natija. Tana (SQL, forma) to'liq yozilmaydi —
    faqat qisqa xulosa (`summary`); kalit hech qachon."""
    __tablename__ = "mcp_calls"
    __table_args__ = (Index("ix_mcp_calls_conn_created", "connection_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    connection_id: Mapped[int] = mapped_column(Integer, nullable=False)
    owner_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    tool: Mapped[str] = mapped_column(String(60), nullable=False)
    company_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    ok: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    error: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    summary: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    ip: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now, index=True)
