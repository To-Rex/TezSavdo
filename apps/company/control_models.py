"""Kompaniya logotipi — markaziy (control) bazada.

Logotip mijoz ilovasi, veb-kabinet va admin panelda ko'rsatiladi; hamma kompaniya
uchun bitta joy (tenant bazasiga ulanmasdan olinadi). Baytlar shu jadvalda,
`tenants.logo_updated_at` esa yengil belgi (bor/yo'q + versiya) — tenant keshi
rasmlarni tortmaydi. Rasm PNG / JPEG / WEBP / GIF, 2 MB gacha; SVG qabul
qilinmaydi (inline skript xavfi). Hech narsa o'chirilmaydi deyilmaydi — logotip
almashtiriladi yoki olib tashlanadi (eski rasm saqlanmaydi, bu hujjat emas).
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Integer, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column

from config.tenancy import ControlBase


class TenantLogo(ControlBase):
    __tablename__ = "tenant_logos"

    tenant_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    mime: Mapped[str] = mapped_column(String(50), nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Fayl mazmunining SHA-256 (ETag / kesh uchun)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    file_name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    uploaded_by: Mapped[str] = mapped_column(String(150), nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
