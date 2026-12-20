from typing import Optional

from sqlalchemy import Boolean, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from apps.base.models import Base


class AiAudit(Base):
    """AI yordamchining har javobi: kim so'radi, nima so'radi, qaysi SQL'lar O'QILDI, natija.
    Faqat tekshiruv izi — yordamchi hech narsa yozmaydi, bu jadval unga emas, adminlarga."""
    __tablename__ = "ai_audit"

    user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    username: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sql_queries: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON list
    steps: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    ok: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    error: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    model: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
