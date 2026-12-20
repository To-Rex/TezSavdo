"""Ovozli boshqaruv — foydalanuvchining ovoz izi (speaker verification)."""
from __future__ import annotations

from sqlalchemy import Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from apps.base.models import Base


class UserVoiceprint(Base):
    """Foydalanuvchining ovoz izi (192 o'lchamli vektor).

    `owner_key` — `u:<users.id>` yoki markaziy SUPERADMIN uchun `c:<control_users.id>` —
    bitta tenant bazasida foydalanuvchi va markaziy superadmin id si to'qnashmasin.
    """
    __tablename__ = "user_voiceprints"

    owner_key: Mapped[str] = mapped_column(String(80), nullable=False, unique=True, index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    embedding: Mapped[list] = mapped_column(JSONB, nullable=False)
    model: Mapped[str] = mapped_column(String(40), nullable=False, default="ecapa-voxceleb-v1",
                                       server_default="ecapa-voxceleb-v1")
    samples: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")

    def __str__(self) -> str:
        return f"voiceprint {self.owner_key}"
