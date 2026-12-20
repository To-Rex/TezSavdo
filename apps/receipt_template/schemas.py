from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class ReceiptTemplateIn(BaseModel):
    """«Hammaga yuklash»: kassa dasturi yuboradigan paket — shablon JSON'i
    va logotip (bo'lsa) o'z joylashuvi va kengligi bilan."""

    template: dict[str, Any] = Field(
        description="Kassa dasturining ReceiptTemplate JSON'i (Chek shabloni sahifasidagi eksport bilan bir xil).")
    logo: str = Field("", description="Chek logotipi, rasm faylining base64'i. Bo'sh — logotip yo'q.")
    logo_align: str = Field("center", description="Logotip joylashuvi: left, center yoki right.", examples=["center"])
    logo_scale: float = Field(0.66, ge=0.2, le=1.0, description="Logotip kengligi, qog'oz kengligiga nisbatan (0.2–1.0).")
    branch_id: Optional[int] = Field(
        None,
        description="Qaysi filialga. Kassir/asosiy kassir uchun berilmaydi (o'z filiali); filialga "
        "biriktirilmagan menejer/admin ko'rsatishi shart.",
        examples=[3],
    )
    note: Optional[str] = Field(None, max_length=300, description="Ixtiyoriy izoh (tarixda ko'rinadi).")


class ReceiptTemplateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    branch_id: int
    version: int
    changed: bool = Field(True, description="False — kassa aytgan versiya allaqachon amaldagisi; shablon va logotip yuborilmaydi.")
    template: Optional[dict[str, Any]] = None
    logo: Optional[str] = None
    logo_align: Optional[str] = None
    logo_scale: Optional[float] = None
    has_logo: bool = False
    uploaded_by_name: Optional[str] = None
    uploaded_at: Optional[datetime] = None
    note: Optional[str] = None


class ReceiptTemplateVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    version: int
    has_logo: bool
    uploaded_by_name: Optional[str] = None
    uploaded_at: Optional[datetime] = None
    note: Optional[str] = None
