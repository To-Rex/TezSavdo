from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class VersionInfoResponse(BaseModel):
    """Desktop ilova auto-update tekshiruvi uchun javob."""

    version: str
    url: str
    notes: Optional[str] = None
    mandatory: bool = False


class VersionRegister(BaseModel):
    """ZIP allaqachon MinIO'ga yuklangan bo'lsa — versiyani ro'yxatga olish."""

    version: str = Field(min_length=1, max_length=50, pattern=r"^[0-9A-Za-z][0-9A-Za-z.\-+_]*$")
    object_key: str = Field(min_length=1, max_length=500)
    notes: Optional[str] = None
    mandatory: bool = False


class VersionRecordResponse(BaseModel):
    id: int
    version: str
    object_key: str
    notes: Optional[str] = None
    mandatory: bool
    created_at: datetime
