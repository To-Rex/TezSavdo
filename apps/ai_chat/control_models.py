"""Umumiy (platforma) AI provayderlari — MARKAZIY baza jadvallari.

Telegram umumiy botining naqshi (`apps/telegram_courier/control_models.py`): bitta kalit markaziy bazada turadi
(`ai_shared_providers`), kompaniya esa «AI provayderlar» oynasida bir tugma bilan uni yoqadi (`ai_shared_uses`).
Yoqilgan kompaniya suhbatida umumiy provayder ham tanlanadi; o'z provayderi bo'lsa — o'zi ustun turadi (Telegramda
«o'z botim» kabi), umumiy esa ro'yxatda «umumiy» belgisi bilan qo'shilib turadi.

Kalitni ikki yo'l bilan kiritish mumkin: SUPERADMIN o'zi (`review_state = PLATFORM`) yoki kompaniya o'z provayderini
boshqa kompaniyalarga taklif qilib (`PENDING` → SUPERADMIN tasdig'i → `APPROVED`). Ikkalasi bir xil jadvalda turadi,
shuning uchun yoqish va suhbatdagi ishlatish yo'li bitta.

Kalit `JWT_SECRET_KEY` dan Fernet bilan shifrlanadi (`apps/apikey/service.py` — kompaniya provayderlari bilan bir xil
usul, shuning uchun hamma tenant bazasida ham ochiladi). Sarf har kompaniyaning o'z `ai_usage` jadvaliga yoziladi,
provayder nomi «Umumiy · …» bo'lib ko'rinadi — to'lov esa kalit egasining akkauntidan ketadi.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from config.tenancy import ControlBase


class AiSharedProvider(ControlBase):
    """Umumiy provayder — kalit, model, narx.

    Ikki manbasi bor:

    * **platforma** — SUPERADMIN o'zi kiritadi (`review_state = PLATFORM`, `source_tenant_id` bo'sh);
    * **kompaniya taklifi** — kompaniya o'z provayderini «boshqa kompaniyalarga taklif qilish» bilan yoqadi
      (`source_tenant_id` / `source_provider_id`), kalit shu yerga ko'chiriladi va SUPERADMIN tasdiqlagach
      (`APPROVED`) hamma kompaniya uni bir tugma bilan yoqadi.

    Kalit shu jadvalda turgani uchun manba kompaniya o'z provayderini o'chirsa ham yozuv ishlayveradi — SUPERADMIN
    uni «mustaqil qilish» bilan butunlay ajratib qo'yishi mumkin.
    """
    __tablename__ = "ai_shared_providers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Manba kompaniya (taklif qilgan): bo'sh — platforma kaliti. `source_provider_id` — o'sha kompaniyadagi qator.
    source_tenant_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    source_provider_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # PLATFORM — SUPERADMIN kiritgan; PENDING — kompaniya taklif qildi, tasdiq kutmoqda; APPROVED — tasdiqlangan;
    # REJECTED — rad etilgan (yoqilmaydi; kompaniya kalit/modelni o'zgartirsa qayta PENDING bo'ladi); WITHDRAWN —
    # egasi qaytarib olgan. Lekin faqat `LIVE_STATES` (`shared.LIVE_STATES`) suhbatda ishlaydi.
    review_state: Mapped[str] = mapped_column(String(12), nullable=False, default="PLATFORM", server_default="PLATFORM")
    kind: Mapped[str] = mapped_column(String(30), nullable=False)                  # providers.KINDS kaliti
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    base_url: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    api_key_enc: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str] = mapped_column(String(160), nullable=False)
    models: Mapped[Optional[list]] = mapped_column(JSONB, nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    # SUPERADMIN tomonidan tanlangan kompaniyalarga biriktirilgan (targeted) ulashish:
    # `restricted=True` — uni faqat `shared_all` (barcha kompaniyalar) yoki `ai_shared_grants`
    # orqali aniq biriktirilgan kompaniyalar ishlatadi; oddiy «umumiy provayder» (restricted=False)
    # avvalgidek kompaniya yoqsa — hammasiga ochiq.
    restricted: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    shared_all: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    price_in: Mapped[Optional[object]] = mapped_column(Numeric(12, 4), nullable=True)
    price_out: Mapped[Optional[object]] = mapped_column(Numeric(12, 4), nullable=True)
    price_cache: Mapped[Optional[object]] = mapped_column(Numeric(12, 4), nullable=True)
    created_by: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, onupdate=datetime.now)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class AiSharedUse(ControlBase):
    """Kompaniya umumiy provayderni yoqdi (`enabled`) — bir kompaniya uchun bitta qator.

    `enabled=False` — kompaniya o'zi o'chirdi (qator saqlanadi: kim va qachon yoqqanini bilish uchun, Telegramdagi
    `kind=SHARED, status=STOPPED` kabi).
    """
    __tablename__ = "ai_shared_uses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, unique=True, index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    created_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_by_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    enabled_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    disabled_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, onupdate=datetime.now)


class AiSharedGrant(ControlBase):
    """Aniq biriktirish: bitta umumiy provayder qaysi kompaniyaga ochiqligi (SUPERADMIN tanlovi).

    `AiSharedProvider.shared_all=True` bo'lsa — barcha kompaniyalar uchun; aks holda shu jadvaldagi
    `enabled=True` qatorlar (kompaniya × provayder) ishlatadi. Eski `AiSharedUse` (kompaniya «hammasini yoqdi»)
    o'zgarishsiz qoladi.
    """
    __tablename__ = "ai_shared_grants"
    __table_args__ = (UniqueConstraint("provider_id", "tenant_id", name="uq_ai_shared_grants_provider_tenant"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    provider_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    created_by: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, onupdate=datetime.now)
