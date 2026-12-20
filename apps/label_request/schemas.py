from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LabelRequestItemIn(BaseModel):
    """Ro'yxatning bitta qatori — tovar surati. Tovarni MXManager o'z katalogidan
    product_id / product_external_id / barcode bo'yicha topadi; topilmasa nomi bilan chop etadi."""

    product_id: Optional[int] = Field(None, description="Tovar id (TezSavdo).", examples=[1])
    product_external_id: Optional[str] = Field(None, max_length=64, description="Tovarning 1C kodi.", examples=["76315"])
    barcode: Optional[str] = Field(None, max_length=64, description="Skanerlangan shtrix-kod.", examples=["4780012345678"])
    name: str = Field(min_length=1, max_length=255, description="Tovar nomi (yuborilgan paytdagi).", examples=["Kolbasa Doktorskaya"])
    quantity: Decimal = Field(gt=0, description="Soni (dona) yoki kg — MXManager nusxa sonini shundan oladi.", examples=[3])
    weight_grams: Optional[int] = Field(None, ge=0, description="Tarozili qator uchun gramm; dona uchun berilmaydi.", examples=[0])
    unit: Optional[str] = Field(None, max_length=32, description="O'lchov birligi.", examples=["dona"])

    @field_validator("product_external_id", "barcode", "name", "unit", mode="before")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v

    model_config = ConfigDict(
        json_schema_extra={"examples": [{"product_id": 1, "product_external_id": "76315", "barcode": "4780012345678",
                                         "name": "Kolbasa Doktorskaya", "quantity": 3, "unit": "dona"}]}
    )


class LabelRequestCreate(BaseModel):
    """Kassadan «Yuborish»: ro'yxat MXManager'ga etiketka chop etish uchun. Qoldiqqa, sotuvga,
    harakatlarga ta'sir qilmaydi — faqat ro'yxat saqlanadi. `document_id` takrorlansa mavjud
    yozuv qaytadi (ikki marta yaratilmaydi)."""

    document_id: str = Field(min_length=3, max_length=64, description="Kassa bergan hujjat raqami (LBL-<qurilma>-<vaqt>).", examples=["LBL-A1B2C3D4-20260914120000"])
    note: Optional[str] = Field(None, max_length=500, description="Izoh (ixtiyoriy).", examples=["Ertalabki partiya"])
    warehouse_id: Optional[int] = Field(None, description="Kassada tanlangan ombor (ma'lumot uchun).", examples=[4])
    device_id: Optional[str] = Field(None, max_length=128, description="Kassa qurilmasi id.", examples=["dev-01"])
    items: list[LabelRequestItemIn] = Field(min_length=1, description="Kamida 1 qator.")

    model_config = ConfigDict(
        json_schema_extra={"examples": [{
            "document_id": "LBL-A1B2C3D4-20260914120000", "note": "Ertalabki partiya", "warehouse_id": 4,
            "items": [{"product_id": 1, "product_external_id": "76315", "barcode": "4780012345678",
                       "name": "Kolbasa Doktorskaya", "quantity": 3, "unit": "dona"}],
        }]}
    )


class LabelRequestItemOut(BaseModel):
    product_id: Optional[int] = None
    product_external_id: Optional[str] = None
    barcode: Optional[str] = None
    name: str
    quantity: Decimal
    weight_grams: Optional[int] = None
    unit: Optional[str] = None


class LabelRequestResponse(BaseModel):
    id: int = Field(description="So'rov id (MXManager delta uchun `after_id`).", examples=[12])
    document_id: str = Field(examples=["LBL-A1B2C3D4-20260914120000"])
    branch_id: Optional[int] = Field(None, description="Yuboruvchining filiali.", examples=[14])
    warehouse_id: Optional[int] = Field(None, examples=[4])
    user_id: Optional[int] = Field(None, examples=[7])
    username: Optional[str] = Field(None, examples=["omborchi"])
    device_id: Optional[str] = Field(None, examples=["dev-01"])
    note: Optional[str] = Field(None, examples=["Ertalabki partiya"])
    status: str = Field(description="NEW — chop etilmagan; PRINTED — MXManager chop etdi.", examples=["NEW"])
    item_count: int = Field(examples=[1])
    items: list[LabelRequestItemOut]
    created_at: datetime
    updated_at: Optional[datetime] = None
    printed_at: Optional[datetime] = None
    printed_by: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class LabelRequestListResponse(BaseModel):
    requests: list[LabelRequestResponse]
    server_time: str = Field(description="Server vaqti — keyingi so'rovda `since` sifatida yuboriladi (delta).", examples=["2026-09-14T12:00:00"])
    last_id: Optional[int] = Field(None, description="Sahifadagi eng katta id (`after_id` uchun).", examples=[12])
    has_more: bool = Field(description="Yana sahifa bormi.", examples=[False])
    new_count: int = Field(description="Filtrdagi filial bo'yicha chop etilmagan (NEW) so'rovlar soni.", examples=[2])
