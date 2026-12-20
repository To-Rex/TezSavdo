from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


class BranchLocationFields(BaseModel):
    """Filial joylashuvi (xaritadan belgilanadi). Ikkalasi birga beriladi; ikkalasi `null` — joylashuv yo'q."""

    latitude: Optional[Decimal] = Field(
        None, ge=-90, le=90, description="Kenglik (WGS84), −90…90; 7 xonagacha. `longitude` bilan birga.",
        examples=[41.3111210])
    longitude: Optional[Decimal] = Field(
        None, ge=-180, le=180, description="Uzunlik (WGS84), −180…180; 7 xonagacha. `latitude` bilan birga.",
        examples=[69.2797240])

    @model_validator(mode="after")
    def _both_or_none(self):
        given = {k for k in ("latitude", "longitude") if k in self.model_fields_set}
        if given and (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude va longitude birga beriladi (ikkalasi ham, yoki ikkalasi null)")
        return self


class BranchLocationUpdate(BranchLocationFields):
    """PUT /api/v1/branches/{id}/location — joylashuvni belgilash; ikkalasi `null` — olib tashlash."""

    model_config = ConfigDict(json_schema_extra={"examples": [{"latitude": 41.311121, "longitude": 69.279724}]})


class BranchBase(BaseModel):
    name: str = Field(description="Filial nomi.", examples=["Oqtepa filiali"])
    external_id: Optional[str] = Field(
        None,
        description="Filialning 1C kodi (tashqi id). Tizim bo'ylab unikal (takror bo'lsa 400); bo'sh joylar "
        "olib tashlanib saqlanadi. Sotuv 1C'ga qaytganda branch_external_id sifatida shu qaytadi. "
        "Berilmasa null.",
        examples=["1"],
    )
    company_id: Optional[int] = Field(
        None,
        description="Kompaniya id. ADMIN uchun berilmaydi — o'z kompaniyasi avtomatik; boshqa kompaniya "
        "ko'rsatilsa 403 COMPANY_MISMATCH. SUPERADMIN mavjud kompaniyani tanlaydi (yo'q bo'lsa 400).",
        examples=[17],
    )


class BranchFiscalFields(BaseModel):
    """Filialning fiskal modul (E-POS Communicator) sozlamalari.

    Kassa kompyuterida turgan Communicator'ga murojaat qilish uchun kerak:
    manzil va port, hamda chekda bosiladigan kompaniya nomi, INN va manzil.
    Hammasi ixtiyoriy — bo'sh bo'lsa kassa fiskal modulga murojaat qilmaydi.
    """

    fiscal_base_url: Optional[str] = Field(
        None, description="Communicator manzili (masalan http://localhost:8347/uzpos yoki sinov muhiti).",
        examples=["http://localhost:8347/uzpos"])
    fiscal_token: Optional[str] = Field(
        None, description="Communicator tokeni (har so'rovdagi `token`).", examples=["DXJFX32CN1296678504F2"])
    fiscal_port: Optional[str] = Field(
        None, description="Fiskal modul porti (Communicator so'rovidagi `port`).", examples=["3448"])
    fiscal_company_name: Optional[str] = Field(
        None, description="Chekda bosiladigan kompaniya nomi.", examples=["\"Look Into Infinity\" MCHJ"])
    fiscal_inn: Optional[str] = Field(None, description="Kompaniya STIR (INN).", examples=["308807586"])
    fiscal_address: Optional[str] = Field(
        None, description="Filialning chekdagi manzili.", examples=["Uchqo'rg'on tumani, Buyrak QFY"])


class BranchCreate(BranchBase, BranchLocationFields):
    """Yangi filial yaratish (SUPERADMIN/ADMIN). Kompaniya token egasidan olinadi."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"name": "Oqtepa filiali", "external_id": "1", "company_id": 17}]
        }
    )


class BranchUpdate(BranchFiscalFields, BranchLocationFields):
    """Filialni tahrirlash — faqat yuborilgan maydonlar o'zgaradi (joylashuv: `latitude`+`longitude`)."""

    name: Optional[str] = Field(
        None, description="Yangi filial nomi; berilmasa o'zgarmaydi.", examples=["Oqtepa filiali"]
    )
    external_id: Optional[str] = Field(
        None,
        description="Filialning 1C kodi; tizim bo'ylab unikal (takror bo'lsa 400). Berilmasa o'zgarmaydi.",
        examples=["1"],
    )
    company_id: Optional[int] = Field(
        None,
        description="Kompaniya id. ADMIN o'z kompaniyasidan boshqasini ko'rsata olmaydi (403); "
        "berilmasa o'zgarmaydi.",
        examples=[17],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"name": "Oqtepa filiali", "external_id": "1", "company_id": 17}]
        }
    )


class BranchResponse(BranchBase, BranchFiscalFields, BranchLocationFields):
    id: int = Field(description="Filial id (TezSavdo ichki kodi).", examples=[5])
    created_at: datetime = Field(
        description="Yaratilgan vaqt (server, Toshkent).", examples=["2026-09-09T12:30:00"]
    )

    model_config = ConfigDict(from_attributes=True)
