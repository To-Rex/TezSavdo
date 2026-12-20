from typing import Optional

from sqlalchemy import Boolean, Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from apps.base.models import Base


class DesktopAppVersion(Base):
    """Windows desktop ilova relizlari. ZIP fayl MinIO'da (object_key),
    bu jadvalda faqat versiya metama'lumoti. Yozuvlar o'chirilmaydi —
    eng oxirgi (o'chirilmagan) qo'shilgani amaldagi versiya hisoblanadi.

    Versiya raqami faqat AKTIV relizlar orasida unikal: reliz ro'yxatdan
    olib qo'yilgach o'sha raqamni qayta yuklash mumkin, eski yozuv esa
    tarixda qolaveradi.
    """

    __tablename__ = "desktop_app_versions"
    __table_args__ = (
        Index(
            "uq_desktop_app_versions_version_active",
            "version",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    version: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    object_key: Mapped[str] = mapped_column(String(500), nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    mandatory: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    def __str__(self):
        return f"{self.version} ({self.object_key})"
