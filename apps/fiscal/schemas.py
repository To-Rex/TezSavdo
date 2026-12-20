from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict

from apps.fiscal.models import FiscalReceiptStatus


class FiscalReceiptResponse(BaseModel):
    id: int
    sale_id: int
    sale_external_id: Optional[str] = None
    fiscal_number: Optional[str] = None
    qr_code: Optional[str] = None
    status: FiscalReceiptStatus
    response: Optional[str] = None
    attempts: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class FiscalReceiptManualUpdate(BaseModel):
    fiscal_number: Optional[str] = None
    qr_code: Optional[str] = None
    status: Optional[FiscalReceiptStatus] = None
    response: Optional[str] = None
