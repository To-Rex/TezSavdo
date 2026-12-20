from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from apps.marking.models import MarkingCodeStatus


class MarkingCodeReceive(BaseModel):
    """Kirim qilingan markirovka (DataMatrix, ASL Belgisi) kodlarini qabul qilish — hammasi IN_STOCK
    bo'ladi; avval mavjud kod qayta IN_STOCK qilinadi (received_at yangilanadi)."""

    codes: list[str] = Field(
        description="DataMatrix kodlari ro'yxati (har biri unikal, 500 belgigacha). Bo'sh bo'lsa 400; "
        "takrorlar tartib saqlangan holda birlashtiriladi.",
        examples=[["0104780012345678215Qw3Rt9L93dGVz"]],
    )
    gtin: Optional[str] = Field(
        None,
        description="Kodlar tegishli tovarning GTIN'i (tovar kartochkasidagi gtin bilan bir xil); "
        "berilmasa mavjud kodning GTIN'i saqlanadi, yangisida null.",
        examples=["04780012345678"],
    )
    product_id: Optional[int] = Field(
        None,
        description="Tovar id (GET /api/v1/products/); berilsa mavjudligi va o'z kompaniyangizga "
        "tegishliligi tekshiriladi (404).",
        examples=[1],
    )
    warehouse_id: Optional[int] = Field(
        None,
        description="Kodlar kirim qilingan ombor id (GET /api/v1/warehouses/); topilmasa 404.",
        examples=[4],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "codes": [
                        "0104780012345678215Qw3Rt9L93dGVz",
                        "0104780012345678217Ab2Cd8K93pQrS",
                    ],
                    "gtin": "04780012345678",
                    "product_id": 1,
                    "warehouse_id": 4,
                }
            ]
        }
    )


class MarkingCodeUpdate(BaseModel):
    """Markirovka kodini tahrirlash — faqat yuborilgan maydonlar o'zgaradi."""

    status: Optional[MarkingCodeStatus] = Field(
        None,
        description="Kod holati: IN_STOCK — omborda, SOLD — sotilgan, RETURNED — qaytarilgan, "
        "WRITTEN_OFF — hisobdan chiqarilgan. Berilmasa o'zgarmaydi.",
        examples=["WRITTEN_OFF"],
    )
    product_id: Optional[int] = Field(
        None, description="Tovar id; berilmasa o'zgarmaydi.", examples=[1]
    )
    warehouse_id: Optional[int] = Field(
        None, description="Ombor id; berilmasa o'zgarmaydi.", examples=[4]
    )
    gtin: Optional[str] = Field(
        None, description="Tovar GTIN'i; berilmasa o'zgarmaydi.", examples=["04780012345678"]
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "status": "WRITTEN_OFF",
                    "product_id": 1,
                    "warehouse_id": 4,
                    "gtin": "04780012345678",
                }
            ]
        }
    )


class MarkingCodeResponse(BaseModel):
    id: int = Field(description="Markirovka kodi yozuvi id.", examples=[1])
    code: str = Field(
        description="DataMatrix kodi (to'liq matn, unikal).",
        examples=["0104780012345678215Qw3Rt9L93dGVz"],
    )
    gtin: Optional[str] = Field(None, description="Tovar GTIN'i; yo'q bo'lsa null.", examples=["04780012345678"])
    product_id: Optional[int] = Field(
        None, description="Tovar id; kod tovarga biriktirilmagan bo'lsa null.", examples=[1]
    )
    warehouse_id: Optional[int] = Field(
        None, description="Ombor id; berilmagan bo'lsa null.", examples=[4]
    )
    sale_id: Optional[int] = Field(
        None,
        description="Kod sotilgan sotuv id — kassa sotuvida server to'ldiradi (SOLD); sotilmagan bo'lsa null.",
        examples=[8100],
    )
    product_external_id: Optional[str] = Field(
        None, description="Tovarning 1C kodi; yo'q bo'lsa null.", examples=["76315"]
    )
    warehouse_external_id: Optional[str] = Field(
        None, description="Omborning 1C kodi; yo'q bo'lsa null.", examples=["003"]
    )
    sale_external_id: Optional[str] = Field(
        None, description="Sotuvning POS raqami (external_id); sotilmagan bo'lsa null.",
        examples=["S-1788933224242-4"],
    )
    status: MarkingCodeStatus = Field(
        description="Kod holati: IN_STOCK — omborda, SOLD — sotilgan, RETURNED — qaytarilgan, "
        "WRITTEN_OFF — hisobdan chiqarilgan. Bekor qilingan sotuvda yana IN_STOCK bo'ladi.",
        examples=["IN_STOCK"],
    )
    received_at: Optional[datetime] = Field(
        None, description="Kirim qilingan vaqt (receive'da server yozadi); null — kirimsiz.",
        examples=["2026-09-09T12:30:00"],
    )
    sold_at: Optional[datetime] = Field(
        None, description="Sotilgan vaqt (kassa sotuvida server yozadi); null — sotilmagan.",
        examples=["2026-09-09T12:30:00"],
    )
    asl_synced: bool = Field(
        description="ASL Belgisi tizimiga yuborilganmi. Integratsiya hali ulanmagan — hozircha doim false.",
        examples=[False],
    )
    created_at: datetime = Field(
        description="Yozuv yaratilgan vaqt (server).", examples=["2026-09-09T12:30:00"]
    )

    model_config = ConfigDict(from_attributes=True)
