from typing import Optional

from sqlalchemy import Boolean, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from apps.base.models import Base


class BranchReceiptTemplate(Base):
    """Filialning chek shabloni — kassa dasturidagi «Chek shabloni» sahifasida
    menejer yoki asosiy kassir «Hammaga yuklash» bosganda shu yerga yoziladi,
    filialdagi har bir kassa esa (kirishda, «Katalogni yangilash»da, jonli
    hodisa kelganda) o'ziga tortib oladi.

    Har yuklash YANGI qator (version = oldingi + 1): hech narsa o'chirilmaydi,
    tarix saqlanadi; amaldagi shablon — filialning eng katta versiyasi.
    `template` — kassa dasturining ReceiptTemplate JSON'i (o'zgarishsiz
    saqlanadi, server uni talqin qilmaydi); `logo` — chek logotipi base64
    (bo'sh bo'lsa logotip yo'q), joylashuvi va kengligi u bilan birga.
    """

    __tablename__ = "receipt_templates"

    branch_id: Mapped[int] = mapped_column(
        ForeignKey("branches.id"), nullable=False, index=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    template: Mapped[str] = mapped_column(Text, nullable=False)
    logo: Mapped[str] = mapped_column(Text, nullable=False, default="")
    logo_align: Mapped[str] = mapped_column(String(10), nullable=False, default="center")
    logo_scale: Mapped[float] = mapped_column(Float, nullable=False, default=0.66)
    has_logo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    uploaded_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    uploaded_by_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    note: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)

    def __str__(self):
        return f"branch {self.branch_id} receipt template v{self.version}"
