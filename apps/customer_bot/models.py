"""Do'kon ilovasi (Mini App) — tovar kartasi va tovar sahifasida nima ko'rinishini sozlash.

Har kompaniya (tenant bazasi) uchun bitta jadval: `branch_id = 0` — butun kompaniya (filiallari uchun
umumiy sozlama), `branch_id > 0` — shu filialning alohida sozlamasi. Filial qatorida faqat o'zgargan
kalitlar bo'lishi shart emas — admin forma to'liq yozadi; o'qishda `shop_views.effective` kompaniya
sozlamasi ustiga filialnikini qo'yadi. Qator bo'lmasa — hamma narsa ko'rinadi (standart xatti-harakat).
"""
from typing import Optional

from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from apps.base.models import Base


class CustomerShopView(Base):
    __tablename__ = "customer_shop_views"
    __table_args__ = (UniqueConstraint("company_id", "branch_id", name="uq_customer_shop_view"),)

    company_id: Mapped[Optional[int]] = mapped_column(ForeignKey("companies.id"), nullable=True, index=True)
    # 0 — butun kompaniya (filiallar uchun umumiy); >0 — shu filialning alohida sozlamasi
    branch_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # {"brand": true, "old_price": true, ...} — kalitlar `shop_views.CARD_KEYS` / `PDP_KEYS` da
    card: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    pdp: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    updated_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    updated_by_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)

    def __str__(self) -> str:
        return f"shop view company {self.company_id} branch {self.branch_id}"
