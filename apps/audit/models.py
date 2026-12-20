"""Tozalash (reset) auditi — o'chirilgan yozuvlarning ID'lari saqlanadi.

`sync_logs` faqat sonlarni yozadi («sotuv=561»), qaysi sotuvlar o'chganini
aytmaydi. Bu jadval har resetda o'chirilayotgan sotuvlarning `external_id`
larini (id, sotuv vaqti, summa, filial bilan) JSONB da saqlaydi va hech qanday
resetda o'chirilmaydi — keyin «bu sotuv qayerda yo'qoldi?» degan savolga javob
beradi.

Yozuv faqat tozalash paytida yaratiladi (normal so'rovlarga ta'sir yo'q).
"""
from typing import Optional

from sqlalchemy import Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from apps.base.models import Base


class ResetAudit(Base):
    __tablename__ = "reset_audits"

    # id / created_at / updated_at / deleted_at — Base dan meros

    kind: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    # "COMPANY_RESET" | "BRANCH_RESET"
    scope: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    branch_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    branch_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    actor: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    # preview hisob-kitoblari (jadval → qator soni va h.k.)
    counts: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    # o'chirilgan sotuvlar: [{id, external_id, sold_at, total, branch_id}]
    sales: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
