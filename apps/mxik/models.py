"""Tasnif (MXIK/IKPU) klassifikatori — MARKAZIY (MXMarket) bazada, hamma kompaniya
uchun umumiy. Kompaniya tovarlariga (tenant bazalaridagi `products`) tegmaydi:
alohida ma'lumotnoma, Excel shabloni (`docs/shablon.xlsx`) tuzilmasida yuklanadi,
qayta yuklansa kod bo'yicha yangilanadi."""
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from config.tenancy import ControlBase


class MxikCode(ControlBase):
    __tablename__ = "mxik_codes"
    __table_args__ = (
        Index("ix_mxik_codes_barcode", "barcode"),
        Index("ix_mxik_codes_name", "name"),
    )

    # Shablon ustunlari (A…O), nomlari shablondagidek:
    code: Mapped[str] = mapped_column(String(17), primary_key=True)          # G — МХИК КОДИ
    name: Mapped[str] = mapped_column(Text, nullable=False, default="")        # H — МХИК НОМИ
    group_name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)     # A — ГУРУҲ НОМИ
    class_name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)     # B — СИНФ НОМИ
    position_name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # C — ПОЗИЦИЯ НОМИ
    subposition_name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # D — СУБПОЗИЦИЯ НОМИ
    brand_name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)     # E — БРЕНД НОМИ
    attribute_name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # F — AТРИБУТ НОМИ
    barcode: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)  # I — ШТРИХ КОДИ
    strict_unit_group: Mapped[Optional[str]] = mapped_column(Text, nullable=True)     # J — БИРИКТИРИЛГАН: ўлчов гуруҳи
    strict_unit: Mapped[Optional[str]] = mapped_column(Text, nullable=True)           # K — БИРИКТИРИЛГАН: ўлчов бирлиги
    strict_packages: Mapped[Optional[str]] = mapped_column(Text, nullable=True)       # L — БИРИКТИРИЛГАН: қадоқлар
    recommended_unit_group: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # M — ТАВСИЯ: ўлчов гуруҳи
    recommended_unit: Mapped[Optional[str]] = mapped_column(Text, nullable=True)        # N — ТАВСИЯ: ўлчов бирлиги
    benefit_id: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)        # O — ИМТИЁЗ ИД
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)

    def __str__(self):
        return f"{self.code} {self.name}"


class MxikChoice(ControlBase):
    """O'rganilgan (tovar nomi → MXIK) juftliklari — takliflar shu tajribadan foydalanadi.

    Manbalari: admin tanlagichida tanlangan kod, 1C'dan kelgan tayyor `mxik_code`, mavjud
    tovarlardan «o'rganish». Kalit — nomning yagona ko'rinishi (`suggest.canon`: kichik lotin,
    apostrofsiz) + kod; `hits` — necha marta tasdiqlangani. Hamma kompaniya uchun umumiy
    (faqat nom va kod, boshqa ma'lumot yo'q)."""
    __tablename__ = "mxik_choices"
    __table_args__ = (Index("ix_mxik_choices_code", "code"),)

    canon_name: Mapped[str] = mapped_column(String(200), primary_key=True)
    code: Mapped[str] = mapped_column(String(17), primary_key=True)
    name: Mapped[str] = mapped_column(String(500), nullable=False)
    hits: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)
