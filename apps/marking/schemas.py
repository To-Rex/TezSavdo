from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict

from apps.marking.models import MarkingCodeStatus


class MarkingCodeReceive(BaseModel):
    codes: list[str]
    gtin: Optional[str] = None
    product_id: Optional[int] = None
    warehouse_id: Optional[int] = None


class MarkingCodeUpdate(BaseModel):
    status: Optional[MarkingCodeStatus] = None
    product_id: Optional[int] = None
    warehouse_id: Optional[int] = None
    gtin: Optional[str] = None


class MarkingCodeResponse(BaseModel):
    id: int
    code: str
    gtin: Optional[str] = None
    product_id: Optional[int] = None
    warehouse_id: Optional[int] = None
    sale_id: Optional[int] = None
    product_external_id: Optional[str] = None
    warehouse_external_id: Optional[str] = None
    sale_external_id: Optional[str] = None
    status: MarkingCodeStatus
    received_at: Optional[datetime] = None
    sold_at: Optional[datetime] = None
    asl_synced: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
