from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class BranchSettingIn(BaseModel):
    """«Hammaga yuklash»: kassa dasturi yuboradigan qiymat (istalgan JSON)."""

    value: Any = Field(description="Sozlama qiymati — kassa dasturining JSON'i (masalan paket shtrix-kodlari ro'yxati).")
    branch_id: Optional[int] = Field(
        None,
        description="Qaysi filialga. Filialga biriktirilgan hisob uchun berilmaydi; biriktirilmagan "
        "menejer/admin ko'rsatishi shart.",
        examples=[3],
    )
    note: Optional[str] = Field(None, max_length=300, description="Ixtiyoriy izoh (tarixda ko'rinadi).")


class BranchSettingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    branch_id: int
    key: str
    version: int
    changed: bool = Field(True, description="False — kassa aytgan versiya allaqachon amaldagisi; qiymat yuborilmaydi.")
    value: Any = None
    uploaded_by_name: Optional[str] = None
    uploaded_at: Optional[datetime] = None
    note: Optional[str] = None


class BranchSettingVersionOut(BaseModel):
    version: int
    uploaded_by_name: Optional[str] = None
    uploaded_at: Optional[datetime] = None
    note: Optional[str] = None
