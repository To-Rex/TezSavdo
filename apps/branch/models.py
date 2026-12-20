from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Numeric, String, event, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from apps.base.models import Base


class Branch(Base):
    __tablename__ = "branches"

    name: Mapped[str] = mapped_column(String, nullable=False, index=True)
    # 1C dagi filial kodi/GUID — 1C integratsiyasida filialni ajratish kaliti
    external_id: Mapped[Optional[str]] = mapped_column(
        String(100), unique=True, nullable=True, index=True
    )
    # Fiskal modul (E-POS Communicator) sozlamalari — kassa dasturi shularni
    # profil so'rovida oladi va chekni fiskallashda ishlatadi. Bo'sh bo'lsa
    # kassa hech narsa o'zgartirmaydi: integratsiya yoqilmagan demakdir.
    fiscal_base_url: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    fiscal_token: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    fiscal_port: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    fiscal_company_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    fiscal_inn: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    fiscal_address: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    company_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("companies.id"), nullable=True, index=True
    )

    # Filial bloklangan bo'lsa shu filial foydalanuvchilari (kassa,
    # MXManager va admin panel) tizimga kira olmaydi.
    is_blocked: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False)
    blocked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    blocked_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    # Joylashuv (xaritadan belgilanadi, admin panel → Filiallar → Joylashuv): mijoz ilovasi
    # eng yaqin do'konni / xaritani ko'rsatadi. Ikkalasi birga yoki ikkalasi bo'sh (mm7d3e4f5a6b).
    latitude: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 7), nullable=True)
    longitude: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 7), nullable=True)

    # Valyutada savdo (docs/MULTI_CURRENCY.md): yoqilgan bo'lsa VA kurs yuklangan bo'lsa kassa savatni boshqa valyutada
    # hisoblay oladi, to'lovni har xil valyutada qabul qiladi. Standart — o'chiq: filial xuddi avvalgidek faqat so'mda.
    currency_sale_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False)

    @property
    def has_location(self) -> bool:
        return self.latitude is not None and self.longitude is not None

    company_rel: Mapped[Optional["Company"]] = relationship(
        "Company", back_populates="branches"
    )
    users: Mapped[list["User"]] = relationship(
        "User", back_populates="branch_rel"
    )

    def __str__(self):
        return str(self.name)


@event.listens_for(Branch, "before_insert")
def _inherit_currency_sale(mapper, connection, branch) -> None:
    """Yangi filial KOMPANIYA TANLOVI bilan tug'iladi (`companies.currency_sale_enabled`, egasining talabi 2026-12-19):
    kompaniyada valyutada savdo yoqilgan bo'lsa — filial ham yoqilgan. Filial qayerdan yaratilmasin (admin panel, API,
    1C `BRANCH`) — bitta joy. Kurs tekshirilmaydi: kassa valyutani baribir faqat kurs yuklangan filialda oladi
    (`currency.service.sale_settings`). Kompaniya tanlovi o'chiq (standart) — filial avvalgidek o'chiq tug'iladi."""
    if branch.currency_sale_enabled or branch.company_id is None:
        return
    try:
        with connection.begin_nested():     # ustun hali qo'shilmagan bazada ham filial yaratish yiqilmasin
            on = connection.execute(text("SELECT currency_sale_enabled FROM companies WHERE id = :id"),
                                    {"id": branch.company_id}).scalar()
    except Exception:  # noqa: BLE001
        return
    if on:
        branch.currency_sale_enabled = True
