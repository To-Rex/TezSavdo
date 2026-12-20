from typing import Optional

from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from apps.base.models import Base


class BranchSetting(Base):
    """Filial bo'ylab umumiy kassa sozlamasi — kalit bo'yicha (masalan
    `packet_barcodes`: sotuvda taklif qilinadigan paket turlari). Kassa
    dasturidagi Sozlamalar sahifasida menejer, admin, CEO yoki asosiy kassir
    «Hammaga yuklash» bosganda shu yerga yoziladi, filialdagi har bir kassa
    (kirishda, «Katalogni yangilash»da, jonli hodisada) o'ziga tortib oladi.

    Har yuklash YANGI qator (version = oldingi + 1): hech narsa o'chirilmaydi;
    amaldagi qiymat — kalitning eng katta versiyasi. `value` — kassa
    dasturining JSON'i, server uni talqin qilmaydi.
    """

    __tablename__ = "branch_settings"

    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False, index=True)
    key: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    uploaded_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    uploaded_by_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    note: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)

    def __str__(self):
        return f"branch {self.branch_id} {self.key} v{self.version}"
